"""The Sound Filters window's Before/After (user 2026-12-03, "do a test to verify it is accurate and works well"):
real tones from -54 dB to 0 dB go through the engine's own filters, and what comes out must land where the
window draws it, on the curve, at the dot, and on the After meter."""

from __future__ import annotations

import numpy as np
import pytest

from sprigcast.app.filters_dialog import curve_out
from sprigcast.audio import peek
from sprigcast.audio.mixer import BLOCK
from sprigcast.audio.preview import Preview, peak_db
from sprigcast.core.filters import AudioChain
from sprigcast.core.scene import Filter

LEVELS = range(-54, 1, 6)


def _tone(level_db: float, blocks: int, start: int = 0) -> list[np.ndarray]:
    out = []
    for b in range(blocks):
        t = (np.arange(BLOCK) + start + b * BLOCK) / 48000
        wave = (10 ** (level_db / 20) * np.sin(2 * np.pi * 440 * t)).astype(np.float32)
        out.append(np.stack([wave, wave], axis=1))
    return out


def _settled(kind: str, settings: dict, level_db: float) -> tuple[float, dict]:
    """The peak dB that comes out once a steady tone has gone through the filter for a second and a half."""
    chain = AudioChain([Filter(id="f", kind=kind, name=kind, settings=settings)])
    outs = [chain.process(block) for block in _tone(level_db, 70)]
    return peak_db(np.concatenate(outs[-10:])), chain.processors[0].settings


@pytest.mark.parametrize(("kind", "settings", "close"), [
    ("compressor", {"threshold_db": -18, "ratio": 4, "output_db": 0}, 0.1),
    ("compressor", {"threshold_db": -18.5, "ratio": 3, "output_db": 4}, 0.1),  # a half value and Output gain
    ("limiter", {"threshold_db": -6}, 0.1),
    ("noise_gate", {"open_db": -29.5, "close_db": -36}, 0.1),
    # FFmpeg's gate and upward compressor smooth what they listen to, so a steady tone sits a little off their
    # sharp-cornered curve: within 2 dB, where it was up to 16 dB off before they listened for peaks.
    ("expander", {"threshold_db": -40, "ratio": 2}, 2.0),
    ("upward_compressor", {"threshold_db": -30, "ratio": 2}, 2.0),
])
def test_what_comes_out_lands_on_the_drawn_curve(kind, settings, close):
    for level in LEVELS:
        got, used = _settled(kind, settings, level)
        want = curve_out(kind, used, level)
        if want < -60 and got < -60:  # both below the bottom of the window's box: shown the same
            continue
        assert got == pytest.approx(want, abs=close), f"{kind} {settings} at {level} dB in"


def test_the_dot_and_the_after_meter_agree_down_the_chain():
    """Gain -6 dB, then a compressor: the compressor's dot is drawn at the level that reaches it (6 dB down) and
    at the height its curve gives there, and that is what the After meter reads."""
    sid = "preview-test-accuracy"
    comp = {"threshold_db": -20, "ratio": 4, "output_db": 3, "attack_ms": 5, "release_ms": 60}
    preview = Preview(sid, [Filter(id="g", kind="gain", name="Gain", settings={"db": -6}),
                            Filter(id="c", kind="compressor", name="Compressor", settings=comp)], threaded=False)
    preview.start()
    try:
        for block in _tone(-3, 70):
            peek.hand(peek.WATCHERS[sid], block)
            preview.work()
        reaches = preview.level_into("c")
        before, after = preview.snapshot()[2][:2]
        assert before == pytest.approx(-3, abs=0.05)
        assert reaches == pytest.approx(-9, abs=0.05)
        dot = curve_out("compressor", comp, reaches)  # -20 + 11 / 4 + 3 = -14.25
        assert dot == pytest.approx(-14.25)
        assert after == pytest.approx(dot, abs=0.1)
    finally:
        preview.stop()
