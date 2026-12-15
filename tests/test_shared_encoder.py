import threading
import time

import av
import numpy as np
import pytest

from sprigcast.output.shared import EncoderPool, SharedRecording, SharedReplay
from sprigcast.render.engine import Frame

pytestmark = pytest.mark.skipif("libx264" not in av.codecs_available, reason="needs libx264 in PyAV")


class FakeEngine:
    def __init__(self):
        self.taps, self.audio = {}, []
        self.mixer = self

    def add_frame_tap(self, cid, cb, nv12_size=None):
        self.taps.setdefault(cid, []).append(cb)

    def remove_frame_tap(self, cid, cb):
        self.taps[cid].remove(cb)

    def add_tap(self, cb, tracks=("stream",)):
        self.audio.append(cb)

    def remove_tap(self, cb):
        self.audio.remove(cb)


class C:
    def __init__(self, cid, w, h):
        self.id, self.width, self.height, self.fps = cid, w, h, 30


CANVASES = [C("horizontal", 64, 36), C("vertical", 36, 64)]


def _wait_open(pool, timeout=10.0):
    # Frames that arrive while an encoder is still opening are let go on purpose (only the newest
    # couple are kept), so under a loaded CPU a slow open would cost the first frame or two.
    end = time.monotonic() + timeout
    while any(enc._opening for enc in list(pool.encoders.values())) and time.monotonic() < end:
        time.sleep(0.005)


def _feed(engine, start, frames, first=0, pool=None, fed=None):
    if pool is not None:
        _wait_open(pool)
    for i in range(first, first + frames):
        # Faster than real time, so let the encoders keep up: these tests are about what lands in files.
        while pool is not None and any(enc._video.qsize() > 5 for enc in list(pool.encoders.values())):
            time.sleep(0.002)
        for c in CANVASES:
            for cb in engine.taps.get(c.id, []):
                cb(Frame(c.id, c.width, c.height, bytes(c.width * c.height * 4), start + 0.01 + i / 30))
        for cb in engine.audio:
            cb(np.zeros((1600, 2), dtype=np.float32))
        if fed is not None:
            fed.append(i)
        time.sleep(0.005)
    time.sleep(0.3)


def _frames(path):
    with av.open(str(path)) as f:
        return sum(1 for _ in f.decode(video=0))


def test_recording_and_replay_share_one_encoder_per_canvas(tmp_path):
    engine = FakeEngine()
    pool = EncoderPool(engine)
    replay = SharedReplay.start(pool, CANVASES, tmp_path, 10, 800, codec="libx264")
    t = time.perf_counter()  # after the start: frames stamped before an encoder starts are skipped
    _feed(engine, t, 30, pool=pool)
    rec = SharedRecording.start(pool, CANVASES, tmp_path, 800, codec="libx264")
    # Still one encoder (and one tap) per canvas
    assert len(pool.encoders) == 2 and all(len(engine.taps[c.id]) == 1 for c in CANVASES) and len(engine.audio) == 2
    _feed(engine, t, 45, first=30, pool=pool)
    # The replay buffer keeps the encoder running, so frames keep coming while the file finishes
    fed = []
    feeder = threading.Thread(target=_feed, args=(engine, t, 60, 75, pool), kwargs={"fed": fed})
    feeder.start()
    rec.stop()
    during = len(fed)  # frames that reached the encoder while the file was finishing
    feeder.join()
    assert rec.errors == []
    for path in rec.paths:
        n = _frames(path)
        # Keyframe asked for at the start to the one at the end: the 45 before stop, plus at most what arrived while
        # it finished and the few already queued. A fixed 65 failed on a slow runner (68, twice, 2026-12-03).
        assert 44 <= n <= 45 + during + 6, (n, during)
    clips = replay.save()
    assert all(_frames(p) >= 120 for p in clips)  # the replay spans before, during and after the recording
    replay.stop()
    assert pool.encoders == {} and all(not taps for taps in engine.taps.values()) and engine.audio == []


def test_recording_alone_then_again(tmp_path):
    engine = FakeEngine()
    pool = EncoderPool(engine)
    rec = SharedRecording.start(pool, CANVASES, tmp_path / "a", 800, codec="libx264")
    _wait_open(pool)
    t = time.perf_counter()  # after the start: frames stamped before an encoder starts are skipped
    _feed(engine, t, 20, pool=pool)
    rec.stop()
    assert pool.encoders == {}
    assert [_frames(p) for p in rec.paths] == [20, 20]
    rec2 = SharedRecording.start(pool, CANVASES[:1], tmp_path / "b", 800, codec="libx264")
    _wait_open(pool)
    _feed(engine, time.perf_counter(), 10, pool=pool)
    rec2.stop()
    assert rec2.errors == [] and _frames(rec2.paths[0]) == 10, _frames(rec2.paths[0])


def test_recording_can_be_saved_smaller_than_the_canvas(tmp_path):
    engine = FakeEngine()
    pool = EncoderPool(engine)
    rec = SharedRecording.start(pool, CANVASES, tmp_path, 800, codec="libx264", short_side=18)
    assert {cid: (e.out_width, e.out_height) for cid, e in pool.encoders.items()} == {
        "horizontal": (32, 18), "vertical": (18, 32)}
    _feed(engine, time.perf_counter(), 10, pool=pool)
    rec.stop()
    assert rec.errors == []
    for path in rec.paths:
        with av.open(str(path)) as f:
            stream = f.streams.video[0]
            assert sorted((stream.width, stream.height)) == [18, 32]


class TrackEngine(FakeEngine):
    """Feeds each tap the tracks it asked for: recording 0.5, voice 0.25, clips 0.125 (constant tones)."""

    LEVEL = {"stream": 0.0625, "recording": 0.5, "voice": 0.25, "clips": 0.125}

    def add_tap(self, cb, tracks=("stream",)):
        def feed(_block, cb=cb, tracks=tracks):
            blocks = tuple(np.full((1600, 2), self.LEVEL[t], dtype=np.float32) for t in tracks)
            cb(blocks[0] if len(blocks) == 1 else blocks)
        feed.cb = cb
        self.audio.append(feed)

    def remove_tap(self, cb):
        self.audio = [f for f in self.audio if f.cb != cb]


def _audio_tracks(path):
    with av.open(str(path)) as f:
        out = []
        for stream in f.streams.audio:
            f.seek(0)
            frames = [fr.to_ndarray() for fr in f.decode(stream)]
            level = float(np.median(np.abs(np.concatenate(frames, axis=1)))) if frames else 0.0
            out.append((stream.metadata.get("title", ""), round(level, 2)))
        return out


def test_recordings_carry_a_voice_track_and_clips_their_own_sound(tmp_path):
    engine = TrackEngine()
    pool = EncoderPool(engine)
    pool.voice_track = True
    replay = SharedReplay.start(pool, CANVASES[:1], tmp_path, 10, 800, codec="libx264")
    rec = SharedRecording.start(pool, CANVASES[:1], tmp_path, 800, codec="libx264")
    assert pool.encoders["horizontal"].tracks == ("recording", "voice", "clips")
    _feed(engine, time.perf_counter(), 40, pool=pool)
    clip = replay.save()[0]
    feeder = threading.Thread(target=_feed, args=(engine, time.perf_counter(), 20, 40, pool))
    feeder.start()
    rec.stop()
    feeder.join()
    replay.stop()
    assert rec.errors == []
    assert _audio_tracks(rec.paths[0]) == [("Everything", 0.5), ("Voice", 0.25)]
    assert _audio_tracks(clip) == [("", 0.12)]


def test_without_the_voice_track_a_recording_has_one_sound(tmp_path):
    engine = TrackEngine()
    pool = EncoderPool(engine)
    rec = SharedRecording.start(pool, CANVASES[:1], tmp_path, 800, codec="libx264")
    _feed(engine, time.perf_counter(), 20, pool=pool)
    rec.stop()
    assert [level for _, level in _audio_tracks(rec.paths[0])] == [0.5]


def test_starting_a_recording_doesnt_wait_for_the_encoder_to_open(tmp_path, monkeypatch):
    """Each start_file used to wait for its new encoder to open and take the request: 270 ms of the window
    not answering on the PC (2026-11-16) when recording and clips started together."""
    from sprigcast.output import replay

    engine = FakeEngine()
    pool = EncoderPool(engine)
    real_open = replay.ReplayBuffer._open

    def slow_open(self):
        time.sleep(0.5)  # an encoder that takes a while to open
        return real_open(self)

    monkeypatch.setattr(replay.ReplayBuffer, "_open", slow_open)
    began = time.perf_counter()
    rec = SharedRecording.start(pool, CANVASES, tmp_path / "a", 800, codec="libx264")
    assert time.perf_counter() - began < 0.3  # handed over, not waited for
    _wait_open(pool)
    _feed(engine, time.perf_counter(), 20, pool=pool)
    rec.stop()
    assert rec.errors == [] and [_frames(p) for p in rec.paths] == [20, 20]


def test_stopping_a_recording_can_leave_the_wait_to_another_thread(tmp_path):
    """PC test 2026-11-17: the window didn't answer for 583 ms when a recording stopped (Recorder.stop joined
    its thread there). With `later`, stop() only unhooks the encoder and hands it over; whoever waits for the
    file to close does so on a thread of their own."""
    pytest.importorskip("av")
    from sprigcast.output.shared import EncoderPool, SharedRecording

    engine = TrackEngine()
    pool = EncoderPool(engine)
    rec = SharedRecording.start(pool, CANVASES[:1], tmp_path, 800, codec="libx264")
    enc = pool.encoders["horizontal"]
    assert enc.wait_open(30)
    _feed(engine, time.perf_counter(), 40, pool=pool)
    later: list = []
    began = time.perf_counter()
    rec.stop(later)
    assert time.perf_counter() - began < 0.25  # nothing waited for the encoder
    assert later == [enc] and pool.encoders == {} and enc.running  # unhooked, still finishing its file
    for waiting in later:
        waiting.stop()
    assert not enc.running and rec.errors == []
    assert rec.paths and rec.paths[0].stat().st_size > 0


def test_a_clip_is_saved_without_waiting_for_its_file(tmp_path):
    """PC test 2026-11-17 (heavy run): saving a clip held the window 1.3 s, and the encoder encoded nothing
    meanwhile. save_later() only asks each encoder what the clip holds and writes the files on its own thread."""
    engine = FakeEngine()
    pool = EncoderPool(engine)
    replay = SharedReplay.start(pool, CANVASES, tmp_path, 10, 800, codec="libx264")
    t = time.perf_counter()
    _feed(engine, t, 90, pool=pool)
    answered = threading.Event()
    result: list = []

    def done(written, problems):
        result.extend([written, problems, threading.current_thread()])
        answered.set()

    paths = replay.save_later(done)
    assert len(paths) == 2 and len({p.name for p in paths}) == 2  # the names are known at once
    _feed(engine, t, 30, first=90, pool=pool)  # the encoders go on encoding while the files are written
    assert answered.wait(20)
    written, problems, thread = result
    assert problems == [] and written == paths and thread is not threading.current_thread()
    assert all(_frames(p) >= 30 for p in paths)
    both = replay.save()  # the waiting way still works (plugins use it)
    assert all(_frames(p) >= 30 for p in both)
    replay.stop()


def test_a_clip_that_cant_be_written_says_so(tmp_path):
    engine = FakeEngine()
    pool = EncoderPool(engine)
    replay = SharedReplay.start(pool, CANVASES[:1], tmp_path, 10, 800, codec="libx264")
    _feed(engine, time.perf_counter(), 60, pool=pool)
    enc = replay.buffers[0]
    enc.write_clip = lambda path, snapshot, container=None: (_ for _ in ()).throw(OSError("disk full"))
    answered = threading.Event()
    result: list = []
    replay.save_later(lambda written, problems: (result.extend([written, problems]), answered.set()))
    assert answered.wait(20)
    assert result[0] == [] and result[1] == ["horizontal: disk full"]
    replay.stop()


def test_turning_clips_off_stops_the_encoder_on_its_own_thread(tmp_path, monkeypatch):
    """Clips off: the window's thread only lets the encoder go; its stop (queued frames, the file of kept
    seconds deleted: 314 ms on the PC) runs on a thread of its own. A recording that still uses it keeps it."""
    import threading

    from sprigcast.output.shared import CanvasEncoder

    stopped_on = []
    real = CanvasEncoder.stop

    def stop(self, *a, **k):
        stopped_on.append(threading.current_thread().name)
        return real(self, *a, **k)

    monkeypatch.setattr(CanvasEncoder, "stop", stop)
    engine = FakeEngine()
    pool = EncoderPool(engine)
    replay = SharedReplay.start(pool, CANVASES[:1], tmp_path, 10, 800, codec="libx264")
    thread = replay.stop()
    assert thread is not None and not pool.encoders
    thread.join(10)
    assert not thread.is_alive() and stopped_on == ["clips-end"]

    replay = SharedReplay.start(pool, CANVASES[:1], tmp_path, 10, 800, codec="libx264")
    assert replay.stop(wait=True) is None and stopped_on[-1] == threading.current_thread().name

    replay = SharedReplay.start(pool, CANVASES[:1], tmp_path, 10, 800, codec="libx264")
    rec = SharedRecording.start(pool, CANVASES[:1], tmp_path, 800, codec="libx264")
    assert replay.stop() is None and len(stopped_on) == 2  # the recording keeps the encoder
    rec.stop()


def test_a_clip_keeps_the_tracks_picked_for_clips_each_its_own(tmp_path):
    """User 2026-12-14: "if I want my game and mic only to be in the clip, so I set those tracks"."""
    engine = TrackEngine()
    engine.LEVEL = {**TrackEngine.LEVEL, "vod": 0.375}
    pool = EncoderPool(engine)
    pool.recording_tracks = ("recording",)
    pool.clip_tracks = ("vod", "voice")  # tracks 2 and 3, not in recordings
    pool.track_titles = {"vod": "Game", "voice": "Mic"}
    replay = SharedReplay.start(pool, CANVASES[:1], tmp_path, 10, 800, codec="libx264")
    assert pool.encoders["horizontal"].tracks == ("recording", "vod", "voice", "clips")
    _feed(engine, time.perf_counter(), 40, pool=pool)
    clip = replay.save()[0]
    replay.stop()
    got = _audio_tracks(clip)
    assert [t for t, _ in got] == ["Game", "Mic"]
    assert [lvl for _, lvl in got] == pytest.approx([0.38, 0.25], abs=0.02)  # encoders round a hair differently
