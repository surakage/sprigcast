"""Glides: a Sprout's Move, Grow or Turn step (user 2026-12-29: "a list of actions that move an overlay, resize or just
create a whole experience").

What it moves is put at its new spot at once and the engine draws the trip there, as the Glide filter does, but with a
look of its own (core/filters.py "look_move"), so the streamer's own Glide on it is never touched. Every shape it's
placed in moves. Sprouts keeps where it was and brings it back the same way. All on the window's thread."""

from __future__ import annotations

import math
from typing import Any

SPOTS = ("stay", "by", "center", "left", "right", "top", "bottom", "top_left", "top_right", "bottom_left",
         "bottom_right", "off_left", "off_right", "off_top", "off_bottom", "at", "home")
EDGE = 0.02  # how far from the canvas's edge a spot sits, as a share of its short side
SETTLE_S = 0.4  # back this fast when a Sprout is stopped
_HOW: dict[str, tuple[float, str]] = {}  # place id -> (seconds, easing) of its newest glide: it goes back the same way


def places(api, step: dict[str, Any]) -> list:
    """Each place the picked sprig sits: in the bloom or sprig named, else wherever it's on air."""
    from sprigcast.effects import move

    where = {step["on_kind"]: step["on"]}
    if step["in"]:
        where["in"] = step["in"]
    return move._named_places(api, where)


def spot(item) -> list:
    """Where it is, as it's kept: [x, y, scale, scale_y, rotation]."""
    return [round(float(item.x), 3), round(float(item.y), 3), round(float(item.scale), 5),
            None if item.scale_y is None else round(float(item.scale_y), 5), round(float(item.rotation), 3)]


def _box(item, size) -> tuple[float, float, float, float] | None:
    quad = item.quad(size) if size else None
    if not quad:
        return None
    xs, ys = [p[0] for p in quad], [p[1] for p in quad]
    return min(xs), min(ys), max(xs), max(ys)


def target(api, place, step: dict[str, Any], home: list | None = None) -> list:
    """Where this step sends it. home: where it was before the Sprout first moved it."""
    now = spot(place.item)
    if step["where"] == "home":
        return list(home or now)
    canvas = next(c for c in api.col.canvases if c.id == place.scene.canvas)
    size = api._size_of(place.item, dict(getattr(api.host, "source_sizes", dict)() or {}))
    before = _box(place.item, size)
    item = place.item.model_copy(deep=True)
    grow = max(0.01, float(step["size"]) / 100)
    item.scale = max(0.01, min(100.0, item.scale * grow))
    if item.scale_y is not None:
        item.scale_y = max(0.01, min(100.0, item.scale_y * grow))
    item.rotation += float(step["turn"])
    box = _box(item, size)
    where = step["where"]
    if box is not None and before is not None:
        # grown and turned about its own middle first, then moved
        item.x += (before[0] + before[2] - box[0] - box[2]) / 2
        item.y += (before[1] + before[3] - box[1] - box[3]) / 2
        left, top, right, bottom = _box(item, size)
        edge = EDGE * min(canvas.width, canvas.height)
        if where in ("left", "top_left", "bottom_left"):
            item.x += edge - left
        elif where in ("right", "top_right", "bottom_right"):
            item.x += canvas.width - edge - right
        elif where in ("center", "top", "bottom"):
            item.x += canvas.width / 2 - (left + right) / 2
        elif where == "off_left":
            item.x -= right
        elif where == "off_right":
            item.x += canvas.width - left
        elif where == "at":  # its middle on a spot picked on the canvas, as a share of it: right on every shape
            item.x += canvas.width * float(step["x"]) / 100 - (left + right) / 2
            item.y += canvas.height * float(step["y"]) / 100 - (top + bottom) / 2
        if where in ("top", "top_left", "top_right"):
            item.y += edge - top
        elif where in ("bottom", "bottom_left", "bottom_right"):
            item.y += canvas.height - edge - bottom
        elif where in ("center", "left", "right"):
            item.y += canvas.height / 2 - (top + bottom) / 2
        elif where == "off_top":
            item.y -= bottom
        elif where == "off_bottom":
            item.y += canvas.height - top
    elif where not in ("stay", "by"):
        from sprigcast.chat_actions import ActionError

        raise ActionError("its size isn't known yet: show it once first")
    if where == "by":
        item.x += float(step["x"])
        item.y += float(step["y"])
    return spot(item)


def go(api, place, to: list, seconds: float, easing: str, save: bool) -> None:
    """Send it there. save: it stays there (kept with the garden, and a step to undo)."""
    from sprigcast import quick_looks
    from sprigcast.effects.move import _corners

    item = place.item
    size = api._size_of(item, dict(getattr(api.host, "source_sizes", dict)() or {}))
    was, turned = _corners(item, size), item.rotation
    item.x, item.y, item.scale, item.scale_y, item.rotation = to
    now = _corners(item, size)
    if seconds > 0 and was and now and now[2] > 0:
        trip = [was[0] - now[0], was[1] - now[1], was[2] / now[2], math.radians(turned - item.rotation)]
        quick_looks._put_on(api, [place.id], "look_move", seconds, next(quick_looks._runs),
                            {"from": trip, "easing": easing})
    elif not save:
        quick_looks._commit(api)
    if save:
        api.host.commit("items")


def back(api, place_id: str, to: list, seconds: float | None = None) -> None:
    from sprigcast.plugin_hooks import target_by_id

    place = target_by_id(api.col, place_id)
    if place is not None:
        usual, easing = _HOW.get(place_id, (0.0, "smooth"))
        go(api, place, to, usual if seconds is None else min(usual, seconds), easing, save=False)


def read(api, place_id: str) -> list | None:
    from sprigcast.plugin_hooks import target_by_id

    place = target_by_id(api.col, place_id)
    return spot(place.item) if place is not None else None


def show(api, data: dict[str, Any], on: bool, how: str, direction: str, seconds: float) -> None:
    """Show or hide an item with a fade, slide or swipe of its own this once; its own transition is put back after."""
    from sprigcast.core.scene import LeafTransition
    from sprigcast.quick_looks import _commit, _later

    _holder, items = api._items(data)
    kind = "show_transition" if on else "hide_transition"
    once = LeafTransition(kind=how, direction=direction, duration_ms=int(seconds * 1000))
    own = [(item, getattr(item, kind)) for item in items]
    for item in items:
        setattr(item, kind, once)
    api.run("item.show" if on else "item.hide", data)

    def after() -> None:
        try:
            _holder, now = api._items(data)
        except Exception:  # noqa: BLE001 (gone since)
            return
        for item, (_old, was) in zip(now, own):
            if getattr(item, kind) == once:
                setattr(item, kind, was)
        _commit(api)

    _later(seconds + 0.3, after)
