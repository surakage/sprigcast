"""Cards in a plugin's settings steps (app/step_cards.py): each keeps its setting, a hidden one leaves no hole, and a
page opened from a button comes back."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication, QPushButton  # noqa: E402

from sprigcast.app import step_cards  # noqa: E402
from sprigcast.app.settings_dialog import SettingsDialog  # noqa: E402


class Game:
    label = "Card Game"
    defaults = {"rounds": 3, "level": "normal", "time": 60, "twitch": True, "kick": False, "spin": True,
                "speed": True, "teams": False, "lock": True, "own": True, "say": True, "start_words": "Go!", "end_words": "Done",
                "sound_a": 100, "sound_b": 50, "mode": "solo", "least": 6, "most": 12, "jar_a": "", "jar_b": "Rock",
                "wedges": "wilt, 500, 300, free", "mine": "a\nb"}
    choices = {"level": [("normal", "Normal"), ("hard", "Hard")], "mode": [("solo", "Solo"), ("duo", "Duo")]}
    ranges = {"rounds": (1, 9, 1, ""), "time": (5, 300, 1, "s"), "least": (1, 60, 1, "min"), "most": (1, 60, 1, "min"),
              "sound_a": (0, 200, 5, "%"), "sound_b": (0, 200, 5, "%")}
    labels = {"spin": "Spins on Its Own", "say": "Each Level", "least": "A Visit Lasts"}
    shows_when = {"speed": ("mode", ("solo",)), "teams": ("mode", ("solo",)), "lock": ("mode", ("solo",)),
                  "spin": ("mode", ("solo",)), "start_words": ("say", (True,)), "end_words": ("say", (True,)),
                  "sound_a": ("spin", (True,)), "sound_b": ("spin", (True,))}
    steps = (("Quick Start", ("rounds", "level", "time", "twitch", "kick")),
             ("Game", ("mode", "least", "spin", "speed", "teams", "lock")),
             ("Sound and Chat", ("say", "start_words", "end_words", "sound_a", "sound_b", "jar_a", "jar_b")),
             ("Wheel", ("wedges", "own", "mine")),
             ("More Numbers", ("most",)))
    step_bars = {"spin": "Extras"}
    long_text = ("start_words", "end_words", "wedges", "mine")
    tile_grid = {"wedges": {"across": 2, "count": 4, "kinds": (("points", "Points"), ("wilt", "Wilt"),
                                                               ("free", "Free Pick")),
                            "short": {"free": "Free"}, "number": (1, 100000, 50), "start": "wilt, 500, 300, free",
                            "colors": lambda text: ["#ff0000" if "wilt" in w else "#00ff00" for w in text.split(",")],
                            "edit": "This Wedge", "reset": "Reset Wedges"}}
    place_cards = ("twitch", "kick")
    switch_cards = {"spin": "refresh", "speed": ("stopwatch", "At the End"), "teams": "people", "lock": "lock",
                    "own": ("edit", ("mine", lambda text: len(str(text).split()), "{n} Puzzles", "1 Puzzle"))}
    pick_cards = {"mode": {"solo": ("star", "Alone"), "duo": "people"}}
    setups = {"step": "Quick Start", "cards": (("Short", "1 Round", "next", {"rounds": 1, "lock": False}),
                                               ("Full", "3 Rounds", "star", {"rounds": 3, "lock": True}))}
    keep_one = (("twitch", "kick"),)
    fills = {"level": {"normal": {"time": 60}, "hard": {"time": 20}}}
    edit_words = {"say": ("start_words", "end_words")}
    opens = {"sound_a": ("Each Sound", "Choose", ("sound_a", "sound_b"))}
    page_cards = {"jar_a": (("First Jar", "folder", ("jar_a",), "Pick a Reward"),
                            ("Second Jar", "folder", ("jar_b",), "Pick a Reward"))}
    number_pairs = {"least": ("most", "to")}


@pytest.fixture
def dialog(monkeypatch):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr("sprigcast.app.settings_dialog._store_plugin", lambda cls: True)
    made = SettingsDialog("Card Game", dict(Game.defaults), dict(Game.defaults), None, cls=Game)
    made.show()
    app.processEvents()
    yield made
    made.close()


def _grid(dialog, kind):
    return next(g for g in dialog.card_grids if g.kind == kind)


def _places(grid):
    return [grid.lay.getItemPosition(grid.lay.indexOf(c))[:2] for c in grid.cards if not c.isHidden()]


def test_opening_and_saving_changes_nothing(dialog):
    assert {k: dialog.values()[k] for k in Game.defaults} == Game.defaults


def test_a_press_on_a_card_turns_its_setting(dialog):
    card = dialog.rows["spin"]
    card.pressed.emit()
    assert dialog.values()["spin"] is False
    dialog.rows["kick"].pressed.emit()
    assert dialog.values()["kick"] is True


def test_cards_deal_three_across_or_two_and_leave_no_hole(dialog):
    grid = _grid(dialog, "switch")
    assert _places(grid) == [(0, 0), (0, 1), (1, 0), (1, 1)]  # (four: two across)
    dialog.rows["speed"].hide()
    grid.deal()
    assert _places(grid) == [(0, 0), (0, 1), (0, 2)]
    assert len({c.height() for c in grid.cards if not c.isHidden()}) == 1


def test_a_panel_whose_cards_are_all_hidden_goes(dialog):
    game = next(f for f, held in dialog.step_panels.items() if held and held[0].panel.title_words.text() == "Extras")
    panel = dialog.step_panels[game][0]
    assert not panel.isHidden()
    _grid(dialog, "pick").cards[1].pressed.emit()
    assert dialog.values()["mode"] == "duo"
    assert panel.isHidden()
    _grid(dialog, "pick").cards[0].pressed.emit()
    assert not panel.isHidden()


def test_a_setup_fills_its_settings_and_is_ringed_while_they_match(dialog):
    short, full = _grid(dialog, "setup").cards
    assert full.ringed and not short.ringed
    short.pressed.emit()
    assert (dialog.values()["rounds"], dialog.values()["lock"]) == (1, False)
    assert short.ringed and not full.ringed
    dialog._set("rounds", 5)
    assert not short.ringed and not full.ringed


def test_a_pick_fills_a_number_and_a_typed_one_stays(dialog):
    dialog._set("level", "hard")
    assert dialog.values()["time"] == 20
    dialog._set("time", 33)
    assert dialog.values()["time"] == 33


def test_saved_numbers_stay_when_the_page_opens(monkeypatch):
    QApplication.instance() or QApplication([])
    monkeypatch.setattr("sprigcast.app.settings_dialog._store_plugin", lambda cls: True)
    made = SettingsDialog("Card Game", dict(Game.defaults), {**Game.defaults, "level": "hard", "time": 77}, None,
                          cls=Game)
    assert made.values()["time"] == 77
    made.close()


def test_edit_words_opens_in_the_step_and_comes_back(dialog):
    say = dialog.rows["say"]
    button = next(b for b in say.findChildren(QPushButton) if b.text() == "Edit Words")
    pages = dialog.card_pages[0]
    button.click()
    assert pages.frame.isHidden() and not pages.pages[0].isHidden()
    assert pages.pages[0].back_link.text().endswith("Each Level")
    assert pages.pages[0].isAncestorOf(dialog.fields["start_words"])
    pages.pages[0].back_link.click()
    assert not pages.frame.isHidden() and pages.pages[0].isHidden()


def test_a_button_goes_with_the_rows_it_opens(dialog):
    button = next(b for b in dialog.rows["say"].findChildren(QPushButton) if b.text() == "Edit Words")
    choose = next(b for b in dialog.findChildren(QPushButton) if b.text() == "Choose")
    assert not button.isHidden() and not choose.parentWidget().isHidden()
    dialog._set("say", False)
    dialog._set("spin", False)
    assert button.isHidden() and choose.parentWidget().isHidden()


def test_picking_a_step_closes_an_open_page(dialog):
    pages = dialog.card_pages[0]
    pages.open(0)
    dialog.step_lines[0][0].click()
    assert pages.shown is None and pages.pages[0].isHidden()


def test_a_page_card_says_what_is_picked(dialog):
    first, second = _grid(dialog, "page").cards
    assert first.note.full == "Pick a Reward" and second.note.full == "Rock"
    dialog._set("jar_a", "Splash")
    assert first.note.full == "Splash"


def test_two_numbers_stand_on_one_row(dialog):
    row = dialog.rows["least"]
    assert row.isAncestorOf(dialog.fields["least"]) and row.isAncestorOf(dialog.fields["most"])
    dialog._set("most", 20)
    assert dialog.values()["most"] == 20


def test_a_long_name_takes_a_second_line_before_it_is_cut():
    QApplication.instance() or QApplication([])
    words = step_cards._name("Dernière manche en vitesse pour tout le monde", 2)
    words.ensurePolished()
    lines = words.split(150)
    assert len(lines) == 2 and not lines[0].endswith("…")
    assert words.split(2000) == ["Dernière manche en vitesse pour tout le monde"]


def test_a_tile_is_picked_and_changed(dialog):
    tiles = dialog.rows["wedges"]
    assert [t.text() for t in tiles.tiles] == ["Wilt", "500", "300", "Free"]
    tiles.tiles[1].click()
    tiles.number.setValue(2500)
    assert dialog.values()["wedges"] == "wilt, 2500, 300, free" and tiles.tiles[1].text() == "2,500"
    tiles.kind.setCurrentIndex(tiles.kind.findData("wilt"))
    assert dialog.values()["wedges"] == "wilt, wilt, 300, free"
    assert tiles.tiles[1].colour == "#ff0000" and tiles.number.isHidden()
    tiles.pick(2)
    assert not tiles.kind.isEnabled()  # (the last points on the wheel)
    next(b for b in dialog.findChildren(QPushButton) if b.text() == "Reset Wedges").click()
    assert dialog.values()["wedges"] == Game.defaults["wedges"]


def test_a_second_line_counts(dialog):
    card = dialog.rows["own"]
    assert card.note.full == "2 Puzzles"
    dialog._set("mine", "a")
    assert card.note.full == "1 Puzzle"


def test_the_last_one_on_stays_on(dialog):
    assert not dialog.fields["twitch"].isEnabled()  # (Kick is off)
    dialog.rows["twitch"].pressed.emit()
    assert dialog.values()["twitch"] is True
    dialog.rows["kick"].pressed.emit()
    dialog.rows["twitch"].pressed.emit()
    assert dialog.values()["twitch"] is False and not dialog.fields["kick"].isEnabled()


def test_a_card_s_second_line_wraps_once_before_it_is_cut(dialog):
    """(Dew, build 6: a Basket card said "Throw a Honey ..." for the reward picked in it) What's picked in a card
    takes a second line before it is cut, and the grid's cards grow by that line together."""
    dialog.step_lines[2][0].click()
    QApplication.processEvents()
    grid = _grid(dialog, "page")
    first, second = grid.cards
    before = first.height()
    width = max(20, (grid.width() - step_cards.GAP * (grid.across - 1)) // grid.across - first.room)
    words = "Throw a Honey Basket at the Critter on the Stage"
    assert first.note.fontMetrics().horizontalAdvance(words) > width  # (it needs the second line here)
    box = dialog.fields["jar_a"]
    if hasattr(box, "setText"):
        box.setText(words)
    else:
        box.setEditText(words)
    QApplication.processEvents()
    assert first.note.full == words
    lines = first.note.text().split("\n")
    assert len(lines) == 2 and not lines[0].endswith("…")
    assert first.height() == second.height() > before


def test_cards_that_grow_while_their_step_is_hidden_never_overlap():
    """In Spanish a name takes a second line, so the cards grow: a grid on a step not shown yet has to pass it on."""
    from PySide6.QtWidgets import QStackedWidget, QVBoxLayout, QWidget

    from sprigcast.app.live_stage import Switch

    app = QApplication.instance() or QApplication([])
    stack, page = QStackedWidget(), QWidget()
    stack.addWidget(QWidget())
    stack.addWidget(page)
    column = QVBoxLayout(page)
    grid = step_cards.Grid("switch")
    for n in range(6):
        grid.add(step_cards.switch_card(Switch(), f"Respuestas largas en el chat {n}", "chat"))
    column.addWidget(grid)
    column.addStretch(1)
    stack.resize(420, 700)
    stack.show()
    app.processEvents()
    stack.setCurrentIndex(1)
    for _ in range(4):
        app.processEvents()
    assert grid.cards[3].y() >= grid.cards[0].geometry().bottom() + 1
    assert grid.height() >= grid.cards[3].geometry().bottom() + 1
    stack.close()
