"""Faces on the live canvas, handed from the engine's face finder to whatever needs them (user 2026-12-23: "face
tracking if a webcam is available if not let them place it where ever", for Acorn Toss's memes).

Nothing runs unless something asked: a reader calls want(seconds) while it needs faces (a meme on screen), and the
engine's finder looks at the camera only while wanted() is true, then publish()es what it found. Readers take
latest(): the faces seen less than `max_age` seconds ago, or [] (no webcam, nobody in view, or the finder isn't
there), and then do without (Acorn Toss falls back to where the viewer tapped).

A face is a dict, every number 0 to 1 of the canvas (x across, y down):
    {"box": (x, y, w, h), "eyes": ((x, y), (x, y)), "nose": (x, y), "mouth": (x, y), "score": 0..1}
"eyes" are left then right as seen on the canvas.
"""

from __future__ import annotations

import threading
import time
from typing import Any

_LOCK = threading.Lock()
_WANT = {"until": 0.0}
_SEEN: dict[str, Any] = {"faces": [], "at": float("-inf")}
MOST = 8  # faces kept from one look


def want(seconds: float, now: float | None = None) -> None:
    """Keep the finder looking for at least `seconds` more."""
    now = time.monotonic() if now is None else now
    with _LOCK:
        _WANT["until"] = max(_WANT["until"], now + max(0.0, seconds))


def wanted(now: float | None = None) -> bool:
    """For the engine: whether anyone needs faces now (if not, it doesn't look)."""
    now = time.monotonic() if now is None else now
    with _LOCK:
        return now < _WANT["until"]


def publish(faces: list[dict], now: float | None = None) -> None:
    """For the engine: the faces it just found on the live canvas (an empty list: it looked and saw none)."""
    now = time.monotonic() if now is None else now
    kept = [f for f in (_clean(f) for f in faces[:MOST]) if f is not None]
    with _LOCK:
        _SEEN.update(faces=kept, at=now)


def latest(max_age: float = 0.5, now: float | None = None) -> list[dict]:
    now = time.monotonic() if now is None else now
    with _LOCK:
        return list(_SEEN["faces"]) if now - _SEEN["at"] <= max_age else []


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
        _WANT["until"] = 0.0
        _SEEN.update(faces=[], at=float("-inf"))


def _point(p) -> tuple[float, float] | None:
    try:
        x, y = float(p[0]), float(p[1])
    except (TypeError, ValueError, IndexError):
        return None
    return (x, y) if -0.5 <= x <= 1.5 and -0.5 <= y <= 1.5 else None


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
    for part in ("nose", "mouth"):
        if (p := _point(face.get(part))) is not None:
            out[part] = p
    return out
