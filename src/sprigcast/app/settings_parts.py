"""The pieces every Settings page is made of (0.7): short tabs, cards of rows (a name on the
left, its control on the right), tiles you pick, and rows only Expert shows."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QComboBox,
    QFormLayout,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QRadioButton,
    QSizePolicy,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from sprigcast.app import theme
from sprigcast.core.lang import tt

ROW_GAP = 0  # (0.8 flat) rows touch: a hairline under each splits them
ROW_H = 44
BESIDE = 300  # a control wider than this goes under its name instead of beside it
BESIDE_PICK = 310  # a drop-down's: 26 letters of its bold ink, the longest a plugin's pick asks for


def style() -> str:
    """The parts' own rules, added to the Settings window's one style sheet."""
    t = theme
    return f"""
#settingsWindow QTabWidget::tab-bar {{ left: 0px; alignment: left; }}
#settingsWindow QFrame#setRow {{ background: transparent; border: none; border-bottom: 1px solid {t.PANE_LINE};
    border-radius: 0px; }}
#settingsWindow QFrame#setSubRow {{ background: transparent; border: none; }}
#settingsWindow QLabel#setRowName {{ color: {t.TEXT_BRIGHT}; font-weight: 800; background: transparent; }}
#settingsWindow QLabel#setRowName:disabled {{ color: {t.LABEL}; }}
#settingsWindow QPushButton#choiceTile, #settingsWindow QFrame#placeCard {{ background: {t.PANE_FILL};
    border: 1px solid {t.PANE_LINE}; border-radius: 12px; padding: 0px; min-height: 0px; }}
#settingsWindow QPushButton#choiceTile:hover, #settingsWindow QFrame#placeCard:hover {{ background: {t.RAISED}; }}
#settingsWindow QPushButton#choiceTile:checked {{ background: {t.RAISED}; border: 2px solid {t.TEXT_BRIGHT}; }}
#settingsWindow QLabel#tileName {{ color: {t.TEXT_BRIGHT}; font-size: 16px; font-weight: 800; background: transparent; }}
#settingsWindow QLabel#tileNote {{ color: {t.LABEL}; font-size: 13px; font-weight: 700; background: transparent; }}
#settingsWindow QLabel#tileNote[good="true"] {{ color: {t.ACCENT}; }}
#settingsWindow QLabel#tileChip {{ background: transparent; color: {t.ACCENT}; border: none;
    padding: 2px 0px; font-size: 12px; font-weight: 800; }}
#settingsWindow QLabel#picName {{ color: {t.TEXT_BRIGHT}; font-size: 17px; font-weight: 900; background: transparent; }}
#settingsWindow QLabel#picSay {{ color: {t.MUTED}; font-size: 13px; font-weight: 700; background: transparent; }}
#settingsWindow QLabel#picSay[need="true"] {{ color: {t.WARN}; }}
#settingsWindow QFrame#cardRow {{ background: transparent; border: none; border-bottom: 1px solid {t.PANE_LINE}; }}
#settingsWindow QFrame#cardRow[last="true"] {{ border-bottom: 1px solid transparent; }}
#settingsWindow QLabel#cardRowName {{ color: {t.TEXT_BRIGHT}; font-size: 14px; font-weight: 700; background: transparent; }}
#settingsWindow QLabel#cardRowSub {{ color: {t.MUTED}; font-size: 13px; font-weight: 700; background: transparent; }}
#settingsWindow QLabel#cardRowSub[need="true"] {{ color: {t.WARN}; }}
#settingsWindow QSpinBox#cardNumber {{ padding: 6px 4px; }}
#settingsWindow QSpinBox#cardNumber::up-button, #settingsWindow QSpinBox#cardNumber::down-button {{ width: 0px; height: 0px;
    border: none; }}
#settingsWindow QSpinBox#cardNumber QLineEdit {{ padding: 0px; border: none; background: transparent; }}
#settingsWindow QLabel#cardRowBest {{ color: {t.reach(t.ACCENT, t.PANE_FILL, 4.5)}; font-size: 13px; font-weight: 800;
    background: transparent; }}
#settingsWindow QLabel#cardRowSay {{ color: {t.MUTED}; font-size: 14px; font-weight: 700; background: transparent; }}
"""


def short_tabs(parent: QWidget | None = None) -> QTabWidget:
    tabs = QTabWidget(parent)
    tabs.tabBar().setDrawBase(False)
    tabs.tabBar().setExpanding(False)
    tabs.tabBar().setCursor(Qt.CursorShape.PointingHandCursor)
    return tabs


def _control(field) -> QWidget:
    """A form row's field as one widget (a row of things keeps its order, without the stretch at its end)."""
    if isinstance(field, QWidget):
        return field
    for i in range(field.count() - 1, -1, -1):
        if field.itemAt(i).spacerItem() is not None:
            field.takeAt(i)
    holder = QWidget()
    field.setContentsMargins(0, 0, 0, 0)
    holder.setLayout(field)
    return holder


def rule_reads(rule: tuple) -> tuple[str, ...]:
    """The settings a `shows_when` rule reads: one, or several of which any one is enough (Acorn Toss's two storms)."""
    return rule[0] if isinstance(rule[0], tuple) else (rule[0],)


def rule_met(rule: tuple, value_of) -> bool:
    """Whether a `shows_when` rule's row shows. Its values None: while the setting has anything at all."""
    return any(bool(value_of(k)) if rule[1] is None else value_of(k) in rule[1] for k in rule_reads(rule))


BOXES = (QComboBox, QLineEdit, QPlainTextEdit, QAbstractSpinBox)  # what's typed in or picked from


class SetRow(QFrame):
    """One setting on a rounded line: its name, then its control at the right (or under the name when it's wide)."""

    def __init__(self, name: str | QLabel, control: QWidget | QLayout, tip: str = "", parent: QWidget | None = None,
                 beside: bool = False):
        super().__init__(parent)
        self.setObjectName("setRow")
        self.label = name if isinstance(name, QLabel) else QLabel(tt(name))
        self.label.setObjectName("setRowName")
        self.label.setWordWrap(True)  # (longer in other languages: two lines, never cut)
        self.label.setMinimumHeight(0)
        self.control = _control(control)
        self.control.setParent(self)  # (before it's measured: styled where it will stay, once)
        if tip:
            self.control.setToolTip(tip)
        self.setToolTip(self.control.toolTip())
        if not self.control.accessibleName():
            self.control.setAccessibleName(self.label.text())
        # (Petal 01-02) a box in a holder (beside its unit): the holder had the name, the box you type in had none
        inside = [w for w in self.control.findChildren(QWidget, options=Qt.FindChildOption.FindDirectChildrenOnly)
                  if isinstance(w, BOXES)]
        if len(inside) == 1 and not inside[0].accessibleName() and not isinstance(self.control, BOXES):
            inside[0].setAccessibleName(self.label.text())
        # A one-line name keeps its own words' width; a wide control goes under it
        most = BESIDE_PICK if isinstance(self.control, QComboBox) else BESIDE
        under = not beside and self.control.sizeHint().width() > most
        box = QVBoxLayout(self) if under else QHBoxLayout(self)
        box.setContentsMargins(2, 7, 2, 9 if under else 7)  # (0.8: flat rows on the page, no card round them)
        box.setSpacing(6 if under else 12)
        if under:
            box.addWidget(self.label)
            if not self.label.text().strip():  # (Petal 12-27) an unnamed table: no empty line over its heads
                self.label.hide()
            # a control that asks to grow (a folder's box with its buttons) fills the line; others keep their width
            grows = self.control.sizePolicy().horizontalPolicy() == QSizePolicy.Policy.Expanding
            box.addWidget(self.control, 0, Qt.AlignmentFlag(0) if grows else Qt.AlignmentFlag.AlignLeft)
        else:
            box.addWidget(self.label, 1, Qt.AlignmentFlag.AlignVCenter)
            box.addWidget(self.control, 0, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight)
        self.setMinimumHeight(ROW_H)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum if not under
                           else QSizePolicy.Policy.Preferred)

    def take_hint(self, hint: QLabel) -> None:
        """(Soft Panels, Petal 12-27) the row's hint sentence 3 px under its name, on the name's left edge, in muted
        ink (a warning keeps its amber), wrapping before the control: name and hint read as one block and the
        control sits on the row's middle."""
        box = self.layout()
        if getattr(self, "hint", None) is not None or not isinstance(box, QHBoxLayout):
            return
        warn = theme.WARN in (hint.styleSheet() or "")
        hint.setObjectName("setRowHint")
        hint.setStyleSheet(f"color: {theme.WARN if warn else theme.MUTED}; background: transparent; padding: 0px;"
                           " margin: 0px;")
        hint.setWordWrap(True)
        hint.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        at = box.indexOf(self.label)
        box.takeAt(at)
        words = QVBoxLayout()
        words.setContentsMargins(0, 0, 0, 0)
        words.setSpacing(3)
        words.addWidget(self.label)
        words.addWidget(hint)
        box.insertLayout(at, words, 1)
        m = box.contentsMargins()
        box.setContentsMargins(m.left(), m.top(), m.right(), m.bottom() + 3)  # (Petal: 10 px to the next row's name)
        self.hint = hint

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802 - the whole line switches a switch
        from sprigcast.app.live_stage import Switch

        if isinstance(self.control, Switch) and self.control.isEnabled() and self.rect().contains(event.pos()):
            self.control.toggle()
        super().mouseReleaseEvent(event)


def rows_card(title: str, *rows: QWidget) -> QGroupBox:
    """A titled card holding these rows."""
    card = QGroupBox(tt(title))
    box = QVBoxLayout(card)
    box.setContentsMargins(0, 0, 0, 0)  # (the card's own padding lines the rows up with its title)
    box.setSpacing(ROW_GAP)
    for row in rows:
        box.addWidget(row)
    return card


def rows_of(form: QFormLayout) -> None:
    """Every named row of a form becomes a SetRow, in its place (so a row still shows and hides by its number)."""
    form.setVerticalSpacing(ROW_GAP)
    form.setContentsMargins(0, 0, 0, 0)
    label_role, field_role = QFormLayout.ItemRole.LabelRole, QFormLayout.ItemRole.FieldRole
    for i in range(form.rowCount()):
        label, field = form.itemAt(i, label_role), form.itemAt(i, field_role)
        name = label.widget() if label is not None else None
        if not isinstance(name, QLabel) or not name.text() or field is None:
            continue
        hidden = name.isHidden() and name.testAttribute(Qt.WidgetAttribute.WA_WState_ExplicitShowHide)
        taken = form.takeRow(i)
        control = taken.fieldItem.widget() or taken.fieldItem.layout()
        row = SetRow(name, control)
        if hidden:
            row.hide()
            name.setHidden(False)
            row.control.setHidden(False)
        form.insertRow(i, row)


def row_of(widget: QWidget) -> QWidget:
    """The SetRow a control sits in (the control itself when it's in none)."""
    parent = widget
    while parent is not None and not isinstance(parent, SetRow):
        parent = parent.parentWidget()
    return parent if parent is not None else widget


def show_row(form: QFormLayout, field: QWidget, on: bool) -> None:
    """form.setRowVisible(field, on), also for a field that sits in a SetRow."""
    row = row_of(field)
    if row is not field and form.indexOf(row) >= 0:
        row.setVisible(on)
    elif form.indexOf(field) >= 0:
        form.setRowVisible(field, on)


class Experts:
    """The rows and cards only Expert shows. One that's set to something unusual still shows (keep), so nothing that
    changes what viewers get is ever hidden while it's on."""

    def __init__(self, on: bool = False):
        self.on = on
        self.widgets: list[tuple[QWidget, Callable[[], bool] | None]] = []

    def add(self, *widgets: QWidget, keep: Callable[[], bool] | None = None) -> None:
        for widget in widgets:
            self.widgets.append((widget, keep))
            if not self.on and not (keep is not None and keep()):  # only hidden here: shown before it's placed,
                widget.hide()  # Windows flashes a widget as a window of its own

    def show(self, on: bool) -> None:
        import shiboken6

        self.on = bool(on)
        self.widgets = [(w, keep) for w, keep in self.widgets if shiboken6.isValid(w)]
        for widget, keep in self.widgets:
            widget.setVisible(self.on or (keep is not None and keep()))


class ChoiceTile(QPushButton):
    """A tile you pick: a big name, a line under it and, on the best one, a small green chip."""

    def __init__(self, name: str, note: str = "", parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("choiceTile")
        self.setCheckable(True)
        self.setAutoExclusive(False)
        self.setAutoDefault(False)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName(f"{name}, {note}" if note else name)
        box = QVBoxLayout(self)
        box.setContentsMargins(14, 9, 14, 9)  # (0.8 flat) snug: the page fits a 1280×800 screen unscrolled
        box.setSpacing(3)
        self.name, self.note, self.chip = QLabel(name), QLabel(note), QLabel()
        self.chip.hide()
        for label, kind in ((self.name, "tileName"), (self.note, "tileNote"), (self.chip, "tileChip")):
            label.setObjectName(kind)
            label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            box.addWidget(label, 0, Qt.AlignmentFlag.AlignLeft if label is self.chip else Qt.AlignmentFlag(0))
        self.note.setWordWrap(True)
        self.note.setVisible(bool(note))
        # (0.8 flat, Petal pc-08) the chip is quiet: a small leaf and green words, on one line
        box.removeWidget(self.chip)
        self.chip_line = QWidget()
        self.chip_line.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.chip_line.setStyleSheet("background: transparent;")
        line = QHBoxLayout(self.chip_line)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(5)
        self.chip_leaf = QLabel()
        self.chip_leaf.setStyleSheet("background: transparent; border: none;")
        line.addWidget(self.chip_leaf)
        line.addWidget(self.chip)
        line.addStretch(1)
        self.chip_line.hide()
        box.addWidget(self.chip_line)
        box.addStretch(1)
        policy = self.sizePolicy()
        policy.setHorizontalPolicy(QSizePolicy.Policy.Expanding)
        policy.setVerticalPolicy(QSizePolicy.Policy.Preferred)
        self.setSizePolicy(policy)

    def compact(self) -> None:
        """(0.8 flat) the name and its numbers on one line: a short screen keeps the whole page in view."""
        box = self.layout()
        line = QHBoxLayout()
        line.setSpacing(10)
        for label in (self.name, self.note):
            box.removeWidget(label)
            line.addWidget(label, 0, Qt.AlignmentFlag.AlignBaseline)
        self.note.setWordWrap(False)
        line.addStretch(1)
        box.insertLayout(0, line)

    def set_chip(self, text: str) -> None:
        self.chip.setText(text)
        self.chip.setVisible(bool(text))
        self.chip_line.setVisible(bool(text))
        if text and self.chip_leaf.pixmap().isNull():
            from sprigcast.app import theme
            from sprigcast.app.icons import icon

            self.chip_leaf.setPixmap(icon("leaf", theme.ACCENT, 13).pixmap(13, 13))

    def sizeHint(self) -> QSize:  # noqa: N802 (a button measures its own text, not what's laid out in it)
        return self.layout().sizeHint()

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return self.layout().minimumSize()


def tile_row(tiles: list[ChoiceTile]) -> QWidget:
    """Tiles side by side, each the same width."""
    holder = QWidget()
    holder.setObjectName("tileRow")
    row = QHBoxLayout(holder)
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(12)
    for tile in tiles:
        row.addWidget(tile, 1)
    return holder


HINT_NAMES = ("setRowName", "tileName", "tileNote", "tileChip", "unit")


def _is_hint(widget) -> bool:
    return (isinstance(widget, QLabel) and (widget.wordWrap() or theme.WARN in (widget.styleSheet() or ""))
            and widget.objectName() not in HINT_NAMES and not isinstance(widget.parentWidget(), SetRow))


def hints_into_rows(root: QWidget) -> None:
    """(Soft Panels) each hint sentence that follows a row goes inside that row, under its name; a status note beside
    a row's control (Video Encoder's "CPU, uses your processor.") too."""
    for row in root.findChildren(SetRow):
        chip = row.control.findChild(QLabel, "encoderChip")
        if chip is not None and getattr(row, "hint", None) is None:
            lay = chip.parentWidget().layout() if chip.parentWidget() is not None else None
            if lay is not None and lay.indexOf(chip) >= 0:
                lay.takeAt(lay.indexOf(chip))
            row.take_hint(chip)
    for lay in root.findChildren(QLayout):
        if isinstance(lay, QFormLayout):
            for i in range(lay.rowCount() - 1, 0, -1):
                item = lay.itemAt(i, QFormLayout.ItemRole.SpanningRole)
                above = lay.itemAt(i - 1, QFormLayout.ItemRole.SpanningRole) or \
                    lay.itemAt(i - 1, QFormLayout.ItemRole.FieldRole)
                hint, row = (item.widget() if item else None), (above.widget() if above else None)
                if _is_hint(hint) and isinstance(row, SetRow) and getattr(row, "hint", None) is None:
                    lay.takeRow(i)
                    row.take_hint(hint)
        elif isinstance(lay, QVBoxLayout):
            for i in range(lay.count() - 1, 0, -1):
                hint, row = lay.itemAt(i).widget(), lay.itemAt(i - 1).widget()
                if _is_hint(hint) and isinstance(row, SetRow) and getattr(row, "hint", None) is None:
                    lay.takeAt(i)
                    row.take_hint(hint)


# Picture cards (Petal pc-08 mysetup, user 12-29 "much better"): a card with a picture and a name on a tinted head, one
# line of facts under the name, and rows whose controls change the setting right there. My Setup is six of them; the
# other Settings pages are drawn from the same pieces.

PIC_HEAD, PIC_ICON, PIC_RADIUS, PIC_ROW = 66, 24, 14, 44


class CardRow(QFrame):
    """One setting in a PictureCard: a small picture (a place's logo), its name, words beside the control, the control."""

    def __init__(self, name: str, control: QWidget | None = None, *, lead: QWidget | None = None, say: str = "",
                 parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("cardRow")
        self.setMinimumHeight(PIC_ROW)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 4, 0, 4)
        row.setSpacing(11)
        if lead is not None:
            row.addWidget(lead)
        self.label = QLabel(name)
        self.label.setObjectName("cardRowName")
        self.label.setTextFormat(Qt.TextFormat.PlainText)
        self.label.setWordWrap(True)  # (longer in other languages: two lines, never cut)
        self.sub = QLabel()  # a quiet (or amber) second line under the name
        self.sub.setObjectName("cardRowSub")
        self.sub.setTextFormat(Qt.TextFormat.PlainText)
        self.sub.setWordWrap(True)
        self.sub.hide()
        names = QVBoxLayout()
        names.setSpacing(1)
        names.addStretch(1)
        names.addWidget(self.label)
        names.addWidget(self.sub)
        names.addStretch(1)
        row.addLayout(names, 1)
        self.say = QLabel(say)
        self.say.setObjectName("cardRowSay")
        row.addWidget(self.say)  # (in its row before it's shown: shown first, it was a window of its own, build 15)
        self.say.setVisible(bool(say))
        self.control = control
        if control is not None:
            if not control.accessibleName():
                control.setAccessibleName(name)
            row.addWidget(control)

    def set_say(self, words: str) -> None:
        self.say.setText(words)
        self.say.setVisible(bool(words))

    def set_sub(self, words: str, need: bool = False) -> None:
        self.sub.setText(words)
        self.sub.setVisible(bool(words))
        if bool(self.sub.property("need")) != need:
            self.sub.setProperty("need", need)
            self.sub.style().unpolish(self.sub)
            self.sub.style().polish(self.sub)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802 - the whole line switches a switch
        from sprigcast.app.live_stage import Switch

        if (event.button() == Qt.MouseButton.LeftButton and isinstance(self.control, (Switch, QRadioButton))
                and self.control.isEnabled() and self.rect().contains(event.pos())):
            self.control.click()
        super().mouseReleaseEvent(event)


class _PicHead(QFrame):
    """A PictureCard's head: a click, Enter or Space opens the card's page."""

    pressed = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setFixedHeight(PIC_HEAD)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.pos()) and not self.quiet:
            self.pressed.emit()

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.pressed.emit()
            return
        super().keyPressEvent(event)

    def still(self) -> None:
        """A head that only says what its card is (a Settings page's own card): nothing to press."""
        self.quiet = True
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

    quiet = False

    def _again(self) -> None:  # (the card paints the head: its hover and focus too)
        if self.parentWidget() is not None:
            self.parentWidget().update()

    def enterEvent(self, event) -> None:  # noqa: N802
        super().enterEvent(event)
        self._again()

    def leaveEvent(self, event) -> None:  # noqa: N802
        super().leaveEvent(event)
        self._again()

    def focusInEvent(self, event) -> None:  # noqa: N802
        super().focusInEvent(event)
        self._again()

    def focusOutEvent(self, event) -> None:  # noqa: N802
        super().focusOutEvent(event)
        self._again()


class PictureCard(QFrame):
    """A rounded card: its picture, name and one line on a tinted head that opens its page, then its rows. need: an
    amber edge and line, with a green Set Up in the head."""

    opened = Signal()
    HEAD = PIC_HEAD
    found = False

    def show_found(self, ms: int = 1800) -> None:
        """Its edge in the accent colour for a moment: the card a search went to."""
        self.found = True
        self.update()

        def off() -> None:
            self.found = False
            self.update()

        QTimer.singleShot(ms, self, off)

    def __init__(self, icon: str, name: str, parent: QWidget | None = None):
        from sprigcast.app import icons
        from sprigcast.app.menu_look import line_mark

        super().__init__(parent)
        self.need = False
        col = QVBoxLayout(self)
        col.setContentsMargins(1, 0, 1, 6)
        col.setSpacing(0)
        head = self.head = _PicHead(self)
        head.setFixedHeight(self.HEAD)
        head.pressed.connect(self.opened)
        row = QHBoxLayout(head)
        row.setContentsMargins(15, 0, 13, 0)
        row.setSpacing(12)
        self.picture = QLabel()  # the line icon of its page in the list on the left
        self.picture.setFixedSize(PIC_ICON, PIC_ICON)
        line_mark(self.picture, icon, PIC_ICON)
        words = QVBoxLayout()
        words.setSpacing(1)
        self.name, self.say = QLabel(tt(name)), QLabel()
        self.name.setObjectName("picName")
        self.say.setObjectName("picSay")
        self.say.setWordWrap(False)
        self.say.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        words.addStretch(1)
        words.addWidget(self.name)
        words.addWidget(self.say)
        words.addStretch(1)
        self.button = QPushButton(tt("Set Up"))
        self.button.setAutoDefault(False)
        self.button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.button.setStyleSheet(theme.SMALL_PILL_STYLE + theme.SAVE_COLORS)
        self.button.clicked.connect(self.opened)
        self.button.hide()
        self.arrow = QLabel()
        self.arrow.setPixmap(icons.icon("chevron-right", theme.MUTED, 17).pixmap(QSize(17, 17)))
        for label in (self.picture, self.name, self.say, self.arrow):
            label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        row.addWidget(self.picture)
        row.addLayout(words, 1)
        row.addWidget(self.button)
        row.addWidget(self.arrow)
        col.addWidget(head)
        body = QWidget()
        self.rows_box = QVBoxLayout(body)
        self.rows_box.setContentsMargins(15, 4, 15, 0)
        self.rows_box.setSpacing(0)
        col.addWidget(body, 1)
        self.rows: list[CardRow] = []

    def add(self, *rows: CardRow) -> None:
        for row in rows:
            self.rows_box.addWidget(row, 1)
            self.rows.append(row)
        # a card's only row sits at its top, not in the middle of an empty card
        for row in self.rows:
            self.rows_box.setAlignment(row, Qt.AlignmentFlag.AlignTop if len(self.rows) == 1 else Qt.AlignmentFlag(0))
        self._last()

    def clear(self) -> None:
        for row in self.rows:
            self.rows_box.removeWidget(row)
            row.hide()
            row.deleteLater()
        self.rows = []

    def _last(self) -> None:
        """No line under the last row that shows."""
        shown = [r for r in self.rows if not r.isHidden()]
        for row in self.rows:
            last = bool(shown) and row is shown[-1]
            if bool(row.property("last")) != last:
                row.setProperty("last", last)
                row.style().unpolish(row)
                row.style().polish(row)

    def set_say(self, words: str, need: bool = False) -> None:
        self._words = words
        self.button.setVisible(need)
        self.arrow.setVisible(not need)
        if self.need != need or self.say.property("need") is None:
            self.need = need
            self.say.setProperty("need", need)
            self.say.style().unpolish(self.say)
            self.say.style().polish(self.say)
            self.update()
        self.head.setAccessibleName(f"{self.name.text()}, {words}")
        self._fit()

    def _fit(self) -> None:
        words = getattr(self, "_words", "")
        short = self.say.fontMetrics().elidedText(words, Qt.TextElideMode.ElideRight, max(60, self.say.width()))
        if short != self.say.text():
            self.say.setText(short)
        self.say.setToolTip(words if short != words else "")

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self.layout().activate()
        self._fit()

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        wide = 2 if self.need else 1
        edge = QRectF(self.rect()).adjusted(wide / 2, wide / 2, -wide / 2, -wide / 2)
        path = QPainterPath()
        path.addRoundedRect(edge, PIC_RADIUS, PIC_RADIUS)
        p.fillPath(path, QColor(theme.PANE_FILL))
        p.save()
        p.setClipPath(path)
        warm = not self.head.quiet and (self.head.underMouse() or self.head.hasFocus())
        p.fillRect(QRectF(0, 0, self.width(), self.HEAD), QColor(theme.RAISED if warm else theme.PANE_TITLE))
        p.fillRect(QRectF(0, self.HEAD - 1, self.width(), 1), QColor(theme.WARN if self.need else theme.PANE_LINE))
        p.restore()
        if self.found:  # (Dew, build 13: a search's card wasn't clear) the card a search found, for a moment
            wide = 2
            edge = QRectF(self.rect()).adjusted(1, 1, -1, -1)
            path = QPainterPath()
            path.addRoundedRect(edge, PIC_RADIUS, PIC_RADIUS)
        p.setPen(QPen(QColor(theme.ACCENT if self.found else theme.WARN if self.need
                             else theme.TEXT_BRIGHT if self.head.hasFocus() else theme.PANE_LINE), wide))
        p.drawPath(path)
        p.end()


class CardGrid(QWidget):
    """PictureCards in even columns: as many as leave each its room, and rows that share a tall page up to a point."""

    LEAST, MOST, GAP, TALLEST = 380, 3, 14, 400

    def __init__(self, cards: list[QWidget], parent: QWidget | None = None):
        from PySide6.QtWidgets import QGridLayout

        super().__init__(parent)
        self.cards, self.columns = cards, 0
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setSpacing(self.GAP)
        for card in cards:
            card.setMaximumHeight(self.TALLEST)
        self._lay(2)

    def _lay(self, columns: int) -> None:
        if columns == self.columns:
            return
        self.columns = columns
        for card in self.cards:
            self.grid.removeWidget(card)
        for at, card in enumerate(self.cards):
            self.grid.addWidget(card, at // columns, at % columns)
        rows = -(-len(self.cards) // columns)
        for c in range(self.MOST):
            self.grid.setColumnStretch(c, 1 if c < columns else 0)
        for r in range(len(self.cards)):
            self.grid.setRowStretch(r, 1 if r < rows else 0)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        fits = (event.size().width() + self.GAP) // (self.LEAST + self.GAP)
        columns = max(1, min(self.MOST, fits))
        if columns != self.columns:
            self._lay(columns)
