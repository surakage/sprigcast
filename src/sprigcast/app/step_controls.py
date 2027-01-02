"""Controls a plugin can ask for in its settings pop-up (Petal's plugins11 and plugins12, user 2026-12-27 "Looks good").

A plugin names them on its Source class; the setting keeps the same saved value either way:
  pick_pills = ("mode",)                         a short fixed list as one pill, not a drop-down
  line_rows = {"messages": "Add a Message"}      one line each: a box and a bin per line, and an Add button
  joined = {"chat_on": ("Read", (("chat_on", "Chat"), ("reward_on", "A Reward")))}
                                                 on/offs side by side on one row, each its own setting
  number_only = ("lead",)                        a setting with `ranges` as a number box and its unit, no slider
  off_at_zero = {"unpin_after": ("Unpin on Its Own", 5)}
                                                 a number whose 0 means off: a switch with these words, and the
                                                 number under it only while it's on (it starts there at 5)
  size_picks = {"width": ("height", "Picture Size", (("Full Screen", 1920, 1080), ...))}
                                                 two sizes as one pick by name; another size saved before stays
  as_percent = ("smoothing",)                    a share kept as 0 to 1, typed and shown as 0 to 100 with "%"
  days_times = {"when": "week"}                  a list of days and times, one row each: the first is kept as "when",
                                                 the others as "week" ("Sat 2 PM, Sun 5 PM")
  plus_minus = ("count",)                        a whole number with a - and a + button beside it

The text ones have text(), setText() and textChanged, so the form reads them like a text box.
"""

from __future__ import annotations

import logging

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QCheckBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from sprigcast.app import theme
from sprigcast.app.number_text import CountBox
from sprigcast.core.lang import tr, tt

log = logging.getLogger(__name__)

DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


def _pill_style() -> str:
    from PySide6.QtGui import QColor

    ink = "#0c2b1a" if QColor(theme.ACCENT).lightness() > 120 else "#ffffff"  # (readable on either look's green)
    return (f"QCheckBox {{ background: transparent; color: {theme.LABEL}; border: 1px solid {theme.FIELD_EDGE};"
            f" border-radius: 14px; padding: 5px 11px; font-weight: 700; spacing: 0px; }}"
            # (Dew, build 18: on and off looked the same) filled green while it's on, as a switch is
            f"QCheckBox:checked {{ background: {theme.ACCENT}; color: {ink};"
            f" border: 1px solid {theme.ACCENT}; }}"
            f"QCheckBox:hover:!checked {{ color: {theme.TEXT_BRIGHT}; }}"
            "QCheckBox::indicator { width: 0px; height: 0px; border: none; image: none; }")


class PillCheck(QCheckBox):
    """An on/off as a pill with its word in it: lit and ringed in green while it's on."""

    def __init__(self, words: str, on: bool = False):
        super().__init__(tt(words))
        self.setStyleSheet(_pill_style())
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setChecked(on)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def hitButton(self, pos) -> bool:  # noqa: N802 (the whole pill, not only where the tick would be)
        return self.rect().contains(pos)


def _line(*widgets: QWidget, spacing: int = 6) -> QWidget:
    holder = QWidget()
    row = QHBoxLayout(holder)
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(spacing)
    for widget in widgets:
        row.addWidget(widget)
    return holder


def joined_row(pills: list[PillCheck]) -> QWidget:
    return _line(*pills)


def _day_of(text: str) -> int | None:
    """0 for Monday to 6 for Sunday when the text starts with a day ("Wed", "wednesday 8 PM"), else None."""
    word = str(text or "").strip().split(" ")[0].rstrip(".").lower()
    return next((i for i, day in enumerate(DAYS) if len(word) >= 3 and day.lower().startswith(word)), None)


class DayTime(QWidget):
    """A day and a time, kept as "Friday 7 PM" ("7 PM" for any day). Reads back what was saved until it's changed."""

    textChanged = Signal(str)  # noqa: N815

    def __init__(self, text: str = "", field_style: str = "", placeholder: str = "7:00 PM"):
        super().__init__()
        from sprigcast.app.card import combo

        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        self.day = combo()
        self.day.addItem(tt("Any Day"), -1)
        for i, day in enumerate(DAYS):
            self.day.addItem(tt(day), i)
        self.day.setAccessibleName(tt("Day"))
        self.time = QLineEdit()
        self.time.setStyleSheet(field_style)
        self.time.setPlaceholderText(tr(placeholder))
        self.time.setAccessibleName(tt("Time"))
        self.time.setFixedWidth(104)
        row.addWidget(self.day)
        row.addWidget(self.time)
        self._kept = ""
        self.setText(text)
        self.day.currentIndexChanged.connect(lambda _i: self._changed())
        self.time.textChanged.connect(lambda _t: self._changed())

    def setText(self, text: str) -> None:  # noqa: N802
        text = str(text or "")
        day = _day_of(text)
        for box in (self.day, self.time):
            box.blockSignals(True)
        self.day.setCurrentIndex(0 if day is None else day + 1)
        self.time.setText(text.strip() if day is None else text.strip().partition(" ")[2].strip())
        self.time.setCursorPosition(0)
        for box in (self.day, self.time):
            box.blockSignals(False)
        self._kept = text

    def _changed(self) -> None:
        day, time = self.day.currentData(), self.time.text().strip()
        self._kept = f"{DAYS[day]} {time}" if day >= 0 and time else time
        self.textChanged.emit(self._kept)

    def text(self) -> str:
        return self._kept


def bin_button() -> QPushButton:
    from sprigcast.app import icons
    from sprigcast.app.press_room import give_room

    trash = QPushButton()
    trash.setIcon(QIcon(icons.pixmap("pack:trash", theme.BAD, 17, 2.0)))
    trash.setIconSize(QSize(17, 17))
    trash.setFixedSize(30, 30)
    trash.setStyleSheet(theme.BARE_ICON_STYLE)
    trash.setToolTip(tt("Remove"))
    trash.setAccessibleName(tt("Remove"))
    trash.setCursor(Qt.CursorShape.PointingHandCursor)
    trash.setAutoDefault(False)
    return give_room(trash)


def add_button(words: str) -> QPushButton:
    """The green plus and "Add" under a list of rows, one look for every list (user 2026-12-27, on the raised pill:
    "this add looks clunky"); its full words ("Add a Goal") are its tip."""
    from sprigcast.app.card import plus_button

    return plus_button(words)


def raised_button(words: str) -> QPushButton:
    """A raised "+ …" pill that saves or makes something, rather than adding a line."""
    add = QPushButton(f"+ {tt(words)}")
    add.setStyleSheet(theme.button_style(16, "6px 14px"))
    add.setAccessibleName(tt(words))
    add.setCursor(Qt.CursorShape.PointingHandCursor)
    add.setAutoDefault(False)
    return add


def refit(widget: QWidget) -> None:
    """The pop-up takes its new height once a row came or went."""
    top = widget.window()
    if top is not None and top is not widget and top.isVisible():
        from PySide6.QtCore import QTimer

        QTimer.singleShot(0, top, top.adjustSize)


class LineRows(QWidget):
    """A list kept as one line each: a box and a bin per line, then its Add button."""

    textChanged = Signal(str)  # noqa: N815
    own_row = True  # (Petal's spec) a list takes the row's whole width, with no name beside it

    def __init__(self, text: str, add: str, field_style: str = "", placeholder: str = ""):
        super().__init__()
        self.field_style, self.placeholder = field_style, placeholder
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        box = QVBoxLayout(self)
        box.setContentsMargins(2, 7, 2, 7)
        box.setSpacing(8)
        self.rows_box = QVBoxLayout()
        self.rows_box.setSpacing(8)
        box.addLayout(self.rows_box)
        self.add = add_button(add)
        self.add.clicked.connect(lambda: self._add("", focus=True))
        box.addWidget(self.add, 0, Qt.AlignmentFlag.AlignLeft)
        self.rows: list[tuple[QWidget, QLineEdit]] = []
        self._kept = ""
        self.setText(text)

    def setAccessibleName(self, name: str) -> None:  # noqa: N802 - each line says it too, for screen readers
        super().setAccessibleName(name)
        for _row, edit in self.rows:
            edit.setAccessibleName(name)

    def setText(self, text: str) -> None:  # noqa: N802
        for row, _edit in self.rows:
            row.setParent(None)
            row.deleteLater()
        self.rows = []
        self._kept = str(text or "")
        for words in [line for line in self._kept.splitlines() if line.strip()] or [""]:
            self._add(words)

    def _add(self, words: str, focus: bool = False) -> None:
        edit = QLineEdit(words)
        edit.setStyleSheet(self.field_style)
        edit.setPlaceholderText(tr(self.placeholder))
        edit.setAccessibleName(self.accessibleName())
        edit.setCursorPosition(0)
        edit.textChanged.connect(lambda _t: self._changed())
        trash = bin_button()
        row = _line(edit, trash, spacing=8)
        trash.clicked.connect(lambda: self._remove(row))
        self.rows.append((row, edit))
        self.rows_box.addWidget(row)
        if focus:
            edit.setFocus()
            refit(self)

    def _remove(self, row: QWidget) -> None:
        self.rows = [r for r in self.rows if r[0] is not row]
        row.setParent(None)
        row.deleteLater()
        if not self.rows:
            self._add("")
        self._changed()
        refit(self)

    def _changed(self) -> None:
        self._kept = "\n".join(edit.text().strip() for _row, edit in self.rows if edit.text().strip())
        self.textChanged.emit(self._kept)

    def text(self) -> str:
        return self._kept


def number_row(dialog, key: str, default, value) -> QWidget:
    """A number box inside the setting's own range, its unit beside it."""
    from sprigcast.app.settings_dialog import _snug_number, _TidyNumber, with_commas

    least, most, step, unit = dialog.ranges[key]
    if isinstance(default, float):
        box = _TidyNumber()
        box.setDecimals(2)
    else:
        box, least, most, step = CountBox(), int(least), int(most), int(step)
    box.setRange(least, most)
    box.setSingleStep(step)
    try:
        box.setValue(type(default)(value))
    except (TypeError, ValueError):
        box.setValue(default)
    _snug_number(box, box.textFromValue(most), "")
    with_commas(box, unit)
    dialog.fields[key] = box
    if not unit.strip():
        return box
    words = QLabel(tr(unit.strip()))
    words.setStyleSheet(f"color: {theme.LABEL}; font-weight: 700; background: transparent;")
    return _line(box, words, spacing=8)


def percent_row(dialog, key: str, value) -> QWidget:
    """(Petal 12-31) a share of one, as a percent. The saved number stays 0 to 1."""
    from PySide6.QtGui import QValidator

    from sprigcast.app.settings_dialog import _snug_number, _TidyNumber

    class Percent(_TidyNumber):
        def textFromValue(self, share: float) -> str:  # noqa: N802
            return str(round(share * 100))

        def valueFromText(self, text: str) -> float:  # noqa: N802
            return int(text or 0) / 100

        def validate(self, text: str, at: int):
            if not text:
                return QValidator.State.Intermediate, text, at
            good = text.isdigit() and int(text) <= round(self.maximum() * 100)
            return (QValidator.State.Acceptable if good else QValidator.State.Invalid), text, at

    least, most, step, _unit = dialog.ranges[key]
    box = Percent()
    box.setDecimals(2)
    box.setRange(least, most)
    box.setSingleStep(step)
    try:
        box.setValue(float(value))
    except (TypeError, ValueError):
        box.setValue(float(dialog.defaults[key]))
    _snug_number(box, "100", "")
    dialog.fields[key] = box
    words = QLabel("%")
    words.setStyleSheet(f"color: {theme.LABEL}; font-weight: 700; background: transparent;")
    return _line(box, words, spacing=8)


class DaysTimes(QWidget):
    """(Petal 12-31, Next Stream) one list of days and times: each a row with its bin, then "+ Add". It writes two
    settings, `first` and `rest`; both read back as they were saved until a row is changed."""

    own_row = True
    MOST = 14  # what the Twitch extension is given (next_stream.schedule)

    def __init__(self, first: str, rest: str, field_style: str = ""):
        super().__init__()
        self.field_style = field_style
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        box = QVBoxLayout(self)
        box.setContentsMargins(2, 7, 2, 7)
        box.setSpacing(8)
        self.rows_box = QVBoxLayout()
        self.rows_box.setSpacing(8)
        box.addLayout(self.rows_box)
        self.add = add_button("Add a Day")
        self.add.clicked.connect(lambda: self._next())
        box.addWidget(self.add, 0, Qt.AlignmentFlag.AlignLeft)
        self.rows: list[tuple[QWidget, DayTime, QPushButton]] = []
        self.first, self.rest = _Kept(self, first), _Kept(self, rest)
        self.fill()

    def fill(self) -> None:
        """The rows of what's saved. A day saved with no time of its own ("Wed") plays at the first one's time."""
        for row, _pick, _bin in self.rows:
            row.setParent(None)
            row.deleteLater()
        self.rows = []
        first = self.first.text().strip()
        clock = first if _day_of(first) is None else first.partition(" ")[2].strip()
        self._put(first)
        for part in (p.strip() for p in self.rest.text().replace(";", ",").split(",")):
            if part:
                day = _day_of(part)
                self._put(f"{DAYS[day]} {clock}" if day is not None and " " not in part else part)

    def _put(self, text: str) -> DayTime:
        pick, trash = DayTime(text, self.field_style), bin_button()
        row = QWidget()
        line = QHBoxLayout(row)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(8)
        line.addWidget(pick)
        line.addStretch(1)
        line.addWidget(trash)
        trash.clicked.connect(lambda: self._remove(row))
        pick.textChanged.connect(lambda _t: self._changed())
        self.rows.append((row, pick, trash))
        self.rows_box.addWidget(row)
        self._ends()
        return pick

    def _ends(self) -> None:
        for _row, _pick, trash in self.rows:
            trash.setVisible(len(self.rows) > 1)  # (the last one is changed, not taken away)
        self.add.setVisible(len(self.rows) < self.MOST)

    def _next(self) -> None:
        """A new row: the next day that isn't in the list, at the last row's time."""
        last = self.rows[-1][1]
        taken = {pick.day.currentData() for _row, pick, _bin in self.rows}
        after = max(-1, last.day.currentData())
        day = next((d % 7 for d in range(after + 1, after + 8) if d % 7 not in taken), (after + 1) % 7)
        self._put(f"{DAYS[day]} {last.time.text().strip() or '7 PM'}").day.setFocus()
        self._changed()
        log.info("settings: a day added, %d in the list", len(self.rows))
        refit(self)

    def _remove(self, row: QWidget) -> None:
        self.rows = [r for r in self.rows if r[0] is not row]
        row.setParent(None)
        row.deleteLater()
        self._ends()
        self._changed()
        log.info("settings: a day taken away, %d in the list", len(self.rows))
        refit(self)

    def _changed(self) -> None:
        texts = [pick.text().strip() for _row, pick, _bin in self.rows if pick.time.text().strip()]
        self.first.keep(texts[0] if texts else "")
        self.rest.keep(", ".join(texts[1:]))


class _Kept(QWidget):
    """One of the list's two settings, read and set like a text box; never shown."""

    textChanged = Signal(str)  # noqa: N815

    def __init__(self, home: DaysTimes, text: str):
        super().__init__(home)
        self.hide()
        self.home, self._text = home, str(text or "")

    def text(self) -> str:
        return self._text

    def keep(self, text: str) -> None:
        if text != self._text:
            self._text = text
            self.textChanged.emit(text)

    def setText(self, text: str) -> None:  # noqa: N802 (Start Over, an app)
        self.keep(str(text or ""))
        self.home.fill()


def size_pick(dialog, key: str) -> QWidget:
    """(Petal 12-31) a width and a height as one pick by name. The two numbers stay the saved settings, unseen."""
    from sprigcast.app.settings_dialog import combo

    second, _name, sizes = dialog._cls.size_picks[key]
    holder = QWidget()
    boxes = []
    for k in (key, second):
        box = QSpinBox(dialog)  # (not in the row: a card's number boxes stand in one column)
        box.setRange(0, 100000)
        try:
            box.setValue(int(dialog._opened_with.get(k, dialog.defaults[k])))
        except (TypeError, ValueError):
            box.setValue(int(dialog.defaults[k]))
        box.hide()
        dialog.fields[k] = box
        boxes.append(box)
    pick = combo()
    for name, wide, tall in sizes:
        pick.addItem(tt(name), (wide, tall))

    def now(*_a) -> None:  # (set from elsewhere too: Start Over, an app)
        size = (boxes[0].value(), boxes[1].value())
        at = next((i for i in range(pick.count()) if tuple(pick.itemData(i)) == size), -1)
        if at < 0:
            log.info("settings: %s by %s isn't one of its sizes: kept", *size)
            pick.addItem(tt("Your Own Size"), size)
            at = pick.count() - 1
        pick.setCurrentIndex(at)

    def picked(at: int) -> None:
        for box, value in zip(boxes, pick.itemData(at)):
            box.blockSignals(True)  # (one after the other: the first alone is no size)
            box.setValue(value)
            box.blockSignals(False)
        boxes[1].valueChanged.emit(boxes[1].value())

    now()
    pick.currentIndexChanged.connect(picked)
    for box in boxes:
        box.valueChanged.connect(now)
    line = QHBoxLayout(holder)
    line.setContentsMargins(0, 0, 0, 0)
    line.addWidget(pick)
    holder.pick = pick
    return holder


def plus_minus_row(dialog, key: str, default: int, value) -> QWidget:
    """A count you nudge: - and + round its number box."""
    from sprigcast.app.settings_dialog import _snug_number, with_commas

    box = CountBox()
    box.setRange(0, 100000)
    try:
        box.setValue(int(value))
    except (TypeError, ValueError):
        box.setValue(default)
    _snug_number(box, str(box.value()))
    with_commas(box)
    dialog.fields[key] = box
    ends = []
    for sign, tip, nudge in (("\u2212", "One Less", box.stepDown), ("+", "One More", box.stepUp)):
        button = QPushButton(sign)
        button.setStyleSheet(theme.button_style(14, "0px"))
        button.setFixedSize(40, 30)
        button.setToolTip(tt(tip))
        button.setAccessibleName(tt(tip))
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setAutoDefault(False)
        button.clicked.connect(lambda _c=False, nudge=nudge: nudge())
        ends.append(button)
    return _line(ends[0], box, ends[1], spacing=8)


def field_for(dialog, key: str, default, value, field_style: str) -> QWidget | None:
    """The plugin's own kind of control for this setting (its fields put on the form), or None for the usual one."""
    cls = dialog._cls
    if cls is None:
        return None
    joined = dict(getattr(cls, "joined", None) or {})
    if key in joined:
        pills = []
        from sprigcast.app import shown_places

        gone = shown_places.hidden()
        for k, words in joined[key][1]:
            if k in gone and any(p not in gone for p, _words in joined[key][1]):
                dialog._kept[k] = dialog._opened_with.get(k, dialog.defaults.get(k))
                continue
            pill = PillCheck(words, bool(dialog._opened_with.get(k, dialog.defaults.get(k))))
            dialog.fields[k] = pill
            pills.append(pill)
        return joined_row(pills)
    if key in tuple(getattr(cls, "number_only", None) or ()) and key in dialog.ranges:
        return number_row(dialog, key, default, value)
    if key in dict(getattr(cls, "size_picks", None) or {}):
        return size_pick(dialog, key)
    if key in tuple(getattr(cls, "as_percent", None) or ()):
        return percent_row(dialog, key, value)
    days = dict(getattr(cls, "days_times", None) or {})
    if key in days:
        rest = days[key]
        rows = DaysTimes(str(value or ""), str(dialog._opened_with.get(rest, dialog.defaults[rest]) or ""), field_style)
        dialog.fields[key], dialog.fields[rest] = rows.first, rows.rest
        return rows
    if key in tuple(getattr(cls, "plus_minus", None) or ()):
        return plus_minus_row(dialog, key, default, value)
    if key in tuple(getattr(cls, "pick_pills", None) or ()):
        from sprigcast.app.leaf_pops import crisp_pill
        from sprigcast.app.media_dialog import Choice

        dialog.fields[key] = crisp_pill(Choice(dialog.choices[key], value, pill=True, stretch=False, wrap=True))
    elif key in dict(getattr(cls, "line_rows", None) or {}):
        dialog.fields[key] = LineRows(str(value or ""), cls.line_rows[key], field_style)
    else:
        return None
    return dialog.fields[key]


def off_switch(dialog, key: str, row: QWidget) -> QWidget:
    """(user 2026-12-27 "it ask for numbers so having off makes no sense") the number's row under a switch of its
    own, shown while it's on. Still the one saved setting: off is 0, so older gardens open as they were."""
    from sprigcast.app import settings_parts
    from sprigcast.app.live_stage import Switch

    words, start = dialog._cls.off_at_zero[key]
    box = dialog.fields[key]
    switch = Switch()
    holder = QWidget()
    lay = QVBoxLayout(holder)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(settings_parts.ROW_GAP)
    head = settings_parts.SetRow(tt(words), switch)
    if row.toolTip():
        head.setToolTip(row.toolTip())
    lay.addWidget(head)
    lay.addWidget(row)
    row.setProperty("offAtZero", True)
    kept = [box.value() or start]

    def show(on: bool) -> None:
        box.setMinimum(1 if on else 0)
        row.setVisible(on)

    def turned(on: bool) -> None:
        if not on:
            kept[0] = box.value() or kept[0]
        show(on)
        box.setValue(kept[0] if on else 0)
        if getattr(dialog, "step_page", None) is not None:
            dialog._show_rows()  # its unit's column is as wide as what shows now
        refit(holder)

    def changed(now) -> None:  # (set from elsewhere: a look, Start Over)
        if bool(now) != switch.isChecked():
            switch.setChecked(bool(now))
    switch.setChecked(box.value() > 0)
    show(switch.isChecked())
    switch.toggled.connect(turned)
    box.valueChanged.connect(changed)
    holder.switch = switch
    return holder


def joined_under(cls) -> set[str]:
    """The settings shown on another one's row (`joined`), which get no row of their own."""
    joined = dict(getattr(cls, "joined", None) or {})
    return {k for lead, (_name, pairs) in joined.items() for k, _words in pairs if k != lead} | {
        spec[0] for spec in dict(getattr(cls, "size_picks", None) or {}).values()} | set(
        dict(getattr(cls, "days_times", None) or {}).values())
