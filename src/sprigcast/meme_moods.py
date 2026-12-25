"""Critter Memes' poses and faces (user 2026-12-23 "make the critters have random poses and funny expression so they
can be meme worthy").

A meme's critter is one picture from its own 3D film (critter_models: the same pictures Chat Walkers shows, so no new
art ships) in a pose that fits a mood, mirrored or tilted at random, with comic marks drawn around its head: shock
lines, an anger mark, tears, dizzy stars, hearts, Zzz, question marks, music notes, sweat drops, sparkles. Each is a
few painted strokes, made once when the meme is made (never on the render thread), so a meme costs what a picture
does.

    pose(name, mood, seed)  ->  (QImage, (head x, head y), width of the critter) or None (no film: the still is used)
    MOODS                   the moods viewers pick from, "random" first

The same seed gives the same pose and marks, so the streamer's Yes card shows exactly what goes on stream.
"""

from __future__ import annotations

import logging
import math
import random

import numpy as np

log = logging.getLogger(__name__)

# (id, name, the film moves that fit it, the marks drawn)
_MOODS = (
    ("shocked", "Shocked", ("hit", "dodge", "jump"), "shock"),
    ("angry", "Angry", ("punch", "guard"), "angry"),
    ("crying", "Crying", ("idle", "sleep"), "tears"),
    ("dizzy", "Dizzy", ("ko", "hit"), "stars"),
    ("hyped", "Hyped", ("cheer", "jump"), "sparkle"),
    ("love", "In Love", ("wave", "idle", "cheer"), "hearts"),
    ("sleepy", "Sleepy", ("sleep",), "zzz"),
    ("confused", "Confused", ("idle", "guard"), "huh"),
    ("dancing", "Dancing", ("dance",), "notes"),
    ("nervous", "Nervous", ("dodge", "guard", "idle"), "sweat"),
)
MOODS = (("random", "Surprise Me"), *((m, n) for m, n, _a, _k in _MOODS))
MOOD_IDS = tuple(m for m, _n in MOODS)
_BY_ID = {m: (a, k) for m, _n, a, k in _MOODS}

def pick(mood: str, seed: int) -> str:
    """The mood a meme shows: the one asked for, or one picked by the seed for "random"."""
    if mood in _BY_ID:
        return mood
    return _MOODS[random.Random(seed).randrange(len(_MOODS))][0]


def _film(name: str, move: str):
    """A move's pictures, read for this one meme and let go after (memes are few: a film kept would hold MBs)."""
    from sprigcast import critter_models

    return critter_models.frames(name, move)


def pose(name: str, mood: str, seed: int):
    """(picture, head top (x, y), critter width) of `name` in `mood`, or None when it has no film. Off the render
    thread: a film is read here."""
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QImage, QPainter, QTransform

    from sprigcast import critter_models

    mood = pick(mood, seed)
    moves, marks = _BY_ID[mood]
    rnd = random.Random(seed * 7919 + 13)
    known = critter_models.info(name)
    if known is None:
        return None
    have = [m for m, _count in known["actions"]]
    moves = [m for m in moves if m in have] or [m for m in ("idle", "wave") if m in have]
    if not moves:
        return None
    try:
        got = _film(name, rnd.choice(moves))
    except Exception:  # noqa: BLE001 (a film this computer can't read: the still stands in)
        log.debug("critter memes: a film couldn't be read", exc_info=True)
        got = None
    if got is None:
        return None
    pictures, heads = got
    del got
    # the move's most telling moment: its middle for most, its end for a knock out
    i = len(pictures) - 1 if mood == "dizzy" else rnd.randrange(max(1, len(pictures) // 4), max(2, len(pictures) * 3 // 4))
    i = min(i, len(pictures) - 1)
    frame = np.ascontiguousarray(pictures[i])
    head_at = heads[i]
    del pictures  # only the one picture is kept
    h, w = frame.shape[:2]
    alpha = frame[..., 3]
    ys, xs = np.nonzero(alpha > 40)
    if not len(xs):
        return None
    x0, x1, y0, y1 = int(xs.min()), int(xs.max()) + 1, int(ys.min()), int(ys.max()) + 1
    fx, fy = known["foot"]
    hx, hy = fx + head_at[0], fy - head_at[1]
    # its own bytes are blue, green, red, alpha, not premultiplied: Qt's ARGB32 on a little-endian machine
    image = QImage(frame.data, w, h, w * 4, QImage.Format.Format_ARGB32).copy(x0, y0, x1 - x0, y1 - y0)
    image = image.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
    cw, ch = image.width(), image.height()
    hx, hy = hx - x0, hy - y0
    if rnd.random() < 0.5:  # mirrored half the time
        image = image.flipped(Qt.Orientation.Horizontal)
        hx = cw - hx
    # room around it for the marks, then a little tilt
    pad = int(max(cw, ch) * 0.42)
    out = QImage(cw + 2 * pad, ch + 2 * pad, QImage.Format.Format_ARGB32_Premultiplied)
    out.fill(0)
    turn = rnd.uniform(-9, 9) if mood not in ("sleepy",) else rnd.uniform(-4, 4)
    p = QPainter(out)
    try:
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        centre = QPointF(pad + cw / 2, pad + ch / 2)
        spin = QTransform().translate(centre.x(), centre.y()).rotate(turn).translate(-centre.x(), -centre.y())
        p.setTransform(spin)
        p.drawImage(QRectF(pad, pad, cw, ch), image)
        head = QPointF(pad + hx, pad + max(0.0, hy))
        # marks sized by the critter's bigger side (a tall thin one gets marks as bold as a round one), a meme's worth
        _MARKS[marks](p, head, max(cw, ch * 0.85) * 1.2, ch, pad, rnd)
    finally:
        p.end()
    head = spin.map(QPointF(pad + hx, pad + max(0.0, hy)))
    return out, (head.x(), head.y()), float(cw)


# The marks: each draws around the head top `h`, sized by the critter's width `cw` ----------------------------------

INK = "#0b100d"


def _pen(color: str, width: float):
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QColor, QPen

    return QPen(QColor(color), width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)


def _outlined(p, path, fill: str, ink: float) -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QColor

    p.setPen(_pen(INK, ink))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPath(path)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(fill))
    p.drawPath(path)


def _word(p, text: str, x: float, y: float, size: float, fill: str, turn: float = 0.0) -> None:
    from PySide6.QtGui import QFont, QFontMetricsF, QPainterPath

    font = QFont("Nunito")
    font.setWeight(QFont.Weight.Black)
    font.setPixelSize(max(8, int(size)))
    path = QPainterPath()
    path.addText(-QFontMetricsF(font).horizontalAdvance(text) / 2, size * 0.35, font, text)
    p.save()
    p.translate(x, y)
    p.rotate(turn)
    _outlined(p, path, fill, max(2.0, size * 0.18))
    p.restore()


def _shock(p, h, cw, ch, pad, rnd) -> None:
    """Lines bursting out round the head, and a big "!"."""
    p.setPen(_pen(INK, max(2.0, cw * 0.025)))
    r0, r1 = cw * 0.55, cw * 0.8
    cx, cy = h.x(), h.y() + ch * 0.3
    for k in range(9):
        a = math.radians(-170 + k * 20 + rnd.uniform(-5, 5))
        p.drawLine(int(cx + r0 * math.cos(a)), int(cy + r0 * math.sin(a)), int(cx + r1 * math.cos(a)), int(cy + r1 * math.sin(a)))
    _word(p, "!", h.x() + cw * 0.42, h.y() - cw * 0.08, cw * 0.34, "#ffd23f", 12)


def _angry(p, h, cw, ch, pad, rnd) -> None:
    """The cross-shaped anger mark and two puffs of steam."""
    from PySide6.QtGui import QPainterPath

    x, y, r = h.x() + cw * 0.3, h.y() + ch * 0.05, cw * 0.11
    path = QPainterPath()
    for k in range(4):
        a = math.radians(45 + 90 * k)
        bx, by = x + r * 0.35 * math.cos(a), y + r * 0.35 * math.sin(a)
        path.moveTo(bx + r * 0.7 * math.cos(a - 0.9), by + r * 0.7 * math.sin(a - 0.9))
        path.quadTo(bx, by, bx + r * 0.7 * math.cos(a + 0.9), by + r * 0.7 * math.sin(a + 0.9))
    p.setPen(_pen(INK, max(3.0, cw * 0.05)))
    p.drawPath(path)
    p.setPen(_pen("#e8423b", max(2.0, cw * 0.028)))
    p.drawPath(path)
    for side in (-1, 1):
        sx, sy = h.x() + side * cw * 0.32, h.y() - cw * 0.05
        steam = QPainterPath()
        steam.addEllipse(sx - cw * 0.07, sy - cw * 0.06, cw * 0.14, cw * 0.11)
        steam.addEllipse(sx + side * cw * 0.06 - cw * 0.05, sy - cw * 0.14, cw * 0.1, cw * 0.08)
        _outlined(p, steam.simplified(), "#f1f3f2", max(2.0, cw * 0.018))


def _tears(p, h, cw, ch, pad, rnd) -> None:
    """Two streams of tears pouring from the eyes, and a few flying drops."""
    from PySide6.QtGui import QPainterPath

    eye_y = h.y() + ch * 0.33
    for side in (-1, 1):
        x = h.x() + side * cw * 0.11
        stream = QPainterPath()
        stream.moveTo(x - cw * 0.02, eye_y)
        stream.cubicTo(x + side * cw * 0.01, eye_y + ch * 0.15, x + side * cw * 0.05, eye_y + ch * 0.3,
                       x + side * cw * 0.04, eye_y + ch * 0.45)
        stream.lineTo(x + side * cw * 0.1, eye_y + ch * 0.45)
        stream.cubicTo(x + side * cw * 0.1, eye_y + ch * 0.26, x + side * cw * 0.05, eye_y + ch * 0.1, x + cw * 0.02, eye_y)
        stream.closeSubpath()
        _outlined(p, stream, "#7cc8f5", max(2.0, cw * 0.016))
        for k in range(2):
            d = QPainterPath()
            dx, dy, r = x + side * cw * (0.22 + 0.1 * k), eye_y - ch * (0.02 + 0.08 * k), cw * 0.03
            d.moveTo(dx, dy - r * 1.8)
            d.quadTo(dx + r, dy, dx, dy + r)
            d.quadTo(dx - r, dy, dx, dy - r * 1.8)
            _outlined(p, d, "#7cc8f5", max(1.5, cw * 0.012))


def _star_path(x: float, y: float, r: float):
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QPainterPath, QPolygonF

    points = [QPointF(x + (r if k % 2 == 0 else r * 0.45) * math.cos(math.radians(-90 + 36 * k)),
                      y + (r if k % 2 == 0 else r * 0.45) * math.sin(math.radians(-90 + 36 * k))) for k in range(10)]
    path = QPainterPath()
    path.addPolygon(QPolygonF(points))
    path.closeSubpath()
    return path


def _stars(p, h, cw, ch, pad, rnd) -> None:
    """A dizzy ring of stars circling above the head."""
    from PySide6.QtCore import QPointF, Qt

    cx, cy, rx, ry = h.x(), h.y() - cw * 0.08, cw * 0.38, cw * 0.1
    p.setPen(_pen("#ffffff", max(1.5, cw * 0.012)))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawEllipse(QPointF(cx, cy), rx, ry)
    start = rnd.uniform(0, 360)
    for k in range(3):
        a = math.radians(start + 120 * k)
        _outlined(p, _star_path(cx + rx * math.cos(a), cy + ry * math.sin(a), cw * 0.09), "#ffd23f", max(2.0, cw * 0.018))


def _sparkle(p, h, cw, ch, pad, rnd) -> None:
    """Sparkles and motion lines: hyped."""
    from PySide6.QtGui import QPainterPath

    for k in range(5):
        a = math.radians(-160 + k * 35 + rnd.uniform(-8, 8))
        dist = cw * rnd.uniform(0.45, 0.7)
        x, y, r = h.x() + dist * math.cos(a), h.y() + ch * 0.2 + dist * math.sin(a), cw * rnd.uniform(0.05, 0.09)
        star = QPainterPath()
        star.moveTo(x, y - r * 1.6)
        for tip_x, tip_y in ((x + r * 1.6, y), (x, y + r * 1.6), (x - r * 1.6, y), (x, y - r * 1.6)):
            star.quadTo(x, y, tip_x, tip_y)  # a four-point twinkle, its sides curving in
        star.closeSubpath()
        _outlined(p, star, "#fff1a8" if k % 2 else "#8fd46b", max(1.5, cw * 0.014))


def _heart_path(x: float, y: float, r: float):
    from PySide6.QtGui import QPainterPath

    path = QPainterPath()
    path.moveTo(x, y + r * 0.9)
    path.cubicTo(x - r * 1.6, y - r * 0.2, x - r * 0.7, y - r * 1.3, x, y - r * 0.45)
    path.cubicTo(x + r * 0.7, y - r * 1.3, x + r * 1.6, y - r * 0.2, x, y + r * 0.9)
    return path


def _hearts(p, h, cw, ch, pad, rnd) -> None:
    for k, (dx, dy, r) in enumerate(((-0.38, -0.02, 0.1), (0.32, -0.12, 0.13), (0.05, -0.3, 0.08), (0.5, 0.15, 0.07))):
        p.save()
        x, y = h.x() + cw * dx, h.y() + cw * dy
        p.translate(x, y)
        p.rotate(rnd.uniform(-20, 20))
        _outlined(p, _heart_path(0, 0, cw * r), "#ff6b9a" if k % 2 == 0 else "#ff9ec0", max(2.0, cw * 0.018))
        p.restore()


def _zzz(p, h, cw, ch, pad, rnd) -> None:
    for k, size in enumerate((0.16, 0.22, 0.3)):
        _word(p, "Z", h.x() + cw * (0.25 + 0.17 * k), h.y() - cw * (0.02 + 0.18 * k), cw * size, "#cfe7ff", -12 + 8 * k)


def _huh(p, h, cw, ch, pad, rnd) -> None:
    _word(p, "?", h.x() + cw * 0.35, h.y() - cw * 0.1, cw * 0.36, "#ffd23f", 14)
    _word(p, "?", h.x() - cw * 0.3, h.y() - cw * 0.02, cw * 0.22, "#ffd23f", -16)


def _notes(p, h, cw, ch, pad, rnd) -> None:
    for k, (dx, dy, size) in enumerate(((-0.45, 0.05, 0.26), (0.42, -0.05, 0.3), (0.1, -0.28, 0.22))):
        _word(p, "♪" if k % 2 == 0 else "♫", h.x() + cw * dx, h.y() + cw * dy, cw * size,
              ("#8fd46b", "#7cc8f5", "#ffd23f")[k], rnd.uniform(-15, 15))


def _sweat(p, h, cw, ch, pad, rnd) -> None:
    from PySide6.QtGui import QPainterPath

    for k, (dx, dy, r) in enumerate(((0.3, 0.08, 0.07), (0.42, 0.22, 0.05), (-0.34, 0.12, 0.05))):
        x, y, rr = h.x() + cw * dx, h.y() + cw * dy, cw * r
        drop = QPainterPath()
        drop.moveTo(x, y - rr * 1.9)
        drop.quadTo(x + rr * 1.2, y + rr * 0.2, x, y + rr)
        drop.quadTo(x - rr * 1.2, y + rr * 0.2, x, y - rr * 1.9)
        _outlined(p, drop, "#9fdcff", max(1.5, cw * 0.014))
    p.setPen(_pen(INK, max(1.5, cw * 0.016)))
    for side in (-1, 1):  # shaky lines beside it
        x = h.x() + side * cw * 0.55
        for k in range(2):
            y = h.y() + ch * (0.3 + 0.15 * k)
            p.drawLine(int(x), int(y), int(x + side * cw * 0.08), int(y - cw * 0.03))


_MARKS = {"shock": _shock, "angry": _angry, "tears": _tears, "stars": _stars, "sparkle": _sparkle, "hearts": _hearts,
          "zzz": _zzz, "huh": _huh, "notes": _notes, "sweat": _sweat}
