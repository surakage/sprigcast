"""Philips Hue, through its Bridge on the home network (the Bridge's own local API, version 1). One press to set up:
Find Lights finds the Bridge (mDNS `_hue._tcp.local.`), the streamer presses the round button on top of it, then
Pair, and every Hue light that takes white temperature comes in.

    POST /api  {"devicetype": "sprigcast#pc"}  -> [{"error": {"type": 101}}] until the button is pressed,
                                                  then [{"success": {"username": "<key>"}}]
    GET  /api/<key>/lights                     -> {"1": {"name", "state": {"on", "bri": 1-254, "ct": 153-500}}}
    PUT  /api/<key>/lights/<n>/state  {"on": true, "bri": 127, "ct": 250}   (a colour light: "hue" 0-65535, "sat" 0-254)
The key is kept encrypted for this computer's user (control/secret_store.py), as the Control API's password is.
"""

from __future__ import annotations

from sprigcast.light_kinds import base
from sprigcast.light_kinds.base import Light, NotReady, Pairable, State

KIND, LABEL = "hue", "Philips Hue"
PORT = 80
SERVICE = "_hue._tcp.local"
WARM_K, COOL_K = 2000, 6500
SETUP = "Press the round button on top of your Hue Bridge, then Pair."
HOW = "Press the round button on top of the Bridge, then Pair"
COLOR = False  # per light: extra "color" (the Bridge says it takes "hue")


def can_color(light: Light) -> bool:
    return bool(light.extra.get("color"))


def _key(light_or_extra) -> str:
    from sprigcast.control import secret_store

    extra = light_or_extra.extra if isinstance(light_or_extra, Light) else light_or_extra
    return secret_store.unprotect(str(extra.get("key", "")))


def _base(host: str, port: int) -> str:
    return f"http://{base.url_host(host)}:{port or PORT}"


def state_of(state: dict) -> State | None:
    if not isinstance(state, dict) or "on" not in state:
        return None
    mireds = state.get("ct") or 250
    color = ""
    if state.get("colormode") in ("hs", "xy") and "hue" in state:
        color = base.hs_hex((state.get("hue") or 0) * 360 / 65536, (state.get("sat") or 0) * 100 / 254)
    return State(bool(state.get("on")), base.clamp((state.get("bri") or 1) * 100 / 254, 1, 100),
                 base.clamp(1_000_000 / base.clamp(mireds, 153, 500), WARM_K, COOL_K), color)


def read(light: Light) -> State | None:
    got = base.http_json(f"{_base(light.host, light.port)}/api/{_key(light)}/lights/{light.extra.get('number')}")
    return state_of(got.get("state") if isinstance(got, dict) else None)


def write(light: Light, state: State) -> State | None:
    body: dict = {"on": bool(state.on)}
    if state.on:
        body["bri"] = base.clamp(state.brightness * 254 / 100, 1, 254)
        if state.color and light.extra.get("color"):
            hue, sat = base.hex_hs(state.color)
            body.update(hue=base.clamp(hue * 65536 / 360, 0, 65535), sat=base.clamp(sat * 254 / 100, 0, 254))
        elif light.extra.get("ct", True):
            body["ct"] = base.clamp(1_000_000 / base.clamp(state.kelvin, WARM_K, COOL_K), 153, 500)
    base.http_json(f"{_base(light.host, light.port)}/api/{_key(light)}/lights/{light.extra.get('number')}/state",
                   body)
    return state


def find(seconds: float = 2.5):
    return [], [Pairable(KIND, f"Hue Bridge {name[-6:]}".strip() if name else "Hue Bridge", host, port or PORT, HOW)
                for host, port, name in base.mdns_browse(SERVICE, PORT, seconds)]


def lights_on_bridge(host: str, port: int, extra: dict) -> list[Light]:
    got = base.http_json(f"{_base(host, port)}/api/{_key(extra)}/lights")
    out = []
    for number, item in sorted((got or {}).items(), key=lambda kv: str(kv[0])):
        if not isinstance(item, dict) or not isinstance(item.get("state"), dict):
            continue
        state = item["state"]
        if "bri" not in state:
            continue  # a plug, not a light that dims
        bridge = str(extra.get("bridge") or host)
        out.append(Light(f"{KIND}:{bridge}:{item.get('uniqueid') or number}", str(item.get("name") or f"Hue {number}"),
                         host, port, KIND, WARM_K, COOL_K,
                         {**extra, "number": str(number), "ct": "ct" in state, "color": "hue" in state}))
    return out


def pair(found: Pairable) -> list[Light]:
    from sprigcast.control import secret_store

    reply = base.http_json(f"{_base(found.host, found.port)}/api", {"devicetype": "sprigcast#pc"}, method="POST")
    first = reply[0] if isinstance(reply, list) and reply else {}
    key = (first.get("success") or {}).get("username")
    if not key:
        raise NotReady(found.how)
    config = {}
    try:
        config = base.http_json(f"{_base(found.host, found.port)}/api/{key}/config")
    except base.NET_ERRORS:
        pass
    extra = {"key": secret_store.protect(key), "bridge": str((config or {}).get("bridgeid") or found.host)}
    return lights_on_bridge(found.host, found.port, extra)
