"""Painting on the window's thread never waits for a part still being read (Mike, build 11 live: the window stood
still 3.6 s while Critter Catch's sample waited for its film).

A sample painted inside unwaiting() gets what is there now; whoever would have waited says missed() instead, and the
sample is painted again a moment later (source_preview.sample_waiting). Everywhere else painting waits as before."""

from __future__ import annotations

import threading
from contextlib import contextmanager

_here = threading.local()


@contextmanager
def unwaiting():
    """What is painted inside, on the window's thread, doesn't wait. Other threads can: nothing changes for them."""
    _here.missed = False
    was = getattr(_here, "on", False)
    _here.on = threading.current_thread() is threading.main_thread()
    try:
        yield
    finally:
        _here.on = was


def on() -> bool:
    return getattr(_here, "on", False)


def missed() -> None:
    _here.missed = True


def was_missed() -> bool:
    """Whether the last picture painted inside unwaiting() on this thread went without something still on its way."""
    return getattr(_here, "missed", False)
