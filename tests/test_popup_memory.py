"""U3: big pop-ups give their memory back once they close, never while something is going out."""

import pytest

from sprigcast.core import pacing


@pytest.fixture
def qapp():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def test_closing_several_gives_back_once_and_not_while_busy(qapp, monkeypatch):
    calls = []
    monkeypatch.setattr(pacing, "trim_working_set_later", lambda done, compact=False: calls.append(compact))
    monkeypatch.setattr(pacing, "POPUP_GIVE_BACK_S", 0.01)
    pacing.set_popup_busy(lambda: False)
    pacing.popup_closed("Settings")
    pacing.popup_closed("RewardsWindow")
    from PySide6.QtCore import QCoreApplication, QThread

    for _ in range(50):
        QCoreApplication.processEvents()
        QThread.msleep(2)
    assert calls == [True]
    pacing.set_popup_busy(lambda: True)
    pacing.popup_closed("Settings")
    for _ in range(50):
        QCoreApplication.processEvents()
        QThread.msleep(2)
    assert calls == [True]  # live or recording: left alone
    pacing.set_popup_busy(lambda: False)


def test_only_big_popups_give_back():
    from sprigcast.app.card import CardDialog, CardWindow
    from sprigcast.app.rewards_window import RewardsWindow

    assert CardWindow.GIVES_BACK and RewardsWindow.GIVES_BACK and not CardDialog.GIVES_BACK


def test_a_sidebar_window_gives_back_when_it_closes(qapp, monkeypatch):
    from PySide6.QtWidgets import QWidget

    from sprigcast.app.rail_window import RailWindow

    class Small(RailWindow):
        PAGES = (("one", "One", "sprig"),)

        def page_one(self):
            return QWidget()

    closed = []
    monkeypatch.setattr(pacing, "popup_closed", closed.append)
    window = Small()
    window.show()
    assert closed == []
    window.close()
    assert closed == ["Small"]
    window.deleteLater()


def test_a_mac_at_rest_hands_freed_memory_back(monkeypatch):
    import threading

    asked, done = [], threading.Event()
    monkeypatch.setattr(pacing.sys, "platform", "darwin")
    monkeypatch.setattr(pacing, "_mac_pressure_relief", lambda: asked.append(True) or 20.0)
    pacing.trim_working_set_later(lambda _trimmed: done.set(), compact=True)
    assert done.wait(5) and asked == [True]
