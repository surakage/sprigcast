"""Stopping a recording doesn't hold the window (PC test 2026-11-17: 583 ms without an answer while
Recorder.stop waited for its thread on the UI thread)."""

from __future__ import annotations

import os
import threading
import time
import types
import typing

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")


class SlowEncoder:
    def __init__(self):
        self.stopped_on = None

    def stop(self):
        time.sleep(0.3)  # frames still queued being written, the file closing
        self.stopped_on = threading.current_thread()


class Session:
    def __init__(self):
        self.enc = SlowEncoder()
        self.asked = []

    def stop(self, later=None):
        self.asked.append(later)
        if later is None:
            self.enc.stop()
        else:
            later.append(self.enc)


class Signal:
    def __init__(self):
        self.slots = []

    def connect(self, slot):
        self.slots.append(slot)

    def emit(self, *args):
        for slot in self.slots:
            slot(*args)


def window(monkeypatch):
    from sprigcast import plugin_hooks
    from sprigcast.app.main_window import MainWindow

    monkeypatch.setattr(plugin_hooks, "output_changed", lambda *a, **k: None)
    done = []
    w = types.SimpleNamespace(recording=Session(), _say=lambda text: None, _side_status=lambda *a: None,
                              live_side=types.SimpleNamespace(set_recording=lambda on: None),
                              _record_finished=Signal(), done=done)
    w._recording_stopped = lambda session, low_disk=False: done.append((session, low_disk,
                                                                        session.enc.stopped_on is not None))
    w._stop_recording = types.MethodType(MainWindow._stop_recording, w)
    w._wait_for_stopped_recording = types.MethodType(MainWindow._wait_for_stopped_recording, w)
    return w


def test_stop_returns_at_once_and_finishes_on_another_thread(monkeypatch):
    w = window(monkeypatch)
    session = w.recording
    began = time.perf_counter()
    w._stop_recording()
    assert time.perf_counter() - began < 0.15  # the window is free while the file closes
    assert w.recording is None and w.done == []
    w._record_stopping.join(5)
    assert w.done == [(session, False, True)]  # told once, after the encoder had stopped
    assert session.enc.stopped_on is not threading.current_thread()


def test_closing_waits_for_the_file(monkeypatch):
    w = window(monkeypatch)
    session = w.recording
    w._stop_recording(wait=True)
    assert session.asked == [None] and w.done == [(session, False, True)]
    assert session.enc.stopped_on is threading.current_thread()


def test_the_next_recording_waits_for_the_last_ones_files(monkeypatch):
    w = window(monkeypatch)
    session = w.recording
    w._record_finished = Signal()  # its word never arrives (SprigCast is closing): the wait wraps it up itself
    w._record_finished_wired = True
    w._stop_recording(low_disk=True)
    assert w.done == []
    w._wait_for_stopped_recording()
    assert w.done == [(session, True, True)]


def test_saving_a_clip_answers_with_the_names_and_says_saved_later(monkeypatch):
    """The clip's files are written on another thread (1.3 s with the window waiting, PC 2026-11-17)."""
    from pathlib import Path

    from sprigcast.app.main_window import MainWindow

    said, told = [], []
    paths = [Path("Clips/a horizontal.mkv"), Path("Clips/a vertical.mkv")]

    class Replay:
        def save_later(self, done):
            self.done = done
            return paths

    w = types.SimpleNamespace(
        replay=Replay(), _clip_written=Signal(), statusBar=lambda: types.SimpleNamespace(
            showMessage=lambda text, ms=0: said.append(text)),
        _saved_note=lambda *a, **k: told.append("note"), _tidy_saves=lambda: None,
        live_side=types.SimpleNamespace(clip_saved=lambda n: told.append(("side", n))),
        control=types.SimpleNamespace(replay_saved=lambda p: told.append(("event", list(p)))))
    w._clip_saved = types.MethodType(MainWindow._clip_saved, w)
    assert MainWindow._save_replay(w) == paths  # what the Control API answers with
    assert said == ["Saving clip…"] and told == []  # nothing says "saved" before it is
    w.replay.done(paths, [])
    assert said[-1].startswith("Saved clip: ") and ("event", paths) in told and ("side", 2) in told
    told.clear()
    w.replay.done([], ["horizontal: disk full"])
    assert "disk full" in said[-1] and told == []  # no clip.saved event for a clip that wasn't


def test_a_file_on_an_encoder_that_keeps_running_ends_off_the_ui_thread():
    """The replay buffer or a stream keeps the encoder: its file ends at the next keyframe, which held the
    window 185 ms on the PC (2026-11-18). stop() only asks; the waiting goes in `later`."""
    from sprigcast.output.shared import SharedRecording

    class Keeps:
        dropped = eased = 0

        def __init__(self):
            self.asked, self.waited = [], False

        def stop_file(self, timeout=10.0, wait=True):
            self.asked.append(wait)

        def file_finished(self, timeout=10.0):
            time.sleep(0.3)
            self.waited = True

    class Pool:
        released: typing.ClassVar[list] = []

        def users(self, canvas_id):
            return {"recording", "replay"}

        def release(self, user, canvas_id, later=None):
            self.released.append((user, canvas_id))

    enc = Keeps()
    session = SharedRecording(Pool(), [("h", enc)], [])
    later: list = []
    began = time.perf_counter()
    session.stop(later)
    assert time.perf_counter() - began < 0.15 and enc.asked == [False] and not enc.waited
    for item in later:
        item.stop()
    assert enc.waited and Pool.released == [("recording", "h")]


@pytest.mark.parametrize("ending", [".mkv", ".mp4"])
def test_a_finished_recording_is_let_go(tmp_path, monkeypatch, ending):
    """(soak, 12-31) what carried "the file is whole" back to the window was never deleted, and through it every
    finished recording's encoders stayed until SprigCast closed: 6 sound encoders and 5 locks more each time."""
    import gc
    import weakref

    from PySide6.QtCore import QCoreApplication, QEvent
    from test_build_easy import _window

    from sprigcast.output import naming

    monkeypatch.setattr(naming, "finish_mp4", lambda path, chapters=None: None)
    _col, w = _window(tmp_path, monkeypatch, "SprigCastLetsGo")

    class Finished:
        errors, dropped, elapsed, chapters = [], 0, 12.0, {}
        paths = [tmp_path / f"one{ending}"]

    try:
        monkeypatch.setattr(w, "repot", lambda files, delete=False, then=None: then([]))
        session = Finished()
        gone = weakref.ref(session)
        w._rec_note_for = session
        w._recording_stopped(session)
        del session
        until = time.monotonic() + 5
        while gone() is not None and time.monotonic() < until:
            QCoreApplication.processEvents()
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
            gc.collect()
        assert gone() is None
    finally:
        w.close()
