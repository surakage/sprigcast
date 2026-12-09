"""The helper watchdog (upgrade list S2, user 2026-12-09): a helper program past a safe memory limit is restarted
on its own, logged, and the stream and recording go on untouched.

The page helper and the plugin helper are separate programs: when one ends, SprigCast starts it again and opens
its pages or plugin sources again (a page is blank for about 2 s). A helper that keeps growing (a page leaking,
like 0.6 build 3's ~20 MB/s) would otherwise take the whole PC's memory during a long stream. Here, every LOOK_S,
each helper's memory (it and every process it started) is read off the window's thread; over the limit on
OVER_LOOKS looks in a row, it is restarted. At most once per AGAIN_S per helper, and after GIVE_UP restarts in a
run it is left alone and said so (restarting would not be helping).
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Callable

log = logging.getLogger(__name__)

LOOK_S = 60.0
OVER_LOOKS = 2  # looks in a row over the limit (2 minutes): a page's brief peak while loading never counts
AGAIN_S = 600.0
GIVE_UP = 3
FLOOR_MB = 1500.0  # the limit is never under this (a garden full of pages normally sits near 900 MB)
CEILING_MB = 4000.0
SHARE = 0.25  # of the PC's memory

# helper name -> what restarts it (ends its process; its owner starts it again). Set by the helpers.
restarters: dict[str, Callable[[], None]] = {}


def limit_mb(total_mb: float | None = None) -> float:
    """The safe limit for one helper on this PC."""
    if total_mb is None:
        try:
            import psutil

            total_mb = psutil.virtual_memory().total / 1e6
        except Exception:  # noqa: BLE001
            total_mb = 8000.0
    return min(CEILING_MB, max(FLOOR_MB, total_mb * SHARE))


class Watch:
    """The judging, apart from the reading: feed(name, mb, now) -> True when that helper should restart now."""

    def __init__(self, limit: float):
        self.limit = limit
        self.over: dict[str, int] = {}
        self.restarted_at: dict[str, float] = {}
        self.restarts: dict[str, int] = {}
        self.gave_up: set[str] = set()

    def feed(self, name: str, mb: float, now: float) -> bool:
        if mb <= self.limit:
            self.over[name] = 0
            return False
        self.over[name] = self.over.get(name, 0) + 1
        if self.over[name] < OVER_LOOKS or name in self.gave_up:
            return False
        if now - self.restarted_at.get(name, float("-inf")) < AGAIN_S:
            return False
        if self.restarts.get(name, 0) >= GIVE_UP:
            self.gave_up.add(name)
            log.warning("watchdog: %s is over %.0f MB again (%.0f MB) after %d restarts; left as it is", name,
                        self.limit, mb, GIVE_UP)
            return False
        self.restarts[name] = self.restarts.get(name, 0) + 1
        self.restarted_at[name] = now
        self.over[name] = 0
        return True


def _helper_mb(pid: int) -> float | None:
    from sprigcast.core import pacing

    total: list = []
    pacing.helper_memory_line("helper", pid, total=total)
    return total[0] if total else None


_started = False


def start(read=_helper_mb, clock=time.monotonic, sleep=None) -> threading.Thread | None:
    """Look at the helpers every LOOK_S on a thread of its own (once a run)."""
    global _started
    if _started:
        return None
    _started = True
    watch = Watch(limit_mb())
    stop = threading.Event()
    wait = sleep or stop.wait

    def run() -> None:
        from sprigcast.core import helper_health, pacing

        log.info("watchdog: a helper over %.0f MB for %.0f s is restarted on its own", watch.limit,
                 LOOK_S * OVER_LOOKS)
        while True:
            wait(LOOK_S)
            for name, find in sorted(pacing.helper_processes.items()):
                pid = pacing._helper_pid(find)
                if not pid:
                    continue
                mb = read(pid)
                if mb is None or not watch.feed(name, mb, clock()):
                    continue
                again = restarters.get(name)
                if again is None:
                    continue
                log.warning("watchdog: %s uses %.0f MB (over %.0f MB for %.0f s): restarting it; the stream and "
                            "recording go on", name, mb, watch.limit, LOOK_S * OVER_LOOKS)
                helper_health.note_restart(name, f"watchdog, {mb:,.0f} MB")
                try:
                    again()
                except Exception as exc:  # noqa: BLE001
                    log.warning("watchdog: %s didn't restart (%s)", name, exc)

    thread = threading.Thread(target=run, name="sprigcast-watchdog", daemon=True)
    thread.start()
    return thread
