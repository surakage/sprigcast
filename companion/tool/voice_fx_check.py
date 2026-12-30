"""Checks the iPhone's voice changer (ios/Runner/Fx/VoiceFx.cpp) against what the PC does with the same recipes.

    python3 companion/tool/voice_fx_check.py        (needs g++, ffmpeg and numpy)

Every block is run through both, then every built-in voice the phone can run without its pitch shift (the shift is
the PC's own code, so only its delay and pitch are looked at). Fails when one differs by more than it should.
"""

from __future__ import annotations

import ctypes
import subprocess
import sys
import tempfile
from importlib import util
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[2]
RATE = 48000

spec = util.spec_from_file_location("sprigcast_voices", REPO / "src/sprigcast/core/voices.py")
voices = util.module_from_spec(spec)
sys.modules[spec.name] = voices
spec.loader.exec_module(voices)

folder = tempfile.TemporaryDirectory()
made = Path(folder.name) / "voicefx.so"
subprocess.run(["g++", "-std=c++17", "-O2", "-shared", "-fPIC", REPO / "companion/ios/Runner/Fx/VoiceFx.cpp", "-o", made],
               check=True)
lib = ctypes.CDLL(str(made))
F, D, S, P = ctypes.c_float, ctypes.c_double, ctypes.c_char_p, ctypes.c_void_p
floats = ctypes.POINTER(F)
lib.sc_voice_new.restype = P
lib.sc_voice_free.argtypes = lib.sc_voice_use.argtypes = lib.sc_voice_off.argtypes = lib.sc_voice_forget.argtypes = [P]
lib.sc_voice_begin.argtypes = [P, F, F, F, F]
lib.sc_voice_block.argtypes = [P, S]
lib.sc_voice_number.argtypes = [P, S, ctypes.c_int, D]
lib.sc_voice_word.argtypes = [P, S, S]
lib.sc_voice_run.argtypes = [P, floats, floats, ctypes.c_int]


def recipe(v, pitch=0.0, formant=0.0, mix=0.0, level=1.0, blocks=()) -> bool:
    """As PhoneVoice.swift hands one over."""
    ok = True
    lib.sc_voice_begin(v, pitch, formant, mix, level)
    for block in blocks:
        ok = bool(lib.sc_voice_block(v, block["block"].encode())) and ok
        for key, value in block.items():
            if isinstance(value, str):
                lib.sc_voice_word(v, key.encode(), value.encode())
            else:
                for i, n in enumerate(value if isinstance(value, list) else [value]):
                    lib.sc_voice_number(v, key.encode(), i, float(n))
    lib.sc_voice_use(v)
    return ok


def run(v, sound, chunk=1024) -> np.ndarray:
    out = np.array(sound, np.float32)
    for at in range(0, len(out), chunk):
        left = np.ascontiguousarray(out[at:at + chunk])
        right = left.copy()
        lib.sc_voice_run(v, left.ctypes.data_as(floats), right.ctypes.data_as(floats), len(left))
        assert (left == right).all()
        out[at:at + chunk] = left
    return out


def phone(sound, **how) -> np.ndarray:
    """The voice from its first sample: put on over a moment of silence first."""
    v = lib.sc_voice_new()
    assert recipe(v, **how), how
    lead = 256
    out = run(v, np.concatenate([np.zeros(lead, np.float32), sound]))[lead:]
    lib.sc_voice_free(v)
    return out


def pc(sound, graph) -> np.ndarray:
    lead = 256  # as phone(), so the waves that move a sound are at the same place
    sound = np.concatenate([np.zeros(lead, np.float32), sound])
    chain = ",".join(f"{name}={args}" for name, args in graph)
    got = subprocess.run(
        ["ffmpeg", "-v", "error", "-f", "f32le", "-ar", str(RATE), "-ac", "1", "-i", "-", "-af", chain, "-f", "f32le",
         "-ar", str(RATE), "-ac", "1", "-"], input=sound.astype(np.float32).tobytes(), stdout=subprocess.PIPE, check=True)
    out = np.frombuffer(got.stdout, np.float32)
    return np.pad(out, (0, max(0, len(sound) - len(out))))[lead:len(sound)]


def talk(seconds=3.0, hz=140.0) -> np.ndarray:
    """A voice-like sound: a buzz with formants that comes and goes, and a little breath."""
    t = np.arange(int(seconds * RATE)) / RATE
    out = np.zeros(len(t))
    for n in range(1, 60):
        size = sum(np.exp(-((n * hz - top) / wide) ** 2) for top, wide in ((600, 120), (1700, 200), (3000, 400))) + 0.02
        out += size * np.sin(2 * np.pi * n * hz * t + n * n)
    out = out / np.abs(out).max() + 0.01 * np.random.default_rng(1).normal(size=len(t))
    return (0.4 * out * (0.55 + 0.45 * np.sin(2 * np.pi * 2.3 * t))).astype(np.float32)


def bands(x) -> np.ndarray:
    """How loud each third of an octave is, dB."""
    power = np.abs(np.fft.rfft(x * np.hanning(len(x)))) ** 2
    hz = np.fft.rfftfreq(len(x), 1 / RATE)
    edges = 80 * 2 ** (np.arange(0, 21) / 3)
    return 10 * np.log10([power[(hz >= a) & (hz < b)].sum() + 1e-6 for a, b in zip(edges, edges[1:])])


def apart(ours, theirs) -> tuple[float, float]:
    """The difference as a share of the sound (dB), and the most any band is off (dB; bands near silence left out)."""
    off = 10 * np.log10((np.mean((ours - theirs) ** 2) + 1e-12) / (np.mean(theirs ** 2) + 1e-12))
    a, b = bands(ours), bands(theirs)
    heard = b > b.max() - 50
    return off, float(np.abs(a - b)[heard].max())


def round_off(x) -> np.ndarray:  # the ceiling both put on a voice
    size = np.abs(x)
    return np.where(size > 0.6, np.copysign(0.6 + 0.35 * np.tanh((size - 0.6) / 0.35), x), x)


def heard_pitch(x) -> float:
    spread = np.fft.irfft(np.abs(np.fft.rfft(x - x.mean(), 2 * len(x))) ** 2)
    low = RATE // 500
    part = spread[low:RATE // 60]
    peaks = np.flatnonzero((part[1:-1] >= part[:-2]) & (part[1:-1] >= part[2:])) + 1
    return RATE / (low + int(next(p for p in peaks if part[p] > part[peaks].max() * 0.9)))


def main() -> int:
    sound, bad = talk(), []

    def check(ok, words):
        print(("  ok   " if ok else "  BAD  ") + words)
        if not ok:
            bad.append(words)

    print("Blocks, against FFmpeg (difference / most a band is off)")
    tries = {name: [{}] for name in voices.BLOCKS if lib.sc_voice_knows(name.encode())}
    seen = {name: [] for name in tries}
    for voice in voices.BUILT_IN:
        for block in voice.blocks:
            if block["block"] in seen and block not in seen[block["block"]]:
                seen[block["block"]].append(block)
    for name in tries:
        for block in [voices.clean_block({"block": name})] + seen[name]:
            off, band = apart(phone(sound, blocks=[block]), round_off(pc(sound, voices.block_graph(block))))
            # FFmpeg's chorus jumps to its longest delay whenever a wave touches 0, a tick the phone leaves out
            check(off < -30 or band < (6 if name == "chorus" else 1.5), f"{name:9} {off:6.1f} dB / {band:4.1f} dB   {block}")
    print("Voices, without their shift")
    skipped = []
    for voice in voices.BUILT_IN:
        if not all(lib.sc_voice_knows(b["block"].encode()) for b in voice.blocks):
            skipped.append(voice.id)
            continue
        ours = phone(sound, level=voice.level, blocks=voice.blocks)
        graph = voice.graph()
        off, band = apart(ours, round_off(pc(sound, graph) if graph else sound))
        chorus = any(b["block"] == "chorus" for b in voice.blocks)
        check(off < -25 or band < (6 if chorus else 2), f"{voice.id:16} {off:6.1f} dB / {band:4.1f} dB")
    print("  the phone can't run: " + ", ".join(skipped))

    print("The shift")
    for semitones in (-12, -5, 5, 12):
        t = np.arange(2 * RATE) / RATE
        steady = sum(0.05 * np.sin(2 * np.pi * 140 * n * t + n * n) for n in range(1, 20)).astype(np.float32)
        got = heard_pitch(phone(steady, pitch=semitones)[RATE // 2:])
        want = 140 * 2 ** (semitones / 12)
        check(abs(got / want - 1) < 0.02, f"{semitones:+} semitones: {got:.0f} Hz, should be {want:.0f}")
    click = np.zeros(RATE, np.float32)
    click[RATE // 2] = 0.5
    late = int(np.abs(phone(click, formant=0.02)).argmax()) - RATE // 2
    check(abs(late - 1536) < 60, f"{late / 48:.1f} ms late")

    print("Off, changes, muting")
    v = lib.sc_voice_new()
    check((run(v, sound) == sound).all(), "off: the voice is untouched")
    parts, step = [], RATE // 2
    turns = [dict(pitch=5.0), dict(pitch=-8.0, blocks=[{"block": "echo"}]), None, dict(blocks=[{"block": "tremolo"}]), None]
    t = np.arange(step * (len(turns) + 1)) / RATE
    tone = (0.3 * np.sin(2 * np.pi * 150 * t)).astype(np.float32)
    parts.append(run(v, tone[:step]))
    for i, how in enumerate(turns, 1):
        lib.sc_voice_off(v) if how is None else recipe(v, **how)
        parts.append(run(v, tone[i * step:(i + 1) * step]))
    jump = float(np.abs(np.diff(np.concatenate(parts))).max())
    check(jump < 0.05, f"changes don't click (biggest step {jump:.3f}, the tone's own is {np.abs(np.diff(tone)).max():.3f})")
    recipe(v, pitch=4.0, blocks=[{"block": "echo", "delays": [900], "decays": [0.9]}])
    run(v, tone)
    lib.sc_voice_forget(v)
    check(np.abs(run(v, np.zeros(2 * RATE, np.float32))).max() == 0, "after a mute nothing said before comes out")
    broken = sound.copy()
    broken[1000:1010] = np.nan
    check(np.isfinite(run(v, broken)).all(), "a broken sample stays out")
    lib.sc_voice_free(v)

    import time
    worst = 0.0
    for voice in voices.BUILT_IN:
        if voice.id in skipped:
            continue
        v = lib.sc_voice_new()
        recipe(v, voice.pitch, voice.formant, voice.mix, voice.level, voice.blocks)
        start = time.process_time()
        run(v, sound)
        worst = max(worst, (time.process_time() - start) / (len(sound) / RATE) * 100)
        lib.sc_voice_free(v)
    print(f"The heaviest voice takes {worst:.1f}% of one core here")
    print("\nFAILED: " + str(len(bad)) if bad else "\nAll good")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
