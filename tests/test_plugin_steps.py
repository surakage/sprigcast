"""A store plugin that lists `steps` opens as one page of numbered steps (user 2026-12-22, Petal's plugin pages):
every setting still there and saved as before; plugins without `steps` keep their tabs."""

import sys
from pathlib import Path

import pytest

pytest.importorskip("PySide6.QtWidgets")


def _plugin(name):
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    import sprigcast.store
    from sprigcast.plugins import load_plugin_file

    load_plugin_file(Path(sprigcast.store.__path__[0]) / f"{name}.py")
    return sys.modules[f"sprigcast_plugin_{name}"]


def test_plan_puts_each_key_once_looks_in_pick_a_look_and_the_rest_in_more():
    from sprigcast.app import plugin_steps

    class Cls:
        steps = (("Put It On Screen", ()), ("What It Shows", ("lead", "words", "lead")), ("Pick a Look", ("tint",)))

    keys = ["lead", "words", "tint", "text_color", "font", "custom_look", "odd"]
    planned = plugin_steps.plan(Cls, keys)
    assert [t for t, _m in planned] == ["What It Shows", "Pick a Look", "More"]  # the empty step is left out
    assert dict(planned)["What It Shows"] == ["lead", "words"]
    assert dict(planned)["Pick a Look"] == ["tint", "text_color", "font", "custom_look"]  # (Petal 421) Style Rules
    assert dict(planned)["More"] == ["odd"]
    every = [k for _t, m in planned for k in m]
    assert sorted(every) == sorted(keys)


def test_ad_break_opens_as_steps_and_saves_what_is_set():
    mod = _plugin("ad_break")
    cls = mod.AdBreakSource
    from sprigcast.app.settings_dialog import SettingsDialog

    d = SettingsDialog("Ad Break Countdown", dict(cls.defaults), dict(cls.defaults), None, cls=cls)
    # (Petal 421) no More: Style Rules close Pick a Look
    assert d.stepped and d.tabs is None and list(d.step_cards) == ["Quick Start", "Pick a Look"]
    values = d.values()
    assert {k: values[k] for k in ("lead", "before_text", "during_text", "last_color")} == {
        k: cls.defaults[k] for k in ("lead", "before_text", "during_text", "last_color")}
    d._set("before_text", "Stretch break")
    d._set("lead", 90)
    assert d.values()["before_text"] == "Stretch break" and d.values()["lead"] == 90
    # (user 12-27) More is its own page from the Steps list: no Show bar on the step pages
    assert getattr(d, "more_toggle", None) is None
    d.close()


def test_a_plugin_without_steps_keeps_its_tabs():
    mod = _plugin("sponsors")
    cls = next(c for c in vars(mod).values() if isinstance(c, type) and getattr(c, "kind", "") == "countdown"
               or (isinstance(c, type) and c.__name__.endswith("Source") and getattr(c, "defaults", None)))
    cls = type("NoSteps", (cls,), {"steps": ()})  # whatever the plugin has now: one with no steps
    from sprigcast.app.settings_dialog import SettingsDialog

    d = SettingsDialog("Sponsors", dict(cls.defaults), dict(cls.defaults), None, cls=cls)
    assert not d.stepped
    d.close()


def test_a_platform_step_says_sign_in_and_stays_open(monkeypatch):
    """Petal 12-31, one rule for every plugin: only what needs the sign-in is locked (reward lists). Break & End Guard
    works without Twitch, so its line sits on the step that's about it."""
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from sprigcast.app import accounts_page
    from sprigcast.app.settings_dialog import SettingsDialog

    cls = _plugin("break_guard").BreakGuardSource
    monkeypatch.setattr(accounts_page, "signed_in_as", lambda service: "")
    d = SettingsDialog("Break & End Guard", dict(cls.defaults), dict(cls.defaults), None, cls=cls)
    assert len(d.sign_in_buttons) == 1 and d.step_cards["Raid"].isAncestorOf(d.sign_in_buttons[0])
    assert d.rows["raid_to"].isEnabled() and d.rows["every"].isEnabled()
    assert d.values()["raid_message"] == cls.defaults["raid_message"]  # the whole message, in its long box
    monkeypatch.setattr(accounts_page, "signed_in_as", lambda service: "someone")
    d2 = SettingsDialog("Break & End Guard", dict(cls.defaults), dict(cls.defaults), None, cls=cls)
    assert not getattr(d2, "sign_in_buttons", []) and d2.rows["raid_to"].isEnabled()


def test_a_long_page_shows_its_steps_as_tabs_and_saves_every_tab():
    """User 2026-12-23 "Tabs for long pages only": Word Bloom's steps are tabs, one shown at a time;
    a setting on a tab not shown still saves."""
    mod = _plugin("word_bloom")
    cls = mod.WordBloomSource
    from sprigcast.app.settings_dialog import SettingsDialog

    d = SettingsDialog("Word Bloom", dict(cls.defaults), dict(cls.defaults), None, cls=cls)
    d.show()
    chips = d.step_pill.group.buttons()
    names = [c.text() for c in chips]  # a small screen may split a tall step: "Extras", "Extras 2" (Petal rule B)
    assert [n for n in names if not n[-1].isdigit() and n != "More"] == ["Start", "Levels", "Extras", "Leaves", "Sound", "Board", "Look"]
    shown = [t for t, f in d.step_cards.items() if f.isVisible() and t != "More"]  # More (if any) stays under them
    assert shown == ["Quick Start"]
    chips[names.index("Sound")].click()
    assert [t for t, f in d.step_cards.items() if f.isVisible() and t != "More"] == ["Sound and Chat"]
    d._set("level_s", 240)  # on the Game tab, not shown
    assert d.values()["level_s"] == 240
    d.close()
    short = _plugin("ad_break").AdBreakSource
    d = SettingsDialog("Ad Break Countdown", dict(short.defaults), dict(short.defaults), None, cls=short)
    # (user 2026-12-25 "when it is numbered only show that section") a short numbered page is tabbed too: its
    # Steps list picks the one step shown
    assert len(d.step_stack._pages) == len(d.step_cards) >= 2  # every step a page
    d.close()


def test_decimal_settings_get_a_slider_in_steps():
    """(user 2026-12-24 "yes on those ideas") a decimal with a range: a slider that moves in its steps, the box
    beside it takes a typed value too, and Save gets the decimal."""
    mod = _plugin("audio_visualizer")
    cls = mod.AudioVisualizerSource
    from sprigcast.app.settings_dialog import SettingsDialog

    d = SettingsDialog("Audio Visualizer", dict(cls.defaults), dict(cls.defaults), None, cls=cls)
    box = d.fields["sensitivity"]
    slider = box.slider
    assert slider.maximum() == 100 and slider.value() == 10  # 10.0 / 0.1, 1.0 / 0.1
    slider.setValue(5)
    assert d.values()["sensitivity"] == pytest.approx(0.5)
    box.setValue(3.7)  # typed
    assert d.values()["sensitivity"] == pytest.approx(3.7) and slider.value() == 37
    d.close()


def test_color_pill_shows_six_digits_and_saves_the_see_through_part():
    mod = _plugin("ad_break")
    cls = mod.AdBreakSource
    from PySide6.QtWidgets import QLabel, QLineEdit

    from sprigcast.app.settings_dialog import SettingsDialog

    values = {**cls.defaults, "last_color": "#ff000080"}
    d = SettingsDialog("Ad Break Countdown", dict(cls.defaults), values, None, cls=cls)
    edit = d.fields["last_color"]
    pill = edit.parentWidget()
    code = pill.findChild(QLineEdit, "colorCode")
    solid = pill.findChild(QLabel, "seeThrough")
    assert code.text() == "#ff0000" and solid.text() == "50%" and not edit.isVisible()
    code.setText("#00ff00")
    code.textEdited.emit("#00ff00")
    assert d.values()["last_color"] == "#00ff0080"
    d._set("last_color", "#123456")
    assert code.text() == "#123456" and solid.isHidden()
    d.close()


def test_many_of_the_same_thing_are_one_grid_with_one_editor():
    """(Petal pc-08 rule A, user 12-25 "so that we dont have a long scrolling issue") Acorn Toss's throwables: one
    grid of names and prices, one set of rows for the picked one; the others' rows still save."""
    mod = _plugin("acorn_toss")
    cls = mod.AcornTossSource
    from sprigcast.app.settings_dialog import SettingsDialog

    had = {**cls.defaults, "cost_berry": 75, "on_egg": False}
    d = SettingsDialog("Acorn Toss", dict(cls.defaults), had, None, cls=cls)
    d.show()
    grid = d.thing_grids[0]
    cells = grid.grid_cells
    assert len(cells) >= 20 and cells["on_berry"].value.text() == "75" and cells["on_egg"].value.text() == "Off"
    shown = [lead for lead, wrap in grid.grid_editors.items() if not wrap.isHidden()]
    assert shown == [next(iter(cells))]  # one editor at a time
    cells["on_berry"].click()
    assert [lead for lead, wrap in grid.grid_editors.items() if not wrap.isHidden()] == ["on_berry"]
    d.fields["cost_berry"].setValue(90)
    assert cells["on_berry"].value.text() == "90"
    values = d.values()
    assert values["cost_berry"] == 90 and values["on_egg"] is False and values["vol_berry"] == cls.defaults["vol_berry"]
    d.close()


def test_the_grids_prices_are_right_from_the_start(monkeypatch):
    """(Dew, 0.7 build 11) over a window on screen the pop-up is built in pieces, and Acorn Toss's pranks, paid with
    Bits only, all said 1000 (their hidden Leaves price) until one was pressed."""
    from PySide6.QtWidgets import QApplication, QWidget

    from sprigcast.app import breathe
    from sprigcast.app.settings_dialog import SettingsDialog

    monkeypatch.setattr(breathe, "EVERY", 0)  # a pause between every piece, as on a slower PC
    cls = _plugin("acorn_toss").AcornTossSource
    window = QWidget()
    window.show()
    d = SettingsDialog("Acorn Toss", dict(cls.defaults), dict(cls.defaults), window, cls=cls)
    d.show()
    QApplication.processEvents()
    said = {k: c.value.text() for g in d.thing_grids for k, c in g.grid_cells.items()}
    assert said["on_sp_peck"] == str(cls.defaults["bits_sp_peck"])
    d.fields["pay_sp_peck"].setCurrentIndex(d.fields["pay_sp_peck"].findData("leaves"))  # and follow Paid With
    QApplication.processEvents()
    now = {k: c.value.text() for g in d.thing_grids for k, c in g.grid_cells.items()}
    assert now["on_sp_peck"] == f"{cls.defaults['cost_sp_peck']:,}"
    for grid in d.thing_grids:
        next(iter(grid.grid_cells.values())).click()
    assert {k: c.value.text() for g in d.thing_grids for k, c in g.grid_cells.items()} == now  # a press changes nothing
    d.close()
    window.close()


def test_a_tall_step_stays_one_step_on_a_small_screen_and_keeps_every_setting():
    """(Petal 12-27) a step too tall for the screen is never split into "Part 2" steps: the middle scrolls, so the
    Steps list is the same at every size (two columns on a wide screen); every setting still saves."""
    mod = _plugin("break_guard")
    cls = mod.BreakGuardSource
    from sprigcast.app import plugin_steps
    from sprigcast.app.settings_dialog import SettingsDialog

    d = SettingsDialog("Break & End Guard", dict(cls.defaults), dict(cls.defaults), None, cls=cls)
    titles = [t for t in d.step_cards if t != "More"]
    numbers = [d.step_cards[t].number_chip.text() for t in titles]
    assert numbers == [str(n) for n in range(1, len(titles) + 1)]
    assert not [t for t in titles if ", Part " in t]
    assert plugin_steps.WIDE_ROOM  # (wide screens still give a tall step two columns)
    kept = {k for t in titles for k in d.step_cards[t].step_keys}
    assert {k for title, keys in cls.steps for k in keys if k in d.rows} <= kept
    assert kept <= set(d.values())
    d.close()


def test_goal_tracker_goals_are_one_line_each_with_add_and_remove():
    """(Petal plugins10, user OK 2026-12-27) each goal one line (what it counts, to, target, bin) in Quick Start,
    + Add a Goal brings back one that's off, the bin turns one off; the rest of each goal sits in Goal Details."""
    mod = _plugin("goal_tracker")
    cls = mod.GoalTrackerSource
    from sprigcast.app.settings_dialog import SettingsDialog

    d = SettingsDialog("Goal Tracker", dict(cls.defaults), dict(cls.defaults), None, cls=cls)
    assert list(d.step_cards)[:2] == ["Quick Start", "Goal Details"]
    lines = d.row_lines
    assert len(lines) == 3
    shown = lambda: [not line.isHidden() for line, _p in lines]  # noqa: E731
    assert shown() == [True, True, False]  # the defaults: Follows and Subs, the third off
    lines[2][1].setCurrentIndex(lines[2][1].findData("bits"))  # as + Add a Goal does
    assert shown() == [True, True, True] and d.values()["goal_3"] == "bits"
    lines[0][1].setCurrentIndex(lines[0][1].findData(""))  # as the bin does
    assert shown() == [False, True, True] and d.values()["goal_1"] == ""
    d._set("goal_2_target", 25)
    assert d.values()["goal_2_target"] == 25
def test_style_rules_and_font_file_close_pick_a_look_and_more_goes():
    """(Petal check 421, Hickory/Violet) no More step only for Style Rules: they sit last in Pick a Look."""
    from sprigcast.app.settings_dialog import SettingsDialog

    cls = _plugin("goal_tracker").GoalTrackerSource
    d = SettingsDialog("Goal Tracker", dict(cls.defaults), dict(cls.defaults), None, cls=cls)
    look = d.step_cards.get("Pick a Look")
    assert look is not None and "More" not in d.step_cards
    rules = d.rows["custom_look"]
    lay = rules.parentWidget().layout()
    at = lay.indexOf(rules)
    assert at == lay.count() - 1  # last in its card, after Colors and Font File
    d.close()


def test_style_rules_and_font_file_close_pick_a_look_and_more_goes():
    """(Petal check 421, Hickory/Violet) no More step only for Style Rules: they sit last in Pick a Look."""
    from sprigcast.app.settings_dialog import SettingsDialog

    cls = _plugin("goal_tracker").GoalTrackerSource
    d = SettingsDialog("Goal Tracker", dict(cls.defaults), dict(cls.defaults), None, cls=cls)
    look = d.step_cards.get("Pick a Look")
    assert look is not None and "More" not in d.step_cards
    rules = d.rows["custom_look"]
    lay = rules.parentWidget().layout()
    at = lay.indexOf(rules)
    assert at == lay.count() - 1  # last in its card, after Colors and Font File
    d.close()


def test_a_live_list_follows_the_other_settings_and_a_row_button_calls_the_plugin():
    """(Aster, Tier Vote) `live_choices` fills a drop-down from the other settings and reads it again as they change;
    `row_buttons` is a name and a plain button placed by its key in `steps`, calling the plugin with the values."""
    from PySide6.QtWidgets import QComboBox, QPushButton

    from sprigcast.app.settings_dialog import SettingsDialog

    base = _plugin("ad_break").AdBreakSource
    called = []

    class Cls(base):
        __module__ = base.__module__  # (a store plugin's pop-up)
        defaults = {**base.defaults, "lists": "Snacks, Games", "first_list": "Games"}
        steps = (("Quick Start", ("lists", "first_list", "board")),)
        live_choices = {"first_list": lambda v: [(n.strip(), n.strip()) for n in str(v.get("lists", "")).split(",")
                                                 if n.strip()]}
        row_buttons = {"board": ("Tier Board", "Open Board", lambda values, dialog: called.append(values["lists"]))}

    d = SettingsDialog("Ad Break Countdown", dict(Cls.defaults), dict(Cls.defaults), None, cls=Cls)
    pick = d.fields["first_list"]
    assert isinstance(pick, QComboBox) and [pick.itemText(i) for i in range(pick.count())] == ["Snacks", "Games"]
    assert pick.currentData() == "Games"
    d.fields["lists"].setText("Games, Movies")
    assert "lists" in d._watched  # every other setting drives the live list
    assert d._typed_follow.isActive()  # the typed follow waits a moment; then it reads the list again
    d._typed_follow.stop()
    d._follow()
    assert [pick.itemText(i) for i in range(pick.count())] == ["Games", "Movies"] and pick.currentData() == "Games"
    assert "board" in d.rows and "board" not in d.values()
    button = d.rows["board"].findChild(QPushButton)
    assert button.text() == "Open Board" and button.height() >= 28
    button.click()
    assert called == ["Games, Movies"]
    d.close()


@pytest.mark.parametrize(("stem", "wide", "tall"), [("video_requests", 1366, 728), ("video_requests", 1920, 1040),
                                                     ("tier_vote", 1366, 728), ("clip_player", 1920, 1040)])
def test_every_step_is_one_size_and_save_stays_on_the_screen(stem, wide, tall, monkeypatch):
    """(Dew, 0.7 build 6) the pop-up changed height on each step: the Steps list moved under the mouse, so the wrong
    step was clicked, and a tall step put Cancel and Save under the screen."""
    from PySide6.QtCore import QPoint, QRect
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    from sprigcast.app import card
    from sprigcast.app.settings_dialog import SettingsDialog
    from sprigcast.core.source import Source

    room = QRect(0, 0, wide, tall)
    for module in list(sys.modules.values()):  # (some modules hold it by name)
        if getattr(module, "screen_room", None) is card.screen_room and module is not card:
            monkeypatch.setattr(module, "screen_room", lambda widget: room)
    monkeypatch.setattr(card, "screen_room", lambda widget: room)
    mod = _plugin(stem)
    cls = next(c for c in vars(mod).values() if isinstance(c, type) and issubclass(c, Source)
               and c.__module__ == mod.__name__ and getattr(c, "steps", None))
    d = SettingsDialog(mod.PLUGIN["name"], dict(cls.defaults), dict(cls.defaults), None, cls=cls)
    d.show()
    QTest.qWait(150)  # (it's put back in its place up to 80 ms later)
    seen = set()
    for line, *_rest in d.step_lines:
        line.click()
        QTest.qWait(120)
        QApplication.processEvents()
        frame = d.frameGeometry()
        assert room.contains(frame), (line.text(), frame)
        seen.add((frame.x(), frame.y(), frame.width(), frame.height(), d.step_lines[0][0].mapTo(d, QPoint()).y(),
                  d.step_page.width()))  # (the panels' right edge too, beside a scroll bar or not)
    assert len(d.step_lines) > 1
    assert len(seen) == 1, seen
    d.close()


def test_a_grid_makes_a_things_rows_when_it_is_picked(monkeypatch):
    """(Dew, 0.7 build 12) Acorn Toss took a second to open: 69 things' rows were made to show four. Now the picked
    one's only; the cells' prices, what is saved and Set Them All are as if every row was there."""
    from sprigcast.app import message
    from sprigcast.app.settings_dialog import SettingsDialog

    monkeypatch.setattr(message, "confirm", lambda *_a, **_k: True)  # Set Them All asks first
    cls = _plugin("acorn_toss").AcornTossSource
    had = {**cls.defaults, "cost_berry": 75, "on_egg": False, "pay_pie": "both", "pay_duck": "free",
           "pay_sp_ink": "leaves", "bits_sp_peck": "100", "vol_mud": 40}

    def said(d):
        return {k: c.value.text() for g in d.thing_grids for k, c in g.grid_cells.items()}

    d = SettingsDialog("Acorn Toss", dict(cls.defaults), had, None, cls=cls)
    things = sum(len(g.grid_cells) for g in d.thing_grids)
    assert len(d._unbuilt) == things - len(d.thing_grids) and not dict.__contains__(d.fields, "cost_berry")
    before, values = said(d), d.values()
    assert values == {**values, **had} and d.to_save(had) == had
    d.thing_grids[0].grid_cells["on_berry"].click()
    assert dict.__contains__(d.fields, "cost_berry") and len(d._unbuilt) == things - len(d.thing_grids) - 1
    d.build_all_cards()  # every row made: the same words, the same values
    assert not d._unbuilt and not d._lazy_values and said(d) == before and d.values() == values
    d.close()

    d = SettingsDialog("Acorn Toss", dict(cls.defaults), had, None, cls=cls)
    d._set("all_group", "everything")
    d._set("all_pay", "leaves")
    d._set("all_cost", 40)
    waiting = len(d._unbuilt)
    cls.note_buttons["all_group"][2](d)
    assert len(d._unbuilt) == waiting and said(d)["on_berry"] == said(d)["on_sp_peck"] == "40"
    d.thing_grids[0].grid_cells["on_berry"].click()
    assert d.fields["cost_berry"].value() == 40 and d.fields["pay_berry"].currentData() == "leaves"
    assert d.values()["cost_sp_peck"] == 40
    d.close()


def test_a_hidden_rows_unit_takes_no_room(monkeypatch):
    """Petal 12-31: Break & End Guard's "s" after No-Ad Wait stopped 20 px short of the edge, as wide as the "points"
    of a row that's hidden until viewers pick raids."""
    from PySide6.QtWidgets import QApplication, QLabel

    QApplication.instance() or QApplication([])
    from sprigcast.app.settings_dialog import SettingsDialog

    cls = _plugin("break_guard").BreakGuardSource
    # (the ads have a step of their own since: the two on one card again, as they were)
    monkeypatch.setattr(cls, "steps", (("Quick Start", ("no_ad_wait", "viewer_raid_picks", "raid_pick_cost")),))
    d = SettingsDialog("Break & End Guard", dict(cls.defaults), dict(cls.defaults), None, cls=cls)
    units = {key: next(u for u in d.rows[key].findChildren(QLabel) if u.text() == words)
             for key, words in (("no_ad_wait", "s"), ("raid_pick_cost", "points"))}
    own = {key: u.fontMetrics().horizontalAdvance(u.text()) + 4 for key, u in units.items()}
    assert own["no_ad_wait"] < own["raid_pick_cost"]
    for on, wide in ((False, own["no_ad_wait"]), (True, own["raid_pick_cost"]), (False, own["no_ad_wait"])):
        d.fields["viewer_raid_picks"].setChecked(on)
        assert units["no_ad_wait"].width() == wide
    d.fields["viewer_raid_picks"].setChecked(True)
    assert units["raid_pick_cost"].width() == units["no_ad_wait"].width()  # both boxes in one line
    d.close()

def test_accent_color_shows_only_where_it_does_something():
    """(Petal 12-31) In the seasonal look, the default, a card's Accent Color changes nothing: its row hides, and
    comes back with any other look or a card color of your own."""
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from sprigcast.app.settings_dialog import SettingsDialog
    from sprigcast.core import style

    for name, kind in (("countdown", "CountdownSource"), ("break_guard", "BreakGuardSource"), ("pinned", "PinnedSource")):
        cls = getattr(_plugin(name), kind)
        d = SettingsDialog(name, dict(cls.defaults), dict(cls.defaults), None, cls=cls)
        assert d.rows["accent_color"].isHidden(), name
        for key, value, hidden in (("custom_look", style.LOOKS["Neon"]["custom_look"], False), ("custom_look", "", True),
                                   ("card_color", "#802020ff", False)):
            d._set(key, value)
            d._typed_follow.timeout.emit()
            assert d.rows["accent_color"].isHidden() is hidden, (name, key)
        d.close()
    cls = _plugin("ticker").TickerSource  # it has a look of its own
    d = SettingsDialog("Ticker", dict(cls.defaults), dict(cls.defaults), None, cls=cls)
    assert not d.rows["accent_color"].isHidden()
    d.close()


LONE_ROWS = """
import importlib, pkgutil
import sprigcast.store as store
from sprigcast.app import plugin_steps
from sprigcast.core.source import Source
for found in pkgutil.iter_modules(store.__path__):
    module = importlib.import_module(f"sprigcast.store.{found.name}")
    for cls in vars(module).values():
        if isinstance(cls, type) and issubclass(cls, Source) and cls.__module__ == module.__name__ \\
                and getattr(cls, "steps", None):
            away = set(getattr(cls, "unshown", None) or ())
            if len(dict(plugin_steps.plan(cls, [k for k in cls.defaults if k not in away])).get("More", ())) == 1:
                print("lone", found.name)
print("all read")
"""


def test_a_step_is_never_one_lone_row_under_more():
    """(Petal's review, 2026-12-31) one setting left over sat on a page of its own: it belongs with the others. In a
    run of its own: every plugin read here would stay known to the tests after it (test_plugin_store)."""
    import subprocess

    ran = subprocess.run([sys.executable, "-c", LONE_ROWS], capture_output=True, text=True, timeout=120)
    assert ran.stdout.split("\n")[:-1] == ["all read"], ran.stdout + ran.stderr[-2000:]


@pytest.fixture
def pop_up_for():
    """A store plugin's settings pop-up with some settings saved, closed again after the test."""
    from sprigcast.app.settings_dialog import SettingsDialog
    from sprigcast.core import source
    from sprigcast.core.source import Source

    made, known = [], dict(source._REGISTRY)

    def make(stem, saved):
        cls = next(c for c in vars(_plugin(stem)).values() if isinstance(c, type) and issubclass(c, Source)
                   and c.__module__.endswith(stem) and getattr(c, "steps", None))
        made.append(SettingsDialog(cls.label, dict(cls.defaults), {**cls.defaults, **saved}, None, cls=cls))
        return made[-1]

    yield make
    for d in made:
        d.close()
    for kind in set(source._REGISTRY) - set(known):
        del source._REGISTRY[kind]  # the store's list must not find it added in later tests (test_plugin_store)


@pytest.mark.parametrize("stem,key,old", [("emote_wall", "speed", 8), ("ticker", "speed", 9),
                                          ("now_playing", "slide_speed", 5)])
def test_a_speed_saved_as_a_number_stays(pop_up_for, caplog, stem, key, old):
    """Speed is Slow, Medium or Fast now; a number saved before keeps its pace until another one is picked."""
    caplog.set_level("INFO")
    d = pop_up_for(stem, {key: old})
    box = d.fields[key]
    assert box.currentText() == "Your Own Speed" and d.values()[key] == old
    assert f"settings: {key} is {old}, not one of its choices now: kept" in caplog.text
    box.setCurrentIndex(box.findText("Medium"))
    assert d.values()[key] == d._cls.defaults[key]


def test_instant_replay_hides_the_corner_rows_while_nothing_is_there(pop_up_for):
    d = pop_up_for("instant_replay", {})
    assert d.rows["corner_at"].isHidden() and d.rows["corner_size"].isHidden() and not d.rows["corner"].isHidden()


def test_a_step_opens_without_its_words_selected(pop_up_for, caplog):
    """(Petal 12-31) Hydration's reminder words were selected as its step opened: one key would have wiped them. The
    same when hiding a page hands the keyboard on (a Mac's click doesn't take it)."""
    from PySide6.QtWidgets import QApplication

    caplog.set_level("INFO")
    d = pop_up_for("hydration", {})
    d.show()
    QApplication.processEvents()
    d.step_lines[1][0].click()
    QApplication.processEvents()
    words = d.fields["text"]
    assert not words.textCursor().hasSelection() and not words.hasFocus()
    d.step_lines[0][0].click()
    d.fields["every"].setFocus()
    from sprigcast.app import plugin_steps

    plugin_steps._go_to_step(d, 1, d.step_lines[1][2])
    assert not d.step_lines[1][2].isAncestorOf(d.focusWidget())


def test_numbers_read_well(pop_up_for):
    """(Petal 12-31, row 39) every count says its unit, no needless ".0", and 10,000 has its comma."""
    from PySide6.QtWidgets import QLabel

    crown = pop_up_for("fan_crown", {})
    assert crown.fields["highest_cost"].text().replace("\u202f", ",").replace(".", ",") == "10,000"
    assert crown.values()["highest_cost"] == 10000
    assert "points" in [w.text() for w in crown.rows["highest_cost"].findChildren(QLabel)]
    assert pop_up_for("critter_battles", {}).fields["accept_s"].text() == "30"
    assert pop_up_for("slide_show", {}).fields["width"].text() == "1920"
    deaths = pop_up_for("death_count", {"seconds": 2.5})
    assert deaths.fields["seconds"].text() == "2.5"


def test_the_monthly_reset_has_one_name(pop_up_for):
    for stem in ("letter_race", "punishments", "roll_call"):
        assert pop_up_for(stem, {})._name("monthly_reset") == "Reset Each Month"


def test_a_size_is_picked_by_name_and_another_one_stays(pop_up_for, caplog):
    """(Petal 12-31) Slide Show and Sponsors asked for a width and a height in px."""
    from PySide6.QtWidgets import QComboBox

    caplog.set_level("INFO")
    d = pop_up_for("slide_show", {})
    pick = d.rows["width"].findChild(QComboBox)
    assert pick.currentText() == "Full Screen" and "height" not in dict.keys(d.rows)
    pick.setCurrentIndex(pick.findText("Vertical"))
    assert (d.values()["width"], d.values()["height"]) == (1080, 1920)
    odd = pop_up_for("sponsors", {"width": 777, "height": 111})
    assert (odd.values()["width"], odd.values()["height"]) == (777, 111)
    assert "settings: 777 by 111 isn't one of its sizes: kept" in caplog.text


def test_an_empty_step_leaves_the_list(pop_up_for):
    """(Petal 12-31) Text to Speech's Voice step was blank for the built-in voices."""
    d = pop_up_for("text_to_speech", {})
    names = list(d.step_cards)
    line = d.step_lines[names.index("Voice")][0]
    assert line.isHidden()
    shown = [li.number.text() for li, _t, _f in d.step_lines if not li.isHidden()]
    assert shown == [str(n + 1) for n in range(len(shown))]
    box = d.fields["engine"]
    box.setCurrentIndex(box.findData("azure"))
    assert not line.isHidden()


def test_the_clip_player_shows_only_what_a_clip_uses(pop_up_for):
    d = pop_up_for("clip_player", {"loop": True})
    assert "More" not in d.step_cards and not {"path", "loop", "hw_decode"} & set(dict.keys(d.rows))
    assert d.values()["loop"] is True  # kept as saved


def test_come_back_waits_for_a_bloom_and_two_words_get_one_line(pop_up_for):
    """(Petal 12-31) Come Back After had nothing to come back from; "Back in" sat in a tall box."""
    from PySide6.QtWidgets import QLineEdit

    dialog = pop_up_for("punishments", {})
    assert dialog.shows_when["switch_back"] == ("exercise_bloom", None)
    assert isinstance(pop_up_for("break_guard", {}).fields["text"], QLineEdit)


def test_acorn_toss_goals_turn_on_with_a_switch_and_keep_their_number():
    """(Petal 12-31) "(0: Off)" is a switch; a garden saved with 0 opens with it off, one with a number with it on."""
    from sprigcast.app.settings_dialog import SettingsDialog

    cls = _plugin("acorn_toss").AcornTossSource
    d = SettingsDialog("Acorn Toss", dict(cls.defaults), {**cls.defaults, "storm_goal": 750, "mess_stay": 0}, None, cls=cls)
    on = {k: d.rows[k].switch.isChecked() for k in cls.off_at_zero}
    assert on == {"free_every": False, "storm_goal": True, "storm_bits_goal": False, "golden_goal": False, "mess_stay": False}
    d.rows["storm_goal"].switch.setChecked(False)
    assert d.values()["storm_goal"] == 0
    d.rows["storm_goal"].switch.setChecked(True)
    d.rows["golden_goal"].switch.setChecked(True)
    said = d.values()
    assert said["storm_goal"] == 750 and said["golden_goal"] == 1000 and said["mess_stay"] == 0
    # each thing is a card; the picked one's rows are in a panel of their own, under its name
    grid = d.thing_grids[1]
    editors = grid.grid_editors
    lead = list(grid.grid_cells)[2]
    grid.grid_cells[lead].click()
    assert not editors[lead].isHidden() and not grid.isAncestorOf(editors[lead])
    d.close()


def test_acorn_toss_hides_what_says_nothing_while_its_goal_is_off(pop_up_for):
    d = pop_up_for("acorn_toss", {})
    assert d.rows["say_storm"].isHidden() and d.rows["say_golden"].isHidden()
    assert not d.rows["storm_s"].isHidden()  # a moderator's !toss storm still starts one
    d = pop_up_for("acorn_toss", {"storm_bits_goal": 500})  # either goal is enough
    assert not d.rows["say_storm"].isHidden() and d.rows["say_golden"].isHidden()


def test_every_preview_under_the_steps_is_one_size(monkeypatch):
    """(Petal 12-31) Critter Catch's stood 80 px taller, so its foot was cut off and the steps scrolled."""
    from types import SimpleNamespace

    from PySide6.QtWidgets import QScrollArea, QVBoxLayout, QWidget

    from sprigcast.app import plugin_steps, source_preview

    monkeypatch.setattr(source_preview, "shown", lambda *_a: SimpleNamespace(shape=(900, 600, 4)))
    _plugin("ticker")  # (an app to make widgets with)
    holder, page, view = QWidget(), QWidget(), QWidget()
    holder.resize(258, 600)
    page.setMinimumHeight(2000)
    fake = SimpleNamespace(preview=view, step_left=(holder, QVBoxLayout(holder)), step_lines=[1], step_page=page, _cls=None,
                           _kept={}, values=dict, parentWidget=lambda: page, _scroll=QScrollArea())
    plugin_steps.fit_preview(fake)
    assert view.height() == plugin_steps.PREVIEW_H


def test_a_pop_up_with_nothing_to_set_is_named_in_the_log_once(caplog):
    """(Lichen and Dew, builds 15 and 16) Random Clip Player's frame opened as "Steps" over nothing, and the log was
    quiet: a plan with no step says so, once per kind."""
    import logging

    from sprigcast.app import plugin_steps

    class Bare:
        kind = "test_bare_frame"

    caplog.set_level(logging.INFO)
    assert plugin_steps.plan(Bare, []) == []
    assert plugin_steps.plan(Bare, []) == []
    assert caplog.text.count("settings: test_bare_frame's pop-up has no step to show") == 1
    caplog.clear()
    plugin_steps.plan(Bare, ["odd"])
    assert "no step to show" not in caplog.text
