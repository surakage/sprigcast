"""A phone's own stream into the engine (/mnt/project-files/oak/phone-direct-stream.md): hardware H.264 and AAC in
MPEG-TS, relayed by phone_server to a loopback socket the engine's player opens as a live input. A turn sends a new
size inside the same stream (Hawthorn, Briar 2026-12-09): the player takes it without opening again."""

from __future__ import annotations

import io
import socket
import time
from fractions import Fraction

import numpy as np
import pytest
from test_native_media import (
    player_lib,  # noqa: F401 (builds or finds the engine's media library)
)

from sprigcast import sprigcore

PHONE_OPTIONS = "analyzeduration=0:probesize=32768:fflags=nobuffer"


def _wait(check, seconds=8.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if check():
            return True
        time.sleep(0.02)
    return check()


def _listen(player, seconds: float) -> None:
    """As the mixer does while the leaf is shown: its sound asked for all along (here a frame at a time, so what
    waits isn't taken). Sound nobody asks for isn't kept."""
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        player.read_audio(1)
        time.sleep(0.05)


@pytest.fixture
def devices(player_lib):  # noqa: F811
    if not sprigcore.camera_ready():
        pytest.skip("FFmpeg's input devices (libavdevice) aren't here")
    return True


def _ts(w: int, h: int, count: int, level: int, sound: bool = True, start: int = 0, hevc: bool = False) -> bytes:
    """MPEG-TS as a phone sends it: H.264 (or HEVC) with no B-frames, headers before each keyframe, AAC 48 kHz."""
    import av

    out = io.BytesIO()
    box = av.open(out, "w", format="mpegts")
    video = box.add_stream("libx265" if hevc else "libx264", rate=30)
    video.width, video.height, video.pix_fmt = w, h, "yuv420p"
    if hevc:
        video.options = {"preset": "ultrafast", "tune": "zerolatency",
                         "x265-params": "keyint=15:bframes=0:repeat-headers=1:log-level=none"}
    else:
        video.options = {"preset": "ultrafast", "tune": "zerolatency", "bframes": "0",
                         "x264-params": "keyint=15:repeat-headers=1"}
    audio = box.add_stream("aac", rate=48000) if sound else None
    for i in range(count):
        img = np.full((h, w, 3), level, np.uint8)
        frame = av.VideoFrame.from_ndarray(img, format="rgb24").reformat(format="yuv420p")
        frame.pts = start + i
        frame.time_base = Fraction(1, 30)
        for packet in video.encode(frame):
            box.mux(packet)
        if audio is not None:
            t = (np.arange(1600) + (start + i) * 1600) / 48000.0
            tone = (0.25 * np.sin(2 * np.pi * 440 * t)).astype(np.float32)
            samples = np.repeat(tone, 2)[None, :]
            a = av.AudioFrame.from_ndarray(samples, format="flt", layout="stereo")
            a.sample_rate, a.pts, a.time_base = 48000, (start + i) * 1600, Fraction(1, 48000)
            for packet in audio.encode(a):
                box.mux(packet)
    for packet in video.encode(None):
        box.mux(packet)
    if audio is not None:
        for packet in audio.encode(None):
            box.mux(packet)
    box.close()
    return out.getvalue()


def _open(player):
    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen(2)
    server.settimeout(5)
    player.set_device("mpegts", [(f"tcp://127.0.0.1:{server.getsockname()[1]}", PHONE_OPTIONS)])
    conn, _addr = server.accept()
    return server, conn


def test_a_phone_stream_shows_and_takes_a_turn_without_opening_again(devices):
    player = sprigcore.MediaPlayer(playing=True)
    player.set_decode(True)  # asked to decode on the card: falls back to the CPU where there is none
    server = conn = None
    try:
        server, conn = _open(player)
        conn.sendall(_ts(320, 176, 30, 200))
        assert _wait(lambda: (player.info().width, player.info().height) == (320, 176)), player.info()
        before = player.info().decoded
        conn.sendall(_ts(176, 320, 30, 60, start=30))  # turned: a new size, same stream
        assert _wait(lambda: (player.info().width, player.info().height) == (176, 320)), player.info()
        info = player.info()
        assert not info.faulted and info.status_text == "ok", info.status_text
        assert info.decoded > before  # the same reader carried on
    finally:
        player.close()
        for s in (conn, server):
            if s is not None:
                s.close()


def test_a_phone_streams_sound_plays_as_it_comes(devices):
    """The phone's sound (AAC in the same TS) is kept for a live input of this kind, played as it comes with at most
    0.36 s waiting (a camera's stays out)."""
    player = sprigcore.MediaPlayer(playing=True)
    server = conn = None
    try:
        server, conn = _open(player)
        conn.sendall(_ts(320, 176, 60, 120))
        got = []
        assert _wait(lambda: got.append(float(np.abs(player.read_audio(960)).max())) or got[-1] > 0.1), max(got)
        time.sleep(0.5)  # nothing read meanwhile: what waits stays short
        waiting = 0
        while float(np.abs(player.read_audio(480)).max()) > 0 and waiting < 100:
            waiting += 1
        assert waiting * 480 / 48000 <= 0.4, waiting  # 60 ms start wait + at most 0.3 s more
    finally:
        player.close()
        for s in (conn, server):
            if s is not None:
                s.close()


def test_a_phones_sound_counts_what_it_dropped_ran_dry_or_lost(devices, caplog):
    """Static on the iPhone's sound (Hawthorn 2026-12-09): every 10 s the engine logs how many pieces it dropped for
    being late, how often it ran dry and how many holes the times had, so a log says where the sound broke."""
    player = sprigcore.MediaPlayer(playing=True)
    server = conn = None
    try:
        server, conn = _open(player)
        conn.sendall(_ts(320, 176, 60, 120))
        assert _wait(lambda: float(np.abs(player.read_audio(960)).max()) > 0.1)
        for _ in range(40):  # read past the end: it runs dry
            player.read_audio(960)
        _listen(player, 10.2)  # what waits isn't taken: the next pieces are dropped for being late, and the report is due
        conn.sendall(_ts(320, 176, 60, 120, start=300))  # a hole in the times: 240 frames skipped
        lines = []

        def reported():
            sprigcore.drain_log()
            lines.extend(r.getMessage() for r in caplog.records if "a phone's sound" in r.getMessage())
            return bool(lines)

        with caplog.at_level("INFO", logger="sprigcast.native"):
            assert _wait(reported), "no report of the phone's sound"
        line = lines[0]
        assert "ran dry 1 times" in line or "ran dry 2 times" in line, line
        assert "0 holes" not in line, line
        assert "plays once 100 ms waits" in line, line  # ran dry once: the wait grew by 40 ms (a busy Mac's stall)
    finally:
        player.close()
        for s in (conn, server):
            if s is not None:
                s.close()


def test_sound_sent_before_it_first_plays_is_told_apart_from_late_pieces(devices, caplog):
    """An iPhone's share start (Hawthorn 2026-12-09): 4.16 s came at once before anything played, and the log called
    it 195 pieces "dropped for being late". Sent before anyone listened, it's dropped (sound stays with the picture)
    but said as such, with the longest wait between pieces and the least sound waiting, so a log tells a network
    stall from too small a cushion."""
    player = sprigcore.MediaPlayer(playing=True)
    server = conn = None
    try:
        server, conn = _open(player)
        _listen(player, 0.05)
        conn.sendall(_ts(320, 176, 60, 120))  # 2 s at once, before anything played
        lines = []

        def reported():
            player.read_audio(480)
            sprigcore.drain_log()
            lines.extend(r.getMessage() for r in caplog.records if "a phone's sound" in r.getMessage())
            return bool(lines)

        with caplog.at_level("INFO", logger="sprigcast.native"):
            _listen(player, 10.2)
            conn.sendall(_ts(320, 176, 60, 30, start=200))
            assert _wait(reported, 5), "no report of the phone's sound"
        line = lines[0]
        assert ", 0 dropped for being late" in line and "sent before it was played dropped" in line, line
        assert " 0 sent before" not in line, line
        assert "longest between pieces" in line and "least waiting" in line, line
    finally:
        player.close()
        for s in (conn, server):
            if s is not None:
                s.close()


def test_a_phones_sound_a_little_behind_catches_up_without_a_gap(devices):
    """A backlog under the ceiling (a stall, clocks drifting) plays 1% fast instead of dropping 21 ms pieces, each a
    blip you hear (Hawthorn 2026-12-09)."""
    player = sprigcore.MediaPlayer(playing=True)
    server = conn = None
    try:
        server, conn = _open(player)
        conn.sendall(_ts(320, 176, 30, 120))  # 1 s of a steady tone at once: what waits is cut to the ceiling
        _listen(player, 1.5)  # all of it arrives: a backlog over the start wait
        blocks = []
        for _ in range(30):
            block = player.read_audio(480)
            if float(np.abs(block).max()) == 0:
                break
            blocks.append(block)
        sound = np.concatenate(blocks)
        left = sound[:, 0] if sound.ndim == 2 else sound[0::2]
        assert len(left) > 9600, len(left)  # over 0.2 s played, most of it fast (the backlog)
        # a 440 Hz tone at 0.25: no step between neighbours bigger than a sine's own (no piece cut out)
        assert float(np.abs(np.diff(left[2000:-2000])).max()) < 0.03, "a gap or a jump in the tone"
    finally:
        player.close()
        for s in (conn, server):
            if s is not None:
                s.close()


def _left(player, blocks=60):
    got = [player.read_audio(480) for _ in range(blocks)]
    sound = np.concatenate(got)
    return sound[:, 0] if sound.ndim == 2 else sound[0::2]


def test_a_phones_sound_fades_where_it_stops_and_starts_again(devices):
    """Sound that stops mid-wave (the phone's next piece late) fades out over 5 ms, and fades in when it comes again,
    instead of a cut to zero and a burst from zero: each a click (Hawthorn 2026-12-09, recorded at a stop)."""
    player = sprigcore.MediaPlayer(playing=True)
    server = conn = None
    try:
        server, conn = _open(player)
        stream = _ts(320, 176, 90, 120)
        half = len(stream) // 2 // 188 * 188  # whole TS packets: the sound stops mid-tone
        conn.sendall(stream[:half])
        _listen(player, 1.5)
        left = _left(player)
        loud = np.flatnonzero(np.abs(left) > 0.2)
        assert loud.size, "no sound"
        end = np.flatnonzero(left)[-1]
        assert float(np.abs(left[end - 4:end + 1]).max()) < 0.02, left[end - 10:end + 1]  # faded, not cut mid-wave
        conn.sendall(stream[half:])
        _listen(player, 1.5)
        left = _left(player)
        start = np.flatnonzero(left)[0]
        assert float(np.abs(left[start:start + 20]).max()) < 0.05, left[start:start + 20]
    finally:
        player.close()
        for s in (conn, server):
            if s is not None:
                s.close()



def test_a_track_that_turns_up_later_opens_the_stream_again(devices):
    """A phone that starts without sound and adds it later (its PMT gains the track) is opened again so the sound
    is heard, instead of the track being left out until the leaf restarts (Dew 2026-12-09)."""
    player = sprigcore.MediaPlayer(playing=True)
    server = conn = None
    try:
        server, conn = _open(player)
        conn.sendall(_ts(320, 176, 30, 200, sound=False))
        assert _wait(lambda: player.info().width == 320)
        server.settimeout(10)
        for i in range(12):  # sound from here on; the reopen connects again and gets the rest
            chunk = _ts(320, 176, 30, 120, start=30 * (i + 1))
            try:
                conn.sendall(chunk)
            except OSError:  # it let go: opened again
                conn.close()
                conn, _ = server.accept()
                conn.sendall(chunk)
            player.read_audio(1)
            time.sleep(0.4)
        heard = []
        assert _wait(lambda: heard.append(float(np.abs(player.read_audio(960)).max())) or heard[-1] > 0.1, 3), max(heard)
    finally:
        player.close()
        for s in (conn, server):
            if s is not None:
                s.close()


def test_a_hidden_phone_leafs_sound_isnt_kept(devices, caplog):
    """Sound nobody asks for (the leaf's bloom not shown) isn't kept or counted as late, and starts fresh when asked
    for (Dew 2026-12-09: "470 pieces, 470 dropped for being late" every 10 s while hidden)."""
    player = sprigcore.MediaPlayer(playing=True)
    server = conn = None
    try:
        server, conn = _open(player)
        conn.sendall(_ts(320, 176, 60, 120))
        time.sleep(1.0)  # nobody listens
        assert float(np.abs(player.read_audio(4800)).max()) == 0  # nothing kept: starts with the next piece
        conn.sendall(_ts(320, 176, 30, 120, start=60))
        heard = []
        assert _wait(lambda: heard.append(float(np.abs(player.read_audio(960)).max())) or heard[-1] > 0.1), max(heard)
    finally:
        player.close()
        for s in (conn, server):
            if s is not None:
                s.close()


def test_a_phone_stream_in_hevc_shows_and_turns(devices):
    """\"mpegts-hevc\": HEVC instead of H.264 in the same stream, about 40% fewer bits for the same picture (less
    Wi-Fi and phone battery). The engine decodes it the same way (on the card where there is one), turns included."""
    player = sprigcore.MediaPlayer(playing=True)
    player.set_decode(True)
    server = conn = None
    try:
        server, conn = _open(player)
        conn.sendall(_ts(320, 176, 30, 200, hevc=True))
        assert _wait(lambda: (player.info().width, player.info().height) == (320, 176)), player.info()
        conn.sendall(_ts(176, 320, 30, 60, start=30, hevc=True))
        assert _wait(lambda: (player.info().width, player.info().height) == (176, 320)), player.info()
        assert player.info().status_text == "ok"
    finally:
        player.close()
        for s in (conn, server):
            if s is not None:
                s.close()


def test_the_report_says_how_far_behind_its_picture_the_phones_sound_plays(devices, caplog):
    """Picture and sound on the stream's one clock (next-level phone item 2): while the leaf is shown and heard, the
    10 s report says how far behind its picture the sound plays, so lip sync can be checked from a log."""
    import re
    import threading

    player = sprigcore.MediaPlayer(playing=True)
    server = conn = None
    stop = threading.Event()
    try:
        server, conn = _open(player)
        pieces = [_ts(320, 176, 30, 120, start=30 * i) for i in range(12)]

        def send():
            for piece in pieces:  # a second of stream each second, as a phone sends it (in bursts)
                if stop.is_set():
                    return
                conn.sendall(piece)
                time.sleep(1.0)

        sender = threading.Thread(target=send, daemon=True)
        sender.start()
        lines = []
        end = time.monotonic() + 14
        with caplog.at_level("INFO", logger="sprigcast.native"):
            while time.monotonic() < end and not lines:
                player.read_audio(960)  # heard, as the mixer asks
                player.video_frame()  # shown, as the engine asks
                time.sleep(0.02)
                sprigcore.drain_log()
                lines = [r.getMessage() for r in caplog.records if "behind its picture" in r.getMessage()]
        assert lines, "no lip sync in the phone's sound report"
        found = re.search(r"about (-?\d+) ms behind its picture \(at most (-?\d+) ms\)", lines[0])
        assert found, lines[0]
        assert -200 <= int(found.group(1)) <= 1500 and int(found.group(2)) <= 1500, lines[0]
    finally:
        stop.set()
        player.close()
        for s in (conn, server):
            if s is not None:
                s.close()


def _first_kind(player, seconds=6.0) -> str | None:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        picture = player.video_frame()
        if isinstance(picture, tuple):
            return picture[1]
        time.sleep(0.02)
    return None


@pytest.mark.parametrize(("size", "off", "want"), [((720, 1280), False, "I420/709/tv"),  # a tall HD screen
                                                   ((320, 176), False, "I420/601/tv"),  # small: as before
                                                   ((720, 1280), True, "I420/601/tv")])  # the off switch
def test_a_phones_untagged_hd_pictures_are_read_as_hd_colours(devices, monkeypatch, caplog, size, off, want):
    """Next-level phone item 4: Android's encoder often leaves the colours out of its stream. An untagged HD picture
    is read as BT.709 (as players read one), not BT.601, which turned reds and greens a little off on the PC."""
    if off:
        monkeypatch.setenv("SPRIGCAST_NO_PHONE_HD_COLOURS", "1")
    else:
        monkeypatch.delenv("SPRIGCAST_NO_PHONE_HD_COLOURS", raising=False)
    caplog.set_level("INFO", logger="sprigcast.native")
    player = sprigcore.MediaPlayer(playing=True)
    server = conn = None
    try:
        server, conn = _open(player)
        conn.sendall(_ts(size[0], size[1], 45, 90, sound=False))
        assert _first_kind(player) == want
        sprigcore.drain_log()
        said = "don't say their colours; read as HD (BT.709, TV range)" in caplog.text
        assert said == want.startswith("I420/709")
    finally:
        player.close()
        for s in (conn, server):
            if s is not None:
                s.close()


def test_a_phones_health_numbers_say_how_its_pictures_and_sound_are_coming(devices, monkeypatch):
    """Phone item 5: the numbers behind a phone's health line (live, pictures each second, sound waiting, cushion,
    lip sync), counted in the engine; nothing for 2 s is not live. SPRIGCAST_NO_PHONE_HEALTH=1 turns it off."""
    import threading

    player = sprigcore.MediaPlayer(playing=True)
    server = conn = None
    stop = threading.Event()
    try:
        assert player.live_health()["pictures"] == 0  # not a camera or phone yet: all zero
        server, conn = _open(player)
        before = player.live_health()
        assert not before["live"] and before["pictures"] == 0, before
        assert before["since_picture_ms"] == -1 and before["sound_behind_ms"] is None, before
        pieces = [_ts(320, 176, 10, 120, start=10 * i) for i in range(12)]

        def send():
            for piece in pieces:  # a third of a second of stream each third of a second
                if stop.is_set():
                    return
                conn.sendall(piece)
                time.sleep(1 / 3)

        sender = threading.Thread(target=send, daemon=True)
        sender.start()
        end = time.monotonic() + 3.2
        while time.monotonic() < end:
            player.read_audio(960)  # heard, as the mixer asks
            player.video_frame()  # shown, as the engine asks
            time.sleep(0.02)
        now = player.live_health()
        assert now["live"] and now["sound"], now
        assert 15 <= now["fps"] <= 45, now
        assert 0 < now["shown"] <= now["pictures"], now
        assert 0 <= now["since_picture_ms"] < 2000, now
        assert now["cushion_ms"] >= 60, now
        assert now["sound_behind_ms"] is not None and -500 <= now["sound_behind_ms"] <= 1500, now
        sender.join(5)
        time.sleep(2.3)  # nothing more came
        quiet = player.live_health()
        assert not quiet["live"] and quiet["fps"] == 0 and quiet["since_picture_ms"] >= 2000, quiet
        assert quiet["pictures"] >= now["pictures"]  # kept from the start
        monkeypatch.setenv("SPRIGCAST_NO_PHONE_HEALTH", "1")
        assert player.live_health() is None
    finally:
        stop.set()
        player.close()
        for s in (conn, server):
            if s is not None:
                s.close()
