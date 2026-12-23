"""Python's compositor beside the native engine opens the graphics card only when it has something to draw
(render/compositor.py LateCompositor), and then has every picture it was handed before."""

import time

import numpy as np
import pytest

from sprigcast import sprigcore
from sprigcast.core.scene import Canvas, Scene, SceneCollection, SceneItem, SourceConfig
from sprigcast.render import compositor as compositor_module
from sprigcast.render.compositor import Compositor, GraphicsError, LateCompositor
from sprigcast.render.engine import Engine

CANVAS = Canvas(id="h", width=64, height=36, fps=30)
SCENE = Scene(id="a", name="Main", canvas="h", items=[SceneItem(source="bg")])


@pytest.fixture
def opengl():
    try:
        Compositor().release()
    except Exception as exc:  # no OpenGL here
        pytest.skip(f"no OpenGL: {exc}")


def _picture():
    picture = np.zeros((36, 64, 4), np.uint8)
    picture[..., 0], picture[:, 32:, 1], picture[..., 3] = 200, 90, 255
    return picture


def test_nothing_opens_the_card_until_something_is_drawn(monkeypatch):
    monkeypatch.setattr(compositor_module, "create_context", lambda: pytest.fail("the card was opened"))
    late = LateCompositor()
    late.upload("bg", _picture())
    late.upload("gone", _picture())
    late.forget("gone")
    late.effects, late.time = {}, 1.0
    late.hold_items({})
    late.let_go_held({})
    late.prune()
    late.free_some()
    assert set(late.textures) == {"bg"} and not late.opened
    assert Engine._gpu_wait(late) is None and Engine._graphics_reset(late) is False
    late.release()
    assert not late.opened


def test_the_first_drawing_has_the_pictures_handed_over_before(opengl):
    late, sizes = LateCompositor(), {"bg": (64, 36)}
    try:
        late.upload("bg", _picture(), "RGBA", (64, 36))
        late.render(CANVAS, SCENE, sizes)
        drawn = late.read("h")
        assert late.opened
        late.upload("bg", _picture()[:, ::-1].copy(), "RGBA", (64, 36))  # and goes on like any other
        late.render(CANVAS, SCENE, sizes)
        turned = late.read("h")
    finally:
        late.release()
    ready = Compositor()  # (after the other: one context at a time on a thread)
    try:
        ready.upload("bg", _picture(), "RGBA", (64, 36))
        ready.render(CANVAS, SCENE, sizes)
        assert drawn == ready.read("h") and turned != drawn
    finally:
        ready.release()


def test_a_newer_picture_with_the_engine_lets_the_first_one_go():
    late = LateCompositor()
    late.upload("bg", _picture())
    late.newer_waits("bg")
    late.newer_waits("unknown")
    assert late.textures["bg"].frame is None  # still said to have a picture: a switch waits on that


def test_a_card_that_wont_open_isnt_asked_every_frame(monkeypatch):
    asked = []

    def refuse():
        asked.append(1)
        raise GraphicsError("no driver")

    monkeypatch.setattr(compositor_module, "create_context", refuse)
    late = LateCompositor()
    for _ in range(3):
        with pytest.raises(GraphicsError):
            late.render(CANVAS, SCENE, {})
    assert len(asked) == 1 and not late.opened
    with pytest.raises(AttributeError):
        _ = late.no_such_thing
    late.release()


@pytest.mark.parametrize("at_start", [False, True])
def test_python_takes_over_when_the_native_engine_fails(opengl, monkeypatch, at_start):
    monkeypatch.setenv("SPRIGCAST_ENGINE", "native")
    if at_start:
        monkeypatch.setenv("SPRIGCAST_BACKUP_ENGINE_AT_START", "1")
    else:
        monkeypatch.delenv("SPRIGCAST_BACKUP_ENGINE_AT_START", raising=False)
    if not sprigcore.use_native():
        pytest.skip("no native engine here")
    made = []
    real = Engine._new_compositor
    monkeypatch.setattr(Engine, "_new_compositor", lambda self: made.append(real(self)) or made[-1])
    engine = Engine(SceneCollection(
        canvases=[CANVAS], scenes=[SCENE], active_scenes={"h": "a"},
        sources=[SourceConfig(id="bg", kind="color", name="Background", settings={"color": "#336699"})]))

    def shown(since):
        until = time.monotonic() + 15
        while time.monotonic() < until:
            frame = engine.frames["h"].take()
            if frame is not None and frame.time > since:
                pixel = tuple(np.frombuffer(frame.data, np.uint8)[:3])
                if pixel == (0x33, 0x66, 0x99):
                    return True
            time.sleep(0.02)
        return False

    engine.start()
    try:
        assert shown(0.0)
        assert getattr(made[0], "opened", True) is at_start
        engine._native.failed = True  # what a fault or a stuck frame leaves (native_bridge)
        # The color sent its picture once, before the card was open: Python must still have it.
        assert shown(time.perf_counter()) and getattr(made[0], "opened", True)
        assert len(made) == 1
    finally:
        engine.stop()
