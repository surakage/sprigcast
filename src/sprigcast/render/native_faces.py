"""The engine's face finder (native/core/src/face_finder.h) handed to core/faces.py, for Acorn Toss's memes and the
Face Filters plugin.

Nothing runs unless a reader asked: while faces.wanted() is true, FaceFeed.tick (called by the render loop) tells
the engine which cameras to look at and which blooms are going out, every half second, and hands each look's
faces to faces.publish(). The engine looks only at those cameras, only where a live bloom draws them, at most
`RATE` times a second, and stops on its own a second and a half after the last ask.

Each face carries what core/faces.py promises (box, eyes, nose, mouth, score; 0 to 1 of the canvas) and more:
"top" (top of the head), "chin", "ears", "roll", "yaw", "pitch" (degrees), "size", "mouth_open", "eye_open"
(0 to 1), "id" (the same face keeps it), "speed" (canvas shares a second), "time" (when the frame was drawn, on
time.monotonic()), "source" (the camera), "canvas" (the canvas it shows on), and "local": the same points in the
camera leaf's own picture (after its crop and flip, before it's turned or placed), for filters that belong to the
camera. With detail asked for, "mesh" is the 468 face mesh points (x, y, z) on the canvas, and under "local" in
the leaf's own picture. "skin" is the cheeks' brightness, 0 to 1.

A camera shown on two live canvases (horizontal and vertical) is looked at on each, and each canvas gets its own
faces: faces.publish(faces, canvas=<canvas id>) once a canvas when faces.py takes `canvas`, otherwise the first live
canvas that shows a face (the main one first).

A camera with something on it (core/worn.py: Critter Faces) is looked at wherever it's drawn, on air or not: in the
bloom being edited, an open sprig or a projector too (user 2027-01-02: "it should work for whatever bloom the sprig is
set to"). Such a view is only looked at while no live canvas shows that camera, so no camera is looked at twice, and its
faces go to the camera's own drawing alone, never to faces.publish().

The engine functions are looked up by name, so an older engine without them simply finds no faces.
SPRIGCAST_NO_FACES=1 turns the finder off (for testers).
"""

from __future__ import annotations

import ctypes
import inspect
import logging
import math
import os
import time

from sprigcast import sprigcore

log = logging.getLogger(__name__)

RATE = 10           # looks a second (Peony: 10 is enough for the memes; Marigold: 10 on weak PCs is fine)
MOST = 2            # faces a camera (Marigold: up to 2, a guest or two people on one camera)
ASK_EVERY = 0.5     # how often the engine is told again which cameras and blooms
ASK_FOR = 1.5       # how long each ask lasts in the engine
MAX_AGE = 0.5       # a look older than this isn't handed on
MESH_POINTS = 468
LIVE_MOST = 16      # the scenes the engine looks in at once (sc_faces_live)
WORN_AFTER = 0.1    # a camera that gets something on is its own sprig from the engine's next frames

FACE_EARS, FACE_DETAIL = 1, 2


class Face(ctypes.Structure):
    """include/sprigcore.h sc_face."""

    _fields_ = [("id", ctypes.c_uint32), ("flags", ctypes.c_int), ("score", ctypes.c_float),
                ("box", ctypes.c_float * 4), ("eyes", ctypes.c_float * 4), ("nose", ctypes.c_float * 2),
                ("mouth", ctypes.c_float * 2), ("ears", ctypes.c_float * 4), ("top", ctypes.c_float * 2),
                ("chin", ctypes.c_float * 2), ("roll", ctypes.c_float), ("yaw", ctypes.c_float),
                ("pitch", ctypes.c_float), ("size", ctypes.c_float), ("mouth_open", ctypes.c_float),
                ("eye_open", ctypes.c_float * 2), ("speed", ctypes.c_float * 2), ("time", ctypes.c_double),
                ("skin", ctypes.c_float)]


class FacesStatus(ctypes.Structure):
    _fields_ = [("running", ctypes.c_int), ("ms", ctypes.c_float), ("looks_per_second", ctypes.c_float)]


_SIGS = {
    "sc_faces_want": (ctypes.c_int, [ctypes.c_uint64, ctypes.c_double, ctypes.c_int, ctypes.c_int, ctypes.c_int]),
    "sc_faces_live": (ctypes.c_int, [ctypes.POINTER(ctypes.c_uint64), ctypes.c_int]),
    "sc_faces_look": (ctypes.c_int, [ctypes.c_uint64, ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                     ctypes.c_double, ctypes.c_int, ctypes.POINTER(Face), ctypes.c_int]),
    "sc_faces_get": (ctypes.c_int, [ctypes.c_uint64, ctypes.c_uint64, ctypes.c_double, ctypes.POINTER(Face),
                                    ctypes.c_int, ctypes.POINTER(ctypes.c_double)]),
    "sc_faces_where": (ctypes.c_int, [ctypes.c_uint64, ctypes.c_uint64, ctypes.POINTER(ctypes.c_uint64),
                                      ctypes.POINTER(ctypes.c_float)]),
    "sc_faces_sources": (ctypes.c_int, [ctypes.c_double, ctypes.POINTER(ctypes.c_uint64),
                                        ctypes.POINTER(ctypes.c_uint64), ctypes.c_int]),
    "sc_faces_mesh": (ctypes.c_int, [ctypes.c_uint64, ctypes.c_uint64, ctypes.c_int, ctypes.POINTER(ctypes.c_float),
                                     ctypes.c_int]),
    "sc_faces_info": (ctypes.c_int, [ctypes.POINTER(FacesStatus)]),
    "sc_faces_clock": (ctypes.c_double, []),
    "sc_faces_stop": (ctypes.c_int, []),
}
_typed: dict[int, bool] = {}


def library(lib=None):
    """The engine with the face finder (its calls typed), or None. SPRIGCAST_NO_FACES=1 turns it off (testers)."""
    if os.environ.get("SPRIGCAST_NO_FACES", "").strip() not in ("", "0"):
        return None
    if lib is None:
        lib = sprigcore._lib() or sprigcore._gl_lib()
    if lib is None or not all(hasattr(lib, name) for name in _SIGS):
        return None
    if id(lib) not in _typed:
        for name, (restype, argtypes) in _SIGS.items():
            fn = getattr(lib, name)
            fn.restype, fn.argtypes = restype, argtypes
        if hasattr(lib, "sc_faces_room"):
            lib.sc_faces_room.restype, lib.sc_faces_room.argtypes = ctypes.c_float, [ctypes.c_uint64]
        _typed[id(lib)] = True
    return lib


def _pairs(values) -> list[tuple[float, float]]:
    return [(float(values[i]), float(values[i + 1])) for i in range(0, len(values), 2)]


def as_dict(face: Face) -> dict:
    """One sc_face as Python, in the leaf's own picture."""
    box = tuple(float(v) for v in face.box)
    return {"id": int(face.id), "score": float(face.score), "box": box, "eyes": tuple(_pairs(face.eyes)),
            "nose": _pairs(face.nose)[0], "mouth": _pairs(face.mouth)[0], "ears": tuple(_pairs(face.ears)),
            "ears_seen": bool(face.flags & FACE_EARS), "detail": bool(face.flags & FACE_DETAIL),
            "top": _pairs(face.top)[0], "chin": _pairs(face.chin)[0], "roll": float(face.roll),
            "yaw": float(face.yaw), "pitch": float(face.pitch), "size": float(face.size),
            "mouth_open": float(face.mouth_open), "eye_open": (float(face.eye_open[0]), float(face.eye_open[1])),
            "speed": (float(face.speed[0]), float(face.speed[1])), "time": float(face.time),
            "skin": float(face.skin)}


def look(rgba, detail: bool = False, source: int = 1, at: float | None = None, lib=None) -> list[dict]:
    """Looks at an RGBA picture (height x width x 4 uint8, rows packed) now, on this thread: the faces in it, best
    first, 0 to 1 of it. A source keeps its faces followed and smoothed from one call to the next."""
    lib = library(lib)
    if lib is None:
        return []
    h, w = rgba.shape[:2]
    out = (Face * 8)()
    n = lib.sc_faces_look(source, rgba.ctypes.data, w, h, rgba.strides[0], time.monotonic() if at is None else at,
                          1 if detail else 0, out, 8)
    return [as_dict(out[i]) for i in range(max(0, n))]


def status(lib=None) -> dict | None:
    lib = library(lib)
    if lib is None:
        return None
    info = FacesStatus()
    if lib.sc_faces_info(ctypes.byref(info)) != 0:
        return None
    return {"running": bool(info.running), "ms": float(info.ms), "per_second": float(info.looks_per_second)}


def _through(corners, x: float, y: float) -> tuple[float, float]:
    """A point of the leaf's picture (x, y 0 to 1) on the canvas, through the leaf's corners there."""
    (ax, ay), (bx, by), (cx, cy), (dx, dy) = corners
    return ((1 - x) * (1 - y) * ax + x * (1 - y) * bx + (1 - x) * y * cx + x * y * dx,
            (1 - x) * (1 - y) * ay + x * (1 - y) * by + (1 - x) * y * cy + x * y * dy)


WHOLE = ((0.0, 0.0), (1.0, 0.0), (0.0, 1.0), (1.0, 1.0))  # a leaf's corners when it is all there is


def on_canvas(face: dict, corners) -> dict:
    """The face placed on the canvas through its leaf's corners (top left, top right, bottom left, bottom right),
    keeping the leaf's own values under "local" and the corners under "leaf"."""
    to = lambda p: _through(corners, p[0], p[1])
    x, y, w, h = face["box"]
    pts = [to((x, y)), to((x + w, y)), to((x, y + h)), to((x + w, y + h))]
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    eyes = sorted(to(p) for p in face["eyes"])
    (lx, ly), (rx, ry) = eyes
    across = math.hypot(corners[1][0] - corners[0][0], corners[1][1] - corners[0][1])
    out = dict(face)
    out.update(box=(min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)), eyes=tuple(eyes),
               nose=to(face["nose"]), mouth=to(face["mouth"]), ears=tuple(sorted(to(p) for p in face["ears"])),
               top=to(face["top"]), chin=to(face["chin"]), roll=math.degrees(math.atan2(ry - ly, rx - lx)),
               size=face["size"] * across,
               speed=(face["speed"][0] * across, face["speed"][1] * across), local=face,
               leaf=tuple((float(cx), float(cy)) for cx, cy in corners))
    if face.get("mesh"):  # the mesh too (Marigold paints on it); z scales like x
        out["mesh"] = [(*to((p[0], p[1])), p[2] * across) for p in face["mesh"]]
    return out


class FaceFeed:
    """Hands the engine's faces to core/faces.py while something wants them (render/engine.py calls tick)."""

    def __init__(self, lib=None):
        self._lib = lib
        self._asked = float("-inf")
        self._asked_rate = 0
        self._cameras: dict[int, str] = {}   # engine id -> SprigCast source id
        self._canvases: dict[int, str] = {}  # live bloom's engine id -> canvas id
        self._views: dict[int, str] = {}  # views off air (engine id -> name) looked at for a camera with something on
        self._live_cameras: set[str] = set()  # the cameras a live canvas had looked at, at the newest collect()
        self._said = False
        self._said_views: tuple = ()
        self._served: set[int] = set()  # the views that had faces looked for, at the newest collect()
        self._faces = None  # core/faces.py, or False when this build has none
        self._buf = (Face * 8)()
        self._corners = (ctypes.c_float * 8)()
        self._mesh = (ctypes.c_float * (MESH_POINTS * 3))()
        self._pairs_src = (ctypes.c_uint64 * 32)()
        self._pairs_scene = (ctypes.c_uint64 * 32)()
        self._per_canvas = None  # whether faces.publish takes canvas= (one list for each canvas)
        self._says_tall = False  # ...and tall= (that canvas is taller than wide: a plugin's vertical twin reads it)
        self._tall: set[str] = set()  # the live canvases that are
        self._worn: set[int] = set()  # the sprigs of cameras with something on (render/worn_feed.py), engine ids...
        self._worn_since: dict[str, float] = {}  # ...since when each such camera has been one...
        self.on_camera: dict[str, list[dict]] = {}  # ...and the faces in each such camera's own whole picture

    def tick(self, collection, views=()) -> None:
        """views: the engine ids (names) of what else it draws now: blooms being edited, an open sprig, projectors."""
        faces = self._faces
        if faces is None:
            try:
                from sprigcast.core import faces
            except ImportError:  # no reader in this build: looked for once
                faces = False
            self._faces = faces
        if not faces or not faces.wanted():
            self.on_camera = {}
            return
        lib = library(self._lib)
        if lib is None:
            if not self._said:
                self._said = True
                log.info("faces: this engine has no face finder, so memes and face filters go without")
            return
        mono = time.monotonic()
        rate = int(getattr(faces, "RATE", RATE))
        if mono - self._asked >= ASK_EVERY or rate > self._asked_rate:  # (a head that starts to move: at once)
            self._asked, self._asked_rate = mono, rate
            self._ask(lib, collection, faces, views)
        by_canvas = self.collect(lib, mono, bool(getattr(faces, "DETAIL", False)))
        if self._per_canvas is None:
            try:
                takes = inspect.signature(faces.publish).parameters
                self._per_canvas, self._says_tall = "canvas" in takes, "tall" in takes
            except (TypeError, ValueError):
                self._per_canvas = False
        if self._per_canvas:
            for order, canvas_id in enumerate(self._canvases.values()):
                more = {"tall": canvas_id in self._tall, "order": order} if self._says_tall else {}
                faces.publish(by_canvas.get(canvas_id, []), now=mono, canvas=canvas_id, **more)
        else:  # a faces.py with one canvas: the first live one that shows a face (the main canvas first)
            first = next((by_canvas[c] for c in self._canvases.values() if by_canvas.get(c)), [])
            faces.publish(first, now=mono)

    def wear(self, parts: set[str], cameras, mono: float) -> None:
        """Which sprigs are cameras with something on, and which cameras (native_bridge worn_parts, WornFeed.layers)."""
        if parts or self._worn_since:
            self._worn = {sprigcore.key(name) for name in parts}
            self._worn_since = {camera: self._worn_since.get(camera, mono) for camera in cameras}

    def collect(self, lib, mono: float, detail: bool) -> dict[str, list[dict]]:
        """Each live canvas's faces (canvas id -> faces, best first), each placed through its own camera leaf."""
        n = lib.sc_faces_sources(MAX_AGE, self._pairs_src, self._pairs_scene, len(self._pairs_src))
        clock = lib.sc_faces_clock()
        when = ctypes.c_double()
        room = getattr(lib, "sc_faces_room", None)  # (an older engine can't say how light the room is)
        parent = ctypes.c_uint64()
        out: dict[str, list[dict]] = {}
        self.on_camera = {}
        self._served = {self._pairs_scene[k] for k in range(max(0, n)) if self._pairs_scene[k] in self._views
                        and self._cameras.get(self._pairs_src[k]) in self._worn_since}
        self._live_cameras = {self._cameras.get(self._pairs_src[k], "") for k in range(max(0, n))
                              if self._pairs_scene[k] in self._canvases}
        for k in range(max(0, n)):
            key, scene = self._pairs_src[k], self._pairs_scene[k]
            source_id, canvas_id = self._cameras.get(key), self._canvases.get(scene)
            view = canvas_id is None and scene in self._views
            if source_id is None or (canvas_id is None and not view):
                continue
            if view and source_id not in self._worn_since:
                continue  # (only what is worn on a camera follows it off air)
            got = lib.sc_faces_get(key, scene, MAX_AGE, self._buf, 8, ctypes.byref(when))
            if got <= 0:
                continue
            where = lib.sc_faces_where(key, scene, ctypes.byref(parent), self._corners)
            # With something on it the camera is looked at whole, in its own sprig (or straight on a canvas it fills).
            # A look from just before that was of its leaf as cropped: that one doesn't count.
            whole = source_id not in self.on_camera and source_id in self._worn_since and (
                parent.value in self._worn or mono - (clock - when.value) > self._worn_since[source_id] + WORN_AFTER)
            if (where != 2 or view) and not whole:
                continue  # its sprig hasn't been placed on the canvas yet
            corners = _pairs(self._corners)
            for i in range(got):
                face = as_dict(self._buf[i])
                face["time"] = mono - (clock - face["time"])
                if room is not None:
                    face["room"] = float(room(key))
                if detail:
                    m = lib.sc_faces_mesh(key, scene, i, self._mesh, MESH_POINTS * 3)
                    if m == MESH_POINTS * 3:
                        face["mesh"] = [tuple(self._mesh[j:j + 3]) for j in range(0, m, 3)]
                if whole:
                    own = on_canvas(face, WHOLE)
                    own.update(source=source_id, canvas=self._views[scene] if view else canvas_id)
                    self.on_camera.setdefault(source_id, []).append(own)
                    if where != 2 or view:
                        continue
                placed = on_canvas(face, corners)
                placed.update(source=source_id, canvas=canvas_id)
                out.setdefault(canvas_id, []).append(placed)
        for found in out.values():
            found.sort(key=lambda f: -f["score"])
        for found in self.on_camera.values():
            found.sort(key=lambda f: -f["score"])
        return out

    def _ask(self, lib, collection, faces, views=()) -> None:
        from sprigcast.render.native_bridge import canvas_key
        from sprigcast.sources.camera import is_capture_card

        self._canvases = {sprigcore.key(canvas_key(c.id)): c.id for c in collection.canvases if c.enabled}
        self._tall = {c.id for c in collection.canvases if c.enabled and c.height > c.width}
        off_air = sorted(set(self._worn_since) - self._live_cameras)
        self._views = {sprigcore.key(name): name for name in views} if off_air else {}
        if len(off_air) == 1 and self._served & self._views.keys():  # one camera in two views: one look serves both
            first = min(self._served & self._views.keys())
            self._views = {first: self._views[first]}
        scenes = [*self._canvases, *self._views][:LIVE_MOST]
        live = (ctypes.c_uint64 * max(1, len(scenes)))(*scenes)
        lib.sc_faces_live(live, len(scenes))
        if (said := tuple(off_air) if self._views else ()) != self._said_views:
            self._said_views = said
            if said:
                log.info("faces: %s not on air, so faces are looked for where it's drawn in the window", ", ".join(said))
        rate = int(getattr(faces, "RATE", RATE))
        most = MOST  # not faces.MOST: that is how many it keeps (8), and each face asked for costs a look
        detail = 1 if getattr(faces, "DETAIL", False) else 0
        self._cameras = {}
        for source in collection.sources:
            if source.kind != "camera" or is_capture_card(str(source.settings.get("name") or source.name)):
                continue
            key = sprigcore.key(source.id)
            self._cameras[key] = source.id
            lib.sc_faces_want(key, ASK_FOR, rate, most, detail)
