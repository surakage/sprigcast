"""App Split (0.6): channels of apps and devices, Stream / Me / Both, and each channel's headphone volume."""

from __future__ import annotations

import numpy as np
import pytest

from sprigcast.audio import split
from sprigcast.audio.mixer import monitor_db, monitor_gain
from tests.sound import Mixer
from sprigcast.core.scene import Canvas, SceneCollection, SourceConfig
from sprigcast.sources.app_audio import wanted_apps


def _col(*sources, blank=False):
    """blank=False: a garden whose type sounds still catch their usual apps (made before 2026-12-15's empty start,
    or through the Control API); blank=True: as every garden is emptied once (AudioSettings.split_blank)."""
    from sprigcast.core.scene import AudioSettings

    return SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080)], sources=list(sources),
                           audio=AudioSettings(split_blank=not blank))


def test_apps_join_a_channel_and_leave_the_one_they_were_in():
    music = SourceConfig(id="sound-music", kind="app_audio", name="Music", settings={"preset": "music", "apps": []})
    col = _col(music)
    assert "spotify" in wanted_apps(music.settings)
    game = split.add_app(col, "Game", "Spotify.exe")  # streaming a rhythm game: Spotify in Game
    assert game.kind == "app_audio" and game.settings["group"] == "Game" and game.settings["apps"] == ["Spotify.exe"]
    assert game.settings["auto_game"] is True  # Game still catches the full-screen game in front
    assert "spotify" not in wanted_apps(music.settings) and "vlc" in wanted_apps(music.settings)
    assert split.add_app(col, "Game", "obs.exe") is game and wanted_apps(game.settings) == {"spotify", "obs"}
    by_name = {c.name: c for c in split.channels(col, ["Game", "Music", "Voice"])}
    assert by_name["Game"].apps == ["obs", "spotify"] and by_name["Voice"].sounds == []
    assert split.remove_app(col, "OBS.exe") == [game.id] and wanted_apps(game.settings) == {"spotify"}


def test_a_channel_made_for_a_type_already_used_elsewhere_catches_custom_apps():
    music = SourceConfig(id="m", kind="app_audio", name="Music", settings={"preset": "music", "group": "Other"})
    col = _col(music)
    made = split.add_app(col, "Music", "Tidal.exe")
    assert made is not music and made.settings["preset"] == "custom" and made.settings["group"] == "Music"


def test_devices_join_channels_and_modes_and_headphones_apply_to_the_whole_channel():
    mic = SourceConfig(id="mic", kind="audio_input", name="Mic", settings={"device": "Wave XLR"})
    col = _col(mic)
    card = split.add_device(col, "Game", "Game Capture HD60 X")
    assert card.kind == "audio_input" and card.settings["group"] == "Game"
    assert split.add_device(col, "Voice", "Wave XLR") is mic and mic.settings["group"] == "Voice"
    split.add_app(col, "Game", "valorant.exe")
    assert len(split.set_mode(col, "Game", "both")) == 2
    assert split.channels(col)[-1].mode == "both"
    assert split.set_headphones(col, "Game", -99) and all(
        s.settings["monitor_db"] == -60.0 for s in col.sources if split.channel_of(s) == "Game")
    split.set_mode(col, "Voice", "me")
    assert mic.settings["monitor"] == "only"
    with pytest.raises(ValueError):
        split.set_mode(col, "Voice", "loud")


def test_the_pick_list_says_where_each_open_app_is_and_suggests_a_channel():
    col = _col(SourceConfig(id="v", kind="app_audio", name="Voice chat", settings={"preset": "voice"}))
    rows = split.pick_list(col, ["Discord.exe", "Spotify.exe", "eldenring.exe", "SprigCast.exe"])
    assert rows == [("Discord.exe", "Voice", "Voice"), ("eldenring.exe", "", "Game"), ("Spotify.exe", "", "Music")]


def test_capture_channel_puts_game_capture_cards_in_game_but_not_a_cam_link():
    card = SourceConfig(id="c", kind="camera", name="Console", settings={"name": "Game Capture 4K60 S+"})
    link = SourceConfig(id="l", kind="camera", name="Cam", settings={"name": "Cam Link 4K"})
    game = SourceConfig(id="g", kind="game_capture", name="Game")
    assert [split.capture_channel(s) for s in (card, link, game)] == ["Game", None, "Game"]


class _Fake:
    def __init__(self, source_id, value, **settings):
        self.id, self.kind, self.name, self.value = source_id, "audio_input", source_id, value
        self.settings = {"tracks": ["stream"], **settings}

    def read_block(self, n):
        return np.full((n, 2), self.value, dtype=np.float32)


def test_headphone_volume_changes_only_the_monitor_mix():
    loud = _Fake("game", 0.2, monitor=True, monitor_db=6.0)
    off = _Fake("chat", 0.2, monitor=True, monitor_db=-60.0)
    assert monitor_db(_Fake("x", 0, monitor_db="nonsense")) == 0.0 and monitor_gain(off) == 0.0
    mixer = Mixer(report=lambda levels: None)
    mixer.set_sources([loud, off])
    heard, stream = [], []
    mixer.add_monitor_tap(heard.append)
    mixer.add_tap(stream.append)
    mixer.tick()
    assert np.allclose(stream[0], 0.4, atol=1e-4)  # the stream: both, as they are
    assert np.allclose(heard[0], 0.2 * 10 ** (6 / 20), atol=1e-3)  # headphones: game 6 dB up, chat silent


def test_every_mixer_sound_is_in_a_channel_and_a_mixed_channel_shows_what_most_do(monkeypatch):
    """Dew, 0.6 test build 1: Browser said empty with 4 browser sounds; Game showed no Stream / Both / Me."""
    from sprigcast.sources import browser

    monkeypatch.setattr(browser, "sound_to_mixer", lambda settings: True)
    col = _col(SourceConfig(id="b1", kind="browser", name="Alerts page"),
               SourceConfig(id="b2", kind="browser", name="Song request"),  # its group says Music
               SourceConfig(id="mic", kind="audio_input", name="Mic", settings={"device": "default"}),
               SourceConfig(id="g1", kind="app_audio", name="Games", settings={"preset": "games", "monitor": True}),
               SourceConfig(id="g2", kind="audio_input", name="HD60", settings={"group": "Game", "monitor": True}),
               SourceConfig(id="g3", kind="app_audio", name="Steam", settings={"group": "Game"}),
               SourceConfig(id="desk", kind="audio_output", name="Desktop audio"))
    col.source("b2").settings["group"] = "Music"
    by_name = {c.name: c for c in split.channels(col, ["Web Pages", "Game", "Music", "Voice"])}
    assert by_name["Web Pages"].others == ["Alerts page"] and by_name["Music"].others == ["Song request"]
    assert by_name["Voice"].devices == ["Mic"]  # the default mic by its name, never "default"
    game = by_name["Game"]
    assert game.mode == "both" and game.mixed and "desk" in game.sounds  # desktop sound has no say in it
    split.set_mode(col, "Game", "me")
    assert col.source("desk").settings.get("monitor") is None  # desktop sound already plays on your speakers
    assert col.source("g1").settings["monitor"] == "only" and col.source("g3").settings["monitor"] == "only"
    assert col.source("g2").settings["monitor"] is True  # a device only in the Game type: App Split leaves it


def test_a_sound_moved_in_goes_where_the_channel_goes():
    col = _col(
        SourceConfig(id="a", kind="audio_input", name="Mic", settings={"device": "Mic", "group": "Voice", "in_split": True,
                                                                         "monitor": "only", "monitor_db": -5.0}),
        SourceConfig(id="b", kind="audio_input", name="Cam mic", settings={"device": "Cam mic", "group": "Other",
                                                                           "in_split": True}),
    )
    split.move_sound(col, "b", "Voice")
    assert col.source("b").settings["monitor"] == "only" and col.source("b").settings["monitor_db"] == -5.0
    split.move_sound(col, "b", "Voice")  # already there: left as it is
    col.source("b").settings["monitor"] = True
    split.move_sound(col, "b", "Voice")
    assert col.source("b").settings["monitor"] is True


def test_taking_the_last_app_out_of_a_channel_leaves_it_empty():
    """The last app out of Music brought its 18 usual apps back (user 2026-12-14: "delete and add is bugged")."""
    music = SourceConfig(id="m", kind="app_audio", name="Music", settings={"preset": "music", "apps": ["Spotify.exe"]})
    col = _col(music)
    assert wanted_apps(music.settings) == {"spotify"}
    split.remove_app(col, "Spotify.exe")
    assert wanted_apps(music.settings) == set() and music.settings["apps_own"] is True
    assert split.channels(col, ["Music"])[0].apps == []


def test_a_device_put_in_a_channel_can_be_taken_out_again():
    from sprigcast.core.scene import Scene, SceneItem

    mic = SourceConfig(id="mic", kind="audio_input", name="Mic", settings={"device": "Wave XLR"})
    col = _col(mic)
    home = split.channel_of(mic)
    split.add_device(col, "Game", "Wave XLR")
    assert split.channel_of(mic) == "Game" and "mic" in split.channels(col, ["Game"])[0].moved_in
    back = split.send_home(col, "mic")
    assert back is mic and split.channel_of(mic) == home and "group" not in mic.settings
    card = split.add_device(col, "Game", "Game Capture HD60 X")
    assert card.settings["split_made"] is True
    assert split.send_home(col, card.id) is None and all(s.id != card.id for s in col.sources)
    shown = split.add_device(col, "Game", "Elgato 4K60")  # a bloom shows it: kept, just sent home
    col.scenes.append(Scene(id="s", name="Live", canvas="horizontal", items=[SceneItem(source=shown.id)]))
    assert split.send_home(col, shown.id) is shown


def test_a_channel_turns_off_and_on_and_new_sounds_follow_it():
    col = _col()
    first = split.add_app(col, "Game", "valorant.exe")
    card = split.add_device(col, "Game", "Game Capture HD60 X")
    assert split.is_on(col, "Game") and split.is_on(col, "Voice")  # an empty channel is on
    assert sorted(split.set_on(col, "Game", False)) == sorted([first.id, card.id])
    assert not split.is_on(col, "Game") and split.set_on(col, "Game", False) == []
    mic = split.add_device(col, "Game", "Wave XLR")
    assert mic.settings["muted"] is True  # joined an off channel: off too
    split.set_on(col, "Game", True)
    assert split.is_on(col, "Game") and not any(s.settings.get("muted") for s in (first, card, mic))


def test_apps_in_channels_are_left_out_of_desktop_sound():
    """Spotify put in Music also played in Desktop (everything else), so Me or off didn't take it off the stream."""
    desk = SourceConfig(id="desk", kind="audio_output", name="Desktop", settings={"device": "default"})
    card = SourceConfig(id="out2", kind="audio_output", name="Speakers", settings={"device": "{0.0.0}.{abc}"})
    col = _col(desk, card)
    assert split.sync_desktop(col) == [] and "split_apps" not in desk.settings
    split.add_app(col, "Music", "Spotify.exe")
    split.add_app(col, "Voice", "Discord.exe")
    assert split.sync_desktop(col) == ["desk"] and "split_apps" not in card.settings
    assert desk.settings["split_apps"] == ["discord", "spotify"] and desk.settings["split_pids"] == []
    assert split.sync_desktop(col) == []  # nothing new: nothing changed
    split.set_on(col, "Music", False)
    split.sync_desktop(col)
    assert "spotify" in desk.settings["split_apps"]  # off is silent, not back in desktop sound
    split.remove_app(col, "Spotify.exe")
    split.remove_app(col, "Discord.exe")
    assert split.sync_desktop(col) == ["desk"] and "split_apps" not in desk.settings


def test_an_application_sound_of_a_type_plays_that_channel_as_audio_split_has_it():
    """User 2026-12-14: "adding one plays all sound in that type from what is set in audio splitter"."""
    col = _col()
    split.add_app(col, "Game", "Spotify.exe")  # Spotify moved to Game first
    split.set_mode(col, "Game", "me")
    music = split.add_type_sound(col, "music")
    # User 2026-12-15: it starts empty and plays only what is put in its channel
    assert split.channel_of(music) == "Music" and wanted_apps(music.settings) == set()
    assert music.settings["apps_own"] is True
    assert split.type_sound(col, "music") is music
    assert split.add_app(col, "Music", "Spotify.exe") is music and wanted_apps(music.settings) == {"spotify"}
    voice = split.add_app(col, "Voice", "Discord.exe")
    split.set_on(col, "Voice", False)
    assert split.type_sound(col, "voice") is voice  # App Split's Voice channel is that type's sound already
    plain = split.add_type_sound(_col(), "music")  # nothing split: empty too
    assert plain.settings["apps"] == [] and plain.settings["apps_own"] is True
    games = split.add_type_sound(_col(), "games")
    assert wanted_apps(games.settings) == set() and games.settings["auto_game"] is True  # the game in front


def test_a_channel_switched_off_while_empty_starts_what_is_added_off():
    """User 2026-12-14: Application sound and App Split "work hand in hand": a sound added to a channel that's
    off starts off, and an Application sound turned off on its own turns its channel off."""
    col = _col()
    assert split.set_on(col, "Music", False) == [] and not split.is_on(col, "Music")
    music = split.add_type_sound(col, "music")
    assert music.settings["muted"] is True and not split.is_on(col, "Music")
    game = split.add_app(col, "Game", "valorant.exe")
    assert split.is_on(col, "Game")
    game.settings = {**game.settings, "muted": True}  # turned off in Sound
    assert not split.is_on(col, "Game")
    split.set_on(col, "Music", True)
    assert not music.settings["muted"] and col.audio.split_off == []


def test_a_type_switched_off_in_audio_split_is_not_listed_to_add():
    """User 2026-12-14: "audio splitter controls application sounds, so if its off in the splitter it does not
    show up in the list" (Sound → + → Application Audio)."""
    col = _col()
    # User 2026-12-15: only channels with something in them are offered
    assert not split.type_offered(col, "music")
    split.add_app(col, "Music", "Spotify.exe")
    split.add_type_sound(col, "games")  # follows the game in front, but games come with a game capture now
    assert split.type_offered(col, "music") and not split.type_offered(col, "games")
    split.set_on(col, "Music", False)
    assert not split.type_offered(col, "music")
    split.set_on(col, "Music", True)
    assert split.type_offered(col, "music")


def test_a_channel_stays_on_when_only_desktop_sound_is_muted_and_off_goes_away_with_its_sounds():
    """Review 2026-12-15: muting desktop sound (in Game) in Sound left Games out of Application Audio, and a sound
    unmuted in Sound and then deleted left its channel reading off."""
    desktop = SourceConfig(id="desk", kind="audio_output", name="Desktop Audio", settings={"device": "default", "muted": True})
    col = _col(desktop)
    split.add_type_sound(col, "games")
    assert split.channel_of(desktop) == "Game" and split.is_on(col, "Game")
    music = split.add_type_sound(col, "music")
    split.add_app(col, "Music", "Spotify.exe")
    split.set_on(col, "Music", False)
    music.settings = {**music.settings, "muted": False}  # turned back on in Sound
    split.sync_desktop(col)
    col.sources = [s for s in col.sources if s.id != music.id]
    assert split.is_on(col, "Music") and not split.type_offered(col, "music")  # on, but nothing in it now


def test_a_type_sound_back_to_its_usual_apps_leaves_out_the_ones_in_other_channels():
    """Review 2026-12-15: clearing Music's apps in Sound brought Spotify back while App Split had it in Game."""
    col = _col()
    music = split.add_type_sound(col, "music")
    split.add_app(col, "Game", "Spotify.exe")
    assert "spotify" not in wanted_apps(music.settings)
    left = split.usual_left(col, "music", but=music.id)
    assert left and all(a.lower() != "spotify.exe" for a in left)


def test_every_garden_starts_audio_split_empty_once():
    """User 2026-12-15: "start all sounds in the splitter blank and allow to remove them so that the user can set
    up what they want". A type sound's usual apps (19 voice apps) go once; picked apps, outputs and captures stay."""
    voice = SourceConfig(id="v", kind="app_audio", name="Voice chat", settings={"preset": "voice"})
    games = SourceConfig(id="g", kind="app_audio", name="Games", settings={"preset": "games"})
    picked = SourceConfig(id="p", kind="app_audio", name="Mine", settings={"preset": "custom", "apps": ["obs.exe"]})
    col = _col(voice, games, picked, blank=True)
    assert col.audio.split_blank
    assert wanted_apps(voice.settings) == set() and voice.settings["apps_own"] is True
    assert wanted_apps(games.settings) == set() and games.settings["auto_game"] is True  # the game in front stays
    assert wanted_apps(picked.settings) == {"obs"}
    assert split.channels(col, ["Voice"])[0].apps == []
    again = SceneCollection.model_validate(col.model_dump())
    assert again.audio.split_blank and wanted_apps(again.source("v").settings) == set()


def test_the_pick_list_comes_in_groups_playing_games_then_open_apps():
    col = _col(blank=True)
    split.add_app(col, "Music", "Spotify.exe")
    groups = split.pick_groups(col, [("Discord.exe", "playing"), ("Spotify.exe", "playing"),
                                     ("eldenring.exe", "game"), ("Notepad.exe", "open")])
    assert [title for title, _rows in groups] == ["Playing Sound Now", "Games", "Other Apps Open"]
    assert [row[0] for row in groups[0][1]] == ["Discord.exe", "Spotify.exe"] and groups[0][1][1][1] == "Music"
    assert [title for title, _rows in split.pick_groups(col, [("Notepad.exe", "open")])] == ["Other Apps Open"]


def test_audio_split_is_music_sfx_tts_and_voice_with_only_what_you_put_in():
    """User 2026-12-15: "music, SFX, TTS and Voice should be the only ones and the options should all be blank",
    "the audio splitter is for outside audio like applications on the computer"."""
    mic = SourceConfig(id="mic", kind="audio_input", name="NVIDIA Broadcast", settings={"device": "NVIDIA Broadcast"})
    wave = SourceConfig(id="wl", kind="audio_input", name="Music", settings={"device": "Music (Elgato Wave:3)",
                                                                             "group": "Music"})
    page = SourceConfig(id="pg", kind="browser", name="Alerts", settings={"url": "x", "sound": "mixer"})
    col = _col(mic, wave, page)
    shown = split.split_channels(col)
    assert [c.name for c in shown] == ["Music", "SFX", "TTS", "Voice"]
    assert all(not c.sounds for c in shown)  # nothing until you add it
    split.add_app(col, "Music", "Spotify.exe")
    split.add_device(col, "Voice", "Wave Link Stream")
    shown = {c.name: c for c in split.split_channels(col)}
    assert shown["Music"].apps == ["spotify"] and shown["Voice"].devices == ["Wave Link Stream"]
    assert {split.type_offered(col, k) for k in ("games", "browser")} == {False}


def test_one_switch_turns_all_of_audio_split_off_and_back_as_it_was():
    col = _col()
    music = split.add_app(col, "Music", "Spotify.exe")
    sfx = split.add_app(col, "SFX", "Soundpad.exe")
    sfx.settings = {**sfx.settings, "muted": True}  # off before
    split.set_split_on(col, False)
    assert music.settings["muted"] and sfx.settings["muted"] and not split.type_offered(col, "music")
    assert split.split_off(col)["split_apps"] == []  # desktop sound has Spotify again
    split.set_split_on(col, True)
    assert not music.settings["muted"] and sfx.settings["muted"]  # each as it was
    assert "spotify" in split.split_off(col)["split_apps"] and split.type_offered(col, "music")


def test_split_off_names_the_sound_catching_each_app_that_plays():
    from sprigcast.core.scene import Canvas, SceneCollection, SourceConfig

    col = SceneCollection(canvases=[Canvas(id="h", width=1920, height=1080)], sources=[
        SourceConfig(id="game", kind="app_audio", name="Game", settings={"preset": "custom", "apps": ["r5apex_dx12.exe"]}),
        SourceConfig(id="music", kind="app_audio", name="Music",
                     settings={"preset": "custom", "apps": ["Spotify.exe"], "muted": True}),
        SourceConfig(id="desk", kind="audio_output", name="Desktop", settings={"device": "default"})])
    got = split.split_off(col)
    assert got["split_apps"] == ["r5apex_dx12", "spotify"]
    assert got["split_by"] == {"r5apex_dx12": "game"}  # muted Music keeps Spotify silent, as asked
    split.sync_desktop(col)
    assert col.source("desk").settings["split_by"] == {"r5apex_dx12": "game"}
