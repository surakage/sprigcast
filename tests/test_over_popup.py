"""A window that isn't modal, opened from inside a modal pop-up, takes clicks at once and outlives the pop-up (user
2026-12-28, build 7: the Filter Gallery couldn't be used "until i close the plugin page"; the same held for the Tier
Board from Tier Vote's settings and Garden Check from a pop-up)."""

from PySide6.QtCore import Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QPushButton, QVBoxLayout


def _app():
    return QApplication.instance() or QApplication([])


def _window(clicks: list) -> QDialog:
    window = QDialog()
    window.setModal(False)
    button = QPushButton("Press", window)
    QVBoxLayout(window).addWidget(button)
    button.clicked.connect(lambda: clicks.append(1))
    window.button = button
    return window


def _run_over_popup(open_window) -> tuple[list, list]:
    """A modal pop-up; from inside it open_window() opens the other window and a real click is sent to it."""
    from sprigcast.app.modal import modal

    app = _app()
    popup = QDialog()
    popup.resize(300, 200)
    seen, clicks = [], []

    def inside():
        window = open_window(clicks)
        seen.append(window)
        QTest.qWait(50)
        # through the window system (as a real mouse): Qt drops it there when a pop-up blocks the window
        at = window.button.mapTo(window, window.button.rect().center())
        QTest.mouseClick(window.windowHandle(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, at)
        QTest.qWait(20)
        popup.accept()

    QTimer.singleShot(0, inside)
    QTimer.singleShot(3000, popup, popup.reject)  # (never hangs the run)
    modal(popup)
    app.processEvents()
    return seen, clicks


def test_a_window_opened_from_a_popup_takes_clicks_and_stays_after_it():
    from sprigcast.app.modal import over_popup

    def open_window(clicks):
        window = _window(clicks)
        over_popup(window)
        window.show()
        return window

    seen, clicks = _run_over_popup(open_window)
    window = seen[0]
    assert clicks == [1]  # the click landed while the pop-up was up
    assert window.isVisible() and window.parentWidget() is None  # its own window again, not deleted with the pop-up
    window.close()


def test_without_it_the_popup_blocks_the_window():
    # (the bug, so the test above means something)
    def open_window(clicks):
        window = _window(clicks)
        window.show()
        return window

    seen, clicks = _run_over_popup(open_window)
    assert clicks == []
    seen[0].close()


def test_alongside_windows_take_clicks_over_a_popup():
    from sprigcast.app import modal

    def open_window(clicks):
        return modal.alongside("over popup test", lambda: _window(clicks))

    seen, clicks = _run_over_popup(open_window)
    assert clicks == [1] and seen[0].isVisible()
    seen[0].close()
