"""Acorn Toss's trouble (user 2026-12-26: Acorn Toss is "to annoy the streamer by throwing things at the stream to
block his view or play sounds or cause stuff like that"; picked all of: bigger splats, sound-only pranks, screen
trouble, a mess that stays until wiped).

    Sound Pranks     nothing to see but a small speaker where the viewer tapped: Alarm Clock, Ding Dong, Knock Knock,
                     Mosquito, Squeaky Toy, Phone Ring, Record Scratch, Siren
    Screen Trouble   Earthquake (the whole stream shakes), Upside Down (it hangs upside down), Blurry Vision (it
                     blurs), Ink Splash (ink over most of the view, then it runs off), Barrage (two dozen of the things viewers
                     throw, all at once)
    Sticky Messes    Tar Splat, Bubble Gum, Spider Web: big, and they stay until the streamer wipes them off (a hotkey,
                     a right-click, !toss wipe) or Messes Stay At Most runs out

Earthquake, Upside Down and Blurry Vision are done by the engine to what the bloom on stream shows (acorn_toss puts
the engine's own Shake, Hang and Blur on for their seconds, never saved); here they only show a small badge. Every
picture is read or painted once and kept in _PAINTED, every sound is made from nothing: acorn_specials.rest() lets go
of both.

(user 2026-12-26 "let me see how they look in 3d", then "looks good") the tar, gum, web and ink, and what five of the
Sound Pranks show, are modelled in Blender like the props (tools/critter_art/models/trouble.py); the painted ones
below stand in when a picture is missing. (user: "does the tar drips down the screen") Tar's drips are drawn here, so
they crawl down the longer it stays.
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
    ("barrage", "Barrage", "", 4.0, 100, "Two dozen things are thrown at the screen at once"),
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
BARRAGE = 24  # things in a Barrage (acorn_toss throws them, over BARRAGE_S)
BARRAGE_S = 2.6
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


def _asset(name: str):
    """A picture modelled in Blender (tools/critter_art/models/trouble.py), or None (then it's painted here)."""
    key = f"asset:{name}"
    if key not in _PAINTED:
        from PySide6.QtGui import QImage

        image = QImage(str(_base()._art(f"trouble/{name}")))
        _PAINTED[key] = None if image.isNull() else image.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
    return _PAINTED[key]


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
    prop = _asset(sp.kind)  # the thing that makes the noise, where there is a model of it
    _weather()._at(d, f"trouble:{'prop' if prop is not None else 'icon'}:{sp.kind}", prop if prop is not None else icon(sp.kind),
                   cx, cy, side * thump * (1.25 if prop is not None else 1.0), turn=math.sin(t * 9) * 5, opacity=show)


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
        model = _asset(f"ink{n % 3}")
        if model is not None:
            wide *= 1.3  # the model sits inside its picture
        _weather()._at(d, f"trouble:ink:{n % 3}", model if model is not None else _splat(n % 3, "#0b0d18", "#232846"), x * w,
                       y * h + run * 1.25 * h * (0.7 + 0.3 * rnd.random()), wide * grow, turn=turn,
                       opacity=1.0 - 0.35 * run, sy=1.0 + 0.9 * run)
    _badge(d, sp, t, w, h)


def _mess(d, sp, t: float, w: int, h: int, key: str, image, wide: float, cx: float, cy: float, turn: float) -> None:
    left = sp.seconds - t
    off = 1.0 - _ease(left / WIPE_S)  # wiped (or its time is up): it slides off to the side
    land = 0.4 + 0.6 * _ease(t / 0.12)
    _weather()._at(d, key, image, cx + off * 1.3 * w, cy, wide * land, turn=turn + off * 25, opacity=1.0 - 0.5 * off)


TAR = "#2f3135"  # the model's own black, for the drips drawn here
DRIPS = 5
DRIP_FAR = 0.62  # how far the longest drip gets, as a share of the screen's height
DRIP_S = 45.0  # a drip is about two thirds of its way after this long


def tar(d, sp, t: float, w: int, h: int) -> None:
    """The lump lands, then its drips crawl down the screen for as long as it stays: fast at first, slower and slower."""
    rnd = random.Random(sp.seed)
    model = _asset("tar")
    image = model if model is not None else _splat(rnd.randrange(3), "#07070a", "#26262e")
    wide = (0.9 if model is not None else 0.78) * h * sp.size
    turn = rnd.uniform(0, 360)
    cx, cy = sp.x * w, sp.y * h
    off = 1.0 - _ease((sp.seconds - t) / WIPE_S)  # wiped: it all slides off to the side
    slide = off * 1.3 * w
    d.save()
    d.opacity(1.0 - 0.5 * off)
    for n in range(DRIPS):
        x = cx + slide + ((n + 0.5) / DRIPS - 0.5 + rnd.uniform(-0.04, 0.04)) * 0.3 * wide  # from under the lump
        thick = rnd.uniform(0.028, 0.05) * wide
        far = rnd.uniform(0.3, 1.0) * DRIP_FAR * h
        slow = rnd.uniform(0.6, 1.5) * DRIP_S
        after = max(0.0, t - 0.3 - 0.5 * n * rnd.random())
        long = far * (1.0 - math.exp(-after / slow)) + 0.2 * wide * _ease(after / 1.2)
        if long < 1:
            continue
        top = cy - 0.02 * wide  # inside the lump, which is drawn over their tops
        d.image("trouble:tar:stem", _stem(), x - thick / 2, top, thick, long)
        d.image("trouble:tar:drop", _drop(), x - thick, top + long - thick * 0.9, thick * 2, thick * 2.6)
    d.restore()
    land = 0.4 + 0.6 * _ease(t / 0.12)
    _weather()._at(d, "trouble:tar", image, cx + slide, cy, wide * land, turn=turn + off * 25, opacity=1.0 - 0.5 * off)


def gum(d, sp, t: float, w: int, h: int) -> None:
    rnd = random.Random(sp.seed)
    model = _asset("gum")
    _mess(d, sp, t, w, h, "trouble:gum", model if model is not None else _gum(), (0.72 if model is not None else 0.6) * h * sp.size,
          sp.x * w, sp.y * h, rnd.uniform(-30, 30))


def web(d, sp, t: float, w: int, h: int) -> None:
    """In the corner nearest the tap, big enough to reach well into the view."""
    left, top = sp.x < 0.5, sp.y < 0.5
    wide = 0.95 * h * sp.size
    d.save()
    d.translate(0 if left else w, 0 if top else h)
    d.scale(1 if left else -1, 1 if top else -1)
    gone = 1.0 - _ease((sp.seconds - t) / WIPE_S)
    d.opacity(_ease(t / 0.3) * (1.0 - gone))
    model = _asset("web")
    d.image("trouble:web", model if model is not None else _web(), -gone * wide, -gone * wide, wide, wide)
    d.restore()


DRAW = {**{s[0]: sound for s in SOUNDS}, "quake": engine, "flip": engine, "blurry": engine, "barrage": engine, "ink": ink,
        "tar": tar,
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


def _stem():
    """A tar drip's stem: stretched to the drip's length, a little light down one side."""
    def how(p):
        from PySide6.QtCore import QRectF
        from PySide6.QtGui import QColor, QLinearGradient

        across = QLinearGradient(0, 0, 32, 0)
        for at, colour in ((0.0, "#1d1e21"), (0.3, "#44464c"), (0.55, TAR), (1.0, "#1a1b1e")):
            across.setColorAt(at, QColor(colour))
        p.fillRect(QRectF(0, 0, 32, 32), across)

    return _paint("stem", 32, 32, how)


def _drop():
    """The fat drop at a drip's end."""
    def how(p):
        from PySide6.QtCore import QPointF, Qt
        from PySide6.QtGui import QColor, QPainterPath

        drop = QPainterPath()
        drop.moveTo(24, 0)
        drop.cubicTo(24, 30, 4, 44, 4, 76)
        drop.cubicTo(4, 108, 60, 108, 60, 76)
        drop.cubicTo(60, 44, 40, 30, 40, 0)
        drop.closeSubpath()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(TAR))
        p.drawPath(drop)
        p.setClipPath(drop)
        _weather()._soft(p, 44, 86, 40, "#151618", 200)
        _weather()._soft(p, 24, 62, 12, "#70737b", 170)
        p.setBrush(QColor(TAR))
        p.drawEllipse(QPointF(32, 6), 9, 9)

    return _paint("drop", 64, 104, how)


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


# (user 2026-12-26 "Design the icons with how the others for voice n props where designed") the voice icons' look
# (app/voice_icons.py, Petal's pc-08 label tile): a tile from the colour's light shade to its middle one, a light line
# inside the top, a dark rim; on it a two-tone drawing on a 24 x 24 grid: lines, a white body ("T_"), small solid
# parts ("S_") in the tile's dark shade.
SHADES = {"red": ("#ffa29b", "#e2463d", "#76150f"), "amber": ("#ffd27a", "#e09a2a", "#7a4a0c"),
          "cocoa": ("#d8a985", "#8f5e3c", "#45291a"), "lime": ("#d8f08a", "#8cbf26", "#3d5a08"),
          "yellow": ("#ffe880", "#d6b10c", "#6b5500"), "blue": ("#8cc2ff", "#3d7fd6", "#1b3f73"),
          "violet": ("#cfa6ff", "#8a55d6", "#46257a"), "rose": ("#ff9ab8", "#e43a72", "#7a1238"),
          "orange": ("#ffb27a", "#e8702e", "#7a330c"), "teal": ("#7fe6d9", "#2aa596", "#0f544c"),
          "slate": ("#c4d2ca", "#7f948a", "#36443d"), "magenta": ("#f39ad8", "#c2369b", "#5e0f48"),
          "green": ("#6fe3a3", "#2fae6b", "#155c38")}


def _lobes(seed: int, lobes: int, far: float, near: float) -> str:
    """A splat's outline as an SVG path about (12, 12): round lobes thrown out, some further than others."""
    rnd = random.Random(seed)
    pts = []
    for n in range(lobes * 2):
        angle = math.tau * n / (lobes * 2) + rnd.uniform(-0.08, 0.08)
        r = (far * rnd.uniform(0.6, 1.0)) if n % 2 == 0 else near * rnd.uniform(0.8, 1.1)
        pts.append((12 + r * math.cos(angle), 12 + r * math.sin(angle)))
    mid = [((a[0] + b[0]) / 2, (a[1] + b[1]) / 2) for a, b in zip(pts, pts[1:] + pts[:1], strict=True)]
    d = f"M{mid[-1][0]:.2f} {mid[-1][1]:.2f}"
    for pt, m in zip(pts, mid, strict=True):
        d += f"Q{pt[0]:.2f} {pt[1]:.2f} {m[0]:.2f} {m[1]:.2f}"
    return d + "z"


GLYPHS = {
    "alarm": ("red", '<path S_ d="M3.4 7.6a3.6 3.6 0 0 1 5.2-3.8zM20.6 7.6a3.6 3.6 0 0 0-5.2-3.8z"/>'
                     '<circle T_ cx="12" cy="13" r="7.2"/><path d="M12 9.2V13l2.7 1.7M7.2 18.8l-1.5 1.9M16.8 18.8l1.5 1.9"/>'),
    "doorbell": ("amber", '<path T_ d="M4.8 16.6c1.7-1.5 2.2-3.5 2.2-6.2a5 5 0 0 1 10 0c0 2.7.5 4.7 2.2 6.2z"/>'
                          '<path S_ d="M9.8 18.6a2.2 2.2 0 0 0 4.4 0z"/><path d="M12 5.4V3.6"/>'
                          '<path d="M20.4 8.2a9 9 0 0 0-2.2-3.6M3.6 8.2a9 9 0 0 1 2.2-3.6" stroke-width="1.4"/>'),
    "knock": ("cocoa", '<rect T_ x="5" y="3.4" width="10.6" height="17.2" rx="1.7"/><circle S_ cx="12.9" cy="12.4" r="1.15"/>'
                       '<path d="M7.6 6.6h5.4M7.6 16.8h5.4" stroke-width="1.3"/><path d="M18.4 8.4l2.2-1.2M18.8 12h2.4M18.4 15.6l2.2 1.2"/>'),
    "mosquito": ("lime", '<ellipse T_ cx="8.4" cy="7.8" rx="4.3" ry="2.4" transform="rotate(-24 8.4 7.8)"/>'
                         '<ellipse T_ cx="15.4" cy="6.6" rx="4.3" ry="2.4" transform="rotate(22 15.4 6.6)"/>'
                         '<ellipse S_ cx="11.2" cy="12.8" rx="4.6" ry="2.3" transform="rotate(-10 11.2 12.8)"/>'
                         '<circle S_ cx="16.4" cy="12.2" r="1.8"/>'
                         '<path d="M17.7 13.2l3 3.8M8.6 14.6l-1.8 4.6M11.3 15v4.8M13.9 14.7l1.6 4.3"/>'),
    "squeak": ("yellow", '<ellipse T_ cx="10.6" cy="15.6" rx="7.6" ry="5"/><circle T_ cx="14.6" cy="8.6" r="4.4"/>'
                         '<path S_ d="M18.5 7.7l3.3 1.1-3.1 1.8z"/><circle S_ cx="15.6" cy="7.8" r=".95"/>'
                         '<path d="M6 15.2c1.3 1.7 3.6 2.1 5.8 1.2"/>'),
    "phone": ("blue", '<path T_ d="M6.8 10.5h10.4l3 8.2a1.5 1.5 0 0 1-1.4 2H5.2a1.5 1.5 0 0 1-1.4-2z"/><path T_ d="M2.8 9.3V8'
                      'a3.5 3.5 0 0 1 3.5-3.5h11.4A3.5 3.5 0 0 1 21.2 8v1.3a1.2 1.2 0 0 1-1.2 1.2h-2.3a1.2 1.2 0 0 1-1.2-1.2'
                      'V8.3h-9v1a1.2 1.2 0 0 1-1.2 1.2H4a1.2 1.2 0 0 1-1.2-1.2z"/><circle cx="12" cy="15.3" r="2.8"/>'
                      '<circle S_ cx="12" cy="15.3" r="1"/>'),
    "scratch": ("violet", '<circle T_ cx="11" cy="13" r="8"/><circle S_ cx="11" cy="13" r="2.7"/>'
                          '<path d="M11 7.8a5.2 5.2 0 0 1 5.2 5.2M11 18.2a5.2 5.2 0 0 1-5.2-5.2" stroke-width="1.2"/>'
                          '<path d="M21 3.4l-2.2 6.6-3 2.4" stroke-width="2"/>'),
    "siren": ("rose", '<path T_ d="M6.8 16.6V12a5.2 5.2 0 0 1 10.4 0v4.6z"/><rect S_ x="4.4" y="16.6" width="15.2" height="3.8" rx="1.3"/>'
                      '<path d="M12 10.4v3.2M12 2.8v1.9M4.9 5.8l1.3 1.4M19.1 5.8l-1.3 1.4M2.6 11.6h1.9M19.5 11.6h1.9"/>'),
    "quake": ("orange", '<path T_ d="M2.8 13.4h6.4l1.7 2.8 2-3.4 1.7 2.6 1.3-2h5.3v7.2H2.8z"/>'
                        '<path d="M12.4 3.2l-1.8 3.2 2.8 1.5-1.7 3.1" stroke-width="2"/>'
                        '<path d="M5.6 9.2l-2-.9M18.4 9.2l2-.9M6.4 5.6L5 4.2M17.6 5.6L19 4.2"/>'),
    "flip": ("teal", '<path d="M4.3 9.2A8.2 8.2 0 0 1 18.8 7.6M19.7 14.8a8.2 8.2 0 0 1-14.5 1.6"/>'
                     '<path S_ d="M20.3 3.9l.3 5-4.7-1.4zM3.7 20.1l-.3-5 4.7 1.4z"/>'
                     '<rect T_ x="7.6" y="8.8" width="8.8" height="6.4" rx="1.3"/><path S_ d="M9.4 10.3h5.2l-2.6 3.3z"/>'),
    "blurry": ("slate", '<circle T_ cx="7.4" cy="13.2" r="4.2"/><circle T_ cx="16.6" cy="13.2" r="4.2"/>'
                        '<path d="M11.6 12.6h.8M3.3 12.2L2.4 8.2M20.7 12.2l.9-4"/>'
                        '<path d="M5.8 12.4l2.2 2.2M6.6 14.8l-.6-.6M15 12.4l2.2 2.2M15.8 14.8l-.6-.6" stroke-width="1.2"/>'),
    "barrage": ("green", '<circle T_ cx="7" cy="16.4" r="3.4"/><circle T_ cx="15.6" cy="18" r="2.6"/>'
                         '<circle T_ cx="17" cy="9.8" r="3"/><path d="M5.4 13.4l.7-1.3M15.2 6.6L13 2.8M10.4 5.4L8.6 2.6'
                         'M6.2 9.4L3.4 4.6M19.4 5.8l-1-1.8M11.6 12.6L9.8 9.4"/>'),
    "ink": ("blue", f'<path S_ d="{_lobes(11, 7, 10.2, 5.4)}"/><circle S_ cx="20.6" cy="4.4" r="1.150"/>'
                    '<circle S_ cx="3.6" cy="18.8" r=".9"/><circle S_ cx="21" cy="19.4" r=".7"/>'
                    '<path T_ stroke-width="0" d="M8.2 9.4a4 4 0 0 1 3.2-2.2c.5 0 .6.6.2.8a4.6 4.6 0 0 0-2.4 2c-.3.5-1.2.1-1-.6z"/>'),
    "tar": ("slate", '<path S_ d="M3.6 6.4a2.6 2.6 0 0 1 2.6-2.6h11.6a2.6 2.6 0 0 1 2.6 2.6v2.8a1.5 1.5 0 0 1-1.5 1.5'
                     'a1.5 1.5 0 0 0-1.5 1.5v3.6a1.6 1.6 0 0 1-3.2 0v-2a1.4 1.4 0 0 0-2.8 0v5.2a1.7 1.7 0 0 1-3.4 0v-7.4'
                     'a1.4 1.4 0 0 0-1.4-1.4 1.4 1.4 0 0 1-1.4-1.4z"/><circle S_ cx="18.2" cy="19.2" r="1.2"/>'
                     '<path T_ stroke-width="0" d="M6.4 5.8h5a.6.6 0 0 1 0 1.2h-5a.6.6 0 0 1 0-1.2z"/>'),
    "gum": ("magenta", '<circle T_ cx="12" cy="9.8" r="6.8"/><path d="M8.4 8.6A3.9 3.9 0 0 1 11 5.9" stroke-width="1.4"/>'
                       '<path S_ d="M9.2 16.2h5.6c0 1.1-.5 1.6-.5 2.4s.9 1.2.9 2.2H8.8c0-1 .9-1.4.9-2.2s-.5-1.3-.5-2.4z"/>'),
    "web": ("violet", '<path d="M3.4 3.4h17.2M3.4 3.4v17.2M3.4 3.4l15.2 15.2M3.4 3.4l16.8 7M3.4 3.4l7 16.8"/>'
                      '<path d="M9.4 3.4c-.2 1.8-.6 3-1.5 4-.9.9-2.2 1.4-4.5 1.8M15.4 3.4c-.3 3.3-1.2 5.7-3.2 8-2 2-4.7 3-8.8 3.6'
                      'M20.6 4.6c-.4 4.8-1.8 8.2-4.6 11.2-2.8 2.8-6.4 4.2-11.4 4.8" stroke-width="1.3"/>'
                      '<circle S_ cx="16.4" cy="17.4" r="1.5"/><path d="M16.4 15.9v-2" stroke-width="1.1"/>'),
}


def _svg(sid: str) -> bytes:
    import re

    colour, body = GLYPHS[sid]
    dark = SHADES[colour][2]
    t, s_ = f'fill="#ffffff" stroke="{dark}" stroke-width="1.3"', f'fill="{dark}" stroke="none"'

    def part(match: re.Match) -> str:  # a part's own stroke width wins over the body's
        tag = match.group(0)
        return tag.replace("T_", re.sub(r' stroke-width="[^"]*"', "", t) if "stroke-width" in tag else t)

    body = re.sub(r"<[^>]*T_[^>]*>", part, body).replace("S_", s_)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><g fill="none" stroke="{dark}" '
            f'stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">{body}</g></svg>').encode()


def icon(sid: str):
    """Its small picture (the extension's list, the badge on stream, the speaker of a sound): the voice icons' tile."""
    def how(p):
        from PySide6.QtCore import QByteArray, QRectF
        from PySide6.QtGui import QColor, QLinearGradient, QPainterPath, QPen
        from PySide6.QtSvg import QSvgRenderer

        light, middle, dark = SHADES[GLYPHS[sid][0]]
        box = QPainterPath()
        box.addRoundedRect(QRectF(5, 5, 182, 182), 55, 55)
        fill = QLinearGradient(0, 5, 0, 187)
        fill.setColorAt(0.0, QColor(light))
        fill.setColorAt(1.0, QColor(middle))
        p.setPen(QPen(QColor(dark), 6))
        p.setBrush(fill)
        p.drawPath(box)
        shine = QPainterPath()  # the light line inside the top
        shine.moveTo(40, 12)
        shine.lineTo(152, 12)
        p.setPen(QPen(QColor(255, 255, 255, 128), 5))
        p.drawPath(shine)
        QSvgRenderer(QByteArray(_svg(sid))).render(p, QRectF(26, 26, 140, 140))

    return _paint(f"icon:{sid}", 192, 192, how)


NAMES = {s[0]: s[1] for s in ALL}


# Sound -----------------------------------------------------------------------------------------------------------

CUES = {"alarm": ((0.0, "alarm"),), "doorbell": ((0.1, "doorbell"),), "knock": ((0.1, "knock"), (1.1, "knock")),
        "mosquito": ((0.0, "mosquito"),), "squeak": ((0.1, "squeak"),), "phone": ((0.0, "phone"), (2.2, "phone")),
        "scratch": ((0.05, "scratch"),), "siren": ((0.0, "siren"),),
        "quake": ((0.0, "quake"), (2.6, "quake")), "flip": ((0.0, "whoop"),), "blurry": ((0.0, "woozy"),),
        "barrage": ((0.0, "whoop"),),  # then each thing makes its own sound as it lands
        "ink": ((0.0, "splat"), (0.32, "splat"), (0.64, "splat"), (0.96, "splat")),
        "tar": ((0.0, "splat"),), "gum": ((0.0, "splat"),), "web": ((0.0, "twang"),)}
PEAKS = {"mosquito": 0.75, "quake": 0.85, "woozy": 0.6, "twang": 0.7}


def spread(name: str, mono: np.ndarray, rate: int) -> np.ndarray | None:
    """(user 2026-12-26 "Fly sound should play in separate headphones to give it that annoying dynamic experience")
    A sound that moves between the ears, as two columns (left, right); None for the ones that stay in the middle.
    The Mosquito wanders from ear to ear, never the same way twice in a row, and comes right up to each one: louder
    in the near ear, and reaching the far ear a moment later, as a real one going round a head does."""
    if name != "mosquito":
        return None
    n = len(mono)
    t = np.arange(n, dtype=np.float32) / rate
    side = np.sin(2 * np.pi * 0.36 * t + 0.6) * 0.75 + np.sin(2 * np.pi * 0.83 * t) * 0.25  # -1 left .. 1 right
    side = np.clip(side * 1.25, -1.0, 1.0)
    angle = (side + 1.0) * (np.pi / 4)
    near = 0.55 + 0.45 * np.abs(side) ** 1.5  # at an ear it is right there; passing the middle it is further off
    left, right = np.cos(angle) * near, np.sin(angle) * near
    late = int(rate * 0.0006)  # the far ear hears it this much later
    delayed = np.concatenate((np.zeros(late, np.float32), mono[:n - late]))
    out = np.empty((n, 2), np.float32)
    out[:, 0] = np.where(side > 0, delayed, mono) * left
    out[:, 1] = np.where(side < 0, delayed, mono) * right
    return out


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
    elif name == "mosquito":  # a thin whine, never quite steady (spread() moves it from ear to ear)
        t = tt(5.8)
        f = 610.0 + 45.0 * np.sin(2 * np.pi * 0.7 * t) + 22.0 * np.sin(2 * np.pi * 5.1 * t)
        whine = tone(f, t) * 0.6 + tone(f * 2.0, t) * 0.3 + tone(f * 3.0, t) * 0.15
        mono = whine * (0.8 + 0.2 * np.sin(2 * np.pi * 160 * t)) * ends(t, 5.8, 0.3, 0.6)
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
