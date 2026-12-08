"""The overlay card family (173, user OK 2026-12-08 "mock up looks good"): every plugin card drawn the way the mockup
draws it (/mnt/project-files/bramble/173-overlay-designs/index.html): a header row (top line + state pills, a hairline
under it), a picture spot (critter disc, ring timer or water drop), the name on its own line, then a foot (bar, stat
tiles, podium, five places or a quote). Night Canopy and Village Post draw this way; the other looks keep cards.paint.

A card is laid out in the mockup's own pixels (Card.w x Card.h) and drawn scaled to the plugins' card height
(cards.H box units), so the box a leaf was placed with never changes.
"""

from __future__ import annotations

import math
import threading
from dataclasses import dataclass, field
from pathlib import Path

from sprigcast.core import style

INK = "#f2f7f3"
SOFT = "#bfd8cb"
MUTE = "#8b9a92"
HAIR = "#ffffff17"
PANEL = "#121a16f2"
LEAF = "#4fd88f"
GOLD = "#f4cc63"
AMBER = "#f2b84b"
RED = "#ff6b5b"
SKY = "#5ec8f2"
CORAL = "#ff8a5c"
TEAL = "#5fd4c0"
TWITCH = "#a970ff"
PLATFORM = {"twitch": TWITCH, "youtube": "#ff4e45", "kick": "#53fc18"}
PAD_TOP, PAD_RIGHT, PAD_BOTTOM, PAD_LEFT = 22.0, 26.0, 22.0, 30.0
GAP = 10.0
MARK = "⁣"  # cards.MARK: a viewer's name between two marks is drawn in the accent


@dataclass
class Card:
    w: float  # the mockup's box (px); drawn scaled to the card height
    h: float
    accent: str
    top: str
    pills: tuple = ()  # (text, colour or "") each; "" = the accent
    picture: tuple = ()  # ("art", path) | ("ring", share, "hour" | number text) | ("drop", level 0..1)
    big: str = ""  # MARK-wrapped parts in the accent
    time: bool = False  # big is a clock: 52 px, even digits
    small: str = ""
    foot: tuple = ()  # ("bar", share) | ("dex", left, share, right) | ("quote", text) | ("tiles", [(label, value)])
    #                   | ("pod", [(place, name, count)], middle index) | ("five", [(place, name, taken)])
    sparks: bool = False
    extra: dict = field(default_factory=dict)


def kind_of(look: style.Style) -> str:
    """"canopy" (Night Canopy, the default), "post" (Village Post), "pixel" (Night Canopy Pixel) or "" (another
    look: cards.paint draws it)."""
    if look.rivets:
        return "post"
    if look.corners == "pixel":  # (user 2026-12-08, 0.6 test build 2: the pixel cards were long thin strips,
        return "pixel"          # "stretched and look weird") the family's shapes, in pixel letters and frames
    if look.corners == "leaf" and look.radius is None:
        return "canopy"
    return ""


def wanted(look: style.Style) -> bool:
    return bool(kind_of(look))


def _q(colour: str, alpha: float | None = None):
    from PySide6.QtGui import QColor

    if len(colour) == 9 and colour.startswith("#"):  # CSS #rrggbbaa (Qt would read #aarrggbb)
        c = QColor(colour[:7])
        c.setAlpha(int(colour[7:], 16))
    else:
        c = QColor(colour)
    if alpha is not None:
        c.setAlphaF(max(0.0, min(1.0, alpha)) * (c.alphaF() if c.alphaF() < 1 else 1.0))
    return c


def _mix(a: str, share: float, b: str):
    """CSS color-mix(in srgb, a share, b)."""
    from PySide6.QtGui import QColor

    x, y = QColor(a), QColor(b)
    t = max(0.0, min(1.0, share))
    return QColor(round(x.red() * t + y.red() * (1 - t)), round(x.green() * t + y.green() * (1 - t)),
                  round(x.blue() * t + y.blue() * (1 - t)))


_NOW = threading.local()  # the card being painted: .pixel (Night Canopy Pixel's letters and square corners)


def _pixel() -> bool:
    return bool(getattr(_NOW, "pixel", False))


def _r(radius: float) -> float:
    """A rounding, or none on the pixel card (its boxes are square, like its frame)."""
    return 0.0 if _pixel() else radius


def _font(px: float, weight: int, spacing_em: float = 0.0, serif: bool = False, big: bool = False):
    from PySide6.QtGui import QFont

    f = QFont()
    if _pixel():  # Press Start 2P for the big words (Pixelify's 5 read as an S), Pixelify Sans for the rest
        name = style.bundled_family("press start 2p" if big else "pixelify sans")
        f.setFamilies([name or "Pixelify Sans", "Nunito", "sans-serif"])
        f.setPixelSize(max(1, round(px)))
        if not big:
            f.setWeight(QFont.Weight(min(weight, 700)))
        f.setStyleStrategy(QFont.StyleStrategy.NoAntialias if big and px % 8 == 0 else QFont.StyleStrategy.PreferDefault)
        if spacing_em and not big:
            f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, px * spacing_em)
        if big:
            f.setWordSpacing(-0.5 * px)  # its space is a whole letter wide (cards._snug)
        return f
    f.setFamilies(["Georgia", "DejaVu Serif", "serif"] if serif else ["Nunito", "Segoe UI", "sans-serif"])
    f.setPixelSize(max(1, round(px)))
    f.setWeight(QFont.Weight(weight))
    if spacing_em:
        f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, px * spacing_em)
    return f


def _text(p, x: float, base: float, text: str, font, colour) -> float:
    """Draw text at a baseline; returns its width."""
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QFontMetricsF

    p.setFont(font)
    p.setPen(colour)
    p.drawText(QPointF(x, base), text)
    return QFontMetricsF(font).horizontalAdvance(text)


def _parts(text: str) -> list[tuple[str, bool]]:
    """Text split at the marks: (piece, in the accent)."""
    out, on = [], False
    for piece in text.split(MARK):
        if piece:
            out.append((piece, on))
        on = not on
    return out


def _fit_px(text: str, px: float, weight: int, room: float, serif: bool, spacing: float = -0.01) -> float:
    """The big words' size: smaller until they fit (a long name is drawn smaller, never cut)."""
    from PySide6.QtGui import QFontMetricsF

    while px > 14 and QFontMetricsF(_font(px, weight, spacing, serif, True)).horizontalAdvance(text) > room:
        px -= 1
    return px


def _elide(text: str, font, room: float) -> str:
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QFontMetricsF

    return QFontMetricsF(font).elidedText(text, Qt.TextElideMode.ElideRight, max(1.0, room))


def _pill(p, right: float, top: float, text: str, colour: str) -> float:
    """A state pill ending at `right`; returns its left edge."""
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QFontMetricsF, QPen

    font = _font(12, 900, 0.1)
    word = text.upper()
    w = QFontMetricsF(font).horizontalAdvance(word) + 20 + 2
    h = 12 * 1.5 + 6 + 2
    box = QRectF(right - w, top, w, h)
    p.setPen(QPen(_q(colour, 0.7), 1.0))
    p.setBrush(_q(colour, 0.16))
    p.drawRoundedRect(box.adjusted(0.5, 0.5, -0.5, -0.5), _r(h / 2), _r(h / 2))
    m = QFontMetricsF(font)
    _text(p, box.left() + 11, top + (h + m.capHeight()) / 2, word, font, _q(colour))
    return box.left()


def _bar(p, x: float, y: float, w: float, share: float, accent: str, h: float = 8.0) -> None:
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QLinearGradient

    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(_q("#ffffff14"))
    p.drawRoundedRect(QRectF(x, y, w, h), _r(h / 2), _r(h / 2))
    fill = w * max(0.0, min(1.0, share))
    if fill > 0.5:
        g = QLinearGradient(QPointF(x, 0), QPointF(x + fill, 0))
        g.setColorAt(0, _mix(accent, 0.6, "#000000"))
        g.setColorAt(1, _q(accent))
        p.setBrush(g)
        p.drawRoundedRect(QRectF(x, y, fill, h), _r(h / 2), _r(h / 2))


def _ring(p, x: float, y: float, share: float, accent: str, inside: str) -> None:
    """The ring timer (84 x 84): a faint track, the time left in the accent from the top, an hourglass or a number."""
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QFontMetricsF, QPainterPath, QPen

    r = QRectF(x + 6, y + 6, 72, 72)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(_q("#ffffff17"), 8))
    p.drawEllipse(r)
    if share > 0:
        pen = QPen(_q(accent), 8)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.drawArc(r, 90 * 16, -round(360 * 16 * max(0.0, min(1.0, share))))
    if inside == "hour":
        s = QPainterPath()
        for a, b in (((33, 27), (51, 27)), ((33, 57), (51, 57))):
            s.moveTo(x + a[0], y + a[1])
            s.lineTo(x + b[0], y + b[1])
        s.moveTo(x + 35, y + 27)
        s.cubicTo(x + 35, y + 36, x + 49, y + 36, x + 49, y + 42)
        s.cubicTo(x + 49, y + 48, x + 35, y + 48, x + 35, y + 57)
        s.moveTo(x + 49, y + 27)
        s.cubicTo(x + 49, y + 36, x + 35, y + 36, x + 35, y + 42)
        s.cubicTo(x + 35, y + 48, x + 49, y + 48, x + 49, y + 57)
        pen = QPen(_q(INK), 3)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.drawPath(s)
    elif inside:
        font = _font(22, 900)
        m = QFontMetricsF(font)
        _text(p, x + 42 - m.horizontalAdvance(inside) / 2, y + 50, inside, font, _q(INK))
    _ = QPointF


_ART: dict[str, object] = {}


def _art(path: str):
    from PySide6.QtGui import QImage

    if path not in _ART:
        image = QImage(str(path)) if path and Path(path).exists() else QImage()
        _ART[path] = None if image.isNull() else image
        while len(_ART) > 24:
            _ART.pop(next(iter(_ART)))
    return _ART[path]


def _disc(p, x: float, y: float, accent: str, art: str, size: float = 84.0) -> None:
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QPainterPath, QPen, QRadialGradient

    c = QPointF(x + size / 2, y + size / 2)
    halo = QRadialGradient(c, size * 0.5 + 22)  # box-shadow 0 0 22px accent 35%
    halo.setColorAt(size / (size + 44), _q(accent, 0.35))
    halo.setColorAt(1, _q(accent, 0.0))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(halo)
    p.drawEllipse(c, size / 2 + 22, size / 2 + 22)
    g = QRadialGradient(QPointF(x + size * 0.35, y + size * 0.3), size * 0.75)
    g.setColorAt(0, _mix(accent, 0.3, "#1d2b24"))
    g.setColorAt(1, _q("#0e1512"))
    p.setBrush(g)
    p.drawEllipse(QRectF(x, y, size, size))
    picture = _art(art)
    if picture is not None:
        p.save()
        clip = QPainterPath()
        clip.addEllipse(QRectF(x + 3, y + 3, size - 6, size - 6))
        p.setClipPath(clip)
        side = size * 1.1
        p.drawImage(QRectF(c.x() - side / 2, c.y() - side / 2 + 6, side, side), picture,
                    QRectF(0, 0, picture.width(), picture.height()))
        p.restore()
    p.setPen(QPen(_q(accent), 3))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawEllipse(QRectF(x + 1.5, y + 1.5, size - 3, size - 3))


def _drop(p, x: float, y: float, level: float) -> None:
    """Hydration's water drop (70 x 84): a glass outline, water inside up to a wave."""
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QPainterPath, QPen

    d = QPainterPath()
    d.moveTo(x + 35, y + 4)
    d.cubicTo(x + 35, y + 4, x + 8, y + 36, x + 8, y + 54)
    d.arcTo(x + 8, y + 27, 54, 54, 180, 180)
    d.cubicTo(x + 62, y + 36, x + 35, y + 4, x + 35, y + 4)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(_q("#ffffff10"))
    p.drawPath(d)
    top = y + 46 + (1 - max(0.0, min(1.0, level))) * 30
    w = QPainterPath()
    w.moveTo(x - 10, top)
    for i in range(5):
        w.quadTo(QPointF(x - 5 + i * 20, top - 6), QPointF(x + 10 + i * 20, top))
    w.lineTo(x + 90, y + 90)
    w.lineTo(x - 10, y + 90)
    w.closeSubpath()
    p.save()
    p.setClipPath(d)
    water = _q(SKY, 0.85)
    p.setBrush(water)
    p.drawPath(w)
    p.restore()
    p.setPen(QPen(_q(SKY), 3))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPath(d)


def _spark(p, cx: float, cy: float, size: float, colour: str) -> None:
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QPolygonF

    pts = ((50, 0), (62, 38), (100, 50), (62, 62), (50, 100), (38, 62), (0, 50), (38, 38))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(_q(colour))
    p.drawPolygon(QPolygonF([QPointF(cx + (a - 50) / 100 * size, cy + (b - 50) / 100 * size) for a, b in pts]))


PIXEL_INK = "#ffd866"


def _rich(p, x: float, base: float, text: str, font, accent: str, ink: str = INK) -> None:
    for piece, on in _parts(text):
        x += _text(p, x, base, piece, font, _q(accent if on else ink))


def _frame(p, card: Card, kind: str) -> None:
    """The card itself: panel, edge, the accent stripe, a soft accent glow top left (or Village Post's board)."""
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QLinearGradient, QPainterPath, QPen, QRadialGradient

    w, h, acc = card.w, card.h, card.accent
    if kind == "pixel":  # Night Canopy Pixel's frame: a gold edge with stepped corners, a dark line, the panel
        p.setPen(Qt.PenStyle.NoPen)
        for inset, colour in ((0, "#d8b24c"), (6, "#0b1a12"), (9, "#0b1a12e6")):
            p.setBrush(_q(colour))
            p.drawPath(style.pixel_path(QRectF(inset, inset, w - 2 * inset, h - 2 * inset), 6))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(_q("#4fc3f7", 0.35), 2))
        p.drawPath(style.pixel_path(QRectF(10, 10, w - 20, h - 20), 4))
        return
    radius = 16.0 if kind == "post" else 22.0
    shape = QPainterPath()
    shape.addRoundedRect(QRectF(0, 0, w, h), radius, radius)
    p.save()
    p.setClipPath(shape)
    if kind == "post":
        a = math.radians(105)
        dx, dy = math.sin(a), -math.cos(a)
        half = abs(w * dx / 2) + abs(h * dy / 2)
        g = QLinearGradient(QPointF(w / 2 - dx * half, h / 2 - dy * half), QPointF(w / 2 + dx * half, h / 2 + dy * half))
        g.setColorAt(0, _q("#302719"))
        g.setColorAt(1, _q("#101b15"))
        p.fillRect(QRectF(0, 0, w, h), g)
        glow_colour = _q("#d8b24c", 0.12)
    else:
        p.fillRect(QRectF(0, 0, w, h), _q(PANEL))
        glow_colour = _q(acc, 0.22)
    # ::after  inset:-60% 55% 30% -20%: a soft round glow in the accent, top left
    gx0, gx1, gy0, gy1 = -0.2 * w, 0.45 * w, -0.6 * h, 0.7 * h
    cx, cy, rr = (gx0 + gx1) / 2, (gy0 + gy1) / 2, max(gx1 - gx0, gy1 - gy0) / 2
    glow = QRadialGradient(QPointF(cx, cy), rr)
    glow.setColorAt(0, glow_colour)
    glow.setColorAt(0.65, _q("#000000", 0.0))
    glow.setColorAt(1, _q("#000000", 0.0))
    p.fillRect(QRectF(0, 0, w, h), glow)
    if kind == "canopy":  # the accent stripe on the left
        s = QLinearGradient(QPointF(0, 0), QPointF(0, h))
        s.setColorAt(0, _q(acc))
        s.setColorAt(1, _mix(acc, 0.35, "#ffffff"))
        p.fillRect(QRectF(0, 0, 6, h), s)
        top = QLinearGradient(QPointF(0, 0), QPointF(0, 2))  # inset 0 1px 0 #ffffff14
        p.fillRect(QRectF(0, 0, w, 1), _q("#ffffff14"))
        _ = top
    p.restore()
    p.setBrush(Qt.BrushStyle.NoBrush)
    if kind == "post":
        p.setPen(QPen(_q("#100f0b"), 4))
        p.drawRoundedRect(QRectF(4, 4, w - 8, h - 8), radius - 3, radius - 3)
        p.setPen(QPen(_q("#8b713a", 0.7), 1))
        p.drawRoundedRect(QRectF(6.5, 6.5, w - 13, h - 13), radius - 6, radius - 6)
        p.setPen(QPen(_q("#8b713a"), 2))
        p.drawRoundedRect(QRectF(1, 1, w - 2, h - 2), radius - 1, radius - 1)
        p.setPen(Qt.PenStyle.NoPen)
        for rx, ry in ((14 + 3.5, 9 + 3.5), (w - 12 - 3.5, 9 + 3.5), (14 + 3.5, h - 9 - 3.5), (w - 12 - 3.5, h - 9 - 3.5)):
            p.setBrush(_q("#d8b24c"))
            p.drawEllipse(QPointF(rx, ry), 3.5, 3.5)
            p.setBrush(_q("#00000066"))
            p.drawEllipse(QPointF(rx + 0.6, ry + 0.6), 2.2, 2.2)
            p.setBrush(_q("#d8b24c"))
            p.drawEllipse(QPointF(rx - 0.4, ry - 0.4), 2.4, 2.4)
    else:
        p.setPen(QPen(_mix(acc, 0.45, "#121a16"), 1))
        p.drawRoundedRect(QRectF(0.5, 0.5, w - 1, h - 1), radius, radius)


def _foot_height(foot: tuple) -> float:
    if not foot:
        return 0.0
    kind = foot[0]
    return {"bar": 8.0, "dex": 22.5, "quote": 9 + 22.5, "tiles": 2 + 12 + 18 + 30, "five": 62.0,
            "pod": 2 + 32 + 18 + 25.5 + 19.5}.get(kind, 0.0)


def _foot(p, card: Card, x: float, y: float, w: float, kind: str) -> None:
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QFontMetricsF, QPen

    foot, acc = card.foot, card.accent
    what = foot[0]
    if what == "bar":
        _bar(p, x, y, w, foot[1], acc)
    elif what == "dex":
        font = _font(15, 800)
        m = QFontMetricsF(font)
        base = y + (22.5 + m.capHeight()) / 2
        lw = _text(p, x, base, foot[1], font, _q(SOFT))
        rw = m.horizontalAdvance(foot[3])
        _text(p, x + w - rw, base, foot[3], font, _q(SOFT))
        _bar(p, x + lw + 10, y + 22.5 / 2 - 4, max(10.0, w - lw - rw - 20), foot[2], acc)
    elif what == "quote":
        p.fillRect(QRectF(x, y, w, 1), _q(HAIR))
        font = _font(15, 700)
        m = QFontMetricsF(font)
        _text(p, x, y + 9 + (22.5 + m.capHeight()) / 2, _elide(foot[1], font, w), font, _q(SOFT))
    elif what == "tiles":
        items = list(foot[1])[:3]
        tw = (w - 16) / 3
        label, value = _font(12, 800, 0.08), _font(20, 900)
        for i, (name, shown) in enumerate(items):
            tx = x + i * (tw + 8)
            p.setPen(QPen(_q(HAIR), 1))
            p.setBrush(_q("#ffffff0a"))
            p.drawRoundedRect(QRectF(tx + 0.5, y + 0.5, tw - 1, 61), _r(12), _r(12))
            _text(p, tx + 10, y + 7 + 13, _elide(str(name).upper(), label, tw - 20), label, _q(MUTE))
            _text(p, tx + 10, y + 7 + 18 + 22, _elide(str(shown), value, tw - 20), value, _q(acc))
    elif what == "pod":
        places, middle = list(foot[1])[:3], foot[2] if len(foot) > 2 else 1
        cw = (w - 16) / 3
        em, name_f, count_f = _font(12, 900), _font(17, 700), _font(13, 700)
        full = _foot_height(foot)
        for i, (place, name, count) in enumerate(places):
            one = i == middle
            ch = full if one else full - 16
            cx, cy = x + i * (cw + 8), y + full - ch
            p.setPen(QPen(_q(acc) if one else _q(HAIR), 1))
            p.setBrush(_q(acc, 0.14) if one else _q("#ffffff0a"))
            p.drawRoundedRect(QRectF(cx + 0.5, cy + 0.5, cw - 1, ch - 1), _r(12), _r(12))
            top = cy + (16 if one else 8)
            for text, font, colour, line in ((place, em, _q(acc), 18.0), (name, name_f, _q(INK), 25.5),
                                             (str(count), count_f, _q(SOFT), 19.5)):
                m = QFontMetricsF(font)
                text = _elide(str(text), font, cw - 12)
                _text(p, cx + (cw - m.horizontalAdvance(text)) / 2, top + (line + m.capHeight()) / 2, text, font, colour)
                top += line
    elif what == "five":
        slots = list(foot[1])[:5]
        n = max(1, len(slots))
        sw = (w - 7 * (n - 1)) / n
        em = _font(12, 900)
        for i, (place, name, taken) in enumerate(slots):
            sx = x + i * (sw + 7)
            box = QRectF(sx + 0.5, y + 0.5, sw - 1, 61)
            if taken:
                p.setPen(QPen(_q(acc), 1))
                p.setBrush(_q(acc, 0.15))
            else:
                pen = QPen(_q("#ffffff30"), 1)
                pen.setStyle(Qt.PenStyle.DashLine)
                p.setPen(pen)
                p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(box, _r(12), _r(12))
            nf = _font(15, 800 if taken else 700)
            name = _elide(str(name), nf, sw - 12)
            m1, m2 = QFontMetricsF(em), QFontMetricsF(nf)
            block = 18 + 22.5
            top = y + (62 - block) / 2
            _text(p, sx + (sw - m1.horizontalAdvance(place)) / 2, top + (18 + m1.capHeight()) / 2, place, em, _q(acc))
            _text(p, sx + (sw - m2.horizontalAdvance(name)) / 2, top + 18 + (22.5 + m2.capHeight()) / 2, name, nf,
                  _q(INK if taken else MUTE))


def paint(card: Card, look: style.Style, height: float, detail: float = 1.0):
    """The card as a picture `height` box units tall (its width follows the mockup's shape)."""
    from PySide6.QtGui import QFontMetricsF

    from sprigcast.core import painted

    kind = kind_of(look) or "canopy"
    _NOW.pixel = kind == "pixel"
    try:
        return _paint(card, kind, height, detail)
    finally:
        _NOW.pixel = False


def _paint(card: Card, kind: str, height: float, detail: float):
    from PySide6.QtGui import QFontMetricsF

    from sprigcast.core import painted

    serif = kind == "post"
    k = height / card.h
    image, p = painted.canvas(card.w * k, height, detail)
    p.scale(k, k)
    _frame(p, card, kind)
    acc = card.accent
    x0, x1 = PAD_LEFT, card.w - PAD_RIGHT
    w = x1 - x0
    # Header row: top line left, pills right, a hairline under it
    pill_h = 12 * 1.5 + 6 + 2
    head_h = pill_h
    right = x1
    for text, colour in reversed(card.pills):
        right = _pill(p, right, PAD_TOP, text, colour or acc) - 6
    top_font = _font(13, 900, 0.16)
    tm = QFontMetricsF(top_font)
    _text(p, x0, PAD_TOP + (head_h + tm.capHeight()) / 2, _elide(card.top.upper(), top_font, right - x0 - 12),
          top_font, _q(acc))
    line_y = PAD_TOP + head_h + 9
    p.fillRect(_rect(x0, line_y, w, 1), _q(HAIR))
    body_top = line_y + 1 + GAP
    foot_h = _foot_height(card.foot)
    body_bottom = card.h - PAD_BOTTOM - (foot_h + GAP if foot_h else 0)
    # The body: picture spot, then the words (centred in the room left, as the mockup's grid does)
    pic_w = {"art": 84.0, "ring": 84.0, "drop": 70.0}.get(card.picture[0], 0.0) if card.picture else 0.0
    pic_h = 84.0 if pic_w else 0.0
    tx = x0 + (pic_w + 20 if pic_w else 0)
    room = x1 - tx
    big_px = 52.0 if card.time else float(card.extra.get("big_px", 34))
    plain = card.big.replace(MARK, "")
    big_px = _fit_px(plain, big_px, 900 if not serif else 700, room, serif, -0.02 if card.time else -0.01)
    big_font = _font(big_px, 700 if serif else 900, -0.02 if card.time else -0.01, serif, True)
    bm = QFontMetricsF(big_font)
    big_line = big_px * (1.0 if card.time else 1.08)
    small_font = _font(17, 700)
    sm = QFontMetricsF(small_font)
    small_line = (17 * 1.5 + 4) if card.small else 0.0
    block = big_line + small_line
    centred = bool(pic_w) or card.extra.get("center", False)
    avail = body_bottom - body_top
    by = body_top + (max(0.0, avail - max(block, pic_h)) / 2 if centred else 0.0)
    if pic_w:
        py = by + (max(block, pic_h) - pic_h) / 2
        what = card.picture[0]
        if what == "art":
            _disc(p, x0, py, acc, card.picture[1])
            if card.sparks:
                _spark(p, x0 + 84 - 4, py + 6, 10, GOLD)
                _spark(p, x0 + 2, py + 84 - 14, 10, GOLD)
        elif what == "ring":
            _ring(p, x0, py, card.picture[1], acc, card.picture[2])
        elif what == "drop":
            _drop(p, x0 + 0, py, card.picture[1])
        ty = by + (max(block, pic_h) - block) / 2
    else:
        ty = by
    # big words: baseline inside their line box (line-height), the accent on marked names
    base = ty + (big_line - (bm.ascent() + bm.descent())) / 2 + bm.ascent()
    shown = card.big if bm.horizontalAdvance(plain) <= room else _elide(plain, big_font, room)
    if kind == "pixel":  # a hard drop under the pixel letters, and their warm yellow (the old pixel card's)
        _rich(p, tx + 3, base + 3, shown.replace(MARK, ""), big_font, "#0b1a12", "#0b1a12")
        _rich(p, tx, base, shown, big_font, acc, PIXEL_INK)
    else:
        _rich(p, tx, base, shown, big_font, acc)
    if card.small:
        sbase = ty + big_line + 4 + (17 * 1.5 - (sm.ascent() + sm.descent())) / 2 + sm.ascent()
        _text(p, tx, sbase, _elide(card.small, small_font, room), small_font, _q(SOFT))
    if foot_h:
        _foot(p, card, x0, card.h - PAD_BOTTOM - foot_h, w, kind)
    p.end()
    return image


def _rect(x, y, w, h):
    from PySide6.QtCore import QRectF

    return QRectF(x, y, w, h)


_CREW: list[str] = []


def critter_for(name: str) -> str:
    """A Village Critter picture for a viewer (the same one every time): the card's picture spot when there's no
    avatar to show. Read from the store's critter art (Common and Uncommon only), never by importing a plugin."""
    import json

    from sprigcast import plugin_store

    if not _CREW:
        try:
            folder = plugin_store.STORE_DIR / "assets" / "critters"
            rows = json.loads((folder / "village.json").read_text("utf-8"))
            _CREW.extend(str(folder / f"{str(r[1]).lower()}.webp") for r in rows if str(r[2]) in ("common", "uncommon"))
        except Exception:  # noqa: BLE001 (no art: the disc stays plain)
            return ""
    return _CREW[sum(map(ord, (name or "?").lower())) % len(_CREW)] if _CREW else ""


def ordinal(n: int) -> str:
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def split_name(big: str) -> tuple[str, str]:
    """A card line that starts with a marked viewer name: (name, the rest, capitalised); else ("", big)."""
    if big.startswith(MARK) and big.count(MARK) >= 2:
        name, rest = big[1:].split(MARK, 1)
        rest = rest.strip()
        return name, (rest[:1].upper() + rest[1:]) if rest else ""
    return "", big


def marked(name: str) -> str:
    return f"{MARK}{name}{MARK}" if name else ""
