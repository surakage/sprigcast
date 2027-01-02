"""Add a sprig to several blooms at once (user 2026-12-16, "build up their blooms with less hassle"; mockup
289/3b): one tick per bloom, the ones that already show it ticked and greyed, then one "Add to N Blooms". A bloom's
twins on the other canvases get it too (MainWindow._add_part_to_blooms), so each bloom is listed once, by the name
of the bloom the others link to."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from sprigcast.app import theme
from sprigcast.app.card import CardDialog
from sprigcast.core.lang import tr

SHOWN_ROWS = 8  # rows before the list scrolls


def families(collection, part) -> list[tuple[str, str, bool]]:
    """(bloom id, name, already shows the sprig) for each bloom and its twins, as one row, in list order. The id is
    the family's first bloom; the sprig going in it goes in its twins too."""
    shows = [s for s in collection.scenes if s.kind == "show"]
    ids = {s.id for s in shows}
    by_id = {c.id: c for c in collection.sources}
    main = collection.main_part(part)

    def holds(bloom) -> bool:
        return collection.contains(part, bloom.id) or any(
            collection.part_of(by_id[i.source]) is main for i in bloom.items if i.source in by_id)

    out = []
    for bloom in shows:
        if bloom.linked_to in ids:
            continue  # a twin: its bloom's row covers it
        out.append((bloom.id, bloom.name, any(holds(b) for b in collection.linked_with(bloom.id))))
    return out


class BloomsPickDialog(CardDialog):
    """Switch on the blooms; picked() is the ids switched on that don't show the sprig yet."""

    def __init__(self, name: str, rows: list[tuple[str, str, bool]], parent=None):
        super().__init__(tr("Add “{name}” to Blooms", name=name), parent, width=440)
        self.boxes: list[tuple[str, QWidget]] = []  # (bloom id, its switch)
        inner = QWidget()
        inner.setObjectName("bloomTicks")
        inner.setStyleSheet("#bloomTicks { background: transparent; }")
        lines = QVBoxLayout(inner)
        lines.setContentsMargins(0, 0, 0, 0)
        lines.setSpacing(10)
        from sprigcast.app.live_stage import Switch

        # (Petal B5 25) a switch for each bloom at the row's right, as every other on/off; not a tick box
        for bloom_id, bloom_name, already in rows:
            line = QHBoxLayout()
            line.setSpacing(10)
            name = QLabel(bloom_name)
            name.setTextFormat(Qt.TextFormat.PlainText)
            name.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 600; background: transparent;")
            line.addWidget(name)
            box = Switch()
            box.setCursor(Qt.CursorShape.PointingHandCursor)
            box.setAccessibleName(bloom_name)
            if already:
                box.setChecked(True)
                box.setEnabled(False)
                box.setToolTip(tr("Already in it"))
                note = QLabel(tr("already in it"))
                note.setStyleSheet(f"color: {theme.MUTED}; background: transparent; font-size: 13px;")
                line.addWidget(note)
            line.addStretch(1)
            line.addWidget(box)
            lines.addLayout(line)
            if not already:
                box.toggled.connect(self._count)
                self.boxes.append((bloom_id, box))
        if not rows:
            empty = QLabel(tr("No blooms yet. Make one with + beside Blooms."))
            empty.setStyleSheet(f"color: {theme.MUTED}; background: transparent;")
            lines.addWidget(empty)
        if len(rows) > SHOWN_ROWS:
            from sprigcast.app.chat_bot_window import _scroller

            area = _scroller(inner)
            area.setMinimumHeight(SHOWN_ROWS * 30)
            self.body.addWidget(area, 1)
        else:
            self.body.addWidget(inner)
        hint = QLabel(tr("Added where it fits each canvas. One sprig: change it once, every bloom shows it."))
        hint.setWordWrap(True)
        hint.setStyleSheet(f"color: {theme.LABEL}; background: transparent; font-size: 13px;")
        self.body.addWidget(hint)
        self.ok = self.add_buttons(tr("Add"))
        self._count()

    def picked(self) -> list[str]:
        return [bloom_id for bloom_id, box in self.boxes if box.isChecked()]

    def _count(self) -> None:
        n = len(self.picked())
        self.ok.setText(tr("Add to 1 Bloom") if n == 1 else tr("Add to {n} Blooms", n=n) if n else tr("Add"))
        self.ok.setEnabled(n > 0)
