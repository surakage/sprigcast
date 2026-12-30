"""The window's thread never waits for a critter's film (Mike, build 11 live: 3.6 s in Critter Catch's sample)."""

import threading
import time

import pytest


@pytest.fixture
def qapp():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


@pytest.fixture
def slow_film(monkeypatch):
    """Films that aren't read until let go."""
    from sprigcast import critter_stage

    go = threading.Event()
    real = critter_stage.Film._read

    def read(self):
        go.wait(20)
        real(self)

    monkeypatch.setattr(critter_stage.Film, "_read", read)
    monkeypatch.setattr(critter_stage, "WAIT_S", 20.0)  # (a busy test computer)
    critter_stage.rest()
    yield go
    go.set()
    critter_stage.rest()


def _catch():
    from pathlib import Path

    import sprigcast
    from sprigcast.core.source import source_class
    from sprigcast.plugins import load_plugin_file

    if source_class("critter_catch") is None:
        load_plugin_file(Path(sprigcast.__file__).parent / "store" / "critter_catch.py")
    return source_class("critter_catch")


def _read_it(go):
    from sprigcast import critter_stage

    go.set()
    deadline = time.monotonic() + 20
    while not all(f.done for f in list(critter_stage._FILMS.values())) and time.monotonic() < deadline:
        time.sleep(0.02)


def test_builds_sample_is_painted_at_once_and_again_once_its_film_is_read(qapp, slow_film):
    from sprigcast.app import main_window
    from sprigcast.app.source_preview import sample_waiting

    cls = _catch()
    main_window.sample_image("critter_catch", {})  # (its fonts and pictures, read once)
    began = time.perf_counter()
    first = main_window.sample_image("critter_catch", {})
    assert time.perf_counter() - began < 5.0  # (waiting would be 20 s here)
    assert first is not None and sample_waiting(cls)  # not kept
    _read_it(slow_film)
    second = main_window.sample_image("critter_catch", {})
    assert second is not None and not sample_waiting(cls) and second != first  # the film's own picture now


def test_the_settings_preview_doesnt_wait_but_a_picture_painted_once_does(qapp, slow_film):
    from sprigcast.app import source_preview

    cls = _catch()
    grab = source_preview.SampleGrab(cls)
    grab.show(dict(cls.defaults))
    grab("x", lambda _p: None, False, 0)
    assert grab._key is None  # painted again on the next look
    threading.Timer(0.2, slow_film.set).start()
    kept = source_preview.sample_qimage(cls, dict(cls.defaults))  # Before and After: once, with the film
    grab("x", lambda _p: None, False, 0)
    assert kept is not None and grab._key is not None


def test_other_threads_wait_for_the_film_as_before(slow_film):
    from sprigcast import critter_stage
    from sprigcast.core import hurry

    film, got = critter_stage.film("moplet"), []

    def draw():
        with hurry.unwaiting():
            got.append(film.at(next(iter(film.first)), 0))

    t = threading.Thread(target=draw)
    t.start()
    time.sleep(0.1)
    slow_film.set()
    t.join(10)
    assert got and got[0] is not None and not hurry.was_missed()
