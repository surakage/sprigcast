"""WiZ bulbs (Philips WiZ, and the many brands built on WiZ): JSON over UDP port 38899, on by default with no setup.

    {"method": "getPilot", "params": {}}  -> {"result": {"mac", "state": true, "dimming": 10-100, "temp": 2200-6500}}
    {"method": "setPilot", "params": {"state": true, "dimming": 50, "temp": 4000}}   (or "r", "g", "b" for a colour)
Find Lights sends getPilot to the whole home network; each bulb answers with its MAC.
"""

from __future__ import annotations

import json

from sprigcast.light_kinds import base
from sprigcast.light_kinds.base import Light, State

KIND, LABEL = "wiz", "WiZ"
PORT = 38899
WARM_K, COOL_K = 2200, 6500
COLOR = True  # (a white-only WiZ bulb ignores a colour)
SETUP = "Set it up in the WiZ app once; SprigCast finds it on your Wi-Fi."


def _message(method: str, params: dict | None = None) -> bytes:
    return json.dumps({"method": method, "params": params or {}}).encode()


def state_of(data: bytes | None) -> State | None:
    if not data:
        return None
    try:
        result = json.loads(data).get("result") or {}
    except (ValueError, AttributeError):
        return None
    if "state" not in result:
        return None
    color = ""
    if not result.get("temp") and any(result.get(c) for c in ("r", "g", "b")):
        color = base.rgb_hex(result.get("r", 0), result.get("g", 0), result.get("b", 0))
    return State(bool(result.get("state")), base.clamp(result.get("dimming", 50), 10, 100),
                 base.clamp(result.get("temp") or 4000, WARM_K, COOL_K), color)


def _is(method: str):
    def want(data: bytes) -> bool:
        try:
            return json.loads(data).get("method") == method
        except (ValueError, AttributeError):
            return False
    return want


def read(light: Light) -> State | None:
    return state_of(base.udp_ask(_message("getPilot"), light.host, light.port or PORT, want=_is("getPilot")))


def write(light: Light, state: State) -> State | None:
    params = {"state": bool(state.on)}
    if state.on:
        params["dimming"] = base.clamp(state.brightness, 10, 100)
        if state.color:
            params.update(zip("rgb", base.full_rgb(state.color)))
        else:
            params["temp"] = base.clamp(state.kelvin, WARM_K, COOL_K)
    base.udp_ask(_message("setPilot", params), light.host, light.port or PORT, want=_is("setPilot"))
    return read(light) or state


def find(seconds: float = 2.5):
    lights, seen = [], set()
    for data, sender in base.udp_collect(_message("getPilot"), ("255.255.255.255", PORT), seconds, broadcast=True):
        try:
            result = json.loads(data).get("result") or {}
        except (ValueError, AttributeError):
            continue
        mac = str(result.get("mac") or "").lower()
        if not mac or mac in seen or "state" not in result:
            continue
        seen.add(mac)
        lights.append(Light(f"{KIND}:{mac}", f"WiZ {mac[-4:].upper()}", sender, PORT, KIND, WARM_K, COOL_K))
    return lights, []
