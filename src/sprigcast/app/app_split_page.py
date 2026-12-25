"""Tools → Sound → App Split (0.6, user 2026-12-06): your sound split into channels the way Wave Link does it, with no
virtual driver.

One row per channel (Music, SFX, TTS, Voice) in a flat table: where it goes (Stream, Both or Me), its stream volume and
its own headphone volume, and the apps and devices in it. + puts an app open now (it leaves any other channel) or a
device in that channel. Every change applies at once. The data side is sprigcast/audio/split.py (Root); nothing here
runs on a timer."""

from __future__ import annotations

import logging
import re
from typing import Callable

from PySide6.QtCore import QSettings, QSize, Qt
from PySide6.QtGui import QFont, QFontMetrics
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from sprigcast.app import icons, theme
from sprigcast.audio import split
from sprigcast.audio.mixer import MONITOR_DB_RANGE
from sprigcast.core.lang import tr, tt
from sprigcast.sources.app_audio import plain_app

log = logging.getLogger(__name__)

PILL_PAD = 6
# (0.8 flat, Petal pc-08 set 16) one row per channel in a flat table: its name, the apps in it, where it goes, then
# its two levels as a slider with the number in a box and the unit outside. The columns, left to right:
NAME_W = 80  # Channel: the dot and the name ("Music", "Voice")
APPS_LEAST = 150  # Apps: the + and what's in it, the column that takes the room left
APPS_WANT = 200  # room the apps get before the levels grow past their least (a name whole on its chip)
LEVEL_LEAST, LEVEL_MOST = 150, 196  # Stream and Me: slider, box and "dB"
LINK_W = 26  # the link between the two sliders
LOW_W = 76  # Low Delay: only when a channel has a mic or instrument in it
ROW_GAP = 10  # between the columns
ROW_EDGE = 14  # left and right of the columns, inside the bar and the lines (as All Sounds)
DB_BOX_W = 52  # the level's number box: "-60" or "Off" in bold
MEMBER_H = 30
WHERE = (("stream", "Stream"), ("both", "Both"), ("me", "Me"))
WHERE_TIPS = {"stream": "On the stream and recordings, not your headphones",
              "both": "On the stream and in your headphones",
              "me": "Only your headphones: never on the stream"}
STREAM_DB = (-60, 12)
LINKED = "audio_split/linked/"  # + channel name: its Stream and Me sliders move together


def _db_text(value: float) -> str:
    if value <= MONITOR_DB_RANGE[0]:
        return tr("Off")
    return tr("{value} dB", value=format(round(value), "+d")) if round(value) else tr("0 dB")


def app_name(app: str) -> str:
    """An app as a person knows it: "Spotify", not "spotify.exe"."""
    name = app[:-4] if app.lower().endswith(".exe") else app
    return name[:1].upper() + name[1:] if name.islower() else name  # "spotify" (as matched) shows as "Spotify"


# What Windows puts before the device's own name: "Microphone (fifine Microphone)" reads as "fifine Microphone"
_GENERIC = re.compile(r"^\s*(microphone|microphone array|mic|headset microphone|headset|headphones|speakers?|"
                      r"line in|line|digital audio interface|stereo mix|hdmi|digital output|realtek digital output|"
                      r"input|output|analog input|capture)\s*\((?P<own>.+)\)\s*$", re.IGNORECASE)


def short_device(name: str) -> str:
    """A device's name short enough for a strip (Dew, 0.6 build 1: names were cut off): Windows' kind of
    device dropped when its own name follows in brackets; Wave Link channels and the rest as pickers show them."""
    from sprigcast.sources.audio import device_label

    match = _GENERIC.match(name or "")
    if match and not match.group("own").lower().startswith(("elgato virtual", "wave link")):
        return match.group("own").strip()
    return device_label(name)


class FitLabel(QLabel):
    """One line that fits its width: the words get smaller, down to MIN_PX, before the end is cut with "…" (the
    whole name is in the tooltip then)."""

    MIN_PX = 10
    SHRINK = False

    def __init__(self, text: str):
        super().__init__(text)
        self.full = text
        self.setMinimumWidth(10)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self._width = -1
        self._base: QFont | None = None  # its own font (as styled), before any shrinking

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if event.size().width() != self._width:
            self._width = event.size().width()
            self._fit()

    def _fit(self) -> None:
        room = max(10, self._width)
        if self._base is None:
            self._base = QFont(self.font())
        font = QFont(self._base)
        size = font.pixelSize() if font.pixelSize() > 0 else round(font.pointSizeF() * self.logicalDpiY() / 72)
        # (Dew's sweep 44) every chip at one size, a long name ending in "…": shrinking made chips side by side
        # read in different sizes
        while self.SHRINK and size > self.MIN_PX and QFontMetrics(font).horizontalAdvance(self.full) > room:
            size -= 1
            font.setPixelSize(size)
        metrics = QFontMetrics(font)
        shown = metrics.elidedText(self.full, Qt.TextElideMode.ElideRight, room)
        super().setFont(font)
        super().setText(shown)
        self.setToolTip(self.full if shown != self.full else "")


class Strip(QFrame):
    """One channel, as a row of App Split's table: its name, what's in it, where it goes, two volumes (stream,
    your headphones) with the link between them, and Low Delay for its mics."""

    def __init__(self, page: "AppSplitPage", channel: split.Channel):
        super().__init__()
        from sprigcast.app.live_stage import Switch
        from sprigcast.app.segmented import Segmented
        from sprigcast.app.sound_card import group_dot_colour

        self.owner, self.name = page, channel.name
        self.setObjectName("splitStrip")
        self.setStyleSheet(f"QFrame#splitStrip {{ background: transparent; border: none;"
                           f" border-bottom: 1px solid {theme.PANE_LINE}; }}")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(ROW_EDGE, 9, ROW_EDGE, 9)
        outer.setSpacing(8)
        row = self.row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(ROW_GAP)
        outer.addLayout(row)
        # (Poppy, 796 px: Me was cut off) a narrow page puts the two levels on a line of their own under the rest
        self.under = QHBoxLayout()
        self.under.setContentsMargins(NAME_W + ROW_GAP, 0, 0, 0)
        self.under.setSpacing(ROW_GAP)
        self.under.addStretch(1)
        outer.addLayout(self.under)
        self._stacked = False

        self.name_col = QLabel(f'<span style="color:{group_dot_colour(channel.name)}">●</span>&nbsp; {tt(channel.name)}')
        self.name_col.setObjectName("stripName")
        self.name_col.setTextFormat(Qt.TextFormat.RichText)
        self.name_col.setAccessibleName(tt(channel.name))
        self.name_col.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 800; background: transparent;")
        self.name_col.setFixedWidth(NAME_W)
        row.addWidget(self.name_col, 0, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)

        apps = QWidget()
        apps.setStyleSheet("background: transparent;")
        apps.setMinimumWidth(APPS_LEAST)
        apps.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        line = QHBoxLayout(apps)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(8)
        # (user 2026-12-15) one switch for the whole of App Split, at the top of the page: no switch per channel
        add = QPushButton()
        add.setObjectName("stripAdd")
        add.setIcon(icons.press_tile_icon("add", "green", 24))
        add.setIconSize(QSize(24, 24))
        add.setStyleSheet(theme.bare_icon_style(28))
        add.setCursor(Qt.CursorShape.PointingHandCursor)
        add.setToolTip(tr("Put an app or a device in {name}", name=channel.name))
        add.setAccessibleName(tr("Add to {name}", name=channel.name))
        add.clicked.connect(lambda: self.owner.add_menu(self, add))
        line.addWidget(add, 0, Qt.AlignmentFlag.AlignVCenter)
        members = QWidget()
        members.setStyleSheet("background: transparent;")
        members.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.members = QVBoxLayout(members)  # every app and device shown, one under the other: none hidden away
        self.members.setContentsMargins(0, 0, 0, 0)
        self.members.setSpacing(4)
        line.addWidget(members, 1)
        row.addWidget(apps, 1)

        self.where = Segmented([(key, text) for key, text in WHERE], channel.mode)
        self.where.setAccessibleName(tr("Who hears {name}", name=channel.name))
        for key, button in self.where.buttons.items():
            button.setToolTip(tr(WHERE_TIPS[key]))
        self.where.picked.connect(lambda mode: self.owner.set_mode(self.name, mode))
        row.addWidget(self.where, 0, Qt.AlignmentFlag.AlignVCenter)

        self.stream_col, self.stream, self.stream_value = self._level("Stream", STREAM_DB, page.stream_db(channel))
        row.addWidget(self.stream_col, 0, Qt.AlignmentFlag.AlignVCenter)
        # (user 2026-12-15 "a link in between the sliders") linked, both move by the same steps, each keeping its
        # own level: never pulled to the same level first
        self.link = QPushButton()
        self.link.setObjectName("splitLink")
        self.link.setCheckable(True)
        self.link.setFixedSize(LINK_W, LINK_W)
        self.link.setCursor(Qt.CursorShape.PointingHandCursor)
        self.link.setAccessibleName(tr("Link {name}'s Stream and Me sliders", name=channel.name))
        self.link.setChecked(QSettings().value(LINKED + channel.name, False, type=bool))
        self.link.toggled.connect(self._linked)
        row.addWidget(self.link, 0, Qt.AlignmentFlag.AlignVCenter)
        self.ears_col, self.ears, self.ears_value = self._level("Me", tuple(int(v) for v in MONITOR_DB_RANGE),
                                                                channel.headphone_db, off=True)
        row.addWidget(self.ears_col, 0, Qt.AlignmentFlag.AlignVCenter)
        self._anchor = None  # a linked move: (slider moved, its value then, the other's value then)
        self._last = {self.stream: self.stream.value(), self.ears: self.ears.value()}
        self._following = False
        self._link_look()
        self.stream.setToolTip(tr("How loud {name} is on the stream and recordings", name=channel.name))
        self.ears.setToolTip(tr("How loud you hear {name} in your headphones. The stream keeps its level.",
                                name=channel.name))
        self.stream.valueChanged.connect(self._stream_moved)
        self.ears.valueChanged.connect(self._ears_moved)
        # mid-drag only the sound follows; the garden is saved once, when the knob is let go (a drag saved and
        # copied the whole garden on every 1 dB step, 117 times for one pull down and back up)
        self.stream.sliderReleased.connect(self.owner.drag_done)
        self.ears.sliderReleased.connect(self.owner.drag_done)
        self.stream.sliderReleased.connect(self._let_go)
        self.ears.sliderReleased.connect(self._let_go)

        # (creator list M3) its mics and instruments heard straight from their capture while you hear them
        self.low_col = QWidget()
        self.low_col.setStyleSheet("background: transparent;")
        self.low_col.setFixedWidth(LOW_W)
        low = QHBoxLayout(self.low_col)
        low.setContentsMargins(0, 0, 0, 0)
        self.low_delay_row = QWidget()
        self.low_delay_row.setStyleSheet("background: transparent;")
        held = QHBoxLayout(self.low_delay_row)
        held.setContentsMargins(0, 0, 0, 0)
        self.low_delay = Switch()
        self.low_delay.setAccessibleName(tr("Low Delay for {name}", name=channel.name))
        self.low_delay.setToolTip(tr("Hear its mics and instruments with almost no wait in your headphones. You hear "
                                     "them before their filters. The stream is the same."))
        self.low_delay.toggled.connect(lambda on: self.owner.set_low_delay(self.name, on))
        held.addWidget(self.low_delay)
        held.addStretch(1)
        low.addWidget(self.low_delay_row)
        row.addWidget(self.low_col, 0, Qt.AlignmentFlag.AlignVCenter)
        self.fill(channel)

    def _level(self, label: str, span: tuple[int, int], value: float, off: bool = False):
        """A volume: the slider, its number in a box (typed on Enter) and "dB" outside the box. off: its least
        reads "Off" (headphones: silent)."""
        from PySide6.QtWidgets import QSpinBox

        col = QWidget()
        col.setStyleSheet("background: transparent;")
        line = QHBoxLayout(col)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(8)
        col.tag = QLabel(tr(label))  # its name, shown when the levels sit under the row (no column head above)
        col.tag.setObjectName("splitHead")
        col.tag.hide()
        line.addWidget(col.tag)
        slider = QSlider(Qt.Orientation.Horizontal)
        slider.setObjectName("splitSlider")
        slider.setRange(*span)
        slider.setPageStep(3)
        slider.setMinimumWidth(40)
        slider.setValue(round(value))
        slider.setAccessibleName(tr("{label} volume", label=tr(label)))
        line.addWidget(slider, 1)
        box = QSpinBox()
        box.setObjectName("splitDb")
        box.setRange(*span)
        box.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        box.setFixedWidth(DB_BOX_W)
        box.setKeyboardTracking(False)  # typed: applied on Enter or leaving the box
        box.setProperty("snug", True)
        if off:
            box.setSpecialValueText(tr("Off"))
        box.setAccessibleName(tr("{label} volume in dB", label=tr(label)))
        box.setValue(round(value))
        box.valueChanged.connect(slider.setValue)
        line.addWidget(box)
        unit = QLabel(tr("dB"))
        unit.setObjectName("splitUnit")
        line.addWidget(unit)
        col.setMinimumHeight(MEMBER_H)
        return col, slider, box

    @staticmethod
    def _say(box, value: int) -> None:
        box.blockSignals(True)
        box.setValue(value)
        box.blockSignals(False)

    def fill(self, channel: split.Channel) -> None:
        """What's in the channel: its apps (× takes one out) and devices, or a word when it's empty."""
        while self.members.count():
            item = self.members.takeAt(0)
            if item.widget() is not None:
                item.widget().hide()
                item.widget().deleteLater()
        self.where.set_value(channel.mode)  # an app or device that came in can change it
        self._lights(channel.mode)
        inputs = self.owner.instruments(self.name)
        self.low_delay_row.setVisible(bool(inputs))
        self.low_delay.blockSignals(True)
        self.low_delay.setChecked(bool(inputs) and all(s.settings.get("monitor_low_delay") for s in inputs))
        self.low_delay.blockSignals(False)
        moved = set(channel.moved_in)  # × on these: back where they start (a device + added: taken away)
        rows = [(app_name(a), "appsound", a) for a in channel.apps]
        rows += [(self.owner.device_name(d), "mic", f"#{sid}" if sid in moved else None)
                 for d, sid in zip(channel.devices, channel.device_ids)]
        rows += [(name, "sound", f"#{sid}" if sid in moved else None)  # browser pages, media, plugin sounds
                 for name, sid in zip(channel.others, channel.other_ids)]
        if self.owner.follows_game(channel.name):
            rows.insert(0, (tr("Game in front"), "gamepad", None))
        for text, icon, app in rows:
            self.members.addWidget(self._member(text, icon, app))
        if not rows:
            empty = QLabel(tt("No apps yet"))
            empty.setToolTip(tr("Press + to put an app or a device in {name}", name=channel.name))
            empty.setMinimumHeight(MEMBER_H)
            empty.setStyleSheet(f"color: {theme.LABEL}; font-weight: 600; background: transparent;")
            self.members.addWidget(empty)
        self.rows = len(rows)

    def _member(self, text: str, icon: str, app: str | None) -> QWidget:
        row = QWidget()
        row.setObjectName("stripMember")
        row.setFixedHeight(MEMBER_H)  # every row the same, a shrunk name too
        row.setMaximumWidth(260)
        row.setStyleSheet(f"#stripMember {{ background: {theme.FIELD}; border: 1px solid {theme.FIELD_EDGE};"
                          " border-radius: 10px; }")
        line = QHBoxLayout(row)
        line.setContentsMargins(8, 3, 4, 3)
        line.setSpacing(6)
        pic = QLabel()
        pic.setPixmap(icons.tile_icon(icon, None, 16).pixmap(QSize(16, 16)))
        pic.setStyleSheet("background: transparent;")
        line.addWidget(pic)
        words = FitLabel(text)
        words.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 600; background: transparent;")
        line.addWidget(words, 1)
        if app is not None:
            out = QPushButton()
            out.setIcon(icons.icon("close", theme.LABEL, 12))
            out.setIconSize(QSize(12, 12))
            out.setFixedSize(22, 22)
            out.setStyleSheet(theme.bare_icon_style(22))
            out.setCursor(Qt.CursorShape.PointingHandCursor)
            out.setToolTip(tr("Take {app} out of {name}", app=text, name=self.name))
            out.setAccessibleName(tr("Take {app} out", app=text))
            out.clicked.connect(lambda _=False, a=app: self.owner.take_out(a))  # "#id": a device or page
            line.addWidget(out)
        return row

    def set_widths(self, level: int, low: bool, stacked: bool = False) -> None:
        """The page's column widths (the same in every row and in the column bar). stacked: the levels on a line
        of their own under the rest."""
        if stacked != self._stacked:
            self._stacked = stacked
            moving = (self.stream_col, self.link, self.ears_col, self.low_col)
            for widget in moving:
                (self.row if stacked else self.under).removeWidget(widget)
            for widget in moving:
                if stacked:
                    self.under.insertWidget(self.under.count() - 1, widget, 0, Qt.AlignmentFlag.AlignVCenter)
                else:
                    self.row.addWidget(widget, 0, Qt.AlignmentFlag.AlignVCenter)
            for col in (self.stream_col, self.ears_col):
                col.tag.setVisible(stacked)
        self.stream_col.setFixedWidth(level)
        self.ears_col.setFixedWidth(level)
        self.low_col.setVisible(low)

    def _lights(self, mode: str) -> None:
        """Stream's slider is off for Me (it never reaches the stream), Me's for Stream (you don't hear it)."""
        self.stream_col.setEnabled(mode != "me")
        self.ears_col.setEnabled(mode != "stream")
        self.link.setEnabled(mode == "both")  # only Both uses both sliders
        self._anchor = None
        self.low_delay.setEnabled(mode != "stream")  # only while you hear it

    def _stream_moved(self, value: int) -> None:
        self._say(self.stream_value, value)
        self.owner.set_stream(self.name, float(value), dragging=self._dragging(self.stream))
        self._follow(self.stream, value)

    def _ears_moved(self, value: int) -> None:
        self._say(self.ears_value, value)
        self.owner.set_headphones(self.name, float(value), dragging=self._dragging(self.ears))
        self._follow(self.ears, value)

    def _dragging(self, slider: QSlider) -> bool:
        return slider.isSliderDown() or (self._following and (self.stream.isSliderDown() or self.ears.isSliderDown()))

    def linked(self) -> bool:
        """Both sliders move together: linked, and both are in use (Both)."""
        return self.link.isChecked() and self.stream.isEnabled() and self.ears.isEnabled()

    def _follow(self, moved: QSlider, value: int) -> None:
        """Linked: the other slider moves by as many dB as this one did since the move began. Measured from the
        start, so one held at its end gets its own gap back when the other comes back."""
        before = self._last.get(moved, value)
        self._last[moved] = value
        if self._following or not self.linked():
            return
        other = self.ears if moved is self.stream else self.stream
        if self._anchor is None or self._anchor[0] is not moved:
            self._anchor = (moved, before, other.value())
        _slider, start, other_start = self._anchor
        want = max(other.minimum(), min(other.maximum(), other_start + value - start))
        if other.value() != want:
            self._following = True
            try:
                other.setValue(want)
            finally:
                self._following = False

    def _let_go(self) -> None:
        self._anchor = None

    def _linked(self, on: bool) -> None:
        QSettings().setValue(LINKED + self.name, on)
        self._anchor = None
        self._link_look()

    def _link_look(self) -> None:
        on = self.link.isChecked()
        self.link.setIcon(icons.icon("link", theme.ACCENT if on else theme.LABEL, 16))
        self.link.setIconSize(QSize(16, 16))
        edge = theme.ACCENT if on else theme.FIELD_EDGE
        self.link.setStyleSheet(f"QPushButton#splitLink {{ background: {theme.FIELD}; border: 1px solid {edge};"
                                " border-radius: 13px; padding: 0px; min-width: 24px; max-width: 24px; min-height: 24px; max-height: 24px; }"
                                f"QPushButton#splitLink:disabled {{ border: 1px solid {theme.FIELD_EDGE}; }}")
        self.link.setToolTip(tr("Linked: Stream and Me move together, each keeping its own level. "
                                "Press to move them on their own.") if on else
                             tr("Press to link Stream and Me so they move together, each keeping its own level."))


class AppSplitPage(QWidget):
    """Tools → Sound → App Split. collection: the garden; changed(): saves and refreshes Sound (the main window's
    _changed + _refresh_audio_soon); running(): the apps open now; inputs(): the recording devices."""

    def __init__(self, collection, parent: QWidget | None = None, *, changed: Callable[[], None] | None = None,
                 running: Callable[[], list[str]] | None = None, inputs: Callable[[], list[str]] | None = None,
                 moving: Callable[[], None] | None = None):
        super().__init__(parent)
        self.collection = collection
        self.changed = changed or (lambda: None)
        self.moving = moving or self.changed  # mid-drag: the sound hears it, nothing is saved yet
        self._dragged = False  # a drag changed something: drag_done saves it
        # Each channel's levels when its stream slider first moved: (slider then, {sound id: volume_db then}).
        # Every move is measured from these, so a sound pushed against -60 or +12 gets its own level back when
        # the slider comes up again (Mic -3 and Mic 2 -9 pulled to the bottom and back came back as 0 and 0).
        self._stream_from: dict[str, tuple[float, dict[str, float]]] = {}
        self.running = running or (lambda: [])
        self.inputs = inputs or (lambda: [])

        # (user 2026-12-15) for the apps on your computer only: Music, SFX, TTS and Voice, each empty until you put
        # something in it, and one switch for all of it. Web pages and game captures bring their own sound.
        from sprigcast.app.live_stage import Switch

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self.body = outer

        top = QHBoxLayout()  # (0.8 flat) the page's name and its one switch, then the table under them
        top.setContentsMargins(0, 0, 0, 12)
        top.setSpacing(12)
        title = QLabel(tt("App Split"))
        title.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-size: 15px; font-weight: 800; background: transparent;")
        title.setToolTip(tr("Split the apps on your computer into channels. Each goes to the stream, your headphones "
                            "or both, with its own headphone volume. Press + on a channel to put an app or device in "
                            "it."))
        top.addWidget(title)
        self.note = QLabel(tr("Off: every app plays through desktop sound"))
        self.note.setStyleSheet(f"color: {theme.LABEL}; font-weight: 600; background: transparent;")
        top.addWidget(self.note)
        top.addStretch(1)
        self.master = Switch()
        self.master.setObjectName("splitOn")
        self.master.setChecked(split.split_enabled(collection))
        self.master.setToolTip(tr("App Split on or off. Off: every app plays through desktop sound again"))
        self.master.setAccessibleName(tr("App Split on"))
        self.master.setCursor(Qt.CursorShape.PointingHandCursor)
        self.master.toggled.connect(self.set_split_on)
        top.addWidget(self.master)
        outer.addLayout(top)
        self.setStyleSheet(self._style())
        self.bar = QFrame()  # the column names on a tinted bar, edge to edge (as All Sounds)
        self.bar.setObjectName("splitBar")
        heads = self.heads = QHBoxLayout(self.bar)
        heads.setContentsMargins(ROW_EDGE, 0, ROW_EDGE, 0)
        heads.setSpacing(ROW_GAP)
        self.bar.setFixedHeight(34)
        self._head: dict[str, QLabel] = {}
        for key, text in (("name", "Channel"), ("apps", "Apps"), ("where", "Goes To"), ("stream", "Stream"),
                          ("link", ""), ("me", "Me"), ("low", "Low Delay")):
            head = QLabel(tt(text) if text else "")
            head.setObjectName("splitHead")
            self._head[key] = head
            heads.addWidget(head, 1 if key == "apps" else 0)
        self._head["name"].setFixedWidth(NAME_W)
        self._head["link"].setFixedWidth(LINK_W)
        self._head["low"].setFixedWidth(LOW_W)
        self._head["apps"].setMinimumWidth(APPS_LEAST)
        self._head["apps"].setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        outer.addWidget(self.bar)
        self.table = QVBoxLayout()
        self.table.setContentsMargins(0, 0, 0, 0)
        self.table.setSpacing(0)
        outer.addLayout(self.table)
        outer.addStretch(1)
        self.strips: dict[str, Strip] = {}
        self.build()

    @staticmethod
    def _style() -> str:
        t = theme
        box = "QSpinBox#splitDb"
        return (f"QFrame#splitBar {{ background: {t.PANE_TITLE}; border: none; border-top: 1px solid {t.PANE_LINE};"
                f" border-bottom: 1px solid {t.PANE_LINE}; }}"
                f"QLabel#splitHead {{ color: {t.LABEL if t.mode_in_use == 'light' else t.MUTED}; font-size: 12px;"
                " font-weight: 700; background: transparent; }"
                f"QLabel#splitUnit {{ color: {t.LABEL}; font-weight: 600; background: transparent; }}"
                                f"{box} {{ background: {t.FIELD}; border: 1px solid {t.FIELD_EDGE}; border-radius: 9px;"
                f" padding: 4px 4px; min-height: 20px; color: {t.TEXT_BRIGHT}; font-weight: 700; }}"
                f"{box}::up-button, {box}::down-button {{ subcontrol-origin: margin; width: 0px; height: 0px;"
                " border: none; }"
                f"{box}:hover, {box}:focus {{ border: 1px solid {t.ACCENT}; }}"
                f"{box}:disabled {{ color: {t.LABEL}; }}")

    # The rows ---------------------------------------------------------------------------------------------------
    def build(self) -> None:
        while self.table.count():
            item = self.table.takeAt(0)
            if item.widget() is not None:
                item.widget().hide()
                item.widget().deleteLater()
        self.strips = {}
        self._stream_from = {}
        for channel in split.split_channels(self.collection):
            strip = Strip(self, channel)
            self.strips[channel.name] = strip
            self.table.addWidget(strip)
        self._even()
        self._note()

    def _where_width(self) -> int:
        return max((s.where.sizeHint().width() for s in self.strips.values()), default=170)

    def _stacked(self, width: int) -> bool:
        """Too narrow for one line per channel (the levels go under it)."""
        return width < self._one_line()

    def _one_line(self) -> int:
        low = self._low_delay()
        return (NAME_W + APPS_LEAST + self._where_width() + 2 * LEVEL_LEAST + LINK_W + (LOW_W if low else 0)
                + ROW_GAP * (6 if low else 5) + 2 * ROW_EDGE)

    def _level_width(self, width: int) -> int:
        """Stream's and Me's width: what's left after the other columns, the apps keeping their least."""
        low = self._low_delay()
        where = self._where_width()
        if self._stacked(width):  # under the row: the line from the apps' edge to the right, shared by two
            room = width - 2 * ROW_EDGE - NAME_W - LINK_W - (LOW_W if low else 0) - ROW_GAP * (4 if low else 3)
            return max(110, min(LEVEL_MOST + 40, room // 2))
        fixed = NAME_W + where + LINK_W + (LOW_W if low else 0) + APPS_WANT
        gaps = ROW_GAP * (6 if low else 5) + 2 * ROW_EDGE
        return max(LEVEL_LEAST, min(LEVEL_MOST, (width - fixed - gaps) // 2))

    def _low_delay(self) -> bool:
        return any(not strip.low_delay_row.isHidden() for strip in self.strips.values())

    def _widths(self) -> None:
        level, low = self._level_width(self.width()), self._low_delay()
        where, stacked = self._where_width(), self._stacked(self.width())
        for strip in self.strips.values():
            strip.set_widths(level, low, stacked)
            strip.where.setFixedWidth(where)
        self._head["stream"].setFixedWidth(level)
        self._head["me"].setFixedWidth(level)
        self._head["where"].setFixedWidth(where)
        for key in ("stream", "link", "me"):
            self._head[key].setVisible(not stacked)
        self._head["low"].setVisible(low and not stacked)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._widths()

    def minimumSizeHint(self) -> QSize:  # noqa: N802 (the columns at their least)
        least = NAME_W + APPS_LEAST + self._where_width() + 2 * ROW_GAP + 2 * ROW_EDGE  # (the levels under it)
        return QSize(least, super().minimumSizeHint().height())

    def refill(self) -> None:
        """What's in each channel again, after an app moved (the sliders stay as they are)."""
        self._stream_from = {}  # who is in a channel changed: levels are measured from now
        for channel in split.split_channels(self.collection):
            strip = self.strips.get(channel.name)
            if strip is None:
                self.build()
                return
            strip.fill(channel)
        self._even()
        self._note()

    def _even(self) -> None:
        """Every row's columns on the same lines; the Low Delay column only when a channel shows it."""
        self._widths()

    def _note(self) -> None:
        """Off: the strips grey (they keep their settings for when it comes back on) and a line says why."""
        on = split.split_enabled(self.collection)
        self.note.setVisible(not on)
        for strip in self.strips.values():
            strip.setEnabled(on)

    def set_split_on(self, on: bool) -> None:
        changed = split.set_split_on(self.collection, on)
        log.info("audio split: %s (%d sounds)", "on" if on else "off", len(changed))
        self.changed()
        self._note()

    def _members(self, name: str) -> list:
        """Every sound in the channel: apps and devices, and web pages too (a guest link's leaf, alerts in Browser:
        user 2026-12-14 "control of the audio for guest leaves... and any other web page leaves"), so the stream
        slider moves them with the rest, as Stream/Me/Both and the headphone volume already did."""
        return [s for s in self.collection.sources if split.split_member(s) and split.has_sound(self.collection, s)
                and split.channel_of(s) == name]

    def instruments(self, name: str) -> list:
        """The channel's mics and instruments: the sounds Low Delay can play straight from their capture."""
        return [s for s in self._members(name) if s.kind == "audio_input"]

    def stream_db(self, channel: split.Channel) -> float:
        sounds = self._members(channel.name)
        return float(sounds[0].settings.get("volume_db", 0.0) or 0.0) if sounds else 0.0

    def follows_game(self, name: str) -> bool:
        from sprigcast.sources.app_audio import follows_game

        return any(s.kind == "app_audio" and not s.settings.get("device") and follows_game(s.settings)
                   for s in self._members(name))

    @staticmethod
    def device_name(device: str) -> str:
        return short_device(device)

    # Changes, each applied at once --------------------------------------------------------------------------
    def set_mode(self, name: str, mode: str) -> None:
        if split.set_mode(self.collection, name, mode):
            log.info("audio split: %s goes to %s", name, mode)
            self.changed()
        strip = self.strips.get(name)
        if strip is not None:
            strip._lights(mode)

    def set_stream(self, name: str, db: float, dragging: bool = False) -> None:
        """The channel's stream volume: its sounds move together, each keeping its own level beside the others."""
        sounds = self._members(name)
        if not sounds:
            return
        start = self._stream_from.get(name)
        if start is None or set(start[1]) != {s.id for s in sounds}:
            start = self._stream_from[name] = (
                float(sounds[0].settings.get("volume_db", 0.0) or 0.0),
                {s.id: float(s.settings.get("volume_db", 0.0) or 0.0) for s in sounds})
        lead, levels = start
        step = db - lead
        low, high = STREAM_DB
        moved = False
        for sound in sounds:
            level = round(min(high, max(low, levels[sound.id] + step)), 1)
            if float(sound.settings.get("volume_db", 0.0) or 0.0) != level:
                sound.settings = {**sound.settings, "volume_db": level}
                moved = True
        if moved:
            self._tell(dragging)

    def set_low_delay(self, name: str, on: bool) -> None:
        """Low Delay on every mic and instrument in the channel (settings "monitor_low_delay")."""
        sounds = [s for s in self.instruments(name) if bool(s.settings.get("monitor_low_delay")) != on]
        for sound in sounds:
            sound.settings = {**sound.settings, "monitor_low_delay": on}
        if sounds:
            log.info("audio split: low delay %s for %s", "on" if on else "off", name)
            self.changed()

    def set_headphones(self, name: str, db: float, dragging: bool = False) -> None:
        if split.set_headphones(self.collection, name, db):
            self._tell(dragging)

    def _tell(self, dragging: bool) -> None:
        if dragging:
            self._dragged = True
            self.moving()
        else:
            self.changed()

    def drag_done(self) -> None:
        """A slider let go: what the drag changed is saved once."""
        if self._dragged:
            self._dragged = False
            self.changed()

    def put_app(self, name: str, app: str) -> None:
        empty = not self._members(name)
        split.add_app(self.collection, name, app)
        self._as_picked(name, empty)
        log.info("audio split: %s put in %s", plain_app(app), name)
        self.changed()
        self.refill()

    def put_device(self, name: str, device: str) -> None:
        empty = not self._members(name)
        split.add_device(self.collection, name, device)
        self._as_picked(name, empty)
        log.info("audio split: a device put in %s", name)
        self.changed()
        self.refill()

    def _as_picked(self, name: str, empty: bool) -> None:
        """The first sound in an empty channel goes where its strip says and at its headphone volume: Me picked
        on an empty Game channel, then a game added, sent the game to the stream (the rest join in split.py)."""
        strip = self.strips.get(name)
        if not empty or strip is None:
            return
        split.set_mode(self.collection, name, strip.where.value() or "stream")
        split.set_headphones(self.collection, name, float(strip.ears.value()))

    def take_out(self, app: str) -> None:
        """× on an app (out of every channel: desktop sound has it again), or on "#id", a device, page or plugin's
        sound (back where it starts; a device + added is taken away)."""
        if app.startswith("#"):
            gone = split.send_home(self.collection, app[1:]) is None
            log.info("audio split: a sound %s", "taken away" if gone else "sent back to its own channel")
        else:
            split.remove_app(self.collection, app)
            log.info("audio split: %s taken out", plain_app(app))
        self.changed()
        self.refill()


    def add_menu(self, strip: Strip, button: QPushButton) -> None:
        """+ on a strip: the apps open now (each says the channel it's in) and the recording devices."""
        from sprigcast.app.menu_look import NOTE, V1Menu

        menu = V1Menu(self)
        menu.setToolTipsVisible(True)
        running = self.running()
        if running and isinstance(running[0], tuple):  # app_audio.apps_to_pick: playing now, games, other apps
            groups = split.pick_groups(self.collection, running)
        else:
            groups = [("Apps Open Now", split.pick_list(self.collection, running))]
        apps = [row for _title, rows in groups for row in rows]
        for title, rows in groups:
            menu.heading(tt(title))
            for app, now, _suggested in rows:
                act = menu.addAction(icons.tile_icon("appsound", None, 18), app_name(app))
                if now:
                    act.setProperty(NOTE, tt(now))
                if now == strip.name:
                    act.setEnabled(False)
                act.triggered.connect(lambda _=False, a=app: self.put_app(strip.name, a))
        if not apps:
            menu.addAction(tr("No apps with sound are open")).setEnabled(False)
        devices = self.inputs()
        if devices:
            menu.heading(tt("Devices"))  # its own group, like the app groups above
            sub = menu.addMenu(icons.tile_icon("mic", None, 18), tt("Recording Devices"))
            for device in devices:
                sub.addAction(self.device_name(device)).triggered.connect(
                    lambda _=False, d=device: self.put_device(strip.name, d))
        menu.exec(button.mapToGlobal(button.rect().bottomLeft()))
        menu.deleteLater()
