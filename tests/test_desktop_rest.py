"""Desktop sound with apps split off (Audio Split): everything else, caught program by program on Windows."""

from __future__ import annotations

import sys

from sprigcast.sources import app_audio, audio
from sprigcast.sources.app_audio import rest_targets


def test_everything_else_leaves_out_sprigcast_split_apps_and_their_programs():
    own = 100
    processes = [(own, 1, "SprigCast.exe"), (101, own, "QtWebEngineProcess.exe"),
                 (200, 1, "chrome.exe"), (201, 200, "chrome.exe"),
                 (300, 1, "Spotify.exe"), (400, 1, "Discord.exe"),
                 (500, 1, "Steam.exe"), (501, 500, "eldenring.exe"), (600, 1, "vlc.exe")]
    playing = {101, 201, 300, 400, 501, 600, 0, 999}
    got = rest_targets(processes, playing, {"Spotify.exe", "discord"}, set(), own)
    assert got == {201: "chrome.exe", 501: "eldenring.exe", 600: "vlc.exe"}
    # The game in front split off by id: its launcher isn't caught either, or the game would be heard twice
    got = rest_targets(processes, playing | {500}, set(), {501}, own)
    assert 501 not in got and 500 not in got and 300 in got and 101 not in got
    # Chrome by name: its pages' programs below it go too
    assert 201 not in rest_targets(processes, playing, {"chrome"}, set(), own)


def test_a_program_under_one_already_caught_is_left_to_it():
    processes = [(10, 1, "game.exe"), (11, 10, "helper.exe")]
    assert rest_targets(processes, {10, 11}, set(), set(), 5) == {10: "game.exe"}


def test_desktop_sound_with_apps_split_off_hands_the_engine_programs(monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    import sprigcast.winver as winver

    monkeypatch.setattr(winver, "windows_build", lambda: 22631)
    plain = {"device": "default"}
    split = {"device": "default", "split_apps": ["spotify"], "split_pids": [], "split_game": False}
    source = audio.DesktopAudioSource("desk", split)
    assert source.rest and source.engine_apps == ()
    from sprigcast.sprigcore import APPS

    assert source.native_capture() == ("", APPS)
    assert source.needs_new(plain) and not source.needs_new({**split, "split_apps": ["spotify", "discord"]})
    assert audio.DesktopAudioSource("d2", plain).engine_apps is None and not audio.DesktopAudioSource("d2", plain).rest
    monkeypatch.setattr(app_audio, "running_processes", lambda: [(1, 0, "x"), (7, 1, "Spotify.exe"),
                                                               (8, 1, "vlc.exe")])
    monkeypatch.setattr(app_audio, "playing_peaks", lambda: {7: 0.0, 8: 0.0})
    assert source._rest_scan() == {8: "vlc.exe"}
    # Windows can't say what plays: every program but the split-off ones is caught, so nothing goes quiet
    monkeypatch.setattr(app_audio, "playing_peaks", lambda: None)
    assert source._rest_scan() == {8: "vlc.exe"} and source._rest_blind


def test_a_program_under_one_holding_a_split_off_app_is_still_caught():
    """Review 2026-12-15: explorer.exe playing sound with Spotify (split off) and Chrome under it caught nothing."""
    from sprigcast.sources.app_audio import rest_targets

    processes = [(10, 1, "explorer.exe"), (20, 10, "Spotify.exe"), (30, 10, "chrome.exe"), (31, 30, "chrome.exe"),
                 (40, 10, "game.exe"), (99, 1, "sprigcast.exe")]
    got = rest_targets(processes, {10, 20, 31, 40}, {"spotify"}, set(), 99)
    assert got == {31: "chrome.exe", 40: "game.exe"}


def test_sound_routers_are_never_everything_else():
    """A mic you listen to through Wave Link or NVIDIA Broadcast came back in desktop sound (user 2026-12-15)."""
    from sprigcast.sources import app_audio

    processes = [(10, 1, "WaveLink.exe"), (11, 1, "NVIDIA Broadcast.exe"), (12, 1, "chrome.exe"), (99, 1, "SprigCast.exe")]
    found = app_audio.rest_targets(processes, {10, 11, 12}, set(), set(), 99)
    assert set(found) == {12}
    assert app_audio.replays_sound("Voicemeeter8x64.exe") and not app_audio.replays_sound("Spotify.exe")


def test_games_are_known_by_their_launchers_folder():
    from sprigcast.sources.app_audio import is_game_path

    assert is_game_path(r"D:\SteamLibrary\steamapps\common\ELDEN RING\Game\eldenring.exe")
    assert is_game_path(r"C:\Program Files\Epic Games\Fortnite\FortniteClient-Win64-Shipping.exe")
    assert not is_game_path(r"C:\Program Files (x86)\Steam\steam.exe")
    assert not is_game_path(r"C:\Program Files\Spotify\Spotify.exe")


def test_a_split_off_app_nobody_hears_comes_back_to_desktop_sound(monkeypatch):
    """Zoosie (build 15): Apex split off into Game, Game heard nothing, the game wasn't on the stream for 54 min."""
    from sprigcast.audio import notes

    monkeypatch.setattr(sys, "platform", "win32")
    from sprigcast import winver

    monkeypatch.setattr(winver, "windows_build", lambda: 22631)
    notes.forget()
    monkeypatch.setattr(notes, "_STARTED", 0.0)  # SprigCast started long before these made-up times
    settings = {"device": "default", "split_apps": ["r5apex_dx12", "spotify"], "split_pids": [], "split_game": False,
                "split_by": {"r5apex_dx12": "game", "spotify": "music"}}
    source = audio.DesktopAudioSource("desk", settings)
    processes = [(1, 0, "x"), (7, 1, "r5apex_dx12.exe"), (8, 1, "Spotify.exe")]
    loud = {7: 0.3, 8: 0.3}
    t = 1000.0
    notes.levels({"music": (-12.0, -20.0)}, now=t)  # Music hears Spotify; Game hears nothing
    assert source.take_back(processes, loud, now=t) == set()
    assert source.take_back(processes, loud, now=t + 59) == set()  # not a minute of it yet
    notes.levels({"music": (-12.0, -20.0)}, now=t + 61)
    assert source.take_back(processes, loud, now=t + 61) == {"r5apex_dx12"}
    said = notes.take()
    assert len(said) == 1 and "r5apex_dx12" in said[0][0]
    monkeypatch.setattr(app_audio, "running_processes", lambda: processes)
    monkeypatch.setattr(app_audio, "playing_peaks", lambda: loud)
    assert 7 in source._rest_scan()  # desktop sound catches Apex again; Spotify stays in Music
    notes.levels({"game": (-10.0, -18.0)}, now=t + 70)  # Game hears it again: given back
    assert source.take_back(processes, loud, now=t + 71) == set()
    # a muted channel isn't in split_by: its app stays silent, as asked
    source.settings = {**settings, "split_by": {"spotify": "music"}}
    assert source.take_back(processes, loud, now=t + 500) == set()
    # an app that isn't playing is never taken back
    source.settings = settings
    source.taken_back.clear()
    source._unheard_since.clear()
    notes.levels({"music": (-12.0, -20.0)}, now=t + 1000)
    assert source.take_back(processes, {7: 0.0, 8: 0.3}, now=t + 1000) == set()
    assert source.take_back(processes, {7: 0.0, 8: 0.3}, now=t + 1100) == set()
    notes.forget()
