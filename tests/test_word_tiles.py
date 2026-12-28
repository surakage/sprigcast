"""A text of lines as word tiles in a plugin's settings step (app/word_tiles.py): the hidden box keeps the text."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication, QPushButton  # noqa: E402

from sprigcast.app.settings_dialog import SettingsDialog  # noqa: E402


class Game:
    label = "Tile Game"
    defaults = {"on": True, "squares": "Rage quits\nCat on the desk", "folder": "", "topics": "A color | red, blue\nAn animal"}
    labels = {"squares": "Your Squares", "topics": "Categories"}
    long_text = ("squares", "topics")
    steps = (("Quick Start", ("on",)), ("Squares", ("squares", "folder")), ("Topics", ("topics",)))
    word_tiles = {"squares": {"across": 3, "most": 4, "length": 28, "pictures": "folder"},
                  "topics": {"columns": ("Category", "Right Answers"), "least": 1}}


@pytest.fixture
def dialog(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr("sprigcast.app.settings_dialog._store_plugin", lambda cls: True)
    Game.word_tiles["squares"]["home"] = lambda: str(tmp_path / "home")
    made = SettingsDialog("Tile Game", dict(Game.defaults), dict(Game.defaults), None, cls=Game)
    made.show()
    app.processEvents()
    yield made
    made.close()


def test_lines_are_tiles_and_a_press_opens_one(dialog):
    tiles = dialog.rows["squares"]
    assert tiles.lines() == ["Rage quits", "Cat on the desk"] and tiles.card.isHidden()
    tiles.tiles[1].click()
    assert not tiles.card.isHidden() and tiles.edits[0].text() == "Cat on the desk" and tiles.tiles[1].picked
    tiles.edits[0].setText("Dog on the desk")
    tiles.edits[0].textEdited.emit("Dog on the desk")
    assert dialog.values()["squares"] == "Rage quits\nDog on the desk" and tiles.tiles[1].text() == "Dog on the desk"
    tiles.bin.click()
    assert dialog.values()["squares"] == "Rage quits" and tiles.card.isHidden()


def test_add_makes_a_line_once_it_has_words_and_stops_at_the_most(dialog):
    tiles = dialog.rows["squares"]
    tiles.add.click()
    assert dialog.values()["squares"] == Game.defaults["squares"] and tiles.at == 2  # (nothing saved without words)
    tiles.tiles[0].click()
    assert len(tiles.items) == 2  # the empty one went
    for words in ("Three", "Four"):
        tiles.add.click()
        tiles.edits[0].setText(words)
        tiles.edits[0].textEdited.emit(words)
    assert dialog.values()["squares"].splitlines()[2:] == ["Three", "Four"] and tiles.add.isHidden()


def test_pictures_make_lines_and_one_is_changed(dialog, tmp_path):
    tiles = dialog.rows["squares"]
    assert next(b for b in dialog.findChildren(QPushButton) if b.text() == "Add Pictures") is tiles.bar_button
    for name in ("raid_time.png", "Rage Quits.png", "other.webp"):
        (tmp_path / name).write_bytes(b"x")
    tiles.add_pictures(paths=[str(tmp_path / "raid_time.png"), str(tmp_path / "Rage Quits.png")])
    assert dialog.values()["squares"].splitlines() == ["Rage quits", "Cat on the desk", "raid time"]
    home = tmp_path / "home"
    assert dialog.values()["folder"] == str(home) and sorted(f.name for f in home.iterdir()) == ["Rage Quits.png", "raid time.png"]
    tiles.pick(1)
    tiles.change_picture(path=str(tmp_path / "other.webp"))
    assert tiles.picture.text() == "Cat on the desk.webp"


def test_columns_are_rows_of_the_card_and_an_empty_one_leaves_no_bar(dialog):
    tiles = dialog.rows["topics"]
    assert [t.text() for t in tiles.tiles] == ["A color", "An animal"] and tiles.bar_button is None
    tiles.pick(0)
    assert [e.text() for e in tiles.edits] == ["A color", "red, blue"]
    tiles.pick(1)
    tiles.edits[1].setText("cat, dog")
    tiles.edits[1].textEdited.emit("cat, dog")
    assert dialog.values()["topics"] == "A color | red, blue\nAn animal | cat, dog"
    tiles.edits[1].setText("")
    tiles.edits[1].textEdited.emit("")
    assert dialog.values()["topics"] == "A color | red, blue\nAn animal"
    tiles.bin.click()
    assert tiles.lines() == ["A color"]
    tiles.pick(0)
    assert not tiles.bin.isEnabled()  # (least: 1)


def test_a_reset_text_shows_again(dialog):
    tiles = dialog.rows["squares"]
    dialog.fields["squares"].setPlainText("One\nTwo\nThree")
    assert tiles.lines() == ["One", "Two", "Three"]


def test_a_long_name_takes_two_lines_before_it_is_cut(dialog):
    tile = dialog.rows["squares"].tiles[0]
    size = tile.fontMetrics()
    tile.setText("Something you take on a trip")
    wide = size.horizontalAdvance("Something you take")
    assert tile.lines_in(size, wide + 4) == ["Something you take", "on a trip"]
    assert tile.lines_in(size, 10_000) == ["Something you take on a trip"]


class Wheel:
    label = "Wheel Game"
    defaults = {"on": True, "own": "# my puzzles\nThing | ALARM CLOCK  # easy\nnot a puzzle\nPlace | THE MOON"}
    labels = {"own": "Your Puzzles"}
    long_text = ("own",)
    steps = (("Quick Start", ("on",)), ("Puzzles", ("own",)))
    word_tiles = {"own": {"across": 2, "columns": ("Category", "Answer"), "title": 1, "under": 0, "notes": "#",
                          "paste": "Paste Many", "fits": lambda line: "MOON" not in line}}


@pytest.fixture
def wheel(monkeypatch):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr("sprigcast.app.settings_dialog._store_plugin", lambda cls: True)
    made = SettingsDialog("Wheel Game", dict(Wheel.defaults), dict(Wheel.defaults), None, cls=Wheel)
    made.show()
    app.processEvents()
    yield made
    made.close()


def test_a_tile_can_be_named_by_its_second_part_and_notes_stay_untouched(wheel):
    """(Zinnia 2026-12-28, Lucky Leaf Wheel's "Category | ANSWER") the answer is the tile, the category sits under
    it; a note line, a line without the split and what follows the mark on a tile's line are saved as they stood."""
    tiles = wheel.rows["own"]
    assert tiles.lines() == ["ALARM CLOCK", "THE MOON"]
    assert [t.under for t in tiles.tiles[:2]] == ["Thing", "Place"]
    assert [t.unfit for t in tiles.tiles[:2]] == [False, True] and tiles.bar_button.text() == "Paste Many"
    tiles.pick(0)
    tiles.edits[1].setText("ALARM CLOCKS")
    tiles.edits[1].textEdited.emit("ALARM CLOCKS")
    assert wheel.fields["own"].toPlainText() == (
        "# my puzzles\nThing | ALARM CLOCKS  # easy\nnot a puzzle\nPlace | THE MOON")
    tiles.add_one()
    tiles.edits[0].setText("Food")
    tiles.edits[0].textEdited.emit("Food")
    tiles.edits[1].setText("HOT SOUP")
    tiles.edits[1].textEdited.emit("HOT SOUP")
    tiles.pick(1)
    tiles.remove()
    assert wheel.fields["own"].toPlainText() == "# my puzzles\nThing | ALARM CLOCKS  # easy\nnot a puzzle\nFood | HOT SOUP"
    tiles.paste_many(text="Phrase | ONE MORE\n# kept")
    assert tiles.lines() == ["ONE MORE"] and wheel.fields["own"].toPlainText() == "Phrase | ONE MORE\n# kept"
