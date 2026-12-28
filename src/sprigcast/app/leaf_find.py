"""Find a leaf (user 2026-12-16: "finding everything easily"): the Leaves card's search box and kind chips, and the
quiet "On top" / "At the back" words around the list, so a long bloom reads like a stack, not a guess.

Light: nothing runs until you type or pick a chip, and filtering only hides rows that are already there."""

from __future__ import annotations

from types import SimpleNamespace

from PySide6.QtCore import QEvent, QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget

from sprigcast.app import leaf_groups, theme
from sprigcast.core.lang import tr, tt

SHOW_FROM = 5  # rows before the search box and chips show: a short list needs no finding
CHIPS_SHOWN = 3  # kind chips beside All before "More" (fewer when the card is narrow: they never get cut)
# (Petal's lighter column) 24 px chips
CHIP_STYLE = (f"QPushButton {{ background: transparent; border: 1px solid {theme.PANE_LINE}; border-radius: 12px;"
              f" padding: 0px 10px; min-height: 22px; max-height: 22px; color: {theme.TEXT}; font-size: 13px;"
              f" font-weight: 700; }} QPushButton:hover {{ background: {theme.RAISED}; }}"
              + theme.pick_checked("QPushButton"))  # (Petal) chips are picks: flat with an edge, 24 px
# Short words for the chips (the groups' full names are in More and the tooltips)
SHORT = {"cameras": "Cameras", "screens": "Screens", "pages": "Pages", "pictures": "Pictures", "text": "Text",
         "sprigs": "Sprigs", "sounds": "Sounds", "plugins": "Plugins"}


def stack_word(text: str) -> QLabel:
    """On Top / At the Back: the stack order in quiet Title Case words, like the folder lines (Petal's lighter
    column; the reorder keys already exist)."""
    label = QLabel(tt(text))
    label.setStyleSheet(f"color: {theme.MUTED}; font-size: 12px; font-weight: 600; background: transparent;")
    return label


def row_matches(name: str, kind: str, text: str, group: str) -> bool:
    """One row against the search: a sprig row counts as what it shows (its kind tile), so Cameras finds the
    Face Cam sprig in a bloom."""
    return leaf_groups.matches(SimpleNamespace(name=name or "", kind=kind or ""), text, group)


class LeafFinder(QWidget):
    """The search box, then All N and the kinds this list holds (the first few, the rest under More)."""

    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.group = ""
        self.counts: dict[str, int] = {}
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        from sprigcast.app.sound_pickers import search_field

        self.field: QLineEdit = search_field(tr("Find a sprig"))
        self.field.setMinimumHeight(30)
        self.field.textChanged.connect(lambda _text: self.changed.emit())
        lay.addWidget(self.field)
        self.chips_row = QHBoxLayout()
        self.chips_row.setSpacing(6)
        lay.addLayout(self.chips_row)
        self.chips: dict[str, QPushButton] = {}
        self.more = QPushButton(tr("More ▾"))
        self.more.setStyleSheet(CHIP_STYLE)
        self.more.setCursor(Qt.CursorShape.PointingHandCursor)
        self.more.clicked.connect(self._more_menu)

    def text(self) -> str:
        return self.field.text()

    def set_kinds(self, kinds: list[str]) -> None:
        """The kinds of the rows now in the list: chips for the groups found, most rows first after All."""
        counts: dict[str, int] = {}
        for kind in kinds:
            group = leaf_groups.group_of(kind)
            counts[group] = counts.get(group, 0) + 1
        self.total = len(kinds)
        if counts == self.counts and self.chips:
            self.chips["all"].setText(tr("All {n}", n=self.total))
            return
        self.counts = counts
        if self.group and self.group not in counts:
            self.group = ""  # the picked kind's last leaf went
        self._lay_chips()

    def _lay_chips(self) -> None:
        while self.chips_row.count():
            widget = self.chips_row.takeAt(0).widget()
            if widget is not None and widget is not self.more:
                widget.hide()
                widget.deleteLater()
        self.chips = {}
        order = [g for g, _label in leaf_groups.GROUPS if g in self.counts]
        order.sort(key=lambda g: -self.counts[g])  # (stable: ties keep the GROUPS order)
        room = max(self.width(), 200)
        used = self._add_chip("all", tr("All {n}", n=getattr(self, "total", 0)))
        more_w = self.more.sizeHint().width() + self.chips_row.spacing()
        want = order[:CHIPS_SHOWN]
        if self.group and self.group not in want:
            want = want[:CHIPS_SHOWN - 1] + [self.group]  # the picked one stays in sight
        shown = []
        for group in want:
            chip_w = self._chip_width(tr(SHORT[group]))
            left_over = len(order) - len(shown) - 1  # groups still to place after this one
            if used + chip_w + (more_w if left_over > 0 else 0) > room and group != self.group:
                continue
            used += self._add_chip(group, tr(SHORT[group]))
            shown.append(group)
        self.hidden_groups = [g for g in order if g not in shown]
        if self.hidden_groups:
            self.chips_row.addWidget(self.more)
            self.more.show()
        else:
            self.more.hide()
        self.chips_row.addStretch(1)
        self._mark()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if event.oldSize().width() != event.size().width() and self.counts:
            self._lay_chips()  # as many chips as the width holds

    def _chip_width(self, text: str) -> int:
        probe = QPushButton(text)
        probe.setStyleSheet(CHIP_STYLE)
        probe.ensurePolished()
        width = probe.sizeHint().width()
        probe.deleteLater()
        return width + self.chips_row.spacing()

    def _add_chip(self, group: str, text: str) -> int:
        chip = QPushButton(text)
        chip.setCheckable(True)
        chip.setStyleSheet(CHIP_STYLE)
        chip.setCursor(Qt.CursorShape.PointingHandCursor)
        if group != "all":
            chip.setToolTip(tr(dict(leaf_groups.GROUPS)[group]))
        chip.clicked.connect(lambda _on=False, g=group: self.pick("" if g == "all" else g))
        self.chips[group] = chip
        self.chips_row.addWidget(chip)
        chip.ensurePolished()
        return chip.sizeHint().width() + self.chips_row.spacing()

    def _more_menu(self) -> None:
        from sprigcast.app.menu_look import V1Menu

        menu = V1Menu(self)
        labels = dict(leaf_groups.GROUPS)
        for group in self.hidden_groups:
            action = menu.addAction(f"{tr(labels[group])}  ({self.counts.get(group, 0)})")
            action.triggered.connect(lambda _on=False, g=group: self._pick_hidden(g))
        menu.exec(self.more.mapToGlobal(self.more.rect().bottomLeft()))

    def _pick_hidden(self, group: str) -> None:
        self.group = group
        self._lay_chips()  # the picked kind shows as a chip
        self.changed.emit()

    def pick(self, group: str) -> None:
        self.group = group
        self._mark()
        self.changed.emit()

    def _mark(self) -> None:
        for group, chip in self.chips.items():
            chip.setChecked(group == (self.group or "all"))

    def clear(self) -> None:
        self.group = ""
        self.field.clear()
        self._mark()

    def active(self) -> bool:
        return bool(self.field.text().strip() or self.group)



class ResizeWatch(QObject):
    """Calls `then` once after the watched card changes size (the stack words fit themselves to the room)."""

    def __init__(self, watched, then):
        super().__init__(watched)
        self.then = then
        self.queued = False
        watched.installEventFilter(self)

    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        if event.type() == QEvent.Type.Resize and not self.queued:
            self.queued = True
            QTimer.singleShot(0, self, self._run)
        return False

    def _run(self) -> None:
        self.queued = False
        self.then()
