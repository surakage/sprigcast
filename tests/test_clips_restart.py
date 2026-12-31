"""Clips off and on again (new settings, a new path) while the last encoder is still stopping: the window doesn't wait
for it (Dew, build 16: ending.join held a switch to Main 840 ms with the memory map)."""

import logging
import threading
from types import SimpleNamespace

from sprigcast.app.main_window import MainWindow


class _Window(SimpleNamespace):
    _toggle_replay = MainWindow._toggle_replay
    _clips_when_ended = MainWindow._clips_when_ended
    _restart_clips_if_changed = MainWindow._restart_clips_if_changed


def _window(monkeypatch, ending):
    from sprigcast.app import features, main_window

    monkeypatch.setattr(features, "on", lambda name: True)
    later = []
    monkeypatch.setattr(main_window.QTimer, "singleShot", lambda ms, owner, fn: later.append(fn))
    started = []
    monkeypatch.setattr(main_window.SharedReplay, "start", lambda *a, **k: started.append(1) or SimpleNamespace(
        stop=lambda: ending))
    w = _Window(replay=None, _clips_ending=ending, collection=SimpleNamespace(recording=SimpleNamespace(
        replay_seconds=30, bitrate_kbps=6000, container="mp4", encoder="x264", short_side=0)),
        encoders=None, live_side=SimpleNamespace(set_clip=lambda *a: None),
        statusBar=lambda: SimpleNamespace(showMessage=lambda *a: None))
    w._clip_canvases = lambda: ["h"]
    w._set_encoder_tracks = w._wake_up = w._rest_soon = lambda: None
    w._clips_folder = lambda: "x"
    w._clip_stream_encoders = lambda: ()
    return w, later, started


def test_clips_start_once_the_last_encoder_has_stopped_not_on_the_window(monkeypatch):
    stop = threading.Event()
    ending = threading.Thread(target=stop.wait, daemon=True)
    ending.start()
    w, later, started = _window(monkeypatch, ending)
    w._toggle_replay(True)
    assert started == [] and len(later) == 1  # no join: it looks again in 50 ms
    later.pop()()
    assert started == [] and len(later) == 1
    stop.set()
    ending.join(2)
    later.pop()()
    assert started == [1] and w.replay is not None


def test_off_again_before_the_last_encoder_stopped_stays_off(monkeypatch):
    stop = threading.Event()
    ending = threading.Thread(target=stop.wait, daemon=True)
    ending.start()
    w, later, started = _window(monkeypatch, ending)
    w._toggle_replay(True)
    w._toggle_replay(False)
    stop.set()
    ending.join(2)
    later.pop()()
    assert started == [] and w.replay is None


def test_a_restart_that_holds_the_window_says_so(monkeypatch, caplog):
    from sprigcast.app import main_window

    w, _later, _started = _window(monkeypatch, None)
    w.replay = object()
    w._clip_key = lambda: "new"
    import time

    w._toggle_replay = lambda on: time.sleep(0.13)  # off, then on: 260 ms
    with caplog.at_level(logging.INFO, logger=main_window.log.name):
        MainWindow._restart_clips_if_changed(w, "old")
    assert "clips restarted for new settings or a new path: held the window" in caplog.text
