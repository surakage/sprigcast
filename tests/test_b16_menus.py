"""Petal's build 16 review, rows 20-31: menus and their pop-ups."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def test_the_fill_in_menu_is_six_short_menus_holding_every_fill_in():
    """(row 21) one long list was 1,336 px wide at 1024x768."""
    from PySide6.QtWidgets import QApplication

    from sprigcast import chat_bot
    from sprigcast.app import chat_bot_window as cbw

    QApplication.instance() or QApplication([])
    groups = cbw.fill_groups()
    assert [name for name, _items in groups] == ["Viewer", "Stream", "Counters", "Quotes", "Random", "Sap"]
    shown = [text for _name, items in groups for text, _about in items]
    assert sorted(shown) == sorted(text for text, _about in chat_bot.FILLS)  # every one, once
    assert not set(t for _n, ts in cbw.FILL_GROUPS for t in ts) - {t for t, _a in chat_bot.FILLS}  # none gone stale
    button = cbw.fill_button(lambda _t: None)
    menu = button.menu()
    for action in menu.actions():
        inner = action.menu()
        assert inner is not None
        assert inner.sizeHint().width() <= 760, (inner.title(), inner.sizeHint().width())
    assert menu.sizeHint().width() <= 300
