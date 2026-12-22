"""Village Critters that move: each one's drawing in pieces (feet, arms, tail, wings, eyes, body), posed and painted
as frames (user 2026-12-22: animated critters for Chat Walkers).

The art is the critters' own vector drawing, kept in store/assets/critters/rigs.json.gz (made by
tools/critter_art/rig.js and rig.py). An action (walk, jump, wave, ...) is a list of Poses; strip() paints them side by
side into one picture, once, at the size it's shown. A walker is then drawn with a crop of that picture, so an
animation costs no more than the still picture did: the graphics card keeps one strip per action.

    s = strip("burrbit", False, 72, right=True, action="walk")
    d.image(s.key, s.image, x - s.ax, floor - s.ay, s.w, s.h, src=s.crop(frame))

Measures in here are the art's own: a 200 x 200 square, y down, the critter standing on `ground`.
"""

from __future__ import annotations

import gzip
import json
import logging
import math
import queue
import threading
from collections import OrderedDict
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import numpy as np

from sprigcast import critter_light, critter_models

log = logging.getLogger(__name__)

RIGS = Path(__file__).resolve().parent / "store" / "assets" / "critters" / "rigs.json.gz"
MOST_BYTES = 48 * 1024 * 1024  # strips kept painted; the longest unused goes first


@dataclass(frozen=True)
class Pose:
    """One frame. Forward is the way the critter faces; angles in degrees, positive leans or swings forward."""

    sx: float = 1.0  # the body, squashed or stretched from the ground up
    sy: float = 1.0
    lean: float = 0.0  # the top of the body pushed forward (a shear), art units
    up: float = 0.0  # the body off its feet, art units
    along: float = 0.0  # the whole critter pushed forward
    lift: float = 0.0  # the whole critter off the ground
    tilt: float = 0.0  # the whole critter turned about its middle
    face: float = 1.0  # 1 its way, -1 mirrored; between, turning on the spot
    step: float | None = None  # how far through a stride (0..1)
    stride: float = 0.0  # how far the legs swing (0..1)
    tuck: float = 0.0  # feet pulled up (1) or stretched down (-1)
    front: tuple[float, float] | None = None  # the front hand: (forward, up) from the ground's middle, shares of size
    back: tuple[float, float] | None = None
    fist: float = 1.0  # the front hand's size (a punch comes at you)
    eyes: str = "open"  # open, half, shut, happy, hurt, out
    sway: float = 0.0  # tails, ears, wings: -1..1
    turn: float = 0.0  # its face turned towards where it's going (1), or back (-1): it slides round the head


@dataclass
class Item:
    part: str
    path: Any
    clips: list
    width: float
    cap: int
    join: int
    dash: list[float]
    paints: tuple  # (normal, glimmer): each (fill, line, glow)
    moves: list  # the art's own moving pieces it belongs to: (kind, x, y)
    box: tuple[float, float, float, float]
    role: str = ""  # how it's lit (_roles): outer (the line round it all), cast, limb, eye
    close: bool = False  # the piece is whole once this is drawn: it's rounded here, under its line
    face: bool = False  # eyes, nose, mouth, cheeks: what moves when the head turns
    tone: tuple = (None, None)  # the piece's own colour, for its line (normal, glimmer)


@dataclass
class Rig:
    name: str
    items: list[Item]
    parts: dict[str, tuple[float, float, float, float]]
    style: str  # walk, hop, creep or float
    left: bool  # the art faces left
    ground: float
    top: float
    middle: float
    half: float  # half the body's width
    span: float  # half the width of its widest part (a big head, a mushroom's cap)
    hand: tuple[str, str]  # paw colours (normal, glimmer) for critters drawn without arms
    ink: tuple[str, str]
    wide: float = 0.0  # the whole drawing's width
    full: float = 1.0  # what counts as its size: its height, or for a long low one, a share of its length
    legs: list[str] = field(default_factory=list)
    winged: bool = False  # it waves with its wings: no arms are drawn on it
    look: float = 0.0  # how far its face can slide as it turns its head (0: drawn from the side)
    four: bool = False  # on four legs or more: it waves and boxes with its front legs, up on the back ones


@dataclass
class Strip:
    key: str
    image: Any
    frames: int
    w: int
    h: int
    ax: float  # where the critter's feet are in a frame
    ay: float
    heads: list[tuple[float, float]]  # each frame's top of the head: right of its feet, above them
    half: float  # half its body's width
    tall: float  # its height, standing

    def crop(self, frame: int) -> tuple[float, float, float, float]:
        across = self.image.width() // self.w
        frame %= self.frames
        return (float(frame % across * self.w), float(frame // across * self.h), float(self.w), float(self.h))

    def at(self, moment: float) -> int:
        """The frame for a place among the action's poses: 2.5 is halfway from the third to the fourth."""
        return int(moment * BETWEEN + 0.001) % self.frames


_RAW: dict[str, Any] = {}
_RIGS: dict[str, Rig | None] = {}
_STRIPS: OrderedDict[tuple, Strip] = OrderedDict()
_LOCK = threading.RLock()  # strips are asked for on the render thread and painted on their own
_QUEUE: queue.SimpleQueue = queue.SimpleQueue()
_WANTED: set[tuple] = set()  # asked for, not painted yet
_WORKER: list[threading.Thread] = []
EYES = 1.16  # a face that looks at you has its eyes drawn this much bigger
BETWEEN = 2  # pictures for each pose: the pose, and halfway to the next
ACROSS = 4096  # a strip goes on in another row past this many pixels (old graphics cards' limit is 8192)
MADE = [0]  # strips painted so far: a picture that waited for one knows to draw again


def _path(flat: list):
    from PySide6.QtGui import QPainterPath

    path = QPainterPath()
    i = 0
    while i < len(flat):
        op = flat[i]
        if op == "M":
            path.moveTo(flat[i + 1] / 10, flat[i + 2] / 10)
            i += 3
        elif op == "L":
            path.lineTo(flat[i + 1] / 10, flat[i + 2] / 10)
            i += 3
        elif op == "C":
            path.cubicTo(*(v / 10 for v in flat[i + 1:i + 7]))
            i += 7
        else:
            path.closeSubpath()
            i += 1
    return path


def rig(name: str) -> Rig | None:
    """A critter by its art name ("burrbit"), or None when it has no moving art."""
    if name in _RIGS:
        return _RIGS[name]
    if not _RAW:
        try:
            _RAW.update(json.loads(gzip.decompress(RIGS.read_bytes())))
        except (OSError, ValueError):
            _RAW["-"] = None
    raw = _RAW.get(name)
    made = None
    if raw:
        items = []
        for part, flat, width, cap, join, dash, a, b, clips, moves, box in raw["items"]:
            items.append(Item(part, _path(flat), [_path(c) for c in clips], width, cap, join, dash,
                              (a, b if b is not None else a), moves, tuple(box)))
        _roles(items)
        made = Rig(name, items, {k: tuple(v) for k, v in raw["parts"].items()}, raw["style"], bool(raw["left"]),
                   raw["ground"], raw["top"], raw["middle"], raw["half"], max(raw["half"], raw["span"]),
                   tuple(raw["hand"]), tuple(raw["ink"]))
        made.legs = sorted((p for p in made.parts if p[0] == "l"), key=lambda p: int(p[1:]))
        made.wide = max(i.box[2] for i in items) - min(i.box[0] for i in items)
        made.full = max(made.ground - made.top, made.wide * 0.68)
        flaps = {"wl2", "mwl", "flapw", "wingflap"}
        made.winged = name == "auroray" or any(m[0] in flaps for i in items for m in i.moves)
        _face(made)
        made.four = len(made.legs) > 3 and made.style == "walk" and "a0" not in made.parts
    _RIGS[name] = made
    return made


def _face(r: Rig) -> None:
    """What slides when the head turns, on a critter that's drawn looking at you."""
    eyes = [r.parts[k] for k in ("e0", "e1") if k in r.parts]
    if len(eyes) != 2:
        return
    x0, x1 = min(e[0] for e in eyes), max(e[2] for e in eyes)
    y0, y1 = min(e[1] for e in eyes), max(e[3] for e in eyes)
    wide = x1 - x0
    if abs((x0 + x1) / 2 - r.middle) > r.half * 0.22 or abs(eyes[0][1] - eyes[1][1]) > 5:
        return  # seen from the side: it looks where it goes already
    r.look = max(0.0, min(8.0, (max(r.half, wide * 0.62) - wide / 2) * 0.55))
    for item in r.items:
        a, b, c, d = item.box
        near = a >= x0 - wide * 0.45 and c <= x1 + wide * 0.45 and b >= y0 - 9 and d <= y1 + wide * 0.95
        item.face = item.part[0] == "e" or (item.part == "body" and item.role != "outer" and near
                                            and c - a <= wide * 1.15)


# Poses ------------------------------------------------------------------------------------------------------------


def _s(p: float) -> float:
    return math.sin(p * math.tau)


def _c(p: float) -> float:
    return math.cos(p * math.tau)


def _idle(r: Rig) -> list[Pose]:
    """Four slow breaths (0-3), then a look around (4-11), then the blink (12)."""
    out = []
    for i in range(4):
        b = (0.0, 0.6, 1.0, 0.6)[i]
        out.append(Pose(sx=1 + 0.016 * b, sy=1 - 0.028 * b, sway=(-0.6, 0.0, 0.6, 0.0)[i], turn=0.25,
                        lift=(3 * b if r.style == "float" else 0.0)))
    for turn, lean, sy, sway, eyes in ((0.7, 2, 1.02, 0.5, "open"), (1.2, 4, 1.03, 1, "open"),
                                       (1.2, 4, 1.02, -0.6, "open"), (0.2, 0, 0.97, 0.6, "shut"),
                                       (-1.1, -3, 1.03, -1, "open"), (-1.2, -4, 1.02, 0.6, "open"),
                                       (-0.4, -1, 0.98, -0.4, "open"), (0.25, 0, 1.0, -0.6, "open")):
        out.append(Pose(turn=turn, lean=lean, tilt=lean * 0.5, sy=sy, sx=2 - sy, sway=sway, eyes=eyes))
    return [*out, replace(out[0], eyes="shut")]


def _walk(r: Rig, run: bool = False) -> list[Pose]:
    out = []
    for i in range(8):
        p = i / 8
        if r.style == "float":
            out.append(Pose(turn=1, lift=4 + 4 * _s(p), lean=12 if run else 7, tilt=5 if run else 3, sway=_s(p * 2),
                            sx=1 - 0.02 * _s(p), sy=1 + 0.02 * _s(p)))
        elif r.style == "creep":  # reaches forward, then gathers itself up
            g = _s(p)
            out.append(Pose(sx=1 + 0.07 * g, sy=1 - 0.05 * g, lean=5 * _c(p), step=p, stride=0.5, sway=g, turn=1))
        elif r.style == "hop":
            h = max(0.0, math.sin(min(1.0, max(0.0, (p - 0.2) / 0.65)) * math.pi))
            squash = 1.0 if p < 0.13 else (0.7 if p > 0.86 else 0.0)
            out.append(Pose(lift=(24 if run else 16) * h, sx=1 + 0.09 * squash - 0.05 * h, sy=1 - 0.12 * squash
                            + 0.07 * h, lean=(10 if run else 6) * h, tilt=4 * _s(p + 0.1), sway=_c(p), tuck=0.4 * h, turn=1))
        else:  # up as the legs pass, down as they reach; the body rolls over the standing foot
            bounce = abs(_c(p))  # 1 where the legs pass each other
            two = len(r.legs) <= 2
            out.append(Pose(turn=1, step=p, stride=1.35 if run else 1.0, up=(7 if run else 4.5) * bounce,
                            sx=1.02 - 0.03 * bounce, sy=0.975 + 0.04 * bounce, lean=12 if run else 4,
                            tilt=(4.0 if two else 1.6) * _s(p), sway=_s(p),
                            front=(0.22 + 0.1 * _s(p + 0.5), 0.40) if run and two else None,
                            back=(-0.22 + 0.1 * _s(p), 0.40) if run and two else None))
    return out


def _jump(r: Rig) -> list[Pose]:
    """Crouch, spring, up, over the top, down, land, settle (the way up itself is the walker's own height)."""
    up = {"front": (0.42, 0.95), "back": (-0.42, 0.95)}
    return [Pose(sx=1.08, sy=0.90, tuck=0, sway=-0.4), Pose(sx=1.17, sy=0.78, sway=-1, eyes="shut"),
            Pose(sx=0.86, sy=1.18, tuck=-0.8, sway=1, **up), Pose(sx=0.94, sy=1.07, tuck=0.6, sway=0.6, **up),
            Pose(sx=1.03, sy=0.98, tuck=1, sway=0, eyes="happy", **up),
            Pose(sx=0.95, sy=1.07, tuck=0.2, sway=-1, eyes="happy", **up),
            Pose(sx=1.20, sy=0.76, sway=1, eyes="shut"), Pose(sx=0.96, sy=1.05, sway=-0.3)]


def _wave(r: Rig) -> list[Pose]:
    """The hand comes up (2), then waves (6, round and round)."""
    out = [Pose(front=(0.36, 0.55), lean=1), Pose(front=(0.46, 0.80), lean=-2, sy=1.02)]
    for i in range(6):
        s = _s(i / 6)
        out.append(Pose(front=(0.50 + 0.13 * s, 0.98 - 0.05 * abs(s)), lean=-3 + 2 * s, tilt=-3 + 1.5 * s,
                        sy=1.02 + 0.015 * _c(i / 6), sway=s, eyes="happy" if i in (1, 2, 3) else "open"))
    return out


def _dance(r: Rig) -> list[Pose]:
    """Two sways with a hand up each side, then a spin and a pose: 16 frames."""
    out = []
    for i in range(8):
        p = i / 8
        s, beat = _s(p), abs(_s(p))
        out.append(Pose(tilt=9 * s, lean=7 * s, turn=1.1 * s, up=7 * beat, sx=1.06 - 0.09 * beat, sy=0.93 + 0.12 * beat, step=p,
                        stride=0.8, sway=s, eyes="happy", front=(0.44, 0.62 + 0.34 * max(0, s)),
                        back=(-0.44, 0.62 + 0.34 * max(0, -s))))
    for i in range(8):
        p = i / 8
        air = math.sin(p * math.pi)
        out.append(Pose(face=_c((i + 0.5) / 8), lift=13 * air, sx=1 + (0.1 if i in (0, 7) else 0),
                        sy=1.05 if 0 < i < 7 else 0.9, sway=1 - 2 * p, tuck=0.5 * air, eyes="happy", front=(0.40, 0.95),
                        back=(-0.40, 0.95)))
    return out


def _sleep(r: Rig) -> list[Pose]:
    """Nodding off (2), then slow breaths (4)."""
    out = [Pose(sx=1.03, sy=0.95, lean=3, eyes="half"), Pose(sx=1.08, sy=0.86, lean=6, eyes="shut", tilt=3)]
    for b in (0.0, 0.6, 1.0, 0.6):
        out.append(Pose(sx=1.12 - 0.02 * b, sy=0.80 + 0.05 * b, lean=7, tilt=4, eyes="shut", sway=-1))
    return out


def _guard(r: Rig) -> list[Pose]:
    """On its toes, fists up."""
    out = []
    for i in range(4):
        b = (0.0, 0.7, 1.0, 0.5)[i]
        out.append(Pose(up=5 * b, sx=1.04 - 0.05 * b, sy=0.95 + 0.06 * b, lean=4, sway=b,
                        front=(0.42, 0.50 + 0.05 * b), back=(0.20, 0.42 + 0.05 * b)))
    return out


def _punch(r: Rig) -> list[Pose]:
    """Wind up, lunge, land it, pull back."""
    return [Pose(sx=1.08, sy=0.92, lean=-12, tilt=-5, along=-8, front=(-0.12, 0.52), back=(0.38, 0.50), sway=-1),
            Pose(sx=1.0, sy=1.0, lean=10, tilt=4, along=10, front=(0.55, 0.50), back=(0.05, 0.45), fist=1.25),
            Pose(sx=1.10, sy=0.92, lean=20, tilt=9, along=20, front=(0.78, 0.50), back=(-0.20, 0.45), fist=1.5, sway=1),
            Pose(sx=1.08, sy=0.94, lean=16, tilt=7, along=17, front=(0.70, 0.48), back=(-0.15, 0.45), fist=1.35),
            Pose(sx=1.02, sy=0.98, lean=5, along=6, front=(0.45, 0.50), back=(0.15, 0.42))]


def _hit(r: Rig) -> list[Pose]:
    return [Pose(sx=0.86, sy=1.10, lean=-20, tilt=-12, along=-9, eyes="hurt", sway=-1, front=(0.45, 0.70),
                 back=(0.10, 0.75)),
            Pose(sx=0.94, sy=1.03, lean=-14, tilt=-8, along=-12, eyes="hurt", sway=1, front=(0.35, 0.55)),
            Pose(sx=1.06, sy=0.94, lean=-5, tilt=-3, along=-5, eyes="hurt")]


def _dodge(r: Rig) -> list[Pose]:
    """Leans right back out of the way and comes up again."""
    return [Pose(sx=1.10, sy=0.86, lean=-14, tilt=-8, along=-8, front=(0.25, 0.45)),
            Pose(sx=1.14, sy=0.78, lean=-24, tilt=-14, along=-16, front=(0.15, 0.40), sway=-1),
            Pose(sx=1.02, sy=0.98, lean=-6, tilt=-3, along=-6, eyes="happy", front=(0.40, 0.50))]


def _ko(r: Rig) -> list[Pose]:
    """Knocked off its feet, over backwards, down with a bounce; the last frame is how it stays."""
    down = -84.0 if r.wide < 1.12 * (r.ground - r.top) else -176.0  # a long one ends belly up
    return [Pose(sx=0.88, sy=1.10, tilt=-18, lift=10, eyes="hurt", sway=-1, front=(0.45, 0.80), back=(0.1, 0.85)),
            Pose(tilt=down * 0.5, lift=26, along=-16, eyes="hurt", tuck=0.4, front=(0.50, 0.75), back=(0.2, 0.90)),
            Pose(tilt=down * 0.8, lift=24, along=-32, eyes="out", tuck=0.4, sway=1, front=(0.50, 0.70),
                 back=(0.2, 0.90)),
            Pose(tilt=down - 6, lift=4, along=-44, eyes="out", sx=0.90, sway=-1),
            Pose(tilt=down, lift=10, along=-48, eyes="out", sway=1),
            Pose(tilt=down, lift=0, along=-50, eyes="out", sx=0.93), Pose(tilt=down, lift=0, along=-50, eyes="out")]


def _cheer(r: Rig) -> list[Pose]:
    """Both hands up, bouncing."""
    out = []
    for i in range(8):
        p = i / 8
        h = math.sin(p * math.pi)
        low = i in (0, 7)
        out.append(Pose(lift=26 * h, sx=1.12 if low else 0.95, sy=0.86 if low else 1.07, tuck=0.5 * h, sway=_c(p),
                        eyes="happy", tilt=5 * _s(p), front=(0.42 + 0.05 * _s(p * 2), 0.80 if low else 1.02),
                        back=(-0.42 - 0.05 * _s(p * 2), 0.80 if low else 1.02)))
    return out


# after an action's last pose comes: where it goes round again (the rest stay as they end)
NEXT = {"idle": {3: 0, 11: 11, 12: 12}, "walk": {7: 0}, "run": {7: 0}, "wave": {7: 2}, "dance": {15: 0},
        "sleep": {5: 2}, "guard": {3: 0}, "cheer": {7: 0}}


def _between(a: Pose, b: Pose, share: float) -> Pose:
    """The pose `share` of the way from a to b."""
    if share <= 0:
        return a
    made = {}
    for name in Pose.__dataclass_fields__:
        one, two = getattr(a, name), getattr(b, name)
        if name == "eyes" or one is None or two is None:
            made[name] = one if one is not None else two if name != "step" else None
        elif name == "step":
            made[name] = (one + ((two - one) % 1.0) * share) % 1.0
        elif isinstance(one, tuple):
            made[name] = tuple(x + (y - x) * share for x, y in zip(one, two, strict=True))
        else:
            made[name] = one + (two - one) * share
    if abs(made["face"]) < 0.2:  # spinning: never so edge-on that it's gone
        made["face"] = 0.2
    return Pose(**made)


def poses(r: Rig, action: str) -> list[Pose]:
    """An action's pictures: its poses, with one halfway between each two (BETWEEN)."""
    keys = ACTIONS[action](r)
    if action in ("guard", "punch", "hit", "dodge", "cheer"):
        keys = [replace(k, turn=0.4 if action == "cheer" else 1.0) for k in keys]
    after = NEXT.get(action, {})
    return [_between(key, keys[after.get(i, min(i + 1, len(keys) - 1))], n / BETWEEN)
            for i, key in enumerate(keys) for n in range(BETWEEN)]


ACTIONS = {"idle": _idle, "walk": _walk, "run": lambda r: _walk(r, True), "jump": _jump, "wave": _wave,
           "dance": _dance, "sleep": _sleep, "guard": _guard, "punch": _punch, "hit": _hit, "dodge": _dodge,
           "ko": _ko, "cheer": _cheer}


# Painting ---------------------------------------------------------------------------------------------------------


def _brush(fill, box):
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QBrush, QLinearGradient, QRadialGradient

    if not fill:
        return QBrush(Qt.BrushStyle.NoBrush)
    if isinstance(fill, str):
        return QBrush(critter_light.colour(fill))
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    if fill["t"] == "r":
        shade = QRadialGradient((x0 + x1) / 2, (y0 + y1) / 2, max(w, h) / 2)
    else:
        a = fill["a"]
        shade = QLinearGradient(x0 + a["x1"] * w, y0 + a["y1"] * h, x0 + a["x2"] * w, y0 + a["y2"] * h)
    for at, colour in fill["s"]:
        shade.setColorAt(at, critter_light.colour(colour))
    return QBrush(shade)


def _paint_item(p, item: Item, glimmer: bool, flip: bool = False) -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QPen

    caps = (Qt.PenCapStyle.RoundCap, Qt.PenCapStyle.FlatCap, Qt.PenCapStyle.SquareCap)
    joins = (Qt.PenJoinStyle.RoundJoin, Qt.PenJoinStyle.MiterJoin, Qt.PenJoinStyle.BevelJoin)
    fill, line, glow = item.paints[1 if glimmer else 0]
    for clip in item.clips:
        p.setClipPath(clip, Qt.ClipOperation.IntersectClip)
    if glow:  # a soft light round it: a few see-through outlines, wide to narrow
        colour = critter_light.colour(glow[0])
        colour.setAlpha(int(colour.alpha() * 0.16))
        p.setBrush(colour if fill else Qt.BrushStyle.NoBrush)
        for wide in (2.1, 1.4, 0.8):
            p.setPen(QPen(colour, (item.width if line else 0) + glow[1] * wide, Qt.PenStyle.SolidLine, caps[0],
                          joins[0]))
            p.drawPath(item.path)
    hue = item.tone[1 if glimmer else 0]
    if item.role == "cast":
        critter_light.cast(p, item.path, item.box)
    if fill:
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(_brush(fill, item.box))
        p.drawPath(item.path)
        if item.role == "eye" and isinstance(fill, str):
            critter_light.eye(p, item.path, item.box, critter_light.colour(fill))
    if item.close:
        critter_light.form(p, item.path, item.box, flip)
    if line:
        ink, width = critter_light.colour(line), item.width
        if item.role == "outer":
            width *= critter_light.OUTER
        elif hue:
            ink = critter_light.deep(critter_light.colour(hue), ink)
        pen = QPen(ink, width, Qt.PenStyle.SolidLine, caps[item.cap], joins[item.join])
        if item.dash:
            pen.setDashPattern([v / max(0.1, width) for v in item.dash])
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(item.path)
        if item.role == "limb":
            critter_light.limb(p, item.path, width, flip)


def _roles(items: list[Item]) -> None:
    """Which pieces are the round ones, which line closes each, and what throws a shadow (critter_light)."""
    seen: list[Item] = []  # solid fills so far
    for item in items:
        fill, line, glow = item.paints[0]
        w, h = item.box[2] - item.box[0], item.box[3] - item.box[1]
        solid = fill if isinstance(fill, str) and fill[6:] == "ff" else None
        if item.part[0] == "e" and solid and int(solid[0:2], 16) + int(solid[2:4], 16) + int(solid[4:6], 16) < 330:
            item.role = "eye" if min(w, h) >= 6 else ""
        elif not fill and line and not item.clips:
            twin = next((s for s in reversed(seen) if max(abs(a - b) for a, b in zip(s.box, item.box, strict=True)) < 1.5
                         and len(s.clips) == 0), None)
            if twin is not None:
                item.close = critter_light.big(item.box)
                item.tone = tuple(p[0] if isinstance(p[0], str) else None for p in twin.paints)
            elif item.width >= 5 and line[6:] == "ff":
                item.role = "limb" if seen else "outer"
        elif fill and line:
            if item.width >= 7 and not seen:
                item.role = "outer"
            else:
                item.close = critter_light.big(item.box) and not item.clips and not glow
                item.tone = tuple(p[0] if isinstance(p[0], str) else None for p in item.paints)
        if solid and not item.clips and item.role != "outer":
            if critter_light.big(item.box) and max(w, h) >= 18 and seen and item.role != "eye":
                closes = bool(line) or any(o.paints[0][0] is None and o.paints[0][1] and max(
                    abs(a - b) for a, b in zip(o.box, item.box, strict=True)) < 1.5 for o in items[items.index(item):])
                item.role = "cast" if closes else ""
            seen.append(item)


def _about(p, x: float, y: float, degrees: float = 0.0, sx: float = 1.0, sy: float = 1.0, shear: float = 0.0) -> None:
    p.translate(x, y)
    if degrees:
        p.rotate(degrees)
    if shear:
        p.shear(shear, 0)
    if sx != 1.0 or sy != 1.0:
        p.scale(sx, sy)
    p.translate(-x, -y)


def _own_move(p, kind: str, x: float, y: float, s: float) -> None:
    """The art's own moving pieces (a tail that wags, wings that flap), s -1..1."""
    if kind in ("wag", "wagt", "puffsway"):
        _about(p, x, y, 11 * s)
    elif kind in ("earl", "flapw2", "mwl", "fin"):
        _about(p, x, y, -9 * s)
    elif kind in ("earr", "flapw", "mwr", "wingflap", "rnfin"):
        _about(p, x, y, 9 * s)
    elif kind in ("wl2", "skirt"):
        _about(p, x, y, sx=(0.84 + 0.16 * s) if kind == "wl2" else 1 + 0.06 * s)
    elif kind == "buzz":
        _about(p, x, y, sy=0.85 + 0.15 * s)
    elif kind == "flick":
        _about(p, x, y, sy=1 + 0.07 * s, shear=0.06 * s)
    elif kind in ("flagw", "threads"):
        _about(p, x, y, shear=0.08 * s)
    else:  # swing, sway, swing2, canopy, cdnod, cdmane, rntilt
        _about(p, x, y, 3 * s)


def _leg_move(p, r: Rig, part: str, pose: Pose, forward: float) -> None:
    x0, y0, x1, y1 = r.parts[part]
    n = int(part[1:])
    if r.four and (pose.front or pose.back):
        ahead = n if forward < 0 else len(r.legs) - 1 - n  # 0 the front leg, 1 the one beside it
        at = (pose.front, pose.back)[ahead] if ahead < 2 else None
        if at:
            _about(p, (x0 + x1) / 2, y0, -(100 * max(0.0, at[1] - 0.3) + 45 * max(0.0, at[0])) * forward)
            return
    tall = y1 - y0 > 16
    if pose.step is not None:
        order = (0.0, 0.5, 0.5, 0.0)[n] if len(r.legs) == 4 else (n % 2) * 0.5
        s, c = _s(pose.step + order), _c(pose.step + order)
        lift = 7.0 * pose.stride * max(0.0, c)
        if tall:
            p.translate(0, -lift * 0.7)
            reach = min(26.0, 1100.0 / (y1 - y0)) * pose.stride  # degrees: a short leg swings wider
            _about(p, (x0 + x1) / 2, y0, -reach * s * forward)
        else:
            p.translate(9.0 * pose.stride * s * forward, -lift)
    if pose.tuck:
        p.translate(0, -7.0 * pose.tuck)
        if pose.tuck > 0:
            _about(p, (x0 + x1) / 2, y0, 14 * pose.tuck * (1 if n % 2 else -1))


def _eyes(p, r: Rig, part: str, how: str, glimmer: bool, forward: float) -> None:
    """Drawn over the face where the eye was: shut, happy, hurt (> <) or out (x x)."""
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QPainterPath, QPen

    x0, y0, x1, y1 = r.parts[part]
    x, y = (x0 + x1) / 2, (y0 + y1) / 2
    w = max(3.6, min(8.0, (x1 - x0) * 0.62))
    p.setPen(QPen(critter_light.colour(r.ink[1 if glimmer else 0]), max(2.6, w * 0.5), Qt.PenStyle.SolidLine,
                  Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    p.setBrush(Qt.BrushStyle.NoBrush)
    line = QPainterPath()
    if how == "out":
        line.moveTo(x - w * 0.8, y - w * 0.8)
        line.lineTo(x + w * 0.8, y + w * 0.8)
        line.moveTo(x + w * 0.8, y - w * 0.8)
        line.lineTo(x - w * 0.8, y + w * 0.8)
    elif how == "hurt":
        near = 1 if x < r.middle else -1
        if len([k for k in r.parts if k[0] == "e"]) == 1:
            near = -forward
        line.moveTo(QPointF(x - near * w * 0.7, y - w * 0.8))
        line.lineTo(QPointF(x + near * w * 0.7, y))
        line.lineTo(QPointF(x - near * w * 0.7, y + w * 0.8))
    else:
        bend = -w * 1.1 if how == "happy" else w * 0.9
        base = y + (w * 0.4 if how == "happy" else 0)
        line.moveTo(x - w, base)
        line.quadTo(x, base + bend, x + w, base)
    p.drawPath(line)


def _hand_at(r: Rig, at: tuple[float, float], forward: float) -> tuple[float, float]:
    """(forward, up) shares as a place in the art: forward from the body's own side, up from the ground."""
    size = r.ground - r.top
    side = r.span + size * 0.10 if at[1] > 0.7 else r.half + size * 0.07  # past its head when it's held up
    reach = min(abs(at[0]), 0.45) / 0.45 * side + max(0.0, abs(at[0]) - 0.45) * size
    reach = math.copysign(reach, at[0])
    return r.middle + reach * forward, r.ground - at[1] * min(size, 160.0)


def _stand(p, r: Rig, pose: Pose, forward: float) -> None:
    """Where the whole critter goes in this pose (p: a QPainter or a QTransform)."""
    p.translate(pose.along * forward, -pose.lift)
    if pose.face != 1.0:
        _about(p, r.middle, r.ground, sx=pose.face)
    if pose.tilt:
        _about(p, r.middle, r.ground, pose.tilt * forward)
    if r.four and (pose.front or pose.back):  # up on its back legs
        hind = r.parts[r.legs[0 if forward > 0 else -1]]
        high = max(at[1] - 0.35 for at in (pose.front, pose.back) if at)
        _about(p, (hind[0] + hind[2]) / 2, r.ground, -34 * min(0.65, max(0.12, high)) * forward)


def _body(p, r: Rig, pose: Pose, forward: float) -> None:
    """The body on its feet: off the ground, squashed, leaning (p: a QPainter or a QTransform)."""
    p.translate(0, -pose.up)
    _about(p, r.middle, r.ground, sx=pose.sx, sy=pose.sy,
           shear=-pose.lean * 0.35 * forward / max(40.0, r.ground - r.top))


def _bent(r: Rig, pose: Pose, forward: float, x: float, y: float) -> tuple[float, float]:
    """Where a point of the body goes as it bends into a lean: the feet stay, the top goes furthest."""
    high = max(0.0, r.ground - y) / max(40.0, r.ground - r.top)
    return x + pose.lean * 0.85 * forward * high * high, y


def _slide(r: Rig, box, pose: Pose, forward: float) -> float:
    """How far a piece of the face goes as the head turns: never off the side of it."""
    slide = r.look * pose.turn * forward
    room = r.half * 0.94
    if slide > 0:
        return min(slide, max(0.0, r.middle + room - box[2]))
    return max(slide, min(0.0, r.middle - room - box[0]))


def _shaped(r: Rig, item: Item, pose: Pose, forward: float) -> Item:
    """A piece of the body as this pose bends it, and its face turned."""
    slide = _slide(r, item.box, pose, forward) if item.face else 0.0
    if not slide and not pose.lean:
        return item

    def moved(path, slide: float):
        from PySide6.QtGui import QPainterPath

        path = QPainterPath(path)
        for i in range(path.elementCount()):
            e = path.elementAt(i)
            x, y = _bent(r, pose, forward, e.x, e.y)
            if slide:  # the far cheek closes up as the head turns
                x += slide - (e.x - r.middle) * 0.08 * abs(pose.turn)
            path.setElementPositionAt(i, x, y)
        return path

    path = moved(item.path, slide)
    box = path.controlPointRect()
    old = item.path.controlPointRect()
    dx, dy = box.center().x() - old.center().x(), box.center().y() - old.center().y()
    x0, y0, x1, y1 = item.box
    return replace(item, path=path, clips=[moved(c, 0.0) for c in item.clips],
                   box=(x0 + dx, y0 + dy, x1 + dx, y1 + dy),
                   moves=[(kind, *_bent(r, pose, forward, x, y)) for kind, x, y in item.moves])


def _head(r: Rig, pose: Pose, scale: float, right: bool) -> tuple[float, float]:
    """Where the top of its head is: (pixels to the right of its feet, pixels above them)."""
    from PySide6.QtGui import QTransform

    forward = -1.0 if r.left else 1.0
    t = QTransform()
    _stand(t, r, pose, forward)
    _body(t, r, pose, forward)
    x, y = t.map(*_bent(r, pose, forward, r.middle, r.top))
    return (x - r.middle) * scale * (1 if right != r.left else -1), (r.ground - y) * scale


def _paint(p, r: Rig, pose: Pose, glimmer: bool, flip: bool = False) -> None:
    """The critter in `pose`, its art's own 200 x 200 measures."""
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QPainterPath, QPen

    forward = -1.0 if r.left else 1.0
    size = r.ground - r.top
    p.save()
    _stand(p, r, pose, forward)
    hands = {}
    arms = ("a1", "a0") if forward > 0 else ("a0", "a1")  # (front, back)
    for part, at in zip(arms, (pose.front, pose.back), strict=True):
        if at is not None and not r.four and not r.winged:
            hands[part] = _hand_at(r, at, forward)

    def paw(part: str) -> None:
        x, y = hands[part]
        big = min(size, 150.0) * 0.074 * (pose.fist if part == arms[0] else 1.0)
        ink, skin = critter_light.colour(r.ink[1 if glimmer else 0]), critter_light.colour(r.hand[1 if glimmer else 0])
        side = math.copysign(1.0, x - r.middle) if part != arms[0] or pose.fist == 1.0 else forward
        sx, sy = r.middle + side * r.half * 0.88, r.ground - size * 0.40
        reach = min(size, 150.0) * (0.42 if pose.fist == 1.0 or part != arms[0] else 0.30 + 0.14 * pose.fist)
        far = math.hypot(x - sx, y - sy)
        reach = max(reach, abs(x - sx) * 1.35)  # (long enough to show past a big head)
        if far > reach:  # a stubby arm: only so long
            x, y = sx + (x - sx) * reach / far, sy + (y - sy) * reach / far
        arm = QPainterPath(QPointF(sx, sy))  # an arm out of its side, a little bent, and the paw
        arm.quadTo(QPointF((sx + x) / 2 + side * 3, (sy + y) / 2 + 5), QPointF(x, y))
        p.save()
        _body(p, r, pose, forward)
        p.setBrush(Qt.BrushStyle.NoBrush)
        for colour, wide in ((ink, big * 1.05 + 7), (skin, big * 1.05)):
            p.setPen(QPen(colour, wide, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawPath(arm)
            p.setPen(QPen(ink, 7) if colour is ink else Qt.PenStyle.NoPen)
            p.setBrush(colour)
            p.drawEllipse(QPointF(x, y), big, big * 0.94)
            p.setBrush(Qt.BrushStyle.NoBrush)
        critter_light.limb(p, arm, big * 1.05, flip)
        ball = QPainterPath()
        ball.addEllipse(QPointF(x, y), big, big * 0.94)
        critter_light.form(p, ball, (x - big, y - big, x + big, y + big), flip)
        p.restore()

    # (arms worth the name are turned to point there; little paws are drawn again, on an arm that reaches)
    own = "a0" in r.parts and max(r.parts["a0"][2] - r.parts["a0"][0], r.parts["a0"][3] - r.parts["a0"][1]) >= 26
    # the far hand goes behind the body, and so does one held up: beside its head, never over its face
    behind = [a for a, at in zip(arms, (pose.front, pose.back), strict=True)
              if not own and a in hands and (a == arms[1] or at[1] > 0.7)]
    for part in behind:
        paw(part)
    shut = pose.eyes not in ("open", "half")
    done: set[str] = set()
    for item in r.items:
        part = item.part
        if part in hands and not own:
            continue
        p.save()
        if part[0] == "l":
            p.translate(0, -pose.up * 0.35)
            if pose.sy > 1.1 or pose.sy < 0.9 or pose.lean:
                p.translate(-pose.lean * 0.12 * forward, 0)
            _leg_move(p, r, part, pose, forward)
        else:
            _body(p, r, pose, forward)
            item = _shaped(r, item, pose, forward)
            for kind, x, y in item.moves:
                _own_move(p, kind, x, y, pose.sway)
            if part in hands and own:
                _arm_move(p, r, part, hands[part])
            elif part[0] == "e" and shut:
                if part not in done:
                    done.add(part)
                    x0, y0, x1, y1 = r.parts[part]
                    x, y = _bent(r, pose, forward, (x0 + x1) / 2, (y0 + y1) / 2)
                    p.translate(x - (x0 + x1) / 2 + _slide(r, r.parts[part], pose, forward), 0)
                    _eyes(p, r, part, pose.eyes, glimmer, forward)
                p.restore()
                continue
            elif part[0] == "e":
                x0, y0, x1, y1 = r.parts[part]
                x = _bent(r, pose, forward, (x0 + x1) / 2, (y0 + y1) / 2)[0] + _slide(r, r.parts[part], pose, forward)
                big = EYES if r.look else 1.0
                _about(p, x, (y0 + y1) / 2, sx=big, sy=0.45 if pose.eyes == "half" else big)
        _paint_item(p, item, glimmer, flip)
        p.restore()
    if not own and arms[0] in hands and arms[0] not in behind:
        paw(arms[0])
    p.setClipping(False)
    p.setPen(Qt.PenStyle.NoPen)
    p.restore()


def _arm_move(p, r: Rig, part: str, to: tuple[float, float]) -> None:
    """An arm the art has: turned about its shoulder to point at `to`."""
    x0, y0, x1, y1 = r.parts[part]
    left = (x0 + x1) / 2 < r.middle
    stalk = y1 - y0 > 55  # a claw on a stalk
    raised = stalk or (y0 + y1) / 2 < (r.ground + r.top) / 2
    sx, sy = (x1 if left else x0), (y1 if raised else y0)  # the shoulder: its inner end
    now = math.atan2((y0 + y1) / 2 - sy, (x0 + x1) / 2 - sx)
    want = math.atan2(to[1] - sy, to[0] - sx)
    turn = (math.degrees(want - now) + 180) % 360 - 180
    if raised:  # held up already (a crab's claws): it only waves them
        sx, turn = sx if stalk else (x0 + x1) / 2, max(-13.0, min(13.0, turn))
    else:
        p.translate((to[0] - sx) * 0.12, (to[1] - sy) * 0.12)
    _about(p, sx, sy, turn)


def strip(name: str, glimmer: bool, side: int, right: bool, action: str, gray: bool = False) -> Strip | None:
    """An action's frames, the critter `side` pixels tall, painted once and kept."""
    key = (name, glimmer, side, right, action, gray)
    with _LOCK:
        kept = _STRIPS.get(key)
        if kept is not None:
            _STRIPS.move_to_end(key)
            return kept
        r = rig(name)
    if r is None or action not in ACTIONS:
        return None
    made = _modelled(r, glimmer, side, right, action, gray) or _painted(r, glimmer, side, right, action, gray)
    with _LOCK:
        _STRIPS[key] = made
        MADE[0] += 1
        held = sum(s.image.sizeInBytes() for s in _STRIPS.values())
        while held > MOST_BYTES and len(_STRIPS) > 1:
            held -= _STRIPS.popitem(last=False)[1].image.sizeInBytes()
    return made


def half(name: str) -> float:
    """Half its body's width as a share of the walkers' size (0.45 until its drawing is loaded, never from here)."""
    r = _RIGS.get(name)
    if r is None:
        return 0.45
    film = critter_models.info(name)
    if film:
        return min(0.8, film["half"] / film["tall"] * (r.ground - r.top) / r.full)
    return min(0.8, r.half / r.full)


def ready(name: str, glimmer: bool, side: int, right: bool, action: str, gray: bool = False) -> Strip | None:
    """strip(), painted on a thread of its own: None until it's there (a few tenths of a second), so no frame waits for it."""
    key = (name, glimmer, side, right, action, gray)
    with _LOCK:
        kept = _STRIPS.get(key)
        if kept is not None:
            _STRIPS.move_to_end(key)
            return kept
        if key in _WANTED or action not in ACTIONS:
            return None
        _WANTED.add(key)
        _QUEUE.put(key)
        if not _WORKER:
            _WORKER.append(threading.Thread(target=_work, name="critter-strips", daemon=True))
            _WORKER[0].start()
    return None


def _work() -> None:
    while True:
        key = _QUEUE.get()
        try:
            strip(*key)
        except Exception:  # noqa: BLE001 (that critter stays a still picture)
            log.warning("chat walkers: a critter's moves couldn't be painted", exc_info=True)
            continue  # (still in _WANTED: not tried again)
        with _LOCK:
            _WANTED.discard(key)


def _palette(r: Rig) -> list[tuple[tuple, tuple]]:
    """The drawn critter's colours and what each turns into when it's a glimmer: (plain, glimmer) RGB, 0..255."""
    pairs = {}
    for item in r.items:
        plain, glimmer = item.paints
        for a, b in zip(plain[:2], glimmer[:2], strict=True):
            if isinstance(a, str) and isinstance(b, str) and a[6:] != "00":
                pairs.setdefault(tuple(int(a[i:i + 2], 16) for i in (0, 2, 4)), tuple(int(b[i:i + 2], 16) for i in (0, 2, 4)))
            elif isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):  # gradients: stop by stop
                for one, two in zip(_stops(a), _stops(b), strict=False):
                    pairs.setdefault(one, two)
    return list(pairs.items())


def _stops(fill) -> list[tuple]:
    """Every colour named in a gradient."""
    out = []
    for part in fill:
        if isinstance(part, str) and len(part) == 8:
            out.append(tuple(int(part[i:i + 2], 16) for i in (0, 2, 4)))
        elif isinstance(part, (list, tuple)):
            out += _stops(part)
    return out


def _modelled(r: Rig, glimmer: bool, side: int, right: bool, action: str, gray: bool) -> Strip | None:
    """The move from the critter's 3D film (critter_models), or None when it has none. It stands as tall as its
    drawing does."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage

    film = critter_models.frames(r.name, action)
    if film is None:
        return None
    pictures, heads = film
    known = critter_models.info(r.name)
    if glimmer:
        pictures = critter_models.recoloured(pictures, _palette(r))
    seen = pictures[..., 3].max(axis=0) > 6
    rows, cols = np.flatnonzero(seen.any(axis=1)), np.flatnonzero(seen.any(axis=0))
    y0, y1, x0, x1 = int(rows[0]), int(rows[-1]) + 1, int(cols[0]), int(cols[-1]) + 1
    size = r.ground - r.top
    scale = side * size / r.full / known["tall"]
    w, h = max(1, math.ceil((x1 - x0) * scale)), max(1, math.ceil((y1 - y0) * scale))
    n = len(pictures)
    across = max(1, min(n, ACROSS // w))
    rows = math.ceil(n / across)
    grid = np.zeros((rows * across, h, w, 4), np.uint8)
    for i, picture in enumerate(pictures):
        cut = np.ascontiguousarray(picture[y0:y1, x0:x1])
        image = QImage(cut.data, x1 - x0, y1 - y0, (x1 - x0) * 4, QImage.Format.Format_ARGB32)
        image = image.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied).scaled(
            w, h, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
        grid[i] = np.frombuffer(image.constBits(), np.uint8).reshape(h, w, 4)
    if not right:
        grid = grid[:, :, ::-1]
    if gray:
        grid = _grayed(grid)
    grid = np.ascontiguousarray(grid.reshape(rows, across, h, w, 4).transpose(0, 2, 1, 3, 4).reshape(rows * h, across * w, 4))
    image = QImage(grid.data, across * w, rows * h, across * w * 4, QImage.Format.Format_ARGB32_Premultiplied).copy()
    sx, sy = w / (x1 - x0), h / (y1 - y0)
    foot_x, foot_y = (known["foot"][0] - x0) * sx, (known["foot"][1] - y0) * sy
    way = 1 if right else -1
    return Strip(f"critter:{r.name}:{int(glimmer)}:{side}:{int(right)}:{action}:{int(gray)}", image, n, w, h,
                 foot_x if right else w - foot_x, foot_y, [(x * sx * way, y * sy) for x, y in heads],
                 known["half"] * sx, known["tall"] * sy)


def _painted(r: Rig, glimmer: bool, side: int, right: bool, action: str, gray: bool) -> Strip:
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage, QPainter

    shown = poses(r, action)
    size = r.ground - r.top
    scale = side / r.full
    # room for the biggest pose (each frame is then cut to what the action really uses)
    most = max(size, r.wide)
    wide, high = int(math.ceil((most * 1.3 + 200) * scale)), int(math.ceil((most * 1.9 + 90) * scale))
    foot = int(math.ceil((most * 0.6 + 40) * scale))
    # painted at twice the size and brought down: smooth where a piece is cut by another's outline
    sheet = QImage(wide * 2, high * 2, QImage.Format.Format_ARGB32_Premultiplied)
    frames = []
    for pose in shown:
        sheet.fill(Qt.GlobalColor.transparent)
        p = QPainter(sheet)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.translate(wide, (high - foot) * 2)
        p.scale(scale * 2 * (1 if right != r.left else -1), scale * 2)
        p.translate(-r.middle, -r.ground)
        _paint(p, r, pose, glimmer, right == r.left)
        p.end()
        frames.append(sheet.scaled(wide, high, Qt.AspectRatioMode.IgnoreAspectRatio,
                                   Qt.TransformationMode.SmoothTransformation))
    whole = np.stack([np.frombuffer(f.constBits(), np.uint8).reshape(high, f.bytesPerLine(), 1)[:, :wide * 4, 0]
                      .reshape(high, wide, 4) for f in frames])
    for i, pose in enumerate(shown):
        if abs(pose.tilt) > 60:  # on its back: set down on the ground whatever its shape
            low = int(np.flatnonzero(whole[i, ..., 3].max(axis=1) > 60)[-1]) + 1
            whole[i] = np.roll(whole[i], high - foot - int(pose.lift * scale) - low, axis=0)
    seen = whole[..., 3].max(axis=0) > 4
    rows, cols = np.flatnonzero(seen.any(axis=1)), np.flatnonzero(seen.any(axis=0))
    y0, y1 = max(0, int(rows[0]) - 1), min(high, int(rows[-1]) + 2)
    x0, x1 = max(0, int(cols[0]) - 1), min(wide, int(cols[-1]) + 2)
    cut = whole[:, y0:y1, x0:x1]
    if gray:
        cut = _grayed(cut)
    n, h, w, _ = cut.shape
    across = max(1, min(n, ACROSS // w))
    rows = math.ceil(n / across)
    grid = np.zeros((rows * across, h, w, 4), np.uint8)
    grid[:n] = cut
    grid = np.ascontiguousarray(grid.reshape(rows, across, h, w, 4).transpose(0, 2, 1, 3, 4).reshape(rows * h, across * w, 4))
    image = QImage(grid.data, across * w, rows * h, across * w * 4, QImage.Format.Format_ARGB32_Premultiplied).copy()
    return Strip(f"critter:{r.name}:{int(glimmer)}:{side}:{int(right)}:{action}:{int(gray)}", image, n, w, h,
                 wide / 2 - x0, high - foot - y0, [_head(r, pose, scale, right) for pose in shown],
                 r.half * scale, size * scale)


def _grayed(pixels: np.ndarray) -> np.ndarray:
    light = (pixels[..., 0] * 0.11 + pixels[..., 1] * 0.59 + pixels[..., 2] * 0.30).astype(np.uint8)
    out = pixels.copy()
    for channel in range(3):
        out[..., channel] = light
    return out
