"""Sound encoded once for every output that carries it (native/core/src/sound_share.h): what comes out is as good as from
an encoder of each track's own, however the outputs start, stop and differ."""

from __future__ import annotations

import logging
import re
import threading
import time

import numpy as np
import pytest
from test_native_media import player_lib  # noqa: F401 (builds or finds the engine's media library)

from sprigcast import sprigcore

av = pytest.importorskip("av")
BLOCK, RATE = 1024, 48000
BLOCKS = 200


def _mix(seed: int, blocks: int = BLOCKS) -> np.ndarray:
    t = np.arange(blocks * BLOCK) / RATE
    noise = np.random.default_rng(seed).normal(0, 0.004, (t.size, 2))
    sound = sum(level * np.sin(2 * np.pi * (f + 7 * seed) * t + 2 * np.sin(2 * np.pi * 0.9 * t))
                for f, level in ((130, 0.2), (440, 0.1), (1700, 0.05)))
    beat = 0.5 + 0.5 * np.sign(np.sin(2 * np.pi * 3 * t))  # sharp starts: the encoder changes its window length
    return ((sound * beat)[:, None] * (1.0, 0.8) + noise).astype(np.float32)


def _run(tmp_path, outputs: list[list[np.ndarray]], starts: list[int]) -> list[list[np.ndarray]]:
    """Each output (its tracks' sound) through a writer of its own on a thread of its own, starting at its block.
    What each track decodes to, from its first sample."""
    writers = [sprigcore.Writer(str(tmp_path / f"{i}.nut"), "libx264", 64, 64, video_kbps=100,
                                video_options={"preset": "ultrafast"}, audio_tracks=len(tracks), audio_kbps=160, packets=True)
               for i, tracks in enumerate(outputs)]
    taken: list[list] = [[] for _ in writers]
    picture = np.full(64 * 64 * 3 // 2, 128, np.uint8)
    turn = threading.Barrier(len(writers))

    def feed(i: int) -> None:
        for n in range(BLOCKS):
            if n % 8 == 0:
                turn.wait(20)  # they stay about as far apart as outputs do
            if n < starts[i]:
                continue
            for track, sound in enumerate(outputs[i]):
                assert writers[i].audio(sound[n * BLOCK:(n + 1) * BLOCK], track) == sprigcore.SC_OK
            while writers[i].video(picture, n - starts[i]) != sprigcore.SC_OK:
                time.sleep(0.002)
            while (p := writers[i].take_packet()) is not None:
                taken[i].append(p)
        writers[i].finish()
        assert writers[i].wait(20)
        while (p := writers[i].take_packet()) is not None:
            taken[i].append(p)

    threads = [threading.Thread(target=feed, args=(i,)) for i in range(len(writers))]
    for t in threads:
        t.start()
    for t in threads:
        t.join(60)
    out = []
    for i, tracks in enumerate(outputs):
        decoded = []
        for track in range(len(tracks)):
            packets = [p for p in taken[i] if p[0] == track + 1]
            times = [p[2] for p in packets]
            assert times == list(range(-BLOCK, (BLOCKS - starts[i]) * BLOCK, BLOCK)), (i, track, times[:4], times[-3:])
            decoder = av.CodecContext.create("aac", "r")
            decoder.extradata = bytes([0x11, 0x90])  # AAC-LC, 48 kHz, stereo
            blocks = [f.to_ndarray().T for p in packets for f in decoder.decode(av.Packet(p[5]))]
            decoded.append(np.concatenate(blocks)[BLOCK:])
        out.append(decoded)
        writers[i].close()
    return out


def _off_by(decoded: np.ndarray, sound: np.ndarray) -> np.ndarray:
    """How far each block is from what went in (dB under full scale), smoothed over three."""
    n = min(len(decoded), len(sound)) // BLOCK
    error = ((decoded[:n * BLOCK] - sound[:n * BLOCK]) ** 2).reshape(n, -1).mean(axis=1)
    return 10 * np.log10(np.convolve(error, np.ones(3) / 3, "valid") + 1e-12)


def _shares(caplog) -> list[int]:
    return [int(m[1]) for r in caplog.records if (m := re.search(r"writer: (\d+)% of its sound", r.getMessage()))]


def test_the_same_sound_is_encoded_once_and_sounds_as_good(player_lib, tmp_path, monkeypatch, caplog):  # noqa: F811
    mix, voice = _mix(1), _mix(2)
    late = mix.copy()
    late[:60 * BLOCK] = 0  # silent at first, then the mix: silence matches everything
    paused = mix.copy()
    paused[90 * BLOCK:120 * BLOCK] = 0  # apart from the others for a while, then back with them
    outputs = [[mix, voice], [mix, voice], [mix], [late, paused], [voice]]
    starts = [0, 0, 37, 0, 101]
    with caplog.at_level(logging.INFO):
        shared = _run(tmp_path, outputs, starts)
    assert len(_shares(caplog)) == 0  # (too short to say anything: test_a_writer_says... has the line)
    monkeypatch.setenv("SPRIGCAST_OWN_SOUND_ENCODERS", "1")
    own = _run(tmp_path, outputs, starts)
    for i, tracks in enumerate(outputs):
        for k, sound in enumerate(tracks):
            sound = sound[starts[i] * BLOCK:]
            ours, theirs = _off_by(shared[i][k], sound), _off_by(own[i][k], sound)
            assert len(ours) == len(theirs)
            # Two encoders given the same sound from different moments on are up to 12 dB apart in a single block (an
            # encoder spends what it saved), so what counts is the whole and that no seam is heard.
            heard = np.abs(sound[:len(ours) * BLOCK]).reshape(len(ours), -1).max(axis=1) > 0
            assert ours[heard].mean() < theirs[heard].mean() + 1.5, (i, k, ours[heard].mean(), theirs[heard].mean())
            assert ours[2:].max() < max(theirs[2:].max(), -38) + 3, (i, k, int(ours[2:].argmax()), ours[2:].max())


def test_a_writer_says_how_much_was_encoded_once(player_lib, tmp_path, monkeypatch, caplog):  # noqa: F811
    global BLOCKS
    monkeypatch.setitem(globals(), "BLOCKS", 320)  # (a writer says what it cost from 300 pictures on)
    mix, other = _mix(3, 320), _mix(4, 320)
    with caplog.at_level(logging.INFO):
        _run(tmp_path, [[mix], [mix], [other]], [0, 0, 0])
    said = sorted(_shares(caplog))
    assert len(said) == 3 and said[0] == 0 and 95 <= said[1] + said[2] <= 101, said
