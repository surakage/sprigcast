"""A plugin's "one a line, parts split by |" list as a table (Dew 2026-12-06 on build 48: Streamer Punishments'
effects and exercises were one-line boxes, "Name | effect | leaf | seconds | cost", that wrapped). Named columns,
a box or a drop-down per part, a red trash per row and the green Add tile under them, as the Socials list does.

The plugin keeps its own text: text() / setText() read and write the same lines, so saved gardens and the plugin's
parser don't change. A plugin asks for it with `tables = {key: (column, ...)}`, each column (title, kind, extra):
    ("Name", "text", placeholder)    ("Seconds", "number", (least, most, default))
    ("Effect", "choice", ((value, label), ...)), or a function giving them (read as the table opens; a saved value
    it doesn't list then stays, by its own name: Critter Faces' TikTok gifts)    ("Leaf or Sprig", "leaf", placeholder): the garden's names
    ("Reward", "reward", (platform, none)): the rewards made in Tools → Chat → Rewards on that platform, by name; None saves
    `none` once picked (an empty part left as it is stays empty, for the plugin to fill in: a line from before the
    column)
A column can name the part it holds as a fourth item (from 0), for one that isn't in its place in the line. A
column about a platform that doesn't show now (`gone`, app/shown_places) isn't there, and its part stays as it was.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QEvent, QObject, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from sprigcast.app import theme
from sprigcast.app.card import combo
from sprigcast.core.lang import tr, tt

TRASH = 30
NUMBER_WIDTH = 66
STACK_OVER = 3  # more parts than this don't fit one line beside the Preview: each row stacks
# (user 2026-12-12: Punishments' Screen Effects squeezed with each row added, the names over the boxes) every row keeps
# its full height; the pop-up grows for up to this many, then the rows scroll inside the table
SHOW_ROWS = 3
# (Dew, build 20: Streamer Punishments' settings held 557 ms opening while live, making its rows) the rows that show
# are made at once; the rest a couple at a time just after, so no one hold makes them all
FIRST_ROWS = SHOW_ROWS + 1
LATER_ROWS = 2


def _place_of(column: tuple) -> str:
    """The platform a column is about: whose rewards it lists, or what its name says."""
    if column[1] == "reward":
        return column[2][0]
    return {"TikTok Gift": "tiktok", "Extension": "twitch"}.get(column[0], "")


def leaf_names(collection: Any) -> list[str]:
    """The garden's leaf and sprig names, A to Z, each once (for a column that names one)."""
    names: set[str] = set()
    for attr in ("sources", "scenes"):
        for item in getattr(collection, attr, None) or ():
            name = str(getattr(item, "name", "") or "").strip()
            if name:
                names.add(name)
    return sorted(names, key=str.lower)


def _fill_names(box: QComboBox, names: list[str]) -> None:
    """A leaf column's names, put in once, keeping what's typed."""
    if box.count() or not names:
        return
    typed = box.currentText()
    box.blockSignals(True)
    box.addItems(names)
    box.setEditText(typed)
    box.blockSignals(False)


class _NamesOnUse(QObject):
    """Puts a leaf column's names in the first time its box is clicked or typed in."""

    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        if event.type() in (QEvent.Type.MouseButtonPress, QEvent.Type.FocusIn, QEvent.Type.KeyPress):
            box = watched if isinstance(watched, QComboBox) else watched.parent()
            if isinstance(box, QComboBox):
                _fill_names(box, list(box.property("names") or ()))
        return False


_NAMES_ON_USE = _NamesOnUse()


class _Row(QWidget):
    removed = Signal(object)
    changed = Signal()

    def __init__(self, columns: tuple, parts: list[str], names: list[str], field_style: str, widths: list[int],
                 stacked: bool = False, at: list[int] | None = None):
        """stacked: too many parts for one line beside the Preview: each row is a framed block, the first two parts
        on its top line and the rest under them, each with its name over its box."""
        super().__init__()
        self.stacked = stacked
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)  # never squeezed: the table scrolls
        if stacked:
            self.setObjectName("tableRow")
            self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
            self.setStyleSheet(f"#tableRow {{ background: {theme.FIELD}; border: 1px solid {theme.FIELD_EDGE};"
                               " border-radius: 12px; }")
            outer = QVBoxLayout(self)
            outer.setContentsMargins(10, 8, 10, 10)
            outer.setSpacing(8)
            top, bottom = QHBoxLayout(), QHBoxLayout()
            top.setSpacing(8)
            bottom.setSpacing(8)
            outer.addLayout(top)
            outer.addLayout(bottom)
            # (Petal 12-24) with as many parts below as above, or more, the two lines share column edges: the
            # lower line's last parts sit under the top's (Reward under Effect), any extra share the first column
            up_top_n = min(3, (len(columns) + 1) // 2)
            under = len(columns) - up_top_n
            grid = QGridLayout() if under >= up_top_n else None
            if grid is not None:
                outer.removeItem(top)
                outer.removeItem(bottom)
                grid.setHorizontalSpacing(6)  # (1024 px: the settings column is 570 wide, every pixel counts)
                grid.setVerticalSpacing(8)
                outer.addLayout(grid)
                first = QHBoxLayout()
                first.setSpacing(6)
                grid.addLayout(first, 1, 0)
        else:
            grid = None
            line = QHBoxLayout(self)
            line.setContentsMargins(0, 0, 0, 0)
            line.setSpacing(8)
        self.boxes: list[QWidget] = []
        self.at = list(range(len(columns))) if at is None else at  # which part of the line each box holds
        self.saved = list(parts)  # parts this table has no column for (here) are kept as they were
        # (Thyme) half on each line: six parts, three and three, fit a step; never more than three on top (12-24: seven
        # parts put four up there and cut the name to "Freeze Fr" at 1024 px)
        up_top = min(3, (len(columns) + 1) // 2)
        for i, (title, kind, extra) in enumerate(columns):
            value = parts[self.at[i]] if self.at[i] < len(parts) else ""
            if kind == "number":
                least, most, default = extra
                box = QSpinBox()
                box.setRange(least, most)
                box.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
                box.setAlignment(Qt.AlignmentFlag.AlignCenter)
                from sprigcast.app.leaf_pops import NUMBER_STYLE

                box.setStyleSheet(NUMBER_STYLE)  # the app's number box: bright bold digits on the dark field
                box.setMinimumHeight(34)
                try:
                    box.setValue(int(float(value)))
                except (TypeError, ValueError):
                    box.setValue(default)
                box.valueChanged.connect(self.changed)
            elif kind == "reward":
                from sprigcast.app.card import ElideCombo

                box = combo(9, ElideCombo)  # (a long reward name ends in "…", its whole name on hover)
                place, none = extra
                from sprigcast import community

                for key, label in community.reward_choices(place):
                    box.addItem(tt(label) if not key else str(label), key or none)
                at = box.findData(value or none)
                if at < 0:  # picked while another account was signed in, or not read from Twitch yet
                    box.addItem(tt("A Reward Not Listed"), value)
                    at = box.count() - 1
                box.setCurrentIndex(at)
                if not value:  # left as it was, a line from before the column stays empty: its plugin fills it in
                    box.setProperty("as_was", at)

                def tip(_=0, b=box, none=none) -> None:  # its whole name, or what to do while none is picked
                    b.setToolTip(b.currentText() if b.currentData() not in ("", none) else
                                 tr("Make rewards in Tools › Chat › Rewards, then pick one here."))
                box.currentIndexChanged.connect(tip)
                tip()
                box.currentIndexChanged.connect(self.changed)
                from sprigcast.app import shown_places

                shown_places.lock(box, place)
            elif kind in ("choice", "leaf"):
                from sprigcast.app.card import ElideCombo

                # (a list read as it opens, named by its plugin: TikTok gifts) a long name ends in "…", whole on hover
                box = combo(9, ElideCombo) if callable(extra) else combo(9)
                if kind == "choice":
                    from sprigcast.app.card import SHORT_ROLE

                    for key, label, *short in (extra() if callable(extra) else extra):
                        box.addItem(str(label) if callable(extra) else tt(label), key)
                        if short:  # (a gift's name without its coins, for the closed box when the label won't fit)
                            box.setItemData(box.count() - 1, short[0], SHORT_ROLE)
                    if callable(extra):
                        box.currentTextChanged.connect(box.setToolTip)
                    at = box.findData(value.strip().lower())
                    if at < 0 and callable(extra) and value.strip():
                        box.addItem(value.strip(), value.strip().lower())
                        at = box.count() - 1
                    box.setCurrentIndex(max(0, at))
                    if self.at[i] >= len(parts) and (i == len(columns) - 1 or self.at[i] != i):
                        # a last column the line never had (Punishments' Extension): left alone, the line stays as it was
                        box.setProperty("as_was", box.currentIndex())
                    box.currentIndexChanged.connect(self.changed)
                else:  # a leaf or sprig of the garden, or a name typed in (added later)
                    box.setEditable(True)
                    # Its width is set by the table: Qt sizing it to its longest of the garden's few hundred names,
                    # every row, held Punishments' pop-up a second as it opened (Dew, V1 build 11 on the PC)
                    box.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
                    box.setMinimumContentsLength(6)
                    # the names go in when its list first opens: a few hundred items in each row's box, moved
                    # with the card as the pop-up is put together, were most of that second
                    box.setProperty("names", names)
                    box.installEventFilter(_NAMES_ON_USE)
                    box.lineEdit().installEventFilter(_NAMES_ON_USE)
                    box.setEditText(value)
                    if extra:
                        box.lineEdit().setPlaceholderText(tr(extra))
                    box.editTextChanged.connect(self.changed)
            else:
                box = QLineEdit(value)
                if field_style:
                    box.setStyleSheet(field_style)
                if extra:
                    box.setPlaceholderText(tr(extra))
                box.setCursorPosition(0)
                box.textChanged.connect(self.changed)
            box.setAccessibleName(tt(title))
            self.boxes.append(box)
            if stacked:
                cell = QVBoxLayout()
                cell.setSpacing(4)
                name = QLabel(tt(title))
                name.setStyleSheet(f"color: {theme.LABEL}; font-weight: 700; background: transparent;")
                if grid is not None and i == up_top - 1:
                    # (1024 px) the trash rides on the last name's line, so its column goes to the lists
                    head = QHBoxLayout()
                    head.setSpacing(4)
                    head.addWidget(name, 1)
                    cell.addLayout(head)
                    trash_at = head
                else:
                    cell.addWidget(name)
                cell.addWidget(box)
                # (12-24, 1024 px) a typed name takes twice a list's share, so "Freeze Frame" reads whole
                stretch = 0 if kind == "number" else 1 if kind in ("choice", "leaf", "reward") else 2
                if grid is not None:
                    if isinstance(box, QComboBox) and not box.isEditable():
                        box.setMinimumContentsLength(8)  # its column's share is wider: this only lets it fit 1024 px
                    if i < up_top:
                        grid.addLayout(cell, 0, i)
                        grid.setColumnStretch(i, 1)  # even columns: the lists get room for "Freeze Frame"
                    elif (col := up_top - (len(columns) - i)) > 0:
                        grid.addLayout(cell, 1, col)
                    else:
                        first.addLayout(cell, stretch)
                else:
                    (top if i < up_top else bottom).addLayout(cell, stretch)
                if kind == "number":
                    box.setFixedWidth(NUMBER_WIDTH + 12)
                continue
            if widths[i]:
                box.setFixedWidth(widths[i])
            line.addWidget(box, 0 if widths[i] else 1)
        from sprigcast.app import icons

        trash = QPushButton()
        trash.setIcon(QIcon(icons.pixmap("pack:trash", theme.BAD, 17, 2.0)))
        trash.setIconSize(QSize(17, 17))
        trash.setFixedSize(TRASH, TRASH)
        trash.setStyleSheet(theme.BARE_ICON_STYLE)
        trash.setToolTip(tt("Remove"))
        trash.setAccessibleName(tt("Remove"))
        trash.setCursor(Qt.CursorShape.PointingHandCursor)
        trash.setAutoDefault(False)
        trash.clicked.connect(lambda: self.removed.emit(self))
        if stacked and grid is not None:
            trash.setFixedSize(TRASH - 8, TRASH - 8)
            trash_at.addWidget(trash)
        elif stacked:
            top.addWidget(trash, 0, Qt.AlignmentFlag.AlignBottom)
        else:
            line.addWidget(trash)

    def parts(self) -> list[str]:
        out = []
        for box in self.boxes:
            if isinstance(box, QSpinBox):
                out.append(str(box.value()))
            elif isinstance(box, QComboBox) and box.isEditable():
                out.append(box.currentText().strip())
            elif isinstance(box, QComboBox) and box.property("as_was") == box.currentIndex():
                out.append("")
            elif isinstance(box, QComboBox):
                out.append(str(box.currentData() or ""))
            else:
                out.append(box.text().strip())
        return out

    def line(self) -> str:
        parts = self.saved + [""] * (max(self.at) + 1 - len(self.saved))  # (a TikTok gift saved on Windows, opened on
        for at, part in zip(self.at, self.parts()):  # a Mac: it stays)
            parts[at] = part
        while len(parts) > 1 and not parts[-1] and self.as_was(len(parts) - 1):
            parts.pop()  # a Reward left empty as it was: the line comes out as it went in
        return " | ".join(parts) if parts and parts[0] else ""  # a row with no name isn't kept

    def as_was(self, at: int) -> bool:
        """This part has no box here, or its box was empty when the line opened."""
        if at not in self.at:
            return True
        box = self.boxes[self.at.index(at)]
        return isinstance(box, QComboBox) and box.property("as_was") is not None


class _RowsScroll(QScrollArea):
    """The rows. It asks for room for up to SHOW_ROWS of them and can give up all but one: a short screen, or more
    rows than that, and the rows scroll here at their own height instead of being squeezed."""

    def __init__(self, holder: QWidget, rows: list) -> None:
        super().__init__()
        self._rows = rows
        self.setWidget(holder)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setStyleSheet(theme.CLEAR_SCROLL)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)

    show_rows = SHOW_ROWS  # a short screen's pop-up asks for fewer (plugin_steps._short_screen_rows)

    def _tall(self, count: int) -> int:
        rows = self._rows[:count]
        if not rows:
            return 0
        spacing = self.widget().layout().spacing()
        return sum(r.sizeHint().height() for r in rows) + spacing * (len(rows) - 1)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(self.widget().sizeHint().width() + self._bar(), self._tall(self.show_rows))

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        # (user 2026-12-19, Punishments' Exercises: the second row cut in half) every row up to SHOW_ROWS shows whole;
        # past that the rows scroll, never a row cut part way
        return QSize(self.widget().minimumSizeHint().width() + self._bar(), self._tall(self.show_rows))

    def _bar(self) -> int:
        """Room for the up-down scroll bar when it shows, so it never covers a row's right edge (1024 px)."""
        bar = self.verticalScrollBar()
        return bar.sizeHint().width() if bar.isVisible() else 0


class TableEditor(QWidget):
    """Column names, the rows, then the green Add tile. text() is the plugin's own one-line-each list."""

    textChanged = Signal(str)  # noqa: N815 (Qt's name, so the form treats it like a text box)

    def __init__(self, text: str, columns: tuple, collection: Any = None, field_style: str = "",
                 add_tip: str = "Add a row", parent: QWidget | None = None, gone=(), ready_row: bool = True):
        """ready_row: an empty table opens with one row to fill in. False when that row would read as if something
        were set (Acorn Toss's gifts: "None, Acorn")."""
        super().__init__(parent)
        self.ready_row = ready_row
        self.head_names: list[QLabel] = []  # the columns' names, hidden while there's no row under them
        columns = [(i, tuple(c)) for i, c in enumerate(columns)]
        columns = [(c[3] if len(c) > 3 else i, c) for i, c in columns]
        columns = [(at, c) for at, c in columns if _place_of(c) not in gone]
        self.at = [at for at, _c in columns]
        self.columns = tuple(c[:3] for _at, c in columns)
        self.field_style = field_style
        self.names = leaf_names(collection)
        # numbers and fixed lists keep a set width; text and leaf names share what's left
        self.widths = [NUMBER_WIDTH if kind == "number" else 118 if kind in ("choice", "leaf", "reward") else 0
                       for _t, kind, _e in self.columns]
        if all(self.widths):  # (Critter Faces' Filter Rewards) only lists: they share the line, so long names show whole
            self.widths = [0 if kind != "number" else w for w, (_t, kind, _e) in zip(self.widths, self.columns)]
        self.stacked = len(self.columns) > STACK_OVER
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(8)
        head = QHBoxLayout()
        head.setSpacing(8)
        for (title, _kind, _extra), width in zip(self.columns, self.widths):
            name = QLabel(tt(title))
            name.setStyleSheet(f"color: {theme.LABEL}; font-weight: 700; background: transparent;")
            if width:
                name.setFixedWidth(width)
                name.setAlignment(Qt.AlignmentFlag.AlignCenter)
            head.addWidget(name, 0 if width else 1)
            self.head_names.append(name)
        head.addSpacing(TRASH)
        if not self.stacked:  # a stacked row names each part over its own box
            box.addLayout(head)
        else:
            for i in reversed(range(head.count())):
                widget = head.itemAt(i).widget()
                if widget is not None:
                    widget.deleteLater()
            self.head_names = []
        self.rows: list[_Row] = []
        self._later: list[list[str]] = []  # rows still to make (their parts), after the ones made
        holder = QWidget()
        self.rows_box = QVBoxLayout(holder)
        self.rows_box.setContentsMargins(0, 0, 0, 0)
        self.rows_box.setSpacing(8)
        self.rows_box.addStretch(1)  # rows sit at the top when the table has more room than they need
        self.rows_scroll = _RowsScroll(holder, self.rows)
        box.addWidget(self.rows_scroll, 1)
        from sprigcast.app.pngtuber_dialog import _add_tile

        self.add = _add_tile(add_tip)
        self.add.clicked.connect(lambda: (self._all_rows(), self._add_row([], focus=True)))
        self.add.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        box.addWidget(self.add, 0, Qt.AlignmentFlag.AlignLeft)
        self.setText(text)

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        """Never shorter than its whole rows (up to SHOW_ROWS) and the Add tile under them: squeezed, the tile was
        drawn a few pixels tall under the last row."""
        least = super().minimumSizeHint()
        box = self.layout()
        tall = self.rows_scroll.minimumSizeHint().height() + box.spacing() + self.add.sizeHint().height()
        if not self.stacked:
            tall += box.spacing() + max((box.itemAt(0).sizeHint().height() if box.count() else 0), 0)
        return QSize(max(least.width(), self.rows_scroll.minimumSizeHint().width()), max(least.height(), tall))

    def _add_row(self, parts: list[str], focus: bool = False) -> None:
        row = _Row(self.columns, parts, self.names, self.field_style, self.widths, self.stacked, self.at)
        row.removed.connect(self._remove)
        row.changed.connect(lambda: self.textChanged.emit(self.text()))
        self.rows.append(row)
        self.rows_box.insertWidget(self.rows_box.count() - 1, row)  # above the stretch
        if focus:
            row.boxes[0].setFocus()
            self.textChanged.emit(self.text())
        self._fit()
        if focus:  # the new row in view, once the table has its new size
            QTimer.singleShot(0, self, lambda r=row: self.rows_scroll.ensureWidgetVisible(r, 0, 0))

    def _remove(self, row: _Row) -> None:
        self.rows.remove(row)
        row.setParent(None)
        row.deleteLater()
        self.textChanged.emit(self.text())
        self._fit()

    def _fit(self) -> None:
        if not self.ready_row:
            for name in self.head_names:
                name.setVisible(bool(self.rows))
            self.rows_scroll.setVisible(bool(self.rows))
        self.rows_scroll.updateGeometry()
        top = self.window()
        if top is not None and top is not self and top.isVisible():
            # a settings pop-up grows in place (its top stays put) and keeps its new size for every tab
            QTimer.singleShot(0, top, getattr(top, "_fit_in_place", top.adjustSize))

    def text(self) -> str:
        lines = [r.line() for r in self.rows] + [" | ".join(parts) for parts in self._later]
        return "\n".join(line for line in lines if line)

    def _more_rows(self) -> None:
        """Make the next few rows still to make (a fresh setText may have emptied the list since)."""
        for parts in self._later[:LATER_ROWS]:
            self._add_row(parts)
        del self._later[:LATER_ROWS]
        if self._later:
            QTimer.singleShot(0, self, self._more_rows)

    def _all_rows(self) -> None:
        """Every row made now (before one is added at the end, or a row is looked at)."""
        later, self._later = self._later, []
        for parts in later:
            self._add_row(parts)

    def setText(self, text: str) -> None:  # noqa: N802
        for row in list(self.rows):
            row.setParent(None)
            row.deleteLater()
        self.rows.clear()  # the same list the scroll counts
        self._later = []
        for raw in str(text or "").splitlines():
            parts = [p.strip() for p in raw.split("|")]
            if parts and parts[0]:
                if len(self.rows) < FIRST_ROWS:
                    self._add_row(parts)
                else:
                    self._later.append(parts)
        if self._later:
            QTimer.singleShot(0, self, self._more_rows)
        if not self.rows:
            if self.ready_row:
                self._add_row([])
            else:
                self._fit()
