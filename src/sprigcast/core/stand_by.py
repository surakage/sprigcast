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

# Privacy covers (user 2026-12-16): SprigCast's own picture stickers (data/privacy/<key>.webp, 512 px, about 50 KB
# each) on a Night Canopy card, each with its own words. Listed after the drawn styles.
PICTURES = ("secret", "vault", "undercover", "stop", "bouncer", "witness", "censored", "padlock", "napping",
            "curtain")
STYLES = ("bars", "dark", "light", "static", "loading", "construction", "paused", "coffee", *PICTURES)
STYLE_NAMES = {"bars": "Color Bars", "dark": "Canopy Dark", "light": "Canopy Light", "static": "TV Static",
               "loading": "Stuck Loading", "construction": "Under Construction", "paused": "Game Paused",
               "coffee": "Coffee Break", "secret": "Shh, Secret", "vault": "The Vault", "undercover": "Undercover",
               "stop": "Hold Up", "bouncer": "Backstage Only", "witness": "Identity Hidden", "censored": "Censored",
               "padlock": "Private", "napping": "Do Not Disturb", "curtain": "Behind the Curtain"}
SURPRISE = "random"  # stand_by_style "random": a different style each time Stand By goes on (pick_style)
# Each style's own words (title lines wide, title lines tall, subtitle): the same joke, told its own way
WORDS = {
    "loading": (["LOADING... 99%"], ["LOADING...", "99%"], "Please Stand By"),
    "construction": (["UNDER CONSTRUCTION"], ["UNDER", "CONSTRUCTION"], "Please Stand By"),
    "paused": (["GAME PAUSED"], ["GAME", "PAUSED"], "Press Start to Continue"),
    "coffee": (["BRB: COFFEE"], ["BRB:", "COFFEE"], "Please Stand By"),
    "secret": (["SHHH... SECRET"], ["SHHH...", "SECRET"], "Back in a moment"),
    "vault": (["LOCKED IN THE VAULT"], ["LOCKED IN", "THE VAULT"], "Nothing to see here"),
    "undercover": (["UNDERCOVER"], ["UNDER", "COVER"], "You didn't see anything"),
    "stop": (["HOLD UP!"], ["HOLD", "UP!"], "Private moment, back soon"),
    "bouncer": (["BACKSTAGE ONLY"], ["BACKSTAGE", "ONLY"], "Not on the list, sorry"),
    "witness": (["IDENTITY HIDDEN"], ["IDENTITY", "HIDDEN"], "For their own protection"),
    "censored": (["CENSORED"], ["CENSORED"], "Wrapped up for now"),
    "padlock": (["PRIVATE"], ["PRIVATE"], "Locked for a sec"),
    "napping": (["DO NOT DISTURB"], ["DO NOT", "DISTURB"], "Napping, back soon"),
    "curtain": (["BEHIND THE CURTAIN"], ["BEHIND THE", "CURTAIN"], "The show resumes shortly"),
}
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
    "The camera is shy right now.",
    "Plot twist incoming. Please hold.",
    "Our intern unplugged something.",
    "Reticulating splines...",
    "Still talking, just not showing. Trust us.",
)
LINE_MOST = 60  # letters in a streamer's own line (it is fitted, never cut, but stays one line)

BARS = ("#c0c0c0", "#c0c000", "#00c0c0", "#00c000", "#c000c0", "#c00000", "#0000c0")
LOW = ("#0000c0", "#131313", "#c000c0", "#131313", "#00c0c0", "#131313", "#c0c0c0")
STRIP = ("#00214c", "#ffffff", "#32006a", "#131313", "#090909", "#131313", "#1d1d1d", "#131313")

_PAINTED: dict[tuple, object] = {}  # (style, line, w, h) -> QImage
MOST_KEPT = 12
_LAST_JOKE: list[str] = []


def pick_style(chosen: str, last: str = "") -> str:
    """The style to show: the chosen one, or for Surprise Me a random one (never the last one again)."""
    if chosen in STYLES:
        return chosen
    return random.choice([s for s in STYLES if s != last])


def shown(settings: dict) -> tuple[str, str]:
    """(style, line) to paint for a leaf's settings: Surprise Me's pick of this time (stand_by_look) or the chosen
    style, and the line picked when Stand By went on."""
    chosen = str(settings.get("stand_by_style") or "bars")
    style = settings.get("stand_by_look") if chosen == SURPRISE else chosen
    return (style if style in STYLES else "bars"), str(settings.get("stand_by_line") or "")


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
        drawer = {"bars": _bars, "static": _static, "loading": _loading, "construction": _construction,
                  "paused": _paused, "coffee": _coffee}.get(style)
        if style in PICTURES:
            _picture_card(p, w, h, style, line)
            return image
        if drawer is not None:
            band, colours = drawer(p, w, h)
        else:
            band, colours = _canopy(p, w, h, style == "dark")
        _words(p, w, h, band, colours, line, style)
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

    from sprigcast.core import style, system_fonts

    if family == "press start 2p":
        family = style.bundled_family("press start 2p") or "Press Start 2P"
    px = max(8, int(px))
    while True:
        f = QFont()
        f.setFamilies([family, "Nunito", *system_fonts.sans()])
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


def _words(p, w, h, band, colours, line, style="bars"):
    """PLEASE STAND BY (two lines on a tall card), Technical Difficulties and the joke line, centered in band."""
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QFontMetricsF

    accent, fg, bg = colours
    top, bottom = band
    tall = h > w
    base = w * 0.13 if tall else h * (0.065 if style in ("bars", "static") else 0.085)
    room = w * 0.86
    wide_titles, tall_titles, subtitle = WORDS.get(style, ([TITLE], ["PLEASE", "STAND BY"], SUBTITLE))
    titles = tall_titles if tall else wide_titles
    f1 = _fit(titles, "press start 2p", 400, base, room)
    f2 = _fit([subtitle], "Nunito", 800, base * (0.75 if tall else 0.95), room)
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
    p.drawText(QRectF(0, y, w, m2.height()), centre, subtitle)
    y += m2.height() + gap / 2
    if f3 is not None:
        a, b = QColor(fg), QColor(bg)
        p.setPen(QColor(round(a.red() * 0.7 + b.red() * 0.3), round(a.green() * 0.7 + b.green() * 0.3),
                        round(a.blue() * 0.7 + b.blue() * 0.3)))
        p.setFont(f3)
        for text in lines:
            p.drawText(QRectF(0, y, w, QFontMetricsF(f3).height()), centre, text)
            y += QFontMetricsF(f3).height()


def _plain(p, w, h, colour):
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QColor

    p.fillRect(QRectF(0, 0, w, h), QColor(colour))


def _static(p, w, h):
    """TV snow (a still, seeded: the same every time) with a black band for the words."""
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QColor

    _plain(p, w, h, "#202020")
    noise = random.Random(11)
    cell = max(4, round(min(w, h) / 90))
    for y in range(0, h, cell):
        shade_row = noise.randint(-20, 20)  # a few brighter rolling lines
        for x in range(0, w, cell):
            v = max(0, min(255, noise.randint(30, 230) + shade_row))
            p.fillRect(QRectF(x, y, cell, cell), QColor(v, v, v))
    tall = h > w
    top, bottom = (h * 0.34, h * 0.70) if tall else (h * 0.30, h * 0.72)
    p.fillRect(QRectF(0, top, w, bottom - top), QColor(10, 10, 12, 235))
    return (top, bottom), ("#ffd640", "#ffffff", "#0e0e10")


def _loading(p, w, h):
    """A loading bar stuck at 99% and a spinner that gave up."""
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor

    _plain(p, w, h, "#14211b")
    tall = h > w
    bw, bh = w * (0.7 if tall else 0.5), max(14.0, h * 0.045)
    x, y = (w - bw) / 2, h * (0.30 if tall else 0.26)
    p.setPen(_pen("#ecf3ee", max(3.0, bh * 0.18)))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRoundedRect(QRectF(x, y, bw, bh), bh / 2, bh / 2)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#4fd08a"))
    inset = bh * 0.22
    p.drawRoundedRect(QRectF(x + inset, y + inset, (bw - 2 * inset) * 0.99, bh - 2 * inset), bh / 3, bh / 3)
    r = bh * 1.1  # the spinner: dots fading round, one fallen off
    cx, cy = w / 2, y - r * 2.2
    for k in range(8):
        import math

        a = k / 8 * math.tau
        p.setBrush(QColor(236, 243, 238, 60 + k * 24))
        p.drawEllipse(QPointF(cx + math.cos(a) * r, cy + math.sin(a) * r), r * 0.18, r * 0.18)
    p.setBrush(QColor("#ecf3ee"))
    p.drawEllipse(QPointF(cx + r * 1.9, cy + r * 1.6), r * 0.18, r * 0.18)  # the one that fell
    return (y + bh * 1.6, h * 0.95), ("#ffc44d", "#ecf3ee", "#14211b")


def _construction(p, w, h):
    """Caution stripes at top and foot and a traffic cone."""
    from PySide6.QtCore import QPointF, QRectF
    from PySide6.QtGui import QColor, QPolygonF

    _plain(p, w, h, "#1c1c1c")
    sh = max(18.0, h * 0.07)
    for y0 in (0.0, h - sh):
        p.save()
        p.setClipRect(QRectF(0, y0, w, sh))
        p.fillRect(QRectF(0, y0, w, sh), QColor("#ffc928"))
        p.setBrush(QColor("#151515"))
        step = sh * 1.4
        x = -sh
        while x < w + sh:
            p.drawPolygon(QPolygonF([QPointF(x, y0 + sh), QPointF(x + step / 2, y0 + sh),
                                     QPointF(x + step / 2 + sh, y0), QPointF(x + sh, y0)]))
            x += step
        p.restore()
    tall = h > w
    s = w * 0.3 if tall else h * 0.2
    cx, base = w / 2, h * (0.40 if tall else 0.42)
    p.setBrush(QColor("#ff7a1a"))
    p.drawPolygon(QPolygonF([QPointF(cx - s * 0.12, base - s), QPointF(cx + s * 0.12, base - s),
                             QPointF(cx + s * 0.45, base), QPointF(cx - s * 0.45, base)]))
    p.setBrush(QColor("#f4f4f4"))
    for t0, t1 in ((0.35, 0.5), (0.65, 0.8)):
        def at(t):
            return s * (0.12 + (0.45 - 0.12) * t)
        p.drawPolygon(QPolygonF([QPointF(cx - at(t0), base - s + s * t0), QPointF(cx + at(t0), base - s + s * t0),
                                 QPointF(cx + at(t1), base - s + s * t1), QPointF(cx - at(t1), base - s + s * t1)]))
    p.setBrush(QColor("#ff7a1a"))
    p.drawRoundedRect(QRectF(cx - s * 0.6, base, s * 1.2, s * 0.12), s * 0.04, s * 0.04)
    return (base + s * 0.2, h - sh), ("#ffc928", "#ffffff", "#1c1c1c")


def _paused(p, w, h):
    """A game's pause screen: pause bars and three pixel hearts, one empty."""
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QColor

    _plain(p, w, h, "#1a1630")
    tall = h > w
    u = (w * 0.022) if tall else (h * 0.012)
    for y in range(0, h, max(2, round(u * 0.6))):  # scanlines
        if (y // max(2, round(u * 0.6))) % 2:
            p.fillRect(QRectF(0, y, w, max(1, round(u * 0.3))), QColor(0, 0, 0, 50))
    s = u * 10
    cx, cy = w / 2, h * (0.26 if tall else 0.24)
    for dx in (-0.55, 0.15):
        p.fillRect(QRectF(cx + s * dx, cy - s * 0.6, s * 0.4, s * 1.2), QColor("#ffffff"))
    heart = ["01100110", "11111111", "11111111", "01111110", "00111100", "00011000"]
    px = u * 0.9
    for k in range(3):
        hx = cx + (k - 1) * px * 11 - px * 4
        hy = cy + s * 0.95
        for r, row in enumerate(heart):
            for c, bit in enumerate(row):
                if bit == "1":
                    full = k < 2
                    p.fillRect(QRectF(hx + c * px, hy + r * px, px, px), QColor("#ff4d6d" if full else "#4a4566"))
    return (cy + s * 0.95 + px * 8, h * 0.95), ("#ffd640", "#ffffff", "#1a1630")


def _coffee(p, w, h):
    """Morning Canopy with a big mug and steam."""
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QPainterPath

    _plain(p, w, h, "#eef4ef")
    tall = h > w
    s = w * 0.3 if tall else h * 0.2
    cx, top = w / 2, h * (0.26 if tall else 0.22)
    p.setBrush(QColor("#7a4b2a"))
    p.drawRoundedRect(QRectF(cx - s * 0.55, top, s * 1.1, s), s * 0.12, s * 0.12)
    p.setPen(_pen("#7a4b2a", s * 0.12))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawEllipse(QPointF(cx + s * 0.62, top + s * 0.45), s * 0.22, s * 0.25)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#4fd08a"))
    p.drawEllipse(QPointF(cx, top + s * 0.55), s * 0.16, s * 0.16)  # a little leaf mark on the mug
    p.setPen(_pen("#9fb0a7", max(3.0, s * 0.05)))
    p.setBrush(Qt.BrushStyle.NoBrush)
    for dx in (-0.25, 0.0, 0.25):
        path = QPainterPath(QPointF(cx + s * dx, top - s * 0.08))
        path.cubicTo(QPointF(cx + s * (dx - 0.15), top - s * 0.3), QPointF(cx + s * (dx + 0.15), top - s * 0.45),
                     QPointF(cx + s * dx, top - s * 0.65))
        p.drawPath(path)
    p.setPen(Qt.PenStyle.NoPen)
    _rect(p, cx - s * 0.75, top + s, cx + s * 0.75, top + s * 1.06, "#c9d6cd")  # the table
    return (top + s * 1.2, h * 0.95), ("#b07000", "#1f2e27", "#eef4ef")


# Privacy covers ------------------------------------------------------------------------------------------------

_STICKERS: dict[str, object] = {}  # key -> QImage, read once


def sticker(key: str):
    """A privacy cover's picture (QImage with see-through edges), read from data/privacy once; None if missing."""
    if key not in _STICKERS:
        from pathlib import Path

        from PySide6.QtGui import QImage

        image = QImage(str(Path(__file__).resolve().parents[1] / "data" / "privacy" / f"{key}.webp"))
        _STICKERS[key] = None if image.isNull() else image
    return _STICKERS[key]


def _picture_card(p, w, h, style, line):
    """Night Canopy with a soft glow, the sticker (left on a wide card, on top on a tall one) and its words beside
    or under it. Colors as the Canopy Dark card."""
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QRadialGradient

    bg = QColor("#14211b")
    p.fillRect(QRectF(0, 0, w, h), bg)
    tall = h > w
    if tall:
        box = QRectF(w * 0.12, h * 0.07, w * 0.76, h * 0.46)
        words = (0.0, w, h * 0.54, h * 0.95)
    else:
        box = QRectF(w * 0.05, h * 0.1, w * 0.42, h * 0.8)
        words = (w * 0.47, w * 0.50, h * 0.08, h * 0.92)
    glow = QRadialGradient(box.center(), max(box.width(), box.height()) * 0.62)
    glow.setColorAt(0.0, QColor(61, 220, 132, 70))
    glow.setColorAt(1.0, QColor(61, 220, 132, 0))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(glow)
    p.drawEllipse(box.center(), box.width() * 0.62, box.height() * 0.62)
    picture = sticker(style)
    if picture is not None:
        size = picture.size().scaled(round(box.width()), round(box.height()), Qt.AspectRatioMode.KeepAspectRatio)
        shown = picture.scaled(size, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        p.drawImage(QPointF(box.center().x() - shown.width() / 2, box.center().y() - shown.height() / 2), shown)
    x0, ww, top, bottom = words
    p.save()
    p.translate(x0, 0)
    _words(p, round(ww), h if tall else max(h, round(ww) + 1), (top, bottom), ("#ffc44d", "#ecf3ee", "#14211b"),
           line, style)
    p.restore()
