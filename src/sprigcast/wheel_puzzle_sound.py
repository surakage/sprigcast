"""Lucky Leaf Wheel's sounds, all made here from tones and soft noise (no sound files, nothing licensed, nothing
borrowed from a TV show).

Each moment (a game starts, a peg ticks past the pointer, a letter is on the board, it isn't, Wilt, Nap, a toss-up
letter, a puzzle solved, the end) is a short stereo float32 sound at the mix rate, made once on a thread of its own as
the leaf comes (warm()), never on the window's or the mixer's thread. The wheel's ticking isn't one long sound: the
plugin plays "peg" at the very moments its pegs pass the pointer (peg_times), so the sound slows with the picture.
"""

from __future__ import annotations

import logging
import threading

import numpy as np

from sprigcast.core import opening
from sprigcast.word_bloom_sound import RATE, _hiss, _note, _stereo

log = logging.getLogger(__name__)

NAMES = ("start", "peg", "ding", "buzz", "wilt", "nap", "tick", "solve", "over")
LABELS = {"start": "Game Starts", "peg": "Wheel Ticks", "ding": "Letter on the Board", "buzz": "Letter Not There",
          "wilt": "Wilt", "nap": "Nap", "tick": "Toss-Up Letter", "solve": "Puzzle Solved", "over": "Game Over"}
CUES = {"start": "start", "ding": "ding", "buzz": "buzz", "wilt": "wilt", "nap": "nap", "tick": "tick",
        "solve": "solve", "over": "over"}  # a game cue -> its sound ("spin" is played peg by peg)

_LOCK = threading.Lock()
_SFX: dict[str, np.ndarray] = {}
_warming: list[threading.Thread] = []

G3, C4, E4, G4, A4, C5, D5, E5, G5, A5, C6, E6, G6 = (196.0, 261.63, 329.63, 392.0, 440.0, 523.25, 587.33, 659.25,
                                                      783.99, 880.0, 1046.5, 1318.5, 1568.0)


def make(name: str) -> np.ndarray:
    def room(seconds: float) -> np.ndarray:
        return np.zeros(int(seconds * RATE), np.float32)

    if name == "start":  # the lights come up: a rising run and a bright chord
        buf = room(1.6)
        for i, f in enumerate((C5, E5, G5, C6)):
            _note(buf, f, i * 0.09, 0.5, 0.17)
        for f in (E5, G5, C6, E6):
            _note(buf, f, 0.42, 1.1, 0.1, shape="keys")
    elif name == "peg":  # the leaf flicks past a brass peg: a tiny woody click with a bright edge
        buf = room(0.07)
        n = int(0.012 * RATE)
        buf[:n] += _hiss(n, 1800, 7000, 3) * np.linspace(1, 0, n).astype(np.float32) ** 2 * 0.5
        _note(buf, 640.0, 0.0, 0.05, 0.3, shape="round")
        _note(buf, 2400.0, 0.0, 0.02, 0.1)
    elif name == "ding":  # a letter turns over: a clear bell
        buf = room(0.9)
        _note(buf, E6, 0.0, 0.8, 0.22)
        _note(buf, G6, 0.0, 0.5, 0.08)
    elif name == "buzz":  # not in the puzzle: a soft low double thud (never a harsh buzzer)
        buf = room(0.6)
        _note(buf, 147.0, 0.0, 0.22, 0.3, shape="round")
        _note(buf, 139.0, 0.2, 0.3, 0.3, shape="round")
    elif name == "wilt":  # the points wilt away: notes sliding down, and leaves falling
        buf = room(1.5)
        for i, f in enumerate((G5, E5, C5, A4, G4, E4)):
            _note(buf, f, i * 0.13, 0.5, 0.15, shape="keys")
        n = int(1.1 * RATE)
        fall = _hiss(n, 700, 3000, 7) * np.sin(np.linspace(0, np.pi, n)).astype(np.float32) * 0.05
        buf[int(0.2 * RATE):int(0.2 * RATE) + n] += fall
    elif name == "nap":  # the wheel naps: a slow lullaby step down
        buf = room(1.4)
        _note(buf, E5, 0.0, 0.7, 0.15, shape="keys")
        _note(buf, C5, 0.35, 0.9, 0.15, shape="keys")
        _note(buf, G3, 0.35, 1.0, 0.1, shape="round")
    elif name == "tick":  # a toss-up letter turns: a small soft blip
        buf = room(0.25)
        _note(buf, A5, 0.0, 0.2, 0.14)
    elif name == "solve":  # solved: a happy run up, then a wide chord
        buf = room(2.2)
        for i, f in enumerate((C5, D5, E5, G5, C6, E6)):
            _note(buf, f, i * 0.075, 0.45, 0.17)
        for f in (C5, E5, G5, C6, E6):
            _note(buf, f, 0.55, 1.5, 0.1, shape="keys")
        _note(buf, C4, 0.55, 1.5, 0.14, shape="round")
    else:  # "over": the closing fanfare
        buf = room(2.6)
        for at, f in ((0.0, G4), (0.16, C5), (0.32, E5), (0.48, G5), (0.7, C6)):
            _note(buf, f, at, 0.5, 0.18)
        for f in (C5, E5, G5, C6, E6):
            _note(buf, f, 0.95, 1.6, 0.1, shape="keys")
        _note(buf, C4 / 2, 0.95, 1.6, 0.16, shape="round")
    return _stereo(buf)


def peg_times(start_at: float, turns: float, seconds: float, pegs: int) -> list[float]:
    """When each peg passes the pointer during a spin, in seconds from its start. The wheel starts at `start_at`
    (0..1 of a turn), goes `turns` round and eases out over `seconds` (1 - (1 - share) ** 3, as the picture does)."""
    first = np.floor(start_at * pegs) + 1
    last = np.floor((start_at + turns) * pegs)
    if last < first or turns <= 0:
        return []
    done = (np.arange(first, last + 1) / pegs - start_at) / turns  # the share of the way round at each peg
    share = 1.0 - np.cbrt(np.clip(1.0 - done, 0.0, 1.0))
    return [float(x) for x in share * seconds]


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
                    log.debug("wheel: sound %s not made", name, exc_info=True)

    with _LOCK:
        if any(t.is_alive() for t in _warming) or len(_SFX) == len(NAMES):
            return
        thread = threading.Thread(target=run, name="wheel-puzzle-sounds", daemon=True)
        _warming[:] = [thread]
        thread.start()


def wait(seconds: float = 20.0) -> None:
    opening.over()  # wanted now
    for thread in list(_warming):
        thread.join(seconds)
