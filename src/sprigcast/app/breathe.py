"""A long build on the window's own thread, in short pieces: SprigCast's picture, meters and chat keep moving while a big
pop-up is made (user 2026-12-28, build 7: "opening plugin settings also freezes the screen": Pond Cast's took 1.3 s on
their PC, Acorn Toss' longer, all in one go)."""

from __future__ import annotations

import time

from PySide6.QtCore import QEventLoop
from PySide6.QtWidgets import QApplication, QWidget

EVERY = 0.03  # seconds of building between two pauses
AT_MOST_MS = 15  # what one pause may take


class Breather:
    """Call it between the pieces of a build. Presses and keys wait until the build is done, so nothing can be opened
    or closed under it; a build for a window that isn't on screen never pauses."""

    def __init__(self, over: QWidget | None) -> None:
        window = over.window() if over is not None else None
        self._on = window is not None and window.isVisible()
        self._last = time.perf_counter()

    def __call__(self) -> None:
        if not self._on or time.perf_counter() - self._last < EVERY:
            return
        QApplication.processEvents(QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents, AT_MOST_MS)
        self._last = time.perf_counter()

    def stop(self) -> None:
        self._on = False
