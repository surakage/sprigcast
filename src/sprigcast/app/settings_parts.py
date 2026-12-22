"""The pieces every Settings page is made of (0.7): short tabs in one rounded track, cards of rows (a name on the
left, its control on the right), tiles you pick, and rows only Expert shows."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QComboBox,
    QFormLayout,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLayout,
    QPushButton,
    QSizePolicy,
    QTabBar,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from sprigcast.app import theme
from sprigcast.core.lang import tt

ROW_GAP = 8  # between the rows of a card
ROW_H = 44
BESIDE = 300  # a control wider than this goes under its name instead of beside it


def style() -> str:
    """The parts' own rules, added to the Settings window's one style sheet."""
    t = theme
    return f"""
#settingsWindow QTabWidget::tab-bar {{ left: 0px; alignment: left; }}
#settingsWindow QTabBar#trackBar::tab {{ margin: 4px 0px; padding: 6px 16px; border-radius: 11px; min-height: 18px;
    color: {t.TEXT_BRIGHT}; font-weight: 700; }}
#settingsWindow QTabBar#trackBar::tab:first {{ margin-left: 4px; }}
#settingsWindow QTabBar#trackBar::tab:last {{ margin-right: 4px; }}
#settingsWindow QTabBar#trackBar::tab:only-one {{ margin-left: 4px; margin-right: 4px; }}
#settingsWindow QTabBar#trackBar::tab:selected {{ background: {t.pick_fill()}; color: {t.PICK_TEXT}; font-weight: 800; }}
#settingsWindow QFrame#setRow {{ background: {t.RAISED}; border: 1px solid {t.SECTION_EDGE}; border-radius: 12px; }}
#settingsWindow QLabel#setRowName {{ color: {t.TEXT_BRIGHT}; font-weight: 800; background: transparent; }}
#settingsWindow QLabel#setRowName:disabled {{ color: {t.LABEL}; }}
#settingsWindow QPushButton#choiceTile, #settingsWindow QFrame#placeCard {{ background: {t.RAISED};
    border: 1px solid {t.CARD_EDGE}; border-radius: 14px; padding: 0px; min-height: 0px; }}
#settingsWindow QPushButton#choiceTile:hover, #settingsWindow QFrame#placeCard:hover {{ background: {t.RAISED_HOVER}; }}
#settingsWindow QPushButton#choiceTile:checked {{ border: 2px solid {t.TEXT_BRIGHT}; }}
#settingsWindow QLabel#tileName {{ color: {t.TEXT_BRIGHT}; font-size: 16px; font-weight: 800; background: transparent; }}
#settingsWindow QLabel#tileNote {{ color: {t.LABEL}; font-size: 13px; font-weight: 700; background: transparent; }}
#settingsWindow QLabel#tileNote[good="true"] {{ color: {t.ACCENT}; }}
#settingsWindow QLabel#tileChip {{ background: {t.ACCENT}; color: {t.ACCENT_TEXT}; border-radius: 10px;
    padding: 2px 10px; font-size: 12px; font-weight: 800; }}
"""


class TrackBar(QTabBar):
    """A page's short tabs in one rounded track, the open one silver like every other "where you are"."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("trackBar")
        self.setDrawBase(False)
        self.setExpanding(False)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def paintEvent(self, event) -> None:  # noqa: N802
        if self.count():
            last = self.tabRect(self.count() - 1)
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setPen(QPen(QColor(theme.SECTION_EDGE), 1))
            p.setBrush(QColor(theme.FIELD))
            box = QRectF(self.rect())
            box.setRight(min(box.right(), last.right() + 1))
            p.drawRoundedRect(box.adjusted(0.5, 0.5, -0.5, -0.5), 14, 14)
            p.end()
        super().paintEvent(event)


def short_tabs(parent: QWidget | None = None) -> QTabWidget:
    tabs = QTabWidget(parent)
    tabs.setTabBar(TrackBar(tabs))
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
        box.setContentsMargins(14, 7, 12, 9 if under else 7)
        box.setSpacing(6 if under else 12)
        if under:
            box.addWidget(self.label)
            box.addWidget(self.control, 0, Qt.AlignmentFlag.AlignLeft)
        else:
            box.addWidget(self.label, 1, Qt.AlignmentFlag.AlignVCenter)
            box.addWidget(self.control, 0, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight)
        self.setMinimumHeight(ROW_H)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum if not under
                           else QSizePolicy.Policy.Preferred)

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


class PickBox(QComboBox):
    """A short drop-down that answers like the quick picks (value, set_value, picked)."""

    picked = Signal(object)

    def __init__(self, choices, value=None, parent: QWidget | None = None):
        super().__init__(parent)
        for key, label in choices:
            self.addItem(tt(label), key)
        self.set_value(value)
        from sprigcast.app.card import snug_combo

        snug_combo(self)
        self.currentIndexChanged.connect(lambda _i: self.picked.emit(self.currentData()))

    def value(self):
        return self.currentData()

    def set_value(self, value) -> None:
        self.setCurrentIndex(max(0, self.findData(value)))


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
        box.setContentsMargins(16, 12, 14, 12)
        box.setSpacing(4)
        self.name, self.note, self.chip = QLabel(name), QLabel(note), QLabel()
        self.chip.hide()
        for label, kind in ((self.name, "tileName"), (self.note, "tileNote"), (self.chip, "tileChip")):
            label.setObjectName(kind)
            label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            box.addWidget(label, 0, Qt.AlignmentFlag.AlignLeft if label is self.chip else Qt.AlignmentFlag(0))
        self.note.setWordWrap(True)
        self.note.setVisible(bool(note))
        box.addStretch(1)
        policy = self.sizePolicy()
        policy.setHorizontalPolicy(QSizePolicy.Policy.Expanding)
        policy.setVerticalPolicy(QSizePolicy.Policy.Preferred)
        self.setSizePolicy(policy)

    def set_chip(self, text: str) -> None:
        self.chip.setText(text)
        self.chip.setVisible(bool(text))

    def sizeHint(self) -> QSize:  # noqa: N802 (a button measures its own text, not what's laid out in it)
        return self.layout().sizeHint()

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return self.layout().minimumSize()


def tile_row(tiles: list[ChoiceTile]) -> QWidget:
    """Tiles side by side, each the same width."""
    holder = QWidget()
    row = QHBoxLayout(holder)
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(12)
    for tile in tiles:
        row.addWidget(tile, 1)
    return holder
