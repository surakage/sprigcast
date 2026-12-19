"""Signing out, shutting down or a plain kill closes SprigCast cleanly on Linux and macOS (app/unix_signals.py):
SIGTERM used to end it on the spot and the next start said it had closed unexpectedly (test build 16)."""
import os
import signal
import sys
import time

import pytest

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="Windows asks through the session instead")


def test_sigterm_closes_the_window_and_ends_the_app_once(monkeypatch):
    from PySide6.QtWidgets import QApplication, QWidget

    from sprigcast.app import unix_signals
    from sprigcast.app.main_window import close_reason

    app = QApplication.instance() or QApplication([])
    closed, quits, noted = [], [], []

    class Window(QWidget):
        def closeEvent(self, event):  # noqa: N802
            closed.append(event.spontaneous())
            assert noted == [1]  # the clean-close note came first (a shutdown may end it part way, row 164)

    window = Window()
    window.show()
    old = {name: signal.getsignal(getattr(signal, name)) for name in unix_signals.NAMES}
    old_fd = signal.set_wakeup_fd(-1)
    # Not the real quit: in one pytest process with every other test, Qt 6's quit() asks every open window to
    # close, and a later test's Settings apply crashed walking a half-deleted MainWindow (CI segfault in
    # test_updates.py, once this file shared its batch, 2026-12-19)
    monkeypatch.setattr(app, "quit", lambda: quits.append(1))
    try:
        assert unix_signals.install(app, window, lambda: noted.append(1))
        os.kill(os.getpid(), signal.SIGTERM)
        os.kill(os.getpid(), signal.SIGTERM)  # asked twice: closed once
        until = time.monotonic() + 3
        while not closed and time.monotonic() < until:
            app.processEvents()
            time.sleep(0.01)
        app.processEvents()
        assert closed == [False]  # closed by SprigCast itself: no "really quit?" question
        assert "SIGTERM" in close_reason(False, app)
        assert quits == [1]  # ended once
    finally:
        for kept in unix_signals._keep:  # the notifier and its socket pair: gone with the test
            if hasattr(kept, "setEnabled"):
                kept.setEnabled(False)
                kept.deleteLater()
            else:
                kept.close()
        unix_signals._keep[:] = []
        window.deleteLater()
        app.setProperty("sprigcast_signal", None)
        signal.set_wakeup_fd(old_fd)
        for name, handler in old.items():
            signal.signal(getattr(signal, name), handler)
