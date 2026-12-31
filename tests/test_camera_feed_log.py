"""The engine's camera reader says in the log when a camera goes away and when it comes back (PC test 2026-11-19:
an unplugged Facecam came back with nothing in the log)."""

from __future__ import annotations

import logging
from types import SimpleNamespace

import numpy as np
import pytest

from sprigcast import sprigcore
from sprigcast.sources import camera


def test_a_camera_going_and_coming_back_is_logged(monkeypatch, caplog):
    feed = camera._Feed("cam", {"name": "Test cam", "width": 64, "height": 48, "fps": 30})
    said = iter(["starting", "ok", "camera disconnected, retrying: I/O error", "camera not available, retrying",
                 "ok", "ok"])

    class Player:
        def __init__(self, playing=True):
            pass

        def set_picture(self, *a):
            pass

        def set_device(self, *a):
            pass

        def set_shrink(self, *a):
            pass

        def info(self):
            text = next(said, None)
            if text is None:
                feed._stop.set()
                text = "ok"
            return SimpleNamespace(faulted=False, status_text=text, width=64, height=48)

        def close(self):
            pass

    monkeypatch.setattr(sprigcore, "MediaPlayer", Player)
    monkeypatch.setattr(camera, "_engine_choices", lambda f, d: ("lavfi", [("x", "")]))
    monkeypatch.setattr(feed._restart, "wait", lambda t: None)
    caplog.set_level(logging.INFO, logger=camera.log.name)
    feed._run_engine(camera.CameraDevice(0, "Test cam", ""))
    lines = [r.getMessage() for r in caplog.records if "Test cam" in r.getMessage()]
    assert lines[1:] == ["cam: 'Test cam' went away: camera disconnected, retrying: I/O error",
                         "cam: 'Test cam' is back (64x48)"]
    assert feed.status == "capturing 64x48"


def test_a_camera_gone_a_while_is_looked_up_again(monkeypatch, caplog):
    """Row 131 (the PC, 2026-11-29): the HD60 X dropped out and came back under a new device path; the engine kept
    trying the old path's modes and the picture stayed black until SprigCast restarted. Gone past LOST_LOOK_AGAIN_S,
    the feed now restarts, finding the camera and choosing its modes afresh."""
    feed = camera._Feed("cam", {"name": "HD60", "width": 64, "height": 48, "fps": 30})
    clock = iter([100.0, 100.0, 105.0, 105.0, 111.0, 111.0])
    monkeypatch.setattr(camera.time, "monotonic", lambda: next(clock, 200.0))

    class Player:
        def __init__(self, playing=True):
            pass

        def set_picture(self, *a):
            pass

        def set_device(self, *a):
            pass

        def set_shrink(self, *a):
            pass

        def info(self):
            return SimpleNamespace(faulted=False, status_text="camera disconnected, retrying: I/O error", width=0,
                                   height=0)

        def close(self):
            pass

    monkeypatch.setattr(sprigcore, "MediaPlayer", Player)
    monkeypatch.setattr(camera, "_engine_choices", lambda f, d: ("lavfi", [("x", "")]))
    monkeypatch.setattr(feed._restart, "wait", lambda t: None)
    monkeypatch.setattr(feed, "_signal_came", lambda *a: False)
    caplog.set_level(logging.INFO, logger=camera.log.name)
    feed._run_engine(camera.CameraDevice(0, "HD60", ""))
    assert feed._restart.is_set()
    assert any("still gone after 10 s: looking it up again" in r.getMessage() for r in caplog.records)


@pytest.mark.parametrize("lit_after,reopened", [(6.0, False), (40.0, True)])
def test_a_card_dark_only_while_it_starts_is_not_opened_again(monkeypatch, caplog, lit_after, reopened):
    """The PC's card (builds 12 to 14) blinked 6 to 7 s after every start: dark while it started, then lit, it was
    closed and opened again at the same size. A signal that comes later still reads its sizes afresh."""
    feed = camera._Feed("cam", {"name": "HD60", "width": 64, "height": 48, "fps": 30})
    feed.modes_seen = [("pixel_format", "nv12", 128, 96, 60.0, 60.0)]
    now = [100.0]
    monkeypatch.setattr(camera.time, "monotonic", lambda: now[0])

    class Player:
        def __init__(self, playing=True):
            pass

        def __getattr__(self, name):
            return lambda *a: None

        def info(self):
            return SimpleNamespace(faulted=False, status_text="ok", width=128, height=96)

        def video_frame(self):
            level = 180 if now[0] - 100.0 >= lit_after else 0
            return np.full((8, 8, 4), level, np.uint8), "RGBA"

    def wait(_t):
        now[0] += 0.25
        if now[0] > 160.0:
            feed._stop.set()

    monkeypatch.setattr(sprigcore, "MediaPlayer", Player)
    monkeypatch.setattr(camera, "_engine_choices", lambda f, d: ("lavfi", [("x", "")]))
    monkeypatch.setattr(feed._restart, "wait", wait)
    monkeypatch.setattr(camera, "_listed_at", {"video=HD60": 99.0, "video=Other": 99.0})
    caplog.set_level(logging.INFO, logger=camera.log.name)
    feed._run_engine(camera.CameraDevice(0, "HD60", ""))
    assert feed._restart.is_set() is reopened
    said = " ".join(r.getMessage() for r in caplog.records)
    assert ("was given a signal" in said) is reopened and ("it stays open" in said) is not reopened
    assert set(camera._listed_at) == ({"video=Other"} if reopened else {"video=HD60", "video=Other"})


def test_reports_name_each_capture_device_and_how_it_opened(monkeypatch):
    """User 2026-11-27: track which capture devices testers use. The tester report and the stream report carry a
    Capture devices section: the device, the mode asked for, what it gave and what it offers."""
    from sprigcast.app import tester_report

    monkeypatch.setattr(camera, "_captures_seen", {})
    monkeypatch.setattr(sprigcore, "camera_said", [])
    assert camera.capture_lines() == ["Capture devices:", "  none opened since SprigCast started"]
    modes = [("pixel_format", "yuyv422", 1280, 720, 5.0, 60.0), ("vcodec", "mjpeg", 640, 480, 5.0, 60.0)]
    feed = SimpleNamespace(opened_with=None, given=(1280, 720), backend="Engine (FFmpeg)", modes_seen=modes,
                           _mode=lambda: (1280, 720, 30))
    camera._note_capture(feed, "fifine Video Capture")
    sprigcore.camera_said.append("media: the camera gives 1280x720 yuyv422 at 30 fps")
    lines = tester_report.capture_lines()
    assert lines[0] == "Capture devices:"
    assert lines[1] == ("  fifine Video Capture: asked 1280x720 at 30 fps, gives 1280x720, read by Engine (FFmpeg); "
                        "offers 640x480 mjpeg up to 60 fps; 1280x720 yuyv422 up to 60 fps")
    assert lines[2] == "  the engine said: the camera gives 1280x720 yuyv422 at 30 fps"
    # Python reading it: the mode that opened says the format and rate
    feed.opened_with, feed.given, feed.backend = {"video_size": "640x480", "framerate": "30", "vcodec": "mjpeg"}, None, "FFmpeg"
    camera._note_capture(feed, "fifine Video Capture")
    assert "gives 640x480 mjpeg at 30 fps, read by FFmpeg" in camera.capture_lines()[1]
