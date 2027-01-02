"""Doodle Patch: viewers draw a picture in the SprigCast Twitch extension (Play → Draw), and once you say yes it shows
on stream with their name (user 2026-12-24, after showing a drawing extension: "is this possible for a plugin as
well?", "yes and bits for sure if possible", "replace small corner bits with points and the rest bits").

Add Doodle Patch (+ → Plugins → Doodle Patch) to the blooms it should show on: it gets its own sprig filling the
canvas, on top, and stays see-through. Viewers pick how their drawing shows:

    Small Corner   10 seconds in a corner, for Chat Bot points (your "Leaves")
    Big Card       20 seconds, bigger, with a chime, for Bits
    Spotlight      30 seconds in the middle of the screen, with a chime, for Bits

Twitch's rules (Extensions guidelines 6.2.8 and 7.2): Bits pay for one of these showings, which SprigCast sets out,
never for the picture itself; and every picture a viewer sends waits for your yes (Tools → Twitch Extension → Waiting
for You), so there is no way to turn the asking off. A no gives points back; Bits can't be given back, so a Big Card
or Spotlight that isn't shown is saved in the viewer's Pouch as a turn to use on their next drawing.

    Small Corner Costs   points for a Small Corner (0: Small Corner is off)
    Big Card Price       Bits for a Big Card (one of the draw-<n> products in the extension's developer console)
    Spotlight Price      Bits for a Spotlight
    Each Viewer Waits    seconds between one viewer's Small Corners (60)
    Corner               which corner a Small Corner and a Big Card show in
    Chime                the chime for a Big Card and a Spotlight, and its volume

Drawings are kept in SprigCast's memory only, until they show or you say no, and never written to disk or the log.
The helper keeps each one only until SprigCast takes it (a few seconds; at most ten minutes). A drawing is made into
its card once, off the render thread, so on stream it costs what a picture does.

A SprigCast store plugin: add it from Tools → Plugin store.
"""

from __future__ import annotations

import base64
import itertools
import logging
import re
import threading
import time
from collections import deque
from typing import Any

import numpy as np

from sprigcast.control.native import register_action
from sprigcast.core import drawn, painted, previews
from sprigcast.core.source import Source, register

log = logging.getLogger(__name__)

PLUGIN = {"id": "doodle_patch", "name": "Doodle Patch", "version": 9, "adds": "Source",
          "platforms": ("twitch",),
          "works_with": "The SprigCast Twitch extension (Play › Draw)",
          "needs": ("The SprigCast Twitch extension, for viewers to draw",
                    "The Chat Bot with Points on, for Small Corner (optional)",
                    "Bits turned on for your channel, for Big Card and Spotlight (optional)"),
          "about": "Viewers draw a picture in the Twitch extension; you say yes, it shows on stream with their name.",
          "new": "A long line of waiting drawings takes far less memory. "
                 "Before: Each drawing size is one card with its switch and its price. "
                 "Before: they were six lines."}

KIND = "doodle_patch"
W, H = 1920, 1080
# style: (seconds on stream, name, card width in canvas pixels, a chime)
STYLES = {"corner": (10, "Small Corner", 500, False), "card": (20, "Big Card", 760, True),
          "spotlight": (30, "Spotlight", 1240, True)}
BITS_STYLES = ("card", "spotlight")  # (user 12-24) Small Corner is points only; the other two Bits only
# (user 2026-12-27, card "Pick from your set list") Bits only work for amounts with a draw-<n> product in the
# extension's console, which only SprigCast's owner can add: streamers pick from these, each one a product
BITS_AMOUNTS = (25, 50, 75, 100, 150, 200, 250, 300, 400, 500, 750, 1000, 1500, 2000, 2500, 5000)
BITS_PRICES = tuple((str(n), f"{n:,} Bits") for n in BITS_AMOUNTS)
CORNER_MOST = 1_000_000  # points, as the Chat Bot's numbers
CORNERS = (("bottom_right", "Bottom Right"), ("bottom_left", "Bottom Left"), ("top_right", "Top Right"),
           ("top_left", "Top Left"))
DRAWING_W, DRAWING_H = 480, 270  # the extension's pad, in its own pixels (16:9)
MOST_W, MOST_H, LEAST_PX = 1280, 720, 32
MOST_BYTES = 32 * 1024  # the helper's limit for one drawing (as a data URL)
DATA_URL = re.compile(r"^data:image/(webp|png);base64,([A-Za-z0-9+/]+={0,2})$")
PICS_MOST = 40  # drawings kept waiting for a yes at most (in memory only)
QUEUE_MOST = 20
READY_MOST = 2  # cards made ahead of their turn
POP_S = 0.35
SAVED = "draw:"  # a saved Big Card or Spotlight turn in the viewer's Pouch: draw:card, draw:spotlight

_LOCK = threading.Lock()
QUEUE: deque = deque()  # drawings to show, in turn
_NOW: dict[str, Any] = {}  # the drawing on screen: {"row", "at"}
_SETTINGS: dict[str, Any] = {}
_ON: set[str] = set()  # the Doodle Patch leaves loaded now
_LAST: dict[str, float] = {}  # viewer -> when their last Small Corner was sent (Each Viewer Waits)
_PICS: dict[str, bytes] = {}  # "d<n>" -> the drawing (packed, _small), until it shows or is said no to
_CHIMES: list[float] = [0.0]  # when the last one showed that has a sound (time.monotonic())
_HEARD: dict[Any, float] = {}  # where it's heard (Source.heard_on) -> the last of those given there
_NEXT = [1]


def _n(settings: dict[str, Any], key: str, default: float, low: float, high: float) -> float:
    try:
        return min(high, max(low, float(settings.get(key, default))))
    except (TypeError, ValueError):
        return default


def _all(settings: dict[str, Any]) -> dict[str, Any]:
    return {**DoodlePatchSource.defaults, **settings}


def price(settings: dict[str, Any], style: str) -> int:
    """What a style costs: points for a Small Corner, Bits for the others (0: that style is off). (user 2026-12-27
    "prices should be editable to add your own") each is typed in; its switch turns the style on and off. A Bits
    price is picked from BITS_AMOUNTS, each a draw-<n> product in the extension's console."""
    s = _all(settings)
    if not s.get(f"{style}_on", True):
        return 0
    # (before 2026-12-27 a style was off at price 0; that still reads as off)
    if style == "corner":
        return int(_n(s, "corner_cost", 2000, 0, CORNER_MOST))
    try:
        bits = int(str(s.get(f"{style}_bits", "0")).strip() or 0)
    except ValueError:
        return 0
    return bits if bits in BITS_AMOUNTS else 0


def extension_view(settings: dict[str, Any]) -> dict[str, Any]:
    """For the extension's Draw page (in the snapshot, a few bytes): {"corner": points, "card": Bits, "spotlight":
    Bits, "wait": s}; a style at 0 is off."""
    s = _all(settings)
    return {**{style: price(s, style) for style in STYLES}, "wait": int(_n(s, "wait_s", 60, 0, 600))}


def saved_item(style: str) -> str:
    return f"{SAVED}{style}"


def _keep(key: str, name: str, style: str) -> None:
    from sprigcast import acorn_extras

    acorn_extras.pouch_add(key, saved_item(style), 1, name)


def _ignored(name: str) -> bool:
    try:
        from sprigcast import ignored

        return ignored.is_ignored("twitch", name)
    except Exception:  # noqa: BLE001 (tests without the app's files)
        return False


def read_drawing(url: str):
    """A viewer's drawing (a data URL from the extension, checked again here) as a QImage on white, or None."""
    from PySide6.QtCore import QByteArray
    from PySide6.QtGui import QImage, QPainter

    got = DATA_URL.match(str(url or ""))
    if got is None or len(url) > MOST_BYTES:
        return None
    try:
        data = base64.b64decode(got.group(2), validate=True)
    except ValueError:
        return None
    image = QImage()
    if not image.loadFromData(QByteArray(data)) or image.isNull():
        return None
    if not (LEAST_PX <= image.width() <= MOST_W and LEAST_PX <= image.height() <= MOST_H):
        return None
    flat = QImage(image.size(), QImage.Format.Format_ARGB32_Premultiplied)
    flat.fill(0xFFFFFFFF)  # a see-through pad shows as paper, never as the stream behind it
    p = QPainter(flat)
    p.drawImage(0, 0, image)
    p.end()
    return flat


def _small(image) -> bytes:
    """A waiting drawing packed as a PNG: a few KB instead of half a MB (3.5 MB for the biggest one allowed), nothing
    lost. Up to 60 wait at once: in line, and for a yes."""
    from PySide6.QtCore import QBuffer, QIODevice

    out = QBuffer()
    out.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(out, "PNG")
    return bytes(out.data())


def _whole(packed: bytes):
    """A packed drawing as a QImage again."""
    from PySide6.QtGui import QImage

    return QImage.fromData(packed, "PNG").convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)


def blank(image) -> bool:
    """Nothing drawn: every pixel of a small copy is about the same."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage

    small = image.scaled(48, 27, Qt.AspectRatioMode.IgnoreAspectRatio,
                         Qt.TransformationMode.SmoothTransformation).convertToFormat(QImage.Format.Format_RGBA8888)
    pixels = np.frombuffer(bytes(small.constBits()), dtype=np.uint8).reshape(small.height(), small.bytesPerLine())
    pixels = pixels[:, : small.width() * 4].reshape(small.height(), small.width(), 4)[..., :3]
    return int(pixels.max()) - int(pixels.min()) < 12


# Viewers' drawings --------------------------------------------------------------------------------------------------


def from_viewer(key: str, name: str, style: str, picture: str, bits: int = 0, saved: bool = False,
                now: float | None = None) -> str:
    """A drawing from the Twitch extension (the UI thread): what to tell the viewer. bits: Twitch Bits for a Big Card
    or Spotlight (the helper checked the receipt); saved: a turn kept in the viewer's Pouch is used. Bits can't be
    given back, so a paid drawing that can't go on is kept as a turn for next time."""
    from sprigcast import acorn_extras, viewer_requests

    style = style if style in STYLES else ""
    paid_style = style if style in BITS_STYLES else "card"

    def refuse(why: str) -> str:
        if bits > 0:
            _keep(key, name, paid_style)
            return f"Thanks for the {bits} Bits! {why} Your turn is saved for your next drawing."
        return f"{why} Your saved turn is still yours." if saved else why

    if not style:
        return refuse("Pick how your drawing shows first.")
    if saved and (style not in BITS_STYLES or not acorn_extras.pouch(key).get(saved_item(style))):
        return "You don't have a saved turn for that."
    settings = dict(_SETTINGS)
    if not settings or not _ON:
        return refuse("Doodle Patch isn't on screen right now.")
    if style == "corner" and bits > 0:
        return refuse("A Small Corner is for points.")
    if style in BITS_STYLES and bits <= 0 and not saved:
        return f"A {STYLES[style][1]} is for Bits."
    if not price(settings, style) and bits <= 0 and not saved:
        return f"The streamer turned {STYLES[style][1]} off."
    if _ignored(name):
        return refuse("Drawings can't be sent from this account.")
    now = time.monotonic() if now is None else now
    if style == "corner":
        left = _n(settings, "wait_s", 60, 0, 600) - (now - _LAST.get(key, -1e9))
        if left > 0:
            return f"You can send another Small Corner in {int(left) + 1} s."
    image = read_drawing(picture)
    if image is None:
        return refuse("That drawing couldn't be read. Try again.")
    if blank(image):
        return refuse("Draw something first.")
    packed = _small(image)
    with _LOCK:
        if len(QUEUE) >= QUEUE_MOST and style == "corner":
            return "Lots of drawings are in line already. Try again in a minute."
        pic = f"d{_NEXT[0]}"
        _NEXT[0] += 1
        _PICS[pic] = packed
        while len(_PICS) > PICS_MOST:
            _PICS.pop(next(iter(_PICS)))
    if saved and not acorn_extras.pouch_take(key, saved_item(style)):
        _drop(pic)
        return "You don't have a saved turn for that."
    paid = bits > 0 or saved
    cost = 0 if paid else price(settings, style)
    what = f"Drawing: {STYLES[style][1]}" + (f" ({bits} Bits)" if bits > 0 else " (saved turn)" if saved else "")
    more = {"pic": pic, "style": style, **({"paid": True, "bits": int(bits)} if paid else {})}
    asked, told = viewer_requests.ask("drawing", key, name, what, cost, "twitch", **more)
    if not asked:
        _drop(pic)
        if saved:
            _keep(key, name, style)
        return refuse(told) if bits > 0 else told
    if style == "corner":
        _LAST[key] = now
    return told


def _drop(pic: str) -> None:
    with _LOCK:
        _PICS.pop(pic, None)


def show(row: dict) -> bool:
    """A drawing said yes to takes its turn on stream. False: it can't (Doodle Patch isn't on, or its picture is gone,
    as after SprigCast was closed), so its points go back (and a paid one is saved, in _approved)."""
    settings = dict(_SETTINGS)
    with _LOCK:
        image = _PICS.pop(str(row.get("pic") or ""), None)
    if not _ON or not settings or image is None:
        return False
    style = str(row.get("style") or "corner")
    style = style if style in STYLES else "corner"
    shown = {"style": style, "name": str(row.get("name") or "")[:40], "bits": int(row.get("bits") or 0),
             "image": image, "card": None, "made_up": previews.on()}
    with _LOCK:
        QUEUE.append(shown)
    _make_next()
    log.info("doodle patch: a drawing is in line to show")
    return True


def _make_next() -> None:
    """The cards of the next few drawings in line: ready before their turn, never made on the render thread. The rest
    wait as the small drawings they came as: a made card takes about 2 MB, and a whole line of them was kept."""
    from sprigcast.core import workers

    with _LOCK:
        due = [row for row in list(QUEUE)[:READY_MOST] if not row.get("making")]
        for row in due:
            row["making"] = True
    for row in due:
        workers.picture(_make_for, row, name="doodle patch")


def _make_for(row: dict) -> None:
    try:
        card = make(_whole(row["image"]), row["name"], row["style"], row["bits"])
    except Exception:  # noqa: BLE001 (it's dropped, not the stream)
        log.warning("doodle patch: a drawing's card couldn't be made", exc_info=True)
        card = None
    row["image"] = None  # (the card holds it now)
    row["card"] = card if card is not None else False


def _approved(row: dict) -> bool:
    try:
        shown = show(row)
    except Exception:  # noqa: BLE001 (viewer_requests logs it; a paid turn still has to be kept)
        shown = False
    if not shown and row.get("paid"):
        _keep(str(row.get("key") or ""), str(row.get("name") or ""), str(row.get("style") or "card"))
    return shown


def _declined(row: dict) -> None:
    _drop(str(row.get("pic") or ""))  # a no throws the drawing away
    if row.get("paid"):
        _keep(str(row.get("key") or ""), str(row.get("name") or ""), str(row.get("style") or "card"))


try:
    from sprigcast import viewer_requests as _requests

    _requests.on_approved("drawing", _approved)
    _requests.on_declined("drawing", _declined)
except Exception:  # noqa: BLE001 (tests without the app)
    pass


def preview(row: dict, w: int = 160):
    """A waiting drawing, small, for its Yes and No (the UI thread: a small picture scaled once)."""
    from PySide6.QtCore import Qt

    with _LOCK:
        image = _PICS.get(str(row.get("pic") or ""))
    if image is None:
        return None
    return _whole(image).scaledToWidth(w, Qt.TransformationMode.SmoothTransformation)


def picture_of(row: dict):
    """A waiting drawing at its own size (View Big), or None when it's gone."""
    with _LOCK:
        packed = _PICS.get(str(row.get("pic") or ""))
    return None if packed is None else _whole(packed)


def showing() -> bool:
    with _LOCK:
        return bool(_NOW)


def take_down() -> bool:
    """Take Drawing Down: the drawing on screen goes now (the next one in line follows)."""
    with _LOCK:
        had = bool(_NOW)
        _NOW.clear()
    return had


# The card: the drawing on paper, the name under it, the Bits used (for a Big Card or Spotlight) ------------------

PANE, EDGE, INK, BITS = "#1a2520", "#43554b", "#e9f0eb", "#8b4dff"
NAME_H = 64
BAR_H = 6  # how long it stays: a thin bar along the card's bottom (video_frame draws it)


def _font(size: float, weight=None):
    from PySide6.QtGui import QFont

    font = QFont("Nunito")
    font.setWeight(weight if weight is not None else QFont.Weight.Black)
    font.setPixelSize(int(size))
    return font


def _rows(text: str, font, most_w: float) -> list[str]:
    """`text` in one row, or two when it's too wide (a long name is never cut short)."""
    from PySide6.QtGui import QFontMetricsF

    metrics = QFontMetricsF(font)
    if metrics.horizontalAdvance(text) <= most_w:
        return [text]
    words, rows, row = text.split(" "), [], ""
    for word in words:
        trial = f"{row} {word}".strip()
        if metrics.horizontalAdvance(trial) <= most_w or not row:
            row = trial
        else:
            rows.append(row)
            row = word
    rows.append(row)
    out = []
    for r in rows:  # a single word wider than the row (a 25-letter name): broken where it must
        while metrics.horizontalAdvance(r) > most_w and len(r) > 1:
            cut = len(r)
            while cut > 1 and metrics.horizontalAdvance(r[:cut]) > most_w:
                cut -= 1
            out.append(r[:cut])
            r = r[cut:]
        out.append(r)
    return out[:3]


def make(image, name: str, style: str, bits: int = 0):
    """The drawing's card as one picture (its width from the style). Off the render thread."""
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QFontMetricsF, QImage, QPainter, QPainterPath, QPen

    _s, _label, w, _chime = STYLES.get(style, STYLES["corner"])
    pad = max(10, w // 50)
    inner = w - 2 * pad
    art_h = inner * DRAWING_H / DRAWING_W
    scale = max(1.0, w / 760)  # (a Small Corner's words stay as big as a Big Card's: read on a phone too)
    font = _font(26 * scale)
    chip_font = _font(19 * scale)
    chip = f"◆ {bits}" if bits > 0 else ""
    chip_w = QFontMetricsF(chip_font).horizontalAdvance(chip) + 24 * scale if chip else 0
    words = f"{name} drew this" if name else "A viewer drew this"
    rows = _rows(words, font, inner - chip_w - 46 * scale)
    line_h = QFontMetricsF(font).height()
    text_h = max(NAME_H * scale, line_h * len(rows) + 20 * scale)
    h = int(pad + art_h + text_h + pad + BAR_H + 4)  # the time bar runs along the bottom, under the words
    card = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
    card.fill(0)
    p = QPainter(card)
    try:
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.setPen(QPen(QColor(EDGE), max(2.0, 3 * scale)))
        p.setBrush(QColor(PANE))
        p.drawRoundedRect(QRectF(1.5, 1.5, w - 3, h - 3), 18 * scale, 18 * scale)
        paper = QRectF(pad, pad, inner, art_h)
        clip = QPainterPath()
        clip.addRoundedRect(paper, 10 * scale, 10 * scale)
        p.save()
        p.setClipPath(clip)
        p.fillRect(paper, QColor("#ffffff"))
        fit = image.scaled(int(inner), int(art_h), Qt.AspectRatioMode.KeepAspectRatio,
                           Qt.TransformationMode.SmoothTransformation)
        p.drawImage(int(paper.center().x() - fit.width() / 2), int(paper.center().y() - fit.height() / 2), fit)
        p.restore()
        top = pad + art_h + 10 * scale
        p.setFont(font)
        p.setPen(QColor(INK))
        p.drawText(QRectF(pad, top, 36 * scale, line_h), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, "✎")
        for i, row in enumerate(rows):
            p.drawText(QRectF(pad + 40 * scale, top + i * line_h, inner - chip_w - 46 * scale, line_h),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, row)
        if chip:
            box = QRectF(w - pad - chip_w, top + (line_h - 32 * scale) / 2, chip_w, 32 * scale)
            p.setPen(QPen(QColor("#5c16c5"), 1.5))
            p.setBrush(QColor(BITS))
            p.drawRoundedRect(box, box.height() / 2, box.height() / 2)
            p.setFont(chip_font)
            p.setPen(QColor("#ffffff"))
            p.drawText(box, Qt.AlignmentFlag.AlignCenter, chip)
    finally:
        p.end()
    return card


def spot(settings: dict[str, Any], style: str, w: float, h: float) -> tuple[float, float]:
    if style == "spotlight":
        return (W - w) / 2, (H - h) / 2
    where = str(settings.get("corner") or "bottom_right")
    margin = 40
    x = margin if where.endswith("left") else W - w - margin
    y = margin if where.startswith("top") else H - h - margin
    return x, y


SAMPLE_NAME = "MossyMarshmallow"


def sample_drawing():
    """A small doodle for the Preview and Simulate (drawn here, no picture file)."""
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen

    image = QImage(DRAWING_W, DRAWING_H, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(0xFFFFFFFF)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)

    def stroke(colour: str, width: float, *points) -> None:
        path = QPainterPath(QPointF(*points[0]))
        for a, b in zip(points[1::2], points[2::2]):
            path.quadTo(QPointF(*a), QPointF(*b))
        p.setPen(QPen(QColor(colour), width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(path)

    stroke("#7a4b24", 10, (12, 40), (240, 28), (468, 38))  # a branch
    stroke("#8a6a4a", 13, (178, 44), (172, 100), (192, 140))
    stroke("#8a6a4a", 13, (292, 44), (304, 100), (282, 140))
    p.setPen(QPen(QColor("#6b4e33"), 7))
    p.setBrush(QColor("#c9a27a"))
    p.drawEllipse(QPointF(238, 160), 68, 64)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#f1dcc0"))
    p.drawEllipse(QPointF(238, 170), 46, 38)
    stroke("#3b2a1c", 12, (200, 158), (212, 146), (224, 160))
    stroke("#3b2a1c", 12, (252, 160), (264, 146), (276, 158))
    stroke("#3b2a1c", 5, (222, 186), (238, 198), (254, 186))
    stroke("#e8467c", 8, (360, 110), (360, 140), (360, 170))
    stroke("#3473e0", 8, (390, 170), (400, 110), (420, 170))
    p.end()
    return image


def look_at(age: float, stay: float) -> tuple[float, float, float]:
    """(size, opacity, share of its time left) of a card shown `age` seconds ago that stays `stay`."""
    grow = min(1.0, age / POP_S)
    leave = max(0.0, min(1.0, (age - stay) / POP_S))
    pop = (0.7 + 0.3 * grow + 0.05 * (1 - abs(1 - 2 * grow))) * (1 - 0.3 * leave)
    return pop, min(1.0, grow * 2) * (1 - leave), max(0.0, 1 - age / stay)


def place(card, key: str, settings: dict[str, Any], style: str, age: float, stay: float, bits: int = 0) -> drawn.Drawn:
    """The card where it lands on stream, `age` seconds after it came in, its time bar running down."""
    pop, opacity, left = look_at(age, stay)
    w, h = card.width(), card.height()
    x, y = spot(settings, style, w, h)
    d = drawn.Drawn(W, H)
    d.save()
    d.translate(x + w / 2, y + h / 2)
    d.scale(pop, pop)
    d.opacity(opacity)
    d.image(key, card, -w / 2, -h / 2, w, h)
    pad = max(10, w // 50)
    bar = (139, 77, 255, 255) if bits else (79, 216, 143, 255)
    d.fill((11, 15, 13, 255), -w / 2 + pad, h / 2 - pad - BAR_H, w - 2 * pad, BAR_H)  # how long it stays
    d.fill(bar, -w / 2 + pad, h / 2 - pad - BAR_H, (w - 2 * pad) * left, BAR_H)
    d.restore()
    return d


FILM_S = 5.0  # a Test in the settings pop-up: long enough to see it come in, its time run down, and go


class Film:
    """A Test played in the settings pop-up's own Preview (Dew, build 15: "A Small Corner" looked as if it did
    nothing, as every pick showed the same Big Card): the picked card at its own size, where it lands on stream, its
    time running down. Nothing is on a bloom, in line or said in chat."""

    steady = True  # the whole screen, always: where a Small Corner sits can be seen

    def __init__(self, style: str, settings: dict[str, Any]):
        self.style, self.settings, self.seconds = style, settings, FILM_S
        self.bits = price(settings, style) if style in BITS_STYLES else 0
        self.card = make(sample_drawing(), SAMPLE_NAME, style, self.bits)

    def picture(self, t: float, detail: float = 0.25):  # about as many pixels as the Preview has
        d = place(self.card, "film", self.settings, self.style, max(0.0, t),
                  self.seconds - POP_S, self.bits)
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QColor, QPainter, QPen

        image = d.paint().scaled(round(W * detail), round(H * detail), Qt.AspectRatioMode.IgnoreAspectRatio,
                                 Qt.TransformationMode.SmoothTransformation)
        p = QPainter(image)  # (Petal) a thin line round the canvas: the Preview's box isn't its shape
        p.setPen(QPen(QColor(EDGE), 2))
        p.drawRect(1, 1, image.width() - 2, image.height() - 2)
        p.end()
        return image

    def sound(self) -> np.ndarray | None:
        if not STYLES[self.style][3] or not self.settings.get("sound", True):
            return None
        return np.clip(chime() * (_n(self.settings, "sound_level", 100, 0, 200) / 100), -1.0, 1.0).astype(np.float32)


@register(KIND)
class DoodlePatchSource(Source):
    label = "Doodle Patch"
    defaults = {"corner_on": True, "corner_cost": 2000, "card_on": True, "card_bits": "250", "spotlight_on": True,
                "spotlight_bits": "500", "wait_s": 60, "corner": "bottom_right", "say_chat": True, "sound": True,
                "sound_level": 100}
    # (user 2026-12-27 "these sliders are not necessary they can type them in manually", "prices should be editable
    # to add your own ... having off makes no sense") every number is typed in its box; a switch turns a style off
    typed = {"corner_cost": (1, CORNER_MOST, 50), "wait_s": (0, 600, 5), "sound_level": (0, 200, 5)}
    units = {"corner_cost": "points", "wait_s": "s", "sound_level": "%"}
    choices = {"corner": CORNERS, "card_bits": BITS_PRICES, "spotlight_bits": BITS_PRICES}
    labels = {"corner_on": "Viewers Can Send It", "corner_cost": "Price", "card_on": "Viewers Can Send It",
              "card_bits": "Price", "spotlight_on": "Viewers Can Send It", "spotlight_bits": "Price",
              "wait_s": "Small Corner Wait Per Viewer", "corner": "Small Corner Spot",
              "say_chat": "Say Each Drawing in Chat", "sound": "Big Card and Spotlight Chime",
              "sound_level": "Chime Volume"}
    cards = (("Prices", ("corner_on", "corner_cost", "card_on", "card_bits", "spotlight_on", "spotlight_bits")),
             ("On Stream", ("corner", "wait_s", "say_chat")),
             ("Sounds", ("sound", "sound_level")))
    # (user 2026-12-27, the shared plugin pop-up; Petal's rules) Quick Start is what a new streamer needs: Doodle
    # Patch has no chat places or command (viewers draw in the Twitch extension), so it's the three prices. Then
    # where and how a drawing shows, and its chime. Nothing is counted, so no Leaderboard; drawings aren't kept, so
    # no Back Up or Clear Data.
    # (Petal 2026-12-27) a two-row Sounds step is too small for a step: it's On Stream's second panel
    step_tabs = {"Quick Start": "Start", "On Stream": "Stream"}
    steps = (("Quick Start", ("corner_on", "corner_cost", "card_on", "card_bits", "spotlight_on", "spotlight_bits")),
             ("On Stream", ("corner", "wait_s", "say_chat", "sound", "sound_level")))
    # (Petal 12-31) a card for each size: its switch and its price
    step_bars = {"corner_on": "Small Corner", "card_on": "Big Card", "spotlight_on": "Spotlight",
                 "corner": "Drawings", "sound": "Sounds"}  # On Stream's two panels
    shows_when = {"sound_level": ("sound", (True,)), "corner_cost": ("corner_on", (True,)),
                  "card_bits": ("card_on", (True,)), "spotlight_bits": ("spotlight_on", (True,))}
    sleeps = True
    own_sprig = (W, H)
    channel_order = painted.Frame.channel_order

    @classmethod
    def sample(cls, settings: dict[str, Any], detail: float = 1.0, simulation: str | None = None):
        from PySide6.QtCore import QRectF

        s = {**cls.defaults, **settings}
        image, p = painted.canvas(W, H, detail)
        card = make(sample_drawing(), SAMPLE_NAME, "card", price(s, "card"))
        x, y = spot(s, "card", card.width(), card.height())
        p.drawImage(QRectF(x, y, card.width(), card.height()), card)
        p.end()
        return image

    @classmethod
    def simulations(cls, settings: dict[str, Any]) -> list[tuple[str, str, str]]:
        return [("twitch:corner", "A Small Corner", "twitch"), ("twitch:card", "A Big Card", "twitch"),
                ("twitch:spotlight", "A Spotlight", "twitch")]

    @classmethod
    def film(cls, settings: dict[str, Any], simulation: str) -> Film | None:
        style = simulation.partition(":")[2]
        return Film(style, {**cls.defaults, **settings}) if style in STYLES else None

    def simulate(self, simulation: str) -> bool:
        style = simulation.partition(":")[2]
        if style not in STYLES:
            return False
        packed = _small(sample_drawing())
        with _LOCK:
            pic = f"d{_NEXT[0]}"
            _NEXT[0] += 1
            _PICS[pic] = packed
        with previews.quiet():
            return show({"pic": pic, "style": style, "name": SAMPLE_NAME,
                         "bits": price(self.settings, style) if style in BITS_STYLES else 0})

    def __init__(self, source_id: str, settings: dict[str, Any]):
        super().__init__(source_id, settings)
        self._empty_sent = False
        self._last_key = None
        self._playing: list[list] = []
        self._quiet = None
        self.status = "waiting for a drawing"
        _ON.add(source_id)
        self._remember()

    @property
    def size(self) -> tuple[int, int]:
        return W, H

    def _remember(self) -> None:
        _SETTINGS.clear()
        _SETTINGS.update({**self.defaults, **self.settings})

    def update(self, settings: dict[str, Any]) -> None:
        super().update(settings)
        self._remember()

    def wake(self) -> None:
        self._remember()

    def stop(self) -> None:
        _ON.discard(self.id)
        if not _ON:
            with _LOCK:
                QUEUE.clear()
                _NOW.clear()

    def video_frame(self) -> np.ndarray | drawn.Drawn | None:
        now = time.monotonic()
        with _LOCK:
            if _NOW and now - _NOW["at"] >= STYLES[_NOW["row"]["style"]][0] + POP_S:
                _NOW.clear()
            while not _NOW and QUEUE and QUEUE[0].get("card") is not None:  # the next one, once it's made
                row = QUEUE.popleft()
                if row["card"] is False:
                    continue  # it couldn't be made
                _NOW.update(row=row, at=now)
                if STYLES[row["style"]][3]:
                    _CHIMES[0] = now
                self._started(row)
            showing_now = dict(_NOW)
            more = any(not row.get("making") for row in itertools.islice(QUEUE, READY_MOST))
        if more:
            _make_next()
        if not showing_now:
            self.status = "waiting for a drawing"
            if self._empty_sent:
                return None
            self._empty_sent = True
            self._last_key = None
            return painted.clear_frame(W, H)
        row, age = showing_now["row"], now - showing_now["at"]
        stay = STYLES[row["style"]][0]
        card = row["card"]
        pop, opacity, left = look_at(age, stay)
        key = (id(row), round(pop, 3), round(opacity, 3), round(left, 2))  # the time bar moves in 1% steps
        if key == self._last_key:
            return None
        self._last_key, self._empty_sent = key, False
        self.status = "showing a drawing"
        d = place(card, f"doodle:{id(row)}", self.settings, row["style"], age, stay, row["bits"])
        return d if drawn.wanted() else d.picture()

    def _started(self, row: dict) -> None:
        if self.settings.get("say_chat", True) and not row.get("made_up"):  # a Preview's never reaches the real chat
            from sprigcast import community

            community.tell(("twitch",), f"{row['name']}'s drawing is on screen!" if row.get("name") else "A viewer's drawing is on screen!",
                           "a drawing's line")

    # Sound (mixer thread): a soft two-note chime as a Big Card or Spotlight shows ---------------------------------

    def read_block(self, count: int) -> np.ndarray:
        shown, where = _CHIMES[0], self.heard_on
        # One that's silent (muted, off air, asleep) takes no sound: another one may be heard. Once for each place it's
        # heard, and never late
        if shown and _HEARD.get(where) != shown and not self.asleep and where != () and self.settings.get("sound", True):
            _HEARD[where] = shown
            if time.monotonic() - shown < 1.0:
                self._playing.append([chime(), 0])
        if not self._playing:
            if self._quiet is None or len(self._quiet) != count:
                self._quiet = np.zeros((count, 2), dtype=np.float32)
            return self._quiet
        block = np.zeros((count, 2), dtype=np.float32)
        for playing in self._playing:
            sound, at = playing
            part = sound[at:at + count]
            block[:len(part)] += part
            playing[1] = at + count
        self._playing = [p for p in self._playing if p[1] < len(p[0])][-3:]
        level = _n(self.settings, "sound_level", 100, 0, 200) / 100
        return np.clip(block * level, -1.0, 1.0).astype(np.float32)


_SFX: list = []


def chime() -> np.ndarray:
    if not _SFX:
        from sprigcast.sources.audio import SAMPLE_RATE

        t = np.arange(int(SAMPLE_RATE * 0.9), dtype=np.float32) / SAMPLE_RATE
        first = np.sin(2 * np.pi * 784 * t) * np.exp(-t * 6)
        second = np.sin(2 * np.pi * 1175 * (t - 0.14)) * np.exp(-np.maximum(t - 0.14, 0) * 5) * (t > 0.14)
        mono = ((first + second) * 0.32).astype(np.float32)
        _SFX.append(np.stack([mono, mono], axis=1))
    return _SFX[0]


def _skip(api, data):
    return {"taken_down": take_down()}


register_action("doodles.take_down", "Take the viewer's drawing on screen off now (Doodle Patch).", {}, _skip)
