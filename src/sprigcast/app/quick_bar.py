"""The leaf quick bar: a small pill over the picked leaf on Build's canvas (user 2026-12-16 "quick bar with words").

Fit, Fill, Center, Align, Lock and Crop, each an icon with its word under it, so placing a leaf needs no menu. It
sits centred above the leaf's box, below it when there's no room above, and hides while the leaf is dragged (the
X/Y readout shows then). Preview draws it and asks `cells()` where each part is; clicks come back to the main
window as Preview.quick_action. Align opens a small grid of six sides (AlignPop).
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QFrame, QGridLayout, QLabel, QToolButton, QVBoxLayout, QWidget

from sprigcast.app import theme
from sprigcast.core.lang import tr

# key, word, icon, tooltip (shortcut-free: the right-click menu's Transform has the same ones)
CELLS = (
    ("fit", "Fit", "place-fit", "Fit it in the canvas, keeping its shape"),
    ("fill", "Fill", "place-fill", "Cover the whole canvas, keeping its shape (what sticks out is cropped)"),
    ("center", "Center", "place-center", "Put it in the middle of the canvas"),
    ("align", "Align", "place-align", "Line it up with a side or the middle of the canvas"),
    ("lock", "Lock", "unlock", "Lock it, so it can't be moved or sized by accident"),
    ("crop", "Crop", "place-crop", "Crop: drag a handle to cut that side off (or hold Alt while dragging)"),
)
DIVIDER_AFTER = "align"  # a thin line between the placing ones and Lock and Crop

CELL_W, CELL_H = 64.0, 54.0  # with words
SMALL_W, SMALL_H = 40.0, 40.0  # a narrow canvas: icons only
PAD = 4.0  # inside the pill, round the cells
GAP = 14.0  # between the pill and the leaf's box
DIVIDER_W = 9.0
ICON = 20

# Align's sides: key passed to MainWindow._align_item, word, icon
SIDES = (
    ("left", "Left", "align-left"), ("h_middle", "Middle", "align-hmid"), ("right", "Right", "align-right"),
    ("top", "Top", "align-top"), ("v_middle", "Middle", "align-vmid"), ("bottom", "Bottom", "align-bottom"),
)


def bar_size(room: float) -> tuple[float, float, bool]:
    """The pill's width and height, and whether words fit under the icons, for a preview `room` pixels wide."""
    for cw, ch, words in ((CELL_W, CELL_H, True), (SMALL_W, SMALL_H, False)):
        width = len(CELLS) * cw + DIVIDER_W + 2 * PAD
        if width + 8 <= room:
            return width, ch + 2 * PAD, words
    return 0.0, 0.0, False


def place(corners, width: float, height: float, area: QRectF) -> QRectF:
    """Where the pill goes for a leaf whose box has these widget corners: centred above it, else below it, else
    inside its top (a leaf filling the whole canvas), kept on the preview `area`."""
    xs, ys = [c.x() for c in corners], [c.y() for c in corners]
    left = (min(xs) + max(xs) - width) / 2
    top = min(ys) - GAP - height
    if top < area.top() + 4:
        below = max(ys) + GAP
        top = below if below + height <= area.bottom() - 4 else max(min(ys), area.top()) + 8
    left = max(area.left() + 4, min(left, area.right() - 4 - width))
    top = max(area.top() + 4, min(top, area.bottom() - 4 - height))
    return QRectF(left, top, width, height)


def cells(pill: QRectF, words: bool) -> dict[str, QRectF]:
    """Each cell's rect in the pill, by key."""
    cw, ch = (CELL_W, CELL_H) if words else (SMALL_W, SMALL_H)
    out, x = {}, pill.left() + PAD
    for key, *_ in CELLS:
        out[key] = QRectF(x, pill.top() + PAD, cw, ch)
        x += cw + (DIVIDER_W if key == DIVIDER_AFTER else 0)
    return out


def tooltip(key: str, locked: bool, cropping: bool) -> str:
    if key == "lock":
        return tr("Unlock it, so it can be moved and sized again") if locked else tr(CELLS[4][3])
    if locked:
        return tr("It's locked. Unlock it first")
    if key == "crop" and cropping:
        return tr("Cropping: drag a handle to cut that side off. Click again (or Esc) to resize instead")
    return tr(next(c[3] for c in CELLS if c[0] == key))


def paint(p: QPainter, pill: QRectF, words: bool, hover: str | None, locked: bool, cropping: bool,
          font: QFont) -> None:
    from sprigcast.app import icons

    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    radius = 14.0
    p.setPen(Qt.PenStyle.NoPen)
    for spread, alpha in ((6, 18), (4, 28), (2, 40)):  # a soft shadow, so it floats over any picture
        p.setBrush(QColor(0, 0, 0, alpha))
        p.drawRoundedRect(pill.adjusted(-spread, -spread + 3, spread, spread + 3), radius + spread, radius + spread)
    p.setPen(QPen(QColor(theme.EDGE_STRONG), 1))
    p.setBrush(QColor(theme.PANEL))
    p.drawRoundedRect(pill, radius, radius)
    rects = cells(pill, words)
    small = QFont(font)
    small.setPixelSize(11)
    small.setWeight(QFont.Weight.DemiBold)
    p.setFont(small)
    for key, word, icon_name, _tip in CELLS:
        rect = rects[key]
        on = (key == "lock" and locked) or (key == "crop" and cropping and not locked)
        off = locked and key != "lock"
        if key == hover and not off:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(theme.RAISED))
            p.drawRoundedRect(rect.adjusted(1, 1, -1, -1), 10, 10)
        colour = QColor(theme.ACCENT if on else theme.MUTED)
        if off:  # locked: the others wait, dimmed but still readable
            colour.setAlpha(110)
        if key == hover and not on and not off:
            colour = QColor(theme.TEXT_BRIGHT)
        name = "lock" if key == "lock" and locked else icon_name
        icon = icons.icon("pack:" + name, colour, ICON)
        if words:
            spot = QRectF(rect.center().x() - ICON / 2, rect.top() + 8, ICON, ICON)
        else:
            spot = QRectF(rect.center().x() - ICON / 2, rect.center().y() - ICON / 2, ICON, ICON)
        icon.paint(p, spot.toRect())
        if words:
            p.setPen(colour)
            text = tr("Locked") if key == "lock" and locked else tr(word)
            p.drawText(QRectF(rect.left(), spot.bottom() + 3, rect.width(), 16),
                       Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop, text)
        if key == DIVIDER_AFTER:
            x = rect.right() + DIVIDER_W / 2
            p.setPen(QPen(QColor(theme.EDGE_STRONG), 1))
            p.drawLine(QPointF(x, rect.top() + 10), QPointF(x, rect.bottom() - 10))
    p.restore()


class AlignPop(QFrame):
    """Align's little grid: ALIGN TO THE CANVAS, then Left/Middle/Right and Top/Middle/Bottom."""

    picked = Signal(str)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        from sprigcast.app import icons

        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setObjectName("alignPop")
        self.setStyleSheet(
            f"#alignPop {{ background: {theme.PANEL}; border: 1px solid {theme.EDGE_STRONG}; border-radius: 12px; }}"
            f"#alignHead {{ color: {theme.MUTED}; font-size: 10px; font-weight: 700; letter-spacing: 1px; }}"
            f"QToolButton {{ background: transparent; border: none; border-radius: 9px; color: {theme.MUTED};"
            " font-size: 11px; font-weight: 600; padding: 4px; }"
            f"QToolButton:hover {{ background: {theme.RAISED}; color: {theme.TEXT_BRIGHT}; }}")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 9, 10, 10)
        lay.setSpacing(6)
        head = QLabel(tr("ALIGN TO THE CANVAS"))
        head.setObjectName("alignHead")
        lay.addWidget(head)
        grid = QGridLayout()
        grid.setSpacing(2)
        self.buttons: dict[str, QToolButton] = {}
        for i, (key, word, icon_name) in enumerate(SIDES):
            button = QToolButton()
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            button.setIcon(icons.icon("pack:" + icon_name, theme.MUTED, ICON))
            button.setIconSize(QSize(ICON, ICON))
            button.setText(tr(word))
            button.setFixedSize(64, 50)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setToolTip(tr("Line it up with the canvas's {side}", side=tr(SIDE_WORDS[key])))
            button.clicked.connect(lambda _=False, k=key: self._pick(k))
            grid.addWidget(button, i // 3, i % 3)
            self.buttons[key] = button
        lay.addLayout(grid)
        theme.own_font(self)  # (QToolButtons in a pop-up got the desktop's font on Ubuntu: Lichen, build 14)

    def _pick(self, key: str) -> None:
        self.picked.emit(key)
        self.close()


SIDE_WORDS = {"left": "left side", "h_middle": "middle across", "right": "right side", "top": "top edge",
              "v_middle": "middle down", "bottom": "bottom edge"}
