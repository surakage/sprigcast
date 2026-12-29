"""The pages of Tools → Sound that set your sounds up: Devices, All Sounds, Ducking and Tracks (app/sound_window.py).

- Global devices: the Desktop audio and Mic every setup starts with. Switched off, they are not opened
  at all and leave the Sound list, so only the mics and desktop sounds you add yourself play.
- Tracks: a recording can keep up to five sound tracks. 1 is everything, 2 is VOD-safe (everything
  but the sounds you keep out of it, music by default), 3 is your voice, 4 and 5 are yours to fill.
- Sounds: one row per sound: volume, balance, mono, delay, who hears it and its tracks (the numbered
  pills). The Sound card's ⚙ opens it.
- Ducking: what goes quieter while you talk.

Sound bitrate sits with the rest of each encoder (Stream → Quality and Recording, expert rows).
"""

from __future__ import annotations

import logging
import time

from PySide6.QtCore import QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QIcon, QPainter
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from sprigcast.core import systems
from sprigcast.app import theme
from sprigcast.app.menu_look import V1Menu
from sprigcast.app.live_stage import Switch
from sprigcast.app.names import sound_name_is_ours
from sprigcast.app.segmented import Segmented
from sprigcast.app.settings_parts import short_tabs
from sprigcast.audio.mixer import is_monitor_only, is_music, planned_tracks, source_tracks
from sprigcast.core.scene import AUDIO_DEVICE_KINDS, AUDIO_TRACKS, TRACK_NAMES, SceneCollection, SourceConfig
from sprigcast.sources.audio import device_label as nice_device_name
from sprigcast.sources.audio import is_mixer_app_device
from sprigcast.core.lang import tr, tt

log = logging.getLogger(__name__)

TRACK_TIPS = (
    "Everything on the stream. Players play this one.",
    "Everything except sounds kept out of it (music, by default): upload this one to avoid copyright strikes.",
    "Your voice on its own, so you can fix it apart when editing.",
    "Only the sounds you tick for it.",
    "Only the sounds you tick for it.",
)


def _hint(text: str) -> QLabel:
    label = QLabel(tr(text))
    label.setWordWrap(True)
    label.setStyleSheet(f"color: {theme.MUTED}")
    return label


DUCK_ROLES = ("voice", "down", "keep")


def duck_role(source: SourceConfig) -> str:
    """How a sound takes part in ducking: "voice" (Priority: counts as you talking), "keep" (left alone: duck_keep,
    user 2026-12-16) or "down" (goes quieter while a voice talks; every other sound, as before)."""
    from sprigcast.audio.mixer import is_voice  # the mixer's own rule: a sound in Music Mode never leads

    settings = source.settings or {}
    if is_voice(source):
        return "voice"
    return "keep" if settings.get("duck_keep") else "down"


def has_sound(source: SourceConfig) -> bool:
    """Sounds that reach the mixer: mics, desktop sounds, videos and sound files, browser pages sending
    sound, plugins with a sound of their own."""
    if source.kind in AUDIO_DEVICE_KINDS or source.kind in ("app_audio", "media"):
        return True
    if source.kind == "browser":
        from sprigcast.sources.browser import sound_to_mixer

        return sound_to_mixer(source.settings)
    if source.kind == "android_screen":
        from sprigcast.sources.android_screen import sound_on

        return sound_on(source.settings)
    # (Dew, build 11: All Sounds had 8, Ducking 18) a plugin with a sound of its own, as the Sound card lists it
    from sprigcast.audio.split import has_sound as listed

    return listed(None, source)


_CENTRE = Qt.AlignmentFlag.AlignCenter  # looked up once: each look-up of a Qt enum is Python work


def on_track(source: SourceConfig, number: int) -> bool:
    return AUDIO_TRACKS[number - 1] in source_tracks(source)


def put_on_track(source: SourceConfig, number: int, on: bool) -> None:
    """Put a sound on track 1-5 or take it off, keeping its other tracks as they are."""
    if on_track(source, number) == on:
        return
    track = AUDIO_TRACKS[number - 1]
    settings = dict(source.settings)
    if track in ("recording", "voice"):  # these live in the "tracks" list the Sound card also sets
        current = [t for t in source_tracks(source) if t in ("stream", "recording", "voice", "clips")]
        settings["tracks"] = [t for t in current if t != track] + ([track] if on else [])
    else:  # "vod", "track4", "track5" have their own switches
        settings[track] = on
    source.settings = settings


AUDIO_KBPS = (96, 128, 160, 192, 256, 320)


PUSH_RELEASE_MS = (0, 100, 250, 500)
DUCK_PICKS = ((-6.0, "-6 dB"), (-12.0, "-12 dB"), (-18.0, "-18 dB"), (-24.0, "-24 dB"))
DEVICES_RETRY_MS = 250  # how often a Devices tab waiting for the device scan looks again
METER_MS = 80  # how often the Devices meters move, and only while that tab is on screen
STALE_S = 0.5  # levels older than this are silence (the mixer stopped)
CHIPS_SHOWN = 6  # sounds named on a track's row before "+2 more" (mockup 33 names six)
CHIP_TEXT_PX = 104  # a long sound name is cut short on its chip; the tip has all of it


def page_style() -> str:
    """One style sheet for the whole page (a sheet per pill or chip was Qt work for every row)."""
    t = theme
    # Light: a shade darker than raised, so a chip never blends into the card (user 2026-12-02)
    light = t.mode_in_use == "light"
    chip = QColor(t.RAISED).darker(112).name() if light else t.RAISED
    head = t.LABEL if light else t.MUTED  # Light: column heads crisp, never faded (user 2026-12-02)
    return (
        f"QFrame#audioTable {{ background: transparent; border: 1px solid {t.SECTION_EDGE}; border-radius: 14px; }}"
        f"QFrame#soundTable {{ background: transparent; border: none; }}"
        f"QGroupBox#bareGroup {{ border: none; margin-top: 0px; padding-top: 0px; }}"
        f"QFrame#soundLine {{ background: transparent; border: none; max-height: 1px; min-height: 1px; }}"
        f"QLabel#audioTag {{ color: {head}; font-size: 12px; font-weight: 600; }}"
        f"QLabel#audioSide {{ color: {t.TEXT_BRIGHT}; font-weight: 600; }}"
        f"QFrame#audioSplit {{ background: {t.SECTION_EDGE}; border: none; }}"
        f"QLabel#duckNote {{ color: {t.LABEL if light else t.MUTED}; font-weight: 500; }}"
        f"QFrame#audioLine {{ background: {t.SECTION_EDGE}; border: none; max-height: 1px; min-height: 1px; }}"
        f"QLabel#audioHead {{ color: {head}; font-size: 12px; font-weight: 700; }}"
        f"QLabel#audioName {{ color: {t.TEXT_BRIGHT}; font-weight: 600; }}"
        f"QLabel#audioUnit {{ color: {t.LABEL}; font-weight: 600; }}"
        f"QGroupBox QLabel {{ color: {t.TEXT_BRIGHT}; font-weight: 600; }}"  # sharp, as the mockup's (user 2026-12-02)
        f"QGroupBox QCheckBox {{ color: {t.TEXT_BRIGHT}; }}"
        f"QLabel#duckSaid {{ font-weight: 700; }}"
        f"QPushButton#trackAdd {{ background: {chip}; color: {t.TEXT_BRIGHT}; border: 1px dashed {t.EDGE_STRONG};"
        f" border-radius: 12px; min-width: 24px; max-width: 24px; min-height: 24px; max-height: 24px; padding: 0;"
        f" font-weight: 800; }}"
        f"QPushButton#trackAdd:hover {{ border-color: {t.ACCENT}; }}"
        f"QLabel#audioChip {{ background: {chip}; color: {t.TEXT_BRIGHT}; border: 1px solid {t.SECTION_EDGE}; border-radius: 12px;"
        f" padding: 2px 9px; font-weight: 600; }}"
        f"QPushButton#trackPill {{ background: transparent; color: {t.TEXT_BRIGHT}; border: 1px solid {t.EDGE_STRONG};"
        f" border-radius: 13px; min-width: 26px; max-width: 26px; min-height: 26px; max-height: 26px; padding: 0;"
        f" font-weight: 700; }}"
        f"QPushButton#trackPill:checked {{ background: {t.pick_fill()}; color: {t.PICK_TEXT}; border-color: {t.pick_fill()}; }}"
        f"QPushButton#trackPill:disabled {{ color: {t.LABEL}; }}"
        f"QPushButton#mixPill {{ background: transparent; color: {t.TEXT_BRIGHT}; border: 1px solid {t.EDGE_STRONG};"
        f" border-radius: 9px; min-height: 24px; max-height: 24px; padding: 0px 10px; font-weight: 700; }}"
        f"QPushButton#mixPill:checked {{ background: {t.pick_fill()}; color: {t.PICK_TEXT}; border: 1px solid {t.pick_fill()}; }}"
        f"QPushButton#mixPill:disabled {{ color: {t.LABEL}; }}"
        + _pick_style()
        + _pick_style("audioHear", field=True)
        + f"QSlider#balance::sub-page:horizontal {{ background: {t.EDGE_STRONG}; }}"
        + "".join(
            f"{box} {{ background: {t.FIELD}; border: 1px solid {t.FIELD_EDGE}; border-radius: 9px;"
            f" padding: 4px {pad}px; min-height: 22px; color: {t.TEXT_BRIGHT}; font-weight: 600; }}"
            # No arrows (type, scroll or the arrow keys). NoButtons can't be used: with the app's style sheet it
            # shrinks the number to 1 px wide (see theme).
            f"{box}::up-button, {box}::down-button {{ subcontrol-origin: margin; width: 0px; height: 0px;"
            f" border: none; }}"
            f"{box}:hover, {box}:focus {{ border: 1px solid {t.ACCENT}; }}"
            for box, pad in (("QSpinBox#audioDelay", 10), ("QDoubleSpinBox#audioDb", 4)))
    )


def _pick_style(name: str = "audioPick", field: bool = False) -> str:
    """Drop-downs on this page (Hear it, Music drops when) as the same rounded pill as the Type button beside
    Find, with the soft chevron: the plain boxes looked like an older app (user 2026-11-20). name: the combo
    boxes' object name (the Filters window uses the same look)."""
    t = theme
    try:
        arrow = (f"QComboBox#{name}::down-arrow {{ image: url({t.nature_pictures()['chevron']});"
                 " width: 10px; height: 10px; }")
    except OSError:
        arrow = ""
    if field:  # a field, as Delay beside it: black in Dark, white in Light (user 2026-12-03, mockup 32)
        face = (f"QComboBox#{name} {{ background: {t.FIELD}; color: {t.TEXT_BRIGHT}; border: 1px solid {t.FIELD_EDGE};"
                " border-radius: 9px; padding: 4px 12px; min-height: 22px; font-weight: 600; }"
                f"QComboBox#{name}:hover, QComboBox#{name}:focus {{ border-color: {t.ACCENT}; }}")
    else:
        face = (f"QComboBox#{name} {{ background: {t.BUTTON}; color: {t.TEXT_BRIGHT}; font-weight: 600;"
                f" border: 1px solid {t.BUTTON_EDGE}; border-top-color: {t.BUTTON_TOP}; border-radius: 14px;"
                " padding: 3px 12px; min-height: 22px; }"
                f"QComboBox#{name}:hover, QComboBox#{name}:focus {{ background: {t.BUTTON_HOVER};"
                f" border-color: {t.ACCENT}; }}")
    return (
        face
        + (f"QComboBox#{name}:disabled {{ color: {t.LABEL}; background: {t.FIELD}; border-color: {t.EDGE}; }}" if field
         else f"QComboBox#{name}:disabled {{ color: {t.LABEL}; background: transparent; border-color: {t.EDGE}; }}")
        + f"QComboBox#{name}::drop-down {{ border: none; background: transparent; width: 24px; }}" + arrow
    )


def _mute_button(muted: bool) -> QPushButton:
    """The pearl with its speaker, as every mute in the app: green playing, red muted (user 2026-12-04)."""
    from sprigcast.app import icons

    button = QPushButton()
    button.setCheckable(True)
    button.setChecked(muted)
    button.setFixedSize(28, 28)
    button.setStyleSheet(theme.pearl_mute_disc(28))
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setAutoDefault(False)

    def show(off: bool) -> None:
        button.setIcon(icons.icon("volume-off", theme.MUTE_OFF_INK, 15) if off
                       else icons.icon("volume-on", theme.MUTE_ON_INK, 15))

    button.toggled.connect(show)
    show(muted)
    return button


def _head(text: str) -> QLabel:
    label = QLabel(tt(text))  # Title Case, as App Split's (Petal's check 2026-12-22)
    label.setObjectName("audioHead")
    return label


def _line() -> QFrame:
    line = QFrame()
    line.setObjectName("audioLine")
    return line


NO_DEVICE = "__none__"  # a device list's "None": remove that sound

DEVICE_BOX_W = 250  # a device list's width (Devices, Added by You, Listen Through)




def device_box_width(combo: QComboBox) -> int:
    """DEVICE_BOX_W, or wider where "Default (follows the system)" needs it in this PC's font (Lichen, Ubuntu V1
    build 10: cut at "…syste" in all three lists): measured from the font, not counted in letters."""
    from PySide6.QtGui import QFont, QFontMetrics

    bold = QFont(combo.font())
    bold.setWeight(QFont.Weight.Bold)
    words = [combo.itemText(i) for i in range(min(2, combo.count()))] or [""]
    return max(DEVICE_BOX_W, max(QFontMetrics(bold).horizontalAdvance(w) for w in words) + 64)  # its arrow and edges


def room_for_default(combo: QComboBox) -> None:
    """Wide enough for "Default (follows the system)" whole; a longer device name is cut, and its tooltip says it
    all (Dew's V1 check row 12: the default was cut at "…syste")."""
    combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
    combo.setMinimumContentsLength(max(len(combo.itemText(i)) for i in range(min(2, combo.count()))) + 2
                                   if combo.count() else 20)
    combo.setToolTip(combo.currentText())
    combo.currentTextChanged.connect(combo.setToolTip)

def set_device(source: SourceConfig, device: str) -> None:
    """A mic or desktop sound on another device; the name we gave it follows, a name you chose stays (#805)."""
    old = str(source.settings.get("device", "default") or "default")
    source.settings = {**source.settings, "device": device}
    if sound_name_is_ours(source.name, source.kind, old):
        base = "Desktop audio" if source.kind == "audio_output" else "Mic"
        source.name = base if device == "default" else f"{base} ({device})"
        log.info("sound %s: renamed %s for its new device", source.id, source.name)


class KeyBox(QLineEdit):
    """One key, set without a button (user 2026-12-03): click the box, press the key, then Enter.

    The key pressed is shown at once; Enter keeps it, Escape (or clicking away) puts the old one back.
    keySequence / setKeySequence / keySequenceChanged / clear match QKeySequenceEdit so callers don't care.
    """

    from PySide6.QtCore import Signal as _Signal

    keySequenceChanged = _Signal(object)

    _MODIFIERS = (Qt.Key.Key_Shift, Qt.Key.Key_Control, Qt.Key.Key_Alt, Qt.Key.Key_Meta,
                  Qt.Key.Key_AltGr, Qt.Key.Key_CapsLock, Qt.Key.Key_unknown)

    def __init__(self, sequence=None, parent=None) -> None:
        from PySide6.QtGui import QKeySequence

        super().__init__(parent)
        self.setReadOnly(True)  # typing never edits the words; keys are caught below
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._kept = QKeySequence(sequence) if sequence is not None else QKeySequence()
        self._waiting: object | None = None
        self.setPlaceholderText(tt("Press keys"))
        if theme.mode_in_use == "light":  # never faded on the cream (user 2026-12-02)
            from PySide6.QtGui import QPalette

            pal = self.palette()
            pal.setColor(QPalette.ColorRole.PlaceholderText, QColor(theme.LABEL))
            self.setPalette(pal)
        self._show()

    def keySequence(self):
        return self._kept

    def setKeySequence(self, sequence) -> None:
        from PySide6.QtGui import QKeySequence

        sequence = QKeySequence(sequence)
        changed = sequence != self._kept
        self._kept, self._waiting = sequence, None
        self._show()
        if changed:
            self.keySequenceChanged.emit(sequence)

    def clear(self) -> None:  # noqa: D102 - QKeySequenceEdit's name
        from PySide6.QtGui import QKeySequence

        self.setKeySequence(QKeySequence())

    def _show(self) -> None:
        from PySide6.QtGui import QKeySequence

        seq = self._waiting if self._waiting is not None else self._kept
        self.setText(seq.toString(QKeySequence.SequenceFormat.NativeText))
        if self.hasFocus():
            self.setPlaceholderText(tr("Press a key"))
        else:
            self.setPlaceholderText(tt("Press keys"))

    def focusInEvent(self, event) -> None:  # noqa: N802 - Qt
        super().focusInEvent(event)
        self._waiting = None
        self.setText("")
        self.setPlaceholderText(tr("Press a key"))

    def focusOutEvent(self, event) -> None:  # noqa: N802 - Qt
        super().focusOutEvent(event)
        self._waiting = None  # never pressed Enter: the old key stays
        self._show()

    def keyPressEvent(self, event) -> None:  # noqa: N802 - Qt
        from PySide6.QtGui import QKeySequence

        key = event.key()
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier:
            if self._waiting is not None:
                self.setKeySequence(self._waiting)
            self.clearFocus()
            event.accept()
            return
        if key == Qt.Key.Key_Escape:
            self.clearFocus()
            event.accept()
            return
        if key in self._MODIFIERS:
            event.accept()
            return
        self._waiting = QKeySequence(event.keyCombination())
        self.setText(self._waiting.toString(QKeySequence.SequenceFormat.NativeText) + "  ⏎")
        self.setPlaceholderText(tr("Press a key"))
        event.accept()

class _Flow(QLayout):
    """Chips left to right, onto the next line when the room runs out (Ducking's lists on the Sound window)."""

    def __init__(self, parent: QWidget | None = None, gap: int = 6):
        super().__init__(parent)
        self._items: list = []
        self._gap = gap
        self.setContentsMargins(0, 0, 0, 0)

    def addItem(self, item) -> None:  # noqa: N802
        self._items.append(item)

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, i: int):  # noqa: N802
        return self._items[i] if 0 <= i < len(self._items) else None

    def takeAt(self, i: int):  # noqa: N802
        return self._items.pop(i) if 0 <= i < len(self._items) else None

    def spacing(self) -> int:
        return self._gap

    def expandingDirections(self):  # noqa: N802
        return Qt.Orientation(0)

    def hasHeightForWidth(self) -> bool:  # noqa: N802
        return True

    def heightForWidth(self, width: int) -> int:  # noqa: N802
        return self._place(QRect(0, 0, width, 0), move=False)

    def setGeometry(self, rect) -> None:  # noqa: N802
        super().setGeometry(rect)
        self._place(rect, move=True)

    def sizeHint(self):  # noqa: N802
        return self.minimumSize()

    def minimumSize(self):  # noqa: N802
        from PySide6.QtCore import QSize

        size = QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        return size

    def _place(self, rect, move: bool) -> int:
        x, y, line = rect.x(), rect.y(), 0
        for item in self._items:
            if item.isEmpty():
                continue
            hint = item.sizeHint()
            if x > rect.x() and x + hint.width() > rect.right() + 1:
                x, y, line = rect.x(), y + line + self._gap, 0
            if move:
                item.setGeometry(QRect(x, y, hint.width(), hint.height()))
            x += hint.width() + self._gap
            line = max(line, hint.height())
        return y + line - rect.y()


class ChipRow(QWidget):
    """A track's sound chips (Tracks → What's on it): as many as fit the room, the rest in "+N more", so a small
    screen never cuts a chip off or widens the window (user rule: every window fits small and snapped screens)."""

    def __init__(self, parent: QWidget | None = None, wrap: bool = False):
        """wrap: (Sound window, Ducking) every chip shown, onto more lines as needed, none in "+N more"."""
        super().__init__(parent)
        self.wrap = wrap
        if wrap:
            self.row = _Flow(self)
        else:
            self.row = QHBoxLayout(self)
            self.row.setContentsMargins(0, 0, 0, 0)
            self.row.setSpacing(6)
        policy = QSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        policy.setHeightForWidth(wrap)
        self.setSizePolicy(policy)

    def count(self) -> int:
        return self.row.count()

    def itemAt(self, i: int):  # noqa: N802 (as a layout's)
        return self.row.itemAt(i)

    def takeAt(self, i: int):  # noqa: N802
        return self.row.takeAt(i)

    def addWidget(self, widget: QWidget) -> None:  # noqa: N802
        self.row.addWidget(widget)

    def addStretch(self, n: int = 0) -> None:  # noqa: N802
        if not self.wrap:
            self.row.addStretch(n)
        self.fit()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self.fit()

    def fit(self) -> None:
        if self.wrap:
            self.row.invalidate()
            self.updateGeometry()
            return
        widgets = [self.row.itemAt(i).widget() for i in range(self.row.count())]
        chips = [w for w in widgets if w is not None and w.objectName() == "audioChip"]
        more = next((w for w in widgets if w is not None and w.objectName() == "chipMore"), None)
        if not chips or self.width() <= 0:
            return
        extra = int(more.property("extra") or 0) if more is not None else 0
        extra_names = list(more.property("names") or []) if more is not None else []
        room, used, hidden = self.width() - 120, 0, []  # 120: room for "+N more" and the + button
        for at, chip in enumerate(chips):
            need = chip.sizeHint().width() + (self.row.spacing() if at else 0)
            last = at == len(chips) - 1 and not extra
            # the last one needs no "+N more" beside it, only the + button; and the first always shows (Lichen,
            # 1280: Background read "+1 more" instead of its one sound's name)
            if (used + need <= (self.width() - 44 if last else room) or at == 0) and not hidden:
                chip.setVisible(True)
                used += need
            else:
                chip.setVisible(False)
                hidden.append(chip.accessibleName())
        if not hidden and more is None:
            return
        if more is None:
            more = QLabel(self)
            more.setObjectName("chipMore")
            more.setStyleSheet(f"color: {theme.LABEL}; font-weight: 600;")
            more.setProperty("extra", 0)
            more.setProperty("names", [])
            self.row.insertWidget(self.row.count() - 1, more)
        names = hidden + extra_names
        more.setText(tt("+{value} more", value=len(names)))
        more.setToolTip(", ".join(names))
        more.setVisible(bool(names))


class LevelDots(QWidget):
    """A device's level as the mockup's bar (mockup 30): a dark rounded track filling green, warming to yellow at its
    tip, pink close to clipping. It stretches to the room beside the device's list."""

    DOTS = 20  # steps it repaints at
    TRACK_H = 6

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.level = 0.0  # 0..1 of -60..0 dBFS
        self.setMinimumWidth(110)
        self.setFixedHeight(12)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_db(self, rms: float) -> None:
        target = (min(0.0, max(-60.0, rms)) + 60.0) / 60.0
        level = target if target > self.level else max(target, self.level - 0.06)  # falls back, not drops
        if round(level * self.DOTS) != round(self.level * self.DOTS):
            self.update()
        self.level = level

    def lit(self) -> int:
        return round(self.level * self.DOTS)

    def paintEvent(self, _event) -> None:  # noqa: N802
        from PySide6.QtGui import QLinearGradient

        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        h = self.TRACK_H
        top = (self.height() - h) / 2
        track = QRectF(0, top, self.width(), h)
        p.setBrush(QColor(theme.TRACK))
        p.drawRoundedRect(track, h / 2, h / 2)
        lit = self.lit() if self.isEnabled() else 0
        if lit:
            width = self.width() * lit / self.DOTS
            fill = QLinearGradient(0, 0, width, 0)
            fill.setColorAt(0.0, QColor(theme.ACCENT))
            fill.setColorAt(0.72, QColor(theme.ACCENT))
            fill.setColorAt(1.0, QColor(theme.LIVE if lit / self.DOTS > 0.9 else theme.WARN))
            p.setBrush(fill)
            p.drawRoundedRect(QRectF(0, top, max(width, h), h), h / 2, h / 2)
        p.end()


TABLE_EDGE = 14  # All Sounds: the room left and right of its columns, inside the bar and the lines


class _SoundTable(QFrame):
    """All Sounds' table (0.8 flat, Petal pc-08 set 14): the column names on a tinted bar and a hairline under each
    sound, both edge to edge. Painted here, once per repaint: no extra boxes per row."""

    lines: list = []

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        from PySide6.QtGui import QPainter

        grid = self.layout()
        if grid is None or grid.count() == 0:
            return
        p = QPainter(self)
        line = QColor(theme.PANE_LINE)
        bar = grid.cellRect(0, 0)
        p.fillRect(0, 0, self.width(), bar.bottom() + 1, QColor(theme.PANE_TITLE))
        p.fillRect(0, 0, self.width(), 1, line)
        p.fillRect(0, bar.bottom(), self.width(), 1, line)
        for mark in self.lines:  # (each under its sound, so the first row sits as near the bar as the rest)
            if mark.isVisibleTo(self):
                p.fillRect(0, mark.y(), self.width(), 1, line)
        p.end()


FLAT_BAR_H = 34  # (0.8 flat, Petal pc-08 set 16) a group's tinted title bar on a Sound window page
FLAT_GAP = 9  # above and below each flat row, so its hairline sits halfway between it and the next


def _row_rects(layout) -> list:
    """The rows of a group, top to bottom, as rectangles in the group: each form or grid row, and each item of a
    column (a column inside is gone into). Hidden rows and spacers have none; a widget or layout with the property
    "noLine" gets no line under it."""
    from PySide6.QtCore import QRect

    rects: list = []

    def lined(item) -> bool:
        thing = item.widget() or item.layout()
        return thing is None or not thing.property("noLine")

    if isinstance(layout, QFormLayout):
        for row in range(layout.rowCount()):
            rect, line = QRect(), True
            for role in (QFormLayout.ItemRole.LabelRole, QFormLayout.ItemRole.FieldRole,
                         QFormLayout.ItemRole.SpanningRole):
                item = layout.itemAt(row, role)
                if item is not None and not item.isEmpty():
                    rect = rect.united(item.geometry())
                    line = line and lined(item)
            if not rect.isNull():
                rects.append((rect, line))
    elif isinstance(layout, QGridLayout):
        rows: dict[int, list] = {}
        for at in range(layout.count()):
            item = layout.itemAt(at)
            row, _col, span, _cols = layout.getItemPosition(at)
            if not item.isEmpty() and span == 1:
                rows.setdefault(row, []).append(item)
        for row in sorted(rows):
            rect = QRect()
            for item in rows[row]:
                rect = rect.united(item.geometry())
            rects.append((rect, all(lined(item) for item in rows[row])))
    elif isinstance(layout, QVBoxLayout):
        for at in range(layout.count()):
            item = layout.itemAt(at)
            if item.isEmpty():
                continue
            inner = item.layout()
            if isinstance(inner, (QFormLayout, QGridLayout, QVBoxLayout)):
                rects.extend(_row_rects(inner))
            else:
                rects.append((item.geometry(), lined(item)))
    return rects


class _FlatRows(QWidget):
    """(0.8 flat, Petal pc-08 set 16) paints a group of a Sound window page under its own children: its name on a
    tinted bar edge to edge (when it has one) and a hairline under each row, as All Sounds' table. Laid over
    nothing: it is the group's event filter, so no box is added per row."""

    def __init__(self, group: QWidget, title: str = "", top_line: bool = True):
        super().__init__(group)
        self.hide()  # never shown: only its eventFilter paints
        self.group, self.title, self.top_line = group, title, top_line
        group.installEventFilter(self)

    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        from PySide6.QtCore import QEvent

        if watched is self.group and event.type() == QEvent.Type.Paint and self.group.layout() is not None:
            self._paint()
        return False

    def _paint(self) -> None:
        from PySide6.QtGui import QFont

        group = self.group
        p = QPainter(group)
        line = QColor(theme.PANE_LINE)
        width = group.width()
        if self.title:
            p.fillRect(0, 0, width, FLAT_BAR_H, QColor(theme.PANE_TITLE))
            p.fillRect(0, FLAT_BAR_H - 1, width, 1, line)
            font = QFont(group.font())
            font.setBold(True)
            p.setFont(font)
            p.setPen(QColor(theme.TEXT_BRIGHT))
            p.drawText(QRectF(TABLE_EDGE, 0, width - 2 * TABLE_EDGE, FLAT_BAR_H),
                       int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft), self.title)
        if self.top_line:
            p.fillRect(0, 0, width, 1, line)
        rows = _row_rects(group.layout())
        for at, (rect, lined) in enumerate(rows):
            if not lined:
                continue
            below = rows[at + 1][0].top() if at + 1 < len(rows) else rect.bottom() + 2 * FLAT_GAP + 1
            y = (rect.bottom() + below) // 2
            p.fillRect(0, y, width, 1, line)
        p.end()


def flat_rows(group: QWidget, title: str = "", top_line: bool = True) -> QWidget:
    """A Sound window group made flat: no box or title of its own (they're painted), its rows FLAT_GAP apart from
    their lines and the page's left edge TABLE_EDGE in, as All Sounds'. Returns the group."""
    if isinstance(group, QGroupBox):
        group.setTitle("")
        group.setObjectName("bareGroup")
    layout = group.layout()
    layout.setContentsMargins(TABLE_EDGE, (FLAT_BAR_H if title else 0) + FLAT_GAP, TABLE_EDGE, FLAT_GAP)
    for inner in [layout, *layout.findChildren(QFormLayout), *layout.findChildren(QGridLayout),
                  *layout.findChildren(QVBoxLayout)]:
        if isinstance(inner, QFormLayout):
            inner.setVerticalSpacing(2 * FLAT_GAP)
        elif isinstance(inner, QGridLayout):
            inner.setVerticalSpacing(2 * FLAT_GAP)
        elif isinstance(inner, QVBoxLayout) and not inner.property("ownSpacing"):
            inner.setSpacing(2 * FLAT_GAP)
    group.setProperty("flatRows", True)
    group._flat_rows = _FlatRows(group, title, top_line)
    return group


def bare_units(choices) -> tuple[list, str]:
    """(0.8 flat, Petal pc-08 set 16: units outside the picks) "250 ms", "500 ms" -> "250", "500" and "ms", when
    every pick has the same unit; else the picks as they are and no unit."""
    words = [text for _value, text in choices]
    for unit in (" ms", " dB", " s"):
        if words and all(text.endswith(unit) for text in words):
            return [(value, text[: -len(unit)]) for value, text in choices], unit.strip()
    return list(choices), ""


def with_unit(widget: QWidget, unit: str) -> QWidget:
    """A pick with its unit in quiet words after it."""
    if not unit:
        return widget
    holder = QWidget()
    holder.setStyleSheet("background: transparent;")
    row = QHBoxLayout(holder)
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(10)
    row.addWidget(widget)
    words = QLabel(tr(unit))
    words.setObjectName("audioUnit")
    row.addWidget(words)
    row.addStretch(1)
    return holder


DB_BOX_W = 62  # the level's number box: "-60.0" in bold with the field's room, every row the same


class DbSlider(QWidget):
    """A sound's volume: a slider (-60 to +12 dB, half a dB a step) with its number in a box beside it, the unit
    outside the box (0.8 flat, Petal pc-08 set 14). The box takes any tenth of a dB, typed."""

    valueChanged = Signal(float)  # noqa: N815 (as a spin box's): the slider moved or a number was typed

    def __init__(self, db: float = 0.0, parent: QWidget | None = None):
        super().__init__(parent)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(-120, 24)  # half dBs
        self.slider.setPageStep(6)
        self.slider.setMinimumWidth(104)
        self.slider.setMaximumWidth(300)  # takes the room its column has (mockup 31), within reason
        self.box = QDoubleSpinBox()
        self.box.setObjectName("audioDb")
        self.box.setRange(-60.0, 12.0)
        self.box.setDecimals(1)
        self.box.setSingleStep(0.5)
        self.box.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self.box.setFixedWidth(DB_BOX_W)
        self.box.setProperty("snug", True)  # (fit_texts leaves its width alone)
        self.box.setAccessibleName(tr("Volume in dB"))
        self.unit = QLabel(tr("dB"))
        self.unit.setObjectName("audioUnit")
        row.addWidget(self.slider, 1)
        row.addWidget(self.box)
        row.addWidget(self.unit)
        row.addStretch(0)  # the number stays beside its slider, never across a gap
        self._db = None
        self.setValue(db)
        self.slider.valueChanged.connect(self._moved)
        self.box.valueChanged.connect(self._typed)

    def value(self) -> float:
        return self._db

    def setValue(self, db: float) -> None:  # noqa: N802 (as a spin box's)
        """Any tenth of a dB is kept as given (set by hand on the Sound card); the slider sits at the nearest half."""
        self._db = round(min(12.0, max(-60.0, float(db))), 1)
        self._show()

    def _moved(self, halves: int) -> None:
        self._db = halves / 2
        self._show()
        self.valueChanged.emit(self._db)

    def _typed(self, db: float) -> None:
        self._db = round(db, 1)
        self._show()
        self.valueChanged.emit(self._db)

    def _show(self) -> None:
        for part, value in ((self.slider, round(self._db * 2)), (self.box, self._db)):
            part.blockSignals(True)
            part.setValue(value)
            part.blockSignals(False)


class AudioPage(QWidget):
    TABS = ("Devices", "Sounds", "Ducking", "Tracks")

    def __init__(self, collection: SceneCollection, audio_devices, recording: bool = False,
                 streaming: bool = False, first: str | None = None, levels=None, parent: QWidget | None = None,
                 only: bool = False):
        """audio_devices: a dict, or something that gives one when called (Settings: waits for the scan).
        first: make only this tab now; the others are listed in `later` (Settings makes them a tick apart, see
        SettingsWindow._slice) and made by finish() if still waiting. None: every tab now.
        levels: gives (when heard, {sound id: (peak, rms dB)}) for the Devices meters; None: no meters.
        only: just `first`, with no tabs (a page of the Sound window)."""
        super().__init__(parent)
        self.setStyleSheet(page_style())
        self._levels = levels
        self.meters: dict[str, LevelDots] = {}
        self._finding: dict[str, QWidget] = {}  # tabs waiting for the sound devices to be found: their "Finding" line
        self._parts_waiting: list = []  # (tab's layout, place, makes a card): cards still to make (build_tab)
        self._meter_timer = QTimer(self)
        self._meter_timer.setInterval(METER_MS)
        self._meter_timer.timeout.connect(self._move_meters)
        self.collection = collection
        self.streaming, self.recording = streaming, recording
        self._audio_devices = audio_devices
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.device_combos: dict[str, QComboBox] = {}
        self.on_ducking = None  # set by the main window: opens the Ducking window
        self.on_change = None  # called at each change made here (the Sound window saves by itself)
        self.only, self.first = only, first
        self.touched = False  # something here was changed and isn't in the garden yet
        self._saw = self._state()
        self.tabs = short_tabs()
        self._holders: dict[str, QVBoxLayout] = {}
        for name in self.TABS:
            tab = QWidget()
            box = QVBoxLayout(tab)
            box.setContentsMargins(0, 0 if only else 4, 0, 0)
            self._holders[name] = box
            if not only:
                self.tabs.addTab(tab, tr(name))
            elif name == first:  # straight on the page: a tab bar takes its height even when hidden
                layout.addWidget(tab)
        if only:
            self.tabs.setParent(self)
            self.tabs.hide()
        else:
            layout.addWidget(self.tabs)
        names = list(self.TABS) if first not in self.TABS else [first]
        self.later = [] if only else [n for n in self.TABS if n not in names]
        for name in names:
            self.build_tab(name)
        if first in self.TABS:
            self.show_tab(first)
        self.tabs.currentChanged.connect(self._tab_shown)
        self._fit_tabs()

    def _fit_tabs(self) -> None:
        """The page is as wide as the tab showing, not the widest tab: Tracks' 922 px made Sounds wider than
        Settings, cutting off its right side (PC 2026-11-20, Settings at 1076 px)."""
        now = self.tabs.currentIndex()
        if now == getattr(self, "_fitted", None):
            return  # already fitted to this tab: every showing of the page (showEvent) asked again, and each
            # asking laid out the whole page anew (377 ms in one on the PC as Settings opened, 2026-11-20)
        self._fitted = now
        for i in range(self.tabs.count()):
            policy = QSizePolicy.Policy.Preferred if i == now else QSizePolicy.Policy.Ignored
            if self.tabs.widget(i).sizePolicy().horizontalPolicy() != policy:
                self.tabs.widget(i).setSizePolicy(policy, policy)
        self.tabs.updateGeometry()

    def build_tab(self, name: str, later=None, wait: bool = False) -> None:
        """Make one tab's contents (once). later(call): the tab's first card is made now and each further card
        handed to it, to be made a tick apart (Settings' _slice): Devices' three cards in one go held the window
        63 ms on the PC while live (184 ms with the old engine, 2026-11-19). None: all of it now."""
        ready = getattr(self._audio_devices, "ready", None)
        if name == "Devices" and not wait and ready is not None and not ready() and name in self._holders:
            # The sound devices are still being found: the tab says so and is made once they are. Waiting for them
            # here held the window 9.5-12.8 s on a light PC while live (Mikedog151, 2026-11-23).
            if name not in self._finding:
                self._finding[name] = _hint(tr("Finding sound devices…"))
                self._holders[name].addWidget(self._finding[name], 0, Qt.AlignmentFlag.AlignTop)
            QTimer.singleShot(DEVICES_RETRY_MS, self, lambda: self.build_tab(name, later))
            return
        finding = self._finding.pop(name, None)
        if finding is not None:
            finding.deleteLater()
        box = self._holders.pop(name, None)
        if box is None:
            return
        if name in self.later:
            self.later.remove(name)
        devices = None
        box.setSpacing(14)
        more = []
        if name == "Devices":  # two columns (user 2026-12-02): Devices | Hearing It Yourself, Added by You | Push to Talk
            from sprigcast.app.settings_window import CardColumns

            devices = self._audio_devices
            devices = devices() if callable(devices) else devices
            self.device_cards = CardColumns()
            self.device_cards.fill = self.only  # the last card ends level with the rail
            if self.only:  # (0.8 flat, Petal pc-08 set 16) one column of lined rows, each group's bar on the last
                self.device_cards.MOST = self.device_cards.count = 1
                self.device_cards.grid.setVerticalSpacing(0)
                self.device_cards.grid.setColumnStretch(1, 0)
            self.device_cards.add(self._devices(devices))
            if self._own_card is not None:
                self.device_cards.add(self._own_card)
            box.addWidget(self.device_cards)
            if not self.only:
                box.addStretch(1)
            target = self.device_cards
            more = [(1, lambda: self._hearing(devices.get("playback", devices.get("audio_output", [])))),
                    (3, self._push)]
        else:
            card = (self._tracks(self.recording) if name == "Tracks" else self._ducking() if name == "Ducking"
                    else self._grid())
            bar = getattr(self, "_sound_bar", None) if name == "Sounds" else None
            if bar is not None:
                box.addLayout(bar)
            box.addWidget(card)
            if self.only and name == "Ducking":  # (Petal set 16) its two panes, and the line between, to the foot
                card.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Expanding)
            elif self.only:
                from sprigcast.app.settings_window import fill_down

                fill_down(card)
            else:
                box.addStretch(1)
            target = box
        QTimer.singleShot(0, self, self._even_labels)
        for at, make in more:
            part = (target, at, make)
            self._parts_waiting.append(part)
            if later is None:
                self._make_part(part)
            else:
                later(lambda part=part: self._make_part(part))
        self._tab_shown()

    def _make_part(self, part) -> None:
        """One more card of a tab, under the ones made before it (once: finish() may have made it already)."""
        if part not in self._parts_waiting:
            return
        self._parts_waiting.remove(part)
        box, at, make = part
        if hasattr(box, "cards"):  # Devices' two columns
            box.add(make(), at=at)
            return
        box.insertWidget(min(at, box.count() - 1), make())  # in its place, whichever is made first; above the stretch

    def finish(self) -> None:
        """Make every tab, card and sound row still waiting (before reading what's picked)."""
        for name in [*self.later, *self._finding]:
            self.build_tab(name, wait=True)
        for part in list(self._parts_waiting):
            self._make_part(part)
        while getattr(self, "_rows_waiting", None):
            self._sound_row(*self._rows_waiting.pop(0))
        table = getattr(self, "_sound_table", None)
        if table is not None:
            table.setVisible(True)

    # Ducking's fine tuning on the card (user 2026-12-02: "add more fine tuning settings for ducking"): each the
    # AudioSettings field it sets, its picks, and what it does. More… keeps which sounds count as a voice.
    DUCK_TUNING = (
        ("duck_amount_db", "Lower by", DUCK_PICKS, "How far the other sounds go down while you talk"),
        ("duck_threshold_db", "Sensitivity", ((-50.0, "High"), (-38.0, "Normal"), (-28.0, "Low")),
         "High reacts to quiet speech. Lower it if background noise sets it off."),
        ("duck_hold_ms", "Wait before", ((200.0, "200 ms"), (400.0, "400 ms"), (800.0, "800 ms")),
         "How long to wait after you stop talking, so it doesn't bounce between words"),
        ("duck_attack_ms", "Fade down", ((100.0, "100 ms"), (250.0, "250 ms"), (500.0, "500 ms")),
         "How quickly the other sounds go down once you start talking"),
        ("duck_release_ms", "Come back", ((500.0, "0.5 s"), (900.0, "0.9 s"), (1500.0, "1.5 s")),
         "How slowly the other sounds come back up after you stop"),
    )

    def _ducking(self) -> QWidget:
        """Ducking: on or off, then its fine tuning two columns across. More… picks which sounds are voices."""
        group = QGroupBox(tt("Ducking"))
        if self.only:  # (0.8 flat, Petal pc-08 set 16) two panes of lined rows: how it sounds | which sounds
            group.setTitle("")
            group.setObjectName("bareGroup")
            left, right = QWidget(), QWidget()
            grid, lists = QGridLayout(left), QGridLayout(right)
            panes = QHBoxLayout(group)
            panes.setContentsMargins(0, 0, 0, 0)
            panes.setSpacing(0)
            panes.addWidget(left, 1)
            split = QFrame()
            split.setObjectName("audioSplit")
            split.setFixedWidth(1)
            panes.addWidget(split)
            panes.addWidget(right, 1)
            lists.setHorizontalSpacing(20)
            lists.setColumnStretch(1, 1)
        else:
            grid = lists = QGridLayout(group)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(18)
        grid.setVerticalSpacing(12)
        top = QHBoxLayout()
        top.setSpacing(12)
        self.duck_on = Switch()
        self.duck_on.setAccessibleName(tr("Lower other sounds while I talk"))
        said = QLabel(tt("Lower other sounds while I talk"))
        said.setObjectName("duckSaid")
        said.mousePressEvent = lambda _e: self.duck_on.toggle()
        top.addWidget(self.duck_on)
        top.addWidget(said)
        top.addStretch(1)
        grid.addLayout(top, 0, 0, 1, 2)
        self.duck_picks: dict[str, Segmented] = {}
        units = {}
        for at, (field, label, picks, tip) in enumerate(self.DUCK_TUNING):  # how it sounds: one column, left
            choices, units[field] = bare_units(self._duck_choices(field, picks)) if self.only else (
                self._duck_choices(field, picks), "")
            pick = Segmented(choices)
            pick.setAccessibleName(tr(label))
            pick.setToolTip(tr(tip))
            name = QLabel(tt(label))
            name.setToolTip(tr(tip))
            grid.addWidget(name, 1 + at, 0)
            grid.addWidget(with_unit(pick, units[field]), 1 + at, 1, Qt.AlignmentFlag.AlignLeft)
            self.duck_picks[field] = pick
        wide = max(p.sizeHint().width() for p in self.duck_picks.values())
        for pick in self.duck_picks.values():  # every bar one width, so the column reads even (user 2026-12-03)
            pick.setFixedWidth(wide)
        # Which sounds: who counts as talking and what goes down (mockup 44's Priority and Background), so the card
        # holds the whole of ducking (user 2026-12-02). Under the picks and as wide as the card: a half beside them
        # cut "Desktop Sound" short in the Sound window.
        under = 1 + len(self.DUCK_TUNING)
        if not self.only:
            split = QFrame()
            split.setObjectName("audioSplit")
            split.setFixedHeight(1)
            grid.addWidget(split, under, 0, 1, 2)
        first = -1 if self.only else under + 1  # where the two lists start (a pane of their own: at its top)
        # (user 2026-12-16 "make the priority easier to understand ... the background sounds i want ducking to
        # have priority over") Priority: the sounds that count as you talking. Turn Down: only the sounds you pick go
        # quieter; a sound in neither list keeps its volume (duck_keep).
        self.duck_lists: dict[str, ChipRow] = {}
        for at, (role, label, tip) in enumerate((("voice", "Priority", "When these talk, the Turn Down sounds go quieter"),
                                                 ("down", "Turn Down", "These go quieter while a Priority sound talks"))):
            name = QLabel(tt(label))
            name.setToolTip(tr(tip))
            chips = ChipRow(wrap=self.only)
            self.duck_lists[role] = chips
            lists.addWidget(name, first + 1 + at, 0)
            lists.addWidget(chips, first + 1 + at, 1)
        said = QLabel(tr("When a Priority sound talks (your mic), the Turn Down sounds go quieter. Sounds in neither "
                         "list keep their volume. Press + to add a sound, or × to take it off."))
        said.setObjectName("duckNote")
        said.setWordWrap(True)
        said.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        # (Root, 2026-12-16) the user's mic sat in the other list, so their own voice never started ducking
        # (Root, 2026-12-16) the user's mic sat in the other list, so their own voice never started ducking; user
        # "make it more reliable and user friendly so that mistake wont happen again": a warning with Fix It, mics
        # are never offered for Turn Down, and the last mic can't be taken off Priority.
        self.duck_warn = QWidget()
        warn_row = QHBoxLayout(self.duck_warn)
        warn_row.setContentsMargins(0, 0, 0, 0)
        warn_row.setSpacing(10)
        self.duck_warn_text = QLabel(tr("Your mic isn't in Priority, so your voice won't turn anything down."))
        self.duck_warn_text.setWordWrap(True)
        self.duck_warn_text.setStyleSheet(f"color: {theme.WARN}; font-weight: 700; font-size: 12px;"
                                          " background: transparent;")
        warn_row.addWidget(self.duck_warn_text, 1)
        from sprigcast.app import pop_look

        self.duck_fix = pop_look.button("Fix It", pop_look.GO_PILL)
        self.duck_fix.setToolTip(tr("Put your mic in Priority"))
        self.duck_fix.clicked.connect(self.fix_duck_mics)
        warn_row.addWidget(self.duck_fix, 0, Qt.AlignmentFlag.AlignVCenter)
        self.duck_warn.hide()
        words = QVBoxLayout()  # right under the two lists
        words.setSpacing(8)
        words.addWidget(self.duck_warn)
        words.addWidget(said)
        words.addStretch(1)
        words.setProperty("noLine", True)
        words.setProperty("ownSpacing", True)
        lists.addLayout(words, first + 3, 0, 1, 2)
        grid.setHorizontalSpacing(20)
        grid.setColumnStretch(1, 1)
        if self.only:
            grid.setRowStretch(grid.rowCount(), 1)  # the rows at the top, the panes to the foot
            lists.setRowStretch(lists.rowCount(), 1)
            flat_rows(left)
            flat_rows(right)
        self.duck_by = self.duck_picks["duck_amount_db"]
        self.duck_on.toggled.connect(self._duck_enable)
        self._load_ducking()
        self._follow(self.duck_on, *self.duck_picks.values())
        return group

    def _state(self) -> int:
        """What these pages show, in short: another page of the Sound window that changed it makes this one stale."""
        c = self.collection
        return hash((repr(c.audio), repr(c.recording.audio_tracks), repr([(s.id, s.name, s.settings) for s in c.sources
                                                                         if has_sound(s)])))

    @property
    def stale(self) -> bool:
        return not self.touched and self._saw != self._state()

    def _touched(self, *_args) -> None:
        self.touched = True
        if self.on_change is not None:
            self.on_change()

    def _follow(self, *widgets) -> None:
        """A change to any of these is a change made here (on_change)."""
        for widget in widgets:
            for name in ("picked", "toggled", "keySequenceChanged", "currentIndexChanged", "editingFinished", "valueChanged"):
                signal = getattr(widget, name, None)
                if signal is not None:
                    signal.connect(self._touched)
                    break

    def _duck_enable(self, on: bool) -> None:
        for pick in self.duck_picks.values():
            pick.setEnabled(on)

    def _even_labels(self) -> None:
        """Devices' cards share one column of labels, so their boxes start on one line."""
        if not hasattr(self, "device_cards"):
            return
        labels = [label for form in self.device_cards.findChildren(QFormLayout) for row in range(form.rowCount())
                  if (item := form.itemAt(row, QFormLayout.ItemRole.LabelRole)) is not None
                  and isinstance(label := item.widget(), QLabel) and label.text()]
        wide = max((label.sizeHint().width() for label in labels), default=0)
        for label in labels:
            label.setMinimumWidth(wide)
        for form in self.device_cards.findChildren(QFormLayout):
            form.setHorizontalSpacing(18)

    def _duck_choices(self, field: str, picks) -> list[tuple[float, str]]:
        """The picks, with the value set now in place of the nearest one when it's another (-14 dB, as a new garden has)."""
        now = float(getattr(self.collection.audio, field))
        if field == "duck_threshold_db" or now in [value for value, _words in picks]:
            return list(picks)
        words = f"{now:g} dB" if now < 0 else f"{now / 1000:g} s" if picks[0][1].endswith(" s") else f"{now:g} ms"
        nearest = min(picks, key=lambda pick: abs(pick[0] - now))
        return [(now, words) if pick is nearest else pick for pick in picks]

    def _load_ducking(self) -> None:
        """Show what the collection has now (at first, and after More… saved its own changes)."""
        audio = self.collection.audio
        self._duck_loaded = {"ducking": bool(audio.ducking),
                             **{field: float(getattr(audio, field)) for field in self.duck_picks}}
        self.duck_role = {s.id: duck_role(s) for s in self._duck_sounds()}
        self.duck_on.setChecked(bool(audio.ducking))
        for field, pick in self.duck_picks.items():
            pick.set_value(float(getattr(audio, field)))  # a value set under More… lights none
        self._duck_enable(bool(audio.ducking))
        self._fill_duck_lists()

    @property
    def duck_voice(self) -> dict[str, bool]:
        """Which sounds count as you talking (Priority), by id."""
        return {sid: role == "voice" for sid, role in getattr(self, "duck_role", {}).items()}

    def _duck_sounds(self) -> list[SourceConfig]:
        """The sounds the Sound list shows (split.has_sound: plugins' and pages' sounds too), never a switched-off
        global device or a sound that isn't in the mixer: the + list is your real sounds (user 2026-12-16)."""
        from sprigcast.audio.split import has_sound as listed

        return [s for s in self.collection.sources if listed(self.collection, s) and not self.collection.device_off(s)]

    def _duck_mics(self) -> list[str]:
        """Your mics: recording devices whose type is Voice (a capture card's own sound is Game: not one)."""
        return [s.id for s in self._duck_sounds() if s.kind == "audio_input" and self._type_of(s) == "Voice"]

    def fix_duck_mics(self) -> None:
        """Fix It: every mic of yours leads ducking (out of Turn Down)."""
        for sid in self._duck_mics():
            self.duck_role[sid] = "voice"
        self._fill_duck_lists()
        self._touched()

    def _duck_words(self, source: SourceConfig) -> str:
        """A sound's name and its type, as the Sound list shows them: "Elgato · Game"."""
        kind = self._type_of(source)
        return f"{source.name} · {tr(kind)}" if kind and kind.lower() != source.name.lower() else source.name

    def _fill_duck_lists(self) -> None:
        """Priority and Turn Down on the card (user 2026-12-02: no separate window): a chip's × takes the sound off
        (it keeps its volume), + brings one in."""
        import html

        from sprigcast.app.sound_card import GROUP_COLOURS

        names = {s.id: s for s in self.collection.sources}
        for role, chips in getattr(self, "duck_lists", {}).items():
            while chips.count():
                item = chips.takeAt(0)
                if item.widget() is not None:
                    item.widget().hide()  # gone from sight now, not only when Qt gets round to deleting it
                    item.widget().deleteLater()
            picked = sorted((names[i] for i, r in self.duck_role.items() if r == role and i in names),
                            key=lambda s: s.name.lower())
            for source in picked:
                chip = QLabel(self)
                chip.setObjectName("audioChip")
                chip.setAccessibleName(source.name)
                chip.setTextFormat(Qt.TextFormat.RichText)
                colour = GROUP_COLOURS.get(self._type_of(source), theme.MUTED)
                chip.setText(f'<span style="color:{colour}">●</span>&nbsp; {html.escape(source.name)}'
                             f'&nbsp;&nbsp;<span style="color:{theme.LABEL}">×</span>')
                locked = role == "voice" and source.id in self._duck_mics() and sum(
                    1 for i in self._duck_mics() if self.duck_role.get(i) == "voice") == 1
                if locked:  # your only mic in Priority: no ×, it stays
                    chip.setText(f'<span style="color:{colour}">●</span>&nbsp; {html.escape(source.name)}')
                    chip.setToolTip(tr("Your mic leads ducking. Add another mic to Priority to take this one off."))
                    chips.addWidget(chip)
                    continue
                chip.setToolTip(tr("Take {name} off: it keeps its volume", name=source.name))
                chip.setCursor(Qt.CursorShape.PointingHandCursor)
                chip.mousePressEvent = (lambda _e, sid=source.id:
                                        QTimer.singleShot(0, self, lambda: self.set_duck_role(sid, "keep")))
                chips.addWidget(chip)
            if not picked:
                none = QLabel(tr("None yet"), self)
                none.setStyleSheet(f"color: {theme.LABEL}; font-weight: 600;")
                chips.addWidget(none)
            add = QPushButton("+", self)
            add.setObjectName("trackAdd")
            add.setAutoDefault(False)
            add.setCursor(Qt.CursorShape.PointingHandCursor)
            add.setToolTip(tr("Add to {where}", where=tr("Priority") if role == "voice" else tt("Turn Down")))
            add.clicked.connect(lambda _c=False, r=role, b=add: self._duck_menu(r, b))
            chips.addWidget(add)
            chips.addStretch(1)
        warn = getattr(self, "duck_warn", None)
        if warn is not None:
            mics = self._duck_mics()
            warn.setVisible(bool(mics) and not any(self.duck_role.get(i) == "voice" for i in mics))

    def _duck_menu(self, role, button: QPushButton) -> None:
        """Your sounds not in this list yet, each with its type; one in the other list says so (picking moves it)."""
        if isinstance(role, bool):
            role = "voice" if role else "down"
        menu = V1Menu("", button)
        menu.setProperty("menuPlain", True)  # a list of names: no job tiles
        sounds = {s.id: s for s in self._duck_sounds()}
        other = {"voice": tt("Turn Down"), "down": tr("Priority")}[role]
        mics = set(self._duck_mics())
        for sid in sorted((i for i, r in self.duck_role.items() if r != role and i in sounds
                           and not (role == "down" and i in mics)), key=lambda i: sounds[i].name.lower()):
            words = self._duck_words(sounds[sid])
            if self.duck_role[sid] in ("voice", "down"):
                words += "  (" + tr("in {where}", where=other) + ")"
            menu.addAction(words, lambda sid=sid: self.set_duck_role(sid, role))
        if menu.isEmpty():
            menu.addAction(tr("Every sound is here")).setEnabled(False)
        menu.popup(button.mapToGlobal(button.rect().bottomLeft()))

    def set_duck_voice(self, source_id: str, voice: bool) -> None:
        """Priority (counts as you talking) or Turn Down (goes quieter): kept until Apply or Save."""
        self.set_duck_role(source_id, "voice" if voice else "down")

    def set_duck_role(self, source_id: str, role: str) -> None:
        """"voice" (Priority), "down" (Turn Down) or "keep" (in neither list: keeps its volume)."""
        if source_id not in getattr(self, "duck_role", {}) or role not in DUCK_ROLES:
            return
        mics = self._duck_mics()
        if (role != "voice" and source_id in mics and self.duck_role[source_id] == "voice"
                and not any(self.duck_role.get(i) == "voice" for i in mics if i != source_id)):
            return  # the last mic in Priority stays: without it your voice turns nothing down
        if role == "down" and source_id in mics:
            return  # a mic is never turned down under another sound
        self.duck_role[source_id] = role
        self._fill_duck_lists()
        self._touched()

    def _more_ducking(self) -> None:
        if self.on_ducking:
            self.on_ducking(self)
            self._load_ducking()

    # Meters (Devices): only while that tab is on screen ------------------------------------

    def _tab_shown(self, *_args) -> None:
        self._fit_tabs()
        name = self.first if self.only else self.TABS[self.tabs.currentIndex()]
        want = bool(self.meters) and self._levels is not None and name == "Devices" and self.isVisible()
        if want != self._meter_timer.isActive():
            self._meter_timer.start() if want else self._meter_timer.stop()
        if name == "Tracks" and hasattr(self, "track_chips"):
            self._fill_chips()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._tab_shown()

    def hideEvent(self, event) -> None:  # noqa: N802
        super().hideEvent(event)
        self._meter_timer.stop()

    def _move_meters(self) -> None:
        try:
            heard_at, levels = self._levels()
        except Exception:  # noqa: BLE001  a meter is never in the way of Settings
            heard_at, levels = 0.0, {}
        fresh = time.monotonic() - heard_at < STALE_S
        for source_id, meter in self.meters.items():
            meter.set_db(levels[source_id][1] if fresh and source_id in levels else -120.0)

    def show_tab(self, name: str) -> None:
        if name in self.TABS:
            self.tabs.setCurrentIndex(self.TABS.index(name))

    # Devices -----------------------------------------------------------------------------

    def _combo(self, source: SourceConfig, names: list[str]) -> QComboBox:
        from sprigcast.app.card import ElideCombo

        combo = ElideCombo()  # a long device name ends in "…" (Dew's sweep 19)
        combo.addItem(tr("None"), NO_DEVICE)  # takes the sound away on Save (user 2026-11-20: no way to remove it)
        combo.addItem(tt(systems.default_device_label(source.kind)), "default")
        for name in names:
            combo.addItem(nice_device_name(name), name)
        current = str(source.settings.get("device", "default"))
        if combo.findData(current) < 0:
            combo.addItem(tr("{current} (not connected)", current=current), current)
        combo.setCurrentIndex(combo.findData(current))
        room_for_default(combo)
        self.device_combos[source.id] = combo
        self._follow(combo)
        return combo

    def _devices(self, audio_devices: dict[str, list[str]]) -> QWidget:
        group = QGroupBox(tt("Devices"))
        box = QVBoxLayout(group)
        box.setContentsMargins(0, 0, 0, 0)  # the card's own padding (settings_window style) is enough
        box.setSpacing(12)
        c = self.collection
        self.global_on = QCheckBox(tt("Use the same mic and desktop sound in every bloom"))
        self.global_on.setToolTip(tr("Off: they stay closed and leave the Sound list; add your own in Build → + Add"))
        self.global_on.setChecked(c.audio.global_devices)
        box.addWidget(self.global_on)
        form = QFormLayout()
        form.setHorizontalSpacing(18)
        form.setVerticalSpacing(10)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        global_ids = c.global_device_ids()
        self.global_rows: list[QWidget] = []
        for source in (s for s in c.sources if s.id in global_ids):
            combo = self._combo(source, audio_devices.get(source.kind, []))
            form.addRow((tt("Desktop sound") if source.kind == "audio_output" else tt("Mic")), self._with_meter(source, combo))
            self.global_rows.append(combo)
        if not global_ids:
            # (Dew's sweep 19) nothing for the switch to share: it read "on" beside "No global devices"
            self.global_on.hide()
            form.addRow(_hint(tr("No mic or desktop sound for every bloom yet. Add one in Build → + Add.")))
        box.addLayout(form)
        if any(is_mixer_app_device(n) for n in audio_devices.get("audio_output", [])):
            box.addWidget(_hint(tr("Elgato Wave Link is here: its channels (Game, Music, System…) are at the top of "
                                "each list. A game or window capture can take its own sound too: right-click it → "
                                "Sound. If you use a Wave Link mix that holds your mic, turn the separate Mic off.")))
        own = [s for s in c.sources if s.kind in AUDIO_DEVICE_KINDS and s.id not in global_ids]
        self._own_card = None
        if own:  # a card of its own, under Devices (mockup 30)
            self._own_card = QGroupBox(tt("Extra Audio"))
            own_form = QFormLayout(self._own_card)
            own_form.setContentsMargins(0, 0, 0, 0)
            own_form.setHorizontalSpacing(18)
            own_form.setVerticalSpacing(10)
            own_form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            for source in own:
                combo = self._combo(source, audio_devices.get(source.kind, []))
                own_form.addRow(source.name, self._with_meter(source, combo))
        self.global_on.toggled.connect(self._global_toggled)
        self._follow(self.global_on)
        self._global_toggled(self.global_on.isChecked())
        if self.only:  # (0.8 flat, Petal pc-08 set 16) lined rows; the rail names the page
            if self._own_card is not None:
                flat_rows(self._own_card, tt("Extra Audio"), top_line=False)
            return flat_rows(group)
        return group

    def _hearing(self, speakers: list[str]) -> QWidget:
        """Hearing it yourself: where "Hear it" sounds play, and Windows left out of your mix."""
        audio = self.collection.audio
        group = QGroupBox(tt("Monitoring"))
        box = QVBoxLayout(group)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(12)
        form = QFormLayout()
        form.setHorizontalSpacing(18)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        from sprigcast.app.card import ElideCombo

        self.listen_through = ElideCombo()
        self.listen_through.addItem(tt(systems.default_device_label()), "")
        for name in speakers:
            self.listen_through.addItem(nice_device_name(name), name)
        room_for_default(self.listen_through)
        if audio.monitor_device and self.listen_through.findData(audio.monitor_device) < 0:
            self.listen_through.addItem(tr("{value} (not connected)", value=nice_device_name(audio.monitor_device)),
                                        audio.monitor_device)
        self.listen_through.setCurrentIndex(max(0, self.listen_through.findData(audio.monitor_device)))
        self.listen_through.setToolTip(tr("Sounds with Monitor On or Only play here"))
        self.listen_through.setFixedWidth(device_box_width(self.listen_through))
        form.addRow(tt("Listen through"), self.listen_through)
        box.addLayout(form)
        self.windows_ducking_off = QCheckBox(tt("Stop Windows turning other apps down when a mic opens"))
        self.windows_ducking_off.setChecked(audio.windows_ducking_off)
        # Windows' own setting: nothing to stop elsewhere. (Lichen, Ubuntu build 22) not put in the page at all off
        # Windows, so nothing that shows a page's boxes can bring it back; it keeps its value for the save
        if systems.is_windows():
            box.addWidget(self.windows_ducking_off)
        else:
            self.windows_ducking_off.setParent(group)
            self.windows_ducking_off.hide()
        self._follow(self.listen_through, self.windows_ducking_off)
        return flat_rows(group, tt("Monitoring"), top_line=False) if self.only else group

    def _push(self) -> QWidget:
        """Push to talk: the mic is heard only while a key is held (or silent while it is)."""
        from PySide6.QtGui import QKeySequence

        audio = self.collection.audio
        group = QGroupBox(tt("Hotkey"))
        form = QFormLayout(group)
        form.setContentsMargins(0, 0, 0, 0)
        form.setHorizontalSpacing(18)
        form.setVerticalSpacing(10)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.push_mode = Segmented([("off", "Off"), ("talk", "Push to talk"), ("mute", "Push to mute")],
                                   audio.push_mode)
        mic = self.collection.source(audio.push_mic(self.collection)) if audio.push_mic(self.collection) else None
        form.addRow(tt("Mic"), self.push_mode)
        self.push_mode.setToolTip((tr("Holds {name}", name=mic.name) if mic is not None else tr("Add a mic first")))
        self.push_key = KeyBox(QKeySequence(audio.push_key))
        self.push_key.setToolTip(tr("Click, press the key to hold, then Enter"))
        self.push_note = QLabel()
        self.push_note.setStyleSheet(f"color: {theme.WARN}")
        key_row = QHBoxLayout()
        key_row.setSpacing(10)
        key_row.addWidget(self.push_key)
        key_row.addWidget(self.push_note, 1)
        form.addRow(tt("Key"), key_row)
        release, unit = [(ms, f"{ms} ms") for ms in PUSH_RELEASE_MS], ""
        if self.only:  # (0.8 flat, Petal pc-08 set 16) the unit outside the pick
            release, unit = bare_units(release)
        self.push_release = Segmented(release, int(audio.push_release_ms))
        self.push_release.setToolTip(tr("Letting go counts this much later, so the end of a word isn't cut off"))
        form.addRow(tt("Let go after"), with_unit(self.push_release, unit))
        self._push_rows = (self.push_key, self.push_release)
        wide = max(self.push_mode.sizeHint().width(), self.push_release.sizeHint().width())
        for box in (self.push_mode, self.push_key) if self.only else (self.push_mode, *self._push_rows):
            box.setFixedWidth(wide)  # one width, so their right edges line up
        self.push_mode.picked.connect(self._push_changed)
        self.push_key.keySequenceChanged.connect(self._push_changed)
        self._push_changed()
        self._follow(self.push_mode, self.push_key, self.push_release)
        if mic is None:
            self.push_mode.setEnabled(False)
        return flat_rows(group, tt("Hotkey"), top_line=False) if self.only else group

    def push_key_text(self) -> str:
        from PySide6.QtGui import QKeySequence

        return self.push_key.keySequence().toString(QKeySequence.SequenceFormat.PortableText)

    def _push_changed(self, *_args) -> None:
        """The key and Let go after are for when it's on; say so when it's on with no key, or a key that's taken."""
        from sprigcast.app import hotkeys

        on = self.push_mode.value() != "off"
        for widget in self._push_rows:
            widget.setEnabled(on)
        key = self.push_key_text()
        used = next((a for a, combo in (self.collection.hotkeys or {}).items() if key and combo == key), "")
        note = ""
        if on and not key:
            note = "Pick a key"
        elif key and hotkeys.taken_by(key):
            note = hotkeys.taken_by(key)
        elif key and used:
            note = "A hotkey uses this key too"
        self.push_note.setText(tr(note))

    def _with_meter(self, source: SourceConfig, combo: QComboBox) -> QWidget:
        """The device's list with its level beside it (when Settings was given levels to show)."""
        if self._levels is None:
            return combo
        holder = QWidget()
        row = QHBoxLayout(holder)
        # A pixel above and below: at 125% and 150% Windows scaling the holder came out a device pixel shorter than
        # the list inside, which lost its bottom edge (user, test build 23).
        row.setContentsMargins(0, 1, 0, 1)
        row.setSpacing(14)
        combo.setFixedWidth(device_box_width(combo))  # short, as in mockup 30: the level bar takes the rest
        row.addWidget(combo)
        meter = LevelDots()
        self.meters[source.id] = meter
        row.addWidget(meter, 1)
        return holder

    def _global_toggled(self, on: bool) -> None:
        for row in self.global_rows:
            row.setEnabled(on)
        global_ids = set(self.collection.global_device_ids())
        for source_id, meter in self.meters.items():
            if source_id in global_ids:
                meter.setEnabled(on)
                meter.update()

    # Tracks ------------------------------------------------------------------------------

    def _tracks(self, recording: bool) -> QWidget:
        group = QGroupBox("" if self.only else tt("Tracks"))  # (alone on its page: the rail names it)
        box = QVBoxLayout(group)
        box.setContentsMargins(0, 0, 0, 0)  # the card's own padding (settings_window style) is enough
        box.setSpacing(12)
        # (0.8 flat, Petal pc-08 set 16) on the Sound window: All Sounds' table, column names on a tinted bar and a
        # hairline under each track, edge to edge
        table = _SoundTable() if self.only else QFrame()
        table.setObjectName("soundTable")  # rows sit in the card (mockup 33)
        grid = QGridLayout(table)
        grid.setContentsMargins(*((TABLE_EDGE, 0, TABLE_EDGE, 0) if self.only else (0, 0, 0, 0)))
        grid.setHorizontalSpacing(28)
        grid.setVerticalSpacing(10)
        lines = []
        if self.only:
            group.setObjectName("bareGroup")
            grid.setRowMinimumHeight(0, 34)  # the column bar
        for col, text in enumerate(("#", "Name", "What's on it", "In recordings")):
            grid.addWidget(_head(text), 0, col)
        audio, kept = self.collection.audio, set(self.collection.recording.audio_tracks)
        self.track_names: list[QLineEdit] = []
        self.track_kept: list[QCheckBox] = []
        self.track_chips: list[ChipRow] = []
        for n in range(1, len(AUDIO_TRACKS) + 1):
            line = _line()
            if self.only:  # drawn by the table, under each track (the bar has its own foot line)
                line.setObjectName("soundLine")
                lines.append(line)
            if not (self.only and n == 1):  # (Petal) the first track as tall as the rest under the bar
                grid.addWidget(line, 2 * n - 1, 0, 1, 4)
            number = QLabel(str(n))
            number.setObjectName("audioName")
            number.setMinimumWidth(14)
            grid.addWidget(number, 2 * n, 0)
            name = QLineEdit(audio.track_name(n))
            name.setPlaceholderText(tr(TRACK_NAMES[n - 1]))
            name.setMaxLength(24)
            name.setToolTip(tr(TRACK_TIPS[n - 1]))
            name.setFixedWidth(190)
            grid.addWidget(name, 2 * n, 1)
            chips = ChipRow()
            grid.addWidget(chips, 2 * n, 2)
            keep = Switch()
            keep.setChecked(n in kept)
            # Any of them, track 1 too: game on 3 and mic on 4 keeps just those two (user 2026-12-15). The last one
            # on stays on, since a recording always has sound.
            keep.setEnabled(not recording)
            keep.setToolTip(tr(TRACK_TIPS[n - 1]))
            keep.toggled.connect(lambda on, k=keep: self._keep_one_track(k, on))
            grid.addWidget(keep, 2 * n, 3, alignment=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            self.track_names.append(name)
            self.track_kept.append(keep)
            self.track_chips.append(chips)
        if self.only:
            last = _line()
            last.setObjectName("soundLine")
            grid.addWidget(last, 2 * len(AUDIO_TRACKS) + 1, 0, 1, 4)
            table.lines = lines[1:] + [last]  # (the first is left out: the bar's own foot line)
        self._kept_loaded = [n for n, keep in enumerate(self.track_kept, 1) if keep.isChecked()]
        self._follow(*self.track_names, *self.track_kept)
        grid.setColumnStretch(2, 1)
        box.addWidget(table)
        if recording:
            box.addWidget(_hint("Stop the recording to change which tracks it keeps."))
        self.track_names[1].setToolTip(tr("Track 2 leaves music out, so uploads don't get copyright strikes."))
        self._fill_chips()
        return group

    def sounds_on_track(self, number: int) -> list[str]:
        """Names of the sounds on track 1-5: as ticked in Sounds where that row is made, else as saved."""
        return [name for _sid, name in self._on_track(number)]

    def _on_track(self, number: int) -> list[tuple[str, str]]:
        """(id, name) of each sound on track 1-5."""
        names = []
        for source in self.collection.sources:
            if not has_sound(source) or self.collection.device_off(source):
                continue
            ticks, row = getattr(self, "track_ticks", {}).get(source.id), getattr(self, "sound_rows", {}).get(source.id)
            if ticks is not None and row is not None:
                on = ticks[number - 1].isChecked() and row["hear"].currentData() != "only"
                on = on and (number != 2 or ticks[0].isChecked())  # VOD-safe is a part of track 1
            else:
                on = on_track(source, number)
            if on:
                names.append((source.id, source.name))
        return names

    def _keep_one_track(self, keep, on: bool) -> None:
        """The last track kept in recordings stays on: a recording always has sound."""
        if not on and not any(k.isChecked() for k in self.track_kept):
            keep.setChecked(True)

    def _fill_chips(self) -> None:
        """What's on each track, from the Sounds ticks as they stand (asked again each time Tracks is shown)."""
        wanted = [self._on_track(n) for n in range(1, len(self.track_chips) + 1)]
        if wanted == getattr(self, "_chips_shown", None):
            return
        self._chips_shown = wanted
        from sprigcast.app.sound_card import GROUP_COLOURS

        colours = {s.name: GROUP_COLOURS.get(self._type_of(s), theme.MUTED) for s in self.collection.sources if has_sound(s)}
        for number, (chips, pairs) in enumerate(zip(self.track_chips, wanted), 1):
            names = [name for _sid, name in pairs]
            ids = {name: sid for sid, name in pairs}
            while chips.count():
                item = chips.takeAt(0)
                if item.widget() is not None:
                    item.widget().deleteLater()
            shown = names[:CHIPS_SHOWN]
            for text in shown or ["Nothing yet"]:
                chip = QLabel(text if shown else tt(text), self)
                if shown:  # the sound's type dot, then its name (mockup 33)
                    import html

                    chip.setObjectName("audioChip")
                    chip.ensurePolished()  # measured in the chip's own font, not the app's (GNOME's 11 pt cut
                    metrics = chip.fontMetrics()  # "Desktop aud…" on Lichen's Ubuntu, build 19)
                    room = max(CHIP_TEXT_PX, metrics.horizontalAdvance(tr("Desktop audio")) + 2)
                    cut = metrics.elidedText(text, Qt.TextElideMode.ElideRight, room)
                    chip.setAccessibleName(cut)  # the name alone, for screen readers (the text has the dot too)
                    chip.setTextFormat(Qt.TextFormat.RichText)
                    chip.setText(f'<span style="color:{colours.get(text, theme.MUTED)}">●</span>&nbsp; {html.escape(cut)}'
                                 f'&nbsp;&nbsp;<span style="color:{theme.LABEL}">×</span>')
                    chip.setToolTip(tr("Take {name} off this track", name=text))
                    chip.setCursor(Qt.CursorShape.PointingHandCursor)
                    chip.mousePressEvent = (lambda _e, sid=ids.get(text), n=number:
                                            QTimer.singleShot(0, self, lambda: self.set_on_track(sid, n, False)))
                else:
                    chip.setStyleSheet(f"color: {theme.LABEL}; font-weight: 600;")
                chips.addWidget(chip)
            if len(names) > len(shown):
                more = QLabel(tt("+{value} more", value=len(names) - len(shown)), self)
                more.setObjectName("chipMore")
                more.setProperty("extra", len(names) - len(shown))
                more.setProperty("names", names[len(shown):])
                more.setToolTip(", ".join(names[len(shown):]))
                more.setStyleSheet(f"color: {theme.LABEL}; font-weight: 600;")
                chips.addWidget(more)
            add = QPushButton("+", self)  # put a sound on this track (user 2026-12-02)
            add.setObjectName("trackAdd")
            add.setAutoDefault(False)
            add.setCursor(Qt.CursorShape.PointingHandCursor)
            add.setToolTip(tr("Add a sound to this track"))
            add.setAccessibleName(tr("Add a sound to track {n}", n=number))
            add.clicked.connect(lambda _c=False, n=number, b=add: self._add_menu(n, b))
            chips.addWidget(add)
            chips.addStretch(1)

    def _add_menu(self, number: int, button: QPushButton) -> None:
        """The sounds not yet on this track, to put one on."""

        from sprigcast.app.sound_card import GROUP_COLOURS
        from sprigcast.app.sound_strips import _dot

        on = {sid for sid, _name in self._on_track(number)}
        menu = V1Menu("", button)
        menu.setProperty("menuPlain", True)  # a list of names: no job tiles
        for source in sorted(self.collection.sources, key=lambda s: s.name.lower()):
            if not has_sound(source) or self.collection.device_off(source) or source.id in on:
                continue
            menu.addAction(_dot(GROUP_COLOURS.get(self._type_of(source), theme.MUTED)), source.name,
                           lambda sid=source.id: self.set_on_track(sid, number, True))
        if menu.isEmpty():
            menu.addAction(tr("Every sound is on it")).setEnabled(False)
        menu.popup(button.mapToGlobal(button.rect().bottomLeft()))

    def set_on_track(self, source_id: str | None, number: int, on: bool) -> None:
        """Put a sound on a track or take it off (Tracks' chips): the same tick as its row in Sounds."""
        if source_id is None:
            return
        self.finish()  # every sound row made, so its ticks hold the change and Save keeps it
        ticks = getattr(self, "track_ticks", {}).get(source_id)
        row = getattr(self, "sound_rows", {}).get(source_id)
        if not ticks or row is None:  # (Tracks on a page of its own: no rows, straight on the sound)
            source = next((s for s in self.collection.sources if s.id == source_id), None)
            if source is None:
                return
            if on and is_monitor_only(source):
                source.settings = {**source.settings, "monitor": True}
            if on and number == 2:
                put_on_track(source, 1, True)  # VOD-safe is a part of track 1
            put_on_track(source, number, on)
            self._chips_shown = None
            self._fill_chips()
            self._touched()
            return
        if on and row["hear"].currentData() == "only":
            row["hear"].setCurrentIndex(row["hear"].findData(True))  # "Only" (just me) is on no track
        if on and number == 2 and not ticks[0].isChecked():
            ticks[0].setChecked(True)  # VOD-safe is a part of track 1
        ticks[number - 1].setChecked(on)
        self._chips_shown = None
        self._fill_chips()

    # Sounds: one row per sound ---------------------------------------------------------------

    HEAR = (("Off", False), ("On", True), ("Only", "only"))  # as the Live sound card says

    def _grid(self) -> QWidget:
        # (0.8 flat, Petal pc-08 set 14) alone on its page of the Sound window, the table starts at its column bar:
        # the rail already says "All Sounds"
        group = QGroupBox("" if self.only else tt("Sounds"))
        if self.only:
            group.setObjectName("bareGroup")
        box = QVBoxLayout(group)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(10)
        sounds = [s for s in self.collection.sources if has_sound(s) and not self.collection.device_off(s)]
        self.track_ticks: dict[str, list[QCheckBox]] = {}
        self.sound_rows: dict[str, dict] = {}
        if not sounds:
            box.addWidget(_hint(tr("No sounds yet.")))
            return group
        self._sound_type = {s.id: self._type_of(s) for s in sounds}
        self._sound_name = {s.id: s.name for s in sounds}
        self._cells: dict[str, list[tuple[int, QWidget]]] = {}  # each row's boxes, with their column
        self._lines: dict[str, QFrame] = {}
        self._sound_bar = self._sound_filter()  # above the card (mockup 31), put there by build_tab
        table = _SoundTable()
        table.setObjectName("soundTable")
        grid = QGridLayout(table)
        grid.setContentsMargins(TABLE_EDGE, 0, TABLE_EDGE, 0)  # the bar and the lines run to the edges behind it
        grid.setRowMinimumHeight(0, 34)  # the column bar
        grid.setHorizontalSpacing(12)  # (16 px didn't fit a 1024 px screen with long sound names)
        grid.setVerticalSpacing(8)
        tracks = len(AUDIO_TRACKS)
        self._heads = []
        for col, text in enumerate(("Sound", "Volume", "Balance", "Mono", "Delay", "Monitor", "Goes to", "Mute")):
            head = _head(text)
            self._heads.append(head)
            grid.addWidget(head, 0, col)
        for row, source in enumerate(sounds, 1):
            line = self._lines[source.id] = _line()
            line.setObjectName("soundLine")  # its place in the table; the table draws it edge to edge
            grid.addWidget(line, 2 * row + 1, 0, 1, 8)
        table.lines = list(self._lines.values())
        self._filter_sounds()
        self._rows_waiting = [(grid, row, source, tracks) for row, source in enumerate(sounds, 1)]
        for _ in range(min(self.ROWS_NOW, len(self._rows_waiting))):
            self._sound_row(*self._rows_waiting.pop(0))
        # The rest half a row a tick: a whole row was still 57-78 ms a tick on the PC while live (2026-11-18).
        self._rows_waiting = [(*args, half) for args in self._rows_waiting for half in (1, 2)]
        # The table shows once a screenful of rows is made, all at once: shown from the first row, the list was
        # seen filling in one row at a time (user 2026-11-20). The rest are made below, off screen.
        self._sound_table = table
        self._rows_to_show = min(self.SCREEN_ROWS, len(sounds)) * 2 - self.ROWS_NOW * 2
        if self._rows_waiting and self._rows_to_show > 0:
            table.setVisible(False)
        if self._rows_waiting:
            from PySide6.QtCore import QTimer

            QTimer.singleShot(self.ROW_GAP_MS, self, self._more_rows)
        self._sound_grid = grid
        self._spread_columns()
        box.addWidget(table)
        return group

    # Sound rows made with the tab; the rest a few per tick (ROWS_PER_TICK). None now: two rows (~100 calls into Qt)
    # made with the page were most of the 61 ms the Sound gear took to open on the PC while live (2026-11-19).
    ROWS_NOW = 0
    ROWS_PER_TICK = 1  # three were 136 ms a tick on the PC while live (2026-11-18): each row is ~50 calls into Qt
    TICK_MS = 8  # more halves in a tick while they're quick; a slow PC still makes one a tick
    # Never 0 between ticks. On Windows a 0 ms timer is a posted event, handled ahead of the window's paints and
    # every real timer, so a chain of them held the whole list: Settings from the Sound gear didn't answer for
    # 285-340 ms every open (PC 2026-11-20, build 44785036541), the beat that watches the window starved with it.
    # A 1 ms timer is a real timer: paints, clicks and other timers go first, then the next tick.
    ROW_GAP_MS = 1
    SCREEN_ROWS = 12  # about what the Sounds tab shows without scrolling

    def _more_rows(self) -> None:
        """More sound rows, a little at a time with only a timer tick in between (a 15 ms gap after every half row
        made a long list take seconds; none at all froze the window while the list was made, see ROW_GAP_MS). All of them at once (6 boxes and up to 5 ticks each) held the window 263 ms on
        the PC while live (2026-11-18 pop-up sweep)."""
        import time

        waiting = self._rows_waiting
        end = time.perf_counter() + self.TICK_MS / 1000
        made = 0
        while waiting and (made < self.ROWS_PER_TICK or time.perf_counter() < end):
            self._sound_row(*waiting.pop(0))
            made += 1
        self._rows_to_show = getattr(self, "_rows_to_show", 0) - made
        table = getattr(self, "_sound_table", None)
        if table is not None and table.isHidden() and (self._rows_to_show <= 0 or not waiting):
            table.setVisible(True)
        if waiting:
            from PySide6.QtCore import QTimer

            QTimer.singleShot(self.ROW_GAP_MS, self, self._more_rows)

    def _tag_width(self, tag: QLabel) -> int:
        """The type column's width: the widest type word here, measured once."""
        if not getattr(self, "_tag_w", 0):
            from sprigcast.app.sound_card import GROUPS

            self._tag_w = max(tag.fontMetrics().horizontalAdvance(tr(g)) for g in GROUPS) + 6
        return self._tag_w

    def _sound_row(self, grid: QGridLayout, row: int, source: SourceConfig, tracks: int, half: int = 0) -> None:
        """A sound's row; half 1 or 2: its first boxes (name to sync offset) or the rest (listeners, tracks)."""
        st = source.settings
        if half == 2:
            volume, mono, balance, sync = self._first_halves.pop(source.id)
            self._row_rest(grid, row, source, tracks, st, volume, mono, balance, sync)
            return
        at = 2 * row  # (the odd row after it is the hairline under this sound)
        from sprigcast.app.sound_card import GROUP_COLOURS

        from sprigcast.app.live_stage import Elided

        # (Lichen, Ubuntu 1280: "Deskt", "Backgrour") a long name ends in "…", never cut mid-letter; the tip has it
        name = Elided(source.name)
        name.setObjectName("audioName")
        # (Petal 417) the name takes the column's room and the type sits in a column of its own at its end, so the
        # types line up down the table whatever each name's length
        name.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        name.setMinimumWidth(40)
        kind = self._sound_type.get(source.id, "")
        who = QWidget()  # the type's dot, the name, the type (mockup 31)
        who_row = QHBoxLayout(who)
        who_row.setContentsMargins(0, 0, 0, 0)
        who_row.setSpacing(8)
        dot = QLabel()
        dot.setFixedSize(8, 8)
        dot.setStyleSheet(f"background: {GROUP_COLOURS.get(kind, theme.MUTED)}; border-radius: 4px;")
        tag = QLabel(tr(kind))
        tag.setObjectName("audioTag")
        who_row.addWidget(dot)
        tag.setFixedWidth(self._tag_width(tag))
        who_row.addWidget(name, 1)
        who_row.addWidget(tag)
        grid.addWidget(who, at, 0)
        # (Lichen, 0.6 test build 2, Ubuntu 1280: "Desktop au…") the Sound column keeps room for its names, up to
        # NAME_ROOM each; the sliders give up the rest (bold names, so measured a little wide)
        words = round(name.fontMetrics().horizontalAdvance(source.name) * 1.08)
        room = 8 + 8 + min(self.NAME_ROOM, words) + 8 + tag.width()
        if room > grid.columnMinimumWidth(0):
            grid.setColumnMinimumWidth(0, room)
        self.__dict__.setdefault("name_labels", {})[source.id] = name  # renamed in place when its device changes
        volume = DbSlider(float(st.get("volume_db", 0.0) or 0.0))
        grid.addWidget(volume, at, 1)
        balance = QSlider(Qt.Orientation.Horizontal)
        balance.setObjectName("balance")
        balance.setRange(-100, 100)
        balance.setValue(round(float(st.get("balance", 0.0) or 0.0) * 100))
        balance.setMinimumWidth(56)
        balance.setMaximumWidth(150)
        balance.setToolTip(tr("Left / right"))
        side = QWidget()  # the slider and where it sits in words ("Center"), as mockup 31
        side_row = QHBoxLayout(side)
        side_row.setContentsMargins(0, 0, 0, 0)
        side_row.setSpacing(12)
        where = QLabel()
        where.setObjectName("audioSide")
        where.setMinimumWidth(52)

        def _side(v, b=balance, label=where):
            text = tr("Center") if not v else tr("{pct}% L", pct=abs(v)) if v < 0 else tr("{pct}% R", pct=v)
            label.setText(text)
            b.setToolTip(text)

        _side(balance.value())
        balance.valueChanged.connect(_side)
        side_row.addWidget(balance)
        side_row.addWidget(where)
        grid.addWidget(side, at, 2)
        mono = QCheckBox()
        mono.setChecked(bool(st.get("mono", False)))
        grid.addWidget(mono, at, 3, alignment=_CENTRE)
        sync = QSpinBox()
        sync.setObjectName("audioDelay")
        sync.setRange(0, 2000)
        sync.setSingleStep(10)
        sync.setValue(int(st.get("delay_ms", 0) or 0))
        sync.setAlignment(Qt.AlignmentFlag.AlignHCenter)  # (the theme then gives the number room on both sides)
        # As wide as "2000 ms" in this PC's font, every row the same (Lichen, Ubuntu V1 build 11: the rows made
        # before the window showed were widened to Qt's hint, 116 px, the rest stayed 80); fit_texts leaves it
        sync.setFixedWidth(self._delay_width(sync))
        sync.setProperty("snug", True)
        sync.setToolTip(tr("Hold this sound back to line it up with a camera that runs late"))
        late = QWidget()  # the box with its unit outside it (0.8 flat, Petal pc-08 set 14)
        late_row = QHBoxLayout(late)
        late_row.setContentsMargins(0, 0, 0, 0)
        late_row.setSpacing(6)
        late_row.addWidget(sync)
        ms = QLabel(tr("ms"))
        ms.setObjectName("audioUnit")
        late_row.addWidget(ms)
        late_row.addStretch(1)
        grid.addWidget(late, at, 4)
        self._cells[source.id] = [(0, who), (1, volume), (2, side), (3, mono), (4, late)]
        self._show_row(source.id)
        if half == 1:
            self.__dict__.setdefault("_first_halves", {})[source.id] = (volume, mono, balance, sync)
            return
        self._row_rest(grid, row, source, tracks, st, volume, mono, balance, sync)

    def _delay_width(self, box) -> int:
        """The Delay boxes' one width: its longest value in its own bold, its padding, its number room, its edge."""
        if getattr(self, "_delay_w", None) is None:
            from PySide6.QtGui import QFont, QFontMetrics

            from sprigcast.app.theme import NUMBER_PAD

            bold = QFont(box.font())
            bold.setWeight(QFont.Weight.DemiBold)
            self._delay_w = max(56, QFontMetrics(bold).horizontalAdvance("2000") + 2 * 10 + NUMBER_PAD + 4)
        return self._delay_w

    def _row_rest(self, grid, row, source, tracks, st, volume, mono, balance, sync) -> None:
        hear = QComboBox()
        hear.setObjectName("audioHear")  # a field like Delay: black in Dark, white in Light (user 2026-12-03)
        hear.setCursor(Qt.CursorShape.PointingHandCursor)
        current = st.get("monitor", False)
        for text, value in self.HEAR:
            hear.addItem(tr(text), value)
        hear.setCurrentIndex(2 if current == "only" else 1 if current else 0)
        hear.setEnabled(source.kind != "audio_output")  # desktop sound already plays on your speakers
        from sprigcast.audio import split

        if split.split_enabled(self.collection) and split.split_member(source):
            hear.setEnabled(False)  # its App Split channel says who hears it: one place, not two (user 2026-12-15)
            hear.setToolTip(tr("Set in App Split's {channel} channel", channel=split.channel_of(source)))
        hear.setMinimumWidth(104)
        hear.setMaximumWidth(150)
        hear.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        grid.addWidget(hear, 2 * row, 5)
        ticks = []
        have = planned_tracks(source)  # (Just me shows where it goes once it's back) once a row, not once a tick (on_track asks for all of them each time)
        names = self._track_names(tracks)
        pills = QHBoxLayout()
        pills.setSpacing(6)
        # The stream and clips are their own mixes, not recording tracks: each gets its own pill, so a sound
        # taken off every track can leave the stream too (PC 2026-11-20: Desktop stayed on stream and clips).
        mixes = {}
        for key, text, tip in (("stream", "Stream", "the stream"), ("clips", "Clips", "saved clips")):
            pill = QPushButton(tt(text))
            pill.setObjectName("mixPill")
            pill.setCheckable(True)
            pill.setAutoDefault(False)
            pill.setChecked(key in have)
            pill.setToolTip(tr("{name} on {tip}", name=source.name, tip=tr(tip)))
            if pills.count():
                pills.addStretch(1)
            pills.addWidget(pill)
            mixes[key] = pill
        pills.addStretch(2)  # the mixes, then the tracks: two groups across the column (user 2026-12-03)
        for n in range(1, tracks + 1):
            tick = QPushButton(str(n))
            tick.setObjectName("trackPill")
            tick.setCheckable(True)
            tick.setAutoDefault(False)
            tick.setChecked(AUDIO_TRACKS[n - 1] in have)
            tick.setToolTip(tr("{name} on {value} (track {n})", name=source.name, value=names[n - 1], n=n))
            if n > 1:
                pills.addStretch(1)  # spread over the room, never one cramped run (user 2026-12-03)
            pills.addWidget(tick)
            ticks.append(tick)
        pills.addStretch(4)  # and a clear margin before Mute
        grid.addLayout(pills, 2 * row, 6)
        pills.setSpacing(6)  # the least room; the stretches spread them on a wide window (user 2026-12-03)
        mute = _mute_button(bool(st.get("muted", False)))
        mute.setToolTip(tr("Mute {name}", name=source.name))
        mute.setAccessibleName(tr("Mute {name}", name=source.name))
        grid.addWidget(mute, 2 * row, 7, alignment=_CENTRE)
        self.track_ticks[source.id] = ticks
        self._cells.setdefault(source.id, []).extend(
            [(5, hear), *((6, w) for w in (*mixes.values(), *ticks)), (7, mute)])
        self._show_row(source.id)
        self.sound_rows[source.id] = {"volume": volume, "mono": mono, "balance": balance, "sync": sync,
                                      "hear": hear, "mute": mute, **mixes,
                                      "vod": bool(st.get("vod", not is_music(source)))}
        self._follow(volume, mono, balance, sync, hear, mute, *mixes.values(), *ticks)
        for pill in mixes.values():
            pill.setEnabled(current != "only")
        if len(ticks) > 1:
            ticks[1].toggled.connect(lambda on, sid=source.id, t=ticks[1]: t.isEnabled() and
                                     self.sound_rows[sid].__setitem__("vod", on))
        ticks[0].toggled.connect(lambda _on, sid=source.id: self._row_ticks(sid))
        hear.currentIndexChanged.connect(lambda _i, sid=source.id: self._row_ticks(sid))
        only_me = current == "only"  # as _row_ticks would find it, without asking Qt back
        first = ticks[0].isChecked() if ticks else False
        for n, tick in enumerate(ticks, 1):
            if only_me or (n == 2 and not first):
                tick.setEnabled(False)
            if n == 2 and not first:
                tick.setChecked(False)  # VOD-safe is part of track 1: never shown on while it can't be

    # Finding a sound ----------------------------------------------------------------------
    # A long list (57 sounds on the PC, 2026-11-20) was "overwhelming": Find narrows it by name, Type to one sound
    # type, and the columns come in two views so a row always fits the page (no sideways scrolling).
    VIEWS = (("levels", "Levels"), ("routing", "Routing"))  # one word each (user 2026-12-02)
    VIEW_COLUMNS = {"levels": {0, 1, 2, 3, 4, 7}, "routing": {0, 5, 6, 7}}
    VIEW_KEY = "settings/audio_sounds_view"

    @staticmethod
    def _type_of(source: SourceConfig) -> str:
        from sprigcast.app.sound_card import type_of
        from sprigcast.audio.split import sound_home

        return type_of(str(source.settings.get("group") or sound_home(source.name, source.kind)))

    def _sound_filter(self) -> QHBoxLayout:
        from PySide6.QtCore import QSettings

        from sprigcast.app.sound_card import GROUP_COLOURS, GROUPS
        from sprigcast.app.sound_strips import _dot

        bar = QHBoxLayout()
        bar.setContentsMargins(0, 0, 0, 0)
        bar.setSpacing(10)
        self.sound_find = QLineEdit()
        self.sound_find.setPlaceholderText(tt("Find a sound"))
        self.sound_find.setClearButtonEnabled(True)
        self.sound_find.setAccessibleName(tt("Find a sound"))
        self.sound_find.setMinimumWidth(110)
        self.sound_find.setMaximumWidth(230)
        self.sound_find.textChanged.connect(lambda _t: self._filter_sounds())
        bar.addWidget(self.sound_find, 1)
        # All / This Bloom (mockup 31): only the sounds heard in the bloom on air now
        self._in_bloom = {sid for sid in self._sound_name if sid not in self.collection.sounds_off_air()}
        self.sound_scope = Segmented([("all", tr("All {n}", n=len(self._sound_name))), ("bloom", tt("This bloom"))], "all")
        self.sound_scope.picked.connect(lambda _v: self._filter_sounds())
        bar.addWidget(self.sound_scope)
        self.sound_type = QPushButton()
        self.sound_type.setAutoDefault(False)
        self.sound_type.setCursor(Qt.CursorShape.PointingHandCursor)
        self.sound_type.setAccessibleName(tr("Type"))
        try:  # the soft chevron, as mockup 31's All Types ⌄
            chevron = (f"QPushButton::menu-indicator {{ image: url({theme.nature_pictures()['chevron']});"
                       " subcontrol-origin: padding; subcontrol-position: right center; right: 10px;"
                       " width: 10px; height: 10px; }")
        except OSError:
            chevron = ""
        # (Petal 417) a pick, so the field look of the other drop-downs, not a raised button
        self.sound_type.setStyleSheet(
            f"QPushButton {{ background: {theme.FIELD}; color: {theme.TEXT_BRIGHT}; border: 1px solid {theme.FIELD_EDGE};"
            " border-radius: 9px; padding: 0px 30px 0px 14px; min-height: 30px; font-weight: 600; }"
            f"QPushButton:hover, QPushButton:focus {{ border-color: {theme.ACCENT}; }}" + chevron)
        menu = V1Menu("", self.sound_type)
        menu.setProperty("menuPlain", True)  # a list of names: no job tiles
        counts = {g: sum(t == g for t in self._sound_type.values()) for g in GROUPS}
        menu.setMinimumWidth(220)
        self.sound_type_rows: dict[str, QWidget] = {}
        self.sound_type_actions = {"": self._type_row(menu, "", tt("All types"), None, None)}
        menu.addSeparator()
        for g in GROUPS:  # the count at the right, as a hint (mockup 40, Type filter)
            self.sound_type_actions[g] = self._type_row(menu, g, tr(g), GROUP_COLOURS[g], counts[g])
        self.sound_type.setMenu(menu)
        bar.addWidget(self.sound_type)
        view = str(QSettings().value(self.VIEW_KEY, "levels"))
        self.sound_view_shown = view if view in self.VIEW_COLUMNS else "levels"
        self.sound_view = Segmented(list(self.VIEWS), self.sound_view_shown)
        self.sound_view.picked.connect(self._pick_sound_view)
        bar.addWidget(self.sound_view)
        bar.addStretch(0)
        self.sound_count = QLabel()
        self.sound_count.setObjectName("audioCount")
        self.sound_count.setStyleSheet(f"color: {theme.LABEL}; font-weight: 600;")
        bar.addWidget(self.sound_count)
        self._pick_sound_type("", filter_now=False)
        return bar

    def _type_row(self, menu, key: str, text: str, colour: str | None, count: int | None):
        """One row of the Type menu: the type's dot, name and count; the one showing is lit green with a tick
        (user 2026-12-02: plain bold didn't say which one is picked)."""
        from PySide6.QtWidgets import QWidgetAction

        row = QWidget(menu)
        row.setObjectName("typeRow")
        row.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        row.setCursor(Qt.CursorShape.PointingHandCursor)
        line = QHBoxLayout(row)
        line.setContentsMargins(12, 7, 12, 7)
        line.setSpacing(10)
        dot = QLabel(row)
        dot.setFixedSize(10, 10)
        if colour:
            dot.setStyleSheet(f"background: {colour}; border-radius: 5px;")
        name = QLabel(text, row)
        name.setObjectName("typeName")
        line.addWidget(dot)
        line.addWidget(name, 1)
        if count is not None:
            amount = QLabel(str(count), row)
            amount.setObjectName("typeCount")
            line.addWidget(amount)
        tick = QLabel("✓", row)
        tick.setObjectName("typeTick")
        tick.setFixedWidth(14)
        line.addWidget(tick)
        action = QWidgetAction(menu)
        action.setDefaultWidget(row)
        action.setText(text)
        action.triggered.connect(lambda _c=False, k=key: self._pick_sound_type(k))
        row.mousePressEvent = lambda _e, a=action: (a.trigger(), menu.close())
        menu.addAction(action)
        self.sound_type_rows[key] = row
        return action

    def _light_type_rows(self) -> None:
        t = theme
        for key, row in getattr(self, "sound_type_rows", {}).items():
            on = key == getattr(self, "sound_type_shown", "")
            back = t.SELECT_BG if on else "transparent"
            ink = t.SELECT_TEXT if on else t.TEXT_BRIGHT
            row.setStyleSheet(
                f"QWidget#typeRow {{ background: {back}; border-radius: 9px; }}"
                f"QWidget#typeRow:hover {{ background: {t.SELECT_BG if on else t.RAISED}; }}"
                f"QLabel#typeName {{ color: {ink}; font-weight: {700 if on else 500}; background: transparent; }}"
                f"QLabel#typeCount {{ color: {ink if on else t.LABEL}; background: transparent; }}"
                f"QLabel#typeTick {{ color: {ink}; font-weight: 800; background: transparent; }}")
            row.findChild(QLabel, "typeTick").setText("✓" if on else "")  # (kept wide: the counts stay in line)

    def _pick_sound_type(self, group: str, filter_now: bool = True) -> None:
        from sprigcast.app.sound_card import GROUP_COLOURS
        from sprigcast.app.sound_strips import _dot

        self.sound_type_shown = group
        self._light_type_rows()
        self.sound_type.setText(tt(group or "All types"))
        self.sound_type.setIcon(_dot(GROUP_COLOURS[group]) if group else QIcon())
        if filter_now:
            self._filter_sounds()

    def _pick_sound_view(self, view: str) -> None:
        from PySide6.QtCore import QSettings

        self.sound_view_shown = view
        QSettings().setValue(self.VIEW_KEY, view)
        self._filter_sounds()

    def sound_shown(self, source_id: str) -> bool:
        """Whether a sound's row passes Find and Type."""
        text = self.sound_find.text().strip().casefold() if hasattr(self, "sound_find") else ""
        if text and text not in self._sound_name.get(source_id, "").casefold():
            return False
        scope = self.sound_scope.value() if hasattr(self, "sound_scope") else "all"
        if scope == "bloom" and source_id not in self._in_bloom:
            return False
        group = getattr(self, "sound_type_shown", "")
        return not group or self._sound_type.get(source_id) == group

    def _show_row(self, source_id: str) -> None:
        keep = self.sound_shown(source_id)
        columns = self.VIEW_COLUMNS[getattr(self, "sound_view_shown", "levels")]
        for col, widget in self._cells.get(source_id, ()):
            widget.setVisible(keep and col in columns)
        line = self._lines.get(source_id)
        if line is not None:
            line.setVisible(keep)

    # How each view shares the card's width (mockup 31-32): the room goes to the sound's name and the controls, so
    # no empty band opens between the last two columns (user 2026-12-02).
    NAME_ROOM = 190  # a sound's name shown whole up to this; longer ones end in "…" (the tip has it)
    SPREAD = {"levels": {0: 3, 1: 4, 2: 3, 3: 1, 4: 1}, "routing": {0: 2, 5: 1, 6: 5}}

    def _spread_columns(self) -> None:
        grid = getattr(self, "_sound_grid", None)
        if grid is None:
            return
        want = self.SPREAD[getattr(self, "sound_view_shown", "levels")]
        for col in range(8):
            grid.setColumnStretch(col, want.get(col, 0))

    def _filter_sounds(self) -> None:
        if not hasattr(self, "_heads"):
            return
        self._spread_columns()
        columns = self.VIEW_COLUMNS[self.sound_view_shown]
        for col, head in enumerate(self._heads):
            head.setVisible(col in columns)
        shown = 0
        for source_id in self._sound_name:
            self._show_row(source_id)
            shown += self.sound_shown(source_id)
        total = len(self._sound_name)
        self.sound_count.setText((tr("{shown} of {total}", shown=shown, total=total) if shown != total else tt("{total} sounds", total=total)))

    def _track_names(self, tracks: int) -> list[str]:
        """The tracks' names, worked out once a build of the page (each row's ticks asked again)."""
        key = (tracks, tuple(getattr(self.collection.audio, "track_names", None) or ()))
        if getattr(self, "_names_for", None) != key:
            self._names_for = key
            self._names = [self.collection.audio.track_name(n) for n in range(1, tracks + 1)]
        return self._names

    def _row_ticks(self, source_id: str) -> None:
        """Just me: on no track. VOD-safe is a part of track 1, so it needs track 1."""
        ticks = self.track_ticks[source_id]
        row = self.sound_rows[source_id]
        only_me = row["hear"].currentData() == "only"
        for n, tick in enumerate(ticks, 1):
            tick.setEnabled(not only_me and (n != 2 or ticks[0].isChecked()))
        if len(ticks) > 1:  # VOD-safe shows what it will be: off without track 1, as it was with it
            ticks[1].setChecked(ticks[0].isChecked() and row["vod"])
        for key in ("stream", "clips"):
            row[key].setEnabled(not only_me)

    # Saving ------------------------------------------------------------------------------

    def apply_to(self, collection: SceneCollection, recording: bool = False, now: bool = False,
                 leaving: bool = False) -> None:
        """Keep what's set here. now: mid-way, as the Sound window does at each change: only the parts made so far,
        and a device set to None stays in the garden until the window closes (leaving): it can still be picked again."""
        if not now:
            self.finish()
        audio = collection.audio
        if audio.global_sources is None:  # pin the global devices before anything else moves
            audio.global_sources = collection.global_device_ids()
        if hasattr(self, "global_on"):
            audio.global_devices = self.global_on.isChecked()
        if hasattr(self, "listen_through"):
            audio.monitor_device = self.listen_through.currentData() or ""
            audio.windows_ducking_off = self.windows_ducking_off.isChecked()
        if hasattr(self, "push_release"):
            audio.push_mode = self.push_mode.value() or "off"
            audio.push_key = self.push_key_text()
            if self.push_release.value() is not None:  # (a time set by hand in the file lights none: left as it is)
                audio.push_release_ms = int(self.push_release.value())
        if hasattr(self, "track_names"):
            audio.track_names = [e.text().strip() or TRACK_NAMES[i] for i, e in enumerate(self.track_names)]
        for source in collection.sources:  # Priority / Turn Down / neither, only where it changed
            role = getattr(self, "duck_role", {}).get(source.id)
            if role is not None and role != duck_role(source):
                source.settings = {**source.settings, "duck_voice": role == "voice", "duck_keep": role == "keep"}
        if hasattr(self, "_duck_loaded"):
            if self.duck_on.isChecked() != self._duck_loaded["ducking"]:  # only what was changed here: More… saves its own
                audio.ducking = self.duck_on.isChecked()
            for field, pick in self.duck_picks.items():
                if pick.value() is not None and float(pick.value()) != self._duck_loaded[field]:
                    setattr(audio, field, float(pick.value()))
            self._duck_loaded = {"ducking": bool(audio.ducking),
                                 **{field: float(getattr(audio, field)) for field in self.duck_picks}}
        kept = [n for n, keep in enumerate(getattr(self, "track_kept", ()), 1) if keep.isChecked()]
        if kept and not recording and kept != self._kept_loaded:  # only if changed here: Recording has the same picker
            collection.recording.audio_tracks = kept
            collection.recording.voice_track = 3 in collection.recording.audio_tracks
            self._kept_loaded = kept
        gone = [s.id for s in collection.sources
                if (combo := self.device_combos.get(s.id)) is not None and combo.currentData() == NO_DEVICE]
        for source_id in () if now and not leaving else gone:  # "None": the sound leaves, global or not
            audio.global_sources = [i for i in audio.global_sources if i != source_id]
            collection.remove_source_if_unused(source_id, sounds_too=True)
        for source in collection.sources:
            combo = self.device_combos.get(source.id)
            if (combo is not None and combo.currentData() != NO_DEVICE
                    and combo.currentData() != source.settings.get("device", "default")):
                set_device(source, combo.currentData())
                label = getattr(self, "name_labels", {}).get(source.id)
                if label is not None:  # the Sounds row says the new name now, not after the page is made again
                    label.setText(source.name)
                    label.setToolTip(source.name)
            row = getattr(self, "sound_rows", {}).get(source.id)
            if row is not None:
                wanted = {"volume_db": round(row["volume"].value(), 1), "mono": row["mono"].isChecked(),
                          "balance": row["balance"].value() / 100, "delay_ms": row["sync"].value(),
                          "monitor": row["hear"].currentData(), "muted": row["mute"].isChecked()}
                defaults = {"volume_db": 0.0, "mono": False, "balance": 0.0, "delay_ms": 0, "monitor": False,
                            "muted": False}
                changed = {k: v for k, v in wanted.items() if source.settings.get(k, defaults[k]) != v}
                if changed:
                    source.settings = {**source.settings, **changed}
            ticks = getattr(self, "track_ticks", {}).get(source.id)
            if ticks is not None and not is_monitor_only(source):
                for n, tick in enumerate(ticks, 1):
                    if tick.isEnabled():  # (VOD-safe without track 1 keeps its own setting for when it's back)
                        put_on_track(source, n, tick.isChecked())
                if row is not None:
                    for key in ("stream", "clips"):
                        have = source_tracks(source)
                        if (key in have) != row[key].isChecked():
                            main = [t for t in have if t in ("stream", "recording", "voice", "clips")]
                            source.settings = {**source.settings, "tracks": [t for t in main if t != key]
                                               + ([key] if row[key].isChecked() else [])}
        self._saw = self._state()
