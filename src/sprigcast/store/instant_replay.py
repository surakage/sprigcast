"""Instant Replay: play the last few seconds back on stream, with a leafy wipe in and out.

Add Instant Replay (+ → Plugins → Instant Replay): it gets a sprig of its own, filling the canvas, on
top of your bloom. In its settings pick what it replays:
- Replay: one sprig or source, for example your game capture or Elgato capture.
- In the corner (optional): a second one shown small in a corner over it, like your camera.

While its bloom is on air it keeps the last Seconds of just that, encoded on the graphics card like
the clips buffer. Press its hotkey (Tools → Hotkeys → Plugins), right-click it, or trigger it from
an app or Stream Deck ({"do": "replay.play"}): a glass REPLAY card drops in over your dimmed stream (or
the Leaf Wipe, a Quick Flash, or nothing: Comes In With), and the replay plays with a glass bar showing
the speed, its length and how far it has played, at normal speed or in slow motion. The bar and cards
follow the plugin's Look (Style). When it ends it fades back to your stream. Apps hear replay.started and
replay.ended.

Save This Replay (right-click, its hotkey, or {"do": "replay.save"}) keeps the replay that just played
(or, with none, the last Seconds) as a file in the recordings folder's Clips; Save Every Replay does it
by itself. On a vertical canvas it shows through a vertical twin of its own (made when it's added): Vertical
picks whether that records the vertical canvas (Its Own, one more encoder while both shapes are on air) or
shows the same replay fitted. More Angles plays up to two more picks (a camera) after the first, each one
more graphics-card encoder while on air (left out on a PC with none). Chat can ask for it too (!replay by
default, mods unless you pick otherwise), with a Cooldown that only chat waits for.

Light by design: nothing is kept while the replay's bloom is off air or its eye is off, only what you
picked is encoded (720p unless you pick Sharp), and the replay is played from a temporary file that's
deleted a little after it ends (kept two minutes so Save This Replay can keep it).

A SprigCast store plugin: add it from Tools → Plugin store.
"""

from __future__ import annotations

import functools
import logging
import math
import re
import tempfile
import threading
import time
from collections import deque
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np

from sprigcast.core import moments
from sprigcast.core.source import Source, register
from sprigcast.core.lang import tr

log = logging.getLogger(__name__)

PLUGIN = {"id": "instant_replay", "name": "Instant Replay", "version": 74, "adds": "Source",
          "works_with": "Any game, camera or screen in SprigCast",
          "needs": ("More Angles: a graphics-card encoder",),
          "about": "Play the last few seconds of your game (and camera) back on stream, with a replay wipe.",
          "new": "The settings under More are in cards by what they do. "
                 "Before: they were one long list."}

KIND = "instant_replay"
W, H = 1920, 1080  # the replay's box on the canvas (its pictures are 720p or 1080p, scaled to fit)
SIZES = {"light": (1280, 720), "sharp": (1920, 1080)}
TALL_W, TALL_H = 1080, 1920  # the vertical twin's box (its pictures are 720x1280 or 1080x1920)
KEEP_LAST_S = 120.0  # a played replay's file is kept this long after it ends, for Save This Replay
ANGLE_KEYS = ("angle_2", "angle_3")
VERTICALS = (("fit", "Fit (Free)"), ("own", "Own Picture (One More Encoder)"))
CHAT_WHO = (("mods", "Mods"), ("vips", "VIPs and mods"), ("subs", "Subs, VIPs and mods"), ("everyone", "Everyone"))
BITRATES = {"light": 5000, "sharp": 9000}  # kbps: replays are often slowed down, so a little extra
IN_S, OUT_S = 0.9, 0.8  # the wipe in and out
COVER_AT = 0.5  # how far into a wipe the screen is fully covered
HOLD = 0.16  # the share of a wipe the screen stays covered (REPLAY shows then)
BADGE_IN_S = 0.35
AHEAD = 5  # pictures decoded ahead
TAP_NAME = "replay-{id}"
AUDIO_KINDS = {"audio_input", "audio_output", "app_audio"}
SPEEDS = (("1", "Normal"), ("0.75", "Slower"), ("0.5", "Slow motion"), ("0.25", "Very slow"))
CORNERS = (("bottom_right", "Bottom right"), ("bottom_left", "Bottom left"), ("top_right", "Top right"),
           ("top_left", "Top left"))

# Night Canopy: deep greens, the leaf accent and cream text. Pink stays for Live and Recording only.
DEEP = (14, 19, 17)  # theme.BG
CANOPY = (21, 28, 25)  # theme.PANEL
MOSS = (29, 52, 40)  # theme.SELECT_BG
LEAF = (79, 216, 143)  # theme.ACCENT
LEAF_DARK = (47, 140, 92)
LEAF_LIGHT = (165, 211, 106)
CREAM = (242, 247, 243)  # theme.TEXT_BRIGHT
MUTED = (139, 154, 146)
NIGHT = {"deep": DEEP, "canopy": CANOPY, "moss": MOSS, "leaf": LEAF, "light": LEAF_LIGHT, "dark": LEAF_DARK,
         "text": CREAM, "muted": MUTED}

# (user 2026-12-09 "overhaul instant replay", picked Glass Drop) how a replay comes in and goes out
INTROS = (("glass", "Glass Drop"), ("leaf", "Leaf Wipe"), ("flash", "Quick Flash"), ("none", "None"))
BADGES = (("bottom", "Bottom"), ("top_left", "Top left"), ("top_right", "Top right"), ("off", "Off"))
GLASS_IN_S, GLASS_OUT_S = 0.9, 0.5  # Glass Drop: the card drops in, holds, the replay starts under it
FLASH_S = 0.36  # Quick Flash: the Look's colour flashes up and down; the picture changes at its peak
DIM = 0.43  # how dark the stream gets under the Glass Drop card


def _smooth(x: float) -> float:
    x = min(1.0, max(0.0, x))
    return x * x * (3 - 2 * x)


def _out_cubic(x: float) -> float:
    x = min(1.0, max(0.0, x))
    return 1 - (1 - x) ** 3


def band_lead(k: float, w: float, slant: float) -> float:
    """Where the big band's leading edge is (at the bottom of the picture) k of the way through a wipe.

    It comes in fast and slows as it covers the screen, stays while covered (HOLD), then speeds away."""
    span = w + 2 * slant  # the band's width: exactly covers the screen at the cover point
    covered = w + slant
    start, end = -slant, w + span + slant
    a, b = COVER_AT - HOLD / 2, COVER_AT + HOLD / 2
    if k <= a:
        return start + (covered - start) * _smooth(k / a)
    if k <= b:
        return covered
    x = (k - b) / (1 - b)
    return covered + (end - covered) * x * x


def covered(k: float) -> bool:
    """Is the screen fully covered at k? (The picture underneath changes then.)"""
    return COVER_AT - HOLD / 2 <= k <= COVER_AT + HOLD / 2


def title_alpha(k: float) -> float:
    a, b = COVER_AT - HOLD / 2, COVER_AT + HOLD / 2
    if k < a - 0.12 or k > b + 0.1:
        return 0.0
    if k < a:
        return _smooth((k - (a - 0.12)) / 0.12)
    if k <= b:
        return 1.0
    return 1 - _smooth((k - b) / 0.1)


# The art ---------------------------------------------------------------------------------------------

_CACHE: dict[tuple, Any] = {}


def _qcolor(rgb, alpha: float = 1.0):
    from PySide6.QtGui import QColor

    return QColor(rgb[0], rgb[1], rgb[2], max(0, min(255, round(255 * alpha))))


def _font(px: float, weight: int = 700, spacing: float = 0.0):
    from PySide6.QtGui import QFont

    font = QFont()
    from sprigcast.core import system_fonts

    font.setFamilies(system_fonts.sans())  # each system's own
    font.setPixelSize(max(6, round(px)))
    font.setWeight(QFont.Weight(weight))
    if spacing:
        font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, spacing)
    return font


def _band(p, lead: float, width: float, slant: float, h: float, colour) -> None:
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QPolygonF

    p.setPen(_no_pen())
    p.setBrush(colour)
    p.drawPolygon(QPolygonF([QPointF(lead - width + slant, -2), QPointF(lead + slant, -2),
                             QPointF(lead, h + 2), QPointF(lead - width, h + 2)]))


def _no_pen():
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QPen

    return QPen(Qt.PenStyle.NoPen)


def _leaf(p, x: float, y: float, length: float, angle: float, colour, vein) -> None:
    """A pointed leaf, its stem at x, y, pointing along angle (degrees)."""
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QPainterPath, QPen

    p.save()
    p.translate(x, y)
    p.rotate(angle)
    w = length * 0.38
    path = QPainterPath(QPointF(0, 0))
    path.cubicTo(QPointF(length * 0.3, -w), QPointF(length * 0.75, -w * 0.8), QPointF(length, 0))
    path.cubicTo(QPointF(length * 0.75, w * 0.8), QPointF(length * 0.3, w), QPointF(0, 0))
    p.setPen(_no_pen())
    p.setBrush(colour)
    p.drawPath(path)
    pen = QPen(vein)
    pen.setWidthF(max(1.0, length * 0.035))
    p.setPen(pen)
    p.drawLine(QPointF(length * 0.06, 0), QPointF(length * 0.82, 0))
    p.restore()


def paint_wipe(p, w: int, h: int, k: float, leaving: bool = False, slow: bool = False,
               palette: dict | None = None) -> None:
    """The canopy wipe k of the way through (0..1): a leaf-green line, a moss band and the deep canopy
    band sweep across, with leaves on its edge. REPLAY shows while it covers the screen on the way in;
    leaving: mirrored, right to left, without the title. slow: SLOW MOTION under it. palette: the Look's
    colours (wipe_palette), None for Night Canopy's own."""
    if k <= 0 or k >= 1:
        return
    c = palette or NIGHT
    DEEP, CANOPY, MOSS, LEAF, LEAF_LIGHT, LEAF_DARK = (c["deep"], c["canopy"], c["moss"], c["leaf"],  # noqa: N806
                                                       c["light"], c["dark"])
    p.save()
    if leaving:
        p.translate(w, 0)
        p.scale(-1, 1)
    slant = 0.32 * h
    lead = band_lead(k, w, slant)
    big = w + 2 * slant
    # Back to front: the lighter bands run ahead of the deep one.
    _band(p, lead + 0.16 * w, 0.2 * w, slant, h, _qcolor(MOSS, 0.92))
    _band(p, lead + 0.215 * w, 0.022 * w, slant, h, _qcolor(LEAF))
    _band(p, lead, big, slant, h, _qcolor(DEEP))
    _band(p, lead + 0.004 * w, 0.03 * w, slant, h, _qcolor(CANOPY))  # a soft lit edge on the deep band
    _band(p, lead - big + 0.026 * w, 0.02 * w, slant, h, _qcolor(MOSS))  # and a trailing one as it leaves
    _band(p, lead - big + 0.008 * w, 0.006 * w, slant, h, _qcolor(LEAF, 0.85))
    # Leaves along the deep band's edge, swaying a little as it moves.
    sway = math.sin(k * math.pi * 3) * 8
    for share, size, angle, colour in ((0.12, 0.13, -28, LEAF), (0.36, 0.1, 18, LEAF_LIGHT),
                                       (0.62, 0.14, -12, LEAF_DARK), (0.88, 0.11, 24, LEAF)):
        y = share * h
        x = lead + slant * (1 - share) + 0.012 * w  # on the slanted edge
        _leaf(p, x, y, size * h, angle + sway, _qcolor(colour), _qcolor(DEEP, 0.55))
    p.restore()
    alpha = 0.0 if leaving else title_alpha(k)
    if alpha > 0:
        card = title_card(w, h, slow, palette)
        from PySide6.QtCore import QRectF

        grow = 0.94 + 0.06 * _smooth(alpha)
        cw, ch = card.width() * grow, card.height() * grow
        p.save()
        p.setOpacity(alpha)
        p.drawImage(QRectF((w - cw) / 2, (h - ch) / 2, cw, ch), card, QRectF(0, 0, card.width(), card.height()))
        p.restore()


def _rewind(p, x: float, y: float, size: float, colour) -> None:
    """Two chevrons pointing back (◀◀), size tall, x, y their top-left."""
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QPolygonF

    p.setPen(_no_pen())
    p.setBrush(colour)
    tri = size * 0.62
    for i in range(2):
        left = x + i * tri * 0.78
        p.drawPolygon(QPolygonF([QPointF(left + tri, y), QPointF(left + tri, y + size), QPointF(left, y + size / 2)]))


def title_card(w: int, h: int, slow: bool = False, palette: dict | None = None):
    """REPLAY with rewind chevrons and a leaf underline (SLOW MOTION under it when slowed), shown while the
    wipe covers the screen (cached)."""
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QFontMetricsF, QImage, QPainter, QPen

    c = palette or NIGHT
    LEAF, DEEP, CREAM, MUTED = c["leaf"], c["deep"], c["text"], c["muted"]  # noqa: N806
    key = ("title", w, h, slow, tuple(sorted(c.items())))
    image = _CACHE.get(key)
    if image is not None:
        return image
    text_px = 0.13 * h
    font = _font(text_px, 800, text_px * 0.16)
    metrics = QFontMetricsF(font)
    text_w = metrics.horizontalAdvance("REPLAY")
    icon = text_px * 0.72
    gap = text_px * 0.35
    cw = int(icon * 1.3 + gap + text_w + text_px * 0.4)
    ch = int(text_px * (2.25 if slow else 1.75))
    image = QImage(cw, ch, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    base = text_px * 1.05
    _rewind(p, 0, base - icon * 0.92, icon, _qcolor(LEAF))
    p.setFont(font)
    p.setPen(_qcolor(CREAM))
    p.drawText(QPointF(icon * 1.3 + gap, base), tr("REPLAY"))
    pen = QPen(_qcolor(LEAF))
    pen.setWidthF(max(2.0, text_px * 0.05))
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    p.setPen(pen)
    line_y = base + text_px * 0.3
    p.drawLine(QPointF(icon * 1.3 + gap + text_px * 0.04, line_y), QPointF(cw - text_px * 0.75, line_y))
    _leaf(p, cw - text_px * 0.72, line_y, text_px * 0.48, -24, _qcolor(LEAF), _qcolor(DEEP, 0.5))
    if slow:
        p.setFont(_font(text_px * 0.24, 700, text_px * 0.09))
        p.setPen(_qcolor(MUTED))
        p.drawText(QPointF(icon * 1.3 + gap + text_px * 0.04, line_y + text_px * 0.48), tr("SLOW MOTION"))
    p.end()
    _CACHE[key] = image
    return image


def image_array(image) -> np.ndarray:
    """A premultiplied ARGB32 QImage as an H x W x 4 array (B, G, R, A), a copy of its own."""
    w, h = image.width(), image.height()
    rows = np.frombuffer(image.constBits(), dtype=np.uint8).reshape(h, image.bytesPerLine())[:, : w * 4]
    return rows.reshape(h, w, 4).copy()


def blend(frame: np.ndarray, over: np.ndarray, x: int, y: int) -> None:
    """Draw a premultiplied picture onto a frame (opaque or see-through) at x, y (cut to fit). In place, NumPy only:
    no QPainter on the frames of a playing replay (it holds Python's lock; see core/painted.py)."""
    fh, fw = frame.shape[:2]
    oh, ow = over.shape[:2]
    x0, y0, x1, y1 = max(0, x), max(0, y), min(fw, x + ow), min(fh, y + oh)
    if x1 <= x0 or y1 <= y0:
        return
    part = over[y0 - y:y1 - y, x0 - x:x1 - x]
    region = frame[y0:y1, x0:x1]
    keep = 255 - part[..., 3:4].astype(np.uint16)
    region[...] = (part + (region.astype(np.uint16) * keep + 127) // 255).astype(np.uint8)


def wrap(frame: np.ndarray):
    """A QImage over a B, G, R, A frame (premultiplied), to paint on in place. Keep the frame alive."""
    from PySide6.QtGui import QImage

    h, w = frame.shape[:2]
    return QImage(frame.data, w, h, w * 4, QImage.Format.Format_ARGB32_Premultiplied)


def wipe_frame(base: np.ndarray | None, size: tuple[int, int], k: float, leaving: bool,
               slow: bool = False, palette: dict | None = None) -> np.ndarray:
    """One frame of a wipe: the canopy over base (a copy of it), or over nothing (see-through)."""
    from PySide6.QtGui import QPainter

    w, h = size
    frame = np.zeros((h, w, 4), dtype=np.uint8) if base is None else base.copy()
    image = wrap(frame)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    paint_wipe(p, w, h, k, leaving, slow, palette)
    p.end()
    del image
    return frame


# The Look (user 2026-12-09: the replay follows the plugin Looks, like every other overlay) ----------------


def _rgba(text: str) -> tuple[int, int, int, float]:
    from sprigcast.core import style

    c = style.qcolor(text)
    return c.red(), c.green(), c.blue(), c.alphaF()


def _mix(a, b, t: float) -> tuple[int, int, int]:
    return tuple(round(x + (y - x) * t) for x, y in zip(a[:3], b[:3]))


def look_of(settings: dict[str, Any]):
    from sprigcast.core import cards, style

    return style.resolve(settings, cards.LOOK_BASE)  # its own bar and wipe: not the cards' seasonal look


def glass_colours(look) -> dict:
    """What the glass bar and card are drawn with: the Look's gradient, edge, words and accent."""
    top, bottom = (look.gradient[0], look.gradient[1]) if look.gradient else (look.card, look.card)
    return {"top": top, "bottom": bottom, "edge": look.border_color or look.accent, "text": look.text,
            "accent": look.accent, "small": look.eyebrow or look.accent, "label": look.label or look.text,
            "square": getattr(look, "corners", "round") == "square", "font": look.font or ""}


def wipe_palette(look) -> dict | None:
    """The Leaf Wipe in the Look's colours; None keeps Night Canopy's own (its leaves were drawn for it)."""
    g = glass_colours(look)
    if g["accent"].lower().startswith("#4fd88f") and g["top"].lower().startswith("#2a5a40"):
        return None
    deep = _rgba(g["bottom"])[:3]
    moss = _rgba(g["top"])[:3]
    if sum(deep) > 600:  # a light Look (Clean): the bands stay dark enough to hide the cut
        deep, moss = _mix(deep, (20, 24, 22), 0.85), _mix(moss, (40, 48, 44), 0.7)
    leaf = _rgba(g["accent"])[:3]
    text = _rgba(g["text"])[:3]
    if sum(text) < 300:
        text = CREAM
    return {"deep": deep, "canopy": _mix(deep, (255, 255, 255), 0.06), "moss": moss, "leaf": leaf,
            "light": _mix(leaf, (255, 255, 255), 0.35), "dark": _mix(leaf, (0, 0, 0), 0.35), "text": text,
            "muted": _rgba(g["small"])[:3]}


def _glass_path(rect, radius: float, square: bool):
    from PySide6.QtGui import QPainterPath

    path = QPainterPath()
    if square:
        path.addRect(rect)
    else:
        path.addRoundedRect(rect, radius, radius)
    return path


def _paint_glass(p, rect, radius: float, colours: dict) -> None:
    """A glass card: soft shadow, the Look's gradient, a thin edge."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QColor, QLinearGradient, QPen
    from sprigcast.core import style

    path = _glass_path(rect, radius, colours["square"])
    p.setPen(Qt.PenStyle.NoPen)
    for dy, a in ((rect.height() * 0.07, 40), (rect.height() * 0.035, 50)):
        p.setBrush(QColor(0, 0, 0, a))
        p.drawPath(path.translated(0, dy))
    fill = QLinearGradient(rect.topLeft(), rect.bottomLeft())
    fill.setColorAt(0.0, style.qcolor(colours["top"]))
    fill.setColorAt(1.0, style.qcolor(colours["bottom"]))
    p.setBrush(fill)
    p.drawPath(path)
    pen = QPen(style.qcolor(colours["edge"]))
    pen.setWidthF(max(1.0, rect.height() * 0.018))
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPath(path)


def _glass_font(colours: dict, px: float, weight: int, spacing: float = 0.0):
    font = _font(px, weight, spacing)
    if colours.get("font"):
        font.setFamilies([colours["font"], *font.families()])
    return font


def _disc(p, rect, colours: dict) -> None:
    from sprigcast.core import style

    p.setPen(_no_pen())
    p.setBrush(style.qcolor(colours["accent"]))
    p.drawEllipse(rect)
    chevron = _rgba(colours["bottom"])[:3]
    if sum(chevron) > 600:  # a light Look: white chevrons read better on its accent
        chevron = (255, 255, 255)
    s = rect.height()
    _rewind(p, rect.x() + s * 0.2, rect.y() + s * 0.28, s * 0.44, _qcolor(chevron))


def _time_text(seconds: float) -> str:
    whole = max(0, round(seconds))
    return f"{whole // 60}:{whole % 60:02d}"


BAR_TRACK = (16, 16, 6)  # at 720 tall: the progress track's side margin, bottom margin, height


def bar_image(h: int, speed: float, seconds: float, colours: dict):
    """The glass bar while a replay plays: ◀◀ REPLAY, SLOW MOTION · 0.5× (or INSTANT REPLAY), its length, and
    an empty progress track that bar_progress fills in. Drawn once per replay (h: the picture's height)."""
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QFontMetricsF, QImage, QPainter
    from sprigcast.core import style

    u = h / 720
    bw, bh = round(520 * u), round(84 * u)
    pad = round(10 * u)  # room for the shadow
    image = QImage(bw + 2 * pad, bh + 2 * pad, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    r = QRectF(pad, pad, bw, bh)
    _paint_glass(p, r, 18 * u, colours)
    _disc(p, QRectF(r.x() + 16 * u, r.y() + 14 * u, 44 * u, 44 * u), colours)
    p.setPen(style.qcolor(colours["text"]))
    p.setFont(_glass_font(colours, 26 * u, 900, 4 * u))
    p.drawText(QPointF(r.x() + 74 * u, r.y() + 40 * u), tr("REPLAY"))
    p.setPen(style.qcolor(colours["small"]))
    p.setFont(_glass_font(colours, 13 * u, 800, 2.5 * u))
    small = tr("SLOW MOTION") + f" · {speed:g}×" if speed < 0.999 else tr("INSTANT REPLAY")
    p.drawText(QPointF(r.x() + 76 * u, r.y() + 60 * u), small)
    length = _time_text(seconds / max(0.25, speed))
    font = _glass_font(colours, 18 * u, 800)
    p.setFont(font)
    p.setPen(style.qcolor(colours["label"]))
    p.drawText(QPointF(r.right() - 18 * u - QFontMetricsF(font).horizontalAdvance(length), r.y() + 42 * u), length)
    side, bottom, tall = (v * u for v in BAR_TRACK)
    track = QRectF(r.x() + side, r.bottom() - bottom, r.width() - 2 * side, tall)
    light = sum(_rgba(colours["text"])[:3]) < 300
    p.setPen(_no_pen())
    p.setBrush(QColor(0, 0, 0, 30) if light else QColor(255, 255, 255, 40))
    p.drawRoundedRect(track, tall / 2, tall / 2)
    p.end()
    return image


def bar_track(h: int) -> tuple[int, int, int, int]:
    """Where bar_image's progress track is inside it: x, y, width, height (pixels)."""
    u = h / 720
    bw, bh, pad = round(520 * u), round(84 * u), round(10 * u)
    side, bottom, tall = (v * u for v in BAR_TRACK)
    return (round(pad + side), round(pad + bh - bottom), round(bw - 2 * side), max(2, round(tall)))


def bar_progress(frame: np.ndarray, x: int, y: int, track: tuple[int, int, int, int], share: float,
                 accent: tuple[int, int, int]) -> None:
    """Fill the bar's track share of the way in the accent, NumPy only (no QPainter on a playing replay)."""
    tx, ty, tw, th = track
    done = max(0, min(tw, round(tw * share)))
    if done <= 0:
        return
    fh, fw = frame.shape[:2]
    x0, y0 = max(0, x + tx), max(0, y + ty)
    x1, y1 = min(fw, x + tx + done), min(fh, y + ty + th)
    if x1 <= x0 or y1 <= y0:
        return
    region = frame[y0:y1, x0:x1]
    region[..., 0], region[..., 1], region[..., 2] = accent[2], accent[1], accent[0]
    if x1 - x0 > 2 and y1 - y0 > 2:  # round the ends a little: the corner pixels half way
        for cy in (0, -1):
            for cx in (0, -1):
                px = region[cy, cx]
                px[:3] = (px[:3].astype(np.uint16) // 2).astype(np.uint8)


@functools.lru_cache(maxsize=1)
def _sample_clip(w: int, h: int) -> np.ndarray:
    """A critter jumping over a hill at dusk: a moment worth a replay (Petal 12-27, the Preview was an empty box)."""
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter, QPainterPath

    from sprigcast.community import sample_art

    image = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    sky = QLinearGradient(0, 0, 0, h)
    for at, color in ((0.0, "#23385c"), (0.55, "#b36a72"), (0.8, "#f2b27a")):
        sky.setColorAt(at, QColor(color))
    p.fillRect(QRectF(0, 0, w, h), sky)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#ffe2b0"))
    p.drawEllipse(QPointF(w * 0.74, h * 0.5), h * 0.11, h * 0.11)
    for top, color in ((0.62, "#3f5a55"), (0.74, "#2b4638"), (0.86, "#1a3024")):
        hill = QPainterPath(QPointF(0, h))
        hill.lineTo(0, h * top)
        hill.cubicTo(w * 0.3, h * (top - 0.16), w * 0.6, h * (top + 0.12), w, h * (top - 0.06))
        hill.lineTo(w, h)
        p.fillPath(hill, QColor(color))
    hero = QImage(sample_art("moplet"))
    if not hero.isNull():
        tall = h * 0.46
        p.translate(w * 0.4, h * 0.42)
        p.rotate(-10)
        p.drawImage(QRectF(-tall * hero.width() / hero.height() / 2, -tall / 2, tall * hero.width() / hero.height(), tall),
                    hero)
    p.end()
    return np.frombuffer(image.constBits(), np.uint8).reshape(h, image.bytesPerLine(), order="C")[:, :w * 4].reshape(
        h, w, 4).copy()


def sample_clip(w: int, h: int) -> np.ndarray:
    return _sample_clip(w, h).copy()


def bar_place(size: tuple[int, int], bar_shape: tuple[int, int], at: str) -> tuple[int, int]:
    """Where the bar goes: centred along the bottom, or a top corner (the old badge's places)."""
    w, h = size
    bh, bw = bar_shape
    m = round(h * 0.03)
    if at == "top_left":
        return m - round(h / 720 * 10), m - round(h / 720 * 10)
    if at == "top_right":
        return w - bw - m + round(h / 720 * 10), m - round(h / 720 * 10)
    return (w - bw) // 2, h - bh - m + round(h / 720 * 10)


def glass_title(h: int, slow: bool, colours: dict):
    """Glass Drop's card: ◀◀ REPLAY big on glass, SLOW MOTION under it when slowed (cached)."""
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QImage, QPainter
    from sprigcast.core import style

    key = ("glass", h, slow, tuple(sorted((k, str(v)) for k, v in colours.items())))
    image = _CACHE.get(key)
    if image is not None:
        return image
    u = h / 720
    cw, ch, pad = round(560 * u), round(170 * u), round(14 * u)
    image = QImage(cw + 2 * pad, ch + 2 * pad, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    r = QRectF(pad, pad, cw, ch)
    _paint_glass(p, r, 26 * u, colours)
    _rewind(p, r.x() + 44 * u, r.y() + (52 if slow else 50) * u, 66 * u, style.qcolor(colours["accent"]))
    p.setPen(style.qcolor(colours["text"]))
    p.setFont(_glass_font(colours, 72 * u, 900, 12 * u))
    p.drawText(QPointF(r.x() + 150 * u, r.y() + (108 if slow else 112) * u), tr("REPLAY"))
    if slow:
        p.setPen(style.qcolor(colours["small"]))
        p.setFont(_glass_font(colours, 17 * u, 800, 6 * u))
        p.drawText(QPointF(r.x() + 154 * u, r.y() + 140 * u), tr("SLOW MOTION"))
    p.end()
    if len(_CACHE) > 24:
        _CACHE.clear()
    _CACHE[key] = image
    return image


def faded(picture: np.ndarray, alpha: float) -> np.ndarray:
    """A premultiplied picture at alpha (0..1) of its strength: a copy."""
    if alpha >= 0.999:
        return picture.copy()
    return (picture.astype(np.uint16) * round(alpha * 256) >> 8).astype(np.uint8)


def dimmed(base: np.ndarray | None, size: tuple[int, int], dark: float) -> np.ndarray:
    """base darkened by dark (0..1); with no base, a see-through black veil over the stream."""
    w, h = size
    if base is None:
        frame = np.zeros((h, w, 4), dtype=np.uint8)
        frame[..., 3] = round(255 * dark)
        return frame
    if dark <= 0.001:
        return base.copy()
    frame = (base.astype(np.uint16) * round((1 - dark) * 256) >> 8).astype(np.uint8)
    frame[..., 3] = base[..., 3]
    return frame


def glass_frame(base: np.ndarray | None, size: tuple[int, int], drop: float, dark: float, card_alpha: float,
                card: np.ndarray) -> np.ndarray:
    """One Glass Drop frame: base (or the stream, see-through) dimmed by dark, the card dropped drop of the
    way (0..1) at card_alpha."""
    w, h = size
    frame = dimmed(base, size, dark)
    if card_alpha > 0.004:
        top = faded(card, card_alpha)
        ch, cw = top.shape[:2]
        y = (h - ch) // 2 - round((1 - drop) * h / 12)
        blend(frame, top, (w - cw) // 2, y)
    return frame


def flash_frame(base: np.ndarray | None, size: tuple[int, int], strength: float,
                colour: tuple[int, int, int]) -> np.ndarray:
    """Quick Flash: the Look's accent over base (or over the stream, see-through) at strength."""
    w, h = size
    a = max(0.0, min(1.0, strength)) * 0.6
    flash = np.empty((h, w, 4), dtype=np.uint8)
    flash[..., 0], flash[..., 1], flash[..., 2] = (round(c * a) for c in (colour[2], colour[1], colour[0]))
    flash[..., 3] = round(255 * a)
    if base is None:
        return flash
    frame = base.copy()
    blend(frame, flash, 0, 0)
    return frame



# What to replay ----------------------------------------------------------------------------------------


def _main_collection():
    """The scene collection open in the window (for the settings' drop-downs), or None."""
    try:
        from PySide6.QtWidgets import QApplication

        app = QApplication.instance()
        for widget in app.topLevelWidgets() if app is not None else []:
            col = getattr(widget, "collection", None)
            if col is not None and hasattr(col, "parts"):
                return col
    except Exception:
        log.exception("instant replay: couldn't find the open blooms")
    return None


def _replay_parts(col) -> list:
    return [p for p in col.part_scenes() if any(_kind(col, i.source) == KIND for i in p.items)]


def _kind(col, source_id: str) -> str | None:
    return next((s.kind for s in col.sources if s.id == source_id), None)


def placements(col, part) -> list:
    """The sources that place this sprig in something (any shape)."""
    from sprigcast.core.scene import PART_KIND

    ids = {s.id for s in col.shapes(part)}
    return [s for s in col.sources if s.kind == PART_KIND and s.settings.get("scene") in ids]


def capture_options(col) -> list[tuple[str, str]]:
    """What a replay can show, A-Z: sprigs that are placed somewhere, then sources that make pictures.
    Sprigs holding an Instant Replay are left out (a replay of itself would show replays forever)."""
    from sprigcast.core.scene import PART_KIND

    if col is None:
        return []
    mine = _replay_parts(col)
    sprigs = [p for p in col.parts() if placements(col, p) and not any(col.contains(p, r.id) for r in mine)]
    sources = [s for s in col.sources if s.kind not in AUDIO_KINDS | {PART_KIND, KIND}]
    out = [(f"sprig:{p.id}", f"{p.name} (sprig)") for p in sorted(sprigs, key=lambda p: p.name.lower())]
    out += [(f"source:{s.id}", s.name) for s in sorted(sources, key=lambda s: s.name.lower())]
    return out


def _capture_choices():
    return [("", "Pick One")] + capture_options(_main_collection())


# What a new Instant Replay starts on, the first of these this garden has: the game, then the screen, then the camera
FIRST_PICKS = ("game_capture", "window_capture", "display_capture", "camera")


def first_pick(col) -> str:
    """The choice a new Instant Replay comes filled in with (Petal 12-27), or "" when the garden has none of them."""
    if col is None:
        return ""
    offered = {value for value, _name in capture_options(col)}
    placed = [s for s in col.sources if f"source:{s.id}" in offered]
    placed.sort(key=lambda s: not _scenes_placing(col, s.id))  # one in a bloom before one that's only kept
    return next((f"source:{s.id}" for kind in FIRST_PICKS for s in placed if s.kind == kind), "")


def _corner_choices():
    return [("", "Nothing")] + capture_options(_main_collection())


def _scenes_placing(col, source_id: str) -> list:
    return [sc for sc in col.scenes if any(i.source == source_id for i in sc.items)]


def pick_ref(col, value: Any) -> str:
    """What an app or older settings name ("Camera", an id, "sprig:Gameplay", "source:cam-1") as the choice
    the settings keep ("sprig:<id>" or "source:<id>"), or "" for nothing. A sprig's name wins over a
    source's. Raises ValueError saying what's wrong (no such thing, or nothing it can picture)."""
    from sprigcast.core.scene import PART_KIND

    text = str(value or "").strip()
    if not text:
        return ""
    what, _, ident = text.partition(":")
    if what not in ("sprig", "source") or not ident:
        what, ident = "", text
    ident = ident.strip()
    if what in ("", "sprig"):
        for part in col.parts():
            if part.id == ident or part.name.casefold() == ident.casefold():
                if not placements(col, part):
                    raise ValueError(f"The sprig {part.name!r} isn't in any bloom yet.")
                return f"sprig:{part.id}"
    if what in ("", "source"):
        for source in col.sources:
            if source.kind == PART_KIND:
                continue
            if source.id == ident or source.name.casefold() == ident.casefold():
                if source.kind in AUDIO_KINDS or source.kind == KIND:
                    raise ValueError(f"{source.name!r} has no picture to replay.")
                if not _scenes_placing(col, source.id):
                    raise ValueError(f"{source.name!r} isn't in any bloom or sprig yet.")
                return f"source:{source.id}"
    raise ValueError(f"There's no sprig or source called {ident!r}.")


def resolve(col, ref: str, tall: bool = False) -> tuple[str, str] | None:
    """A capture choice ("sprig:<id>" or "source:<id>", or a name: see pick_ref) as (source id to draw,
    canvas it sits on), or None when it's gone or not placed. A landscape canvas is picked first: replays
    are mostly gameplay. tall (a vertical twin's own replay): a portrait canvas first."""
    try:
        ref = pick_ref(col, ref)
    except ValueError:
        return None
    if not ref:
        return None
    what, ident = ref.split(":", 1)
    canvases = {c.id: c for c in col.canvases}
    pairs: list[tuple[str, str]] = []
    if what == "sprig":
        part = next((p for p in col.parts() if p.id == ident), None)
        if part is None:
            return None
        for placement in placements(col, part):
            pairs += [(placement.id, sc.canvas) for sc in _scenes_placing(col, placement.id)]
    elif what == "source":
        if not any(s.id == ident for s in col.sources):
            return None
        pairs = [(ident, sc.canvas) for sc in _scenes_placing(col, ident)]
    pairs = [(s, c) for s, c in pairs if c in canvases]
    if not pairs:
        return None
    pairs.sort(key=lambda sc: (canvases[sc[1]].width < canvases[sc[1]].height) != tall)
    return pairs[0]


def view_scene(col, settings: dict[str, Any], name: str, tall: bool = False):
    """(canvas, Scene) the replay records: what was picked, filling the canvas, and the corner pick small
    in its corner. Raises ValueError with a short reason when it can't. tall: from a portrait canvas when the
    pick is placed on one (see resolve)."""
    from sprigcast.core.scene import Scene, SceneItem

    if not settings.get("capture"):
        raise ValueError("pick what to replay")
    pick_ref(col, settings.get("capture"))  # says what's wrong, by name
    main = resolve(col, str(settings.get("capture") or ""), tall)
    if main is None:
        raise ValueError(f"can't show {settings.get('capture')!r}")
    source_id, canvas_id = main
    canvas = col.canvas(canvas_id)
    items = [SceneItem(source=source_id, bounds="fit", bounds_size=(canvas.width, canvas.height))]
    corner = resolve(col, str(settings.get("corner") or ""), tall)
    if corner is not None and corner[0] != source_id:
        share = min(60, max(10, int(settings.get("corner_size", 30) or 30))) / 100
        at = str(settings.get("corner_at") or "bottom_right")
        margin = round(min(canvas.width, canvas.height) * 0.035)
        bw, bh = canvas.width * share, canvas.height * share
        x = margin if "left" in at else canvas.width - bw - margin
        y = margin if "top" in at else canvas.height - bh - margin
        items.append(SceneItem(source=corner[0], x=x, y=y, bounds="fit", bounds_size=(bw, bh),
                               bounds_align=at if at in ("top_left", "top_right", "bottom_left", "bottom_right")
                               else "bottom_right"))
    return canvas, Scene(id=f"view:{name}", name=name, canvas=canvas_id, items=items)


# Playing a replay ----------------------------------------------------------------------------------------


def fit_into(size: tuple[int, int], box: tuple[int, int]) -> tuple[int, int]:
    """The picture's size scaled to fit the box (even numbers, for the scaler)."""
    w, h = size
    k = min(box[0] / max(1, w), box[1] / max(1, h))
    return max(2, round(w * k / 2) * 2), max(2, round(h * k / 2) * 2)


class Player:
    """Decodes a saved replay on a thread of its own, a few pictures ahead: B, G, R, A at `size` (letterboxed
    on the canopy colour when its shape differs), and its sound slowed with the picture (lower, like a
    tape). Starts skip_to seconds in."""

    def __init__(self, path: Path, size: tuple[int, int], speed: float = 1.0, sound: bool = True,
                 skip_to: float = 0.0):
        self.path, self.size, self.speed, self.sound, self.skip_to = path, size, speed, sound, skip_to
        self._lock = threading.Condition()
        self.frames: deque[tuple[float, np.ndarray]] = deque()
        self.audio: deque[np.ndarray] = deque()
        self.done = False
        self.error: str | None = None
        self.length = 0.0  # the newest picture's time so far: the replay's length once done
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="replay-play", daemon=True)

    def start(self) -> Player:
        self._thread.start()
        return self

    def stop(self) -> None:
        self._stop.set()
        with self._lock:
            self._lock.notify_all()

    def wait_first(self, timeout: float) -> bool:
        with self._lock:
            return self._lock.wait_for(lambda: self.frames or self.done, timeout) and bool(self.frames)

    def take(self, clip_t: float) -> np.ndarray | None:
        """The picture due at clip_t (seconds into the replay), or None when it's the same one as before."""
        with self._lock:
            picked = None
            while self.frames and self.frames[0][0] <= clip_t + 0.004:
                picked = self.frames.popleft()
                self._lock.notify_all()
            return None if picked is None else picked[1]

    def finished(self) -> bool:
        with self._lock:
            return self.done and not self.frames

    def read(self, count: int) -> np.ndarray:
        out = np.zeros((count, 2), dtype=np.float32)
        filled = 0
        with self._lock:
            while self.audio and filled < count:
                chunk = self.audio[0]
                take = min(count - filled, len(chunk))
                out[filled:filled + take] = chunk[:take]
                filled += take
                if take == len(chunk):
                    self.audio.popleft()
                else:
                    self.audio[0] = chunk[take:]
        return out

    def _run(self) -> None:
        import av

        from sprigcast.core.frames import picture_array
        from sprigcast.sources.audio import SAMPLE_RATE
        from sprigcast.sources.media import sound_resampler

        try:
            with av.open(str(self.path)) as container:
                video = container.streams.video[0]
                audio = container.streams.audio[0] if self.sound and container.streams.audio else None
                video.thread_type = "AUTO"
                video.codec_context.thread_count = 2
                fit = fit_into((video.codec_context.width, video.codec_context.height), self.size)
                resampler = sound_resampler(max(8000, round(SAMPLE_RATE / self.speed))) if audio is not None else None
                origin: float | None = None
                streams = [s for s in (video, audio) if s is not None]
                for packet in container.demux(*streams):
                    if self._stop.is_set():
                        return
                    if packet.stream is audio:
                        for frame in packet.decode():
                            if frame.pts is None or origin is None:
                                continue
                            t = float(frame.pts * frame.time_base) - origin
                            for out in resampler.resample(frame):
                                if t + out.samples * self.speed / SAMPLE_RATE < self.skip_to:
                                    continue
                                samples = out.to_ndarray().reshape(-1, 2).astype(np.float32, copy=True)
                                with self._lock:
                                    self.audio.append(samples)
                        continue
                    for frame in packet.decode():
                        pts = frame.pts if frame.pts is not None else packet.pts
                        t = float(pts * video.time_base) if pts is not None else 0.0
                        if origin is None:
                            origin = t
                        t -= origin
                        if t < self.skip_to - 0.001:
                            continue
                        picture = picture_array(frame, width=fit[0], height=fit[1], format="bgra")
                        if fit != self.size:
                            picture = self._letterbox(picture)
                        with self._lock:
                            self._lock.wait_for(lambda: self._stop.is_set() or len(self.frames) < AHEAD)
                            if self._stop.is_set():
                                return
                            self.frames.append((t - self.skip_to, picture))
                            self.length = max(self.length, t - self.skip_to)
                            self._lock.notify_all()
        except Exception as exc:
            log.warning("instant replay: couldn't play %s: %s", self.path.name, exc)
            self.error = str(exc) or exc.__class__.__name__
        finally:
            with self._lock:
                self.done = True
                self._lock.notify_all()

    def _letterbox(self, picture: np.ndarray) -> np.ndarray:
        w, h = self.size
        out = np.empty((h, w, 4), dtype=np.uint8)
        out[...] = (DEEP[2], DEEP[1], DEEP[0], 255)
        ph, pw = picture.shape[:2]
        x, y = (w - pw) // 2, (h - ph) // 2
        out[y:y + ph, x:x + pw] = picture
        return out


class NativePlayer(Player):
    """Player with the engine's media player underneath (SPRIGCAST_ENGINE=native; native/core/src/media.cpp):
    the replay is read, decoded, fitted to `size`, turned to B, G, R, A and its sound slowed on the engine's
    thread, outside Python's lock and behind its crash gate. It waits paused at skip_to with its first pictures
    decoded; the first take() starts its clock, which runs at `speed`, so picture and sound stay in step."""

    def __init__(self, path: Path, size: tuple[int, int], speed: float = 1.0, sound: bool = True,
                 skip_to: float = 0.0):
        from sprigcast import sprigcore

        self.path, self.size, self.speed, self.sound, self.skip_to = path, size, speed, sound, skip_to
        self.error: str | None = None
        self.length = 0.0
        self.done = False  # the replay's length is known
        self._core = sprigcore
        self._playing = False
        self._stopped = False
        self._drained_at = 0.0
        self._media = sprigcore.MediaPlayer(playing=True)
        self._media.set_options(False, False, False, speed)
        self._media.set_picture("BGRA", size, grow=True)
        self._media.set_file(str(path), True, True)
        self._media.control(sprigcore.MEDIA_PAUSE)  # paused, not stopped: it decodes its first pictures and waits

    def start(self) -> NativePlayer:
        if self.skip_to > 0:
            self._media.control(self._core.MEDIA_SEEK, self.skip_to)
        self._media.control(self._core.MEDIA_START)
        return self

    def stop(self) -> None:
        """Returns at once: ending the engine's decoder thread may wait, so a helper thread does it."""
        if not self._stopped:
            self._stopped = True
            from sprigcast.core.retire import RETIRER

            RETIRER.retire(_Closing(self._media))

    def _look(self):
        """What the engine's player says now (None once stopped); keeps error, length and done up to date."""
        if self._stopped:
            return None
        try:
            info = self._media.info()
        except Exception as exc:  # noqa: BLE001
            self.error = self.error or str(exc) or exc.__class__.__name__
            return None
        status = info.status_text
        if info.faulted or status.startswith("can't") or status == "no file":
            if self.error is None:
                log.warning("instant replay: couldn't play %s: %s", self.path.name, status)
            self.error = status
        if info.duration > 0:
            self.length, self.done = max(0.0, info.duration - self.skip_to), True
        return info

    def wait_first(self, timeout: float) -> bool:
        deadline = time.monotonic() + timeout
        while True:
            info = self._look()
            if info is None or self.error is not None:
                return False
            if info.decoded:
                return bool(info.has_video)
            if time.monotonic() >= deadline:
                return False
            time.sleep(0.005)

    def take(self, clip_t: float) -> np.ndarray | None:
        """The picture due now, or None when it's the same one as before. The player keeps the time itself from
        the first call on (clip_t is the same clock, counted by the show)."""
        if self._stopped:
            return None
        now = time.monotonic()
        if not self._playing:
            self._playing, self._drained_at = True, now
            self._media.control(self._core.MEDIA_PLAY)
        if not self.sound:  # nobody reads its sound: let it go, or the replay would never count as ended
            from sprigcast.sources.audio import SAMPLE_RATE

            due = min(SAMPLE_RATE, int((now - self._drained_at) * SAMPLE_RATE))
            if due > 0:
                self._drained_at = now
                self._media.read_audio(due)
        got = self._media.video_frame()
        if got is None or isinstance(got, str):
            return None
        picture = got[0]
        return picture if picture.shape[1::-1] == tuple(self.size) else self._letterbox(picture)

    def finished(self) -> bool:
        info = self._look()
        return info is None or self.error is not None or info.state_name == "ended"

    def read(self, count: int) -> np.ndarray:
        if self._stopped or not self._playing:
            return np.zeros((count, 2), dtype=np.float32)
        return self._media.read_audio(count)


class _Closing:
    """A media player handed to core/retire.py to be closed."""

    id, kind = "replay", "instant_replay"

    def __init__(self, media):
        self.stop = media.close


def open_player(path: Path, size: tuple[int, int], speed: float = 1.0, sound: bool = True,
                skip_to: float = 0.0) -> Player:
    """The player for a saved replay: the engine's own with SPRIGCAST_ENGINE=native, else Python's."""
    from sprigcast import sprigcore

    if sprigcore.use_native_media():
        try:
            return NativePlayer(path, size, speed, sound, skip_to)
        except Exception as exc:  # noqa: BLE001 (any refusal: Python plays it)
            log.warning("instant replay: the engine's player isn't available (%s); playing it in Python", exc)
    return Player(path, size, speed, sound, skip_to)


class _Show:
    """One replay on screen: the wipe in, the replay, the wipe out."""

    def __init__(self, player: Player, seconds: float, speed: float, size: tuple[int, int],
                 badge: np.ndarray | None, badge_at: str = "bottom", intro: str = "glass",
                 colours: dict | None = None):
        self.player, self.seconds, self.speed, self.size, self.badge = player, seconds, speed, size, badge
        self.badge_at = badge_at
        self.intro = intro if intro in INTRO_KEYS else "glass"
        self.colours = colours or glass_colours(look_of({}))
        self.palette = None  # the Leaf Wipe's colours (None: Night Canopy's own)
        self.card: np.ndarray | None = None  # Glass Drop's REPLAY card
        self.track = bar_track(size[1])
        self.accent = _rgba(self.colours["accent"])[:3]
        self.phase = "in"
        self.started = time.monotonic()
        self.clock: float | None = None  # when the replay's own time started (the middle of the wipe in)
        self.first: np.ndarray | None = None  # the replay's first picture, under the wipe in
        self.last: np.ndarray | None = None  # the newest picture shown (held under the wipe out)
        self.out_at = 0.0
        self.reason = "ended"
        self.angle = 1  # which angle it is (More Angles: 2, 3 follow the first)
        self.path: Path | None = None  # the saved replay, deleted a little after the show ends (KEEP_LAST_S)


_LEAVES: dict[str, Any] = {}  # source id -> its InstantReplaySource (twins find their leader, chat finds them all)


def _angle_choices():
    return [("", "Nothing")] + capture_options(_main_collection())


INTRO_KEYS = {key for key, _ in INTROS}


def intro_times(intro: str) -> tuple[float, float, float]:
    """(seconds in, seconds out, the share of the way in when the replay's picture takes over)."""
    if intro == "leaf":
        return IN_S, OUT_S, COVER_AT
    if intro == "flash":
        return FLASH_S, FLASH_S, 0.5
    if intro == "none":
        return 0.0, 0.0, 0.0
    return GLASS_IN_S, GLASS_OUT_S, GLASS_TAKES


GLASS_TAKES = 0.55  # Glass Drop: the share of the way in when the replay starts under the card


def intro_frame(show: "_Show", base: np.ndarray | None, k: float) -> np.ndarray:
    """A frame of the way in, k (0..1) through it; base is the replay's picture once it has taken over."""
    if show.intro == "leaf":
        return wipe_frame(base, show.size, k, leaving=False, slow=show.speed < 0.999, palette=show.palette)
    if show.intro == "flash":
        return flash_frame(base, show.size, 1 - abs(2 * k - 1), show.accent)
    drop = _out_cubic(k / 0.4)
    if k < GLASS_TAKES:
        dark = DIM * _smooth(k / 0.4)
    else:
        dark = DIM * (1 - _smooth((k - GLASS_TAKES) / (1 - GLASS_TAKES)))
    alpha = _smooth(k / 0.3) if k < 0.7 else 1 - _smooth((k - 0.7) / 0.3)
    return glass_frame(base, show.size, drop, dark, alpha, show.card)


def outro_frame(show: "_Show", last: np.ndarray | None, k: float) -> np.ndarray:
    """A frame of the way out, k (0..1) through it, over the last picture shown."""
    if show.intro == "leaf":
        return wipe_frame(last if k < COVER_AT else None, show.size, k, leaving=True, palette=show.palette)
    if show.intro == "flash":
        return flash_frame(last if k < 0.5 else None, show.size, 1 - abs(2 * k - 1), show.accent)
    if last is None:
        return np.zeros((2, 2, 4), dtype=np.uint8)
    return faded(last, 1 - _smooth(k))  # Glass Drop: the replay fades back into the stream


# The source ---------------------------------------------------------------------------------------------


@register(KIND)
class InstantReplaySource(Source):
    label = "Instant Replay"
    defaults = {"capture": "", "corner": "", "corner_at": "bottom_right", "corner_size": 30, "seconds": 20,
                "speed": "1", "intro": "glass", "badge": "bottom", "replay_sound": True, "sound_level": 100,
                "quality": "light",
                # (user 2026-12-09) the replay's bar and cards follow the plugin Looks
                "text_color": "#f2f7f3", "card_color": "#151c19e0", "accent_color": "#4fd88f", "font": "",
                "corners": "round", "custom_look": "",
                "auto_save": False, "vertical": "fit", "angle_2": "", "angle_3": "",
                "chat_on": False, "chat_command": "!replay", "chat_who": "mods", "cooldown": 30}
    choices = {"capture": _capture_choices, "corner": _corner_choices, "corner_at": CORNERS, "speed": SPEEDS,
               "intro": INTROS, "badge": BADGES, "quality": (("light", "Light (720p)"), ("sharp", "Sharp (1080p)")),
               "vertical": VERTICALS, "angle_2": _angle_choices, "angle_3": _angle_choices, "chat_who": CHAT_WHO}
    labels = {"capture": "What It Replays", "intro": "Comes In With", "badge": "Replay Bar",
              "auto_save": "Save Every Replay", "vertical": "Vertical", "angle_2": "Second Angle", "angle_3": "Third Angle",
              "chat_on": "Chat Can Play It", "chat_command": "Chat Command", "chat_who": "Who", "cooldown": "Cooldown"}
    ranges = {"cooldown": (0, 600, 5, "s")}
    shows_when = {"chat_command": ("chat_on", (True,)), "chat_who": ("chat_on", (True,)),
                  "cooldown": ("chat_on", (True,)),
                  "corner_at": ("corner", None), "corner_size": ("corner", None)}  # (None: anything picked)
    # (user 2026-12-05 "all plugins need a v1 makeover") titled cards on Settings, units beside the boxes
    cards = (
        ("Replay", ("capture", "seconds", "speed", "quality")),
        ("Corner", ("corner", "corner_at", "corner_size")),
        ("Look and Sound", ("intro", "badge", "replay_sound", "sound_level")),
        ("Save and Vertical Screen", ("auto_save", "vertical")),
        ("More Angles", ANGLE_KEYS),
        ("Chat", ("chat_on", "chat_command", "chat_who", "cooldown")),
    )
    units = {"seconds": "s", "corner_size": "%"}
    # (user 2026-12-22, Petal's step pages) numbered steps
    # (user 2026-12-27 "Looks good" on Petal's plugins12) Quick Start holds what you set first;
    # (Petal 12-31) More in cards by what they do
    steps = (("Quick Start", ("capture", "seconds", "speed", "quality")),
             ("Chat", ("chat_on", "chat_command", "chat_who", "cooldown")))
    step_bars = {"corner": "Corner", "intro": "Look and Sound", "auto_save": "Save and Vertical Screen",
                 "angle_2": "More Angles"}
    sleeps = True  # off air (or its eye off), it keeps nothing and costs nothing

    @staticmethod
    def starts_with(col) -> dict[str, Any]:
        """A new one is filled in and ready: it replays the game, else the screen, else the camera."""
        pick = first_pick(col)
        return {"capture": pick} if pick else {}

    @staticmethod
    def check_settings(col, settings: dict[str, Any]) -> dict[str, Any]:
        """For apps (source.set / source.new): Replay and In the corner take a name or id and are kept as
        the choice they match; anything unknown is refused, saying why."""
        for key in ("capture", "corner", *ANGLE_KEYS):
            if key in settings:
                settings[key] = pick_ref(col, settings[key])
        return settings
    wants_engine = True  # the engine hands itself over, for the frame and sound taps
    own_sprig = (W, H)  # added from + → Plugins, it gets its own sprig filling the canvas, on top
    tall_twin = (TALL_W, TALL_H)  # on a portrait canvas, a twin of its own shows the replay (settings: follows)
    channel_order = "pBGRA"

    @classmethod
    def sample_frame(cls, settings: dict[str, Any]) -> np.ndarray:
        """A replay playing, in the leaf's own channel order: the REPLAY badge in its corner and how far it has played (the pop-up's Preview), on a
        made-up game's picture; nothing is recorded."""
        s = {**cls.defaults, **settings}
        w, h = 1280, 720
        frame = sample_clip(w, h)
        try:
            speed = float(s.get("speed") or 1)
        except (TypeError, ValueError):
            speed = 1.0
        at = str(s.get("badge") or "bottom")
        if at != "off":
            colours = glass_colours(look_of(s))
            bar = image_array(bar_image(h, speed, float(s.get("seconds") or 20), colours))
            x, y = bar_place((w, h), bar.shape[:2], at)
            blend(frame, bar, x, y)
            bar_progress(frame, x, y, bar_track(h), 0.4, _rgba(colours["accent"])[:3])
        return frame

    @classmethod
    def sample(cls, settings: dict[str, Any], detail: float = 1.0):
        from PySide6.QtGui import QImage

        frame = cls.sample_frame(settings)
        h, w = frame.shape[:2]
        # as a picture that knows its own channel order: a plain array was read as R G B, its colours swapped
        return QImage(frame.tobytes(), w, h, w * 4, QImage.Format.Format_ARGB32_Premultiplied).copy()

    def __init__(self, source_id: str, settings: dict[str, Any]):
        super().__init__(source_id, settings)
        self.engine = None
        self._arm_lock = threading.Lock()
        self._gen = 0
        self._want = False
        self._buffer = None
        self._attached: tuple | None = None  # (tap name, frame callback, audio callback)
        self._config: tuple | None = None  # what the running buffer was made for (canvas, size, fps, codec, ...)
        self._show: _Show | None = None
        self._busy = False  # a replay is being made ready, or on screen
        self._clear = True
        self._hidden = False
        self._held: np.ndarray | None = None  # the frame handed over last: alive until the next
        self.outbox: deque[tuple[str, dict]] = deque()  # ("started" | "ended" | "saved", details) for apps
        self.status = "ok"
        self._angles: list = []  # (tap name, buffer, frame callback, audio callback) for More Angles
        self._next: deque[_Show] = deque()  # the angles still to play after the one on screen
        self._kept: tuple[Path, float] | None = None  # the last played replay's file and when it ended
        self._chat_at = float("-inf")  # when chat last played it (Cooldown)
        self._saving = 0  # saves being written (apps hear replay.saved when each is)
        _LEAVES[source_id] = self
        _chat_readers()

    # A vertical twin (made by own_sprig on a portrait canvas) keeps only {"follows": its leader's id} and
    # uses its leader's settings.

    @property
    def follows(self) -> str:
        return str(self.settings.get("follows") or "")

    @property
    def leader(self):
        return _LEAVES.get(self.follows) if self.follows else None

    @property
    def look(self) -> dict[str, Any]:
        """The settings it runs by: its own, or a twin's leader's (the defaults while the leader isn't made yet)."""
        if not self.follows:
            return self.settings
        leader = self.leader
        return leader.settings if leader is not None else self.defaults

    @property
    def tall(self) -> bool:
        return bool(self.follows)

    @property
    def fitted(self) -> bool:
        """A twin showing its leader's replay, fitted (Vertical: the same replay): it keeps nothing itself."""
        return self.tall and str(self.look.get("vertical") or "fit") == "fit"

    @property
    def size(self) -> tuple[int, int]:
        return (TALL_W, TALL_H) if self.tall else (W, H)

    @property
    def gain(self) -> float:
        if not self.look.get("replay_sound", True):
            return 0.0
        return max(0.0, min(2.0, float(self.look.get("sound_level", 100) or 0) / 100))

    @property
    def out_size(self) -> tuple[int, int]:
        w, h = SIZES.get(str(self.look.get("quality")), SIZES["light"])
        return (h, w) if self.tall else (w, h)

    # Keeping the last seconds ------------------------------------------------------------------------

    def start(self) -> None:
        self._arm()

    def wake(self) -> None:
        self._clear = True
        if not self._hidden:
            self._arm()

    def sleep(self) -> None:
        self._disarm()
        self._end_now()

    def stop(self) -> None:
        self._disarm(at_once=True)
        self._end_now()
        if _LEAVES.get(self.id) is self:
            del _LEAVES[self.id]
        _chat_readers()
        kept, self._kept = self._kept, None
        if kept is not None:
            _remove_later(kept[0])

    def set_hidden(self, hidden: bool) -> None:
        self._hidden = hidden
        if hidden:
            self._disarm()
            self._end_now()
            self._clear = True
        else:
            self._arm()

    def _end_now(self) -> None:
        """Off air: a replay that was playing ends at once (nothing would draw its wipe out)."""
        self._next.clear()
        show = self._show
        if show is not None:
            show.reason = "stopped"
            self._finish(show)

    ARM_KEYS = ("capture", "corner", "corner_at", "corner_size", "seconds", "quality", "vertical", *ANGLE_KEYS)

    def update(self, settings: dict[str, Any]) -> None:
        again = any(settings.get(k) != self.settings.get(k) for k in (*self.ARM_KEYS, "follows"))
        super().update(settings)
        _chat_readers()
        if again and self._want:
            self._arm()
        if again:  # its vertical twin runs by these settings too
            for twin in list(_LEAVES.values()):
                if twin is not self and twin.follows == self.id and twin._want:
                    twin._arm()

    @property
    def ready_seconds(self) -> float:
        buf = self._kept_by()._buffer if self._kept_by() is not None else None
        return buf.buffered_seconds if buf is not None and buf.running else 0.0

    def _kept_by(self):
        """Whose buffers it plays: its own, or (Vertical: the same replay, fitted) its leader's (None if gone)."""
        return self.leader if self.fitted else self

    @property
    def cooldown_left(self) -> float:
        return self.cooldown_left_at(time.monotonic())

    def cooldown_left_at(self, now: float) -> float:
        """Seconds until chat may play it again (Cooldown; the streamer's own hotkey and apps never wait)."""
        wait = max(0.0, min(600.0, float(self.look.get("cooldown", 30) or 0)))
        return max(0.0, round(wait - (now - self._chat_at), 1))

    def _arm(self) -> None:
        from sprigcast.core import workers

        with self._arm_lock:
            self._want = True
            self._gen += 1
            gen = self._gen
        workers.run(self._arm_now, gen, name="replay-arm")

    # Off air this long before the encoder is let go. The PC tests switch blooms every 15 s: each switch away
    # and back closed and opened an NVENC session on the card the stream's and recording's encoders use
    # (2026-11-17, the native heavy run's 77 s without stream frames began just after one opened).
    KEEP_WARM_S = 20.0

    def _disarm(self, at_once: bool = False) -> None:
        from sprigcast.core import workers

        with self._arm_lock:
            if not self._want and self._buffer is None:
                return
            self._want = False
            self._gen += 1
            gen = self._gen
        if at_once or self.KEEP_WARM_S <= 0:
            workers.run(self._detach, name="replay-disarm")
            return
        timer = threading.Timer(self.KEEP_WARM_S, self._detach_unless_back, (gen,))
        timer.daemon = True
        timer.start()

    def _detach_unless_back(self, gen: int) -> None:
        with self._arm_lock:
            if gen == self._gen and not self._want:
                self._detach_locked()

    def _arm_now(self, gen: int) -> None:
        with self._arm_lock:
            if gen != self._gen or not self._want:
                return
            engine = self.engine
            if engine is None:
                self._detach_locked()
                self.status = "not running"
                return
            look = self.look
            if self.fitted:  # Vertical: the same replay, fitted: it plays its leader's, so keeps nothing itself
                self._detach_locked()
                self.status = "ok"
                return
            name = TAP_NAME.format(id=self.id)
            try:
                canvas, scene = view_scene(engine._collection, look, name, self.tall)
            except ValueError as exc:
                self._detach_locked()
                if self.status != str(exc):  # once, not again at every bloom switch (Hemlock soak: 40 lines in 12 min)
                    # Nothing picked yet is a replay not set up, not a problem (Maple, build 9: a warning at idle)
                    say = log.info if not look.get("capture") else log.warning
                    say("instant replay %s: can't keep replays: %s", self.id, exc)
                self.status = str(exc)
                return
            from sprigcast.output.recorder import resolve_codec, shrink_to

            codec = resolve_codec(None)
            quality = str(look.get("quality") or "light")
            light = codec == "libx264"  # no graphics-card encoder: keep it light whatever was picked
            short = SIZES["light" if light else quality if quality in SIZES else "light"][1]
            out = shrink_to(canvas.width, canvas.height, short) or (canvas.width // 2 * 2, canvas.height // 2 * 2)
            fps = min(canvas.fps, 30) if light else canvas.fps
            seconds = float(min(120, max(3, int(look.get("seconds", 20) or 20))))
            rate = BITRATES["light" if light or quality not in BITRATES else quality]
            # More Angles: each is one more encoder, so only with a graphics-card one, and not for a twin
            angles = () if light or self.tall else tuple(str(look.get(k) or "") for k in ANGLE_KEYS if look.get(k))
            config = (canvas.id, out, fps, codec, rate, seconds, angles)
            kept = self._buffer
            if kept is not None and kept.running and self._attached is not None and self._config == config:
                # Back on air, or another bloom showing it: the encoder already running goes on (no new
                # session on the card); only what its view shows is updated.
                engine.set_view(name, canvas.id, "scene", scene)
                for (angle_name, _buf, _f, _a), ref in zip(self._angles, angles):
                    try:
                        _c, angle_scene = view_scene(engine._collection, {"capture": ref}, angle_name)
                        engine.set_view(angle_name, canvas.id, "scene", angle_scene)
                    except ValueError:
                        pass
                self.status = "ok"
                return
            self._detach_locked()
            buf = self._keep(engine, name, canvas, scene, out, fps, rate, codec, seconds)
            self._buffer, self._attached, self._config = buf, (name, buf.push_frame, buf.push_audio), config
            for n, ref in enumerate(angles, start=2):
                angle_name = f"{name}-{n}"
                try:
                    angle_canvas, angle_scene = view_scene(engine._collection, {"capture": ref}, angle_name)
                except ValueError as exc:
                    log.info("instant replay %s: angle %d left out: %s", self.id, n, exc)
                    continue
                angle_out = shrink_to(angle_canvas.width, angle_canvas.height, short) or out
                angle = self._keep(engine, angle_name, angle_canvas, angle_scene, angle_out, fps, rate, codec, seconds)
                self._angles.append((angle_name, angle, angle.push_frame, angle.push_audio))
            self.status = "ok" if angles or not any(look.get(k) for k in ANGLE_KEYS) or self.tall else \
                "More Angles needs a graphics-card encoder: only the first plays"
            log.info("instant replay %s: keeping the last %g s of %s (%dx%d, %s)%s", self.id, seconds,
                     look.get("capture"), out[0], out[1], codec,
                     f", and {len(self._angles)} more angle(s)" if self._angles else "")

    def _keep(self, engine, name: str, canvas, scene, out, fps: int, rate: int, codec: str, seconds: float):
        """A running buffer keeping the last seconds of one view (`scene`, drawn on `canvas` as `name`)."""
        from sprigcast.output.replay import ReplayBuffer

        buf = ReplayBuffer(f"replay {name}", canvas.width, canvas.height, fps, rate, codec,
                           time.perf_counter(), seconds, "mkv", out_size=out, tracks=("clips",))
        buf.start()
        engine.set_view(name, canvas.id, "scene", scene)
        engine.add_frame_tap(f"view:{name}", buf.push_frame, buf.gpu_size)
        engine.mixer.add_tap(buf.push_audio, buf.tracks)
        return buf

    def _detach(self) -> None:
        with self._arm_lock:
            if not self._want:
                self._detach_locked()

    def _detach_locked(self) -> None:
        buf, attached = self._buffer, self._attached
        angles, self._angles = self._angles, []
        self._buffer = self._attached = None
        parts = ([(attached[0], buf, attached[1], attached[2])] if attached is not None else []) + angles
        for name, kept, frame_cb, audio_cb in parts:
            if self.engine is not None:
                self.engine.remove_frame_tap(f"view:{name}", frame_cb)
                self.engine.mixer.remove_tap(audio_cb)
                self.engine.set_view(name, None)
            if kept is not None and kept is not buf:
                kept.stop()
        if buf is not None:
            buf.stop()
            log.info("instant replay %s: stopped keeping replays", self.id)

    # Playing (any thread) --------------------------------------------------------------------------------

    @property
    def busy(self) -> bool:
        return self._busy

    def play(self, seconds: float | None = None, speed: float | None = None) -> str | None:
        """Play the last seconds back. Returns why it can't (a short note), or None when it starts."""
        if self._busy:
            return "A replay is already playing."
        keeper = self._kept_by()
        buf = keeper._buffer if keeper is not None else None
        if buf is None or not buf.running or not self._want:  # (kept running a while off air: KEEP_WARM_S)
            status = keeper.status if keeper is not None else self.status
            return "Instant Replay isn't on air." if status == "ok" else f"Instant Replay: {status.rstrip('.')}."
        have = buf.buffered_seconds
        if have < 1.0:
            return "The replay isn't ready yet."
        look = self.look
        wanted = float(seconds if seconds is not None else look.get("seconds", 20) or 20)
        wanted = max(1.0, min(wanted, have))
        pace = float(speed if speed is not None else look.get("speed", "1") or 1)
        pace = min(1.0, max(0.25, pace))
        angles = [a[1] for a in keeper._angles if a[1].running]
        self._busy = True
        self._next.clear()
        from sprigcast.core import workers

        workers.run(self._prepare, buf, have, wanted, pace, angles, name="replay-prepare")
        return None

    def cancel(self, reason: str = "stopped") -> bool:
        """End the replay now: the wipe out runs (straight away off air). True if one was playing."""
        self._next.clear()  # the angles still to come are left out
        show = self._show
        if show is None:
            return False
        show.reason = reason
        if show.phase in ("in", "play"):
            show.phase = "out"
            show.out_at = time.monotonic()
        return True

    def _prepare(self, buf, have: float, seconds: float, speed: float, angles=()) -> None:
        look = self.look
        try:
            show, path = self._made_ready(buf, have, seconds, speed, 1)
        except Exception as exc:
            log.warning("instant replay %s: couldn't make the replay: %s", self.id, exc)
            self._busy = False
            self.outbox.append(("ended", {"reason": "failed", "error": str(exc)}))
            return
        self._show = show
        if not self._want:  # went off air while it was being made ready: nothing would draw it
            show.reason = "stopped"
            self._finish(show)
            return
        self.outbox.append(("started", {"seconds": round(seconds, 2), "speed": speed}))
        if look.get("auto_save") and not self.tall:  # Save Every Replay (the leader's; its twin's is the same)
            self._copy_to_clips(path, self._clip_path(self.id))
        for n, angle in enumerate(angles, start=2):  # More Angles: made ready while the first plays
            if self._show is None or show.reason != "ended":
                break
            try:
                more, _path = self._made_ready(angle, angle.buffered_seconds, seconds, speed, n)
            except Exception as exc:  # noqa: BLE001 (that angle is left out)
                log.info("instant replay %s: angle %d left out: %s", self.id, n, exc)
                continue
            if self._show is None:
                more.player.stop()
                _remove_later(more.path)
                break
            self._next.append(more)

    def _made_ready(self, buf, have: float, seconds: float, speed: float, angle: int):
        """(_Show, its file): one buffer's last seconds saved to a temporary file and its first picture decoded."""
        folder = Path(tempfile.gettempdir()) / "SprigCast"
        path = folder / f"replay-{self.id}-{angle}-{int(time.time() * 1000)}.mkv"
        try:
            folder.mkdir(parents=True, exist_ok=True)
            buf.save(path)
            player = open_player(path, self.out_size, speed, bool(self.look.get("replay_sound", True)),
                                 skip_to=max(0.0, have - seconds)).start()
            if not player.wait_first(5.0):
                player.stop()
                raise RuntimeError(player.error or "nothing to play")
        except Exception:
            _remove_later(path)
            raise
        settings = self.look
        h = self.out_size[1]
        at = str(settings.get("badge") or "bottom")
        style = look_of(settings)
        colours = glass_colours(style)
        badge = None if at == "off" else image_array(bar_image(h, speed, seconds, colours))
        show = _Show(player, seconds, speed, self.out_size, badge, at, str(settings.get("intro") or "glass"), colours)
        if show.intro == "glass":
            show.card = image_array(glass_title(h, speed < 0.999, colours))
        elif show.intro == "leaf":
            show.palette = wipe_palette(style)
        show.path, show.angle = path, angle
        return show, path

    # Save This Replay ------------------------------------------------------------------------------------------

    def _clips_folder(self) -> Path:
        from sprigcast.app.lowend import clips_folder

        col = getattr(self.engine, "_collection", None) or _main_collection()
        if col is None:
            raise RuntimeError("no blooms open")
        return clips_folder(col)

    def _clip_path(self, name: str) -> Path:
        safe = re.sub(r'[\\/:*?"<>|]+', " ", name).strip() or "Instant Replay"
        return self._clips_folder() / f"Replay {safe} {datetime.now():%Y-%m-%d %H-%M-%S}.mkv"

    def save_replay(self, name: str = "Instant Replay") -> Path | str:
        """Save This Replay: the replay playing (its first angle), or the one that ended in the last KEEP_LAST_S;
        with none, the last Seconds kept now. Returns the file it's being written to (written on a worker: apps
        hear replay.saved), or why it can't (a short note)."""
        try:
            dest = self._clip_path(name)
        except Exception as exc:  # noqa: BLE001
            return f"Instant Replay can't save: {exc}."
        show, kept = self._show, self._kept
        if show is not None and getattr(show, "angle", 1) == 1 and show.path is not None:
            self._copy_to_clips(show.path, dest)
            return dest
        if kept is not None and time.monotonic() - kept[1] < KEEP_LAST_S and kept[0].exists():
            self._copy_to_clips(kept[0], dest)
            return dest
        keeper = self._kept_by()
        buf = keeper._buffer if keeper is not None else None
        if buf is None or not buf.running or not self._want:
            return "Instant Replay isn't on air."
        if buf.buffered_seconds < 1.0:
            return "The replay isn't ready yet."
        from sprigcast.core import workers

        def write() -> None:
            try:
                dest.parent.mkdir(parents=True, exist_ok=True)
                buf.save(dest)
                log.info("instant replay %s: saved %s", self.id, dest.name)
                self.outbox.append(("saved", {"file": str(dest)}))
            except Exception as exc:  # noqa: BLE001
                log.warning("instant replay %s: couldn't save the replay: %s", self.id, exc)
                self.outbox.append(("saved", {"file": "", "error": str(exc)}))
            finally:
                self._saving -= 1  # after its event is queued: the apps' timer looks at both

        self._saving += 1
        workers.run(write, name="replay-save")
        return dest

    def _copy_to_clips(self, path: Path, dest: Path) -> None:
        from sprigcast.core import workers

        def copy() -> None:
            import shutil

            try:
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(path, dest)
                log.info("instant replay %s: saved %s", self.id, dest.name)
                self.outbox.append(("saved", {"file": str(dest)}))
            except OSError as exc:
                log.warning("instant replay %s: couldn't save the replay: %s", self.id, exc)
                self.outbox.append(("saved", {"file": "", "error": str(exc)}))
            finally:
                self._saving -= 1  # after its event is queued: the apps' timer looks at both

        self._saving += 1
        workers.run(copy, name="replay-save")

    def _keep_file(self, path: Path | None) -> None:
        """The replay that just ended stays KEEP_LAST_S for Save This Replay; the one kept before it goes."""
        if path is None:
            return
        old, self._kept = self._kept, (path, time.monotonic())
        if old is not None and old[0] != path:
            _remove_later(old[0])

        def drop() -> None:
            kept = self._kept
            if kept is not None and kept[0] == path:
                self._kept = None
                _remove_later(path)

        timer = threading.Timer(KEEP_LAST_S, drop)
        timer.daemon = True
        timer.start()

    # The picture (render thread) ------------------------------------------------------------------------

    def video_frame(self) -> np.ndarray | None:
        show = self._show
        if show is None:
            if self._clear:
                self._clear = False
                self._held = None
                # Nothing to show: a tiny see-through picture (stretched to the box). A whole clear frame of the
                # replay's size was made and sent on every wake: 47-68 ms of the PC's switch frame (2026-11-18).
                return np.zeros((2, 2, 4), dtype=np.uint8)
            return None
        try:
            frame = self._show_frame(show, time.monotonic())
        except Exception:
            log.exception("instant replay %s: drawing the replay failed", self.id)
            show.reason = "failed"
            frame = None
            show.phase = "done"
        if show.phase == "done":
            self._finish(show)
            self._held = None
            return np.zeros((2, 2, 4), dtype=np.uint8)  # see-through again (as above)
        if frame is not None:
            self._held = frame
        return frame

    def _show_frame(self, show: _Show, now: float) -> np.ndarray | None:
        player = show.player
        in_s, out_s, takes = intro_times(show.intro)
        if show.phase == "in":
            k = (now - show.started) / in_s if in_s > 0 else 1.0
            if k >= takes and show.clock is None:
                show.clock = now  # the replay starts moving as its picture takes over
            if k >= 1:
                show.phase = "play"
            else:
                base = None
                if k >= takes:
                    picture = player.take((now - show.clock) * show.speed)
                    if picture is not None:
                        show.first = picture
                    base = show.first
                return intro_frame(show, base, k)
        if show.phase == "play":
            clip_t = (now - (show.clock or now)) * show.speed
            picture = player.take(clip_t)
            ended = player.finished() and clip_t >= player.length + 0.02
            if picture is None and not ended:
                return None
            if picture is not None:
                show.first = None
                share = clip_t / max(0.01, player.length if player.done else show.seconds)
                if show.badge is not None:
                    slide = 1 - _out_cubic((now - show.started - in_s) / BADGE_IN_S)  # slides in from its edge
                    bh, bw = show.badge.shape[:2]
                    x, y = bar_place(show.size, (bh, bw), show.badge_at)
                    if show.badge_at == "top_left":
                        x -= round(slide * (bw + x))
                    elif show.badge_at == "top_right":
                        x += round(slide * (show.size[0] - x))
                    else:
                        y += round(slide * (show.size[1] - y))
                    blend(picture, show.badge, x, y)
                    bar_progress(picture, x, y, show.track, share, show.accent)
                show.last = picture
            if ended:
                show.phase = "out"
                show.out_at = now
            elif picture is not None:
                return picture
        if show.phase == "out":
            k = (now - show.out_at) / out_s if out_s > 0 else 1.0
            if k >= 1:
                show.phase = "done"
                return None
            return outro_frame(show, show.last, k)
        return None

    def _finish(self, show: _Show) -> None:
        if self._show is not show:
            return
        show.player.stop()
        if getattr(show, "angle", 1) == 1:
            self._keep_file(show.path)
        else:
            _remove_later(show.path)
        if show.reason == "ended" and self._want and self._next:  # More Angles: the next one wipes in
            following = self._next.popleft()
            following.started = time.monotonic()
            self._show = following
            return
        self._show = None
        while self._next:  # made ready but not played (stopped, or off air)
            left = self._next.popleft()
            left.player.stop()
            _remove_later(left.path)
        self._busy = False
        self.outbox.append(("ended", {"reason": show.reason}))

    # Sound (mixer thread) ---------------------------------------------------------------------------------

    def read_block(self, count: int) -> np.ndarray:
        show = self._show
        if show is None or show.clock is None or show.phase == "done" or not self.look.get("replay_sound", True):
            return np.zeros((count, 2), dtype=np.float32)
        return show.player.read(count)


def _remove_later(path: Path | None) -> None:
    if path is None:
        return
    from sprigcast.core import workers

    def remove():
        for _ in range(20):  # the player may still have it open for a moment
            try:
                path.unlink(missing_ok=True)
                return
            except OSError:
                time.sleep(0.25)

    workers.run(remove, name="replay-tidy")


# Hotkeys, right-click, apps ------------------------------------------------------------------------------

from sprigcast.control.native import ApiError, register_action, send_event  # noqa: E402
from sprigcast.plugin_hooks import register_hotkeys, register_item_menu  # noqa: E402

_WATCH: dict[str, Any] = {}


def _replays(api) -> list:
    return [s for s in api.col.sources if s.kind == KIND]


def _watch(api) -> None:
    """Tell apps when replays start and end: a light timer on the UI thread, only while one is going."""
    from PySide6.QtCore import QTimer

    timer = _WATCH.get("timer")
    _WATCH["api"] = api
    if timer is None:
        timer = QTimer()
        timer.setInterval(150)
        timer.timeout.connect(_tell_apps)
        _WATCH["timer"] = timer
    if not timer.isActive():
        timer.start()


_BY_HAND: set[str] = set()  # replays saved by hotkey or right-click, waiting for their file


def _saved_note(details: dict) -> None:
    """The window's own "saved" note (Show in Explorer, Open), as for a screenshot or recording."""
    from PySide6.QtWidgets import QApplication

    windows = [w for w in QApplication.topLevelWidgets() if hasattr(w, "_saved_note")]
    window = next((w for w in windows if w.isVisible()), windows[0] if windows else None)  # the one on screen
    if window is None:
        return
    try:
        if details.get("file"):
            window._saved_note(tr("Replay saved"), file=details["file"])
        else:
            window._saved_note(tr("Couldn't save the replay"), detail=str(details.get("error") or ""), kind="warn")
    except Exception:  # noqa: BLE001 - a note, never in the way of the replay
        log.exception("instant replay: the saved note failed")


def _tell_apps() -> None:
    api = _WATCH.get("api")
    if api is None:
        return
    going = False
    for config in _replays(api):
        instance = api.host.source_instance(config.id)
        if instance is None or not hasattr(instance, "outbox"):
            continue
        while instance.outbox:
            what, details = instance.outbox.popleft()
            try:
                send_event(api, f"replay.{what}", {"source": config.name, "sourceId": config.id, **details})
            except Exception:
                log.exception("instant replay: telling apps failed")
            if what == "saved" and config.id in _BY_HAND:
                _BY_HAND.discard(config.id)
                _saved_note(details)
        going = going or instance.busy or getattr(instance, "_saving", 0) > 0
    if not going:
        _WATCH["timer"].stop()


def _with_twins(api, configs) -> list:
    """These replays and the vertical twins that follow them (a twin plays when its leader does)."""
    ids = {c.id for c in configs}
    twins = [s for s in api.col.sources if s.kind == KIND and s.id not in ids
             and str((s.settings or {}).get("follows") or "") in ids]
    return [*configs, *twins]


def play(api, configs, seconds: float | None = None, speed: float | None = None) -> dict:
    if not configs:
        raise ApiError("not_allowed", "Add Instant Replay to a bloom first (+ → Plugins → Instant Replay).")
    started, notes = [], []
    for config in _with_twins(api, configs):
        instance = api.host.source_instance(config.id)
        note = instance.play(seconds, speed) if instance is not None and hasattr(instance, "play") \
            else "Instant Replay isn't on air."
        if note is None:
            started.append(config.name)
        else:
            notes.append(note)
    if not started:
        raise ApiError("not_allowed", notes[0] if notes else "Instant Replay isn't on air.")
    _watch(api)
    return {"playing": started}


def save(api, configs) -> dict:
    """Save This Replay for each (a twin's is its leader's, so twins aren't saved again)."""
    if not configs:
        raise ApiError("not_allowed", "Add Instant Replay to a bloom first (+ → Plugins → Instant Replay).")
    files, notes = [], []
    for config in configs:
        if (config.settings or {}).get("follows"):
            continue
        instance = api.host.source_instance(config.id)
        got = instance.save_replay(config.name) if instance is not None and hasattr(instance, "save_replay") \
            else "Instant Replay isn't on air."
        if isinstance(got, Path):
            files.append(str(got))
        else:
            notes.append(got)
    if not files:
        raise ApiError("not_allowed", notes[0] if notes else "Instant Replay isn't on air.")
    _watch(api)
    return {"files": files}


def _pick(api, data) -> list:
    if data.get("source") is not None:
        config = api._source(data, "source")
        if config.kind != KIND:
            raise ApiError("bad_request", f"{config.name} isn't an Instant Replay.")
        return [config]
    return [c for c in _replays(api) if not (c.settings or {}).get("follows")]


def _play_action(api, data):
    seconds, speed = data.get("seconds"), data.get("speed")
    for key, value in (("seconds", seconds), ("speed", speed)):
        if value is not None and (isinstance(value, bool) or not isinstance(value, (int, float))):
            raise ApiError("bad_request", f"{key} must be a number.")
    if seconds is not None and not 1 <= seconds <= 120:
        raise ApiError("bad_request", "seconds must be from 1 to 120.")
    if speed is not None and not 0.25 <= speed <= 1:
        raise ApiError("bad_request", "speed must be from 0.25 to 1.")
    return play(api, _pick(api, data), seconds, speed)


def _stop_action(api, data):
    stopped = []
    for config in _with_twins(api, _pick(api, data)):
        instance = api.host.source_instance(config.id)
        if instance is not None and hasattr(instance, "cancel") and instance.cancel("stopped"):
            stopped.append(config.name)
    return {"stopped": stopped}


def _save_action(api, data):
    return save(api, _pick(api, data))


def _status_action(api, data):
    out = []
    for config in _pick(api, data):
        instance = api.host.source_instance(config.id)
        on = instance is not None and getattr(instance, "_want", False)
        out.append({"source": config.name, "sourceId": config.id, "onAir": bool(on),
                    "ready": round(instance.ready_seconds, 1) if instance is not None else 0.0,
                    "playing": bool(instance is not None and instance.busy),
                    "cooldownLeft": instance.cooldown_left if instance is not None else 0.0,
                    "status": instance.status if instance is not None else "not running"})
    return {"replays": out}


register_action("replay.play", "Play the last seconds back on stream (every Instant Replay, or one).",
                {"source": "?name or id of an Instant Replay (default: all)", "seconds": "?how far back, 1-120",
                 "speed": "?1 normal, 0.5 slow motion (0.25-1)"}, _play_action)
register_action("replay.stop", "End a replay that's playing (it wipes out).",
                {"source": "?name or id of an Instant Replay (default: all)"}, _stop_action)
register_action("replay.save", "Save This Replay: the replay that just played (or the last seconds) as a file in "
                "the recordings folder's Clips. Answers with the file names; replay.saved says when each is written.",
                {"source": "?name or id of an Instant Replay (default: all)"}, _save_action)
register_action("replay.status", "Each Instant Replay: on air, seconds ready, playing, and chat's cooldown left.",
                {"source": "?name or id of an Instant Replay (default: all)"}, _status_action)


def _hotkeys(collection):
    found = [s for s in collection.sources if s.kind == KIND and not (s.settings or {}).get("follows")]
    if len(found) == 1:
        return [(f"replay:{found[0].id}", "Instant Replay"), (f"replay-save:{found[0].id}", "Save This Replay")]
    return [hk for s in found for hk in ((f"replay:{s.id}", f"Instant Replay: {s.name}"),
                                         (f"replay-save:{s.id}", f"Save This Replay: {s.name}"))]


def _run_hotkey(api, hid):
    what, _, source_id = hid.partition(":")
    config = next((s for s in api.col.sources if s.id == source_id), None)
    if config is None:
        return "That Instant Replay is gone."
    try:
        if what == "replay-save":
            _BY_HAND.add(config.id)  # (Bramble) the saved note shows for a save asked for, not Save Every Replay
            save(api, [config])
        else:
            play(api, [config])
    except ApiError as exc:
        return exc.message
    return None


register_hotkeys(_hotkeys, _run_hotkey)


def _menu(api, source, add):
    if source is None or source.kind != KIND:
        return
    leader = str((source.settings or {}).get("follows") or "") or source.id
    add("Play Replay", lambda: _run_hotkey(api, f"replay:{leader}"))
    add("Stop Replay", lambda: _stop_action(api, {"source": leader}))
    add("Save This Replay", lambda: _run_hotkey(api, f"replay-save:{leader}"))


register_item_menu(_menu)


# Chat can play it (UI thread) ---------------------------------------------------------------------------------

def allowed(badges, who: str) -> bool:
    """Whether a chatter with these badges may play it: "everyone", "subs", "vips" or "mods" (and those above)."""
    badges = set(badges or ())
    if "broadcaster" in badges or who == "everyone":
        return True
    ranks = {"mods": {"moderator"}, "vips": {"moderator", "vip"},
             "subs": {"moderator", "vip", "subscriber", "founder"}}
    return bool(badges & ranks.get(who, {"moderator"}))


def command_of(settings: dict[str, Any]) -> str:
    return "!" + str(settings.get("chat_command") or "replay").strip().lstrip("!").lower()


def _chat_readers() -> None:
    """Your chats are read for it only while a replay has Chat Can Play It on."""
    from sprigcast.chat.feed import CHAT_READERS

    if any(not leaf.follows and leaf.settings.get("chat_on") for leaf in list(_LEAVES.values())):
        CHAT_READERS.add(KIND)
    else:
        CHAT_READERS.discard(KIND)


_CHAT_SEEN: list = [None, None]  # (the feed's version looked at, the newest line's time read)


def read_chat(api=None, now: float | None = None) -> list[str]:
    """Chat lines since the last look that ask a replay on air to play (its command, from someone allowed, after
    its Cooldown). Returns the ids of the replays it started. Lines from before a replay could hear are skipped."""
    from sprigcast.chat.feed import FEED

    version = FEED.version
    if version == _CHAT_SEEN[0]:
        return []
    _CHAT_SEEN[0], lines = FEED.snapshot()
    newest = max((line.at for line in lines), default=0.0)
    leaders = [leaf for leaf in list(_LEAVES.values())
               if not leaf.follows and leaf.settings.get("chat_on") and leaf._want]
    if _CHAT_SEEN[1] is None or not leaders:
        _CHAT_SEEN[1] = max(newest, _CHAT_SEEN[1] or 0.0)
        return []
    now = time.monotonic() if now is None else now
    started: list[str] = []
    for line in lines:
        if line.at <= _CHAT_SEEN[1]:
            continue
        message = line.message
        if message.notice or message.reward or getattr(message, "ignored", ""):
            continue
        first = (str(message.text or "").strip().split() or [""])[0].lower()
        for leaf in leaders:
            if first != command_of(leaf.settings) or not allowed(message.badges, str(leaf.settings.get("chat_who"))):
                continue
            if leaf.cooldown_left_at(now) > 0 or leaf.busy:
                continue
            if leaf.play() is None:
                leaf._chat_at = now
                started.append(leaf.id)
                for twin in list(_LEAVES.values()):
                    if twin.follows == leaf.id:
                        twin.play()
    _CHAT_SEEN[1] = max(newest, _CHAT_SEEN[1])
    if started and api is not None:
        _watch(api)
    return started


def _chat_tick(api=None) -> None:
    if KIND in _chat_kinds():
        read_chat(api)


def _chat_kinds() -> set[str]:
    from sprigcast.chat.feed import CHAT_READERS

    return CHAT_READERS


_CHAT_TIMER: list = [None]


def _start_chat_timer() -> None:
    try:
        from sprigcast import community

        _CHAT_TIMER[0] = community.every(500, _chat_tick)  # kept here: a QTimer nothing holds is collected
    except Exception:  # noqa: BLE001 (no app: tests call read_chat themselves)
        log.debug("instant replay: no chat timer", exc_info=True)


_start_chat_timer()


# Right-click > Preview (user 2026-12-22): this plugin's own moments ---------------------------------------------


def _moment(settings, _moment_id, _gone, detail, size):
    """A stand-in replay with its bar, in the leaf's own shape: nothing is recorded or shown from your stream."""
    if size is None or size[1] <= size[0]:
        return InstantReplaySource.sample(settings)
    made = InstantReplaySource.sample_frame(settings)
    w = made.shape[1]
    tall = np.zeros((round(w * size[1] / size[0]), w, 4), dtype=np.uint8)  # Vertical: the replay across the middle
    top = (tall.shape[0] - made.shape[0]) // 2
    tall[top:top + made.shape[0]] = made
    return tall


moments.add(InstantReplaySource, (("replay", "Replay Plays"),), _moment)
