"""One sound on the streamer's own speakers or headphones: a Test in a plugin's settings (user 2026-12-28 "doesnt show
the actual preview properly or does it make any sounds"). Never in the mixer, so never on stream or in a recording."""
from __future__ import annotations

import logging
import threading
import time
from typing import Callable

import numpy as np

log = logging.getLogger(__name__)

RATE = 48000
STEP = RATE // 50  # 20 ms at a time
OPEN_S = 1.5  # how long a device may take to open


class Playing:
    """make() (48 kHz stereo float32, or None for nothing to hear) is played from a thread of its own, in step with a
    picture that began at `began` (time.monotonic): what passed while the device opened is skipped. stop() ends it."""

    def __init__(self, make: Callable[[], np.ndarray | None], device: str | None = None, began: float | None = None):
        self._make, self._device = make, device
        self._began = time.monotonic() if began is None else began
        self._over = threading.Event()
        self.thread = threading.Thread(target=self._run, name="sprigcast-play-here", daemon=True)
        self.thread.start()

    def stop(self) -> None:
        self._over.set()

    def _run(self) -> None:
        from sprigcast.audio.monitor import Monitor

        monitor = None
        try:
            sound = self._make()
            if sound is None or not len(sound) or self._over.is_set():
                return
            monitor = Monitor(self._device or None)
            monitor.start()
            end = time.monotonic() + OPEN_S
            while monitor._ring is None and time.monotonic() < end and not self._over.is_set():  # noqa: SLF001
                time.sleep(0.01)
            at = max(0, int((time.monotonic() - self._began) * RATE))
            began = time.monotonic() - at / RATE
            while at < len(sound) and not self._over.is_set():
                monitor.write(sound[at:at + STEP])
                at += STEP
                time.sleep(max(0.0, began + at / RATE - time.monotonic()))
            if not self._over.is_set():
                time.sleep(0.25)  # what is still in the device
        except Exception:  # noqa: BLE001 - no device: the picture still plays
            log.info("a preview's sound couldn't play here", exc_info=True)
        finally:
            if monitor is not None:
                monitor.stop()
