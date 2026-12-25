"""Pond Cast's sound effects (no Qt): each made from plain waves and noise the first time it is heard, kept as one
array for both ears, and let go again when the pond has been quiet for a while. Nothing is shipped as a sound file.

User 2026-12-24: "did u add sound effects".

    sfx("plop") -> float32 array (samples, 2) at the mixer's rate

Names: cast (the rod's whoosh and the reel paying out), plop (the lure lands), nibble, bite (a splash and a two-note
alert), reel (half a second of ratchet clicks, played again and again through a fight), splash (a fish comes out),
catch / rare / legend (the jingle for a catch, by rarity), thud (a boot or a tin), snap (the line breaks), away (it got
off), jump (a fish jumping on a quiet pond).
"""

from __future__ import annotations

import contextlib

import numpy as np

RATE = 48000  # the mixer's; set from sources.audio the first time a sound is made
NAMES = ("cast", "plop", "nibble", "bite", "reel", "splash", "catch", "rare", "legend", "thud", "snap", "away", "jump")
_SFX: dict[str, np.ndarray] = {}


def _t(seconds: float) -> np.ndarray:
    return np.arange(int(RATE * seconds), dtype=np.float32) / RATE


def _noise(rnd, n: int, smooth: int = 1) -> np.ndarray:
    noise = rnd.standard_normal(n).astype(np.float32)
    if smooth > 1:  # a running mean: the wider, the duller and wetter it sounds
        noise = np.convolve(noise, np.ones(smooth, dtype=np.float32) / smooth, mode="same")
        noise /= float(np.max(np.abs(noise))) or 1.0
    return noise


def _sweep(t: np.ndarray, first: float, last: float) -> np.ndarray:
    """A tone gliding from `first` to `last` Hz over the length of t."""
    hz = first + (last - first) * (t / (float(t[-1]) or 1.0))
    return np.sin(2 * np.pi * np.cumsum(hz) / RATE).astype(np.float32)


def _bell(hz: float, seconds: float, ring: float = 6.0) -> np.ndarray:
    t = _t(seconds)
    return ((np.sin(2 * np.pi * hz * t) + 0.35 * np.sin(2 * np.pi * hz * 2.0 * t) + 0.12 * np.sin(2 * np.pi * hz * 3.01 * t))
            * np.exp(-t * ring) * np.minimum(1.0, t / 0.004)).astype(np.float32)


def _lay(parts: list[tuple[float, np.ndarray, float]]) -> np.ndarray:
    """Sounds laid on one strip: (starts at this many seconds, the sound, how loud)."""
    long = max(int(at * RATE) + len(sound) for at, sound, _gain in parts)
    out = np.zeros(long, dtype=np.float32)
    for at, sound, gain in parts:
        first = int(at * RATE)
        out[first:first + len(sound)] += sound * gain
    return out


def _plop(rnd, size: float = 1.0) -> np.ndarray:
    t = _t(0.16 * size)
    drop = _sweep(t, 620 / size, 150 / size) * np.exp(-t * 26 / size)
    wet = _noise(rnd, len(t), 10) * np.exp(-t * 40) * 0.5
    blips = [(0.07 * size + 0.035 * i, _sweep(_t(0.03), 900 + 260 * i, 1500 + 260 * i) * np.exp(-_t(0.03) * 90), 0.22)
             for i in range(3)]
    return _lay([(0.0, drop + wet, 1.0), *blips])


def _splash(rnd, seconds: float, body: float) -> np.ndarray:
    t = _t(seconds)
    spray = _noise(rnd, len(t), 5) * np.exp(-t * (5.0 / seconds)) * np.minimum(1.0, t / 0.012)
    fizz = _noise(rnd, len(t), 2) * np.exp(-t * (9.0 / seconds)) * 0.35
    thump = np.sin(2 * np.pi * 85 * t * (1 - 0.6 * t / seconds)) * np.exp(-t * 16) * body
    return (spray * 0.8 + fizz + thump).astype(np.float32)


def _make(name: str, rnd) -> np.ndarray:
    if name == "cast":  # the rod cuts the air, then line whirrs off the reel
        t = _t(0.42)
        air = _noise(rnd, len(t), 18) * np.sin(np.pi * t / 0.42) ** 2 * (0.6 + 0.4 * _sweep(t, 3, 9))
        w = _t(0.55)
        clicks = (np.sin(2 * np.pi * np.cumsum(120 - 70 * w / 0.55) / RATE) > 0.92).astype(np.float32)
        whirr = np.convolve(clicks, _noise(rnd, 60) * np.exp(-np.arange(60) / 14), mode="same") * np.exp(-w * 3.5)
        return _lay([(0.0, air, 1.0), (0.22, whirr.astype(np.float32), 0.22)])
    if name == "plop":
        return _plop(rnd)
    if name == "nibble":
        return _lay([(0.0, _plop(rnd, 0.55), 0.5), (0.11, _plop(rnd, 0.5), 0.4)])
    if name == "bite":
        return _lay([(0.0, _splash(rnd, 0.4, 0.5), 0.8), (0.03, _bell(880, 0.22, 12), 0.45), (0.14, _bell(1320, 0.3, 10), 0.5)])
    if name == "reel":  # a ratchet: sharp little clicks, a touch uneven, like a hand on the handle
        out = np.zeros(int(RATE * 0.5), dtype=np.float32)
        n = np.arange(int(RATE * 0.009), dtype=np.float32)  # a small wooden click, not a hiss
        tick = ((np.sin(n * 2 * np.pi * 1700 / RATE) + 0.5 * np.sin(n * 2 * np.pi * 2900 / RATE))
                * np.exp(-n / (RATE * 0.0016)) * np.minimum(1.0, n / 6)).astype(np.float32)
        at = 0.0
        while at < 0.5 - 0.004:
            first = int(at * RATE)
            part = tick[:len(out) - first]
            out[first:first + len(part)] += part * (0.7 + 0.3 * rnd.random())
            at += 1 / 20 * (0.85 + 0.3 * rnd.random())
        return out
    if name == "splash":
        return _splash(rnd, 0.7, 0.8)
    if name == "jump":
        return _lay([(0.0, _splash(rnd, 0.28, 0.2), 0.45), (0.95, _plop(rnd, 0.9), 0.5)])
    if name == "thud":
        t = _t(0.3)
        return (np.sin(2 * np.pi * 110 * t * (1 - t)) * np.exp(-t * 16) + _noise(rnd, len(t), 8) * np.exp(-t * 30) * 0.3).astype(np.float32)
    if name == "snap":  # the line parts with a crack and a dying twang
        t = _t(0.32)
        twang = _sweep(t, 420, 110) * np.exp(-t * 11) * (1 + 0.5 * np.sin(2 * np.pi * 31 * t))
        crack = _noise(rnd, len(t)) * np.exp(-t * 160)
        return (twang * 0.8 + crack).astype(np.float32)
    if name == "away":
        return _lay([(0.0, _bell(330, 0.3, 7), 0.6), (0.2, _bell(262, 0.5, 5), 0.6)])
    notes = {"catch": ((523, 0.0), (659, 0.09), (784, 0.18)),
             "rare": ((523, 0.0), (659, 0.08), (784, 0.16), (1047, 0.24), (1319, 0.36)),
             "legend": ((392, 0.0), (523, 0.12), (659, 0.24), (784, 0.36), (1047, 0.5), (784, 0.5), (1319, 0.5),
                        (1568, 0.74), (1047, 0.74))}[name]
    long = {"catch": 0.45, "rare": 0.7, "legend": 1.1}[name]
    return _lay([(at, _bell(hz, long, 5.0 if name != "catch" else 7.0), 0.5) for hz, at in notes])


def sfx(name: str) -> np.ndarray:
    """The sound called `name`, as the mixer takes it: two columns that are the same memory."""
    global RATE
    found = _SFX.get(name)
    if found is not None:
        return found
    with contextlib.suppress(Exception):  # no sound parts in this build: keep the usual rate
        from sprigcast.sources.audio import SAMPLE_RATE

        RATE = int(SAMPLE_RATE)
    mono = np.asarray(_make(name, np.random.default_rng(11 + NAMES.index(name))), np.float32)
    top = float(np.max(np.abs(mono))) or 1.0
    mono = (np.tanh(mono / top * 1.4) / np.tanh(1.4) * 0.8).astype(np.float32)  # full, and never breaking up
    fade = min(len(mono), int(RATE * 0.006))
    mono[-fade:] *= np.linspace(1.0, 0.0, fade, dtype=np.float32)  # no click where it ends
    mono = np.ascontiguousarray(mono)
    _SFX[name] = np.broadcast_to(mono[:, None], (len(mono), 2))
    return _SFX[name]


def rest() -> None:
    """Lets go of every sound made (made again, quickly, the next time one is heard)."""
    _SFX.clear()
