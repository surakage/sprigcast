"""What the engine's drawing plan is made with goes as soon as it's made (the owner's PC, 2027-01-01: functions inside
functions that call themselves kept each plan's scenes for Python's cleanup, and a tidy that came first put them aside
for good: 24 MB every 10 minutes on a busy bloom)."""

import gc
import logging

import pytest

from sprigcast.core import pacing
from sprigcast.core.scene import Canvas, Scene, SceneCollection, SceneItem, SourceConfig
from sprigcast.render import move, native_bridge, native_snapshot


@pytest.fixture
def garden():
    sources, scenes = [], []
    for i in range(40):
        sources += [SourceConfig(id=f"pic-{i}", kind="image", name=f"Pic {i}"),
                    SourceConfig(id=f"place-{i}", kind="scene", name=f"Sprig {i}", settings={"scene": f"part-{i}"})]
        scenes.append(Scene(id=f"part-{i}", name=f"Sprig {i}", canvas="main", kind="part",
                            items=[SceneItem(source=f"pic-{i}")]))
    scenes.append(Scene(id="bloom", name="Bloom", canvas="main",
                        items=[SceneItem(source=f"place-{i}") for i in range(40)]))
    return SceneCollection(canvases=[Canvas(id="main", width=1920, height=1080)], sources=sources, scenes=scenes,
                           active_scenes={"main": "bloom"})


def left_behind(call) -> int:
    """Objects only Python's cleanup would free after this ran."""
    on = gc.isenabled()
    call()  # what is made once (imports, tables)
    gc.disable()
    try:
        gc.collect()
        call()
        return gc.collect()
    finally:
        if on:
            gc.enable()


def view(_collection, layout):
    return layout, None


def test_a_new_plan_leaves_nothing_for_the_cleanup(garden):
    draws, parts, _shows = native_bridge.snapshot_draws(garden, view)
    assert len(draws) == 41
    assert left_behind(lambda: native_bridge.snapshot_draws(garden, view)) == 0
    assert native_snapshot.build(draws, {}, parts).struct is not None
    assert left_behind(lambda: native_snapshot.build(draws, {}, parts)) < 40  # (ctypes' own array types, however big it is)


def test_looking_through_a_garden_leaves_nothing_either(garden):
    assert len(garden.shown_all("main")) == 40
    assert left_behind(lambda: garden.shown_all("main")) == 0
    assert left_behind(lambda: garden.shown_all("main", {"part-3"})) == 0
    sizes = {f"pic-{i}": (100, 100) for i in range(40)}

    def pieces():
        return move.flatten(garden.scene("bloom"), garden, sizes, lambda _s, _c: (1920, 1080),
                            lambda layout, _source: (layout, None), lambda _s: True, (1920, 1080))

    assert len(pieces()) == 40
    assert left_behind(pieces) == 0


def test_the_log_says_why_new_plans_keep_coming(caplog):
    one = native_bridge.NativeCanvases.__new__(native_bridge.NativeCanvases)
    same = tuple(range(len(native_bridge.PLAN_PARTS)))
    one._signature = None
    assert one._note_plan(same, False, now=0.0) is None
    one._signature = same
    with caplog.at_level(logging.INFO, logger="sprigcast.render.native_bridge"):
        for i in range(1, 100):
            assert one._note_plan((*same[:7], f"look {i}", same[8]), i % 2 == 0, now=float(i)) is None
        line = one._note_plan(same, True, now=600.0)
        assert line == ("drawing plan: 101 new ones for the engine in 10 min, for what's drawn on a camera 99, "
                        "a sprig's fade or move 50, the first one 1")
        assert line in caplog.text
        assert one._note_plan((9, *same[1:]), False, now=1200.0) is None  # one in ten minutes: nothing to say


def test_the_log_names_what_stays_in_use(monkeypatch):
    monkeypatch.setattr(pacing, "_settled_kinds", {})
    assert pacing._more_since([int] * 10) == ""  # the first look: nothing to compare with
    assert pacing._more_since([int] * 10 + [Scene] * 100) == ""  # a few
    said = pacing._more_since([int] * 12 + [Scene] * 100 + [SceneItem] * pacing.KEPT_SAY_AT)
    assert said == f"; more than last time: SceneItem {pacing.KEPT_SAY_AT:,}, int 2"


def test_a_function_that_calls_itself_is_let_go_of_where_every_picture_passes():
    """One made inside another function keeps all that one holds until Python's cleanup, unless its name is set to None
    at the end. The code that runs while live is looked through, so a new one can't bring the climb back."""
    import ast
    from pathlib import Path

    import sprigcast

    root = Path(sprigcast.__file__).parent
    defs, kept = (ast.FunctionDef, ast.AsyncFunctionDef), []
    for path in [*sorted((root / "render").glob("*.py")), root / "core" / "scene.py"]:
        for outer in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(outer, defs):
                continue
            gone = {t.id for n in outer.body if isinstance(n, ast.Assign) for t in n.targets
                    if isinstance(t, ast.Name) and isinstance(n.value, ast.Constant) and n.value.value is None}
            for inner in (n for n in ast.walk(outer) if isinstance(n, defs) and n is not outer):
                calls = {n.id for part in inner.body for n in ast.walk(part) if isinstance(n, ast.Name)}
                if inner.name in calls and inner.name not in gone:
                    kept.append(f"{path.name}:{inner.lineno} {outer.name}.{inner.name}")
    assert kept == [], "set the name to None once the outer function is done with it (render/native_snapshot.py build)"
