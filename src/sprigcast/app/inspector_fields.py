"""Build inspector pieces: number pills with their label inside, titled rounded cards, and the sprig's
"Also in" pill.

    ╭ Position and size ─────────╮
    │ ( X  970     ) ( Y  560  ) │
    │ ( W  900  ) ⛓ ( H  640   ) │
    ╰────────────────────────────╯
"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QSettings, Qt, QTimer
from PySide6.QtWidgets import QDoubleSpinBox, QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from sprigcast.app import icons, theme
from sprigcast.app.menu_look import V1Menu
from sprigcast.core.lang import tr, tt

FIELD_H = 30  # (Petal's lighter inspector, user 12-25) number boxes 28-30 px


class _NumberBox(QDoubleSpinBox):
    """The pill's number: lights the pill's edge while it has the keyboard. Its own focus handlers, not an event
    filter: a filter ran Python for every event of every field (the Garden check's open among them, sweep 13)."""

    frame: QFrame | None = None

    def _light(self, on: bool) -> None:
        frame = self.frame
        if frame is not None:
            frame.setProperty("focused", on)
            frame.style().unpolish(frame)
            frame.style().polish(frame)

    def focusInEvent(self, event) -> None:  # noqa: N802
        super().focusInEvent(event)
        self._light(True)
        # (user 2026-12-08 "they can be edited properly") clicking in picks the whole number, so typing replaces
        # it: before, a click put the cursor in it and "1234" became "01234", and Turn's "0.0°45" was thrown away
        QTimer.singleShot(0, self, self.selectAll)

    def focusOutEvent(self, event) -> None:  # noqa: N802
        super().focusOutEvent(event)
        self._light(False)


class NumberField(QFrame):
    """(V1 mockup 10) The label on the left, then the number in its own box, an optional unit inside it.
    `label_width` lines the boxes of a column up."""

    def __init__(self, label: str, low: float, high: float, decimals: int = 0, suffix: str = "",
                 on_change: Callable[[float], None] | None = None, label_width: int = 0, widest: str = ""):
        super().__init__()
        self.setObjectName("numRow")
        self.setFixedHeight(FIELD_H)
        self.setStyleSheet("#numRow { background: transparent; } QLabel { background: transparent; }")
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(10)
        self.label = QLabel(tr(label))
        self.label.setStyleSheet(f"color: {theme.LABEL}; font-weight: 600;")
        if label_width:
            self.label.setMinimumWidth(label_width)  # every box in a column starts at the same place
        row.addWidget(self.label)
        if not label:
            self.label.hide()
        self.field = QFrame()
        self.field.setObjectName("numField")
        self.field.setStyleSheet(
            f"#numField {{ background: {theme.FIELD}; border: 1px solid {theme.FIELD_EDGE}; border-radius: 8px; }}"
            f"#numField:hover {{ border-color: {theme.EDGE_STRONG}; }}"
            f"#numField[focused=\"true\"] {{ border-color: {theme.ACCENT}; }}")
        inner = QHBoxLayout(self.field)
        inner.setContentsMargins(12, 0, 12, 0)  # (user 2026-12-08) numbers never close to the box's edge
        row.addWidget(self.field, 1)
        self.box = _NumberBox()
        self.box.frame = self.field
        self.box.setRange(low, high)
        self.box.setMinimumWidth(30)  # the range's longest number made every pill wide enough for "-20000"
        self.box.setDecimals(decimals)
        # (user 2026-12-04) one plain number, 1920 not "1,920"; and the number only counts when you're done
        # typing (Enter, Tab or clicking away; arrows and the wheel still step at once), so "1920" doesn't size the
        # leaf to 1, 19 and 192 on the way and the box isn't refilled under the cursor while you type.
        self.box.setGroupSeparatorShown(False)
        self.box.setKeyboardTracking(False)
        self.box.setAlignment(Qt.AlignmentFlag.AlignCenter)  # (user 2026-12-03) the number centred in its box
        if suffix:
            self.box.setSuffix(suffix)
        self.box.setStyleSheet(
            f"QDoubleSpinBox {{ background: transparent; border: none; padding: 0; color: {theme.TEXT_BRIGHT};"
            " font-weight: 600; }"
            "QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {"
            " subcontrol-origin: margin; width: 0px; height: 0px; border: none; }")
        inner.addWidget(self.box, 1)
        if widest:
            # (user 2026-12-08 "shrink the box to match the most numbers it can enter") the box is as wide as its
            # longest number ("0000" for X, "-360.0°" for Turn) plus its side room, never wider
            from PySide6.QtGui import QFont, QFontMetrics

            self.box.ensurePolished()
            font = QFont(self.box.font())
            font.setWeight(QFont.Weight.DemiBold)
            # the number's own width, the line edit's inner room, and the spin box's frame
            need = QFontMetrics(font).horizontalAdvance(widest + "0") + 16
            margins = inner.contentsMargins()
            self.field.setFixedWidth(need + margins.left() + margins.right() + 2)
            from PySide6.QtWidgets import QSizePolicy

            self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)  # its unit sits right after it
        if on_change is not None:
            self.box.valueChanged.connect(on_change)
        self.setCursor(Qt.CursorShape.IBeamCursor)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        self.box.setFocus()
        self.box.selectAll()
        super().mousePressEvent(event)


def field_box(widget: QWidget) -> QFrame:
    """A small widget (the pin point's dots) in a field's box, the height of the number boxes beside it."""
    box = QFrame()
    box.setObjectName("pinField")
    box.setStyleSheet(f"#pinField {{ background: {theme.FIELD}; border: 1px solid {theme.FIELD_EDGE}; border-radius: 12px; }}")
    box.setFixedHeight(FIELD_H)
    row = QHBoxLayout(box)
    row.setContentsMargins(4, 0, 4, 0)
    row.addWidget(widget, 0, Qt.AlignmentFlag.AlignCenter)
    return box


def link_button(on: bool, on_toggle: Callable[[bool], None]) -> QPushButton:
    """The round chain between Width and Height: lit, they keep their shape together.

    (user 2026-12-08 "fix the icon so it pops like the rest of the app") a raised bubble disc like the app's other
    round buttons: the silver pick with a dark chain while they keep their shape (Build mockup, user OK 2026-12-22),
    slate with a pale chain when free; the chain
    drawn at its own size on whole pixels, never scaled down (it was blurry)."""
    from PySide6.QtCore import QSize

    size = 30
    button = QPushButton()
    button.setCheckable(True)
    button.setChecked(on)
    button.setFixedSize(size, size)
    button.setIconSize(QSize(18, 18))
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setStyleSheet(theme.color_disc(size, "#56635d", checked=theme.PICK_FILL))

    def paint(checked: bool) -> None:
        button.setIcon(icons.icon("link", theme.PICK_TEXT if checked else "#e6ece8", 18))
        button.setToolTip((tt("Keep Its Shape") if checked else tt("Free Shape")))

    button.toggled.connect(paint)
    button.toggled.connect(on_toggle)
    paint(on)
    return button


def align_row(on_side: Callable[[str], None], keys: Callable[[str], str] = lambda _side: "") -> QWidget:
    """Six small buttons under the size: line the leaf up with a side or the middle of the canvas. keys(side) -> its
    shortcut's words, shown in the tooltip."""
    from PySide6.QtCore import QSize

    from sprigcast.app.quick_bar import SIDES

    names = {"left": "Align Left", "h_middle": "Align Middle", "right": "Align Right", "top": "Align Top",
             "v_middle": "Align Center", "bottom": "Align Bottom"}
    holder = QFrame()  # (Petal's lighter inspector) one flat six-part strip, today's tooltips
    holder.setObjectName("alignStrip")
    holder.setStyleSheet(strip_style("alignStrip"))
    row = QHBoxLayout(holder)
    row.setContentsMargins(1, 1, 1, 1)
    row.setSpacing(0)
    holder.setFixedHeight(30)
    holder.buttons = {}
    for side, _word, icon_name in SIDES:
        button = QPushButton()
        button.setIcon(icons.icon("pack:" + icon_name, theme.TEXT, 18))
        button.setIconSize(QSize(18, 18))
        button.setFixedHeight(28)
        button.setMinimumWidth(26)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setProperty("first", side == SIDES[0][0])
        words, shortcut = tt(names[side]), keys(side)
        button.setToolTip(f"{words} ({shortcut})" if shortcut else words)
        button.setAccessibleName(words)
        button.clicked.connect(lambda _on=False, s=side: on_side(s))
        holder.buttons[side] = button
        row.addWidget(button, 1)
    return holder


class Card(QFrame):
    """A foldable rounded card: click its title row to open or close it (remembered)."""

    def __init__(self, title: str, open_by_default: bool = False):
        super().__init__()
        self.setObjectName("inspCard")
        self.setStyleSheet(f"#inspCard {{ background: {theme.PANEL}; border: 1px solid {theme.EDGE};"
                           " border-radius: 20px; }")
        self.key = f"inspector/open/{title}"
        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 8, 12, 14)  # (room for the panel's scroll bar at 1280x800: Lichen, 0.6-5)
        outer.setSpacing(10)
        self.header = QPushButton(tt(title))
        self.header.setCursor(Qt.CursorShape.PointingHandCursor)
        self.header.setStyleSheet(
            f"QPushButton {{ background: transparent; border: none; color: {theme.TEXT}; font-weight: 600;"
            f" text-align: left; padding: 4px 0; }} QPushButton:hover {{ color: {theme.TEXT_BRIGHT}; }}")
        self.chevron = QLabel()
        self.chevron.setStyleSheet("background: transparent;")
        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.addWidget(self.header, 1)
        top.addWidget(self.chevron)
        outer.addLayout(top)
        self.body = QWidget()
        self.body.setObjectName("inspCardBody")
        self.body.setStyleSheet("#inspCardBody { background: transparent; }")
        self.box = QVBoxLayout(self.body)
        self.box.setContentsMargins(0, 0, 0, 0)
        self.box.setSpacing(10)
        outer.addWidget(self.body)
        self.header.clicked.connect(self.toggle)
        self.show_open(QSettings().value(self.key, open_by_default, type=bool))

    def show_open(self, on: bool) -> None:
        self.body.setVisible(on)
        self.chevron.setText("▾" if on else "▸")
        self.chevron.setStyleSheet(f"background: transparent; color: {theme.MUTED};")

    def toggle(self) -> None:
        on = not self.body.isVisible()
        QSettings().setValue(self.key, on)
        self.show_open(on)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.position().y() < 40:  # anywhere on the title row
            self.toggle()
        super().mousePressEvent(event)


def caps_title(words: str) -> QWidget:
    """(Petal's lighter inspector, user 12-25) a section's name on a tinted bar between hairlines, not spaced
    capitals; `bar.slot` holds a button at its right end (Crop's Uncrop)."""
    row = QFrame()
    row.setObjectName("capsTitle")
    row.setStyleSheet(f"#capsTitle {{ background: {theme.PANE_TITLE}; border: none; border-top: 1px solid {theme.PANE_LINE};"
                      f" border-bottom: 1px solid {theme.PANE_LINE}; }}")
    row.setFixedHeight(36)
    line = QHBoxLayout(row)
    line.setContentsMargins(12, 0, 8, 0)
    line.setSpacing(8)
    label = QLabel(words)
    label.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-size: 14px; font-weight: 800; background: transparent;")
    line.addWidget(label)
    line.addStretch(1)
    row.slot = line
    return row


def lined(*parts, high: int = 40) -> QFrame:
    """(Petal's lighter inspector) one row of a section: its parts side by side on a 1 px line, 40 px tall."""
    row = QFrame()
    row.setObjectName("inspRow")
    row.setStyleSheet(f"#inspRow {{ background: transparent; border: none; border-bottom: 1px solid {theme.PANE_LINE}; }}"
                      " QLabel { background: transparent; }")
    row.setMinimumHeight(high)
    line = QHBoxLayout(row)
    line.setContentsMargins(12, 4, 12, 4)
    line.setSpacing(8)
    for part in parts:
        if part is None:
            line.addStretch(1)
        elif isinstance(part, int):
            line.addSpacing(part)
        elif isinstance(part, QHBoxLayout):
            line.addLayout(part)
        else:
            line.addWidget(part, 0, Qt.AlignmentFlag.AlignVCenter)
    row.line = line
    return row


def row_label(words: str) -> QLabel:
    label = QLabel(tr(words))
    label.setStyleSheet(f"color: {theme.LABEL}; font-weight: 600; background: transparent;")
    return label


def strip_style(name: str) -> str:
    """Joined flat buttons in one box with hairlines between (Align, Flip): a strip, not a row of buttons."""
    return (f"#{name} {{ background: {theme.FIELD}; border: 1px solid {theme.PANE_LINE}; border-radius: 8px; }}"
            f"#{name} QPushButton {{ background: transparent; border: none; border-left: 1px solid {theme.PANE_LINE};"
            " border-radius: 0px; padding: 0px; min-height: 28px; max-height: 28px; }"
            f"#{name} QPushButton[first=\"true\"] {{ border-left: none; }}"
            f"#{name} QPushButton:hover {{ background: {theme.RAISED}; }}"
            f"#{name} QPushButton:checked {{ background: {theme.pick_fill()}; }}")


class InspectorTabs(QWidget):
    """The inspector's tabs as one rounded segmented row (none when there is one page), then the open tab's
    groups. The open tab is remembered."""

    KEY = "inspector/tab"

    def __init__(self, names: tuple[str, ...]):
        super().__init__()
        self.names = names
        col = QVBoxLayout(self)
        col.setContentsMargins(0, 4, 0, 0)
        col.setSpacing(8)
        bar = QFrame()
        bar.setObjectName("inspTabs")
        bar.setStyleSheet(
            f"#inspTabs {{ background: {theme.CHROME}; border: 1px solid {theme.EDGE}; border-radius: 18px; }}"
            f"#inspTabs QPushButton {{ background: transparent; border: 1px solid transparent; border-radius: 14px;"
            f" padding: 7px 0; color: {theme.TEXT}; font-weight: 600; }}"
            f"#inspTabs QPushButton:hover {{ color: {theme.TEXT_BRIGHT}; }}"
            + theme.pick_checked("#inspTabs QPushButton"))  # the brand's silver pick (user 2026-12-10)
        row = QHBoxLayout(bar)
        row.setContentsMargins(4, 4, 4, 4)
        row.setSpacing(2)
        self.buttons: dict[str, QPushButton] = {}
        self.pages: dict[str, QWidget] = {}
        self.titles: dict[str, QLabel] = {}
        self.stacked = False
        self.open_tab = names[0]
        self.stack = QVBoxLayout()
        self.stack.setContentsMargins(0, 0, 0, 0)
        for name in names:
            button = QPushButton(tt(name))
            button.setCheckable(True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(lambda _=False, n=name: self.show_tab(n))
            row.addWidget(button, 1)
            self.buttons[name] = button
            page = QWidget()
            page.setObjectName("inspPage")
            page.setStyleSheet("#inspPage { background: transparent; }")
            box = QVBoxLayout(page)
            box.setContentsMargins(0, 0, 0, 0)
            box.setSpacing(0)
            # (0.8, Petal pc-08) a tall window shows every page one under another, each under its name in caps
            title = caps_title(tt(name))
            title.hide()
            box.addWidget(title)
            self.titles[name] = title
            self.pages[name] = page
            self.stack.addWidget(page)
        col.addWidget(bar)
        self.bar = bar
        bar.setVisible(len(names) > 1)  # one page needs no tabs
        col.addLayout(self.stack)
        saved = str(QSettings().value(self.KEY, names[0]) or names[0])
        self.show_tab(saved if saved in names else names[0], remember=False)

    def group(self, tab: str, title: str | None, plain: bool = False) -> QWidget:
        """A titled rounded card of rows on `tab`; `plain`: the rows straight on the page, no card (V1 Place
        and Crop)."""
        holder = QFrame()
        holder.setObjectName("inspGroup")
        # (0.8 flat, user 12-23 "Flat style everywhere") no group cards: a group is its title and rows on the pane
        holder.setStyleSheet("#inspGroup { background: transparent; border: none; }")
        box = QVBoxLayout(holder)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(0)  # (Petal's lighter inspector) rows on lines, no gaps
        if title and not plain and tr(title) != tr(tab):  # (its tab's name is said over it already)
            box.addWidget(caps_title(tr(title)))  # (Petal 406) as Place, Crop and Look: caps and a hairline
        self.pages[tab].layout().addWidget(holder)
        return holder

    def set_stacked(self, on: bool) -> None:
        """(0.8) every page at once with its name over it and no tabs (a tall window), or the tabs (a short one)."""
        if on == self.stacked or len(self.names) < 2:
            return
        self.stacked = on
        self.bar.setVisible(not on)
        for name in self.names:
            self.titles[name].setVisible(on)
        self.show_tab(self.open_tab, remember=False)

    def show_tab(self, name: str, remember: bool = True) -> None:
        self.open_tab = name
        for key, button in self.buttons.items():
            button.setChecked(key == name)
            self.pages[key].setVisible(self.stacked or key == name)
        if remember:
            QSettings().setValue(self.KEY, name)


class UsedIn(QWidget):
    """The other blooms a sprig is in, without a wall of links: one quiet pill, "Also in 5 blooms ▾" (or the
    bloom's name when there's one), whose menu lists them. Picking one calls on_pick(bloom id)."""

    def __init__(self, on_pick: Callable[[str], None], word: str = "bloom"):
        super().__init__()
        self.on_pick, self.word = on_pick, word
        self.setObjectName("usedIn")
        self.setStyleSheet("#usedIn { background: transparent; }")
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        self.button = QPushButton()
        self.button.setStyleSheet(theme.button_style(13, "4px 12px") + f"QPushButton {{ color: {theme.MUTED};"
                                  " font-size: 12px; font-weight: 600; }")
        self.button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.button.clicked.connect(self._menu)
        row.addWidget(self.button)
        self.note = QLabel()
        self.note.setStyleSheet(f"color: {theme.MUTED}; background: transparent;")
        row.addWidget(self.note)
        row.addStretch(1)
        self.blooms: list[tuple[str, str]] = []
        self._text = ""

    def text(self) -> str:
        """What it holds, blooms as href="id" (for tests)."""
        return self._text

    def set_blooms(self, blooms: list[tuple[str, str]]) -> None:
        from PySide6.QtGui import QFontMetrics

        self.blooms = list(blooms)
        self.button.setVisible(bool(blooms))
        self.note.setVisible(not blooms)
        if not blooms:
            self._text = f"Only in this {self.word} so far."
            self.note.setText(tr(self._text))
            return
        self._text = "Also in " + ", ".join(f'<a href="{i}">{n}</a>' for i, n in blooms)
        if len(blooms) == 1:
            name = QFontMetrics(self.button.font()).elidedText(blooms[0][1], Qt.TextElideMode.ElideRight, 150)
            self.button.setText(tr("Also in {name}  ▾", name=name))
        else:
            self.button.setText(tr("Also in {value} {word}s  ▾", value=len(blooms), word=self.word))
        self.button.setToolTip("\n".join(n for _, n in blooms))

    def _menu(self) -> None:
        from PySide6.QtCore import QPoint

        menu = V1Menu("", self)
        for bloom_id, name in self.blooms:
            menu.addAction(name).triggered.connect(lambda _=False, b=bloom_id: self.on_pick(b))
        theme.ui_burst()
        menu.exec(self.button.mapToGlobal(QPoint(0, self.button.height() + 4)))
        menu.deleteLater()
