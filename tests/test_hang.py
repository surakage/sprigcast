"""Hang (effects/hang.py): flip a game sideways or hang it upside down, for a while or until let go."""

import time

import numpy as np
import pytest

from sprigcast import plugin_hooks
from sprigcast.control.native import ApiError, NativeApi
from sprigcast.core.filters import filter_kind, leans, tilted, video_effects
from sprigcast.core.scene import Canvas, Filter, Scene, SceneCollection, SceneItem, SourceConfig

pytest.importorskip("PySide6.QtWidgets")

from test_control_api import FakeHost, _collection, _wait  # noqa: E402
from test_store_effects import added, app  # noqa: E402,F401


def _hang(how="upside_down", **more) -> Filter:
    return Filter(id="h", kind="hang", name="Hang", settings={"how": how, **more})


def _corners(fx):
    square = [(0, 0), (100, 0), (0, 100), (100, 100)]
    return [(round(x, 6) + 0.0, round(y, 6) + 0.0) for x, y, _w in tilted(square, (50, 50), 100, fx.tilt, 0.0)]


def test_unloaded_a_saved_hang_does_nothing():
    from sprigcast import effects

    effects.unload("hang")  # a window opened by an earlier test loads every built-in filter
    assert filter_kind("hang") is None
    assert not video_effects([_hang()]).active


def test_each_way_flips_the_picture_flat(added):
    added("hang")
    kind = filter_kind("hang")
    assert kind.label == "Flip" and [f.label for f in kind.fields] == ["How", "Flip Back After"]
    assert [label for _v, label in kind.fields[0].choices] == ["Flip Sideways", "Hang Upside Down", "Both"]
    tl, tr, bl, br = (0.0, 0.0), (100.0, 0.0), (0.0, 100.0), (100.0, 100.0)
    sideways = video_effects([_hang("sideways")])
    assert sideways.active and _corners(sideways) == [tr, tl, br, bl]  # left is right
    upside = video_effects([_hang("upside_down")])
    assert _corners(upside) == [bl, br, tl, tr]  # top is bottom
    both = video_effects([_hang("both")])
    assert _corners(both) == [br, bl, tr, tl]
    assert all(w == 1.0 for *_xy, w in tilted([(0, 0)], (50, 50), 100, upside.tilt, 0.0))  # flat: no depth


def test_a_tilt_on_the_same_picture_still_leans_it(added):
    added("hang")
    added("tilt")
    lean = Filter(id="t", kind="tilt", name="Tilt", settings={"tilt": 0, "turn": 20, "roll": 0, "depth": 60})
    for order in ([lean, _hang("sideways")], [_hang("sideways"), lean]):
        fx = video_effects(order)
        assert fx.tilt == (0.0, 200.0, 0.0, 60.0, 0.0) and leans(fx.tilt)
    off = video_effects([lean, Filter(id="h", kind="hang", name="Hang", enabled=False, settings={"how": "both"})])
    assert off.tilt == (0.0, 20.0, 0.0, 60.0, 0.0)


def test_apps_hang_a_sprig_everywhere_and_it_flips_back(added, app):
    added("hang")
    api = NativeApi(FakeHost(_collection()))
    assert "hang.start" in api.all_actions()
    out = api.run("hang.start", {"sprig": "Frame", "how": "sideways", "seconds": 10})
    assert sorted(out["hanging"]) == ["Frame", "Frame"] and out["how"] == "sideways" and out["seconds"] == 10.0
    for sid in ("frame-h", "frame-v"):
        flt = plugin_hooks.find_filter(api.col.source(sid), "hang")
        assert flt.enabled and flt.settings["how"] == "sideways"
        assert time.time() + 9 < flt.settings["until"] < time.time() + 11
    assert api.run("hang.stop", {"sprig": "Frame"})["was"] == ["Frame", "Frame"]
    assert not video_effects(api.col.source("frame-h").filters).active

    api.run("hang.toggle", {"source": "Cam"})  # until toggled back, its usual way
    cam = plugin_hooks.find_filter(api.col.source("cam"), "hang")
    assert cam.enabled and cam.settings["how"] == "upside_down" and cam.settings["until"] == 0
    api.run("hang.toggle", {"source": "Cam"})
    assert not cam.enabled

    api.run("hang.start", {"source": "Cam", "seconds": 0.05})
    _wait(app, lambda: not plugin_hooks.find_filter(api.col.source("cam"), "hang").enabled, 2.0)

    for bad in ({"sprig": "Frame", "how": "left"}, {"sprig": "Frame", "seconds": 601}, {}):
        with pytest.raises(ApiError):
            api.run("hang.start", bad)


def test_a_hang_left_on_when_sprigcast_closed_has_run_out(added):
    added("hang")
    assert not video_effects([_hang(until=time.time() - 60)]).active
    assert video_effects([_hang(until=0)]).active  # switched on by hand: hangs until switched off


def test_hang_hotkeys_and_right_click(added):
    from sprigcast.app import hotkeys

    added("hang")
    col = _collection()
    actions = dict(hotkeys.actions(col))
    assert actions["plugin:hang:sprig:p-frame:sideways"] == "Flip Frame sideways"
    assert actions["plugin:hang:sprig:p-frame:upside_down"] == "Hang Frame upside down"
    api = NativeApi(FakeHost(col))
    assert plugin_hooks.run_hotkey(api, "plugin:hang:sprig:p-frame:sideways")
    flt = plugin_hooks.find_filter(col.source("frame-h"), "hang")
    assert flt.enabled and flt.settings["how"] == "sideways"


@pytest.fixture
def compositor():
    from sprigcast.render.compositor import Compositor

    try:
        comp = Compositor()
    except Exception as exc:
        pytest.skip(f"no OpenGL context: {exc}")
    yield comp
    comp.release()


def test_the_drawn_picture_is_flipped(compositor, added):
    """Quarters red, green, blue and white: each way puts them where the flip says."""
    added("hang")
    col = SceneCollection(canvases=[Canvas(id="h", width=64, height=36)],
                          sources=[SourceConfig(id="game", kind="color", name="Game")],
                          scenes=[Scene(id="s", name="Main", canvas="h", items=[SceneItem(source="game")])],
                          active_scenes={"h": "s"})
    frame = np.zeros((36, 64, 4), np.uint8)
    frame[:18, :32], frame[:18, 32:] = (255, 0, 0, 255), (0, 255, 0, 255)
    frame[18:, :32], frame[18:, 32:] = (0, 0, 255, 255), (255, 255, 255, 255)
    compositor.upload("game", frame)

    def corners(how):
        compositor.effects = {"game": video_effects([_hang(how)])} if how else {}
        compositor.render(col.canvases[0], col.scenes[0], {"game": (64, 36)})
        img = np.frombuffer(compositor.read("h"), dtype=np.uint8).reshape(36, 64, 4)
        names = {(255, 0, 0): "red", (0, 255, 0): "green", (0, 0, 255): "blue", (255, 255, 255): "white"}
        return [names.get(tuple(int(v) for v in img[y, x][:3]), "?") for y, x in ((8, 8), (8, 56), (28, 8), (28, 56))]

    assert corners(None) == ["red", "green", "blue", "white"]
    assert corners("sideways") == ["green", "red", "white", "blue"]
    assert corners("upside_down") == ["blue", "white", "red", "green"]
    assert corners("both") == ["white", "blue", "green", "red"]
