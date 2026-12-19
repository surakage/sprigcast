"""Keep the monitors and the computer awake while SprigCast streams or records.

PC native run 2026-11-17: each time Windows turned the monitors off for idle (and back on), Direct3D, NVENC and the
window all stalled for 0.3-1 s (Kernel-Power 566 lined up with every freeze), and the stream and the file lost
frames. While a stream or recording runs SprigCast asks Windows to keep the display and the system on, as other
streaming apps do; when both stop it lets go. The request belongs to the thread that made it (the window's), and
ends with the app.

macOS: caffeinate (display and idle sleep), tied to SprigCast's process. Linux: systemd-inhibit (sleep and idle)
and the desktop's screen saver (org.freedesktop.ScreenSaver.Inhibit on the session bus, which GNOME and KDE honor
for screen blanking). Each ends with SprigCast too. (Dew row 160: the Linux log said "(not possible)".)
"""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
import sys

log = logging.getLogger(__name__)

ES_SYSTEM_REQUIRED = 0x00000001
ES_DISPLAY_REQUIRED = 0x00000002
ES_CONTINUOUS = 0x80000000

_held = False
_others: list = []  # what holds the PC awake off Windows: helper processes, a session-bus connection
WHY = "Streaming or recording"


def _set(flags: int) -> bool:
    if sys.platform != "win32":
        return False
    import ctypes

    try:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.SetThreadExecutionState.restype = ctypes.c_uint32
        kernel32.SetThreadExecutionState.argtypes = [ctypes.c_uint32]
        return kernel32.SetThreadExecutionState(flags) != 0
    except (OSError, AttributeError) as exc:
        log.warning("keeping the PC awake isn't possible here (%s)", exc)
        return False


def _screensaver_inhibit():
    """The desktop's screen saver held off while the returned connection stays open (None if there's none)."""
    try:
        from jeepney import DBusAddress, new_method_call
        from jeepney.io.blocking import open_dbus_connection
        from jeepney.wrappers import unwrap_msg

        conn = open_dbus_connection(bus="SESSION")
    except Exception:  # noqa: BLE001 (no session bus)
        return None
    try:
        address = DBusAddress("/org/freedesktop/ScreenSaver", bus_name="org.freedesktop.ScreenSaver",
                              interface="org.freedesktop.ScreenSaver")
        unwrap_msg(conn.send_and_get_reply(new_method_call(address, "Inhibit", "ss", ("SprigCast", WHY)), timeout=3))
        return conn
    except Exception:  # noqa: BLE001 (no screen saver service)
        conn.close()
        return None


def _hold_elsewhere(popen=subprocess.Popen, which=shutil.which, screensaver=None) -> list[str]:
    """macOS and Linux: start holding the PC awake. Returns what holds it (for the log), empty if nothing can."""
    held = []
    quiet = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    if sys.platform == "darwin" and which("caffeinate"):
        try:
            _others.append(popen(["caffeinate", "-d", "-i", "-w", str(os.getpid())], **quiet))
            held.append("caffeinate")
        except OSError as exc:
            log.info("caffeinate didn't start (%s)", exc)
    elif sys.platform.startswith("linux"):
        if which("systemd-inhibit"):
            try:
                _others.append(popen(["systemd-inhibit", "--what=idle:sleep", "--who=SprigCast", f"--why={WHY}",
                                      "--mode=block", "sh", "-c", f"while kill -0 {os.getpid()} 2>/dev/null; "
                                      "do sleep 5; done"], **quiet))
                held.append("systemd-inhibit")
            except OSError as exc:
                log.info("systemd-inhibit didn't start (%s)", exc)
        conn = (screensaver or _screensaver_inhibit)()
        if conn is not None:
            _others.append(conn)
            held.append("screen saver")
    return held


def _let_go_elsewhere() -> None:
    while _others:
        holder = _others.pop()
        try:
            if hasattr(holder, "terminate"):
                holder.terminate()
                holder.wait(timeout=2)
            else:
                holder.close()  # the screen saver's hold ends with the connection
        except Exception:  # noqa: BLE001 (already gone)
            pass


def hold(busy: bool) -> None:
    """Call from the window's thread whenever it looks (cheap: Windows is only told on a change). busy: a stream
    or recording is running."""
    global _held
    if busy == _held:
        return
    _held = busy
    if busy:
        if sys.platform == "win32":
            ok = _set(ES_CONTINUOUS | ES_DISPLAY_REQUIRED | ES_SYSTEM_REQUIRED)
            how = "" if ok else " (not possible)"
        else:
            held = _hold_elsewhere()
            how = f" ({', '.join(held)})" if held else " (not possible here)"
        log.info("keeping the monitors and the computer awake while live or recording%s", how)
    else:
        if sys.platform == "win32":
            _set(ES_CONTINUOUS)
        else:
            _let_go_elsewhere()
        log.info("the monitors and the PC may sleep again")


def held() -> bool:
    return _held
