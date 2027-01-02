"""The Sprouts window's own small parts (Petal's drawings, pc-08/sprouts-*): its line icons, a panel with a tinted
bar, the plain green + Add, the round Test, the ×, a name that ends in "…", and the sheet they wear."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QIcon,
    QLinearGradient,
    QPainter,
    QPen,
    QPixmap,
    QPolygonF,
)
from PySide6.QtWidgets import (
    QAbstractButton,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from sprigcast.app import icon_pack, icons, theme
from sprigcast.core.lang import tr, tt

ROW_H = 44
PANEL_BAR = 38
NEST_LEFT = 40  # how far a block's inner steps sit in

# Petal's own drawings for this window (sprouts2.js): 24 x 24, plain strokes
_DRAWN = {
    "hash": '<path d="M9.5 4L7.5 20M16.5 4l-2 16M4.5 9h15.500M4 15h15.500"/>',
    "deci": '<path d="M4 7.500h3.500V17M13 17h.01"/><rect x="15.500" y="7.500" width="5" height="9.500" rx="2.500"/>',
    "yes": '<rect x="3" y="7" width="18" height="10" rx="5"/><circle cx="16" cy="12" r="2"/>',
    "stop": '<rect x="6" y="6" width="12" height="12" rx="2.5"/>',
    "next": '<path d="M5 5.500l7 6.500-7 6.500zM12 5.500l7 6.500-7 6.500z"/>',
    "previous": '<path d="M19 5.500L12 12l7 6.500zM12 5.500L5 12l7 6.500z"/>',
    "balance": '<path d="M3 12h18M7 8l-4 4 4 4M17 8l4 4-4 4"/>',
    "skip": '<path d="M5 5l8 7-8 7zM18 5v14"/>',
    "signal": '<path d="M12 12h.01" stroke-width="4"/><path d="M8 16a5.600 5.600 0 0 1 0-8M16 8a5.600 5.600 0 0 1 0 8M5 19'
              'a9.900 9.900 0 0 1 0-14M19 5a9.900 9.900 0 0 1 0 14"/>',
    "ear": '<path d="M4 12h9M9 8l4 4-4 4M17 5v14"/>',
    "bell": '<path d="M6 16V11a6 6 0 0 1 12 0v5l1.500 2h-15zM10 21h4"/>',
    "file": '<path d="M6 3h8l4 4v14H6zM9 11h6M9 15h6"/>',
    "filep": '<path d="M6 3h8l4 4v14H6zM12 10.500v6M9 13.500h6"/>',
    "open": '<rect x="3.500" y="5" width="17" height="14" rx="2.500"/><path d="M3.500 9.500h17"/>',
    "list": '<path d="M9 6h11M9 12h11M9 18h11"/><path d="M4.5 6h.01M4.5 12h.01M4.5 18h.01" stroke-width="3"/>',
    "equal": '<path d="M5 9h14M5 15h14"/>',
    "move": '<path d="M12 3v18M3 12h18M9 6l3-3 3 3M9 18l3 3 3-3M6 9l-3 3 3 3M18 9l3 3-3 3"/>',
    "mirror": '<path d="M12 4v16M9 7L3.500 17H9zM15 7l5.500 10H15z"/>',
    "split": '<path d="M12 20v-6M12 14L6 8V4M12 14l6-6V4"/><path d="M3.5 6.5L6 4l2.5 2.5M15.5 6.5L18 4l2.5 2.5"/>',
    "random": '<rect x="4" y="4" width="16" height="16" rx="3.5"/><path d="M8.5 8.5h.01M15.5 15.5h.01M12 12h.01" stroke-width="3"/>',
    "heart": '<path d="M12 20s-7.500-4.600-7.500-10A4.300 4.300 0 0 1 12 7.200 4.300 4.300 0 0 1 19.500 10c0 5.400-7.500 10-7.500 10z"/>',
    "gift": '<path d="M4.500 10h15v10h-15zM3.500 7h17v3h-17zM12 7v13M12 7S7 6.500 8 4s4 3 4 3 3-5.500 4-3-4 3-4 3z"/>',
    "gem": '<path d="M7 5h10l4 5-9 10L3 10zM3 10h18"/>',
    "drops": '<path d="M12 3.500s6 6.700 6 10.800a6 6 0 0 1-12 0C6 10.200 12 3.500 12 3.500z"/>',
    "check": '<path d="M5 12.500l4.500 4.500L19 7.500"/>',
    "loop": '<path d="M17 3l3 3-3 3M20 6H8a4 4 0 0 0-4 4v1M7 21l-3-3 3-3M4 18h12a4 4 0 0 0 4-4v-1"/>',
    "shield": '<path d="M12 3.500l7 2.500v5.500c0 4.500-3 7.500-7 9-4-1.500-7-4.500-7-9V6zM9 12l2.200 2.200L15.200 10"/>',
    "out": '<path d="M12 15V4M8 7.500L12 3.500l4 4M5 12v7h14v-7"/>',
    "pencil": '<path d="M5 19l1-4L16 5l3 3L9 18z"/>',
    "dots": '<path d="M6 12h.01M12 12h.01M18 12h.01" stroke-width="3.400"/>',
}
_KEPT: dict[tuple, QIcon] = {}


def icon(name: str, size: int = 17, ink: str | None = None) -> QIcon:
    """This window's line icon `name`: Petal's own, else the app's pack. Drawn once and kept."""
    ink = ink or theme.TEXT_BRIGHT
    if name not in _DRAWN:
        from sprigcast.app.menu_look import line_icon

        return line_icon(name, size, ink)
    ratios = icons._screen_ratios()
    key = (name, size, ink, ratios)
    if key not in _KEPT:
        from PySide6.QtSvg import QSvgRenderer

        made = QIcon()
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><g fill="none" stroke="{ink}" stroke-width="1.8"'
               f' stroke-linecap="round" stroke-linejoin="round">{_DRAWN[name]}</g></svg>')
        for ratio in ratios:
            pix = QPixmap(round(size * ratio), round(size * ratio))
            pix.fill(Qt.GlobalColor.transparent)
            painter = QPainter(pix)
            QSvgRenderer(svg.encode()).render(painter)
            painter.end()
            pix.setDevicePixelRatio(ratio)
            made.addPixmap(pix)
        _KEPT[key] = made
    return _KEPT[key]


def has_icon(name: str) -> bool:
    return name in _DRAWN or name in icon_pack.PATHS or name in icon_pack.APP_NAMES


class Mark(QLabel):
    """A line icon, or a platform's logo."""

    def __init__(self, name: str, size: int = 17, ink: str | None = None, logo: str = ""):
        super().__init__()
        self.setFixedSize(size + 3, size + 3)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setStyleSheet("background: transparent; border: none;")
        self.show_icon(name, size, ink, logo)

    def show_icon(self, name: str, size: int = 17, ink: str | None = None, logo: str = "") -> None:
        if logo:
            from sprigcast.app import platform_logos

            self.setPixmap(platform_logos.tile(logo, size + 3))
        else:
            self.setPixmap(icon(name, size, ink).pixmap(QSize(size, size)))


class Words(QLabel):
    """One line that ends in "…" when it has no room, the whole of it in its tooltip."""

    def __init__(self, text: str = "", name: str = "rowWords", stretch: bool = False):
        super().__init__()
        self.setObjectName(name)
        self.setTextFormat(Qt.TextFormat.PlainText)
        across = QSizePolicy.Policy.Ignored if stretch else QSizePolicy.Policy.Maximum
        self.setSizePolicy(across, QSizePolicy.Policy.Preferred)
        self._stretch, self.full = stretch, ""
        self.say(text)

    def say(self, text: str) -> None:
        self.full = text
        self._fit()
        self.updateGeometry()

    def wide(self, width: int) -> Words:
        """One width, for a column. (An Ignored label counts as 0 wide in a row, whatever its fixed width.)"""
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Preferred)
        self.setFixedWidth(width)
        return self

    def sizeHint(self) -> QSize:
        size = super().sizeHint()
        self.ensurePolished()
        return QSize(self.fontMetrics().horizontalAdvance(self.full) + 4, size.height())

    def minimumSizeHint(self) -> QSize:
        return QSize(min(self.sizeHint().width(), 46), super().minimumSizeHint().height())

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._fit()

    def _fit(self) -> None:
        shown = self.fontMetrics().elidedText(self.full, Qt.TextElideMode.ElideRight, max(10, self.width()))
        self.setText(shown)
        self.setToolTip(self.full if shown != self.full else "")


class _Round(QAbstractButton):
    def __init__(self, tip: str, size: int):
        super().__init__()
        self.setFixedSize(size, size)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(tr(tip))
        self.setAccessibleName(tr(tip))
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)

    def _disc(self, p: QPainter, top: str, bottom: str, edge: str) -> QRectF:
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        fill = QLinearGradient(r.topLeft(), r.bottomLeft())
        near, far = QColor(top), QColor(bottom)
        if self.isDown():
            near = far
        elif self.underMouse():
            near, far = near.lighter(108), far.lighter(108)
        fill.setColorAt(0, near)
        fill.setColorAt(1, far)
        p.setPen(QPen(QColor(theme.ACCENT if self.hasFocus() else edge), 1))
        p.setBrush(fill)
        p.drawEllipse(r)
        return r

    def enterEvent(self, event) -> None:
        super().enterEvent(event)
        self.update()

    def leaveEvent(self, event) -> None:
        super().leaveEvent(event)
        self.update()


class PlayButton(_Round):
    """The round blue Test on a row."""

    def __init__(self, tip: str = "Test"):
        super().__init__(tip, 24)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        self._disc(p, "#8fcbf5", "#5aa9e6", "#3a82bd")
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#08202f"))
        p.drawPolygon(QPolygonF([QPointF(9.4, 7.6), QPointF(17, 12), QPointF(9.4, 16.4)]))
        p.end()


class MoreButton(_Round):
    """The violet disc with three dots."""

    def __init__(self):
        super().__init__("More", 28)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        self._disc(p, "#a57be0", "#7a4fc0", "#6a43ab")
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#ffffff"))
        for x in (9.5, 14, 18.5):
            p.drawEllipse(QPointF(x, 14), 1.5, 1.5)
        p.end()


def bare(name: str, tip: str, size: int = 15, ink: str | None = None, box: int = 26) -> QPushButton:
    """An icon alone that is a button: a pencil, an arrow."""
    button = QPushButton()
    button.setObjectName("sproutBare")
    button.setIcon(icon(name, size, ink or theme.MUTED))
    button.setIconSize(QSize(size, size))
    button.setFixedSize(box, box)
    button.setToolTip(tr(tip))
    button.setAccessibleName(tr(tip))
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setAutoDefault(False)
    return button


def cross(tip: str = "Remove") -> QPushButton:
    button = QPushButton()
    button.setObjectName("sproutBare")
    button.setIcon(theme.cross_icon(theme.MUTED, 10, 2.0))
    button.setIconSize(QSize(10, 10))
    button.setFixedSize(24, 24)
    button.setToolTip(tr(tip))
    button.setAccessibleName(tr(tip))
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setAutoDefault(False)
    return button


def arrow(button: QPushButton, name: str) -> None:
    """name: chevron-down, chevron-up or chevron-right."""
    button.setIcon(icons.icon(name, theme.MUTED, 14))
    button.setIconSize(QSize(14, 14))


def arrow_button(name: str = "chevron-down", tip: str = "Open") -> QPushButton:
    button = bare("dots", tip, 14, box=24)
    arrow(button, name)
    return button


def plus(words: str, tip: str, on: Callable[[], None]) -> QPushButton:
    """The plain green + Add: no block, no ring."""
    from sprigcast.app.card import plus_button

    button = plus_button(tip)
    button.setText(" " + tt(words) if words else "")  # (room after the plus)
    button.setStyleSheet(button.styleSheet().replace("min-height: 0px", "min-height: 20px"))  # (never squeezed)
    button.clicked.connect(lambda: on())
    return button


def pill(words: str, colors: str = "", high: int = 30) -> QPushButton:
    """A raised button: colors is one of theme's (APPLY_COLORS, CANCEL_COLORS, SAVE_COLORS) or none for a plain one."""
    button = QPushButton(tt(words))
    sheet = theme.button_style(high // 2, "0px 15px") + colors
    button.setStyleSheet(sheet + f"QPushButton {{ border-radius: {high // 2}px; padding: 0px 15px; font-size: 13px; font-weight: 800;"
                         f" min-height: {high - 2}px; max-height: {high - 2}px; }}")
    button.setFixedHeight(high)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setAutoDefault(False)
    return button


class Panel(QFrame):
    """A rounded card on the well: a tinted bar with its name, then its rows."""

    def __init__(self, title: str = ""):
        super().__init__()
        self.setObjectName("sproutPanel")
        self.outer = QVBoxLayout(self)
        self.outer.setContentsMargins(1, 1, 1, 1)
        self.outer.setSpacing(0)
        self.bar = QFrame()
        self.bar.setObjectName("sproutPanelBar")
        self.bar.setFixedHeight(PANEL_BAR)
        self.line = QHBoxLayout(self.bar)
        self.line.setContentsMargins(14, 0, 8, 0)
        self.line.setSpacing(10)
        self.title = QLabel(tt(title))
        self.title.setObjectName("rowName")
        self.line.addWidget(self.title)
        self.outer.addWidget(self.bar)
        self.bar.setVisible(bool(title))
        self.box = QVBoxLayout()
        self.box.setSpacing(0)
        self.outer.addLayout(self.box)

    def alone(self, alone: bool) -> None:
        """Only its bar shows: round at the foot too, and no line under it."""
        self.bar.setProperty("alone", "true" if alone else "false")
        self.bar.style().unpolish(self.bar)
        self.bar.style().polish(self.bar)


class Row(QFrame):
    """A row with a hairline over it (none on the first), that can be clicked."""

    clicked = Signal()

    def __init__(self, high: int = ROW_H, first: bool = False, left: int = 10, right: int = 10, name: str = "sproutRow"):
        super().__init__()
        self.setObjectName(name)
        self.setProperty("first", "true" if first else "false")
        self.setMinimumHeight(high)
        self.line = QHBoxLayout(self)
        self.line.setContentsMargins(left, 0, right, 0)
        self.line.setSpacing(10)
        self._pressed = False

    def tell(self, name: str, value: str) -> None:
        """A property its sheet looks at."""
        if self.property(name) != value:
            self.setProperty(name, value)
            self.style().unpolish(self)
            self.style().polish(self)

    def mousePressEvent(self, event) -> None:
        self._pressed = event.button() == Qt.MouseButton.LeftButton
        event.accept()

    def mouseReleaseEvent(self, event) -> None:
        if self._pressed and event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit()
        self._pressed = False
        event.accept()


def empty_box(layout) -> None:
    """Take everything out of a layout."""
    while layout.count():
        item = layout.takeAt(0)
        widget = item.widget()
        if widget is not None:
            widget.hide()
            widget.setParent(None)
            widget.deleteLater()
        elif item.layout() is not None:
            empty_box(item.layout())
            item.layout().deleteLater()


def clear_widget() -> QWidget:
    """A holder that shows what's behind it."""
    holder = QWidget()
    holder.setObjectName("sproutClear")
    return holder


def sheet(root: str = "#settingsWindow") -> str:
    """The window's own rules, over Settings' (settings_window.window_style)."""
    t = theme
    nest = t.mix(t.PANE_FILL, t.PANE_TITLE, 0.35)
    running = t.mix(t.PANE_FILL, "#3f8fd0", 0.28)
    return f"""
{root} #sproutClear {{ background: transparent; border: none; }}
{root} #sproutWell {{ background: {t.BG}; border: none; }}
{root} QLabel#sproutIdle {{ background: {t.BG}; color: {t.deepened(t.WARN, t.BG, 4.6)}; font-weight: 700;
    border: none; padding: 6px 20px; }}
{root} #sproutPane {{ background: {t.PANE_FILL}; border: none; }}
{root} #sproutBand {{ background: {t.PANE_TITLE}; border: none; }}
{root} QFrame#sproutPanel {{ background: {t.PANE_FILL}; border: 1px solid {t.PANE_LINE}; border-radius: 12px; }}
{root} QFrame#sproutPanelBar {{ background: {t.PANE_TITLE}; border: none; border-bottom: 1px solid {t.PANE_LINE};
    border-top-left-radius: 11px; border-top-right-radius: 11px; }}
{root} QFrame#sproutPanelBar[alone="true"] {{ border-bottom: none; border-radius: 11px; }}
{root} QFrame#sproutNest {{ background: {nest}; border: 1px solid {t.PANE_LINE}; border-radius: 10px; }}
{root} QFrame#sproutRow {{ background: transparent; border: none; border-top: 1px solid {t.PANE_LINE}; }}
{root} QFrame#sproutRow[first="true"] {{ border-top: none; }}
{root} QFrame#sproutRow[went="run"] {{ background: {running}; border-left: 3px solid {t.INFO}; }}
{root} QFrame#sproutRow[went="bad"] {{ border-left: 3px solid {t.BAD}; }}
{root} QFrame#sproutLine {{ background: {t.PANE_LINE}; border: none; }}
{root} QLabel#rowName {{ color: {t.TEXT_BRIGHT}; font-size: 13.5px; font-weight: 800; background: transparent; border: none; }}
{root} QLabel#rowName[off="true"], {root} QLabel#rowWords[off="true"] {{ color: {t.mix(t.MUTED, t.PANE_FILL, 0.35)}; }}
{root} QLabel#rowWords {{ color: {t.MUTED}; font-size: 13px; font-weight: 700; background: transparent; border: none; }}
{root} QLabel#rowBad {{ color: {t.BAD}; font-size: 13px; font-weight: 800; background: transparent; border: none; }}
{root} QLabel#rowWarn {{ color: {t.WARN}; font-size: 13px; font-weight: 800; background: transparent; border: none; }}
{root} QLabel#fieldName {{ color: {t.TEXT_BRIGHT}; font-size: 13px; font-weight: 800; background: transparent; border: none; }}
{root} QLabel#sproutTitle {{ color: {t.TEXT_BRIGHT}; font-size: 17px; font-weight: 900; background: transparent; }}
{root} QPushButton#sproutBare {{ background: transparent; border: none; border-radius: 8px; padding: 0px; min-height: 0px; }}
{root} QPushButton#sproutBare:hover {{ background: {t.RAISED}; }}
{root} QPushButton#sproutBare:focus {{ border: 1px solid {t.ACCENT}; }}
{root} QFrame#sproutPick {{ background: transparent; border: 1px solid transparent; border-radius: 9px; }}
{root} QFrame#sproutPick:hover {{ background: {t.PANE_TITLE}; }}
{root} QFrame#sproutPick[picked="true"] {{ background: {t.RAISED}; border-color: {t.PANE_LINE}; }}
{root} QFrame#sproutPick[over="true"] {{ border-color: {t.ACCENT}; }}
{root} QFrame#sproutTile {{ background: {t.PANE_FILL}; border: 1px solid {t.PANE_LINE}; border-radius: 12px; }}
{root} QFrame#sproutTile:hover {{ background: {t.RAISED}; }}
{root} QLabel#tileName {{ color: {t.TEXT_BRIGHT}; font-size: 13.5px; font-weight: 800; background: transparent; border: none; }}
{root} QLabel#tileName[off="true"] {{ color: {t.MUTED}; }}
{root} QLineEdit#sproutName {{ background: transparent; border: 1px solid transparent; border-radius: 8px;
    font-size: 16px; font-weight: 900; color: {t.TEXT_BRIGHT}; padding: 2px 6px; }}
{root} QLineEdit#sproutName:focus {{ background: {t.FIELD}; border-color: {t.ACCENT}; }}
{root} QLabel#sproutNote {{ color: {t.WARN}; font-weight: 700; background: transparent; padding: 0px 2px; }}
{root} QLabel#menuHead {{ color: {t.MUTED}; font-size: 11px; font-weight: 800; background: transparent; }}
{root} QComboBox, {root} QLineEdit#fieldBox, {root} QSpinBox, {root} QDoubleSpinBox {{ background: {t.FIELD};
    border: 1px solid {t.FIELD_EDGE}; border-radius: 10px; padding: 3px 11px; min-height: 24px; font-size: 13px;
    font-weight: 700; color: {t.TEXT_BRIGHT}; }}
{root} QSpinBox, {root} QDoubleSpinBox {{ padding: 3px 6px 3px 6px; padding-right: 6px; }}
{root} QDoubleSpinBox::up-button, {root} QDoubleSpinBox::down-button, {root} QSpinBox::up-button, {root} QSpinBox::down-button {{
    width: 0px; height: 0px; border: none; background: transparent; image: none; }}
{root} QDoubleSpinBox::up-arrow, {root} QDoubleSpinBox::down-arrow {{ width: 0px; height: 0px; image: none; }}
{root} QComboBox::drop-down {{ border: none; width: 26px; background: transparent; }}
{root} QTextEdit#wordsBox {{ background: {t.FIELD}; border: 1px solid {t.FIELD_EDGE}; border-radius: 10px;
    padding: 3px 7px; font-size: 13.5px; font-weight: 700; color: {t.TEXT_BRIGHT}; }}
{root} QTextEdit#wordsBox:focus {{ border-color: {t.ACCENT}; }}
"""
