"""The Phone Camera: a phone on the same Wi-Fi sends its camera (and mic) to SprigCast, with nothing to install.

You add a Phone Camera leaf and scan its QR code. The phone opens a page SprigCast serves on your home network
(HTTPS, core/selfsigned.py: phones only give a page the camera over a secure connection), and the page sends
the camera to SprigCast over WebRTC. On the PC the leaf is a web page (sources/browser.py) that SprigCast serves
to itself on 127.0.0.1: it answers the phone and shows its video, and its sound goes to the mixer like any page.

Nothing leaves your network: no outside servers are used (not even to find a route), the page is only served to
addresses on a private network, and each leaf has its own secret code in its address. The server runs only
while the garden has a Phone Camera leaf.

Pairing (user 2026-11-26): after the QR code, the phone enters the 6-digit code the leaf's pop-up shows. It gets
a key for that leaf, kept by the phone's browser and (only as a hash) in phone.json's folder, so it pairs once.
Every call but the page itself needs the key. Five wrong codes make a new one and pause pairing for a while.

The two pages agree through this server (no trickle: each sends its whole description once its local routes are
known, which on a home network is right away):
  phone   POST /phone/<code>/pair           6 digits -> {"key": k} (403 wrong, 429 paused); then header X-Key: k
  phone   POST /phone/<code>/offer          -> {"id": n}
  page    GET  /view/<code>/offer?after=n   -> {"id": m, "sdp": ...} once a newer offer is in, else 204
  page    POST /view/<code>/answer?id=m
  phone   GET  /phone/<code>/answer?id=n    -> the answer once it's in, else 204
  phone   POST /phone/<code>/state          "live" / "ended" (for the leaf's pop-up)
"""

from __future__ import annotations


import _ssl
import hashlib
import ipaddress
import json
import logging
import os
import re
import secrets
import socket
import socketserver
import ssl
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from sprigcast.core.lang import machine_words

log = logging.getLogger(__name__)

PHONE_PORT = 4466  # the phone's page (HTTPS, home network); the next free one when taken
VIEW_PORT = 4467  # the leaf's own page (HTTP, this PC only)
MAX_SDP = 64 * 1024
STREAM_CAPS = {"stream": ["mpegts-hevc", "mpegts-h264"], "audio": ["aac"], "maxLongSide": 1920, "fps": 60,  # what a phone may send to /stream (Oak's engine reads it)
               "kinds": ["screen", "camera"]}  # X-Stream values it takes (camera: Hemlock idea 1, 2026-12-10)
# A phone that finds no "camera" in kinds (an older SprigCast) keeps sending its camera by WebRTC to the leaf's page.
STREAM_KINDS = ("screen", "camera")
# Best first: HEVC is about half the bits of H.264 at the same look (the engine reads both, turns included: Oak PR 1498).

STREAM_PIECE = 64 * 1024  # the most read from the phone at once
# A refused /stream: the answer is sent, then up to this much of what the phone already sent is read (for at most
# REFUSE_DRAIN_S) before closing. Closing with its bytes unread made the system send a reset instead, so the iPhone
# saw "connection reset" 8 ms after connecting, never the 401/404 (Hawthorn, 0.6 build 5).
REFUSE_DRAIN = 512 * 1024
REFUSE_DRAIN_S = 1.0
STREAM_LIVE_S = 5.0  # a phone stream with no piece for this long (and no request open) has stopped
TS_PACKET = 188  # MPEG-TS packet size: the relay passes and drops whole packets only
STREAM_SYNC_LOOK = 64 * 1024  # bytes looked through for the first TS packet before saying it isn't MPEG-TS
STREAM_FINISH_S = 2.0  # how long a slow engine gets to take the rest of a packet it already has part of
STREAM_DROP_LOG_S = 5.0  # dropped stream is logged at most this often (with totals)
STREAM_SEND_S = 0.5  # the engine taking longer than this for a piece: that piece is dropped (the phone's newest wins)
STOP_AFTER_S = 30.0  # a Phone Camera leaf gone this long: its phone is forgotten (and the server stops if none is left)
SEEN_FOR_S = 6.0  # a phone not heard from in this long counts as gone
HANDSHAKE_S = 15.0
REQUEST_S = 30.0
TRIES = 5  # wrong pairing codes before a new code is made
PAUSE_S = 30.0  # and pairing waits this long
VIEW_QUIET_S = 5.0  # the leaf's page asks every half second: this long without, it isn't running
WRONG_S = 1.0  # each wrong code is answered this late
TURNED_SAY_S = 60.0  # a phone turned away (401/404) is logged at most this often per leaf code
# Phone link (user "All" 2026-12-10, /mnt/project-files/root/phone-link-protocol.md): the apps hear these over the
# Control API socket they already hold (event group "phone"), instead of asking.
KEYFRAME_EVERY_S = 1.0  # phone.keyframe: at most this often per leaf (sent when the engine opens a phone's stream)
HEALTH_EVERY_S = 1.0  # phone.health: while a stream is open and behind (and once more when it has caught up)
SKIP_FOR_S = 3.0  # after the engine missed some of the picture: its packets wait this long at most for a keyframe
SOUND_GAP_SAY_MS = 200  # phone.health also goes out while sound and picture arrive this far apart
# Nothing in the engine read a phone's stream this long: the stream is ended with 503 + Retry-After, and new ones are
# turned away the same way until a reader comes. A phone sent 79 MB to nobody for 13 minutes after SprigCast
# restarted (Dew's PC, build 9). The phone tries again after RETRY_AFTER_S, so a leaf shown later gets its picture.
NO_READER_STOP_S = 60.0
RETRY_AFTER_S = 15
PAUSED_AFTER_S = 1.5  # a phone camera stream (cameras always send) quiet this long while open: paused on the phone
LOW_BATTERY = 15  # percent: said once in the log (not charging), so a report shows why a phone stopped
KEYS_KEPT = 8  # phones paired with one leaf


def stream_caps() -> dict:
    """STREAM_CAPS, plus "rotation": the engine reads the phone's turn notes (native/core/src/phone_turn.h), so the
    phone sends its pictures as its screen makes them and only says which way it is turned (no new size, so no
    encoder restart, on a turn). SPRIGCAST_NO_PHONE_TURN_NOTES=1 leaves it out: the phone turns them itself."""
    if os.environ.get("SPRIGCAST_NO_PHONE_TURN_NOTES", "") not in ("", "0"):
        return dict(STREAM_CAPS)
    return {**STREAM_CAPS, "rotation": ["sprg1"]}


def new_pin() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


def _hash(key: str) -> str:
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def new_code() -> str:
    return secrets.token_urlsafe(12)


ADDRESS_S = 5.0  # the home address is looked up again at most this often
# Adapters a phone on the home network can't reach this computer through, by the names systems give them.
_TUNNEL = re.compile(r"vpn|wireguard|^wg\d|tailscale|zerotier|nordlynx|proton|mullvad|hamachi|radmin|warp|"
                     r"anyconnect|pangp|globalprotect|forti|windscribe|surfshark|cloudflare|"
                     r"\btap\b|^tun\d|^utun|^ppp|^ipsec", re.IGNORECASE)
_VIRTUAL = re.compile(r"vethernet \((default switch|wsl|nat)|virtualbox|vmware|hyper-v|docker|"
                      r"^br-|^veth(?!ernet)|^virbr|^vmnet|^bridge\d|bluetooth|loopback|^lo\d?$|^awdl|^llw", re.IGNORECASE)
_HOME = re.compile(r"wi-?fi|wlan|ethernet|^en\d|^eth\d|^enp|^wlp|^eno", re.IGNORECASE)  # tried before any other


def pick_address(route: str | None, adapters: dict[str, list[tuple[str, str]]]) -> str | None:
    """The address phones reach this computer at. route: the one its default route goes out of (None: no route).
    adapters: name -> [(IPv4 address, netmask)] of those that are up.

    Usually the route's own. With a VPN on, the route is the tunnel's, which no phone at home can reach (and the QR
    code said that one): then the home adapter's. A home network without internet has no route but still works."""
    def home(address: str) -> bool:
        try:
            ip = ipaddress.ip_address(address)
        except ValueError:
            return False
        return ip.is_private and not ip.is_loopback and not ip.is_link_local

    if route and home(route) and not through_vpn(route, adapters):
        return route
    others = [(name, address) for name, own in adapters.items() for address, mask in own
              if home(address) and not _is_tunnel(name, mask) and not _VIRTUAL.search(name)]
    if others:
        return min(others, key=lambda at: not _HOME.search(at[0]))[1]
    return route if route and home(route) else None


def _is_tunnel(name: str, mask: str) -> bool:
    return bool(_TUNNEL.search(name)) or mask == "255.255.255.255"


def through_vpn(route: str | None, adapters: dict[str, list[tuple[str, str]]]) -> bool:
    """Whether the default route (its own address) goes out of a VPN."""
    return any(_is_tunnel(name, mask) for name, own in adapters.items() for address, mask in own if address == route)


def _adapters() -> dict[str, list[tuple[str, str]]]:
    import psutil

    up = {name for name, stats in psutil.net_if_stats().items() if stats.isup}
    return {name: [(a.address, a.netmask or "") for a in own if a.family == socket.AF_INET]
            for name, own in psutil.net_if_addrs().items() if name in up}


def _route() -> str | None:
    """The address this PC's default route goes out of. Sends nothing."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))  # a documentation address: only picks the route
            return s.getsockname()[0]
    except OSError:
        return None


NETWORK_FOR_S = 5.0  # how long one look at the adapters answers for
_last_network: tuple[float, tuple] | None = None


def _network() -> tuple[str | None, dict[str, list[tuple[str, str]]]]:
    """The route's address and the adapters. (Dew, PC build 14: Phone & Guests held its window 371-499 ms each
    time) opening it looked three times, each a walk of Windows' adapters: one look answers for a few seconds."""
    global _last_network
    import time

    kept = _last_network
    if kept is not None and 0 <= time.monotonic() - kept[0] < NETWORK_FOR_S:
        return kept[1]
    try:
        adapters = _adapters()
    except Exception:  # noqa: BLE001 (the adapters can't be listed: the route's address alone)
        adapters = {}
    found = (_route(), adapters)
    _last_network = (time.monotonic(), found)
    return found


def lan_address() -> str | None:
    """This PC's address on the home network (pick_address)."""
    return pick_address(*_network())


def vpn_on() -> bool:
    """A VPN carries this PC's internet (some keep phones on the home network out)."""
    return through_vpn(*_network())


def is_home(address: str) -> bool:
    """A client on the home network or this PC (never a public address)."""
    try:
        ip = ipaddress.ip_address(address.split("%")[0])
    except ValueError:
        return False
    if getattr(ip, "ipv4_mapped", None):
        ip = ip.ipv4_mapped
    return ip.is_private or ip.is_loopback or ip.is_link_local


class Session:
    def __init__(self) -> None:
        self.offer_id = 0
        self.offer = ""
        self.answer_id = 0
        self.answer = ""
        self.state = ""
        self.seen = 0.0  # when the phone last asked anything
        self.report = ""  # what the leaf's page last said it receives (logged when it changes)
        self.report_at = 0.0  # when a report line was last logged
        self.frames = 0  # pictures the leaf's page had decoded at its last report
        self.stream_video: tuple[int, int] | None = None  # the engine's picture size of the phone's /stream
        self.video = (0, 0)  # the phone's picture as it arrives, turned the way the phone is held
        self.video_at = 0.0
        self.view_asked = 0.0  # when the leaf's page last asked for an offer (0: never since the server started)
        self.unheard_said = False  # "no leaf page is asking" logged for this run of unanswered offers
        self.battery: tuple[int, bool] | None = None  # (percent, charging), as the app said (phone.update)


def _plain_ssl_context() -> type:
    """Python's own SSLContext. On Windows main.py has truststore stand in for it (web requests then trust what
    Windows trusts), and truststore's checks the other side's certificate once the handshake is done: a phone
    has none, so every connection to the phone's page was closed right after its handshake, with nothing sent
    (PC 2026-11-26). The phone's page is a server: it needs Python's own."""
    for cls in ssl.SSLContext.__mro__:
        if cls.__module__ == "ssl" and cls.__name__ == "SSLContext":
            return cls
    return ssl.SSLContext


def _report_line(text: str) -> str:
    """The leaf's page's report (connection, codec, pictures decoded, size) as one short line for the log: what
    the PC receives, so a leaf that stays black says why (PC 2026-11-26). Nothing personal is in it."""
    try:
        r = json.loads(text)
    except ValueError:
        return ""
    if not isinstance(r, dict):
        return ""

    def word(key: str) -> str:
        return "".join(c for c in str(r.get(key) or "-") if c.isalnum() or c in "/-._")[:24]

    def number(key: str) -> int:
        try:
            return max(0, int(r.get(key) or 0))
        except (TypeError, ValueError):
            return 0

    pictures = number("frames")
    if r.get("cleared") is True:
        return "the phone stopped sending; picture cleared (nothing new for 2 s)"
    rate = (f", {number('fps')} fps, {number('dropped')} dropped" if pictures and "fps" in r else "")  # (Maple: no fps to measure)
    return (f"connection {word('connection')}, video {word('codec')}, "
            f"{'pictures arriving' if pictures else 'no pictures yet'} ({number('width')}x{number('height')}{rate}), "
            f"sound {word('audio')} (heard by the page: {word('ears')}), player {word('player')}")


_RATE = re.compile(r", \d+ fps, \d+ dropped")
REPORT_EVERY_S = 60.0  # a report that changed only its frame rate is logged at most this often


def report_changed(line: str, before: str, logged_at: float, now: float) -> bool:
    """Log this report line? When something other than its rate changed, or its rate after REPORT_EVERY_S."""
    if _RATE.sub("", line) != _RATE.sub("", before):
        return True
    return line != before and now - logged_at >= REPORT_EVERY_S


def _report_frames(text: str) -> int:
    try:
        return int((json.loads(text) or {}).get("frames") or 0)
    except (ValueError, TypeError, AttributeError):
        return 0


def _pictures_arriving(text: str, before: int) -> bool:
    """The leaf's page says pictures were decoded on a link that is still connected: the phone is live,
    from the browser page or the companion app alike (Briar 2026-12-09: the app's screen showed while the pop-up
    still said "Waiting for your phone")."""
    try:
        report = json.loads(text) or {}
    except ValueError:
        return False
    if not isinstance(report, dict) or report.get("connection") != "connected" or report.get("cleared"):
        return False
    return _report_frames(text) > 0  # a still phone screen sends no new pictures, but its link still holds


def _report_size(text: str) -> tuple[int, int] | None:
    """The width and height in the leaf's page's report (what the phone sends, as it's held), or None."""
    try:
        r = json.loads(text)
        w, h = int(r.get("width") or 0), int(r.get("height") or 0)
    except (ValueError, TypeError, AttributeError):
        return None
    return (w, h) if 0 < w <= 8192 and 0 < h <= 8192 else None


class _Server(ThreadingHTTPServer):
    """One page's server. Its port is its own: on Windows SO_REUSEADDR let a second listener take a port that was
    in use (PC 2026-11-26), so Windows binds it exclusively. The phone's TLS handshake runs on the request's own
    thread (a browser that stalls there no longer holds up everyone else), and a request that fails is logged:
    the app has no console, and a failure that went to it left the phone's page closing with nothing said."""

    daemon_threads = True
    allow_reuse_address = sys.platform != "win32"
    context: ssl.SSLContext | None = None
    _turned_down = 0

    def server_bind(self) -> None:
        if sys.platform == "win32" and hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        # Not HTTPServer's own bind: it asks the network for this PC's full name (socket.getfqdn), which held
        # the window for 1.5 s on the user's PC (2026-11-28). Nothing here reads that name.
        socketserver.TCPServer.server_bind(self)
        host, port = self.server_address[:2]
        self.server_name, self.server_port = str(host), port

    def process_request_thread(self, request, client_address) -> None:
        try:
            if self.context is not None:
                request.settimeout(HANDSHAKE_S)
                try:
                    request = self.context.wrap_socket(request, server_side=True)
                except (OSError, ValueError) as exc:  # most often a browser at its "not private" warning
                    self._turned_down += 1
                    if self._turned_down <= 10:  # what it was, the first few times (never the address)
                        log.info("phone camera: a secure connection didn't open (%s: %s)", type(exc).__name__,
                                 str(exc)[:200])
                    return
                request.settimeout(REQUEST_S)
            self.finish_request(request, client_address)
        except Exception:  # noqa: BLE001
            self.handle_error(request, client_address)
        finally:
            self.shutdown_request(request)

    def handle_error(self, request, client_address) -> None:  # never the address in the log
        import sys

        exc = sys.exc_info()[1]
        page = "phone page" if self.context else "view page"
        if isinstance(exc, (ConnectionError, TimeoutError)):  # the other end went away (a page helper closing)
            log.info("phone camera: the %s's connection closed mid-request (%s)", page, type(exc).__name__)
            return
        log.exception("phone camera: a request to the %s failed", page)


def pes_start(packet) -> tuple[int, int, int | None] | None:
    """A TS packet that starts a PES packet: (pid, stream id, its PTS in 90 kHz or None); else None."""
    if len(packet) < TS_PACKET or packet[0] != 0x47 or not packet[1] & 0x40:
        return None
    pid = ((packet[1] & 0x1F) << 8) | packet[2]
    at = 4
    if packet[3] & 0x20:  # an adaptation field first
        at += 1 + packet[4]
    if not packet[3] & 0x10 or at + 9 > TS_PACKET or packet[at:at + 3] != b"\x00\x00\x01":
        return None
    stream_id = packet[at + 3]
    pts = None
    if packet[at + 7] & 0x80 and at + 14 <= TS_PACKET:
        b = packet[at + 9:at + 14]
        pts = ((b[0] >> 1) & 7) << 30 | b[1] << 22 | (b[2] >> 1) << 15 | b[3] << 7 | b[4] >> 1
    return pid, stream_id, pts


def pmt_video(packet) -> tuple[int, bool] | None:
    """A TS packet holding a program map: its video's (PID, HEVC rather than H.264), or None."""
    if len(packet) < TS_PACKET or packet[0] != 0x47 or not packet[1] & 0x40 or not packet[3] & 0x10:
        return None
    at = 4 + (1 + packet[4] if packet[3] & 0x20 else 0)
    if at >= TS_PACKET:
        return None
    at += 1 + packet[at]  # the pointer field
    if at + 12 > TS_PACKET or packet[at] != 0x02:
        return None
    end = min(TS_PACKET - 4, at + 3 + (((packet[at + 1] & 0x0F) << 8) | packet[at + 2]) - 4)  # (less the CRC)
    at += 12 + (((packet[at + 10] & 0x0F) << 8) | packet[at + 11])
    while at + 5 <= end:
        kind = packet[at]
        pid = ((packet[at + 1] & 0x1F) << 8) | packet[at + 2]
        if kind in (0x1B, 0x24):  # H.264, HEVC
            return pid, kind == 0x24
        at += 5 + (((packet[at + 3] & 0x0F) << 8) | packet[at + 4])
    return None


def starts_keyframe(packet, hevc: bool | None) -> bool:
    """This video TS packet starts a picture a decoder can begin at: its adaptation field says random access, or
    its first bytes hold an SPS/IDR (H.264) or a VPS/SPS/IRAP (HEVC; phones put those first in a keyframe). With
    the codec unknown, only H.264's are looked for (no HEVC header byte reads as one of them)."""
    if packet[3] & 0x20 and packet[4] and packet[5] & 0x40:
        return True
    payload = bytes(packet[4 + (1 + packet[4] if packet[3] & 0x20 else 0):])
    at = payload.find(b"\x00\x00\x01", 3)  # (past the PES start code)
    while 0 <= at < len(payload) - 3:
        nal = payload[at + 3]
        if (nal >> 1) & 0x3F in (16, 17, 18, 19, 20, 21, 32, 33) if hevc else nal & 0x1F in (5, 7):
            return True
        at = payload.find(b"\x00\x00\x01", at + 3)
    return False


class StreamRelay:
    """A phone's screen or camera stream (MPEG-TS) handed to the engine as it comes: a listener on 127.0.0.1 with
    a port of its own that one client (the leaf's engine player) reads. Nothing is decoded or kept in Python: a
    piece with no client to take it, or that the client doesn't take within STREAM_SEND_S, is dropped (Oak, 0.6:
    the phone's video decoded in the native engine, not a browser page)."""

    def __init__(self, on_open=None) -> None:
        self.on_open = on_open  # called (relay thread) each time the engine opens the stream: it wants a keyframe
        self._listener = socket.create_server(("127.0.0.1", 0))
        self.port = self._listener.getsockname()[1]
        self._client: socket.socket | None = None
        self._no_reader_since: float | None = time.monotonic()  # nothing in the engine reading since (None: one is)
        self._lock = threading.Lock()
        self.stream = 0  # the phone stream sending now: a newer one takes over
        self.kind = ""  # what it says it is (X-Stream): "screen", "camera", or "picture" when it doesn't say
        self.sent = self.dropped = 0
        self._recent: list[tuple[float, int, int, float]] = []  # (when, bytes, dropped, seconds blocked) last 2 s
        self.open = 0  # /stream requests sending now
        self.last = 0.0  # when the last piece came (monotonic)
        self._carry = b""  # the start of a TS packet that came split across pieces
        self._synced = False  # found the stream's first TS packet
        self._said_not_ts = False
        self._looked = 0  # bytes looked through for the first packet
        self._first = b""  # the stream's first bytes, for the log
        self._drop_bytes = self._drop_count = 0
        self._drop_wait = self._drop_logged = 0.0
        self.video_pid = -1  # the picture's TS packets (the program map, or the first video PES, says which)
        self.hevc: bool | None = None  # the picture's codec, as the program map says (None: not known)
        self._map_looks = 0  # pieces looked through for the program map
        self._skip_until = 0.0  # the engine missed some picture: its packets wait for a keyframe until then
        self.skipped = 0  # picture packets left out so the decoder starts clean (bytes)
        self._times: dict[str, tuple[int, float]] = {}  # "video"/"audio": (newest PTS, when it came), sampled
        self._sampled_at = 0.0
        threading.Thread(target=self._accept, name="phone stream relay", daemon=True).start()

    def _accept(self) -> None:
        while True:
            try:
                client, _addr = self._listener.accept()
            except OSError:
                return
            client.settimeout(STREAM_SEND_S)
            with self._lock:
                old, self._client = self._client, client  # one reader: the newest
                self._no_reader_since = None
            if old is not None:
                old.close()
            if self.on_open is not None:
                try:
                    self.on_open()
                except Exception:  # noqa: BLE001 (asking for a keyframe is a nicety)
                    log.debug("phone camera: asking for a keyframe failed", exc_info=True)

    def unread_s(self) -> float:
        """How long nothing in the engine has read this stream (0 while something does)."""
        since = self._no_reader_since
        return 0.0 if since is None else time.monotonic() - since

    def begin(self) -> int:
        with self._lock:
            self.stream += 1
            self._carry = b""
            self._synced = False
            self._looked, self._first = 0, b""
            self.video_pid, self.hevc, self._skip_until, self._times = -1, None, 0.0, {}
            self._map_looks = 0
            return self.stream

    def send(self, stream: int, piece: bytes) -> bool:
        """Hand on a piece of stream `stream`; False once a newer stream took over (the older one stops). Only
        whole 188-byte MPEG-TS packets go to the engine, and a slow reader loses whole packets, never part of one
        (Hawthorn 2026-12-09: a piece cut mid-packet split AAC frames, heard as crackle)."""
        with self._lock:
            if stream != self.stream:
                return False
            client = self._client
            data = self._carry + piece
            if not self._synced:
                self._looked += len(piece)
                data = self._find_sync(data)
            if self._synced:
                whole = len(data) - len(data) % TS_PACKET
                self._carry = data[whole:]
            else:
                self._carry, whole = data, 0  # nothing to hand on until the first packet
        start = time.monotonic()
        looking = self.video_pid < 0 or (self.hevc is None and self._map_looks < 200)  # (a few seconds at most)
        if whole and (self._skip_until or looking or start - self._sampled_at >= 1.0):
            self._map_looks += looking
            data, whole = self._look_through(data, whole, start)
        data = memoryview(data)[:whole]
        done = 0
        if client is not None:
            try:
                while done < whole:
                    try:
                        done += client.send(data[done:])
                    except socket.timeout:
                        if done % TS_PACKET:  # finish the packet it's in, so the engine never gets half of one
                            end = done + TS_PACKET - done % TS_PACKET
                            client.settimeout(STREAM_FINISH_S)
                            try:
                                client.sendall(data[done:end])
                            finally:
                                client.settimeout(STREAM_SEND_S)
                            done = end
                        break
            except OSError:
                with self._lock:
                    if self._client is client:
                        self._client = None
                        self._no_reader_since = time.monotonic()
                client.close()
                done -= done % TS_PACKET
        now = time.monotonic()
        dropped = whole - done
        self.last = now
        self.sent += done
        self.dropped += dropped
        with self._lock:
            self._recent.append((now, whole, dropped, now - start))
            while self._recent and self._recent[0][0] < now - 2.0:
                self._recent.pop(0)
        if dropped:
            self._said_drop(dropped, now - start, client is None)
            if client is not None and self.video_pid >= 0 and not self._skip_until:
                # The decoder lost part of a picture: everything up to the next keyframe would smear. Its picture
                # packets wait for one (sound goes on), and the phone is asked for one now.
                self._skip_until = now + SKIP_FOR_S
                if self.on_open is not None:
                    try:
                        self.on_open()
                    except Exception:  # noqa: BLE001 (asking for a keyframe is a nicety)
                        log.debug("phone camera: asking for a keyframe failed", exc_info=True)
        return True

    def _look_through(self, data: bytes, whole: int, now: float) -> tuple[bytes, int]:
        """The whole packets of a piece, looked through: which PID is the picture, the newest picture and sound
        times (about once a second), and, while skipping to a keyframe, the picture's packets left out until one."""
        sample = now - self._sampled_at >= 1.0
        if sample:
            self._sampled_at = now
        skipping = bool(self._skip_until)
        if skipping and now > self._skip_until:
            self._skip_until, skipping = 0.0, False  # no keyframe came: the picture goes on as it is
            log.info("phone camera: no keyframe came within %.0f s after a dropout; the picture goes on", SKIP_FOR_S)
        if not sample and not skipping and self.video_pid >= 0 and (self.hevc is not None or self._map_looks >= 200):
            return data, whole
        kept = bytearray() if skipping else None
        view = memoryview(data)
        for at in range(0, whole, TS_PACKET):
            packet = view[at:at + TS_PACKET]
            start = pes_start(packet) if packet[1] & 0x40 else None
            if start is None and self.hevc is None and packet[1] & 0x40:
                found = pmt_video(packet)
                if found is not None:
                    self.video_pid, self.hevc = found
            if start is not None:
                pid, stream_id, pts = start
                video = 0xE0 <= stream_id <= 0xEF
                if video and self.video_pid < 0:
                    self.video_pid = pid
                if sample and pts is not None and (video or 0xC0 <= stream_id <= 0xDF or stream_id == 0xBD):
                    self._times["video" if video else "audio"] = (pts, now)
            if kept is not None:
                pid = ((packet[1] & 0x1F) << 8) | packet[2]
                if skipping and pid == self.video_pid:
                    if start is not None and starts_keyframe(packet, self.hevc):
                        skipping = False
                        self._skip_until = 0.0
                        log.info("phone camera: the picture starts again at a keyframe after a dropout "
                                 "(%d KB of damaged picture left out)", self.skipped // 1024)
                    else:
                        self.skipped += TS_PACKET
                        continue
                kept += packet
        if kept is None:
            return data, whole
        return bytes(kept), len(kept)

    def sound_behind_ms(self) -> int | None:
        """How much later the phone's sound arrives than its picture of the same moment (ms; negative: earlier),
        from the newest times sampled; None without both in the last 3 s."""
        video, audio = self._times.get("video"), self._times.get("audio")
        now = time.monotonic()
        if video is None or audio is None or now - video[1] > 3.0 or now - audio[1] > 3.0:
            return None
        # Each stream's moment 0 arrived at (when it came - its time): the gap between those two.
        gap = (audio[1] - audio[0] / 90000.0) - (video[1] - video[0] / 90000.0)
        if abs(gap) > 60.0:  # times that wrapped or restarted: nothing sensible to say
            return None
        return int(round(gap * 1000))

    def paused(self) -> bool:
        """A camera stream still open but quiet: the phone paused it (its app went to the background, the camera
        was taken). A screen sends nothing while it doesn't change, so it is never said to be paused."""
        return self.open > 0 and self.kind == "camera" and self.last > 0 and \
            time.monotonic() - self.last >= PAUSED_AFTER_S

    def _said_drop(self, dropped: int, waited: float, no_reader: bool) -> None:
        """Dropped stream in the log: the first drop at once, then a total at most every STREAM_DROP_LOG_S."""
        self._drop_bytes += dropped
        self._drop_count += 1
        self._drop_wait = max(self._drop_wait, waited)
        now = time.monotonic()
        if self._drop_logged and now - self._drop_logged < STREAM_DROP_LOG_S:
            return
        why = "no engine reading yet" if no_reader else f"the engine didn't take it (waited up to {self._drop_wait * 1000:.0f} ms)"
        log.info("phone camera: dropped %d KB of the phone's stream in %d pieces: %s (%d KB dropped in all)",
                 self._drop_bytes // 1024, self._drop_count, why, self.dropped // 1024)
        self._drop_logged = now
        self._drop_bytes = self._drop_count = 0
        self._drop_wait = 0.0

    def _find_sync(self, data: bytes) -> bytes:
        """The stream from its first TS packet: a sync byte with more 188 apart, as far as it has come (up to three). Bytes before it are dropped and said once,
        and a stream that isn't MPEG-TS at all is said with its first bytes (Dew 2026-12-09, S25: the engine read
        "Invalid data found when processing input"). Call with the lock held."""
        for at in range(0, max(0, len(data) - TS_PACKET + 1)):
            if all(data[k] == 0x47 for k in range(at, min(len(data), at + 3 * TS_PACKET), TS_PACKET)):
                self._synced = True
                if at:
                    log.info("phone camera: the phone's stream had %d bytes before its first TS packet (dropped)", at)
                return data[at:]
        if not self._first:
            self._first = bytes(data[:12])
        if self._looked >= STREAM_SYNC_LOOK and not self._said_not_ts:
            self._said_not_ts = True
            log.warning("phone camera: the phone's stream isn't MPEG-TS (no TS packets in its first %d KB; it starts "
                        "%s); the engine can't read it", self._looked // 1024, self._first.hex(" "))
        return data[-3 * TS_PACKET:]  # enough to find a packet that starts across the next piece

    def behind_ms(self) -> int:
        """How far the engine side is behind the phone, from the last 2 s: time spent waiting on the reader plus
        what was dropped, as time at the stream's own rate. 0 while it keeps up (Briar's /health)."""
        now = time.monotonic()
        with self._lock:
            recent = [r for r in self._recent if r[0] >= now - 2.0]
        if not recent:
            return 0
        took = sum(r[1] for r in recent)
        rate = took / 2.0
        lost = sum(r[2] for r in recent)
        waited = sum(r[3] for r in recent) - 0.002 * len(recent)  # a couple of ms per piece is normal
        behind = max(0.0, waited) * 1000 + (lost / rate * 1000 if rate else 0)
        return int(min(behind, 10000))

    def close(self) -> None:
        with self._lock:
            client, self._client = self._client, None
            self.stream += 1
        if client is not None:
            client.close()
        self._listener.close()


class PhoneServer:
    """Both pages and the meeting point. start() and stop() from the window; requests on the server's threads."""

    def __init__(self, folder: Path):
        self.folder = Path(folder)
        self.codes: set[str] = set()
        self.sessions: dict[str, Session] = {}
        self.lock = threading.Lock()
        # Called (from the render thread) when a phone's stream picture changes size: the window refits the leaf on
        # that same first frame. Waiting for its 250 ms look and then a whole save left an iPhone's turned picture in
        # the old box for 0.5-0.7 s (Hawthorn/user, 0.6 build 5: "vertical for a second holds horizontal").
        self.on_new_size = None
        # on_event(name, data): a phone-link event for the apps (phone.keyframe, phone.health), from any thread; the
        # window queues it to the Control API. None: nobody is told (the phones fall back to asking).
        self.on_event = None
        self._keyframe_at: dict[str, float] = {}
        self._fingerprint = ""
        self.phone_port = 0
        self.view_port = 0
        self.address = None
        self._address_at = -ADDRESS_S  # when it was last looked up (follow_address)
        self._servers: list[_Server] = []
        self.pins: dict[str, str] = {}  # leaf code -> the 6 digits its pop-up shows (new each run)
        self._wrong: dict[str, int] = {}
        self._paused: dict[str, float] = {}
        self._keys: dict[str, list[str]] = self._read_keys()  # leaf code -> hashes of its phones' keys
        self._stop_later: threading.Timer | None = None
        self.relays: dict[str, StreamRelay] = {}  # leaf code -> its phone's stream for the engine (made when asked)
        self._turned_said: dict[tuple[str, int], float] = {}  # (leaf code, 401/404) -> when it was last logged

    # The window's side -----------------------------------------------------------------------------

    @property
    def running(self) -> bool:
        return bool(self._servers)

    def use(self, codes) -> None:
        """The codes of the garden's Phone Camera leaves: the server runs while there is one."""
        with self.lock:
            self.codes = set(codes)
            missing = any(c not in self.codes for c in self.sessions)
        if self.codes and not self.running:
            self.start()
        # A leaf gone, its phone forgotten and the server stopped when none is left: not at once, since a garden
        # seen for a moment without its Phone Camera leaf (26t: the server stopped two seconds after a bloom
        # switch and started again when the bloom came back) cut off a connected phone.
        if (missing or (not self.codes and self.running)) and self._stop_later is None:
            self._stop_later = threading.Timer(STOP_AFTER_S, self._tidy)
            self._stop_later.daemon = True
            self._stop_later.start()

    def _tidy(self) -> None:
        with self.lock:
            self._stop_later = None
            for gone in [c for c in self.sessions if c not in self.codes]:
                del self.sessions[gone]
            gone_relays = [self.relays.pop(c) for c in list(self.relays) if c not in self.codes]
        for relay in gone_relays:
            relay.close()
        with self.lock:
            unused = not self.codes
        if unused:
            self.stop()

    def start(self) -> None:
        context = _plain_ssl_context()(ssl.PROTOCOL_TLS_SERVER)
        # Set on the C layer: ssl.py's own setter goes through the module's SSLContext, which with truststore in
        # its place called itself until the stack ran out (every start crashed 15 s in, PC 2026-11-26).
        _ssl._SSLContext.minimum_version.__set__(context, ssl.TLSVersion.TLSv1_2)
        self.address = lan_address()
        cert, key = self._certificate()
        context.load_cert_chain(cert, key)
        phone = self._listen("0.0.0.0", self._kept_port(), context)
        view = self._listen("127.0.0.1", VIEW_PORT, None)
        self.phone_port, self.view_port = phone.server_address[1], view.server_address[1]
        self._keep(port=self.phone_port)
        for server, name in ((phone, "phone page"), (view, "phone view")):
            threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.5}, name=name,
                             daemon=True).start()
        log.info("phone camera: ready (phone page on port %d, view on port %d%s)", self.phone_port, self.view_port,
                 "" if self.address else "; no home network found")

    def stop(self) -> None:
        later, self._stop_later = self._stop_later, None
        if later is not None:
            later.cancel()
        servers, self._servers = self._servers, []
        with self.lock:
            relays, self.relays = list(self.relays.values()), {}
        for relay in relays:
            relay.close()
        for server in servers:
            threading.Thread(target=lambda s=server: (s.shutdown(), s.server_close()), daemon=True).start()
        if servers:
            log.info("phone camera: stopped")

    def follow_address(self) -> None:
        """The home address as it is now. It was read once at start, so a router's new address, or SprigCast opened
        before the Wi-Fi was up, left a QR code no phone could reach until SprigCast was opened again."""
        if not self.running or time.monotonic() - self._address_at < ADDRESS_S:
            return
        self._address_at = time.monotonic()
        if self.address and threading.current_thread() is threading.main_thread():
            # (Mike SC-QEEB52) listing the network adapters took 1.3 s on a busy PC, on the window's thread while a
            # place's pop-up opened: look on a worker, and the address it finds is used from the next ask on. With
            # no address yet there is no QR code to show at all, so that one look stays here.
            from sprigcast.core import workers

            workers.run(self._take_address, name="phone address")
            return
        self._take_address()

    def _take_address(self) -> None:
        now = lan_address()
        if now != self.address:
            log.info("phone camera: %s", "the home network is gone" if not now else
                     "this computer has a new home address" if self.address else "found the home network")
            self.address = now

    def phone_url(self, code: str) -> str:
        """What the QR code says: this PC's page for the phone (empty without a home network)."""
        self.follow_address()
        return f"https://{self.address}:{self.phone_port}/phone/{code}" if self.address and self.phone_port else ""

    def qr_url(self, code: str) -> str:
        """phone_url with the certificate's fingerprint after # (never sent over the network: an app scanning it
        pins it, a browser ignores it). Apps given url by the Control API get fingerprint beside it instead."""
        url, fp = self.phone_url(code), self.fingerprint()
        return f"{url}#fp={fp}" if url and fp else url

    def view_url(self, code: str, screen: bool = False) -> str:
        """The leaf's page. screen: a Phone Screen leaf, whose page keeps the last picture while the link holds."""
        return f"http://127.0.0.1:{self.view_port or VIEW_PORT}/view/{code}" + ("?screen=1" if screen else "")

    def pin(self, code: str) -> str:
        """The leaf's pairing code, for its pop-up."""
        with self.lock:
            return self.pins.setdefault(code, new_pin())

    def paired(self, code: str) -> bool:
        with self.lock:
            return bool(self._keys.get(code))

    def pair(self, code: str, digits: str) -> tuple[int, str]:
        """(200, key) for the right code; (403, "") wrong; (429, "") while pairing is paused. Lock held."""
        now = time.monotonic()
        if self._paused.get(code, 0.0) > now:
            return 429, ""
        pin = self.pins.setdefault(code, new_pin())
        typed = "".join(c for c in digits if c.isascii() and c.isdigit())[:12]
        if not secrets.compare_digest(typed.encode(), pin.encode()):
            wrong = self._wrong.get(code, 0) + 1
            self._wrong[code] = wrong
            if wrong >= TRIES:
                self.pins[code], self._wrong[code] = new_pin(), 0
                self._paused[code] = now + PAUSE_S
                log.info("phone camera: %d wrong pairing codes, so a new code was made", TRIES)
            return 403, ""
        self._wrong[code] = 0
        key = self.new_key(code)
        log.info("phone camera: a phone paired")
        return 200, key

    def new_key(self, code: str) -> str:
        """A new phone key for a leaf, as the right pairing code gives. Also for an app already paired with the
        Control API (phone.cameraKey: the companion app), so it needn't pair a second time. The leaf's Forget
        phones still cuts it off. Lock held."""
        key = secrets.token_urlsafe(24)
        self._keys[code] = [*self._keys.get(code, []), _hash(key)][-KEYS_KEPT:]
        self._write_keys()
        return key

    def knows(self, code: str, key: str) -> bool:
        """A paired phone's key. Lock held."""
        if not key:
            return False
        mine = _hash(key)
        return any(secrets.compare_digest(mine, h) for h in self._keys.get(code, []))

    def forget(self, code: str) -> None:
        """Unpair every phone of a leaf (its pop-up's Forget phones)."""
        with self.lock:
            self._keys.pop(code, None)
            self._write_keys()
            if code in self.sessions:
                self.sessions[code] = Session()

    def _read_keys(self) -> dict[str, list[str]]:
        try:
            got = json.loads((self.folder / "paired.json").read_text("utf-8"))
        except (OSError, ValueError):
            return {}
        if not isinstance(got, dict):
            return {}
        return {str(k): [str(h) for h in v][-KEYS_KEPT:] for k, v in got.items() if isinstance(v, list)}

    def _write_keys(self) -> None:
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            mine = {code: hashes for code, hashes in self._keys.items() if hashes}
            (self.folder / "paired.json").write_text(json.dumps(mine), "utf-8")
        except OSError as exc:
            log.warning("phone camera: couldn't keep the paired phones: %s", exc)

    def note_stream_size(self, code: str, size: tuple[int, int]) -> None:
        """The engine's word on the picture size of this leaf's phone stream (Oak: called from the render thread
        with the decoded picture's real size), so the leaf turns and takes the phone's shape as with the page."""
        with self.lock:
            s = self.sessions.get(code)
            if s is not None and size[0] > 0 and size[1] > 0:
                s.stream_video = (int(size[0]), int(size[1]))
        wake = self.on_new_size
        if wake is not None:  # the window refits now, not on its next quarter-second look
            try:
                wake()
            except Exception:  # noqa: BLE001 (render thread: never)
                pass

    def stream_live(self, code: str) -> bool:
        """A phone is streaming this leaf's picture straight to the engine: a /stream request is open, or a piece
        came within STREAM_LIVE_S. False lets the leaf go back to its page (an older app, another phone)."""
        with self.lock:
            relay = self.relays.get(code)
        return relay is not None and (relay.open > 0 or time.monotonic() - relay.last < STREAM_LIVE_S)

    def video_size(self, code: str) -> tuple[int, int] | None:
        """The phone's picture as the leaf last received it (turned as the phone is held), while it's sending."""
        if self.stream_live(code):
            with self.lock:
                s = self.sessions.get(code)
                if s is not None and s.stream_video:
                    return s.stream_video
        with self.lock:
            s = self.sessions.get(code)
            if s is None or not s.video_at or time.monotonic() - s.video_at > SEEN_FOR_S:
                return None
            return s.video

    def paused(self, code: str) -> bool:
        """Its phone paused the camera (still connected, sending nothing): said on the leaf's pop-up."""
        with self.lock:
            relay = self.relays.get(code)
        return relay is not None and relay.paused()

    def connected(self, code: str) -> bool:
        with self.lock:
            s = self.sessions.get(code)
            return s is not None and s.state == "live" and time.monotonic() - s.seen < SEEN_FOR_S

    def _listen(self, host: str, port: int, context: ssl.SSLContext | None) -> _Server:
        handler = _handler(self, phone=context is not None)
        last: OSError | None = None
        for p in [port, *range(port + 2, port + 40, 2), 0]:  # the phone's and the view's ports stay apart
            try:
                server = _Server((host, p), handler)
            except OSError as exc:
                last = exc
                continue
            server.context = context
            self._servers.append(server)
            return server
        raise last or OSError("no free port")

    def _note(self) -> dict:
        """phone.json: the certificate's end, the port it last had, this PC's id for the apps."""
        try:
            about = json.loads((self.folder / "phone.json").read_text("utf-8"))
        except (OSError, ValueError):
            return {}
        return about if isinstance(about, dict) else {}

    def _keep(self, **values) -> None:
        about = {**self._note(), **values}
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            (self.folder / "phone.json").write_text(json.dumps(about), "utf-8")
        except OSError as exc:
            log.warning("phone camera: couldn't keep %s: %s", ", ".join(values), exc)

    def _kept_port(self) -> int:
        """The phone page's port from last time (a linked phone finds it there), else PHONE_PORT."""
        port = self._note().get("port")
        return port if isinstance(port, int) and 1024 <= port <= 65535 else PHONE_PORT

    def pc_id(self) -> str:
        """This PC's id for the apps (pcId, mDNS id=): 16 hex, made once and kept."""
        kept = self._note().get("pcId")
        if isinstance(kept, str) and re.fullmatch(r"[0-9a-f]{16}", kept):
            return kept
        made = secrets.token_hex(8)
        self._keep(pcId=made)
        return made

    def fingerprint(self) -> str:
        """SHA-256 of the page's certificate (DER) as lowercase hex: the apps pin it. "" before the first start."""
        if self._fingerprint:
            return self._fingerprint
        try:
            pem = (self.folder / "phone.crt").read_text("ascii")
        except OSError:
            return ""
        self._fingerprint = hashlib.sha256(ssl.PEM_cert_to_DER_cert(pem)).hexdigest()
        return self._fingerprint

    def _certificate(self) -> tuple[Path, Path]:
        """The kept certificate, made again only when it's missing or near its end: not when the home address
        changes, since the apps pin it (phone-link-protocol.md) and a new one meant linking the phone again. It
        stays under 398 days (phones refuse longer ones), and the apps learn a renewed one from phone.cameras."""
        from sprigcast.core import selfsigned

        self.folder.mkdir(parents=True, exist_ok=True)
        cert, key = self.folder / "phone.crt", self.folder / "phone.key"
        want = self.address or ""
        until = self._note().get("until", 0)
        fresh = isinstance(until, (int, float)) and until > time.time() + 7 * 86400
        if not (fresh and cert.is_file() and key.is_file()):
            pem, private = selfsigned.make([want] if want else [])
            cert.write_text(pem, "ascii")
            key.write_text(private, "ascii")
            self._keep(address=want, until=time.time() + 390 * 86400)
            self._fingerprint = ""
            log.info("phone camera: made the page's certificate")
        return cert, key

    # Requests (server threads) ------------------------------------------------------------------------

    def note_status(self, code: str, battery: tuple[int, bool] | None) -> None:
        """What the companion app says about its phone (phone.update): its battery for now."""
        with self.lock:
            session = self.sessions.setdefault(code, Session())
            low_before = session.battery is not None and session.battery[0] <= LOW_BATTERY and not session.battery[1]
            session.battery = battery
            low = battery is not None and battery[0] <= LOW_BATTERY and not battery[1]
        if low and not low_before:
            log.info("phone camera: the phone's battery is low (%d%%, not charging)", battery[0])

    def battery_words(self, code: str) -> str:
        """"Battery 54%", "Battery 54%, charging" or "" (the app hasn't said), for the leaf's pop-up."""
        with self.lock:
            session = self.sessions.get(code)
            battery = session.battery if session is not None else None
        if battery is None:
            return ""
        from sprigcast.core.lang import tr

        pct, charging = battery
        return tr("Battery {pct}%, charging", pct=pct) if charging else tr("Battery {pct}%", pct=pct)

    def stream_port(self, code: str) -> int | None:
        """The 127.0.0.1 port the engine reads this leaf's phone stream from, or None while none was sent."""
        with self.lock:
            relay = self.relays.get(code)
        return relay.port if relay is not None else None

    def relay(self, code: str) -> StreamRelay:
        """This leaf's stream relay, made the first time its phone streams (call with self.lock held)."""
        relay = self.relays.get(code)
        if relay is None:
            relay = self.relays[code] = StreamRelay(on_open=lambda: self.ask_keyframe(code))
        return relay

    def tell(self, name: str, data: dict) -> None:
        """A phone-link event to the apps (any thread)."""
        send = self.on_event
        if send is not None:
            try:
                send(name, data)
            except Exception:  # noqa: BLE001 (the window is closing)
                pass

    def ask_keyframe(self, code: str) -> None:
        """The engine just opened this leaf's stream: its phone sends a keyframe now, so the picture shows at once
        instead of at the phone's next one (up to 2 s). At most once every KEYFRAME_EVERY_S per leaf."""
        now = time.monotonic()
        with self.lock:
            if now - self._keyframe_at.get(code, -KEYFRAME_EVERY_S) < KEYFRAME_EVERY_S:
                return
            self._keyframe_at[code] = now
        self.tell("phone.keyframe", {"code": code})

    def turned_away(self, code: str, status: int, what: str) -> None:
        """Log a phone's request turned away (an unknown leaf code, 404, or a key this computer didn't pair, 401),
        once a minute per code: build 5 said nothing while a phone looped against a leaf gone after a reset
        (Hawthorn). Only the code's first 4 characters are logged."""
        now = time.monotonic()
        with self.lock:
            if now - self._turned_said.get((code, status), -TURNED_SAY_S) < TURNED_SAY_S:
                return
            self._turned_said[(code, status)] = now
        why = ("no Phone leaf has its code now (the leaf was removed or made again); link the phone again"
               if status == 404 else "its key isn't one this computer paired; the phone pairs again")
        log.info("phone camera: a phone's %s (code %s…) was turned away (%d): %s", what or "page", code[:4], status, why)

    def session(self, code: str) -> Session | None:
        if code not in self.codes:
            return None
        return self.sessions.setdefault(code, Session())


def _handler(server: PhoneServer, phone: bool):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        server_version = "SprigCast"
        sys_version = ""

        def log_message(self, *args) -> None:  # never the address or code in the log
            pass

        def _send(self, code: int, body: bytes = b"", kind: str = "text/plain; charset=utf-8",
                  retry_after: int = 0) -> None:
            self.send_response(code)
            if retry_after:
                self.send_header("Retry-After", str(retry_after))
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def _refuse_stream(self, code: int, retry_after: int = 0) -> None:
            """Turn a /stream away so the phone reads the answer: send it, say we're done writing, read (and drop)
            what the phone already sent for a moment, then close."""
            self.close_connection = True
            try:
                self._send(code, retry_after=retry_after)
                self.wfile.flush()
                self.connection.shutdown(socket.SHUT_WR)
            except OSError:
                return
            ends = time.monotonic() + REFUSE_DRAIN_S
            left = REFUSE_DRAIN
            try:
                while left > 0 and time.monotonic() < ends:
                    self.connection.settimeout(max(0.05, ends - time.monotonic()))
                    piece = self.connection.recv(min(left, STREAM_PIECE))
                    if not piece:
                        break
                    left -= len(piece)
            except (OSError, ValueError):
                pass

        def _route(self):
            if not is_home(self.client_address[0]):
                self._send(403)
                return None
            url = urlparse(self.path)
            parts = [p for p in url.path.split("/") if p]
            if parts == ["favicon.ico"]:
                self._send(204)  # the page helper asks for one at each start (a 404 in chromium.log, Dew 0.7 build 4)
                return None
            want = "phone" if phone else "view"
            if len(parts) < 2 or parts[0] != want:
                self._send(404)
                return None
            with server.lock:
                session = server.session(parts[1])
            if session is None:
                if len(parts) > 2 and parts[2] == "stream":  # said: a refused stream closed with nothing in the log
                    log.info("phone camera: a phone's stream was turned away: no Phone leaf has its code now (404)")
                    self._refuse_stream(404)
                    return None
                if phone:
                    server.turned_away(parts[1], 404, parts[2] if len(parts) > 2 else "")
                self._send(404)
                return None
            return session, parts[1], parts[2] if len(parts) > 2 else "", parse_qs(url.query)

        def _body(self) -> str | None:
            if "chunked" in (self.headers.get("Transfer-Encoding") or "").lower():
                # The iPhone app sent its offer in chunks: read as no body, the empty offer was stored and the
                # chunk bytes left over broke the next request with a 400 (Maple/Hawthorn, 0.6 build 4).
                return self._chunked()
            size = int(self.headers.get("Content-Length") or 0)
            if size > MAX_SDP:
                self._send(413)
                return None
            return self.rfile.read(size).decode("utf-8", errors="replace")

        def _pieces(self):
            """The request body as it comes, piece by piece: chunked (the phone's endless stream) or sized."""
            if "chunked" in (self.headers.get("Transfer-Encoding") or "").lower():
                while True:
                    size = int(self.rfile.readline(64).split(b";", 1)[0].strip() or b"0", 16)
                    if size == 0:
                        return
                    while size > 0:
                        piece = self.rfile.read(min(size, STREAM_PIECE))
                        if not piece:
                            return
                        size -= len(piece)
                        yield piece
                    self.rfile.readline(8)
            left = int(self.headers.get("Content-Length") or 0)
            while left > 0:
                piece = self.rfile.read1(min(left, STREAM_PIECE)) if hasattr(self.rfile, "read1") else \
                    self.rfile.read(min(left, STREAM_PIECE))
                if not piece:
                    return
                left -= len(piece)
                yield piece

        def _stream(self, session, code: str) -> None:
            """The phone's video (and sound) as MPEG-TS, copied to the leaf's relay as each piece arrives."""
            with server.lock:
                known = server.knows(code, self.headers.get("X-Key", ""))
                relay = server.relay(code) if known else None
                if known:
                    session.state, session.seen = "live", time.monotonic()
            if relay is None:
                # The Mac closed a phone's first stream 26 ms after it opened with no line saying why (Hawthorn,
                # 0.6 build 5): a stream with an old key is turned away here.
                log.info("phone camera: a phone's stream was turned away: its key isn't one this computer paired "
                         "(401); the phone pairs again")
                self._refuse_stream(401)
                return
            said = (self.headers.get("X-Stream") or "").strip().lower()
            what = said if said in STREAM_KINDS else "picture"  # (apps before X-Stream sent their screen)
            if relay.unread_s() >= NO_READER_STOP_S:
                self._refuse_stream(503, retry_after=RETRY_AFTER_S)
                return
            mine = relay.begin()
            with server.lock:
                relay.open += 1
                relay.kind = what
            log.info("phone camera: a phone is streaming its %s to the engine (port %d)", what, relay.port)
            sent = 0
            unread = False
            began = time.monotonic()
            told, told_at = 0, began
            try:
                for piece in self._pieces():
                    if not relay.send(mine, piece):
                        log.info("phone camera: a newer stream from the phone took over")
                        break
                    sent += len(piece)
                    session.seen = now = time.monotonic()
                    if relay.unread_s() >= NO_READER_STOP_S:
                        log.info("phone camera: nothing has read the phone's %s for %.0f s (its leaf isn't shown); "
                                 "the phone is told to stop and try again in %d s", what, relay.unread_s(),
                                 RETRY_AFTER_S)
                        unread = True
                        break
                    if now - told_at >= HEALTH_EVERY_S:  # phone.health: pushed, so the phone needn't ask
                        told_at, behind = now, relay.behind_ms()
                        gap = relay.sound_behind_ms()
                        apart = gap is not None and abs(gap) >= SOUND_GAP_SAY_MS
                        if behind or told or apart:
                            server.tell("phone.health", {"code": code, "behindMs": behind, "soundBehindMs": gap})
                        told = behind or apart
            except (OSError, ValueError) as exc:
                log.info("phone camera: the phone's stream ended after %.1f s (%s: %s)", time.monotonic() - began,
                         type(exc).__name__, str(exc)[:120])
            with server.lock:
                relay.open -= 1
            self.close_connection = True
            log.info("phone camera: the phone stopped streaming after %.1f s (%.1f MB received)",
                     time.monotonic() - began, sent / 1e6)
            if unread:
                self._refuse_stream(503, retry_after=RETRY_AFTER_S)
                return
            try:
                self._send(200, b"{}", "application/json")
            except OSError:
                pass

        def _chunked(self) -> str | None:
            data = b""
            try:
                while True:
                    size = int(self.rfile.readline(64).split(b";", 1)[0].strip() or b"0", 16)
                    if size == 0:
                        while self.rfile.readline(1024).strip():  # trailers, then the blank line
                            pass
                        break
                    if len(data) + size > MAX_SDP:
                        self._send(413)
                        self.close_connection = True
                        return None
                    data += self.rfile.read(size)
                    self.rfile.readline(8)  # the chunk's own line end
            except (ValueError, OSError):
                log.info("phone camera: a request's chunked body couldn't be read")
                self._send(400)
                self.close_connection = True
                return None
            return data.decode("utf-8", errors="replace")

        def do_GET(self) -> None:
            route = self._route()
            if route is None:
                return
            session, code, what, query = route
            after = int((query.get("after") or query.get("id") or ["0"])[0] or 0)
            if phone:
                if what == "":
                    self._send(200, PHONE_PAGE.encode("utf-8"), "text/html; charset=utf-8")
                    return
                with server.lock:
                    known = server.knows(code, self.headers.get("X-Key", ""))
                    if known:
                        session.seen = time.monotonic()
                    ready = known and what == "answer" and session.answer_id == after and session.answer
                if known and what == "caps":  # what this SprigCast takes at /stream (Hawthorn, Briar)
                    self._send(200, json.dumps(stream_caps()).encode(), "application/json")
                    return
                if known and what == "health":  # how far behind the engine side is, so the phone can ease off
                    with server.lock:
                        relay = server.relays.get(code)
                    behind = relay.behind_ms() if relay is not None else 0
                    gap = relay.sound_behind_ms() if relay is not None else None
                    self._send(200, json.dumps({"behindMs": behind, "soundBehindMs": gap}).encode(),
                               "application/json")
                    return
                with server.lock:
                    answer = session.answer
                if not known:
                    server.turned_away(code, 401, what)
                    self._send(401)
                elif ready:
                    self._send(200, json.dumps({"sdp": answer}).encode(), "application/json")
                else:
                    self._send(204)
                return
            if what == "":
                self._send(200, VIEW_PAGE.encode("utf-8"), "text/html; charset=utf-8")
                return
            with server.lock:
                if what == "offer":
                    if not session.view_asked:
                        log.info("phone camera: the leaf's page is listening for its phone")
                    session.view_asked, session.unheard_said = time.monotonic(), False
                newer = what == "offer" and session.offer_id > after and session.offer
                body = json.dumps({"id": session.offer_id, "sdp": session.offer}) if newer else ""
            self._send(200, body.encode(), "application/json") if newer else self._send(204)

        def do_POST(self) -> None:
            route = self._route()
            if route is None:
                return
            session, code, what, query = route
            if phone and what == "stream":
                self._stream(session, code)
                return
            text = self._body()
            if text is None:
                return
            if phone and what == "pair":
                with server.lock:
                    status, key = server.pair(code, text)
                if status == 403:
                    time.sleep(WRONG_S)  # this request's own thread: guessing is slow
                self._send(status, json.dumps({"key": key}).encode() if key else b"{}", "application/json")
                return
            with server.lock:
                known = not phone or server.knows(code, self.headers.get("X-Key", ""))
            if not known:
                server.turned_away(code, 401, what)
                self._send(401)
                return
            with server.lock:
                if phone and what == "offer":
                    session.offer_id += 1
                    session.offer, session.answer, session.answer_id = text, "", 0
                    session.state, session.seen = "connecting", time.monotonic()
                    reply = json.dumps({"id": session.offer_id}).encode()
                elif phone and what == "state":
                    state = text.strip()[:16]
                    if state == "ended" and session.state != "ended":
                        log.info("phone camera: the phone stopped sending")
                    session.state, session.seen = state, time.monotonic()
                    reply = b"{}"
                elif not phone and what == "report":
                    line = _report_line(text)
                    size = _report_size(text)
                    if size:
                        session.video, session.video_at = size, time.monotonic()
                    if _pictures_arriving(text, session.frames):  # live by what arrives, whatever sends it (the
                        session.state, session.seen = "live", time.monotonic()  # companion app posts no /state)
                    session.frames = _report_frames(text)
                    changed = report_changed(line, session.report, session.report_at, time.monotonic())
                    session.report = line
                    if changed:
                        session.report_at = time.monotonic()
                    reply = b"{}"
                    if line and changed:
                        log.info("phone camera: on this PC: %s", line)
                elif not phone and what == "answer":
                    session.answer_id = int((query.get("id") or ["0"])[0] or 0)
                    session.answer = text
                    reply = b"{}"
                else:
                    reply = None
            if reply is None:
                self._send(404)
            else:
                self._send(200, reply, "application/json")
            if phone and what == "offer":
                log.info("phone camera: a phone is connecting")
                with server.lock:
                    quiet = time.monotonic() - session.view_asked if session.view_asked else None
                    say = (quiet is None or quiet > VIEW_QUIET_S) and not session.unheard_said
                    if say:
                        session.unheard_said = True
                if say:
                    # The phone's offers went unanswered for good on a Mac and the log only said "a phone is
                    # connecting" (Maple, 0.6 build 4): whether the leaf's page was asking at all is now said.
                    log.warning("phone camera: no leaf page is asking for this phone's offers (%s): is its leaf in "
                                "the garden and its page running?",
                                "never since SprigCast started" if quiet is None else f"for {quiet:.0f} s")

    return Handler


# The pages ------------------------------------------------------------------------------------------------

PHONE_PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="theme-color" content="#121816">
<title>SprigCast Phone Camera</title>
<style>
:root { color-scheme: dark; --bg: #121816; --card: #1b2420; --edge: #2c3a33; --text: #e8f0ec; --soft: #9fb3a9;
        --accent: #4fd68b; --live: #ff5c8a; }
* { box-sizing: border-box; }
body { margin: 0; background: var(--bg); color: var(--text); font: 16px/1.4 system-ui, -apple-system, sans-serif;
       min-height: 100vh; padding: max(16px, env(safe-area-inset-top)) 16px max(16px, env(safe-area-inset-bottom)); }
h1 { font-size: 20px; margin: 4px 4px 14px; }
.card { background: var(--card); border: 1px solid var(--edge); border-radius: 18px; padding: 16px; margin-bottom: 14px; }
video { width: 100%; max-height: 62vh; border-radius: 12px; background: #000; display: block; object-fit: contain;
        aspect-ratio: 16 / 9; }
video.sized { aspect-ratio: auto; }
.hidden { display: none; }
input.pin { width: 100%; background: #0e1412; color: var(--text); border: 1px solid var(--edge); border-radius: 14px;
            padding: 14px 16px; font: 600 28px/1.2 ui-monospace, monospace; letter-spacing: 10px; text-align: center;
            margin: 4px 0 12px; }
.pair h2 { font-size: 17px; margin: 2px 2px 10px; }
.wrong { color: var(--live); }
body.full { overflow: hidden; }
body.full video#me { position: fixed; inset: 0; width: 100vw; height: 100vh; max-height: none; border-radius: 0;
                     aspect-ratio: auto !important; object-fit: cover; z-index: 10; }
.over { display: none; position: fixed; z-index: 11; }
body.full .over { display: flex; }
#fullstate { top: max(14px, env(safe-area-inset-top)); left: 14px; align-items: center; gap: 8px;
             background: rgba(12, 18, 15, 0.72); border-radius: 999px; padding: 8px 14px; font-size: 15px; }
#fullstate .dot { width: 10px; height: 10px; border-radius: 50%; background: var(--soft); }
#fullstate.live .dot { background: var(--live); box-shadow: 0 0 10px var(--live); }
#unfull { top: max(14px, env(safe-area-inset-top)); right: 14px; flex: none; width: 48px; min-height: 48px;
          height: 48px; padding: 0; border-radius: 50%; background: rgba(12, 18, 15, 0.72); font-size: 22px;
          align-items: center; justify-content: center; }
.state { display: flex; align-items: center; gap: 10px; padding: 4px 2px 12px; color: var(--soft); }
.dot { width: 10px; height: 10px; border-radius: 50%; background: var(--soft); flex: none; }
.live .dot { background: var(--live); box-shadow: 0 0 10px var(--live); }
.live { color: var(--text); }
.row { display: flex; gap: 10px; flex-wrap: wrap; }
button { flex: 1 1 140px; min-height: 48px; border-radius: 14px; border: 1px solid var(--edge); background: #24302a;
         color: var(--text); font: inherit; font-weight: 600; padding: 10px 16px; }
button.go { background: var(--accent); color: #0c1a12; border-color: var(--accent); }
button.on { border-color: var(--accent); }
label { display: flex; justify-content: space-between; align-items: center; gap: 12px; padding: 8px 2px; }
select { background: #0e1412; color: var(--text); border: 1px solid var(--edge); border-radius: 12px;
         padding: 10px 14px; font: inherit; }
p { color: var(--soft); margin: 8px 2px 0; }
</style></head>
<body>
<h1>SprigCast Phone Camera</h1>
<div class="card pair hidden" id="pair">
  <h2>Enter the code shown in SprigCast</h2>
  <input class="pin" id="pin" inputmode="numeric" autocomplete="one-time-code" maxlength="7" placeholder="000000"
         aria-label="6-digit code">
  <div class="row"><button class="go" id="connect">Connect</button></div>
  <p id="pairnote">Open the Phone Camera leaf's settings on your PC to see the code.</p>
</div>
<div class="over" id="fullstate"><span class="dot"></span><span id="fullwords">Not sending yet</span></div>
<button class="over" id="unfull" aria-label="Leave full screen">&times;</button>
<div id="main" class="hidden">
<div class="card">
  <div class="state" id="state"><span class="dot"></span><span id="words">Not sending yet</span></div>
  <video id="me" autoplay playsinline muted></video>
</div>
<div class="card">
  <div class="row">
    <button class="go" id="go">Start</button>
    <button id="flip">Switch camera</button>
  </div>
  <div class="row" style="margin-top: 10px"><button id="full">Full screen</button></div>
  <label>Microphone <select id="mic"><option value="on">On</option><option value="off">Off</option></select></label>
  <label>Quality <select id="quality"><option value="720">720p</option><option value="1080">1080p</option>
    <option value="480">480p</option></select></label>
  <p>Keep this page open while you stream. Your phone talks to your PC directly over your Wi-Fi.</p>
</div>
</div>
<script>
const base = location.pathname.replace(/\\/$/, "");
const $ = (id) => document.getElementById(id);
let pc = null, stream = null, facing = "user", wake = null, offerId = 0, running = false;
const say = (text, live) => {
  $("words").textContent = $("fullwords").textContent = text;
  $("state").classList.toggle("live", !!live); $("fullstate").classList.toggle("live", !!live);
};
function full(on) {  // the camera view fills the phone's screen (user 2026-11-26)
  document.body.classList.toggle("full", on);
  try {
    if (on && document.documentElement.requestFullscreen && !document.fullscreenElement) {
      document.documentElement.requestFullscreen({navigationUI: "hide"}).catch(() => {});
    } else if (!on && document.fullscreenElement) document.exitFullscreen().catch(() => {});
  } catch (e) {}
}
const store = "sprigcast-key:" + base;
let key = "";
try { key = localStorage.getItem(store) || ""; } catch (e) {}
const heads = () => ({"X-Key": key});
function unpaired() {  // SprigCast doesn't know this phone (yet, or any more)
  if (running) stop(true);
  key = ""; try { localStorage.removeItem(store); } catch (e) {}
  $("main").classList.add("hidden"); $("pair").classList.remove("hidden");
}
function paired() { $("pair").classList.add("hidden"); $("main").classList.remove("hidden"); }
async function post(what, body) {
  const r = await fetch(`${base}/${what}`, {method: "POST", body, cache: "no-store", headers: heads()});
  if (r.status === 401) unpaired();
  return r;
}
async function connect() {
  const digits = $("pin").value.replace(/\\D/g, "");
  if (digits.length !== 6) { $("pairnote").textContent = "The code has 6 digits."; return; }
  $("connect").disabled = true;
  const r = await fetch(`${base}/pair`, {method: "POST", body: digits, cache: "no-store"}).catch(() => null);
  $("connect").disabled = false;
  $("pairnote").classList.toggle("wrong", !r || !r.ok);
  if (r && r.ok) {
    key = (await r.json()).key;
    try { localStorage.setItem(store, key); } catch (e) {}
    $("pin").value = ""; $("pairnote").textContent = "";
    paired();
  } else if (r && r.status === 429) {
    $("pairnote").textContent = "Too many tries. Wait half a minute, then enter the new code shown in SprigCast.";
  } else if (r && r.status === 403) {
    $("pairnote").textContent = "That code isn't right. Check it in SprigCast and try again.";
  } else {
    $("pairnote").textContent = "SprigCast didn't answer. Is it open on your PC?";
  }
}
async function media() {
  const h = +$("quality").value, w = Math.round(h * 16 / 9);
  return navigator.mediaDevices.getUserMedia({
    video: {facingMode: facing, width: {ideal: w}, height: {ideal: h}, frameRate: {ideal: 30, max: 30}},
    audio: $("mic").value === "on" ? {echoCancellation: false, noiseSuppression: false, autoGainControl: false} : false,
  });
}
function gathered(peer) {
  return new Promise((done) => {
    if (peer.iceGatheringState === "complete") return done();
    const check = () => { if (peer.iceGatheringState === "complete") done(); };
    peer.addEventListener("icegatheringstatechange", check);
    setTimeout(done, 2500);
  });
}
async function start() {
  if (!navigator.mediaDevices) { say("This page needs a secure connection. Open the address from the QR code again."); return; }
  running = true;
  $("go").textContent = "Stop";
  say("Starting the camera…");
  try {
    if (stream) stream.getTracks().forEach((t) => t.stop());
    stream = await media();
  } catch (e) {
    say("The camera couldn't start: allow the camera for this page, then press Start.");
    running = false; $("go").textContent = "Start"; return;
  }
  $("me").srcObject = stream;
  $("me").onloadedmetadata = $("me").onresize = () => {  // the whole picture SprigCast gets, in its shape (turns too)
    const v = $("me");
    if (v.videoWidth && v.videoHeight) { v.style.aspectRatio = `${v.videoWidth} / ${v.videoHeight}`; v.classList.add("sized"); }
  };
  if (pc) pc.close();
  pc = new RTCPeerConnection({iceServers: []});
  for (const track of stream.getTracks()) {
    const sender = pc.addTrack(track, stream);
    if (track.kind === "video") {
      track.contentHint = "motion";
      const p = sender.getParameters();
      p.encodings = [{maxBitrate: +$("quality").value >= 1080 ? 6000000 : 3500000, maxFramerate: 30}];
      p.degradationPreference = "maintain-framerate";
      sender.setParameters(p).catch(() => {});
    }
  }
  pc.onconnectionstatechange = () => {
    const s = pc.connectionState;
    if (s === "connected") { say("Live in SprigCast", true); post("state", "live").catch(() => {}); }
    else if (s === "failed" || s === "disconnected") { say("Lost SprigCast. Trying again…"); post("state", "ended").catch(() => {}); retry(); }
  };
  await pc.setLocalDescription(await pc.createOffer());
  await gathered(pc);
  say("Waiting for SprigCast…");
  const r = await post("offer", pc.localDescription.sdp).catch(() => null);
  if (r && r.status === 401) return;
  if (!r || !r.ok) { say("SprigCast didn't answer. Is it open on your PC?"); retry(); return; }
  offerId = (await r.json()).id;
  const mine = offerId;
  for (let i = 0; i < 120 && running && mine === offerId; i++) {
    const a = await fetch(`${base}/answer?id=${mine}`, {cache: "no-store", headers: heads()}).catch(() => null);
    if (a && a.status === 401) { unpaired(); return; }
    if (a && a.status === 200) {
      await pc.setRemoteDescription({type: "answer", sdp: (await a.json()).sdp});
      return;
    }
    await new Promise((ok) => setTimeout(ok, 500));
  }
  if (running && mine === offerId) { say("SprigCast didn't answer. Is the Phone Camera leaf in your bloom?"); retry(); }
}
let again = null;
function retry() { clearTimeout(again); if (running) again = setTimeout(start, 3000); }
function stop(quiet) {
  running = false; clearTimeout(again);
  if (pc) pc.close(); pc = null;
  if (stream) stream.getTracks().forEach((t) => t.stop()); stream = null;
  $("me").srcObject = null;
  if (!quiet) post("state", "ended").catch(() => {});
  say("Not sending"); $("go").textContent = "Start";
}
async function keepAwake() {
  try { if ("wakeLock" in navigator) wake = await navigator.wakeLock.request("screen"); } catch (e) {}
}
$("go").onclick = () => { if (running) stop(); else { keepAwake(); start(); } };
$("connect").onclick = connect;
$("full").onclick = () => full(true);
$("unfull").onclick = () => full(false);
document.addEventListener("fullscreenchange", () => { if (!document.fullscreenElement) full(false); });
$("pin").addEventListener("keydown", (e) => { if (e.key === "Enter") connect(); });
if (key) paired(); else unpaired();
$("flip").onclick = () => { facing = facing === "user" ? "environment" : "user"; if (running) start(); };
try { const m = localStorage.getItem("sprigcast-mic"); if (m === "on" || m === "off") $("mic").value = m; } catch (e) {}
$("mic").onchange = $("quality").onchange = () => {
  try { localStorage.setItem("sprigcast-mic", $("mic").value); } catch (e) {}
  if (running) start();
};
document.addEventListener("visibilitychange", () => { if (document.visibilityState === "visible" && running) keepAwake(); });
setInterval(() => { if (running && pc && pc.connectionState === "connected") post("state", "live").catch(() => {}); }, 2000);
</script>
</body></html>
"""


PHONE_PAGE = machine_words(PHONE_PAGE)  # "Is it open on your Mac?": this computer's own word (user 2026-12-18)

VIEW_PAGE = """<!doctype html>
<html><head><meta charset="utf-8"><title>Phone Camera</title>
<style>html, body { margin: 0; height: 100%; background: transparent; overflow: hidden; }
video, canvas { width: 100%; height: 100%; object-fit: contain; display: block; }
canvas { position: fixed; inset: 0; visibility: hidden; }</style></head>
<body><video id="v" autoplay playsinline></video><canvas id="held"></canvas>
<script>
// Turning the phone: its pictures come in the new shape a moment before this page takes that shape, and in
// between they showed small in the old one (PC 2026-11-26). The last picture of the page's own shape is kept
// on top until the page has turned too.
(() => {
  const v = document.getElementById("v"), held = document.getElementById("held");
  let n = 0;
  const wide = (w, h) => w > h * 1.05 ? 1 : h > w * 1.05 ? -1 : 0;
  // No new picture for STALE_MS (the phone's screen went off, its page closed): the leaf goes blank instead of
  // keeping the last picture frozen, and shows again with the next picture (26r, 2026-11-26).
  // A Phone Screen leaf keeps its last picture while the link holds: a phone sends its screen only when something
  // on it changes, so a still screen went blank after 2 s (user 2026-12-09, Briar).
  const STALE_MS = 2000, holdStill = new URLSearchParams(location.search).get("screen") === "1";
  let last = performance.now(), when = -1;
  setInterval(() => {
    if (!v.requestVideoFrameCallback && v.currentTime !== when) { when = v.currentTime; last = performance.now(); seen = true; cleared = false; }
    const stale = performance.now() - last > STALE_MS
      && !(holdStill && typeof pc !== "undefined" && pc && pc.connectionState === "connected");
    v.style.visibility = stale ? "hidden" : "visible";
    if (stale) held.style.visibility = "hidden";
    if (stale !== cleared) { cleared = stale; report(); }  // said in SprigCast's log as it happens
  }, 250);
  const look = () => {
    // A picture: not cleared any more, before anything reports (the first picture's resize report said "cleared"
    // on every connect, Maple 0.6 build 4).
    if (v.requestVideoFrameCallback) { last = performance.now(); seen = true; cleared = false; v.style.visibility = "visible"; }
    const pic = wide(v.videoWidth, v.videoHeight), page = wide(innerWidth, innerHeight);
    const turning = pic !== 0 && page !== 0 && pic !== page;
    // One picture at a time (user, Mac 0.6 build 4: on a turn the upright and sideways pictures showed together
    // for a moment): the held one alone until the page has turned too, then the live one alone, in one step.
    if (turning) {
      held.style.visibility = held.width ? "visible" : "hidden";
      v.style.opacity = held.width ? "0" : "1";
    } else {
      held.style.visibility = "hidden";
      v.style.opacity = "1";
      if (v.videoWidth && n++ % 3 === 0) {  // every third picture: light, and at most a tenth of a second old
        if (held.width !== v.videoWidth || held.height !== v.videoHeight) {
          held.width = v.videoWidth; held.height = v.videoHeight;
        }
        held.getContext("2d").drawImage(v, 0, 0);
      }
    }
    if (v.requestVideoFrameCallback) v.requestVideoFrameCallback(look); else setTimeout(look, 33);
  };
  if (v.requestVideoFrameCallback) v.requestVideoFrameCallback(look); else setTimeout(look, 33);
  addEventListener("resize", () => { if (wide(v.videoWidth, v.videoHeight) === wide(innerWidth, innerHeight)) held.style.visibility = "hidden"; });
})();
const base = location.pathname.replace(/\\/$/, "");
// seen: a picture came on this connection; only then can it clear (26t: "cleared" was logged as a phone connected,
// before its first picture).
let pc = null, have = 0, cleared = false, seen = false;
function gathered(peer) {
  return new Promise((done) => {
    if (peer.iceGatheringState === "complete") return done();
    peer.addEventListener("icegatheringstatechange", () => { if (peer.iceGatheringState === "complete") done(); });
    setTimeout(done, 2500);
  });
}
// The phone's mic: Web Audio hears a WebRTC stream only from the stream itself (createMediaStreamSource), not
// from the <video> playing it, so SprigCast's page sound script (Qt WebEngine's, before CEF) heard silence and the
// mic never reached the mixer (PC 2026-11-26). Connected to the output, the script takes it to the mixer.
let ears = null, heard = null;
function hear(track) {
  try {
    ears = ears || new AudioContext({sampleRate: 48000});
    if (heard) heard.disconnect();
    heard = ears.createMediaStreamSource(new MediaStream([track]));
    heard.connect(ears.destination);
    if (ears.state !== "running") ears.resume().catch(() => {});
  } catch (x) {}
}
async function answer(offer) {
  seen = cleared = false;
  if (pc) pc.close();
  pc = new RTCPeerConnection({iceServers: []});
  pc.ontrack = (e) => {
    const v = document.getElementById("v");
    if (e.track.kind === "audio") hear(e.track);
    v.__sprigcastPlain = true;  // its sound goes through hear(): a phone's stream played by the element is silent to Web Audio
    v.muted = true;
    if (v.srcObject !== e.streams[0]) v.srcObject = e.streams[0];
    for (const r of pc.getReceivers()) { try { r.playoutDelayHint = 0; r.jitterBufferTarget = 0; } catch (x) {} }
    v.play().catch(() => {});
  };
  await pc.setRemoteDescription({type: "offer", sdp: offer.sdp});
  try {  // VP8 first: decoded in software the same way everywhere (H.264's path varies with the page engine)
    const codecs = RTCRtpReceiver.getCapabilities("video").codecs;
    // A Mac decodes H.264 on its own chip when the page engine has H.264 at all (iPhones encode it on theirs):
    // then it goes first there (Maple: VP8 from an iPhone cost ~80% of a core on the 2018 MacBook Pro).
    const mac = /Mac/.test(navigator.platform) && codecs.some((c) => /h264/i.test(c.mimeType));
    const rank = (c) => mac && /h264/i.test(c.mimeType) ? -1 : /vp8/i.test(c.mimeType) ? 0 : /vp9/i.test(c.mimeType) ? 1 : 2;
    const ordered = codecs.slice().sort((a, b) => rank(a) - rank(b));
    for (const t of pc.getTransceivers()) {
      if (t.receiver.track && t.receiver.track.kind === "video") t.setCodecPreferences(ordered);
    }
  } catch (x) {}
  await pc.setLocalDescription(await pc.createAnswer());
  await gathered(pc);
  await fetch(`${base}/answer?id=${offer.id}`, {method: "POST", body: pc.localDescription.sdp});
}
async function look() {
  try {
    const r = await fetch(`${base}/offer?after=${have}`, {cache: "no-store"});
    if (r.status === 200) { const offer = await r.json(); have = offer.id; await answer(offer); }
  } catch (e) {}
  setTimeout(look, 500);
}
look();
async function report() {  // what this PC receives, for SprigCast's log
  if (!pc) return;
  const v = document.getElementById("v");
  const out = {connection: pc.connectionState, frames: 0, width: v.videoWidth, height: v.videoHeight,
               codec: "-", audio: "-", player: v.paused ? "paused" : `playing-${v.readyState}`, cleared: cleared && seen,
               ears: ears ? ears.state : "-"};
  try {
    const stats = await pc.getStats();
    stats.forEach((s) => {
      if (s.type === "inbound-rtp" && s.kind === "video") {
        out.frames = s.framesDecoded || 0;
        out.fps = Math.round(s.framesPerSecond || 0);
        out.dropped = s.framesDropped || 0;
        const c = s.codecId && stats.get(s.codecId);
        if (c) out.codec = c.mimeType;
      }
      if (s.type === "inbound-rtp" && s.kind === "audio") out.audio = (s.packetsReceived || 0) > 0 ? "arriving" : "none";
    });
  } catch (x) {}
  fetch(`${base}/report`, {method: "POST", body: JSON.stringify(out)}).catch(() => {});
}
setInterval(report, 2000);
document.getElementById("v").addEventListener("resize", report);  // the phone turned: SprigCast hears at once
</script></body></html>
"""
