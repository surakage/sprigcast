"""Canopy Quiz's sounds, all made here from tones and soft noise (no sound files, nothing licensed, nothing borrowed
from a TV show).

Each moment (a tile picked, answers open, a last-seconds tick, somebody got it, nobody did, a new round, the end) is a
short stereo float32 sound at the mix rate, made once on a thread of its own as the leaf comes (warm()), never on the
window's or the mixer's thread. Together they are well under a second of work and about 1 MB.
"""

from __future__ import annotations

import logging
import threading

import numpy as np

from sprigcast.core import opening
from sprigcast.word_bloom_sound import RATE, _hiss, _note, _stereo

log = logging.getLogger(__name__)

NAMES = ("pick", "open", "tick", "right", "nobody", "round", "over", "acorn", "final", "buzz", "wrong")
LABELS = {"pick": "Tile Picked", "open": "Answers Open", "tick": "Last 5 Seconds", "right": "Somebody Got It",
          "nobody": "Nobody Got It", "round": "New Round", "over": "Game Over", "acorn": "Golden Acorn",
          "final": "Final Bloom", "buzz": "Buzzed In", "wrong": "Wrong Answer"}

_LOCK = threading.Lock()
_SFX: dict[str, np.ndarray] = {}
_warming: list[threading.Thread] = []

C4, E4, G4, A4, C5, D5, E5, F5, G5, A5, B5, C6, E6 = (261.63, 329.63, 392.0, 440.0, 523.25, 587.33, 659.25, 698.46,
                                                      783.99, 880.0, 987.77, 1046.5, 1318.5)


def make(name: str) -> np.ndarray:
    def room(seconds: float) -> np.ndarray:
        return np.zeros(int(seconds * RATE), np.float32)

    if name == "pick":  # a leafy swish and a wooden knock: the tile turns over
        buf = room(0.5)
        n = int(0.22 * RATE)
        buf[:n] += _hiss(n, 900, 5000, 11) * np.sin(np.linspace(0, np.pi, n)).astype(np.float32) * 0.07
        _note(buf, 196.0, 0.16, 0.16, 0.22, shape="round")
        _note(buf, G5, 0.17, 0.2, 0.08)
    elif name == "open":  # the green light: a bright two-note chime up
        buf = room(0.8)
        _note(buf, G5, 0.0, 0.35, 0.2)
        _note(buf, C6, 0.1, 0.6, 0.2)
    elif name == "tick":  # a soft wooden tick
        buf = room(0.12)
        _note(buf, 1200.0, 0.0, 0.04, 0.08)
        _note(buf, 300.0, 0.0, 0.08, 0.12, shape="round")
    elif name == "right":  # a warm run up and a chord
        buf = room(1.2)
        for i, f in enumerate((C5, E5, G5)):
            _note(buf, f, i * 0.07, 0.5, 0.17)
        for f in (C5, E5, G5, C6):
            _note(buf, f, 0.24, 0.9, 0.1, shape="keys")
    elif name == "nobody":  # time's up and nobody had it: two soft notes down
        buf = room(0.9)
        _note(buf, E5, 0.0, 0.35, 0.15, shape="keys")
        _note(buf, A4, 0.18, 0.65, 0.15, shape="keys")
    elif name == "round":  # a new round: low and wide, then three steps up
        buf = room(1.5)
        _note(buf, C4 / 2, 0.0, 1.2, 0.22, shape="round")
        _note(buf, G4 / 2, 0.0, 1.2, 0.14, shape="round")
        for at, f in ((0.25, C5), (0.42, E5), (0.6, G5), (0.78, C6)):
            _note(buf, f, at, 0.6, 0.15)
    elif name == "acorn":  # a Golden Acorn: a sparkling run down and back up, bell-like
        buf = room(1.4)
        for i, f in enumerate((C6, G5, E5, C5, E5, G5, C6, E6)):
            _note(buf, f, i * 0.07, 0.45, 0.13, shape="keys")
        _note(buf, C4, 0.0, 1.1, 0.12, shape="round")
    elif name == "final":  # Final Bloom: slow, low and wide, two long chords
        buf = room(2.0)
        for f in (C4 / 2, G4 / 2):
            _note(buf, f, 0.0, 1.9, 0.16, shape="round")
        for f in (C5, E5, G5):
            _note(buf, f, 0.1, 0.9, 0.09, shape="keys")
        for f in (D5, F5, A5):
            _note(buf, f, 0.8, 1.15, 0.09, shape="keys")
    elif name == "buzz":  # Contestants: someone buzzed in, a bright woody double knock
        buf = room(0.45)
        _note(buf, 220.0, 0.0, 0.12, 0.2, shape="round")
        _note(buf, A5, 0.0, 0.16, 0.12)
        _note(buf, E6, 0.08, 0.3, 0.1)
    elif name == "wrong":  # a contestant's wrong answer: one low, soft thud and a falling note
        buf = room(0.6)
        _note(buf, 147.0, 0.0, 0.3, 0.2, shape="round")
        _note(buf, E4, 0.05, 0.45, 0.1, shape="keys")
    else:  # "over": a little fanfare
        buf = room(2.0)
        for at, f in ((0.0, C5), (0.13, E5), (0.26, G5), (0.42, C6)):
            _note(buf, f, at, 0.45, 0.19)
        for f in (C5, E5, G5, C6, E6):
            _note(buf, f, 0.6, 1.3, 0.11, shape="keys")
    return _stereo(buf)


def sfx(name: str) -> np.ndarray | None:
    """A moment's sound, or None while it isn't made yet."""
    return _SFX.get(name)


def warm() -> None:
    """Make the sounds once, on a thread of their own."""
    def run() -> None:
        opening.wait()  # (no round starts while SprigCast opens)
        for name in NAMES:
            if name not in _SFX:
                try:
                    _SFX[name] = make(name)
                except Exception:
                    log.debug("canopy quiz: sound %s not made", name, exc_info=True)

    with _LOCK:
        if any(t.is_alive() for t in _warming) or len(_SFX) == len(NAMES):
            return
        thread = threading.Thread(target=run, name="canopy-quiz-sounds", daemon=True)
        _warming[:] = [thread]
        thread.start()


def wait(seconds: float = 20.0) -> None:
    opening.over()  # wanted now
    for thread in list(_warming):
        thread.join(seconds)
