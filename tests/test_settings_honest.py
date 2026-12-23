"""Dew's settings review, 2026-12-23 (the user: "make sure settings like this are in the right place and not
misleading")."""

import pytest

pytest.importorskip("PySide6.QtWidgets")


def _collection(ticked):
    from sprigcast.core.scene import Canvas, Scene, SceneCollection

    col = SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080)],
                          scenes=[Scene(id="b", name="Main", canvas="horizontal")], active_scenes={"horizontal": "b"})
    col.recording.canvases = ticked
    return col


def test_my_setup_ticks_recording_only_with_a_canvas_to_record():
    from sprigcast.app.settings_home import recording_state

    assert recording_state(_collection(["horizontal"]), (True, "Videos › SprigCast")) == (True, "Videos › SprigCast")
    assert recording_state(_collection([]), (True, "Videos › SprigCast")) == (False, "No Canvas Ticked")
    assert recording_state(_collection([]), (False, "Folder Not Found")) == (False, "Folder Not Found")


def test_search_finds_the_rows_it_missed():
    from sprigcast.app.settings_window import SEARCH

    names = {name for name, _where, _expert in SEARCH}
    for missed in ("Canvases to record", "Sound tracks (recording)", "Each mic as its own WAV", "Clip shapes",
                   "Video encoder (recording)", "Check automatically for updates", "Save settings to a file",
                   "Load settings from a file"):
        assert missed in names


def test_the_recording_page_names_its_path():
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from sprigcast.app.recording_dialog import RecordingPage
    from sprigcast.core.scene import Canvas, RecordingSettings

    page = RecordingPage(RecordingSettings(), "", "x264", canvases=[Canvas(id="horizontal", width=1920, height=1080)],
                         path="Main")
    assert page.path_note.text() == "Kept for each path. This is the Main path."
    assert page.picture_form.isRowVisible(page.path_note)
    page.deleteLater()


def test_no_warning_when_sound_only_records_without_a_canvas():
    """Dew: with Sound Only on, Record works with no canvas ticked, so the page mustn't say it won't."""
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from sprigcast.app.recording_dialog import RecordingPage
    from sprigcast.core.scene import Canvas, RecordingSettings

    settings = RecordingSettings()
    settings.canvases, settings.sound_only = [], "wav"
    page = RecordingPage(settings, "", "x264", canvases=[Canvas(id="horizontal", width=1920, height=1080)])
    assert not page.picture_form.isRowVisible(page.none_ticked)
    page.follow_sound_only("off")
    assert page.picture_form.isRowVisible(page.none_ticked)
    page.follow_sound_only("mp3")
    assert not page.picture_form.isRowVisible(page.none_ticked)
    page.deleteLater()
