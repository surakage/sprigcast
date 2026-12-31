"""Hang: flip a game (or anything) sideways or hang it upside down, for a while or until let go.

A viewer redeem that flips your gameplay: left is right, or the world hangs upside down like a sloth on a
branch. Pick how it hangs and the usual time in the Hang filter (a source's Filters window), or per trigger:
    {"do": "hang.start", "sprig": "Gameplay", "how": "upside_down", "seconds": 30}
    {"do": "hang.start", "source": "Game", "how": "sideways"}       (its usual time)
    {"do": "hang.toggle", "sprig": "Gameplay"}                       (until toggled back)
    {"do": "hang.stop", "sprig": "Gameplay"}
how is "sideways", "upside_down" or "both". Triggering again while it hangs restarts the time.

SprigCast flips what viewers see, not the game's own controls. To play it flipped yourself, play while
watching SprigCast's Projector of it full screen (right-click it → Projector) on your game screen.

Right-click something in a bloom or sprig to hang just that one; it then has its own hotkeys (Tools → Hotkeys →
Plugins).

Built into SprigCast (user 2026-12-27): it sits in every leaf's Filters list, no plugin to add.
"""

from __future__ import annotations

import time

from sprigcast.control.native import ApiError, register_action
from sprigcast.core.filters import Field, register_filter
from sprigcast.core.lang import tr
from sprigcast.plugin_hooks import (Place, alike, filter_off, filter_on, find_filter, having, not_here,
                                    on_air_sources, place_on_air, place_targets, register_hotkeys, register_place_menu, target_by_id)

PLUGIN = {"id": "hang", "name": "Flip", "version": 70, "adds": "Effect",
          "works_with": "Any Sprig",
          "about": "Flip a game sideways or hang it upside down for a viewer redeem, then it flips back by itself.",
          "new": "Tidier names, the same as every 0.7 plugin (version 70)."}

USUAL = 30.0
HOW = (("sideways", "Flip Sideways"), ("upside_down", "Flip Upside Down"), ("both", "Both"))
NAMES = dict(HOW)

register_filter("hang", "Flip", "video", [
    Field("how", "How", "upside_down", choices=HOW),
    Field("seconds", "Flip Back After", USUAL, 0.0, 600.0, 1.0, " s"),
])(None)


def _usual(source) -> tuple[str, float]:
    flt = find_filter(source, "hang")
    s = flt.settings if flt is not None else {}
    how = str(s.get("how", "upside_down"))
    return (how if how in NAMES else "upside_down"), float(s.get("seconds", USUAL))


def hanging(source) -> bool:
    flt = find_filter(source, "hang")
    return flt is not None and flt.enabled


def hang(api, sources, how: str | None = None, seconds: float | None = None) -> dict:
    """Flip each source (or sprig placement) for seconds (None: its usual time; 0: until let go)."""
    if not sources:
        raise ApiError("not_allowed", "That sprig isn't placed in any bloom yet.")
    done, secs, chosen = [], 0.0, ""
    first = alike(api.col, sources, "hang")
    for source in sources:
        usual_how, usual_secs = _usual(source)
        now = how or _usual(first[source.id])[0]  # both canvases of a sprig flip the same way
        chosen = chosen or now
        secs = usual_secs if seconds is None else max(0.0, float(seconds))
        until = time.time() + secs if secs > 0 else 0  # so one saved hanging doesn't hang on after a restart
        way = {"how": how, "how_now": ""} if how else {"how_now": now if now != usual_how else ""}  # its How stays
        filter_on(api, source, "hang", "Flip", {**way, "until": until}, seconds=secs, commit=False)
        done.append(source.name)
    api.host.commit("filters")  # once for them all: a sprig's sources flip together
    return {"hanging": done, "how": chosen, "seconds": secs or None}


def let_go(api, sources) -> dict:
    was = []
    for source in sources:
        flt = find_filter(source, "hang")
        if flt is not None:
            flt.settings = {**flt.settings, "until": 0}  # switched on by hand later, it hangs until switched off
        if filter_off(api, source, "hang"):
            was.append(source.name)
    return {"hanging": [], "was": was}


def _placed_in(col, sprig):
    """The sources that place this sprig in blooms (every shape)."""
    ids = {s.id for s in col.shapes(sprig)} | {sprig.id}
    out = []
    for source in col.sources:
        if source.kind != "scene":
            continue
        part = col.part_of(source)
        if source.settings.get("scene") in ids or (part is not None and part.id in ids):
            out.append(source)
    return out


def _targets(api, data):
    """The items named ("in" a bloom or sprig), else the sprig or source everywhere it shows."""
    if data.get("in") is not None:
        return place_targets(api, data, "sprig" if data.get("sprig") is not None else "source")
    if data.get("sprig") is not None:
        return _placed_in(api.col, api._sprig(data))
    if data.get("source") is not None:
        return [api._source(data, "source")]
    raise ApiError("bad_request", "Give sprig or source.")


def _how(data) -> str | None:
    value = data.get("how")
    if value is None:
        return None
    if value not in NAMES:
        raise ApiError("bad_request", "how must be sideways, upside_down or both.")
    return str(value)


def _seconds(data) -> float | None:
    value = data.get("seconds")
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ApiError("bad_request", "seconds must be a number.")
    if not 0 <= value <= 600:
        raise ApiError("bad_request", "seconds must be 0 to 600.")
    return float(value)


def _start(api, data):
    return hang(api, having(api, data, _targets(api, data), "hang"), _how(data), _seconds(data))


def _toggle(api, data):
    sources = _targets(api, data)
    if any(hanging(s) for s in sources):
        return let_go(api, sources)
    return hang(api, sources, _how(data), 0)


_WHERE = {"sprig": "?name or id", "source": "?name or id (instead of sprig)",
          "in": "?a bloom or sprig: only the one in there (without it: everywhere it shows)"}
register_action("hang.start", "Flip a sprig (every place it's shown) or one thing in a bloom sideways or upside down "
                "for a while (no seconds: its usual time; 0: until hang.stop).",
                {**_WHERE, "how": "?sideways, upside_down or both (no how: its usual)", "seconds": "?how long",
                 "added": "?true: only where it has a Flip filter already"},
                _start)
register_action("hang.stop", "Flip a hanging sprig or source back.", dict(_WHERE),
                lambda api, data: let_go(api, _targets(api, data)))
register_action("hang.toggle", "Flip a sprig or source until toggled again, or flip it back if it's hanging.",
                {**_WHERE, "how": "?sideways, upside_down or both"}, _toggle)


# Hotkeys and right-click ------------------------------------------------------------------------------

CAPTURES = ("camera", "display_capture", "window_capture", "game_capture")
SOUNDS = ("audio_input", "audio_output", "app_audio")


def _hotkeys(collection):
    """Flip sideways and Hang upside down keys for each sprig placed in a bloom, and for each capture in each
    bloom or sprig (and anything else hung there once): those flip only that one."""
    out = []
    for part in collection.parts():
        if _placed_in(collection, part):
            out += [(f"hang:sprig:{part.id}:sideways", tr("Flip {name} sideways", name=part.name)),
                    (f"hang:sprig:{part.id}:upside_down", tr("Flip {name} upside down", name=part.name))]
    kinds = {s.id: s for s in collection.sources}
    for scene in collection.scenes:
        for item in scene.items:
            source = kinds.get(item.source)
            if source is None or not (source.kind in CAPTURES or any(e.kind == "hang" for e in item.effects)):
                continue
            place = Place(scene, item, source)
            out += [(f"hang:item:{place.id}:sideways", tr("Flip {name} sideways", name=place.name)),
                    (f"hang:item:{place.id}:upside_down", tr("Flip {name} upside down", name=place.name))]
    return out


def _run_hotkey(api, hid):
    _, what, rest = hid.split(":", 2)
    ref, _, how = rest.rpartition(":")
    how = how if how in NAMES else None
    if what == "sprig":
        sprig = next((p for p in api.col.parts() if p.id == ref), None)
        if sprig is None:
            return tr("That sprig is gone.")
        sources = _placed_in(api.col, sprig)
        showing = on_air_sources(api.col)
        if not any(s.id in showing for s in sources):  # flipping what isn't on air does nothing you'd see
            return not_here(sprig.name)
        hang(api, sources, how)
        return None
    place = target_by_id(api.col, ref)
    if place is None:
        return tr("That's gone.")
    showing = place_on_air(api.col, place) if isinstance(place, Place) else place.id in on_air_sources(api.col)
    if not showing:
        return not_here(place.name)
    hang(api, [place], how)
    return None


register_hotkeys(_hotkeys, _run_hotkey)


def _menu(api, place, add):
    """Right-click on something in a bloom or sprig: flip that one only."""
    if place is None or place.kind in SOUNDS:
        return
    if hanging(place):
        add("Flip Back", lambda: let_go(api, [place]))
        return
    add("Flip Sideways", lambda: hang(api, [place], "sideways"))
    add("Flip Upside Down", lambda: hang(api, [place], "upside_down"))


register_place_menu(_menu)
