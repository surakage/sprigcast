"""A video or sound file's settings, as one rounded card. Same keys as sources/media.py MediaSource.defaults,
plus the sound keys its strip uses (volume_db, muted, monitor).

    ╭ Game Over ────────────────────────────╮
    │ ╭ File ───────────────────────────╮   │
    │ │ F:/…/2.webm             Choose… │   │
    │ ╰─────────────────────────────────╯   │
    │ ╭ Playback ───────────────────────╮   │
    │ │ Loop                        ( ) │   │
    │ │ When shown   [Restart][Resume]│
    │ │ When it ends [Last picture][Nothing]│
    │ │ Speed   [½][¾][1×][1¼][1½][2×]  │   │
    │ │ Use graphics card           ( ) │   │
    │ ╰─────────────────────────────────╯   │
    │ ╭ Sound ──────────────────────────╮   │
    │ │ Volume ────────●──── 0 dB  Mute │   │
    │ │ Monitor      [Off][On][Only]        │
    │ ╰─────────────────────────────────╯   │
    │                     Cancel  [ Save ]  │
    ╰────────────────────────────────────────╯
"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from sprigcast.app import theme
from sprigcast.app.card import CardDialog, field_label
from sprigcast.app.card import section as card_section
from sprigcast.app.live_stage import Switch
from sprigcast.sources.media import MediaSource, clamp_speed, file_filter, is_sound_file
from sprigcast.core.lang import tr, tt

CHIP = theme.button_style(15, "7px 14px")
SMALL_CHIP = CHIP + "QPushButton { padding: 7px 6px; }"
ROW_HEIGHT = 34
LABEL_WIDTH = 132
SPEEDS = ((0.5, "0.5×"), (0.75, "0.75×"), (1.0, "1×"), (1.25, "1.25×"), (1.5, "1.5×"), (2.0, "2×"))
HEAR = ((False, "Off"), (True, "On"), ("only", "Only"))  # Monitor: off, on, or only your headphones
VOLUME_RANGE = (-60, 12)  # dB, the same as the sound strip's slider


def _section(title: str) -> tuple[QFrame, QVBoxLayout]:
    return card_section(tr(title), 12)


def _name(text: str) -> QLabel:
    label = QLabel(tr(text))
    label.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 600; background: transparent;")  # crisp
    label.setMinimumWidth(104)
    return label


class Choice(QWidget):
    """A row of chips; one is picked. value() gives the picked one's value."""

    def __init__(self, options, current, parent: QWidget | None = None, style: str = CHIP, pill: bool = False,
                 stretch: bool = True):
        """pill: the V1 look (mockup 14), the picks in one rounded field, the picked one lit; stretch=False
        keeps it as wide as its words."""
        super().__init__(parent)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        if pill:
            from sprigcast.app.segmented import room_for_bold, segmented_style

            self.setObjectName("segmented")
            self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
            self.setStyleSheet(segmented_style().replace("QFrame#segmented", "#segmented"))
            row.setContentsMargins(3, 3, 3, 3)
            row.setSpacing(2)
        self.group = QButtonGroup(self)
        self.values: list[Any] = []
        for value, text in options:
            chip = QPushButton(tt(text))
            chip.setCheckable(True)
            chip.setAutoDefault(False)
            if not pill:
                chip.setStyleSheet(style)
            chip.setCursor(Qt.CursorShape.PointingHandCursor)
            if stretch:
                chip.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)  # share the width evenly
                chip.setMinimumWidth(chip.sizeHint().width())
            else:
                chip.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
            if pill:
                room_for_bold(chip)
            self.group.addButton(chip, len(self.values))
            self.values.append(value)
            row.addWidget(chip, 1 if stretch else 0)
        if not stretch:
            self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.set_value(current)

    def set_value(self, value) -> None:
        index = next((i for i, v in enumerate(self.values) if v == value and type(v) is type(value)), None)
        if index is None:
            index = next((i for i, v in enumerate(self.values) if v == value), 0)
        self.group.button(index).setChecked(True)

    def value(self):
        return self.values[max(0, self.group.checkedId())]

    def chip(self, value) -> QPushButton:
        return self.group.button(self.values.index(value))


class MediaDialog(CardDialog):
    """New or change a video or sound file. values() gives the settings to save."""

    def __init__(self, title: str, settings: dict[str, Any], parent: QWidget | None = None, primary: str = "Save",
                 only: str | None = None, blooms: list[tuple[str, str]] | None = None):
        super().__init__(title, parent, width=490)
        s = {**MediaSource.defaults, **settings}
        # + Add's Audio File and Video File leaves pick only their own kind of file (user, 2026-11-20)
        self.only = only if only in ("sound", "video") else None
        self.what = {"sound": "a sound file", "video": "a video"}.get(self.only, "a video or sound file")
        self.switches: dict[str, Switch] = {}

        from sprigcast.app.by_bloom import FileTile, title_icon

        self.add_close(*(title_icon("media") if self.only != "sound" else ()))
        # The file (V1 mockup 48: "Default", a tile with its name and Change; the path kept in a hidden field)
        where, box = _section(tt("Default") if blooms and self.only != "sound" else tt("File"))
        row = QHBoxLayout()
        row.setSpacing(8)
        self.path = self.line_edit(f"Pick {self.what}")
        self.path.setText(str(s.get("path", "") or ""))
        self.path.setCursorPosition(0)
        row.addWidget(self.path, 1)
        self.file_tile = FileTile(self.path, "media", self._pick_file)
        row.addWidget(self.file_tile, 1)
        box.addLayout(row)
        self.body.addWidget(where)
        # Another file in some blooms (a video only: a sound file plays where it's placed).
        self.by_bloom = None
        if blooms and self.only != "sound":
            from sprigcast.app.by_bloom import ByBloom

            self.by_bloom = ByBloom("media", blooms, s, file_filter(self.only))
            self.body.addWidget(self.by_bloom)

        # How it plays.
        play, box = _section(tt("Playback"))
        self.loop = self._switch("loop", bool(s["loop"]))
        self.on_start = self._switch("play_on_start", bool(s["play_on_start"]))
        self.shown = Choice(((True, "Restart"), (False, "Resume")), bool(s["restart_on_show"]), pill=True)
        self.ends = Choice(((False, "Last picture"), (True, "Nothing")), bool(s["clear_on_end"]), pill=True)
        speed = clamp_speed(s.get("speed", 1.0))
        speeds = SPEEDS if any(abs(v - speed) < 1e-6 for v, _ in SPEEDS) else (*SPEEDS, (speed, f"{speed:g}×"))
        self.speed = Choice(speeds, next((v for v, _ in speeds if abs(v - speed) < 1e-6), 1.0), pill=True)
        self.hw = self._switch("hw_decode", bool(s.get("hw_decode", False)))
        self.hw.setToolTip(tr("Decode on the graphics card: lighter on the CPU for big videos"))
        self.rows: dict[str, tuple[QLabel, QWidget]] = {}
        self.row_boxes: dict[str, QWidget] = {}
        # (mockup 48) the switches first, name left and switch right; each set of choices under its name
        for key, text, widget in (("loop", "Loop", self.loop), ("play_on_start", "Play at launch", self.on_start),
                                  ("hw_decode", "Use graphics card", self.hw),
                                  ("shown", "When shown", self.shown), ("ends", "When it ends", self.ends),
                                  ("speed", "Speed", self.speed)):
            # One row widget each, so hiding a row leaves no gap.
            holder = QWidget()
            holder.setStyleSheet("background: transparent;")
            switch = isinstance(widget, Switch)
            line = QHBoxLayout(holder) if switch else QVBoxLayout(holder)
            line.setContentsMargins(0, 0, 0, 0)
            line.setSpacing(14 if switch else 6)
            label = _name(tt(text)) if switch else field_label(text)
            line.addWidget(label, 1 if switch else 0)
            line.addWidget(widget)
            box.addWidget(holder)
            self.rows[key] = (label, widget)
            self.row_boxes[key] = holder
        self.body.addWidget(play)

        # Its sound: the same volume, mute and who-hears-it as its strip under the canvas.
        sound, box = _section(tt("Sound"))
        volume_row = QHBoxLayout()
        volume_row.setSpacing(10)
        self.volume = QSlider(Qt.Orientation.Horizontal)
        self.volume.setRange(*VOLUME_RANGE)
        self.volume.setPageStep(3)
        self.volume.setValue(round(min(max(float(s.get("volume_db", 0.0) or 0.0), VOLUME_RANGE[0]), VOLUME_RANGE[1])))
        self.volume.setCursor(Qt.CursorShape.PointingHandCursor)
        self.volume_note = QLabel()
        self.volume_note.setMinimumWidth(48)
        self.volume_note.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.volume_note.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 600; background: transparent;")
        self.volume.valueChanged.connect(self._show_volume)
        # (mockup 48) the speaker mutes, the slider, then the level in its own box; Monitor under its name
        from sprigcast.app import icons

        self.mute = QPushButton()
        self.mute.setCheckable(True)
        self.mute.setChecked(bool(s.get("muted", False)))
        self.mute.setFixedSize(30, 30)
        self.mute.setToolTip(tt("Mute"))
        self.mute.setAccessibleName(tt("Mute"))
        self.mute.setStyleSheet(f"QPushButton {{ background: {theme.RAISED}; border: 1px solid {theme.EDGE};"
                                " border-radius: 15px; }"
                                f"QPushButton:checked {{ background: {theme.LIVE}; border-color: {theme.LIVE}; }}")
        self.mute.setCursor(Qt.CursorShape.PointingHandCursor)
        self.mute.toggled.connect(self._show_volume)
        self.volume_note.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-size: 15px; font-weight: 700;"
                                       f" background: {theme.FIELD}; border: 1px solid {theme.FIELD_EDGE};"
                                       " border-radius: 10px; padding: 0px 8px;")
        self.volume_note.setAlignment(Qt.AlignmentFlag.AlignCenter)
        # (user 2026-12-03 "still too wide") as wide as its widest level, no wider
        from PySide6.QtGui import QFont, QFontMetrics

        bold = QFont(self.volume_note.font())
        bold.setPixelSize(15)
        bold.setWeight(QFont.Weight.Bold)
        widest = max(QFontMetrics(bold).horizontalAdvance(t) for t in (tr("-60 dB"), tr("+12 dB"), tr("Muted")))
        self.volume_note.setFixedSize(widest + 8 * 2 + 2 + 4, 36)
        volume_row.addWidget(self.mute)
        volume_row.addWidget(self.volume, 1)
        volume_row.addWidget(self.volume_note)
        self._icons = icons
        box.addLayout(volume_row)
        monitor = s.get("monitor", False)
        self.hear = Choice(HEAR, "only" if monitor == "only" else bool(monitor), pill=True)
        box.addWidget(field_label("Monitor"))
        box.addWidget(self.hear)
        self.body.addWidget(sound)
        self._show_volume()

        self.yes = self.add_buttons(tr(primary))
        self.loop.toggled.connect(self._fit_to_file)
        self.path.textChanged.connect(self._fit_to_file)
        self._fit_to_file()

    # Pieces ---------------------------------------------------------------------------

    def _switch(self, key: str, on: bool) -> Switch:
        switch = Switch()
        switch.setChecked(on)
        switch.setCursor(Qt.CursorShape.PointingHandCursor)
        self.switches[key] = switch
        return switch

    def _show_volume(self) -> None:
        value = self.volume.value()
        self.volume.setEnabled(not self.mute.isChecked())
        muted = self.mute.isChecked()
        self.mute.setIcon(self._icons.icon("speaker-off" if muted else "speaker", "#ffffff" if muted else theme.TEXT_BRIGHT, 16))
        self.volume_note.setText((tr("Muted") if self.mute.isChecked() else (tr("{value} dB", value=format(value, '+d')) if value else tr("0 dB"))))

    def _fit_to_file(self) -> None:
        """A sound file has no picture: no When it ends, but Play at launch. A loop never ends."""
        path = self.path.text().strip()
        sound = is_sound_file(path) if path else self.only == "sound"
        leaf = self.only == "sound"  # an Audio File leaf plays while its bloom is on air: When shown, not at launch
        for key, shown in (("play_on_start", sound and not leaf), ("ends", not sound), ("shown", not sound or leaf),
                           ("hw_decode", not sound)):
            self.row_boxes[key].setVisible(shown)
        self.ends.setEnabled(not self.loop.isChecked())
        self.rows["ends"][0].setEnabled(not self.loop.isChecked())

    def _pick_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, tr("Choose {what}", what=self.what), self.path.text(), file_filter(self.only))
        if path:
            self.path.setText(path)
            self.path.setCursorPosition(0)

    def values(self) -> dict[str, Any]:
        return {
            "path": self.path.text().strip(),
            "loop": self.loop.isChecked(),
            "restart_on_show": bool(self.shown.value()),
            "clear_on_end": bool(self.ends.value()),
            "play_on_start": self.on_start.isChecked(),
            "speed": float(self.speed.value()),
            "hw_decode": self.hw.isChecked(),
            "volume_db": float(self.volume.value()),
            "muted": self.mute.isChecked(),
            "monitor": self.hear.value(),
            **(self.by_bloom.values() if self.by_bloom is not None else {}),
        }
