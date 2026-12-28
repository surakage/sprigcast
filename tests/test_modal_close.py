"""Closing the main window while a pop-up is open (PC, 2026-11-20: the × was ignored for 92 s)."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")
from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication, QDialog, QMainWindow  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


class Window(QMainWindow):
    def __init__(self):
        super().__init__()
        self.asked = 0

    def request_close(self):
        self.asked += 1
        self.close()


def test_the_pop_up_is_cancelled_then_the_window_closes(app):
    from sprigcast.app.modal import close_main_after

    window = Window()
    window.show()
    dialog = QDialog(window)
    answers = []
    QTimer.singleShot(0, lambda: close_main_after(dialog, window))
    answers.append(dialog.exec())
    for _ in range(5):
        app.processEvents()
    assert answers == [QDialog.DialogCode.Rejected] and window.asked == 1 and not window.isVisible()


def test_the_watch_is_off_away_from_windows(app):
    from sprigcast.app.modal import _CloseWatch

    assert _CloseWatch.start(QDialog()) is None  # nothing runs per message here (only Windows drops the ×)


def test_closing_waits_for_nested_pop_ups_opened_through_modal(app):
    """PC test, 2026-11-20: with Filters open the first close was lost. Every pop-up is cancelled, inner first,
    and the window is closed only after the outer one's exec() has returned."""
    from sprigcast.app import modal as m

    window = Window()
    window.show()
    outer = QDialog(window)
    seen = []

    def open_inner():
        inner = QDialog(outer)
        QTimer.singleShot(0, lambda: m.close_main_after(outer, window))
        seen.append(("inner", m.modal(inner)))
        seen.append(("asked while open", window.asked))

    QTimer.singleShot(0, open_inner)
    seen.append(("outer", m.modal(outer)))
    seen.append(("asked after outer", window.asked))
    for _ in range(20):
        app.processEvents()
    assert seen == [("inner", 0), ("asked while open", 0), ("outer", 0), ("asked after outer", 0)]
    assert window.asked == 1 and not window.isVisible() and m._closing is None and m._depth == 0


def test_it_is_still_closing_right_after_the_last_pop_up_returns(app):
    """Closed with Get started open: its exec() returned, the first-run steps went on in the same turn, saw
    nothing closing and opened Optimize and the Starter kit into a window on its way out (build 22, Dew's
    row 44). It says closing until the window itself has been asked, and not after."""
    from sprigcast.app import modal as m

    window = Window()
    window.show()
    dialog = QDialog(window)
    QTimer.singleShot(0, lambda: m.close_main_after(dialog, window))
    m.modal(dialog)
    assert m.closing() and window.asked == 0  # the turn the first-run steps carry on in
    for _ in range(5):
        app.processEvents()
    assert window.asked == 1 and not m.closing()


def test_the_main_window_frame_stays_free_under_a_pop_up(app, monkeypatch):
    """User's recording, 2026-11-29: Optimize on a first start held the main window where it opened. Qt turns a
    window under a pop-up off as Windows sees it (no drag, snap or maximize). Each time it does, the watch turns
    it back on, and leaves it to Qt once the pop-up has closed."""
    import ctypes
    from ctypes import wintypes

    from sprigcast.app import modal as m

    calls, enabled = [], {"on": False}

    class User32:
        def IsWindowEnabled(self, hwnd):
            return enabled["on"]

        def EnableWindow(self, hwnd, on):
            calls.append((hwnd, bool(on)))
            enabled["on"] = bool(on)

    class WinDLL:
        user32 = User32()

    monkeypatch.setattr(ctypes, "windll", WinDLL(), raising=False)
    window = Window()
    window.show()
    watch = m._CloseWatch(QDialog(window), window)
    msg = wintypes.MSG()
    msg.hWnd, msg.message, msg.wParam = watch.hwnd, m.WM_ENABLE, 0
    watch.saw(b"windows_generic_MSG", ctypes.addressof(msg))  # Qt turned the window off
    app.processEvents()
    assert calls == [(watch.hwnd, True)] and not watch.fired
    watch.free_frame()
    assert len(calls) == 1  # already on: nothing more
    enabled["on"] = False
    watch.stop()
    watch.free_frame()
    assert len(calls) == 1  # closed: Qt turns it back on itself


def test_windows_opened_alongside_stay_open_together_and_open_once():
    """(user 2026-12-27 "Voice and filter should be able to work together") Voices and the Filter Gallery open beside
    the main window, both at once; asking again brings the open one to the front instead of a second copy."""
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication, QDialog

    from sprigcast.app.modal import alongside

    QApplication.instance() or QApplication([])
    made = []

    def make():
        made.append(QDialog())
        return made[-1]

    voices = alongside("test voices", make)
    gallery = alongside("test gallery", make)
    try:
        assert voices.isVisible() and gallery.isVisible()
        assert voices.windowModality() == Qt.WindowModality.NonModal
        assert alongside("test voices", make) is voices and len(made) == 2
    finally:
        voices.close()
        gallery.close()
