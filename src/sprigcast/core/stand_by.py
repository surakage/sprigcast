"""The Stand By card: a joke "PLEASE STAND BY / Technical Difficulties" picture shown in place of a camera.

A streamer puts a camera, capture card or phone leaf on Stand By (right-click, hotkey, Control API or the
phone's Privacy Pause) and the stream keeps going with this card in that leaf's box. The camera isn't broken;
the card is a joke that hides whatever the streamer doesn't want to show.

It is one still picture: paint() draws it once per (style, line, size) and keeps it, so a leaf on Stand By
costs one upload and nothing per frame. Every drawing here is SprigCast's own (plain bars, a knocked-out TV),
no copied picture.

Styles:
- "bars": retro TV bars that melt down the screen, a taped sticky note "BRB, fixing it with tape".
- "dark" / "light": Night Canopy / Morning Canopy colors with a knocked-out little TV (X eyes, bandage, smoke).
"""

from __future__ import annotations

import random

STYLES = ("bars", "dark", "light")
STYLE_NAMES = {"bars": "Color Bars", "dark": "Canopy Dark", "light": "Canopy Light"}
TITLE = "PLEASE STAND BY"
SUBTITLE = "Technical Difficulties"
JOKES = (
    "Our camera saw something it can't unsee.",
    "Error 404: Face Not Found",
    "A technician has been sent. They are also confused.",
    "Have you tried turning the streamer off and on again?",
    "The hamster that powers the camera is on break.",
    "Nothing to see here. Literally.",
    "We're legally not allowed to show you this.",
    "Camera is buffering its feelings.",
    "BRB, untangling cables.",
    "Paused for snack reasons.",
)
LINE_MOST = 60  # letters in a streamer's own line (it is fitted, never cut, but stays one line)

BARS = ("#c0c0c0", "#c0c000", "#00c0c0", "#00c000", "#c000c0", "#c00000", "#0000c0")
LOW = ("#0000c0", "#131313", "#c000c0", "#131313", "#00c0c0", "#131313", "#c0c0c0")
STRIP = ("#00214c", "#ffffff", "#32006a", "#131313", "#090909", "#131313", "#1d1d1d", "#131313")

_PAINTED: dict[tuple, object] = {}  # (style, line, w, h) -> QImage
MOST_KEPT = 12
_LAST_JOKE: list[str] = []


def next_joke() -> str:
    """A joke line for a new Stand By, never the same one twice in a row."""
    choices = [j for j in JOKES if j not in _LAST_JOKE[-1:]]
    joke = random.choice(choices)
    _LAST_JOKE[:] = [joke]
    return joke


def paint(style: str, line: str, w: int, h: int):
    """The Stand By card at w x h (a QImage, premultiplied ARGB). line = the small bottom line (a joke or the
    streamer's own words; empty = none). Kept per size, so asking again is free."""
    style = style if style in STYLES else "bars"
    line = (line or "").strip()[:LINE_MOST]
    w, h = max(16, int(w)), max(16, int(h))
    key = (style, line, w, h)
    image = _PAINTED.get(key)
    if image is None:
        if len(_PAINTED) >= MOST_KEPT:
            _PAINTED.pop(next(iter(_PAINTED)))
        image = _PAINTED[key] = _draw(style, line, w, h)
    return image


def _draw(style: str, line: str, w: int, h: int):
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QColor, QImage, QPainter

    from sprigcast.core import painted

    painted.brand_fonts()
    image = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(QColor("#0e0e10"))
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    try:
        if style == "bars":
            band, colours = _bars(p, w, h)
        else:
            band, colours = _canopy(p, w, h, style == "dark")
        _words(p, w, h, band, colours, line)
    finally:
        p.end()
    return image


def _rect(p, x0, y0, x1, y1, colour):
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QColor

    p.fillRect(QRectF(x0, y0, x1 - x0, y1 - y0), QColor(colour))


def _bars(p, w, h):
    """Melting color bars, a black band for the words, a dark strip at the foot. Returns the band's (top, bottom)."""
    from PySide6.QtCore import QPointF, QRectF
    from PySide6.QtGui import QColor

    tall = h > w
    bh = h * (0.5 if tall else 0.58)
    bw = w / 7
    for i, c in enumerate(BARS):
        _rect(p, i * bw, 0, (i + 1) * bw + 1, bh, c)
    lh = h * 0.07
    for i, c in enumerate(LOW):
        _rect(p, i * bw, bh, (i + 1) * bw + 1, bh + lh, c)
    sh = h * 0.06
    sw = w / len(STRIP)
    for i, c in enumerate(STRIP):
        _rect(p, i * sw, h - sh, (i + 1) * sw + 1, h, c)
    drips = random.Random(7)  # the same drips every time
    for i, c in enumerate(BARS):
        p.setBrush(QColor(c))
        for k in range(2):
            x = i * bw + bw * (0.25 + 0.5 * k)
            dw = max(6.0, bw * 0.12)
            length = h * drips.uniform(0.03, 0.09)
            p.drawRoundedRect(QRectF(x - dw / 2, bh - 4, dw, length + 4), dw / 2, dw / 2)
            p.drawEllipse(QPointF(x, bh + length + dw * 0.1), dw * 0.7, dw * 0.7)
    _sticky_note(p, w, h, bh, tall)
    return (bh + lh, h - sh), ("#ffd640", "#ffffff", "#0e0e10")


def _sticky_note(p, w, h, bars_bottom, tall):
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QFontMetricsF, QPolygonF

    nw = min(w, h) * (0.5 if tall else 0.30)
    nh = nw * 0.62
    x = w * (0.38 if tall else 0.62)
    y = bars_bottom * 0.18
    p.save()
    p.translate(x + nw / 2, y + nh / 2)
    p.rotate(8)
    p.translate(-nw / 2, -nh / 2)
    p.fillRect(QRectF(3, 5, nw, nh), QColor(0, 0, 0, 60))  # a soft shadow
    p.fillRect(QRectF(0, 0, nw, nh), QColor("#ffec78"))
    p.fillRect(QRectF(0, 0, nw, nh * 0.16), QColor("#f2d65a"))
    font = _fit(["BRB,", "fixing it with tape"], "Nunito", 800, nh * 0.2, nw * 0.86)
    p.setFont(font)
    p.setPen(QColor("#3c3214"))
    fm = QFontMetricsF(font)
    top = nh * 0.30
    for k, text in enumerate(("BRB,", "fixing it with tape")):
        p.drawText(QRectF(0, top + k * fm.height() * 1.05, nw, fm.height()), Qt.AlignmentFlag.AlignHCenter, text)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(225, 225, 215, 220))  # the tape
    p.drawPolygon(QPolygonF([QPointF(nw * 0.36, -nh * 0.08), QPointF(nw * 0.62, -nh * 0.05),
                             QPointF(nw * 0.61, nh * 0.1), QPointF(nw * 0.35, nh * 0.07)]))
    p.restore()


def _canopy(p, w, h, dark):
    """The brand card: Night or Morning Canopy, thin bars at top and foot, a knocked-out little TV."""
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QPen

    bg = QColor("#14211b" if dark else "#eef4ef")
    fg = "#ecf3ee" if dark else "#1f2e27"
    accent = "#ffc44d" if dark else "#b07000"
    p.fillRect(QRectF(0, 0, w, h), bg)
    rh = max(8.0, h * 0.035)
    bw = w / 7
    for i, c in enumerate(BARS):
        _rect(p, i * bw, 0, (i + 1) * bw + 1, rh, c)
        _rect(p, i * bw, h - rh, (i + 1) * bw + 1, h, c)
    tall = h > w
    cx = w / 2
    s = w * 0.22 if tall else min(w, h) * 0.16
    ty = h * (0.36 if tall else 0.30)
    lw = max(3.0, s / 14)
    iw = s * 1.6 / 7
    for i, c in enumerate(BARS):  # its screen
        _rect(p, cx - s * 0.8 + i * iw, ty - s * 0.48, cx - s * 0.8 + (i + 1) * iw + 0.5, ty + s * 0.48, c)
    pen = QPen(QColor(fg), lw)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRoundedRect(QRectF(cx - s, ty - s * 0.7, 2 * s, 1.4 * s), s / 5, s / 5)
    p.drawLine(QPointF(cx - s / 3, ty - s * 0.7), QPointF(cx - s * 0.7, ty - s * 1.1))
    p.drawLine(QPointF(cx + s / 3, ty - s * 0.7), QPointF(cx + s * 0.7, ty - s * 1.1))
    # knocked out: X eyes and a frown
    e = s * 0.16
    for ex in (cx - s * 0.38, cx + s * 0.38):
        ey = ty - s * 0.12
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#141414"))
        p.drawEllipse(QPointF(ex, ey), e * 1.3, e * 1.3)
        p.setPen(_pen("#ffffff", lw))
        p.drawLine(QPointF(ex - e * 0.8, ey - e * 0.8), QPointF(ex + e * 0.8, ey + e * 0.8))
        p.drawLine(QPointF(ex - e * 0.8, ey + e * 0.8), QPointF(ex + e * 0.8, ey - e * 0.8))
    p.setPen(_pen("#141414", lw + 2))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawArc(QRectF(cx - s * 0.3, ty + s * 0.12, s * 0.6, s * 0.43), 20 * 16, 140 * 16)
    # a bandage on its corner
    bs = s * 0.32
    for angle in (35, -55):
        p.save()
        p.translate(cx + s * 0.82, ty - s * 0.58)
        p.rotate(-angle)
        p.setPen(QPen(QColor("#966e50"), 2))
        p.setBrush(QColor("#e8be96"))
        p.drawRoundedRect(QRectF(-bs, -bs * 0.35, bs * 2, bs * 0.7), bs / 3, bs / 3)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#fae1c8"))
        p.drawRect(QRectF(-bs * 0.3, -bs * 0.23, bs * 0.6, bs * 0.46))
        p.restore()
    # smoke
    p.setPen(QPen(QColor("#96a09b" if dark else "#aab4af"), lw))
    p.setBrush(Qt.BrushStyle.NoBrush)
    for ox, oy, r in ((0.55, -1.25, 0.13), (0.75, -1.45, 0.17), (0.98, -1.62, 0.21)):
        p.drawEllipse(QPointF(cx + s * ox, ty + s * oy), s * r, s * r)
    p.setPen(Qt.PenStyle.NoPen)
    return (ty + s * 0.9, h - rh), (accent, fg, bg.name())


def _pen(colour, width):
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QColor, QPen

    pen = QPen(QColor(colour), width)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    return pen


def _fit(texts, family, weight, px, room):
    """The biggest font (up to px) at which every text fits in room."""
    from PySide6.QtGui import QFont, QFontMetricsF

    from sprigcast.core import style

    if family == "press start 2p":
        family = style.bundled_family("press start 2p") or "Press Start 2P"
    px = max(8, int(px))
    while True:
        f = QFont()
        f.setFamilies([family, "Nunito", "sans-serif"])
        f.setPixelSize(px)
        f.setWeight(QFont.Weight(weight))
        fm = QFontMetricsF(f)
        if px <= 8 or all(fm.horizontalAdvance(t) <= room for t in texts):
            return f
        px -= 1


def _joke_lines(line, px, room):
    """The bottom line as one line, or two when one line would have to shrink below 3/4 of its size."""
    from PySide6.QtGui import QFontMetricsF

    if not line:
        return []
    if QFontMetricsF(_fit([line], "Nunito", 600, px, room)).height() >= QFontMetricsF(
            _fit(["x"], "Nunito", 600, px * 0.75, room)).height():
        return [line]
    words = line.split()
    if len(words) < 2:
        return [line]
    best = min(range(1, len(words)), key=lambda k: abs(len(" ".join(words[:k])) - len(" ".join(words[k:]))))
    return [" ".join(words[:best]), " ".join(words[best:])]


def _words(p, w, h, band, colours, line):
    """PLEASE STAND BY (two lines on a tall card), Technical Difficulties and the joke line, centered in band."""
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QFontMetricsF

    accent, fg, bg = colours
    top, bottom = band
    tall = h > w
    base = w * 0.13 if tall else h * (0.065 if accent == "#ffd640" else 0.085)
    room = w * 0.86
    titles = ["PLEASE", "STAND BY"] if tall else [TITLE]
    f1 = _fit(titles, "press start 2p", 400, base, room)
    f2 = _fit([SUBTITLE], "Nunito", 800, base * (0.75 if tall else 0.95), room)
    lines = _joke_lines(line, max(12.0, base * 0.5), room)
    f3 = _fit(lines, "Nunito", 600, max(12.0, base * 0.5), room) if line else None
    m1, m2 = QFontMetricsF(f1), QFontMetricsF(f2)
    gap = m1.height() * 0.6
    total = len(titles) * m1.height() + (len(titles) - 1) * m1.height() * 0.4 + gap + m2.height()
    if f3 is not None:
        total += gap / 2 + QFontMetricsF(f3).height() * len(lines)
    y = max(top, (top + bottom) / 2 - total / 2)
    centre = Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop
    p.setPen(QColor(accent))
    p.setFont(f1)
    for t in titles:
        p.drawText(QRectF(0, y, w, m1.height()), centre, t)
        y += m1.height() * 1.4
    y += gap - m1.height() * 0.4
    p.setPen(QColor(fg))
    p.setFont(f2)
    p.drawText(QRectF(0, y, w, m2.height()), centre, SUBTITLE)
    y += m2.height() + gap / 2
    if f3 is not None:
        a, b = QColor(fg), QColor(bg)
        p.setPen(QColor(round(a.red() * 0.7 + b.red() * 0.3), round(a.green() * 0.7 + b.green() * 0.3),
                        round(a.blue() * 0.7 + b.blue() * 0.3)))
        p.setFont(f3)
        for text in lines:
            p.drawText(QRectF(0, y, w, QFontMetricsF(f3).height()), centre, text)
            y += QFontMetricsF(f3).height()
