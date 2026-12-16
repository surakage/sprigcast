"""Windows signing out, restarting or shutting down (report SC-YKNQEC, 2026-12-16): Windows ended the page helper
(exit code 0x40010004, DBG_TERMINATE_PROCESS) and every restart then failed with 0xC000026B
(STATUS_DLL_INIT_FAILED_LOGOFF, no new program can start while the session ends). SprigCast kept trying until
Windows ended it too, and the next start called that a crash.

Now a helper ending like that, or ending while Windows says it is shutting down, is not restarted: SprigCast marks
the run as ended by Windows (no crash card, no report) and closes itself tidily.

    ending(code)      # a helper's exit code (or None): is this Windows ending the session?
    notice(why)       # say so once and run what main.py registered (mark the run, close SprigCast)
"""

from __future__ import annotations

import logging
import sys
import threading

log = logging.getLogger(__name__)

DBG_TERMINATE_PROCESS = 0x40010004  # Windows ended the program as the session ends
DLL_INIT_FAILED_LOGOFF = 0xC000026B  # a program started while the session is ending can't start
ENDING_CODES = {DBG_TERMINATE_PROCESS, DLL_INIT_FAILED_LOGOFF}
SM_SHUTTINGDOWN = 0x2000

_lock = threading.Lock()
_noticed = False
_on_ending: list = []


def shutting_down() -> bool:
    """Windows says the session is ending (signing out, restarting, shutting down). Always False off Windows."""
    if sys.platform != "win32":
        return False
    try:
        import ctypes

        return bool(ctypes.windll.user32.GetSystemMetrics(SM_SHUTTINGDOWN))
    except Exception:  # noqa: BLE001 (no user32: not ending as far as we know)
        return False


def ending(code: int | None) -> bool:
    """A helper's exit code says Windows is ending the session, or Windows says so itself."""
    if sys.platform != "win32" and not _test_windows:
        return False
    if code is not None and (int(code) & 0xFFFFFFFF) in ENDING_CODES:
        return True
    return shutting_down()


_test_windows = False  # tests: read exit codes as on Windows


def on_ending(callback) -> None:
    """Run callback() (from any thread) the first time SprigCast learns Windows is ending the session."""
    _on_ending.append(callback)


def noticed() -> bool:
    return _noticed


def notice(why: str) -> bool:
    """Windows is ending the session: say so once and run the callbacks. True the first time."""
    global _noticed
    with _lock:
        if _noticed:
            return False
        _noticed = True
    log.info("Windows is signing out, restarting or shutting down (%s): SprigCast closes with it", why)
    for callback in list(_on_ending):
        try:
            callback()
        except Exception:  # noqa: BLE001 (closing goes on)
            log.debug("windows session: a callback failed", exc_info=True)
    return True
