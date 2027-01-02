"""A list of who wants to hear something, that never keeps a closed window.

A window that asked a part of SprigCast to tell it things (self._changed, in a plain list) stayed in that list for the
rest of the session, with everything it showed: each opening of Chat or Rewards kept another 0.3 to 0.5 MB (2027-01-02,
tests/test_memory_each_window.py). Here a window's own method is held weakly: once the window is gone, so is its entry.
"""

from __future__ import annotations

import weakref
from collections.abc import Callable, Iterator


class Heard:
    """append(fn), remove(fn), `fn in heard`, and going through those that are still there. Plain functions stay."""

    def __init__(self) -> None:
        self._refs: list[Callable[[], Callable | None]] = []

    def append(self, fn: Callable) -> None:
        self._refs = [ref for ref in self._refs if ref() is not None]
        self._refs.append(weakref.WeakMethod(fn) if hasattr(fn, "__self__") and hasattr(fn, "__func__") else lambda: fn)

    def remove(self, fn: Callable) -> None:
        self._refs = [ref for ref in self._refs if ref() not in (None, fn)]

    def __iter__(self) -> Iterator[Callable]:
        return iter([fn for fn in (ref() for ref in self._refs) if fn is not None])

    def __contains__(self, fn: object) -> bool:
        return any(one == fn for one in self)
