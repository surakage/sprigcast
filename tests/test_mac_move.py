"""User 2026-11-30: a better way into Applications than a note. A Mac copy that can't update where it is
(opened from Downloads, so macOS runs a read-only copy, or from the disk image) offers to move itself and start
again from Applications (row 138)."""

from __future__ import annotations

import sys

from sprigcast import update_unix
from sprigcast.app import mac_move, restart

TRANSLOCATED = "/private/var/folders/x/T/AppTranslocation/ABC/d/SprigCast.app/Contents/Resources/python/bin/py"


def test_offered_only_on_a_mac_that_moving_would_fix(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "platform", "darwin")
    assert mac_move.should_offer(TRANSLOCATED)
    assert not mac_move.should_offer(str(tmp_path / "src" / ".venv" / "bin" / "python"))  # run from source
    monkeypatch.setattr(sys, "platform", "linux")
    assert not mac_move.should_offer(TRANSLOCATED)


def test_move_puts_the_new_app_in_place_of_the_old_and_clears_the_download_mark(tmp_path):
    app = tmp_path / "Downloads" / "SprigCast.app"
    (app / "Contents").mkdir(parents=True)
    (app / "Contents" / "new").write_text("new")
    folder = tmp_path / "Applications"
    (folder / "SprigCast.app" / "Contents").mkdir(parents=True)
    (folder / "SprigCast.app" / "Contents" / "old").write_text("old")
    ran = []

    def run(command, **kw):
        ran.append(command[0])
        if command[0].endswith("ditto"):
            import shutil

            shutil.copytree(command[1], command[2])

    moved = mac_move.move(app, folder, run=run)
    assert moved == folder / "SprigCast.app"
    assert (moved / "Contents" / "new").exists() and not (moved / "Contents" / "old").exists()
    assert sorted(p.name for p in folder.iterdir()) == ["SprigCast.app"]  # nothing left over
    assert ran == ["/usr/bin/ditto", "/usr/bin/xattr"]


def test_the_account_s_own_applications_when_the_system_one_cant_be_written(tmp_path, monkeypatch):
    locked = tmp_path / "Applications"
    locked.mkdir()
    monkeypatch.setattr(mac_move.os, "access", lambda path, mode: False)
    assert mac_move.destination(locked, home=tmp_path / "me") == tmp_path / "me" / "Applications"


def test_it_starts_again_from_the_moved_copy():
    assert restart.restart_command(argv=["x"], frozen=False, launcher="", mac_app="/Applications/SprigCast.app") == [
        "/usr/bin/open", "-n", "/Applications/SprigCast.app"]
    assert update_unix.MOVE_TO_APPLICATIONS
