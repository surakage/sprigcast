"""SprigCast's clock card: the on-brand card that Countdown, Stream timer and Local time draw on stream.

One look for all three, so they sit together: a dark leaf-cut card (big round corners top left and bottom
right, small ones on the other two, like a leaf), a thin green rim so it reads on any background, a round
badge on the left (a sprig, or a sun or a moon for the clock), the time in Nunito, and small words above or
under it. A countdown can show a vine along the bottom that shrinks as the time runs out.

The card fills its box exactly (card_width): the box is as wide as the widest words the card can show with
its settings (every digit counted as a 0), so a selection in Build hugs the card, and the box only changes
when the settings do, never as the seconds tick. The words sit in the middle of the room they have.

Its Style tab (core/style.py) changes the colours, font, text size, corners (leaf by default), border and
shadow, and hides the small words or the vine. Cards have no icon (user 2026-12-04: unnecessary, took up space);
only Socials keeps its platform logo, which is what the card is about.

Only painted when the words on it change (Aside, on the pictures lane), so it costs nothing between those.
"""

from __future__ import annotations

import re
import threading
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import Any

from sprigcast.core import style

H = 220  # every card's box is this tall (box units); scale it on the canvas like anything else
EDGE = 4  # room around the card for its rim's soft edge
BADGE = 96  # the round badge's size
BADGE_LEFT = 28  # card edge to badge
GAP = 28  # badge to words
RIGHT = 38  # words to the card's right edge (50 until the flat look, user 2026-12-24: "does not have to look that long")
WORDS_LEFT = EDGE + BADGE_LEFT + BADGE + GAP
MOST_W = 1400  # a very long label or Done text is cut to fit this
LEAST_W = 240

ACCENT = "#4fd88f"
LEAF_DARK = "#07130d"
CARD = "#151c19e8"
TEXT = "#f2f7f3"
SOFT = "#bff3d6"  # the small words: a pale leaf green
QUIET = "#8b9a92"
BADGE_FILL = "#1d3428"
BADGE_QUIET = "#222c27"
SUN = "#f2cf63"
MOON = "#dfeee6"

FAMILIES = list(style.OWN_FONT)  # Nunito, then this system's own (core/system_fonts.py)
LOOK_BASE = {"text_color": TEXT, "card_color": CARD, "accent_color": ACCENT, "corners": "leaf"}
PLAIN = style.resolve({}, LOOK_BASE)
SMALL_PARTS = ("label", "date", "line")  # what "hide:" calls the small words


def look_of(settings: dict[str, Any]) -> style.Style:
    """The card's look from a plugin's settings (cached: free to ask every frame)."""
    return style.resolve(settings, LOOK_BASE)


def _badge_shown(look: style.Style, art: bool = False) -> bool:
    """The cards have no icon (user 2026-12-04: "remove the icons they are unnecessary and takes up space", "dont
    switch remove"). Only a picture that IS the card's subject stays: Socials' platform logo (Words.art)."""
    return art and "badge" not in look.hidden


def _small_shown(look: style.Style) -> bool:
    return not any(part in look.hidden for part in SMALL_PARTS)


def _badge_side(look: style.Style, art: bool = False) -> str:
    """Where a Socials logo sits: "left", "right", or "" (no logo)."""
    return look.badge_side if _badge_shown(look, art) else ""


def _words_left(look: style.Style, art: bool = False) -> float:
    return (WORDS_LEFT if _badge_side(look, art) == "left" else EDGE + RIGHT) + look.padding


def _words_right(look: style.Style, art: bool = False) -> float:
    return (EDGE + BADGE_LEFT + BADGE + GAP if _badge_side(look, art) == "right" else RIGHT + EDGE) + look.padding


def cased(text: str, case: str) -> str:
    return text.upper() if case == "upper" else text.lower() if case == "lower" else text
BIG_ALONE, BIG_WITH_LINE, SMALL = 100, 86, 40  # small 40 at full strength (user 2026-12-06: easier to read)


def clock_text(seconds: float) -> str:
    """1:02:03 from an hour on, 4:05 below it."""
    s = max(0, int(seconds))
    h, rest = divmod(s, 3600)
    m, s = divmod(rest, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def until_time(text: str, now: datetime) -> datetime | None:
    """The moment "8:30 PM", "8pm" or "20:30" means: today, or tomorrow if that was over 12 hours ago."""
    m = re.fullmatch(r"\s*(\d{1,2})(?:[:.](\d{2}))?\s*([ap])?\.?\s*(?:m\.?)?\s*", str(text or ""), re.I)
    if not m or not (m[2] or m[3]):  # a bare "8" could be morning or night: say which
        return None
    hour, minute = int(m[1]), int(m[2] or 0)
    if m[3]:
        if not 1 <= hour <= 12:
            return None
        hour = hour % 12 + (12 if m[3].lower() == "p" else 0)
    if hour > 23 or minute > 59:
        return None
    target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if (now - target).total_seconds() > 12 * 3600:
        target += timedelta(days=1)
    return target


@dataclass(frozen=True)
class Words:
    big: str  # the time
    small: str = ""  # a label above it, or a line under it
    small_on_top: bool = False
    badge: str = "sprig"  # "sprig", "sun", "moon", "viewers" (an eye), "drop", "cup", "clip", "hourglass",
    # "bubble", "calendar", "gamepad", "pin" or "tag";
    # "sprig_quiet", "viewers_quiet", "cup_quiet"...: the same in grey
    vine: float | None = None  # a countdown's share of time left, 0..1 (None: no vine)
    shrink: float = 1.0  # card_width: the big words may be drawn this much smaller to fit (a Done text)
    openness: float = 1.0  # the "viewers" eye: 1 open, 0 shut (Live count blinks it now and then)
    art: str = ""  # an SVG file drawn where the badge goes, instead of it (Socials: the platform's icon)
    # (user 2026-12-06, plugin looks redesign) a short top line saying what the card is ("AD BREAK"), and a
    # small chip at its right ("TWITCH"). Hidden by "hide: eyebrow" (Just numbers).
    eyebrow: str = ""
    chip: str = ""
    # (user 2026-12-08, overlay cards redesign 173) the part of the big words drawn in the card's accent (a viewer's
    # name), and the chip's own colour (a platform's: Twitch violet) instead of the accent
    mark: str = ""
    chip_colour: str = ""
    share: float | None = None  # (173) the family card's ring and bar: time left, 0..1 (no vine drawn)
    # (user 2026-12-20, a cut-off raid card) words that must be read whole (a raid's name and game): a long one
    # steps further down (TIGHT_BIG / TIGHT_SMALL px) before anything is cut with "…"
    tight: bool = False


EYEBROW = 0.7  # the top line's size, a share of the small words'
HEAD_TOP = 26.0  # (173) card top to the header row's words
HEAD_GAP = 30.0  # the header row's words to the body (the hairline sits 10 above the body)
EYEBROW_INK = "#8fd9b0"  # Night Canopy's top line: a soft mint


def _fonts(look: style.Style = PLAIN):
    from PySide6.QtGui import QFont

    big = QFont()
    big.setFamilies(look.families(look.big_font))
    big.setWeight(QFont.Weight(look.big_weight) if look.big_weight else QFont.Weight.ExtraBold)
    big.setItalic(look.big_italic)
    if look.big_spacing is not None:
        big.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, look.big_spacing)
    small = QFont()
    small.setFamilies(look.families(look.small_font))
    small.setWeight(QFont.Weight(look.small_weight) if look.small_weight else QFont.Weight.Bold)
    small.setItalic(look.small_italic)
    small.setPixelSize(look.px(SMALL))
    small.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 1.5 if look.small_spacing is None else look.small_spacing)
    return big, small


def _big_size(words: Words, look: style.Style = PLAIN) -> int:
    """The time's size: smaller with a line or vine beside it, and never taller than the card has room for."""
    size = look.px(BIG_WITH_LINE if (words.small or words.vine is not None) else BIG_ALONE)
    return min(size, 130 if (words.small or words.vine is not None) else 150)


MARK = "\u2063"  # (173) around a viewer's name in the big words: drawn in the card's accent (marked())


def marked(name: str) -> str:
    """A viewer's name for a card's big words, drawn in the card's accent (user 2026-12-08, mockup 173)."""
    return f"{MARK}{name}{MARK}" if name else name


def plain(text: str) -> str:
    """Words without the accent marks (for chat, status lines and tooltips)."""
    return text.replace(MARK, "")


def big_text(text: str, look: style.Style) -> str:
    """The big words as drawn (see _snug for Press Start 2P's wide spaces), without the accent marks."""
    return cased(plain(text), look.big_case)


def _snug(font, look: style.Style):
    """Press Start 2P's space is a whole letter wide, so "Ads in 0:45" read as "Ads   in   0:45" (user's PC, Pixel
    look): its spaces are drawn half as wide. Call after each setPixelSize."""
    if "press start" in (look.big_font or "").lower():
        font.setWordSpacing(-0.5 * font.pixelSize())
    return font


def _eyebrow_font(look: style.Style):
    from PySide6.QtGui import QFont

    _big, small = _fonts(look)
    size = max(8, round(look.px(SMALL) * EYEBROW))
    small.setPixelSize(size)
    small.setWeight(QFont.Weight.Black)
    small.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, size * 0.16)
    return small


def _eyebrow_shown(words: "Words", look: style.Style) -> bool:
    return bool(words.eyebrow) and look.shows("eyebrow")


def _eyebrow_width(words: "Words", look: style.Style) -> float:
    """The top line's width with its chip, for card_width."""
    from PySide6.QtGui import QFontMetricsF

    if not _eyebrow_shown(words, look):
        return 0.0
    m = QFontMetricsF(_eyebrow_font(look))
    need = m.horizontalAdvance(words.eyebrow.upper())
    if words.chip:
        need += 24 + m.horizontalAdvance(words.chip.upper()) * 0.9 + 28
    return need


def steady(words: Words, states: list[Words], own: bool = True, widest: str = "00:00") -> list[Words]:
    """(user 2026-12-08 "break and end guard changes sizes") one card box for every state a card goes through: each
    state with the widest clock it can show in it (widest, digits as 0: "00:00", or "0:00:00" for a card that can
    count hours), so a Break card is as wide as its Ending card and the box on the canvas never jumps, not even as
    the clock goes from 15:00 to 9:59 (Dew, 0.6 test build 2). A longer state (a raid's name) is drawn smaller."""
    clock = (re.search(r"\d[\d:]*", words.big) or re.search(r"\d[\d:]*", words.small)
             or re.search(r"\d[\d:]*", words.eyebrow))  # (a raid's countdown is on its top line)
    if clock is not None and len(clock.group(0)) < len(widest):
        clock = re.match(r".*", widest)
    shown = ([words] if own else []) + states
    out = []
    for each in shown:
        big = re.sub(r"\d[\d:]*", clock.group(0), each.big) if clock else each.big
        out.append(replace(each, big=even(big)))
    return out


HOUSE_TEXT = "Sprig Tester Name checked in "  # average-width words a house box is measured with


def house(words: Words, look: style.Style | None = None, big: int = 26, small: int = 48) -> int:
    """(user 2026-12-08 "overlays look warped or squished") one box width for every card a plugin shows, whatever the
    viewer's name or message: measured on stand-in words `big` and `small` letters long (a 15-letter name fits). A
    longer name is drawn smaller and a longer small line is cut with "...", so the card on the canvas never changes
    size (a resized picture is what the leaf stretched or squashed)."""
    fill = (HOUSE_TEXT * 8)
    stand_in = replace(words, big=fill[:big].strip(), small=fill[:small].strip() if words.small or small else "")
    return card_width([stand_in], look)


def even(text: str) -> str:
    """Every digit as a 0, so the width the words need stays the same while the time ticks."""
    return re.sub(r"\d", "0", text)


def card_width(widest: list[Words], look: style.Style | None = None) -> int:
    """The box's width: enough for the widest of these (the longest each line can be, digits as 0)."""
    from sprigcast.core import painted
    from PySide6.QtGui import QFontMetricsF

    look = look or PLAIN
    painted.brand_fonts()
    big, small = _fonts(look)
    need = 0.0
    for words in widest:
        size = _big_size(words, look) * words.shrink
        if _eyebrow_shown(words, look):  # (173) a header row: the body's words drawn a step smaller (paint)
            size = max(40, round(size * 0.84))
        big.setPixelSize(max(1, round(size)))
        _snug(big, look)
        need = max(need, QFontMetricsF(big).horizontalAdvance(even(big_text(words.big, look))))
        need = max(need, _eyebrow_width(words, look))
        if words.small and _small_shown(look):
            need = max(need, QFontMetricsF(small).horizontalAdvance(cased(words.small, look.small_case)) + 2)
    art = any(words.art for words in widest)
    return int(max(LEAST_W, min(MOST_W, round(_words_left(look, art) + need + _words_right(look, art)))))


def card_path(x: float, y: float, w: float, h: float, look: style.Style):
    """The card's outline in its look: leaf-cut (its own), round, square, or a custom look's corner size."""
    from PySide6.QtCore import QRectF

    if look.corners == "pixel":
        return style.pixel_path(QRectF(x, y, w, h), look.pixel)
    if family(look):  # (173) one rounded card for the family, its accent stripe down the left
        from PySide6.QtGui import QPainterPath

        path = QPainterPath()
        path.addRoundedRect(QRectF(x, y, w, h), FAMILY_RADIUS, FAMILY_RADIUS)
        return path
    return style.card_path(QRectF(x, y, w, h), h * 0.3, look)


FAMILY_RADIUS = 24.0  # the overlay family's corners (mockup 173: 22 on a 240 tall card)
STRIPE = 8.0  # its accent stripe down the left edge


def family(look: style.Style) -> bool:
    """Night Canopy, the default look: the overlay family's rounded card with an accent stripe (user 2026-12-08 OK'd
    mockup 173). Other looks keep their own corners and rims."""
    return look.corners == "leaf" and look.radius is None



def _leaf(base, tip, bulge: float):
    """A leaf from base to tip, fattest in the middle; bulge > 0 bows it to the left of base -> tip."""
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QPainterPath

    dx, dy = tip.x() - base.x(), tip.y() - base.y()
    nx, ny = -dy, dx
    path = QPainterPath(base)
    path.cubicTo(QPointF(base.x() + dx * 0.25 + nx * bulge, base.y() + dy * 0.25 + ny * bulge),
                 QPointF(base.x() + dx * 0.8 + nx * bulge * 0.9, base.y() + dy * 0.8 + ny * bulge * 0.9), tip)
    path.cubicTo(QPointF(base.x() + dx * 0.75 - nx * bulge * 0.55, base.y() + dy * 0.75 - ny * bulge * 0.55),
                 QPointF(base.x() + dx * 0.2 - nx * bulge * 0.55, base.y() + dy * 0.2 - ny * bulge * 0.55), base)
    return path


def _badge(p, cx: float, cy: float, kind: str, accent: str = ACCENT, openness: float = 1.0,
           shape: str = "round") -> None:
    """The round badge: a sprig (SprigCast's mark), or a sun by day and a moon by night for the clock. A look's
    "badge: square" draws it square with an accent edge, like the pixel frame's tag."""
    import math

    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QPainterPath, QPen

    r = BADGE / 2
    quiet = kind.endswith("_quiet")
    if quiet and kind[:-6] in _GLYPHS:
        kind = kind[:-6]
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(BADGE_QUIET if quiet else BADGE_FILL))
    if shape == "square":
        p.setPen(QPen(QColor(QUIET) if quiet else style.qcolor(accent), 4))
        p.drawRect(QRectF(cx - r + 2, cy - r + 2, 2 * r - 4, 2 * r - 4))
        p.setPen(Qt.PenStyle.NoPen)
    else:
        p.drawEllipse(QPointF(cx, cy), r, r)
    if kind == "sun":
        p.setBrush(QColor(SUN))
        p.drawEllipse(QPointF(cx, cy), r * 0.3, r * 0.3)
        p.setPen(QPen(QColor(SUN), r * 0.09, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        for i in range(8):
            a = math.pi * 2 * i / 8
            p.drawLine(QPointF(cx + math.cos(a) * r * 0.45, cy + math.sin(a) * r * 0.45),
                       QPointF(cx + math.cos(a) * r * 0.62, cy + math.sin(a) * r * 0.62))
        return
    if kind == "moon":
        moon = QPainterPath()
        moon.addEllipse(QPointF(cx - r * 0.04, cy), r * 0.42, r * 0.42)
        bite = QPainterPath()
        bite.addEllipse(QPointF(cx + r * 0.2, cy - r * 0.16), r * 0.36, r * 0.36)
        p.setBrush(QColor(MOON))
        p.drawPath(moon.subtracted(bite))
        p.drawEllipse(QPointF(cx + r * 0.42, cy + r * 0.3), r * 0.05, r * 0.05)  # a star
        return
    if kind in ("viewers", "viewers_quiet"):  # Live count: an eye, green while live (it blinks: openness)
        colour = QColor(QUIET) if quiet else style.qcolor(accent)
        open_ = max(0.0, min(1.0, openness))
        w, h = r * 0.62, r * 0.36 * max(open_, 0.04)  # half the eye's width and height
        eye = QPainterPath(QPointF(cx - w, cy))
        eye.quadTo(QPointF(cx, cy - h * 2), QPointF(cx + w, cy))
        eye.quadTo(QPointF(cx, cy + h * 2), QPointF(cx - w, cy))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(colour, r * 0.11, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        if open_ < 0.3:  # shut: one lid, curved like a closed eye
            lid = QPainterPath(QPointF(cx - w, cy))
            lid.quadTo(QPointF(cx, cy + r * 0.3), QPointF(cx + w, cy))
            p.drawPath(lid)
            return
        p.drawPath(eye)
        p.save()
        p.setClipPath(eye)  # the iris stays inside the lids as they close
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(colour)
        p.drawEllipse(QPointF(cx, cy), r * 0.25, r * 0.25)  # the iris
        p.setBrush(QColor(BADGE_QUIET if quiet else BADGE_FILL))
        p.drawEllipse(QPointF(cx + r * 0.08, cy - r * 0.08), r * 0.08, r * 0.08)  # its glint
        p.restore()
        return
    if kind in _GLYPHS:  # the store plugins' marks: Hydration, Break & End Guard, Clip player, Ad break
        _GLYPHS[kind](p, cx, cy, r, QColor(QUIET) if quiet else style.qcolor(accent))
        return
    colour = QColor(QUIET) if quiet else style.qcolor(accent)
    k = r * 1.5 / 24  # the sprig is drawn on a 24 grid, like the app's icon
    ox, oy = cx - 12 * k, cy - 12.6 * k

    def at(x: float, y: float) -> QPointF:
        return QPointF(ox + x * k, oy + y * k)

    stem = QPainterPath(at(12, 21))
    stem.cubicTo(at(12, 16), at(11, 12), at(12, 7.5))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(colour, 2.0 * k, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    p.drawPath(stem)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(colour)
    p.drawPath(_leaf(at(12, 12.5), at(20.5, 6), 0.42))
    p.drawPath(_leaf(at(11.7, 16), at(3.5, 11), -0.42))
    p.drawEllipse(at(12, 5.2), 1.9 * k, 1.9 * k)  # the bud, like the logo's dot


def _pen(colour, r):
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QPen

    return QPen(colour, r * 0.11, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)


def _drop(p, cx, cy, r, colour) -> None:
    """A water drop (Hydration)."""
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QColor, QPainterPath

    d = QPainterPath(QPointF(cx, cy - r * 0.5))
    d.cubicTo(QPointF(cx + r * 0.1, cy - r * 0.3), QPointF(cx + r * 0.4, cy), QPointF(cx + r * 0.4, cy + r * 0.15))
    d.cubicTo(QPointF(cx + r * 0.4, cy + r * 0.4), QPointF(cx + r * 0.2, cy + r * 0.5), QPointF(cx, cy + r * 0.5))
    d.cubicTo(QPointF(cx - r * 0.2, cy + r * 0.5), QPointF(cx - r * 0.4, cy + r * 0.4), QPointF(cx - r * 0.4, cy + r * 0.15))
    d.cubicTo(QPointF(cx - r * 0.4, cy), QPointF(cx - r * 0.1, cy - r * 0.3), QPointF(cx, cy - r * 0.5))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(colour)
    p.drawPath(d)
    p.setBrush(QColor(BADGE_FILL))
    p.drawEllipse(QPointF(cx - r * 0.15, cy + r * 0.18), r * 0.08, r * 0.12)  # its shine


def _cup(p, cx, cy, r, colour) -> None:
    """A steaming cup (Break & End Guard)."""
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QPainterPath

    p.setPen(_pen(colour, r))
    p.setBrush(Qt.BrushStyle.NoBrush)
    cup = QPainterPath(QPointF(cx - r * 0.42, cy - r * 0.12))
    cup.lineTo(QPointF(cx + r * 0.28, cy - r * 0.12))
    cup.cubicTo(QPointF(cx + r * 0.28, cy + r * 0.3), QPointF(cx + r * 0.15, cy + r * 0.42),
                QPointF(cx - r * 0.07, cy + r * 0.42))
    cup.cubicTo(QPointF(cx - r * 0.3, cy + r * 0.42), QPointF(cx - r * 0.42, cy + r * 0.3),
                QPointF(cx - r * 0.42, cy - r * 0.12))
    p.drawPath(cup)
    p.drawArc(QRectF(cx + r * 0.16, cy - r * 0.04, r * 0.3, r * 0.3), -90 * 16, 180 * 16)  # the handle
    for dx in (-0.22, 0.08):  # steam
        s = QPainterPath(QPointF(cx + r * dx, cy - r * 0.28))
        s.cubicTo(QPointF(cx + r * (dx - 0.08), cy - r * 0.38), QPointF(cx + r * (dx + 0.08), cy - r * 0.46),
                  QPointF(cx + r * dx, cy - r * 0.56))
        p.drawPath(s)


def _clip(p, cx, cy, r, colour) -> None:
    """A screen with a play mark (Clip player)."""
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QPainterPath

    p.setPen(_pen(colour, r))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRoundedRect(QRectF(cx - r * 0.48, cy - r * 0.32, r * 0.96, r * 0.7), r * 0.12, r * 0.12)
    t = QPainterPath(QPointF(cx - r * 0.1, cy - r * 0.14))
    t.lineTo(QPointF(cx + r * 0.2, cy + r * 0.03))
    t.lineTo(QPointF(cx - r * 0.1, cy + r * 0.2))
    t.closeSubpath()
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(colour)
    p.drawPath(t)


def _hourglass(p, cx, cy, r, colour) -> None:
    """An hourglass (Ad break countdown)."""
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QPainterPath

    p.setPen(_pen(colour, r))
    p.setBrush(Qt.BrushStyle.NoBrush)
    h = QPainterPath(QPointF(cx - r * 0.3, cy - r * 0.45))
    h.lineTo(QPointF(cx + r * 0.3, cy - r * 0.45))
    h.lineTo(QPointF(cx - r * 0.3, cy + r * 0.45))
    h.lineTo(QPointF(cx + r * 0.3, cy + r * 0.45))
    h.closeSubpath()
    p.drawPath(h)
    sand = QPainterPath(QPointF(cx - r * 0.16, cy + r * 0.38))
    sand.lineTo(QPointF(cx + r * 0.16, cy + r * 0.38))
    sand.lineTo(QPointF(cx, cy + r * 0.16))
    sand.closeSubpath()
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(colour)
    p.drawPath(sand)


def _bubble(p, cx, cy, r, colour) -> None:
    """A chat bubble (Chat word counter)."""
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QPainterPath

    p.setPen(_pen(colour, r))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRoundedRect(QRectF(cx - r * 0.45, cy - r * 0.36, r * 0.9, r * 0.6), r * 0.18, r * 0.18)
    tail = QPainterPath(QPointF(cx - r * 0.2, cy + r * 0.24))
    tail.lineTo(QPointF(cx - r * 0.28, cy + r * 0.44))
    tail.lineTo(QPointF(cx, cy + r * 0.24))
    p.drawPath(tail)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(colour)
    for dx in (-0.2, 0.0, 0.2):
        p.drawEllipse(QPointF(cx + r * dx, cy - r * 0.06), r * 0.06, r * 0.06)


def _calendar(p, cx, cy, r, colour) -> None:
    """A calendar page (Next stream)."""
    from PySide6.QtCore import QPointF, QRectF, Qt

    p.setPen(_pen(colour, r))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRoundedRect(QRectF(cx - r * 0.42, cy - r * 0.3, r * 0.84, r * 0.72), r * 0.1, r * 0.1)
    p.drawLine(QPointF(cx - r * 0.42, cy - r * 0.08), QPointF(cx + r * 0.42, cy - r * 0.08))
    for dx in (-0.2, 0.2):
        p.drawLine(QPointF(cx + r * dx, cy - r * 0.44), QPointF(cx + r * dx, cy - r * 0.24))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(colour)
    p.drawEllipse(QPointF(cx + r * 0.14, cy + r * 0.16), r * 0.09, r * 0.09)


def _gamepad(p, cx, cy, r, colour) -> None:
    """A game controller (Playing now)."""
    from PySide6.QtCore import QPointF, QRectF, Qt

    p.setPen(_pen(colour, r))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRoundedRect(QRectF(cx - r * 0.5, cy - r * 0.26, r * 1.0, r * 0.56), r * 0.26, r * 0.26)
    p.drawLine(QPointF(cx - r * 0.3, cy + r * 0.02), QPointF(cx - r * 0.1, cy + r * 0.02))
    p.drawLine(QPointF(cx - r * 0.2, cy - r * 0.08), QPointF(cx - r * 0.2, cy + r * 0.12))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(colour)
    p.drawEllipse(QPointF(cx + r * 0.2, cy - r * 0.04), r * 0.06, r * 0.06)
    p.drawEllipse(QPointF(cx + r * 0.32, cy + r * 0.08), r * 0.06, r * 0.06)


def _pin(p, cx, cy, r, colour) -> None:
    """A pin (Pinned message)."""
    from PySide6.QtCore import QPointF, Qt

    p.setPen(_pen(colour, r))
    p.drawLine(QPointF(cx, cy + r * 0.5), QPointF(cx, cy + r * 0.12))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(colour)
    p.drawEllipse(QPointF(cx, cy - r * 0.18), r * 0.3, r * 0.3)


def _tag(p, cx, cy, r, colour) -> None:
    """A name tag (Name tag)."""
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QPainterPath

    p.setPen(_pen(colour, r))
    p.setBrush(Qt.BrushStyle.NoBrush)
    t = QPainterPath(QPointF(cx - r * 0.45, cy - r * 0.3))
    for x, y in ((0.15, -0.3), (0.45, 0.0), (0.15, 0.3), (-0.45, 0.3)):
        t.lineTo(QPointF(cx + r * x, cy + r * y))
    t.closeSubpath()
    p.drawPath(t)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(colour)
    p.drawEllipse(QPointF(cx + r * 0.12, cy), r * 0.07, r * 0.07)


_GLYPHS = {"drop": _drop, "cup": _cup, "clip": _clip, "hourglass": _hourglass, "bubble": _bubble,
           "calendar": _calendar, "gamepad": _gamepad, "pin": _pin, "tag": _tag}


def colour(text, fallback: str):
    """A colour from settings: #rrggbb, #rrggbbaa (aa 00 is see-through) or a name; else the fallback."""
    from PySide6.QtGui import QColor

    def read(text: str):
        if text.startswith("#") and len(text) == 9:  # #rrggbbaa (Qt alone would read it as #aarrggbb)
            c = QColor(text[:7])
            try:
                c.setAlpha(int(text[7:], 16))
            except ValueError:
                return None
            return c if c.isValid() else None
        c = QColor(text)
        return c if c.isValid() else None

    return read(str(text or "").strip()) or read(fallback) or QColor(0, 0, 0, 0)


def body(p, width: float, height: float, look: style.Style | None, detail: float = 1.0,
         text_colour: str | None = None, card_colour: str | None = None):
    """A card's body in its look (fill, glow, shadow, border or rim) on painter p, width x height box units.
    Returns (x, y, w, h, card colour, text colour, look): where its insides go. Other cards (a Goal tracker's
    rows) draw on it like the clock cards do."""
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QLinearGradient, QPen

    if look is None:
        look = PLAIN
        card, ink = colour(card_colour, CARD), colour(text_colour, TEXT)
    else:
        card, ink = style.qcolor(look.card), style.qcolor(look.text)
    # Room inside the box for what's drawn outside the card: a glow, a shadow.
    spill = look.glow_radius
    if look.shadow_spec:
        sx, sy, blur, _ = look.shadow_spec
        spill = max(spill, abs(sx) + blur, abs(sy) + blur)
    season = None
    if look.season:  # a season built into the card's edge needs a little room round it (core/season_art.py)
        from sprigcast.core import season_art, seasons

        season = seasons.resolve(look.season)
        if season_art.built_in(season):
            spill = max(spill, season_art.ROOM)
    m = EDGE + min(16.0, spill)
    x, y, w, h = m, m, width - 2 * m, height - 2 * m
    if look.opacity < 1.0:
        p.setOpacity(look.opacity)
    accent = look.accent
    shape = card_path(x, y, w, h, look)
    if look.glow_radius and card.alpha():
        _glow(p, shape, style.qcolor(look.glow_color), min(16.0, look.glow_radius))
    if look.shadow_spec and card.alpha():
        _shadow(p, shape, look.shadow_spec)
    if look.shadow and card.alpha():
        for dy, a in ((3, 40), (1.5, 50)):  # a soft shadow in the card's own room (its box hugs it)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(0, 0, 0, int(a * card.alphaF())))
            p.drawPath(shape.translated(0, dy))
    if season is not None and card.alpha():
        season_art.under(p, season, shape, x, y, w, h, look)
    if card.alpha() or look.card_image:
        p.setPen(Qt.PenStyle.NoPen)
        if look.gradient:  # "card: gradient #a #b [angle]"
            p.setBrush(_gradient(QRectF(x, y, w, h), look.gradient[0], look.gradient[1], look.gradient[2]))
        else:
            top = QColor(card).lighter(122)
            top.setAlpha(card.alpha())
            fill = QLinearGradient(0, y, 0, y + h)
            fill.setColorAt(0.0, top)
            fill.setColorAt(1.0, card)
            p.setBrush(fill)
        p.drawPath(shape)
        if look.card_image:
            _card_image(p, shape, QRectF(x, y, w, h), look.card_image, look.card_image_fit, detail)
    kind = season.id if season is not None else look.scene
    if kind and card.alpha():
        from sprigcast.core import season_art

        p.save()
        p.setClipPath(shape)
        season_art.scene(p, kind, x, y, w, h)
        season_art.clear_words_side(p, style.qcolor(look.gradient[0]) if look.gradient else card, x, y, w, h)
        p.restore()
    if family(look) and card.alpha():
        _stripe(p, shape, x, y, h, accent)
    if look.border_width:
        _border(p, x, y, w, h, shape, look)
    elif card.alpha():
        rim = style.qcolor(accent)
        rim.setAlphaF(0.34 * card.alphaF())
        p.setPen(QPen(rim, 2.5))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(shape)
    if look.rivets and (card.alpha() or look.card_image):
        _rivets(p, x, y, w, h, look)
    if look.season and card.alpha():
        _season_touches(p, shape, x, y, w, h, look)
    _BODY.box = (x, y, w, h)
    return x, y, w, h, card, ink, look


_BODY = threading.local()  # the card body() drew last on this thread: head_bar() fills its top


def head_bar(p, words: "Words", look: style.Style, eye_top: float) -> bool:
    """(flat look) The tinted title bar behind the top line, from the card's top edge down to the header's line,
    and that line in the card's own edge colour. Drawn before the picture, so a viewer's picture sits over it.
    False: this look has no title bar (the caller draws its hairline)."""
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QFontMetricsF, QPen

    if not look.head or not _eyebrow_shown(words, look) or not hasattr(_BODY, "box"):
        return False
    x, y, w, h = _BODY.box
    line_y = eye_top + QFontMetricsF(_eyebrow_font(look)).capHeight() + HEAD_GAP - 10
    b = look.border_width
    p.save()
    p.setClipPath(card_path(x + b, y + b, w - 2 * b, h - 2 * b, look))
    p.fillRect(QRectF(x, y, w, line_y - y), style.qcolor(look.head))
    p.setPen(QPen(style.qcolor(look.border_color), 2.0) if look.border_width else Qt.PenStyle.NoPen)
    p.drawLine(int(x), round(line_y), int(x + w), round(line_y))
    season = None
    if look.season:
        from sprigcast.core import seasons

        season = seasons.resolve(look.season)
    if season is not None:
        from sprigcast.core import season_art

        if not season_art.built_in(season):
            seasons.hang(p, season, x + b, line_y + 1, w - 2 * b)
    else:  # the everyday bar: a tab in the top line's colour at its left end, a light line along its top
        tab = style.qcolor(look.eyebrow or look.accent)
        p.fillRect(QRectF(x, y, b + 6.0, line_y - y), tab)
        light = style.qcolor("#ffffff")
        light.setAlphaF(0.07)
        p.fillRect(QRectF(x, y + b, w, 1.5), light)
    p.restore()
    if season is not None:
        if season_art.built_in(season):
            season_art.edge(p, season, x, y, w, h, look)
        else:
            _season_cap(p, card_path(x, y, w, h, look), x, y, w, h, look, season)
    return True


def _season_touches(p, shape, x: float, y: float, w: float, h: float, look: style.Style) -> None:
    """(user 2026-12-09: every layout the same glass card, "the colors and design different") a seasonal look's
    own touches inside the card: its topper along the top edge (Dew's pass, user "the looks are good"), a few faint
    particles, and its corner piece tucked in the bottom right. All clipped to the card's shape, so a round card's
    corners cut the topper on their curve."""
    from sprigcast.core import seasons

    season = seasons.resolve(look.season)
    if season is None:
        return
    from sprigcast.core import season_art

    if season_art.built_in(season):  # the season is the card's own edge, not pieces laid on it
        season_art.edge(p, season, x, y, w, h, look)
        return
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QPainterPath

    p.save()
    p.setClipPath(shape)
    for sx, sy, size in seasons.SPOTS:
        seasons.draw(p, f"particle-{season.particle}", x + sx * w, y + sy * h, size * 1.6, 0.14)
    p.restore()
    _season_cap(p, shape, x, y, w, h, look, season)
    corner = f"{season.id}-corner"
    ch = max(40.0, min(58.0, 0.27 * h))  # the corner piece sits on the bottom right corner, a little over its edge
    seasons.draw(p, corner, x + w - ch * seasons.ratio(corner) + 3, y + h - ch + 3, ch)


def _season_cap(p, shape, x: float, y: float, w: float, h: float, look: style.Style, season) -> None:
    """A season's topper, lying on the card's top edge (drawn again over a title bar, which would cover it)."""
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QPainterPath

    from sprigcast.core import seasons

    # the topper lies on the top edge: a little of it above the card (in the box's own margin), the rest over the
    # title bar, kept off the round corners
    cap = f"{season.id}-cap"
    if seasons.renderer(cap) is not None:
        cap_h = seasons.CAP_HEIGHTS.get(season.id, 16.0)
        up = min(float(EDGE), 3.0)
        r = min(18.0, h * 0.3) if look.corners not in ("square", "pixel") else 0.0
        over = QPainterPath()
        over.addRect(QRectF(x + r * 0.55, y - up, w - r * 1.1, cap_h + up))
        p.save()
        p.setClipPath(over.united(shape).intersected(_box(x - EDGE, y - up, w + 2 * EDGE, cap_h + up)))
        one = cap_h * seasons.ratio(cap)
        count = int(w // one) + 2
        left = x + (w - count * one) / 2
        for i in range(count):
            seasons.draw(p, cap, left + i * one, y - up, cap_h)
        p.restore()

def _box(x: float, y: float, w: float, h: float):
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QPainterPath

    path = QPainterPath()
    path.addRect(QRectF(x, y, w, h))
    return path


def _stripe(p, shape, x: float, y: float, h: float, accent: str) -> None:
    """The family's accent stripe down the card's left edge, inside its rounded corners."""
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QLinearGradient

    p.save()
    p.setClipPath(shape)
    top = style.qcolor(accent)
    foot = QColor(top).lighter(150)
    foot.setAlpha(top.alpha())
    fill = QLinearGradient(0, y, 0, y + h)
    fill.setColorAt(0.0, top)
    fill.setColorAt(1.0, foot)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(fill)
    p.drawRect(QRectF(x, y, STRIPE, h))
    p.restore()


SMALL_LEAST = 0.7  # a long small line steps down to this share of its size before it's cut with "…"
TIGHT_BIG, TIGHT_SMALL = 26, 14  # Words.tight: the least sizes before a long name or line is cut


def _fit_small(text: str, font, room: float, least: float | None = None):
    """(line, font, metrics): the small line at its size, or smaller (to SMALL_LEAST of it, 14 px at least, or to
    `least` px when given) until it fits `room`; cut with "…" only past that."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QFontMetricsF

    font = type(font)(font)
    m = QFontMetricsF(font)
    if least is None:
        least = max(14, round(font.pixelSize() * SMALL_LEAST)) if font.pixelSize() > 0 else 0
    while m.horizontalAdvance(text) > room and font.pixelSize() > least:
        font.setPixelSize(font.pixelSize() - 1)
        m = QFontMetricsF(font)
    return m.elidedText(text, Qt.TextElideMode.ElideRight, room), font, m


fit_small = _fit_small  # for plugins that draw their own lines (Goal Tracker)


def paint(width: int, words: Words, text_colour: str | None = None, card_colour: str | None = None,
          detail: float = 1.0, look: style.Style | None = None):
    """The card as a premultiplied QImage, width x H box units drawn `detail` pixels per unit. With a look
    (look_of(settings)), its colours, font, size, corners and parts win over text_colour and card_colour."""
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QFontMetricsF, QPen

    from sprigcast.core import painted

    from sprigcast.core import flat_card

    if flat_card.wanted(look):  # (user 2026-12-24) the flat looks: tabs on a pane, every word fitted before drawn
        return flat_card.paint(width, H, flat_card.from_words(words, look), look, detail)
    image, p = painted.canvas(width, H, detail)
    x, y, w, h, card, ink, look = body(p, width, H, look, detail, text_colour, card_colour)
    accent = look.accent
    if not _small_shown(look):
        words = replace(words, small="")
    if not look.shows("vine"):
        words = replace(words, vine=None)
    barred = head_bar(p, words, look, y + look.border_width + look.inner_width + HEAD_TOP)
    art = bool(words.art)
    side = _badge_side(look, art)
    if (card.alpha() or look.card_image) and side:
        cx = x + BADGE_LEFT + BADGE / 2 if side == "left" else x + w - BADGE_LEFT - BADGE / 2
        cy = y + h / 2
        from pathlib import Path

        size = BADGE * 1.05
        _art(p, Path(words.art), QRectF(cx - size / 2, cy - size / 2, size, size), detail)

    big, small = _fonts(look)
    big.setPixelSize(_big_size(words, look))
    _snug(big, look)
    words_left = _words_left(look, art)
    room = max(10.0, width - words_left - _words_right(look, art))
    big_m = QFontMetricsF(big)
    text = big_text(words.big, look)
    floor = TIGHT_BIG if words.tight else 40
    least = TIGHT_SMALL if words.tight else None
    if big_m.horizontalAdvance(text) > room:  # a long Done text: smaller, then cut with "…"
        big.setPixelSize(max(floor, int(big.pixelSize() * room / big_m.horizontalAdvance(text))))
        _snug(big, look)
        # A font isn't exactly as wide as its size says: step down until it fits, so "Starting now" isn't cut to
        # "Starting no…" by a pixel (PC check 2026-11-19). Only at the smallest size is it cut.
        while big.pixelSize() > floor and QFontMetricsF(big).horizontalAdvance(text) > room:
            big.setPixelSize(big.pixelSize() - 1)
            _snug(big, look)
        big_m = QFontMetricsF(big)
        text = big_m.elidedText(text, Qt.TextElideMode.ElideRight, room)
    small_m = QFontMetricsF(small)
    line = ""
    if words.small:  # (user 2026-12-10 "all message should be shown") a step smaller before anything is cut
        line, small, small_m = _fit_small(cased(words.small, look.small_case), small, room, least)
    # Lines from the top: [small] big [vine] or big [small], centred as a block in the card.
    on_top = words.small_on_top if not look.small_position else look.small_position == "top"
    small_h = small_m.capHeight() if line else 0.0
    vine_h = _bar_height(look) if words.vine is not None else 0.0
    gap = 26.0 * min(1.0, look.scale)

    def big_height():
        # The big words' real height: a font's cap height leaves out what rises above it and descenders (Press
        # Start 2P's capitals stand taller than its cap height: the Pixel look's words touched the frame, user's
        # PC, 0.6 test build 1)
        tight = big_m.tightBoundingRect(text)
        rise = max(big_m.capHeight(), -tight.top())
        return rise, rise + max(0.0, tight.bottom())

    cap, big_h = big_height()
    eye_font = _eyebrow_font(look) if _eyebrow_shown(words, look) else None
    eye_m = QFontMetricsF(eye_font) if eye_font is not None else None
    eye_h = eye_m.capHeight() if eye_m is not None else 0.0
    frame = look.border_width + look.inner_width
    # (173) the top line is a header row pinned at the top, a hairline under it; the rest is centred below
    head = (HEAD_TOP + eye_h + HEAD_GAP) if eye_h else 0.0
    if eye_h:  # (173) with a header row: the body's words a step smaller, closer, with air under them
        gap = min(gap, (19.0 if look.head else 14.0) * max(0.6, min(1.0, look.scale)))
        big.setPixelSize(max(min(40, big.pixelSize()), round(big.pixelSize() * 0.84)))
        _snug(big, look)
        big_m = QFontMetricsF(big)
        cap, big_h = big_height()
    gaps = (1 if line else 0) + (1 if vine_h else 0)
    air = 12.0 if eye_h else 0.0  # (173) air under the body's words too
    inside = h - 2 * frame - 12 - head - air  # inside the frame, a little air top and bottom
    if gaps and big_h + small_h + vine_h + gaps * gap > inside:  # too tall for the frame: closer lines first,
        gap = max(10.0, (inside - big_h - small_h - vine_h) / gaps)
    while big_h + small_h + vine_h + gaps * gap > inside and big.pixelSize() > floor:  # then the big words smaller
        big.setPixelSize(max(floor, int(big.pixelSize() * 0.94)))
        _snug(big, look)
        big_m = QFontMetricsF(big)
        cap, big_h = big_height()
        if line and small.pixelSize() > 18:  # (173) the small line shrinks with them, so it never outgrows the big
            small.setPixelSize(max(18, int(small.pixelSize() * 0.94)))
            small_m = QFontMetricsF(small)
            line, small, small_m = _fit_small(cased(words.small, look.small_case), small, room, least)
            small_h = small_m.capHeight()
    if line and small_m.capHeight() > cap * 0.8 and small.pixelSize() > 18:  # (173) small stays a step under big
        small.setPixelSize(max(18, int(small.pixelSize() * cap * 0.8 / small_m.capHeight())))
        small_m = QFontMetricsF(small)
        line, small, small_m = _fit_small(cased(words.small, look.small_case), small, room, least)
        small_h = small_m.capHeight()
    rest = (small_h + gap if line else 0.0) + (vine_h + gap if vine_h else 0.0)
    big_w = big_m.horizontalAdvance(even(text)) if any(c.isdigit() for c in text) else big_m.horizontalAdvance(text)
    block_w = max(big_w, small_m.horizontalAdvance(line) if line else 0.0)
    spare = max(0.0, room - block_w)
    left = words_left + (0.0 if look.align == "left" or (eye_h and look.align == "center") else spare if look.align == "right" else spare / 2)
    block = big_h + rest  # (173: under a header row, the words start on its left edge)
    below = y + frame + head
    top = below + max(0.0, (y + h - frame - air - below - block) / 2)
    soft = QColor(SOFT) if look.text == PLAIN.text else QColor(ink)  # their own text colour: the line in it too
    soft.setAlphaF(ink.alphaF())
    if look.label:  # "label: #4fc3f7"
        soft = style.qcolor(look.label)
    bar = QRectF(words_left + 2, 0, room - 2, vine_h)
    if eye_h:
        eye_top = y + frame + HEAD_TOP
        _eyebrow(p, words, look, eye_font, QRectF(words_left + 2, eye_top, room - 2, eye_h), soft)
        if not barred:
            hair = QColor(ink)
            hair.setAlphaF(0.12 * ink.alphaF())
            p.setPen(QPen(hair, 1.5))
            line_y = eye_top + eye_h + HEAD_GAP - 10
            p.drawLine(QPointF(words_left + 2, line_y), QPointF(words_left + room, line_y))
    if vine_h and look.bar_position == "top":
        _vine(p, bar.translated(0, top), words.vine, ink, accent, look)
        top += vine_h + gap
    if line and on_top:
        p.setFont(small)
        p.setPen(soft)
        p.drawText(QPointF(left + 2, top + small_h), line)
        top += small_h + gap
    p.setFont(big)
    at = QPointF(left, top + cap)
    if look.digits != "off":
        _digits_shadow(p, at, text, big.pixelSize(), look)
    if look.big_outline:
        _outlined(p, at, text, big, look.big_outline)
    if look.big_gradient:
        rect = QRectF(left, top, big_w, cap)
        p.setPen(QPen(_gradient(rect, look.big_gradient[0], look.big_gradient[1], 180.0), 1))
    else:
        p.setPen(ink)
    mark = cased(words.mark, look.big_case) if words.mark else ""
    parts = words.big.split(MARK)
    if not mark and len(parts) >= 3:  # big words with a marked() name in them
        mark = cased(parts[1], look.big_case)
    if mark and mark in text and not look.big_gradient:  # (173) the viewer's name in the card's accent
        before, after = text.split(mark, 1)
        p.drawText(at, before)
        x_mark = at.x() + big_m.horizontalAdvance(before)
        p.setPen(style.qcolor(look.accent))
        p.drawText(QPointF(x_mark, at.y()), mark)
        p.setPen(ink)
        p.drawText(QPointF(x_mark + big_m.horizontalAdvance(mark), at.y()), after)
    else:
        p.drawText(at, text)
    top += big_h + gap
    if line and not on_top:
        p.setFont(small)
        p.setPen(soft)
        p.drawText(QPointF(left + 2, top + small_h), line)
        top += small_h + gap
    if vine_h and look.bar_position != "top":
        _vine(p, bar.translated(0, top), words.vine, ink, accent, look)
    p.end()
    return image


def _eyebrow(p, words: Words, look: style.Style, font, rect, soft) -> None:
    """The top line ("AD BREAK") in letter-spaced capitals, and its chip ("TWITCH") at the right."""
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QFontMetricsF, QPen

    ink = style.qcolor(look.eyebrow) if look.eyebrow else (
        style.qcolor(look.accent) if family(look) else
        QColor(EYEBROW_INK) if look.text == PLAIN.text and not look.label else QColor(soft))
    m = QFontMetricsF(font)
    chip_w = 0.0
    if words.chip:
        chip_font = type(font)(font)
        chip_font.setPixelSize(max(7, round(font.pixelSize() * 0.9)))
        cm = QFontMetricsF(chip_font)
        chip = words.chip.upper()
        chip_w = cm.horizontalAdvance(chip) + 28
        box = QRectF(rect.right() - chip_w, rect.top() - 9, chip_w, rect.height() + 18)
        accent = style.qcolor(words.chip_colour or look.accent)
        fill = QColor(accent)
        fill.setAlphaF(0.16 * accent.alphaF())
        edge = QColor(accent)
        edge.setAlphaF(0.6 * accent.alphaF())
        p.setPen(QPen(edge, 2.0))
        p.setBrush(fill)
        r = 0.0 if look.corners in ("square", "pixel") else box.height() / 2 if look.corner_each is None else 4.0
        p.drawRoundedRect(box, r, r)
        p.setFont(chip_font)
        p.setPen(accent)
        p.drawText(QPointF(box.left() + 14, rect.bottom() - (rect.height() - cm.capHeight()) / 2), chip)
        chip_w += 16
    p.setFont(font)
    p.setPen(ink)
    text = m.elidedText(words.eyebrow.upper(), Qt.TextElideMode.ElideRight, max(10.0, rect.width() - chip_w))
    p.drawText(QPointF(rect.left(), rect.bottom()), text)


def _rivets(p, x: float, y: float, w: float, h: float, look: style.Style) -> None:
    """Brass studs in the four corners (Village Post, from StreamBridge's noticeboard): a bright head, a dark ring."""
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QColor, QPen

    head = style.qcolor(look.rivets)
    inset = 14.0 + look.border_width + look.inner_width
    p.setPen(QPen(QColor("#382d1b"), 2.5))
    p.setBrush(head)
    for cx, cy in ((x + inset, y + inset), (x + w - inset, y + inset), (x + inset, y + h - inset),
                   (x + w - inset, y + h - inset)):
        p.drawEllipse(QPointF(cx, cy), 5.0, 5.0)
    p.setPen(Qt.PenStyle.NoPen)


def _gradient(rect, a: str, b: str, angle: float):
    """A linear gradient across rect at a CSS angle (180: top to bottom, 90: left to right)."""
    import math

    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QLinearGradient

    rad = math.radians(angle)
    dx, dy = math.sin(rad), -math.cos(rad)
    half = (abs(rect.width() * dx) + abs(rect.height() * dy)) / 2
    c = rect.center()
    g = QLinearGradient(QPointF(c.x() - dx * half, c.y() - dy * half), QPointF(c.x() + dx * half, c.y() + dy * half))
    g.setColorAt(0.0, style.qcolor(a))
    g.setColorAt(1.0, style.qcolor(b))
    return g


def _shadow(p, shape, spec) -> None:
    """ "shadow: X Y blur colour": the card's shape moved by X, Y, softened over `blur` with a few layers."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QPen

    sx, sy, blur, col = spec
    c = style.qcolor(col)
    moved = shape.translated(sx, sy)
    p.save()
    if blur <= 0:
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(c)
        p.drawPath(moved)
    else:
        p.setBrush(Qt.BrushStyle.NoBrush)
        steps = 4
        for i in range(steps, 0, -1):
            layer = style.qcolor(col)
            layer.setAlphaF(c.alphaF() * 0.22 * (steps - i + 1) / steps)
            p.setPen(QPen(layer, blur * i / steps, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                          Qt.PenJoinStyle.RoundJoin))
            p.drawPath(moved)
        p.setPen(Qt.PenStyle.NoPen)
        c.setAlphaF(c.alphaF() * 0.6)
        p.setBrush(c)
        p.drawPath(moved)
    p.restore()


def _border(p, x, y, w, h, shape, look: style.Style) -> None:
    """The card's border: solid, dashed, dotted or double, in a colour or a gradient, then any inner ring."""
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QBrush, QPen

    bw = look.border_width / 2  # all of it inside the card, like CSS's border
    sharp = look.corners in ("pixel", "cut", "square")

    def pen(width: float):
        brush = QBrush(_gradient(QRectF(x, y, w, h), look.border_gradient[0], look.border_gradient[1], 90.0)) \
            if look.border_gradient else QBrush(style.qcolor(look.border_color))
        line = {"dashed": Qt.PenStyle.DashLine, "dotted": Qt.PenStyle.DotLine}.get(look.border_style,
                                                                                 Qt.PenStyle.SolidLine)
        return QPen(brush, width, line, Qt.PenCapStyle.SquareCap if sharp or line != Qt.PenStyle.DotLine
                    else Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.MiterJoin if sharp else Qt.PenJoinStyle.RoundJoin)

    p.setBrush(Qt.BrushStyle.NoBrush)
    if look.border_style == "double":
        third = look.border_width / 3
        for d in (third / 2, look.border_width - third / 2):
            p.setPen(pen(third))
            p.drawPath(card_path(x + d, y + d, w - 2 * d, h - 2 * d, look))
    else:
        p.setPen(pen(look.border_width))
        p.drawPath(card_path(x + bw, y + bw, w - 2 * bw, h - 2 * bw, look))
    if look.inner_width:
        d = look.border_width + look.inner_width / 2
        p.setPen(QPen(style.qcolor(look.inner_color), look.inner_width, Qt.PenStyle.SolidLine,
                      Qt.PenCapStyle.SquareCap, Qt.PenJoinStyle.MiterJoin))
        p.drawPath(card_path(x + d, y + d, w - 2 * d, h - 2 * d, look))


def _card_image(p, shape, rect, path: str, fit: str, detail: float) -> None:
    """ "card-image: file [cover|tile|stretch]": a picture inside the card (clipped to its shape)."""
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QBrush, QTransform

    image = style.picture(path)
    if image is None:
        return
    p.save()
    p.setClipPath(shape)
    if fit == "tile":
        brush = QBrush(image)
        brush.setTransform(QTransform.fromTranslate(rect.x(), rect.y()).scale(1 / detail, 1 / detail))
        p.fillRect(rect, brush)
    elif fit == "stretch":
        p.drawImage(rect, image)
    else:  # cover: fill the card, cut what spills over, centred
        scale = max(rect.width() / image.width(), rect.height() / image.height())
        sw, sh = rect.width() / scale, rect.height() / scale
        source = QRectF((image.width() - sw) / 2, (image.height() - sh) / 2, sw, sh)
        p.setRenderHint(p.RenderHint.SmoothPixmapTransform, True)
        p.drawImage(rect, image, source)
    p.restore()
    del Qt


def _art(p, path, rect, detail: float) -> None:
    """A badge picture: SVG drawn sharp, or a PNG/JPG (a brand logo) fitted in."""
    from sprigcast.core import painted

    if path.suffix.lower() == ".svg":
        painted.draw(p, path, rect, detail)
        return
    image = style.picture(str(path))
    if image is None:
        return
    from PySide6.QtCore import QRectF

    scale = min(rect.width() / image.width(), rect.height() / image.height())
    w, h = image.width() * scale, image.height() * scale
    p.setRenderHint(p.RenderHint.SmoothPixmapTransform, True)
    p.drawImage(QRectF(rect.center().x() - w / 2, rect.center().y() - h / 2, w, h), image)


def _outlined(p, at, text: str, font, outline) -> None:
    """ "big-outline: W colour": the big words stroked round the outside."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QPainterPath, QPen

    width, col = outline
    path = QPainterPath()
    path.addText(at, font, text)
    p.save()
    p.setPen(QPen(style.qcolor(col), width * 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                  Qt.PenJoinStyle.RoundJoin))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPath(path)
    p.restore()


def _bar_height(look: style.Style) -> float:
    return {"line": 6.0, "ring": 6.0, "thick": 22.0, "dots": 14.0, "blocks": 14.0}.get(look.bar, 12.0)


def _glow(p, shape, glow, radius: float) -> None:
    """A soft glow around the card: a few widening see-through strokes (drawn once per change, no blur pass)."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QColor, QPen

    p.save()
    p.setBrush(Qt.BrushStyle.NoBrush)
    steps = 5
    for i in range(steps, 0, -1):
        c = QColor(glow)
        c.setAlphaF(glow.alphaF() * 0.16 * (steps - i + 1) / steps)
        p.setPen(QPen(c, 2 * radius * i / steps, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                      Qt.PenJoinStyle.RoundJoin))
        p.drawPath(shape)
    p.restore()


def _digits_shadow(p, at, text: str, size: int, look: style.Style) -> None:
    """Under the big words: "pixel" a hard one-step outline and a drop (the pixel frame's text-shadow), "soft" a
    gentle drop."""
    from PySide6.QtCore import QPointF

    colour = style.qcolor(look.digits_color)
    p.setPen(colour)
    if look.digits == "glow":  # neon: the words haloed in a colour
        for spread, alpha in ((0.10, 0.12), (0.06, 0.2), (0.03, 0.3)):
            c = style.qcolor(look.digits_color)
            c.setAlphaF(c.alphaF() * alpha)
            p.setPen(c)
            d = max(1.0, size * spread)
            for dx, dy in ((d, 0), (-d, 0), (0, d), (0, -d), (d * .7, d * .7), (-d * .7, d * .7), (d * .7, -d * .7),
                           (-d * .7, -d * .7)):
                p.drawText(at + QPointF(dx, dy), text)
        return
    if look.digits == "soft":
        colour.setAlphaF(colour.alphaF() * 0.55)
        p.setPen(colour)
        p.drawText(at + QPointF(0, max(2.0, size * 0.05)), text)
        return
    step = max(2.0, round(size * 0.04))
    for dx, dy in ((step, 0), (-step, 0), (0, -step), (0, step), (step, step), (-step, step), (0, 2.5 * step)):
        p.drawText(at + QPointF(dx, dy), text)


def _vine(p, rect, share: float, ink, accent: str = ACCENT, look: style.Style | None = None) -> None:
    """A countdown's vine: a faint track, the green part as long as the time left, a leaf at its tip. A look can
    make it a plain bar ("bar: solid", "line" or "thick"), chunky blocks ("bar: blocks 18 6") or dots, colour it
    or its track (a gradient too), square or round its ends, or drop the leaf ("hide: leaf")."""
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor

    look = look or PLAIN
    share = max(0.0, min(1.0, share))
    if look.bar_track:
        track = style.qcolor(look.bar_track)
    else:
        track = QColor(ink)
        track.setAlphaF(0.14 * ink.alphaF())
    square = look.bar_ends == "square" or (look.bar_ends != "round" and (
        look.bar == "blocks" or look.corners in ("pixel", "square", "cut")))
    r = 0.0 if square else rect.height() / 2
    p.setPen(Qt.PenStyle.NoPen)
    if look.bar == "dots":
        d = rect.height()
        count = max(1, int((rect.width() + d * 0.6) / (d * 1.6)))
        lit = round(count * share)
        fill = _gradient(rect, *look.bar_gradient, 90.0) if look.bar_gradient else style.qcolor(look.bar_color or accent)
        for i in range(count):
            p.setBrush(fill if i < lit else track)
            p.drawEllipse(QRectF(rect.x() + i * d * 1.6, rect.y(), d, d))
        return
    p.setBrush(track)
    p.drawRoundedRect(rect, r, r)
    if share <= 0:
        return
    p.setBrush(_gradient(rect, *look.bar_gradient, 90.0) if look.bar_gradient
               else style.qcolor(look.bar_color or accent))
    if look.bar == "blocks":
        end = rect.x() + rect.width() * share
        bx = rect.x()
        while bx < end - 0.5:
            p.drawRect(QRectF(bx, rect.y(), min(look.bar_block, end - bx), rect.height()))
            bx += look.bar_block + look.bar_gap
        return
    grown = QRectF(rect.x(), rect.y(), max(rect.height(), rect.width() * share), rect.height())
    p.drawRoundedRect(grown, r, r)
    if look.season:
        from sprigcast.core import season_art, seasons

        season_art.bar(p, seasons.resolve(look.season), grown, r, accent)
    if look.bar == "vine" and "leaf" not in look.hidden:
        tip = QPointF(grown.right() - r * 0.4, grown.center().y())
        p.drawPath(_leaf(tip, QPointF(tip.x() + r * 2.6, tip.y() - r * 2.6), 0.42))
