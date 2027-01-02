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

import logging
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QFontMetrics as _Metrics
from PySide6.QtWidgets import (
    QButtonGroup,
    QFileDialog,
    QFrame,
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
from sprigcast.sources.media import (FADE_MAX_S, MediaSource, clamp_speed, fade_seconds, file_filter, is_sound_file,
                                     plays_mode, waits_for_play)
from sprigcast.core.lang import tr, tt

CHIP = theme.button_style(15, "7px 14px")
SMALL_CHIP = CHIP + "QPushButton { padding: 7px 6px; }"
ROW_HEIGHT = 34
LABEL_WIDTH = 132
SPEEDS = ((0.5, "0.5×"), (0.75, "0.75×"), (1.0, "1×"), (1.25, "1.25×"), (1.5, "1.5×"), (2.0, "2×"))
HEAR = ((False, "Off"), (True, "On"), ("only", "Only"))  # Monitor: off, on, or only your headphones
# (user 2026-12-16 "a more user friendly and improved way to play audio files") when a sound file plays, one choice
PLAYS = (("bloom", "With Its Bloom"), ("hand", "When I Press Play"), ("open", "When SprigCast Opens"))
PLAYS_NOTES = {
    "bloom": "Starts when one of its blooms goes on air (the ones picked in Plays In, else the ones it's placed in)"
             " and stops when none is.",
    "hand": "Waits for Play on its strip or its key.",
    "open": "Plays from when SprigCast opens, whatever is on air.",
}
NEW_FADE_S = 0.5  # a new sound file fades in and out this long; one saved without a fade keeps none
VOLUME_RANGE = (-60, 12)  # dB, the same as the sound strip's slider

log = logging.getLogger(__name__)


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
                 stretch: bool = True, wrap: bool = False):
        """pill: the V1 look (mockup 14), the picks in one rounded field, the picked one lit; stretch=False
        keeps it as wide as its words. wrap (with pill, stretch=False): a pill wider than its row goes on in a
        second line, so no pick lies over the next (Dew G14: French Blocked Words at 1024)."""
        super().__init__(parent)
        self._wrap = bool(wrap and pill and not stretch)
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
        if pill and len(self.values) == 2:  # (user 2026-12-24 "make sure they stay flush") two sides, one width
            from sprigcast.app.segmented import same_width

            same_width(self.group.buttons())
        if self._wrap:
            row.setSizeConstraint(QHBoxLayout.SizeConstraint.SetNoConstraint)  # (it may be narrower than one line)
            self._per_line = len(self.values)
            self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        elif not stretch:
            self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.set_value(current)

    def _fits(self, width: int) -> int:
        """How many picks fit on one line in this width (at least one)."""
        margins = self.layout().contentsMargins()
        gap = 2
        room, count, used = width - margins.left() - margins.right(), 0, 0
        for chip in self.group.buttons():
            need = max(chip.minimumWidth(), chip.sizeHint().width())
            if count and used + gap + need > room:
                break
            used += (gap if count else 0) + need
            count += 1
        return max(1, count)

    def minimumSizeHint(self):  # noqa: N802 (Qt's name)
        if not self._wrap:
            return super().minimumSizeHint()
        from PySide6.QtCore import QSize

        margins = self.layout().contentsMargins()
        widest = max(max(c.minimumWidth(), c.sizeHint().width()) for c in self.group.buttons())
        return QSize(widest + margins.left() + margins.right(), self.minimumHeight() or super().minimumSizeHint().height())

    def resizeEvent(self, event) -> None:  # noqa: N802 (Qt's name)
        super().resizeEvent(event)
        if not self._wrap:
            return
        per_line = self._fits(self.width())
        if per_line == self._per_line:
            return
        self._per_line = per_line
        self._relay(per_line)

    def _relay(self, per_line: int) -> None:
        """The picks in lines of per_line, each line as wide as its words, under one another."""
        outer = self.layout()
        chips = self.group.buttons()
        for chip in chips:
            outer.removeWidget(chip)
        while outer.count():
            item = outer.takeAt(0)
            if item.layout() is not None:
                item.layout().deleteLater()
        if not isinstance(outer, QVBoxLayout):
            margins = outer.contentsMargins()
            QWidget().setLayout(outer)  # (the old row goes with a throwaway widget)
            outer = QVBoxLayout(self)
            outer.setContentsMargins(margins)
            outer.setSpacing(2)
            outer.setSizeConstraint(QVBoxLayout.SizeConstraint.SetNoConstraint)
        line_h = max(c.sizeHint().height() for c in chips)
        for start in range(0, len(chips), per_line):
            line = QHBoxLayout()
            line.setSpacing(2)
            for chip in chips[start:start + per_line]:
                line.addWidget(chip)
            line.addStretch(1)
            outer.addLayout(line)
        lines = -(-len(chips) // per_line)
        margins = outer.contentsMargins()
        self.setFixedHeight(margins.top() + margins.bottom() + lines * line_h + (lines - 1) * 2)
        for chip in chips:
            chip.show()
        if lines > 1:
            log.info("pick: %d picks in %d lines to fit %d px", len(chips), lines, self.width())
        self.updateGeometry()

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
                 only: str | None = None, blooms: list[tuple[str, str]] | None = None, hotkey: str | None = None,
                 sound_blooms: list[tuple[str, str]] | None = None, on_media=None):
        """sound_blooms: (id, name) of the blooms a sound file's Plays In can pick (collection.bloom_choices()); the
        same picks as its strip's Plays In (settings "blooms"). on_media(what) -> MediaSource.info() or None, what one of
        "toggle", "restart", "stop", "info": a sound file's Play / Pause, Start Over and Stop right here (user
        2026-12-19: "add the play pause in the settings as well so you can play it from live or pause or stop it")."""
        super().__init__(title, parent, width=490)
        s = {**MediaSource.defaults, **settings}
        self._had_plays = "plays" in settings  # a video saves plays only to wait for Play, or to stop waiting
        # + Add's Audio File and Video File leaves pick only their own kind of file (user, 2026-11-20)
        self.only = only if only in ("sound", "video") else None
        self.what = {"sound": "a sound file", "video": "a video"}.get(self.only, "a video or sound file")
        self.switches: dict[str, Switch] = {}

        from sprigcast.app.by_bloom import FileTile, title_icon

        flat = self.only == "video" or (self.only is None and not is_sound_file(str(s.get("path", "") or "")))
        if not flat:  # (the flat leaf shape has its tile in its title bar and no ×: Cancel closes)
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
        self.file_section = where  # (a sound file's one settings window, SoundPop, takes its sections)
        self.playlist_box = None
        self.playlist_most = 3  # rows shown before it scrolls
        self.playlist_fills = False  # True: the list takes the room its page has
        if self.only == "sound" or (self.only is None and is_sound_file(str(s.get("path", "") or ""))):
            self._add_playlist(s)
        self.on_media = on_media
        self.on_info = None  # a sound's settings window shows where it's got itself (sound_pop.py)
        self.now = None
        self.now_section = None
        if on_media is not None and (self.only == "sound" or (self.only is None
                                                             and is_sound_file(str(s.get("path", "") or "")))):
            self._add_now_playing()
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
        # (Maple, Mac build 21: see-through reward clips all played when the garden opened) a video can wait for
        # Play, its key or a Chat Bot action: plays "hand", as a sound file says it
        shown_now = "hand" if waits_for_play(s) else bool(s["restart_on_show"])
        self.shown = Choice(((True, "Restart"), (False, "Resume"), ("hand", "Wait For Play")), shown_now, pill=True)
        self.ends = Choice(((False, "Last picture"), (True, "Nothing")), bool(s["clear_on_end"]), pill=True)
        speed = clamp_speed(s.get("speed", 1.0))
        speeds = SPEEDS if any(abs(v - speed) < 1e-6 for v, _ in SPEEDS) else (*SPEEDS, (speed, f"{speed:g}×"))
        self.speed = Choice(speeds, next((v for v, _ in speeds if abs(v - speed) < 1e-6), 1.0), pill=True)
        self.hw = self._switch("hw_decode", bool(s.get("hw_decode", False)))
        self.hw.setToolTip(tr("Decode on the graphics card: lighter on the CPU for big videos"))
        self.plays = Choice(PLAYS, plays_mode(s), pill=True)
        # (user 2026-12-19 "auto play on specific blooms", Starting Soon music played by hand) Plays In, as on its
        # strip: quiet in other blooms, and With Its Bloom starts and stops with these, placed in them or not
        self.sound_blooms = list(sound_blooms or ())
        picked = s.get("blooms")
        known = {i for i, _n in self.sound_blooms}
        self.picked_blooms = [str(b) for b in picked if str(b) in known] if isinstance(picked, (list, tuple)) else []
        self.plays_on = QPushButton()
        self.plays_on.setStyleSheet(theme.SMALL_PILL_STYLE + theme.menu_arrow_style())
        self.plays_on.setCursor(Qt.CursorShape.PointingHandCursor)
        self.plays_on.setAutoDefault(False)
        from sprigcast.app.rewards_window import _stay_menu

        self.plays_on_menu = _stay_menu(self)
        self.plays_on_menu.aboutToShow.connect(self._fill_plays_on)
        self.plays_on.setMenu(self.plays_on_menu)
        self._show_plays_on()
        self.plays_note = QLabel()
        self.plays_note.setWordWrap(True)
        self.plays_note.setStyleSheet(f"color: {theme.MUTED}; background: transparent;")
        self.plays_note.setText(tr(PLAYS_NOTES[plays_mode(s)]))
        for value in dict(PLAYS):
            self.plays.chip(value).clicked.connect(lambda _=False, v=value: self.plays_note.setText(tr(PLAYS_NOTES[v])))
            self.plays.chip(value).clicked.connect(self._fit_to_file)
        # (user 2026-12-19 "fade in and out should be numerical value and should be separate") two number boxes on
        # one line, Fade In and Fade Out, each typed or stepped in tenths of a second (0 = none)
        new = not ({"fade_s", "fade_in_s", "fade_out_s"} & set(settings)) and not s.get("path")
        self.fade_in = self._fade_box(NEW_FADE_S if new else fade_seconds(s, "in"), "Fade In")
        self.fade_out = self._fade_box(NEW_FADE_S if new else fade_seconds(s, "out"), "Fade Out")
        # (user 2026-12-20 "add slider with the input box") each box has a slider beside it, the two kept as one;
        # Fade In and Fade Out a line each so their sliders line up with Crossfade's
        fade_box = QWidget()
        fade_box.setStyleSheet("background: transparent;")
        fade_lines = QVBoxLayout(fade_box)
        fade_lines.setContentsMargins(0, 0, 0, 0)
        fade_lines.setSpacing(10)
        fade_box.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)  # the whole row
        fade_lines.addLayout(self._slider_line("Fade In", self.fade_in))
        fade_lines.addLayout(self._slider_line("Fade Out", self.fade_out))
        self.key = None
        if hotkey is not None:  # the Play / Pause key, right here (the Hotkeys page has the same one)
            from PySide6.QtGui import QKeySequence

            from sprigcast.app.audio_page import KeyBox

            self.key = KeyBox(QKeySequence(hotkey))
            self.key.setFixedWidth(150)
            from sprigcast.app.card import FIELD_STYLE

            self.key.setStyleSheet(FIELD_STYLE)
            self.key.setMinimumHeight(34)
            self.key.setToolTip(tr("Click, press a key, then Enter. The same key is on the Hotkeys page."))
        self.rows: dict[str, tuple[QLabel, QWidget]] = {}
        self.row_boxes: dict[str, QWidget] = {}
        # (mockup 48) the switches first, name left and switch right; each set of choices under its name
        rows = (("plays", "Plays", self.plays), ("plays_note", "", self.plays_note), ("plays_on", "Plays In", self.plays_on),
                ("loop", "Loop", self.loop),
                ("fade", "", fade_box), *((("key", "Play / Pause Key", self.key),) if self.key else ()),
                ("play_on_start", "Play at launch", self.on_start),
                                  ("hw_decode", "Use graphics card", self.hw),
                                  ("shown", "When shown", self.shown), ("ends", "When it ends", self.ends),
                ("speed", "Speed", self.speed))
        for key, text, widget in rows:
            # One row widget each, so hiding a row leaves no gap.
            holder = QWidget()
            holder.setStyleSheet("background: transparent;")
            switch = isinstance(widget, Switch) or key in ("fade", "key", "plays_on")  # name left, the control right
            line = QHBoxLayout(holder) if switch else QVBoxLayout(holder)
            line.setContentsMargins(0, 0, 0, 0)
            line.setSpacing(14 if switch else 6)
            label = _name(tt(text)) if switch else field_label(text)
            line.addWidget(label, 1 if switch else 0)
            label.setVisible(bool(text))
            line.addWidget(widget)
            box.addWidget(holder)
            self.rows[key] = (label, widget)
            self.row_boxes[key] = holder
            if key == "loop" and self.playlist_box is not None:
                box.addWidget(self.shuffle_row)
                box.addWidget(self.crossfade_row)
        self.body.addWidget(play)
        self.play_section = play
        if self.playlist_box is not None:
            # A playlist keeps its own loop (loop_list): the file itself never loops, the list does.
            if self.loop_list is not None:
                self.loop.setChecked(self.loop_list)
            self._fit_playlist()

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
        self.mute.setStyleSheet(theme.pearl_mute_disc(30))  # (user 2026-12-04) every mute: the pearl, green or red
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
        self.leaf_flat = flat
        if self.leaf_flat:  # (0.8 flat, Petal set 11) a video leaf in the one leaf shape (a sound file keeps SoundPop's)
            self._flat_leaf(sound, volume_row)

        self.yes = self.add_buttons(tr(primary))
        if self.leaf_flat:
            self.foot_edge(16)
        self.loop.toggled.connect(self._fit_to_file)
        self.path.textChanged.connect(self._fit_to_file)
        self._fit_to_file()

    def _flat_leaf(self, sound: QFrame, volume_row: QHBoxLayout) -> None:
        """File, Loop, When Shown and Volume as the everyday rows; everything else (another file in some blooms,
        the rest of Playback, Monitor) folded under More, nothing removed."""
        import os

        from sprigcast.app.leaf_shell import LeafShell, leaf_name

        shell = LeafShell(self, "media")
        self.heading.setText(tt("Video"))
        # File: its name and Change (the tile's picture is the well's job)
        line = QHBoxLayout()
        line.setSpacing(8)
        name = QLabel()
        name.setStyleSheet(f"color: {theme.LABEL}; font-weight: 600; background: transparent;")
        change = QPushButton(tt("Change"))
        change.setStyleSheet(theme.SMALL_PILL_STYLE)
        change.setCursor(Qt.CursorShape.PointingHandCursor)
        change.setAutoDefault(False)
        change.clicked.connect(self._pick_file)

        def show_name(value: str) -> None:
            words = os.path.basename(value) if value else tr("No video yet")
            name.setText(name.fontMetrics().elidedText(words, Qt.TextElideMode.ElideMiddle, 220))
            name.setToolTip(value)

        self.path.textChanged.connect(show_name)
        show_name(self.path.text())
        line.addWidget(name)
        line.addWidget(change)
        self.file_section.hide()
        shell.row(tt("File"), line)
        for key, words in (("loop", "Loop"), ("shown", "When shown")):
            _label, widget = self.rows[key]
            self.row_boxes[key].hide()
            self.row_boxes[key] = shell.row(tt(words), widget)
        level = QWidget()
        moved = QHBoxLayout(level)
        moved.setContentsMargins(0, 0, 0, 0)
        moved.setSpacing(10)
        for part, grow in ((self.mute, 0), (self.volume, 1), (self.volume_note, 0)):
            moved.addWidget(part, grow)
        level.setMinimumWidth(240)
        shell.row(tt("Volume"), level)
        more = shell.more_layout()
        for frame in (self.by_bloom, self.play_section, sound):
            if frame is None:
                continue
            self.body.removeWidget(frame)
            frame.setStyleSheet(f"#{frame.objectName()} {{ background: transparent; border: none; }}"
                                if frame.objectName() else "background: transparent;")
            if frame.layout() is not None:
                frame.layout().setContentsMargins(0, 0, 0, 0)
            more.addWidget(frame)
        shell.name(leaf_name() or tt("Video"))
        shell.finish(["Another Video in Some Blooms", "Plays", "When It Ends", "Speed", "Fades", "Monitor"])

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
        self.mute.setIcon(self._icons.icon("volume-off", theme.MUTE_OFF_INK, 16) if muted
                          else self._icons.icon("volume-on", theme.MUTE_ON_INK, 16))
        self.volume_note.setText((tr("Muted") if self.mute.isChecked() else (tr("{value} dB", value=format(value, '+d')) if value else tr("0 dB"))))

    def _fit_to_file(self) -> None:
        """A sound file has no picture: no When it ends, but Play at launch. A loop never ends."""
        path = self.path.text().strip()
        sound = is_sound_file(path) if path else self.only == "sound"
        leaf = self.only == "sound"  # an Audio File leaf plays while its bloom is on air: When shown, not at launch
        # A sound file: when it plays is one choice, with a fade and its key (user 2026-12-16); a video keeps its own
        with_bloom = sound and str(self.plays.value()) == "bloom"
        # (user 2026-12-19, OBS's "Restart playback when source becomes active") a sound file that plays with its
        # blooms starts over or carries on when one comes back on air
        for key, shown in (("play_on_start", False), ("ends", not sound), ("shown", not sound or with_bloom),
                           ("hw_decode", not sound), ("plays", sound), ("plays_note", sound), ("fade", sound),
                           ("key", sound), ("plays_on", sound and bool(self.sound_blooms))):
            if key in self.row_boxes:
                self.row_boxes[key].setVisible(shown)
        if "shown" in self.rows:
            self.rows["shown"][0].setText(tt("Back On Air") if sound else tt("When shown"))
        self.shown.chip("hand").setVisible(not sound)  # a sound file says it under Plays
        if sound and self.shown.value() == "hand":
            self.shown.set_value(True)
        del leaf
        self.ends.setEnabled(not self.loop.isChecked())
        self.rows["ends"][0].setEnabled(not self.loop.isChecked())

    # Now Playing: Play / Pause, Start Over, Stop and where it's got, as its strip has them --------------------------

    def _add_now_playing(self) -> None:
        from PySide6.QtCore import QSize, QTimer

        from sprigcast.app import icons

        now, box = _section(tt("Now Playing"))
        line = QHBoxLayout()
        line.setSpacing(10)
        self.media_buttons: dict[str, QPushButton] = {}
        for what, icon, tip in (("previous", "pack:previous", "Previous"), ("toggle", "pack:play", "Play"),
                                ("next", "pack:next", "Next"), ("restart", "pack:replay", "Start Over"),
                                ("stop", "pack:stop", "Stop")):
            button = QPushButton()
            button.setFixedSize(34, 34)
            button.setIconSize(QSize(16, 16))
            button.setIcon(icons.icon(icon, theme.ACCENT if what == "toggle" else theme.MUTE_ON_INK, 16))
            button.setStyleSheet(theme.pearl_mute_disc(34))  # the strip's pearls
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setAutoDefault(False)
            button.setToolTip(tr(tip))
            button.setAccessibleName(tr(tip))
            button.clicked.connect(lambda _=False, w=what: self._media(w))
            line.addWidget(button)
            self.media_buttons[what] = button
        self.now = QLabel()
        self.now.setMinimumWidth(0)
        self.now.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)  # never wider than the card
        self.now.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 600; background: transparent;")
        line.addWidget(self.now, 1)
        box.addLayout(line)
        self.body.addWidget(now)
        self.now_section = now
        self._play_icon = None
        self._media("info")
        self._media_timer = QTimer(self)  # where it's got, twice a second while the settings are open
        self._media_timer.setInterval(500)
        self._media_timer.timeout.connect(self._media_tick)
        self._media_timer.start()
        # (Dew, build 22) a sound file's parts live in its sound settings window, not in this pop-up: when that window
        # closes they're gone, and the timer kept asking twice a second ("QPushButton already deleted")
        now.destroyed.connect(self._media_timer.stop)

    def follow_in(self, card: QWidget) -> None:
        """The buttons live in `card` now: where it's got is asked for while that shows, and never after it's gone."""
        self.now_section.setParent(self)
        self.now_section = card
        card.destroyed.connect(self._media_timer.stop)

    def _media_tick(self) -> None:
        from shiboken6 import isValid

        if not isValid(self.now_section):
            self._media_timer.stop()
            return
        if self.now_section.isVisible():  # nothing to show while its window is hidden
            self._media("info")

    def _media(self, what: str) -> None:
        try:
            info = self.on_media(what) if self.on_media is not None else None
        except Exception:  # noqa: BLE001 (gone from the garden while open: nothing to play)
            info = None
        self.show_media(info)

    def show_media(self, info: dict | None) -> None:
        """The buttons and words for what info() said: None, not loaded (not saved yet, or no file)."""
        from shiboken6 import isValid

        if self.on_info is not None:
            self.on_info(info)
        if self.now is None or not isValid(self.now):
            return
        from sprigcast.app import icons
        from sprigcast.app.sound_strips import PAUSE_INK, _clock

        state = (info or {}).get("state")
        playing = state == "playing" and not (info or {}).get("fading_out")
        icon = ("pack:pause", PAUSE_INK) if playing else ("pack:play", theme.ACCENT)
        toggle = self.media_buttons["toggle"]
        if self._play_icon != icon:
            self._play_icon = icon
            toggle.setIcon(icons.icon(icon[0], icon[1], 16))
        toggle.setToolTip(tr("Pause") if playing else tr("Play"))
        toggle.setAccessibleName(toggle.toolTip())
        for button in self.media_buttons.values():
            button.setEnabled(info is not None)
        self.media_buttons["stop"].setEnabled(info is not None and state != "stopped")
        # a playlist's: shown only with two files or more (a count, not the whole list, twice a second)
        several = self.playlist_box is not None and self.playlist_list.count() >= 2
        for what in ("previous", "next"):
            self.media_buttons[what].setVisible(several)
        if info is None:
            words = tr("Save first, then play it from here.")
        else:
            position, duration = float(info.get("position") or 0.0), float(info.get("duration") or 0.0)
            where = tr("{at} of {total}", at=_clock(position), total=_clock(duration)) if duration else _clock(position)
            words = {"playing": tr("Playing · {where}", where=where), "paused": tr("Paused · {where}", where=where),
                     "ended": tr("Ended")}.get(str(state), tr("Stopped"))
            if info.get("track"):  # a playlist's file now: "Song (2 of 5)"
                track = _Metrics(self.now.font()).elidedText(str(info["track"]), Qt.TextElideMode.ElideMiddle, 230)
                words = f"{track}\n{words}"
        if self.now.text() != words:
            self.now.setText(words)

    # Playlist: several sound files in turn (user 2026-12-19, OBS's VLC-style playlist) -----------------------------

    def _add_playlist(self, s: dict[str, Any]) -> None:
        from PySide6.QtWidgets import QAbstractItemView, QListWidget

        from sprigcast import playlist

        box_frame, box = _section(tt("Playlist"))
        note = self.playlist_note = QLabel()
        note.setWordWrap(True)
        note.setStyleSheet(f"color: {theme.MUTED}; background: transparent;")
        box.addWidget(note)
        self.playlist_list = QListWidget()
        self.playlist_list.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.playlist_list.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        # Long names give way (cut in the middle) rather than widen the card past the window.
        self.playlist_list.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self.playlist_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.playlist_list.setMinimumWidth(0)
        self.playlist_list.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        # (Mike export 2026-12-19-2305: 4-5.6 s opening a big folder's list on his E2) every row the same height, so
        # Qt doesn't measure each one, and the rows go in with drawing held
        self.playlist_list.setUniformItemSizes(True)
        self._now_path = None  # the row drawn as playing (bold, green, ▶)
        self.playlist_list.setStyleSheet(
            f"QListWidget {{ background: {theme.FIELD}; border: 1px solid {theme.FIELD_EDGE}; border-radius: 10px;"
            f" padding: 4px; color: {theme.TEXT_BRIGHT}; }} QListWidget::item {{ padding: 5px 6px; }}"
            f" QListWidget::item:selected {{ background: {theme.FIELD_EDGE}; border-radius: 6px; }}"
            + theme.SCROLL_BARS)  # the app's thin bar once a long list scrolls
        # (user 2026-12-19 "play from a folder as well along with adding tracks") a list from a folder plays the
        # folder's sound files as they are now, A-Z: shown here, not dragged or picked one by one
        self.playlist_folder = playlist.folder(s)
        files = playlist.tracks(s) or ([str(s.get("path"))] if s.get("path") and not self.playlist_folder else [])
        self._playlist_rows(files)
        box.addWidget(self.playlist_list)
        tools = QHBoxLayout()
        tools.setSpacing(8)
        self.playlist_add = QPushButton(tt("+ Add Files"))
        self.playlist_add_folder = QPushButton(tt("+ Add Folder"))
        self.playlist_add_folder.setToolTip(tr("Play every sound file in a folder. Files you put in it later join "
                                               "on their own."))
        self.playlist_remove = QPushButton(tt("Remove"))
        # (V1) an add row's dashed pill, and Remove red as everywhere
        for add in (self.playlist_add, self.playlist_add_folder):
            add.setStyleSheet(
                f"QPushButton {{ background: transparent; color: {theme.TEXT_BRIGHT};"
                f" border: 1.5px dashed {theme.ACCENT}; border-radius: 15px; padding: 5px 16px; min-height: 20px;"
                f" font-weight: 700; }} QPushButton:hover {{ background: {theme.FIELD}; }}")
        self.playlist_remove.setStyleSheet(theme.REMOVE_PILL)
        for button in (self.playlist_add, self.playlist_add_folder, self.playlist_remove):
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setAutoDefault(False)
            tools.addWidget(button)
        tools.addStretch(1)
        box.addLayout(tools)
        # Shuffle as a switch row of its own, name left and switch right, under Loop the List in Playback (how the
        # list plays sits with how it plays; the Playlist card stays short enough for a 768-high screen)
        self.shuffle_row = QWidget()
        self.shuffle_row.setStyleSheet("background: transparent;")
        shuffle_row = QHBoxLayout(self.shuffle_row)
        shuffle_row.setContentsMargins(0, 0, 0, 0)
        shuffle_row.setSpacing(14)
        self.shuffle = self._switch("shuffle", bool(s.get("shuffle")))
        self.shuffle_name = _name(tt("Shuffle"))
        shuffle_row.addWidget(self.shuffle_name, 1)
        shuffle_row.addWidget(self.shuffle)
        # (user 2026-12-20 via Maple) Crossfade: the next track fades in over the last seconds of this one
        self.crossfade_row = QWidget()
        self.crossfade_row.setStyleSheet("background: transparent;")
        crossfade_row = QHBoxLayout(self.crossfade_row)
        crossfade_row.setContentsMargins(0, 0, 0, 0)
        crossfade_row.setSpacing(14)
        self.crossfade = self._fade_box(playlist.crossfade_seconds(s), "Crossfade", playlist.CROSSFADE_MAX_S)
        self.crossfade.setToolTip(tr("Seconds the next track fades in over the end of this one. 0 for none."))
        self._slider_line("Crossfade", self.crossfade, crossfade_row)
        self.playlist_add.clicked.connect(self._add_files)
        self.playlist_add_folder.clicked.connect(self._add_folder)
        self.playlist_remove.clicked.connect(self._remove_files)
        self.playlist_list.model().rowsMoved.connect(self._fit_playlist)
        self.playlist_box = box_frame
        self.body.addWidget(box_frame)
        self.loop_list = bool(s.get("loop_list", True)) if playlist.is_playlist(s) else None
        self._fit_playlist()

    def _playlist_row(self, path: str) -> None:
        self._playlist_rows([path])

    def _playlist_rows(self, paths) -> None:
        """Rows for these files at the end of the list, with drawing held while they go in (a folder of thousands)."""
        import os

        from PySide6.QtWidgets import QListWidgetItem

        listing = self.playlist_list
        listing.setUpdatesEnabled(False)
        try:
            for path in paths:
                item = QListWidgetItem(os.path.basename(path))
                item.setData(Qt.ItemDataRole.UserRole, path)
                item.setToolTip(path)
                listing.addItem(item)
        finally:
            listing.setUpdatesEnabled(True)

    def _playlist(self) -> list[str]:
        out, seen = [], set()
        for row in range(self.playlist_list.count()):
            path = str(self.playlist_list.item(row).data(Qt.ItemDataRole.UserRole) or "")
            if path and path not in seen:
                seen.add(path)
                out.append(path)
        return out

    def _add_files(self) -> None:
        from sprigcast.app.open_folder import pick_start

        start = pick_start(self.path.text(), "sound")
        paths, _ = QFileDialog.getOpenFileNames(self, tr("Add sound files"), start, file_filter("sound"))
        if not paths:
            return
        if self.playlist_folder:  # files added to a folder's list: it becomes a list of its own, folder's files first
            self.playlist_folder = ""
        have = set(self._playlist())
        if not have and self.path.text().strip():
            self._playlist_row(self.path.text().strip())  # the file it had comes first
            have.add(self.path.text().strip())
        for path in paths:
            if path not in have:
                self._playlist_row(path)
                have.add(path)
        self._fit_playlist()

    def _add_folder(self) -> None:
        """Play every sound file in a folder, A-Z (the list it had makes way for the folder's)."""
        from pathlib import Path

        from sprigcast import playlist
        from sprigcast.app.open_folder import pick_start

        start = pick_start(self.path.text(), "sound")
        picked = QFileDialog.getExistingDirectory(self, tr("Play from a folder"), start)
        if not picked:
            return
        picked = str(Path(picked))
        self.playlist_folder = picked
        files = playlist.folder_files(picked, fresh=True)
        self.playlist_list.clear()
        self._now_path = None
        self._playlist_rows(files)
        if files and self.path.text().strip() not in files:
            self.path.setText(files[0])
        self._fit_playlist()

    def _remove_files(self) -> None:
        if self.playlist_folder:  # a folder's list: Remove Folder takes the folder away (its files stay on disk)
            self.playlist_folder = ""
            self.playlist_list.clear()
            self._now_path = None
            self._fit_playlist()
            return
        for item in self.playlist_list.selectedItems():
            self.playlist_list.takeItem(self.playlist_list.row(item))
        files = self._playlist()
        if files and self.path.text().strip() not in files:
            self.path.setText(files[0])
        self._fit_playlist()

    def _fit_playlist(self, *_args) -> None:
        """The list as tall as its files (up to playlist_most rows, then it scrolls), Shuffle only with two or more."""
        from pathlib import Path

        from PySide6.QtWidgets import QAbstractItemView

        count = self.playlist_list.count()
        row = self.playlist_list.sizeHintForRow(0) if count else 28
        if self.playlist_fills:
            self.playlist_list.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Expanding)
            self.playlist_list.setMinimumHeight(max(row, 24) + 12)
            self.playlist_list.setMaximumHeight(16777215)
        else:
            self.playlist_list.setFixedHeight(min(self.playlist_most, max(1, count)) * max(row, 24) + 12)
        self.playlist_list.setVisible(count > 0)
        several = count >= 2
        self.shuffle_row.setVisible(several)
        self.crossfade_row.setVisible(several)
        from_folder = bool(self.playlist_folder)
        self.playlist_remove.setEnabled(count > 0 or from_folder)
        self.playlist_remove.setText(tt("Remove Folder") if from_folder else tt("Remove"))
        self.playlist_list.setDragDropMode(QAbstractItemView.DragDropMode.NoDragDrop if from_folder
                                           else QAbstractItemView.DragDropMode.InternalMove)
        self.playlist_list.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection if from_folder
                                            else QAbstractItemView.SelectionMode.ExtendedSelection)
        if from_folder:
            folder_name = Path(self.playlist_folder).name or self.playlist_folder
            self.playlist_note.setText(
                tr("Plays every sound file in {folder} ({count}), A-Z. Files you put in it later join on their own.")
                .format(folder=folder_name, count=tr("1 file") if count == 1 else tr("{n} files").format(n=count)))
            self.playlist_note.setToolTip(self.playlist_folder)
        else:
            self.playlist_note.setText(tr("Add more files, or a folder, to play them in turn. Drag to change the "
                                          "order."))
            self.playlist_note.setToolTip("")
        self._mark_playing(self.path.text().strip() if several else None)
        if "loop" in getattr(self, "rows", {}):
            self.rows["loop"][0].setText(tt("Loop the List") if several else tt("Loop"))

    def _mark_playing(self, playing: str | None) -> None:
        """The file playing now: bold and green, with a play mark. Only the row that was marked and the row that is
        now change (Mike export 2026-12-19-2305: every row of a big folder was redone each time)."""
        import os

        from PySide6.QtGui import QColor

        listing = self.playlist_list
        for i in range(listing.count()):
            item = listing.item(i)
            path = item.data(Qt.ItemDataRole.UserRole)
            now = playing is not None and path == playing
            was = item.text().startswith("\u25B6")
            if now == was:
                continue
            font = item.font()
            font.setBold(now)
            item.setFont(font)
            name = os.path.basename(str(path))
            item.setText(f"\u25B6  {name}" if now else name)
            item.setForeground(QColor(theme.ACCENT) if now else QColor(theme.TEXT_BRIGHT))
        self._now_path = playing

    def _playlist_values(self) -> dict[str, Any]:
        if self.playlist_box is None:
            return {}
        files = self._playlist()
        folder = self.playlist_folder
        if len(files) < 2 and not folder:
            return {"playlist": [], "playlist_folder": "", "loop_list": True}
        path = self.path.text().strip()
        if len(files) < 2:  # a folder with one file or none yet: kept, the file plays (and loops) as it is
            return {"playlist": [], "playlist_folder": folder, "loop_list": True,
                    **({"path": files[0]} if files else {})}
        return {"playlist": [] if folder else files, "playlist_folder": folder, "shuffle": self.shuffle.isChecked(), "loop_list": self.loop.isChecked(),
                "crossfade_s": round(self.crossfade.value(), 1),
                "loop": False, "path": path if path in files else files[0]}

    def _show_plays_on(self) -> None:
        """The Plays In pill's words: Every Bloom, the bloom ticked, or how many."""
        names = dict(self.sound_blooms)
        picked = [names[b] for b in self.picked_blooms if b in names]
        words = (tt("Every Bloom") if not picked else picked[0] if len(picked) == 1
                 else tr("{count} Blooms", count=len(picked)))
        self.plays_on.setText(_Metrics(self.plays_on.font()).elidedText(words, Qt.TextElideMode.ElideRight, 220))
        self.plays_on.setToolTip(", ".join(picked) if picked else tr("Heard in every bloom"))

    def _fill_plays_on(self) -> None:
        """The garden's blooms with ticks; a click ticks or unticks and the menu stays open."""
        menu = self.plays_on_menu
        menu.clear()
        placed = menu.addAction(tt("Every Bloom"))
        placed.setCheckable(True)
        placed.setChecked(not self.picked_blooms)
        placed.setToolTip(tr("Heard in every bloom"))
        menu.addSeparator()
        actions = {}
        for bloom_id, name in self.sound_blooms:
            action = menu.addAction(name.replace("&", "&&"))
            action.setCheckable(True)
            action.setChecked(bloom_id in self.picked_blooms)
            actions[bloom_id] = action

        def save() -> None:
            self.picked_blooms = [b for b, a in actions.items() if a.isChecked()]
            placed.setChecked(not self.picked_blooms)
            self._show_plays_on()

        def clear() -> None:
            for action in actions.values():
                action.setChecked(False)
            save()

        for action in actions.values():
            action.toggled.connect(save)
        placed.triggered.connect(clear)

    SLIDER_NAME_W = 92  # Crossfade, Fade In, Fade Out: one name width, so their sliders line up

    def _slider_line(self, name: str, box, line=None):
        """Name, slider, box on one line (`line`, or a new one)."""
        if line is None:
            line = QHBoxLayout()
            line.setContentsMargins(0, 0, 0, 0)
            line.setSpacing(14)
        label = _name(tt(name))
        label.setMinimumWidth(self.SLIDER_NAME_W)
        line.addWidget(label)
        line.addWidget(self._slider_for(box), 1)
        line.addWidget(box)
        from sprigcast.app.card import unit_after

        line.addSpacing(-8)
        line.addWidget(unit_after("s"))  # (Petal B5 21) seconds beside the box, not in it
        return line

    def _slider_for(self, box):
        """A slider beside a seconds box, in tenths: dragging it sets the box, typing in the box moves it."""
        from PySide6.QtWidgets import QSlider

        slider = QSlider(Qt.Orientation.Horizontal)
        slider.setRange(0, round(box.maximum() * 10))
        slider.setValue(round(box.value() * 10))
        slider.setPageStep(10)
        slider.setMinimumWidth(60)
        slider.setAccessibleName(box.accessibleName())
        slider.setToolTip(box.toolTip())
        slider.setCursor(Qt.CursorShape.PointingHandCursor)
        slider.valueChanged.connect(lambda v: box.setValue(v / 10) if round(box.value() * 10) != v else None)
        box.valueChanged.connect(lambda v: slider.setValue(round(v * 10)) if slider.value() != round(v * 10) else None)
        box.slider = slider
        return slider

    def _fade_box(self, seconds: float, name: str, most: float = FADE_MAX_S):
        """A fade's number box: 0 to FADE_MAX_S seconds in tenths, typed or stepped with the wheel/arrow keys, the
        number off the box's edge, as wide as its longest value ("10.0 s")."""
        from PySide6.QtWidgets import QAbstractSpinBox, QDoubleSpinBox

        box = QDoubleSpinBox()
        box.setObjectName("fadeBox")
        box.setRange(0.0, most)
        box.setDecimals(1)
        box.setSingleStep(0.1)
        box.setValue(round(seconds, 1))
        box.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
        box.setAccessibleName(tt(name))
        box.setToolTip(tr("Seconds, 0 for none. Type a number or scroll on it."))
        box.setStyleSheet(
            f"QDoubleSpinBox#fadeBox {{ background: {theme.FIELD}; border: 1px solid {theme.FIELD_EDGE};"
            f" border-radius: 10px; padding: 4px 0px; color: {theme.TEXT_BRIGHT}; font-weight: 700; }}"
            f"QDoubleSpinBox#fadeBox:focus {{ border-color: {theme.ACCENT}; }}"
            "QDoubleSpinBox#fadeBox::up-button, QDoubleSpinBox#fadeBox::down-button { subcontrol-origin: margin;"
            " width: 0px; height: 0px; border: none; }")  # (as Delay's: no arrows, the number keeps the room)
        box.lineEdit().setTextMargins(10, 0, 10, 0)
        box.lineEdit().setStyleSheet("background: transparent; border: none; padding: 0;")
        from PySide6.QtGui import QFont

        bold = QFont(box.font())
        bold.setWeight(QFont.Weight.Bold)
        box.setFixedWidth(_Metrics(bold).horizontalAdvance(tr("10.0 s")) + 2 * 10 + 6)
        box.setMinimumHeight(30)
        box.setCursor(Qt.CursorShape.IBeamCursor)
        return box

    def key_combo(self) -> str | None:
        """The Play / Pause key as hotkeys write it ("" for none), or None when the card has no key box."""
        if self.key is None:
            return None
        from PySide6.QtGui import QKeySequence

        return self.key.keySequence().toString(QKeySequence.SequenceFormat.PortableText)

    def _pick_file(self) -> None:
        from sprigcast.app.open_folder import pick_start

        start = pick_start(self.path.text(), self.only or "video")
        path, _ = QFileDialog.getOpenFileName(self, tr("Choose {what}", what=self.what), start, file_filter(self.only))
        if path:
            self.path.setText(path)
            self.path.setCursorPosition(0)

    def values(self) -> dict[str, Any]:
        path = self.path.text().strip()
        sound = is_sound_file(path) if path else self.only == "sound"
        if sound:  # plays, not play_on_start (kept in step for older builds reading the same garden)
            plays = str(self.plays.value())
            return {**self._values(), "plays": plays, "play_on_start": plays == "open",
                    "fade_in_s": self.fade_in.value(), "fade_out_s": self.fade_out.value(),
                    # the longer one as fade_s too, for an older build reading the same garden
                    "fade_s": max(self.fade_in.value(), self.fade_out.value()), **self._blooms_value(), **self._playlist_values()}
        shown = self.shown.value()
        values = {**self._values(), "restart_on_show": shown is not False}
        if shown == "hand" or self._had_plays:
            values["plays"] = "hand" if shown == "hand" else "bloom"
        return values

    def _blooms_value(self) -> dict[str, Any]:
        """Plays In as its strip saves it: the ids in list order; every bloom (or none ticked) saves none."""
        if not self.sound_blooms:
            return {}  # no garden given: its picks stay as they are
        order = [i for i, _n in self.sound_blooms]
        picked = [b for b in order if b in self.picked_blooms]
        return {"blooms": picked if picked and len(picked) < len(order) else []}

    def _values(self) -> dict[str, Any]:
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
