"""Alert effects (user 2026-12-31 "turn that fireworks effect into an alert effect ... effects to alerts that can be
triggered with special alerts like a specific bit amount", then "need ones separate and more of a celebration"):
celebrations that cover the whole canvas while an alert shows. Their own set, apart from Acorn Toss's screen shows.

    Fireworks       a volley of rockets, then round, ring, willow, double and crackling bursts (after Alder's New Year ones)
    Confetti Pop    two poppers fire from the bottom corners and paper and curls flutter down
    Sparkle Burst   rings of golden stars burst out from the alert and twinkle away
    Gem Shower      gems rain down in the Bits colour (grey, purple, green, blue, red by the amount)
    Balloon Lift    balloons float up from the bottom and off the top, a few pop
    Coin Rain       spinning gold coins tumble down and bounce along the bottom
    Heart Rain      hearts drift down, rocking as they fall

Light on purpose, as acorn_weather: every picture is painted once and kept, where everything is comes from the clock
alone (nothing is stepped or remembered), and the list goes to the engine as a drawn.Drawn. Sizes come from the
canvas's short side, so a tall canvas gets the same effect as a wide one, never cut off or stretched.
"""

from __future__ import annotations

import math
import random
from typing import Any

EFFECTS = (
    ("fireworks", "Fireworks"),
    ("confetti", "Confetti Pop"),
    ("sparkles", "Sparkle Burst"),
    ("gems", "Gem Shower"),
    ("balloons", "Balloon Lift"),
    ("coins", "Coin Rain"),
    ("hearts", "Heart Rain"),
)
EFFECT_NAMES = (("", "None"), *EFFECTS)
TAIL_S = 1.6  # nothing new starts this long before the alert ends: what's in the air finishes
COLOURS = ("#ff5a6e", "#ffb23e", "#ffe45c", "#6fe36a", "#4fd6e8", "#6a8cff", "#c77dff", "#ff7ad1")
GEM_TIERS = ((10000, "#ff3b4e"), (5000, "#3d8bff"), (1000, "#2fd38a"), (100, "#a970ff"), (0, "#c9c9d4"))
BALLOONS = ("#ff5a6e", "#ffb23e", "#ffe45c", "#6fe36a", "#4fd6e8", "#6a8cff", "#c77dff", "#ff7ad1", "#ffffff")
HEARTS = ("#ff4f7b", "#ff7aa8", "#e8336a", "#ff9fc2", "#c77dff")

_PAINTED: dict[str, Any] = {}


def rest() -> None:
    """Lets go of every picture painted here (painted again the next time one plays)."""
    _PAINTED.clear()


def gem_colour(amount: int) -> str:
    return next(c for at, c in GEM_TIERS if amount >= at)


def draw(d, effect: str, t: float, w: int, h: int, lasts: float = 6.0, seed: int = 0,
         spot: tuple[float, float] = (0.5, 0.45), amount: int = 0) -> None:
    """The effect `t` seconds in, on a w x h canvas, for an alert that lasts `lasts` seconds. `spot` is where the
    alert sits (0 to 1 of the canvas), `amount` its Bits (Gem Shower's colour)."""
    how = _DRAW.get(effect)
    if how is None or t < 0 or t > lasts + 3.0:
        return
    how(d, t, w, h, max(2.5, lasts), seed, spot, amount)


def busy(effect: str, t: float, lasts: float) -> bool:
    """Whether anything is still on screen `t` seconds in."""
    return effect in _DRAW and 0 <= t <= max(2.5, lasts) + 3.0


# Painting ----------------------------------------------------------------------------------------------------------

def _paint(key: str, w: int, h: int, how):
    if key not in _PAINTED:
        from PySide6.QtGui import QImage, QPainter

        image = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(0)
        p = QPainter(image)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        try:
            how(p)
        finally:
            p.end()
        _PAINTED[key] = image
    return _PAINTED[key]


def _soft(p, x: float, y: float, r: float, colour: str, alpha: int = 255, core: float = 0.0) -> None:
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


def _glow(colour: str):
    def how(p):
        _soft(p, 64, 64, 64, colour, 120)
        _soft(p, 64, 64, 22, colour, 200, 0.2)
        _soft(p, 64, 64, 10, "#ffffff", 255, 0.4)

    return _paint(f"glow:{colour}", 128, 128, how)


def _streak(colour: str):
    """A spark flying right: a fading tail, a bright head."""
    def how(p):
        from PySide6.QtCore import QPointF, Qt
        from PySide6.QtGui import QColor, QLinearGradient, QPen

        for wide, alpha in ((22, 90), (10, 235)):
            c = QColor(colour)
            g = QLinearGradient(QPointF(0, 16), QPointF(112, 16))
            c.setAlpha(0)
            g.setColorAt(0.0, c)
            c.setAlpha(alpha)
            g.setColorAt(1.0, c)
            p.setPen(QPen(g, wide, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLine(QPointF(12, 16), QPointF(112, 16))
        _soft(p, 112, 16, 16, colour, 255, 0.35)
        _soft(p, 112, 16, 8, "#ffffff", 255, 0.5)

    return _paint(f"streak:{colour}", 128, 32, how)


def _star(colour: str):
    """A four-pointed twinkle with a soft halo."""
    def how(p):
        from PySide6.QtCore import QPointF, Qt
        from PySide6.QtGui import QColor, QPainterPath

        _soft(p, 64, 64, 50, colour, 110)
        path = QPainterPath()
        pts = []
        for k in range(8):
            r = 60 if k % 2 == 0 else 13
            a = math.pi / 4 * k - math.pi / 2
            pts.append(QPointF(64 + math.cos(a) * r, 64 + math.sin(a) * r))
        path.moveTo(pts[0])
        for q in pts[1:]:
            path.lineTo(q)
        path.closeSubpath()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(colour))
        p.drawPath(path)
        _soft(p, 64, 64, 18, "#ffffff", 255, 0.4)

    return _paint(f"star:{colour}", 128, 128, how)


def _shade(colour: str, k: float) -> str:
    from PySide6.QtGui import QColor

    c = QColor(colour)
    if k >= 0:
        return QColor(int(c.red() + (255 - c.red()) * k), int(c.green() + (255 - c.green()) * k),
                      int(c.blue() + (255 - c.blue()) * k)).name()
    return QColor(int(c.red() * (1 + k)), int(c.green() * (1 + k)), int(c.blue() * (1 + k))).name()


def _paper(colour: str, curl: bool):
    def how(p):
        from PySide6.QtCore import QPointF, QRectF, Qt
        from PySide6.QtGui import QColor, QPainterPath, QPen

        if curl:  # a curly ribbon
            path = QPainterPath(QPointF(6, 32))
            for k in range(1, 25):
                x = 6 + k * 4.8
                path.lineTo(QPointF(x, 32 + math.sin(k * 0.8) * 16))
            p.setPen(QPen(QColor(_shade(colour, -0.25)), 9, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawPath(path)
            p.setPen(QPen(QColor(colour), 6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawPath(path)
        else:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(_shade(colour, -0.2)))
            p.drawRoundedRect(QRectF(14, 20, 100, 26), 3, 3)
            p.setBrush(QColor(colour))
            p.drawRoundedRect(QRectF(14, 18, 100, 22), 3, 3)
            p.setBrush(QColor(_shade(colour, 0.35)))
            p.drawRect(QRectF(18, 20, 92, 5))

    return _paint(f"paper:{colour}:{curl}", 128, 64, how)


def _gem(colour: str):
    """A cut gem, light on its upper left faces."""
    def how(p):
        from PySide6.QtCore import QPointF, Qt
        from PySide6.QtGui import QColor, QPen, QPolygonF

        top, mid, bot = 22, 46, 116
        crown = [QPointF(34, top), QPointF(94, top), QPointF(118, mid), QPointF(64, bot), QPointF(10, mid)]
        p.setPen(QPen(QColor(_shade(colour, -0.55)), 3))
        p.setBrush(QColor(colour))
        p.drawPolygon(QPolygonF(crown))
        p.setPen(Qt.PenStyle.NoPen)
        faces = ((("10", "46"), ("34", "22"), ("50", "46")), (("34", "22"), ("94", "22"), ("78", "46"), ("50", "46")),
                 (("94", "22"), ("118", "46"), ("78", "46")), (("10", "46"), ("50", "46"), ("64", "116")),
                 (("50", "46"), ("78", "46"), ("64", "116")), (("78", "46"), ("118", "46"), ("64", "116")))
        for face, k in zip(faces, (0.35, 0.6, 0.1, 0.0, -0.15, -0.35)):
            p.setBrush(QColor(_shade(colour, k)))
            p.drawPolygon(QPolygonF([QPointF(float(x), float(y)) for x, y in face]))
        _soft(p, 46, 32, 12, "#ffffff", 230, 0.3)

    return _paint(f"gem:{colour}", 128, 128, how)


def _coin(edge: bool):
    def how(p):
        from PySide6.QtCore import QPointF, QRectF, Qt
        from PySide6.QtGui import QColor, QFont, QPen, QRadialGradient

        if edge:  # seen side on
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#b77a12"))
            p.drawRoundedRect(QRectF(52, 8, 24, 112), 8, 8)
            p.setBrush(QColor("#f3c240"))
            p.drawRect(QRectF(58, 10, 6, 108))
            return
        g = QRadialGradient(QPointF(48, 44), 70)
        g.setColorAt(0, QColor("#fff2a8"))
        g.setColorAt(0.55, QColor("#f6c33a"))
        g.setColorAt(1, QColor("#c98612"))
        p.setPen(QPen(QColor("#9a6208"), 5))
        p.setBrush(g)
        p.drawEllipse(QPointF(64, 64), 56, 56)
        p.setPen(QPen(QColor("#d99a1c"), 4))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(QPointF(64, 64), 42, 42)
        f = QFont("Nunito")
        f.setPixelSize(54)
        f.setWeight(QFont.Weight.Black)
        p.setFont(f)
        p.setPen(QColor("#a86a0c"))
        p.drawText(QRectF(0, 2, 128, 128), Qt.AlignmentFlag.AlignCenter, "S")
        _soft(p, 42, 38, 14, "#ffffff", 200, 0.3)

    return _paint(f"coin:{edge}", 128, 128, how)


def _balloon(colour: str):
    def how(p):
        from PySide6.QtCore import QPointF, Qt
        from PySide6.QtGui import QColor, QPainterPath, QPen, QPolygonF, QRadialGradient

        string = QPainterPath(QPointF(64, 150))
        string.cubicTo(QPointF(54, 180), QPointF(74, 205), QPointF(62, 250))
        p.setPen(QPen(QColor(235, 235, 235, 210), 2.5))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(string)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(_shade(colour, -0.3)))
        p.drawPolygon(QPolygonF([QPointF(56, 154), QPointF(72, 154), QPointF(64, 142)]))
        g = QRadialGradient(QPointF(46, 52), 90)
        g.setColorAt(0, QColor(_shade(colour, 0.45)))
        g.setColorAt(0.5, QColor(colour))
        g.setColorAt(1, QColor(_shade(colour, -0.35)))
        p.setBrush(g)
        body = QPainterPath(QPointF(64, 146))
        body.cubicTo(QPointF(0, 110), QPointF(4, 10), QPointF(64, 8))
        body.cubicTo(QPointF(124, 10), QPointF(128, 110), QPointF(64, 146))
        p.drawPath(body)
        p.setBrush(QColor(255, 255, 255, 150))
        p.drawEllipse(QPointF(40, 42), 9, 18)

    return _paint(f"balloon:{colour}", 128, 256, how)


def _heart(colour: str):
    def how(p):
        from PySide6.QtCore import QPointF, Qt
        from PySide6.QtGui import QColor, QPainterPath, QPen, QRadialGradient

        path = QPainterPath(QPointF(64, 116))
        path.cubicTo(QPointF(10, 80), QPointF(-4, 30), QPointF(32, 16))
        path.cubicTo(QPointF(50, 10), QPointF(60, 22), QPointF(64, 34))
        path.cubicTo(QPointF(68, 22), QPointF(78, 10), QPointF(96, 16))
        path.cubicTo(QPointF(132, 30), QPointF(118, 80), QPointF(64, 116))
        g = QRadialGradient(QPointF(44, 40), 90)
        g.setColorAt(0, QColor(_shade(colour, 0.45)))
        g.setColorAt(0.55, QColor(colour))
        g.setColorAt(1, QColor(_shade(colour, -0.3)))
        p.setPen(QPen(QColor(_shade(colour, -0.45)), 3))
        p.setBrush(g)
        p.drawPath(path)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255, 160))
        p.drawEllipse(QPointF(36, 36), 8, 13)

    return _paint(f"heart:{colour}", 128, 128, how)


def _at(d, key: str, image, cx: float, cy: float, width: float, turn: float = 0.0, opacity: float = 1.0,
        sx: float = 1.0, sy: float = 1.0) -> None:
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


def _flown(v: float, drag: float, t: float) -> float:
    """How far something starting at speed v goes in t seconds, slowed by drag."""
    return v * (1 - math.exp(-drag * t)) / drag


def _fallen(g: float, drag: float, t: float) -> float:
    """How far gravity pulls it in t seconds against the same drag."""
    return g * (t / drag - (1 - math.exp(-drag * t)) / drag ** 2)


# The effects ---------------------------------------------------------------------------------------------------------

BURST_KINDS = ("round", "round", "ring", "willow", "double", "crackle")


def g_of(kind: str, s: float) -> float:
    return (0.16 if kind == "willow" else 0.12) * s


def _fireworks(d, t, w, h, lasts, seed, spot, amount) -> None:
    s = min(w, h)
    rnd = random.Random(seed or 2027)
    ups = []  # (leaves at, from x, burst x, burst y, seconds up)
    volley = max(4, round(7 * w / max(w, h)))
    for i in range(volley):  # the opening: rockets go up together, as at midnight
        x = w * (i + rnd.uniform(0.25, 0.75)) / volley
        ups.append((rnd.uniform(0, 0.12), x, x + rnd.uniform(-0.03, 0.03) * w, rnd.uniform(0.0, 0.3), rnd.uniform(0.75, 0.95)))
    at = 1.0
    while at < lasts - TAIL_S:
        for _ in range(rnd.choice((1, 1, 2, 3))):
            x = rnd.uniform(0.0, 1.0) * w
            ups.append((at + rnd.uniform(0, 0.2), x + rnd.uniform(-0.05, 0.05) * w, x, rnd.uniform(0.0, 0.45),
                        rnd.uniform(0.7, 1.0)))
        at += rnd.uniform(0.28, 0.6)
    for n, (leave, fx, bx, high, up) in enumerate(ups):
        k = (t - leave) / up
        burst = random.Random(seed * 1009 + n)
        kind = burst.choice(BURST_KINDS)
        speed = burst.uniform(0.42, 0.62) * s * (0.8 if kind == "willow" else 1.0)
        reach = speed / 1.6 * 1.15  # how far its sparks fly, with their droop: the burst stays on the canvas
        bx = min(max(bx, reach), w - reach)
        by = reach + (0.55 * h - reach) * high if 0.55 * h > reach else 0.55 * h
        first, second = burst.sample(COLOURS, 2)
        if kind == "willow":
            first = second = "#ffc861"
        if 0 <= k < 1:  # the rocket: a short bright trail
            e = 1 - (1 - k) ** 2
            x, y = fx + (bx - fx) * k + math.sin(k * 20 + n) * 1.5, h + (by - h) * e
            vy = -(h - by) * 2 * (1 - k) / up
            _at(d, "streak:#ffe9b8", _streak("#ffe9b8"), x, y - vy * 0.02, s * 0.05, turn=-90, opacity=0.9)
            continue
        age = t - leave - up
        if age < 0:
            continue
        life = 2.6 if kind == "willow" else 1.7
        if age > life:
            continue
        if age < 0.35:  # its patch of sky lights up
            _at(d, f"glow:{first}", _glow(first), bx, by, s * 0.7 * (0.6 + age), opacity=0.7 * (1 - age / 0.35))
        elif age < 1.1:  # and stays softly lit while the sparks fly
            _at(d, f"glow:{first}", _glow(first), bx, by + _fallen(g_of(kind, s), 1.8, age), s * 0.9,
                opacity=0.22 * (1 - (age - 0.35) / 0.75))
        count = 48 if kind != "willow" else 40
        drag, g = (1.2, g_of(kind, s)) if kind == "willow" else (1.8, g_of(kind, s))
        tilt, spin = burst.uniform(0.4, 1.0), burst.uniform(0, math.pi)
        white = max(0.0, 1 - age / 0.22)
        fade = max(0.0, 1 - age / life) ** 0.45
        for j in range(count):
            ang = math.tau * (j + burst.random() * 0.3) / count
            dx, dy = math.cos(ang), math.sin(ang)
            colour = first
            if kind == "ring":
                dx, dy = dx, dy * tilt
                dx, dy = dx * math.cos(spin) - dy * math.sin(spin), dx * math.sin(spin) + dy * math.cos(spin)
            elif kind == "double" and j % 3 == 0:
                dx, dy, colour = dx * 0.5, dy * 0.5, second
            elif kind != "willow" and j % 4 == 0:
                colour = second
            v = speed * (0.88 + 0.12 * math.sin(j * 7.1))
            x = bx + _flown(v * dx, drag, age)
            y = by + _flown(v * dy, drag, age) + _fallen(g, drag, age)
            vx = v * dx * math.exp(-drag * age)
            vy = v * dy * math.exp(-drag * age) + g * (1 - math.exp(-drag * age)) / drag
            sp = math.hypot(vx, vy)
            long = max(s * 0.06, sp * 0.2)
            light = fade
            if kind == "crackle" and age > 0.5:
                light *= 0.35 + 0.65 * (math.sin(age * 37 + j * 2.7) > 0)
            hue = "#ffffff" if white > 0.5 else colour
            _at(d, f"streak:{hue}", _streak(hue), x - vx / max(1.0, sp) * long * 0.45,
                y - vy / max(1.0, sp) * long * 0.45, long, turn=math.degrees(math.atan2(vy, vx)), opacity=light,
                sy=max(1.0, s * 0.06 / long * 1.4))


def _confetti(d, t, w, h, lasts, seed, spot, amount) -> None:
    s = min(w, h)
    rnd = random.Random(seed or 7)
    pops = [0.0] + ([lasts * 0.5] if lasts > 6 else [])
    for p_n, pop in enumerate(pops):
        for side in (0, 1):
            for j in range(46):
                r = random.Random(seed * 31 + p_n * 7 + side * 1000 + j)
                age = t - pop - r.uniform(0, 0.15)
                if age < 0 or age > 6.5:
                    continue
                ang = math.radians(r.uniform(28, 88))
                v = r.uniform(0.5, 2.4) * h * r.uniform(0.7, 1.0)
                vx = math.cos(ang) * v * (1 if side == 0 else -1)
                vy = -math.sin(ang) * v
                drag = r.uniform(2.2, 3.8)
                x0 = -0.01 * w if side == 0 else 1.01 * w
                x = x0 + _flown(vx, drag, age) + math.sin(age * r.uniform(2, 4) + j) * s * 0.03 * min(1.0, age)
                y = h + 0.02 * h + _flown(vy, drag, age) + _fallen(0.35 * s * drag / 3, drag, age)
                if y > h * 1.1:
                    continue
                colour = r.choice(COLOURS)
                curl = j % 5 == 0
                flip = math.cos(age * r.uniform(5, 9) + j)
                _at(d, f"paper:{colour}:{curl}", _paper(colour, curl), x, y, s * (0.07 if curl else 0.04),
                    turn=r.uniform(0, 360) + age * r.uniform(-200, 200), sy=max(0.15, abs(flip)),
                    opacity=min(1.0, (6.5 - age) / 0.8))
    # and a shower from the top across the whole width
    n = int(36 * w / s)
    for j in range(n):
        r = random.Random(seed * 77 + j)
        start = r.uniform(0.2, max(0.4, lasts - TAIL_S - 1.0))
        age = t - start
        fall = r.uniform(0.16, 0.26) * h
        if age < 0 or -0.05 * h + age * fall > h * 1.05:
            continue
        colour = r.choice(COLOURS)
        x = r.uniform(0, 1) * w + math.sin(age * r.uniform(1.5, 2.5) + j) * s * 0.04
        y = -0.05 * h + age * fall
        _at(d, f"paper:{colour}:False", _paper(colour, False), x, y, s * 0.038, turn=age * r.uniform(-150, 150) + j * 40,
            sy=max(0.15, abs(math.cos(age * r.uniform(4, 8) + j))))


def _sparkles(d, t, w, h, lasts, seed, spot, amount) -> None:
    s = min(w, h)
    cx, cy = spot[0] * w, spot[1] * h
    waves = [0.0, 0.5] + [1.4 + 1.1 * k for k in range(int(max(0, lasts - TAIL_S - 1.4) / 1.1) + 1)]
    for n, born in enumerate(waves):
        age = t - born
        if age < 0 or age > 2.2:
            continue
        r = random.Random(seed * 13 + n)
        if age < 0.4:
            _at(d, "glow:#ffd75e", _glow("#ffd75e"), cx, cy, s * (0.4 + age * 1.6), opacity=0.6 * (1 - age / 0.4))
        count = 26 if n < 2 else 16
        reach = r.uniform(0.38, 0.6) * max(w, h) * (1.0 if n < 2 else 0.7)
        spin = r.uniform(0, math.tau)
        for j in range(count):
            ang = spin + math.tau * j / count + r.uniform(-0.1, 0.1)
            far = _flown(reach * 2.6, 2.6, age) * r.uniform(0.7, 1.0)
            x, y = cx + math.cos(ang) * far, cy + math.sin(ang) * far + 0.05 * s * age * age
            colour = ("#ffe27a", "#fff6d0", "#ffc14d", "#ffffff")[j % 4]
            tw = 0.6 + 0.4 * math.sin(age * 14 + j * 1.7)
            size = s * r.uniform(0.06, 0.1) * (1.15 - age / 2.2) * tw
            _at(d, f"star:{colour}", _star(colour), x, y, size, turn=age * 120 + j * 20,
                opacity=min(1.0, (2.2 - age) / 0.7))
    # a few twinkles that linger around the alert while it shows
    for j in range(14):
        r = random.Random(seed * 5 + 900 + j)
        born = r.uniform(0.6, max(0.8, lasts - 1.0))
        age = t - born
        if not 0 <= age < 0.9:
            continue
        x, y = cx + r.uniform(-0.35, 0.35) * w, cy + r.uniform(-0.28, 0.28) * h
        _at(d, "star:#fff6d0", _star("#fff6d0"), x, y, s * 0.08 * math.sin(math.pi * age / 0.9), turn=age * 90)


def _gems(d, t, w, h, lasts, seed, spot, amount) -> None:
    s = min(w, h)
    colour = gem_colour(amount)
    many = 1.0 + min(1.5, math.log10(max(1, amount)) / 3) if amount else 1.4
    n = int(40 * many * w / s)
    floor = h - s * 0.03
    for j in range(n):
        r = random.Random(seed * 41 + j)
        start = r.uniform(0, max(0.3, lasts - TAIL_S - 0.8))
        age = t - start
        if age < 0:
            continue
        g = 1.1 * s
        v0 = r.uniform(0.1, 0.3) * s
        y0 = -0.08 * s
        land = (-v0 + math.sqrt(v0 * v0 + 2 * g * (floor - y0))) / g
        x = r.uniform(0.03, 0.97) * w + age * r.uniform(-0.03, 0.03) * s
        size = s * r.uniform(0.05, 0.085)
        if age < land:
            y = y0 + v0 * age + 0.5 * g * age * age
            op = 1.0
        else:  # one small bounce, then it fades where it lands
            b = age - land
            up = (v0 + g * land) * 0.3
            y = floor - max(0.0, up * b - 0.5 * g * b * b)
            op = max(0.0, 1 - b / 0.8)
            if op <= 0:
                continue
            size *= 0.4 + 0.6 * op  # and shrinks away, a glint as it goes
            if op < 0.6:
                _at(d, "star:#ffffff", _star("#ffffff"), x, y - size * 0.4, size * 1.4 * op, turn=b * 200, opacity=op * 1.5)
        turn = math.sin(age * r.uniform(2, 4) + j) * 25
        _at(d, f"gem:{colour}", _gem(colour), x, y - size * 0.4, size, turn=turn,
            sx=max(0.2, abs(math.cos(age * r.uniform(2, 4) + j))), opacity=op)
        if age < land and (int(age * 6 + j) % 5 == 0):
            _at(d, "star:#ffffff", _star("#ffffff"), x + size * 0.2, y - size * 0.6, size * 0.6, turn=age * 200,
                opacity=0.8)


def _balloons(d, t, w, h, lasts, seed, spot, amount) -> None:
    s = min(w, h)
    n = int(18 * w / s)
    for j in range(n):
        r = random.Random(seed * 53 + j)
        start = r.uniform(-0.6, max(0.0, lasts - TAIL_S - 2.0)) if j >= n // 3 else r.uniform(-1.2, 0.2)
        age = t - start
        if age < 0:
            continue
        size = s * r.uniform(0.09, 0.14)
        rise = r.uniform(0.2, 0.3) * h + 0.1 * s
        y = h + size * 1.2 - age * rise - 0.5 * 0.02 * h * age * age
        pops = j % 4 == 1
        top = r.uniform(0.15, 0.4) * h
        x = r.uniform(0.04, 0.96) * w + math.sin(age * r.uniform(0.9, 1.4) + j) * s * 0.035
        colour = BALLOONS[j % len(BALLOONS)]
        if pops and y < top:
            pa = (top - y) / rise
            if pa < 0.5:
                for k in range(8):
                    a = math.tau * k / 8
                    _at(d, f"star:{colour}", _star(colour), x + math.cos(a) * size * (0.3 + pa * 1.8),
                        top - size * 0.5 + math.sin(a) * size * (0.3 + pa * 1.8), size * 0.3, turn=pa * 300,
                        opacity=1 - pa / 0.5)
            continue
        if y < -size * 2.2:
            continue
        sway = math.sin(age * r.uniform(0.9, 1.4) + j + 0.6) * 6
        _at(d, f"balloon:{colour}", _balloon(colour), x, y + size * 0.9, size, turn=sway)


def _coins(d, t, w, h, lasts, seed, spot, amount) -> None:
    s = min(w, h)
    n = int(34 * w / s)
    floor = h - s * 0.04
    for j in range(n):
        r = random.Random(seed * 61 + j)
        start = r.uniform(0, max(0.3, lasts - TAIL_S - 0.8))
        age = t - start
        if age < 0:
            continue
        g = 1.4 * s
        y0, v0 = -0.08 * s, r.uniform(0.0, 0.3) * s
        size = s * r.uniform(0.06, 0.09)
        land = (-v0 + math.sqrt(v0 * v0 + 2 * g * (floor - y0))) / g
        x = r.uniform(0.03, 0.97) * w
        hit = v0 + g * land
        if age < land:
            y, op = y0 + v0 * age + 0.5 * g * age * age, 1.0
        else:  # bounces, each a third as high, then lies and fades
            b, up, y = age - land, hit * 0.45, floor
            while up > 0.05 * s:
                flight = 2 * up / g
                if b < flight:
                    y = floor - (up * b - 0.5 * g * b * b)
                    break
                b -= flight
                up *= 0.45
            x += (age - land) * r.choice((-1, 1)) * 0.06 * s
            op = max(0.0, 1 - (age - land) / 1.0)
            if op <= 0:
                continue
        turning = math.cos(age * r.uniform(6, 10) + j)
        flat = abs(turning) < 0.18
        _at(d, f"coin:{flat}", _coin(flat), x, y - size / 2, size, sx=1.0 if flat else abs(turning), opacity=op)
        if not flat and turning > 0.92:
            _at(d, "star:#ffffff", _star("#ffffff"), x - size * 0.2, y - size * 0.75, size * 0.55, turn=age * 90)


def _hearts(d, t, w, h, lasts, seed, spot, amount) -> None:
    s = min(w, h)
    n = int(30 * w / s)
    for j in range(n):
        r = random.Random(seed * 71 + j)
        start = r.uniform(-1.5, max(0.0, lasts - TAIL_S - 1.5))
        age = t - start
        if age < 0:
            continue
        size = s * r.uniform(0.04, 0.08)
        fall = r.uniform(0.16, 0.26) * h
        y = -size + age * fall
        if y > h + size:
            continue
        rock = math.sin(age * r.uniform(1.6, 2.4) + j)
        x = r.uniform(0.03, 0.97) * w + rock * s * 0.05
        colour = HEARTS[j % len(HEARTS)]
        beat = 1 + 0.08 * max(0.0, math.sin(age * 7 + j)) ** 8
        _at(d, f"heart:{colour}", _heart(colour), x, y, size * beat, turn=rock * 22)


_DRAW = {"fireworks": _fireworks, "confetti": _confetti, "sparkles": _sparkles, "gems": _gems,
         "balloons": _balloons, "coins": _coins, "hearts": _hearts}
