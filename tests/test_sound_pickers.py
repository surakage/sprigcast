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
    assert d.picked() == 1 and d.heading.text() == "Microphone"  # (Petal B5 19) as + Add says it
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
    assert not hasattr(d, "usual")  # channels start empty since App Split: no "Usual apps" switch
    d.apps.pills[0].click()
    d.apps.pills[1].click()
    assert d.changes() == {"apps": []}  # none picked is none
    d.game.setChecked(True)
    assert d.changes()["auto_game"] is True
    d.outputs_tab.click()
    d.outputs.pills[0].click()
    assert d.changes() == {"device": "Speakers"}


