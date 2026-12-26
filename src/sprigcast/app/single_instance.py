"""One SprigCast at a time: a second launch brings the open window forward and quits.

The first copy listens on a local socket named for this Windows user; a second copy that reaches it waits
for the first to answer (it hangs up once its window is showing) and exits before loading anything.

The socket only exists once the first copy has got that far, which took almost a minute on a slow PC with a hard
drive (tester PC, 2026-11-22): launches clicked again meanwhile found nobody listening and all opened, up to five
copies fighting over one graphics chip. So on Windows a copy first claims a named mutex the moment it starts
(claim()); a copy that finds it taken waits for the one holding it (wait_for_first_copy()). Linux and macOS
hold a lock file the same way (QLockFile: one left by a copy that crashed is taken over, its process is gone).

A copy that is closing still holds both, and its socket still takes calls that nobody answers any more: a launch
within about 20 s of closing found it, took that for "already open" and quit, so nothing opened (Ubuntu test PC,
row 109). A call counts as answered only when the running copy hangs up; a silent one means it's closing, and the
launch waits for it to end, saying so.
"""

from __future__ import annotations

import getpass
import logging
import sys
import time
from collections.abc import Callable

from PySide6.QtNetwork import QLocalServer, QLocalSocket

log = logging.getLogger(__name__)


def server_name() -> str:
    try:
        user = getpass.getuser()
    except Exception:
        user = "user"
    return "SprigCast-" + "".join(c for c in user if c.isalnum()) or "SprigCast"


ERROR_ALREADY_EXISTS = 183
WAIT_OBJECT_0, WAIT_ABANDONED = 0x0, 0x80
FIRST_COPY_WAIT_S = 90.0  # longest a launch waits for a copy that's still starting before it opens anyway
_claim = None  # the mutex handle this copy holds, or the one it waits on
ENDED_CHECK_MS = 300  # after a hang-up: how long to look whether the other copy ended rather than answered
_lock = None  # Linux and macOS: this user's lock file (a QLockFile), held or still to take
last_silent = False  # the last ask reached a copy that didn't answer: it's closing


def lock_path(name: str | None = None) -> str:
    import os
    import tempfile

    return os.path.join(tempfile.gettempdir(), (name or server_name()) + ".lock")


def _claim_lock(name: str | None = None) -> bool:
    """Linux and macOS: take this user's lock file. False when a running (or closing) copy holds it."""
    global _lock
    try:
        from PySide6.QtCore import QLockFile

        lock = QLockFile(lock_path(name))
        lock.setStaleLockTime(0)  # never stale by age: only when the copy that took it is gone
        taken = lock.tryLock(0)
    except Exception:  # noqa: BLE001 - no lock file: the socket check alone, as before
        return True
    _lock = lock  # kept until this copy ends; the lock file goes with it (or is taken over after a crash)
    return taken


def claim(name: str | None = None) -> bool:
    """Take this user's "SprigCast is running" mutex (Windows) or lock file (Linux, macOS) at once. False when
    another copy holds it: running, starting, or closing."""
    global _claim
    if sys.platform != "win32":
        return _claim_lock(name)
    try:
        import ctypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateMutexW.restype = ctypes.c_void_p
        handle = kernel32.CreateMutexW(None, True, "SprigCastOneCopy-" + (name or server_name()))
        taken = ctypes.get_last_error() == ERROR_ALREADY_EXISTS
    except Exception:  # noqa: BLE001 - no mutex: the socket check alone, as before
        return True
    if not handle:
        return True
    _claim = handle  # kept (owned or not) until this copy ends; Windows lets go of it then
    return not taken


def _wait_turn(ms: int) -> bool:
    """True when the copy holding the mutex let go (closed) and this copy now holds it."""
    if _lock is not None:
        return _lock.tryLock(ms)  # Linux and macOS: waits up to ms for the lock file
    if _claim is None:
        return True
    import ctypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    kernel32.WaitForSingleObject.restype = ctypes.c_uint32
    return kernel32.WaitForSingleObject(_claim, ms) in (WAIT_OBJECT_0, WAIT_ABANDONED)


def wait_for_first_copy(ask: Callable[[], bool] | None = None, turn: Callable[[int], bool] | None = None,
                        longest_s: float = FIRST_COPY_WAIT_S, waiting: Callable[[], None] | None = None) -> bool:
    """Another copy holds the mutex: True once it was asked to show its window (this copy should quit), False
    when it closed meanwhile (a restart) or never answered in longest_s (this copy opens). `waiting` is called
    each half second while the other copy is still starting."""
    ask = ask or ask_running_copy
    turn = turn or _wait_turn
    global last_silent
    told = False
    silent = False
    deadline = time.monotonic() + longest_s
    while True:
        last_silent = False
        if ask():
            # A copy that was closing hangs up too, as it ends: then its mutex or lock is free a moment later
            return not turn(ENDED_CHECK_MS)
        silent = silent or last_silent
        if turn(500):
            return False
        if time.monotonic() >= deadline:
            if silent:  # it took the call all along and never answered nor ended: stuck, but there
                log.warning("single copy check: another SprigCast took the call but didn't answer in %.0f s; "
                            "this one closes", longest_s)
                return True
            log.warning("single copy check: another SprigCast didn't answer in %.0f s; opening anyway", longest_s)
            return False
        if not told:
            told = True
            log.info("single copy check: another SprigCast is %s; %s", *(
                ("closing", "this one opens once it's gone") if last_silent
                else ("starting", "it comes forward once it's ready")))
        if waiting is not None:
            waiting()  # the "still starting" notice stays drawn


def ask_running_copy(name: str | None = None, wait_ms: int = 400) -> bool:
    """True when another copy is running: it was asked to show its window and hung up to say it did. A copy
    that takes the call but never hangs up is closing (its window and event loop are gone): False, and
    last_silent says so.

    Reaching the running copy is the ask itself: no message has to get through. A named pipe on Windows could
    lose a "show" written just before the second copy hung up (a second launch did nothing on the PC,
    2026-11-16), so this copy stays connected until the running one hangs up after showing its window, or
    for at most two seconds."""
    socket = QLocalSocket()
    socket.connectToServer(name or server_name())
    if not socket.waitForConnected(wait_ms):
        return False
    if sys.platform == "win32":  # let the running copy take the foreground (Windows blocks it otherwise)
        try:
            import ctypes

            ctypes.windll.user32.AllowSetForegroundWindow(-1)  # ASFW_ANY
        except Exception:
            pass
    global last_silent
    socket.write(b"show\n")  # for an older copy that waits for it
    socket.flush()
    answered = True
    if socket.state() == QLocalSocket.LocalSocketState.ConnectedState:
        answered = socket.waitForDisconnected(max(wait_ms, 2000))
    socket.abort()
    last_silent = not answered
    return answered


def listen(on_show: Callable[[], None], parent=None, name: str | None = None) -> QLocalServer | None:
    """Be the copy that's running: call on_show whenever another launch reaches it."""
    name = name or server_name()
    server = QLocalServer(parent)
    if not server.listen(name):
        QLocalServer.removeServer(name)  # left over from a copy that crashed (Linux/macOS)
        if not server.listen(name):
            log.warning("single copy check off: %s", server.errorString())
            return None

    def arrived() -> None:
        launches = 0
        while server.hasPendingConnections():
            conn = server.nextPendingConnection()
            launches += 1
            conn.disconnected.connect(conn.deleteLater)
            conn.disconnectFromServer()  # the answer: the second copy stops waiting and quits
        if launches:
            on_show()

    server.newConnection.connect(arrived)
    return server


def bring_forward(window) -> None:
    """Show the window on top: restored if minimised or hidden to the tray."""
    from PySide6.QtCore import Qt

    if window.isMinimized():
        window.setWindowState(window.windowState() & ~Qt.WindowState.WindowMinimized)
    window.show()
    _show_if_hidden_by_windows(window)
    window.raise_()
    window.activateWindow()


def _show_if_hidden_by_windows(window, user32=None) -> bool:
    """Windows only: another app can hide the window behind Qt's back (Dew, build 4: no "tray: window hidden" line,
    and opening SprigCast again brought nothing forward, because Qt still thought it was showing, so show() did
    nothing). Ask Windows itself and show it there. True when it had to."""
    import sys

    if user32 is None:
        if sys.platform != "win32" or not window.isVisible():
            return False
        import ctypes

        user32 = ctypes.windll.user32
    try:
        hwnd = int(window.winId())
        if not hwnd or user32.IsWindowVisible(hwnd):
            return False
        user32.ShowWindow(hwnd, 5)  # SW_SHOW
        log.info("window: hidden outside SprigCast, shown again")
        return True
    except Exception:  # noqa: BLE001 (the plain show() above still ran)
        return False


class HiddenWatch:
    """Windows only (Dew, build 4: "it keeps disappearing", "it does not show in the tray"): something hides the
    window behind Qt's back and the user, with no tray icon, has no way back. Every CHECK_MS: when Qt says the window
    is showing and not minimised but Windows says it isn't, twice in a row, it's shown again and logged with its
    window handle (a changed handle means Qt made a new native window)."""

    CHECK_MS = 3000

    def __init__(self, window, user32=None):
        self.window, self.user32, self.misses, self.handle = window, user32, 0, None

    def start(self) -> None:
        import sys

        if sys.platform != "win32" and self.user32 is None:
            return
        from PySide6.QtCore import QTimer

        self.timer = QTimer(self.window)
        self.timer.timeout.connect(self.check)
        self.timer.start(self.CHECK_MS)

    def check(self) -> bool:
        window = self.window
        try:
            if not window.isVisible() or window.isMinimized():
                self.misses = 0
                return False
            if self.user32 is None:
                import ctypes

                self.user32 = ctypes.windll.user32
            hwnd = int(window.winId())
            if self.handle is not None and hwnd != self.handle:
                log.info("window: Qt made a new native window (%x -> %x)", self.handle, hwnd)
            self.handle = hwnd
            if self.user32.IsWindowVisible(hwnd):
                self.misses = 0
                return False
            self.misses += 1
            if self.misses < 2:
                return False
            self.misses = 0
            self.user32.ShowWindow(hwnd, 5)  # SW_SHOW
            log.info("window: hidden outside SprigCast (Qt still showed it, window %x), shown again", hwnd)
            return True
        except Exception:  # noqa: BLE001 (a check, never in the way)
            return False
