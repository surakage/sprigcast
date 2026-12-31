"""The boxes a trigger, a step or a question opens in place (Petal's sprouts-page and sprouts-blocks): two columns of a
name and its box, made from the fields sprouts.WHENS and STEPS list. A box writes its row at once and tells the page
(ctx.changed()); one that changes which boxes there are asks for a new drawing (ctx.redraw()).

ctx is the page (sprout_rows.Page): garden, sprout, changed(), redraw(), main (SprigCast's own window) and window."""

from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

from PySide6.QtCore import QRectF, QSize, Qt, QUrl, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QIcon,
    QImage,
    QKeySequence,
    QPainter,
    QPen,
    QTextCharFormat,
    QTextImageFormat,
)
from PySide6.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QKeySequenceEdit,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from sprigcast import sprout_values, sprouts
from sprigcast.app import platform_logos, theme
from sprigcast.app import sprout_look as look
from sprigcast.app import sprout_words as words
from sprigcast.app.card import ElideCombo, keep_list_on_screen
from sprigcast.app.live_stage import Switch
from sprigcast.app.number_text import DecimalBox
from sprigcast.core.lang import tr, tt

BOX_W, NUMBER_W, ROOM, NAME_GAP = 150, 70, 46, 14
VIEWER_WHENS = ("reward", "command", "word", "money", "gift", "follow", "sub", "raid", "first", "share", "likes", "hype")
WITH_AMOUNT = ("reward", "money", "gift", "sub", "raid", "likes")
WITH_WORDS = ("reward", "command", "word", "money", "first", "sub")
WITH_WHAT = ("money", "gift", "sap", "sub", "program")


# One box each ----------------------------------------------------------------------------------------------------

PICK_LEAST, PICK_MOST, PICK_SIDES = 70, 290, 58


class _Pick(ElideCombo):
    """Asks for the width fit_pick gave it."""

    def sizeHint(self) -> QSize:
        return QSize(min(self.maximumWidth(), 9999), super().sizeHint().height())


def fit_pick(box: QComboBox) -> None:
    """As wide as its longest choice (user 12-29), so nothing is cut and nothing is empty; very long names end in "…"."""
    font = QFont(box.font())
    font.setPixelSize(13)
    font.setWeight(QFont.Weight.Bold)
    metrics = QFontMetrics(font)
    longest = max((metrics.horizontalAdvance(box.itemText(n)) for n in range(box.count())), default=0)
    box.setFixedWidth(max(PICK_LEAST, min(PICK_MOST, longest + PICK_SIDES)))


def may_shrink(box: QComboBox) -> None:
    """In a sentence of several lists: still its own size, but it gives way (with "…") before the card gets too wide."""
    box.setMinimumWidth(PICK_LEAST)
    box.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)


def pick_box(rows: list[tuple[Any, str]], value: Any, on: Callable[[Any], None], ask: str = "") -> QComboBox:
    """A list. ask: what to say when nothing (or something gone) is picked, never another one in its place."""
    box = _Pick()
    for data, label in rows:
        box.addItem(label, data)
    at = next((n for n, (data, _l) in enumerate(rows) if data == value), -1)
    if at < 0:
        box.insertItem(0, ask or tt("Pick One"), value)
        at = 0
    box.setCurrentIndex(at)
    fit_pick(box)
    box.setCursor(Qt.CursorShape.PointingHandCursor)
    keep_list_on_screen(box)
    box.activated.connect(lambda n: on(box.itemData(n)))
    return box


class _Number(DecimalBox):
    def plain(self, value: float) -> str:
        return words.number(value)  # (no ".00")


def number_box(value: float, least: float, most: float, on: Callable[[float], None], whole: bool = False,
               wide: int = NUMBER_W) -> QDoubleSpinBox:
    """A typed number and nothing else in it."""
    box = _Number()
    # (not NoButtons: with a sheet on its buttons, Qt then leaves the typed number no width. The sheet hides them.)
    box.setGroupSeparatorShown(False)
    box.setDecimals(0 if whole else 2)
    box.setRange(least, most)
    box.setValue(float(value or 0))
    box.setAlignment(Qt.AlignmentFlag.AlignCenter)
    box.setFixedWidth(wide)
    box.setKeyboardTracking(False)
    box.valueChanged.connect(lambda v: on(int(v) if v == int(v) else v))
    return box


def text_box(value: str, on: Callable[[str], None], hint: str = "", wide: int = BOX_W, most: int = 400) -> QLineEdit:
    box = QLineEdit(str(value))
    box.setObjectName("fieldBox")
    box.setPlaceholderText(tt(hint) if hint else "")
    box.setMaxLength(most)
    box.setFixedWidth(wide)
    box.textEdited.connect(on)
    return box


def switch_box(value: bool, on: Callable[[bool], None]) -> Switch:
    box = Switch()
    box.setChecked(bool(value))
    box.toggled.connect(on)
    return box


def _mine(options: list, picked: Any) -> list:
    """A pick of platforms: the ones shown now and the one picked; any other pick as it is."""
    from sprigcast.app import shown_places

    return shown_places.offered(options, picked, gone=shown_places.chat_hidden())


class _Platforms(QWidget):
    """A pill for each: a platform's logo, or a day's name."""

    def __init__(self, value: list[str], every: tuple, on: Callable[[list[str]], None]):
        super().__init__()
        self.setObjectName("sproutClear")
        line = QHBoxLayout(self)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(6)
        self.pills: dict[str, QPushButton] = {}
        for place in every:
            logo = platform_logos.has_logo(place)
            pill = QPushButton("" if logo else words.choice(place))
            pill.setCheckable(True)
            pill.setChecked(place in value)
            if logo:
                pill.setIcon(QIcon(platform_logos.tile(place, 18)))
                pill.setIconSize(QSize(18, 18))
                pill.setToolTip(words.choice(place))
            pill.setAccessibleName(words.choice(place))
            pill.setCursor(Qt.CursorShape.PointingHandCursor)
            pill.setAutoDefault(False)
            pill.setStyleSheet(theme.SMALL_PILL_STYLE + theme.pick_checked("QPushButton")
                               + "QPushButton { padding: 0px 10px; min-height: 26px; max-height: 26px; font-size: 12px; }")
            pill.toggled.connect(lambda _on: on([p for p, b in self.pills.items() if b.isChecked()]))
            line.addWidget(pill)
            self.pills[place] = pill
        from sprigcast.app import shown_places

        shown_places.show_mine(self.pills)  # (a day's pill always shows)


def color_button(value: str, on: Callable[[str], None], window: Callable[[], QWidget]) -> QPushButton:
    button = QPushButton()
    button.setFixedSize(BOX_W, 30)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setAutoDefault(False)

    def show(color: str) -> None:
        dark = QColor(color).lightness() < 140
        button.setText(color.upper())
        button.setStyleSheet(f"QPushButton {{ background: {color}; color: {'#ffffff' if dark else '#101010'}; font-weight: 800;"
                             f" border: 1px solid {theme.FIELD_EDGE}; border-radius: 10px; padding: 0px 10px; min-height: 28px; }}")

    def pick() -> None:
        from sprigcast.app.color_picker import pick_color

        got = pick_color(value if not button.text() else button.text().lower(), window(), alpha=False)
        if got.isValid():
            show(got.name())
            on(got.name())

    show(value if QColor(value).isValid() and value else "#ffffff")
    button.clicked.connect(pick)
    return button


class FileButton(QPushButton):
    """The file itself on a button; a press picks another, one at random from a folder, or something already in the
    garden. picked(field, value): "file" or the field of the garden's own."""

    picked = Signal(str, str)

    def __init__(self, kind: str, path: str, item: str = "", own: list[tuple[str, str]] | None = None, field: str = "item"):
        super().__init__()
        self.kind, self.path, self.own, self.field = kind, path, own or [], field
        name = words.file_name(path) or dict(self.own).get(item, "")
        shape = look.pill("Pick")
        self.setStyleSheet(shape.styleSheet())
        shape.deleteLater()
        self.setFixedHeight(30)
        self.setMaximumWidth(210)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAutoDefault(False)
        full = name or tt("Pick a File")
        self.setText(self.fontMetrics().elidedText(full, Qt.TextElideMode.ElideMiddle, 160))
        self.setToolTip(path or (full if self.text() != full else ""))
        self.clicked.connect(self._open)

    def _open(self) -> None:
        if self.kind in ("text", "program"):
            self.pick_file()
            return
        from sprigcast.app.menu_look import V1Menu, row_icon

        menu = V1Menu(parent=self)
        menu.setProperty("menuPlain", True)
        menu.addAction(row_icon("picture" if self.kind == "picture" else "film" if self.kind == "video" else "sound"),
                       tt("Pick a File")).triggered.connect(self.pick_file)
        menu.addAction(row_icon("folder"), tt("Random From a Folder")).triggered.connect(self.pick_folder)
        if self.own:
            menu.addSeparator()
            for item, name in self.own[:40]:
                menu.addAction(name).triggered.connect(lambda _c=False, i=item: self.picked.emit(self.field, i))
        menu.exec(self.mapToGlobal(self.rect().bottomLeft()))
        menu.deleteLater()

    def pick_file(self) -> None:
        from sprigcast import sprout_files

        types = "" if self.kind == "program" else "*.txt" if self.kind == "text" else \
            " ".join("*" + t for t in sprout_files.types_for(self.kind))
        start = str(Path(self.path).parent) if self.path else ""
        got, _ = QFileDialog.getOpenFileName(self.window(), tt("Pick a File"), start, f"{tt('Files')} ({types})" if types else "")
        if got:
            self.picked.emit("file", got)

    def pick_folder(self) -> None:
        got = QFileDialog.getExistingDirectory(self.window(), tt("Pick a Folder"), self.path)
        if got:
            self.picked.emit("file", got.rstrip("/") + "/")


# Words, with chips -----------------------------------------------------------------------------------------------

class WordsBox(QTextEdit):
    """Words with fill-ins in them: {user} shows as a Viewer chip. Typing {user} works too. said(words)."""

    said = Signal(str)

    def __init__(self, text: str, lines: int = 1, most: int = 400, hint: str = ""):
        super().__init__()
        self.setObjectName("wordsBox")
        self.most, self._setting = most, False
        self.setTabChangesFocus(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        if lines == 1:
            self.setLineWrapMode(QTextEdit.LineWrapMode.NoWrap)
            self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setFixedHeight(32 if lines == 1 else 14 + 22 * lines)
        self.document().setDocumentMargin(2)
        self.setPlaceholderText(tt(hint) if hint else "")
        self.setAccessibleName(tt(hint or "Words"))
        self.set_words(text)
        self.textChanged.connect(self._typed)

    def loadResource(self, kind, url: QUrl):
        name = url.toString()
        if name.startswith("chip:"):
            return self._chip(bytes.fromhex(name[5:]).decode())
        return super().loadResource(kind, url)

    def _chip(self, inside: str) -> QImage:
        ratio = self.devicePixelRatioF()
        font = QFont(self.font())
        font.setPixelSize(12)
        font.setWeight(QFont.Weight.ExtraBold)
        label = words.chip_label(inside)
        wide = QFontMetrics(font).horizontalAdvance(label) + 16
        image = QImage(round((wide + 2) * ratio), round(20 * ratio), QImage.Format.Format_ARGB32_Premultiplied)
        image.setDevicePixelRatio(ratio)
        image.fill(Qt.GlobalColor.transparent)
        p = QPainter(image)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor(theme.PANE_LINE), 1))
        p.setBrush(QColor(theme.RAISED))
        box = QRectF(1.5, 0.5, wide - 1, 19)
        p.drawRoundedRect(box, 6, 6)
        p.setPen(QColor(theme.TEXT_BRIGHT))
        p.setFont(font)
        p.drawText(box, Qt.AlignmentFlag.AlignCenter, label)
        p.end()
        return image

    def _put_chip(self, cursor, inside: str) -> None:
        chip = QTextImageFormat()
        chip.setName("chip:" + inside.encode().hex())  # (a link changes spaces and capitals)
        chip.setVerticalAlignment(QTextCharFormat.VerticalAlignment.AlignMiddle)
        cursor.insertImage(chip)

    def set_words(self, text: str) -> None:
        self._setting = True
        try:
            self.document().clear()
            cursor = self.textCursor()
            plain = QTextCharFormat()
            at = 0
            for found in words._FILL.finditer(text):
                if not words.chip_label(found[1]) or "|" in found[0]:
                    continue  # (one with a fallback stays as it was typed)
                cursor.insertText(text[at:found.start()], plain)
                self._put_chip(cursor, found[1])
                at = found.end()
            cursor.insertText(text[at:], plain)
        finally:
            self._setting = False

    def words(self) -> str:
        out = []
        block = self.document().begin()
        while block.isValid():
            parts = []
            walk = block.begin()
            while not walk.atEnd():
                piece = walk.fragment()
                shape = piece.charFormat()
                if shape.isImageFormat():
                    inside = bytes.fromhex(shape.toImageFormat().name()[5:]).decode()
                    parts.append(("{" + inside + "}") * len(piece.text()))
                else:
                    parts.append(piece.text())
                walk += 1
            out.append("".join(parts))
            block = block.next()
        return " ".join(out)[:self.most]

    def insert(self, inside: str) -> None:
        cursor = self.textCursor()
        self._put_chip(cursor, inside)
        cursor.insertText(" ", QTextCharFormat())
        self.setTextCursor(cursor)
        self.setFocus()

    def _typed(self) -> None:
        if not self._setting:
            self.said.emit(self.words())

    def focusOutEvent(self, event) -> None:
        super().focusOutEvent(event)
        now = self.words()
        if any(words.chip_label(m[1]) for m in words._FILL.finditer(self.toPlainText())):
            self.set_words(now)  # {user} typed by hand becomes its chip

    def keyPressEvent(self, event) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            event.accept()
            return
        super().keyPressEvent(event)

    def insertFromMimeData(self, source) -> None:
        self.textCursor().insertText(" ".join(source.text().split()), QTextCharFormat())


def fill_ins(ctx, inside: tuple[str, ...] = ()) -> list[tuple[str, str]]:
    """What this Sprout's triggers can give, with a sample. inside: the kinds of block the step is in."""
    kinds = {w["kind"] for w in ctx.sprout["when"]}
    asks = not kinds or bool(kinds & {"hotkey"})
    out = []
    if asks or kinds & set(VIEWER_WHENS):
        out.append(("user", "CozyFern"))
    if asks or kinds & set(WITH_WORDS):
        out.append(("message", "boom!"))
    if asks or kinds & set(WITH_AMOUNT):
        out.append(("amount", "500"))
    if kinds & set(WITH_WHAT):
        out.append(("what", "$5.00" if "money" in kinds else "Rose"))
    if asks or kinds & set(VIEWER_WHENS):
        out.append(("platform", "Twitch"))
    if "each" in inside:
        out.append(("value:item", ""))
    if "try" in inside:
        out.append(("value:problem", ""))
    if "signal" in kinds or any(s["kind"] == "wait_signal" for s in sprouts.every_step(ctx.sprout["do"])):
        out.append(("value:signal", ""))
    if any(s["kind"] == "link" for s in sprouts.every_step(ctx.sprout["do"])):
        out.append(("value:answer", ""))
    return out


def saps() -> list[tuple[str, str, str]]:
    """Every Sap's fields read so far: (what goes in {sap:...}, its name, what it says now)."""
    from sprigcast import chat_sap

    out = []
    for name, sap in chat_sap._saps().items():
        try:
            parsed, _at = chat_sap.read(sap["url"], sap, fetch=False)
            fields = chat_sap.flatten(parsed)
        except chat_sap.SapError:
            fields = {}
        rows = [(f"{name}.{path}" if path else name, now) for path, now in list(fields.items())[:20]] or [(name, "")]
        out += [(ref, words.chip_label("sap:" + ref), now) for ref, now in rows]
    return out


def insert_menu(ctx, parent: QWidget, on: Callable[[str], None], inside: tuple[str, ...] = ()):
    """Insert: Viewer, My Saps, My Values, each with what it says now."""
    from sprigcast.app.menu_look import NOTE, PLAIN, V1Menu

    menu = V1Menu(parent=parent)
    menu.setProperty(PLAIN, True)

    def row(to, label: str, note: str, what: str) -> None:
        action = to.addAction(label.replace("&", "&&"))
        if note:
            action.setProperty(NOTE, note if len(note) < 22 else note[:20] + "…")
        action.triggered.connect(lambda _c=False: on(what))

    given = fill_ins(ctx, inside)
    if given:
        menu.heading(tt("Viewer"))
        for what, sample in given:
            row(menu, words.chip_label(what), sample, what)
    mine = saps()
    if mine:
        menu.heading(tt("My Saps"))
        for ref, label, now in mine[:30]:
            row(menu, label, now, "sap:" + ref)
    kept = value_rows(ctx)
    if kept:
        menu.heading(tt("My Values"))
        for one in kept:
            name, now = one["name"], one["now"] or ""
            if one["kind"] == "list":
                many = sprout_values.items(now)
                sub = menu.addMenu(words.value_label(name).replace("&", "&&"))
                sub.setProperty(PLAIN, True)
                row(sub, tt("All of It"), "", "value:" + name)
                row(sub, tt("Count"), str(len(many)), f"value:{name} count")
                row(sub, tt("First"), many[0] if many else "", f"value:{name} first")
                row(sub, tt("Last"), many[-1] if many else "", f"value:{name} last")
                row(sub, tt("Random"), tt("Any One"), f"value:{name} random")
            else:
                note = tt("Each Viewer") if one["each"] else tt(now.title()) if one["kind"] == "yesno" else now
                row(menu, words.value_label(name), note, "value:" + name)
    if not menu.actions():
        menu.addAction(tt("Nothing to Insert Yet")).setEnabled(False)
    return menu


def value_rows(ctx) -> list[dict[str, Any]]:
    """My Values, and the ones this Sprout's own steps set."""
    rows = sprout_values.rows()
    seen = {r["name"] for r in rows}
    for step in sprouts.every_step(ctx.sprout["do"]):
        name = sprout_values.plain(step.get("name") or "") if step["kind"] in ("value", "get", "line") else ""
        if name and name not in seen:
            seen.add(name)
            rows.append({"name": name, "kind": "text", "start": "", "each": False, "lasts": "run", "now": "", "viewers": 0,
                         "own": True})
    return rows


class InsertLine(QWidget):
    """A one-line words box with its Insert at the end."""

    def __init__(self, ctx, text: str, on: Callable[[str], None], wide: int = BOX_W, hint: str = "", inside: tuple = ()):
        super().__init__()
        self.setObjectName("sproutClear")
        line = QHBoxLayout(self)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(4)
        self.box = WordsBox(text, 1, hint=hint)
        self.box.setFixedWidth(wide)
        self.box.setViewportMargins(0, 0, 20, 0)
        self.box.said.connect(on)
        button = self.button = look.arrow_button("chevron-down", "Insert")

        def open_menu() -> None:
            menu = insert_menu(ctx, self, self.box.insert, inside)
            menu.exec(button.mapToGlobal(button.rect().bottomLeft()))
            menu.deleteLater()
        button.clicked.connect(open_menu)
        line.addWidget(self.box)
        button.setParent(self.box)  # at the end, inside it
        button.move(wide - button.width() - 3, (self.box.height() - button.height()) // 2)


# Two columns of them ---------------------------------------------------------------------------------------------

class Boxes(QFrame):
    """Names with their boxes right beside them, as many across as fit (user 12-29, "too much empty space")."""

    MOST_ACROSS, GAP = 3, 26

    def __init__(self, left: int = 50, right: int = 14):
        super().__init__()
        self.setObjectName("sproutClear")
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(left, 2, right, 8)
        self.grid.setHorizontalSpacing(0)
        self.grid.setVerticalSpacing(0)
        self.parts: list[tuple[str, QWidget | None, QWidget]] = []  # ("pair" | "wide" | "whole", its name, its box)
        self._across = 0
        self.named: dict[str, QWidget] = {}

    def add(self, name: str, box: QWidget, unit: str = "", key: str = "", wide: bool = False) -> QWidget:
        cell = look.clear_widget()
        cell.setMinimumHeight(ROOM)
        line = QHBoxLayout(cell)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(8)
        line.addWidget(box)
        box.setAccessibleName(tt(name))
        if unit:
            after = QLabel(tr(unit))
            after.setObjectName("rowWords")
            line.addWidget(after)
        line.addStretch(1)
        label = QLabel(tt(name))
        label.setObjectName("fieldName")
        self.parts.append(("wide" if wide else "pair", label, cell))
        self.named[key or name] = box
        self._lay(self._across or 2)
        return box

    def whole(self, widget: QWidget) -> None:
        """Something the whole width."""
        self.parts.append(("whole", None, widget))
        self._lay(self._across or 2)

    def is_empty(self) -> bool:
        return not self.parts

    def _fits(self, across: int) -> bool:
        pairs = [(label, cell) for kind, label, cell in self.parts if kind == "pair"]
        wide = self.GAP * (across - 1)
        for col in range(across):
            mine = pairs[col::across]
            if mine:
                wide += max(self._name_w(label) for label, _c in mine) + max(cell.sizeHint().width() for _l, cell in mine)
        sides = self.grid.contentsMargins()
        return wide <= self.width() - sides.left() - sides.right()

    @staticmethod
    def _name_w(label: QWidget) -> int:
        label.ensurePolished()
        return label.sizeHint().width() + NAME_GAP

    def _lay(self, across: int) -> None:
        self._across = across
        while self.grid.count():
            self.grid.takeAt(0)
        for col in range(self.grid.columnCount()):
            self.grid.setColumnMinimumWidth(col, 0)
            self.grid.setColumnStretch(col, 0)
        end = across * 3  # name, box and a gap each; what's left over goes after the last
        row = col = 0
        for kind, label, cell in self.parts:
            if kind != "pair" and col:
                row, col = row + 1, 0
            if kind == "whole":
                self.grid.addWidget(cell, row, 0, 1, end)
                row += 1
                continue
            label.setMinimumWidth(self._name_w(label))
            self.grid.addWidget(label, row, col * 3)
            if kind == "wide":
                self.grid.addWidget(cell, row, 1, 1, end - 1)
                row += 1
                continue
            self.grid.addWidget(cell, row, col * 3 + 1)
            col += 1
            if col == across:
                row, col = row + 1, 0
        for n in range(across - 1):
            self.grid.setColumnMinimumWidth(n * 3 + 2, self.GAP)
        self.grid.setColumnStretch(end - 1, 1)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._fit()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._fit()

    def minimumSizeHint(self) -> QSize:
        """Only what one across needs: a wide row must never hold the card wider than the page."""
        sides = self.grid.contentsMargins()
        need = max([(self._name_w(label) if label else 0) + cell.minimumSizeHint().width() for _k, label, cell in self.parts], default=0)
        return QSize(need + sides.left() + sides.right(), super().minimumSizeHint().height())

    def _fit(self) -> None:
        across = next((n for n in range(self.MOST_ACROSS, 1, -1) if self._fits(n)), 1)
        if across != self._across:
            self._lay(across)


class Editor:
    """Fills a Boxes for one row (a dict it writes to)."""

    def __init__(self, ctx, row: dict[str, Any], step: bool, inside: tuple[str, ...] = (), left: int = 50):
        self.ctx, self.row, self.step, self.inside = ctx, row, step, inside
        self.boxes = Boxes(left)
        self.fields = (sprouts.STEPS if step else sprouts.WHENS)[row["kind"]][2]
        for name, spec in self.fields.items():
            row.setdefault(name, list(spec[1]) if isinstance(spec[1], list) else spec[1])
        special = getattr(self, f"_{'step' if step else 'when'}_{row['kind']}", None)
        if special is not None:
            special()
        else:
            for name in self.fields:
                self.field(name)

    def put(self, name: str, value: Any, redraw: bool = False) -> None:
        if name == "platform" and "reward" in self.row and value != self.row["platform"]:
            self.row["reward"] = ""  # (each place has its own)
        self.row[name] = value
        self.ctx.changed()
        if redraw:
            self.ctx.redraw()

    def field(self, name: str, label: str = "", redraw: bool = False, unit: str = "") -> None:
        """The usual box for one field."""
        kind, _default, *rest = self.fields[name]
        value = self.row[name]
        label = label or words.FIELD_WORDS.get(name, name)

        def on(new: Any) -> None:
            self.put(name, new, redraw)

        if name == "on_kind":
            return
        if name == "on":
            self._target()
        elif name in ("item", "sound", "bloom", "in"):
            rows = self.ctx.garden.items_for(self.row["kind"], name)
            if name == "in":
                rows = [("", tt("Every Bloom") if "on" in self.row else tt("The One on Air")), *rows]
                if len(rows) == 1:
                    return
            elif name == "bloom" and not self.step:
                rows = [("", tt("Any Bloom")), *rows]
            self.boxes.add(label, pick_box(rows, value, on, tt("Pick a {what}", what=tt(label))), key=name)
        elif name == "for_s" and rest[0] == 0:
            self._go_back()
        elif kind == "text":
            self._text(name, label, value, rest[0], on)
        elif kind == "num":
            whole = name in ("minutes", "times", "number", "least", "most", "cost", "amount", "volume", "strength", "x", "y")
            unit = unit or words.UNITS.get(name, "") or ("%" if name in ("volume", "strength") else "")
            self.boxes.add(label, number_box(value, rest[0], rest[1], on, whole, NUMBER_W if rest[1] < 1e6 else 90), unit, name)
        elif kind == "pick":
            self.boxes.add(label, pick_box(_mine([(c, words.choice(c)) for c in rest[0]], value), value, on), key=name)
        elif kind == "flag":
            self.boxes.add(label, switch_box(value, on), key=name)
        elif kind == "color":
            self.boxes.add(label, color_button(value, on, self.ctx.window), key=name)
        elif kind == "places":
            self.boxes.add(label, _Platforms(list(value), rest[0], on), key=name, wide=True)

    def _text(self, name: str, label: str, value: str, most: int, on: Callable[[str], None]) -> None:
        if name == "words" and self.step:
            self._words(name, value, most, on)
        elif name in ("to", "list", "left", "who") and self.step:
            self.boxes.add(label, InsertLine(self.ctx, value, on, hint="Viewer" if name == "who" else "", inside=self.inside), key=name)
        elif name == "name":
            self._name_list(name, label, value, on)
        else:
            self.boxes.add(label, text_box(value, on, wide=BOX_W if most < 200 else 210, most=most), key=name)

    def _words(self, name: str, value: str, most: int, on: Callable[[str], None], places: bool = False) -> WordsBox:
        """The big words box, with Insert under it (and the platforms beside that)."""
        holder = look.clear_widget()
        col = QVBoxLayout(holder)
        col.setContentsMargins(0, 6, 0, 6)
        col.setSpacing(8)
        box = WordsBox(value, 3 if most > 200 else 2, most, "Words")
        box.said.connect(on)
        col.addWidget(box)
        line = QHBoxLayout()
        line.setSpacing(8)
        insert = look.pill("Insert")
        insert.setText(tt("Insert"))
        insert.setIcon(look.icons.icon("chevron-down", theme.TEXT, 13))
        insert.setLayoutDirection(Qt.LayoutDirection.RightToLeft)

        def open_menu() -> None:
            menu = insert_menu(self.ctx, holder, box.insert, self.inside)
            menu.exec(insert.mapToGlobal(insert.rect().bottomLeft()))
            menu.deleteLater()
        insert.clicked.connect(open_menu)
        line.addWidget(insert)
        line.addStretch(1)
        if places:
            where = look.Words(tt("Viewer's Chat") if self._has_viewer() else tt("All Chats"))  # none picked
            where.setVisible(not self.row["places"])

            def put(new: list[str]) -> None:
                where.setVisible(not new)
                self.put("places", new)
            line.addWidget(where)
            line.addWidget(_Platforms(self.row["places"], self.fields["places"][2], put))
        col.addLayout(line)
        self.boxes.whole(holder)
        self.boxes.named[name] = box
        return box

    def _name_list(self, name: str, label: str, value: str, on: Callable[[str], None]) -> None:
        """My Values, New Value last."""
        NEW = "\0new"
        rows = [(r["name"], words.value_label(r["name"])) for r in value_rows(self.ctx)]
        plain = sprout_values.plain(value)
        if plain and plain not in dict(rows):
            rows.append((plain, words.value_label(plain)))

        def picked(new: str) -> None:
            if new == NEW:
                from sprigcast.app.sprout_values_page import add_value

                new = add_value(self.ctx.window()) or self.row[name]
            self.row[name] = new
            made = sprout_values.made(new)
            fits = words.MATH_FOR.get(made["kind"] if made else "", tuple(words.MATH_WORDS))
            if self.row["kind"] == "value" and self.step and self.row["how"] not in fits:
                self.row["how"] = fits[0]
            self.put(name, new, redraw=True)
        self.boxes.add(label, pick_box([*rows, (NEW, tt("New Value"))], plain, picked, tt("Pick a Value")), key=name)

    def _target(self) -> None:
        """What a look goes on: a sprig, or a group of them."""
        garden = self.ctx.garden
        rows = [(("source", i), n) for i, n in garden.leaves] + [(("sprig", i), n) for i, n in garden.sprigs]

        def on(new: tuple[str, str]) -> None:
            self.row["on_kind"], self.row["on"] = new
            self.ctx.changed()
        self.boxes.add("Sprig", pick_box(rows, (self.row["on_kind"], self.row["on"]), on, tt("Pick a {what}", what=tt("Sprig"))), key="on")

    def _go_back(self) -> None:
        """Go Back, and After how long (0: it stays)."""
        usual = self.fields["for_s"][1] or 5
        self.boxes.add("Go Back", switch_box(self.row["for_s"] > 0, lambda on: self.put("for_s", usual if on else 0, True)), key="back")
        if self.row["for_s"] > 0:
            self.boxes.add("After", number_box(self.row["for_s"], 0.5, sprouts.LONGEST_S, lambda v: self.put("for_s", v)), "s", "for_s")

    # Triggers of their own shape ---------------------------------------------------------------------------------

    def _when_reward(self) -> None:
        from sprigcast import sprout_rewards

        self.field("platform", redraw=True)
        rows = [r for r in sprout_rewards.picker(self.row["platform"]) if r["usable"]]
        self.boxes.add("Reward", pick_box([(r["id"], r["title"]) for r in rows], self.row["reward"], lambda v: self.put("reward", v),
                                          words.reward_words(self.row["platform"], self.row["reward"]) if self.row["reward"]
                                          else tt("Pick a Reward")), key="reward")

    def _when_command(self) -> None:
        self.boxes.add("Command", text_box(self.row["word"], lambda v: self.put("word", v), "!flash"), key="word")
        self.boxes.add("Other Words", text_box(self.row["more"], lambda v: self.put("more", v), "!bang, !boom", most=200), key="more")
        for name in ("who", "cost", "places"):
            self.field(name)

    def _when_word(self) -> None:
        self.boxes.add("Words", text_box(self.row["words"], lambda v: self.put("words", v), "gg, nice one", 210, 300), key="words")
        for name in ("how", "who", "places"):
            self.field(name)

    def _when_hotkey(self) -> None:
        main, action = self.ctx.main, f"sprout:{self.ctx.sprout['id']}"
        keys = getattr(getattr(main, "collection", None), "hotkeys", None) or {}

        def on(combo: str) -> str:
            from sprigcast.app.hotkeys import taken_by

            why = taken_by(combo) if combo else ""
            other = next((a for a, c in main.collection.hotkeys.items() if combo and c == combo and a != action), "") if main else ""
            if why or other:
                return tt("Already Taken")
            if main is not None:
                rest = {a: c for a, c in main.collection.hotkeys.items() if a != action}
                main.collection.hotkeys = {**rest, action: combo} if combo else rest
                main._apply_hotkeys()
                main._changed()
            self.ctx.changed()
            return ""
        self.boxes.add("Key", KeyBox(keys.get(action, ""), on), key="key")

    def _when_clock(self) -> None:
        self.boxes.add("At", text_box(self.row["time"], lambda v: self.put("time", v), "20:00", NUMBER_W, 5), key="time")
        self.field("live_only")
        self.field("days")

    def _changes(self) -> None:
        self.field("how", "When It", redraw=True)
        if self.row["how"] != "changes":
            self.boxes.add("Value", text_box(self.row["to"], lambda v: self.put("to", v)), key="to")

    def _when_value(self) -> None:
        self._name_list("name", "Value", self.row["name"], lambda v: None)
        self._changes()

    def _when_sap(self) -> None:
        rows = [(ref, label) for ref, label, _now in saps()]
        self.boxes.add("Sap", pick_box(rows, self.row["sap"], lambda v: self.put("sap", v), words.chip_label("sap:" + self.row["sap"])
                                       or tt("Pick a Sap")), key="sap")
        self._changes()

    def _when_signal(self) -> None:
        self.boxes.add("Name", text_box(self.row["name"], lambda v: self.put("name", v), most=40), key="name")

    def _file(self, field: str, kind: str, own: list | None = None, garden_field: str = "", label: str = "File") -> None:
        button = FileButton(kind, self.row[field], self.row.get(garden_field, ""), own, garden_field)

        def picked(what: str, value: str) -> None:
            self.row[field] = value if what == "file" else ""
            if garden_field:
                self.row[garden_field] = "" if what == "file" else value
            self.put(field, self.row[field], redraw=True)
        button.picked.connect(picked)
        self.boxes.add(label, button, key=field)

    def _when_program(self) -> None:
        self._file("program", "program", label="Program")
        self.field("state")

    # Steps of their own shape -------------------------------------------------------------------------------------

    def _step_glide(self) -> None:
        self._target()
        self.field("where", redraw=True)
        if self.row["where"] in ("by", "at"):
            unit = "px" if self.row["where"] == "by" else "%"
            self.field("x", "Right By" if unit == "px" else "Across", unit=unit)
            self.field("y", "Down By" if unit == "px" else "Down", unit=unit)
        self.field("size", unit="%")
        self.field("turn")
        self.field("seconds", "Takes")
        self.field("easing")
        self._go_back()
        if self.inside[-1:] != ("together",):  # (they all start at once there)
            self.field("wait")
        self.field("in")

    def _step_tint(self) -> None:
        for name in ("on", "color", "strength", "for_s", "in"):
            self.field(name)

    def _step_picture(self) -> None:
        self._file("file", self.row["kind"], self.ctx.garden.items_for(self.row["kind"], "item"), "item")
        if self.row["kind"] == "video":
            self.boxes.add("Whole Video", switch_box(self.row["for_s"] == 0, lambda on: self.put("for_s", 0 if on else 10, True)), key="whole")
        if self.row["for_s"] or self.row["kind"] == "picture":
            self.boxes.add("Show For", number_box(self.row["for_s"] or 5, 0.5, sprouts.LONGEST_S, lambda v: self.put("for_s", v)), "s", "for_s")
        if self.row["item"] and not self.row["file"]:
            self.field("in")
            return
        self.field("place")
        if self.row["place"] != "full":
            self.field("size", unit="%")
        if self.row["kind"] == "video":
            self.field("volume")

    _step_video = _step_picture

    def _step_sound(self) -> None:
        self._file("file", "sound", self.ctx.garden.media, "sound")
        if self.row["file"]:
            self.field("volume")
        self.field("wait")

    def _step_text(self) -> None:
        self.field("item", "Text")
        self.field("in")
        self._words("words", self.row["words"], 300, lambda v: self.put("words", v))
        self._go_back()

    def _has_viewer(self) -> bool:
        kinds = {w["kind"] for w in self.ctx.sprout["when"]}
        return not kinds or bool(kinds & set(VIEWER_WHENS))

    def _either(self, name: str, yes: str, no: str) -> None:
        """Do: one way, the other, or whichever it isn't now."""
        def on(way: str) -> None:
            self.row["flip"] = way == "flip"
            self.put(name, way != "no")
        now = "flip" if self.row["flip"] else "yes" if self.row[name] else "no"
        self.boxes.add("Do", pick_box([("yes", yes), ("no", no), ("flip", tt("The Other Way"))], now, on), key=name)

    def _step_leaf(self) -> None:
        self.field("item")
        self._either("show", tt("Show"), tt("Hide"))
        self.field("how", redraw=True)
        if self.row["how"] in ("slide", "swipe"):
            self.field("side")
        self._go_back()
        self.field("in")

    def _step_mute(self) -> None:
        self.field("sound")
        self._either("muted", tt("Mute"), tt("Unmute"))
        self._go_back()

    def _step_say(self) -> None:
        self._words("words", self.row["words"], 400, lambda v: self.put("words", v), places=True)

    def _step_chat_mode(self) -> None:
        self.field("mode", redraw=True)
        self.field("turn_on", redraw=True)
        if self.row["mode"] in ("slow", "followers") and self.row["turn_on"]:
            self.field("amount", "Wait" if self.row["mode"] == "slow" else "Followed For", unit="s" if self.row["mode"] == "slow" else "min")

    def _step_wait(self) -> None:
        self.field("seconds")
        self.boxes.add("Random", switch_box(self.row["most"] > self.row["seconds"], lambda on: self.put(
            "most", self.row["seconds"] + 5 if on else 0, True)), key="random")
        if self.row["most"] > self.row["seconds"]:
            self.field("most", "Up To", unit="s")

    def _step_punishment(self) -> None:
        self.boxes.add("Punishment", text_box(self.row["name"], lambda v: self.put("name", v), most=60), key="name")

    def _step_alert(self) -> None:
        """One of My Alerts, by its name; one that's gone (or not made yet) still shows as it was saved."""
        now = self.row["alert"]
        rows = [(name, name) for name in self.ctx.garden.alerts]
        same = next((name for name, _l in rows if name.strip().lower() == now.strip().lower()), now)
        self.boxes.add("Alert", pick_box(rows, same, lambda v: self.put("alert", v), now or tt("Pick an Alert")), key="alert")

    def _step_value(self) -> None:
        row = self.row
        self._name_list("name", "Name", row["name"], lambda v: None)
        made = sprout_values.made(row["name"]) if row["name"] else None
        kind = made["kind"] if made else ""
        fits = words.MATH_FOR.get(kind, tuple(words.MATH_WORDS))
        fits = fits if row["how"] in fits else (*fits, row["how"])
        self.boxes.add("Do", pick_box([(h, tt(words.MATH_WORDS[h])) for h in fits], row["how"], self._how), key="how")
        how = row["how"]
        if how == "random":
            ends = re.fullmatch(r"\s*(-?\d+)\s*(?:-|to)\s*(-?\d+)\s*", row["to"]) or re.fullmatch(r"(1)()", "1")
            low, high = int(ends[1] or 1), int(ends[2] or 100)

            def ends_now() -> None:
                row["to"] = f"{int(self.boxes.named['from'].value())}-{int(self.boxes.named['till'].value())}"
                self.ctx.changed()
            row["to"] = f"{low}-{high}"
            self.boxes.add("From", number_box(low, -1e9, 1e9, lambda _v: ends_now(), True, 90), key="from")
            self.boxes.add("To", number_box(high, -1e9, 1e9, lambda _v: ends_now(), True, 90), key="till")
        elif kind == "yesno" and how == "set":
            yes = row["to"].lower() in ("yes", "on", "true", "1")
            row["to"] = "yes" if yes else "no"
            self.boxes.add("Value", switch_box(yes, lambda on: self.put("to", "yes" if on else "no")), key="to")
        elif how not in ("flip", "clear"):
            self.boxes.add({"pick": "Pick From", "round": "Round This"}.get(how, "Value"), InsertLine(
                self.ctx, row["to"], lambda v: self.put("to", v), inside=self.inside), key="to")

    def _how(self, how: str) -> None:
        if how == "random":
            self.row["to"] = "1-100"
        elif self.row["how"] == "random":
            self.row["to"] = "1"
        self.put("how", how, redraw=True)

    def _step_get(self) -> None:
        row, garden = self.row, self.ctx.garden
        self.boxes.add("Read", pick_box([(w, tt(words.READ_WORDS[w])) for w in self.fields["what"][2]], row["what"], self._what), key="what")
        rows = {"volume": garden.sounds, "muted": garden.sounds, "title": _mine([(p, words.choice(p)) for p in ("twitch", "youtube", "kick")], row["of"])}
        rows.update({"category": rows["title"]}, **{w: garden.leaves for w in ("shown", "across", "down", "size", "turned")})
        if row["what"] in rows:
            self.boxes.add("Of", pick_box(rows[row["what"]], row["of"], lambda v: self.put("of", v)), key="of")
        self._name_list("name", "Keep It As", row["name"], lambda v: None)

    def _what(self, what: str) -> None:
        self.row["of"] = "twitch" if what in ("title", "category") else ""
        self.put("what", what, redraw=True)

    def _step_each(self) -> None:
        self.boxes.add("In", InsertLine(self.ctx, self.row["list"], lambda v: self.put("list", v), 210, "one, two, three", self.inside), key="list")

    def _step_signal(self) -> None:
        self.boxes.add("Name", text_box(self.row["name"], lambda v: self.put("name", v), most=40), key="name")
        if "words" in self.fields:
            self.boxes.add("Words", InsertLine(self.ctx, self.row["words"], lambda v: self.put("words", v), inside=self.inside), key="words")
        else:
            self.field("most_s")

    _step_wait_signal = _step_signal

    def _step_line(self) -> None:
        self._file("file", "text")
        self.field("which", redraw=True)
        if self.row["which"] == "number":
            self.field("number", "Line")
        self._name_list("name", "Keep It As", self.row["name"], lambda v: None)

    def _step_add_line(self) -> None:
        self._file("file", "text")
        self._words("words", self.row["words"], 400, lambda v: self.put("words", v))

    def _step_key(self) -> None:
        def on(combo: str) -> str:
            self.put("key", combo)
            return ""
        self.boxes.add("Key", KeyBox(self.row["key"], on), key="key")

    def _step_program(self) -> None:
        self._file("program", "program", label="Program")

    def _step_link(self) -> None:
        self.boxes.add("Link", text_box(self.row["url"], lambda v: self.put("url", v), "https://", 300, 500), key="url", wide=True)
        self._words("words", self.row["words"], 1500, lambda v: self.put("words", v))

    def _step_sprout(self) -> None:
        rows = [(s["id"], s["name"]) for s in sprouts.all_sprouts() if s["id"] != self.ctx.sprout["id"]]
        self.boxes.add("Sprout", pick_box(rows, self.row["sprout"], lambda v: self.put("sprout", v), tt("Pick a Sprout")), key="sprout")
        if self.row["kind"] == "sprout_on":
            self.field("turn", "Turn It")

    _step_sprout_on = _step_sprout

    # (blocks: their questions and cases are their rows', sprout_rows.py)
    def _step_if(self) -> None: ...

    _step_while = _step_until = _step_switch = _step_try = _step_random = _step_together = _step_if

    def _step_lights(self) -> None:
        from sprigcast import key_lights, light_steps

        row = self.row
        for name, usual in light_steps.DEFAULTS.items():
            row.setdefault(name, usual)
        lights = key_lights.lights()
        if len(lights) > 1:
            self.boxes.add("Lights", LightPicks(lights, row["lights"], lambda new: self.put("lights", new, True)), key="lights", wide=True)
        self.boxes.add("On", switch_box(row["on"], lambda on: self.put("on", on, True)), key="on")
        if row["on"]:
            self.boxes.add("Brightness", number_box(row["brightness"] or 100, 1, 100, lambda v: self.put("brightness", v), True), "%", "brightness")
            if light_steps.shows_color(row["lights"]):
                self.boxes.add("In Color", switch_box(bool(row["color"]), lambda on: self.put("color", "#ff4040" if on else "", True)), key="in_color")
            if row["color"]:
                self.boxes.add("Color", color_button(row["color"], lambda v: self.put("color", v), self.ctx.window), key="color")
            else:
                self.boxes.add("Warmth", number_box(row["kelvin"] or 6500, 1000, 10000, lambda v: self.put("kelvin", v), True), "K", "kelvin")
        self.boxes.add("Go Back", switch_box(row["for_s"] > 0, lambda on: self.put("for_s", 3 if on else 0, True)), key="back")
        if row["for_s"] > 0:
            self.boxes.add("After", number_box(row["for_s"], 1, light_steps.LONGEST_S, lambda v: self.put("for_s", v)), "s", "for_s")

    def _step_api(self) -> None:
        if not self.row.get("do"):
            self.boxes.whole(ActionSearch(self._action))
            return
        from sprigcast import sprout_actions

        change = look.pill("Change")
        change.clicked.connect(lambda: self._action(""))
        self.boxes.add("Action", change, key="do")
        given = self.row.setdefault("fields", {})
        for box in sprout_actions.boxes(self.row["do"]):
            self._api_box(box, given)

    def _action(self, key: str) -> None:
        self.row["fields"] = {}
        self.put("do", key, redraw=True)

    def _api_box(self, box: dict[str, Any], given: dict[str, Any]) -> None:
        name, label, kind, value = box["name"], box["label"], box["kind"], given.get(box["name"])

        def on(new: Any) -> None:
            if new in (None, "", []):
                given.pop(name, None)
            else:
                given[name] = new
            self.ctx.changed()

        rows = self._api_rows(box) if kind == "list" else []
        blank = [("", tt("Any") if not box["required"] else "")] if not box["required"] else []
        if rows:
            self.boxes.add(label, pick_box([*blank, *rows], value or "", on, tt("Pick a {what}", what=tt(label))), key=name)
        elif kind == "pick":
            from sprigcast.sprout_actions import _words as plain

            self.boxes.add(label, pick_box([*([("", tt("As It Is"))] if blank else []), *((v, tt(plain(str(v)))) for v in box["values"])],
                                           value or "", on), key=name)
        elif kind == "switch" and box["flips"]:
            self.boxes.add(label, pick_box([(None, tt("The Other Way")), (True, tt("On")), (False, tt("Off"))], value,
                                           lambda v: given.pop(name, None) if v is None else given.update({name: v}) or self.ctx.changed()), key=name)
        elif kind == "switch":
            given.setdefault(name, False)
            self.boxes.add(label, switch_box(bool(value), lambda v: (given.update({name: v}), self.ctx.changed())), key=name)
        elif kind == "number" and box["required"] and not isinstance(value, str):
            low, high = box.get("min"), box.get("max")
            low, high = -1e9 if low is None else low, 1e9 if high is None else high
            if value is None:
                given[name] = value = max(low, min(high, 0))
            self.boxes.add(label, number_box(value, low, high, lambda v: (given.update({name: v}), self.ctx.changed()), box.get("whole", False),
                                             NUMBER_W if high <= 1e5 else 90), box.get("unit", ""), name)
        elif kind == "file":
            button = FileButton("picture", str(value or ""))
            button.picked.connect(lambda _w, path: (on(path), self.ctx.redraw()))
            self.boxes.add(label, button, key=name)
        elif kind == "lines":
            shown = ", ".join(value) if isinstance(value, list) else str(value or "")
            self.boxes.add(label, InsertLine(self.ctx, shown, lambda v: on([w.strip() for w in v.split(",") if w.strip()]), 210,
                                             "one, two, three", self.inside), key=name)
        else:
            self.boxes.add(label, InsertLine(self.ctx, "" if value is None else str(value), on, inside=self.inside), box.get("unit", ""), key=name)

    def _api_rows(self, box: dict[str, Any]) -> list[tuple[str, str]]:
        garden, of = self.ctx.garden, box["of"]
        own = {"item": garden.leaves + garden.sprigs, "source": garden.leaves, "sprig": garden.sprigs, "bloom": garden.blooms,
               "sound": garden.sounds, "media": garden.media}
        if of in own:
            return own[of]
        if of == "reward":
            from sprigcast import sprout_rewards

            return [(r["id"], r["title"]) for p in ("twitch", "kick") for r in sprout_rewards.picker(p) if r["usable"]]
        if of == "filter":
            sources = getattr(getattr(self.ctx.main, "collection", None), "sources", None) or []
            names = dict.fromkeys(str(f.get("name") or f.get("kind")) if isinstance(f, dict) else str(getattr(f, "name", "") or f.kind)
                                  for s in sources for f in getattr(s, "filters", None) or [])
            return [(n, n) for n in names]
        return _listed(of)


def _listed(of: str) -> list[tuple[str, str]]:
    """Gardens, paths, places and hotkeys, as the API lists them."""
    try:
        api = sprouts._api()
        if of in ("garden", "path"):
            got = api._shelf()[of + "s"]
        elif of == "place":
            got = api.run("places.list", {})["places"]
        else:
            got = api.run("hotkey.list", {})["hotkeys"]
    except Exception:  # noqa: BLE001 (no window to ask, as in a test: it's typed)
        return []
    return [(str(r.get("id") or r.get("name")), str(r.get("about") or r.get("name") or r.get("id"))) if isinstance(r, dict) else (str(r), str(r))
            for r in got]


class LightPicks(QWidget):
    def __init__(self, lights, picked: list[str], on: Callable[[list[str]], None]):
        super().__init__()
        self.setObjectName("sproutClear")
        line = QHBoxLayout(self)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(6)
        pills = []
        for light in lights:
            pill = QPushButton(light.name)
            pill.setCheckable(True)
            pill.setChecked(not picked or light.id in picked)
            pill.setAutoDefault(False)
            pill.setStyleSheet(theme.SMALL_PILL_STYLE + theme.pick_checked("QPushButton"))
            line.addWidget(pill)
            pills.append((light.id, pill))
        for _i, pill in pills:
            pill.toggled.connect(lambda _on: on([] if all(p.isChecked() for _x, p in pills) else [i for i, p in pills if p.isChecked()]))


class KeyBox(QWidget):
    """A key, or keys together. on(combo) keeps it, or says why it can't be had."""

    def __init__(self, combo: str, on: Callable[[str], str]):
        super().__init__()
        self.setObjectName("sproutClear")
        self.on, self.combo = on, combo
        line = QHBoxLayout(self)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(6)
        self.why = QLabel()
        self.why.setObjectName("rowWarn")
        self.edit = QKeySequenceEdit(QKeySequence(combo))
        self.edit.setMaximumSequenceLength(1)
        self.edit.setFixedWidth(130)
        inner = self.edit.findChild(QLineEdit)
        if inner is not None:
            inner.setObjectName("fieldBox")
            inner.setPlaceholderText(tt("Press Keys…"))
            inner.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.gone = look.cross("Clear")
        self.gone.clicked.connect(self.edit.clear)
        self.edit.keySequenceChanged.connect(self._new)
        for widget in (self.why, self.edit, self.gone):
            line.addWidget(widget)
        self.gone.setVisible(bool(combo))

    def _new(self, keys) -> None:
        combo = keys.toString()
        self.gone.setVisible(bool(combo))
        self.why.setText(self.on(combo))


class ActionSearch(QWidget):
    """Any SprigCast Action: everything it can do, found by typing."""

    SHOWN = 7

    def __init__(self, on: Callable[[str], None]):
        super().__init__()
        self.setObjectName("sproutClear")
        from sprigcast import sprout_actions
        from sprigcast.app.sound_pickers import search_field

        self.on = on
        self.rows = sorted(sprout_actions.ready().values(), key=lambda r: (sprout_actions.GROUPS.index(r.group), r.label))
        col = QVBoxLayout(self)
        col.setContentsMargins(0, 8, 0, 6)
        col.setSpacing(8)
        self.search = search_field("Search")
        self.search.textChanged.connect(self.fill)
        col.addWidget(self.search)
        self.frame = QFrame()
        self.frame.setObjectName("sproutNest")
        self.box = QVBoxLayout(self.frame)
        self.box.setContentsMargins(1, 1, 1, 1)
        self.box.setSpacing(0)
        col.addWidget(self.frame)
        self.fill("")

    def fill(self, text: str) -> None:
        look.empty_box(self.box)
        asked = text.lower().split()
        found = [r for r in self.rows if all(w in f"{tt(r.label)} {r.label} {tt(r.group)}".lower() for w in asked)]
        for n, ready in enumerate(found[:self.SHOWN]):
            row = look.Row(38, first=n == 0)
            row.line.addWidget(look.Mark(words.GROUP_ICONS[ready.group], 15))
            row.line.addWidget(look.Words(tt(ready.label), "rowName"))
            row.line.addStretch(1)
            row.line.addWidget(look.Words(tt(ready.group)))
            row.setCursor(Qt.CursorShape.PointingHandCursor)
            row.clicked.connect(lambda k=ready.key: self.on(k))
            self.box.addWidget(row)
        if not found:
            none = look.Row(38, first=True)
            none.line.addWidget(look.Words(tt("Nothing Found")))
            self.box.addWidget(none)


# Questions -------------------------------------------------------------------------------------------------------

_YESNO = ("is", "not")
_NUMBERS, _TEXTS = ("is", "not", "more", "less"), ("is", "not", "has")
_TEST_OPS = {"role": _YESNO, "platform": _YESNO, "bloom": _YESNO, "shown": _YESNO, "live": _YESNO, "recording": _YESNO,
             "amount": _NUMBERS, "message": _TEXTS, "viewer": _TEXTS}


class QuestionRow(QWidget):
    """One question that reads as a sentence: what, Is, value."""

    def __init__(self, ctx, q: dict[str, Any], lead: str = "", inside: tuple[str, ...] = ()):
        super().__init__()
        self.setObjectName("sproutClear")
        self.ctx, self.q, self.inside = ctx, q, inside
        for name, spec in sprouts._QUESTION.items():
            q.setdefault(name, spec[1])
        self.setMinimumHeight(ROOM)
        self.line = QHBoxLayout(self)
        self.line.setContentsMargins(0, 0, 0, 0)
        self.line.setSpacing(8)
        if lead:
            label = QLabel(tt(lead))
            label.setObjectName("fieldName")
            label.setMinimumWidth(34)
            self.line.addWidget(label)
        self.kinds: dict[str, str] = {}
        self.what = pick_box(self._whats(), q["test"] if q["test"] != "words" else "words " + q["left"], self._picked, words.shown(q["left"])
                             or tt("Pick One"))
        may_shrink(self.what)
        self.line.addWidget(self.what)
        ops = self._ops()
        if q["op"] not in ops:
            q["op"] = ops[0]
        labels = {"live": ("Is Live", "Is Not Live"), "recording": ("Is On", "Is Off")}.get(q["test"])
        if q["test"] != "chance":
            self.op = pick_box([(o, tt(labels[n] if labels else words.OP_WORDS[o])) for n, o in enumerate(ops)], q["op"],
                               lambda v: self._put("op", v))
            may_shrink(self.op)
            self.line.addWidget(self.op)
        self._value()
        self.line.addStretch(1)

    def _whats(self) -> list[tuple[str, str]]:
        kinds = {w["kind"] for w in self.ctx.sprout["when"]}
        asks = not kinds or "hotkey" in kinds
        out = [(t, tt(words.TEST_WORDS[t])) for t in ("role", "viewer", "message", "amount", "platform", "live", "recording", "bloom",
                                                    "shown", "chance")
               if t == self.q["test"] or not ((t in ("role", "viewer", "platform") and not (asks or kinds & set(VIEWER_WHENS)))
                                              or (t == "message" and not (asks or kinds & set(WITH_WORDS)))
                                              or (t == "amount" and not (asks or kinds & set(WITH_AMOUNT))))]
        if "each" in self.inside:
            out.append(("words {value:item}", words.chip_label("value:item")))
        for row in value_rows(self.ctx):
            key = f"words {{value:{row['name']}}}"
            self.kinds[key] = row["kind"] if not row.get("own") else ""
            out.append((key, words.value_label(row["name"])))
            if row["kind"] == "list":
                self.kinds[f"words {{value:{row['name']} count}}"] = "whole"
                out.append((f"words {{value:{row['name']} count}}", f"{words.value_label(row['name'])}: {tt('Count')}"))
        out += [(f"words {{sap:{ref}}}", label) for ref, label, _now in saps()]
        return out

    def _kind(self) -> str:
        return self.kinds.get("words " + self.q["left"], "") if self.q["test"] == "words" else ""

    def _ops(self) -> tuple[str, ...]:
        if self.q["test"] != "words":
            return _TEST_OPS.get(self.q["test"], _YESNO)
        return {"whole": _NUMBERS, "decimal": _NUMBERS, "yesno": _YESNO, "list": ("has",), "text": _TEXTS}.get(
            self._kind(), (*_NUMBERS, "has"))

    def _put(self, name: str, value: Any) -> None:
        self.q[name] = value
        self.ctx.changed()

    def _picked(self, what: str) -> None:
        test, _, left = what.partition(" ")
        self.q.update(test=test, left=left, right={"chance": "50", "role": "subscribers", "platform": "twitch"}.get(test, ""))
        self.ctx.changed()
        self.ctx.redraw()

    def _value(self) -> None:
        test, right, garden = self.q["test"], self.q["right"], self.ctx.garden

        def on(value: Any) -> None:
            self._put("right", str(value))
        if test == "role":
            box = pick_box([(r, tr(words.ROLE_WORDS[r])) for r in sprouts._WHO], right or "everyone", on)
        elif test == "platform":
            box = pick_box(_mine([(p, words.choice(p)) for p in sprouts.PLACES], right or "twitch"), right or "twitch", on)
        elif test == "bloom":
            box = pick_box(garden.blooms, right, on, tt("Pick a Bloom"))
        elif test == "shown":
            box = pick_box(garden.leaves + garden.sprigs, right, on, tt("Pick a Sprig"))
        elif test == "chance":
            box = number_box(sprout_values.number(right, 50), 0, 100, on)
        elif test in ("live", "recording"):
            return
        elif self._kind() == "yesno":
            box = pick_box([("yes", tt("Yes")), ("no", tt("No"))], right.lower() if right.lower() in ("yes", "no") else "yes", on)
            self.q["right"] = box.currentData()
        else:
            slim = test == "amount" or self._kind() in ("whole", "decimal")
            box = InsertLine(self.ctx, right, on, NUMBER_W if slim else 130, inside=self.inside)
        if isinstance(box, QComboBox):
            may_shrink(box)
        else:
            box.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.line.addWidget(box)
        if test == "chance":
            unit = QLabel("%")
            unit.setObjectName("rowWords")
            self.line.addWidget(unit)


def question_rows(ctx, asked: list[dict[str, Any]], any_of: bool, lead: str, inside: tuple[str, ...], on_any: Callable[[bool], None],
                  on_add: Callable[[], None] | None, on_out: Callable[[int], None], can_empty: bool = False,
                  extra: tuple[tuple[str, QWidget, str], ...] = ()) -> QWidget:
    """The questions, + And, and once there are two an All / Any pick over them. extra: (name, box, unit) at the
    end of the last row (At Most)."""
    from sprigcast.app.segmented import Segmented

    holder = look.clear_widget()
    col = QVBoxLayout(holder)
    col.setContentsMargins(0, 2, 0, 4)
    col.setSpacing(0)
    if len(asked) > 1:
        top = QHBoxLayout()
        top.setContentsMargins(0, 6, 0, 2)
        pick = Segmented([(False, tt("All of These")), (True, tt("Any of These"))], any_of)
        pick.picked.connect(on_any)
        top.addWidget(pick)
        top.addStretch(1)
        col.addLayout(top)
    for n, q in enumerate(asked):
        row = QuestionRow(ctx, q, lead if n == 0 else (tr("or") if any_of else tr("and")), inside)
        if n == len(asked) - 1 and on_add is not None and len(asked) < sprouts._MOST_ASKED:
            row.line.addWidget(look.plus("And", "Add a Question", on_add))
        if n or can_empty:
            out = look.cross()
            out.clicked.connect(lambda _c=False, at=n: on_out(at))
            row.line.addWidget(out)
        col.addWidget(row)
    if extra:
        line = QHBoxLayout()
        line.setSpacing(8)
        for name, box, unit in extra:
            label = QLabel(tt(name))
            label.setObjectName("fieldName")
            line.addWidget(label)
            line.addWidget(box)
            after = QLabel(tr(unit))
            after.setObjectName("rowWords")
            after.setMinimumWidth(16)  # (boxes over each other end at one edge)
            line.addWidget(after)
        line.addStretch(1)
        col.addLayout(line)
    return holder
