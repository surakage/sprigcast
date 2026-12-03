"""A sound's settings as a pop-up (Version 1 mockup 41, "spop"): the user moved them out of the card into a
pop-up (2026-12-02). Live's Sound card opens it when a sound is clicked.

It is the same TunePage the card used, laid out as the mockup: the sound's icon, name, rename pencil, Mute and
× at the top; Where It Comes From, Volume and More on the left; Monitor (with Goes to) and Filters on the right;
Done. Every change still applies at once, through the page's own on_change.
"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from sprigcast.app import card, icons, theme
from sprigcast.app.card import PRIMARY_PILL, CardDialog
from sprigcast.app.live_stage import Switch
from sprigcast.app.sound_card import GROUP_COLOURS, Sound, TunePage
from sprigcast.core.lang import tr, tt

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
    label.setStyleSheet(f"color: {theme.TEXT}; font-weight: 700; background: transparent;")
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


VALUE_BOX = (f"background: {theme.FIELD}; border: 1px solid {theme.FIELD_EDGE}; border-radius: 10px;"
             f" padding: 6px 10px; color: {theme.TEXT}; font-weight: 600;")

# Goes To as the mockup: an outlined pill in the picked color when on, a quiet raised one when off
GOES_PILL = (f"QPushButton#goesPill {{ background: {theme.RAISED}; color: {theme.LABEL}; border: 1px solid transparent;"
             " border-radius: 15px; min-height: 28px; max-height: 28px; padding: 0px 14px; font-weight: 700; }"
             f"QPushButton#goesPill:hover {{ background: {theme.RAISED_HOVER}; }}"
             f"QPushButton#goesPill:checked {{ background: {theme.SELECT_BG}; color: {theme.SELECT_TEXT};"
             f" border: 1.5px solid {theme.SELECT_EDGE}; }}"
             f"QPushButton#goesPill:disabled {{ color: {theme.EDGE_STRONG}; }}")


class SoundPop(CardDialog):
    """modal(SoundPop(sound, on_change, on_filters, on_rename)): one sound's settings."""

    def __init__(self, sound: Sound, on_change: Callable[[str, dict], None], on_filters: Callable[[str], None],
                 on_rename: Callable[[str], None] | None = None, parent: QWidget | None = None):
        from sprigcast.app.between_blooms import _room

        super().__init__(sound.name, parent, width=min(WIDTH, _room(parent)))
        self.heading.hide()
        self.sound = sound
        tune = self.tune = TunePage(on_change, on_filters, self.accept)
        tune.setParent(self)
        tune.hide()  # its widgets move into the cards below; the page itself stays behind, out of sight
        tune.meter.hide()

        # The top: icon, name, pencil | Mute, ×
        head = QHBoxLayout()
        head.setSpacing(10)
        kind = QLabel()
        voice = sound.group == "Voice"
        colour = theme.ink_on(GROUP_COLOURS.get(sound.group, theme.MUTED), theme.PANEL, theme.INK_DOT)
        kind.setPixmap(icons.icon("mic" if voice else "speaker", colour, 22).pixmap(22, 22))
        kind.setStyleSheet("background: transparent;")
        head.addWidget(kind)
        title = tune.title
        title.setWordWrap(False)
        font = title.font()
        font.setPixelSize(22)
        font.setWeight(font.Weight.Black)
        title.setFont(font)
        title.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; background: transparent;")
        head.addWidget(title)
        if on_rename is not None:
            pencil = _disc("pencil", "Rename")
            pencil.clicked.connect(lambda: on_rename(sound.id))
            head.addWidget(pencil)
        head.addStretch(1)
        self.mute = _disc("speaker", "Mute", checkable=True)
        self.mute.toggled.connect(self._mute)
        head.addWidget(self.mute)
        close = _disc("close", "Close")
        theme.make_cross(close, 30)
        close.clicked.connect(self.accept)
        head.addWidget(close)
        self.body.addLayout(head)

        columns = QHBoxLayout()
        columns.setSpacing(16)
        left, right = QVBoxLayout(), QVBoxLayout()
        left.setSpacing(16)
        right.setSpacing(16)
        columns.addLayout(left, 1)
        columns.addLayout(right, 1)
        self.body.addLayout(columns)

        # Where It Comes From: the device, app or file (only when there is one to name)
        self.where, box = self._box(left, "Where it comes from")
        tune.apps.setStyleSheet(f"color: {theme.TEXT}; font-weight: 600; background: transparent;")
        box.addWidget(tune.apps)

        # Volume: Volume and Left and Right as slider + value box; Delay box and Mono switch
        _volume, box = self._box(left, "Volume")
        for slider, value, text in ((tune.volume, tune.volume_label, "Volume"),
                                    (tune.balance, tune.balance_label, "Left and right")):
            value.setStyleSheet(VALUE_BOX)
            value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            value.setFixedWidth(value.fontMetrics().horizontalAdvance("100% right") + 24)
            slider.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            box.addLayout(_row(_label(text), slider, value, stretch_at=1))
        tune.delay.setFixedWidth(110)
        tune.delay.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.mono = Switch()
        self.mono.setAccessibleName(tr("Mono"))
        self.mono.setToolTip(tune.mono.toolTip())
        self.mono.toggled.connect(tune.mono.setChecked)  # the page's own box sends the change
        tune.mono.hide()
        box.addLayout(_row(_label("Delay"), tune.delay, None, _label("Mono", None), self.mono))

        # More: Type, Always show, Lowers others when it talks
        _more, box = self._box(left, "More")
        box.addLayout(_row(_label("Type"), None, tune.group))
        box.addLayout(_row(_label("Always show", None), None, tune.pin))
        box.addLayout(_row(_label("Lowers others when it talks", None), None, tune.duck))
        left.addStretch(1)

        # Monitor: Off | On | Only, then Goes to
        _monitor, box = self._box(right, "Monitor")
        box.addWidget(tune.hear_pick)
        goes_label = QLabel(tt("Goes to"))
        goes_label.setStyleSheet(f"color: {theme.LABEL}; font-weight: 600; background: transparent;")
        box.addSpacing(4)
        box.addWidget(goes_label)
        goes = QHBoxLayout()
        goes.setSpacing(8)
        for button in tune.goes.values():
            button.setStyleSheet(GOES_PILL)
            goes.addWidget(button)
        goes.addStretch(1)
        box.addLayout(goes)

        # Filters: numbered rows, Edit in the title
        filters, box = self._box(right, "Filters")
        edit = QPushButton(tt("Edit"))
        edit.setStyleSheet(theme.button_style(12, "4px 12px") + "QPushButton { font-weight: 700; }")
        edit.setCursor(Qt.CursorShape.PointingHandCursor)
        edit.clicked.connect(lambda: on_filters(sound.id))
        self._filters_head.addWidget(edit)
        held = tune.filter_rows.parent()  # (the page's own box: a layout has one home)
        if held is not None:
            held.removeItem(tune.filter_rows)
            tune.filter_rows.setParent(None)
        box.addLayout(tune.filter_rows)
        tune.filters.setStyleSheet(f"color: {theme.LABEL}; font-weight: 600; background: transparent;")
        box.addWidget(tune.filters)
        box.addStretch(1)
        right.addStretch(1)

        foot = QHBoxLayout()
        foot.addStretch(1)
        done = QPushButton(tt("Done"))
        done.setStyleSheet(PRIMARY_PILL + "QPushButton { font-size: 15px; padding: 9px 30px; border-radius: 19px; }")
        done.setCursor(Qt.CursorShape.PointingHandCursor)
        done.setDefault(True)
        done.clicked.connect(self.accept)
        foot.addWidget(done)
        self.body.addSpacing(4)
        self.body.addLayout(foot)
        self.show_sound(sound)

    def _box(self, column: QVBoxLayout, title: str):
        frame, box = card.section("", spacing=12)
        box.setContentsMargins(20, 16, 20, 18)
        head = QHBoxLayout()
        name = card.section_title(title)
        head.addWidget(name)
        head.addStretch(1)
        box.addLayout(head)
        self._filters_head = head
        column.addWidget(frame)
        return frame, box

    def _mute(self, on: bool) -> None:
        self.mute.setIcon(icons.icon("speaker-off" if on else "speaker", theme.DISC_ICON, 16))
        self.mute.setToolTip(tt("Muted") if on else tt("Mute"))
        if self.tune.mute.isChecked() != on:
            self.tune.mute.setChecked(on)

    def show_sound(self, sound: Sound) -> None:
        """Show `sound` (again, after a change from elsewhere: the card's own mute, a rename)."""
        self.sound = sound
        self.tune.show_sound(sound)
        self.where.setVisible(sound.apps is not None)
        self.mono.blockSignals(True)
        self.mono.setChecked(sound.mono)
        self.mono.blockSignals(False)
        self.mute.blockSignals(True)
        self.mute.setChecked(sound.muted)
        self.mute.blockSignals(False)
        self._mute(sound.muted)
