"""A bloom, sprig or source projector is drawn by the native engine (user 2026-12-01: nothing else may slow
SprigCast down the way Filters did). Python's compositor drew the whole picture for it every frame."""

from __future__ import annotations

from test_control_api import _collection

from sprigcast.render.engine import Engine


class Native:
    """The native bridge's view side: every view handed over gets a slot."""

    failed = False

    def __init__(self, views=()):
        self.shown = {"horizontal", "vertical", *views}  # the canvases are the engine's
        self.watched, self.taken = [], 0

    def draws(self, key):
        return key in self.shown

    def watch(self, key, size, fps):
        self.watched.append((key, size, fps))

    def take(self, key):
        self.taken += 1
        return b"\0" * 16, 2, 2

    def output_key(self, size, on_card, owner=None):
        return None if size is None else (tuple(size), False)

    def serves(self, key, keys):
        return None not in set(keys) and bool(keys)


def _engine():
    col = _collection()
    engine = Engine.__new__(Engine)
    engine._collection, engine.views, engine._shot_views = col, {}, frozenset()
    engine.staged, engine.editing_part, engine.clean_hidden = {}, None, {}
    engine._grabs, engine._transitions, engine._riders = [], {}, {}
    engine._view_at, engine._next_preview, engine.preview_fps = {}, 1e9, 30
    engine._view_scenes = {}
    return engine, col


def test_a_projector_of_a_bloom_is_the_engines_and_python_draws_nothing_for_it():
    engine, col = _engine()
    off_air = next(s for s in col.scenes if s.canvas == "horizontal" and s.id != col.active_scenes["horizontal"])
    engine.set_view("projector1", "horizontal", "bloom", off_air.id)
    frames = []
    taps = {"view:projector1": [(frames.append, None)]}
    views, riders = engine._native_views(taps, {})
    assert set(views) == {"projector1"} and views["projector1"][1].id == off_air.id and not riders
    engine._engine_views = views
    native = Native({"view:projector1"})
    assert engine._why_python(native, taps) is None
    assert engine._screen_view(native, "projector1", taps["view:projector1"], now=1.0)
    canvas = col.canvas("horizontal")
    assert native.watched == [("view:projector1", (canvas.width, canvas.height), 30)]
    assert len(frames) == 1 and (frames[0].width, frames[0].height) == (2, 2)
    assert engine._screen_view(native, "projector1", taps["view:projector1"], now=1.01)  # too soon: no copy
    assert native.taken == 1 and len(frames) == 1


def test_the_bloom_on_air_in_a_projector_has_a_slot_of_its_own_too():
    engine, col = _engine()
    engine.set_view("projector2", "horizontal", "bloom", col.active_scenes["horizontal"])
    views, riders = engine._native_views({"view:projector2": [(print, None)]}, {})
    assert set(views) == {"projector2"} and not riders  # a rider shares NV12 outputs, not a screen's picture


def test_a_projector_without_an_engine_slot_stays_with_python():
    engine, col = _engine()
    off_air = next(s for s in col.scenes if s.canvas == "horizontal" and s.id != col.active_scenes["horizontal"])
    engine.set_view("projector1", "horizontal", "bloom", off_air.id)
    taps = {"view:projector1": [(print, None)]}
    engine._engine_views, _ = engine._native_views(taps, {})
    native = Native()  # no slot left
    assert engine._why_python(native, taps) == "view:projector1"
    assert not engine._screen_view(native, "projector1", taps["view:projector1"], now=1.0)


import pytest  # noqa: E402


@pytest.mark.parametrize("kind", ["bloom", "source"])
@pytest.mark.parametrize("watcher", ["screen", "nv12"])
def test_no_view_the_app_opens_hands_the_picture_back_to_python(kind, watcher):
    """The guard against another Filters-style slowdown: every view the app opens (projectors, the virtual
    camera's, Filters' Before and After) is the engine's while it has a slot, so Python's compositor draws
    nothing for it. If a new kind of view or output falls back, this says which."""
    engine, col = _engine()
    scene = next(s for s in col.scenes if s.canvas == "horizontal" and s.id != col.active_scenes["horizontal"])
    ref = scene.id if kind == "bloom" else next(s.items[0].source for s in col.scenes if s.items)
    engine.set_view("look", "horizontal", kind, ref)
    sizes = {source.id: (64, 36) for source in col.sources}
    taps = {"view:look": [(print, None if watcher == "screen" else (640, 360))]}
    views, _riders = engine._native_views(taps, sizes)
    assert "look" in views
    engine._engine_views = views
    assert engine._why_python(Native({"view:look"}), taps) is None


def test_a_leaf_projector_keeps_one_scene_so_the_engine_isnt_handed_a_new_snapshot_every_tick():
    """A leaf's projector: _drawn_scenes asks what it shows without the sources' sizes, the native views with
    them. Each made the view's scene again, so it swapped between two every tick and the native engine was handed
    a new snapshot 30 times a second (and drew everything again each time)."""
    engine, col = _engine()
    source = col.sources[0].id
    engine.set_view("projector1", "horizontal", "source", source)
    sizes = {source: (640, 360)}
    _canvas, first = engine._view_scene("projector1", sizes)
    assert first is not None
    assert engine._view_scene("projector1")[1] is first  # what stays awake: the same scene
    assert engine._view_scene("projector1", sizes)[1] is first
    _canvas, bigger = engine._view_scene("projector1", {source: (1280, 720)})
    assert bigger is not first  # a new size is a new scene
