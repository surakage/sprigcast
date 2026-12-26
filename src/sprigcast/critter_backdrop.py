"""The place behind a critter battle, which follows the season and the time of day (user 2026-12-26: "also make the
background follow the season and time of day"; "is it possible to add life to these or 3D render it while still
keeping it lightweight?").

The streamer's own clock and date pick it: winter, spring, summer or fall (the same months as Pond Cast, flipped
south of the equator) and dawn, day, dusk or night. Each look is a sky, a far range of hills, a near ridge with a
few trees, the ground and two soft spots where the critters stand. Winter has snow, spring blossom, summer long
grass and fall red leaves; the sun climbs and sets, the moon and stars come out at night.

The field itself is rendered ahead of time in Blender from Poly Haven's CC0 trees, grass and skies
(tools/critter_art/battle_scenes.py, one small webp per look in store/assets/battle_fields); if a picture is missing it
is painted here with plain QPainter shapes instead. It is one still picture: picture() makes it once and keeps it, and
its key only changes when the season, the time of day or the size does, so a game hands it to the engine as a piece
that is never redrawn between turns.

life() is what moves on top: snow in winter, petals in spring, motes of light by day in summer, red and gold leaves in
fall, fireflies on spring and summer nights. A few dozen tiny pictures (life_pieces() gives them as engine pieces,
each kind and size painted once), so it costs next to nothing.
"""
from __future__ import annotations

import datetime as _dt
import math
import random
from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter, QPainterPath, QRadialGradient

SEASONS = ("winter", "spring", "summer", "fall")
TIMES = ("dawn", "day", "dusk", "night")
# The hour each time of day starts (the streamer's own clock): dawn 5-8, day 8-17, dusk 17-20, night 20-5
STARTS = (("dawn", 5), ("day", 8), ("dusk", 17), ("night", 20))
HORIZON, GROUND = 0.58, 0.75  # where the far hills meet the ground, and the line the critters stand on
STANDS = (0.276, 0.724)  # left and right critter, as a share of the width (the battle overlay's layout)
FIELDS = Path(__file__).resolve().parent / "store" / "assets" / "battle_fields"  # <season>-<time>.webp
KEEP = 8  # pictures kept (two sizes of each of the last few looks is plenty)

# Sky top, sky low, sun or moon, light on the land (multiplied in), stars shown
SKIES = {
    "dawn": ("#6d7fb8", "#f7c6a3", "#ffe3a8", (255, 214, 190), 0.25),
    "day": ("#8fcbe8", "#e4f3f2", "#fff6d8", (255, 255, 255), 0.0),
    "dusk": ("#4a4c8f", "#f39a72", "#ffb36b", (236, 178, 170), 0.15),
    "night": ("#0d1430", "#2c3866", "#eef0ff", (120, 132, 190), 1.0),
}
# Far hills, near ridge, ground top, ground bottom, tree leaves, tree trunk, the season's bits (snow, petals...)
LANDS = {
    "winter": ("#c9d6e3", "#a9bccd", "#f1f5fa", "#d4dfea", "#5d7f72", "#6b5446", "#ffffff"),
    "spring": ("#a8d4a6", "#86c27f", "#a5d98a", "#78b866", "#6fbf5e", "#7a5a40", "#ffc2dc"),
    "summer": ("#9cc98c", "#6fae62", "#8cc96a", "#5f9e4c", "#3f8f45", "#6e4f36", "#fff2a0"),
    "fall": ("#d6b48a", "#c58c5a", "#c9b06a", "#a38a4c", "#d9692e", "#5e4331", "#e8743a"),
}


def season_of(month: int, south: bool = False) -> str:
    """Winter Dec-Feb, spring Mar-May, summer Jun-Aug, fall Sep-Nov (flipped south of the equator)."""
    season = SEASONS[(month % 12) // 3]
    return SEASONS[(SEASONS.index(season) + 2) % 4] if south else season


def time_of_day(hour: int) -> str:
    """Dawn 5-8, day 8-17, dusk 17-20, night 20-5, by the streamer's own clock."""
    now = "night"
    for name, start in STARTS:
        if hour >= start:
            now = name
    return now


def when(now: _dt.datetime | None = None, south: bool = False) -> tuple[str, str]:
    """(season, time of day) for now on this computer's clock, or for a given time."""
    now = now or _dt.datetime.now()
    return season_of(now.month, south), time_of_day(now.hour)


def key(width: int, height: int, look: tuple[str, str]) -> str:
    """A name for the picture that only changes when the season, the time of day or the size changes."""
    return f"critter-backdrop:{look[0]}:{look[1]}:{int(width)}x{int(height)}"


def picture(width: int, height: int, look: tuple[str, str] | None = None) -> tuple[str, QImage]:
    """(key, picture) of the backdrop at this size, for now or for a given (season, time of day)."""
    look = _checked(look or when())
    w, h = max(1, int(width)), max(1, int(height))
    return key(w, h, look), _rendered(w, h, *look) or _painted(w, h, *look)


def draw(p: QPainter, rect: QRectF, look: tuple[str, str] | None = None) -> None:
    """Draw the backdrop into rect (the kept picture, so this is one copy, not a repaint)."""
    _, image = picture(round(rect.width()), round(rect.height()), look)
    p.drawImage(rect, image)


def _checked(look: tuple[str, str]) -> tuple[str, str]:
    season, part = look
    return (season if season in SEASONS else "summer", part if part in TIMES else "day")


def _mix(color: str, light: tuple[int, int, int], alpha: int = 255) -> QColor:
    c = QColor(color)
    return QColor(c.red() * light[0] // 255, c.green() * light[1] // 255, c.blue() * light[2] // 255, alpha)


def _hills(w: float, h: float, top: float, bumps: int, height: float, rng: random.Random) -> QPainterPath:
    path = QPainterPath(QPointF(0, h))
    path.lineTo(0, top)
    step = w / bumps
    for i in range(bumps):
        x0 = i * step
        peak = top - height * (0.55 + 0.45 * rng.random())
        path.quadTo(QPointF(x0 + step / 2, peak), QPointF(x0 + step, top + height * 0.1 * (rng.random() - 0.5)))
    path.lineTo(w, h)
    path.closeSubpath()
    return path


def _tree(p: QPainter, x: float, base: float, size: float, season: str, light, rng: random.Random) -> None:
    land = LANDS[season]
    p.setBrush(_mix(land[5], light))
    p.drawRect(QRectF(x - size * 0.06, base - size * 0.45, size * 0.12, size * 0.45))
    leaves = _mix(land[4], light)
    if season == "winter":  # a dark fir with snow on it
        for k, (dy, half) in enumerate(((0.95, 0.22), (0.72, 0.3), (0.5, 0.38))):
            tri = QPainterPath(QPointF(x, base - size * (dy + 0.25)))
            tri.lineTo(x - size * half, base - size * dy * 0.62)
            tri.lineTo(x + size * half, base - size * dy * 0.62)
            tri.closeSubpath()
            p.setBrush(leaves)
            p.drawPath(tri)
            p.setBrush(_mix(land[6], light, 230))
            p.drawEllipse(QPointF(x, base - size * (dy + 0.12)), size * half * 0.45, size * 0.05)
        return
    for dx, dy, r in ((0, 0.72, 0.34), (-0.2, 0.58, 0.26), (0.2, 0.6, 0.27)):
        p.setBrush(leaves)
        p.drawEllipse(QPointF(x + size * dx, base - size * dy), size * r, size * r * 0.9)
    bits = 7 if season in ("spring", "fall") else 0
    p.setBrush(_mix(land[6], light))
    for _ in range(bits):
        p.drawEllipse(QPointF(x + size * (rng.random() - 0.5) * 0.6, base - size * (0.5 + rng.random() * 0.45)),
                      size * 0.035, size * 0.035)


@lru_cache(maxsize=KEEP)
def _rendered(w: int, h: int, season: str, part: str) -> QImage | None:
    """The Blender field for this look at this size, or None when its picture isn't there."""
    image = QImage(str(FIELDS / f"{season}-{part}.webp"))
    if image.isNull():
        return None
    image = image.scaled(w, h, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
    return image.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)


@lru_cache(maxsize=KEEP)
def _painted(w: int, h: int, season: str, part: str) -> QImage:
    rng = random.Random(f"{season}:{part}")
    sky_top, sky_low, orb, light, stars = SKIES[part]
    land = LANDS[season]
    image = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(0)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    horizon, ground = h * HORIZON, h * GROUND

    sky = QLinearGradient(0, 0, 0, horizon)
    sky.setColorAt(0, QColor(sky_top))
    sky.setColorAt(1, QColor(sky_low))
    p.fillRect(QRectF(0, 0, w, horizon + 2), sky)

    if stars:
        for _ in range(int(60 * stars)):
            r = h * (0.002 + 0.003 * rng.random())
            p.setBrush(QColor(255, 255, 255, int(120 + 120 * rng.random() * stars)))
            p.drawEllipse(QPointF(w * rng.random(), horizon * 0.85 * rng.random()), r, r)
    # The sun low on the left at dawn, high at day, low on the right at dusk; the moon high at night
    ox, oy, size = {"dawn": (0.16, 0.72, 0.075), "day": (0.8, 0.2, 0.065), "dusk": (0.84, 0.74, 0.085),
                    "night": (0.78, 0.2, 0.05)}[part]
    centre, r = QPointF(w * ox, horizon * oy), h * size
    glow = QRadialGradient(centre, r * 3.2)
    halo = QColor(orb)
    halo.setAlpha(110 if part != "night" else 60)
    glow.setColorAt(0, halo)
    halo.setAlpha(0)
    glow.setColorAt(1, halo)
    p.setBrush(glow)
    p.drawEllipse(centre, r * 3.2, r * 3.2)
    p.setBrush(QColor(orb))
    p.drawEllipse(centre, r, r)
    if part == "night":  # a crescent: the sky takes a bite out of the moon
        p.setBrush(QColor(sky_top))
        p.drawEllipse(QPointF(centre.x() + r * 0.45, centre.y() - r * 0.2), r * 0.85, r * 0.85)

    p.setBrush(_mix(land[0], light))
    p.drawPath(_hills(w, h, horizon, 4, h * 0.14, rng))
    p.setBrush(_mix(land[1], light))
    p.drawPath(_hills(w, h, horizon + h * 0.045, 6, h * 0.08, rng))
    for x in sorted(rng.random() for _ in range(5)):
        if abs(x - 0.5) > 0.12:  # keep the middle clear, the moves fly through it
            _tree(p, w * x, horizon + h * 0.06, h * (0.22 + 0.08 * rng.random()), season, light, rng)

    field = QLinearGradient(0, horizon, 0, h)
    field.setColorAt(0, _mix(land[2], light))
    field.setColorAt(1, _mix(land[3], light))
    p.setBrush(field)
    p.drawRect(QRectF(0, horizon + h * 0.055, w, h))
    # Grass tufts, snow drifts, petals or fallen leaves on the ground
    for _ in range(46):
        x, y = w * rng.random(), horizon + h * 0.07 + (h - horizon) * rng.random() * 0.9
        if season == "winter":
            p.setBrush(_mix("#ffffff", light, 200))
            p.drawEllipse(QPointF(x, y), h * 0.03, h * 0.008)
        elif season == "summer":
            p.setBrush(_mix(land[4], light, 170))
            p.drawEllipse(QPointF(x, y), h * 0.006, h * 0.02)
        else:
            p.setBrush(_mix(land[6], light, 220))
            p.drawEllipse(QPointF(x, y), h * 0.008, h * 0.005)
    for share in STANDS:  # where the critters stand
        p.setBrush(QColor(20, 40, 30, 70 if part != "night" else 110))
        p.drawEllipse(QPointF(w * share, ground + h * 0.005), w * 0.096, h * 0.044)
    if part == "night":  # a soft blue over everything
        p.fillRect(QRectF(0, 0, w, h), QColor(20, 30, 80, 50))
    p.end()
    return image


# What moves on top ------------------------------------------------------------------------------------------------
# kind, how many, falls (share of the height a second; below 0 rises), sway (share of the width), its colours
LIFE = {
    "snow": (80, 0.09, 0.012, ("#ffffff", "#e8f2ff")),
    "petal": (22, 0.06, 0.03, ("#ffc2dc", "#ff9ec7", "#ffe1ee")),
    "mote": (16, -0.018, 0.02, ("#fff4c2", "#ffe9a0")),
    "leaf": (18, 0.07, 0.035, ("#e8743a", "#d9692e", "#f2b13c", "#b8452a")),
    "firefly": (16, -0.008, 0.03, ("#f4ff9a",)),
}
TURNS = 8  # a petal or leaf is drawn turned to one of this many angles
GLOWS = 4  # a firefly is drawn at one of this many brightnesses
LIFE_FPS = 15  # how often a game needs to move them (smooth enough for things drifting slowly)


def life_kind(look: tuple[str, str] | None = None) -> str:
    """What moves on top of this look: "snow", "petal", "mote", "leaf", "firefly" or "" for nothing."""
    season, part = _checked(look or when())
    if season == "winter":
        return "snow"
    if season == "fall":
        return "leaf"
    if part == "night":
        return "firefly"
    return "petal" if season == "spring" else "mote"


def life_pieces(width: int, height: int, look: tuple[str, str] | None = None,
                t: float = 0.0) -> list[tuple[str, QImage, float, float]]:
    """The moving bits at time t (seconds): (key, picture, x, y) for each, top left corner, in the backdrop's dots.
    Each kind, size and angle is painted once and kept, so a game hands these to the engine as small pieces."""
    look = _checked(look or when())
    kind = life_kind(look)
    if not kind:
        return []
    count, fall, sway, colours = LIFE[kind]
    night = look[1] == "night"
    rng = random.Random(f"life:{look[0]}:{look[1]}")
    out = []
    for i in range(count):
        x0, y0, speed, phase = rng.random(), rng.random(), 0.6 + 0.8 * rng.random(), rng.random() * math.tau
        size = 0 if rng.random() < 0.5 else 1 if rng.random() < 0.7 else 2
        colour = colours[i % len(colours)]
        span = 1.1 if kind != "firefly" else 0.42  # fireflies stay low, over the grass
        top = -0.05 if kind != "firefly" else GROUND - 0.36
        y = top + ((y0 + fall * speed * t) % 1.0) * span
        x = (x0 + sway * math.sin(phase + t * (0.6 + 0.5 * speed))) % 1.0
        turn = int((phase + t * speed * 1.7) / math.tau * TURNS) % TURNS if kind in ("petal", "leaf") else 0
        glow = int((math.sin(phase + t * 2.2 * speed) * 0.5 + 0.5) * (GLOWS - 0.01)) if kind == "firefly" else 0
        name, image = _bit(kind, size, colour, turn, glow, night, max(1, int(height)))
        out.append((name, image, x * width - image.width() / 2, y * height - image.height() / 2))
    return out


def life(p: QPainter, rect: QRectF, look: tuple[str, str] | None = None, t: float = 0.0) -> None:
    """Draw the moving bits at time t over a backdrop drawn in rect."""
    for _name, image, x, y in life_pieces(round(rect.width()), round(rect.height()), look, t):
        p.drawImage(QPointF(rect.x() + x, rect.y() + y), image)


@lru_cache(maxsize=96)
def _bit(kind: str, size: int, colour: str, turn: int, glow: int, night: bool, h: int) -> tuple[str, QImage]:
    r = h * (0.004, 0.0065, 0.009)[size] * (3.2 if kind in ("petal", "leaf") else 1.5 if kind == "snow" else 1.0)
    edge = math.ceil(r * (4 if kind == "firefly" else 1.6)) * 2 + 2
    image = QImage(edge, edge, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(0)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    p.translate(edge / 2, edge / 2)
    c = QColor(colour)
    if night and kind != "firefly":
        c = QColor(c.red() * 150 // 255, c.green() * 160 // 255, c.blue() * 210 // 255)
    if kind in ("snow", "mote"):
        soft = QRadialGradient(QPointF(0, 0), r * 1.5)
        soft.setColorAt(0, QColor(c.red(), c.green(), c.blue(), 240 if kind == "snow" else 200))
        soft.setColorAt(0.55, QColor(c.red(), c.green(), c.blue(), 170 if kind == "snow" else 90))
        soft.setColorAt(1, QColor(c.red(), c.green(), c.blue(), 0))
        p.setBrush(soft)
        p.drawEllipse(QPointF(0, 0), r * 1.5, r * 1.5)
    elif kind == "firefly":
        k = (0.25, 0.5, 0.75, 1.0)[glow]
        halo = QRadialGradient(QPointF(0, 0), r * 4)
        halo.setColorAt(0, QColor(c.red(), c.green(), c.blue(), int(150 * k)))
        halo.setColorAt(1, QColor(c.red(), c.green(), c.blue(), 0))
        p.setBrush(halo)
        p.drawEllipse(QPointF(0, 0), r * 4, r * 4)
        p.setBrush(QColor(255, 255, 230, int(120 + 135 * k)))
        p.drawEllipse(QPointF(0, 0), r * 0.8, r * 0.8)
    else:  # a petal or a leaf, turned, with a lighter middle
        p.rotate(turn * 360 / TURNS)
        shape = QPainterPath(QPointF(-r, 0))
        bulge = 0.55 if kind == "petal" else 0.42
        shape.cubicTo(QPointF(-r * 0.4, -r * bulge * 1.6), QPointF(r * 0.5, -r * bulge * 1.3), QPointF(r, 0))
        shape.cubicTo(QPointF(r * 0.5, r * bulge * 1.3), QPointF(-r * 0.4, r * bulge * 1.6), QPointF(-r, 0))
        p.setBrush(c)
        p.drawPath(shape)
        p.setBrush(QColor(255, 255, 255, 60))
        p.drawEllipse(QPointF(-r * 0.15, -r * 0.12), r * 0.45, r * 0.18)
        if kind == "leaf":
            p.setPen(QColor(c.darker(150)))
            p.drawLine(QPointF(-r * 0.9, 0), QPointF(r * 0.85, 0))
    p.end()
    return f"critter-life:{kind}:{size}:{c.name()}:{turn}:{glow}:{h}", image
