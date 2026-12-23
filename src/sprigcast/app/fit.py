"""Widgets that fit narrow docks: text that shortens with "…" and rows that stack when squeezed.

Docks can be dragged quite narrow, or the whole window made small. Plain Qt buttons and labels then
refuse to get narrower than their text, so a dock's contents get cut off at the edge. These give way
instead: the full text comes back (and shows in the tooltip) once there is room again.
"""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QFont, QFontMetrics
from PySide6.QtWidgets import QBoxLayout, QPushButton, QSizePolicy, QWidget
from sprigcast.core.lang import tr

MIN_TEXT_WIDTH = 44  # how narrow a shortened button may get, in pixels


def fit_font(font: QFont, text: str, room: float, least: float = 0.82) -> QFont:
    """`font`, a little smaller when `text` doesn't fit `room` (down to `least` of its size, then the caller's
    "…"): a bigger system font (GNOME's 11 pt, build 19 Ubuntu) cut "Starting soon (vertical)" while a step
    smaller said it whole."""
    metrics = QFontMetrics(font)
    if room <= 0 or metrics.horizontalAdvance(text) <= room:
        return font
    smaller = QFont(font)
    pixels = font.pixelSize() if font.pixelSize() > 0 else None
    start = pixels if pixels else font.pointSizeF()
    size = start
    while size > start * least:
        size -= 0.5
        if pixels:
            smaller.setPixelSize(max(1, round(size)))
        else:
            smaller.setPointSizeF(size)
        if QFontMetrics(smaller).horizontalAdvance(text) <= room:
            break
    return smaller



def draw_name(p, rect, text: str, font: QFont, least: float = 0.82) -> None:
    """A row's name in `rect` (vertically centred): whole on one line, else on two lines at the same size, so every
    name in a list is the same size (Petal 2026-12-22: two of four blooms were smaller). Only a row too short for two
    lines draws it a little smaller; "…" only when it still runs over (Lichen, build 19 Ubuntu: "Starting soon (v…"
    in a narrow Blooms list)."""
    from PySide6.QtCore import QRectF

    room = rect.width()
    fitted, metrics = font, QFontMetrics(font)
    centre = Qt.AlignmentFlag.AlignVCenter
    line = min(metrics.lineSpacing(), rect.height() / 2)  # a row a pixel or two short sets its lines closer
    wraps = " " in text.strip() and line >= metrics.ascent() + metrics.descent() * 0.5
    if metrics.horizontalAdvance(text) > room and not wraps:
        fitted = fit_font(font, text, room, least)
        metrics = QFontMetrics(fitted)
    if metrics.horizontalAdvance(text) <= room or not wraps:
        p.setFont(fitted)
        p.drawText(rect, centre, metrics.elidedText(text, Qt.TextElideMode.ElideRight, int(room)))
        return
    words = text.split(" ")
    first = words[0]
    for count in range(1, len(words)):
        trial = " ".join(words[:count + 1])
        if metrics.horizontalAdvance(trial) > room:
            break
        first = trial
    rest = text[len(first):].strip()
    first = metrics.elidedText(first, Qt.TextElideMode.ElideRight, int(room))
    rest = metrics.elidedText(rest, Qt.TextElideMode.ElideRight, int(room))
    top = rect.y() + (rect.height() - 2 * line) / 2
    p.setFont(fitted)
    flags = centre | Qt.TextFlag.TextDontClip
    p.drawText(QRectF(rect.x(), top, room, line), flags, first)
    p.drawText(QRectF(rect.x(), top + line, room, line), flags, rest)


class _Elides:
    """Mixin for buttons: keep the full text, show as much as fits."""

    def _elide_init(self, text: str) -> None:
        self._full = ""
        self._chrome = 0
        self._own_tip = False
        policy = self.sizePolicy()  # buttons default to "never narrower than the text": allow it
        policy.setHorizontalPolicy(QSizePolicy.Policy.Preferred)
        self.setSizePolicy(policy)
        self.setText(tr(text))

    def setText(self, text: str) -> None:
        self._full = text
        super().setText(tr(text))
        self._chrome = super().sizeHint().width() - self.fontMetrics().horizontalAdvance(text)
        self._elide()

    def full_text(self) -> str:
        return self._full

    def setToolTip(self, tip: str) -> None:
        self._own_tip = bool(tip)
        super().setToolTip(tr(tip))

    def _elide(self) -> None:
        room = max(0, self.width() - self._chrome)
        if not self.isVisible():
            room = 1 << 20  # not laid out yet: keep the full text until it's on screen at its real size
        shown = self.fontMetrics().elidedText(self._full, Qt.TextElideMode.ElideRight, room)
        if shown != self.text():
            super().setText(tr(shown))
        if not self._own_tip:
            super().setToolTip((tr(self._full) if shown != self._full else ""))

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._elide()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._elide()

    def sizeHint(self) -> QSize:
        return QSize(self._chrome + self.fontMetrics().horizontalAdvance(self._full), super().sizeHint().height())

    def minimumSizeHint(self) -> QSize:
        return QSize(min(self.sizeHint().width(), self._chrome + MIN_TEXT_WIDTH), super().minimumSizeHint().height())


class FitButton(_Elides, QPushButton):
    def __init__(self, text: str = "", parent: QWidget | None = None):
        super().__init__(parent)
        self._elide_init(text)



class AdaptiveRow(QWidget):
    """Widgets side by side while they fit at their natural width, stacked one under another when not."""

    def __init__(self, *widgets: QWidget, spacing: int = 4):
        super().__init__()
        self._box = QBoxLayout(QBoxLayout.Direction.LeftToRight, self)
        self._box.setContentsMargins(0, 0, 0, 0)
        self._box.setSpacing(spacing)
        self._widgets = widgets
        for w in widgets:
            self._box.addWidget(w, 1)

    def _needed(self) -> int:
        return sum(w.sizeHint().width() for w in self._widgets) + self._box.spacing() * (len(self._widgets) - 1)

    def minimumSizeHint(self) -> QSize:
        widest = max((w.minimumSizeHint().width() for w in self._widgets), default=0)
        return QSize(widest, super().minimumSizeHint().height())

    def resizeEvent(self, event) -> None:
        wanted = (QBoxLayout.Direction.LeftToRight if event.size().width() >= self._needed()
                  else QBoxLayout.Direction.TopToBottom)
        if self._box.direction() != wanted:
            self._box.setDirection(wanted)
        super().resizeEvent(event)

    def is_stacked(self) -> bool:
        return self._box.direction() == QBoxLayout.Direction.TopToBottom
