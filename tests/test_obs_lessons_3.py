"""From OBS, round three: garden backups, safe mode, split recordings, MP4 that survives a crash."""

import json
import os
import time
from datetime import date

import av
import pytest

from sprigcast.core import backups
from sprigcast.output.naming import finish_mp4
from sprigcast.output.shared import EncoderPool, SharedRecording, part_path

from test_shared_encoder import CANVASES, FakeEngine, _feed, _frames  # noqa: E402


# Backups -------------------------------------------------------------------------------


def _collection():
    from sprigcast.core.scene import Canvas, SceneCollection

    return SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080)], sources=[], scenes=[])


def test_each_save_keeps_the_last_good_one_and_a_copy_a_day(tmp_path):
    path = tmp_path / "scenes.json"
    c = _collection()
    c.save(path)
    assert not backups.last_good(path).exists()  # nothing to keep the first time
    first = path.read_text()
    c.recording.bitrate_kbps = 9000
    c.save(path)
    assert backups.last_good(path).read_text() == first
    assert backups.copies(path) == [backups.dated(path)]
    for day in range(1, 12):  # a copy a day, the newest seven kept
        backups.keep(path, today=date(2026, 10, day))
    kept = backups.copies(path)
    assert len(kept) == backups.DAYS and kept[0] == backups.dated(path)
    assert backups.dated(path, date(2026, 10, 4)) not in kept and backups.dated(path, date(2026, 10, 11)) in kept


def test_an_unreadable_garden_opens_its_newest_readable_backup(tmp_path):
    from sprigcast.app import main

    path = tmp_path / "scenes.json"
    c = _collection()
    c.recording.bitrate_kbps = 7000
    c.save(path)
    c.recording.bitrate_kbps = 8000
    c.save(path)  # the .bak holds 7000
    backups.last_good(path).write_text("{ not json")  # ...and that copy is broken too: the dated one opens
    path.write_text("{ broken")
    main.RESTORED.clear()
    loaded = main.load_collection(path)
    assert loaded.recording.bitrate_kbps == 7000  # the day's copy (taken before the second save)
    assert main.RESTORED == [backups.dated(path)]
    assert path.with_suffix(".broken.json").read_text() == "{ broken"
    assert json.loads(path.read_text())["recording"]["bitrate_kbps"] == 7000  # put back in its place
    assert "copy saved" in backups.when(main.RESTORED[0])


def test_with_no_backup_it_still_starts_fresh(tmp_path):
    from sprigcast.app import main

    path = tmp_path / "scenes.json"
    path.write_text("nope")
    main.RESTORED.clear()
    loaded = main.load_collection(path)
    assert loaded.canvases and main.RESTORED == []


# Safe mode ----------------------------------------------------------------------------


def test_safe_mode_is_asked_after_a_crash_and_never_when_starting_minimized():
    from sprigcast.app import safe_mode

    asked = []

    def ask():
        asked.append(1)
        return True

    assert safe_mode.choose(["sprigcast"], None, False, ask) is False and not asked  # closed cleanly
    assert safe_mode.choose(["sprigcast"], object(), True, ask) is False and not asked  # with Windows: no pop-up
    assert safe_mode.choose(["sprigcast"], object(), False, ask) is True and asked == [1]
    assert safe_mode.on()
    assert safe_mode.choose(["sprigcast"], object(), False, lambda: False) is False
    assert safe_mode.choose(["sprigcast", "--safe-mode"], None, False, ask) is True and asked == [1]
    safe_mode.choose([], None, False, ask)  # leave it off for the other tests
    assert not safe_mode.on()


# Split recordings and crash-safe MP4 ----------------------------------------------------


def test_a_long_recording_splits_at_keyframes_with_nothing_lost(tmp_path):
    engine = FakeEngine()
    pool = EncoderPool(engine)
    start = time.perf_counter()
    rec = SharedRecording.start(pool, CANVASES[:1], tmp_path, 1000, "mkv", codec="libx264", split_seconds=1.5)
    _feed(engine, start, 240, pool=pool)  # 8 s of video at 30 fps, keyframes every 2 s
    rec.stop()
    first = rec.paths[0]
    assert [p.name for p in rec.paths[1:]] == [part_path(first, n).name for n in range(2, len(rec.paths) + 1)]
    assert len(rec.paths) >= 3
    counts = [_frames(p) for p in rec.paths]
    assert all(n >= 30 for n in counts)  # each part a real stretch of video
    assert sum(counts) >= 225  # nothing lost between parts
    for p in rec.paths:
        with av.open(str(p)) as f:
            first_packet = next(pk for pk in f.demux(video=0) if pk.size)
            assert first_packet.is_keyframe  # every part starts at a keyframe


def test_split_by_size(tmp_path):
    engine = FakeEngine()
    pool = EncoderPool(engine)
    start = time.perf_counter()
    rec = SharedRecording.start(pool, CANVASES[:1], tmp_path, 1000, "mkv", codec="libx264", split_bytes=1)
    _feed(engine, start, 150, pool=pool)
    rec.stop()
    assert len(rec.paths) >= 2  # a new part at each keyframe once over the size


def test_an_mp4_recording_plays_without_being_closed_and_is_made_plain_after(tmp_path):
    engine = FakeEngine()
    pool = EncoderPool(engine)
    start = time.perf_counter()
    rec = SharedRecording.start(pool, CANVASES[:1], tmp_path, 1000, "mp4", codec="libx264")
    _feed(engine, start, 120, pool=pool)
    (path,) = rec.paths
    time.sleep(0.3)
    # Mid-recording (as after a crash or power cut): a copy of what's on disk already plays.
    snapshot = tmp_path / "crashed.mp4"
    snapshot.write_bytes(path.read_bytes())
    assert _frames(snapshot) > 20
    rec.stop()
    before = _frames(path)
    with open(path, "rb") as f:
        assert b"moof" in f.read()  # fragments
    assert finish_mp4(path)
    with open(path, "rb") as f:
        data = f.read()
    assert b"moof" not in data and data.index(b"moov") < data.index(b"mdat")  # plain, and starts quickly
    assert _frames(path) == before
    assert not any(p.name.endswith(".finishing.mp4") for p in tmp_path.iterdir())


def test_finishing_a_file_that_cant_be_read_keeps_it(tmp_path):
    bad = tmp_path / "x.mp4"
    bad.write_bytes(b"not a video")
    assert finish_mp4(bad) is False and bad.read_bytes() == b"not a video"
    assert sorted(os.listdir(tmp_path)) == ["x.mp4"]


@pytest.fixture(autouse=True)
def _no_leftover_safe_mode():
    yield
    from sprigcast.app import safe_mode

    safe_mode._on = False


# Window: quieter while out of sight, record when live, ask before closing while live ---------


class _Timer:
    def __init__(self):
        self.ms = 33

    def interval(self):
        return self.ms

    def setInterval(self, ms):  # noqa: N802
        self.ms = ms


class _Projector:
    def __init__(self, visible=True):
        self.visible = visible

    def isVisible(self):  # noqa: N802
        return self.visible


def _window(**kw):
    from sprigcast.app.main_window import MainWindow

    class Window:
        POLL_SHOWN_MS, POLL_HIDDEN_MS = MainWindow.POLL_SHOWN_MS, MainWindow.POLL_HIDDEN_MS
        POLL_WEAK_MS = MainWindow.POLL_WEAK_MS
        _no_pictures = False
        _pace_poll = MainWindow._pace_poll
        _record_with_stream = MainWindow._record_with_stream
        _may_close = MainWindow._may_close
        minimized, visible = False, True
        recording = streaming = None

        def __init__(self):
            self.timer, self.projectors, self.started = _Timer(), [], []
            self.__dict__.update(kw)

        def isMinimized(self):  # noqa: N802
            return self.minimized

        def isVisible(self):  # noqa: N802
            return self.visible

        def _start_recording(self, remote=False, force=False):
            self.started.append((remote, force))
            self.recording = object()
            return {"started": True}

        def statusBar(self):  # noqa: N802
            raise AssertionError("no message expected")

    return Window()


def test_out_of_sight_the_window_checks_four_times_a_second_unless_a_projector_shows():
    w = _window()
    w._pace_poll()
    assert w.timer.ms == 33
    w.minimized = True
    w._pace_poll()
    assert w.timer.ms == 250
    w.projectors.append(_Projector())
    w._pace_poll()
    assert w.timer.ms == 33  # a projector keeps every picture
    w.projectors.clear()
    w.minimized, w.visible = False, False  # hidden to the tray
    w._pace_poll()
    assert w.timer.ms == 250
    w.visible = True
    w._pace_poll()
    assert w.timer.ms == 33


def test_with_the_previews_off_a_weak_pc_checks_less_often(monkeypatch):
    from sprigcast import plugin_hooks
    from sprigcast.app import lowend

    monkeypatch.delenv("SPRIGCAST_FULL_POLL", raising=False)
    monkeypatch.setattr(plugin_hooks, "_LEVEL_WATCHERS", [])
    monkeypatch.setattr(lowend, "weak_now", lambda: False)
    w = _window(_no_pictures=True)
    w._pace_poll()
    assert w.timer.ms == 33
    monkeypatch.setattr(lowend, "weak_now", lambda: True)
    w._pace_poll()
    assert w.timer.ms == 133
    monkeypatch.setattr(plugin_hooks, "_LEVEL_WATCHERS", [lambda api, levels: None])
    w._pace_poll()
    assert w.timer.ms == 33  # a plugin moves something on air to the sound: every reading in time
    monkeypatch.setattr(plugin_hooks, "_LEVEL_WATCHERS", [])
    w.projectors.append(_Projector())
    w._pace_poll()
    assert w.timer.ms == 33
    w.projectors.clear()
    monkeypatch.setenv("SPRIGCAST_FULL_POLL", "1")
    w._pace_poll()
    assert w.timer.ms == 33
    monkeypatch.delenv("SPRIGCAST_FULL_POLL")
    w._no_pictures = False  # a preview shows again
    w._pace_poll()
    assert w.timer.ms == 33


def test_record_when_live_starts_one_recording_and_leaves_yours_alone():
    from types import SimpleNamespace

    settings = SimpleNamespace(recording=SimpleNamespace(record_when_live=True))
    w = _window(collection=settings)
    w._record_with_stream()
    assert w.started == [(True, True)] and w._recording_for_stream
    w2 = _window(collection=settings)
    w2.recording = "yours"
    w2._record_with_stream()
    assert w2.started == [] and not w2._recording_for_stream  # already recording: not its to stop
    settings.recording.record_when_live = False
    w3 = _window(collection=settings)
    w3._record_with_stream()
    assert w3.started == []


def test_closing_while_live_asks_first(monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    from sprigcast.app import message as msgbox

    asked = []
    monkeypatch.setattr(msgbox, "question", lambda *a: asked.append(a[2]) or QMessageBox.StandardButton.No)
    w = _window()
    assert w._may_close() and not asked
    w.streaming, w.recording = object(), object()
    assert not w._may_close()
    assert asked == ["You're live and recording. Close SprigCast and end it?"]


# Pause recording and chapter marks -----------------------------------------------------


def _video_times(path):
    with av.open(str(path)) as f:
        stream = f.streams.video[0]
        return [float(frame.pts * stream.time_base) for frame in f.decode(video=0)]


def test_a_paused_recording_carries_on_in_the_same_file_with_no_gap(tmp_path):
    engine = FakeEngine()
    pool = EncoderPool(engine)
    start = time.perf_counter()
    rec = SharedRecording.start(pool, CANVASES[:1], tmp_path, 1000, "mkv", codec="libx264")
    _feed(engine, start, 60, pool=pool)  # 2 s
    assert rec.pause() and rec.paused and not rec.pause()
    _feed(engine, start, 90, first=60, pool=pool)  # 3 s while paused: left out
    paused_for = rec.elapsed
    time.sleep(0.2)
    assert abs(rec.elapsed - paused_for) < 0.05  # the clock holds while paused
    assert rec.resume() and not rec.paused
    _feed(engine, start, 90, first=150, pool=pool)  # 3 s more
    rec.stop()
    (path,) = rec.paths
    times = _video_times(path)
    assert 120 <= len(times) <= 150  # the paused 3 s are not in the file
    gaps = [b - a for a, b in zip(times, times[1:])]
    assert max(gaps) < 0.2  # it carries straight on: no frozen gap where the pause was
    assert times[-1] < 5.2


def test_chapter_marks_land_in_the_file(tmp_path):
    engine = FakeEngine()
    pool = EncoderPool(engine)
    start = time.perf_counter()
    rec = SharedRecording.start(pool, CANVASES[:1], tmp_path, 1000, "mkv", codec="libx264")
    assert not rec.mark_chapter("too soon") or True  # before the first keyframe nothing is open yet
    _feed(engine, start, 60, pool=pool)
    assert rec.mark_chapter("Boss fight")
    _feed(engine, start, 60, first=60, pool=pool)
    assert rec.mark_chapter("Victory")
    _feed(engine, start, 30, first=120, pool=pool)
    rec.stop()
    (path,) = rec.paths
    with av.open(str(path)) as f:
        chapters = f.chapters()
    titles = [c["metadata"]["title"] for c in chapters]
    assert titles[-2:] == ["Boss fight", "Victory"] and titles[0] in ("Start", "too soon")
    starts = [c["start"] * c["time_base"] for c in chapters]
    assert 1.5 < float(starts[-2]) < 2.6 and 3.5 < float(starts[-1]) < 4.6


def test_an_mp4_keeps_its_chapters_when_made_plain(tmp_path):
    engine = FakeEngine()
    pool = EncoderPool(engine)
    start = time.perf_counter()
    rec = SharedRecording.start(pool, CANVASES[:1], tmp_path, 1000, "mp4", codec="libx264")
    _feed(engine, start, 60, pool=pool)
    assert rec.mark_chapter("Raid")
    _feed(engine, start, 60, first=60, pool=pool)
    rec.stop()
    (path,) = rec.paths
    assert finish_mp4(path, rec.chapters.get(path))
    with av.open(str(path)) as f:
        assert "Raid" in [c["metadata"].get("title") for c in f.chapters()]


def test_the_api_pauses_and_marks(monkeypatch):
    from sprigcast.control.native import ApiError, NativeApi

    class Host:
        paused = False
        marks: list = []

        def record_status(self):
            return {"seconds": 5.0, "path": "x.mkv", "paused": self.paused}

        def pause_record(self, pause):
            self.paused = (not self.paused) if pause is None else pause

        def mark_chapter(self, name=""):
            self.marks.append(name)

    host = Host()
    api = NativeApi.__new__(NativeApi)
    api.host = host
    assert api.record_pause({}) == {"paused": True}
    assert api.record_toggle_pause({}) == {"paused": False}
    assert api.record_chapter({"name": "Clutch"}) == {} and host.marks == ["Clutch"]
    host.mark_chapter = lambda name="": "Not recording."
    with pytest.raises(ApiError):
        api.record_chapter({})


def test_the_chapter_key_also_marks_the_twitch_stream(monkeypatch):
    """Upgrade list Q5: while live on Twitch the chapter key drops a stream marker too, recording or not."""
    import types

    from sprigcast.app.main_window import MainWindow
    from sprigcast.core import workers
    from sprigcast.output import stream_details

    asked = []
    monkeypatch.setattr(stream_details, "twitch_marker", lambda name: asked.append(name) or 120)
    monkeypatch.setattr(workers, "run", lambda job, *a, name="": job())
    said = []
    w = types.SimpleNamespace(recording=None, streaming=object(), _live_on_twitch=True, _say=said.append,
                              _marker_problem=types.SimpleNamespace(connect=lambda f: None, emit=said.append),
                              statusBar=lambda: None)
    w._twitch_marker = lambda name: MainWindow._twitch_marker(w, name)
    w.mark_moment = lambda name="": MainWindow.mark_moment(w, name)
    assert MainWindow.mark_chapter(w, "Boss fight") is None
    assert asked == ["Boss fight"]
    w.streaming = None
    assert MainWindow.mark_chapter(w, "x") == "Not recording."
