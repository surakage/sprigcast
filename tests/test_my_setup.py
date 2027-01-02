"""Settings › My Setup: six cards whose rows change the setting right there, saved by Apply (user 12-29)."""

from __future__ import annotations

import os
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QCoreApplication, QEvent, QSettings
from PySide6.QtWidgets import QApplication, QFrame

from sprigcast.app import settings_home as sh
from sprigcast.app import theme
from sprigcast.app.audio_page import NO_DEVICE
from sprigcast.app.settings_window import SettingsWindow, pending_video
from sprigcast.core.scene import Canvas, Output, SceneCollection, SourceConfig


@pytest.fixture
def app():
    app = QApplication.instance() or QApplication([])
    before = set(QApplication.topLevelWidgets())
    yield app
    for widget in set(QApplication.topLevelWidgets()) - before:
        widget.close()
        widget.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


@pytest.fixture(autouse=True)
def _own_settings(monkeypatch):
    import keyring

    monkeypatch.setattr(keyring, "get_password", lambda svc, ref: None)
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName("MySetupTest")
    from sprigcast.output import keys
    from sprigcast.sources import audio

    QSettings().clear()
    monkeypatch.setattr(keys, "probably_has_key", lambda ref: ref != "none")
    names = {False: ["Desk Mic", "Headset Mic"], True: ["Speakers", "Headphones"]}
    monkeypatch.setattr(audio, "list_audio_devices",
                        lambda loopback, rescan=True, max_age=None: [audio.AudioDevice(n, loopback) for n in names[loopback]])
    monkeypatch.setattr(audio, "list_playback_devices", lambda: ["Speakers", "Headphones"], raising=False)
    yield
    QSettings().clear()


def _col(*services: str) -> SceneCollection:
    col = SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080),
                                    Canvas(id="vertical", width=1080, height=1920)])
    col.outputs = [Output(id=f"o{i}", type="stream", service=s, canvas="horizontal", key_ref="k", enabled=True)
                   for i, s in enumerate(services)]
    col.sources = [SourceConfig(id="mic", kind="audio_input", name="Mic", settings={"device": "default"})]
    return col


def _open(app, col, tmp_path, **more) -> SettingsWindow:
    w = SettingsWindow(col, default_recordings_folder=str(tmp_path / "Rec"), encoder="NVENC", tab="My Setup", **more)
    w.show()
    end = time.monotonic() + 5
    while time.monotonic() < end and (w.setup_page._devices is None or w.setup_page._folder_word is None):
        app.processEvents()
        time.sleep(0.01)
    return w


def _pick(box, value) -> None:
    box.setCurrentIndex(box.findData(value))
    box.activated.emit(box.currentIndex())


def test_opening_my_setup_makes_no_other_page(app, tmp_path):
    w = _open(app, _col("twitch"), tmp_path)
    assert w._built == {"My Setup"}
    assert w.apply() and w._built == {"My Setup"}  # nothing changed: nothing made to save
    w.close()


def test_a_destination_switches_and_apply_keeps_it(app, tmp_path):
    col = _col("youtube", "kick")
    w = _open(app, col, tmp_path)
    page = w.setup_page
    page.places["o1"].control.click()
    assert col.outputs[1].enabled  # not before Apply
    assert not next(o for o in w.stream_page.outputs if o.id == "o1").enabled
    page.places["o0"].control.click()
    assert page.strip.count.text() == "1 Thing Left: Going Live" and page.cards["stream"].need
    page.places["o0"].control.click()
    assert page.strip.count.text() == "Ready to Stream"
    assert w.apply()
    assert [o.enabled for o in col.outputs] == [True, False]
    w.close()


def test_more_than_four_destinations_and_none(app, tmp_path):
    w = _open(app, _col("youtube", "kick", "twitch", "youtube", "kick", "twitch"), tmp_path)
    assert len(w.setup_page.places) == 4 and w.setup_page.cards["stream"].rows[-1].control.text() == "+2 More"
    w.setup_page.cards["stream"].rows[-1].control.click()
    assert w.current_tab() == "Going Live"
    w.close()
    w = _open(app, _col(), tmp_path)
    assert not w.setup_page.places and len(w.setup_page.cards["stream"].rows) == 1
    card = w.setup_page.cards["stream"]
    assert card.need and card.button.isHidden()  # the row's Add is the one way in
    card.resize(400, 400)
    card.show()
    app.processEvents()
    assert card.rows[0].y() < 10 and card.rows[0].height() < 100  # at the card's top, not in the middle
    w.close()


def test_a_destination_that_needs_its_key_says_so_and_opens_it(app, tmp_path, monkeypatch):
    col = _col("youtube")
    col.outputs[0].key_ref = "none"
    w = _open(app, col, tmp_path)
    button = w.setup_page.places["o0"].control
    assert button.text() == "Add Key"
    opened = []
    monkeypatch.setattr(w, "_place_pop", lambda place: opened.append(place))
    button.click()
    assert w.current_tab() == "Going Live" and opened == ["o0"]
    w.close()


def test_canvas_rows_wait_like_the_canvas_page(app, tmp_path):
    col = _col("youtube")
    w = _open(app, col, tmp_path)
    page = w.setup_page
    page.canvas_rows["vertical"].control.click()
    page.canvas_rows["horizontal"].control.click()  # the last one on stays on
    assert page.canvas_rows["horizontal"].control.isChecked()
    page.fps.buttons[30].click()
    assert w.apply()
    assert [c.enabled for c in col.canvases] == [True, False]
    assert {k: v["fps"] for k, v in pending_video().items()} == {"horizontal": 30, "vertical": 30}
    assert page.fps.value() == 30
    w.close()


def test_canvas_and_file_type_are_locked_while_recording(app, tmp_path):
    w = _open(app, _col("youtube"), tmp_path, recording=True)
    page = w.setup_page
    assert not page.fps.isEnabled() and not page.canvas_rows["vertical"].control.isEnabled()
    assert not page.file_type.isEnabled() and page.clip.isEnabled()
    w.close()


def test_file_type_and_clip_length(app, tmp_path):
    col = _col("youtube")
    w = _open(app, col, tmp_path)
    _pick(w.setup_page.file_type, "mp4")
    w.setup_page.clip.setValue(77)
    assert w.apply()
    assert (col.recording.container, col.recording.replay_seconds) == ("mp4", 77)
    w.setup_page.clip.lineEdit().setText("60")  # typed, its box never left
    assert w.apply() and col.recording.replay_seconds == 60
    w.close()


def test_sound_waits_for_apply(app, tmp_path):
    col = _col("youtube")
    w = _open(app, col, tmp_path)
    page = w.setup_page
    assert page.sounds["audio_output"].currentData() == NO_DEVICE
    _pick(page.sounds["audio_input"], "Headset Mic")
    _pick(page.sounds["audio_output"], "Speakers")
    _pick(page.sounds["listen"], "Headphones")
    assert col.sources[0].settings["device"] == "default" and len(col.sources) == 1
    assert w.apply()
    assert col.sources[0].id == "mic" and col.sources[0].settings["device"] == "Headset Mic"
    assert col.sources[0].name == "Mic (Headset Mic)" and col.audio.monitor_device == "Headphones"
    assert sh.shared_device(col, "audio_output") == "Speakers" and len(col.global_device_ids()) == 2
    _pick(page.sounds["audio_input"], NO_DEVICE)
    assert w.apply() and [s.kind for s in col.sources] == ["audio_output"]
    w.close()


def test_a_garden_with_no_sound_asks_for_it_until_one_is_picked(app, tmp_path):
    col = _col("youtube")
    col.sources = []
    w = _open(app, col, tmp_path)
    page = w.setup_page
    assert page.strip.count.text() == "1 Thing Left: Sound" and page.cards["sound"].need
    _pick(page.sounds["audio_input"], "Desk Mic")
    assert page.strip.count.text() == "Ready to Stream" and not page.cards["sound"].need
    w.close()
    assert not col.sources  # closed without Apply


def test_a_mic_picked_while_shared_sounds_are_off_brings_only_it_back(app):
    col = _col()
    col.sources.append(SourceConfig(id="desk", kind="audio_output", name="Desktop audio", settings={"device": "default"}))
    col.audio.global_devices = False
    assert sh.shared_device(col, "audio_input") == NO_DEVICE
    sh.set_shared_device(col, "audio_input", NO_DEVICE)
    assert len(col.sources) == 2  # already off: nothing is taken away
    sh.set_shared_device(col, "audio_input", "Desk Mic")
    assert col.audio.global_devices and col.global_device_ids() == ["mic"]


def test_sound_window_wins_over_a_pick_here(app, tmp_path):
    col = _col("youtube")
    w = _open(app, col, tmp_path)
    page = w.setup_page
    _pick(page.sounds["audio_input"], "Headset Mic")
    _pick(page.sounds["listen"], "Headphones")
    w.on_sound = lambda _settings, _page: sh.set_shared_device(col, "audio_input", "Desk Mic")
    page.cards["sound"].head.pressed.emit()
    assert page.sounds["audio_input"].currentData() == "Desk Mic"
    assert page.sounds["listen"].currentData() == "Headphones"  # still waiting for Apply
    w.close()


def test_look_picks_change_the_look_page(app, tmp_path):
    w = _open(app, _col("youtube"), tmp_path)
    page = w.setup_page
    light = next(k for k in theme.THEMES if theme.mode_of(k) == "light")
    _pick(page.looks["theme"], light)
    _pick(page.looks["text_size"], "large")
    assert w.theme.currentData() == light and w.theme_mode.value() == "light" and w.text_size.value() == "large"
    w.open_tab("Look")
    w.text_size.buttons["small"].click()
    w.open_tab("My Setup")
    app.processEvents()
    assert page.looks["text_size"].currentData() == "small"  # changed on its page, said here
    w.close()


def test_remote_control_switch(app, tmp_path):
    from sprigcast.app.control_server import ENABLED

    w = _open(app, _col("youtube"), tmp_path)
    assert w.setup_page.remote.isChecked()
    w.setup_page.remote.click()
    assert QSettings().value(ENABLED, True, type=bool)
    assert w.apply() and not QSettings().value(ENABLED, True, type=bool)
    w.close()


def test_cards_go_from_three_to_two_to_one_across(app):
    from sprigcast.app.settings_parts import CardGrid

    grid = CardGrid([QFrame() for _ in range(6)])
    grid.show()
    for width, across in ((1310, 3), (900, 2), (500, 1)):
        grid.resize(width, 700)
        app.processEvents()
        assert grid.columns == across


def test_the_last_check_says_its_day_in_words(app):
    import datetime

    when = datetime.datetime(2026, 12, 23, 12).timestamp()
    assert sh.checked_words({"when": when}) == "Checked Dec 23"
    assert sh.checked_words({"when": time.time()}) == "Checked today" and sh.checked_words(None) == "Not checked yet"


def test_the_picture_card_lights_one_look_for_every_destination(app, tmp_path):
    col = _col("youtube", "kick")
    w = SettingsWindow(col, default_recordings_folder=str(tmp_path), encoder="NVENC", tab="Going Live")
    quality = w.stream_quality
    quality.looks["balanced"].click()
    assert [key for key, ring in quality.looks.items() if ring.isChecked()] == ["balanced"]
    assert len({(o.fps, o.bitrate_kbps) for o in col.outputs}) == 1


def test_ready_waits_for_the_password_store(app, tmp_path, monkeypatch):
    """(Petal, build 18 B2) "Ready to Stream" came from a guess while Live said "Needs a Stream Key": it says
    Checking until the store answers, then what the store said."""
    import threading

    import keyring

    from sprigcast.output import keys

    monkeypatch.setattr(keys, "probably_has_key", lambda ref: bool(ref) and keys._present.get(ref, True))
    monkeypatch.setattr(keys, "_present", {})
    monkeypatch.setattr(keys, "known_missing", lambda ref: False)
    gate = threading.Event()

    def slow(_svc, _ref):
        gate.wait(5)
        return None

    monkeypatch.setattr(keyring, "get_password", slow)
    col = _col("twitch")
    col.outputs[0].key_ref = "k/new"
    w = _open(app, col, tmp_path)
    assert w.setup_page.strip.count.text() == "Checking…"
    gate.set()
    end = time.monotonic() + 5
    while time.monotonic() < end and w.setup_page.strip.count.text() == "Checking…":
        app.processEvents()
        time.sleep(0.01)
    assert w.setup_page.strip.count.text() != "Ready to Stream"
    assert not w.setup_page._part["stream"].ready
    w.close()
