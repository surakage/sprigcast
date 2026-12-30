"""The small pictures of the top bar's holiday effects (holiday_effect.py moves them; user 2026-12-30: "add more
variety"). Each holiday and season is a short list of looks, all drawn here by code: how many of a look there are, how
it moves, and its pictures. Drawn once per effect at the bar's own size, so a tick costs the same whatever they show.
"""
from __future__ import annotations

import math
from collections.abc import Callable
from typing import NamedTuple

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPixmap

TURNS = 12  # a turning piece is drawn at this many angles once
BURST = 10  # pictures in one firework burst
LIT = 7  # the first ones show it; the rest are empty, the wait before the next
FALL, RISE, FLY, TWINKLE, POP = "fall", "rise", "fly", "twinkle", "pop"  # how a look moves


class Look(NamedTuple):
    count: int
    move: str
    frames: list[QPixmap]  # 1 = still, TURNS = its angles, BURST = a firework, anything else = wing beats


def _pixmap(w: float, h: float, ratio: float, draw: Callable[[QPainter], None]) -> QPixmap:
    pix = QPixmap(max(1, math.ceil(w * ratio)), max(1, math.ceil(h * ratio)))
    pix.setDevicePixelRatio(ratio)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    draw(p)
    p.end()
    return pix


def _turned(w: float, h: float, ratio: float, draw: Callable[[QPainter], None]) -> list[QPixmap]:
    """Drawn again at each angle (turning one small picture blurs it)."""
    frames = []
    for i in range(TURNS):
        a = 2 * math.pi * i / TURNS
        wide = w * abs(math.cos(a)) + h * abs(math.sin(a))
        high = w * abs(math.sin(a)) + h * abs(math.cos(a))

        def turned(p, turn=360 * i / TURNS, cx=wide / 2, cy=high / 2):
            p.translate(cx, cy)
            p.rotate(turn)
            p.translate(-w / 2, -h / 2)
            draw(p)
        frames.append(_pixmap(wide, high, ratio, turned))
    return frames


# Drawings: each fills a box 24 wide and 24 high --------------------------------------

def _pen(p: QPainter, color: str, width: float) -> None:
    p.setPen(QPen(QColor(color), width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    p.setBrush(Qt.BrushStyle.NoBrush)


def _fill(p: QPainter, color: str) -> None:
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(color))


def _dot(p, x, y, r, ry=None) -> None:
    p.drawEllipse(QPointF(x, y), r, ry or r)


def _path(*points, close=True) -> QPainterPath:
    """Points joined by lines; a point of 4 or 6 numbers is a curve to its last two."""
    path = QPainterPath(QPointF(*points[0]))
    for pt in points[1:]:
        if len(pt) == 2:
            path.lineTo(*pt)
        elif len(pt) == 4:
            path.quadTo(*pt)
        else:
            path.cubicTo(*pt)
    if close:
        path.closeSubpath()
    return path


def _spokes(n: int, outer: float, inner: float, turn: float = -90) -> QPainterPath:
    """A star: n points at `outer`, the notches between them at `inner`."""
    points = []
    for k in range(2 * n):
        a, r = math.radians(turn + k * 180 / n), inner if k % 2 else outer
        points.append((12 + r * math.cos(a), 12 + r * math.sin(a)))
    return _path(*points)


HEART = _path((12, 21.5), (1, 13, 1, 3, 7, 3), (10, 3, 12, 5.5, 12, 7), (12, 5.5, 14, 3, 17, 3),
              (23, 3, 23, 13, 12, 21.5))
MAPLE = _path((12, 1), (14.5, 6), (18, 4.5), (17, 10), (22.5, 9), (20.5, 12.5), (23, 14.5), (16, 17.5), (17, 20),
              (12.8, 18.8), (12.8, 23), (11.2, 23), (11.2, 18.8), (7, 20), (8, 17.5), (1, 14.5), (3.5, 12.5), (1.5, 9),
              (7, 10), (6, 4.5), (9.5, 6))
EGG = _path((12, 1), (17, 1, 20.5, 9, 20.5, 14.5), (20.5, 20, 16.5, 23, 12, 23), (7.5, 23, 3.5, 20, 3.5, 14.5),
            (3.5, 9, 7, 1, 12, 1))


def _flake(color):
    def draw(p):
        _pen(p, color, 2.1)
        for k in range(6):
            p.save()
            p.translate(12, 12)
            p.rotate(60 * k)
            p.drawLine(QPointF(0, 0), QPointF(0, -10.4))
            p.drawLine(QPointF(0, -6.2), QPointF(3, -9))
            p.drawLine(QPointF(0, -6.2), QPointF(-3, -9))
            p.restore()
    return draw


def _ball(color):
    def draw(p):
        _fill(p, color)
        _dot(p, 12, 12, 11)
    return draw


def _shape(path, color, shine=None):
    def draw(p):
        _fill(p, color)
        p.drawPath(path)
        if shine:
            _fill(p, shine)
            _dot(p, 7.5, 8, 2.2)
    return draw


def _cane(p):
    hook = QPainterPath(QPointF(16.5, 21))
    hook.lineTo(16.5, 8)
    hook.arcTo(QRectF(6.5, 3, 10, 10), 0, 180)
    p.setPen(QPen(QColor("#e33b4e"), 5.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    p.drawPath(hook)
    pen = QPen(QColor("#ffffff"), 5.4, Qt.PenStyle.CustomDashLine, Qt.PenCapStyle.FlatCap)
    pen.setDashPattern([.55, .62])
    p.setPen(pen)
    p.drawPath(hook)


def _bauble(color, band):
    def draw(p):
        _fill(p, "#d9a531")
        p.drawRect(QRectF(9.5, 1, 5, 5))
        _fill(p, color)
        _dot(p, 12, 14, 9)
        _fill(p, band)
        p.drawRect(QRectF(3.6, 12.5, 16.8, 3))
        _fill(p, "#ffffff")
        _dot(p, 8.5, 9.6, 1.7)
    return draw


def _gift(box, ribbon):
    def draw(p):
        _fill(p, box)
        p.drawRoundedRect(QRectF(2.5, 8, 19, 15), 1.5, 1.5)
        _fill(p, ribbon)
        p.drawRect(QRectF(10, 8, 4, 15))
        _dot(p, 8, 5, 4, 2.8)
        _dot(p, 16, 5, 4, 2.8)
    return draw


def _tree(p):
    _fill(p, "#8a5a34")
    p.drawRect(QRectF(10, 19, 4, 4.5))
    _fill(p, "#2f9a55")
    for top, half in ((2, 6), (7, 8), (12.5, 10)):
        p.drawPath(_path((12, top), (12 + half, top + 8), (12 - half, top + 8)))
    _fill(p, "#ffd866")
    _dot(p, 12, 3, 2.4)


def _heart_two(color, inner):
    def draw(p):
        _shape(HEART, color)(p)
        p.translate(12, 12)
        p.scale(.5, .5)
        p.translate(-12, -12)
        _shape(HEART, inner)(p)
    return draw


def _heart_balloon(color, string):
    def draw(p):
        _pen(p, string, 1.3)
        p.drawPath(_path((12, 15), (9.5, 18.5, 12, 20), (14, 21.5, 12, 23.5), close=False))
        p.translate(3, 0)
        p.scale(.75, .75)
        _shape(HEART, color, "#ffffff")(p)
    return draw


def _clover(leaves, color):
    def draw(p):
        _pen(p, "#24803f", 2)
        p.drawPath(_path((12, 12), (12.5, 18, 15.5, 22), close=False))
        for k in range(leaves):
            p.save()
            p.translate(12, 11.5)
            p.rotate((45 if leaves == 4 else 0) + 360 / leaves * k)
            p.scale(.5, .5)
            p.translate(-12, -22)
            _shape(HEART, color)(p)
            p.restore()
    return draw


def _coin(p):
    _fill(p, "#d9982a")
    _dot(p, 12, 12, 11)
    _fill(p, "#ffd34d")
    _dot(p, 12, 12, 8.6)
    _fill(p, "#d9982a")
    p.save()
    p.translate(12, 12)
    p.scale(.5, .5)
    p.translate(-12, -12)
    p.drawPath(_spokes(5, 11, 5))
    p.restore()


def _plain_coin(hole=None):
    def draw(p):
        _fill(p, "#d9982a")
        _dot(p, 12, 12, 11)
        _fill(p, "#ffd34d")
        _dot(p, 12, 12, 8.6)
        if hole:  # an old Chinese coin's square hole
            _fill(p, hole)
            p.drawRect(QRectF(8.6, 8.6, 6.8, 6.8))
        else:
            _pen(p, "#fff0b0", 2)
            p.drawArc(QRectF(6.4, 6.4, 11.2, 11.2), 100 * 16, 80 * 16)
    return draw


def _menorah(metal):
    def draw(p):
        _pen(p, metal, 1.5)
        for r in (2.6, 5.2, 7.8, 10.4):
            p.drawArc(QRectF(12 - r, 9 - r, 2 * r, 2 * r), 180 * 16, 180 * 16)
        p.drawLine(QPointF(12, 6.5), QPointF(12, 21.5))
        p.drawLine(QPointF(7.5, 22.4), QPointF(16.5, 22.4))
        for k in range(-4, 5):  # eight flames, and the middle one higher
            _fill(p, "#ffb52e")
            _dot(p, 12 + 2.6 * k, 3.4 if k == 0 else 6.6, 1.15, 2)
    return draw


def _dreidel(body, side):
    def draw(p):
        _fill(p, side)
        p.drawRoundedRect(QRectF(10.6, 1, 2.8, 7), 1.2, 1.2)
        _fill(p, body)
        p.drawPath(_path((4.5, 6.5), (19.5, 6.5), (19.5, 15.5), (12, 23.5), (4.5, 15.5)))
        _fill(p, side)
        p.drawPath(_path((15, 6.5), (19.5, 6.5), (19.5, 15.5), (12, 23.5), (15, 15.5)))
        _fill(p, "#ffffff")
        p.drawRect(QRectF(4.5, 9.4, 15, 1.8))
    return draw


def _star_of_david(color):
    def draw(p):
        p.setPen(QPen(QColor(color), 2.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.MiterJoin))
        for turn in (-90, 90):
            corners = [math.radians(turn + k) for k in (0, 120, 240)]
            p.drawPath(_path(*((12 + 9.8 * math.cos(a), 12 + 9.8 * math.sin(a)) for a in corners)))
    return draw


def _lantern(p):
    _pen(p, "#e0a21b", 1.5)
    p.drawLine(QPointF(12, .8), QPointF(12, 4))
    for x in (10.2, 12, 13.8):
        p.drawLine(QPointF(x, 18), QPointF(x, 23.2))
    _fill(p, "#e8303c")
    _dot(p, 12, 10.5, 10, 7)
    _pen(p, "#ff8a7a", 1.2)
    p.drawEllipse(QPointF(12, 10.5), 4.6, 6.4)
    _fill(p, "#ffcf4a")
    p.drawRoundedRect(QRectF(7.6, 2.8, 8.8, 2.6), 1, 1)
    p.drawRoundedRect(QRectF(7.6, 15.8, 8.8, 2.6), 1, 1)


def _envelope(p):
    _fill(p, "#d9222f")
    p.drawRoundedRect(QRectF(5, 1, 14, 22), 1.6, 1.6)
    _fill(p, "#f0505a")
    p.drawPath(_path((5, 2.5), (19, 2.5), (12, 9.5)))
    _fill(p, "#ffcf4a")
    _dot(p, 12, 12, 3.6)


def _petal(color):
    path = _path((12, 1), (21, 9, 18, 23, 12, 23), (6, 23, 3, 9, 12, 1))
    return _shape(path, color)


def _blossom(color, middle):
    def draw(p):
        _fill(p, color)
        for k in range(5):
            a = math.radians(72 * k - 90)
            _dot(p, 12 + 6.4 * math.cos(a), 12 + 6.4 * math.sin(a), 5)
        _fill(p, middle)
        _dot(p, 12, 12, 3.4)
    return draw


def _butterfly(color, edge, open_):
    def draw(p):
        for side in (-1, 1):
            p.save()
            p.translate(12, 12)
            p.scale(side * open_, 1)
            _fill(p, color)
            p.drawPath(_path((0, 0), (3, -11, 11, -11, 11.4, -6), (11.4, -1, 5, 2, 0, 0)))
            _fill(p, edge)
            p.drawPath(_path((0, 0), (6, 0, 10, 4, 8, 8), (5, 11, 1, 6, 0, 0)))
            p.restore()
        _fill(p, "#5a3b2b")
        p.drawRoundedRect(QRectF(10.9, 5.5, 2.2, 13), 1.1, 1.1)
    return draw


def _egg(body, band, dots=False):
    def draw(p):
        _shape(EGG, body)(p)
        p.setClipPath(EGG)
        _fill(p, band)
        if dots:
            for x, y in ((12, 7), (7, 12.5), (16.5, 13), (11.5, 17.5)):
                _dot(p, x, y, 2)
        else:
            p.drawRect(QRectF(0, 9, 24, 2.6))
            p.drawRect(QRectF(0, 15, 24, 2.6))
    return draw


def _bunny(fur, ear):
    def draw(p):
        for x, turn in ((8, -8), (16, 8)):
            p.save()
            p.translate(x, 7)
            p.rotate(turn)
            _fill(p, fur)
            _dot(p, 0, 0, 3, 6.6)
            _fill(p, ear)
            _dot(p, 0, .5, 1.3, 4.4)
            p.restore()
        _fill(p, fur)
        _dot(p, 12, 16.2, 8.4, 7.2)
        _fill(p, "#4a3340")
        _dot(p, 8.8, 15, 1.4)
        _dot(p, 15.2, 15, 1.4)
        _fill(p, "#ff7aa2")
        _dot(p, 12, 18, 1.5, 1.1)
    return draw


def _chick(p):
    _fill(p, "#ffd23f")
    _dot(p, 12, 13, 10)
    p.drawPath(_path((12, 4), (9, 0), (13, 2), (15, 0), (14, 5)))
    _fill(p, "#f2b01e")
    _dot(p, 3.6, 14, 2.6, 4)
    _dot(p, 20.4, 14, 2.6, 4)
    _fill(p, "#4a3340")
    _dot(p, 8.4, 11, 1.5)
    _dot(p, 15.6, 11, 1.5)
    _fill(p, "#f07f22")
    p.drawPath(_path((9.4, 13.6), (14.6, 13.6), (12, 17.4)))


def _sun(p):
    _fill(p, "#ffb52e")
    p.drawPath(_spokes(10, 11.8, 7.6))
    _fill(p, "#ffe066")
    _dot(p, 12, 12, 6.4)


def _melon(p):
    slice_ = QRectF(1, -8, 22, 26)
    for grow, color in ((0, "#2f9a55"), (2.2, "#e9f7d8"), (3.8, "#ff5566")):
        _fill(p, color)
        p.drawPie(slice_.adjusted(grow, grow, -grow, -grow), 180 * 16, 180 * 16)
    _fill(p, "#3b2230")
    for x, y in ((8, 8), (12, 10.4), (16, 8)):
        _dot(p, x, y, 1.1, 1.5)


def _beach_ball(p):
    for k, color in enumerate(("#ff5566", "#ffffff", "#3fa9f5", "#ffffff", "#ffd23f", "#ffffff")):
        _fill(p, color)
        p.drawPie(QRectF(1, 1, 22, 22), k * 60 * 16, 60 * 16)
    _fill(p, "#ffffff")
    _dot(p, 12, 12, 2.6)
    _pen(p, "#9fb2c4", 1)
    _dot(p, 12, 12, 10.9)


def _firefly(core, glow):
    def draw(p):
        for r, alpha in ((11.5, 45), (8, 85)):
            c = QColor(glow)
            c.setAlpha(alpha)
            p.setBrush(c)
            _dot(p, 12, 12, r)
        _fill(p, core)
        _dot(p, 12, 12, 4.2)
    return draw


def _oval_leaf(color, vein):
    def draw(p):
        _shape(_path((12, 1), (21, 7, 20, 16, 12, 20), (4, 16, 3, 7, 12, 1)), color)(p)
        _pen(p, vein, 1.6)
        p.drawLine(QPointF(12, 5), QPointF(12, 23))
    return draw


def _acorn(p):
    _fill(p, "#d08b45")
    p.drawPath(_path((4.5, 10), (19.5, 10), (19.5, 18, 12, 23.5), (4.5, 18, 4.5, 10)))
    _fill(p, "#8a5430")
    p.drawRoundedRect(QRectF(2.5, 5, 19, 6.6), 3.3, 3.3)
    p.drawRect(QRectF(10.8, 1, 2.4, 5))


def _pumpkin(face):
    def draw(p):
        _fill(p, "#3f8a45")
        p.drawRoundedRect(QRectF(10.4, 1, 3.4, 6), 1.2, 1.2)
        _fill(p, "#e0701c")
        _dot(p, 6.4, 14, 5.6, 8)
        _dot(p, 17.6, 14, 5.6, 8)
        _fill(p, "#ff9332")
        _dot(p, 12, 14, 6.2, 8.6)
        if face:
            _fill(p, "#43230f")
            p.drawPath(_path((5, 13), (7.4, 8.8), (9.8, 13)))
            p.drawPath(_path((14.2, 13), (16.6, 8.8), (19, 13)))
            p.drawPath(_path((5.5, 15.5), (18.5, 15.5), (17, 20, 12, 20), (7, 20, 5.5, 15.5)))
    return draw


def _ghost(body):
    def draw(p):
        _shape(_path((3.5, 22), (3.5, 11), (3.5, 1, 12, 1), (20.5, 1, 20.5, 11), (20.5, 22), (17.7, 19), (14.8, 22.5),
                     (12, 19), (9.2, 22.5), (6.3, 19)), body)(p)
        _fill(p, "#33264d")
        _dot(p, 8.8, 9.6, 1.9, 2.6)
        _dot(p, 15.2, 9.6, 1.9, 2.6)
        _dot(p, 12, 14.6, 1.5, 1.8)
    return draw


def _candy_corn(tip):
    def draw(p):
        p.setClipPath(_path((12, 1), (14, 1, 21, 19), (21.5, 23, 12, 23), (2.5, 23, 3, 19), (10, 1, 12, 1)))
        for y, h, color in ((0, 8.5, tip), (8.5, 7.5, "#ff8a1f"), (16, 8, "#ffd23f")):
            _fill(p, color)
            p.drawRect(QRectF(0, y, 24, h))
    return draw


def _wheat(p):
    _pen(p, "#c08a2e", 1.8)
    p.drawLine(QPointF(12, 6), QPointF(12, 23.5))
    _fill(p, "#f0bb4a")
    _dot(p, 12, 4, 2.3, 3.6)
    for y in (8, 12.4, 16.8):
        for side in (-1, 1):
            p.save()
            p.translate(12 + side * 3.8, y)
            p.rotate(side * 32)
            _dot(p, 0, 0, 2.3, 3.8)
            p.restore()


def _balloon(color, string):
    def draw(p):
        _pen(p, string, 1.3)
        p.drawPath(_path((12, 16), (9.5, 18.5, 12, 20), (14, 21.5, 12, 23.5), close=False))
        _fill(p, color)
        _dot(p, 12, 8.4, 6.8, 8)
        p.drawPath(_path((12, 15), (14, 18), (10, 18)))
        _fill(p, "#ffffff")
        _dot(p, 9.4, 5.4, 1.5, 2.1)
    return draw


def _streamer(color):
    def draw(p):
        _pen(p, color, 3)
        p.drawPath(_path((8, 2), (18, 5, 10, 9), (3, 13, 13, 15), (21, 17, 15, 22), close=False))
    return draw


def _bat(color, flap):
    """flap 1 = wings up, 0 = wings level."""
    tips = ((.50, .30), (.56, .12), (.58, .30), (.70, .18), (.86, .08), (1.0, .22), (.93, .42), (.86, .62), (.78, .50),
            (.70, .70), (.60, .58), (.50, .85), (.40, .58), (.30, .70), (.22, .50), (.14, .62), (.07, .42), (0.0, .22),
            (.14, .08), (.30, .18), (.42, .30), (.44, .12))
    # The wings fold toward the body's line
    points = [(x * 24, (.45 + (y - .45) * (.35 + .65 * flap) if abs(x - .5) > .1 else y) * 13.2 + 5.4) for x, y in tips]
    return _shape(_path(*points), color)


def _burst(color, spark, step):
    """One picture of a firework: a dot, then sparks that spread and go out; the last ones are empty (the wait)."""
    def draw(p):
        t = (step + 1) / 6
        if step >= LIT:
            return
        for k in range(10):
            a = math.radians(36 * k)
            c = QColor(spark if k % 2 else color)
            c.setAlphaF(min(1.0, max(0.0, 1.35 - t)))
            p.setPen(QPen(c, 2.2 - t * .9, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            far = 10.6 * math.sqrt(min(1.0, t))
            near = far * min(.85, t * .8)
            p.drawLine(QPointF(12 + near * math.cos(a), 12 + near * math.sin(a)),
                       QPointF(12 + far * math.cos(a), 12 + far * math.sin(a)))
    return draw


# What each holiday and season shows -----------------------------------------------------

def looks(effect: str, light: bool, ratio: float) -> list[Look]:
    def scaled(size: float, draw):
        def draw_small(p):
            p.scale(size / 24, size / 24)
            draw(p)
        return draw_small

    def one(size: float, draw) -> QPixmap:
        return _pixmap(size, size, ratio, scaled(size, draw))

    def still(count, size, draw, move=FALL):
        return Look(count, move, [one(size, draw)])

    def turning(count, size, draw, move=FALL):
        return Look(count, move, _turned(size, size, ratio, scaled(size, draw)))

    def beating(count, size, draws):
        return Look(count, FLY, [one(size, d) for d in draws])

    def bursts(count, size, color, spark):
        return Look(count, POP, [one(size, _burst(color, spark, i)) for i in range(BURST)])

    def star(count, size, color):  # a four-point sparkle that comes and goes in place
        return still(count, size, _shape(_spokes(4, 11.5, 3), color), TWINKLE)

    def bits(count, *colors):  # confetti
        return [Look(count, FALL, _turned(2.6, 6, ratio, lambda p, c=c: (
            p.setBrush(QColor(c)), p.drawRoundedRect(QRectF(0, 0, 2.6, 6), 1, 1)))) for c in colors]

    # Light and dark top bars: whatever is white on the dark one needs a colour on the light one
    snow, ice, string = ("#94b3cc", "#6fa3cf", "#7d8ea0") if light else ("#ffffff", "#c9e6ff", "#c3ccd6")
    white, gold = ("#b9c7d6", "#e0a21b") if light else ("#ffffff", "#ffd866")
    if effect == "snow":
        return [still(6, 3.2, _ball(snow)), still(4, 4.2, _ball(snow)), turning(4, 12.5, _flake(ice)),
                turning(4, 10, _flake(snow)), star(3, 7, ice)]
    if effect == "hanukkah":
        blue = "#2f6fe0" if light else "#6ea2ff"
        return [still(3, 19, _menorah("#b98518" if light else "#e9c25a")),
                turning(3, 14, _dreidel("#4d8dff", "#2f62c4")), turning(4, 12, _star_of_david(blue)),
                turning(3, 9.5, _plain_coin()), star(3, 8, blue), star(3, 8, "#8aa0b8" if light else "#ffffff")]
    if effect == "christmas":
        return [still(4, 3.4, _ball(snow)), turning(3, 11.5, _flake(ice)), turning(3, 16, _cane),
                still(2, 15, _bauble("#e33b4e", "#ffd866")), still(2, 15, _bauble("#2f9a55", "#ffe9b0")),
                still(2, 14, _gift("#e33b4e", "#ffd866")), still(2, 16, _tree), star(3, 9, gold)]
    if effect == "confetti":  # New Year, and Auto on the streamer's birthday
        return [*bits(2, "#f2d16b", "#5fd3b0", "#ff7aa2", "#8fb8ff", "#c9a73a" if light else "#ffffff"),
                turning(2, 14, _streamer("#ff7aa2")), turning(2, 14, _streamer("#5fd3b0")),
                still(1, 19.5, _balloon("#ff7aa2", string), RISE), still(1, 19.5, _balloon("#8f7bff", string), RISE),
                still(1, 19.5, _balloon("#ffb52e", string), RISE), star(3, 9, gold)]
    if effect == "hearts":
        return [still(4, 9, _shape(HEART, "#ff5c8a"), RISE), still(3, 11, _shape(HEART, "#ff8fb1"), RISE),
                still(3, 12.5, _heart_two("#e8395f", "#ffb3c7"), RISE),
                still(2, 19.5, _heart_balloon("#ff4d73", string), RISE), star(3, 7, "#ff8fb1" if light else "#ffd0de")]
    if effect == "lunar":  # Lunar New Year
        return [still(4, 17, _lantern), turning(3, 14, _envelope), turning(3, 10.5, _plain_coin("#a06a12")),
                turning(3, 11, _blossom("#ff9ec7", "#ffe066")), bursts(2, 24, gold, "#ff4a5e"), star(3, 8, gold)]
    if effect == "history":  # Black History Month: quiet stars
        return [star(6, 9, "#e0483e"), star(6, 9, gold), star(6, 9, "#2f9a55" if light else "#4fc47a")]
    if effect == "clovers":
        return [turning(4, 12.5, _clover(3, "#35b35d")), turning(3, 10.5, _clover(3, "#2a9450")),
                turning(3, 14.5, _clover(4, "#46c46d")), still(3, 10.5, _coin), star(3, 7, gold)]
    if effect == "petals":
        pale = "#f2a7c8" if light else "#ffe3ee"
        return [turning(4, 7, _petal("#ff9ec7")), turning(4, 6.5, _petal(pale)),
                turning(3, 12, _blossom("#ff9ec7", "#ffe066")), turning(2, 11, _blossom(pale, "#ffb52e")),
                beating(1, 15, [_butterfly("#ffa92e", "#ff7f3f", o) for o in (1, .7, .35, .7)]),
                beating(2, 14, [_butterfly("#7fb2ff", "#9b7be0", o) for o in (1, .7, .35, .7)])]
    if effect == "eggs":
        return [turning(2, 12.5, _egg("#b78cff", "#ffe28a")), turning(2, 12.5, _egg("#6fcfb0", "#ffffff", dots=True)),
                turning(2, 12.5, _egg("#ff9ec0", "#8fd0ff")), turning(2, 12.5, _egg("#ffd866", "#ff7aa2", dots=True)),
                still(2, 16, _bunny("#c9b8c6" if light else "#ffffff", "#ff9ec0")), still(2, 14, _chick)]
    if effect == "summer":
        return [turning(3, 15, _sun), still(3, 15, _melon), turning(3, 14, _beach_ball),
                still(6, 10.5, _firefly("#e8a400" if light else "#fff6b0", "#ffc93c"), TWINKLE)]
    if effect == "fireworks":  # Independence Day
        blue = "#2f6fe0" if light else "#6ea2ff"
        five = _spokes(5, 11.5, 5)
        return [turning(3, 10.5, _shape(five, "#e8394c")), turning(3, 10.5, _shape(five, white)),
                turning(3, 10.5, _shape(five, blue)), bursts(2, 27, "#ff4a5e", gold), bursts(2, 27, blue, white),
                bursts(1, 27, gold, "#ff4a5e")]
    if effect == "leaves":
        return [turning(3, 12.5, _shape(MAPLE, "#e2702a")), turning(3, 11.5, _shape(MAPLE, "#c9471f")),
                turning(2, 11, _shape(MAPLE, "#e8a62c")), turning(2, 11.5, _oval_leaf("#ffb347", "#a8631b")),
                turning(2, 10.5, _oval_leaf("#a8b84a", "#66752a")), turning(3, 12, _acorn)]
    if effect == "bats":  # Halloween
        color = "#5b3d8f" if light else "#a98bf0"
        flaps = (1.0, .6, .2, .6)
        return [beating(3, 15, [_bat(color, f) for f in flaps]), beating(2, 18.5, [_bat(color, f) for f in flaps]),
                still(3, 15, _pumpkin(True)), still(3, 15, _ghost("#b6a9d6" if light else "#f4f0ff"), RISE),
                turning(3, 11, _candy_corn("#d9c49c" if light else "#fff3dc"))]
    if effect == "veterans":  # Veterans Day: quiet stars
        five = _spokes(5, 11.5, 5)
        blue = "#2f6fe0" if light else "#6ea2ff"
        return [still(6, 10.5, _shape(five, c), TWINKLE) for c in ("#e8394c", white, blue)]
    if effect == "thanksgiving":
        return [turning(3, 12.5, _shape(MAPLE, "#e2702a")), turning(2, 11.5, _shape(MAPLE, "#c9471f")),
                turning(2, 11.5, _oval_leaf("#ffb347", "#a8631b")), still(3, 15, _pumpkin(False)),
                turning(2, 16, _wheat), turning(2, 12, _acorn)]
    return []
