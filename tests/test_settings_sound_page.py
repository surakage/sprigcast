"""Settings › Sound (12-29): the Sound window's everyday settings as one page of cards. It writes only what was changed
on it, so the Sound window opened over Settings never has its changes undone."""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")
from PySide6.QtCore import QCoreApplication, QEvent, QSettings  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from sprigcast.core.scene import Canvas, SceneCollection, SourceConfig  # noqa: E402


@pytest.fixture
def app():
    app = QApplication.instance() or QApplication([])
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName("SettingsSoundPage")
    QSettings().clear()
    before = set(QApplication.topLevelWidgets())
    yield app
    QSettings().clear()
    for widget in set(QApplication.topLevelWidgets()) - before:
        widget.close()
        widget.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def _collection():
    return SceneCollection(
        canvases=[Canvas(id="horizontal", width=1920, height=1080)],
        sources=[SourceConfig(id="mic", kind="audio_input", name="Mic", settings={"device": "default"})])


def test_a_pick_keeps_a_change_made_here_and_shows_one_made_elsewhere():
    from sprigcast.app.sound_cards import Pick

    kept, box = {"value": 1}, {"value": 0}
    pick = Pick(lambda: kept["value"], lambda: box["value"], lambda v: box.update(value=v), lambda v: kept.update(value=v))
    pick.load()
    assert box["value"] == 1 and not pick.keep()  # nothing changed: nothing written
    kept["value"] = 2  # changed in the Sound window
    pick.load()
    assert box["value"] == 2
    box["value"] = 5  # changed here, not saved yet
    kept["value"] = 3
    pick.load()
    assert box["value"] == 5 and pick.keep() and kept["value"] == 5


def test_only_what_changed_on_the_page_is_written(app):
    from sprigcast.app.sound_cards import SoundPage

    col = _collection()
    page = SoundPage(col)
    page.load()
    page.duck_on.setChecked(not page.duck_on.isChecked())
    before = col.audio.model_dump()
    rec = list(col.recording.audio_tracks)
    page.apply()
    after = col.audio.model_dump()
    assert len([k for k in after if after[k] != before[k]]) == 1  # ducking on, and nothing else
    assert col.recording.audio_tracks == rec
    page.deleteLater()


def test_the_tracks_are_the_same_as_recording_s(app):
    from sprigcast.app.settings_window import SettingsWindow

    col = _collection()
    w = SettingsWindow(col, default_recordings_folder="C:/Videos", encoder="NVENC", tab="Sound")
    page = w.sound_page
    assert page.tracks_kept() == [1, 3] == w.recording_cards.record_tracks.value()
    w.recording_cards.record_tracks.buttons[2].click()
    assert page.tracks_kept() == [1, 2, 3]
    page.show_tracks([1, 4])
    page.tracks_changed.emit(page.tracks_kept())
    assert w.recording_cards.record_tracks.value() == [1, 4]
    assert w.apply() and col.recording.audio_tracks == [1, 4]


def test_the_sound_window_s_changes_show_when_it_closes(app):
    from sprigcast.app.settings_window import SettingsWindow

    col = _collection()
    w = SettingsWindow(col, default_recordings_folder="C:/Videos", encoder="NVENC", tab="Sound")
    before = w.sound_page.duck_on.isChecked()
    pick = next(p for p in w.sound_page.picks.values() if p.shown == w.sound_page.duck_on.isChecked)
    w.on_sound = lambda _settings, _page: pick.save(not before)  # what the Sound window would do
    w.sound_page.wanted.emit("ducking")
    assert w.sound_page.duck_on.isChecked() is not before
    assert w.apply() and pick.saved() is not before
