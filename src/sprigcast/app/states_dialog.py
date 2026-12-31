"""The Live states window for a sprig: named looks, like "Alert showing", each showing some of its items."""

from __future__ import annotations

import logging

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSizePolicy,
    QStyledItemDelegate,
    QVBoxLayout,
    QWidget,
)

from sprigcast.app import card as popups
from sprigcast.app import theme
from sprigcast.app.card import SAVE_PILL, CardDialog
from sprigcast.core.scene import Scene, SceneCollection, SprigState
from sprigcast.core.lang import tr, tt


log = logging.getLogger(__name__)

LIST_H = 236  # about five lines, then the list scrolls inside its card
LIST_MOST = 7  # (Petal, build 16) the lists grow to show up to this many lines before they scroll
LIST_STYLE = (f"QListWidget {{ background: {theme.CHROME}; border: 1px solid {theme.EDGE_STRONG}; border-radius: 16px;"
              " padding: 6px; } QListWidget::item { padding: 6px 8px; border-radius: 10px; }")


ROW_H = 46  # a state's or an item's line
ICON_HIT = 32  # rename and remove: 32 x 32 to press (Petal)


class _Blank(QStyledItemDelegate):
    """The list's own drawing of a row stays out: its row widget is all there is."""

    def paint(self, painter, option, index) -> None:  # noqa: D401
        return

    def sizeHint(self, option, index):  # noqa: N802
        return QSize(0, ROW_H)

    def updateEditorGeometry(self, editor, option, index) -> None:  # noqa: N802
        # (Petal, build 16) a row widget takes the whole line: Qt's own placing leaves room for a tick box first,
        # which pushed What Shows' rows 27 px in from the card's edge
        editor.setGeometry(option.rect)


class _StateRow(QWidget):
    """A state's line: its name (ending in "…" when long, whole on hover), and on the picked one rename and remove."""

    def __init__(self, dialog: "StatesDialog", name: str):
        from sprigcast.app import icons

        super().__init__()
        self.setObjectName("stateRow")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.whole = name
        row = QHBoxLayout(self)
        row.setContentsMargins(14, 0, 8, 0)
        row.setSpacing(4)
        self.name = QLabel(name)
        self.name.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.name.setToolTip(name)
        row.addWidget(self.name, 1)
        self.buttons = []
        for icon, tip, job in (("pencil", "Rename state", dialog._rename), ("trash", "Remove state", dialog._remove)):
            button = QPushButton()  # (a style-sheeted QToolButton drew its icon at about 10 px whatever its icon size)
            button.setIcon(icons.icon(icon, theme.PICK_TEXT, 18))  # (Petal, build 16) drawn about 14 px, 32 to press
            button.setIconSize(QSize(18, 18))
            button.setAutoDefault(False)
            button.setFixedSize(ICON_HIT, ICON_HIT)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setToolTip(tt(tip))
            button.setAccessibleName(tt(tip))
            button.setStyleSheet("QPushButton { background: transparent; border: none; border-radius: 8px; padding: 0px; min-height: 0px; }"
                                 "QPushButton:hover { background: rgba(0, 0, 0, 0.10); }")
            button.clicked.connect(job)
            button.hide()
            row.addWidget(button)
            self.buttons.append(button)
        self.picked(False)

    def picked(self, on: bool) -> None:
        self.setStyleSheet(f"#stateRow {{ background: {theme.pick_fill() if on else 'transparent'};"
                           " border-radius: 12px; }"
                           f"QLabel {{ color: {theme.PICK_TEXT if on else theme.TEXT_BRIGHT}; background: transparent;"
                           f" font-size: 14px; font-weight: {800 if on else 600}; }}")
        for button in self.buttons:
            button.setVisible(on)
        self._elide()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._elide()

    def _elide(self) -> None:
        room = self.name.width()
        if room > 0:
            self.name.setText(self.name.fontMetrics().elidedText(self.whole, Qt.TextElideMode.ElideRight, room))


class _ItemRow(QWidget):
    """An item's line in What Shows: its name and a switch at the right."""

    def __init__(self, name: str, on: bool, toggled):
        from sprigcast.app.live_stage import Switch

        super().__init__()
        self.setObjectName("itemRow")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet(f"#itemRow {{ background: transparent; border-bottom: 1px solid {theme.PANE_LINE}; }}"
                           f"QLabel {{ color: {theme.TEXT_BRIGHT}; background: transparent; font-size: 14px;"
                           " font-weight: 600; }")
        row = QHBoxLayout(self)
        row.setContentsMargins(16, 0, 16, 0)
        self.whole = name
        self.name = QLabel(name)
        self.name.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.name.setToolTip(name)
        row.addWidget(self.name, 1)
        self.switch = Switch()
        self.switch.setChecked(on)
        self.switch.setCursor(Qt.CursorShape.PointingHandCursor)
        self.switch.setAccessibleName(tr("{name} shows", name=name))
        self.switch.toggled.connect(toggled)
        row.addWidget(self.switch)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        room = self.name.width()
        if room > 0:
            self.name.setText(self.name.fontMetrics().elidedText(self.whole, Qt.TextElideMode.ElideRight, room))


class StatesDialog(CardDialog):
    """(Petal, build 16 review row 11, user "good" 12-31) the sprig's name quiet beside the title; a States card with
    + Add, the picked state's rename and remove on its own row; a What Shows card with a switch per item. No state
    yet: one centred line with Add State, no Rename or Remove anywhere."""

    def __init__(self, collection: SceneCollection, part: Scene, parent: QWidget | None = None):
        from sprigcast.app import settings_window as sw
        from sprigcast.app.rail_window import title_icon
        from sprigcast.app.settings_cards import Block, SetCard
        from sprigcast.app.settings_parts import style as parts_style

        super().__init__("Live states", parent, width=760)
        self.states = [s.model_copy(deep=True) for s in part.states]
        # Every item in any layout of the sprig, top-most first.
        self.items: list[tuple[str, str]] = []
        for shape in collection.shapes(part):
            for item in reversed(shape.items):
                if all(sid != item.source for sid, _ in self.items):
                    self.items.append((item.source, collection.source(item.source).name))

        self.flat_shell()
        mark = QLabel()
        mark.setPixmap(title_icon("live"))
        mark.setStyleSheet("background: transparent;")
        head = self._head.layout()
        head.insertWidget(0, mark)
        self.heading.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Preferred)
        head.setStretchFactor(self.heading, 0)
        self.sprig_name = QLabel(part.name)
        self.sprig_name.setStyleSheet(f"color: {theme.MUTED}; background: transparent; font-size: 15px;"
                                      " font-weight: 600;")
        self.sprig_name.setToolTip(part.name)
        self.sprig_name.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        head.addWidget(self.sprig_name, 1)
        self.body.setContentsMargins(20, 18, 20, 18)
        inner = self._scroll.widget()
        inner.setStyleSheet(f"#popCardBody {{ background: {theme.BG}; }}")  # the darker well under its cards
        self._scroll.viewport().setObjectName("statesWell")
        self._scroll.viewport().setStyleSheet(f"#statesWell {{ background: {theme.BG}; }}")

        self.state_list = QListWidget()
        self.state_list.setItemDelegate(_Blank(self.state_list))
        self.state_list.currentRowChanged.connect(self._show_state)
        self.item_list = QListWidget()
        self.item_list.setItemDelegate(_Blank(self.item_list))
        self.item_list.itemChanged.connect(self._item_ticked)
        self.state_list.setObjectName("statesList")
        self.item_list.setObjectName("itemsList")
        for box in (self.state_list, self.item_list):
            box.setStyleSheet(f"#{box.objectName()} {{ background: transparent; border: none; outline: none;"
                              f" padding: 0px; margin: 0px; }} #{box.objectName()}::item {{ padding: 0px;"
                              " margin: 0px; border: none; background: transparent; }")
            box.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            box.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            box.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)  # a long list scrolls in its card
            box.setFixedHeight(LIST_H)
        self.state_list.setSpacing(2)
        add = self.add_button = QPushButton(tt("+ Add"))
        add.setStyleSheet(theme.SMALL_PILL_STYLE + theme.SAVE_COLORS)
        add.setCursor(Qt.CursorShape.PointingHandCursor)
        add.setAutoDefault(False)
        add.setToolTip(tr("Add a state"))
        add.clicked.connect(self._add)
        cards = self.cards = QWidget()
        cards.setObjectName("settingsWindow")  # the Settings cards' look, on these cards only
        cards.setStyleSheet(sw.window_style() + parts_style() + "#settingsWindow { background: transparent; }"
                            "#settingsWindow #statesList, #settingsWindow #itemsList { padding: 0px; }"
                            "#settingsWindow #statesList::item, #settingsWindow #itemsList::item"
                            " { padding: 0px; margin: 0px; border: none; background: transparent; }")
        two = QHBoxLayout(cards)
        two.setContentsMargins(0, 0, 0, 0)
        two.setSpacing(18)
        states = SetCard("live", "States", action=add)
        states.add(Block(self.state_list, top=8, bottom=8))
        self.shows_card = SetCard("eye", "What Shows")
        self.shows_card.add(Block(self.item_list, top=0, bottom=0))
        two.addWidget(states, 45)
        two.addWidget(self.shows_card, 55)
        self.body.addWidget(cards)
        # No state yet: one centred line and Add State
        none = self.none = QWidget()
        col = QVBoxLayout(none)
        col.setContentsMargins(0, 40, 0, 40)
        col.setSpacing(8)
        title = QLabel(tt("No states yet"))
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; background: transparent; font-size: 18px; font-weight: 900;")
        words = QLabel(tr("A state shows only some of this sprig’s parts."))
        words.setAlignment(Qt.AlignmentFlag.AlignCenter)
        words.setWordWrap(True)
        words.setStyleSheet(f"color: {theme.MUTED}; background: transparent;")
        first = QPushButton(tt("+ Add state"))
        first.setStyleSheet(SAVE_PILL)
        first.setCursor(Qt.CursorShape.PointingHandCursor)
        first.setAutoDefault(False)
        first.clicked.connect(self._add)
        col.addWidget(title)
        col.addWidget(words)
        col.addSpacing(10)
        col.addWidget(first, 0, Qt.AlignmentFlag.AlignHCenter)
        self.body.addWidget(none)
        self.ok = self.add_buttons(tr("Save"))
        self._fill_states()

    def _fill_states(self, select: int = 0) -> None:
        self.state_list.blockSignals(True)
        self.state_list.clear()
        for state in self.states:
            entry = QListWidgetItem(state.name)
            entry.setSizeHint(QSize(0, ROW_H))
            self.state_list.addItem(entry)
            self.state_list.setItemWidget(entry, _StateRow(self, state.name))
        self.state_list.blockSignals(False)
        empty = not self.states
        self.cards.setVisible(not empty)
        self.none.setVisible(empty)
        if self.states:
            self.state_list.setCurrentRow(min(select, len(self.states) - 1))
            self._show_state(self.state_list.currentRow())
        else:
            self._show_state(-1)

    def _show_state(self, row: int) -> None:
        for at in range(self.state_list.count()):
            widget = self.state_list.itemWidget(self.state_list.item(at))
            if widget is not None:
                widget.picked(at == row)
        self.item_list.blockSignals(True)
        self.item_list.clear()
        state = self.states[row] if 0 <= row < len(self.states) else None
        self.item_list.setEnabled(state is not None)
        self.shows_card.set_say(state.name if state else "")
        for source_id, name in self.items:
            entry = QListWidgetItem(name)
            entry.setData(Qt.ItemDataRole.UserRole, source_id)
            entry.setFlags(entry.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            entry.setSizeHint(QSize(0, ROW_H))
            hidden = state is not None and source_id in state.hide
            entry.setCheckState(Qt.CheckState.Unchecked if hidden else Qt.CheckState.Checked)
            self.item_list.addItem(entry)

            def toggled(on: bool, e=entry) -> None:
                e.setCheckState(Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)

            self.item_list.setItemWidget(entry, _ItemRow(name, not hidden, toggled))
        self.item_list.blockSignals(False)
        self._fit_lists()

    def _fit_lists(self) -> None:
        """(Petal, build 16) both cards as tall as the longer list (five to seven lines), so no scroll bar shows while
        every line fits; past seven the list scrolls inside its card."""
        lines = max(self.item_list.count(), sum(self.state_list.sizeHintForRow(i) + 2 for i in
                                                range(self.state_list.count())) // ROW_H)
        high = min(max(LIST_H, lines * ROW_H + 2), LIST_MOST * ROW_H + 2)
        for box in (self.state_list, self.item_list):
            box.setFixedHeight(high)
        if self.item_list.count() * ROW_H > high:
            log.debug("live states: %d lines in %d px, What Shows scrolls", self.item_list.count(), high)

    def _item_ticked(self, entry: QListWidgetItem) -> None:
        widget = self.item_list.itemWidget(entry)
        if widget is not None:  # (ticked from outside: its switch follows)
            widget.switch.blockSignals(True)
            widget.switch.setChecked(entry.checkState() == Qt.CheckState.Checked)
            widget.switch.blockSignals(False)
        row = self.state_list.currentRow()
        if not 0 <= row < len(self.states):
            return
        state = self.states[row]
        source_id = entry.data(Qt.ItemDataRole.UserRole)
        hide = set(state.hide)
        if entry.checkState() == Qt.CheckState.Checked:
            hide.discard(source_id)
        else:
            hide.add(source_id)
        state.hide = [sid for sid, _ in self.items if sid in hide]

    def _ask_name(self, title: str, text: str = "") -> str | None:
        name, ok = popups.ask_text(self, tr(title), tr("Name"), text, placeholder="Alert showing")
        name = name.strip()
        if not ok or not name:
            return None
        if any(s.name == name for s in self.states if s.name != text):
            log.info("live states: %r is taken in this sprig, not made again", name)
            return None  # names must be unique: Live and hotkeys find states by name
        return name

    def _add(self) -> None:
        name = self._ask_name(tr("New state"))
        if name:
            # Start from the current state's look, so a small change is a small edit.
            row = self.state_list.currentRow()
            hide = list(self.states[row].hide) if 0 <= row < len(self.states) else []
            self.states.append(SprigState(name=name, hide=hide))
            self._fill_states(len(self.states) - 1)

    def _rename(self) -> None:
        row = self.state_list.currentRow()
        if 0 <= row < len(self.states):
            name = self._ask_name(tr("Rename state"), self.states[row].name)
            if name:
                self.states[row].name = name
                self._fill_states(row)

    def _remove(self) -> None:
        row = self.state_list.currentRow()
        if 0 <= row < len(self.states):
            del self.states[row]
            self._fill_states(row)

    def apply_to(self, part: Scene) -> None:
        """Save the states on the sprig. Its current state survives if it still exists."""
        current = part.state
        part.states = self.states
        if current is not None and all(s.name != current for s in self.states):
            part.state = None
