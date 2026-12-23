"""Critter Memes: viewers caption a Village Critter (or one of your own pictures) in the SprigCast Twitch extension,
and once you say yes, their meme pops up on stream for a few seconds with their name.

Add Critter Memes (+ → Plugins → Critter Memes) to the blooms it should show on: it gets its own sprig filling the
canvas, on top, and stays see-through. Viewers open the extension on Twitch (the Memes tab), pick a picture, write a
top and a bottom line and send it for Chat Bot points (your "Leaves").

    Ask Me First       (on) each meme waits in Tools → Twitch Extension → Waiting for You until you say yes; no
                       gives its points back
    Costs              points each meme costs (300)
    Your Pictures      a folder of your own pictures viewers can caption too (named after their files)
    Critters           Village Critters to caption (on)
    Shows For          how long each meme stays (8 s); memes take turns
    Where              the middle, or a corner
    Blocked Words      words a caption can't have (links never can), beside the Chat Bot's Ignore List

Captions are checked twice: when sent, and again before they show. Nothing a viewer writes goes to the log.

A SprigCast store plugin: add it from Tools → Plugin store.
"""

from __future__ import annotations

import logging
import re
import threading
import time
from collections import deque
from pathlib import Path
from typing import Any

import numpy as np

from sprigcast.control.native import ApiError, register_action
from sprigcast.core import drawn, painted
from sprigcast.core.source import Source, register

log = logging.getLogger(__name__)

PLUGIN = {"id": "critter_memes", "name": "Critter Memes", "version": 71, "adds": "Source", "platforms": ("twitch",),
          "works_with": "The SprigCast Twitch extension",
          "about": "Viewers caption our critters or your own pictures in the Twitch extension; you say yes, it pops up on stream.",
          "new": "New: memes from the Twitch extension, with your OK first."}

KIND = "critter_memes"
W, H = 1920, 1080
CARD = 560  # the meme's picture, in canvas pixels
LINE_MOST = 60
PICTURE_TYPES = (".png", ".webp", ".jpg", ".jpeg")
CUSTOM_MOST = 24
CRITTERS_MOST = 40  # the extension lists this many critters at most (the zip carries every critter's picture)
POP_S = 0.35
WHERE = (("middle", "Middle"), ("top_left", "Top Left"), ("top_right", "Top Right"), ("bottom_left", "Bottom Left"),
         ("bottom_right", "Bottom Right"))
LINK = re.compile(r"https?:|www\.|\.(com|net|org|tv|gg|ly|io)\b", re.IGNORECASE)

_LOCK = threading.Lock()
QUEUE: deque = deque(maxlen=20)  # memes to show, in turn: {"id", "top", "bottom", "name"}
_NOW: dict[str, Any] = {}  # the meme on screen: {"meme", "at"}
_SETTINGS: dict[str, Any] = {}


def _n(settings: dict[str, Any], key: str, default: float, low: float, high: float) -> float:
    try:
        return min(high, max(low, float(settings.get(key, default))))
    except (TypeError, ValueError):
        return default


def critters() -> list[tuple[str, str]]:
    """[(id, name)] of the Village Critters to caption (their art ships with the extension)."""
    from sprigcast import community

    return [(f"c:{art}", name) for _num, name, art in community.village()[:CRITTERS_MOST]]


def custom_pictures(settings: dict[str, Any]) -> list[Path]:
    folder = str(settings.get("folder") or "").strip().strip('"')
    if not folder:
        return []
    try:
        found = sorted(p for p in Path(folder).iterdir() if p.suffix.lower() in PICTURE_TYPES and p.is_file())
    except OSError:
        return []
    return found[:CUSTOM_MOST]


def pictures(settings: dict[str, Any]) -> list[list]:
    """What viewers can caption: [id, name]."""
    s = {**CritterMemesSource.defaults, **settings}
    out = [[i, n] for i, n in critters()] if s.get("critters", True) else []
    out += [[f"my:{p.stem[:30]}", p.stem.replace("_", " ").replace("-", " ").title()[:30]] for p in custom_pictures(s)]
    return out


def menu(settings: dict[str, Any]) -> dict:
    """For the extension's Memes tab: {"cost", "ask", "pics": [[id, name]]}."""
    s = {**CritterMemesSource.defaults, **settings}
    return {"cost": int(_n(s, "cost", 300, 0, 10_000_000)), "ask": bool(s.get("ask_first", True)), "pics": pictures(s)}


def clean_line(text: str) -> str:
    return " ".join(str(text or "").split())[:LINE_MOST]


def blocked(text: str, settings: dict[str, Any]) -> bool:
    """A caption that can't show: a link, or one of Blocked Words (whole words, any case)."""
    if LINK.search(text):
        return True
    words = [w.strip().lower() for w in re.split(r"[,\n]", str(settings.get("blocked") or "")) if w.strip()]
    low = f" {re.sub(r'[^a-z0-9 ]+', ' ', text.lower())} "
    return any(f" {re.sub(r'[^a-z0-9 ]+', ' ', w).strip()} " in low for w in words if w)


def from_viewer(key: str, name: str, picture: str, top: str, bottom: str) -> str:
    """A meme from the Twitch extension (extension_acts, the UI thread): what to tell the viewer."""
    from sprigcast import viewer_requests

    settings = dict(_SETTINGS)
    if not settings:
        return "Critter Memes isn't on screen right now."
    top, bottom = clean_line(top), clean_line(bottom)
    if not (top or bottom):
        return "Write a caption first."
    if blocked(f"{top} {bottom}", settings):
        return "That caption can't be shown. Try other words (and no links)."
    choice = next((row for row in pictures(settings) if row[0] == picture), None)
    if choice is None:
        return "That picture isn't one you can caption right now."
    cost = int(_n(settings, "cost", 300, 0, 10_000_000))
    meme = {"id": picture, "top": top, "bottom": bottom, "name": str(name)[:40]}
    if settings.get("ask_first", True):
        _asked, told = viewer_requests.ask("meme", key, name, f"Meme: {choice[1]}", cost,
                                            **{k: v for k, v in meme.items() if k != "name"})
        return told
    why = viewer_requests.charge(key, cost)
    if why:
        return why
    show(meme)
    return "Your meme is in line to show!"


def show(meme: dict) -> None:
    """A meme takes its turn on stream (said yes to, or from Ask Me First being off)."""
    settings = dict(_SETTINGS)
    if settings and blocked(f"{meme.get('top', '')} {meme.get('bottom', '')}", settings):
        return  # Blocked Words changed since it was sent
    with _LOCK:
        QUEUE.append({k: str(meme.get(k) or "") for k in ("id", "top", "bottom", "name")})
    log.info("critter memes: a meme is in line to show")


def _approved(row: dict) -> None:
    show(row)


try:
    from sprigcast import viewer_requests as _requests

    _requests.on_approved("meme", _approved)
except Exception:  # noqa: BLE001 (tests without the app)
    pass


# The meme's picture: our critter (or yours), the two lines in big outlined letters, and who made it ------------


def _picture_of(picture: str, settings: dict[str, Any]):
    from PySide6.QtGui import QImage

    from sprigcast import community

    if picture.startswith("c:"):
        path = community.sample_art(picture[2:])
        return QImage(path) if path else None
    if picture.startswith("my:"):
        path = next((p for p in custom_pictures(settings) if p.stem[:30] == picture[3:]), None)
        return QImage(str(path)) if path else None
    return None


def paint_meme(meme: dict, settings: dict[str, Any], art=None):
    """The meme as one picture (CARD wide, a little taller for the name under it)."""
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QFont, QFontMetricsF, QImage, QPainter, QPainterPath, QPen

    w, h = CARD, CARD + 56
    image = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(0)
    p = QPainter(image)
    try:
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.setPen(QPen(QColor("#0b100d"), 4))
        p.setBrush(QColor("#151c19"))
        p.drawRoundedRect(QRectF(2, 2, w - 4, CARD - 4), 28, 28)
        art = art if art is not None else _picture_of(meme.get("id", ""), settings)
        if art is not None and not art.isNull():
            fit = art.scaled(int(CARD * 0.8), int(CARD * 0.8), Qt.AspectRatioMode.KeepAspectRatio,
                             Qt.TransformationMode.SmoothTransformation)
            p.drawImage(int((w - fit.width()) / 2), int((CARD - fit.height()) / 2), fit)

        def caption(text: str, top: bool) -> None:
            if not text:
                return
            size = 58.0
            font = QFont("Nunito")
            font.setWeight(QFont.Weight.Black)
            while size > 24:
                font.setPixelSize(int(size))
                if QFontMetricsF(font).horizontalAdvance(text.upper()) <= w - 40:
                    break
                size -= 2
            metrics = QFontMetricsF(font)
            words = text.upper()
            if metrics.horizontalAdvance(words) > w - 40:  # still long: two rows
                half = words.rfind(" ", 0, len(words) // 2 + 6)
                rows = [words[:half], words[half + 1:]] if half > 0 else [words]
            else:
                rows = [words]
            line_h = metrics.height()
            y0 = 22 + metrics.ascent() if top else CARD - 22 - metrics.descent() - line_h * (len(rows) - 1)
            for i, row in enumerate(rows):
                path = QPainterPath()
                path.addText((w - metrics.horizontalAdvance(row)) / 2, y0 + i * line_h, font, row)
                p.setPen(QPen(QColor("#0b100d"), 9, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                              Qt.PenJoinStyle.RoundJoin))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawPath(path)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor("#ffffff"))
                p.drawPath(path)

        caption(meme.get("top", ""), True)
        caption(meme.get("bottom", ""), False)
        if meme.get("name"):
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(21, 28, 25, 230))
            font = QFont("Nunito")
            font.setPixelSize(26)
            font.setWeight(QFont.Weight.Bold)
            p.setFont(font)
            label = f"by {meme['name']}"
            pw = QFontMetricsF(font).horizontalAdvance(label) + 40
            p.drawRoundedRect(QRectF((w - pw) / 2, CARD + 6, pw, 44), 22, 22)
            p.setPen(QColor("#8fd46b"))
            p.drawText(QRectF(0, CARD + 6, w, 44), Qt.AlignmentFlag.AlignCenter, label)
    finally:
        p.end()
    return image


SAMPLE = {"id": "c:moplet", "top": "When the stream", "bottom": "starts on time", "name": "Fern"}


def _spot(settings: dict[str, Any], w: float, h: float) -> tuple[float, float]:
    where = str(settings.get("where") or "middle")
    margin = 40
    x = {"top_left": margin, "bottom_left": margin, "top_right": W - w - margin, "bottom_right": W - w - margin}.get(
        where, (W - w) / 2)
    y = {"top_left": margin, "top_right": margin, "bottom_left": H - h - margin, "bottom_right": H - h - margin}.get(
        where, (H - h) / 2)
    return x, y


@register(KIND)
class CritterMemesSource(Source):
    label = "Critter Memes"
    defaults = {"ask_first": True, "cost": 300, "critters": True, "folder": "", "show_s": 8, "where": "middle",
                "size": 100, "blocked": "", "say_chat": True}
    ranges = {"cost": (0, 10_000_000, 50, ""), "show_s": (3, 60, 1, "s"), "size": (40, 200, 5, "%")}
    choices = {"where": WHERE}
    labels = {"ask_first": "Ask Me First", "cost": "Each Meme Costs", "critters": "Village Critters",
              "folder": "Your Pictures (a folder)", "show_s": "Each Shows For", "where": "Where", "size": "Size",
              "blocked": "Blocked Words (commas between)", "say_chat": "Say Each Meme In Chat"}
    cards = (("Memes", ("ask_first", "cost", "say_chat")), ("Pictures", ("critters", "folder")),
             ("On Screen", ("show_s", "where", "size")), ("Safety", ("blocked",)))
    steps = (("How Viewers Send Them", ("ask_first", "cost", "blocked", "say_chat")),
             ("What They Caption", ("critters", "folder")), ("On Screen", ("show_s", "where", "size")))
    sleeps = True
    own_sprig = (W, H)
    channel_order = painted.Frame.channel_order

    @classmethod
    def sample(cls, settings: dict[str, Any], detail: float = 1.0, simulation: str | None = None):
        from PySide6.QtCore import QRectF

        s = {**cls.defaults, **settings}
        image, p = painted.canvas(W, H, detail)
        meme = paint_meme(SAMPLE, s)
        scale = _n(s, "size", 100, 40, 200) / 100
        w, h = meme.width() * scale, meme.height() * scale
        x, y = _spot(s, w, h)
        p.drawImage(QRectF(x, y, w, h), meme)
        p.end()
        return image

    @classmethod
    def simulations(cls, settings: dict[str, Any]) -> list[tuple[str, str, str]]:
        return [("twitch:meme", "A Viewer's Meme", "twitch")]

    def simulate(self, simulation: str) -> bool:
        if simulation != "twitch:meme":
            return False
        with _LOCK:
            QUEUE.appendleft(dict(SAMPLE))
        return True

    def __init__(self, source_id: str, settings: dict[str, Any]):
        super().__init__(source_id, settings)
        self._made: tuple = ()  # (meme, its picture)
        self._empty_sent = False
        self._last_key = None
        self.status = "waiting for a meme"
        self._remember()

    def _remember(self) -> None:
        _SETTINGS.clear()
        _SETTINGS.update({**self.defaults, **self.settings})

    def update(self, settings: dict[str, Any]) -> None:
        super().update(settings)
        self._remember()
        self._made = ()

    @property
    def size(self) -> tuple[int, int]:
        return W, H


    def wake(self) -> None:
        self._remember()

    def video_frame(self) -> np.ndarray | drawn.Drawn | None:
        now = time.monotonic()
        stay = _n(self.settings, "show_s", 8, 3, 60)
        with _LOCK:
            if _NOW and now - _NOW["at"] >= stay + POP_S:
                _NOW.clear()
            if not _NOW and QUEUE:
                meme = QUEUE.popleft()
                _NOW.update(meme=meme, at=now)
                if self.settings.get("say_chat", True) and meme.get("name"):
                    from sprigcast import community

                    community.say(f"A meme from {meme['name']} is on screen!")
            showing = dict(_NOW)
        if not showing:
            self.status = "waiting for a meme"
            if self._empty_sent:
                return None
            self._empty_sent = True
            self._last_key = None
            return painted.clear_frame(W, H)
        meme, age = showing["meme"], now - showing["at"]
        if not self._made or self._made[0] is not meme:
            self._made = (meme, paint_meme(meme, self.settings))
        picture = self._made[1]
        # pops in, holds, shrinks away
        grow = min(1.0, age / POP_S)
        leave = max(0.0, min(1.0, (age - stay) / POP_S))
        pop = (0.6 + 0.4 * grow + 0.06 * (1 - abs(1 - 2 * grow))) * (1 - 0.4 * leave)
        opacity = min(1.0, grow * 2) * (1 - leave)
        key = (id(meme), round(pop, 3), round(opacity, 3))
        if key == self._last_key:
            return None
        self._last_key, self._empty_sent = key, False
        self.status = "showing a meme"
        scale = _n(self.settings, "size", 100, 40, 200) / 100
        w, h = picture.width() * scale, picture.height() * scale
        x, y = _spot(self.settings, w, h)
        d = drawn.Drawn(W, H)
        d.save()
        d.translate(x + w / 2, y + h / 2)
        d.opacity(opacity)
        d.image(f"meme:{id(meme)}", picture, -w * pop / 2, -h * pop / 2, w * pop, h * pop)
        d.restore()
        return d if drawn.wanted() else d.picture()


def _show(api, data):
    if not any(s.kind == KIND for s in api.col.sources):
        raise ApiError("not_found", "Add Critter Memes first (+ → Plugins → Critter Memes).")
    show({"id": str(data.get("picture") or "c:moplet"), "top": clean_line(data.get("top", "")),
          "bottom": clean_line(data.get("bottom", "")), "name": str(data.get("name") or "")[:40]})
    return {"queued": len(QUEUE)}


def _skip(api, data):
    with _LOCK:
        _NOW.clear()
    return {}


register_action("memes.show", "Show a meme with Critter Memes.",
                {"picture": "?c:<critter> or my:<your picture>", "top": "?top line", "bottom": "?bottom line",
                 "name": "?who made it"}, _show)
register_action("memes.skip", "Take the meme on screen off now.", {}, _skip)
