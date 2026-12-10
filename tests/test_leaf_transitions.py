"""Show Transition / Hide Transition on leaves (user 2026-12-09): basic ones only (Fade, Slide, Swipe)."""

import pytest

from sprigcast.core.scene import (Canvas, LeafTransition, Scene, SceneCollection, SceneItem, SourceConfig,
                                  SprigState)


def _collection(show=None, hide=None):
    return SceneCollection(
        canvases=[Canvas(id="h", width=64, height=36)],
        sources=[
            SourceConfig(id="frame", kind="color", name="Frame", settings={"color": "#ff0000ff", "width": 8, "height": 8}),
            SourceConfig(id="alert", kind="color", name="Alert", settings={"color": "#0000ffff", "width": 8, "height": 8}),
            SourceConfig(id="cam", kind="scene", name="Cam frame", settings={"scene": "p-cam"}),
        ],
        scenes=[
            Scene(id="show", name="Gaming", canvas="h", items=[SceneItem(source="cam")]),
            Scene(id="p-cam", name="Cam frame", canvas="h", kind="part",
                  items=[SceneItem(source="frame"),
                         SceneItem(source="alert", x=10, y=4, show_transition=show, hide_transition=hide)],
                  states=[SprigState(name="Quiet", hide=["alert"]), SprigState(name="Alert showing")]),
        ],
        active_scenes={"h": "show"},
    )


class FakeCompositor:
    def __init__(self):
        self.drawn = []

    def render_part(self, key, size, scene, sizes, fades=None):
        self.drawn.append(({i.source: i for i in scene.items if i.visible}, fades))
        return key

    def read(self, key):
        return b""


@pytest.fixture
def run(monkeypatch):
    from sprigcast.render import engine as engine_mod
    from sprigcast.render.engine import Engine

    clock = [100.0]
    monkeypatch.setattr(engine_mod.time, "perf_counter", lambda: clock[0])

    def start(col):
        engine = Engine(col)
        fake = FakeCompositor()

        def change(new, after):
            engine._start_state_fades(engine._collection, new)
            engine._start_leaf_moves(engine._collection, new)
            engine._collection = new
            clock[0] += after
            engine._render_parts(fake, {}, 0.0)
            return fake.drawn[-1]

        def later(after):
            clock[0] += after
            engine._render_parts(fake, {}, 0.0)
            return fake.drawn[-1]

        return engine, change, later

    return start


def _eye(col, visible):
    new = col.model_copy(deep=True)
    for item in new.scene("p-cam").items:
        if item.source == "alert":
            item.visible = visible
    return new


def test_hide_fade_keeps_drawing_until_it_ends(run):
    col = _collection(hide=LeafTransition(kind="fade", duration_ms=400))
    engine, change, later = run(col)
    items, fades = change(_eye(col, False), 0.2)  # halfway
    assert "alert" in items and fades["alert"] == pytest.approx(0.5)
    assert "alert" in engine._visible_sources()  # kept awake while it fades away
    items, fades = later(0.3)  # done
    assert "alert" not in items and not engine._leaf_moves


def test_show_slide_comes_in_from_the_side(run):
    col = _eye(_collection(show=LeafTransition(kind="slide", direction="left", duration_ms=200)), False)
    engine, change, later = run(col)
    items, fades = change(_eye(col, True), 0.0)
    assert items["alert"].x == pytest.approx(10 - 64)  # just started: a canvas width to the left
    items, _ = later(0.1)
    assert items["alert"].x == pytest.approx(10 - 32)  # halfway (eased: the middle is the middle)
    assert fades["alert"] == 1.0  # a slide doesn't fade
    items, _ = later(0.2)
    assert items["alert"].x == 10 and not engine._leaf_moves


def test_a_slide_only_travels_as_far_as_the_canvas_edge(run):
    from types import SimpleNamespace

    col = _eye(_collection(show=LeafTransition(kind="slide", direction="left", duration_ms=200)), False)
    engine, change, later = run(col)
    engine._sources["alert"] = SimpleNamespace(size=(8, 8))
    items, _ = change(_eye(col, True), 0.0)
    assert items["alert"].x == pytest.approx(10 - 18)  # just past the left edge (x 10 + 8 wide), not a canvas away
    items, _ = later(0.1)
    assert items["alert"].x == pytest.approx(10 - 9)


def test_swipe_crops_with_a_known_size(run):
    from types import SimpleNamespace

    col = _eye(_collection(show=LeafTransition(kind="swipe", direction="left", duration_ms=200)), False)
    engine, change, _later = run(col)
    engine._sources["alert"] = SimpleNamespace(size=(8, 8))
    items, fades = change(_eye(col, True), 0.1)
    assert items["alert"].crop == (0, 0, 4, 0) and items["alert"].x == 10 and fades["alert"] == 1.0


def test_hide_slide_down(run):
    col = _collection(hide=LeafTransition(kind="slide", direction="down", duration_ms=200))
    _engine, change, _later = run(col)
    items, _ = change(_eye(col, False), 0.1)
    assert items["alert"].y == pytest.approx(4 + 18)


def test_swipe_crops_from_the_side(run):
    col = _eye(_collection(show=LeafTransition(kind="swipe", direction="right", duration_ms=200)), False)
    engine, change, _later = run(col)
    items, fades = change(_eye(col, True), 0.1)
    size = engine._sources["alert"].size if "alert" in engine._sources else None
    if size is None:  # no live source in this test: a swipe falls back to a fade
        assert fades["alert"] == pytest.approx(0.5)
    else:
        assert items["alert"].crop[0] == int(size[0] / 2) and items["alert"].x > 10


def test_sprig_states_play_the_leaf_transition_too(run):
    col = _collection(show=LeafTransition(kind="fade", duration_ms=1000))
    col.set_state("p-cam", "Quiet")
    _engine, change, _later = run(col)
    new = col.model_copy(deep=True)
    new.set_state("p-cam", "Alert showing")
    items, fades = change(new, 0.5)
    assert "alert" in items and fades["alert"] == pytest.approx(0.5)  # its own 1 s, not the 0.3 s state fade


def test_turning_back_half_way_carries_on_from_there(run):
    fade = LeafTransition(kind="fade", duration_ms=400)
    col = _collection(show=fade, hide=fade)
    engine, change, _later = run(col)
    hidden = _eye(col, False)
    change(hidden, 0.1)  # a quarter gone
    items, fades = change(_eye(hidden, True), 0.0)
    assert fades["alert"] == pytest.approx(1 - 0.15625, abs=0.01)  # eased quarter: no jump back to 0


def test_none_pops_as_before_and_files_round_trip(run):
    col = _collection()
    engine, change, _later = run(col)
    items, fades = change(_eye(col, False), 0.01)
    assert "alert" not in items and not engine._leaf_moves
    with_one = _collection(show=LeafTransition(kind="slide", direction="up", duration_ms=99999))
    again = SceneCollection.from_json(with_one.model_dump_json())
    assert again.scene("p-cam").items[1].show_transition.duration_ms == 5000


def test_a_plugin_alert_plays_show_then_hide_with_its_last_picture_kept(run):
    from sprigcast.core.painted import clear_frame

    fade = LeafTransition(kind="fade", duration_ms=400)
    col = _collection(show=fade, hide=fade)
    engine, _change, later = run(col)
    picture = object()
    assert engine._triggered("alert", picture, showing=True) is picture  # an alert starts
    _items, fades = later(0.2)
    assert fades["alert"] == pytest.approx(0.5)  # fading in
    later(0.3)
    empty = clear_frame(4, 4)
    assert engine._triggered("alert", empty, showing=False) is None  # it ends: the alert's picture stays...
    assert engine._hold_clear("alert", None) is None
    _items, fades = later(0.2)
    assert fades["alert"] == pytest.approx(0.5)  # ...while it fades away
    later(0.3)
    assert engine._hold_clear("alert", None) is empty  # then the empty frame, and it's gone
    assert not engine._held_clears


def test_a_new_alert_during_the_hide_shows_at_once(run):
    from sprigcast.core.painted import clear_frame

    fade = LeafTransition(kind="fade", duration_ms=400)
    engine, _change, _later = run(_collection(show=fade, hide=fade))
    engine._triggered("alert", clear_frame(4, 4), showing=False)
    picture = object()
    assert engine._hold_clear("alert", picture) is picture and not engine._held_clears


def test_no_hide_transition_clears_at_once(run):
    from sprigcast.core.painted import clear_frame

    engine, _change, _later = run(_collection())
    empty = clear_frame(4, 4)
    assert engine._triggered("alert", empty, showing=False) is empty and not engine._leaf_moves
