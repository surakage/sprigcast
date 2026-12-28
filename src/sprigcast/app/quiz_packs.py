"""Canopy Quiz's own packs, edited in its settings pop-up (plan step 6): the streamer's packs as cards; a pack opens to
its categories as cards; a category opens to its 5 clues, top row to bottom, each with its answer, the other answers it
accepts and a Golden Acorn mark. Packs come in and go out as spreadsheet files (CSV) that Excel or Google Sheets open.

The setting stays CSV text (canopy_quiz.PACK_COLUMNS), so what the pop-up saves is the same file a streamer exports.
The card pieces are the shared ones (app/list_cards.py), so it looks like every other list of cards.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from sprigcast import canopy_quiz as cq
from sprigcast.app import icons, theme
from sprigcast.app.card import FIELD_STYLE
from sprigcast.app.list_cards import ACROSS, LIST_CARD_H, Card, ListCard, _rule
from sprigcast.core.lang import tr, tt

FIELD_W = 300
CLUE_W = 380
CSV_FILES = "CSV (*.csv)"


def _slots(category: cq.PackCategory) -> list[dict]:
    """A category's 5 clues as plain boxes' words (an empty one for each clue not written yet)."""
    out = [{"text": c.text, "answer": c.answer, "also": "; ".join(c.also), "acorn": n in category.marks}
           for n, c in enumerate(category.clues[:cq.ROWS])]
    return out + [{"text": "", "answer": "", "also": "", "acorn": False} for _ in range(cq.ROWS - len(out))]


def to_model(packs: list[cq.Pack]) -> list[dict]:
    return [{"name": p.name, "cats": [{"name": c.name, "slots": _slots(c)} for c in p.categories]} for p in packs]


def to_packs(model: list[dict]) -> list[cq.Pack]:
    """The boxes' words as packs: a clue needs its words and its answer; one still missing either is left out."""
    packs = []
    for pack in model:
        cats = []
        for cat in pack["cats"]:
            out = cq.PackCategory(cat["name"])
            for slot in cat["slots"]:
                if slot["text"].strip() and slot["answer"].strip():
                    if slot["acorn"]:
                        out.marks.add(len(out.clues))
                    also = tuple(a for a in slot["also"].replace(",", ";").split(";") if a.strip())
                    out.clues.append(cq.pack_clue(pack["name"], out.name, len(out.clues), slot["text"], slot["answer"],
                                                  also))
            cats.append(out)
        packs.append(cq.Pack(pack["name"], cats))
    return packs


def _count(n: int, many: str, one: str) -> str:
    return tr(one) if n == 1 else tr(many).replace("{n}", str(n))


def _clean(words: str) -> str:
    return " ".join(words.replace("\n", " ").split())[:cq.NAME_MOST]


def _field(text: str, most: int, name: str, width: int = FIELD_W) -> QLineEdit:
    box = QLineEdit(text)
    box.setMaxLength(most)
    box.setStyleSheet(FIELD_STYLE)
    box.setFixedWidth(width)
    box.setAccessibleName(name)
    return box


def _row(name: str, control: QWidget) -> QWidget:
    from sprigcast.app.settings_parts import SetRow

    row = SetRow(name, control)
    row.setMinimumHeight(48)
    return row


def _small(words: str) -> QPushButton:
    button = QPushButton(tt(words))
    button.setStyleSheet(theme.button_style(14, "5px 14px"))
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setAutoDefault(False)
    return button


class ClueCard(QFrame):
    """One clue: its value and Golden Acorn mark on a bar, then its words, its answer and the other answers."""

    edited = Signal()

    def __init__(self, row: int, slot: dict):
        super().__init__()
        self.slot = slot
        self.setObjectName("clueCard")
        self.setStyleSheet(f"#clueCard {{ background: {theme.PANE_FILL}; border: 1px solid {theme.PANE_LINE};"
                           " border-radius: 12px; }")
        box = QVBoxLayout(self)
        box.setContentsMargins(14, 4, 14, 4)
        box.setSpacing(0)
        bar = QHBoxLayout()
        bar.setContentsMargins(0, 6, 0, 6)
        value = QLabel(tr("Clue {n}").replace("{n}", str(row + 1)) + f"  ·  {cq.VALUES[1][row]}")
        value.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 800; font-size: 14px; background: transparent;"
                            " border: none;")
        bar.addWidget(value, 1)
        self.acorn = QCheckBox(tt("Golden Acorn"))
        self.acorn.setChecked(bool(slot["acorn"]))
        self.acorn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.acorn.setStyleSheet(f"QCheckBox {{ color: {theme.LABEL}; font-weight: 700; background: transparent; }}")
        self.acorn.setVisible(row > 0)  # never on the top row, as on the board
        self.acorn.toggled.connect(self._acorn)
        bar.addWidget(self.acorn)
        box.addLayout(bar)
        self.fields = {}
        for key, name, most in (("text", "Clue", cq.CLUE_MOST), ("answer", "Answer", cq.ANSWER_MOST),
                                ("also", "Also Accepted", 200)):
            box.addWidget(_rule())
            field = _field(slot[key], most, tr(name), CLUE_W if key == "text" else FIELD_W)
            field.setCursorPosition(0)  # a long clue shows from its start
            field.textEdited.connect(lambda words, k=key: self._typed(k, words))
            self.fields[key] = field
            box.addWidget(_row(name, field))

    def _typed(self, key: str, words: str) -> None:
        self.slot[key] = words
        self.edited.emit()

    def _acorn(self, on: bool) -> None:
        self.slot["acorn"] = bool(on)
        self.edited.emit()


class PackCards(QWidget):
    """The setting's editor. It holds the setting's text like a text box does (text, setText, textChanged)."""

    textChanged = Signal(str)  # noqa: N815 (Qt's name, so the form treats it like a text box)
    own_row = True

    def __init__(self, text: str):
        super().__init__()
        self.model = to_model(cq.read_packs(text) if str(text or "").strip() else [])
        self._text = self._written()
        self.pack: dict | None = None
        self.cat: dict | None = None
        self.setStyleSheet("background: transparent;")
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(0)

        # Packs, or a pack's categories: cards
        from sprigcast.app.event_list import BACK_ICON

        top = QHBoxLayout()
        top.setContentsMargins(0, 2, 0, 6)
        self.back_link = QPushButton()
        self.back_link.setObjectName("eventBack")
        self.back_link.setCursor(Qt.CursorShape.PointingHandCursor)
        self.back_link.setAutoDefault(False)
        self.back_link.setStyleSheet(
            f"#eventBack {{ background: transparent; border: none; padding: 3px 0px 0px 0px; text-align: left;"
            f" color: {theme.TEXT_BRIGHT}; font-weight: 800; font-size: 14px; }}"
            f"#eventBack:hover {{ color: {theme.ACCENT}; }}")
        self.back_link.setFixedHeight(28)
        self.back_link.setIcon(icons.icon("chevron-left", theme.TEXT_BRIGHT, BACK_ICON))
        self.back_link.setIconSize(QSize(BACK_ICON, BACK_ICON))
        self.back_link.clicked.connect(self.back)
        top.addWidget(self.back_link, 1)
        top.addStretch(1)
        self.import_button = _small("Import CSV")
        self.import_button.clicked.connect(self._ask_import)
        top.addWidget(self.import_button)
        self.export_button = _small("Export CSV")
        self.export_button.clicked.connect(self._ask_export)
        top.addWidget(self.export_button)
        self.top = QWidget()
        self.top.setLayout(top)
        box.addWidget(self.top)
        self.top_rule = _rule()
        box.addWidget(self.top_rule)
        self.name = _field("", cq.NAME_MOST, tr("Name"))
        self.name.textEdited.connect(self._renamed)
        self.name_row = _row("Name", self.name)
        box.addWidget(self.name_row)
        self.name_rule = _rule()
        box.addWidget(self.name_rule)
        self.note = QLabel()
        self.note.setWordWrap(True)
        self.note.setStyleSheet(f"color: {theme.LABEL}; font-weight: 700; padding: 6px 0px; background: transparent;")
        self.note.hide()
        box.addWidget(self.note)
        self.cards_page = QWidget()
        self.grid = QGridLayout(self.cards_page)
        self.grid.setContentsMargins(0, 8, 0, 8)
        self.grid.setSpacing(10)
        for col in range(ACROSS):
            self.grid.setColumnStretch(col, 1)
        self.cards: list[QWidget] = []
        box.addWidget(self.cards_page)

        # A category's clues
        self.clues_page = QWidget()
        self.clue_box = QVBoxLayout(self.clues_page)
        self.clue_box.setContentsMargins(0, 8, 0, 8)
        self.clue_box.setSpacing(10)
        self.clue_cards: list[ClueCard] = []
        box.addWidget(self.clues_page)

        self.delete_button = QPushButton()
        self.delete_button.setStyleSheet(theme.REMOVE_PILL)
        self.delete_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.delete_button.setAutoDefault(False)
        self.delete_button.clicked.connect(self.delete)
        self.delete_button.hide()
        self._show()

    # The setting's text ----------------------------------------------------------------------------------------

    def _written(self) -> str:
        packs = to_packs(self.model)
        return cq.write_packs(packs) if any(c.clues for p in packs for c in p.categories) else ""

    def text(self) -> str:
        return self._text

    def setText(self, text: str) -> None:  # noqa: N802
        if text != self._text:
            self.model = to_model(cq.read_packs(text) if str(text or "").strip() else [])
            self.pack = self.cat = None
            self._changed()
            self._show()

    def _changed(self) -> None:
        text = self._written()
        if text != self._text:
            self._text = text
            self.textChanged.emit(text)

    def packs(self) -> list[dict]:
        return self.model

    # The pages -------------------------------------------------------------------------------------------------

    def _show(self) -> None:
        on_pack, on_cat = self.pack is not None, self.cat is not None
        self.back_link.setVisible(on_pack)
        self.back_link.setText(self.pack["name"] if on_cat else tr("All Packs") if on_pack else "")
        self.import_button.setVisible(not on_pack)
        self.export_button.setVisible(on_pack and not on_cat)
        self.export_button.setEnabled(on_pack and bool(to_packs([self.pack])[0].categories))
        self.top_rule.setVisible(on_pack)
        for part in (self.name_row, self.name_rule):
            part.setVisible(on_pack)
        if on_pack:
            self.name.setText((self.cat or self.pack)["name"])
        self.cards_page.setVisible(not on_cat)
        self.clues_page.setVisible(on_cat)
        if on_cat:
            self._deal_clues()
        else:
            self._deal_cards()
        self.delete_button.setText(tt("Delete Category") if on_cat else tt("Delete Pack"))
        self.foot()
        self._refit()

    def _deal_cards(self) -> None:
        for card in self.cards:
            self.grid.removeWidget(card)
            card.hide()
            card.deleteLater()
        self.cards = []
        if self.pack is None:
            for pack in self.model:
                card = ListCard("pack:layers", pack["name"], _count(len(pack["cats"]), "{n} categories", "1 category"))
                card.clicked.connect(lambda p=pack: self.open_pack(p))
                card.asked.connect(lambda where, p=pack: self._menu(p, where))
                self.cards.append(card)
            add, more = tt("New Pack"), len(self.model) < cq.MOST_PACKS
        else:
            for cat in self.pack["cats"]:
                done = sum(1 for s in cat["slots"] if s["text"].strip() and s["answer"].strip())
                card = ListCard("pack:quiz", cat["name"], tr("{n} of 5 clues").replace("{n}", str(done)))
                card.clicked.connect(lambda c=cat: self.open_category(c))
                self.cards.append(card)
            add, more = tt("New Category"), len(self.pack["cats"]) < cq.MOST_PACK_CATEGORIES
        if more:
            empty = Card("", add, empty=True, tall=LIST_CARD_H)
            empty.clicked.connect(self.add)
            self.cards.append(empty)
        for n, card in enumerate(self.cards):
            self.grid.addWidget(card, *divmod(n, ACROSS))

    def _deal_clues(self) -> None:
        for card in self.clue_cards:
            self.clue_box.removeWidget(card)
            card.hide()
            card.deleteLater()
        self.clue_cards = []
        for row, slot in enumerate(self.cat["slots"]):
            card = ClueCard(row, slot)
            card.edited.connect(self._changed)
            self.clue_cards.append(card)
            self.clue_box.addWidget(card)

    def _menu(self, pack: dict, where) -> None:
        menu = QMenu(self)
        menu.addAction(tt("Export CSV"), lambda: self._ask_export(pack))
        menu.addAction(tt("Delete"), lambda: self.delete(pack))
        menu.exec(where)

    def _free(self, wanted: str, taken: list[dict]) -> str:
        names = {t["name"].lower() for t in taken}
        name, n = wanted, 2
        while name.lower() in names:
            name, n = f"{wanted[:cq.NAME_MOST - 3]} {n}", n + 1
        return name

    def add(self) -> None:
        if self.pack is None:
            pack = {"name": self._free(tr("New Pack"), self.model), "cats": []}
            self.model.append(pack)
            self.open_pack(pack)
        else:
            cat = {"name": self._free(tr("New Category"), self.pack["cats"]),
                   "slots": [{"text": "", "answer": "", "also": "", "acorn": False} for _ in range(cq.ROWS)]}
            self.pack["cats"].append(cat)
            self.open_category(cat)
        self.name.setFocus()
        self.name.selectAll()

    def open_pack(self, pack: dict) -> None:
        self.pack, self.cat = pack, None
        self.note.hide()
        self._show()

    def open_category(self, cat: dict) -> None:
        self.cat = cat
        self._show()

    def back(self) -> None:
        if self.cat is not None:
            self.cat = None
        else:
            self.pack = None
        self._changed()
        self._show()

    def delete(self, pack: dict | bool | None = None) -> None:
        if isinstance(pack, dict):
            self.model.remove(pack)
            if self.pack is pack:
                self.pack = self.cat = None
        elif self.cat is not None and self.pack is not None:
            self.pack["cats"].remove(self.cat)
            self.cat = None
        elif self.pack is not None:
            self.model.remove(self.pack)
            self.pack = None
        self._changed()
        self._show()

    def _renamed(self, words: str) -> None:
        name = _clean(words).replace("|", " ")
        holder = self.cat if self.cat is not None else self.pack
        if holder is None or not name:
            return
        others = self.pack["cats"] if self.cat is not None else self.model
        if name.lower() in {o["name"].lower() for o in others if o is not holder}:
            return
        holder["name"] = name
        self._changed()

    # Files -----------------------------------------------------------------------------------------------------

    def _ask_import(self) -> None:
        file = QFileDialog.getOpenFileName(self, tt("Import CSV"), "", CSV_FILES)[0]
        if file:
            self.import_file(file)

    def import_file(self, file: str) -> int:
        """A CSV file's packs added (one named like a pack already here takes its place). Gives how many came in."""
        try:
            text = Path(file).read_text(encoding="utf-8-sig", errors="replace")
        except OSError:
            text = ""
        packs = cq.read_packs(text, Path(file).stem.replace("_", " "))
        if not packs:
            self.note.setText(tr("That file has no clues to read. It needs Category, Clue and Answer columns."))
            self.note.show()
            self._refit()
            return 0
        self.note.hide()
        have = to_packs(self.model)
        self.model = to_model(cq.merge_packs(have, packs))
        self._changed()
        self._show()
        return len(packs)

    def _ask_export(self, pack: dict | bool | None = None) -> None:
        pack = pack if isinstance(pack, dict) else self.pack
        if pack is None:
            return
        file = QFileDialog.getSaveFileName(self, tt("Export CSV"), f"{pack['name']}.csv", CSV_FILES)[0]
        if file:
            self.export_file(pack, file)

    def export_file(self, pack: dict, file: str) -> bool:
        try:
            Path(file).write_text(cq.write_packs(to_packs([pack])), encoding="utf-8-sig")
            return True
        except OSError:
            return False

    # The pop-up around it --------------------------------------------------------------------------------------

    def foot(self) -> None:
        """The pop-up's foot, left: its data buttons over the packs, a red Delete over an opened pack or category."""
        dialog = self.window()
        row = getattr(dialog, "button_row", None)
        editing = self.pack is not None
        if row is not None:
            if row.indexOf(self.delete_button) < 0:
                row.insertWidget(0, self.delete_button)
            for name in ("back_up_button", "restore_button", "clear_button"):
                button = getattr(dialog, name, None)
                if button is not None:
                    button.setVisible(not editing)
        self.delete_button.setVisible(editing and row is not None)

    def hideEvent(self, event) -> None:  # noqa: N802
        super().hideEvent(event)
        if self.pack is not None and not self.isVisibleTo(self.window()):  # another step: back on the packs
            self.pack = self.cat = None
            self._changed()
            self._show()

    def _refit(self) -> None:
        for part in (self.cards_page, self.clues_page, self):
            part.updateGeometry()
        dialog = self.window()
        if dialog is not self and hasattr(dialog, "step_page"):
            from sprigcast.app import plugin_steps

            QTimer.singleShot(0, dialog, lambda: plugin_steps._fit_height(dialog))
