"""(User 2026-12-28, build 7: "clicking chat does nothing") Tools' rows by real presses: Chat and Brand Kit open their
own window, and so does each entry of their short lists."""

import pytest

from tests.test_left_column import window  # noqa: F401  (the fixture)


def _press_row(app, menu, words):
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest

    row = next(a for a in menu.actions() if a.text() == words)
    at = menu.actionGeometry(row).center()
    QTest.mouseMove(menu.windowHandle(), QPoint(at.x() - 2, at.y()))
    QTest.mouseMove(menu.windowHandle(), at)
    QTest.qWait(30)
    QTest.mouseClick(menu.windowHandle(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, at)
    QTest.qWait(30)
    return row


def _open_list(menu, words):
    """A row's short list, opened as the mouse resting on the row does."""
    row = next(a for a in menu.actions() if a.text() == words)
    menu.setActiveAction(row)
    return row


def _through_the_menus(w, app, *words):
    """The menu button's list > Tools > the rows named, as a hand would press them. The menus left open after."""
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QMenu

    left = []

    def go():
        try:
            popup = app.activePopupWidget()
            menu = w._tools_menu
            _open_list(popup, next(a.text() for a in popup.actions() if a.menu() is menu))
            for said in words[:-1]:
                menu = _open_list(menu, said).menu()
            _press_row(app, menu, words[-1])
        finally:
            _close()

    def _close():
        left.extend(m for m in app.topLevelWidgets() if isinstance(m, QMenu) and m.isVisible())
        for m in left:
            m.hide()

    QTimer.singleShot(0, go)
    w._open_menus()
    for _ in range(5):
        app.processEvents()
    return left


@pytest.mark.parametrize("words, opens, page", [
    (("Chat",), "open_chat", "home"), (("Brand Kit",), "open_brand_kit", "brand"),
    (("Chat", "Rewards…"), "open_chat", "rewards"), (("Brand Kit", "Lights…"), "open_brand_kit", "lights"),
    (("Lights",), "open_brand_kit", "lights")])
def test_a_press_opens_the_window(window, monkeypatch, words, opens, page):  # noqa: F811
    from sprigcast.app import brand_kit_window, chat_window

    _col, w, app = window
    opened = []
    for module, name in ((chat_window, "open_chat"), (brand_kit_window, "open_brand_kit")):
        monkeypatch.setattr(module, name, lambda _w, at="", *_a, _n=name: opened.append((_n, at)))
    left = _through_the_menus(w, app, *words)
    assert opened == [(opens, page)]
    assert not left  # and the menus closed
