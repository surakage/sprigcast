"""Something drawn on a camera's own picture: Critter Faces' masks and hats (user 2026-12-27: the filter "covers the
overlay instead of truly being connected to the camera").

A plugin with no leaf of its own hands over a drawing for a camera, and the engine draws it onto that camera's picture
before the leaf's crop, place, shape and colour filters: it stays inside the camera's frame, sits under whatever is over
the camera, and is there wherever the camera shows, on every canvas, from one drawing.

    worn.put("critter_faces", camera_id, draw)     # again whenever the settings change: the newest replaces the last
    worn.take_off("critter_faces")

    def draw(faces, width, height, now):            # on the render thread, for each picture while the camera shows
        if not picked:
            return None                             # nothing on: costs nothing, and the camera isn't searched
        d = drawn.Drawn(width, height)              # the camera's own pixels, (0, 0) its top left, before any crop
        for face in faces:                          # as core/faces.py's, best first, 0 to 1 of the camera's picture,
            ...                                     # with "mesh"; empty until one is found
        return d                                    # (an empty one: on, but nothing to show yet)

The engine may hold that camera's picture back a moment, so that the faces in it are known by the time it shows:
shown(camera) is then when the picture being shown was taken (time.monotonic(), like a face's "time"), and a face drawn
where it is at that moment sits right on it however fast it moves. None: the newest picture shows. draw() is then called
once for each of the camera's pictures. looks(camera, n) says how many looks a second are enough for now.

A draw that fails is taken off, and logged. It is drawn by the native engine only (render/worn_feed.py), like the
faces themselves.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

Draw = Callable[[list, int, int, float], Any]

_LOCK = threading.Lock()


@dataclass(eq=False)
class Worn:
    owner: str
    camera: str
    draw: Draw


_WORN: dict[str, Worn] = {}
_SHOWN: dict[str, float] = {}  # camera -> when the picture it shows was taken (render/worn_feed.py)
_LOOKS: dict[str, int] = {}  # camera -> the looks a second its drawings asked for


def put(owner: str, camera: str, draw: Draw) -> None:
    """`owner`'s drawing on the camera with this source id, in place of the one it had. "" takes it off."""
    with _LOCK:
        if camera:
            _WORN[owner] = Worn(owner, camera, draw)
        else:
            _WORN.pop(owner, None)


def take_off(owner: str) -> None:
    with _LOCK:
        _WORN.pop(owner, None)


def drop(worn: Worn) -> None:
    """This one, unless its owner has put on another since (a draw that failed)."""
    with _LOCK:
        if _WORN.get(worn.owner) is worn:
            del _WORN[worn.owner]


def shown(camera: str) -> float | None:
    """When the picture this camera shows next was taken, while the engine holds its pictures back; else None."""
    return _SHOWN.get(camera)


def looks(camera: str, rate: int) -> None:
    """How many looks a second this camera's faces need for now."""
    _LOOKS[camera] = int(rate)


def all_on() -> list[Worn]:
    """Every drawing on, the first put on lowest."""
    if not _WORN:
        return []
    with _LOCK:
        return list(_WORN.values())
