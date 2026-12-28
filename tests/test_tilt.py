"""Tilt (effects/tilt.py): a picture leaned, turned and rolled in depth."""

import math

import pytest

from sprigcast import plugin_store
from sprigcast.core.filters import filter_kind, leans, tilted, video_effects, with_item
from sprigcast.core.scene import Filter

pytest.importorskip("PySide6.QtWidgets")


@pytest.fixture
def tilt(tmp_path):
    plugins = tmp_path / "plugins"
    from sprigcast import effects

    assert effects.load("tilt") is None  # built in now (user 2026-12-27)
    yield
    effects.unload("tilt")


def _filter(**settings) -> Filter:
    return Filter(id="f", kind="tilt", name="Tilt", settings=settings)


def test_tilt_does_nothing_until_it_is_loaded():
    from sprigcast import effects

    effects.unload("tilt")  # a window opened by an earlier test loads every built-in filter
    assert filter_kind("tilt") is None
    assert not leans(video_effects([_filter(turn=30)]).tilt)


def test_the_filter_gives_the_drawing_its_lean(tilt):
    kind = filter_kind("tilt")
    assert kind.label == "Tilt" and [f.label for f in kind.fields] == ["Tilt", "Turn", "Roll", "Depth", "Spin"]
    fx = video_effects([_filter(tilt=10, turn=-20, roll=5, depth=70, spin=0.5)])
    assert fx.active and fx.tilt == (10.0, -20.0, 5.0, 70.0, 0.5)
    flat = video_effects([_filter(tilt=0, turn=0, roll=0, depth=80, spin=0)])
    assert not flat.active and not leans(flat.tilt)  # nothing leans: the picture is drawn as ever
    spinning = video_effects([_filter(tilt=0, turn=0, roll=0, spin=1)])
    assert spinning.active and leans(spinning.tilt)
    own = with_item(video_effects([_filter(turn=10)]), video_effects([_filter(turn=45)]))
    assert own.tilt[1] == 45.0  # one item's own lean wins over its source's


def test_a_turned_picture_has_a_near_side_and_a_far_side():
    square = [(0, 0), (100, 0), (0, 100), (100, 100)]
    same = tilted(square, (50, 50), 100, (0, 0, 0, 50, 0), 0.0)
    assert [(round(x, 6), round(y, 6), w) for x, y, w in same] == [(0, 0, 1), (100, 0, 1), (0, 100, 1), (100, 100, 1)]
    tl, tr, bl, br = tilted(square, (50, 50), 100, (0, 40, 0, 50, 0), 0.0)
    assert tl[2] > 1 > tr[2]  # the left side went away, the right side came closer
    assert (br[1] - tr[1]) > (bl[1] - tl[1])  # so the near side is taller
    assert tr[0] - tl[0] < 100  # and the picture is narrower
    assert tl[1] == pytest.approx(100 - bl[1]) and tr[1] == pytest.approx(100 - br[1])  # level about its middle
    no_depth = tilted(square, (50, 50), 100, (0, 40, 0, 0, 0), 0.0)
    assert all(w == 1.0 for _x, _y, w in no_depth)
    assert no_depth[1][0] - no_depth[0][0] == pytest.approx(100 * math.cos(math.radians(40)))
    rolled = tilted(square, (50, 50), 100, (0, 0, 90, 50, 0), 0.0)
    assert (rolled[0][0], rolled[0][1]) == pytest.approx((100, 0))  # a quarter turn flat: the corners change places
    half = tilted(square, (50, 50), 100, (0, 0, 0, 50, 0.25), 2.0)  # a quarter turn a second, two seconds on
    assert half[0][0] == pytest.approx(100) and half[1][0] == pytest.approx(0)  # seen from behind
    edge_on = tilted(square, (50, 50), 100, (0, 90, 0, 100, 0), 0.0)
    assert all(w >= 0.1 for _x, _y, w in edge_on)  # never behind the eye


def test_the_snapshot_carries_the_lean(tilt):
    from sprigcast.render import native_snapshot

    e = native_snapshot.effects_struct(video_effects([_filter(tilt=10, turn=-20, roll=5, depth=70, spin=0.5)]))
    assert (list(e.tilt), e.tilt_depth, e.tilt_spin) == ([10.0, -20.0, 5.0], 70.0, 0.5)


def test_both_engines_agree_on_where_a_leaned_corner_lands():
    """The Direct3D engine does the sum in C++ (compositor.cpp tilt_point); this is that sum, step for step."""
    def engine(corner, cx, cy, size, t, seconds):
        ax, ay, az = t[0] * math.pi / 180, t[1] * math.pi / 180 + 2 * math.pi * t[4] * seconds, t[2] * math.pi / 180
        away = max(1.0, size) * 100.0 / t[3] if t[3] > 0.01 else 0.0
        x, y = corner[0] - cx, corner[1] - cy
        z = y * math.sin(ax)
        y = y * math.cos(ax)
        tx = x * math.cos(ay) + z * math.sin(ay)
        z = z * math.cos(ay) - x * math.sin(ay)
        x = tx * math.cos(az) - y * math.sin(az)
        y = tx * math.sin(az) + y * math.cos(az)
        depth = max(0.1, 1.0 + z / away) if away > 0 else 1.0
        return cx + x / depth, cy + y / depth, depth

    lean = (25.0, -40.0, 15.0, 65.0, 0.3)
    for corner in ((3, 9), (120, 9), (3, 77), (120, 77)):
        assert tilted([corner], (60, 40), 117, lean, 1.7)[0] == pytest.approx(engine(corner, 60, 40, 117, lean, 1.7))


def test_before_and_after_leave_a_leaned_picture_room():
    """Filters window: with Tilt in the draft both pictures are drawn smaller, so the near side isn't cut."""
    from sprigcast.app.filters_dialog import LEAN_ROOM, EngineGrab
    from sprigcast.core.scene import Canvas, Filter, SceneCollection, SourceConfig

    class FakeEngine:
        native_scene = False

        def __init__(self):
            self.grabs = []

        def grab_source(self, source_id, callback, raw=False, limit=1920, filters=None, room=1.0):
            self.grabs.append((raw, room))

    col = SceneCollection(canvases=[Canvas(id="horizontal", name="Horizontal", width=1920, height=1080)],
                          sources=[SourceConfig(id="cam", kind="camera", name="Cam")])
    engine = FakeEngine()
    grab = EngineGrab(engine, col)
    lean = [Filter(id="t", kind="tilt", name="Tilt", settings={"turn": 25})]
    grab("cam", lambda _p: None, False, 480, filters=lean)
    grab("cam", lambda _p: None, True, 480)  # Before: the same room, so the two halves line up
    grab("cam", lambda _p: None, False, 480, filters=[])
    assert engine.grabs == [(False, LEAN_ROOM), (True, LEAN_ROOM), (False, 1.0)]
