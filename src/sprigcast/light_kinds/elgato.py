"""Elgato Key Light, Key Light Air, Mini and MK.2, Ring Light (what Control Center runs): each light's own web control
on the home Wi-Fi, port 9123. No setup: Find Lights asks for `_elg._tcp.local.` the way Control Center does.

    GET  /elgato/accessory-info  -> {"productName", "serialNumber", "displayName", "macAddress", ...}
    GET  /elgato/lights          -> {"numberOfLights": 1, "lights": [{"on": 0|1, "brightness": 3-100,
                                                                      "temperature": 143-344}]}
    PUT  /elgato/lights          (the same shape)
temperature is in mireds: 1,000,000 / kelvin, so 143 = 7000 K and 344 = 2900 K. A Light Strip also takes color:
"hue" 0-360 and "saturation" 0-100 in place of "temperature".
"""

from __future__ import annotations

import logging

from sprigcast.light_kinds import base
from sprigcast.light_kinds.base import Light, State

KIND, LABEL = "elgato", "Elgato"
PORT = 9123
log = logging.getLogger(__name__)
SERVICE = "_elg._tcp.local"
WARM_K, COOL_K = 2900, 7000
MIN_BRIGHTNESS = 3  # a Key Light won't go under 3 %
COLOR = False  # Key Lights are white only; a Light Strip (extra "color") takes colors
SETUP = "Plug it in and set it up in Control Center once; SprigCast finds it on your Wi-Fi."


def kelvin_to_mireds(kelvin: int) -> int:
    return base.clamp(1_000_000 / base.clamp(kelvin, WARM_K, COOL_K), 143, 344)


def mireds_to_kelvin(mireds: int) -> int:
    mireds = base.clamp(mireds, 143, 344)
    return base.clamp(round(1_000_000 / mireds / 50) * 50, WARM_K, COOL_K)  # to 50 K, as Control Center shows


def _url(light: Light, path: str) -> str:
    return f"http://{base.url_host(light.host)}:{light.port or PORT}{path}"


def can_color(light: Light) -> bool:
    return bool(light.extra.get("color"))


def state_of(reply: dict) -> State | None:
    try:
        first = (reply.get("lights") or [])[0]
        color = ""
        if "hue" in first and "temperature" not in first and float(first.get("saturation") or 0) > 0:
            color = base.hs_hex(first["hue"], first["saturation"])
        return State(bool(first.get("on")), base.clamp(first.get("brightness", 20), MIN_BRIGHTNESS, 100),
                     mireds_to_kelvin(first.get("temperature", 213)), color)
    except (IndexError, TypeError, ValueError, AttributeError):
        return None


def body(state: State) -> dict:
    light = {"on": int(state.on), "brightness": base.clamp(state.brightness, MIN_BRIGHTNESS, 100)}
    if state.color:
        hue, saturation = base.hex_hs(state.color)
        light.update(hue=hue, saturation=saturation)
    else:
        light["temperature"] = kelvin_to_mireds(state.kelvin)
    return {"numberOfLights": 1, "lights": [light]}


def read(light: Light) -> State | None:
    return state_of(base.http_json(_url(light, "/elgato/lights")))


def write(light: Light, state: State) -> State | None:
    return state_of(base.http_json(_url(light, "/elgato/lights"), body(state))) or state


def info(host: str, port: int = PORT) -> Light | None:
    """Who the light at this address is (blocks up to 2 s)."""
    try:
        about = base.http_json(f"http://{base.url_host(host)}:{port}/elgato/accessory-info")
    except base.NET_ERRORS:
        return None
    if not isinstance(about, dict):
        return None
    product = str(about.get("productName") or "Key Light")
    serial = str(about.get("serialNumber") or "")
    shown = str(about.get("displayName") or "").strip()
    if not shown:
        shown = product if product.lower().startswith("elgato") else f"Elgato {product}"
        mac = str(about.get("macAddress") or "").replace(":", "")
        if mac:
            shown += f" {mac[-4:].upper()}"  # as Control Center: "Elgato Key Light MK.2 5837"
    extra = {"color": True} if "strip" in product.lower() else {}
    return Light(f"{KIND}:{serial or host}", shown, host, port, KIND, WARM_K, COOL_K, extra)


def find(seconds: float = 2.5):
    lights = []
    for host, port, _name in base.mdns_browse(SERVICE, PORT, seconds):
        who = info(host, port)
        if who is not None and all(who.id != x.id for x in lights):
            lights.append(who)
    if not lights:
        # (user 2026-12-21 on the PC: Find Lights heard nothing from two Key Lights that answered by address) some
        # routers and Windows setups keep mDNS from getting through, so the last try is asking every address on
        # this computer's networks for the light's own port, as typing each address would
        for host in base.port_sweep(PORT, seconds):
            who = info(host, PORT)
            if who is not None and all(who.id != x.id for x in lights):
                lights.append(who)
        if lights:
            log.info("lights: %d Elgato light(s) found by address, not by mDNS", len(lights))
    return lights, []
