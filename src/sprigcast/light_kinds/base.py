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
_OPENER: list = [None]


def http_open(request, timeout: float):
    """A web call straight to the light: never through a proxy this computer is set to use for the internet, which
    can't reach the home network. (Tests swap it.)"""
    if _OPENER[0] is None:
        _OPENER[0] = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    return _OPENER[0].open(request, timeout=timeout)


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
    color: str = ""  # "#rrggbb" while a color light shows a color; "" for white light at kelvin


def hex_rgb(color: str) -> tuple[int, int, int]:
    color = color.lstrip("#")
    return int(color[0:2], 16), int(color[2:4], 16), int(color[4:6], 16)


def rgb_hex(r, g, b) -> str:
    return f"#{clamp(r, 0, 255):02x}{clamp(g, 0, 255):02x}{clamp(b, 0, 255):02x}"


def hex_hs(color: str) -> tuple[int, int]:
    """(hue 0-359, saturation 0-100) of a color; its brightness is the light's own, set apart."""
    import colorsys

    r, g, b = hex_rgb(color)
    h, s, _v = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)
    return round(h * 360) % 360, round(s * 100)


def hs_hex(hue, saturation) -> str:
    import colorsys

    r, g, b = colorsys.hsv_to_rgb((float(hue) % 360) / 360, max(0.0, min(1.0, float(saturation) / 100)), 1.0)
    return rgb_hex(r * 255, g * 255, b * 255)


def full_rgb(color: str) -> tuple[int, int, int]:
    """The color at full strength (brightness is set apart), as an RGB light wants it."""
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


def http_json(url: str, body=None, method: str | None = None, timeout: float | None = None):
    """A JSON web call on the home network: the answer read as JSON ({} for an empty one)."""
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(url, data=data, method=method or ("PUT" if body is not None else "GET"),
                                     headers={"Content-Type": "application/json"} if body is not None else {})
    with http_open(request, timeout=timeout or TIMEOUT_S) as reply:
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


def local_ipv4s() -> list[str]:
    """This computer's own home-network addresses, one per adapter (Wi-Fi, cable, a VM's adapter...). Windows sends
    a multicast or broadcast question out of one adapter only, often not the Wi-Fi one, so the questions go out of
    each of these."""
    found: list[str] = []

    def keep(ip) -> None:
        ip = str(ip)
        if ip and not ip.startswith(("127.", "169.254.", "0.")) and ip not in found:
            found.append(ip)

    try:  # the adapter the computer would use to reach the internet first
        probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            probe.connect(("192.0.2.1", 9))  # nothing is sent: this only picks a route
            keep(probe.getsockname()[0])
        finally:
            probe.close()
    except OSError:
        pass
    try:
        for *_rest, where in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET, socket.SOCK_DGRAM):
            keep(where[0])
    except OSError:
        pass
    return found


def _adapter_socket(ip: str, bind_port: int, broadcast: bool, multicast: bool) -> socket.socket:
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        if broadcast:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        if multicast:
            sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
            sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(ip))
        sock.bind((ip, bind_port))
        sock.setblocking(False)
    except OSError:
        sock.close()
        raise
    return sock


def _group_listener(group: str, port: int, adapters: list[str]) -> socket.socket | None:
    """A socket that hears answers sent to the whole group (an Elgato light answers an mDNS question that way,
    not back to the one who asked). None when the port can't be shared on this computer."""
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    except OSError:
        return None
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        if hasattr(socket, "SO_REUSEPORT"):
            try:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
            except OSError:
                pass
        sock.bind(("", port))
        joined = 0
        for ip in adapters or ["0.0.0.0"]:
            try:
                sock.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, socket.inet_aton(group) + socket.inet_aton(ip))
                joined += 1
            except OSError:
                continue
        if not joined:
            sock.close()
            return None
        sock.setblocking(False)
        return sock
    except OSError as exc:
        log.info("lights: can't listen on %s:%s (%s)", group, port, exc)
        sock.close()
        return None


def udp_collect(message: bytes, where: tuple[str, int], seconds: float, bind_port: int = 0,
                broadcast: bool = False, again: int = 2, listen_group: bool = False) -> list[tuple[bytes, str]]:
    """Send a question (twice, a second apart) out of every adapter and keep every answer for a few seconds:
    [(answer, sender)]. listen_group also hears answers sent to the multicast group itself (mDNS)."""
    import selectors

    out: list[tuple[bytes, str]] = []
    multicast = where[0].split(".")[0].isdigit() and 224 <= int(where[0].split(".")[0]) <= 239
    wide = multicast or broadcast or where[0] == "255.255.255.255"
    adapters = local_ipv4s() if wide else []
    senders: list[socket.socket] = []
    try:
        main = udp_socket(bind_port, broadcast)
        main.setblocking(False)
        senders.append(main)
    except OSError as exc:
        log.info("lights: can't ask the network on port %s (%s)", bind_port or "any", exc)
    for ip in adapters:  # and once out of each adapter, answered back to that socket
        try:
            senders.append(_adapter_socket(ip, 0, broadcast or where[0] == "255.255.255.255", multicast))
        except OSError as exc:
            log.debug("lights: adapter %s can't ask (%s)", ip, exc)
    if not senders:
        return out
    listener = _group_listener(where[0], where[1], adapters) if (listen_group and multicast) else None
    everyone = senders + ([listener] if listener else [])
    picker = selectors.DefaultSelector()
    for sock in everyone:
        picker.register(sock, selectors.EVENT_READ)
    seen: set[tuple[bytes, str]] = set()
    try:
        start = time.monotonic()
        sent = 0
        while (left := seconds - (time.monotonic() - start)) > 0:
            if sent < again and time.monotonic() - start >= sent * 1.0:
                went = 0
                for sock in senders:
                    try:
                        sock.sendto(message, where)
                        went += 1
                    except OSError as exc:
                        log.debug("lights: a question couldn't be sent (%s)", exc)
                if not went:
                    log.info("lights: no adapter could send the question to %s", where[0])
                    break
                sent += 1
            for key, _events in picker.select(min(0.25, max(0.0, left))):
                try:
                    data, (sender, _port) = key.fileobj.recvfrom(9000)
                except (BlockingIOError, InterruptedError):
                    continue
                except OSError:
                    continue
                if data == message or sender in adapters:
                    continue  # our own question, heard back
                if (data, sender) not in seen:
                    seen.add((data, sender))
                    out.append((data, sender))
    finally:
        picker.close()
        for sock in everyone:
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
    """Who offers this service (PTR). Asked twice in one question: once for an answer straight back and once for
    one to the whole group, since some lights (Elgato) only answer the group."""
    one = name_bytes(service)
    return (struct.pack("!HHHHHH", 0, 0, 2, 0, 0, 0) + one + struct.pack("!HH", PTR, 0x8001)
            + one + struct.pack("!HH", PTR, 0x0001))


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
    heard = udp_collect(mdns_query(service), ("224.0.0.251", 5353), seconds, listen_group=True)
    return mdns_found(service, heard, default_port)


def port_sweep(port: int, seconds: float = 3.0, adapters: list[str] | None = None) -> list[str]:
    """Every address on this computer's home networks (each adapter's x.x.x.1-254) with this TCP port open. The
    last way to find a light when the network blocks mDNS (some routers and Windows setups do). Only on Find
    Lights, never on its own; a few seconds."""
    import concurrent.futures

    own = local_ipv4s() if adapters is None else adapters
    nets = []
    for ip in own:
        net = ip.rsplit(".", 1)[0]
        if net not in nets:
            nets.append(net)
    hosts = [f"{net}.{n}" for net in nets[:4] for n in range(1, 255) if f"{net}.{n}" not in own]
    wait = max(0.3, min(0.8, seconds / 4))

    def open_(host: str) -> str | None:
        try:
            with socket.create_connection((host, port), timeout=wait):
                return host
        except OSError:
            return None

    with concurrent.futures.ThreadPoolExecutor(max_workers=96, thread_name_prefix="lights-sweep") as pool:
        return [h for h in pool.map(open_, hosts) if h]
