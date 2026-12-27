"""Plays a sound file leaf's playlist (sprigcast/playlist.py) for the main window: when the file playing ends, the next
one becomes the leaf's file and plays; Next and Previous step through the list.

The leaf's file is changed as its settings, like a new file picked in its card (engine UpdateSourceSettings), and
played once the player has it, so it works the same with the native engine and without. A track changing is playback, not
an edit: no copy of the garden for it and no Undo step (a Mac playing all night added one every 2.5 minutes, 2026-12-23),
and Undo leaves the track that's playing alone (keep_playing).

Light: a look twice a second, only while some sound file has a list; one info() call per list leaf.
"""

from __future__ import annotations

import logging
import time
from typing import Any

from PySide6.QtCore import QObject, QTimer

from sprigcast import playlist
from sprigcast.sources.media import is_sound_file

log = logging.getLogger(__name__)

LOOK_MS = 500
# The next file not taken by its player in this long: given up (said once in the log). (Maple, 0.7 build 4 Mac: a minute
# after going live with H+V the engine took longer than the old 5 s, Play was never pressed and the list sat stopped
# at 0:00 of the next track until pressed by hand.) Only a file that never comes waits this long.
PLAY_WAIT_S = 60.0
# A next track that should be playing but isn't this long after the change (stopped at 0:00: its file didn't start on
# a busy engine) is pressed Play, once. (Maple, 0.7 build 4 Mac: a crossfade a minute after going live left the list
# silent and stopped until Play was pressed by hand.)
START_CHECK_S = 3.0


def keep_playing(now: list[Any], restored: list[Any]) -> bool:
    """Undo and Redo: each list still there stays on the file it plays now. True when one was changed."""
    playing = {c.id: c.settings for c in now if c.kind == "media" and playlist.is_playlist(c.settings)}
    changed = False
    for config in restored:
        was = playing.get(config.id)
        if was is None or not playlist.is_playlist(config.settings):
            continue
        path = str(was.get("path", "") or "")
        if path and path != config.settings.get("path") and path in playlist.tracks(config.settings):
            config.settings = {**config.settings, "path": path}
            changed = True
    return changed


class Playlists(QObject):
    """window: the main window (collection, media_source, _changed)."""

    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.orders: dict[str, playlist.Order] = {}
        self._pending: dict[str, tuple[str, float]] = {}  # source id -> (file to play once loaded, asked at)
        self._was: dict[str, str] = {}  # source id -> its player's state at the last look
        self._started: dict[str, tuple[str, float]] = {}  # source id -> (track changed to, when) until it plays
        self._tails: list[tuple[Any, Any]] = []  # (mixer, CrossfadeTail): tracks fading out under the next one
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
            self._let_go(time.monotonic(), every=True)

    def look(self) -> None:
        now = time.monotonic()
        self._let_go(now)
        configs = self.lists()
        ids = {c.id for c in configs}
        for gone in [i for i in self.orders if i not in ids]:
            self.orders.pop(gone, None)
            self._pending.pop(gone, None)
            self._was.pop(gone, None)
            self._started.pop(gone, None)
        for config in configs:
            source = self.window.media_source(config.id)
            if source is None:
                continue
            if self._check_started(config, source, now):
                continue
            pending = self._pending.get(config.id)
            if pending is not None:
                path, asked = pending
                if str(source.settings.get("path", "")) == path:
                    del self._pending[config.id]
                    if now - asked > 2.0:
                        log.info("playlist %s: its player took the next file after %.1f s", config.id, now - asked)
                    if source.state != "playing":
                        source.play()
                elif now - asked > PLAY_WAIT_S:
                    del self._pending[config.id]
                    log.info("playlist %s: the next file wasn't taken by its player in %.0f s", config.id,
                             PLAY_WAIT_S)
                continue
            state = source.state
            path = str(config.settings.get("path", "") or "")
            if state not in ("stopped", "paused") and path and not is_sound_file(path):
                # (Dew, 0.7 build 3) a video typed into the list sat at 0:00 for good: on to a sound file
                if self.step(config.id, 1, auto=True):
                    continue
            if state == "playing" and self._crossfade(config, source):
                continue
            if state == "ended" and self._was.get(config.id) == "playing":
                self.step(config.id, 1, auto=True)
            self._was[config.id] = state

    def _check_started(self, config, source, now: float) -> bool:
        """A track the list changed to that should be playing by now but sits stopped (or ended at once) is pressed
        Play, once, and said in the log. True when it was."""
        started = self._started.get(config.id)
        if started is None or config.id in self._pending:
            return False
        path, at = started
        if str(config.settings.get("path", "")) != path:
            self._started.pop(config.id, None)  # another track since (Next, Previous, picked by hand)
            return False
        state = source.state
        if state == "playing" and float(getattr(source, "position", 0.0) or 0.0) > 0.0:
            self._started.pop(config.id, None)
            return False
        if now - at < START_CHECK_S or state not in ("stopped", "ended"):
            return False
        self._started.pop(config.id, None)
        tracks = playlist.tracks(config.settings)
        place = tracks.index(path) + 1 if path in tracks else 0
        log.info("playlist %s: track %d of %d didn't start after the change (%s); started it", config.id, place,
                 len(tracks), state)
        source.play()
        self._was[config.id] = "playing"
        return True

    def _crossfade(self, config, source) -> bool:
        """(user 2026-12-20 via Maple, 24/7 music) crossfade_s before a track ends, the next one fades in over it on
        its own player. True when one started now."""
        seconds = playlist.crossfade_seconds(config.settings)
        crossfade = getattr(source, "crossfade_to", None)
        if seconds <= 0 or crossfade is None or source.crossfading():
            return False
        duration = float(getattr(source, "duration", None) or 0.0)
        if duration < 2 * seconds or float(source.position or 0.0) < duration - seconds:
            return False  # a track shorter than two crossfades just changes at its end
        order = self.orders.setdefault(config.id, playlist.Order())
        nxt, mix = order.peek(config.settings, str(config.settings.get("path", "")), 1)
        if nxt is None:
            return False
        tail = crossfade(nxt, seconds)
        if tail is None:
            return False  # (asked again in half a second: the round's mix is left as it was)
        order.take(mix)
        mixer = getattr(getattr(self.window, "engine", None), "mixer", None)
        if mixer is None:
            tail.close()  # nothing to mix the old track in: it just stops (as a change of file would)
        else:
            mixer.add_extra(tail)
            self._tails.append((mixer, tail))
        config.settings = {**config.settings, "path": nxt, "loop": False}  # the player has it already
        self._was[config.id] = "playing"
        self._started[config.id] = (nxt, time.monotonic())
        self.window._settings_changed([config])
        return True

    def _let_go(self, now: float, every: bool = False) -> None:
        """Tracks that have faded out (or were ended early) leave the mix, then their players close."""
        keep = []
        for mixer, tail in self._tails:
            if every or tail.finished(now):
                mixer.remove_extra(tail)
                tail.close()
            else:
                keep.append((mixer, tail))
        self._tails = keep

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
        self._started[source_id] = (path, time.monotonic())
        self._was[source_id] = "playing"
        self.window._settings_changed([config])
        self.watch()
