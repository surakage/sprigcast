"""Pictures that are made again when needed are let go once nothing is going out, and a window closed before its first
page was made leaves nothing behind (Hemlock 2026-12-25)."""
from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from sprigcast.core import medal_card, painted


def test_forget_art_lets_every_cache_go_even_after_one_fails(monkeypatch):
    monkeypatch.setattr(painted, "_AT_REST", {})
    kept, said = {"a": 1}, []

    def broken():
        raise RuntimeError("no")

    painted.at_rest("broken", broken)
    painted.at_rest("cards", lambda: said.append("old"))
    painted.at_rest("cards", kept.clear)  # loaded again: the old one isn't asked any more
    painted.forget_art()
    assert not kept and not said


def test_medal_cards_let_their_grounds_go(monkeypatch):
    monkeypatch.setattr(medal_card, "_KEPT", {})
    medal_card._keep(("ground",), object())
    painted.forget_art()
    assert not medal_card._KEPT


def test_a_rail_window_closed_at_once_makes_no_page():
    from PySide6.QtCore import QEventLoop, QTimer
    from PySide6.QtWidgets import QApplication, QWidget

    from sprigcast.app import rail_window

    app = QApplication.instance() or QApplication([])
    made = []

    class Window(rail_window.RailWindow):
        TITLE = "Test"
        ICON = "phone"
        PAGES = (("one", "One", "phone"), ("two", "Two", "add"))

        def make_page(self, key):
            made.append(key)
            return QWidget()

    def wait(ms):
        loop = QEventLoop()
        QTimer.singleShot(ms, loop.quit)
        loop.exec()

    closed = Window("one")
    closed.show()
    closed.done(0)
    wait(rail_window.FILL_AFTER_MS + 60)
    assert not made
    stays = Window("one")
    stays.show()
    wait(rail_window.FILL_AFTER_MS + 60)
    assert made == ["one"]
    for window in (closed, stays):
        window.close()
        window.deleteLater()
    app.processEvents()
