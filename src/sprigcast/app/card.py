"""A rounded card pop-up, the shape every small SprigCast dialog shares (no square window frame).

    ╭──────────────────────────────╮
    │ Title                        │
    │ ...body...                   │
    │            Cancel  [ Do it ] │
    ╰──────────────────────────────╯

Drag it by any empty spot. Esc cancels, Enter presses the main button.
"""

from __future__ import annotations

import contextlib
import logging
import time

from PySide6.QtCore import QEvent, QObject, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizeGrip,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from sprigcast.app import theme
from sprigcast.core.lang import tr, tt

log = logging.getLogger(__name__)

FIELD_STYLE = (
    # (V1 mockup .field: a rounded box, not a pill, with the field's own fill and edge and medium-weight words)
    f"QLineEdit {{ background: {theme.FIELD}; border: 1px solid {theme.FIELD_EDGE}; border-radius: 10px;"
    f" padding: 7px 10px; color: {theme.TEXT_BRIGHT}; font-weight: 700; placeholder-text-color: {theme.LABEL}; }}"
    # (user 2026-12-03) crisp words, and a hint that reads instead of fading to half
    f"QLineEdit:focus {{ border-color: {theme.ACCENT}; }}"
)
# (V1 mockup .btn.go: the pop-up's one big button, 16 px and heavy)
# Every button along a pop-up's bottom (and in the Tools and Help windows) has this one shape, whatever its colour:
# Cancel was a smaller, thinner pill than Save beside it (user on the PC, 2026-12-03: "some bigger, others smaller")
DANGER_WORDS = frozenset({"Remove", "Delete", "Clear", "Forget", "Uninstall", "Remove All", "Delete All", "Clear All"})
PILL_SHAPE = "QPushButton { border-radius: 20px; padding: 9px 30px; font-size: 16px; font-weight: 800; min-height: 20px; }"
CANCEL_PILL = theme.button_style(20, "9px 30px") + theme.CANCEL_COLORS + PILL_SHAPE
PRIMARY_PILL = theme.PRIMARY_STYLE + PILL_SHAPE + \
    f"QPushButton:disabled {{ background: transparent; color: {theme.MUTED}; border: 1px solid {theme.BUTTON_OFF_EDGE}; }}"
SAVE_PILL = PRIMARY_PILL + theme.SAVE_COLORS  # every big Save: light green, faded (not grey) when nothing changed
# (0.8 flat) a small button riding in a flat title bar: 28 px in the 40 px bar (Petal 412/413). Its own min-height, as
# SMALL_SHAPE's 18 px plus padding made 32 px whatever setFixedHeight said.
BAR_BUTTON = ("QPushButton { border-radius: 14px; padding: 0px 14px; font-size: 13px; font-weight: 800;"
              " min-height: 26px; max-height: 26px; }")
SMALL_SHAPE = ("QPushButton { border-radius: 16px; padding: 6px 18px; font-size: 14px; font-weight: 800;"
               " min-height: 18px; }")


def browse_pill(words: str = "Browse…"):
    """(user 2026-12-15 "Browse and use default does not use branded style") a folder or file pick: the raised
    pearl pill with the folder icon, the same everywhere a path is picked."""
    from PySide6.QtCore import QSize
    from PySide6.QtWidgets import QPushButton

    from sprigcast.app import icons

    return browse_look(QPushButton(tt(words)))


def browse_look(button):
    """Any file or folder pick button (Browse…, Choose…, Change) in browse_pill's look, keeping its words."""
    from PySide6.QtCore import QSize

    from sprigcast.app import icons

    button.setIcon(icons.icon("folder", theme.TEXT_BRIGHT, 16))
    button.setIconSize(QSize(16, 16))
    button.setStyleSheet(theme.button_style(16, "6px 18px") + SMALL_SHAPE)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setAutoDefault(False)
    return button


def default_pill(words: str = "Use Default"):
    """Back to SprigCast's own choice: the amber Defaults pill (colour sheet: amber = put it back)."""
    from PySide6.QtWidgets import QPushButton

    button = QPushButton(tt(words))
    button.setStyleSheet(PRIMARY_PILL + theme.RESET_COLORS + SMALL_SHAPE)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setAutoDefault(False)
    return button


SECTION_NAME = "sectionCard"
SECTION_STYLE = (f"#{SECTION_NAME} {{ background: {theme.SECTION}; border: 1px solid {theme.SECTION_EDGE};"
                 " border-radius: 18px; }")


def section(title: str = "", spacing: int = 12) -> tuple[QFrame, QVBoxLayout]:
    """A titled section card, the way every area groups its parts (user 2026-11-25): its own rounded card with a
    visible edge on the panel, so sections never blend into one flat surface. Returns (the card, its layout)."""
    frame = QFrame()
    frame.setObjectName(SECTION_NAME)
    frame.setStyleSheet(SECTION_STYLE)
    box = QVBoxLayout(frame)
    box.setContentsMargins(18, 14, 18, 16)
    box.setSpacing(spacing)
    if title:
        box.addWidget(section_title(title))
    return frame, box


def flat_section(title: str = "", spacing: int = 10, margins=(24, 12, 20, 12)) -> tuple[QFrame, QVBoxLayout]:
    """(0.8 flat, Petal pc-08) a section with no card: a tinted title bar between two hairlines, edge to edge, over
    its contents. Returns (the section, the layout under the bar). Put it in a body with no side margins."""
    frame = QFrame()
    frame.setObjectName("flatSection")
    frame.setStyleSheet("#flatSection { background: transparent; border: none; }")
    outer = QVBoxLayout(frame)
    outer.setContentsMargins(0, 0, 0, 0)
    outer.setSpacing(0)
    if title:
        bar = QLabel(tt(title))
        bar.setObjectName("flatBar")
        bar.setStyleSheet(f"#flatBar {{ background: {theme.PANE_TITLE}; color: {theme.TEXT_BRIGHT}; font-weight: 800;"
                          f" font-size: {theme.SECTION_TITLE_PX - 1}px; padding: 8px 20px 8px 20px;"  # (Petal 411) one left edge with the labels
                          f" border: none; border-top: 1px solid {theme.PANE_LINE}; border-bottom: 1px solid {theme.PANE_LINE}; }}")
        bar.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)  # (Hemlock) never a tall bar
        outer.addWidget(bar)
        frame.bar = bar
    box = QVBoxLayout()
    box.setContentsMargins(*margins)
    box.setSpacing(spacing)
    outer.addLayout(box)
    return frame, box


class _FlatBarPainter(QObject):
    """Paints a section card's title row as a flat_section bar: the tint edge to edge, a hairline over and under."""

    def eventFilter(self, frame, event) -> bool:  # noqa: N802
        if event.type() == QEvent.Type.Paint:
            paint_flat_bar(frame)
        return False


def paint_flat_bar(frame) -> None:
    """The tinted bar under a flat section's title (also called by lift, which paints a raised button's host itself:
    a Sign In in a step's bar left that step with no bar, Petal 12-27)."""
    title = getattr(frame, "flat_title", None)
    if title is not None and title.isVisible():
        bottom = title.geometry().bottom() + 10
        row = getattr(frame, "flat_row", None)
        if row is not None:
            bottom = max(bottom, row.geometry().bottom() + 6)
        bottom = frame.property("flatBarH") or bottom  # (one height for every bar side by side)
        p = QPainter(frame)
        p.fillRect(0, 0, frame.width(), bottom, QColor(theme.PANE_TITLE))
        p.setPen(QColor(theme.PANE_LINE))
        if getattr(frame, "flat_line_on_top", True):
            p.drawLine(0, 0, frame.width(), 0)
        p.drawLine(0, bottom, frame.width(), bottom)
        p.end()


_flat_bar_painter = None


def flatten_section(frame: QFrame, line_on_top: bool = True, edge: bool = False) -> QFrame:
    """(0.8 flat) a section() card made flat in place: no card or edge, its title on a tinted bar edge to edge,
    the contents on the pane at the bar's left edge. For a card a dialog builds and fills itself (so its layout
    stays the one its code adds to). edge: the contents run edge to edge (lined rows that bring their own 20 px)."""
    global _flat_bar_painter
    from PySide6.QtWidgets import QLabel as _Label

    if _flat_bar_painter is None:
        _flat_bar_painter = _FlatBarPainter()
    frame.setStyleSheet(f"#{frame.objectName() or SECTION_NAME} {{ background: transparent; border: none; }}")
    box = frame.layout()
    title = box.itemAt(0).widget() if box.count() else None
    first = box.itemAt(0).layout() if box.count() else None
    if title is None and first is not None and first.count():
        # (Hemlock 12-25) a title row: the title with a button beside it (Your AI's Setup Guide), or a step's number
        # before it, rides in the bar
        named = [first.itemAt(i).widget() for i in range(first.count())]
        named = [w for w in named if isinstance(w, _Label) and w.objectName() == "sectionTitle"]
        if isinstance(first.itemAt(0).widget(), _Label) or named:
            title = named[0] if named else first.itemAt(0).widget()
            frame.flat_row = first
    if isinstance(title, _Label) and title.objectName() == "sectionTitle":
        title.setStyleSheet(title.styleSheet() + f" font-size: {theme.SECTION_TITLE_PX - 1}px;"
                            + (" padding-left: 20px; padding-right: 20px;" if edge else ""))
        frame.flat_title = title
        frame.flat_line_on_top = line_on_top
        box.setContentsMargins(*((0, 9, 0, 0) if edge else (20, 9, 20, 14)))
        box.insertSpacing(1, max(0, (10 if edge else 20) - box.spacing()))  # the contents under the bar
        frame.installEventFilter(_flat_bar_painter)
    else:  # no title: a flat block over a hairline
        frame.setStyleSheet(f"#{frame.objectName() or SECTION_NAME} {{ background: transparent; border: none;"
                            f" border-bottom: 1px solid {theme.PANE_LINE}; border-radius: 0px; }}")
        box.setContentsMargins(*((0, 0, 0, 0) if edge else (20, 12, 20, 14)))
    return frame


def flatten_all(root: QWidget, edge: bool = False) -> None:
    """(0.8 flat) every rounded section() card under root made flat in place (flatten_section), once each. For a
    pop-up that builds its cards with section(): call it after they're made."""
    for frame in root.findChildren(QFrame, SECTION_NAME):
        if not frame.property("flatDone"):
            frame.setProperty("flatDone", True)
            flatten_section(frame, edge=edge)


def flat_bar_row(frame: QFrame) -> QHBoxLayout:
    """A layout inside a flat_section's title bar, just right of its words, for a quiet note and a small button that
    ride in the bar (Petal's New Sprig / Add a Leaf). The bar becomes 40 px with side padding only, since a layout
    works inside the padding."""
    bar = frame.bar
    bar.setStyleSheet(bar.styleSheet().replace("padding: 8px 20px 8px 20px;", "padding: 0px 20px 0px 20px;"))
    bar.setFixedHeight(40)
    row = QHBoxLayout(bar)
    row.setContentsMargins(bar.fontMetrics().horizontalAdvance(bar.text()) + 10, 0, 0, 0)
    row.setSpacing(10)
    return row


def section_title(text: str) -> QLabel:
    heading = QLabel(tt(text))
    heading.setObjectName("sectionTitle")
    heading.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 800; font-size: {theme.SECTION_TITLE_PX}px;"
                          " background: transparent;")
    return heading


def field_label(text: str) -> QLabel:
    label = QLabel(tt(text))
    label.setStyleSheet(f"color: {theme.LABEL}; font-weight: 700; background: transparent;")
    return label


def screen_room(widget: QWidget):
    """The free part (no taskbar) of the screen a window is on, or None."""
    from PySide6.QtGui import QGuiApplication

    screen = QWidget.screen(widget) if widget is not None else None  # (a pop-up may call a field "screen")
    screen = screen or QGuiApplication.primaryScreen()
    return screen.availableGeometry() if screen is not None else None


class ShrinkEdit(QLineEdit):
    """A one-line name that draws a little smaller, down to `least` px, rather than being cut when its box is
    narrow (the Build inspector's name at 1366 px showed "Display Captur", clip scan 2026-12-03)."""

    def __init__(self, largest: int = 18, least: int = 13, weight=None):
        super().__init__()
        self._largest, self._least = largest, least
        font = self.font()
        font.setWeight(weight or font.Weight.Bold)
        font.setPixelSize(largest)
        self.setFont(font)
        self.textChanged.connect(lambda *_: self._shrink())

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._shrink()

    def _shrink(self) -> None:
        from PySide6.QtGui import QFontMetrics

        room = self.contentsRect().width() - 8
        font = self.font()
        size = self._largest
        while size > self._least:
            font.setPixelSize(size)
            if QFontMetrics(font).horizontalAdvance(self.text() or self.placeholderText()) <= room:
                break
            size -= 1
        if font.pixelSize() != size or self.font().pixelSize() != size:
            font.setPixelSize(size)
            self.setFont(font)

    def _cut(self) -> bool:
        from PySide6.QtGui import QFontMetrics

        return QFontMetrics(self.font()).horizontalAdvance(self.text()) > self.contentsRect().width() - 8

    def paintEvent(self, event) -> None:  # noqa: N802
        """(Dew's sweep 11) still too long at the least size: it ends in "…" while you're not typing in it, never
        cut off mid-letter ("NC Watch Party" lost its end in a small window)."""
        if self.hasFocus() or not self.text() or not self._cut():
            super().paintEvent(event)
            return
        from PySide6.QtGui import QFontMetrics, QPainter, QPalette
        from PySide6.QtWidgets import QStyle, QStyleOptionFrame

        p = QPainter(self)
        option = QStyleOptionFrame()
        self.initStyleOption(option)
        self.style().drawPrimitive(QStyle.PrimitiveElement.PE_PanelLineEdit, option, p, self)
        room = self.style().subElementRect(QStyle.SubElement.SE_LineEditContents, option, self)
        room = room.marginsRemoved(self.textMargins()).adjusted(2, 0, -2, 0)
        p.setFont(self.font())
        p.setPen(self.palette().color(QPalette.ColorRole.Text))
        p.drawText(room, int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
                   QFontMetrics(self.font()).elidedText(self.text(), Qt.TextElideMode.ElideRight, room.width()))
        p.end()



class NameRow(QWidget):
    """A ShrinkEdit name with a pill beside it, or the pill on a line under the name when the name, even at its
    least size, would be cut beside it (Lichen, build 19 Ubuntu: "Bloom pa…" beside "Also in Horizontal")."""

    def __init__(self, name: ShrinkEdit, side: QWidget, spacing: int = 8):
        super().__init__()
        from PySide6.QtWidgets import QBoxLayout

        self.name, self.side = name, side
        self._box = QBoxLayout(QBoxLayout.Direction.LeftToRight, self)
        self._box.setContentsMargins(0, 0, 0, 0)
        self._box.setSpacing(spacing)
        self._box.addWidget(name, 1)
        self._box.addWidget(side, 0, Qt.AlignmentFlag.AlignVCenter)
        name.textChanged.connect(lambda *_: self.refit())

    def _needed(self) -> int:
        from PySide6.QtGui import QFontMetrics

        font = self.name.font()
        font.setPixelSize(self.name._least)
        edges = self.name.width() - self.name.contentsRect().width() + 8
        need = QFontMetrics(font).horizontalAdvance(self.name.text()) + edges
        if not self.side.isHidden():
            need += self._box.spacing() + self.side.sizeHint().width()
        return need

    def refit(self) -> None:
        from PySide6.QtWidgets import QBoxLayout

        beside = self.side.isHidden() or self.width() <= 0 or self._needed() <= self.width()
        wanted = QBoxLayout.Direction.LeftToRight if beside else QBoxLayout.Direction.TopToBottom
        if self._box.direction() != wanted:
            self._box.setDirection(wanted)
            self._box.setAlignment(self.side, Qt.AlignmentFlag.AlignVCenter if beside else Qt.AlignmentFlag.AlignLeft)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self.refit()


SHORT_ROLE = Qt.ItemDataRole.UserRole + 7  # an item's shorter words, shown closed when the whole label won't fit


class ElideCombo(QComboBox):
    """A drop-down whose picked words end in "…" when the box is narrower than them, never cut off mid-letter
    (Dew's sweep 19: "Microphone (NVIDIA Broadcast" in Tools > Sound). The whole name is in its tooltip."""

    def paintEvent(self, event) -> None:  # noqa: N802
        from PySide6.QtWidgets import QStyle, QStyleOptionComboBox, QStylePainter

        p = QStylePainter(self)
        option = QStyleOptionComboBox()
        self.initStyleOption(option)
        p.drawComplexControl(QStyle.ComplexControl.CC_ComboBox, option)
        room = self.style().subControlRect(QStyle.ComplexControl.CC_ComboBox, option,
                                           QStyle.SubControl.SC_ComboBoxEditField, self)
        icon = option.iconSize.width() + 4 if not option.currentIcon.isNull() else 0
        if self.currentIndex() < 0:
            option.currentText = self.placeholderText()  # (nothing picked yet)
        width = max(0, room.width() - icon - 4)
        short = self.itemData(self.currentIndex(), SHORT_ROLE) if self.currentIndex() >= 0 else None
        if short and self.fontMetrics().horizontalAdvance(option.currentText) > width:
            option.currentText = str(short)  # (Petal) "Money Gun (50…" read as 50 coins: the name alone, never a cut price
        option.currentText = self.fontMetrics().elidedText(option.currentText, Qt.TextElideMode.ElideRight, width)
        p.drawControl(QStyle.ControlElement.CE_ComboBoxLabel, option)


def fit_texts(root: QWidget) -> int:
    """Every box in a window as wide as its own words, measured with the fonts this PC really draws: a box given a
    fixed width (a spin box, a button, a one-line label, a drop-down) that its text has outgrown is widened to fit.
    Widths were set from the cloud's narrower fonts, and Windows' wider ones cut "Set by Twitch" and "Automatic"
    short (user's PC, 2026-12-03: "make sure nothing clips... it adjusts to smaller and larger screens"). Run once as
    a window shows; it only looks at boxes of one fixed width, so it is a few ms. Returns how many it widened."""
    from PySide6.QtWidgets import QAbstractSpinBox, QComboBox, QLabel, QPushButton, QToolButton

    widened = 0
    for box in root.findChildren(QWidget):
        if box.minimumWidth() != box.maximumWidth() or box.maximumWidth() <= 0 or box.isHidden():
            continue  # sized by its layout, which already asks for its words
        if box.property("snug"):
            continue  # already sized from its own words in this PC's font (Qt's hint for a spin box overshoots)
        need = 0
        if isinstance(box, QLabel):
            if box.wordWrap() or not box.text() or box.pixmap() is not None and not box.pixmap().isNull():
                continue
            if box.textFormat() == Qt.TextFormat.RichText or "<" in box.text():
                continue  # rich text measures its own way
            need = box.sizeHint().width()
        elif isinstance(box, (QPushButton, QToolButton)):
            if not box.text():
                continue  # an icon button keeps its size
            need = box.sizeHint().width()
        elif isinstance(box, QAbstractSpinBox):
            need = box.sizeHint().width()  # counts the special text ("Set by Twitch"), the prefix and the suffix
        elif isinstance(box, QComboBox):
            if not box.currentText():
                continue
            need = box.fontMetrics().horizontalAdvance(box.currentText()) + 44  # the words, padding and the arrow
        if need > box.width() and need > box.minimumWidth():
            box.setFixedWidth(need)
            widened += 1
    return widened


def name_icon_buttons(root: QWidget) -> int:
    """Every icon-only button gets its tooltip as its name for screen readers: Windows' UI Automation heard no
    name on the menu, search and settings buttons (Dew, V1 build 2 on the PC, 2026-12-04). Returns how many."""
    from PySide6.QtWidgets import QAbstractButton

    named = 0
    for button in root.findChildren(QAbstractButton):
        if button.text().strip() or button.accessibleName():
            continue
        tip = button.toolTip().split("\n")[0].strip()
        if tip and "<" not in tip:
            button.setAccessibleName(tip)
            named += 1
    return named


def fit_window(window: QWidget, tallest: float = 0.92) -> None:
    """One rule for every window and pop-up as it shows: words never cut, and never taller or wider than the free
    part of its screen (about 92% of it at most), its body scrolling inside instead of running off the edge."""
    fit_texts(window)
    name_icon_buttons(window)
    room = screen_room(window)
    if room is not None and not room.isEmpty():
        top = round(room.height() * tallest)
        if QWidget.height(window) > top and QWidget.minimumHeight(window) < top or QWidget.minimumHeight(window) > top:
            QWidget.setMinimumHeight(window, min(QWidget.minimumHeight(window), top))
            QWidget.resize(window, QWidget.width(window), min(QWidget.height(window), top))
    keep_on_screen(window)


def keep_on_screen(window: QWidget) -> None:
    """No bigger than the free part of its screen, and wholly on it: a pop-up centered on a window at a screen's
    edge, or taller than a small screen, ran past it (a 1600x900 all-in-one, 2026-11-23)."""
    room = screen_room(window)
    if room is None or room.isEmpty():
        return
    width, height = QWidget.width(window), QWidget.height(window)  # (fields may be called "size" or "width")
    # A window with Windows' own frame (Settings) is its title bar and edges bigger than its inside: the inside
    # is fitted to what's left, or the bottom, Save among it, ran under the taskbar on a 1280x720 screen at 150%.
    outer = QWidget.frameGeometry(window)
    extra_w, extra_h = max(0, outer.width() - width), max(0, outer.height() - height)
    room_w, room_h = room.width() - extra_w, room.height() - extra_h
    if width > room_w or height > room_h:
        small = QWidget.minimumSize(window)
        QWidget.setMinimumSize(window, min(small.width(), room_w), min(small.height(), room_h))
        QWidget.resize(window, min(width, room_w), min(height, room_h))
    frame = QWidget.frameGeometry(window)
    x = min(max(frame.x(), room.left()), room.left() + room.width() - frame.width())
    y = min(max(frame.y(), room.top()), room.top() + room.height() - frame.height())
    if (x, y) != (frame.x(), frame.y()):
        QWidget.move(window, max(x, room.left()), max(y, room.top()))


def fit_width(scroll: QScrollArea) -> None:
    """Nothing in a pop-up's body asks to be wider than the card: a drop-down sized to its longest item (a window
    title) made Window capture's body 715 px in a 434 px card, and its fields, switches and Save were cut off at
    the right (PC 2026-11-25). Such a drop-down cuts long items short with … instead, as combo() does."""
    inner = scroll.widget()
    if inner is None:
        return
    for box in inner.findChildren(QComboBox):
        if box.sizeAdjustPolicy() == QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon:
            continue
        policy = box.sizePolicy()
        if policy.horizontalPolicy() == QSizePolicy.Policy.Fixed or box.minimumWidth() > 0:
            continue  # a size set on purpose stays
        box.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        box.setMinimumContentsLength(min(box.minimumContentsLength() or 12, 12))
        # Qt keeps the minimum it worked out from the longest item even after the policy changes: a set minimum
        # (what the new policy asks for) is what the layout goes by instead.
        box.setMinimumWidth(min(box.minimumSizeHint().width(), box.sizeHint().width()))
        policy.setHorizontalPolicy(QSizePolicy.Policy.Expanding)
        box.setSizePolicy(policy)
        box.view().setTextElideMode(Qt.TextElideMode.ElideMiddle)


class FitScroll(QScrollArea):
    """A pop-up's body: as tall as what's in it, up to what its screen has room for, then it scrolls. The pop-ups
    are as tall as their content, and Text from a file needed 926 px: more than a 900 px screen has free."""

    def __init__(self, chrome: int, parent: QWidget | None = None):
        super().__init__(parent)
        self.chrome = chrome  # the window's height around this scroll area (margins, shadow)
        # (U1 size check: Help SprigCast Grow ran 5 px under a 768 screen's taskbar) rows under the scrolling part,
        # measured as they are now: a button row that grows after it's added (a taller Send) still leaves its room
        self.below: list[tuple[QWidget, int]] = []
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)  # until it doesn't fit (_refit)
        self.setStyleSheet("QScrollArea { background: transparent; }")
        self.viewport().setStyleSheet("background: transparent")

    def setWidget(self, widget: QWidget) -> None:  # noqa: N802
        self._needed = None
        super().setWidget(widget)
        widget.installEventFilter(self)  # its layout changing (rows shown or hidden) resizes the pop-up

    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        if watched is self.widget() and event.type() in (QEvent.Type.LayoutRequest, QEvent.Type.Resize):
            self._needed = None  # what's in it changed: measured again when next asked
            if (self.hosted or self.fills) and event.type() == QEvent.Type.LayoutRequest:
                QTimer.singleShot(0, self, self._fit_hosted)
            self.updateGeometry()
            if not self._refit_queued:
                self._refit_queued = True
                QTimer.singleShot(0, self, self._refit)
        return super().eventFilter(watched, event)

    _refit_queued = False
    _needed: tuple | None = None  # (what it was measured at, the height): _need until the content or size changes

    def resizeEvent(self, event) -> None:  # noqa: N802
        self._needed = None
        super().resizeEvent(event)
        if self.hosted or self.fills:
            self._fit_hosted()

    def _fit_hosted(self) -> None:
        """(Hemlock 12-25) hosted in a page: what's in it fills the room and scrolls only below its true minimum.
        A resizable scroll area lays its widget out at the widget's height-for-width (its wrapped words at their
        tallest), so Chat > Commands scrolled 33 px with room to spare and its editor had two scroll bars."""
        inner = self.widget()
        if inner is None:
            return
        if self.widgetResizable():
            self.setWidgetResizable(False)
        room = self.viewport().size()
        least = inner.minimumSizeHint().height()
        # as a resizable scroll area does it (its height-for-width, at least the room), except below
        need = inner.heightForWidth(room.width()) if inner.hasHeightForWidth() else least
        if self.fills:
            # (Petal B5 24) a pop-up that fills its screen: the height its parts can't go below, not the height they'd
            # like (a page's height-for-width is its tallest); Chat Bot's Timed Actions scrolled 44 px with nothing
            # more to show. Laid out at the room's height, wrapped words still get what they need from the stretch.
            need = least
        if need > room.height():
            # a part that scrolls inside itself (Commands' editor) gives up what it can shrink by; nothing else does,
            # so wrapped words keep their whole height and this one scrolls (Ignore List's chips, Hemlock)
            give = sum(max(0, area.height() - max(60, area.minimumSizeHint().height()))
                       for area in inner.findChildren(QScrollArea)
                       if area.isVisibleTo(inner) and area.widget() is not None
                       and area.verticalScrollBarPolicy() != Qt.ScrollBarPolicy.ScrollBarAlwaysOff
                       and area.widget().sizeHint().height() > area.viewport().height())  # it scrolls already
            need = max(room.height(), need - give)
        # never narrower than it can be laid out (the panes would draw over each other), as a resizable area does
        inner.resize(max(room.width(), inner.minimumSizeHint().width()), max(room.height(), need, least))

    def viewportEvent(self, event) -> bool:  # noqa: N802
        if (self.hosted or self.fills) and event.type() == QEvent.Type.Resize:  # a scroll bar coming or going: width
            QTimer.singleShot(0, self, self._fit_hosted)
        return super().viewportEvent(event)

    def _need(self) -> int:
        """The height that shows everything at the width the pop-up has (no scroll bar taking any of it). Kept
        until what's in it or its size changes: sizeHint and minimumSizeHint each asked for it on every layout pass,
        and each time the whole body was measured three ways. On a 4 GB PC that held the Twitch details pop-up for
        8 s while live and the End the stream? card for 12.8 s (Mikedog151, 2026-12-04, report SC-2MHNVN)."""
        card = self.parentWidget()
        at = (self.isVisible(), self.width(), card.minimumWidth() if card is not None else 0,
              self.verticalScrollBarPolicy(),
              self.isVisible() and self.verticalScrollBar().maximum() > 0)
        kept = self._needed
        if kept is not None and kept[0] == at:
            return kept[1]
        height = self._measure()
        self._needed = (at, height)
        return height

    def _measure(self) -> int:
        inner = self.widget()
        wide = self.width() if self.isVisible() else 0
        card = self.parentWidget()
        if wide <= 0 and card is not None and card.layout() is not None:
            margins = card.layout().contentsMargins()
            wide = card.minimumWidth() - margins.left() - margins.right() - 2  # (the card's edge)
        height = inner.sizeHint().height()
        if wide > 0 and inner.hasHeightForWidth():
            height = inner.heightForWidth(wide)
        # Never less than what it can't be squeezed below, nor than what it really laid out at: on the PC the
        # Android Screen pop-up was asked for less, had a scroll bar with room to spare, and Cancel and Save sat
        # cut off at its bottom (2026-11-26).
        height = max(height, inner.minimumSizeHint().height())
        if self.isVisible() and self.verticalScrollBar().maximum() > 0:
            height = max(height, inner.height())
        return height

    def _refit(self) -> None:
        """Everything showing, and a scroll bar only when the screen is too small for it all."""
        self._refit_queued = False
        if self.widget() is None:
            return
        fits = not self.hosted and not self.fills and self._need() <= self._room()
        want = Qt.ScrollBarPolicy.ScrollBarAlwaysOff if fits else Qt.ScrollBarPolicy.ScrollBarAsNeeded
        if self.verticalScrollBarPolicy() != want:
            self.setVerticalScrollBarPolicy(want)
        if not fits and not self.hosted and not self.fills:
            QTimer.singleShot(0, self, self._room_for_bar)
        if self.fills and not getattr(self, "_said_fills", False) and self._need() > self._room():
            self._said_fills = True  # (Petal B5 24) once: this pop-up is taller than its screen, so its parts give
            logging.getLogger(__name__).info("pop-up: %s wants %d px, its screen has %d; its parts fill what there is",
                     type(self.window()).__name__, self._need(), self._room())
        self.updateGeometry()
        window = self.window()
        if window is not None and window.isVisible() and window.layout() is not None:
            window.layout().activate()

    def _room_for_bar(self) -> None:
        """(size check, Acorn Toss under the shared top) a pop-up of a set width that starts to scroll: its scroll
        bar took 18 px and the rows were cut 4 px at their right. The card and window grow by what's missing."""
        inner = self.widget()
        if inner is None or not self.verticalScrollBar().isVisible():
            return
        short = inner.minimumSizeHint().width() - self.viewport().width()
        if short <= 0:
            return
        grown = False
        for part in (self.parentWidget(), self.window()):
            if part is not None and part.minimumWidth() == part.maximumWidth() and part.minimumWidth() > 0:
                part.setFixedWidth(part.minimumWidth() + short)
                grown = True
        if grown:
            self.window().adjustSize()

    def _room(self) -> int:
        window = self.window()
        room = screen_room(window)
        if room is None or room.isEmpty():
            return 100_000
        top = getattr(window, "kept_top", None)  # (a plugin's pop-up: its top stays where the others' are)
        if top is not None and room.top() <= top < room.bottom():
            return room.bottom() + 1 - top - self.around()
        return room.height() - self.around()

    def around(self) -> int:
        """The window's height around this scroll area: margins, shadow and the rows under it as they are now."""
        return self.chrome + sum(max(w.sizeHint().height(), w.height() if w.isVisible() else 0) + gap
                                 for w, gap in self.below if not w.isHidden())

    def sizeHint(self) -> QSize:  # noqa: N802
        inner = self.widget()
        if inner is None:
            return super().sizeHint()
        return QSize(inner.sizeHint().width(), max(60, min(self._need(), self._room())))

    hosted = False  # (One Chat) inside another window's page: it scrolls in whatever room the page gives it
    # (Petal B5 24) a pop-up whose parts can give (Chat Bot): as tall as it wants up to its screen, and there what's
    # in it fills the room as a hosted one does, scrolling only below its true minimum
    fills = False

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        if self.hosted:  # (Hemlock 12-25) asking for all of it made the Chat window taller than the screen
            return QSize(super().minimumSizeHint().width(), 60)
        return self.sizeHint()


def unit_after(unit: str) -> QLabel:
    """(Petal B5 21) a number box's unit in quiet words beside it, never inside the box ("ms", "s", "kbps")."""
    words = QLabel(tr(unit))
    words.setObjectName("unitAfter")
    words.setStyleSheet(f"color: {theme.LABEL}; font-weight: 600; background: transparent;")
    return words


def takes_enter(widget) -> bool:
    """A text box that does something with Enter itself: a returnPressed handler or a completer list, or a search box
    (one with a clear button: Enter there never presses the window's Save, Dew build 17 PC)."""
    if not isinstance(widget, QLineEdit):
        return False
    if widget.isClearButtonEnabled() or widget.objectName() == "settingsSearch":
        return True
    from PySide6.QtCore import SIGNAL

    return widget.completer() is not None or widget.receivers(SIGNAL("returnPressed()")) > 0


_place: list[tuple] = []  # (layout, style): where the next pop-up's card goes instead of its own window


@contextlib.contextmanager
def placed_in(layout, style: str):
    """The pop-up made in here has its card put in `layout`, wearing `style`, before anything is in it. Qt works out
    the look of everything in a card again each time the card is styled or moved, so a page of the Chat window that
    was filled first and moved after was styled three times over."""
    _place[:] = [(layout, style)]
    try:
        yield
    finally:
        _place.clear()


class EnterRule(QObject):
    """(Petal, build 16) Enter in a pop-up's text box pressed whichever button Qt picked (New Folder in Rewards, Mute
    in Video, Apps in App Sound): Enter presses the pop-up's own default button (Save), or a button that has the
    focus, and otherwise nothing."""

    def eventFilter(self, dialog, event) -> bool:  # noqa: N802
        if event.type() != QEvent.Type.KeyPress or event.key() not in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            return False
        if event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier:
            return False
        from PySide6.QtWidgets import QApplication, QPushButton, QToolButton

        focus = QApplication.focusWidget()
        if focus is None or focus.window() is not dialog:
            return False
        if isinstance(focus, (QPushButton, QToolButton)) and not focus.isCheckable():
            if focus.isEnabled():
                focus.click()
            return True
        # (only a button the pop-up named its default: Qt makes any button default that once had the focus)
        default = next((b for b in dialog.findChildren(QPushButton) if b.property("enterPresses")
                        and b.isEnabled() and b.isVisibleTo(dialog)), None)
        if default is not None:
            default.click()
        else:  # (log rule, user 12-31) a pop-up where Enter does nothing: one line each, to spot a missing Save
            title = dialog.windowTitle() or type(dialog).__name__
            if title not in _ENTER_SAID:
                _ENTER_SAID.add(title)
                import logging

                logging.getLogger(__name__).info("pop-up %s: Enter in %s pressed nothing (no Save of its own)",
                                                 title, type(focus).__name__)
        return True


_ENTER_SAID: set = set()


def enter_rule(dialog: QDialog) -> None:
    rule = EnterRule(dialog)
    dialog.installEventFilter(rule)


class CardDialog(QDialog):
    _placed = False  # its card is a page of another window (placed_in)
    GIVES_BACK = False  # a big one (Rewards) gives its memory back when it closes (pacing.popup_closed)
    def __init__(self, title: str, parent: QWidget | None = None, width: int = 440):
        # (Mikedog151, build 20: the Media pop-up held 1.6-2.8 s while its widgets were made, every time, before
        # modal() started the burst) Python's lock comes back quickly from the pop-up's first widget, not its showing
        theme.ui_burst()
        super().__init__(parent, Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setWindowTitle(tt(title))
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        enter_rule(self)
        self._drag = None
        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 14, 20, 26)  # room for the shadow
        outer.setSizeConstraint(QLayout.SizeConstraint.SetFixedSize)  # always just fits what's showing
        card = QFrame()
        card.setFixedWidth(width - 40)
        card.setObjectName("popCard")
        card.setStyleSheet(f"#popCard {{ background: {theme.PANEL}; border: 1px solid {theme.EDGE_STRONG};"
                           " border-radius: 24px; }" + theme.v1_controls())  # the mockups' knob and tick box
        # Its shadow is a picture made once per size and drawn under it (paintEvent), as the other pop-ups' is. A
        # drop-shadow effect blurred the whole card in software on its first paint and again on every repaint
        # inside it, the text field's blinking caret among them (Gardens > New, 61 ms on the PC, 2026-11-19).
        self._card = card
        if _place:
            layout, style = _place.pop()  # this pop-up's alone: one opened by it is a window of its own
            self._placed = True
            card.hide()  # until it's filled
            card.setStyleSheet(style)
            layout.addWidget(card, 1)
        else:
            outer.addWidget(card)
        holder = QVBoxLayout(card)
        holder.setContentsMargins(0, 14, 4, 14)  # the scroll bar, when there is one, inside the round corners
        self._scroll = FitScroll(14 + 26 + 14 + 14 + 2)
        holder.addWidget(self._scroll)
        inner = QWidget()
        inner.setObjectName("popCardBody")
        inner.setStyleSheet("#popCardBody { background: transparent; }")
        self.body = QVBoxLayout(inner)
        self.body.setContentsMargins(24, 6, 20, 6)  # with the holder's: 24 / 20 / 24 / 20 as before
        self._scroll.setWidget(inner)
        self.body.setSpacing(14)
        heading = self.heading = QLabel(tt(title))
        heading.setWordWrap(True)
        font = heading.font()
        font.setPixelSize(22)  # (V1 mockup .ttl: 22 px at the heaviest weight)
        font.setWeight(font.Weight.Black)
        heading.setFont(font)
        heading.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; background: transparent;")
        self.body.addWidget(heading)

    def keyPressEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        """Enter in a box that takes its own Enter (a tag box adds the tag, a search picks from its list) stays
        in that box. QLineEdit passes Enter on to the pop-up after it handles it, and the pop-up then pressed its
        first button: the red × that closes it (user 2026-12-17: Stream Details' Tags closed instead of adding)."""
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and takes_enter(self.focusWidget()):
            event.accept()
            return
        main = getattr(self, "_main_button", None)
        if (event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not event.modifiers() and main is not None
                and main.isVisible() and main.isEnabled()
                and not any(b.isDefault() and b.isVisible() for b in self.findChildren(QPushButton))):
            # Qt let the main button stop being Enter's once focus left it for a box inside a scroll area of its
            # own (the plugin pop-up's middle pane): Enter there still means the main button, as everywhere else
            main.click()
            event.accept()
            return
        super().keyPressEvent(event)


    def hideEvent(self, event) -> None:  # noqa: N802
        super().hideEvent(event)
        if self.GIVES_BACK and self.isWindow() and not event.spontaneous():  # closed: hand its memory back (U3)
            from sprigcast.core import pacing

            pacing.popup_closed(type(self).__name__)
    def add_close(self, icon: str | None = None, icon_colour: str | None = None) -> QPushButton:
        """The mockups' top line: the heading (with its own little icon after it, if given), then the red × at
        the far right, which closes as Cancel does. Returns the ×."""
        from sprigcast.app import icons

        top = QHBoxLayout()
        top.setSpacing(10)
        self.body.removeWidget(self.heading)
        self.heading.setWordWrap(False)
        top.addWidget(self.heading)
        if icon:
            mark = QLabel()
            mark.setPixmap(icons.icon(icon, icon_colour or theme.ACCENT, 20).pixmap(20, 20))
            mark.setStyleSheet("background: transparent;")
            top.addWidget(mark)
        top.addStretch(1)
        close = QPushButton()
        close.setToolTip(tt("Close"))
        close.setAccessibleName(tt("Close"))
        close.setCursor(Qt.CursorShape.PointingHandCursor)
        theme.make_cross(close, 30, red=True)
        # Never Enter's button: the × was "auto default" and, first in the card, took Enter from Save, so Enter in a
        # plugin's boxes closed the form unsaved (user 2026-12-05, Break & End Guard)
        close.setAutoDefault(False)
        close.clicked.connect(self.reject)
        top.addWidget(close)
        self.body.insertLayout(0, top)
        self._cross = close
        # (user 2026-12-05 "some popups with an x makes no sense if there is already a cancel button") Cancel does
        # what the × does: a pop-up with Cancel shows no ×
        close.setVisible(not getattr(self, "has_cancel", False))
        return close

    _flat = False

    def flat_shell(self, tile: tuple[str, str] | None = None) -> None:
        """(0.8 flat, Petal pc-08 "Flat style everywhere") the pop-up's head is a bar with its line icon and
        title over one hairline, and its buttons a foot bar over another; the body between is flat, no card in it.
        Call it before add_buttons."""
        from sprigcast.app import icons

        self._flat = True
        holder = self._card.layout()
        holder.setContentsMargins(1, 1, 1, 1)  # the hairlines run edge to edge, inside the card's 1 px edge
        self.layout().setContentsMargins(4, 4, 4, 4)  # (Petal 409) no drawn shadow round a flat pop-up
        self._scroll.chrome = 4 + 4 + 1 + 1 + 2
        holder.setSpacing(0)
        if not self._placed:
            self._card.setStyleSheet(f"#popCard {{ background: {theme.PANEL}; border: 1px solid {theme.EDGE_STRONG};"
                                     " border-radius: 18px; }" + theme.v1_controls())
        head = QWidget()
        head.setObjectName("popHead")
        head.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        head.setStyleSheet(f"#popHead {{ background: transparent; border: none;"
                           f" border-bottom: 1px solid {theme.PANE_LINE}; }}")
        line = QHBoxLayout(head)
        line.setContentsMargins(24, 16, 20, 14)
        line.setSpacing(12)
        if tile is not None:
            # (Petal B5 22, user 12-27 "simple line icons") the head's mark is the plain line drawing in the words' ink,
            # not a coloured tile; the tile's colour is kept by callers for older looks only
            # (Petal, 01-02) as Chat's head: the drawing about 20 px tall, its left edge in line with the words
            # under it, 12 px before the title (it was 14 px in the middle of a 30 px box, 10 px right of the body)
            mark = QLabel()
            ratio = self.devicePixelRatioF() if self.devicePixelRatioF() >= 1 else 1.0
            pix = icons.head_mark(tile[0], None, 20, max(2.0, ratio))
            mark.setPixmap(pix)
            mark.setObjectName("popHeadMark")
            mark.setStyleSheet("background: transparent;")
            mark.setFixedSize(pix.deviceIndependentSize().toSize())
            line.addWidget(mark, 0, Qt.AlignmentFlag.AlignVCenter)
        self.body.removeWidget(self.heading)
        self.heading.setWordWrap(False)
        line.addWidget(self.heading, 1)
        holder.insertWidget(0, head)
        self._scroll.below.append((head, 0))
        self._head = head
        self.body.setContentsMargins(24, 14, 20, 14)

    def accept(self) -> None:
        shell = getattr(self, "leaf_shell", None)
        if shell is not None:  # a leaf's pop-up (leaf_shell): its Name, Shape and Backdrop go with Save
            shell.keep()
        super().accept()

    def paintEvent(self, event) -> None:  # noqa: N802
        if not self._flat:  # a flat pop-up has its 1 px edge only
            theme.paint_card_shadow(self, self._card)

    def showEvent(self, event) -> None:  # noqa: N802
        fit_texts(self)  # each box as wide as its words in this PC's fonts, before the card is measured
        name_icon_buttons(self)
        fit_width(self._scroll)
        self._widen_to_fit()
        super().showEvent(event)
        self._shown_at = time.monotonic()
        keep_on_screen(self)

    def _widen_to_fit(self) -> None:
        """A body that can't be narrower than the card (a row of look chips, a long field name), plus the scroll
        bar a short screen adds, makes the card that much wider, up to its screen's free width: Live Captions'
        body needed 533 px in a 500 px card at 1280x800 and its fields and Save were cut off at the right (Ubuntu
        test PC, build 47). Never narrower than it was made."""
        inner = self._scroll.widget()
        if inner is None:
            return
        holder = self._card.layout().contentsMargins()
        bar = 0
        if self._scroll._need() > self._scroll._room():
            bar = self._scroll.verticalScrollBar().sizeHint().width()
        want = inner.minimumSizeHint().width() + bar + holder.left() + holder.right() + 2  # (the card's edge)
        if want <= self._card.width():
            return
        room = screen_room(self)
        if room is not None and not room.isEmpty():
            outer = self.layout().contentsMargins()
            want = min(want, room.width() - outer.left() - outer.right())
        if want > self._card.width():
            self._card.setFixedWidth(want)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        # A pop-up that grows once it's up (a line of status text after a search) grew down past its screen's free
        # part, Cancel and Save cut off at the bottom (Android Screen, PC 2026-11-26): it's kept on screen again.
        grew = event.oldSize().isValid() and (event.size().height() > event.oldSize().height()
                                              or event.size().width() > event.oldSize().width())
        if self.isVisible() and grew and time.monotonic() - getattr(self, "_shown_at", 0.0) < 1.0:
            # (Dew, build 18, G2) a pop-up that fills in as it opens (the Video sprig's settings: 130 px tall when
            # Qt centered it, 362 px a moment later) grew down from where the small one sat, low over the Sound
            # panel with its More row cut: while it's opening, it keeps its middle where it was
            old, new = event.oldSize(), event.size()
            at = self.pos()
            self.move(at.x() - (new.width() - old.width()) // 2, at.y() - (new.height() - old.height()) // 2)
            log.info("pop-up: %s grew from %dx%d to %dx%d as it opened; kept in the middle", self.objectName()
                     or type(self).__name__, old.width(), old.height(), new.width(), new.height())
        if self.isVisible() and event.oldSize().isValid() and event.size().height() > event.oldSize().height():
            QTimer.singleShot(0, self, lambda: keep_on_screen(self))

    def go_flat(self, tile: tuple[str, str] | None = None) -> None:
        """(0.8 flat) for an older pop-up built with section() cards: call it after its body is filled and before
        add_buttons. The head and foot bars (flat_shell), the body edge to edge, its cards made flat bars, and the
        loose words and rows between them on the content edge."""
        self.flat_shell(tile)
        self.body.setContentsMargins(0, 0, 0, 0)
        self.body.setSpacing(0)
        for at in range(self.body.count()):
            item = self.body.itemAt(at)
            widget = item.widget()
            if widget is not None and widget.objectName() not in (SECTION_NAME, "flatBar", "flatSection"):
                widget.setContentsMargins(24, 8, 20, 8)
            elif item.layout() is not None:
                item.layout().setContentsMargins(24, 10, 20, 10)
        flatten_all(self._card)

    def flat_section(self, title: str = "", spacing: int = 10, margins=(24, 12, 20, 12)) -> QVBoxLayout:
        """A flat section (title bar over its contents) added to a flat_shell body; returns its layout."""
        frame, box = flat_section(title, spacing, margins)
        self.body.addWidget(frame)
        return box

    def section(self, title: str = "", spacing: int = 12) -> QVBoxLayout:
        """A titled section card added to the body; returns its layout to fill."""
        frame, box = section(tr(title), spacing)
        self.body.addWidget(frame)
        return box

    def line_edit(self, placeholder: str = "") -> QLineEdit:
        edit = QLineEdit()
        edit.setPlaceholderText(tr(placeholder))
        edit.setStyleSheet(FIELD_STYLE)
        edit.setMinimumHeight(34)
        return edit

    def add_buttons(self, primary: str, cancel: str | None = "Cancel", close: bool = False) -> QPushButton:
        """Cancel and the main button, bottom right. Returns the main button. cancel None: the main button only;
        close: that one button is Close's slate, not green (a window that saves as you go; "Done" always is).

        One rule for every pop-up: something to save = slate Cancel and green Save; saved as you go = slate Done."""
        if cancel is None and primary in ("Done", "Close"):  # it saves as you go: one slate Done, never a × too
            close = True
            if getattr(self, "_cross", None) is not None:
                self._cross.hide()
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addStretch(1)
        buttons = []
        if cancel is not None:
            no = QPushButton(tt(cancel))
            no.setStyleSheet(CANCEL_PILL)  # (user 2026-12-03) slate, Save's size
            # Never Enter's button: in a dialog every button is "auto default", so with the main button off (no
            # name typed yet) Enter went to Cancel and threw the name away (user 2026-12-05, New folder)
            no.setAutoDefault(False)
            no.clicked.connect(self.reject)
            buttons.append(no)
            self.has_cancel = True
            if getattr(self, "_cross", None) is not None:  # Cancel does the ×'s job: one way out, not two
                self._cross.hide()
        yes = QPushButton(tt(primary))
        # (user 2027-01-01, build 17: "Remove 'Window Capture'?" had a green Remove) a step that removes or deletes
        # something is red, as message.confirm's are, and Enter keeps: it never removes anything
        danger = not close and primary in DANGER_WORDS
        yes.setStyleSheet(PRIMARY_PILL + theme.CANCEL_COLORS if close
                          else theme.button_style(20, "9px 30px") + theme.REMOVE_PILL + PILL_SHAPE if danger
                          # (Petal 409; build 16 rows 13 and 30) every pop-up's main button is Save's light green with
                          # dark words: Choose, Add and the like were dark green in Light
                          else SAVE_PILL)
        if danger:
            import logging

            logging.getLogger(__name__).info("pop-up: %s's %s is red, and Enter keeps", type(self).__name__, primary)
        if danger and cancel is not None:
            yes.setAutoDefault(False)
            buttons[0].setDefault(True)
            buttons[0].setProperty("enterPresses", True)  # (card.EnterRule: Enter presses it)
        else:
            yes.setDefault(True)
            yes.setProperty("enterPresses", True)  # (card.EnterRule: Enter presses it)
        self._main_button = None if danger and cancel is not None else yes
        yes.clicked.connect(self.accept)
        buttons.append(yes)
        for button in buttons:
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            row.addWidget(button)
        # (Dew's V1 check, 2026-12-03) under the scrolling part, never inside it: on a 768 px screen Text's and
        # Phone Screen's Save sat below the fold until you scrolled.
        bar = QWidget()
        bar.setObjectName("popCardButtons")
        bar.setStyleSheet("#popCardButtons { background: transparent; }")
        row.setContentsMargins(24, 10, 20, 0)  # (Petal, PR 3219) the body's own right edge: buttons line up with the fields
        if self._flat:  # the foot bar over its hairline
            bar.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
            bar.setStyleSheet(f"#popCardButtons {{ background: transparent; border: none;"
                              f" border-top: 1px solid {theme.PANE_LINE}; }}")
            row.setContentsMargins(24, 12, 20, 14)
        bar.setLayout(row)
        self._card.layout().addWidget(bar)
        self._scroll.below.append((bar, max(0, self._card.layout().spacing())))
        self.button_row = row
        return yes

    def foot_edge(self, left: int) -> None:
        """(Petal, set 3) a flat window whose body runs edge to edge puts its content on its own edge: the foot's
        words and buttons start on that same edge, not 10 px to the right of it."""
        row = getattr(self, "button_row", None)
        if row is not None:
            m = row.contentsMargins()
            row.setContentsMargins(left, m.top(), m.right(), m.bottom())

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._drag is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self._drag = None
        super().mouseReleaseEvent(event)


BOX_HEIGHT = 36  # a field or drop-down on a card: the pill radius (17) stays under half of it


def combo(min_chars: int = 12, cls: type[QComboBox] = QComboBox, more: str = "") -> QComboBox:
    """A rounded drop-down that fits the card: a long item is cut short with … instead of widening the card
    (Window capture's drop-down ran past the pop-up's right edge and cut off its green focus ring)."""
    from sprigcast.app.starter import combo_style

    box = cls()
    box.setStyleSheet(combo_style() + more)  # (more: rules of the caller's, said once with these)
    box.setFixedHeight(BOX_HEIGHT)
    box.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
    box.setMinimumContentsLength(min_chars)
    box.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
    box.setCursor(Qt.CursorShape.PointingHandCursor)
    box.setMaxVisibleItems(14)
    box.view().setTextElideMode(Qt.TextElideMode.ElideMiddle)  # keeps the app name and the end of the title
    keep_list_on_screen(box)
    return box


class _OnScreen(QObject):
    """Moves a drop-down's open list back inside the screen's free area (above the taskbar)."""

    def eventFilter(self, popup, event) -> bool:  # noqa: N802
        if event.type() == QEvent.Type.Show:
            QTimer.singleShot(0, popup, lambda: fit_on_screen(popup))
        return False


_ON_SCREEN = None


def fit_on_screen(popup) -> None:
    """(Dew, build 7 on the PC: the Looks list's bottom slid under the taskbar when Settings sat low) the open list
    goes up until its bottom is above the taskbar, or shrinks to the free height when it can't."""
    screen = popup.screen()
    if screen is None:
        return
    free = screen.availableGeometry()
    geo = popup.geometry()
    if geo.height() > free.height():
        geo.setHeight(free.height())
    if geo.bottom() > free.bottom():
        geo.moveBottom(free.bottom())
    if geo.top() < free.top():
        geo.moveTop(free.top())
    if geo != popup.geometry():
        popup.setGeometry(geo)


def keep_list_on_screen(box: QComboBox) -> None:
    """The drop-down's open list always on screen, its bottom above the taskbar."""
    global _ON_SCREEN
    if _ON_SCREEN is None:
        _ON_SCREEN = _OnScreen()
    box.view().window().installEventFilter(_ON_SCREEN)


class ChoiceDialog(CardDialog):
    """Pick one from a list: a heading, a label, one drop-down, Cancel and OK. choice() is the picked index."""

    def __init__(self, title: str, label: str, items: list, current: int = 0, parent: QWidget | None = None,
                 primary: str = "OK", width: int = 460, note: str = ""):
        super().__init__(title, parent, width)
        if note:
            words = QLabel(note)
            words.setWordWrap(True)
            self.body.addWidget(words)
        self.body.addWidget(field_label(tr(label)))
        self.box = combo()
        room = width - 40 - 48 - 76  # the card, its margins, the box's padding and chevron
        fit = self.box.fontMetrics()
        for item in items:  # a name, or (icon, name)
            icon, name = item if isinstance(item, tuple) else (None, str(item))
            short = fit.elidedText(name, Qt.TextElideMode.ElideMiddle, room - (24 if icon else 0))
            if icon is None:
                self.box.addItem(tr(short))
            else:
                self.box.addItem(icon, tr(short))
            if short != name:  # the whole name on hover
                self.box.setItemData(self.box.count() - 1, name, Qt.ItemDataRole.ToolTipRole)
        if current < 0:  # nothing picked to start with (removing one: never offer one for you)
            self.box.setPlaceholderText(tr("Pick one"))
            self.box.setCurrentIndex(-1)
        else:
            self.box.setCurrentIndex(max(0, min(current, self.box.count() - 1)))
        self.body.addWidget(self.box)
        self.ok = self.add_buttons(tr(primary))
        self.ok.setEnabled(self.box.currentIndex() >= 0)
        self.box.currentIndexChanged.connect(lambda i: self.ok.setEnabled(i >= 0))
        self.box.setFocus()

    def choice(self) -> int:
        return self.box.currentIndex()


class TextDialog(CardDialog):
    """Type a name: a heading, a label, one text field, Cancel and OK. OK waits for some text."""

    def __init__(self, title: str, label: str, text: str = "", parent: QWidget | None = None, primary: str = "OK",
                 width: int = 420, placeholder: str = ""):
        super().__init__(title, parent, width)
        self.body.addWidget(field_label(tr(label)))
        self.edit = self.line_edit(placeholder)
        self.edit.setMinimumHeight(BOX_HEIGHT)
        self.edit.setText(text)
        self.edit.selectAll()
        self.body.addWidget(self.edit)
        self.ok = self.add_buttons(tr(primary))
        self.edit.textChanged.connect(lambda t: self.ok.setEnabled(bool(t.strip())))
        self.ok.setEnabled(bool(text.strip()))
        self.edit.setFocus()

    def text(self) -> str:
        return self.edit.text()


def ask_choice(parent: QWidget | None, title: str, label: str, items: list, current: int = 0,
               primary: str = "OK", note: str = "") -> int | None:
    """The picked index, or None on Cancel. current -1: nothing picked until you pick. note: a sentence over it."""
    from sprigcast.app.modal import modal

    dialog = ChoiceDialog(title, label, items, current, parent, primary, note=note)
    return dialog.choice() if modal(dialog) else None


def ask_text(parent: QWidget | None, title: str, label: str, text: str = "", primary: str = "OK",
             placeholder: str = "") -> tuple[str, bool]:
    """(text, ok), the same shape as Qt's getText."""
    from sprigcast.app.modal import modal

    dialog = TextDialog(title, label, text, parent, primary, placeholder=placeholder)
    return (dialog.text(), True) if modal(dialog) else ("", False)


class CardWindow(QDialog):
    """A big window (Hotkeys, Plugin store, Filters…) as a rounded card: no square Windows frame. Lay its content
    out in self.card. Drag it by any empty spot, resize it by the bottom right corner; Esc closes it.

    name: the card's object name, for a style sheet that styles the window by name (it gets BG and the rounded
    edge whatever that sheet says). size: the card's starting size.
    """

    MARGINS = (20, 14, 20, 26)  # room for the shadow
    GIVES_BACK = True  # big windows give their memory back when they close (pacing.popup_closed)

    def keyPressEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and takes_enter(self.focusWidget()):
            event.accept()  # (as CardDialog's) Enter stays in a box that takes it
            return
        super().keyPressEvent(event)

    def __init__(self, title: str, parent: QWidget | None = None, size: tuple[int, int] | None = None,
                 name: str = "windowCard"):
        super().__init__(parent, Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setWindowTitle(tt(title))
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        enter_rule(self)
        self._drag = None
        outer = QVBoxLayout(self)
        outer.setContentsMargins(*self.MARGINS)
        self.card = QFrame()
        self.card.setObjectName(name)
        self.card.setStyleSheet(f"#{name} {{ background: {theme.BG}; border: 1px solid {theme.EDGE_STRONG};"
                                " border-radius: 24px; }")
        outer.addWidget(self.card)
        self._grip = QSizeGrip(self)
        self._grip.setFixedSize(18, 18)
        self._grip.setStyleSheet("background: transparent;")
        if size is not None:
            left, top, right, bottom = self.MARGINS
            self.resize(size[0] + left + right, size[1] + top + bottom)


    def hideEvent(self, event) -> None:  # noqa: N802
        super().hideEvent(event)
        if self.GIVES_BACK and self.isWindow() and not event.spontaneous():  # closed: hand its memory back (U3)
            from sprigcast.core import pacing

            pacing.popup_closed(type(self).__name__)
    def paintEvent(self, event) -> None:  # noqa: N802
        theme.paint_card_shadow(self, self.card)  # drawn once per size, not blurred on every paint

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        fit_window(self)
        from sprigcast.app import size_limits

        size_limits.on_show(self)  # (user 12-27) a smallest and largest size to drag it to

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        _, _, right, bottom = self.MARGINS
        self._grip.move(self.width() - right - 24, self.height() - bottom - 24)
        self._grip.raise_()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._drag is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self._drag = None
        super().mouseReleaseEvent(event)


class ColourRow(QWidget):
    """A row of round colour swatches; the current one has a ring. Clicking one picks it."""

    SIZE, GAP, PAD = 20, 10, 12

    def __init__(self, colours: list[str], current: str | None, on_pick, parent: QWidget | None = None):
        super().__init__(parent)
        self.colours, self.current, self.on_pick = list(colours), current, on_pick
        self.hover: int | None = None
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(self.PAD * 2 + len(self.colours) * (self.SIZE + self.GAP) - self.GAP, self.SIZE + 16)

    def _rect(self, i: int):
        from PySide6.QtCore import QRectF

        return QRectF(self.PAD + i * (self.SIZE + self.GAP), 8, self.SIZE, self.SIZE)

    def _at(self, pos) -> int | None:
        return next((i for i in range(len(self.colours)) if self._rect(i).adjusted(-4, -4, 4, 4).contains(pos)), None)

    def paintEvent(self, _event) -> None:  # noqa: N802
        from PySide6.QtGui import QPainter, QPen

        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        for i, colour in enumerate(self.colours):
            r = self._rect(i)
            if colour == self.current or i == self.hover:
                p.setPen(QPen(QColor(theme.TEXT_BRIGHT if colour == self.current else theme.MUTED), 2))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawEllipse(r.adjusted(-3, -3, 3, 3))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(colour))
            p.drawEllipse(r)
        p.end()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        at = self._at(event.position())
        if at != self.hover:
            self.hover = at
            self.update()

    def leaveEvent(self, _event) -> None:  # noqa: N802
        self.hover = None
        self.update()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        at = self._at(event.position())
        if at is None:
            return
        self.current = self.colours[at]
        self.update()
        self.on_pick(self.current)
        from PySide6.QtWidgets import QMenu

        if isinstance(self.parent(), QMenu):
            self.parent().close()


def colour_row(menu, current: str | None, on_pick):
    """The folder colours as one row of swatches inside a menu."""
    from PySide6.QtWidgets import QWidgetAction

    from sprigcast.core.scene import FOLDER_COLOURS

    action = QWidgetAction(menu)
    action.setDefaultWidget(ColourRow(list(FOLDER_COLOURS), current, on_pick, menu))
    return action


# Settings boxes as wide as what they hold (user 2026-12-03: "shrink the boxes to fit the max amount"): the
# field's side padding (13 px each side), its edge, and a drop-down's arrow (34 px), with a little air.
FIELD_SIDES = 13 * 2 + 2 + 10
ARROW_W = 34
FIELD_WEIGHT = 600  # Settings field words are semi-bold so they read crisp (user 2026-12-03)


def _metrics(widget):
    """The widget's font as its words are drawn in Settings (semi-bold), measured before the style sheet lands."""
    from PySide6.QtGui import QFont, QFontMetrics

    font = QFont(widget.font())
    font.setWeight(QFont.Weight(FIELD_WEIGHT))
    return QFontMetrics(font)


def snug_combo(box: QComboBox, least: int = 90) -> int:
    """A drop-down as wide as its longest choice, no wider; the width it got."""
    metrics = _metrics(box)
    longest = max((metrics.horizontalAdvance(box.itemText(i)) for i in range(box.count())), default=0)
    width = max(least, longest + FIELD_SIDES + ARROW_W)
    box.setFixedWidth(width)
    return width


def snug_number(box, widest: str, least: int = 70) -> int:
    """A number box as wide as its widest value ("99000 kbps"): its left padding, the room its little arrows keep
    on the right (24 px) and its edge."""
    width = max(least, _metrics(box).horizontalAdvance(widest) + 13 + 24 + 2 + 8)  # left pad, arrows' room
    box.setFixedWidth(width)
    return width


def snug_text(field, least: int = 160, most: int = 380) -> None:
    """A text field (a folder) as wide as what's in it, between least and most; it follows as the text changes."""

    def fit(*_):
        want = _metrics(field).horizontalAdvance(field.text()) + FIELD_SIDES + 6
        field.setFixedWidth(max(least, min(most, want)))

    field.textChanged.connect(fit)
    fit()


def bold_plus(ink: str, size: int, width: float):
    """(user 12-27 19:27Z, Petal left-column-final) the bold plus with no ring, as a pixmap."""
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QColor, QPainter, QPen, QPixmap

    scale = 2
    pix = QPixmap(size * scale, size * scale)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(QColor(ink), width * scale)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    p.setPen(pen)
    edge, mid, far = width * scale / 2 + 1, size * scale / 2, size * scale - width * scale / 2 - 1
    p.drawLine(QPointF(mid, edge), QPointF(mid, far))
    p.drawLine(QPointF(edge, mid), QPointF(far, mid))
    p.end()
    pix.setDevicePixelRatio(scale)
    return pix


def plus_button(tip: str, width: int = 26, height: int = 24) -> QPushButton:
    """(user 12-27 "this add looks clunky", and "plus is too bulky" in Build) a list's add: a quiet green plus and
    the word Add, no block or ring; a soft fill only on hover, in both looks."""
    from PySide6.QtCore import QSize
    from PySide6.QtGui import QIcon

    button = QPushButton(tt("Add"))
    button.setObjectName("plusButton")
    button.setIcon(QIcon(bold_plus(theme.ACCENT, 13, 2.6)))
    button.setIconSize(QSize(13, 13))
    button.setStyleSheet(f"#plusButton {{ background: transparent; border: none; border-radius: 8px; color: {theme.ACCENT};"
                         " font-weight: 800; padding: 4px 10px 4px 6px; min-height: 0px; }"
                         f"#plusButton:hover {{ background: {theme.RAISED}; }}")
    button.setFixedHeight(28)
    button.setToolTip(tt(tip))
    button.setAccessibleName(tt(tip))
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setAutoDefault(False)
    return button
