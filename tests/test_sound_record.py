"""P1: sound-only recording to WAV, FLAC or MP3, with no video encoder."""

import time

import av
import numpy as np
import pytest

from sprigcast.output.sound_record import SoundRecording


class FakeMixer:
    def __init__(self):
        self.taps = []

    def add_tap(self, callback, tracks=("stream",)):
        self.taps.append((callback, tracks))

    def remove_tap(self, callback):
        self.taps = [t for t in self.taps if t[0] != callback]


@pytest.mark.parametrize("fmt", ["wav", "flac", "mp3"])
def test_a_second_of_sound_lands_in_the_file(tmp_path, fmt):
    mixer = FakeMixer()
    rec = SoundRecording.start(mixer, tmp_path, fmt)
    assert mixer.taps and mixer.taps[0][1] == ("stream",)
    tone = (0.3 * np.sin(np.arange(480) / 480 * 2 * np.pi * 10)).astype(np.float32)
    block = np.stack([tone, tone], axis=1)
    for _ in range(100):  # 1 s in 10 ms blocks
        mixer.taps[0][0](block)
    assert rec.pause() and rec.paused
    mixer.taps[0][0](block)  # while paused: left out
    assert rec.resume()
    later = []
    rec.stop(later)
    assert not mixer.taps
    for writer in later:
        writer.stop()
    path = rec.paths[0]
    assert path.suffix == f".{fmt}" and rec.errors == [] and rec.label == fmt.upper()
    with av.open(str(path)) as f:
        stream = f.streams.audio[0]
        samples = sum(frame.samples for frame in f.decode(stream))
        assert stream.rate == 48000 and stream.channels == 2
    assert 47000 <= samples <= 50000  # MP3 pads a little at each end
    assert rec.recorders == [] and rec.dropped == 0 and rec.short_share() == 0.0 and rec.bytes_out > 0


def test_a_slow_disk_loses_blocks_instead_of_holding_the_mixer(tmp_path):
    mixer = FakeMixer()
    rec = SoundRecording.start(mixer, tmp_path, "wav")
    rec.recorder._queue.maxsize = 1
    block = np.zeros((480, 2), np.float32)
    start = time.monotonic()
    for _ in range(500):
        mixer.taps[0][0](block)
    assert time.monotonic() - start < 1.0
    rec.stop()


def test_a_mic_file_stays_in_step_through_mute_and_pause(tmp_path):
    """P2: a muted mic hands the mixer nothing; its file is filled with silence so it lines up for editing."""
    from sprigcast.output.sound_record import MicFile

    mic = MicFile(tmp_path / "rec - Mic.wav", "mic")
    mic.begin(now=100.0)
    block = np.full((480, 2), 0.1, np.float32)
    for i in range(100):  # the first second, 10 ms blocks
        mic.push_audio(block, now=100.0 + (i + 1) * 0.01)
    mic.push_audio(block, now=103.0)  # muted for ~2 s, then one block
    mic.pause(True, now=104.0)
    mic.push_audio(block, now=105.0)  # paused: left out
    mic.pause(False, now=110.0)  # 6 s paused don't count
    mic.stop(now=111.0)
    with av.open(str(mic.path)) as f:
        samples = sum(frame.samples for frame in f.decode(f.streams.audio[0]))
    assert abs(samples - 5 * 48000) < 4800  # 100 -> 104 and 110 -> 111: five seconds


def test_mic_files_skip_a_capture_cards_sound(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from sprigcast.audio import listen
    from sprigcast.output.sound_record import MicFiles

    sources = [SimpleNamespace(id="mic", name="Shure: MV7", kind="audio_input", settings={}),
               SimpleNamespace(id="hd60", name="HD60", kind="audio_input", settings={"capture_of": "cam"}),
               SimpleNamespace(id="game", name="Game", kind="audio_output", settings={})]
    files = MicFiles.start(sources, tmp_path, "SprigCast 2026-12-09 horizontal")
    assert [p.name for p in files.paths] == ["SprigCast 2026-12-09 horizontal - Shure MV7.wav"]
    assert listen.listeners().get("mic")
    files.stop()
    assert not listen.listeners().get("mic") and files.errors == []
