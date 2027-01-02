"""Add a Sound (Petal's 0.7 mockup, user OK 2026-12-22): the + beside Build's Sound opens this sheet.

    [Mic or Input] [Desktop Sound] [App Sound] [Audio File]
    Mic or Input                                       3 Found
    Shure MV7     ▮▮▮▮▮▮▮▮▮▯▯▯▯▯▯▯▯▯▯▯▯▯▯▯▯▯▯      ✓ In Use
    HD60 X        ▮▮▮▯▯▯▯▯▯▯▯▯▯▯▯▯▯▯▯▯▯▯▯▯▯▯▯           Add
    Meters Move So You Can Tell Which Mic Is Which
    Plays In [Every Bloom | Only Gaming]                     Cancel

Only the page you're on is made, its devices are listed on a worker once the sheet is up, and a device is listened to
(`Listener`) only while its page shows. The sheet stays open after Add, so a mic and the desktop sound are one visit."""

from __future__ import annotations

import logging
import re
import sys
import threading
import time
from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass

import numpy as np
from PySide6.QtCore import QObject, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QAbstractButton, QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QSizePolicy, QVBoxLayout, QWidget

from sprigcast.app import icons, theme
from sprigcast.app.menu_look import line_icon, line_mark
from sprigcast.app.card import PRIMARY_PILL, SMALL_SHAPE, CardDialog, keep_on_screen, screen_room, section, section_title
from sprigcast.app.live_stage import Elided, ThinMeter
from sprigcast.app.segmented import Segmented
from sprigcast.core import systems
from sprigcast.core.lang import tr, tt
from sprigcast.sources.audio import (
    DEFAULT,
    SAMPLE_RATE,
    DesktopAudioSource,
    MicSource,
    device_label,
    list_audio_devices,
)

log = logging.getLogger(__name__)

MIC, DESKTOP, APPS, FILE = "audio_input", "audio_output", "apps", "file"
# (key, name, small line, tile, as its strip's and leaf's own)
KINDS = ((MIC, "Mic or Input", "Mics, Capture Cards, Mixers", ("mic", "green")),
         (DESKTOP, "Desktop Sound", "All Your Speakers Play", ("speaker", "orange")),
         (APPS, "App Sound", "Music, Voice Chat, SFX", ("appsound", "orange")),
         (FILE, "Audio File", "MP3, WAV, OGG, FLAC", ("note", "orange")))
NAMES = {key: name for key, name, _small, _tile in KINDS}

EVERY, ONLY = "every", "only"  # Plays In
LISTEN_MOST = 6  # devices listened to at once
TICK_MS = 80
QUIET_DB = -60.0


# What's there -------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Device:
    """A row: device is what's saved ("default" follows the system), name and small are what's read."""
    device: str
    name: str
    small: str
    tip: str = ""


def _default_name(kind: str) -> str:
    """What the computer's default mic or speakers are now, "" when the system doesn't say. On a worker."""
    if sys.platform != "win32":
        return ""
    from sprigcast.audio.default_device import default_endpoint

    try:
        now = default_endpoint(render=kind == DESKTOP)
    except Exception as exc:  # noqa: BLE001 (the row only says less)
        log.debug("add a sound: default device: %s", exc)
        return ""
    return now[1] if now else ""


def split_name(name: str) -> tuple[str, str]:
    """A device's own name and what the system calls the socket: "Microphone (Shure MV7)" is ("Shure MV7", "Microphone"),
    "Game · Elgato Wave Link" is ("Game", "Elgato Wave Link")."""
    label = device_label(name)
    if " · " in label:
        first, last = label.rsplit(" · ", 1)
        return first, last
    match = re.fullmatch(r"\s*([^()]+?)\s*\((?:\d+- ?)?(.+)\)\s*", label)
    return (match.group(2), match.group(1)) if match else (label, "")


def rows_for(kind: str, names: list[str], default: str = "") -> list[Device]:
    """The rows of a page: the computer's default first, then every device by its own name."""
    from sprigcast.sources.camera import is_capture_card

    parts = [split_name(n) for n in names]
    several = [p[0] for p in parts]
    mic = kind == MIC
    follows = systems.on_windows("Follows Windows", "Follows Your Computer")
    now = split_name(default)[0] if default else ""
    if not mic and systems.is_mac():
        first = Device(DEFAULT, tt("Mac Sound"), tt("Every App"))
    else:
        first = Device(DEFAULT, tt("Your Default Mic" if mic else "Your Default Speakers"),
                       tr("Now {name}", name=now) if now else tt(follows), tt(follows))
    rows = [first]
    for full, (name, small) in zip(names, parts, strict=True):
        if several.count(name) > 1 and small:  # two sockets of one card: the socket tells them apart
            name, small = small, name
        if mic and is_capture_card(full):
            small = tt("Capture Card Sound")
        rows.append(Device(full, name, small or tt("Mic or Input" if mic else "Speakers or Headphones"), device_label(full)))
    return rows


def find(kind: str, fresh: bool = False) -> list[Device]:
    """The page's devices, from the system's last listing or a fresh one. On a worker."""
    names = [d.name for d in list_audio_devices(loopback=kind == DESKTOP, rescan=fresh)]
    return rows_for(kind, names, _default_name(kind))


# Listening ----------------------------------------------------------------------------------------------------

_CALL_MICS = re.compile(r"hands-?free|bluetooth|airpods|buds\b|^headset \(", re.IGNORECASE)


def can_listen(kind: str, device: str, mic_allowed: bool = True) -> bool:
    """Whether a device may be opened just to show its meter. Not an audio interface's own driver (one app at a time),
    not a Bluetooth headset's mic (opening it drops what you hear to call quality), and on a Mac only mics it already
    lets SprigCast hear (`mic_allowed`), so looking at a list never asks for permission."""
    from sprigcast.audio import asio

    if asio.is_label(device) or (kind == MIC and _CALL_MICS.search(device)):
        return False
    if systems.is_mac():
        return kind == MIC and mic_allowed
    return True


class _Mic(MicSource):
    engine_reads_here = False  # only looked at here: opened at once, never waiting for the engine to take it


class _Desktop(DesktopAudioSource):
    engine_reads_here = False


class Listener:
    """How loud each device is, for the meters. Devices open and close on a worker: a slow one never holds the sheet."""

    def __init__(self, make: Callable[[str, str], object] | None = None):
        self._make = make or (lambda kind, device: (_Mic if kind == MIC else _Desktop)("add-sound", {"device": device}))
        self._lock = threading.Lock()
        self._open: dict[str, object] = {}
        self._round = 0

    def listen(self, kind: str, devices: list[str]) -> None:
        """These devices and no others."""
        with self._lock:
            self._round += 1
            mine, old, self._open = self._round, list(self._open.values()), {}
        threading.Thread(target=self._swap, args=(mine, old, kind, devices[:LISTEN_MOST]), name="add-sound-listen",
                         daemon=True).start()

    def stop(self) -> None:
        self.listen(MIC, [])

    def _swap(self, mine: int, old: list, kind: str, devices: list[str]) -> None:
        for source in old:
            source.stop()
        for device in devices:
            if mine != self._round:
                return
            try:
                source = self._make(kind, device)
                source.start()
            except Exception as exc:  # noqa: BLE001 (that row's meter stays still)
                log.info("add a sound: can't listen to a device: %s", exc)
                continue
            with self._lock:
                late = mine != self._round
                if not late:
                    self._open[device] = source
            if late:
                source.stop()
                return

    def levels(self) -> dict[str, float]:
        """{device: dB} of what came in since the last look."""
        with self._lock:
            here = dict(self._open)
        out = {}
        for device, source in here.items():
            block = source.read_block(int(SAMPLE_RATE * TICK_MS / 1000))
            loud = float(np.sqrt(np.mean(np.square(block)))) if len(block) else 0.0
            out[device] = max(QUIET_DB, 20 * float(np.log10(loud))) if loud > 1e-6 else QUIET_DB
        return out


# The sheet ----------------------------------------------------------------------------------------------------

class _Finder(QObject):
    found = Signal(str, object, bool)  # the kind, its devices, whether that's the last word

    def start(self, kind: str, look: Callable[..., list[Device]]) -> None:
        """The last listing at once, then a fresh one (0.6 s on Windows) for what was plugged in since."""
        def work() -> None:
            shown = None
            looks = (False,) if systems.is_linux() else (False, True)  # (Linux's is always fresh)
            for fresh in looks:
                try:
                    got = look(kind, fresh)
                except Exception as exc:  # noqa: BLE001 (the default is still there to add)
                    log.warning("add a sound: devices couldn't be listed: %s", exc)
                    got = shown or rows_for(kind, [])
                try:
                    self.found.emit(kind, got, fresh is looks[-1])
                except RuntimeError:  # the sheet closed meanwhile
                    return
                shown = got
        threading.Thread(target=work, name="add-sound-devices", daemon=True).start()


class KindTile(QAbstractButton):
    """One kind of sound: its tile, its name and a small line under it, ringed green when picked."""

    TALL, SHORT = 78, 54

    def __init__(self, name: str, small: str, tile: tuple[str, str]):
        super().__init__()
        self.small = tt(small)
        self.mark = line_icon(tile[0], 26)  # (user 12-26) a plain line icon, centred where the tile was
        self.setText(tt(name))
        self.setAccessibleName(self.text())
        self.setAccessibleDescription(self.small)
        self.setCheckable(True)
        self.setAutoExclusive(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(78)

    def _fonts(self):
        name, small = self.font(), self.font()
        name.setPixelSize(15)
        name.setWeight(name.Weight.ExtraBold)
        small.setPixelSize(12)
        small.setWeight(small.Weight.DemiBold)
        return name, small

    def sizeHint(self) -> QSize:  # noqa: N802
        from PySide6.QtGui import QFontMetrics

        name, small = self._fonts()
        words = max(QFontMetrics(name).horizontalAdvance(self.text()), QFontMetrics(small).horizontalAdvance(self.small))
        return QSize(14 + 32 + 12 + words + 18, 78)

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        """Room for the tile and the name: a row of four on a small screen drops the small line (it's the tip)."""
        from PySide6.QtGui import QFontMetrics

        return QSize(14 + 32 + 12 + QFontMetrics(self._fonts()[0]).horizontalAdvance(self.text()) + 14, 78)

    def tight(self) -> bool:
        """Too narrow for its small line; when one of the row is, all four drop theirs so they match."""
        row = [t for t in self.parentWidget().findChildren(KindTile)] if self.parentWidget() is not None else [self]
        return any(t.width() < t.sizeHint().width() for t in row)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        tight = self.tight()
        self.setToolTip(self.small if tight else "")
        for tile in self.parentWidget().findChildren(KindTile) if self.parentWidget() is not None else (self,):
            tall = self.SHORT if tight else self.TALL  # (Petal 409) the row hugs one line once the small one goes
            if tile.height() != tall:
                tile.setFixedHeight(tall)
        for other in self.parentWidget().findChildren(KindTile) if self.parentWidget() is not None else ():
            if other is not self:
                other.setToolTip(other.small if self.tight() else "")
                other.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        picked = self.isChecked()
        # (0.8 flat, Petal pc-08) only the picked kind has a box (raised, pearl edge); the others lie flat on the
        # pop-up, lit on hover, ringed green when they have the keyboard
        if picked or self.underMouse() or self.hasFocus():
            edge = theme.TEXT_BRIGHT if picked else theme.ACCENT if self.hasFocus() else theme.PANE_LINE
            p.setBrush(QColor(theme.RAISED))
            p.setPen(QPen(QColor(edge), 2 if picked else 1))
            p.drawRoundedRect(self.rect().toRectF().adjusted(1.5, 1.5, -1.5, -1.5), 12, 12)
        self.mark.paint(p, 14, (self.height() - 32) // 2, 32, 32)
        name, small = self._fonts()
        left, room = 58, self.width() - 58 - 10
        middle = self.height() // 2
        p.setFont(name)
        p.setPen(QColor(theme.TEXT_BRIGHT))
        if self.tight():  # the name alone, in the middle
            p.drawText(left, 0, room, self.height(), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                       self.text())
            p.end()
            return
        p.drawText(left, middle - 21, room, 21, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, self.text())
        p.setFont(small)
        p.setPen(QColor(theme.LABEL))
        p.drawText(left, middle + 1, room, 18, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, self.small)
        p.end()


class SoundRow(QFrame):
    """A sound to add: its name, a small line, its meter (when it can have one) and Add, or ✓ In Use."""

    added = Signal()
    TALL = 50

    def __init__(self, name: str, small: str, tip: str = "", meter: bool = True):
        super().__init__()
        self.setObjectName("soundRow")
        # (0.8 flat) a line on the pop-up, split from the next by a hairline: no card
        self.setStyleSheet(f"#soundRow {{ background: transparent; border: none; border-bottom: 1px solid"
                           f" {theme.PANE_LINE}; border-radius: 0px; }}"
                           "#soundRow QLabel { background: transparent; }")
        self.setFixedHeight(self.TALL)  # five of them fit whole under the four kinds
        row = QHBoxLayout(self)
        row.setContentsMargins(2, 0, 2, 0)
        row.setSpacing(16)
        words = QVBoxLayout()
        words.setSpacing(0)
        words.addStretch(1)
        self.name, self.small = Elided(name), Elided(small)
        self.name.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 700; font-size: 14px;")
        self.small.setStyleSheet(f"color: {theme.LABEL}; font-weight: 600; font-size: 12px;")
        words.addWidget(self.name)
        words.addWidget(self.small)
        words.addStretch(1)
        row.addLayout(words, 2)
        self.meter = None
        if meter:
            self.meter = ThinMeter()
            self.meter.banded = True
            self.meter.setMinimumWidth(70)
            row.addWidget(self.meter, 3)
        if tip:
            self.setToolTip(tip)
        end = QWidget()  # Add and In Use share one width, so every meter ends on the same line
        end.setFixedWidth(92)
        ends = QHBoxLayout(end)
        ends.setContentsMargins(0, 0, 0, 0)
        ends.addStretch(1)
        self.add = QPushButton(tt("Add"))
        self.add.setStyleSheet(PRIMARY_PILL + SMALL_SHAPE + theme.SAVE_COLORS)  # (Petal 409) light green in both looks
        self.add.setAccessibleName(f"{tt('Add')} {name}")
        self.add.setAutoDefault(False)
        self.add.setCursor(Qt.CursorShape.PointingHandCursor)
        self.add.clicked.connect(self.added)
        self.chip = QLabel("✓ " + tt("In Use"))  # (0.8 flat) a quiet status: an outline, no fill
        self.chip.setStyleSheet(f"QLabel {{ background: transparent; color: {theme.TEXT}; border: 1px solid"
                                f" {theme.PANE_LINE}; border-radius: 13px; padding: 3px 10px; font-size: 12px;"
                                " font-weight: 700; }")
        self.chip.setFixedHeight(26)
        self.chip.hide()
        ends.addWidget(self.add)
        ends.addWidget(self.chip)
        row.addWidget(end)

    def set_used(self, on: bool) -> None:
        self.add.setVisible(not on)
        self.chip.setVisible(on)


class DropBox(QFrame):
    """The Audio File page: a dashed box to drop a song or clip on, with a button that opens the file picker."""

    dropped = Signal(str)

    def __init__(self):
        super().__init__()
        self.setObjectName("soundDrop")
        self.setAcceptDrops(True)
        col = QVBoxLayout(self)
        col.setSpacing(10)
        mark = QLabel()
        line_mark(mark, "note", 34)
        words = QLabel(tt("Drop a File Here"))
        words.setStyleSheet(f"color: {theme.LABEL}; font-weight: 700; font-size: 14px; background: transparent;")
        self.choose = QPushButton(tt("Choose a File…"))
        self.choose.setStyleSheet(PRIMARY_PILL + theme.SAVE_COLORS)
        self.choose.setIcon(icons.icon("folder", theme.ACCENT_TEXT, 18))
        self.choose.setAutoDefault(False)
        self.choose.setCursor(Qt.CursorShape.PointingHandCursor)
        col.addStretch(1)
        for widget in (mark, words, self.choose):
            col.addWidget(widget, 0, Qt.AlignmentFlag.AlignHCenter)
        col.addStretch(1)
        mark.setStyleSheet("background: transparent;")
        self._light(False)

    def _light(self, on: bool) -> None:
        self.setStyleSheet(f"#soundDrop {{ background: {theme.RAISED if on else 'transparent'}; border-radius: 14px;"
                           f" border: 2px dashed {theme.ACCENT if on else theme.EDGE_STRONG}; }}")

    @staticmethod
    def _sound(event) -> str:
        from sprigcast.sources.media import is_sound_file

        files = [u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()]
        return next((f for f in files if is_sound_file(f)), "")

    def dragEnterEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        if self._sound(event):
            event.acceptProposedAction()
            self._light(True)

    def dragLeaveEvent(self, _event) -> None:  # noqa: N802
        self._light(False)

    def dropEvent(self, event) -> None:  # noqa: N802
        self._light(False)
        path = self._sound(event)
        if path:
            event.acceptProposedAction()
            self.dropped.emit(path)


class AddSoundSheet(CardDialog):
    WIDE = 1040

    def __init__(self, window, *, look: Callable[..., list[Device]] = find, listener: Listener | None = None):
        room = screen_room(window)
        super().__init__("Add a Sound", window, width=min(self.WIDE, room.width() - 24 if room is not None else self.WIDE))
        self.window_, self.look = window, look
        self.listener = listener or Listener()
        self.then: Callable[[], None] | None = None  # what runs once the sheet has closed (the file picker, App Split)
        self.rows: dict[str, SoundRow] = {}
        self.page = ""
        self._found: dict[str, list[Device]] = {}
        self._finder = _Finder(self)
        self._finder.found.connect(self._listed)

        self.flat_shell(("mixer", "orange"))  # (0.8 flat) head bar: the tile, then the title

        # (Petal's Build pop-ups, user OK 2026-12-22) the 4 kinds as a row of tiles across the top, the list under
        # them the sheet's full width: no tall side column
        kinds = QHBoxLayout()
        kinds.setSpacing(8)
        self.tiles: dict[str, KindTile] = {}
        for key, name, small, tile in KINDS:
            made = self.tiles[key] = KindTile(name, small, tile)
            made.clicked.connect(lambda _=False, k=key: self.show_page(k))
            # four of one width: the row shares the sheet evenly, never wider than the names need
            made.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            made.setMinimumWidth(made.minimumSizeHint().width())
            kinds.addWidget(made, 1)
        self.body.addLayout(kinds)
        # (0.8 flat) the list lies on the pop-up: a title line over a hairline, flat rows under it
        rule = QFrame()
        rule.setFixedHeight(1)
        rule.setStyleSheet(f"background: {theme.PANE_LINE}; border: none;")
        self.body.addWidget(rule)
        right = QWidget()
        right.setStyleSheet("background: transparent;")
        side = QVBoxLayout(right)
        side.setSpacing(0)
        side.setContentsMargins(0, 0, 0, 0)
        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 0, 0)
        self.title = section_title("")
        self.count = QLabel()
        self.count.setStyleSheet(f"color: {theme.LABEL}; font-weight: 700; background: transparent;")
        head.addWidget(self.title, 1)
        head.addWidget(self.count)
        heading = QWidget()
        heading.setObjectName("soundListHead")
        heading.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        heading.setStyleSheet(f"#soundListHead {{ background: transparent; border-bottom: 1px solid {theme.PANE_LINE}; }}")
        head.setContentsMargins(2, 0, 2, 10)
        heading.setLayout(head)
        side.addWidget(heading)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        # up to six rows before it scrolls, fewer when the screen is short; a page with
        # less is that much shorter, so the card never holds an empty patch
        # (the default mic and five more; whole rows only, so the bar shows just when some hide, Petal 2026-12-23)
        rows = 6 if room is None else max(2, min(6, (room.height() - 430) // SoundRow.TALL))
        self.most = rows * SoundRow.TALL
        side.addWidget(self.scroll, 1)
        foot = QHBoxLayout()
        foot.setSpacing(10)
        foot.setContentsMargins(2, 12, 2, 0)
        self.note = QLabel()
        self.note.setWordWrap(True)
        self.note.setStyleSheet(f"color: {theme.LABEL}; font-weight: 600; font-size: 12px; background: transparent;")
        foot.addWidget(self.note, 1)
        self.split = QPushButton(tt("Open App Split"))
        self.split.setStyleSheet(theme.button_style(16, "6px 18px") + SMALL_SHAPE)
        self.split.setIcon(icons.icon("pack:mixer", theme.TEXT_BRIGHT, 16))
        self.split.setAutoDefault(False)
        self.split.setCursor(Qt.CursorShape.PointingHandCursor)
        self.split.clicked.connect(lambda: self._leave_for(window.open_audio_split))
        self.split.hide()
        foot.addWidget(self.split)
        side.addLayout(foot)
        self.body.addWidget(right, 1)
        self.done_button = self.add_buttons("Cancel", cancel=None, close=True)
        # Plays In (the same picks as a strip's Plays In, settings "blooms"): Every Bloom, the base, or only the
        # bloom open in Build. Left out with one bloom, and on Audio File (its own settings pick its blooms).
        self.bloom = open_bloom(window)
        self.plays = QWidget()
        self.plays.setObjectName("playsIn")
        self.plays.setStyleSheet("#playsIn { background: transparent; }")
        plays = QHBoxLayout(self.plays)
        plays.setContentsMargins(0, 0, 0, 0)
        plays.setSpacing(10)
        words = QLabel(tt("Plays In"))
        words.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 700; background: transparent;")
        plays.addWidget(words)
        name = self.bloom.name if self.bloom is not None else ""
        # (Dew, build 18, D7; Petal) it starts where the Sound strip looks: This Bloom there, only this bloom here
        strips = getattr(window, "sound_strips", None)
        start = ONLY if self.bloom is not None and getattr(strips, "showing", "") == "here" else EVERY
        self.where = Segmented([(EVERY, "Every Bloom"), (ONLY, f"{tt('Only')} {_cut(name, 22)}")], start)
        if start == ONLY:
            log.info("add sound: Plays In starts on Only %s, as the Sound strip shows This Bloom", self.bloom.id)
        if self.bloom is not None:
            self.where.buttons[ONLY].setToolTip(tr("Plays only while {name} is on air", name=self.bloom.name))
        plays.addWidget(self.where)
        self.button_row.insertWidget(0, self.plays)
        self.plays.setVisible(self._can_pick_blooms())
        self._timer = QTimer(self)
        self._timer.setInterval(TICK_MS)
        self._timer.timeout.connect(self._tick)
        self.show_page(MIC)

    # Pages

    def show_page(self, key: str) -> None:
        if key == self.page:
            return
        self.page = key
        self.tiles[key].setChecked(True)
        self.title.setText(tt(NAMES[key]))
        self.count.clear()
        self.note.clear()
        self.note.show()
        self.split.setVisible(key == APPS)
        if hasattr(self, "plays"):
            self.plays.setVisible(self._can_pick_blooms())
        if key == APPS:
            self._show_apps()
        elif key == FILE:
            self._show_file()
        elif key in self._found:
            self._show_devices(key)
        else:
            self._fill([self._say(tt("Looking for Devices…"))])
            if self.isVisible():
                self._finder.start(key, self.look)
        self._listen()

    def _fill(self, widgets: list[QWidget]) -> None:
        """What the right side holds now; the page before it goes."""
        inner = QWidget()
        inner.setObjectName("soundRows")
        inner.setStyleSheet("#soundRows { background: transparent; }")
        col = QVBoxLayout(inner)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(0)  # (0.8 flat) rows on hairlines
        for widget in widgets:
            col.addWidget(widget)
        col.addStretch(1)
        self._hold(inner)

    def _hold(self, inner: QWidget) -> None:
        """The list shows `inner` (Qt lets the old one go), as tall as it is up to six rows; the sheet follows,
        its top staying put so the kinds don't jump under the pointer."""
        self.scroll.setWidget(inner)
        self.scroll.setFixedHeight(min(self.most, max(SoundRow.TALL, inner.sizeHint().height())))
        if self.isVisible():
            top = self.y()
            self.adjustSize()
            self.move(self.x(), top)
            keep_on_screen(self)

    def _say(self, words: str) -> QLabel:
        label = QLabel(words)
        label.setWordWrap(True)
        label.setStyleSheet(f"color: {theme.LABEL}; font-weight: 600; background: transparent;")
        return label

    def _listed(self, kind: str, devices: list[Device], last: bool = True) -> None:
        new = self._found.get(kind) != devices
        self._found[kind] = devices
        if self.page != kind:
            return
        if new:
            self._show_devices(kind)
        if last:  # (Windows can't look for new devices while one is being listened to)
            self._listen()

    def _show_devices(self, kind: str) -> None:
        self.rows = {}
        for device in self._found[kind]:
            row = self.rows[device.device] = SoundRow(device.name, device.small, device.tip)
            if not self._can_listen(device.device) and device.device not in self._here():
                row.meter.setToolTip(tr("Its meter moves once it's added"))
            row.added.connect(lambda d=device.device, k=kind: self._add_device(k, d))
        n = len(self._found[kind]) - 1
        self.count.setText(tt("{n} found", n=n))
        # (Petal 2026-12-23) Desktop says nothing here: Plays In below already says where it plays. (Dew D7, Petal)
        # the mic's "Meters move so you can tell..." went too: it spoke of meters that sat flat until you talked
        self.note.setText("")
        self.note.setVisible(False)
        self._fill(list(self.rows.values()))
        self._show_used()

    def _show_apps(self) -> None:
        from sprigcast.audio import split
        from sprigcast.sources.app_audio import sound_types

        self.rows = {}
        for kind in sound_types():
            if split.type_offered(self.window_.collection, kind.key):
                row = self.rows[kind.key] = SoundRow(tt(kind.name), tr(kind.hint), meter=False)
                row.added.connect(lambda k=kind.key: self._add_app(k))
        if self.rows:
            self.note.setText(tt("App Split Picks Which Apps Go Where"))
            self._fill(list(self.rows.values()))
            self._show_used()
        else:
            self._fill([self._say(tr("Put your music, voice chat or SFX apps in a channel in App Split first. Each one "
                                     "then gets its own volume and mute here."))])

    def _show_file(self) -> None:
        self.rows = {}
        drop = DropBox()
        drop.dropped.connect(lambda path: self._leave_for(lambda: self.window_._add_media(sound=True, path=path)))
        self.choose = drop.choose
        self.choose.clicked.connect(lambda: self._leave_for(lambda: self.window_._add_media(sound=True)))
        self.note.setText(tt("Plays While the Bloom You're In Is On Air"))
        self._hold(drop)

    # Adding

    def _here(self) -> dict[str, str]:
        """{device: sound id} of this page's kind already in the garden."""
        collection = self.window_.collection
        return {str(c.settings.get("device", DEFAULT) or DEFAULT): c.id for c in collection.sources
                if c.kind == self.page and not collection.device_off(c)}

    def _show_used(self) -> None:
        if self.page == APPS:
            from sprigcast.audio import split

            for key, row in self.rows.items():
                row.set_used(split.type_sound(self.window_.collection, key) is not None)
            return
        here = self._here()
        for device, row in self.rows.items():
            row.set_used(device in here)

    def _can_pick_blooms(self) -> bool:
        return (self.page != FILE and self.bloom is not None
                and len(self.window_.collection.bloom_choices()) > 1)

    def _add_device(self, kind: str, device: str) -> None:
        with self._plays_in():
            self.window_._add_audio(kind, device)
        self._added()
        self._listen()  # the garden's own reading of it now moves its meter

    def _add_app(self, key: str) -> None:
        with self._plays_in():
            self.window_._add_app_sound(key)
        self._added()

    @contextmanager
    def _plays_in(self):
        """A sound added inside sets its Plays In to the open bloom when Only <bloom> is picked; one already
        there (nothing new) keeps its own."""
        before = {c.id for c in self.window_.collection.sources}
        yield
        if self.where.value() != ONLY or not self._can_pick_blooms():
            return
        for config in self.window_.collection.sources:
            if config.id not in before:
                self.window_._set_sound_blooms(config.id, [self.bloom.id])

    def _added(self) -> None:
        self._show_used()
        self.done_button.setText(tt("Done"))  # nothing left to cancel: what you added is in

    def _leave_for(self, then: Callable[[], None]) -> None:
        self.then = then
        self.accept()

    # Meters

    def _can_listen(self, device: str) -> bool:
        allowed = any(c.kind == MIC for c in self.window_.collection.sources)
        return can_listen(self.page, device, allowed)

    def _listen(self) -> None:
        """Hear the devices of the page you're on that the garden doesn't hear already."""
        if not self.isVisible():
            return
        if self.page not in (MIC, DESKTOP) or self.page not in self._found:
            self._timer.stop()
            self.listener.stop()
            return
        here = self._here()
        self.listener.listen(self.page, [d for d in self.rows if d not in here and self._can_listen(d)])
        self._timer.start()

    def _tick(self) -> None:
        when, now = self.window_._last_levels
        fresh = time.monotonic() - when < 1.0
        heard = self.listener.levels()
        here = self._here()
        for device, row in self.rows.items():
            own = now.get(here[device]) if device in here and fresh else None
            row.meter.set_db(own[1] if own is not None else heard.get(device, QUIET_DB))

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if not self._found and self.page in (MIC, DESKTOP):
            self._finder.start(self.page, self.look)

    def done(self, result: int) -> None:
        self._timer.stop()
        self.listener.stop()
        super().done(result)


def _cut(name: str, most: int) -> str:
    return name if len(name) <= most else name[:most - 1].rstrip() + "…"


def open_bloom(window):
    """The bloom open in Build (the one a sprig was opened from while a sprig is open); None when there's none."""
    collection = window.collection
    choices = {s.id: s for s in collection.bloom_choices()}
    for scene_id in (getattr(window, "selected_scene_id", None), getattr(window, "last_bloom_id", None),
                     collection.active_scenes.get(collection.canvases[0].id) if collection.canvases else None):
        if scene_id in choices:
            return choices[scene_id]
    return None


def open_sheet(window) -> None:
    """The sheet over the main window, then what it was left for (a file to choose, App Split)."""
    from sprigcast.app.modal import modal

    sheet = AddSoundSheet(window)
    modal(sheet)
    if sheet.then is not None:
        QTimer.singleShot(0, window, sheet.then)
