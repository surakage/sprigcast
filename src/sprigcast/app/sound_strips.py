"""Build's sound strips: every sound as a small upright strip under the canvas.

    Sound ▾
    ╭────────╮ ╭────────╮ ╭────────╮
    │ 🎙 Mic │ │ Music  │ │ Game   │
    │  ▮ ●   │ │  ▮ ●   │ │  ▮ ●   │   level bar with a seed-shaped knob: drag to set the volume
    │  ▮ │   │ │  ▮ │   │ │  ▮ │   │
    │ -3 dB  │ │  0 dB  │ │ muted  │
    │ (🔊) ⋯ │ │ (🔊) ⋯ │ │ (🔇) ⋯ │
    ╰────────╯ ╰────────╯ ╰────────╯

Sound plays in every bloom, so it sits with the canvas rather than in the list of a bloom's leaves.
The name or the gear opens the sound's full controls on the right; double-click the name (or right-click the
strip) to rename it. Right-click also picks
the blooms it plays in, open its filters or remove it. + beside the heading adds a sound. Fold the row away
with the heading. Right-click the empty part of the card to lay them out as rows (a grid that scrolls down) or
faders (upright, scrolling sideways).
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from types import SimpleNamespace

from PySide6.QtCore import QEvent, QObject, QPointF, QRect, QRectF, QSettings, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QIcon, QPainter, QPen
from PySide6.QtWidgets import (
    QBoxLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLineEdit,
    QMenu,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from sprigcast.app import a11y
from sprigcast.app import icons, theme
from sprigcast.app.level_box import BARE_W, LevelBox
from sprigcast.app.sound_card import (  # the garden's sound types: these change in place
    GROUP_COLOURS,
    GROUPS,
    type_of,
)
from sprigcast.core import opening
from sprigcast.core.lang import tr, tt

LOW, HIGH = -60.0, 12.0  # the fader's range, as on the Tune page
NAME_PX, NAME_LEAST_PX = 14, 13  # a strip's name, and as small as it goes before "…" (user 12-25: "really small")
STRIP_W, STRIP_H = 116, 180  # (Dew's sweep 44) wide enough for most names whole (long ones on two lines)
# (user 12-26 picked Petal's "Slimmest", pc-08 strips3) upright sounds are thin columns, no cards: they share the
# card's width evenly between SLIM_LEAST and SLIM_MOST (wider for a name's longest word), and scroll sideways only
# when even that leaves no room. The name takes up to SLIM_LINES lines, the same room on every column.
SLIM_LEAST, SLIM_MOST, SLIM_LINES, SLIM_SIDE, SLIM_GAP = 72, 110, 3, 5, 1
KNOB_R, SLIM_METER_GAP = 7, 8  # (Petal sound-final) a round 14 px knob; the level bar 8 px clear of it
MEDIA_BAR_W, MEDIA_BAR_LEAST = 220, 110  # the picked sound file's line in the Sound bar
SLIM_ICON, SLIM_ICON_BOX = 14, 20  # the flat look's type icon (the mute) and its small plain gear

log = logging.getLogger(__name__)

CELL_LEFT = 10  # a Rows cell's left inner edge (its picked line is 2 px of it)
CELL_LEAST, CELL_MOST = 52, 64  # (Petal sound-final) a Rows cell's height: they share the room between these
KNOB_FILL = "#f7f8f4"
ROW_METER_GAP = 5  # (Petal sound-final) in a Rows cell the level bar lies 5 px under the knob
SLIM_FADER_W = 2 * KNOB_R + 2 + SLIM_METER_GAP + 3 + 1  # the knob, its track and the level bar beside it
ROW_FADER_H = 2 * KNOB_R + 2 + ROW_METER_GAP + 3 + 1
STRIP_WIDE = 156  # as wide as a strip grows for a long name's longer half (two lines: user 12-25 "too much empty space")
# Rows (0.8 flat, Petal pc-08: "a low pane of fader rows"): one line per sound, a column's least width, the gap
# between lines, and as tall as a line grows; ROWS_SHOWN lines are the pane's least height
# (Petal sound-final) Rows cells abut, split by 1 px lines; a column at least ROW_W, wider for the longest name
ROW_W, ROW_GAP, ROW_MOST, ROW_LINE, ROWS_SHOWN = 230, 1, 64, 52, 3
COLUMN_GAP = 1  # between columns of cells: the hairline itself
ROW_NAME_W = 150  # a line's name column, at least: wider for the longest name shown, up to ROW_NAME_MOST
ROW_NAME_MOST = 260
STRIP_SIDE = 6  # a strip's left and right inner edge (8 cut "Desktop audio" to "Desktop a…")
MEDIA_TICK_MS, MEDIA_READ_S, MEDIA_IDLE_S = 250, 1.5, 3.0  # a sound file's line: moved, read playing, read idle
# (user 2026-12-16 "scaled for smaller screen ... so that everything is visible") a short window: the same strips with
# a shorter fader and the where-it-plays line in the tooltip, so Sound stays open and the canvas gets the height
SHORT_STRIP_H = 150
SNUG_SEARCH = 124  # Sound's search in a short window's one-line title row: "Find a sound" still whole
OPENING_LOOK_MS = 500  # while SprigCast opens and Build is hidden: how often its waiting strips look again
STRIPS_AT_ONCE = 4  # new strips made there and then when sounds are added; the rest wait for the next turns
HIDDEN_TURN_MS = 120  # between two turns of strips made while the Sound card isn't on screen
STRIPS_A_TURN = 1  # and this many on each of those (a garden switch makes them all): each new strip going into the
# row held the window 180-230 ms on the PC (Dew, build 14), so one a turn
PAUSE_INK = "#e0901c"  # Live's paused amber (live_stage.PAUSED_INK): a sound file's Pause
BUTTON_PX, ICON_PX = 28, 16  # the round mute and gear buttons, and their icons
FOLD_KEY = "build/sound_strips_open"
PANE_MARGINS, SHORT_MARGINS = (14, 7, 12, 10), (12, 5, 10, 8)  # round the pane's rows; its title sits in the tinted bar
SHOW_KEY = "build/sound_strips_show"  # "all" or "here" (this bloom): the chip you last picked
LOOK_KEY = "build/sound_look"  # "faders" (upright strips) or "rows" (a grid of lying ones)
DEFAULT_LOOK = "rows"  # (0.8, Petal pc-08) a low pane of fader lines until you pick Faders
QUIET_KEY = "build/sound_quiet"  # muted sounds and ones turned all the way down show too
TYPE_KEY = "build/sound_strips_type"  # "" (all types) or a group: the type you last picked


def group_colour(group: str) -> str:
    """The same colour a type has on Live's Sound card."""
    return theme.ink_on(GROUP_COLOURS.get(group, theme.MUTED), theme.RAISED, theme.INK_DOT)  # light: its darker twin


KIND_ICON_W = 9 + 31 + 9 + 2  # the type pill as an icon: its padding, the icon with its chevron, its edges

class Fader(QWidget):
    """An upright level bar with a round knob for the volume: drag it (or click the bar) to set it,
    double-click for 0 dB. The bar fills from the bottom with how loud the sound is."""

    changed = Signal(float)

    def __init__(self, db: float = 0.0):
        super().__init__()
        self.db = db
        self.level = 0.0  # 0..1 of -60..0 dBFS
        self.muted = False
        self.across = False  # (user 2026-12-19) left to right in a strip laid out as a row (Strip.set_row)
        self.slim = False  # (Slimmest) a thin track filled up to the knob, the live level a thin bar beside it
        self.setFixedWidth(34)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)
        self.setCursor(Qt.CursorShape.SizeVerCursor)
        self.setToolTip(tr("Drag to set the volume (double-click: 0 dB)"))

    def set_db(self, rms: float) -> None:
        target = (min(0.0, max(-60.0, rms)) + 60.0) / 60.0
        level = target if target > self.level else max(target, self.level - 0.02)  # falls back slowly
        if abs(level - self.level) > 0.002:
            self.level = level
            self.update()

    def set_across(self, on: bool) -> None:
        """Lying down: quiet at the left, loud at the right; drawn as the upright one, turned a quarter."""
        if on == self.across:
            return
        self.across = on
        if on:
            self.setMinimumWidth(60)
            self.setMaximumWidth(16777215)
            self._fit_size()
            self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            self.setCursor(Qt.CursorShape.SizeHorCursor)
        else:
            self.setMinimumHeight(0)
            self.setMaximumHeight(16777215)
            self._fit_size()
            self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)
            self.setCursor(Qt.CursorShape.SizeVerCursor)
        self.update()

    def set_slim(self, on: bool) -> None:
        """Petal's slim fader (Slimmest upright, the Rows cells across), or the older drawing."""
        if on != self.slim:
            self.slim = on
            self._fit_size()
            self.update()

    def _fit_size(self) -> None:
        if self.across:
            self.setFixedHeight(ROW_FADER_H if self.slim else 28)
        else:
            self.setFixedWidth(SLIM_FADER_W if self.slim else 34)

    def _length(self) -> int:
        return self.width() if self.across else self.height()

    def _along(self, event) -> float:
        """Where the mouse is on the travel, in the upright fader's terms (0 at the top = loud)."""
        return self.width() - event.position().x() if self.across else event.position().y()

    def _span(self) -> tuple[float, float]:
        return 8.0, max(9.0, self._length() - 8.0)  # top, bottom of the travel

    def _y(self, db: float) -> float:
        top, bottom = self._span()
        return bottom - (bottom - top) * (db - LOW) / (HIGH - LOW)

    def _set_from(self, y: float) -> None:
        top, bottom = self._span()
        db = round(LOW + (bottom - y) / max(1.0, bottom - top) * (HIGH - LOW))
        db = max(LOW, min(HIGH, 0.0 if abs(db) <= 1 else float(db)))  # 0 dB is easy to land on
        if db != self.db:
            self.db = db
            self.update()
            self.changed.emit(db)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._set_from(self._along(event))

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if event.buttons() & Qt.MouseButton.LeftButton:
            self._set_from(self._along(event))

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        if self.db != 0:
            self.db = 0.0
            self.update()
            self.changed.emit(0.0)

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        if self.slim:
            self._paint_slim(p)
            p.end()
            return
        if self.across:  # the upright drawing, turned a quarter: its bottom (quiet) at the left
            p.translate(self.width(), 0)
            p.rotate(90)
        top, bottom = self._span()
        cx = (self.height() if self.across else self.width()) / 2
        bar = QRectF(cx - 4, top, 8, bottom - top)
        # A sunken well with its own edge: the track was the strip's own color and could not be seen
        # (user 2026-11-28, "bar is hard to distinguish").
        p.setPen(QPen(QColor(theme.BUTTON_EDGE), 1))
        p.setBrush(QColor(theme.FIELD))
        # On whole pixels: a 1 px edge on a pixel boundary is drawn as two half-strength pixels, which nearly
        # vanished on the strip once the app's theme was on (1.45:1 against the strip, 2026-11-30).
        p.drawRoundedRect(bar.adjusted(0.5, 0.5, -0.5, -0.5), 4, 4)
        p.setPen(Qt.PenStyle.NoPen)
        if self.level > 0 and not self.muted:
            colour = theme.ACCENT if self.level < theme.LOUD_LEVEL else theme.WARN if self.level < theme.CLIP_LEVEL else theme.LIVE
            p.setBrush(QColor(colour))
            h = max(8.0, bar.height() * self.level)
            p.drawRoundedRect(QRectF(bar.x(), bar.bottom() - h, bar.width(), h), 4, 4)
        zero = self._y(0.0)  # a quiet tick at 0 dB
        p.setPen(QPen(QColor(theme.MUTED), 1.5))
        p.drawLine(QPointF(cx + 7, zero), QPointF(cx + 11, zero))
        p.setPen(QPen(QColor(theme.ACCENT if not self.muted else theme.MUTED), 2))
        p.setBrush(QColor(theme.TEXT_BRIGHT if not self.muted else theme.RAISED_HOVER))
        p.drawEllipse(QPointF(cx, self._y(self.db)), 7, 7)
        p.end()


    def _paint_slim(self, p: QPainter) -> None:
        """(Petal pc-08 sound-final, user 12-26 "much better") a 4 px track filled green up to a round 14 px knob
        (grey while muted), and the live level as a 3 px bar clear of the knob: SLIM_METER_GAP px to its right when
        upright, under it when across. The knob never touches the level bar."""
        top, bottom = self._span()  # along the travel, 0 = loud end
        knob = self._y(self.db)
        meter_at = KNOB_R + (ROW_METER_GAP if self.across else SLIM_METER_GAP) + 1.5  # the level bar's middle

        def box(along0: float, along1: float, mid: float, thick: float) -> QRectF:
            """A bar from along0 to along1 on the travel, thick px wide round mid (across it)."""
            if self.across:  # the travel runs left (quiet) to right (loud): along 0 is the right end
                return QRectF(self.width() - along1, mid - thick / 2, along1 - along0, thick)
            return QRectF(mid - thick / 2, along0, thick, along1 - along0)

        mid = KNOB_R + 1  # the track's middle, from the widget's left (upright) or top (across)
        p.setBrush(QColor(theme.FIELD))
        p.setPen(QPen(QColor(theme.BUTTON_EDGE), 1))
        p.drawRoundedRect(box(top, bottom, mid, 4).adjusted(0.5, 0.5, -0.5, -0.5), 2, 2)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(theme.MUTED if self.muted else theme.ACCENT))
        p.drawRoundedRect(box(knob, bottom, mid, 4), 2, 2)
        p.setBrush(QColor(theme.FIELD))
        p.drawRoundedRect(box(top, bottom, mid + meter_at, 3), 1.5, 1.5)
        if self.level > 0 and not self.muted:
            colour = theme.ACCENT if self.level < theme.LOUD_LEVEL else theme.WARN if self.level < theme.CLIP_LEVEL else theme.LIVE
            p.setBrush(QColor(colour))
            reach = max(3.0, (bottom - top) * self.level)
            p.drawRoundedRect(box(bottom - reach, bottom, mid + meter_at, 3), 1.5, 1.5)
        p.setPen(QPen(QColor(theme.ACCENT if not self.muted else theme.MUTED), 1.5))
        p.setBrush(QColor(KNOB_FILL if not self.muted else theme.RAISED_HOVER))  # white in both themes (Petal)
        centre = QPointF(self.width() - knob, mid) if self.across else QPointF(mid, knob)
        p.drawEllipse(centre, KNOB_R - 0.75, KNOB_R - 0.75)


class _NameButton(QPushButton):
    """A strip's name: a click opens its controls, a double-click renames it there and then."""

    rename_wanted = Signal()
    full = ""
    px = NAME_PX
    _sheet = None

    align = "center"
    two_lines = False  # an upright strip's long name wraps onto a second line instead of widening the strip
    lines = 1  # the lines its name takes now
    share_lines = 1  # the lines every upright name in the card takes, so their boxes line up
    most_lines = 2  # (Slimmest: SLIM_LINES) a long name's lines before the rest is cut with "…"

    def set_sheet(self, sheet) -> None:
        """sheet(px, align) -> the button's style at that text size: a long name gets a step or two smaller first."""
        self._sheet = sheet
        self.px = NAME_PX
        self.setStyleSheet(sheet(NAME_PX, self.align))

    def set_align(self, align: str) -> None:
        if align != self.align:
            self.align = align
            if self._sheet is not None:
                self.setStyleSheet(self._sheet(self.px, align))
            self._fit()

    def set_full(self, text: str) -> None:
        """The whole name: shown whole when it fits, else cut with "…" to the button's own room (its width less
        the icon and its gap), worked out again whenever the button changes size."""
        self.full = text
        self._fit()

    def _fit(self) -> None:
        room = (self.width() if self.width() > 0 else STRIP_W - 2 * STRIP_SIDE)
        room -= (self.iconSize().width() + 8) if not self.icon().isNull() else 0
        # (Lichen, Ubuntu build 21: "Desktop aud…" in a short window's strip) a step or two smaller before "…"
        px = NAME_PX
        # (Slimmest) a name that wraps only steps smaller for a word too long for its line
        widest = max(self.full.split(" "), key=QFontMetrics(_bold(self.font(), NAME_PX)).horizontalAdvance) if self.two_lines and self.most_lines > 2 else self.full
        while px > NAME_LEAST_PX and QFontMetrics(_bold(self.font(), px)).horizontalAdvance(widest) > room:
            px -= 1
        if px != self.px and self._sheet is not None:
            self.px = px
            self.setStyleSheet(self._sheet(px, self.align))
        metrics = QFontMetrics(_bold(self.font(), px))
        text = metrics.elidedText(self.full, Qt.TextElideMode.ElideRight, max(1, room))
        if self.two_lines and text != self.full and " " in self.full:
            # (user 2026-12-25 "when vertical the cards are way too wide") an upright strip stays narrow: a long
            # name wraps at its spaces, up to two lines (the strip is as wide as the longer half needs), the last cut
            # with "…" only past STRIP_WIDE
            lines, line = [], ""
            for word in self.full.split(" "):
                tried = f"{line} {word}".strip()
                if line and metrics.horizontalAdvance(tried) > room:
                    lines.append(line)
                    line = word
                else:
                    line = tried
            lines.append(line)
            if len(lines) > self.most_lines:  # (user 12-25) two lines at most on the old strips; three on Slimmest,
                # whose columns are narrower and keep that room for every name so the faders line up
                lines = lines[:self.most_lines - 1] + [" ".join(lines[self.most_lines - 1:])]
            text = "\n".join(metrics.elidedText(t, Qt.TextElideMode.ElideRight, max(1, room)) for t in lines)
        self.lines = text.count("\n") + 1
        if self.two_lines and self.most_lines > 2 and self.lines < self.share_lines:
            # (Slimmest) every name starts under the icon: a short name's room below it stays empty
            text += "\n" * (self.share_lines - self.lines)
        # every upright strip in the card gives its name the same lines (SoundStrips._widths), so the level boxes
        # and faders line up across them
        line = QFontMetrics(_bold(self.font(), NAME_PX)).lineSpacing()  # (one size for all: the boxes line up)
        high = line * max(self.lines, self.share_lines if self.two_lines else 1) + 4
        if self.height() != high or self.minimumHeight() != high:
            self.setFixedHeight(high)
        if text != self.text():
            self.setText(text)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._fit()

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.rename_wanted.emit()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)


class _NameEdit(QLineEdit):
    """The name being renamed in place: Enter or clicking away keeps it, Esc puts the old name back."""

    def __init__(self, parent: QWidget, done: Callable[[str | None], None]):
        super().__init__(parent)
        self._done = done
        self.editingFinished.connect(lambda: self.finish(self.text()))

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Escape:
            self.finish(None)
            return
        super().keyPressEvent(event)

    def finish(self, text: str | None) -> None:
        done, self._done = self._done, None
        if done is not None:
            done(text)


_TAG_HEIGHTS: dict[str, int] = {}


def _tag_height(font) -> int:
    """The small tag line's height, measured once per font: on the 2018 MacBook Pro a garden switch froze 398 ms
    with the window making strips, sampled measuring this (Maple, 0.6 build 3); every strip asks the same."""
    key = font.key()
    if key not in _TAG_HEIGHTS:
        _TAG_HEIGHTS[key] = QFontMetrics(font).height()
    return _TAG_HEIGHTS[key]


def _clock(seconds: float) -> str:
    seconds = int(seconds + 0.5)
    return f"{seconds // 60}:{seconds % 60:02d}"


class MediaLine(QWidget):
    """A sound file's thin progress line: green as far as it has played. A click jumps there."""

    def __init__(self, on_seek: Callable[[float], None]):
        super().__init__()
        self.on_seek = on_seek
        self.fraction = 0.0
        self.setFixedHeight(10)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(tr("Click to jump there"))

    def set_fraction(self, fraction: float) -> None:
        fraction = min(max(fraction, 0.0), 1.0)
        if abs(fraction - self.fraction) * max(1, self.width()) >= 0.5:  # only when a pixel changes
            self.fraction = fraction
            self.update()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self.width() > 0:
            self.on_seek(min(max(event.position().x() / self.width(), 0.0), 1.0))

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        bar = QRectF(0, self.height() / 2 - 2, self.width(), 4)
        p.setBrush(QColor(theme.FIELD_EDGE))
        p.drawRoundedRect(bar, 2, 2)
        if self.fraction > 0:
            p.setBrush(QColor(theme.ACCENT))
            p.drawRoundedRect(QRectF(bar.x(), bar.y(), bar.width() * self.fraction, bar.height()), 2, 2)


class Strip(QFrame):
    """One sound: its name, fader, volume and mute, on a rounded card."""

    def __init__(self, sound, kind: str, on_change: Callable[[str, dict], None], on_open: Callable[[str], None],
                 on_menu: Callable[[str | None, object], None] | None = None,
                 on_rename: Callable[[str, str], None] | None = None,
                 on_filters: Callable[[str], None] | None = None,
                 on_select: Callable[[str], None] | None = None, row: bool = False, grid: bool = False,
                 compact: bool = False):
        """row, grid, compact: how it's laid out from the start (set_row, set_compact), so it's dressed only once."""
        super().__init__()
        self.sound_id = sound.id
        # A click on the name only picks the sound (its green ring); the gear opens its settings pop-up
        # (Petal + user 2026-12-02, mockup 41). Without on_select, the name opens them as before.
        self.on_select = on_select
        self.on_filters = on_filters
        self.on_rename = on_rename
        self.editor: _NameEdit | None = None
        self.group = getattr(sound, "group", "Other") or "Other"
        self.on_change, self.on_open = on_change, on_open
        self.on_menu = on_menu or (lambda _sid, _at: None)
        self.setObjectName("soundStrip")
        self.set_selected(False)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(lambda pos: self.on_menu(self.sound_id, self.mapToGlobal(pos)))
        col = self.col = QVBoxLayout(self)
        col.setContentsMargins(STRIP_SIDE, 10, STRIP_SIDE, 10)
        col.setSpacing(4)
        self.compact = compact
        self.row_mode = False  # laid out as a row beside a tall canvas (set_row)
        self.in_grid = False  # a row in the Rows look's grid: the buttons beside the name, the level by its slider
        self.wide = STRIP_W  # an upright strip's width, the same for every strip in the card (set_wide)
        self.name = _NameButton()
        self.name.setCursor(Qt.CursorShape.PointingHandCursor)
        self.name.rename_wanted.connect(self.start_rename)
        self.name.setIcon(icons.icon(_kind_icon(kind), group_colour(self.group), 14))  # coloured by its group
        self.name.set_sheet(lambda px, align: f"QPushButton {{ background: transparent; border: none;"
                            f" color: {theme.MUTED if getattr(self, '_name_muted', False) else theme.TEXT};"
                            f" font-weight: 600; font-size: {px}px; padding: 0; text-align: {align}; }}"
                            f"QPushButton:hover {{ color: {theme.TEXT_BRIGHT}; }}")
        self.name.clicked.connect(lambda: (self.on_select or self.on_open)(self.sound_id))
        col.addWidget(self.name)
        self.tag = QLabel()
        self.tag.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.tag.setStyleSheet(f"color: {theme.MUTED}; background: transparent;")
        small = self.tag.font()
        small.setPixelSize(10)  # on the font, not in the style sheet, so measuring it gives the size it's shown at
        self.tag.setFont(small)
        self.tag_text: str | None = None  # set_tag fills it
        self.tag.setFixedHeight(_tag_height(small))  # kept when empty, so strips line up
        col.addWidget(self.tag)
        # (user 2026-12-04 "place the db up the slider to show instead of being bare") the level in a small chip
        # over the slider
        # (0.8 flat, Petal pc-08) the level is a number box with dB outside, as on the Sound window: type it in
        self.db = LevelBox(sound.volume_db, small=True)
        self.db.valueChanged.connect(self._typed)
        chip_row = self.chip_row = QHBoxLayout()
        chip_row.setContentsMargins(0, 2, 0, 0)
        chip_row.addStretch(1)
        chip_row.addWidget(self.db)
        chip_row.addStretch(1)
        col.addLayout(chip_row)
        middle = self.middle = QHBoxLayout()
        middle.setContentsMargins(0, 0, 0, 0)
        middle.addStretch(1)
        self.fader = Fader(sound.volume_db)
        self.fader.changed.connect(self._volume)
        middle.addWidget(self.fader)
        middle.addStretch(1)
        col.addLayout(middle, 1)
        buttons = QHBoxLayout()
        buttons.setSpacing(6)
        self.mute = QPushButton()
        self.mute.setCheckable(True)
        self.mute.setFixedSize(BUTTON_PX, BUTTON_PX)
        self.mute.setIconSize(QSize(ICON_PX, ICON_PX))  # drawn at the size shown: a stretched icon looked soft
        self.mute.setFocusPolicy(Qt.FocusPolicy.TabFocus)  # the focus ring for the keyboard, not after a click
        self.mute.setCursor(Qt.CursorShape.PointingHandCursor)
        self.mute.setStyleSheet(theme.pearl_mute_disc(BUTTON_PX))  # (user 2026-12-04) as Live's Sound card
        # toggled, not clicked: Windows accessibility (UIA Toggle, screen readers, test tools) flips a checkable
        # button without a click, so the sound stayed muted while the button showed unmuted (PC test 2026-11-20).
        self.mute.toggled.connect(self._mute_clicked)
        # (V1 mockup 10) Filters between mute and settings: green while the sound has some.
        self.filters = QPushButton()
        self.filters.setIconSize(QSize(ICON_PX, ICON_PX))
        self.filters.setFixedSize(BUTTON_PX, BUTTON_PX)
        self.filters.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.filters.setCursor(Qt.CursorShape.PointingHandCursor)
        # (user 2026-12-04 "clean these up") the pearl of the mute beside it; the icon goes green with filters on
        self.filters.setStyleSheet(theme.pearl_mute_disc(BUTTON_PX))
        self.filters.clicked.connect(lambda: (self.on_filters or self.on_open)(self.sound_id))
        more = self.more = QPushButton()
        # Settings' own orange gear tile, as on Live's Sound card (one colour per job)
        more.setIcon(icons.press_tile_icon("gear", theme.TOOL_TILES["settings"], BUTTON_PX - 2))
        more.setIconSize(QSize(BUTTON_PX - 2, BUTTON_PX - 2))
        more.setFixedSize(BUTTON_PX, BUTTON_PX)
        more.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        more.setCursor(Qt.CursorShape.PointingHandCursor)
        more.setToolTip(tr("Volume, listeners, filters and tracks"))
        more.setAccessibleName(tr("Settings for {name}", name=sound.name))
        more.setStyleSheet(theme.bare_icon_style(BUTTON_PX - 2))
        more.clicked.connect(lambda: self.on_open(self.sound_id))
        buttons.addStretch(1)
        buttons.addWidget(self.mute)
        # (user 2026-12-04 "remove the filter icon and just keep the two") mute and settings only; filters open
        # from the right-click menu and the sound's settings. The button stays unshown so its state is kept.
        self.filters.setParent(self)
        self.filters.hide()
        buttons.addWidget(more)
        buttons.addStretch(1)
        col.addLayout(buttons)
        self.buttons = buttons
        self._size()
        self.kind = kind
        self.media: dict | None = None  # a sound file's last info() and when it was read (add_media)
        self.on_media: Callable | None = None
        self.show_sound(sound)
        self.row_mode = None  # laid out as a Slimmest column now: SoundStrips lays it out as a row if wanted
        self.set_row(row, grid)

    def take(self, sound) -> None:
        """Show another sound of the same type (a garden switch): cheaper than a new strip."""
        self.sound_id = sound.id
        self._shown = None
        self.fader.level = 0.0
        self.fader.update()
        self.more.setAccessibleName(tr("Settings for {name}", name=sound.name))
        self.set_selected(False)
        self.show_sound(sound)

    def set_selected(self, on: bool) -> None:
        if getattr(self, "_selected", None) == on:
            return  # a new stylesheet re-polishes the whole strip: only when the ring really changes
        self._selected = on
        self._style()

    def _style(self) -> None:
        on = bool(getattr(self, "_selected", False))
        if getattr(self, "slim", False):  # (Petal sound-final) no card: the pick a raised shade with a 2 px green
            # line, on top of a Faders column, on the left of a Rows cell
            side = "left" if self.in_grid else "top"
            # the shade of the panes' title bars: lighter in Dark, deeper in Light (as Petal drew it)
            self.setStyleSheet(f"#soundStrip {{ background: {theme.PANE_TITLE if on else 'transparent'}; border: none;"
                               f" border-{side}: 2px solid {theme.ACCENT if on else 'transparent'}; border-radius: 0px; }}"
                               f"#soundStrip:hover {{ background: {theme.PANE_TITLE}; }}")
            return
        edge = theme.ACCENT if on else theme.CARD_EDGE
        # (V1 mockup 10) one even edge; the type's colour is on the name's icon
        self.setStyleSheet(f"#soundStrip {{ background: {theme.SELECT_BG if on else theme.RAISED};"
                           f" border: 1px solid {edge}; border-radius: 16px; }}")

    # A sound file's Play / Pause, time left and Start Over (user 2026-12-16 "a more user friendly and improved way to
    # play audio files"; it stayed silent until a hidden right-click Play) ----------------------------------------

    def add_media(self, on_media: Callable) -> None:
        """Play / Pause beside mute, and over them a line with the time left, how far it's got and Start Over.
        on_media(sound id, "toggle" | "restart" | "seek" | "info", seconds) -> MediaSource.info() or None."""
        if self.on_media is not None:
            return
        self.on_media = on_media
        self.play = QPushButton()
        self.play.setFixedSize(BUTTON_PX, BUTTON_PX)
        self.play.setIconSize(QSize(ICON_PX, ICON_PX))
        self.play.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.play.setCursor(Qt.CursorShape.PointingHandCursor)
        self.play.setStyleSheet(theme.pearl_mute_disc(BUTTON_PX))  # the mute's pearl: the icon says play or pause
        self.play.clicked.connect(lambda: self._media("toggle"))
        line = self.media_row = QHBoxLayout()
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(4)
        self.left = QLabel()
        small = self.left.font()
        small.setPixelSize(10)
        self.left.setFont(small)
        self.left.setStyleSheet(f"color: {theme.MUTED}; background: transparent;")
        self.left.setFixedWidth(QFontMetrics(small).horizontalAdvance("−00:00") + 2)
        self.line = MediaLine(self._seek)
        self.again = QPushButton()
        self.again.setIcon(icons.icon("pack:replay", theme.MUTED, 14))
        self.again.setIconSize(QSize(14, 14))
        self.again.setFixedSize(18, 18)
        self.again.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.again.setCursor(Qt.CursorShape.PointingHandCursor)
        self.again.setStyleSheet("QPushButton { background: transparent; border: none; min-width: 18px;"
                                 " min-height: 18px; padding: 0; }")
        self.again.setToolTip(tr("Start Over"))
        self.again.setAccessibleName(tr("Start Over"))
        self.again.clicked.connect(lambda: self._media("restart"))
        line.addWidget(self.left)
        line.addWidget(self.line, 1)
        line.addWidget(self.again)
        mode, self.row_mode = (self.row_mode, self.in_grid), None  # laid out again with Play and its line
        self.set_row(*mode)
        self.show_media(None)

    def _media(self, what: str, seconds: float | None = None) -> None:
        if self.on_media is not None:
            self.show_media(self.on_media(self.sound_id, what, seconds))

    def _seek(self, frac: float) -> None:
        duration = (self.media or {}).get("duration")
        if duration:
            self._media("seek", frac * duration)

    def show_media(self, info: dict | None) -> None:
        """Show what info() said (None: not loaded yet)."""
        self.media = dict(info, read_at=time.monotonic()) if info else None
        playing = bool(info) and info.get("state") == "playing" and not info.get("fading_out")
        icon = ("pack:pause", PAUSE_INK) if playing else ("pack:play", theme.ACCENT)
        if getattr(self, "_play_icon", None) != icon:
            self._play_icon = icon
            self.play.setIcon(icons.icon(icon[0], icon[1], ICON_PX))
        self.play.setToolTip(tr("Pause") if playing else tr("Play"))
        self.play.setAccessibleName(self.play.toolTip())
        self.play.setEnabled(info is not None)
        self.again.setEnabled(info is not None)
        self.tick_media()

    def media_playing(self) -> bool:
        return bool(self.media) and self.media.get("state") == "playing"

    def tick_media(self) -> None:
        """Move the line on from the last read (position + time since x speed), without asking the player."""
        info = self.media or {}
        duration = info.get("duration") or 0.0
        position = float(info.get("position") or 0.0)
        if self.media_playing():
            position += (time.monotonic() - info["read_at"]) * float(info.get("speed") or 1.0)
            if duration:
                position = position % duration if info.get("loop") else min(position, duration)
        stopped = not info or info.get("state") == "stopped"
        self.line.set_fraction(position / duration if duration and not stopped else 0.0)
        if duration:
            text = _clock(duration) if stopped else "−" + _clock(max(0.0, duration - position))
        else:
            text = "" if stopped else _clock(position)
        if self.left.text() != text:
            self.left.setText(text)
    def set_compact(self, on: bool) -> None:
        """A short window's strip (SHORT_STRIP_H): the same parts, a shorter fader, the tag line's words in the name's
        tooltip instead of a line of their own."""
        if on == self.compact:
            return
        self.compact = on
        if self.row_mode:  # a row is as short as it goes already
            self._name_tip()
            return
        self._size()
        self._upright_margins()
        self._name_tip()

    def set_wide(self, width: int) -> None:
        """An upright strip's width: all of them share one, wide enough for the longest name (SoundStrips._widths)."""
        if width != self.wide:
            self.wide = width
            if not self.row_mode:
                self.setFixedWidth(width)
                self._tag_words()

    def name_line_need(self) -> int:
        """The width its name needs whole on one line (a row's name column)."""
        return (QFontMetrics(_bold(self.name.font(), NAME_PX)).horizontalAdvance(self.full_name)
                + self.name.iconSize().width() + 10 + 2)

    def name_need(self) -> int:
        """The width an upright strip needs to show its name whole."""
        metrics = QFontMetrics(_bold(self.name.font(), NAME_PX))
        # upright, a long name takes two lines: the strip needs its longer half, not the whole name on one line
        words = self.full_name.split(" ")
        need = min([max(metrics.horizontalAdvance(a), metrics.horizontalAdvance(b)) for a, b in
                    [(" ".join(words[:k]), " ".join(words[k:])) for k in range(1, len(words))]]
                   or [metrics.horizontalAdvance(self.full_name)])
        need = min(need, metrics.horizontalAdvance(self.full_name))
        return need + self.name.iconSize().width() + 10 + 2 * STRIP_SIDE + 2

    def set_row(self, on: bool, grid: bool = False) -> None:
        """(user 2026-12-19 "instead of vertical it would run horizontal") beside a tall canvas Sound is a tall,
        narrow card, so each strip lies down as a row: its name and level on top, the fader left to right with
        mute and settings at its end under them; the where-it-plays line goes into the name's tooltip.
        (user 12-26, Petal pc-08 sound-final) grid: a Rows cell; neither: a Slimmest upright column."""
        if on == self.row_mode and grid == self.in_grid:
            return
        self.row_mode, self.in_grid = on, grid
        for box in (self.chip_row, self.middle, self.buttons):
            _empty(box)
        while self.col.count():
            self.col.takeAt(0)
        media = getattr(self, "media_row", None)
        play = getattr(self, "play", None)
        slim = grid or not on  # Petal's flat cells and columns; the side list keeps its rows
        self._dress(slim)
        if on and grid:  # (sound-final) a cell: icon (mute), name, level, gear; the slider across under them
            self.chip_row.setContentsMargins(0, 0, 0, 0)
            self.chip_row.setSpacing(6)
            self.name.setMinimumWidth(0)
            self.name.setMaximumWidth(16777215)
            self.chip_row.addWidget(self.mute)
            if play is not None:  # a sound file's Play beside its icon
                self.chip_row.addWidget(play)
            self.chip_row.addWidget(self.name, 1)
            self.chip_row.addWidget(self.db, 0, Qt.AlignmentFlag.AlignVCenter)
            self.chip_row.addWidget(self.more)
            self.middle.setSpacing(6)
            self.middle.setContentsMargins(0, 0, 0, 0)
            self.middle.addWidget(self.fader, 1)
            self.col.addLayout(self.chip_row)  # (a sound file's line shows in the Sound bar while it's picked)
            self.col.addLayout(self.middle)
            self.col.setContentsMargins(CELL_LEFT, 5, 8, 5)
            self.col.setSpacing(2)
            self.tag.hide()
        elif on:
            self.db.set_small(False)
            self.name.setMinimumWidth(0)
            self.name.setMaximumWidth(16777215)
            self.chip_row.setContentsMargins(0, 0, 0, 0)
            self.chip_row.setSpacing(6)
            self.chip_row.addWidget(self.name, 1)
            self.middle.setSpacing(6)
            self.middle.addWidget(self.fader, 1)
            for button in (self.mute, play, self.more):
                if button is not None:
                    self.middle.addWidget(button)
            self.chip_row.addWidget(self.db, 0, Qt.AlignmentFlag.AlignVCenter)
            self.col.addLayout(self.chip_row)
            if media is not None:
                self.col.addLayout(media)
            self.col.addLayout(self.middle)
            self.col.setContentsMargins(10, 6, 8, 6)
            self.col.setSpacing(2)
            self.tag.hide()
        else:  # (Slimmest) the type's icon (mute) on top, the name, the fader and its level, the level and the gear
            self.name.setMinimumWidth(0)
            self.name.setMaximumWidth(16777215)
            self.chip_row.setContentsMargins(0, 0, 0, 0)
            self.chip_row.setSpacing(4)
            self.chip_row.addStretch(1)
            self.chip_row.addWidget(self.mute)
            if play is not None:
                self.chip_row.addWidget(play)
            self.chip_row.addStretch(1)
            self.middle.setSpacing(0)
            self.middle.setContentsMargins(0, 2, 0, 2)
            self.middle.addStretch(1)
            self.middle.addWidget(self.fader)
            self.middle.addStretch(1)
            self.buttons.setSpacing(0)
            self.buttons.addStretch(1)
            self.buttons.addWidget(self.db, 0, Qt.AlignmentFlag.AlignVCenter)
            self.buttons.addWidget(self.more, 0, Qt.AlignmentFlag.AlignVCenter)
            self.buttons.addStretch(1)
            self.col.addLayout(self.chip_row)
            self.col.addWidget(self.name)
            self.col.addLayout(self.middle, 1)
            self.col.addLayout(self.buttons)
            self._upright_margins()
            self.tag.hide()  # where it plays is in the name's tooltip
        self._media_shown(not slim)
        self.fader.set_across(on)
        self._style()
        self.name.two_lines = not on  # (upright: a long name on up to SLIM_LINES lines, the column stays narrow)
        self.name.most_lines = SLIM_LINES if not on else 1
        self.name.share_lines = SLIM_LINES if not on else 1
        self.name.set_align("left" if on else "center")
        self.name._fit()
        self._size()
        self._name_tip()

    docked = False  # its sound file's line is in the Sound bar (SoundStrips._dock)

    def media_parts(self) -> tuple:
        return (self.left, self.line, self.again) if getattr(self, "media_row", None) is not None else ()

    def _media_shown(self, on: bool) -> None:
        """The side list shows a sound file's line in the row; the flat look shows it in the Sound bar."""
        if not self.docked:
            for part in self.media_parts():
                part.setVisible(on)

    def media_home(self) -> None:
        """Its line back from the Sound bar."""
        if not self.docked:
            return
        self.docked = False
        for part, stretch in zip(self.media_parts(), (0, 1, 0)):
            part.setParent(self)
            self.media_row.addWidget(part, stretch)
        self._media_shown(not self.slim)

    def _upright_margins(self) -> None:
        self.col.setContentsMargins(SLIM_SIDE, 6 if self.compact else 8, SLIM_SIDE, 4 if self.compact else 6)
        self.col.setSpacing(2 if self.compact else 4)

    def _dress(self, slim: bool) -> None:
        """Petal's flat look (sound-final) or the side list's: the mute as the type's own icon or a pearl disc, a
        small plain gear or the orange tile, a plain number or a box, the slim fader or the older one."""
        self.slim = slim
        self.fader.set_slim(slim)
        self.db.set_bare(slim)
        self.db.set_small(True)
        self.db.set_centred(False)
        if slim:
            self.mute.setFixedSize(SLIM_ICON_BOX, SLIM_ICON_BOX)
            self.mute.setIconSize(QSize(SLIM_ICON, SLIM_ICON))
            self.mute.setStyleSheet(_plain_icon_style(SLIM_ICON_BOX))
            self.more.setFixedSize(SLIM_ICON_BOX, SLIM_ICON_BOX)
            self.more.setIconSize(QSize(SLIM_ICON, SLIM_ICON))
            self.more.setIcon(icons.icon("gear-line", theme.LABEL, SLIM_ICON + 2))
            self.more.setIconSize(QSize(SLIM_ICON + 2, SLIM_ICON + 2))
            self.more.setStyleSheet(_plain_icon_style(SLIM_ICON_BOX))
            self.name.setIcon(QIcon())  # the type's icon is the mute above (or beside) it
            if getattr(self, "_wider_hit", None) is None:
                self._wider_hit = _WiderHit(self, lambda: [self.mute, self.more, getattr(self, "play", None)])
            play = getattr(self, "play", None)
            if play is not None:
                play.setFixedSize(SLIM_ICON_BOX, SLIM_ICON_BOX)
                play.setIconSize(QSize(SLIM_ICON, SLIM_ICON))
                play.setStyleSheet(_plain_icon_style(SLIM_ICON_BOX))
        else:
            self.mute.setFixedSize(BUTTON_PX, BUTTON_PX)
            self.mute.setIconSize(QSize(ICON_PX, ICON_PX))
            self.mute.setStyleSheet(theme.pearl_mute_disc(BUTTON_PX))
            self.more.setFixedSize(BUTTON_PX, BUTTON_PX)
            self.more.setIcon(icons.press_tile_icon("gear", theme.TOOL_TILES["settings"], BUTTON_PX - 2))
            self.more.setIconSize(QSize(BUTTON_PX - 2, BUTTON_PX - 2))
            self.more.setStyleSheet(theme.bare_icon_style(BUTTON_PX - 2))
            self.name.setIcon(icons.icon(_kind_icon(getattr(self, "kind", "")), group_colour(self.group), 14))
            play = getattr(self, "play", None)
            if play is not None:
                play.setFixedSize(BUTTON_PX, BUTTON_PX)
                play.setIconSize(QSize(ICON_PX, ICON_PX))
                play.setStyleSheet(theme.pearl_mute_disc(BUTTON_PX))
        self._play_icon = None
        if getattr(self, "play", None) is not None:
            self.show_media(self.media)
        self._mute_look()

    def _mute_look(self) -> None:
        """The mute's icon: on the flat look the type's own icon in its colour, red and crossed while muted; on the
        side list the pearl's speaker."""
        muted = self.mute.isChecked()
        if getattr(self, "slim", False):
            self.mute.setIcon(icons.icon("volume-off", theme.MUTE_OFF_INK, SLIM_ICON) if muted
                              else icons.icon(_kind_icon(getattr(self, "kind", "")), theme.LABEL, SLIM_ICON))
        else:
            self.mute.setIcon(icons.icon("volume-off", theme.MUTE_OFF_INK, ICON_PX) if muted
                              else icons.icon("volume-on", theme.MUTE_ON_INK, ICON_PX))
        if getattr(self.name, "_sheet", None) is not None and getattr(self, "_name_muted", None) != muted:
            self._name_muted = muted  # the name goes quiet with it (the level box does too)
            self.name.setStyleSheet(self.name._sheet(self.name.px, self.name.align))

    def cell_need(self) -> int:
        """A Rows cell's width with its name whole on one line, its level and its gear."""
        name = QFontMetrics(_bold(self.name.font(), NAME_PX)).horizontalAdvance(getattr(self, "full_name", "")) + 4
        play = (SLIM_ICON_BOX + 6) if getattr(self, "play", None) is not None else 0
        return CELL_LEFT + SLIM_ICON_BOX + 6 + play + name + 6 + BARE_W + 6 + SLIM_ICON_BOX + 8

    def word_need(self) -> int:
        """A Slimmest column's width with the name's longest word whole (the rest wraps under it), at the name's
        name's own size (Petal: one text size; the column widens instead)."""
        metrics = QFontMetrics(_bold(self.name.font(), NAME_PX))
        word = max((metrics.horizontalAdvance(w) for w in getattr(self, "full_name", "").split(" ")), default=0)
        return word + 2 * SLIM_SIDE + 4

    def _size(self) -> None:
        if self.row_mode:
            self.setMinimumWidth(0)
            self.setMaximumWidth(16777215)
            self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            self.col.invalidate()
            self.setFixedHeight(max(self.col.minimumSize().height(), CELL_LEAST if self.in_grid else 0))
            if self.in_grid:
                self.setMaximumHeight(16777215)
                self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        else:  # as tall as the card's room: the fader stretches or shrinks, never a scroll up and down
            self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)
            self.setFixedWidth(self.wide)
            self.setMinimumHeight(SHORT_STRIP_H if self.compact else STRIP_H)
            self.setMaximumHeight(16777215)
            self.resize(self.wide, self.minimumHeight())  # until it's laid out

    def _name_tip(self) -> None:
        where = self.tag.toolTip() if self.tag_text else ""  # (Slimmest: the tag line is never shown)
        self.name.setToolTip("\n".join(t for t in (getattr(self, "_tip", ""), where) if t))

    def set_tag(self, text: str) -> None:
        """Where it plays, when that isn't every bloom ("Gaming", "2 blooms")."""
        if getattr(self, "tag_text", None) == text:
            return
        self.tag_text = text
        self._tag_words()
        self.tag.setToolTip((tr("Plays in {text}", text=text) if text else tr("Plays in every bloom")))
        self._name_tip()

    def _tag_words(self) -> None:
        self.tag.setText(QFontMetrics(self.tag.font()).elidedText(self.tag_text or "", Qt.TextElideMode.ElideRight,
                                                                  self.wide - 20))

    def _mute_clicked(self, on: bool) -> None:
        """Show it at once on this strip; the rest of the window catches up when changes settle."""
        name, db = (getattr(self, "_shown", None) or (self.full_name, self.fader.db))[:2]
        filters = list((getattr(self, "_shown", None) or ((),) * 5)[4])
        self.show_sound(SimpleNamespace(name=name, volume_db=db, muted=on, group=self.group, filters=filters))
        self.on_change(self.sound_id, {"muted": on})

    def start_rename(self) -> None:
        """Rename the sound right on its strip (user 2026-11-21): the name turns into a text box."""
        if self.on_rename is None or self.editor is not None:
            return
        self.editor = editor = _NameEdit(self, self._renamed)
        editor.setText(getattr(self, "full_name", ""))
        editor.setAccessibleName(tr("Sound name"))
        editor.setAlignment(Qt.AlignmentFlag.AlignCenter)
        editor.setStyleSheet(f"QLineEdit {{ background: {theme.RAISED}; border: 1px solid {theme.ACCENT}; border-radius: 8px;"
                             f" color: {theme.TEXT_BRIGHT}; font-weight: 600; font-size: 12px; padding: 2px 6px; }}")
        # (user 12-25 "the name is not editable anymore?") one line over the name's middle, the name kept in its
        # place under it (hidden, its room held), so the level box below doesn't jump up under the text box
        spot = self.name.geometry()
        high = min(spot.height() + 4, editor.sizeHint().height())
        editor.setGeometry(spot.x() - 2, spot.center().y() - high // 2, spot.width() + 4, high)
        policy = self.name.sizePolicy()
        policy.setRetainSizeWhenHidden(True)
        self.name.setSizePolicy(policy)
        self.name.hide()
        editor.show()
        editor.selectAll()
        editor.setFocus()

    def _renamed(self, text: str | None) -> None:
        editor, self.editor = self.editor, None
        self.name.show()
        if editor is not None:
            editor.hide()
            editor.deleteLater()
        name = (text or "").strip()
        if text is not None and name and name != getattr(self, "full_name", "") and self.on_rename is not None:
            self.on_rename(self.sound_id, name)

    def _volume(self, db: float) -> None:
        self.db.set_db(db)
        self.on_change(self.sound_id, {"volume_db": db})

    def _typed(self, db: float) -> None:
        """A level typed in its box: the fader follows, then the sound."""
        self.fader.db = db
        self.fader.update()
        self.on_change(self.sound_id, {"volume_db": db})

    def show_sound(self, sound) -> None:
        shown = (sound.name, sound.volume_db, sound.muted, getattr(sound, "group", ""),
                 tuple(getattr(sound, "filters", None) or ()))
        if getattr(self, "_shown", None) == shown:
            return  # nothing to redo: every change used to reset every strip's labels and icons
        self._shown = shown
        self.full_name = sound.name
        # cut to the button's own room: at a fixed STRIP_W - 48 it gave up 14 px, and "Desktop audio" showed as
        # "Desktop a…" with room beside it (Lichen, build 19)
        self.name.set_full(sound.name)
        self._tip = tr("{name} ({value}): click for its controls, double-click to rename", name=sound.name,
                       value=tr(type_of(sound.group)))  # the type in words too
        self._name_tip()
        if self.fader.db != sound.volume_db:
            self.fader.db = sound.volume_db
        self.fader.muted = sound.muted
        self.fader.update()
        self.db.set_db(sound.volume_db)
        if self.mute.isChecked() != sound.muted:
            self.mute.blockSignals(True)  # showing the state, not changing it
            self.mute.setChecked(sound.muted)
            self.mute.blockSignals(False)
        self._mute_look()
        # Muted: the level stays (what it comes back at), faint; the button is the pearl, its speaker red (user 12-04)
        self.db.set_muted(sound.muted)
        self.db.box.setAccessibleName(tr("Volume of {name} in dB", name=sound.name))
        has = bool(getattr(sound, "filters", None))
        self.filters.setIcon(icons.icon("filters", theme.MUTE_ON_INK if has else theme.PEARL_INK, ICON_PX))
        self.filters.setToolTip(tr("Filters: {names}", names=", ".join(sound.filters)) if has else tr("Filters"))
        self.filters.setAccessibleName(tr("Filters for {name}", name=sound.name))
        self.mute.setToolTip((tr("Unmute") if sound.muted else tr("Mute")))
        self.mute.setAccessibleName(tr("{value} {name}", value='Unmute' if sound.muted else 'Mute', name=sound.name))
        self.more.setAccessibleName(tr("Settings for {name}", name=sound.name))


class _WiderHit(QObject):
    """(Petal, build 16) the flat strip's Mute, gear and Play look 20 px but take clicks up to 32 x 32: a press and
    release on the strip's own background around one clicks it. The fader, the level number and the name keep their
    own clicks (they take them first), and where two areas would meet the gap is split: the nearer button wins."""

    def __init__(self, holder: QWidget, buttons, room: int = 32):
        super().__init__(holder)
        self.buttons, self.room, self._down = buttons, room, None
        holder.installEventFilter(self)

    def _box(self, holder: QWidget, button) -> QRect:
        box = button.geometry()
        if button.parentWidget() is not holder:
            box.moveTopLeft(button.parentWidget().mapTo(holder, box.topLeft()))
        return box

    def _at(self, holder: QWidget, pos):
        best, near = None, None
        for button in self.buttons():
            if button is None or not button.isVisible() or not button.isEnabled():
                continue
            box = self._box(holder, button)
            grow_x, grow_y = max(0, (self.room - box.width()) // 2), max(0, (self.room - box.height()) // 2)
            if not box.adjusted(-grow_x, -grow_y, grow_x, grow_y).contains(pos):
                continue
            far = max(box.left() - pos.x(), pos.x() - box.right(), 0) + max(box.top() - pos.y(), pos.y() - box.bottom(), 0)
            if near is None or far < near:
                best, near = button, far
        return best

    def eventFilter(self, holder, event) -> bool:  # noqa: N802
        kind = event.type()
        if kind == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton:
            self._down = self._at(holder, event.position().toPoint())
            return self._down is not None
        if kind == QEvent.Type.MouseButtonRelease and self._down is not None:
            button, self._down = self._down, None
            if self._at(holder, event.position().toPoint()) is button:
                button.click()
            return True
        return False


def _plain_icon_style(box: int) -> str:
    """A small icon with no disc or tile (Petal sound-final): a faint round shade under the pointer."""
    return (f"QPushButton {{ background: transparent; border: none; border-radius: {box // 2}px; padding: 0;"
            f" min-width: {box}px; min-height: {box}px; max-width: {box}px; max-height: {box}px; }}"
            f"QPushButton:hover {{ background: {theme.RAISED_HOVER}; }}"
            f"QPushButton:focus {{ border: 1px solid {theme.ACCENT}; }}")


def _empty(layout) -> None:
    """Take every part out of a strip's row (its widgets stay the strip's; stretches go)."""
    while layout.count():
        layout.takeAt(0)


CHEVRON_ICON_W = 16 + 5 + 10  # the type's icon, a gap, the chevron


def _with_chevron(icon):
    """The type pill as an icon: its icon and the menu's chevron in one picture, drawn at each screen's sharpness."""
    from PySide6.QtGui import QIcon, QPixmap

    made = QIcon()
    for ratio in (1.0, 2.0):
        pix = QPixmap(round(CHEVRON_ICON_W * ratio), round(16 * ratio))
        pix.setDevicePixelRatio(ratio)
        pix.fill(Qt.GlobalColor.transparent)
        p = QPainter(pix)
        p.drawPixmap(0, 0, icon.pixmap(QSize(16, 16), ratio))
        p.drawPixmap(16 + 5, 3, icons.icon("chevron-down", theme.LABEL, 10).pixmap(QSize(10, 10), ratio))
        p.end()
        made.addPixmap(pix)
    return made


def _dot(colour: str):
    """A small round dot in a group's colour, for its chip."""
    from PySide6.QtGui import QIcon, QPixmap

    pix = QPixmap(16, 16)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(colour))
    p.drawEllipse(QRectF(4, 4, 8, 8))
    p.end()
    return QIcon(pix)


def _bold(font: QFont, px: int = 12) -> QFont:
    font = QFont(font)
    font.setWeight(QFont.Weight.DemiBold)
    font.setPixelSize(px)
    return font


def _kind_icon(kind: str) -> str:
    return {"audio_input": "mic", "browser": "monitor", "media": "disk"}.get(kind, "speaker")


class _Fade(QWidget):
    """The right edge of the strips melts into the card, so it's clear there are more to scroll to."""

    def paintEvent(self, _event) -> None:  # noqa: N802
        from PySide6.QtGui import QLinearGradient, QPainter

        p = QPainter(self)
        grad = QLinearGradient(0, 0, self.width(), 0)
        edge = QColor(theme.PANEL)
        clear = QColor(edge)
        clear.setAlpha(0)
        grad.setColorAt(0, clear)
        grad.setColorAt(1, edge)
        p.fillRect(self.rect(), grad)
        p.end()


class _MediaBar(QWidget):
    """The picked sound file's line in the Sound bar: it asks for its least width only, so the title's row measures
    what it really needs, and grows into the room left over."""

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(MEDIA_BAR_LEAST, 20)


class _Holder(QWidget):
    """The strips' holder: in the Rows look it draws the hairline between columns (0.8 flat)."""

    def paintEvent(self, event) -> None:  # noqa: N802
        row = self.layout()
        if not isinstance(row, _StripRow):
            return
        p = QPainter(self)
        colour = QColor(theme.PANE_LINE)
        if row.grid:  # the Rows cells: a line between columns and between cells
            for x in row.lines_x:
                p.fillRect(x, 0, 1, self.height(), colour)
            for y in row.lines_y:
                p.fillRect(0, y, self.width(), 1, colour)
        elif row.direction() == QBoxLayout.Direction.LeftToRight:  # (Slimmest) a line between columns
            shown = row._shown()
            for item in shown[:-1]:
                p.fillRect(item.geometry().right() + 1, 0, 1, self.height(), colour)
        p.end()


class _StripRow(QHBoxLayout):
    """The strips' layout: one line of them, or with `grid` on even columns that wrap down (the Rows look). A few
    sounds take fewer, wider columns so they fill the card; many keep columns about ROW_W wide and scroll."""

    grid = False
    room = 0  # the scroll area's height, which a few rows share
    lines_x: list = []
    lines_y: list = []

    def _shown(self) -> list:
        items = (self.itemAt(i) for i in range(self.count()))
        return [item for item in items if item.widget() is not None and not item.widget().isHidden()]

    def cells(self, width: int) -> tuple[int, int]:
        """(columns, a row's height) at this width."""
        shown = self._shown()
        if not shown:
            return 1, 0
        least = max(CELL_LEAST, max(item.widget().minimumHeight() for item in shown))
        # (Petal sound-final) a column never narrower than its longest name whole, its level and its gear: fewer
        # columns instead
        column = max(ROW_W, max(item.widget().cell_need() for item in shown))
        most = max(1, (width + COLUMN_GAP) // (column + COLUMN_GAP))
        room = self.room or ROWS_SHOWN * (least + ROW_GAP)  # (not laid out yet: the pane's least)
        fit = max(1, (room + ROW_GAP) // (least + ROW_GAP))
        columns = min(most, -(-len(shown) // fit))  # the fewest that need no scrolling
        lines = -(-len(shown) // columns)
        if lines > fit:  # (0.8, Petal: no half line) more than fit: the ones in view fill it exactly, the rest scroll
            return columns, max(least, (room - ROW_GAP * (fit - 1)) // fit)
        share = (room - ROW_GAP * (lines - 1)) // lines
        return columns, max(least, min(share, ROW_MOST))

    def hasHeightForWidth(self) -> bool:  # noqa: N802
        return self.grid

    def heightForWidth(self, width: int) -> int:  # noqa: N802
        if not self.grid:
            return -1
        columns, high = self.cells(width)
        lines = -(-len(self._shown()) // columns)
        return max(0, lines * (high + ROW_GAP) - ROW_GAP)

    def minimumSize(self) -> QSize:  # noqa: N802
        return QSize(ROW_W - 40, 0) if self.grid else super().minimumSize()

    def sizeHint(self) -> QSize:  # noqa: N802
        return self.minimumSize() if self.grid else super().sizeHint()

    def setGeometry(self, rect: QRect) -> None:  # noqa: N802
        if not self.grid:
            super().setGeometry(rect)
            return
        QLayout.setGeometry(self, rect)
        shown = self._shown()
        columns, high = self.cells(rect.width())
        lines = -(-len(shown) // columns)
        top = rect.y()  # (0.8) a list: its lines start at the top, more room shows more of them
        self.lines_x = []  # (0.8) a hairline between columns, drawn by the holder
        across = columns
        room = rect.width() - COLUMN_GAP * (across - 1)
        for column in range(1, across):
            self.lines_x.append(rect.x() + room * column // across + COLUMN_GAP * column - (COLUMN_GAP + 1) // 2)
        self.lines_y = [top + line * (high + ROW_GAP) - (ROW_GAP + 1) // 2 for line in range(1, lines)]
        for i, item in enumerate(shown):
            column, line = i // lines, i % lines  # (0.8) down each column, then the next, as Live's Sound
            left, right = room * column // across, room * (column + 1) // across
            item.setGeometry(QRect(rect.x() + left + COLUMN_GAP * column, top + line * (high + ROW_GAP), right - left, high))
        parent = self.parentWidget()
        if parent is not None:
            parent.update()


def _is_quiet(strip: Strip) -> bool:
    return strip.fader.muted or strip.fader.db <= LOW


def _pill_style(name: str) -> str:
    return (f"#{name} {{ background: {theme.CHROME}; border: 1px solid {theme.EDGE}; border-radius: 15px; }}"
            f"#{name} QPushButton {{ background: transparent; border: none; border-radius: 12px; padding: 0 10px;"
            # (user 2026-12-24 "white is not flushed") 22 + the 1 px edge each side = 24: in the 30 px pill with its
            # edge and 2 px inset, the same gap above, below and at both ends
            f" min-height: 22px; max-height: 22px; color: {theme.SEG_TEXT}; font-weight: 700; font-size: 12px;"
            " border: 1px solid transparent; }"
            f"#{name} QPushButton:hover {{ color: {theme.TEXT}; }}"
            # (user 2026-12-04) the same silver pick as Live | Build
            + theme.pick_checked(f"#{name} QPushButton"))


class SoundStrips(QFrame):
    """The Sound card under the canvas: a row of strips that scrolls sideways, with a heading that folds it
    away (remembered), where they play, and +."""

    def __init__(self, on_change: Callable[[str, dict], None], on_open: Callable[[str], None],
                 on_menu: Callable[[str | None, object], None] | None = None,
                 on_types: Callable[[str | None], None] | None = None,
                 on_rename: Callable[[str, str], None] | None = None,
                 on_filters: Callable[[str], None] | None = None,
                 on_select: Callable[[str], None] | None = None):
        super().__init__()
        self.on_select = on_select  # a click on a strip's name: pick it (the gear opens its settings)
        self.on_rename = on_rename  # (sound id, new name): double-clicking a strip's name
        self.on_filters = on_filters  # a strip's Filters button
        self.on_types = on_types or (lambda _name: None)  # opens Types on that type (None: the first)
        self.setObjectName("soundCard")
        # (Petal BUILD3-SPEC) a rounded card, its title on a tinted bar (paintEvent); its rows as they were
        self.setStyleSheet("#soundCard { background: transparent; border: none; }")
        # As wide as the canvas above, never wider: its heading fits itself to that (_fit_head).
        self.setSizePolicy(QSizePolicy.Policy.Ignored, self.sizePolicy().verticalPolicy())
        self.on_change, self.on_open = on_change, on_open
        self.on_menu = on_menu or (lambda _sid, _at: None)  # (sound id, or None for + Add; where)
        self.selected: str | None = None
        self.strips: dict[str, Strip] = {}
        # (user 2026-12-16) sound files' Play / Pause on their strips: the window sets on_media (media_control).
        # Their lines move on every MEDIA_TICK_MS while one plays and the card shows; the player is asked every
        # MEDIA_READ_S (Root: the engine's player can wait under load), and every MEDIA_IDLE_S while none plays
        # (a hotkey may start one).
        self.on_media: Callable | None = None
        self._media_timer = QTimer(self)
        self._media_timer.timeout.connect(self._media_tick)
        self._media_read = 0.0
        self._shape: tuple = ()
        col = QVBoxLayout(self)
        col.setContentsMargins(*PANE_MARGINS)
        col.setSpacing(10)
        self.toggle = QPushButton()
        self.toggle.setCursor(Qt.CursorShape.PointingHandCursor)
        self.toggle.setStyleSheet(f"QPushButton {{ background: transparent; border: none; color: {theme.TEXT_BRIGHT};"
                                  " font-weight: 700; font-size: 16px; text-align: left; padding: 0 4px; }")
        self.toggle.clicked.connect(lambda: self.set_open(not self.is_open))
        self.short = False  # (user 2026-12-16) a short window: shorter strips, tighter card (set_short)
        # (V1 mockup 10) One row: Sound, then the search, All | This Bloom, the type and the green Add. A narrow
        # card puts the search and its pills on a line of their own under it.
        self.head = head = QHBoxLayout()
        head.setContentsMargins(0, 0, 0, 0)
        head.setSpacing(8)
        head.addWidget(self.toggle)
        self.where = QLabel("")
        self.where.setStyleSheet(f"color: {theme.LABEL}; font-size: 12px; background: transparent;")
        head.addWidget(self.where)
        # "+9": the sounds scrolled out of view (and muted ones left out), so none is forgotten. A click brings the
        # next ones.
        self.rest = QPushButton()
        self.rest.setCursor(Qt.CursorShape.PointingHandCursor)
        self.rest.setStyleSheet(f"QPushButton {{ background: {theme.RAISED}; border: 1px solid {theme.SECTION_EDGE};"
                                f" border-radius: 10px; padding: 0 8px; min-height: 18px; max-height: 18px;"
                                f" color: {theme.TEXT}; font-size: 11px; font-weight: 700; }}"
                                f"QPushButton:hover {{ color: {theme.TEXT_BRIGHT}; border-color: {theme.EDGE_STRONG}; }}")
        self.rest.clicked.connect(self._show_rest)
        self.rest.hide()
        head.addWidget(self.rest)
        # (Petal sound-final) the picked sound file's time left, how far it's got and Start Over
        self.media_bar = _MediaBar()
        self.media_box = QHBoxLayout(self.media_bar)
        self.media_box.setContentsMargins(4, 0, 4, 0)
        self.media_box.setSpacing(6)
        self.media_bar.setMinimumWidth(MEDIA_BAR_LEAST)
        self.media_bar.setMaximumWidth(MEDIA_BAR_W)
        self.media_bar.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.media_bar.hide()
        self._docked = None
        head.addWidget(self.media_bar, 2)  # grows into the room beside the title, up to MEDIA_BAR_W
        head.addStretch(1)
        self.add = QPushButton()
        from PySide6.QtGui import QIcon

        from sprigcast.app.library import _bold_plus

        # (user 12-27 "plus is too bulky") the Blooms bar's quiet green plus, no block; a 30 px spot so the header
        # keeps its height (Lichen, build 16: the style holds the size, never squashed in a short window)
        self.add.setIcon(QIcon(_bold_plus(theme.ACCENT, 15, 2.8)))
        self.add.setIconSize(QSize(15, 15))
        self.add.setCursor(Qt.CursorShape.PointingHandCursor)
        self.add.setToolTip(tr("Add a mic, desktop sound, app sound or sound file"))
        self.add.setAccessibleName(tr("Add a sound"))
        self.add.setObjectName("soundAdd")
        self.add.setStyleSheet(f"#soundAdd {{ background: transparent; border: none; border-radius: 8px; padding: 0px;"
                               " min-width: 30px; max-width: 30px; min-height: 30px; max-height: 30px; }"
                               f"#soundAdd:hover {{ background: {theme.RAISED}; }}")
        self.add.setFixedSize(30, 30)  # (after the style)
        self.add.clicked.connect(lambda: self.on_menu(None, self.add.mapToGlobal(self.add.rect().bottomLeft())))
        head.addWidget(self.add)
        col.addLayout(head)
        self.second = QHBoxLayout()  # the search and its pills, when the card is narrow
        self.second.setContentsMargins(0, 0, 0, 0)
        col.addLayout(self.second)
        self.wrapped = False
        # A long list: find one by name, show this bloom's sounds only, or one type (coloured as on Live).
        self.finder = QWidget()
        find = QHBoxLayout(self.finder)
        find.setContentsMargins(0, 0, 0, 0)
        find.setSpacing(8)
        self.search = QLineEdit()
        self.search.setPlaceholderText(tt("Find a sound"))
        self.search.setClearButtonEnabled(True)
        self.search.addAction(icons.icon("search", theme.TEXT, 14), QLineEdit.ActionPosition.LeadingPosition)
        a11y.name_field(self.search)  # (Dew, trial 3) its search and clear buttons named for screen readers
        # Up to 172 wide; down to 110 in a half-screen window (Version 1), so Title Case pills keep their room.
        self.search.setFixedHeight(30)
        self.search.setMinimumWidth(96)
        self.search.setMaximumWidth(172)
        self.search.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.search.setStyleSheet(f"QLineEdit {{ background: {theme.FIELD}; border: 1px solid {theme.FIELD_EDGE};"
                                  f" border-radius: 12px; padding: 0px 6px; color: {theme.TEXT_BRIGHT}; }}"
                                  f"QLineEdit:focus {{ border-color: {theme.ACCENT}; }}")
        self.search.textChanged.connect(lambda _t: self._filter())
        self.search.setMinimumWidth(self._search_whole())  # its words whole, never "Find a so…"
        # (user 2026-12-19 "on smaller screens these utilize icons to save space") beside a tall canvas the search
        # is a magnifier that opens the box, and All | This Bloom are icons (set_side)
        self.find_button = QPushButton()
        self.find_button.setCheckable(True)
        self.find_button.setIcon(icons.icon("search", theme.TEXT, 14))
        self.find_button.setIconSize(QSize(14, 14))
        self.find_button.setFixedSize(30, 30)
        self.find_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.find_button.setToolTip(tr("Find a sound"))
        self.find_button.setAccessibleName(tr("Find a sound"))
        self.find_button.setStyleSheet(f"QPushButton {{ background: {theme.FIELD}; border: 1px solid {theme.FIELD_EDGE};"
                                       " border-radius: 15px; min-width: 28px; min-height: 28px; padding: 0; }"
                                       f"QPushButton:checked {{ border-color: {theme.ACCENT}; }}")
        self.find_button.toggled.connect(self._find_toggled)
        self.find_button.hide()
        find.addWidget(self.find_button)
        find.addWidget(self.search, 1)
        # (user 12-26, Petal sound-final) Faders | Rows beside the search (right-click Show Sounds As still works)
        self.look_pill, self.look_chips = self._pill("soundLook", (("faders", "Faders"), ("rows", "Rows")),
                                                     lambda key: self.set_look(key))
        find.addWidget(self.look_pill)
        pill = QFrame()
        pill.setObjectName("soundShow")
        pill.setStyleSheet(_pill_style("soundShow"))
        pill.setFixedHeight(30)
        pills = QHBoxLayout(pill)
        pills.setContentsMargins(2, 2, 2, 2)
        pills.setSpacing(2)
        self.chips: dict[str, QPushButton] = {}
        for key, text in (("all", "All"), ("here", "This Bloom")):
            chip = QPushButton(tt(text))
            chip.setCheckable(True)
            chip.setAutoExclusive(True)
            chip.setCursor(Qt.CursorShape.PointingHandCursor)
            chip.clicked.connect(lambda _on=False, k=key: self._pick(k))
            self.chips[key] = chip
            pills.addWidget(chip)
        find.addWidget(pill)
        self.kind = QPushButton()  # the sound's type: a pill that lists the types A to Z
        self.kind.setFixedHeight(30)
        self.kind.setCursor(Qt.CursorShape.PointingHandCursor)
        self.kind.setToolTip(tr("Show one type"))
        self.kind.setStyleSheet(self._kind_style(False))
        from sprigcast.app.menu_look import V1Menu

        self.kind_menu = V1Menu("", self.kind)  # (V1 mockup 40)
        self.kind_menu.setProperty("menuPlain", True)  # a list of names: no job tiles
        theme.rounded_menus(self.kind_menu)
        self.kind_actions: dict[str, object] = {}
        self.kind.setMenu(self.kind_menu)
        find.addWidget(self.kind)
        head.insertWidget(head.indexOf(self.add), self.finder)
        # (user 2026-12-02, Petal's board v9) This Bloom first: a sound not in the bloom you're on stays hidden
        # until you pick All
        self.showing = str(QSettings().value(SHOW_KEY, "here"))
        if self.showing not in self.chips:
            self.showing = "here"
        self.chips[self.showing].setChecked(True)
        self.type_shown = str(QSettings().value(TYPE_KEY, ""))
        self._types_shown: tuple = ()
        self.here: set[str] | None = None  # the sounds heard in the bloom you're building ("This bloom")
        self.scroller = QScrollArea()
        self.scroller.setWidgetResizable(True)
        self.scroller.setFrameShape(QFrame.Shape.NoFrame)
        self.scroller.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        # (Dew's sweep 11) room for the strips AND the sideways scroll bar under them: 12 px was less than the bar,
        # so with many sounds the bar sat over the strips' Mute and Settings
        self.scroller.setFixedHeight(STRIP_H + 6 + theme.SCROLL_GAP + 3)  # (the bar's own bottom margin, less 1 px, so a
        # 1024 x 768 screen still fits Build: test_live_layout)
        # (user 12-26 "a small scrolling effect that clips the top or bottom") the sideways bar's bottom margin 1 px
        # less (3, not 4): the room under the strips is 6 + SCROLL_GAP + 3, and the theme's 18 px bar left the
        # strips 1 px taller than what shows, so the wheel scrolled them up and down by that pixel
        self.scroller.setStyleSheet(theme.CLEAR_SCROLL + theme.SNUG_SIDEWAYS_BAR)
        holder = _Holder()
        self.row = _StripRow(holder)
        self.row.setContentsMargins(0, 0, 0, 0)
        self.row.setSpacing(10)
        self.row.addStretch(1)
        self.scroller.setWidget(holder)
        col.addWidget(self.scroller)
        self.fade = _Fade(self.scroller)
        self.fade.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.scroller.horizontalScrollBar().rangeChanged.connect(lambda *_: self._place_fade())
        self.scroller.horizontalScrollBar().valueChanged.connect(lambda *_: self._place_fade())
        # (user 2026-12-04 "the sound card enlarge and shrink, it does not hold its size or space") the card keeps
        # the strips' height whatever shows: "No sound matches." sits over the empty strip area, not on a line of
        # its own under it, and "No sounds yet" takes the same room, so the canvas above never jumps.
        self.none_found = QLabel(tr("No sound matches."), self.scroller)
        self.none_found.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.none_found.setStyleSheet(f"color: {theme.MUTED}; padding: 4px; background: transparent;")
        self.none_found.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.none_found.hide()
        # (Petal 2026-12-23) an empty card says so in a Title Case line over a green Add a Sound, which opens the
        # same sheet as the + beside Sound
        self.empty = QFrame()
        self.empty.setObjectName("noSounds")
        self.empty.setStyleSheet("#noSounds { background: transparent; }")
        middle = QVBoxLayout(self.empty)
        middle.setContentsMargins(4, 4, 4, 30)  # (a heading's height more below: the pair sits in the card's middle)
        middle.setSpacing(10)
        middle.addStretch(1)
        self.empty_words = QLabel(tt("No Sounds Yet · Add a Mic, Desktop Sound, App Sound or Audio File"))
        self.empty_words.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_words.setWordWrap(True)
        self.empty_words.setStyleSheet(f"color: {theme.LABEL}; font-weight: 700; background: transparent;")
        middle.addWidget(self.empty_words)
        from sprigcast.app.card import PRIMARY_PILL

        self.empty_add = QPushButton(tt("Add a Sound"))
        self.empty_add.setStyleSheet(PRIMARY_PILL)
        self.empty_add.setCursor(Qt.CursorShape.PointingHandCursor)
        self.empty_add.setAutoDefault(False)
        self.empty_add.clicked.connect(
            lambda: self.on_menu(None, self.empty_add.mapToGlobal(self.empty_add.rect().bottomLeft())))
        middle.addWidget(self.empty_add, 0, Qt.AlignmentFlag.AlignHCenter)
        middle.addStretch(1)
        # The strips' own room. Not the scroll bar's 12 more: that kept a 1024x768 window 12 px too tall to fit its
        # screen with no sounds yet (test_live_layout).
        # (Petal row 41) at least the strips' room, and any more the card is given: fixed, the card's extra height went
        # into the gaps, and at 1024 "Sound" and its + sat under an empty head band
        self.empty.setMinimumHeight(STRIP_H)
        self.empty.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
        col.addWidget(self.empty, 1)
        self._held: list = []  # (sound id, strip) made a turn at a time, hidden until the last (_show_held)
        self._row_rested: float | None = None  # when the row's layout was set to rest for them
        self._batch_timer = QTimer(self, singleShot=True, interval=0)
        self._batch_timer.timeout.connect(self._next_batch)
        self._rest_timer = QTimer(self, singleShot=True, interval=0)
        self._rest_timer.timeout.connect(self._count_rest)
        for bar in (self.scroller.horizontalScrollBar(), self.scroller.verticalScrollBar()):
            bar.valueChanged.connect(lambda *_: self._rest_timer.start())
            bar.rangeChanged.connect(lambda *_: self._rest_timer.start())
        self.scroller.viewport().installEventFilter(self)
        self.quiet = QSettings().value(QUIET_KEY, True, type=bool)
        # (0.8) Rows first: a low pane of fader lines; Faders (upright strips) stays the other choice, remembered
        look = str(QSettings().value(LOOK_KEY, DEFAULT_LOOK))
        self.look = look if look in ("rows", "faders") else DEFAULT_LOOK
        self.look_chips[self.look].setChecked(True)
        self._lay()
        if self.look == "rows":
            self._heights()  # (the upright strips keep their fixed room until the window sizes them)
        self.is_open = QSettings().value(FOLD_KEY, True, type=bool)
        self.set_open(self.is_open)

    def _pill(self, name: str, keys: tuple, picked: Callable[[str], None]) -> tuple:
        """A two-way pick in the Sound bar: its frame and {key: chip}."""
        pill = QFrame()
        pill.setObjectName(name)
        pill.setStyleSheet(_pill_style(name))
        pill.setFixedHeight(30)
        row = QHBoxLayout(pill)
        row.setContentsMargins(2, 2, 2, 2)
        row.setSpacing(2)
        chips = {}
        for key, text in keys:
            chip = QPushButton(tt(text))
            chip.setCheckable(True)
            chip.setAutoExclusive(True)
            chip.setCursor(Qt.CursorShape.PointingHandCursor)
            chip.clicked.connect(lambda _on=False, k=key: picked(k))
            chips[key] = chip
            row.addWidget(chip)
        return pill, chips

    def paintEvent(self, event) -> None:  # noqa: N802
        """The title row on a plain tinted bar with a line under it, as every card."""
        from sprigcast.app.live_stage import CARD_ROUND, paint_card

        if self.side:
            paint_card(self, CARD_ROUND, 0)
            return
        top = self.layout().contentsMargins().top()
        bar = top + max(self.toggle.height(), self.add.height()) + top
        if self.wrapped:
            bar += self.layout().spacing() + max((w.height() for w in (self.finder,) if not w.isHidden()), default=0)
        paint_card(self, CARD_ROUND, bar)

    def set_where(self, bloom: str, sprig: bool = False) -> None:
        """"Plays in <bloom>": whose sound you're hearing while you build. sprig: a sprig is open, so the chip is
        This Sprig and the line says "In <sprig>" (its own leaves' sounds; user 2026-12-16)."""
        if sprig:
            self.where.setText(tr("In {sprig}", sprig=bloom) if bloom else "")
            self.chips["here"].setText(tt("This Sprig"))
            self.chips["here"].setToolTip(tr("Only the sounds of the sprigs in {sprig}", sprig=bloom) if bloom else "")
        else:
            self.where.setText((tr("Plays in {bloom}", bloom=bloom) if bloom else ""))
            self.chips["here"].setText(tt("This Bloom"))
            self.chips["here"].setToolTip(tr("Only the sounds that play in {bloom}", bloom=bloom) if bloom else "")
        self._sprig_open = sprig
        self._chip_words()
        self._fit_head()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._place_fade()
        if not self.empty.isHidden() and not getattr(self, "_said_empty", False) and self.isVisible():
            self._said_empty = True  # (Petal row 41) once: where the empty card's words went, head or below
            log.info("sound: no sounds yet, head at %d px, the empty words fill %d px under it",
                     self.toggle.y(), self.empty.height())
        if event.size().width() != event.oldSize().width():  # (Maple, Mac build 22: 450 ms while the window was
            self._fit_head()  # dragged taller) the head's row only cares about the width

    side = False

    def set_side(self, on: bool) -> None:
        """(user 2026-12-19) Sound beside a tall canvas in a short window: a tall, narrow card, its strips lying down
        as rows one under another (Strip.set_row) that scroll up and down, and its search and picks as icons."""
        if on == self.side:
            return
        self.side = on
        self.look_pill.setVisible(not on)  # beside a tall canvas there's only room for rows
        self._lay()
        self._heights()
        self.setSizePolicy(QSizePolicy.Policy.Fixed if on else QSizePolicy.Policy.Ignored,
                           QSizePolicy.Policy.Expanding if on else QSizePolicy.Policy.Preferred)
        self._place_fade()
        self._set_icons()

    def _lay(self) -> None:
        """The strips upright in one line, lying in a grid (Rows), or lying one under another (beside a tall canvas)."""
        # (Petal, user 2026-12-29 "keep the way the sounds look") beside a tall canvas: the same rows, in one column
        grid = down = self.look == "rows" or self.side
        self.row.grid = grid
        self.row.setSpacing(ROW_GAP if grid else SLIM_GAP)
        self.row.setContentsMargins(0, 0, 0, 0)
        off, needed = Qt.ScrollBarPolicy.ScrollBarAlwaysOff, Qt.ScrollBarPolicy.ScrollBarAsNeeded
        self.scroller.setHorizontalScrollBarPolicy(off if down else needed)
        self.scroller.setVerticalScrollBarPolicy(needed if down else off)
        for strip in self.strips.values():
            strip.set_row(down, grid)
        if hasattr(self, "selected"):
            self._dock()
        self._widths()

    def set_look(self, look: str) -> None:
        """Rows or Faders (right-click the card), remembered."""
        if not self.look_chips[look].isChecked():
            self.look_chips[look].setChecked(True)
        if look != self.look:
            self.look = look
            QSettings().setValue(LOOK_KEY, look)
            self._chip_words()
            self._lay()
            self._heights()
            self._place_fade()

    def set_quiet(self, on: bool) -> None:
        self.quiet = on
        QSettings().setValue(QUIET_KEY, on)
        self._filter()

    def _widths(self) -> None:
        """Upright strips share one width: enough for the longest name shown, and more (up to STRIP_WIDE) when they
        all fit with room over; a few of them stand in the middle of the card."""
        self.row.room = self.scroller.viewport().height()
        if self.row.grid and self.scroller.viewport().width() > 0:  # a wheel step is one whole line
            _columns, high = self.row.cells(self.scroller.viewport().width())
            self.scroller.verticalScrollBar().setSingleStep(max(1, high + ROW_GAP))
        if self.side or self.row.grid:
            self.row.invalidate()
            self.scroller.widget().updateGeometry()
            return
        shown = [strip for strip in self.strips.values() if not strip.isHidden()]
        room = self.scroller.viewport().width()
        if shown and room > 0:
            # (user 12-26 picked Petal's Slimmest) the columns share the card's width evenly, SLIM_LEAST to
            # SLIM_MOST (wider for a name's longest word, so names are never cut); below that they scroll sideways
            share = (room - SLIM_GAP * (len(shown) - 1)) // len(shown)
            wide = max(SLIM_LEAST, min(SLIM_MOST, share))
            for strip in self.strips.values():
                # (Petal) one name size: a column whose longest word needs more widens, the rest keep the share
                strip.set_wide(min(SLIM_MOST, max(wide, strip.word_need())))
        self.row.setContentsMargins(0, 0, 0, 0)
        self.scroller.widget().update()  # the lines between columns move with them

    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        if event.type() == QEvent.Type.Resize and watched is self.scroller.viewport():
            self._widths()
            self._rest_timer.start()
        return super().eventFilter(watched, event)

    def _count_rest(self) -> None:
        """How many of the sounds picked to show are out of sight, beside the title."""
        view, holder = self.scroller.viewport().rect(), self.scroller.widget()
        away = 0
        if self.is_open:
            away = getattr(self, "_quiet_out", 0)
            for strip in self.strips.values():
                if not strip.isHidden() and not view.contains(holder.mapToParent(strip.geometry().center())):
                    away += 1
        words = f"+{away}" if away else ""
        if words == self.rest.text() and self.rest.isHidden() == (not away):
            return
        fit = len(words) != len(self.rest.text())
        self.rest.setText(words)
        self.rest.setToolTip(tr("{n} more sounds: scroll, or click to see the next ones", n=away))
        self.rest.setAccessibleName(self.rest.toolTip())
        self.rest.setVisible(bool(away))
        if fit:
            self._fit_head()

    def _show_rest(self) -> None:
        down = self.side or self.row.grid
        bar = self.scroller.verticalScrollBar() if down else self.scroller.horizontalScrollBar()
        if bar.maximum() <= 0:  # only muted ones are left out: show them again
            self.set_quiet(True)
            return
        bar.setValue(0 if bar.value() >= bar.maximum() else bar.value() + bar.pageStep())

    def contextMenuEvent(self, event) -> None:  # noqa: N802
        """Right-click the empty part of the card: how the sounds are laid out. (A strip has its own menu.)"""
        menu = self._look_menu()
        menu.exec(event.globalPos())
        menu.deleteLater()
        event.accept()

    def _look_menu(self) -> QMenu:
        from sprigcast.app.menu_look import V1Menu, line_icon

        menu = V1Menu("", self)
        theme.rounded_menus(menu)
        menu.heading(tr("Show Sounds As"))
        for look, words, icon in (("rows", "Rows", "menu"), ("faders", "Faders", "mixer")):
            action = menu.addAction(line_icon(icon), tt(words))
            action.setCheckable(True)
            action.setChecked(look == self.look)
            action.setEnabled(not self.side)  # beside a tall canvas there's only room for rows
            action.triggered.connect(lambda _on=False, k=look: self.set_look(k))
        menu.addSeparator()
        quiet = menu.addAction(line_icon("eye"), tt("Show Quiet Sounds"))
        quiet.setToolTip(tr("Muted sounds, and ones turned all the way down"))
        quiet.setCheckable(True)
        quiet.setChecked(self.quiet)
        quiet.triggered.connect(self.set_quiet)
        menu.setToolTipsVisible(True)
        return menu

    icons = False

    def _set_icons(self) -> None:
        """(user 2026-12-19 "same with all smaller screens use icons to save space") a short window, or Sound beside
        a tall canvas: the search is a magnifier that opens the box, All | This Bloom and the type are icons, so the
        title row keeps one line."""
        on = self.short or self.side
        if on == self.icons:
            return
        self.icons = on
        self.find_button.setVisible(on)
        self.find_button.setChecked(bool(self.search.text()))
        self.search.setVisible(not on or bool(self.search.text()))
        self.search.setMinimumWidth(self._search_whole())
        self._kind_words()
        self._chip_words()
        self._fit_head()

    def _heights(self) -> None:
        if self.side:
            self.scroller.setMinimumHeight(0)
            self.scroller.setMaximumHeight(16777215)
            self.empty.setMinimumHeight(0)
            self.empty.setMaximumHeight(16777215)
        else:
            # (Petal, Build screen check) at least a strip's height; taller when the canvas above leaves room, so
            # the faders fill the card instead of the canvas card keeping empty bands (BuildStage._cap_card)
            high = SHORT_STRIP_H if self.short else STRIP_H
            if self.look == "rows":  # a low pane: ROWS_SHOWN cells down each column, more scroll
                shown = 2 if self.short else ROWS_SHOWN  # (1024 x 768: Build still fits its screen)
                high = shown * CELL_LEAST + (shown - 1) * ROW_GAP
                self.scroller.setMinimumHeight(high)  # taller when the picture above leaves room: more lines show
                self.scroller.setMaximumHeight(16777215)
                self.empty.setMinimumHeight(high)
                self.empty.setMaximumHeight(16777215)  # (Petal row 41) held to `high`, the rest went above the head
                return
            self.scroller.setMinimumHeight(high + 6 + theme.SCROLL_GAP + 3)
            self.scroller.setMaximumHeight(16777215)
            self.empty.setMinimumHeight(high)
            self.empty.setMaximumHeight(16777215)

    def _find_toggled(self, on: bool) -> None:
        if not self.icons:
            return
        self.search.setVisible(on)
        self.search.setMinimumWidth(self._search_whole())
        if on:
            self.search.setFocus()
        elif self.search.text():
            self.search.clear()
        self._fit_head()

    def _chip_words(self) -> None:
        """Words on All | This Bloom, or beside a tall canvas their icons (the words in the tooltips)."""
        here = self.chips["here"]
        if not hasattr(self, "_chip_text"):
            self._chip_text = {}
        for key, chip in self.chips.items():
            if chip.text():
                self._chip_text[key] = chip.text()
        if self.icons:
            sprig = getattr(self, "_sprig_open", False)
            for key, chip in self.chips.items():
                name = {"all": "speaker", "here": "sprig" if (key == "here" and sprig) else "bloom"}[key]
                # dark on the silver pick, light beside it: the icon is all the pill says now
                chip.setIcon(icons.icon(name, theme.PICK_TEXT if chip.isChecked() else theme.TEXT, 16))
                chip.setIconSize(QSize(16, 16))
                words = self._chip_text.get(key, "")
                if key == "all":
                    chip.setToolTip(tr("Every sound ({value})", value=len(self._later[0]) if self._later else len(self.strips)))
                elif not here.toolTip():
                    chip.setToolTip(words)
                chip.setAccessibleName(words)
                chip.setText("")
        else:
            for key, chip in self.chips.items():
                if not chip.text() and self._chip_text.get(key):
                    chip.setIcon(QIcon())
                    chip.setText(self._chip_text[key])
        for key, chip in self.look_chips.items():  # (small screens = icons) Faders | Rows as their icons
            words = tt("Faders" if key == "faders" else "Rows")
            if self.icons:
                chip.setIcon(icons.icon("sliders" if key == "faders" else "menu",
                                        theme.PICK_TEXT if chip.isChecked() else theme.TEXT, 16))
                chip.setIconSize(QSize(16, 16))
                chip.setText("")
                chip.setToolTip(words)
                chip.setAccessibleName(words)
            elif not chip.text():
                chip.setIcon(QIcon())
                chip.setText(words)
                chip.setToolTip("")

    def _fit_head(self) -> None:
        """Everything on the title's row when it fits; then without "Plays in…" (This Bloom's tooltip says it);
        then the search and its pills on a line of their own, "Plays in…" back beside the title; and in a
        half-screen window (Mac, 840 wide) the type pill moves up beside +, so nothing is squashed or cut."""
        room = self.width() - 32
        if room <= 0 or getattr(self, "_fitting", False) or not self.is_open:
            # (Lichen, build 18) folded, the search and its pills are hidden and measure nothing: fitting then put
            # them back on the title's row, and opening Sound again in a narrow Vertical window showed them cut
            return
        now = self._head_now(room)
        if now == self._fitted:
            return  # (Dew, PC build 12) nothing in the row changed size: fitting moves its parts away and back, and each
            # move has Qt lay out the whole window there and then, 1172 ms of it in the middle of a garden switch
        self._fitting = True
        try:
            self._fit_head_now(room)
        finally:
            self._fitting = False
        self._fitted = self._head_now(room)

    _fitted: tuple | None = None  # what the title's row was last fitted for (_head_now)

    def _head_now(self, room: int) -> tuple:
        """Everything the title's row's fit follows from: its room, how it's laid out now, and each part's size."""
        self.toggle.setToolTip(self.where.text())
        rows = (self.head, self.finder.layout())
        parts = [w for box in rows for i in range(box.count()) if (w := box.itemAt(i).widget()) is not None]
        return (room, self.width(), self.short, self.icons, self.wrapped, getattr(self, "_snugged", False),
                tuple((id(w), not w.isHidden() and (w.sizeHint().width(), w.minimumWidth(), w.maximumWidth()))
                      for w in (*parts, *self.chips.values(), *self.look_chips.values()) if w is not self.finder),
                self.finder.isHidden())

    def set_brief(self, on: bool) -> None:
        """(user 2026-12-22, smaller screens) no "Plays in…" beside the title: the title's tooltip says it."""
        if on != getattr(self, "brief", False):
            self.brief = on
            self._fit_head()

    def _fit_head_now(self, room: int) -> None:
        # (user 12-27 "the user should already know what they are working on") no "Plays in…" beside the title at
        # any size: the This Bloom chip says it, and the title's tooltip keeps the bloom's name
        words = ""
        self.toggle.setToolTip(self.where.text())
        for button in (*self.chips.values(), *self.look_chips.values(),
                       *(() if self.icons else (self.kind,))):  # words whole (never "s Blo")
            want = button.sizeHint().width()
            if button.minimumWidth() != want:
                button.setMinimumWidth(want)

        def needs() -> int:
            for box in (self.head, self.finder.layout()):
                box.invalidate()
            return self.head.sizeHint().width()

        def second() -> int:
            self.finder.layout().invalidate()
            return self.finder.layout().minimumSize().width()

        self._kind_up(False)
        self._wrap(False)
        self._snug(False)
        self.where.setVisible(bool(words))
        if needs() <= room:
            return
        self.where.hide()
        if needs() <= room:
            return
        if self.short:
            # (user 2026-12-17, build 19: the Vertical canvas still small in a short window) one line is a line of
            # height for the canvas: a narrower search and closer gaps before the search takes a line of its own
            self._snug(True)
            edge = self.layout().contentsMargins()
            if needs() <= self.width() - edge.left() - edge.right():  # (the short card's margins: 24 px, not 32)
                return
            self._snug(False)
        self._wrap(True)
        if second() > room:
            self._kind_up(True)
        self.where.setVisible(bool(words))
        if needs() > room:
            self.where.hide()

    def _snug(self, on: bool) -> None:
        """The title's row a little tighter: the search down to SNUG_SEARCH wide (its words still whole) and closer
        gaps, so a short window keeps Sound's search on the title's line."""
        if on == getattr(self, "_snugged", False):
            return
        self._snugged = on
        whole = self._search_whole()
        self.search.setMinimumWidth(whole)
        self.search.setMaximumWidth(max(SNUG_SEARCH, whole) if on else max(172, whole))
        self.head.setSpacing(6 if on else 8)
        self.finder.layout().setSpacing(6 if on else 8)
        for widget in (self.search, self.finder):  # measured as they are now, not as remembered
            widget.updateGeometry()

    def _search_whole(self) -> int:
        """How wide the search must be for "Find a sound" to show whole in its font as styled: Lichen's Ubuntu
        (build 19) showed "Find a so…" at the fixed SNUG_SEARCH. The box's own edges, icon and clear button are its
        least width less the widest letter it allows for."""
        if self.icons:  # opened from its magnifier: it takes the room the pills leave
            return 64
        box = self.search
        box.ensurePolished()
        metrics = box.fontMetrics()
        return box.minimumSizeHint().width() - metrics.maxWidth() + metrics.horizontalAdvance(box.placeholderText()) + 4

    def _kind_up(self, on: bool) -> None:
        find = self.finder.layout()
        if on == (find.indexOf(self.kind) < 0):
            return
        if on:
            find.removeWidget(self.kind)
            self.head.insertWidget(self.head.indexOf(self.add), self.kind)
        else:
            self.head.removeWidget(self.kind)
            find.addWidget(self.kind)
        self.kind.setVisible(self.is_open and (bool(self.strips) or self._later is not None))

    def _wrap(self, on: bool) -> None:
        if on == self.wrapped:
            return
        self.wrapped = on
        # (Lichen, build 16) two header lines take a row's height: closer rows give it back, so a short window
        # keeps the + whole without growing
        self._spacing()
        if on:
            self.head.removeWidget(self.finder)
            # (Petal sound-final) snug at the line's left, never stretched across it
            self.second.addWidget(self.finder, 0, Qt.AlignmentFlag.AlignLeft)
        else:
            self.second.removeWidget(self.finder)
            self.head.insertWidget(self.head.indexOf(self.add), self.finder)

    def _spacing(self) -> None:
        """Rows closer when the header wraps (4) or the window is short (6), else 10."""
        self.layout().setSpacing(4 if self.wrapped else 6 if self.short else 10)

    def _place_fade(self) -> None:
        bar = self.scroller.horizontalScrollBar()
        more = bar.maximum() > 0 and bar.value() < bar.maximum() and not self.side
        self.fade.setGeometry(self.scroller.width() - 56, 0, 56, self.scroller.height())
        self.none_found.setGeometry(self.scroller.rect())
        self.fade.setVisible(more)
        self.fade.raise_()

    def set_short(self, on: bool) -> None:
        """(user 2026-12-16 "why is this so small", then "scaled for smaller screen ... so that everything is
        visible") a short window keeps Sound open with shorter strips and a tighter card, so the canvas gets the
        height and every sound is still there."""
        if on == self.short:
            return
        self.short = on
        self.layout().setContentsMargins(*(SHORT_MARGINS if on else PANE_MARGINS))
        self._spacing()
        self._heights()
        for strip in self.strips.values():
            strip.set_compact(on)
        self._set_icons()
        self._fit_head()  # short or not, the title's row may fit on one line now (_snug)

    def set_open(self, on: bool) -> None:
        self.is_open = on
        QSettings().setValue(FOLD_KEY, on)
        self.toggle.setText(tr("Sound") + ("" if on else "  ▸"))
        some = bool(self.strips) or self._later is not None  # (or on their way: never "No Sounds Yet" for a blink)
        self.scroller.setVisible(on and some)
        self.empty.setVisible(on and not some)
        self.finder.setVisible(on and some)
        self.kind.setVisible(on and some)
        self._filter()
        if on:
            self._fit_head()  # what fits now that the search and its pills show again
        if on and self._media_strips():
            self._media_soon()
        if self.on_fold is not None:
            self.on_fold()

    on_fold: Callable[[], None] | None = None  # Build's stage gives the room to the canvas, or back to Sound

    def _pick(self, key: str) -> None:
        self.showing = key
        if self.icons:
            QTimer.singleShot(0, self, self._chip_words)  # the lit pill's icon dark once it shows lit
        QSettings().setValue(SHOW_KEY, key)
        self._filter()

    def _fill_types(self) -> None:
        """The Type pill's list: every type (with how many sounds it has), then Types…."""
        if self._later is not None:
            return  # more strips are on their way: once, when they're all there
        counts = {g: sum(s.group == g for s in self.strips.values()) for g in GROUPS}
        if self.type_shown and self.type_shown not in GROUPS:
            self.type_shown = ""  # it was removed or renamed
        key = (tuple((g, group_colour(g), counts[g]) for g in GROUPS), self.type_shown)
        if key == self._types_shown:
            return
        self._types_shown = key
        menu = self.kind_menu
        menu.clear()
        self.kind_actions = {"": menu.addAction(tt("All types"), lambda: self._pick_type(""))}
        for g in GROUPS:  # (V1 mockup 40) the type's dot, its name, and how many sounds it has at the right
            self.kind_actions[g] = menu.addAction(_dot(group_colour(g)), f"{tr(g)}\t{counts[g]}",
                                                  lambda g=g: self._pick_type(g))
        for g, action in self.kind_actions.items():  # the one shown is lit
            action.setCheckable(True)
            action.setChecked(g == self.type_shown)
        menu.addSeparator()
        # Opened after the menu has closed, as right-click → Type does: a window opened from inside the button's
        # menu was missing for Windows' UI Automation (PC 2026-11-20) and could swallow the click.
        # (Petal's sound types v1) one Types pop-up, opened on the type shown, in place of New type and Edit
        menu.addAction(tt("Types…"), lambda: QTimer.singleShot(0, self, lambda: self.on_types(self.type_shown or None)))
        self.kind.setText(tr(self.type_shown) if self.type_shown else tt("All Types"))
        self._kind_words()

    @staticmethod
    def _kind_style(icon: bool) -> str:  # noqa: D102
        """(user 2026-12-24 "using a lot of space for that small icon") as an icon the pill hugs it and its chevron."""
        if icon:  # the chevron is drawn into the icon (with_chevron): Qt's indicator kept room for words
            return (theme.button_style(15, "0px 9px", extra="font-size: 12px; font-weight: 600;")
                    + "QPushButton::menu-indicator { image: none; width: 0px; }")
        return (theme.button_style(15, "0px 12px", extra="font-size: 12px; font-weight: 600;")
                + theme.menu_arrow_style(pad=12))

    def _kind_words(self) -> None:
        """Beside a tall canvas the type pill is an icon: the type's own dot when one is shown, else the sliders;
        its words go in the tooltip."""
        words = tr(self.type_shown) if self.type_shown else tt("All Types")
        self.kind.setStyleSheet(self._kind_style(self.icons))
        if self.icons:  # the icon, a little air, the chevron: Qt's own hint keeps room for words it no longer has
            self.kind.setFixedWidth(KIND_ICON_W)
        else:
            self.kind.setMinimumWidth(0)  # measured again from the new look (_fit_head)
            self.kind.setMaximumWidth(16777215)
        if self.icons:
            self.kind.setText("")
            self.kind.setIcon(_with_chevron(_dot(group_colour(self.type_shown)) if self.type_shown
                                            else icons.icon("sliders", theme.TEXT, 16)))
            self.kind.setIconSize(QSize(CHEVRON_ICON_W, 16))
            self.kind.setToolTip(tr("Showing {value}: pick one type", value=words))
        else:
            self.kind.setIcon(QIcon())
            self.kind.setText(words)
            self.kind.setToolTip(tr("Show one type"))
        self.kind.setAccessibleName(words)


    def _pick_type(self, group: str) -> None:
        self.type_shown = group
        QSettings().setValue(TYPE_KEY, group)
        self._filter()

    def set_here(self, ids: set[str] | None) -> None:
        """The sounds heard in the bloom you're building (for "This bloom")."""
        self.here = set(ids) if ids is not None else None
        self._filter()

    def matches(self, sid: str, strip: "Strip") -> bool:
        text = self.search.text().strip().casefold() if hasattr(self, "search") else ""
        if text and text not in strip.full_name.casefold():
            return False
        group = getattr(self, "type_shown", "")
        if group and group in GROUPS and strip.group != group:
            return False
        return getattr(self, "showing", "all") != "here" or self.here is None or sid in self.here

    def _lets(self, sid: str, strip: "Strip") -> bool:
        """The search, chip, type and Muted Sounds let it show."""
        return self.matches(sid, strip) and (getattr(self, "quiet", True) or not _is_quiet(strip))

    def _filter(self) -> None:
        """Show the strips the search, chip and type let through; each type says how many it has."""
        if not hasattr(self, "chips"):
            return
        shown = self._quiet_out = 0
        quiet = getattr(self, "quiet", True)
        for sid, strip in self.strips.items():
            keep = self.matches(sid, strip)
            if keep and not quiet and _is_quiet(strip):
                keep = False
                self._quiet_out += 1
            strip.setVisible(keep)
            shown += keep
        self._fill_types()
        self.chips["all"].setText(tr("All {value}", value=len(self._later[0]) if self._later else len(self.strips)))
        self._chip_words()
        open_ = getattr(self, "is_open", True)
        self.none_found.setGeometry(self.scroller.rect())
        self.none_found.setVisible(open_ and bool(self.strips) and not shown and self._later is None)
        self.none_found.raise_()
        if hasattr(self, "look"):
            self._widths()
            self._rest_timer.start()

    def show_sound(self, sounds: list, kinds: dict[str, str], tags: dict[str, str] | None = None) -> None:
        """Sound items (app/sound_card.Sound), each one's source kind (for its icon) and where it plays."""
        had = self._later[3] if self._later is not None else set(self.strips) if self.strips else None
        self._later = None  # this call is the newest: strips still waiting from an older one are dropped
        shape = tuple(s.id for s in sounds)
        if shape != self._shape:
            # Only the sounds that came or went: making every strip again held the window ~0.3 s while live
            # (PC test, 2026-11-17). The ones kept move into the new order. New ones come STRIPS_AT_ONCE at a
            # time, the rest on the next turns of the event loop: a garden switch making them all at once held
            # the window 549 ms (PC, 2026-11-27).
            self._shape = shape
            kinds_now = getattr(self, "_kinds", {})
            kept = {sid: strip for sid, strip in self.strips.items()
                    if sid in shape and kinds_now.get(sid) == kinds.get(sid)}
            # A strip going away whose type a new sound has takes that sound instead: a garden switch swaps
            # every sound, and making each strip again held the window 367-456 ms a turn (Dew, PC build 14)
            new = [s for s in sounds if s.id not in kept]
            for sid, strip in list(self.strips.items()):
                if sid in kept or strip is self._docked or strip.kind == "media" or strip.editor is not None:
                    continue
                sound = next((s for s in new if kinds.get(s.id, "") == strip.kind), None)
                if sound is not None:
                    new.remove(sound)
                    strip.take(sound)
                    kept[sound.id] = strip
                    del self.strips[sid]
                    self.strips[sound.id] = strip
            for sid, strip in self.strips.items():
                if sid not in kept:
                    if strip is self._docked:  # its line comes home before it goes
                        strip.media_home()
                        self._docked = None
                    self.row.removeWidget(strip)
                    strip.hide()  # (gone from sight now: it goes for good on the next turn)
                    strip.deleteLater()
            for at, sid in enumerate(sid for sid in shape if sid in kept):
                if self.row.itemAt(at).widget() is not kept[sid]:
                    self.row.removeWidget(kept[sid])
                    self.row.insertWidget(at, kept[sid])
            self.strips = {sid: kept[sid] for sid in shape if sid in kept}
            self._kinds = dict(kinds)
            hidden = opening.on() and not self.isVisible()  # SprigCast opens on Live: Build's strips can wait
            if self._make_some(sounds, kinds, tags, 0 if self.start_later or hidden else STRIPS_AT_ONCE):
                self._shape = None  # not all made yet: another call looks again
                self._later = (sounds, kinds, tags, had)
                # (Dew, build 17 trial 2: a switch to Main made Build's first hidden strip straight after the
                # switch, 125 ms on top of its own drawing) strips nobody sees wait a little, as the later ones do
                self._batch_timer.start(OPENING_LOOK_MS if hidden else 0 if self.isVisible() else HIDDEN_TURN_MS)
            self.start_later = False
            self.set_open(self.is_open)
        if self._later is None:
            self._show_held()  # (an older call's strips, held when this newer one dropped its last turns)
        self._kinds = dict(kinds)
        for sound in sounds:
            strip = self.strips.get(sound.id)
            if strip is not None:  # (else made on a later turn)
                self._fill_strip(strip, sound, tags)
        if self._later is None:
            self._all_made(had)

    _later: tuple | None = None  # what show_sound was given, while some of its strips are still to be made
    start_later = False  # the next show_sound makes its new strips from the next turn on: a garden switch's own turn
    # already draws the rest of the window (Dew, PC build 12: 1.5 s)

    def _make_some(self, sounds: list, kinds: dict[str, str], tags: dict[str, str] | None, most: int,
                   hold: bool = False) -> bool:
        """Make up to `most` of the strips still missing, each in its place. True: some are still missing.
        hold: placed hidden, all shown together once the last is made (_show_held)."""
        began = time.perf_counter()
        made_s = placed_s = inserted_s = 0.0
        made, left = 0, False
        for at, sound in enumerate(sounds):
            if sound.id in self.strips:
                continue
            if made >= most:
                left = True
                break
            made += 1
            step = time.perf_counter()
            strip = Strip(sound, kinds.get(sound.id, ""), self.on_change, self.on_open, self.on_menu,
                          self.on_rename, self.on_filters, self.on_select, self.side or self.row.grid, self.row.grid,
                          self.short)
            if kinds.get(sound.id) == "media" and self.on_media is not None:
                strip.add_media(self.on_media)
                self._media_soon()
            self._fill_strip(strip, sound, tags)
            placing = time.perf_counter()
            made_s += placing - step
            self.row.insertWidget(sum(s.id in self.strips for s in sounds[:at]), strip)
            inserted_s += time.perf_counter() - placing
            if hold:  # (Dew, build 17 trial: each strip shown on its own turn cost the window 130-170 ms of
                # laying out and drawing, three times on a garden switch) hidden now, all shown at once at the end
                strip.setVisible(False)
                if self.row.isEnabled():  # (Dew, build 17 PC: 156-299 ms between turns even with the strips
                    # hidden, the row laid out again after each insert) the row rests until they're all shown
                    self.row.setEnabled(False)
                    self._row_rested = time.perf_counter()
                self._held.append((sound.id, strip))
            else:
                strip.setVisible(self._lets(sound.id, strip))  # in the row first: a strip shown with no parent
                # flashed as a window of its own at each start and garden switch (user, build 14)
            placed_s += time.perf_counter() - placing
            self.strips[sound.id] = strip
        if made:
            self.strips = {s.id: self.strips[s.id] for s in sounds if s.id in self.strips}
            took = 1000 * (time.perf_counter() - began)
            if took >= 50:  # (Dew, build 16: a switch to Main held 342 ms in here: making, or placing in the row?)
                log.info("sound: %d new strips took %.0f ms (making %.0f, placing %.0f of which %.0f into the row), "
                         "%d still to make, %s", made, took, 1000 * made_s, 1000 * placed_s, 1000 * inserted_s,
                         sum(s.id not in self.strips for s in sounds), "on screen" if self.isVisible() else "hidden")
        return left

    def _show_held(self) -> None:
        """The strips made a turn at a time, shown together: the window lays out and draws once for all of them."""
        held, self._held = self._held, []
        rested = self._row_rested
        self._row_rested = None
        if not held:
            self._row_back()
            return
        began = time.perf_counter()
        host = self.window()
        host.setUpdatesEnabled(False)
        try:
            for sid, strip in held:
                if self.strips.get(sid) is strip:
                    strip.setVisible(self._lets(sid, strip))
            self._row_back()  # laid out once, for all of them
            self._widths()
        finally:
            host.setUpdatesEnabled(True)
        took = 1000 * (time.perf_counter() - began)
        log.log(logging.INFO if took >= 50 else logging.DEBUG, "sound: %d strips shown together in %.0f ms%s",
                len(held), took, "" if rested is None else
                f" (the row rested {1000 * (began - rested):.0f} ms while they were made)")

    def _row_back(self) -> None:
        """The row's layout back from its rest, laid out now (the requests it skipped meanwhile are gone)."""
        if self.row.isEnabled():
            return
        self.row.setEnabled(True)
        self.row.invalidate()
        self.row.activate()

    def _fill_strip(self, strip: Strip, sound, tags: dict[str, str] | None) -> None:
        group = getattr(sound, "group", "Other") or "Other"
        shade = group_colour(group)
        if (group, shade) != (strip.group, getattr(strip, "shade", None)):  # follows its type
            again = getattr(strip, "shade", None) is not None  # (a new strip is dressed for its type already)
            strip.group, strip.shade = group, shade
            if again:
                strip._selected = None
                strip._dress(strip.slim)  # the type's icon (the mute, or the side list's name) in its colour
        strip.show_sound(sound)
        strip.set_tag((tags or {}).get(sound.id, ""))

    def _all_made(self, had: set | None) -> None:
        # (Dew, PC 0.7-3) a sound just added that the type picked hides (a file while Plugins was picked): the type
        # goes back to every type, so the new sound shows rather than seem lost behind "All 12"
        group = getattr(self, "type_shown", "")
        if had is not None and group and any(sid not in had and strip.group != group
                                             for sid, strip in self.strips.items()):
            self._pick_type("")
        self.set_selected(self.selected)
        self._filter()

    def _next_batch(self) -> None:
        """The next few strips; what the whole card shows (counts, types, its title's row) once, with the last."""
        if self._later is None:
            return
        if opening.on() and not self.isVisible():
            self._batch_timer.start(OPENING_LOOK_MS)
            return
        sounds, kinds, tags, had = self._later
        waited = getattr(self, "_turn_asked", None)
        if waited is not None:
            gap = 1000 * (time.perf_counter() - waited)
            if gap >= 100:  # (the window laying out and drawing the strip just placed, between two turns)
                log.info("sound: %.0f ms between two strips' turns (the window laid out and drew meanwhile)", gap)
        self._turn_asked = None
        if self._make_some(sounds, kinds, tags, STRIPS_A_TURN, hold=True):
            # (Dew, build 17 trial: a switch to Main made Build's hidden strips on back-to-back turns, 30-53 ms each,
            # on top of the switch's own drawing) strips nobody sees yet are made a little apart
            self._turn_asked = None if not self.isVisible() else time.perf_counter()
            self._batch_timer.start(0 if self.isVisible() else HIDDEN_TURN_MS)
            return
        self._show_held()
        self._later = None
        self._shape = tuple(s.id for s in sounds)
        self.set_open(self.is_open)
        self._all_made(had)

    def set_selected(self, source_id: str | None) -> None:
        """Ring the strip whose controls are open on the right."""
        self.selected = source_id
        for sid, strip in self.strips.items():
            strip.set_selected(sid == source_id)
        self._dock()

    def _dock(self) -> None:
        """(Petal sound-final) the picked sound file's line in the Sound bar: the flat columns and cells keep no
        line of their own, so the faders line up."""
        strip = self.strips.get(self.selected or "")
        want = strip if strip is not None and strip.on_media is not None and strip.slim else None
        if want is not self._docked:
            if self._docked is not None:
                self._docked.media_home()
            self._docked = want
            if want is not None:
                want.docked = True
                for part, stretch in zip(want.media_parts(), (0, 1, 0)):
                    self.media_box.addWidget(part, stretch)
                    part.show()
            self.media_bar.setVisible(want is not None)
            self._fit_head()  # measured with the line in it, or without

    def _media_strips(self) -> list:
        return [strip for strip in self.strips.values() if strip.on_media is not None]

    def _media_soon(self) -> None:
        """Read the sound files now (on the next turn) and keep their lines moving while shown."""
        self._media_read = 0.0
        if not self._media_timer.isActive():
            self._media_timer.start(MEDIA_TICK_MS)

    def _media_tick(self) -> None:
        strips = self._media_strips()
        if not strips or not self.isVisible() or not self.is_open:
            self._media_timer.stop()  # showEvent and set_open start it again
            return
        now = time.monotonic()
        playing = any(strip.media_playing() for strip in strips)
        if now - self._media_read >= (MEDIA_READ_S if playing else MEDIA_IDLE_S):
            self._media_read = now
            for strip in strips:
                strip.show_media(self.on_media(strip.sound_id, "info", None) if self.on_media else None)
        else:
            for strip in strips:
                if strip.media_playing():
                    strip.tick_media()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if self._later is not None:
            self._batch_timer.start(0)  # Build picked while SprigCast still opens: its strips now
        if self._media_strips():
            self._media_soon()

    def set_levels(self, levels: dict[str, tuple[float, float]]) -> None:
        if not self.is_open:
            return
        for sid, strip in self.strips.items():
            if sid in levels:
                strip.fader.set_db(levels[sid][0])  # the loudest since the last update
