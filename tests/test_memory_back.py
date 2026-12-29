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


def test_pictures_nobody_uses_go_while_live_too(monkeypatch):
    """forget_art waits for the stream to end, and a 24/7 stream never does."""
    kept = painted.Kept()
    now = [1000.0]
    monkeypatch.setattr(painted.time, "monotonic", lambda: now[0])
    kept["pond"], kept["card"] = object(), object()
    now[0] += painted.UNUSED_S - 10
    assert kept.get("card") is not None and kept.get("none") is None
    now[0] += 20
    painted.forget_unused()
    assert list(kept) == ["card"]  # drawn from ten seconds ago
    now[0] += painted.UNUSED_S
    monkeypatch.setenv("SPRIGCAST_KEEP_UNUSED_ART", "1")
    painted.forget_unused()
    assert list(kept) == ["card"]
    monkeypatch.delenv("SPRIGCAST_KEEP_UNUSED_ART")
    painted.forget_unused()
    assert not kept and not kept._used


def test_the_big_picture_caches_let_go_when_unused():
    from sprigcast.store import pond_cast, wheel_puzzle

    for cache in (painted._ART, medal_card._KEPT, pond_cast._SCENES, pond_cast._BASES, pond_cast._ANGLERS,
                  wheel_puzzle._ART):
        assert isinstance(cache, painted.Kept)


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
