"""SprigCast's own little line icons, drawn instead of emoji or font symbols.

Emoji look different on every PC (and come in full colour on Windows), so every icon the app shows is drawn
here in one style: thin rounded strokes on a 24 x 24 grid, the same look as the source icons in Build.
The sprig is the logo's two leaves on a stem, filled, so it reads at any size.

    paint_icon(painter, rect, "lock", colour)   # draw into a rect
    icon("search")                              # a QIcon for a button or menu (sharp on high-DPI screens)
"""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBitmap, QColor, QIcon, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QPolygonF, QRegion, QTransform
# At import, on the main thread: imported lazily, its first icon could load it while a worker thread imported av,
# and two PySide imports at once crashed the test run now and then (shiboken's import hook).
from PySide6.QtSvg import QSvgRenderer

from sprigcast.app import bevel, icon_pack, lift, theme


def _leaf(p: QPainter, base: QPointF, tip: QPointF, bulge: float) -> None:
    """A filled leaf from base to tip, fattest in the middle; bulge > 0 bows it to the left of base->tip."""
    dx, dy = tip.x() - base.x(), tip.y() - base.y()
    nx, ny = -dy, dx  # normal
    a = QPointF(base.x() + dx * 0.25 + nx * bulge, base.y() + dy * 0.25 + ny * bulge)
    b = QPointF(base.x() + dx * 0.8 + nx * bulge * 0.9, base.y() + dy * 0.8 + ny * bulge * 0.9)
    c = QPointF(base.x() + dx * 0.75 - nx * bulge * 0.55, base.y() + dy * 0.75 - ny * bulge * 0.55)
    d = QPointF(base.x() + dx * 0.2 - nx * bulge * 0.55, base.y() + dy * 0.2 - ny * bulge * 0.55)
    path = QPainterPath(base)
    path.cubicTo(a, b, tip)
    path.cubicTo(c, d, base)
    p.fillPath(path, p.pen().color())


def _gear(p: QPainter) -> None:
    p.drawEllipse(QPointF(12, 12), 3, 3)
    path = QPainterPath()
    teeth = 8
    for i in range(teeth * 2):
        angle = math.pi * 2 * i / (teeth * 2) - math.pi / 2
        r_out = 8.5 if i % 2 == 0 else 6.6
        for j, off in enumerate((-0.17, 0.17)):
            point = QPointF(12 + math.cos(angle + off) * r_out, 12 + math.sin(angle + off) * r_out)
            if i == 0 and j == 0:
                path.moveTo(point)
            else:
                path.lineTo(point)
    path.closeSubpath()
    p.drawPath(path)


def _sprig(p: QPainter) -> None:
    pen = p.pen()
    pen.setWidthF(2.0)
    p.setPen(pen)
    stem = QPainterPath(QPointF(12, 21))
    stem.cubicTo(QPointF(12, 16), QPointF(11, 12), QPointF(12, 7.5))
    p.drawPath(stem)
    _leaf(p, QPointF(12, 12.5), QPointF(20.5, 6), 0.42)
    _leaf(p, QPointF(11.7, 16), QPointF(3.5, 11), -0.42)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(pen.color())
    p.drawEllipse(QPointF(12, 5.2), 1.9, 1.9)  # the bud at the top, like the logo's dot


def _draw(p: QPainter, name: str) -> None:
    """Draw `name` on the 24 x 24 grid with the current pen."""
    P = QPointF
    if name == "sprig":
        _sprig(p)
    elif name == "bloom":  # five round petals around a centre
        for i in range(5):
            angle = math.pi * 2 * i / 5 - math.pi / 2
            p.drawEllipse(P(12 + math.cos(angle) * 5, 12 + math.sin(angle) * 5), 3.6, 3.6)
        p.drawEllipse(P(12, 12), 1.6, 1.6)
    elif name == "leaf":
        _leaf(p, P(5, 19), P(19.5, 4.5), 0.42)
    elif name in ("gear", "gear-line"):  # gear-line: the outline, never the pack's solid one (Sound's small gear)
        if name == "gear-line":  # a finer line, so its teeth still read at 14-16 px
            pen = p.pen()
            pen.setWidthF(pen.widthF() * 0.72)
            p.setPen(pen)
        _gear(p)
    elif name == "search":
        p.drawEllipse(P(10.5, 10.5), 6, 6)
        p.drawLine(P(15, 15), P(20, 20))
    elif name in ("lock", "unlock"):
        p.drawRoundedRect(QRectF(5, 11, 14, 10), 2.5, 2.5)
        shackle = QPainterPath(P(8, 11))
        shackle.lineTo(P(8, 7.5))
        shackle.cubicTo(P(8, 2.5), P(16, 2.5), P(16, 7.5))
        if name == "lock":
            shackle.lineTo(P(16, 11))
        p.drawPath(shackle)
        p.drawLine(P(12, 15), P(12, 17))
    elif name == "link":  # two rounded chain links on a slant
        p.save()
        p.translate(12, 12)
        p.rotate(-45)
        p.drawRoundedRect(QRectF(-9.5, -3.2, 10, 6.4), 3.2, 3.2)
        p.drawRoundedRect(QRectF(-0.5, -3.2, 10, 6.4), 3.2, 3.2)
        p.restore()
    elif name == "key":
        p.drawEllipse(P(8, 12), 4, 4)
        p.drawLine(P(12, 12), P(21, 12))
        p.drawLine(P(18, 12), P(18, 15.5))
        p.drawLine(P(21, 12), P(21, 15))
    elif name == "upload":  # signal bars
        for i, h in enumerate((5, 9, 13)):
            x = 6 + i * 6
            p.drawLine(P(x, 19), P(x, 19 - h))
    elif name == "monitor":
        p.drawRoundedRect(QRectF(3.5, 4.5, 17, 11.5), 2, 2)
        p.drawLine(P(12, 16), P(12, 19.5))
        p.drawLine(P(8, 19.5), P(16, 19.5))
    elif name == "picture":  # a framed picture, hill and sun (the Image pop-up's title, mockup 48)
        p.drawRoundedRect(QRectF(3.5, 5, 17, 14), 2.5, 2.5)
        hill = QPainterPath(P(4.5, 17.5))
        hill.lineTo(P(9.5, 12))
        hill.lineTo(P(13, 15.5))
        hill.lineTo(P(15.5, 13))
        hill.lineTo(P(19.5, 17.5))
        p.drawPath(hill)
        p.drawEllipse(QRectF(14, 7.5, 3, 3))
    elif name == "film":  # a screen with a play mark (the Video File pop-up's title, mockup 48)
        p.drawRoundedRect(QRectF(3.5, 5, 17, 14), 2.5, 2.5)
        tri = QPainterPath(P(10.5, 9))
        tri.lineTo(P(15, 12))
        tri.lineTo(P(10.5, 15))
        tri.closeSubpath()
        p.drawPath(tri)
    elif name == "face":  # a round face (the PNGtuber pop-up's title, mockup 51)
        p.drawEllipse(QRectF(4, 4, 16, 16))
        p.drawEllipse(P(9.3, 10.5), 0.6, 0.6)
        p.drawEllipse(P(14.7, 10.5), 0.6, 0.6)
        p.drawArc(QRectF(8.5, 11, 7, 5), 200 * 16, 140 * 16)
    elif name == "upload-arrow":  # an arrow up onto a line: drop or pick a picture (mockup 51)
        p.drawLine(P(12, 16), P(12, 5))
        head = QPainterPath(P(7.5, 9.5))
        head.lineTo(P(12, 5))
        head.lineTo(P(16.5, 9.5))
        p.drawPath(head)
        p.drawLine(P(6, 19.5), P(18, 19.5))
    elif name == "globe":  # the Browser pop-up's title (mockup 48)
        p.drawEllipse(QRectF(4, 4, 16, 16))
        p.drawEllipse(QRectF(8.5, 4, 7, 16))
        p.drawLine(P(4, 12), P(20, 12))
    elif name == "reload":  # a round arrow: load the page again (Browser's Source card, mockup 48)
        p.drawArc(QRectF(5, 5, 14, 14), 60 * 16, 290 * 16)
        head = QPainterPath(P(15.5, 3.5))
        head.lineTo(P(19, 6.5))
        head.lineTo(P(15, 8.5))
        p.drawPath(head)
    elif name == "hand":  # a pointing finger: click and type in the page (Browser's Interact, mockup 48)
        hand = QPainterPath(P(10, 13))
        hand.lineTo(P(10, 5.5))
        hand.arcTo(QRectF(10, 4, 3, 3), 180, -180)
        hand.lineTo(P(13, 11))
        hand.lineTo(P(17, 12))
        hand.quadTo(P(18.5, 12.5), P(18, 14.5))
        hand.lineTo(P(17, 18))
        hand.quadTo(P(16.5, 20), P(14.5, 20))
        hand.lineTo(P(11.5, 20))
        hand.quadTo(P(10, 20), P(9, 18.5))
        hand.lineTo(P(6.5, 15))
        hand.quadTo(P(6, 13.5), P(7.5, 13.2))
        hand.lineTo(P(10, 15))
        p.drawPath(hand)
    elif name == "phone":  # a phone upright, its speaker slot at the top (Phone Screen's tiles, mockup 47)
        p.drawRoundedRect(QRectF(7, 3, 10, 18), 2.5, 2.5)
        p.drawLine(P(10.5, 5.8), P(13.5, 5.8))
    elif name == "mic":
        p.drawRoundedRect(QRectF(9, 3, 6, 11), 3, 3)
        p.drawArc(QRectF(5.5, 6, 13, 11), 180 * 16, 180 * 16)
        p.drawLine(P(12, 17), P(12, 20.5))
    elif name == "camera":
        p.drawRoundedRect(QRectF(3, 6.5, 12.5, 11), 2.5, 2.5)
        tri = QPainterPath(P(15.5, 10.5))
        tri.lineTo(P(21, 7.5))
        tri.lineTo(P(21, 16.5))
        tri.lineTo(P(15.5, 13.5))
        p.drawPath(tri)
    elif name == "disk":  # a drive with a light
        p.drawRoundedRect(QRectF(3.5, 8, 17, 9), 2.5, 2.5)
        p.drawLine(P(7, 12.5), P(12, 12.5))
        p.drawPoint(P(17, 12.5))
    elif name == "bolt":
        path = QPainterPath(P(13.5, 3))
        for x, y in ((6, 13.5), (11.5, 13.5), (10.5, 21), (18, 10.5), (12.5, 10.5)):
            path.lineTo(P(x, y))
        path.closeSubpath()
        p.drawPath(path)
    elif name == "panel":  # a window with a side panel
        p.drawRoundedRect(QRectF(3.5, 5, 17, 14), 2.5, 2.5)
        p.drawLine(P(14.5, 5), P(14.5, 19))
    elif name == "plus":
        p.drawLine(P(12, 5), P(12, 19))
        p.drawLine(P(5, 12), P(19, 12))
    elif name == "minus":
        p.drawLine(P(5, 12), P(19, 12))
    elif name == "pencil":  # a pencil on a slant: edit
        path = QPainterPath(P(5, 19))
        path.lineTo(P(5.6, 15.2))
        path.lineTo(P(15.6, 5.2))
        path.lineTo(P(18.8, 8.4))
        path.lineTo(P(8.8, 18.4))
        path.closeSubpath()
        p.drawPath(path)
        p.drawLine(P(13.4, 7.4), P(16.6, 10.6))
    elif name in ("flip-h", "flip-v"):  # two shapes mirrored over a dotted line: Flip (user 2026-12-22, small screens)
        p.save()
        if name == "flip-v":
            p.translate(24, 0)
            p.rotate(90)
        ink = p.pen().color()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(ink)
        for y in (4, 8, 12, 16, 20):  # the mirror line, as dots: it stays crisp at 16-20 px
            p.drawEllipse(P(12, y), 0.95, 0.95)
        line = QPen(ink, 1.6)
        line.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        p.setPen(line)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPolygon(QPolygonF([P(8.4, 6.5), P(8.4, 17.5), P(2.6, 17.5)]))
        p.setBrush(ink)
        p.drawPolygon(QPolygonF([P(15.6, 6.5), P(15.6, 17.5), P(21.4, 17.5)]))
        p.restore()
    elif name == "swap":  # two arrows passing: switch together (Link)
        p.drawLine(P(4, 8.5), P(19, 8.5))
        p.drawPolyline([P(15.5, 5), P(19, 8.5), P(15.5, 12)])
        p.drawLine(P(20, 15.5), P(5, 15.5))
        p.drawPolyline([P(8.5, 12), P(5, 15.5), P(8.5, 19)])
    elif name == "compass":
        p.drawEllipse(P(12, 12), 8.5, 8.5)
        needle = QPainterPath(P(15.5, 8.5))
        needle.lineTo(P(13, 13))
        needle.lineTo(P(8.5, 15.5))
        needle.lineTo(P(11, 11))
        needle.closeSubpath()
        p.drawPath(needle)
    elif name == "trash":  # a bin with a lid
        p.drawLine(P(4.5, 7), P(19.5, 7))
        p.drawLine(P(9.5, 7), P(10, 4.5))
        p.drawLine(P(10, 4.5), P(14, 4.5))
        p.drawLine(P(14, 4.5), P(14.5, 7))
        bin_ = QPainterPath(P(6.5, 7))
        bin_.lineTo(P(7.5, 19.5))
        bin_.lineTo(P(16.5, 19.5))
        bin_.lineTo(P(17.5, 7))
        p.drawPath(bin_)
        p.drawLine(P(10.5, 10.5), P(10.5, 16))
        p.drawLine(P(13.5, 10.5), P(13.5, 16))
    elif name == "folder":
        path = QPainterPath(P(3.5, 17.5))
        for x, y in ((3.5, 6.5), (9, 6.5), (11, 8.5), (20.5, 8.5), (20.5, 17.5)):
            path.lineTo(P(x, y))
        path.closeSubpath()
        p.drawPath(path)
    elif name in ("volume-on", "volume-off"):
        # (user 2026-12-04 "change the style of the icon for mute and unmute") a solid rounded speaker; playing:
        # two bold sound waves; muted: a slash across it
        ink = p.pen().color()
        body = QPainterPath()
        body.addRoundedRect(QRectF(3, 8.5, 5.5, 7), 1.6, 1.6)
        cone = QPainterPath(P(7, 9))
        cone.lineTo(P(12.2, 4.6))
        cone.quadTo(P(13.6, 3.6), P(13.6, 5.4))
        cone.lineTo(P(13.6, 18.6))
        cone.quadTo(P(13.6, 20.4), P(12.2, 19.4))
        cone.lineTo(P(7, 15))
        cone.closeSubpath()
        p.save()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(ink)
        p.drawPath(body.united(cone))
        p.restore()
        pen = QPen(p.pen())
        pen.setWidthF(pen.widthF() * 1.15)
        p.setPen(pen)
        if name == "volume-on":
            p.drawArc(QRectF(12.5, 8.5, 5.5, 7), -55 * 16, 110 * 16)
            p.drawArc(QRectF(12.5, 5, 9.5, 14), -55 * 16, 110 * 16)
        else:
            p.drawLine(P(16.5, 9.5), P(21, 14.5))
            p.drawLine(P(21, 9.5), P(16.5, 14.5))
    elif name in ("speaker", "speaker-off"):
        body = QPainterPath(P(4, 9.5))
        for x, y in ((8, 9.5), (13, 5), (13, 19), (8, 14.5), (4, 14.5)):
            body.lineTo(P(x, y))
        body.closeSubpath()
        p.drawPath(body)
        if name == "speaker":
            p.drawArc(QRectF(11.5, 8, 6, 8), -60 * 16, 120 * 16)
            p.drawArc(QRectF(11.5, 5, 9, 14), -60 * 16, 120 * 16)
        else:
            p.drawLine(P(16, 9.5), P(21, 14.5))
            p.drawLine(P(21, 9.5), P(16, 14.5))
    elif name == "gamepad":  # a controller: rounded body, d-pad, two buttons
        body = QPainterPath(P(7, 7.5))
        body.lineTo(P(17, 7.5))
        body.cubicTo(P(21, 7.5), P(22, 18.5), P(19, 18.5))
        body.cubicTo(P(17, 18.5), P(16.5, 15.5), P(14.5, 15.5))
        body.lineTo(P(9.5, 15.5))
        body.cubicTo(P(7.5, 15.5), P(7, 18.5), P(5, 18.5))
        body.cubicTo(P(2, 18.5), P(3, 7.5), P(7, 7.5))
        p.drawPath(body)
        p.drawLine(P(6, 11.5), P(10, 11.5))
        p.drawLine(P(8, 9.5), P(8, 13.5))
        p.drawPoint(P(15.5, 10.5))
        p.drawPoint(P(17.5, 12.5))
    elif name == "keyboard":
        p.drawRoundedRect(QRectF(3, 6.5, 18, 11), 2.5, 2.5)
        for x in (7, 10, 13, 16):
            p.drawPoint(P(x, 10))
        for x in (8.5, 11.5, 14.5):
            p.drawPoint(P(x, 12.75))
        p.drawLine(P(9, 15.5), P(15, 15.5))
    elif name == "shutter":  # a ring with a dot: take a screenshot
        p.drawEllipse(P(12, 12), 8, 8)
        p.setBrush(p.pen().color())
        p.drawEllipse(P(12, 12), 3.5, 3.5)
    elif name == "chat":  # a speech bubble with a tail
        bubble = QPainterPath(P(7, 5))
        bubble.lineTo(P(17, 5))
        bubble.cubicTo(P(19.5, 5), P(20.5, 6), P(20.5, 8.5))
        bubble.lineTo(P(20.5, 13))
        bubble.cubicTo(P(20.5, 15.5), P(19.5, 16.5), P(17, 16.5))
        bubble.lineTo(P(10, 16.5))
        bubble.lineTo(P(6, 20))
        bubble.lineTo(P(6.5, 16.4))
        bubble.cubicTo(P(4.5, 16), P(3.5, 15), P(3.5, 13))
        bubble.lineTo(P(3.5, 8.5))
        bubble.cubicTo(P(3.5, 6), P(4.5, 5), P(7, 5))
        p.drawPath(bubble)
    elif name == "note":  # two notes on a beam
        p.drawEllipse(P(7, 17.5), 2.6, 2.1)
        p.drawEllipse(P(17, 15.5), 2.6, 2.1)
        p.drawLine(P(9.6, 17.3), P(9.6, 6.5))
        p.drawLine(P(19.6, 15.3), P(19.6, 4.5))
        p.drawLine(P(9.6, 6.5), P(19.6, 4.5))
    elif name == "trophy":  # a cup with handles on a stand
        cup = QPainterPath(P(7, 4.5))
        cup.lineTo(P(17, 4.5))
        cup.lineTo(P(17, 9))
        cup.cubicTo(P(17, 12.5), P(14.5, 14.5), P(12, 14.5))
        cup.cubicTo(P(9.5, 14.5), P(7, 12.5), P(7, 9))
        cup.closeSubpath()
        p.drawPath(cup)
        p.drawArc(QRectF(3.5, 6, 4.5, 5), 90 * 16, 180 * 16)
        p.drawArc(QRectF(16, 6, 4.5, 5), -90 * 16, 180 * 16)
        p.drawLine(P(12, 14.5), P(12, 18))
        p.drawLine(P(8, 19.5), P(16, 19.5))
    elif name == "ball":  # a ball with seams
        p.drawEllipse(P(12, 12), 8, 8)
        p.drawLine(P(4, 12), P(20, 12))
        p.drawArc(QRectF(6.5, 4, 11, 16), 60 * 16, 60 * 16)
        p.drawArc(QRectF(6.5, 4, 11, 16), -120 * 16, 60 * 16)
        p.drawArc(QRectF(1, 4, 11, 16), -60 * 16, 120 * 16)
        p.drawArc(QRectF(12, 4, 11, 16), 120 * 16, 120 * 16)
    elif name == "broadcast":  # a dot sending waves both ways
        p.setBrush(p.pen().color())
        p.drawEllipse(P(12, 12), 2, 2)
        p.setBrush(Qt.BrushStyle.NoBrush)
        for r in (5, 8.5):
            p.drawArc(QRectF(12 - r, 12 - r, 2 * r, 2 * r), -45 * 16, 90 * 16)
            p.drawArc(QRectF(12 - r, 12 - r, 2 * r, 2 * r), 135 * 16, 90 * 16)
    elif name == "record":  # a ring with a filled centre
        p.drawEllipse(P(12, 12), 8, 8)
        p.setBrush(p.pen().color())
        p.drawEllipse(P(12, 12), 4, 4)
    elif name == "landscape":
        p.drawRoundedRect(QRectF(3, 6.5, 18, 11), 2, 2)
    elif name == "portrait":
        p.drawRoundedRect(QRectF(7.5, 3, 9, 18), 2, 2)
    elif name == "dual":  # a wide and a tall canvas side by side
        p.drawRoundedRect(QRectF(2.5, 8, 12, 8), 1.6, 1.6)
        p.drawRoundedRect(QRectF(16, 4.5, 6, 15), 1.6, 1.6)
    elif name == "clip":  # a clapperboard: save the last few seconds
        p.drawRoundedRect(QRectF(4, 9.5, 16, 10.5), 2, 2)
        p.drawLine(P(4, 9.5), P(19, 5.5))
        p.drawLine(P(9, 8.2), P(11, 10))
        p.drawLine(P(14, 6.9), P(16, 8.6))
    elif name == "heart":
        path = QPainterPath(P(12, 19.5))
        path.cubicTo(P(6, 15.5), P(3.5, 12), P(3.5, 9))
        path.cubicTo(P(3.5, 6), P(5.8, 4.5), P(8, 4.5))
        path.cubicTo(P(9.8, 4.5), P(11.2, 5.6), P(12, 7.2))
        path.cubicTo(P(12.8, 5.6), P(14.2, 4.5), P(16, 4.5))
        path.cubicTo(P(18.2, 4.5), P(20.5, 6), P(20.5, 9))
        path.cubicTo(P(20.5, 12), P(18, 15.5), P(12, 19.5))
        p.drawPath(path)
    elif name == "tree":  # a round crown on a trunk
        p.drawLine(P(12, 21), P(12, 13.5))
        p.drawLine(P(12, 16.5), P(14.5, 14))
        p.drawEllipse(P(12, 9), 6.5, 6)
    elif name == "paw":  # a pad and four toes
        p.drawEllipse(P(12, 15.5), 4.2, 3.6)
        for x, y in ((6.2, 10.5), (9.6, 6.8), (14.4, 6.8), (17.8, 10.5)):
            p.drawEllipse(P(x, y), 1.8, 2.1)
    elif name == "chevron-down":
        path = QPainterPath(P(7, 10))
        path.lineTo(P(12, 15))
        path.lineTo(P(17, 10))
        p.drawPath(path)
    elif name == "chevron-left":
        path = QPainterPath(P(14, 7))
        path.lineTo(P(9, 12))
        path.lineTo(P(14, 17))
        p.drawPath(path)
    elif name == "chevron-right":  # (Petal plugins10) opens a row's own page
        path = QPainterPath(P(10, 7))
        path.lineTo(P(15, 12))
        path.lineTo(P(10, 17))
        p.drawPath(path)
    elif name == "safe-zone":  # a tall phone with the clear middle marked: where the app's buttons stay off
        p.drawRoundedRect(QRectF(6.5, 3, 11, 18), 2.5, 2.5)
        p.drawLine(P(9, 7.5), P(15, 7.5))
        p.drawLine(P(9, 16.5), P(13, 16.5))
    elif name == "pop-out":  # an arrow leaving up and right: open in its own window (V1 mockup 10)
        p.drawLine(P(7, 17), P(17, 7))
        path = QPainterPath(P(9.5, 7))
        path.lineTo(P(17, 7))
        path.lineTo(P(17, 14.5))
        p.drawPath(path)
    elif name == "chevron-up":
        path = QPainterPath(P(7, 14))
        path.lineTo(P(12, 9))
        path.lineTo(P(17, 14))
        p.drawPath(path)
    elif name == "warning":  # a rounded triangle with a mark: something needs a look
        path = QPainterPath(P(12, 4))
        path.lineTo(P(21, 19.5))
        path.lineTo(P(3, 19.5))
        path.closeSubpath()
        p.drawPath(path)
        p.drawLine(P(12, 10), P(12, 13.5))
        p.drawPoint(P(12, 16.6))
    elif name == "clock":  # waiting or starting
        p.drawEllipse(P(12, 12), 8, 8)
        p.drawLine(P(12, 12), P(12, 7.5))
        p.drawLine(P(12, 12), P(15.2, 13.8))
    elif name == "ban":  # a circle with a slash: banned
        p.drawEllipse(P(12, 12), 8, 8)
        p.drawLine(P(6.4, 17.6), P(17.6, 6.4))
    elif name == "moon":  # asleep
        path = QPainterPath()
        path.addEllipse(P(12, 12), 8, 8)
        bite = QPainterPath()
        bite.addEllipse(P(16.5, 8.5), 6.8, 6.8)
        p.drawPath(path.subtracted(bite))
    elif name == "plug":  # unplugged
        p.drawRoundedRect(QRectF(7, 8, 10, 7), 2, 2)
        p.drawLine(P(10, 8), P(10, 4))
        p.drawLine(P(14, 8), P(14, 4))
        p.drawLine(P(12, 15), P(12, 20))
    elif name == "eye":  # shown (Preview on a canvas's right-click card)
        path = QPainterPath(P(3, 12))
        path.quadTo(P(12, 4), P(21, 12))
        path.quadTo(P(12, 20), P(3, 12))
        p.drawPath(path)
        p.drawEllipse(P(12, 12), 2.6, 2.6)
    elif name == "eye-off":  # hidden here
        path = QPainterPath(P(3, 12))
        path.quadTo(P(12, 4), P(21, 12))
        path.quadTo(P(12, 20), P(3, 12))
        p.drawPath(path)
        p.drawEllipse(P(12, 12), 2.6, 2.6)
        p.drawLine(P(5, 19), P(19, 5))
    elif name == "sliders":  # filters on it
        for x, knob in ((7, 9), (12, 15), (17, 8)):
            p.drawLine(P(x, 4.5), P(x, 19.5))
            p.save()
            p.setBrush(p.pen().color())
            p.drawEllipse(P(x, knob), 2, 2)
            p.restore()
    elif name == "tune":  # two sliders lying down, their knobs apart: a sound's filters (V1 mockup 10)
        for y, knob in ((8.5, 15), (15.5, 9)):
            p.drawLine(P(4.5, y), P(knob - 2.6, y))
            p.drawLine(P(knob + 2.6, y), P(19.5, y))
            p.drawEllipse(P(knob, y), 2.6, 2.6)
    elif name == "menu":  # three lines: the menus (Version 1's menu button)
        for y in (7, 12, 17):
            p.drawLine(P(5, y), P(19, y))
    elif name == "close":
        p.drawLine(P(6.5, 6.5), P(17.5, 17.5))
        p.drawLine(P(17.5, 6.5), P(6.5, 17.5))
    elif name in FILTER_ICONS:
        _filter_icon(p, name)
    else:  # anything unknown: a small dot
        p.drawEllipse(P(12, 12), 2, 2)


def _filter_icon(p: QPainter, name: str) -> None:
    """One icon per video filter (the Filters window's list and Add filter menu)."""
    P = QPointF
    if name == "spin":  # an arrow going round
        p.drawArc(QRectF(3.5, 3.5, 17, 17), 40 * 16, 290 * 16)
        p.drawLine(P(19.6, 3.8), P(19.6, 8.6))
        p.drawLine(P(19.6, 8.6), P(14.8, 8.6))
    elif name == "curtain":  # a filled block
        p.save()
        p.setBrush(p.pen().color())
        p.drawRoundedRect(QRectF(4.5, 4.5, 15, 15), 3, 3)
        p.restore()
    elif name == "mist":  # drifting haze
        for y, x0, x1 in ((8, 3.5, 16), (13, 6, 20.5), (18, 3.5, 13)):
            p.drawLine(P(x0, y), P(x1, y))
        p.drawArc(QRectF(14, 4.5, 5, 5), -90 * 16, 270 * 16)
    elif name in ("greenscreen", "backdrop"):  # a person in a frame; dashed frame for a removed background
        if name == "backdrop":
            pen = p.pen()
            pen.setDashPattern([1.6, 1.4])
            p.save()
            p.setPen(pen)
            p.drawRoundedRect(QRectF(3, 4, 18, 16), 3, 3)
            p.restore()
        else:
            p.drawRoundedRect(QRectF(3, 4, 18, 16), 3, 3)
        p.drawEllipse(P(12, 10), 2.6, 2.6)
        p.drawArc(QRectF(7.5, 15.5, 9, 9), 0, 180 * 16)
    elif name == "tone":  # sliders lying down
        for y, knob in ((6, 15.5), (12, 9), (18, 17)):
            p.drawLine(P(4, y), P(20, y))
            p.save()
            p.setBrush(QColor(theme.PANEL))
            p.drawEllipse(P(knob, y), 2.2, 2.2)
            p.restore()
    elif name == "colorcut":  # an eyedropper
        p.drawLine(P(13.5, 4.5), P(19.5, 10.5))  # its collar
        tube = QPainterPath(P(15, 6))
        tube.lineTo(P(6.5, 14.5))
        tube.lineTo(P(4.5, 19.5))
        tube.lineTo(P(9.5, 17.5))
        tube.lineTo(P(18, 9))
        p.drawPath(tube)
    elif name == "lightcut":  # half a sun
        p.drawEllipse(P(12, 12), 4.3, 4.3)
        p.save()
        p.setBrush(p.pen().color())
        p.drawPie(QRectF(7.7, 7.7, 8.6, 8.6), 90 * 16, 180 * 16)
        p.restore()
        for i in range(8):
            a = math.pi * 2 * i / 8
            p.drawLine(P(12 + math.cos(a) * 7.2, 12 + math.sin(a) * 7.2), P(12 + math.cos(a) * 9, 12 + math.sin(a) * 9))
    elif name == "mood":  # a painter's palette
        path = QPainterPath(P(12, 3.5))
        path.cubicTo(P(6.5, 3.5), P(3.5, 7.5), P(3.5, 12))
        path.cubicTo(P(3.5, 17), P(7.5, 20.5), P(12, 20.5))
        path.cubicTo(P(13.5, 20.5), P(14, 19), P(13.2, 17.8))
        path.cubicTo(P(12.2, 16.3), P(13, 14.5), P(15, 14.5))
        path.lineTo(P(17, 14.5))
        path.cubicTo(P(19.2, 14.5), P(20.5, 12.8), P(20.5, 10.5))
        path.cubicTo(P(20.5, 6.5), P(16.5, 3.5), P(12, 3.5))
        p.drawPath(path)
        p.save()
        c = p.pen().color()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(c)
        for x, y in ((8, 11.5), (10, 7.5), (14.5, 7.5)):
            p.drawEllipse(P(x, y), 1.3, 1.3)
        p.restore()
    elif name == "freeze":  # a snowflake
        for i in range(3):
            a = math.pi / 2 + math.pi * i / 3
            dx, dy = math.cos(a) * 9, math.sin(a) * 9
            p.drawLine(P(12 - dx, 12 - dy), P(12 + dx, 12 + dy))
        for sign in (-1, 1):
            y = 12 + sign * 9
            p.drawLine(P(9.5, y - sign * 2.2), P(12, y - sign * 0.3))
            p.drawLine(P(14.5, y - sign * 2.2), P(12, y - sign * 0.3))
    elif name == "glow":  # a four-point sparkle and a small one
        star = QPainterPath(P(11, 3))
        for x, y in ((12.8, 8.4), (18.5, 10.5), (12.8, 12.6), (11, 18), (9.2, 12.6), (3.5, 10.5), (9.2, 8.4)):
            star.lineTo(P(x, y))
        star.closeSubpath()
        p.drawPath(star)
        small = QPainterPath(P(18.5, 14.5))
        for x, y in ((19.4, 17.1), (21.5, 18), (19.4, 18.9), (18.5, 21.5), (17.6, 18.9), (15.5, 18), (17.6, 17.1)):
            small.lineTo(P(x, y))
        small.closeSubpath()
        p.drawPath(small)
    elif name == "mosaic":  # four blocks
        for x, y in ((3.5, 3.5), (13.5, 3.5), (3.5, 13.5), (13.5, 13.5)):
            p.drawRoundedRect(QRectF(x, y, 7, 7), 1.5, 1.5)
    elif name == "drift":  # arrows passing each other
        p.drawLine(P(3.5, 8), P(18, 8))
        p.drawLine(P(18, 8), P(14.5, 4.5))
        p.drawLine(P(20.5, 16), P(6, 16))
        p.drawLine(P(6, 16), P(9.5, 19.5))
    elif name == "shadow":  # a square with its shadow
        p.drawRoundedRect(QRectF(3.5, 3.5, 12.5, 12.5), 3, 3)
        path = QPainterPath(P(20, 8))
        path.lineTo(P(20, 17))
        path.cubicTo(P(20, 18.8), P(18.8, 20), P(17, 20))
        path.lineTo(P(8, 20))
        p.drawPath(path)
    elif name == "frame":  # a round cut-out in a frame
        p.drawRoundedRect(QRectF(3.5, 3.5, 17, 17), 4, 4)
        p.drawEllipse(P(12, 12), 4.8, 4.8)
    elif name == "crisp":  # a cut gem
        path = QPainterPath(P(12, 3))
        for x, y in ((20, 11.5), (12, 21), (4, 11.5)):
            path.lineTo(P(x, y))
        path.closeSubpath()
        p.drawPath(path)
        p.drawLine(P(4, 11.5), P(20, 11.5))
    elif name == "prism":  # a triangle of glass, light going in and fanning out
        path = QPainterPath(P(12, 4))
        for x, y in ((20, 19), (4, 19)):
            path.lineTo(P(x, y))
        path.closeSubpath()
        p.drawPath(path)
        p.drawLine(P(2.5, 13.5), P(8.3, 12))
        p.drawLine(P(15.8, 11.2), P(21.5, 9))
        p.drawLine(P(16.7, 13), P(21.5, 13))
    elif name == "tilt":  # a card leaned away: near edge tall, far edge short
        path = QPainterPath(P(4.5, 4))
        for x, y in ((19.5, 7.5), (19.5, 16.5), (4.5, 20)):
            path.lineTo(P(x, y))
        path.closeSubpath()
        p.drawPath(path)
    elif name == "hang":  # a sloth hanging from a branch: the branch, two arms, a round body
        p.drawLine(P(3, 4.5), P(21, 4.5))
        p.drawLine(P(8.5, 4.5), P(9.5, 9.5))
        p.drawLine(P(15.5, 4.5), P(14.5, 9.5))
        p.drawEllipse(P(12, 14.5), 5, 5)
    elif name == "outline":  # a dashed ring
        pen = p.pen()
        pen.setCapStyle(Qt.PenCapStyle.FlatCap)
        pen.setDashPattern([1.7, 1.5])
        p.save()
        p.setPen(pen)
        p.drawEllipse(P(12, 12), 8, 8)
        p.restore()


FILTER_ICONS = ("spin", "curtain", "mist", "greenscreen", "backdrop", "tone", "colorcut", "lightcut", "mood", "freeze",
                "glow", "mosaic", "drift", "shadow", "frame", "crisp", "outline", "prism", "tilt", "hang")

NAMES = ("sprig", "bloom", "leaf", "gear", "search", "lock", "unlock", "link", "key", "upload", "monitor", "mic",
         "camera", "disk", "bolt", "panel", "plus", "pencil", "compass", "folder", "trash", "speaker", "speaker-off",
         "gamepad", "keyboard", "shutter", "chat", "note", "trophy", "ball", "broadcast", "record", "landscape",
         "portrait", "dual", "clip", "heart", "tree", "paw", "chevron-down", "chevron-up", "chevron-left", "chevron-right", "minus", "swap", "warning", "clock", "moon", "plug", "eye", "eye-off", "sliders", "tune", "close", "menu", "pop-out", "safe-zone", "phone", "picture", "film", "globe", "reload", "hand", "face", "upload-arrow") + FILTER_ICONS


def paint_icon(p: QPainter, r: QRectF, name: str, colour: str | QColor | None = None, width: float = 1.9) -> None:
    """Draw icon `name` centred in `r` (square-ish), in `colour` (default: the normal text colour).
    Its box starts on a whole pixel, so lines land on the same pixels every time (crisper)."""
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    side = min(r.width(), r.height())
    p.translate(round(r.center().x() - side / 2), round(r.center().y() - side / 2))
    p.scale(side / 24, side / 24)
    pen = QPen(QColor(colour or theme.TEXT), width * 24 / max(side, 1))  # `width` screen pixels at any size
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    _draw(p, name)
    p.restore()


def _gear_path() -> QPainterPath:
    """The pack's rounded gear (eight soft teeth on a disc, a hole in the middle), on the 24 x 24 grid."""
    gear = QPainterPath()
    gear.addEllipse(QPointF(12, 12), 6.6, 6.6)
    tooth = QPainterPath()
    tooth.addRoundedRect(QRectF(10.2, 2.8, 3.6, 4.5), 1.1, 1.1)
    for i in range(8):
        turn = QTransform().translate(12, 12).rotate(45 * i).translate(-12, -12)
        gear = gear.united(turn.map(tooth))
    hole = QPainterPath()
    hole.addEllipse(QPointF(12, 12), 2.7, 2.7)
    return gear.subtracted(hole)


def paint_pack(p: QPainter, r: QRectF, name: str, mode: str, colour: str = "#ffffff", edge: str = "#000000",
               bold: bool = False) -> None:
    """Draw the icon pack's `name` (icon_pack.PATHS) in `r`: mode "line" in `colour`, "tile" white with `edge` lines."""
    if name == "gear":  # solid: white on a tile, `colour` on a button
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.translate(r.x(), r.y())
        p.scale(r.width() / 24, r.height() / 24)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#ffffff" if mode == "tile" else colour))
        p.drawPath(_gear_path())
        p.restore()
        return
    QSvgRenderer(icon_pack.svg(name, mode, colour, edge, bold)).render(p, r)


def pixmap(name: str, colour: str | QColor | None = None, size: int = 18, ratio: float = 2.0) -> QPixmap:
    pix = QPixmap(int(size * ratio), int(size * ratio))
    pix.setDevicePixelRatio(ratio)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    if name.startswith("outline:"):  # (user 12-26) a pack drawing as plain outlines, one weight (menus, lists)
        drawn = name[8:]
        if drawn == "gear":  # the pack's gear is solid: its outline
            paint_icon(p, QRectF(0, 0, size, size), "gear-line", colour)
        else:
            paint_pack(p, QRectF(0, 0, size, size), drawn, "outline", QColor(colour or theme.TEXT).name())
    elif name.startswith("pack:"):  # any of the pack's own names, drawn as a line icon
        paint_pack(p, QRectF(0, 0, size, size), name[5:], "line", QColor(colour or theme.TEXT).name())
    elif name in icon_pack.APP_NAMES:  # Version 1: the icon pack's drawing
        paint_pack(p, QRectF(0, 0, size, size), icon_pack.APP_NAMES[name], "line", QColor(colour or theme.TEXT).name())
    else:
        paint_icon(p, QRectF(0, 0, size, size), name, colour)
    p.end()
    return pix


_cache: dict[tuple, QIcon] = {}


RATIOS = (1.0, 1.25, 1.5, 1.75, 2.0, 2.5, 3.0)  # one picture per common scale (100-300%), so Qt never stretches
# one: a 2x picture shrunk to 150% is what made the top bar's icons look soft (PC, 2026-11-20)


def _screen_ratios() -> tuple[float, ...]:
    """The scales of the screens attached now (and 100%), each as the nearest of RATIOS: a picture for each of those
    only. All seven for every icon was 16 s of the window standing still the first time a bloom's menu opened on a
    slow PC (Mikedog151, build 38, 2026-12-03). A screen added later at another scale gets its own (the key)."""
    from PySide6.QtGui import QGuiApplication

    try:
        found = {min(RATIOS, key=lambda r: abs(r - screen.devicePixelRatio())) for screen in QGuiApplication.screens()}
    except Exception:  # noqa: BLE001 (no app yet: every scale)
        return RATIOS
    return tuple(sorted(found | {1.0}))


def icon(name: str, colour: str | QColor | None = None, size: int = 18, greyed: str | QColor | None = None) -> QIcon:
    """A QIcon of `name`, drawn once per colour (and `greyed`: its look while switched off)."""
    grey = QColor(greyed).name(QColor.NameFormat.HexArgb) if greyed is not None else None
    key = (name, QColor(colour or theme.TEXT).name(QColor.NameFormat.HexArgb), size, grey)
    # The greyed one is kept too: drawn afresh for every tile each time the Filters window filled, it froze the
    # window for 6 s on a slow PC (Ubuntu test PC, build 33, row 201).
    ratios = _screen_ratios()
    key += (ratios,)
    if key not in _cache:
        made = QIcon()
        for ratio in ratios:
            made.addPixmap(pixmap(name, colour, size, ratio))
            if greyed is not None:
                made.addPixmap(pixmap(name, greyed, size, ratio), QIcon.Mode.Disabled)
        _cache[key] = made
        _made[made.cacheKey()] = (name, colour, size, greyed, made)  # (held: its key is never handed on)
    return _cache[key]


# (restyle.py) each icon icon() drew, by its cache key: a new theme draws the open windows' icons again in its colors.
# The icon is held with it, so Qt never hands its key to another icon.
_made: dict[int, tuple] = {}


def forget_colors() -> None:
    """A new theme: icons are drawn again on their next ask (their colors were the old theme's)."""
    for key in [k for k in _cache if k and k[0] != "tile"]:
        del _cache[key]
    _made.clear()


def recolor_widget(widget, mapping: dict[str, str], made_before: dict[int, tuple] | None = None) -> None:
    """A button's icon, drawn by icon() in a color the new theme changed, drawn again in the new color.
    `made_before`: _made as it was before the new look began (an icon drawn since can be handed an old key)."""
    getter = getattr(widget, "icon", None)
    if getter is None or not callable(getter) or not hasattr(widget, "setIcon"):
        return
    try:
        current = getter()
    except TypeError:
        return
    if not isinstance(current, QIcon) or current.isNull():
        return
    made = (made_before if made_before is not None else _made).get(current.cacheKey())
    if made is None:
        return
    name, colour, size, greyed = made[:4]
    old = QColor(colour or theme.TEXT).name().lower() if colour is not None else None
    new_colour = mapping.get(old, colour) if old else None  # None: the theme's TEXT, read afresh
    old_grey = QColor(greyed).name().lower() if greyed is not None else None
    new_grey = mapping.get(old_grey, greyed) if old_grey else None
    if colour is not None and new_colour == colour and new_grey == greyed:
        return
    widget.setIcon(icon(name, new_colour, size, new_grey))


def greyed(widget) -> bool:
    """A switched-off 3D button's icon in the off ink (a white or dark drawing hardly showed on its quiet grey).
    True when the icon changed."""
    current = widget.icon()
    made = _made.get(current.cacheKey()) if not current.isNull() else None
    if made is None or made[3] is not None:
        return False
    widget.setIcon(icon(made[0], made[1], made[2], theme.OFF_INK))
    return True


TILE_RADIUS = 0.31  # of the tile's side, as the mockups' 8 px on 26


_tiles: dict = {}


def tile_pixmap(name: str, kind: str, size: int, ratio: float, bold: bool = False, glow: bool = True,
                ledge: bool = False) -> QPixmap:
    """tile_pixmap, kept: the lists draw one per row on every paint. ledge: a tile you press (press_tile_icon)."""
    key = (name, kind, size, ratio, bold, glow, ledge)
    if key not in _tiles:
        _tiles[key] = _tile_pixmap(name, kind, size, ratio, bold, glow, ledge)
    return _tiles[key]


def paint_bubble_tile(p: QPainter, r: QRectF, top: str, bottom: str, edge: str, ratio: float = 1.0,
                      bold: bool = False, glow: bool = True, ledge: bool = False) -> None:
    """(user 2026-12-04 "the icons need a make over ... it does not feel clean and looks fuzzy") A leaf's tile in the
    raised bubble look of the app's buttons: its colour shaded top to bottom, a crisp darker rim one screen pixel
    wide on whole screen pixels (no soft half-pixel edge at 125% or 150%), a soft light glow over the top half and
    a hair of shade along the bottom. The same in Dark and Light."""
    hair = 1.0 / max(1.0, ratio)  # one screen pixel
    rim = max(1, round(1.5 * ratio)) / max(1.0, ratio) if bold else hair  # bold: a firmer edge, still on whole pixels
    box = QRectF(r.x() + rim / 2, r.y() + rim / 2, r.width() - rim, r.height() - rim)
    radius = r.width() * TILE_RADIUS
    if not glow:
        # (user 2026-12-04 "why do they still look like they have a glow") a button's tile as the buttons are: its
        # colour evenly, a light shade just inside the edge (theme.pearl_fill), the dark rim; no lit cap or line
        # (user 2026-12-24 "along with the icons give them life as well") lit like the buttons: lighter through the
        # top, its colour through the body, a darker ledge at the foot, a lit hairline inside the top edge and the
        # firm dark rim. Drawn once per size into the tile cache, so it costs nothing per paint.
        lit = QLinearGradient(box.topLeft(), box.bottomLeft())  # (Petal: the tile's light shade to its middle shade)
        lit.setColorAt(0, QColor(top))
        lit.setColorAt(1, QColor(bottom))
        p.setPen(QPen(QColor(edge), rim))
        p.setBrush(lit)
        p.drawRoundedRect(box, radius, radius)
        if ledge:  # (user 2026-12-24: no hard band) a tile you press: its rim deeper along the foot, its shadow
            p.save()
            p.setClipRect(QRectF(box.x() - rim, box.center().y() + box.height() * 0.2, box.width() + 2 * rim, box.height()))
            p.setPen(QPen(QColor(edge).darker(170), rim))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(box, radius, radius)
            p.restore()
        p.setPen(QPen(QColor(255, 255, 255, 140), 1.5 * hair))  # the light line inside the top
        p.drawLine(QPointF(box.x() + radius * 0.85, box.y() + rim + hair),
                   QPointF(box.right() - radius * 0.85, box.y() + rim + hair))
        p.setBrush(Qt.BrushStyle.NoBrush)
        return
    shade = QLinearGradient(r.topLeft(), r.bottomLeft())
    shade.setColorAt(0, QColor(top))
    shade.setColorAt(1, QColor(bottom))
    p.setBrush(shade)
    p.setPen(QPen(QColor(edge), rim))
    p.drawRoundedRect(box, radius, radius)
    # the glow: a lighter cap over the top half, fading out by the middle (the pearl buttons' lit top)
    cap = QRectF(box.x() + rim + hair / 2, box.y() + rim + hair / 2, box.width() - 2 * rim - hair, box.height() * 0.52)
    glow = QLinearGradient(cap.topLeft(), cap.bottomLeft())
    glow.setColorAt(0, QColor(255, 255, 255, 110))
    glow.setColorAt(1, QColor(255, 255, 255, 0))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(glow)
    p.drawRoundedRect(cap, radius * 0.8, radius * 0.8)
    # a thin lit line just inside the top edge, and a hair of shade inside the bottom: the raised look
    p.setPen(QPen(QColor(255, 255, 255, 120), hair))
    p.drawLine(QPointF(box.x() + radius, box.y() + 1.5 * hair), QPointF(box.right() - radius, box.y() + 1.5 * hair))
    p.setPen(QPen(QColor(0, 0, 0, 55), hair))
    p.drawLine(QPointF(box.x() + radius, box.bottom() - 1.5 * hair), QPointF(box.right() - radius, box.bottom() - 1.5 * hair))
    p.setBrush(Qt.BrushStyle.NoBrush)


# (Petal's 3D buttons, BUTTONS3D-SPEC.md) the faces of the panel heads' small square buttons; other kinds: their own mix
PRESS_FACE = {"green": "#2fc376", "yellow": "#f2c615", "orange": "#ff6e25", "blue": "#408cf6"}
DARK_INK_ON = ("yellow",)


def _press_tile(p: QPainter, name: str, kind: str, size: int, ratio: float) -> None:
    """(user 2026-12-29 "whole button 3d but the icon line art style") a small square button: its colour with the 3D
    finish, a short shadow under it, and the plain line icon in white (dark on yellow), its drawing in the middle."""
    top, bottom, edge = icon_pack.TILE[kind]
    own = theme.colors_in_use == "default" and PRESS_FACE.get(kind)
    face = own or theme.mix(top, bottom, 0.7)
    box = QRectF(1, 0.5, size - 2, size - 2)
    radius = box.width() * TILE_RADIUS
    p.setPen(Qt.PenStyle.NoPen)
    r, g, b, a = lift.steps(theme.mode_in_use, size)[0]
    p.setBrush(QColor(r, g, b, a))
    p.drawRoundedRect(box.translated(0, 1.5), radius, radius)
    lit = QLinearGradient(box.topLeft(), box.bottomLeft())
    lit.setColorAt(0, QColor(theme.mix(face, "#ffffff", theme.LIT)))
    lit.setColorAt(1, QColor(theme.mix(face, "#000000", theme.SHADED)))
    p.setBrush(lit)
    p.drawRoundedRect(box, radius, radius)
    bevel.paint(p, box, radius)
    ink = "#3a2f00" if kind in DARK_INK_ON else "#ffffff"
    drawn = icon_pack.APP_NAMES.get(name, name)
    glyph = round(size * 0.66 * ratio) / ratio
    line = pixmap("plus" if drawn == "add" else "outline:" + drawn, ink, glyph, ratio)
    dx, dy = ink_offset(line)
    p.drawPixmap(QPointF(box.center().x() - glyph / 2 - dx, box.center().y() - glyph / 2 - dy), line)


def ink_offset(pix: QPixmap) -> tuple[float, float]:
    """How far a drawing's middle sits from its box's middle, in screen-independent pixels: many icons sit a little
    to one side of their 24 x 24 box, and a button should centre what is seen."""
    image = pix.toImage()
    box = QRegion(QBitmap.fromImage(image.createAlphaMask())).boundingRect()
    if box.isEmpty():
        return 0.0, 0.0
    ratio = pix.devicePixelRatio()
    return ((box.x() + box.width() / 2 - image.width() / 2) / ratio,
            (box.y() + box.height() / 2 - image.height() / 2) / ratio)


def _tile_pixmap(name: str, kind: str, size: int, ratio: float, bold: bool = False, glow: bool = True,
                 ledge: bool = False) -> QPixmap:
    """Icon style B (the Version 1 icon pack): the icon in white with dark lines on a rounded tile of its own colour
    (`kind`: an icon_pack.TILE name), shaded top to bottom with a lit top edge. The same in Dark and Light."""
    top, bottom, edge = icon_pack.TILE[kind]
    pix = QPixmap(round(size * ratio), round(size * ratio))
    pix.setDevicePixelRatio(ratio)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    if ledge and not bevel.flat():
        _press_tile(p, name, kind, size, ratio)
        p.end()
        return pix
    if bold:  # (user 2026-12-04 "give them the darker outline so they pop") the leaf tiles: a deeper, firmer edge
        edge = QColor(edge).darker(135).name()
    paint_bubble_tile(p, QRectF(0, 0, size, size), top, bottom, edge, ratio, bold, glow, ledge)
    glyph = round(size * 0.62 * ratio) / ratio  # the glyph's box on whole screen pixels too, so its lines stay sharp
    at = round((size - glyph) / 2 * ratio) / ratio
    paint_pack(p, QRectF(at, at, glyph, glyph), icon_pack.APP_NAMES.get(name, name), "tile", edge=edge, bold=bold)
    p.end()
    return pix


def _screen_ratios() -> tuple[float, ...]:
    """The pixel ratios of the screens there are (and 1): a tile is drawn only for those. All seven possible ones
    for every tile made opening a window take seconds on a slow Linux PC (Lichen, V1 build 10: 4 of 5 freezes)."""
    from PySide6.QtGui import QGuiApplication

    try:
        found = {round(float(screen.devicePixelRatio()), 2) for screen in QGuiApplication.screens()}
    except Exception:  # noqa: BLE001 (no screens yet: the usual two)
        found = {2.0}
    return tuple(sorted({1.0, *found}))


def tile_icon(name: str, kind: str | None = None, size: int = 20, bold: bool = True) -> QIcon:
    """A QIcon of the pack's `name` on its tile (tile_pixmap), in `kind`'s colour (default: the icon's own).
    (user 2026-12-04 "the same dark shadow border around the edge and able to pop more") every tile wears the leaf
    tiles' deeper, firmer rim, so the small ones don't look flat."""
    kind = kind or icon_pack.KIND[icon_pack.APP_NAMES.get(name, name)]
    key = ("tile", name, kind, size, bold)
    if key not in _cache:
        made = QIcon()
        for ratio in _screen_ratios():  # buttons: no glow, as every button (patch 86)
            made.addPixmap(tile_pixmap(name, kind, size, ratio, bold, glow=False))
        _cache[key] = made
    return _cache[key]


def press_tile_icon(name: str, kind: str | None = None, size: int = 20, bold: bool = True) -> QIcon:
    """tile_icon for a button: the same tile on its ledge, so a ledge always means "press me" (Petal 415)."""
    kind = kind or icon_pack.KIND[icon_pack.APP_NAMES.get(name, name)]
    key = ("press-tile", name, kind, size, bold)
    if key not in _cache:
        made = QIcon()
        for ratio in _screen_ratios():
            made.addPixmap(tile_pixmap(name, kind, size, ratio, bold, glow=False, ledge=True))
        _cache[key] = made
    return _cache[key]


def toggle_tile_icon(name: str, kind: str, size: int = 22) -> QIcon:
    """A tile you switch on and off (a checkable button): `kind`'s colour while on, the grey "off" tile while off
    or not ready yet, as the place tiles do (platform_logos.toggle_icon)."""
    key = ("toggle-tile", name, kind, size)
    if key not in _cache:
        made = QIcon()
        for ratio in _screen_ratios():
            on, off = (tile_pixmap(name, k, size, ratio, True, glow=False) for k in (kind, "off"))
            for mode in (QIcon.Mode.Normal, QIcon.Mode.Active, QIcon.Mode.Selected, QIcon.Mode.Disabled):
                made.addPixmap(on, mode, QIcon.State.On)
                made.addPixmap(off, mode, QIcon.State.Off)
        _cache[key] = made
    return _cache[key]

