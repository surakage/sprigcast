"""Light on the Village Critters: what makes their flat drawings look round (user 2026-12-22: "ours are flat").

critter_rig paints a critter piece by piece; this paints each piece as if it were solid and lit from the upper left:
darker and cooler towards its far edge, a soft shine near the light, a thin bright rim, and a shadow on whatever is
behind it (a hat on a face, an ear on a head). Inner lines take a deep shade of the piece's own colour instead of
one ink for all, and eyes get depth. It's all in the painted strips, so it costs nothing while they're shown.
"""

from __future__ import annotations

import math

LEAST = 9.0  # a piece smaller than this (art units, both ways) stays flat: whiskers, dots, freckles
SHADE = (44, 22, 62)  # shadows lean to plum, never to gray
OUTER = 0.80  # the outside line, a little finer than drawn


def colour(text: str):
    from PySide6.QtGui import QColor

    return QColor(int(text[0:2], 16), int(text[2:4], 16), int(text[4:6], 16), int(text[6:8], 16))


def mixed(a, b, share: float):
    """Colour a with `share` of b in it (a's own see-through)."""
    from PySide6.QtGui import QColor

    return QColor(*(round(x + (y - x) * share) for x, y in ((a.red(), b.red()), (a.green(), b.green()),
                                                            (a.blue(), b.blue()))), a.alpha())


def deep(of, ink):
    """The line round a piece of this colour: its own colour, very dark, with some of the ink in it."""
    from PySide6.QtGui import QColor

    dark = QColor.fromHsvF(max(0.0, of.hsvHueF()), min(1.0, of.hsvSaturationF() * 1.15 + 0.08), of.valueF() * 0.36)
    return mixed(dark, ink, 0.35)


def big(box) -> bool:
    return box[2] - box[0] >= LEAST and box[3] - box[1] >= LEAST


def cast(p, path, box) -> None:
    """The shadow a piece throws on what's painted already (never past the critter's own edge)."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QColor, QPainter, QPen

    size = min(box[2] - box[0], box[3] - box[1])
    drop = min(7.0, size * 0.13)
    p.save()
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceAtop)
    p.translate(drop * 0.35, drop)
    p.setBrush(QColor(*SHADE, 26))
    steps = 6 if drop * abs(p.worldTransform().m22()) > 9 else 3  # small ones need fewer to look soft
    for i in range(steps):  # wide to narrow, each a little more
        p.setPen(QPen(QColor(*SHADE, 78 // steps), drop * (2.0 - i * 2.16 / steps), Qt.PenStyle.SolidLine,
                      Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.drawPath(path)
        p.setBrush(Qt.BrushStyle.NoBrush)
    p.restore()


def form(p, path, box, flip: bool) -> None:
    """Round a piece that's just been filled. flip: the critter is painted mirrored, and the light isn't."""
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QBrush, QColor, QLinearGradient, QPen, QRadialGradient

    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    long = max(w, h)

    def at(x: float, y: float) -> QPointF:
        return QPointF(x0 + (1 - x if flip else x) * w, y0 + y * h)

    p.save()
    p.setClipPath(path, Qt.ClipOperation.IntersectClip)
    p.setPen(Qt.PenStyle.NoPen)
    dark = QRadialGradient(at(0.36, 0.24), long * 0.92)
    for stop, alpha in ((0.0, 0), (0.42, 0), (0.68, 40), (0.88, 92), (1.0, 120)):
        dark.setColorAt(stop, QColor(*SHADE, alpha))
    p.setBrush(QBrush(dark))
    p.drawRect(int(x0) - 2, int(y0) - 2, int(w) + 5, int(h) + 5)
    shine = QRadialGradient(at(0.33, 0.20), math.sqrt(w * h) * 0.46)
    for stop, alpha in ((0.0, 120), (0.35, 62), (1.0, 0)):
        shine.setColorAt(stop, QColor(255, 250, 232, alpha))
    p.setBrush(QBrush(shine))
    p.drawRect(int(x0) - 2, int(y0) - 2, int(w) + 5, int(h) + 5)
    p.setBrush(Qt.BrushStyle.NoBrush)
    edge = QLinearGradient(at(0.15, 0.0), at(0.85, 1.0))  # the light catches the near edge, the ground lights the far
    for stop, shade in ((0.0, QColor(255, 252, 236, 150)), (0.30, QColor(255, 252, 236, 0)),
                        (0.72, QColor(150, 200, 255, 0)), (1.0, QColor(150, 200, 255, 115))):
        edge.setColorAt(stop, shade)
    p.setPen(QPen(QBrush(edge), min(9.0, 4.2 + long * 0.045), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                  Qt.PenJoinStyle.RoundJoin))
    p.drawPath(path)
    p.restore()


def limb(p, path, width: float, flip: bool) -> None:
    """A leg or a tail that's one thick line: a lit side and a shaded one."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QColor, QPen

    side = -1 if flip else 1
    for shade, off, share in ((QColor(*SHADE, 62), 0.24, 0.50), (QColor(255, 250, 232, 84), -0.20, 0.30)):
        p.save()
        p.translate(width * off * side, width * off * 0.5)
        p.setPen(QPen(shade, width * share, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                      Qt.PenJoinStyle.RoundJoin))
        p.drawPath(path)
        p.restore()


def eye(p, path, box, ink) -> None:
    """A dark eye with depth: lighter at the bottom, as light comes through it."""
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QBrush, QColor, QRadialGradient

    x0, y0, x1, y1 = box
    glow = QRadialGradient(QPointF((x0 + x1) / 2, y1 - (y1 - y0) * 0.10), max(x1 - x0, y1 - y0) * 0.62)
    light = mixed(ink, QColor(168, 120, 120), 0.62)
    glow.setColorAt(0.0, light)
    glow.setColorAt(1.0, QColor(light.red(), light.green(), light.blue(), 0))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QBrush(glow))
    p.drawPath(path)
