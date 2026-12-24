"""The flat overlay card (user 2026-12-24: "improve the overall design you have creative freedom ... if you think a
shape or design would be better, which also save names from being clipped that are longer or messages from
bleeding out").

One shape for every plugin card and alert:

    +-----------+                      +--------+
    | AD BREAK  |                      | TWITCH |     <- two tabs standing on the card: what it is, where from
    +-----------+----------------------+--------+
    |  (picture)  Big words, never cut          |     <- the pane: everything is measured before it is drawn,
    |             the line under them           |        so a long name gets smaller, then a second line, and a
    |  | a viewer's message, in its own strip | |        message gets its own strip the card's whole width
    +====progress along the card's foot=========+

Nothing overlaps: each part gets its room first (the foot bar, then a message's strip, then the picture, then the
words), and the words are fitted to what is left: smaller, then onto a second line, and only then cut.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, replace
from typing import Any

from sprigcast.core import style

TAB_H = 38.0  # the tabs' height above the pane
PAD_X, PAD_Y = 24.0, 14.0  # the pane's edge to what's in it
FOOT_BAR = 10.0  # the progress bar along the pane's foot
MARK = "\u2063"  # cards.MARK


@dataclass(frozen=True)
class Spec:
    label: str = ""  # the left tab ("AD BREAK")
    tag: str = ""  # the right tab ("TWITCH")
    tag_colour: str = ""
    title: str = ""  # the big words; a name between two MARKs is drawn in the accent
    line: str = ""  # the line with them
    line_on_top: bool = False
    quote: str = ""  # a viewer's own message: its own strip along the pane's foot
    meter: float | None = None  # progress 0..1 along the card's foot
    person: Any = None  # people_card.Person: their picture at the pane's left
    art: str = ""  # a picture file drawn at the pane's left instead (a platform's logo)
    title_px: float = 60.0  # the big words' size when there is room
    centre: bool = False  # the words centred in the pane (a card with no tab: a clock by itself)


def _q(colour, alpha: float | None = None):
    c = style.qcolor(colour) if isinstance(colour, str) else type(colour)(colour)
    if alpha is not None:
        c.setAlphaF(alpha)
    return c


def _pane_colour(look: style.Style):
    return style.qcolor(look.gradient[0]) if look.gradient else style.qcolor(look.card)


def _season(look: style.Style):
    if not look.season:
        return None
    from sprigcast.core import seasons

    return seasons.resolve(look.season)


def radius_of(look: style.Style) -> float:
    return 0.0 if look.corners in ("square", "pixel", "cut") else 16.0


# The frame -----------------------------------------------------------------------------------------------

def frame(p, width: float, height: float, look: style.Style, label: str = "", tag: str = "",
          tag_colour: str = "") -> tuple[float, float, float, float]:
    """The card: its pane, the tabs standing on it, its edge and the look's scene. Returns the pane (x, y, w, h)."""
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QFontMetricsF, QPainterPath, QPen

    from sprigcast.core import cards, season_art

    season = _season(look)
    m = float(cards.EDGE) + (season_art.ROOM if season_art.built_in(season) else 0.0)
    if look.opacity < 1.0:
        p.setOpacity(look.opacity)
    r = radius_of(look)
    bw = look.border_width or 2.0
    font = cards._eyebrow_font(look)
    fm = QFontMetricsF(font)
    label, tag = label.upper(), tag.upper()
    tabs = bool(label or tag)
    top = m + (TAB_H if tabs else 0.0)
    x, y, w, h = m, top, width - 2 * m, height - m - top
    pane = QPainterPath()
    pane.addRoundedRect(QRectF(x, y, w, h), r, r)
    tag_w = (fm.horizontalAdvance(tag) + 30.0) if tag else 0.0
    label_w = min(fm.horizontalAdvance(label) + 40.0, w - tag_w - (14.0 if tag else 0.0)) if label else 0.0
    tr = min(r, 12.0)

    def tab(left: float, wide: float):
        path = QPainterPath()
        path.addRoundedRect(QRectF(left, m, wide, TAB_H + r + 2), tr, tr)
        return path

    shape = QPainterPath(pane)
    left_tab = tab(x, label_w) if label else None
    right_tab = tab(x + w - tag_w, tag_w) if tag else None
    for one in (left_tab, right_tab):
        if one is not None:
            shape = shape.united(one)
    shape = shape.simplified()
    if season is not None:
        season_art.under(p, season, shape, x, m, w, height - 2 * m, look)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(_pane_colour(look))
    p.drawPath(shape)
    # the look's scene, kept to the pane's right end
    kind = season.id if season is not None else look.scene
    if kind:
        p.save()
        p.setClipPath(pane)
        season_art.scene(p, kind, x, y, w, h)
        season_art.clear_words_side(p, _pane_colour(look), x, y, w, h)
        p.restore()
    head = style.qcolor(look.head) if look.head else _pane_colour(look).lighter(125)
    line = style.qcolor(look.border_color)
    if left_tab is not None:
        p.save()
        p.setClipPath(left_tab.intersected(_rect_path(x, m, label_w, TAB_H)))
        p.fillRect(QRectF(x, m, label_w, TAB_H), head)
        if season is None:  # the everyday tab: a strip in the top line's colour down its left edge
            p.fillRect(QRectF(x, m, bw + 5.0, TAB_H), style.qcolor(look.eyebrow or look.accent))
        p.restore()
    chip = style.qcolor(tag_colour or look.accent)
    if right_tab is not None:
        p.save()
        p.setClipPath(right_tab.intersected(_rect_path(x + w - tag_w, m, tag_w, TAB_H)))
        fill = _mix(chip, _pane_colour(look), 0.24)
        p.fillRect(QRectF(x + w - tag_w, m, tag_w, TAB_H), fill)
        p.restore()
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(line, bw, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    inner = QPainterPath()
    inner.addRoundedRect(QRectF(x + bw / 2, y + bw / 2, w - bw, h - bw), max(0.0, r - bw / 2), max(0.0, r - bw / 2))
    outline = inner
    for one, left, wide in ((left_tab, x, label_w), (right_tab, x + w - tag_w, tag_w)):
        if one is not None:
            t = QPainterPath()
            t.addRoundedRect(QRectF(left + bw / 2, m + bw / 2, wide - bw, TAB_H + r + 2), tr, tr)
            outline = outline.united(t)
    p.drawPath(outline.simplified())
    if tabs:  # the pane's own top line, under the tabs too
        p.drawLine(QPointF(x + r, y + bw / 2), QPointF(x + w - r, y + bw / 2))
    base = m + (TAB_H + fm.capHeight()) / 2 + (3.0 if season_art.part(season, "top") else 1.0)
    p.setFont(font)
    if label:
        p.setPen(style.qcolor(look.eyebrow or look.accent))
        shown = fm.elidedText(label, Qt.TextElideMode.ElideRight, label_w - 30.0)
        p.drawText(QPointF(x + (24.0 if season is None else 18.0), base), shown)
    if tag:
        p.setPen(chip.lighter(135))
        p.drawText(QPointF(x + w - tag_w + 15.0, base), tag)
    if season is not None:
        if label:
            season_art.edge_top(p, season, x, m, label_w, tr, drips=False)
        if tag:
            season_art.edge_top(p, season, x + w - tag_w, m, tag_w, tr, drips=False)
        gap_left = x + label_w - (2 if label else 0)
        gap_right = x + w - tag_w + (2 if tag else 0)
        season_art.edge_top(p, season, gap_left, y, gap_right - gap_left, 0.0 if tabs else r,
                            left_round=not label, right_round=not tag, radius=r)
        season_art.edge_foot(p, season, x, y + h, w, r)
    return x, y, w, h


def _rect_path(x: float, y: float, w: float, h: float):
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QPainterPath

    path = QPainterPath()
    path.addRect(QRectF(x, y, w, h))
    return path


def _mix(a, b, share: float):
    from PySide6.QtGui import QColor

    return QColor(round(a.red() * share + b.red() * (1 - share)), round(a.green() * share + b.green() * (1 - share)),
                  round(a.blue() * share + b.blue() * (1 - share)))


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

def paint(width: int, height: int, spec: Spec, look: style.Style, detail: float = 1.0):
    """The flat card as a picture, width x height box units."""
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QPainterPath

    from sprigcast.core import cards, painted, people_card, season_art

    image, p = painted.canvas(width, height, detail)
    x, y, w, h = frame(p, width, height, look, spec.label if look.shows("eyebrow") else "",
                       spec.tag if look.shows("eyebrow") else "", spec.tag_colour)
    season = _season(look)
    ink = style.qcolor(look.text)
    soft = style.qcolor(look.label) if look.label else _q(ink, 0.8)
    accent = style.qcolor(look.accent)
    r = radius_of(look)
    bw = look.border_width or 2.0
    foot = y + h - PAD_Y
    # 1. the progress bar along the card's foot
    if spec.meter is not None:
        bar = QRectF(x + bw, y + h - bw - FOOT_BAR, w - 2 * bw, FOOT_BAR)
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(x + bw, y + bw, w - 2 * bw, h - 2 * bw), max(0.0, r - bw), max(0.0, r - bw))
        p.save()
        p.setClipPath(clip)
        share = max(0.0, min(1.0, spec.meter))
        p.fillRect(bar, style.qcolor(look.bar_track) if look.bar_track else _q(ink, 0.14))
        grown = QRectF(bar.x(), bar.y(), bar.width() * share, bar.height())
        p.fillRect(grown, style.qcolor(look.bar_color or look.accent))
        if season is not None and share > 0:
            season_art.bar(p, season, grown, 0.0, accent)
        p.restore()
        foot = bar.top() - PAD_Y + 2
    top = y + PAD_Y
    left, right = x + PAD_X, x + w - PAD_X
    big, small = cards._fonts(look)
    # 2. a viewer's message: its own strip, the pane's whole width
    if spec.quote:
        qf = type(small)(small)
        qf.setPixelSize(round(24 * look.scale))
        room = right - left - 26.0
        most_h = max(30.0, min((foot - top) * 0.68, foot - top - 70.0))
        lines, qf, qm, step = fit(f"“{spec.quote}”", qf, room, most_h - 18.0, 6, 13, 1.28)
        strip_h = block_height(lines, qm, step) + 20.0
        strip = QRectF(left - 8, foot - strip_h + 4, right - left + 16, strip_h)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(_q("#ffffff", 0.07))
        p.drawRoundedRect(strip, 8.0 if r else 0.0, 8.0 if r else 0.0)
        p.setBrush(accent)
        p.drawRoundedRect(QRectF(strip.left(), strip.top(), 5.0, strip.height()), 2.5 if r else 0.0, 2.5 if r else 0.0)
        draw_lines(p, lines, qf, qm, step, strip.left() + 18.0, strip.top() + 10.0, room, _q(ink, 0.92), accent)
        foot = strip.top() - 10.0
    # 3. the picture
    avail = foot - top
    words_left = left
    if spec.person is not None:
        crown = 26.0 if spec.person.crown else 0.0
        side = max(44.0, min(avail - crown, 132.0))
        rect = QRectF(left, top + crown + (avail - crown - side) / 2, side, side)
        people_card._picture(p, spec.person.picture, rect, look, look.accent, 4.0, spec.person.name, detail)
        if spec.person.crown:
            people_card._crown(p, rect.center().x(), rect.top() - 2, side * 0.42, "#f2c94c")
        words_left = rect.right() + 22.0
    elif spec.art:
        from pathlib import Path

        side = min(avail, 96.0)
        cards._art(p, Path(spec.art), QRectF(left, top + (avail - side) / 2, side, side), detail)
        words_left = left + side + 22.0
    # 4. the words, fitted to the room that is left
    room = right - words_left
    lf = type(small)(small)
    lf.setPixelSize(round(26 * look.scale))
    line_lines, lm, lstep = [], None, 0.0
    line_h = 0.0
    if spec.line:
        line_lines, lf, lm, lstep = fit(spec.line, lf, room, avail * 0.46 if avail > 90 else avail * 0.3, 3, 13, 1.3)
        line_h = block_height(line_lines, lm, lstep)
    gap = min(16.0, avail * 0.13) if spec.line else 0.0
    tf = type(big)(big)
    tf.setPixelSize(max(20, round(spec.title_px)))
    cards._snug(tf, look)
    title_lines, tf, tm, tstep = fit(spec.title, tf, room, max(12.0, avail - line_h - gap), 2, 16, 1.12)
    title_h = block_height(title_lines, tm, tstep) + (tm.descent() * 0.3 if spec.line else 0.0)
    block = title_h + gap + line_h
    at = top + max(0.0, (avail - block) / 2)
    if spec.line and spec.line_on_top:
        draw_lines(p, line_lines, lf, lm, lstep, words_left, at, room, soft, accent, spec.centre)
        at += line_h + gap
    draw_lines(p, title_lines, tf, tm, tstep, words_left, at, room, ink, accent, spec.centre)
    at += title_h + gap
    if spec.line and not spec.line_on_top:
        draw_lines(p, line_lines, lf, lm, lstep, words_left, at, room, soft, accent, spec.centre)
    p.end()
    return image


def from_words(words, look: style.Style) -> Spec:
    """A cards.Words as a flat card's parts."""
    from sprigcast.core import cards

    title = words.big
    if words.mark and MARK not in title and words.mark in title:
        title = title.replace(words.mark, f"{MARK}{words.mark}{MARK}", 1)
    small = words.small if cards._small_shown(look) else ""
    return Spec(label=words.eyebrow, tag=words.chip, tag_colour=words.chip_colour,
                title=cards.cased(title, look.big_case), line=cards.cased(small, look.small_case),
                line_on_top=words.small_on_top if not look.small_position else look.small_position == "top",
                meter=words.vine if look.shows("vine") else None, art=words.art,
                title_px=cards._big_size(words, look) * (0.8 if (words.eyebrow or small) else 1.0),
                centre=not words.eyebrow and look.align == "center")


def wanted(look: style.Style | None) -> bool:
    """The flat looks: those with a title tab (look rule "head")."""
    return look is not None and bool(look.head)


__all__ = ["Spec", "paint", "frame", "from_words", "wanted", "fit", "draw_lines", "replace"]
