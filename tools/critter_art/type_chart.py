"""Draws the Village Critter type chart from sprigcast.critter_types: who is strong against whom, with the type
icons. Run: QT_QPA_PLATFORM=offscreen PYTHONPATH=src python tools/critter_art/type_chart.py out.png"""
from __future__ import annotations

import sys

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QGuiApplication, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

from sprigcast import critter_types as ct

BACK, CARD, TEXT, SOFT = "#161d1a", "#1f2925", "#f2f7f3", "#a9b8b0"
GOOD, BAD = "#4fd88f", "#f0705f"


def font(px: int, bold: bool = False) -> QFont:
    f = QFont("DejaVu Sans")
    f.setPixelSize(px)
    f.setBold(bold)
    return f


def draw(path: str) -> None:
    app = QGuiApplication.instance() or QGuiApplication([])  # noqa: F841
    icons = {t: QSvgRenderer(str(ct.icon(t))) for t in ct.TYPES}
    cell, left, top = 132, 250, 250
    grid = cell * 7
    wide, tall = left + grid + 60 + 760 + 60, top + grid + 120
    img = QImage(wide, tall, QImage.Format_ARGB32)
    img.fill(QColor(BACK))
    d = QPainter(img)
    d.setRenderHint(QPainter.Antialiasing)
    d.setPen(QColor(TEXT))
    d.setFont(font(46, True))
    d.drawText(QRectF(60, 34, wide - 120, 60), Qt.AlignLeft | Qt.AlignVCenter, "Village Critter Types")
    d.setFont(font(22))
    d.setPen(QColor(SOFT))
    d.drawText(QRectF(60, 96, wide - 120, 34), Qt.AlignLeft | Qt.AlignVCenter,
               "Every type is strong against two types and weak to two types.")
    d.setFont(font(20, True))
    d.drawText(QRectF(left, 140, grid, 30), Qt.AlignCenter, "DEFENDING TYPE")
    d.save()
    d.translate(34, top + grid / 2)
    d.rotate(-90)
    d.drawText(QRectF(-grid / 2, -15, grid, 30), Qt.AlignCenter, "ATTACKING TYPE")
    d.restore()
    for i, t in enumerate(ct.TYPES):
        icons[t].render(d, QRectF(left + i * cell + 34, 180, 56, 56))
        icons[t].render(d, QRectF(68, top + i * cell + 34, 56, 56))
        d.setPen(QColor(TEXT))
        d.setFont(font(24, True))
        d.drawText(QRectF(134, top + i * cell, 110, cell), Qt.AlignLeft | Qt.AlignVCenter, t)
    for r, a in enumerate(ct.TYPES):
        for c, b in enumerate(ct.TYPES):
            box = QRectF(left + c * cell + 4, top + r * cell + 4, cell - 8, cell - 8)
            strong, weak = b in ct.STRONG[a], a in ct.STRONG[b]
            d.setPen(Qt.NoPen)
            d.setBrush(QColor(GOOD if strong else BAD if weak else CARD))
            d.drawRoundedRect(box, 14, 14)
            if strong or weak:
                d.setPen(QColor("#07130d" if strong else "#2a0b07"))
                d.setFont(font(22, True))
                d.drawText(box, Qt.AlignCenter, "Strong" if strong else "Weak")
            else:
                d.setPen(QColor(SOFT))
                d.setFont(font(19))
                d.drawText(box, Qt.AlignCenter, "Neutral")
    # the key under the grid
    y = top + grid + 36
    for x, color, words in ((left, GOOD, "Strong: the attacker wins the matchup"),
                            (left + 450, BAD, "Weak: the attacker loses it"),
                            (left + 800, "#3a4741", "Neutral: an even matchup")):
        d.setPen(Qt.NoPen)
        d.setBrush(QColor(color))
        d.drawRoundedRect(QRectF(x, y, 30, 30), 8, 8)
        d.setPen(QColor(SOFT))
        d.setFont(font(20))
        d.drawText(QRectF(x + 40, y - 4, 400, 38), Qt.AlignLeft | Qt.AlignVCenter, words)
    # one card per type on the right
    x0, card = left + grid + 60, (grid + 74) / 7
    for i, t in enumerate(ct.TYPES):
        box = QRectF(x0, 176 + i * card, 760, card - 10)
        d.setPen(Qt.NoPen)
        d.setBrush(QColor(CARD))
        d.drawRoundedRect(box, 16, 16)
        icons[t].render(d, QRectF(box.x() + 16, box.y() + (box.height() - 60) / 2, 60, 60))
        d.setPen(QColor(TEXT))
        d.setFont(font(26, True))
        d.drawText(QRectF(box.x() + 92, box.y() + 8, 130, 34), Qt.AlignLeft | Qt.AlignVCenter, t)
        for row, (label, color, kinds) in enumerate((("Strong against", GOOD, ct.STRONG[t]), ("Weak to", BAD, ct.WEAK[t]),
                                                     ("Neutral", SOFT, ct.neutral_to(t)))):
            yy = box.y() + 8 + row * 34
            d.setPen(QColor(color))
            d.setFont(font(18, True))
            d.drawText(QRectF(box.x() + 232, yy, 160, 32), Qt.AlignLeft | Qt.AlignVCenter, label)
            for k, other in enumerate(kinds):
                xx = box.x() + 398 + k * 118
                icons[other].render(d, QRectF(xx, yy + 1, 30, 30))
                d.setPen(QColor(TEXT))
                d.setFont(font(19))
                d.drawText(QRectF(xx + 38, yy, 80, 32), Qt.AlignLeft | Qt.AlignVCenter, other)
        d.setPen(QColor(SOFT))
        d.setFont(font(15))
        d.drawText(QRectF(box.x() + 92, box.y() + box.height() - 28, 660, 22), Qt.AlignLeft | Qt.AlignVCenter,
                   "  ".join(ct.REASONS[(t, other)] for other in ct.STRONG[t]))
    d.end()
    img.save(path)


if __name__ == "__main__":
    draw(sys.argv[1])
