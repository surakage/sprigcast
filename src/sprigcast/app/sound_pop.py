"""A sound's settings as a pop-up (0.7 layout, approved 2026-12-22): what you use most on the first page, the rest
one click away under More.

First page: the sound's icon, name, pencil and type, Mute and ×; then Hear It (how loud it comes in and goes out) or, for a sound file, Preview (its picture, Play); beside it
Source or File, Volume, Monitor, Filters and Plays In (a file: Loop and Start Over When Shown). More holds Balance,
Mono, Delay, Music Mode, Low Delay, Goes To, Leaf Record, Type and ducking, and a file's playlist and playback.
The widgets are TunePage's own, so every change still applies at once, through its on_change.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable

from PySide6.QtCore import QPoint, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractButton,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from sprigcast.app import card, icons, theme
from sprigcast.app.card import PILL_SHAPE, CardDialog
from sprigcast.app.live_stage import Elided, Switch, ThinMeter
from sprigcast.app.sound_card import GROUP_COLOURS, Sound, TunePage
from sprigcast.core.lang import tr, tt

log = logging.getLogger(__name__)

WIDTH = 1000  # (mockup: 1220 at its scale; two cards of about 470 each)
LABEL_W = 116


def _disc(icon: str, tip: str, checkable: bool = False) -> QPushButton:
    button = QPushButton()
    button.setStyleSheet(theme.disc_style(30))
    button.setFixedSize(30, 30)
    button.setIcon(icons.icon(icon, theme.DISC_ICON, 16))
    button.setIconSize(QSize(15, 15))
    button.setCheckable(checkable)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setToolTip(tt(tip))
    button.setAccessibleName(tt(tip))
    return button


def _label(text: str, width: int | None = LABEL_W) -> QLabel:
    label = QLabel(tt(text))
    label.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; background: transparent;")
    bold = label.font()
    bold.setWeight(bold.Weight.Bold)  # (in the font itself: a sheet's weight didn't reach these labels)
    label.setFont(bold)
    if width:
        label.setFixedWidth(width)
    return label


def _row(*widgets, stretch_at: int | None = None) -> QHBoxLayout:
    row = QHBoxLayout()
    row.setSpacing(12)
    for i, widget in enumerate(widgets):
        if widget is None:
            row.addStretch(1)
        elif isinstance(widget, QHBoxLayout):
            row.addLayout(widget)
        else:
            row.addWidget(widget, 1 if i == stretch_at else 0)
    return row


def _value_width(*texts: str) -> int:
    """A value box just wide enough for its longest value in bold, with a 10 px gap each side."""
    from PySide6.QtGui import QFont, QFontMetrics

    bold = QFont()
    bold.setWeight(QFont.Weight.Bold)
    metrics = QFontMetrics(bold)
    return max(metrics.horizontalAdvance(tr(t)) for t in texts) + 2 * 10 + 4


VALUE_BOX = (f"QLineEdit {{ background: {theme.FIELD}; border: 1px solid {theme.FIELD_EDGE}; border-radius: 10px;"
             f" padding: 5px 10px; color: {theme.TEXT_BRIGHT}; font-weight: 700; }}"
             f"QLineEdit:focus {{ border-color: {theme.ACCENT}; }}")
VOLUME_RANGE = (-60, 12)  # dB, as the slider
BALANCE_RANGE = (-100, 100)  # minus to the left, plus to the right


def goes_pill() -> str:
    """(user 2026-12-05 "update the buttons") Goes To in the app's look: a raised pill with a visible edge, and the
    same silver as every pick when it's on; quiet, never hidden, when Only leaves it nowhere to go."""
    return (f"QPushButton#goesPill {{ background: {theme.BUTTON}; color: {theme.TEXT_BRIGHT};"
            f" border: 1px solid {theme.BUTTON_EDGE}; border-radius: 15px; min-height: 28px; max-height: 28px;"
            " padding: 0px 14px; font-weight: 700; }"
            f"QPushButton#goesPill:hover {{ background: {theme.BUTTON_HOVER}; border-color: {theme.BUTTON_EDGE_HOVER}; }}"
            + theme.pick_checked("QPushButton#goesPill")
            + f"QPushButton#goesPill:disabled {{ background: transparent; color: {theme.MUTED};"
            f" border: 1px dashed {theme.BUTTON_OFF_EDGE}; }}")


def monitor_pick() -> str:
    """Off | On | Only as every pick-one switch (Live | Build): the silver on the one picked; switched off (desktop
    sound) it reads faded, so it never looks like it should work."""
    from sprigcast.app.segmented import segmented_style

    return (segmented_style().replace("font-weight: 500", "font-weight: 700")
            + theme.pick_checked("QFrame#segmented QPushButton")
            + f"QFrame#segmented QPushButton:disabled {{ color: {theme.MUTED}; }}")


def read_number(text: str, least: int, most: int) -> int | None:
    """A number typed in a value box ("-12 dB", "+3", "−7", "0"), kept in range; None if there's none."""
    found = re.search(r"[-+\u2212]?\s*\d+", text or "")
    if not found:
        return None
    value = int(found.group().replace("\u2212", "-").replace(" ", ""))
    return max(least, min(most, value))


class DeviceBox(card.ElideCombo):
    """A mic's or desktop sound's Source drop-down (user 2026-12-05: "a drop down would be better… save space
    and time"): every device of its kind, filled again each time it opens for what's plugged in now. Picking one
    switches the sound to it at once, as every other change in this pop-up does."""

    def __init__(self, refill: Callable[[], tuple[list[str], list[str]] | None], picked: Callable[[str], None]):
        super().__init__()
        from sprigcast.app.starter import combo_style

        self.refill, self.picked = refill, picked
        self.names: list[str] = []
        self.setObjectName("soundDevice")
        self.setStyleSheet(combo_style())
        self.setFixedHeight(card.BOX_HEIGHT)
        self.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.setMinimumContentsLength(12)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMaxVisibleItems(14)
        self.view().setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self.setToolTip(tr("Where this sound comes from"))
        self.setAccessibleName(tr("Source"))
        self.activated.connect(self._activated)

    def show_device(self, device: str, fresh: bool = False) -> None:
        """Pick `device` in the list (listing the devices first when there are none yet, or `fresh`)."""
        if fresh or not self.names or device not in self.names:
            self._fill(device)
        self.blockSignals(True)
        self.setCurrentIndex(self.names.index(device) if device in self.names else 0)
        self.blockSignals(False)
        self.setToolTip(self.currentText())

    def _fill(self, device: str) -> None:
        choices = self.refill() or (["default"], [tr("Default")])
        names, labels = list(choices[0]), list(choices[1])
        if device not in names:  # not plugged in now: still shown, and picked
            names.append(device)
            labels.append(device)
        self.names = names
        self.blockSignals(True)
        self.clear()
        self.addItems(labels)
        self.blockSignals(False)

    def showPopup(self) -> None:
        current = self.names[self.currentIndex()] if 0 <= self.currentIndex() < len(self.names) else "default"
        self.show_device(current, fresh=True)
        super().showPopup()

    def _activated(self, at: int) -> None:
        if 0 <= at < len(self.names):
            self.setToolTip(self.currentText())
            self.picked(self.names[at])


FILE_COLOUR = "#e8702e"  # a sound file's own, as its tile
ROW_NAME_W = 92  # names on the first page: every box and slider starts on one line


# (0.8 flat, Hemlock 12-25) a setting is a flat row on the pane over one hairline
ROW_STYLE = (f"#soundLine {{ background: transparent; border: none; border-bottom: 1px solid {theme.PANE_LINE};"
             " border-radius: 0px; }")


class Row(QFrame):
    """One setting: its name at the left, its control after it, on a raised row with the app's card edge."""

    def __init__(self, name: str, *widgets, stretch_at: int | None = None, wide: bool = False):
        """stretch_at: which control takes the room (else they sit at the right end); wide: the name is as long as
        its words, for rows with only a switch."""
        super().__init__()
        self.setObjectName("soundLine")
        self.setStyleSheet(ROW_STYLE)
        self.under = QVBoxLayout(self)
        self.under.setContentsMargins(20, 6, 20, 6)
        self.under.setSpacing(6)
        self.name = _label(name, None)
        if not wide:
            self.name.setMinimumWidth(ROW_NAME_W)
        line = [self.name, *([None] if stretch_at is None else []), *widgets]
        self.line = _row(*line, stretch_at=None if stretch_at is None else stretch_at + 1)
        self.under.addLayout(self.line)
        self.setMinimumHeight(48)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)


def _as_row(holder: QWidget) -> QWidget:
    """A MediaDialog row in Row's look; it still shows and hides itself for what the file needs."""
    holder.setObjectName("soundLine")
    holder.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
    holder.setStyleSheet(ROW_STYLE)
    holder.layout().setContentsMargins(20, 6, 20, 6)  # Row's
    for name in holder.findChildren(QLabel):  # its names as bold as Row's
        look = _label("", None)
        name.setStyleSheet(look.styleSheet())
        name.setFont(look.font())
    holder.setMinimumHeight(48)
    holder.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
    return holder


def _fill(box: QVBoxLayout) -> None:
    """The card's rows share the room it has, so no card ends in an empty patch."""
    for i in range(box.count()):
        row = box.itemAt(i).widget()
        if row is not None and row.objectName() == "soundLine":
            row.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
            if row.layout().sizeHint().height() > 50:  # two lines tall: never less than both
                row.setMinimumHeight(0)
            box.setStretch(i, 1)


def _pad_loose(root: QWidget) -> None:
    """(0.8 flat) in each flat card the rows run edge to edge; anything else in it (words, chips, buttons, a
    picture) sits on the rows' 20 px edge."""
    for frame in root.findChildren(QFrame, card.SECTION_NAME):
        box = frame.layout()
        if box is None or frame.property("loosePadded"):
            continue
        frame.setProperty("loosePadded", True)
        if frame.property("padBox"):  # a picture and its buttons: the whole card on the edge
            m = box.contentsMargins()
            box.setContentsMargins(20, m.top(), 20, 14)
            continue
        for at in range(box.count()):
            item = box.itemAt(at)
            widget, inner = item.widget(), item.layout()
            if widget is not None and widget.objectName() not in ("soundLine",) and not isinstance(widget, QStackedWidget):
                if not isinstance(widget, QFrame) or widget.objectName() != card.SECTION_NAME:
                    m = widget.contentsMargins()
                    widget.setContentsMargins(max(m.left(), 20), m.top() + 4, max(m.right(), 20), m.bottom() + 4)
            elif inner is not None:
                inner.setContentsMargins(20, 6, 20, 8)


def _upright_line() -> QFrame:
    """(0.8 flat) the hairline between two columns."""
    line = QFrame()
    line.setFixedWidth(1)
    line.setStyleSheet(f"background: {theme.PANE_LINE}; border: none;")
    return line


class MoreBar(QAbstractButton):
    """The fold under a sound's main settings: More, what is in it, and a chevron. A click turns the page."""

    def __init__(self):
        super().__init__()
        self.setText(tt("More"))
        self.holds = ""
        self.setCheckable(True)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(48)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setAccessibleName(self.text())

    def set_holds(self, names: list[str]) -> None:
        self.holds = " · ".join(tt(n) for n in names)
        self.setAccessibleDescription(self.holds)
        self.update()

    def sizeHint(self) -> QSize:  # noqa: N802 (Qt naming)
        return QSize(200, 48)

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        # (0.8 flat) a tinted bar, edge to edge, with a hairline under it
        p.fillRect(self.rect(), QColor(theme.RAISED_HOVER if self.underMouse() else theme.PANE_TITLE))
        p.fillRect(0, self.height() - 1, self.width(), 1, QColor(theme.PANE_LINE))
        if self.hasFocus():
            p.setPen(QPen(QColor(theme.ACCENT), 1))
            p.drawRect(QRectF(self.rect()).adjusted(0.5, 0.5, -1.5, -1.5))
        font = p.font()
        font.setPixelSize(16)
        font.setWeight(font.Weight.ExtraBold)
        p.setFont(font)
        p.setPen(QColor(theme.TEXT_BRIGHT))
        words = tt("Back") if self.isChecked() else self.text()
        p.drawText(QRectF(20, 0, self.width(), self.height()), Qt.AlignmentFlag.AlignVCenter, words)
        left = 20 + p.fontMetrics().horizontalAdvance(words) + 14
        icon = icons.icon("chevron-up" if self.isChecked() else "chevron-down", theme.TEXT, 16)
        icon.paint(p, self.width() - 20 - 16, (self.height() - 16) // 2, 16, 16)
        if self.isChecked():
            return
        font.setPixelSize(13)
        font.setWeight(font.Weight.Bold)
        p.setFont(font)
        p.setPen(QColor(theme.LABEL))
        room = self.width() - left - 48
        p.drawText(QRectF(left, 0, room, self.height()), Qt.AlignmentFlag.AlignVCenter,
                   p.fontMetrics().elidedText(self.holds, Qt.TextElideMode.ElideRight, int(room)))


_MORE_PARTS: set[str] = set()  # the names More makes, learned the first time it is made (SoundPop.__getattr__)
_HEIGHTS: dict[tuple, int] = {}  # how tall each kind of sound's window is with More made (SoundPop._need_more)


class SoundPop(CardDialog):
    """modal(SoundPop(sound, on_change, on_filters, on_rename)): one sound's settings."""

    def __init__(self, sound: Sound, on_change: Callable[[str, dict], None], on_filters: Callable[[str], None],
                 on_rename: Callable[[str], None] | None = None, parent: QWidget | None = None,
                 on_apps: Callable[[str], None] | None = None,
                 on_blooms: Callable[[str], None] | None = None, plays_in: Callable[[], str] | None = None,
                 devices: Callable[[str], tuple[list[str], list[str]] | None] | None = None,
                 on_device: Callable[[str, str], None] | None = None, file_parts=None,
                 on_file: Callable[[str, dict, object], None] | None = None,
                 on_remove: Callable[[str], None] | None = None, kept_by: str = ""):
        """on_blooms and plays_in (Build): the blooms the sound plays in; on_blooms opens the Blooms picker, then
        plays_in() gives the words to show again.
        devices and on_device: a mic's or desktop sound's Source is a drop-down of its devices, in place of
        its name and Change (devices(sound id) lists them; on_device(sound id, device) switches it).
        file_parts and on_file: a sound file's own settings (a MediaDialog, whose controls are laid out here), so a
        sound file has one settings window (user 2026-12-19: "it should not have two separate settings, combine
        both settings"); on_file(sound id, changes, file_parts) keeps each change as it's made.
        on_remove: Remove at the bottom left; kept_by says where the sound is placed, which keeps it."""
        from sprigcast.app.between_blooms import _room

        super().__init__(sound.name, parent, width=min(WIDTH, _room(parent)))
        self.heading.hide()
        self.sound = sound
        tune = self.tune = TunePage(on_change, on_filters, self.accept, on_apps)
        self._on_change = on_change
        self._tap = None  # what listens to the sound before its filters, while this shows
        self._came_in = [-60.0]
        tune.setParent(self)
        tune.hide()  # its widgets move into the cards below; the page itself stays behind, out of sight
        tune.meter.hide()
        self.file_parts, self.on_file = file_parts, on_file
        if file_parts is not None:
            file_parts.setParent(self)  # (its controls are laid out here; it goes when this window does)
            file_parts.hide()

        self._head(sound, on_rename)
        self.pages = QStackedWidget()
        self.pages.setObjectName("soundPages")
        self.pages.setStyleSheet("#soundPages { background: transparent; }")
        self.body.addWidget(self.pages, 1)
        self._main_page(sound, on_filters, on_apps, on_blooms, plays_in, devices, on_device)
        # More is made when it's first opened. Only the first window of a kind makes it at once, to learn how tall it
        # is: the next ones keep that much room, so More never makes the window grow.
        self._on_filters, self._more_made = on_filters, False
        self._kind = (sound.can_monitor, sound.low_delay is not None, bool(sound.split), bool(sound.leaf_files),
                      self.width(), self.font().toString())
        self._tall = _HEIGHTS.get(self._kind, 0) if file_parts is None else 0
        if self._tall:
            self.pages.setMinimumHeight(self._tall)
        else:
            self._need_more()
        self._foot(on_remove, kept_by)
        if file_parts is not None:
            self._watch_file()
        self.show_sound(sound)

    # The parts ------------------------------------------------------------------------------------------------

    def _head(self, sound: Sound, on_rename) -> None:
        """The name, its kind's tile, its type's chip and the rename pencil."""
        head = QHBoxLayout()
        head.setSpacing(10)
        self.kind = QLabel()
        self.kind.setStyleSheet("background: transparent;")
        head.addWidget(self.kind)
        title = self.title = self.tune.title
        title.setWordWrap(False)
        font = title.font()
        font.setPixelSize(22)
        font.setWeight(font.Weight.Black)
        title.setFont(font)
        title.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; background: transparent;")
        head.addWidget(title)
        if on_rename is not None:
            pencil = _disc("pencil", "Rename")
            pencil.setAutoDefault(False)
            pencil.clicked.connect(lambda: on_rename(sound.id))
            head.addWidget(pencil)
        self.type_chip = QLabel()
        self.type_chip.setFixedHeight(26)
        head.addWidget(self.type_chip)
        head.addStretch(1)
        head.addWidget(self._pearl())
        close = _disc("close", "Close")
        theme.make_cross(close, 30, red=True)
        close.setAutoDefault(False)
        close.clicked.connect(self.accept)
        head.addWidget(close)
        self.body.addLayout(head)
        self._head_row, self._close_disc = head, close

    def _show_kind(self, group: str) -> None:
        """A mic or a speaker in its type's color, as on its strip."""
        colour = theme.ink_on(GROUP_COLOURS.get(group, theme.MUTED), theme.PANEL, theme.INK_DOT)
        self.kind.setPixmap(icons.icon("mic" if group == "Voice" else "speaker", colour, 22).pixmap(22, 22))

    def _main_page(self, sound, on_filters, on_apps, on_blooms, plays_in, devices, on_device) -> None:
        page = QWidget()
        page.setStyleSheet("background: transparent;")
        right = QVBoxLayout()
        right.setSpacing(0)
        if self.file_parts is None:  # a mic or an app: its meters in one line over its settings, no empty column
            right.setContentsMargins(0, 0, 0, 0)
            page.setLayout(right)
            right.addWidget(self._hear_card())
        else:
            halves = QHBoxLayout(page)
            halves.setContentsMargins(0, 0, 0, 0)
            halves.setSpacing(0)
            halves.addWidget(self._preview_card(), 32)
            halves.addWidget(_upright_line())
        card_, rows = card.section("", spacing=0)
        rows.setContentsMargins(0, 0, 0, 0)
        right.addWidget(card_, 1)
        if self.file_parts is not None:
            halves.addLayout(right, 68)

        tune, file = self.tune, self.file_parts is not None
        self.where = self._source_row(sound, on_apps, devices, on_device)
        rows.addWidget(self.where)
        if file:
            rows.addWidget(self._file_row())

        # Volume (user 2026-12-05 "cant type in the volume box or left and right"): type a number, Enter (or click
        # away) moves the slider; the slider writes back into its box
        self.values: dict[str, QLineEdit] = {}
        rows.addWidget(Row("Volume", tune.volume,
                           *self._with_unit(self._value("volume", tune.volume, tune.volume_label, ("−60", "+12"),
                                                        VOLUME_RANGE), "dB"),
                           stretch_at=0))
        if file:
            rows.addWidget(_as_row(self.file_parts.row_boxes["loop"]))  # (its name says Loop the List by itself)
            self.start_over = Switch()
            self.start_over.setAccessibleName(tt("Start over when shown"))
            self.start_over.setToolTip(tr("On: from the beginning each time its bloom comes on air. Off: it carries on "
                                          "from where it was."))
            self.start_over_row = Row("Start over when shown", self.start_over, wide=True)
            rows.addWidget(self.start_over_row)

        # Monitor: Off | On | Only: the silver pick, as Live | Build (user 2026-12-05 "fit the app style")
        tune.hear_pick.setStyleSheet(monitor_pick())
        tune.hear_pick.setFixedHeight(36)
        tune.hear_pick.setFixedWidth(210)
        monitor = Row("Monitor", tune.hear_pick)
        self._monitor_notes(monitor.under)
        rows.addWidget(monitor)

        self.plays_in = None
        rows.addWidget(self._filters_row(on_filters))
        if not file:
            if on_blooms is not None and plays_in is not None:
                from sprigcast.app.transitions_panel import chevron_pill, pill_words

                pick = self.plays_in = QPushButton()
                chevron_pill(pick)
                # (0.8 flat, Petal) a drop-down: the field look, as Source above it
                pick.setStyleSheet(
                    f"QPushButton {{ background: {theme.FIELD}; border: 1px solid {theme.FIELD_EDGE};"
                    " border-radius: 10px; padding: 0px 12px 0px 14px; min-height: 32px; max-height: 32px; }"
                    f"QPushButton:hover, QPushButton:focus {{ border-color: {theme.ACCENT}; }}"
                    "QPushButton::menu-indicator { image: none; width: 0px; }")
                pick.setAutoDefault(False)
                pick.setToolTip(tr("Pick the blooms this sound plays in"))
                pick.setAccessibleName(tt("Plays in"))

                def show() -> None:
                    words = plays_in()
                    pick.setToolTip(words if "," in words else tr("Pick the blooms this sound plays in"))
                    pill_words(pick, pick.words.fontMetrics().elidedText(words, Qt.TextElideMode.ElideRight, 300))

                def choose() -> None:
                    on_blooms(self.sound.id)
                    show()

                pick.clicked.connect(choose)
                show()
                rows.addWidget(Row("Plays in", pick))
        _fill(rows)

        self.more = MoreBar()
        self.more.clicked.connect(lambda: self._turn(1))
        right.addWidget(self.more)
        self.pages.addWidget(page)

    def _need_more(self) -> None:
        """Make More, once."""
        if self._more_made:
            return
        self._more_made = True
        had = set(self.__dict__)
        self._more_page(self._on_filters)
        _MORE_PARTS.update(set(self.__dict__) - had)
        if self._flat:
            card.flatten_all(self.pages, edge=True)
            _pad_loose(self.pages)
        if self.isVisible():  # (made after the window: it shows what the sound has now)
            self._show_more(self.sound)
            self._show_value("balance", force=True)

    def __getattr__(self, name: str):
        """A part of More asked for before More was opened: make it now."""
        if name.startswith("_") or not self.__dict__.get("_kind") or self.__dict__.get("_more_made", True):
            raise AttributeError(name)
        if _MORE_PARTS and name not in _MORE_PARTS:
            raise AttributeError(name)  # not a part of More: a look like getattr(window, "flat_title", None) by the
            # app's event filter (lift.py) made More for every sound window as it opened (CI, 2026-12-28)
        self._need_more()
        return object.__getattribute__(self, name)

    def _turn(self, to: int) -> None:
        # The window keeps its size: it is already tall enough for both pages, but the page behind asks for more once
        # it's hidden (its wrapped lines are then measured at their own width)
        self._need_more()
        if to:
            self.pages.setFixedHeight(self.pages.height())
        else:
            # back as tall as it was: the hidden More's wrapped words would ask for more, and the window never grows
            self.pages.setFixedHeight(max(self._tall, self.pages.height()))
        self.pages.setCurrentIndex(to)
        self.more.setChecked(False)
        self.back.setChecked(True)

    def _pearl(self) -> QPushButton:
        """(user 2026-12-04) the pearl mute of the Sound card: off-white, the speaker green or red."""
        mute = self.mute = _disc("speaker", "Mute", checkable=True)
        mute.setStyleSheet(theme.pearl_mute_disc(30))
        mute.setIcon(icons.icon("volume-on", theme.MUTE_ON_INK, 18))
        mute.setAutoDefault(False)
        mute.toggled.connect(self._mute)
        return mute

    def _hear_card(self) -> QFrame:
        """Hear It: how loud the sound comes in, and beside it how loud it goes out with its filters and volume."""
        frame, box = card.section("", spacing=0)
        box.setContentsMargins(18, 12, 18, 14)
        self.loud = QLabel()  # how loud, in a word
        self.loud.setStyleSheet(f"color: {theme.LABEL}; font-weight: 800; background: transparent;")
        self.before_name, self.after_name = card.field_label("Before filters"), card.field_label("After filters")
        self.before, self.after = ThinMeter(), ThinMeter()
        self.after.setToolTip(tr("With its filters and volume, as it goes out"))
        line = QHBoxLayout()
        line.setSpacing(18)
        self._loud_rows, self.before_box = [], QWidget()
        self.before_box.setStyleSheet("background: transparent;")
        for name, meter in ((self.before_name, self.before), (self.after_name, self.after)):
            meter.banded = True
            half = self.before_box if meter is self.before else QWidget()
            half.setStyleSheet("background: transparent;")
            col = QVBoxLayout(half)
            col.setContentsMargins(0, 0, 0, 0)
            col.setSpacing(8)
            words = QHBoxLayout()
            words.addWidget(name, 1)
            self._loud_rows.append(words)
            col.addLayout(words)
            col.addWidget(meter)
            line.addWidget(half, 1)
        box.addLayout(line)
        self.wave = None
        self._hear_frame = frame
        return frame

    def _preview_card(self) -> QFrame:
        """Preview: the file's sound as a picture, with Play, Start Over and Stop (and a playlist's skips)."""
        from sprigcast.app.waveform import Waveform

        parts = self.file_parts
        self.before = self.after = None
        frame, box = card.section("Preview", spacing=10)
        frame.setProperty("padBox", True)
        self.wave = Waveform(FILE_COLOUR, self._seek)
        box.addWidget(self.wave, 1)
        words = QHBoxLayout()
        words.setSpacing(10)
        self.track, self.clock = Elided(""), QLabel()
        self.track.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 700; background: transparent;")
        self.clock.setStyleSheet(f"color: {theme.LABEL}; font-weight: 800; background: transparent;")
        words.addWidget(self.track, 1)
        words.addWidget(self.clock)
        box.addLayout(words)
        keys = QHBoxLayout()
        keys.setSpacing(8)
        self._length = 0.0
        if parts.now_section is not None:
            for what in ("previous", "toggle", "next", "restart", "stop"):
                keys.addWidget(parts.media_buttons[what])
            keys.addStretch(1)
            parts.on_info = self._show_info
            parts.follow_in(frame)  # its half-second look at where the file has got runs while this card shows
        box.addLayout(keys)
        parts.path.textChanged.connect(lambda t: self.wave.set_file(t.strip()))
        return frame

    def _media(self, what: str) -> None:
        if self.file_parts.on_media is not None:
            self.file_parts._media(what)

    def _seek(self, share: float) -> None:
        if self._length > 0 and self.file_parts.on_media is not None:
            self.file_parts.show_media(self.file_parts.on_media("seek", share * self._length))

    def _show_info(self, info: dict | None) -> None:
        """Play's words, the clock and how far the picture is coloured, for what the player said."""
        from sprigcast.app.sound_strips import _clock

        info = info or {}
        at, self._length = float(info.get("position") or 0.0), float(info.get("duration") or 0.0)
        self.clock.setText(f"{_clock(at)} / {_clock(self._length)}" if self._length else "")
        self.track.setText(str(info.get("track") or ""))
        self.wave.set_fraction(at / self._length if self._length else 0.0)

    def _source_row(self, sound, on_apps, devices, on_device) -> Row:
        """The device, app or page it comes from, and Change (only when there is one)."""
        tune = self.tune
        tune.apps.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 700; background: transparent;")
        parts: list[QWidget] = [tune.apps]
        self.device = self.change = None
        if devices is not None and on_device is not None:
            self.device = DeviceBox(lambda: devices(self.sound.id), lambda d: on_device(self.sound.id, d))
            parts = [self.device, tune.apps]
        if on_apps is not None:
            self.change = self._change_pill("Change where this sound comes from", lambda: on_apps(self.sound.id))
            parts.append(self.change)
        row = Row("Source", *parts, stretch_at=0)
        row.line.setStretch(row.line.indexOf(tune.apps), 1)
        return row

    def _file_row(self) -> Row:
        import os

        parts = self.file_parts
        self.file_name = Elided("")
        self.file_name.setStyleSheet(f"background: {theme.FIELD}; border: 1px solid {theme.FIELD_EDGE}; border-radius: 10px;"
                                     f" padding: 6px 12px; color: {theme.TEXT_BRIGHT}; font-weight: 700;")

        def show(path: str) -> None:
            self.file_name.setText(os.path.basename(path.strip()) or tr("No file yet"))
            self.file_name.setToolTip(path.strip())

        parts.path.textChanged.connect(show)
        show(parts.path.text())
        return Row("File", self.file_name, self._change_pill("Pick another sound file", parts._pick_file), stretch_at=0)

    def _change_pill(self, tip: str, clicked: Callable[[], None]) -> QPushButton:
        change = QPushButton(tt("Change"))
        change.setStyleSheet(theme.button_style(12, "4px 12px") + "QPushButton { font-weight: 700; }")
        change.setCursor(Qt.CursorShape.PointingHandCursor)
        change.setAutoDefault(False)
        change.setToolTip(tr(tip))
        change.clicked.connect(lambda _=False: clicked())
        return change

    def _value(self, key: str, slider, label, longest: tuple[str, str], span: tuple[int, int]) -> QLineEdit:
        """A slider's value in a box to type in."""
        label.hide()
        value = QLineEdit()
        value.setObjectName(f"soundValue_{key}")
        value.setStyleSheet(VALUE_BOX)
        value.setAccessibleName(tt(key.capitalize()))
        value.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)  # (user: at the left)
        value.setFixedWidth(_value_width(*longest))  # just its longest value and a gap (user 2026-12-02)
        value.setToolTip(tr("Type a number of dB, then Enter") if key == "volume"
                         else tr("0 is the middle; minus moves it left, plus right (-100 to +100)"))
        value.editingFinished.connect(lambda: self._typed(key, slider, span))
        slider.valueChanged.connect(lambda _v: self._show_value(key))
        slider.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.values[key] = value
        return value

    @staticmethod
    def _with_unit(box: QWidget, unit: str) -> tuple[QWidget, QLabel]:
        """(0.8 flat, Petal) the unit beside its box, never inside it."""
        words = QLabel(tr(unit))
        words.setStyleSheet(f"color: {theme.LABEL}; font-weight: 700; background: transparent;")
        return box, words

    def _monitor_notes(self, box: QVBoxLayout) -> None:
        """Under Monitor, only when they apply: App Split sets it, or desktop sound can't be monitored."""
        # In App Split: its channel's Stream / Both / Me sets this, so it's said here, with the way there
        self.split_row = QWidget()
        self.split_row.setStyleSheet("background: transparent;")
        split_box = QHBoxLayout(self.split_row)
        split_box.setContentsMargins(0, 0, 0, 0)
        split_box.setSpacing(10)
        self.split_note = QLabel()
        self.split_note.setWordWrap(True)
        self.split_note.setStyleSheet(f"color: {theme.TEXT}; background: transparent; font-size: 12px;")
        split_box.addWidget(self.split_note, 1)
        self.open_split = QPushButton(tt("Open App Split"))
        self.open_split.setStyleSheet(theme.button_style(16, "6px 18px") + card.SMALL_SHAPE)
        self.open_split.setIcon(icons.icon("pack:mixer", theme.TEXT_BRIGHT, 16))
        self.open_split.setAutoDefault(False)
        self.open_split.setCursor(Qt.CursorShape.PointingHandCursor)
        self.open_split.setToolTip(tr("Who hears it is set by its channel there"))
        self.open_split.clicked.connect(self._to_split)
        split_box.addWidget(self.open_split)
        self.split_row.hide()
        box.addWidget(self.split_row)
        # (user 2026-12-05 "i cant change the monitor") desktop sound can't be monitored (it already plays on your
        # speakers), and the switch looked as if it could: now it's faded and says why.
        self.no_monitor = QLabel(tr("Desktop sound already plays on your speakers, so Monitor stays off."))
        self.no_monitor.setWordWrap(True)
        self.no_monitor.setStyleSheet(f"color: {theme.TEXT}; background: transparent; font-size: 12px;")
        self.no_monitor.hide()
        box.addWidget(self.no_monitor)

    def _filters_row(self, on_filters) -> Row:
        """The filters that are on, a chip each in the order they run, and the pencil to change them."""
        from sprigcast.app.live_panel import FlowLayout

        tune = self.tune
        holder = QWidget()
        holder.setStyleSheet("background: transparent;")
        policy = holder.sizePolicy()
        policy.setHeightForWidth(True)
        holder.setSizePolicy(policy)
        tune.filter_rows = FlowLayout(holder, spacing=6)
        tune.filter_chips = True
        tune.filters.setStyleSheet(f"color: {theme.LABEL}; background: transparent;")
        tune.filters.setFont(_label("").font())
        tune.filters.setText(tt("None yet"))
        edit = QPushButton()  # the pencil tile alone, like every Edit (user 2026-12-02)
        edit.setToolTip(tr("Noise gate, compressor, EQ..."))
        theme.edit_icon(edit)
        edit.setAutoDefault(False)
        edit.setCursor(Qt.CursorShape.PointingHandCursor)
        edit.clicked.connect(lambda: on_filters(self.sound.id))
        row = Row("Filters", tune.filters, holder, edit, stretch_at=1)
        self.filters_holder = holder
        return row

    # More -----------------------------------------------------------------------------------------------------

    def _more_page(self, on_filters) -> None:
        """Everything else, in two columns: a sound file's playlist and playback first, then the sound's own."""
        page = QWidget()
        page.setStyleSheet("background: transparent;")
        col = QVBoxLayout(page)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(0)
        self.back = MoreBar()
        self.back.setChecked(True)
        self.back.clicked.connect(lambda: self._turn(0))
        col.addWidget(self.back)
        sound_page = self._sound_page()
        parts = self.file_parts
        self.page_pick = None
        if parts is None:
            col.addWidget(sound_page, 1)
            self.pages.addWidget(page)
            return
        from sprigcast.app.media_dialog import Choice

        tabs = (("list", "Playlist", "pack:layers"), ("file", "Playback", "clock"), ("sound", "Sound", "pack:mixer"))
        self.page_pick = Choice([(key, name) for key, name, _icon in tabs], "list", pill=True)
        self.page_pick.setStyleSheet(monitor_pick().replace("QFrame#segmented", "#segmented"))
        self.page_pick.setFixedHeight(40)
        for key, _name, icon in tabs:
            chip = self.page_pick.chip(key)
            both_looks = QIcon()  # light on the dark side, dark on the silver picked one
            for state, colour in ((QIcon.State.Off, theme.TEXT_BRIGHT), (QIcon.State.On, theme.PICK_TEXT)):
                both_looks.addPixmap(icons.icon(icon, colour, 16).pixmap(16, 16), QIcon.Mode.Normal, state)
            chip.setIcon(both_looks)
            chip.setIconSize(QSize(16, 16))
        pick_row = QHBoxLayout()
        pick_row.setContentsMargins(20, 10, 20, 10)  # (0.8 flat) on the rows' edge, under Back
        pick_row.addWidget(self.page_pick)
        col.addLayout(pick_row)
        halves = self.more_pages = QStackedWidget()
        halves.setObjectName("soundHalves")
        halves.setStyleSheet("#soundHalves { background: transparent; }")
        parts.playlist_fills = True  # it has a page of its own here, and takes all of it
        parts._fit_playlist()
        parts.playlist_box.layout().setStretchFactor(parts.playlist_list, 1)
        parts.playlist_box.layout().addStretch()  # (no files yet: its buttons stay at the top)
        halves.addWidget(parts.playlist_box)
        halves.addWidget(self._playback_page())
        halves.addWidget(sound_page)
        col.addWidget(halves, 1)
        for at, (key, _name, _icon) in enumerate(tabs):
            self.page_pick.chip(key).clicked.connect(lambda _=False, i=at: halves.setCurrentIndex(i))
        self.pages.addWidget(page)

    def _playback_page(self) -> QWidget:
        """When the file plays across the top; its blooms, key and speed on the left, its order and fades on the
        right."""
        parts = self.file_parts
        page = QWidget()
        page.setStyleSheet("background: transparent;")
        col = QVBoxLayout(page)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(0)
        parts.rows["plays"][0].hide()
        when = Row("Plays", parts.plays, stretch_at=0)
        parts.row_boxes["plays"].hide()
        parts.row_boxes.pop("plays")
        when.under.addWidget(parts.row_boxes["plays_note"])
        col.addWidget(when)
        both, _halves, (left, right) = self._halves()
        box = self._titled("Playback", left)
        for key in ("plays_on", "key", "speed"):
            if key in parts.row_boxes:
                box.addWidget(_as_row(parts.row_boxes[key]))
        _fill(box)
        box = self._titled("Order and fades", right)
        for row in (parts.shuffle_row, parts.crossfade_row, parts.row_boxes["fade"]):
            box.addWidget(_as_row(row))
        _fill(box)
        col.addWidget(both, 1)
        return page

    @staticmethod
    def _halves():
        page = QWidget()
        page.setStyleSheet("background: transparent;")
        halves = QHBoxLayout(page)
        halves.setContentsMargins(0, 0, 0, 0)
        halves.setSpacing(0)
        columns = QVBoxLayout(), QVBoxLayout()
        for at, column in enumerate(columns):
            column.setSpacing(0)
            if at:
                halves.addWidget(_upright_line())
            halves.addLayout(column, 1)
        return page, halves, columns

    @staticmethod
    def _titled(title: str, column: QVBoxLayout, hug: bool = False) -> QVBoxLayout:
        frame, box = card.section(title, spacing=0)
        column.addWidget(frame, 0 if hug else 1)
        card.flatten_section(frame, line_on_top=False, edge=True)
        return box

    def _sound_page(self) -> QWidget:
        tune = self.tune
        page, _halves, (left, right) = self._halves()
        box = self._titled("Sound", left)
        box.addWidget(Row("Balance", tune.balance, self._value("balance", tune.balance, tune.balance_label,
                                                              ("-100", "+100"), BALANCE_RANGE), stretch_at=0))
        self.mono = Switch()
        self.mono.setAccessibleName(tr("Mono"))
        self.mono.setToolTip(tune.mono.toolTip())
        self.mono.toggled.connect(tune.mono.setChecked)  # the page's own box sends the change
        tune.mono.hide()
        box.addWidget(Row("Mono", self.mono))
        self._delay_look(tune.delay)
        box.addWidget(Row("Delay", tune.delay))
        # (creator list M1, Root PR 1522) Music Mode: stereo, no speech filters, never leads ducking, 320 kbps
        # in recordings. Mono and "Lowers others" fade while it's on: they don't apply (Dew, build 7: no switch yet)
        self.music = Switch()
        self.music.setAccessibleName(tr("Music Mode"))
        self.music.setToolTip(tr("For music or an instrument: stays in stereo, skips the filters made for speech "
                                 "and never lowers other sounds. Recordings keep it at 320 kbps."))
        self.music.toggled.connect(self._music_toggled)
        box.addWidget(Row("Music Mode", self.music, wide=True))
        # (creator list M3) an instrument or mic heard straight from its capture, without the mix's wait: only
        # while Monitor is On or Only, and before its filters (Oak's PR 1546, settings "monitor_low_delay")
        self.low_delay = Switch()
        self.low_delay.setAccessibleName(tr("Low Delay (Instruments)"))
        self.low_delay.setToolTip(tr("Hear a guitar, keys or your mic with almost no wait in your headphones. You "
                                     "hear it before its filters. The stream is the same."))
        self.low_delay.toggled.connect(lambda on: self._on_change(tune.sound_id, {"monitor_low_delay": on}))
        self.low_delay_row = Row("Low Delay (Instruments)", self.low_delay, wide=True)
        self.low_delay_hint = QLabel(tr("Hears it before filters"))
        self.low_delay_hint.setStyleSheet(f"color: {theme.LABEL}; background: transparent; font-size: 12px;")
        self.low_delay_row.under.setSpacing(0)
        self.low_delay_row.under.addWidget(self.low_delay_hint)
        box.addWidget(self.low_delay_row)
        tune.hear_pick.picked.connect(self._low_delay_lights)
        _fill(box)

        box = self._titled("Goes to", right, hug=True)
        goes = QHBoxLayout()
        goes.setSpacing(8)
        for button in tune.goes.values():
            button.setStyleSheet(goes_pill())
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            goes.addWidget(button)
        goes.addStretch(1)
        box.addLayout(goes)
        # (user 2026-12-15) Leaf Record: a pill per leaf that records on its own; lit, this sound is in its file
        self.leaf_row = QWidget()
        self.leaf_row.setStyleSheet("background: transparent;")
        leaf_box = QVBoxLayout(self.leaf_row)
        leaf_box.setContentsMargins(0, 4, 0, 0)
        leaf_box.setSpacing(6)
        leaf_box.addWidget(_label("Sprig Record", None))
        from sprigcast.app.live_panel import FlowLayout

        self.leaf_holder = QWidget()
        self.leaf_holder.setStyleSheet("background: transparent;")
        self.leaf_pills = FlowLayout(self.leaf_holder, spacing=8)
        leaf_box.addWidget(self.leaf_holder)
        self.leaf_buttons: dict[str, QPushButton] = {}
        self.leaf_row.hide()
        box.addWidget(self.leaf_row)
        box.addStretch(1)

        box = self._titled("Type and ducking", right)
        self._type_pill(tune.group)
        box.addWidget(Row("Type", tune.group))
        box.addWidget(Row("Always show", tune.pin, wide=True))
        duck = Row("Lowers others when it talks", tune.duck, wide=True)
        # (Dew, build 18, D6; Petal) three "ducking"s meant three things: this switch links to the Ducking page
        # that sets how far and how fast the others go down
        page_link = QPushButton(tt("Ducking Settings"))
        page_link.setCursor(Qt.CursorShape.PointingHandCursor)
        page_link.setFlat(True)
        page_link.setStyleSheet(f"QPushButton {{ background: transparent; border: none; color: {theme.ACCENT};"
                                " font-weight: 700; padding: 0px; text-align: left; }"
                                "QPushButton:hover { text-decoration: underline; }")
        page_link.setAccessibleName(tr("Ducking Settings"))
        page_link.clicked.connect(self._open_ducking)
        duck.under.addWidget(page_link, 0, Qt.AlignmentFlag.AlignLeft)
        self.ducking_link = page_link
        box.addWidget(duck)
        _fill(box)
        tune.group.currentTextChanged.connect(self._show_type)
        return page

    def _open_ducking(self) -> None:
        """Settings > Sound > Ducking, after this pop-up closes (a window opened under a modal pop-up sits behind it)."""
        from PySide6.QtCore import QTimer

        host = self.parent()
        log.info("sound pop: Ducking Settings pressed, so the Sound window opens on Ducking")
        self.accept()
        if host is not None and hasattr(host, "open_sound"):
            QTimer.singleShot(0, lambda: host.open_sound("ducking"))

    @staticmethod
    def _delay_look(delay) -> None:
        delay.setStyleSheet(
            f"QSpinBox#tuneDelay {{ background: {theme.FIELD}; border: 1px solid {theme.FIELD_EDGE};"
            f" border-radius: 10px; padding: 4px 0px; color: {theme.TEXT_BRIGHT}; font-weight: 700; }}"
            f"QSpinBox#tuneDelay:focus {{ border-color: {theme.ACCENT}; }}"
            "QSpinBox#tuneDelay::up-button, QSpinBox#tuneDelay::down-button { subcontrol-origin: margin;"
            " width: 0px; height: 0px; border: none; }")
        delay.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        delay.lineEdit().setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        # (user 2026-12-19 "not sticking to the edge and sized properly", "does delay need that much space?") the
        # number 10 px in from the edge (a spin box's own padding misses its line box on some systems), the box
        # just its longest value wide
        delay.lineEdit().setTextMargins(10, 0, 10, 0)
        delay.lineEdit().setStyleSheet("background: transparent; border: none; padding: 0;")
        delay.setFixedWidth(_value_width("2000 ms"))
        delay.setFixedHeight(34)

    def _foot(self, on_remove, kept_by: str) -> None:
        foot = QHBoxLayout()
        self.remove = None
        if on_remove is not None:
            self.remove = QPushButton(tt("Remove"))
            self.remove.setStyleSheet(theme.REMOVE_PILL + PILL_SHAPE)
            self.remove.setCursor(Qt.CursorShape.PointingHandCursor)
            self.remove.setAutoDefault(False)
            self.remove.setEnabled(not kept_by)
            if kept_by:
                self.remove.setToolTip(tr("It's in {value}: remove it there", value=kept_by))

            def take_away() -> None:
                self.accept()
                on_remove(self.sound.id)

            self.remove.clicked.connect(take_away)
            foot.addWidget(self.remove)
        # (0.8 flat, Hemlock 12-25) the name, tile and chip in the head bar; the foot bar has Remove and Done (the
        # window keeps each change as it's made, so no Cancel)
        row = self._head_row
        self.body.removeItem(row)
        self.flat_shell(None)
        bar = self._head.layout()
        bar.removeWidget(self.heading)
        bar.addLayout(row, 1)
        self._close_disc.hide()
        self.body.setContentsMargins(0, 0, 0, 0)
        self.body.setSpacing(0)
        card.flatten_all(self.pages, edge=True)
        _pad_loose(self.pages)
        bar.setContentsMargins(20, 14, 20, 12)  # the head on the rows' edge
        hear = getattr(self, "_hear_frame", None)
        if hear is not None:
            hear.layout().setContentsMargins(20, 12, 20, 14)
        self.done_button = self.add_buttons("Done", None, close=True)
        if self.remove is not None:
            self.button_row.insertWidget(0, self.remove)

    # How loud it is ---------------------------------------------------------------------------------------------

    def _hear(self, on: bool) -> None:
        """Before Filters: the sound as it comes in (peek.py), only while this window shows and the sound has filters
        (without any, one meter says it all and nothing listens)."""
        from sprigcast.audio import peek

        if not on:
            if self._tap is not None:
                peek.remove(*self._tap)
                self._tap = None
            return
        if self._tap is not None or self.before is None or self.sound.desktop or not self.isVisible():
            return
        from sprigcast.audio.mixer import levels

        came_in = self._came_in = [-60.0]

        def on_block(block) -> None:  # on the mixer's thread: nothing of the window in here, so it can go any time
            came_in[0] = levels(block)[1]

        self._tap = tap = (self.sound.id, on_block)
        peek.add(*tap)
        self.destroyed.connect(lambda: peek.remove(*tap))

    def showEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        super().showEvent(event)
        if self._more_made and self.file_parts is None:
            _HEIGHTS[self._kind] = self.pages.height()
        self._hear(bool(self.sound.filters))

    def hideEvent(self, event) -> None:  # noqa: N802
        self._hear(False)
        super().hideEvent(event)

    def show_levels(self, meters: dict[str, tuple[float, float]]) -> None:
        """The mixer's meters (MainWindow hands them on while this is open)."""
        if self.after is None or not self.isVisible():
            return
        loud = meters.get(self.sound.id, (-60.0, -60.0))[1]
        self.after.set_db(loud)
        self.before.set_db(self._came_in[0])
        words = tr("Muted") if self.sound.muted else tr("{value} dB", value=round(loud)) if loud > -60 else tr("Quiet")
        if self.loud.text() != words:
            self.loud.setText(words)

    # A sound file -----------------------------------------------------------------------------------------------

    def _watch_file(self) -> None:
        """Each change to the file's own settings kept as it's made, like every other part of this window."""
        from PySide6.QtCore import QTimer

        parts = self.file_parts
        # Start Over When Shown is the switch on the first page now; it only means something With Its Bloom
        shown = parts.row_boxes.pop("shown")
        shown.hide()
        parts.row_boxes["loop"].setVisible(True)

        def follow() -> None:
            self.start_over.setChecked(bool(parts.shown.value()))
            self.start_over.setEnabled(str(parts.plays.value()) == "bloom")

        self.start_over.toggled.connect(lambda on: parts.shown.set_value(on))
        for value in parts.plays.values:
            parts.plays.chip(value).clicked.connect(follow)
        follow()
        self.wave.set_file(parts.path.text().strip())
        if parts.on_media is not None:
            parts._media("info")
        self._file_seen = self._file_values()
        self._file_watch = QTimer(self)
        self._file_watch.setInterval(400)
        self._file_watch.timeout.connect(self._keep_file)
        self._file_watch.start()
        self.finished.connect(lambda _r: self._keep_file())

    def _file_values(self) -> dict:
        """The file tab's settings now. Volume, Mute and Monitor are this window's Sound tab's (said at once)."""
        values = {k: v for k, v in self.file_parts.values().items() if k not in ("volume_db", "muted", "monitor")}
        values["\0key"] = self.file_parts.key_combo()
        return values

    def _keep_file(self) -> None:
        if self.file_parts is None or self.on_file is None:
            return
        now = self._file_values()
        changes = {k: v for k, v in now.items() if self._file_seen.get(k) != v}
        if not changes:
            return
        self._file_seen = now
        changes.pop("\0key", None)
        self.on_file(self.sound.id, changes, self.file_parts)

    def _type_pill(self, pill) -> None:
        """Type as the mockup's pick: the type's colored dot, its name, then the same chevron as every pick."""
        from sprigcast.app.transitions_panel import chevron_pill, pill_words

        chevron_pill(pill)
        dot = QLabel()
        dot.setFixedSize(10, 10)
        pill.layout().insertWidget(0, dot)
        pill.layout().setContentsMargins(12, 0, 12, 0)
        pill.layout().setSpacing(7)

        def show() -> None:
            name = pill.currentText()
            dot.setStyleSheet(f"background: {GROUP_COLOURS.get(name, theme.MUTED)}; border-radius: 5px;")
            pill_words(pill, tr(name))
            pill.setFixedWidth(pill.maximumWidth() + 17)

        pill._show = show  # (PillPick redraws through _show: now it fills this row, not its own text)
        show()

    def rename_here(self, done: Callable[[str], None]) -> None:
        """(user 2026-12-03 "change all in place") the name at the top turns into a text box, nothing pops up.
        Enter or clicking away keeps it, Esc puts it back; done(new name) runs only when it changed."""
        from sprigcast.app.inline_rename import EDIT_H, edit_style
        from sprigcast.app.sound_strips import _NameEdit

        if getattr(self, "_renaming", None) is not None:
            return
        keep = self.title.text()

        def finished(value: str | None) -> None:
            edit, self._renaming = self._renaming, None
            self.title.show()
            if edit is not None:
                edit.hide()
                edit.deleteLater()
            new = (value or "").strip()
            if value is not None and new and new != keep:
                self.title.setText(new)
                done(new)

        edit = self._renaming = _NameEdit(self, finished)
        edit.setText(keep)
        edit.setAccessibleName(tr("Sound name"))
        edit.setStyleSheet(edit_style(18))
        at = self.title.mapTo(self, QPoint(0, 0))
        width = max(self.title.width() + 40, 200)
        edit.setGeometry(at.x() - 8, at.y() + self.title.height() // 2 - EDIT_H // 2 - 2, width, EDIT_H + 4)
        self.title.hide()
        edit.show()
        edit.selectAll()
        edit.setFocus()

    def _mute(self, on: bool) -> None:
        self.mute.setIcon(icons.icon("volume-off", theme.MUTE_OFF_INK, 18) if on
                          else icons.icon("volume-on", theme.MUTE_ON_INK, 18))
        self.mute.setIconSize(QSize(17, 17))
        self.mute.setToolTip(tt("Muted") if on else tt("Mute"))
        if self.tune.mute.isChecked() != on:
            self.tune.mute.setChecked(on)

    def show_sound(self, sound: Sound) -> None:
        """Show `sound` (again, after a change from elsewhere: the card's own mute, a rename)."""
        self.sound = sound
        self.tune.show_sound(sound)
        self.where.setVisible(sound.apps is not None and self.file_parts is None)  # (a sound file has its File row)
        drop = self.device is not None and sound.device is not None  # a mic or desktop sound: its devices
        if self.device is not None:
            self.device.setVisible(drop)
            if drop:
                self.device.show_device(sound.device)
        self.tune.apps.setVisible(not drop)
        if self.change is not None:
            self.change.setVisible(not drop)
        self._show_type(sound.group)
        self.mute.blockSignals(True)
        self.mute.setChecked(sound.muted)
        self.mute.blockSignals(False)
        self._mute(sound.muted)
        in_split = bool(sound.split)
        self.tune.hear_pick.setVisible(not in_split)
        self.split_row.setVisible(in_split)
        if in_split:
            mode = "only" if sound.monitor == "only" else "on" if sound.monitor else "off"
            heard = {"off": tr("Stream only"), "on": tr("Stream and your headphones"),
                     "only": tr("Only your headphones")}[mode]
            self.split_note.setText(tr("Set in App Split's {channel} channel: {heard}.", channel=sound.split,
                                       heard=heard))
        self.no_monitor.setVisible(not sound.can_monitor and not in_split)
        filtered = bool(sound.filters)  # nothing between them without filters: one meter says it all
        if self.before is not None:
            self.show_filtered(filtered)
        self.more.set_holds(["Playlist", "Plays in", "Fades", "Goes to", "Delay"] if self.file_parts is not None
                            else ["Balance", "Mono", "Delay", "Goes to", "Type", "Ducking"]
                            + (["Low Delay"] if self._has_low_delay(sound) else []))
        if self._more_made:
            self._show_more(sound)
        for key in self.values:
            self._show_value(key, force=True)

    def _show_more(self, sound: Sound) -> None:
        self.mono.blockSignals(True)
        self.mono.setChecked(sound.mono)
        self.mono.blockSignals(False)
        self.music.blockSignals(True)
        self.music.setChecked(sound.music)
        self.music.blockSignals(False)
        self._music_fades(sound.music)
        self._show_leaf_files(sound)
        self.low_delay_row.setVisible(self._has_low_delay(sound))
        self.low_delay.blockSignals(True)
        self.low_delay.setChecked(bool(sound.low_delay))
        self.low_delay.blockSignals(False)
        self._low_delay_lights(sound.monitor)

    @staticmethod
    def _has_low_delay(sound: Sound) -> bool:
        return sound.low_delay is not None and sound.can_monitor and not sound.split

    def show_filtered(self, on: bool) -> None:
        """Before Filters and After Filters, or one Level when it has none."""
        if self.before is None:
            return
        self.before_box.setVisible(on)
        self._loud_rows[0 if on else 1].addWidget(self.loud)
        self.after_name.setText(tt("After filters") if on else tt("Level"))
        self._hear(on)

    def _show_type(self, group: str) -> None:
        """The type beside the name (its colored dot and its word, as on the Type pick), and its color on the icon."""
        colour = GROUP_COLOURS.get(group, theme.MUTED)
        self.type_chip.setText(f'<span style="color: {theme.ink_on(colour, theme.RAISED, theme.INK_DOT)}">●</span>'
                               f"&nbsp; {tr(group)}")
        self.type_chip.setStyleSheet(f"QLabel {{ background: {theme.RAISED}; color: {theme.TEXT_BRIGHT};"
                                     f" border: 1px solid {theme.SECTION_EDGE}; border-radius: 13px;"
                                     " padding: 0px 12px; font-weight: 700; }")
        self._show_kind(group)

    def _show_leaf_files(self, sound) -> None:
        while self.leaf_pills.count():
            item = self.leaf_pills.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
        self.leaf_buttons = {}
        for leaf_id, name, on in sound.leaf_files:
            pill = QPushButton()
            pill.setText(name)
            pill.setObjectName("goesPill")
            pill.setCheckable(True)
            pill.setChecked(on)
            pill.setAutoDefault(False)
            pill.setStyleSheet(goes_pill())
            pill.setCursor(Qt.CursorShape.PointingHandCursor)
            pill.setToolTip(tr("Lit: {sound} is heard in {leaf}'s own file. With nothing sent to it, a sprig's own "
                               "sound goes in.", sound=sound.name, leaf=name))
            pill.clicked.connect(self._leaf_files_clicked)
            self.leaf_pills.addWidget(pill)
            self.leaf_buttons[leaf_id] = pill
        self.leaf_row.setVisible(bool(sound.leaf_files))

    def _leaf_files_clicked(self) -> None:
        self._on_change(self.tune.sound_id, {"leaf_records": [i for i, b in self.leaf_buttons.items() if b.isChecked()]})

    def _to_split(self) -> None:
        """Close this and open Tools → Sound → App Split, where its channel says who hears it."""
        from PySide6.QtCore import QTimer

        owner = self.parentWidget().window() if self.parentWidget() is not None else None
        opener = getattr(owner, "open_audio_split", None)
        self.accept()
        if opener is not None:
            QTimer.singleShot(0, owner, opener)

    def _music_toggled(self, on: bool) -> None:
        self._music_fades(on)
        self._on_change(self.tune.sound_id, {"music_mode": on})

    def _music_fades(self, on: bool) -> None:
        """Music Mode on: Mono and Lowers others don't apply (it stays stereo and never leads ducking)."""
        for widget in (self.mono, self.tune.duck):
            widget.setEnabled(not on)
        tip = tr("Off while Music Mode is on") if on else ""
        self.mono.setToolTip(tip or self.tune.mono.toolTip())

    def _low_delay_lights(self, monitor) -> None:
        """Low Delay only does something while you hear the sound (Monitor On or Only): faded while it's Off."""
        on = bool(monitor)
        self.low_delay.setEnabled(on)
        self.low_delay_hint.setText(tr("Hears it before filters") if on else tr("Works when Monitor is On or Only"))

    def _show_value(self, key: str, force: bool = False) -> None:
        """The slider's value in its box (not while you're typing in it)."""
        box = self.values[key]
        if box.hasFocus() and not force:
            return
        value = self.tune.volume.value() if key == "volume" else self.tune.balance.value()
        if key == "volume":
            box.setText(format(value, "+d") if value else "0")  # its "dB" stands outside the box
        else:
            box.setText("0" if value == 0 else format(value, "+d"))

    def _typed(self, key: str, slider, span: tuple[int, int]) -> None:
        number = read_number(self.values[key].text(), *span)
        if number is not None and number != slider.value():
            slider.setValue(number)  # the page sends the change, as a drag does
        self._show_value(key, force=True)
