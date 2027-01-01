"""The native engine starts again by itself after it stopped (render/native_again.py, Engine._engine_again)."""

import threading
import time
from types import SimpleNamespace

import numpy as np
import pytest

from sprigcast import sprigcore
from sprigcast.core.scene import Canvas, Scene, SceneCollection, SceneItem, SourceConfig
from sprigcast.render import gpu_share, native_again, native_bridge
from sprigcast.render.engine import Engine
from sprigcast.render.pictures import Pictures


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    monkeypatch.setattr(native_again, "SETTLE_S", 0.0)
    monkeypatch.setattr(sprigcore, "_engine_failed", "")
    monkeypatch.setenv("SPRIGCAST_NO_REST", "1")
    yield
    gpu_share.set_native(None)


class Native:
    """Stands in for NativeCanvases: fail() is the real one's."""

    fail = native_bridge.NativeCanvases.fail
    fps = 60
    why = ""
    on_stop = None

    def __init__(self):
        self.failed, self.closed, self.uploads = False, False, {}
        self.engine = SimpleNamespace(memory_note=lambda: "", set_rate=lambda *a: None)

    def _unlink_all(self):
        pass

    def close(self, settle=0.0):
        self.closed = True

    def upload(self, source_id, frame, order, size):
        self.uploads[source_id] = frame


class Source:
    kind, asleep, engine_player, size, idle = "image", False, None, (4, 4), False

    def __init__(self, source_id):
        self.id = source_id


def _engine(monkeypatch, make):
    monkeypatch.setattr(native_again, "_make", make)
    col = SceneCollection(canvases=[Canvas(id="h", width=64, height=36)],
                          sources=[SourceConfig(id="pic", name="p", kind="color")],
                          scenes=[Scene(id="a", name="A", canvas="h", items=[SceneItem(source="pic")])],
                          active_scenes={"h": "a"})
    engine = Engine(col)
    monkeypatch.setattr(engine, "_sync_sources", lambda pictures, *_: None)
    engine._sources = {"pic": Source("pic"), "once": Source("once"), "live": Source("live")}
    first = Native()
    engine._use_native(first)
    return engine, first


def _until(engine, pictures, done):
    until = time.monotonic() + 5
    while time.monotonic() < until and not done():
        engine._again is not None and engine._engine_again(pictures, time.perf_counter())
        time.sleep(0.005)
    assert done()


def test_a_stopped_engine_is_replaced_with_every_picture(monkeypatch):
    made = []
    engine, first = _engine(monkeypatch, lambda col: made.append(Native()) or made[-1])
    picture = np.zeros((4, 4, 4), np.uint8)
    lost = []
    recording = SimpleNamespace(writer=SimpleNamespace(on_card=True), card_lost=lambda why, back: lost.append((why, back)))

    class Tap:
        writer = recording.writer
        card_lost = staticmethod(lambda why, back: lost.append((why, back)))

        def take(self, frame):
            pass

    engine._taps["h"] = [(Tap().take, (64, 36))]
    retired = []
    monkeypatch.setattr(engine, "_retire", lambda source: retired.append(source.id))
    pictures = Pictures()
    pictures.put("pic", picture, "BGRA", None)
    pictures.seen("once")
    pictures.seen("live")
    now = time.perf_counter()
    engine._painting["live"] = now  # it sends pictures all the time: the next one is on its way
    first.fail("it stopped after repeated faults")
    assert first.failed and engine._again is not None
    _until(engine, pictures, lambda: engine._again is None)
    assert engine._native is made[0] and first.closed and not made[0].failed
    assert made[0].uploads == {"pic": picture} or made[0].uploads["pic"] is picture
    assert retired == ["once"]  # only the card had its picture: opened again, it sends it again
    assert len(lost) == 1  # its encoder is on the last engine's device
    assert gpu_share._native is made[0] and sprigcore._engine_failed == ""  # nothing to say


def test_it_goes_on_trying_with_longer_waits(monkeypatch):
    engine, first = _engine(monkeypatch, lambda col: Native())
    waits = []
    real = native_again.Again.__init__

    def noted(self, old, collection, before, why, make=None):
        waits.append(native_again.WAITS_S[min(before, len(native_again.WAITS_S) - 1)])
        real(self, old, collection, 0, why, make)

    monkeypatch.setattr(native_again.Again, "__init__", noted)
    for _ in range(7):
        engine._native.fail("it stopped after repeated faults")
        _until(engine, Pictures(), lambda: engine._again is None)
        assert not engine._native.failed
    assert waits == [0.0, 3.0, 10.0, 30.0, 60.0, 60.0, 60.0] and sprigcore._engine_failed == ""


def test_a_long_wait_or_a_failed_start_is_said_in_the_window(monkeypatch):
    def make(col):
        raise sprigcore.NativeError("no device")

    engine, first = _engine(monkeypatch, make)
    monkeypatch.setattr(native_again, "WAITS_S", (0.0, 30.0))
    first.fail("it stopped after repeated faults")
    _until(engine, Pictures(), lambda: sprigcore._engine_failed)
    assert sprigcore.engine_warning() == "The picture stopped. SprigCast is starting it again"
    monkeypatch.setenv("SPRIGCAST_NO_ENGINE_RESTART", "1")
    engine._again.drop()
    engine._again = None
    first.failed = False
    first.fail("it stopped after repeated faults")
    assert engine._again is None and sprigcore.engine_warning() == "The picture stopped. Restart SprigCast to bring it back"


def test_an_engine_that_wont_start_is_tried_again(monkeypatch):
    tries = []

    def make(col):
        tries.append(1)
        if len(tries) < 3:
            raise sprigcore.NativeError("no device")
        return Native()

    engine, first = _engine(monkeypatch, make)
    monkeypatch.setattr(native_again, "WAITS_S", (0.0,) * 3)
    pictures = Pictures()
    pictures.put("pic", np.zeros((4, 4, 4), np.uint8), "BGRA", None)
    first.fail("it stopped after repeated faults")
    _until(engine, pictures, lambda: engine._again is None)
    assert len(tries) == 3 and engine._native is not first and "pic" in engine._native.uploads


def test_a_third_stuck_engine_is_replaced_once_a_stuck_frame_has_ended(monkeypatch):
    """GitHub's Intel Mac, 2026-12-31: the third one was never closed, so it went on drawing for nobody, and the picture
    stayed away for good."""
    left = [2]  # two are left behind, their frames still not ended
    monkeypatch.setattr(sprigcore, "engines_left_behind", lambda: left[0])
    monkeypatch.setattr(native_again, "ROOM_LOOK_S", 0.01)
    monkeypatch.setattr(Native, "close", lambda self, settle=0.0: (setattr(self, "closed", True), left.__setitem__(0, 3)))
    engine, third = _engine(monkeypatch, lambda col: Native())
    third.fail("a frame has been stuck for 10 s")
    _until(engine, Pictures(), lambda: third.closed)
    time.sleep(0.1)
    engine._engine_again(Pictures(), time.perf_counter())
    assert engine._native is third and engine._again is not None
    assert sprigcore.engine_warning() == "The picture stopped. Restart SprigCast to bring it back"
    left[0] = 2
    _until(engine, Pictures(), lambda: engine._again is None)
    assert engine._native is not third and sprigcore.engine_warning() == ""


def test_the_off_switch(monkeypatch):
    assert native_again.allowed()
    monkeypatch.setenv("SPRIGCAST_NO_ENGINE_RESTART", "1")
    assert not native_again.allowed()


@pytest.mark.skipif(not sprigcore.available() or sprigcore.engines_left_behind() is None, reason="the engine isn't built here")
def test_an_engine_left_behind_is_freed_once_its_frame_ends():
    try:
        stuck = sprigcore.Engine()
    except sprigcore.NativeError as exc:
        pytest.skip(str(exc))
    stuck.set_canvas(0, 64, 36)
    time.sleep(0.3)
    before = sprigcore.engines_left_behind()
    stuck.debug_fault(5)  # its next frame takes 8 s
    time.sleep(0.2)
    began = time.monotonic()
    stuck.close()
    assert 4 < time.monotonic() - began < 7.5 and sprigcore.engines_left_behind() == before + 1
    until = time.monotonic() + 30
    while sprigcore.engines_left_behind() > before and time.monotonic() < until:
        time.sleep(0.05)
    assert sprigcore.engines_left_behind() == before


def test_closing_sprigcast_while_it_starts_closes_the_new_engine_too():
    go, made = threading.Event(), Native()
    again = native_again.Again(None, None, 0, "it stopped", make=lambda col: go.wait(5) and made)
    again.drop()
    go.set()
    again._thread.join(5)
    assert made.closed and again.native is None


@pytest.mark.skipif(not sprigcore.available(), reason="the engine isn't built here")
def test_the_real_engine_comes_back_with_the_same_picture(monkeypatch):
    monkeypatch.setenv("SPRIGCAST_ENGINE", "native")
    col = SceneCollection(
        canvases=[Canvas(id="h", width=64, height=36, fps=30)],
        sources=[SourceConfig(id="pic", name="p", kind="color", settings={"width": 30, "height": 20, "color": "#ff3080c0"})],
        scenes=[Scene(id="a", name="A", canvas="h", items=[SceneItem(source="pic", x=4, y=2)])],
        active_scenes={"h": "a"})
    engine = Engine(col)
    engine.previews = frozenset({"h"})

    def picture(after=0.0):
        until = time.monotonic() + 60
        while time.monotonic() < until:
            frame = engine.frames["h"].take()
            if frame is not None and frame.time > after and any(bytes(frame.data)):
                return bytes(frame.data)
            time.sleep(0.02)
        return None

    engine.start()
    try:
        before = picture()
        first = engine._native
        if first is None:
            pytest.skip("this computer has no graphics device for the engine")
        until = time.monotonic() + 60
        while engine._native is first and time.monotonic() < until:
            if not first.failed:
                try:
                    first.engine.debug_fault(1)
                except sprigcore.NativeError:
                    pass
            time.sleep(0.05)
        assert engine._native is not first and not engine._native.failed
        assert before is not None and picture(time.perf_counter()) == before
        assert sprigcore._engine_failed == ""
    finally:
        engine.stop()
