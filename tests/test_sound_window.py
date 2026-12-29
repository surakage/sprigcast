"""Tools → Sound (0.7): one window for devices, App Split, loudness, all sounds, ducking and tracks. Each change
saves by itself."""

from __future__ import annotations

import os
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from sprigcast.core.scene import Canvas, Scene, SceneCollection, SourceConfig  # noqa: E402


@pytest.fixture
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def _nothing_held(monkeypatch):
    """A double click made by another file's test leaves Qt's idea of the button down; a real one lets go."""
    monkeypatch.setattr(QApplication, "mouseButtons", staticmethod(lambda: Qt.MouseButton.NoButton))


def _garden() -> SceneCollection:
    col = SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080)],
                          scenes=[Scene(id="b", name="Main", canvas="horizontal")])
    col.sources += [SourceConfig(id="mic", kind="audio_input", name="Mic", settings={"device": "default"}),
                    SourceConfig(id="desktop", kind="audio_output", name="Desktop audio",
                                 settings={"device": "default"})]
    col.audio.global_sources = ["mic", "desktop"]
    return col


def _window(col, page="devices", **kw):
    from sprigcast.app.sound_window import SoundWindow

    saved = []
    kw.setdefault("devices", {"audio_input": ["USB Mic"], "audio_output": ["Speakers"]})
    return SoundWindow(col, page, changed=lambda: saved.append(True), **kw), saved


def _wait(app, done, for_s=3.0) -> bool:
    end = time.monotonic() + for_s
    while time.monotonic() < end and not done():
        app.processEvents()
        time.sleep(0.01)
    return done()


def test_only_the_page_it_opens_on_is_made(app):
    w, _saved = _window(_garden())
    assert w.keys == ["devices", "split", "loudness", "sounds", "ducking", "tracks"] and not w._built
    w.show()
    assert _wait(app, lambda: set(w._built) == {"devices"})
    w.open_page("loudness")
    assert set(w._built) == {"devices", "loudness"} and w.current_page() == "loudness"
    w.accept()


def test_the_names_from_settings_and_the_old_windows_open_their_page(app):
    for name, page in (("Sounds", "sounds"), ("Audio Split", "split"), ("Loudness Meter", "loudness"), ("Tracks", "tracks"),
                       ("nowhere", "devices")):
        w, _saved = _window(_garden(), name)
        assert w._first == page
        w.deleteLater()


def test_a_change_saves_by_itself(app):
    col = _garden()
    w, saved = _window(col)
    w.open_page("devices")
    app.processEvents()
    assert not saved, "opening it changes nothing"
    combo = w._parts["devices"].device_combos["mic"]
    combo.setCurrentIndex(combo.findData("USB Mic"))
    assert _wait(app, lambda: bool(saved))
    assert col.source("mic").settings["device"] == "USB Mic"
    w.accept()
    assert len(saved) == 1, "closing it saves nothing more"


def test_a_device_set_to_none_leaves_only_when_the_window_closes(app):
    from sprigcast.app.audio_page import NO_DEVICE

    col = _garden()
    w, saved = _window(col)
    w.open_page("devices")
    combo = w._parts["devices"].device_combos["mic"]
    combo.setCurrentIndex(combo.findData(NO_DEVICE))
    assert _wait(app, lambda: bool(saved))
    assert col.source("mic") is not None, "still there to be picked again"
    w.accept()
    assert "mic" not in [s.id for s in col.sources]


def test_a_change_just_before_closing_is_kept(app):
    col = _garden()
    w, saved = _window(col, "sounds")
    w.open_page("sounds")
    page = w._parts["sounds"]
    page.finish()
    page.sound_rows["mic"]["volume"].slider.setValue(-9)  # half dBs
    w.accept()
    assert saved and col.source("mic").settings["volume_db"] == -4.5


def test_a_page_shows_what_another_page_changed(app):
    col = _garden()
    w, _saved = _window(col, "tracks")
    w.open_page("tracks")
    w.open_page("sounds")
    tracks, sounds = w._parts["tracks"], w._parts["sounds"]
    sounds.finish()
    sounds.track_ticks["mic"][2].setChecked(not sounds.track_ticks["mic"][2].isChecked())
    w._keep()
    w.open_page("tracks")
    assert w._parts["tracks"] is not tracks and w._parts["sounds"] is sounds, "made again from the garden"
    w.accept()


def test_taking_a_sound_off_a_track_on_the_tracks_page_is_kept(app):
    from sprigcast.app.audio_page import on_track

    col = _garden()
    w, saved = _window(col, "tracks")
    w.open_page("tracks")
    page = w._parts["tracks"]
    assert on_track(col.source("mic"), 1)
    page.set_on_track("mic", 1, False)
    assert _wait(app, lambda: bool(saved)) and not on_track(col.source("mic"), 1)
    w.accept()


def test_keep_open_closes_it_and_opens_the_small_meter(app):
    opened = []
    w, _saved = _window(_garden(), "loudness", keep_open=lambda: opened.append(True))
    w.show()
    w.open_page("loudness")
    w._keep_meter_open()
    assert _wait(app, lambda: bool(opened)) and not w.isVisible()


def test_the_rail_folds_to_icons_on_a_narrow_window(app):
    w, _saved = _window(_garden())
    w.resize(1180, 700)
    w._set_compact(False)
    assert w.rail.item(0).text() == "Devices"
    w._set_compact(True)
    assert w.rail.item(0).text() == "" and w.rail.item(0).toolTip() == "Devices"
    w.deleteLater()


def test_ducking_lights_the_value_it_has(app):
    w, _saved = _window(_garden(), "ducking")
    w.open_page("ducking")
    pick = w._parts["ducking"].duck_picks["duck_amount_db"]
    assert pick.value() == -14.0  # a new garden's own, not one of the usual four
    w.accept()


def test_all_sounds_lists_a_plugins_own_sound(monkeypatch):
    """(Dew, build 11) All Sounds said 8 while Ducking offered 18: plugins with a sound of their own were left out."""
    from sprigcast.app import audio_page
    from sprigcast.audio import split
    from sprigcast.core.scene import SourceConfig

    monkeypatch.setattr(split, "plugin_sound", lambda kind: kind == "acorn_toss")
    assert audio_page.has_sound(SourceConfig(id="a", kind="acorn_toss", name="Acorn Toss"))
    assert not audio_page.has_sound(SourceConfig(id="t", kind="text", name="Title"))
