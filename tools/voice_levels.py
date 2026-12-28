"""Works out core/voices.py LEVELS: how much each built-in voice is turned up or down after its blocks, so speech
comes out as loud as it went in (user's PC 2026-12-27: voices ran from 15 dB quieter to 7 dB louder than the mic).

    SPRIGCAST_MEDIA_LIB=build/core/libsprigcore.so python tools/voice_levels.py speech.wav

speech.wav: a few seconds of plain talking. It is brought to the level a mic with a limiter at -3 dB gives, sent
through every voice in the engine, and the level is moved until the loudness matches (three rounds: a voice with a
drive in it doesn't answer in a straight line). A voice's tops are kept under TOPS, so one with echoes piling up
stays a little quieter instead."""

from __future__ import annotations

import subprocess
import sys

import numpy as np

from sprigcast import sprigcore
from sprigcast.core import filters, voices
from sprigcast.sprigcore import FILTER_VOICE
from sprigcast.sprigcore import MIXER_BLOCK as BLOCK

PEAK, TOPS = 0.708, 0.85


def speech(path: str) -> np.ndarray:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-ac", "1", "-ar", "48000", "-f", "f32le", "-"],
                         capture_output=True, check=True).stdout
    one = np.frombuffer(raw, np.float32)
    one = one * (PEAK / np.abs(one).max())
    return np.column_stack([one, one]).astype(np.float32)


def through(sound: np.ndarray, step) -> np.ndarray:
    mixer = sprigcore.SoundMixer(clocked=False)
    try:
        source, tap, out = mixer.add_source(tracks=("stream",)), mixer.add_tap([0]), []
        mixer.set_filters(source, [step])
        blocks = len(sound) // BLOCK
        for i in range(blocks + 1):
            mixer.push(source, sound[i * BLOCK:(i + 1) * BLOCK] if i < blocks else np.zeros((BLOCK, 2), np.float32))
            if i == 0:
                continue
            mixer.tick(1)
            while (got := mixer.take(tap, 1)) is not None:
                out.append(got[1][0].copy())
        return np.concatenate(out)[:, 0]
    finally:
        mixer.close()


def loudness(sound: np.ndarray) -> float:
    """As loud as it sounds, roughly: what is under 150 Hz and over 6 kHz counts for less, as the ear has it."""
    power = np.abs(np.fft.rfft(sound)) ** 2
    hz = np.fft.rfftfreq(len(sound), 1 / 48000)
    weight = (hz / 150) ** 2 / (1 + (hz / 150) ** 2) / (1 + (hz / 6000) ** 2)
    return float(np.sqrt((power * weight).sum()) / len(sound))


def levels(sound: np.ndarray, rounds: int = 3) -> dict[str, float]:
    want, out = loudness(sound[:, 0]), {}
    for voice in voices.BUILT_IN:
        voice.level = 1.0
        for _ in range(rounds):
            made = through(sound, (FILTER_VOICE, 0, *filters.VoiceFilter({"voice": voice.id}).engine_step()))
            move = min(want / max(loudness(made), 1e-9), TOPS / max(float(np.abs(made).max()), 1e-9))
            voice.level = float(np.clip(voice.level * move, *voices.LEVEL_RANGE))
        out[voice.id] = round(voice.level, 2)
    return out


if __name__ == "__main__":
    assert sprigcore.sound_filters_ready() and sprigcore.has_voice_filter(), "the engine's voice changer isn't built"
    found = levels(speech(sys.argv[1]))
    rows = [f'"{key}": {value}' for key, value in found.items()]
    print("LEVELS: dict[str, float] = {")
    line = "   "
    for row in rows:
        if len(line) + len(row) + 2 > 118:
            print(line.rstrip())
            line = "   "
        line += f" {row},"
    print(line.rstrip())
    print("}")
