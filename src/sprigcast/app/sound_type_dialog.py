"""Types (V1, Petal's sound-types v1 / add v2 / rename v1, user OK 2026-12-02): one pop-up for every sound type.

    ╭ Types ──────────────────────────────────────────────── × ╮
    │ ╭ Types        [+] ╮  ╭ Sounds in ● Voice      2 picked ╮ │
    │ │ ● Browser      1 │  │ [ Find a sound               ]  │ │
    │ │ ● Voice    2  ✎  │  │ (Discord ✓) (Mic ✓)             │ │
    │ │ [name][●●●●] Save│  │ (Alerts)    (Desktop) ...       │ │
    │ ╰──────────────────╯  ╰─────────────────────────────────╯ │
    │ (Remove Voice)                          Cancel   [Save]   │
    ╰───────────────────────────────────────────────────────────╯

The left card lists the types; + adds one in place (name and color, then Save), and the pencil on the picked type
(or a double-click) renames or recolors it in place. The right card holds the picked type's sounds: a sound sits in
one type, so picking it moves it in, and taking it out sends it back to its own type (a mic to Voice), else Other.
Nothing is kept until the window's Save.
"""

from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QFontMetrics, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QAbstractButton,
    QButtonGroup,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from sprigcast.app import a11y
from sprigcast.app import icons, theme
from sprigcast.app.card import PILL_SHAPE, CardDialog
from sprigcast.app.card import section as card_section
from sprigcast.app.labels import literal
from sprigcast.app.sound_card import TYPE_COLORS
from sprigcast.core.lang import tr, tt


class _Swatch(QAbstractButton):
    """A round color to pick, ringed when picked (drawn: a styled button came out squashed)."""

    def __init__(self, colour: str):
        super().__init__()
        self.colour = colour
        self.setCheckable(True)
        self.setFixedSize(28, 28)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.isChecked():
            p.setPen(QPen(QColor(theme.TEXT_BRIGHT), 2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QRectF(1, 1, 26, 26))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(self.colour))
        p.drawEllipse(QRectF(5, 5, 18, 18))


PILL_TEXT_PX = 150  # a pill's room for its name: two pills side by side fit the 580 px window


# The sound pills' look (theme colors as they are now), set once on their holder: a style sheet on each of 60 pills cost a polish each when the
# window opened (PC 2026-11-21: Edit type took 600 ms to open with UI Automation listening).
def pill_style() -> str:
    sel = "#pillRows QPushButton"
    return (theme.button_style(14, "0px 12px", sel, extra="font-size: 12px; min-height: 28px; max-height: 28px;"
                                                          " text-align: left;")
            + f"{sel}:checked {{ background: {theme.SELECT_BG}; color: {theme.SELECT_TEXT};"
              f" border: 1px solid {theme.ACCENT}; }}")


_DOTS: dict[str, QIcon] = {}


def _dot(colour: str) -> QIcon:
    """A small colored dot (one per color, kept: 60 pills used to paint 60)."""
    if colour in _DOTS:
        return _DOTS[colour]
    pix = QPixmap(20, 20)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(colour))
    p.drawEllipse(QRectF(5, 5, 10, 10))
    p.end()
    _DOTS[colour] = QIcon(pix)
    return _DOTS[colour]



def _ringed(colour: str) -> QIcon:
    """The picked type's dot, ringed in the picked fill's text color so it never sinks into the fill (Light)."""
    pix = QPixmap(20, 20)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(QPen(QColor(theme.SELECT_TEXT), 2))
    p.setBrush(QColor(colour))
    p.drawEllipse(QRectF(4, 4, 12, 12))
    p.end()
    return QIcon(pix)


ROW_H = 34


class _TypeRow(QFrame):
    """A type in the left card: its dot, its name, how many sounds it has, and (picked) its pencil."""

    def __init__(self, dialog: "SoundTypeDialog", name: str):
        super().__init__()
        self.dialog = dialog
        self.name = name
        self.setObjectName("typeRow")
        self.setFixedHeight(ROW_H)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName(name)
        row = QHBoxLayout(self)
        row.setContentsMargins(14, 0, 10, 0)
        row.setSpacing(10)
        self.dot = QLabel()
        self.dot.setStyleSheet("background: transparent;")
        row.addWidget(self.dot)
        self.label = QLabel(literal(tr(name)))
        row.addWidget(self.label, 1)
        self.count = QLabel()
        row.addWidget(self.count)
        self.pencil = QPushButton()
        self.pencil.setIcon(icons.icon("pencil", theme.TEXT, 16))
        self.pencil.setFixedSize(26, 26)
        self.pencil.setStyleSheet(theme.BARE_ICON_STYLE)
        self.pencil.setToolTip(tr("Rename or recolor"))
        self.pencil.setAccessibleName(tr("Rename or recolor"))
        self.pencil.setCursor(Qt.CursorShape.PointingHandCursor)
        self.pencil.clicked.connect(lambda: dialog.start_edit(self.name))
        row.addWidget(self.pencil)

    def show_as(self, colour: str, count: int, picked: bool) -> None:
        self.dot.setPixmap((_ringed(colour) if picked else _dot(colour)).pixmap(20, 20))
        self.count.setText(str(count))
        text = theme.SELECT_TEXT if picked else theme.TEXT_BRIGHT
        self.label.setStyleSheet(f"color: {text}; font-weight: 700; font-size: 14px; background: transparent;")
        self.count.setStyleSheet(f"color: {text}; font-weight: 700; background: transparent;")
        self.setStyleSheet(f"#typeRow {{ background: {theme.SELECT_BG if picked else 'transparent'};"
                           " border-radius: 12px; }")
        self.pencil.setVisible(picked)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.dialog.select(self.name)

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.dialog.start_edit(self.name)


class _Editor(QFrame):
    """The in-place name and color box (add v2 / rename v1): a name, the colors, then Cancel and Save."""

    def __init__(self, dialog: "SoundTypeDialog"):
        super().__init__(dialog)  # (in no layout until a type is renamed: without a window it outlived each Types pop-up)
        self.dialog = dialog
        self.setObjectName("typeEditor")
        self.setStyleSheet(f"#typeEditor {{ background: transparent; border: 2px solid {theme.ACCENT};"
                           " border-radius: 14px; }")
        box = QVBoxLayout(self)
        box.setContentsMargins(14, 14, 14, 14)
        box.setSpacing(12)
        self.name = dialog.line_edit("Background, Friends, Ads…")
        self.name.setMaxLength(24)
        self.name.setAccessibleName(tr("Name"))
        self.name.returnPressed.connect(self._enter)
        self.name.textChanged.connect(lambda _t: self.check())
        box.addWidget(self.name)
        swatches = QHBoxLayout()
        swatches.setSpacing(2)
        self.colors = QButtonGroup(self)  # one color picked at a time
        names = theme.type_color_names()
        for key, colour in TYPE_COLORS.items():
            dot = _Swatch(colour)
            dot.setToolTip(names[key])
            dot.setAccessibleName(names[key])
            dot.key = key
            self.colors.addButton(dot)
            swatches.addWidget(dot)
        swatches.addStretch(1)
        box.addLayout(swatches)
        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        buttons.addStretch(1)
        self.cancel = QPushButton(tt("Cancel"))
        self.cancel.setStyleSheet(theme.button_style(14, "5px 12px", extra="font-size: 13px; font-weight: 700;") + theme.CANCEL_COLORS)
        self.cancel.clicked.connect(dialog.end_edit)
        self.save = QPushButton(tt("Save"))
        from sprigcast.app.card import SAVE_PILL

        self.save.setStyleSheet(SAVE_PILL)
        self.save.clicked.connect(dialog.save_edit)
        for button in (self.cancel, self.save):
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setAutoDefault(False)
            buttons.addWidget(button)
        box.addLayout(buttons)

    def _enter(self) -> None:
        if self.save.isEnabled():
            self.dialog.save_edit()

    def start(self, name: str, colour: str) -> None:
        self.name.setText(name)
        for dot in self.colors.buttons():
            dot.setChecked(dot.key == colour)
        self.check()

    def chosen_name(self) -> str:
        return " ".join(self.name.text().split())

    def chosen_colour(self) -> str:
        picked = self.colors.checkedButton()
        return picked.key if picked else "gray"

    def check(self) -> None:
        name = self.chosen_name()
        taken = {t["name"].casefold() for t in self.dialog.types if t["name"] != self.dialog.editing}
        self.save.setEnabled(bool(name) and name.casefold() not in taken)
        self.save.setToolTip((tr("A type has that name") if name and name.casefold() in taken else ""))


def _check_pill(name: str, icon: QIcon, parent: QWidget, metrics: QFontMetrics) -> QPushButton:
    """A sound to put in the type: its icon in its type's color, its name, and a ✓ at the right when it's in."""
    shown = metrics.elidedText(name, Qt.TextElideMode.ElideRight, PILL_TEXT_PX + 60)
    pill = QPushButton(icon, literal(shown), parent)
    pill.full_name = name
    pill.setCheckable(True)
    if shown != name:  # screen readers and UI Automation read the whole name
        pill.setAccessibleName(name)
        pill.setToolTip(name)
    tick = QLabel("✓", pill)
    tick.setObjectName("tick")
    tick.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    tick.hide()
    pill.tick = tick
    pill.toggled.connect(lambda on: tick.setVisible(on))
    return pill


class _Pills(QWidget):
    """The pills' holder: it keeps each pill's ✓ at its right edge."""

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        QTimer.singleShot(0, self, self.place_ticks)

    def place_ticks(self) -> None:
        for pill in self.findChildren(QPushButton):
            tick = getattr(pill, "tick", None)
            if tick is not None:
                tick.adjustSize()
                tick.move(pill.width() - tick.width() - 14, (pill.height() - tick.height()) // 2)


class SoundTypeDialog(CardDialog):
    """`types`: the garden's types ({"name", "color"}); `sounds`: (id, name, type[, source kind]) of every sound,
    A-Z; `current`: the type picked first; `add`: open with a new type's box ready."""

    def __init__(self, types: list[dict], sounds: list[tuple], current: str | None = None,
                 parent: QWidget | None = None, homes: dict[str, str] | None = None, add: bool = False):
        super().__init__("Types", parent, width=940)
        self.types = [dict(t) for t in types]
        self.sounds = [(s[0], s[1], s[2], s[3] if len(s) > 3 else "") for s in sounds]
        self.was = {sid: kind for sid, _n, kind, _k in self.sounds}
        self.kind_of = dict(self.was)  # {sound id: its type now}, changed as you pick
        self.homes = homes or {}  # {sound id: the type it would have on its own (a mic: Voice)}
        self.renamed: dict[str, str] = {}  # {name at open: name now}, for whatever followed the old name
        self.editing: str | None = None  # the type being renamed; "" while adding one
        names = [t["name"] for t in self.types]
        self.current = current if current in names else (names[0] if names else "")

        cards = QHBoxLayout()
        cards.setSpacing(16)
        left, lbox = card_section("", 6)
        left.setFixedWidth(300)
        top = QHBoxLayout()
        title = QLabel(tt("Types"))
        title.setObjectName("sectionTitle")
        title.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 800; font-size: {theme.SECTION_TITLE_PX}px;"
                            " background: transparent;")
        top.addWidget(title)
        top.addStretch(1)
        self.add_button = add_tile = QPushButton()  # the green Add tile in the card's title
        add_tile.setIcon(icons.press_tile_icon("add", theme.TOOL_TILES["add"], 26))
        add_tile.setIconSize(QSize(26, 26))
        add_tile.setFixedSize(30, 30)
        add_tile.setStyleSheet(theme.BARE_ICON_STYLE)
        add_tile.setToolTip(tt("Add type"))
        add_tile.setAccessibleName(tt("Add type"))
        add_tile.setCursor(Qt.CursorShape.PointingHandCursor)
        add_tile.clicked.connect(self.start_add)
        top.addWidget(add_tile)
        lbox.addLayout(top)
        lbox.addSpacing(6)
        self.rows_box = QVBoxLayout()
        self.rows_box.setSpacing(4)
        lbox.addLayout(self.rows_box)
        lbox.addStretch(1)
        self.editor = _Editor(self)
        self.editor.hide()
        self.rows: dict[str, _TypeRow] = {}
        cards.addWidget(left, 0)

        right, rbox = card_section("", 12)
        head = QHBoxLayout()
        head.setSpacing(8)
        self.sounds_in = QLabel()
        self.sounds_in.setObjectName("sectionTitle")
        self.sounds_in.setStyleSheet(title.styleSheet())
        head.addWidget(self.sounds_in)
        self.type_dot = QLabel()
        self.type_dot.setStyleSheet("background: transparent;")
        head.addWidget(self.type_dot)
        self.type_name = QLabel()
        self.type_name.setStyleSheet(title.styleSheet())
        head.addWidget(self.type_name)
        head.addStretch(1)
        self.picked = QLabel()
        self.picked.setStyleSheet(f"color: {theme.TEXT}; font-weight: 600; background: transparent;")
        head.addWidget(self.picked)
        rbox.addLayout(head)
        self.find = self.line_edit("Find a sound")
        self.find.setClearButtonEnabled(True)
        self.find.setAccessibleName(tr("Find a sound"))
        self.find.addAction(icons.icon("search", theme.TEXT, 14), QLineEdit.ActionPosition.LeadingPosition)
        a11y.name_field(self.find)  # (Dew, trial 3) its search and clear buttons named for screen readers
        self.find.textChanged.connect(lambda _t: self._lay_out())
        rbox.addWidget(self.find)
        holder = QWidget()
        holder.setObjectName("pillHolder")
        holder.setStyleSheet("#pillHolder { background: transparent; }")
        stack = QVBoxLayout(holder)  # the rows at the top, the room under them empty when Find shows a few
        stack.setContentsMargins(0, 0, 0, 0)
        rows_box = self.pill_box = _Pills()
        rows_box.setObjectName("pillRows")
        rows_box.setStyleSheet("#pillRows { background: transparent; }" + pill_style()
                               + f"#pillRows QLabel#tick {{ color: {theme.SELECT_TEXT}; font-weight: 800;"
                                 " background: transparent; }"
                               + "#pillRows QPushButton { font-size: 13px; font-weight: 700; min-height: 34px;"
                                 " max-height: 34px; }")
        rows_box.setCursor(Qt.CursorShape.PointingHandCursor)
        stack.addWidget(rows_box)
        stack.addStretch(1)
        self.grid = QGridLayout(rows_box)
        self.grid.setContentsMargins(0, 0, 4, 0)
        self.grid.setHorizontalSpacing(12)
        self.grid.setVerticalSpacing(10)
        self.grid.setColumnStretch(0, 1)
        self.grid.setColumnStretch(1, 1)
        self.none_found = QLabel(tr("No sound matches."))
        self.none_found.setStyleSheet(f"color: {theme.MUTED}; background: transparent;")
        self.none_found.hide()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)  # pills wrap instead
        scroll.setStyleSheet(theme.CLEAR_SCROLL)
        scroll.setWidget(holder)
        pill_rows = max(1, -(-len(self.sounds) // 2))
        scroll.setFixedHeight(max(5, min(7, pill_rows)) * 46)  # about seven rows show; more scroll down
        rbox.addWidget(scroll)
        rbox.addWidget(self.none_found)
        rbox.addStretch(1)
        cards.addWidget(right, 1)
        self.body.addLayout(cards)

        metrics = QFontMetrics(rows_box.font())
        self.ticks: dict[str, QPushButton] = {}
        for sid, name, _kind, source_kind in self.sounds:
            pill = _check_pill(name, QIcon(), rows_box, metrics)
            pill.source_kind = source_kind
            pill.clicked.connect(lambda on, sid=sid: self._tick(sid, on))
            self.ticks[sid] = pill

        self.go_flat(("sound", "orange"))  # (0.8 flat, Hemlock 12-25)
        self.ok = self.add_buttons(tr("Save"))
        self.remove = QPushButton()
        self.remove.setStyleSheet(theme.REMOVE_PILL + PILL_SHAPE)
        self.remove.setCursor(Qt.CursorShape.PointingHandCursor)
        self.remove.setAutoDefault(False)
        self.remove.clicked.connect(self.remove_current)
        self.button_row.insertWidget(0, self.remove)
        self._fill_rows()
        self.select(self.current)
        if add:
            self.start_add()

    # -- the types -------------------------------------------------------------------------------------------
    def _colour(self, name: str) -> str:
        entry = next((t for t in self.types if t["name"] == name), None)
        return TYPE_COLORS.get(entry["color"], theme.MUTED) if entry else theme.MUTED

    def _fill_rows(self) -> None:
        """The left card's rows, in order, with the name and color box where it's open."""
        while self.rows_box.count():
            self.rows_box.takeAt(0)
        for row in self.rows.values():
            row.hide()
            row.deleteLater()
        self.rows = {}
        for t in self.types:
            if self.editing == t["name"]:
                self.rows_box.addWidget(self.editor)
                continue
            row = _TypeRow(self, t["name"])
            self.rows[t["name"]] = row
            self.rows_box.addWidget(row)
        if self.editing == "":
            self.rows_box.addWidget(self.editor)
        self._show_rows()

    def _show_rows(self) -> None:
        for name, row in self.rows.items():
            count = sum(kind == name for kind in self.kind_of.values())
            row.show_as(self._colour(name), count, name == self.current and self.editing is None)

    def select(self, name: str) -> None:
        if self.editing is not None:
            self.end_edit()
        self.current = name
        self.sounds_in.setText(tt("Sounds in"))
        self.type_dot.setPixmap(_dot(self._colour(name)).pixmap(20, 20))
        self.type_name.setText(literal(tr(name)))
        self.remove.setText(tt("Remove {name}", name=tr(name)))
        self.remove.setVisible(bool(name))
        self.remove.setEnabled(len(self.types) > 1)  # there's always one type to put sounds in
        # The type's own sounds first, so what's in it shows without scrolling; then A-Z.
        self._order = sorted(self.ticks, key=lambda sid: (self.kind_of[sid] != name,
                                                          self.ticks[sid].full_name.casefold()))
        self._show_pills()
        self._show_rows()
        self._lay_out()

    def _show_pills(self) -> None:
        for sid, pill in self.ticks.items():
            kind = self.kind_of[sid]
            # On the picked fill its icon takes the fill's text color: a type's color could sink into it (Light)
            colour = theme.SELECT_TEXT if kind == self.current else self._colour(kind)
            pill.setIcon(icons.icon(_kind_icon(pill.source_kind), colour, 16))
            pill.setChecked(kind == self.current)
            pill.setAccessibleDescription(f"Now in {kind}")
        n = sum(kind == self.current for kind in self.kind_of.values())
        self.picked.setText((tr("{n} picked", n=n) if n else ""))

    def _lay_out(self) -> None:
        """The pills Find lets through, two to a row with no gaps."""
        text = self.find.text().strip().casefold()
        for pill in self.ticks.values():
            self.grid.removeWidget(pill)
        shown = 0
        for sid in self._order:
            pill = self.ticks[sid]
            keep = not text or text in pill.full_name.casefold()
            if pill.isHidden() == keep:  # only a real change: each one is an event Windows' UI Automation hears
                pill.setVisible(keep)
            if keep:
                self.grid.addWidget(pill, shown // 2, shown % 2)
                shown += 1
        self.none_found.setVisible(bool(self.ticks) and not shown)
        QTimer.singleShot(0, self.pill_box, self.pill_box.place_ticks)

    def _home(self, sid: str, leaving: str) -> str:
        """Where a sound goes when it leaves a type: its own type (a mic to Voice) if that's still there, else
        Other, else the last other type."""
        names = [t["name"] for t in self.types if t["name"] != leaving]
        own = self.homes.get(sid, "")
        if own in names:
            return own
        return "Other" if "Other" in names else (names[-1] if names else leaving)

    def _tick(self, sid: str, on: bool) -> None:
        self.kind_of[sid] = self.current if on else self._home(sid, self.current)
        self._show_pills()
        self._show_rows()

    # -- adding, renaming, removing --------------------------------------------------------------------------
    def start_add(self) -> None:
        self.editing = ""
        used = {t.get("color") for t in self.types}
        self.editor.start("", next((c for c in TYPE_COLORS if c not in used), "gray"))
        self._fill_rows()
        self.editor.show()
        self.editor.name.setFocus()

    def start_edit(self, name: str) -> None:
        if self.current != name:
            self.select(name)
        self.editing = name
        entry = next(t for t in self.types if t["name"] == name)
        self.editor.start(name, entry["color"])
        self._fill_rows()
        self.editor.show()
        self.editor.name.setFocus()
        self.editor.name.selectAll()

    def end_edit(self) -> None:
        self.editing = None
        self.editor.hide()
        self._fill_rows()

    def save_edit(self) -> None:
        if not self.editor.save.isEnabled():
            return
        name, colour = self.editor.chosen_name(), self.editor.chosen_colour()
        if self.editing == "":
            self.types.append({"name": name, "color": colour})
        else:
            old = self.editing
            for t in self.types:
                if t["name"] == old:
                    t.update(name=name, color=colour)
            for sid, kind in self.kind_of.items():
                if kind == old:
                    self.kind_of[sid] = name  # its sounds go with it
            first = next((k for k, v in self.renamed.items() if v == old), old)
            self.renamed[first] = name
        self.editing = None
        self.editor.hide()
        self._fill_rows()
        self.select(name)

    def remove_current(self) -> None:
        name = self.current
        if len(self.types) < 2 or not name:
            return
        for sid, kind in self.kind_of.items():
            if kind == name:
                self.kind_of[sid] = self._home(sid, name)
        self.types = [t for t in self.types if t["name"] != name]
        self._fill_rows()
        self.select(self.types[0]["name"])

    def result_types(self) -> tuple[list[dict], dict[str, str]]:
        """The new list of types, and {sound id: its new type} for the sounds whose type changed (a rename
        counts, since every sound keeps its type by name)."""
        moves = {sid: kind for sid, kind in self.kind_of.items() if kind != self.was[sid]}
        return [dict(t) for t in self.types], moves


def _kind_icon(kind: str) -> str:
    from sprigcast.app.sound_strips import _kind_icon as strip_icon

    return strip_icon(kind)
