"""RTMPS through Python's own TLS: every place on a Mac, and YouTube everywhere.

On a PC and Linux, FFmpeg's TLS works, but YouTube never asks for bigger RTMP pieces (rtmp_pieces.py), so FFmpeg sent it
about 11,000 little encrypted writes a second: over half a core of a 4-thread AMD E2-7110, where Kick and Twitch, which
do ask, took about 6% each (Mikedog151, 0.7 test build 5, SC-QEEB52). Asking FFmpeg for bigger ones takes a bridge, so
YouTube goes through this one there too. A server whose certificate or words the bridge can't take goes FFmpeg's own way
from the next try on, and so does everything with SPRIGCAST_RTMP_SMALL_PIECES=1 (not on a Mac).

RTMPS on a Mac (Maple, build 22: YouTube over rtmps sent 4 to 8 frames, then "the server
took nothing for 5 s", again and again; a local test server showed the same, plain RTMP sent everything).

Why: the Mac FFmpeg in PyAV has no OpenSSL or GnuTLS, so its TLS is Apple's SecureTransport (tls_securetransport.c).
After each packet, FFmpeg's RTMP writer peeks for a server message with a non-blocking one-byte read. The OpenSSL
and GnuTLS layers pass "non-blocking" down to the socket. SecureTransport's doesn't, so the peek waits in poll()
until the server says something, and nothing more is sent meanwhile (FFmpeg ticket 6471, "RTMPS stream does not
work" on macOS). Both the engine's own link and PyAV use that FFmpeg, so both stalled.

So on a Mac, an rtmps:// address is sent as plain RTMP to a bridge on this computer (127.0.0.1, a fresh port for
each connection, taking one connection only), and the bridge sends it on to the real server over TLS with Python's
ssl (OpenSSL), checking the server's certificate as usual. One thread per connection moves the bytes both ways; it
ends when either side closes. The bridge holds at most SEND_ROOM bytes not yet taken by the server, so a slow
server still shows up as a slow send to the engine, which drops frames the way it always does.
"""
from __future__ import annotations

import logging
import select
import socket
import ssl
import sys
import threading
import time
from urllib.parse import urlsplit, urlunsplit

from sprigcast.output import rtmp_pieces
from sprigcast.output.rtmp_pieces import FromServer

log = logging.getLogger(__name__)

ACCEPT_S = 30.0  # FFmpeg connects right after the address is made: a bridge nobody takes closes after this
CONNECT_S = 10.0  # the TLS handshake with the real server
CONNECT_EACH_S = 4.0  # each of its addresses (an IPv6 one that never answers can't use up FFmpeg's 10 s)
# Bytes the bridge holds for the server, at most (then it stops reading from FFmpeg). Less on a PC, whose own send
# buffers are bigger here (writer.cpp send_room): what waits should be seen, and dropped, in the engine.
SEND_ROOM = (64 if sys.platform == "win32" else 256) * 1024
WINDOWS_SEND_BUFFER = 256 * 1024  # writer.cpp send_room's least: Windows starts at 64 KB, too little far from a server
CHUNK = 64 * 1024
TICK_S = 0.5
SERVER_CLOSED = "the server closed"
FLUSH_S = 2.0  # FFmpeg closed: its last bytes go and the server's goodbye is read, this long at most


_own_way: set[str] = set()  # servers the bridge couldn't make a TLS connection to: FFmpeg's own TLS next time


def needed(url: str, platform: str | None = None) -> bool:
    """An rtmps:// address on a Mac (where FFmpeg's own TLS stalls RTMP), or YouTube's anywhere (small pieces)."""
    if not str(url or "").lower().startswith("rtmps://"):
        return False
    if (platform or sys.platform) == "darwin":
        return True
    host = (urlsplit(url).hostname or "").lower()
    return host.endswith(".youtube.com") and rtmp_pieces.on() and not rtmp_pieces.left_alone(host) \
        and host not in _own_way


def through(url: str, platform: str | None = None) -> str:
    """The address to give FFmpeg: rtmp://127.0.0.1:<port>/... through a new bridge if needed; else the same url."""
    if not needed(url, platform):
        return url
    parts = urlsplit(url)
    host, port = parts.hostname or "", parts.port or 443
    bridge = Bridge(host, port)
    netloc = f"127.0.0.1:{bridge.port}"
    log.info("stream link: rtmps to %s:%d through SprigCast's own TLS (port %d on this computer)", host, port, bridge.port)
    return urlunsplit(("rtmp", netloc, parts.path, parts.query, parts.fragment))


class Bridge:
    """One connection: listens on 127.0.0.1, takes the first caller and carries it to host:port over TLS."""

    def __init__(self, host: str, port: int, context: ssl.SSLContext | None = None):
        self.host, self.server_port = host, port
        self.context = context or ssl.create_default_context()
        self.listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.listener.bind(("127.0.0.1", 0))
        self.listener.listen(1)
        self.port = self.listener.getsockname()[1]
        self.ended = ""  # why it ended, once it has
        self.thread = threading.Thread(target=self._run, name="rtmps-bridge", daemon=True)
        self.thread.start()

    def _run(self) -> None:
        local = server = None
        try:
            if sys.platform == "win32":
                from sprigcast.core.pacing import ABOVE_NORMAL, raise_thread_priority

                raise_thread_priority(ABOVE_NORMAL)  # as the engine's own links (base.cpp sender_thread_priority)
            self.listener.settimeout(ACCEPT_S)
            try:
                local, _ = self.listener.accept()
            except socket.timeout:
                self.ended = "nobody connected"
                return
            finally:
                self.listener.close()
            try:
                raw = socket.create_connection((self.host, self.server_port), timeout=CONNECT_EACH_S)
                raw.settimeout(CONNECT_S)
                if sys.platform == "win32":
                    raw.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, WINDOWS_SEND_BUFFER)
                server = self.context.wrap_socket(raw, server_hostname=self.host)
            except (OSError, ssl.SSLError) as exc:
                self.ended = f"couldn't reach the server: {exc}"
                if isinstance(exc, ssl.SSLError):
                    _own_way.add(self.host.lower())
                log.warning("stream link: rtmps to %s:%d didn't connect (%s)", self.host, self.server_port,
                            type(exc).__name__)
                return
            local.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            server.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            words, began = FromServer(self.host), time.monotonic()
            try:
                self.ended = _pump(local, server, words)
            finally:
                if self.ended in ("", SERVER_CLOSED):  # it closed, or cut the connection
                    words.closed(time.monotonic() - began)
        except Exception as exc:  # noqa: BLE001 - the link sees its connection close and says so itself
            self.ended = f"stopped: {type(exc).__name__}"
            log.warning("stream link: the rtmps bridge stopped (%s)", type(exc).__name__)
        finally:
            for s in (local, server):
                if s is not None:
                    try:
                        s.close()
                    except OSError:
                        pass
            log.debug("stream link: rtmps bridge to %s ended (%s)", self.host, self.ended)


def _pump(local: socket.socket, server: ssl.SSLSocket, words: FromServer) -> str:
    """Bytes both ways on one thread until a side closes: why it ended."""
    local.setblocking(False)
    server.setblocking(False)
    up = bytearray()  # FFmpeg -> server, not sent yet
    down = bytearray()  # server -> FFmpeg, not given yet
    server_wants_write = False  # a TLS read or write is waiting for the socket to take more
    while True:
        reads = [server]
        if len(up) < SEND_ROOM:
            reads.append(local)
        writes = []
        if up or server_wants_write:
            writes.append(server)
        if down:
            writes.append(local)
        if not server.pending():
            readable, writable, _ = select.select(reads, writes, [], TICK_S)
        else:
            readable, writable = [server], writes
        if local in readable:
            try:
                data = local.recv(CHUNK)
            except BlockingIOError:
                data = None
            if data == b"":
                _flush(server, up, local, down, words)
                return "the stream closed"
            if data:
                up += data
        if server in readable or server.pending():
            try:
                while True:
                    data = server.recv(CHUNK)
                    if not data:
                        return SERVER_CLOSED
                    down += words.feed(data)
                    if not server.pending():
                        break
                server_wants_write = False
            except ssl.SSLWantReadError:
                pass
            except ssl.SSLWantWriteError:
                server_wants_write = True
        if up and (server in writable or not server_wants_write):
            try:
                sent = server.send(up[:CHUNK])
                del up[:sent]
                server_wants_write = False
            except (ssl.SSLWantWriteError, BlockingIOError):
                server_wants_write = True
            except ssl.SSLWantReadError:
                pass
        if down and local in writable:
            try:
                given = local.send(down)
                del down[:given]
            except BlockingIOError:
                pass


def _flush(server: ssl.SSLSocket, up: bytearray, local: socket.socket, down: bytearray, words: FromServer) -> None:
    """What FFmpeg sent before closing still goes (its goodbye), for a moment at most. Then the bridge says it's
    done sending and hands on what the server still sends until it closes too: closing with the server's words
    unread resets the connection, and the server could lose the last bytes sent (seen in a test on one core).
    FFmpeg may have stopped sending only, so its answer still reaches it if it's listening."""
    try:
        server.settimeout(FLUSH_S)
        if up:
            server.sendall(bytes(up))
        socket.socket.shutdown(server, socket.SHUT_WR)  # TCP only: the TLS layer stays, to read its words
        local.settimeout(FLUSH_S)
        until = time.monotonic() + FLUSH_S
        while time.monotonic() < until:
            if down:
                try:
                    local.sendall(bytes(down))
                except OSError:
                    pass  # FFmpeg has gone: what's left is only read, so the server isn't reset
                down.clear()
            data = server.recv(CHUNK)
            if not data:
                break
            down += words.feed(data)
    except (OSError, ValueError):  # (ssl.SSLError is an OSError)
        pass
