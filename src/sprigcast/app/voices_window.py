"""Tools → Voices (0.8, Petal's flat drawing petal/pc-08/voices-*.png): the voice changer. Voice Store lists every
built-in voice like the plugin store; Your Voices keeps the ones you added and turns one on; Make a Voice builds
your own and shares it as a recipe.

Light: nothing here runs until a voice is on. A voice is one Voice filter on each mic (core/voices.py); the icons
are read only when this window opens (voice_icons.py). Every change saves by itself; Done closes."""

from __future__ import annotations

import json
import logging
import time
from collections import deque
from pathlib import Path
from typing import Any

from PySide6.QtCore import QSettings, QSize, Qt, QTimer
from PySide6.QtGui import QGuiApplication, QImage, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from sprigcast.app import a11y
from sprigcast.app import icons, theme, voice_icons
from sprigcast.app.rail_window import RailWindow
from sprigcast.core import voices
from sprigcast.core.lang import tr, tt

log = logging.getLogger(__name__)

ADDED = "voices/added"  # QSettings: the ids of the voices in Your Voices, as JSON
MINE = "voices/mine"  # QSettings: Make a Voice's recipe, as JSON
TRY_S = 8.0
PICK = "sleepy_sloth"  # SlothBloom Pick
TILE = 44
CELL_MIN = 250  # a cell is never narrower: fewer columns instead
CELL_H = 150  # about a cell's height: how many are in view
ROW_H = 46  # a Viewer Voices row's
SLICE_S = 0.008  # how long the ones out of view are made for before the window answers again
OWN = "voice"  # the filter kind


def _style() -> str:
    line, well = theme.PANE_LINE, theme.BG
    return (
        f"#voicePage {{ background: {theme.PANE_FILL}; border: 1px solid {line}; border-radius: 12px; }}"
        f"#voiceTop {{ background: transparent; border: none; border-bottom: 1px solid {line}; }}"
        f"#voicePick {{ background: {well}; border: none; border-bottom: 1px solid {line}; }}"
        f"#voiceBar {{ background: {theme.PANE_TITLE}; border: none; border-bottom: 1px solid {line}; }}"
        f"#voiceGrid {{ background: {line}; }}"  # the cells sit 1 px apart on it: the hairlines
        f"#voiceCell, #voiceFill {{ background: {theme.PANE_FILL}; border: none; }}"
        f"#voiceFoot {{ background: transparent; border: none; border-top: 1px solid {line}; }}"
        f"#voiceRow, #voiceHeads {{ background: transparent; border: none; border-bottom: 1px solid {line}; }}"
        f"#voiceName {{ color: {theme.TEXT_BRIGHT}; font-size: 15px; font-weight: 800; background: transparent; }}"
        f"#voiceBig {{ color: {theme.TEXT_BRIGHT}; font-size: 19px; font-weight: 900; background: transparent; }}"
        f"#voiceGroup, #voiceQuiet {{ color: {theme.MUTED}; font-size: 12px; font-weight: 700;"
        f" background: transparent; }}"
        f"#voiceEyebrow {{ color: {theme.ACCENT}; font-size: 12px; font-weight: 800; background: transparent; }}"
        f"#voiceBlurb {{ color: {theme.TEXT}; font-size: 13px; font-weight: 600; background: transparent; }}"
        f"#voiceSection {{ color: {theme.TEXT_BRIGHT}; font-size: 14px; font-weight: 800; background: transparent; }}"
        f"#voiceNow {{ color: {theme.TEXT}; font-size: 14px; font-weight: 700; background: transparent; }}"
        f"#voiceAdded {{ color: {theme.ACCENT}; font-size: 13px; font-weight: 800; background: transparent;"
        f" border: 1px solid {line}; border-radius: 14px; padding: 5px 12px; }}"
        f"QScrollArea#voiceScroll, QScrollArea#voiceScroll > QWidget > QWidget {{ background: transparent;"
        f" border: none; }}"
    )


def _label(text: str, name: str, wrap: bool = False) -> QLabel:
    label = QLabel(text)
    label.setObjectName(name)
    label.setWordWrap(wrap)
    return label


def _button(text: str, colours: str, tip: str = "") -> QPushButton:
    button = QPushButton(text)
    button.setStyleSheet(theme.SMALL_PILL_STYLE + colours)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setAutoDefault(False)
    if tip:
        button.setToolTip(tip)
    return button


PICTURES = Path(__file__).with_name("art") / "voices"  # each voice's icon in the prop finish (tools/voice_icons)
_pictures: dict[tuple, QPixmap] = {}


def picture(icon: str, size: int, ratio: float) -> QPixmap | None:
    """A voice's picture at this size for this screen (read once, then kept), or None: it has none."""
    key = (icon, size, ratio)
    if key not in _pictures:
        image = QImage(str(PICTURES / f"{icon}.webp"))
        if image.isNull():
            return None
        side = round(size * ratio)
        made = QPixmap.fromImage(image.scaled(side, side, Qt.AspectRatioMode.KeepAspectRatio,
                                              Qt.TransformationMode.SmoothTransformation))
        made.setDevicePixelRatio(ratio)
        _pictures[key] = made
    return _pictures[key]


def tile(voice: voices.Voice, size: int = TILE) -> QLabel:
    """A voice's icon: its picture (user 2026-12-24: the props' finish, real light and materials, no outline), or
    for a voice without one the pack's icon on its coloured tile."""
    from sprigcast.app import icon_pack

    label = QLabel()
    label.setFixedSize(size, size)
    label.setStyleSheet("background: transparent;")
    screen = QGuiApplication.primaryScreen()
    made = picture(voice.icon, size, float(screen.devicePixelRatio()) if screen is not None else 1.0)
    if made is None:
        voice_icons.add()
        kind = voice.color if voice.color in icon_pack.TILE and voice.color != "off" else "teal"
        made = icons.tile_icon(voice_icons.name_of(voice.icon), kind, size=size).pixmap(QSize(size, size))
    label.setPixmap(made)
    return label


def added_ids() -> list[str]:
    try:
        found = json.loads(str(QSettings().value(ADDED, "[]") or "[]"))
    except ValueError:
        found = []
    return [i for i in found if isinstance(i, str) and i in voices.BY_ID] if isinstance(found, list) else []


def my_voice() -> voices.Voice:
    return voices.from_json(str(QSettings().value(MINE, "") or ""), voices.CUSTOM)


def mic_targets(collection) -> list:
    from sprigcast.voice_actions import mic_targets as find

    return find(collection)


def voice_on(collection) -> voices.Voice | None:
    """The voice the mics have on now (the first mic's), or None: the normal voice."""
    for source in mic_targets(collection):
        for flt in source.filters:
            if flt.kind == OWN and flt.enabled:
                return voices.voice_for(flt.settings)
    return None


def voice_kept(collection) -> voices.Voice | None:
    """The voice picked, on or switched off (the switch keeps it; user 2026-12-27)."""
    for source in mic_targets(collection):
        for flt in source.filters:
            if flt.kind == OWN:
                return voices.voice_for(flt.settings)
    return None


def switch(collection, on: bool) -> bool:
    """The voice changer's on/off switch: off, your normal voice, and the voice picked is kept for the next on.
    False: no voice is picked yet."""
    found = False
    for source in mic_targets(collection):
        for flt in source.filters:
            if flt.kind == OWN and voices.voice_for(flt.settings) is not None:
                flt.enabled = bool(on)
                found = True
    if found:
        log.info("voices: switched %s", "on" if on else "off")
    return found


def turn_on(collection, voice: voices.Voice | None) -> bool:
    """This voice on every mic (None: the normal voice; the filter stays, so the next one starts without a gap).
    False: there's no mic to put it on."""
    from sprigcast.core.scene import Filter, new_filter_id

    targets = mic_targets(collection)
    for source in targets:
        flt = next((f for f in source.filters if f.kind == OWN), None)
        if flt is None:
            if voice is None:
                continue
            taken = {f.id for s in collection.sources for f in s.filters}
            flt = Filter(id=new_filter_id(taken), kind=OWN, name="Voice")
            source.filters.append(flt)
        recipe = json.dumps(voice.to_json()) if voice is not None and voice.id == voices.CUSTOM else ""
        flt.settings = {"voice": voice.id if voice is not None else "", "recipe": recipe, "resting_until": 0.0}
        flt.enabled = True
    if targets:  # (which voice was on when a log is read: PC 2026-12-27)
        log.info("voices: %s on %d mic%s", f"{voice.id} turned on" if voice is not None else "turned off",
                 len(targets), "" if len(targets) == 1 else "s")
    return bool(targets)


class VoicesWindow(RailWindow):
    TITLE = "Voices"
    ICON = "mic"
    SIZE = (1120, 720)
    PAGES = (("store", "Voice Store", ("voice_store", "teal")), ("yours", "Your Voices", ("mic", "green")),
             ("make", "Make a Voice", ("mixer", "violet")), ("viewers", "Viewer Voices", ("people", "rose")))

    def __init__(self, collection, page: str = "store", parent: QWidget | None = None, *, changed=None,
                 try_voice=None, live: bool = False):
        """changed(): saves the garden and hands it to the engine. try_voice(voice, seconds): plays it on the mics
        for a moment (voice_actions), or None where nothing can."""
        voice_icons.add()
        self.collection = collection
        self._filler: QTimer | None = None
        self.changed = changed or (lambda: None)
        self._try, self.live = try_voice, live
        self.frames: dict[str, QFrame] = {}  # every voice's place in the store
        self.cells: dict[str, _Cell] = {}  # the ones filled so far
        self._later: dict[str, deque] = {}  # page: what is still to make, a few at a time
        self._added = added_ids()
        super().__init__(page, parent)
        self.setStyleSheet(self.styleSheet() + _style())
        from sprigcast.app.card import combo
        from sprigcast.app.live_stage import Switch

        # (user 2026-12-27) the mic it is linked to, and one switch that keeps the voice picked
        self.mic = combo(14)
        self.mic.setToolTip(tr("The mic your voice changes on."))
        self.mic.setAccessibleName(tr("Mic"))
        self.mic.activated.connect(self._link)
        self.now = _label("", "voiceNow")
        self.power = Switch()
        self.power.setToolTip(tr("Voice changer on or off. Your voice stays picked."))
        self.power.setAccessibleName(tr("Voice Changer"))
        self.power.setCursor(Qt.CursorShape.PointingHandCursor)
        self.power.clicked.connect(self._power)
        self.top.addWidget(self.mic)
        self.top.addWidget(self.now)
        self.top.addWidget(self.power)
        # (Dew, build 17 trial 2: "blink: a stray window shows: QComboBox 200x34, from voices_window._fill_mics") the
        # mics go in once the box is in its row: shown before it had a parent, it was a window of its own for 49 ms
        self._fill_mics()
        self._say_now()

    # (Dew, PC build 11: the store held the window 0.7 to 0.9 s) what is in view is made at once, the rest a few at
    # a time in between, so the window answers all along ----------------------------------------------------------

    def _fill_later(self, page: str, jobs) -> None:
        """Runs these a few at a time (they replace what this page still had to make)."""
        self._later[page] = deque(jobs)
        if self._filler is None:
            self._filler = QTimer(self)
            self._filler.setInterval(0)
            self._filler.timeout.connect(self._fill_some)
        self._filler.start()

    def _fill_some(self) -> None:
        until = time.perf_counter() + SLICE_S
        for jobs in self._later.values():
            while jobs:
                jobs.popleft()()
                if time.perf_counter() > until:
                    return
        self._filler.stop()

    def _fill_cell(self, voice: voices.Voice) -> None:
        if voice.id not in self.cells:
            frame = self.frames[voice.id]
            self.cells[voice.id] = _Cell(self, voice, frame)
            frame.setMinimumHeight(0)

    def _in_view(self, high: int) -> int:
        """How many lines this high the page shows."""
        return max(1, -(-self.stack.height() // high))

    # What's on -----------------------------------------------------------------------------------------------

    def _fill_mics(self) -> None:
        from sprigcast import voice_actions

        self.mic.clear()
        self.mic.addItem(tr("Every Voice Mic"), "")
        for source in voice_actions.mics(self.collection):
            self.mic.addItem(source.name, source.id)
        self.mic.setCurrentIndex(max(0, self.mic.findData(voice_actions.linked_mic())))
        self.mic.setVisible(self.mic.count() > 2)  # one mic: nothing to pick

    def _link(self, _index: int) -> None:
        from sprigcast import voice_actions

        if voice_actions.link_mic(self.collection, str(self.mic.currentData() or "")):
            self.changed()
        self._say_now()

    def _power(self, on: bool) -> None:
        if switch(self.collection, on):
            self.changed()
        self._say_now()

    def _say_now(self) -> None:
        on, kept = voice_on(self.collection), voice_kept(self.collection)
        self.now.setText(tr("{voice} Is On", voice=tr(on.name)) if on is not None
                         else tr("{voice} Is Off", voice=tr(kept.name)) if kept is not None else tr("Normal Voice"))
        self.power.setChecked(on is not None)
        self.power.setEnabled(kept is not None)
        fill = getattr(self, "_fill_yours", None)
        if "yours" in self._built and fill is not None:
            fill()

    def use(self, voice: voices.Voice | None) -> None:
        if not turn_on(self.collection, voice) and voice is not None:
            self.now.setText(tr("Add a mic first."))
            return
        self.changed()
        self._say_now()

    def try_out(self, voice: voices.Voice) -> None:
        if self._try is None:
            return
        try:
            self._try(voice, TRY_S)
        except Exception as err:  # noqa: BLE001 (busy, or no mic: said in the title's line, never a pop-up)
            self.now.setText(str(getattr(err, "message", "") or err))
            return
        self.now.setText(tr("Trying {voice} for {seconds} seconds.", voice=tr(voice.name), seconds=int(TRY_S)))

    def add(self, voice_id: str) -> None:
        if voice_id not in self._added:
            self._added.append(voice_id)
            QSettings().setValue(ADDED, json.dumps(self._added))
        self._added_changed(voice_id)

    def remove(self, voice_id: str) -> None:
        if voice_id in self._added:
            self._added.remove(voice_id)
            QSettings().setValue(ADDED, json.dumps(self._added))
        self._added_changed(voice_id)

    def _added_changed(self, voice_id: str) -> None:
        cell = self.cells.get(voice_id)
        if cell is not None:
            cell.set_added(voice_id in self._added)
        if voice_id == PICK and getattr(self, "pick_cell", None) is not None:
            self.pick_cell.set_added(voice_id in self._added)
        if "yours" in self._built:
            self._fill_yours()

    # Voice Store ---------------------------------------------------------------------------------------------

    def page_store(self) -> QWidget:
        # Put together from the outside in: Qt works out the look of everything in a box again each time the box is
        # placed, so 60-odd voices filled first and placed after took half a second
        page = QFrame()
        page.setObjectName("voicePage")
        self._holders["store"].layout().addWidget(page)
        box = QVBoxLayout(page)
        box.setContentsMargins(1, 1, 1, 1)
        box.setSpacing(0)

        top = QFrame()
        top.setObjectName("voiceTop")
        row = QHBoxLayout(top)
        row.setContentsMargins(16, 10, 16, 10)
        row.setSpacing(10)
        self.search = QLineEdit()
        self.search.setPlaceholderText(tr("Search Voices"))
        self.search.setClearButtonEnabled(True)
        self.search.addAction(icons.icon("search", theme.LABEL, 16), QLineEdit.ActionPosition.LeadingPosition)
        a11y.name_field(self.search)  # (Dew, trial 3) its search and clear buttons named for screen readers
        self.search.setMinimumWidth(180)
        self.search.textChanged.connect(lambda _t: self._filter())
        self.group = QComboBox()
        self.group.setAccessibleName(tr("Group"))
        self.group.addItem(tr("All Groups"), "")
        for name in voices.GROUPS:
            self.group.addItem(tr(name), name)
        self.group.currentIndexChanged.connect(lambda _i: self._filter())
        self.surprise = _button(tt("Surprise Me"), theme.INFO_COLORS, tr("Tries a voice picked at random."))
        self.surprise.clicked.connect(self._surprise)
        if self._try is None:
            self.surprise.hide()
        row.addWidget(self.search, 1)
        row.addWidget(self.group)
        row.addWidget(self.surprise)
        box.addWidget(top)

        pick = voices.BY_ID.get(PICK)
        self.pick_cell = None
        if pick is not None:
            band = QFrame()
            band.setObjectName("voicePick")
            box.addWidget(band)
            self.pick_cell = _Cell(self, pick, band, big=True)

        bar = QFrame()
        bar.setObjectName("voiceBar")
        row = QHBoxLayout(bar)
        row.setContentsMargins(16, 7, 16, 7)
        self.count = _label("", "voiceSection")
        row.addWidget(self.count)
        row.addStretch(1)
        row.addWidget(_label(tr("Nothing runs until you turn one on."), "voiceQuiet"))
        box.addWidget(bar)

        self.scroll = QScrollArea()
        self.scroll.setObjectName("voiceScroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        box.addWidget(self.scroll, 1)
        inside = QWidget()
        self.scroll.setWidget(inside)
        inner = QVBoxLayout(inside)
        inner.setContentsMargins(0, 0, 0, 0)
        self.grid_holder = QWidget()
        inner.addWidget(self.grid_holder)
        inner.addStretch(1)
        self.grid_holder.setObjectName("voiceGrid")
        self.grid_holder.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.grid = QGridLayout(self.grid_holder)
        self.grid.setContentsMargins(0, 0, 0, 1)
        self.grid.setSpacing(1)
        for voice in sorted(voices.BUILT_IN, key=lambda v: v.name):
            frame = QFrame(self.grid_holder)
            frame.setObjectName("voiceCell")
            frame.setMinimumHeight(CELL_H)  # (until it's filled: the scroll bar is right from the start)
            self.frames[voice.id] = frame
        self._fills = [QFrame(self.grid_holder) for _ in range(4)]  # the empty places of the last line
        for fill in self._fills:
            fill.setObjectName("voiceFill")
        self._columns = 0
        self._filter()
        return page

    def _shown_voices(self) -> list[voices.Voice]:
        words = self.search.text().strip().casefold()
        group = self.group.currentData() or ""
        return [v for v in sorted(voices.BUILT_IN, key=lambda v: v.name)
                if (not group or v.group == group)
                and (not words or words in f"{v.name} {v.group} {v.blurb}".casefold())]

    def _filter(self) -> None:
        shown = self._shown_voices()
        self.count.setText(tr("1 Voice") if len(shown) == 1 else tr("{count} Voices", count=len(shown)))
        self._lay_out(shown)

    def _lay_out(self, shown: list | None = None) -> None:
        shown = self._shown_voices() if shown is None else shown
        columns = max(1, min(4, (self.stack.width() - 20) // CELL_MIN))
        self._columns = columns
        for frame in self.frames.values():
            self.grid.removeWidget(frame)
            frame.hide()
        for fill in self._fills:
            self.grid.removeWidget(fill)
            fill.hide()
        first = columns * self._in_view(CELL_H)
        for voice in shown[:first]:
            self._fill_cell(voice)
        rest = [v for v in [*shown[first:], *voices.BUILT_IN] if v.id not in self.cells]
        if rest:
            self._fill_later("store", [lambda v=v: self._fill_cell(v) for v in rest])
        for i, voice in enumerate(shown):
            frame = self.frames[voice.id]
            self.grid.addWidget(frame, i // columns, i % columns)
            frame.show()
        for i in range(len(shown), -(-len(shown) // columns) * columns):
            fill = self._fills[i % columns]
            self.grid.addWidget(fill, i // columns, i % columns)
            fill.show()
        for column in range(4):
            self.grid.setColumnStretch(column, 1 if column < columns else 0)

    def resizeEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        super().resizeEvent(event)
        if "store" in self._built and max(1, min(4, (self.stack.width() - 20) // CELL_MIN)) != self._columns:
            self._lay_out()

    def _surprise(self) -> None:
        import random

        self.try_out(random.choice(voices.BUILT_IN))

    # Your Voices ---------------------------------------------------------------------------------------------

    def page_yours(self) -> QWidget:
        page = QFrame()
        page.setObjectName("voicePage")
        box = QVBoxLayout(page)
        box.setContentsMargins(1, 1, 1, 1)
        box.setSpacing(0)
        bar = QFrame()
        bar.setObjectName("voiceBar")
        row = QHBoxLayout(bar)
        row.setContentsMargins(16, 7, 16, 7)
        self.yours_count = _label("", "voiceSection")
        row.addWidget(self.yours_count)
        row.addStretch(1)
        row.addWidget(_label(tr("One voice is on at a time."), "voiceQuiet"))
        box.addWidget(bar)
        self.yours_box = QVBoxLayout()
        self.yours_box.setContentsMargins(0, 0, 0, 0)
        self.yours_box.setSpacing(0)
        inside = QWidget()
        inner = QVBoxLayout(inside)
        inner.setContentsMargins(0, 0, 0, 0)
        inner.addLayout(self.yours_box)
        inner.addStretch(1)
        scroll = QScrollArea()
        scroll.setObjectName("voiceScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(inside)
        box.addWidget(scroll, 1)
        self.yours_rows: dict[str, QFrame] = {}
        self._fill_yours()
        return page

    def _fill_yours(self) -> None:
        while self.yours_box.count():
            item = self.yours_box.takeAt(0)
            if item.widget() is not None:
                item.widget().hide()
                item.widget().deleteLater()
        self.yours_rows = {}
        on = voice_on(self.collection)
        mine = my_voice()
        rows = [voices.BY_ID[i] for i in self._added] + ([mine] if mine.shifts or mine.blocks else [])
        self.yours_count.setText(tr("1 Voice") if len(rows) == 1 else tr("{count} Voices", count=len(rows)))
        if not rows:
            empty = _label(tr("Nothing here yet. Add a voice in the Voice Store."), "voiceBlurb")
            empty.setContentsMargins(16, 16, 16, 16)
            self.yours_box.addWidget(empty)
            return
        for voice in rows:
            frame = QFrame()
            frame.setObjectName("voiceRow")
            row = QHBoxLayout(frame)
            row.setContentsMargins(16, 10, 16, 10)
            row.setSpacing(12)
            row.addWidget(tile(voice))
            words = QVBoxLayout()
            words.setSpacing(1)
            words.addWidget(_label(tr(voice.name), "voiceName"))
            words.addWidget(_label(tr(voice.blurb) if voice.blurb else tr("Made by you."), "voiceBlurb"))
            row.addLayout(words, 1)
            if on is not None and on.id == voice.id:
                row.addWidget(_label(tr("On"), "voiceAdded"), 0, Qt.AlignmentFlag.AlignVCenter)
            else:
                # (Dew, build 18, G16; Petal) "Turn On" didn't say on what: it's your mic
                use = _button(tt("Use on My Mic"), theme.SAVE_COLORS, tr("Your mic sounds like this until you turn it off."))
                use.clicked.connect(lambda _c=False, v=voice: self.use(v))
                row.addWidget(use)
            if self._try is not None:
                try_it = _button(tt("Try"), theme.INFO_COLORS, self._try_tip())
                try_it.clicked.connect(lambda _c=False, v=voice: self.try_out(v))
                row.addWidget(try_it)
            gone = _button(tt("Remove"), theme.CANCEL_COLORS)
            gone.clicked.connect(lambda _c=False, v=voice: self.remove(v.id))
            row.addWidget(gone)
            if voice.id == voices.CUSTOM:  # (Petal) its place stays empty, so Turn On and Try keep their columns
                keep = gone.sizePolicy()
                keep.setRetainSizeWhenHidden(True)
                gone.setSizePolicy(keep)
                gone.hide()
            self.yours_rows[voice.id] = frame
            self.yours_box.addWidget(frame)

    def _try_tip(self) -> str:
        if self.live:
            return tr("Plays on your mic for {seconds} seconds. You're live: viewers hear it too.", seconds=int(TRY_S))
        return tr("Plays on your mic for {seconds} seconds. Turn on Monitor to hear yourself.", seconds=int(TRY_S))

    # Make a Voice --------------------------------------------------------------------------------------------

    # Viewer Voices -------------------------------------------------------------------------------------------

    def page_viewers(self) -> QWidget:
        """(user 2026-12-29, the Twitch extension's Face & Voice page) viewers put a voice on you for a while: the
        switch, how long one stays, and what each costs in Bits (0: free)."""
        from sprigcast import voice_actions, voice_viewers
        from sprigcast.app.card import combo
        from sprigcast.app.live_stage import Switch
        from sprigcast.app.view_run import number_box

        self._viewers = voice_viewers.load()
        page = QFrame()
        page.setObjectName("voicePage")
        box = QVBoxLayout(page)
        box.setContentsMargins(1, 1, 1, 1)
        box.setSpacing(0)
        bar = QFrame()
        bar.setObjectName("voiceBar")
        row = QHBoxLayout(bar)
        row.setContentsMargins(16, 7, 16, 7)
        row.setSpacing(10)
        row.addWidget(_label(tr("Viewers Change Your Voice"), "voiceSection"))
        self.viewers_on = Switch()
        self.viewers_on.setAccessibleName(tr("Viewers Change Your Voice"))
        self.viewers_on.setToolTip(tr("From your Twitch extension's Face & Voice page, and TikTok gifts.")
                                   if gifts_shown() else tr("From your Twitch extension's Face & Voice page."))
        self.viewers_on.setCursor(Qt.CursorShape.PointingHandCursor)
        self.viewers_on.setChecked(self._viewers["on"])
        self.viewers_on.clicked.connect(self._keep_viewers)
        row.addWidget(self.viewers_on)
        row.addStretch(1)
        row.addWidget(_label(tr("Stays For"), "voiceQuiet"))
        low, high, _usual = (int(n) for n in voice_actions.SECONDS)
        self.viewers_seconds = number_box(self._viewers["seconds"], low, high, 5)
        self.viewers_seconds.setAccessibleName(tr("Stays For"))
        self.viewers_seconds.valueChanged.connect(self._keep_viewers)
        row.addWidget(self.viewers_seconds)
        from sprigcast.app.card import unit_after

        row.addWidget(unit_after("s"))  # (Petal B5 21) beside the box, not in it
        box.addWidget(bar)
        inside = QWidget()
        inner = QVBoxLayout(inside)
        inner.setContentsMargins(0, 0, 0, 0)
        inner.setSpacing(0)
        self.viewer_bits: dict[str, Any] = {}
        self.viewer_gifts: dict[str, Any] = {}
        inner.addStretch(1)
        gifts = gift_choices() if gifts_shown() else []
        if gifts:  # (Petal) two boxes on a row say which is which: small heads above the first voice
            heads = QFrame()
            heads.setObjectName("voiceHeads")
            head = QHBoxLayout(heads)
            from PySide6.QtWidgets import QStyle

            bar_w = self.style().pixelMetric(QStyle.PixelMetric.PM_ScrollBarExtent)  # (the rows sit left of it)
            head.setContentsMargins(16, 6, 16 + bar_w, 0)
            head.setSpacing(12)
            head.addStretch(1)
            for words, width in ((tr("Twitch"), 124), (tt("TikTok Gift"), 150)):
                title = QLabel(words)
                title.setStyleSheet(f"color: {theme.LABEL}; font-weight: 700; background: transparent;")
                title.setFixedWidth(width)
                title.setIndent(10)  # (over the box's own words)
                head.addWidget(title)
            head.setContentsMargins(16, 6, 16 + bar_w, 6)
            box.addWidget(heads)

        def make(voice) -> None:
            frame = QFrame()
            frame.setObjectName("voiceRow")
            line = QHBoxLayout(frame)
            line.setContentsMargins(16, 6, 16, 6)
            line.setSpacing(12)
            line.addWidget(tile(voice, 32))
            line.addWidget(_label(tr(voice.name), "voiceName"))
            line.addWidget(_label(tr(voice.group), "voiceGroup"), 1)
            bits = combo(8)  # (Heather 12-29) only the prices Twitch can sell: any other left the voice off the page
            for cost in voice_viewers.PRICES:
                bits.addItem(tr("{bits} Bits", bits=cost) if cost else tr("Free"), cost)
            bits.setCurrentIndex(max(0, bits.findData(voice_viewers.price(voice.id, self._viewers))))
            bits.setAccessibleName(tr("{voice} Bits", voice=tr(voice.name)))
            bits.setFixedWidth(124)
            bits.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            bits.installEventFilter(self)  # (the wheel scrolls the list, never a price under the pointer)
            bits.activated.connect(self._keep_viewers)
            self.viewer_bits[voice.id] = bits
            line.addWidget(bits)
            if gifts:  # (user 2026-12-30) a TikTok gift that puts it on, through TikFinity (Windows only)
                line.addWidget(self._gift_box(voice, gifts))
            inner.insertWidget(inner.count() - 1, frame)  # above the stretch

        offered = voice_viewers.offered()
        first = self._in_view(ROW_H)
        for voice in offered[:first]:
            make(voice)
        self._fill_later("viewers", [lambda v=v: make(v) for v in offered[first:]])
        scroll = QScrollArea()
        scroll.setObjectName("voiceScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(inside)
        box.addWidget(scroll, 1)
        return page

    def eventFilter(self, watched, event) -> bool:  # noqa: N802 (Qt naming)
        from PySide6.QtCore import QEvent

        if event.type() == QEvent.Type.Wheel and (watched in getattr(self, "viewer_bits", {}).values()
                                                  or watched in getattr(self, "viewer_gifts", {}).values()):
            event.ignore()
            return True
        return super().eventFilter(watched, event)

    def _gift_box(self, voice, gifts: list[tuple]) -> QWidget:
        from sprigcast.app.card import SHORT_ROLE, ElideCombo, combo

        box = combo(8, ElideCombo)
        for key, label, short in gifts:
            box.addItem(label, key)
            box.setItemData(box.count() - 1, short, SHORT_ROLE)  # (Petal) closed, never a cut price
        saved = self._viewers.get("gifts", {}).get(voice.id, "")
        at = box.findData(saved)
        if at < 0 and saved:  # seen on another LIVE, or typed on another PC: it stays picked
            box.addItem(saved, saved)
            at = box.count() - 1
        box.setCurrentIndex(max(0, at))
        box.setAccessibleName(tr("{voice} TikTok Gift", voice=tr(voice.name)))
        box.setToolTip(tr("Sending this gift on TikTok puts the voice on (needs TikFinity, Tools › TikFinity)."))
        box.setFixedWidth(150)
        box.setProperty("snug", True)  # (a long gift's name ends in "…": fit_texts mustn't widen the box for it)
        box.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        box.installEventFilter(self)  # (the wheel scrolls the list, never a gift under the pointer)
        box.activated.connect(self._keep_viewers)
        self.viewer_gifts[voice.id] = box
        return box

    def _keep_viewers(self, _value=None) -> None:
        from sprigcast import voice_viewers

        usual = {"on": True, "seconds": 0, "bits": {}}  # (each voice's price before the streamer set one)
        waiting = {i: n for i, n in self._viewers["bits"].items() if i not in self.viewer_bits}  # (rows not made yet)
        gifts = {i: g for i, g in self._viewers.get("gifts", {}).items() if i not in self.viewer_gifts}
        gifts |= {i: str(box.currentData()) for i, box in self.viewer_gifts.items() if box.currentData()}
        self._viewers = {"on": self.viewers_on.isChecked(), "seconds": self.viewers_seconds.value(),
                         "bits": waiting | {i: int(box.currentData()) for i, box in self.viewer_bits.items()
                                            if int(box.currentData()) != voice_viewers.price(i, usual)},
                         "gifts": gifts}
        voice_viewers.save(self._viewers)

    def page_make(self) -> QWidget:
        page = QFrame()
        page.setObjectName("voicePage")
        box = QVBoxLayout(page)
        box.setContentsMargins(1, 1, 1, 1)
        box.setSpacing(0)
        bar = QFrame()
        bar.setObjectName("voiceBar")
        row = QHBoxLayout(bar)
        row.setContentsMargins(16, 7, 16, 7)
        row.addWidget(_label(tr("Your Own Voice"), "voiceSection"))
        row.addStretch(1)
        row.addWidget(_label(tr("A recipe holds settings only, so it is safe to share."), "voiceQuiet"))
        box.addWidget(bar)
        self._mine = my_voice()

        def line(name: str, widget: QWidget, value: QLabel | None = None) -> None:
            frame = QFrame()
            frame.setObjectName("voiceRow")
            inside = QHBoxLayout(frame)
            inside.setContentsMargins(16, 10, 16, 10)
            inside.setSpacing(12)
            label = _label(name, "voiceName")
            label.setFixedWidth(150)
            inside.addWidget(label)
            inside.addWidget(widget, 1)
            if value is not None:
                value.setFixedWidth(96)
                value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                inside.addWidget(value)
            box.addWidget(frame)

        self.start = QComboBox()
        self.start.addItem(tr("Your Normal Voice"), "")
        for voice in sorted(voices.BUILT_IN, key=lambda v: v.name):
            self.start.addItem(tr(voice.name), voice.id)
        self.start.activated.connect(self._start_from)
        line(tr("Start From"), self.start)

        def slider(low: int, high: int, value: int, name: str) -> QSlider:
            made = QSlider(Qt.Orientation.Horizontal)
            made.setRange(low, high)
            made.setValue(value)
            made.setAccessibleName(name)
            made.valueChanged.connect(lambda _v: self._made())
            return made

        self.pitch = slider(-48, 48, round(self._mine.pitch * 2), tr("Pitch"))  # half steps
        self.throat = slider(-24, 24, round(self._mine.formant * 2), tr("Throat"))
        self.keep = slider(0, 100, round(self._mine.mix * 100), tr("Keep Original"))
        self.pitch_value, self.throat_value, self.keep_value = (_label("", "voiceNow") for _ in range(3))
        line(tr("Pitch"), self.pitch, self.pitch_value)
        line(tr("Throat"), self.throat, self.throat_value)
        line(tr("Keep Original"), self.keep, self.keep_value)
        self.effects = _label("", "voiceBlurb", wrap=True)
        line(tr("Effects"), self.effects)

        box.addStretch(1)
        foot_bar = QFrame()  # (Petal) the page's foot row, under a line
        foot_bar.setObjectName("voiceFoot")
        foot = QHBoxLayout(foot_bar)
        foot.setContentsMargins(16, 12, 16, 12)
        foot.setSpacing(10)
        self.make_try = _button(tt("Try"), theme.INFO_COLORS, self._try_tip())
        self.make_try.clicked.connect(lambda: self.try_out(self._mine))
        if self._try is None:
            self.make_try.hide()
        self.make_use = _button(tt("Use on My Mic"), theme.SAVE_COLORS, tr("Your mic sounds like this until you turn it off."))
        self.make_use.clicked.connect(lambda: self.use(self._mine))
        self.copy = _button(tt("Copy Recipe"), "", tr("Copies your voice as text, to share or keep."))
        self.copy.clicked.connect(self._copy)
        self.paste = _button(tt("Paste Recipe"), "", tr("Takes a recipe someone shared with you."))
        self.paste.clicked.connect(self._paste)
        self.make_note = _label("", "voiceQuiet")
        for widget in (self.make_try, self.make_use, self.copy, self.paste):
            foot.addWidget(widget)
        foot.addWidget(self.make_note, 1)
        box.addWidget(foot_bar)
        self._show_mine()
        return page

    def _show_mine(self) -> None:
        mine = self._mine
        for bar, value in ((self.pitch, mine.pitch * 2), (self.throat, mine.formant * 2), (self.keep, mine.mix * 100)):
            bar.blockSignals(True)
            bar.setValue(round(value))
            bar.blockSignals(False)
        self._say_mine()

    def _say_mine(self) -> None:
        mine = self._mine

        def steps(value: float) -> str:
            if abs(value) < 0.01:
                return tr("No Change")
            return tr("{steps} Step", steps=f"{value:+g}") if abs(value) == 1 else tr("{steps} Steps", steps=f"{value:+g}")

        self.pitch_value.setText(steps(mine.pitch))
        self.throat_value.setText(steps(mine.formant))
        self.keep_value.setText(f"{round(mine.mix * 100)}%")
        names = [tr(b["block"].replace("_", " ").title()) for b in mine.blocks]
        self.effects.setText(" · ".join(names) if names else tr("None. Start from a voice to take its effects."))

    def _made(self) -> None:
        mine = self._mine
        mine.pitch, mine.formant, mine.mix = self.pitch.value() / 2, self.throat.value() / 2, self.keep.value() / 100
        self._keep_mine()

    def _keep_mine(self) -> None:
        QSettings().setValue(MINE, json.dumps(self._mine.to_json()))
        self._say_mine()
        on = voice_on(self.collection)
        if on is not None and on.id == voices.CUSTOM:  # it's on: the mic follows as it's shaped
            turn_on(self.collection, self._mine)
            self.changed()

    def _start_from(self, _index: int) -> None:
        base = voices.BY_ID.get(self.start.currentData() or "")
        made = voices.from_json(base.to_json() if base is not None else {}, voices.CUSTOM)
        made.name, made.group, made.icon, made.color, made.blurb = "My Own Voice", "Mine", "mic", "teal", ""
        self._mine = made
        self._show_mine()
        self._keep_mine()

    def _copy(self) -> None:
        QApplication.clipboard().setText(json.dumps(self._mine.to_json()))
        self.make_note.setText(tr("Copied."))

    def _paste(self) -> None:
        text = QApplication.clipboard().text()
        try:
            data = json.loads(text)
        except ValueError:
            data = None
        if not isinstance(data, dict) or not ({"pitch", "formant", "blocks"} & set(data)):
            self.make_note.setText(tr("That isn't a voice recipe."))
            return
        made = voices.from_json(data, voices.CUSTOM)
        made.name, made.group, made.icon, made.color, made.blurb = "My Own Voice", "Mine", "mic", "teal", ""
        self._mine = made
        self._show_mine()
        self._keep_mine()
        self.make_note.setText(tr("Pasted."))


class _Cell:
    """One voice in the store: its tile, name, group and line, with Try and Add. big: the SlothBloom Pick's band."""

    def __init__(self, window: VoicesWindow, voice: voices.Voice, frame: QFrame, big: bool = False):
        self.window, self.voice, self.frame = window, voice, frame
        frame.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.try_it = _button(tt("Try"), theme.INFO_COLORS, window._try_tip())
        self.try_it.clicked.connect(lambda: window.try_out(voice))
        if window._try is None:  # (never shown here: a button in nothing yet comes up as a window of its own)
            self.try_it.hide()
        self.add = _button(tt("Add"), theme.SAVE_COLORS, tr("Puts it in Your Voices."))
        self.add.clicked.connect(lambda: window.add(voice.id))
        self.added = _label(tr("Added"), "voiceAdded")
        name = _label(tr(voice.name), "voiceBig" if big else "voiceName")
        blurb = _label(tr(voice.blurb), "voiceBlurb", wrap=not big)
        if big:
            row = QHBoxLayout(frame)
            row.setContentsMargins(16, 12, 16, 12)
            row.setSpacing(14)
            row.addWidget(tile(voice, 56))
            words = QVBoxLayout()
            words.setSpacing(1)
            words.addWidget(_label(tr("SlothBloom Pick"), "voiceEyebrow"))
            words.addWidget(name)
            words.addWidget(blurb)
            row.addLayout(words, 1)
            for widget in (self.try_it, self.add, self.added):
                row.addWidget(widget, 0, Qt.AlignmentFlag.AlignVCenter)
        else:
            box = QVBoxLayout(frame)
            box.setContentsMargins(16, 12, 16, 12)
            box.setSpacing(8)
            head = QHBoxLayout()
            head.setSpacing(10)
            head.addWidget(tile(voice))
            words = QVBoxLayout()
            words.setSpacing(0)
            words.addWidget(name)
            words.addWidget(_label(tr(voice.group), "voiceGroup"))
            head.addLayout(words, 1)
            box.addLayout(head)
            blurb.setMinimumHeight(36)  # two lines, so every cell's buttons sit level
            blurb.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
            box.addWidget(blurb, 1)
            buttons = QHBoxLayout()
            buttons.setSpacing(8)
            for widget in (self.try_it, self.add, self.added):
                buttons.addWidget(widget)
            buttons.addStretch(1)
            box.addLayout(buttons)
        self.set_added(voice.id in window._added)

    def set_added(self, added: bool) -> None:
        self.add.setVisible(not added)
        self.added.setVisible(added)


def open_voices(window, page: str = "store") -> VoicesWindow:
    """From the main window (Tools → Voices)."""
    from sprigcast import voice_actions
    from sprigcast.app.modal import alongside

    control = getattr(window, "control", None)
    api = getattr(control, "native", None)

    def try_voice(voice, seconds: float) -> None:
        targets = voice_actions.mic_targets(window.collection)
        if not targets:
            raise RuntimeError(tr("Add a mic first."))
        voice_actions.stop(api)
        voice_actions.set_voice(api, voice, seconds, targets)

    # (user 12-27 "Voice and filter should be able to work together") beside the main window and the Filter Gallery
    card = alongside("voices", lambda: VoicesWindow(window.collection, page, window, changed=window._changed,
                                                     try_voice=try_voice if api is not None else None,
                                                     live=getattr(window, "streaming", None) is not None))
    if page and hasattr(card, "open_page") and card.isVisible():
        card.open_page(page)
    return card


def gift_choices() -> list[tuple[str, str, str]]:
    """A voice's TikTok gift list: None, then every gift TikFinity knows or was seen, by its coins:
    (key in small letters, label with its coins, the name alone)."""
    from sprigcast.chat import tikfinity

    out = [("", tt("None"), tt("None"))]
    for gift, coins in tikfinity.gift_choices():
        out.append((gift.lower(), tr("{gift} ({coins} coins)", gift=gift, coins=f"{coins:,}") if coins > 1
                    else tr("{gift} (1 coin)", gift=gift) if coins else gift, gift))
    return out


def gifts_shown() -> bool:
    """(user 2026-12-30: only the places you're connected to) the gift boxes show on Windows while TikFinity is on."""
    from sprigcast import voice_viewers

    if not voice_viewers.GIFTS_ON:
        return False
    try:
        from sprigcast.chat import tikfinity

        return tikfinity.enabled()
    except Exception:  # noqa: BLE001
        return False
