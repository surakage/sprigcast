"""Version 1's sound pickers (mockup 44): they only pick; what a pick does is unchanged."""

from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")


@pytest.fixture
def app():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def test_the_device_picker_picks_one_and_finds_by_name(app):
    from sprigcast.app.sound_pickers import DevicePicker

    d = DevicePicker("audio_input", ["Default", "USB Mic", "Facecam MK.2"], 1)
    assert d.picked() == 1 and d.heading.text() == "Audio Input"
    d.list.pills[2].click()
    assert d.picked() == 2 and not d.list.pills[1].isChecked()
    d.search.setText("usb")
    assert d.list.pills[0].isHidden() and not d.list.pills[1].isHidden()


def test_the_app_picker_hands_back_apps_or_an_output(app):
    from sprigcast.app.sound_pickers import AppSoundPicker

    d = AppSoundPicker(False, [("Spotify.exe", "Spotify"), ("vlc.exe", "vlc")],
                       ["Spotify.exe"], [("Speakers", "Speakers")], "")
    assert d.apps_tab.isChecked() and d.changes() == {"apps": ["Spotify.exe"]}
    d.apps.pills[1].click()
    assert d.changes() == {"apps": ["Spotify.exe", "vlc.exe"]}
    assert not hasattr(d, "usual")  # channels start empty since Audio Split: no "Usual apps" switch
    d.apps.pills[0].click()
    d.apps.pills[1].click()
    assert d.changes() == {"apps": []}  # none picked is none
    d.game.setChecked(True)
    assert d.changes()["auto_game"] is True
    d.outputs_tab.click()
    d.outputs.pills[0].click()
    assert d.changes() == {"device": "Speakers"}


def test_ducking_chips_move_between_priority_and_background(app):
    from sprigcast.app.ducking_dialog import DuckingDialog
    from sprigcast.core.scene import Canvas, SceneCollection, SourceConfig

    col = SceneCollection(canvases=[Canvas(id="h", width=64, height=36)], sources=[
        SourceConfig(id="mic", kind="audio_input", name="Mic"),
        SourceConfig(id="desk", kind="audio_output", name="Desktop audio")])
    d = DuckingDialog(col)
    d.enabled.setChecked(True)
    assert d.voice_flow.grid.count() == 1 and d.rest_flow.grid.count() == 1
    d.voice_boxes["mic"].setChecked(False)  # its × does this
    app.processEvents()
    assert not d.add_rest.isEnabled() and d.add_voice.isEnabled()
    d.apply_to(col)
    assert col.sources[0].settings["duck_voice"] is False
