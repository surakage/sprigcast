"""Media source: video and sound files, played on their own clock with picture and sound together."""

import time
from fractions import Fraction

import numpy as np
import pytest

from sprigcast.sources.media import MediaSource, is_sound_file

av = pytest.importorskip("av")


def _video(path, seconds=1.0, fps=30, sound=True):
    """A small clip: frame n is filled with grey level n (so we can tell frames apart), plus a tone."""
    with av.open(str(path), "w") as out:
        v = out.add_stream("mpeg4", rate=fps)
        v.width, v.height, v.pix_fmt = 64, 36, "yuv420p"
        a = out.add_stream("aac", rate=48000) if sound else None
        if a is not None:
            a.layout = "stereo"
        for n in range(int(seconds * fps)):
            img = np.full((36, 64, 3), min(255, n * 8), dtype=np.uint8)
            frame = av.VideoFrame.from_ndarray(img, format="rgb24")
            frame.pts = n
            frame.time_base = Fraction(1, fps)
            for packet in v.encode(frame):
                out.mux(packet)
        for packet in v.encode():
            out.mux(packet)
        if a is not None:
            _tone(out, a, seconds)
    return str(path)


def _tone(out, stream, seconds):
    t = np.arange(int(48000 * seconds)) / 48000
    wave = (0.3 * np.sin(2 * np.pi * 440 * t)).astype(np.float32)
    samples = np.stack([wave, wave])  # planar stereo
    step = 1024
    for i in range(0, samples.shape[1] - step + 1, step):
        frame = av.AudioFrame.from_ndarray(np.ascontiguousarray(samples[:, i:i + step]), format="fltp", layout="stereo")
        frame.sample_rate = 48000
        frame.pts = i
        for packet in stream.encode(frame):
            out.mux(packet)
    for packet in stream.encode():
        out.mux(packet)


def _sound(path, seconds=0.5):
    with av.open(str(path), "w") as out:
        a = out.add_stream("pcm_s16le", rate=48000)
        a.layout = "stereo"
        _tone(out, a, seconds)
    return str(path)


def _play(source, seconds, frames=None):
    """Be the render thread (pictures) and the mixer (10 ms of sound) for a while."""
    heard = 0
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        picture = source.video_frame()
        if picture is not None and frames is not None:
            frames.append(picture)
        heard += int(np.abs(source.read_block(480)).max() > 0.01)
        time.sleep(0.01)
    return heard


def _grey(picture):
    """The top-left level of a picture as RGBA would show it (videos now arrive as packed YUV planes)."""
    if picture.ndim == 2:  # pack_i420: Y rows first, TV range
        return round((int(picture[0, 0]) - 16) * 255 / 219)
    return int(picture[0, 0, 0])


def _until(check, timeout=3.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if check():
            return True
        time.sleep(0.01)
    return False


def test_a_video_plays_picture_and_sound_then_ends(tmp_path):
    source = MediaSource("m", {"path": _video(tmp_path / "clip.mp4")})
    source.start()
    try:
        frames = []
        heard = _play(source, 1.4, frames)
        info = source.info()
        assert info["state"] == "ended" and info["video"] and info["duration"] == pytest.approx(1.0, abs=0.1)
        assert source.size == (64, 36) and frames[0].shape == (36 + 18, 64)  # Y, then U|V rows
        assert source.channel_order == "I420/601/tv"
        assert len(frames) >= 20  # most of the 30 frames, in order
        levels = [_grey(f) for f in frames]
        assert levels == sorted(levels)
        assert 70 <= heard <= 110  # about a second of sound in 10 ms blocks
        assert source.read_block(480).max() == 0  # nothing after the end
    finally:
        source.stop()


def test_pause_seek_restart_and_stop(tmp_path):
    source = MediaSource("m", {"path": _video(tmp_path / "clip.mp4", seconds=2.0)})
    source.start()
    try:
        _play(source, 0.3)
        source.pause()
        held = source.position
        assert _play(source, 0.2) == 0 and source.position == held and source.state == "paused"
        source.seek(1.5)
        assert source.state == "paused" and source.position == pytest.approx(1.5)
        frames = []
        _play(source, 0.1, frames)  # paused: shows the picture at 1.5 s, once
        assert len(frames) == 1 and _grey(frames[0]) >= 200
        source.play()
        _play(source, 0.8)
        assert source.state == "ended"
        source.play()  # ended: starts again from the top
        assert source.state == "playing" and source.position < 0.1
        source.stop_playing()
        frames = []
        _play(source, 0.1, frames)
        assert source.state == "stopped" and frames and frames[-1].max() == 0  # shows nothing
    finally:
        source.stop()


def test_loop_keeps_going(tmp_path):
    source = MediaSource("m", {"path": _video(tmp_path / "clip.mp4", seconds=0.5), "loop": True})
    source.start()
    try:
        heard = _play(source, 1.6)
        assert source.state == "playing" and 0 <= source.position < 0.5
        assert heard > 120  # sound all the way through three passes
    finally:
        source.stop()


def test_a_sound_file_waits_for_play(tmp_path):
    path = _sound(tmp_path / "ding.wav")
    assert is_sound_file(path)
    source = MediaSource("s", {"path": path})
    assert not source.sleeps and source.size == (0, 0)
    source.start()
    try:
        assert _until(lambda: source.info()["duration"] is not None)
        assert source.state == "stopped" and _play(source, 0.2) == 0
        source.play()
        assert 35 <= _play(source, 0.8) <= 60 and source.state == "ended"
    finally:
        source.stop()
    autoplay = MediaSource("s2", {"path": path, "play_on_start": True})
    autoplay.start()
    try:
        assert _play(autoplay, 0.3) > 10
    finally:
        autoplay.stop()


def test_a_video_sleeps_off_screen_and_starts_over(tmp_path):
    source = MediaSource("m", {"path": _video(tmp_path / "clip.mp4", seconds=2.0)})
    assert source.sleeps
    source.start()
    try:
        _play(source, 0.5)
        source.asleep = True
        source.sleep()
        assert source.read_block(480).max() == 0
        source.asleep = False
        source.wake()
        assert source.position == 0.0 and _play(source, 0.2) > 5
        source.update({**source.settings, "restart_on_show": False})
        _play(source, 0.3)
        at = source.position
        source.sleep()
        source.wake()
        assert source.position == pytest.approx(at, abs=0.05)  # carries on where it was
    finally:
        source.stop()


def test_a_missing_file_says_so(tmp_path):
    source = MediaSource("m", {"path": str(tmp_path / "nope.mp4")})
    source.start()
    try:
        assert _until(lambda: source.status.startswith("can't play"))
        assert source.video_frame() is None and source.read_block(480).max() == 0
    finally:
        source.stop()


def test_the_engine_mixes_media_sound(tmp_path):
    from sprigcast.core.scene import Canvas, Scene, SceneCollection, SceneItem, SourceConfig
    from sprigcast.render.engine import Engine

    col = SceneCollection(
        canvases=[Canvas(id="h", width=64, height=36)],
        sources=[SourceConfig(id="m", kind="media", name="Clip", settings={"path": _video(tmp_path / "c.mp4")}),
                 SourceConfig(id="s", kind="media", name="Ding", settings={"path": _sound(tmp_path / "d.wav")})],
        scenes=[Scene(id="show", name="Show", canvas="h", items=[SceneItem(source="m")])],
        active_scenes={"h": "show"},
    )
    engine = Engine(col)

    class Compositor:
        targets, parts, downscale, effects = {}, {}, {}, {}

        def forget(self, _):
            pass

    engine._sync_sources(Compositor())
    try:
        mixed = {s.id for s in engine.mixer._sources}
        assert mixed == {"m", "s"}  # both reach the stream's sound
        assert not engine._sources["m"].asleep  # on air
    finally:
        for source in engine._sources.values():
            source.stop()


def test_a_video_draws_in_its_bloom(tmp_path):
    from sprigcast.core.scene import Canvas, Scene, SceneCollection, SceneItem, SourceConfig
    from sprigcast.render.compositor import Compositor
    from sprigcast.render.engine import Engine

    try:
        compositor = Compositor()
    except Exception as exc:
        pytest.skip(f"no OpenGL context: {exc}")
    col = SceneCollection(
        canvases=[Canvas(id="h", width=64, height=36)],
        sources=[SourceConfig(id="m", kind="media", name="Clip", settings={"path": _video(tmp_path / "c.mp4")})],
        scenes=[Scene(id="show", name="Show", canvas="h", items=[SceneItem(source="m")])],
        active_scenes={"h": "show"},
    )
    engine = Engine(col)
    try:
        engine._sync_sources(compositor)
        got = []
        engine.add_frame_tap("h", got.append)
        for n in range(40):
            engine._tick(compositor, 1.0 + n / 30)
            time.sleep(1 / 30)
        pictures = [np.frombuffer(f.data, dtype=np.uint8).reshape(36, 64, 4) for f in got]
        shown = [p for p in pictures if p[18, 32, 3] == 255]  # the first tick or two: not decoded yet
        assert len(shown) >= len(pictures) - 5  # then the video covers the canvas
        assert int(shown[-1][18, 32, 0]) > int(shown[0][18, 32, 0])  # and it moves on
    finally:
        for source in engine._sources.values():
            source.stop()
        compositor.release()


def test_main_window_adds_and_controls_media(tmp_path, monkeypatch):
    import keyring
    from PySide6.QtCore import QCoreApplication, QSettings
    from PySide6.QtWidgets import QApplication, QFileDialog

    from sprigcast.app import main_window as mw
    from sprigcast.app.hotkeys import actions
    from sprigcast.app.main import load_collection

    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(keyring, "get_password", lambda svc, ref: None)
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName("MediaTest")
    QSettings().clear()
    monkeypatch.setattr(mw, "ask_name", lambda parent, short, original: short)
    clip, ding = _video(tmp_path / "intro clip.mp4"), _sound(tmp_path / "ding.wav")
    col = load_collection(tmp_path / "scenes.json")
    w = mw.MainWindow(col, tmp_path / "scenes.json")
    try:
        asked = []  # + Add lists Video file and Sound file apart (user, 2026-11-20); each picker shows its kind
        for path, kind in ((clip, "video"), (ding, "sound")):
            monkeypatch.setattr(QFileDialog, "getOpenFileName",
                                staticmethod(lambda *a, p=path, **k: (asked.append(a[3]), (p, ""))[1]))
            w._add_media(**{kind: True})
        assert asked[0].startswith("Video (") and "*.wav" not in asked[0]
        assert asked[1].startswith("Sound (") and "*.mp4" not in asked[1]
        video, sound = [s for s in col.sources if s.kind == "media"]
        assert video.name == "intro clip" and sound.name == "ding"
        assert any(i.source == video.id for i in w._scene().items)  # the video is placed in the bloom
        # (user 2026-12-16 "added an audio file but it does not play") the sound file plays while the bloom in view
        # is on air; (user 2026-12-19 "it does not create a leaf in the leaves area") it's in Sound only, with that
        # bloom as its Plays In
        bloom = col.scene(col.active_scenes[col.canvases[0].id])
        assert sound.id not in col.placed_under([s.id for s in col.scenes]) and sound.settings.get("only") == "sound"
        assert sound.settings.get("plays") == "bloom" and sound.settings.get("blooms") == [col.bloom_key(bloom.id)]
        assert w._has_sound(video) and w._has_sound(sound)
        # The Sound strips catch up on the next turns (doing it in the click held the window ~0.3 s on the PC)
        assert sound.id not in w.sound_strips.strips
        assert _until(lambda: (app.processEvents(), sound.id in w.sound_strips.strips)[1], 5)
        assert video.id in w.sound_strips.strips
        assert (f"media:{sound.id}:toggle", "ding: play / pause") in actions(col)
        assert _until(lambda: w.media_source(sound.id) is not None, 5)
        assert _until(lambda: w.media_source(sound.id).info()["duration"] is not None, 5)
        assert _until(lambda: w.media_source(sound.id).state == "playing", 5)  # its bloom is on air: it plays
        assert w.media_control(sound.id, "play")["state"] == "playing"
        w._on_hotkey(f"media:{sound.id}:stop")
        assert w.media_source(sound.id).state == "stopped"
        app.processEvents()
    finally:
        w.close()


def _webm(path, seconds=0.6, fps=30):
    """A VP9 .webm (what animations and alerts use), decoded with libvpx to keep see-through parts."""
    with av.open(str(path), "w") as out:
        v = out.add_stream("libvpx-vp9", rate=fps)
        v.width, v.height, v.pix_fmt = 64, 36, "yuv420p"
        for n in range(int(seconds * fps)):
            frame = av.VideoFrame.from_ndarray(np.full((36, 64, 3), min(255, n * 8), dtype=np.uint8), format="rgb24")
            frame.pts = n
            frame.time_base = Fraction(1, fps)
            for packet in v.encode(frame):
                out.mux(packet)
        for packet in v.encode():
            out.mux(packet)
    return str(path)


def test_a_webm_ends_without_looping_or_errors(tmp_path):
    if "libvpx-vp9" not in av.codecs_available:
        pytest.skip("no libvpx")
    source = MediaSource("m", {"path": _webm(tmp_path / "2.webm"), "loop": False})
    source.start()
    try:
        frames = []
        _play(source, 1.2, frames)
        assert source.state == "ended" and source.status == "ok", source.status
        frames.clear()
        _play(source, 6.0, frames)  # well past the old 5 s retry: nothing plays again
        assert not frames and source.state == "ended" and source.status == "ok"
    finally:
        source.stop()


def test_a_looping_webm_loops_without_errors(tmp_path, caplog):
    # Each pass used to end in "End of file: avcodec_send_packet()" (the decoder was flushed twice),
    # then a pause and a race through the file: Busy/Struggling on the user's PC.
    if "libvpx-vp9" not in av.codecs_available:
        pytest.skip("no libvpx")
    source = MediaSource("m", {"path": _webm(tmp_path / "loop.webm", seconds=0.5), "loop": True})
    source.start()
    try:
        source.play()
        frames = []
        _play(source, 1.7, frames)
        assert source.status == "ok" and "could not be played" not in caplog.text, source.status
        assert len(frames) > 30  # three passes of 15 frames, at their own pace
    finally:
        source.stop()


def test_hiding_its_eye_pauses_and_showing_starts_over(tmp_path):
    source = MediaSource("m", {"path": _video(tmp_path / "clip.mp4", seconds=0.6)})
    source.start()
    try:
        _play(source, 0.9)
        assert source.state == "ended"
        source.set_hidden(True)
        source.set_hidden(False)  # Start over when shown: plays again, even after it ended
        assert source.state == "playing" and source.position < 0.1
        assert _play(source, 0.3) > 5
        source.set_hidden(True)
        assert source.state == "paused"
        source.update({**source.settings, "restart_on_show": False})
        at = source.position
        source.set_hidden(False)  # carries on where it was
        assert source.state == "playing" and source.position == pytest.approx(at, abs=0.05)
    finally:
        source.stop()


def test_speed_runs_the_clock_and_sound_faster(tmp_path):
    source = MediaSource("m", {"path": _video(tmp_path / "clip.mp4", seconds=2.0), "speed": 2.0})
    source.start()
    try:
        heard = _play(source, 1.3)
        assert source.state == "ended"  # 2 s of video in about 1 s
        assert 70 <= heard <= 115  # its sound squeezed into the same second
        source.update({**source.settings, "speed": 0.5})
        source.restart()
        _play(source, 0.6)
        assert source.position == pytest.approx(0.3, abs=0.12)
    finally:
        source.stop()


def test_hardware_decoding_falls_back_to_the_cpu(tmp_path):
    source = MediaSource("m", {"path": _video(tmp_path / "clip.mp4"), "hw_decode": True})
    source.start()
    try:
        frames = []
        _play(source, 0.5, frames)
        assert frames and source.status == "ok"
    finally:
        source.stop()


def test_the_engine_tells_a_video_when_its_eye_goes_off_and_on(tmp_path):
    from sprigcast.core.scene import Canvas, Scene, SceneCollection, SceneItem, SourceConfig
    from sprigcast.render.engine import Engine

    col = SceneCollection(
        canvases=[Canvas(id="h", width=64, height=36)],
        sources=[SourceConfig(id="m", kind="media", name="Clip", settings={"path": _video(tmp_path / "c.mp4")}),
                 SourceConfig(id="p", kind="scene", name="BRB", settings={"scene": "brb"})],
        scenes=[Scene(id="show", name="Show", canvas="h", items=[SceneItem(source="p")]),
                Scene(id="brb", name="BRB", canvas="h", kind="part", items=[SceneItem(source="m")])],
        active_scenes={"h": "show"},
    )
    engine = Engine(col)
    told = []
    try:
        engine._sync_sources(type("C", (), {"forget": lambda *_: None, "targets": {}, "parts": {},
                                            "downscale": {}, "effects": {}})())
        engine._sources["m"].set_hidden = told.append
        engine._show_hidden()
        assert told == [False]  # inside a sprig on air: showing
        col = engine._collection  # the engine's own copy, as Build's edits reach it
        col.scenes[1].items[0].visible = False
        engine._show_hidden()
        engine._show_hidden()
        col.scenes[1].items[0].visible = True
        engine._show_hidden()
        col.scenes[0].items[0].visible = False  # the sprig itself hidden hides what's in it
        engine._show_hidden()
        assert told == [False, True, False, True]
    finally:
        for source in engine._sources.values():
            source.stop()


def test_waking_and_sleeping_a_looping_alpha_video_leaves_no_threads_behind(tmp_path):
    import threading

    import psutil

    source = MediaSource("brb", {"path": _webm(tmp_path / "brb.webm", seconds=0.5), "loop": True})
    source.start()
    time.sleep(0.3)
    process = psutil.Process()
    before = process.num_threads()
    for _ in range(30):  # the soak's Be right back bloom, on and off screen quickly
        source.sleep()
        began = time.perf_counter()
        source.wake()
        assert time.perf_counter() - began < 0.05  # never waits on the old decoder thread
        time.sleep(0.03)
    time.sleep(0.5)
    deciding = [t for t in threading.enumerate() if t.name == "media-brb"]
    assert len(deciding) == 1  # one decoder thread, never two decoding the same file
    assert process.num_threads() <= before + 3
    source.stop()


def _gif(path, frames=6):
    from PIL import Image

    pictures = [Image.new("RGB", (64, 36), (n * 40, n * 40, n * 40)) for n in range(frames)]
    pictures[0].save(str(path), save_all=True, append_images=pictures[1:], duration=100, loop=0)
    return str(path)


def test_pictures_handed_over_own_their_memory(tmp_path):
    """A picture the render thread holds never points into FFmpeg's frame (and so its decoder)."""
    source = MediaSource("g", {"path": _gif(tmp_path / "a.gif"), "loop": True})
    source.start()
    try:
        frames = []
        _play(source, 0.4, frames)
        assert frames
        for picture in frames:
            assert picture.flags.owndata or picture.base is None or isinstance(picture.base, np.ndarray)
    finally:
        source.stop()


def test_rapid_wake_sleep_loop_and_controls_from_many_threads(tmp_path):
    """Stress: a GIF and a see-through webm looping fast while sleep/wake, seek, restart, hide and speed come
    from other threads and the render and mixer threads keep taking frames. No errors, one decoder thread
    each at the end, and the thread count back where it started."""
    import random
    import threading

    import psutil

    sources = [MediaSource("gif", {"path": _gif(tmp_path / "loop.gif", frames=3), "loop": True}),
               MediaSource("brb", {"path": _webm(tmp_path / "brb.webm", seconds=0.2), "loop": True})]
    for source in sources:
        source.start()
    time.sleep(0.3)
    process = psutil.Process()
    before = process.num_threads()
    errors: list[BaseException] = []
    stop = threading.Event()

    def guarded(job):
        def run():
            try:
                job()
            except BaseException as exc:  # noqa: BLE001
                errors.append(exc)
        return threading.Thread(target=run, daemon=True)

    def render():  # the render and mixer threads
        while not stop.is_set():
            for source in sources:
                picture = source.video_frame()
                if picture is not None:
                    picture.sum()  # read every byte: a freed buffer would show up here
                source.read_block(480)
            time.sleep(0.002)

    def flip(source, seed):  # the engine: blooms on and off screen, eyes on and off
        rng = random.Random(seed)
        while not stop.is_set():
            action = rng.choice(("sleep", "wake", "wake", "hide", "show", "seek", "restart", "speed"))
            if action == "sleep":
                source.sleep()
            elif action == "wake":
                source.wake()
            elif action in ("hide", "show"):
                source.set_hidden(action == "hide")
            elif action == "seek":
                source.seek(rng.random() * 0.2)
            elif action == "restart":
                source.restart()
            else:
                source.update({**source.settings, "speed": rng.choice((0.5, 1.0, 2.0))})
            time.sleep(rng.random() * 0.01)

    workers = [guarded(render)] + [guarded(lambda s=s, i=i: flip(s, i)) for i, s in enumerate(sources)]
    for worker in workers:
        worker.start()
    time.sleep(4.0)
    stop.set()
    for worker in workers:
        worker.join(timeout=5)
    assert not errors, errors
    for source in sources:
        source.wake()
    assert _until(lambda: all(s.status == "ok" for s in sources))
    time.sleep(0.5)
    for source in sources:
        assert len([t for t in threading.enumerate() if t.name == f"media-{source.id}" and t.is_alive()]) == 1
    assert _until(lambda: process.num_threads() <= before + 3, timeout=5.0)
    for source in sources:
        source.stop()


def test_a_bloom_of_seven_media_waking_and_sleeping_leaves_no_threads(tmp_path, monkeypatch):
    """The PC's Heavy test bloom: 4 GIFs and 3 see-through webms on and off screen 10 times, with Python's cycle
    collector off. Off air each closes its file (opened again on each wake), and the thread count ends where it
    started: closing never leaves FFmpeg's decoder threads behind (#361)."""
    import gc
    import threading

    import psutil

    opened = []
    real_open = MediaSource._open
    monkeypatch.setattr(MediaSource, "_open", lambda self, path: opened.append(path) or real_open(self, path))
    files = [_gif(tmp_path / f"g{i}.gif", frames=3) for i in range(4)] + \
        [_webm(tmp_path / f"w{i}.webm", seconds=0.2) for i in range(3)]
    sources = [MediaSource(f"m{i}", {"path": f, "loop": True}) for i, f in enumerate(files)]
    stop = threading.Event()

    def render():
        while not stop.is_set():
            for source in sources:
                source.video_frame()
                source.read_block(480)
            time.sleep(0.005)

    drawer = threading.Thread(target=render, daemon=True)
    drawer.start()
    for source in sources:
        source.start()
    process = psutil.Process()
    gc.disable()
    try:
        assert _until(lambda: all(s.status == "ok" for s in sources))
        time.sleep(0.3)
        before = process.num_threads()
        for _ in range(10):
            for source in sources:
                source.sleep()
            time.sleep(0.1)
            for source in sources:
                source.wake()
            time.sleep(0.2)
        assert process.num_threads() - before <= 10  # none left behind (fewer is fine: other work's threads ended)
        assert set(opened) == set(files) and len(opened) > len(files)  # closed asleep, opened again awake
    finally:
        gc.enable()
        stop.set()
        drawer.join(timeout=2)
        for source in sources:
            source.stop()


def test_asleep_the_thread_closes_its_file_and_ends(tmp_path, monkeypatch):
    import threading

    from sprigcast.sources import media

    released = []
    real_release = media._Held.release
    monkeypatch.setattr(media._Held, "release",
                        lambda self: released.append(self.container is not None) or real_release(self))
    source = MediaSource("brb", {"path": _webm(tmp_path / "brb.webm", seconds=0.3), "loop": True})
    source.start()
    assert _until(lambda: source.status == "ok")
    source.sleep()
    assert _until(lambda: not [t for t in threading.enumerate() if t.name == "media-brb"])
    assert True in released  # it closed its open file on its own thread
    source.wake()  # and a later wake starts again
    frames = []
    _play(source, 0.4, frames)
    assert frames
    source.stop()


def _webm_with_sound(path, seconds=0.4, fps=30):
    with av.open(str(path), "w") as out:
        v = out.add_stream("libvpx-vp9", rate=fps)
        v.width, v.height, v.pix_fmt = 64, 36, "yuv420p"
        a = out.add_stream("libopus", rate=48000)
        a.layout = "stereo"
        for n in range(int(seconds * fps)):
            frame = av.VideoFrame.from_ndarray(np.full((36, 64, 3), n * 8, dtype=np.uint8), format="rgb24")
            frame.pts, frame.time_base = n, Fraction(1, fps)
            for packet in v.encode(frame):
                out.mux(packet)
        for packet in v.encode():
            out.mux(packet)
        _tone(out, a, seconds)
    return str(path)


def test_sound_resamplers_and_audio_filters_start_no_thread_pools(tmp_path):
    """FFmpeg's filter graphs (inside every AudioResampler, and each audio filter) start a pool of threads that
    only goes when Python's cycle collector runs. 10 restarts of a webm with sound and 10 Equalizers added and
    changed, with the collector off: the thread count barely moves."""
    import gc
    import threading

    import psutil

    from sprigcast.core.filters import AudioChain
    from sprigcast.core.scene import Filter

    process = psutil.Process()
    source = MediaSource("clip", {"path": _webm_with_sound(tmp_path / "clip.webm"), "loop": True})
    source.start()
    gc.disable()
    try:
        assert _until(lambda: source.status == "ok")
        _play(source, 0.3)
        before = process.num_threads()
        for _ in range(10):
            source.restart()
            assert _play(source, 0.15) > 0  # sound plays each time
        block = (np.random.default_rng(1).standard_normal((480, 2)) * 0.1).astype(np.float32)
        for n in range(10):
            chain = AudioChain([Filter(id=f"eq{n}", kind="eq3", name="eq", settings={"low_db": 3.0})])
            chain.process(block)
            chain = AudioChain([Filter(id=f"eq{n}", kind="eq3", name="eq", settings={"low_db": 6.0})])
            chain.process(block)
            del chain
        time.sleep(0.3)
        assert abs(process.num_threads() - before) < 5
        assert len([t for t in threading.enumerate() if t.name == "media-clip"]) == 1
    finally:
        gc.enable()
        source.stop()


def _media_threads(name):
    import threading

    return [t for t in threading.enumerate() if t.name == f"media-{name}"]


def test_played_to_the_end_it_lets_everything_go_and_play_starts_again(tmp_path, monkeypatch):
    from sprigcast.sources import media

    released = []
    real_release = media._Held.release
    monkeypatch.setattr(media._Held, "release",
                        lambda self: released.append(self.container is not None) or real_release(self))
    source = MediaSource("end", {"path": _video(tmp_path / "clip.mp4", seconds=0.5)})
    source.start()
    try:
        frames = []
        _play(source, 0.9, frames)
        assert source.state == "ended" and frames
        assert _until(lambda: not _media_threads("end"))  # no decoder thread, no open file
        assert True in released
        assert source.video_frame() is None  # the canvas keeps its last picture
        source.play()
        assert _media_threads("end") and _play(source, 0.3) > 5  # plays again from the top
        _play(source, 0.5)
        assert source.state == "ended" and _until(lambda: not _media_threads("end"))
        source.seek(0.2)
        assert _play(source, 0.2) > 3
    finally:
        source.stop()


def test_a_looping_video_keeps_its_thread(tmp_path):
    source = MediaSource("loop", {"path": _video(tmp_path / "clip.mp4", seconds=0.3), "loop": True})
    source.start()
    try:
        _play(source, 0.8)
        assert source.state == "playing" and _media_threads("loop")
    finally:
        source.stop()


def test_a_sound_file_waiting_for_play_holds_no_thread(tmp_path):
    source = MediaSource("ding", {"path": _sound(tmp_path / "ding.wav", seconds=0.3)})
    source.start()
    try:
        assert _until(lambda: source.status == "ok" and source.duration)
        assert _until(lambda: not _media_threads("ding"))
        source.play()
        assert _play(source, 0.2) > 5
    finally:
        source.stop()


def test_hidden_then_asleep_it_plays_again_when_shown(tmp_path):
    source = MediaSource("m", {"path": _video(tmp_path / "clip.mp4", seconds=2.0), "restart_on_show": False})
    source.start()
    try:
        _play(source, 0.4)
        source.set_hidden(True)
        at = source.position
        source.asleep = True
        source.sleep()
        assert _until(lambda: not _media_threads("m"))
        source.asleep = False
        source.wake()
        assert source.state == "playing" and source.position == pytest.approx(at, abs=0.05)
    finally:
        source.stop()


def test_ended_and_off_air_it_comes_back_ended_with_its_last_picture(tmp_path):
    source = MediaSource("m", {"path": _video(tmp_path / "clip.mp4", seconds=0.5), "restart_on_show": False})
    source.start()
    try:
        _play(source, 0.9)
        assert source.state == "ended"
        source.asleep = True
        source.sleep()
        source.asleep = False
        source.wake()
        frames = []
        _play(source, 0.4, frames)
        assert frames and source.state == "ended"  # the last picture again, not the whole clip
        assert _until(lambda: not _media_threads("m"))
    finally:
        source.stop()


def _engine_with_two_blooms(tmp_path, transition_ms=0):
    from sprigcast.core.scene import Canvas, Scene, SceneCollection, SceneItem, SourceConfig
    from sprigcast.render.engine import Engine

    col = SceneCollection(
        canvases=[Canvas(id="h", width=64, height=36)],
        sources=[SourceConfig(id="a", kind="media", name="A", settings={"path": _video(tmp_path / "a.mp4"),
                                                                       "loop": True}),
                 SourceConfig(id="b", kind="media", name="B", settings={"path": _video(tmp_path / "b.mp4"),
                                                                       "loop": True})],
        scenes=[Scene(id="one", name="One", canvas="h", items=[SceneItem(source="a")]),
                Scene(id="two", name="Two", canvas="h", items=[SceneItem(source="b")])],
        active_scenes={"h": "one"},
    )
    return Engine(col), col


class _Comp:
    targets, parts, downscale, effects = {}, {}, {}, {}

    def __init__(self):
        self.textures = {}
        self.forgotten = []

    def forget(self, source_id):
        self.forgotten.append(source_id)
        self.textures.pop(source_id, None)


def test_off_air_sources_sleep_as_soon_as_nothing_draws_them(tmp_path):
    engine, col = _engine_with_two_blooms(tmp_path)
    comp = _Comp()
    engine._sync_sources(comp)
    try:
        a, b = engine._sources["a"], engine._sources["b"]
        assert not a.asleep and b.asleep  # only the bloom on air runs
        engine._collection.active_scenes = {"h": "two"}  # a cut
        engine._rest_sources(comp, 1.0)
        assert a.asleep and not b.asleep and "a" in comp.forgotten  # no 5 s wait off air
        assert _until(lambda: not _media_threads("a"))
    finally:
        for source in engine._sources.values():
            source.stop()


def test_a_transition_is_the_handover(tmp_path):
    from sprigcast.render.engine import Running

    engine, col = _engine_with_two_blooms(tmp_path)
    comp = _Comp()
    engine._sync_sources(comp)
    try:
        a, b = engine._sources["a"], engine._sources["b"]
        outgoing = engine._collection.scene("one")
        engine._collection.active_scenes = {"h": "two"}
        engine._transitions["h"] = Running(outgoing, time.perf_counter(), 0.5, None)
        engine._rest_sources(comp, 1.0)
        assert not a.asleep and not b.asleep  # both run while the transition draws both
        del engine._transitions["h"]  # it ended
        engine._rest_sources(comp, 1.6)
        assert a.asleep and not b.asleep
    finally:
        for source in engine._sources.values():
            source.stop()


def test_an_eye_off_source_sleeps_after_a_moment(tmp_path):
    from sprigcast.render.engine import SLEEP_AFTER

    engine, col = _engine_with_two_blooms(tmp_path)
    comp = _Comp()
    engine._sync_sources(comp)
    try:
        a = engine._sources["a"]
        engine._collection.scenes[0].items[0].visible = False
        engine._rest_sources(comp, 1.0)
        engine._show_hidden(engine._visible)
        assert not a.asleep and a.state == "paused"  # a quick hide and show stays instant
        engine._rest_sources(comp, 1.0 + SLEEP_AFTER + 0.1)
        assert a.asleep  # then it lets everything go
        engine._collection.scenes[0].items[0].visible = True
        engine._rest_sources(comp, 10.0)
        assert not a.asleep
    finally:
        for source in engine._sources.values():
            source.stop()


def test_a_cut_to_a_closed_video_waits_for_its_first_picture(tmp_path):
    engine, col = _engine_with_two_blooms(tmp_path)
    comp = _Comp()
    engine._sync_sources(comp)
    try:
        new = engine._collection.model_copy(deep=True)
        new.active_scenes = {"h": "two"}
        engine._wait_for_waking("h", engine._collection.scene("one"), new, "two")
        assert engine._waking["h"][2] == {"b"}  # the old bloom stays up until b has a picture
        assert engine._still_waking(comp, "h", time.perf_counter()) is not None
        comp.textures["b"] = object()
        assert engine._still_waking(comp, "h", time.perf_counter()) is None
    finally:
        for source in engine._sources.values():
            source.stop()


def test_a_video_shown_small_is_decoded_small(tmp_path):
    """Shown at half its size or less, the decoder thread makes the picture smaller (still packed YUV), so the
    render thread sends the card a quarter of the pixels; the layout size stays the same."""
    from sprigcast.sources.media import shrunk

    assert shrunk((1920, 1080), 1.0) == (1920, 1080)
    assert shrunk((1920, 1080), 0.5) == (960, 540) and shrunk((1920, 1080), 0.25) == (480, 270)
    assert shrunk((64, 36), 0.25) == (16, 10)
    source = MediaSource("m", {"path": _video(tmp_path / "clip.mp4", seconds=2.0, sound=False), "loop": True})
    source.set_shrink(0.5)
    source.start()
    try:
        frames = []
        _play(source, 0.6, frames)
        assert frames and source.size == (64, 36)
        small = frames[-1]
        assert small.ndim == 2 and small.shape == (18 + 9, 32) and source.channel_order.startswith("I420")
        assert abs(_grey(small) - _grey(frames[-1])) <= 2
        source.set_shrink(1.0)
        frames.clear()
        _play(source, 0.8, frames)
        assert frames[-1].shape == (36 + 18, 64)
    finally:
        source.stop()


def test_the_engine_tells_videos_how_small_they_are_shown():
    from sprigcast.render.engine import shrink_step

    assert shrink_step(1.3) == 1.0 and shrink_step(1.0) == 1.0 and shrink_step(0.6) == 1.0
    assert shrink_step(0.5) == 0.5 and shrink_step(0.3) == 0.5 and shrink_step(0.25) == 0.25
    assert shrink_step(0.1) == 0.25


def test_a_looping_gif_is_decoded_once_then_plays_from_memory(tmp_path, monkeypatch):
    """As OBS's image source does: the first pass is kept, the file closes, later passes cost no decoding."""
    from sprigcast.sources import media

    made = []
    real = media._picture
    monkeypatch.setattr(media, "_picture", lambda *a, **k: made.append(1) or real(*a, **k))
    source = MediaSource("g", {"path": _gif(tmp_path / "a.gif"), "loop": True})
    source.start()
    try:
        frames = []
        _play(source, 2.0, frames)  # over three passes of a 0.6 s GIF
        assert len(made) == 6
        levels = [_grey(f) for f in frames]
        assert max(levels) > 150 and levels.count(min(levels)) >= 2  # it really looped, showing every level again
        source.set_shrink(0.5)  # shown smaller: decoded again at the new size, then kept again
        _until(lambda: len(made) >= 12)
        frames.clear()
        _play(source, 1.0, frames)
        assert len(made) == 12 and frames[-1].shape[:2] in ((18 + 9, 32), (18, 32))
    finally:
        source.stop()


def test_a_big_looping_clip_is_not_kept(tmp_path, monkeypatch):
    from sprigcast.sources import media

    monkeypatch.setattr(media, "LOOP_KEEP_BYTES", 1000)  # less than one picture
    made = []
    real = media._picture
    monkeypatch.setattr(media, "_picture", lambda *a, **k: made.append(1) or real(*a, **k))
    source = MediaSource("g", {"path": _gif(tmp_path / "a.gif"), "loop": True})
    source.start()
    try:
        _play(source, 1.6, [])
        assert len(made) > 6  # decoded again on the next pass, as before
    finally:
        source.stop()


def test_a_closed_file_is_held_by_nothing(tmp_path, monkeypatch, caplog):
    """PC 2026-11-17: "a closed file is still held 1 more time(s), by VideoStream": a stream object kept in the
    decoder's frame held the file (and FFmpeg's decoder threads) after it was closed."""
    import logging

    from sprigcast.sources import media

    monkeypatch.setattr(media, "_held_logged", False)
    caplog.set_level(logging.INFO, logger=media.log.name)
    for name, path, loop in (("g", _gif(tmp_path / "a.gif"), True), ("v", _video(tmp_path / "v.mp4", seconds=0.5), False)):
        source = MediaSource(name, {"path": path, "loop": loop})
        source.start()
        try:
            _play(source, 1.4)  # the GIF is kept after its first pass and its file closed; the video plays out
        finally:
            source.stop()
    assert "still held" not in caplog.text


def test_a_sound_file_placed_in_a_bloom_plays_while_that_bloom_is_on_air(tmp_path):
    """An OBS import's Starting Soon music (a WAV two sprigs deep) never played (PC 2026-11-20)."""
    from sprigcast.core.scene import Canvas, Scene, SceneCollection, SceneItem, SourceConfig
    from sprigcast.render.engine import Engine

    wav = _sound(tmp_path / "music.wav")
    col = SceneCollection(
        canvases=[Canvas(id="h", width=64, height=36)],
        sources=[SourceConfig(id="bgm", kind="media", name="BG Music", settings={"path": wav, "loop": True}),
                 SourceConfig(id="pad", kind="media", name="Ding", settings={"path": wav}),
                 SourceConfig(id="outer", kind="scene", name="Starting Soon", settings={"scene": "p1"}),
                 SourceConfig(id="inner", kind="scene", name="BG Music", settings={"scene": "p2"})],
        scenes=[Scene(id="soon", name="Starting Soon", canvas="h", items=[SceneItem(source="outer")]),
                Scene(id="game", name="Gameplay", canvas="h"),
                Scene(id="p1", name="Starting Soon", canvas="h", kind="part", items=[SceneItem(source="inner")]),
                Scene(id="p2", name="BG Music", canvas="h", kind="part", items=[SceneItem(source="bgm")])],
        active_scenes={"h": "game"},
    )
    engine = Engine(col)
    told: dict[str, list] = {"bgm": [], "pad": []}
    try:
        engine._sync_sources(type("C", (), {"forget": lambda *_: None, "targets": {}, "parts": {},
                                            "downscale": {}, "effects": {}})())
        for sid in told:
            engine._sources[sid].set_hidden = told[sid].append
        engine._show_hidden()
        engine.staged["h"] = "soon"  # staged in Build: still quiet
        engine._show_hidden()
        engine._collection.active_scenes["h"] = "soon"
        engine._show_hidden()
        engine._collection.active_scenes["h"] = "game"
        engine._show_hidden()
        assert told["bgm"] == [True, False, True]
        assert told["pad"] == []  # only in the Sound list: plays when you press play
    finally:
        for source in engine._sources.values():
            source.stop()


def test_a_shown_sound_file_starts_and_a_hidden_one_pauses(tmp_path):
    source = MediaSource("bgm", {"path": _sound(tmp_path / "m.wav", seconds=2.0), "loop": True})
    source.start()
    try:
        assert source.state == "stopped"
        source.set_hidden(False)
        assert _until(lambda: source.state == "playing")
        source.set_hidden(True)
        assert _until(lambda: source.state == "paused")
    finally:
        source.stop()


def test_the_watch_reads_the_state_last_seen_not_the_player_again():
    """PC 2026-11-21: with the CPU pinned, the Control API's half-second watch asked each media player for its state
    from the window's thread and waited 1.2 s on one. The render thread reads it every tick a video shows: the watch
    takes that, and asks the player only when the last reading is over a second old. info() asks once, not twice."""
    import time
    from types import SimpleNamespace as NS

    source = MediaSource.__new__(MediaSource)
    source.id, source.settings, source._fault_logged = "m", {}, False
    asked = []

    def info():
        asked.append(1)
        return NS(has_video=1, duration=4.0, width=64, height=48, status_text="ok", speed=1.0, hidden=0, faulted=0,
                  state_name="playing", position=1.25)

    source._native = NS(info=info)
    source.engine_tick()  # the render thread's reading
    assert source.recent_state() == "playing" and len(asked) == 1
    source._state_seen = (time.monotonic() - 5, "playing")  # asleep since: nothing reads it for the watch
    assert source.recent_state() == "playing" and len(asked) == 2
    assert source.info()["position"] == 1.25 and len(asked) == 3


def test_plays_says_when_a_sound_file_plays_and_old_setups_keep_theirs(tmp_path):
    from sprigcast.sources.media import plays_mode

    assert plays_mode({}) == "bloom" and plays_mode({"play_on_start": True}) == "open"
    assert plays_mode({"plays": "hand", "play_on_start": True}) == "hand"
    assert plays_mode({"plays": "nonsense"}) == "bloom"
    wav = _sound(tmp_path / "m.wav", seconds=2.0)
    with_bloom = MediaSource("a", {"path": wav})
    by_hand = MediaSource("b", {"path": wav, "plays": "hand"})
    at_open = MediaSource("c", {"path": wav, "plays": "open"})
    video = MediaSource("v", {"path": _video(tmp_path / "v.mp4"), "plays": "bloom"})
    try:
        assert with_bloom.follows_air and not by_hand.follows_air and not at_open.follows_air
        assert not video.follows_air  # a video goes by its eye, as always
        at_open.start()
        assert _play(at_open, 0.3) > 10
        by_hand.start()
        assert by_hand.state == "stopped" and _play(by_hand, 0.2) == 0
        assert by_hand.info()["plays"] == "hand"
    finally:
        for source in (with_bloom, by_hand, at_open, video):
            source.stop()


def test_a_sound_fades_in_on_play_and_out_before_it_pauses(tmp_path):
    source = MediaSource("s", {"path": _sound(tmp_path / "m.wav", seconds=3.0), "fade_s": 0.4, "plays": "hand"})
    source.start()
    try:
        assert source.gain == 1.0  # not playing: nothing to fade
        source.play()
        assert source.gain < 0.5  # just started: still quiet
        assert _until(lambda: source.gain == 1.0, 2.0)
        assert source.state == "playing"
        source.pause()
        assert source.state == "playing" and source.info()["fading_out"]  # still heard, getting quieter
        assert _until(lambda: source.gain < 0.5, 1.0)
        assert _until(lambda: source.state == "paused", 2.0)
        assert source.gain == 1.0 and not source.info()["fading_out"]
        source.play()
        source.pause()
        source.play()  # pressed again while fading out: it carries on, the pause never lands
        time.sleep(0.6)
        assert source.state == "playing"
        source.stop_playing()
        assert _until(lambda: source.state == "stopped", 2.0)
    finally:
        source.stop()


def test_without_a_fade_pause_is_straight_away(tmp_path):
    source = MediaSource("s", {"path": _sound(tmp_path / "m.wav", seconds=2.0)})
    source.start()
    try:
        source.play()
        assert _until(lambda: source.state == "playing")
        source.pause()
        assert source.state == "paused" and source.gain == 1.0
    finally:
        source.stop()


def test_fade_in_and_fade_out_are_separate():
    """(user 2026-12-19) "fade in and out should be numerical value and should be separate"."""
    from sprigcast.sources.media import fade_seconds

    s = {"fade_in_s": 0.5, "fade_out_s": 4.0}
    assert fade_seconds(s, "in") == 0.5 and fade_seconds(s, "out") == 4.0 and fade_seconds(s) == 4.0
    old = {"fade_s": 2.0}  # saved before the two: one fade both ways
    assert fade_seconds(old, "in") == 2.0 and fade_seconds(old, "out") == 2.0
    assert fade_seconds({"fade_in_s": 0, "fade_s": 3.0}, "in") == 0.0  # its own 0 wins over the old one
    assert fade_seconds({"fade_out_s": 99}, "out") == 10.0


def test_an_audio_file_plays_in_the_bloom_sound_names_not_the_one_on_air(tmp_path, monkeypatch):
    """(Dew, build 22) Sound said "Plays in T Sound" (picked in Build) and + > Audio File gave the file to the bloom
    on air instead."""
    import keyring
    from PySide6.QtCore import QCoreApplication, QSettings
    from PySide6.QtWidgets import QApplication, QFileDialog

    from sprigcast.app import main_window as mw
    from sprigcast.app.main import load_collection

    QApplication.instance() or QApplication([])
    monkeypatch.setattr(keyring, "get_password", lambda svc, ref: None)
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName("MediaPlaysInTest")
    QSettings().clear()
    monkeypatch.setattr(mw, "ask_name", lambda parent, short, original: short)
    ding = _sound(tmp_path / "ding.wav")
    col = load_collection(tmp_path / "scenes.json")
    w = mw.MainWindow(col, tmp_path / "scenes.json")
    try:
        canvas = w.build_canvas
        on_air = col.active_scenes[canvas]
        picked = next(s for s in col.scenes_for(canvas) if s.id != on_air)
        w.last_bloom_id = picked.id
        monkeypatch.setattr(QFileDialog, "getOpenFileName", staticmethod(lambda *a, **k: (str(ding), "")))
        w._add_media(sound=True)
        sound = next(s for s in col.sources if s.kind == "media")
        assert sound.settings.get("blooms") == [col.bloom_key(picked.id)]
    finally:
        w.close()
