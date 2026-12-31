"""The header's garden chip opens this (Petal's Build pop-ups s14, user OK 2026-12-22 2:56 PM CT): everything about
gardens and paths in one drop-down, two columns.

    GARDENS  Your Blooms and Sprigs          | PATHS  Places and Quality
    ✓ Main                                   | ✓ Main
      Cozy Nights                  ✎ ⋯       |   Weekend 1080p
    ---------------------------------------- | ------------------------------
    + New Garden…                            | ⚡ Set Up for This PC
    ↓ Import      File · OBS · Streamlabs ›  | + New Path…
    ⌕ Missing Files…             All There   | ↓ Import or Export ›
                                             |   Paths lock while you're live.

A row's ✎ renames it where it is, its ⋯ opens Duplicate, Export, Earlier Versions, Show File and Remove beside the panel.
The ≡ menu bar's Gardens and Paths menus stay as they are. Every change goes through GardenControl, as before."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QObject, QPoint, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget, QWidgetAction

from sprigcast.app import icons, theme
from sprigcast.core.lang import tr, tt
from sprigcast.app.terms import COLLECTION, COLLECTIONS, PROFILE, PROFILES, cap

if TYPE_CHECKING:
    from sprigcast.app.gardens_menu import GardenControl

ROW_TALL = 34  # (0.8 flat, Petal pc-08 set 2) flat menu rows
COLUMN_WIDE = 330
BAR_TALL = 36  # a column's tinted title bar
EDGE_LEFT = 14  # the bar's words and the foot rows' icons: one left edge
NAME_LEFT = 38  # names, after the foot rows' icon column


class _Missing(QObject):
    done = Signal(int)


def _menu_row_style(name: str, current: bool = False) -> str:
    """(0.8 flat) a flat line edge to edge: the one in use raised, the one under the mouse in the gray pick."""
    return (f"#{name} {{ background: {theme.RAISED if current else 'transparent'}; border: none; border-radius: 0px; }}"
            f"#{name}:hover {{ background: {theme.SELECT_BG}; }}")


class GardenRow(QFrame):
    """One garden or path: ✓ and bold when it's the one in use; on hover, ✎ (rename here) and ⋯ (its other jobs)."""

    def __init__(self, panel: GardensPanel, kind: str, entry, current: bool, locked: bool):
        super().__init__()
        self.panel, self.kind, self.entry, self.current = panel, kind, entry, current
        self.setObjectName("gardenRow")
        self.setStyleSheet(_menu_row_style("gardenRow", current))
        self.setFixedHeight(ROW_TALL)
        self.setEnabled(not locked or current)
        if not locked or current:
            self.setCursor(Qt.CursorShape.PointingHandCursor)
        row = QHBoxLayout(self)
        row.setContentsMargins(NAME_LEFT, 0, 8, 0)
        row.setSpacing(10)
        self.name = QLabel(entry.name)
        weight = 700 if current else 600
        self.name.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: {weight}; font-size: 14px; background: transparent;")
        self.name.setMinimumWidth(40)
        row.addWidget(self.name, 1)
        self.edit = QLineEdit(entry.name)
        self.edit.setStyleSheet(f"QLineEdit {{ background: {theme.FIELD}; color: {theme.TEXT_BRIGHT}; border: 1px solid"
                                f" {theme.ACCENT}; border-radius: 8px; padding: 3px 8px; font-weight: 700; }}")
        self.edit.hide()
        self.edit.returnPressed.connect(self._rename_done)
        self.edit.editingFinished.connect(self._rename_left)
        row.addWidget(self.edit, 1)
        self.pen = self._tool("pencil", "Rename", tile=True)
        self.pen.clicked.connect(self.start_rename)
        self.more = self._tool("more", "More", tile=False)
        self.more.clicked.connect(lambda: panel.row_menu(self))
        row.addWidget(self.pen)
        row.addWidget(self.more)
        # (Petal) the picked ✓ sits on the right like every SprigCast menu; ✎ and ⋯ take its place on hover
        self.tick = QLabel("✓" if current else "")
        self.tick.setFixedSize(30, 30)
        self.tick.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.tick.setStyleSheet(f"color: {theme.ACCENT}; font-weight: 900; font-size: 14px; background: transparent;")
        row.addWidget(self.tick)
        self._hover(False)

    def _tool(self, icon: str, tip: str, tile: bool) -> QPushButton:
        button = QPushButton()
        button.setFixedSize(30, 30)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setToolTip(tt(tip))
        button.setAccessibleName(f"{tt(tip)} {self.entry.name}")
        if tile:  # (Petal) a yellow tile, like Rename everywhere else
            button.setIcon(icons.press_tile_icon(icon, "yellow", 26))
            button.setIconSize(button.size() - button.size() / 8)
            button.setStyleSheet(theme.BARE_ICON_STYLE)
        else:  # ⋯, drawn as words: crisp at every scale
            button.setText("⋯")
            button.setStyleSheet(theme.BARE_ICON_STYLE + f"QPushButton {{ color: {theme.TEXT_BRIGHT}; font-size: 20px;"
                                 " font-weight: 900; padding: 0 0 6px 0; }")
        return button

    def _hover(self, on: bool) -> None:
        editing = self.edit.isVisible()
        self.pen.setVisible(on and not editing and self.isEnabled())
        self.more.setVisible((on or self.panel.menu_for is self) and not editing and self.isEnabled())
        self.tick.setVisible(not (self.pen.isVisibleTo(self) or self.more.isVisibleTo(self)))

    def enterEvent(self, event) -> None:  # noqa: N802
        super().enterEvent(event)
        self._hover(True)

    def leaveEvent(self, event) -> None:  # noqa: N802
        super().leaveEvent(event)
        self._hover(False)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        super().mouseReleaseEvent(event)
        if event.button() == Qt.MouseButton.LeftButton and self.isEnabled() and not self.edit.isVisible():
            self.panel.pick(self.kind, self.entry.id)

    # Rename in place

    def start_rename(self) -> None:
        self.name.hide()
        self.edit.setText(self.entry.name)
        self.edit.show()
        self._hover(False)
        self.edit.setFocus()
        self.edit.selectAll()

    def _rename_done(self) -> None:
        name = self.edit.text().strip()
        self._stop_rename()
        if name and name != self.entry.name:
            self.panel.rename(self.kind, self.entry, name)

    def _rename_left(self) -> None:
        if self.edit.isVisible() and not self.edit.hasFocus():
            self._stop_rename()

    def _stop_rename(self) -> None:
        self.edit.hide()
        self.name.show()

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Escape and self.edit.isVisible():
            self._stop_rename()
            return
        super().keyPressEvent(event)


class FootRow(QFrame):
    """A job at a column's foot: its line icon, its words, a quiet note and › when it opens more."""

    def __init__(self, icon: str, words: str, note: str = "", more: bool = False, colour: str | None = None):
        super().__init__()
        self.setObjectName("gardenFoot")
        self.setStyleSheet(_menu_row_style("gardenFoot"))
        self.setFixedHeight(ROW_TALL)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.act = None
        row = QHBoxLayout(self)
        row.setContentsMargins(EDGE_LEFT, 0, EDGE_LEFT, 0)
        row.setSpacing(NAME_LEFT - EDGE_LEFT - 18)
        mark = QLabel()
        ink = colour or theme.MUTED
        from sprigcast.app import icon_pack

        mark.setPixmap(icons.icon(f"pack:{icon}" if icon in icon_pack.PATHS else icon, ink, 16).pixmap(16, 16))
        mark.setStyleSheet("background: transparent;")
        mark.setFixedWidth(18)
        row.addWidget(mark)
        self.words = QLabel(tt(words))
        self.words.setStyleSheet(f"color: {colour or theme.TEXT_BRIGHT}; font-weight: 600; font-size: 14px; background: transparent;")
        row.addWidget(self.words, 1)
        self.note = QLabel(tt(note) if note else "")
        self.note.setStyleSheet(f"color: {theme.LABEL}; font-weight: 600; font-size: 12px; background: transparent;")
        row.addWidget(self.note)
        if more:
            arrow = QLabel("›")
            arrow.setStyleSheet(f"color: {theme.LABEL}; font-weight: 800; font-size: 16px; background: transparent;")
            row.addWidget(arrow)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        super().mouseReleaseEvent(event)
        if event.button() == Qt.MouseButton.LeftButton and self.act is not None:
            self.act(self)


class _Line(QWidget):
    """(0.8 flat) a 1 px line edge to edge between the rows and the foot (and between the columns, standing)."""

    def __init__(self, standing: bool = False):
        super().__init__()
        self.standing = standing
        if standing:
            self.setFixedWidth(1)
        else:
            self.setFixedHeight(1)

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(theme.PANE_LINE))
        p.end()


class GardensPanel(QWidget):
    """The two columns, made afresh each time the chip's menu opens (so they always show what's there now)."""

    def __init__(self, control: GardenControl, menu):
        super().__init__()
        self.control, self.menu = control, menu
        self.menu_for: GardenRow | None = None
        self.setObjectName("gardensPanel")
        self.setStyleSheet("#gardensPanel { background: transparent; }")
        self.rows: dict[str, list[GardenRow]] = {"garden": [], "path": []}
        self.foots: dict[str, FootRow] = {}
        both = QHBoxLayout(self)
        both.setContentsMargins(0, 0, 0, 0)  # (0.8 flat) bars and lines reach the panel's edge
        both.setSpacing(0)
        both.addWidget(self._column("garden"))
        both.addWidget(_Line(standing=True))
        both.addWidget(self._column("path"))
        self._count_missing()

    def _column(self, kind: str) -> QWidget:
        shelf = self.control.shelf
        column = QWidget()
        column.setObjectName("gardensColumn")
        column.setStyleSheet("#gardensColumn { background: transparent; }")
        column.setFixedWidth(COLUMN_WIDE)
        col = QVBoxLayout(column)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(0)
        # (0.8 flat, Petal pc-08 set 2) a tinted title bar: the name, then what it holds, over a line
        bar = QFrame()
        bar.setObjectName("gardensBar")
        corner = "top-left" if kind == "garden" else "top-right"  # the menu's own round corner
        bar.setStyleSheet(f"#gardensBar {{ background: {theme.PANE_TITLE}; border: none; border-bottom: 1px solid"
                          f" {theme.PANE_LINE}; border-{corner}-radius: 11px; }}")
        bar.setFixedHeight(BAR_TALL)
        head = QHBoxLayout(bar)
        head.setContentsMargins(EDGE_LEFT, 0, EDGE_LEFT, 0)
        head.setSpacing(8)
        title = QLabel(cap(COLLECTIONS if kind == "garden" else PROFILES))
        title.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 800; font-size: 14px; background: transparent;")
        head.addWidget(title)
        what = QLabel(tt("Your Blooms and Sprigs" if kind == "garden" else "Places and Quality"))
        what.setStyleSheet(f"color: {theme.LABEL}; font-weight: 600; font-size: 12px; background: transparent;")
        head.addWidget(what)
        head.addStretch(1)
        col.addWidget(bar)
        entries = shelf.gardens() if kind == "garden" else shelf.paths()
        current = (shelf.garden() if kind == "garden" else shelf.path()).id
        locked = kind == "path" and self.control.busy()
        for entry in entries:
            row = GardenRow(self, kind, entry, entry.id == current, locked)
            self.rows[kind].append(row)
            col.addWidget(row)
        col.addWidget(_Line())
        if kind == "garden":
            self._foot(col, "new", "add", tr("New {value}…", value=cap(COLLECTION)), lambda _r: self._later(
                lambda: self.control._ask_new("garden", copy=False)))
            self._foot(col, "import", "in", "Import", self._imports, note="File · OBS · Streamlabs", more=True)
            self._foot(col, "missing", "search", "Missing Files…", lambda _r: self._later(self.control.show_missing),
                       note="Looking…")
        else:
            from sprigcast.app.wizard import SET_UP

            self._foot(col, "setup", "bolt", SET_UP, lambda _r: self._later(self.control.w.open_optimizer),
                       colour=theme.WARN)
            self._foot(col, "new_path", "add", tr("New {value}…", value=cap(PROFILE)), lambda _r: self._later(
                lambda: self.control._ask_new("path", copy=False)))
            self._foot(col, "path_io", "in", "Import or Export", self._path_io, more=True)
            note = QLabel(tr("{value} lock while you're live.", value=cap(PROFILES)))  # (Petal) hints are sentences
            note.setStyleSheet(f"color: {theme.LABEL}; font-weight: 600; font-size: 12px; background: transparent;"
                               f" padding: 8px {EDGE_LEFT}px 6px {EDGE_LEFT}px;")
            col.addWidget(note)
        col.addStretch(1)
        col.addSpacing(6)  # the last row's pick stays clear of the menu's round bottom corners
        return column

    def _foot(self, col, key: str, icon: str, words: str, act, note: str = "", more: bool = False,
              colour: str | None = None) -> None:
        row = self.foots[key] = FootRow(icon, words, note, more, colour)
        row.act = act
        col.addWidget(row)

    # Doing

    def _later(self, job) -> None:
        """After the menu has closed: a window opened from a closing menu could lose its first click."""
        self.menu.close()
        QTimer.singleShot(0, self.control.w, job)

    def pick(self, kind: str, entry_id: str) -> None:
        self._later(lambda: self.control._pick(kind, entry_id))

    def rename(self, kind: str, entry, name: str) -> None:
        problem = self.control.do(kind, "rename", entry.id, name)
        if problem:
            self._later(lambda: self.control._report(problem))
            return
        entry_now = self.control.shelf.find(kind, entry.id)
        for row in self.rows[kind]:
            if row.entry.id == entry.id:
                row.entry = entry_now
                row.name.setText(entry_now.name)

    def _beside(self, sub, anchor: QWidget, kind: str) -> None:
        """A menu beside the panel, never over the other column: Gardens' to its left, Paths' to its right."""
        panel = self.menu.geometry()
        y = anchor.mapToGlobal(QPoint(0, 0)).y()
        sub.adjustSize()
        x = panel.left() - sub.sizeHint().width() + 4 if kind == "garden" else panel.right() - 4
        screen = self.screen().availableGeometry() if self.screen() is not None else None
        if screen is not None and kind == "garden" and x < screen.left():
            x = panel.right() - 4
        sub.popup(QPoint(x, y))

    def _imports(self, row: FootRow) -> None:
        from sprigcast.app.menu_look import V1Menu

        sub = V1Menu("", self)
        sub.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.control.fill_imports(sub)
        for action in sub.actions():  # each runs once the panel has closed
            action.triggered.connect(lambda _=False: self.menu.close())
        self._beside(sub, row, "garden")

    def _path_io(self, row: FootRow) -> None:
        from sprigcast.app.menu_look import V1Menu, line_icon

        sub = V1Menu("", self)
        sub.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        sub.addAction(line_icon("in"), tt("Import…")).triggered.connect(
            lambda: self._later(lambda: self.control._import("path")))
        sub.addAction(line_icon("out"), tt("Export…")).triggered.connect(
            lambda: self._later(lambda: self.control._export("path")))
        self._beside(sub, row, "path")

    def row_menu(self, row: GardenRow) -> None:
        """⋯: Duplicate…, then the one in use's Export, Earlier Versions and Show File, then Remove (red; the one in
        use can't go)."""
        from sprigcast.app.menu_look import V1Menu, danger, line_icon

        control, kind, entry = self.control, row.kind, row.entry
        sub = V1Menu("", self)
        sub.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        if hasattr(sub, "heading"):
            sub.heading(entry.name.upper())
        sub.addAction(line_icon("copy"), tt("Duplicate…")).triggered.connect(
            lambda: self._later(lambda: self._duplicate(kind, entry)))
        if row.current and kind == "garden":
            exports = V1Menu(tt("Export"), sub)
            exports.setIcon(line_icon("out"))
            exports.addAction(tt("Just the {COLLECTION}…", COLLECTION=COLLECTION)).triggered.connect(
                lambda: self._later(lambda: control._export("garden")))
            exports.addAction(tt("With its files…")).triggered.connect(lambda: self._later(control._export_pack))
            sub.addMenu(exports)
            earlier = V1Menu(tt("Earlier Versions"), sub)
            earlier.setIcon(line_icon("refresh"))
            earlier.aboutToShow.connect(lambda: control._fill_earlier(earlier))
            earlier.triggered.connect(lambda _a: self.menu.close())
            sub.addMenu(earlier)
            sub.addAction(line_icon("folder"), tt("Show File")).triggered.connect(
                lambda: self._later(control.w._show_garden_file))
        elif row.current:
            sub.addAction(line_icon("out"), tt("Export…")).triggered.connect(
                lambda: self._later(lambda: control._export(kind)))
        sub.addSeparator()
        remove = danger(sub.addAction(line_icon("trash"), tt("Remove")))
        if row.current:
            remove.setEnabled(False)
            remove.setToolTip(tr("It's in use: switch to another first"))
            sub.setToolTipsVisible(True)
        remove.triggered.connect(lambda: self._later(lambda: self._remove(kind, entry)))
        self.menu_for = row
        sub.aboutToHide.connect(lambda: (setattr(self, "menu_for", None), row._hover(row.underMouse())))
        self._beside(sub, row, kind)

    def _duplicate(self, kind: str, entry) -> None:
        from sprigcast.core.gardens import ShelfError

        control = self.control
        name = control._ask_name(tr("Duplicate {name}", name=entry.name), f"{entry.name} copy")
        if name is None:
            return
        try:
            made = control._new(kind, name, entry)
        except ShelfError as exc:
            return control._report(str(exc))
        control._changed()
        control._report(control.switch(kind, made.id))

    def _remove(self, kind: str, entry) -> None:
        from PySide6.QtWidgets import QMessageBox

        from sprigcast.app import msgbox

        answer = msgbox.question(self.control.w, tr("SprigCast"), tr("Remove {name}?", name=entry.name), go=tt("Remove"))
        if answer == QMessageBox.StandardButton.Yes:
            self.control._report(self.control.do(kind, "remove", entry.id))

    def _count_missing(self) -> None:
        """Missing Files' note: All There, or how many, looked for on a worker as the panel opens."""
        from sprigcast.core import workers
        from sprigcast.core.gardens import absent, wanted_files

        found = _Missing()  # no parent: the worker may finish after the panel closed
        foot = self.foots["missing"]

        def say(count: int) -> None:
            try:
                foot.note.setText(tt("All There") if not count else tr("{n} Missing", n=count))
                if count:
                    foot.note.setStyleSheet(f"color: {theme.WARN}; font-weight: 700; font-size: 13px; background: transparent;")
            except RuntimeError:  # closed meanwhile
                pass

        found.done.connect(say, Qt.ConnectionType.QueuedConnection)
        self._found = found
        workers.run(lambda paths=wanted_files(self.control.w.collection): found.done.emit(len(absent(paths))),
                    name="missing files count")


def fill(control: GardenControl, menu) -> GardensPanel:
    """The chip's menu holds the panel alone."""
    menu.clear()
    # (0.8 flat, Petal's flat menu rule) one panel with one edge, radius 12: no padding, so the bars reach its edge
    flat = "QMenu { padding: 0px; border-radius: 12px; }"
    if flat not in menu.styleSheet():
        menu.setStyleSheet(menu.styleSheet() + flat)
    panel = GardensPanel(control, menu)
    action = QWidgetAction(menu)
    action.setDefaultWidget(panel)
    menu.addAction(action)
    return panel
