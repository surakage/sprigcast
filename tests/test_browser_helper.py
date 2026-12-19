"""Browser pages in their own process (app/browser_helper.py): a page that takes its time to copy never
freezes SprigCast's window or renderer (the 2026-11-17 heavy run: 280-360 ms each time)."""

import os
import time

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


def test_a_helper_that_ends_at_once_waits_longer_each_time():
    """Maple, build 15: the Mac helper ended 0.2 s after each start and came back every 2 s with no end."""
    from sprigcast.app import browser_helper

    host = object.__new__(browser_helper.RemoteHost)  # only the restart count
    host._quick_ends = 0
    waits = [host._restart_wait(0.2) for _ in range(8)]
    assert waits[:5] == [2.0, 4.0, 8.0, 16.0, 32.0] and waits[-1] == browser_helper.RESTART_MOST_S
    assert host._restart_wait(600.0) == browser_helper.RESTART_AFTER_S  # one that ran a while: back to 2 s
    assert host._restart_wait(0.2) == browser_helper.RESTART_AFTER_S


def test_a_helper_that_keeps_ending_at_start_shows_on_its_pages():
    """Maple, build 15: 146 helper crashes in 4 min, every page blank, and Garden check still said all is well."""
    from sprigcast.app import browser_helper, doctor

    host = object.__new__(browser_helper.RemoteHost)
    host._quick_ends, host._notes, host.proc, host._started_at = 0, {}, None, 0.0
    for _ in range(3):
        host._restart_wait(0.2)
    assert host.page_note("b") == browser_helper.HELPER_DOWN
    host._restart_wait(600.0)
    assert host.page_note("b") == ""
    from pathlib import Path

    assert f'"{browser_helper.HELPER_DOWN}"' in Path(doctor.__file__).read_text(encoding="utf-8")  # one line for all


def test_a_helper_that_keeps_stopping_at_start_goes_on_without_the_sandbox(monkeypatch, tmp_path):
    """(user 2026-12-16 "turn it on") pages run in Chromium's sandbox; one that can't start in it, after 2 tries,
    starts with --no-sandbox, said once in the log, rather than leaving every page blank."""
    from sprigcast.app import browser_helper, cef_pages

    program = tmp_path / "SprigCastPages"
    program.write_text("")
    monkeypatch.setenv("SPRIGCAST_PAGES_HELPER", str(program))
    started = []

    def popen(command, **_kwargs):
        started.append(command)
        raise OSError("not really")

    monkeypatch.setattr(browser_helper.subprocess, "Popen", popen)
    host = browser_helper.RemoteHost()
    try:
        assert host.cef == cef_pages.helper_path()
        host._ensure()
        host._quick_ends = browser_helper.SANDBOX_OFF_AFTER
        host._ensure()
        assert "--no-sandbox" not in started[0] and started[1][-1] == "--no-sandbox"
    finally:
        host.shutdown()


def test_a_helper_that_ran_well_and_slept_forgets_an_earlier_quick_end(monkeypatch):
    """Dew, build 18: the helper crashed at a garden switch, ran 15 min, slept (no pages for 90 s), crashed at the
    next switch, and the sandbox went off: 2 quick ends with good runs between aren't 2 in a row."""
    import threading
    import time

    from sprigcast.app import browser_helper

    host = object.__new__(browser_helper.RemoteHost)
    host._lock, host._wanted, host._linger_timer, host._quick_ends = threading.RLock(), {}, None, 0
    host._restart_wait(0.5)  # the first crash
    assert host._quick_ends == 1
    host.proc = object()
    host._started_at = time.monotonic() - 900.0  # the helper started again and ran 15 min
    host._empty_since = time.monotonic() - browser_helper.LINGER_S - 1
    monkeypatch.setattr(host, "_quit", lambda proc: None, raising=False)
    host._end_if_idle()  # slept: no pages for 90 s
    assert host._quick_ends == 0
    host._restart_wait(0.5)  # the second crash
    assert host._quick_ends < browser_helper.SANDBOX_OFF_AFTER


def test_a_page_fixed_on_its_own_says_so_for_a_while():
    """(user 2026-12-16) pages that fix themselves: SprigCastPages reloads a frozen, crashed or cut-off page and says
    so; the leaf's status (and Garden check) carry it for HEALED_SHOWN_S."""
    from sprigcast.app import browser_helper

    host = object.__new__(browser_helper.RemoteHost)
    host._quick_ends, host._notes, host._healed, host.proc, host._started_at = 0, {}, {}, None, 0.0
    host._lock = __import__("threading").RLock()
    host._on_message({"kind": "healed", "id": "b", "why": "it stopped responding"}, b"")
    assert host.page_note("b") == "Reloaded itself: it stopped responding"
    host._notes["b"] = "Video can't play: format not supported"  # what the page says now comes first
    assert host.page_note("b").startswith("Video can't play")
    del host._notes["b"]
    host._healed["b"] = (time.monotonic() - browser_helper.HEALED_SHOWN_S - 1, "it stopped responding")  # long ago
    assert host.page_note("b") == ""


def test_pages_watch_for_their_internet_coming_back():
    from sprigcast.app import cef_pages

    spec = cef_pages.page_spec({"url": "https://example.com", "width": 800, "height": 600})
    assert any("sprigcast:online-again" in script for script in spec["scripts"])
