"""Tools → Seeds: small scripts that tend your stream (scripting/host.py runs them in a helper of their own).

Each Seed is a row with its switch: Growing while it runs, Resting when off, Wilted when a mistake stopped it (the
reason under its name). The picked Seed's settings sit in their own card, drawn from what the Seed declares, and
saved as they change. Notes shows what the Seeds did lately.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDoubleSpinBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from sprigcast.app import icons, pop_look, theme
from sprigcast.app.menu_look import V1Menu
from sprigcast.app.card import PRIMARY_PILL, CardDialog, combo, field_label
from sprigcast.app.empty import sloth_art
from sprigcast.app.live_stage import Switch
from sprigcast.scripting.host import Entry, ScriptHost, title_from
from sprigcast.core import lang
from sprigcast.core.lang import tr, tt

EXAMPLES = Path(__file__).parent.parent / "scripting" / "examples"
STATES = {"growing": "Growing", "resting": "Resting", "wilted": "Wilted"}
NOTES_SHOWN = 6
LABEL_WIDTH = 130
NEW_SEED = '''"""My Seed: says hello when you go live."""
import seed

seed.text("words", "Words", "Hello")


@seed.on("stream.changed")
def stream_changed(data):
    if data.get("on"):
        seed.note(seed.get("words"))
'''


def free_name(folder: Path, stem: str) -> Path:
    """bloom_rotator.py, or bloom_rotator_2.py when that is taken."""
    path, n = folder / f"{stem}.py", 2
    while path.exists():
        path, n = folder / f"{stem}_{n}.py", n + 1
    return path


def note_line(note: tuple[float, str, str]) -> str:
    at = lang.clock(note[0])
    return f"{at}  {note[1]}  {note[2]}"


class SeedRow(QFrame):
    def __init__(self, entry: Entry, picked: bool, on_pick, on_switch):
        super().__init__()
        self.entry, self._on_pick = entry, on_pick
        self.setObjectName("seedRow")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setStyleSheet(
            # (0.8 flat, Petal set 15-b) a lined row edge to edge, the picked one a flat band
            f"#seedRow {{ background: {theme.SELECT_BG if picked else 'transparent'}; border: none;"
            f" border-bottom: 1px solid {theme.PANE_LINE}; border-radius: 0px; }}"
            f"#seedRow:hover {{ background: {theme.SELECT_BG if picked else theme.RAISED}; }}")
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        row = QHBoxLayout(self)
        row.setContentsMargins(20, 10, 20, 10)
        row.setSpacing(12)
        growing, wilted = entry.state == "growing", entry.state == "wilted"
        leaf = QLabel()
        leaf.setPixmap(icons.pixmap("leaf", theme.ACCENT if growing else theme.LABEL, 18))
        row.addWidget(leaf)
        words = QVBoxLayout()
        words.setSpacing(1)
        name = QLabel(tr(entry.title))
        name.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 700; font-size: 14px;")
        about = entry.error if wilted else entry.about[:1].upper() + entry.about[1:]
        note = QLabel(tr(about))
        note.setWordWrap(True)
        note.setStyleSheet(f"color: {theme.LABEL}; font-size: 13px; font-weight: 600;")
        if not about:  # (only hidden here: shown before it's placed, Windows flashed it as a window, Dew build 15)
            note.hide()
        words.addWidget(name)
        words.addWidget(note)
        row.addLayout(words, 1)
        state = QLabel(tr(STATES[entry.state]))
        # (V1 pass, 2026-12-03) Resting reads too, in the label colour, never the faded grey
        state.setStyleSheet(f"color: {theme.BAD if wilted else theme.ACCENT if growing else theme.LABEL};"
                            " font-size: 13px; font-weight: 800;")
        row.addWidget(state)
        self.switch = Switch()
        self.switch.setChecked(entry.on and not wilted)
        self.switch.setAccessibleName(tr("{title} on", title=entry.title))
        self.switch.toggled.connect(lambda on: on_switch(entry.id, on))
        row.addWidget(self.switch)
        for label in (leaf, name, note, state):
            label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            label.setStyleSheet(label.styleSheet() + " background: transparent;")

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._on_pick(self.entry.id)
        super().mouseReleaseEvent(event)


class SeedsWindow(CardDialog):
    def __init__(self, host: ScriptHost, collection, parent: QWidget | None = None):
        super().__init__("Seeds", parent, width=640)
        self.host, self.collection = host, collection
        self.picked: str | None = None
        self.rows: dict[str, SeedRow] = {}
        self._fields_for: tuple | None = None
        top = QHBoxLayout()
        top.setSpacing(14)
        art = QLabel()
        art.setPixmap(sloth_art().scaledToHeight(64, Qt.TransformationMode.SmoothTransformation))
        art.setStyleSheet("background: transparent;")
        words = QVBoxLayout()
        words.setSpacing(2)
        self.body.removeWidget(self.heading)
        about = QLabel(tr("Small scripts that tend your stream for you."))
        about.setStyleSheet(f"color: {theme.LABEL}; background: transparent;")
        words.addWidget(self.heading)
        words.addWidget(about)
        top.addWidget(art)
        top.addLayout(words, 1)
        self.body.addLayout(top)

        box = self.section(tt("Your Seeds"), 8)
        self.list_box = QVBoxLayout()
        self.list_box.setSpacing(0)
        box.addLayout(self.list_box)
        self.none = QLabel(tr("Nothing planted yet. Plant one to start."))
        self.none.setStyleSheet(f"color: {theme.LABEL}; background: transparent; padding: 10px 20px;")
        box.addWidget(self.none)
        tools = QHBoxLayout()
        tools.setSpacing(8)
        self.plant = QPushButton(tt("+ Plant"))
        self.plant.clicked.connect(self._plant_menu)
        self.reload = QPushButton(tt("Reload"))
        self.reload.setToolTip(tr("Read the Seeds again after you changed a file"))
        self.reload.clicked.connect(self.host.reload)
        self.folder = QPushButton(tt("Open Folder"))
        self.folder.clicked.connect(self._open_folder)
        for button in (self.plant, self.reload, self.folder):  # (V1 pass) Plant adds, so it's the green one
            # (0.8 flat) the list's own small buttons (32 px), raised; Plant adds, so it's green
            button.setStyleSheet(theme.button_style(15, "6px 16px") + "QPushButton { font-weight: 800; }"
                                 + (theme.SAVE_COLORS if button is self.plant else ""))
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            tools.addWidget(button)
        tools.addStretch(1)
        tools.setContentsMargins(20, 12, 20, 14)
        box.addLayout(tools)

        self.fields_card, self.fields_box = self._hidden_section()
        self.notes_card, notes_box = self._hidden_section("Notes")
        self.notes = QLabel("")
        self.notes.setWordWrap(True)
        self.notes.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.notes.setStyleSheet(f"color: {theme.TEXT}; font-size: 13px; font-weight: 600; background: transparent;"
                                 " border: none; padding: 0px;")  # (0.8 flat) plain lines on the pane
        notes_box.addWidget(self.notes)
        row = QHBoxLayout()
        row.addStretch(1)
        done = QPushButton(tt("Done"))
        done.setStyleSheet(PRIMARY_PILL + theme.CANCEL_COLORS)
        done.setCursor(Qt.CursorShape.PointingHandCursor)
        done.setDefault(True)
        done.setProperty("enterPresses", True)  # (card.EnterRule: Enter presses it)
        done.clicked.connect(self.accept)
        row.addWidget(done)
        self.body.addLayout(row)
        host.changed.connect(self.fill)
        host.noted.connect(self._show_notes)
        self.fill()
        self._show_notes()

    def _hidden_section(self, title: str = "") -> tuple[QFrame, QVBoxLayout]:
        from sprigcast.app.card import section

        frame, box = section(tr(title), 10)
        self.body.addWidget(frame)
        frame.hide()
        return frame, box

    # The list ------------------------------------------------------------------------------------------

    def fill(self) -> None:
        entries = self.host.listed()
        if self.picked not in self.host.entries:
            self.picked = entries[0].id if entries else None
        while self.list_box.count():
            old = self.list_box.takeAt(0).widget()
            if old is not None:
                old.hide()
                old.deleteLater()
        self.rows = {}
        for entry in entries:
            row = self.rows[entry.id] = SeedRow(entry, entry.id == self.picked, self._pick, self.host.set_on)
            self.list_box.addWidget(row)
        self.none.setVisible(not entries)
        self.reload.setEnabled(bool(entries))
        self._fill_fields()

    def _pick(self, sid: str) -> None:
        if sid != self.picked:
            self.picked = sid
            self.fill()

    # The picked Seed's settings -------------------------------------------------------------------------

    def _fill_fields(self) -> None:
        entry = self.host.entries.get(self.picked or "")
        fields = entry.fields if entry is not None else []
        shape = (entry.id, repr(fields)) if entry is not None else None
        if shape == self._fields_for:
            return  # the same fields: left alone, so a value being typed isn't replaced under the hand
        self._fields_for = shape
        _empty(self.fields_box)
        self.fields_card.setVisible(bool(fields))
        if entry is None or not fields:
            return
        from sprigcast.app.card import section_title

        title = section_title(entry.title)
        self.fields_box.addWidget(title)
        if hasattr(self.fields_card, "flat_title"):  # (0.8 flat) the seed's name on the tinted bar
            self.fields_card.flat_title = title
            self.fields_box.addSpacing(max(0, 20 - self.fields_box.spacing()))
        for f in fields:
            row = QHBoxLayout()
            row.setSpacing(12)
            label = field_label(str(f.get("label") or f["key"]))
            label.setFixedWidth(LABEL_WIDTH)
            row.addWidget(label)
            widget = self._field(tr(entry), f)
            snug = isinstance(widget, (Switch, QDoubleSpinBox))
            row.addWidget(widget, 0 if snug else 1)
            if isinstance(widget, QDoubleSpinBox) and f.get("unit"):
                from sprigcast.app.card import unit_after

                row.addWidget(unit_after(str(f["unit"])))  # (Petal B5 21) beside the box, not in it
            if snug:
                row.addStretch(1)
            holder = QWidget()
            holder.setStyleSheet("background: transparent;")
            holder.setLayout(row)
            row.setContentsMargins(0, 0, 0, 0)
            self.fields_box.addWidget(holder)

    def _bloom_names(self) -> list[str]:
        seen: list[str] = []
        for scene in self.collection.scenes:
            if scene.kind == "show" and scene.name not in seen:
                seen.append(scene.name)
        return sorted(seen, key=str.lower)

    def _leaf_names(self, kind: str | None) -> list[str]:
        return sorted((s.name for s in self.collection.sources if kind is None or s.kind == kind), key=str.lower)

    def _field(self, entry: Entry, f: dict[str, Any]) -> QWidget:
        key, kind = f["key"], f.get("kind")
        value = entry.values.get(key, f.get("default"))

        def save(new: Any) -> None:
            self.host.set_values(entry.id, {key: new})

        if kind == "number":
            from sprigcast.app.web_page_dialog import SPIN_STYLE

            box = QDoubleSpinBox()
            whole = all(float(f.get(k, 0) or 0).is_integer() for k in ("default", "low", "high"))
            box.setDecimals(0 if whole else 2)
            box.setRange(float(f.get("low", 0) or 0), float(f.get("high", 999999) or 999999))
            try:
                box.setValue(float(value))
            except (TypeError, ValueError):
                pass
            box.setStyleSheet(SPIN_STYLE)
            box.setMinimumHeight(34)
            box.setAlignment(Qt.AlignmentFlag.AlignCenter)
            from sprigcast.app.card import snug_number

            digits = len(box.textFromValue(box.maximum())) if box.maximum() < 1e4 else 4
            snug_number(box, "9" * digits + box.suffix())  # (Petal) snug to its number, centred
            box.setProperty("snug", True)  # (fit_texts: Qt's hint for a spin box overshoots)
            box.valueChanged.connect(lambda v: save(int(v) if whole else v))
            return box
        if kind == "toggle":
            switch = Switch()
            switch.setChecked(bool(value))
            switch.setAccessibleName(str(f.get("label") or key))
            switch.toggled.connect(save)
            return switch
        if kind in ("choice", "bloom", "leaf"):
            box = combo()
            if kind == "choice":
                options = [str(o) for o in f.get("options") or []]
            else:
                options = self._bloom_names() if kind == "bloom" else self._leaf_names(f.get("leaf_kind"))
                box.addItem(tr("Pick one"), "")
            for option in options:
                box.addItem(tr(option), option)
            if value and value not in options:
                box.addItem(str(value), value)  # what was picked is gone or renamed: still shown, not dropped
            box.setCurrentIndex(max(0, box.findData(value)))
            box.currentIndexChanged.connect(lambda _i: save(box.currentData()))
            return box
        if kind == "blooms":
            button = QPushButton()
            button.setStyleSheet(theme.button_style(17, "8px 14px") + "QPushButton { text-align: left; }")
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            picked = [str(v) for v in value] if isinstance(value, list) else []

            def show() -> None:
                text = ", ".join(picked) if picked else "Pick blooms"
                button.setText(button.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, 380))
                button.setToolTip((tr(text) if picked else ""))

            def choose() -> None:
                menu = V1Menu("", button)
                menu.setProperty("menuPlain", True)  # a list of names: no job tiles
                for name in self._bloom_names():
                    action = menu.addAction(name)
                    action.setCheckable(True)
                    action.setChecked(name in picked)
                chosen = menu.exec(button.mapToGlobal(button.rect().bottomLeft()))
                if chosen is not None:
                    if chosen.text() in picked:
                        picked.remove(chosen.text())
                    else:
                        picked.append(chosen.text())  # in the order picked: that is the order they take turns
                    show()
                    save(list(picked))

            show()
            button.clicked.connect(choose)
            return button
        edit = self.line_edit()
        edit.setText("" if value is None else str(value))
        edit.editingFinished.connect(lambda: save(edit.text()))
        return edit

    # Notes ---------------------------------------------------------------------------------------------

    def _show_notes(self, _note=None) -> None:
        lines = [note_line(n) for n in list(self.host.notes)[-NOTES_SHOWN:]]
        self.notes.setText("\n".join(reversed(lines)))
        self.notes_card.setVisible(bool(lines))

    # Planting ------------------------------------------------------------------------------------------

    def _plant_menu(self) -> None:
        menu = V1Menu("", self)
        for path in sorted(EXAMPLES.glob("*.py")):
            menu.addAction(title_from(path.stem)).triggered.connect(lambda _=False, p=path: self.plant_file(p))
        menu.addSeparator()
        menu.addAction(tt("New Seed")).triggered.connect(lambda: self.plant_text("my_seed", NEW_SEED))
        menu.addAction(tt("From a File…")).triggered.connect(self._plant_from_file)
        menu.exec(self.plant.mapToGlobal(self.plant.rect().bottomLeft()))

    def plant_file(self, source: Path) -> Path | None:
        try:
            return self.plant_text(source.stem, source.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError):
            return None

    def plant_text(self, stem: str, text: str) -> Path | None:
        """Put a Seed in the folder (off: you switch it on once its settings are right) and pick it."""
        try:
            self.host.folder.mkdir(parents=True, exist_ok=True)
            path = free_name(self.host.folder, stem)
            path.write_text(text, encoding="utf-8")
        except OSError:
            return None
        self.picked = path.stem
        self.host.refresh()
        return path

    def _plant_from_file(self) -> None:
        chosen, _ = QFileDialog.getOpenFileName(self, tr("Choose a Seed"), "", tr("Seeds (*.py)"))
        if chosen:
            self.plant_file(Path(chosen))

    def _open_folder(self) -> None:
        from sprigcast.app.open_folder import open_folder

        self.host.folder.mkdir(parents=True, exist_ok=True)
        open_folder(self.host.folder)


def _empty(box: QVBoxLayout) -> None:
    while box.count():
        item = box.takeAt(0)
        widget = item.widget()
        if widget is not None:
            widget.hide()
            widget.deleteLater()


__all__ = ["SeedsWindow", "free_name", "note_line"]
