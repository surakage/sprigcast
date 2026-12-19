"""Plays a sound file leaf's playlist (sprigcast/playlist.py) for the main window: when the file playing ends, the next
one becomes the leaf's file and plays; Next and Previous step through the list.

The leaf's file is changed as its settings, like a new file picked in its card (engine UpdateSourceSettings), and
played once the player has it, so it works the same with the native engine and without.

Light: a look twice a second, only while some sound file has a list; one info() call per list leaf.
"""

from __future__ import annotations

import logging
import time
from typing import Any

from PySide6.QtCore import QObject, QTimer

from sprigcast import playlist

log = logging.getLogger(__name__)

LOOK_MS = 500
PLAY_WAIT_S = 5.0  # the next file not taken by its player in this long: given up (said once in the log)


class Playlists(QObject):
    """window: the main window (collection, media_source, _changed)."""

    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.orders: dict[str, playlist.Order] = {}
        self._pending: dict[str, tuple[str, float]] = {}  # source id -> (file to play once loaded, asked at)
        self._was: dict[str, str] = {}  # source id -> its player's state at the last look
        self.timer = QTimer(self)
        self.timer.setInterval(LOOK_MS)
        self.timer.timeout.connect(self.look)

    def lists(self) -> list[Any]:
        return [c for c in self.window.collection.sources if c.kind == "media" and playlist.is_playlist(c.settings)]

    def watch(self) -> None:
        """Run the look only while some leaf has a list (called after the garden changes)."""
        on = bool(self.lists())
        if on and not self.timer.isActive():
            self.timer.start()
        elif not on and self.timer.isActive():
            self.timer.stop()

    def look(self) -> None:
        now = time.monotonic()
        configs = self.lists()
        ids = {c.id for c in configs}
        for gone in [i for i in self.orders if i not in ids]:
            self.orders.pop(gone, None)
            self._pending.pop(gone, None)
            self._was.pop(gone, None)
        for config in configs:
            source = self.window.media_source(config.id)
            if source is None:
                continue
            pending = self._pending.get(config.id)
            if pending is not None:
                path, asked = pending
                if str(source.settings.get("path", "")) == path:
                    del self._pending[config.id]
                    if source.state != "playing":
                        source.play()
                elif now - asked > PLAY_WAIT_S:
                    del self._pending[config.id]
                    log.info("playlist %s: the next file wasn't taken by its player", config.id)
                continue
            state = source.state
            if state == "ended" and self._was.get(config.id) == "playing":
                self.step(config.id, 1, auto=True)
            self._was[config.id] = state

    def step(self, source_id: str, step: int, auto: bool = False) -> bool:
        """Next (1) or Previous (-1). Previous a few seconds into a file starts it over. False: nothing to go to."""
        config = next((c for c in self.window.collection.sources if c.id == source_id), None)
        if config is None or not playlist.is_playlist(config.settings):
            return False
        source = self.window.media_source(source_id)
        if step < 0 and source is not None and float(getattr(source, "position", 0.0) or 0.0) > \
                playlist.PREVIOUS_RESTARTS_S:
            source.restart()
            return True
        order = self.orders.setdefault(source_id, playlist.Order())
        current = str(config.settings.get("path", ""))
        nxt = order.step(config.settings, current, step)
        if nxt is None:
            if not auto and step < 0 and source is not None:
                source.restart()  # Previous on the first: it starts over
                return True
            return False
        self.play_file(source_id, nxt)
        return True

    def play_file(self, source_id: str, path: str) -> None:
        """Make this file the leaf's own and play it once its player has it."""
        config = next((c for c in self.window.collection.sources if c.id == source_id), None)
        if config is None:
            return
        config.settings = {**config.settings, "path": path, "loop": False}  # a file's own loop is off in a list
        self._pending[source_id] = (path, time.monotonic())
        self._was[source_id] = "playing"
        self.window._changed()
        self.watch()
