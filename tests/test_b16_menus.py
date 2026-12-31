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


def test_transform_rows_wear_fitting_icons():
    """(row 26) Move wore a water drop, Remove Crop a bin, and some Transform rows had none."""
    from sprigcast.app.menu_look import job_tile

    assert job_tile("Move to Folder")[0] == "folder" and job_tile("Move Earlier")[0] == "grip"
    assert job_tile("Remove crop")[0] == "shapes" and job_tile("Remove")[0] == "trash"
    for words in ("Fit to canvas", "Fill canvas (crop edges)", "Stretch to canvas", "Center on canvas", "Left edge",
                  "Middle across", "Bottom edge", "Reset transform", "Bring to front", "Send to back",
                  "Start From Other Canvas", "Copy place and size", "Paste place and size"):
        assert job_tile(words) is not None, words


def test_an_old_nested_scenes_folder_is_nested_blooms_once_loaded():
    """(row 31) SprigCast's word is bloom, not scene."""
    from sprigcast.core.scene import NESTED_FOLDER, Canvas, SceneCollection

    col = SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080)])
    col.add_folder("horizontal", "Nested Scenes", holds="part")
    again = SceneCollection.from_json(col.to_text())
    assert [f.name for f in again.part_folders()] == [NESTED_FOLDER] == ["Nested Blooms"]


def test_lights_pick_colors_in_sprigcasts_own_pop_up():
    """(row 30) not the computer's own color window."""
    from pathlib import Path

    text = (Path(__file__).resolve().parents[1] / "src" / "sprigcast" / "app" / "lights_window.py").read_text("utf-8")
    assert "QColorDialog" not in text and "pick_color(" in text


def test_style_rules_and_font_file_fold_under_advanced():
    """(row 35) Style Rules, a box for typed codes, took a third of Pick a Look in most plugins."""
    import sys
    from pathlib import Path

    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    import sprigcast.store
    from sprigcast.app.settings_dialog import SettingsDialog
    from sprigcast.core.source import Source
    from sprigcast.plugins import load_plugin_file

    load_plugin_file(Path(sprigcast.store.__path__[0]) / "break_guard.py")
    mod = sys.modules["sprigcast_plugin_break_guard"]
    cls = next(c for c in vars(mod).values() if isinstance(c, type) and issubclass(c, Source)
               and c.__module__ == mod.__name__ and getattr(c, "steps", None))
    d = SettingsDialog("x", dict(cls.defaults), dict(cls.defaults), None, cls=cls)
    d.show()
    QApplication.processEvents()
    fold, holder = d.advanced_fold, d.advanced_rows
    edit = d.fields["custom_look"]
    # (Petal) the step isn't open, so ask the holder: hidden after opening, and after a change runs _show_rows
    assert fold.property("open") is False and holder.isHidden() and holder.isAncestorOf(edit)
    d._follow()
    QApplication.processEvents()
    assert holder.isHidden() and not edit.isVisibleTo(holder.parentWidget())
    fold.click()
    assert fold.property("open") is True and not holder.isHidden() and edit.isVisibleTo(holder.parentWidget())
    fold.click()
    d._follow()
    assert holder.isHidden()
    d.close()


def test_only_the_middle_of_a_plugin_pop_up_scrolls(monkeypatch):
    """(row 36) Acorn Toss and others scrolled as a whole by 48 px at 1920 x 1080: two scroll bars, the steps moved."""
    import sys
    import time
    from pathlib import Path

    from PySide6.QtCore import QRect
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    import sprigcast.store
    from sprigcast.app import card
    from sprigcast.app.settings_dialog import SettingsDialog
    from sprigcast.core.source import Source
    from sprigcast.plugins import load_plugin_file

    room = QRect(0, 0, 1920, 1040)
    for module in list(sys.modules.values()):
        if getattr(module, "screen_room", None) is card.screen_room and module is not card:
            monkeypatch.setattr(module, "screen_room", lambda widget: room)
    monkeypatch.setattr(card, "screen_room", lambda widget: room)
    load_plugin_file(Path(sprigcast.store.__path__[0]) / "acorn_toss.py")
    mod = sys.modules["sprigcast_plugin_acorn_toss"]
    cls = next(c for c in vars(mod).values() if isinstance(c, type) and issubclass(c, Source)
               and c.__module__ == mod.__name__ and getattr(c, "steps", None))
    d = SettingsDialog("x", dict(cls.defaults), dict(cls.defaults), None, cls=cls)
    d.show()
    for line, *_rest in d.step_lines:
        line.click()
        end = time.monotonic() + 0.15
        while time.monotonic() < end:
            app.processEvents()
        assert d._scroll.verticalScrollBar().maximum() == 0, line.text()
    d.close()


def test_the_larger_preview_draws_the_whole_card_and_the_small_one_waits():
    """(row 38) the expand mark opens the card over the window: the whole card (never a step's close-up), as large
    as fits and no larger than its own size; the small Preview draws nothing while it's open; Esc is Done."""
    import importlib
    import time

    from PySide6.QtCore import QRect, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    from sprigcast.app import card
    from sprigcast.app.settings_dialog import SettingsDialog
    from sprigcast.app.source_preview import SampleGrab
    from sprigcast.core.source import Source

    app = QApplication.instance() or QApplication([])
    room = QRect(0, 0, 1024, 728)  # the smallest screen: the head and foot stay, the picture shrinks
    real = card.screen_room
    card.screen_room = lambda _w: room
    try:
        mod = importlib.import_module("sprigcast.store.canopy_quiz")
        cls = next(c for c in vars(mod).values() if isinstance(c, type) and issubclass(c, Source)
                   and c.__module__ == mod.__name__ and getattr(c, "steps", None))
        grab = SampleGrab(cls)
        d = SettingsDialog(mod.PLUGIN["name"], dict(cls.defaults), dict(cls.defaults), None, cls=cls, grab=grab)
        d.show()

        def pump(s):
            end = time.time() + s
            while time.time() < end:
                app.processEvents()
                time.sleep(0.01)
        pump(0.6)
        button = d.expand_button
        assert button.accessibleName() == "Larger Preview" and button.size().width() == 32
        assert button.geometry().right() < d.preview.width() and button.y() < 20  # top right on the picture
        grab.focus = "a step's close-up"
        seen = []
        real_picture = grab.picture
        grab.picture = lambda settings: (seen.append(grab.simulation or grab.focus), real_picture(settings))[1]
        button.click()
        pump(0.8)
        big = d.big_card
        assert big.isVisible() and d.preview.paused and not d.preview.timer.isActive()
        assert seen and set(seen) == {None}  # the whole card only
        assert grab.focus == "a step's close-up"  # the small one's step is kept for when it's back
        own = big.whole.size(grab._settings)
        assert big.view.width() <= own.width() and big.view.height() <= own.height()
        assert big.card.geometry().bottom() <= d.height() and big.card.x() == 44
        assert big.test.isVisible() and big.done.text() == "Done"
        QTest.keyClick(big.done, Qt.Key.Key_Escape)
        pump(0.3)
        assert not big.isVisible() and not d.preview.paused and getattr(d, "big_preview", None) is None
        d.close()
    finally:
        card.screen_room = real


def test_the_larger_preview_keeps_a_step_that_is_a_whole_moment():
    """(Thyme, Petal) Ending Cards' Ad Break step is a whole card on stream: the Larger Preview shows it; Tier Vote's
    "tab:tiers" is a close-up of part of the card: it doesn't."""
    from sprigcast.app.big_preview import WholeGrab

    class Grab:
        cls = type("Moments", (), {"simulations": staticmethod(lambda _s: [("moment:ad", "Ad Break", ""),
                                                                           ("vote", "Vote", "")])})
        _settings: dict = {}
        focus = None
        seen: list = []

        def __call__(self, _sid, back, _raw, _limit, **_more):
            self.seen.append(self.focus)
            back(None)

    grab = Grab()
    whole = WholeGrab(grab)
    for focus in ("ad", "moment:ad", "vote", "tab:tiers"):
        grab.focus = focus
        whole("x", lambda _p: None, False, 480)
        assert grab.focus == focus  # the small Preview's own step is kept for it
    assert grab.seen == ["ad", "moment:ad", "vote", None]
