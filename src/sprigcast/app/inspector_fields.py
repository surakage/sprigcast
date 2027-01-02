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
from PySide6.QtWidgets import (
    QDoubleSpinBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QScrollBar,
    QVBoxLayout,
    QWidget,
)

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

    def wheelEvent(self, event) -> None:  # noqa: N802
        """(user 2026-12-29 "also allow it to scroll") the wheel scrolls the card under it, never the number."""
        event.ignore()

    def textFromValue(self, value: float) -> str:  # noqa: N802
        """(Petal inspector2) decimals only when the value has them: Turn reads 0 or 12.5, not 0.0."""
        text = super().textFromValue(value)
        if self.decimals() and "." in text:
            text = text.rstrip("0").rstrip(".")
        return text


class NumberField(QFrame):
    """(V1 mockup 10) The label on the left, then the number in its own box, an optional unit inside it.
    `label_width` lines the boxes of a column up."""

    def __init__(self, label: str, low: float, high: float, decimals: int = 0, suffix: str = "",
                 on_change: Callable[[float], None] | None = None, label_width: int = 0, widest: str = "",
                 prefix: str = "", unit: str = ""):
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
        inner.setContentsMargins(8 if prefix or unit else 12, 0, 8 if unit else 4 if prefix else 12, 0)
        inner.setSpacing(4)  # (user 2026-12-08) numbers never close to the box's edge
        row.addWidget(self.field, 1)
        if prefix:  # (Petal inspector2, user 12-27 "looks good") a muted letter in the box: X Y W H, L R T B
            lead = QLabel(tr(prefix))
            lead.setStyleSheet(f"color: {theme.MUTED}; font-size: 12px; font-weight: 800; background: transparent;")
            inner.addWidget(lead)
        self.box = _NumberBox()
        self.box.frame = self.field
        # (Petal, build 16) screen readers read X, Y, W and H as nothing: the box is named by what it shows
        said = " ".join(tr(w) for w in (label, prefix) if w)
        if said:
            self.box.setAccessibleName(said)
        self.box.setRange(low, high)
        self.box.setMinimumWidth(30)  # the range's longest number made every pill wide enough for "-20000"
        self.box.setDecimals(decimals)
        # (user 2026-12-04) one plain number, 1920 not "1,920"; and the number only counts when you're done
        # typing (Enter, Tab or clicking away; arrows and the wheel still step at once), so "1920" doesn't size the
        # leaf to 1, 19 and 192 on the way and the box isn't refilled under the cursor while you type.
        self.box.setGroupSeparatorShown(False)
        self.box.setKeyboardTracking(False)
        # (user 2026-12-03) the number centred in its box; after a letter, on the box's right (Petal inspector2)
        self.box.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter if prefix
                              else Qt.AlignmentFlag.AlignCenter)
        if suffix:
            self.box.setSuffix(suffix)
        self.box.setStyleSheet(
            f"QDoubleSpinBox {{ background: transparent; border: none; padding: 0; color: {theme.TEXT_BRIGHT};"
            " font-weight: 600; }"
            "QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {"
            " subcontrol-origin: margin; width: 0px; height: 0px; border: none; }")
        inner.addWidget(self.box, 1)
        if prefix:  # (Petal inspector2) "1920" whole beside its letter: the box is never narrower than 4 digits and a minus
            from PySide6.QtGui import QFont, QFontMetrics

            font = QFont(self.box.font())
            font.setWeight(QFont.Weight.DemiBold)
            self.box.setMinimumWidth(QFontMetrics(font).horizontalAdvance("-0000") + 13)
        if unit:  # (Petal inspector2) Turn's ° inside its box, muted, at the right
            tail = QLabel(unit)
            tail.setStyleSheet(f"color: {theme.MUTED}; font-size: 12px; font-weight: 700; background: transparent;")
            inner.addWidget(tail)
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
    """The chain beside Size: green, Width and Height keep their shape together. (user 2026-12-29 "smaller icons like
    this turn them into the line art style and remove the buttons") its line alone, no disc behind it."""
    from PySide6.QtCore import QSize

    button = QPushButton()
    button.setCheckable(True)
    button.setChecked(on)
    button.setIconSize(QSize(15, 15))
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setStyleSheet(theme.line_button_style(18))
    button.setFixedSize(18, 18)

    def paint(checked: bool) -> None:
        button.setIcon(icons.icon("link", theme.ACCENT if checked else theme.MUTED, 15))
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


# (Petal BUILD3-SPEC, user 12-29 "make the inspector one card with the card banner style separating the sections instead
# of splitting them up") one card: its name on top, then sections, each under a banner across the whole width.
HEAD_H = 54  # the picked thing's name and kind
BANNER_H = 42
CARD_ROW, CARD_ROW_SMALL = 44, 40
LABEL_W, LABEL_W_SMALL = 84, 64
CARD_PAD = 14  # the rows' sides
BAR_ROOM = 19  # the right side while the thin scroll bar shows: the bar's own room, never over a control


class InspCard(QFrame):
    """One section of the inspector: a banner (none for the first, right under the name) whose `slot` holds a small
    button at its right end (Place's Fit, Crop's Uncrop); add_row puts a label and its controls on one line, a
    hairline between rows (none under the last)."""

    def __init__(self, title: str, banner: bool = True):
        super().__init__()
        self.setObjectName("inspCard")
        self.setStyleSheet("#inspCard { background: transparent; border: none; } QLabel { background: transparent; }")
        self.small = False
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(0)
        bar = self.bar = QFrame()
        bar.setObjectName("inspCardBar")
        bar.setStyleSheet(f"#inspCardBar {{ background: {theme.PANE_TITLE}; border: none; border-radius: 0px;"
                          f" border-top: 1px solid {theme.PANE_LINE}; border-bottom: 1px solid {theme.PANE_LINE}; }}")
        bar.setFixedHeight(BANNER_H)
        line = QHBoxLayout(bar)
        line.setContentsMargins(CARD_PAD, 0, 8, 0)
        line.setSpacing(8)
        self.title = QLabel(title)
        self.title.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-size: 16px; font-weight: 900;")
        line.addWidget(self.title)
        line.addStretch(1)
        self.slot = line
        box.addWidget(bar)
        bar.setVisible(banner)  # once in the card: shown before, it flashed as a window of its own at start
        self.body = QVBoxLayout()
        self.body.setContentsMargins(CARD_PAD, 0, CARD_PAD, 0)
        self.body.setSpacing(0)
        box.addLayout(self.body)
        self.rows: list[QFrame] = []

    def set_room(self, scrolls: bool) -> None:
        """The scroll bar shows (or not): the rows and the banner's button give it its own room."""
        right = BAR_ROOM if scrolls else CARD_PAD
        if self.body.contentsMargins().right() != right:
            self.body.setContentsMargins(CARD_PAD, 0, right, 0)
            self.slot.setContentsMargins(CARD_PAD, 0, BAR_ROOM if scrolls else 8, 0)

    def set_small(self, small: bool) -> None:
        """A 1024 px screen: a narrower label column and rows 40 high."""
        if small == self.small:
            return
        self.small = small
        for row in self.rows:
            if row.high == CARD_ROW:
                row.setMinimumHeight(CARD_ROW_SMALL if small else CARD_ROW)
            row.line.setSpacing(6 if small else 8)
            if row.label.minimumWidth() == row.label.maximumWidth():
                hold_label(row.label, LABEL_W_SMALL if small else LABEL_W)

    def set_title(self, words: str) -> None:
        self.title.setText(words)

    def add_row(self, label, *parts, high: int = CARD_ROW) -> QFrame:
        """One row: `label` (words, or a widget such as Size with its link disc) in the label column, then `parts`
        (a widget, an int gap, or None for a stretch). The row knows its label as row.label."""
        go = next((part for part in parts if isinstance(part, _GoButton)), None)
        row = QFrame() if go is None else _GoRow(go)
        row.setObjectName("inspCardRow")
        row.setMinimumHeight(high)
        line = QHBoxLayout(row)
        line.setContentsMargins(0, 4, 0, 4)
        line.setSpacing(8)
        lead = card_label(label) if isinstance(label, str) else label
        hold_label(lead, LABEL_W_SMALL if self.small else LABEL_W)
        line.addWidget(lead)
        for part in parts:
            if part is None:
                line.addStretch(1)
            elif isinstance(part, int):
                line.addSpacing(part)
            elif isinstance(part, QHBoxLayout):
                line.addLayout(part, 1)
            else:
                line.addWidget(part, 1 if part.property("grow") is not False else 0, Qt.AlignmentFlag.AlignVCenter)
        row.line, row.label, row.high = line, lead, high
        self.body.addWidget(row)
        self.rows.append(row)
        self.relines()
        return row

    def relines(self) -> None:
        """The hairlines between the rows that show: none above the first shown or under the last."""
        first = True
        for row in self.rows:
            if row.isHidden():
                continue
            row.setStyleSheet("#inspCardRow { background: transparent; border: none; }" if first else
                              f"#inspCardRow {{ background: transparent; border: none;"
                              f" border-top: 1px solid {theme.PANE_LINE}; }}")
            first = False

    def show_row(self, row: QFrame, on: bool) -> None:
        row.setVisible(on)
        self.relines()


def hold_label(label: QWidget, width: int) -> None:
    """The label column's width; words longer than it (French, Spanish) go on two lines, and one
    long word is drawn a little smaller, never cut."""
    label.setFixedWidth(width)
    words = label if isinstance(label, QLabel) else getattr(label, "words", None)  # (Size: its words, then its link)
    if words is None:
        return
    room = width if words is label else width - 21
    size = 13
    while size > 10:
        words.setStyleSheet(_label_style(size))
        words.ensurePolished()
        if max((words.fontMetrics().horizontalAdvance(w) for w in words.text().split()), default=0) <= room:
            break
        size -= 1
    words.setWordWrap(words is label and words.fontMetrics().horizontalAdvance(words.text()) > room)


def _label_style(size: int) -> str:
    return f"color: {theme.TEXT_BRIGHT}; font-size: {size}px; font-weight: 800; background: transparent;"


def card_label(words: str) -> QLabel:
    label = QLabel(tr(words))
    label.setStyleSheet(_label_style(13))
    return label


def bar_button(words: str, tip: str, on_click: Callable[[], None]) -> QPushButton:
    """A small raised button riding in a card's bar (Fit, Uncrop): 24 px, plain slate."""
    button = QPushButton(tt(words))
    button.setToolTip(tip)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setStyleSheet(theme.button_style(12, "0px 12px") + "QPushButton { border-radius: 12px; font-size: 12px;"
                         " font-weight: 800; min-height: 22px; max-height: 22px; }")
    button.setProperty("grow", False)
    button.clicked.connect(lambda _=False: on_click())
    return button


def _chevron_right(ink: str, size: int):
    """The chevron pointing right: the pack's down one turned (a row that opens its own page)."""
    from PySide6.QtGui import QTransform

    return icons.pixmap("chevron-down", ink, size).transformed(QTransform().rotate(-90))


class _GoButton(QPushButton):
    """The words and the chevron drawn by labels inside, so they sit at the row's right edge."""

    def __init__(self):
        super().__init__()
        line = QHBoxLayout(self)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(6)
        line.addStretch(1)
        self.words = QLabel()
        self.words.setStyleSheet(f"color: {theme.MUTED}; font-size: 13px; font-weight: 700; background: transparent;")
        line.addWidget(self.words)
        chevron = QLabel()
        chevron.setPixmap(_chevron_right(theme.MUTED, 13))
        chevron.setStyleSheet("background: transparent;")
        line.addWidget(chevron)
        for part in (self.words, chevron):
            part.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def setText(self, text: str) -> None:  # noqa: N802
        self.words.setText(text)
        self.setAccessibleName(text)

    def text(self) -> str:
        return self.words.text()


class _GoRow(QFrame):
    """A row with a way in: its words open it as the chevron does (Dew, build 11: "Acorn Toss Settings" did nothing,
    only the small arrow)."""

    def __init__(self, go: QPushButton):
        super().__init__()
        self.go = go
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        event.setAccepted(event.button() == Qt.MouseButton.LeftButton)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()) \
                and self.go.isVisible():
            self.go.click()  # (switched off: a click does nothing)


def go_button(on_click: Callable[[], None]) -> QPushButton:
    """A row's way in (Filters "2 on >", "Camera Settings >", Inside "6 leaves >"): muted words and a chevron at the
    row's right edge; the whole row's right side is the button."""
    button = _GoButton()
    button.setObjectName("inspGo")
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setStyleSheet("#inspGo { background: transparent; border: none; padding: 0px; min-height: 30px; }")
    button.clicked.connect(lambda _=False: on_click())
    return button


def field_pick(on_click: Callable[[], None]) -> QPushButton:
    """A row's main pick in the field look (Device, Window, Font...): its value, elided, and a chevron. It opens the
    leaf's own pop-up on that pick."""
    button = QPushButton()
    button.setObjectName("inspPick")
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setStyleSheet(f"#inspPick {{ background: {theme.FIELD}; border: 1px solid {theme.FIELD_EDGE};"
                         f" border-radius: 8px; padding: 0px 10px; min-height: 28px; max-height: 28px;"
                         f" color: {theme.TEXT_BRIGHT}; font-size: 13px; font-weight: 700; text-align: left; }}"
                         f"#inspPick:hover {{ border-color: {theme.EDGE_STRONG}; }}"
                         "#inspPick { padding-right: 28px; }")
    inside = QHBoxLayout(button)
    inside.setContentsMargins(0, 0, 10, 0)
    inside.addStretch(1)
    chevron = QLabel()
    chevron.setPixmap(icons.pixmap("chevron-down", theme.MUTED, 13))
    chevron.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    chevron.setStyleSheet("background: transparent;")
    inside.addWidget(chevron)
    button.chevron = chevron  # (hidden on a box you'd type in: Text, Address, Color)
    button.clicked.connect(lambda _=False: on_click())
    button.full = ""
    return button


def set_elided(button: QPushButton, words: str, room: int) -> None:
    """A pick's words, cut with … to its room; the whole in its tooltip."""
    button.full = words
    shown = button.fontMetrics().elidedText(words, Qt.TextElideMode.ElideRight, max(40, room))
    button.setText(shown)
    button.setToolTip(words if shown != words else "")


class PropHead(QWidget):
    """The top of the inspector's card: what's picked. Its line icon, its name (typed in place) over its kind and
    size. It stays put while the rows under it scroll."""

    def __init__(self, name: QWidget, status: QWidget):
        super().__init__()
        from sprigcast.app.live_stage import Elided

        self.setFixedHeight(HEAD_H)
        self.setStyleSheet("QLabel { background: transparent; }")
        row = QHBoxLayout(self)
        row.setContentsMargins(CARD_PAD - 1, 0, CARD_PAD, 0)
        row.setSpacing(9)
        self.icon = QLabel()
        self.icon.setFixedSize(22, 22)
        row.addWidget(self.icon, 0, Qt.AlignmentFlag.AlignVCenter)
        words = QVBoxLayout()
        words.setContentsMargins(0, 7, 0, 8)
        words.setSpacing(0)
        words.addWidget(name)
        under = QHBoxLayout()
        under.setContentsMargins(2, 0, 0, 0)  # (a line edit's words sit 2 px in)
        under.setSpacing(4)
        self.kind = Elided()
        self.kind.setStyleSheet(f"color: {theme.MUTED}; font-size: 12.5px; font-weight: 700;")
        status.setStyleSheet(f"color: {theme.MUTED}; font-size: 12.5px; font-weight: 700;")
        under.addWidget(self.kind, 1)
        under.addWidget(status, 1)
        words.addLayout(under)
        row.addLayout(words, 1)
        # (user 2027-01-02 "an easier way to access the settings other than right clicking"; Petal B1) the picked
        # sprig's or plugin's settings, raised in Settings' orange; a 1024 screen keeps the gear alone, with its tip
        from PySide6.QtWidgets import QPushButton

        from sprigcast.app import icons
        from sprigcast.core.lang import tr, tt

        self.settings = QPushButton(tt("Settings"))
        self.settings.setIcon(icons.icon("pack:gear", "#ffffff", 16))
        self.settings.setCursor(Qt.CursorShape.PointingHandCursor)
        self.settings.setToolTip(tr("Open its settings"))
        self.settings.setAccessibleName(tt("Settings"))
        self.settings.setStyleSheet(theme.job_style(theme.HEADER_HUES["settings"], 14, "6px 14px",
                                                    extra="font-size: 14px;"))
        self.settings.hide()
        row.addWidget(self.settings, 0, Qt.AlignmentFlag.AlignVCenter)
        self._icon = ""

    def set_small(self, small: bool) -> None:
        """A 1024 screen: the gear alone (its word in the tooltip and the screen reader's name)."""
        from sprigcast.core.lang import tt

        self.settings.setText("" if small else tt("Settings"))
        self.settings.setStyleSheet(theme.job_style(theme.HEADER_HUES["settings"], 14,
                                                    "6px 8px" if small else "6px 14px", extra="font-size: 14px;"))

    def show_icon(self, name: str) -> None:
        if name != self._icon:
            self._icon = name
            from sprigcast.app.menu_look import line_icon

            self.icon.setPixmap(line_icon(name, 21, theme.TEXT_BRIGHT).pixmap(21, 21))  # as its row in the list

    def show_kind(self, words: str, whole: bool) -> None:
        """`whole`: the line is these words alone; else a status follows and the kind takes just its own room."""
        self.kind.setText(words if whole else words + " ·")
        policy = self.kind.sizePolicy()
        policy.setHorizontalPolicy(policy.Policy.Ignored if whole else policy.Policy.Fixed)
        self.kind.setSizePolicy(policy)


class SideScroll(QScrollArea):
    """The rows under the name: they scroll with the wheel. The thin bar lies over the 19 px the rows leave free at the
    right, and only while they don't fit; `on_scrolls(bool)` tells the rows to leave that room."""

    def __init__(self, on_scrolls: Callable[[bool], None]):
        super().__init__()
        self.on_scrolls = on_scrolls
        self.scrolls = False
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setStyleSheet(theme.CLEAR_SCROLL)
        real = self.verticalScrollBar()
        self.over = QScrollBar(Qt.Orientation.Vertical, self)
        self.over.setStyleSheet(theme.SCROLL_BARS)
        self.over.hide()
        real.rangeChanged.connect(self._range)
        real.valueChanged.connect(self.over.setValue)
        self.over.valueChanged.connect(real.setValue)

    def _range(self, low: int, high: int) -> None:
        real = self.verticalScrollBar()
        self.over.setRange(low, high)
        self.over.setPageStep(real.pageStep())
        self.over.setSingleStep(real.singleStep())
        self.over.setValue(real.value())
        scrolls = high > low
        if scrolls != self.scrolls:
            self.scrolls = scrolls
            self.over.setVisible(scrolls)
            self.over.raise_()
            self.on_scrolls(scrolls)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        wide = self.over.sizeHint().width()
        self.over.setGeometry(self.width() - wide, 0, wide, self.height())
