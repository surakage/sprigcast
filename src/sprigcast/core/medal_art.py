"""The medallion card's art (user 2026-12-24: "the design around the medallion should be for each one instead of
just a line", "each card background to truly express the festive and feel but not take away from the text").

ring(): the design round the picture, one per season, holiday and built-in look. Most are small pictures modelled and
lit in Blender (tools/medal_rings/ring3d.py, real materials and three soft lights like the props); Glass is a plain
frosted band and Pixel is drawn in true pixels. A ring's centre line lies exactly on the picture's edge.

scene2(): the card's own ground: the season's glow, soft lights and scene, or the classic look's own design. It keeps
to the card's far end; the words' side is laid back over in the pane's colour (clear_words_side).

Imported only when a card is painted (PySide6 at the top, like core/graphics_card.py).
"""

from __future__ import annotations

import math
import random
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter, QPainterPath, QPen

from sprigcast.core import style


def C(c, a=None):
    q = QColor(style.qcolor(c)) if isinstance(c, str) else QColor(c)
    if a is not None:
        q.setAlphaF(a)
    return q


def line_ring(p, cx: float, cy: float, r: float, accent, pane) -> None:
    """A look with no ring of its own (someone's own colours): a firm band in its accent, a light line inside."""
    p.save()
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(C(pane), r * 0.24))
    p.drawEllipse(QPointF(cx, cy), r, r)
    p.setPen(QPen(C(accent), r * 0.13))
    p.drawEllipse(QPointF(cx, cy), r, r)
    p.setPen(QPen(C("#ffffff", 0.35), 1.2))
    p.drawEllipse(QPointF(cx, cy), r - r * 0.04, r - r * 0.04)
    p.restore()


# small shapes, one unit big, pointing along +x ------------------------------------------------------------
def leaf_path(fat=0.55):
    q = QPainterPath()
    q.moveTo(-1, 0)
    q.quadTo(0, -fat * 1.6, 1, 0)
    q.quadTo(0, fat * 1.6, -1, 0)
    return q


def sparkle_path():
    q = QPainterPath()
    pts = [
        (0, -1),
        (0.2, -0.2),
        (1, 0),
        (0.2, 0.2),
        (0, 1),
        (-0.2, 0.2),
        (-1, 0),
        (-0.2, -0.2),
    ]
    q.moveTo(*pts[0])
    for a in pts[1:]:
        q.lineTo(*a)
    q.closeSubpath()
    return q


def egg_path():
    q = QPainterPath()
    q.moveTo(0, -1)
    q.cubicTo(0.75, -1, 0.85, 0.2, 0.8, 0.35)
    q.cubicTo(0.7, 1.1, -0.7, 1.1, -0.8, 0.35)
    q.cubicTo(-0.85, 0.2, -0.75, -1, 0, -1)
    return q


def put(p, x, y, rot, size, path, fill, edge=None, ew=1.2):
    p.save()
    p.translate(x, y)
    p.rotate(rot)
    p.scale(size, size)
    p.setPen(QPen(C(edge), ew / size) if edge else Qt.PenStyle.NoPen)
    p.setBrush(C(fill))
    p.drawPath(path)
    p.restore()


def flower(p, x, y, size, petal, heart_c, rot=0.0):
    for i in range(5):
        a = math.radians(rot + i * 72)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(C(petal))
        p.drawEllipse(
            QPointF(x + math.cos(a) * size * 0.5, y + math.sin(a) * size * 0.5),
            size * 0.42,
            size * 0.42,
        )
    p.setBrush(C(heart_c))
    p.drawEllipse(QPointF(x, y), size * 0.3, size * 0.3)


def pumpkin(p, x, y, s):
    p.setPen(QPen(C("#8a3d0c"), 1.2))
    p.setBrush(C("#f08a24"))
    for dx, w in ((-0.55, 0.55), (0.55, 0.55), (0, 0.62)):
        p.drawEllipse(QPointF(x + dx * s, y), w * s, 0.8 * s)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(C("#4f8a3a"))
    p.drawRoundedRect(QRectF(x - 0.14 * s, y - 1.15 * s, 0.28 * s, 0.45 * s), 2, 2)


def around(cx, cy, r, n, start=-90.0, sweep=360.0):
    for i in range(n):
        a = start + sweep * i / n
        yield (
            i,
            a,
            cx + r * math.cos(math.radians(a)),
            cy + r * math.sin(math.radians(a)),
        )


def band(p, cx, cy, r, w, colour):
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(C(colour), w))
    p.drawEllipse(QPointF(cx, cy), r, r)


RING_DIR = Path(__file__).resolve().parents[1] / "data" / "rings"
_RINGS: dict[str, QImage] = {}


def has_ring(kind: str) -> bool:
    return kind in ("glass", "pixel") or (RING_DIR / f"{kind}.webp").is_file()


def ring(p, kind, cx, cy, r):
    """The design round the medal: each season's own, modelled and lit in Blender (ring3d.py)."""
    if kind == "pixel":
        c = (
            r / 8.5
        )  # (cells in step with the picture: the ring reaches the same share of it at every size)
        p.save()
        p.setPen(Qt.PenStyle.NoPen)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        n = int(r * 1.5 / c) + 1
        for ix in range(-n, n + 1):
            for iy in range(-n, n + 1):
                px_, py_ = (ix + 0.5) * c, (iy + 0.5) * c
                d = math.hypot(px_, py_) / r
                if not 0.90 <= d <= 1.25:
                    continue
                lit = -(px_ + py_) / (math.hypot(px_, py_) * 1.414)
                if d > 1.17 or d < 0.96:
                    col = "#3a2a0c"
                else:
                    col = (
                        "#fff0a8"
                        if lit > 0.55
                        else (
                            "#f2d27a"
                            if lit > 0.1
                            else ("#d8b24c" if lit > -0.5 else "#a07a22")
                        )
                    )
                p.setBrush(C(col))
                p.drawRect(QRectF(cx + ix * c, cy + iy * c, c, c))
        for gx, gy in ((0, -1), (1, 0), (0, 1), (-1, 0)):  # four gems
            bx, by = (
                cx + round(gx * r * 1.07 / c) * c,
                cy + round(gy * r * 1.07 / c) * c,
            )
            for ix in range(-2, 2):
                for iy in range(-2, 2):
                    edge_ = ix in (-2, 1) or iy in (-2, 1)
                    if edge_ and ix in (-2, 1) and iy in (-2, 1):
                        continue
                    p.setBrush(
                        C(
                            "#0d3a52"
                            if edge_
                            else ("#bfeeff" if (ix, iy) == (-1, -1) else "#4fc3f7")
                        )
                    )
                    p.drawRect(QRectF(bx + ix * c, by + iy * c, c, c))
        p.restore()
        return
    if kind == "glass":  # a plain smooth ring in the card's own frosted glass
        wd = r * 0.26
        band_ = QPainterPath()
        band_.addEllipse(QPointF(cx, cy), r + wd / 2, r + wd / 2)
        hole = QPainterPath()
        hole.addEllipse(QPointF(cx, cy), r - wd / 2, r - wd / 2)
        band_ = band_.subtracted(hole)
        p.save()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(C("#9fb1bd"))
        p.drawPath(
            band_
        )  # the frosted body: the card's glass over the stream, kept solid on the picture's edge
        p.setClipPath(band_)
        tile(p, noise(70), cx - r - wd, cy - r - wd, 2 * (r + wd), 2 * (r + wd))
        g = QLinearGradient(cx - r, cy - r, cx + r, cy + r)
        g.setColorAt(0, C("#ffffff", 0.34))
        g.setColorAt(0.5, C("#ffffff", 0.06))
        g.setColorAt(1, C("#ffffff", 0.18))
        p.setBrush(g)
        p.drawPath(band_)
        p.setClipping(False)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(C("#ffffff", 0.8), 1.5))
        p.drawEllipse(QPointF(cx, cy), r + wd / 2, r + wd / 2)
        p.setPen(QPen(C("#ffffff", 0.55), 1.2))
        p.drawEllipse(QPointF(cx, cy), r - wd / 2, r - wd / 2)
        p.restore()
        return
    if kind not in _RINGS:
        _RINGS[kind] = QImage(str(RING_DIR / f"{kind}.webp"))
    img = _RINGS[kind]
    p.save()
    if kind == "neon":  # the tubes' light on the air round them
        p.setBrush(Qt.BrushStyle.NoBrush)
        for wd, al in ((34, 0.05), (24, 0.08), (15, 0.12), (8, 0.18)):
            p.setPen(QPen(C("#ff3df2", al), wd * r / 67))
            p.drawEllipse(QPointF(cx, cy), r, r)
    side = (
        r * 3.1
    )  # the model's centre line (radius 1 of 3.1) lies exactly on the picture's edge
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    p.drawImage(QRectF(cx - side / 2, cy - side / 2, side, side), img)
    p.restore()


# The card's own scene ------------------------------------------------------------------------------------
# for the seasons season_art has none for: the season's shape, tone on tone, at the far end
def festive(p, look, path, x, y, w, h, before):
    """The season's light in the card: a warm glow at its far end and soft lights, kept off the words."""
    from PySide6.QtGui import QRadialGradient

    acc = C(look.accent)
    edge = C(look.border_color)
    p.save()
    p.setClipPath(path)
    p.setPen(Qt.PenStyle.NoPen)
    if before:
        g = QRadialGradient(QPointF(x + w * 0.95, y + h * 0.55), w * 0.5)
        g.setColorAt(0, C(acc, 0.34))
        g.setColorAt(0.5, C(acc, 0.10))
        g.setColorAt(1, C(acc, 0.0))
        p.setBrush(g)
        p.drawRect(QRectF(x, y, w, h))
    else:
        rnd = random.Random(21)
        for i in range(16):
            fx = 0.56 + 0.44 * rnd.random() ** 0.7
            rr = rnd.uniform(3, 13) * (0.5 + fx - 0.5)
            c = (edge, acc, QColor("#ffffff"))[i % 3]
            p.setBrush(C(c, rnd.uniform(0.05, 0.14) * (fx - 0.45) * 2))
            p.drawEllipse(QPointF(x + w * fx, y + h * rnd.uniform(0.08, 0.92)), rr, rr)
        g = QLinearGradient(0, y + h * 0.72, 0, y + h)
        g.setColorAt(0, C(acc, 0.0))
        g.setColorAt(1, C(acc, 0.10))
        p.setBrush(g)
        p.drawRect(QRectF(x, y, w, h))
    p.restore()


_NOISE = {}


def noise(amax, seed=3, side=96):
    key = (amax, seed)
    if key not in _NOISE:
        rnd = random.Random(seed)
        im = QImage(side, side, QImage.Format.Format_ARGB32_Premultiplied)
        im.fill(0)
        for yy in range(side):
            for xx in range(side):
                a = int(rnd.random() ** 2 * amax)
                im.setPixelColor(xx, yy, QColor(255, 255, 255, a))
        _NOISE[key] = im
    return _NOISE[key]


def tile(p, im, x, y, w, h, scale=0.5):
    p.save()
    p.scale(scale, scale)
    yy = y / scale
    while yy < (y + h) / scale:
        xx = x / scale
        while xx < (x + w) / scale:
            p.drawImage(QPointF(xx, yy), im)
            xx += im.width()
        yy += im.height()
    p.restore()


def fade(p, look, x, y, w, h, start=None):
    clear_words_side(p, pane_colour(look), x, y, w, h, start)


def scene_classic(p, look, kind, path, x, y, w, h, start=None):
    rnd = random.Random(9)
    pane = pane_colour(look)
    acc = C(look.accent)
    p.save()
    p.setClipPath(path)
    p.setPen(Qt.PenStyle.NoPen)
    if (
        kind == "glass"
    ):  # frosted glass: a milky body, fine grain, frost grown in from its far end, a sheen across it
        p.fillRect(QRectF(x, y, w, h), C("#eef6fb", 0.20))
        tile(p, noise(70), x, y, w, h)
        for fx, wd, al in ((0.58, 54, 0.10), (0.70, 16, 0.08)):
            q = QPainterPath()
            bx = x + w * fx
            q.moveTo(bx + 60, y)
            q.lineTo(bx + 60 + wd, y)
            q.lineTo(bx + wd - 20, y + h)
            q.lineTo(bx - 20, y + h)
            q.closeSubpath()
            p.setBrush(C("#ffffff", al))
            p.drawPath(q)
        for sx, sy, ang in (
            (1.0, 0.15, 200),
            (1.0, 0.62, 170),
            (0.93, 1.0, 250),
            (0.80, 1.0, 275),
            (1.0, 0.95, 215),
            (0.86, 0.0, 100),
        ):
            ox, oy = x + w * sx, y + h * sy
            for bnum in range(7):
                a = math.radians(ang + rnd.uniform(-48, 48))
                ln = rnd.uniform(22, 62)
                ex, ey = ox + math.cos(a) * ln, oy - math.sin(a) * ln
                p.setPen(
                    QPen(
                        C("#ffffff", 0.5),
                        1.4,
                        Qt.PenStyle.SolidLine,
                        Qt.PenCapStyle.RoundCap,
                    )
                )
                p.drawLine(QPointF(ox, oy), QPointF(ex, ey))
                for t in (0.45, 0.7):
                    mx, my = ox + (ex - ox) * t, oy + (ey - oy) * t
                    for sd in (-1, 1):
                        b = a + sd * 0.9
                        p.setPen(
                            QPen(
                                C("#ffffff", 0.38),
                                1.0,
                                Qt.PenStyle.SolidLine,
                                Qt.PenCapStyle.RoundCap,
                            )
                        )
                        p.drawLine(
                            QPointF(mx, my),
                            QPointF(
                                mx + math.cos(b) * ln * 0.22,
                                my - math.sin(b) * ln * 0.22,
                            ),
                        )
        p.setPen(QPen(C("#ffffff", 0.55), 1.6))
        p.drawLine(QPointF(x + 60, y + 3), QPointF(x + w - 24, y + 3))
    elif kind == "plain":  # brushed steel, a cross-hatched plate at its far end
        for i in range(int(h / 2.5)):
            yy = y + i * 2.5 + rnd.uniform(0, 1)
            p.setPen(QPen(C("#ffffff", rnd.uniform(0.015, 0.06)), 1))
            p.drawLine(QPointF(x, yy), QPointF(x + w, yy))
        g = QLinearGradient(x + w * 0.45, y, x + w * 0.9, y + h)
        g.setColorAt(0, C("#ffffff", 0.0))
        g.setColorAt(0.5, C("#ffffff", 0.07))
        g.setColorAt(1, C("#ffffff", 0.0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(g)
        p.drawRect(QRectF(x, y, w, h))
        p.setPen(QPen(C("#ffffff", 0.13), 1.2))
        xx = x + w * 0.60
        while xx < x + w + h:
            p.drawLine(QPointF(xx, y + h), QPointF(xx + h, y))
            p.drawLine(QPointF(xx, y), QPointF(xx + h, y + h))
            xx += 13
        fade(p, look, x, y, w, h, start)
        p.setPen(QPen(C("#ffffff", 0.5), 2))
        p.drawLine(QPointF(x + w - 10, y + 14), QPointF(x + w - 10, y + h - 14))
    elif kind == "clean":  # paper: quiet rings and a dot grid in the look's green
        cx_, cy_ = x + w * 0.98, y + h * 1.05
        p.setBrush(Qt.BrushStyle.NoBrush)
        for i, rr in enumerate(range(34, 300, 26)):
            p.setPen(
                QPen(C(acc, 0.30 if i % 3 == 0 else 0.16), 2.4 if i % 3 == 0 else 1.4)
            )
            p.drawEllipse(QPointF(cx_, cy_), rr, rr)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(C(acc, 0.22))
        gx = x + w * 0.55
        while gx < x + w:
            gy = y + 10
            while gy < y + h * 0.5:
                p.drawEllipse(QPointF(gx, gy), 1.6, 1.6)
                gy += 13
            gx += 13
        p.setBrush(C(acc, 0.85))
        p.drawEllipse(QPointF(x + w * 0.9, y + h * 0.24), 7, 7)
        fade(p, look, x, y, w, h, start)
    elif kind == "neon":  # a neon sun over a grid running to the horizon
        hz = y + h * 0.66
        sx_, r_ = x + w * 0.83, h * 0.40
        sun = QPainterPath()
        sun.addEllipse(QPointF(sx_, hz), r_, r_)
        g = QLinearGradient(0, hz - r_, 0, hz)
        g.setColorAt(0, C("#ffd23a", 0.9))
        g.setColorAt(1, C("#ff3df2", 0.9))
        p.save()
        p.setClipPath(sun.intersected(path))
        p.setClipRect(QRectF(x, y, w, hz - y), Qt.ClipOperation.IntersectClip)
        p.fillRect(QRectF(x, y, w, h), g)
        for i in range(5):
            p.fillRect(QRectF(x, hz - 6 - i * 9.5, w, 2.0 + (4 - i) * 0.6), pane)
        p.restore()
        p.fillRect(QRectF(x, hz, w, y + h - hz), C("#12002a", 0.55))
        p.setPen(QPen(C("#7df9ff", 0.75), 1.3))
        p.drawLine(QPointF(x + w * 0.5, hz), QPointF(x + w, hz))
        p.setPen(QPen(C("#ff3df2", 0.6), 1.1))
        for i in range(1, 6):
            yy = hz + (y + h - hz) * (i / 5) ** 1.7
            p.drawLine(QPointF(x + w * 0.5, yy), QPointF(x + w, yy))
        for i in range(-9, 10):
            p.drawLine(QPointF(sx_ + i * 9, hz), QPointF(sx_ + i * 60, y + h))
        p.setPen(Qt.PenStyle.NoPen)
        for i in range(16):
            p.setBrush(C("#ffffff", rnd.uniform(0.3, 0.8)))
            p.drawEllipse(
                QPointF(
                    x + w * rnd.uniform(0.56, 0.99), y + h * rnd.uniform(0.05, 0.4)
                ),
                1.1,
                1.1,
            )
        fade(p, look, x, y, w, h, start)
    elif kind == "cozy":  # knitted wool, a fair-isle band, firelight
        cream = C("#ffe9c9")
        for row in range(int(h / 11) + 1):
            for col in range(int(w * 0.5 / 11) + 1):
                bx, by = x + w * 0.5 + col * 11, y + row * 11
                p.setPen(
                    QPen(
                        C(cream, 0.13),
                        2.2,
                        Qt.PenStyle.SolidLine,
                        Qt.PenCapStyle.RoundCap,
                    )
                )
                p.drawLine(QPointF(bx, by), QPointF(bx + 4.5, by + 8))
                p.drawLine(QPointF(bx + 9, by), QPointF(bx + 4.5, by + 8))
        p.setPen(Qt.PenStyle.NoPen)
        by = y + h * 0.5
        bx = x + w * 0.5
        i = 0
        while bx < x + w + 20:
            d = QPainterPath()
            d.moveTo(bx, by - 13)
            d.lineTo(bx + 11, by)
            d.lineTo(bx, by + 13)
            d.lineTo(bx - 11, by)
            d.closeSubpath()
            p.setBrush(C("#ffe9c9" if i % 2 else "#f2a65a", 0.42))
            p.drawPath(d)
            p.setBrush(C("#7a2e1c", 0.55))
            p.drawEllipse(QPointF(bx, by), 3, 3)
            bx += 26
            i += 1
        for dy in (-21, 21):
            p.fillRect(QRectF(x + w * 0.5, by + dy - 1.5, w, 3), C("#ffe9c9", 0.28))
        fade(p, look, x, y, w, h, start)
    elif kind == "village-post":  # old wood, a postmark stamped at its far end
        for i in range(11):
            yy = y + h * (i + 0.5) / 11
            q = QPainterPath()
            q.moveTo(x, yy)
            xx = x
            while xx < x + w:
                q.cubicTo(
                    xx + 30,
                    yy + rnd.uniform(-5, 5),
                    xx + 60,
                    yy + rnd.uniform(-5, 5),
                    xx + 90,
                    yy + rnd.uniform(-2, 2),
                )
                xx += 90
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(
                QPen(C("#000000" if i % 2 else "#d8b24c", 0.20 if i % 2 else 0.09), 1.4)
            )
            p.drawPath(q)
        gold = C("#d8b24c")
        cx_, cy_, rr = x + w * 0.87, y + h * 0.5, h * 0.36
        p.setPen(QPen(C(gold, 0.5), 2.4))
        p.drawEllipse(QPointF(cx_, cy_), rr, rr)
        p.setPen(QPen(C(gold, 0.4), 1.2))
        p.drawEllipse(QPointF(cx_, cy_), rr - 7, rr - 7)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(C(gold, 0.5))
        p.drawPath(star(cx_, cy_, rr * 0.42))
        for i in range(4):
            yy = cy_ - 18 + i * 12
            q = QPainterPath()
            q.moveTo(cx_ - rr - 78, yy)
            for k_ in range(5):
                bx = cx_ - rr - 78 + k_ * 16
                q.cubicTo(bx + 4, yy - 5, bx + 12, yy + 5, bx + 16, yy)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(C(gold, 0.4), 1.8))
            p.drawPath(q)
    elif kind == "pixel":  # a pixel-art night: stars, a moon, stepped hills and pines
        c = 5.0
        gx0 = x + math.floor(w * 0.50 / c) * c
        cols = int((x + w - gx0) / c) + 1
        p.setPen(Qt.PenStyle.NoPen)
        for i in range(26):
            sx_, sy_ = (
                gx0 + rnd.randrange(cols) * c,
                y + rnd.randrange(int(h * 0.55 / c)) * c,
            )
            p.setBrush(C("#ffd866" if i % 3 else "#ffffff", 0.9 if i % 4 == 0 else 0.5))
            p.drawRect(
                QRectF(sx_, sy_, c * (0.6 if i % 4 else 1), c * (0.6 if i % 4 else 1))
            )
        mx, my = gx0 + (cols - 9) * c, y + c * 3
        for iy in range(6):
            for ix in range(6):
                if math.hypot(ix - 2.5, iy - 2.5) < 3.1:
                    p.setBrush(C("#fff2b0" if ix + iy < 6 else "#e8c95a"))
                    p.drawRect(QRectF(mx + ix * c, my + iy * c, c, c))
        for layer, (col, base, amp, ph) in enumerate(
            (
                ("#12301f", 0.46, 0.16, 0.5),
                ("#1c4a2e", 0.30, 0.12, 2.1),
                ("#2a6b40", 0.16, 0.07, 4.0),
            )
        ):
            for i in range(cols):
                hh = h * (
                    base
                    + amp * math.sin(i * 0.21 + ph)
                    + amp * 0.4 * math.sin(i * 0.53 + ph)
                )
                hh = math.floor(hh / c) * c
                p.setBrush(C(col))
                p.drawRect(QRectF(gx0 + i * c, y + h - hh, c, hh))
        for i, (fx, tall) in enumerate(
            ((0.62, 7), (0.71, 10), (0.80, 6), (0.88, 11), (0.95, 8))
        ):
            bx = x + math.floor(w * fx / c) * c
            by = y + h - math.floor(h * 0.14 / c) * c
            p.setBrush(C("#5a3a1c"))
            p.drawRect(QRectF(bx, by - c, c, c * 2))
            for row in range(tall):
                half = (row // 2) + 1 if row % 2 == 0 else (row // 2)
                p.setBrush(C("#3fa35c" if row % 2 == 0 else "#2f8a4a"))
                p.drawRect(
                    QRectF(
                        bx - half * c, by - c - (tall - row) * c, (2 * half + 1) * c, c
                    )
                )
            p.setBrush(C("#ffd866"))
            p.drawRect(QRectF(bx, by - c - (tall + 1) * c, c, c))
        fade(p, look, x, y, w, h, start)
    p.restore()


def scene2(p, look, kind, path, x, y, w, h, start=None):
    """The look's scene in the bar (clipped to path). start: where the words end; past the bar's middle the scene's
    shapes are drawn on a layer and wiped away under the words, so a long name never has a shape behind it."""
    if start is None or start <= x + w * 0.5:
        _scene_whole(p, look, kind, path, x, y, w, h, start)
        return
    device = p.device()
    layer = QImage(
        device.width(), device.height(), QImage.Format.Format_ARGB32_Premultiplied
    )
    layer.fill(Qt.GlobalColor.transparent)
    lp = QPainter(layer)
    lp.setRenderHints(p.renderHints())
    lp.setTransform(p.deviceTransform())
    _scene_whole(lp, look, kind, path, x, y, w, h, start)
    lp.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationOut)
    end = min(start + 40.0, x + w)
    wipe = QLinearGradient(
        QPointF(x + w * 0.4, 0), QPointF(max(end, x + w * 0.5 + 1), 0)
    )
    span = max(end, x + w * 0.5 + 1) - (x + w * 0.4)
    wipe.setColorAt(0.0, C("#000000", 0.0))
    wipe.setColorAt(min(0.98, w * 0.1 / span), C("#000000", 0.92))
    wipe.setColorAt(
        max(
            min(0.98, w * 0.1 / span) + 0.001, min(0.999, (start - x - w * 0.4) / span)
        ),
        C("#000000", 0.92),
    )
    wipe.setColorAt(1.0, C("#000000", 0.0))
    lp.setClipPath(path)
    lp.fillRect(QRectF(x + w * 0.4, y, span, h), wipe)
    lp.end()
    p.save()
    p.resetTransform()
    p.drawImage(0, 0, layer)
    p.restore()


def _scene_whole(p, look, kind, path, x, y, w, h, start=None):
    if kind in ("glass", "plain", "clean", "village-post", "pixel", "neon", "cozy"):
        if kind in ("neon", "cozy"):
            festive(p, look, path, x, y, w, h, True)
        scene_classic(p, look, kind, path, x, y, w, h, start)
        return
    festive(p, look, path, x, y, w, h, True)
    _scene2(p, look, kind, path, x, y, w, h, start)
    if kind == "canopy":  # vines hanging from the canopy over the card's far end
        random.Random(4)
        p.save()
        p.setClipPath(path)
        for fx, ln in ((0.80, 0.30), (0.86, 0.52), (0.915, 0.28), (0.965, 0.6)):
            vx = x + w * fx
            n = int(h * ln / 9)
            for i in range(n):
                yy = y + i * 9
                sway = math.sin(i * 0.55 + fx * 9) * 5
                p.setPen(QPen(C("#2f9c64", 0.55), 1.6))
                p.drawLine(
                    QPointF(vx + math.sin((i - 1) * 0.55 + fx * 9) * 5, yy - 9),
                    QPointF(vx + sway, yy),
                )
                put(
                    p,
                    vx + sway + (5 if i % 2 else -5),
                    yy,
                    25 if i % 2 else 155,
                    6.5,
                    leaf_path(),
                    C("#4fd68d" if i % 2 else "#2f9c64", 0.6),
                )
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(C("#ffe27a", 0.25))
            p.drawEllipse(QPointF(vx, y + h * ln + 6), 7, 7)
            p.setBrush(C("#fff2b0", 0.95))
            p.drawEllipse(QPointF(vx, y + h * ln + 6), 2.6, 2.6)
        p.restore()
    festive(p, look, path, x, y, w, h, False)


def _scene2(p, look, kind, path, x, y, w, h, start=None):
    if kind in ("canopy", "christmas", "winter", "valentines"):
        p.save()
        p.setClipPath(path)
        scene(p, kind, x, y, w, h)
        clear_words_side(p, pane_colour(look), x, y, w, h, start)
        p.restore()
        return
    pane = pane_colour(look)
    acc = C(look.accent)
    tone = _mix(acc, pane, 0.22)
    tone2 = _mix(acc, pane, 0.34)
    random.Random(5)
    p.save()
    p.setClipPath(path)
    p.setPen(Qt.PenStyle.NoPen)
    spots = [
        (0.97, 0.80, 44),
        (0.88, 0.30, 26),
        (0.80, 0.86, 30),
        (0.72, 0.42, 16),
        (0.94, 0.12, 15),
        (0.64, 0.84, 13),
    ]
    for i, (fx, fy, s) in enumerate(spots):
        cx_, cy_ = x + w * fx, y + h * fy
        col = tone2 if i % 2 == 0 else tone
        if kind == "spring":
            flower(p, cx_, cy_, s * 0.8, col, pane, i * 23)
        elif kind == "easter":
            put(p, cx_, cy_, (i * 37) % 50 - 25, s * 0.62, egg_path(), col)
        elif kind == "summer":
            if i == 0:
                p.setBrush(tone2)
                p.drawEllipse(QPointF(x + w * 0.93, y + h * 0.95), 46, 46)
                for k in range(9):
                    a = math.radians(180 + k * 22.5)
                    p.setPen(
                        QPen(tone2, 5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
                    )
                    p.drawLine(
                        QPointF(
                            x + w * 0.93 + math.cos(a) * 58,
                            y + h * 0.95 + math.sin(a) * 58,
                        ),
                        QPointF(
                            x + w * 0.93 + math.cos(a) * 76,
                            y + h * 0.95 + math.sin(a) * 76,
                        ),
                    )
                p.setPen(Qt.PenStyle.NoPen)
        elif kind in ("fall", "thanksgiving"):
            put(p, cx_, cy_, i * 61, s * 0.62, leaf_path(0.62), col)
        elif kind == "black-history":
            if i < 3:
                for k, c in enumerate(("#d23a3a", "#ffd866", "#2f9a55")):
                    q = QPainterPath()
                    bx = x + w * (0.875 + 0.04 * k)
                    q.moveTo(bx + 34, y)
                    q.lineTo(bx + 52, y)
                    q.lineTo(bx + 18, y + h)
                    q.lineTo(bx, y + h)
                    q.closeSubpath()
                    p.setBrush(_mix(C(c), pane, 0.38))
                    p.drawPath(q)
        elif kind == "veterans":
            p.setBrush(col)
            p.drawPath(star(cx_, cy_, s * 0.55))
        elif kind == "halloween":
            if i == 0:
                p.setBrush(tone2)
                p.drawEllipse(QPointF(x + w * 0.9, y + h * 0.3), 26, 26)
                p.setBrush(pane)
                p.drawEllipse(QPointF(x + w * 0.9 + 10, y + h * 0.3 - 6), 22, 22)
            else:
                put(p, cx_, cy_, 0, s * 0.35, sparkle_path(), col)
        elif kind == "new-year":
            put(p, cx_, cy_, 0, s * 0.5, sparkle_path(), col)
    p.restore()
    p.save()
    p.setClipPath(path)
    clear_words_side(p, pane, x, y, w, h, start)
    p.restore()


# The four drawn scenes and the pieces they share --------------------------------------------------------

BARS = {
    "christmas": "candy",
    "winter": "ice",
    "valentines": "heart",
}  # a season's own progress bar


def _c(colour: str, alpha: float = 1.0):
    c = QColor(colour)
    c.setAlphaF(alpha)
    return c


def _mix(a, b, share: float):
    return QColor(
        round(a.red() * share + b.red() * (1 - share)),
        round(a.green() * share + b.green() * (1 - share)),
        round(a.blue() * share + b.blue() * (1 - share)),
    )


def pane_colour(look: style.Style):
    return style.qcolor(look.gradient[0]) if look.gradient else style.qcolor(look.card)


def heart(cx: float, cy: float, size: float):
    """A heart `size` wide, centred."""
    s = size / 2
    path = QPainterPath()
    path.moveTo(QPointF(cx, cy + s * 0.95))
    path.cubicTo(
        QPointF(cx - s * 1.5, cy - s * 0.05),
        QPointF(cx - s * 0.85, cy - s * 1.25),
        QPointF(cx, cy - s * 0.35),
    )
    path.cubicTo(
        QPointF(cx + s * 0.85, cy - s * 1.25),
        QPointF(cx + s * 1.5, cy - s * 0.05),
        QPointF(cx, cy + s * 0.95),
    )
    return path


# Round a viewer's picture --------------------------------------------------------------------------------


# The progress bar ----------------------------------------------------------------------------------------


def bar(p, season, grown, radius: float, accent) -> None:
    """The filled part of a progress bar, in the season (drawn over its plain fill)."""
    kind = BARS.get(getattr(season, "id", ""), "")
    if not kind:
        return
    shape = QPainterPath()
    shape.addRoundedRect(grown, radius, radius)
    p.save()
    if kind == "candy":  # candy cane: white stripes on the slant
        p.setClipPath(shape)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(_c("#ffffff", 0.92))
        h = grown.height()
        at = grown.left() - h
        while at < grown.right() + h:
            stripe = QPainterPath()
            stripe.moveTo(QPointF(at, grown.bottom()))
            stripe.lineTo(QPointF(at + h * 0.8, grown.bottom()))
            stripe.lineTo(QPointF(at + h * 1.8, grown.top()))
            stripe.lineTo(QPointF(at + h, grown.top()))
            stripe.closeSubpath()
            p.drawPath(stripe)
            at += h * 1.9
    elif kind == "ice":  # ice: a light line along its top, a bright tip
        p.setClipPath(shape)
        p.fillRect(
            QRectF(grown.left(), grown.top(), grown.width(), grown.height() * 0.42),
            _c("#ffffff", 0.45),
        )
        p.fillRect(
            QRectF(
                grown.right() - grown.height() * 1.2,
                grown.top(),
                grown.height() * 1.2,
                grown.height(),
            ),
            _c("#ffffff", 0.5),
        )
    elif kind == "heart":  # a heart rides the bar's tip
        size = grown.height() * 2.3
        p.setPen(QPen(_c("#8f1238"), 1.3))
        p.setBrush(_c("#ffe3ec"))
        p.drawPath(heart(grown.right() - 1, grown.center().y() + 0.5, size))
    p.restore()


# Inside the card -----------------------------------------------------------------------------------------


def scene(p, kind: str, x: float, y: float, w: float, h: float) -> None:
    """The look's own scene, drawn into the card's pane in shades of the pane itself (the painter is clipped to
    the card): the words stay the brightest thing on it. kind: a season's id, or "canopy" (the everyday look)."""
    painter = _SCENES.get(kind)
    if painter is not None:
        p.save()
        painter(p, x, y, w, h, random.Random(int(w) * 13 + int(h)))
        p.restore()


def clear_words_side(
    p, pane, x: float, y: float, w: float, h: float, start: float | None = None
) -> None:
    """(user 2026-12-24: "each piece and design is fighting for a space") the scene keeps to the card's right
    end: the pane's own colour is laid back over it, solid where the words are, thinning out to the right."""
    solid = QColor(pane)
    solid.setAlpha(255)
    clear = QColor(pane)
    clear.setAlpha(0)
    a = max(
        x + w * SCENE_FROM, start or 0.0
    )  # (never under the words: a long name pushes the scene along)
    b = max(x + w * SCENE_FULL, a + w * 0.2)
    fade = QLinearGradient(QPointF(a, 0), QPointF(b, 0))
    fade.setColorAt(0.0, solid)
    fade.setColorAt(1.0, clear)
    p.fillRect(QRectF(x, y, w, h), fade)


SCENE_FROM, SCENE_FULL = (
    0.66,
    0.97,
)  # where the scene starts to show, and where it shows in full


def _dots(
    p,
    rnd,
    x,
    y,
    w,
    h,
    count: int,
    colour: str,
    alpha: float,
    low: float = 1.4,
    high: float = 2.8,
) -> None:
    p.setPen(Qt.PenStyle.NoPen)
    for _ in range(count):
        p.setBrush(_c(colour, alpha * rnd.uniform(0.6, 1.0)))
        r = rnd.uniform(low, high)
        p.drawEllipse(
            QPointF(
                rnd.uniform(x + 8, x + w - 8), rnd.uniform(y + h * 0.18, y + h - 8)
            ),
            r,
            r,
        )


def _pine(
    p, cx: float, base: float, tall: float, colour: str, snow: float = 0.0
) -> None:
    """A pine in three tiers, a little snow on each."""
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(_c(colour))
    p.drawRect(QRectF(cx - tall * 0.035, base - tall * 0.12, tall * 0.07, tall * 0.12))
    for k in range(3):
        top = base - tall + k * tall * 0.26
        foot = base - tall * 0.10 - (2 - k) * tall * 0.20
        half = tall * (0.17 + 0.09 * k)
        tier = QPainterPath()
        tier.moveTo(QPointF(cx, top))
        tier.lineTo(QPointF(cx + half, foot))
        tier.lineTo(QPointF(cx - half, foot))
        tier.closeSubpath()
        p.setBrush(_c(colour))
        p.drawPath(tier)
        if snow:
            cap = QPainterPath()
            cap.moveTo(QPointF(cx, top))
            cap.lineTo(QPointF(cx + half * 0.42, top + (foot - top) * 0.42))
            cap.quadTo(
                QPointF(cx, top + (foot - top) * 0.30),
                QPointF(cx - half * 0.42, top + (foot - top) * 0.42),
            )
            cap.closeSubpath()
            p.setBrush(_c("#ffffff", snow))
            p.drawPath(cap)


def _hill(
    p, x: float, w: float, foot: float, top: float, lean: float, colour: str
) -> None:
    hill = QPainterPath()
    hill.moveTo(QPointF(x, foot))
    hill.lineTo(QPointF(x, top + (foot - top) * (0.55 + lean)))
    hill.cubicTo(
        QPointF(x + w * 0.3, top - (foot - top) * 0.25),
        QPointF(x + w * 0.62, top + (foot - top) * 0.9),
        QPointF(x + w, top + (foot - top) * (0.35 - lean)),
    )
    hill.lineTo(QPointF(x + w, foot))
    hill.closeSubpath()
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(_c(colour))
    p.drawPath(hill)


def _scene_christmas(p, x, y, w, h, rnd) -> None:
    """A pine wood on a snowy rise at the card's foot, a gold star on the tallest tree, snow falling."""
    foot = y + h
    _hill(p, x, w, foot, foot - h * 0.20, 0.10, "#143a2b")
    spots = [0.50, 0.59, 0.66, 0.75, 0.83, 0.90, 0.965]
    talls = [0.26, 0.38, 0.30, 0.50, 0.34, 0.42, 0.28]
    for i, (sx, tall) in enumerate(zip(spots, talls)):
        _pine(
            p,
            x + w * sx,
            foot - h * (0.035 + 0.05 * (i % 2)),
            h * tall,
            "#184a33" if i % 2 else "#1c563b",
            0.22,
        )
    cx, cy = x + w * spots[3], foot - h * 0.035 - h * talls[3] - 5
    p.setBrush(_c("#ffd866", 0.8))
    p.drawPath(star(cx, cy, 8.5))
    _hill(p, x, w, foot, foot - h * 0.09, -0.12, "#1a4a35")
    p.setBrush(_c("#ffffff", 0.16))
    p.drawEllipse(QPointF(x + w * 0.3, foot + h * 0.02), w * 0.5, h * 0.06)


def _scene_winter(p, x, y, w, h, rnd) -> None:
    """Snowy hills under a pale moon, a few pines, snow falling."""
    foot = y + h
    p.setPen(Qt.PenStyle.NoPen)
    mx, my, mr = x + w * 0.86, y + h * 0.40, h * 0.13
    p.setBrush(_c("#cfe9ff", 0.06))
    p.drawEllipse(QPointF(mx, my), mr * 1.5, mr * 1.5)
    p.setBrush(_c("#e6f4ff", 0.20))
    p.drawEllipse(QPointF(mx, my), mr, mr)
    _hill(p, x, w, foot, foot - h * 0.26, 0.12, "#16305a")
    for sx, tall in ((0.56, 0.24), (0.63, 0.32), (0.70, 0.22)):
        _pine(p, x + w * sx, foot - h * 0.13, h * tall, "#1d3f6e", 0.3)
    _hill(p, x, w, foot, foot - h * 0.15, -0.14, "#1f4276")
    _hill(p, x + w * 0.35, w * 0.65, foot, foot - h * 0.08, 0.05, "#2a5593")


def _scene_valentines(p, x, y, w, h, rnd) -> None:
    """Heart balloons drifting up the card's right side, each on its string."""
    foot = y + h
    for sx, sy, size, colour in (
        (0.62, 0.62, 0.26, "#4a1530"),
        (0.74, 0.44, 0.36, "#5c1a3a"),
        (0.88, 0.58, 0.30, "#6e2046"),
        (0.95, 0.34, 0.20, "#4a1530"),
        (0.52, 0.80, 0.16, "#5c1a3a"),
    ):
        cx, cy, s = x + w * sx, y + h * sy, h * size
        string = QPainterPath()
        string.moveTo(QPointF(cx, cy + s * 0.46))
        string.cubicTo(
            QPointF(cx - s * 0.2, cy + s),
            QPointF(cx + s * 0.2, cy + s * 1.3),
            QPointF(cx, foot + 4),
        )
        p.setPen(QPen(_c("#ff9ebb", 0.28), 1.3))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(string)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(_c(colour))
        p.drawPath(heart(cx, cy, s))
        p.setBrush(_c("#ffffff", 0.13))
        p.drawEllipse(QPointF(cx - s * 0.2, cy - s * 0.16), s * 0.09, s * 0.13)


def _scene_canopy(p, x, y, w, h, rnd) -> None:
    """Night Canopy: broad leaves reaching in from the card's lower right, fireflies among them."""
    ox, oy = x + w + h * 0.06, y + h + h * 0.10
    for deg, long, colour in (
        (196, 0.95, "#22352c"),
        (222, 1.10, "#294036"),
        (246, 0.92, "#22352c"),
        (208, 0.62, "#30493e"),
        (234, 0.70, "#30493e"),
        (262, 0.60, "#294036"),
    ):
        a = math.radians(deg)
        length = h * long
        tx, ty = ox + math.cos(a) * length, oy + math.sin(a) * length
        nx, ny = -math.sin(a), math.cos(a)
        wide = length * 0.20
        mx, my = ox + math.cos(a) * length * 0.5, oy + math.sin(a) * length * 0.5
        leaf = QPainterPath()
        leaf.moveTo(QPointF(ox, oy))
        leaf.quadTo(QPointF(mx + nx * wide, my + ny * wide), QPointF(tx, ty))
        leaf.quadTo(QPointF(mx - nx * wide, my - ny * wide), QPointF(ox, oy))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(_c(colour))
        p.drawPath(leaf)
        p.setPen(QPen(_c("#1a2520", 0.9), 1.2))
        p.drawLine(QPointF(ox, oy), QPointF(tx, ty))
    p.setPen(Qt.PenStyle.NoPen)
    for _ in range(max(4, int(w / 110))):
        fx, fy = (
            rnd.uniform(x + w * 0.45, x + w - 14),
            rnd.uniform(y + h * 0.30, y + h - 14),
        )
        p.setBrush(_c("#f4cc63", 0.16))
        p.drawEllipse(QPointF(fx, fy), 6.0, 6.0)
        p.setBrush(_c("#ffe08a", 0.85))
        p.drawEllipse(QPointF(fx, fy), 2.0, 2.0)


def star(cx: float, cy: float, r: float):
    path = QPainterPath()
    for i in range(10):
        a = -math.pi / 2 + i * math.pi / 5
        rr = r if i % 2 == 0 else r * 0.45
        pt = QPointF(cx + math.cos(a) * rr, cy + math.sin(a) * rr)
        path.moveTo(pt) if i == 0 else path.lineTo(pt)
    path.closeSubpath()
    return path


_SCENES = {
    "christmas": _scene_christmas,
    "winter": _scene_winter,
    "valentines": _scene_valentines,
    "canopy": _scene_canopy,
}
