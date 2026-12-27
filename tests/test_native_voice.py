"""The voice changer's step in the engine's sound mixer (SC_FILTER_VOICE; native/core/src/voice_shift.h, mixer.cpp
Voice): pitch and formants moved, a chain after them, the original mixed back in time, and changes without a gap."""

from __future__ import annotations

import numpy as np
import pytest
from test_native_media import player_lib  # noqa: F401 (builds or finds the engine's media library)

from sprigcast import sprigcore
from sprigcast.sprigcore import FILTER_GAIN, FILTER_GRAPH, FILTER_VOICE
from sprigcast.sprigcore import MIXER_BLOCK as BLOCK

RATE = 48000
SHIFT_LATE = 1536
OFF = [(FILTER_VOICE, 0, (0.0, 0.0, 0.0), "")]


@pytest.fixture
def mixer(player_lib):  # noqa: F811
    m = sprigcore.SoundMixer(clocked=False)
    yield m
    m.close()


def voice(pitch=0.0, formant=0.0, original=0.0, chain=""):
    return [(FILTER_VOICE, 0, (pitch, formant, original), chain)]


def buzz(seconds: float, hz=140.0, tops=((600, 120), (1700, 200))) -> np.ndarray:
    """A voice-like sound: a buzz at `hz` with two formants."""
    t = np.arange(int(seconds * RATE)) / RATE
    out = np.zeros(len(t))
    for n in range(1, int(8000 / hz)):
        size = sum(np.exp(-((n * hz - top) / wide) ** 2) for top, wide in tops) + 0.02
        out += size * np.sin(2 * np.pi * n * hz * t + n * n)
    out *= 0.4 / np.abs(out).max()
    return np.column_stack([out, out]).astype(np.float32)


def through(mixer, sound, steps) -> np.ndarray:
    """`sound` through one source; `steps`: {block number: its filters from then on}. What came out, from the
    sound's first sample."""
    s = mixer.add_source(tracks=("stream",))
    tap = mixer.add_tap([0])
    through.source = s
    out = []
    blocks = len(sound) // BLOCK
    for i in range(blocks + 1):
        if i in steps:
            mixer.set_filters(s, steps[i])
        mixer.push(s, sound[i * BLOCK:(i + 1) * BLOCK] if i < blocks else np.zeros((BLOCK, 2), np.float32))
        if i == 0:
            continue  # a pushed sound plays once a block is ahead
        mixer.tick(1)
        while (got := mixer.take(tap, 1)) is not None:
            out.append(got[1][0].copy())
    return np.concatenate(out)


def heard_pitch(sound) -> float:
    x = sound[:, 0] - sound[:, 0].mean()
    spread = np.fft.irfft(np.abs(np.fft.rfft(x, 2 * len(x))) ** 2)
    low, high = RATE // 500, RATE // 60
    part = spread[low:high]
    peaks = np.flatnonzero((part[1:-1] >= part[:-2]) & (part[1:-1] >= part[2:])) + 1
    return RATE / (low + int(next(p for p in peaks if part[p] > part[peaks].max() * 0.9)))  # not two periods


def loudest(sound, low, high) -> float:
    """The middle of what there is between two frequencies."""
    power = np.abs(np.fft.rfft(sound[:, 0] * np.hanning(len(sound)))) ** 2
    hz = np.fft.rfftfreq(len(sound), 1 / RATE)
    of = (hz >= low) & (hz < high)
    return float((power[of] * hz[of]).sum() / power[of].sum())


def test_an_older_engine_says_it_has_no_voice_changer(monkeypatch, player_lib):  # noqa: F811
    assert sprigcore.has_voice_filter()
    monkeypatch.setattr(sprigcore, "_media_lib", lambda: object())
    assert not sprigcore.has_voice_filter()


def test_all_zero_passes_the_sound_through_with_no_delay(mixer):
    sound = buzz(0.5)
    out = through(mixer, sound, {0: OFF})
    n = len(sound) // BLOCK * BLOCK
    assert np.array_equal(out[:n], sound[:n])
    assert mixer.filter_latency(through.source) == 0


@pytest.mark.parametrize("semitones", [-7, 5, 12])
def test_pitch_moves_and_the_voice_keeps_its_own_formants(mixer, semitones):
    sound = buzz(1.5)
    out = through(mixer, sound, {0: voice(pitch=semitones)})
    late = out[RATE // 2:RATE + RATE // 4]
    assert heard_pitch(late) == pytest.approx(140 * 2 ** (semitones / 12), rel=0.03)
    assert loudest(late, 300, 1100) == pytest.approx(loudest(sound, 300, 1100), rel=0.15)
    assert mixer.filter_latency(through.source) == SHIFT_LATE
    assert 0.5 < late.std() / sound.std() < 2.0


@pytest.mark.parametrize("semitones", [-5, 5])
def test_formants_move_and_the_pitch_stays(mixer, semitones):
    sound = buzz(1.5)
    out = through(mixer, sound, {0: voice(formant=semitones)})
    late = out[RATE // 2:RATE + RATE // 4]
    assert heard_pitch(late) == pytest.approx(140, rel=0.02)
    moved = loudest(late, 250, 1100) / loudest(sound, 250, 1100)
    assert (moved > 1.12) if semitones > 0 else (moved < 0.92), moved


def test_the_original_is_held_back_as_long_as_the_changed_voice(mixer):
    """All original: the same sound, exactly as late as the shift says it is."""
    sound = buzz(1.0)
    out = through(mixer, sound, {0: voice(pitch=4, original=1.0)})
    late = mixer.filter_latency(through.source)
    assert late == SHIFT_LATE
    n = len(sound) // BLOCK * BLOCK
    assert np.allclose(out[4 * BLOCK:n], sound[4 * BLOCK - late:n - late], atol=1e-6)


def test_the_shifted_voice_is_as_late_as_it_says(mixer):
    """A pitch too small to hear: what comes out lines up with what went in."""
    rng = np.random.default_rng(5)
    clicks = np.zeros((RATE, 2), np.float32)
    at = RATE // 2
    clicks[at:at + 200] = (rng.normal(0, 0.2, 200) * np.hanning(200))[:, None]
    out = through(mixer, clicks, {0: voice(pitch=0.01)})
    assert abs(int(np.abs(out[:, 0]).argmax()) - (int(np.abs(clicks[:, 0]).argmax()) + SHIFT_LATE)) <= 150


def test_turning_it_on_changing_it_and_turning_it_off_leaves_no_gap_and_no_click(mixer):
    sound = buzz(2.0)
    out = through(mixer, sound, {0: OFF, 20: voice(pitch=5), 40: voice(pitch=-4, formant=-3), 60: OFF})
    n = len(sound) // BLOCK
    loud = np.array([np.sqrt((out[i * BLOCK:(i + 1) * BLOCK] ** 2).mean()) for i in range(n)])
    whole = np.sqrt((sound ** 2).mean())
    assert loud[2:].min() > whole * 0.35, loud.round(3)
    steepest = np.abs(np.diff(sound[:, 0])).max()
    assert np.abs(np.diff(out[:n * BLOCK, 0])).max() < steepest * 3
    assert np.array_equal(out[62 * BLOCK:n * BLOCK], sound[62 * BLOCK:n * BLOCK])  # off again: the sound itself


def test_a_hiss_isnt_moved_and_doesnt_buzz(mixer):
    """A sound with no pitch (s, f, breath): as loud as it came, and no tone in it."""
    noise = np.random.default_rng(2).normal(0, 0.1, (RATE, 1)).repeat(2, 1).astype(np.float32)
    out = through(mixer, noise, {0: voice(pitch=7)})[RATE // 4:]
    assert 0.7 < out.std() / noise.std() < 1.4
    power = np.abs(np.fft.rfft(out[:32768, 0] * np.hanning(32768))) ** 2
    bands = power[1000:15000].reshape(-1, 20).mean(1)
    assert bands.max() < np.median(bands) * 8


def test_the_two_sides_stay_apart(mixer):
    sound = buzz(1.0)
    sound[:, 1] = 0.0
    out = through(mixer, sound, {0: voice(pitch=5)})
    assert np.abs(out[:, 0]).max() > 0.2 and np.abs(out[:, 1]).max() == 0.0


def test_the_chain_runs_after_the_shift_and_can_be_swapped(mixer):
    if not sprigcore.sound_filters_ready():
        pytest.skip("FFmpeg's filters aren't here")
    sound = buzz(1.5)
    out = through(mixer, sound, {0: voice(chain="volume\tvolume=0.5"), 30: voice(chain="volume\tvolume=0.25")})
    held = mixer.filter_latency(through.source)
    n = len(sound) // BLOCK * BLOCK
    for part, share in ((slice(10 * BLOCK, 28 * BLOCK), 0.5), (slice(34 * BLOCK, n), 0.25)):
        was = slice(part.start - held, part.stop - held)
        assert np.allclose(out[part], sound[was] * share, atol=2e-3)
    both = through(mixer, sound, {0: voice(pitch=5, chain="lowpass\tf=300")})[RATE // 2:RATE]
    alone = through(mixer, sound, {0: voice(pitch=5)})[RATE // 2:RATE]
    assert loudest(both, 0, 8000) < loudest(alone, 0, 8000) * 0.8


def test_a_chain_that_cant_be_made_changes_nothing(mixer):
    if not sprigcore.sound_filters_ready():
        pytest.skip("FFmpeg's filters aren't here")
    s = mixer.add_source(tracks=("stream",))
    mixer.set_filters(s, voice(pitch=3))
    with pytest.raises(sprigcore.NativeError):
        mixer.set_filters(s, voice(pitch=3, chain="no_such_filter\tx=1"))
    with pytest.raises(sprigcore.NativeError):
        mixer.set_filters(s, [(FILTER_GRAPH, 0, "")])
    assert mixer.filter_latency(s) == SHIFT_LATE


def test_it_goes_with_the_other_filters_and_odd_numbers_are_kept_in_range(mixer):
    sound = buzz(0.6)
    out = through(mixer, sound, {0: [(FILTER_GAIN, 0, (-6.0206,)), *voice(pitch=900, formant=-900, original=7)]})
    n = len(sound) // BLOCK * BLOCK
    assert np.allclose(out[4 * BLOCK:n], sound[4 * BLOCK - SHIFT_LATE:n - SHIFT_LATE] * 0.5, atol=1e-4)
    loud = through(mixer, sound, {0: voice(pitch=float("nan"), formant=float("inf"), original=float("nan"))})
    assert np.isfinite(loud).all()


def test_a_voice_with_a_wobble_starts_from_silence(mixer):
    """FFmpeg's vibrato reads its first 5 ms from memory it never cleared: a tick when the voice went on, and now and
    then a sample that isn't a number, which the filters after it kept (PC 2026-12-27: ten voices "spiked my mic")."""
    if not sprigcore.sound_filters_ready():
        pytest.skip("FFmpeg's filters aren't here")
    quiet = np.zeros((RATE, 2), np.float32)  # (long enough for an echo of the burst to come back)
    for _ in range(6):
        junk = [np.full(4096, np.nan, np.float32) for _ in range(40)]  # what a long run leaves in freed memory
        del junk
        m = sprigcore.SoundMixer(clocked=False)
        try:
            out = through(m, quiet, {0: voice(chain="vibrato\tf=1:d=0.6\naecho\t0.8:0.85:300|600:0.4|0.28\nlowpass\tf=2600")})
        finally:
            m.close()
        assert np.array_equal(out, np.zeros_like(out))


def test_a_sample_that_isnt_a_number_doesnt_stay_in_the_chain(mixer):
    if not sprigcore.sound_filters_ready():
        pytest.skip("FFmpeg's filters aren't here")
    sound = buzz(1.0)
    broken = sound.copy()
    broken[5 * BLOCK + 7] = np.nan
    out = through(mixer, broken, {0: voice(chain="lowpass\tf=3000\naecho\t0.8:0.6:40:0.4")})
    assert np.isfinite(out).all()
    assert out[RATE // 2:].std() > 0.5 * sound.std()  # ... and the voice is back


def test_a_voice_louder_than_it_came_is_rounded_off_not_cut_flat(mixer):
    if not sprigcore.sound_filters_ready():
        pytest.skip("FFmpeg's filters aren't here")
    sound = buzz(0.5)  # its tops at 0.4
    out = through(mixer, sound, {0: voice(chain="volume\t4")})
    assert 0.9 < np.abs(out).max() <= 0.95
    soft = through(sprigcore.SoundMixer(clocked=False), sound, {0: voice(chain="volume\t1.2")})
    n = len(sound) // BLOCK * BLOCK
    assert np.allclose(soft[2 * BLOCK:n], sound[2 * BLOCK:n] * 1.2, atol=1e-5)  # under the knee: untouched


def test_a_voice_that_starts_after_silence_rises_from_nothing(mixer):
    """Exact silence (a gate), then a low voice: the first puffs go from 5 ms to the voice's own period, and one
    found wider than when its turn was worked out began part of the way up."""
    sound = buzz(1.5, hz=90.0)
    sound[:RATE // 2] = 0.0
    sound[RATE // 2:RATE // 2 + 480] *= np.linspace(0, 1, 480, dtype=np.float32)[:, None]
    out = through(mixer, sound, {0: voice(pitch=-9, formant=-9)})[:, 0]
    jumps = np.abs(np.diff(out))
    assert jumps.max() < 0.12, jumps.max()


def test_a_wobble_in_the_middle_of_a_chain_sounds_as_it_did(mixer):
    """The vibrato runs as a part of its own; what is before and after it still does its work, in order."""
    if not sprigcore.sound_filters_ready():
        pytest.skip("FFmpeg's filters aren't here")
    sound = buzz(1.0)
    out = through(mixer, sound, {0: voice(chain="volume\t0.5\nvibrato\tf=5:d=0.5\nlowpass\tf=500")})
    late = out[RATE // 2:RATE // 2 + RATE // 4]
    assert 0.05 < late.std() / sound.std() < 0.5
    assert loudest(late, 100, 8000) < 0.6 * loudest(sound, 100, 8000)
    assert mixer.filter_latency(through.source) == 0
