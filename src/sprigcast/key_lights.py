"""Wi-Fi lights from SprigCast (0.7, user 2026-12-20): on and off, brightness and temperature, the way Elgato's
Control Center does it, without that app open. Elgato Key Lights first ("only do the control center to control the
light"), then every brand that is "beneficial and not a hassle to set up": Philips Hue, LIFX, Govee, Nanoleaf,
WiZ and Yeelight (light_kinds/, one module per brand, all on the home network with no account).

Off until used (user 2026-12-20 "these settings only show if the streamer uses them, if none is added then the
feature is disabled"): with no light added, nothing here runs. No timer, no hotkeys, no bloom menu entries, no
Control API actions; only Tools > Lights, to add one. With lights but no rules, still no timer.

Rules: a bloom (by id), Going live and Stream ends can each Use Lights As They Are Now (a saved look for each
light) or Turn Lights Off. Leaving a bloom undoes nothing: the next bloom's rule says what happens. The look once
a second (as Rewards' Show In does) only runs while a rule exists, and costs one set compare on a quiet second.

Colors (user 2026-12-20 "the option to have api setup and commands to change the colors of lights ... so the
viewers can get involved"): a light that takes colors (light_kinds.can_color) can show one as well as white; a
State's color is "#rrggbb", or "" for white at its kelvin. Viewers change them by a chat command or a reward they
type into (light_viewers.py), and apps by lights.color.

Every call to a light runs on one worker thread, in order. A slider dragged sends only its newest value.
"""

from __future__ import annotations

import logging
import queue
import threading
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from typing import Any

from sprigcast import community
from sprigcast.light_kinds import KINDS, base, can_color, kind_of
from sprigcast.light_kinds.base import Light, NotReady, Pairable, State

log = logging.getLogger(__name__)

LIVE, END = "live", "end"  # the two rule slots beside the blooms'
USE, OFF, ON = "use", "off", "on"  # what a rule does (ON: on as each was last set; user 2026-12-21)
HOTKEY_PREFIX = "light:"  # "light:<light id or *>:<on|off|toggle|brighter|dimmer|warmer|cooler>"
HOTKEY_JOBS = (("toggle", "on / off"), ("on", "on"), ("off", "off"), ("brighter", "brighter"),
               ("dimmer", "dimmer"), ("warmer", "warmer"), ("cooler", "cooler"))
STEP_BRIGHTNESS, STEP_K = 10, 300
__all__ = ["Light", "NotReady", "Pairable", "State"]


def min_brightness(x: Light) -> int:
    return getattr(kind_of(x), "MIN_BRIGHTNESS", 1)


def fit(x: Light, state: State) -> State:
    """A look kept inside what this light can do (a white-only light shows white)."""
    return State(bool(state.on), base.clamp(state.brightness, min_brightness(x), 100),
                 base.clamp(state.kelvin, x.warm_k, x.cool_k), state.color if can_color(x) else "")


@dataclass
class Store:
    lights: list[Light] = field(default_factory=list)
    # "<garden id>/<bloom id>" (bloom_key) / LIVE / END -> {"do": USE|OFF|ON, "looks": {...}}
    rules: dict[str, dict] = field(default_factory=dict)
    viewers: dict = field(default_factory=dict)  # chat and reward color changes (light_viewers.DEFAULTS)


# Saved file ------------------------------------------------------------------------------------------------------

_STORE: Store | None = None
_CHANGED: list[Callable[[], None]] = []  # the window and the main window hear that lights or rules changed


def _file():
    return community.data_file("key-lights.json")


def store() -> Store:
    global _STORE
    if _STORE is None:
        _STORE = from_json(community.load_json(_file()))
    return _STORE


def from_json(data: dict) -> Store:
    lights = []
    for item in data.get("lights") or []:
        try:
            kind = str(item.get("kind") or "elgato")
            if kind not in KINDS:
                continue  # a brand this SprigCast doesn't know (a newer one's file)
            module = KINDS[kind]
            lights.append(Light(str(item["id"]), str(item.get("name") or item["id"]), str(item["host"]),
                                int(item.get("port") or module.PORT), kind,
                                int(item.get("warm_k") or module.WARM_K), int(item.get("cool_k") or module.COOL_K),
                                dict(item.get("extra") or {})))
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
    rules = {}
    for key, rule in (data.get("rules") or {}).items():
        if isinstance(rule, dict) and rule.get("do") in (USE, OFF, ON):
            looks = {str(k): State(bool(v.get("on")), base.clamp(v.get("brightness", 20), 1, 100),
                                   int(v.get("kelvin", 4800)), _color(v.get("color")))
                     for k, v in (rule.get("looks") or {}).items() if isinstance(v, dict)}
            rules[str(key)] = {"do": rule["do"], "looks": looks}
    viewers = data.get("viewers") if isinstance(data.get("viewers"), dict) else {}
    return Store(lights, rules, dict(viewers))


def _color(value) -> str:
    text = str(value or "").strip().lower()
    return text if len(text) == 7 and text.startswith("#") and all(c in "0123456789abcdef" for c in text[1:]) else ""


def to_json(s: Store) -> dict:
    return {"lights": [asdict(light) for light in s.lights],
            "rules": {k: {"do": r["do"], "looks": {lid: asdict(st) for lid, st in r["looks"].items()}}
                      for k, r in s.rules.items()},
            **({"viewers": s.viewers} if s.viewers else {})}


def save() -> None:
    s = store()
    community.save_json(_file(), to_json(s))
    _sync()
    for fn in _CHANGED:
        try:
            fn()
        except Exception:
            log.debug("key lights: a listener failed", exc_info=True)


def on_changed(fn: Callable[[], None]) -> None:
    if fn not in _CHANGED:
        _CHANGED.append(fn)


def forget_listener(fn: Callable[[], None]) -> None:
    if fn in _CHANGED:
        _CHANGED.remove(fn)


def has_lights() -> bool:
    """Whether the streamer added any light: everything else here (menus, hotkeys, API) shows only then."""
    return bool(store().lights)


def lights() -> list[Light]:
    return list(store().lights)


def light(light_id: str) -> Light | None:
    return next((x for x in store().lights if x.id == light_id), None)


def add_light(new: Light) -> Light:
    """Add it, or update the address of one already added (the router gave it a new one)."""
    s = store()
    old = next((x for x in s.lights if x.id == new.id), None)
    if old is not None:
        old.host, old.port, old.extra = new.host, new.port, {**old.extra, **new.extra}
        save()
        return old
    s.lights.append(new)
    s.lights.sort(key=lambda x: x.name.lower())
    save()
    return new


def rename_light(light_id: str, name: str) -> None:
    found = light(light_id)
    if found is not None and name.strip():
        found.name = name.strip()
        save()


def remove_light(light_id: str) -> None:
    s = store()
    s.lights = [x for x in s.lights if x.id != light_id]
    for rule in s.rules.values():
        rule["looks"].pop(light_id, None)
    s.rules = {k: r for k, r in s.rules.items() if r["do"] in (OFF, ON) or r["looks"]}
    if not s.lights:
        s.rules = {}  # no lights: nothing left to follow
    _KNOWN.pop(light_id, None)
    save()


# Rules -----------------------------------------------------------------------------------------------------------

def rule(key: str) -> str | None:
    """USE, OFF, ON, or None (leave the lights alone) for a bloom's key (bloom_key), LIVE or END."""
    found = store().rules.get(key)
    return found["do"] if found else None


def set_rule(key: str, do: str | None, looks: dict[str, State] | None = None) -> bool:
    s = store()
    if do is None:
        s.rules.pop(key, None)
    elif do in (OFF, ON):
        s.rules[key] = {"do": do, "looks": {}}
    else:
        now = looks if looks is not None else {lid: State(**asdict(st)) for lid, st in _KNOWN.items()
                                               if light(lid) is not None}
        if not now:
            return False  # no light has answered yet: nothing to keep
        s.rules[key] = {"do": USE, "looks": now}
    save()
    _restart_follow()
    return True


def garden_id() -> str:
    """The garden open now ("" before the main window is there)."""
    try:
        return str(_API[0].gardens.shelf.garden().id)
    except Exception:  # noqa: BLE001 (no window yet, or a test's stand-in)
        return ""


def bloom_key(bloom_id: str, garden: str | None = None) -> str:
    """A bloom's rule key: its garden and its id. Bloom ids repeat from garden to garden (Dew, 0.7 build 2: Main's
    "Ending Soon (Vertical)" and Test Garden's "T Sound" are both scene-10), so the id alone fired one garden's rule
    in another."""
    garden = garden_id() if garden is None else garden
    return f"{garden}/{bloom_id}" if garden else bloom_id


def _adopt_old_rules(garden: str) -> None:
    """Rules saved before they carried their garden (0.7 builds 1-2): taken as the open garden's, once."""
    s = store()
    old = [k for k in s.rules if k not in (LIVE, END) and "/" not in k]
    if not garden or not old:
        return
    for key in old:
        s.rules.setdefault(f"{garden}/{key}", s.rules[key])
        del s.rules[key]
    log.info("key lights: %d bloom rule(s) from before now belong to the garden open", len(old))
    save()


def forget_bloom(bloom_id: str) -> None:
    """The bloom was removed: its rule goes too."""
    key = bloom_key(bloom_id)
    if key in store().rules:
        set_rule(key, None)


def apply_rule(key: str) -> bool:
    """Do what the rule says; False when there's no rule (lights left alone)."""
    found = store().rules.get(key)
    if not found:
        return False
    if found["do"] in (OFF, ON):
        for x in lights():
            change(x.id, on=found["do"] == ON)
    else:
        for lid, st in found["looks"].items():
            if light(lid) is not None:
                change(lid, on=st.on, brightness=st.brightness, kelvin=st.kelvin, color=st.color)
    log.info("key lights: %s rule used (%s)", "bloom" if key not in (LIVE, END) else key, found["do"])
    return True


# Talking to a light (one worker thread) ---------------------------------------------------------------------------

_KNOWN: dict[str, State] = {}  # light id -> what it last said or was told
_REACHABLE: dict[str, bool] = {}
_WANT: dict[str, dict] = {}  # light id -> the newest change waiting to be sent (a dragged slider)
_JOBS: queue.Queue = queue.Queue()
_WORKER: list[threading.Thread | None] = [None]
_HEARD: list[Callable[[str, State | None], None]] = []  # (light id, its state or None when it didn't answer)
_LOCK = threading.Lock()


def known(light_id: str) -> State | None:
    return _KNOWN.get(light_id)


def reachable(light_id: str) -> bool | None:
    return _REACHABLE.get(light_id)


def on_heard(fn: Callable[[str, State | None], None]) -> None:
    """fn(light id, state or None) on the worker thread each time a light answers (or doesn't)."""
    if fn not in _HEARD:
        _HEARD.append(fn)


def forget_heard(fn) -> None:
    if fn in _HEARD:
        _HEARD.remove(fn)


def _tell(light_id: str, state: State | None) -> None:
    _REACHABLE[light_id] = state is not None
    if state is not None:
        _KNOWN[light_id] = state
    for fn in _HEARD:
        try:
            fn(light_id, state)
        except Exception:
            log.debug("key lights: a listener failed", exc_info=True)


def _work() -> None:
    while True:
        job = _JOBS.get()
        if job is None:
            return
        kind, light_id = job
        x = light(light_id)
        if x is None:
            continue
        try:
            brand = kind_of(x)
            if kind == "read":
                _tell(light_id, brand.read(x))
            else:
                with _LOCK:
                    want = _WANT.pop(light_id, None)
                if want is None:
                    continue  # a newer change already went out with this one's values
                # (not "base": that hid the module from the except below, so a light that timed out ended this thread)
                now = _KNOWN.get(light_id) or State()
                st = State(want.get("on", now.on), want.get("brightness", now.brightness),
                           want.get("kelvin", now.kelvin), want.get("color", now.color))
                _tell(light_id, brand.write(x, fit(x, st)) or st)
        except base.NET_ERRORS as exc:
            if _REACHABLE.get(light_id) is not False:
                log.info("key lights: %s didn't answer (%s)", x.name, type(exc).__name__)
            _tell(light_id, None)


def _queue(job) -> None:
    if _WORKER[0] is None or not _WORKER[0].is_alive():
        _WORKER[0] = threading.Thread(target=_work, name="key-lights", daemon=True)
        _WORKER[0].start()
    _JOBS.put(job)


def read(light_id: str) -> None:
    """Ask the light what it is doing now; on_heard hears the answer."""
    _queue(("read", light_id))


def read_all() -> None:
    for x in lights():
        read(x.id)


def change(light_id: str, **fields: Any) -> None:
    """Turn a light on/off, set brightness (%), kelvin (kept in the light's own range) or color ("#rrggbb", "" for
    white). A kelvin alone means white light. Only the newest change is sent."""
    fields = {k: v for k, v in fields.items() if k in ("on", "brightness", "kelvin", "color") and v is not None}
    x = light(light_id)
    if x is None or not fields:
        return
    if "color" in fields:
        fields["color"] = _color(fields["color"]) if can_color(x) else ""
    elif "kelvin" in fields:
        fields["color"] = ""  # a white picked: no color
    if "brightness" in fields:
        fields["brightness"] = base.clamp(fields["brightness"], min_brightness(x), 100)
    if "kelvin" in fields:
        fields["kelvin"] = base.clamp(fields["kelvin"], x.warm_k, x.cool_k)
    was = _KNOWN.get(light_id)
    if was is not None:  # shown at once in the window; the light's answer corrects it
        _KNOWN[light_id] = State(fields.get("on", was.on), fields.get("brightness", was.brightness),
                                 fields.get("kelvin", was.kelvin), fields.get("color", was.color))
    with _LOCK:
        waiting = light_id in _WANT
        _WANT.setdefault(light_id, {}).update(fields)
    if not waiting:
        _queue(("set", light_id))


def toggle(light_id: str) -> None:
    st = _KNOWN.get(light_id)
    change(light_id, on=not (st.on if st else False))


def step(light_id: str, what: str) -> None:
    st = _KNOWN.get(light_id) or State()
    if what == "brighter":
        change(light_id, on=True, brightness=st.brightness + STEP_BRIGHTNESS)
    elif what == "dimmer":
        change(light_id, brightness=st.brightness - STEP_BRIGHTNESS)
    elif what == "warmer":
        change(light_id, kelvin=st.kelvin - STEP_K)
    elif what == "cooler":
        change(light_id, kelvin=st.kelvin + STEP_K)


def probe(host: str) -> Light | None:
    """Who the light at a typed address is: an Elgato, then a WiZ, then a Yeelight (blocks a few seconds: call off
    the UI thread). LIFX, Govee, Hue and Nanoleaf are found by Find Lights only."""
    from sprigcast.light_kinds import elgato, wiz, yeelight

    host, _, port = host.strip().rpartition(":") if host.count(":") == 1 else (host.strip(), "", "")
    try:
        port_number = int(port) if port else 0
    except ValueError:
        port_number = 0
    who = elgato.info(host, port_number or elgato.PORT)
    if who is not None:
        return who
    for brand in (wiz, yeelight):
        guess = Light(f"{brand.KIND}:{host}", f"{brand.LABEL} {host}", host, port_number or brand.PORT, brand.KIND,
                      brand.WARM_K, brand.COOL_K)
        try:
            if brand.read(guess) is not None:
                return guess
        except base.NET_ERRORS:
            continue
    return None


def find(seconds: float = 2.5) -> tuple[list[Light], list[Pairable]]:
    """Every brand asks the home network at once (a few seconds: call off the UI thread). (lights ready to add,
    bridges and panels that need a button press first)."""
    results: dict[str, tuple[list, list]] = {}

    def ask(key: str, module) -> None:
        try:
            results[key] = module.find(seconds)
        except Exception:
            log.info("lights: looking for %s lights failed", module.LABEL, exc_info=True)

    threads = [threading.Thread(target=ask, args=(k, m), name=f"lights-find-{k}", daemon=True)
               for k, m in KINDS.items()]
    for t in threads:
        t.start()
    for t in threads:
        t.join(seconds + 8)
    lights, pairables = [], []
    for key in KINDS:
        found, pair_these = results.get(key, ([], []))
        lights += [x for x in found if all(x.id != y.id for y in lights)]
        pairables += pair_these
    added = {x.host for x in store().lights}
    pairables = [p for p in pairables if p.host not in added]  # a Hue Bridge already paired: its lights are here
    log.info("lights: found %d (and %d to pair) on the network", len(lights), len(pairables))
    return lights, pairables


def pair(found: Pairable) -> list[Light]:
    """After its button: the lights it brings. Raises NotReady when the button wasn't pressed yet."""
    return KINDS[found.kind].pair(found)


# Following blooms, going live and stream end -----------------------------------------------------------------------

_TIMER = None
_SEEN: list = [None]  # (bloom id on air, live) last looked at
_API: list = [None]  # the main window (its .collection is the garden on now)


def on_air_bloom(col) -> str | None:
    """The rule key of the first bloom on air with a rule, canvas by canvas (horizontal first), in the garden open
    now; None when none has one."""
    for canvas in getattr(col, "canvases", ()):
        if getattr(canvas, "enabled", True):
            bloom = col.active_scene(canvas.id)
            if bloom is not None and bloom_key(bloom.id) in store().rules:
                return bloom_key(bloom.id)
    return None


def follow(col, live: bool) -> None:
    """Once a second while a rule exists: a new bloom on air, or live starting or ending, uses its rule."""
    bloom = on_air_bloom(col) if col is not None else None
    key = (bloom, live)
    last = _SEEN[0]
    if key == last:
        return
    _SEEN[0] = key
    if last is None:
        return  # SprigCast just opened: the lights are as the streamer left them
    if live and not last[1]:
        apply_rule(LIVE)
    elif last[1] and not live:
        apply_rule(END)
    if bloom is not None and bloom != last[0]:
        apply_rule(bloom)


def _look() -> None:
    from sprigcast import light_viewers, plugin_hooks

    window = _API[0]
    live = plugin_hooks.output_since("stream") is not None
    follow(getattr(window, "collection", None), live)
    try:
        light_viewers.tick(live)
    except Exception:
        log.warning("lights: viewers' colors failed", exc_info=True)


def _restart_follow() -> None:
    """The timer runs only while a light exists and a rule does, or viewers may change colors."""
    global _TIMER
    from sprigcast import light_viewers

    want = bool(store().lights and (store().rules or light_viewers.wanted()))
    if _TIMER is None and not want:
        return
    try:
        from PySide6.QtCore import QTimer
    except ImportError:
        return
    if _TIMER is None:
        _TIMER = QTimer()
        _TIMER.setInterval(1000)
        _TIMER.timeout.connect(_look)
    if want and not _TIMER.isActive():
        _SEEN[0] = None
        _TIMER.start()
    elif not want and _TIMER.isActive():
        _TIMER.stop()


def start(window) -> None:
    """The main window, once: reads the small file, and starts nothing when no light was added."""
    _API[0] = window
    if not has_lights():
        return
    _adopt_old_rules(garden_id())
    _sync()
    read_all()  # one quick question each, so a bloom's "As They Are Now" knows them
    _restart_follow()


# Hotkeys and the Control API (only while a light exists) -------------------------------------------------------------

def hotkey_actions() -> list[tuple[str, str]]:
    """Settings > Hotkeys' Lights group; [] (no group) with no light added."""
    items = lights()
    if not items:
        return []
    out = []
    if len(items) > 1:
        out += [(f"{HOTKEY_PREFIX}*:{what}", f"All lights: {label}") for what, label in HOTKEY_JOBS[:3]]
    for x in items:
        out += [(f"{HOTKEY_PREFIX}{x.id}:{what}", f"{x.name}: {label}") for what, label in HOTKEY_JOBS]
    return out


def run_hotkey(action: str) -> bool:
    if not action.startswith(HOTKEY_PREFIX):
        return False
    light_id, _, what = action[len(HOTKEY_PREFIX):].rpartition(":")
    targets = lights() if light_id == "*" else [x for x in lights() if x.id == light_id]
    if not targets or what not in dict(HOTKEY_JOBS):
        return False
    if light_id == "*" and what == "toggle":  # all the same way: on unless every one is on
        on = not all((_KNOWN.get(x.id) or State()).on for x in targets)
        for x in targets:
            change(x.id, on=on)
        return True
    for x in targets:
        if what == "toggle":
            toggle(x.id)
        elif what in ("on", "off"):
            change(x.id, on=what == "on")
        else:
            step(x.id, what)
    return True


def _pick(name: str) -> list[Light]:
    name = str(name or "").strip()
    if not name or name == "*":
        return lights()
    return [x for x in lights() if name in (x.id, x.name) or x.name.lower() == name.lower()]


def _api_set(_api, data: dict) -> dict:
    from sprigcast.control.native import ApiError

    targets = _pick(data.get("light", ""))
    if not targets:
        raise ApiError("not_found", f"No light called {data.get('light')!r}.")
    on = data.get("on")
    color = data.get("color")
    if color is not None:
        color = _api_color(color)
    what = str(data.get("step") or "")
    if what and what not in ("brighter", "dimmer", "warmer", "cooler"):
        raise ApiError("bad_request", "step is brighter, dimmer, warmer or cooler.")
    if on == "toggle" and len(targets) > 1:  # all the same way: on unless every one is on
        on = not all((_KNOWN.get(x.id) or State()).on for x in targets)
    for x in targets:
        if what:
            step(x.id, what)
        if on == "toggle":
            toggle(x.id)
            fields = {}
        else:
            fields = {"on": bool(on) if on is not None else (True if color else None)}
        change(x.id, brightness=data.get("brightness"), kelvin=data.get("kelvin"), color=color, **fields)
    return {"lights": [x.name for x in targets], **_answer(targets)}


def _api_color(value) -> str:
    """A color an app sends: a name or #hex (light_kinds.colors), "" or "white" for white light."""
    from sprigcast.control.native import ApiError
    from sprigcast.light_kinds import colors

    if str(value).strip().lower() in ("", "white"):
        return ""
    said = colors.words(str(value))
    if said is None or said[0] != "color":
        raise ApiError("bad_request", f"{value!r} isn't a color a light can show (try red, purple or #ff8800).")
    return str(said[1])


def _api_color_set(_api, data: dict) -> dict:
    """lights.color: a color (or a white: warm, cool, 4000K) on the lights that take it."""
    from sprigcast.control.native import ApiError
    from sprigcast.light_kinds import colors

    targets = _pick(data.get("light", ""))
    if not targets:
        raise ApiError("not_found", f"No light called {data.get('light')!r}.")
    said = colors.words(str(data.get("color") or ""))
    if said is None:
        raise ApiError("bad_request", f"{data.get('color')!r} isn't a color a light can show (try red or #ff8800).")
    kind, value = said
    if kind == "color" and not any(can_color(x) for x in targets):
        raise ApiError("not_allowed", "These lights are white only: try warm, cool or 4000K.")
    for x in targets:
        if kind == "kelvin":
            change(x.id, on=True, kelvin=value)
        elif can_color(x):
            change(x.id, on=True, color=value)
    return {"lights": [x.name for x in targets], **_answer(targets)}


def _answer(targets: list[Light]) -> dict:
    """What the keys light up from: each light's state as it is now (the light's own answer corrects it)."""
    return {"states": [_listed(x) for x in targets]}


def _listed(x: Light) -> dict:
    st = _KNOWN.get(x.id)
    return {"id": x.id, "name": x.name, "brand": kind_of(x).LABEL, "reachable": _REACHABLE.get(x.id),
            "colors": can_color(x),
            **({"on": st.on, "brightness": st.brightness, "kelvin": st.kelvin, "color": st.color} if st else {})}


def _api_list(_api, _data: dict) -> dict:
    return {"lights": [_listed(x) for x in lights()]}


_REGISTERED = [False]


def _sync() -> None:
    """The Control API's lights.* actions exist only while a light does."""
    try:
        from sprigcast.control import native
    except ImportError:
        return
    if has_lights() and not _REGISTERED[0]:
        native.register_action("lights.set", "Turn your lights on or off, or set brightness, temperature or color",
                               {"light": "?the light's name or id; none for every light",
                                "on": "?true, false or \"toggle\"", "brightness": "?1-100 (%)",
                                "kelvin": "?the light's own range, e.g. 2900-7000",
                                "color": "?a color light: a name or #rrggbb; \"white\" for white",
                                "step": "?brighter, dimmer, warmer or cooler"}, _api_set)
        native.register_action("lights.color", "Show a color (red, #ff8800) or a white (warm, cool, 4000K)",
                               {"light": "?the light's name or id; none for every light",
                                "color": "a color's name, #rrggbb, warm, cool or a kelvin like 4000K"},
                               _api_color_set)
        native.register_action("lights.list", "Your lights and what each is doing", {}, _api_list)
        _REGISTERED[0] = True
    elif not has_lights() and _REGISTERED[0]:
        native.unregister_actions(__name__)
        _REGISTERED[0] = False
