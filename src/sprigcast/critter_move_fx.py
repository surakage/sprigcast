"""What each Village Critter move looks like: one painter for Critter Catch, Chat Walkers fights and team battles
(user 2026-12-26: "Also need to animate the different moves to show the difference").

A critter already plays its own body move (punch, guard, cheer...: moves.json "plays"). This draws the move itself
over it: leaves for Moss, petals for Bloom, water for Brook, flame for Ember, rock for Stone, crescents for Night,
wisps for Spirit, white streaks for Plain, in a shape that follows what the move does (LOOKS): thrown, swiped,
sprayed, dropped from above, rushed in, or a storm for a finisher; a shield ring for a guard, rising sparks for a
boost, streaks for a swift move, soft motes for a heal, a drifting cloud for a weaken. A stronger move is bigger and
lasts a little longer. effect() draws what a status effect looks like on the critter that has it, in a loop, and
badge() its small sign for a health bar.

Plain QPainter shapes: no pictures loaded, nothing kept between frames, the same picture for the same (move, t).
A game calls draw() every frame of the move with its own clock; when t is past length(move) nothing is drawn.
"""
from __future__ import annotations

import math
import random
import zlib
from typing import Any

from sprigcast import critter_battle, critter_types

# How each move travels. A move not listed here goes by its kind (KIND_LOOKS), so a new move still draws.
LOOKS = {
    "Tackle": "rush", "Scratch": "swipe", "Peck": "rush", "Headbutt": "rush",
    "Leaf Swipe": "swipe", "Vine Whip": "swipe", "Bramble Crash": "drop", "Ancient Grove": "storm",
    "Petal Toss": "throw", "Pollen Burst": "spray", "Petal Storm": "spray", "Full Blossom": "storm",
    "Splash": "throw", "Water Jet": "spray", "Riptide": "rush", "Flood Surge": "storm",
    "Spark": "throw", "Flame Burst": "spray", "Fire Slam": "drop", "Inferno Roar": "storm",
    "Pebble Toss": "throw", "Rock Roll": "rush", "Boulder Drop": "drop", "Landslide": "storm",
    "Shadow Nip": "swipe", "Dusk Claw": "swipe", "Midnight Rush": "rush", "Eclipse": "storm",
    "Spook": "throw", "Wisp Strike": "spray", "Haunt": "rush", "Spirit Storm": "storm",
}
_STRIKE_LOOKS = ("throw", "swipe", "spray", "drop", "rush", "storm")
KIND_LOOKS = {"strike": "throw", "guard": "shield", "boost": "rise", "swift": "streak", "heal": "motes",
              "weaken": "cloud"}
PLAIN = ("#ffffff", "#ffe9a8", "#d8dde6")
# Three colors a type's pieces are drawn in: body, light, dark
SHADES = {
    "Moss": ("#5cb85c", "#b6ec8f", "#2f7d3a"), "Bloom": ("#f48fb1", "#ffd6e4", "#d2527f"),
    "Brook": ("#42a5f5", "#c4e6ff", "#1c6fc0"), "Ember": ("#ff7a2f", "#ffd45e", "#d63a1a"),
    "Stone": ("#a1917f", "#d8cdbf", "#6a5d50"), "Night": ("#5c5fc4", "#cfd2ff", "#2a2c6e"),
    "Spirit": ("#b388ff", "#eadcff", "#7a4fd6"),
}
EFFECT_SHADES = {"Singed": "Ember", "Chilled": "Brook", "Soaked": "Brook", "Tangled": "Moss", "Dazed": "Stone",
                 "Drowsy": "Night", "Spooked": "Spirit"}
REACH = 0.95  # nothing is drawn farther than this many `size` from the line between the two critters


def look(move: str) -> str:
    """How a move travels: "throw", "swipe", "spray", "drop", "rush", "storm", or for a move that isn't a strike
    "shield", "rise", "streak", "motes", "cloud"."""
    known = critter_battle.moves().get(move) or {}
    kind = known.get("kind", "strike")
    if kind != "strike":
        return KIND_LOOKS.get(kind, "rise")
    own = known.get("look")  # (a signature move says its own)
    return own if own in _STRIKE_LOOKS else LOOKS.get(move, KIND_LOOKS["strike"])


def strength(move: str) -> float:
    """0 (a light move) to 1 (a finisher): how big and how long it draws."""
    power = int((critter_battle.moves().get(move) or {}).get("power", 0))
    return max(0.0, min(1.0, (power - 40) / 70)) if power else 0.3


def length(move: str) -> float:
    """Seconds the move's picture lasts: 0.9 for a light one, 1.5 for a finisher."""
    return 0.9 + 0.6 * strength(move)


def lands(move: str) -> float:
    """Seconds in at which a strike reaches the foe (when a game should show the hit and the number)."""
    return length(move) * (0.5 if look(move) in ("throw", "spray", "drop", "rush") else 0.4)


def shades(move: str) -> tuple[str, str, str]:
    return SHADES.get((critter_battle.moves().get(move) or {}).get("type", "Plain"), PLAIN)


def _rnd(move: str, salt: int = 0) -> random.Random:
    return random.Random(zlib.crc32(move.encode("utf-8")) + salt)


def _piece(p: Any, kind: str, x: float, y: float, r: float, turn: float, tones: tuple[str, str, str],
           alpha: float) -> None:
    """One leaf, petal, drop, flame, rock, crescent, wisp or streak, r across, turned `turn` degrees."""
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QPainterPath, QPen, QPolygonF, QRadialGradient

    if alpha <= 0.01 or r <= 0.3:
        return
    kind, _, own = kind.partition(":")  # ("drop:#f5a623": a signature move's piece in its own color)
    if own:
        tones = (own, QColor(own).lighter(155).name(), QColor(own).darker(150).name())
    body, light, dark = (QColor(c) for c in tones)
    p.save()
    p.translate(x, y)
    p.rotate(turn)
    p.setOpacity(max(0.0, min(1.0, alpha)))
    p.setPen(Qt.PenStyle.NoPen)
    if kind in SHAPES:  # a signature move's own thing
        p.scale(r, r)
        _shape(p, kind, body, light, dark)
    elif kind == "Moss":  # a leaf with a vein
        path = QPainterPath(QPointF(-r, 0))
        path.quadTo(0, -r * 0.75, r, 0)
        path.quadTo(0, r * 0.75, -r, 0)
        p.setBrush(body)
        p.drawPath(path)
        p.setPen(QPen(dark, max(1.0, r * 0.12)))
        p.drawLine(QPointF(-r * 0.8, 0), QPointF(r * 0.8, 0))
    elif kind == "Bloom":  # a petal: a soft teardrop
        path = QPainterPath(QPointF(-r, 0))
        path.cubicTo(-r * 0.3, -r * 0.9, r, -r * 0.6, r, 0)
        path.cubicTo(r, r * 0.6, -r * 0.3, r * 0.9, -r, 0)
        p.setBrush(body)
        p.drawPath(path)
        p.setBrush(light)
        p.drawEllipse(QPointF(r * 0.25, 0), r * 0.38, r * 0.22)
    elif kind == "Brook":  # a drop with a glint
        path = QPainterPath(QPointF(-r * 1.15, 0))
        path.cubicTo(-r * 0.2, -r * 0.8, r, -r * 0.8, r, 0)
        path.cubicTo(r, r * 0.8, -r * 0.2, r * 0.8, -r * 1.15, 0)
        p.setBrush(body)
        p.drawPath(path)
        p.setBrush(light)
        p.drawEllipse(QPointF(r * 0.35, -r * 0.25), r * 0.28, r * 0.18)
    elif kind == "Ember":  # a flame: dark outside, bright inside
        for scale, tone in ((1.0, dark), (0.72, body), (0.42, light)):
            path = QPainterPath(QPointF(-r * 1.2 * scale, 0))
            path.cubicTo(-r * 0.2 * scale, -r * 0.85 * scale, r * scale, -r * 0.7 * scale, r * scale, 0)
            path.cubicTo(r * scale, r * 0.7 * scale, -r * 0.2 * scale, r * 0.85 * scale, -r * 1.2 * scale, 0)
            p.setBrush(tone)
            p.drawPath(path)
    elif kind == "Stone":  # a chipped rock
        points = [(-1.0, -0.2), (-0.45, -0.85), (0.4, -0.8), (1.0, -0.1), (0.7, 0.75), (-0.3, 0.9), (-0.9, 0.45)]
        p.setBrush(body)
        p.drawPolygon(QPolygonF([QPointF(px * r, py * r) for px, py in points]))
        p.setBrush(light)
        p.drawPolygon(QPolygonF([QPointF(px * r, py * r) for px, py in ((-0.45, -0.85), (0.4, -0.8), (0.1, -0.2),
                                                                       (-0.6, -0.25))]))
    elif kind == "Night":  # a crescent
        path = QPainterPath()
        path.addEllipse(QPointF(0, 0), r, r)
        cut = QPainterPath()
        cut.addEllipse(QPointF(r * 0.45, -r * 0.1), r * 0.85, r * 0.85)
        p.setBrush(light)
        p.drawPath(path.subtracted(cut))
    elif kind == "Spirit":  # a wisp: a glow with a tail
        glow = QRadialGradient(QPointF(0, 0), r * 1.3)
        glow.setColorAt(0.0, light)
        glow.setColorAt(0.45, body)
        edge = QColor(body)
        edge.setAlpha(0)
        glow.setColorAt(1.0, edge)
        p.setBrush(glow)
        p.drawEllipse(QPointF(0, 0), r * 1.3, r * 1.3)
        tail = QPainterPath(QPointF(-r * 0.4, -r * 0.45))
        tail.quadTo(-r * 2.2, 0, -r * 0.4, r * 0.45)
        p.setBrush(body)
        p.setOpacity(max(0.0, min(1.0, alpha * 0.55)))
        p.drawPath(tail)
    else:  # Plain: a white streak
        p.setBrush(body)
        p.drawRoundedRect(QRectF(-r * 1.3, -r * 0.22, r * 2.6, r * 0.44), r * 0.22, r * 0.22)
    p.restore()


# What a signature move throws, swings or drops: its critter's own thing. Each is drawn about 2 across (-1 to 1).
SHAPES = ("acorn", "lantern", "spark", "clover", "butterfly", "puff", "bubble", "gem", "bolt", "orb", "eye", "note",
          "zee", "ribbon", "coin", "ghost", "patch", "mask", "page", "key", "horseshoe", "pepper", "brick", "rainbow",
          "star", "bell", "clock", "twig", "letter", "umbrella", "arrow", "thimble", "yarn", "anvil", "spike", "bun",
          "candle", "cup", "cap", "feather")


def _shape(p: Any, name: str, body: Any, light: Any, dark: Any) -> None:
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QPainterPath, QPen, QPolygonF

    def poly(points, tone):
        p.setBrush(tone)
        p.drawPolygon(QPolygonF([QPointF(px, py) for px, py in points]))

    def oval(cx, cy, rx, ry, tone):
        p.setBrush(tone)
        p.drawEllipse(QPointF(cx, cy), rx, ry)

    def line(points, tone, width=0.16):
        pen = QPen(tone, width)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPolyline(QPolygonF([QPointF(px, py) for px, py in points]))
        p.setPen(Qt.PenStyle.NoPen)

    white, gold, ink = QColor("#ffffff"), QColor("#ffd45e"), QColor("#3a3340")
    if name == "acorn":
        oval(0, 0.2, 0.62, 0.75, QColor("#c98a4b"))
        p.setBrush(QColor("#7a4a26"))
        p.drawChord(QRectF(-0.78, -0.85, 1.56, 1.2), 0, 180 * 16)
        line([(0, -0.85), (0.1, -1.05)], QColor("#7a4a26"), 0.14)
    elif name == "lantern":
        p.setBrush(dark)
        p.drawRoundedRect(QRectF(-0.5, -0.9, 1.0, 0.25), 0.1, 0.1)
        p.drawRoundedRect(QRectF(-0.5, 0.7, 1.0, 0.25), 0.1, 0.1)
        p.setBrush(gold)
        p.drawRoundedRect(QRectF(-0.42, -0.68, 0.84, 1.4), 0.2, 0.2)
        oval(0, 0.05, 0.2, 0.36, white)
    elif name == "spark":
        poly([(0, -1), (0.22, -0.22), (1, 0), (0.22, 0.22), (0, 1), (-0.22, 0.22), (-1, 0), (-0.22, -0.22)], body)
        oval(0, 0, 0.26, 0.26, light)
    elif name == "clover":
        for cx, cy in ((0, -0.45), (0.45, 0), (0, 0.45), (-0.45, 0)):
            oval(cx, cy, 0.42, 0.42, QColor("#4caf50"))
        oval(0, 0, 0.16, 0.16, QColor("#b6ec8f"))
    elif name == "butterfly":
        for side in (-1, 1):
            oval(side * 0.5, -0.3, 0.48, 0.42, body)
            oval(side * 0.4, 0.38, 0.34, 0.3, light)
        p.setBrush(ink)
        p.drawRoundedRect(QRectF(-0.09, -0.6, 0.18, 1.2), 0.09, 0.09)
    elif name == "puff":
        for cx, cy, rr in ((-0.45, 0.15, 0.48), (0.4, 0.2, 0.5), (0, -0.25, 0.6)):
            oval(cx, cy, rr, rr, body)
        oval(-0.1, -0.35, 0.25, 0.18, light)
    elif name == "bubble":
        see = QColor(light)
        see.setAlpha(110)
        oval(0, 0, 0.92, 0.92, see)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(body, 0.14))
        p.drawEllipse(QPointF(0, 0), 0.92, 0.92)
        p.setPen(Qt.PenStyle.NoPen)
        oval(-0.35, -0.38, 0.2, 0.13, white)
    elif name == "gem":
        poly([(0, -1), (0.7, -0.3), (0.45, 0.9), (-0.45, 0.9), (-0.7, -0.3)], body)
        poly([(0, -1), (0.7, -0.3), (0, -0.1)], light)
        poly([(0, -0.1), (0.45, 0.9), (-0.45, 0.9)], dark)
    elif name == "bolt":
        poly([(0.25, -1), (-0.55, 0.1), (-0.05, 0.1), (-0.3, 1), (0.6, -0.25), (0.08, -0.25)], QColor("#ffe45c"))
    elif name == "orb":
        soft = QColor(body)
        soft.setAlpha(90)
        oval(0, 0, 1.0, 1.0, soft)
        oval(0, 0, 0.6, 0.6, body)
        oval(-0.15, -0.18, 0.22, 0.18, white)
    elif name == "eye":
        path = QPainterPath(QPointF(-1, 0))
        path.quadTo(0, -0.95, 1, 0)
        path.quadTo(0, 0.95, -1, 0)
        p.setBrush(white)
        p.drawPath(path)
        oval(0, 0, 0.42, 0.42, body)
        oval(0, 0, 0.2, 0.2, ink)
    elif name == "note":
        oval(-0.3, 0.6, 0.38, 0.28, body)
        line([(0.05, 0.6), (0.05, -0.8), (0.65, -0.55)], body, 0.18)
    elif name == "zee":
        line([(-0.55, -0.7), (0.55, -0.7), (-0.55, 0.7), (0.55, 0.7)], light, 0.24)
    elif name == "ribbon":
        path = QPainterPath(QPointF(-1.2, 0.1))
        path.cubicTo(-0.6, -0.9, -0.1, 0.9, 0.5, -0.1)
        path.cubicTo(0.8, -0.5, 1.0, -0.3, 1.2, 0.0)
        for width, tone in ((0.42, body), (0.16, light)):
            pen = QPen(tone, width)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(path)
        p.setPen(Qt.PenStyle.NoPen)
    elif name == "coin":
        oval(0, 0, 0.85, 0.85, QColor("#d9a520"))
        oval(0, 0, 0.62, 0.62, gold)
        oval(-0.2, -0.22, 0.16, 0.12, white)
    elif name == "ghost":
        path = QPainterPath(QPointF(-0.7, 0.9))
        path.lineTo(-0.7, -0.2)
        path.cubicTo(-0.7, -1.2, 0.7, -1.2, 0.7, -0.2)
        path.lineTo(0.7, 0.9)
        path.lineTo(0.35, 0.6)
        path.lineTo(0, 0.9)
        path.lineTo(-0.35, 0.6)
        path.closeSubpath()
        p.setBrush(white)
        p.drawPath(path)
        oval(-0.25, -0.25, 0.12, 0.16, ink)
        oval(0.25, -0.25, 0.12, 0.16, ink)
    elif name == "patch":
        p.setBrush(body)
        p.drawRoundedRect(QRectF(-0.8, -0.8, 1.6, 1.6), 0.15, 0.15)
        p.setBrush(light)
        p.drawRect(QRectF(-0.8, -0.8, 0.8, 0.8))
        p.drawRect(QRectF(0, 0, 0.8, 0.8))
        for at in (-0.5, 0.0, 0.5):
            line([(at - 0.1, -0.92), (at + 0.1, -0.92)], white, 0.08)
            line([(at - 0.1, 0.92), (at + 0.1, 0.92)], white, 0.08)
    elif name == "mask":
        p.setBrush(QColor("#b9824f"))
        p.drawRoundedRect(QRectF(-0.7, -0.95, 1.4, 1.9), 0.6, 0.6)
        oval(-0.3, -0.25, 0.17, 0.22, ink)
        oval(0.3, -0.25, 0.17, 0.22, ink)
        line([(-0.25, 0.45), (0, 0.55), (0.25, 0.45)], ink, 0.1)
        line([(-0.5, -0.7), (0.5, -0.7)], body, 0.12)
    elif name == "page":
        poly([(-0.65, -0.9), (0.35, -0.9), (0.7, -0.55), (0.7, 0.9), (-0.65, 0.9)], QColor("#fbf6e6"))
        poly([(0.35, -0.9), (0.7, -0.55), (0.35, -0.55)], QColor("#d8cfb4"))
        for y in (-0.3, 0.05, 0.4):
            line([(-0.4, y), (0.45, y)], QColor("#b8ae93"), 0.07)
    elif name == "key":
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(gold, 0.22))
        p.drawEllipse(QPointF(-0.6, 0), 0.34, 0.34)
        p.setPen(Qt.PenStyle.NoPen)
        line([(-0.25, 0), (0.95, 0)], gold, 0.2)
        line([(0.6, 0), (0.6, 0.35)], gold, 0.18)
        line([(0.9, 0), (0.9, 0.3)], gold, 0.18)
    elif name == "horseshoe":
        path = QPainterPath(QPointF(-0.6, 0.85))
        path.cubicTo(-1.1, -1.2, 1.1, -1.2, 0.6, 0.85)
        pen = QPen(QColor("#b8bec8"), 0.34)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(path)
        p.setPen(Qt.PenStyle.NoPen)
    elif name == "pepper":
        path = QPainterPath(QPointF(-0.9, -0.25))
        path.cubicTo(-0.4, -0.75, 0.6, -0.5, 1.0, 0.35)
        path.cubicTo(0.3, 0.35, -0.5, 0.6, -0.9, -0.25)
        p.setBrush(QColor("#e23b2e"))
        p.drawPath(path)
        line([(-0.9, -0.25), (-1.1, -0.6)], QColor("#4caf50"), 0.2)
    elif name == "brick":
        p.setBrush(QColor("#b5533c"))
        p.drawRoundedRect(QRectF(-0.95, -0.55, 1.9, 1.1), 0.12, 0.12)
        p.setBrush(QColor("#d98268"))
        p.drawRoundedRect(QRectF(-0.8, -0.42, 1.6, 0.3), 0.08, 0.08)
    elif name == "rainbow":
        p.setBrush(Qt.BrushStyle.NoBrush)
        for i, tone in enumerate(("#ef5350", "#ffb74d", "#fff176", "#81c784", "#64b5f6", "#ba68c8")):
            p.setPen(QPen(QColor(tone), 0.13))
            rr = 0.95 - i * 0.13
            p.drawArc(QRectF(-rr, -rr + 0.35, rr * 2, rr * 2), 0, 180 * 16)
        p.setPen(Qt.PenStyle.NoPen)
    elif name == "star":
        poly([(math.sin(math.pi * i / 5) * (1.0 if i % 2 == 0 else 0.45), -math.cos(math.pi * i / 5) * (1.0 if i % 2 == 0 else 0.45))
              for i in range(10)], body)
        oval(0, 0, 0.22, 0.22, light)
    elif name == "bell":
        path = QPainterPath(QPointF(-0.75, 0.55))
        path.cubicTo(-0.55, 0.2, -0.6, -0.85, 0, -0.85)
        path.cubicTo(0.6, -0.85, 0.55, 0.2, 0.75, 0.55)
        path.closeSubpath()
        p.setBrush(gold)
        p.drawPath(path)
        oval(0, 0.72, 0.18, 0.18, QColor("#d9a520"))
    elif name == "clock":
        oval(0, 0, 0.9, 0.9, gold)
        oval(0, 0, 0.7, 0.7, white)
        line([(0, 0), (0, -0.48)], ink, 0.1)
        line([(0, 0), (0.32, 0.12)], ink, 0.1)
    elif name == "twig":
        line([(-1.0, 0.15), (1.0, -0.1)], body, 0.2)
        line([(0.1, 0.0), (0.5, -0.5)], body, 0.14)
        oval(0.62, -0.62, 0.22, 0.14, light)
    elif name == "letter":
        p.setBrush(QColor("#fbf6e6"))
        p.drawRoundedRect(QRectF(-0.95, -0.6, 1.9, 1.2), 0.1, 0.1)
        line([(-0.95, -0.6), (0, 0.1), (0.95, -0.6)], QColor("#c9bfa2"), 0.09)
        oval(0, 0.12, 0.17, 0.17, QColor("#d9534f"))
    elif name == "umbrella":
        p.setBrush(QColor("#d9534f"))
        p.drawChord(QRectF(-0.95, -0.9, 1.9, 1.7), 0, 180 * 16)
        line([(0, -0.05), (0, 0.75), (0.25, 0.9)], ink, 0.11)
    elif name == "arrow":
        line([(-0.95, 0), (0.4, 0)], body, 0.22)
        poly([(1.0, 0), (0.3, -0.45), (0.3, 0.45)], QColor("#e5534b"))
    elif name == "thimble":
        poly([(-0.5, -0.8), (0.5, -0.8), (0.7, 0.8), (-0.7, 0.8)], QColor("#c5cbd4"))
        p.setBrush(QColor("#9aa3ad"))
        p.drawRoundedRect(QRectF(-0.78, 0.6, 1.56, 0.28), 0.1, 0.1)
        for cx, cy in ((-0.2, -0.4), (0.2, -0.4), (0, -0.1), (-0.3, 0.2), (0.3, 0.2)):
            oval(cx, cy, 0.07, 0.07, QColor("#8e97a2"))
    elif name == "yarn":
        oval(0, 0, 0.85, 0.85, body)
        for lean in (-0.5, 0.0, 0.5):
            line([(-0.7, lean * 0.6 - 0.2), (0, lean), (0.7, lean * 0.6 + 0.2)], light, 0.09)
        line([(0.6, 0.6), (1.1, 0.9)], body, 0.12)
    elif name == "anvil":
        poly([(-1.0, -0.6), (0.8, -0.6), (0.8, -0.15), (0.3, -0.05), (0.3, 0.35), (0.7, 0.7), (-0.6, 0.7), (-0.2, 0.35),
              (-0.2, -0.05), (-0.6, -0.2)], QColor("#5c6470"))
        line([(-0.5, -0.5), (0.65, -0.5)], QColor("#9aa3ad"), 0.09)
    elif name == "spike":
        poly([(-0.9, 0.45), (1.0, 0), (-0.9, -0.45)], body)
        poly([(-0.9, -0.45), (1.0, 0), (-0.9, -0.1)], light)
    elif name == "bun":
        oval(0, 0.1, 0.95, 0.65, QColor("#d99a4e"))
        oval(0, -0.1, 0.7, 0.36, QColor("#f0c27a"))
        for at in (-0.35, 0.0, 0.35):
            line([(at - 0.08, -0.25), (at + 0.08, 0.0)], QColor("#b9772f"), 0.08)
    elif name == "candle":
        p.setBrush(QColor("#fbf6e6"))
        p.drawRoundedRect(QRectF(-0.28, -0.2, 0.56, 1.15), 0.1, 0.1)
        path = QPainterPath(QPointF(0, -1.0))
        path.cubicTo(0.4, -0.55, 0.25, -0.2, 0, -0.2)
        path.cubicTo(-0.25, -0.2, -0.4, -0.55, 0, -1.0)
        p.setBrush(QColor("#ff8a2f"))
        p.drawPath(path)
        oval(0, -0.42, 0.11, 0.17, gold)
    elif name == "cup":
        poly([(-0.7, -0.55), (0.7, -0.55), (0.5, 0.6), (-0.5, 0.6)], white)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(white, 0.14))
        p.drawEllipse(QPointF(0.78, -0.05), 0.24, 0.28)
        p.setPen(Qt.PenStyle.NoPen)
        line([(-0.6, -0.3), (0.6, -0.3)], body, 0.12)
    elif name == "cap":
        p.setBrush(QColor("#d9534f"))
        p.drawChord(QRectF(-0.95, -0.85, 1.9, 1.7), 0, 180 * 16)
        for cx, cy, rr in ((-0.45, -0.3, 0.16), (0.1, -0.5, 0.19), (0.55, -0.2, 0.13)):
            oval(cx, cy, rr, rr, white)
        p.setBrush(QColor("#f5ecd9"))
        p.drawRoundedRect(QRectF(-0.24, 0.0, 0.48, 0.8), 0.14, 0.14)
    elif name == "feather":
        path = QPainterPath(QPointF(-1.0, 0.3))
        path.cubicTo(-0.4, -0.75, 0.6, -0.7, 1.0, -0.3)
        path.cubicTo(0.5, 0.35, -0.3, 0.45, -1.0, 0.3)
        p.setBrush(white)
        p.drawPath(path)
        line([(-1.15, 0.38), (0.85, -0.3)], body, 0.07)


def _star(p: Any, x: float, y: float, r: float, tones: tuple[str, str, str], alpha: float, turn: float = 0.0,
          points: int = 8) -> None:
    """The burst where a strike lands."""
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QColor, QPolygonF

    if alpha <= 0.01 or r <= 0.5:
        return
    p.save()
    p.translate(x, y)
    p.rotate(turn)
    p.setPen(Qt.PenStyle.NoPen)
    for scale, tone, see in ((1.0, tones[0], 0.85), (0.6, tones[1], 1.0)):
        shape = [QPointF(math.cos(math.pi * i / points) * r * scale * (1.0 if i % 2 == 0 else 0.45),
                         math.sin(math.pi * i / points) * r * scale * (1.0 if i % 2 == 0 else 0.45))
                 for i in range(points * 2)]
        p.setOpacity(max(0.0, min(1.0, alpha * see)))
        p.setBrush(QColor(tone))
        p.drawPolygon(QPolygonF(shape))
    p.restore()


def _ring(p: Any, x: float, y: float, r: float, width: float, tone: str, alpha: float, flat: float = 1.0) -> None:
    """A ring; flat < 1 lays it on the ground."""
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QColor, QPen

    if alpha <= 0.01 or r <= 0.5:
        return
    p.save()
    p.setOpacity(max(0.0, min(1.0, alpha)))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(QColor(tone), max(1.0, width)))
    p.drawEllipse(QPointF(x, y), r, r * flat)
    p.restore()


def _ease(u: float) -> float:
    u = max(0.0, min(1.0, u))
    return u * u * (3 - 2 * u)


def draw(p: Any, move: str, t: float, start: tuple[float, float], end: tuple[float, float], size: float) -> bool:
    """Paint `move` at `t` seconds in. `start` is the middle of the critter using it, `end` the middle of its foe
    (a move that isn't a strike draws around `start` only), `size` about a critter's height in pixels. Nothing is
    drawn farther than REACH x size from the two points. False when the move is over (or not yet begun)."""
    from PySide6.QtGui import QPainter

    total = length(move)
    if not 0.0 <= t < total or size <= 1:
        return False
    known = critter_battle.moves().get(move) or {}
    kind = known.get("piece") or known.get("type", "Plain")  # (a signature move throws its critter's own thing)
    tones = shades(move)
    if ":" in kind:  # (its own color: the slashes, rings and burst follow it)
        from PySide6.QtGui import QColor as _Color
        tint = kind.partition(":")[2]
        tones = (tint, _Color(tint).lighter(155).name(), _Color(tint).darker(150).name())
    how, strong = look(move), strength(move)
    u = t / total
    rnd = _rnd(move)
    ax, ay = start
    bx, by = end
    dx, dy = bx - ax, by - ay
    far = math.hypot(dx, dy) or 1.0
    aim = math.degrees(math.atan2(dy, dx))
    unit = size * (0.075 + 0.045 * strong)  # one piece
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    # A hard edge at REACH, so no game's box is ever too small (the shapes below stop short of it by themselves)
    from PySide6.QtCore import QRectF as _Box, Qt as _Qt
    edge = size * REACH - 1
    alone = known.get("kind", "strike") not in ("strike", "weaken")
    far_x, far_y = (ax, ay) if alone else (bx, by)
    p.setClipRect(_Box(min(ax, far_x) - edge, min(ay, far_y) - edge, abs(far_x - ax) + 2 * edge,
                       abs(far_y - ay) + 2 * edge), _Qt.ClipOperation.IntersectClip)

    def burst(at: float, big: float) -> None:
        """The landing: a star, a ring, and pieces thrown out."""
        v = (u - at) / max(0.05, 1.0 - at)
        if v < 0:
            return
        fade = 1.0 - _ease(v)
        _star(p, bx, by, size * min(REACH * 0.9, big * (0.35 + 0.65 * _ease(min(1.0, v * 2.2)))), tones, fade,
              turn=rnd.random() * 40)
        _ring(p, bx, by, size * min(REACH * 0.9, big * (0.4 + 0.9 * v)), size * 0.035 * fade + 1, tones[1], fade * 0.8)
        if known.get("only"):  # ...and a gold ring where it lands
            _ring(p, bx, by, size * min(REACH * 0.9, big * (0.6 + 1.0 * v)), size * 0.03 * fade + 1, "#ffd45e", fade * 0.9)
        for i in range(6 + round(6 * strong)):
            angle = 2 * math.pi * (i / (6 + round(6 * strong))) + rnd.random()
            out = size * min(REACH * 0.8, big * (0.3 + 1.1 * v) * (0.7 + 0.5 * rnd.random()))
            _piece(p, kind, bx + math.cos(angle) * out, by + math.sin(angle) * out * 0.85,
                   unit * (0.9 - 0.4 * v), math.degrees(angle) + 200 * v, tones, fade)

    own = bool(known.get("only"))
    if own:
        unit *= 1.3  # (its own thing is drawn big enough to tell what it is)
    if own and u < 0.3:  # a signature move: a gold flash around its user as it begins
        v = u / 0.3
        _ring(p, ax, ay, size * (0.22 + 0.4 * _ease(v)), size * 0.035 * (1 - v) + 1, "#ffd45e", 1.0 - v)
        for i in range(4):
            angle = math.pi / 4 + math.pi / 2 * i + v * 1.2
            _star(p, ax + math.cos(angle) * size * (0.25 + 0.3 * v), ay + math.sin(angle) * size * (0.25 + 0.3 * v),
                  unit * 0.9 * (1 - 0.5 * v), ("#ffd45e", "#ffffff", "#ffd45e"), 1.0 - v, turn=120 * v, points=4)
    if how == "throw":  # a few pieces fly over in an arc
        count = 2 + round(2 * strong) + rnd.randrange(2)
        for i in range(count):
            lag = i * 0.07
            v = _ease((u - lag) / 0.5)
            if 0 < v < 1:
                lift = size * (0.35 + 0.2 * rnd.random()) * math.sin(math.pi * v)
                _piece(p, kind, ax + dx * v, ay + dy * v - lift, unit * 1.15, aim + 540 * v * (1 if i % 2 else -1),
                       tones, 1.0)
        burst(0.5, 0.42 + 0.2 * strong)
    elif how == "spray":  # a stream of many small pieces
        count = 10 + round(10 * strong)
        for i in range(count):
            lag = 0.42 * i / count
            v = (u - lag) / 0.4
            wide = (rnd.random() - 0.5) * size * 0.34
            if 0 < v < 1:
                side_x, side_y = -dy / far * wide * v, dx / far * wide * v
                _piece(p, kind, ax + dx * v + side_x, ay + dy * v + side_y, unit * (0.6 + 0.5 * v),
                       aim + (rnd.random() - 0.5) * 50, tones, min(1.0, 3 * (1 - v)))
        burst(0.5, 0.36 + 0.22 * strong)
    elif how == "swipe":  # curved slashes across the foe
        cuts = 2 + round(strong) + rnd.randrange(2)
        from PySide6.QtCore import QRectF, Qt
        from PySide6.QtGui import QColor, QPen
        for i in range(cuts):
            v = (u - 0.18 - i * 0.09) / 0.42
            if 0 < v < 1:
                reach = size * (0.5 + 0.25 * strong)
                box = QRectF(bx - reach, by - reach + (i - (cuts - 1) / 2) * size * 0.2, reach * 2, reach * 2)
                grow = _ease(min(1.0, v * 1.6))
                for width, tone, see in ((0.11, tones[2], 0.8), (0.07, tones[0], 1.0), (0.03, tones[1], 1.0)):
                    p.setOpacity(max(0.0, min(1.0, see * (1.0 - _ease(max(0.0, v - 0.45) / 0.55)))))
                    pen = QPen(QColor(tone), max(1.5, size * width * (1 - 0.5 * v)))
                    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                    p.setPen(pen)
                    lean = 1 if dx >= 0 else -1
                    p.drawArc(box, int((90 + 35 * lean) * 16), int(-lean * 110 * grow * 16))
                p.setOpacity(1.0)
                tip = math.radians(90 + 35 * lean - lean * 110 * grow)
                _piece(p, kind, box.center().x() + math.cos(tip) * reach, box.center().y() - math.sin(tip) * reach,
                       unit, 300 * v, tones, 1.0 - v)
        burst(0.45, 0.3 + 0.18 * strong)
    elif how == "drop":  # something heavy falls onto the foe
        v = _ease(u / 0.5)
        big = unit * (2.2 + 1.2 * strong)
        height = size * (REACH - 0.06) - big * 1.3  # the big one starts as high as it can and still be in reach
        if u < 0.5:
            _piece(p, kind, bx, by - height * (1 - v * v), big, 90 + 180 * v, tones, 1.0)
            _ring(p, bx, by + size * 0.4, size * 0.3 * v, size * 0.025, tones[2], 0.5 * v, flat=0.32)  # where it will land
        for i in range(3 + round(3 * strong)):  # small ones follow
            w = (u - 0.1 - i * 0.05) / 0.45
            if 0 < w < 1:
                off = (rnd.random() - 0.5) * size * 0.8
                _piece(p, kind, bx + off, by - height * (1 - w * w) + size * 0.2, unit * 0.9, 300 * w + i * 40, tones, 1.0)
        burst(0.5, 0.5 + 0.25 * strong)
        if 0.5 <= u < 0.8:
            _ring(p, bx, by + size * 0.4, size * min(0.7, 0.3 + 1.4 * (u - 0.5)), size * 0.03, tones[1],
                  1.0 - (u - 0.5) / 0.3, flat=0.32)
    elif how == "rush":  # speed lines from the user, then a hard hit
        from PySide6.QtCore import QPointF, Qt
        from PySide6.QtGui import QColor, QPen
        v = _ease(u / 0.5)
        if u < 0.62:
            for i in range(5 + round(4 * strong)):
                wide = (rnd.random() - 0.5) * size * 0.7
                head = min(1.0, v + 0.05 + 0.1 * rnd.random())
                tail = max(0.0, head - 0.28 - 0.2 * rnd.random())
                side_x, side_y = -dy / far * wide, dx / far * wide
                pen = QPen(QColor(tones[i % 2]), max(1.5, size * 0.03))
                pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                p.setOpacity(max(0.0, min(1.0, 0.9 * (1 - u / 0.62))))
                p.setPen(pen)
                p.drawLine(QPointF(ax + dx * tail + side_x, ay + dy * tail + side_y),
                           QPointF(ax + dx * head + side_x, ay + dy * head + side_y))
            p.setOpacity(1.0)
            _piece(p, kind, ax + dx * v, ay + dy * v, unit * (1.6 + strong), aim, tones, 1.0 if u < 0.5 else 0.0)
        burst(0.5, 0.46 + 0.24 * strong)
    elif how == "storm":  # a finisher: pieces whirl around the foe, close in, and burst
        count = 16 + round(8 * strong)
        close = _ease(u / 0.62)
        for i in range(count):
            angle = 2 * math.pi * i / count + u * (7.0 + 2 * rnd.random()) * (1 if i % 2 else -1)
            out = size * REACH * 0.74 * (1.0 - 0.66 * close) * (0.75 + 0.25 * rnd.random())
            if u < 0.66:
                _piece(p, kind, bx + math.cos(angle) * out, by + math.sin(angle) * out * 0.8,
                       unit * (0.75 + 0.35 * rnd.random()) * (1.0 - 0.55 * close), math.degrees(angle) + 90, tones,
                       min(1.0, u * 6) * (1.0 - 0.35 * close))
        if u < 0.62:
            _ring(p, bx, by, size * REACH * 0.84 * (1.0 - 0.66 * close), size * 0.03, tones[1], 0.55 * min(1.0, u * 5))
        burst(0.6, 0.62 + 0.2 * strong)
        if u >= 0.6:
            _ring(p, bx, by, size * min(REACH * 0.88, 0.3 + 1.7 * (u - 0.6)), size * 0.05 * (1 - (u - 0.6) / 0.4) + 1,
                  tones[0], 1.0 - (u - 0.6) / 0.4)
    elif how == "shield":  # a guard: a ring of pieces closes into a shield
        see = math.sin(math.pi * min(1.0, u * 1.15))
        _ring(p, ax, ay, size * (0.62 - 0.08 * _ease(u * 2)), size * 0.06, tones[0], 0.85 * see)
        _ring(p, ax, ay, size * (0.52 - 0.06 * _ease(u * 2)), size * 0.025, tones[1], 0.9 * see)
        for i in range(8):
            angle = 2 * math.pi * i / 8 + u * 2.2
            _piece(p, kind, ax + math.cos(angle) * size * 0.62, ay + math.sin(angle) * size * 0.62, unit,
                   math.degrees(angle) + 90, tones, see)
    elif how == "rise":  # a boost: sparks rise around it
        for i in range(10):
            lag = 0.5 * rnd.random()
            v = (u - lag) / 0.5
            off = (rnd.random() - 0.5) * size * 0.9
            if 0 < v < 1:
                if kind != "Plain":  # a Plain boost is stars alone
                    _piece(p, kind, ax + off, ay + size * (0.4 - 1.1 * v), unit * (1.0 - 0.4 * v), -90, tones,
                           math.sin(math.pi * v))
                _star(p, ax + off * 0.8, ay + size * (0.3 - 1.0 * v), unit * 0.8, (tones[1], "#ffffff", tones[0]),
                      0.9 * math.sin(math.pi * v), turn=180 * v, points=4)
        _ring(p, ax, ay + size * 0.4, size * 0.6 * _ease(u * 1.5), size * 0.03, tones[1], 1.0 - u, flat=0.32)
    elif how == "streak":  # a swift move: streaks whip past it
        from PySide6.QtCore import QPointF, Qt
        from PySide6.QtGui import QColor, QPen
        lean = 1.0 if dx >= 0 else -1.0
        for i in range(9):
            lag = 0.55 * rnd.random()
            v = (u - lag) / 0.4
            high = (rnd.random() - 0.5) * size * 0.9
            if 0 < v < 1:
                most = size * (REACH - 0.08)
                x = ax + lean * size * (0.8 - 1.6 * v)
                pen = QPen(QColor(tones[i % 2]), max(1.5, size * 0.035))
                pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                p.setOpacity(math.sin(math.pi * v))
                p.setPen(pen)
                p.drawLine(QPointF(max(ax - most, min(ax + most, x)), ay + high),
                           QPointF(max(ax - most, min(ax + most, x + lean * size * 0.38)), ay + high))
        p.setOpacity(1.0)
        for i in range(3):
            v = (u - 0.2 * i) / 0.5
            if 0 < v < 1:
                _piece(p, kind, ax + lean * size * (0.7 - 1.4 * v), ay + (i - 1) * size * 0.25, unit, 180 if lean > 0 else 0,
                       tones, math.sin(math.pi * v))
    elif how == "motes":  # a heal: soft lights drift up, a plus sign glows
        from PySide6.QtCore import QRectF, Qt
        from PySide6.QtGui import QColor
        for i in range(12):
            lag = 0.55 * rnd.random()
            v = (u - lag) / 0.45
            off = (rnd.random() - 0.5) * size * 1.0
            if 0 < v < 1:
                see = math.sin(math.pi * v)
                x, y, r = ax + off + math.sin(v * 6 + i) * size * 0.05, ay + size * (0.4 - 1.05 * v), unit * 0.55
                p.setPen(Qt.PenStyle.NoPen)
                p.setOpacity(see * 0.35)
                p.setBrush(QColor(tones[0]))
                p.drawEllipse(QRectF(x - r * 2, y - r * 2, r * 4, r * 4))
                p.setOpacity(see)
                p.setBrush(QColor(tones[1]))
                p.drawEllipse(QRectF(x - r, y - r, r * 2, r * 2))
        see = math.sin(math.pi * min(1.0, u * 1.2))
        arm = size * 0.16
        p.setPen(Qt.PenStyle.NoPen)
        p.setOpacity(see * 0.95)
        p.setBrush(QColor("#8ff0a4"))
        lift = ay - size * (0.5 + 0.25 * _ease(u))
        p.drawRoundedRect(QRectF(ax - arm, lift - arm * 0.32, arm * 2, arm * 0.64), arm * 0.2, arm * 0.2)
        p.drawRoundedRect(QRectF(ax - arm * 0.32, lift - arm, arm * 0.64, arm * 2), arm * 0.2, arm * 0.2)
    else:  # "cloud": a weaken drifts over to the foe and settles on it
        from PySide6.QtCore import QRectF, Qt
        from PySide6.QtGui import QColor
        v = _ease(u / 0.6)
        see = min(1.0, u * 5) * (1.0 - _ease(max(0.0, u - 0.7) / 0.3))
        p.setPen(Qt.PenStyle.NoPen)
        for i in range(9):
            off_x, off_y = (rnd.random() - 0.5) * size * 0.7, (rnd.random() - 0.5) * size * 0.45
            r = size * (0.13 + 0.09 * rnd.random()) * (0.7 + 0.5 * v)
            x, y = ax + dx * v + off_x + math.sin(u * 5 + i) * size * 0.04, ay + dy * v + off_y
            p.setOpacity(see * 0.5)
            p.setBrush(QColor(tones[i % 2]))
            p.drawEllipse(QRectF(x - r, y - r, r * 2, r * 2))
        for i in range(4):
            angle = 2 * math.pi * i / 4 + u * 3
            _piece(p, kind, ax + dx * v + math.cos(angle) * size * 0.3, ay + dy * v + math.sin(angle) * size * 0.2,
                   unit * 0.8, math.degrees(angle), tones, see)
    p.restore()
    return True


def badge(p: Any, effect: str, x: float, y: float, size: float, t: float = 0.0) -> bool:
    """The small sign of an effect a critter has, `size` across with its middle at (x, y); `t` makes it stir.
    Singed: a flame. Chilled: a snowflake. Soaked: drops. Tangled: a vine knot. Dazed: circling stars.
    Drowsy: "z z". Spooked: a wisp with eyes. False for an effect nobody knows (nothing drawn)."""
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QFont, QPainter, QPen

    if effect not in EFFECT_SHADES or size <= 2:
        return False
    tones = SHADES[EFFECT_SHADES[effect]]
    r = size / 2
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setPen(QPen(QColor(tones[2]), max(1.0, size * 0.06)))
    p.setBrush(QColor(20, 26, 24, 215))
    p.drawEllipse(QPointF(x, y), r, r)
    sway = math.sin(t * 4.0)
    if effect == "Singed":
        _piece(p, "Ember", x, y + r * 0.1, r * 0.55, -90 + 8 * sway, tones, 1.0)
    elif effect == "Soaked":
        for off_x, off_y, big in ((-0.3, -0.1, 0.3), (0.3, 0.1, 0.36), (0.0, -0.42, 0.22)):
            _piece(p, "Brook", x + r * off_x, y + r * (off_y + 0.08 * sway), r * big, -90, tones, 1.0)
    elif effect == "Chilled":
        pen = QPen(QColor(tones[1]), max(1.0, size * 0.08))
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        for i in range(3):
            angle = math.pi * i / 3 + 0.1 * sway
            p.drawLine(QPointF(x - math.cos(angle) * r * 0.62, y - math.sin(angle) * r * 0.62),
                       QPointF(x + math.cos(angle) * r * 0.62, y + math.sin(angle) * r * 0.62))
    elif effect == "Tangled":
        pen = QPen(QColor(tones[0]), max(1.0, size * 0.09))
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawArc(QRectF(x - r * 0.6, y - r * 0.5, r * 0.9, r * 0.9), 0, 300 * 16)
        p.drawArc(QRectF(x - r * 0.25, y - r * 0.35, r * 0.9, r * 0.9), 150 * 16, 300 * 16)
        _piece(p, "Moss", x + r * 0.3, y - r * 0.42, r * 0.28, -40 + 10 * sway, tones, 1.0)
    elif effect == "Dazed":
        for i in range(3):
            angle = t * 3.0 + 2 * math.pi * i / 3
            _star(p, x + math.cos(angle) * r * 0.45, y + math.sin(angle) * r * 0.26, r * 0.3,
                  ("#ffd45e", "#fff3c2", "#b8860b"), 1.0, points=5)
    elif effect == "Drowsy":
        p.setPen(QColor(tones[1]))
        for scale, off_x, off_y in ((0.62, -0.28, 0.22), (0.44, 0.22, -0.2 + 0.06 * sway)):
            font = QFont()
            font.setBold(True)
            font.setPixelSize(max(4, round(size * scale)))
            p.setFont(font)
            p.drawText(QRectF(x + r * off_x - r, y + r * off_y - r, r * 2, r * 2), int(Qt.AlignmentFlag.AlignCenter), "z")
    else:  # Spooked
        _piece(p, "Spirit", x + r * 0.08, y + r * 0.05 * sway, r * 0.42, 180, tones, 1.0)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#2a1c4a"))
        for off in (-0.14, 0.2):
            p.drawEllipse(QPointF(x + r * off, y - r * 0.02 + r * 0.05 * sway), r * 0.08, r * 0.11)
    p.restore()
    return True


EFFECT_LOOP_S = 1.6  # an effect's picture repeats this often


def effect(p: Any, name: str, t: float, x: float, y: float, size: float) -> bool:
    """Paint what an effect looks like on a critter that has it (user 2026-12-26: "status effects needs animation as
    well"), over and around the critter whose middle is (x, y) and which is about `size` tall. It loops every
    EFFECT_LOOP_S for as long as the game keeps calling it. Singed: little flames lick up its sides and smoke curls
    off. Chilled: snowflakes drift down past it. Soaked: drops run off and fall. Tangled: vines wind around it and
    tug. Dazed: stars circle its head. Drowsy: z's float up. Spooked: wisps dart around it. Nothing is drawn farther
    than 0.75 x size from (x, y). False for an effect nobody knows."""
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QFont, QPainter, QPen

    if name not in EFFECT_SHADES or size <= 2:
        return False
    tones = SHADES[EFFECT_SHADES[name]]
    u = (t % EFFECT_LOOP_S) / EFFECT_LOOP_S
    rnd = _rnd(name, 7)
    unit = size * 0.07
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setClipRect(QRectF(x - size * 0.75, y - size * 0.75, size * 1.5, size * 1.5), Qt.ClipOperation.IntersectClip)
    if name == "Singed":
        for i in range(6):
            v = (u + i / 6) % 1.0
            off = (i - 2.5) / 2.5 * size * 0.36
            flick = math.sin((u * 3 + i * 0.37) * 2 * math.pi)
            _piece(p, "Ember", x + off + flick * size * 0.015, y + size * (0.3 - 0.12 * abs(off) / (size * 0.36)),
                   unit * (0.95 + 0.3 * flick), -90 + 10 * flick, tones, 0.95)
            # smoke: a grey puff rising and thinning
            p.setPen(Qt.PenStyle.NoPen)
            p.setOpacity(0.45 * math.sin(math.pi * v))
            p.setBrush(QColor("#9a9a9a"))
            r = unit * (0.5 + 0.9 * v)
            p.drawEllipse(QPointF(x + off * 0.8 + math.sin(v * 5 + i) * size * 0.04, y + size * (0.15 - 0.75 * v)), r, r)
        p.setOpacity(1.0)
    elif name == "Chilled":
        pen = QPen(QColor(tones[1]), max(1.0, size * 0.014))
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        for i in range(8):
            v = (u + rnd.random()) % 1.0
            fx_, fy_ = x + (rnd.random() - 0.5) * size * 1.1 + math.sin(v * 6 + i) * size * 0.04, y + size * (-0.62 + 1.15 * v)
            r = unit * (0.45 + 0.4 * rnd.random())
            p.setOpacity(math.sin(math.pi * v))
            p.setPen(pen)
            for arm in range(3):
                angle = math.pi * arm / 3 + v * 2
                p.drawLine(QPointF(fx_ - math.cos(angle) * r, fy_ - math.sin(angle) * r),
                           QPointF(fx_ + math.cos(angle) * r, fy_ + math.sin(angle) * r))
        # a shiver: two short marks each side of it
        p.setOpacity(0.8)
        shake = math.sin(u * 2 * math.pi * 6) * size * 0.012
        for side in (-1, 1):
            for row in (-0.08, 0.1):
                p.drawLine(QPointF(x + side * size * 0.5 + shake, y + size * row),
                           QPointF(x + side * size * 0.57 + shake, y + size * (row - 0.04)))
        p.setOpacity(1.0)
    elif name == "Soaked":
        for i in range(7):
            v = (u + rnd.random()) % 1.0
            off = (rnd.random() - 0.5) * size * 0.8
            start = y + size * (-0.25 + 0.3 * rnd.random())
            _piece(p, "Brook", x + off, start + size * 0.75 * v * v, unit * (0.75 - 0.2 * v), -90, tones,
                   min(1.0, 4 * v) * (1.0 - v * v))
        _ring(p, x, y + size * 0.44, size * 0.42 * (0.7 + 0.3 * math.sin(u * 2 * math.pi)), size * 0.02, tones[1], 0.7,
              flat=0.28)  # a puddle under it
    elif name == "Tangled":
        tug = math.sin(u * 2 * math.pi * 2) * size * 0.02
        pen = QPen(QColor(tones[2]), max(1.5, size * 0.045))
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setBrush(Qt.BrushStyle.NoBrush)
        for i, (high, wide) in enumerate(((-0.12, 0.44), (0.1, 0.48), (0.3, 0.42))):
            box = QRectF(x - size * wide + tug * (1 if i % 2 else -1), y + size * high - size * 0.09, size * wide * 2,
                         size * 0.18)
            p.setPen(pen)
            p.drawArc(box, 180 * 16, 180 * 16)  # the front half of a loop around it
            lighter = QPen(QColor(tones[0]), max(1.0, size * 0.025))
            lighter.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(lighter)
            p.drawArc(box, 180 * 16, 180 * 16)
            for leaf in (0.25, 0.7):
                angle = math.pi * (1 + leaf)
                _piece(p, "Moss", box.center().x() + math.cos(angle) * box.width() / 2,
                       box.center().y() - math.sin(angle) * box.height() / 2 - unit * 0.5, unit * 0.8,
                       -50 + 100 * leaf + 8 * math.sin(u * 2 * math.pi + i), tones, 1.0)
    elif name == "Dazed":
        for i in range(4):
            angle = u * 2 * math.pi + 2 * math.pi * i / 4
            depth = 0.75 + 0.25 * math.sin(angle)  # the ones at the back are smaller
            _star(p, x + math.cos(angle) * size * 0.36, y - size * 0.5 + math.sin(angle) * size * 0.09,
                  unit * 1.3 * depth, ("#ffd45e", "#fff3c2", "#b8860b"), 0.55 + 0.45 * depth, turn=360 * u, points=5)
    elif name == "Drowsy":
        font = QFont()
        font.setBold(True)
        for i in range(3):
            v = (u + i / 3) % 1.0
            font.setPixelSize(max(4, round(size * (0.12 + 0.12 * v))))
            p.setFont(font)
            p.setOpacity(math.sin(math.pi * v))
            p.setPen(QColor(tones[1]))
            spot = QRectF(x + size * (0.18 + 0.3 * v) + math.sin(v * 6) * size * 0.03 - size * 0.15,
                          y - size * (0.3 + 0.36 * v) - size * 0.15, size * 0.3, size * 0.3)
            p.drawText(spot, int(Qt.AlignmentFlag.AlignCenter), "z")
        p.setOpacity(1.0)
    else:  # Spooked
        for i in range(3):
            angle = u * 2 * math.pi * (1 if i % 2 else -1) + 2 * math.pi * i / 3
            wx, wy = x + math.cos(angle) * size * 0.52, y - size * 0.1 + math.sin(angle * 2) * size * 0.22
            facing = 180 if math.sin(angle) * (1 if i % 2 else -1) < 0 else 0
            _piece(p, "Spirit", wx, wy, unit * 0.9, facing, tones, 0.9)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#2a1c4a"))
            for eye in (-0.3, 0.3):
                p.drawEllipse(QPointF(wx + unit * eye, wy - unit * 0.1), unit * 0.14, unit * 0.2)
        # a startled mark above its head, blinking
        if u % 0.5 < 0.3:
            pen = QPen(QColor(tones[1]), max(1.5, size * 0.03))
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(pen)
            for lean in (-0.12, 0.0, 0.12):
                p.drawLine(QPointF(x + size * lean * 0.9, y - size * 0.56), QPointF(x + size * lean * 1.6, y - size * 0.68))
    p.restore()
    return True


# ---- The same pictures as small kept images, for a game that hands the engine pieces instead of painting
# (Chat Walkers: only a piece whose key or place changed is drawn again). ----
STEP_S = 1 / 15  # one kept picture covers this long
KEEP_BYTES = 8 * 1024 * 1024  # kept pictures stay under this much memory; the one used longest ago goes first
_KEPT: dict[str, tuple[Any, float, float]] = {}
_HELD = [0]  # bytes in _KEPT


def _size_of(image: Any) -> int:
    return 0 if image is None else int(image.sizeInBytes())


def _keep(key: str, entry: tuple[Any, float, float]) -> None:
    """Keep a picture, dropping the ones used longest ago until the rest fit in KEEP_BYTES (sized by bytes, not a
    count, so a royale's many small pictures fit as well as a duel's few big ones; Rosemary 2026-12-26)."""
    _HELD[0] += _size_of(entry[0])
    _KEPT[key] = entry
    while _HELD[0] > KEEP_BYTES and len(_KEPT) > 1:
        _HELD[0] -= _size_of(_KEPT.pop(next(iter(_KEPT)))[0])


def _kept(key: str) -> tuple[Any, float, float] | None:
    """A kept picture, marked as just used."""
    entry = _KEPT.pop(key, None)
    if entry is not None:
        _KEPT[key] = entry
    return entry


def steps(move: str) -> int:
    """How many pictures picture() has for a move (one every STEP_S)."""
    return max(1, math.ceil(length(move) / STEP_S))


def _trim(image: Any) -> tuple[Any, int, int] | None:
    """The image cut down to what is painted, and where that sat: None when nothing is."""
    import numpy as np

    width, height = image.width(), image.height()
    alpha = np.frombuffer(image.constBits(), np.uint8).reshape(height, image.bytesPerLine())[:, 3:width * 4:4]
    rows, cols = np.flatnonzero(alpha.any(axis=1)), np.flatnonzero(alpha.any(axis=0))
    if not len(rows):
        return None
    left, top = int(cols[0]), int(rows[0])
    return image.copy(left, top, int(cols[-1]) - left + 1, int(rows[-1]) - top + 1), left, top


def picture(move: str, step: int, size: float, dx: float = 0.0, dy: float = 0.0) -> tuple[str, Any, float, float] | None:
    """Picture number `step` of a move as (key, QImage, x, y): the image is only as big as what is painted, and x, y
    say where its top left goes, counted from the middle of the critter using the move. (dx, dy) is from that critter
    to its foe, rounded to 4 pixels so two fights the same way apart share pictures. Made once and kept (KEEP_BYTES
    at most; rest() drops them all). None when that picture is empty or the move is over."""
    from PySide6.QtGui import QImage, QPainter

    if not 0 <= int(step) < steps(move) or size <= 1:
        return None
    size, dx, dy = round(size), round(dx / 4) * 4, round(dy / 4) * 4
    key = f"move-fx:{move}:{int(step)}:{size}:{dx}:{dy}"
    if _kept(key) is None:
        edge = math.ceil(size * REACH) + 2
        left, top = min(0, dx) - edge, min(0, dy) - edge
        image = QImage(abs(dx) + 2 * edge, abs(dy) + 2 * edge, QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(0)
        painter = QPainter(image)
        draw(painter, move, min(int(step) * STEP_S, length(move) - 1e-6), (-left, -top), (dx - left, dy - top), size)
        painter.end()
        cut = _trim(image)
        _keep(key, (None, 0.0, 0.0) if cut is None else (cut[0], float(left + cut[1]), float(top + cut[2])))
    image, x, y = _KEPT[key]
    return None if image is None else (key, image, x, y)


def badge_picture(effect: str, size: float) -> tuple[str, Any] | None:
    """An effect's badge as (key, QImage), `size` across (still: a kept picture does not stir). None for an effect
    nobody knows."""
    from PySide6.QtGui import QImage, QPainter

    size = round(size)
    if effect not in EFFECT_SHADES or size <= 2:
        return None
    key = f"effect-badge:{effect}:{size}"
    if _kept(key) is None:
        image = QImage(size + 4, size + 4, QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(0)
        painter = QPainter(image)
        badge(painter, effect, size / 2 + 2, size / 2 + 2, size)
        painter.end()
        _keep(key, (image, 0.0, 0.0))
    return key, _KEPT[key][0]


def rest() -> None:
    """Drop every kept picture (a game calls it when its fights are over)."""
    _KEPT.clear()
    _HELD[0] = 0


def effect_steps() -> int:
    """How many pictures effect_picture() has for one loop."""
    return max(1, round(EFFECT_LOOP_S / STEP_S))


def effect_picture(name: str, step: int, size: float) -> tuple[str, Any, float, float] | None:
    """Picture number `step` (it wraps around) of an effect's loop as (key, QImage, x, y), x and y counted from the
    middle of the critter that has it. Kept like picture(). None for an effect nobody knows or an empty picture."""
    from PySide6.QtGui import QImage, QPainter

    size = round(size)
    if name not in EFFECT_SHADES or size <= 2:
        return None
    step = int(step) % effect_steps()
    key = f"effect-fx:{name}:{step}:{size}"
    if _kept(key) is None:
        edge = math.ceil(size * 0.75) + 2
        image = QImage(2 * edge, 2 * edge, QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(0)
        painter = QPainter(image)
        effect(painter, name, step * STEP_S, edge, edge, size)
        painter.end()
        cut = _trim(image)
        _keep(key, (None, 0.0, 0.0) if cut is None else (cut[0], float(cut[1] - edge), float(cut[2] - edge)))
    image, x, y = _KEPT[key]
    return None if image is None else (key, image, x, y)
