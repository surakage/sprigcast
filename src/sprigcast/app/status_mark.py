"""The coloured mark before a status word (the header pill, the Status drop-down's rows): a round dot, or in
Color-Blind friendly a mark that says it without the colour (user 2026-12-24 "along with the accessibility and
color blind mode", Petal: "every status chip gets a mark beside its word (check, !, x) instead of a dot")."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QLabel

from sprigcast.app import theme

# A level's mark: all is well (a check), something to watch (!), something wrong (x)
MARKS = {"good": "check", "on": "check", "live": "check", "warning": "bang", "watch": "bang", "bad": "cross", "off": "cross"}
_DRAWN: dict[tuple[str, str, int, float], QPixmap] = {}


def marks_on() -> bool:
    return theme.colors_in_use == "colorblind"


def mark_pixmap(kind: str, colour: str, size: int, ratio: float = 2.0) -> QPixmap:
    """A check, ! or x in `colour`, `size` px square, drawn with round ends (cached)."""
    key = (kind, colour, size, ratio)
    if key in _DRAWN:
        return _DRAWN[key]
    pixmap = QPixmap(round(size * ratio), round(size * ratio))
    pixmap.setDevicePixelRatio(ratio)
    pixmap.fill(Qt.GlobalColor.transparent)
    p = QPainter(pixmap)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(QColor(colour), max(2.0, size / 5))
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    s, e = float(size), max(2.0, size / 5) / 2 + 0.5
    if kind == "check":
        p.drawPolyline([QPointF(e, s * 0.55), QPointF(s * 0.4, s - e - 1), QPointF(s - e, e + 1)])
    elif kind == "bang":
        p.drawLine(QPointF(s / 2, e), QPointF(s / 2, s * 0.6))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(colour))
        dot = max(2.0, size / 5) * 0.65
        p.drawEllipse(QRectF(s / 2 - dot, s - e - dot, dot * 2, dot * 2))
    else:
        p.drawLine(QPointF(e, e), QPointF(s - e, s - e))
        p.drawLine(QPointF(s - e, e), QPointF(e, s - e))
    p.end()
    _DRAWN[key] = pixmap
    return pixmap


def show(label: QLabel, level: str, colour: str, size: int) -> None:
    """Set `label` (fixed at `size`) to the dot in `colour`, or in Color-Blind friendly to the level's mark."""
    if marks_on():
        size += 4  # (a mark needs a little more room than a dot to read)
        if label.width() != size:
            label.setFixedSize(size, size)
        mark = MARKS.get(level, "check")
        look = ("mark", mark, colour)
        if getattr(label, "_mark_look", None) != look:  # (refreshed every second or two: draw only on a change)
            label._mark_look = look
            label.setStyleSheet("background: transparent;")
            label.setPixmap(mark_pixmap(mark, colour, size, label.devicePixelRatioF() or 2.0))
        return
    style = f"background: {colour}; border-radius: {size // 2}px;"
    if label.styleSheet() != style:
        label._mark_look = None
        label.setStyleSheet(style)
