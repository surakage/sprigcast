"""Fireworks over SprigCast's window: on the streamer's birthday (user 2026-12-27) and the first time SprigCast opens
in a new year (user 2026-12-30). The window dims like a night sky, a few fireworks go up, and their sparks gather into
the words Happy Birthday or Happy New Year, hold a moment, then fall and fade. About six seconds, then the overlay
deletes itself. A click or Esc ends it sooner (clicks go through to what's under it), and it never shows on stream.

Light: only while it plays (once a year each), 25 ticks a second, and each tick repaints just the box the sparks are in.
It doesn't start while live or recording (holiday_effect checks before it makes one).
"""
from __future__ import annotations

import math
import random

from PySide6.QtCore import QEvent, QPointF, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import QApplication, QWidget

from sprigcast.core.lang import tr

TICK_MS = 40
RISE_S, GATHER_S, HOLD_S, FALL_S = 0.9, 1.3, 2.4, 1.2
LENGTH_S = RISE_S + GATHER_S + HOLD_S + FALL_S
COLORS = ("#f2d16b", "#ff7aa2", "#5fd3b0", "#8fb8ff", "#ffffff", "#ffb347")
MOST_SPARKS = 2000
NIGHT, NIGHT_LIGHT = 175, 90  # how dark the window gets behind the sparks (Dark and Light themes), out of 255
HALO = 0.95  # the dark ring's radius, in spark sizes


def _ease(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 1 - (1 - t) ** 3


def word_points(text: str, width: int, height: int, step: int, family: str = "") -> list[tuple[float, float]]:
    """Points inside the words, drawn as big as fits about 70% of the width, centred a little above the middle."""
    font = QFont(family) if family else QFont()
    font.setWeight(QFont.Weight.Black)
    font.setPixelSize(100)
    font.setLetterSpacing(QFont.SpacingType.PercentageSpacing, 106)  # (so dots of two letters don't run together)
    path = QPainterPath()
    path.addText(0, 0, font, text)
    box = path.boundingRect()
    if box.width() <= 0:
        return []
    scale = min(width * 0.7 / box.width(), height * 0.26 / box.height())
    image = QImage(max(1, width), max(1, height), QImage.Format.Format_Grayscale8)
    image.fill(0)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.translate(width / 2 - box.center().x() * scale, height * 0.42 - box.center().y() * scale)
    p.scale(scale, scale)
    p.fillPath(path, QColor(255, 255, 255))
    p.end()
    points = []
    for y in range(0, height, step):
        for x in range(0, width, step):
            if image.pixelColor(x, y).value() > 128:
                points.append((float(x), float(y)))
    return points


class _Spark:
    __slots__ = ("x0", "y0", "x1", "y1", "color", "size", "delay", "fall", "phase", "free", "dot")


class BirthdayFireworks(QWidget):
    def __init__(self, window: QWidget, seed: int | None = None, words: str = "Happy Birthday!") -> None:
        super().__init__(window)
        self._words = words
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._rng = random.Random(seed)
        self._clock = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(TICK_MS)
        self._timer.timeout.connect(self._tick)
        self._sparks: list[_Spark] = []
        self._rockets: list[tuple[float, float, str]] = []  # (x, burst y, colour)
        self._box = QRect()
        self._dark = 0
        from sprigcast.app import theme

        self._deepest = NIGHT_LIGHT if theme.mode_of(theme.chosen_theme()) == "light" else NIGHT
        self._dots: dict[tuple[str, float], QPixmap] = {}

    def start(self) -> None:
        window = self.parentWidget()
        self.setGeometry(window.rect())
        self.raise_()
        self._make()
        self.show()
        QApplication.instance().installEventFilter(self)
        self._timer.start()

    def eventFilter(self, _watched, event) -> bool:
        """A click or Esc ends it; both still reach what they were meant for."""
        kind = event.type()
        if kind == QEvent.Type.MouseButtonPress or (kind == QEvent.Type.KeyPress and event.key() == Qt.Key.Key_Escape):
            self.close()
        return False

    def closeEvent(self, event) -> None:
        self._timer.stop()
        QApplication.instance().removeEventFilter(self)
        super().closeEvent(event)

    def _make(self) -> None:
        w, h = self.width(), self.height()
        step = max(4, int(min(w, h) / 180))
        family = self.font().family()
        points = word_points(tr(self._words), w, h, step, family)
        while len(points) > MOST_SPARKS:  # (a wider grid on a big screen: every letter stays evenly filled)
            step += 1
            points = word_points(tr(self._words), w, h, step, family)
        # Three rockets burst over the words: left, middle, right; each spark flies from its rocket's burst
        if points:
            xs = [x for x, _ in points]
            left, right = min(xs), max(xs)
            top = min(y for _, y in points)
        else:
            left, right, top = w * .2, w * .8, h * .4
        bursts = [(left + (right - left) * f, top - h * .06, self._rng.choice(COLORS)) for f in (.2, .5, .8)]
        self._rockets = bursts
        jitter = step * 0.2  # (off the grid, so the words look scattered by hand)
        for x, y in points:
            near = min(bursts, key=lambda b: abs(b[0] - x))
            spark = _Spark()
            spark.free = False
            spark.x0, spark.y0 = near[0], near[1]
            spark.x1, spark.y1 = x + self._rng.uniform(-jitter, jitter), y + self._rng.uniform(-jitter, jitter)
            spark.color = QColor(near[2] if self._rng.random() < .7 else self._rng.choice(COLORS))
            spark.size = step * self._rng.uniform(.5, .72)
            spark.delay = (bursts.index(near)) * 0.12 + self._rng.uniform(0, .15)
            spark.fall = self._rng.uniform(60, 160)  # px a second when they let go
            spark.phase = self._rng.uniform(0, 2 * math.pi)
            spark.dot = self._dot(spark)
            self._sparks.append(spark)
        reach = min(w, h) * 0.16
        for index, (bx, by, color) in enumerate(bursts):  # each burst also throws a ring of sparks that fade out
            for k in range(36):
                angle = 2 * math.pi * k / 36 + self._rng.uniform(-.08, .08)
                spark = _Spark()
                spark.free = True
                spark.x0, spark.y0 = bx, by
                far = reach * self._rng.uniform(.6, 1.0)
                spark.x1, spark.y1 = bx + far * math.cos(angle), by + far * math.sin(angle)
                spark.color = QColor(color)
                spark.size = self._rng.uniform(2.4, 3.6) * max(1.0, min(w, h) / 900)
                spark.delay = index * 0.12
                spark.fall = 0
                spark.phase = 0
                spark.dot = self._dot(spark)
                self._sparks.append(spark)

    def _dot(self, spark: _Spark) -> QPixmap:
        """The spark's picture, drawn once for each colour and size: its dot on a soft dark ring, so the words read
        over a bright picture too."""
        spark.size = round(spark.size * 2) / 2  # (half sizes: a few dozen pictures in all, not one a spark)
        key = (spark.color.name(), spark.size)
        dot = self._dots.get(key)
        if dot is None:
            ratio = self.devicePixelRatioF() or 1.0
            half = spark.size * HALO
            side = math.ceil(half * 2 * ratio)
            dot = QPixmap(side, side)
            dot.setDevicePixelRatio(ratio)
            dot.fill(Qt.GlobalColor.transparent)
            p = QPainter(dot)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(0, 0, 0, 115))
            p.drawEllipse(QRectF(0, 0, half * 2, half * 2))
            p.setBrush(spark.color)
            p.drawEllipse(QRectF(half - spark.size / 2, half - spark.size / 2, spark.size, spark.size))
            p.end()
            self._dots[key] = dot
        return dot

    def _where(self, spark: _Spark) -> tuple[float, float, float]:
        """(x, y, opacity) at the current time."""
        t = self._clock - RISE_S - spark.delay
        if t < 0:
            return spark.x0, spark.y0, 0.0
        if spark.free:  # out to the ring, sinking a little as it fades
            k = _ease(t / GATHER_S)
            return (spark.x0 + (spark.x1 - spark.x0) * k, spark.y0 + (spark.y1 - spark.y0) * k + 30 * t * t,
                    max(0.0, 1 - t / GATHER_S))
        if t < GATHER_S:
            k = _ease(t / GATHER_S)
            # out from the burst in a little arc, then into its place in the words
            bow = math.sin(math.pi * k) * 18
            return spark.x0 + (spark.x1 - spark.x0) * k, spark.y0 + (spark.y1 - spark.y0) * k - bow, min(1.0, t * 6)
        t -= GATHER_S
        if t < HOLD_S:
            twinkle = 0.85 + 0.15 * math.sin(2 * math.pi * 1.5 * t + spark.phase)
            return spark.x1, spark.y1, twinkle
        t -= HOLD_S
        return spark.x1, spark.y1 + spark.fall * t + 40 * t * t, max(0.0, 1 - t / FALL_S)

    def _rocket_at(self, i: int) -> tuple[float, float, float] | None:
        x, burst_y, _ = self._rockets[i]
        t = self._clock - i * 0.12
        if t < 0 or t > RISE_S:
            return None
        k = _ease(t / RISE_S)
        return x, self.height() + 10 - (self.height() + 10 - burst_y) * k, 1.0

    def _tick(self) -> None:
        self._clock += TICK_MS / 1000
        if self._clock > LENGTH_S + 0.3:
            self._timer.stop()
            self.close()
            return
        box = self._area()
        night = self._night()
        if night != self._dark:  # (dusk and dawn: the whole window; in between only where the sparks are)
            self._dark = night
            self.update()
        else:
            self.update(box.united(self._box))
        self._box = box

    def _night(self) -> int:
        """How dark the window is behind the sparks (0-255): it dims like a night sky so the words read over a bright
        picture or a Light theme, and is clear again as they fall."""
        dusk = min(1.0, self._clock / RISE_S)
        dawn = min(1.0, max(0.0, (LENGTH_S - self._clock) / FALL_S))
        return round(self._deepest * min(dusk, dawn))

    def _area(self) -> QRect:
        xs, ys = [], []
        for spark in self._sparks:
            x, y, a = self._where(spark)
            if a > 0:
                xs.append(x)
                ys.append(y)
        for i in range(len(self._rockets)):
            at = self._rocket_at(i)
            if at:
                xs.append(at[0])
                ys.append(at[1])
                ys.append(at[1] + 30)  # (its trail)
        if not xs:
            return QRect()
        return QRect(int(min(xs)) - 6, int(min(ys)) - 6, int(max(xs) - min(xs)) + 13, int(max(ys) - min(ys)) + 13)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        if self._dark:
            p.fillRect(event.rect(), QColor(6, 9, 18, self._dark))
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        for i, (_x, _y, color) in enumerate(self._rockets):
            at = self._rocket_at(i)
            if at:
                x, y, _ = at
                trail = QColor(color)
                for k in range(5):  # a short fading trail under the rocket
                    trail.setAlphaF(0.5 * (1 - k / 5))
                    p.setBrush(trail)
                    p.drawEllipse(QPointF(x, y + k * 6), 2.2 - k * .3, 2.2 - k * .3)
        for spark in self._sparks:
            x, y, a = self._where(spark)
            if a <= 0:
                continue
            p.setOpacity(a)
            half = spark.size * HALO
            p.drawPixmap(QPointF(x - half, y - half), spark.dot)
        p.end()
