"""Instant Replay (store plugin): what it records, the wipe and badge, playing a saved replay, and the
whole trip from frames on a tap to a replay on screen and back, with the events apps hear."""

import time

import av
import numpy as np
import pytest

from sprigcast import plugin_store
from sprigcast.core.scene import SourceConfig
from sprigcast.render.engine import Frame

pytest.importorskip("PySide6.QtWidgets")

from test_control_api import _collection  # noqa: E402
from test_store_effects import Host  # noqa: E402

needs_x264 = pytest.mark.skipif("libx264" not in av.codecs_available, reason="needs libx264 in PyAV")


@pytest.fixture(scope="module")
def app():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


@pytest.fixture
def ir(tmp_path, app):
    plugins = tmp_path / "plugins"
    store = next(p for p in plugin_store.catalog() if p.id == "instant_replay")
    assert plugin_store.install(plugins, store) is None
    import sys

    yield sys.modules["sprigcast_plugin_instant_replay"]
    plugin_store.remove(plugins, "instant_replay")


def test_it_is_in_the_store_with_its_actions():
    store = {p.id: p for p in plugin_store.catalog()}
    assert store["instant_replay"].name == "Instant Replay"
    from sprigcast.control.native import _store_action_plugins

    found = _store_action_plugins()
    assert found["replay.play"] == "Instant Replay" and found["replay.stop"] == "Instant Replay"


# What it records -----------------------------------------------------------------------------------


def test_choices_list_placed_sprigs_then_picture_sources_a_to_z(ir):
    col = _collection()
    options = ir.capture_options(col)
    assert options[0] == ("sprig:p-frame", "Frame (sprig)")
    names = [label for _, label in options[1:]]
    assert names == ["Alert", "Cam"]  # no sound sources, no sprig placements


def test_a_new_one_starts_on_the_game_then_the_camera(ir):
    col = _collection()
    cls = ir.InstantReplaySource
    col.sources[:] = [SourceConfig(id="cam", kind="camera", name="Cam", settings={}) if s.id == "cam" else s
                      for s in col.sources]
    cam = next(s for s in col.sources if s.kind == "camera")
    assert cls.starts_with(col) == {"capture": f"source:{cam.id}"}
    col.sources.append(SourceConfig(id="game-9", kind="game_capture", name="Game", settings={}))
    assert cls.starts_with(col) == {"capture": "source:game-9"}
    col.sources[:] = [s for s in col.sources if s.kind not in ("camera", "game_capture")]
    assert cls.starts_with(col) == {}  # nothing to replay yet: it asks


def test_the_preview_shows_a_moment_not_an_empty_box(ir):
    picture = ir.InstantReplaySource.sample({})
    assert (picture.width(), picture.height()) == (1280, 720)
    top, low = picture.pixelColor(20, 5), picture.pixelColor(20, 380)
    assert top.blue() > top.red() and low.red() > low.blue()  # a blue sky over a warm horizon, not the other way


def test_sprigs_holding_a_replay_are_left_out(ir):
    col = _collection()
    col.sources.append(SourceConfig(id="rp", kind=ir.KIND, name="Instant Replay"))
    col.scene("p-frame").items.append(col.scene("chat-h").items[0].model_copy(update={"source": "rp"}))
    assert all(not v.startswith("sprig:") for v, _ in ir.capture_options(col))


def test_a_sprig_is_recorded_through_one_of_its_placements_on_a_landscape_canvas(ir):
    col = _collection()
    assert ir.resolve(col, "sprig:p-frame") == ("frame-h", "horizontal")
    assert ir.resolve(col, "source:cam") == ("cam", "horizontal")
    assert ir.resolve(col, "sprig:gone") is None and ir.resolve(col, "") is None


def test_the_view_fills_the_canvas_and_puts_the_corner_pick_in_its_corner(ir):
    col = _collection()
    canvas, scene = ir.view_scene(col, {"capture": "sprig:p-frame", "corner": "source:cam",
                                        "corner_at": "top_left", "corner_size": 25}, "replay-x")
    assert canvas.id == "horizontal" and scene.canvas == "horizontal"
    main, corner = scene.items
    assert main.source == "frame-h" and main.bounds == "fit" and main.bounds_size == (64, 36)
    assert corner.source == "cam" and corner.bounds_size == (16, 9) and corner.bounds_align == "top_left"
    margin = round(36 * 0.035)
    assert (corner.x, corner.y) == (margin, margin)
    with pytest.raises(ValueError, match="pick what to replay"):
        ir.view_scene(col, {"capture": ""}, "replay-x")


def test_the_engine_draws_a_plugins_scene_view(ir):
    from sprigcast.render.engine import Engine

    col = _collection()
    engine = Engine(col)
    canvas, scene = ir.view_scene(col, {"capture": "source:cam"}, "replay-x")
    engine.set_view("replay-x", canvas.id, "scene", scene)
    assert engine._view_scene("replay-x") == (col.canvas("horizontal"), scene)
    assert scene in engine._drawn_scenes(engine._collection)  # what it records stays awake
    engine.set_view("replay-x", None)
    assert "replay-x" not in engine.views


# The look ------------------------------------------------------------------------------------------


def test_the_wipe_covers_the_whole_picture_in_the_middle_and_nothing_at_the_ends(ir):
    size = (320, 180)
    for k in (0.0, 1.0):
        assert ir.wipe_frame(None, size, k, False)[..., 3].max() == 0
    for leaving in (False, True):
        covered = ir.wipe_frame(None, size, ir.COVER_AT, leaving)
        assert covered[..., 3].min() == 255
    assert ir.covered(ir.COVER_AT) and not ir.covered(0.1)
    title = ir.wipe_frame(None, size, ir.COVER_AT, False)
    assert title[..., :3].max() > 200  # REPLAY is drawn while covered (bright text)
    out = ir.wipe_frame(None, size, ir.COVER_AT, True)
    assert out[..., :3].max() < 200  # not on the way out


def test_the_bands_come_in_then_hold_then_leave(ir):
    w, slant = 1000, 100
    leads = [ir.band_lead(k / 100, w, slant) for k in range(101)]
    assert leads == sorted(leads)
    assert ir.band_lead(ir.COVER_AT, w, slant) == w + slant


def test_badge_blends_onto_an_opaque_frame_and_is_cut_to_fit(ir):
    frame = np.zeros((50, 80, 4), dtype=np.uint8)
    frame[..., 3] = 255
    badge = np.zeros((10, 30, 4), dtype=np.uint8)
    badge[..., 1], badge[..., 3] = 128, 128  # half see-through green, premultiplied
    ir.blend(frame, badge, 60, 45)  # hangs off the bottom right
    assert frame[46, 70, 1] == 128 and frame[46, 70, 3] == 255
    assert frame[40, 70, 1] == 0
    ir.blend(frame, badge, -100, -100)  # wholly off: nothing happens


def test_the_bar_says_the_speed_only_when_slowed_and_follows_the_look(ir):
    from sprigcast.core import style

    plain = ir.glass_colours(ir.look_of({}))
    normal, slow = ir.image_array(ir.bar_image(720, 1.0, 20, plain)), ir.image_array(ir.bar_image(720, 0.5, 20, plain))
    assert normal.shape == slow.shape and not np.array_equal(normal, slow)
    neon = ir.glass_colours(ir.look_of(style.apply_look({}, style.LOOKS["Neon"])))
    assert neon["accent"] != plain["accent"]
    assert not np.array_equal(ir.image_array(ir.bar_image(720, 1.0, 20, neon)), normal)


def test_the_bar_fills_its_track_from_the_left(ir):
    frame = np.zeros((720, 1280, 4), dtype=np.uint8)
    track = ir.bar_track(720)
    ir.bar_progress(frame, 100, 100, track, 0.5, (1, 2, 3))
    tx, ty, tw, th = track
    assert tuple(frame[100 + ty + 1, 100 + tx + 5, :3]) == (3, 2, 1)
    assert frame[100 + ty + 1, 100 + tx + tw * 3 // 4, 0] == 0


def test_old_badge_places_still_place_the_bar(ir):
    for at in ("top_left", "top_right", "bottom"):
        x, y = ir.bar_place((1280, 720), (104, 540), at)
        assert 0 <= x and x + 540 <= 1280 + 20 and 0 <= y <= 720


@pytest.mark.parametrize("intro", ["glass", "leaf", "flash", "none"])
def test_every_way_in_starts_see_through_and_ends_on_the_replay(ir, intro):
    size = (320, 180)
    show = ir._Show(None, 5, 0.5, size, None, "bottom", intro)
    show.card = ir.image_array(ir.glass_title(180, True, show.colours))
    replay = np.full((180, 320, 4), 255, dtype=np.uint8)
    in_s, out_s, takes = ir.intro_times(intro)
    if intro == "none":
        assert in_s == out_s == 0
        return
    assert ir.intro_frame(show, None, 0.0)[..., 3].max() < 30  # the stream still shows
    near_end = ir.intro_frame(show, replay, 0.999)
    assert near_end[..., 3].min() >= 250  # the replay has taken over
    assert ir.outro_frame(show, replay, 0.999)[..., 3].max() < 30  # and gives the stream back


def test_glass_drop_is_the_new_default_and_keeps_the_stream_visible(ir):
    assert ir.InstantReplaySource.defaults["intro"] == "glass"
    show = ir._Show(None, 5, 1.0, (320, 180), None)
    show.card = ir.image_array(ir.glass_title(180, False, show.colours))
    middle = ir.intro_frame(show, None, 0.4)
    assert middle[0, 0, 3] < 255  # a veil, not a black screen
    assert middle[90, 160, 3] > 200  # the REPLAY card in the middle


def test_leaf_wipe_takes_the_looks_colours_but_night_canopy_keeps_its_own(ir):
    from sprigcast.core import style

    assert ir.wipe_palette(ir.look_of({})) is None
    neon = ir.wipe_palette(ir.look_of(style.apply_look({}, style.LOOKS["Neon"])))
    assert neon["leaf"] == (255, 61, 242)
    clean = ir.wipe_palette(ir.look_of(style.apply_look({}, style.LOOKS["Clean"])))
    assert sum(clean["deep"]) < 200  # a light Look still hides the cut


# Playing a replay ----------------------------------------------------------------------------------


def _clip(path, seconds=2.0, fps=30, size=(160, 90)):
    from sprigcast.output.replay import ReplayBuffer

    start = 100.0
    buf = ReplayBuffer("replay test", size[0], size[1], fps, 800, "libx264", start, seconds=seconds + 5)
    buf.start()
    for i in range(int(seconds * fps)):
        rgba = np.zeros((size[1], size[0], 4), dtype=np.uint8)
        rgba[..., 0], rgba[..., 3] = (i * 3) % 256, 255
        buf.push_frame(Frame("x", size[0], size[1], rgba.tobytes(), start + i / fps))
        buf.push_audio(np.full((48000 // fps, 2), 0.1, dtype=np.float32))
        while buf._video.qsize() > 10:
            time.sleep(0.001)
    time.sleep(0.3)
    buf.save(path)
    buf.stop()
    return path


@needs_x264
def test_player_decodes_letterboxed_frames_and_slowed_sound(ir, tmp_path):
    path = _clip(tmp_path / "r.mkv")
    with av.open(str(path)) as f:  # the encoder may still hold the newest frames: go by what was saved
        times = [float(fr.pts * fr.time_base) for fr in f.decode(video=0)]
    whole = times[-1] - times[0]
    player = ir.Player(path, (200, 200), speed=0.5, skip_to=1.0).start()
    assert player.wait_first(5)
    pictures = []
    while not player.finished():
        picture = player.take(1e9)
        if picture is not None:
            pictures.append(picture)
        time.sleep(0.001)
    assert player.error is None
    assert whole - 1.1 <= player.length <= whole - 0.9  # all but the first second
    assert pictures and pictures[0].shape == (200, 200, 4)
    assert tuple(pictures[0][0, 0]) == (ir.DEEP[2], ir.DEEP[1], ir.DEEP[0], 255)  # letterbox
    sound = sum(len(a) for a in player.audio)
    assert sound > 48000 * 2 * player.length * 0.8  # sound at half speed lasts about twice as long


class FakeEngine:
    def __init__(self, collection):
        self._collection = collection
        self.taps, self.views, self.mixer = {}, {}, self
        self.audio = []

    def set_view(self, name, canvas_id=None, kind="bloom", ref=None):
        if canvas_id is None:
            self.views.pop(name, None)
        else:
            self.views[name] = (canvas_id, kind, ref)

    def add_frame_tap(self, cid, cb, nv12_size=None):
        self.taps.setdefault(cid, []).append(cb)

    def remove_frame_tap(self, cid, cb):
        self.taps[cid].remove(cb)

    def add_tap(self, cb, tracks=("stream",)):
        self.audio.append(cb)

    def remove_tap(self, cb):
        self.audio.remove(cb)


def _wait(test, seconds=10.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if test():
            return True
        time.sleep(0.01)
    return False


@needs_x264
def test_from_tapped_frames_to_a_replay_on_screen_and_back(ir, tmp_path, monkeypatch):
    import tempfile

    from sprigcast.output import recorder

    monkeypatch.setattr(recorder, "resolve_codec", lambda enc=None, streaming=False: "libx264")
    monkeypatch.setattr(tempfile, "gettempdir", lambda: str(tmp_path))
    monkeypatch.setattr(ir, "IN_S", 0.2)
    monkeypatch.setattr(ir, "OUT_S", 0.2)
    col = _collection()
    for canvas in col.canvases:
        canvas.width, canvas.height = 320, 180
    col.sources.append(SourceConfig(id="rp", kind=ir.KIND, name="Instant Replay"))
    engine = FakeEngine(col)
    source = ir.InstantReplaySource("rp", {**ir.InstantReplaySource.defaults, "capture": "source:cam", "seconds": 5})
    source.engine = engine
    assert source.play() == "Instant Replay isn't on air."
    source.start()
    assert _wait(lambda: source._buffer is not None)
    assert engine.views["replay-rp"][1] == "scene"
    buf = source._buffer
    tap = engine.taps["view:replay-rp"][0]
    start = buf.start_time
    for i in range(90):
        tap(Frame("view:replay-rp", 320, 180, np.full((180, 320, 4), 255, np.uint8).tobytes(), start + i / 30))
        engine.audio[0](np.full((1600, 2), 0.1, dtype=np.float32))
        while buf._video.qsize() > 10:
            time.sleep(0.001)
    assert _wait(lambda: source.ready_seconds >= 1.0)
    assert source.play(seconds=2) is None
    assert source.play() == "A replay is already playing."
    assert _wait(lambda: source._show is not None)
    first = source.video_frame()  # the wipe starts
    assert first is not None and first.shape == (720, 1280, 4)
    phases = set()
    sound = 0.0
    while source._show is not None:
        frame = source.video_frame()
        if source._show is not None:
            phases.add(source._show.phase)
        sound += float(np.abs(source.read_block(256)).sum())
        if frame is not None and source._show is not None:
            assert frame.shape == (720, 1280, 4)
        elif frame is not None:  # the end: a tiny see-through picture
            assert frame.shape == (2, 2, 4) and not frame.any()
        time.sleep(0.004)
        assert len(phases) < 5
    assert {"in", "play", "out"} <= phases
    assert sound > 0
    assert [what for what, _ in source.outbox] == ["started", "ended"]
    assert source.outbox[1][1]["reason"] == "ended"
    assert not source.busy
    kept = list((tmp_path / "SprigCast").glob("replay-*.mkv"))
    assert len(kept) == 1  # kept a while for Save This Replay
    col.recording.folder = str(tmp_path / "Videos")
    saved = source.save_replay("Instant Replay")
    assert saved.parent == tmp_path / "Videos" / "Clips" and saved.name.startswith("Replay Instant Replay ")
    assert _wait(lambda: saved.exists() and saved.stat().st_size == kept[0].stat().st_size)
    assert _wait(lambda: [what for what, _ in source.outbox] == ["started", "ended", "saved"])
    assert source.outbox[2][1] == {"file": str(saved)}
    source._keep_file(None)
    monkeypatch.setattr(ir, "KEEP_LAST_S", 0.05)
    source._keep_file(kept[0])  # (again, now with a short wait)
    assert _wait(lambda: not list((tmp_path / "SprigCast").glob("replay-*.mkv")))  # then tidied away
    source.sleep()  # off air: the encoder stays a while (KEEP_WARM_S), then stops keeping replays
    assert source.play() == "Instant Replay isn't on air."
    source.wake()  # back on air within that time: the same encoder goes on, nothing new is opened
    assert _wait(lambda: source._want) and source._buffer is buf
    time.sleep(0.05)
    assert source._buffer is buf and engine.views["replay-rp"][1] == "scene"
    source.KEEP_WARM_S = 0.05
    source.sleep()
    assert _wait(lambda: source._buffer is None)
    assert "replay-rp" not in engine.views and not engine.taps["view:replay-rp"] and not engine.audio


def test_actions_and_hotkey_say_why_when_it_cannot_play(ir, app):
    from sprigcast.control.native import ApiError, NativeApi

    col = _collection()
    api = NativeApi(Host(col))
    with pytest.raises(ApiError, match="Add Instant Replay"):
        api.run("replay.play", {})
    col.sources.append(SourceConfig(id="rp", kind=ir.KIND, name="Instant Replay"))
    with pytest.raises(ApiError, match="isn't on air"):
        api.run("replay.play", {})
    with pytest.raises(ApiError):
        api.run("replay.play", {"speed": 3})
    assert api.run("replay.stop", {}) == {"stopped": []}
    from sprigcast import plugin_hooks

    assert ("plugin:replay:rp", "Instant Replay") in plugin_hooks.hotkey_actions(col)
    said = []
    plugin_hooks.run_hotkey(api, "plugin:replay:rp", said.append)
    assert said == ["Instant Replay isn't on air."]


def test_names_and_ids_from_apps_become_the_choice_and_unknown_ones_are_refused(ir):
    from sprigcast.control.native import ApiError, NativeApi

    col = _collection()
    assert ir.pick_ref(col, "Cam") == "source:cam"
    assert ir.pick_ref(col, "cam") == "source:cam"  # an id, or the name in any case
    assert ir.pick_ref(col, "frame") == "sprig:p-frame"  # a sprig's name wins
    assert ir.pick_ref(col, "source:Alert") == "source:alert"
    assert ir.pick_ref(col, "sprig:p-frame") == "sprig:p-frame" and ir.pick_ref(col, "") == ""
    with pytest.raises(ValueError, match="no sprig or source called 'Camera'"):
        ir.pick_ref(col, "Camera")
    with pytest.raises(ValueError, match="no picture"):
        ir.pick_ref(col, "Mic")
    assert ir.resolve(col, "Cam") == ("cam", "horizontal")  # settings saved as a name still work
    col.sources.append(SourceConfig(id="rp", kind=ir.KIND, name="Instant Replay"))
    api = NativeApi(Host(col))
    with pytest.raises(ApiError, match="no sprig or source called 'Camera'"):
        api.run("source.set", {"source": "rp", "settings": {"capture": "Camera"}})
    assert col.source("rp").settings.get("capture") is None  # nothing was kept
    out = api.run("source.set", {"source": "rp", "settings": {"capture": "Frame", "corner": "Cam"}})
    assert out["settings"]["capture"] == "sprig:p-frame" and out["settings"]["corner"] == "source:cam"
    with pytest.raises(ApiError, match="no sprig or source"):
        api.run("source.new", {"name": "Replay 2", "kind": ir.KIND, "settings": {"capture": "Nope"}})


def test_a_bad_pick_says_what_it_was_when_it_tries_to_play(ir):
    col = _collection()
    with pytest.raises(ValueError, match="'Camera'"):
        ir.view_scene(col, {"capture": "Camera"}, "replay-x")
    engine = FakeEngine(col)
    source = ir.InstantReplaySource("rp", {**ir.InstantReplaySource.defaults, "capture": "Camera"})
    source.engine = engine
    source._want, source._gen = True, 1
    source._arm_now(1)
    assert source._buffer is None and "Camera" in source.status
    assert source.play() == "Instant Replay: There's no sprig or source called 'Camera'."


# The overhaul: vertical twin, More Angles, Save This Replay, chat --------------------------------------------


class FakeBuffer:
    """Stands in for ReplayBuffer when only arming is checked (no encoder opened)."""

    made: list = []

    def __init__(self, name, width, height, fps, rate, codec, start, seconds, container, out_size=None, tracks=()):
        self.name, self.out_size, self.codec, self.running = name, out_size, codec, False
        self.buffered_seconds = 10.0
        self.tracks = tracks
        FakeBuffer.made.append(self)

    def start(self):
        self.running = True

    def stop(self):
        self.running = False

    def push_frame(self, frame):
        pass

    def push_audio(self, block):
        pass

    def gpu_size(self, *a):
        return None


@pytest.fixture
def fake_buffers(monkeypatch):
    from sprigcast.output import recorder, replay

    FakeBuffer.made = []
    monkeypatch.setattr(replay, "ReplayBuffer", FakeBuffer)
    monkeypatch.setattr(recorder, "resolve_codec", lambda enc=None, streaming=False: "h264_nvenc")
    return FakeBuffer.made


def _leader_and_twin(ir, col, **settings):
    col.sources.append(SourceConfig(id="rp", kind=ir.KIND, name="Instant Replay"))
    col.sources.append(SourceConfig(id="rp-v", kind=ir.KIND, name="Instant Replay (vertical)",
                                    settings={"follows": "rp"}))
    leader = ir.InstantReplaySource("rp", {**ir.InstantReplaySource.defaults, "capture": "source:cam", **settings})
    twin = ir.InstantReplaySource("rp-v", {"follows": "rp"})
    engine = FakeEngine(col)
    leader.engine = twin.engine = engine
    return leader, twin, engine


def test_a_vertical_twin_shows_its_leaders_replay_fitted_and_keeps_nothing(ir, fake_buffers):
    col = _collection()
    leader, twin, engine = _leader_and_twin(ir, col)
    assert ir.InstantReplaySource.tall_twin == (ir.TALL_W, ir.TALL_H)
    assert twin.size == (1080, 1920) and twin.out_size == (720, 1280) and leader.size == (1920, 1080)
    assert twin.look["capture"] == "source:cam" and twin.fitted
    leader.start()
    twin.start()
    assert _wait(lambda: leader._buffer is not None)
    time.sleep(0.1)
    assert twin._buffer is None and len(fake_buffers) == 1  # no second encoder
    assert engine.views["replay-rp"][0] == "horizontal"
    assert twin.ready_seconds == 10.0  # its leader's
    leader.stop()
    twin.stop()


def test_a_vertical_twin_of_its_own_records_the_vertical_canvas(ir, fake_buffers):
    col = _collection()
    leader, twin, engine = _leader_and_twin(ir, col, vertical="own")
    assert not twin.fitted
    leader.start()
    twin.start()
    assert _wait(lambda: leader._buffer is not None and twin._buffer is not None)
    assert engine.views["replay-rp"][0] == "horizontal" and engine.views["replay-rp-v"][0] == "vertical"
    assert twin._buffer.out_size[0] < twin._buffer.out_size[1]  # portrait
    leader.update({**leader.settings, "vertical": "fit"})  # the leader's change re-arms its twin: it lets go
    assert _wait(lambda: twin._buffer is None)
    leader.stop()
    twin.stop()


def test_more_angles_keep_one_more_buffer_each_and_none_without_a_graphics_card_encoder(ir, fake_buffers, monkeypatch):
    col = _collection()
    source = ir.InstantReplaySource("rp", {**ir.InstantReplaySource.defaults, "capture": "source:cam",
                                           "angle_2": "source:alert"})
    engine = FakeEngine(col)
    source.engine = engine
    source.start()
    assert _wait(lambda: source._buffer is not None and len(source._angles) == 1)
    assert "replay-rp-2" in engine.views and engine.taps["view:replay-rp-2"]
    assert source.status == "ok"
    source.KEEP_WARM_S = 0
    source.sleep()
    assert _wait(lambda: source._buffer is None and not source._angles)
    assert "replay-rp-2" not in engine.views and not engine.audio
    from sprigcast.output import recorder

    monkeypatch.setattr(recorder, "resolve_codec", lambda enc=None, streaming=False: "libx264")
    source.wake()
    assert _wait(lambda: source._buffer is not None)
    assert not source._angles and "graphics-card" in source.status
    source.stop()


def test_the_next_angle_wipes_in_when_one_ends_and_a_stop_drops_the_rest(ir, tmp_path):
    source = ir.InstantReplaySource("rp", {**ir.InstantReplaySource.defaults})
    source._want = True

    class Player:
        stopped = 0

        def stop(self):
            Player.stopped += 1

    def show(angle):
        made = ir._Show(Player(), 5.0, 1.0, (1280, 720), None)
        made.angle, made.path = angle, tmp_path / f"a{angle}.mkv"
        made.path.write_bytes(b"x")
        return made

    first, second, third = show(1), show(2), show(3)
    source._show, source._busy = first, True
    source._next.extend([second, third])
    source._finish(first)
    assert source._show is second and second.phase == "in" and source.busy
    assert source._kept[0] == first.path  # the first angle stays for Save This Replay
    second.reason = "stopped"
    source._finish(second)
    assert source._show is None and not source.busy and not source._next and Player.stopped == 3
    assert [what for what, _ in source.outbox] == ["ended"]
    source.stop()


def test_save_and_status_actions_and_the_save_hotkey(ir, app, fake_buffers, tmp_path):
    from sprigcast import plugin_hooks
    from sprigcast.control.native import ApiError, NativeApi

    col = _collection()
    col.recording.folder = str(tmp_path)
    leader, twin, engine = _leader_and_twin(ir, col)
    host = Host(col)
    host.source_instance = {"rp": leader, "rp-v": twin}.get
    api = NativeApi(host)
    with pytest.raises(ApiError, match="isn't on air"):
        api.run("replay.save", {})
    hotkeys = plugin_hooks.hotkey_actions(col)
    assert ("plugin:replay-save:rp", "Save This Replay") in hotkeys
    assert not any("rp-v" in hid for hid, _ in hotkeys)  # a twin plays with its leader: no hotkeys of its own
    leader.start()
    twin.start()
    assert _wait(lambda: leader._buffer is not None and leader._want and twin._want)
    saved = []
    leader._buffer.save = lambda path, *a, **k: saved.append(path) or path.write_bytes(b"clip")
    out = api.run("replay.save", {})
    assert len(out["files"]) == 1 and out["files"][0].startswith(str(tmp_path / "Clips" / "Replay Instant Replay "))
    assert _wait(lambda: ("saved", {"file": out["files"][0]}) in leader.outbox)
    status = api.run("replay.status", {})["replays"]
    assert [r["sourceId"] for r in status] == ["rp"] and status[0]["onAir"] and status[0]["ready"] == 10.0
    leader.stop()
    twin.stop()


def test_chat_plays_it_for_those_allowed_after_its_cooldown(ir, monkeypatch):
    from sprigcast.chat import ChatMessage
    from sprigcast.chat.feed import CHAT_READERS, FEED

    source = ir.InstantReplaySource("rp", {**ir.InstantReplaySource.defaults, "capture": "source:cam"})
    assert ir.KIND not in CHAT_READERS  # chat isn't read for it until Chat Can Play It is on
    source.update({**source.settings, "chat_on": True, "cooldown": 30})
    assert ir.KIND in CHAT_READERS
    source._want = True
    played = []
    monkeypatch.setattr(source, "play", lambda *a, **k: played.append(1))
    ir._CHAT_SEEN[:] = [None, None]
    FEED.push(ChatMessage("twitch", "early", "!replay", badges=("moderator",)))
    assert ir.read_chat(now=100.0) == []  # what chat said before it could hear isn't read
    FEED.push(ChatMessage("twitch", "viewer", "!replay"))  # not a mod
    FEED.push(ChatMessage("twitch", "mod", "!Replay please", badges=("moderator",)))
    assert ir.read_chat(now=100.0) == ["rp"] and len(played) == 1
    FEED.push(ChatMessage("twitch", "mod", "!replay", badges=("moderator",)))
    assert ir.read_chat(now=110.0) == []  # cooling down
    assert source.cooldown_left_at(110.0) == 20.0
    source._chat_at = time.monotonic() - 31
    FEED.push(ChatMessage("twitch", "mod", "!replay", badges=("moderator",)))
    assert ir.read_chat() == ["rp"] and len(played) == 2
    source.stop()
    assert ir.KIND not in CHAT_READERS


def test_a_replay_saved_by_hand_shows_the_windows_saved_note(ir, app, monkeypatch):
    from PySide6.QtWidgets import QWidget

    class Window(QWidget):
        said = []

        def _saved_note(self, title, folder=None, **more):
            self.said.append((title, more))

    from PySide6.QtWidgets import QApplication

    window = Window()
    window.show()
    # (main's full run: a window left over from another test, hidden, was told instead) only windows on screen
    hidden = Window()
    hidden.said = []  # its own list: a note told to it is not counted as told to the window
    monkeypatch.setattr(QApplication, "topLevelWidgets", staticmethod(lambda: [hidden, window]))
    ir._saved_note({"file": "/clips/Replay.mkv"})
    ir._saved_note({"file": "", "error": "disk full"})
    assert window.said[0] == ("Replay saved", {"file": "/clips/Replay.mkv"})
    assert window.said[1][0] == "Couldn't save the replay" and window.said[1][1]["kind"] == "warn"
    window.close()
