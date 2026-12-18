"""How SprigCast's helper programs have fared this run, for the health line in reports (upgrade list S5).

Each restart of a helper (the page helper, the plugin helper, and later the watchdog's own restarts) is noted
here with why; reports carry one short line of it with SprigCast's memory and CPU this run. Nothing is kept on
disk and nothing about the person goes in: counts and numbers only.
"""

from __future__ import annotations

from sprigcast.core.systems import MACHINE

import threading
import time
from collections import Counter

RESTARTS: Counter = Counter()  # helper name -> restarts this run
WHY: dict[str, str] = {}  # helper name -> the last restart's reason
STARTED = time.monotonic()
_lock = threading.Lock()


def note_restart(helper: str, why: str = "") -> None:
    with _lock:
        RESTARTS[helper] += 1
        if why:
            WHY[helper] = why


def line(process=None) -> str:
    """"Health: memory 612 MB (most 880 MB), CPU 6% of the PC this run over 2 h 10 min, helper restarts: page
    helper 1 (code -6)" — or what of it can be read."""
    parts = []
    try:
        import psutil

        process = process or psutil.Process()
        info = process.memory_info()
        # Windows: committed private memory, and its own peak (peak_pagefile). Not peak_wset: that's the working
        # set, a different measure, so "now" could read above "most" (SC-2LTHFR: 1,500 MB, most 1,077 MB).
        private = getattr(info, "private", 0) or 0
        now = private or info.rss
        peak = (getattr(info, "peak_pagefile", 0) or 0) if private else 0
        if not peak:
            try:
                import resource
                import sys

                peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * (1 if sys.platform == "darwin" else 1024)
            except Exception:  # noqa: BLE001 - Windows has no resource module (peak_wset above)
                peak = 0
        peak = max(peak, now) if peak else 0  # "most" is never below "now"
        parts.append(f"memory {now / 1e6:,.0f} MB" + (f" (most {peak / 1e6:,.0f} MB)" if peak else ""))
        times = process.cpu_times()
        alive = max(1.0, time.time() - process.create_time())
        cores = psutil.cpu_count() or 1
        share = 100 * (times.user + times.system) / alive / cores
        minutes = alive / 60
        span = f"{int(minutes // 60)} h {int(minutes % 60)} min" if minutes >= 60 else f"{minutes:.0f} min"
        parts.append(f"CPU {share:.0f}% of the {MACHINE} this run over {span}")
    except Exception:  # noqa: BLE001 - a report goes out without it
        pass
    with _lock:
        restarts = ", ".join(f"{name} {n}" + (f" ({WHY[name]})" if WHY.get(name) else "")
                             for name, n in sorted(RESTARTS.items()))
    parts.append(f"helper restarts: {restarts or 'none'}")
    return "Health: " + ", ".join(parts)
