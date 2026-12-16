"""Browser pages in their own process (app/browser_helper.py): a page that takes its time to copy never
freezes SprigCast's window or renderer (the 2026-11-17 heavy run: 280-360 ms each time)."""

import os

import numpy as np

from sprigcast.app import browser_helper
from sprigcast.app.browser_helper import FrameSlot


def test_both_slots_are_found_when_the_reader_sees_a_bigger_block():
    """Windows hands whoever opens a block its size rounded up to whole pages; the maker has the size it asked
    for. The second slot starts where the maker's header says, not at half of what each side sees."""
    import struct

    class Block:
        name = "block"

        def __init__(self, buf):
            self.buf = buf

        def close(self):
            pass

    pixels, exact = 8 * 4, browser_helper.HEADER + 2 * 8 * 4 * 4
    memory = memoryview(bytearray(4096))  # what the reader sees: a whole page
    struct.pack_into("<Q", memory, browser_helper.SLOT_BYTES_AT, pixels * 4)
    writer, reader = FrameSlot(Block(memory[:exact]), owner=False), FrameSlot(Block(memory), owner=False)
    assert writer.capacity == reader.capacity == pixels * 4
    for n in range(4):  # both slots, twice
        pic = (np.arange(4 * 8 * 4, dtype=np.uint8) + n).reshape(4, 8, 4)
        assert writer.write(pic)
        assert (reader.read() == pic).all()
    struct.pack_into("<Q", memory, browser_helper.SLOT_BYTES_AT, 0)  # a block with no size in it: as before
    assert FrameSlot(Block(memory), owner=False).capacity == (4096 - browser_helper.HEADER) // 2


def test_pictures_pass_through_shared_memory_whole():
    owner = FrameSlot.create(f"sprigcast-test-{os.getpid()}", 8 * 4)
    reader = FrameSlot(browser_helper._attach(owner.shm.name), owner=False)
    try:
        assert reader.read() is None  # nothing yet
        a = np.full((4, 8, 4), 7, dtype=np.uint8)
        b = np.arange(2 * 3 * 4, dtype=np.uint8).reshape(2, 3, 4)
        assert owner.write(a)
        got = reader.read()
        assert got.shape == (4, 8, 4) and (got == 7).all()
        assert reader.read() is None  # taken: no repeat
        owner.write(a)
        owner.write(b)  # two pictures before a read: the newest is taken
        got = reader.read()
        assert got.shape == (2, 3, 4) and (got == b).all()
        assert not owner.write(np.zeros((10, 10, 4), dtype=np.uint8))  # bigger than its block: a new one is made
    finally:
        reader.close()
        owner.close()


def test_sampling_where_threads_run_is_windows_only():
    import sys

    from sprigcast.tools.cpuwhere import sample_modules

    if sys.platform != "win32":
        assert sample_modules([1, 2]) == []
