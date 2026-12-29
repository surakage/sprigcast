"""Tools > Sound > Loudness (P3, creator list 2026-12-09): how loud the stream sounds in LUFS, against a target
("Podcast -16" or "YouTube -14"), with a plain note on what to turn up or down.

LoudnessPanel is the meter; the Sound window has it as a page, and Keep Open puts it in a small window of its own that
stays beside the app while you talk.

Light: the meter listens to the mixer's stream track only while it's showing (LoudnessMeter.attach on show,
detach on hide), and the numbers are read once a second. Nothing runs while it's closed.
"""

from __future__ import annotations

import math

from PySide6.QtCore import QRectF, QSettings, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from sprigcast.app import pop_look, theme
from sprigcast.app.card import CardDialog, field_label
from sprigcast.audio.loudness import TARGET_NAMES, TARGETS, LoudnessMeter, target_note
from sprigcast.core.lang import tr, tt

TARGET_KEY = "audio/loudness_target"
READ_MS = 1000
LOW, HIGH = -36.0, -6.0  # the bar's range in LUFS
LEVEL_COLOURS = {"good": theme.ACCENT, "warning": theme.WARN, "idle": None}  # (each theme's own green and amber)


def target() -> str:
    value = str(QSettings().value(TARGET_KEY, "youtube") or "youtube")
    return value if value in TARGETS else "youtube"


def _shown(reading: float) -> str:
    return f"{reading:.1f}" if math.isfinite(reading) else "–"


class LoudnessBar(QWidget):
    """A flat bar from -36 to -6 LUFS: the target's band (±1 LU) in green, the short-term reading as a white tick,
    the integrated reading as a small dot under it."""

    def __init__(self):
        super().__init__()
        self.setFixedHeight(30)
        self.setMinimumWidth(280)
        self.goal = TARGETS["youtube"]
        self.short = self.whole = float("-inf")

    def show_readings(self, goal: float, short: float, whole: float) -> None:
        if (goal, short, whole) != (self.goal, self.short, self.whole):
            self.goal, self.short, self.whole = goal, short, whole
            self.update()

    def _x(self, lufs: float, width: float) -> float:
        lufs = min(HIGH, max(LOW, lufs))
        return 8 + (lufs - LOW) / (HIGH - LOW) * (width - 16)

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w = float(self.width())
        track = QRectF(8, 8, w - 16, 10)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(theme.RAISED))
        p.drawRoundedRect(track, 5, 5)
        band = QRectF(self._x(self.goal - 1, w), 8, self._x(self.goal + 1, w) - self._x(self.goal - 1, w), 10)
        p.setBrush(QColor(LEVEL_COLOURS["good"]))
        p.drawRoundedRect(band, 4, 4)
        if math.isfinite(self.short):
            x = self._x(self.short, w)
            pen = QPen(QColor(theme.TEXT_BRIGHT), 3)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(pen)
            p.drawLine(int(x), 4, int(x), 22)
        if math.isfinite(self.whole):
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(theme.LABEL))
            p.drawEllipse(QRectF(self._x(self.whole, w) - 3, 23, 6, 6))
        p.end()


class LoudnessPanel(QWidget):
    """The big short-term number, momentary and since-reset beside it, the bar, the target pick and the note."""

    def __init__(self, mixer, parent: QWidget | None = None, meter: LoudnessMeter | None = None, flat: bool = False):
        """flat: (0.8 flat, Petal pc-08 set 16, the Sound window's page) lined rows edge to edge, the reading on the
        well shade, the note and the buttons on one foot line."""
        super().__init__(parent)
        self.mixer = mixer
        self.meter = meter or LoudnessMeter()
        from sprigcast.app.segmented import Segmented

        box = self.body = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(0 if flat else 14)
        parts = []  # (flat) each part's layout, put on a lined row of its own below
        self.target = Segmented([(key, tr(f"{TARGET_NAMES[key]} {TARGETS[key]:g}")) for key in ("podcast", "youtube")],
                                target())
        self._key = target()
        self.target.picked.connect(self._target_picked)
        row = QHBoxLayout()
        row.setSpacing(12)
        row.addWidget(field_label("Target"))
        row.addWidget(self.target)
        row.addStretch(1)
        parts.append(row)

        numbers = QHBoxLayout()
        numbers.setSpacing(18)
        big = QVBoxLayout()
        big.setSpacing(0)
        self.short_label = QLabel("–")
        self.short_label.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-size: 40px; font-weight: 900;"
                                       " background: transparent;")
        big.addWidget(self.short_label)
        big.addWidget(pop_look.text(tt("LUFS, last 3 seconds"), pop_look.NOTE, wrap=False))
        numbers.addLayout(big)
        numbers.addStretch(1)
        side = QVBoxLayout()
        side.setSpacing(4)
        self.momentary_label = pop_look.text("", pop_look.NAME, wrap=False)
        self.whole_label = pop_look.text("", pop_look.NAME, wrap=False)
        side.addWidget(self.momentary_label)
        side.addWidget(self.whole_label)
        numbers.addLayout(side)
        parts.append(numbers)
        self.bar = LoudnessBar()
        parts.append(self.bar)
        self.note = pop_look.text("")
        if not flat:
            parts.append(self.note)
        self.buttons = QHBoxLayout()
        self.buttons.setSpacing(10)
        self.reset_button = QPushButton(tt("Start Over"))
        self.reset_button.setStyleSheet(theme.SMALL_PILL_STYLE + theme.RESET_COLORS)
        self.reset_button.setToolTip(tr("Clear the reading since the meter opened, and measure from now"))
        self.reset_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.reset_button.setAutoDefault(False)
        self.reset_button.clicked.connect(self._reset)
        if flat:  # the note on the left of the foot line, the buttons on its right (Keep Open is put after)
            self.buttons.addWidget(self.note, 1)
            self.buttons.addWidget(self.reset_button)
        else:
            self.buttons.addWidget(self.reset_button)
            self.buttons.addStretch(1)
        parts.append(self.buttons)
        for at, part in enumerate(parts):
            if not flat:
                box.addLayout(part) if not isinstance(part, QWidget) else box.addWidget(part)
                continue
            row = QFrame()
            row.setObjectName("loudRow")
            well = part is numbers  # the reading on the well shade
            row.setStyleSheet(f"QFrame#loudRow {{ background: {theme.BG if well else 'transparent'}; border: none;"
                              f" border-bottom: 1px solid {theme.PANE_LINE};"
                              + (f" border-top: 1px solid {theme.PANE_LINE};" if at == 0 else "") + " }")
            line = QVBoxLayout(row)
            line.setContentsMargins(14, 14 if well else 10, 14, 14 if well else 10)
            if isinstance(part, QWidget):
                line.addWidget(part)
            else:
                line.addLayout(part)
            box.addWidget(row)
        self._timer = QTimer(self, interval=READ_MS)
        self._timer.timeout.connect(self.read)
        self.read()

    def _target_picked(self, key) -> None:
        self._key = key if key in TARGETS else "youtube"
        QSettings().setValue(TARGET_KEY, self._key)
        self.read()

    def _reset(self) -> None:
        self.meter.reset()
        self.read()

    def read(self) -> None:
        """Once a second while open: the three readings, the bar and the note."""
        key = self._key
        short, now, whole = self.meter.short_term(), self.meter.momentary(), self.meter.integrated()
        self.short_label.setText(_shown(short))
        self.momentary_label.setText(tt("Now: {value}", value=_shown(now)))
        self.whole_label.setText(tt("Since opened: {value}", value=_shown(whole)))
        self.bar.show_readings(TARGETS[key], short, whole)
        level, words = target_note(whole if math.isfinite(whole) else short, key)
        colour = LEVEL_COLOURS.get(level) or theme.LABEL
        self.note.setText(tt(words) if level == "good" else tr(words))
        self.note.setStyleSheet(pop_look.BODY.replace(f"color: {theme.TEXT_BRIGHT}", f"color: {colour}"))

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if self.mixer is not None:
            self.meter.attach(self.mixer)  # listens only while open
        self._timer.start()

    def hideEvent(self, event) -> None:  # noqa: N802
        self._timer.stop()
        self.meter.detach()
        super().hideEvent(event)


class LoudnessWindow(CardDialog):
    """The meter in a small window of its own, left open beside the app while you talk (not modal)."""

    def __init__(self, mixer, parent: QWidget | None = None, meter: LoudnessMeter | None = None):
        super().__init__(tt("Loudness"), parent, width=440)
        self.add_close()
        self.panel = LoudnessPanel(mixer, meter=meter)
        done = pop_look.button("Done", pop_look.GO_PILL)
        done.clicked.connect(self.accept)
        self.panel.buttons.addWidget(done)
        self.body.addWidget(self.panel)


def keep_open(window) -> LoudnessWindow:
    """Sound > Loudness > Keep Open: one little window, over the app."""
    card = getattr(window, "_loudness_window", None)
    if card is None:
        engine = getattr(window, "engine", None)
        card = window._loudness_window = LoudnessWindow(getattr(engine, "mixer", None), window)
    if not card.isVisible():
        from sprigcast.app.modal import over_popup

        over_popup(card)  # (from Settings: it takes clicks while Settings is open)
    card.show()
    card.raise_()
    card.activateWindow()
    return card
