"""The leaf quick bar: a small pill over the picked leaf on Build's canvas (user 2026-12-16 "quick bar with words").

Settings, Fit, Fill, Center, Align, Lock and Crop, each an icon with its word under it, so placing a leaf needs no menu. It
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
    # (user 2027-01-02 "an easier way to access the settings other than right clicking"; Petal B1) Settings first
    ("settings", "Settings", "gear", "Open its settings"),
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


def clear(corners, height: float, area: QRectF) -> bool:
    """Is there room for a pill this tall above or below the leaf, so it covers none of it?"""
    ys = [c.y() for c in corners]
    return min(ys) - GAP - height >= area.top() + 4 or max(ys) + GAP + height <= area.bottom() - 4


def small_size() -> tuple[float, float]:
    """The icons-only pill's width and height."""
    return len(CELLS) * SMALL_W + DIVIDER_W + 2 * PAD, SMALL_H + 2 * PAD


FOLD_COLUMNS = 4  # folded: two rows, Settings to Center on top, Align, Lock and Crop under them


def block_size(words: bool) -> tuple[float, float]:
    """The pill folded into two rows, to stand beside a leaf as tall as the canvas."""
    cw, ch = (CELL_W, CELL_H) if words else (SMALL_W, SMALL_H)
    rows = -(-len(CELLS) // FOLD_COLUMNS)
    return FOLD_COLUMNS * cw + 2 * PAD, rows * ch + 2 * PAD


def beside(corners, width: float, height: float, area: QRectF) -> QRectF | None:
    """The folded pill beside the leaf (right, else left), level with its middle, or None when neither side has
    room. (Lichen, build 16: on a short Vertical canvas the bar sat across the picked leaf and hid it.)"""
    xs, ys = [c.x() for c in corners], [c.y() for c in corners]
    if height > area.height() - 8:
        return None
    top = max(area.top() + 4, min((min(ys) + max(ys) - height) / 2, area.bottom() - 4 - height))
    if max(xs) + GAP + width <= area.right() - 4:
        return QRectF(max(xs) + GAP, top, width, height)
    if min(xs) - GAP - width >= area.left() + 4:
        return QRectF(min(xs) - GAP - width, top, width, height)
    return None


def place(corners, width: float, height: float, area: QRectF) -> QRectF:
    """Where the pill goes for a leaf whose box has these widget corners: centred above it, else below it, else
    (no room either side: a leaf as tall as the canvas) along the preview's top or bottom edge, whichever covers less
    of the leaf, kept on the preview `area`. (Lichen, build 16: on a short Vertical canvas it sat across the middle of
    the picked leaf and hid it.)"""
    xs, ys = [c.x() for c in corners], [c.y() for c in corners]
    left = (min(xs) + max(xs) - width) / 2
    above, below = min(ys) - GAP - height, max(ys) + GAP
    if above >= area.top() + 4:
        top = above
    elif below + height <= area.bottom() - 4:
        top = below
    else:
        up, down = area.top() + 4, area.bottom() - 4 - height

        def covers(at: float) -> float:
            return max(0.0, min(at + height, max(ys)) - max(at, min(ys)))

        top = up if covers(up) <= covers(down) else down
    left = max(area.left() + 4, min(left, area.right() - 4 - width))
    top = max(area.top() + 4, min(top, area.bottom() - 4 - height))
    return QRectF(left, top, width, height)


def cells(pill: QRectF, words: bool) -> dict[str, QRectF]:
    """Each cell's rect in the pill, by key."""
    cw, ch = (CELL_W, CELL_H) if words else (SMALL_W, SMALL_H)
    out, x = {}, pill.left() + PAD
    if folded(pill, words):  # two rows
        for i, (key, *_rest) in enumerate(CELLS):
            out[key] = QRectF(pill.left() + PAD + (i % FOLD_COLUMNS) * cw,
                              pill.top() + PAD + (i // FOLD_COLUMNS) * ch, cw, ch)
        return out
    for key, *_ in CELLS:
        out[key] = QRectF(x, pill.top() + PAD, cw, ch)
        x += cw + (DIVIDER_W if key == DIVIDER_AFTER else 0)
    return out


def folded(pill: QRectF, words: bool) -> bool:
    """Is this pill the two-row one (block_size)?"""
    return pill.height() > 1.5 * ((CELL_H if words else SMALL_H) + 2 * PAD)


def tooltip(key: str, locked: bool, cropping: bool) -> str:
    if key == "lock":
        return tr("Unlock it, so it can be moved and sized again") if locked else tr(
            next(c[3] for c in CELLS if c[0] == "lock"))
    if key == "settings":
        return tr("Open its settings")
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
    # (0.8 flat, Petal set 11) one panel, one 1 px edge, no drawn shadow; the tool that's on sits raised in it
    p.setPen(QPen(QColor(theme.EDGE_STRONG), 1))
    p.setBrush(QColor(theme.PANE_FILL))
    p.drawRoundedRect(pill.adjusted(0.5, 0.5, -0.5, -0.5), radius, radius)
    rects = cells(pill, words)
    small = QFont(font)
    small.setPixelSize(11)
    small.setWeight(QFont.Weight.DemiBold)
    p.setFont(small)
    for key, word, icon_name, _tip in CELLS:
        rect = rects[key]
        on = (key == "lock" and locked) or (key == "crop" and cropping and not locked)
        off = locked and key not in ("lock", "settings")  # a locked leaf's settings still open
        if on:
            _raised(p, rect.adjusted(2, 2, -2, -2))
        elif key == hover and not off:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(theme.RAISED))
            p.drawRoundedRect(rect.adjusted(2, 2, -2, -2), 10, 10)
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
        if key == DIVIDER_AFTER and not folded(pill, words):
            x = rect.right() + DIVIDER_W / 2
            p.setPen(QPen(QColor(theme.EDGE_STRONG), 1))
            p.drawLine(QPointF(x, rect.top() + 10), QPointF(x, rect.bottom() - 10))
    p.restore()


def _raised(p: QPainter, rect: QRectF) -> None:
    """A tool that's on (Lock, Crop): the raised-button look painted (light line, a touch lighter at the top, rim
    with a deeper foot edge), so it reads as pressed in to stay on, like the app's buttons."""
    from PySide6.QtGui import QLinearGradient

    base = QColor(theme.RAISED)
    fill = QLinearGradient(rect.topLeft(), rect.bottomLeft())
    fill.setColorAt(0.0, QColor(theme.shade(theme.RAISED, 0.1)))
    fill.setColorAt(1.0, QColor(theme.shade(theme.RAISED, -0.06)))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(theme.foot_edge(theme.EDGE_STRONG)))
    p.drawRoundedRect(rect, 10, 10)
    p.setBrush(QColor(theme.EDGE_STRONG))
    p.drawRoundedRect(rect.adjusted(0, 0, 0, -1), 10, 10)
    p.setBrush(fill)
    inner = rect.adjusted(1, 1, -1, -1)
    p.drawRoundedRect(inner, 9, 9)
    light = QColor(theme.mix(base.name(), "#ffffff", 0.3))
    light.setAlpha(150)
    p.setPen(QPen(light, 1))
    p.drawLine(QPointF(inner.left() + 8, inner.top() + 0.5), QPointF(inner.right() - 8, inner.top() + 0.5))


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
