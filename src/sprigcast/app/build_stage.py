"""Build mode's own screen: every bloom and sprig on the left, the canvas in the middle, and what's
inside the picked one on the right with the inspector under it.

    ┌ Library ──────┐ ┌ Just Chatting ──────────────────── ⇄ Link ┐ ┌ Inside ──────┐
    │ ⌕ Find…       │ │  the shape you edit            [twin]    │ │ ❧ Webcam     │
    │ Blooms     +  │ │                                          │ │ ▣ Game       │
    │  ▾ Main Scenes│ │                                          │ ├──────────────┤
    │ ❧ Sprigs   +  │ │                                          │ │ Place  X  Y  │
    └───────────────┘ └──────────────────────────────────────────┘ └──────────────┘

Scenes (blooms and sprigs) are on the left, sources on the right, so the two never mix. The big
canvas is the shape being edited; the other shape sits beside it as a small "twin" you can't edit
by accident: click it to swap. The main window builds the widgets that go in the slots.
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QPointF, QRectF, QSettings, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QIcon,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QBoxLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLayout,
    QListView,
    QListWidget,
    QSizePolicy,
    QSplitter,
    QStackedWidget,
    QStyle,
    QStyledItemDelegate,
    QVBoxLayout,
    QWidget,
)

from sprigcast.app import icon_pack, icons, theme
from sprigcast.app.library import SPRIG_MIME
from sprigcast.app.live_stage import heading
from sprigcast.core.lang import tr

LEFT_WIDTH = 290
# A window too narrow for those (a 1024x768 screen, user 2026-11-28): the side columns and the gaps give up room,
# so the canvas and Sound keep theirs. NARROW_UNDER is the stage's width where that starts.
# NARROW_RIGHT: the Place rows (snug X/Y/W/H boxes, 271) beside the scroll bar and the card's edges (Lichen, 0.6
# test build 2: 284 cut "Only Here", "Look" and "Vertical" on Ubuntu, beside its dock); the blooms list gives 8 of it
NARROW_UNDER, NARROW_LEFT, NARROW_RIGHT, NARROW_GAP = 1240, 208, 312, 12
SHORT_GAP = 8  # set_short: the gaps round the canvas in a short window
# Version 1, a half-screen window (960 on a 1920 screen): under SMALL_UNDER the blooms list gives up a little more.
SMALL_UNDER, SMALL_LEFT = 1000, 184
# (0.8, Petal pc-08 at 1280) under MID_UNDER both side panes give the picture room: the lists MID_LEFT wide, the
# inspector NARROW_RIGHT
MID_UNDER, MID_LEFT = 1600, 232
FLAT_GAP = 1  # (0.8) the line between panes
WELL_MARGINS = (16, 10, 16, 12)  # round the bar and the picture in the work area
NARROW_PAD = 8  # its sides in a narrow window
LISTS_SHARE = 0.56  # the top list hugs its rows up to this share of the column
RIGHT_WIDTH = 328  # the inspector's cards fit beside its scroll bar (26s: Filters and the cards cut off on the right)


class BuildBar(QWidget):
    """Above the canvas: what you're editing on the left, tools (Link, Safe zones) on the right."""

    def __init__(self):
        super().__init__()
        row = QHBoxLayout(self)
        row.setContentsMargins(6, 0, 0, 0)
        row.setSpacing(8)
        self.where = heading("", 15)
        self.note = QLabel("")
        self.note.setStyleSheet(f"color: {theme.MUTED};")
        self.mark = QLabel()  # the sprig, shown while a sprig is open
        self.mark.setPixmap(icons.pixmap("sprig", theme.ACCENT, 18))
        self.mark.hide()
        row.addWidget(self.mark)
        row.addWidget(self.where)
        row.addWidget(self.note)
        row.addStretch(1)
        self.tools = QHBoxLayout()
        self.tools.setSpacing(6)
        row.addLayout(self.tools)
        self.setFixedHeight(40)

    def show_place(self, title: str, note: str, sprig: bool = False) -> None:
        self.mark.setVisible(bool(sprig and title))
        self.where.setText(tr(title))
        self.note.setText(tr(note))


class ToolsBar(QWidget):
    """Build's row over the canvas (shape tabs, zoom, canvas tools): as wide as the canvas, never wider."""

    resized = Signal()

    def __init__(self):
        super().__init__()
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        lines = QVBoxLayout(self)
        lines.setContentsMargins(0, 0, 0, 0)
        lines.setSpacing(10)
        self.top_line = QHBoxLayout()  # the shape tabs on a line of their own, when the canvas is narrow
        self.top_line.setContentsMargins(0, 0, 0, 0)
        lines.addLayout(self.top_line)
        self.row = QHBoxLayout()
        self.row.setContentsMargins(0, 0, 0, 0)
        self.row.setSpacing(8)
        lines.addLayout(self.row)
        self.lead = None  # the shape tabs' pill, set by the main window
        self.wrapped = False
        self._overflow_seen = 0  # the width the parts asked for the last time they outgrew the row

    def wrap(self, wrapped: bool) -> None:
        """Shape tabs over the tools (two lines), or beside them (one)."""
        if wrapped == self.wrapped or self.lead is None:
            return
        self.wrapped = wrapped
        if wrapped:
            self.row.removeWidget(self.lead)
            self.top_line.addWidget(self.lead)
            self.top_line.addStretch(1)
        else:
            while self.top_line.count():
                self.top_line.takeAt(0)
            self.row.insertWidget(0, self.lead)
        self.layout().invalidate()
        self.setFixedHeight(self.layout().sizeHint().height())  # one line high or two

    def set_short(self, short: bool) -> None:
        """A short window: its two lines closer (the canvas gets the height)."""
        self.layout().setSpacing(4 if short else 10)
        self.layout().invalidate()
        self.setFixedHeight(self.layout().sizeHint().height())

    def needs(self) -> int:
        """The width the parts take as they say now."""
        # Every part's remembered size, nested ones too: Qt otherwise answers with the size from before a word
        # was dropped until its own notice lands, and the row went a step further than it had to.
        for part in self.findChildren(QWidget):
            part.updateGeometry()
        for layout in (*self.findChildren(QLayout), self.layout()):
            layout.invalidate()
        return self.layout().sizeHint().width()

    def event(self, event) -> bool:
        # A part grew after the row was fitted (the zoom's % or a tab's words changed): fit again, once for each
        # new width, so a row that can't fit any tighter doesn't refit forever. Without it the tools were squeezed
        # under their size (build 19 Ubuntu: Link a blank pill, "20%" over Fit).
        if event.type() == QEvent.Type.LayoutRequest and self.layout() is not None:
            asked = self.layout().sizeHint().width()
            if asked > self.width() > 0 and asked != self._overflow_seen:
                self._overflow_seen = asked
                QTimer.singleShot(0, self, self.resized.emit)
        return super().event(event)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._overflow_seen = 0
        self.resized.emit()


def _card(name: str) -> QFrame:
    """A rounded panel card, like the canvas's."""
    card = QFrame()
    card.setObjectName(name)
    card.setStyleSheet(f"#{name} {{ background: {theme.PANEL}; border: 1px solid {theme.CARD_EDGE}; border-radius: 24px; }}")
    return card


def column(width: int) -> tuple[QWidget, QVBoxLayout]:
    panel = QWidget()
    panel.setFixedWidth(width)
    layout = QVBoxLayout(panel)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(10)
    return panel, layout


class BuildStage(QWidget):
    """The whole Build screen. `rail`, `card_slot`, `left` (Inside) and `right` (inspector) are filled
    by the main window."""

    def __init__(self, library: QWidget, bar: BuildBar):
        super().__init__()
        self.setObjectName("buildStage")
        # (0.8 flat layout, user 12-23 "New flat layout") panes sit 1 px apart on the line colour, flush with the
        # window: the line between them is this background. No cards, edges or corners.
        self.setStyleSheet(f"#buildStage {{ background: {theme.PANE_LINE}; }}")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        body = self.body = QHBoxLayout(self)
        body.setContentsMargins(0, 1, 0, 0)
        body.setSpacing(FLAT_GAP)
        self.narrow = False
        self.right_need = 0  # what the inspector's rows need beside its scroll bar (fit_right), 0: not measured
        self.bar = bar
        from sprigcast.app.live_stage import FlatPane, Elided

        # Left: both lists in working order (Petal pc-08): Blooms or Sprigs on top, then what's inside the open one
        # under it ("Sprigs in <Bloom>", "Leaves in <Sprig>"). The line between them drags and remembers its spot.
        self.rail_panel = QWidget()
        self.rail_panel.setFixedWidth(LEFT_WIDTH)
        rail_box = QVBoxLayout(self.rail_panel)
        rail_box.setContentsMargins(0, 0, 0, 0)
        rail_box.setSpacing(0)
        self.left_split = QSplitter(Qt.Orientation.Vertical)
        self.left_split.setChildrenCollapsible(False)
        self.left_split.setHandleWidth(FLAT_GAP)
        self.left_split.setStyleSheet(f"QSplitter::handle {{ background: {theme.PANE_LINE}; }}")
        rail_box.addWidget(self.left_split)
        self.rail = rail_box
        self.library = library
        self.left_split.addWidget(library)
        inside = FlatPane()
        inside.setObjectName("leavesCard")
        inside.setStyleSheet(theme.flat_pane("leavesCard"))
        self.inside_card = inside
        self.left = QVBoxLayout(inside)  # what's inside the open bloom or sprig
        # (Petal's lighter column) the rows' bands reach the pane's edges; the title row and the words keep side room
        self.left.setContentsMargins(0, 7, 0, 6)  # (the title row in the middle of FlatPane.bar)
        self.left.setSpacing(10)
        top = QHBoxLayout()
        top.setContentsMargins(12, 0, 10, 0)
        top.setSpacing(8)
        self.inside_title = heading(tr("Leaves"), 15)  # "Sprigs" in a bloom (MainWindow._name_inside)
        top.addWidget(self.inside_title)
        # (Dew's sweep 14) a long sprig name ends in "…": it squashed the green + beside it
        self.inside_note = Elided("")
        self.inside_note.setStyleSheet(f"color: {theme.LABEL}; font-size: 13px;")
        top.addWidget(self.inside_note, 1)
        self.add_slot = QHBoxLayout()
        top.addLayout(self.add_slot)
        self.left.addLayout(top)
        self.left_split.addWidget(inside)
        self.left_split.setStretchFactor(0, 0)
        self.left_split.setStretchFactor(1, 1)
        saved = QSettings().value("build/lists_split")
        if saved is not None:
            self.left_split.restoreState(saved)  # where you last left the line
        self.left_split.splitterMoved.connect(
            lambda *_: QSettings().setValue("build/lists_split", self.left_split.saveState()))
        body.addWidget(self.rail_panel)
        self._hug_soon = QTimer(self)
        self._hug_soon.setSingleShot(True)
        self._hug_soon.setInterval(0)
        self._hug_soon.timeout.connect(self._hug_library)
        tree = getattr(library, "tree", None)
        if tree is not None:
            model = tree.model()
            for signal in (model.rowsInserted, model.rowsRemoved, model.modelReset, tree.expanded, tree.collapsed):
                signal.connect(lambda *_: self._hug_soon.start())
        # Right of it: the picture with Sound low under it, and the picked thing beside both, down to the window's
        # foot (user 2026-12-26 "bring the inspector down and shorten back the sound area ... not lopsided")
        work = QHBoxLayout()
        work.setContentsMargins(0, 0, 0, 0)
        work.setSpacing(FLAT_GAP)
        upper = QVBoxLayout()  # the picture over Sound
        upper.setContentsMargins(0, 0, 0, 0)
        upper.setSpacing(FLAT_GAP)
        self.well = QWidget()  # the work area: the well colour, the bar over the picture on it
        self.well.setObjectName("buildWell")
        self.well.setStyleSheet(f"#buildWell {{ background: {theme.BG}; }}")
        self.well.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        middle = self.middle = QVBoxLayout(self.well)
        middle.setContentsMargins(*WELL_MARGINS)
        middle.setSpacing(10)
        self.short = False  # a short window: tighter gaps round the canvas (set_short)
        middle.addWidget(bar)
        bar.hide()  # the shape tabs say where you are now; the list shows the bloom
        # One row over the picture: the shape tabs, then the zoom and canvas tools. (user 12-26: no Bloom › Sprig ›
        # Leaf path any more, "it takes up space and no real usage for it")
        head = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        head.setContentsMargins(0, 0, 0, 0)
        head.setSpacing(16)
        # The tools never make the window wider: they take what the path leaves and fit themselves to it (the main
        # window listens to `resized` and drops the sizes from the tabs, then padding, and so on).
        self.tools_bar = ToolsBar()
        self.tools_row = self.tools_bar.row
        head.addWidget(self.tools_bar, 1)
        self.head = head
        middle.addLayout(head)
        from sprigcast.app.edit_once import EditOnceLine

        self.edit_once = EditOnceLine()  # a sprig other blooms show too: say so over the canvas
        middle.addWidget(self.edit_once)
        self.card = QFrame()  # the picture's own box: no fill or edge of its own now, the well shows round it
        self.card.setObjectName("buildCard")
        self.card.setStyleSheet("#buildCard { background: transparent; border: none; }"
                                "#buildCard QSplitter::handle { background: transparent; }")
        self.card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        card_layout = QVBoxLayout(self.card)
        card_layout.setContentsMargins(0, 0, 0, 0)
        self.card_slot = card_layout
        # (user 2026-12-19) the card's row: Sound joins it beside a tall canvas in a short window (set_sound_beside)
        self.card_row = QHBoxLayout()
        self.card_row.setContentsMargins(0, 0, 0, 0)
        self.card_row.setSpacing(12)
        self.card_row.addWidget(self.card, 1)
        self._aspect = 0.0  # the open canvas's height over its width (set_aspect)
        self.card.installEventFilter(self)
        self.well.installEventFilter(self)
        middle.addLayout(self.card_row, 1)
        upper.addWidget(self.well, 1)
        # Right: only what's picked (the inspector). A sound picked swaps it for that sound's controls.
        inspector = FlatPane()
        inspector.titled = False
        inspector.setObjectName("inspectorCard")
        inspector.setStyleSheet(theme.flat_pane("inspectorCard"))
        self.right = QVBoxLayout(inspector)
        self.right.setContentsMargins(14, 12, 6, 6)
        self.right.setSpacing(10)
        self.right_panel = inspector
        self.right_stack = QStackedWidget()
        self.right_stack.setFixedWidth(RIGHT_WIDTH)
        self.right_panel.setFixedWidth(RIGHT_WIDTH)
        self.sound_page = QWidget()
        self.sound_page.setObjectName("soundPage")
        self.sound_page.setStyleSheet(theme.flat_pane("soundPage"))
        self.sound_page.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.sound_slot = QVBoxLayout(self.sound_page)
        self.sound_slot.setContentsMargins(14, 12, 6, 6)
        self.sound_slot.setSpacing(12)
        self.right_stack.addWidget(self.right_panel)
        self.right_stack.addWidget(self.sound_page)
        work.addLayout(upper, 1)
        work.addWidget(self.right_stack)
        self.below_card = upper  # Sound's pane goes under the picture, beside the inspector
        self.sound_beside = False
        body.addLayout(work, 1)

    def _hug_library(self) -> None:
        need = getattr(self.library, "rows_need", None)
        if need is not None:
            self.hug_lists(need())

    def hug_lists(self, need: int) -> None:
        """(Petal pc-08) until you drag the line yourself, the top list is as tall as its rows (`need`, at most half
        the column); what's inside the open one gets the rest."""
        if QSettings().value("build/lists_split") is not None:
            return
        sizes = self.left_split.sizes()
        total = sum(sizes)
        if total <= 0:
            return
        need = max(self.library.minimumSizeHint().height(), min(need, round(total * LISTS_SHARE)))
        if abs(sizes[0] - need) > 4:
            self.left_split.setSizes([need, total - need])

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        """As narrow as the narrow layout goes: the window can then be made that small, and set_narrow follows."""
        hint = super().minimumSizeHint()
        left = self.rail_panel.width() if self.rail_panel.minimumWidth() == self.rail_panel.maximumWidth() else 0
        saved = 0
        if not self.narrow:
            saved += 2 * (WELL_MARGINS[0] - NARROW_PAD) + RIGHT_WIDTH - NARROW_RIGHT
        saved += max(0, (left or self.rail_panel.minimumWidth()) - SMALL_LEFT)  # down to the small list
        return QSize(hint.width() - saved, hint.height())

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self.mid = self.width() < MID_UNDER
        self.set_narrow(self.width() < NARROW_UNDER)
        small = self.width() < SMALL_UNDER
        self.rail_panel.setFixedWidth(self._left_width())
        self._right_width()
        if hasattr(self.library, "set_small"):
            self.library.set_small(small)  # Blooms | Sprigs and the Add tile in the small list
        if event.size().height() != event.oldSize().height():
            self._hug_soon.start()
            self._give_sound_soon()

    def set_narrow(self, narrow: bool) -> None:
        if narrow == self.narrow:
            return
        self.narrow = narrow
        self._gaps()
        self.rail_panel.setFixedWidth(self._left_width())
        self._right_width()

    mid = False

    def _left_width(self) -> int:
        if self.width() < SMALL_UNDER and self.width() > 0:
            return SMALL_LEFT
        return NARROW_LEFT if self.narrow else MID_LEFT if self.mid else LEFT_WIDTH

    def set_short(self, short: bool) -> None:
        """(user 2026-12-16 "scaled for smaller screen ... so that everything is visible") a short window keeps the
        same cards with tighter gaps round the canvas, so the canvas and Sound both fit."""
        if short == self.short:
            return
        self.short = short
        self.middle.setSpacing(SHORT_GAP if short else 10)
        self.card_row.setSpacing(SHORT_GAP if short else 12)
        self.tools_bar.set_short(short)
        self._gaps()

    def set_aspect(self, tall_over_wide: float) -> None:
        """The open canvas's shape: the canvas card is never taller than that canvas at the card's width needs."""
        self._aspect = tall_over_wide
        self._cap_card()

    def _cap_card(self) -> None:
        """(Petal, Build screen check: empty bands above and below a 16:9 canvas while Sound was cramped) the card
        stops at the height its canvas needs; Sound under it takes the rest. Beside a tall canvas it fills."""
        most = 16777215
        if self._aspect and not self.sound_beside and self.card.width() > 0:
            margins = self.card_slot.contentsMargins()
            inner = self.card.width() - margins.left() - margins.right()
            most = max(160, round(inner * self._aspect) + margins.top() + margins.bottom() + 20)
        if self.card.maximumHeight() != most:
            self.card.setMaximumHeight(most)
        self._give_sound_soon()

    def _give_sound_soon(self) -> None:
        timer = getattr(self, "_give_timer", None)
        if timer is None:
            timer = self._give_timer = QTimer(self)
            timer.setSingleShot(True)
            timer.setInterval(0)
            timer.timeout.connect(self._give_sound)
        timer.start()

    def _sound(self) -> QWidget | None:
        for i in range(self.below_card.count()):
            widget = self.below_card.itemAt(i).widget()
            if widget is not None and widget is not self.well:
                return widget
        return None

    def _give_sound(self) -> None:
        """(0.8, Petal: no empty bands) the picture is as tall as its width allows; the height it can't use goes to
        Sound under it (more lines show), never to empty well round the picture."""
        sound = self._sound()
        if sound is None:
            return
        least = 0
        if not self.sound_beside and sound.isVisibleTo(self) and self.card.maximumHeight() < 16777215 and self.height() > 0:
            m = self.middle.contentsMargins()
            need = m.top() + m.bottom() + self.head.sizeHint().height() + self.middle.spacing() + self.card.maximumHeight()
            if not self.edit_once.isHidden():
                need += self.edit_once.sizeHint().height() + self.middle.spacing()
            least = self.height() - self.body.contentsMargins().top() - FLAT_GAP - need
            if least <= sound.minimumSizeHint().height():
                least = 0
        if sound.minimumHeight() != least:
            sound.setMinimumHeight(least)

    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        if watched is self.card and event.type() == QEvent.Type.Resize:
            if event.size().width() != event.oldSize().width():
                self._cap_card()
        return super().eventFilter(watched, event)

    def set_sound_beside(self, sound: QWidget, on: bool, width: int = 0) -> None:
        """(user 2026-12-19 "in short windows move them to the side") Sound beside the canvas, `width` wide, or back
        under it."""
        if on == self.sound_beside:
            if on and width and sound.width() != width:
                sound.setFixedWidth(width)
            return
        self.sound_beside = on
        self._cap_card()
        if on:
            self.below_card.removeWidget(sound)
            sound.setFixedWidth(width)
            self.card_row.addWidget(sound)
        else:
            self.card_row.removeWidget(sound)
            sound.setMinimumWidth(0)
            sound.setMaximumWidth(16777215)
            self.below_card.addWidget(sound)

    def _gaps(self) -> None:
        """The room round the bar and the picture in the work area: less in a narrow or short window."""
        side = NARROW_PAD if self.narrow else WELL_MARGINS[0]
        top, bottom = (6, 6) if self.short else (WELL_MARGINS[1], WELL_MARGINS[3])
        self.middle.setContentsMargins(side, top, side, bottom)

    def _right_width(self) -> None:
        width = max(NARROW_RIGHT if self.narrow or self.mid else RIGHT_WIDTH, self.right_need)
        for panel in (self.right_panel, self.right_stack):
            if panel.width() != width or panel.minimumWidth() != width:
                panel.setFixedWidth(width)

    def fit_right(self, need: int) -> None:
        """The right column at least as wide as the inspector's rows need beside its scroll bar: with another
        font or scroll bar than ours they were wider than NARROW_RIGHT allowed, and Only Here, Open Sprig and the
        Place/Crop/Look bar were cut at the right (Lichen, Ubuntu 24.04 at 1280x800, builds 9 and 10)."""
        if need != self.right_need:
            self.right_need = need
            self._right_width()


# Inside: the bloom's contents, sprigs shown open ---------------------------------------------

ROLE_NAME = Qt.ItemDataRole.UserRole + 20  # the name alone, without the [kind] tag
ROLE_TAG = Qt.ItemDataRole.UserRole + 21  # quiet text on the right: "2 hidden here", "filters", "no signal"
ROLE_SPRIG = Qt.ItemDataRole.UserRole + 22  # True for a sprig placement
ROLE_CHILDREN = Qt.ItemDataRole.UserRole + 23  # [(depth, name, is_sprig)]: what's inside a sprig
ROLE_KIND = Qt.ItemDataRole.UserRole + 24  # the source's kind, for its little icon
ROLE_SWATCH = Qt.ItemDataRole.UserRole + 25  # a colour source's colour
ROLE_LOCKED = Qt.ItemDataRole.UserRole + 26  # True when it can't be moved or picked on the canvas
# A sprig row whose gear can't open settings (it holds more than one leaf): its tool is a green sprig tile that opens
# the sprig, so it never looks like settings (Dew's sweep 1: the gear on Critter Catch's row opened the sprig)
ROLE_OPENS = Qt.ItemDataRole.UserRole + 27
ROW_H, CHILD_H, EYE_W = 32, 22, 26  # (Petal's lighter column, user 12-25 "lets try this": 30 px rows, 20 px tiles)
ACTION_W = 24  # each of the row's icons at the end: lock, settings, remove
ACTIONS = ("lock", "settings", "remove")
ICON = 20

KIND_NAMES = {"display_capture": "screen", "window_capture": "window", "game_capture": "game",
              "slideshow": "slide show",  # the Slide show plugin
              "camera": "camera", "color": "color",
              "image": "picture", "text": "text", "browser": "web page", "chat": "chat", "audio_input": "mic",
              "audio_output": "desktop sound", "app_audio": "app sound", "scene": "sprig", "media": "video",
              "capture_card": "capture card", "phone": "phone camera",
              "android_screen": "Phone screen"}


KIND_TINTS = {  # each kind its own colour, so a list reads at a glance (pink stays for Live and Recording)
    "game_capture": "#b388ff", "display_capture": "#7fb8ff", "window_capture": "#9aa7ff", "camera": "#4cc9f0",
    "chat": "#ffd23f", "browser": "#5fe0d0", "image": "#a6e36b", "slideshow": "#c8e86b", "media": "#ff9f5a",
    "text": "#dfe7e2", "audio_input": "#ffb35c", "audio_output": "#f2c46b", "app_audio": "#ffc98a",
    "capture_card": "#e08cff", "phone": "#6fd3ff", "android_screen": "#8fe07a", "sound_file": "#ff9f5a", "scene": "#e6e0ff", "nested": "#9aa7ff", "empty": "#9fb3a9",
}


# (V1 mockups 10 and 13) Each kind on the icon pack's coloured tile: (the pack's own glyph, or None to draw ours in
# white; the tile's colour). Sprigs keep their own pictures (four tiles, stacked layers) and sit on no tile.
KIND_TILES = {  # (user 2026-12-04) every kind drawn from the pack, so the tiles read as one clean set
    "text": ("type", "blue"), "camera": ("camera", "teal"), "image": ("picture", "blue"), "color": ("palette", "violet"),
    "display_capture": ("monitor", "blue"), "chat": ("chat", "violet"), "audio_input": ("mic", "green"),
    "audio_output": ("speaker", "orange"), "window_capture": ("window", "blue"), "game_capture": ("gamepad", "violet"),
    "phone": ("phone", "teal"), "android_screen": ("phonescreen", "green"), "capture_card": ("capturecard", "violet"),
    "slideshow": ("slides", "blue"), "browser": ("globe", "teal"), "app_audio": ("appsound", "orange"),
    "sound_file": ("note", "orange"), "media": ("film", "orange"),
    "nested": ("layers", "amber"),  # a sprig: stacked layers (user 2026-12-04: not the sprig icon)
    # (user 2026-12-05 "each plugins need better icons") the store plugins, each its own picture
    "break_guard": ("cup", "amber"), "ad_break": ("adbreak", "rose"), "countdown": ("hourglass", "yellow"),
    "countdown_timer": ("hourglass", "yellow"), "stream_timer": ("stopwatch", "teal"), "local_time": ("clock", "blue"),
    "next_stream": ("calendar", "violet"), "cover_art": ("album", "magenta"), "now_playing": ("disc", "cocoa"),
    "playing_now": ("gamepad", "lime"), "death_count": ("skull", "slate"), "goal_tracker": ("target", "green"),
    "hydration": ("drop", "blue"), "live_captions": ("captions", "teal"), "live_count": ("people", "rose"),
    "name_tag": ("nametag", "yellow"), "pinned": ("pinmsg", "orange"), "socials": ("share", "violet"),
    "sponsors": ("star", "amber"), "ticker": ("ticker", "blue"), "word_count": ("counter", "lime"),
    "audio_visualizer": ("bars", "orange"), "gradient": ("gradient", "magenta"), "pngtuber": ("avatar", "teal"),
    "instant_replay": ("replay", "magenta"), "clip_player": ("clipplay", "magenta"), "clip_frame": ("clipplay", "magenta"),
    "video_requests": ("play", "violet"),
    "clip_title": ("clipplay", "magenta"), "snap": ("snap", "cocoa"),
    "alerts": ("bulb", "amber"), "chat_walkers": ("walkers", "lime"), "critter_catch": ("bug", "green"), "critter_battles": ("gamepad", "rose"),
    "emote_wall": ("shapes", "magenta"), "fan_crown": ("health", "rose"), "first_five": ("flag", "teal"),
    "punishments": ("ban", "orange"), "roll_call": ("people", "teal"), "text_to_speech": ("sound", "blue"),
    "ending_cards": ("power", "violet"), "word_bloom": ("bloom", "rose"), "points_games": ("gamepad", "amber"),
    "acorn_toss": ("target", "orange"), "critter_memes": ("chat", "magenta"), "critter_bingo": ("star", "teal"),
    "tier_vote": ("layers", "amber"), "picture_peek": ("eye", "violet"), "letter_race": ("type", "orange"),
    "pond_cast": ("drop", "teal"), "doodle_patch": ("picture", "rose"),
    "critter_faces": ("avatar", "lime"),
    "canopy_quiz": ("info", "yellow"),
    "wheel_puzzle": ("gamepad", "amber"),
}
PLUGIN_TILE = ("plugleaf", "green")  # a plugin that names no icon of its own


def kind_tile(kind: str) -> tuple | None:
    """A kind's tile (pack icon, colour): ours, else a plugin's own `icon = ("name", "colour")` from the pack, else
    the plugin leaf. Built-in kinds without one keep their drawn chip."""
    tile = KIND_TILES.get(kind)
    if tile is not None:
        return tile
    from sprigcast.core.source import source_class

    try:
        cls = source_class(kind)
    except Exception:  # noqa: BLE001
        cls = None
    if cls is None or str(getattr(cls, "__module__", "")).startswith("sprigcast.sources"):
        return None
    own = getattr(cls, "icon", None)
    if isinstance(own, (tuple, list)) and len(own) == 2 and own[0] in icon_pack.PATHS and own[1] in icon_pack.TILE:
        return str(own[0]), str(own[1])
    return PLUGIN_TILE


def _mix(top: str | QColor, under: str, amount: float) -> QColor:
    a, b = QColor(top), QColor(under)
    return QColor(round(a.red() * amount + b.red() * (1 - amount)), round(a.green() * amount + b.green() * (1 - amount)),
                  round(a.blue() * amount + b.blue() * (1 - amount)))


_KIND_ICONS: dict[tuple, QPixmap] = {}  # each icon drawn once per look and size, then one drawPixmap a paint
KIND_ICONS_KEPT = 256


def paint_kind_icon(p: QPainter, r: QRectF, kind: str, colour: str | None = None, selected: bool = False,
                    sprig: bool = False) -> None:
    """The kind icon from a small picture kept for its kind, colour, pick, size and screen sharpness: drawing it
    line by line was some twenty calls into Qt for every row at every paint, each waiting for Python's lock while
    live. A list repainting under a right-click menu froze the window 0.4-1.1 s on the 2018 MacBook Pro (Dew,
    build 38, SC-6L7MSM)."""
    ratio = max(1.0, p.device().devicePixelRatioF()) if p.device() is not None else 1.0
    w, h = r.width(), r.height()
    key = (kind, colour, selected, sprig, round(w * 4), round(h * 4), ratio, theme.PANEL, theme.SELECT_BG,
           theme.mode_in_use)
    pix = _KIND_ICONS.get(key)
    if pix is None:
        pix = QPixmap(max(1, round(w * ratio)), max(1, round(h * ratio)))
        pix.setDevicePixelRatio(ratio)
        pix.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pix)
        _draw_kind_icon(painter, QRectF(0, 0, w, h), kind, colour, selected, sprig)
        painter.end()
        if len(_KIND_ICONS) >= KIND_ICONS_KEPT:
            _KIND_ICONS.pop(next(iter(_KIND_ICONS)))
        _KIND_ICONS[key] = pix
    # On whole screen pixels: a tile drawn at a half pixel (a row's centre at 125%) was smudged across two (fuzzy).
    p.drawPixmap(QPointF(round(r.x() * ratio) / ratio, round(r.y() * ratio) / ratio), pix)


LINE_ICON = 18  # a row's line icon, centred where its 20 px tile sat (the Sound rows' and menus' size)
LINE_FALLBACK = {"scene": "layers", "empty": "add"}  # built-in kinds with no tile of their own


def line_name(kind: str) -> str:
    """The pack drawing a kind shows as a plain line icon: its tile's picture without the tile."""
    tile = kind_tile(kind)
    name = tile[0] if tile is not None and tile[0] else LINE_FALLBACK.get(kind, "layers")
    return name if name in icon_pack.PATHS else icon_pack.APP_NAMES.get(name, "layers")  # (camera, speaker: app names)


_KIND_LINES: dict[tuple, QPixmap] = {}  # one small picture per kind, ink, size and screen scale


def paint_kind_line(p: QPainter, r: QRectF, kind: str, ink: str) -> None:
    """(user 12-27 "Change these too", the Sprigs list) a kind as a plain line icon in one ink, the same simple set
    as the menus and the Plugins window, in place of the coloured tile. Kept once drawn: one drawPixmap a paint."""
    ratio = max(1.0, p.device().devicePixelRatioF()) if p.device() is not None else 1.0
    side = round(min(r.width(), r.height()))
    name = line_name(kind)
    key = (name, ink, side, ratio)
    pix = _KIND_LINES.get(key)
    if pix is None:
        pix = icons.pixmap(f"outline:{name}", ink, side, ratio)
        if len(_KIND_LINES) >= KIND_ICONS_KEPT:
            _KIND_LINES.pop(next(iter(_KIND_LINES)))
        _KIND_LINES[key] = pix
    x = r.x() + (r.width() - side) / 2
    y = r.y() + (r.height() - side) / 2
    p.drawPixmap(QPointF(round(x * ratio) / ratio, round(y * ratio) / ratio), pix)


def _draw_kind_icon(p: QPainter, r: QRectF, kind: str, colour: str | None = None, selected: bool = False,
                    sprig: bool = False) -> None:
    """A small drawn icon on a soft colour chip saying what a source is: screen, window, game, camera,
    picture... Each kind has its own icon and colour, so you can tell them apart whatever they're named.
    sprig: a sprig showing that kind (same look, so a webcam sprig reads like a webcam)."""
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    tint = QColor(str(colour or "#888888")[:7]) if kind == "color" else QColor(KIND_TINTS.get(kind, "#9fb3a9"))
    under = theme.pick_gray() if selected else theme.PANEL
    tile = kind_tile(kind)
    if tile is not None:  # (V1) the icon pack's coloured tile, the same in Dark and Light
        pack, shade = tile
        if pack is not None:
            ratio = max(1.0, p.device().devicePixelRatioF())
            p.drawPixmap(r.topLeft(), icons.tile_pixmap(pack, shade, round(r.width()), ratio, bold=True, glow=False))
            p.restore()
            return
        top, bottom, edge = icon_pack.TILE[shade]
        icons.paint_bubble_tile(p, r, top, bottom, edge, max(1.0, p.device().devicePixelRatioF()), glow=False)
        side = r.width()
        chip = QColor(bottom)
        ink = QColor("#ffffff")
        scale = side / 22  # the glyphs below are drawn for a 22 tile; a bigger tile draws them bigger
        p.translate(r.center())
        p.scale(min(scale, 1.25), min(scale, 1.25))
        p.translate(-r.center())
    else:
        chip = _mix(tint, under, 0.17)
        p.setPen(QPen(_mix(tint, under, 0.42), 1))
        p.setBrush(chip)  # (user 2026-12-04: no glow) the chip's colour evenly
        p.drawRoundedRect(r.adjusted(0.5, 0.5, -0.5, -0.5), 7, 7)
        ink = QColor(theme.ink_on(tint.name(), chip.name()))  # (a light theme: deep enough to read on its pale chip)
    pen = QPen(ink, 1.7 if tile is not None else 1.5)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    c = r.center()
    cx, cy = c.x(), c.y()
    if kind == "display_capture":
        p.drawRoundedRect(QRectF(cx - 6.5, cy - 5, 13, 8.5), 1.5, 1.5)
        p.drawLine(QPointF(cx - 3, cy + 5.5), QPointF(cx + 3, cy + 5.5))
    elif kind == "window_capture":
        p.drawRoundedRect(QRectF(cx - 6.5, cy - 5.5, 13, 11), 1.5, 1.5)
        p.drawLine(QPointF(cx - 6.5, cy - 2), QPointF(cx + 6.5, cy - 2))
    elif kind == "game_capture":
        icons.paint_icon(p, QRectF(cx - 7.5, cy - 7.5, 15, 15), "gamepad", ink, 1.4)
    elif kind == "slideshow":  # pictures in a stack
        p.drawRoundedRect(QRectF(cx - 4.5, cy - 6.5, 11, 8.5), 1.5, 1.5)
        p.setBrush(chip)
        p.drawRoundedRect(QRectF(cx - 6.5, cy - 3.5, 11, 9), 1.5, 1.5)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawLine(QPointF(cx - 4.5, cy + 3.5), QPointF(cx - 2, cy + 0.5))
        p.drawLine(QPointF(cx - 2, cy + 0.5), QPointF(cx + 2.5, cy + 3.5))
    elif kind == "camera":
        p.drawRoundedRect(QRectF(cx - 7, cy - 4.5, 10, 9), 2, 2)
        path = QPainterPath()
        path.moveTo(cx + 3, cy - 1.5)
        path.lineTo(cx + 7, cy - 4)
        path.lineTo(cx + 7, cy + 4)
        path.lineTo(cx + 3, cy + 1.5)
        p.drawPath(path)
    elif kind == "phone":  # a phone standing up, its camera dot at the top
        p.drawRoundedRect(QRectF(cx - 4.5, cy - 7, 9, 14), 2.5, 2.5)
        p.drawLine(QPointF(cx - 1.5, cy + 4.5), QPointF(cx + 1.5, cy + 4.5))
        p.drawPoint(QPointF(cx, cy - 4.5))
    elif kind == "android_screen":  # a phone on its side, a play mark on its screen
        p.drawRoundedRect(QRectF(cx - 7, cy - 4.5, 14, 9), 2.5, 2.5)
        tri = QPainterPath()
        tri.moveTo(cx - 1.5, cy - 2)
        tri.lineTo(cx + 2, cy)
        tri.lineTo(cx - 1.5, cy + 2)
        tri.closeSubpath()
        p.drawPath(tri)
    elif kind == "capture_card":  # a capture box: its body, a play mark, and the HDMI port on its side
        p.drawRoundedRect(QRectF(cx - 5, cy - 4.5, 12, 9), 2.5, 2.5)
        tri = QPainterPath()
        tri.moveTo(cx - 0.5, cy - 2.2)
        tri.lineTo(cx + 3, cy)
        tri.lineTo(cx - 0.5, cy + 2.2)
        tri.closeSubpath()
        p.drawPath(tri)
        p.drawLine(QPointF(cx - 8, cy - 1.5), QPointF(cx - 5, cy - 1.5))
        p.drawLine(QPointF(cx - 8, cy + 1.5), QPointF(cx - 5, cy + 1.5))
    elif kind == "color":
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(str(colour or "#888888")[:7]))
        p.drawRoundedRect(QRectF(cx - 5.5, cy - 5.5, 11, 11), 3, 3)
    elif kind == "image":
        p.drawRoundedRect(QRectF(cx - 6.5, cy - 5.5, 13, 11), 2, 2)
        path = QPainterPath()
        path.moveTo(cx - 5, cy + 4)
        path.lineTo(cx - 1.5, cy)
        path.lineTo(cx + 1, cy + 2.5)
        path.lineTo(cx + 3, cy + 0.5)
        path.lineTo(cx + 5, cy + 4)
        p.drawPath(path)
        p.drawPoint(QPointF(cx + 2.5, cy - 2.5))
    elif kind == "text":
        p.drawLine(QPointF(cx - 5, cy - 5), QPointF(cx + 5, cy - 5))
        p.drawLine(QPointF(cx, cy - 5), QPointF(cx, cy + 5.5))
    elif kind == "chat":  # a speech bubble with a tail
        path = QPainterPath()
        path.addRoundedRect(QRectF(cx - 6.5, cy - 5.5, 13, 9), 3, 3)
        p.drawPath(path)
        p.drawLine(QPointF(cx - 3, cy + 3.5), QPointF(cx - 4.5, cy + 6.5))
        p.drawLine(QPointF(cx - 4.5, cy + 6.5), QPointF(cx, cy + 3.5))
    elif kind == "browser":
        p.drawEllipse(QRectF(cx - 6, cy - 6, 12, 12))
        p.drawEllipse(QRectF(cx - 2.5, cy - 6, 5, 12))
        p.drawLine(QPointF(cx - 6, cy), QPointF(cx + 6, cy))
    elif kind in ("audio_input", "audio_output", "app_audio"):
        if kind == "audio_input":  # a mic
            p.drawRoundedRect(QRectF(cx - 2.5, cy - 6.5, 5, 8.5), 2.5, 2.5)
            p.drawArc(QRectF(cx - 5, cy - 3, 10, 7), 180 * 16, 180 * 16)
            p.drawLine(QPointF(cx, cy + 4), QPointF(cx, cy + 6.5))
        elif kind == "audio_output":  # a speaker: everything the PC plays
            icons.paint_icon(p, QRectF(cx - 7.5, cy - 7.5, 15, 15), "speaker", ink, 1.4)
        else:  # one app's sound: level bars
            for i, h in enumerate((4, 9, 6, 11, 5)):
                x = cx - 6 + i * 3
                p.drawLine(QPointF(x, cy + h / 2), QPointF(x, cy - h / 2))
    elif kind == "sound_file":  # a sound file: a note
        icons.paint_icon(p, QRectF(cx - 7.5, cy - 7.5, 15, 15), "note", ink, 1.4)
    elif kind == "media":  # a play triangle in a frame
        p.drawRoundedRect(QRectF(cx - 7, cy - 5.5, 14, 11), 2.5, 2.5)
        tri = QPainterPath()
        tri.moveTo(cx - 2, cy - 3)
        tri.lineTo(cx + 3.5, cy)
        tri.lineTo(cx - 2, cy + 3)
        tri.closeSubpath()
        p.drawPath(tri)
    elif kind == "scene":  # a sprig mixing things: four little tiles, each a kind's own colour
        p.setPen(Qt.PenStyle.NoPen)
        for (dx, dy), tile in zip(((-6.5, -6.5), (0.5, -6.5), (-6.5, 0.5), (0.5, 0.5)),
                                  ("game_capture", "camera", "chat", "media")):
            p.setBrush(QColor(KIND_TINTS[tile]))
            p.drawRoundedRect(QRectF(cx + dx, cy + dy, 6, 6), 1.8, 1.8)
    elif kind == "empty":  # nothing in it yet: a dashed box with a bright +
        dash = QPen(ink, 1.3)
        dash.setDashPattern([2.2, 1.8])
        p.setPen(dash)
        p.drawRoundedRect(QRectF(cx - 6.5, cy - 6.5, 13, 13), 3.5, 3.5)
        plus = QPen(QColor(theme.ACCENT_HOVER), 1.8)
        plus.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(plus)
        p.drawLine(QPointF(cx - 3, cy), QPointF(cx + 3, cy))
        p.drawLine(QPointF(cx, cy - 3), QPointF(cx, cy + 3))
    elif kind == "nested":  # sprigs inside a sprig: three stacked layers, each its own colour
        def layer(y: float, fill: str) -> None:
            path = QPainterPath()
            path.moveTo(cx, y - 3.6)
            path.lineTo(cx + 7, y)
            path.lineTo(cx, y + 3.6)
            path.lineTo(cx - 7, y)
            path.closeSubpath()
            p.setPen(QPen(_mix(fill, under, 0.55), 1))
            p.setBrush(QColor(fill))
            p.drawPath(path)

        layer(cy + 3.6, KIND_TINTS["camera"])
        layer(cy, KIND_TINTS["game_capture"])
        layer(cy - 3.6, theme.ACCENT)
    else:  # plugins and anything new: a little puzzle-ish dot
        p.drawEllipse(QRectF(cx - 4, cy - 4, 8, 8))
        p.drawPoint(QPointF(cx + 5.5, cy))
    p.restore()



BADGE = 22  # one status tile's room on a row

# A Leaves row's quiet tags as icons: what needs a look in warm colours, the rest quiet.
# (user 2026-12-06 "give it more of a v1 update") a row's status as small V1 tiles: (pack icon, tile colour)
_BADGES = {"problem": ("flag", "rose"), "not found": ("flag", "amber"), "lost": ("flag", "amber"),
           "closed": ("flag", "amber"), "busy": ("flag", "amber"), "unplugged": ("plug", "amber"),
           "waiting": ("hourglass", "yellow"), "starting": ("hourglass", "yellow"), "asleep": ("pause", "slate"),
           "filters": ("funnel", "violet")}
TOOL_TILE = 22  # a row's lock, settings and remove tiles
BADGE_TILE = 18  # a row's status tiles


def _paint_tile(p: QPainter, r: QRectF, name: str, shade: str) -> None:
    """One pack icon on its tile, from the kept pictures, on whole screen pixels (crisp at any scale)."""
    ratio = max(1.0, p.device().devicePixelRatioF()) if p.device() is not None else 1.0
    pix = icons.tile_pixmap(name, shade, round(r.width()), ratio, bold=True)
    p.drawPixmap(QPointF(round(r.x() * ratio) / ratio, round(r.y() * ratio) / ratio), pix)


def tag_badges(tag: str) -> list[tuple[str, str]]:
    """'2 hidden here · filters · problem' → the icons to draw for it, in that order."""
    out = []
    for word in (w.strip() for w in tag.split("·")):
        if word.endswith("hidden here"):
            out.append(("hide", "slate"))
        elif word in _BADGES:
            out.append(_BADGES[word])
    return out


FOLD_UNDER = 220  # (0.8, Petal pc-08 "a row's three small buttons fold into a More button") a narrower row folds them


def folded(top: QRectF) -> bool:
    return top.width() < FOLD_UNDER


def action_rects(top: QRectF) -> list[QRectF]:
    """Where a row's icons go: evenly spaced at the right end, lock first. A narrow row has one, More, at the end."""
    right = top.right() - 6
    if folded(top):
        return [QRectF(right - ACTION_W, top.y(), ACTION_W, top.height())]
    return [QRectF(right - ACTION_W * (len(ACTIONS) - i), top.y(), ACTION_W, top.height()) for i in range(len(ACTIONS))]


def row_actions(top: QRectF) -> tuple:
    return ("more",) if folded(top) else ACTIONS


def _picked(index) -> bool:
    view = index.model().parent() if index.model() is not None else None
    selection = view.selectionModel() if isinstance(view, QListWidget) else None
    return selection is not None and selection.isSelected(index)


def _tools_w(width: float) -> float:
    return ACTION_W + 6 if width < FOLD_UNDER else ACTION_W * len(ACTIONS) + 6


def row_name_room(width: float, index) -> float:
    """(Petal's lighter column) the room a Leaves row's name has: the dot and tile before it, its badges after it,
    and its tools when it's picked. Under the pointer the tools sit over the name's end on a band, so pointing
    never re-wraps a name; a locked row keeps room for its lock."""
    kind = index.data(ROLE_KIND) or ("nested" if index.data(ROLE_SPRIG) else "")
    left = EYE_W + (ICON + 8 if kind else 0)
    tools = _tools_w(width) if _picked(index) else ACTION_W + 6 if index.data(ROLE_LOCKED) else 4
    badges = tag_badges(index.data(ROLE_TAG) or "")
    return max(40.0, width - left - tools - (BADGE * len(badges) + 4 if badges else 0) - 6)


def _name_font(option_font: QFont) -> QFont:
    font = QFont(option_font)
    font.setWeight(QFont.Weight.Bold)
    return font


def row_top_height(width: float, index, font: QFont) -> int:
    """A row's own line: 32 px, taller only when its name wraps (names are always whole, never "...")."""
    name = index.data(ROLE_NAME) or index.data(Qt.ItemDataRole.DisplayRole) or ""
    metrics = QFontMetrics(_name_font(font))
    room = int(row_name_room(width, index))
    if metrics.horizontalAdvance(name) <= room:
        return ROW_H
    high = metrics.boundingRect(0, 0, room, 10000, int(Qt.TextFlag.TextWordWrap), name).height()
    return max(ROW_H, high + 12)


class InsideDelegate(QStyledItemDelegate):
    """Draws an Inside row (Petal's lighter column): a visibility dot, the kind's small tile, the whole name, quiet
    badges, then Lock, Settings and Remove as quiet icons while you point at it or pick it; a sprig's own contents
    underneath on branch lines. The picked row is a flat band with a green edge."""

    def sizeHint(self, option, index) -> QSize:  # noqa: N802
        children = index.data(ROLE_CHILDREN) or []
        view = self.parent()
        # As wide as the list shows, never wider: a row wider than the list scrolled sideways and cut the
        # lock, settings and remove icons off (user, 2026-11-20).
        width = view.viewport().width() if isinstance(view, QListWidget) else option.rect.width()
        top = row_top_height(width, index, option.font)
        return QSize(width, top + CHILD_H * len(children) + (4 if children else 0))

    def paint(self, p: QPainter, option, index) -> None:
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(option.rect)
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        hover = bool(option.state & QStyle.StateFlag.State_MouseOver)
        if selected or hover:  # a flat band, edge to edge: the picked one with a green edge
            band = QColor(theme.RAISED)
            if not selected:
                band.setAlphaF(0.55)
            p.fillRect(r, band)
            if selected:
                edge = 3 if theme.colors_in_use == "contrast" else 2
                p.fillRect(QRectF(r.x(), r.y(), edge, r.height()), QColor(theme.SELECT_EDGE))
        top_h = row_top_height(r.width(), index, option.font)
        top = QRectF(r.x(), r.y(), r.width(), top_h)
        shown = index.data(Qt.ItemDataRole.CheckStateRole) in (Qt.CheckState.Checked.value, Qt.CheckState.Checked)
        # Shown: a filled green dot. Hidden: an empty ring (V1 mockup 10).
        eye = QRectF(top.x() + 10, top.center().y() - 4.5, 9, 9)
        p.setPen(QPen(QColor(theme.ACCENT if shown else theme.LABEL), 1.5))
        p.setBrush(QColor(theme.ACCENT) if shown else Qt.BrushStyle.NoBrush)
        p.drawEllipse(eye)
        name = index.data(ROLE_NAME) or index.data(Qt.ItemDataRole.DisplayRole) or ""
        sprig = bool(index.data(ROLE_SPRIG))
        x = top.x() + EYE_W
        font = _name_font(option.font)
        kind = index.data(ROLE_KIND) or ("nested" if sprig else "")
        if kind:  # (user 12-27) a plain line icon in the name's own ink, not a coloured tile
            ink = theme.TEXT_BRIGHT if selected or shown else theme.LABEL
            paint_kind_line(p, QRectF(x + 1, top.center().y() - LINE_ICON / 2, LINE_ICON, LINE_ICON), kind, ink)
            x += ICON + 8
        badges = tag_badges(index.data(ROLE_TAG) or "")  # small icons, not words (the tooltip says it)
        room = row_name_room(r.width(), index)
        colour = theme.TEXT_BRIGHT if selected or shown else theme.LABEL
        p.setPen(QColor(colour))
        p.setFont(font)
        p.drawText(QRectF(x, top.y(), room, top.height()),
                   int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft) | int(Qt.TextFlag.TextWordWrap), name)
        bx = x + room + 2  # (room leaves the badges theirs, before the tools)
        for icon, shade in badges:  # small V1 tiles too (a problem rose, a wait yellow, filters violet)
            _paint_tile(p, QRectF(bx + 1, top.center().y() - BADGE_TILE / 2, BADGE_TILE, BADGE_TILE), icon, shade)
            bx += BADGE
        locked = bool(index.data(ROLE_LOCKED))
        actions = row_actions(top)
        slots = action_rects(top)
        tools = hover or selected  # the tools show when you point at (or pick) the row
        if actions == ("more",) and locked and not tools:
            actions = ("lock",)  # at rest a narrow locked row shows its lock alone, as a wide one
        if hover and not selected:  # the tools over the name's end, on the row's band, fading in from the left
            from PySide6.QtGui import QLinearGradient

            right = top.right()
            left = right - _tools_w(top.width()) - 18
            band = QColor(theme.PANE_FILL)
            fade = QLinearGradient(left, 0, left + 18, 0)
            clear = QColor(band)
            clear.setAlphaF(0.0)
            fade.setColorAt(0, clear)
            fade.setColorAt(1, band)
            p.fillRect(QRectF(left, top.y(), right - left, top.height()), fade)
            tint = QColor(theme.RAISED)
            tint.setAlphaF(0.55)
            p.fillRect(QRectF(left + 18, top.y(), right - left - 18, top.height()), tint)
        for action, slot in zip(actions, slots):
            if action == "lock" and locked and not tools:
                slot = slots[-1]  # at rest a locked row has its lock alone, at the end
            look = None  # (Petal's lighter column) quiet line icons, not tiles: lock amber when shut, Remove red
            if action == "lock" and (locked or tools):
                look = ("lock", theme.WARN) if locked else ("unlock", theme.MUTED)
            elif action == "settings" and tools:
                look = ("sprig", theme.ACCENT) if index.data(ROLE_OPENS) else ("gear", theme.MUTED)
            elif action == "remove" and tools:
                look = ("trash", theme.BAD)
            elif action == "more" and tools:
                look = ("menu", theme.MUTED)
            if look is not None:
                icons.paint_icon(p, QRectF(slot.center().x() - 8, slot.center().y() - 8, 16, 16), look[0], look[1], 1.6)
        children = index.data(ROLE_CHILDREN) or []
        y = top.bottom()
        p.setFont(QFont(option.font))
        for depth, child, child_sprig, *look in children:
            indent = top.x() + 24 + depth * 16
            p.setPen(QPen(QColor(theme.EDGE_STRONG), 2))
            p.drawLine(int(indent), int(y), int(indent), int(y + CHILD_H))
            tx = indent + 12
            child_kind = look[0] if look else ("nested" if child_sprig else "")
            if child_kind:  # what each thing inside is, at a glance
                paint_kind_line(p, QRectF(tx, y + CHILD_H / 2 - 8, 16, 16), child_kind,
                                theme.TEXT_BRIGHT if selected else theme.MUTED)
                p.setFont(QFont(option.font))
                tx += 22
            p.setPen(QColor(theme.MUTED if not selected else theme.TEXT_BRIGHT))
            p.drawText(QRectF(tx, y, top.right() - tx - 6, CHILD_H), Qt.AlignmentFlag.AlignVCenter, child)
            y += CHILD_H
        p.restore()

    def editorEvent(self, event, model, option, index) -> bool:  # noqa: N802
        """A click on the dot shows or hides the thing (like the old checkbox)."""
        if event.type() == QEvent.Type.MouseButtonRelease and event.button() == Qt.MouseButton.LeftButton:
            pos = event.position()
            top = QRectF(option.rect)
            high = row_top_height(top.width(), index, option.font)
            if pos.y() - option.rect.y() < high:
                row_top = QRectF(top.x(), top.y(), top.width(), high)
                for action, slot in zip(row_actions(row_top), action_rects(row_top)):
                    if slot.contains(pos):
                        self.parent().action_clicked.emit(index.row(), action)
                        return True
            if pos.x() - option.rect.x() < EYE_W and pos.y() - option.rect.y() < high:
                state = index.data(Qt.ItemDataRole.CheckStateRole)
                on = state in (Qt.CheckState.Checked, Qt.CheckState.Checked.value)
                model.setData(index, Qt.CheckState.Unchecked if on else Qt.CheckState.Checked,
                              Qt.ItemDataRole.CheckStateRole)
                return True
        return False


class InsideList(QListWidget):
    """The Inside list: drag a row to put it in front of or behind the others."""

    moved = Signal(int, int)  # from row, to row (rows are top-most first)
    sprig_dropped = Signal(str)  # a sprig dragged in from the library: its part id
    action_clicked = Signal(int, str)  # an icon at the end of a row: row (top-most first), "lock"/"settings"/"remove"

    def __init__(self):
        super().__init__()
        self.setItemDelegate(InsideDelegate(self))
        self.setMouseTracking(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)  # everything fits: no sideways
        self.setResizeMode(QListView.ResizeMode.Adjust)  # rows follow the list's width
        self.setSpacing(0)  # (Petal's lighter column) bands meet edge to edge
        # a picked row keeps room for its tools, so its name may take another line: lay the rows out again
        self.itemSelectionChanged.connect(self.scheduleDelayedItemsLayout)
        # (Dew's sweep 2) the scroll bar's room is always kept, so a row's lock, gear and bin stay put: when a long
        # list brought the bar in, the rows narrowed and the bin slid to where the gear sits in short lists. With
        # nothing to scroll, the same room is an empty margin.
        self.verticalScrollBar().rangeChanged.connect(lambda low, high: self._bar_idle(high <= low))
        self._bar_idle(True)

    def _bar_idle(self, idle: bool) -> None:
        self.setViewportMargins(0, 0, self.verticalScrollBar().sizeHint().width() if idle else 0, 0)

    def scrollContentsBy(self, dx: int, dy: int) -> None:  # noqa: N802 (Qt naming)
        # The rows sit on a see-through viewport, so Qt's quick shift of the old pixels left ghost rows
        # while scrolling (user's recording, 2026-12-03): draw the whole view fresh instead
        super().scrollContentsBy(dx, dy)
        self.viewport().update()

    def event(self, event) -> bool:  # noqa: D102
        handled = theme.view_activation(self, event)  # no repaint when a pop-up takes the focus
        return super().event(event) if handled is None else handled

    def mousePressEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        # The row a drag starts from is the row pressed: currentRow() isn't always it (after a move rebuilds the
        # list, or on the first drag), and a drop measured from the wrong row did nothing (Dew, build 7).
        self._pressed_row = self.indexAt(event.position().toPoint()).row()
        super().mousePressEvent(event)

    def _dragged_row(self) -> int:
        row = getattr(self, "_pressed_row", -1)
        return row if 0 <= row < self.count() else self.currentRow()

    def startDrag(self, actions) -> None:  # noqa: N802 (Qt naming)
        from sprigcast.app.drag import start_drag

        start_drag(self, actions)  # not Qt's own: it held Python's lock for the whole drag (app/drag.py)

    def dragEnterEvent(self, event) -> None:  # noqa: N802
        if event.mimeData().hasFormat(SPRIG_MIME):
            event.acceptProposedAction()
            return
        super().dragEnterEvent(event)
        if event.source() is self:
            event.accept()

    def _slot_at(self, y: float, source: int = -1) -> int:
        """Where a row dragged to this height goes: before the row under it (its top half) or after it.
        Worked out here, not by Qt: a sprig's row is tall (its contents listed under it), and Qt only lets a
        drop land in a few pixels at its very top or bottom, so most drops did nothing (PC, 2026-11-20)."""
        for row in range(self.count()):
            rect = self.visualItemRect(self.item(row))
            if y >= rect.bottom():
                continue
            if source < 0 or row == source:
                return row if y < rect.center().y() else row + 1
            # Dragged onto a row: past its first quarter going down (its last quarter going up) it goes beyond it.
            # With the halfway line, a drop on the upper half of the next row down put it back where it was, so
            # one-row moves down mostly did nothing (PC build 6).
            if row > source:
                return row + 1 if y >= rect.top() + rect.height() / 4 else row
            return row if y < rect.bottom() - rect.height() / 4 else row + 1
        return self.count()

    def dragMoveEvent(self, event) -> None:  # noqa: N802
        if event.mimeData().hasFormat(SPRIG_MIME):
            event.acceptProposedAction()
            return
        if event.source() is not self:
            super().dragMoveEvent(event)
            return
        slot = self._slot_at(event.position().y(), self._dragged_row())
        if slot != getattr(self, "_drop_slot", None):
            self._drop_slot = slot
            self.viewport().update()
        event.setDropAction(Qt.DropAction.MoveAction)
        event.accept()

    def dragLeaveEvent(self, event) -> None:  # noqa: N802
        self._drop_slot = None
        self.viewport().update()
        super().dragLeaveEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        slot = getattr(self, "_drop_slot", None)
        if slot is None or not self.count():
            return
        if slot < self.count():
            y = self.visualItemRect(self.item(slot)).top()
        else:
            y = self.visualItemRect(self.item(self.count() - 1)).bottom()
        p = QPainter(self.viewport())
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor(theme.ACCENT), 2))
        p.drawLine(QPointF(8, y), QPointF(self.viewport().width() - 8, y))
        p.end()

    def dropEvent(self, event) -> None:  # noqa: N802
        """Work out where the row was dropped and let the window reorder the bloom (it rebuilds the list)."""
        self._drop_slot = None
        self.viewport().update()
        if event.mimeData().hasFormat(SPRIG_MIME):
            event.setDropAction(Qt.DropAction.CopyAction)
            event.accept()
            self.sprig_dropped.emit(bytes(event.mimeData().data(SPRIG_MIME)).decode())
            return
        source = self._dragged_row()
        slot = self._slot_at(event.position().y(), source)
        target = slot - 1 if slot > source else slot  # the slot counts the row being moved
        event.setDropAction(Qt.DropAction.IgnoreAction)
        event.accept()
        if source >= 0 and target != source:
            self.moved.emit(source, max(0, min(self.count() - 1, target)))


def kind_icon(kind: str, size: int = 20) -> QIcon:
    """The Leaves list's chip for a kind as an icon, for menus (+ Add), sharp on high-DPI screens."""
    from PySide6.QtGui import QPixmap

    pix = QPixmap(size * 2, size * 2)
    pix.setDevicePixelRatio(2)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    paint_kind_icon(p, QRectF(0, 0, size, size), kind)
    p.end()
    return QIcon(pix)
