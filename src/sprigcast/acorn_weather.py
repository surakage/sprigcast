"""Acorn Toss's screen shows: weather and parties that take over the whole screen (user 2026-12-24 "also throw
animations like rain, thunderstorm, fireworks that explode all over the screen in different colors, blizzard, etc").

    Rain Shower      rain pours down the whole screen, splashing along the bottom
    Thunderstorm     the sky darkens, heavy rain, and lightning strikes down to the spot the viewer tapped
    Fireworks        rockets go up and burst all over the screen in many colours (the first one at the spot)
    Blizzard         snow blows across and frost creeps in from the edges
    Autumn Gust      a gust blows leaves tumbling across the screen
    Confetti Party   two confetti cannons go off from the bottom corners
    Meteor Shower    the sky goes to night and shooting stars streak across
    Bubble Bath      bubbles float up from the bottom and pop
    Fog Bank         thick fog rolls in, a foghorn sounds, and it clears

Light on the computer: rain and snow are a few big tiles that slide (not hundreds of drops), every picture is painted
once and kept, where everything is comes from the clock alone (nothing is stepped or remembered), and nothing runs
while no show is on. Easy on the eyes: lightning is a soft glow that fades over half a second, at most three times in
a whole storm, and fireworks light up only their own patch of the sky, never the whole screen.

Every sound is made here from nothing (no recordings). acorn_specials plays them, like the scares and memes.
"""

from __future__ import annotations

import math
import random
from typing import Any

import numpy as np

# id, name, star critter ("" none), seconds, Bits it starts at, what it does (the settings' tips): as SPECIALS
SHOWS = (
    ("rain", "Rain Shower", "", 8.0, 50, "Rain pours down the whole screen"),
    ("storm", "Thunderstorm", "", 9.0, 100, "Dark clouds, heavy rain, and lightning strikes the spot"),
    ("fireworks", "Fireworks", "", 9.5, 100, "Fireworks burst all over the screen in many colours"),
    ("blizzard", "Blizzard", "", 9.0, 100, "Snow blows across and frost creeps in from the edges"),
    ("gust", "Autumn Gust", "", 7.0, 50, "A gust blows leaves tumbling across the screen"),
    ("confetti", "Confetti Party", "", 7.0, 50, "Confetti cannons go off from both corners"),
    ("meteors", "Meteor Shower", "", 8.0, 100, "Night falls and shooting stars streak across"),
    ("bubbles", "Bubble Bath", "", 8.0, 50, "Bubbles float up the screen and pop"),
    ("fog", "Fog Bank", "", 8.0, 50, "Thick fog rolls in, then clears"),
)
GROUP = {s[0]: "show" for s in SHOWS}
TILE = 512  # the side of a rain or snow tile, painted for a 720-line screen
STRIKES = (1.7, 4.3, 6.7)  # when lightning strikes in a Thunderstorm (soft, well apart: easy on the eyes)
FLASH_MOST = 80  # the most a strike lights the whole screen, of 255
# when each firework bursts; its rocket leaves the ground ROCKET_S before
BURSTS = (0.9, 1.6, 2.1, 2.2, 2.9, 3.4, 3.9, 4.0, 4.6, 5.1, 5.6, 5.7, 6.3, 6.8, 7.2, 7.3, 7.4)
ROCKET_S = 0.7
SPARKS = 34
COLOURS = ("#ff5a6e", "#ffb23e", "#ffe45c", "#6fe36a", "#4fd6e8", "#6a8cff", "#c77dff", "#ff7ad1", "#f4f1e8")
PARTY = ("#ff5a6e", "#ffb23e", "#ffe45c", "#6fe36a", "#4fd6e8", "#c77dff")
_PAINTED: dict[str, Any] = {}


def _base():
    from sprigcast import acorn_specials

    return acorn_specials


def _ease(t: float) -> float:
    t = min(1.0, max(0.0, t))
    return t * t * (3 - 2 * t)


def _env(sp, t: float, rise: float = 0.7, tail: float = 0.9) -> float:
    """How much of the show is there: it comes in over `rise` seconds and leaves over `tail`."""
    return max(0.0, min(1.0, t / rise, (sp.seconds - t) / tail))


def _tiled(d, key: str, image, w: int, h: int, ox: float, oy: float, side: float, opacity: float) -> None:
    """A tile laid over the whole screen, slid by (ox, oy): a whole sky of rain or snow in a dozen pictures."""
    if opacity <= 0.01:
        return
    d.save()
    d.opacity(opacity)
    y = oy % side - side
    while y < h:
        x = ox % side - side
        while x < w:
            d.image(key, image, x, y, side, side)
            x += side
        y += side
    d.restore()


def _at(d, key: str, image, cx: float, cy: float, width: float, turn: float = 0.0, opacity: float = 1.0,
        sx: float = 1.0, sy: float = 1.0) -> None:
    """A painted picture centred on (cx, cy), `width` pixels wide."""
    if opacity <= 0.01 or width < 1:
        return
    high = width * image.height() / max(1, image.width())
    d.save()
    d.translate(cx, cy)
    if turn:
        d.rotate(turn)
    if sx != 1.0 or sy != 1.0:
        d.scale(sx, sy)
    d.opacity(opacity)
    d.image(key, image, -width / 2, -high / 2, width, high)
    d.restore()


# The shows -------------------------------------------------------------------------------------------------------

def _rainfall(d, t: float, w: int, h: int, much: float, heavy: bool) -> None:
    k = h / 720
    side = TILE * k
    lean = -0.21  # the rain's slant: sideways for each pixel down
    layers = ((1500, 1.0, 0.75), (1150, 0.72, 0.5)) + (((1900, 1.3, 0.6),) if heavy else ())
    for n, (speed, scale, strength) in enumerate(layers):
        fall = t * speed * k
        _tiled(d, f"show:rain:{n % 2}", _rain(n % 2), w, h, fall * lean + n * 137, fall, side * scale,
               much * strength)


def _splashes(d, sp, t: float, w: int, h: int, much: float, count: int) -> None:
    rnd = random.Random(sp.seed)
    for n in range(count):
        x, every, shift = rnd.uniform(0, w), rnd.uniform(0.35, 0.6), rnd.uniform(0, 1)
        y = h - rnd.uniform(0.0, 0.07) * h
        age = ((t + shift) % every) / every
        if age < 0.6:
            a = age / 0.6
            _at(d, "show:splash", _splash(), x, y, (0.012 + 0.03 * a) * h, opacity=much * (1 - a) * 0.8)


def rain(d, sp, t: float, w: int, h: int) -> None:
    much = _env(sp, t, 1.2, 1.2)
    d.fill((30, 44, 66, int(46 * much)), 0, 0, w, h)
    _rainfall(d, t, w, h, much, False)
    _splashes(d, sp, t, w, h, much, 16)


def storm(d, sp, t: float, w: int, h: int) -> None:
    much = _env(sp, t, 1.0, 1.2)
    d.fill((14, 18, 34, int(120 * much)), 0, 0, w, h)
    glow = 0.0
    for n, at in enumerate(STRIKES):
        age = t - at
        if not 0 <= age < 0.75:
            continue
        light = min(1.0, age / 0.07) * max(0.0, 1 - age / 0.75) ** 1.5  # up in a blink of soft light, slowly away
        glow = max(glow, light)
        x = (sp.x if n == 0 else random.Random(sp.seed + n).uniform(0.12, 0.88)) * w
        foot = max(0.62 * h, sp.y * h) if n == 0 else random.Random(sp.seed - n).uniform(0.65, 0.95) * h
        image = _bolt((sp.seed + n) % 3)
        d.save()
        d.opacity(min(1.0, light * 1.5) * much)
        wide = foot * image.width() / image.height()
        d.image(f"show:bolt:{(sp.seed + n) % 3}", image, x - wide / 2, 0, wide, foot)
        d.restore()
    if glow > 0:
        d.fill((214, 226, 255, int(FLASH_MOST * glow * much)), 0, 0, w, h)
    _rainfall(d, t, w, h, much, True)
    cloud = _clouds()
    high = 0.3 * h
    wide = high * cloud.width() / cloud.height()
    d.save()
    d.opacity(much)
    x = -((t * 0.03 * w) % wide)
    while x < w:
        d.image("show:clouds", cloud, x, -0.04 * h, wide, high)
        x += wide
    d.restore()
    _splashes(d, sp, t, w, h, much, 22)


def fireworks(d, sp, t: float, w: int, h: int) -> None:
    d.fill((6, 8, 26, int(105 * _env(sp, t, 0.8, 1.2))), 0, 0, w, h)
    rnd = random.Random(sp.seed)
    for n, at in enumerate(BURSTS):
        cx, cy = (sp.x * w, min(0.7 * h, sp.y * h)) if n == 0 else (rnd.uniform(0.1, 0.9) * w, rnd.uniform(0.12, 0.6) * h)
        colour = rnd.randrange(len(COLOURS) - 1)
        second = rnd.randrange(len(COLOURS))
        reach = rnd.uniform(0.22, 0.4) * h
        spin = rnd.uniform(0, math.tau)
        ring = rnd.random() < 0.6
        from_x = cx + rnd.uniform(-0.08, 0.08) * w
        age = t - at
        if -ROCKET_S <= age < 0:  # the rocket on its way up, with a short tail
            for back in range(4):
                e = 1 - (-age + back * 0.035) / ROCKET_S
                if e <= 0:
                    continue
                up = 1 - (1 - e) ** 2
                _at(d, "show:spark:8", _spark(8), from_x + (cx - from_x) * e + math.sin(e * 22) * 3, h + (cy - h) * up,
                    0.04 * h * (1 - back * 0.2), opacity=0.9 - back * 0.22)
            continue
        if not 0 <= age < 2.2:
            continue
        fade = max(0.0, 1 - age / 2.2)
        out = 1 - math.exp(-3.4 * age)
        drop = 0.09 * h * age * age
        if age < 0.45:  # the burst lights up its own patch of sky, softly
            _at(d, f"show:spark:{colour}", _spark(colour), cx, cy, reach * 2.2 * (0.5 + age), opacity=0.5 * (1 - age / 0.45))
        for k in range(SPARKS):  # each spark a streak of light flying out, drooping as it dies
            ang = spin + math.tau * k / SPARKS
            inner = ring and not k % 2
            far = reach * out * (0.6 if inner else 1.0) * (0.9 + 0.1 * math.sin(k * 5.3))
            hue = second if inner else colour
            twinkle = 0.7 + 0.3 * math.sin(age * 11 + k * 2.4) if age > 0.9 else 1.0
            x, y = cx + math.cos(ang) * far, cy + math.sin(ang) * far + drop
            vx, vy = math.cos(ang) * reach * 3.4 * (1 - out), math.sin(ang) * reach * 3.4 * (1 - out) + 0.18 * h * age
            long = max(0.07 * h, math.hypot(vx, vy) * 0.3)
            _at(d, f"show:ray:{hue}", _ray(hue), x - vx / max(1.0, math.hypot(vx, vy)) * long * 0.42,
                y - vy / max(1.0, math.hypot(vx, vy)) * long * 0.42, long, turn=math.degrees(math.atan2(vy, vx)),
                opacity=fade ** 0.4 * twinkle, sy=1.25)
        if age < 0.9:  # its bright heart
            _at(d, "show:spark:8", _spark(8), cx, cy + drop, reach * 0.5 * (1 - age / 0.9), opacity=1 - age / 0.9)


def blizzard(d, sp, t: float, w: int, h: int) -> None:
    much = _env(sp, t, 1.4, 1.4)
    d.fill((226, 236, 248, int(58 * much)), 0, 0, w, h)
    k = h / 720
    side = TILE * k
    gust = 1 + 0.35 * math.sin(t * 1.3)
    for n, (across, down, scale, strength) in enumerate(((620, 250, 1.5, 0.95), (430, 190, 1.0, 0.85), (300, 130, 0.62, 0.7))):
        sway = math.sin(t * 2.1 + n * 1.9) * 26 * k
        _tiled(d, f"show:snow:{n % 2}", _snow(n % 2), w, h, (t * across * gust + n * 211) * k, t * down * k + sway,
               side * scale, much * strength)
    frost = _ease((t - 1.0) / 3.5) * much
    if frost > 0.01:
        d.save()
        d.opacity(frost)
        d.image("show:frost", _frost(), 0, 0, w, h)
        d.restore()


def gust(d, sp, t: float, w: int, h: int) -> None:
    rnd = random.Random(sp.seed)
    for n in range(9):  # the wind itself: a few pale streaks
        start, y, long = rnd.uniform(0, sp.seconds - 1.6), rnd.uniform(0.08, 0.92) * h, rnd.uniform(0.22, 0.4) * w
        age = t - start
        if 0 <= age < 1.1:
            _at(d, "show:streak", _streak(), -long + (w + 2 * long) * (age / 1.1) ** 0.9, y + math.sin(age * 5 + n) * 14,
                long, opacity=0.5 * math.sin(math.pi * age / 1.1))
    for n in range(64):
        start = rnd.uniform(0, sp.seconds - 2.6)
        y0, speed, size = rnd.uniform(-0.1, 0.95) * h, rnd.uniform(0.5, 0.85) * w, rnd.uniform(0.08, 0.15) * h
        wave, spin, kind = rnd.uniform(2, 5), rnd.uniform(-420, 420), rnd.randrange(4)
        age = t - start
        if age < 0:
            continue
        x = -size + speed * age * (1 + 0.25 * math.sin(age * 2 + n))
        if x > w + size:
            continue
        y = y0 + math.sin(age * wave + n) * 0.06 * h + age * 0.05 * h
        _at(d, f"show:leaf:{kind}", _leaf(kind), x, y, size, turn=spin * age + n * 40, sy=math.cos(age * 6 + n) * 0.7 + 0.3)


def confetti(d, sp, t: float, w: int, h: int) -> None:
    rnd = random.Random(sp.seed)
    fade = min(1.0, (sp.seconds - t) / 0.8)
    for n in range(150):
        left = n % 2 == 0
        start = rnd.choice((0.15, 0.15, 0.15, 1.5, 1.5, 2.8))
        ang = math.radians(rnd.uniform(48, 84))
        speed = rnd.uniform(1.1, 2.5) * h
        colour, size, spin, flip = rnd.randrange(len(PARTY)), rnd.uniform(0.024, 0.042) * h, rnd.uniform(-500, 500), rnd.uniform(5, 11)
        age = t - start
        if age < 0:
            continue
        slow = (1 - math.exp(-1.6 * age)) / 1.6  # the air slows it, then it flutters down
        x = (0.0 if left else w) + (1 if left else -1) * math.cos(ang) * speed * slow * (w / h) * 0.62 \
            + math.sin(age * 3 + n) * 0.012 * w
        y = h - math.sin(ang) * speed * slow + 0.16 * h * age * age * min(1.0, age) * 0.5 + 0.09 * h * age
        if y > h + size or y < -0.2 * h:
            continue
        _at(d, f"show:paper:{colour}", _paper(colour), x, y, size, turn=spin * age + n * 31, opacity=fade,
            sy=math.cos(age * flip + n))


def meteors(d, sp, t: float, w: int, h: int) -> None:
    much = _env(sp, t, 1.2, 1.4)
    d.fill((8, 10, 34, int(140 * much)), 0, 0, w, h)
    k = h / 720
    side = TILE * k * 1.3
    _tiled(d, "show:stars", _stars(), w, h, 0, 0, side, much * 0.8)  # the sky stands still;
    _tiled(d, "show:stars", _stars(), w, h, side * 0.37, side * 0.53, side,  # a second lot of stars twinkles slowly
           much * (0.35 + 0.3 * math.sin(t * 1.6)))
    rnd = random.Random(sp.seed)
    image = _meteor()
    count = 13
    for n in range(count):  # one after another, evenly through the show, each on its own steady path
        start = 0.7 + (sp.seconds - 3.2) * (n + rnd.uniform(-0.3, 0.3)) / (count - 1)
        x0, y0 = rnd.uniform(0.3, 1.15) * w, rnd.uniform(-0.1, 0.35) * h
        long, lasts, slope, far = rnd.uniform(0.34, 0.6) * h, rnd.uniform(1.1, 1.7), rnd.uniform(22, 34), rnd.uniform(0.7, 1.0) * h
        if n == 0:  # the first comes down through the spot the viewer tapped
            ang = math.radians(180 - slope)
            x0, y0 = sp.x * w - math.cos(ang) * far * 0.5, sp.y * h - math.sin(ang) * far * 0.5
        age = t - start
        if not 0 <= age < lasts:
            continue
        e = age / lasts
        ang = math.radians(180 - slope)  # down and to the left
        go = far * e
        shine = _ease(e / 0.25) * _ease((1 - e) / 0.4)  # it grows out of the dark and burns away
        wide = long * (0.25 + 0.75 * shine)  # its head leads; the picture's middle sits a little behind it
        _at(d, "show:meteor", image, x0 + math.cos(ang) * (go - wide * 0.41), y0 + math.sin(ang) * (go - wide * 0.41),
            wide, turn=180 - slope, opacity=much * min(1.0, shine * 1.4))


def bubbles(d, sp, t: float, w: int, h: int) -> None:
    rnd = random.Random(sp.seed)
    image = _bubble()
    for n in range(64):
        start = rnd.uniform(0, sp.seconds - 2.4)
        x0, size, rise, pop = rnd.uniform(0.03, 0.97) * w, rnd.uniform(0.045, 0.13) * h, rnd.uniform(0.3, 0.52) * h, rnd.uniform(0.25, 0.95)
        if n == 0:
            x0, size = sp.x * w, 0.15 * h
        age = t - start
        if age < 0:
            continue
        y = h + size - rise * age
        end = h * (1 - pop)  # where it pops
        x = x0 + math.sin(age * 2.2 + n) * 0.025 * w
        if y > end:
            wob = 1 + 0.05 * math.sin(age * 7 + n)
            _at(d, "show:bubble", image, x, y, size, sx=wob, sy=2 - wob, opacity=min(1.0, age * 3) * 0.95)
        else:
            since = (h + size - end) / rise
            a = (age - since) / 0.22
            if a < 1:
                _at(d, "show:pop", _pop(), x, end, size * (1.0 + 0.6 * a), opacity=1 - a)


def fog(d, sp, t: float, w: int, h: int) -> None:
    much = _ease(t / 2.2) * _ease((sp.seconds - t) / 2.0)
    d.fill((206, 212, 220, int(96 * much)), 0, 0, w, h)
    rnd = random.Random(sp.seed)
    image = _fogbank()
    for n in range(9):
        y, wide, speed, shift = rnd.uniform(0.05, 0.95) * h, rnd.uniform(0.9, 1.5) * w, rnd.uniform(0.03, 0.09) * w, rnd.uniform(0, 1)
        way = 1 if n % 2 else -1
        x = (shift * (w + wide) + way * speed * t) % (w + wide) - wide / 2
        _at(d, "show:fog", image, x, y + math.sin(t * 0.5 + n) * 0.02 * h, wide, opacity=much * 0.8)


DRAW = {"rain": rain, "storm": storm, "fireworks": fireworks, "blizzard": blizzard, "gust": gust,
        "confetti": confetti, "meteors": meteors, "bubbles": bubbles, "fog": fog}


# Painted pictures (once each) -------------------------------------------------------------------------------------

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


def _soft(p, x: float, y: float, r: float, colour: str, alpha: int = 255, core: float = 0.0) -> None:
    """A soft round dot: full at the middle (out to `core` of the way), nothing at the edge."""
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QColor, QRadialGradient

    c = QColor(colour)
    g = QRadialGradient(QPointF(x, y), r)
    c.setAlpha(alpha)
    g.setColorAt(0.0, c)
    if core:
        g.setColorAt(core, c)
    clear = QColor(c)
    clear.setAlpha(0)
    g.setColorAt(1.0, clear)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(g)
    p.drawEllipse(QPointF(x, y), r, r)


def _wrapped(n: int, rnd: random.Random):
    """`n` spots on a tile, each with the eight copies that carry it over the tile's edges (so tiles join unseen)."""
    for _ in range(n):
        x, y = rnd.uniform(0, TILE), rnd.uniform(0, TILE)
        yield [(x + dx, y + dy) for dx in (-TILE, 0, TILE) for dy in (-TILE, 0, TILE)], rnd


def _rain(which: int):
    def how(p):
        from PySide6.QtCore import QPointF, Qt
        from PySide6.QtGui import QColor, QLinearGradient, QPen

        for spots, rnd in _wrapped(40, random.Random(11 + which)):
            long, wide, alpha = rnd.uniform(34, 78), rnd.uniform(1.6, 3.0), rnd.randrange(120, 230)
            for x, y in spots:
                if not (-90 < x < TILE + 90 and -90 < y < TILE + 90):
                    continue
                tail = QPointF(x + long * 0.21, y - long)
                g = QLinearGradient(tail, QPointF(x, y))
                g.setColorAt(0.0, QColor(210, 228, 255, 0))
                g.setColorAt(1.0, QColor(226, 238, 255, alpha))
                p.setPen(QPen(g, wide, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                p.drawLine(tail, QPointF(x, y))

    return _paint(f"rain:{which}", TILE, TILE, how)


def _snow(which: int):
    def how(p):
        for spots, rnd in _wrapped(34, random.Random(23 + which)):
            r, alpha = rnd.uniform(3.0, 8.5), rnd.randrange(170, 255)
            for x, y in spots:
                if -12 < x < TILE + 12 and -12 < y < TILE + 12:
                    _soft(p, x, y, r, "#ffffff", alpha, 0.45)

    return _paint(f"snow:{which}", TILE, TILE, how)


def _stars():
    def how(p):
        for spots, rnd in _wrapped(46, random.Random(5)):
            r, alpha = rnd.uniform(1.4, 4.2), rnd.randrange(120, 255)
            colour = rnd.choice(("#ffffff", "#dfe8ff", "#fff3d6"))
            for x, y in spots:
                if -8 < x < TILE + 8 and -8 < y < TILE + 8:
                    _soft(p, x, y, r, colour, alpha, 0.3)

    return _paint("stars", TILE, TILE, how)


def _splash():
    def how(p):
        from PySide6.QtCore import QRectF, Qt
        from PySide6.QtGui import QColor, QPen

        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(226, 238, 255, 220), 5))
        p.drawEllipse(QRectF(8, 22, 80, 22))
        _soft(p, 30, 14, 6, "#e6f0ff", 230, 0.5)
        _soft(p, 66, 10, 5, "#e6f0ff", 230, 0.5)

    return _paint("splash", 96, 52, how)


def _bolt(which: int):
    def how(p):
        from PySide6.QtCore import QPointF, Qt
        from PySide6.QtGui import QColor, QPainterPath, QPen

        rnd = random.Random(40 + which)
        w, h = 256, 768

        def zigzag(x: float, y: float, to_y: float, lean: float, step: float):
            path = QPainterPath(QPointF(x, y))
            points = [(x, y)]
            while y < to_y:
                y = min(to_y, y + rnd.uniform(0.6, 1.4) * step)
                x = min(w - 24, max(24, x + rnd.uniform(-1, 1) * step * 0.75 + lean))
                path.lineTo(x, y)
                points.append((x, y))
            return path, points

        main, points = zigzag(w / 2 + rnd.uniform(-40, 40), 0, h - 6, 0.0, 44)
        main.lineTo(w / 2, h)  # it lands in the middle of the picture's foot: the spot it strikes
        arms = []
        for x, y in points[2:-3:3]:
            arms.append(zigzag(x, y, min(h * 0.9, y + rnd.uniform(90, 190)), rnd.choice((-16, 16)), 26)[0])
        p.setBrush(Qt.BrushStyle.NoBrush)
        for width, colour in ((52, QColor(120, 150, 255, 34)), (28, QColor(150, 180, 255, 80)), (13, QColor(214, 226, 255, 210)),
                              (6, QColor(255, 255, 255, 255))):
            pen = QPen(colour, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
            p.setPen(pen)
            p.drawPath(main)
            pen.setWidthF(width * 0.45)
            p.setPen(pen)
            for arm in arms:
                p.drawPath(arm)

    return _paint(f"bolt:{which}", 256, 768, how)


def _clouds():
    def how(p):
        rnd = random.Random(8)
        for row, (colour, alpha) in enumerate((("#1a1f33", 235), ("#262c44", 225), ("#343b57", 205))):
            x = -60.0
            while x < 1024 + 60:
                r = rnd.uniform(70, 120)
                y = 30 + row * 46 + rnd.uniform(-18, 18)
                for dx in (-1024, 0, 1024):  # joins itself side to side
                    _soft(p, x + dx, y, r, colour, alpha, 0.55)
                x += r * rnd.uniform(0.55, 0.85)

    return _paint("clouds", 1024, 256, how)


def _spark(colour: int):
    def how(p):
        _soft(p, 32, 32, 32, COLOURS[colour], 150)
        _soft(p, 32, 32, 15, COLOURS[colour], 255, 0.3)
        _soft(p, 32, 32, 8, "#ffffff", 255, 0.4)

    return _paint(f"spark:{colour}", 64, 64, how)


def _ray(colour: int):
    def how(p):
        from PySide6.QtCore import QPointF, Qt
        from PySide6.QtGui import QColor, QLinearGradient, QPen

        for wide, alpha in ((20, 70), (10, 170)):  # its tail to the left, its bright head to the right
            c = QColor(COLOURS[colour])
            g = QLinearGradient(QPointF(0, 16), QPointF(112, 16))
            c.setAlpha(0)
            g.setColorAt(0.0, c)
            c.setAlpha(alpha)
            g.setColorAt(1.0, c)
            p.setPen(QPen(g, wide, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLine(QPointF(12, 16), QPointF(112, 16))
        _soft(p, 112, 16, 15, COLOURS[colour], 255, 0.3)
        _soft(p, 112, 16, 8, "#ffffff", 255, 0.45)

    return _paint(f"ray:{colour}", 128, 32, how)


def _frost():
    def how(p):
        from PySide6.QtCore import QPointF, QRectF, Qt
        from PySide6.QtGui import QColor, QPen, QRadialGradient

        w, h = 640, 360
        g = QRadialGradient(QPointF(w / 2, h / 2), w * 0.62)
        g.setColorAt(0.0, QColor(255, 255, 255, 0))
        g.setColorAt(0.52, QColor(240, 247, 255, 0))
        g.setColorAt(0.8, QColor(236, 245, 255, 120))
        g.setColorAt(1.0, QColor(255, 255, 255, 235))
        p.fillRect(QRectF(0, 0, w, h), g)
        rnd = random.Random(3)
        p.setPen(QPen(QColor(255, 255, 255, 150), 1.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))

        def fern(x: float, y: float, ang: float, long: float, depth: int) -> None:  # ice ferns growing in from the edges
            ex, ey = x + math.cos(ang) * long, y + math.sin(ang) * long
            p.drawLine(QPointF(x, y), QPointF(ex, ey))
            if depth:
                for k in (0.35, 0.6, 0.85):
                    for side in (-1, 1):
                        fern(x + (ex - x) * k, y + (ey - y) * k, ang + side * 0.9, long * 0.36 * (1.15 - k), depth - 1)

        for _ in range(26):
            edge = rnd.randrange(4)
            x, y = ((rnd.uniform(0, w), 0.0), (rnd.uniform(0, w), float(h)), (0.0, rnd.uniform(0, h)), (float(w), rnd.uniform(0, h)))[edge]
            toward = math.atan2(h / 2 - y, w / 2 - x) + rnd.uniform(-0.5, 0.5)
            fern(x, y, toward, rnd.uniform(34, 78), 2)

    return _paint("frost", 640, 360, how)


def _streak():
    def how(p):
        from PySide6.QtCore import QPointF, Qt
        from PySide6.QtGui import QColor, QLinearGradient, QPainterPath, QPen

        g = QLinearGradient(QPointF(0, 0), QPointF(512, 0))
        g.setColorAt(0.0, QColor(255, 255, 255, 0))
        g.setColorAt(0.6, QColor(255, 255, 255, 170))
        g.setColorAt(1.0, QColor(255, 255, 255, 0))
        p.setBrush(Qt.BrushStyle.NoBrush)
        for y, wide in ((16, 4.0), (32, 2.5)):
            path = QPainterPath(QPointF(6, y))
            path.cubicTo(QPointF(160, y - 10), QPointF(340, y + 10), QPointF(506, y - 2))
            p.setPen(QPen(g, wide, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawPath(path)

    return _paint("streak", 512, 48, how)


LEAVES = (("#d9482b", "#8f2414"), ("#f0992b", "#a85a12"), ("#f2c230", "#a87a10"), ("#9a4a22", "#5c2a10"))


def _leaf(kind: int):
    def how(p):
        from PySide6.QtCore import QPointF, Qt
        from PySide6.QtGui import QColor, QLinearGradient, QPainterPath, QPen

        body, vein = LEAVES[kind]
        path = QPainterPath(QPointF(8, 48))  # a pointed leaf with a wavy edge, stalk to the left
        path.cubicTo(QPointF(30, 6), QPointF(78, 2), QPointF(120, 46))
        path.cubicTo(QPointF(84, 92), QPointF(34, 90), QPointF(8, 48))
        g = QLinearGradient(QPointF(0, 10), QPointF(0, 88))
        g.setColorAt(0.0, QColor(body).lighter(125))
        g.setColorAt(1.0, QColor(body).darker(118))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(g)
        p.drawPath(path)
        p.setPen(QPen(QColor(vein), 2.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(0, 49), QPointF(112, 46))
        for k in range(4):
            x = 30 + k * 20
            p.drawLine(QPointF(x, 48), QPointF(x + 14, 28 - k))
            p.drawLine(QPointF(x, 48), QPointF(x + 14, 68 + k))

    return _paint(f"leaf:{kind}", 128, 96, how)


def _paper(colour: int):
    def how(p):
        from PySide6.QtCore import QRectF, Qt
        from PySide6.QtGui import QColor, QLinearGradient

        g = QLinearGradient(0, 0, 40, 28)
        g.setColorAt(0.0, QColor(PARTY[colour]).lighter(130))
        g.setColorAt(1.0, QColor(PARTY[colour]).darker(112))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(g)
        p.drawRoundedRect(QRectF(2, 2, 36, 24), 3, 3)

    return _paint(f"paper:{colour}", 40, 28, how)


def _meteor():
    def how(p):
        from PySide6.QtCore import QPointF, Qt
        from PySide6.QtGui import QColor, QLinearGradient, QPen

        for wide, alpha in ((18, 70), (9, 160), (4, 255)):  # its tail to the left, its head to the right
            g = QLinearGradient(QPointF(0, 24), QPointF(232, 24))
            g.setColorAt(0.0, QColor(170, 200, 255, 0))
            g.setColorAt(1.0, QColor(255, 255, 255, alpha))
            p.setPen(QPen(g, wide, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLine(QPointF(6, 24), QPointF(232, 24))
        _soft(p, 232, 24, 22, "#bcd4ff", 170)
        _soft(p, 232, 24, 9, "#ffffff", 255, 0.5)

    return _paint("meteor", 256, 48, how)


def _bubble():
    def how(p):
        from PySide6.QtCore import QPointF, QRectF, Qt
        from PySide6.QtGui import QColor, QConicalGradient, QPen, QRadialGradient

        g = QRadialGradient(QPointF(64, 64), 60)
        g.setColorAt(0.0, QColor(255, 255, 255, 8))
        g.setColorAt(0.72, QColor(190, 225, 255, 26))
        g.setColorAt(0.94, QColor(200, 235, 255, 120))
        g.setColorAt(1.0, QColor(255, 255, 255, 190))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(g)
        p.drawEllipse(QPointF(64, 64), 60, 60)
        rim = QConicalGradient(QPointF(64, 64), 40)  # the soapy colours round its rim
        for at, colour in ((0.0, "#ff9ad5"), (0.25, "#9ad8ff"), (0.5, "#b6ffb0"), (0.75, "#fff3a0"), (1.0, "#ff9ad5")):
            c = QColor(colour)
            c.setAlpha(150)
            rim.setColorAt(at, c)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(rim, 3.5))
        p.drawEllipse(QPointF(64, 64), 57, 57)
        p.setPen(QPen(QColor(255, 255, 255, 235), 6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawArc(QRectF(24, 24, 80, 80), 110 * 16, 50 * 16)
        _soft(p, 88, 92, 7, "#ffffff", 200, 0.3)

    return _paint("bubble", 128, 128, how)


def _pop():
    def how(p):
        from PySide6.QtCore import QPointF, Qt
        from PySide6.QtGui import QColor, QPen

        p.setPen(QPen(QColor(235, 246, 255, 235), 5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        for k in range(10):
            a = math.tau * k / 10
            p.drawLine(QPointF(64 + math.cos(a) * 40, 64 + math.sin(a) * 40), QPointF(64 + math.cos(a) * 58, 64 + math.sin(a) * 58))

    return _paint("pop", 128, 128, how)


def _fogbank():
    def how(p):
        rnd = random.Random(14)
        for _ in range(26):
            x, y, r = rnd.uniform(110, 402), rnd.uniform(70, 122), rnd.uniform(48, 86)
            _soft(p, x, y, r, "#e6eaf0", 66)

    return _paint("fogbank", 512, 192, how)


def icon(sid: str):
    """A show's small picture for the extension's list (painted once): a little sky with the show in it."""
    def how(p):
        from PySide6.QtCore import QRectF, Qt
        from PySide6.QtGui import QColor, QPainterPath

        sky = {"rain": "#3d5674", "storm": "#1f2740", "fireworks": "#141a3a", "blizzard": "#9fc0dc", "gust": "#e9c98a",
               "confetti": "#3a2f55", "meteors": "#10143a", "bubbles": "#4aa3c8", "fog": "#8d98a6"}.get(sid, "#3d5674")
        box = QPainterPath()
        box.addRoundedRect(QRectF(4, 4, 184, 184), 34, 34)
        p.setClipPath(box)
        p.fillRect(QRectF(0, 0, 192, 192), QColor(sky))
        rnd = random.Random(len(sid) * 7)
        p.setRenderHint(p.RenderHint.SmoothPixmapTransform)

        def stamp(image, x: float, y: float, wide: float, turn: float = 0.0) -> None:
            high = wide * image.height() / image.width()
            p.save()
            p.translate(x, y)
            p.rotate(turn)
            p.drawImage(QRectF(-wide / 2, -high / 2, wide, high), image)
            p.restore()

        if sid in ("rain", "storm"):
            p.drawImage(QRectF(0, 0, 230, 230), _rain(0))
            if sid == "storm":
                stamp(_bolt(1), 100, 104, 62)
                p.drawImage(QRectF(-20, -14, 300, 76), _clouds())
        elif sid == "fireworks":
            for (x, y, r), colour in zip(((66, 70, 46), (134, 104, 36), (70, 146, 26)), (0, 4, 2), strict=True):
                for k in range(12):
                    a = math.tau * k / 12
                    stamp(_spark(colour), x + math.cos(a) * r, y + math.sin(a) * r, 22)
                    stamp(_spark(colour), x + math.cos(a) * r * 0.55, y + math.sin(a) * r * 0.55, 13)
        elif sid == "blizzard":
            p.drawImage(QRectF(0, 0, 250, 250), _snow(0))
            p.drawImage(QRectF(0, 0, 192, 192), _frost())
        elif sid == "gust":
            stamp(_streak(), 96, 60, 170)
            stamp(_streak(), 90, 136, 150)
            for k, (x, y) in enumerate(((60, 70), (126, 96), (78, 132), (140, 48))):
                stamp(_leaf(k), x, y, 62, k * 50 - 30)
        elif sid == "confetti":
            for k in range(38):
                stamp(_paper(k % len(PARTY)), rnd.uniform(14, 178), rnd.uniform(14, 178), rnd.uniform(14, 24), rnd.uniform(0, 180))
        elif sid == "meteors":
            p.drawImage(QRectF(0, 0, 240, 240), _stars())
            for x, y, wide in ((112, 70, 130), (84, 126, 100)):
                stamp(_meteor(), x, y, wide, 150)
        elif sid == "bubbles":
            for x, y, wide in ((66, 118, 84), (130, 68, 62), (140, 142, 44), (58, 50, 34)):
                stamp(_bubble(), x, y, wide)
        else:
            for y in (56, 100, 144):
                stamp(_fogbank(), 96 + (y % 40) - 20, y, 250)
        p.setClipping(False)
        p.setBrush(Qt.BrushStyle.NoBrush)

    return _paint(f"icon:{sid}", 192, 192, how)


# Sound: when each sound starts, and the sounds (made once) -------------------------------------------------------
# The long ones (rain, wind) are four seconds that fade in and out, started every two seconds: together a steady
# sound as long as the show, kept as one short sound in memory.

def _bed(name: str, seconds: float) -> tuple:
    return tuple((float(at), name) for at in range(0, max(1, int(seconds) - 2), 2))


CUES = {
    "rain": _bed("rain", 8.0),
    "storm": (*_bed("downpour", 9.0), *((at + 0.12, "thunder") for at in STRIKES)),
    "fireworks": (*((at - ROCKET_S, "whistle") for at in BURSTS), *((at, "boom") for at in BURSTS),
                  *((at + 0.25, "crackle") for at in BURSTS[1::3])),
    "blizzard": _bed("wind", 9.0),
    "gust": ((0.0, "wind"), (2.0, "wind"), (0.3, "rustle"), (2.6, "rustle")),
    "confetti": ((0.12, "pop"), (0.2, "partyhorn"), (1.5, "pop"), (2.8, "pop")),
    "meteors": ((0.5, "twinkle"), (2.6, "twinkle"), (4.7, "twinkle")),
    "bubbles": ((0.4, "blips"), (2.6, "blips"), (4.8, "blips")),
    "fog": ((0.8, "foghorn"), (4.2, "foghorn")),
}
# how loud each is at its loudest, of 1 (the rest are full): the long ones sit under the rest, and a rocket's whistle
# and the fizz are many at once
PEAKS = {"rain": 0.55, "downpour": 0.7, "wind": 0.7, "whistle": 0.28, "crackle": 0.5, "boom": 0.9, "rustle": 0.6,
         "blips": 0.7, "twinkle": 0.7, "foghorn": 0.85}


def sfx(name: str, rate: int) -> np.ndarray | None:
    """A show's sound (mono), or None when it isn't one of these."""
    R = rate
    rnd = np.random.default_rng(len(name) * 13 + 7)

    def tt(seconds: float) -> np.ndarray:
        return np.arange(int(R * seconds), dtype=np.float32) / R

    def noise(n: int) -> np.ndarray:
        return rnd.standard_normal(n).astype(np.float32)

    def smooth(x: np.ndarray, k: int) -> np.ndarray:  # a running mean by sums: quick however wide
        c = np.cumsum(np.concatenate((np.zeros(k, np.float32), x.astype(np.float64))))
        return ((c[k:] - c[:-k]) / k).astype(np.float32)

    def tone(f) -> np.ndarray:
        return np.sin(2 * np.pi * np.cumsum(np.broadcast_to(np.asarray(f, np.float32), (len(t),))) / R).astype(np.float32)

    def env(t: np.ndarray, attack: float, release: float) -> np.ndarray:
        return np.minimum(1.0, t / max(1e-3, attack)) * np.exp(-np.maximum(0.0, t - attack) / max(1e-3, release))

    def put(out: np.ndarray, at: float, part: np.ndarray) -> None:
        i = int(at * R)
        part = part[:max(0, len(out) - i)]
        out[i:i + len(part)] += part

    if name in ("rain", "downpour"):  # a steady hiss, with a low patter under a downpour
        t = tt(4.0)
        hiss = noise(len(t))
        mono = (hiss - smooth(hiss, 5)) * 0.5 + (smooth(hiss, 4) - smooth(hiss, 40)) * 0.9
        if name == "downpour":
            mono = mono * 1.2 + smooth(noise(len(t)), 90) * 5
        mono = mono * np.sin(np.pi * t / 4.0)
    elif name == "wind":  # a howl that rises and falls
        t = tt(4.0)
        air = noise(len(t))
        low, mid = smooth(air, 60) * 6, (smooth(air, 12) - smooth(air, 60)) * 3
        swell = 0.55 + 0.45 * np.sin(2 * np.pi * 0.42 * t + 1.0)
        whistle = tone(520 + 160 * np.sin(2 * np.pi * 0.31 * t) + 30 * np.sin(2 * np.pi * 2.3 * t)) * 0.1 * swell
        mono = (low * (1.1 - swell * 0.4) + mid * swell + whistle) * np.sin(np.pi * t / 4.0)
    elif name == "thunder":  # a crack, then a long rolling rumble
        t = tt(3.6)
        roll = smooth(smooth(noise(len(t)), 220), 90) * 60
        roll = roll * env(t, 0.05, 1.3) * (0.65 + 0.35 * np.sin(2 * np.pi * 3.1 * t + 0.6) * np.sin(2 * np.pi * 0.9 * t))
        crack = smooth(noise(len(t)), 5) * env(t, 0.004, 0.09) * 1.4
        mono = roll + crack + tone(48 * np.exp(-0.5 * t) + 30) * env(t, 0.02, 0.9) * 0.7
    elif name == "whistle":  # a rocket going up
        t = tt(ROCKET_S)
        mono = tone(900 + 1500 * (t / ROCKET_S) ** 1.6 + 30 * np.sin(2 * np.pi * 24 * t)) * (t / ROCKET_S) * \
            np.minimum(1, (ROCKET_S - t) / 0.06) * 0.22
    elif name == "boom":  # the burst: a deep thump and a puff of air
        t = tt(1.3)
        mono = tone(95 * np.exp(-3.5 * t) + 38) * env(t, 0.004, 0.32) + smooth(noise(len(t)), 14) * env(t, 0.002, 0.16) * 1.2
    elif name == "crackle":  # the sparks fizzing out
        t = tt(1.2)
        ticks = (rnd.random(len(t)) < 0.004).astype(np.float32) * rnd.uniform(0.4, 1.0, len(t)).astype(np.float32)
        mono = (smooth(ticks, 3) * 3 - smooth(ticks, 12) * 3) * np.minimum(1, t / 0.1) * np.minimum(1, (1.2 - t) / 0.7) * 0.6
    elif name == "rustle":  # dry leaves blowing by
        t = tt(1.8)
        dry = noise(len(t))
        mono = (dry - smooth(dry, 4)) * (0.3 + 0.7 * np.abs(smooth(noise(len(t)), 900)) * 30) * np.sin(np.pi * t / 1.8) ** 2 * 0.5
    elif name == "twinkle":  # a run of little glassy notes coming down
        mono = np.zeros(int(R * 1.9), np.float32)
        for k, f in enumerate((2637.0, 2349.3, 1975.5, 1760.0, 1568.0, 1318.5)):
            t = tt(0.9)
            put(mono, k * 0.13, (tone(f) * 0.6 + tone(f * 2.01) * 0.2) * env(t, 0.003, 0.22) * (1 - k * 0.1))
    elif name == "blips":  # bubbles: little rising bloops and a pop or two
        mono = np.zeros(int(R * 2.1), np.float32)
        for k in range(9):
            t = tt(0.12)
            f0 = float(rnd.uniform(380, 900))
            put(mono, float(rnd.uniform(0, 1.9)), tone(f0 * (1 + 4.5 * t)) * np.sin(np.pi * t / 0.12) * float(rnd.uniform(0.4, 0.9)))
    elif name == "foghorn":  # two low notes together, long
        t = tt(2.6)
        horn = sum(((2 * ((f * t) % 1) - 1) for f in (87.3, 87.9, 130.8)), np.zeros(len(t), np.float32)) / 3
        mono = smooth(horn.astype(np.float32), 30) * np.minimum(1, t / 0.25) * np.minimum(1, (2.6 - t) / 0.5) * 1.6
    else:
        return None
    return np.asarray(mono, np.float32)
