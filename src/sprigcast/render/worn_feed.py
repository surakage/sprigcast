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
HOLD_S = 0.05  # how far back a camera with something on is shown: by then the faces in that picture are known
HOLD_EVERY = 0.5  # how often the engine is asked again to hold it back (each ask lasts a second and a half)


def list_id(camera: str, owner: str) -> str:
    """The engine source a drawing is kept as."""
    return f"worn/{camera}/{owner}"


class WornFeed:
    """The engine's render loop calls tick() once each time round, after the faces are in."""

    def __init__(self):
        self.layers: dict[str, tuple[tuple[int, int], tuple[tuple[str, int, int], ...]]] = {}
        # camera -> (its size, its drawings (engine source, width, height), lowest first)
        self._asked: dict[str, float] = {}  # camera -> when the engine was last asked to hold it back
        self._drew: dict[str, tuple] = {}  # engine source -> (the drawing it's from, the picture it was drawn for)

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
        held: dict[str, float] = {}
        for one in on:
            # (only with something on last time round: a filter that's off must not keep the webcam late)
            if one.camera in self.layers and one.camera in shown and one.camera not in still and one.camera not in held:
                at = self._hold(native, one.camera, now)
                if at is not None:
                    held[one.camera] = at
        worn._SHOWN.clear()
        worn._SHOWN.update(held)
        for one in on:
            size = sizes.get(one.camera)
            if one.camera not in shown or not size or min(size) < 2:
                continue
            name = list_id(one.camera, one.owner)
            before = self.layers.get(one.camera)
            old = next((entry for entry in before[1] if entry[0] == name), None) if before is not None else None
            if one.camera in still:  # a frozen camera keeps what it had on, as it was
                entry = old
            elif old is not None and held.get(one.camera) and self._drew.get(name) == (one.draw, held[one.camera], tuple(size)):
                entry = old  # the same picture as last time round: what was drawn for it still stands
                faces.want(WANT_S, detail=True, rate=worn._LOOKS.get(one.camera))
            else:
                entry = self._draw(one, name, native, size, found.get(one.camera) or [], now)
                self._drew[name] = (one.draw, held.get(one.camera), tuple(size))
            if entry is not None:
                layers[one.camera] = (tuple(size), (*layers.get(one.camera, (None, ()))[1], entry))
        if keep:
            layers = {**self.layers, **layers}
        self.layers = layers
        if len(self._drew) > len(layers):
            on_now = self.ids()
            self._drew = {name: drew for name, drew in self._drew.items() if name in on_now}
        return bool(layers)

    def _hold(self, native, camera: str, now: float) -> float | None:
        """When the picture this camera shows next was taken, with the engine asked to hold it back HOLD_S; None when the
        engine can't, or hasn't begun."""
        behind = getattr(native, "behind", None)
        if behind is None:
            return None
        if not 0 <= now - self._asked.get(camera, float("-inf")) < HOLD_EVERY:
            self._asked[camera] = now
            behind(camera, HOLD_S)
        return native.shown_at(camera)

    @staticmethod
    def _draw(one: worn.Worn, name: str, native, size, found: list, now: float):
        try:
            picture = one.draw(found, int(size[0]), int(size[1]), now)
            if picture is None:
                return None
            faces.want(WANT_S, detail=True, rate=worn._LOOKS.get(one.camera))
            native.draw_list(name, picture)
            return name, picture.width, picture.height
        except Exception:  # a plugin's mistake: its drawing goes, the camera stays
            log.exception("%s failed drawing on the camera, so it's taken off", one.owner)
            worn.drop(one)
            return None
