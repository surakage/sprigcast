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


def test_what_an_open_window_made_is_freed_after_it_closes(monkeypatch):
    """Tidy runs every 10 s: it froze an open window, and a frozen reference cycle was never freed again."""
    import gc
    import weakref

    class Page:
        pass

    is_open = [True]
    monkeypatch.setattr(pacing, "_window_open", [lambda: is_open[0]])
    monkeypatch.setattr(pacing, "_held_since", [0.0])
    try:
        page = Page()
        page.row = Page()
        page.row.page = page  # they hold each other, as a window's page and its rows do
        gone = weakref.ref(page)
        pacing.tidy()
        del page
        is_open[0] = False
        pacing.tidy()
        assert gone() is None
    finally:
        gc.unfreeze()


def test_a_window_left_open_for_long_is_put_aside(monkeypatch):
    monkeypatch.setattr(pacing, "_window_open", [lambda: True])
    monkeypatch.setattr(pacing, "_held_since", [0.0])
    assert not pacing._may_put_aside(100.0)
    assert not pacing._may_put_aside(100.0 + pacing.HOLD_MOST_S - 1)
    assert pacing._may_put_aside(100.0 + pacing.HOLD_MOST_S)
    monkeypatch.setattr(pacing, "_window_open", [lambda: False])
    assert pacing._may_put_aside(800.0) and pacing._held_since == [0.0]


def test_what_a_window_gave_back_leaves_out_pages_windows_only_set_aside(monkeypatch):
    from types import SimpleNamespace

    import psutil

    mb = 1024 * 1024
    monkeypatch.setattr(psutil, "Process", lambda: SimpleNamespace(
        memory_info=lambda: SimpleNamespace(rss=40 * mb, private=300 * mb)))  # Windows, just trimmed
    assert pacing._own_mb() == 300
    monkeypatch.setattr(psutil, "Process", lambda: SimpleNamespace(memory_info=lambda: SimpleNamespace(rss=280 * mb)))
    assert pacing._own_mb() == 280  # Linux and Mac
