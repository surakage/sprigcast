"""Ending Cards: the end of your stream told as one story on screen (user 2026-12-08, mockup 175).

When Break & End Guard ends the stream (its timer, or switching to the Ending bloom by hand), these cards play in
order over a dimmed stream: Wrapping Up, the Ad Break with its countdown, Next Stop (the raid pop-up: who, their
picture, their game and the raid countdown), Raid Sent, then See You Soon. Put Ending Cards in your Ending bloom (it
gets its own sprig filling the canvas, on top); it shows nothing until an ending starts.

    Dim the Stream      darkens what's behind the card so the words read easily (on)
    Words               each step's big and small words; {name}, {game} and {viewers} fill in on Next Stop

Light: a card is drawn once per step (and once a second while a countdown shows); nothing is drawn while no ending
runs. It listens to Break & End Guard through community.on_ending, never by importing it.

A SprigCast store plugin: add it from Tools → Plugin store.
"""

from __future__ import annotations

import logging
import re
import threading
import time
import urllib.request
import weakref
from typing import Any

import numpy as np

from sprigcast import community
from sprigcast.core import cards, moments, painted, showing
from sprigcast.core.source import Source, register

log = logging.getLogger(__name__)

PLUGIN = {"id": "ending_cards", "name": "Ending Cards", "version": 76, "adds": "Source",
          "platforms": ("twitch",),
          "works_with": "Break & End Guard's ending (ad, raid, offline)",
          "needs": ("The internet, to fetch the profile pictures",),
          "about": "Wrapping Up, the ad countdown, a Next Stop raid pop-up and See You Soon, in order, as you end.",
          "new": "Test names each moment as its step does. "
                 "Before: Each moment has its own step, and long words show whole. "
                 "Before: the small words were in one list under More."}

KIND = "ending_cards"
W, H = 1920, 1080
TALL_W, TALL_H = 1080, 1920
LEAF, GOLD, VIOLET = "#4fd88f", "#f4cc63", "#a970ff"
PICTURE_HOSTS = ("static-cdn.jtvnw.net",)
_LEAVES: weakref.WeakValueDictionary = weakref.WeakValueDictionary()

# What the ending is doing now (from community.on_ending): step, when it began (time.monotonic()), its length, and
# on "raid" who it goes to. "stopped" or None: no ending.
NOW: dict[str, Any] = {"step": None, "since": 0.0, "seconds": 0.0}
PICTURES: dict[str, Any] = {}  # picture URL -> QImage (None while it's fetched or if it failed)
_lock = threading.Lock()


def _heard(data: dict) -> None:
    """community.on_ending: may come from a helper thread, so it only swaps the shared dict."""
    step = str(data.get("step") or "")
    globals()["NOW"] = {**{k: v for k, v in data.items() if k != "step"}, "step": step or None,
                        "since": time.monotonic(), "seconds": float(data.get("seconds") or 0.0)}
    url = str(data.get("picture") or "")
    if url:
        _fetch(url)


def _fetch(url: str) -> None:
    from urllib.parse import urlsplit

    parts = urlsplit(url)
    if parts.scheme != "https" or (parts.hostname or "").lower() not in PICTURE_HOSTS:
        return
    with _lock:
        if url in PICTURES:
            return
        PICTURES[url] = None

    def run() -> None:
        try:
            from PySide6.QtGui import QImage

            with urllib.request.urlopen(url, timeout=10) as reply:  # noqa: S310 (Twitch's picture host only)
                image = QImage.fromData(reply.read(3_000_000))
            PICTURES[url] = image if not image.isNull() else None
        except Exception as exc:  # noqa: BLE001 (no picture: the card shows a play mark)
            log.debug("ending cards: picture not fetched: %s", exc)

    threading.Thread(target=run, name="ending-picture", daemon=True).start()


on_ending = getattr(community, "on_ending", None)
if on_ending is not None:  # (Break & End Guard says each step; an older SprigCast without it shows nothing)
    on_ending(_heard)

DEFAULT_WORDS = {
    "start_big": "Thanks for hanging out!", "start_small": "A short ad, then we raid together",
    "ad_big": "Stick around", "ad_small": "We raid right after the ad",
    "wait_big": "Finding our next stop", "wait_small": "Hang on, the raid is coming",
    "raid_small": "playing {game} · {viewers} viewers",
    "sent_big": "Off we go to {name}!", "sent_small": "Say hi from the garden",
    "offline_big": "Thanks for watching", "offline_small": "Follow so you don't miss the next one",
}


def _clock(seconds: float) -> str:
    seconds = max(0, int(round(seconds)))
    return f"{seconds // 60}:{seconds % 60:02d}"


def _filled(words: str, fill: dict[str, str]) -> str:
    """`words` with {name}, {game} and {viewers} filled in. Anything else in braces stays as typed: str.format stopped
    the card on a {user} or a lone { (Dew, 0.7)."""
    return re.sub(r"\{(\w+)\}", lambda m: fill.get(m[1], m[0]), str(words))


def shown(now: dict[str, Any], clock: float, words: dict[str, Any]) -> dict[str, Any] | None:
    """What the card says now: {kind, eyebrow, pill, big, small, accent, left, share, picture} or None (nothing)."""
    step = now.get("step")
    if step in (None, "stopped"):
        return None
    w = {**DEFAULT_WORDS, **{k: v for k, v in words.items() if k in DEFAULT_WORDS and str(v or "").strip()}}
    gone = clock - float(now.get("since") or 0.0)
    length = float(now.get("seconds") or 0.0)
    left = float(max(0, int(length - gone + 0.999))) if length else 0.0  # whole seconds: one new card a second
    if step == "start":
        return {"kind": "plain", "eyebrow": "THAT'S A WRAP", "pill": "ENDING", "big": w["start_big"],
                "small": w["start_small"], "accent": LEAF}
    if step in ("ad", "wait"):
        ring = step == "ad" and length > 0
        return {"kind": "ring" if ring else "plain", "eyebrow": "AD BREAK" if step == "ad" else "ENDING",
                "pill": "ENDING", "big": w[f"{step}_big"], "small": w[f"{step}_small"],
                "accent": GOLD if step == "ad" else LEAF, "left": _clock(left),
                "share": (left / length) if length else 0.0}
    if step == "raid":
        fill = {"name": str(now.get("raid") or "your raid"), "game": str(now.get("game") or "something fun"),
                "viewers": str(now.get("viewers") if now.get("viewers") not in (None, "") else "a few")}
        if length and left <= 0:  # Twitch's countdown ran out: the raid has gone
            return {"kind": "plain", "eyebrow": "RAID SENT", "pill": "ENDING", "accent": VIOLET,
                    "big": _filled(w["sent_big"], fill), "small": _filled(w["sent_small"], fill)}
        return {"kind": "raid", "eyebrow": "NEXT STOP", "pill": f"RAID IN {_clock(left)}" if length else "RAID",
                "big": fill["name"], "small": _filled(w["raid_small"], fill), "accent": VIOLET,
                "share": 1.0 - (left / length) if length else 0.0, "picture": str(now.get("picture") or "")}
    if step == "offline":
        return {"kind": "plain", "eyebrow": "SEE YOU SOON", "pill": "OFFLINE", "big": w["offline_big"],
                "small": w["offline_small"], "accent": LEAF}
    return None


def paint(card: dict[str, Any], size: tuple[int, int], dim: bool, detail: float = 1.0):
    """The whole canvas: the stream dimmed and the card in the middle (the 173 card look: top line + state pill)."""
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainterPath, QPen, QPolygonF

    width, height = size
    image, p = painted.canvas(width, height, detail)
    try:
        if dim:
            p.fillRect(QRectF(0, 0, width, height), QColor(10, 14, 12, 150))
        accent = QColor(card["accent"])
        raid = card["kind"] == "raid"
        card_w = min(width * 0.88, 1000 if raid else 900)
        pad = 44
        face = 150 if raid else 0
        ring = 150 if card["kind"] == "ring" else 0
        text_x = pad + max(face, ring) + (36 if face or ring else 0)
        room = card_w - text_x - pad

        def font(px: float, weight, text: str = "", least: float = 0.0) -> QFont:
            f = QFont(cards.FAMILIES)
            f.setWeight(weight)
            f.setPixelSize(round(px))
            while text and f.pixelSize() > max(12, least) and QFontMetricsF(f).horizontalAdvance(text) > room:
                f.setPixelSize(f.pixelSize() - 1)
            return f

        eyebrow = font(24, QFont.Weight.Black)
        eyebrow.setLetterSpacing(QFont.SpacingType.PercentageSpacing, 114)
        big = font(64, QFont.Weight.Black, card["big"], 40)
        small = font(32, QFont.Weight.ExtraBold, card["small"], 22)
        flags = Qt.TextFlag.TextWordWrap | Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop
        bm, sm = QFontMetricsF(big), QFontMetricsF(small)
        big_h = bm.boundingRect(QRectF(0, 0, room, 1000), int(flags), card["big"]).height()
        small_h = sm.boundingRect(QRectF(0, 0, room, 1000), int(flags), card["small"]).height()
        head_h = 56
        body_h = big_h + 8 + small_h + (34 if raid else 0)
        card_h = pad + head_h + 22 + max(body_h, face or ring) + pad
        x, y = (width - card_w) / 2, (height - card_h) / 2
        p.setPen(QPen(QColor(accent.red(), accent.green(), accent.blue(), 115), 2))
        p.setBrush(QColor(18, 26, 22, 242))
        p.drawRoundedRect(QRectF(x, y, card_w, card_h), 40, 40)
        # the head row: top line on the left, the state pill on the right, a hairline under them
        p.setFont(eyebrow)
        p.setPen(accent)
        p.drawText(QRectF(x + pad, y + pad, card_w - 2 * pad, head_h - 16), Qt.AlignmentFlag.AlignLeft |
                   Qt.AlignmentFlag.AlignVCenter, card["eyebrow"])
        pill_font = font(22, QFont.Weight.Black)
        pill_font.setLetterSpacing(QFont.SpacingType.PercentageSpacing, 110)
        pw = QFontMetricsF(pill_font).horizontalAdvance(card["pill"]) + 40
        pill = QRectF(x + card_w - pad - pw, y + pad + 2, pw, head_h - 20)
        p.setPen(QPen(accent, 2))
        p.setBrush(QColor(accent.red(), accent.green(), accent.blue(), 40))
        p.drawRoundedRect(pill, pill.height() / 2, pill.height() / 2)
        p.setFont(pill_font)
        p.drawText(pill, Qt.AlignmentFlag.AlignCenter, card["pill"])
        p.setPen(QPen(QColor(255, 255, 255, 26), 2))
        p.drawLine(QPointF(x + pad, y + pad + head_h), QPointF(x + card_w - pad, y + pad + head_h))
        top = y + pad + head_h + 22
        body_top = top + (max(face, ring) - body_h) / 2 if body_h < max(face, ring) else top
        if ring:  # the ad's countdown
            box = QRectF(x + pad, top, ring, ring)
            p.setPen(QPen(QColor(255, 255, 255, 26), 14))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(box.adjusted(7, 7, -7, -7))
            p.setPen(QPen(accent, 14, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawArc(box.adjusted(7, 7, -7, -7), 90 * 16, -round(360 * 16 * card.get("share", 0.0)))
            p.setPen(QColor("#f2f7f3"))
            p.setFont(font(40, QFont.Weight.Black))
            p.drawText(box, Qt.AlignmentFlag.AlignCenter, card.get("left", ""))
        if face:  # the raid target's picture (or a play mark) in a violet ring
            box = QRectF(x + pad, top + (max(body_h, face) - face) / 2, face, face)
            path = QPainterPath()
            path.addEllipse(box)
            picture = PICTURES.get(card.get("picture") or "")
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#1d2b24"))
            p.drawEllipse(box)
            if picture is not None:
                p.save()
                p.setClipPath(path)
                p.drawImage(box, picture)
                p.restore()
            else:
                c = box.center()
                p.setBrush(accent)
                p.drawPolygon(QPolygonF([QPointF(c.x() - 18, c.y() - 26), QPointF(c.x() - 18, c.y() + 26),
                                         QPointF(c.x() + 28, c.y())]))
            p.setPen(QPen(accent, 6))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(box.adjusted(3, 3, -3, -3))
        tx = x + text_x
        p.setFont(big)
        p.setPen(QColor("#f2f7f3"))
        p.drawText(QRectF(tx, body_top, room, big_h + 4), flags, card["big"])
        p.setFont(small)
        p.setPen(QColor("#bfd8cb"))
        p.drawText(QRectF(tx, body_top + big_h + 8, room, small_h + 4), flags, card["small"])
        if raid:  # how far Twitch's raid countdown has gone
            bar = QRectF(tx, body_top + big_h + 8 + small_h + 18, room, 14)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 255, 255, 20))
            p.drawRoundedRect(bar, 7, 7)
            done = QRectF(bar.x(), bar.y(), max(14.0, bar.width() * max(0.0, min(1.0, card.get("share", 0.0)))), 14)
            p.setBrush(accent)
            p.drawRoundedRect(done, 7, 7)
    finally:
        p.end()
    return image


def _snug(image, dim: bool, margin: int = 48):
    """(user 2026-12-24 "yes" to Ending Cards small Preview) the pop-up's Preview shows the card big: the whole
    canvas left it a small card in a big dim field. Cut to the card with a border of the dimmed stream round it
    (or none when Dim the Stream is off), so the Preview column fills with the card itself."""
    from PySide6.QtCore import QRect
    from PySide6.QtGui import QColor, QImage, QPainter

    if image is None or image.isNull():
        return image
    rgba = image.convertToFormat(QImage.Format.Format_RGBA8888_Premultiplied)
    w, h = rgba.width(), rgba.height()
    alpha = np.frombuffer(rgba.constBits(), np.uint8, count=rgba.bytesPerLine() * h) \
        .reshape(h, rgba.bytesPerLine() // 4, 4)[:, :w, 3]
    rows, cols = np.flatnonzero(alpha.any(axis=1)), np.flatnonzero(alpha.any(axis=0))
    if not len(rows) or not len(cols):
        return image
    edge = margin if dim else 0
    box = QRect(int(cols[0]), int(rows[0]), int(cols[-1] - cols[0] + 1), int(rows[-1] - rows[0] + 1))
    box = box.adjusted(-edge, -edge, edge, edge).intersected(QRect(0, 0, w, h))
    out = QImage(box.size(), QImage.Format.Format_RGBA8888_Premultiplied)
    out.fill(QColor(10, 14, 12, 150) if dim else QColor(0, 0, 0, 0))
    p = QPainter(out)
    try:
        p.drawImage(0, 0, rgba, box.x(), box.y(), box.width(), box.height())
    finally:
        p.end()
    return out


@register(KIND)
class EndingCardsSource(Source):
    label = "Ending Cards"
    defaults = {"dim": True, **DEFAULT_WORDS}
    cards = (
        ("Look", ("dim",)),
        ("Wrapping Up", ("start_big", "start_small")),
        ("Ad Break", ("ad_big", "ad_small", "wait_big", "wait_small")),
        ("Next Stop", ("raid_small", "sent_big", "sent_small")),
        ("See You Soon", ("offline_big", "offline_small")),
    )
    # (user 2026-12-22, Petal's step pages) one step per card, in the order they play
    # (user 2026-12-27 "Looks good" on Petal's plugins11) Quick Start holds what you set first; the rest is under More
    # (Petal 12-31) a step for each moment, in the order they play
    steps = (("Quick Start", ("dim", "start_big", "start_small")),
             ("Ad Break", ("ad_big", "ad_small", "wait_big", "wait_small")),
             ("Next Stop", ("raid_small", "sent_big", "sent_small")),
             ("See You Soon", ("offline_big", "offline_small")))
    tab_samples = {"Quick Start": "start", "Ad Break": "ad", "Next Stop": "raid", "See You Soon": "offline"}
    step_bars = {"dim": "Every Card", "start_big": "Wrapping Up", "wait_big": "After the Ad", "sent_big": "Raid Sent"}
    long_text = short_text = tuple(DEFAULT_WORDS)  # one line across the card, so the words show whole
    labels = {"dim": "Dim the Stream", "raid_small": "Under the Name",
              **{k: "Words" if k.endswith("_big") else "Small Words" for k in DEFAULT_WORDS if k != "raid_small"}}
    sleeps = True
    keeps_picture = True
    sharp = True
    own_sprig = (W, H)
    tall_twin = (TALL_W, TALL_H)
    channel_order = painted.Frame.channel_order

    @classmethod
    def sample(cls, settings: dict[str, Any], detail: float = 1.0):
        """The Next Stop card mid-countdown (the pop-up's Preview)."""
        now = {"step": "raid", "since": 0.0, "seconds": 90.0, "raid": community.SAMPLE_NAMES[4],
               "game": "Cozy Grove", "viewers": 128, "picture": ""}
        image = paint(shown(now, 30.0, {**cls.defaults, **settings}), (W, H), False, detail)
        return _snug(image, bool(settings.get("dim", True)))

    def __init__(self, source_id: str, settings: dict[str, Any]):
        super().__init__(source_id, settings)
        self._frame = painted.Frame()
        self._card = painted.Aside(self._frame)
        self._show = showing.Showing(owner=self.id)
        self._hidden = True
        self.status = "waits for an ending"
        _LEAVES[source_id] = self

    @property
    def follows(self) -> str:
        return str(self.settings.get("follows") or "")

    @property
    def _look(self) -> dict[str, Any]:
        leader = _LEAVES.get(self.follows) if self.follows else None
        return leader.settings if leader is not None else self.settings

    @property
    def size(self) -> tuple[int, int]:
        return (TALL_W, TALL_H) if self.follows else (W, H)

    def update(self, settings: dict[str, Any]) -> None:
        super().update(settings)
        self._card.forget()

    def sleep(self) -> None:
        self._frame.release()

    def video_frame(self) -> np.ndarray | None:
        look, clock = self._look, time.monotonic()
        card = shown(NOW, clock, look)
        if card is None and showing.editing(self.id):  # in Build: the card shows, so you can place and check it
            card = shown({"step": "raid", "since": clock - 30, "seconds": 90.0, "raid": "Your Raid",
                          "game": "Their Game", "viewers": 42}, clock, look)
        self._show.step(card is not None)
        if card is None and self._show.hidden:
            self.status = "waits for an ending"
            if self._hidden:
                return None
            self._hidden = True
            self._card.drop()
            self._frame.release()
            return painted.clear_frame(*self.size)
        self._hidden = False
        self.status = "ok"
        frame = None
        if card is not None:
            picture_ready = PICTURES.get(card.get("picture") or "") is not None
            key = (tuple(sorted((k, str(v)) for k, v in card.items())), picture_ready, bool(look.get("dim", True)),
                   self.size, self.detail)
            frame = self._card.picture(key, paint, card, self.size, bool(look.get("dim", True)), self.detail)
        return self._show.out(frame)


# Right-click > Preview (user 2026-12-22): this plugin's own moments ---------------------------------------------

PREVIEWS = (("start", "Wrapping Up"), ("ad", "Ad Break"), ("raid", "Next Stop"), ("sent", "Raid Sent"),
            ("offline", "See You Soon"))


def _moment(settings, moment, gone, detail, size):
    seconds = {"ad": 60.0, "raid": 90.0, "sent": 1.0}.get(moment, 0.0)
    now = {"step": "raid" if moment == "sent" else moment, "since": 0.0, "seconds": seconds,
           "raid": community.SAMPLE_NAMES[4], "game": "Cozy Grove", "viewers": 128, "picture": ""}
    clock = 5.0 if moment == "sent" else float(gone)
    return paint(shown(now, clock, settings), size or (W, H), bool(settings.get("dim", True)), detail)


moments.add(EndingCardsSource, PREVIEWS, _moment)
