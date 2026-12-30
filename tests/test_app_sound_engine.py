"""App Sound on Windows is read by the engine: one thread for every app (native/core/src/capture.cpp loopback 3),
not a Python reader per app. Python had six on a 4 GB PC, one busy through its freezes (Mikedog151, build 48)."""

from __future__ import annotations

import sys
import time

import numpy as np
from test_native_media import player_lib  # noqa: F401 (builds or finds the engine's media library)

from sprigcast import sprigcore
from sprigcast.audio import native_mixer
from sprigcast.sources import app_audio, audio


class FakeCapture:
    made: list = []

    def __init__(self, pid, name, owner, exclude=False):
        FakeCapture.made.append(pid)
        self.pid, self.name, self.alive = pid, name, True
        self.ring = audio.AudioRing()
        self.ring.write(np.full((960, 2), 0.25, dtype=np.float32))

    def close(self):
        self.alive = False


def _windows(monkeypatch, build=19045):
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(app_audio, "windows_build", lambda: build)
    monkeypatch.delenv("SPRIGCAST_NO_NATIVE_APP_SOUND", raising=False)


def test_windows_reads_apps_in_the_engine_but_not_an_output_or_an_old_windows(monkeypatch):
    _windows(monkeypatch)
    source = app_audio.AppAudioSource("games", {"apps": ["game.exe"]})
    assert source.engine_reads_here and source.native_capture() == ("", sprigcore.APPS)
    monkeypatch.setenv("SPRIGCAST_NO_NATIVE_APP_SOUND", "1")
    assert not source.engine_reads_here
    _windows(monkeypatch, build=18363)
    assert not source.engine_reads_here
    monkeypatch.setattr(sys, "platform", "darwin")
    assert not source.engine_reads_here


def test_an_outputs_sound_is_read_by_the_engine_too(monkeypatch):
    """Dew, 0.7 test build 13: Music and SFX, each taken from an output of its own, were still read by Python."""
    _windows(monkeypatch)
    monkeypatch.setattr(audio.DesktopAudioSource, "start", lambda self: None)  # no sound card here
    source = app_audio.AppAudioSource("music", {"device": "Music (Elgato Virtual Audio)"})
    assert not source.engine_reads_here  # not started yet: nothing to hand over
    source.start()
    assert source.engine_reads_here and source.engine_apps is None
    assert source.native_capture() == ("Music (Elgato Virtual Audio)", True)  # as Desktop Sound's device is read
    source.engine_captures(True)
    assert source._device._engine_has_it  # Python's own capture of it closes
    source.engine_captures(False)
    assert not source._device._engine_has_it
    monkeypatch.setenv("SPRIGCAST_NO_NATIVE_APP_SOUND", "1")
    assert not source.engine_reads_here
    source.stop()


def test_an_outputs_sound_reaches_the_mix_and_says_its_device(player_lib, monkeypatch):  # noqa: F811
    _windows(monkeypatch)
    monkeypatch.setattr(audio.DesktopAudioSource, "start", lambda self: None)
    source = app_audio.AppAudioSource("music", {"device": sprigcore.CAPTURE_TEST_TONE})
    source.start()
    mixer = native_mixer.NativeMixer(lambda levels: None, clocked=False)
    try:
        mixer.set_sources([source])
        mixer.tick()
        sound = next(iter(mixer._known.values()))
        end = time.monotonic() + 3
        while sound.capture.stats()["frames"] == 0 and time.monotonic() < end:
            time.sleep(0.02)
        mixer._watch_captures(mixer._sounds)
        assert sound.capture.stats()["frames"] > 0 and source._device._engine_has_it
        assert source.status == f"capturing {sprigcore.CAPTURE_TEST_TONE}"
    finally:
        mixer.stop()
        source.stop()


def test_with_the_engine_reading_python_opens_no_reader_and_names_the_apps(monkeypatch):
    _windows(monkeypatch)
    FakeCapture.made = []
    monkeypatch.setattr(app_audio, "_open_capture", FakeCapture)
    source = app_audio.AppAudioSource("music", {"apps": ["spotify.exe"]})
    source._sync({10: "Spotify.exe"})  # Python reads it until the engine takes it
    assert FakeCapture.made == [10] and source.engine_apps == (10,)
    first = source._captures[10]
    source.engine_captures(True)
    source._sync({10: "Spotify.exe", 7: "Discord.exe"})
    assert not first.alive and not source._captures and FakeCapture.made == [10]
    assert source.engine_apps == (7, 10)
    assert source.status == "capturing Discord, Spotify"
    source._sync({})
    assert source.engine_apps == () and source.status.startswith("waiting for")
    source.engine_captures(False)  # handed back: Python's readers open again
    source._sync({7: "Discord.exe"})
    assert FakeCapture.made == [10, 7]
    source._close_all()


class _Capture:
    def __init__(self):
        self.apps: list = []

    def set_apps(self, pids):
        self.apps.append(tuple(pids))


def test_the_mixer_gives_the_engine_the_apps_once_per_change():
    sound = native_mixer._Sound(object(), 1)
    sound.capture = _Capture()

    class Source:
        engine_apps = (3, 5)

    mixer = native_mixer.NativeMixer.__new__(native_mixer.NativeMixer)
    mixer._send_apps(Source, sound)
    mixer._send_apps(Source, sound)
    Source.engine_apps = (5,)
    mixer._send_apps(Source, sound)
    assert sound.capture.apps == [(3, 5), (5,)]
    assert native_mixer._capture_name(("", 3)) == "the apps' sound"


def test_the_engine_takes_the_apps_while_it_runs(player_lib):  # noqa: F811
    """The call itself (Windows opens them; elsewhere the capture says it needs Windows)."""
    mixer = sprigcore.SoundMixer(clocked=False)
    try:
        sound = mixer.add_source(tracks=("stream",))
        capture = mixer.capture(sound, "", sprigcore.APPS)
        capture.set_apps([1234, 5678])
        capture.set_apps([])
        time.sleep(0.05)
        assert capture.stats()["state"] in ("starting", "capturing", "failed")
        capture.close()
        capture.set_apps([1])  # closed: nothing happens
    finally:
        mixer.close()
