"""P3: a LUFS reading with a Podcast/YouTube target, light enough to leave on while it shows."""

import math

import numpy as np

from sprigcast.audio import loudness


def _sine(dbfs, seconds, freq=1000.0):
    t = np.arange(int(loudness.RATE * seconds)) / loudness.RATE
    tone = (10 ** (dbfs / 20) * np.sin(2 * np.pi * freq * t)).astype(np.float32)
    return np.stack([tone, tone], axis=1)


def test_a_stereo_1khz_tone_at_minus_23_reads_minus_23_lufs():
    """EBU Tech 3341's first check."""
    meter = loudness.LoudnessMeter()
    sound = _sine(-23, 20)
    for i in range(0, len(sound), 480):  # 10 ms blocks, as the mixer hands them
        meter.feed(sound[i:i + 480])
    assert abs(meter.integrated() + 23) < 0.3
    assert abs(meter.short_term() + 23) < 0.3 and abs(meter.momentary() + 23) < 0.3


def test_quiet_parts_are_gated_out():
    meter = loudness.LoudnessMeter()
    meter.feed(_sine(-20, 10))
    meter.feed(np.zeros((loudness.RATE * 10, 2), np.float32))  # silence: under the absolute gate
    meter.feed(_sine(-50, 10))  # 30 LU under: under the relative gate
    assert abs(meter.integrated() + 20) < 0.3
    meter.reset()
    assert meter.integrated() == float("-inf") and math.isinf(meter.momentary())


def test_the_target_says_which_way():
    assert loudness.target_note(-14.4, "youtube")[0] == "good"
    level, words = loudness.target_note(-19.2, "podcast")
    assert level == "warning" and words.startswith("3.2 LU quieter than Podcast's -16 LUFS")
    assert "louder" in loudness.target_note(-10, "youtube")[1]
    assert loudness.target_note(float("-inf"))[0] == "idle"


def test_it_listens_only_while_attached():
    class Mixer:
        taps = []

        def add_tap(self, cb, tracks):
            self.taps.append((cb, tracks))

        def remove_tap(self, cb):
            self.taps = [t for t in self.taps if t[0] != cb]

    mixer, meter = Mixer(), loudness.LoudnessMeter()
    meter.attach(mixer)
    meter.attach(mixer)
    assert len(mixer.taps) == 1 and mixer.taps[0][1] == ("stream",)
    meter.detach()
    assert mixer.taps == []
