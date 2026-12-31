"""SprigCast is opening: what nobody needs in its first seconds waits until they are over.

(user 2026-12-31: "the blinking screen bug again when i first load back sprigcast like its loading multiple things at
once") Making the window, opening the cameras and sound and joining the chats already share Python in those seconds.
Work that can come later adds to every one of them, so it asks here first. app/main.py says when they start and end;
anywhere else (tests, tools) nothing waits. SPRIGCAST_OPEN_ALL_AT_ONCE=1: as before."""

from __future__ import annotations

import os
import threading
import time

AFTER_SHOWN_MS = 5_000  # the opening is over this long after the window shows
MOST_S = 60.0  # and never later than this after it began, whatever happened
MAPS_AFTER_S = 60.0  # a memory map (diagnostic only) held everything 604 ms as Main opened (Dew, PC build 14)

_over = threading.Event()
_over.set()
_began: float | None = None


def begin() -> None:
    """The window is about to be made (app/main.py)."""
    global _began
    if os.environ.get("SPRIGCAST_OPEN_ALL_AT_ONCE"):
        return
    _began = time.monotonic()
    _over.clear()


def over() -> None:
    """The first seconds have passed, or someone wants now what was put off."""
    _over.set()


def on() -> bool:
    return not _over.is_set() and time.monotonic() - _began < MOST_S


def wait() -> None:
    """A helper thread's work that can come later: until the opening is over. Never on the window's thread."""
    if on():
        _over.wait(max(0.0, MOST_S - (time.monotonic() - _began)))


def too_soon_for_a_map() -> bool:
    return _began is not None and time.monotonic() - _began < MAPS_AFTER_S
