"""Word Bloom's sounds and its music, all made here from tones and soft noise (no sound files, nothing licensed).

The moments (a find, the golden word, the bloom word, a bud opening, a last-seconds tick, a pass ...) are short
stereo float32 sounds at the mix rate, made once on a thread of their own as the leaf comes. The music is one slow
lofi loop (soft keys over four chords, a round bass, brushed drums, a little record crackle) that joins its own
start without a seam: every note that runs past the end carries on from the beginning, and the filter wraps round
too. It's kept small (mono, half the mix rate, 16-bit: about 1.5 MB) and doubled up as it plays.
"""

from __future__ import annotations

import logging
import threading

import numpy as np

from sprigcast.core import opening

log = logging.getLogger(__name__)

RATE = 48_000  # the mix rate (sources.audio.SAMPLE_RATE; said here so this needs no Qt or devices to test)
MUSIC_RATE = RATE // 2
BARS = 8
# The tracks: (name, beats a minute, two bars each of (chord notes, bass note), a melody note and its beat for each
# bar, how late the off-beats sit, how bright the top end is).
TRACKS = (
    ("Petal Rain", 72, (((53, 57, 60, 64), 41), ((52, 55, 59, 62), 40), ((50, 53, 57, 64), 38), ((48, 52, 55, 59), 36)),
     ((72, 0.0), (69, 2.5), (67, 0.0), (64, 3.0), (65, 0.5), (69, 2.0), (67, 1.0), (64, 2.5)), 0.16, 3400.0),
    ("Night Garden", 64, (((57, 60, 64, 67), 45), ((53, 57, 60, 64), 41), ((50, 53, 57, 60), 38), ((52, 56, 59, 62), 40)),
     ((76, 1.0), (72, 3.0), (72, 0.5), (69, 2.5), (69, 1.0), (65, 3.0), (68, 0.5), (71, 2.0)), 0.2, 2600.0),
    ("Slow Sunday", 80, (((55, 59, 62, 66), 43), ((52, 55, 59, 62), 40), ((48, 52, 55, 59), 36), ((50, 54, 57, 60), 38)),
     ((74, 0.0), (71, 1.5), (71, 0.0), (67, 2.0), (67, 0.5), (64, 2.5), (66, 0.0), (69, 1.5)), 0.12, 4000.0),
)
BPM = TRACKS[0][1]
ROTATE_LOOPS = 4  # with Rotate, each track plays round this many times before the next
NAMES = ("find", "golden", "bloom", "bud", "tick", "pass", "fail", "miss", "bonus", "streak", "boss", "level")

_LOCK = threading.Lock()
_SFX: dict[str, np.ndarray] = {}
_MUSIC: dict[int, np.ndarray] = {}
_warming: list[threading.Thread] = []


def _note(buf: np.ndarray, freq: float, at: float, dur: float, vol: float = 0.2, rate: int = RATE,
          shape: str = "bell", wrap: bool = False) -> None:
    """One soft note added into `buf` (mono). "bell": a sine with a quiet octave and a quick fade; "keys": an
    electric piano (a little of the second and third partials, a slow fade); "round": a plain sine (bass).
    With `wrap`, a note that runs past the end carries on at the start (a loop)."""
    n = int(dur * rate)
    if n <= 0:
        return
    t = np.arange(n, dtype=np.float32) / rate
    turn = 2 * np.pi * freq * t
    if shape == "keys":
        wave = np.sin(turn) + 0.32 * np.sin(2 * turn) * np.exp(-t * 6) + 0.1 * np.sin(3 * turn) * np.exp(-t * 9)
        env = np.minimum(1.0, t / 0.008) * np.exp(-t / (dur * 0.42))
    elif shape == "round":
        wave = np.sin(turn) + 0.18 * np.sin(2 * turn)
        env = np.minimum(1.0, t / 0.015) * np.exp(-t / (dur * 0.5))
    else:
        wave = np.sin(turn) + 0.25 * np.sin(2 * turn) * np.exp(-t * 10)
        env = np.minimum(1.0, t / 0.005) * np.exp(-t / (dur * 0.3))
    env = env * np.minimum(1.0, (dur - t) / 0.02)  # no click where it stops
    _add(buf, (wave * env * vol).astype(np.float32), int(at * rate), wrap)


def _add(buf: np.ndarray, part: np.ndarray, start: int, wrap: bool = False) -> None:
    size = len(buf)
    if wrap:
        at = np.arange(start, start + len(part)) % size
        np.add.at(buf, at, part)
        return
    part = part[:max(0, size - start)]
    buf[start:start + len(part)] += part


def _hiss(n: int, low: float, high: float, seed: int, rate: int = RATE) -> np.ndarray:
    """Noise between two pitches (it wraps round: its end joins its start)."""
    white = np.random.default_rng(seed).uniform(-1, 1, n)
    spectrum = np.fft.rfft(white)
    freqs = np.fft.rfftfreq(n, 1 / rate)
    spectrum[(freqs < low) | (freqs > high)] = 0
    band = np.fft.irfft(spectrum, n)
    return (band / (float(np.max(np.abs(band))) or 1.0)).astype(np.float32)


def _stereo(mono: np.ndarray, peak: float = 0.6) -> np.ndarray:
    top = float(np.max(np.abs(mono))) or 1.0
    mono = (mono * min(1.0, peak / top)).astype(np.float32)
    return np.stack([mono, mono], axis=1)


C5, D5, E5, G5, A5, C6, E6, G6 = 523.25, 587.33, 659.25, 783.99, 880.0, 1046.5, 1318.5, 1568.0


def _make(name: str) -> np.ndarray:
    def room(seconds: float) -> np.ndarray:
        return np.zeros(int(seconds * RATE), np.float32)

    if name == "find":  # a soft two-note pop
        buf = room(0.4)
        _note(buf, E5, 0.0, 0.18, 0.22)
        _note(buf, A5, 0.07, 0.3, 0.2)
    elif name == "golden":  # a bright run up
        buf = room(1.0)
        for i, f in enumerate((E5, A5, C6, E6)):
            _note(buf, f, i * 0.085, 0.6, 0.18)
        _note(buf, G6, 0.34, 0.6, 0.07)
    elif name == "bloom":  # the whole chord, opening
        buf = room(1.4)
        for i, f in enumerate((C5, E5, G5, C6, E6)):
            _note(buf, f, i * 0.07, 1.0, 0.16)
    elif name == "bud":  # a petal unfolding: a quiet rustle and a rising note
        buf = room(0.6)
        n = int(0.35 * RATE)
        buf[:n] += _hiss(n, 1800, 7000, 5) * np.sin(np.linspace(0, np.pi, n)).astype(np.float32) * 0.05
        _note(buf, G5, 0.1, 0.25, 0.12)
        _note(buf, C6, 0.2, 0.35, 0.12)
    elif name == "tick":  # the last seconds: a low wooden tick
        buf = room(0.12)
        _note(buf, 880.0, 0.0, 0.05, 0.12)
        _note(buf, 220.0, 0.0, 0.09, 0.14, shape="round")
    elif name == "pass":  # a little fanfare
        buf = room(1.8)
        for at, f in ((0.0, C5), (0.14, E5), (0.28, G5), (0.46, C6)):
            _note(buf, f, at, 0.5, 0.2)
        for f in (E5, G5, C6, E6):
            _note(buf, f, 0.62, 1.1, 0.13)
    elif name == "fail":  # two notes down, gentle
        buf = room(0.9)
        _note(buf, G5, 0.0, 0.4, 0.16)
        _note(buf, D5, 0.2, 0.65, 0.16)
    elif name == "miss":  # so close: a soft wobble
        buf = room(0.4)
        t = np.arange(len(buf), dtype=np.float32) / RATE
        bend = 392.0 + 26.0 * np.sin(2 * np.pi * 9 * t)
        buf += (np.sin(2 * np.pi * np.cumsum(bend) / RATE) * np.exp(-t / 0.12) * np.minimum(1.0, t / 0.01)
                * 0.16).astype(np.float32)
    elif name == "bonus":  # one small high note
        buf = room(0.35)
        _note(buf, C6, 0.0, 0.3, 0.14)
    elif name == "streak":  # three quick steps up
        buf = room(0.7)
        for i, f in enumerate((G5, A5, C6)):
            _note(buf, f, i * 0.09, 0.4, 0.17)
    elif name == "boss":  # a boss level begins: low and wide, then up
        buf = room(1.6)
        _note(buf, 130.81, 0.0, 1.3, 0.24, shape="round")
        _note(buf, 196.0, 0.0, 1.3, 0.16, shape="round")
        for at, f in ((0.3, C5), (0.5, G5), (0.7, C6)):
            _note(buf, f, at, 0.8, 0.15)
    else:  # "level": a new bloom
        buf = room(0.7)
        _note(buf, G5, 0.0, 0.3, 0.14)
        _note(buf, C6, 0.12, 0.5, 0.14)
    return _stereo(buf)


def sfx(name: str) -> np.ndarray | None:
    """A moment's sound, or None while it isn't made yet (never made on the caller's thread: see warm())."""
    return _SFX.get(name)


def _hz(midi: float) -> float:
    return 440.0 * 2 ** ((midi - 69) / 12)


def make_music(track: int = 0) -> np.ndarray:
    """A lofi loop: mono int16 at MUSIC_RATE, BARS bars at the track's pace. Its end joins its start."""
    _name, bpm, chords, tune, late, bright = TRACKS[track % len(TRACKS)]
    beat = 60.0 / bpm
    bar = beat * 4
    rate = MUSIC_RATE
    n = int(round(bar * BARS * rate))
    keys = np.zeros(n, np.float32)
    low = np.zeros(n, np.float32)
    drums = np.zeros(n, np.float32)
    swing = beat * late  # the off-beats sit late
    for b in range(BARS):
        notes, root = chords[b // 2]
        start = b * bar
        for k, note in enumerate(notes):  # the chord, rolled a little, then again softer on the "and" of 2
            _note(keys, _hz(note), start + k * 0.022, bar * 0.95, 0.105, rate, "keys", wrap=True)
            _note(keys, _hz(note), start + beat * 2.5 + swing + k * 0.018, beat * 1.4, 0.06, rate, "keys", wrap=True)
        _note(low, _hz(root), start, beat * 1.7, 0.3, rate, "round", wrap=True)
        _note(low, _hz(root), start + beat * 2.5 + swing, beat * 1.2, 0.2, rate, "round", wrap=True)
        note, at = tune[b]  # one unhurried note of melody a bar, an echo after it
        _note(keys, _hz(note), start + at * beat, beat * 2.2, 0.085, rate, "bell", wrap=True)
        _note(keys, _hz(note), start + (at + 0.75) * beat, beat * 1.5, 0.028, rate, "bell", wrap=True)
        for at in (0.0, 2.5):  # kick: a short falling thump
            m = int(0.16 * rate)
            t = np.arange(m, dtype=np.float32) / rate
            thump = np.sin(2 * np.pi * (48 * t + 60 * 0.03 * (1 - np.exp(-t / 0.03)))) * np.exp(-t / 0.06) * 0.42
            _add(drums, thump.astype(np.float32), int((start + at * beat + (swing if at % 1 else 0)) * rate), True)
        for at in (1.0, 3.0):  # a brushed snare
            m = int(0.14 * rate)
            brush = _hiss(m, 900, 5200, 11 + b, rate) * np.exp(-np.arange(m) / (0.035 * rate)).astype(np.float32) * 0.2
            _add(drums, brush, int((start + at * beat) * rate), True)
        for h in range(8):  # hats, the off ones late and quieter
            m = int(0.035 * rate)
            off = h % 2
            hat = _hiss(m, 5200, 10000, 31 + h, rate) * np.exp(-np.arange(m) / (0.008 * rate)).astype(np.float32)
            _add(drums, hat * (0.035 if off else 0.055), int((start + h * beat / 2 + (swing if off else 0)) * rate), True)
    t = np.arange(n, dtype=np.float32) / rate
    keys *= 1.0 + 0.05 * np.sin(2 * np.pi * t * 3 / (bar * BARS) * 8)  # a slow swell; whole turns in the loop
    mix = keys + low + drums

    spectrum = np.fft.rfft(mix)  # the muffled, warm top end (a filter over the whole loop wraps round)
    freqs = np.fft.rfftfreq(n, 1 / rate)
    spectrum *= 1.0 / np.sqrt(1.0 + (freqs / bright) ** 6)
    spectrum[freqs < 28] = 0
    mix = np.fft.irfft(spectrum, n).astype(np.float32)

    rng = np.random.default_rng(7 + track)  # the record: a faint hiss and a crackle now and then
    mix += _hiss(n, 2500, 9000, 3, rate) * 0.006
    for at in rng.integers(0, n - 40, 70):
        size = int(rng.integers(3, 14))
        mix[at:at + size] += (rng.uniform(-1, 1, size) * rng.uniform(0.01, 0.04)).astype(np.float32)
    mix = np.tanh(mix * 1.5) / 1.5  # the tape's soft squeeze
    mix *= 0.5 / (float(np.max(np.abs(mix))) or 1.0)
    return (mix * 32767).astype(np.int16)


def music(track: int = 0) -> np.ndarray | None:
    """A track's loop (mono int16 at MUSIC_RATE), or None while it isn't made yet."""
    return _MUSIC.get(track % len(TRACKS))


def music_block(at: int, count: int, track: int = 0) -> tuple[np.ndarray | None, int]:
    """`count` stereo float32 frames of a track's loop at the mix rate from place `at` (in loop samples), and the
    place after them (less than `at` when it went round). None while the loop isn't made."""
    loop = music(track)
    if loop is None:
        return None, at
    half = (count + 1) // 2
    take = loop[np.arange(at, at + half + 1) % len(loop)].astype(np.float32) / 32767.0
    out = np.empty(half * 2, np.float32)
    out[0::2] = take[:-1]
    out[1::2] = (take[:-1] + take[1:]) / 2  # the sample between, so half the rate doesn't sound stepped
    out = out[:count]
    return np.stack([out, out], axis=1), (at + count // 2) % len(loop)


def warm(with_music: bool = True) -> None:
    """Make the sounds (and the loop) once, on a thread of their own: never on the window or the mixer thread."""
    def make() -> None:
        opening.wait()  # (no round starts while SprigCast opens)
        for name in NAMES:
            if name not in _SFX:
                try:
                    _SFX[name] = _make(name)
                except Exception:  # noqa: BLE001
                    log.debug("word bloom: sound %s not made", name, exc_info=True)
        for track in range(len(TRACKS) if with_music else 0):
            if track not in _MUSIC:
                try:
                    _MUSIC[track] = make_music(track)
                except Exception:  # noqa: BLE001
                    log.debug("word bloom: music not made", exc_info=True)

    with _LOCK:
        if any(t.is_alive() for t in _warming) or (len(_SFX) == len(NAMES) and (len(_MUSIC) == len(TRACKS) or not with_music)):
            return
        thread = threading.Thread(target=make, name="word-bloom-sounds", daemon=True)
        _warming[:] = [thread]
        thread.start()


def wait(seconds: float = 20.0) -> None:
    """Until the sounds being made are ready (tests and the first Preview)."""
    opening.over()  # wanted now
    for thread in list(_warming):
        thread.join(seconds)
