"""Gets the games' big pictures (sprigcast/art_packs.py) when a game is added, and at start for games already added.

One pack at a time, on a thread of its own. A game you just added gets its pictures at once; what an update left to
fetch waits while you're live or recording, so the stream keeps the upload. Without internet it tries again by itself.
"""
from __future__ import annotations

import errno
import logging
import threading
import urllib.error

from PySide6.QtCore import QObject, QTimer, Signal

from sprigcast import art_packs
from sprigcast.core.lang import tr

log = logging.getLogger(__name__)

AGAIN_S = (30, 120, 600, 1800)  # after each failed try in a row, the last one from then on
BUSY_S = 60  # live or recording: looked at again this often
_RUNNING: list["ArtFetcher"] = []


def running() -> "ArtFetcher | None":
    """The window's own, for the pages that show how far it is."""
    return _RUNNING[-1] if _RUNNING else None


def why(exc: Exception) -> str:
    """What the game's card says of a try that failed."""
    if isinstance(exc, OSError) and exc.errno == errno.ENOSPC:
        return "This PC is too full for its pictures."
    if isinstance(exc, (urllib.error.URLError, TimeoutError, ConnectionError)) \
            and not isinstance(exc, urllib.error.HTTPError):
        return "Its pictures need internet. SprigCast will try again."
    return "Couldn't get its pictures. SprigCast will try again."


class ArtFetcher(QObject):
    changed = Signal()  # what status() says may have changed (at most a few times a second)
    _moved = Signal(str, int)
    _ended = Signal(str, str, str)  # pack, what the log says ("": it's here), what its card says

    def __init__(self, parent: QObject | None = None, busy=lambda: False):
        super().__init__(parent)
        self._busy = busy
        self._wanted: list[str] = []
        self._now: set[str] = set()  # asked for by adding a game: fetched while live too
        self._getting = ""
        self._done = 0
        self._failed: dict[str, int] = {}  # pack -> tries in a row that failed
        self._why: dict[str, str] = {}
        self._stop = threading.Event()
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._next)
        self._moved.connect(self._on_moved)
        self._ended.connect(self._on_ended)
        self._ask = lambda plugin_id: self.want(plugin_id, now=True)
        art_packs.asked.append(self._ask)
        _RUNNING.append(self)

    def want(self, plugin_id: str, now: bool = False) -> None:
        packs = art_packs.needed_by(plugin_id)
        for pack in packs:
            if pack not in self._wanted:
                self._wanted.append(pack)
            if now:
                self._now.add(pack)
        if packs and not self._getting:
            self._timer.start(0)

    def close(self) -> None:
        self._stop.set()
        self._timer.stop()
        if self._ask in art_packs.asked:
            art_packs.asked.remove(self._ask)
        if self in _RUNNING:
            _RUNNING.remove(self)

    def status(self, plugin_id: str) -> str:
        """What a game's card says while its pictures aren't here yet; "" once they are."""
        packs = art_packs.needed_by(plugin_id) if self._wanted or self._getting else []
        if not packs:
            return ""
        if self._getting in packs:
            return tr("Getting its pictures: {done} of {total} MB", done=round(self._done / 1e6),
                      total=round(art_packs.size(self._getting) / 1e6))
        failed = next((pack for pack in packs if self._failed.get(pack)), None)
        if failed is not None:
            return tr(self._why[failed])
        if self._busy() and not self._now.intersection(packs):
            return tr("Gets its pictures once you stop.")
        return tr("Its pictures are next.")

    def _next(self) -> None:
        self._wanted = [pack for pack in self._wanted if not art_packs.have(pack)]
        ready = [pack for pack in self._wanted if pack in self._now or not self._busy()]
        if self._getting or not self._wanted or self._stop.is_set():
            return
        if not ready:
            self._timer.start(BUSY_S * 1000)
            return
        # One that failed goes after the others, so it never keeps them waiting
        pack = min(ready, key=lambda one: self._failed.get(one, 0))
        self._getting, self._done = pack, 0
        self.changed.emit()
        threading.Thread(target=self._fetch, args=(pack,), name="game pictures", daemon=True).start()

    def _fetch(self, pack: str) -> None:
        said = [0]

        def progress(done: int, _total: int) -> None:
            if done - said[0] >= 1_000_000:  # a megabyte at a time: a card needs no more
                said[0] = done
                self._moved.emit(pack, done)
        error = said_on_card = ""
        try:
            art_packs.fetch(pack, progress, self._stop)
        except Exception as exc:  # noqa: BLE001 (no internet, a full disk: said, and tried again)
            error, said_on_card = f"{type(exc).__name__}: {exc}", why(exc)
        try:
            self._ended.emit(pack, error, said_on_card)
        except RuntimeError:  # (SprigCast closed meanwhile)
            pass

    def _on_moved(self, pack: str, done: int) -> None:
        if pack == self._getting:
            self._done = done
            self.changed.emit()

    def _on_ended(self, pack: str, error: str, on_card: str) -> None:
        self._getting = ""
        if self._stop.is_set():
            return
        if error:
            tries = self._failed[pack] = self._failed.get(pack, 0) + 1
            self._why[pack] = on_card
            log.warning("game pictures: %s couldn't be fetched (try %d): %s", pack, tries, error)
        else:
            self._failed.pop(pack, None)
            self._now.discard(pack)
            art_packs.tell(pack)
        self.changed.emit()
        untried = any(one != pack and not self._failed.get(one) for one in self._wanted)
        self._timer.start(0 if not error or untried
                          else AGAIN_S[min(self._failed[pack], len(AGAIN_S)) - 1] * 1000)
