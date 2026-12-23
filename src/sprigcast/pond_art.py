"""Pond Cast's fish pictures, painted by SprigCast itself (no picture files, no photos): a side view with a body
shaped for its kind, fins with rays, a back-to-belly colour fade, scales, a lateral line, a gill cover, an eye with a
glint and the markings of its species (spots, bars, a pink band, worm marks, a sunfish's ear, koi patches...).

User 2026-12-23: "use real world fishes as well along with the unique ones ... and get the real life look of the
fishes". Project rule: own art only, so every fish is drawn here from numbers, never copied from a photo.

A fish is a FORM (its outline and fins) + a palette (back, side, belly, fins) + markings. picture(fish_id, width)
gives a transparent QImage, nose to the left, made once per size and kept (the catch card and the leap reuse it).
It uses the fish's Blender render in store/assets/pond_cast/fish/<kind>.webp (the critters' cartoon paint, built
from these same numbers by tools/critter_art/models/fish3d.py), read only when that fish is shown; this painting
stands in for a fish with no render.
"""

from __future__ import annotations

import math
import random
from pathlib import Path
from typing import Any

RENDERS = Path(__file__).resolve().parent / "store" / "assets" / "pond_cast" / "fish"

# Each form: body depth (of its length), where it's deepest, how blunt the snout is (lower = pointier), the back's
# arch against the belly's, where the body ends and the tail starts, the peduncle's height, the tail (kind, height),
# the fins (dorsal parts, anal, adipose), the head's length, the eye, the mouth, barbels and scale size.
# Fins: (start, end, height, kind) on the length 0 (nose) .. 1 (tail tip); kind "spiny", "soft", "sail", "long".
FORMS: dict[str, dict[str, Any]] = {
    "bass": dict(depth=0.30, at=0.36, snout=0.62, arch=1.08, end=0.80, ped=0.09, tail=("square", 0.26),
                 dorsal=((0.30, 0.50, 0.15, "spiny"), (0.50, 0.68, 0.13, "soft")), anal=(0.56, 0.68, 0.10),
                 head=0.27, eye=(0.10, -0.035, 0.030), mouth=(0.16, 0.01), scales=0.022),
    "sunfish": dict(depth=0.50, at=0.40, snout=0.55, arch=1.05, end=0.80, ped=0.10, tail=("square", 0.30),
                    dorsal=((0.30, 0.48, 0.12, "spiny"), (0.48, 0.70, 0.15, "soft")), anal=(0.50, 0.70, 0.14),
                    head=0.28, eye=(0.11, -0.06, 0.036), mouth=(0.05, -0.02), ear=True, scales=0.024),
    "crappie": dict(depth=0.42, at=0.40, snout=0.55, arch=1.0, end=0.80, ped=0.09, tail=("fork", 0.30),
                    dorsal=((0.45, 0.72, 0.17, "spiny"),), anal=(0.44, 0.72, 0.17), head=0.28,
                    eye=(0.11, -0.04, 0.040), mouth=(0.10, -0.03), scales=0.020),
    "perch": dict(depth=0.27, at=0.38, snout=0.52, arch=1.15, end=0.80, ped=0.08, tail=("fork", 0.26),
                  dorsal=((0.27, 0.48, 0.15, "spiny"), (0.52, 0.68, 0.12, "soft")), anal=(0.58, 0.68, 0.10),
                  head=0.26, eye=(0.10, -0.04, 0.030), mouth=(0.07, 0.0), scales=0.018),
    "walleye": dict(depth=0.21, at=0.38, snout=0.45, arch=1.05, end=0.81, ped=0.07, tail=("fork", 0.24),
                    dorsal=((0.27, 0.47, 0.13, "spiny"), (0.52, 0.68, 0.11, "soft")), anal=(0.58, 0.69, 0.09),
                    head=0.25, eye=(0.10, -0.035, 0.032), mouth=(0.12, 0.005), glass=True, scales=0.016),
    "trout": dict(depth=0.23, at=0.42, snout=0.50, arch=1.05, end=0.82, ped=0.08, tail=("square", 0.25),
                  dorsal=((0.40, 0.54, 0.12, "soft"),), adipose=0.70, anal=(0.62, 0.72, 0.09), head=0.22,
                  eye=(0.08, -0.03, 0.026), mouth=(0.10, 0.0), scales=0.0),
    "salmon": dict(depth=0.24, at=0.42, snout=0.42, arch=1.1, end=0.82, ped=0.07, tail=("fork", 0.26),
                   dorsal=((0.40, 0.53, 0.12, "soft"),), adipose=0.70, anal=(0.62, 0.72, 0.09), head=0.22,
                   eye=(0.075, -0.03, 0.022), mouth=(0.11, 0.0), scales=0.0),
    "grayling": dict(depth=0.22, at=0.40, snout=0.42, arch=1.05, end=0.82, ped=0.07, tail=("fork", 0.25),
                     dorsal=((0.28, 0.58, 0.20, "sail"),), adipose=0.70, anal=(0.62, 0.71, 0.08), head=0.20,
                     eye=(0.065, -0.03, 0.028), mouth=(0.04, 0.01), scales=0.016),
    "pike": dict(depth=0.16, at=0.50, snout=0.30, arch=1.0, end=0.84, ped=0.07, tail=("fork", 0.22),
                 dorsal=((0.64, 0.78, 0.11, "soft"),), anal=(0.66, 0.79, 0.10), head=0.25,
                 eye=(0.11, -0.03, 0.022), mouth=(0.17, 0.01), duck=True, scales=0.0),
    "carp": dict(depth=0.31, at=0.40, snout=0.58, arch=1.18, end=0.81, ped=0.10, tail=("fork", 0.27),
                 dorsal=((0.34, 0.68, 0.11, "long"),), anal=(0.62, 0.70, 0.10), head=0.22,
                 eye=(0.08, -0.04, 0.024), mouth=(0.03, 0.0), barbels=1, scales=0.040),
    "goldfish": dict(depth=0.40, at=0.38, snout=0.60, arch=1.1, end=0.74, ped=0.10, tail=("flow", 0.42),
                     dorsal=((0.30, 0.60, 0.16, "long"),), anal=(0.58, 0.68, 0.14), head=0.22,
                     eye=(0.08, -0.05, 0.032), mouth=(0.02, 0.0), scales=0.032),
    "minnow": dict(depth=0.20, at=0.40, snout=0.55, arch=1.0, end=0.82, ped=0.08, tail=("fork", 0.24),
                   dorsal=((0.44, 0.56, 0.12, "soft"),), anal=(0.62, 0.71, 0.09), head=0.22,
                   eye=(0.08, -0.025, 0.034), mouth=(0.04, 0.0), scales=0.020),
    "shad": dict(depth=0.30, at=0.36, snout=0.50, arch=1.0, end=0.82, ped=0.07, tail=("deep", 0.32),
                 dorsal=((0.42, 0.54, 0.12, "soft"),), anal=(0.62, 0.76, 0.06), head=0.22,
                 eye=(0.07, -0.02, 0.032), mouth=(0.06, -0.02), scales=0.020),
    "catfish": dict(depth=0.19, at=0.30, snout=0.75, arch=0.95, end=0.83, ped=0.07, tail=("fork", 0.24),
                    dorsal=((0.27, 0.36, 0.14, "spiny"),), adipose=0.70, anal=(0.56, 0.80, 0.07), head=0.24,
                    eye=(0.07, -0.02, 0.016), mouth=(0.05, 0.03), barbels=4, flat=True, scales=0.0),
    "bullhead": dict(depth=0.21, at=0.30, snout=0.80, arch=0.95, end=0.84, ped=0.09, tail=("square", 0.22),
                     dorsal=((0.27, 0.36, 0.13, "spiny"),), adipose=0.72, anal=(0.58, 0.78, 0.07), head=0.24,
                     eye=(0.07, -0.02, 0.018), mouth=(0.05, 0.03), barbels=4, flat=True, scales=0.0),
    "eel": dict(depth=0.08, at=0.40, snout=0.55, arch=1.0, end=0.97, ped=0.03, tail=("eel", 0.06),
                dorsal=((0.35, 0.99, 0.035, "long"),), anal=(0.50, 0.99, 0.03), head=0.12,
                eye=(0.035, -0.01, 0.012), mouth=(0.035, 0.0), scales=0.0),
    "gar": dict(depth=0.11, at=0.55, snout=0.18, arch=1.0, end=0.86, ped=0.05, tail=("round", 0.14),
                dorsal=((0.74, 0.82, 0.08, "soft"),), anal=(0.73, 0.82, 0.08), head=0.25,
                eye=(0.20, -0.012, 0.014), mouth=(0.19, 0.0), beak=True, scales=0.022),
    "bowfin": dict(depth=0.22, at=0.35, snout=0.62, arch=1.0, end=0.84, ped=0.10, tail=("round", 0.22),
                   dorsal=((0.36, 0.82, 0.10, "long"),), anal=(0.70, 0.80, 0.08), head=0.22,
                   eye=(0.07, -0.02, 0.020), mouth=(0.07, 0.0), eyespot=True, scales=0.0),
    "burbot": dict(depth=0.15, at=0.30, snout=0.62, arch=1.0, end=0.88, ped=0.05, tail=("round", 0.14),
                   dorsal=((0.30, 0.42, 0.05, "soft"), (0.44, 0.86, 0.07, "long")), anal=(0.46, 0.86, 0.07),
                   head=0.20, eye=(0.06, -0.025, 0.016), mouth=(0.06, 0.01), barbels=1, scales=0.0),
    "sturgeon": dict(depth=0.15, at=0.34, snout=0.32, arch=1.0, end=0.80, ped=0.05, tail=("shark", 0.26),
                     dorsal=((0.66, 0.74, 0.11, "soft"),), anal=(0.66, 0.74, 0.08), head=0.22,
                     eye=(0.11, -0.03, 0.014), mouth=(0.10, 0.06), barbels=2, scutes=True, scales=0.0),
    "paddlefish": dict(depth=0.16, at=0.42, snout=0.70, arch=1.0, end=0.82, ped=0.05, tail=("shark", 0.28),
                       dorsal=((0.58, 0.68, 0.12, "soft"),), anal=(0.62, 0.71, 0.09), head=0.36,
                       eye=(0.29, -0.01, 0.012), mouth=(0.33, 0.02), paddle=True, scales=0.0),
    "tilapia": dict(depth=0.38, at=0.40, snout=0.55, arch=1.05, end=0.80, ped=0.11, tail=("square", 0.28),
                    dorsal=((0.26, 0.74, 0.13, "spiny"),), anal=(0.56, 0.74, 0.12), head=0.27,
                    eye=(0.10, -0.05, 0.030), mouth=(0.05, 0.0), scales=0.026),
    "drum": dict(depth=0.30, at=0.30, snout=0.70, arch=1.3, end=0.82, ped=0.09, tail=("round", 0.24),
                 dorsal=((0.28, 0.42, 0.14, "spiny"), (0.44, 0.74, 0.10, "soft")), anal=(0.62, 0.70, 0.10),
                 head=0.24, eye=(0.09, -0.04, 0.026), mouth=(0.05, 0.04), scales=0.026),
    "loach": dict(depth=0.12, at=0.40, snout=0.60, arch=1.0, end=0.86, ped=0.07, tail=("round", 0.14),
                  dorsal=((0.46, 0.58, 0.07, "soft"),), anal=(0.66, 0.74, 0.06), head=0.16,
                  eye=(0.05, -0.02, 0.016), mouth=(0.03, 0.02), barbels=3, scales=0.0),
    # sharks: a pointed snout, a tall first dorsal, the top tail lobe long, five gill slits, big pectorals
    "shark": dict(depth=0.20, at=0.34, snout=0.34, arch=1.15, end=0.78, ped=0.05, tail=("shark", 0.40),
                  dorsal=((0.34, 0.49, 0.22, "soft"), (0.70, 0.75, 0.06, "soft")), anal=(0.68, 0.73, 0.05),
                  head=0.24, eye=(0.085, -0.025, 0.013), mouth=(0.12, 0.05), slits=5, pec=1.6, scales=0.0),
    "hammerhead": dict(depth=0.18, at=0.34, snout=0.55, arch=1.15, end=0.78, ped=0.05, tail=("shark", 0.40),
                       dorsal=((0.33, 0.47, 0.26, "soft"), (0.70, 0.75, 0.06, "soft")), anal=(0.68, 0.73, 0.05),
                       head=0.22, eye=(0.03, -0.01, 0.012), mouth=(0.09, 0.05), slits=5, pec=1.5, hammer=True,
                       scales=0.0),
    "whaleshark": dict(depth=0.22, at=0.30, snout=0.92, arch=1.05, end=0.79, ped=0.05, tail=("shark", 0.42),
                       dorsal=((0.42, 0.55, 0.16, "soft"), (0.72, 0.76, 0.05, "soft")), anal=(0.70, 0.75, 0.05),
                       head=0.22, eye=(0.07, -0.005, 0.010), mouth=(0.05, 0.03), slits=5, pec=1.5, scales=0.0),
}


def _hex(text: str) -> tuple[int, int, int]:
    text = str(text).lstrip("#")
    return int(text[0:2], 16), int(text[2:4], 16), int(text[4:6], 16)


def _mix(a, b, t: float) -> tuple[int, int, int]:
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def spec_of(row: dict) -> dict[str, Any]:
    """The look of one fish row (pond_fish): a real fish's own form, palette and markings; one of ours made from its
    shape and colours, picked steadily by its id so it always looks the same."""
    if row.get("form"):
        back, side, belly, fins = (_hex(c) for c in row["palette"])
        return {"form": row["form"], "back": back, "side": side, "belly": belly, "fins": fins,
                "marks": row.get("marks", ""), "glow": row["rarity"] == "legendary"}
    pick = random.Random(row["id"])
    body, fin = _hex(row["body"]), _hex(row["fin"])
    form = {"fish": pick.choice(("bass", "perch", "trout", "carp", "minnow", "salmon", "crappie", "tilapia")),
            "round": pick.choice(("sunfish", "goldfish", "drum")),
            "long": pick.choice(("eel", "pike", "loach", "gar", "burbot"))}.get(row.get("shape"), "minnow")
    marks = []
    if row.get("color") == "koi":
        marks.append("koi:" + row["fin"])
    else:
        marks.append(pick.choice(("spots:{f}:0.5:1", "bars:{f}:6", "stripe:{f}", "speckle:{f}", "", "scaleshine")))
    if row["rarity"] in ("epic", "legendary"):
        marks.append("shimmer")
    return {"form": form, "back": _mix(body, (20, 24, 30), 0.35), "side": body, "belly": _mix(body, (250, 250, 240), 0.6),
            "fins": fin, "marks": ";".join(m.format(f=row["fin"]) for m in marks if m),
            "glow": row["rarity"] == "legendary"}


# Drawing ---------------------------------------------------------------------------------------------------------

def _half(f: dict, x: float) -> float:
    """The body's half-height at x (0 nose .. f["end"]), before the arch: a rounded snout (snout: 0.3 pointed
    like a gar's, 0.8 blunt like a catfish's), deepest at f["at"], easing down to the peduncle."""
    at, end, ped, depth = f["at"], f["end"], f["ped"], f["depth"]
    if x <= 0:
        return 0.0
    if x < at:
        t = x / at
        return depth / 2 * (1.0 - (1.0 - t) ** (1.6 + 1.6 * f["snout"])) ** (0.75 - 0.35 * f["snout"])
    t = min(1.0, (x - at) / (end - at))
    return (depth / 2 - ped / 2) * (0.5 + 0.5 * math.cos(t * math.pi)) ** 0.85 + ped / 2


def _outline(f: dict, n: int = 48) -> tuple[list[tuple[float, float]], list[tuple[float, float]]]:
    end = f["end"]
    xs = [end * (i / n) ** 1.15 for i in range(n + 1)]
    top = [(x, -_half(f, x) * f["arch"] * (0.6 if f.get("flat") and x < f["head"] else 1.0)) for x in xs]
    bottom = [(x, _half(f, x) * (2.0 - f["arch"]) ** 0.5) for x in xs]
    if f.get("duck"):  # a pike's flat bill
        top = [(x, y * (0.55 if x < 0.12 else 1.0)) for x, y in top]
    return top, bottom


def _y_at(points, x: float) -> float:
    for (x0, y0), (x1, y1) in zip(points, points[1:]):
        if x0 <= x <= x1:
            return y0 + (y1 - y0) * ((x - x0) / (x1 - x0 or 1))
    return points[-1][1]


def _smooth(path, points) -> None:
    from PySide6.QtCore import QPointF

    for (x0, y0), (x1, y1) in zip(points, points[1:]):
        path.quadTo(QPointF(x0, y0), QPointF((x0 + x1) / 2, (y0 + y1) / 2))
    path.lineTo(QPointF(*points[-1]))


def _tail(f: dict):
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QPainterPath

    end, ped = f["end"], f["ped"] / 2
    kind, high = f["tail"]
    high /= 2
    span = 1.0 - end
    path = QPainterPath(QPointF(end - 0.01, -ped))
    if kind == "fork":
        path.cubicTo(QPointF(end + span * 0.5, -ped * 1.4), QPointF(end + span * 0.8, -high), QPointF(1.0, -high))
        path.quadTo(QPointF(end + span * 0.6, -high * 0.3), QPointF(end + span * 0.45, 0))
        path.quadTo(QPointF(end + span * 0.6, high * 0.3), QPointF(1.0, high))
        path.cubicTo(QPointF(end + span * 0.8, high), QPointF(end + span * 0.5, ped * 1.4), QPointF(end - 0.01, ped))
    elif kind == "deep":
        path.cubicTo(QPointF(end + span * 0.4, -ped * 1.5), QPointF(end + span * 0.8, -high), QPointF(1.0, -high))
        path.quadTo(QPointF(end + span * 0.45, -high * 0.2), QPointF(end + span * 0.3, 0))
        path.quadTo(QPointF(end + span * 0.45, high * 0.2), QPointF(1.0, high))
        path.cubicTo(QPointF(end + span * 0.8, high), QPointF(end + span * 0.4, ped * 1.5), QPointF(end - 0.01, ped))
    elif kind == "round":
        path.cubicTo(QPointF(end + span * 0.5, -high * 1.1), QPointF(1.02, -high * 0.8), QPointF(1.0, 0))
        path.cubicTo(QPointF(1.02, high * 0.8), QPointF(end + span * 0.5, high * 1.1), QPointF(end - 0.01, ped))
    elif kind == "flow":  # a goldfish's long veil
        path.cubicTo(QPointF(end + span * 0.4, -high * 1.2), QPointF(1.0, -high * 1.3), QPointF(0.97, -high * 0.2))
        path.quadTo(QPointF(end + span * 0.55, 0), QPointF(1.0, high * 0.9))
        path.cubicTo(QPointF(1.0, high * 1.4), QPointF(end + span * 0.4, high * 1.2), QPointF(end - 0.01, ped))
    elif kind == "eel":
        path.quadTo(QPointF(1.0, -high), QPointF(1.0, 0))
        path.quadTo(QPointF(1.0, high), QPointF(end - 0.01, ped))
    elif kind == "shark":  # a sturgeon's or paddlefish's: the top lobe long
        path.cubicTo(QPointF(end + span * 0.5, -ped * 2), QPointF(end + span * 0.85, -high * 1.25), QPointF(1.0, -high * 1.3))
        path.quadTo(QPointF(end + span * 0.7, -high * 0.2), QPointF(end + span * 0.55, high * 0.55))
        path.quadTo(QPointF(end + span * 0.3, high * 0.6), QPointF(end - 0.01, ped))
    else:  # square, a touch convex
        path.cubicTo(QPointF(end + span * 0.5, -ped * 1.3), QPointF(end + span * 0.85, -high), QPointF(0.99, -high))
        path.quadTo(QPointF(1.0, 0), QPointF(0.99, high))
        path.cubicTo(QPointF(end + span * 0.85, high), QPointF(end + span * 0.5, ped * 1.3), QPointF(end - 0.01, ped))
    path.closeSubpath()
    return path


def _fin(edge, start: float, end: float, height: float, kind: str, up: bool):
    """A fin standing on the body's edge (top or bottom) from start to end, and its rays. Spiny fins dip between
    their spines; soft ones have a smooth edge."""
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QPainterPath

    sign = -1 if up else 1
    height *= 0.78
    y0, y1 = _y_at(edge, start), _y_at(edge, end)
    count = max(4, int((end - start) / 0.016))
    peak = {"spiny": 0.3, "soft": 0.28, "sail": 0.5, "long": 0.35}.get(kind, 0.3)
    rays, tips = [], []
    for i in range(count + 1):
        t = i / count
        x = start + (end - start) * t
        base = _y_at(edge, x)
        if kind == "long":
            rise = 0.55 + 0.45 * math.sin(t * math.pi) ** 0.6
        elif t < peak:
            rise = math.sin(t / peak * math.pi / 2) ** 0.7
        else:
            rise = 1.0 - 0.8 * ((t - peak) / (1 - peak)) ** 1.6
        h = height * max(0.06, rise)
        lean = (end - start) * 0.18 * t  # rays sweep back
        tips.append((x + lean, base + sign * h))
        rays.append(((x, base), tips[-1]))
    path = QPainterPath(QPointF(start, y0 - sign * 0.004))
    path.lineTo(QPointF(*tips[0]))
    if kind == "spiny":
        for (xa, ya), (xb, yb) in zip(tips, tips[1:]):
            mx, my = (xa + xb) / 2, (ya + yb) / 2
            base = _y_at(edge, mx - (end - start) * 0.09)
            path.quadTo(QPointF(mx, my + (base - my) * 0.32), QPointF(xb, yb))
    else:
        _smooth(path, tips)
    path.lineTo(QPointF(end, y1 - sign * 0.004))
    path.closeSubpath()
    return path, rays


def paint_fish(p, spec: dict, w: float, h: float) -> None:
    """Paint one fish into the box (0, 0, w, h) of painter p, nose to the left."""
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import (
        QColor,
        QLinearGradient,
        QPainterPath,
        QPen,
        QRadialGradient,
        QTransform,
    )

    f = FORMS.get(spec["form"], FORMS["minnow"])
    back, side, belly, fins = spec["back"], spec["side"], spec["belly"], spec["fins"]
    rng = random.Random(repr(spec))
    tall = max(f["depth"], f["tail"][1] * (1.35 if f["tail"][0] == "shark" else 1.0)) * 1.25 + 0.06
    scale = min(w * 0.96, h / tall)
    p.save()
    p.translate((w - scale) / 2, h / 2)
    p.scale(scale, scale)
    p.setRenderHint(p.RenderHint.Antialiasing)
    top, bottom = _outline(f)
    body = QPainterPath(QPointF(0, 0))
    _smooth(body, top)
    body.lineTo(QPointF(*bottom[-1]))
    _smooth(body, list(reversed(bottom)))
    body.closeSubpath()
    if f.get("beak") or f.get("paddle"):  # a gar's long jaws, a paddlefish's paddle
        nose = QPainterPath()
        if f.get("paddle"):
            nose.addRoundedRect(QRectF(-0.02, -0.035, f["head"] * 0.85, 0.07), 0.035, 0.035)
        else:
            nose.moveTo(QPointF(-0.01, -0.004))
            nose.lineTo(QPointF(f["head"] * 0.8, -0.022))
            nose.lineTo(QPointF(f["head"] * 0.8, 0.022))
            nose.lineTo(QPointF(-0.01, 0.006))
            nose.closeSubpath()
        body = body.united(nose)
    soft = QColor(*fins, 200)
    ray = QColor(*_mix(fins, (10, 10, 10), 0.45), 150)
    edge_pen = QPen(QColor(*_mix(back, (0, 0, 0), 0.55), 150), 0.004)

    def fin_paint(path, rays, alpha=200):
        g = QLinearGradient(path.boundingRect().topLeft(), path.boundingRect().bottomLeft())
        g.setColorAt(0.0, QColor(*fins, alpha))
        g.setColorAt(1.0, QColor(*_mix(fins, (255, 255, 255), 0.25), int(alpha * 0.8)))
        p.setPen(QPen(QColor(*_mix(fins, (0, 0, 0), 0.4), 120), 0.003))
        p.setBrush(g)
        p.drawPath(path)
        p.setPen(QPen(ray, 0.0026))
        for (x0, y0), (x1, y1) in rays:
            p.drawLine(QPointF(x0, y0), QPointF(x0 + (x1 - x0) * 0.92, y0 + (y1 - y0) * 0.92))

    # fins behind the body: the far pectoral's shadow, tail, dorsals, anal, adipose
    tail = _tail(f)
    tail_rays = []
    for i in range(9):
        t = (i - 4) / 4
        tail_rays.append(((f["end"], t * f["ped"] / 2), (0.985, t * f["tail"][1] / 2 * 0.95)))
    fin_paint(tail, tail_rays, 215)
    for start, end, height, kind in f["dorsal"]:
        fin_paint(*_fin(top, start, end, height * (1.6 if kind == "sail" else 1.0), kind, True))
    if f.get("anal"):
        a0, a1, ah = f["anal"]
        fin_paint(*_fin(bottom, a0, a1, ah, "soft", False))
    if f.get("adipose"):
        x = f["adipose"]
        y = _y_at(top, x)
        bump = QPainterPath(QPointF(x - 0.03, y + 0.005))
        bump.quadTo(QPointF(x, y - 0.05), QPointF(x + 0.035, y + 0.004))
        bump.closeSubpath()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(*_mix(back, fins, 0.4), 230))
        p.drawPath(bump)
    pelvic_x = f["head"] + 0.12
    pelvic = QPainterPath(QPointF(pelvic_x, _y_at(bottom, pelvic_x) - 0.01))
    pelvic.lineTo(QPointF(pelvic_x + 0.08, _y_at(bottom, pelvic_x) + f["depth"] * 0.22))
    pelvic.lineTo(QPointF(pelvic_x + 0.06, _y_at(bottom, pelvic_x + 0.06) - 0.005))
    pelvic.closeSubpath()
    fin_paint(pelvic, [((pelvic_x + 0.01 * i, _y_at(bottom, pelvic_x)), (pelvic_x + 0.07, _y_at(bottom, pelvic_x) + f["depth"] * 0.2)) for i in range(4)], 190)

    # the body: back to belly, then roundness, scales, markings, shine
    box = body.boundingRect()
    fade = QLinearGradient(QPointF(0, box.top()), QPointF(0, box.bottom()))
    fade.setColorAt(0.0, QColor(*back))
    fade.setColorAt(0.38, QColor(*_mix(back, side, 0.8)))
    fade.setColorAt(0.55, QColor(*side))
    fade.setColorAt(0.78, QColor(*_mix(side, belly, 0.75)))
    fade.setColorAt(1.0, QColor(*belly))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(fade)
    p.drawPath(body)
    p.save()
    p.setClipPath(body)
    _marks(p, spec, f, top, bottom, rng)
    if f.get("scales"):
        s = f["scales"]
        p.setBrush(Qt.BrushStyle.NoBrush)
        dark, light = QPen(QColor(0, 0, 0, 22), s * 0.08), QPen(QColor(255, 255, 255, 26), s * 0.06)
        y = box.top()
        row = 0
        while y < box.bottom():
            x = f["head"] - 0.02 + (s * 0.5 if row % 2 else 0)
            while x < f["end"]:
                rect = QRectF(x - s, y - s * 0.55, s * 1.1, s * 1.1)
                p.setPen(dark)
                p.drawArc(rect, -70 * 16, 140 * 16)
                p.setPen(light)
                p.drawArc(rect.translated(-s * 0.08, 0), -40 * 16, 80 * 16)
                x += s * 0.95
            y += s * 0.72
            row += 1
    if f.get("scutes"):  # a sturgeon's bony plates down its back and side
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(*_mix(side, (255, 255, 255), 0.35), 200))
        for i in range(14):
            x = f["head"] + (f["end"] - f["head"]) * i / 14
            for y in (_y_at(top, x) * 0.82, 0.0, _y_at(bottom, x) * 0.6):
                p.drawEllipse(QPointF(x, y), 0.009, 0.006)
    round_ = QLinearGradient(QPointF(0, box.top()), QPointF(0, box.bottom()))
    round_.setColorAt(0.0, QColor(0, 0, 0, 70))
    round_.setColorAt(0.22, QColor(255, 255, 255, 0))
    round_.setColorAt(0.36, QColor(255, 255, 255, 46))  # the light along the upper side
    round_.setColorAt(0.5, QColor(255, 255, 255, 0))
    round_.setColorAt(0.88, QColor(0, 0, 0, 0))
    round_.setColorAt(1.0, QColor(0, 0, 0, 60))
    p.setBrush(round_)
    p.drawRect(box)
    tailward = QLinearGradient(QPointF(f["head"], 0), QPointF(f["end"], 0))
    tailward.setColorAt(0.0, QColor(0, 0, 0, 0))
    tailward.setColorAt(1.0, QColor(0, 0, 0, 40))
    p.setBrush(tailward)
    p.drawRect(box)
    head = QRadialGradient(QPointF(f["head"] * 0.4, -f["depth"] * 0.1), f["head"] * 1.0)
    head.setColorAt(0.0, QColor(255, 255, 255, 30))
    head.setColorAt(1.0, QColor(0, 0, 0, 0))
    p.setBrush(head)
    p.drawRect(QRectF(0, box.top(), f["head"] * 1.2, box.height()))
    # the gill cover's edge and the lateral line
    gill = QPainterPath(QPointF(f["head"] - 0.02, _y_at(top, f["head"]) * 0.85))
    gill.quadTo(QPointF(f["head"] + 0.035, 0), QPointF(f["head"] - 0.015, _y_at(bottom, f["head"]) * 0.85))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(QColor(0, 0, 0, 80), 0.006))
    p.drawPath(gill)
    p.setPen(QPen(QColor(255, 255, 255, 60), 0.003))
    p.drawPath(gill.translated(0.008, 0))
    line = QPainterPath(QPointF(f["head"] + 0.02, _y_at(top, f["head"]) * 0.45))
    for i in range(1, 11):
        x = f["head"] + 0.02 + (f["end"] - f["head"] - 0.02) * i / 10
        line.lineTo(QPointF(x, (_y_at(top, x) * 0.42 + _y_at(bottom, x) * 0.05)))
    p.setPen(QPen(QColor(*_mix(back, (0, 0, 0), 0.3), 70), 0.004))
    p.drawPath(line)
    if "shimmer" in spec.get("marks", ""):
        sheen = QLinearGradient(QPointF(0.2, box.top()), QPointF(0.7, box.bottom()))
        for t, c in ((0.0, (255, 120, 220, 0)), (0.35, (120, 220, 255, 60)), (0.5, (255, 255, 255, 70)),
                     (0.65, (255, 220, 120, 60)), (1.0, (120, 255, 200, 0))):
            sheen.setColorAt(t, QColor(*c))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(sheen)
        p.drawRect(box)
    p.restore()
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(edge_pen)
    p.drawPath(body)
    # the near pectoral fin, over the body
    px, py = f["head"] + 0.03, f["depth"] * 0.08
    pec = QPainterPath(QPointF(px, py - 0.012))
    pec.cubicTo(QPointF(px + 0.06, py - 0.03), QPointF(px + 0.11, py + 0.0), QPointF(px + 0.10, py + 0.03))
    pec.cubicTo(QPointF(px + 0.06, py + 0.04), QPointF(px + 0.02, py + 0.02), QPointF(px, py + 0.012))
    pec.closeSubpath()
    if f.get("flat"):
        pec = QTransform().translate(px, py).scale(1.0, 0.8).translate(-px, -py).map(pec)
    fin_paint(pec, [((px, py), (px + 0.1, py - 0.01 + 0.01 * i)) for i in range(5)], 170)
    # the eye, the mouth, barbels, the sunfish's ear
    ex, ey, er = f["eye"]
    ey = _y_at(top, ex) * 0.0 + ey + (_y_at(top, ex) + _y_at(bottom, ex)) * 0.0
    p.setPen(Qt.PenStyle.NoPen)
    iris = QRadialGradient(QPointF(ex, ey), er)
    gold = (226, 178, 70) if not f.get("glass") else (230, 226, 200)
    iris.setColorAt(0.0, QColor(*gold))
    iris.setColorAt(0.75, QColor(*_mix(gold, (60, 40, 10), 0.5)))
    iris.setColorAt(1.0, QColor(30, 22, 10))
    p.setBrush(iris)
    p.drawEllipse(QPointF(ex, ey), er, er)
    p.setBrush(QColor(8, 8, 10))
    p.drawEllipse(QPointF(ex + er * 0.05, ey), er * 0.58, er * 0.58)
    p.setBrush(QColor(255, 255, 255, 230))
    p.drawEllipse(QPointF(ex - er * 0.28, ey - er * 0.3), er * 0.2, er * 0.2)
    if f.get("glass"):
        p.setBrush(QColor(255, 255, 230, 70))
        p.drawEllipse(QPointF(ex, ey), er * 1.05, er * 1.05)
    mx, my = f["mouth"]
    p.setPen(QPen(QColor(*_mix(back, (0, 0, 0), 0.6), 170), 0.005))
    p.drawLine(QPointF(0.004, my), QPointF(mx, my + 0.006))
    if f.get("ear"):
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(20, 20, 30, 230))
        p.drawEllipse(QPointF(f["head"] - 0.01, -f["depth"] * 0.05), 0.025, 0.018)
        p.setBrush(QColor(230, 80, 60, 220) if "ear:red" in spec.get("marks", "") else QColor(*_mix(fins, (255, 80, 40), 0.3), 160))
        p.drawEllipse(QPointF(f["head"] + 0.006, -f["depth"] * 0.05), 0.008, 0.012)
    if f.get("eyespot"):
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(15, 15, 15, 220))
        p.drawEllipse(QPointF(f["end"] - 0.02, -f["ped"] * 0.2), 0.016, 0.016)
        p.setBrush(QColor(240, 200, 80, 200))
        p.drawEllipse(QPointF(f["end"] - 0.02, -f["ped"] * 0.2), 0.009, 0.009)
    barbels = f.get("barbels", 0)
    if barbels:
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(*_mix(back, (20, 20, 20), 0.4), 220), 0.006, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        long = 0.16 if f.get("flat") else 0.06
        for i in range(barbels):
            start = QPointF(0.01 + 0.012 * i, my + 0.004)
            whisker = QPainterPath(start)
            drop = (0.4 + i * 0.35) * long
            whisker.quadTo(QPointF(start.x() + drop * 0.2, start.y() + drop * 0.6),
                           QPointF(start.x() + drop * 0.7, start.y() + drop * (0.5 + 0.3 * (i % 2))))
            p.drawPath(whisker)
    p.restore()


def _marks(p, spec: dict, f: dict, top, bottom, rng: random.Random) -> None:
    """A species' markings, inside the body (clipped by the caller)."""
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QLinearGradient, QPainterPath, QPen

    head, end = f["head"], f["end"]
    for mark in str(spec.get("marks") or "").split(";"):
        bits = mark.split(":")
        kind = bits[0]
        color = _hex(bits[1]) if len(bits) > 1 and bits[1].startswith("#") else (25, 25, 25)
        if kind in ("spots", "halo", "speckle"):
            amount = float(bits[2]) if len(bits) > 2 else 0.5  # how far down the side they reach (0..1)
            size = float(bits[3]) if len(bits) > 3 else 1.0
            count = 70 if kind == "speckle" else 34
            p.setPen(Qt.PenStyle.NoPen)
            for _ in range(int(count * (1 + amount))):
                x = rng.uniform(head * 0.4 if kind != "halo" else head, end + (0.12 if kind == "spots" else 0))
                y0, y1 = _y_at(top, min(x, end)), _y_at(bottom, min(x, end))
                y = y0 + (y1 - y0) * rng.uniform(0.0, 0.25 + 0.55 * amount)
                r = (0.005 if kind == "speckle" else 0.0085) * size * rng.uniform(0.6, 1.3)
                if kind == "halo":  # a brown or brook trout's spots ringed in pale blue or white
                    p.setBrush(QColor(214, 226, 236, 150))
                    p.drawEllipse(QPointF(x, y), r * 1.45, r * 1.45)
                p.setBrush(QColor(*color, 220))
                p.drawEllipse(QPointF(x, y), r, r * 0.9)
        elif kind == "bars":
            n = int(bits[2]) if len(bits) > 2 else 6
            p.setPen(Qt.PenStyle.NoPen)
            for i in range(n):
                x = head + (end - head) * (i + 0.6) / (n + 0.4)
                g = QLinearGradient(QPointF(x, _y_at(top, x)), QPointF(x, _y_at(bottom, x)))
                g.setColorAt(0.0, QColor(*color, 170))
                g.setColorAt(0.65, QColor(*color, 90))
                g.setColorAt(1.0, QColor(*color, 0))
                p.setBrush(g)
                wid = (end - head) / n * 0.42
                path = QPainterPath(QPointF(x - wid / 2, _y_at(top, x) - 0.02))
                path.lineTo(QPointF(x + wid / 2, _y_at(top, x) - 0.02))
                path.lineTo(QPointF(x + wid * 0.2, _y_at(bottom, x)))
                path.lineTo(QPointF(x - wid * 0.6, _y_at(bottom, x)))
                path.closeSubpath()
                p.drawPath(path)
        elif kind in ("band", "stripe"):  # a rainbow trout's pink band, a striped bass's or a shiner's line
            p.setPen(Qt.PenStyle.NoPen)
            rows = (0.0,) if kind == "band" else ((-0.5, -0.1, 0.3) if len(bits) > 2 and bits[2] == "many" else (0.0,))
            for row in rows:
                path = QPainterPath()
                upper, lower = [], []
                for i in range(21):
                    x = head * 0.4 + (end + 0.02 - head * 0.4) * i / 20
                    mid = (_y_at(top, min(x, end)) * 0.18 + _y_at(bottom, min(x, end)) * 0.1) + row * f["depth"] * 0.5 * 0.5
                    th = f["depth"] * (0.13 if kind == "band" else 0.035) * (1 - 0.5 * i / 20)
                    upper.append((x, mid - th))
                    lower.append((x, mid + th))
                path.moveTo(QPointF(*upper[0]))
                for pt in upper[1:]:
                    path.lineTo(QPointF(*pt))
                for pt in reversed(lower):
                    path.lineTo(QPointF(*pt))
                path.closeSubpath()
                if kind == "band":
                    box = path.boundingRect()
                    g = QLinearGradient(QPointF(0, box.top()), QPointF(0, box.bottom()))
                    g.setColorAt(0.0, QColor(*color, 0))
                    g.setColorAt(0.5, QColor(*color, 150))
                    g.setColorAt(1.0, QColor(*color, 0))
                    p.setBrush(g)
                else:
                    p.setBrush(QColor(*color, 175))
                p.drawPath(path)
        elif kind == "worms":  # a brook trout's or lake trout's pale worm marks over the back
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(*color, 170), 0.008, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            for _ in range(46):
                x = rng.uniform(head * 0.5, end)
                y0 = _y_at(top, x)
                y = y0 + (_y_at(bottom, x) - y0) * rng.uniform(0.02, 0.42)
                path = QPainterPath(QPointF(x, y))
                path.quadTo(QPointF(x + rng.uniform(-0.02, 0.02), y + rng.uniform(-0.02, 0.02)),
                            QPointF(x + rng.uniform(-0.03, 0.03), y + rng.uniform(-0.015, 0.015)))
                p.drawPath(path)
        elif kind == "mottle":  # blotches: a pike's pale beans, a bowfin's or a carp's darker clouds
            p.setPen(Qt.PenStyle.NoPen)
            big = float(bits[2]) if len(bits) > 2 else 1.0
            for _ in range(int(40 / big)):
                x = rng.uniform(head * 0.6, end + 0.05)
                y0, y1 = _y_at(top, min(x, end)), _y_at(bottom, min(x, end))
                y = y0 + (y1 - y0) * rng.uniform(0.05, 0.75)
                p.setBrush(QColor(*color, rng.randint(90, 170)))
                p.drawEllipse(QPointF(x, y), 0.022 * big * rng.uniform(0.6, 1.3), 0.012 * big * rng.uniform(0.6, 1.3))
        elif kind == "koi":
            p.setPen(Qt.PenStyle.NoPen)
            for _ in range(5):
                x = rng.uniform(head * 0.3, end - 0.05)
                y = _y_at(top, x) * rng.uniform(0.1, 0.9)
                p.setBrush(QColor(*color, 235))
                p.drawEllipse(QPointF(x, y), rng.uniform(0.05, 0.11), rng.uniform(0.04, 0.08))
        elif kind == "redbelly":  # a char's or sunfish's warm belly in season
            g = QLinearGradient(QPointF(0, 0), QPointF(0, f["depth"] / 2))
            g.setColorAt(0.0, QColor(*color, 0))
            g.setColorAt(1.0, QColor(*color, 200))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(g)
            p.drawRect(QRectF(head * 0.5, 0, end, f["depth"]))
        elif kind == "dark":  # a darker back or saddle
            g = QLinearGradient(QPointF(0, -f["depth"] / 2), QPointF(0, 0))
            g.setColorAt(0.0, QColor(*color, 200))
            g.setColorAt(1.0, QColor(*color, 0))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(g)
            p.drawRect(QRectF(0, -f["depth"], end + 0.2, f["depth"]))
        elif kind == "scaleshine":
            p.setPen(Qt.PenStyle.NoPen)
            for _ in range(60):
                x = rng.uniform(head, end)
                y = _y_at(top, x) * rng.uniform(-0.6, 0.8)
                p.setBrush(QColor(255, 255, 255, rng.randint(20, 60)))
                p.drawEllipse(QPointF(x, y), 0.008, 0.005)


_KEPT: dict[tuple[str, int], Any] = {}
_SPECS: dict[str, dict] = {}


def picture(row: dict, width: int):
    """A fish's picture (QImage, transparent, nose left), width x width*0.6, made once per size."""
    from PySide6.QtGui import QImage, QPainter

    width = max(16, int(width))
    key = (row["id"], width)
    image = _KEPT.get(key)
    if image is None:
        if len(_KEPT) > 24:  # a handful kept: the fish on screen and the last few caught
            _KEPT.pop(next(iter(_KEPT)))
        image = QImage(width, int(width * 0.6), QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(0)
        render = RENDERS / f"{row.get('kind') or row['id']}.webp"
        art = QImage(str(render)) if render.is_file() else QImage()
        p = QPainter(image)
        try:
            if not art.isNull():
                from PySide6.QtCore import Qt

                p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
                fit = art.scaled(int(width * 0.96), image.height(), Qt.AspectRatioMode.KeepAspectRatio,
                                 Qt.TransformationMode.SmoothTransformation)
                p.drawImage((width - fit.width()) // 2, (image.height() - fit.height()) // 2, fit)
            else:
                spec = _SPECS.get(row["id"]) or _SPECS.setdefault(row["id"], spec_of(row))
                paint_fish(p, spec, image.width(), image.height())
        finally:
            p.end()
        _KEPT[key] = image
    return image
