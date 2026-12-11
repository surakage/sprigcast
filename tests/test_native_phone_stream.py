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


def _ts(w: int, h: int, count: int, level: int, sound: bool = True, start: int = 0, hevc: bool = False,
        split: bool = False) -> bytes:
    """MPEG-TS as a phone sends it: H.264 (or HEVC) with no B-frames, headers before each keyframe, AAC 48 kHz.
    split: the left half at `level`, the right half at 255 - level (to see which way a picture is turned)."""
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
        if split:
            img[:, w // 2:] = 255 - level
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


def test_a_phone_stream_that_goes_quiet_opens_again_instead_of_waiting_for_ever(devices, caplog):
    """The stream connects but nothing comes (build 8, S25 HEVC screen share after a turn: the reopened stream sat in
    "reading what the camera gives" for minutes). The open gives up after 6 s and the player connects again (which
    asks the phone for a keyframe), and the picture shows once the phone sends."""
    caplog.set_level("INFO", logger="sprigcast.native")
    player = sprigcore.MediaPlayer(playing=True)
    server = conn = again = None
    try:
        server, conn = _open(player)  # connected, and nothing sent
        server.settimeout(14)
        started = time.monotonic()
        again, _addr = server.accept()
        assert time.monotonic() - started < 13
        again.sendall(_ts(176, 320, 30, 200, hevc=True))
        assert _wait(lambda: (player.info().width, player.info().height) == (176, 320)), player.info()
    finally:
        player.close()
        for s in (again, conn, server):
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


def _crc32_mpeg(data: bytes) -> int:
    crc = 0xFFFFFFFF
    for b in data:
        crc ^= b << 24
        for _ in range(8):
            crc = ((crc << 1) ^ 0x04C11DB7) & 0xFFFFFFFF if crc & 0x80000000 else (crc << 1) & 0xFFFFFFFF
    return crc


def _with_turns(ts: bytes, turns: dict[int, int], pid: int = 0x102) -> bytes:
    """``ts`` with SprigCast's turn-note track added as the iPhone sends it (Hawthorn, PR 1463; phone_turn.h): stream
    type 0x06 with registration "SPRG" in the PMT, and before picture ``n`` of ``turns`` an 8-byte note at its time."""

    def pid_of(p):
        return ((p[1] & 0x1F) << 8) | p[2]

    def payload_at(p):
        afc = (p[3] >> 4) & 3
        at = 4 + (1 + p[4] if afc & 2 else 0)
        return at if afc & 1 else 188

    packets = [ts[i:i + 188] for i in range(0, len(ts) - len(ts) % 188, 188)]
    pmt_pid = video_pid = None
    for p in packets:
        if pid_of(p) == 0 and p[1] & 0x40:
            at = payload_at(p)
            section = p[at + 1 + p[at]:]
            n = ((section[1] & 0x0F) << 8) | section[2]
            body = section[8:3 + n - 4]
            for i in range(0, len(body), 4):
                if body[i] << 8 | body[i + 1]:
                    pmt_pid = ((body[i + 2] & 0x1F) << 8) | body[i + 3]
            break
    out, counter, picture = [], 0, -1
    for p in packets:
        if pid_of(p) == pmt_pid and p[1] & 0x40:
            at = payload_at(p)
            begin = at + 1 + p[at]
            section = bytearray(p[begin:])
            n = ((section[1] & 0x0F) << 8) | section[2]
            i = 12 + (((section[10] & 0x0F) << 8) | section[11])
            while i < 3 + n - 4:
                if section[i] in (0x1B, 0x24):
                    video_pid = ((section[i + 1] & 0x1F) << 8) | section[i + 2]
                i += 5 + (((section[i + 3] & 0x0F) << 8) | section[i + 4])
            body = bytearray(section[:3 + n - 4]) + bytes([0x06, 0xE0 | pid >> 8, pid & 0xFF, 0xF0, 6, 5, 4]) + b"SPRG"
            length = len(body) - 3 + 4
            body[1], body[2] = (body[1] & 0xF0) | length >> 8, length & 0xFF
            body += _crc32_mpeg(bytes(body)).to_bytes(4, "big")
            packet = bytes(p[:begin]) + bytes(body)
            out.append(packet + b"\xff" * (188 - len(packet)))
            continue
        if pid_of(p) == video_pid and p[1] & 0x40:
            picture += 1
            if picture in turns:
                pes = p[payload_at(p):]
                pts = pes[9:14]
                note = bytes([1, turns[picture] & 3, 0, 0]) + (picture + 1).to_bytes(4, "big")
                body = bytes([0x80, 0x80, 5, (pts[0] & 0x0E) | 0x21]) + pts[1:] + note
                pes_packet = b"\x00\x00\x01\xbd" + len(body).to_bytes(2, "big") + body
                stuffing = 184 - len(pes_packet)
                head = bytes([0x47, 0x40 | pid >> 8, pid & 0xFF, 0x30 | counter & 0xF])
                counter += 1
                out.append(head + bytes([stuffing - 1, 0]) + b"\xff" * (stuffing - 2) + pes_packet)
        out.append(p)
    return b"".join(out)


def _each_keyframe(count: int, turns: int) -> dict[int, int]:
    """A note with every keyframe (every 15th picture in _ts), as the phone sends them: what the player reads while
    it opens isn't kept (fflags=nobuffer), so the first picture it decodes is a keyframe with its note before it."""
    return {i: turns for i in range(0, count, 15)}


def test_a_phone_on_its_side_says_so_and_the_player_turns_its_pictures(devices, caplog):
    """The phone sends its pictures as its screen makes them (tall) with a note that a quarter turn clockwise stands
    them upright: the player says the picture is wide, Python's pictures come turned (the right half of what the
    phone sent is the bottom), and turning back upright needs no new size from the phone."""
    caplog.set_level("INFO", logger="sprigcast.native")
    player = sprigcore.MediaPlayer(playing=True)
    server = conn = None
    try:
        server, conn = _open(player)
        conn.sendall(_with_turns(_ts(64, 128, 90, 30, split=True), _each_keyframe(90, 1)))
        assert _wait(lambda: (player.info().width, player.info().height) == (128, 64)), player.info()
        got = None
        deadline = time.monotonic() + 5
        while got is None and time.monotonic() < deadline:
            picture = player.video_frame()
            got = picture if isinstance(picture, tuple) else None
            time.sleep(0.02)
        assert got is not None
        pixels, kind = got
        assert kind.startswith("I420") and pixels.shape == (96, 128)
        y = pixels[:64].astype(int)
        assert y[4:28].mean() < 60 and y[36:60].mean() > 190, (y[4:28].mean(), y[36:60].mean())
        conn.sendall(_with_turns(_ts(64, 128, 90, 30, split=True, start=90), _each_keyframe(90, 0)))
        assert _wait(lambda: (player.info().width, player.info().height) == (64, 128)), player.info()
        sprigcore.drain_log()
        assert "stand upright after 1 quarter turn(s)" in caplog.text
        assert not player.info().faulted
    finally:
        player.close()
        for s in (conn, server):
            if s is not None:
                s.close()




def test_the_engine_draws_a_phone_on_its_side_turned(devices):
    """The engine takes the picture straight from the player and draws it turned on the card (phone_turn.h): the
    canvas shows the phone's right half at the bottom; once the phone stands upright again its picture is drawn as
    it comes."""
    if not sprigcore.available():
        pytest.skip("the engine isn't built here")
    from sprigcast.core.scene import Canvas, Scene, SceneCollection, SceneItem, SourceConfig
    from sprigcast.render import native_bridge

    col = SceneCollection(
        canvases=[Canvas(id="h", width=128, height=64)],
        sources=[SourceConfig(id="phone", kind="media", name="Phone", settings={})],
        scenes=[Scene(id="a", name="A", canvas="h", items=[SceneItem(source="phone", x=0, y=0, align="top_left")])],
        active_scenes={"h": "a"},
    )
    player = sprigcore.MediaPlayer(playing=True)
    bridge = native_bridge.NativeCanvases(col, warp=True)
    server = conn = None
    try:
        server, conn = _open(player)
        assert bridge.attach_media("phone", player)
        bridge.sync(col, {}, lambda collection, layout: (layout, None), False)
        bridge.watch("h", (128, 64), 0)

        def canvas(check, seconds=6.0):
            deadline = time.monotonic() + seconds
            img = None
            while time.monotonic() < deadline:
                player.read_audio(240)
                got = bridge.take("h")
                if got is not None:
                    img = np.frombuffer(got[0], np.uint8).reshape(64, 128, 4).astype(int)
                    if check(img):
                        return img
                time.sleep(0.01)
            return img

        conn.sendall(_with_turns(_ts(64, 128, 90, 30, split=True), _each_keyframe(90, 1)))
        img = canvas(lambda i: i[4:28, 8:120, :3].mean() < 60 and i[36:60, 8:120, :3].mean() > 190)
        assert img is not None and not bridge.failed
        assert img[4:28, 8:120, :3].mean() < 60 and img[36:60, 8:120, :3].mean() > 190, (
            img[4:28, 8:120, :3].mean(), img[36:60, 8:120, :3].mean())
        conn.sendall(_with_turns(_ts(64, 128, 90, 30, split=True, start=90), _each_keyframe(90, 0)))
        # upright: drawn as it comes, 64 wide at the top left (left half dark, right half light)
        img = canvas(lambda i: i[8:56, 4:28, :3].mean() < 60 and i[8:56, 36:60, :3].mean() > 190
                     and i[8:56, 70:120, 3].max() == 0)
        assert img[8:56, 4:28, :3].mean() < 60 and img[8:56, 36:60, :3].mean() > 190, (
            img[8:56, 4:28, :3].mean(), img[8:56, 36:60, :3].mean())
        assert img[8:56, 70:120, 3].max() == 0  # nothing right of the upright picture
        assert not bridge.failed
    finally:
        player.close()
        bridge.close()
        for s in (conn, server):
            if s is not None:
                s.close()
