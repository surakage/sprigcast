"""The engine's built-in sound filters (gain, noise gate, compressor, limiter, invert polarity, ducking) against
core/filters.py's: the same blocks out of both mixers, block by block. A chain with a filter only Python has, or a
sound a plugin listens to, stays in Python."""

from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pytest
from test_native_media import (
    player_lib,  # noqa: F401 (builds or finds the engine's media library)
)
from test_native_mixer_parity import Fake, both, same

from sprigcast import sprigcore
from sprigcast.audio.native_mixer import NativeMixer, engine_filters
from sprigcast.core.filters import SOUND_LEVELS, AudioChain


def chain(*filters):
    return AudioChain([SimpleNamespace(id=f"f{i}", kind=kind, enabled=True, settings=dict(settings))
                       for i, (kind, settings) in enumerate(filters)])


class Swell(Fake):
    """Loud, then nearly silent, then loud again: gates open and close, compressors pump."""

    def read_block(self, n):
        block = super().read_block(n)
        return block * np.float32((1.0, 0.002, 0.002, 0.002, 0.8, 0.0, 0.0, 0.0, 0.0, 1.0)[(self.n - 1) % 10])


def test_only_built_in_filters_go_to_the_engine(monkeypatch):
    monkeypatch.setattr(sprigcore, "sound_filters_ready", lambda: False)  # without FFmpeg's filters in the engine
    got = engine_filters(chain(("gain", {"db": 6}), ("limiter", {}), ("compressor", {}), ("invert_polarity", {}),
                               ("ducking", {"sound_id": "music"}), ("noise_gate", {})), {"music": 7})
    assert [k for k, _, _ in got] == [sprigcore.FILTER_GAIN, sprigcore.FILTER_LIMITER, sprigcore.FILTER_COMPRESSOR,
                                      sprigcore.FILTER_INVERT, sprigcore.FILTER_DUCKING, sprigcore.FILTER_NOISE_GATE]
    assert got[0][2] == (6.0,) and got[4][1] == 7
    assert engine_filters(chain(("gain", {}), ("low_cut", {})), {}) is None
    assert engine_filters(chain(("ducking", {"sound_id": "gone"})), {})[0][1] == 0


@pytest.mark.usefixtures("player_lib")
def test_filters_match_python():
    def sounds():
        mic = Swell("mic", 0.3, kind="audio_input", name="Mic", mono=True)
        mic.audio_chain = chain(("noise_gate", {"attack_ms": 5, "release_ms": 40, "hold_ms": 30}),
                                ("compressor", {"ratio": 4, "threshold_db": -20, "output_db": 3}), ("gain", {"db": 2}))
        music = Swell("music", 0.5, name="Music", gain=0.7)
        music.audio_chain = chain(("limiter", {"threshold_db": -9}), ("invert_polarity", {}))
        game = Fake("game", 0.2, name="Game", balance=0.3)
        game.audio_chain = chain(("ducking", {"sound_id": "mic", "threshold_db": -30, "attack_ms": 20,
                                              "hold_ms": 50, "release_ms": 80}))
        return [mic, music, game]

    def setup(mixer):
        mixer.followed = frozenset({"mic"})

    SOUND_LEVELS.clear()
    (py, _, _), (nat, _, _) = both(sounds, ("stream",), 40, setup=setup)
    SOUND_LEVELS.clear()
    assert len(py) == len(nat) == 40
    for a, b in zip(py, nat):
        same(a[0], b[0], tol=2e-6)
    assert np.max(np.abs(np.asarray(py))) > 0.01  # not silence matched against silence


@pytest.mark.usefixtures("player_lib")
def test_settings_change_keeps_the_filters_and_a_new_kind_goes_back_to_python():
    def sounds():
        mic = Swell("mic", 0.3, kind="audio_input", name="Mic")
        mic.audio_chain = chain(("gain", {"db": 0}))
        return [mic]

    def between(mixer, sources, i):
        mic = sources[0]
        if i == 5:
            mic.audio_chain.processors[0].settings = {"db": -12.0}
        if i == 10:
            mic.audio_chain = chain(("gain", {"db": -12}), ("low_cut", {}))

    (py, _, _), (nat, _, _) = both(sounds, ("stream",), 16, between=between)
    for a, b in zip(py, nat):
        same(a[0], b[0], tol=2e-6)


@pytest.mark.usefixtures("player_lib")
def test_engine_runs_the_chain_and_python_does_not():
    mixer = NativeMixer(lambda levels: None, clocked=False)
    try:
        mic = Fake("mic", 0.3, kind="audio_input", name="Mic")
        mic.audio_chain = chain(("gain", {"db": -6}))
        mic.audio_chain.process = lambda block: pytest.fail("Python ran the engine's filters")
        mixer.set_sources([mic])
        for _ in range(3):
            mixer.tick()
        sound = next(iter(mixer._known.values()))
        assert sound.filters == ((sprigcore.FILTER_GAIN, 0, (-6.0,)),)
    finally:
        mixer._engine.close()


def test_a_fully_open_gate_stays_open_without_fluttering():
    from sprigcast.core.filters import NoiseGate, settings_for

    gate = NoiseGate(settings_for("noise_gate", {"attack_ms": 1}))
    loud = np.full((1024, 2), 0.5, np.float32)
    gate.process(loud)
    out = gate.process(loud)
    assert gate.level == 1.0 and np.all(out == loud)  # it used to dip by a release step every other chunk


@pytest.mark.usefixtures("player_lib")
@pytest.mark.usefixtures("player_lib")
def test_ffmpeg_filters_run_in_the_engine_and_match_python(monkeypatch):
    """Equalizer, low cut, RNNoise...: FFmpeg filter chains run in the engine's mixer too (PC 2026-11-21: a mic with
    one of these was pulled through Python every block and ran dry on a busy PC). The same sound out as Python's."""
    sprigcore.sound_filters_ready.cache_clear()
    if not sprigcore.sound_filters_ready():
        pytest.skip("PyAV's libavfilter isn't here")
    got = engine_filters(chain(("gain", {"db": 2}), ("eq3", {"low_db": 6, "high_db": -4}), ("low_cut", {})), {})
    assert [k for k, _, _ in got] == [sprigcore.FILTER_GAIN, sprigcore.FILTER_GRAPH, sprigcore.FILTER_GRAPH]
    assert got[1][2].startswith("bass\tg=6.00:f=250\nequalizer\t") and got[2][2] == "highpass\tf=100:p=2"

    def sounds():
        mic = Swell("mic", 0.3, kind="audio_input", name="Mic")
        mic.audio_chain = chain(("eq3", {"low_db": 6, "mid_db": -3, "high_db": 4}), ("low_cut", {"hz": 120}),
                                ("gain", {"db": -2}), ("de_esser", {}))
        return [mic]

    SOUND_LEVELS.clear()
    (py, _, _), (nat, _, _) = both(sounds, ("stream",), 30)
    SOUND_LEVELS.clear()
    assert len(py) == len(nat) == 30
    for a, b in zip(py, nat):
        same(a[0], b[0], tol=1e-5)
    assert np.max(np.abs(np.asarray(py))) > 0.01


@pytest.mark.usefixtures("player_lib")
def test_an_expander_runs_in_the_engine_and_matches_python():
    """The user's mic was the only sound Python captured, for its Expander alone (2026-11-21)."""
    sprigcore.sound_filters_ready.cache_clear()
    if not sprigcore.sound_filters_ready():
        pytest.skip("PyAV's libavfilter isn't here")
    from sprigcast.audio.native_mixer import _python_only

    settings = {"ratio": 3.0, "threshold_db": -30.0, "attack_ms": 10, "release_ms": 80}
    got = engine_filters(chain(("expander", settings)), {})
    assert [k for k, _, _ in got] == [sprigcore.FILTER_GRAPH] and got[0][2].startswith("agate\tmode=downward")

    def sounds():
        mic = Swell("mic", 0.3, kind="audio_input", name="Mic")
        mic.audio_chain = chain(("expander", settings))
        return [mic]

    assert _python_only(sounds()[0]) == ["unknown"]  # nothing left that only Python runs
    SOUND_LEVELS.clear()
    (py, _, _), (nat, _, _) = both(sounds, ("stream",), 30)
    SOUND_LEVELS.clear()
    for a, b in zip(py, nat):
        same(a[0], b[0], tol=1e-5)
    assert np.max(np.abs(np.asarray(py))) > 0.01


class OneChannel(Swell):
    """A microphone of one channel: two alike sides, until block `parts` (never: None)."""

    parts = None

    def read_block(self, n):
        block = super().read_block(n)
        if self.parts is None or self.n <= self.parts:
            block[:, 1] = block[:, 0]
        return block


@pytest.mark.usefixtures("player_lib")
@pytest.mark.parametrize("kind, settings, parts", [
    ("noise_suppression", {}, None), ("noise_suppression", {"method": "rnnoise"}, None), ("low_cut", {"hz": 120}, None),
    ("eq3", {"low_db": 6, "mid_db": -3, "high_db": 4}, None), ("expander", {"threshold_db": -30.0}, None),
    ("upward_compressor", {}, None), ("de_esser", {}, None),
    ("eq3", {"low_db": 6, "mid_db": -3, "high_db": 4}, 20), ("low_cut", {"hz": 120}, 20), ("de_esser", {}, 20)])
def test_a_one_channel_mic_sounds_the_same_with_its_filters_run_once(kind, settings, parts):
    """The engine runs such a chain on one side and copies it (mixer.cpp one_side_does); Python runs both. Then a
    sound whose sides part after 20 blocks: the chain goes on for both with nothing lost or repeated."""
    from sprigcast.core.filters import rnnoise_model

    sprigcore.sound_filters_ready.cache_clear()
    if not sprigcore.sound_filters_ready() or settings.get("method") and not rnnoise_model():
        pytest.skip("FFmpeg's filters aren't here")

    def sounds():
        mic = OneChannel("mic", 0.3, kind="audio_input", name="Mic")
        mic.parts = parts
        mic.audio_chain = chain((kind, settings))
        return [mic]

    SOUND_LEVELS.clear()
    (py, _, _), (nat, _, _) = both(sounds, ("stream",), 40)
    SOUND_LEVELS.clear()
    for a, b in zip(py, nat, strict=True):
        same(a, b, tol=1e-5)
    assert np.max(np.abs(np.asarray(py))) > 0.01
    apart = np.asarray([np.max(np.abs(b[..., 0] - b[..., 1])) for b in nat])
    assert (apart[-10:].max() > 0.001) == (parts is not None)


@pytest.mark.usefixtures("player_lib")
def test_rnnoise_runs_in_the_engine():
    from sprigcast.core.filters import rnnoise_model

    sprigcore.sound_filters_ready.cache_clear()
    if not sprigcore.sound_filters_ready() or not rnnoise_model():
        pytest.skip("no RNNoise here")
    mixer = NativeMixer(lambda levels: None, clocked=False)
    try:
        mic = Fake("mic", 0.3, kind="audio_input", name="Mic")
        mic.audio_chain = chain(("noise_suppression", {"method": "rnnoise", "mix": 100}))
        mic.audio_chain.process = lambda block: pytest.fail("Python ran RNNoise")
        mixer.set_sources([mic])
        for _ in range(5):
            mixer.tick()
        sound = next(iter(mixer._known.values()))
        assert sound.filters[0][0] == sprigcore.FILTER_GRAPH and "arnndn\tm='" in sound.filters[0][2]
    finally:
        mixer._engine.close()


def test_the_rnnoise_model_is_looked_up_once(monkeypatch):
    """The sound thread asks for it: the file check (slow on a busy hard drive) runs only the first time."""
    from importlib import resources

    from sprigcast.core import filters

    filters.rnnoise_model.cache_clear()
    looks = []
    real = resources.files

    def files(package):
        looks.append(package)
        return real(package)

    monkeypatch.setattr(resources, "files", files)
    first = filters.rnnoise_model()
    assert filters.rnnoise_model() == first
    assert len(looks) <= 1
    filters.rnnoise_model.cache_clear()
