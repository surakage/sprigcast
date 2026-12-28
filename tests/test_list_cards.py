"""Lists as cards (app/list_cards.py): user 2026-12-27 on Tier Vote's settings, "does not look clunky and a long
list... maybe something similar like punishment"; the designer's TIER-VOTE-SPEC."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6.QtWidgets")

from PySide6.QtGui import QColor, QImage  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

TEXT = "Snacks | chips, popcorn,  cookies\nPets: dog, cat\nnot a list\nFruit | apple, pear"


@pytest.fixture()
def app():
    return QApplication.instance() or QApplication([])


def _editor(text=TEXT, **spec):
    from sprigcast.app.list_cards import ListCards

    return ListCards(text, {"title": "Lists", "most": 4, **spec})


def test_an_untouched_line_is_saved_as_it_was_typed(app):
    editor = _editor()
    assert editor.text() == TEXT  # every line, its spaces and its ":" too, and the line that isn't a list
    assert [e.name for e in editor.lists()] == ["Snacks", "Pets", "Fruit"]
    assert len(editor.cards) == 4 and editor.cards[0].accessibleName() == "Snacks, 3 items"
    heard = []
    editor.textChanged.connect(heard.append)
    editor.open(editor.lists()[1])
    editor.pick(0)
    editor._item_renamed("puppy, the | dog")  # the line's own marks never get into a name
    editor.back()
    assert editor.text().splitlines() == ["Snacks | chips, popcorn,  cookies", "Pets | puppy the dog, cat",
                                          "not a list", "Fruit | apple, pear"]
    assert heard and heard[-1] == editor.text()


def test_lists_are_added_opened_renamed_copied_moved_and_deleted(app):
    editor = _editor()
    editor.add()
    assert editor.opened.name == "New List" and not editor.cards_page.isVisibleTo(editor)
    editor.add_item()
    editor._item_renamed("pizza")
    editor.add_item()
    editor._item_renamed("Pizza")  # the same name twice is not taken
    assert editor.opened.items == ["pizza", "New Item"]
    for _ in range(5):
        editor.add_item()
    assert len(editor.opened.items) == 4 and not editor.tiles[-1].add  # the most a list holds: no Add tile
    editor.pick(1)
    editor._remove_item()
    editor._renamed("Dinner")
    editor.back()
    assert editor.text().splitlines()[-1] == "Dinner | pizza, New Item 2, New Item 3"
    editor.add()
    editor.back()  # a new one nothing was put in leaves no line
    assert len(editor.lists()) == 4
    snacks = editor.lists()[0]
    editor.duplicate(snacks)
    assert [e.name for e in editor.lists()][:2] == ["Snacks", "Snacks 2"]
    editor.move(snacks, 1)
    assert [e.name for e in editor.lists()][:2] == ["Snacks 2", "Snacks"]
    editor.open(snacks)
    editor.delete()
    assert "Snacks |" not in editor.text() and editor.opened is None and editor.text().startswith("Snacks 2 | chips")
    assert "not a list" in editor.text()


def test_pictures_become_items_and_go_with_a_new_name(app, tmp_path):
    from sprigcast.app.list_cards import kept_picture

    kept: dict[tuple[str, str], str] = {}

    def keep(name, item, source):
        file = kept_picture(source, tmp_path / "kept" / name / f"{item}.png", most=64)
        kept[(name, item)] = file
        return file

    files = []
    for n, name in enumerate(("Ice_Cream", "popcorn", "nachos", "candy", "notes")):
        image = QImage(300, 120, QImage.Format.Format_RGB32)
        image.fill(QColor("#336699"))
        file = tmp_path / f"{name}.{'txt' if name == 'notes' else 'png'}"
        image.save(str(file), "PNG")
        files.append(str(file))
    editor = _editor(picture=lambda name, item: kept.get((name, item), ""), keep=keep)
    editor.open(editor.lists()[0])
    assert editor.take_pictures(files) == 2  # popcorn gets its picture; one new item fits; the rest are over the most
    assert editor.opened.items == ["chips", "popcorn", "cookies", "Ice Cream"]
    small = QImage(kept[("Snacks", "Ice Cream")])
    assert small.width() == 64 and small.height() in (25, 26)  # kept small, in its own shape
    assert editor.tiles[1].file and not editor.tiles[0].file
    editor.pick(3)
    editor._item_renamed("Gelato")
    assert kept[("Snacks", "Gelato")] and editor.tiles[3].file == kept[("Snacks", "Gelato")]
    editor._renamed("Treats")
    assert kept[("Treats", "Gelato")] and kept[("Treats", "popcorn")]
    editor.grab()  # every tile paints
