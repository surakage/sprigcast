"""News ticker: a thin bar along the bottom of your bloom that scrolls your own news, like a TV news crawl.

Add News Ticker (+ → Plugins → News Ticker): it gets a sprig of its own, a bar across the bottom of your bloom
in every shape. Move or resize it like anything else.

Messages: one a line, such as "No stream Friday: back Saturday 7 PM" or "Follow on X @yourname". They scroll
by one after another, round and round. Label: the tag on the left ("News"; leave it empty for none).
Speed: 1 slow to 10 fast. Bar Height: how thin the bar is. Separator: what sits between two messages (Dot,
Leaf or Line).

Style tab: Accent (the label and the separators), Text and Card colour (the bar; a colour ending in 00 is
see-through), Font, Text size, Corners and Custom look. Looks: Bulletin, Canopy and Daylight to start from.

Apps and the Stream Deck can turn messages on and off without opening it. A message is named by its number
(1 is the first line) or its words:
    {"do": "ticker.hide", "number": 2}                  stop showing the second message
    {"do": "ticker.show", "text": "No stream Friday"}   show it again
    {"do": "ticker.toggle", "number": 1}                on if it's off, off if it's on
    {"do": "ticker.add", "text": "Raid incoming!"}      a new message at the end
    {"do": "ticker.remove", "number": 3}                take one away
    {"do": "ticker.set", "messages": "One\\nTwo"}        every message at once, one a line
    {"do": "ticker.get"}                                every message, its number and whether it's on
Each works on every News ticker, or the one named by "source". Changes are saved with your blooms.

It's light: the words are drawn once when they change, off the render thread. Each frame only slides those
pictures along (the graphics card does it with SprigCast's engine), and only when they've moved a whole pixel.
With no messages on, the bar hides and nothing is drawn. Off screen it does nothing.

A SprigCast store plugin: add it from Tools → Plugin store.
"""

from __future__ import annotations

import logging
import math
import threading
import time
from dataclasses import dataclass
from typing import Any

import numpy as np

from sprigcast.control.native import ApiError, commit_settings, register_action
from sprigcast.core import drawn, painted, style
from sprigcast.core import motion
from sprigcast.core.source import Source, register
from sprigcast.plugin_hooks import register_item_menu

log = logging.getLogger(__name__)

PLUGIN = {"id": "ticker", "name": "News Ticker", "version": 72, "adds": "Source",
          "works_with": "Works on its own",
          "about": "A thin bar along the bottom that scrolls your own news: schedule changes, socials, "
                   "shout-outs.",
          "new": "Speed is Slow, Medium or Fast. "
                 "Before: it was a number."}

KIND = "ticker"
W = 1920  # the bar's box is the width of a 1080p canvas; Bar Height says how tall
LEAST_H, MOST_H, BAR_H = 32, 120, 56
EDGE = 2  # room around the bar for its rim's soft edge
SPEED_PX = 30  # box units a second for each step of Speed (4: 120, about four letters a second)
MOST_MESSAGES = 20
MOST_LETTERS = 160  # a longer message is cut with "…"
MOST_PIECE_PX = 8000  # no picture wider than this: older graphics cards can't hold wider ones
MOST_FPS = 60
SEPARATORS = (("dot", "Dot"), ("leaf", "Leaf"), ("line", "Line"))  # A-Z
LOOK_BASE = {"text_color": "#f2f7f3", "card_color": "#151c19e8", "accent_color": "#4fd88f", "corners": "round"}
DEFAULT_MESSAGES = "Welcome to the stream!\nNext stream: Friday 7 PM\nFollow on X @yourname"


# Messages -------------------------------------------------------------------------------------------------------


def messages(settings: dict[str, Any]) -> list[str]:
    """Every message, one a line: blank lines left out, spaces tidied, long ones cut."""
    out = []
    for line in str(settings.get("messages", "") or "").splitlines():
        text = " ".join(line.split())
        if text:
            out.append(text if len(text) <= MOST_LETTERS else text[: MOST_LETTERS - 1].rstrip() + "…")
    return out[:MOST_MESSAGES]


def _off(settings: dict[str, Any]) -> set[str]:
    off = settings.get("off") or []
    return {str(t).casefold() for t in off} if isinstance(off, (list, tuple)) else set()


def shown(settings: dict[str, Any]) -> list[str]:
    """The messages that scroll by: every one not turned off (from an app)."""
    off = _off(settings)
    return [m for m in messages(settings) if m.casefold() not in off]


def _number(settings: dict[str, Any], key: str, least: float, most: float, fallback: float) -> float:
    try:
        value = float(settings.get(key, fallback))
    except (TypeError, ValueError):
        return fallback
    return max(least, min(most, value)) if math.isfinite(value) else fallback


def bar_height(settings: dict[str, Any]) -> int:
    return int(round(_number(settings, "bar_height", LEAST_H, MOST_H, BAR_H)))


def speed(settings: dict[str, Any]) -> float:
    """Box units a second the words slide."""
    return _number(settings, "speed", 1, 10, 4) * SPEED_PX


def look_of(settings: dict[str, Any]) -> style.Style:
    return style.resolve(settings, LOOK_BASE)


# Drawing (on the pictures lane, once per change) ----------------------------------------------------------------


@dataclass
class Pieces:
    """The bar, drawn: `base` (the bar and its label, with the room the words slide through left clear), and
    `pieces`, one picture per message with its separator, already on the bar's colour. Sizes in pixels."""

    width: int
    height: int
    room: tuple[int, int]  # the words slide between these two x
    base: np.ndarray  # pBGRA
    base_image: object  # the same as a QImage (for the engine's list)
    pieces: list[np.ndarray]
    images: list[object]
    period: int  # all the pieces' widths: they come round again after this many pixels
    detail: float


def _array(image) -> np.ndarray:
    """A premultiplied QImage's pixels (pBGRA), copied."""
    w, h = image.width(), image.height()
    rows = np.frombuffer(image.constBits(), dtype=np.uint8).reshape(h, image.bytesPerLine())[:, : w * 4]
    return rows.reshape(h, w, 4).copy()


def _image(array: np.ndarray):
    from PySide6.QtGui import QImage

    array = np.ascontiguousarray(array)
    h, w = array.shape[:2]
    return QImage(array.data, w, h, w * 4, QImage.Format.Format_ARGB32_Premultiplied).copy()


def _ink_on(accent) -> Any:
    """Dark words on a light accent, light words on a dark one."""
    from PySide6.QtGui import QColor

    lum = 0.2126 * accent.redF() + 0.7152 * accent.greenF() + 0.0722 * accent.blueF()
    return QColor("#07130d") if lum > 0.5 else QColor("#f8faf9")


def _fonts(look: style.Style, h: float):
    from PySide6.QtGui import QFont

    words = QFont()
    words.setFamilies(look.families())
    words.setWeight(QFont.Weight.Bold)
    words.setPixelSize(max(6, min(round(h * 0.8), look.px(h * 0.46))))
    label = QFont(words)
    label.setWeight(QFont.Weight.ExtraBold)
    label.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, max(1.0, h * 0.03))
    return words, label


def draw(settings: dict[str, Any], detail: float = 1.0) -> Pieces | None:
    """The bar and its messages as pictures, `detail` pixels per box unit. None with no message on."""
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QFontMetricsF, QLinearGradient, QPainter, QPen

    texts = shown(settings)
    if not texts:
        return None
    painted.brand_fonts()
    look = look_of(settings)
    H = bar_height(settings)
    k = detail if detail > 0 else 1.0
    words_font, label_font = _fonts(look, H)
    x, y, w, h = EDGE, EDGE, W - 2 * EDGE, H - 2 * EDGE
    card, ink, accent = style.qcolor(look.card), style.qcolor(look.text), style.qcolor(look.accent)

    # The bar, with its label on the left.
    image, p = painted.canvas(W, H, k)
    shape = style.card_path(QRectF(x, y, w, h), h * 0.3, look)
    if look.shadow and card.alpha():
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, int(45 * card.alphaF())))
        p.drawPath(shape.translated(0, 1.5))
    if card.alpha():
        top = QColor(card).lighter(122)
        top.setAlpha(card.alpha())
        fill = QLinearGradient(0, y, 0, y + h)
        fill.setColorAt(0.0, top)
        fill.setColorAt(1.0, card)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(fill)
        p.drawPath(shape)
    if look.border_width:
        p.setPen(QPen(style.qcolor(look.border_color), look.border_width))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(shape)
    elif card.alpha():
        rim = QColor(accent)
        rim.setAlphaF(0.34 * card.alphaF())
        p.setPen(QPen(rim, 1.5))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(shape)
    end = h * 0.5  # the bar's round ends stay out of the room the words slide through
    room_left = x + end
    label = str(settings.get("label", "") or "").strip()[:24]
    if label and look.shows("label", settings):
        m = QFontMetricsF(label_font)
        label_w = m.horizontalAdvance(label) + h * 0.9
        p.save()
        p.setClipPath(shape)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(accent)
        p.drawRect(QRectF(x, y, label_w, h))
        p.restore()
        p.setFont(label_font)
        p.setPen(_ink_on(accent))
        p.drawText(QPointF(x + h * 0.45, y + (h + m.capHeight()) / 2), label)
        room_left = x + label_w + h * 0.25
    p.end()
    base = _array(image)
    pw, ph = base.shape[1], base.shape[0]
    r0, r1 = round(room_left * pw / W), round((x + w - end) * pw / W)
    r1 = max(r0 + 1, r1)
    column = base[:, (r0 + r1) // 2].astype(np.uint16)  # the bar's colour from top to bottom, where words go
    base[:, r0:r1] = 0  # the words slide in here (drawn with the bar's colour behind them)

    # One picture per message, its separator after it, on the bar's colour.
    m = QFontMetricsF(words_font)
    cap = m.capHeight()
    gap = h * 0.55
    sep = str(settings.get("separator", "dot") or "dot")
    pieces, images = [], []
    for text in texts:
        most = MOST_PIECE_PX / k - 2 * gap - h * 0.5
        if m.horizontalAdvance(text) > most:
            text = m.elidedText(text, Qt.TextElideMode.ElideRight, most)
        text_w = m.horizontalAdvance(text)
        piece_w = text_w + 2 * gap + h * 0.32
        img, q = painted.canvas(max(1, math.ceil(piece_w)), H, k)
        q.setFont(words_font)
        q.setPen(ink)
        q.drawText(QPointF(0, y + (h + cap) / 2), text)
        _separator(q, sep, text_w + gap + h * 0.16, y + h / 2, h, accent)
        q.end()
        text_px = _array(img)
        alpha = text_px[..., 3:4].astype(np.uint16)
        under = column[: text_px.shape[0], None, :]
        piece = (text_px.astype(np.uint16) + (under * (255 - alpha) + 127) // 255).clip(0, 255).astype(np.uint8)
        pieces.append(piece)
        images.append(_image(piece))
    return Pieces(width=pw, height=ph, room=(r0, r1), base=base, base_image=_image(base), pieces=pieces,
                  images=images, period=sum(piece.shape[1] for piece in pieces), detail=k)


def _separator(p, kind: str, cx: float, cy: float, h: float, accent) -> None:
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QPainterPath

    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(accent)
    if kind == "line":
        p.drawRoundedRect(QRectF(cx - h * 0.03, cy - h * 0.26, h * 0.06, h * 0.52), h * 0.03, h * 0.03)
    elif kind == "leaf":
        r = h * 0.16
        path = QPainterPath(QPointF(cx - r, cy + r))
        path.cubicTo(QPointF(cx - r, cy - r * 0.2), QPointF(cx - r * 0.2, cy - r), QPointF(cx + r, cy - r))
        path.cubicTo(QPointF(cx + r, cy + r * 0.2), QPointF(cx + r * 0.2, cy + r), QPointF(cx - r, cy + r))
        p.drawPath(path)
    else:
        r = h * 0.08
        p.drawEllipse(QPointF(cx, cy), r, r)


def places(drawn_bar: Pieces, slid: int) -> list[tuple[int, int, int, int]]:
    """Where each piece shows after the words slid `slid` pixels: (piece, x on the bar, first and last column
    of the piece that show). The first message comes in at the right of the room; the bar is full from then."""
    r0, r1 = drawn_bar.room
    period = drawn_bar.period
    if period <= 0:
        return []
    start = r1 - (slid % period)
    while start > r0:
        start -= period
    out = []
    while start < r1:
        at = start
        for i, piece in enumerate(drawn_bar.pieces):
            pw = piece.shape[1]
            a, b = max(at, r0), min(at + pw, r1)
            if a < b:
                out.append((i, a, a - at, b - at))
            at += pw
        start += period
    return out


def frame(drawn_bar: Pieces, slid: int) -> np.ndarray:
    """The bar after the words slid `slid` pixels, as a pBGRA picture (Python's compositor)."""
    out = drawn_bar.base.copy()
    for i, x, c0, c1 in places(drawn_bar, slid):
        out[:, x: x + (c1 - c0)] = drawn_bar.pieces[i][:, c0:c1]
    return out


def sliding(drawn_bar: Pieces, px_per_s: float, t0: float, key: str) -> drawn.Marquee:
    """The bar for an engine that slides it itself (Engine.source_marquee): the bar once, then each piece once,
    one after another from the right of the room at t0 (perf_counter), sliding left px_per_s box units a second and
    coming round every period, as places() would put them. Handed over only when the words or look change."""
    k = drawn_bar.width / W
    H = drawn_bar.height / k
    d = drawn.Marquee(W, round(H))
    d.image(f"{key}:bar", drawn_bar.base_image, 0, 0, W, H)
    r0, r1 = drawn_bar.room
    d.start_sliding(px_per_s / k, r0 / k, r1 / k, drawn_bar.period / k, t0)
    at = r1
    for i, piece in enumerate(drawn_bar.pieces):
        pw = piece.shape[1]
        d.image(f"{key}:{i}", drawn_bar.images[i], at / k, 0, pw / k, H)
        at += pw
    return d


def listed(drawn_bar: Pieces, slid: int, key: str) -> drawn.Drawn:
    """The same as a list for the engine: the bar once, then each piece where it shows (nothing is painted)."""
    k = drawn_bar.width / W
    H = drawn_bar.height / k
    d = drawn.Drawn(W, round(H))
    d.image(f"{key}:bar", drawn_bar.base_image, 0, 0, W, H)
    for i, x, c0, c1 in places(drawn_bar, slid):
        d.image(f"{key}:{i}", drawn_bar.images[i], x / k, 0, (c1 - c0) / k, H, (c0, 0, c1 - c0, drawn_bar.height))
    return d


# The source -------------------------------------------------------------------------------------------------------


run_job = None  # tests set one that runs straight away; else the pictures lane (core/workers.py)


def _run(job, *args):
    if run_job is not None:
        return run_job(job, *args)
    from sprigcast.core import workers

    return workers.picture(job, *args, name="news ticker")


@register(KIND)
class TickerSource(Source):
    """The words are drawn on the pictures lane when they change. With the native engine they're handed over once
    and the engine slides them itself (Hemlock idea 2, user 2026-12-10: Python did that up to 60 times a second);
    otherwise video_frame slides them along and hands over a new frame only when they've moved a whole pixel (at
    most MOST_FPS a second)."""

    label = "News Ticker"
    defaults = {"messages": DEFAULT_MESSAGES, "label": "News", "speed": 4, "bar_height": BAR_H, "separator": "dot",
                "text_color": LOOK_BASE["text_color"], "card_color": LOOK_BASE["card_color"],
                "accent_color": LOOK_BASE["accent_color"], "font": "", "text_scale": 100, "corners": "round",
                "show_label": True, "custom_look": ""}
    choices = {"separator": SEPARATORS, "speed": ((2, "Slow"), (4, "Medium"), (7, "Fast"))}
    kept_choices = {"speed": {n: "Your Own Speed" for n in range(1, 11)}}  # (a number saved before stays as it is)
    ranges = {"bar_height": (LEAST_H, MOST_H, 2, " px")}
    placeholders = {"messages": "One message a line", "label": "None"}
    looks = {  # ready-made ones to start from (A-Z)
        "Bulletin": {"text_color": "#ffffff", "card_color": "#0e1a2ee8", "accent_color": "#e5484d"},
        "Canopy": {"text_color": "#f2f7f3", "card_color": "#151c19e8", "accent_color": "#4fd88f"},
        "Daylight": {"text_color": "#14201a", "card_color": "#f4f7f2ee", "accent_color": "#2f9e63"},
    }
    # (user 2026-12-05 "all plugins need a v1 makeover") titled cards on Settings, units beside the boxes
    # (user 2026-12-22, Petal's step pages) numbered steps
    # (user 2026-12-27 "Looks good" on Petal's plugins11) Quick Start holds what you set first; the rest is under More
    line_rows = {"messages": "Add a Message"}
    steps = (("Quick Start", ("messages", "label", "speed")),)
    labels = {"label": "Label at the Start", "show_label": "Show the Label", "bar_height": "Bar Height"}
    cards = (("Messages", ("messages", "label", "separator")), ("Motion", ("speed", "bar_height")))
    units = {"bar_height": "px"}
    sleeps = True
    sharp = True  # drawn at the size it's shown
    own_sprig = (W, BAR_H)
    own_sprig_corner = "bottom_edge"
    channel_order = painted.Frame.channel_order

    @classmethod
    def sample(cls, settings: dict[str, Any], detail: float = 1.0):
        """(Petal: a Preview is never empty) the bar with its words part way along, standing still."""
        bar = draw({**cls.defaults, **settings}, detail)
        if bar is None:
            return None
        r0, r1 = bar.room
        picture = _image(frame(bar, (r1 - r0) % bar.period if bar.period > 0 else 0))  # the first message at the label
        return picture.copy(0, 0, min(picture.width(), 5 * picture.height()), picture.height())  # its start, about as wide as the Preview's box (Petal: readable at 1024)

    def __init__(self, source_id: str, settings: dict[str, Any]):
        super().__init__(source_id, settings)
        self._lock = threading.Lock()
        self._bar: Pieces | None = None
        self._bar_key: tuple | None = None
        self._job = None  # (key, Future)
        self._turn = 0
        self._since = time.monotonic()  # the words slide from then
        self._shown: tuple | None = None  # what the last frame showed
        self._last = 0.0
        self.status = "ok"

    @property
    def size(self) -> tuple[int, int]:
        return W, bar_height(self.settings)

    def update(self, settings: dict[str, Any]) -> None:
        if shown(settings) != shown(self.settings):
            self._since = time.monotonic()  # new words come in from the right
        super().update(settings)
        self._shown = None

    def sleep(self) -> None:
        self._turn += 1
        self._job = None
        self._bar = None
        self._bar_key = None
        self._shown = None

    def _key(self) -> tuple:
        return (tuple(shown(self.settings)), bar_height(self.settings), str(self.settings.get("label", "")),
                str(self.settings.get("separator", "")), bool(self.settings.get("show_label", True)),
                look_of(self.settings).key, round(self.detail, 4))

    def _drawn(self) -> Pieces | None:
        """The bar for these settings, once it's drawn (asks for it when they've changed)."""
        key = self._key()
        job = self._job
        if job is not None and job[1].done():
            self._job = None
            try:
                bar = job[1].result()
            except Exception:  # noqa: BLE001 (logged by the lane; drawn again with the next change)
                bar = None
            if job[0][1] == self._turn:
                self._bar, self._bar_key = bar, job[0][0]
            job = None
        if key != self._bar_key and job is None:
            self._job = ((key, self._turn), _run(draw, dict(self.settings), self.detail))
            job = self._job
            if job[1].done():  # tests: drawn straight away
                return self._drawn()
        return self._bar if self._bar_key is not None else None

    def video_frame(self) -> np.ndarray | drawn.Drawn | None:
        if not shown(self.settings):
            self.status = "add a message: one a line" if not messages(self.settings) else "every message is off"
            key = ("gone", self.size)
            if key == self._shown:
                return None
            self._shown = key
            return painted.clear_frame(*self.size)
        self.status = "ok"
        bar = self._drawn()
        if bar is None:
            return None  # being drawn: what's on screen stays a tick or two
        now = time.monotonic()
        if drawn.slides():  # the engine slides the words itself: a new list only when they or the look change
            key = ("sliding", id(bar), speed(self.settings), self._since)
            if key == self._shown:
                return None
            self._shown = key
            t0 = time.perf_counter() - (now - self._since)  # (the slide's start on the engine's clock)
            return sliding(bar, speed(self.settings) * bar.detail, t0, f"ticker:{self.id}")
        if now - self._last < 1.0 / motion.fps(MOST_FPS, motion.LIGHT_SCROLL_FPS) - 0.002 and self._shown is not None:
            return None
        slid = int((now - self._since) * speed(self.settings) * bar.detail)
        key = (id(bar), slid % bar.period if bar.period else 0)
        if key == self._shown:
            return None  # hasn't moved a whole pixel
        self._shown = key
        self._last = now
        if drawn.wanted():
            return listed(bar, slid, f"ticker:{self.id}")
        return frame(bar, slid)


# The API and right-click ------------------------------------------------------------------------------------------


def _tickers(api, data: dict) -> list:
    if data.get("source") is not None:
        source = api._source(data, "source")
        if source.kind != KIND:
            raise ApiError("bad_request", f"{source.name} isn't a News ticker.")
        return [source]
    found = [s for s in api.col.sources if s.kind == KIND]
    if not found:
        raise ApiError("not_found", "Add a News ticker first (+ → Plugins → News Ticker).")
    return found


def _answer(source) -> dict[str, Any]:
    off = _off(source.settings)
    return {"source": getattr(source, "name", ""),
            "messages": [{"number": i, "text": t, "on": t.casefold() not in off}
                         for i, t in enumerate(messages(source.settings), 1)]}


def _which(settings: dict[str, Any], data: dict) -> str:
    """The message `number` (1 is the first) or `text` names, as it's written in Messages."""
    have = messages(settings)
    if data.get("number") is not None:
        try:
            n = int(str(data["number"]).strip())
        except ValueError:
            raise ApiError("bad_request", "number must be a whole number (1 is the first message).") from None
        if not 1 <= n <= len(have):
            raise ApiError("not_found", f"There's no message {n}: it has {len(have)}.")
        return have[n - 1]
    text = " ".join(str(data.get("text") or "").split()).casefold()
    if not text:
        raise ApiError("bad_request", "Say which message: number (1 is the first) or text.")
    exact = [m for m in have if m.casefold() == text]
    if exact:
        return exact[0]
    part = [m for m in have if text in m.casefold()]
    if len(part) == 1:
        return part[0]
    if part:
        raise ApiError("bad_request", f"{len(part)} messages have those words: say more, or use number.")
    raise ApiError("not_found", "No message has those words.")


def _with_off(settings: dict[str, Any], off: set[str]) -> dict[str, Any]:
    kept = {m.casefold() for m in messages(settings)} & off  # turned-off messages that aren't there are forgotten
    return {**settings, "off": sorted(kept)}


def change(api, sources, how) -> dict[str, Any]:
    """Give each ticker how(settings), save it (kept with your blooms) and redraw. Answers for the first."""
    for source in sources:
        source.settings = how(dict(source.settings))
    commit_settings(api.host, sources, "sources")
    return _answer(sources[0])


def _turn(on: bool | None):
    def run(api, data):
        sources = _tickers(api, data)
        named = {_which(s.settings, data) for s in sources if _try(s.settings, data)}
        if not named:
            _which(sources[0].settings, data)  # says why
        keys = {t.casefold() for t in named}

        def how(settings):
            off = _off(settings)
            for t in keys:
                if t not in {m.casefold() for m in messages(settings)}:
                    continue
                if on is None:
                    off ^= {t}
                elif on:
                    off.discard(t)
                else:
                    off.add(t)
            return _with_off(settings, off)

        return change(api, sources, how)

    return run


def _try(settings: dict[str, Any], data: dict) -> bool:
    try:
        _which(settings, data)
        return True
    except ApiError:
        return False


def _clean(text: Any) -> str:
    text = " ".join(str(text or "").split())
    if not text:
        raise ApiError("bad_request", "text must say the message.")
    return text[:MOST_LETTERS]


def _add(api, data):
    text = _clean(data.get("text"))
    sources = _tickers(api, data)
    for source in sources:
        if len(messages(source.settings)) >= MOST_MESSAGES:
            raise ApiError("bad_request", f"{source.name} has {MOST_MESSAGES} messages, the most it takes.")

    def how(settings):
        lines = messages(settings)
        if text.casefold() not in {m.casefold() for m in lines}:
            lines.append(text)
        off = _off(settings) - {text.casefold()}  # added: on
        return _with_off({**settings, "messages": "\n".join(lines)}, off)

    return change(api, sources, how)


def _remove(api, data):
    sources = _tickers(api, data)
    named = {_which(s.settings, data).casefold() for s in sources if _try(s.settings, data)}
    if not named:
        _which(sources[0].settings, data)

    def how(settings):
        lines = [m for m in messages(settings) if m.casefold() not in named]
        return _with_off({**settings, "messages": "\n".join(lines)}, _off(settings))

    return change(api, sources, how)


def _set(api, data):
    value = data.get("messages")
    if isinstance(value, (list, tuple)):
        value = "\n".join(str(v) for v in value)
    if not isinstance(value, str):
        raise ApiError("bad_request", "messages must be the messages, one a line (or a list).")
    sources = _tickers(api, data)
    return change(api, sources, lambda s: _with_off({**s, "messages": value}, _off(s)))


def _get(api, data):
    return _answer(_tickers(api, data)[0])


_ONE = {"number": "?which message: 1 is the first", "text": "?or its words", "source": "?which News ticker "
        "(default: every one)"}
register_action("ticker.show", "Show a News ticker message again.", dict(_ONE), _turn(True))
register_action("ticker.hide", "Stop showing a News ticker message (it stays in Messages).", dict(_ONE), _turn(False))
register_action("ticker.toggle", "Show a News ticker message if it's off, hide it if it's on.", dict(_ONE),
                _turn(None))
register_action("ticker.add", "Add a message to the end of the News ticker.",
                {"text": "the message", "source": _ONE["source"]}, _add)
register_action("ticker.remove", "Take a message out of the News ticker.", dict(_ONE), _remove)
register_action("ticker.set", "Every News ticker message at once.",
                {"messages": "the messages, one a line (or a list)", "source": _ONE["source"]}, _set)
register_action("ticker.get", "Every News ticker message, its number and whether it's on.",
                {"source": "?which News ticker (default: the first)"}, _get)


def _menu(api, source, add):
    if source is None or source.kind != KIND or not _off(source.settings):
        return
    add("Show All Messages", lambda: change(api, [source], lambda s: {**s, "off": []}))


register_item_menu(_menu)
