"""Acorn Toss: viewers throw acorns, berries and more at your stream from the SprigCast Twitch extension, and each
one splats where they aimed. Drawn by SprigCast itself (no web page, no browser overlay).

Add Acorn Toss (+ → Plugins → Acorn Toss) to the blooms it should show on: it gets its own sprig filling the canvas,
on top of everything else, and stays see-through. Viewers open the extension on Twitch (the Throw tab, or the
button on the video), pick something, tap where it should land, and it flies in from the bottom and splats there.
Each costs Chat Bot points (your "Leaves"), set per item; a viewer waits Each Viewer Waits between throws.

    Acorn, Berry, Pinecone, Leaf Pile, Mud Ball    our own throwables, each with its own splat and sound (on/off and
                                                   a cost each)
    Your Pictures      a folder of your own pictures: each one is a throwable named after its file (Your Cost each)
    Free Throw Every   each viewer gets one free throw this often (off)
    Acorn Storm        once viewers spend Storm Goal points on throws in a stream, every throw is free for Storm
                       Lasts, with a bar on stream (off)
    Most On Screen     past it, the oldest splat goes first (12)
    Size               Small, Medium or Large
    Splats Stay        how long a splat stays before it drips off (4 s)
    Sounds             each throwable has its own volume

Light on purpose: nothing is drawn while nothing is on screen, each picture is made once, and with the new engine
the throws are a list the engine draws.

Apps: {"do": "acorns.throw", "item": "acorn", "x": 0.5, "y": 0.4} throws one (a test, or your own events),
{"do": "acorns.clear"} wipes the screen.

A SprigCast store plugin: add it from Tools → Plugin store.
"""

from __future__ import annotations

import logging
import math
import random
import threading
import time
import weakref
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from sprigcast.control.native import ApiError, register_action
from sprigcast.core import drawn, motion, painted
from sprigcast.core.source import Source, register

log = logging.getLogger(__name__)

PLUGIN = {"id": "acorn_toss", "name": "Acorn Toss", "version": 72, "adds": "Source", "platforms": ("twitch",),
          "works_with": "The SprigCast Twitch extension",
          "about": "Viewers throw acorns, berries and more at your stream from the Twitch extension. Each splats where they aim.",
          "new": "New: viewers aim and throw from the Twitch extension, for Leaves or Bits (you pick for each), and the throwables are drawn like the critters."}

KIND = "acorn_toss"
W, H = 1920, 1080
# (id, name, usual cost, colour of its splat): our own art, drawn below (user 2026-12-23: own art only)
# (user 2026-12-23 "implement bits as well") Bits a throw costs, from the extension's products in the developer
# console (throw-<n>: the Bits amounts in BITS_TIERS); 0: Leaves only
BITS_TIERS = (0, 10, 25, 50, 100, 250, 500)
BITS_DEFAULT = {"acorn": 10, "berry": 10, "pinecone": 25, "leaves": 25, "mud": 50}
# (user 2026-12-23 "acorn toss points for some bits for others") how each throwable is paid for in the Twitch extension
PAY_WAYS = (("both", "Leaves or Bits"), ("leaves", "Leaves Only"), ("bits", "Bits Only"))
PAY_DEFAULT = {"acorn": "leaves", "berry": "leaves", "leaves": "leaves", "pinecone": "both", "mud": "bits",
               "custom": "both"}
ITEMS = (("acorn", "Acorn", 50, "#8a5a2b"), ("berry", "Berry", 50, "#c0304a"), ("pinecone", "Pinecone", 100, "#6d4a2a"),
         ("leaves", "Leaf Pile", 100, "#d9822b"), ("mud", "Mud Ball", 200, "#5e4128"))
NAMES = {i: n for i, n, _c, _s in ITEMS}
FLY_S = 0.6
POP_S = 0.18
FADE_S = 0.8
MOST_FPS = 30
PICTURE_TYPES = (".png", ".webp", ".jpg", ".jpeg", ".gif")
CUSTOM_MOST = 12
_LEAVES: weakref.WeakValueDictionary = weakref.WeakValueDictionary()


@dataclass
class Throw:
    item: str
    x: float  # where it lands, 0 to 1 of the canvas
    y: float
    born: float
    name: str = ""
    turn: float = 0.0
    seed: int = 0
    side: float = 0.0  # where it comes from along the bottom, -1 to 1 of a third of the width
    heard: set = field(default_factory=set)  # its sounds already played


_LOCK = threading.Lock()
THROWS: list[Throw] = []
_LAST: dict[str, float] = {}  # viewer key -> when they last threw
_FREE: dict[str, float] = {}  # viewer key -> when they last threw for free
_SETTINGS: dict[str, Any] = {}  # the leaf's settings, for the extension (the UI thread)
SIZES = (("small", "Small"), ("medium", "Medium"), ("large", "Large"))
SIZE_PX = {"small": 100, "medium": 150, "large": 220}
STORM = {"spent": 0, "until": 0.0, "bar_until": 0.0}  # this stream's points toward the Acorn Storm, and the storm


def size_px(settings: dict[str, Any]) -> float:
    return SIZE_PX.get(str(settings.get("size_pick") or "medium"), 150)


def storm_on(now: float) -> bool:
    return STORM["until"] > now


def storm_view(settings: dict[str, Any], now: float) -> dict | None:
    """For the extension: {"goal", "spent"} toward the storm, or {"until": unix s} while it blows."""
    goal = int(_n(settings, "storm_goal", 0, 0, 10_000_000))
    if not goal:
        return None
    if storm_on(now):
        return {"until": int(time.time() + STORM["until"] - now)}
    return {"goal": goal, "spent": min(goal, int(STORM["spent"]))}


def new_stream() -> None:
    """The stream started again: the storm's goal starts from nothing."""
    STORM.update(spent=0, until=0.0, bar_until=0.0)


def _n(settings: dict[str, Any], key: str, default: float, low: float, high: float) -> float:
    try:
        return min(high, max(low, float(settings.get(key, default))))
    except (TypeError, ValueError):
        return default


def custom_pictures(settings: dict[str, Any]) -> list[Path]:
    folder = str(settings.get("folder") or "").strip().strip('"')
    if not folder:
        return []
    try:
        found = sorted(p for p in Path(folder).iterdir() if p.suffix.lower() in PICTURE_TYPES and p.is_file())
    except OSError:
        return []
    return found[:CUSTOM_MOST]


def menu(settings: dict[str, Any]) -> list[list]:
    """What viewers can throw: [id, name, cost in points (-1: not for points), Bits (0: none)] (the extension's Throw tab)."""
    s = {**AcornTossSource.defaults, **settings}
    out = [[i, n, int(_n(s, f"cost_{i}", c, 0, 10_000_000)) if _leaves_ok(s, i) else -1, bits_of(s, i)]
           for i, n, c, _ in ITEMS if s.get(f"on_{i}", True)]
    cost = int(_n(s, "custom_cost", 100, 0, 10_000_000)) if _leaves_ok(s, "custom") else -1
    out += [[f"my:{p.stem[:30]}", p.stem.replace("_", " ").replace("-", " ").title()[:30], cost, bits_of(s, "custom")]
            for p in custom_pictures(s)]
    return [row for row in out if row[2] >= 0 or row[3] > 0]  # one that can't be paid for at all isn't shown


def pay_way(settings: dict[str, Any], item: str) -> str:
    way = str(settings.get(f"pay_{item}", PAY_DEFAULT.get(item, "both")))
    return way if way in dict(PAY_WAYS) else "both"


def _leaves_ok(settings: dict[str, Any], item: str) -> bool:
    return bool(settings.get("pay_points", True)) and pay_way(settings, item) != "bits"


def bits_of(settings: dict[str, Any], item: str) -> int:
    """Bits a throw of `item` costs in the Twitch extension (0: not for Bits)."""
    if pay_way(settings, item) == "leaves":
        return 0
    try:
        bits = int(settings.get(f"bits_{item}", BITS_DEFAULT.get(item, 25)))
    except (TypeError, ValueError):
        return 0
    return bits if bits in BITS_TIERS else 0


def throw(item: str, x: float, y: float, name: str = "", now: float | None = None) -> Throw:
    now = time.monotonic() if now is None else now
    rnd = random.Random()
    t = Throw(item, min(1.0, max(0.0, x)), min(1.0, max(0.0, y)), now, name, rnd.uniform(-1, 1), rnd.randrange(1 << 30),
              rnd.uniform(-1, 1))
    with _LOCK:
        THROWS.append(t)
    return t


def from_viewer(key: str, name: str, item: str, x: float, y: float, now: float | None = None, bits: int = 0) -> str:
    """A throw from the Twitch extension (extension_acts, the UI thread): what to tell the viewer. `bits`: paid with
    that many Bits (Twitch's receipt checked by the helper): it always flies, with no wait and no points."""
    from sprigcast import viewer_requests

    settings = dict(_SETTINGS)
    if not settings:
        return "Acorn Toss isn't on screen right now."
    choice = next((row for row in menu(settings) if row[0] == item), None)
    if choice is None:
        return "That isn't something you can throw right now."
    now = time.monotonic() if now is None else now
    if bits > 0 and choice[3] > 0:
        throw(item, x, y, name, now)
        log.info("acorn toss: a viewer threw with Bits from the Twitch extension")
        if settings.get("say_chat", False) or settings.get("say_bits", True):
            from sprigcast import community

            community.say(f"{name} threw {_a(choice[1])} for {bits} Bits!")
        return f"Your {choice[1]} is on its way! Thanks for the {bits} Bits."
    if bits > 0:  # paid, but this one isn't sold for Bits now: never lose a purchase
        throw(item, x, y, name, now)
        return f"Your {choice[1]} is on its way! Thanks for the {bits} Bits."
    if choice[2] < 0 and not storm_on(now):  # the Storm makes every throw free, the Bits-only ones too
        return f"{choice[1]}s are for Bits only here."
    gap = _n(settings, "cooldown", 10, 0, 3600)
    if now - _LAST.get(key, -1e9) < gap:
        return f"Your arm needs a rest: throw again in {max(1, int(gap - (now - _LAST[key]) + 0.999))} s."
    free_every = _n(settings, "free_every", 0, 0, 86400)
    free = storm_on(now) or (choice[2] >= 0 and free_every > 0 and now - _FREE.get(key, -1e9) >= free_every)
    if not free:
        why = viewer_requests.charge(key, choice[2])
        if why:
            return why
        goal = int(_n(settings, "storm_goal", 0, 0, 10_000_000))
        if goal and choice[2] > 0:
            STORM["spent"] += choice[2]
            STORM["bar_until"] = now + 6
            if STORM["spent"] >= goal:
                STORM.update(spent=0, until=now + _n(settings, "storm_s", 60, 10, 600))
                if settings.get("say_storm", True):
                    from sprigcast import community

                    community.say("ACORN STORM! Every throw is free for a little while. Open the SprigCast extension to throw!")
    elif not storm_on(now):
        _FREE[key] = now
    _LAST[key] = now
    for k in [k for k, at in _LAST.items() if now - at > max(gap, 60)]:
        del _LAST[k]
    throw(item, x, y, name, now)
    log.info("acorn toss: a viewer threw from the Twitch extension")
    if settings.get("say_chat", False):
        from sprigcast import community

        community.say(f"{name} threw {_a(choice[1])}!")
    return f"Your free {choice[1]} is on its way!" if free else f"Your {choice[1]} is on its way!"


def _a(name: str) -> str:
    return f"an {name}" if name[:1].lower() in "aeiou" else f"a {name}"


# Our own art: each throwable and its splat, painted once at the size asked ---------------------------------------


def _painter(px: int):
    from PySide6.QtGui import QImage, QPainter

    image = QImage(px, px, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(0)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    return image, p


def paint_item(item: str, px: int = 128):
    """One throwable as a picture (also the extension's own picture of it: tools/pack.py)."""
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QBrush, QColor, QPainterPath, QPen, QRadialGradient

    image, p = _painter(px)
    try:
        p.scale(px / 100, px / 100)
        outline = QPen(QColor("#2b1d12"), 3.2)
        outline.setJoinStyle(Qt.PenJoinStyle.RoundJoin)

        def shaded(rect: QRectF, light: str, dark: str) -> QBrush:
            g = QRadialGradient(rect.center() + QPointF(-rect.width() * 0.2, -rect.height() * 0.25), rect.width() * 0.7)
            g.setColorAt(0, QColor(light))
            g.setColorAt(1, QColor(dark))
            return QBrush(g)

        if item == "acorn":
            body = QRectF(24, 34, 52, 58)
            path = QPainterPath()
            path.moveTo(24, 46)
            path.cubicTo(22, 74, 40, 92, 50, 96)
            path.cubicTo(60, 92, 78, 74, 76, 46)
            path.closeSubpath()
            p.setPen(outline)
            p.setBrush(shaded(body, "#e0a066", "#9a5f2c"))
            p.drawPath(path)
            cap = QRectF(18, 24, 64, 30)
            p.setBrush(shaded(cap, "#a37a4c", "#5c3d1f"))
            p.drawChord(cap, 0, 180 * 16)
            p.drawRect(QRectF(18, 38, 64, 9))
            p.setPen(QPen(QColor("#3c2814"), 1.6))
            for i in range(6):
                p.drawLine(QPointF(24 + i * 10, 30), QPointF(20 + i * 10, 46))
            p.setPen(outline)
            p.setBrush(QColor("#5c3d1f"))
            p.drawRoundedRect(QRectF(46, 10, 8, 16), 3, 3)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 255, 255, 90))
            p.drawEllipse(QRectF(34, 54, 9, 18))
        elif item == "berry":
            p.setPen(outline)
            for cx, cy in ((38, 58), (62, 58), (50, 40), (50, 74), (34, 76), (66, 76)):
                rect = QRectF(cx - 17, cy - 17, 34, 34)
                p.setBrush(shaded(rect, "#ff7a8a", "#a01c34"))
                p.drawEllipse(rect)
            p.setBrush(QColor("#4f9a3c"))
            leaf = QPainterPath()
            leaf.moveTo(50, 26)
            leaf.cubicTo(36, 8, 22, 18, 30, 26)
            leaf.cubicTo(38, 32, 46, 30, 50, 26)
            leaf.cubicTo(54, 30, 62, 32, 70, 26)
            leaf.cubicTo(78, 18, 64, 8, 50, 26)
            p.drawPath(leaf)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 255, 255, 110))
            p.drawEllipse(QRectF(28, 50, 7, 7))
            p.drawEllipse(QRectF(54, 50, 7, 7))
        elif item == "pinecone":
            p.setPen(outline)
            p.setBrush(shaded(QRectF(26, 12, 48, 82), "#b9895a", "#5e3c1e"))
            p.drawEllipse(QRectF(26, 12, 48, 82))
            p.setPen(QPen(QColor("#3a2412"), 2.2))
            p.setBrush(QColor("#8c6238"))
            for row in range(6):
                y = 22 + row * 12
                count = 3 if row in (0, 5) else 4
                for i in range(count):
                    x = 50 + (i - (count - 1) / 2) * 11
                    p.drawChord(QRectF(x - 6, y - 4, 12, 12), 180 * 16, 180 * 16)
            p.setPen(outline)
            p.setBrush(QColor("#4f9a3c"))
            p.drawRoundedRect(QRectF(46, 4, 8, 12), 3, 3)
        elif item == "leaves":
            for colour, angle, dx in (("#e0a12b", -35, -12), ("#c4452c", 25, 12), ("#f0c23a", 0, 0)):
                p.save()
                p.translate(50 + dx, 54)
                p.rotate(angle)
                leaf = QPainterPath()
                leaf.moveTo(0, -38)
                leaf.cubicTo(26, -20, 22, 20, 0, 36)
                leaf.cubicTo(-22, 20, -26, -20, 0, -38)
                p.setPen(outline)
                p.setBrush(QColor(colour))
                p.drawPath(leaf)
                p.setPen(QPen(QColor("#6b3a14"), 2))
                p.drawLine(QPointF(0, -32), QPointF(0, 40))
                p.restore()
        else:  # mud: a lumpy ball
            path = QPainterPath()
            rnd = random.Random(3)
            points = [(50 + math.cos(a) * r, 52 + math.sin(a) * r) for a, r in
                      ((i * math.tau / 12, 34 + rnd.uniform(-5, 5)) for i in range(12))]
            path.moveTo(*points[0])
            for i in range(12):
                a, b = points[i], points[(i + 1) % 12]
                path.quadTo(a[0], a[1], (a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
            path.closeSubpath()
            p.setPen(outline)
            p.setBrush(shaded(QRectF(16, 18, 68, 68), "#9b7448", "#4a3018"))
            p.drawPath(path)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#3a2412"))
            for cx, cy, r in ((40, 44, 5), (60, 62, 6), (56, 38, 3), (36, 66, 4)):
                p.drawEllipse(QRectF(cx - r, cy - r, 2 * r, 2 * r))
    finally:
        p.end()
    return image


def paint_splat(item: str, colour: str, px: int = 256, seed: int = 0):
    """Where it hit: a splash in its colour with drops around it, and a bit of it left in the middle."""
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QPainterPath

    image, p = _painter(px)
    try:
        rnd = random.Random(seed)
        p.scale(px / 200, px / 200)
        base = QColor(colour)
        p.setPen(Qt.PenStyle.NoPen)
        if item == "leaves":  # leaves scatter instead of splashing
            for i in range(9):
                p.save()
                p.translate(100 + rnd.uniform(-70, 70), 100 + rnd.uniform(-60, 60))
                p.rotate(rnd.uniform(0, 360))
                p.setBrush(QColor(rnd.choice(("#e0a12b", "#c4452c", "#f0c23a", "#d9822b"))))
                leaf = QPainterPath()
                leaf.moveTo(0, -18)
                leaf.cubicTo(12, -9, 10, 9, 0, 17)
                leaf.cubicTo(-10, 9, -12, -9, 0, -18)
                p.drawPath(leaf)
                p.restore()
            return image
        path = QPainterPath()
        spikes = 14
        points = []
        for i in range(spikes * 2):
            a = i * math.pi / spikes + rnd.uniform(-0.08, 0.08)
            r = (52 if i % 2 else 70) + rnd.uniform(-10, 14)
            points.append((100 + math.cos(a) * r, 100 + math.sin(a) * r))
        path.moveTo(*points[0])
        for i in range(len(points)):
            a, b = points[i], points[(i + 1) % len(points)]
            path.quadTo(a[0], a[1], (a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
        path.closeSubpath()
        dark = QColor(base)
        dark.setAlpha(230)
        p.setBrush(dark)
        p.drawPath(path)
        light = base.lighter(135)
        light.setAlpha(200)
        p.setBrush(light)
        p.drawEllipse(QRectF(70, 66, 50, 40))
        p.setBrush(dark)
        for _ in range(10):
            a, r, s = rnd.uniform(0, math.tau), rnd.uniform(78, 96), rnd.uniform(4, 11)
            p.drawEllipse(QRectF(100 + math.cos(a) * r - s, 100 + math.sin(a) * r - s, 2 * s, 2 * s))
        for _ in range(3):  # drips, running down past the splash's edge
            x = rnd.uniform(72, 128)
            p.drawRoundedRect(QRectF(x - 5, 120, 10, rnd.uniform(62, 80)), 5, 5)
        if item in NAMES:
            piece = paint_item(item, 70)
            p.setOpacity(0.9)
            p.drawImage(QRectF(68, 64, 64, 64), piece)
    finally:
        p.end()
    return image


def _custom_picture(path: Path, px: int):
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage

    image = QImage(str(path))
    if image.isNull():
        return None
    return image.scaled(px, px, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)


ART = Path(__file__).parent / "assets" / "acorn_toss"
SPLATS_EACH = 3  # <item>-splat-<n>.webp


def _art_folder() -> Path:
    if ART.exists():
        return ART
    from sprigcast import (
        plugin_store,  # installed in the plugins folder: the art stays with SprigCast
    )

    return plugin_store.STORE_DIR / "assets" / "acorn_toss"


def drawn_art(kind: str, item: str, px: int, seed: int = 0):
    """(user 2026-12-23 "draw the throwables properly with proper splatter") the throwable or one of its splats as
    drawn in the critters' cartoon paint (tools/critter_art/models/throwables.py), at px; None when it isn't there."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage

    name = f"{item}.webp" if kind == "item" else f"{item}-splat-{seed % SPLATS_EACH}.webp"
    image = QImage(str(_art_folder() / name))
    if image.isNull():
        return None
    return image.scaled(px, px, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)


class _Pictures:
    def __init__(self):
        self._made: dict[tuple, Any] = {}

    def get(self, kind: str, item: str, px: int, folder: list[Path], seed: int = 0):
        key = (kind, item, px, seed % 4)
        if key in self._made:
            return self._made[key]
        image = None
        if item in NAMES:
            colour = next(c for i, _n, _c, c in ITEMS if i == item)
            image = drawn_art(kind, item, px, seed) or (paint_item(item, px) if kind == "item" else
                                                         paint_splat(item, colour, px, seed % 4))
        elif item.startswith("my:"):
            path = next((p for p in folder if p.stem[:30] == item[3:]), None)
            if path is not None:
                image = _custom_picture(path, px)
                if image is not None and kind == "splat":
                    image = _squashed(image)
        self._made[key] = image
        if len(self._made) > 80:
            self._made.pop(next(iter(self._made)))
        return image


def _squashed(image):
    """Your own picture where it hit: a little flatter and wider, as if it smacked into the screen."""
    from PySide6.QtCore import Qt

    return image.scaled(int(image.width() * 1.25), int(image.height() * 0.8), Qt.AspectRatioMode.IgnoreAspectRatio,
                        Qt.TransformationMode.SmoothTransformation)


PICTURES = _Pictures()


def place(t: Throw, now: float, stay: float, size: tuple[int, int] = (W, H)) -> tuple[str, float, float, float, float, float]:
    """(what's drawn: "item" or "splat" or "", centre x, centre y, scale, turn in degrees, opacity) at this moment."""
    w, h = size
    age = now - t.born
    tx, ty = t.x * w, t.y * h
    if age < FLY_S:  # it flies in from below the bottom edge, in an arc, spinning
        share = age / FLY_S
        sx, sy = tx + t.side * w / 3, h + 120
        peak = min(ty, sy) - h * 0.18
        x = sx + (tx - sx) * share
        y = (1 - share) ** 2 * sy + 2 * (1 - share) * share * peak + share ** 2 * ty
        return "item", x, y, 1.5 - 0.5 * share, (age * 720 * (1 if t.turn >= 0 else -1)) % 360, 1.0
    age -= FLY_S
    if age < POP_S:  # it hits: the splat pops out a little past its size
        share = age / POP_S
        return "splat", tx, ty, 0.5 + 0.6 * math.sin(share * math.pi / 2) + 0.05 * share, t.turn * 40, 1.0
    if age < stay:
        return "splat", tx, ty, 1.0, t.turn * 40, 1.0
    age -= stay
    if age < FADE_S:  # it drips off and fades
        return "splat", tx, ty + 40 * age / FADE_S, 1.0, t.turn * 40, 1.0 - age / FADE_S
    return "", tx, ty, 0.0, 0.0, 0.0


_BAR: dict[str, Any] = {}


def storm_bar(settings: dict[str, Any], now: float):
    """(picture, its words) of the Acorn Storm bar at the top: while it blows, and a few seconds after each paid throw
    moves it on. None: nothing to show. Painted only when its words change."""
    view = storm_view(settings, now)
    if view is None or (not storm_on(now) and now >= STORM["bar_until"]):
        return None
    words = (f"ACORN STORM! Everything's free for {max(0, int(STORM['until'] - now + 0.999))} s" if storm_on(now)
             else f"Acorn Storm {view['spent']:,} / {view['goal']:,}")
    share = 1.0 if storm_on(now) else view["spent"] / max(1, view["goal"])
    key = f"{words}:{share:.2f}"
    if _BAR.get("key") != key:
        _BAR.update(key=key, image=_paint_bar(words, share))
    return _BAR["image"], key


def _paint_bar(words: str, share: float):
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPen

    w, h = 640, 64
    image = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(0)
    p = QPainter(image)
    try:
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor("#2b1d12"), 3))
        p.setBrush(QColor(21, 28, 25, 225))
        p.drawRoundedRect(QRectF(2, 2, w - 4, h - 4), 30, 30)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#e0a066" if share < 1 else "#f0c23a"))
        p.drawRoundedRect(QRectF(8, 8, max(48.0, (w - 16) * share), h - 16), 24, 24)
        font = QFont("Nunito")
        font.setPixelSize(26)
        font.setWeight(QFont.Weight.Black)
        p.setFont(font)
        p.setPen(QColor("#ffffff"))
        p.drawText(QRectF(0, 0, w, h), Qt.AlignmentFlag.AlignCenter, words)
    finally:
        p.end()
    return image


def alive(t: Throw, now: float, stay: float) -> bool:
    return now - t.born < FLY_S + POP_S + stay + FADE_S


# Sound: a whoosh as it's thrown, a splat as it lands (made once, on the first throw) -----------------------------

_SFX: dict[str, np.ndarray] = {}


def sfx(name: str) -> np.ndarray:
    if name in _SFX:
        return _SFX[name]
    from sprigcast.sources.audio import SAMPLE_RATE

    rnd = np.random.default_rng(7 + len(name))
    if name == "whoosh":
        n = int(SAMPLE_RATE * 0.35)
        t = np.linspace(0, 1, n, dtype=np.float32)
        noise = rnd.standard_normal(n).astype(np.float32)
        smooth = np.convolve(noise, np.ones(24, dtype=np.float32) / 24, mode="same")  # softer, airy
        mono = smooth * np.sin(np.pi * t) ** 2 * 0.5
    else:  # "splat", "thud" (a pinecone, an acorn: harder), "rustle" (leaves)
        n = int(SAMPLE_RATE * (0.45 if name == "rustle" else 0.3))
        t = np.arange(n, dtype=np.float32) / SAMPLE_RATE
        noise = rnd.standard_normal(n).astype(np.float32)
        if name == "rustle":
            mono = noise * 0.18 * np.exp(-t * 6) * (0.6 + 0.4 * np.sin(t * 90))
        else:
            low = np.sin(2 * np.pi * (140 if name == "thud" else 90) * t * (1 - t)) * np.exp(-t * 18)
            wet = np.convolve(noise, np.ones(6, dtype=np.float32) / 6, mode="same") * np.exp(-t * (30 if name == "thud" else 14))
            mono = (low * 0.6 + wet * (0.25 if name == "thud" else 0.45)).astype(np.float32)
    mono = mono.astype(np.float32)
    _SFX[name] = np.stack([mono, mono], axis=1)
    return _SFX[name]


LAND_SOUND = {"acorn": "thud", "pinecone": "thud", "leaves": "rustle"}


BITS_CHOICES = tuple((str(b), f"{b} Bits" if b else "Off") for b in BITS_TIERS)


@register(KIND)
class AcornTossSource(Source):
    label = "Acorn Toss"
    defaults = {**{f"on_{i}": True for i, _n, _c, _s in ITEMS}, **{f"cost_{i}": c for i, _n, c, _s in ITEMS},
                **{f"vol_{i}": 100 for i, _n, _c, _s in ITEMS},
                "folder": "", "custom_cost": 100, "cooldown": 10, "free_every": 0, "storm_goal": 0, "storm_s": 60,
                "say_storm": True, "on_screen": 12, "size_pick": "medium", "stay": 4,
                "sound": True, "sound_level": 80, "say_chat": False,
                **{f"bits_{i}": str(BITS_DEFAULT[i]) for i, _n, _c, _s in ITEMS}, "bits_custom": "25", "say_bits": True, "pay_points": True,
                **{f"pay_{i}": PAY_DEFAULT[i] for i in (*(i for i, _n, _c, _s in ITEMS), "custom")}}
    choices = {"size_pick": SIZES, **{f"pay_{i}": PAY_WAYS for i in (*(i for i, _n, _c, _s in ITEMS), "custom")},
               **{f"bits_{i}": BITS_CHOICES for i, _n, _c, _s in ITEMS}, "bits_custom": BITS_CHOICES}
    ranges = {**{f"cost_{i}": (0, 10_000_000, 10, "") for i, _n, _c, _s in ITEMS}, "custom_cost": (0, 10_000_000, 10, ""),
              **{f"vol_{i}": (0, 200, 5, "%") for i, _n, _c, _s in ITEMS},
              "cooldown": (0, 3600, 1, "s"), "on_screen": (1, 60, 1, ""), "free_every": (0, 86400, 30, "s"),
              "storm_goal": (0, 10_000_000, 100, ""), "storm_s": (10, 600, 5, "s"),
              "stay": (1, 30, 1, "s"), "sound_level": (0, 200, 5, "%")}
    labels = {**{f"on_{i}": n for i, n, _c, _s in ITEMS}, **{f"cost_{i}": f"{n} Costs" for i, n, _c, _s in ITEMS},
              "folder": "Your Pictures (a folder)", "custom_cost": "Each of Yours Costs", "cooldown": "Each Viewer Waits",
              **{f"vol_{i}": f"{n} Volume" for i, n, _c, _s in ITEMS},
              "on_screen": "Most On Screen", "size_pick": "Size", "stay": "Splats Stay", "sound": "Sounds",
              "say_chat": "Say Each Throw In Chat", "free_every": "Free Throw Every (0: off)",
              "storm_goal": "Acorn Storm Goal (0: off)", "storm_s": "Storm Lasts", "say_storm": "Say the Storm In Chat",
              **{f"bits_{i}": f"{n} for Bits" for i, n, _c, _s in ITEMS}, "bits_custom": "Each of Yours for Bits",
              "say_bits": "Thank Bits Throws In Chat", "pay_points": "Viewers Can Pay With Chat Bot Points",
              **{f"pay_{i}": f"{n} Is Paid With" for i, n, _c, _s in ITEMS}, "pay_custom": "Yours Are Paid With"}
    cards = (("Throwables", tuple(k for i, _n, _c, _s in ITEMS for k in (f"on_{i}", f"cost_{i}"))),
             ("Your Own", ("folder", "custom_cost")),
             ("Throwing", ("cooldown", "free_every", "on_screen", "size_pick", "stay", "say_chat")),
             ("Paying", ("pay_points", *(k for i, _n, _c, _s in ITEMS for k in (f"pay_{i}", f"bits_{i}")), "pay_custom",
                         "bits_custom", "say_bits")),
             ("Acorn Storm", ("storm_goal", "storm_s", "say_storm")),
             ("Sound", ("sound", "sound_level", *(f"vol_{i}" for i, _n, _c, _s in ITEMS))))
    shows_when = {**{f"bits_{i}": (f"pay_{i}", ("both", "bits")) for i in (*(i for i, _n, _c, _s in ITEMS), "custom")},**{f"cost_{i}": (f"on_{i}", (True,)) for i, _n, _c, _s in ITEMS}, "sound_level": ("sound", (True,)),
                  **{f"vol_{i}": ("sound", (True,)) for i, _n, _c, _s in ITEMS}}
    steps = (("What Viewers Throw", tuple(k for i, _n, _c, _s in ITEMS for k in (f"on_{i}", f"cost_{i}"))
              + ("folder", "custom_cost")),
             ("Paying", ("pay_points", *(k for i, _n, _c, _s in ITEMS for k in (f"pay_{i}", f"bits_{i}")), "pay_custom",
                         "bits_custom", "say_bits")),
             ("Free Throws and the Storm", ("cooldown", "free_every", "storm_goal", "storm_s", "say_storm")),
             ("How It Looks", ("on_screen", "size_pick", "stay", "say_chat", "sound", "sound_level",
                               *(f"vol_{i}" for i, _n, _c, _s in ITEMS))))
    sleeps = True
    own_sprig = (W, H)
    channel_order = painted.Frame.channel_order

    @classmethod
    def sample(cls, settings: dict[str, Any], detail: float = 1.0, simulation: str | None = None):
        """A few throws on their way and landed (the pop-up's Preview)."""
        from PySide6.QtCore import QRectF

        s = {**cls.defaults, **settings}
        image, p = painted.canvas(W, H, detail)
        stay = _n(s, "stay", 4, 1, 30)
        size = size_px(s)
        rows = [r for r in menu(s) if r[0] in NAMES] or [["acorn", "Acorn", 0]]
        spots = ((0.3, 0.4, 1.2), (0.62, 0.3, 0.3), (0.75, 0.62, 1.5), (0.45, 0.7, 0.9))
        for n, (x, y, age) in enumerate(spots):
            t = Throw(rows[n % len(rows)][0], x, y, 0.0, turn=0.3 * n - 0.4, seed=n, side=0.5 - 0.3 * n)
            what, cx, cy, scale, turn, opacity = place(t, age, stay)
            picture = PICTURES.get(what, t.item, int(size * (2 if what == "splat" else 1)), [], t.seed)
            if picture is None:
                continue
            side = size * (2 if what == "splat" else 1) * scale
            p.save()
            p.translate(cx, cy)
            p.rotate(turn)
            p.setOpacity(opacity)
            p.drawImage(QRectF(-side / 2, -side / 2, side, side), picture)
            p.restore()
        p.end()
        return image

    @classmethod
    def simulations(cls, settings: dict[str, Any]) -> list[tuple[str, str, str]]:
        return [("twitch:throw", "A Viewer Throws", "twitch")]

    def simulate(self, simulation: str) -> bool:
        if simulation != "twitch:throw":
            return False
        rows = menu(self.settings) or [["acorn", "Acorn", 0]]
        rnd = random.Random()
        for i in range(3):
            throw(rnd.choice(rows)[0], rnd.uniform(0.2, 0.8), rnd.uniform(0.2, 0.7), "Tester",
                  time.monotonic() + i * 0.35)
        return True

    def __init__(self, source_id: str, settings: dict[str, Any]):
        super().__init__(source_id, settings)
        self._last = 0.0
        self._empty_sent = False
        self._playing: list[list] = []
        self._quiet: np.ndarray | None = None
        self.status = "waiting for a throw"
        _LEAVES[source_id] = self
        _SETTINGS.clear()
        _SETTINGS.update({**self.defaults, **settings})

    def update(self, settings: dict[str, Any]) -> None:
        super().update(settings)
        _SETTINGS.clear()
        _SETTINGS.update({**self.defaults, **settings})

    def wake(self) -> None:
        _SETTINGS.clear()
        _SETTINGS.update({**self.defaults, **self.settings})

    def sleep(self) -> None:
        self._playing = []

    def video_frame(self) -> np.ndarray | drawn.Drawn | None:
        now = time.monotonic()
        stay = _n(self.settings, "stay", 4, 1, 30)
        most = int(_n(self.settings, "on_screen", 12, 1, 60))
        with _LOCK:
            THROWS[:] = [t for t in THROWS if alive(t, now, stay)][-most:]
            shown = [t for t in THROWS if t.born <= now]
        if not shown and storm_bar(self.settings, now) is None:
            self.status = "waiting for a throw"
            if self._empty_sent:
                return None
            self._empty_sent = True
            return painted.clear_frame(W, H)
        if now - self._last < 1.0 / motion.fps(MOST_FPS) - 0.002:
            return None
        self._last, self._empty_sent = now, False
        self.status = f"{len(shown)} on screen"
        size = size_px(self.settings)
        folder = custom_pictures(self.settings) if any(t.item.startswith("my:") for t in shown) else []
        d = drawn.Drawn(W, H)
        for t in shown:
            what, x, y, scale, turn, opacity = place(t, now, stay)
            if not what or opacity <= 0:
                continue
            px = int(size * (2 if what == "splat" else 1))
            picture = PICTURES.get(what, t.item, px, folder, t.seed)
            if picture is None:
                continue
            iw, ih = picture.width(), picture.height()
            side = px * scale
            w, h = (side * iw / ih, side) if ih >= iw else (side, side * ih / iw)
            d.save()
            d.translate(x, y)
            if turn:
                d.rotate(turn)
            d.opacity(opacity)
            d.image(f"acorn:{what}:{t.item}:{px}:{t.seed % 4}", picture, -w / 2, -h / 2, w, h)
            d.restore()
        bar = storm_bar(self.settings, now)
        if bar is not None:
            d.image(f"acorn:bar:{bar[1]}", bar[0], (W - bar[0].width()) / 2, 24, bar[0].width(), bar[0].height())
        return d if drawn.wanted() else d.picture()

    # Sound (mixer thread) ------------------------------------------------------------------------------------------

    def read_block(self, count: int) -> np.ndarray:
        if self.settings.get("sound", True):
            now = time.monotonic()
            with _LOCK:
                throws = list(THROWS)
            for t in throws:
                age = now - t.born
                if 0 <= age < 0.3 and "whoosh" not in t.heard:
                    t.heard.add("whoosh")
                    self._playing.append([sfx("whoosh"), 0])
                if FLY_S <= age < FLY_S + 0.4 and "land" not in t.heard:
                    t.heard.add("land")
                    volume = _n(self.settings, f"vol_{t.item}", 100, 0, 200) / 100
                    self._playing.append([sfx(LAND_SOUND.get(t.item, "splat")) * volume, 0])
        if not self._playing:
            if self._quiet is None or len(self._quiet) != count:
                self._quiet = np.zeros((count, 2), dtype=np.float32)
            return self._quiet
        block = np.zeros((count, 2), dtype=np.float32)
        for playing in self._playing:
            sound, at = playing
            part = sound[at:at + count]
            block[:len(part)] += part
            playing[1] = at + count
        self._playing = [p for p in self._playing if p[1] < len(p[0])][-8:]
        return block * (_n(self.settings, "sound_level", 80, 0, 200) / 100)


# Apps ------------------------------------------------------------------------------------------------------------


def _throw(api, data):
    if not any(s.kind == KIND for s in api.col.sources):
        raise ApiError("not_found", "Add Acorn Toss first (+ → Plugins → Acorn Toss).")
    item = str(data.get("item") or "acorn")
    if item not in NAMES and not item.startswith("my:"):
        raise ApiError("bad_request", f"item: one of {', '.join(NAMES)} (or my:<your picture's name>)")
    try:
        x, y = float(data.get("x", random.uniform(0.2, 0.8))), float(data.get("y", random.uniform(0.2, 0.7)))
    except (TypeError, ValueError):
        raise ApiError("bad_request", "x and y: 0 to 1 of the canvas") from None
    throw(item, x, y, str(data.get("name") or ""))
    return {"thrown": item}


def _clear(api, data):
    with _LOCK:
        THROWS.clear()
    return {}


register_action("acorns.throw", "Throw something at the stream with Acorn Toss.",
                {"item": "?acorn, berry, pinecone, leaves, mud (default acorn)", "x": "?0 to 1 across", "y": "?0 to 1 down"},
                _throw)
register_action("acorns.clear", "Wipe every splat off the stream.", {}, _clear)
