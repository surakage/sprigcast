"""Web pages and the native engine's card: the shared memory block's "on the card" mark (read by the engine,
tests/test_native_page_texture.py on Windows) and the card reaching SprigCastPages (Chromium's adapter)."""

from __future__ import annotations

import os
import uuid
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np  # noqa: E402

from sprigcast.app import browser_helper, cef_pages  # noqa: E402
from sprigcast.app.browser_helper import FrameSlot, RemoteHost  # noqa: E402
from sprigcast.sources import browser  # noqa: E402


def test_a_picture_on_the_card_says_so_in_the_block_and_isnt_read_from_memory():
    slot = FrameSlot.create(f"sprigcast-test-{uuid.uuid4().hex[:8]}", 4 * 4)
    try:
        assert not slot.on_card()
        slot.mark_on_card(4, 4, 3)
        assert slot.on_card() and slot.painted()  # a new picture (the first paint counts)
        assert slot.read() is None  # nothing in memory to take
        slot.write(np.full((4, 4, 4), 9, np.uint8))  # back in a slot
        assert not slot.on_card() and slot.read()[0, 0, 0] == 9
    finally:
        slot.close()


def test_the_engines_card_goes_to_the_pages_program_it_starts(monkeypatch):
    host = RemoteHost()
    host.cef, host.command = Path("SprigCastPages"), None
    host._send = lambda message: None
    cards, started = [], []

    class Proc:
        pid, stdin, stdout = 1, None, None

        def poll(self):
            return None

    monkeypatch.setattr(cef_pages, "command", lambda path, card: cards.append(card) or [str(path)])
    monkeypatch.setattr(browser_helper.subprocess, "Popen", lambda *a, **k: started.append(a[0]) or Proc())
    monkeypatch.setattr(browser_helper.threading.Thread, "start", lambda self: None)  # no pipe reader
    try:
        assert host._ensure() and cards == [None]  # no engine yet: Chromium picks the card
        host.proc = None
        host.use_card((1234, -5))  # nothing running: only remembered
        assert host._ensure() and cards[-1] == (1234, -5)
        host.use_card((1234, -5))  # the same card again: nothing to do
        assert len(started) == 2
    finally:
        host.proc = None
        host.shutdown()


def test_use_card_reaches_the_host_and_a_host_without_it_is_fine(monkeypatch):
    seen = []
    monkeypatch.setattr(browser, "_host", SimpleNamespace(use_card=seen.append))
    browser.use_card((1, 2))
    assert seen == [(1, 2)]
    monkeypatch.setattr(browser, "_host", SimpleNamespace())
    browser.use_card((1, 2))  # a host without it: nothing happens
    monkeypatch.setattr(browser, "_host", SimpleNamespace(use_card=lambda luid: 1 / 0))
    browser.use_card((1, 2))  # pages carry on; nothing breaks
