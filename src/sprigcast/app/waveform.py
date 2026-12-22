"""A sound file drawn as its loudness over time, in a sound's settings: the part already played in the file's
orange, the rest quiet; a click jumps there.

A long song isn't read through: each bar listens to a short piece at its own place in the file, so an hour-long
mix is drawn as fast as a chime (loud_parts, on a worker thread).
"""

from __future__ import annotations

import logging
import os
from collections.abc import Callable

import numpy as np
from PySide6.QtCore import QObject, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

from sprigcast.app import theme
from sprigcast.core.lang import tr

log = logging.getLogger(__name__)
BARS = 56
WHOLE_S = 30.0  # a file shorter than this is read through: every hit of it is in the picture


def _loudest(frame) -> float:
    block = frame.to_ndarray()
    if not block.size:
        return 0.0
    top = float(np.abs(block.astype(np.float32)).max())
    return top / float(np.iinfo(block.dtype).max) if np.issubdtype(block.dtype, np.integer) else top


def loud_parts(path: str, bars: int = BARS) -> list[float]:
    """How loud the file is in `bars` even steps, 0 to 1 with its loudest at 1. Empty when it can't be read."""
    import av

    try:
        with av.open(path) as box:
            if not box.streams.audio:
                return []
            stream = box.streams.audio[0]
            length = (float(stream.duration * stream.time_base) if stream.duration
                      else float(box.duration or 0) / av.time_base)
            if length <= 0:
                return []
            out = [0.0] * bars
            start = float((stream.start_time or 0) * stream.time_base)
            if length <= WHOLE_S:
                for frame in box.decode(stream):
                    at = int(((frame.time or start) - start) / length * bars)
                    out[min(max(at, 0), bars - 1)] = max(out[min(max(at, 0), bars - 1)], _loudest(frame))
            else:
                for i in range(bars):
                    box.seek(int((start + length * i / bars) / stream.time_base), stream=stream)
                    for n, frame in enumerate(box.decode(stream)):
                        out[i] = max(out[i], _loudest(frame))
                        if n >= 3:
                            break
    except (OSError, ValueError, av.FFmpegError) as exc:
        log.info("no picture of the sound in %s: %s", os.path.basename(path), exc)
        return []
    top = max(out)
    return [v / top for v in out] if top > 0 else out


class _Reader(QObject):
    read = Signal(str, object)

    def start(self, path: str) -> None:
        from sprigcast.core import workers

        def work() -> None:
            parts = loud_parts(path)
            try:
                self.read.emit(path, parts)
            except RuntimeError:  # the window closed meanwhile
                pass

        workers.run(work, name="sound picture")


class Waveform(QWidget):
    """The picture itself: set_file() reads it, set_fraction() colours what has played, a click calls on_seek."""

    def __init__(self, colour: str, on_seek: Callable[[float], None]):
        super().__init__()
        self.colour, self.on_seek = colour, on_seek
        self.path, self.parts, self.words = "", [], ""
        self.fraction = 0.0
        self.setMinimumHeight(110)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self._reader = _Reader(self)
        self._reader.read.connect(self._have)

    def set_file(self, path: str) -> None:
        if path == self.path:
            return
        self.path, self.parts, self.fraction = path, [], 0.0
        there = bool(path) and os.path.exists(path)
        self.words = "" if there else tr("Not found") if path else tr("No file yet")
        self.setToolTip(tr("Click to jump there") if there else "")
        self.setCursor(Qt.CursorShape.PointingHandCursor if there else Qt.CursorShape.ArrowCursor)
        if there:
            self._reader.start(path)
        self.update()

    def _have(self, path: str, parts: list[float]) -> None:
        if path == self.path:
            self.parts = parts
            self.update()

    def set_fraction(self, fraction: float) -> None:
        fraction = min(max(fraction, 0.0), 1.0)
        if abs(fraction - self.fraction) * max(1, self.width()) >= 1:  # only when a pixel changes
            self.fraction = fraction
            self.update()

    def _span(self) -> QRectF:
        return QRectF(self.rect()).adjusted(16, 14, -16, -14)

    def mousePressEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        span = self._span()
        if event.button() == Qt.MouseButton.LeftButton and self.path and not self.words and span.width() > 0:
            self.on_seek(min(max((event.position().x() - span.left()) / span.width(), 0.0), 1.0))

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor(theme.FIELD_EDGE), 1))
        p.setBrush(QColor(theme.FIELD))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 12, 12)
        span = self._span()
        if self.words:
            p.setPen(QColor(theme.LABEL))
            p.drawText(span, Qt.AlignmentFlag.AlignCenter, self.words)
            return
        p.setPen(Qt.PenStyle.NoPen)
        parts = self.parts or [0.0] * BARS  # not read yet: a quiet line
        step = span.width() / len(parts)
        wide, most = max(2.0, step * 0.56), min(span.height(), 150.0)
        played, rest = QColor(self.colour), QColor(theme.EDGE_STRONG)
        for i, loud in enumerate(parts):
            tall = max(wide, most * loud)
            p.setBrush(played if (i + 0.5) / len(parts) <= self.fraction else rest)
            p.drawRoundedRect(QRectF(span.left() + step * i + (step - wide) / 2, span.center().y() - tall / 2, wide, tall),
                              wide / 2, wide / 2)
