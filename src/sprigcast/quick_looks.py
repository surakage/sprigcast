"""Quick looks: put a look on one leaf or sprig for a few seconds, then it comes off by itself (0.7, Sprouts).

    {"do": "look.flash", "source": "Game", "in": "Gameplay", "seconds": 3}
    {"do": "look.shake", "source": "Facecam", "seconds": 1, "strength": "strong"}
    {"do": "look.blur", "sprig": "Gameplay", "seconds": 10, "size": 16}
    {"do": "look.tint", "source": "Facecam", "seconds": 10, "color": "#ff4040", "strength": 80}
    {"do": "look.stop", "source": "Facecam"}          (every look on it; "look": "blur" for just that one)

"in" names a bloom or sprig: only the one in there. Without it, everywhere that source or sprig shows.

Each is a filter kind of its own (core/filters.py LOOK_KINDS), so the streamer's own Mist or Tone is never touched. It
is taken off again when its time is up, and "until" in it means one saved or undone back half way never sticks. The
engine times a flash and a shake itself, so they stay smooth and end on time while the window is busy.

Softer Flashes ("soft", on unless told otherwise): 0.3 s to fade in, 80% white at most, 1 s to fade out. Off, the
fade is quicker and the white is full. Either way one flash plays at a time over everything on every canvas, and two
never start within FLASH_APART_S of each other: a flash asked for sooner waits its turn. This only covers this look,
not a video or web page that flashes by itself, so nothing here may be called safe for anyone.

Everything runs on the window's thread, as every Control API action does.
"""

from __future__ import annotations

import itertools
import logging
import time

from sprigcast.core.filters import LOOK_KINDS

log = logging.getLogger(__name__)

SOFT = {"level": 0.8, "fade_in": 0.3, "fade_out": 1.0}
FULL = {"level": 1.0, "fade_in": 0.1, "fade_out": 0.5}
FLASH_APART_S = 1.0
FLASH_LONGEST_S = 10.0
FLASHES_WAITING = 5  # more than this is refused ("busy"), so whoever asked can give the points back
SHAKES = {"light": 0.01, "medium": 0.02, "strong": 0.04}  # how far, as a share of the short side
NAMES = {"flash": "look_flash", "shake": "look_shake", "blur": "look_blur", "tint": "look_tint"}
OFF_AFTER_S = 0.1  # taken off this long after the engine has ended it

# Each play's own number. The engines time a flash by (source, run), so no two plays may ever share one: from the
# clock, so one saved by an earlier SprigCast isn't used again either.
_runs = itertools.count(int(time.time()) % 1_000_000_000)
_newest: dict[tuple[str, str], int] = {}  # (target id, filter kind) -> the run on it now
_flashes: list[tuple[int, float, float, str]] = []  # (run, starts, ends, target id): the one playing and those waiting
_clock = time.monotonic


def _later(seconds: float, run) -> None:
    from PySide6.QtCore import QTimer

    QTimer.singleShot(max(0, int(seconds * 1000)), run)


def _commit(api) -> None:
    """To the engine only: a look a viewer started isn't saved and is no step to undo."""
    quiet = getattr(api.host, "commit_quiet", None)
    if quiet is not None:
        quiet()
    else:
        api.host.commit("filters")


def _put_on(api, target_ids: list[str], kind: str, seconds: float, run: int, settings: dict) -> None:
    from sprigcast.core.scene import Filter, new_filter_id
    from sprigcast.plugin_hooks import find_filter, target_by_id

    on = False
    for target_id in target_ids:
        target = target_by_id(api.col, target_id)
        if target is None:
            continue  # taken out of the bloom while its flash waited
        flt = find_filter(target, kind)
        if flt is None:
            flt = Filter(id=new_filter_id(), kind=kind, name=LOOK_KINDS[kind])
            target.filters.append(flt)
        flt.settings = {**settings, "seconds": seconds, "run": run, "until": time.time() + seconds + OFF_AFTER_S}
        flt.enabled = True
        _newest[(target_id, kind)] = run
        on = True
    if not on:
        return
    _commit(api)
    _later(seconds + OFF_AFTER_S, lambda: _take_off(api, target_ids, kind, run))


def _take_off(api, target_ids: list[str], kind: str, run: int | None = None) -> list[str]:
    """The look off these targets. With a run, only where that play is still the newest."""
    from sprigcast.plugin_hooks import target_by_id

    off = []
    for target_id in target_ids:
        if run is not None and _newest.get((target_id, kind)) != run:
            continue  # started again since: that one takes itself off
        _newest.pop((target_id, kind), None)
        target = target_by_id(api.col, target_id)  # (the collection may be another copy now)
        if target is None:
            continue
        left = [f for f in target.filters if f.kind != kind]
        if len(left) != len(target.filters):
            target.filters[:] = left
            off.append(target.name)
    if off:
        _commit(api)
    return off


def _flash(api, target_ids: list[str], seconds: float, soft: bool) -> float:
    """Start a flash, or line it up behind the ones before it. Returns the seconds until it starts."""
    from sprigcast.control.native import ApiError

    now = _clock()
    _flashes[:] = [f for f in _flashes if f[2] > now or f[1] + FLASH_APART_S > now]
    if sum(1 for f in _flashes if f[1] > now) >= FLASHES_WAITING:
        raise ApiError("busy", "Too many flashes are waiting already.")
    starts = max([now, *(max(f[2], f[1] + FLASH_APART_S) for f in _flashes)])
    run = next(_runs)
    _flashes.append((run, starts, starts + seconds, "\n".join(target_ids)))
    settings = dict(SOFT if soft else FULL)

    def go() -> None:
        if any(f[0] == run for f in _flashes):  # not stopped while it waited
            _put_on(api, target_ids, "look_flash", seconds, run, settings)

    if starts <= now:
        go()
    else:
        _later(starts - now, go)
    return starts - now


def _drop_flashes(target_ids: list[str]) -> bool:
    """Waiting flashes on exactly these targets don't play. The one playing keeps its place in the line: what follows
    still starts at least FLASH_APART_S after it began."""
    now = _clock()
    name = "\n".join(target_ids)
    kept = [f for f in _flashes if f[3] != name or f[1] <= now]
    dropped = len(kept) != len(_flashes)
    _flashes[:] = kept
    return dropped


# The Control API ------------------------------------------------------------------------------------------------


def _targets(api, data) -> list:
    from sprigcast.control.native import ApiError
    from sprigcast.plugin_hooks import place_targets

    if data.get("in") is not None:
        return place_targets(api, data, "sprig" if data.get("sprig") is not None else "source")
    if data.get("sprig") is not None:
        col, sprig = api.col, api._sprig(data)
        ids = {s.id for s in col.shapes(sprig)} | {sprig.id}
        found = [s for s in col.sources if s.kind == "scene"
                 and (s.settings.get("scene") in ids or getattr(col.part_of(s), "id", None) in ids)]
        if not found:
            raise ApiError("not_allowed", "That sprig isn't placed in any bloom yet.")
        return found
    if data.get("source") is not None:
        return [api._source(data, "source")]
    raise ApiError("bad_request", "Give sprig or source.")


def _number(data, key: str, usual: float, low: float, high: float) -> float:
    from sprigcast.control.native import ApiError

    value = data.get(key)
    if value is None:
        return usual
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not low <= value <= high:
        raise ApiError("bad_request", f"{key} must be {low:g} to {high:g}.")
    return float(value)


def _started(targets, look: str, seconds: float, starts_in: float = 0.0) -> dict:
    return {"look": look, "on": [t.name for t in targets], "seconds": seconds, "startsIn": round(starts_in, 2)}


def _flash_action(api, data):
    from sprigcast.control.native import ApiError

    soft = data.get("soft", True)
    if not isinstance(soft, bool):
        raise ApiError("bad_request", "soft must be true or false.")
    seconds = _number(data, "seconds", 3.0, 0.5, FLASH_LONGEST_S)
    targets = _targets(api, data)
    return _started(targets, "flash", seconds, _flash(api, [t.id for t in targets], seconds, soft))


def _plain(api, data, look: str, usual_seconds: float, settings: dict) -> dict:
    seconds = _number(data, "seconds", usual_seconds, 0.5, 600.0)
    targets = _targets(api, data)
    _put_on(api, [t.id for t in targets], NAMES[look], seconds, next(_runs), settings)
    return _started(targets, look, seconds)


def _shake_action(api, data):
    from sprigcast.control.native import ApiError

    strength = data.get("strength", "medium")
    if not isinstance(strength, str) or strength not in SHAKES:
        raise ApiError("bad_request", "strength must be light, medium or strong.")
    return _plain(api, data, "shake", 1.0, {"size": SHAKES[strength]})


def _tint_action(api, data):
    import re

    from sprigcast.control.native import ApiError

    color = data.get("color", "#ff4040")
    if not isinstance(color, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
        raise ApiError("bad_request", 'color must look like "#ff4040".')
    return _plain(api, data, "tint", 10.0, {"color": color, "strength": _number(data, "strength", 100, 0, 100) / 100})


def _stop_action(api, data):
    from sprigcast.control.native import ApiError

    look = data.get("look")
    if look is not None and (not isinstance(look, str) or look not in NAMES):
        raise ApiError("bad_request", "look must be flash, shake, blur or tint.")
    ids = [t.id for t in _targets(api, data)]
    stopped = []
    for name in [look] if look else NAMES:
        waiting = name == "flash" and _drop_flashes(ids)
        if _take_off(api, ids, NAMES[name]) or waiting:
            stopped.append(name)
    return {"stopped": stopped}


def register_actions() -> None:
    """The Control API's look.* (main_window calls it once at start-up)."""
    from sprigcast.control.native import register_action

    where = {"source": "?name or id", "sprig": "?name or id (instead of source)",
             "in": "?a bloom or sprig: only the one in there (without it: everywhere it shows)"}
    register_action("look.flash", "Brighten something to white for a moment, then fade back. One at a time over "
                    "everything: one asked for too soon waits (startsIn).",
                    {**where, "seconds": "?0.5 to 10 (3)", "soft": "?true (default): slower fades, 80% white at most"},
                    _flash_action)
    register_action("look.shake", "Shake something for a moment.",
                    {**where, "seconds": "?0.5 to 600 (1)", "strength": "?light, medium (default) or strong"},
                    _shake_action)
    register_action("look.blur", "Blur something for a while.",
                    {**where, "seconds": "?0.5 to 600 (10)", "size": "?1 to 64 pixels (16)"},
                    lambda api, data: _plain(api, data, "blur", 10.0, {"size": _number(data, "size", 16.0, 1.0, 64.0)}))
    register_action("look.tint", "Color something for a while.",
                    {**where, "seconds": "?0.5 to 600 (10)", "color": "?like #ff4040", "strength": "?0 to 100 (100)"},
                    _tint_action)
    register_action("look.stop", "Take these looks off early.",
                    {**where, "look": "?flash, shake, blur or tint (without it: all four)"}, _stop_action)
