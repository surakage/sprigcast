"""A Sprout's Lights step (user 2026-12-22, Sprouts: things viewers set off, like a flash bang): the lights at a
brightness, white or color for some seconds, then back as they were.

    run({"lights": [], "on": True, "brightness": 100, "kelvin": 6500, "for_s": 3})  ->  "" or why not

The look to go back to is key_lights.HELD, one for each light. What the streamer, a rule or a viewer's color changes
while a step runs shows at once and is kept when it ends (key_lights.change), so a step never undoes them.

Not a strobe: a step lasts at least a second, and a light takes one step a second at most (fast flashing can bring on
seizures). Nothing runs between steps: one timer while a step is on, and none for a step that stays.
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import asdict
from typing import Any

from sprigcast import key_lights
from sprigcast.light_kinds import base, can_color

log = logging.getLogger(__name__)

SHORTEST_S, LONGEST_S = 1.0, 3600.0
DEFAULTS: dict[str, Any] = {"lights": [], "on": True, "brightness": 100, "kelvin": None, "color": "", "for_s": 3.0}

_LOCK = threading.RLock()
_BEGAN: dict[str, float] = {}  # light id -> when its last step began (time.monotonic())
_ENDS: dict[str, int] = {}  # light id -> the step that puts it back (a newer step takes over)
_COUNT = [0]
_TIMERS: dict[int, threading.Timer] = {}  # step -> its clock


def available() -> bool:
    """Whether to offer the step: only once a light is added."""
    return key_lights.has_lights()


def shows_color(ids=()) -> bool:
    return any(can_color(x) for x in _picked(ids))


def clean(fields: dict[str, Any] | None) -> dict[str, Any]:
    """A saved step with safe values. None: leave that as it is."""
    said = {**DEFAULTS, **{k: v for k, v in (fields or {}).items() if k in DEFAULTS}}

    def number(name: str, low: float, high: float) -> float | None:
        try:
            return max(low, min(high, float(said[name])))
        except (TypeError, ValueError):
            return None

    brightness, kelvin, for_s = number("brightness", 1, 100), number("kelvin", 1000, 10000), number("for_s", 0, LONGEST_S)
    return {"lights": [str(x) for x in said["lights"]] if isinstance(said["lights"], (list, tuple)) else [],
            "on": bool(said["on"]), "brightness": None if brightness is None else round(brightness),
            "kelvin": None if kelvin is None else round(kelvin), "color": key_lights._color(said["color"]),
            "for_s": DEFAULTS["for_s"] if for_s is None else 0.0 if for_s <= 0 else max(SHORTEST_S, for_s)}


def _picked(ids) -> list:
    """The lights picked; every light when none is. A light picked and since removed doesn't mean every light."""
    return [x for x in key_lights.lights() if not ids or x.id in ids]


def run(fields: dict[str, Any] | None, now: float | None = None) -> str:
    """Start the step: "" or why it didn't, in a few words. Never waits; the lights go back by themselves."""
    s = clean(fields)
    now = time.monotonic() if now is None else now
    lights = _picked(s["lights"])
    if not lights:
        return "No lights added"
    with _LOCK:
        ready = [x for x in lights if now - _BEGAN.get(x.id, -1e9) >= SHORTEST_S]
        if not ready:
            return "Lights are still changing"
        if s["for_s"]:  # one that never answered can't be put back, so it's left alone
            ready = [x for x in ready if key_lights.settled(x.id) is not None]
            if not ready:
                return "No light has answered yet"
        _COUNT[0] += 1
        this = _COUNT[0]
        for x in ready:
            _BEGAN[x.id] = now
            look: dict[str, Any] = {"on": s["on"]}
            if s["on"]:  # (off: its brightness and color don't matter)
                look["brightness"] = s["brightness"]
                if s["color"] and can_color(x):
                    look["color"] = s["color"]
                else:
                    look["kelvin"] = s["kelvin"]
            if s["for_s"]:
                first = x.id not in key_lights.HELD
                if first:
                    key_lights.HELD[x.id] = key_lights.State(**asdict(key_lights.known(x.id)))
                _ENDS[x.id] = this
                key_lights.change(x.id, passing=True, hold=first, **look)
            else:  # it stays: as if the streamer had changed it
                _ENDS.pop(x.id, None)
                key_lights.HELD.pop(x.id, None)
                key_lights.change(x.id, **look)
    if s["for_s"]:
        timer = threading.Timer(s["for_s"], end, (this,))
        timer.name, timer.daemon = "lights-step", True
        _TIMERS[this] = timer
        timer.start()
    log.info("lights: a Sprout changed %d light(s) for %g s", len(ready), s["for_s"])
    return ""


def end(this: int) -> None:
    """The step's time is up: its lights go back, except those a newer step has now."""
    with _LOCK:
        _TIMERS.pop(this, None)
        for light_id in [k for k, step in _ENDS.items() if step == this]:
            del _ENDS[light_id]
            st = key_lights.HELD.pop(light_id, None)
            if st is not None:
                key_lights.change(light_id, passing=True, on=st.on, brightness=st.brightness, kelvin=st.kelvin,
                                  color=st.color)


def stop() -> None:
    """End every step on now: the lights go back at once (Stop pressed, or the Sprout removed)."""
    with _LOCK:
        for timer in _TIMERS.values():
            timer.cancel()
        _TIMERS.clear()
        for this in set(_ENDS.values()):
            end(this)
