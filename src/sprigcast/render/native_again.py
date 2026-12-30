"""The native engine (Sapwood) starts again by itself after it stopped: too many faults close together, or a frame that
never ended. The stopped one is closed and the new one made on a thread of their own (a graphics driver that hangs
must not take the render thread with it); render/engine.py _engine_again takes it over with every picture it needs.

It goes on trying, each time within WINDOW_S after a longer wait (WAITS_S), and says so in the window. Only
LEFT_BEHIND_MOST stuck ones are left behind in all (a stuck engine can't be closed, so each keeps its memory); after
that the window asks for a restart of SprigCast. SPRIGCAST_NO_ENGINE_RESTART=1: never."""

from __future__ import annotations

import logging
import os
import threading
import time

log = logging.getLogger(__name__)

WAITS_S = (0.0, 3.0, 10.0, 30.0, 60.0)  # before the first start again, the second one...
WINDOW_S = 600.0
LEFT_BEHIND_MOST = 2
HOLD_S = 1.5  # the render thread does nothing for this long while a new engine starts
SETTLE_S = 0.1  # other threads finish the call they are in before the old engine goes

_left_behind = 0


def allowed(why: str) -> bool:
    """Whether to start it again after it stopped for this reason."""
    global _left_behind
    if os.environ.get("SPRIGCAST_NO_ENGINE_RESTART") == "1":
        return False
    if "stuck" in why:
        _left_behind += 1
        return _left_behind <= LEFT_BEHIND_MOST
    return True


class Again:
    def __init__(self, old, collection, before: int, why: str, make=None):
        """``old``: the stopped NativeCanvases (or None); ``before``: how many starts there were lately; ``why``: why it
        stopped."""
        self.native = None
        self.problem = ""
        self.why = why
        self._wait = WAITS_S[min(before, len(WAITS_S) - 1)]
        self._began = time.monotonic()
        self._dropped = threading.Event()
        self._lock = threading.Lock()
        self._thread = threading.Thread(target=self._run, args=(old, collection, make or _make), daemon=True,
                                        name="SprigCast engine restart")
        self._thread.start()

    def _run(self, old, collection, make) -> None:
        try:
            if old is not None:
                old.close(SETTLE_S)  # up to 5 s for one that's stuck, which is then left behind
            if self._dropped.wait(self._wait):
                return
            native = make(collection)
            with self._lock:
                if not self._dropped.is_set():
                    self.native = native
                    return
            native.close()  # SprigCast is closing
        except Exception as exc:  # noqa: BLE001 - tried again (render/engine.py)
            self.problem = f"it didn't start again: {exc}"
            log.warning("native engine: %s", self.problem)

    def ready(self) -> bool:
        return not self._thread.is_alive()

    def worth_waiting(self) -> bool:
        return self._wait < HOLD_S and self.took() < HOLD_S

    def took(self) -> float:
        return time.monotonic() - self._began

    def drop(self) -> None:
        """SprigCast is closing: whatever comes of it is closed too."""
        with self._lock:
            self._dropped.set()
            native, self.native = self.native, None
        if native is not None:
            native.close()


def _make(collection):
    from sprigcast.render.native_bridge import NativeCanvases

    return NativeCanvases(collection, again=True)
