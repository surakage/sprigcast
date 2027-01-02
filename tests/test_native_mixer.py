"""The engine's sound mixer (native/core/src/mixer.cpp): the same mix as audio/mixer.py, made on a thread of the
engine's own. Checked here unclocked (sc_mixer_tick), block by block, against the Python mixer's numbers."""

from __future__ import annotations

import time
import wave
from types import SimpleNamespace

import numpy as np
import pytest
from test_native_media import (
    files,  # noqa: F401 (media files made with PyAV)
    player_lib,  # noqa: F401 (builds or finds the engine's media library)
)

from sprigcast import sprigcore
from sprigcast.sprigcore import MIXER_BLOCK as BLOCK
from sprigcast.sprigcore import (
    MIXER_MASTER,
    MIXER_MONITOR,
    MIXER_SOURCE_TAP,
    MIXER_TRACKS,
)

MAIN = ("stream", "recording", "clips")


@pytest.fixture
def mixer(player_lib):  # noqa: F811
    m = sprigcore.SoundMixer(clocked=False)
    yield m
    m.close()


def tone(value: float, n: int = BLOCK) -> np.ndarray:
    return np.full((n, 2), value, np.float32)


def play(m, pushes: dict, ticks: int) -> None:
    """Each tick, a block of each sound pushed first, as the Python sounds feed it (the queue holds 200 ms)."""
    for _ in range(ticks):
        for source, value in pushes.items():
            m.push(source, tone(value))
        m.tick(1)


def take_all(m, tap, entries):
    out = []
    while (got := m.take(tap, entries)) is not None:
        out.append(got)
    return out


def test_sounds_mix_into_their_tracks_with_volume_and_clipping(mixer):
    a = mixer.add_source(gain=0.5, tracks=MAIN)
    b = mixer.add_source(gain=1.0, tracks=("recording",))
    tap = mixer.add_tap([MIXER_TRACKS.index("stream"), MIXER_TRACKS.index("recording")])
    for _ in range(2):  # a block ahead first: pushed sounds play once one is queued
        mixer.push(a, tone(0.4))
        mixer.push(b, tone(0.9))
    mixer.tick(2)
    blocks = take_all(mixer, tap, 2)
    assert [index for index, _, _ in blocks] == [0, 1]
    _, data, dropped = blocks[-1]
    assert dropped == 0
    assert np.allclose(data[0], 0.2)  # stream: a at half volume
    assert np.allclose(data[1], 1.0)  # recording: 0.2 + 0.9 clipped to 1


def test_mono_balance_and_delay(mixer):
    left = np.zeros((BLOCK, 2), np.float32)
    left[:, 0] = 0.8
    s = mixer.add_source(tracks=("stream",), mono=True)
    tap = mixer.add_tap([0])
    mixer.push(s, left)
    mixer.push(s, left)
    mixer.tick(1)
    _, data, _ = mixer.take(tap, 1)
    assert np.allclose(data[0], 0.4)  # both sides as one
    mixer.set_source(s, tracks=("stream",), balance=1.0)
    mixer.tick(1)
    _, data, _ = mixer.take(tap, 1)
    assert np.allclose(data[0][:, 0], 0.0) and np.allclose(data[0][:, 1], 0.0)  # all right: the left is gone
    mixer.set_source(s, tracks=("stream",), delay_ms=10)  # 480 samples of silence first
    for _ in range(3):
        mixer.push(s, tone(0.3))
    mixer.tick(2)
    blocks = take_all(mixer, tap, 1)
    first = blocks[0][1][0]
    assert np.allclose(first[:480], 0.0) and np.allclose(first[480:], 0.3)


def test_a_voice_ducks_the_others_and_never_itself(mixer):
    mixer.set_ducking(True, -20.0, -38.0, 1.0, 900.0, 400.0)
    mic = mixer.add_source(tracks=MAIN, voice=True)
    music = mixer.add_source(tracks=MAIN)
    tap = mixer.add_tap([MIXER_SOURCE_TAP + mic, MIXER_SOURCE_TAP + music])
    play(mixer, {mic: 0.5, music: 0.5}, 10)
    _, data, _ = take_all(mixer, tap, 2)[-1]
    assert np.allclose(data[0], 0.5)  # the voice as it is
    assert np.allclose(data[1], 0.05, atol=0.005)  # the music 20 dB down
    assert abs(mixer.levels(MIXER_MASTER)[2] - 0.1) < 0.01  # the ducking gain


def test_a_sound_per_bloom_fades_out_and_back(mixer):
    s = mixer.add_source(tracks=("stream",))
    tap = mixer.add_tap([0])
    play(mixer, {s: 0.5}, 1)
    mixer.set_source(s, tracks=("stream",), bloom_out=True)
    play(mixer, {s: 0.5}, 13)  # 0.25 s is about 11.7 blocks
    blocks = take_all(mixer, tap, 1)
    fading = blocks[1][1][0]
    assert fading[0, 0] == pytest.approx(0.5) and fading[-1, 0] < 0.5
    assert np.allclose(blocks[-1][1][0], 0.0)
    mixer.set_source(s, tracks=("stream",))
    play(mixer, {s: 0.5}, 13)
    assert np.allclose(take_all(mixer, tap, 1)[-1][1][0], 0.5)


def test_the_monitor_mix_and_the_clean_track(mixer):
    me = mixer.add_source(tracks=(), monitor=True)  # just me: speakers only
    game = mixer.add_source(tracks=("stream", "recording", "clean"))
    alert = mixer.add_source(tracks=("stream", "recording"))  # kept out of the clean track
    tap = mixer.add_tap([0, MIXER_TRACKS.index("clean"), MIXER_MONITOR])
    for s, v in ((me, 0.1), (game, 0.2), (alert, 0.3)):
        mixer.push(s, tone(v))
        mixer.push(s, tone(v))
    mixer.tick(1)
    _, data, _ = mixer.take(tap, 3)
    assert np.allclose(data[0], 0.5) and np.allclose(data[1], 0.2) and np.allclose(data[2], 0.1)


def test_a_pushed_sound_that_runs_dry_is_silent_then_waits_for_a_whole_block(mixer):
    s = mixer.add_source(tracks=("stream",))
    tap = mixer.add_tap([0])
    mixer.push(s, tone(0.5, BLOCK // 2))
    mixer.tick(1)  # half a block queued: not yet
    assert np.allclose(mixer.take(tap, 1)[1], 0.0)
    mixer.push(s, tone(0.5, BLOCK // 2))
    mixer.tick(2)  # plays the block, then runs dry
    blocks = take_all(mixer, tap, 1)
    dry = blocks[1][1][0]
    assert np.allclose(blocks[0][1], 0.5)
    # Run dry, it eases down from its last sample over 5 ms instead of jumping to silence (row 188), then is silent
    assert dry[0, 0] == pytest.approx(0.5) and 0 < dry[120, 0] < 0.5 and np.allclose(dry[240:], 0.0)
    assert mixer.levels(s)[3] == 1
    for _ in range(20):  # never more than 200 ms queued: the oldest goes
        mixer.push(s, tone(0.5))
    play(mixer, {}, 10)
    blocks = take_all(mixer, tap, 1)
    # (the first after running dry eases up over its first 5 ms)
    assert sum(1 for _, data, _ in blocks if np.allclose(data[:, 240:], 0.5)) == 9


def test_a_sound_arriving_in_uneven_bursts_keeps_a_little_more_ahead(mixer):
    """A capture card's sound while it also sends 1440p60 video comes in uneven bursts: 10 ms packets, each up to
    30 ms late. It ran dry about once a second (PC 2026-11-21, Elgato HD60 X); now it keeps a little more ahead
    after the first few."""
    rng = np.random.default_rng(7)
    packet = 480
    seconds = 60
    arrive = sorted((i * 0.010 + rng.uniform(0, 0.030), i) for i in range(seconds * 100))
    s = mixer.add_source(tracks=("stream",))
    at = 0
    dry_at = []
    for tick in range(int(seconds * 48000 / BLOCK)):
        now = tick * BLOCK / 48000
        while at < len(arrive) and arrive[at][0] <= now:
            mixer.push(s, tone(0.5, packet))
            at += 1
        before = mixer.levels(s)[3]
        mixer.tick(1)
        if mixer.levels(s)[3] > before:
            dry_at.append(now)
    late = [t for t in dry_at if t > 10]
    assert len(late) <= 2, f"ran dry {len(dry_at)} times, {len(late)} after the first 10 s"


def test_a_sound_well_ahead_drops_the_extra(mixer):
    """A capture whose clock runs a little fast builds up delay; what stays well ahead for 2 s is dropped."""
    s = mixer.add_source(tracks=("stream",))
    tap = mixer.add_tap([0])
    mixer.push(s, tone(0.0, BLOCK * 6))  # six blocks ahead from the start
    for t in range(1, 201):
        mixer.push(s, tone(t / 1000))  # each block says when it was pushed
        mixer.tick(1)
    last = take_all(mixer, tap, 1)[-1][1]
    late = 200 - round(float(np.ravel(last)[0]) * 1000)
    assert mixer.levels(s)[3] == 0 and late <= 2  # never ran dry, and no longer six blocks late


def test_a_clock_a_little_fast_is_evened_out_without_a_cut(mixer):
    """Dew, 0.7 test build 13: a steady tone in the desktop sound jolted every 6 minutes, when the 10 ms its sound
    card had run ahead were cut out in one piece. They're now played off a little faster."""
    s = mixer.add_source(tracks=("stream",))
    tap = mixer.add_tap([0])
    ticks, a_block, w = 2000, BLOCK + 1, 2 * np.pi * 1000 / 48000  # a frame a block too many, a 1 kHz tone
    sound = np.sin(w * np.arange(ticks * a_block)).astype(np.float32) * 0.5
    came = []
    for t in range(ticks):
        mixer.push(s, np.repeat(sound[t * a_block:(t + 1) * a_block, None], 2, axis=1))
        mixer.tick(1)
        came += [np.asarray(b[1])[0, :, 0] for b in take_all(mixer, tap, 1)]
    heard = np.concatenate(came)[BLOCK * 4:]
    jolt = np.abs(heard[2:] - 2 * np.cos(w) * heard[1:-1] + heard[:-2])  # 0 for a tone that goes on evenly
    assert jolt.max() < 0.002
    assert mixer.levels(s)[3] == 0  # never ran dry
    assert np.abs(heard[-BLOCK:]).max() > 0.45


def test_a_clock_a_little_fast_never_builds_up_a_delay(mixer):
    s = mixer.add_source(tracks=("stream",))
    tap = mixer.add_tap([0])
    ticks, a_block = 2500, BLOCK + 1
    late = 0.0
    for t in range(ticks):  # each frame says when it was pushed: 2,500 frames too many in all
        mixer.push(s, np.repeat((np.arange(t * a_block, (t + 1) * a_block, dtype=np.float32) / 8e6)[:, None], 2, axis=1))
        mixer.tick(1)
        for _, block, _ in take_all(mixer, tap, 1):
            late = (t + 1) * a_block - float(np.asarray(block)[0, -1, 0]) * 8e6
    assert late < BLOCK * 2.5, f"{late:.0f} frames late at the end"


def test_a_sound_python_pushes_keeps_a_cushion_and_rides_out_a_held_lock(mixer):
    """A web page's sound waits for Python's lock: when blooms switch the lock is held for a while and a clip's sound
    ran dry about 20 times in 30 s (PC 2026-11-21). With a cushion of two blocks it plays once three are queued, and
    a push two blocks late is no gap."""
    s = mixer.add_source(tracks=("stream",))
    mixer.cushion(s, BLOCK * 2)
    tap = mixer.add_tap([0])
    for _ in range(3):
        mixer.push(s, tone(0.5))
        mixer.tick(1)
    blocks = take_all(mixer, tap, 1)
    assert [np.allclose(b[1], 0.5) for b in blocks] == [False, False, True]  # waited for the cushion
    for t in range(60):
        if t % 20 not in (5, 6):  # now and then Python is held two blocks...
            mixer.push(s, tone(0.5, BLOCK * (3 if t % 20 == 7 else 1)))  # ...then catches up
        mixer.tick(1)
    assert mixer.levels(s)[3] == 0
    assert all(np.allclose(b[1], 0.5) for b in take_all(mixer, tap, 1))


def test_a_phones_sound_kept_well_ahead_rides_out_a_long_hold(mixer):
    """A tester's 4 GB PC (2026-11-27): the phone's sound ran dry up to 40 times in 30 s with Python held up far
    longer than four blocks. It is late with its pictures anyway, so it keeps that quarter second queued here: ten
    blocks with nothing pushed is no gap, and what was late fills the queue again."""
    s = mixer.add_source(tracks=("stream",))
    mixer.cushion(s, BLOCK * 11)
    tap = mixer.add_tap([0])
    for _ in range(12):
        mixer.push(s, tone(0.5))
        mixer.tick(1)
    blocks = take_all(mixer, tap, 1)
    assert [np.allclose(b[1], 0.5) for b in blocks] == [False] * 11 + [True]  # plays once the cushion is in
    for t in range(200):
        held = t % 50 in range(5, 15)  # Python held for ten blocks...
        if not held:
            mixer.push(s, tone(0.5, BLOCK * (11 if t % 50 == 15 else 1)))  # ...then all of it comes at once
        mixer.tick(1)
    assert mixer.levels(s)[3] == 0  # never ran dry
    assert all(np.allclose(b[1], 0.5) for b in take_all(mixer, tap, 1))


def test_levels_and_a_full_tap_drops_its_oldest(mixer):
    s = mixer.add_source(gain=0.5, tracks=("stream",))
    tap = mixer.add_tap([0])
    play(mixer, {s: 0.5}, 70)
    peak, rms, level, _ = mixer.levels(s)
    assert peak == pytest.approx(20 * np.log10(0.25), abs=0.01) and rms == pytest.approx(peak, abs=0.01)
    assert level == pytest.approx(0.25, abs=0.001)
    blocks = take_all(mixer, tap, 1)
    assert len(blocks) == 64 and blocks[0][0] == 6 and blocks[-1][2] == 6


def test_a_sound_file_plays_straight_from_the_engines_player(mixer, files):  # noqa: F811
    player = sprigcore.MediaPlayer(playing=True)
    try:
        player.set_file(str(files["sound"]), video=False, playing=True)
        player.control(sprigcore.MEDIA_START)
        s = mixer.add_source(tracks=("stream",))
        mixer.link_media(s, player)
        tap = mixer.add_tap([0])
        heard = 0.0
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and heard < 0.01:
            time.sleep(BLOCK / 48000)
            mixer.tick(1)
            for _, data, _ in take_all(mixer, tap, 1):
                heard = max(heard, float(np.abs(data).max()))
        assert heard > 0.01
        mixer.link_media(s, None)  # unlinked before the player goes
    finally:
        player.close()


def test_the_clocked_mixer_mixes_on_its_own(player_lib):  # noqa: F811
    m = sprigcore.SoundMixer(clocked=True)
    try:
        s = m.add_source(tracks=("stream",))
        tap = m.add_tap([0])
        start = m.wait(-1, 1000)
        for _ in range(8):
            m.push(s, tone(0.25))
        now = m.wait(start + 5, 1000)
        assert now > start + 5
        assert any(np.allclose(data, 0.25) for _, data, _ in take_all(m, tap, 1))
        with pytest.raises(sprigcore.NativeError):
            m.tick(1)  # it keeps its own time
    finally:
        m.close()


def test_a_sound_system_pause_is_not_choppy_sound():
    """PipeWire restarting gave nothing for about 2 s: that's a pause, not "delivers only ~38,000 of 48,000 (choppy
    sound)" (Lichen, 0.6 build 5)."""
    from sprigcast.audio.native_mixer import SlowDevice

    watch, said, frames, t = SlowDevice(), [], 0, 0.0
    for _ in range(50):  # 5 s at the full rate
        t += 0.1
        frames += 4800
        said.append(watch.feed(t, frames, 48000))
    for _ in range(20):  # 2 s of nothing
        t += 0.1
        said.append(watch.feed(t, frames, 48000))
    for _ in range(120):  # 12 s at the full rate again
        t += 0.1
        frames += 4800
        said.append(watch.feed(t, frames, 48000))
    assert "paused" in said and "started" not in said and "reopen" not in said
    assert 1.9 <= watch.paused_s <= 2.2


def _paused(caplog, monkeypatch, said, was_gone=False):
    """What the log says when a live mic gave nothing for 1.6 s, with the engine's own account of it."""
    import logging

    from sprigcast.audio import native_mixer
    from sprigcast.core import awake

    monkeypatch.setattr(awake, "held", lambda: True)
    monkeypatch.setattr(native_mixer, "SYSTEM_NAME", "Windows")
    mixer = native_mixer.NativeMixer.__new__(native_mixer.NativeMixer)
    source = SimpleNamespace(id="mic")
    capture = SimpleNamespace(pause=lambda: said) if said != "older engine" else SimpleNamespace()
    sound = SimpleNamespace(id=1, capture_key=("Mic", 0), was_gone=was_gone, capture=capture)
    caplog.clear()
    with caplog.at_level(logging.INFO):
        for now, frames in ((0.0, 4800), (0.1, 9600), (1.7, 14400)):
            assert not mixer._watch_speed(source, sound, now, {"frames": frames, "rate": 48000, "device": "Mic"})
    return [r.getMessage() for r in caplog.records]


def test_a_sound_gap_says_whose_doing_it_was(caplog, monkeypatch):
    """Mike's mic and capture card both stopped for 1.6 s while live, and the log couldn't say why (0.7 build 17)."""
    def said(*pause, **how):
        return _paused(caplog, monkeypatch, pause if pause else "older engine", **how)

    start = "sound mic: Mic gave nothing for 1.6 s, then went on "
    assert said(1, 1.6, 0.012, 0.0) == [start + "(Windows passed on no sound; SprigCast looked all the while, at most "
                                                "12 ms apart; the device itself recorded nothing meanwhile)"]
    assert said(1, 1.6, 0.012, 1.5) == [start + "(Windows passed on no sound; SprigCast looked all the while, at most "
                                                "12 ms apart; 1.5 s it recorded meanwhile never came)"]
    assert said(1, 1.6, 1.58, 1.1) == [start + "(this computer was too busy: SprigCast's reader got no turn for 1.6 s; "
                                               "1.1 s it recorded meanwhile never came)"]
    assert said(1, 1.6, -1.0, -1.0) == [start + "(its sound system paused)"] == said()
    assert said(1, 1.6, 0.01, 0.0, was_gone=True) == [start + "(its device was gone, then came back)"]


def test_the_engine_tells_a_capture_s_pauses():
    """Each pause is told once, and a capture that never paused has none."""
    m = sprigcore.SoundMixer(clocked=True)
    try:
        capture = m.capture(m.add_source(tracks=("stream",)), sprigcore.CAPTURE_TEST_TONE)
        try:
            deadline = time.monotonic() + 5
            while capture.stats()["frames"] < 4800 and time.monotonic() < deadline:
                time.sleep(0.02)
            assert capture.pause() is not None and capture.pause()[0] == 0
        finally:
            capture.close()
    finally:
        m.close()


def test_a_late_look_is_no_sound_gap(caplog, monkeypatch):
    """Python looked 1.6 s late while the engine had the mic's sound all along: nothing was missing, nothing is said."""
    assert _paused(caplog, monkeypatch, (0, 0.0, -1.0, -1.0)) == []


def test_choppy_sound_is_still_said():
    from sprigcast.audio.native_mixer import SlowDevice

    watch, said, frames, t = SlowDevice(), [], 0, 0.0
    for _ in range(150):  # 15 s at about 75%
        t += 0.1
        frames += 3600
        said.append(watch.feed(t, frames, 48000))
    assert "reopen" in said  # slow: said, then opened again


def test_a_device_hovering_at_the_line_is_said_once():
    """A VM's mic at about 43,100 of 48,000 (just under 90%) flipped "choppy sound" and "full rate again" 19 times in
    6.7 s (Lichen, Ubuntu VM, build 10): it's said once, and back only at 95%."""
    import random

    from sprigcast.audio.native_mixer import SlowDevice

    random.seed(3)
    watch, said, frames, t = SlowDevice(), [], 0, 0.0
    for _ in range(600):  # 60 s between 88% and 90.5%
        t += 0.1
        frames += int(4800 * random.uniform(0.88, 0.905))
        said.append(watch.feed(t, frames, 48000))
    spoken = [w for w in said if w]
    assert spoken == ["reopen"]  # said once (opened again), never "full rate again" in between
    for _ in range(150):  # then the full rate: back, once
        t += 0.1
        frames += 4800
        said.append(watch.feed(t, frames, 48000))
    assert said.count("recovered") == 1


def test_a_device_steady_at_a_short_rate_is_opened_again_once_only():
    """A VM's sound card at a steady ~43,200 of 48,000 (Lichen, build 15): opened again 5 times in a 20-minute soak,
    each a real gap. After one reopen that changed nothing it's left as it is."""
    import random

    from sprigcast.audio.native_mixer import SlowDevice

    random.seed(5)
    watch, said, frames, t = SlowDevice(), [], 0, 0.0
    for step in range(12000):  # 20 min at 89-91%, now and then a second or two at the full rate
        t += 0.1
        burst = step % 1500 < 20
        frames += 4800 if burst else int(4800 * random.uniform(0.89, 0.91))
        said.append(watch.feed(t, frames, 48000))
    assert said.count("reopen") == 1 and said.count("steady") == 1, [w for w in said if w]
    assert "gave up" not in said


def test_a_device_wandering_just_under_its_rate_is_opened_again_once_only():
    """Lichen, build 16, 20-minute soak: desktop sound wandering 85-90% of 48,000 (42,579, 40,984, 43,007, 43,200)
    was opened again 4 times and the mic twice, since each share was more than 0.03 from the one before. One reopen
    that didn't bring it back is enough."""
    from sprigcast.audio.native_mixer import SlowDevice

    shares = (0.89, 0.85, 0.90, 0.84, 0.88)
    watch, said, frames, t = SlowDevice(), [], 0, 0.0
    for step in range(12000):  # 20 min, polled 10 times a second; the share moves each minute between 84% and 90%
        t += 0.1
        share = shares[step // 600 % len(shares)]
        frames += int(4800 * share)
        said.append(watch.feed(t, frames, 48000))
    assert said.count("reopen") == 1 and said.count("steady") == 1, [w for w in said if w]


def test_a_device_far_under_its_rate_and_no_better_after_a_reopen_is_left(monkeypatch):
    """Lichen, build 18 under soak load: a VM's mic at 71%, then 61%, 59%, 52% over three reopens, each a gap.
    Opened again once and no better: left as it is. One a reopen helps is tried again (up to SLOW_REOPENS)."""
    from sprigcast.audio.native_mixer import SLOW_REOPENS, SlowDevice

    def run(shares):
        watch, said, frames, t = SlowDevice(), [], 0, 0.0
        for share in shares:  # a minute each, polled 10 times a second
            for _ in range(600):
                t += 0.1
                frames += int(4800 * share)
                said.append(watch.feed(t, frames, 48000))
        return [w for w in said if w]

    worse = run((0.71, 0.61, 0.59, 0.52, 0.52))
    assert worse.count("reopen") == 1 and worse.count("no better") == 1, worse
    better = run((0.40, 0.55, 0.70, 0.75, 0.75, 0.75))  # each reopen helps a little: tried every time
    assert better.count("reopen") == SLOW_REOPENS and "no better" not in better, better
    monkeypatch.setenv("SPRIGCAST_SLOW_DEVICE_TRY_ALL", "1")
    assert run((0.71, 0.61, 0.59, 0.52, 0.52)).count("reopen") == SLOW_REOPENS


def test_a_device_back_at_its_rate_a_good_while_is_tried_afresh():
    from sprigcast.audio.native_mixer import RECOVERED_FOR_S, SlowDevice

    watch, said, frames, t = SlowDevice(), [], 0, 0.0

    def run(seconds, share):
        nonlocal frames, t
        for _ in range(int(seconds * 10)):
            t += 0.1
            frames += int(4800 * share)
            said.append(watch.feed(t, frames, 48000))

    run(150, 0.86)  # opened again once, then steady
    run(RECOVERED_FOR_S + 30, 1.0)  # back at its rate 10 minutes
    run(30, 0.86)  # a new spell: opened again once more
    assert said.count("reopen") == 2 and said.count("steady") == 1, [w for w in said if w]


def test_a_sounds_filters_rest_while_nobody_hears_it_and_ease_back_in(mixer, caplog):
    """Next-level item 19: muted, its filters aren't run (what they'd make is silenced anyway); heard again, they
    run from the next block, eased in over it."""
    caplog.set_level("INFO")
    s = mixer.add_source(tracks=("stream",))
    mixer.set_filters(s, [(sprigcore.FILTER_GAIN, 0, (20 * np.log10(2.0),))])  # twice as loud
    tap = mixer.add_tap([0])
    play(mixer, {s: 0.2}, 3)
    assert np.allclose(take_all(mixer, tap, 1)[-1][1][0], 0.4, atol=1e-3)
    mixer.set_source(s, gain=0.0, tracks=("stream",))
    play(mixer, {s: 0.2}, 10)
    assert np.allclose(take_all(mixer, tap, 1)[-1][1][0], 0.0)
    mixer.set_source(s, gain=1.0, tracks=("stream",))
    play(mixer, {s: 0.2}, 3)
    blocks = take_all(mixer, tap, 1)
    first = blocks[0][1][0]
    assert first[0, 0] == 0.0 and first[-1, 0] == pytest.approx(0.4, abs=1e-3)  # eased in over the first block
    assert np.allclose(blocks[-1][1][0], 0.4, atol=1e-3)  # then the filters' sound, as before
    sprigcore.drain_log()
    assert any("filters rest" in r.getMessage() for r in caplog.records)


def test_a_sounds_filters_rest_through_long_silence_and_its_sound_comes_back_whole(mixer):
    s = mixer.add_source(tracks=("stream",))
    mixer.set_filters(s, [(sprigcore.FILTER_GAIN, 0, (20 * np.log10(2.0),))])
    tap = mixer.add_tap([0])
    play(mixer, {s: 0.0}, 120)  # over 2 s of silence going in
    take_all(mixer, tap, 1)
    play(mixer, {s: 0.2}, 2)
    blocks = take_all(mixer, tap, 1)
    assert np.allclose(blocks[0][1][0], 0.4, atol=1e-3)  # no easing after silence: the first sound comes whole


def test_silence_hint_names_the_console_only_for_a_capture_cards_sound():
    """Mike's log (2026-12-16) gave the capture-card and the microphone hint together for both his devices."""
    from sprigcast.audio.native_mixer import _card_sound

    assert _card_sound("Digital Audio Interface (fifine Audio Capture)")
    assert not _card_sound("Microphone (fifine Microphone)") and not _card_sound(None)


def test_a_held_back_mixer_keeps_the_sound_as_long_as_the_picture(player_lib, monkeypatch):  # noqa: F811
    """Held back 1.5 s (a busy PC), the clocked mixer used to skip those blocks: pictures are numbered by the clock,
    so all the sound after it came earlier than its picture for the rest of the stream (Mikedog151's VOD, build 19:
    "the sound is ahead of the video ... most noticeable at the end"). That time now goes out as silence."""
    monkeypatch.setenv("SPRIGCAST_MIXER_HOLD_MS", "1500")
    m = sprigcore.SoundMixer(clocked=True)
    try:
        start_at = time.monotonic()
        m.wait(-1, 1000)
        time.sleep(2.5)
        ticks = m.wait(-1, 1000)
        elapsed = time.monotonic() - start_at
        expected = elapsed * 48000 / BLOCK
        assert ticks == pytest.approx(expected, abs=0.25 * 48000 / BLOCK)  # within 250 ms; skipping lost 1.5 s
    finally:
        m.close()


@pytest.mark.parametrize("held_ms", [60, 300, 1500, 0])
def test_a_files_sound_is_back_on_its_clock_after_a_gap(player_lib, tmp_path, monkeypatch, held_ms):  # noqa: F811
    """Dew's fault run on 0.7 test build 13: a file's beeps came 31 ms early before Sapwood started again and 60 ms
    late from then on. Anything within 80 ms of the file's clock was good enough, for good. This file's loudness says
    how far into it you are, so each block can be put next to the moment it was mixed for. (0: nothing held up, but the file's own sound stops
    for 0.3 s, as when its decoder waits for the graphics card.)"""
    path, long_s = tmp_path / "ramp.wav", 8
    with wave.open(str(path), "wb") as f:
        f.setnchannels(2)
        f.setsampwidth(2)
        f.setframerate(48000)
        f.writeframes((np.arange(48000 * long_s) / (48000 * long_s) * 32767).astype("<i2").repeat(2).tobytes())
    monkeypatch.setenv("SPRIGCAST_MIXER_HOLD_MS", str(held_ms))
    player = sprigcore.MediaPlayer(playing=True)
    player.set_options(False, False, True, 1.0)
    player.set_file(str(path), False, True)
    player.control(sprigcore.MEDIA_START)
    ready_by = time.monotonic() + 5
    while not player.read_audio(BLOCK).any() and time.monotonic() < ready_by:
        time.sleep(0.005)
    m = sprigcore.SoundMixer(clocked=True)
    try:
        source = m.add_source(gain=1.0, tracks=("stream",))
        tap = m.add_tap([sprigcore.MIXER_TRACKS.index("stream")])
        m.link_media(source, player)
        end, came = time.monotonic() + held_ms / 1000 + 1.2, []
        while time.monotonic() < end:
            time.sleep(0.02)
            if not held_ms:
                m.link_media(source, player, asleep=0.6 < end - time.monotonic() < 0.9)
            while (got := m.take(tap, 1)) is not None:
                came.append(got)
        off = {}  # block number -> how far the file is behind (or before) that block's own time
        for number, blocks, _dropped in came:
            first = float(np.asarray(blocks).reshape(-1, 2)[0, 0])
            if first > 0.0005:
                off[number] = number * BLOCK / 48000 - first * long_s
        before = np.median([v for n, v in off.items() if n < 20])
        last = sorted(off)[-20:]
        assert np.median([off[n] for n in last]) == pytest.approx(before, abs=0.015)
    finally:
        m.close()
        player.close()


def test_a_sound_keeps_its_time_after_the_feeder_was_held_up(player_lib):  # noqa: F811
    """Dew's fault run on 0.7 test build 12: Python stood still for about 8 blocks as the engine started again, only 4
    were read of each sound, and a plugin's beeps came 85 ms late from then on."""
    from sprigcast.audio.native_mixer import CATCH_UP, MISSED_MOST, NativeMixer

    class Counting:
        id, kind, name = "beeps", "plugin", "Beeps"
        settings, muted, audio_chain, on_program = {}, False, None, True
        gain = 1.0
        read = 0

        def read_block(self, n):
            self.read += 1
            return np.full((n, 2), 0.001 * self.read, np.float32)

    source = Counting()
    mixer = NativeMixer(lambda levels: None, clocked=False)
    try:
        mixer.set_sources([source])
        pushed = []
        mixer._push, plain = lambda *a, **k: (pushed.append(source.read + 1), plain(*a, **k)), mixer._push
        mixer._feed(1)
        assert source.read == 1
        mixer._feed(8)
        assert source.read == 9 and pushed == [1] + list(range(10 - CATCH_UP, 10))  # the newest are what plays
        mixer._feed(1000)  # asleep for long: it goes on from about where it was
        assert source.read == 9 + MISSED_MOST + CATCH_UP
    finally:
        mixer.close() if hasattr(mixer, "close") else mixer.stop()


def test_a_sleeping_sound_is_not_read_until_it_wakes(player_lib):  # noqa: F811
    """Off screen costs nothing (user 2026-12-09, Maple's Mac Test garden): a source the engine put to sleep makes no
    sound, so once its silence is said it isn't read; a web page still is (kept running, it can play while hidden)."""

    class Plugin:
        gain, settings = 1.0, {}

        def __init__(self, sid, kind="alerts"):
            self.id, self.kind, self.asleep, self.level, self.reads = sid, kind, True, 0.0, 0

        def read_block(self, n):
            self.reads += 1
            return np.full((n, 2), self.level, np.float32)

    from sprigcast.audio.native_mixer import NativeMixer

    alert, page = Plugin("alert"), Plugin("page", "browser")
    mixer = NativeMixer(lambda levels: None, clocked=False)
    mixer.set_sources([alert, page])
    for _ in range(20):
        mixer.tick()
    assert alert.reads <= 2 and page.reads == 20
    alert.asleep, alert.level = False, 0.5
    heard = []
    mixer.add_tap(heard.append, ("stream",))
    for _ in range(6):
        mixer.tick()
    assert alert.reads >= 6 and max(float(np.abs(b).max()) for b in heard) > 0.4  # heard as soon as it wakes


def test_a_page_nothing_feeds_is_looked_at_now_and_then_not_on_every_block(monkeypatch):
    """Thirty silent or sleeping pages took two thirds of the sound thread's Python, looked at in full on every block
    (the user's garden, 2027-01-02). A page that gets something to feed it is seen on the very next one."""
    from sprigcast.audio import native_mixer as nm

    monkeypatch.delenv("SPRIGCAST_SOUND_LOOK_ALWAYS", raising=False)

    class Page:
        id, kind, audio_chain, asleep, gain, feeds = "page", "browser", None, False, 1.0, None

        def __init__(self):
            self.settings = {"volume_db": 0.0}

        def page_sound(self):
            return self.feeds

        def read_block(self, n):
            return np.zeros((n, 2), np.float32)

    mixer = nm.NativeMixer(lambda levels: None)  # never started: its blocks are fed by hand
    looks = []
    settings = mixer._settings
    monkeypatch.setattr(mixer, "_settings", lambda source: (looks.append(source.id), settings(source))[1])
    try:
        page = Page()
        mixer.set_sources([page])
        mixer._feed(1)
        looks.clear()
        for _ in range(nm.LOOK_EVERY * 4):
            mixer._feed(1)
        assert len(looks) == 4
        sound = mixer._known[id(page)]
        assert mixer._as_it_was(page, sound)
        page.feeds = object()
        assert not mixer._as_it_was(page, sound)
        page.feeds = None
        page.settings["volume_db"] = -6.0
        assert not mixer._as_it_was(page, sound)
    finally:
        mixer._engine.close()
