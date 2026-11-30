"""A Mac copy opened from Downloads or the disk image offers to move itself to Applications and start again from
there (user 2026-11-30: "find a better solution" than a note saying to move it). Run from Downloads, macOS starts
a downloaded app from a read-only copy (App Translocation), so Check for updates could only open the download
page (Mac build 29, row 138). Once moved, updates install in place."""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
import sys
from pathlib import Path

log = logging.getLogger(__name__)

DECLINED = "mac/move_declined"  # "No" once: not asked again (the update pop-up still says why)
APP_NAME = "SprigCast.app"


def should_offer(executable: str | None = None) -> bool:
    """A Mac app that can't update where it is, for a reason moving it fixes (translocated, the disk image)."""
    if sys.platform != "darwin":
        return False
    from sprigcast import update_unix

    return update_unix.MOVE_TO_APPLICATIONS in update_unix.why_not(executable)


def destination(system: Path = Path("/Applications"), home: Path | None = None) -> Path:
    """/Applications when this account can write it (an administrator's can), else the account's own."""
    if os.access(system, os.W_OK):
        return system
    own = (home or Path.home()) / "Applications"
    own.mkdir(parents=True, exist_ok=True)
    return own


def move(app: Path, folder: Path, run=subprocess.run) -> Path:
    """Copy the app into folder (ditto keeps its links and signature), put it in place of any SprigCast.app there,
    and clear the download mark so macOS doesn't start it from a read-only copy again. Returns the new app."""
    target = folder / APP_NAME
    fresh, old = folder / ".SprigCast.app.new", folder / ".SprigCast.app.old"
    for leftover in (fresh, old):
        shutil.rmtree(leftover, ignore_errors=True)
    run(["/usr/bin/ditto", str(app), str(fresh)], check=True, capture_output=True, timeout=600)
    if target.exists():
        target.rename(old)
    fresh.rename(target)
    shutil.rmtree(old, ignore_errors=True)
    run(["/usr/bin/xattr", "-dr", "com.apple.quarantine", str(target)], check=False, capture_output=True, timeout=60)
    return target


def offer(window) -> None:
    """Once at start on a Mac: ask, move, and start again from Applications."""
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication

    from sprigcast import update_unix
    from sprigcast.app import message as msgbox
    from sprigcast.core.lang import tr

    if not should_offer() or getattr(window, "streaming", None) is not None or getattr(window, "recording", None):
        return  # never closes a stream or recording; asked at the next start
    settings = QSettings()
    if settings.value(DECLINED, False, type=bool):
        return
    log.info("mac move: offering to move SprigCast to Applications (%s)", update_unix.why_not())
    answer = msgbox.question(window, tr("Move to Applications"),
                             tr("Move SprigCast to your Applications folder? It then updates itself in place."),
                             default=msgbox.Button.Yes)
    if answer != msgbox.Button.Yes:
        settings.setValue(DECLINED, True)
        log.info("mac move: not now (not asked again)")
        return
    app = update_unix.app_dir()
    try:
        folder = destination()
        moved = move(app, folder)
    except (OSError, subprocess.SubprocessError) as exc:
        log.warning("mac move: couldn't move it (%s)", exc)
        msgbox.warning(window, tr("Move to Applications"),
                       tr("SprigCast couldn't move itself. Drag it into Applications in Finder."))
        return
    log.info("mac move: moved to %s; starting from there", "Applications" if folder == Path("/Applications")
             else "your Applications")
    from sprigcast.app.restart import start_after_exit

    app_obj = QApplication.instance()
    app_obj.setProperty("sprigcast_restart", True)
    app_obj.setProperty("sprigcast_restart_waiting", start_after_exit(mac_app=str(moved)))
    window.close()
