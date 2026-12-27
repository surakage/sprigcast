"""What plugins draw on a camera's own picture (core/worn.py), handed to the native engine.

A camera with something on it is drawn as a small sprig of its own, at the camera's size: the camera, then the drawings.
The leaf then shows that sprig in the camera's place, so its crop, place and filters work on both together
(render/native_snapshot.py build's `worn`). Background and the keys stay on the camera underneath: a hat isn't cut away
with the room.
"""

from __future__ import annotations

import logging

from sprigcast.core import faces, worn

log = logging.getLogger(__name__)

WANT_S = 1.5  # how long each ask for faces lasts


def list_id(camera: str, owner: str) -> str:
    """The engine source a drawing is kept as."""
    return f"worn/{camera}/{owner}"


class WornFeed:
    """The engine's render loop calls tick() once each time round, after the faces are in."""

    def __init__(self):
        self.layers: dict[str, tuple[tuple[int, int], tuple[tuple[str, int, int], ...]]] = {}
        # camera -> (its size, its drawings (engine source, width, height), lowest first)

    def ids(self) -> set[str]:
        return {name for _size, lists in self.layers.values() for name, _w, _h in lists}

    def tick(self, native, sizes: dict, shown, still, found: dict, now: float, keep: bool = False) -> bool:
        """native: the engine's NativeCanvases; sizes: source id -> its size; shown: the cameras drawn and awake;
        still: sources that are frozen; found: camera -> its faces (render/native_faces.py on_camera); keep: a
        transition runs, whose pieces were laid out with what is on now, so nothing goes until it's over.
        True when something is on."""
        on = worn.all_on()
        if not on and not self.layers:
            return False
        layers: dict[str, tuple[tuple[int, int], tuple]] = {}
        for one in on:
            size = sizes.get(one.camera)
            if one.camera not in shown or not size or min(size) < 2:
                continue
            name = list_id(one.camera, one.owner)
            before = self.layers.get(one.camera)
            old = next((entry for entry in before[1] if entry[0] == name), None) if before is not None else None
            if one.camera in still:  # a frozen camera keeps what it had on, as it was
                entry = old
            else:
                entry = self._draw(one, name, native, size, found.get(one.camera) or [], now)
            if entry is not None:
                layers[one.camera] = (tuple(size), (*layers.get(one.camera, (None, ()))[1], entry))
        if keep:
            layers = {**self.layers, **layers}
        self.layers = layers
        return bool(layers)

    @staticmethod
    def _draw(one: worn.Worn, name: str, native, size, found: list, now: float):
        try:
            picture = one.draw(found, int(size[0]), int(size[1]), now)
            if picture is None:
                return None
            faces.want(WANT_S, detail=True)
            native.draw_list(name, picture)
            return name, picture.width, picture.height
        except Exception:  # a plugin's mistake: its drawing goes, the camera stays
            log.exception("%s failed drawing on the camera, so it's taken off", one.owner)
            worn.drop(one)
            return None
