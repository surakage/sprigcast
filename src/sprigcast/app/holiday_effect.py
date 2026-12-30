"""A small holiday effect in the main window's top bar (user 2026-12-27): a few flakes, hearts, eggs, petals,
leaves, bats or confetti drift through the bar behind its buttons. It decorates SprigCast's own window only:
viewers never see it, and it never touches the preview or chat.

Light on purpose (user rule: looks never cost PC speed):
- every piece is drawn once into a small pixmap; a tick only moves them and repaints the few small boxes they
  left and entered, never the whole bar;
- 15 ticks a second (half that on a weak PC, just as fast across the bar), and only while SprigCast is the window in front: the timer stops when another window is in
  front, when SprigCast is minimized or hidden, and while live or recording, so the stream gets the PC's power;
- Settings > Look (Appearance) > Holiday Effects: a switch, then Auto (by the calendar, core/seasons.py) or one
  effect to keep; and the streamer's birthday, which plays a few fireworks spelling Happy Birthday once that day.
"""
from __future__ import annotations

import datetime as _dt
import math
import random
import weakref

from PySide6.QtCore import QEvent, QObject, QPointF, QRect, QRectF, QSettings, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPixmap, QRegion, QTransform
from PySide6.QtWidgets import QWidget
from shiboken6 import isValid

from sprigcast.core import seasons

KEY = "look/holiday_effect"
ON_KEY = "look/holiday_effects_on"
BIRTHDAY_KEY = "look/birthday"  # "MM-DD", or empty
SHOWN_KEY = "look/birthday_shown"  # the year the birthday fireworks last played
AUTO, OFF = "auto", "off"
# The pick in Settings, in its order (Auto first, then each effect); the switch beside it turns them all off
EFFECTS = {"snow": "Snow", "hearts": "Hearts", "eggs": "Eggs", "petals": "Petals", "leaves": "Fall Leaves",
           "bats": "Bats", "confetti": "Confetti"}
CHOICES = {AUTO: "Auto", **EFFECTS}
# Auto: the season or holiday the calendar names -> its effect (none for the rest)
BY_SEASON = {"christmas": "snow", "winter": "snow", "new-year": "confetti", "valentines": "hearts",
             "spring": "petals", "easter": "eggs", "fall": "leaves", "thanksgiving": "leaves", "halloween": "bats"}
TICK_MS = 66  # 15 a second: pieces move about a pixel a tick, so it still looks smooth
WEAK_TICK_MS = 133  # half as often on a weak PC: what lies over a piece is painted again with it, the main cost
HOW_MANY = {"snow": 22, "hearts": 12, "eggs": 9, "petals": 16, "leaves": 12, "bats": 6, "confetti": 22}
TURNS = 12  # each turning piece is drawn at this many angles once

_shown: weakref.WeakSet = weakref.WeakSet()


def chosen() -> str:
    """The effect picked in Settings, or "off" when the switch is off."""
    settings = QSettings()
    if str(settings.value(ON_KEY, "true")).lower() in ("false", "0"):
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
        return BY_SEASON.get(seasons.for_date(today or _dt.date.today()))
    return choice if choice in EFFECTS else None


def setting_changed() -> None:
    """Settings saved a new pick: every top bar shows it now."""
    for effect in list(_shown):
        if isValid(effect):  # (a closed window's bar is already gone)
            effect.restart()


# Pieces ------------------------------------------------------------------------------

def _heart(s: float) -> QPainterPath:
    path = QPainterPath()
    for i in range(61):
        t = i / 60 * 2 * math.pi
        x = 16 * math.sin(t) ** 3
        y = 13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t)
        point = QPointF(s / 2 + x * s / 36, s / 2 - y * s / 36)
        path.moveTo(point) if i == 0 else path.lineTo(point)
    return path


def _egg(w: float, h: float) -> QPainterPath:
    path = QPainterPath()
    for i in range(49):
        t = i / 48 * 2 * math.pi
        x, y = math.sin(t), -math.cos(t)
        k = 1 - 0.18 * y  # narrower at the top
        point = QPointF(w / 2 + x * k * w * 0.44, h / 2 + y * h * 0.47)
        path.moveTo(point) if i == 0 else path.lineTo(point)
    return path


def _leaf(s: float) -> QPainterPath:
    path, c = QPainterPath(), s / 2
    lobes = ((-90, 1.0), (-40, .78), (-10, .55), (20, .82), (60, .42), (90, .25), (120, .42), (160, .82), (190, .55),
             (220, .78))
    first = True
    for angle, r in lobes:
        for a, rr in ((angle, r * .46), (angle + 15, r * .22)):
            point = QPointF(c + rr * s * math.cos(math.radians(a)), c + rr * s * math.sin(math.radians(a)))
            path.moveTo(point) if first else path.lineTo(point)
            first = False
    path.closeSubpath()
    return path


def _bat(w: float, h: float, flap: float) -> QPainterPath:
    """flap 1 = wings up, 0 = wings level."""
    tips = [(.50, .30), (.56, .12), (.58, .30), (.70, .18), (.86, .08), (1.0, .22), (.93, .42), (.86, .62), (.78, .50),
            (.70, .70), (.60, .58), (.50, .85), (.40, .58), (.30, .70), (.22, .50), (.14, .62), (.07, .42), (0.0, .22),
            (.14, .08), (.30, .18), (.42, .30), (.44, .12)]
    path = QPainterPath()
    for i, (x, y) in enumerate(tips):
        if abs(x - .5) > .1:  # the wings fold toward the body's line
            y = .45 + (y - .45) * (0.35 + 0.65 * flap)
        point = QPointF(x * w, y * h)
        path.moveTo(point) if i == 0 else path.lineTo(point)
    path.closeSubpath()
    return path


def _star(s: float) -> QPainterPath:
    path, c = QPainterPath(), s / 2
    for k in range(8):
        a = k * math.pi / 4 - math.pi / 2
        r = s * .48 if k % 2 == 0 else s * .12
        point = QPointF(c + r * math.cos(a), c + r * math.sin(a))
        path.moveTo(point) if k == 0 else path.lineTo(point)
    path.closeSubpath()
    return path


def _pixmap(w: float, h: float, ratio: float, draw) -> QPixmap:
    pix = QPixmap(max(1, math.ceil(w * ratio)), max(1, math.ceil(h * ratio)))
    pix.setDevicePixelRatio(ratio)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    draw(p)
    p.end()
    return pix


def _turned(pix: QPixmap) -> list[QPixmap]:
    return [pix.transformed(QTransform().rotate(360 * i / TURNS), Qt.TransformationMode.SmoothTransformation)
            for i in range(TURNS)]


def pieces(effect: str, light: bool, ratio: float, rng: random.Random) -> list[list[QPixmap]]:
    """The looks one effect picks from; each look is a list of pictures (its angles or wing beats)."""
    def fill(color: str, alpha: int = 255) -> QColor:
        c = QColor(color)
        c.setAlpha(alpha)
        return c

    looks: list[list[QPixmap]] = []
    if effect == "snow":
        for size in (4.0, 5.0, 6.0, 6.5):
            def dot(p, s=size):
                p.setBrush(fill("#a7bfd3") if light else fill("#ffffff", 210))
                p.drawEllipse(QRectF(s * .2, s * .2, s * .6, s * .6))
            looks.append([_pixmap(size, size, ratio, dot)])
    elif effect == "hearts":
        for size, color in ((7, "#ff5c8a"), (8, "#ff8fb1"), (9, "#e8395f")):
            def heart(p, s=size, c=color):
                p.setBrush(fill(c, 225))
                p.drawPath(_heart(s))
            looks.append([_pixmap(size, size, ratio, heart)])
    elif effect == "eggs":
        for body, band in (("#b78cff", "#ffe28a"), ("#7fd4b8", "#ffffff"), ("#ffb3cf", "#8fd0ff"), ("#ffd866", "#ff8fb1")):
            def egg(p, b=body, n=band):
                w, h = 7.0, 9.0
                shape = _egg(w, h)
                p.setBrush(fill(b))
                p.drawPath(shape)
                p.setClipPath(shape)
                p.setBrush(fill(n))
                p.drawRect(QRectF(0, h * .48, w, h * .14))
            looks.append(_turned(_pixmap(7, 9, ratio, egg)))
    elif effect == "petals":
        for color in ("#ff9ec7", "#ffc2dc", "#f2a7c8" if light else "#ffffff"):
            def petal(p, c=color):
                p.setBrush(fill(c, 230))
                p.drawEllipse(QRectF(0, 1.2, 4.2, 4.8))
                p.drawPolygon([QPointF(.8, 2.2), QPointF(2.1, 0), QPointF(3.4, 2.2)])
            looks.append(_turned(_pixmap(4.2, 6, ratio, petal)))
    elif effect == "leaves":
        for color in ("#e2702a", "#ffb347", "#c9471f", "#d99a2b"):
            def leaf(p, c=color):
                p.setBrush(fill(c))
                p.drawPath(_leaf(8))
            looks.append(_turned(_pixmap(8, 8, ratio, leaf)))
    elif effect == "bats":
        color = "#5b3d8f" if light else "#9b7be0"
        for size in (12.0, 14.0):
            frames = []
            for flap in (1.0, .6, .2, .6):
                def bat(p, s=size, f=flap):
                    p.setBrush(fill(color))
                    p.drawPath(_bat(s, s * .55, f))
                frames.append(_pixmap(size, size * .55, ratio, bat))
            looks.append(frames)
    elif effect == "confetti":
        for color in ("#f2d16b", "#5fd3b0", "#ff7aa2", "#8fb8ff", "#c9a73a" if light else "#ffffff"):
            def bit(p, c=color):
                p.setBrush(fill(c))
                p.drawRoundedRect(QRectF(0, 0, 2.4, 5.5), 1, 1)
            looks.append(_turned(_pixmap(2.4, 5.5, ratio, bit)))
        def star(p):
            p.setBrush(fill("#f2d16b"))
            p.drawPath(_star(7))
        looks.append([_pixmap(7, 7, ratio, star)])  # a star that twinkles in place
    return looks


class _Piece:
    __slots__ = ("frames", "x", "y", "speed", "sway", "phase", "wobble", "spin", "angle", "drift", "twinkle", "box")

    def __init__(self) -> None:
        self.box = QRect()


class HolidayEffect(QWidget):
    """Lies over the top bar, under its buttons and words (lowered), and lets every click through."""

    def __init__(self, bar: QWidget, busy=lambda: False) -> None:
        super().__init__(bar)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._bar = bar
        self._busy = busy  # live or recording: the effect rests
        self._timer = QTimer(self)
        self._timer.setInterval(TICK_MS)
        self._timer.timeout.connect(self._tick)
        self._effect: str | None = None
        self._day: _dt.date | None = None  # the day the pieces were made for
        self._pieces: list[_Piece] = []
        self._clock = 0.0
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
            looks = pieces(self._effect, light, self.devicePixelRatioF() or 1.0, self._rng)
            if self._effect == "confetti":
                stars, looks = looks[-1:], looks[:-1]
            else:
                stars = []
            width = max(1, self.width())
            count = HOW_MANY[self._effect]
            for i in range(count):
                piece = _Piece()
                piece.twinkle = bool(stars) and i % 5 == 4
                piece.frames = stars[0] if piece.twinkle else self._rng.choice(looks)
                piece.x = (i + self._rng.random() * .8) / count * width
                piece.y = self._rng.uniform(-10, self.height())
                piece.speed = self._rng.uniform(14, 26)  # px a second
                piece.sway = self._rng.uniform(2, 6)
                piece.phase = self._rng.uniform(0, 2 * math.pi)
                piece.wobble = self._rng.uniform(.4, 1.0)  # sways a second
                piece.spin = self._rng.choice((-1, 1)) * self._rng.uniform(.3, .8) if len(piece.frames) == TURNS else 0
                piece.angle = self._rng.uniform(0, TURNS)
                piece.drift = 0.0
                if self._effect == "hearts":
                    piece.speed = -piece.speed * .8  # hearts float up
                elif self._effect == "bats":
                    piece.drift = self._rng.choice((-1, 1)) * self._rng.uniform(30, 50)  # bats fly across
                    piece.speed = 0
                    piece.y = self._rng.uniform(.25, .7) * self.height()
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
            self._maybe_birthday(window)
        if wanted and not self._timer.isActive():
            from sprigcast.core import engine_level

            self._timer.setInterval(WEAK_TICK_MS if engine_level.light() else TICK_MS)
            self._timer.start()
        elif not wanted and self._timer.isActive():
            self._timer.stop()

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
        from sprigcast.app.birthday_fireworks import BirthdayFireworks

        self._fireworks = BirthdayFireworks(window)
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

    def _frame_of(self, piece: _Piece) -> int:
        if len(piece.frames) == TURNS:
            return int(piece.angle) % TURNS
        if len(piece.frames) > 1:  # a bat's wing beats, 8 a second
            return int(self._clock * 8 + piece.phase) % len(piece.frames)
        return 0

    def _tick(self) -> None:
        step = self._timer.interval() / 1000
        self._clock += step
        width, height = self.width(), self.height()
        dirty = QRegion()
        for piece in self._pieces:
            before = piece.box
            if not piece.twinkle:
                piece.y += piece.speed * step
                piece.x += piece.drift * step
                piece.angle += piece.spin * TURNS * step
                if piece.y > height + 8:
                    piece.y = -8
                    piece.x = self._rng.uniform(0, width)
                elif piece.y < -8:
                    piece.y = height + 8
                    piece.x = self._rng.uniform(0, width)
                if piece.x > width + 12:
                    piece.x = -12
                elif piece.x < -12:
                    piece.x = width + 12
            piece.box = self._place(piece)
            if before != piece.box or piece.twinkle or len(piece.frames) not in (1, TURNS):
                dirty += before
                dirty += piece.box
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
            if piece.twinkle:
                p.setOpacity(max(0.0, math.sin(2 * math.pi * .5 * self._clock + piece.phase)) ** 2)
            p.drawPixmap(piece.box.topLeft(), piece.frames[self._frame_of(piece)])
            if piece.twinkle:
                p.setOpacity(1.0)
        p.end()
