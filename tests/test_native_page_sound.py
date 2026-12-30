"""A web page's sound goes straight into the engine's mixer (app/page_sound.py feed, NativeMixer._page)."""

from __future__ import annotations

import time

import numpy as np
import pytest
from test_native_media import player_lib  # noqa: F401 (builds or finds the engine's media library)

from sprigcast.app.page_sound import PageSound
from sprigcast.audio.mixer import BLOCK
from sprigcast.audio.native_mixer import NativeMixer
from sprigcast.audio import peek

pytestmark = pytest.mark.usefixtures("player_lib")
PIECE = 2048


class Page:
    id = name = "page"
    kind, gain, settings, audio_chain = "browser", 1.0, {}, None

    def __init__(self):
        self.sound, self.reads = PageSound(), 0
        self.settings = {}

    def page_sound(self):
        return self.sound

    def read_block(self, n):
        self.reads += 1
        return self.sound.read(n)


@pytest.fixture
def running():
    made = []

    def make(page):
        mixer = NativeMixer(lambda levels: None)
        mixer.set_sources([page])
        got = []
        mixer.add_tap(lambda block: got.append(np.array(block)))
        mixer.start()
        made.append(mixer)
        return mixer, got

    yield make
    for mixer in made:
        mixer.stop()


def _until(done, seconds=5.0):
    until = time.monotonic() + seconds
    while not done() and time.monotonic() < until:
        time.sleep(0.005)
    assert done()


def _play(sound, seconds, late=()):
    """The page's program: a piece every 43 ms (``late``: those that come 80 ms after their time)."""
    began, at = time.monotonic(), 0
    for n in range(int(seconds * 48000 / PIECE)):
        due = began + n * PIECE / 48000 + (0.08 if n in late else 0.0)
        time.sleep(max(0.0, due - time.monotonic()))
        wave = 0.3 * np.sin(2 * np.pi * 440 * np.arange(at, at + PIECE) / 48000) + 0.5
        sound.write(np.repeat(wave[:, None], 2, 1).astype(np.float32))
        at += PIECE


def test_a_page_feeds_the_engine_and_late_pieces_are_no_gap(running):
    page = Page()
    mixer, got = running(page)
    _until(lambda: page.sound.fed)
    reads = page.reads
    for attempt in range(3):  # (a busy computer can hold this test's own page up for longer than any cushion)
        del got[:]
        _play(page.sound, 2.0, late={12, 25})
        _until(lambda: got and got[-1][-1, 0] == 0.0 and any(b.any() for b in got))
        _until(lambda: page.sound._quiet)
        heard = np.concatenate(got)[:, 0]
        loud = np.flatnonzero(heard > 0.1)
        inside = heard[loud[0]:loud[-1] + 1]
        if inside.min() > 0.1:
            break
    assert page.reads == reads  # Python's sound thread read nothing
    assert inside.min() > 0.1  # one unbroken stretch
    assert abs(len(inside) - int(2.0 * 48000 / PIECE) * PIECE) < 200


def test_silence_is_the_engines_and_the_next_sound_starts_whole(running):
    page = Page()
    mixer, got = running(page)
    _until(lambda: page.sound._quiet)
    pushed = []
    push = mixer._engine.push
    mixer._engine.push = lambda *a: (pushed.append(1), push(*a))
    for _ in range(5):
        page.sound.write(np.zeros((PIECE, 2), np.float32))
    assert not pushed
    _play(page.sound, 0.3)
    _until(lambda: any(b.max() > 0.1 for b in got))
    first = next(b for b in got if b.max() > 0.1)[:, 0]
    assert first[np.flatnonzero(first)[0]:].min() > 0.1  # no silence cut into it


def test_filters_of_pythons_or_the_filters_window_bring_it_back(running, monkeypatch):
    page = Page()
    running(page)
    _until(lambda: page.sound.fed)

    class Chain:
        filters = [object()]

        def process(self, block):
            return block

    monkeypatch.setitem(peek.WATCHERS, "page", [lambda block: None])
    _until(lambda: not page.sound.fed)
    _until(lambda: page.reads > 3)
    peek.WATCHERS.pop("page")
    _until(lambda: page.sound.fed)
    new = PageSound()  # the page was opened again
    old, page.sound = page.sound, new
    _until(lambda: new.fed and not old.fed)


def test_off_switch_and_a_closed_mixer(running, monkeypatch):
    page = Page()
    mixer, _got = running(page)
    _until(lambda: page.sound.fed)
    mixer.stop()
    assert not page.sound.fed
    page.sound.write(np.ones((PIECE * 2, 2), np.float32))
    assert page.sound.read(BLOCK).any()  # whoever mixes next reads it as before
    monkeypatch.setenv("SPRIGCAST_PAGE_SOUND_READ", "1")
    page = Page()
    running(page)
    _until(lambda: page.reads > 3)
    assert not page.sound.fed


def test_a_refused_piece_is_kept_and_read():
    sound = PageSound()

    def closed(_samples):
        raise RuntimeError("the mixer is closed")

    sound.feed((closed, lambda: True))
    sound.write(np.ones((PIECE * 2, 2), np.float32))
    assert not sound.fed and sound.read(BLOCK).any()
