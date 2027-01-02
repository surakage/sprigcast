"""Faces on the live canvas, handed from the engine's face finder to whatever needs them (user 2026-12-23: "face
tracking if a webcam is available if not let them place it where ever", for Acorn Toss's memes).

Nothing runs unless something asked: a reader calls want(seconds) while it needs faces (a meme on screen), and the
engine's finder looks at the camera only while wanted() is true, then publish()es what it found. Readers take
latest(): the faces seen less than `max_age` seconds ago, or [] (no webcam, nobody in view, or the finder isn't
there), and then do without (Acorn Toss falls back to where the viewer tapped).

A face is a dict, every number 0 to 1 of the canvas (x across, y down):
    {"box": (x, y, w, h), "eyes": ((x, y), (x, y)), "nose": (x, y), "mouth": (x, y), "score": 0..1}
"eyes" are left then right as seen on the canvas.

The engine's finder (render/native_faces.py) also hands over, and these are kept when they make sense: "top" (the top
of the face), "chin", "ears" (points as above), "roll", "yaw", "pitch" (degrees), "size", "mouth_open", "eye_open"
(0 to 1, one for each eye), "mesh" (the 468 face mesh points, x, y and z, while want(detail=True) asks), "skin" (how light the cheeks are, 0 to 1, for colours that show on any skin), "id" (the
same face keeps it), "time", "source", "canvas", "leaf" (the camera leaf's four corners) and "local" (the same face on
the camera's own picture, for core/drawn.py's drawing on faces). Critter Faces (store/critter_faces.py) follows the face with them.
"""

from __future__ import annotations

import threading
import time
from typing import Any

_LOCK = threading.Lock()
_WANT: dict[str, Any] = {"until": 0.0, "detail": 0.0, "rate": None}
CALM, QUICK = 10, 30  # looks a second: enough for stickers, and what paint needs to keep up with a head
RATE = CALM  # (render/native_faces.py reads it)
DETAIL = False  # (render/native_faces.py reads it) the 468-point face mesh too, while a face filter asks for it
_CANVASES: dict[Any, dict[str, Any]] = {}  # canvas id (None: an engine that names none) -> its faces, when, its shape
STALE_S = 2.0  # a canvas not published for this long is gone (its bloom went, or it was turned off)
MOST = 8  # faces kept from one look
MESH_POINTS = 468


def want(seconds: float, now: float | None = None, detail: bool = False, rate: int | None = None) -> None:
    """Keep the finder looking for at least `seconds` more; detail: with the 468-point face mesh ("mesh") for that
    long too, and three times as often (Critter Faces' face paint), or `rate` times a second where that is enough."""
    global DETAIL, RATE
    now = time.monotonic() if now is None else now
    with _LOCK:
        _WANT["until"] = max(_WANT["until"], now + max(0.0, seconds))
        if detail:
            _WANT["detail"] = max(_WANT["detail"], now + max(0.0, seconds))
            _WANT["rate"] = rate
        DETAIL = now < _WANT["detail"]
        RATE = _rate()


def _rate() -> int:
    if not DETAIL:
        return CALM
    return max(1, min(QUICK, _WANT["rate"])) if _WANT["rate"] else QUICK


def wanted(now: float | None = None) -> bool:
    """For the engine: whether anyone needs faces now (if not, it doesn't look)."""
    global DETAIL, RATE
    now = time.monotonic() if now is None else now
    with _LOCK:
        DETAIL = now < _WANT["detail"]
        RATE = _rate()
        return now < _WANT["until"]


def publish(faces: list[dict], now: float | None = None, canvas: str | None = None, tall: bool = False,
            order: int = 0) -> None:
    """For the engine: the faces it just found on a live canvas (an empty list: it looked and saw none). canvas: that
    canvas's id, once for each live canvas and the main one first, since a camera sits and is cropped differently on
    each (Dew, 0.7 test build 4: a face filter floated off the face on the vertical canvas); tall: that canvas is
    taller than wide; order: its place among the live canvases (0: the main one), which a canvas turned off and on
    again keeps. A canvas the engine stops publishing is dropped."""
    now = time.monotonic() if now is None else now
    kept = [f for f in (_clean(f) for f in faces[:MOST]) if f is not None]
    with _LOCK:
        for gone in [c for c, seen in _CANVASES.items() if c != canvas and now - seen["at"] > STALE_S]:
            del _CANVASES[gone]
        _CANVASES.setdefault(canvas, {}).update(faces=kept, at=now, tall=bool(tall), order=int(order))


def latest(max_age: float = 0.5, now: float | None = None, canvas: str | None = None,
           tall: bool | None = None) -> list[dict]:
    """The faces seen less than max_age seconds ago. canvas: on that canvas; tall: on the first canvas of that shape
    (True: taller than wide) that shows a face; neither: on the first canvas that shows a face, the main one first."""
    now = time.monotonic() if now is None else now
    with _LOCK:
        if canvas is not None:
            seen = _CANVASES.get(canvas)
            return list(seen["faces"]) if seen and now - seen["at"] <= max_age else []
        for seen in sorted(_CANVASES.values(), key=lambda seen: seen["order"]):
            if seen["faces"] and now - seen["at"] <= max_age and tall in (None, seen["tall"]):
                return list(seen["faces"])
        return []


def nearest(x: float, y: float, reach: float = 0.25, now: float | None = None) -> dict | None:
    """The face whose middle is nearest (x, y), if one is within `reach` (a share of the canvas)."""
    best, far = None, reach
    for face in latest(now=now):
        bx, by, bw, bh = face["box"]
        d = ((bx + bw / 2 - x) ** 2 + (by + bh / 2 - y) ** 2) ** 0.5
        if d <= far + max(bw, bh) / 2:
            best, far = face, d - max(bw, bh) / 2
    return best


def forget() -> None:
    with _LOCK:
        _WANT.update(until=0.0, detail=0.0, rate=None)
        _CANVASES.clear()


def _point(p) -> tuple[float, float] | None:
    try:
        x, y = float(p[0]), float(p[1])
    except (TypeError, ValueError, IndexError):
        return None
    return (x, y) if -0.5 <= x <= 1.5 and -0.5 <= y <= 1.5 else None


def _corner(p) -> tuple[float, float] | None:
    """A corner of the camera's leaf, which may hang well off the canvas."""
    try:
        x, y = float(p[0]), float(p[1])
    except (TypeError, ValueError, IndexError):
        return None
    return (x, y) if abs(x) <= 50 and abs(y) <= 50 else None


def _clean(face: dict) -> dict | None:
    try:
        x, y, w, h = (float(v) for v in face["box"])
    except (KeyError, TypeError, ValueError):
        return None
    if not (0 < w <= 1.5 and 0 < h <= 1.5):
        return None
    eyes = [_point(p) for p in (face.get("eyes") or ())][:2]
    out = {"box": (x, y, w, h), "score": float(face.get("score", 1.0))}
    if len(eyes) == 2 and all(eyes):
        out["eyes"] = tuple(sorted(eyes))
    for part in ("nose", "mouth", "top", "chin"):
        if (p := _point(face.get(part))) is not None:
            out[part] = p
    ears = [_point(p) for p in (face.get("ears") or ())][:2]
    if len(ears) == 2 and all(ears):
        out["ears"] = tuple(ears)
    for key, low, high in _NUMBERS:
        try:
            v = float(face[key])
        except (KeyError, TypeError, ValueError):
            continue
        if low <= v <= high:
            out[key] = v
    try:
        eo = tuple(min(1.0, max(0.0, float(v))) for v in face["eye_open"])[:2]
        if len(eo) == 2:
            out["eye_open"] = eo
    except (KeyError, TypeError, ValueError):
        pass
    mesh = face.get("mesh")
    if isinstance(mesh, (list, tuple)) and len(mesh) == MESH_POINTS:
        try:
            out["mesh"] = [(float(p[0]), float(p[1]), float(p[2]) if len(p) > 2 else 0.0) for p in mesh]
        except (TypeError, ValueError, IndexError):
            pass
    if isinstance(face.get("local"), dict):
        out["local"] = face["local"]
    leaf = [_corner(p) for p in (face.get("leaf") or ())]
    if len(leaf) == 4 and all(leaf):
        out["leaf"] = tuple(leaf)
    for key in ("id", "source", "canvas"):
        if face.get(key) is not None:
            out[key] = face[key]
    return out


_NUMBERS = (("roll", -180.0, 180.0), ("yaw", -90.0, 90.0), ("pitch", -90.0, 90.0), ("size", 0.0, 2.0),
            ("mouth_open", 0.0, 1.0), ("skin", 0.0, 1.0), ("time", float("-inf"), float("inf")))
