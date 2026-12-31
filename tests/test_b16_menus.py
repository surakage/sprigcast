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


def _menu_rows(monkeypatch):
    """Opens no menu: records each V1Menu's rows (words, red) as it would show."""
    from sprigcast.app import menu_look

    shown = []

    def fake_exec(menu, *_a, **_k):
        shown.append([(a.text(), bool(a.property(menu_look.DANGER))) for a in menu.actions() if not a.isSeparator()])
        return None

    monkeypatch.setattr(menu_look.V1Menu, "exec", fake_exec)
    return shown


def test_a_lists_menu_is_the_shared_one_and_delete_asks_first(monkeypatch):
    """(rows 22 and 23) a plain QMenu with no icons, and Delete took the whole list at once."""
    from PySide6.QtCore import QPoint
    from PySide6.QtWidgets import QApplication

    from sprigcast.app import message
    from sprigcast.app.list_cards import ListCards

    QApplication.instance() or QApplication([])
    shown = _menu_rows(monkeypatch)
    editor = ListCards("Snacks | chips, popcorn\nPets | dog, cat", {"title": "Lists", "most": 4})
    editor._menu(editor.lists()[0], QPoint(0, 0))
    assert shown and ("Delete", True) in shown[0]  # red, in the shared menu
    asked = []
    monkeypatch.setattr(message, "confirm", lambda *a, **k: asked.append(a[1]) or False)
    editor.delete(editor.lists()[0], ask=True)
    assert asked == ["Delete List"] and [e.name for e in editor.lists()] == ["Snacks", "Pets"]  # kept
    monkeypatch.setattr(message, "confirm", lambda *a, **k: True)
    editor.delete(editor.lists()[0], ask=True)
    assert [e.name for e in editor.lists()] == ["Pets"]


def test_a_quiz_packs_delete_is_red_and_asks_first(monkeypatch):
    from PySide6.QtCore import QPoint
    from PySide6.QtWidgets import QApplication

    from sprigcast.app import message
    from sprigcast.app.quiz_packs import PackCards

    QApplication.instance() or QApplication([])
    shown = _menu_rows(monkeypatch)
    cards = PackCards("")
    cards.add()
    pack = cards.model[0]
    cards._menu(pack, QPoint(0, 0))
    assert ("Delete", True) in shown[0] and ("Export CSV", False) in shown[0]
    monkeypatch.setattr(message, "confirm", lambda *a, **k: False)
    cards.delete(pack, ask=True)
    assert pack in cards.model
    monkeypatch.setattr(message, "confirm", lambda *a, **k: True)
    cards.delete(pack, ask=True)
    assert pack not in cards.model


def test_no_plain_menus_left_in_the_reviewed_windows():
    """(row 22) these windows' menus are the shared V1Menu: line icons, red Remove and Delete."""
    from pathlib import Path

    app = Path(__file__).resolve().parents[1] / "src" / "sprigcast" / "app"
    for name in ("view_rewards", "view_run", "quiz_packs", "go_live_sheet", "lights_window", "list_cards"):
        text = (app / f"{name}.py").read_text(encoding="utf-8")
        assert " QMenu(" not in text, name


def test_link_with_and_projector_rows_never_repeat_a_canvas_or_read_alike():
    """(row 24) "Starting soon (vertical) (vertical)", and two rows both saying "Be right back"."""
    from types import SimpleNamespace as S

    from sprigcast.app.menu_look import twin_names

    scenes = [S(id="a", name="Be right back", canvas="horizontal"), S(id="b", name="Be right back", canvas="vertical"),
              S(id="c", name="Starting soon (vertical)", canvas="vertical"), S(id="d", name="Ending", canvas="vertical"),
              S(id="e", name="Gaming", canvas="horizontal"), S(id="f", name="Gaming", canvas="horizontal")]
    names = twin_names(scenes, "horizontal")
    assert names == {"a": "Be right back", "b": "Be right back (vertical)", "c": "Starting soon (vertical)",
                     "d": "Ending", "e": "Gaming", "f": "Gaming 2"}
    link = twin_names(scenes[1:4], "horizontal", always=True)
    assert link == {"b": "Be right back (vertical)", "c": "Starting soon (vertical)", "d": "Ending (vertical)"}
