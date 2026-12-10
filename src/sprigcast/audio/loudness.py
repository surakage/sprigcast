"""Loudness in LUFS (ITU-R BS.1770 / EBU R128), with a target (P3, user 2026-12-09): "Podcast -16" or "YouTube -14".

Light by design: the mixer's stream track is tapped only while something shows the meter (attach/detach), and the
K-weighting is applied in the frequency domain once per 100 ms piece (one small FFT per channel), not sample by
sample in Python. Readings: momentary (400 ms), short-term (3 s) and integrated (since reset, gated as R128 says:
-70 LUFS absolute, then 10 LU under the ungated level).
"""

from __future__ import annotations

import math
import threading
from collections import deque

import numpy as np

RATE = 48_000
PIECE = RATE // 10  # 100 ms
TARGETS = {"podcast": -16.0, "youtube": -14.0}
TARGET_NAMES = {"podcast": "Podcast", "youtube": "YouTube"}
ABSOLUTE_GATE = -70.0
RELATIVE_GATE = 10.0
NEAR_LU = 1.0  # within this of the target: on target
MAX_BLOCKS = 6 * 3600 * 10  # 6 hours of 100 ms pieces kept for the integrated reading (~2 MB)

# The K-weighting filter's two stages at 48 kHz (BS.1770-4): a high shelf, then a high pass.
_SHELF = ([1.53512485958697, -2.69169618940638, 1.19839281085285], [1.0, -1.69065929318241, 0.73248077421585])
_HIGH_PASS = ([1.0, -2.0, 1.0], [1.0, -1.99004745483398, 0.99007225036621])


def _gain_squared(b, a, freqs: np.ndarray) -> np.ndarray:
    z = np.exp(-1j * 2 * np.pi * freqs / RATE)
    num = b[0] + b[1] * z + b[2] * z * z
    den = a[0] + a[1] * z + a[2] * z * z
    return np.abs(num / den) ** 2


_FREQS = np.fft.rfftfreq(PIECE, 1 / RATE)
_K2 = _gain_squared(*_SHELF, _FREQS) * _gain_squared(*_HIGH_PASS, _FREQS)
# Parseval for a real FFT: every bin but DC and Nyquist stands for two
_BIN_WEIGHT = np.full(len(_FREQS), 2.0)
_BIN_WEIGHT[0] = 1.0
_BIN_WEIGHT[-1] = 1.0
_K2W = _K2 * _BIN_WEIGHT / (PIECE * PIECE)


def _lufs(power: float) -> float:
    return -0.691 + 10 * math.log10(power) if power > 0 else float("-inf")


def piece_power(piece: np.ndarray) -> float:
    """K-weighted mean square of a 100 ms (PIECE, 2) piece, summed over the two channels."""
    spectrum = np.fft.rfft(piece, axis=0)
    return float(np.sum((spectrum.real ** 2 + spectrum.imag ** 2) * _K2W[:, None]))


class LoudnessMeter:
    """Fed the mixer's stream sound (float32 (n, 2) at 48 kHz) by a tap; read from the window's thread."""

    def __init__(self):
        self._lock = threading.Lock()
        self._held = np.zeros((0, 2), np.float32)
        self._pieces: deque[float] = deque(maxlen=30)  # the last 3 s, for momentary and short-term
        self._blocks: deque[float] = deque(maxlen=MAX_BLOCKS)  # every 400 ms block's power, for integrated
        self._mixer = None

    def feed(self, block) -> None:
        if isinstance(block, tuple):
            block = block[0]
        data = np.asarray(block, np.float32).reshape(-1, 2)
        with self._lock:
            held = np.concatenate([self._held, data]) if len(self._held) else data
            while len(held) >= PIECE:
                self._pieces.append(piece_power(held[:PIECE]))
                held = held[PIECE:]
                if len(self._pieces) >= 4:  # a 400 ms block every 100 ms (75% overlap)
                    self._blocks.append(sum(list(self._pieces)[-4:]) / 4)
            self._held = held.copy()

    def momentary(self) -> float:
        with self._lock:
            last = list(self._pieces)[-4:]
        return _lufs(sum(last) / 4) if len(last) == 4 else float("-inf")

    def short_term(self) -> float:
        with self._lock:
            last = list(self._pieces)
        return _lufs(sum(last) / len(last)) if len(last) == 30 else float("-inf")

    def integrated(self) -> float:
        with self._lock:
            blocks = np.fromiter(self._blocks, float)
        if not len(blocks):
            return float("-inf")
        loud = blocks[blocks > 10 ** ((ABSOLUTE_GATE + 0.691) / 10)]
        if not len(loud):
            return float("-inf")
        gate = _lufs(float(loud.mean())) - RELATIVE_GATE
        kept = loud[loud > 10 ** ((gate + 0.691) / 10)]
        return _lufs(float(kept.mean())) if len(kept) else float("-inf")

    def reset(self) -> None:
        with self._lock:
            self._held = np.zeros((0, 2), np.float32)
            self._pieces.clear()
            self._blocks.clear()

    def attach(self, mixer, track: str = "stream") -> None:
        """Start listening (only while the meter shows)."""
        if self._mixer is None:
            self._mixer = mixer
            mixer.add_tap(self.feed, (track,))

    def detach(self) -> None:
        if self._mixer is not None:
            self._mixer.remove_tap(self.feed)
            self._mixer = None


def target_note(reading: float, target: str = "youtube") -> tuple[str, str]:
    """(level, words) for a reading against a target: ("good", "On target for YouTube (-14 LUFS)"), ("warning",
    "3.2 LU quieter than YouTube's -14 LUFS: turn the mic or the master up"). ("idle", ...) with nothing heard."""
    goal = TARGETS.get(target, TARGETS["youtube"])
    name = TARGET_NAMES.get(target, "YouTube")
    if not math.isfinite(reading):
        return "idle", "Nothing heard yet"
    off = reading - goal
    if abs(off) <= NEAR_LU:
        return "good", f"On target for {name} ({goal:g} LUFS)"
    if off < 0:
        return "warning", f"{-off:.1f} LU quieter than {name}'s {goal:g} LUFS: turn the mic or the master up"
    return "warning", f"{off:.1f} LU louder than {name}'s {goal:g} LUFS: turn the master down"
