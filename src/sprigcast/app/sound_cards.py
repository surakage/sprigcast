"""Settings → Sound (Petal pc-08 settings2, user 12-29 "they look good"): the settings most people touch, on cards. The
deeper parts (every sound's own volume, App Split's apps, track names) open the Sound window, which saves by itself;
what's picked here is saved with Save or Apply, and only what was changed here is written."""

from __future__ import annotations

import logging
import math
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from PySide6.QtCore import QRectF, QSettings, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QKeySequence, QPainter
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from sprigcast.app import theme
from sprigcast.app.live_stage import Elided, Switch
from sprigcast.app.segmented import Segmented
from sprigcast.app.settings_cards import PageCards, SetCard, Tenths, Under, held, line, number
from sprigcast.core import systems
from sprigcast.core.lang import tr, tt
from sprigcast.core.scene import AUDIO_TRACKS, SceneCollection, SourceConfig

log = logging.getLogger(__name__)

METER_MS, STALE_S = 80, 0.5  # as the Sound window's Devices
READ_MS = 1000  # loudness: read once a second, only while it's on screen
DEVICE_LEAST, NAMES_MOST = 190, 150  # a device list is never narrower; its name wraps past this
WORDS_W = 130  # a line's words (an app's name) end in "…" past this


UNREAD = object()


@dataclass
class Pick:
    """One setting on the page: what's saved, what's shown, and how each is set."""

    saved: Callable[[], Any]
    shown: Callable[[], Any]
    show: Callable[[Any], None]
    save: Callable[[Any], None]
    was: Any = field(default=UNREAD)

    def load(self) -> None:
        """Show what's saved, unless it was changed here since."""
        if self.was is UNREAD or self.shown() == self.was:
            self.show(self.saved())
            self.was = self.shown()

    def keep(self) -> bool:
        now = self.shown()
        if now == self.was:
            return False
        self.save(now)
        self.was = now
        return True


def _pill(name: str, colors: str = "") -> QPushButton:
    button = QPushButton(tt(name))
    button.setStyleSheet(theme.SMALL_PILL_STYLE + colors)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setAutoDefault(False)
    return button


def _words(text: str = "") -> Elided:
    words = Elided(text)
    words.setObjectName("cardRowSay")
    words.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    words.setProperty("snug", True)  # (it ends in "…": never widened to its words)
    words.setFixedWidth(WORDS_W)
    return words


def _wide(box: QComboBox) -> QComboBox:
    """A device's list: as wide as the line has room for."""
    box.setProperty("snug", True)
    box.setMinimumWidth(DEVICE_LEAST)
    box.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
    return box


def _dot(colour: str) -> QLabel:
    dot = QLabel()
    dot.setFixedSize(10, 10)
    dot.setStyleSheet(f"background: {colour}; border-radius: 5px;")
    return dot


class LoudBar(QWidget):
    """The target's band in green on a dark track, and a tick where the sound is now."""

    LOW, HIGH = -36.0, -6.0

    def __init__(self):
        super().__init__()
        self.setFixedHeight(20)
        self.goal, self.now = -14.0, float("-inf")

    def say(self, goal: float, now: float) -> None:
        if (goal, now) != (self.goal, self.now):
            self.goal, self.now = goal, now
            self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        def x(lufs: float) -> float:
            return (min(self.HIGH, max(self.LOW, lufs)) - self.LOW) / (self.HIGH - self.LOW) * self.width()

        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        mid = self.height() / 2
        p.setBrush(QColor(theme.TRACK))
        p.drawRoundedRect(QRectF(0, mid - 4.5, self.width(), 9), 4.5, 4.5)
        p.setBrush(QColor(theme.ACCENT))
        p.drawRoundedRect(QRectF(x(self.goal - 2), mid - 4.5, x(self.goal + 2) - x(self.goal - 2), 9), 4.5, 4.5)
        if math.isfinite(self.now):
            p.setBrush(QColor(theme.TEXT_BRIGHT))
            p.drawRoundedRect(QRectF(min(self.width() - 3, max(0, x(self.now) - 1.5)), 0, 3, self.height()), 1.5, 1.5)
        p.end()


class LoudCard(SetCard):
    """How loud viewers hear you, against the loudness you aim for. The meter listens only while this shows."""

    def __init__(self, mixer: Callable[[], Any]):
        from sprigcast.app.loudness_window import target
        from sprigcast.audio.loudness import TARGET_NAMES, TARGETS, LoudnessMeter

        self.start_over, self.keep = _pill("Start Over"), _pill("Keep Open", theme.APPLY_COLORS)
        self.start_over.setToolTip(tr("Clear the reading since the meter opened, and measure from now"))
        self.keep.setToolTip(tr("Leaves the meter open in a small window beside SprigCast while you talk"))
        # (Lichen, build 13 at 1280) both pills in the head cut its line to "Nothing heard ...": Start Over sits by the
        # reading it clears, Keep Open stays in the head
        super().__init__("bars", "Loudness", "", held(self.keep))
        self.mixer, self.meter = mixer, LoudnessMeter()
        self.big = QLabel("–")
        self.big.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-size: 30px; font-weight: 900; background: transparent;")
        self.big.setToolTip(tr("LUFS, last 3 seconds"))
        self.whole = QLabel()
        self.whole.setObjectName("cardRowSay")
        unit = QLabel("LUFS")
        unit.setObjectName("cardRowSay")
        self.bar = LoudBar()
        under = QWidget()
        col = QVBoxLayout(under)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(6)
        top = QHBoxLayout()
        top.setSpacing(8)
        top.addWidget(self.big)
        top.addWidget(unit, 0, Qt.AlignmentFlag.AlignBottom)
        top.addStretch(1)
        top.addWidget(self.whole, 0, Qt.AlignmentFlag.AlignBottom)
        top.addWidget(self.start_over, 0, Qt.AlignmentFlag.AlignBottom)
        unit.setContentsMargins(0, 0, 0, 6)
        self.whole.setContentsMargins(0, 0, 0, 6)
        col.addLayout(top)
        col.addWidget(self.bar)
        reading = Under("", None, under, units=1.9)
        reading.label.hide()
        self.target = Segmented([(key, tr(f"{TARGET_NAMES[key]} {TARGETS[key]:g}")) for key in ("podcast", "youtube")],
                                target())
        self.target.picked.connect(self._aim)
        self.add(reading, line("Aim For", self.target, tip="LUFS, the way loudness is measured"))
        self.start_over.clicked.connect(self._again)
        self._timer = QTimer(self, interval=READ_MS)
        self._timer.timeout.connect(self.read)
        self.read()

    def _aim(self, key) -> None:
        from sprigcast.app.loudness_window import TARGET_KEY

        QSettings().setValue(TARGET_KEY, key)
        self.read()

    def _again(self) -> None:
        self.meter.reset()
        self.read()

    def read(self) -> None:
        from sprigcast.audio.loudness import TARGETS, target_note

        def said(lufs: float) -> str:
            return f"{lufs:.1f}" if math.isfinite(lufs) else "–"

        key = self.target.value() or "youtube"
        short, now, whole = self.meter.short_term(), self.meter.momentary(), self.meter.integrated()
        self.big.setText(said(short))
        self.whole.setText(tt("Since opened {value}", value=said(whole)))
        self.whole.setToolTip(tt("Now: {value}", value=said(now)))
        self.bar.say(TARGETS[key], short)
        reading = whole if math.isfinite(whole) else short
        level, words = target_note(reading, key)
        fact = "On target" if level == "good" else "Nothing heard yet" if level == "idle" else \
            "Too quiet" if reading < TARGETS[key] else "Too loud"
        # A reading, not something to fix here: amber words only, no warning frame round the card (that read as a
        # search's mark beside a found card: Dew, build 15)
        self.set_say(tr(fact))
        warn = level == "warning"
        if bool(self.say.property("warnWords")) != warn:
            self.say.setProperty("warnWords", warn)
            self.say.setStyleSheet(f"color: {theme.WARN};" if warn else "")
        self.head.setToolTip(tr(words))

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        mixer = self.mixer()
        if mixer is not None:
            self.meter.attach(mixer)
        self._timer.start()

    def hideEvent(self, event) -> None:  # noqa: N802
        self._timer.stop()
        self.meter.detach()
        super().hideEvent(event)


class SoundPage(PageCards):
    wanted = Signal(str)  # a page of the Sound window
    tracks_changed = Signal(list)  # Recording has the same tracks

    def __init__(self, collection: SceneCollection, recording: bool = False, levels: Callable[[], tuple] | None = None,
                 mixer: Callable[[], Any] | None = None):
        super().__init__()
        self.collection, self.recording = collection, recording
        self.levels = levels or (lambda: (0.0, {}))
        self.picks: dict[str, Pick] = {}
        self.found: dict[str, list[str]] | None = None  # the devices' names, once a worker has read them
        self.boxes: dict[str, QComboBox] = {}
        self.meters: dict[str, QWidget] = {}
        self.loud = LoudCard(mixer or (lambda: None))
        self.arrange([self._devices(), self._talk()], [self.loud, self._ducking()], [self._app_split(), self._tracks()])
        self._timer = QTimer(self, interval=METER_MS)
        self._timer.timeout.connect(self._move_meters)
        self.load()

    # Reading and saving ----------------------------------------------------------------

    def load(self) -> None:
        """What's saved now (the Sound window, My Setup and Recording change it too); a change made here stays."""
        if self._ids != [s.id for s in self._sources()]:
            self._fill_lines()
        for pick in self.picks.values():
            pick.load()
        self._say_all()

    def apply(self) -> None:
        kept = [key for key, pick in list(self.picks.items()) if pick.keep()]
        if kept:
            log.info("settings: sound saved (%s)", ", ".join(k.split(":")[0] for k in kept))
        self.load()

    def _audio(self, name: str, shown, show, to=lambda v: v, back=lambda v: v) -> Pick:
        """A pick kept in the garden's sound settings. to: as shown; back: as saved."""
        audio = self.collection.audio
        pick = self.picks[name] = Pick(lambda: to(getattr(audio, name)), shown, show,
                                       lambda v: setattr(audio, name, back(v)))
        return pick

    # Devices ---------------------------------------------------------------------------

    def _sources(self) -> list[SourceConfig]:
        ids = self.collection.global_device_ids()
        return [s for s in self.collection.sources if s.id in ids]

    def _devices(self) -> SetCard:
        from sprigcast.app.card import ElideCombo

        card = self.devices = SetCard("mic", "Devices")
        self.listen = _wide(ElideCombo())
        self.same = Switch()
        self.all_sounds = _pill("Open")
        self.all_sounds.clicked.connect(lambda: self.wanted.emit("sounds"))
        self._ids: list[str] = []
        self._device_lines: list = []
        self.same_line = line("Same in Every Bloom", self.same, tip="Off: they stay closed and leave the Sound list; "
                                                                    "add your own in Build › + Add")
        self.listen_line = line("Listen Through", self.listen, tip="Sounds with Monitor On or Only play here")
        card.add(self.listen_line, self.same_line,
                 line("All Sounds", self.all_sounds, tip="Volume, balance and delay of every sound"))
        self.same.toggled.connect(self._say_devices)
        self._audio("global_devices", self.same.isChecked, self.same.setChecked)
        self._fill_box(self.listen, "playback", self.collection.audio.monitor_device)
        self._audio("monitor_device", lambda: self.listen.currentData() or "",
                    lambda v: self._fill_box(self.listen, "playback", v))
        self._fill_lines()
        return card

    def _fill_lines(self) -> None:
        """A line for each device every bloom shares: its list over its level."""
        from sprigcast.app.audio_page import LevelDots
        from sprigcast.app.card import ElideCombo

        card = self.devices
        for row in self._device_lines:
            card.rows.remove(row)
            card.rows_box.removeWidget(row)
            row.hide()
            row.deleteLater()
        for key in [k for k in self.picks if k.startswith("device:")]:
            del self.picks[key]
        self._device_lines, self.boxes, self.meters = [], {}, {}
        sources = self._sources()
        self._ids = [s.id for s in sources]
        for at, source in enumerate(sources):
            box = self.boxes[source.id] = _wide(ElideCombo())
            meter = self.meters[source.id] = LevelDots()
            row = Under("Desktop Sound" if source.kind == "audio_output" else "Mic", box, meter)
            self._device_lines.append(row)
            card.add(row, at=at)
            now = str(source.settings.get("device", "default") or "default")
            self._fill_box(box, source.kind, now)
            pick = self.picks["device:" + source.id] = Pick(
                lambda s=source: str(s.settings.get("device", "default") or "default"), box.currentData,
                lambda v, b=box, k=source.kind: self._fill_box(b, k, v), lambda v, s=source: self._set_device(s, v))
            pick.was = now
        self.same_line.setVisible(bool(sources))
        self._even_lists()
        self._later()

    def _even_lists(self) -> None:
        """The device lists take the room beside the longest of their names, so they start on one line."""
        rows = [self.listen_line, *self._device_lines]
        for row in rows:
            row.label.ensurePolished()
        words = max(row.label.fontMetrics().horizontalAdvance(row.label.text()) for row in rows) + 4
        for row in rows:
            row.label.setFixedWidth(min(words, NAMES_MOST))

    def _fill_box(self, box: QComboBox, kind: str, now: str) -> None:
        from sprigcast.app.audio_page import NO_DEVICE, nice_device_name

        found = self.found or {}
        names = found.get(kind, found.get("audio_output", []) if kind == "playback" else [])
        box.blockSignals(True)
        box.clear()
        if kind == "playback":
            box.addItem(tt(systems.default_device_label()), "")
        else:
            box.addItem(tr("None"), NO_DEVICE)  # takes the sound away on Save
            box.addItem(tt(systems.default_device_label(kind)), "default")
        for name in names:
            box.addItem(nice_device_name(name), name)
        if box.findData(now) < 0:
            words = nice_device_name(now)
            box.addItem(tr("{current} (not connected)", current=words) if self.found is not None else words, now)
        box.setCurrentIndex(box.findData(now))
        box.blockSignals(False)

    def _set_device(self, source: SourceConfig, device: str) -> None:
        from sprigcast.app.audio_page import NO_DEVICE, set_device

        audio = self.collection.audio
        if audio.global_sources is None:  # pin them before one leaves
            audio.global_sources = self.collection.global_device_ids()
        if device == NO_DEVICE:
            audio.global_sources = [i for i in audio.global_sources if i != source.id]
            self.collection.remove_source_if_unused(source.id, sounds_too=True)
        else:
            set_device(source, device)

    def _find_devices(self) -> None:
        """Their names, read on a worker from the last look (no rescan: that restarts the sound system)."""
        from sprigcast.core import workers

        def scan() -> dict[str, list[str]]:
            from sprigcast.sources.audio import list_audio_devices

            found = {"audio_input": [d.name for d in list_audio_devices(loopback=False, rescan=False)],
                     "audio_output": [d.name for d in list_audio_devices(loopback=True, rescan=False)]}
            if not systems.is_windows():  # a Mac's or Linux's speakers aren't its desktop sound list
                from sprigcast.sources.audio import list_playback_devices

                found["playback"] = list_playback_devices()
            return found

        asked = workers.run(scan, name="settings-sound-devices")

        def look() -> None:
            if not asked.done():
                QTimer.singleShot(100, self, look)
                return
            try:
                self.found = asked.result()
            except Exception:  # noqa: BLE001 (no sound system: the lists stay as they are)
                log.debug("settings: sound devices not read", exc_info=True)
                self.found = {}
            for source in self._sources():
                if source.id in self.boxes and not self.boxes[source.id].view().isVisible():
                    self._fill_box(self.boxes[source.id], source.kind, self.boxes[source.id].currentData())
            self._fill_box(self.listen, "playback", self.listen.currentData() or "")

        look()

    def _say_devices(self, *_args) -> None:
        on = self.same.isChecked()
        for row in self._device_lines:
            row.setEnabled(on)

    def _move_meters(self) -> None:
        try:
            at, levels = self.levels()
        except Exception:  # noqa: BLE001 (a meter is never in the way of Settings)
            at, levels = 0.0, {}
        fresh = time.monotonic() - at < STALE_S
        for source_id, meter in self.meters.items():
            meter.set_db(levels[source_id][1] if fresh and source_id in levels else -120.0)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._even_lists()  # (its names have the page's font now)
        self.load()
        if self.found is None:
            self._find_devices()
        self._timer.start()

    def hideEvent(self, event) -> None:  # noqa: N802
        self._timer.stop()
        super().hideEvent(event)

    # Talk key --------------------------------------------------------------------------

    def _talk(self) -> SetCard:
        from sprigcast.app.audio_page import KeyBox

        card = SetCard("keyboard", "Talk Key")
        audio = self.collection.audio
        self.push_mode = Segmented([("off", "Off"), ("talk", "Push to talk"), ("mute", "Push to mute")], audio.push_mode)
        self.push_key = KeyBox(QKeySequence(audio.push_key))
        self.push_key.setFixedWidth(130)
        self.push_wait = number(audio.push_release_ms, 0, 2000, "Let go after")
        self.push_line = line("Mic", self.push_mode)
        self.key_line = line("Key", self.push_key, tip="Click, press the key to hold, then Enter")
        self.wait_line = line("Let Go After", held(self.push_wait, "ms"),
                              tip="Letting go counts this much later, so the end of a word isn't cut off")
        card.add(self.push_line, self.key_line, self.wait_line)
        self.push_mode.picked.connect(self._say_talk)
        self.push_key.keySequenceChanged.connect(self._say_talk)
        self._audio("push_mode", lambda: self.push_mode.value() or "off", self.push_mode.set_value)
        self._audio("push_key", self._key_text, lambda v: self.push_key.setKeySequence(QKeySequence(v)))
        self._audio("push_release_ms", self.push_wait.value, self.push_wait.setValue, int, int)
        return card

    def _key_text(self) -> str:
        return self.push_key.keySequence().toString(QKeySequence.SequenceFormat.PortableText)

    def _say_talk(self, *_args) -> None:
        """The key and Let Go After are for when it's on; an amber line says what's wrong with the key."""
        from sprigcast.app import hotkeys

        audio = self.collection.audio
        mic = audio.push_mic(self.collection)
        source = self.collection.source(mic) if mic else None
        self.push_mode.setEnabled(source is not None)
        self.push_line.setToolTip(tr("Holds {name}", name=source.name) if source is not None else tr("Add a mic first"))
        self.push_mode.setToolTip(self.push_line.toolTip())
        on = self.push_mode.value() != "off"
        self.key_line.setEnabled(on)
        self.wait_line.setEnabled(on)
        key = self._key_text()
        used = key and any(combo == key for combo in (self.collection.hotkeys or {}).values())
        note = ("Pick a key" if on and not key else hotkeys.taken_by(key) if key and hotkeys.taken_by(key) else
                "A hotkey uses this key too" if used else "")
        self.key_line.set_sub(tr(note) if note else "", need=True)

    # Ducking ---------------------------------------------------------------------------

    def _ducking(self) -> SetCard:
        self.duck_on = Switch()
        self.duck_on.setAccessibleName(tr("Lower other sounds while I talk"))
        card = self.duck = SetCard("sound", "Ducking", tr("Other sounds drop while you talk"), self.duck_on)
        self.duck_by = number(14, 1, 60, "Lower by")
        self.duck_pick_up = Segmented([(-50.0, "High"), (-38.0, "Normal"), (-28.0, "Low")])
        self.duck_wait = number(400, 0, 5000, "Wait before")
        self.duck_down = number(250, 0, 5000, "Fade down")
        self.duck_back = number(9, 0, 100, "Come back after", box=Tenths(), width=56)
        self.duck_who = _words()
        self.duck_who.setMinimumWidth(40)
        self.duck_who.setMaximumWidth(260)
        self.duck_choose = _pill("Choose")
        self.duck_choose.clicked.connect(lambda: self.wanted.emit("ducking"))
        who = line("Turn Down", self.duck_choose, tip="These go quieter while a Priority sound talks")
        who.layout().insertWidget(who.layout().indexOf(self.duck_choose), self.duck_who, 1)
        card.add(line("Lower By", held(self.duck_by, "dB"), tip="How far the other sounds go down while you talk"),
                 line("Mic Pickup", self.duck_pick_up,
                      tip="High reacts to quiet speech. Lower it if background noise sets it off."),
                 line("Wait Before", held(self.duck_wait, "ms"),
                      tip="How long to wait after you stop talking, so it doesn't bounce between words"),
                 line("Fade Down", held(self.duck_down, "ms"),
                      tip="How quickly the other sounds go down once you start talking"),
                 line("Come Back After", held(self.duck_back, "s"),
                      tip="How slowly the other sounds come back up after you stop"),
                 who)
        self.duck_on.toggled.connect(self._say_duck)
        self._audio("ducking", self.duck_on.isChecked, self.duck_on.setChecked, bool)
        self._audio("duck_amount_db", self.duck_by.value, self.duck_by.setValue, lambda v: round(-v), lambda v: -float(v))
        self._audio("duck_threshold_db", self.duck_pick_up.value, self.duck_pick_up.set_value,
                    lambda v: float(v) if float(v) in (-50.0, -38.0, -28.0) else None, float)
        for name, box, scale in (("duck_hold_ms", self.duck_wait, 1), ("duck_attack_ms", self.duck_down, 1),
                                 ("duck_release_ms", self.duck_back, 100)):
            self._audio(name, box.value, box.setValue, lambda v, k=scale: round(v / k), lambda v, k=scale: float(v * k))
        return card

    def _say_duck(self, *_args) -> None:
        from sprigcast.app.audio_page import duck_role
        from sprigcast.audio.split import has_sound

        c, on = self.collection, self.duck_on.isChecked()
        self.duck.hold(not on)
        sounds = [s for s in c.sources if has_sound(c, s) and not c.device_off(s)]
        names = [s.name for s in sounds if duck_role(s) == "down"]
        self.duck_who.setText((names[0] + (f" + {len(names) - 1}" if len(names) > 1 else "")) if names else tr("None"))
        self.duck_who.setToolTip(", ".join(names))
        mics = [s for s in sounds if s.kind == "audio_input" and self._is_voice(s)]
        lost = on and bool(mics) and not any(duck_role(s) == "voice" for s in mics)
        self.duck.set_say(tr("Your mic isn't in Priority") if lost else tr("Other sounds drop while you talk"), lost)

    @staticmethod
    def _is_voice(source: SourceConfig) -> bool:
        from sprigcast.app.audio_page import AudioPage

        return AudioPage._type_of(source) == "Voice"

    # App Split -------------------------------------------------------------------------

    def _app_split(self) -> SetCard:
        from sprigcast.app.app_split_page import WHERE, WHERE_TIPS
        from sprigcast.app.sound_card import group_dot_colour
        from sprigcast.audio import split

        c = self.collection
        self.split_on = Switch()
        self.split_on.setAccessibleName(tr("App Split on"))
        self.split_on.setToolTip(tr("App Split on or off. Off: every app plays through desktop sound again"))
        card = self.split = SetCard("appsound", "App Split", tr("Each app on its own"), self.split_on)
        card.leads_on("Put apps in each channel, and set their volumes")
        card.opened.connect(lambda: self.wanted.emit("split"))
        self.channels: dict[str, Segmented] = {}
        self.channel_apps: dict[str, Elided] = {}
        self.picks["split_on"] = Pick(lambda: split.split_enabled(c), self.split_on.isChecked, self.split_on.setChecked,
                                      lambda v: split.set_split_on(c, v))
        for channel in split.split_channels(c):
            where = self.channels[channel.name] = Segmented([(k, words) for k, words in WHERE], channel.mode)
            where.setAccessibleName(tr("Who hears {name}", name=channel.name))
            for key, button in where.buttons.items():
                button.setToolTip(tr(WHERE_TIPS[key]))
            apps = self.channel_apps[channel.name] = _words()
            apps.setMinimumWidth(48)
            apps.setMaximumWidth(260)
            row = line(channel.name, where, lead=_dot(group_dot_colour(channel.name)))
            row.layout().insertWidget(row.layout().indexOf(where), apps, 1)  # (what's in it takes the room left)
            card.add(row)
            self.picks["split:" + channel.name] = Pick(
                lambda n=channel.name: next((ch.mode for ch in split.split_channels(c) if ch.name == n), "stream"),
                where.value, where.set_value, lambda v, n=channel.name: split.set_mode(c, n, v))
        self.split_on.toggled.connect(self._say_split)
        return card

    def _say_split(self, *_args) -> None:
        from sprigcast.app.app_split_page import app_name, short_device
        from sprigcast.audio import split

        self.split.hold(not self.split_on.isChecked())
        for channel in split.split_channels(self.collection):
            words = self.channel_apps.get(channel.name)
            if words is None:
                continue
            held_here = [app_name(a) for a in channel.apps] + [short_device(d) for d in channel.devices] + list(channel.others)
            words.setText(", ".join(held_here) or tr("No app"))
            words.setToolTip(", ".join(held_here))
            self.channels[channel.name].setEnabled(bool(held_here))

    # Tracks ----------------------------------------------------------------------------

    def _tracks(self) -> SetCard:
        from sprigcast.app.audio_page import TRACK_TIPS

        card = self.tracks = SetCard("mixer", "Tracks", tr("In your recordings"))
        card.leads_on("Name the tracks, and pick what's on each")
        card.opened.connect(lambda: self.wanted.emit("tracks"))
        self.track_on: list[Switch] = []
        self.track_lines = []
        for n in range(1, len(AUDIO_TRACKS) + 1):
            keep = Switch()
            keep.setEnabled(not self.recording)
            keep.toggled.connect(lambda on, k=keep: self._track_flipped(k, on))
            row = line(f"Track {n}", keep, tip=TRACK_TIPS[n - 1], say=" ")
            self.track_on.append(keep)
            self.track_lines.append(row)
            card.add(row)
        rec = self.collection.recording

        def save(kept: list[int]) -> None:
            rec.audio_tracks = list(kept)
            rec.voice_track = 3 in kept

        self.picks["tracks"] = Pick(lambda: sorted(rec.audio_tracks), self.tracks_kept, self.show_tracks, save)
        return card

    def tracks_kept(self) -> list[int]:
        return [n for n, keep in enumerate(self.track_on, 1) if keep.isChecked()]

    def show_tracks(self, kept: list[int]) -> None:
        for n, keep in enumerate(self.track_on, 1):
            keep.blockSignals(True)
            keep.setChecked(n in kept)
            keep.blockSignals(False)
            keep.update()

    def _track_flipped(self, keep: Switch, on: bool) -> None:
        if not on and not self.tracks_kept():
            keep.setChecked(True)  # the last one stays on: a recording always has sound
            return
        self.tracks_changed.emit(self.tracks_kept())

    def _say_tracks(self) -> None:
        from sprigcast.app.audio_page import has_sound, on_track
        from sprigcast.app.track_picker import track_label

        c = self.collection
        for n, row in enumerate(self.track_lines, 1):
            names = [s.name for s in c.sources if has_sound(s) and not c.device_off(s) and on_track(s, n)]
            row.label.setText(track_label(c, n))
            row.set_say(tr("Empty") if not names else names[0] if len(names) == 1 and len(names[0]) < 20 else
                        tr("1 sound") if len(names) == 1 else tr("{n} sounds", n=len(names)))
            row.say.setToolTip(", ".join(names))

    def _say_all(self) -> None:
        self._say_devices()
        self._say_talk()
        self._say_duck()
        self._say_split()
        self._say_tracks()
