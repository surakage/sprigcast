"""File pickers open in the user's own folders, not SprigCast's app folder (Ubuntu test PC, build 48)."""
import os

from sprigcast.app.open_folder import pick_start


def test_a_picked_file_stays_and_an_empty_one_starts_in_a_real_folder(tmp_path):
    assert pick_start(str(tmp_path / "a.mp4"), "video") == str(tmp_path / "a.mp4")
    for kind in ("video", "sound", "image", ""):
        start = pick_start("  ", kind)
        assert start and os.path.isdir(start) and start != os.getcwd()
