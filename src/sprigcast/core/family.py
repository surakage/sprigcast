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
from dataclasses import dataclass, field, replace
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
PLATFORM = {"twitch": TWITCH, "youtube": "#ff4e45", "kick": "#53fc18", "tiktok": "#25f4ee"}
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
    foot: tuple = ()  # ("bar", share) | ("split", share, [(place, count text)]) | ("dex", left, share, right) | ("quote", text) | ("tiles", [(label, value)])
    #                   | ("pod", [(place, name, count)], middle index) | ("five", [(place, name, taken)])
    sparks: bool = False
    extra: dict = field(default_factory=dict)


def kind_of(look: style.Style) -> str:
    """"canopy" (Night Canopy, the default), "post" (Village Post), "pixel" (Night Canopy Pixel) or "" (another
    look: cards.paint draws it). "season" is a seasonal or holiday look (core/seasons.py)."""
    if look.season:
        return "season"
    if look.rivets:
        return "post"
    if look.corners == "pixel":  # (user 2026-12-08, 0.6 test build 2: the pixel cards were long thin strips,
        return "pixel"          # "stretched and look weird") the family's shapes, in pixel letters and frames
    if look.corners == "leaf" and look.radius is None:
        return "canopy"
    return ""


def wanted(look: style.Style) -> bool:
    """(user 2026-12-09: "i like how the original goal style was before") the plugin cards all draw the glass card
    (cards.paint) now, in every Look. The Alerts card keeps its own box (alert_wanted)."""
    return False


def alert_wanted(look: style.Style) -> bool:
    return True  # (the user's OK'd Alerts card, 2026-12-08: one 640x260 box in every look's colours)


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


def _season():
    """The seasonal look being painted (a seasons.Season), or None."""
    return getattr(_NOW, "season", None)


def _seasonal(look: style.Style):
    from sprigcast.core import seasons

    return seasons.resolve(look.season)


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


def _logo_pill(p, right: float, top: float, place: str, colour: str) -> float | None:
    """The place as its official logo on a pill in its colour (house rule: platform logos, not their names;
    Dew's sweep 34: Raid said "TWITCH"). None when there's no logo for it: the word pill then."""
    from PySide6.QtCore import QByteArray, QRectF
    from PySide6.QtGui import QPen
    from PySide6.QtSvg import QSvgRenderer

    try:
        from sprigcast.app.platform_logos import LOGOS
    except Exception:  # noqa: BLE001  (drawn without the app: the word pill)
        return None
    key = place.strip().lower()
    if key not in LOGOS:
        return None
    h = 12 * 1.5 + 6 + 2
    w = h * 1.7
    box = QRectF(right - w, top, w, h)
    p.setPen(QPen(_q(colour, 0.7), 1.0))
    p.setBrush(_q(colour, 0.16))
    p.drawRoundedRect(box.adjusted(0.5, 0.5, -0.5, -0.5), _r(h / 2), _r(h / 2))
    side = h - 8
    ink = "#ffffff" if key == "tiktok" else colour
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><path fill="{ink}" '
           f'd="{LOGOS[key]}"/></svg>')
    logo = QRectF(box.center().x() - side / 2, top + 4, side, side)
    if key == "youtube":  # its play mark is white, not a hole
        p.setPen(QPen(_q("#ffffff"), 0))
        p.setBrush(_q("#ffffff"))
        p.drawRect(QRectF(logo.x() + side * 0.36, logo.y() + side * 0.33, side * 0.32, side * 0.34))
    QSvgRenderer(QByteArray(svg.encode())).render(p, logo)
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
    if kind == "season":  # (user 2026-12-08) the season's fill, glow and 3 px edge, then its topper, corner, particles
        from sprigcast.core import seasons

        now = _season() or seasons.SEASONS["winter"]
        top = seasons.CARD_TOP  # the box starts a little lower, so the topper can rest on its top edge
        box = QRectF(0, top, w, h - top)
        shape = QPainterPath()
        shape.addRoundedRect(box, radius, radius)
        p.save()
        p.setClipPath(shape)
        p.fillRect(box, _q(now.card))
        glow = QRadialGradient(QPointF(0.12 * w, top + 0.05 * h), max(w * 0.65, h * 1.3) / 2)
        glow.setColorAt(0, _q(now.glow))
        glow.setColorAt(1, _q("#000000", 0.0))
        p.fillRect(box, glow)
        p.restore()
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(_q(now.edge), 3))
        p.drawRoundedRect(box.adjusted(1.5, 1.5, -1.5, -1.5), radius - 1, radius - 1)
        seasons.decorate(p, now, w, h, radius)
        return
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
    return {"bar": 8.0, "split": 8.0 + 12 + 22.5, "dex": 22.5, "quote": 9 + 22.5, "tiles": 2 + 12 + 18 + 30, "five": 62.0,
            "pod": 2 + 32 + 18 + 25.5 + 19.5}.get(kind, 0.0)


def _foot(p, card: Card, x: float, y: float, w: float, kind: str) -> None:
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QFontMetricsF, QPen

    foot, acc = card.foot, card.accent
    what = foot[0]
    if what == "bar":
        _bar(p, x, y, w, foot[1], acc)
    elif what == "split":  # the bar, then each place's own count under it (Goal Tracker, user 2026-12-08)
        _bar(p, x, y, w, foot[1], acc)
        name_f, count_f = _font(13, 800, 0.08), _font(15, 900)
        nm, cm = QFontMetricsF(name_f), QFontMetricsF(count_f)
        base = y + 8 + 12 + (22.5 + cm.capHeight()) / 2
        tx = x
        for place, shown in list(foot[2])[:3]:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(_q(PLATFORM.get(place, acc)))
            dot = 8.0
            spot = QRectF(tx, base - cm.capHeight() / 2 - dot / 2, dot, dot)
            p.drawRect(spot) if getattr(_NOW, "pixel", False) else p.drawEllipse(spot)  # square in pixel letters
            tx += dot + 7
            label = {"twitch": "TWITCH", "youtube": "YOUTUBE", "kick": "KICK"}.get(place, str(place).upper())
            tx += _text(p, tx, base, label, name_f, _q(MUTE)) + 7
            tx += _text(p, tx, base, str(shown), count_f, _q(INK)) + 22
            if tx > x + w:
                break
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
        from sprigcast.core.people_card import fit_lines

        # (user 2026-12-10) a long quote steps smaller to fit its one line before anything is cut
        said, font, m = fit_lines(str(foot[1]), _font(15, 700), w, 22.5, 1, 11)
        _text(p, x, y + 9 + (22.5 + m.capHeight()) / 2, said[0] if said else "", font, _q(SOFT))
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
    _NOW.season = _seasonal(look) if kind == "season" else None
    if _NOW.season is not None:  # the season's accent on every card, whatever colour the plugin brings
        card = replace(card, accent=_NOW.season.accent)
    try:
        return _paint(card, kind, height, detail)
    finally:
        _NOW.pixel = False
        _NOW.season = None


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
    smalls: list[str] = []
    if card.small:  # (user 2026-12-10 "all message should be shown") wrapped onto more lines, smaller, not cut
        from sprigcast.core.people_card import fit_lines

        smalls, small_font, sm = fit_lines(card.small, small_font, room,
                                           body_bottom - body_top - big_line - 4, 3, 13)
    small_step = max(sm.lineSpacing(), small_font.pixelSize() * 1.5) if smalls else 0.0
    small_line = (small_step * len(smalls) + 4) if smalls else 0.0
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
    for n, one in enumerate(smalls):
        sbase = ty + big_line + 4 + n * small_step + (small_step - (sm.ascent() + sm.descent())) / 2 + sm.ascent()
        _text(p, tx, sbase, one, small_font, _q(SOFT))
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



def split_name(big: str) -> tuple[str, str]:
    """A card line that starts with a marked viewer name: (name, the rest, capitalised); else ("", big)."""
    if big.startswith(MARK) and big.count(MARK) >= 2:
        name, rest = big[1:].split(MARK, 1)
        rest = rest.strip()
        return name, (rest[:1].upper() + rest[1:]) if rest else ""
    return "", big


def marked(name: str) -> str:
    return f"{MARK}{name}{MARK}" if name else ""


# The alert card (user OK 2026-12-08, mockup https://claude.ai/artifact/LutrhTTyWLa5AKSAn9jfaG): the same 640 x 260
# box for every kind, a big critter jumping out of its circle on the left, the top line and the place's pill, the
# name in the kind's colour, what they did, a big number on the right, their message, and a line draining over the
# time it shows. Big moments (a big raid, a gift bomb) glow and carry a banner. The entrance burst and the critter's
# jump are drawn at `enter` 0..1; the rest of the time the card is still but for the line.

ALERT_W, ALERT_H = 640.0, 260.0


@dataclass
class Alert:
    accent: str
    top: str  # "New Raid"
    place: str = ""  # "Twitch": the pill, in the place's colour
    place_colour: str = TWITCH
    art: str = ""  # the critter picture
    name: str = ""
    line: str = ""
    num: str = ""  # "24", "T1", "$5.00"
    unit: str = ""  # "Raiders"
    say: str = ""  # their own message
    left: float = 1.0  # the share of its time still to go: the line under it
    enter: float = 1.0  # 0..1 through its entrance (the critter's jump, the burst)
    burst: str = "leaf"  # leaf, star or fly
    flag: str = ""  # "Big Raid": a big moment
    photo: object = None  # the viewer's profile picture (QImage), shown in the circle instead of the critter


def paint_alert(alert: Alert, look: style.Style, height: float, detail: float = 1.0):
    kind = kind_of(look) or "canopy"
    _NOW.pixel = kind == "pixel"
    _NOW.season = _seasonal(look) if kind == "season" else None
    if _NOW.season is not None:  # the alerts match the season too ("alerts and others match", user 2026-12-08)
        alert = replace(alert, accent=_NOW.season.accent)
    try:
        return _paint_alert(alert, kind, height, detail)
    finally:
        _NOW.pixel = False
        _NOW.season = None


def _paint_alert(a: Alert, kind: str, height: float, detail: float):
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QFontMetricsF, QPen, QRadialGradient

    from sprigcast.core import painted

    serif = kind == "post"
    w, h, acc = ALERT_W, ALERT_H, a.accent
    k = height / h
    image, p = painted.canvas(w * k, height, detail)
    p.scale(k, k)
    _frame(p, Card(w, h, acc, a.top), kind)
    if a.flag:  # a big moment: the edge lit in its colour
        p.setBrush(Qt.BrushStyle.NoBrush)
        for width, alpha in ((7.0, 0.18), (3.0, 0.85)):
            p.setPen(QPen(_q(acc, alpha), width))
            if kind == "pixel":
                p.drawPath(style.pixel_path(QRectF(1.5, 1.5, w - 3, h - 3), 6))
            else:
                r = 16.0 if kind == "post" else 22.0
                top = 10.0 if kind == "season" else 0.0  # seasons.CARD_TOP
                p.drawRoundedRect(QRectF(1.5, 1.5 + top, w - 3, h - 3 - top), r - 1, r - 1)
    e = max(0.0, min(1.0, a.enter))
    jump = 1 - (1 - e) ** 3  # ease out
    # The critter: its circle, then the picture over it, a little taller than the circle so it pops out
    side, px, py = 124.0, 24.0, 36.0
    c = QPointF(px + side / 2, py + side / 2)
    halo = QRadialGradient(c, side / 2 + 26)
    halo.setColorAt(side / (side + 52), _q(acc, 0.45))
    halo.setColorAt(1, _q(acc, 0.0))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(halo)
    p.drawEllipse(c, side / 2 + 26, side / 2 + 26)
    g = QRadialGradient(QPointF(px + side * 0.35, py + side * 0.3), side * 0.75)
    g.setColorAt(0, _mix(acc, 0.34, "#1d2b24"))
    g.setColorAt(1, _q("#0e1512"))
    p.setBrush(g)
    p.drawEllipse(QRectF(px, py, side, side))
    p.setPen(QPen(_q("#d8b24c" if serif else acc), 3))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawEllipse(QRectF(px + 1.5, py + 1.5, side - 3, side - 3))
    picture = _art(a.art) if a.art else None  # their partner critter first (user 2026-12-24)
    if a.photo is not None and picture is None:  # else their profile picture, round, in the circle (it grows in as the critter would jump)
        from PySide6.QtGui import QPainterPath

        p.save()
        p.setOpacity(jump)
        clip = QPainterPath()
        clip.addEllipse(QRectF(px + 3, py + 3, side - 6, side - 6))
        p.setClipPath(clip)
        p.drawImage(QRectF(px + 3, py + 3, side - 6, side - 6), a.photo, QRectF(0, 0, a.photo.width(), a.photo.height()))
        p.restore()
        p.setPen(QPen(_q("#d8b24c" if serif else acc), 3))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(QRectF(px + 1.5, py + 1.5, side - 3, side - 3))
    if picture is not None:
        big = 144.0
        p.save()
        p.setOpacity(jump)
        rise = 40 * (1 - jump)
        p.drawImage(QRectF(px - 10, py + side - 4 - big + rise, big, big), picture,
                    QRectF(0, 0, picture.width(), picture.height()))
        p.restore()
    if 0.0 < e < 1.0:  # the burst: bits fly out from the critter and fade
        count = 20 if a.flag else 12
        p.setPen(Qt.PenStyle.NoPen)
        for i in range(count):
            angle = i / count * math.tau + 0.4
            reach = (70 + (i * 37) % 50) * jump
            bx, by = c.x() + math.cos(angle) * reach, c.y() + 20 + math.sin(angle) * reach - 40 * jump
            p.setOpacity(1 - e)
            if a.burst == "fly":
                p.setBrush(_q("#fff6c4"))
                p.drawEllipse(QPointF(bx, by), 3.5, 3.5)
            elif a.burst == "star" or i % 2:
                p.setBrush(_q(acc if a.burst == "star" else GOLD))
                _star(p, bx, by, 7)
            else:
                p.setBrush(_q(LEAF))
                p.drawEllipse(QPointF(bx, by), 6, 3.5)
        p.setOpacity(1.0)
    # Header: top line, pills (place; a big moment's banner first)
    x0, x1 = 162.0, w - PAD_RIGHT
    pill_h = 12 * 1.5 + 6 + 2
    right = x1
    if a.place:
        left = _logo_pill(p, right, 20, a.place, a.place_colour)
        right = (left if left is not None else _pill(p, right, 20, a.place, a.place_colour)) - 6
    if a.flag:
        right = _solid_pill(p, right, 20, a.flag, acc) - 6
    top_font = _font(13, 900, 0.16)
    tm = QFontMetricsF(top_font)
    _text(p, x0, 20 + (pill_h + tm.capHeight()) / 2, _elide(a.top.upper(), top_font, right - x0 - 12), top_font,
          _q(acc))
    line_y = 20 + pill_h + 8
    p.fillRect(_rect(x0, line_y, x1 - x0, 1), _q(HAIR))
    # Foot: their message, then the line draining (from the card's own left padding, under the critter too)
    bar_y = h - 18 - 6
    say_font = _font(16, 700)
    say_font.setItalic(not _pixel())
    sm = QFontMetricsF(say_font)
    foot_top = bar_y - (8 + 22.0 if a.say else 0)
    if a.say:
        _text(p, PAD_LEFT, foot_top + (22 + sm.capHeight()) / 2, _elide(f"“{a.say}”", say_font, x1 - PAD_LEFT),
              say_font, _q(SOFT))
    _bar(p, PAD_LEFT, bar_y, x1 - PAD_LEFT, max(0.0, min(1.0, a.left)), acc, 6.0)
    # Body: name and what they did, the number on the right, centred between the hairline and the foot
    body_top, body_bottom = line_y + 1, foot_top - 4
    num_w = 0.0
    if a.num:
        num_px = _fit_px(a.num, 40, 700 if serif else 900, 150, serif)  # "$100.00" smaller, never cut
        num_font = _font(num_px, 700 if serif else 900, -0.01, serif, True)
        unit_font = _font(11, 900, 0.12)
        nm, um = QFontMetricsF(num_font), QFontMetricsF(unit_font)
        num_text = _elide(a.num, num_font, 180)
        num_w = max(112.0, nm.horizontalAdvance(num_text) + 28, um.horizontalAdvance(a.unit.upper()) + 28)
        num_h = 40 + 4 + 14 + 16
        bx, by = x1 - num_w, body_top + (body_bottom - body_top - num_h) / 2
        p.setPen(QPen(_q(acc, 0.45), 1))
        p.setBrush(_q(acc, 0.14))
        p.drawRoundedRect(QRectF(bx + 0.5, by + 0.5, num_w - 1, num_h - 1), _r(16), _r(16))
        base = by + 8 + (40 + nm.capHeight()) / 2 - 6
        if kind == "pixel":
            _text(p, bx + (num_w - nm.horizontalAdvance(num_text)) / 2 + 3, base + 6 + 3, num_text, num_font,
                  _q("#0b1a12"))
        _text(p, bx + (num_w - nm.horizontalAdvance(num_text)) / 2, base + 6, num_text, num_font, _q(acc))
        unit = a.unit.upper()
        _text(p, bx + (num_w - um.horizontalAdvance(unit)) / 2, by + num_h - 12, unit, unit_font, _q(SOFT))
        num_w += 16
    room = x1 - num_w - x0
    name_px = _fit_px(a.name, 34, 700 if serif else 900, room, serif)
    name_font = _font(name_px, 700 if serif else 900, -0.01, serif, True)
    line_font = _font(18, 800)
    nm, lm = QFontMetricsF(name_font), QFontMetricsF(line_font)
    name_line, line_line = name_px * 1.08, (18 * 1.5 if a.line else 0.0)
    block = name_line + (3 + line_line if a.line else 0)
    ty = body_top + (body_bottom - body_top - block) / 2
    base = ty + (name_line - (nm.ascent() + nm.descent())) / 2 + nm.ascent()
    name = _elide(a.name, name_font, room)
    if kind == "pixel":
        _text(p, x0 + 3, base + 3, name, name_font, _q("#0b1a12"))
    _text(p, x0, base, name, name_font, _q(acc))
    if a.line:
        lbase = ty + name_line + 3 + (line_line - (lm.ascent() + lm.descent())) / 2 + lm.ascent()
        _text(p, x0, lbase, _elide(a.line, line_font, room), line_font, _q(INK))
    p.end()
    return image


def _star(p, x: float, y: float, r: float) -> None:
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QPolygonF

    pts = []
    for i in range(8):
        reach = r if i % 2 == 0 else r * 0.35
        angle = i * math.pi / 4 - math.pi / 2
        pts.append(QPointF(x + math.cos(angle) * reach, y + math.sin(angle) * reach))
    p.drawPolygon(QPolygonF(pts))


def _solid_pill(p, right: float, top: float, text: str, colour: str) -> float:
    """A filled pill (a big moment's banner) ending at `right`; returns its left edge."""
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QFontMetricsF

    font = _font(12, 900, 0.14)
    word = text.upper()
    m = QFontMetricsF(font)
    pw, ph = m.horizontalAdvance(word) + 24, 12 * 1.5 + 6 + 2
    box = QRectF(right - pw, top, pw, ph)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(_q(colour))
    p.drawRoundedRect(box, _r(ph / 2), _r(ph / 2))
    _text(p, box.left() + 12, top + (ph + m.capHeight()) / 2, word, font, _q("#0b0f0d"))
    return box.left()
