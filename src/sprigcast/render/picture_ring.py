"""Reused memory for preview pictures (next-level engine item 17).

A preview picture taken into fresh memory every time (a 1080p preview is 8 MB, up to 60 times a second) makes
the system hand over new, zeroed pages each time: on Mikedog151's E2-7110 that was ~30,000 page faults a
second in Build. A ring keeps a few buffers of each size and hands back one that nobody holds any more, so the
same memory is filled again and again.

    ring = PictureRing()
    buf = ring.get(width * height * 4)      # a bytearray nobody else holds, of exactly that size
    got = bridge.take_into(canvas_id, buf)  # fills it in place: (width, height, seq) or None

Whoever shows a picture keeps the bytearray (or a memoryview / QImage made over it, which holds it) as long as it
shows it; the ring never hands out a buffer something still holds. Not thread-safe: one ring per thread.

Off switch: SPRIGCAST_NO_REUSED_PREVIEWS=1 hands out a new buffer every time (the old behaviour).
"""
from __future__ import annotations

import os
import sys

KEEP = 3  # of each size: one shown, one being filled, one spare for a slow painter
SIZES = 4  # sizes kept at once: a preview resized leaves its old size behind, the oldest goes first


def reuse_allowed() -> bool:
    return os.environ.get("SPRIGCAST_NO_REUSED_PREVIEWS", "0") in ("", "0")


class PictureRing:
    """A few reusable bytearrays per size (see the module text)."""

    def __init__(self, keep: int = KEEP) -> None:
        self.keep = max(1, int(keep))
        self._pool: dict[int, list[bytearray]] = {}
        self.reuse = reuse_allowed()
        self.made = 0  # new buffers made, for tests and the log

    def get(self, size: int) -> bytearray:
        """A bytearray of ``size`` bytes that nobody but the ring holds (its old contents are left in it)."""
        size = int(size)
        if not self.reuse:
            self.made += 1
            return bytearray(size)
        pool = self._pool.get(size)
        if pool is None:
            while len(self._pool) >= SIZES:
                self._pool.pop(next(iter(self._pool)))
            pool = self._pool[size] = []
        for buf in pool:
            # held by the pool's list, `buf` and getrefcount's own argument only: nothing else has it
            if sys.getrefcount(buf) <= 3:
                return buf
        buf = bytearray(size)
        self.made += 1
        if len(pool) < self.keep:
            pool.append(buf)
        return buf

    def forget(self, size: int | None = None) -> None:
        """Let go of the kept buffers of one size (None: all), e.g. when a preview changes size."""
        if size is None:
            self._pool.clear()
        else:
            self._pool.pop(int(size), None)

    def kept_bytes(self) -> int:
        return sum(len(b) for pool in self._pool.values() for b in pool)
