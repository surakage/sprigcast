"""Gradient: a background that fades from one color to another, straight across at any angle or out from the middle.

Add Gradient (+ → Plugins → Gradient). Pick the Start color and End color, and a Middle color if you want
three (leave it empty for two). Straight fades along the Angle (0 = left to right, 90 = top to bottom);
Round fades out from the middle. A color ending in two more digits is see-through by that much (#00000000 is
fully clear), so a gradient can fade a picture out toward an edge.

It's light: the picture is a small one stretched to the size you set, made again only when a setting changes.

A SprigCast store plugin: add it from Tools → Plugin store.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from sprigcast.core.source import Source, register
from sprigcast.sources.color import MOST_PIXELS, parse_color

PLUGIN = {"id": "gradient", "name": "Gradient", "version": 70, "adds": "Source",
          "works_with": "Works on its own",
          "about": "A background that fades between two or three colors, straight at any angle or round.",
          "new": "The same version number as every 0.7 plugin; its own picture-tile window stays as it is."}

KIND = "gradient"
LONG_SIDE = 256  # the picture's longer side: the graphics card stretches it smoothly to the size shown
SHAPES = (("round", "Round"), ("straight", "Straight"))


def _color(text: Any, usual: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
    try:
        return parse_color(str(text))
    except ValueError:  # a saved color that isn't one
        return usual


def _size(settings: dict[str, Any]) -> tuple[int, int]:
    try:
        w, h = int(settings.get("width", 1920)), int(settings.get("height", 1080))
    except (TypeError, ValueError, OverflowError):
        return 1920, 1080
    return max(1, min(MOST_PIXELS, w)), max(1, min(MOST_PIXELS, h))


def picture(settings: dict[str, Any]) -> np.ndarray:
    """The gradient as a small RGBA picture in the shape of width x height."""
    w, h = _size(settings)
    tw = max(2, round(LONG_SIDE * w / max(w, h)))
    th = max(2, round(LONG_SIDE * h / max(w, h)))
    # where each pixel's middle sits in the full-size picture, measured from its middle
    x = ((np.arange(tw, dtype=np.float32) + 0.5) / tw - 0.5) * w
    y = (((np.arange(th, dtype=np.float32) + 0.5) / th - 0.5) * h)[:, None]
    if settings.get("shape") == "round":
        t = np.hypot(x, y) / (math.hypot(w, h) / 2)
    else:
        try:
            angle = math.radians(float(settings.get("angle", 90)))
        except (TypeError, ValueError):
            angle = math.pi / 2
        dx, dy = math.cos(angle), math.sin(angle)
        reach = abs(w * dx) + abs(h * dy)  # corner to corner along the angle: the colors meet the corners
        t = (x * dx + y * dy) / max(1e-6, reach) + 0.5
    t = np.clip(t, 0.0, 1.0)[..., None]
    start = np.array(_color(settings.get("start_color"), (63, 207, 142, 255)), dtype=np.float32)
    end = np.array(_color(settings.get("end_color"), (29, 42, 85, 255)), dtype=np.float32)
    middle = str(settings.get("middle_color", "") or "").strip()
    if middle:
        mid = np.array(_color(middle, tuple((start + end) / 2)), dtype=np.float32)
        out = np.where(t < 0.5, start + (mid - start) * (t * 2), mid + (end - mid) * (t * 2 - 1))
    else:
        out = start + (end - start) * t
    return np.ascontiguousarray(np.round(out).astype(np.uint8))


@register(KIND)
class GradientSource(Source):
    label = "Gradient"
    defaults = {"shape": "straight", "start_color": "#3fcf8e", "middle_color": "", "end_color": "#1d2a55", "angle": 90,
                "width": 1920, "height": 1080}
    choices = {"shape": SHAPES}
    placeholders = {"middle_color": "None"}
    ranges = {"angle": (0, 360, 1, "°")}
    preview = True  # the pop-up shows it live as it is set
    fills_canvas = True  # a new one starts the size of the canvas
    looks = {  # ready-made ones to start from (A-Z)
        "Canopy": {"shape": "straight", "start_color": "#3fcf8e", "middle_color": "", "end_color": "#1d2a55", "angle": 90},
        "Dusk": {"shape": "straight", "start_color": "#b388ff", "middle_color": "", "end_color": "#0c1512", "angle": 90},
        "Fade": {"shape": "straight", "start_color": "#00000000", "middle_color": "", "end_color": "#000000cc",
                 "angle": 90},
        "Ocean": {"shape": "straight", "start_color": "#4cc9f0", "middle_color": "", "end_color": "#1d2a55", "angle": 45},
        "Spotlight": {"shape": "round", "start_color": "#ffd23f", "middle_color": "#ff8c42", "end_color": "#1a0f2e"},
        "Sunset": {"shape": "straight", "start_color": "#ffd23f", "middle_color": "#ff5fa2", "end_color": "#3a1d6b",
                   "angle": 90},
    }
    # (user 2026-12-05 "all plugins need a v1 makeover") titled cards on Settings, units beside the boxes
    cards = (
        ("Gradient", ("shape", "angle")),
        ("Colors", ("start_color", "middle_color", "end_color")),
        ("Size", ("width", "height")),
    )
    units = {"width": "px", "height": "px"}
    shows_when = {"angle": ("shape", ("straight",))}
    stretched = True  # its picture is a small one shown at `size` (render/engine.py tells the engine)

    def __init__(self, source_id: str, settings: dict[str, Any]):
        super().__init__(source_id, settings)
        self._dirty = True

    def update(self, settings: dict[str, Any]) -> None:
        changed = settings != self.settings
        super().update(settings)
        self._dirty = self._dirty or changed

    @property
    def size(self) -> tuple[int, int]:
        return _size(self.settings)

    def video_frame(self) -> np.ndarray | None:
        if not self._dirty:
            return None
        self._dirty = False
        return picture(self.settings)
