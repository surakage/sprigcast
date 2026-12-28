"""YouTube never asks for bigger RTMP pieces, so FFmpeg sent it 128 bytes at a time (Maple, 2026-12-27): the Mac's
bridge asks for them, and puts the server's own words into the size FFmpeg then expects."""
import pytest

from sprigcast.output import rtmp_pieces
from sprigcast.output.rtmp_pieces import HANDSHAKE, PIECE, FromServer, ask

HELLO = b"\x03" + bytes(HANDSHAKE - 1)


def message(kind, body, stream=3, size=128, time=0):
    head = bytes([stream]) + min(time, 0xFFFFFF).to_bytes(3, "big") + len(body).to_bytes(3, "big") + bytes([kind]) + bytes(4)
    late = time.to_bytes(4, "big") if time >= 0xFFFFFF else b""
    out = head + late
    for i in range(0, len(body), size):
        out += (bytes([0xC0 | stream]) + late if i else b"") + body[i:i + size]
    return out


def feed(words, data, step):
    return b"".join(words.feed(data[i:i + step]) for i in range(0, len(data), step))


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    monkeypatch.delenv("SPRIGCAST_RTMP_SMALL_PIECES", raising=False)
    monkeypatch.setattr(rtmp_pieces, "_as_before", set())


@pytest.mark.parametrize("step", [1, 7, 100, 100_000])
def test_a_server_that_asks_for_nothing_like_youtube(step):
    body, small = bytes(range(256)) * 2, b"\x00\x06" + bytes(4)
    late = message(20, body, stream=5, time=0x1000000)
    said = HELLO + message(20, body) + message(4, small, stream=2) + late
    assert feed(FromServer(), said, step) == (
        HELLO + ask(PIECE) + message(20, body, size=PIECE) + message(4, small, stream=2)
        + message(20, body, stream=5, size=PIECE, time=0x1000000))


@pytest.mark.parametrize(("wants", "gives"), [(4096, 4096), (60_000, 60_000), (64, 4096)])
def test_a_server_that_asks_for_its_own_size(wants, gives):
    body = bytes(range(250)) * 80  # 20,000 bytes
    said = HELLO + ask(wants) + message(20, body, size=wants)
    assert feed(FromServer(), said, 50) == HELLO + ask(PIECE) + ask(gives) + message(20, body, size=gives)


def test_pieces_of_two_messages_mixed_come_out_whole():
    a, b = message(20, b"a" * 200), message(9, b"b" * 200, stream=6)
    said = a[:12 + 128] + b[:12 + 128] + a[12 + 128:] + b[12 + 128:]
    assert FromServer().feed(HELLO + said) == (
        HELLO + ask(PIECE) + message(20, b"a" * 200, size=PIECE) + message(9, b"b" * 200, stream=6, size=PIECE))


def test_the_handshake_isnt_held_back():
    words = FromServer()
    assert words.feed(HELLO[:1537]) == HELLO[:1537]  # FFmpeg answers this before the rest comes


def test_off_and_not_rtmp_are_left_alone(monkeypatch):
    assert FromServer().feed(b"hello") == b"hello"
    monkeypatch.setenv("SPRIGCAST_RTMP_SMALL_PIECES", "1")
    said = HELLO + message(20, bytes(300))
    assert feed(FromServer(), said, 100) == said


def test_words_not_understood_leave_the_next_connection_alone():
    said = HELLO + message(20, bytes(300))[:140] + message(20, bytes(10))
    with pytest.raises(ValueError):
        FromServer("a.example").feed(said)
    assert FromServer("a.example").feed(said) == said
    assert FromServer("b.example").feed(HELLO) == HELLO + ask(PIECE)


def test_a_server_that_closes_at_once_gets_small_pieces_next_time():
    quick, long, off = FromServer("a.example"), FromServer("b.example"), FromServer("c.example")
    quick.feed(HELLO)
    quick.closed(2.0)
    long.feed(HELLO)
    long.closed(3600.0)
    off.closed(1.0)  # it never got as far as asking
    assert rtmp_pieces._as_before == {"a.example"}
