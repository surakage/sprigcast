"""A season built into a card's own parts (user 2026-12-24: the first seasonal art "feel detached ... not like
actually a part of it"). Nothing is laid on top as a sticker: the season is the card's edge (snow lying along its
top and round its corners, icicles under its foot, a lace edge), its title bar (a woven pattern), the ring round a
viewer's picture (a wreath, a frosted ring) and its progress bar (candy stripes, ice, a heart at its tip).

All of it is painted from shapes, a few dozen at most per card, and only when the card is painted again.
"""
from __future__ import annotations

import math
import random

ROOM = 8.0  # how far a season's edge reaches past the card (the card's box keeps this much room round it)

# What each season does to each part. A season that isn't here keeps its drawn topper and corner piece.
PARTS: dict[str, dict[str, str]] = {
    "christmas": {"top": "snow", "bar": "candy", "ring": "wreath"},
    "winter": {"top": "snow", "foot": "icicles", "bar": "ice", "ring": "frost"},
    "valentines": {"edge": "lace", "bar": "heart"},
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
    if part(season, "hang") == "lights":  # a string of lights tucked under the snow, in the room above the words
        from PySide6.QtCore import QRectF

        from sprigcast.core import seasons

        r = _radius(look, h)
        p.save()
        p.setClipRect(QRectF(x + r * 0.7, y, w - r * 1.4, seasons.HANG_H + 6))
        seasons.hang(p, season, x, y + 3.0, w)
        p.restore()
    if part(season, "top") == "snow":
        _snow(p, x, y, w, _radius(look, h))
    if part(season, "foot") == "icicles":
        _icicles(p, x, y + h, w, _radius(look, h))


def edge_top(p, season, x: float, y: float, w: float, r: float, left_round: bool = True,
             right_round: bool = True, radius: float | None = None, drips: bool = True) -> None:
    """A season's top edge along one stretch of a card's outline (a tab's top, the pane's top between tabs)."""
    if part(season, "top") == "snow" and w > 12:
        full = r if radius is None else radius
        _snow(p, x, y, w, full if left_round else 0.0, full if right_round else 0.0, drips)


def edge_foot(p, season, x: float, foot: float, w: float, r: float) -> None:
    if part(season, "foot") == "icicles":
        _icicles(p, x, foot, w, r)


def _snow(p, x: float, y: float, w: float, r: float, r_right: float | None = None, drips: bool = True) -> None:
    """Snow lying on the card: it follows the top edge and wraps down round a round corner, deeper in the middle
    of each drift, with a drip here and there. Its foot is the card's own edge, so it reads as lying on it."""
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QPainterPath, QPainterPathStroker, QPen

    rl, rr = r, (r if r_right is None else r_right)
    top = QPainterPath()
    if rl > 0:
        top.moveTo(QPointF(x, y + rl * 0.9 + 5))
        top.lineTo(QPointF(x, y + rl))
        top.arcTo(QRectF(x, y, 2 * rl, 2 * rl), 180, -90)
    else:
        top.moveTo(QPointF(x + 3, y))
    top.lineTo(QPointF(x + w - max(rr, 3.0), y))
    if rr > 0:
        top.arcTo(QRectF(x + w - 2 * rr, y, 2 * rr, 2 * rr), 90, -90)
        top.lineTo(QPointF(x + w, y + rr * 0.9 + 5))
    r = max(rl, rr)
    stroker = QPainterPathStroker()
    stroker.setWidth(7.0 if drips else 5.0)
    stroker.setCapStyle(Qt.PenCapStyle.RoundCap)
    stroker.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    snow = stroker.createStroke(top)
    rnd = random.Random(int(w) * 7 + 3)
    at = x + r * 0.5
    while at < x + w - r * 0.5:  # the drifts: soft mounds of different sizes along the top
        size = rnd.uniform(4.5, 8.0)
        mound = QPainterPath()
        mound.addEllipse(QPointF(at, y - size * 0.15), size * 1.7, size)
        snow = snow.united(mound)
        at += size * rnd.uniform(1.6, 2.6)
    at = x + r + rnd.uniform(10, 40)
    while drips and at < x + w - r - 10:  # a few drips over the edge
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


# Inside the card -----------------------------------------------------------------------------------------

def scene(p, kind: str, x: float, y: float, w: float, h: float) -> None:
    """The look's own scene, drawn into the card's pane in shades of the pane itself (the painter is clipped to
    the card): the words stay the brightest thing on it. kind: a season's id, or "canopy" (the everyday look)."""
    painter = _SCENES.get(kind)
    if painter is not None:
        p.save()
        painter(p, x, y, w, h, random.Random(int(w) * 13 + int(h)))
        p.restore()


def clear_words_side(p, pane, x: float, y: float, w: float, h: float) -> None:
    """(user 2026-12-24: "each piece and design is fighting for a space") the scene keeps to the card's right
    end: the pane's own colour is laid back over it, solid where the words are, thinning out to the right."""
    from PySide6.QtCore import QPointF, QRectF
    from PySide6.QtGui import QColor, QLinearGradient

    solid = QColor(pane)
    solid.setAlpha(255)
    clear = QColor(pane)
    clear.setAlpha(0)
    fade = QLinearGradient(QPointF(x + w * SCENE_FROM, 0), QPointF(x + w * SCENE_FULL, 0))
    fade.setColorAt(0.0, solid)
    fade.setColorAt(1.0, clear)
    p.fillRect(QRectF(x, y, w, h), fade)


SCENE_FROM, SCENE_FULL = 0.66, 0.97  # where the scene starts to show, and where it shows in full


def _dots(p, rnd, x, y, w, h, count: int, colour: str, alpha: float, low: float = 1.4, high: float = 2.8) -> None:
    from PySide6.QtCore import QPointF, Qt

    p.setPen(Qt.PenStyle.NoPen)
    for _ in range(count):
        p.setBrush(_c(colour, alpha * rnd.uniform(0.6, 1.0)))
        r = rnd.uniform(low, high)
        p.drawEllipse(QPointF(rnd.uniform(x + 8, x + w - 8), rnd.uniform(y + h * 0.18, y + h - 8)), r, r)


def _pine(p, cx: float, base: float, tall: float, colour: str, snow: float = 0.0) -> None:
    """A pine in three tiers, a little snow on each."""
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QPainterPath

    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(_c(colour))
    p.drawRect(QRectF(cx - tall * 0.035, base - tall * 0.12, tall * 0.07, tall * 0.12))
    for k in range(3):
        top = base - tall + k * tall * 0.26
        foot = base - tall * 0.10 - (2 - k) * tall * 0.20
        half = tall * (0.17 + 0.09 * k)
        tier = QPainterPath()
        tier.moveTo(QPointF(cx, top))
        tier.lineTo(QPointF(cx + half, foot))
        tier.lineTo(QPointF(cx - half, foot))
        tier.closeSubpath()
        p.setBrush(_c(colour))
        p.drawPath(tier)
        if snow:
            cap = QPainterPath()
            cap.moveTo(QPointF(cx, top))
            cap.lineTo(QPointF(cx + half * 0.42, top + (foot - top) * 0.42))
            cap.quadTo(QPointF(cx, top + (foot - top) * 0.30), QPointF(cx - half * 0.42, top + (foot - top) * 0.42))
            cap.closeSubpath()
            p.setBrush(_c("#ffffff", snow))
            p.drawPath(cap)


def _hill(p, x: float, w: float, foot: float, top: float, lean: float, colour: str) -> None:
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QPainterPath

    hill = QPainterPath()
    hill.moveTo(QPointF(x, foot))
    hill.lineTo(QPointF(x, top + (foot - top) * (0.55 + lean)))
    hill.cubicTo(QPointF(x + w * 0.3, top - (foot - top) * 0.25), QPointF(x + w * 0.62, top + (foot - top) * 0.9),
                 QPointF(x + w, top + (foot - top) * (0.35 - lean)))
    hill.lineTo(QPointF(x + w, foot))
    hill.closeSubpath()
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(_c(colour))
    p.drawPath(hill)


def _scene_christmas(p, x, y, w, h, rnd) -> None:
    """A pine wood on a snowy rise at the card's foot, a gold star on the tallest tree, snow falling."""
    from PySide6.QtCore import QPointF

    foot = y + h
    _hill(p, x, w, foot, foot - h * 0.20, 0.10, "#143a2b")
    spots = [0.50, 0.59, 0.66, 0.75, 0.83, 0.90, 0.965]
    talls = [0.26, 0.38, 0.30, 0.50, 0.34, 0.42, 0.28]
    for i, (sx, tall) in enumerate(zip(spots, talls)):
        _pine(p, x + w * sx, foot - h * (0.035 + 0.05 * (i % 2)), h * tall,
              "#184a33" if i % 2 else "#1c563b", 0.22)
    cx, cy = x + w * spots[3], foot - h * 0.035 - h * talls[3] - 5
    p.setBrush(_c("#ffd866", 0.8))
    p.drawPath(star(cx, cy, 8.5))
    _hill(p, x, w, foot, foot - h * 0.09, -0.12, "#1a4a35")
    p.setBrush(_c("#ffffff", 0.16))
    p.drawEllipse(QPointF(x + w * 0.3, foot + h * 0.02), w * 0.5, h * 0.06)


def _scene_winter(p, x, y, w, h, rnd) -> None:
    """Snowy hills under a pale moon, a few pines, snow falling."""
    from PySide6.QtCore import QPointF, Qt

    foot = y + h
    p.setPen(Qt.PenStyle.NoPen)
    mx, my, mr = x + w * 0.86, y + h * 0.40, h * 0.13
    p.setBrush(_c("#cfe9ff", 0.06))
    p.drawEllipse(QPointF(mx, my), mr * 1.5, mr * 1.5)
    p.setBrush(_c("#e6f4ff", 0.20))
    p.drawEllipse(QPointF(mx, my), mr, mr)
    _hill(p, x, w, foot, foot - h * 0.26, 0.12, "#16305a")
    for sx, tall in ((0.56, 0.24), (0.63, 0.32), (0.70, 0.22)):
        _pine(p, x + w * sx, foot - h * 0.13, h * tall, "#1d3f6e", 0.3)
    _hill(p, x, w, foot, foot - h * 0.15, -0.14, "#1f4276")
    _hill(p, x + w * 0.35, w * 0.65, foot, foot - h * 0.08, 0.05, "#2a5593")


def _scene_valentines(p, x, y, w, h, rnd) -> None:
    """Heart balloons drifting up the card's right side, each on its string."""
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QPainterPath, QPen

    foot = y + h
    for sx, sy, size, colour in ((0.62, 0.62, 0.26, "#4a1530"), (0.74, 0.44, 0.36, "#5c1a3a"),
                                 (0.88, 0.58, 0.30, "#6e2046"), (0.95, 0.34, 0.20, "#4a1530"),
                                 (0.52, 0.80, 0.16, "#5c1a3a")):
        cx, cy, s = x + w * sx, y + h * sy, h * size
        string = QPainterPath()
        string.moveTo(QPointF(cx, cy + s * 0.46))
        string.cubicTo(QPointF(cx - s * 0.2, cy + s), QPointF(cx + s * 0.2, cy + s * 1.3), QPointF(cx, foot + 4))
        p.setPen(QPen(_c("#ff9ebb", 0.28), 1.3))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(string)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(_c(colour))
        p.drawPath(heart(cx, cy, s))
        p.setBrush(_c("#ffffff", 0.13))
        p.drawEllipse(QPointF(cx - s * 0.2, cy - s * 0.16), s * 0.09, s * 0.13)


def _scene_canopy(p, x, y, w, h, rnd) -> None:
    """Night Canopy: broad leaves reaching in from the card's lower right, fireflies among them."""
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QPainterPath, QPen

    ox, oy = x + w + h * 0.06, y + h + h * 0.10
    for deg, long, colour in ((196, 0.95, "#22352c"), (222, 1.10, "#294036"), (246, 0.92, "#22352c"),
                              (208, 0.62, "#30493e"), (234, 0.70, "#30493e"), (262, 0.60, "#294036")):
        a = math.radians(deg)
        length = h * long
        tx, ty = ox + math.cos(a) * length, oy + math.sin(a) * length
        nx, ny = -math.sin(a), math.cos(a)
        wide = length * 0.20
        mx, my = ox + math.cos(a) * length * 0.5, oy + math.sin(a) * length * 0.5
        leaf = QPainterPath()
        leaf.moveTo(QPointF(ox, oy))
        leaf.quadTo(QPointF(mx + nx * wide, my + ny * wide), QPointF(tx, ty))
        leaf.quadTo(QPointF(mx - nx * wide, my - ny * wide), QPointF(ox, oy))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(_c(colour))
        p.drawPath(leaf)
        p.setPen(QPen(_c("#1a2520", 0.9), 1.2))
        p.drawLine(QPointF(ox, oy), QPointF(tx, ty))
    p.setPen(Qt.PenStyle.NoPen)
    for _ in range(max(4, int(w / 110))):
        fx, fy = rnd.uniform(x + w * 0.45, x + w - 14), rnd.uniform(y + h * 0.30, y + h - 14)
        p.setBrush(_c("#f4cc63", 0.16))
        p.drawEllipse(QPointF(fx, fy), 6.0, 6.0)
        p.setBrush(_c("#ffe08a", 0.85))
        p.drawEllipse(QPointF(fx, fy), 2.0, 2.0)


def star(cx: float, cy: float, r: float):
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QPainterPath

    path = QPainterPath()
    for i in range(10):
        a = -math.pi / 2 + i * math.pi / 5
        rr = r if i % 2 == 0 else r * 0.45
        pt = QPointF(cx + math.cos(a) * rr, cy + math.sin(a) * rr)
        path.moveTo(pt) if i == 0 else path.lineTo(pt)
    path.closeSubpath()
    return path


_SCENES = {"christmas": _scene_christmas, "winter": _scene_winter, "valentines": _scene_valentines,
           "canopy": _scene_canopy}
