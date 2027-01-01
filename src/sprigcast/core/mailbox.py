"""Single-slot hand-offs between threads: the reader only ever wants the newest item."""

from __future__ import annotations

import ctypes
import threading
import time
from typing import Generic, TypeVar

import numpy as np

T = TypeVar("T")

_memcmp = ctypes.CDLL("msvcrt" if hasattr(ctypes, "WinDLL") else None).memcmp
_memcmp.argtypes, _memcmp.restype = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t], ctypes.c_int


class Mailbox(Generic[T]):
    def __init__(self) -> None:
        self._item: T | None = None
        self._lock = threading.Lock()

    def put(self, item: T) -> None:
        """Store an item, replacing any item the reader has not taken yet."""
        with self._lock:
            self._item = item

    def take(self) -> T | None:
        """Return the newest item and empty the slot, or None if nothing new arrived."""
        with self._lock:
            item, self._item = self._item, None
        return item

    def peek(self) -> T | None:
        """Return the newest item without emptying the slot."""
        with self._lock:
            return self._item


def same_picture(a: np.ndarray, b: np.ndarray) -> bool:
    """Whether two pictures are the same, byte for byte. A few rows first: most that differ show it there."""
    if a.shape != b.shape or a.dtype != b.dtype:
        return False
    if not np.array_equal(a[::37], b[::37]):
        return False
    if a.flags.c_contiguous and b.flags.c_contiguous:
        return _memcmp(a.ctypes.data, b.ctypes.data, a.nbytes) == 0  # (without Python's lock)
    return np.array_equal(a, b)


def changed_box(a: np.ndarray, b: np.ndarray) -> tuple[int, int, int, int] | None:
    """The smallest box (x, y, width, height) holding all that differs between two BGRA pictures of one size;
    None: nothing does, or they can't be compared."""
    if a.shape != b.shape or a.dtype != np.uint8 or b.dtype != np.uint8 or a.ndim != 3 or a.shape[2] != 4:
        return None
    if not (a.flags.c_contiguous and b.flags.c_contiguous):
        a, b = np.ascontiguousarray(a), np.ascontiguousarray(b)
    differs = a.view(np.uint32)[..., 0] != b.view(np.uint32)[..., 0]
    rows = np.flatnonzero(differs.any(axis=1))
    if not len(rows):
        return None
    top, bottom = int(rows[0]), int(rows[-1])
    columns = np.flatnonzero(differs[top:bottom + 1].any(axis=0))
    return int(columns[0]), top, int(columns[-1] - columns[0]) + 1, bottom - top + 1


class FrameRing:
    """A mailbox for big image frames that reuses two buffers instead of allocating one per frame.

    Screen capture can deliver a full-screen image at the monitor's refresh rate. Copying each one into
    a fresh array means the OS hands out and zeroes megabytes of new memory every few milliseconds.
    One buffer is lent to the reader (who is done with it once it asks for the next frame); the writer
    fills the other. If that one still holds an unread frame, the writer overwrites it under the lock
    (a newer frame replaces an unread one anyway), so a 1080p capture keeps 16 MB, not 24 MB.
    """

    BUFFERS = 2
    SAME_AGAIN_S = 2.0

    def __init__(self) -> None:
        self._buffers: list[np.ndarray] = []
        self._ready: np.ndarray | None = None
        self._lent: np.ndarray | None = None
        self._lock = threading.Lock()
        self._last: np.ndarray | None = None  # the buffer put() filled last
        self._last_at = 0.0

    def changed(self, image: np.ndarray) -> tuple[int, int, int, int] | None:
        """What differs between the picture put last and this one (changed_box). Writer thread, before put_new()."""
        return None if self._last is None else changed_box(self._last, image)

    def put_new(self, image: np.ndarray, now: float | None = None) -> bool:
        """put(), unless it is the very picture put last: a screen standing still is then not drawn again. The same
        one goes through every SAME_AGAIN_S all the same, for a reader that let its copy go. True: it is a new one."""
        now = time.monotonic() if now is None else now
        same = self._last is not None and same_picture(self._last, image)
        if not same or now - self._last_at >= self.SAME_AGAIN_S:
            self._last_at = now
            self.put(image)
        return not same

    def put(self, image: np.ndarray) -> None:
        """Copy image (any strides) into a free buffer and make it the newest frame. One writer thread."""
        with self._lock:
            fits = [b for b in self._buffers if b.shape == image.shape and b.dtype == image.dtype]
            if len(fits) < len(self._buffers):  # the size changed: let the old buffers go
                self._buffers = fits
            target = next((b for b in fits if b is not self._ready and b is not self._lent), None)
            if target is None and len(fits) < self.BUFFERS:
                target = np.empty(image.shape, image.dtype)
                self._buffers.append(target)
            if target is None:  # both in use: replace the unread frame while the reader waits
                np.copyto(self._ready, image)
                self._last = self._ready
                return
        np.copyto(target, image)  # outside the lock: the reader can't see this buffer yet
        with self._lock:
            self._ready = target
            self._last = target

    def take(self) -> np.ndarray | None:
        """The newest frame, or None if nothing new. Valid until the next take()."""
        with self._lock:
            item, self._ready = self._ready, None
            if item is not None:
                self._lent = item
        return item

    def peek(self) -> np.ndarray | None:
        """The newest frame without taking it (None if nothing new)."""
        with self._lock:
            return self._ready
