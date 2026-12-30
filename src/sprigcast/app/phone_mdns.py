"""Phones find this PC again by themselves (mDNS / Bonjour, user "All" 2026-12-10, phone-link item 3).

While the Control API listens on the home network, SprigCast answers mDNS questions for `_sprigcast._tcp.local.`:
one service, "SprigCast-<first 4 of id>", on the Control API's port, with TXT `id=<pcId> v=1 phone=<phone page
port> fp=<its certificate's fingerprint>`. A companion app whose saved address stopped working (the router gave the
PC a new one) browses for it, matches `id` and carries on, instead of asking to link again
(/mnt/project-files/root/phone-link-protocol.md).

Plain Python, no library: one UDP socket shared on port 5353 (the system's own mDNS keeps working beside it),
answering only questions about this service, so it costs nothing while nobody asks. Nothing leaves the home
network: mDNS is link-local by design.
"""

from __future__ import annotations

import logging
import socket
import struct
import threading
import time

log = logging.getLogger(__name__)

GROUP, PORT = "224.0.0.251", 5353
REJOIN_S = 300.0  # the group is joined again this often (Advert.rejoin), and at once after a sleep
SLEPT_S = 90.0  # looks come every 30 s: a gap this long is a sleep
SERVICE = "_sprigcast._tcp.local"
TTL = 120  # seconds a phone may keep an answer
A, PTR, TXT, SRV, ANY = 1, 12, 16, 33, 255
ANNOUNCE_S = (0.0, 1.0)  # said unasked when it starts (RFC 6762 8.3: at least twice, a second apart)


def name_bytes(name: str) -> bytes:
    out = b""
    for label in name.strip(".").split("."):
        raw = label.encode("utf-8")[:63]
        out += bytes([len(raw)]) + raw
    return out + b"\x00"


def read_name(data: bytes, at: int) -> tuple[str, int]:
    """A DNS name at `at` (compression pointers followed): (name, where the name ended in the message)."""
    labels, end, jumps = [], None, 0
    while True:
        if at >= len(data):
            raise ValueError("name runs past the message")
        size = data[at]
        if size & 0xC0 == 0xC0:
            if at + 1 >= len(data) or jumps > 16:
                raise ValueError("bad pointer")
            if end is None:
                end = at + 2
            at, jumps = ((size & 0x3F) << 8) | data[at + 1], jumps + 1
            continue
        if size == 0:
            return ".".join(labels), (end if end is not None else at + 1)
        labels.append(data[at + 1: at + 1 + size].decode("utf-8", "replace"))
        at += 1 + size


def questions(data: bytes) -> list[tuple[str, int, bool]]:
    """(name lower-cased, type, wants a unicast answer) for each question of a query; [] for anything else."""
    if len(data) < 12:
        return []
    _id, flags, count = struct.unpack("!HHH", data[:6])
    if flags & 0x8000:  # an answer, not a question
        return []
    out, at = [], 12
    try:
        for _ in range(min(count, 32)):
            name, at = read_name(data, at)
            qtype, qclass = struct.unpack("!HH", data[at: at + 4])
            at += 4
            out.append((name.lower().rstrip("."), qtype, bool(qclass & 0x8000)))
    except (ValueError, struct.error):
        return out
    return out


def record(name: str, rtype: int, data: bytes, ttl: int = TTL, flush: bool = True) -> bytes:
    cls = 0x0001 | (0x8000 if flush else 0)
    return name_bytes(name) + struct.pack("!HHIH", rtype, cls, ttl, len(data)) + data


def txt_bytes(values: dict[str, str]) -> bytes:
    out = b""
    for key, value in values.items():
        item = f"{key}={value}".encode("utf-8")[:255]
        out += bytes([len(item)]) + item
    return out or b"\x00"


class Advert:
    """Answers for this PC's one service. start() and stop() from the window; the answering is on a thread."""

    def __init__(self, pc_id: str, port: int, address: str, txt) -> None:
        self.pc_id, self.port, self.address = pc_id, int(port), address
        self.txt = txt  # () -> {"phone": ..., "fp": ...}: asked at each answer (the phone page may start later)
        short = pc_id[:4] or "0000"
        self.instance = f"SprigCast-{short}.{SERVICE}"
        self.host = f"sprigcast-{short}.local"
        self._sock: socket.socket | None = None
        self._stop = threading.Event()
        self.answered = 0
        self._joined_at = self._looked_at = time.time()

    def message(self, ttl: int = TTL) -> bytes:
        """The whole answer: the service, where it is, its TXT and the host's address."""
        values = {"id": self.pc_id, "v": "1", **{k: str(v) for k, v in (self.txt() or {}).items()}}
        answers = [
            record(SERVICE, PTR, name_bytes(self.instance), ttl, flush=False),
            record(self.instance, SRV, struct.pack("!HHH", 0, 0, self.port) + name_bytes(self.host), ttl),
            record(self.instance, TXT, txt_bytes(values), ttl),
            record(self.host, A, socket.inet_aton(self.address), ttl),
        ]
        return struct.pack("!HHHHHH", 0, 0x8400, 0, len(answers), 0, 0) + b"".join(answers)

    def asks_for_me(self, asked: list[tuple[str, int, bool]]) -> tuple[bool, bool]:
        """(any question is about this service, all of those want a unicast answer)."""
        mine = [(n, t, u) for n, t, u in asked
                if (n == SERVICE and t in (PTR, ANY))
                or (n == self.instance.lower() and t in (SRV, TXT, ANY))
                or (n == self.host.lower() and t in (A, ANY))]
        return bool(mine), bool(mine) and all(u for _n, _t, u in mine)

    def start(self) -> bool:
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            if hasattr(socket, "SO_REUSEPORT"):
                try:
                    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
                except OSError:
                    pass
            sock.bind(("", PORT))
            sock.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP,
                            socket.inet_aton(GROUP) + socket.inet_aton(self.address))
            sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(self.address))
            sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 255)
            sock.settimeout(1.0)
        except OSError as exc:
            log.info("phone link: phones can't look for this PC by name (mDNS port: %s); a linked phone still "
                     "finds it at its address", exc)
            return False
        self._sock = sock
        threading.Thread(target=self._run, name="phone mdns", daemon=True).start()
        log.info("phone link: phones can find this PC by itself on the home network (%s, port %d)",
                 self.instance.split(".")[0], self.port)
        return True

    def rejoin(self) -> None:
        """Join the mDNS group again: after sleep, or a cable or Wi-Fi that went and came back, the system may have
        dropped it, and phones' questions no longer arrived though the address was the same."""
        sock = self._sock
        now = time.time()
        slept = now - self._looked_at > SLEPT_S  # (the wall clock runs on while the computer sleeps)
        self._looked_at = now
        if sock is None or not slept and now - self._joined_at < REJOIN_S:
            return  # (each one is a little traffic, and a question can be missed between leaving and joining)
        self._joined_at = now
        member = socket.inet_aton(GROUP) + socket.inet_aton(self.address)
        for what in (socket.IP_DROP_MEMBERSHIP, socket.IP_ADD_MEMBERSHIP):
            try:
                sock.setsockopt(socket.IPPROTO_IP, what, member)
            except OSError:
                pass  # (not a member any more, or the adapter is away for now: the next look tries again)

    def stop(self) -> None:
        sock, self._sock = self._sock, None
        self._stop.set()
        if sock is not None:
            try:
                sock.sendto(self.message(ttl=0), (GROUP, PORT))  # goodbye: phones forget it at once
            except OSError:
                pass
            sock.close()

    def _run(self) -> None:
        began = time.monotonic()
        said = 0
        while not self._stop.is_set():
            sock = self._sock
            if sock is None:
                return
            if said < len(ANNOUNCE_S) and time.monotonic() - began >= ANNOUNCE_S[said]:
                said += 1
                self._send(sock, (GROUP, PORT))
            try:
                data, sender = sock.recvfrom(9000)
            except socket.timeout:
                continue
            except OSError:
                return
            mine, unicast = self.asks_for_me(questions(data))
            if not mine:
                continue
            self.answered += 1
            # A one-shot asker (not from port 5353) or one asking for unicast gets it back to itself.
            self._send(sock, sender if unicast or sender[1] != PORT else (GROUP, PORT))

    def _send(self, sock: socket.socket, to) -> None:
        try:
            sock.sendto(self.message(), to)
        except OSError as exc:
            log.debug("phone mdns: couldn't answer: %s", exc)


_advert: Advert | None = None
_refused: tuple | None = None  # (address, port) the mDNS port was refused for: not tried or logged again until it changes


def sync(listening_on_lan: bool, port: int, address: str | None = None) -> None:
    """Advertise while the Control API listens on the home network (on `port`), stop otherwise. Window thread; asked
    again now and then (control_server HOME_LOOK_MS), so it follows a new home address. `address`: the home address
    already looked up on a worker."""
    global _advert, _refused
    import os

    from sprigcast.app.phone_server import lan_address

    if os.environ.get("SPRIGCAST_NO_MDNS"):  # (tests: no answering on the machine's network)
        listening_on_lan = False
    if not listening_on_lan:
        address = None
    elif address is None:
        address = lan_address()
    want = (address, int(port)) if address and port else None
    have = (_advert.address, _advert.port) if _advert is not None else None
    if want == have:
        if _advert is not None:
            _advert.rejoin()
        return
    if _advert is not None:
        _advert.stop()
        _advert = None
    if want is None:
        _refused = None
        return
    if want == _refused:
        return
    from sprigcast.app import phone_camera

    srv = phone_camera.server()

    def txt() -> dict[str, str]:
        return {"phone": str(srv.phone_port or ""), "fp": srv.fingerprint()}

    advert = Advert(srv.pc_id(), want[1], want[0], txt)
    if advert.start():
        _advert, _refused = advert, None
    else:
        _refused = want
