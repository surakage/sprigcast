"""Govee lights with LAN Control (Govee's own local API). One switch first: in the Govee Home app, the light's
settings > LAN Control on (it can take a few minutes to show). No account needed after that.

    scan:       {"msg": {"cmd": "scan", "data": {"account_topic": "reserve"}}} to 239.255.255.250:4001
    answers come to port 4002:  {"msg": {"cmd": "scan", "data": {"ip", "device", "sku"}}}
    commands to the light's port 4003: turn {"value": 0|1}, brightness {"value": 1-100},
        colorwc {"color": {"r": 0, "g": 0, "b": 0}, "colorTemInKelvin": 2000-9000}, devStatus {}
    devStatus's answer (to port 4002): {"onOff": 0|1, "brightness", "colorTemInKelvin"}
"""

from __future__ import annotations

import json

from sprigcast.light_kinds import base
from sprigcast.light_kinds.base import Light, State

KIND, LABEL = "govee", "Govee"
SCAN_PORT, ANSWER_PORT, PORT = 4001, 4002, 4003
WARM_K, COOL_K = 2000, 9000
COLOR = True
SETUP = "In the Govee Home app: the light's settings, then turn on LAN Control."


def _cmd(cmd: str, data: dict | None = None) -> bytes:
    return json.dumps({"msg": {"cmd": cmd, "data": data or {}}}).encode()


def _data(raw: bytes | None, cmd: str) -> dict | None:
    if not raw:
        return None
    try:
        msg = json.loads(raw).get("msg") or {}
    except (ValueError, AttributeError):
        return None
    return msg.get("data") if msg.get("cmd") == cmd and isinstance(msg.get("data"), dict) else None


def state_of(data: dict | None) -> State | None:
    if not data or "onOff" not in data:
        return None
    kelvin = data.get("colorTemInKelvin") or 0
    rgb = data.get("color") if isinstance(data.get("color"), dict) else {}
    color = ""
    if not kelvin and any(rgb.get(c) for c in ("r", "g", "b")):
        color = base.rgb_hex(rgb.get("r", 0), rgb.get("g", 0), rgb.get("b", 0))
    return State(bool(data.get("onOff")), base.clamp(data.get("brightness", 50), 1, 100),
                 base.clamp(kelvin or 4800, WARM_K, COOL_K), color)


def read(light: Light) -> State | None:
    raw = base.udp_ask(_cmd("devStatus"), light.host, PORT, bind_port=ANSWER_PORT,
                       want=lambda d: _data(d, "devStatus") is not None)
    return state_of(_data(raw, "devStatus"))


def write(light: Light, state: State) -> State | None:
    base.udp_send(_cmd("turn", {"value": 1 if state.on else 0}), light.host, PORT)
    if state.on:
        base.udp_send(_cmd("brightness", {"value": base.clamp(state.brightness, 1, 100)}), light.host, PORT)
        if state.color:
            r, g, b = base.full_rgb(state.color)
            paint = {"color": {"r": r, "g": g, "b": b}, "colorTemInKelvin": 0}
        else:
            paint = {"color": {"r": 0, "g": 0, "b": 0}, "colorTemInKelvin": base.clamp(state.kelvin, WARM_K, COOL_K)}
        base.udp_send(_cmd("colorwc", paint), light.host, PORT)
    return state  # Govee doesn't answer commands: what was sent is what it does


def find(seconds: float = 2.5):
    lights, seen = [], set()
    for raw, sender in base.udp_collect(_cmd("scan", {"account_topic": "reserve"}), ("239.255.255.250", SCAN_PORT),
                                        seconds, bind_port=ANSWER_PORT):
        data = _data(raw, "scan")
        if not data:
            continue
        device = str(data.get("device") or "")
        if not device or device in seen:
            continue
        seen.add(device)
        sku = str(data.get("sku") or "")
        tail = device.replace(":", "")[-4:].upper()
        lights.append(Light(f"{KIND}:{device}", f"Govee {sku} {tail}".replace("  ", " "),
                            str(data.get("ip") or sender), PORT, KIND, WARM_K, COOL_K))
    return lights, []
