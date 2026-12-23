"""Pond Cast's curios, each painted as itself by SprigCast (no picture files): a boot, a tin can, a rubber duck, a
message in a bottle, a treasure chest... User 2026-12-23: the rubber duck "does not look like a rubber duck" when every
curio shared one of three plain shapes.

picture(curio_id, width) gives a transparent QImage (width x width*0.6), made once per size and kept. It uses the
Blender render in store/assets/pond_cast/curios/<id>.webp (the critters' cartoon paint, made by
tools/critter_art/models/curios.py); the painters below draw in a 100 x 60 box and stand in when a render is missing.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

RENDERS = Path(__file__).resolve().parent / "store" / "assets" / "pond_cast" / "curios"

_KEPT: dict[tuple[str, int], Any] = {}


def _q():
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QLinearGradient, QPainterPath, QPen, QRadialGradient

    return QPointF, QRectF, Qt, QColor, QLinearGradient, QPainterPath, QPen, QRadialGradient


def _shade(p, rect, light: str, dark: str, angle_down: bool = True):
    """A brush lit from the top left: `light` to `dark` across `rect`."""
    QPointF, _QRectF, _Qt, QColor, QLinearGradient, *_ = _q()
    g = QLinearGradient(rect.topLeft(), rect.bottomRight() if angle_down else rect.bottomLeft())
    g.setColorAt(0.0, QColor(light))
    g.setColorAt(1.0, QColor(dark))
    return g


def _outline(p, color: str = "#2a2420", width: float = 1.4):
    _QPointF, _QRectF, Qt, QColor, _g, _pp, QPen, _r = _q()
    p.setPen(QPen(QColor(color), width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))


def _shine(p, x: float, y: float, rx: float, ry: float, alpha: int = 150) -> None:
    QPointF, _QRectF, Qt, QColor, *_ = _q()
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(255, 255, 255, alpha))
    p.drawEllipse(QPointF(x, y), rx, ry)


def rubber_duck(p) -> None:
    QPointF, QRectF, Qt, QColor, QLinearGradient, QPainterPath, QPen, QRadialGradient = _q()
    body = QPainterPath(QPointF(18, 36))  # the body: a round bottom, a tail flicked up at the back
    body.cubicTo(QPointF(16, 52), QPointF(40, 58), QPointF(62, 55))
    body.cubicTo(QPointF(80, 52), QPointF(84, 40), QPointF(76, 32))
    body.cubicTo(QPointF(70, 28), QPointF(56, 32), QPointF(44, 32))
    body.cubicTo(QPointF(32, 32), QPointF(24, 24), QPointF(12, 22))
    body.cubicTo(QPointF(12, 28), QPointF(16, 32), QPointF(18, 36))
    glow = QRadialGradient(QPointF(42, 38), 40)
    glow.setColorAt(0.0, QColor("#ffe45c"))
    glow.setColorAt(0.7, QColor("#ffc928"))
    glow.setColorAt(1.0, QColor("#e09a10"))
    _outline(p, "#9a6408", 1.6)
    p.setBrush(glow)
    p.drawPath(body)
    head = QRadialGradient(QPointF(64, 16), 18)
    head.setColorAt(0.0, QColor("#fff07a"))
    head.setColorAt(0.8, QColor("#ffc928"))
    head.setColorAt(1.0, QColor("#e09a10"))
    p.setBrush(head)
    p.drawEllipse(QPointF(66, 20), 15, 14)
    beak = QPainterPath(QPointF(78, 20))
    beak.cubicTo(QPointF(88, 18), QPointF(94, 22), QPointF(92, 25))
    beak.cubicTo(QPointF(88, 28), QPointF(82, 28), QPointF(77, 26))
    beak.closeSubpath()
    p.setBrush(_shade(p, QRectF(77, 18, 16, 10), "#ffa040", "#e0601a"))
    _outline(p, "#a04010", 1.3)
    p.drawPath(beak)
    p.drawLine(QPointF(79, 24), QPointF(91, 24))
    wing = QPainterPath(QPointF(36, 38))
    wing.cubicTo(QPointF(42, 30), QPointF(60, 32), QPointF(62, 40))
    wing.cubicTo(QPointF(56, 46), QPointF(44, 46), QPointF(36, 38))
    p.setBrush(QColor("#f5b51c"))
    _outline(p, "#b07810", 1.2)
    p.drawPath(wing)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#1e1a14"))
    p.drawEllipse(QPointF(70, 15), 2.6, 3.0)
    _shine(p, 69.2, 14, 0.9, 0.9, 230)
    _shine(p, 60, 11, 4, 2.4, 140)
    _shine(p, 30, 40, 6, 2.5, 90)
    p.setBrush(QColor(255, 140, 120, 90))  # a cheek
    p.drawEllipse(QPointF(74, 25), 3, 2)


def old_garden_boot(p, color=("#a07850", "#5a3e24")) -> None:
    QPointF, QRectF, Qt, QColor, _lg, QPainterPath, QPen, _rg = _q()
    boot = QPainterPath(QPointF(30, 6))
    boot.lineTo(QPointF(54, 6))
    boot.lineTo(QPointF(56, 34))
    boot.cubicTo(QPointF(70, 34), QPointF(88, 38), QPointF(90, 48))
    boot.lineTo(QPointF(90, 52))
    boot.lineTo(QPointF(26, 52))
    boot.lineTo(QPointF(28, 30))
    boot.closeSubpath()
    p.setBrush(_shade(p, QRectF(26, 6, 64, 46), color[0], color[1]))
    _outline(p, "#2e2014", 1.6)
    p.drawPath(boot)
    p.setBrush(QColor("#2e2218"))
    p.drawRoundedRect(QRectF(24, 50, 68, 6), 2, 2)  # the sole
    p.setBrush(QColor(0, 0, 0, 60))
    p.drawRoundedRect(QRectF(28, 4, 28, 6), 2, 2)  # the cuff
    _outline(p, "#e8dcc0", 1.1)
    for i in range(4):  # laces
        y = 16 + i * 5
        p.drawLine(QPointF(50, y), QPointF(56, y + 3))
        p.drawLine(QPointF(56, y), QPointF(50, y + 3))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(90, 150, 70, 170))  # pond weed hanging off the toe
    weed = QPainterPath(QPointF(80, 44))
    weed.cubicTo(QPointF(84, 54), QPointF(78, 58), QPointF(82, 60))
    weed.cubicTo(QPointF(76, 58), QPointF(78, 50), QPointF(76, 44))
    p.drawPath(weed)
    _shine(p, 36, 18, 3, 8, 50)
    p.setBrush(QColor(120, 190, 230, 150))  # a drip of water
    p.drawEllipse(QPointF(60, 58), 1.6, 2.2)


def lost_mitten(p) -> None:
    QPointF, QRectF, Qt, QColor, _lg, QPainterPath, QPen, _rg = _q()
    mitt = QPainterPath(QPointF(36, 50))
    mitt.lineTo(QPointF(34, 22))
    mitt.cubicTo(QPointF(34, 6), QPointF(64, 4), QPointF(66, 20))
    mitt.lineTo(QPointF(66, 26))
    mitt.cubicTo(QPointF(76, 20), QPointF(84, 28), QPointF(74, 34))
    mitt.lineTo(QPointF(66, 40))
    mitt.lineTo(QPointF(66, 50))
    mitt.closeSubpath()
    p.setBrush(_shade(p, QRectF(34, 4, 50, 46), "#f25a8a", "#a8204e"))
    _outline(p, "#5a1028", 1.5)
    p.drawPath(mitt)
    p.setBrush(QColor("#f6eef0"))
    p.drawRoundedRect(QRectF(32, 46, 37, 10), 4, 4)  # the cuff
    _outline(p, "#ffffff", 1.4)
    for i in range(3):  # a snowflake knitted in
        a = i * math.pi / 3
        p.drawLine(QPointF(50 - 6 * math.cos(a), 26 - 6 * math.sin(a)), QPointF(50 + 6 * math.cos(a), 26 + 6 * math.sin(a)))
    _shine(p, 42, 14, 3, 5, 60)


def flip_flop(p) -> None:
    QPointF, QRectF, Qt, QColor, _lg, QPainterPath, QPen, _rg = _q()
    p.save()
    p.translate(50, 30)
    p.rotate(-14)
    sole = QPainterPath()
    sole.addRoundedRect(QRectF(-40, -13, 80, 26), 13, 13)
    p.setBrush(_shade(p, QRectF(-40, -13, 80, 26), "#8fd8f0", "#3a8ab0"))
    _outline(p, "#1e4a60", 1.5)
    p.drawPath(sole)
    p.setBrush(QColor(255, 255, 255, 70))
    p.drawRoundedRect(QRectF(-36, -9, 72, 18), 9, 9)
    _outline(p, "#f25a5a", 3.2)  # the strap
    p.setBrush(Qt.BrushStyle.NoBrush)
    strap = QPainterPath(QPointF(-8, -12))
    strap.quadTo(QPointF(16, -2), QPointF(-8, 12))
    p.drawPath(strap)
    p.drawLine(QPointF(-28, 0), QPointF(2, 0))
    p.restore()


def tin_can(p) -> None:
    QPointF, QRectF, Qt, QColor, QLinearGradient, QPainterPath, QPen, _rg = _q()
    body = QRectF(32, 10, 36, 44)
    metal = QLinearGradient(QPointF(32, 0), QPointF(68, 0))
    for t, c in ((0, "#8a949c"), (0.25, "#f2f6f8"), (0.5, "#b8c2ca"), (1, "#6a747c")):
        metal.setColorAt(t, QColor(c))
    p.setBrush(metal)
    _outline(p, "#3a4248", 1.4)
    p.drawRect(body)
    p.setBrush(QColor("#d84a3a"))  # the label
    p.drawRect(QRectF(32, 20, 36, 22))
    p.setPen(QPen(QColor("#f6e6a0"), 2.2))
    p.drawLine(QPointF(38, 31), QPointF(62, 31))
    p.setBrush(metal)
    _outline(p, "#3a4248", 1.4)
    p.drawEllipse(QRectF(32, 6, 36, 8))
    p.drawEllipse(QRectF(32, 50, 36, 8))
    p.setPen(QPen(QColor(60, 66, 72, 160), 1))
    for x in range(36, 68, 4):  # ridges
        p.drawLine(QPointF(x, 11), QPointF(x, 19))


def soggy_map(p) -> None:
    QPointF, QRectF, Qt, QColor, _lg, QPainterPath, QPen, _rg = _q()
    sheet = QPainterPath(QPointF(14, 12))
    sheet.cubicTo(QPointF(40, 6), QPointF(60, 16), QPointF(86, 8))
    sheet.lineTo(QPointF(88, 48))
    sheet.cubicTo(QPointF(62, 56), QPointF(40, 46), QPointF(12, 52))
    sheet.closeSubpath()
    p.setBrush(_shade(p, QRectF(12, 6, 76, 50), "#f2e2b0", "#b89a5a"))
    _outline(p, "#6a5226", 1.4)
    p.drawPath(sheet)
    p.setPen(QPen(QColor(120, 90, 40, 120), 1))
    for x in (36, 62):  # the folds
        p.drawLine(QPointF(x, 10), QPointF(x, 52))
    p.setPen(QPen(QColor("#8a5a2a"), 1.5, Qt.PenStyle.DashLine))
    trail = QPainterPath(QPointF(22, 40))
    trail.cubicTo(QPointF(34, 20), QPointF(52, 44), QPointF(70, 24))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPath(trail)
    p.setPen(QPen(QColor("#c0302a"), 2.4))
    p.drawLine(QPointF(67, 20), QPointF(74, 28))
    p.drawLine(QPointF(74, 20), QPointF(67, 28))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(90, 140, 160, 60))  # wet blotches
    p.drawEllipse(QPointF(28, 22), 9, 6)
    p.drawEllipse(QPointF(78, 42), 7, 5)


def tangled_line(p) -> None:
    QPointF, QRectF, Qt, QColor, _lg, QPainterPath, QPen, _rg = _q()
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(QColor("#7a9aaa"), 2.2))
    for i in range(14):
        a = i * 0.9
        loop = QPainterPath(QPointF(50 + 18 * math.cos(a), 30 + 12 * math.sin(a)))
        loop.cubicTo(QPointF(50 + 26 * math.cos(a + 2), 30 + 18 * math.sin(a + 2.4)),
                     QPointF(50 + 22 * math.cos(a + 3.4), 30 + 14 * math.sin(a + 3.1)),
                     QPointF(50 + 16 * math.cos(a + 4.2), 30 + 11 * math.sin(a + 4.5)))
        p.drawPath(loop)
    p.setPen(QPen(QColor("#e8f2f6"), 1.0))
    for i in range(14):  # a lighter strand on top
        a = i * 0.9 + 0.4
        p.drawArc(QRectF(50 - 20 + 3 * math.cos(a), 30 - 13 + 2 * math.sin(a), 40, 26), int(a * 900), 1800)
    p.setPen(QPen(QColor("#7a9aaa"), 1.4))
    p.drawLine(QPointF(70, 34), QPointF(90, 50))
    p.setPen(QPen(QColor("#c8ccd2"), 1.8))  # a hook still on it
    hook = QPainterPath(QPointF(90, 44))
    hook.lineTo(QPointF(90, 54))
    hook.quadTo(QPointF(90, 58), QPointF(86, 56))
    p.drawPath(hook)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#ff5a5a"))  # and its bobber
    p.drawEllipse(QPointF(24, 44), 6, 6)
    p.setBrush(QColor("#ffffff"))
    p.drawChord(QRectF(18, 38, 12, 12), 0, 180 * 16)


def bent_spoon(p) -> None:
    QPointF, QRectF, Qt, QColor, QLinearGradient, QPainterPath, QPen, _rg = _q()
    p.save()
    p.translate(50, 30)
    p.rotate(-18)
    handle = QPainterPath(QPointF(-40, -3))
    handle.cubicTo(QPointF(-10, -6), QPointF(0, 6), QPointF(14, -2))
    handle.lineTo(QPointF(14, 3))
    handle.cubicTo(QPointF(0, 11), QPointF(-10, 0), QPointF(-40, 3))
    handle.closeSubpath()
    metal = QLinearGradient(QPointF(0, -10), QPointF(0, 10))
    metal.setColorAt(0, QColor("#f4f8fa"))
    metal.setColorAt(1, QColor("#8a949c"))
    p.setBrush(metal)
    _outline(p, "#4a545a", 1.3)
    p.drawPath(handle)
    p.drawEllipse(QRectF(12, -10, 28, 18))
    _shine(p, 22, -4, 5, 2.5, 200)
    p.restore()


def chipped_teacup(p) -> None:
    QPointF, QRectF, Qt, QColor, _lg, QPainterPath, QPen, _rg = _q()
    cup = QPainterPath(QPointF(26, 18))
    cup.lineTo(QPointF(70, 18))
    cup.cubicTo(QPointF(70, 42), QPointF(62, 52), QPointF(48, 52))
    cup.cubicTo(QPointF(34, 52), QPointF(26, 42), QPointF(26, 18))
    p.setBrush(_shade(p, QRectF(26, 18, 44, 34), "#d8f4f0", "#5fb0a8"))
    _outline(p, "#2a5a56", 1.5)
    p.drawPath(cup)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(QColor("#5fb0a8"), 4))
    p.drawArc(QRectF(64, 22, 16, 18), -90 * 16, 180 * 16)  # the handle
    _outline(p, "#2a5a56", 1.5)
    p.setBrush(QColor("#7a5a3a"))  # pond water in it
    p.drawEllipse(QRectF(26, 14, 44, 9))
    p.setBrush(QColor("#2a5a56"))
    chip = QPainterPath(QPointF(56, 14))
    chip.lineTo(QPointF(60, 19))
    chip.lineTo(QPointF(64, 14))
    p.drawPath(chip)
    p.setPen(QPen(QColor("#f2c94c"), 1.4))
    p.drawLine(QPointF(30, 36), QPointF(66, 36))  # a gold band
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(0, 0, 0, 40))
    p.drawEllipse(QRectF(24, 50, 48, 6))
    _shine(p, 34, 30, 3, 7, 110)


def broken_kite(p) -> None:
    QPointF, QRectF, Qt, QColor, _lg, QPainterPath, QPen, _rg = _q()
    kite = QPainterPath(QPointF(46, 4))
    kite.lineTo(QPointF(68, 24))
    kite.lineTo(QPointF(46, 52))
    kite.lineTo(QPointF(26, 22))
    kite.closeSubpath()
    p.setBrush(_shade(p, QRectF(26, 4, 42, 48), "#ffb0a0", "#e0503a"))
    _outline(p, "#7a2218", 1.5)
    p.drawPath(kite)
    p.setPen(QPen(QColor("#7a4a20"), 1.6))
    p.drawLine(QPointF(46, 4), QPointF(46, 52))
    p.drawLine(QPointF(26, 22), QPointF(64, 30))  # the snapped spar, bent
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(30, 40, 50, 160))  # a tear
    tear = QPainterPath(QPointF(54, 18))
    tear.lineTo(QPointF(60, 26))
    tear.lineTo(QPointF(52, 30))
    tear.closeSubpath()
    p.drawPath(tear)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(QColor("#5a5a5a"), 1.2))
    tail = QPainterPath(QPointF(46, 52))
    tail.cubicTo(QPointF(56, 56), QPointF(64, 50), QPointF(78, 56))
    p.drawPath(tail)
    for x, c in ((56, "#f2d16b"), (66, "#6bc5f2"), (76, "#8fd16a")):
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(c))
        p.drawEllipse(QPointF(x, 54), 3, 2)


def pinecone(p) -> None:
    QPointF, QRectF, Qt, QColor, _lg, QPainterPath, QPen, _rg = _q()
    _outline(p, "#3a2412", 1.2)
    for row in range(7):
        y = 10 + row * 6.5
        width = 22 * math.sin(math.pi * (row + 0.8) / 8)
        count = 3 + (row % 2)
        for i in range(count):
            x = 50 - width / 2 + (i + 0.5) * width / count
            p.setBrush(_shade(p, QRectF(x - 6, y - 5, 12, 10), "#c08a50", "#6a4220"))
            scale = QPainterPath(QPointF(x - 6, y))
            scale.quadTo(QPointF(x, y + 9), QPointF(x + 6, y))
            scale.quadTo(QPointF(x, y - 4), QPointF(x - 6, y))
            p.drawPath(scale)
    p.setPen(QPen(QColor("#5a3a1a"), 2.4))
    p.drawLine(QPointF(50, 8), QPointF(52, 2))


def message_in_a_bottle(p) -> None:
    QPointF, QRectF, Qt, QColor, QLinearGradient, QPainterPath, QPen, _rg = _q()
    p.save()
    p.translate(50, 30)
    p.rotate(-20)
    glass = QPainterPath()
    glass.addRoundedRect(QRectF(-34, -14, 50, 28), 12, 12)
    neck = QPainterPath()
    neck.addRoundedRect(QRectF(12, -6, 20, 12), 4, 4)
    glass = glass.united(neck)
    g = QLinearGradient(QPointF(0, -14), QPointF(0, 14))
    g.setColorAt(0, QColor(160, 230, 220, 170))
    g.setColorAt(1, QColor(40, 130, 130, 200))
    p.setBrush(g)
    _outline(p, "#1e5a56", 1.4)
    p.drawPath(glass)
    p.setBrush(_shade(p, QRectF(-26, -8, 30, 16), "#f6ead0", "#c8b080"))  # the rolled note
    _outline(p, "#7a6a46", 1.0)
    p.drawRoundedRect(QRectF(-26, -7, 30, 14), 6, 6)
    p.setPen(QPen(QColor("#c0302a"), 1.6))
    p.drawLine(QPointF(-12, -7), QPointF(-12, 7))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#a87a4a"))  # the cork
    p.drawRoundedRect(QRectF(30, -5, 7, 10), 2, 2)
    _shine(p, -18, -9, 12, 2.5, 120)
    p.restore()


def painted_egg(p) -> None:
    QPointF, QRectF, Qt, QColor, _lg, QPainterPath, QPen, QRadialGradient = _q()
    egg = QPainterPath(QPointF(50, 4))
    egg.cubicTo(QPointF(68, 4), QPointF(74, 40), QPointF(62, 52))
    egg.cubicTo(QPointF(56, 58), QPointF(44, 58), QPointF(38, 52))
    egg.cubicTo(QPointF(26, 40), QPointF(32, 4), QPointF(50, 4))
    glow = QRadialGradient(QPointF(44, 22), 34)
    glow.setColorAt(0, QColor("#ffe0ec"))
    glow.setColorAt(1, QColor("#e87aa0"))
    p.setBrush(glow)
    _outline(p, "#8a3456", 1.4)
    p.drawPath(egg)
    p.save()
    p.setClipPath(egg)
    p.setPen(QPen(QColor("#8fd8f0"), 3.5))
    p.setBrush(Qt.BrushStyle.NoBrush)
    zig = QPainterPath(QPointF(28, 28))
    for i in range(10):
        zig.lineTo(QPointF(30 + i * 5, 24 if i % 2 else 32))
    p.drawPath(zig)
    p.setPen(QPen(QColor("#f2d16b"), 3))
    p.drawLine(QPointF(28, 42), QPointF(74, 42))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#ffffff"))
    for x in (40, 50, 60):
        p.drawEllipse(QPointF(x, 15), 2.4, 2.4)
    p.restore()
    _shine(p, 42, 16, 3, 6, 120)


def sun_hat(p) -> None:
    QPointF, QRectF, Qt, QColor, _lg, QPainterPath, QPen, _rg = _q()
    p.setBrush(_shade(p, QRectF(8, 30, 84, 22), "#f8e090", "#c89a38"))
    _outline(p, "#7a5a18", 1.5)
    p.drawEllipse(QRectF(8, 30, 84, 22))  # the brim
    crown = QPainterPath(QPointF(30, 40))
    crown.cubicTo(QPointF(28, 10), QPointF(72, 10), QPointF(70, 40))
    crown.closeSubpath()
    p.setBrush(_shade(p, QRectF(28, 12, 44, 28), "#fcecb0", "#d8aa48"))
    p.drawPath(crown)
    p.setBrush(QColor("#e0503a"))  # the ribbon
    p.drawRect(QRectF(29, 32, 42, 6))
    p.setPen(QPen(QColor(150, 110, 40, 90), 0.8))  # straw weave
    for x in range(14, 90, 5):
        p.drawLine(QPointF(x, 36), QPointF(x + 3, 48))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#ffffff"))
    for a in range(5):  # a little flower on the band
        p.drawEllipse(QPointF(64 + 3 * math.cos(a * 1.26), 35 + 3 * math.sin(a * 1.26)), 2.2, 2.2)
    p.setBrush(QColor("#f2d16b"))
    p.drawEllipse(QPointF(64, 35), 1.6, 1.6)


def pumpkin(p) -> None:
    QPointF, QRectF, Qt, QColor, _lg, QPainterPath, QPen, QRadialGradient = _q()
    _outline(p, "#7a3010", 1.3)
    for dx, w in ((-18, 22), (18, 22), (-8, 24), (8, 24), (0, 22)):
        glow = QRadialGradient(QPointF(50 + dx - 4, 26), 26)
        glow.setColorAt(0, QColor("#ffb060"))
        glow.setColorAt(1, QColor("#d85a14"))
        p.setBrush(glow)
        p.drawEllipse(QRectF(50 + dx - w / 2, 12, w, 44))
    p.setBrush(_shade(p, QRectF(46, 2, 8, 12), "#8a9a4a", "#4a5a20"))
    _outline(p, "#3a4210", 1.2)
    stem = QPainterPath(QPointF(47, 14))
    stem.cubicTo(QPointF(46, 6), QPointF(50, 2), QPointF(56, 3))
    stem.lineTo(QPointF(55, 7))
    stem.cubicTo(QPointF(52, 7), QPointF(52, 10), QPointF(53, 14))
    stem.closeSubpath()
    p.drawPath(stem)
    p.setBrush(QColor("#6a9a3a"))
    p.drawEllipse(QRectF(56, 4, 12, 6))  # a leaf
    _shine(p, 36, 24, 2.5, 7, 80)


def snow_globe(p) -> None:
    QPointF, QRectF, Qt, QColor, _lg, QPainterPath, QPen, QRadialGradient = _q()
    p.setBrush(_shade(p, QRectF(30, 44, 40, 14), "#a87a4a", "#5a3a1a"))
    _outline(p, "#3a2412", 1.4)
    base = QPainterPath(QPointF(32, 44))
    base.lineTo(QPointF(68, 44))
    base.lineTo(QPointF(72, 57))
    base.lineTo(QPointF(28, 57))
    base.closeSubpath()
    p.drawPath(base)
    glass = QRadialGradient(QPointF(44, 18), 30)
    glass.setColorAt(0, QColor(220, 240, 255, 150))
    glass.setColorAt(1, QColor(110, 160, 210, 190))
    p.setBrush(glass)
    _outline(p, "#4a6a8a", 1.4)
    p.drawEllipse(QPointF(50, 26), 21, 21)
    p.save()
    inside = QPainterPath()
    inside.addEllipse(QPointF(50, 26), 20.3, 20.3)
    p.setClipPath(inside)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#f4f8fc"))
    p.drawEllipse(QRectF(24, 33, 52, 30))  # snow on the ground inside
    tree = QPainterPath(QPointF(50, 14))
    tree.lineTo(QPointF(58, 34))
    tree.lineTo(QPointF(42, 34))
    tree.closeSubpath()
    p.setBrush(QColor("#3a8a5a"))
    p.drawPath(tree)
    p.setBrush(QColor("#ffffff"))
    for x, y in ((38, 18), (60, 20), (44, 28), (56, 12), (62, 30), (36, 30), (50, 22)):
        p.drawEllipse(QPointF(x, y), 1.3, 1.3)
    p.restore()
    _shine(p, 40, 14, 4, 6, 120)


def pirate_coin(p) -> None:
    QPointF, QRectF, Qt, QColor, _lg, QPainterPath, QPen, QRadialGradient = _q()
    gold = QRadialGradient(QPointF(44, 22), 30)
    gold.setColorAt(0, QColor("#fff2a0"))
    gold.setColorAt(0.6, QColor("#f2c23a"))
    gold.setColorAt(1, QColor("#b07a10"))
    p.setBrush(gold)
    _outline(p, "#6a4a08", 1.6)
    p.drawEllipse(QPointF(50, 30), 24, 24)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(QColor("#b07a10"), 1.4))
    p.drawEllipse(QPointF(50, 30), 19, 19)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#8a5a08"))  # a skull and crossbones, stamped
    p.drawEllipse(QPointF(50, 26), 7, 6.5)
    p.drawRect(QRectF(46, 30, 8, 5))
    p.setPen(QPen(QColor("#8a5a08"), 2.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    p.drawLine(QPointF(40, 34), QPointF(60, 42))
    p.drawLine(QPointF(60, 34), QPointF(40, 42))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#f2c23a"))
    p.drawEllipse(QPointF(47.5, 25.5), 1.8, 1.8)
    p.drawEllipse(QPointF(52.5, 25.5), 1.8, 1.8)
    _shine(p, 40, 18, 5, 3, 140)


def ancient_pond_key(p) -> None:
    QPointF, QRectF, Qt, QColor, QLinearGradient, QPainterPath, QPen, _rg = _q()
    p.save()
    p.translate(50, 30)
    p.rotate(-12)
    brass = QLinearGradient(QPointF(0, -14), QPointF(0, 14))
    brass.setColorAt(0, QColor("#ffd890"))
    brass.setColorAt(1, QColor("#b0701a"))
    _outline(p, "#5a3408", 1.5)
    p.setBrush(brass)
    bow = QPainterPath()
    bow.addEllipse(QPointF(-28, 0), 13, 13)
    hole = QPainterPath()
    hole.addEllipse(QPointF(-28, 0), 6, 6)
    p.drawPath(bow.subtracted(hole))
    p.drawRoundedRect(QRectF(-16, -3.5, 44, 7), 3, 3)  # the shaft
    teeth = QPainterPath(QPointF(18, 3))
    for x, h in ((18, 12), (23, 8), (28, 14), (32, 6)):
        teeth.lineTo(QPointF(x, 3 + h))
        teeth.lineTo(QPointF(x + 4, 3 + h))
        teeth.lineTo(QPointF(x + 4, 3))
    teeth.closeSubpath()
    p.drawPath(teeth)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(80, 160, 140, 150))  # old green on the brass
    p.drawEllipse(QPointF(-34, 6), 4, 3)
    p.drawEllipse(QPointF(8, 1), 5, 2)
    _shine(p, -30, -8, 5, 2, 150)
    p.restore()


def golden_acorn(p) -> None:
    QPointF, QRectF, Qt, QColor, _lg, QPainterPath, QPen, QRadialGradient = _q()
    nut = QPainterPath(QPointF(32, 24))
    nut.cubicTo(QPointF(30, 46), QPointF(44, 58), QPointF(50, 58))
    nut.cubicTo(QPointF(56, 58), QPointF(70, 46), QPointF(68, 24))
    nut.closeSubpath()
    gold = QRadialGradient(QPointF(44, 34), 26)
    gold.setColorAt(0, QColor("#fff4b0"))
    gold.setColorAt(0.6, QColor("#f2c23a"))
    gold.setColorAt(1, QColor("#a8700c"))
    p.setBrush(gold)
    _outline(p, "#6a4a08", 1.5)
    p.drawPath(nut)
    cap = QPainterPath(QPointF(28, 26))
    cap.cubicTo(QPointF(28, 8), QPointF(72, 8), QPointF(72, 26))
    cap.closeSubpath()
    p.setBrush(_shade(p, QRectF(28, 8, 44, 18), "#d8a040", "#7a5010"))
    p.drawPath(cap)
    p.setPen(QPen(QColor(90, 60, 10, 150), 1))
    for x in range(32, 70, 5):  # the cap's little scales
        p.drawLine(QPointF(x, 24), QPointF(x + 3, 16))
    p.setPen(QPen(QColor("#6a4a08"), 3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    p.drawLine(QPointF(50, 11), QPointF(53, 3))
    _shine(p, 42, 36, 3, 8, 150)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(255, 255, 230, 220))  # a twinkle
    star = QPainterPath(QPointF(64, 34))
    for dx, dy in ((1.5, -1.5), (6, 0), (1.5, 1.5), (0, 6), (-1.5, 1.5), (-6, 0), (-1.5, -1.5), (0, -6)):
        star.lineTo(QPointF(64 + dx, 40 + dy))
    p.drawPath(star)


def treasure_chest(p) -> None:
    QPointF, QRectF, Qt, QColor, _lg, QPainterPath, QPen, QRadialGradient = _q()
    _outline(p, "#2e1a08", 1.5)
    lid = QPainterPath(QPointF(22, 26))  # the lid, thrown open behind
    lid.lineTo(QPointF(26, 4))
    lid.cubicTo(QPointF(40, 0), QPointF(62, 0), QPointF(74, 4))
    lid.lineTo(QPointF(78, 26))
    lid.closeSubpath()
    p.setBrush(_shade(p, QRectF(22, 0, 56, 26), "#7a4a20", "#3a2008"))
    p.drawPath(lid)
    p.setBrush(QColor("#c8982e"))
    _outline(p, "#6a4a08", 1.0)
    for x in (30, 64):
        p.drawRect(QRectF(x, 3, 6, 23))
    glow = QRadialGradient(QPointF(50, 26), 30)
    glow.setColorAt(0, QColor(255, 236, 140, 230))
    glow.setColorAt(1, QColor(255, 236, 140, 0))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(glow)
    p.drawEllipse(QPointF(50, 26), 32, 14)
    _outline(p, "#8a6008", 1.0)  # a heap of coins
    for x, y in ((28, 28), (36, 25), (44, 23), (52, 22), (60, 23), (68, 25), (72, 28), (40, 28), (48, 27),
                 (56, 27), (64, 28), (32, 30), (78, 50), (20, 52)):
        p.setBrush(QColor("#f2c23a"))
        p.drawEllipse(QPointF(x, y), 5, 3)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#e83a6a"))  # a jewel or two
    p.drawEllipse(QPointF(46, 22), 2.6, 2.6)
    p.setBrush(QColor("#3ac8e8"))
    p.drawEllipse(QPointF(62, 22), 2.2, 2.2)
    p.setBrush(_shade(p, QRectF(20, 28, 60, 28), "#a8703a", "#5a3414"))
    _outline(p, "#2e1a08", 1.5)
    p.drawRect(QRectF(20, 30, 60, 24))
    p.setBrush(QColor("#d8a838"))  # brass bands and the lock
    _outline(p, "#6a4a08", 1.2)
    for x in (28, 66):
        p.drawRect(QRectF(x, 30, 6, 24))
    p.drawRoundedRect(QRectF(45, 31, 10, 11), 2, 2)
    p.setBrush(QColor("#2e1a08"))
    p.drawEllipse(QPointF(50, 36), 1.6, 1.6)
    p.setPen(QPen(QColor(40, 20, 6, 120), 1))
    for y in (40, 47):
        p.drawLine(QPointF(20, y), QPointF(80, y))


PAINTERS = {"rubber-duck": rubber_duck, "old-garden-boot": old_garden_boot, "lost-mitten": lost_mitten,
            "flip-flop": flip_flop, "tin-can": tin_can, "soggy-map": soggy_map, "tangled-line": tangled_line,
            "bent-spoon": bent_spoon, "chipped-teacup": chipped_teacup, "broken-kite": broken_kite,
            "pinecone": pinecone, "message-in-a-bottle": message_in_a_bottle, "painted-egg": painted_egg,
            "sun-hat": sun_hat, "pumpkin": pumpkin, "snow-globe": snow_globe, "pirate-coin": pirate_coin,
            "ancient-pond-key": ancient_pond_key, "golden-acorn": golden_acorn, "treasure-chest": treasure_chest}


def picture(curio_id: str, width: int):
    """A curio's picture (QImage, transparent), width x width*0.6; None for one with no render and no painter."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage, QPainter

    render = RENDERS / f"{curio_id}.webp"
    painter = PAINTERS.get(curio_id)
    if painter is None and not render.is_file():
        return None
    width = max(16, int(width))
    key = (curio_id, width)
    image = _KEPT.get(key)
    if image is None:
        if len(_KEPT) > 12:
            _KEPT.pop(next(iter(_KEPT)))
        height = int(width * 0.6)
        image = QImage(width, height, QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(0)
        art = QImage(str(render)) if render.is_file() else QImage()
        p = QPainter(image)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        try:
            if not art.isNull():
                fit = art.scaled(width, height, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
                p.drawImage((width - fit.width()) // 2, (height - fit.height()) // 2, fit)
            elif painter is not None:
                p.scale(width / 100, height / 60)
                painter(p)
        finally:
            p.end()
        _KEPT[key] = image
    return image
