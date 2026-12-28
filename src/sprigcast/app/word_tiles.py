"""A text of lines as word tiles in a plugin's settings step (Petal's GAMES-SPEC, user 2026-12-27 "looks better":
Critter Bingo's Your Squares, Letter Race's Categories): a tile for each line, a dashed "+ Add" last. A press rings a
tile and opens a card under the grid with its words (a row for each column) and a bin in its bar.

A plugin names it on its Source class (step_cards.Step.put draws it):
  word_tiles = {"squares": {"across": 3, "most": 40, "length": 28, "least": 0, "edit": "Words",
                            "columns": ("Category", "Right Answers"), "split": " | ",
                            "pictures": "folder", "home": folder(), "add_pictures": "Add Pictures"}}
`columns`: a line holds that many parts, joined by `split`; the tile shows the first, and trailing empty parts leave no
`split` behind. Without it a line is one part, named by `edit`. `pictures`: the folder setting that holds a picture for
a line, named like its first part; Add Pictures (in the panel's bar) makes a line of each picture picked, Change
Picture gives the open line one. `home()` is the folder made when that setting is still empty.

The setting's own box (hidden) keeps the text, so Save and Reset find it where they always did.
"""

from __future__ import annotations

import shutil
from pathlib import Path

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QFileDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout

from sprigcast.app import settings_parts, theme
from sprigcast.app.settings_dialog import FIELD_STYLE
from sprigcast.app.step_cards import _Tile, changes
from sprigcast.core.lang import tr, tt

PICTURES = "*.png *.webp *.jpg *.jpeg *.gif"


class _Add(_Tile):
    """The last tile: a dashed edge and a plain green "+ Add"."""

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        shape = QPainterPath()
        shape.addRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 9, 9)
        lit = self.hasFocus() or self.underMouse()
        pen = QPen(QColor(theme.ACCENT if lit else theme.EDGE_STRONG), 1.0)
        pen.setDashPattern([3, 3])
        painter.setPen(pen)
        painter.drawPath(shape)
        font = self.font()
        font.setPixelSize(13)
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(QColor(theme.ACCENT))
        painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self.text())


class _Word(_Tile):
    """A line's tile: its words from the left, as a list reads."""

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        wide = 2.0 if self.picked else 1.0
        shape = QPainterPath()
        shape.addRoundedRect(QRectF(self.rect()).adjusted(wide / 2, wide / 2, -wide / 2, -wide / 2), 9, 9)
        painter.fillPath(shape, QColor(theme.RAISED))
        lit = self.picked or self.hasFocus() or self.underMouse()
        painter.setPen(QPen(QColor(theme.ACCENT if lit else theme.EDGE_STRONG), wide))
        painter.drawPath(shape)
        font = self.font()
        font.setPixelSize(13)
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(QColor(theme.TEXT_BRIGHT))
        room = self.rect().adjusted(12, 0, -8, 0)
        lines = self.lines_in(painter.fontMetrics(), room.width())
        if len(lines) > 1:  # a longer name takes two lines, a size smaller, before any of it is cut
            font.setPixelSize(12)
            painter.setFont(font)
            lines = self.lines_in(painter.fontMetrics(), room.width())
        painter.drawText(room, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, "\n".join(lines))

    def lines_in(self, size, width: int) -> list[str]:
        """The words as they stand in that width: one line, or two with the second cut only when it must be."""
        text = self.text()
        if size.horizontalAdvance(text) <= width:
            return [text]
        words, n = text.split(), 1
        while n < len(words) and size.horizontalAdvance(" ".join(words[:n + 1])) <= width:
            n += 1
        first = size.elidedText(" ".join(words[:n]), Qt.TextElideMode.ElideRight, width)
        rest = " ".join(words[n:])
        return [first, size.elidedText(rest, Qt.TextElideMode.ElideRight, width)] if rest else [first]


def _small(words: str) -> QPushButton:
    button = QPushButton(tt(words))
    button.setStyleSheet(theme.button_style(12, "3px 12px"))
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setAutoDefault(False)
    button.setFixedHeight(28)
    return button


class WordTiles(QFrame):
    def __init__(self, box, spec: dict, folder=None):
        super().__init__()
        self.setObjectName("setRow")
        self.box, self.spec, self.folder = box, spec, folder
        self.columns = tuple(spec.get("columns") or ())
        self.split = str(spec.get("split") or " | ")
        self.across = int(spec.get("across", 3))
        self.at, self.busy = -1, False
        self.items: list[list[str]] = []
        self.tiles: list[_Tile] = []
        self.bar_button: QPushButton | None = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 8, 0, 10)
        lay.setSpacing(10)
        self.grid = QGridLayout()
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setSpacing(8)
        for column in range(self.across):
            self.grid.setColumnStretch(column, 1)
        lay.addLayout(self.grid)
        self.add = _Add(self)
        self.add.setText("+  " + tt(spec.get("add", "Add")))
        self.add.setAccessibleName(tt(spec.get("add", "Add")))
        self.add.clicked.connect(self.add_one)
        # the open line's card: its name and a bin in the bar, a row for each part
        self.card = QFrame()
        self.card.setObjectName("wordCard")
        self.card.setStyleSheet(
            f"#wordCard {{ background: {theme.RAISED}; border: 1px solid {theme.EDGE_STRONG}; border-radius: 10px; }}")
        inside = QVBoxLayout(self.card)
        inside.setContentsMargins(12, 6, 12, 6)
        inside.setSpacing(0)
        bar = QHBoxLayout()
        self.name = QLabel()
        self.name.setObjectName("setRowName")  # (Petal) the bold label style
        bar.addWidget(self.name, 1)
        self.bin = QPushButton()
        self.bin.setObjectName("listBin")
        self.bin.setAutoDefault(False)
        self.bin.setCursor(Qt.CursorShape.PointingHandCursor)
        self.bin.setToolTip(tt("Remove"))
        self.bin.setAccessibleName(tt("Remove"))
        self.bin.setFixedSize(30, 30)
        try:
            from sprigcast.app.menu_look import line_icon

            self.bin.setIcon(line_icon("trash", 18, theme.CLOSE_RED))
        except Exception:  # noqa: BLE001 - no icon: the word
            self.bin.setText("×")
        self.bin.setStyleSheet("QPushButton#listBin { background: transparent; border: none; }")
        self.bin.clicked.connect(self.remove)
        bar.addWidget(self.bin)
        inside.addLayout(bar)
        self.edits: list[QLineEdit] = []
        for n, words in enumerate(self.columns or (spec.get("edit", "Words"),)):
            edit = QLineEdit()
            edit.setStyleSheet(FIELD_STYLE)  # (Petal) the same fill as any other box of the step
            edit.setMinimumWidth(220)
            if n == 0 and spec.get("length"):
                edit.setMaxLength(int(spec["length"]))
            edit.textEdited.connect(self._typed)
            self.edits.append(edit)
            if n:
                inside.addWidget(self._rule())
            inside.addWidget(settings_parts.SetRow(words, edit))
        if folder is not None:
            self.change = _small("Change Picture")
            self.change.clicked.connect(self.change_picture)
            self.picture = QLabel()
            self.picture.setStyleSheet(f"color: {theme.LABEL}; background: transparent; border: none;")
            holder = QHBoxLayout()
            holder.setContentsMargins(0, 0, 0, 0)
            holder.setSpacing(10)
            holder.addWidget(self.picture)
            holder.addWidget(self.change)
            inside.addWidget(self._rule())
            inside.addWidget(settings_parts.SetRow("Picture", holder))
            self.bar_button = _small(spec.get("add_pictures", "Add Pictures"))
            self.bar_button.clicked.connect(self.add_pictures)
        lay.addWidget(self.card)
        changes(box).connect(self.load)
        self.load()

    @staticmethod
    def _rule() -> QFrame:
        """A thin line between two rows of the card (the panel paints them only between its own rows)."""
        line = QFrame()
        line.setFixedHeight(1)
        line.setStyleSheet(f"background: {theme.PANE_LINE}; border: none;")
        return line

    def setVisible(self, on: bool) -> None:  # noqa: N802 (its button in the panel's bar goes with it)
        super().setVisible(on)
        if getattr(self, "bar_button", None) is not None:
            self.bar_button.setVisible(on)

    # the text <-> the lines
    def _text(self) -> str:
        return self.box.toPlainText() if hasattr(self.box, "toPlainText") else self.box.text()

    def _parts(self, line: str) -> list[str]:
        many = max(1, len(self.columns))
        parts = [p.strip() for p in line.split(self.split.strip(), many - 1)] if many > 1 else [line.strip()]
        return parts + [""] * (many - len(parts))

    def _line(self, parts: list[str]) -> str:
        kept = list(parts)
        while len(kept) > 1 and not kept[-1]:
            kept.pop()
        return self.split.join(kept)

    def load(self, *_args) -> None:
        """The box's text was changed (opened, Reset): its lines again."""
        if self.busy:
            return
        self.items = [self._parts(line) for line in self._text().splitlines() if line.strip()]
        self.at = -1
        self.show_all()

    def _save(self) -> None:
        text = "\n".join(self._line(parts) for parts in self.items if parts[0])
        self.busy = True
        if hasattr(self.box, "setPlainText"):
            self.box.setPlainText(text)
        else:
            self.box.setText(text)
        self.busy = False

    def lines(self) -> list[str]:
        return [parts[0] for parts in self.items]

    # the tiles
    def show_all(self) -> None:
        while len(self.tiles) < len(self.items):
            tile = _Word(self)
            tile.clicked.connect(lambda _on=False, n=len(self.tiles): self.pick(n))
            self.tiles.append(tile)
        for n, tile in enumerate(self.tiles):
            self.grid.removeWidget(tile)
            shown = n < len(self.items)
            tile.setVisible(shown)
            if shown:
                words = self.items[n][0] or tt(self.spec.get("blank", "New"))
                tile.setText(words)
                tile.setAccessibleName(words)
                tile.setToolTip(words)
                tile.picked = n == self.at
                self.grid.addWidget(tile, *divmod(n, self.across))
                tile.update()
        self.grid.removeWidget(self.add)
        room = len(self.items) < int(self.spec.get("most", 10_000))
        self.add.setVisible(room)
        if room:
            self.grid.addWidget(self.add, *divmod(len(self.items), self.across))
        self._show_card()

    def _show_card(self) -> None:
        open_ = 0 <= self.at < len(self.items)
        self.card.setVisible(open_)
        if not open_:
            return
        parts = self.items[self.at]
        self.name.setText(parts[0] or tt(self.spec.get("blank", "New")))
        for edit, words in zip(self.edits, parts):
            if edit.text() != words:
                edit.setText(words)
        self.bin.setEnabled(len(self.items) > int(self.spec.get("least", 0)))
        if self.folder is not None:
            found = self.picture_of(parts[0])
            self.picture.setText(Path(found).name if found else tt("None"))
            self.change.setEnabled(bool(parts[0]))

    def pick(self, n: int) -> None:
        self._drop_blank(keep=n)
        self.at = -1 if n == self.at else n  # (a second press closes its card)
        self.show_all()

    def _drop_blank(self, keep: int = -1) -> None:
        """A line added and left without words goes when another is opened."""
        for n in range(len(self.items) - 1, -1, -1):
            if not self.items[n][0] and n != keep:
                del self.items[n]
                if self.at > n:
                    self.at -= 1

    def add_one(self) -> None:
        self._drop_blank()
        self.items.append([""] * max(1, len(self.columns)))
        self.at = len(self.items) - 1
        self.show_all()
        self.edits[0].setFocus()

    def remove(self) -> None:
        if not 0 <= self.at < len(self.items) or len(self.items) <= int(self.spec.get("least", 0)):
            return
        del self.items[self.at]
        self.at = -1
        self._save()
        self.show_all()

    def _typed(self, *_args) -> None:
        if not 0 <= self.at < len(self.items):
            return
        self.items[self.at] = [edit.text().strip() if n else edit.text().lstrip() for n, edit in enumerate(self.edits)]
        self._save()
        words = self.items[self.at][0] or tt(self.spec.get("blank", "New"))
        self.name.setText(words)
        tile = self.tiles[self.at]
        tile.setText(words)
        tile.setAccessibleName(words)
        tile.update()
        if self.folder is not None:
            self.change.setEnabled(bool(self.items[self.at][0]))

    # pictures
    def _home(self, make: bool = False) -> Path | None:
        text = str(self.folder.text() if self.folder is not None else "").strip().strip('"')
        if not text and make and callable(self.spec.get("home")):
            text = str(self.spec["home"]())
            self.folder.setText(text)
        if not text:
            return None
        home = Path(text)
        if make:
            home.mkdir(parents=True, exist_ok=True)
        return home

    @staticmethod
    def _slug(text: str) -> str:
        return "".join(c for c in str(text).lower() if c.isalnum())

    def picture_of(self, words: str) -> str:
        home = self._home()
        if home is None or not words or not home.is_dir():
            return ""
        types = tuple("." + t.split(".")[-1] for t in PICTURES.split())
        try:
            found = [f for f in home.iterdir() if f.suffix.lower() in types and self._slug(f.stem) == self._slug(words)]
        except OSError:
            return ""
        return str(max(found, key=lambda f: f.stat().st_mtime)) if found else ""

    def _pick_files(self, many: bool) -> list[str]:
        kinds = f"{tr('Pictures')} ({PICTURES})"
        if many:
            return list(QFileDialog.getOpenFileNames(self, tr("Add Pictures"), "", kinds)[0])
        path = QFileDialog.getOpenFileName(self, tr("Change Picture"), "", kinds)[0]
        return [path] if path else []

    def take(self, path: str, words: str = "") -> str:
        """Copy a picture in beside the others, named like its line (the file's own name when it makes a new one)."""
        source = Path(path)
        home = self._home(make=True)
        if home is None or not source.is_file():
            return ""
        stem = "".join(c for c in (words or source.stem) if c.isalnum() or c in " -_").strip() or "picture"
        target = home / f"{stem}{source.suffix.lower()}"
        try:
            if source.resolve() != target.resolve():
                shutil.copyfile(source, target)
            target.touch()  # (the newest is the one shown, when an older one has another type)
        except OSError:
            return ""
        return str(target)

    def add_pictures(self, _on: bool = False, paths: list[str] | None = None) -> None:
        self._drop_blank()
        have = {self._slug(words) for words in self.lines()}
        most, length = int(self.spec.get("most", 10_000)), int(self.spec.get("length", 0) or 0)
        for path in paths if paths is not None else self._pick_files(True):
            words = " ".join(Path(path).stem.replace("_", " ").replace("-", " ").split())
            words = words[:length].strip() if length else words
            if not words:
                continue
            fresh = self._slug(words) not in have
            if fresh and len(self.items) >= most:
                continue
            if self.take(path, words) and fresh:
                have.add(self._slug(words))
                self.items.append([words] + [""] * (max(1, len(self.columns)) - 1))
        self.at = -1
        self._save()
        self.show_all()

    def change_picture(self, _on: bool = False, path: str = "") -> None:
        if not 0 <= self.at < len(self.items) or not self.items[self.at][0]:
            return
        picked = [path] if path else self._pick_files(False)
        if picked and self.take(picked[0], self.items[self.at][0]):
            self._show_card()


