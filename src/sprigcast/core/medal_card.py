"""The medallion card (user 2026-12-24 "i prefer this design, starts with the picture medallion then animates out to
show the card and if there is a message it animates like a slide down after"): every plugin card and alert.

A round medal at the left (a viewer's picture, or the card's own mark), the look's ring round it (core/medal_art.py),
a bar growing out of it with the words, and a viewer's message hanging under the bar. The card's colours, its scene
and that ring are what show the season. Nothing is ever cut: fit() makes the words smaller, then wraps them, and a
long name breaks where a reader would.

The card fills its fixed box (tests/test_card_boxes_fit.py): the ring's own reach sets the medal's size.
paint(..., pop, grow, drop) are the entrance's three steps, each 0..1 (store/alerts.py).
"""
from __future__ import annotations

import logging
import re
import threading
from dataclasses import dataclass, replace
from typing import Any

from sprigcast.core import painted, style

log = logging.getLogger(__name__)

MARK = "\u2063"  # cards.MARK
EDGE = 2.0  # the card's box keeps this much round it
BUBBLE_FROM = 0.65  # with a message, the bar's foot sits this far down the box; the message has the rest
LONG, LONG_FROM = 240, 0.5  # a message over this many letters (Text to Speech) gets more of the box: shown whole
# How far each ring reaches past the picture's edge, in picture radii: (left, top, right, foot). Measured from the
# ring pictures (tests/test_medal_card.py keeps them true); the drawn rings' reach is known.
REACH = {
    "black-history": (1.15, 1.15, 1.15, 1.15), "canopy": (1.27, 1.32, 1.30, 1.26),
    "christmas": (1.41, 1.38, 1.36, 1.45), "clean": (1.13, 1.13, 1.13, 1.13), "cozy": (1.11, 1.11, 1.11, 1.11),
    "easter": (1.24, 1.21, 1.26, 1.20), "fall": (1.27, 1.30, 1.21, 1.27), "halloween": (1.21, 1.17, 1.19, 1.26),
    "neon": (1.25, 1.25, 1.25, 1.25), "new-year": (1.23, 1.19, 1.22, 1.19), "plain": (1.11, 1.11, 1.11, 1.11),
    "spring": (1.22, 1.17, 1.13, 1.21), "summer": (1.40, 1.33, 1.40, 1.33),
    "thanksgiving": (1.20, 1.20, 1.23, 1.19), "valentines": (1.16, 1.18, 1.21, 1.30),
    "veterans": (1.15, 1.15, 1.15, 1.34), "village-post": (1.14, 1.14, 1.13, 1.14),
    "winter": (1.28, 1.32, 1.33, 1.32), "glass": (1.14, 1.14, 1.14, 1.14), "pixel": (1.295, 1.295, 1.295, 1.295),
    "": (1.12, 1.12, 1.12, 1.12)}
CROWN_REACH = 1.57  # a crowned picture: the crown stands this far above the picture's middle


@dataclass(frozen=True)
class Spec:
    label: str = ""  # the small row over the words ("AD BREAK")
    tag: str = ""  # a dot and a name beside it ("TWITCH")
    tag_colour: str = ""
    title: str = ""  # the big words; a name between two MARKs is drawn in the accent
    line: str = ""  # the line with them
    line_on_top: bool = False
    quote: str = ""  # a viewer's own message: it hangs under the bar
    meter: float | None = None  # progress 0..1 along the bar's foot
    person: Any = None  # people_card.Person: their picture is the medal
    art: str = ""  # a picture file in the medal instead (a platform's logo)
    badge: str = ""  # else the card's own mark (cards._badge)
    openness: float = 1.0  # (the Live count's eye)
    title_px: float = 50.0  # the big words' size when there is room
    title_least: float = 0.0  # over 0: they shrink to this before they go on a second line


def wanted(look: style.Style | None) -> bool:
    """Every look with a card. "Just Numbers" (no card) stays as it was, and so does a card whose frame someone
    wrote out themselves (their own picture, a stepped or cut frame, an inner line, rivets): that frame is theirs."""
    if look is None or look.card_image or look.corners in ("pixel", "cut") or look.inner_width or look.rivets:
        return False
    return bool(look.gradient) or style.qcolor(look.card).alpha() > 0


def kind_of(look: style.Style) -> str:
    """Which ring and scene: the look's season, a built-in look's own, or "" (someone's own colours: a plain ring)."""
    if look.season:
        from sprigcast.core import seasons

        season = seasons.resolve(look.season)
        if season is not None:
            return season.id
    return look.scene


def square(look: style.Style) -> bool:
    return look.corners in ("square", "pixel", "cut")


@dataclass(frozen=True)
class Shape:
    """Where everything sits, in box units."""
    r: float  # the picture's radius
    cx: float
    cy: float
    top: float  # the bar
    bar_h: float
    right: float
    words: float  # where the words start
    corner: float
    bubble: float  # where a message's bubble starts (its left); it runs from the bar's foot to the box's


def shape(width: float, height: float, look: style.Style, kind: str, message: bool, crown: bool = False,
          long: bool = False) -> Shape:
    left, up, right, down = REACH.get(kind, REACH[""])
    if crown:
        up = max(up, CROWN_REACH)
    if message:
        r = (height * (LONG_FROM if long else BUBBLE_FROM) - EDGE) / (up + 1.0)
    else:
        r = (height - 2 * EDGE) / (up + down)
    r = min(r, (width - 2 * EDGE) / (left + right + 0.5))  # (a very narrow card: the medal gives way)
    cx, cy = EDGE + r * left, EDGE + r * up
    bar_h = 2 * r - 2
    spill = 6.0 if kind == "pixel" else 0.0  # the pixel look's hard shadow
    return Shape(r, cx, cy, cy - bar_h / 2, bar_h, width - EDGE - spill, cx + r * right + 14.0,
                 4.0 if square(look) else min(26.0, bar_h * 0.22), cx + r + 14.0)


def side_room(height: float) -> tuple[float, float]:
    """(left, right): the room the medal and the bar's end take beside the words (cards.card_width). The same in
    every look, so a card's box stays one width when the season changes: a middling ring's reach."""
    r = (height - 2 * EDGE) / 2.6
    return EDGE + r * 2.6 + 14.0, EDGE + 28.0


# Words that are never cut --------------------------------------------------------------------------------

_SOFT = re.compile(r"(?<=[_\-.])|(?<=[a-z])(?=[A-Z])|(?<=[A-Za-z])(?=\d)|(?<=\d)(?=[A-Za-z])")


def _runs(text: str) -> list[tuple[str, bool]]:
    """The words, each with whether it is inside a marked name."""
    out, marked = [], False
    for i, part in enumerate(text.split(MARK)):
        marked = i % 2 == 1
        if part:
            out.append((part, marked))
    return out


def _tokens(text: str) -> list[tuple[str, bool]]:
    """Runs split at spaces, the space kept on the word before it."""
    out = []
    for part, marked in _runs(text):
        for word in re.findall(r"\S+\s*|\s+", part):
            out.append((word, marked))
    return out


def _width(metrics, tokens) -> float:
    return metrics.horizontalAdvance("".join(t for t, _ in tokens).rstrip())


def _break(tokens: list[tuple[str, bool]], metrics, room: float, most: int) -> list[list[tuple[str, bool]]] | None:
    """The tokens on up to `most` lines no wider than `room`, or None when they don't fit. A single word wider
    than a line (a long name) is split where a reader would: after _ - ., between aB, between letters and digits,
    else anywhere."""
    lines: list[list[tuple[str, bool]]] = [[]]
    queue = list(tokens)
    while queue:
        word, marked = queue.pop(0)
        trial = lines[-1] + [(word, marked)]
        if _width(metrics, trial) <= room:
            lines[-1] = trial
            continue
        if lines[-1]:
            if len(lines) == most:
                return None
            lines.append([])
            queue.insert(0, (word, marked))
            continue
        # a word by itself wider than the line
        cuts = [mt.start() for mt in _SOFT.finditer(word) if 0 < mt.start() < len(word)]
        fits = [c for c in cuts if metrics.horizontalAdvance(word[:c]) <= room]
        cut = max(fits) if fits else 0
        if not cut:
            cut = len(word)
            while cut > 1 and metrics.horizontalAdvance(word[:cut]) > room:
                cut -= 1
        lines[-1] = [(word[:cut], marked)]
        if len(lines) == most:
            return None
        lines.append([])
        queue.insert(0, (word[cut:], marked))
    return [line for line in lines if line] or [[]]


def fit(text: str, font, room: float, height: float, most: int, least: int, step_share: float = 1.16):
    """(lines, font, metrics, line step): the words at the font's size, or smaller, on as many lines as they need
    (up to `most`) inside room x height. Fewer lines win over bigger letters only when the letters stay above
    two thirds of their size. Cut with "…" only when they don't fit at `least` px on `most` lines."""
    from PySide6.QtGui import QFontMetricsF

    tokens = _tokens(text)
    start = font.pixelSize()
    best = None
    for lines_allowed in range(1, most + 1):
        f = type(font)(font)
        size = start
        while size >= least:
            f.setPixelSize(size)
            m = QFontMetricsF(f)
            step = size * step_share
            lines = _break(tokens, m, room, lines_allowed)
            if lines is not None and m.capHeight() + (len(lines) - 1) * step <= height:
                if best is None or size > best[1].pixelSize() * 1.18:
                    best = (lines, type(font)(f), m, step)
                break
            size -= 1
        if best is not None and best[1].pixelSize() >= start * 0.66:
            break
    if best is not None:
        return best
    f = type(font)(font)
    f.setPixelSize(least)
    m = QFontMetricsF(f)
    step = least * step_share
    rows = max(1, min(most, int((height - m.capHeight()) // step) + 1))
    from sprigcast.core.people_card import wrap_words

    plain = "".join(t for t, _ in tokens)
    return [[(one, False)] for one in wrap_words(plain, m, room, rows)], f, m, step


def draw_lines(p, lines, font, metrics, step: float, x: float, top: float, room: float, ink, accent,
               centre: bool = False) -> float:
    """Draws fitted lines from `top` (their cap line); returns where they end."""
    from PySide6.QtCore import QPointF

    p.setFont(font)
    base = top + metrics.capHeight()
    for line in lines:
        at = x + (max(0.0, room - _width(metrics, line)) / 2 if centre else 0.0)
        for word, marked in line:
            p.setPen(accent if marked else ink)
            p.drawText(QPointF(at, base), word)
            at += metrics.horizontalAdvance(word)
        base += step
    return base - step + (metrics.descent() * 0.4)


def block_height(lines, metrics, step: float) -> float:
    return metrics.capHeight() + (len(lines) - 1) * step if lines else 0.0


# The card ------------------------------------------------------------------------------------------------

# The card's parts ----------------------------------------------------------------------------------------

def _q(colour, alpha: float | None = None):
    from PySide6.QtGui import QColor

    c = QColor(style.qcolor(colour)) if isinstance(colour, str) else QColor(colour)
    if alpha is not None:
        c.setAlphaF(alpha)
    return c


def _inks(look: style.Style) -> dict[str, Any]:
    from sprigcast.core import medal_art

    return {"pane": medal_art.pane_colour(look), "line": _q(look.border_color), "ink": _q(look.text),
            "accent": _q(look.accent), "soft": _q(look.label) if look.label else _q(look.text, 0.8),
            "eye": _q(look.eyebrow or look.accent)}


def _one_line(text: str, font, room: float, least: float) -> None:
    """The font made smaller, down to `least` px, until the words fit on one line."""
    from PySide6.QtGui import QFontMetricsF

    plain = text.replace(MARK, "")
    size, least = font.pixelSize(), max(16, int(least))
    while size > least and QFontMetricsF(font).horizontalAdvance(plain) > room:
        size -= 1
        font.setPixelSize(size)


_NOTED: set[tuple[int, int]] = set()  # (letters, room) already in the log


def _note_fit(text: str, lines, room: float) -> None:
    """A line in the log when a card's big words were cut, or broken inside a word: how long and how wide, never
    the words (they can be a viewer's name). Once each, and only the first few."""
    plain = text.replace(MARK, "")
    shown = ["".join(t for t, _ in line).strip() for line in lines]
    cut = bool(shown) and shown[-1].endswith("\u2026") and not plain.rstrip().endswith("\u2026")
    broken = not cut and len(" ".join(shown).split()) > len(plain.split())
    key = (len(plain), int(room))
    if not (cut or broken) or key in _NOTED or len(_NOTED) >= 20:
        return
    _NOTED.add(key)
    log.info("card words %s: %d letters in %d px, on %d lines", "cut" if cut else "broken inside a word", len(plain),
             int(room), len(shown))


@dataclass
class _Words:
    """The words, measured for their room: drawn after the scene, which keeps clear of them."""
    draw: Any
    right: float  # how far right they reach


def _lay_words(x: float, y: float, w: float, h: float, spec: Spec, look: style.Style) -> _Words:
    """The small row, the big words and the line: fitted, then centred in the room's height."""
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QFont, QFontMetricsF

    from sprigcast.core import cards

    k = _inks(look)
    big, small = cards._fonts(look)
    ef = QFont(cards._eyebrow_font(look))
    ef.setPixelSize(max(13, round(17 * min(1.0, h / 100))))
    em = QFontMetricsF(ef)
    label, tag = spec.label.upper(), spec.tag.upper()
    lab_h = em.capHeight() + 11.0 if label or tag else 0.0
    room = h - lab_h
    lf = QFont(small)
    lf.setPixelSize(round(25 * look.scale))
    ll, lm, ls, lh = [], None, 0.0, 0.0
    if spec.line:
        ll, lf, lm, ls = fit(spec.line, lf, w, max(12.0, min(room * 0.36, room - 22.0)), 3, 12, 1.3)
        lh = block_height(ll, lm, ls)
    gap = 11.0 if spec.line and spec.title else 0.0
    tf = QFont(big)
    tf.setPixelSize(max(16, round(spec.title_px)))
    if "Press Start" not in tf.family():  # (the pixel font's spaces close up when it is drawn snug)
        cards._snug(tf, look)
    if spec.title and spec.title_least:  # (Petal 12-31: "Startin / g Now") smaller on one line before it wraps
        _one_line(spec.title, tf, w, spec.title_least)
    tl, tm, ts, th = [], None, 0.0, 0.0
    if spec.title:
        tl, tf, tm, ts = fit(spec.title, tf, w, max(12.0, room - lh - gap), 2, 16, 1.12)
        if len(tl) > 1 and gap and spec.line_on_top:  # (Petal 12-31, Playing Now) a small row and two lines of a long
            # name filled the bar from edge to edge: the name a step smaller, air over the row and under its tails
            tl, tf, tm, ts = fit(spec.title, tf, w, max(12.0, room - lh - gap - 18.0), 2, 16, 1.12)
        _note_fit(spec.title, tl, w)
        th = block_height(tl, tm, ts)
        if gap and not spec.line_on_top:  # the line under big words stays clear of their tails (g, y, @)
            gap = min(max(gap, tm.descent() * 0.8), max(gap, h - lab_h - th - lh))
    if lab_h + th + gap + lh > h:  # a short bar (a long message under it): the gaps give way, not the words
        gap = max(3.0, min(gap, h - lab_h - th - lh))
    at = y + max(0.0, (h - (lab_h + th + gap + lh)) / 2)
    if tl and (spec.line_on_top or not spec.line):  # the last line's tails (g, y) keep clear of the bar's edge
        tail = tm.tightBoundingRect("".join(t for t, _ in tl[-1])).bottom()
        at -= max(0.0, min(at + lab_h + th + gap + lh + tail - (y + h + 6), at - (y - 8)))
    label_w = em.horizontalAdvance(label)
    tag_at = x + (label_w + 26 if label else 12)
    if tag and tag_at + em.horizontalAdvance(tag) > x + w:  # the place's name gives way before the row is cut
        tag = ""
    reach = max([label_w + (26 + em.horizontalAdvance(tag) if tag else 0.0)]
                + [_width(tm, one) for one in tl] + [_width(lm, one) for one in ll])

    def draw(p) -> None:
        top = at
        if lab_h:
            base = top + em.capHeight()
            p.setFont(ef)
            p.setPen(k["eye"])
            p.drawText(QPointF(x, base), label)
            if tag:
                colour = _q(spec.tag_colour or look.accent)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(colour)
                p.drawEllipse(QPointF(tag_at - 12, base - em.capHeight() / 2), 3.5, 3.5)
                light = k["pane"].lightness() > 150 and k["pane"].alpha() > 150
                p.setPen(colour.darker(125) if light else colour.lighter(140))
                p.drawText(QPointF(tag_at, base), tag)
            top += lab_h
        if spec.line and spec.line_on_top:
            draw_lines(p, ll, lf, lm, ls, x, top, w, k["soft"], k["accent"])
            top += lh + gap
        if tl:
            draw_lines(p, tl, tf, tm, ts, x, top, w, k["ink"], k["accent"])
            top += th + gap
        if spec.line and not spec.line_on_top:
            draw_lines(p, ll, lf, lm, ls, x, top, w, k["soft"], k["accent"])

    return _Words(draw, x + reach)


def _message(p, x: float, y: float, w: float, h: float, text: str, look: style.Style, pad: float = 10.0) -> None:
    from PySide6.QtGui import QFont

    from sprigcast.core import cards

    qf = QFont(cards._fonts(look)[1])
    qf.setPixelSize(round(23 * look.scale))
    lines, qf, qm, step = fit(f"\u201c{text}\u201d", qf, w - 2 * pad, h - 2 * pad, 9, 10, 1.3 if len(text) <= LONG else 1.22)
    tall = block_height(lines, qm, step) + qm.descent()  # (its tails count: as much air under the words as over)
    draw_lines(p, lines, qf, qm, step, x + pad, y + (h - tall) / 2, w - 2 * pad, _q(look.text, 0.92), _q(look.accent))


def _meter(p, rect, share: float, look: style.Style, radius: float) -> None:
    from PySide6.QtCore import QRectF, Qt

    from sprigcast.core import medal_art, seasons

    p.save()
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(_q(look.bar_track) if look.bar_track else _q(look.text, 0.14))
    p.drawRoundedRect(rect, radius, radius)
    grown = QRectF(rect.x(), rect.y(), rect.width() * max(0.0, min(1.0, share)), rect.height())
    p.setBrush(_q(look.bar_color or look.accent))
    p.drawRoundedRect(grown, radius, radius)
    if look.season and grown.width() > 0:
        medal_art.bar(p, seasons.resolve(look.season), grown, radius, _q(look.accent))
    p.restore()


def _ease(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 1 - (1 - t) ** 3


def _bar_path(s: Shape, kind: str, end: float, open_foot: bool):
    """The bar from the medal's middle to `end`: round where it leaves the medal, the look's corners at its end
    (stepped in the pixel look); open_foot: its right foot is square, a message's bubble joins it there."""
    from PySide6.QtCore import QPointF, QRectF
    from PySide6.QtGui import QPainterPath, QPolygonF

    top, foot, half, c = s.top, s.top + s.bar_h, s.bar_h / 2, s.corner
    if kind == "pixel":
        st = 6.0
        pts = [(s.cx + half, top), (end - 2 * st, top), (end - 2 * st, top + st), (end - st, top + st),
               (end - st, top + 2 * st), (end, top + 2 * st)]
        pts += [(end, foot)] if open_foot else [(end, foot - 2 * st), (end - st, foot - 2 * st), (end - st, foot - st),
                                                (end - 2 * st, foot - st), (end - 2 * st, foot)]
        pts += [(s.cx, foot), (s.cx, top)]
        path = QPainterPath()
        path.addPolygon(QPolygonF([QPointF(*one) for one in pts]))
        path.closeSubpath()
        return path
    path = QPainterPath()
    path.moveTo(s.cx + half, top)
    path.lineTo(end - c, top)
    path.arcTo(QRectF(end - 2 * c, top, 2 * c, 2 * c), 90, -90)
    if open_foot:
        path.lineTo(end, foot)
    else:
        path.lineTo(end, foot - c)
        path.arcTo(QRectF(end - 2 * c, foot - 2 * c, 2 * c, 2 * c), 0, -90)
    path.lineTo(s.cx + half, foot)
    path.arcTo(QRectF(s.cx, top, 2 * half, s.bar_h), 270, -180)
    path.closeSubpath()
    return path


def _ground(p, s: Shape, look: style.Style, kind: str, k: dict, bar, hangs: bool, foot: float, bubble_h: float,
            slide: float, clear: float, width: float, height: float, scene=None) -> None:
    """The card under its words: the bar and a message's bubble as one shape, the look's scene, the line round it."""
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QPainterPath, QPen

    from sprigcast.core import medal_art

    outline = QPainterPath(bar)
    if hangs:
        bubble = QPainterPath()
        c = min(20.0, s.corner)
        bubble.addRoundedRect(QRectF(s.bubble, foot - 30 + slide, s.right - s.bubble, bubble_h + 30), c, c)
        outline = outline.united(bubble).simplified()
    p.setPen(Qt.PenStyle.NoPen)
    if kind == "pixel":  # a hard shadow, one step down and right
        p.setBrush(_q("#000000", 0.45))
        p.drawPath(outline.translated(6, 6))
    pane = QColor(k["pane"])
    if kind == "pixel":
        pane.setAlpha(245)
    p.setBrush(pane)
    p.drawPath(outline)
    whole = QPainterPath()
    whole.addRoundedRect(QRectF(s.cx, s.top, s.right - s.cx, s.bar_h), s.corner, s.corner)
    if scene is None:
        medal_art.scene2(p, look, kind, bar.intersected(whole), s.cx, s.top, s.right - s.cx, s.bar_h, clear)
    else:  # (the entrance) the whole bar's scene, kept, shown as far as the bar has grown
        p.save()
        p.setClipPath(bar.intersected(whole))
        p.resetTransform()
        p.drawImage(0, 0, scene)
        p.restore()
    if hangs:
        p.save()
        p.setClipPath(outline)
        p.fillRect(QRectF(0, foot, width, height), _q("#000000", 0.20))
        p.fillRect(QRectF(s.bubble, foot, 5, height), k["accent"])
        p.restore()
    p.setBrush(Qt.BrushStyle.NoBrush)
    if kind == "pixel":
        p.setPen(QPen(k["line"], 4.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.SquareCap, Qt.PenJoinStyle.MiterJoin))
    else:
        p.setPen(QPen(k["line"], 2.0))
    p.drawPath(outline)


_KEPT: dict[tuple, Any] = painted.Kept()  # a card's ground and its medal's ring at one size, drawn once (a few, newest kept)
KEEP = 12


_KEEPING = threading.Lock()  # (cards are painted on more than one thread)


def _keep(key: tuple, image) -> None:
    with _KEEPING:
        while len(_KEPT) >= KEEP:
            _KEPT.pop(next(iter(_KEPT)), None)
        _KEPT[key] = image


def _let_go() -> None:
    with _KEEPING:
        _KEPT.clear()


painted.at_rest("medal cards", _let_go)  # (Hemlock 2026-12-25: 30 MB stayed with every card off the air)


def _ring(p, cx: float, cy: float, r: float, kind: str, look: style.Style) -> None:
    from sprigcast.core import medal_art

    if medal_art.has_ring(kind):
        medal_art.ring(p, kind, cx, cy, r)
    else:
        medal_art.line_ring(p, cx, cy, r, look.accent, medal_art.pane_colour(look))


def _medal(p, s: Shape, spec: Spec, look: style.Style, kind: str, detail: float, pop: float) -> None:
    """The picture and its ring, popped in from nothing."""
    from pathlib import Path

    from PySide6.QtCore import QRectF, Qt

    from sprigcast.core import cards, medal_art, people_card

    p.save()
    p.translate(s.cx, s.cy)
    p.scale(pop, pop)
    p.translate(-s.cx, -s.cy)
    rect = QRectF(s.cx - s.r, s.cy - s.r, 2 * s.r, 2 * s.r)
    p.setPen(Qt.PenStyle.NoPen)
    if spec.person is not None:
        round_look = replace(look, season="", corners="round")  # (the medal is round in every look)
        people_card._picture(p, spec.person.picture, rect, round_look, look.accent, 0.0, spec.person.name, detail)
    else:
        back = _q(look.card).darker(140)
        back.setAlpha(255)
        p.setBrush(back)
        p.drawEllipse(rect)
        if spec.art:
            side = s.r * 1.2
            cards._art(p, Path(spec.art), QRectF(s.cx - side / 2, s.cy - side / 2, side, side), detail)
        else:
            p.save()
            p.translate(s.cx, s.cy)
            p.scale(s.r / (cards.BADGE / 2), s.r / (cards.BADGE / 2))
            cards._badge(p, 0.0, 0.0, spec.badge or "sprig", look.accent, spec.openness, disc=False)
            p.restore()
    if pop == 1.0:  # the ring at this size: scaled from its picture once
        from sprigcast.core import painted

        side = 2 * s.r * 1.6
        key = ("ring", kind, look.accent if not medal_art.has_ring(kind) else "", look.card, round(s.r, 2), detail)
        kept = _KEPT.get(key)
        if kept is None:
            kept, g = painted.canvas(round(side) + 1, round(side) + 1, detail)
            _ring(g, side / 2, side / 2, s.r, kind, look)
            g.end()
            _keep(key, kept)
        p.drawImage(QRectF(s.cx - side / 2, s.cy - side / 2, kept.width() / detail, kept.height() / detail), kept)
    else:
        _ring(p, s.cx, s.cy, s.r, kind, look)
    if spec.person is not None and spec.person.crown:
        people_card._crown(p, s.cx, s.cy - s.r - 2, s.r * 0.78, "#f2c94c")
    if spec.person is not None and spec.person.tag:
        _tag(p, s, spec.person, look)
    p.restore()


TOUCH_COLOURS = {"sparkle": "#ffe58a", "trail": "#8fdc6a", "glow": "#ffd36e"}


def _tag(p, s: Shape, person, look: style.Style) -> None:
    """(plan part 5) the partner's level on a small chip over the medal's foot, as the podium's places sit. Its bond
    touch shows on the chip only (never a floating bit by the medal): a sparkle star before the words, a leaf-green
    edge for the trail, a soft warm glow round it."""
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QFontMetricsF, QPainterPath, QPen

    from sprigcast.core import cards

    font = cards._fonts(look)[1]
    font.setPixelSize(max(9, round(s.r * 0.24)))
    font.setBold(True)
    metrics = QFontMetricsF(font)
    star = metrics.height() * 0.62 if person.touch == "sparkle" else 0.0
    w = metrics.horizontalAdvance(person.tag) + 16 + (star + 4 if star else 0)
    h = metrics.height() + 4
    rect = QRectF(s.cx - w / 2, s.cy + s.r * 0.86 - h / 2, w, h)  # (above the ring's foot: a wreath's bow shows)
    radius = 0 if square(look) else h / 2
    touch = TOUCH_COLOURS.get(person.touch, "")
    p.setPen(Qt.PenStyle.NoPen)
    if person.touch == "glow":
        for grow, alpha in ((7.0, 0.10), (4.5, 0.18), (2.5, 0.28)):
            p.setBrush(_q(touch, alpha))
            p.drawRoundedRect(rect.adjusted(-grow, -grow, grow, grow), radius + grow, radius + grow)
    p.setBrush(_q("#000000", 0.80))
    p.setPen(QPen(_q(touch), 2.0) if person.touch in ("trail", "glow") else Qt.PenStyle.NoPen)
    p.drawRoundedRect(rect, radius, radius)
    p.setFont(font)
    p.setPen(QColor("#ffffff"))
    words = rect.adjusted(star + 4 if star else 0, 0, 0, 0)
    p.drawText(words, int(Qt.AlignmentFlag.AlignCenter), person.tag)
    if star:
        cx, cy, r = rect.left() + 8 + star / 2, rect.center().y(), star / 2
        path = QPainterPath(QPointF(cx, cy - r))
        for x, y in ((0.22, -0.22), (1, 0), (0.22, 0.22), (0, 1), (-0.22, 0.22), (-1, 0), (-0.22, -0.22), (0, -1)):
            path.lineTo(QPointF(cx + x * r, cy + y * r))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(_q(touch))
        p.drawPath(path)


def paint(width: int, height: int, spec: Spec, look: style.Style, detail: float = 1.0, pop: float = 1.0,
          grow: float = 1.0, drop: float = 1.0):
    """The card as a picture, width x height box units. pop, grow, drop (0..1): the medal pops in, the bar grows
    out of it, a message slides down from under the bar."""
    from PySide6.QtCore import QRectF

    from sprigcast.core import medal_art, painted

    image, p = painted.canvas(width, height, detail)
    kind = kind_of(look)
    k = _inks(look)
    said = bool(spec.quote)
    s = shape(width, height, look, kind, said, bool(spec.person is not None and spec.person.crown),
              len(spec.quote) > LONG)
    half = s.bar_h / 2
    end = s.cx + half + (s.right - s.cx - half) * max(0.0, min(1.0, grow))
    if grow > 0.01:
        hangs = said and drop > 0.0
        bar = _bar_path(s, kind, end, hangs)
        foot = s.top + s.bar_h
        bubble_h = height - EDGE - (6.0 if kind == "pixel" else 0.0) - foot
        slide = -(1 - drop) * bubble_h
        # the words are measured first: the scene keeps to the room they leave
        words_foot = foot - (30 if spec.meter is not None else 0)
        laid = _lay_words(s.words, s.top + 14, s.right - 28 - s.words, words_foot - s.top - 28, spec, look)
        clear = round((laid.right + 18.0) / 12) * 12.0  # (in steps: a clock's digits don't redraw the scene)

        def ground(g, scene=None) -> None:
            _ground(g, s, look, kind, k, bar, hangs, foot, bubble_h, slide, clear, width, height, scene)

        if grow >= 1.0 and drop >= 1.0:  # the card at rest: its ground is drawn once and kept (the words change)
            key = ("ground", look.key, kind, width, height, detail, said, s, clear)
            kept = _KEPT.get(key)
            if kept is None:
                kept, g = painted.canvas(width, height, detail)
                ground(g)
                g.end()
                _keep(key, kept)
            p.save()
            p.resetTransform()
            p.drawImage(0, 0, kept)
            p.restore()
        else:
            # (Hemlock 2026-12-25: the scene was painted afresh for each of the entrance's pictures, the card's
            # biggest cost) the whole bar's scene is painted once and kept; each picture shows as much as has grown
            key = ("scene", look.key, kind, width, height, detail, s, clear)
            scene = _KEPT.get(key)
            if scene is None:
                from PySide6.QtGui import QPainterPath

                scene, g = painted.canvas(width, height, detail)
                whole = QPainterPath()
                whole.addRoundedRect(QRectF(s.cx, s.top, s.right - s.cx, s.bar_h), s.corner, s.corner)
                medal_art.scene2(g, look, kind, whole, s.cx, s.top, s.right - s.cx, s.bar_h, clear)
                g.end()
                _keep(key, scene)
            ground(p, scene)
        p.save()
        p.setClipPath(bar)
        p.setOpacity(_ease((grow - 0.55) / 0.45))
        if spec.meter is not None:
            _meter(p, QRectF(s.words, foot - 28, s.right - 30 - s.words, 10), spec.meter, look, 5)
        laid.draw(p)
        p.restore()
        if hangs:
            p.save()
            p.setClipRect(QRectF(0, foot, width, height))
            p.setOpacity(_ease((drop - 0.4) / 0.6))
            p.translate(0, slide)
            inset = 4.0 if kind == "pixel" else 0.0  # (the pixel look's thick line)
            _message(p, s.bubble + 8, foot, s.right - s.bubble - 16, bubble_h - inset, spec.quote, look)
            p.restore()
    _medal(p, s, spec, look, kind, detail, min(pop, pop_room(s, kind, width, height, spec)))
    p.end()
    return image


def pop_room(s: Shape, kind: str, width: float, height: float, spec: Spec | None = None) -> float:
    """The most the medal may swell as it pops in (entrance's ease out back overshoots about 10%) and still show
    whole in the card's box: a bigger pop had its ring and bow cut flat at the box's edges on Test (user 2026-12-25,
    test build 4: "most of the overlays on the test still cut")."""
    left, up, _right, down = REACH.get(kind, REACH[""])
    if spec is not None and spec.person is not None and getattr(spec.person, "crown", False):
        up = max(up, CROWN_REACH)
    r = max(s.r, 1e-6)
    return max(1.0, min((s.cx - 1) / (r * left), (s.cy - 1) / (r * up), (height - s.cy - 1) / (r * down)))


HEAD = 112.0  # the podium card's top band: its words, the look's scene at its far end


def paint_podium(width: int, height: int, spec: Spec, people: list, look: style.Style, detail: float = 1.0):
    """The tall card with a row of viewers (Roll Call, First Five): the words in a band along its top, then each
    place's picture in the look's ring, 1st in the middle. Names are fitted, never cut (people_card.fit_name)."""
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QFontMetricsF, QPainterPath, QPen

    from sprigcast.core import cards, medal_art, painted, people_card

    image, p = painted.canvas(width, height, detail)
    kind = kind_of(look)
    k = _inks(look)
    spill = 6.0 if kind == "pixel" else 0.0
    x, y, w, h = EDGE, EDGE, width - 2 * EDGE - spill, height - 2 * EDGE - spill
    corner = 4.0 if square(look) else 26.0
    pane = QPainterPath()
    pane.addRoundedRect(QRectF(x, y, w, h), corner, corner)
    p.setPen(Qt.PenStyle.NoPen)
    if kind == "pixel":
        p.setBrush(_q("#000000", 0.45))
        p.drawPath(pane.translated(6, 6))
    fill = QColor(k["pane"])
    if kind == "pixel":
        fill.setAlpha(245)
    p.setBrush(fill)
    p.drawPath(pane)
    laid = _lay_words(x + 28, y + 14, w - 56, HEAD - 28, replace(spec, title_px=min(spec.title_px, 46.0)), look)
    band = QPainterPath()
    band.addRect(QRectF(x, y, w, HEAD))
    medal_art.scene2(p, look, kind, pane.intersected(band), x, y, w, HEAD, laid.right + 18.0)
    p.save()
    p.setClipPath(pane)
    p.fillRect(QRectF(x, y + HEAD, w, h), _q("#000000", 0.20))
    p.fillRect(QRectF(x, y + HEAD - 1, w, 2), _q(k["line"], 0.7 * k["line"].alphaF()))
    p.restore()
    p.setBrush(Qt.BrushStyle.NoBrush)
    if kind == "pixel":
        p.setPen(QPen(k["line"], 4.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.SquareCap, Qt.PenJoinStyle.MiterJoin))
    else:
        p.setPen(QPen(k["line"], 2.0))
    p.drawPath(pane)
    laid.draw(p)
    # the row of pictures: every one stands on one line, the 1st's foot
    count = max(1, min(5, len(people)))
    order = people_card.ORDER[count]
    sizes = [people_card.SIZES[i] if count > 1 else people_card.SIZES[0] for i in range(count)]
    reach = REACH.get(kind, REACH[""])
    out = max(reach) - 1.0  # how far a ring stands out of its picture, in radii
    gap = 26.0 + people_card.SIZES[0] * out
    total = sum(sizes[i] for i in order) + gap * (count - 1)
    name_font = cards._fonts(look)[1]
    name_font.setPixelSize(round(22 * look.scale))
    name_font.setBold(True)
    nm = QFontMetricsF(name_font)
    first = people_card.SIZES[0]
    over = first * (CROWN_REACH - 1) / 2 if any(one.crown for one in people) else first * out / 2
    row_top = y + HEAD + 14
    under = 16 + nm.height() + 16  # the place's tag, the name, the room under it
    scale = min(1.0, (w - 56 - first * out) / total, max(0.4, (y + h - under - row_top) / (first + over)))
    at = x + w / 2 - total * scale / 2
    base = row_top + (over + first) * scale + max(0.0, (y + h - under - row_top - (first + over) * scale) / 2)
    # every name on one line, under the biggest picture's tag
    names_at = base + first * scale / 2 * out * 0.5 + (nm.height() * 0.7 + 2) / 2 + 8 + nm.ascent()
    for place in order:
        person = people[place]
        side = sizes[place] * scale
        rect = QRectF(at, base - side, side, side)
        cx, cy, r = rect.center().x(), rect.center().y(), side / 2
        round_look = replace(look, season="", corners="round")
        people_card._picture(p, person.picture, rect, round_look, look.accent, 0.0, person.name, detail, dim=person.open)
        if medal_art.has_ring(kind):
            medal_art.ring(p, kind, cx, cy, r)
        else:
            medal_art.line_ring(p, cx, cy, r, look.accent, k["pane"])
        if person.crown and not person.open:
            people_card._crown(p, cx, cy - r - 2, r * 0.78, "#f2c94c")
        # its place on a small tag over the picture's foot, the name under it
        tag_font = cards._fonts(look)[1]
        tag_font.setPixelSize(round(15 * look.scale * max(0.7, scale)))
        tag_font.setBold(True)
        tm = QFontMetricsF(tag_font)
        tw, th = tm.horizontalAdvance(person.place) + 14, tm.height() + 2
        tag = QRectF(cx - tw / 2, rect.bottom() + r * out * 0.5 - th / 2, tw, th)
        lead = place == 0
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(_q(look.accent) if lead else _q("#000000", 0.78))
        p.drawRoundedRect(tag, 0 if square(look) else th / 2, 0 if square(look) else th / 2)
        p.setFont(tag_font)
        p.setPen(QColor("#141414") if lead and _q(look.accent).lightness() > 150 else QColor("#ffffff"))
        p.drawText(tag, int(Qt.AlignmentFlag.AlignCenter), person.place)
        soft = QColor(k["ink"])
        soft.setAlphaF(soft.alphaF() * (0.45 if person.open else 1.0))
        p.setPen(soft)
        name, font, metrics = people_card.fit_name("Open" if person.open else person.name, name_font,
                                                   side + gap * scale - 6)
        if name:
            p.setFont(font)
            p.drawText(QPointF(cx - metrics.horizontalAdvance(name) / 2, names_at), name)
        at += side + gap * scale
    p.end()
    return image


def from_words(words, look: style.Style) -> Spec:
    """A cards.Words as the card's parts."""
    from sprigcast.core import cards

    title = words.big
    if words.mark and MARK not in title and words.mark in title:
        title = title.replace(words.mark, f"{MARK}{words.mark}{MARK}", 1)
    small = words.small if cards._small_shown(look) else ""
    shown = look.shows("eyebrow")
    return Spec(label=words.eyebrow if shown else "", tag=words.chip if shown else "", tag_colour=words.chip_colour,
                title=cards.cased(title, look.big_case), line=cards.cased(small, look.small_case),
                line_on_top=words.small_on_top if not look.small_position else look.small_position == "top",
                meter=words.vine if look.shows("vine") else None, art=words.art, badge=words.badge,
                openness=words.openness,
                title_px=cards._big_size(words, look) * (0.8 if (words.eyebrow or small) else 1.0),
                title_least=cards._big_size(words, look) * words.shrink * 0.8 if words.shrink < 1 else 0.0)


__all__ = ["Spec", "paint", "paint_podium", "from_words", "wanted", "kind_of", "shape", "side_room", "fit", "draw_lines", "replace"]
