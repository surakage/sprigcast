"""You're muted (upgrade list Q1): a muted mic that hears talking for about 3 s says so, once."""

import types

import numpy as np

from sprigcast.audio import muted_talk


def _speech(seconds, loud=0.1, rng=np.random.default_rng(1)):
    """Talking: loud stretches with short pauses, like syllables (block size 1024, stereo)."""
    n = int(seconds * 48000)
    env = (np.sin(np.arange(n) / 48000 * 2 * np.pi * 3) > -0.6).astype(np.float32) * loud
    mono = rng.standard_normal(n).astype(np.float32) * env
    return np.stack([mono, mono], axis=1)


def _room(seconds, level=0.002, rng=np.random.default_rng(2)):
    mono = rng.standard_normal(int(seconds * 48000)).astype(np.float32) * level
    return np.stack([mono, mono], axis=1)


def _feed(ear, sound):
    for at in range(0, len(sound), 1024):
        ear.feed(sound[at:at + 1024])


def test_talking_into_a_muted_mic_is_heard_once():
    now = [100.0]
    ear = muted_talk.Ear(clock=lambda: now[0])
    _feed(ear, _room(5))
    assert not ear.talking()
    _feed(ear, _speech(4))
    assert ear.talking()
    _feed(ear, _speech(4))
    assert not ear.talking()  # not again within AGAIN_S
    now[0] += muted_talk.AGAIN_S + 1
    _feed(ear, _speech(4))
    assert ear.talking()


def test_a_steady_hum_or_one_clap_is_not_talking():
    ear = muted_talk.Ear()
    _feed(ear, _room(12, level=0.05))  # a loud fan: the room's own level
    assert not ear.talking()
    clap = _room(5)
    clap[48000:48000 + 4800] = 0.5
    _feed(ear, clap)
    assert not ear.talking()


def test_only_muted_voices_are_heard_and_only_on_air():
    added, removed = [], []
    talk = muted_talk.MutedTalk(add=lambda s, f: added.append(s), remove=lambda s, f: removed.append(s))
    mic = types.SimpleNamespace(id="mic-1", name="Mic", kind="audio_input", settings={"muted": True})
    game = types.SimpleNamespace(id="game", name="Game", kind="desktop_audio", settings={"muted": True})
    open_mic = types.SimpleNamespace(id="mic-2", name="Mic 2", kind="audio_input", settings={})
    assert talk.sync([mic, game, open_mic], on_air=False) == [] and added == []
    talk.sync([mic, game, open_mic], on_air=True)
    assert added == ["mic-1"]
    mic.settings["muted"] = False
    talk.sync([mic, game, open_mic], on_air=True)
    assert removed == ["mic-1"] and not talk.ears
