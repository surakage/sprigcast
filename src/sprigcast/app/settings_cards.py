"""Settings' pages as cards (Petal pc-08 settings2, user 12-29 "they look good"): one page each, no tabs. A card is a
62 px head (its line icon, its name, at most one fact, its one action on the right) and one line per setting. A page
shares its cards over three columns, two on a smaller window, and every line on it is as tall as the others: up to 60,
down to 45."""

from __future__ import annotations

from collections.abc import Callable
import logging

from PySide6.QtCore import QCoreApplication, QEvent, QObject, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QButtonGroup,
    QHBoxLayout,
    QLabel,
    QLayout,
    QRadioButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from sprigcast.app import theme
from sprigcast.app.settings_parts import CardRow, PictureCard
from sprigcast.core.lang import tr, tt

log = logging.getLogger(__name__)

HEAD = 62
ROW_LEAST, ROW_MOST = 45, 60
GAP = 14
FOOT = 10  # above a card's first line and under its last
LEVEL = 24  # a column ends on the same line as the tallest when that makes its lines at most this much taller


def hidden(widget: QWidget) -> bool:
    """Hidden on purpose, not merely not shown yet."""
    return widget.isHidden() and widget.testAttribute(Qt.WidgetAttribute.WA_WState_ExplicitShowHide)


def held(*things: QWidget | str, gap: int = 8) -> QWidget:
    """Several things on one line's right side: words are the quiet ones ("days")."""
    holder = QWidget()
    row = QHBoxLayout(holder)
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(gap)
    for thing in things:
        if isinstance(thing, str):
            words = QLabel(thing)
            words.setObjectName("cardRowSay")
            thing = words
        row.addWidget(thing, 0, Qt.AlignmentFlag.AlignVCenter)
    return holder


class _Number(QSpinBox):
    """(Dew, overnight 01-02: Distance took 999 as 99 without a word) a number past the largest is taken, then set to
    the largest, and the box says so."""

    def validate(self, text: str, at: int):  # noqa: N802
        from PySide6.QtGui import QValidator

        state, text, at = super().validate(text, at)
        if state == QValidator.State.Invalid and text.strip().isdigit():
            return QValidator.State.Intermediate, text, at
        return state, text, at

    def fixup(self, text: str) -> str:  # noqa: N802
        if text.strip().isdigit() and int(text) > self.maximum():
            from PySide6.QtCore import QPoint
            from PySide6.QtWidgets import QToolTip

            log.info("settings: %s took %s as its largest, %d", self.accessibleName() or "a number", text.strip(),
                     self.maximum())
            QToolTip.showText(self.mapToGlobal(QPoint(0, self.height())), tt("Up to {n}", n=self.maximum()), self)
            return str(self.maximum())
        return super().fixup(text) or text


def number(value: int, least: int, most: int, name: str = "", width: int = 0, box: QSpinBox | None = None) -> QSpinBox:
    """A number you type: no arrows, as wide as its longest value."""
    box = box if box is not None else _Number()
    box.setRange(least, most)
    box.setValue(int(value))
    box.setKeyboardTracking(False)  # (a typed 120 isn't 12 on its way)
    box.setAlignment(Qt.AlignmentFlag.AlignCenter)
    box.setObjectName("cardNumber")  # (its arrows are hidden by the style: NoButtons hides the number too)
    box.setProperty("snug", True)
    box.setFixedWidth(width or max(56, 28 + 10 * max(len(str(least)), len(str(most)))))
    if name:
        box.setAccessibleName(tr(name))
    return box


class Tenths(QSpinBox):
    """A number with one decimal, counted in tenths: value() 9 reads "0.9"."""

    def textFromValue(self, value: int) -> str:  # noqa: N802
        return self.locale().toString(value / 10, "f", 1)

    def valueFromText(self, text: str) -> int:  # noqa: N802
        number, ok = self.locale().toDouble(text.strip())
        if not ok:
            try:
                number = float(text.strip().replace(",", "."))
            except ValueError:
                return self.value()
        return round(number * 10)

    def validate(self, text: str, at: int):  # noqa: N802
        from PySide6.QtGui import QValidator

        good = all(c.isdigit() or c in ".," for c in text) and sum(c in ".," for c in text) <= 1
        if not good:
            return QValidator.State.Invalid, text, at
        whole = any(c.isdigit() for c in text) and self.minimum() <= self.valueFromText(text) <= self.maximum()
        return (QValidator.State.Acceptable if whole else QValidator.State.Intermediate), text, at


def line(name: str, control: QWidget | QLayout | None = None, *, tip: str = "", lead: QWidget | None = None,
         say: str = "", units: float = 1.0) -> CardRow:
    """One setting: its name at the left, its control at the right."""
    if isinstance(control, QLayout):
        holder = QWidget()
        control.setContentsMargins(0, 0, 0, 0)
        holder.setLayout(control)
        control = holder
    row = CardRow(tt(name), control, lead=lead, say=say)
    row.units = units
    if tip and control is not None:
        control.setToolTip(tr(tip))
    if control is not None:
        row.setToolTip(control.toolTip())
        from sprigcast.app.live_stage import Switch

        if isinstance(control, Switch):  # (the whole line switches it)
            row.setCursor(Qt.CursorShape.PointingHandCursor)
    return row


class Block(CardRow):
    """Something wider than one line in a card (the theme tiles, the preview): as tall as it needs, never stretched."""

    def __init__(self, inner: QWidget, top: int = 12, bottom: int = 12):
        super().__init__("")
        self.units = 0.0
        while self.layout().count():
            item = self.layout().takeAt(0)
            if item.widget() is not None:
                item.widget().hide()
        self.label.hide()
        self.layout().setContentsMargins(0, top, 0, bottom)
        self.layout().addWidget(inner, 1)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)


class Under(CardRow):
    """A line with something as wide as the card under its name and control (a level under its device)."""

    def __init__(self, name: str, control: QWidget | None, under: QWidget, units: float = 1.75):
        super().__init__(tt(name) if name else "", control)
        self.units = units
        row = self.layout()
        while row.count():
            row.takeAt(0)
        both = QVBoxLayout()
        both.setSpacing(9)
        top = QHBoxLayout()
        top.setSpacing(11)
        top.addWidget(self.label, 1)
        if control is not None:
            top.addWidget(control)
        both.addStretch(1)
        both.addLayout(top)
        both.addWidget(under)
        both.addStretch(1)
        row.addLayout(both, 1)


class Ring(QRadioButton):
    """A 20 px ring: a thick one in the pick's colour when it's the one chosen."""

    SIZE = 20

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFixedSize(self.SIZE, self.SIZE)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def hitButton(self, pos) -> bool:  # noqa: N802
        return self.rect().contains(pos)

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        wide = 6 if self.isChecked() else 2
        ink = QColor(theme.TEXT_BRIGHT if self.isChecked() or self.hasFocus() or self.underMouse() else theme.MUTED)
        if not self.isEnabled():
            ink.setAlpha(110)
        p.setPen(QPen(ink, wide))
        p.setBrush(Qt.BrushStyle.NoBrush)
        inset = wide / 2 + 0.5
        p.drawEllipse(QRectF(self.rect()).adjusted(inset, inset, -inset, -inset))
        p.end()


def ring_line(name: str, sub: str = "", units: float = 1.2) -> CardRow:
    """One choice of a few with more to say: its ring first, then its name over what it is. row.control is the ring."""
    ring = Ring()
    ring.setAutoExclusive(False)
    row = line(name, lead=ring, units=units)
    row.control = ring  # (a click anywhere on the line picks it)
    row.setCursor(Qt.CursorShape.PointingHandCursor)
    ring.setAccessibleName(f"{tt(name)}, {sub}" if sub else tt(name))
    row.set_sub(sub)
    return row


class Radios(QObject):
    """One choice of a few, a line each with its ring at the right. Read like Segmented: picked, buttons, value()."""

    picked = Signal(object)

    def __init__(self, choices, value, parent: QObject | None = None):
        super().__init__(parent)
        self.group = QButtonGroup(self)
        self.buttons: dict[object, Ring] = {}
        self.rows: list[CardRow] = []
        for data, name in choices:
            ring = self.buttons[data] = Ring()
            self.group.addButton(ring)
            ring.clicked.connect(lambda _=False, d=data: self.picked.emit(d))
            row = line(name, ring)
            row.setCursor(Qt.CursorShape.PointingHandCursor)
            self.rows.append(row)
        self.set_value(value)

    def value(self):
        return next((d for d, b in self.buttons.items() if b.isChecked()), None)

    def set_value(self, value) -> None:
        if value in self.buttons:
            self.buttons[value].setChecked(True)


class SetCard(PictureCard):
    """A Settings card. Its head only says what it is: nothing there to press but its action."""

    HEAD = HEAD

    def __init__(self, icon: str, name: str, fact: str = "", action: QWidget | None = None,
                 parent: QWidget | None = None):
        super().__init__(icon, name, parent)
        self.head.still()
        self.arrow.hide()
        self.changed: Callable[[], None] | None = None  # the page's: a line came or went
        self.lay_now: Callable[[], None] | None = None  # the page's: its lines were made again, laid out at once
        self.action = action
        self.leads = False
        if action is not None:
            self.head.layout().insertWidget(self.head.layout().indexOf(self.arrow), action)
        self.set_say(fact)

    def title(self) -> str:
        return self.name.text()

    def set_say(self, words: str, need: bool = False) -> None:
        super().set_say(words, need)
        self.button.hide()
        self.arrow.setVisible(self.leads)
        self.say.setVisible(bool(words))

    def leads_on(self, tip: str = "") -> SetCard:
        """Its head opens more of it (a window of its own): a chevron at its right end, `opened` when pressed."""
        self.leads, self.head.quiet = True, False
        self.head.setCursor(Qt.CursorShape.PointingHandCursor)
        self.head.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.head.setAccessibleName(self.title())
        self.head.setToolTip(tr(tip) if tip else "")
        self.arrow.show()
        return self

    def fact_label(self, label: QLabel, gap: int = 8) -> None:
        """A label of the page's own beside the fact line (Updates: "Checking…")."""
        words = self.head.layout().itemAt(1).layout()
        both = QHBoxLayout()
        both.setSpacing(gap)
        at = words.indexOf(self.say)
        words.removeWidget(self.say)
        self.say.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
        both.addWidget(self.say)
        both.addWidget(label, 1)
        words.insertLayout(at, both)

    def _fit(self) -> None:
        if self.say.sizePolicy().horizontalPolicy() == QSizePolicy.Policy.Ignored:
            super()._fit()
        else:
            self.say.setText(getattr(self, "_words", ""))

    def add(self, *rows: CardRow, at: int | None = None) -> SetCard:
        for i, row in enumerate(rows, len(self.rows) if at is None else at):
            row.units = getattr(row, "units", 1.0)
            self.rows_box.insertWidget(i, row, round(row.units * 100))
            self.rows.insert(i, row)
            row.installEventFilter(self)
        self._last()
        return self

    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        if event.type() in (QEvent.Type.ShowToParent, QEvent.Type.HideToParent):
            self._last()
            if self.changed is not None:
                self.changed()
        return False

    def hold(self, on: bool) -> None:
        """Its lines can't be changed now (live, or recording)."""
        for row in self.rows:
            row.setEnabled(not on)

    def head_only(self, on: bool) -> None:
        """Nothing under its head: no strip of empty card there either."""
        self.rows_box.parentWidget().setVisible(not on)
        self.layout().setContentsMargins(1, 0, 1, 0 if on else 6)

    def lines(self) -> float:
        """How many lines tall it is."""
        return sum(r.units for r in self.rows if not hidden(r))

    def block(self) -> int:
        """The height its Blocks take, whatever a line is."""
        return sum(r.minimumSizeHint().height() for r in self.rows if not r.units and not hidden(r))

    def set_line(self, height: float) -> None:
        for row in self.rows:
            if row.units:
                row.setMinimumHeight(int(height * row.units))


class PageCards(QWidget):
    """One page: its cards in columns, given as they're drawn on a wide window."""

    LEAST = 330  # a column is never narrower than this, or than its widest card needs

    def __init__(self, *columns: list[SetCard], parent: QWidget | None = None, most: int = ROW_MOST,
                 even: bool = False):
        """most: how tall a line may get (less on a page with a long list of them). even: every line is that tall, and
        the columns end where they end."""
        super().__init__(parent)
        self.most, self.even = most, even
        self.columns = [[card for card in column if card is not None] for column in columns]
        self.count = 0
        self._waiting = self._settle_waits = self._owed = False
        self._held = 0
        page = QVBoxLayout(self)
        page.setContentsMargins(0, 0, 0, 0)
        page.setSpacing(GAP)
        self.band = QWidget()
        self.band.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        self.across = QHBoxLayout(self.band)
        self.across.setContentsMargins(0, 0, 0, 0)
        self.across.setSpacing(GAP)
        page.addWidget(self.band, 0, Qt.AlignmentFlag.AlignTop)  # (at the top even while its new height settles)
        page.addStretch(1)
        self._port: QWidget | None = None
        self._take_in()
        self._lay()

    def _take_in(self) -> None:
        for card in self.cards():
            if card.parentWidget() is not self.band:
                card.setParent(self.band)
                card.changed, card.lay_now = self._later, self._lay_now
                card.installEventFilter(self)

    def cards(self) -> list[SetCard]:
        return [card for column in self.columns for card in column]

    def card(self, title: str) -> SetCard | None:
        wanted = {title.lower(), tt(title).lower()}
        return next((c for c in self.cards() if c.title().lower() in wanted), None)

    def arrange(self, *columns: list[SetCard]) -> None:
        """The same cards in other columns (Expert on or off)."""
        columns = [list(column) for column in columns]
        if columns != self.columns:
            self.columns = columns
            self._take_in()
            self._later()

    # Laying out ----------------------------------------------------------------------

    def _later(self) -> None:
        if not self._waiting:
            self._waiting = True
            QTimer.singleShot(0, self, self._now)

    def _now(self) -> None:
        self._waiting = False
        self._lay()

    def _lay_now(self) -> None:
        """At once: laid out a tick later, a card made again on screen cut its last line until then."""
        self._lay()
        if self.isVisible():
            self._settle()

    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        if watched is self._port:
            if event.type() == QEvent.Type.Resize:
                self._later()
        elif event.type() in (QEvent.Type.ShowToParent, QEvent.Type.HideToParent):
            if watched.parentWidget() is self.band:  # (a card moved on to another part: that part lays it out)
                self._later()
        return False

    def _fits(self, width: int) -> int:
        most = len(self.columns)
        shown = [c for c in self.cards() if not hidden(c)]
        need = max([self.LEAST] + [c.minimumSizeHint().width() for c in shown])
        return max(1, min(most, (width + GAP) // (need + GAP)))

    def _shared(self, count: int) -> list[list[SetCard]]:
        """The cards over `count` columns: as drawn, or on a smaller window each one to the shortest column so far,
        read across the drawn columns' first cards, then their second."""
        kept = [[c for c in column if not hidden(c)] for column in self.columns]
        if count >= len(kept):
            return kept
        order = sorted(((at, side, card) for side, column in enumerate(kept) for at, card in enumerate(column)),
                       key=lambda t: t[:2])
        out: list[list[SetCard]] = [[] for _ in range(count)]
        tall = [0.0] * count
        for _at, _side, card in order:
            to = tall.index(min(tall))
            out[to].append(card)
            tall[to] += HEAD + FOOT + GAP + card.lines() * ROW_LEAST + card.block()
        return out

    def _room(self) -> int:
        """Its width, less what its columns push it past the window's edge (they hold it as wide as they are)."""
        page = self._port.parentWidget().widget() if self._port is not None else None
        return self.width() - (max(0, page.width() - self._port.width()) if page is not None else 0)

    def held(self):
        """Lays put off while this runs, then one: a page that moves its cards about lays each part once, not at every
        width it passes on the way (Dew, build 16: 26 lays for one Hotkeys search)."""
        from contextlib import contextmanager

        @contextmanager
        def hold():
            self._held += 1
            try:
                yield
            finally:
                self._held -= 1
                if not self._held and self._owed:
                    self._owed = False
                    self._lay()

        return hold()

    def _lay(self) -> None:
        if self._held:
            self._owed = True
            return
        import time

        began = time.perf_counter()
        try:
            self._lay_cards()
        finally:
            took = 1000 * (time.perf_counter() - began)
            if took >= 50:  # (Dew, build 15: a search held 345 ms in here; how often, and how many cards, says why)
                self.__dict__["_slow_lays"] = self.__dict__.get("_slow_lays", 0) + 1
                log.info("settings: laying out %d cards took %.0f ms (slow %d times on this page)",
                         len(self.cards()), took, self._slow_lays)

    def _lay_cards(self) -> None:
        width = self._room() if self.isVisible() else 1200
        columns = self._shared(self._fits(width))
        while self.across.count():  # last time's columns: their cards come out, they go
            inner = self.across.takeAt(0).layout()
            while inner is not None and inner.count():
                inner.takeAt(0)
            if inner is not None:
                inner.deleteLater()
        self.count = len(columns)
        height = self._line(columns)
        tall = [sum(self._height(c, height) for c in column) + GAP * max(0, len(column) - 1) for column in columns]
        for column, its in zip(columns, tall, strict=True):
            box = QVBoxLayout()
            box.setContentsMargins(0, 0, 0, 0)
            box.setSpacing(GAP)
            lines = sum(card.lines() for card in column)
            level = not self.even and lines > 0 and max(tall) - its <= LEVEL * lines
            # its lines take the room themselves: a layout's stretch would share the whole height, not what's over
            tall_line = height + (max(tall) - its) / lines if level else height
            for card in column:
                card.set_line(tall_line)
                box.addWidget(card)
            if not level:
                box.addStretch(1)
            if column:
                self.across.addLayout(box, 1)
        empty = sum(1 for column in columns if not column)  # its room stays open: the others are no wider for it
        self.across.setContentsMargins(0, 0, empty * round((width + GAP) / len(columns)) if empty else 0, 0)
        if not self._settle_waits:  # (Dew, build 16: one a lay, 32 for one Hotkeys search, each laying out every
            self._settle_waits = True  # card again: once a tick is enough)
            QTimer.singleShot(0, self, self._settle_soon)

    def _settle_soon(self) -> None:
        self._settle_waits = False
        self._settle()

    def _settle(self) -> None:
        """The page as tall as its cards are now: lines made shorter while it was being shown left the old height (the
        page began lower, and scrolled a little)."""
        cards = self.cards()
        around, holder = [], self.parentWidget()  # out to what the scroll area holds
        while holder is not None and holder is not self._port:
            around.append(holder)
            holder = holder.parentWidget()
        if self._port is None:
            del around[1:]
        for widget in (*(card.rows_box.parentWidget() for card in cards), *cards, self.band, self, *around):
            layout = widget.layout()
            if layout is not None:
                layout.invalidate()
                layout.activate()
                widget.updateGeometry()
        if self._port is not None:  # the page gets its new height now, not on a later event
            QCoreApplication.sendEvent(self._port.parentWidget(), QEvent(QEvent.Type.LayoutRequest))

    @staticmethod
    def _height(card: SetCard, height: int) -> float:
        # (a card whose head grew for a wrapped second line: Away Mode in Spanish) its own head's height
        return getattr(card, "HEAD", HEAD) + FOOT + sum(max(int(height * r.units), r.minimumSizeHint().height())
                                 for r in card.rows if not hidden(r))

    def _above(self) -> int:
        """(Petal, Account's delete banner) what the page holds over its cards takes its room first: without this the
        lines were laid for the whole view, grew to about 77 px and the last card was cut at the bottom."""
        page = self.layout()
        taken = 0
        for i in range(page.indexOf(self.band)):
            widget = page.itemAt(i).widget()
            if widget is not None and not widget.isHidden():
                taken += widget.sizeHint().height() + page.spacing()
        return taken

    def _line(self, columns: list[list[SetCard]]) -> int:
        """How tall every line on the page is: as tall as the fullest column has room for."""
        if self.even:
            return self.most
        room = self._port.height() if self._port is not None and self.isVisible() else 0
        room -= self._above()
        heights = [self.most]
        for column in columns:
            need = sum(card.lines() for card in column)
            if need:
                fixed = sum(getattr(card, "HEAD", HEAD) + FOOT + card.block() for card in column) + GAP * (len(column) - 1)
                heights.append((room - fixed) / need)
        return int(max(ROW_LEAST, min(heights)))

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if event.size().width() != event.oldSize().width():
            self._lay()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        holder = self.parentWidget()
        while holder is not None and not isinstance(holder, QScrollArea):
            holder = holder.parentWidget()
        if holder is not None and self._port is not holder.viewport():
            self._port = holder.viewport()
            self._port.installEventFilter(self)
        self._lay()


def scrolled(page: QWidget) -> QScrollArea:
    """The page scrolls only when it doesn't fit."""
    from sprigcast.app.output_page import _scrolled

    return _scrolled(page)


__all__ = ["HEAD", "Block", "PageCards", "Radios", "Ring", "SetCard", "Tenths", "Under", "held", "hidden", "line", "number", "ring_line", "scrolled"]
