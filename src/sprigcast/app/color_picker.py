"""SprigCast's own color picker (user 2026-11-28: "a better color picker"), in place of the system's.

    Color
    ┌──────────────────────────────┐   a square to drag in: left to right more color, top to bottom darker
    │                          ○   │
    └──────────────────────────────┘
    ━━━━━━━━━━━━━━━○━━━━━━━━━━━━━━━━   Hue
    ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━○━   Opacity (only where see-through colors are taken)
    [was|now]  #3fcf8e
    Brand   ● ● ● ● ● ● ● ●
    Recent  ● ● ● ● ● ● ● ●
                         Cancel  Choose

pick_color() answers as QColorDialog.getColor did (an invalid QColor when cancelled), so every place that asked the
system's dialog asks this one the same way.
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSettings, QSize, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget

from sprigcast.app import theme
from sprigcast.app.card import FIELD_STYLE, CardDialog, field_label
from sprigcast.core.lang import tr

RECENT_KEY = "colors/recent"
RECENT_MOST = 8
# SprigCast's own colors first (leaf green, Live pink), then ones streamers reach for; white and black last.
BRAND = ("#4fd88f", "#ff5fa2", "#4cc9f0", "#ffd23f", "#ff8c42", "#b388ff", "#ffffff", "#000000")


def hex_of(color: QColor, alpha: bool = True) -> str:
    """#rrggbb, or #rrggbbaa when it is see-through and that is taken."""
    text = "#{:02x}{:02x}{:02x}".format(color.red(), color.green(), color.blue())
    return text + "{:02x}".format(color.alpha()) if alpha and color.alpha() < 255 else text


def color_of(text) -> QColor:
    """A color from #rgb, #rrggbb or #rrggbbaa (SprigCast writes the see-through part last); invalid when it's
    none of them."""
    if isinstance(text, QColor):
        return QColor(text)
    text = str(text or "").strip()
    if not text.startswith("#"):
        text = "#" + text
    digits = text[1:]
    if len(digits) not in (3, 6, 8) or any(c not in "0123456789abcdefABCDEF" for c in digits):
        return QColor()
    if len(digits) == 8:
        color = QColor("#" + digits[:6])
        color.setAlpha(int(digits[6:], 16))
        return color
    return QColor(text)


def recent() -> list[str]:
    try:
        saved = QSettings().value(RECENT_KEY, [])
    except Exception:  # noqa: BLE001 (settings that can't be read: no recent colors)
        return []
    if isinstance(saved, str):
        saved = [saved]
    return [c for c in (saved or []) if isinstance(c, str) and color_of(c).isValid()][:RECENT_MOST]


def remember(text: str) -> None:
    kept = [text] + [c for c in recent() if c.lower() != text.lower()]
    QSettings().setValue(RECENT_KEY, kept[:RECENT_MOST])


def paint_checks(painter: QPainter, rect: QRectF, cell: int = 6) -> None:
    """The light and dark squares that show through a see-through color."""
    painter.fillRect(rect, QColor("#cfd6d2"))
    dark = QColor("#8f9a94")
    y, row = rect.top(), 0
    while y < rect.bottom():
        x = rect.left() + (cell if row % 2 else 0)
        while x < rect.right():
            painter.fillRect(QRectF(x, y, min(cell, rect.right() - x), min(cell, rect.bottom() - y)), dark)
            x += cell * 2
        y += cell
        row += 1


class Square(QWidget):
    """Saturation across, brightness down, for one hue."""

    moved = Signal(float, float)  # saturation, value: 0 .. 1

    def __init__(self) -> None:
        super().__init__()
        self.hue, self.s, self.v = 0.0, 1.0, 1.0
        self.setFixedHeight(180)
        self.setMinimumWidth(280)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setAccessibleName(tr("Color and brightness"))

    def set(self, hue: float, s: float, v: float) -> None:
        self.hue, self.s, self.v = hue, s, v
        self.update()

    def _area(self) -> QRectF:
        return QRectF(self.rect()).adjusted(8, 8, -8, -8)  # room for the knob at the very edge

    def paintEvent(self, _event) -> None:  # noqa: N802 (Qt's name)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        area = self._area()
        path = QPainterPath()
        path.addRoundedRect(area, 12, 12)
        p.setClipPath(path)
        across = QLinearGradient(area.topLeft(), area.topRight())
        across.setColorAt(0, QColor("#ffffff"))
        across.setColorAt(1, QColor.fromHsvF(self.hue, 1.0, 1.0))
        p.fillRect(area, across)
        down = QLinearGradient(area.topLeft(), area.bottomLeft())
        down.setColorAt(0, QColor(0, 0, 0, 0))
        down.setColorAt(1, QColor(0, 0, 0, 255))
        p.fillRect(area, down)
        p.setClipping(False)
        p.setPen(QPen(QColor(theme.EDGE_STRONG), 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(path)
        at = QPointF(area.left() + self.s * area.width(), area.top() + (1 - self.v) * area.height())
        p.setPen(QPen(QColor("#000000"), 1))
        p.setBrush(QColor.fromHsvF(self.hue, self.s, self.v))
        p.drawEllipse(at, 8, 8)
        p.setPen(QPen(QColor("#ffffff"), 2))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(at, 7, 7)

    def _take(self, pos) -> None:
        area = self._area()
        self.s = min(1.0, max(0.0, (pos.x() - area.left()) / max(1.0, area.width())))
        self.v = 1.0 - min(1.0, max(0.0, (pos.y() - area.top()) / max(1.0, area.height())))
        self.update()
        self.moved.emit(self.s, self.v)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        self._take(event.position())

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if event.buttons() & Qt.MouseButton.LeftButton:
            self._take(event.position())


class Bar(QWidget):
    """A rounded bar to drag along: every hue, or one color from clear to solid."""

    moved = Signal(float)  # 0 .. 1

    def __init__(self, name: str, hues: bool) -> None:
        super().__init__()
        self.hues, self.at, self.color = hues, 0.0, QColor("#ffffff")
        self.setFixedHeight(22)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName(name)

    def set(self, at: float, color: QColor | None = None) -> None:
        self.at = min(1.0, max(0.0, at))
        if color is not None:
            self.color = QColor(color)
        self.update()

    def _track(self) -> QRectF:
        return QRectF(9, 5, self.width() - 18, 12)

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        track = self._track()
        path = QPainterPath()
        path.addRoundedRect(track, 6, 6)
        p.setClipPath(path)
        fill = QLinearGradient(track.topLeft(), track.topRight())
        if self.hues:
            for i in range(7):
                fill.setColorAt(i / 6, QColor.fromHsvF(min(i / 6, 0.999), 1.0, 1.0))
        else:
            paint_checks(p, track)
            clear = QColor(self.color)
            clear.setAlpha(0)
            solid = QColor(self.color)
            solid.setAlpha(255)
            fill.setColorAt(0, clear)
            fill.setColorAt(1, solid)
        p.fillRect(track, fill)
        p.setClipping(False)
        p.setPen(QPen(QColor(theme.EDGE_STRONG), 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(path)
        knob = QPointF(track.left() + self.at * track.width(), track.center().y())
        p.setPen(QPen(QColor(theme.ACCENT if self.hasFocus() else "#0b120f"), 1.5))
        p.setBrush(QColor("#ffffff"))
        p.drawEllipse(knob, 8, 8)

    def _take(self, pos) -> None:
        track = self._track()
        self.at = min(1.0, max(0.0, (pos.x() - track.left()) / max(1.0, track.width())))
        self.update()
        self.moved.emit(self.at)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        self._take(event.position())

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if event.buttons() & Qt.MouseButton.LeftButton:
            self._take(event.position())

    def keyPressEvent(self, event) -> None:  # noqa: N802
        step = {Qt.Key.Key_Left: -0.01, Qt.Key.Key_Right: 0.01}.get(event.key())
        if step is None:
            super().keyPressEvent(event)
            return
        self.at = min(1.0, max(0.0, self.at + step))
        self.update()
        self.moved.emit(self.at)


class Swatch(QPushButton):
    """A round color to click. Shows the checks behind a see-through one; `was` beside it for a before and now."""

    def __init__(self, color: str | QColor = "#000000", size: int = 26, was: str | QColor | None = None,
                 width: int | None = None) -> None:
        super().__init__()
        self.color = color_of(color)
        self.was = color_of(was) if was is not None else None
        across = width or size * (2 if was is not None else 1)
        self.setFixedSize(QSize(across, size))
        self.setFlat(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        # (the size again, in the style's own words: the app's button style has least sizes that win over Qt's)
        self.setStyleSheet("QPushButton { border: none; background: transparent; padding: 0;"
                           f" min-width: {across}px; max-width: {across}px; min-height: {size}px;"
                           f" max-height: {size}px; }}")
        self.setAutoDefault(False)
        self.show_color(self.color)

    def show_color(self, color: QColor) -> None:
        self.color = QColor(color)
        self.setToolTip((hex_of(self.color) if self.color.isValid() else tr("None")))
        self.setAccessibleName("Color " + (hex_of(self.color) if self.color.isValid() else "none"))
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        area = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        path = QPainterPath()
        corner = 8 if self.was is not None else area.height() / 2  # (mockup 45) the before | now block is squarer
        path.addRoundedRect(area, corner, corner)
        p.setClipPath(path)
        halves = [(self.was, QRectF(area.left(), area.top(), area.width() / 2, area.height())),
                  (self.color, QRectF(area.center().x(), area.top(), area.width() / 2, area.height()))] \
            if self.was is not None else [(self.color, area)]
        for color, rect in halves:
            if not color.isValid():  # no color: a quiet field with a line through it
                p.fillRect(rect, QColor(theme.FIELD))
                p.setPen(QPen(QColor(theme.MUTED), 1.5))
                p.drawLine(rect.bottomLeft(), rect.topRight())
                continue
            if color.alpha() < 255:
                paint_checks(p, rect, 5)
            p.fillRect(rect, QBrush(color))
        p.setClipping(False)
        edge = theme.ACCENT if self.hasFocus() else theme.FIELD_EDGE
        p.setPen(QPen(QColor(edge), 1.5))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(path)


class ColorPicker(CardDialog):
    def __init__(self, current: str | QColor = "#ffffff", parent: QWidget | None = None, title: str = "Color",
                 alpha: bool = True):
        super().__init__(title or "Color", parent, width=460)
        self.alpha = alpha
        start = color_of(current)
        if not start.isValid():
            start = QColor("#ffffff")
        if not alpha:
            start.setAlpha(255)
        self._was = QColor(start)
        hue = start.hsvHueF()
        self.hue = 0.0 if hue < 0 else hue  # a gray has no hue: red's place, as good as any
        self.s, self.v, self.a = start.hsvSaturationF(), start.valueF(), start.alphaF()
        self._typing = False

        self.add_close()  # (V1 mockup 45) the red ×; the picker sits on the card itself, the bars without names
        box = QVBoxLayout()
        box.setSpacing(14)
        self.body.addLayout(box)
        self.square = Square()
        self.square.moved.connect(self._square_moved)
        box.addWidget(self.square)
        self.hue_bar = Bar("Hue", True)
        self.hue_bar.moved.connect(self._hue_moved)
        box.addWidget(self.hue_bar)
        self.opacity_bar = Bar("Opacity", False)
        self.opacity_bar.moved.connect(self._opacity_moved)
        self.opacity_note = QLabel()
        self.opacity_note.setFixedWidth(44)
        self.opacity_note.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.opacity_note.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 600; background: transparent;")
        if alpha:
            box.addWidget(self.opacity_bar)

        row = QHBoxLayout()
        row.setSpacing(12)
        self.now = Swatch(start, 34, was=start, width=92)
        self.now.setToolTip(tr("Before and now. Click to go back to the color before."))
        self.now.clicked.connect(lambda: self._show(self._was))
        row.addWidget(self.now)
        self.hex = QLineEdit()
        self.hex.setStyleSheet(FIELD_STYLE)
        self.hex.setMinimumHeight(34)
        self.hex.setMaxLength(9)
        self.hex.setAccessibleName(tr("Color code"))
        self.hex.textEdited.connect(self._typed)
        row.addWidget(self.hex, 1)
        if alpha:
            row.addWidget(self.opacity_note)  # how see-through, after the code (mockup 45)
        box.addLayout(row)

        picks = QVBoxLayout()
        picks.setSpacing(12)
        self.body.addLayout(picks)
        picks.addLayout(self._swatch_row("Brand", BRAND))
        self.recent_row = self._swatch_row("Recent", recent())
        picks.addLayout(self.recent_row)

        self.ok = self.add_buttons(tr("Choose"))
        self._refresh()

    def _named(self, name: str, *widgets: QWidget) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(10)
        label = field_label(name)
        label.setFixedWidth(64)
        row.addWidget(label)
        row.addWidget(widgets[0], 1)
        for extra in widgets[1:]:
            row.addWidget(extra)
        return row

    def _swatch_row(self, name: str, colors) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(8)
        label = field_label(name)
        label.setFixedWidth(64)
        row.addWidget(label)
        for text in colors:
            swatch = Swatch(text)
            swatch.clicked.connect(lambda _=False, c=text: self._show(color_of(c)))
            row.addWidget(swatch)
        if not colors:
            none = QLabel(tr("Colors you choose show here"))
            none.setStyleSheet(f"color: {theme.MUTED}; background: transparent;")
            row.addWidget(none)
        row.addStretch(1)
        return row

    # What is picked ------------------------------------------------------------------------------------

    def color(self) -> QColor:
        color = QColor.fromHsvF(min(self.hue, 0.999), self.s, self.v)
        color.setAlphaF(self.a if self.alpha else 1.0)
        return color

    def text(self) -> str:
        return hex_of(self.color(), self.alpha)

    def _show(self, color: QColor) -> None:
        """Another color, whole (a swatch, the color before, a typed code)."""
        if not color.isValid():
            return
        hue = color.hsvHueF()
        if hue >= 0 and color.hsvSaturationF() > 0:  # a gray keeps the hue the square was on
            self.hue = hue
        self.s, self.v = color.hsvSaturationF(), color.valueF()
        self.a = color.alphaF() if self.alpha else 1.0
        self._refresh()

    def _refresh(self) -> None:
        color = self.color()
        self.square.set(self.hue, self.s, self.v)
        self.hue_bar.set(self.hue)
        self.opacity_bar.set(self.a, color)
        self.opacity_note.setText(tr("{value}%", value=round(self.a * 100)))
        self.now.show_color(color)
        if not self._typing:
            self.hex.setText(self.text())

    def _square_moved(self, s: float, v: float) -> None:
        self.s, self.v = s, v
        self._refresh()

    def _hue_moved(self, at: float) -> None:
        self.hue = at
        self._refresh()

    def _opacity_moved(self, at: float) -> None:
        self.a = at
        self._refresh()

    def _typed(self, text: str) -> None:
        color = color_of(text)
        if not color.isValid():
            return
        self._typing = True  # the box keeps what is being typed
        try:
            self._show(color)
        finally:
            self._typing = False

    def accept(self) -> None:
        remember(self.text())
        super().accept()


def pick_color(current: str | QColor = "#ffffff", parent: QWidget | None = None, title: str = "Color",
               alpha: bool = True) -> QColor:
    """The color the user chose, or an invalid QColor when they cancelled (as QColorDialog.getColor answers)."""
    from sprigcast.app.modal import modal

    dialog = ColorPicker(current, parent, title, alpha)
    if not modal(dialog):
        return QColor()
    return dialog.color()


__all__ = ["BRAND", "ColorPicker", "Swatch", "color_of", "hex_of", "pick_color", "recent", "remember"]
