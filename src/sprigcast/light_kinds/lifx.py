"""LIFX bulbs and strips: LIFX's own LAN protocol (UDP port 56700, little-endian binary messages), on by default with
no setup. Find Lights asks the whole home network once (GetService, broadcast); each light answers.

A message is a 36-byte header then its payload. Used here: GetService 2 / StateService 3, Get 101 / LightState 107
(hue, saturation, brightness, kelvin as 0-65535 numbers, power, label), SetColor 102, SetLightPower 117.
White light is saturation 0 at a kelvin; a colour is its hue and saturation.
"""

from __future__ import annotations

import os
import struct

from sprigcast.light_kinds import base
from sprigcast.light_kinds.base import Light, State

KIND, LABEL = "lifx", "LIFX"
PORT = 56700
WARM_K, COOL_K = 2500, 9000
COLOR = True
SETUP = "Set it up in the LIFX app once; SprigCast finds it on your Wi-Fi."
GET_SERVICE, STATE_SERVICE, GET, SET_COLOR, LIGHT_STATE, SET_POWER = 2, 3, 101, 102, 107, 117
SOURCE = int.from_bytes(os.urandom(4), "little") or 1  # who's asking, so answers come back to SprigCast
FADE_MS = 150


def packet(kind: int, payload: bytes = b"", target: bytes = b"\x00" * 8, tagged: bool = False,
           res: bool = False, seq: int = 0) -> bytes:
    size = 36 + len(payload)
    frame = struct.pack("<HHI", size, 1024 | (1 << 12) | ((1 << 13) if tagged else 0), SOURCE)
    address = target[:8].ljust(8, b"\x00") + b"\x00" * 6 + bytes([1 if res else 0, seq & 0xFF])
    return frame + address + struct.pack("<QHH", 0, kind, 0) + payload


def parse(data: bytes) -> tuple[int, bytes, bytes] | None:
    """(message type, the light's MAC as 8 bytes, payload), or None for anything else."""
    if len(data) < 36:
        return None
    size = struct.unpack("<H", data[:2])[0]
    if size != len(data) or (struct.unpack("<H", data[2:4])[0] & 0xFFF) != 1024:
        return None
    return struct.unpack("<H", data[32:34])[0], data[8:16], data[36:]


def state_of(payload: bytes) -> tuple[State, str] | None:
    if len(payload) < 52:
        return None
    hue, sat, bright, kelvin, _res, power = struct.unpack("<HHHHhH", payload[:12])
    label = payload[12:44].split(b"\x00", 1)[0].decode("utf-8", "replace").strip()
    color = base.hs_hex(hue * 360 / 65536, sat * 100 / 65535) if sat > 655 else ""
    return State(power > 0, base.clamp(bright * 100 / 65535, 1, 100), base.clamp(kelvin, WARM_K, COOL_K), color), label


def _target(light: Light) -> bytes:
    return bytes.fromhex(light.extra.get("mac", "00" * 6)).ljust(8, b"\x00")


def _ask(light: Light, message: bytes) -> State | None:
    answer = base.udp_ask(message, light.host, light.port or PORT,
                          want=lambda d: (parse(d) or (0,))[0] == LIGHT_STATE)
    got = state_of(parse(answer)[2]) if answer else None
    return got[0] if got else None


def read(light: Light) -> State | None:
    return _ask(light, packet(GET, target=_target(light), res=True))


def write(light: Light, state: State) -> State | None:
    target = _target(light)
    base.udp_send(packet(SET_POWER, struct.pack("<HI", 65535 if state.on else 0, FADE_MS), target), light.host,
                  light.port or PORT)
    hue, sat = base.hex_hs(state.color) if state.color else (0, 0)
    color = struct.pack("<BHHHHI", 0, base.clamp(hue * 65536 / 360, 0, 65535), base.clamp(sat * 65535 / 100, 0, 65535),
                        base.clamp(state.brightness * 65535 / 100, 655, 65535),
                        base.clamp(state.kelvin, WARM_K, COOL_K), FADE_MS)
    return _ask(light, packet(SET_COLOR, color, target, res=True)) or state


def find(seconds: float = 2.5):
    lights, seen = [], set()
    for data, sender in base.udp_collect(packet(GET_SERVICE, tagged=True), ("255.255.255.255", PORT), seconds,
                                         broadcast=True):
        parsed = parse(data)
        if parsed is None or parsed[0] != STATE_SERVICE or parsed[1] in seen:
            continue
        seen.add(parsed[1])
        mac = parsed[1][:6].hex()
        light = Light(f"{KIND}:{mac}", f"LIFX {mac[-4:].upper()}", sender, PORT, KIND, WARM_K, COOL_K,
                      {"mac": mac})
        answer = base.udp_ask(packet(GET, target=parsed[1], res=True), sender, PORT,
                              want=lambda d: (parse(d) or (0,))[0] == LIGHT_STATE)
        got = state_of(parse(answer)[2]) if answer else None
        if got and got[1]:
            light.name = got[1]  # the name given in the LIFX app
        lights.append(light)
    return lights, []
