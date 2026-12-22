"""Sound tracks 1-5 (everything, VOD-safe, voice, 4, 5), what recordings keep, and global devices."""

import os
import threading
import time

import numpy as np
import pytest

from sprigcast.audio.mixer import Mixer, source_tracks
from sprigcast.core.scene import Canvas, RecordingSettings, SceneCollection, SourceConfig


class Fake:
    def __init__(self, sid, value, kind="audio_output", name="", **settings):
        self.id, self.value, self.kind, self.gain, self.name = sid, value, kind, 1.0, name
        self.settings = settings

    def read_block(self, n):
        return np.full((n, 2), self.value, dtype=np.float32)


def test_vod_safe_track_leaves_out_music_and_tracks_4_and_5_take_only_what_is_put_there():
    game = Fake("game", 0.25, name="Game")
    music = Fake("spotify", 0.5, name="Spotify")  # music by its name until put in a group
    alert = Fake("alert", 0.125, group="Music", track4=True)  # music by its group
    mic = Fake("mic", 0.0625, kind="audio_input", name="Music mic")  # a mic is never music
    assert "vod" not in source_tracks(music) and "vod" not in source_tracks(alert)
    assert "vod" in source_tracks(game) and "vod" in source_tracks(mic)
    assert "vod" in source_tracks(Fake("x", 0, name="Spotify", group="Game"))  # its group wins over the name
    assert "vod" not in source_tracks(Fake("g", 0, name="Game", vod=False))  # kept out by hand
    assert "vod" not in source_tracks(Fake("m", 0, kind="app_audio", name="Tunes", preset="music"))
    assert "vod" not in source_tracks(Fake("g", 0, tracks=["stream"]))  # not recorded: not in VOD-safe either
    mixer = Mixer(report=lambda levels: None)
    mixer.set_sources([game, music, alert, mic])
    got = []
    mixer.add_tap(got.append, ("recording", "vod", "voice", "track4", "track5"))
    mixer.tick()
    everything, vod, voice, four, five = got[0]
    assert everything[0, 0] == pytest.approx(0.9375)
    assert vod[0, 0] == pytest.approx(0.3125)  # game + mic
    assert voice[0, 0] == pytest.approx(0.0625)
    assert four[0, 0] == pytest.approx(0.125)
    assert five[0, 0] == 0.0


def test_without_music_the_vod_track_is_the_same_mix():
    mixer = Mixer(report=lambda levels: None)
    mixer.set_sources([Fake("game", 0.25, name="Game")])
    got = []
    mixer.add_tap(got.append, ("recording", "vod"))
    mixer.tick()
    assert got[0][0] is got[0][1]  # mixed once


def test_recording_tracks_follow_the_old_voice_setting_and_track_1_always_stays():
    assert RecordingSettings().audio_tracks == [1, 3]
    assert RecordingSettings.model_validate({"voice_track": False}).audio_tracks == [1]
    assert RecordingSettings.model_validate({"voice_track": True}).audio_tracks == [1, 3]
    picked = RecordingSettings(audio_tracks=[3, 2, 9, 2])
    assert picked.audio_tracks == [2, 3] and picked.track_ids() == ("vod", "voice")
    assert RecordingSettings(audio_tracks=[]).audio_tracks == [1]
    assert not RecordingSettings(audio_tracks=[1, 2]).voice_track


def _collection(**audio):
    return SceneCollection(
        canvases=[Canvas(id="horizontal", width=1920, height=1080)],
        sources=[
            SourceConfig(id="desktop", kind="audio_output", name="Desktop audio"),
            SourceConfig(id="mic", kind="audio_input", name="Mic"),
            SourceConfig(id="mic-2", kind="audio_input", name="Mic (Wave)"),
            SourceConfig(id="cam", kind="color", name="Colour"),
        ],
        audio=audio,
    )


def test_global_devices_switched_off_are_not_opened_and_your_own_stay():
    col = _collection()
    assert col.global_device_ids() == ["mic", "desktop"]  # older files: the first of each
    assert [s.id for s in col.sources_in_use()] == ["desktop", "mic", "mic-2", "cam"]
    col.audio.global_devices = False
    assert [s.id for s in col.sources_in_use()] == ["mic-2", "cam"]
    assert col.device_off(col.source("mic")) and not col.device_off(col.source("mic-2"))
    pinned = _collection(global_devices=False, global_sources=["mic-2", "gone"])
    assert pinned.global_device_ids() == ["mic-2"]
    assert [s.id for s in pinned.sources_in_use()] == ["desktop", "mic", "cam"]
    back = SceneCollection.model_validate_json(pinned.model_dump_json())
    assert back.audio.global_sources == ["mic-2", "gone"] and not back.audio.global_devices


def test_track_names_fill_in_blanks():
    col = _collection(track_names=["All", " "])
    assert [col.audio.track_name(n) for n in range(1, 6)] == ["All", "Track 2", "Track 3", "Track 4", "Track 5"]
    old = _collection(track_names=["Everything", "VOD-safe", "Voice", "Track 4", "Track 5"])  # never renamed
    assert [old.audio.track_name(n) for n in range(1, 6)] == [f"Track {n}" for n in range(1, 6)]


def test_recording_keeps_the_chosen_tracks_with_their_names(tmp_path):
    pytest.importorskip("av")
    from test_shared_encoder import CANVASES, TrackEngine, _audio_tracks, _feed

    from sprigcast.output.shared import EncoderPool, SharedRecording

    class Engine(TrackEngine):
        LEVEL = {**TrackEngine.LEVEL, "vod": 0.375 - 0.005}

    engine = Engine()
    pool = EncoderPool(engine)
    pool.recording_tracks = ("recording", "vod", "voice")
    pool.track_titles = {"recording": "All of it", "vod": "VOD-safe"}
    rec = SharedRecording.start(pool, CANVASES[:1], tmp_path, 800, codec="libx264")
    assert pool.encoders["horizontal"].tracks == ("recording", "vod", "voice", "clips")
    # Under a busy machine the encoder can take a while to open and the file starts at the next
    # keyframe, so wait for it, feed plenty, and keep feeding while the file closes (it ends at a keyframe).
    assert pool.encoders["horizontal"].wait_open(30)
    _feed(engine, time.perf_counter(), 40, pool=pool)
    feeder = threading.Thread(target=_feed, args=(engine, time.perf_counter(), 20, 40, pool))
    feeder.start()
    rec.stop()
    feeder.join()
    assert rec.errors == []
    tracks = _audio_tracks(rec.paths[0])
    assert [title for title, _ in tracks] == ["All of it", "VOD-safe", "Voice"]
    assert [level for _, level in tracks] == pytest.approx([0.5, 0.37, 0.25], abs=0.02)


def test_audio_page_sets_switch_tracks_and_which_sounds_go_where(monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6.QtWidgets")
    from PySide6.QtWidgets import QApplication

    from sprigcast.app.audio_page import AudioPage, on_track

    QApplication.instance() or QApplication([])
    col = _collection()
    col.sources.append(SourceConfig(id="song", kind="media", name="Song", settings={"group": "Music"}))
    page = AudioPage(col, {"audio_input": ["Wave"]})
    page.finish()  # (the rows past the first few come a tick apart)
    assert set(page.track_ticks) == {"desktop", "mic", "mic-2", "song"}
    assert not page.track_ticks["song"][1].isChecked()  # music starts off the VOD-safe track
    assert page.track_kept[0].isChecked() and page.track_kept[0].isEnabled()  # track 1 can be left out too
    page.global_on.setChecked(False)
    page.track_kept[1].setChecked(True)  # recordings keep VOD-safe
    page.track_kept[2].setChecked(False)  # ... but not voice
    page.track_names[3].setText("Game only")
    page.track_ticks["mic-2"][2].setChecked(False)  # Wave mic off the voice track
    page.track_ticks["desktop"][3].setChecked(True)  # desktop on track 4
    page.track_ticks["song"][1].setChecked(True)  # this song is fine for VODs
    page.apply_to(col)
    assert not col.audio.global_devices and col.audio.global_sources == ["mic", "desktop"]
    assert col.recording.audio_tracks == [1, 2] and not col.recording.voice_track
    assert col.audio.track_name(4) == "Game only"
    assert not on_track(col.source("mic-2"), 3) and on_track(col.source("mic-2"), 1)
    assert on_track(col.source("desktop"), 4) and on_track(col.source("song"), 2)
    assert on_track(col.source("mic"), 3)  # untouched
    again = AudioPage(col, {})
    again.finish()  # (its rows come a tick apart)
    assert set(again.track_ticks) == {"mic-2", "song"}  # switched-off global devices leave the list
    assert not again.global_rows[0].isEnabled()


def test_audio_page_has_tabs_and_bitrate_lives_with_each_encoder():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6.QtWidgets")
    from PySide6.QtWidgets import QApplication

    from sprigcast.app.audio_page import AudioPage
    from sprigcast.app.output_page import EncoderForm

    QApplication.instance() or QApplication([])
    col = _collection()
    page = AudioPage(col, {})
    assert [page.tabs.tabText(i) for i in range(page.tabs.count())] == ["Devices", "Sounds", "Tracks"]
    col.stream_encoder.audio_kbps = 128
    page.apply_to(col)
    assert col.stream_encoder.audio_kbps == 128  # the Audio page leaves the encoders alone
    form = EncoderForm("Encoder", col.recording.encoder)
    form.audio.setCurrentIndex(form.audio.findData(320))
    assert form.values().audio_kbps == 320


def test_sounds_tab_sets_volume_mono_balance_sync_and_who_hears_it():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6.QtWidgets")
    from PySide6.QtWidgets import QApplication

    from sprigcast.app.audio_page import AudioPage, on_track

    QApplication.instance() or QApplication([])
    col = _collection()
    page = AudioPage(col, {})
    page.finish()
    mic = page.sound_rows["mic"]
    mic["volume"].setValue(-4.5)
    mic["mono"].setChecked(True)
    mic["balance"].setValue(-25)
    mic["sync"].setValue(150)
    mic["hear"].setCurrentIndex(mic["hear"].findData(True))
    assert not page.sound_rows["desktop"]["hear"].isEnabled()  # desktop sound already plays on your speakers
    wave = page.sound_rows["mic-2"]["hear"]
    wave.setCurrentIndex(wave.findData("only"))
    assert not any(t.isEnabled() for t in page.track_ticks["mic-2"])  # just me: on no track
    page.apply_to(col)
    st = col.source("mic").settings
    assert (st["volume_db"], st["mono"], st["balance"], st["delay_ms"], st["monitor"]) == (-4.5, True, -0.25, 150, True)
    assert col.source("mic-2").settings["monitor"] == "only" and not on_track(col.source("mic-2"), 1)
    assert "volume_db" not in col.source("desktop").settings  # untouched rows stay as they were


def test_settings_opens_on_audio_sounds_and_the_sound_card_has_a_way_there(monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6.QtWidgets")
    import keyring
    from PySide6.QtWidgets import QApplication

    monkeypatch.setattr(keyring, "get_password", lambda svc, ref: None)
    QApplication.instance() or QApplication([])
    from sprigcast.app.settings_window import SettingsWindow
    from sprigcast.app.sound_card import SoundCard

    w = SettingsWindow(_collection(), default_recordings_folder="x", encoder="NVENC", audio_devices={},
                       tab="Audio/Sounds")
    assert w.current_tab() == "Sound" and w.audio_page.tabs.tabText(w.audio_page.tabs.currentIndex()) == "Sounds"
    card = SoundCard(lambda *_: None, lambda _id: None)
    opened = []
    card.on_settings = lambda: opened.append(True)
    card.settings.click()
    assert opened == [True]


def test_many_sound_rows_are_made_a_few_per_tick_and_saving_makes_the_rest():
    """All rows at once held the window 263 ms on the PC while live."""
    import time

    from PySide6.QtWidgets import QApplication

    from sprigcast.app.audio_page import AudioPage

    app = QApplication.instance() or QApplication([])
    col = _collection()
    col.sources += [SourceConfig(id=f"m{i}", kind="audio_input", name=f"Mic {i}") for i in range(8)]
    sounds = [s.id for s in col.sources if s.kind in ("audio_input", "audio_output")]
    page = AudioPage(col, {}, first="Sounds")
    assert len(page.sound_rows) == AudioPage.ROWS_NOW < len(sounds)
    end = time.monotonic() + 5
    while len(page.sound_rows) < len(sounds) and time.monotonic() < end:
        app.processEvents()
    assert set(page.sound_rows) == set(sounds)

    again = AudioPage(col, {}, first="Sounds")
    again.apply_to(col)  # before the rest are made: they're made then
    assert set(again.sound_rows) == set(sounds)


def test_devices_show_a_level_beside_each_device_only_while_that_tab_is_on_screen():
    """Settings redesign (2026-11-19): a meter next to Mic and Desktop sound. Nothing ticks when it isn't seen."""
    import time

    from PySide6.QtWidgets import QApplication

    from sprigcast.app.audio_page import AudioPage, LevelDots

    app = QApplication.instance() or QApplication([])
    col = _collection()
    heard = {"at": time.monotonic(), "levels": {"mic": (-3.0, -12.0), "gone": (0.0, 0.0)}}
    page = AudioPage(col, {}, levels=lambda: (heard["at"], heard["levels"]))
    assert set(page.meters) == {"mic", "desktop", "mic-2"} and not page._meter_timer.isActive()  # not shown yet
    page.show()
    app.processEvents()
    assert page._meter_timer.isActive()
    page._move_meters()
    assert page.meters["mic"].lit() == round(48 / 60 * LevelDots.DOTS) and page.meters["desktop"].lit() == 0
    page.show_tab("Sounds")
    assert not page._meter_timer.isActive()
    page.show_tab("Devices")
    assert page._meter_timer.isActive()
    heard["at"] -= 5  # the mixer stopped: an old level isn't shown as sound
    for _ in range(40):
        page._move_meters()
    assert page.meters["mic"].lit() == 0
    page.hide()
    assert not page._meter_timer.isActive()
    page.close()
    assert not AudioPage(col, {}).meters  # no levels given (tests, the off-screen warm-up): just the lists


def test_volume_keeps_a_tenth_of_a_db_set_elsewhere_and_slides_in_halves():
    from PySide6.QtWidgets import QApplication

    from sprigcast.app.audio_page import DbSlider

    QApplication.instance() or QApplication([])
    volume = DbSlider(-7.3)
    assert volume.value() == -7.3 and volume.text.text() == "-7.3 dB"  # untouched: saved as it was
    volume.slider.setValue(-9)
    assert volume.value() == -4.5 and volume.text.text() == "-4.5 dB"
    volume.setValue(40)
    assert volume.value() == 12.0 and volume.text.text() == "+12.0 dB"


def test_ducking_picks_under_the_sounds_change_only_what_was_picked():
    from PySide6.QtWidgets import QApplication

    from sprigcast.app.audio_page import AudioPage

    QApplication.instance() or QApplication([])
    col = _collection()
    page = AudioPage(col, {})
    assert not page.duck_on.isChecked() and not page.duck_by.isEnabled()
    assert page.duck_by.value() is None  # -14 dB (set under More…) is none of the three
    page.apply_to(col)
    assert not col.audio.ducking and col.audio.duck_amount_db == -14.0  # nothing picked: nothing changed
    page.duck_on.setChecked(True)
    assert page.duck_by.isEnabled()
    page.duck_by.buttons[-18.0].click()
    page.duck_picks["duck_hold_ms"].buttons[800.0].click()  # the fine tuning on the card (user 2026-12-02)
    page.apply_to(col)
    assert col.audio.ducking and col.audio.duck_amount_db == -18.0 and col.audio.duck_hold_ms == 800.0
    assert col.audio.duck_release_ms == 900.0  # untouched: left as it was

    def more(_page):  # the Ducking window saves its own changes straight away
        col.audio.ducking, col.audio.duck_amount_db = False, -9.0

    page.on_ducking = more
    page._more_ducking()
    assert not page.duck_on.isChecked() and page.duck_by.value() is None  # shown as it now is
    page.apply_to(col)
    assert not col.audio.ducking and col.audio.duck_amount_db == -9.0  # and not put back


def test_tracks_name_the_sounds_on_each_as_ticked_in_sounds():
    from PySide6.QtWidgets import QApplication, QLabel

    from sprigcast.app.audio_page import AudioPage

    QApplication.instance() or QApplication([])
    col = _collection()
    col.sources.append(SourceConfig(id="song", kind="media", name="Song", settings={"group": "Music"}))
    page = AudioPage(col, {})
    page.finish()

    def chips(n):
        row = page.track_chips[n - 1]
        labels = [row.itemAt(i).widget() for i in range(row.count()) if isinstance(row.itemAt(i).widget(), QLabel)]
        names = [w.accessibleName() or w.text() for w in labels if not w.text().endswith(" more")]
        more = [w.toolTip() for w in labels if w.text().endswith(" more")]  # the rest are in "+2 more"'s tip
        return names + [n for tip in more for n in tip.split(", ")]

    assert "Song" in chips(1) and "Song" not in chips(2)  # music stays off VOD-safe
    assert chips(4) == ["Nothing yet"]
    page.track_ticks["song"][3].setChecked(True)
    page.track_ticks["song"][0].setChecked(False)
    hear = page.sound_rows["mic-2"]["hear"]
    hear.setCurrentIndex(hear.findData("only"))  # just me: on no track
    page.show_tab("Tracks")
    assert chips(4) == ["Song"] and "Song" not in chips(1)
    assert not any(col.source("mic-2").name in chips(n) for n in range(1, 6))
    col.sources += [SourceConfig(id=f"m{i}", kind="audio_input", name=f"Mic {i}") for i in range(6)]
    many = AudioPage(col, {})
    row = many.track_chips[0]
    from sprigcast.app.audio_page import CHIPS_SHOWN

    assert row.itemAt(CHIPS_SHOWN).widget().text().endswith("more")  # the first few named, the rest counted


def test_devices_set_listen_through_windows_ducking_and_push_to_talk():
    """Settings → Audio → Devices: Hearing it yourself and Push to talk (engine side: #660)."""
    from PySide6.QtGui import QKeySequence
    from PySide6.QtWidgets import QApplication

    from sprigcast.app.audio_page import AudioPage

    QApplication.instance() or QApplication([])
    col = _collection()
    col.audio.monitor_device = "Old Headset"  # unplugged since: still listed, never dropped by a save
    page = AudioPage(col, {"audio_output": ["Speakers", "Headphones"]})
    assert page.listen_through.currentData() == "Old Headset" and "not connected" in page.listen_through.currentText()
    assert page.windows_ducking_off.isChecked() and page.push_mode.value() == "off"
    assert not page.push_key.isEnabled() and not page.push_release.isEnabled() and page.push_note.text() == ""
    page.apply_to(col)
    assert col.audio.monitor_device == "Old Headset" and col.audio.push_mode == "off"
    assert col.audio.push_release_ms == 250

    page.listen_through.setCurrentIndex(page.listen_through.findData("Headphones"))
    page.windows_ducking_off.setChecked(False)
    page.push_mode.buttons["talk"].click()
    assert page.push_key.isEnabled() and page.push_note.text() == "Pick a key"
    page.push_key.setKeySequence(QKeySequence("F13"))
    assert page.push_note.text() == ""
    page.push_release.buttons[500].click()
    page.apply_to(col)
    audio = col.audio
    assert (audio.monitor_device, audio.windows_ducking_off) == ("Headphones", False)
    assert (audio.push_mode, audio.push_key, audio.push_release_ms) == ("talk", "F13", 500)

    col.hotkeys = {"toggle_record": "F9"}
    col.audio.push_release_ms = 180  # set by hand in the file: none of the picks, and a save leaves it
    again = AudioPage(col, {})
    assert again.listen_through.currentData() == "Headphones" and again.push_release.value() is None
    again.push_key.setKeySequence(QKeySequence("F9"))
    assert again.push_note.text() == "A hotkey uses this key too"
    again.push_mode.buttons["mute"].click()
    again.apply_to(col)
    assert (col.audio.push_mode, col.audio.push_key, col.audio.push_release_ms) == ("mute", "F9", 180)

    col.sources = [s for s in col.sources if s.kind != "audio_input"]
    assert not AudioPage(col, {}).push_mode.isEnabled()  # no mic to hold


def test_a_tabs_further_cards_can_be_made_a_tick_apart_in_their_places():
    from sprigcast.app.audio_page import AudioPage

    col = _collection()
    page = AudioPage(col, {"audio_input": ["Wave"], "audio_output": ["Speakers"]}, first="Sounds")
    waiting = []
    page.build_tab("Devices", later=waiting.append)
    assert len(waiting) == 2 and len(page._parts_waiting) == 2
    assert not hasattr(page, "listen_through")  # Hearing it yourself: not made yet
    waiting[1]()  # the last card first
    waiting[0]()
    titles = [card.title() for card in page.device_cards.cards]  # two columns: Devices | Monitoring, ...
    assert titles[0] == "Devices" and titles[1] == "Monitoring" and titles[-1] == "Hotkey"
    assert hasattr(page, "listen_through") and not page._parts_waiting
    waiting[0]()  # once only
    assert len(page.device_cards.cards) == len(titles)
    again = AudioPage(col, {}, first="Sounds")
    again.build_tab("Devices", later=lambda call: None)
    again.finish()  # makes what was still waiting
    assert not again._parts_waiting and hasattr(again, "listen_through")


def test_audio_page_none_removes_desktop_sound():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6.QtWidgets")
    from PySide6.QtWidgets import QApplication

    from sprigcast.app.audio_page import NO_DEVICE, AudioPage

    QApplication.instance() or QApplication([])
    col = _collection()
    page = AudioPage(col, {"audio_output": ["UG-08S"]})
    combo = page.device_combos["desktop"]
    assert combo.itemText(0) == "None" and combo.currentData() == "default"
    combo.setCurrentIndex(combo.findData(NO_DEVICE))
    page.apply_to(col)
    assert "desktop" not in {s.id for s in col.sources} and "desktop" not in col.global_device_ids()
    assert "mic" in col.global_device_ids()


def test_sounds_table_stream_clips_and_mute():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6.QtWidgets")
    from PySide6.QtWidgets import QApplication

    from sprigcast.app.audio_page import AudioPage

    QApplication.instance() or QApplication([])
    col = _collection()
    page = AudioPage(col, {})
    page.finish()
    while page._rows_waiting:
        page._more_rows()
    row, ticks = page.sound_rows["desktop"], page.track_ticks["desktop"]
    assert row["stream"].isChecked() and row["clips"].isChecked() and ticks[1].isChecked()
    ticks[0].setChecked(False)
    assert not ticks[1].isChecked() and not ticks[1].isEnabled()  # VOD-safe never shows on without track 1
    row["stream"].setChecked(False)
    row["clips"].setChecked(False)
    row["mute"].setChecked(True)
    page.apply_to(col)
    desk = col.source("desktop")
    assert source_tracks(desk) == () and desk.settings["muted"] is True
    assert desk.settings.get("vod", True) is True  # kept for when track 1 is back


def test_sounds_row_name_follows_a_device_change():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6.QtWidgets")
    from PySide6.QtWidgets import QApplication

    from sprigcast.app.audio_page import AudioPage

    QApplication.instance() or QApplication([])
    col = _collection()
    col.source("desktop").settings["device"] = "Realtek Digital Output"
    page = AudioPage(col, {"audio_output": ["Realtek Digital Output"]})
    page.finish()
    while page._rows_waiting:
        page._more_rows()
    combo = page.device_combos["desktop"]
    combo.setCurrentIndex(combo.findData("default"))
    page.apply_to(col)
    assert page.name_labels["desktop"].text() == col.source("desktop").name
    assert "Realtek" not in col.source("desktop").name


def test_a_sound_name_you_chose_stays_when_its_device_changes():
    """StreamBridge 2026-11-20: "[AIC] Microphone" (Streamer.bot steps use it) became "Mic (Microphone (Voicemod))"
    when Settings → Audio switched its device."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6.QtWidgets")
    from PySide6.QtWidgets import QApplication

    from sprigcast.app.audio_page import AudioPage
    from sprigcast.core.scene import SceneCollection

    QApplication.instance() or QApplication([])
    col = _collection()
    mic = col.source("mic")
    mic.name, mic.settings["device"] = "[AIC] Microphone", "UG-08S"
    page = AudioPage(col, {"audio_input": ["UG-08S", "Microphone (Voicemod)"]})
    page.finish()
    while page._rows_waiting:
        page._more_rows()
    combo = page.device_combos["mic"]
    combo.setCurrentIndex(combo.findData("Microphone (Voicemod)"))
    page.apply_to(col)
    assert col.source("mic").settings["device"] == "Microphone (Voicemod)"
    assert col.source("mic").name == "[AIC] Microphone"
    again = SceneCollection.from_json(col.to_text())  # and after a restart
    assert again.source("mic").name == "[AIC] Microphone"


def test_just_me_and_back_keeps_where_a_sound_goes():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6.QtWidgets")
    from PySide6.QtWidgets import QApplication

    from sprigcast.app.audio_page import AudioPage
    from sprigcast.audio.mixer import planned_tracks

    QApplication.instance() or QApplication([])
    col = _collection()
    col.sources.append(SourceConfig(id="bgm", kind="media", name="Starting Soon BG Music", settings={}))
    before = source_tracks(col.source("bgm"))
    col.source("bgm").settings["monitor"] = "only"  # saved as Just me
    assert source_tracks(col.source("bgm")) == () and planned_tracks(col.source("bgm")) == before

    def page():
        p = AudioPage(col, {})
        p.finish()
        while p._rows_waiting:
            p._more_rows()
        return p

    p = page()
    row = p.sound_rows["bgm"]
    assert row["stream"].isChecked() and row["clips"].isChecked() and not row["stream"].isEnabled()
    assert [row["hear"].itemText(i) for i in range(3)] == ["Off", "On", "Only"]
    row["hear"].setCurrentIndex(0)  # back to Stream
    p.apply_to(col)
    assert source_tracks(col.source("bgm")) == before and col.source("bgm").settings["monitor"] is False


def test_sounds_tab_finds_by_name_and_type_and_shows_one_set_of_columns_at_a_time(monkeypatch):
    """57 sounds were a long list that also ran off the side (user 2026-11-20): Find, Type and two views."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6.QtWidgets")
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication

    from sprigcast.app.audio_page import AudioPage

    QApplication.instance() or QApplication([])
    monkeypatch.setattr(QSettings, "value", lambda self, key, default=None, *a, **k: default)
    monkeypatch.setattr(QSettings, "setValue", lambda self, key, value: None)
    col = _collection()
    col.source("desktop").settings["group"] = "Game"
    page = AudioPage(col, {})
    page.finish()
    assert page.sound_count.text() == "3 sounds"
    page.sound_find.setText("wave")
    assert [s for s in ("desktop", "mic", "mic-2") if page.sound_shown(s)] == ["mic-2"]
    assert page.sound_count.text() == "1 of 3"
    assert page.sound_rows["mic"]["volume"].isHidden() and not page.sound_rows["mic-2"]["volume"].isHidden()
    page.sound_find.clear()
    page.sound_type_actions["Game"].trigger()
    assert [s for s in ("desktop", "mic", "mic-2") if page.sound_shown(s)] == ["desktop"]
    assert "Game" in page.sound_type.text()
    page.sound_type_actions[""].trigger()
    assert page.sound_count.text() == "3 sounds"
    # Volume and sync first; Where it goes swaps the columns, so the table never runs off the side.
    mic = page.sound_rows["mic"]
    assert not mic["volume"].isHidden() and mic["hear"].isHidden()
    page.sound_view.buttons["routing"].click()
    assert mic["volume"].isHidden() and not mic["hear"].isHidden()
    assert not any(t.isHidden() for t in page.track_ticks["mic"])
    page.apply_to(col)  # hidden rows and columns still save
    assert col.source("desktop").settings["group"] == "Game"


def test_sounds_list_shows_all_at_once_and_fits_beside_settings_menu():
    """The list filled in row by row, and Tracks' width cut Sounds off at the right (PC 2026-11-20)."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6.QtWidgets")
    from PySide6.QtWidgets import QApplication

    from sprigcast.app.audio_page import AudioPage

    app = QApplication.instance() or QApplication([])
    col = _collection()
    col.sources += [SourceConfig(id=f"m{i}", kind="audio_input", name=f"Mic {i}") for i in range(20)]
    page = AudioPage(col, {}, first="Sounds")
    assert page._sound_table.isHidden()  # nothing shows until a screenful is made
    while page._sound_table.isHidden():
        app.processEvents()
    assert len(page.sound_rows) >= AudioPage.SCREEN_ROWS
    page.finish()
    sounds = page.minimumSizeHint().width()
    page.show_tab("Tracks")
    page.show_tab("Sounds")
    assert page.minimumSizeHint().width() == sounds  # the wider Tracks tab doesn't widen Sounds


def test_sound_rows_leave_the_window_a_tick_between_parts(monkeypatch):
    """Never a 0 ms chain: on Windows each 0 ms timer goes ahead of the window's paints and timers, and Settings
    from the Sound gear didn't answer for ~300 ms every open while the list was made (PC 2026-11-20)."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6.QtWidgets")
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication

    from sprigcast.app.audio_page import AudioPage

    app = QApplication.instance() or QApplication([])
    asked = []
    real = QTimer.singleShot

    def single_shot(ms, *args):
        if any(getattr(a, "__name__", "") == "_more_rows" for a in args):
            asked.append(ms)
        return real(ms, *args)

    monkeypatch.setattr(QTimer, "singleShot", single_shot)
    col = _collection()
    col.sources += [SourceConfig(id=f"m{i}", kind="audio_input", name=f"Mic {i}") for i in range(20)]
    page = AudioPage(col, {}, first="Sounds")
    while page._rows_waiting:
        app.processEvents()
    assert len(asked) > 1 and min(asked) >= 1
    page.finish()


def test_the_devices_tab_waits_for_the_sound_devices_without_holding_the_window():
    """Mikedog151 2026-11-23: the Audio page held Settings 9.5-12.8 s while live, waiting for the device scan."""
    from concurrent.futures import Future

    from PySide6.QtWidgets import QApplication, QLabel

    from sprigcast.app.audio_page import AudioPage
    from sprigcast.app.settings_window import _DeviceScan

    app = QApplication.instance() or QApplication([])
    scan = Future()
    page = AudioPage(_collection(), _DeviceScan(scan), first="Devices")
    assert "Devices" in page._finding and not page.device_combos  # says so, made nothing yet, didn't wait
    assert any(w.text() == "Finding sound devices…" for w in page.findChildren(QLabel))
    scan.set_result({"audio_input": ["Wave"], "audio_output": ["Speakers"]})
    deadline = time.monotonic() + 3
    while page._finding and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.02)
    assert not page._finding and page.device_combos  # made once they were found

    later = Future()
    waiting = AudioPage(_collection(), _DeviceScan(later), first="Devices")
    assert "Devices" in waiting._finding
    later.set_result({})
    waiting.finish()  # before reading what's picked: made right away
    assert not waiting._finding


def test_a_macs_desktop_sound_is_the_whole_mac_and_picked_by_default(monkeypatch):
    """Row 136 (build 31): with no loopback devices the Mac's list read as empty. Its own sound leads, picked."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6.QtWidgets")
    from PySide6.QtWidgets import QApplication

    from sprigcast.app.audio_page import AudioPage
    from sprigcast.core import systems

    QApplication.instance() or QApplication([])
    monkeypatch.setattr(systems.sys, "platform", "darwin")
    assert systems.default_device_label("audio_output") == "Mac sound (all apps)"
    assert systems.default_device_label("audio_input") == "Default (follows the system)"
    page = AudioPage(_collection(), {"audio_output": []})
    combo = page.device_combos["desktop"]
    assert combo.isEnabled() and combo.currentData() == "default"
    assert combo.currentText() == "Mac sound (all apps)"
    assert "follows" in page.device_combos["mic"].currentText()


def test_tracks_chips_put_a_sound_on_a_track_and_take_it_off():
    """Tracks: a chip's × takes the sound off, + puts one on (user 2026-12-02), the same tick as in Sounds."""
    from PySide6.QtWidgets import QApplication

    from sprigcast.app.audio_page import AudioPage

    QApplication.instance() or QApplication([])
    col = _collection()
    page = AudioPage(col, {}, first="Tracks")
    page.set_on_track("mic", 4, True)
    assert col.source("mic").name in page.sounds_on_track(4) and page.track_ticks["mic"][3].isChecked()
    page.set_on_track("mic", 4, False)
    assert col.source("mic").name not in page.sounds_on_track(4)
    page.set_on_track("mic", 1, False)
    page.set_on_track("mic", 2, True)  # VOD-safe needs track 1: it comes back on with it
    assert page.track_ticks["mic"][0].isChecked() and page.track_ticks["mic"][1].isChecked()
    page.apply_to(col)
    assert col.audio.track_name(1) == "Track 1"


def test_ducking_priority_and_background_are_on_the_card():
    """No Voices window (user 2026-12-02): Save keeps a move. (user 2026-12-16) a mic is never turned down, and the
    last mic stays in Priority."""
    from PySide6.QtWidgets import QApplication

    from sprigcast.app.audio_page import AudioPage

    QApplication.instance() or QApplication([])
    col = _collection()
    page = AudioPage(col, {})
    page.finish()
    assert page.duck_voice["mic"] is True and page.duck_voice["desktop"] is False
    page.set_duck_voice("mic", False)  # a mic to Turn Down: refused
    assert page.duck_role["mic"] == "voice"
    page.set_duck_role("mic", "keep")  # Mic (Wave) still leads: this one may come off
    page.set_duck_role("mic-2", "keep")  # the last mic in Priority: stays
    assert page.duck_role["mic-2"] == "voice"
    page.set_duck_voice("desktop", True)
    page.apply_to(col)
    assert col.source("mic").settings["duck_voice"] is False and col.source("mic").settings["duck_keep"] is True
    assert col.source("desktop").settings["duck_voice"] is True


def test_push_key_is_set_by_pressing_it_then_enter():
    """No Set key button (user 2026-12-03): click the box, press the key, Enter keeps it, Escape keeps the old."""
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    from sprigcast.app.audio_page import AudioPage

    QApplication.instance() or QApplication([])
    col = _collection()
    col.audio.push_key, col.audio.push_mode = "F13", "talk"
    page = AudioPage(col, {})
    assert not hasattr(page, "set_key")
    box = page.push_key
    seen = []
    box.keySequenceChanged.connect(seen.append)
    QTest.keyClick(box, Qt.Key.Key_F8)
    assert page.push_key_text() == "F13" and seen == []  # waiting for Enter
    QTest.keyClick(box, Qt.Key.Key_Return)
    assert page.push_key_text() == "F8" and len(seen) == 1
    QTest.keyClick(box, Qt.Key.Key_F7)
    QTest.keyClick(box, Qt.Key.Key_Escape)
    assert page.push_key_text() == "F8"


def test_ducking_turn_down_lists_only_real_sounds_and_can_leave_one_alone():
    """(user 2026-12-16) Priority / Turn Down: × leaves a sound alone (duck_keep), + lists only the Sound list's
    sounds with their type, never a switched-off global device."""
    from PySide6.QtWidgets import QApplication

    from sprigcast.app.audio_page import AudioPage, duck_role

    QApplication.instance() or QApplication([])
    col = _collection(global_devices=False, global_sources=["mic-2"])
    page = AudioPage(col, {})
    page.finish()
    assert page.duck_role == {"desktop": "down", "mic": "voice"}  # the switched-off global mic and the colour leaf: not listed
    assert "·" in page._duck_words(col.source("desktop"))
    page.set_duck_role("desktop", "keep")
    page.apply_to(col)
    assert col.source("desktop").settings["duck_keep"] is True and duck_role(col.source("desktop")) == "keep"
    page.set_duck_role("desktop", "down")
    page.apply_to(col)
    assert col.source("desktop").settings["duck_keep"] is False and duck_role(col.source("desktop")) == "down"


def test_ducking_warns_when_no_mic_leads_and_fix_it_puts_it_back():
    """(Root + user 2026-12-16) a mic saved out of Priority: the card warns, Fix It puts the mics back."""
    from PySide6.QtWidgets import QApplication

    from sprigcast.app.audio_page import AudioPage, duck_role

    QApplication.instance() or QApplication([])
    col = _collection()
    for sid in ("mic", "mic-2"):
        col.source(sid).settings["duck_voice"] = False  # how the user's file had it
    page = AudioPage(col, {}, first="Sounds")
    page.finish()
    assert not page.duck_warn.isHidden()
    page.fix_duck_mics()
    assert page.duck_warn.isHidden() and page.duck_role["mic"] == page.duck_role["mic-2"] == "voice"
    col.source("mic").settings["music_mode"] = True  # Music Mode never leads (the mixer's rule)
    assert duck_role(col.source("mic")) == "down"
