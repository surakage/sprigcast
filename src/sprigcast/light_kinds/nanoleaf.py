"""Nanoleaf panels and lights (Nanoleaf's own local API, port 16021). One hold to set up: Find Lights finds it (mDNS
`_nanoleafapi._tcp.local.`), the streamer holds its power button for 5 to 7 seconds until it flashes, then Pair.

    POST /api/v1/new                 -> {"auth_token": "<key>"}  (403 until the button is held)
    GET  /api/v1/<key>/              -> {"name", "state": {"on": {"value"}, "brightness": {"value": 0-100},
                                                           "ct": {"value", "min", "max"}}}
    PUT  /api/v1/<key>/state  {"on": {"value": true}, "brightness": {"value": 50}, "ct": {"value": 4000}}
         (a colour: "hue": {"value": 0-360}, "sat": {"value": 0-100}; "colorMode" is "hs" or "ct")
The key is kept encrypted for this computer's user (control/secret_store.py).
"""

from __future__ import annotations

import urllib.error

from sprigcast.light_kinds import base
from sprigcast.light_kinds.base import Light, NotReady, Pairable, State

KIND, LABEL = "nanoleaf", "Nanoleaf"
PORT = 16021
SERVICE = "_nanoleafapi._tcp.local"
WARM_K, COOL_K = 1200, 6500
SETUP = "Hold its power button for 5 to 7 seconds until it flashes, then Pair."
HOW = "Hold its power button 5 to 7 seconds until it flashes, then Pair"
COLOR = True


def _key(light: Light) -> str:
    from sprigcast.control import secret_store

    return secret_store.unprotect(str(light.extra.get("key", "")))


def _base(host: str, port: int) -> str:
    return f"http://{base.url_host(host)}:{port or PORT}/api/v1"


def _value(state: dict, name: str, default):
    item = state.get(name)
    return item.get("value", default) if isinstance(item, dict) else default


def state_of(state: dict, warm: int = WARM_K, cool: int = COOL_K) -> State | None:
    if not isinstance(state, dict) or "on" not in state:
        return None
    color = ""
    if state.get("colorMode") == "hs":
        color = base.hs_hex(_value(state, "hue", 0), _value(state, "sat", 0))
    return State(bool(_value(state, "on", False)), base.clamp(_value(state, "brightness", 50), 1, 100),
                 base.clamp(_value(state, "ct", 4000), warm, cool), color)


def read(light: Light) -> State | None:
    got = base.http_json(f"{_base(light.host, light.port)}/{_key(light)}/state")
    return state_of(got, light.warm_k, light.cool_k)


def write(light: Light, state: State) -> State | None:
    body: dict = {"on": {"value": bool(state.on)}}
    if state.on:
        body["brightness"] = {"value": base.clamp(state.brightness, 1, 100)}
        if state.color:
            hue, sat = base.hex_hs(state.color)
            body["hue"], body["sat"] = {"value": hue}, {"value": sat}
        else:
            body["ct"] = {"value": base.clamp(state.kelvin, light.warm_k, light.cool_k)}
    base.http_json(f"{_base(light.host, light.port)}/{_key(light)}/state", body)
    return state


def find(seconds: float = 2.5):
    return [], [Pairable(KIND, name or "Nanoleaf", host, port or PORT, HOW)
                for host, port, name in base.mdns_browse(SERVICE, PORT, seconds)]


def pair(found: Pairable) -> list[Light]:
    from sprigcast.control import secret_store

    try:
        reply = base.http_json(f"{_base(found.host, found.port)}/new", {}, method="POST")
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403):
            raise NotReady(found.how) from None
        raise
    key = str((reply or {}).get("auth_token") or "")
    if not key:
        raise NotReady(found.how)
    about = base.http_json(f"{_base(found.host, found.port)}/{key}/")
    state = (about or {}).get("state") or {}
    ct = state.get("ct") if isinstance(state.get("ct"), dict) else {}
    warm, cool = base.clamp(ct.get("min", WARM_K), 1000, 10000), base.clamp(ct.get("max", COOL_K), 1000, 10000)
    serial = str((about or {}).get("serialNo") or found.host)
    return [Light(f"{KIND}:{serial}", str((about or {}).get("name") or found.name), found.host, found.port, KIND,
                  warm, cool, {"key": secret_store.protect(key)})]
