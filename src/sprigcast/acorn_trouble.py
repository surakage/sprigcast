"""Acorn Toss's trouble (user 2026-12-26: Acorn Toss is "to annoy the streamer by throwing things at the stream to
block his view or play sounds or cause stuff like that"; picked all of: bigger splats, sound-only pranks, screen
trouble, a mess that stays until wiped).

    Sound Pranks     nothing to see but a small speaker where the viewer tapped: Alarm Clock, Ding Dong, Knock Knock,
                     Mosquito, Squeaky Toy, Phone Ring, Record Scratch, Siren
    Screen Trouble   Earthquake (the whole stream shakes), Upside Down (it hangs upside down), Blurry Vision (it
                     blurs), Ink Splash (ink over most of the view, then it runs off)
    Sticky Messes    Tar Splat, Bubble Gum, Spider Web: big, and they stay until the streamer wipes them off (a hotkey,
                     a right-click, !toss wipe) or Messes Stay At Most runs out

Earthquake, Upside Down and Blurry Vision are done by the engine to what the bloom on stream shows (acorn_toss puts
the engine's own Shake, Hang and Blur on for their seconds, never saved); here they only show a small badge. Every
picture is painted once and kept in _PAINTED, every sound is made from nothing: acorn_specials.rest() lets go of both.
"""

from __future__ import annotations

import math
import random
from typing import Any

import numpy as np

# id, name, star critter (none), seconds, Bits it starts at, what it does (the settings' tips)
SOUNDS = (
    ("alarm", "Alarm Clock", "", 4.0, 50, "An alarm clock rings and rings"),
    ("doorbell", "Ding Dong", "", 2.6, 25, "Someone is at the door"),
    ("knock", "Knock Knock", "", 2.4, 25, "A loud knock, twice"),
    ("mosquito", "Mosquito", "", 6.0, 50, "A mosquito whines around the streamer's ears"),
    ("squeak", "Squeaky Toy", "", 2.2, 25, "A squeaky toy, squeezed five times"),
    ("phone", "Phone Ring", "", 4.5, 50, "An old phone rings twice"),
    ("scratch", "Record Scratch", "", 1.6, 25, "A record scratch, for an awkward moment"),
    ("siren", "Siren", "", 5.0, 100, "A siren wails past"),
)
TROUBLE = (
    ("quake", "Earthquake", "", 6.0, 100, "The whole stream shakes"),
    ("flip", "Upside Down", "", 10.0, 250, "The whole stream hangs upside down"),
    ("blurry", "Blurry Vision", "", 8.0, 100, "The whole stream goes blurry"),
    ("ink", "Ink Splash", "", 9.0, 100, "Ink covers most of the view, then runs off"),
)
MESSES = (
    ("tar", "Tar Splat", "", 120.0, 100, "A big black splat that stays until you wipe it off"),
    ("gum", "Bubble Gum", "", 120.0, 100, "Pink gum stuck on the view until you wipe it off"),
    ("web", "Spider Web", "", 120.0, 100, "A web across a corner until you wipe it off"),
)
ALL = (*SOUNDS, *TROUBLE, *MESSES)
GROUP = {**{s[0]: "sound" for s in SOUNDS}, **{s[0]: "trouble" for s in TROUBLE}, **{s[0]: "mess" for s in MESSES}}
STICKY = tuple(s[0] for s in MESSES)  # stay until wiped: they play beside the rest and never make one wait
ENGINE = {"quake": "look_shake", "flip": "hang", "blurry": "look_blur"}  # the engine's own filter each one puts on
QUAKE_SIZE = 0.03  # how far an Earthquake moves things, as a share of their short side
BLUR_SIZE = 22.0
WIPE_S = 0.6  # a wiped mess slides off this long
_PAINTED: dict[str, Any] = {}


def _base():
    from sprigcast import acorn_specials

    return acorn_specials


def _weather():
    from sprigcast import acorn_weather

    return acorn_weather


def _ease(t: float) -> float:
    t = min(1.0, max(0.0, t))
    return t * t * (3 - 2 * t)


def rest() -> None:
    """Lets go of every picture painted here (painted again the next time one plays)."""
    _PAINTED.clear()


def _paint(key: str, w: int, h: int, how):
    if key not in _PAINTED:
        image, p = _base()._canvas(w, h)
        try:
            how(p)
        finally:
            p.end()
        _PAINTED[key] = image
    return _PAINTED[key]


# Drawing ---------------------------------------------------------------------------------------------------------

def _badge(d, sp, t: float, w: int, h: int) -> None:
    """A small picture of what is going on, top middle, for its first moments: the streamer sees it is Acorn Toss."""
    show = _ease(t / 0.25) * _ease((2.2 - t) / 0.5)
    if show <= 0.01:
        return
    side = 0.11 * h
    _weather()._at(d, f"trouble:icon:{sp.kind}", icon(sp.kind), w / 2, 0.02 * h + side / 2, side, opacity=show)


def sound(d, sp, t: float, w: int, h: int) -> None:
    """A speaker where the viewer tapped, thumping, with rings going out."""
    show = _ease(t / 0.15) * _ease((sp.seconds - t) / 0.4)
    if show <= 0.01:
        return
    side = 0.16 * h * sp.size
    cx, cy = min(w - side, max(side, sp.x * w)), min(h - side, max(side, sp.y * h))
    for n in range(3):
        age = (t * 1.6 + n / 3) % 1.0
        _weather()._at(d, "trouble:ring", _ring(), cx, cy, side * (0.9 + 1.5 * age), opacity=show * (1 - age) * 0.8)
    thump = 1.0 + 0.1 * abs(math.sin(t * 14))
    _weather()._at(d, f"trouble:icon:{sp.kind}", icon(sp.kind), cx, cy, side * thump, turn=math.sin(t * 9) * 5,
                   opacity=show)


def engine(d, sp, t: float, w: int, h: int) -> None:
    _badge(d, sp, t, w, h)


def ink(d, sp, t: float, w: int, h: int) -> None:
    """Blobs of ink hit one after another until most of the view is covered, then it all runs down and off."""
    rnd = random.Random(sp.seed)
    run = _ease((t - (sp.seconds - 2.6)) / 2.6)  # the last moments: it runs off
    spots = [(sp.x, sp.y)] + [(rnd.uniform(0.08, 0.92), rnd.uniform(0.1, 0.9)) for _ in range(8)]
    for n, (x, y) in enumerate(spots):
        at = n * 0.16
        if t < at:
            continue
        wide = rnd.uniform(0.62, 0.95) * h
        turn = rnd.uniform(0, 360)
        grow = 0.35 + 0.65 * _ease((t - at) / 0.14)
        _weather()._at(d, f"trouble:ink:{n % 3}", _splat(n % 3, "#0b0d18", "#232846"), x * w,
                       y * h + run * 1.25 * h * (0.7 + 0.3 * rnd.random()), wide * grow, turn=turn,
                       opacity=1.0 - 0.35 * run, sy=1.0 + 0.9 * run)
    _badge(d, sp, t, w, h)


def _mess(d, sp, t: float, w: int, h: int, key: str, image, wide: float, cx: float, cy: float, turn: float) -> None:
    left = sp.seconds - t
    off = 1.0 - _ease(left / WIPE_S)  # wiped (or its time is up): it slides off to the side
    land = 0.4 + 0.6 * _ease(t / 0.12)
    _weather()._at(d, key, image, cx + off * 1.3 * w, cy, wide * land, turn=turn + off * 25, opacity=1.0 - 0.5 * off)


def tar(d, sp, t: float, w: int, h: int) -> None:
    rnd = random.Random(sp.seed)
    _mess(d, sp, t, w, h, "trouble:tar", _splat(rnd.randrange(3), "#07070a", "#26262e"), 0.78 * h * sp.size, sp.x * w,
          sp.y * h, rnd.uniform(0, 360))


def gum(d, sp, t: float, w: int, h: int) -> None:
    rnd = random.Random(sp.seed)
    _mess(d, sp, t, w, h, "trouble:gum", _gum(), 0.6 * h * sp.size, sp.x * w, sp.y * h, rnd.uniform(-30, 30))


def web(d, sp, t: float, w: int, h: int) -> None:
    """In the corner nearest the tap, big enough to reach well into the view."""
    left, top = sp.x < 0.5, sp.y < 0.5
    wide = 0.95 * h * sp.size
    d.save()
    d.translate(0 if left else w, 0 if top else h)
    d.scale(1 if left else -1, 1 if top else -1)
    gone = 1.0 - _ease((sp.seconds - t) / WIPE_S)
    d.opacity(_ease(t / 0.3) * (1.0 - gone))
    d.image("trouble:web", _web(), -gone * wide, -gone * wide, wide, wide)
    d.restore()


DRAW = {**{s[0]: sound for s in SOUNDS}, "quake": engine, "flip": engine, "blurry": engine, "ink": ink, "tar": tar,
        "gum": gum, "web": web}


# Painted pictures (once each) -------------------------------------------------------------------------------------

def _blob(rnd: random.Random, cx: float, cy: float, r: float, rough: float, points: int = 40):
    """A closed wobbly outline about (cx, cy)."""
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QPainterPath

    waves = [(rnd.randrange(2, 9), rnd.uniform(0, math.tau), rnd.uniform(0.2, 1.0)) for _ in range(5)]
    total = sum(a for _k, _p, a in waves)
    pts = []
    for n in range(points):
        angle = math.tau * n / points
        wob = sum(a * math.sin(k * angle + ph) for k, ph, a in waves) / total
        rr = r * (1.0 + rough * wob)
        pts.append(QPointF(cx + rr * math.cos(angle), cy + rr * math.sin(angle)))
    path = QPainterPath()
    path.moveTo((pts[-1] + pts[0]) / 2)
    for n, pt in enumerate(pts):  # through the middles, bending at each point: round all the way
        path.quadTo(pt, (pt + pts[(n + 1) % points]) / 2)
    path.closeSubpath()
    return path


def _splat(which: int, dark: str, shine: str):
    """A wet splat: a wobbly middle, arms thrown out with drops at their ends, a soft shine."""
    def how(p):
        from PySide6.QtCore import QPointF, Qt
        from PySide6.QtGui import QColor, QPainterPath

        rnd = random.Random(40 + which)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(dark))
        body = _blob(rnd, 256, 256, 122, 0.3)
        for _ in range(rnd.randrange(12, 17)):  # arms thrown out: wide where they leave, thin, then a drop
            angle, far, thick = rnd.uniform(0, math.tau), rnd.uniform(150, 236), rnd.uniform(16, 34)
            ux, uy = math.cos(angle), math.sin(angle)
            arm = QPainterPath()
            arm.moveTo(256 + 96 * ux - thick * uy, 256 + 96 * uy + thick * ux)
            arm.quadTo(256 + 0.7 * far * ux - 0.12 * thick * uy, 256 + 0.7 * far * uy + 0.12 * thick * ux,
                       256 + far * ux, 256 + far * uy)
            arm.quadTo(256 + 0.7 * far * ux + 0.12 * thick * uy, 256 + 0.7 * far * uy - 0.12 * thick * ux,
                       256 + 96 * ux + thick * uy, 256 + 96 * uy - thick * ux)
            arm.closeSubpath()
            p.drawPath(arm)
            drop = thick * rnd.uniform(0.3, 0.55)
            p.save()
            p.translate(256 + far * ux, 256 + far * uy)
            p.rotate(math.degrees(angle))
            p.drawEllipse(QPointF(0, 0), drop * 1.5, drop)
            p.restore()
            if rnd.random() < 0.55:
                more = far + rnd.uniform(16, 34)
                p.drawEllipse(QPointF(256 + more * ux, 256 + more * uy), drop * 0.5, drop * 0.5)
        p.drawPath(body)
        p.setClipPath(body)
        _weather()._soft(p, 205, 190, 120, shine, 200)
        _weather()._soft(p, 196, 178, 34, "#ffffff", 70)

    return _paint(f"splat:{which}:{dark}", 512, 512, how)


def _gum():
    def how(p):
        from PySide6.QtCore import QPointF, Qt
        from PySide6.QtGui import QColor, QPainterPath, QPen

        rnd = random.Random(77)
        p.setPen(Qt.PenStyle.NoPen)
        for _ in range(7):  # strings pulled out from it
            angle, far = rnd.uniform(0, math.tau), rnd.uniform(170, 236)
            string = QPainterPath()
            string.moveTo(256, 256)
            mid = QPointF(256 + far * 0.6 * math.cos(angle + 0.25), 256 + far * 0.6 * math.sin(angle + 0.25))
            tip = QPointF(256 + far * math.cos(angle), 256 + far * math.sin(angle))
            string.quadTo(mid, tip)
            p.strokePath(string, QPen(QColor("#f06aa6"), rnd.uniform(7, 15), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.setBrush(QColor("#f06aa6"))
            p.drawEllipse(tip, 14, 14)
        body = _blob(rnd, 256, 256, 150, 0.12)
        p.setBrush(QColor("#f47fb4"))
        p.drawPath(body)
        p.setClipPath(body)
        _weather()._soft(p, 300, 320, 170, "#c94a86", 150)
        _weather()._soft(p, 205, 195, 110, "#ffc1dc", 220)
        _weather()._soft(p, 190, 176, 30, "#ffffff", 200)

    return _paint("gum", 512, 512, how)


def _web():
    """A corner web: spokes from the corner, sagging rings between them, a little shine."""
    def how(p):
        from PySide6.QtCore import QPointF, Qt
        from PySide6.QtGui import QColor, QPainterPath, QPen

        spokes = [math.radians(a) for a in (0, 13, 27, 41, 55, 69, 82, 90)]
        for width, colour in ((7.0, QColor(20, 24, 34, 120)), (3.6, QColor(244, 247, 252, 250))):  # a shadow, then silk
            pen = QPen(colour, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            for angle in spokes:
                p.drawLine(QPointF(0, 0), QPointF(505 * math.cos(angle), 505 * math.sin(angle)))
            for ring in range(1, 10):
                r = 50 * ring + 6 * (ring % 2)
                path = QPainterPath()
                path.moveTo(r * math.cos(spokes[0]), r * math.sin(spokes[0]))
                for a, b in zip(spokes, spokes[1:], strict=False):
                    mid = (a + b) / 2
                    path.quadTo(QPointF(r * 0.9 * math.cos(mid), r * 0.9 * math.sin(mid)),
                                QPointF(r * math.cos(b), r * math.sin(b)))
                p.drawPath(path)

    return _paint("web", 512, 512, how)


def _ring():
    def how(p):
        from PySide6.QtCore import QPointF, Qt
        from PySide6.QtGui import QColor, QPen

        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(20, 24, 34, 150), 13))
        p.drawEllipse(QPointF(128, 128), 112, 112)
        p.setPen(QPen(QColor("#ffe45c"), 7))
        p.drawEllipse(QPointF(128, 128), 112, 112)

    return _paint("ring", 256, 256, how)


TILES = {"alarm": "#d9482b", "doorbell": "#c98a2b", "knock": "#8a5a34", "mosquito": "#5d7a3a", "squeak": "#e8a020",
         "phone": "#3f7fbf", "scratch": "#3a3350", "siren": "#b8303a", "quake": "#7a5a3c", "flip": "#3f6fb0",
         "blurry": "#6f8aa0", "ink": "#4a5a8a", "tar": "#8d939c", "gum": "#7fc6d8", "web": "#55607a"}


def icon(sid: str):
    """Its small picture (the extension's list, the badge on stream, the speaker of a sound): a rounded tile."""
    def how(p):
        from PySide6.QtCore import QPointF, QRectF, Qt
        from PySide6.QtGui import QColor, QPainterPath, QPen

        box = QPainterPath()
        box.addRoundedRect(QRectF(4, 4, 184, 184), 34, 34)
        p.setPen(QPen(QColor(20, 24, 34, 200), 6))
        p.setBrush(QColor(TILES.get(sid, "#55607a")))
        p.drawPath(box)
        p.setClipPath(box)
        p.setRenderHint(p.RenderHint.SmoothPixmapTransform)
        white, ink_ = QColor("#fbf7ee"), QColor("#1a1d28")
        if GROUP.get(sid) == "sound":  # what makes the sound, with two sound waves at its side
            line = QPen(ink_, 6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
            p.setPen(line)
            p.setBrush(white)
            if sid == "alarm":  # a clock with two bells and a hammer
                for x in (58, 114):
                    p.drawEllipse(QPointF(x, 52), 20, 16)
                p.drawLine(QPointF(86, 30), QPointF(86, 50))
                p.drawEllipse(QPointF(86, 104), 50, 50)
                p.drawLine(QPointF(86, 104), QPointF(86, 74))
                p.drawLine(QPointF(86, 104), QPointF(108, 112))
                p.drawLine(QPointF(52, 148), QPointF(42, 164))
                p.drawLine(QPointF(120, 148), QPointF(130, 164))
            elif sid == "doorbell":  # a bell
                bell = QPainterPath()
                bell.moveTo(36, 136)
                bell.cubicTo(60, 120, 46, 44, 86, 44)
                bell.cubicTo(126, 44, 112, 120, 136, 136)
                bell.closeSubpath()
                p.drawPath(bell)
                p.drawEllipse(QPointF(86, 150), 12, 12)
                p.drawEllipse(QPointF(86, 38), 8, 8)
            elif sid == "knock":  # a door with a knob
                p.setBrush(QColor("#c98a4a"))
                p.drawRoundedRect(QRectF(44, 30, 84, 136), 8, 8)
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawRoundedRect(QRectF(58, 46, 56, 44), 4, 4)
                p.drawRoundedRect(QRectF(58, 104, 56, 46), 4, 4)
                p.setBrush(QColor("#ffe45c"))
                p.drawEllipse(QPointF(116, 98), 7, 7)
            elif sid == "mosquito":  # a little body, two wings, a long nose
                p.setBrush(QColor(251, 247, 238, 170))
                p.drawEllipse(QPointF(70, 70), 30, 16)
                p.drawEllipse(QPointF(112, 62), 30, 16)
                p.setBrush(ink_)
                p.drawEllipse(QPointF(92, 104), 30, 13)
                p.drawEllipse(QPointF(128, 110), 12, 12)
                p.drawLine(QPointF(138, 114), QPointF(160, 140))
                for x in (76, 92, 108):
                    p.drawLine(QPointF(x, 114), QPointF(x - 10, 150))
            elif sid == "squeak":  # a rubber duck
                p.setBrush(QColor("#ffe45c"))
                p.drawEllipse(QPointF(84, 122), 50, 34)
                p.drawEllipse(QPointF(112, 76), 28, 28)
                p.setBrush(QColor("#f0992b"))
                p.drawEllipse(QPointF(144, 82), 14, 8)
                p.setBrush(ink_)
                p.drawEllipse(QPointF(118, 68), 4, 4)
            elif sid == "phone":  # an old handset
                hand = QPainterPath()
                hand.moveTo(34, 96)
                hand.cubicTo(34, 36, 142, 36, 142, 96)
                hand.lineTo(112, 96)
                hand.cubicTo(112, 78, 64, 78, 64, 96)
                hand.closeSubpath()
                p.drawPath(hand)
                p.drawRoundedRect(QRectF(44, 106, 88, 52), 12, 12)
                p.setBrush(ink_)
                p.drawEllipse(QPointF(88, 132), 12, 12)
            elif sid == "scratch":  # a record
                p.setBrush(ink_)
                p.drawEllipse(QPointF(88, 98), 60, 60)
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.setPen(QPen(QColor("#6a6f80"), 3))
                for r in (30, 40, 50):
                    p.drawEllipse(QPointF(88, 98), r, r)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor("#ff5a6e"))
                p.drawEllipse(QPointF(88, 98), 18, 18)
                p.setBrush(white)
                p.drawEllipse(QPointF(88, 98), 4, 4)
            else:  # siren: a dome light on its base
                p.setBrush(QColor("#ff5a6e"))
                dome = QPainterPath()
                dome.moveTo(48, 130)
                dome.cubicTo(48, 40, 128, 40, 128, 130)
                dome.closeSubpath()
                p.drawPath(dome)
                p.setBrush(white)
                p.drawRoundedRect(QRectF(34, 130, 108, 26), 8, 8)
                p.setPen(Qt.PenStyle.NoPen)
                p.drawEllipse(QPointF(72, 84), 9, 16)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(white, 7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            for r in (22, 40):
                p.drawArc(QRectF(140 - r, 44 - r, 2 * r, 2 * r), -20 * 16, 80 * 16)
        elif sid == "quake":  # a cracked ground line with shake marks
            p.setPen(QPen(white, 10, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            crack = QPainterPath()
            crack.moveTo(96, 20)
            for x, y in ((78, 56), (112, 84), (84, 118), (108, 146), (92, 176)):
                crack.lineTo(x, y)
            p.drawPath(crack)
            for x in (34, 158):
                for y in (60, 96, 132):
                    p.drawLine(QPointF(x - 12, y), QPointF(x + 12, y - 10))
        elif sid == "flip":  # a little screen, upside down, with a turning arrow
            p.setPen(QPen(ink_, 6))
            p.setBrush(white)
            p.drawRoundedRect(QRectF(40, 62, 112, 74), 10, 10)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#6fe36a"))
            p.drawRect(QRectF(46, 68, 100, 22))  # the grass is at the top: upside down
            p.setBrush(QColor("#ffe45c"))
            p.drawEllipse(QPointF(124, 116), 10, 10)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(white, 9, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawArc(QRectF(24, 26, 144, 144), 20 * 16, 140 * 16)
            p.drawArc(QRectF(24, 26, 144, 144), 200 * 16, 140 * 16)
        elif sid == "blurry":  # a pair of glasses, smeared
            for dx, alpha in ((-10, 70), (0, 255), (10, 70)):
                c = QColor(white)
                c.setAlpha(alpha)
                p.setPen(QPen(c, 9))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawEllipse(QPointF(62 + dx, 100), 30, 30)
                p.drawEllipse(QPointF(130 + dx, 100), 30, 30)
                p.drawLine(QPointF(92 + dx, 100), QPointF(100 + dx, 100))
        elif sid == "ink":
            p.drawImage(QRectF(8, 8, 176, 176), _splat(0, "#0b0d18", "#232846"))
        elif sid == "tar":
            p.drawImage(QRectF(8, 8, 176, 176), _splat(1, "#07070a", "#26262e"))
        elif sid == "gum":
            p.drawImage(QRectF(14, 14, 164, 164), _gum())
        else:
            p.drawImage(QRectF(4, 4, 200, 200), _web())

    return _paint(f"icon:{sid}", 192, 192, how)


NAMES = {s[0]: s[1] for s in ALL}


# Sound -----------------------------------------------------------------------------------------------------------

CUES = {"alarm": ((0.0, "alarm"),), "doorbell": ((0.1, "doorbell"),), "knock": ((0.1, "knock"), (1.1, "knock")),
        "mosquito": ((0.0, "mosquito"),), "squeak": ((0.1, "squeak"),), "phone": ((0.0, "phone"), (2.2, "phone")),
        "scratch": ((0.05, "scratch"),), "siren": ((0.0, "siren"),),
        "quake": ((0.0, "quake"), (2.6, "quake")), "flip": ((0.0, "whoop"),), "blurry": ((0.0, "woozy"),),
        "ink": ((0.0, "splat"), (0.32, "splat"), (0.64, "splat"), (0.96, "splat")),
        "tar": ((0.0, "splat"),), "gum": ((0.0, "splat"),), "web": ((0.0, "twang"),)}
PEAKS = {"mosquito": 0.6, "quake": 0.85, "woozy": 0.6, "twang": 0.7}


def sfx(name: str, rate: int) -> np.ndarray | None:
    """One of these sounds (mono), or None when it isn't one."""
    R = rate
    rnd = np.random.default_rng(len(name) * 17 + 3)

    def tt(seconds: float) -> np.ndarray:
        return np.arange(int(R * seconds), dtype=np.float32) / R

    def noise(n: int) -> np.ndarray:
        return rnd.standard_normal(n).astype(np.float32)

    def smooth(x: np.ndarray, k: int) -> np.ndarray:  # a running mean by sums: quick however wide
        c = np.cumsum(np.concatenate((np.zeros(k, np.float32), x.astype(np.float64))))
        return ((c[k:] - c[:-k]) / k).astype(np.float32)

    def tone(f, t: np.ndarray) -> np.ndarray:
        return np.sin(2 * np.pi * np.cumsum(np.broadcast_to(np.asarray(f, np.float32), (len(t),))) / R).astype(np.float32)

    def env(t: np.ndarray, attack: float, release: float) -> np.ndarray:
        return np.minimum(1.0, t / max(1e-3, attack)) * np.exp(-np.maximum(0.0, t - attack) / max(1e-3, release))

    def put(out: np.ndarray, at: float, part: np.ndarray) -> None:
        i = int(at * R)
        part = part[:max(0, len(out) - i)]
        out[i:i + len(part)] += part

    def ends(t: np.ndarray, length: float, rise: float = 0.01, fall: float = 0.05) -> np.ndarray:
        return np.minimum(1.0, t / rise) * np.minimum(1.0, np.maximum(0.0, length - t) / fall)

    if name == "alarm":  # a clock's bell: a hard bright ring, hammered, in three bursts
        t = tt(3.8)
        hammer = (np.sin(2 * np.pi * 26 * t) > 0).astype(np.float32)
        bell = tone(2380.0, t) * 0.5 + tone(3170.0, t) * 0.3 + tone(4620.0, t) * 0.2
        bursts = ((t % 1.3) < 1.0).astype(np.float32)
        mono = bell * (0.35 + 0.65 * smooth(hammer, 40)) * smooth(bursts, 200) * ends(t, 3.8)
    elif name == "doorbell":  # ding (high), dong (a third lower), each ringing on
        mono = np.zeros(int(R * 2.4), np.float32)
        for at, f in ((0.0, 659.3), (0.55, 523.3)):
            t = tt(1.8)
            put(mono, at, (tone(f, t) * 0.6 + tone(f * 2.0, t) * 0.25 + tone(f * 3.01, t) * 0.12) * env(t, 0.004, 0.5))
    elif name == "knock":  # three raps on wood
        mono = np.zeros(int(R * 0.9), np.float32)
        for k in range(3):
            t = tt(0.16)
            rap = tone(190.0 - 60.0 * t / 0.16, t) * 0.8 + smooth(noise(len(t)), 6) * 0.9
            put(mono, 0.05 + 0.2 * k, rap * env(t, 0.002, 0.035))
    elif name == "mosquito":  # a thin whine that comes and goes, never quite steady
        t = tt(5.8)
        near = 0.35 + 0.65 * (0.5 + 0.5 * np.sin(2 * np.pi * 0.31 * t + 1.0)) ** 2
        f = 610.0 + 45.0 * np.sin(2 * np.pi * 0.7 * t) + 22.0 * np.sin(2 * np.pi * 5.1 * t)
        whine = tone(f, t) * 0.6 + tone(f * 2.0, t) * 0.3 + tone(f * 3.0, t) * 0.15
        mono = whine * near * (0.8 + 0.2 * np.sin(2 * np.pi * 160 * t)) * ends(t, 5.8, 0.3, 0.6)
    elif name == "squeak":  # five squeezes: up as it is pressed, down as it lets go
        mono = np.zeros(int(R * 1.9), np.float32)
        for k in range(5):
            t = tt(0.26)
            up = np.sin(np.pi * t / 0.26)
            put(mono, 0.02 + 0.36 * k, (tone(1500.0 + 1500.0 * up, t) * 0.7 + tone(3000.0 + 3000.0 * up, t) * 0.2)
                * up ** 0.6)
    elif name == "phone":  # an old bell phone: two close notes, fluttered, ring ring
        mono = np.zeros(int(R * 2.0), np.float32)
        for at in (0.0, 0.95):
            t = tt(0.75)
            flutter = 0.55 + 0.45 * np.sin(2 * np.pi * 21 * t)
            put(mono, at, (tone(1318.5, t) + tone(1568.0, t)) * 0.45 * flutter * ends(t, 0.75, 0.005, 0.12))
    elif name == "scratch":  # a record pulled back under the needle
        t = tt(1.1)
        pull = np.sin(np.pi * np.minimum(1.0, t / 0.55)) * (t < 0.55) + 0.6 * np.sin(np.pi * (t - 0.55) / 0.3) * ((t >= 0.55) & (t < 0.85))
        grit = smooth(noise(len(t)), 3)
        mono = (tone(260.0 + 1500.0 * np.abs(pull), t) * 0.5 + grit * 0.9) * np.abs(pull) ** 0.7
    elif name == "siren":  # a two-tone wail, sliding between its notes
        t = tt(4.8)
        f = 680.0 + 260.0 * np.sin(2 * np.pi * 0.62 * t)
        wail = tone(f, t) * 0.6 + tone(f * 2.0, t) * 0.22 + tone(f * 3.0, t) * 0.1
        mono = wail * ends(t, 4.8, 0.15, 0.7)
    elif name == "quake":  # a deep rumble with things rattling
        t = tt(3.4)
        low = smooth(noise(len(t)), 220) * 9.0 + tone(41.0, t) * 0.5 + tone(57.0, t) * 0.35
        rattle = smooth(noise(len(t)), 4) * (np.sin(2 * np.pi * 9.5 * t) > 0.2) * 0.22
        mono = (low + rattle) * ends(t, 3.4, 0.4, 0.9)
    elif name == "whoop":  # the world turning over: a slide up and back down
        t = tt(1.3)
        f = 220.0 + 900.0 * np.sin(np.pi * t / 1.3) ** 2
        mono = (tone(f, t) * 0.6 + tone(f * 1.5, t) * 0.2) * ends(t, 1.3, 0.03, 0.25)
    elif name == "woozy":  # a slow wobbling pad
        t = tt(3.0)
        f = 196.0 * (1.0 + 0.03 * np.sin(2 * np.pi * 1.1 * t))
        mono = (tone(f, t) + tone(f * 1.26, t) + tone(f * 1.5, t)) / 3 * ends(t, 3.0, 0.5, 1.2)
    elif name == "splat":  # something wet hits the glass
        t = tt(0.5)
        mono = (smooth(noise(len(t)), 14) * 2.2 * env(t, 0.004, 0.07) + tone(150.0 - 180.0 * t, t) * 0.7 * env(t, 0.002, 0.05)
                + smooth(noise(len(t)), 3) * 0.25 * env(t, 0.03, 0.12))
    elif name == "twang":  # a web string pulled tight
        t = tt(0.9)
        f = 420.0 * (1.0 + 0.5 * np.exp(-t * 9))
        mono = (tone(f, t) * 0.6 + tone(f * 2.02, t) * 0.25) * env(t, 0.003, 0.25)
    else:
        return None
    return np.asarray(mono, np.float32)
