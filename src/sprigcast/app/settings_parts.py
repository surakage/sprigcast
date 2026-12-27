"""The pieces every Settings page is made of (0.7): short tabs, cards of rows (a name on the
left, its control on the right), tiles you pick, and rows only Expert shows."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QFormLayout,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLayout,
    QPushButton,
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


class SetRow(QFrame):
    """One setting on a rounded line: its name, then its control at the right (or under the name when it's wide)."""

    def __init__(self, name: str | QLabel, control: QWidget | QLayout, tip: str = "", parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("setRow")
        self.label = name if isinstance(name, QLabel) else QLabel(tt(name))
        self.label.setObjectName("setRowName")
        self.label.setWordWrap(True)  # (longer in other languages: two lines, never cut)
        self.label.setMinimumHeight(0)
        self.control = _control(control)
        if tip:
            self.control.setToolTip(tip)
        self.setToolTip(self.control.toolTip())
        if not self.control.accessibleName():
            self.control.setAccessibleName(self.label.text())
        # A one-line name keeps its own words' width; a wide control goes under it
        under = self.control.sizeHint().width() > BESIDE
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
