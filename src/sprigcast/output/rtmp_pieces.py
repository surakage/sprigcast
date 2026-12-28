"""RTMP in bigger pieces to servers that don't ask for them (YouTube).

FFmpeg's RTMP cuts what it sends into 128-byte pieces until the server asks for bigger ones ("Set Chunk Size"), and
writes each piece on its own. Twitch asks for 4096. YouTube asks for nothing, so a 6 Mbps stream was about 11,000 small
writes a second, and as many wake-ups for the bridge (Maple, 0.7 test build 5, 2026-12-27). FFmpeg has no setting for
it, but takes the size it is asked for and tells the server so, as any RTMP sender may.

FromServer sits in the bridge (tls_bridge.py), on what the server says to FFmpeg: it asks for PIECE right after the
handshake. FFmpeg then also expects the server's own words in pieces of that size, so they are put together and handed
on that way. A server that isn't plain RTMP is left alone, and one whose words stop making sense ends that connection:
the next one to it goes as before. So does the next one after a server closes within SOON_S of the start.
SPRIGCAST_RTMP_SMALL_PIECES=1: as before.
"""
from __future__ import annotations

import logging
import os

log = logging.getLogger(__name__)
_as_before: set[str] = set()  # servers whose words weren't understood: their next connections are left alone

PIECE = 4096  # what Twitch asks for
HANDSHAKE = 1 + 2 * 1536  # the server's version byte and its two handshake blocks
SMALLEST = 128  # both sides' size until told otherwise
LONGEST = 1 << 20  # a server's message is a few hundred bytes: more than this isn't RTMP as we read it
SET_CHUNK_SIZE = 1
SOON_S = 20.0
HEADER = (11, 7, 3, 0)  # bytes after the first, by its top two bits


def on() -> bool:
    return os.environ.get("SPRIGCAST_RTMP_SMALL_PIECES", "0") in ("", "0")


def left_alone(host: str) -> bool:
    """This server's next connections go as before: bigger pieces didn't work with it."""
    return host in _as_before


def ask(size: int) -> bytes:
    """The "Set Chunk Size" message."""
    return b"\x02" + bytes(3) + (4).to_bytes(3, "big") + bytes([SET_CHUNK_SIZE]) + bytes(4) + size.to_bytes(4, "big")


class _Said:
    """One chunk stream: what its last message's header said, and the message being put together."""

    def __init__(self) -> None:
        self.size = self.kind = 0
        self.late = False  # its time didn't fit in three bytes: four more follow each header
        self.head = b""
        self.body = bytearray()
        self.open = False


class FromServer:
    """feed(bytes from the server) -> bytes for FFmpeg."""

    def __init__(self, host: str = "") -> None:
        self.host = host
        self.buffer = bytearray()
        self.greeted = False
        self.reads = SMALLEST  # the server's piece size
        self.gives = SMALLEST  # the size FFmpeg expects from us
        self.streams: dict[int, _Said] = {}
        self._greeting_given = 0
        self.raw = not on() or host in _as_before  # not read any more: handed on as it comes

    def closed(self, after: float) -> None:
        """The server closed the connection `after` seconds in: too soon, and bigger pieces may be why."""
        if self.greeted and after < SOON_S and self.host not in _as_before:
            _as_before.add(self.host)
            log.info("stream link: %s closed after %.0f s; the next try sends small pieces", self.host, after)

    def feed(self, data: bytes) -> bytes:
        if self.raw:
            return bytes(data)
        self.buffer += data
        out = bytearray()
        if not self.greeted:
            if self.buffer[0] != 3:  # not plain RTMP
                self.raw = True
                return self._rest(out)
            if len(self.buffer) < HANDSHAKE:
                # FFmpeg answers the first block before the second comes: nothing is held back
                return self._greeting()
            out += self._greeting()
            del self.buffer[:HANDSHAKE]
            self.greeted = True
            out += ask(PIECE)
            self.gives = PIECE
        try:
            while self._piece(out):
                pass
        except ValueError as exc:
            _as_before.add(self.host)
            log.warning("stream link: %s's RTMP wasn't understood (%s); it's sent in small pieces from now on",
                        self.host, exc)
            raise
        return bytes(out)

    def _greeting(self) -> bytes:
        upto = min(len(self.buffer), HANDSHAKE)
        new = bytes(self.buffer[self._greeting_given:upto])
        self._greeting_given = upto
        return new

    def _rest(self, out: bytearray) -> bytes:
        out += self.buffer
        self.buffer.clear()
        return bytes(out)

    def _piece(self, out: bytearray) -> bool:
        """Takes one whole piece off the buffer; False when it isn't all there yet."""
        b = self.buffer
        if not b:
            return False
        form, stream, at = b[0] >> 6, b[0] & 63, 1
        if stream < 2:  # the stream's number in one or two more bytes
            at = 2 + stream
            if len(b) < at:
                return False
            stream = 64 + int.from_bytes(b[1:at], "little")
        name = bytes(b[1:at])
        start, at = at, at + HEADER[form]
        if len(b) < at:
            return False
        said = self.streams.setdefault(stream, _Said())
        size, kind, late = said.size, said.kind, said.late
        if form < 3:
            late = b[start:start + 3] == b"\xff\xff\xff"
            if said.open:
                raise ValueError("a message began inside another")
        elif not said.head and not said.size:
            raise ValueError("a piece of nothing")
        if form < 2:
            size, kind = int.from_bytes(b[start + 3:start + 6], "big"), b[start + 6]
            if size > LONGEST:
                raise ValueError("a message too long")
        if late:
            at += 4
        part = min(size - len(said.body), self.reads)
        if len(b) < at + part:
            return False
        if not said.open:
            said.size, said.kind, said.late, said.open = size, kind, late, True
            said.head = bytes(b[:at])
        said.body += b[at:at + part]
        del b[:at + part]
        if len(said.body) < said.size:
            return True
        if said.kind == SET_CHUNK_SIZE and said.size == 4:
            self.reads = max(1, int.from_bytes(said.body, "big") & 0x7FFFFFFF)
            asked = max(self.reads, PIECE)  # (a server that asks for less than PIECE gets PIECE: it's only for us)
            said.body[:] = asked.to_bytes(4, "big")
        body, again = said.body, bytes([0xC0 | (said.head[0] & 63)]) + name
        if said.late:
            again += said.head[-4:]
        out += said.head
        for i in range(0, len(body), self.gives):
            if i:
                out += again
            out += body[i:i + self.gives]
        if said.kind == SET_CHUNK_SIZE and said.size == 4:
            self.gives = asked
        said.body, said.open = bytearray(), False
        return True
