"""What nobody needs in SprigCast's first seconds waits until they are over (core/opening.py)."""

import os
import threading
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from sprigcast.core import memory_map, opening


@pytest.fixture(autouse=True)
def _closed(monkeypatch):
    monkeypatch.setattr(opening, "_began", None)
    yield
    opening.over()


def test_nothing_waits_unless_sprigcast_is_opening(monkeypatch):
    assert not opening.on() and not opening.too_soon_for_a_map()
    opening.wait()  # comes straight back
    monkeypatch.setenv("SPRIGCAST_OPEN_ALL_AT_ONCE", "1")
    opening.begin()
    assert not opening.on()


def test_a_helper_waits_for_the_opening_to_end_and_never_past_its_limit(monkeypatch):
    opening.begin()
    done = threading.Event()
    threading.Thread(target=lambda: (opening.wait(), done.set()), daemon=True).start()
    assert not done.wait(0.2)
    opening.over()
    assert done.wait(5)
    opening.begin()
    monkeypatch.setattr(opening, "MOST_S", 0.1)
    at = time.monotonic()
    opening.wait()
    assert time.monotonic() - at < 5 and not opening.on()


def test_no_memory_map_while_sprigcast_opens(monkeypatch):
    maps = []
    monkeypatch.setattr(memory_map, "_weak_pc", lambda: False)
    monkeypatch.setattr(memory_map, "log_memory_map", lambda *a, **k: maps.append(a))
    monkeypatch.setattr(memory_map, "_encoder_logged", -1e9)
    opening.begin()
    memory_map.around_encoder("replay-horizontal")
    opening.over()  # the window rests, but the cameras and encoders are still settling
    memory_map.around_encoder("replay-horizontal")
    assert maps == []
    monkeypatch.setattr(opening, "_began", time.monotonic() - opening.MAPS_AFTER_S - 1)
    memory_map.around_encoder("recording")
    assert len(maps) == 2


def test_a_games_sounds_are_made_after_the_opening_or_when_wanted(monkeypatch):
    pytest.importorskip("numpy")
    from sprigcast import wheel_puzzle_sound as wps

    monkeypatch.setattr(wps, "_SFX", {})
    monkeypatch.setattr(wps, "_warming", [])
    opening.begin()
    wps.warm()
    time.sleep(0.2)
    assert wps._SFX == {}
    wps.wait()  # a Preview wants them now
    assert set(wps._SFX) == set(wps.NAMES)


def test_builds_hidden_strips_wait_and_come_at_once_when_build_is_picked():
    pytest.importorskip("PySide6.QtWidgets")
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    _app = QApplication.instance() or QApplication([])
    from sprigcast.app.sound_card import Sound
    from sprigcast.app.sound_strips import SoundStrips

    strips = SoundStrips(lambda *a: None, lambda *a: None)
    sounds = [Sound(id=f"s{i}", name=f"Sound {i}") for i in range(6)]
    opening.begin()
    strips.show_sound(sounds, {})
    QTest.qWait(50)
    assert not strips.strips  # Live is showing: Build's strips aren't made in the first seconds
    strips.show()
    for _ in range(100):
        if len(strips.strips) == 6:
            break
        QTest.qWait(20)
    assert list(strips.strips) == [s.id for s in sounds]
    strips.close()

    later = SoundStrips(lambda *a: None, lambda *a: None)
    later.show_sound(sounds, {})
    opening.over()
    for _ in range(200):
        if len(later.strips) == 6:
            break
        QTest.qWait(20)
    assert list(later.strips) == [s.id for s in sounds]  # and without Build being opened, once it is over
    later.close()


def test_a_card_still_being_painted_isnt_measured_by_its_start_width():
    """Name Tag, Next Stream, Socials and Word Counter jumped narrow and back 1 to 2 s after every start."""
    np = pytest.importorskip("numpy")
    from sprigcast.app.main_window import measured_sizes
    from sprigcast.core.scene import Canvas, SceneCollection
    from sprigcast.core.source import Source
    from sprigcast.render.engine import Engine

    class Card(Source):
        frame, size, status = None, (640, 120), "ok"

        def video_frame(self):
            return self.frame

    class Pictures(set):
        def put(self, source_id, *_a):
            self.add(source_id)

    engine = Engine(SceneCollection(canvases=[Canvas(id="h", width=64, height=36)]))
    card = Card("card", {})
    engine._sources = {"card": card}

    def report():
        engine._ask_sources(Pictures(), 0.0, {}, engine._sources.items())
        engine._report_sources()
        event = None
        while not engine.events.empty():
            event = engine.events.get()
        return measured_sizes(event)

    assert report() == {}  # painted beside, not there yet: its place stays as it was saved
    card.frame, card.size = np.zeros((120, 692, 4), np.uint8), (692, 120)
    assert report() == {"card": (692, 120)}
    card.frame = None  # (nothing new since)
    assert report() == {"card": (692, 120)}
