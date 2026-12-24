"""A season built into a card's own parts (user 2026-12-24: the first seasonal art "feel detached ... not like
actually a part of it"). Nothing is laid on top as a sticker: the season is the card's edge (snow lying along its
top and round its corners, icicles under its foot, a lace edge), its title bar (a woven pattern), the ring round a
viewer's picture (a wreath, a frosted ring) and its progress bar (candy stripes, ice, a heart at its tip).

All of it is painted from shapes, a few dozen at most per card, and only when the card is painted again.
"""
from __future__ import annotations

import math
import random

ROOM = 9.0  # how far a season's edge reaches past the card (the card's box keeps this much room round it)

# What each season does to each part. A season that isn't here keeps its drawn topper and corner piece.
PARTS: dict[str, dict[str, str]] = {
    "christmas": {"top": "snow", "bar": "candy", "ring": "wreath", "pattern": "knit", "hang": "lights"},
    "winter": {"top": "snow", "foot": "icicles", "bar": "ice", "ring": "frost", "pattern": "nordic"},
    "valentines": {"edge": "lace", "bar": "heart", "ring": "hearts", "pattern": "hearts"},
}


def part(season, name: str) -> str:
    return PARTS.get(getattr(season, "id", ""), {}).get(name, "") if season is not None else ""


def built_in(season) -> bool:
    return getattr(season, "id", "") in PARTS


def _c(colour: str, alpha: float = 1.0):
    from PySide6.QtGui import QColor

    c = QColor(colour)
    c.setAlphaF(alpha)
    return c


def _radius(look, h: float) -> float:
    if look.corners in ("square", "pixel", "cut"):
        return 0.0
    return min(look.corner(h * 0.3, h), h / 2)


# Under the card ------------------------------------------------------------------------------------------

def under(p, season, shape, x: float, y: float, w: float, h: float, look) -> None:
    """Drawn before the card's fill: what shows past its edge."""
    if part(season, "edge") == "lace":
        _lace(p, shape, season)


def _lace(p, shape, season) -> None:
    """A lace edge: small scallops all the way round the card, half of each under it, a pinhole in each."""
    from PySide6.QtCore import QPointF, Qt

    length = shape.length()
    count = max(8, round(length / 15.0))
    p.save()
    p.setPen(Qt.PenStyle.NoPen)
    for i in range(count):
        at = shape.pointAtPercent(i / count)
        p.setBrush(_c("#ffe3ec"))
        p.drawEllipse(at, 7.2, 7.2)
    p.restore()
    p.save()
    for i in range(count):  # the pinholes sit just outside the card's edge
        t = i / count
        at = shape.pointAtPercent(t)
        ahead = shape.pointAtPercent((t + 0.002) % 1.0)
        dx, dy = ahead.x() - at.x(), ahead.y() - at.y()
        n = math.hypot(dx, dy) or 1.0
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(_c(season.accent))
        p.drawEllipse(QPointF(at.x() + dy / n * 4.2, at.y() - dx / n * 4.2), 1.5, 1.5)
    p.restore()


# On the card's edge --------------------------------------------------------------------------------------

def edge(p, season, x: float, y: float, w: float, h: float, look) -> None:
    """Drawn over the card's border (and again over a title bar): the snow along its top, the icicles under it."""
    if part(season, "top") == "snow":
        _snow(p, x, y, w, _radius(look, h))
    if part(season, "foot") == "icicles":
        _icicles(p, x, y + h, w, _radius(look, h))


def _snow(p, x: float, y: float, w: float, r: float) -> None:
    """Snow lying on the card: it follows the top edge and wraps down round both corners, deeper in the middle
    of each drift, with a drip here and there. Its foot is the card's own edge, so it reads as lying on it."""
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QPainterPath, QPainterPathStroker, QPen

    top = QPainterPath()
    top.moveTo(QPointF(x, y + r * 0.9 + 6))
    top.lineTo(QPointF(x, y + r))
    if r > 0:
        top.arcTo(QRectF(x, y, 2 * r, 2 * r), 180, -90)
    top.lineTo(QPointF(x + w - r, y))
    if r > 0:
        top.arcTo(QRectF(x + w - 2 * r, y, 2 * r, 2 * r), 90, -90)
    top.lineTo(QPointF(x + w, y + r * 0.9 + 6))
    stroker = QPainterPathStroker()
    stroker.setWidth(7.0)
    stroker.setCapStyle(Qt.PenCapStyle.RoundCap)
    stroker.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    snow = stroker.createStroke(top)
    rnd = random.Random(int(w) * 7 + 3)
    at = x + r * 0.5
    while at < x + w - r * 0.5:  # the drifts: soft mounds of different sizes along the top
        size = rnd.uniform(5.0, 8.5)
        mound = QPainterPath()
        mound.addEllipse(QPointF(at, y - size * 0.18), size * 1.7, size)
        snow = snow.united(mound)
        at += size * rnd.uniform(1.6, 2.6)
    at = x + r + rnd.uniform(10, 40)
    while at < x + w - r - 10:  # a few drips over the edge
        drop = rnd.uniform(5.0, 10.0)
        drip = QPainterPath()
        drip.addRoundedRect(QRectF(at - 2.6, y, 5.2, drop), 2.6, 2.6)
        snow = snow.united(drip)
        at += rnd.uniform(46, 120)
    snow = snow.simplified()
    p.save()
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(_c("#b9d6ee"))
    p.drawPath(snow.translated(0, 1.6))  # its shaded underside
    p.setBrush(_c("#ffffff"))
    p.drawPath(snow)
    p.setPen(QPen(_c("#dcebf7"), 1.2))
    rnd = random.Random(int(w) * 5 + 1)
    for _ in range(max(2, int(w / 110))):  # a few soft glints
        gx = rnd.uniform(x + r, x + w - r)
        p.drawLine(QPointF(gx, y - 2.5), QPointF(gx + 5, y - 3.2))
    p.restore()


def _icicles(p, x: float, foot: float, w: float, r: float) -> None:
    """Icicles hanging from the card's foot, as from an eave: long and short, a light line down each."""
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QPainterPath, QPen

    rnd = random.Random(int(w) * 11 + 5)
    p.save()
    at = x + r + 4
    while at < x + w - r - 6:
        wide = rnd.uniform(5.0, 8.0)
        long = rnd.choice((4.0, 5.5, 7.0, 8.8))
        ice = QPainterPath()
        ice.moveTo(QPointF(at, foot - 1.0))
        ice.lineTo(QPointF(at + wide, foot - 1.0))
        ice.quadTo(QPointF(at + wide * 0.6, foot + long * 0.5), QPointF(at + wide / 2, foot + long))
        ice.quadTo(QPointF(at + wide * 0.4, foot + long * 0.5), QPointF(at, foot - 1.0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(_c("#bfe3ff"))
        p.drawPath(ice)
        p.setPen(QPen(_c("#ffffff"), 1.1, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(at + wide * 0.36, foot), QPointF(at + wide * 0.46, foot + long * 0.6))
        at += wide + rnd.uniform(1.0, 20.0)
    p.restore()


# In the title bar ----------------------------------------------------------------------------------------

def pattern(p, season, x: float, y: float, w: float, h: float) -> None:
    """The title bar's own weave, a shade lighter than the bar, under its words (the painter is clipped to it)."""
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QPainterPath, QPen

    kind = part(season, "pattern")
    if not kind:
        return
    p.save()
    if kind == "knit":  # a knitted band: two rows of small stitches along the bar's foot
        p.setPen(QPen(_c("#ffffff", 0.13), 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        for row, dy in enumerate((h - 15.0, h - 7.0)):
            at = x + (5.0 if row else 0.0)
            while at < x + w:
                p.drawLine(QPointF(at, y + dy), QPointF(at + 4, y + dy + 4))
                p.drawLine(QPointF(at + 4, y + dy + 4), QPointF(at + 8, y + dy))
                at += 10.0
    elif kind == "nordic":  # a Nordic band: a zigzag with a diamond in every other dip, along the bar's foot
        p.setPen(QPen(_c("#ffffff", 0.16), 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                      Qt.PenJoinStyle.RoundJoin))
        zig = QPainterPath()
        at, up = x - 4.0, True
        zig.moveTo(QPointF(at, y + h - 6))
        while at < x + w + 14:
            at += 9.0
            zig.lineTo(QPointF(at, y + h - (16 if up else 6)))
            up = not up
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(zig)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(_c("#ffffff", 0.16))
        at = x + 14.0
        while at < x + w:
            dot = QPainterPath()
            dot.moveTo(QPointF(at, y + h - 9.5))
            dot.lineTo(QPointF(at + 2.6, y + h - 6.9))
            dot.lineTo(QPointF(at, y + h - 4.3))
            dot.lineTo(QPointF(at - 2.6, y + h - 6.9))
            dot.closeSubpath()
            p.drawPath(dot)
            at += 18.0
    elif kind == "hearts":  # small hearts scattered through the bar, in two rows
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(_c("#ffffff", 0.10))
        for row, dy in enumerate((h * 0.30, h * 0.74)):
            at = x + (17.0 if row else 4.0)
            while at < x + w:
                p.drawPath(heart(at, y + dy, 9.0))
                at += 34.0
    p.restore()


def heart(cx: float, cy: float, size: float):
    """A heart `size` wide, centred."""
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QPainterPath

    s = size / 2
    path = QPainterPath()
    path.moveTo(QPointF(cx, cy + s * 0.95))
    path.cubicTo(QPointF(cx - s * 1.5, cy - s * 0.05), QPointF(cx - s * 0.85, cy - s * 1.25),
                 QPointF(cx, cy - s * 0.35))
    path.cubicTo(QPointF(cx + s * 0.85, cy - s * 1.25), QPointF(cx + s * 1.5, cy - s * 0.05),
                 QPointF(cx, cy + s * 0.95))
    return path


# Round a viewer's picture --------------------------------------------------------------------------------

def ring(p, season, rect, square: bool = False) -> None:
    """The ring round a viewer's picture, in the season: a wreath, snow on its top, a pair of hearts."""
    kind = part(season, "ring")
    if kind == "wreath" and not square:
        _wreath(p, rect)
    elif kind == "frost":
        _frost(p, rect, square)
    elif kind == "hearts":
        _ring_hearts(p, rect, season)


def _wreath(p, rect) -> None:
    """A wreath in place of the ring: overlapping leaves round the picture, berries, a bow at its foot."""
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QPainterPath, QPen

    c = rect.center()
    radius = rect.width() / 2
    count = max(14, round(radius * 2 * math.pi / 13))
    p.save()
    p.setPen(QPen(_c("#0d3a22"), 1.0))
    for layer, (colour, lean, out) in enumerate((("#1f7a43", 0.55, 2.5), ("#2fa35a", -0.55, -1.5))):
        for i in range(count):
            a = 2 * math.pi * (i + 0.5 * layer) / count
            p.save()
            p.translate(c.x() + math.cos(a) * (radius + out), c.y() + math.sin(a) * (radius + out))
            p.rotate(math.degrees(a) + 90 + math.degrees(lean))
            leaf = QPainterPath()
            leaf.moveTo(QPointF(-8, 0))
            leaf.quadTo(QPointF(0, -5.2), QPointF(8, 0))
            leaf.quadTo(QPointF(0, 5.2), QPointF(-8, 0))
            p.setBrush(_c(colour))
            p.drawPath(leaf)
            p.restore()
    p.setPen(QPen(_c("#8c1520"), 1.0))
    for deg in (205, 318, 62, 128):  # berries in threes
        a = math.radians(deg)
        bx, by = c.x() + math.cos(a) * radius, c.y() + math.sin(a) * radius
        for dx, dy, colour in ((-3.4, 1.6, "#e8434f"), (3.2, 1.2, "#ff5c68"), (0, -3.4, "#f24a57")):
            p.setBrush(_c(colour))
            p.drawEllipse(QPointF(bx + dx, by + dy), 3.4, 3.4)
    # the bow at its foot
    bx, by = c.x(), c.y() + radius + 1
    p.setPen(QPen(_c("#8c1520"), 1.2))
    p.setBrush(_c("#e8434f"))
    for side in (-1, 1):
        loop = QPainterPath()
        loop.moveTo(QPointF(bx, by))
        loop.cubicTo(QPointF(bx + side * 7, by - 11), QPointF(bx + side * 19, by - 8), QPointF(bx + side * 16, by + 1))
        loop.cubicTo(QPointF(bx + side * 15, by + 6), QPointF(bx + side * 6, by + 4), QPointF(bx, by))
        p.drawPath(loop)
        tail = QPainterPath()
        tail.moveTo(QPointF(bx, by + 1))
        tail.lineTo(QPointF(bx + side * 10, by + 13))
        tail.lineTo(QPointF(bx + side * 5.5, by + 12))
        tail.lineTo(QPointF(bx + side * 3, by + 15))
        tail.closeSubpath()
        p.drawPath(tail)
    p.setBrush(_c("#ff7a84"))
    p.drawRoundedRect(QRectF(bx - 4, by - 4, 8, 8), 2.5, 2.5)
    p.restore()


def _frost(p, rect, square: bool) -> None:
    """Snow lying on top of the picture's ring, and a glint of frost at its side."""
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QPainterPath, QPen

    c = rect.center()
    radius = rect.width() / 2
    snow = QPainterPath()
    rnd = random.Random(17)
    if square:
        at = rect.left() + 6
        while at < rect.right() - 4:
            size = rnd.uniform(5.0, 8.0)
            mound = QPainterPath()
            mound.addEllipse(QPointF(at, rect.top() - 1), size * 1.5, size)
            snow = snow.united(mound)
            at += size * 2.0
    else:
        deg = 214.0
        while deg <= 326.0:
            a = math.radians(deg)
            size = rnd.uniform(5.0, 8.5) * (0.6 + 0.4 * math.sin(math.radians((deg - 214) / 112 * 180)))
            mound = QPainterPath()
            mound.addEllipse(QPointF(c.x() + math.cos(a) * (radius + 1.5), c.y() + math.sin(a) * (radius + 1.5)),
                             size * 1.25, size)
            snow = snow.united(mound)
            deg += 9.0
    p.save()
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(_c("#b9d6ee"))
    p.drawPath(snow.translated(0, 1.6))
    p.setBrush(_c("#ffffff"))
    p.drawPath(snow)
    p.setPen(QPen(_c("#ffffff"), 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    gx, gy = c.x() + radius * 0.82, c.y() + radius * 0.72  # a six-point glint on the ring
    for k in range(3):
        a = math.radians(60 * k + 30)
        p.drawLine(QPointF(gx - math.cos(a) * 6.5, gy - math.sin(a) * 6.5),
                   QPointF(gx + math.cos(a) * 6.5, gy + math.sin(a) * 6.5))
    p.restore()


def _ring_hearts(p, rect, season) -> None:
    """Two hearts pinned on the ring's lower right."""
    from PySide6.QtGui import QPen

    c = rect.center()
    radius = rect.width() / 2
    p.save()
    for deg, size, colour in ((38, 24.0, "#ff5c8a"), (62, 15.0, "#ffe3ec")):
        a = math.radians(deg)
        p.setPen(QPen(_c("#8f1238"), 1.4))
        p.setBrush(_c(colour))
        p.drawPath(heart(c.x() + math.cos(a) * radius, c.y() + math.sin(a) * radius, size))
    p.restore()


# The progress bar ----------------------------------------------------------------------------------------

def bar(p, season, grown, radius: float, accent) -> None:
    """The filled part of a progress bar, in the season (drawn over its plain fill)."""
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QPainterPath, QPen

    kind = part(season, "bar")
    if not kind:
        return
    shape = QPainterPath()
    shape.addRoundedRect(grown, radius, radius)
    p.save()
    if kind == "candy":  # candy cane: white stripes on the slant
        p.setClipPath(shape)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(_c("#ffffff", 0.92))
        h = grown.height()
        at = grown.left() - h
        while at < grown.right() + h:
            stripe = QPainterPath()
            stripe.moveTo(QPointF(at, grown.bottom()))
            stripe.lineTo(QPointF(at + h * 0.8, grown.bottom()))
            stripe.lineTo(QPointF(at + h * 1.8, grown.top()))
            stripe.lineTo(QPointF(at + h, grown.top()))
            stripe.closeSubpath()
            p.drawPath(stripe)
            at += h * 1.9
    elif kind == "ice":  # ice: a light line along its top, a bright tip
        p.setClipPath(shape)
        p.fillRect(QRectF(grown.left(), grown.top(), grown.width(), grown.height() * 0.42), _c("#ffffff", 0.45))
        p.fillRect(QRectF(grown.right() - grown.height() * 1.2, grown.top(), grown.height() * 1.2, grown.height()),
                   _c("#ffffff", 0.5))
    elif kind == "heart":  # a heart rides the bar's tip
        size = grown.height() * 2.3
        p.setPen(QPen(_c("#8f1238"), 1.3))
        p.setBrush(_c("#ffe3ec"))
        p.drawPath(heart(grown.right() - 1, grown.center().y() + 0.5, size))
    p.restore()
