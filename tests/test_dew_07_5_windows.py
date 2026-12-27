"""Dew's 0.7 build 5 window checks on the PC (2026-12-27)."""
import os
import time
from pathlib import Path
from types import SimpleNamespace


def test_the_inspector_says_the_size_the_leaf_really_gets():
    """"1080p" was said for a camera whose picture came in at 1280x720."""
    from sprigcast.app.names import status_summary

    assert status_summary("capturing 1920x1080 @ 30", (1920, 1080)) == "1080p30"
    assert status_summary("capturing 1920x1080 @ 30", (1280, 720)) == "1080p30 → 720p30"
    assert status_summary("capturing 1920x1080 @ 30", None) == "1080p30"


def test_the_record_menu_shows_the_newest_finished_recording_while_one_is_written(tmp_path):
    """"No Recordings Yet" during the run's first recording, with older files in the folder."""
    from sprigcast.app.record_menu import newest_video

    old, now = tmp_path / "old.mkv", tmp_path / "now.mkv"
    old.write_bytes(b"x")
    now.write_bytes(b"x")
    os.utime(old, (time.time() - 60, time.time() - 60))
    assert newest_video(tmp_path) == now
    assert newest_video(tmp_path, (now,)) == old
    assert newest_video(tmp_path, (now, old)) is None


def test_a_capture_card_keeps_its_name_after_its_device_is_picked():
    """A Capture Card whose device name is brand and model only came in as "Camera", and so did its sound."""
    from sprigcast.app.main_window import MainWindow

    config = SimpleNamespace(kind="camera", name="Capture Card",
                             settings={"blank": True, "name": "Elgato HD60 X", "path": "x", "only": "card"})
    MainWindow._name_after_pick(None, config, "Capture Card")
    assert config.name == "Capture Card"
    cam = SimpleNamespace(kind="camera", name="Camera", settings={"blank": True, "name": "Logitech C920", "path": "y",
                                                                   "only": "camera"})
    MainWindow._name_after_pick(None, cam, "Camera")
    assert cam.name == "Camera"

