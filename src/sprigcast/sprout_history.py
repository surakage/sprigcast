"""What the Sprouts did (Sprouts > History): when, which one, who or what started it, and how it went. The newest MOST,
kept on this PC only, and never in the log."""

from __future__ import annotations

import threading
import time
from typing import Any

FILE = "sprouts-history.json"
MOST = 300
SAVE_EVERY_S = 20.0  # a busy chat never writes the file over and over
WENT = ("worked", "left", "bad", "stopped")

LOCK = threading.RLock()
ROWS: list[dict[str, Any]] = []  # oldest first
_READ = [False]
_DIRTY = [False]
_SAVED = [-1e9]


def _file():
    from sprigcast import sprouts

    return sprouts._path(FILE)


def _read() -> None:
    from sprigcast import community

    if not _READ[0]:
        _READ[0] = True
        saved = community.load_json(_file()).get("rows")
        ROWS[:0] = [r for r in saved if isinstance(r, dict) and r.get("sprout") and r.get("went") in WENT][-MOST:] \
            if isinstance(saved, list) else []


def add(row: dict[str, Any]) -> None:
    with LOCK:
        _read()
        ROWS.append({"at": time.time(), **row})
        del ROWS[:-MOST]
        _DIRTY[0] = True


def rows() -> list[dict[str, Any]]:
    """Newest first."""
    with LOCK:
        _read()
        return [dict(r) for r in reversed(ROWS)]


def clear() -> None:
    with LOCK:
        _READ[0] = True
        ROWS.clear()
        _DIRTY[0] = True
    save(now=True)


def save(now: bool = False) -> None:
    from sprigcast import community

    with LOCK:
        if not _DIRTY[0] or (not now and time.monotonic() - _SAVED[0] < SAVE_EVERY_S):
            return
        _DIRTY[0], _SAVED[0] = False, time.monotonic()
        community.save_json(_file(), {"rows": ROWS})


def reset() -> None:
    with LOCK:
        ROWS.clear()
        _READ[0] = _DIRTY[0] = False
        _SAVED[0] = -1e9
