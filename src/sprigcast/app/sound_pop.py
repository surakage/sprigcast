"""A sound's settings as a pop-up (Version 1 mockup 41, "spop"): the user moved them out of the card into a
pop-up (2026-12-02). Live's Sound card opens it when a sound is clicked.

It is the same TunePage the card used, laid out as the mockup: the sound's icon, name, rename pencil, Mute and
× at the top; Source, Volume and More on the left; Monitor (with Goes to) and Filters on the right;
Done. Every change still applies at once, through the page's own on_change.
"""

from __future__ import annotations

import re
from collections.abc import Callable

from PySide6.QtCore import QPoint, QSize, Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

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


class SoundPop(CardDialog):
    """modal(SoundPop(sound, on_change, on_filters, on_rename)): one sound's settings."""

    def __init__(self, sound: Sound, on_change: Callable[[str, dict], None], on_filters: Callable[[str], None],
                 on_rename: Callable[[str], None] | None = None, parent: QWidget | None = None,
                 on_apps: Callable[[str], None] | None = None,
                 on_blooms: Callable[[str], None] | None = None, plays_in: Callable[[], str] | None = None,
                 devices: Callable[[str], tuple[list[str], list[str]] | None] | None = None,
                 on_device: Callable[[str, str], None] | None = None, file_parts=None,
                 on_file: Callable[[str, dict, object], None] | None = None):
        """on_blooms and plays_in (Build): the blooms the sound plays in, shown under its source with Change
        (mockup 41); on_blooms opens the Blooms picker, then plays_in() gives the words to show again.
        devices and on_device: a mic's or desktop sound's Source is a drop-down of its devices, in place of
        its name and Change (devices(sound id) lists them; on_device(sound id, device) switches it).
        file_parts and on_file: a sound file's own settings (a MediaDialog: File, Playlist, Now Playing, Playback)
        on a tab of their own beside Sound, so a sound file has one settings window (user 2026-12-19: "it should
        not have two separate settings, combine both settings"); on_file(sound id, changes, file_parts) keeps
        each change as it's made."""
        from sprigcast.app.between_blooms import _room

        super().__init__(sound.name, parent, width=min(WIDTH, _room(parent)))
        self.heading.hide()
        self.sound = sound
        tune = self.tune = TunePage(on_change, on_filters, self.accept, on_apps)
        self._on_change = on_change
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
        self.title = title
        if on_rename is not None:
            pencil = _disc("pencil", "Rename")
            pencil.clicked.connect(lambda: on_rename(sound.id))
            head.addWidget(pencil)
        head.addStretch(1)
        self.mute = _disc("speaker", "Mute", checkable=True)
        # (user 2026-12-02) bright green while the sound plays, red while it's muted, the speaker in white
        # (user 2026-12-04) the pearl mute of the Sound card: off-white, the speaker green or red
        self.mute.setStyleSheet(theme.pearl_mute_disc(30))
        self.mute.setIcon(icons.icon("volume-on", theme.MUTE_ON_INK, 18))
        self.mute.toggled.connect(self._mute)
        head.addWidget(self.mute)
        close = _disc("close", "Close")
        theme.make_cross(close, 30, red=True)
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
        self.file_parts, self.on_file = file_parts, on_file
        self.pages = None
        if file_parts is not None:
            self._file_tabs(file_parts, columns)
        else:
            self.body.addLayout(columns)

        # Source (user 2026-12-02: one plain word): the device, app or file, and Change (only when there is one)
        self.where, box = self._box(left, "Source")
        tune.apps.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 700; background: transparent;")
        source = QHBoxLayout()
        source.setSpacing(10)
        self.source_icon = QLabel()
        self.source_icon.setStyleSheet("background: transparent;")
        source.addWidget(self.source_icon)
        source.addWidget(tune.apps, 1)
        self.device = None
        if devices is not None and on_device is not None:
            self.device = DeviceBox(lambda: devices(self.sound.id), lambda d: on_device(self.sound.id, d))
            source.addWidget(self.device, 1)
        self.change = None
        if on_apps is not None:
            change = self.change = QPushButton(tt("Change"))
            change.setStyleSheet(theme.button_style(12, "4px 12px") + "QPushButton { font-weight: 700; }")
            change.setCursor(Qt.CursorShape.PointingHandCursor)
            change.setToolTip(tr("Change where this sound comes from"))
            change.clicked.connect(lambda: on_apps(self.sound.id))
            source.addWidget(change)
        box.addLayout(source)
        self.plays_in = None
        if on_blooms is not None and plays_in is not None:
            box.addWidget(_label("Plays in", None))
            plays = QHBoxLayout()
            plays.setSpacing(10)
            self.plays_in = QLabel(plays_in())
            self.plays_in.setWordWrap(True)
            self.plays_in.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 700; background: transparent;")
            plays.addWidget(self.plays_in, 1)
            change = QPushButton(tt("Change"))
            change.setStyleSheet(theme.button_style(12, "4px 12px") + "QPushButton { font-weight: 700; }")
            change.setCursor(Qt.CursorShape.PointingHandCursor)
            change.setToolTip(tr("Pick the blooms this sound plays in"))

            def pick() -> None:
                on_blooms(self.sound.id)
                self.plays_in.setText(plays_in())

            change.clicked.connect(pick)
            plays.addWidget(change)
            box.addLayout(plays)

        # Volume: Volume and Balance as slider + a box to type in; Delay box and Mono switch
        # (user 2026-12-05) "cant type in the volume box or left and right": the boxes were labels. Now they're
        # text boxes: type a number, Enter (or click away) moves the slider; the slider writes back into them.
        _volume, box = self._box(left, "Volume")
        self.values: dict[str, QLineEdit] = {}
        for key, slider, label, text, longest, span in (
                ("volume", tune.volume, tune.volume_label, "Volume", ("−60 dB", "+12 dB"), VOLUME_RANGE),
                ("balance", tune.balance, tune.balance_label, "Balance", ("-100", "+100"), BALANCE_RANGE)):
            label.hide()
            value = QLineEdit()
            value.setObjectName(f"soundValue_{key}")
            value.setStyleSheet(VALUE_BOX)
            value.setAccessibleName(tt(text))
            value.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)  # (user: at the left)
            value.setFixedWidth(_value_width(*longest))  # just its longest value and a gap (user 2026-12-02)
            value.setToolTip(tr("Type a number of dB, then Enter") if key == "volume"
                             else tr("0 is the middle; minus moves it left, plus right (-100 to +100)"))
            value.editingFinished.connect(lambda k=key, s=slider, sp=span: self._typed(k, s, sp))
            slider.valueChanged.connect(lambda _v, k=key: self._show_value(k))
            slider.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            self.values[key] = value
            box.addLayout(_row(_label(text), slider, value, stretch_at=1))
        # Delay: up to four numbers, at the right with a gap before the edge (user 2026-12-02)
        tune.delay.setStyleSheet(
            f"QSpinBox#tuneDelay {{ background: {theme.FIELD}; border: 1px solid {theme.FIELD_EDGE};"
            f" border-radius: 10px; padding: 4px 0px; color: {theme.TEXT_BRIGHT}; font-weight: 700; }}"
            f"QSpinBox#tuneDelay:focus {{ border-color: {theme.ACCENT}; }}"
            "QSpinBox#tuneDelay::up-button, QSpinBox#tuneDelay::down-button { subcontrol-origin: margin;"
            " width: 0px; height: 0px; border: none; }")
        tune.delay.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        tune.delay.lineEdit().setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        # (user 2026-12-19 "not sticking to the edge and sized properly") the number sits 10 px in from the edge
        # (a spin box's own padding misses its line box on some systems), and the box is as wide as Volume's and
        # Balance's, under them at the right (later: snug to "2000 ms", not Volume's width)
        tune.delay.lineEdit().setTextMargins(10, 0, 10, 0)
        tune.delay.lineEdit().setStyleSheet("background: transparent; border: none; padding: 0;")
        # (user 2026-12-19 "does delay need that much space?") just its longest value, "2000 ms", and the gap
        tune.delay.setFixedWidth(_value_width("2000 ms"))
        tune.delay.setFixedHeight(self.values["volume"].sizeHint().height())
        self.mono = Switch()
        self.mono.setAccessibleName(tr("Mono"))
        self.mono.setToolTip(tune.mono.toolTip())
        self.mono.toggled.connect(tune.mono.setChecked)  # the page's own box sends the change
        tune.mono.hide()
        box.addLayout(_row(_label("Delay"), None, tune.delay))
        box.addLayout(_row(_label("Mono"), None, self.mono))

        # More: Type, Always show, Lowers others when it talks
        _more, box = self._box(left, "More")
        self._type_pill(tune.group)
        box.addLayout(_row(_label("Type"), None, tune.group))
        box.addLayout(_row(_label("Always show", None), None, tune.pin))
        box.addLayout(_row(_label("Lowers others when it talks", None), None, tune.duck))
        # (creator list M1, Root PR 1522) Music Mode: stereo, no speech filters, never leads ducking, 320 kbps
        # in recordings. Mono and "Lowers others" fade while it's on: they don't apply (Dew, build 7: no switch yet)
        self.music = Switch()
        self.music.setAccessibleName(tr("Music Mode"))
        self.music.setToolTip(tr("For music or an instrument: stays in stereo, skips the filters made for speech "
                                 "and never lowers other sounds. Recordings keep it at 320 kbps."))
        self.music.toggled.connect(self._music_toggled)
        box.addLayout(_row(_label("Music Mode", None), None, self.music))
        left.addStretch(1)

        # Monitor: Off | On | Only, then Goes to
        _monitor, box = self._box(right, "Monitor")
        # Off | On | Only: the silver pick, as Live | Build (user 2026-12-05 "fit the app style")
        tune.hear_pick.setStyleSheet(monitor_pick())
        tune.hear_pick.setFixedHeight(36)
        box.addWidget(tune.hear_pick)
        # In App Split: its channel's Stream / Both / Me sets this, so it's said here, with the way there
        self.split_row = QWidget()
        self.split_row.setStyleSheet("background: transparent;")
        split_box = QVBoxLayout(self.split_row)
        split_box.setContentsMargins(0, 0, 0, 0)
        split_box.setSpacing(6)
        self.split_note = QLabel()
        self.split_note.setWordWrap(True)
        self.split_note.setStyleSheet(f"color: {theme.TEXT}; background: transparent; font-size: 12px;")
        split_box.addWidget(self.split_note)
        from sprigcast.app.chat_bot_window import _pill

        self.open_split = _pill("Open App Split", theme.RESET_COLORS, "Who hears it is set by its channel there",
                                small=True)
        self.open_split.clicked.connect(self._to_split)
        split_box.addWidget(self.open_split, 0, Qt.AlignmentFlag.AlignLeft)
        self.split_row.hide()
        box.addWidget(self.split_row)
        # (user 2026-12-05 "i cant change the monitor") desktop sound can't be monitored (it already plays on your
        # speakers), and the switch looked as if it could: now it's faded and says why.
        self.no_monitor = QLabel(tr("Desktop sound already plays on your speakers, so Monitor stays off."))
        self.no_monitor.setWordWrap(True)
        self.no_monitor.setStyleSheet(f"color: {theme.TEXT}; background: transparent; font-size: 12px;")
        self.no_monitor.hide()
        box.addWidget(self.no_monitor)
        # (creator list M3) an instrument or mic heard straight from its capture, without the mix's wait: only
        # while Monitor is On or Only, and before its filters (Oak's PR 1546, settings "monitor_low_delay")
        self.low_delay = Switch()
        self.low_delay.setAccessibleName(tr("Low Delay (Instruments)"))
        self.low_delay.setToolTip(tr("Hear a guitar, keys or your mic with almost no wait in your headphones. You "
                                     "hear it before its filters. The stream is the same."))
        self.low_delay.toggled.connect(lambda on: on_change(self.tune.sound_id, {"monitor_low_delay": on}))
        self.low_delay_row = QWidget()
        self.low_delay_row.setStyleSheet("background: transparent;")
        rows = QVBoxLayout(self.low_delay_row)
        rows.setContentsMargins(0, 2, 0, 0)
        rows.setSpacing(2)
        rows.addLayout(_row(_label("Low Delay (Instruments)", None), None, self.low_delay))
        self.low_delay_hint = QLabel(tr("Hears it before filters"))
        self.low_delay_hint.setStyleSheet(f"color: {theme.LABEL}; background: transparent; font-size: 12px;")
        rows.addWidget(self.low_delay_hint)
        box.addWidget(self.low_delay_row)
        tune.hear_pick.picked.connect(self._low_delay_lights)
        goes_label = QLabel(tt("Goes to"))
        goes_label.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; background: transparent;")
        goes_label.setFont(_label("").font())
        box.addSpacing(4)
        box.addWidget(goes_label)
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
        leaf_head = QLabel(tt("Leaf Record"))
        leaf_head.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; background: transparent;")
        leaf_head.setFont(_label("").font())
        leaf_box.addWidget(leaf_head)
        from sprigcast.app.live_panel import FlowLayout

        self.leaf_holder = QWidget()
        self.leaf_holder.setStyleSheet("background: transparent;")
        self.leaf_pills = FlowLayout(self.leaf_holder, spacing=8)
        leaf_box.addWidget(self.leaf_holder)
        self.leaf_buttons: dict[str, QPushButton] = {}
        self.leaf_row.hide()
        box.addWidget(self.leaf_row)

        # Filters: numbered rows, Edit in the title
        filters, box = self._box(right, "Filters")
        edit = QPushButton()  # the pencil tile alone, like every Edit (user 2026-12-02)
        edit.setToolTip(tr("Noise gate, compressor, EQ..."))
        theme.edit_icon(edit)
        edit.setCursor(Qt.CursorShape.PointingHandCursor)
        edit.clicked.connect(lambda: on_filters(sound.id))
        self._filters_head.addWidget(edit)
        held = tune.filter_rows.parent()  # (the page's own box: a layout has one home)
        if held is not None:
            held.removeItem(tune.filter_rows)
            tune.filter_rows.setParent(None)
        box.addLayout(tune.filter_rows)
        tune.filters.setStyleSheet(f"color: {theme.LABEL}; background: transparent;")
        tune.filters.setFont(_label("").font())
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

    # A sound file: File & Playback | Sound, one window (user 2026-12-19) ---------------------------------------

    def _file_tabs(self, parts, columns: QHBoxLayout) -> None:
        """Two tabs under the name: File & Playback (its file and playlist, Now Playing, when it plays) and Sound
        (volume, who hears it, filters), each in two columns, so the window is never one long sheet."""
        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import QStackedWidget

        from sprigcast.app.media_dialog import Choice

        self.page_pick = Choice((("file", "File & Playback"), ("sound", "Sound")), "file", pill=True)
        # (a lone "&" on a button marks its key letter: "&&" shows one)
        self.page_pick.chip("file").setText(tt("File & Playback").replace("&", "&&"))
        self.page_pick.setStyleSheet(monitor_pick().replace("QFrame#segmented", "#segmented"))
        self.page_pick.setFixedHeight(40)
        for key, icon in (("file", "pack:note"), ("sound", "pack:mixer")):
            chip = self.page_pick.chip(key)
            both_looks = QIcon()  # light on the dark side, dark on the silver picked one
            for state, colour in ((QIcon.State.Off, theme.TEXT_BRIGHT), (QIcon.State.On, theme.PICK_TEXT)):
                both_looks.addPixmap(icons.icon(icon, colour, 16).pixmap(16, 16), QIcon.Mode.Normal, state)
            chip.setIcon(both_looks)
            chip.setIconSize(QSize(16, 16))
        self.body.addWidget(self.page_pick)
        self.pages = QStackedWidget()
        self.pages.setStyleSheet("QStackedWidget { background: transparent; }")
        file_page = QWidget()
        file_page.setStyleSheet("background: transparent;")
        both = QHBoxLayout(file_page)
        both.setContentsMargins(0, 0, 0, 0)
        both.setSpacing(16)
        left, right = QVBoxLayout(), QVBoxLayout()
        left.setSpacing(16)
        right.setSpacing(16)
        # The file, its playlist and Now Playing on the left, when it plays on the right: about as tall, so the
        # window stays short enough for a 768-high screen (a folder's long list scrolls after three rows)
        for column, sections in ((left, (parts.file_section, parts.playlist_box, parts.now_section)),
                                 (right, (parts.play_section,))):
            for section in sections:
                if section is not None:
                    column.addWidget(section)
            column.addStretch(1)
        both.addLayout(left, 1)
        both.addLayout(right, 1)
        self.pages.addWidget(file_page)
        sound_page = QWidget()
        sound_page.setStyleSheet("background: transparent;")
        columns.setContentsMargins(0, 0, 0, 0)
        sound_page.setLayout(columns)
        self.pages.addWidget(sound_page)
        self.body.addWidget(self.pages)
        for i, key in enumerate(("file", "sound")):
            self.page_pick.chip(key).clicked.connect(lambda _=False, at=i: self.pages.setCurrentIndex(at))
        parts.hide()  # the card itself stays behind, out of sight: its sections are here now
        self._file_seen = self._file_values()
        self._file_watch = QTimer(self)  # each change kept as it's made, like every other part of this window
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
        # a sound file's file is on its File & Playback tab
        self.where.setVisible(sound.apps is not None and getattr(self, "file_parts", None) is None)
        drop = self.device is not None and sound.device is not None  # a mic or desktop sound: its devices
        if self.device is not None:
            self.device.setVisible(drop)
            if drop:
                self.device.show_device(sound.device)
        self.tune.apps.setVisible(not drop)
        if self.change is not None:
            self.change.setVisible(not drop)
        colour = theme.ink_on(GROUP_COLOURS.get(sound.group, theme.MUTED), theme.PANEL, theme.INK_DOT)
        self.source_icon.setPixmap(icons.icon("mic" if sound.group == "Voice" else "speaker", colour, 16).pixmap(16, 16))
        self.mono.blockSignals(True)
        self.mono.setChecked(sound.mono)
        self.mono.blockSignals(False)
        self.music.blockSignals(True)
        self.music.setChecked(sound.music)
        self.music.blockSignals(False)
        self._music_fades(sound.music)
        self.mute.blockSignals(True)
        self.mute.setChecked(sound.muted)
        self.mute.blockSignals(False)
        self._mute(sound.muted)
        self._show_leaf_files(sound)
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
        self.low_delay_row.setVisible(sound.low_delay is not None and sound.can_monitor and not in_split)
        self.low_delay.blockSignals(True)
        self.low_delay.setChecked(bool(sound.low_delay))
        self.low_delay.blockSignals(False)
        self._low_delay_lights(sound.monitor)
        for key in self.values:
            self._show_value(key, force=True)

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
            pill.setToolTip(tr("Lit: {sound} is heard in {leaf}'s own file. With nothing sent to it, a leaf's own "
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
            box.setText(tr("{value} dB", value=format(value, "+d")) if value else tr("0 dB"))
        else:
            box.setText("0" if value == 0 else format(value, "+d"))

    def _typed(self, key: str, slider, span: tuple[int, int]) -> None:
        number = read_number(self.values[key].text(), *span)
        if number is not None and number != slider.value():
            slider.setValue(number)  # the page sends the change, as a drag does
        self._show_value(key, force=True)
