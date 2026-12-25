"""The Live states window for a sprig: named looks, like "Alert showing", each showing some of its items."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from sprigcast.app import card as popups
from sprigcast.app import theme
from sprigcast.app.card import CardDialog, field_label
from sprigcast.core.scene import Scene, SceneCollection, SprigState
from sprigcast.core.lang import tr, tt


LIST_STYLE = (f"QListWidget {{ background: {theme.CHROME}; border: 1px solid {theme.EDGE_STRONG}; border-radius: 16px;"
              " padding: 6px; } QListWidget::item { padding: 6px 8px; border-radius: 10px; }")


class StatesDialog(CardDialog):
    def __init__(self, collection: SceneCollection, part: Scene, parent: QWidget | None = None):
        super().__init__(f"Live states · {part.name}", parent, width=620)
        self.states = [s.model_copy(deep=True) for s in part.states]
        # Every item in any layout of the sprig, top-most first.
        self.items: list[tuple[str, str]] = []
        for shape in collection.shapes(part):
            for item in reversed(shape.items):
                if all(sid != item.source for sid, _ in self.items):
                    self.items.append((item.source, collection.source(item.source).name))

        self.state_list = QListWidget()
        self.state_list.currentRowChanged.connect(self._show_state)
        add = QPushButton(tt("+ State"))
        add.clicked.connect(self._add)
        rename = QPushButton(tt("Rename"))
        rename.clicked.connect(self._rename)
        remove = QPushButton(tt("Remove"))
        remove.clicked.connect(self._remove)
        left = QVBoxLayout()
        left.setSpacing(8)
        left.addWidget(field_label(tr("States")))
        left.addWidget(self.state_list, 1)
        row = QHBoxLayout()
        row.setSpacing(6)
        for b in (add, rename, remove):
            b.setStyleSheet(theme.button_style(15, "7px 12px"))
            b.setAutoDefault(False)
            row.addWidget(b)
        remove.setStyleSheet(theme.REMOVE_PILL)  # (user 2026-12-02: Remove buttons are red)
        left.addLayout(row)
        self.item_list = QListWidget()
        self.item_list.itemChanged.connect(self._item_ticked)
        right = QVBoxLayout()
        right.setSpacing(8)
        self.shows_label = field_label(tr("Shows"))
        right.addWidget(self.shows_label)
        right.addWidget(self.item_list, 1)
        body = QHBoxLayout()
        body.setSpacing(16)
        body.addLayout(left, 1)
        body.addLayout(right, 1)
        for box in (self.state_list, self.item_list):
            box.setStyleSheet(LIST_STYLE)
        self.state_list.setFixedHeight(220)
        self.body.addLayout(body, 1)
        self.go_flat(("live", "rose"))  # (0.8 flat, Hemlock 12-25)
        # two flat panes: a tinted bar over each list, the lists to the edges, one hairline between them
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        left.setSpacing(0)
        right.setSpacing(0)
        row.setContentsMargins(24, 10, 20, 12)
        bar = (f"QLabel {{ background: {theme.PANE_TITLE}; color: {theme.TEXT_BRIGHT}; font-weight: 800;"
               f" padding: 8px 24px; border: none; border-bottom: 1px solid {theme.PANE_LINE}; }}")
        left.itemAt(0).widget().setStyleSheet(bar)
        self.shows_label.setStyleSheet(bar)
        flat_list = LIST_STYLE + ("QListWidget { border: none; border-radius: 0px; background: transparent;"
                                  " padding: 4px 8px 4px 16px; }")
        for box in (self.state_list, self.item_list):
            box.setStyleSheet(flat_list)
        line = QFrame()
        line.setFixedWidth(1)
        line.setStyleSheet(f"background: {theme.PANE_LINE}; border: none;")
        body.insertWidget(1, line)
        self.ok = self.add_buttons(tr("Save"))
        self._fill_states()

    def _fill_states(self, select: int = 0) -> None:
        self.state_list.clear()
        for state in self.states:
            self.state_list.addItem(state.name)
        if self.states:
            self.state_list.setCurrentRow(min(select, len(self.states) - 1))
        else:
            self._show_state(-1)

    def _show_state(self, row: int) -> None:
        self.item_list.blockSignals(True)
        self.item_list.clear()
        state = self.states[row] if 0 <= row < len(self.states) else None
        self.item_list.setEnabled(state is not None)
        self.shows_label.setText((tr("“{name}” shows", name=state.name) if state else tr("Add a state with + State")))
        for source_id, name in self.items:
            entry = QListWidgetItem(name)
            entry.setData(Qt.ItemDataRole.UserRole, source_id)
            entry.setFlags(entry.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            hidden = state is not None and source_id in state.hide
            entry.setCheckState(Qt.CheckState.Unchecked if hidden else Qt.CheckState.Checked)
            self.item_list.addItem(entry)
        self.item_list.blockSignals(False)

    def _item_ticked(self, entry: QListWidgetItem) -> None:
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
