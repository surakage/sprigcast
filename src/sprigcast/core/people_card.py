"""Cards with viewers' pictures on the glass card (user 2026-12-09): under First Five's words, its five places
with each viewer's picture, 1st in the middle with a crown, 2nd and 3rd beside it, 4th and 5th beside those;
Roll Call's top three the same way; Fan Crown's one crowned viewer; and the alert: picture, name, what they did
and where. Round or Square, as the look's corners say.

A picture is a QImage (core/avatars.py, the viewer's own) or a path (a Village Critter while there is none).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sprigcast.core import cards, style

# 1st in the middle, then outwards: the order the places are drawn left to right, for 1 to 5 places
ORDER = {1: (0,), 2: (1, 0), 3: (1, 0, 2), 4: (3, 1, 0, 2), 5: (3, 1, 0, 2, 4)}
SIZES = (132, 104, 104, 84, 84)  # each place's picture, box units: 1st biggest
TALL = 400  # the cards with a row of pictures are this tall (box units), the words card's H stays 220


@dataclass(frozen=True)
class Person:
    name: str
    picture: Any = None  # QImage, a file path, or None (a plain disc with the first letter)
    place: str = ""  # "1st", "2nd"...
    crown: bool = False
    open: bool = False  # a place not taken yet


def face(name: str):
    """A viewer's picture for a card: their own profile picture once read (core/avatars.py), else their Village
    Critter (the same one every time)."""
    from sprigcast.core import avatars, family

    return avatars.by_name(name) or (family.critter_for(name) if name else None)


def is_square(look: style.Style) -> bool:
    return look.corners == "square" or look.corners == "pixel" or look.radius == 0


def _picture(p, picture, rect, look: style.Style, ring: str, ring_w: float, name: str, detail: float,
             dim: bool = False) -> None:
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QFont, QImage, QPainterPath, QPen

    path = QPainterPath()
    if is_square(look):
        path.addRoundedRect(rect, rect.width() * 0.12, rect.width() * 0.12)
    else:
        path.addEllipse(rect)
    p.save()
    p.setPen(Qt.PenStyle.NoPen)
    back = style.qcolor(look.card)
    back = QColor(back).darker(140)
    back.setAlpha(230)
    p.setBrush(back)
    p.drawPath(path)
    image = None
    if isinstance(picture, QImage) and not picture.isNull():
        image = picture
    elif isinstance(picture, str) and picture:
        image = _read(picture, round(rect.width() * max(1.0, detail)))
    if image is not None and not dim:
        p.setClipPath(path)
        side = min(image.width(), image.height())
        source = QRectF((image.width() - side) / 2, (image.height() - side) / 2, side, side)
        p.setRenderHint(p.RenderHint.SmoothPixmapTransform)
        p.drawImage(rect, image, source)
        p.setClipping(False)
    else:
        font = QFont(cards._fonts(look)[0])
        font.setPixelSize(round(rect.height() * 0.42))
        p.setFont(font)
        ink = style.qcolor(look.text)
        ink.setAlphaF(0.35 if dim else 0.85)
        p.setPen(ink)
        p.drawText(rect, int(Qt.AlignmentFlag.AlignCenter), "?" if dim else (name[:1] or "?").upper())
    pen = QPen(style.qcolor(ring), ring_w)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPath(path)
    p.restore()
    if look.season and not dim:
        from sprigcast.core import season_art, seasons

        season_art.ring(p, seasons.resolve(look.season), rect, is_square(look))


_READ: dict[tuple[str, int], Any] = {}


def _read(path: str, side: int):
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage

    key = (path, side)
    if key not in _READ:
        image = QImage(path)
        _READ[key] = image.scaled(side, side, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                                  Qt.TransformationMode.SmoothTransformation) if not image.isNull() else None
        if len(_READ) > 64:
            _READ.pop(next(iter(_READ)))
    return _READ[key]


def _crown(p, cx: float, bottom: float, w: float, colour: str) -> None:
    """A small three-point crown standing on `bottom`, centred on cx."""
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QPainterPath, QPen

    h = w * 0.62
    left, right, top = cx - w / 2, cx + w / 2, bottom - h
    path = QPainterPath(QPointF(left, bottom))
    for x, y in ((left, top + h * 0.25), (cx - w * 0.25, top + h * 0.58), (cx, top), (cx + w * 0.25, top + h * 0.58),
                 (right, top + h * 0.25), (right, bottom)):
        path.lineTo(QPointF(x, y))
    path.closeSubpath()
    p.save()
    p.setPen(QPen(style.qcolor("#00000066"), 2))
    p.setBrush(style.qcolor(colour))
    p.drawPath(path)
    p.setPen(Qt.PenStyle.NoPen)
    for x, y in ((left, top + h * 0.25), (cx, top), (right, top + h * 0.25)):
        p.drawEllipse(QPointF(x, y), w * 0.07, w * 0.07)
    p.restore()


def _header(p, words: cards.Words, look: style.Style, x: float, y: float, w: float, ink) -> float:
    """The top line and the big words, left aligned; returns where the next part starts."""
    from PySide6.QtCore import QPointF, QRectF
    from PySide6.QtGui import QColor, QFontMetricsF, QPen

    soft = style.qcolor(look.label) if look.label else QColor(ink)
    top = y + cards.HEAD_TOP
    eye_font = cards._eyebrow_font(look) if cards._eyebrow_shown(words, look) else None
    if eye_font is not None:
        eye_h = QFontMetricsF(eye_font).capHeight()
        cards._eyebrow(p, words, look, eye_font, QRectF(x, top, w, eye_h), soft)
        line_y = top + eye_h + cards.HEAD_GAP - 10
        if not look.head:  # (a flat look's title bar and its line are drawn first: cards.head_bar)
            hair = QColor(ink)
            hair.setAlphaF(0.12 * ink.alphaF())
            p.setPen(QPen(hair, 1.5))
            p.drawLine(QPointF(x, line_y), QPointF(x + w, line_y))
        top = line_y + 14
    big = cards._fonts(look)[0]
    big.setPixelSize(round(60 * look.scale))
    cards._snug(big, look)
    m = QFontMetricsF(big)
    text = cards.big_text(words.big, look)
    while m.horizontalAdvance(text) > w and big.pixelSize() > 32:
        big.setPixelSize(big.pixelSize() - 2)
        cards._snug(big, look)
        m = QFontMetricsF(big)
    from PySide6.QtCore import Qt

    text = m.elidedText(text, Qt.TextElideMode.ElideRight, w)
    at = QPointF(x, top + m.capHeight())
    p.setFont(big)
    mark = words.mark
    parts = words.big.split(cards.MARK)
    if not mark and len(parts) >= 3:
        mark = parts[1]
    if mark and mark in text:
        before, after = text.split(mark, 1)
        p.setPen(ink)
        p.drawText(at, before)
        xm = at.x() + m.horizontalAdvance(before)
        p.setPen(style.qcolor(look.accent))
        p.drawText(QPointF(xm, at.y()), mark)
        p.setPen(ink)
        p.drawText(QPointF(xm + m.horizontalAdvance(mark), at.y()), after)
    else:
        p.setPen(ink)
        p.drawText(at, text)
    return top + m.capHeight() + 22


def paint_podium(width: int, words: cards.Words, people: list[Person], look: style.Style, detail: float = 1.0,
                 height: int = TALL):
    """The glass card: its top line and words, then a row of pictures with 1st in the middle (ORDER)."""
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QFontMetricsF

    from sprigcast.core import painted

    image, p = painted.canvas(width, height, detail)
    from sprigcast.core import flat_card

    pad = 34.0
    if flat_card.wanted(look):
        from dataclasses import replace as _replace

        x, y, w, h = flat_card.frame(p, width, height, look, words.eyebrow, words.chip, words.chip_colour)
        ink = style.qcolor(look.text)
        words = _replace(words, eyebrow="", chip="")
        y -= cards.HEAD_TOP - 26
    else:
        x, y, w, h, _card, ink, look = cards.body(p, width, height, look, detail)
        cards.head_bar(p, words, look, y + cards.HEAD_TOP)
    row_top = _header(p, words, look, x + pad, y, w - 2 * pad, ink)
    count = max(1, min(5, len(people)))
    order = ORDER[count]
    sizes = [SIZES[i] if count > 1 else SIZES[0] for i in range(count)]
    gap = 34.0
    total = sum(sizes[i] for i in order) + gap * (count - 1)
    name_font = cards._fonts(look)[1]
    name_font.setPixelSize(round(22 * look.scale))
    name_font.setBold(True)
    nm = QFontMetricsF(name_font)
    crown = SIZES[0] * 0.42 * 0.62 + 10 if any(person.crown for person in people) else 6.0
    room_h = y + h - 22 - row_top - nm.height() - 14
    k = min(1.0, (w - 2 * pad) / total, max(0.4, room_h / (SIZES[0] + crown)))
    cx = x + w / 2 - total * k / 2
    base = row_top + (crown + SIZES[0]) * k  # every picture sits on one line, the 1st's bottom
    accent = look.accent
    for at in order:
        person = people[at]
        side = sizes[at] * k
        rect = QRectF(cx, base - side, side, side)
        first = at == 0
        ring = accent if first else (look.label or look.text)
        _picture(p, person.picture, rect, look, ring, (5.0 if first else 3.0) * k, person.name, detail,
                 dim=person.open)
        if person.crown and not person.open:
            _crown(p, rect.center().x(), rect.top() - 4 * k, side * 0.42, "#f2c94c")
        # its place on a small tag over the picture's bottom edge, the name under it
        tag_font = cards._fonts(look)[1]
        tag_font.setPixelSize(round(15 * look.scale * max(0.7, k)))
        tag_font.setBold(True)
        tm = QFontMetricsF(tag_font)
        tw, th = tm.horizontalAdvance(person.place) + 14, tm.height() + 2
        tag = QRectF(rect.center().x() - tw / 2, rect.bottom() - th / 2, tw, th)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(style.qcolor(accent if first else "#000000b3"))
        p.drawRoundedRect(tag, 0 if is_square(look) else th / 2, 0 if is_square(look) else th / 2)
        p.setFont(tag_font)
        dark = QColor(style.qcolor(accent)).lightness() > 150 and first
        p.setPen(QColor("#141414") if dark else QColor("#ffffff"))
        p.drawText(tag, int(Qt.AlignmentFlag.AlignCenter), person.place)
        soft = QColor(ink)
        soft.setAlphaF(ink.alphaF() * (0.45 if person.open else 1.0))
        p.setPen(soft)
        lane = side + gap * k - 4
        # (user 2026-12-11 "find a way for the names not to cut ... if the name cant be fixed without clipping
        # remove it and show only the profile picture"): smaller, then without its count, else the picture alone
        name, font, m = fit_name("Open" if person.open else person.name, name_font, lane)
        if name:
            p.setFont(font)
            p.drawText(QPointF(rect.center().x() - m.horizontalAdvance(name) / 2, tag.bottom() + 6 + nm.ascent()),
                       name)
        cx += side + gap * k
    p.end()
    return image


def paint_spotlight(width: int, words: cards.Words, person: Person, line: str, look: style.Style,
                    detail: float = 1.0, height: int = cards.H, chip_colour: str = "", wrap: int = 3,
                    quote: str = ""):
    """One viewer on the glass card: their picture at the left (crowned for Fan Crown), the top line, the big
    words and a line under them. The alert uses it too: picture, name, what they did, and the place's chip."""
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QFontMetricsF

    from sprigcast.core import painted

    from sprigcast.core import flat_card

    if flat_card.wanted(look):  # (user 2026-12-24) the flat card: a viewer's own message gets its own strip
        spec = flat_card.from_words(words, look)
        spec = flat_card.replace(spec, person=person, line=line, quote=quote, title_px=56 * look.scale,
                                 tag_colour=chip_colour or spec.tag_colour, centre=False)
        return flat_card.paint(width, height, spec, look, detail)
    image, p = painted.canvas(width, height, detail)
    x, y, w, h, _card, ink, look = cards.body(p, width, height, look, detail)
    flat = bool(look.head) and cards._eyebrow_shown(words, look)
    if flat:  # (flat look, user 2026-12-24 "each piece ... fighting for a space") the title bar runs the card's
        # whole width with the top line at its left; the picture and the words share the pane under it
        from dataclasses import replace

        bar_top = y - 4 + cards.HEAD_TOP
        eye_font = cards._eyebrow_font(look)
        eye_h = QFontMetricsF(eye_font).capHeight()
        line_y = bar_top + eye_h + cards.HEAD_GAP - 10
        cards.head_bar(p, words, look, bar_top)
        cards._eyebrow(p, words, look, eye_font, QRectF(x + 32, bar_top, w - 62, eye_h),
                       style.qcolor(look.label) if look.label else ink)
        pane_h = y + h - line_y
        crown_room = 16.0 if person.crown else 0.0
        side = min(pane_h - 30 - crown_room, 140.0)
        rect = QRectF(x + 30, line_y + (pane_h - side + crown_room) / 2, side, side)
        _picture(p, person.picture, rect, look, look.accent, 4.0, person.name, detail)
        if person.crown:
            _crown(p, rect.center().x(), rect.top() - 3, side * 0.42, "#f2c94c")
        left = rect.right() + 26
        room = x + w - 32 - left
        top = _header(p, replace(words, eyebrow="", chip=""), look, left,
                      max(line_y + 16, rect.center().y() - (50 if line else 22)) - cards.HEAD_TOP, room, ink)
    else:
        cards.head_bar(p, words, look, y - 4 + cards.HEAD_TOP)
        crown_room = 34.0 if person.crown else 0.0
        side = min(h - 64 - crown_room, 140.0)
        rect = QRectF(x + 32, y + (h - side + crown_room) / 2, side, side)
        _picture(p, person.picture, rect, look, look.accent, 5.0, person.name, detail)
        if person.crown:
            _crown(p, rect.center().x(), rect.top() - 4, side * 0.4, "#f2c94c")
        left = rect.right() + 28
        room = x + w - 30 - left
        shown = words if not chip_colour else words
        top = _header(p, shown, look, left, y - 4, room, ink)
    if line:
        small = cards._fonts(look)[1]
        small.setPixelSize(round(26 * look.scale))
        sm = QFontMetricsF(small)
        if wrap > 1:  # (user 2026-12-10 "no point for alerts to be cut") onto more lines, a step smaller, not cut
            lines, small, sm = fit_lines(line, small, room, y + h - 18 - (top - 4), wrap)
        else:
            lines = [sm.elidedText(line, Qt.TextElideMode.ElideRight, room)]
        p.setFont(small)
        p.setPen(style.qcolor(look.label) if look.label else ink)
        step = sm.lineSpacing()
        for n, one in enumerate(lines):
            p.drawText(QPointF(left, top + sm.capHeight() - 4 + n * step), one)
    p.end()
    return image


LEAST_PX = 16  # the smallest a wrapped line gets before its last line is cut
NAME_LEAST_PX = 14  # a name under a picture gets this small before it gives way


def fit_name(text: str, font, lane: float):
    """(words, font, metrics) for a name under a picture: whole at its size or smaller (to NAME_LEAST_PX); then
    without its " · count"; else "" (the picture alone). Never cut."""
    from PySide6.QtGui import QFontMetricsF

    least = min(font.pixelSize(), NAME_LEAST_PX) if font.pixelSize() > 0 else 0
    tries = [text]
    if " · " in text:
        tries.append(text.rsplit(" · ", 1)[0])
    for words in tries:
        f = type(font)(font)
        m = QFontMetricsF(f)
        while m.horizontalAdvance(words) > lane and f.pixelSize() > least:
            f.setPixelSize(f.pixelSize() - 1)
            m = QFontMetricsF(f)
        if m.horizontalAdvance(words) <= lane:
            return words, f, m
    return "", font, QFontMetricsF(font)


def wrap_words(text: str, metrics, room: float, most: int) -> list[str]:
    """`text` broken at spaces into lines no wider than `room`; when it needs more than `most`, the last one is cut
    with "…" (a word longer than a whole line is cut on its own)."""
    from PySide6.QtCore import Qt

    lines: list[str] = []
    now = ""
    for word in text.split():
        trial = f"{now} {word}" if now else word
        if not now or metrics.horizontalAdvance(trial) <= room:
            now = trial
        else:
            lines.append(now)
            now = word
    if now:
        lines.append(now)
    if len(lines) > most:
        lines = lines[: most - 1] + [" ".join(lines[most - 1:])]
    return [metrics.elidedText(one, Qt.TextElideMode.ElideRight, room) for one in lines]


def fit_lines(text: str, font, room: float, height: float, most: int, least: int = 0):
    """(lines, font, metrics): `text` wrapped onto as few lines as it needs, at most `most`, the font stepping down
    (to `least`, LEAST_PX when 0) until every line fits `room` across and all of them fit `height`. Only when even the smallest
    can't hold it all is the last line cut with "…"."""
    from PySide6.QtGui import QFontMetricsF

    font = type(font)(font)
    least = least or LEAST_PX
    if font.pixelSize() <= 0:  # sized in points: wrap at this size only
        m = QFontMetricsF(font)
        return wrap_words(text, m, room, most), font, m
    while True:
        m = QFontMetricsF(font)
        fits = max(1, int((height - m.capHeight()) // m.lineSpacing()) + 1)  # lines this size has room for
        lines = wrap_words(text, m, room, max(1, min(most, fits)))
        whole = " ".join(lines) == " ".join(text.split())
        if whole or font.pixelSize() <= least:
            return lines, font, m
        font.setPixelSize(font.pixelSize() - 1)
