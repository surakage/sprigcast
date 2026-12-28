"""A color: solid, or fading into another (user 2026-12-28: the Gradient plugin is part of Color now).

Settings: color ("#RRGGBB" or "#RRGGBBAA"), width, height, and fill: "solid" (the usual), "straight" (fades along
`angle`, 0 to 360) or "round" (from the middle out). A gradient starts at `color` and ends at `end_color`, through
`middle_color` when it has one."""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from sprigcast.core.source import Source, register


def parse_color(text: str) -> tuple[int, int, int, int]:
    text = text.strip().lstrip("#")
    if len(text) == 6:
        text += "ff"
    if len(text) != 8:
        raise ValueError(f"color must be #RRGGBB or #RRGGBBAA, got {text!r}")
    return tuple(int(text[i : i + 2], 16) for i in range(0, 8, 2))  # type: ignore[return-value]


MOST_PIXELS = 16384
LONG_SIDE = 256  # a gradient's longer side: the graphics card stretches it smoothly to the size shown
FILLS = (("solid", "Solid"), ("straight", "Straight"), ("round", "Round"))
START, END, ANGLE = "#3fcf8e", "#1d2a55", 90  # what a gradient uses where a setting is missing or isn't a color
LOOKS = {  # ready-made gradients (A-Z)
    "Canopy": {"fill": "straight", "color": "#3fcf8e", "middle_color": "", "end_color": "#1d2a55", "angle": 90},
    "Dusk": {"fill": "straight", "color": "#b388ff", "middle_color": "", "end_color": "#0c1512", "angle": 90},
    "Fade": {"fill": "straight", "color": "#00000000", "middle_color": "", "end_color": "#000000cc", "angle": 90},
    "Ocean": {"fill": "straight", "color": "#4cc9f0", "middle_color": "", "end_color": "#1d2a55", "angle": 45},
    "Spotlight": {"fill": "round", "color": "#ffd23f", "middle_color": "#ff8c42", "end_color": "#1a0f2e"},
    "Sunset": {"fill": "straight", "color": "#ffd23f", "middle_color": "#ff5fa2", "end_color": "#3a1d6b", "angle": 90},
}


def is_gradient(settings: dict[str, Any]) -> bool:
    return settings.get("fill") in ("straight", "round")


def from_gradient(settings: dict[str, Any]) -> dict[str, Any]:
    """The settings of a Gradient plugin's source as Color's own: the same picture."""
    out = {k: v for k, v in settings.items() if k not in ("shape", "start_color")}
    out["fill"] = "round" if settings.get("shape") == "round" else "straight"
    out["color"] = settings.get("start_color", START)
    for key, usual in (("middle_color", ""), ("end_color", END), ("angle", ANGLE), ("width", 1920), ("height", 1080)):
        out.setdefault(key, usual)
    return out


def _color(text: Any, usual: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
    try:
        return parse_color(str(text))
    except ValueError:  # a saved color that isn't one
        return usual


def gradient_size(settings: dict[str, Any]) -> tuple[int, int]:
    try:
        w, h = int(settings.get("width", 1920)), int(settings.get("height", 1080))
    except (TypeError, ValueError, OverflowError):
        return 1920, 1080
    return max(1, min(MOST_PIXELS, w)), max(1, min(MOST_PIXELS, h))


def gradient_picture(settings: dict[str, Any]) -> np.ndarray:
    """The gradient as a small RGBA picture in the shape of width x height."""
    w, h = gradient_size(settings)
    tw = max(2, round(LONG_SIDE * w / max(w, h)))
    th = max(2, round(LONG_SIDE * h / max(w, h)))
    # where each pixel's middle sits in the full-size picture, measured from its middle
    x = ((np.arange(tw, dtype=np.float32) + 0.5) / tw - 0.5) * w
    y = (((np.arange(th, dtype=np.float32) + 0.5) / th - 0.5) * h)[:, None]
    if settings.get("fill") == "round":
        t = np.hypot(x, y) / (math.hypot(w, h) / 2)
    else:
        try:
            angle = math.radians(float(settings.get("angle", ANGLE)))
        except (TypeError, ValueError):
            angle = math.pi / 2
        dx, dy = math.cos(angle), math.sin(angle)
        reach = abs(w * dx) + abs(h * dy)  # corner to corner along the angle: the colors meet the corners
        t = (x * dx + y * dy) / max(1e-6, reach) + 0.5
    t = np.clip(t, 0.0, 1.0)[..., None]
    start = np.array(_color(settings.get("color"), parse_color(START)), dtype=np.float32)
    end = np.array(_color(settings.get("end_color"), parse_color(END)), dtype=np.float32)
    middle = str(settings.get("middle_color", "") or "").strip()
    if middle:
        mid = np.array(_color(middle, tuple((start + end) / 2)), dtype=np.float32)
        out = np.where(t < 0.5, start + (mid - start) * (t * 2), mid + (end - mid) * (t * 2 - 1))
    else:
        out = start + (end - start) * t
    return np.ascontiguousarray(np.round(out).astype(np.uint8))


@register("color")
class ColorSource(Source):
    stretched = True  # its picture is a few pixels shown at `size` (render/engine.py tells the engine)

    def __init__(self, source_id: str, settings: dict[str, Any]):
        super().__init__(source_id, settings)
        self._dirty = True

    @staticmethod
    def check_settings(col, settings: dict[str, Any]) -> dict[str, Any]:
        """What an app may set (control/native.py): colors that read as one, a fill it has, a size that is one."""
        for key in ("color", "middle_color", "end_color"):
            if key not in settings or (key == "middle_color" and settings[key] == ""):  # "": no middle color
                continue
            if not isinstance(settings[key], str):
                raise ValueError(f"color's {key} must be text like #RRGGBB or #RRGGBBAA")
            try:
                parse_color(settings[key])
            except ValueError:
                raise ValueError(f"color's {key} must be #RRGGBB or #RRGGBBAA") from None
        if settings.get("fill", "solid") not in dict(FILLS):
            raise ValueError("color's fill must be solid, straight or round")
        angle = settings.get("angle", 0)
        if isinstance(angle, bool) or not isinstance(angle, (int, float)) or not 0 <= angle <= 360:
            raise ValueError("color's angle must be a number from 0 to 360")
        for key in ("width", "height"):
            value = settings.get(key, 1)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not 1 <= value <= MOST_PIXELS:
                raise ValueError(f"color's {key} must be a number from 1 to {MOST_PIXELS}")
        return settings

    def update(self, settings: dict[str, Any]) -> None:
        changed = settings != self.settings or not is_gradient(settings)
        super().update(settings)
        self._dirty = self._dirty or changed  # (a gradient isn't worked out again for the same settings)

    @property
    def size(self) -> tuple[int, int]:
        if is_gradient(self.settings):
            return gradient_size(self.settings)
        try:
            return int(self.settings.get("width", 1920)), int(self.settings.get("height", 1080))
        except (TypeError, ValueError, OverflowError):  # a saved size that isn't one: the usual size
            return 1920, 1080

    def video_frame(self) -> np.ndarray | None:
        if not self._dirty:
            return None
        self._dirty = False
        if is_gradient(self.settings):
            return gradient_picture(self.settings)
        # One colour needs no more than a few pixels: the compositor stretches the texture over the
        # source's size (crop and position work in fractions of it). A full-size texture cost 8 MB of
        # RAM in the graphics driver for every 1080p background.
        frame = np.empty((2, 2, 4), dtype=np.uint8)
        try:
            frame[:] = parse_color(str(self.settings.get("color", "#000000")))
        except ValueError:  # a saved color that isn't one draws black, not an error on every change
            frame[:] = (0, 0, 0, 255)
        return frame
