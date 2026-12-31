"""A small holiday effect in the main window's top bar (user 2026-12-27): a few small pieces for the holiday or
season (holiday_pieces.py draws them) drift through the bar behind its buttons. It decorates SprigCast's own window
only: viewers never see it, and it never touches the preview or chat.

Light on purpose (user rule: looks never cost PC speed):
- every piece is drawn once into a small pixmap; a tick only moves them and repaints the few small boxes they
  left and entered, never the whole bar;
- 15 ticks a second (half that on a weak PC, just as fast across the bar), and only while SprigCast is the window in
  front: the timer stops when another window is in front, when SprigCast is minimized or hidden, and while live or
  recording, so the stream gets the PC's power;
- with no graphics driver, where the CPU draws the whole window again for each move, the pieces stay still (a Linux
  PC without a card spent over half a core on them, 0.7 test build 13);
- Settings > Look (Appearance) > Holiday Effects: a switch, then Auto (by the calendar, core/seasons.py) or one
  effect to keep; and the streamer's birthday, which plays a few fireworks spelling Happy Birthday once that day;
- the first time it opens in a new year, fireworks spell Happy New Year (not when the switch is off).
"""
from __future__ import annotations

import datetime as _dt
import math
import os
import random
import weakref

from PySide6.QtCore import QEvent, QObject, QRect, QSettings, Qt, QTimer
from PySide6.QtGui import QPainter, QRegion
from PySide6.QtWidgets import QWidget
from shiboken6 import isValid

from sprigcast.app import holiday_pieces
from sprigcast.app.holiday_pieces import BURST, FLY, LIT, POP, RISE, TURNS, TWINKLE
from sprigcast.core import seasons

KEY = "look/holiday_effect"
ON_KEY = "look/holiday_effects_on"
BIRTHDAY_KEY = "look/birthday"  # "MM-DD", or empty
SHOWN_KEY = "look/birthday_shown"  # the year the birthday fireworks last played
NEW_YEAR_KEY = "look/new_year_seen"  # the last year SprigCast was opened in
AUTO, OFF = "auto", "off"
# The pick in Settings: Auto, then the year in order; the switch beside it turns them all off. The ids are older than
# the names (snow was the whole of winter): a saved pick keeps working.
EFFECTS = {"confetti": "New Year", "snow": "Winter", "hearts": "Valentine's Day", "history": "Black History Month",
           "clovers": "St. Patrick's Day", "petals": "Spring||season", "eggs": "Easter", "summer": "Summer",
           "fireworks": "Independence Day", "leaves": "Fall", "bats": "Halloween", "veterans": "Veterans Day",
           "thanksgiving": "Thanksgiving", "christmas": "Christmas"}
CHOICES = {AUTO: "Auto", **EFFECTS}
# Auto: the season or holiday the calendar names -> its effect
BY_SEASON = {"new-year": "confetti", "winter": "snow", "valentines": "hearts", "black-history": "history",
             "spring": "petals", "easter": "eggs", "summer": "summer", "fall": "leaves", "halloween": "bats",
             "veterans": "veterans", "thanksgiving": "thanksgiving", "christmas": "christmas"}
TICK_MS = 66  # 15 a second: pieces move about a pixel a tick, so it still looks smooth
WEAK_TICK_MS = 133  # half as often on a weak PC: what lies over a piece is painted again with it, the main cost
EDGE = 10  # a piece this far outside the bar is out of sight (half the tallest one)

_shown: weakref.WeakSet = weakref.WeakSet()


_MOTION: list = []  # the computer's reduce-motion setting, read once


def reduce_motion() -> bool:
    """(Petal, build 16) the computer asks apps for less motion: Windows' "Animation effects" off, macOS' Reduce
    Motion, GNOME's animations off. Read once; any failure means no."""
    if _MOTION:
        return _MOTION[0]
    import sys

    less = False
    try:
        if sys.platform == "win32":
            import ctypes

            animate = ctypes.c_int(1)
            if ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(animate), 0):  # SPI_GETCLIENTAREAANIMATION
                less = not animate.value
        else:
            import subprocess

            if sys.platform == "darwin":
                out = subprocess.run(["defaults", "read", "com.apple.universalaccess", "reduceMotion"],
                                     capture_output=True, text=True, timeout=2).stdout.strip()
                less = out == "1"
            else:
                out = subprocess.run(["gsettings", "get", "org.gnome.desktop.interface", "enable-animations"],
                                     capture_output=True, text=True, timeout=2).stdout.strip()
                less = out == "false"
    except Exception:  # noqa: BLE001 (no such setting here)
        less = False
    _MOTION.append(less)
    if less:  # (log rule, user 12-31) why the effects start off
        import logging

        logging.getLogger(__name__).info("look: this computer asks for less motion: holiday effects start off")
    return less


def chosen() -> str:
    """The effect picked in Settings, or "off" when the switch is off. Never set: off on a computer that asks for
    less motion, else on."""
    settings = QSettings()
    kept = settings.value(ON_KEY, None)
    if kept is None and reduce_motion():
        return OFF
    if str(kept).lower() in ("false", "0"):
        return OFF
    value = str(settings.value(KEY, AUTO) or AUTO)
    return value if value in CHOICES else AUTO


def birthday() -> tuple[int, int] | None:
    """(month, day) of the streamer's birthday, or None."""
    try:
        month, day = (int(part) for part in str(QSettings().value(BIRTHDAY_KEY, "") or "").split("-"))
        _dt.date(2000, month, day)  # (a leap year, so 29 February is a real day)
        return month, day
    except ValueError:
        return None


def is_birthday(today: _dt.date | None = None, born: tuple[int, int] | None = None) -> bool:
    today = today or _dt.date.today()
    born = born if born is not None else birthday()
    if not born:
        return False
    if born == (2, 29) and not _is_leap(today.year):
        return (today.month, today.day) == (2, 28)  # (a 29 February birthday gets the 28th in other years)
    return (today.month, today.day) == born


def _is_leap(year: int) -> bool:
    return year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)


def effect_for(choice: str, today: _dt.date | None = None, born: tuple[int, int] | None = None) -> str | None:
    """The effect a choice shows today (None = nothing). Auto shows confetti on the streamer's birthday."""
    if choice == OFF:
        return None
    if choice == AUTO:
        if is_birthday(today, born):
            return "confetti"
        today = today or _dt.date.today()
        season = seasons.for_date(today)
        # Two holidays the cards' calendar doesn't have (Easter week goes before St. Patrick's)
        if season == "spring" and today.month == 3 and 11 <= today.day <= 17:
            return "clovers"
        if today.month == 7 and today.day <= 4:
            return "fireworks"
        return BY_SEASON.get(season)
    return choice if choice in EFFECTS else None


def _cpu_draws() -> bool:
    """No graphics driver: the engine's picture, and the window with it, is drawn by the CPU."""
    from sprigcast.app.lowend import software_drawing
    from sprigcast.render import card

    return bool(software_drawing(card.RENDERER))


def setting_changed() -> None:
    """Settings saved a new pick: every top bar shows it now."""
    for effect in list(_shown):
        if isValid(effect):  # (a closed window's bar is already gone)
            effect.restart()


class _Piece:
    __slots__ = ("frames", "x", "y", "speed", "sway", "phase", "wobble", "spin", "angle", "drift", "move",
                 "box", "seen")

    def __init__(self) -> None:
        self.box = QRect()
        self.seen = 1.0


class HolidayEffect(QWidget):
    """Lies over the top bar, under its buttons and words (lowered), and lets every click through."""

    def __init__(self, bar: QWidget, busy=lambda: False, title: QWidget | None = None) -> None:
        super().__init__(bar)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._bar = bar
        self._busy = busy  # live or recording: the effect rests
        self._title = title  # the name at the bar's left: bare text, so pieces stay off it
        self._timer = QTimer(self)
        self._timer.setInterval(TICK_MS)
        self._timer.timeout.connect(self._tick)
        self._effect: str | None = None
        self._day: _dt.date | None = None  # the day the pieces were made for
        self._pieces: list[_Piece] = []
        self._clock = 0.0
        self._still = False  # the CPU draws everything here: a picture, no movement
        self._watched: QObject | None = None
        self._rng = random.Random()
        bar.installEventFilter(self)
        _shown.add(self)
        self.lower()
        self.setGeometry(bar.rect())
        QTimer.singleShot(0, self, self.restart)

    # What shows --------------------------------------------------------------------

    def restart(self) -> None:
        """Pick today's effect again and make its pieces (a setting, the theme or the date changed)."""
        self._day = _dt.date.today()
        self._effect = effect_for(chosen())
        self._pieces = []
        if self._effect:
            from sprigcast.app import theme

            light = theme.mode_of(theme.chosen_theme()) == "light"
            looks = holiday_pieces.looks(self._effect, light, self.devicePixelRatioF() or 1.0)
            mix = [look for look in looks for _ in range(look.count)]
            self._rng.shuffle(mix)  # (every look shows, in a new order along the bar)
            width, left = max(1, self.width()), self._left()
            for i, look in enumerate(mix):
                piece = _Piece()
                piece.move, piece.frames = look.move, look.frames
                piece.x = (i + self._rng.random() * .8) / len(mix) * (width - left) + left
                piece.y = self._rng.uniform(-10, self.height())
                piece.speed = self._rng.uniform(14, 26)  # px a second
                piece.sway = self._rng.uniform(2, 6)
                piece.phase = self._rng.uniform(0, 2 * math.pi)
                piece.wobble = self._rng.uniform(.4, 1.0)  # sways a second
                piece.spin = self._rng.choice((-1, 1)) * self._rng.uniform(.3, .8) if len(piece.frames) == TURNS else 0
                piece.angle = self._rng.uniform(0, TURNS)
                piece.drift = 0.0
                if look.move == RISE:
                    piece.speed *= -.8
                elif look.move == FLY:
                    piece.drift = self._rng.choice((-1, 1)) * self._rng.uniform(30, 50)
                    piece.speed = 0
                    piece.y = self._rng.uniform(.25, .7) * self.height()
                elif look.move in (TWINKLE, POP):  # in place, all of it inside the bar
                    piece.speed = piece.sway = 0
                    self._settle(piece)
                    piece.angle = self._rng.uniform(0, BURST)
                self._pieces.append(piece)
        self._clock = 0.0
        self.update()
        self._run()

    def _run(self) -> None:
        """Move only while there is something to show and SprigCast is the window in front, not live or recording."""
        if self._day is not None and self._day != _dt.date.today():
            self.restart()  # (left open overnight: today's effect; restart comes back here)
            return
        window = self.window()
        if window is not self._watched and window is not None:
            if self._watched is not None:
                try:
                    self._watched.removeEventFilter(self)
                except RuntimeError:  # (that window is gone: SprigCast is closing)
                    pass
            window.installEventFilter(self)
            self._watched = window
        wanted = bool(self._pieces) and self.isVisible() and window is not None and window.isActiveWindow() \
            and not window.isMinimized() and not self._busy()
        if window is not None and window.isVisible() and window.isActiveWindow() and not window.isMinimized() \
                and not self._busy():
            self._maybe_new_year(window)
            self._maybe_birthday(window)
        if not self._still and _cpu_draws():
            self._still = True
            self.update()
        wanted = wanted and not self._still
        if wanted and not self._timer.isActive():
            from sprigcast.core import engine_level

            self._timer.setInterval(WEAK_TICK_MS if engine_level.light() else TICK_MS)
            self._timer.start()
        elif not wanted and self._timer.isActive():
            self._timer.stop()

    def _maybe_new_year(self, window: QWidget) -> None:
        """The first time SprigCast is in front in a new year, and only then (user 2026-12-30): fireworks that spell
        Happy New Year. In January, so somebody who first gets SprigCast in May isn't wished one."""
        if os.environ.get("SPRIGCAST_NO_FIREWORKS") or getattr(self, "_fireworks", None) is not None:
            return
        settings, today = QSettings(), _dt.date.today()
        if str(settings.value(NEW_YEAR_KEY, "")) == str(today.year):
            return
        settings.setValue(NEW_YEAR_KEY, str(today.year))
        if today.month == 1 and chosen() != OFF:
            self._play(window, "Happy New Year!")

    def _maybe_birthday(self, window: QWidget) -> None:
        """Once on the streamer's birthday, the first time SprigCast is in front and not live or recording:
        a few fireworks that spell Happy Birthday over the window (about six seconds)."""
        if getattr(self, "_fireworks", None) is not None or not is_birthday():
            return
        settings = QSettings()
        year = str(_dt.date.today().year)
        if str(settings.value(SHOWN_KEY, "")) == year:
            return
        settings.setValue(SHOWN_KEY, year)
        self._play(window, "Happy Birthday!")

    def _play(self, window: QWidget, words: str) -> None:
        from sprigcast.app.birthday_fireworks import BirthdayFireworks

        self._fireworks = BirthdayFireworks(window, words=words)
        self._fireworks.destroyed.connect(lambda *_: setattr(self, "_fireworks", None))
        self._fireworks.start()

    def refresh(self) -> None:
        """Live or recording started or stopped."""
        show = getattr(self, "_fireworks", None)
        if show is not None and isValid(show) and self._busy():
            show.close()  # (went live in the middle of the birthday surprise)
        self._run()

    def eventFilter(self, watched, event) -> bool:
        try:
            kind = event.type()
        except RuntimeError:  # (closing)
            return False
        if watched is self._bar and kind == QEvent.Type.Resize:
            old = self.width()
            self.setGeometry(self._bar.rect())
            self.lower()
            if old > 0 and self._pieces and old != self.width():
                for piece in self._pieces:
                    piece.x = piece.x * self.width() / old
                    if self._still and piece.x < self._left():
                        piece.x = self._somewhere()
                    if self._still:
                        piece.box = self._place(piece)
        elif kind in (QEvent.Type.ActivationChange, QEvent.Type.WindowStateChange, QEvent.Type.Show,
                      QEvent.Type.Hide, QEvent.Type.ParentChange):
            self._run()
        return False

    # Moving ------------------------------------------------------------------------

    def _place(self, piece: _Piece) -> QRect:
        frame = piece.frames[self._frame_of(piece)]
        ratio = frame.devicePixelRatio() or 1.0
        w, h = frame.width() / ratio, frame.height() / ratio
        x = piece.x + piece.sway * math.sin(2 * math.pi * piece.wobble * self._clock + piece.phase)
        return QRect(int(x - w / 2), int(piece.y - h / 2), math.ceil(w) + 1, math.ceil(h) + 1)

    def _seen(self, piece: _Piece) -> float:
        """How clear a piece is now, 0 to 1 (0 = nothing to paint: a sparkle between glints, a burst gone out)."""
        if self._still:
            return 1.0
        if piece.move == TWINKLE:
            return max(0.0, math.sin(2 * math.pi * .5 * self._clock + piece.phase)) ** 2
        return 0.0 if piece.move == POP and int(piece.angle) % BURST >= LIT else 1.0

    def _left(self) -> int:
        """Where the pieces' part of the bar starts: right of the name, with room for half a piece and its sway."""
        title = self._title
        if title is None or not isValid(title) or not title.isVisible():
            return 0
        return min(title.mapTo(self._bar, title.rect().topRight()).x() + 20, self.width() // 2)

    def _somewhere(self) -> float:
        return self._rng.uniform(self._left(), max(1, self.width()))

    def _settle(self, piece: _Piece) -> None:
        """A spot for a piece that stays in place: all of it inside the bar, and not behind a button if there's room."""
        ratio = piece.frames[0].devicePixelRatio() or 1.0
        half = piece.frames[0].height() / ratio / 2 + 1
        covered = [w.geometry() for w in self._bar.children()
                   if isinstance(w, QWidget) and w is not self and w.isVisible()
                   and (type(w) is not QWidget or w.children())]  # (a bare one is only space between the buttons)
        for _ in range(12):
            piece.x = self._somewhere()
            piece.y = self._rng.uniform(half, max(half, self.height() - half))
            spot = self._place(piece)  # (the box it is painted in)
            if not any(spot.intersects(rect) for rect in covered):
                return

    def _frame_of(self, piece: _Piece) -> int:
        if piece.move == POP:
            return BURST // 3 if self._still else int(piece.angle) % BURST
        if len(piece.frames) == TURNS:
            return int(piece.angle) % TURNS
        if len(piece.frames) > 1:  # wing beats, 8 a second
            return int(self._clock * 8 + piece.phase) % len(piece.frames)
        return 0

    def _tick(self) -> None:
        if _cpu_draws():  # (what draws is known from the engine's first picture on)
            self._run()
            return
        step = self._timer.interval() / 1000
        self._clock += step
        width, height = self.width(), self.height()
        dirty = QRegion()
        left = self._left()
        for piece in self._pieces:
            before = piece.box
            if piece.move in (TWINKLE, POP) and piece.x < left:  # (the bar was laid out after the pieces were made)
                self._settle(piece)
            if piece.move == POP:
                piece.angle += step * 8
                if piece.angle >= BURST:  # gone out: the next one somewhere else
                    piece.angle -= BURST
                    self._settle(piece)
            elif piece.move != TWINKLE:
                piece.y += piece.speed * step
                piece.x += piece.drift * step
                piece.angle += piece.spin * TURNS * step
                if piece.y > height + EDGE:
                    piece.y = -EDGE
                    piece.x = self._somewhere()
                elif piece.y < -EDGE:
                    piece.y = height + EDGE
                    piece.x = self._somewhere()
                if piece.x > width + 12:
                    piece.x = -12
                    if left:  # (it would come in over the name: back the way it came)
                        piece.x, piece.drift = width + 12, -piece.drift
                elif piece.x < (left or -12):
                    if piece.drift and left:  # turns round at the name
                        piece.x, piece.drift = left, abs(piece.drift)
                    else:
                        piece.x = self._somewhere() if left else width + 12
            piece.box = self._place(piece)
            seen = self._seen(piece)
            if piece.move == TWINKLE and piece.seen and not seen:  # gone dark: it glints somewhere else next
                dirty += before
                self._settle(piece)
                piece.box = self._place(piece)
            if (seen or piece.seen) and (before != piece.box or piece.move == TWINKLE
                                         or len(piece.frames) not in (1, TURNS)):
                dirty += before
                dirty += piece.box
            piece.seen = seen
        if not dirty.isEmpty():
            self.update(dirty)

    def paintEvent(self, event) -> None:
        if not self._pieces:
            return
        p = QPainter(self)
        area = event.rect()
        for piece in self._pieces:
            if not piece.box.isValid():
                piece.box = self._place(piece)
            if not piece.box.intersects(area):
                continue
            if piece.move == TWINKLE:
                p.setOpacity(self._seen(piece))
            p.drawPixmap(piece.box.topLeft(), piece.frames[self._frame_of(piece)])
            if piece.move == TWINKLE:
                p.setOpacity(1.0)
        p.end()
