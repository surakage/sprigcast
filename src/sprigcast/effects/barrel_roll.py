"""Barrel Roll: spin a sprig (or anything in a bloom) round and round, then land exactly where it was.

It eases in, spins whole turns and eases out, so it always ends the right way up. Pick how long it
spins, how fast (turns a second) and which way (or Either Way, at random) in the Barrel Roll filter (a source's Filters window), or per trigger:
    {"do": "roll.spin", "sprig": "Cam frame", "seconds": 15}
    {"do": "roll.spin", "source": "Logo", "turns": 3, "seconds": 2, "direction": "anticlockwise"}

Right-click it in a bloom, give it a hotkey (Tools → Hotkeys → Plugins), or trigger it from an app.

Built into SprigCast (user 2026-12-27): it sits in every leaf's Filters list, no plugin to add.
"""

from __future__ import annotations

import random

from sprigcast.control.native import ApiError, register_action
from sprigcast.core.filters import Field, register_filter
from sprigcast.plugin_hooks import (Place, alike, filter_on, find_filter, having, not_here, on_air, place_on_air, place_targets,
                                    register_hotkeys, target_by_id)

PLUGIN = {"id": "barrel_roll", "name": "Spin", "version": 70, "adds": "Effect",
          "works_with": "Any Sprig",
          "about": "Spin a sprig round and round for a few seconds, then it lands back exactly where it was.",
          "new": "Either Way: it can pick clockwise or anticlockwise at random each spin."}

SPEED = 0.5  # turns a second (user 2026-12-08: one a second "speeds up ridiculous fast"); it eases in and out, so
# its fastest moment is 1.5 times this
SPEED_RANGE = (0.1, 3.0)
DIRECTIONS = ("clockwise", "anticlockwise", "either")
ITEM_RUNS = 1_000_000  # an item's own rolls count from here

register_filter("barrel_roll", "Spin", "video", [
    Field("seconds", "Spin For", 3.0, 0.5, 120.0, 0.5, " s"),
    Field("speed", "Speed", SPEED, SPEED_RANGE[0], SPEED_RANGE[1], 0.1, " turns/s"),
    Field("direction", "Direction", "clockwise", choices=(("clockwise", "Clockwise"), ("anticlockwise", "Anticlockwise"),
                                                         ("either", "Either Way"))),
])(None)


def _placements(api, sprig):
    """The sources that place this sprig in blooms (every shape)."""
    return _placed_in(api.col, sprig)


def _placed_in(col, sprig):
    ids = {s.id for s in col.shapes(sprig)} | {sprig.id}
    out = []
    for source in col.sources:
        if source.kind != "scene":
            continue
        part = col.part_of(source)
        if source.settings.get("scene") in ids or (part is not None and part.id in ids):
            out.append(source)
    return out


def spin(api, sources, seconds: float | None = None, turns: int | None = None, direction: str | None = None,
         speed: float | None = None) -> dict:
    if not sources:
        raise ApiError("not_allowed", "That sprig isn't placed in any bloom yet.")
    done, ways, first = [], {}, alike(api.col, sources, "barrel_roll")
    for source in sources:
        flt = find_filter(source, "barrel_roll")
        usual = flt.settings if flt else {}
        secs = float(seconds if seconds is not None else usual.get("seconds", 3.0))
        if not 0 < secs <= 600:
            raise ApiError("bad_request", "seconds must be more than 0 and at most 600.")
        if turns is None:  # whole turns at the Speed set (so it lands the right way up)
            rate = float(speed if speed is not None else usual.get("speed", SPEED))
            rate = max(SPEED_RANGE[0], min(SPEED_RANGE[1], rate))
            n = max(1, round(secs * rate))
        else:
            n = max(1, int(turns))
        run = int(usual.get("run", 0)) + 1
        if isinstance(source, Place) and run < ITEM_RUNS:
            run += ITEM_RUNS  # the engine times a roll by (source, run): an item's own never shares its source's
        settings = {"for_s": secs, "turns": n, "run": run}  # this time only: its own Spin For stays as it's set
        lead = first[source.id]  # both canvases of a sprig spin the same way
        lead_flt = find_filter(lead, "barrel_roll")
        way = direction if direction in DIRECTIONS else (lead_flt.settings if lead_flt else {}).get("direction", "clockwise")
        if way == "either":  # (Thyme 2026-12-22) a surprise each time: picked here, the engine just spins
            way = ways.setdefault(lead.id, random.choice(("clockwise", "anticlockwise")))
        if direction in ("clockwise", "anticlockwise"):
            settings |= {"direction": direction, "way_now": ""}
        else:  # this time only: its own Direction stays (Either Way was saved as the way it first went)
            settings["way_now"] = way
        filter_on(api, source, "barrel_roll", "Spin", settings, secs + 0.25)  # off just after it lands
        done.append(source.name)
    return {"spinning": done, "seconds": secs, "turns": n}


def _spin_action(api, data):
    seconds, turns, speed = data.get("seconds"), data.get("turns"), data.get("speed")
    for key, value in (("seconds", seconds), ("turns", turns), ("speed", speed)):
        if value is not None and (isinstance(value, bool) or not isinstance(value, (int, float))):
            raise ApiError("bad_request", f"{key} must be a number.")
    direction = data.get("direction")
    if direction is not None and direction not in DIRECTIONS:
        raise ApiError("bad_request", "direction must be clockwise, anticlockwise or either.")
    if data.get("in") is not None:
        sources = place_targets(api, data, "sprig" if data.get("sprig") is not None else "source")
    elif data.get("sprig") is not None:
        sources = _placements(api, api._sprig(data))
    elif data.get("source") is not None:
        sources = [api._source(data, "source")]
    else:
        raise ApiError("bad_request", "Give sprig or source.")
    return spin(api, having(api, data, sources, "barrel_roll"), seconds, turns, direction, speed)


register_action("roll.spin", "Spin a sprig (every place it's shown) or one thing in a bloom.",
                {"sprig": "?name or id", "source": "?name or id (instead of sprig)",
                 "in": "?a bloom or sprig: only the one in there", "seconds": "?how long",
                 "turns": "?whole turns (default: from the speed)",
                 "speed": "?turns a second (default: the filter's Speed, 0.5)",
                 "direction": "?clockwise, anticlockwise or either (one at random)",
                 "added": "?true: only where it has a Spin filter already"},
                _spin_action)


CAPTURES = ("camera", "display_capture", "window_capture", "game_capture")


def _hotkeys(collection):
    """A Barrel roll key for each sprig that's placed in a bloom (every place it shows; an unused sprig has
    nothing to spin), and one for each camera or capture in each bloom or sprig, or anything rolled there once,
    that rolls only that one."""
    out = [(f"roll:{part.id}", f"Spin {part.name}") for part in collection.parts() if _placed_in(collection, part)]
    sources = {s.id: s for s in collection.sources}
    for scene in collection.scenes:
        for item in scene.items:
            source = sources.get(item.source)
            if source is not None and (source.kind in CAPTURES or any(e.kind == "barrel_roll" for e in item.effects)):
                place = Place(scene, item, source)
                out.append((f"roll:{place.id}", f"Spin {place.name}"))
    return out


def _run_hotkey(api, hid):
    ref = hid.split(":", 1)[1]
    if "/" in ref:  # one item
        place = target_by_id(api.col, ref)
        if place is None:
            return "That's gone."
        if not place_on_air(api.col, place):
            return not_here(place.name)
        spin(api, [place])
        return None
    sprig = next((p for p in api.col.parts() if p.id == ref), None)
    placed = _placements(api, sprig) if sprig is not None else []
    if sprig is None:
        return "That sprig is gone."
    if not any(on_air(api.col, p.id) for p in placed):  # nothing on air would move: say so
        return not_here(sprig.name)
    spin(api, placed)
    return None


register_hotkeys(_hotkeys, _run_hotkey)


# No right-click entry: Barrel roll is a filter you add, then spin with its hotkey or an app (user, 2026-11-20).
