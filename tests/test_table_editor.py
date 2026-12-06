"""(Dew 2026-12-06) Streamer Punishments' lists as tables: the plugin's own "a | b | c" lines go in and come out."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")


@pytest.fixture
def app():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def test_the_lines_go_in_and_come_out_the_same(app):
    from sprigcast.app.table_editor import TableEditor
    from sprigcast.store.punishments import PunishmentsSource

    effects = "Blackout | blackout | Game | 10 | 500\nSpin | roll | Camera | 5 | 300"
    editor = TableEditor(effects, PunishmentsSource.tables["effects"])
    assert editor.stacked and len(editor.rows) == 2
    assert editor.text() == effects
    exercises = TableEditor("Pushups | 10 | 1000", PunishmentsSource.tables["exercises"])
    assert not exercises.stacked and exercises.text() == "Pushups | 10 | 1000"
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
