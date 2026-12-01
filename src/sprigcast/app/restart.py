"""Settings' Restart now: start SprigCast again the way the app starts, once this copy has closed."""

from __future__ import annotations

import logging
import os
import sys

log = logging.getLogger(__name__)


def restart_command(argv: list[str] | None = None, frozen: bool | None = None, launcher: str | None = None,
                    mac_app: str | None = None) -> list[str]:
    """How to start SprigCast again: the same program and arguments, without --safe-mode.

    The Linux download starts through its SprigCast script (it picks the graphics libraries and says where the
    app lives), and a Mac's through SprigCast.app: a restart goes the same way, as a click on the app would, not
    straight to the Python inside (Ubuntu test PC, build 25, row 120: Restart now closed and nothing came back)."""
    argv = list(sys.argv if argv is None else argv)
    frozen = getattr(sys, "frozen", False) if frozen is None else frozen
    if frozen:
        return [sys.executable, *(a for a in argv[1:] if a != "--safe-mode")]
    args = [a for a in argv[1:] if a != "--safe-mode"]
    if launcher is None:
        from sprigcast.app.linux_desktop import LAUNCHER_ENV

        launcher = os.environ.get(LAUNCHER_ENV) or None
    if launcher and os.path.isfile(launcher) and os.access(launcher, os.X_OK):
        return [launcher, *args]
    if mac_app is None and sys.platform == "darwin":
        from sprigcast import update_unix

        found = update_unix.app_dir()
        mac_app = str(found) if found is not None else None
    if mac_app:
        return ["/usr/bin/open", "-n", mac_app, *(["--args", *args] if args else [])]
    return [sys.executable, *(a for a in argv if a != "--safe-mode")]


AFTER_EXIT = r"""
pid="$1"; shift
echo "$(date '+%F %T') waiting for SprigCast ($pid) to close"
waited=0
while kill -0 "$pid" 2>/dev/null; do
  sleep 0.25; waited=$((waited + 1))
  if [ "$waited" -ge 240 ]; then echo "$(date '+%F %T') it didn't close in 60 s: not starting another"; exit 1; fi
done
echo "$(date '+%F %T') closed; starting $1"
exec "$@" >/dev/null 2>&1
"""
HELPER_LOG = "restart-helper.log"  # in the logs folder: what the waiting shell did (row 120), not the new copy's
# own output (it has its own log: build 30 had its whole stdout pile up here)


def start_after_exit(mac_app: str | None = None) -> bool:
    """Linux and a Mac: start the new copy from a small shell that waits for this one to end, started now, at the
    restart click. On the Ubuntu test PC (build 25, row 120) the closing copy ended before it reached relaunch():
    no new copy and no line to say why. The shell gives up after 60 s (the copy didn't close: it stays open)."""
    import subprocess

    import shutil

    command = restart_command(mac_app=mac_app)  # mac_app: the copy just moved to Applications (mac_move)
    helper = ["/bin/sh", "-c", AFTER_EXIT, "sprigcast-restart", str(os.getpid()), *command]
    # Linux: in a systemd scope of its own. Started from GNOME's desktop, the waiting shell sat in SprigCast's app
    # scope and went with it as it closed: nothing started again and nothing said why (Ubuntu PC, build 29, row 120).
    if sys.platform.startswith("linux") and shutil.which("systemd-run"):
        helper = ["systemd-run", "--user", "--scope", "--quiet", "--collect", *helper]
    try:
        from sprigcast.app.logbook import log_dir

        out = open(log_dir() / HELPER_LOG, "a", encoding="utf-8")  # noqa: SIM115 - handed to the helper
    except OSError:
        out = subprocess.DEVNULL
    try:
        subprocess.Popen(helper, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT,
                         start_new_session=True, close_fds=True)
    except OSError as exc:
        log.warning("restart: couldn't wait to start again (%s)", exc)
        return False
    finally:
        if out is not subprocess.DEVNULL:
            out.close()
    log.info("restart: %s starts once this copy has closed (%s)", os.path.basename(command[0]),
             "in a scope of its own" if helper[0] == "systemd-run" else "waiting in a shell")
    return True


def relaunch() -> None:
    from PySide6.QtCore import QProcess

    program, *args = restart_command()
    started, pid = QProcess.startDetached(program, args)
    if started:
        log.info("restart: started %s (pid %s)", os.path.basename(program), pid)
    else:
        log.warning("restart: could not start %s", program)
