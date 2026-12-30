"""M1: Music Mode on a sound keeps it stereo, skips the speech filters and never leads ducking."""

from types import SimpleNamespace

import numpy as np

from sprigcast.audio import mixer
from sprigcast.core.filters import MUSIC_SKIPS, music_filters


def _src(**settings):
    return SimpleNamespace(id="guitar", kind="audio_input", settings=settings)


def test_music_mode_stays_stereo_and_isnt_a_voice():
    assert mixer.is_voice(_src()) and not mixer.is_voice(_src(music_mode=True))
    assert mixer.is_mono(_src(mono=True)) and not mixer.is_mono(_src(mono=True, music_mode=True))
    from tests.plain_mixer import shape

    block = np.array([[1.0, 0.0]] * 4, np.float32)
    kept = shape(block, {"mono": True, "music_mode": True}, {}, "guitar")
    assert np.allclose(kept, block)
    assert np.allclose(shape(block, {"mono": True}, {}, "guitar"), 0.5)


def test_speech_filters_are_skipped():
    kinds = ["gain", "noise_suppression", "noise_gate", "compressor", "ducking", "eq3", "limiter"]
    filters = [SimpleNamespace(kind=k) for k in kinds]
    assert [f.kind for f in music_filters(filters, True)] == ["gain", "compressor", "eq3", "limiter"]
    assert music_filters(filters, False) == filters
    assert "noise_suppression" in MUSIC_SKIPS and "compressor" not in MUSIC_SKIPS


def test_music_mode_is_the_switch_and_not_the_name():
    """Two functions were both called is_music and the later one won: recordings got 320 kbps sound for a sound
    named "Music", never for one in Music Mode (engine scan, 2026-12-23)."""
    from types import SimpleNamespace

    from sprigcast.audio.mixer import is_music, is_music_mode

    guitar = SimpleNamespace(kind="audio_input", name="Guitar", settings={"music_mode": True})
    playlist = SimpleNamespace(kind="audio_output", name="Spotify", settings={})
    assert is_music_mode(guitar) and not is_music_mode(playlist)
    assert is_music(playlist) and not is_music(guitar)  # a playlist's copyright (VOD), not how a sound is kept
