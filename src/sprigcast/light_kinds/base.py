"""What every light brand in Tools > Lights shares: a light, what it's doing, and the small network helpers the
brands use (a JSON web call, a UDP question to the home network, an mDNS look).

Every brand here is controlled on the home network only, with no account and no cloud (user 2026-12-20: "add all
the known ones that would be beneficial and not a hassle to set up"). Nothing in this package runs on its own:
key_lights.py calls it from its one worker thread, or from Find Lights' threads.
"""

from __future__ import annotations

import json
import logging
import socket
import struct
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field

log = logging.getLogger(__name__)

TIMEOUT_S = 2.0
NET_ERRORS = (OSError, ValueError, urllib.error.URLError, struct.error, KeyError, TypeError, IndexError)
http_open = urllib.request.urlopen  # tests swap it


@dataclass
class Light:
    id: str  # "<kind>:<the light's own id>" (an Elgato's serial, a LIFX's MAC...), never shared by two lights
    name: str  # as the brand's own app names it, or the streamer's own name
    host: str
    port: int = 0
    kind: str = "elgato"
    warm_k: int = 2900  # the light's own temperature range, warm to cool
    cool_k: int = 7000
    extra: dict = field(default_factory=dict)  # what the brand needs: a bridge's light number, a saved key...


@dataclass
class State:
    on: bool = False
    brightness: int = 20  # 1-100 %
    kelvin: int = 4800
    color: str = ""  # "#rrggbb" while a colour light shows a colour; "" for white light at kelvin


def hex_rgb(color: str) -> tuple[int, int, int]:
    color = color.lstrip("#")
    return int(color[0:2], 16), int(color[2:4], 16), int(color[4:6], 16)


def rgb_hex(r, g, b) -> str:
    return f"#{clamp(r, 0, 255):02x}{clamp(g, 0, 255):02x}{clamp(b, 0, 255):02x}"


def hex_hs(color: str) -> tuple[int, int]:
    """(hue 0-359, saturation 0-100) of a colour; its brightness is the light's own, set apart."""
    import colorsys

    r, g, b = hex_rgb(color)
    h, s, _v = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)
    return round(h * 360) % 360, round(s * 100)


def hs_hex(hue, saturation) -> str:
    import colorsys

    r, g, b = colorsys.hsv_to_rgb((float(hue) % 360) / 360, max(0.0, min(1.0, float(saturation) / 100)), 1.0)
    return rgb_hex(r * 255, g * 255, b * 255)


def full_rgb(color: str) -> tuple[int, int, int]:
    """The colour at full strength (brightness is set apart), as an RGB light wants it."""
    return hex_rgb(hs_hex(*hex_hs(color)))


@dataclass
class Pairable:
    """A bridge or panel that answers only after its button is pressed (Philips Hue, Nanoleaf)."""
    kind: str
    name: str
    host: str
    port: int
    how: str  # what to press, in a few words


class NotReady(Exception):
    """A pair was asked before its button was pressed."""


def clamp(value, low: int, high: int) -> int:
    return max(low, min(high, round(float(value))))


def url_host(host: str) -> str:
    return f"[{host}]" if ":" in host else host


def http_json(url: str, body=None, method: str | None = None, timeout: float = TIMEOUT_S):
    """A JSON web call on the home network: the answer read as JSON ({} for an empty one)."""
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(url, data=data, method=method or ("PUT" if body is not None else "GET"),
                                     headers={"Content-Type": "application/json"} if body is not None else {})
    with http_open(request, timeout=timeout) as reply:
        text = reply.read(262144)
    return json.loads(text) if text and text.strip() else {}


def udp_socket(port: int = 0, broadcast: bool = False) -> socket.socket:
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    if broadcast:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
    sock.bind(("", port))
    sock.settimeout(0.25)
    return sock


def udp_collect(message: bytes, where: tuple[str, int], seconds: float, bind_port: int = 0,
                broadcast: bool = False, again: int = 2) -> list[tuple[bytes, str]]:
    """Send a question (twice, a second apart) and keep every answer for a few seconds: [(answer, sender)]."""
    out: list[tuple[bytes, str]] = []
    try:
        sock = udp_socket(bind_port, broadcast)
    except OSError as exc:
        log.info("lights: can't ask the network on port %s (%s)", bind_port or "any", exc)
        return out
    try:
        start = time.monotonic()
        sent = 0
        while time.monotonic() - start < seconds:
            if sent < again and time.monotonic() - start >= sent * 1.0:
                try:
                    sock.sendto(message, where)
                except OSError as exc:
                    log.info("lights: a question couldn't be sent (%s)", exc)
                    break
                sent += 1
            try:
                data, (sender, _port) = sock.recvfrom(9000)
            except TimeoutError:
                continue
            except OSError:
                break
            out.append((data, sender))
    finally:
        sock.close()
    return out


def udp_ask(message: bytes, host: str, port: int, bind_port: int = 0, timeout: float = TIMEOUT_S,
            want=lambda data: True) -> bytes | None:
    """One question to one light, and its answer (the first that `want` takes), or None."""
    try:
        sock = udp_socket(bind_port)
    except OSError:
        return None
    try:
        sock.sendto(message, (host, port))
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            try:
                data, (sender, _p) = sock.recvfrom(9000)
            except TimeoutError:
                continue
            if sender == host and want(data):
                return data
        return None
    finally:
        sock.close()


def udp_send(message: bytes, host: str, port: int) -> None:
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    try:
        sock.sendto(message, (host, port))
    finally:
        sock.close()


# mDNS: one question for a service, the address and port of each that answers -------------------------------------

PTR, SRV, A = 12, 33, 1


def name_bytes(name: str) -> bytes:
    out = b""
    for label in name.strip(".").split("."):
        raw = label.encode("utf-8")[:63]
        out += bytes([len(raw)]) + raw
    return out + b"\x00"


def read_name(data: bytes, at: int) -> tuple[str, int]:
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


def mdns_query(service: str) -> bytes:
    """Who offers this service (PTR), asking for unicast answers."""
    return struct.pack("!HHHHHH", 0, 0, 1, 0, 0, 0) + name_bytes(service) + struct.pack("!HH", PTR, 0x8001)


def mdns_records(data: bytes) -> list[tuple[str, int, bytes, int]]:
    """(name lower-cased, type, data, where the data starts) for every record of an mDNS answer."""
    if len(data) < 12:
        return []
    _id, flags, qd, an, ns, ar = struct.unpack("!HHHHHH", data[:12])
    if not flags & 0x8000:
        return []
    at, out = 12, []
    try:
        for _ in range(min(qd, 16)):
            _name, at = read_name(data, at)
            at += 4
        for _ in range(min(an + ns + ar, 64)):
            name, at = read_name(data, at)
            rtype, _cls, _ttl, size = struct.unpack("!HHIH", data[at: at + 10])
            at += 10
            out.append((name.lower().rstrip("."), rtype, data[at: at + size], at))
            at += size
    except (ValueError, struct.error):
        pass
    return out


def mdns_found(service: str, messages: list[tuple[bytes, str]], default_port: int) -> list[tuple[str, int, str]]:
    """(address, port, instance name) of each that offers `service` in these answers."""
    service = service.lower().rstrip(".")
    out: list[tuple[str, int, str]] = []
    for data, sender in messages:
        records = mdns_records(data)
        instances = []
        for name, rtype, _rdata, at in records:
            if rtype == PTR and name == service:
                try:
                    instances.append(read_name(data, at)[0].rstrip("."))
                except ValueError:
                    continue
        hosts = {name: socket.inet_ntoa(rdata) for name, rtype, rdata, _at in records if rtype == A and len(rdata) == 4}
        for name, rtype, rdata, at in records:
            if rtype == SRV and name in {i.lower() for i in instances} and len(rdata) >= 7:
                port = struct.unpack("!H", rdata[4:6])[0]
                try:
                    target = read_name(data, at + 6)[0].lower().rstrip(".")
                except ValueError:
                    target = ""
                shown = next((i for i in instances if i.lower() == name), name)
                where = (hosts.get(target) or sender, port or default_port, shown.split("._", 1)[0])
                if all(w[:2] != where[:2] for w in out):
                    out.append(where)
        if instances and not any(r[1] == SRV for r in records) and all(w[0] != sender for w in out):
            out.append((sender, default_port, instances[0].split("._", 1)[0]))  # a short answer: from the light
    return out


def mdns_browse(service: str, default_port: int, seconds: float = 2.5) -> list[tuple[str, int, str]]:
    return mdns_found(service, udp_collect(mdns_query(service), ("224.0.0.251", 5353), seconds), default_port)
