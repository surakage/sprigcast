"""Live's Sound card: sounds in groups, showing only what's playing, with a Tune page per sound.

    Sound                         Edit
    ● Voice            1     [Mute]
    ▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬
      Mic                    −6 dB
      ▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬
    ● SFX              6     [Mute]
      ...
      5 quiet ▸

A group's meter is its loudest sound. A sound shows under its group while it is playing (and for a
few seconds after), when it is pinned, or when it is muted (so a muted mic is never forgotten);
the rest fold into "N quiet". Edit shows every sound. Clicking a sound opens its Tune page:
volume, left/right, mono, delay, listeners, filters, group, pin and ducking.
"""

from __future__ import annotations

import logging
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field

from PySide6.QtCore import QPoint, QPointF, QRectF, QSettings, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QCheckBox,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QSlider,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from sprigcast.app import icons, theme
from sprigcast.app.menu_look import V1Menu
from sprigcast.app.card import field_label
from sprigcast.app.live_stage import Elided, Switch, ThinMeter, heading
from sprigcast.app.modal import modal
from sprigcast.app.segmented import Segmented
from sprigcast.core.lang import tr, tt

# Sound types (the Sound card's groups and Build's Type filter). You can add, rename, recolor and remove them;
# they're kept in the garden (AudioSettings.sound_types). These lists change in place, so every importer sees it.
TYPE_COLORS = theme.type_colors()  # by key; the color-blind preset has its own set (see theme.TYPE_COLOR_SETS)
GROUPS: list[str] = ["Game", "Music", "Other", "Plugins", "SFX", "TTS", "Voice", "Web Pages"]  # always A to Z
_GROUP_KEYS: dict[str, str] = dict(zip(GROUPS, ("blue", "violet", "gray", "brown", "yellow", "orange", "green", "teal"),
                                     strict=True))  # each type's color by key, so a new theme can draw it again
GROUP_COLOURS: dict[str, str] = {name: TYPE_COLORS[key] for name, key in _GROUP_KEYS.items()}


def restyle_refresh() -> None:
    """A new theme on Apply (restyle.py): each type's color worked out again for it. Its colors can't be mapped
    one for one (Dark's blue type is also its info blue; Light gives the two different blues)."""
    TYPE_COLORS.clear()
    TYPE_COLORS.update(theme.type_colors())
    GROUP_COLOURS.update({name: TYPE_COLORS.get(key, TYPE_COLORS["gray"]) for name, key in _GROUP_KEYS.items()
                          if name in GROUP_COLOURS})


def group_dot_colour(group: str) -> str:
    return theme.ink_on(GROUP_COLOURS.get(group, TYPE_COLORS["gray"]), theme.CARD, theme.INK_DOT)


def use_types(types: list[dict] | None) -> bool:
    """Take the garden's sound types ({"name", "color"} each, in order). True when they changed."""
    names, colours, keys = [], {}, {}
    for t in types or ():
        name = str(t.get("name", "")).strip()
        if name and name not in colours:
            names.append(name)
            key = str(t.get("color", ""))
            keys[name] = key if key in TYPE_COLORS else "gray"
            colours[name] = TYPE_COLORS[keys[name]]
    if not names:
        return False  # a garden with none keeps what's shown
    names.sort(key=str.casefold)  # listed A to Z everywhere
    _GROUP_KEYS.update(keys)
    if names == GROUPS and colours == GROUP_COLOURS:
        return False
    GROUPS[:] = names
    GROUP_COLOURS.clear()
    GROUP_COLOURS.update(colours)
    return True


def type_of(group: str | None) -> str:
    """A sound's type; one whose type was removed (or never existed) shows under Other (or the last one)."""
    if group in GROUP_COLOURS:
        return group
    return "Other" if "Other" in GROUP_COLOURS else GROUPS[-1]
MAIN_KEY = "live/sound_main_types"  # the types kept out on Live; the rest wait under More (user 2026-12-04)
MAIN_DEFAULT = ("Voice", "Game")
HEARD_DB = -42.0  # a peak above this counts as playing (hiss and room noise stay below it)
LINGER_S = 4.0  # a sound stays listed this long after it goes quiet
CHIP_STYLE = theme.button_style(11, "3px 11px", extra="min-height: 16px; font-size: 11px;")
MUTED_CHIP_STYLE = CHIP_STYLE + f"QPushButton {{ background: {theme.LIVE}; color: #ffffff; border-color: {theme.LIVE_EDGE}; }}"


def auto_group(name: str, kind: str) -> str:
    """Where a sound goes until you move it: mics are Voice; names hint at the rest (audio/split.py, shared with
    Tools > Sound > App Split so both put a sound in the same type)."""
    from sprigcast.audio.split import auto_group as shared

    return shared(name, kind)


@dataclass
class Sound:
    id: str
    name: str
    muted: bool = False
    group: str = "Other"
    pinned: bool = False
    volume_db: float = 0.0
    monitor: bool | str = False  # False: stream only; True: me + stream; "only": just me
    mono: bool = False
    balance: float = 0.0
    delay_ms: int = 0
    voice: bool = False
    filters: list[str] = field(default_factory=list)
    can_monitor: bool = True
    tracks: tuple[str, ...] = ("stream", "recording", "clips")  # the named tracks it goes to
    apps: str | None = None  # where it comes from: its apps, device or file; None when there's nothing to change
    desktop: bool = False  # a page whose sound plays on desktop audio: SprigCast can't mix or measure it
    device: str | None = None  # a mic's or desktop sound's device ("default" or its name); None for other sounds
    music: bool = False  # (creator list M1) Music Mode: stereo, no speech filters, never leads ducking
    low_delay: bool | None = None  # (creator list M3) heard straight from its capture while monitored; None: a sound
    #                                that can't (only mics and instruments can)
    leaf_files: tuple = ()  # (leaf id, leaf name, goes in) per leaf that records on its own (Leaf Record)
    split: str | None = None  # the App Split channel that sets who hears it (Stream/Both/Me), while Split is on


def note_text(sound: Sound) -> str:
    """A sound row's note: muted, on desktop, or its volume (Dew's sweep 45: 0 dB too, so every row says it)."""
    if sound.muted:
        return "muted"
    if sound.desktop:
        return "on desktop"
    return f"{sound.volume_db:+.0f} dB" if round(sound.volume_db) else "0 dB"


class VolumeMeter(ThinMeter):
    """A sound row's level bar with a volume knob on it: drag the knob (or anywhere on the bar) to set
    the volume right there, double-click for 0 dB. The bar still shows how loud it is."""

    LOW, HIGH = -60, 12  # the Tune page's range

    def __init__(self, db: float, changed: Callable[[float], None]):
        super().__init__()
        self.db = db
        self.changed = changed
        self.setFixedHeight(14)
        self.setCursor(Qt.CursorShape.SizeHorCursor)
        self.setToolTip(tr("Drag to set the volume (double-click: 0 dB)"))

    def _x(self) -> float:
        span = self.width() - 12
        return 6 + span * (self.db - self.LOW) / (self.HIGH - self.LOW)

    def _set_from(self, x: float) -> None:
        span = max(1, self.width() - 12)
        db = round(self.LOW + (x - 6) / span * (self.HIGH - self.LOW))
        db = max(self.LOW, min(self.HIGH, 0 if abs(db) <= 1 else db))  # 0 dB is easy to land on
        if db != self.db:
            self.db = db
            self.update()
            self.changed(float(db))

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._set_from(event.position().x())
        event.accept()  # not the row's click (that opens Tune)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if event.buttons() & Qt.MouseButton.LeftButton:
            self._set_from(event.position().x())
        event.accept()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        event.accept()

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        if self.db != 0:
            self.db = 0
            self.update()
            self.changed(0.0)
        event.accept()

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        bar = QRectF(0, self.height() / 2 - 2, self.width(), 4)
        p.setBrush(QColor(theme.TRACK))
        p.drawRoundedRect(bar, 2, 2)
        if self.level > 0 and not self.muted:
            colour = self.colour or theme.ACCENT
            if self.level >= theme.CLIP_LEVEL:
                colour = theme.LIVE
            p.setBrush(QColor(colour))
            p.drawRoundedRect(QRectF(0, bar.top(), max(4.0, bar.width() * self.level), 4), 2, 2)
        p.setBrush(QColor(theme.TEXT_BRIGHT if not self.muted else theme.MUTED))
        p.setPen(QPen(QColor(self.colour or theme.ACCENT), 2))
        p.drawEllipse(QPointF(self._x(), self.height() / 2), 5, 5)
        p.end()


class ClickRow(QWidget):
    """A sound's row: name, volume and a thin meter; a click opens its Tune page."""

    clicked = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        from sprigcast.app import a11y

        a11y.clickable(self, "", self.click)  # named by its tool tip, or by the caller

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit()
        super().mouseReleaseEvent(event)

    def click(self) -> None:
        self.clicked.emit()


MUTE_SIZE = 30  # the round speaker at the end of each sound type's line
NAME_WIDTH = 64  # a type's name before its bar, so the bars line up


def _name_width(name: QLabel) -> None:
    """A type's name: at least NAME_WIDTH, else as wide as its words once styled. A fixed width measured before
    the label was polished cut the last letter of "Web Pages" on Ubuntu (Lichen, build 19), even maximized."""
    name.setMinimumWidth(NAME_WIDTH)
    name.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Preferred)
METER_LEAST = 48


def _chip(text: str, style: str = CHIP_STYLE, checkable: bool = False) -> QPushButton:
    b = QPushButton(tt(text))
    b.setStyleSheet(style)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    b.setCheckable(checkable)
    return b



def _value_label(text: str) -> QLabel:
    label = QLabel(tr(text))
    label.setStyleSheet(f"color: {theme.LABEL}; background: transparent; font-weight: 600;")
    return label


GOES_STYLE = (f"QPushButton#goesPill {{ background: {theme.RAISED}; color: {theme.LABEL}; border: none;"
              " border-radius: 11px; min-height: 22px; max-height: 22px; padding: 0px 10px; font-weight: 600; }"
              f"QPushButton#goesPill:hover {{ background: {theme.RAISED_HOVER}; }}"
              f"QPushButton#goesPill:checked {{ background: {theme.SELECT_BG}; color: {theme.SELECT_TEXT}; }}"
              f"QPushButton#goesPill:disabled {{ color: {theme.EDGE_STRONG}; }}")  # as Tools → Sound's pills


def _muted_label(text: str) -> QLabel:
    label = QLabel(tr(text))
    label.setStyleSheet(f"color: {theme.MUTED}; background: transparent;")
    return label


class SoundCard(QWidget):
    """on_change(source_id, {setting: value}); on_filters(source_id) opens that sound's filters."""

    def __init__(self, on_change: Callable[[str, dict], None], on_filters: Callable[[str], None],
                 on_mic_first: Callable[[bool], None] | None = None):
        super().__init__()
        self.on_change, self.on_filters = on_change, on_filters
        self.on_settings: Callable[[], None] | None = None  # opens Tools → Sound → Sounds
        self.on_rename: Callable[[str], None] | None = None  # renames a sound (the pop-up's pencil)
        self.on_menu: Callable[[str, object], None] | None = None  # a sound's right-click menu (sound id, where)
        self.on_apps: Callable[[str], None] | None = None  # changes where a sound comes from (Source → Change)
        # a sound file's own settings for its one window (main_window._sound_file_parts): (parts, on_file) or None
        self.file_parts_for: Callable[[str], tuple | None] | None = None
        # a mic's or desktop sound's Source drop-down: its devices (names, labels), and the one picked
        self.devices: Callable[[str], tuple[list[str], list[str]] | None] | None = None
        self.on_device: Callable[[str, str], None] | None = None
        self.sounds: dict[str, Sound] = {}
        self.editing = False
        self.heard: dict[str, float] = {}
        self.open_groups: set[str] = set()  # groups showing their sounds
        self.more_open = False  # the More line's types are showing
        self.rest: list[str] = []  # the types under More just now (empty: every type is out)
        self._more: dict | None = None
        self.meters: dict[str, ThinMeter] = {}
        self.notes: dict[str, QLabel] = {}  # each sound row's "+3 dB" / "muted"
        self.group_meters: dict[str, ThinMeter] = {}
        self.rows: dict[str, QWidget] = {}
        self.parts: dict[str, dict] = {}
        self.tuning: str | None = None
        self.names: dict[str, QLabel] = {}
        self._muted_shown: dict[str, bool] = {}
        self._shape: tuple | None = None
        self._lit: dict[str, tuple] = {}

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        self.pages = QStackedWidget()
        root.addWidget(self.pages)

        # Page 0: the groups.
        overview = QWidget()
        col = self._overview_col = QVBoxLayout(overview)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(10)
        top = QHBoxLayout()
        top.addWidget(heading(tr("Sound")), 1)
        self.edit = QPushButton(tt("Edit"))
        self.edit.setStyleSheet(theme.LINK_STYLE)
        self.edit.setCursor(Qt.CursorShape.PointingHandCursor)
        self.edit.setToolTip(tr("Show every sound, ready to tune"))
        theme.edit_icon(self.edit)  # (after its tooltip: Done swaps in while editing)
        self.edit.clicked.connect(lambda: self.set_editing(not self.editing))
        top.addWidget(self.edit)
        self.settings = QPushButton()
        # (user 2026-12-04) a tile like Edit beside it, in Settings orange
        self.settings.setIcon(icons.tile_icon("gear", theme.TOOL_TILES["settings"], theme.EDIT_TILE))
        self.settings.setIconSize(QSize(theme.EDIT_TILE, theme.EDIT_TILE))
        self.settings.setStyleSheet(theme.bare_icon_style(theme.EDIT_TILE))
        self.settings.setFixedSize(theme.EDIT_TILE + 4, theme.EDIT_TILE + 4)
        self.settings.setAccessibleName(tt("Sound Settings"))
        self.settings.setCursor(Qt.CursorShape.PointingHandCursor)
        self.settings.setToolTip(tr("Every sound in one table: volume, mono, balance, sync offset, tracks"))
        self.settings.clicked.connect(lambda: self.on_settings and self.on_settings())
        top.addWidget(self.settings)
        col.addLayout(top)
        first = QHBoxLayout()
        first.setSpacing(10)
        label = QLabel(tt("Ducking"))
        label.setStyleSheet(f"color: {theme.TEXT}; background: transparent; font-weight: 800;")
        self.mic_first = Switch()
        self.mic_first.setToolTip(tr("Ducking: while your mic is talking, every other sound glides down, "
                                  "then back up when you stop"))
        self.mic_first.toggled.connect(lambda on: (on_mic_first or (lambda _on: None))(on))
        first.addWidget(label)
        first.addStretch(1)  # (what it does is the switch's tooltip: no helper text, Version 1)
        first.addWidget(self.mic_first)
        col.addLayout(first)
        self.body = QVBoxLayout()
        # 8, not 16: four types fit the card under the canvas without the last one cut in half (PC 2026-11-20).
        self.body.setSpacing(8)
        col.addLayout(self.body)
        col.addStretch(1)  # spare height goes below the groups, never between them
        self.pages.addWidget(overview)

        self.pop = None  # one sound's settings pop-up while it is open (Version 1 mockup 41)
        self.pages.currentChanged.connect(self._fit_page)
        self._fit_page(0)

    def _fit_page(self, index: int) -> None:
        """The card is as tall as the page showing, not the tallest page, so panels below get the rest."""
        for i in range(self.pages.count()):
            policy = QSizePolicy.Policy.Preferred if i == index else QSizePolicy.Policy.Ignored
            self.pages.widget(i).setSizePolicy(policy, policy)  # a hidden page doesn't widen the card either
        self.pages.updateGeometry()

    def set_mic_first(self, on: bool) -> None:
        self.mic_first.blockSignals(True)
        self.mic_first.setChecked(on)
        self.mic_first.blockSignals(False)

    # Data ---------------------------------------------------------------------------------

    def show_sound(self, sounds: list, waiting: int = 0) -> None:
        """Sound items (or old-style (id, name, muted) tuples). `waiting`: sounds the garden has that aren't
        listed because none of their blooms is on air, so the empty card says that rather than "No mic or
        desktop audio yet" (Maple, Mac build 13: a Test garden with both in sprigs not on air)."""
        self._waiting = waiting
        items = [s if isinstance(s, Sound) else Sound(s[0], s[1], bool(s[2])) for s in sounds]
        self.sounds = {s.id: s for s in items}
        # Muting changes colours in place (_show_muted): rebuilding every row for it froze the window.
        shape = (tuple((s.id, s.name, s.group, s.pinned) for s in items), tuple(GROUP_COLOURS.items()),
                 waiting if not items else 0)
        if shape != self._shape:
            self._shape = shape
            self._build()
        self._show_muted()
        for sid, sound in self.sounds.items():  # volume changes in place: a drag isn't cut off by a rebuild
            note = self.notes.get(sid)
            text = note_text(sound)
            if note is not None and note.text() != text:
                note.setText(tr(text))
            meter = self.meters.get(sid)
            if isinstance(meter, VolumeMeter) and meter.db != sound.volume_db:
                meter.db = sound.volume_db
                meter.update()
        if self.tuning in self.sounds and self.pop is not None:
            self.pop.show_sound(self.sounds[self.tuning])
        elif self.tuning is not None:
            self.close_tune()
        self._apply_visibility()

    def set_levels(self, levels: dict[str, tuple[float, float]], now: float | None = None) -> None:
        now = time.monotonic() if now is None else now
        loudest: dict[str, tuple[float, str]] = {}
        for source_id, meter in self.meters.items():
            if source_id not in levels:
                continue
            # The bars follow the loudest moment since the last update, not one short slice of it: speech and
            # a short alert sound move them right away (2026-11-21: the mic and alerts read "quiet").
            peak = levels[source_id][0]
            meter.set_db(peak)  # a shut type's rows too (their level is right when they open; Qt skips the paint)
            if peak > HEARD_DB:
                self.heard[source_id] = now
            sound = self.sounds.get(source_id)
            if sound is not None and not sound.muted and peak > loudest.get(sound.group, (-61.0, ""))[0]:
                loudest[sound.group] = (peak, sound.name)
        for group, meter in self.group_meters.items():
            meter.set_db(loudest.get(group, (-60.0, ""))[0])
        if self._more is not None and self.rest:
            under = [loudest[g] for g in self.rest if g in loudest]
            self._more["meter"].set_db(max(under)[0] if under else -60.0)
        self._apply_visibility(now, {g: name for g, (_, name) in loudest.items()})

    # Building -----------------------------------------------------------------------------

    def _build(self) -> None:
        """Lay out the groups and rows. Boxes and rows already made are used again with the new sounds: making
        every one afresh after a garden switch held the window 332 ms while live (PC test, 2026-11-20)."""
        boxes: dict[str, QWidget] = getattr(self, "_boxes", {})
        self._boxes = boxes
        spare: list[QWidget] = getattr(self, "_spare_rows", [])
        self._spare_rows = spare
        while self.body.count():  # take everything out; what's still wanted goes back in below
            widget = self.body.takeAt(0).widget()
            if widget is not None:
                widget.hide()
        self.meters, self.group_meters, self.rows, self.notes = {}, {}, {}, {}
        self.names: dict[str, QLabel] = {}
        self._muted_shown: dict[str, bool] = {}  # what each row and group head shows now
        self._lit = {}
        self._quick = None
        old_parts, self.parts = self.parts, {}
        if not self.sounds:
            if getattr(self, "_empty", None) is None:
                from sprigcast.app.empty import EmptyState

                self._empty = EmptyState(tr("No mic or desktop audio yet. Add them in Build with + Add."), scale=0.7)
            waiting = getattr(self, "_waiting", 0)
            self._empty.label.setText(
                tr("No sound on air. Your {count} sounds show here once a bloom they're in is on air.", count=waiting)
                if waiting else tr("No mic or desktop audio yet. Add them in Build with + Add."))
            self.body.addWidget(self._empty)
            self._empty.show()
            for group, part in old_parts.items():  # unused rows wait in the spare pile
                self._park_rows(part)
            return
        for group in GROUPS:
            members = [s for s in self.sounds.values() if s.group == group]
            part = old_parts.pop(group, None)
            if not members:
                if part is not None:
                    self._park_rows(part)
                continue
            if part is None:
                box = boxes.get((group, GROUP_COLOURS[group]))  # a recolored type gets a new box
                if box is None:
                    box = boxes[(group, GROUP_COLOURS[group])] = self._group_box(group)
                part = box.part
            self._fill_group(group, part, members)
            self.parts[group] = part
            self.group_meters[group] = part["meter"]
            self.body.addWidget(part["box"])
            part["box"].show()  # a layout shows new children later; show now so visibility below sticks
        for part in old_parts.values():
            self._park_rows(part)
        self._order_types()

    # Main types and More (user 2026-12-04: "only see the ones that are important and the others are hidden") ----

    def main_types(self) -> set[str]:
        saved = QSettings().value(MAIN_KEY, None)
        if saved is None:  # until you choose: Voice, Game and whatever type your mic is in ("Mic" on the PC)
            return set(MAIN_DEFAULT) | {s.group for s in self.sounds.values() if s.voice}
        return {"Web Pages" if name == "Browser" else name for name in str(saved).split("|") if name}

    def set_main(self, group: str, on: bool) -> None:
        """Keep a type out on Live (on) or move it under More."""
        kept = self.main_types() | {group} if on else self.main_types() - {group}
        QSettings().setValue(MAIN_KEY, "|".join(sorted(kept, key=str.casefold)))
        self._order_types()

    def _order_types(self) -> None:
        """Main types first (A to Z), then the More line, then the rest. A type with an "Always show" sound counts
        as main; with only one other type there's no More line, it just shows."""
        if not self.parts:
            if self._more is not None:
                self._more["row"].hide()
            self.rest = []
            return
        kept = self.main_types()
        main, rest = [], []
        for group in GROUPS:
            if group not in self.parts:
                continue
            pinned = any(s.pinned for s in self.sounds.values() if s.group == group)
            (main if group in kept or pinned else rest).append(group)
        if len(rest) < 2:
            main, rest = [g for g in GROUPS if g in self.parts], []
        self.rest = rest
        more = self._more_line()
        for group in self.parts:
            self.body.removeWidget(self.parts[group]["box"])
            # the types under More sit in a step, so they read as More's own
            self.parts[group]["box"].layout().setContentsMargins(20 if group in rest else 0, 0, 0, 0)
        self.body.removeWidget(more["row"])
        for group in main:
            self.body.addWidget(self.parts[group]["box"])
        if rest:
            self.body.addWidget(more["row"])
            for group in rest:
                self.body.addWidget(self.parts[group]["box"])
        more["row"].setVisible(bool(rest))
        more["count"].setText(str(len(rest)))
        self._show_more()

    def _show_more(self) -> None:
        if self._more is None:
            return
        opened = self.more_open or self.editing
        for group in self.rest:
            box = self.parts[group]["box"]
            if box.isHidden() == opened:
                box.setVisible(opened)
        for group in self.parts:
            if group not in self.rest and self.parts[group]["box"].isHidden():
                self.parts[group]["box"].show()
        self._more["lit"] = None  # its dot and tooltip are drawn again by _light_more
        self._light_more(time.monotonic())

    def toggle_more(self) -> None:
        self.more_open = not self.more_open
        self._show_more()

    def _more_line(self) -> dict:
        """The More line: drawn as a type line (dot, name, bar), its count where a type's mute button sits. Its bar
        follows the loudest type under it, and it names what's playing there, so nothing goes unseen."""
        if self._more is not None:
            return self._more
        row = ClickRow()
        row.setAccessibleName(tr("Show More Sounds"))
        row.setCursor(Qt.CursorShape.PointingHandCursor)
        row.clicked.connect(self.toggle_more)
        line = QHBoxLayout(row)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(10)
        dot = QLabel()
        dot.setStyleSheet("background: transparent;")
        dot.colour = theme.MUTED
        _set_dot(dot, False)
        name = QLabel(tt("More"))
        name.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; background: transparent; font-weight: 700;")
        _name_width(name)
        meter = ThinMeter()
        meter.setMinimumWidth(METER_LEAST)
        count = QLabel("0")
        count.setAlignment(Qt.AlignmentFlag.AlignCenter)
        count.setFixedSize(MUTE_SIZE, MUTE_SIZE)
        count.setStyleSheet(f"color: {theme.LABEL}; background: {theme.CHROME}; border: 1px solid {theme.EDGE};"
                            f" border-radius: {MUTE_SIZE // 2}px; font-weight: 800; font-size: 12px;")
        for label in (dot, name, count):
            label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        line.addWidget(dot)
        line.addWidget(name)
        line.addWidget(meter, 1)
        line.addWidget(count)
        row.hide()
        self._more = {"row": row, "dot": dot, "name": name, "meter": meter, "count": count, "lit": None}
        return self._more

    def _type_menu(self, group: str, at) -> None:
        """Right-click a type line: keep it out on Live, or move it under More."""
        menu = V1Menu("", self)
        theme.rounded_menus(menu)
        act = menu.addAction(tt("Keep On Live"))
        act.setCheckable(True)
        act.setChecked(group in self.main_types())
        act.toggled.connect(lambda on, g=group: self.set_main(g, on))
        try:
            menu.exec(at)
        finally:
            menu.deleteLater()

    def _park_rows(self, part: dict) -> None:
        for row in part["row_list"]:
            part["inner_layout"].removeWidget(row)
            row.hide()
            row.setParent(None)
            self._spare_rows.append(row)
        part["row_list"] = []

    def _fill_group(self, group: str, part: dict, members: list[Sound]) -> None:
        colour = theme.ink_on(GROUP_COLOURS[group], theme.CARD, theme.INK_DOT)  # light: its darker twin
        rows = part["row_list"]
        while len(rows) > len(members):
            row = rows.pop()
            part["inner_layout"].removeWidget(row)
            row.hide()
            row.setParent(None)
            self._spare_rows.append(row)
        while len(rows) < len(members):
            row = self._spare_rows.pop() if self._spare_rows else self._sound_row()
            part["inner_layout"].addWidget(row)
            rows.append(row)
        for row, sound in zip(rows, members, strict=True):
            self._show_row(row, sound, colour)
        part["ids"] = [s.id for s in members]
        part["muted"] = []
        part["count"] = len(members)

    def _group_box(self, group: str) -> QWidget:
        colour = theme.ink_on(GROUP_COLOURS[group], theme.CARD, theme.INK_DOT)
        box = QWidget()
        col = QVBoxLayout(box)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(8)
        head_row = ClickRow()
        head_row.setCursor(Qt.CursorShape.PointingHandCursor)
        head_row.setToolTip(tr("Show the {group} sounds", group=group))
        head_row.clicked.connect(lambda g=group: self.toggle_group(g))
        head_row.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        head_row.customContextMenuRequested.connect(
            lambda pos, g=group, r=head_row: self._type_menu(g, r.mapToGlobal(pos)))
        head = QHBoxLayout(head_row)
        head.setContentsMargins(0, 0, 0, 0)
        head.setSpacing(10)
        dot = QLabel()
        dot.setStyleSheet("background: transparent;")
        dot.colour = colour
        dot.recolour = lambda g=group: group_dot_colour(g)  # (a new theme on Apply, restyle.py)
        _set_dot(dot, False)
        name = QLabel(tr(group))
        font = name.font()
        font.setWeight(font.Weight.Bold)
        name.setFont(font)
        sub = Elided("")
        sub.setMinimumWidth(0)
        sub.setStyleSheet(f"color: {theme.LABEL}; background: transparent; font-size: 12px;")
        for label in (dot, name, sub):
            label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        # Version 1: one line per type, its dot, name, bar and a round speaker to mute it. What its sounds are doing
        # ("quiet", "Mic muted", what's playing) is the line's tooltip, kept up to date with the line.
        mute = QPushButton()
        # (user 2026-12-04: "colors for the mic to properly show active and mute") green while it plays, red muted:
        # the sound pop-up's own Mute (sound_pop.py)
        mute.setStyleSheet(theme.pearl_mute_disc(MUTE_SIZE))  # (user 2026-12-04) off-white, the icon green or red
        mute.setFixedSize(MUTE_SIZE, MUTE_SIZE)
        mute.setIconSize(QSize(16, 16))
        mute.setCheckable(True)  # checked: muted (its look and icon come from _show_muted)
        mute.setCursor(Qt.CursorShape.PointingHandCursor)
        mute.setIcon(icons.icon("volume-on", theme.MUTE_ON_INK, 16))
        part: dict = {}

        def mute_all(_=False) -> None:
            ids = part["ids"]
            self._mute_all(ids, not all(self.sounds[i].muted for i in ids if i in self.sounds))
        mute.clicked.connect(mute_all)
        _name_width(name)
        meter = ThinMeter()  # green, yellow when loud, pink near clipping (the mockup's bars)
        meter.setMinimumWidth(METER_LEAST)  # a bar you can read, even on a 1024 screen (it was a dot there)
        sub.hide()  # its words are the line's tooltip (_light_groups)
        head.addWidget(dot)
        head.addWidget(name)
        head.addWidget(meter, 1)
        head.addWidget(mute)
        col.addWidget(head_row)
        inner_box = QWidget()
        inner = QVBoxLayout(inner_box)
        inner.setContentsMargins(20, 4, 0, 2)
        inner.setSpacing(6)
        col.addWidget(inner_box)
        part.update({"box": box, "name": name, "sub": sub, "inner": inner_box, "inner_layout": inner, "dot": dot,
                     "mute": mute, "meter": meter, "head": head_row, "row_list": [], "ids": [], "muted": [], "count": 0})
        box.part = part
        return box

    def _sound_row(self) -> QWidget:
        """An empty row; _show_row puts a sound in it (and another one later: rows are used again)."""
        row = ClickRow()
        row.sid = ""
        row.setCursor(Qt.CursorShape.PointingHandCursor)
        row.setToolTip(tr("Tune this sound: volume, left/right, mono, delay, filters…"))
        row.clicked.connect(lambda: self.open_tune(row.sid))
        row.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        row.customContextMenuRequested.connect(
            lambda pos: self.on_menu(row.sid, row.mapToGlobal(pos)) if self.on_menu is not None else None)
        col = QVBoxLayout(row)
        col.setContentsMargins(0, 2, 0, 2)
        col.setSpacing(4)  # the name never touches the volume bar's knob (PC 2026-11-26: squeezed together)
        line = QHBoxLayout()
        line.setSpacing(8)
        # One line that ends in "…" when long: a wrapped name had no height of its own, so a short card squeezed
        # the rows until the names ran into the bars.
        row.name = Elided()  # its colour, and the note's, come from _show_muted
        row.note = QLabel()
        for label in (row.name, row.note):
            label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            label.setMinimumHeight(label.fontMetrics().height() + 4)
        line.addWidget(row.name, 1)
        line.addWidget(row.note)
        col.addLayout(line)
        row.meter = VolumeMeter(0.0, lambda db: self._drag_volume(row.sid, db))
        col.addWidget(row.meter)
        row.setMinimumHeight(row.name.minimumHeight() + row.meter.height() + 8)
        return row

    def _show_row(self, row: QWidget, sound: Sound, colour: str) -> None:
        row.sid = sound.id
        if row.name.text() != sound.name:
            row.name.setText(sound.name)
        note = note_text(sound)
        if row.note.text() != note:
            row.note.setText(tr(note))
        meter = row.meter
        meter.db, meter.colour = sound.volume_db, colour
        meter.recolour = lambda g=type_of(sound.group): group_dot_colour(g)  # (a new theme on Apply)
        meter.set_db(-60.0)  # the last sound's level isn't this one's
        meter.update()
        self.rows[sound.id], self.names[sound.id], self.notes[sound.id] = row, row.name, row.note
        self.meters[sound.id] = meter

    def _show_muted(self) -> None:
        """Muted or not, in place: each row's name, note and bar, and each group's Mute chip and bar."""
        for sid, sound in self.sounds.items():
            name = self.names.get(sid)
            if name is None or self._muted_shown.get(sid) == sound.muted:
                continue
            self._muted_shown[sid] = sound.muted
            name.setStyleSheet(f"color: {theme.MUTED if sound.muted else theme.TEXT}; background: transparent;")
            self.notes[sid].setStyleSheet(f"color: {theme.LIVE_TEXT if sound.muted else theme.MUTED};"
                                          " background: transparent; font-size: 12px;")
            self.meters[sid].muted = sound.muted
            self.meters[sid].update()
        for group, part in self.parts.items():
            members = [self.sounds[i] for i in part["ids"] if i in self.sounds]
            muted = [s.name for s in members if s.muted]
            if muted != part["muted"]:
                part["muted"] = muted
                self._lit.pop(group, None)  # its "N muted" line redraws
            all_muted = bool(members) and all(s.muted for s in members)
            key = "group:" + group
            if self._muted_shown.get(key) == all_muted:
                continue
            self._muted_shown[key] = all_muted
            chip = part["mute"]
            chip.setChecked(all_muted)
            chip.setIcon(icons.icon("volume-off", theme.MUTE_OFF_INK, 16) if all_muted
                         else icons.icon("volume-on", theme.MUTE_ON_INK, 16))
            chip.setToolTip((tr("Unmute every {group} sound", group=group) if all_muted else tr("Mute every {group} sound", group=group)))
            self.group_meters[group].muted = all_muted
            self.group_meters[group].update()

    def _drag_volume(self, sound_id: str, db: float) -> None:
        sound = self.sounds.get(sound_id)
        if sound is not None:
            sound.volume_db = db
        note = self.notes.get(sound_id)
        if note is not None and sound is not None:
            note.setText(note_text(sound))
        self.on_change(sound_id, {"volume_db": db})

    # Calm by default ----------------------------------------------------------------------

    def is_open(self, group: str) -> bool:
        return self.editing or group in self.open_groups

    def _apply_visibility(self, now: float | None = None, playing: dict[str, str] | None = None) -> None:
        """A group lights up (its colour) while one of its sounds plays, and names that sound;
        a quiet group is dimmed. Its sounds show only when you open it (or press Edit)."""
        now = time.monotonic() if now is None else now
        playing = playing or {}
        # (Maple, Mac idle 2026-12-06: half of set_levels' time) 16 times a second nothing here changes: one cheap
        # key of everything below decides first, and the per-type work runs only when it differs
        heard_now = frozenset(sid for sid, at in self.heard.items() if now - at < LINGER_S)
        quick = (id(self.rows), self.editing, frozenset(self.open_groups), heard_now, tuple(sorted(playing.items())),
                 tuple((sid, s.group, s.muted, s.pinned, s.desktop, s.name) for sid, s in self.sounds.items()),
                 tuple(id(part) for part in self.parts.values()), getattr(self, "more_open", None))
        if getattr(self, "_quick", None) == quick:
            return
        self._quick = quick
        # Called with every meter update (20 a second): which rows show is worked out in Python and Qt is asked
        # only when it changes. Asking each row's visibility every time held the window up while live (100 ms
        # under load on the PC, 2026-11-18).
        shows = getattr(self, "_row_shows", None)
        if shows is None or shows[0] is not self.rows:
            shows = self._row_shows = (self.rows, {})
        for group, part in self.parts.items():
            opened = self.is_open(group)
            wanted = {sid: opened or s.pinned  # "Always show" keeps a sound listed when its group is shut
                      for sid, s in self.sounds.items() if s.group == group and sid in self.rows}
            if shows[1].get(group) != wanted:
                shows[1][group] = wanted
                for sid, show in wanted.items():
                    if self.rows[sid].isHidden() == show:  # its own flag: a box under a shut More hides it too
                        self.rows[sid].setVisible(show)
                any_row = any(wanted.values())
                if part["inner"].isHidden() == any_row:
                    part["inner"].setVisible(any_row)
            heard = [sid for sid, s in self.sounds.items()
                     if s.group == group and not s.muted and now - self.heard.get(sid, -1e9) < LINGER_S]
            lit = bool(heard)
            if part["muted"] and not lit:
                text = (tr("{count} muted", count=len(part["muted"])) if len(part["muted"]) > 1
                        else tr("{name} muted", name=part["muted"][0]))
                style = f"color: {theme.LIVE_TEXT}; background: transparent; font-size: 12px;"
            elif lit:
                text = playing.get(group) or self.sounds[heard[0]].name
                style = f"color: {theme.TEXT}; background: transparent; font-size: 12px;"
            else:
                desk = sum(1 for sid in part["ids"] if sid in self.sounds and self.sounds[sid].desktop
                           and not self.sounds[sid].muted)
                quiet = part["count"] - desk
                text = tr("{count} quiet", count=quiet) if quiet > 1 else tr("quiet") if quiet else ""
                if desk:  # its sound isn't in SprigCast's mix, so its bar can't move
                    text = ", ".join(t for t in (text, tr("{count} on desktop", count=desk)) if t)
                style = f"color: {theme.MUTED}; background: transparent; font-size: 12px;"
            key = (lit, text, opened)
            if self._lit.get(group) == key:
                continue
            self._lit[group] = key
            part["sub"].setText(tr(text))
            part["sub"].setStyleSheet(style)
            part["head"].setToolTip("\n".join(t for t in (tr("Show the {group} sounds", group=group), tr(text)) if t))
            # (V1 mockup: the name is always the full text ink, heavy; the dot and the bar carry the type's color.
            # Quiet ones were greyed and washed into a Light card: user 2026-12-02.)
            part["name"].setStyleSheet(f"color: {theme.TEXT_BRIGHT}; background: transparent; font-weight: 700;")
            _set_dot(part["dot"], opened)
        self._light_more(now)

    def _light_more(self, now: float) -> None:
        """The More line's dot takes the colour of a type playing under it, and its tooltip names the sound."""
        more = self._more
        if more is None or not self.rest:
            return
        playing = [(g, s.name) for g in self.rest for sid, s in self.sounds.items()
                   if s.group == g and not s.muted and now - self.heard.get(sid, -1e9) < LINGER_S]
        key = (tuple(playing), self.more_open or self.editing)
        if more["lit"] == key:
            return
        more["lit"] = key
        more["dot"].colour = (theme.ink_on(GROUP_COLOURS[playing[0][0]], theme.CARD, theme.INK_DOT)
                              if playing and playing[0][0] in GROUP_COLOURS else theme.MUTED)
        _set_dot(more["dot"], key[1])
        names = ", ".join(tr(g) for g in self.rest)
        tip = tr("Hide the other types") if key[1] else tr("Show the other types: {names}", names=names)
        if playing:
            tip += "\n" + tr("Playing: {name}", name=playing[0][1])
        more["row"].setToolTip(tip)

    def toggle_group(self, group: str) -> None:
        self.open_groups ^= {group}
        self._apply_visibility()

    def set_tight(self, tight: bool) -> None:
        """A small screen (Live under 1240 wide): less air between the lines, so four types show whole."""
        self._overview_col.setSpacing(6 if tight else 10)
        self.body.setSpacing(4 if tight else 8)

    def set_editing(self, on: bool) -> None:
        self.editing = on
        theme.edit_icon(self.edit, on)
        self._show_more()  # Edit shows every type, the ones under More too
        self._apply_visibility()

    def _mute_all(self, ids: list[str], on: bool) -> None:
        for sound_id in ids:  # shown at once here; the rest of the window catches up when changes settle
            if sound_id in self.sounds:
                self.sounds[sound_id].muted = on
        self._show_muted()
        self._apply_visibility()
        for sound_id in ids:
            self.on_change(sound_id, {"muted": on})

    # Tune page ----------------------------------------------------------------------------

    def open_tune(self, sound_id: str) -> None:
        """A sound's settings, in their own pop-up (Version 1 mockup 41; they were a page of this card)."""
        from sprigcast.app.sound_pop import SoundPop

        if sound_id not in self.sounds or self.pop is not None:
            return
        self.tuning = sound_id
        sound = self.sounds[sound_id]
        # (Dew, build 16) a freeze opening a sound's settings couldn't say which sound: name it in the log
        logging.getLogger(__name__).info("sound settings: opening %s (%s, %s)", sound_id, sound.name, sound.group)
        parts, on_file = (self.file_parts_for(sound_id) if self.file_parts_for is not None else None) or (None, None)
        self.pop = SoundPop(self.sounds[sound_id], self._tune_changed, lambda sid: self.on_filters(sid),
                            self.on_rename, self.window(), self.on_apps,
                            devices=self.devices, on_device=self.on_device, file_parts=parts, on_file=on_file)
        try:
            modal(self.pop)
        finally:
            self.pop = None
            self.tuning = None

    def close_tune(self) -> None:
        if self.pop is not None:
            self.pop.accept()

    def _tune_changed(self, sound_id: str, changes: dict) -> None:
        sound = self.sounds.get(sound_id)
        if sound is not None:
            for key, value in changes.items():
                attr = {"volume_db": "volume_db", "muted": "muted", "monitor": "monitor", "mono": "mono", "monitor_low_delay": "low_delay", "music_mode": "music",
                        "balance": "balance", "delay_ms": "delay_ms", "duck_voice": "voice",
                        "group": "group", "pinned": "pinned", "tracks": "tracks"}.get(key)
                if attr:
                    setattr(sound, attr, tuple(value) if attr == "tracks" else value)
        self.on_change(sound_id, changes)


class PillPick(QPushButton):
    """A pill showing one choice; clicking it lists the others. Speaks QComboBox's text API."""

    currentTextChanged = Signal(str)  # noqa: N815 (Qt naming)

    def __init__(self, choices: tuple[str, ...] | list[str]):
        super().__init__()
        self.choices = list(choices)
        self._text = self.choices[0]
        self.setStyleSheet(CHIP_STYLE + "QPushButton::menu-indicator { width: 0; image: none; }")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        # (E2-7110 report, 0.6 test build 5: opening a sound's Tune pop-up while live froze the window, its menu
        # being made first) the list is made when it's first clicked, not with the pop-up
        self._menu: V1Menu | None = None
        self.clicked.connect(self._open)
        self.set_choices(self.choices)

    def set_choices(self, choices) -> None:
        """New choices (sound types you added or renamed); the shown one stays when it's still there."""
        self.choices = list(choices)
        if self._menu is not None:
            self._fill(self._menu)
        if self._text not in self.choices and self.choices:
            self._text = self.choices[0]
        self._show()

    def _fill(self, menu: V1Menu) -> None:
        menu.clear()
        for choice in self.choices:
            menu.addAction(tr(choice), lambda c=choice: self.setCurrentText(c))

    def _open(self) -> None:
        if self._menu is None:
            self._menu = V1Menu("", self)
            self._fill(self._menu)
        self._menu.exec(self.mapToGlobal(QPoint(0, self.height())))

    def currentText(self) -> str:  # noqa: N802
        return self._text

    def setCurrentText(self, text: str) -> None:  # noqa: N802
        if text not in self.choices or text == self._text:
            return
        self._text = text
        self._show()
        self.currentTextChanged.emit(text)

    def _show(self) -> None:
        self.setText(tr("{text}  ▾", text=tr(self._text)))


class TunePage(QWidget):
    """Everything about one sound, inside the card. Changes apply at once."""

    def __init__(self, on_change: Callable[[str, dict], None], on_filters: Callable[[str], None],
                 on_back: Callable[[], None], on_apps: Callable[[str], None] | None = None,
                 on_blooms: Callable[[str], None] | None = None):
        super().__init__()
        self.on_change = on_change
        self.sound_id = ""
        self._loading = False
        col = QVBoxLayout(self)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(14)

        top = QHBoxLayout()
        top.setSpacing(10)
        back = QPushButton()  # a drawn chevron in a round button: the "‹" letter sat low and cramped
        back.setIcon(icons.icon("chevron-left", theme.TEXT))
        back.setIconSize(QSize(18, 18))
        back.setFixedSize(30, 30)
        # Its size in the style sheet too: the sheet's own min-height (18 px) won over setFixedSize and made it
        # 30 x 20, too short for its radius, so Qt drew it square (user 2026-11-20).
        back.setStyleSheet(theme.button_style(14, "0px", extra="min-width: 28px; max-width: 28px;"
                                                             " min-height: 28px; max-height: 28px;"))
        back.setCursor(Qt.CursorShape.PointingHandCursor)
        back.setToolTip(tr("Back to all sounds"))
        back.clicked.connect(on_back)
        top.addWidget(back, 0, Qt.AlignmentFlag.AlignVCenter)
        self.title = heading("")
        self.title.setWordWrap(True)
        top.addWidget(self.title, 1, Qt.AlignmentFlag.AlignVCenter)
        self.mute = _chip("Mute", checkable=True)
        self.mute.toggled.connect(lambda on: self._send({"muted": on}))
        top.addWidget(self.mute, 0, Qt.AlignmentFlag.AlignVCenter)
        col.addLayout(top)
        self.meter = ThinMeter()
        col.addWidget(self.meter)

        # Titled section cards with a leaf, as in Settings (user 2026-11-20: the soft untitled boxes looked dated).
        # Sound per bloom (Build only): which blooms it plays in, and a way to pick them.
        self.blooms_card, box = self._section(col, tt("Plays in"))
        self.blooms = _muted_label("")
        self.blooms.setWordWrap(True)
        box.addLayout(self._with_button(self.blooms, tr("Change"), "Pick the blooms this sound plays in",
                                        lambda: on_blooms and on_blooms(self.sound_id)))
        self.blooms_card.setVisible(on_blooms is not None)

        # Where the sound comes from (its apps, mic, output or file), and a way to change it.
        self.apps_card, box = self._section(col, tt("Source"))
        self.apps = _muted_label("")
        self.apps.setWordWrap(True)
        change = self._with_button(self.apps, tr("Change"), "Change where this sound comes from",
                                   lambda: on_apps and on_apps(self.sound_id))
        box.addLayout(change)  # first, so the button has a parent: shown before, it flashed up as a window of its
        change.itemAt(1).widget().setVisible(on_apps is not None)  # own (Dew, 0.6 test build 4, every sound pop-up)
        self.apps_card.hide()

        _level, box = self._section(col, tt("Volume"))
        self.volume_label = _value_label("")
        self.volume = QSlider(Qt.Orientation.Horizontal)
        self.volume.setRange(-60, 12)
        self.volume.setAccessibleName(tr("Volume"))
        self.volume.valueChanged.connect(self._volume_moved)
        box.addLayout(self._labelled("Loudness", self.volume_label))
        box.addWidget(self.volume)
        box.addSpacing(2)
        self.balance_label = _value_label("")
        self.balance = QSlider(Qt.Orientation.Horizontal)
        self.balance.setRange(-100, 100)
        self.balance.setPageStep(10)
        self.balance.setAccessibleName(tr("Balance"))
        self.balance.valueChanged.connect(self._balance_moved)
        box.addLayout(self._labelled("Balance", self.balance_label))
        box.addWidget(self.balance)
        box.addSpacing(2)
        pair = QHBoxLayout()
        pair.setSpacing(10)
        self.mono = QCheckBox(tt("Mono"))
        self.mono.setToolTip(tr("Both ears hear the same: for a mic that only comes out of one side"))
        self.mono.setCursor(Qt.CursorShape.PointingHandCursor)
        self.mono.toggled.connect(lambda on: self._send({"mono": on}))
        pair.addWidget(self.mono)
        pair.addStretch(1)
        pair.addWidget(field_label(tr("Delay")))
        self.delay = QSpinBox()
        self.delay.setObjectName("tuneDelay")
        self.delay.setRange(0, 2000)
        self.delay.setSingleStep(10)
        self.delay.setSuffix(" ms")
        self.delay.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.delay.setAccessibleName(tr("Delay"))
        self.delay.setToolTip(tr("Hold this sound back to line it up with a camera that runs late"))
        self.delay.setStyleSheet(
            f"QSpinBox#tuneDelay {{ background: {theme.FIELD}; border: 1px solid {theme.FIELD_EDGE};"
            f" border-radius: 12px; padding: 4px 10px; color: {theme.TEXT}; }}"
            f"QSpinBox#tuneDelay:focus {{ border-color: {theme.ACCENT}; }}"
            "QSpinBox#tuneDelay::up-button, QSpinBox#tuneDelay::down-button { subcontrol-origin: margin;"
            " width: 0px; height: 0px; border: none; }")
        self.delay.valueChanged.connect(lambda v: self._send({"delay_ms": v}))
        self.delay.setFixedWidth(84)
        pair.addWidget(self.delay)
        box.addLayout(pair)

        _route, box = self._section(col, tt("Monitor"))
        self.hear_pick = Segmented([(False, "Off"), (True, "On"), ("only", "Only")])
        self.hear_pick.setAccessibleName(tr("Monitor"))
        self.hear_pick.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.hear: dict[object, QPushButton] = self.hear_pick.buttons
        for value, tip in ((False, "On the stream and recordings, not your headphones"),
                           (True, "On the stream and in your headphones"),
                           ("only", "Only your headphones: never on the stream")):
            button = self.hear[value]
            button.setToolTip(tr(tip))
            button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.hear_pick.picked.connect(lambda v: self._send({"monitor": v}))
        box.addWidget(self.hear_pick)
        box.addSpacing(4)
        box.addWidget(field_label(tr("Goes to")))
        goes = QHBoxLayout()
        goes.setSpacing(6)
        self.goes: dict[str, QPushButton] = {}
        for track, text, tip in (("stream", "Stream", "Your live stream"),
                                 ("recording", "Recording", "The recording's main sound"),
                                 ("voice", "Voice", "The recording's voice-only track (Settings → Recording)"),
                                 ("clips", "Clips", "Saved clips")):
            b = QPushButton(tt(text))
            b.setObjectName("goesPill")
            b.setCheckable(True)
            b.setAutoDefault(False)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setToolTip(tr(tip))
            b.setStyleSheet(GOES_STYLE)
            b.clicked.connect(self._tracks_clicked)
            self.goes[track] = b
            goes.addWidget(b)
        goes.addStretch(1)
        box.addLayout(goes)

        _filters, box = self._section(col, tt("Filters"))
        # One filter per row, in the order they run, so five to eight of them still read at a glance.
        self.filters = _muted_label("None yet")
        self.filter_chips = False
        self.filter_rows = QVBoxLayout()
        self.filter_rows.setSpacing(4)
        edit_row = self._with_button(self.filters, tr("Edit"), "Noise gate, compressor, EQ...",
                                     lambda: on_filters(self.sound_id))
        box.addLayout(self.filter_rows)
        box.addLayout(edit_row)

        _more, box = self._section(col, tt("More"))
        group_row = QHBoxLayout()
        group_row.addWidget(field_label(tr("Type")), 1)
        self.group = PillPick(GROUPS)
        self.group.setAccessibleName(tr("Type"))
        self.group.currentTextChanged.connect(lambda g: self._send({"group": g}))
        group_row.addWidget(self.group)
        box.addLayout(group_row)
        self.pin = Switch()
        self.pin.setAccessibleName(tr("Always show"))
        self.pin.toggled.connect(lambda on: self._send({"pinned": on}))
        box.addLayout(self._switch_row("Always show", self.pin))
        self.duck = Switch()
        self.duck.setAccessibleName(tr("Lowers others when it talks"))
        self.duck.toggled.connect(lambda on: self._send({"duck_voice": on}))
        box.addLayout(self._switch_row("Lowers others when it talks", self.duck))


    @staticmethod
    def _section(col: QVBoxLayout, title: str) -> tuple[QGroupBox, QVBoxLayout]:
        """A titled section card (the app's QGroupBox look: leaf, title, edge), padded inside."""
        frame = QGroupBox(tt(title))
        box = QVBoxLayout(frame)
        box.setContentsMargins(0, 0, 0, 0)  # the app's QGroupBox padding holds it off the edge and the title
        box.setSpacing(8)
        col.addWidget(frame)
        return frame, box

    @staticmethod
    def _with_button(label: QLabel, text: str, tip: str, clicked: Callable[[], None]) -> QHBoxLayout:
        """A line of text with a small pill button at its right (Change, Edit)."""
        row = QHBoxLayout()
        row.setSpacing(10)
        row.addWidget(label, 1)
        button = QPushButton(tt(text))
        button.setStyleSheet(theme.button_style(13, "3px 14px", extra="min-height: 22px;"))
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setAutoDefault(False)
        button.setToolTip(tr(tip))
        button.clicked.connect(clicked)
        button.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)  # stays at the right when the text hides
        row.addWidget(button, 0, Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignRight)
        return row

    def _labelled(self, text: str, value: QLabel) -> QHBoxLayout:
        row = QHBoxLayout()
        row.addWidget(field_label(tr(text)), 1)
        row.addWidget(value)
        return row

    def _switch_row(self, text: str, switch: Switch) -> QHBoxLayout:
        row = QHBoxLayout()
        label = QLabel(tr(text))
        label.setStyleSheet(f"color: {theme.LABEL}; background: transparent;")
        label.setWordWrap(True)
        row.addWidget(label, 1)
        row.addWidget(switch)
        return row

    def show_sound(self, sound: Sound) -> None:
        self._loading = True
        self.sound_id = sound.id
        self.title.setText(sound.name)
        self.apps_card.setVisible(sound.apps is not None)
        self.apps.setText(sound.apps or "")
        self.mute.setChecked(sound.muted)
        self.mute.setText((tr("Muted") if sound.muted else tr("Mute")))
        self.mute.setStyleSheet(MUTED_CHIP_STYLE if sound.muted else CHIP_STYLE)
        self.volume.setValue(round(sound.volume_db))
        self.volume_label.setText((tr("{volume_db} dB", volume_db=format(sound.volume_db, '+.0f')) if sound.volume_db else tr("0 dB")))
        self.balance.setValue(round(sound.balance * 100))
        self.balance_label.setText(self._balance_text(sound.balance))
        self.mono.setChecked(sound.mono)
        self.delay.setValue(int(sound.delay_ms))
        self.hear_pick.set_value("only" if sound.monitor == "only" else bool(sound.monitor))
        for value, button in self.hear.items():
            if value is not False:
                button.setEnabled(sound.can_monitor)
        for track, button in self.goes.items():
            button.setChecked(track in sound.tracks)
            button.setEnabled(sound.monitor != "only")  # "just me" goes nowhere but your speakers
        self._show_filters(sound.filters)
        if self.group.choices != GROUPS:
            self.group.set_choices(GROUPS)
        self.group.setCurrentText(sound.group)
        self.pin.setChecked(sound.pinned)
        self.duck.setChecked(sound.voice)
        self._loading = False

    def _show_filters(self, names: list[str]) -> None:
        while self.filter_rows.count():
            widget = self.filter_rows.takeAt(0).widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
        self.filters.setVisible(not names)
        if self.filter_chips:  # the pop-up's row: a chip each, wrapping
            for name in names:
                chip = QLabel(tr(name))
                chip.setToolTip(tr("Filters run in this order"))
                chip.setStyleSheet(f"background: {theme.FIELD}; color: {theme.TEXT_BRIGHT}; border: 1px solid"
                                   f" {theme.FIELD_EDGE}; border-radius: 10px; padding: 4px 10px; font-weight: 700;")
                self.filter_rows.addWidget(chip)
            return
        for i, name in enumerate(names, 1):
            row = QLabel(tr("{i}   {name}", i=i, name=name))
            row.setToolTip(tr("Filters run top to bottom"))
            row.setStyleSheet(f"background: {theme.FIELD}; color: {theme.TEXT}; border: 1px solid {theme.SECTION_EDGE};"
                              " border-radius: 10px; padding: 6px 10px;")
            self.filter_rows.addWidget(row)

    def _tracks_clicked(self) -> None:
        self._send({"tracks": [t for t, b in self.goes.items() if b.isChecked()]})

    @staticmethod
    def _balance_text(balance: float) -> str:
        # (user 2026-12-05) one word, Balance: 0 in the middle, minus to the left, plus to the right
        step = round(balance * 100)
        return "0" if step == 0 else format(step, "+d")

    def _volume_moved(self, value: int) -> None:
        self.volume_label.setText((tr("{value} dB", value=format(value, '+d')) if value else tr("0 dB")))
        self._send({"volume_db": float(value)})

    def _balance_moved(self, value: int) -> None:
        self.balance_label.setText(self._balance_text(value / 100))
        self._send({"balance": value / 100})

    def _send(self, changes: dict) -> None:
        if self._loading or not self.sound_id:
            return
        if "muted" in changes:
            self.mute.setText((tr("Muted") if changes["muted"] else tr("Mute")))
            self.mute.setStyleSheet(MUTED_CHIP_STYLE if changes["muted"] else CHIP_STYLE)
        if "monitor" in changes:
            for value, button in self.hear.items():
                button.setChecked(value == changes["monitor"] and type(value) is type(changes["monitor"]))
            for button in self.goes.values():
                button.setEnabled(changes["monitor"] != "only")
        self.on_change(self.sound_id, changes)


def _set_dot(label: QLabel, opened: bool) -> None:
    """A group's dot, drawn (10 px, or a ▾ when its sounds are shown), not the "●" letter: Windows took that from
    a fallback font and drew it about 5 px across, a speck beside the name (real PC pictures, 2026-12-03)."""
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QPainter, QPixmap, QPolygonF

    label.dot_opened = opened
    if not hasattr(label, "restyle_redraw"):  # (a new theme on Apply: drawn again in its mapped colour, restyle.py)
        label.restyle_redraw = lambda: _set_dot(label, label.dot_opened)
    ratio = label.devicePixelRatioF() or 1.0
    size = 12
    pic = QPixmap(round(size * ratio), round(size * ratio))
    pic.setDevicePixelRatio(ratio)
    pic.fill(Qt.GlobalColor.transparent)
    p = QPainter(pic)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(label.colour))
    if opened:
        p.drawPolygon(QPolygonF([QPointF(1, 3), QPointF(11, 3), QPointF(6, 10)]))
    else:
        p.drawEllipse(QPointF(6, 6), 5, 5)
    p.end()
    label.setPixmap(pic)
    label.setFixedSize(size, size)
