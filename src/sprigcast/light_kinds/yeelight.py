"""Yeelight bulbs and lamps with LAN Control. One switch first: in the Yeelight app, the light's settings > LAN
Control on. Then Find Lights asks with Yeelight's own search (239.255.255.250:1982, "wifi_bulb"), and commands are
one JSON line each over TCP port 55443:

    {"id": 1, "method": "get_prop", "params": ["power", "bright", "ct"]} -> {"id": 1, "result": ["on", "50", "4000"]}
    set_power ["on"|"off", "smooth", 300], set_bright [1-100, "smooth", 300], set_ct_abx [1700-6500, "smooth", 300],
    set_rgb [0xRRGGBB, "smooth", 300] (a colour bulb; get_prop "rgb", "color_mode": 1 colour, 2 white)
"""

from __future__ import annotations

import json
import socket

from sprigcast.light_kinds import base
from sprigcast.light_kinds.base import Light, State

KIND, LABEL = "yeelight", "Yeelight"
PORT = 55443
WARM_K, COOL_K = 1700, 6500
COLOR = True  # (a white-only Yeelight refuses set_rgb: it stays white)
SETUP = "In the Yeelight app: the light's settings, then turn on LAN Control."
SEARCH = (b"M-SEARCH * HTTP/1.1\r\nHOST: 239.255.255.250:1982\r\nMAN: \"ssdp:discover\"\r\nST: wifi_bulb\r\n")
FADE_MS = 300


def _send(light: Light, method: str, params: list) -> dict | None:
    line = json.dumps({"id": 1, "method": method, "params": params}).encode() + b"\r\n"
    with socket.create_connection((light.host, light.port or PORT), timeout=base.TIMEOUT_S) as conn:
        conn.sendall(line)
        got = b""
        while b"\r\n" not in got and len(got) < 65536:
            part = conn.recv(4096)
            if not part:
                break
            got += part
    for raw in got.split(b"\r\n"):
        try:
            reply = json.loads(raw)
        except ValueError:
            continue
        if reply.get("id") == 1:
            return reply
    return None


def state_of(reply: dict | None) -> State | None:
    try:
        found = (reply or {})["result"]
        power, bright, ct = found[:3]
        color = ""
        if len(found) >= 5 and str(found[4]) == "1" and str(found[3]).isdigit():
            rgb = int(found[3])
            color = base.rgb_hex(rgb >> 16 & 255, rgb >> 8 & 255, rgb & 255)
        return State(power == "on", base.clamp(bright, 1, 100), base.clamp(ct or 4000, WARM_K, COOL_K), color)
    except (KeyError, TypeError, ValueError):
        return None


def read(light: Light) -> State | None:
    return state_of(_send(light, "get_prop", ["power", "bright", "ct", "rgb", "color_mode"]))


def write(light: Light, state: State) -> State | None:
    _send(light, "set_power", ["on" if state.on else "off", "smooth", FADE_MS])
    if state.on:
        _send(light, "set_bright", [base.clamp(state.brightness, 1, 100), "smooth", FADE_MS])
        if state.color:
            r, g, b = base.full_rgb(state.color)
            _send(light, "set_rgb", [(r << 16) | (g << 8) | b, "smooth", FADE_MS])
        else:
            _send(light, "set_ct_abx", [base.clamp(state.kelvin, WARM_K, COOL_K), "smooth", FADE_MS])
    return read(light) or state


def headers(raw: bytes) -> dict[str, str]:
    out = {}
    for line in raw.decode("utf-8", "replace").split("\r\n")[1:]:
        key, sep, value = line.partition(":")
        if sep:
            out[key.strip().lower()] = value.strip()
    return out


def find(seconds: float = 2.5):
    lights, seen = [], set()
    for raw, sender in base.udp_collect(SEARCH, ("239.255.255.250", 1982), seconds):
        head = headers(raw)
        where = head.get("location", "")
        if not where.startswith("yeelight://"):
            continue
        host, _, port = where[len("yeelight://"):].partition(":")
        device = head.get("id", "") or host
        if device in seen:
            continue
        seen.add(device)
        name = head.get("name", "") or f"Yeelight {head.get('model', '')} {device[-4:].upper()}".replace("  ", " ")
        lights.append(Light(f"{KIND}:{device}", name, host or sender, int(port or PORT), KIND, WARM_K, COOL_K))
    return lights, []
