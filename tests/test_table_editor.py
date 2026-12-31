"""(Dew 2026-12-06) Streamer Punishments' lists as tables: the plugin's own "a | b | c" lines go in and come out."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")


TABLES = {
    "effects": (("Name", "text", "Blackout"),
                ("Effect", "choice", (("blackout", "Blackout"), ("pixelate", "Hide It"), ("roll", "Barrel Roll"),
                                      ("freeze", "Freeze Frame"), ("flip", "Hang"))),
                ("Leaf or Sprig", "leaf", "Game"), ("Seconds", "number", (1, 600, 10)),
                ("Leaves", "number", (1, 1_000_000, 500)), ("Reward", "reward", ("twitch", "none")),
                ("Extension", "choice", (("off", "Off"), ("points", "Points"), ("bits", "Bits"), ("both", "Points or Bits")))),
    "exercises": (("Name", "text", "Pushups"), ("Reps", "number", (1, 10_000, 10)),
                  ("Leaves", "number", (1, 1_000_000, 1000)), ("Reward", "reward", ("twitch", "none")),
                  ("Extension", "choice", (("off", "Off"), ("points", "Points"), ("bits", "Bits"), ("both", "Points or Bits")))),
}


@pytest.fixture
def app():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def test_the_lines_go_in_and_come_out_the_same(app):
    from sprigcast.app.table_editor import TableEditor

    effects = "Blackout | blackout | Game | 10 | 500\nSpin | roll | Camera | 5 | 300"
    editor = TableEditor(effects, TABLES["effects"])
    assert editor.stacked and len(editor.rows) == 2
    assert editor.text() == effects
    exercises = TableEditor("Pushups | 10 | 1000", TABLES["exercises"])
    assert exercises.stacked and exercises.text() == "Pushups | 10 | 1000"  # with its Reward column: 4 parts, stacked
    exercises._add_row(["Squats", "20", "800"])
    assert exercises.text() == "Pushups | 10 | 1000\nSquats | 20 | 800"
    exercises._remove(exercises.rows[0])
    assert exercises.text() == "Squats | 20 | 800"
    exercises._add_row([])  # a row with no name isn't kept
    assert exercises.text() == "Squats | 20 | 800"


def test_the_form_saves_the_table_as_the_plugins_text(app):
    from sprigcast.app.settings_dialog import SettingsDialog
    from sprigcast.store.punishments import PunishmentsSource as cls

    dialog = SettingsDialog("Streamer Punishments", dict(cls.defaults), dict(cls.defaults), None, cls=cls)
    values = dialog.values()
    assert values["effects"] == cls.defaults["effects"] and values["exercises"] == cls.defaults["exercises"]
    dialog.close()


def test_rows_added_while_open_keep_their_height(app):
    """(user 2026-12-12) Screen Effects squeezed with each row added: the names ran over the boxes and the Add tile
    shrank to a sliver. Every row keeps its own height; past what fits, the rows scroll inside the table."""
    from PySide6.QtWidgets import QVBoxLayout, QWidget

    from sprigcast.app.table_editor import SHOW_ROWS, TableEditor

    holder = QWidget()
    editor = TableEditor("Blackout | blackout | Game | 10 | 500", TABLES["effects"])
    QVBoxLayout(holder).addWidget(editor)
    holder.resize(520, 360)  # room for about two rows
    holder.show()
    for _ in range(4):
        editor.add.click()
        app.processEvents()
    for _ in range(5):
        app.processEvents()
    tall = editor.rows[0].sizeHint().height()
    assert len(editor.rows) == 5
    assert all(row.height() == tall for row in editor.rows)
    assert editor.add.height() == editor.add.sizeHint().height()
    assert editor.rows_scroll.verticalScrollBar().maximum() > 0  # the rest scroll
    assert editor.rows_scroll.sizeHint().height() < tall * (SHOW_ROWS + 1)  # asks for SHOW_ROWS rows, not all five
    editor.setText("")  # a fresh list: the scroll counts the new rows, not the old ones
    assert len(editor.rows) == 1 and editor.rows_scroll.minimumSizeHint().height() == tall


def test_punishments_looks_and_wording(app):
    """(user 2026-12-12 "make sure the entire plugin is up to standard") Looks grouped without Just Numbers, the
    month's reset names the totals, and the empty bloom box says what empty does."""
    from sprigcast.app.settings_dialog import SettingsDialog
    from sprigcast.store.punishments import PunishmentsSource as cls

    dialog = SettingsDialog("Streamer Punishments", dict(cls.defaults), dict(cls.defaults), None, cls=cls)
    picker = dialog.extras.picker
    names = [picker.itemText(i) for i in range(picker.count())]
    assert "Just Numbers" not in names and "BASIC" in names and "Glass" in names
    assert dialog.fields["exercise_bloom"].lineEdit().placeholderText() == "Stay on This Bloom"
    from sprigcast.app import theme

    assert f"placeholder-text-color: {theme.TEXT_BRIGHT}" in dialog.fields["exercise_bloom"].lineEdit().styleSheet()  # a real pick, not a hint
    dialog.close()


def test_a_long_list_makes_the_rows_that_show_first(app):
    """(Dew, build 20: Punishments' settings held 557 ms opening) the rows past what shows are made just after,
    a couple at a time; the list's text has every row all along, and Add goes after all of them."""
    from sprigcast.app.table_editor import FIRST_ROWS, TableEditor

    effects = "\n".join(f"Effect {n} | blackout | Game | 10 | 500" for n in range(8))
    editor = TableEditor(effects, TABLES["effects"])
    assert len(editor.rows) == FIRST_ROWS and editor.text() == effects
    for _ in range(8):
        app.processEvents()
    assert len(editor.rows) == 8 and editor.text() == effects
    editor.setText(effects)
    editor.add.click()  # before the rest are made: they're made first, the new row goes last
    assert len(editor.rows) == 9 and editor.text() == effects
    editor.rows[-1].boxes[0].setText("Last")
    assert editor.text().endswith("\nLast | blackout |  | 10 | 500") or editor.text().splitlines()[-1].startswith("Last")
    for _ in range(4):
        app.processEvents()
    assert len(editor.rows) == 9


def test_a_line_from_before_the_extension_column_stays_as_it_was_until_its_picked(app):
    from sprigcast.app.table_editor import TableEditor
    from sprigcast.store.punishments import parse_exercises

    editor = TableEditor("Pushups | 10 | 1000\nSquats | 20 | 800 | none | bits", TABLES["exercises"])
    assert editor.text() == "Pushups | 10 | 1000\nSquats | 20 | 800 | none | bits"
    box = editor.rows[0].boxes[-1]
    box.setCurrentIndex(box.findData("points"))
    assert [x.ext for x in parse_exercises(editor.text())] == ["points", "bits"]
