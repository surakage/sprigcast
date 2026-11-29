"""Clone (store/clone.py): a source's picture again, with filters of its own."""

import numpy as np
import pytest

from sprigcast import plugin_store
from sprigcast.core.filters import VideoEffects
from sprigcast.core.scene import CLONE_KIND, Canvas, Scene, SceneCollection, SceneItem, SourceConfig
from sprigcast.core.source import create_source

pytest.importorskip("PySide6.QtWidgets")


@pytest.fixture
def clone(tmp_path):
    plugins = tmp_path / "plugins"
    store = next(p for p in plugin_store.catalog() if p.id == "clone")
    assert plugin_store.install(plugins, store) is None
    import sys

    yield sys.modules["sprigcast_plugin_clone"]
    plugin_store.remove(plugins, "clone")


def _garden(*sources: SourceConfig) -> SceneCollection:
    main = Canvas(id="main", name="Main", width=160, height=90)
    return SceneCollection(canvases=[main], sources=list(sources),
                           scenes=[Scene(id="s1", name="Main", canvas="main",
                                         items=[SceneItem(source=s.id) for s in sources])],
                           active_scenes={"main": "s1"})


def _clone(source_id: str, of: str) -> SourceConfig:
    return SourceConfig(id=source_id, kind=CLONE_KIND, name=source_id, settings={"source": of})


def test_a_clone_leads_to_the_source_it_shows():
    cam = SourceConfig(id="cam", kind="color", name="Cam")
    col = _garden(cam, _clone("c1", "cam"), _clone("c2", "c1"), _clone("lost", "gone"), _clone("unset", ""),
                  _clone("me", "me"), _clone("round1", "round2"), _clone("round2", "round1"))
    assert col.clones() == {"c1": "cam", "c2": "cam"}  # through a clone of a clone; the rest draw nothing
    assert _garden(cam).clones() == {}


def test_the_pop_up_lists_what_has_a_picture_a_to_z(clone):
    col = _garden(SourceConfig(id="b", kind="color", name="zebra"), SourceConfig(id="a", kind="image", name="Apple"),
                  SourceConfig(id="mic", kind="audio_input", name="Mic"), _clone("c1", "a"))
    assert clone._sources(col) == [("a", "Apple"), ("b", "zebra")]
    assert clone._sources(None) == []
    source = create_source(CLONE_KIND, "c1", {"source": "a"})
    assert source.size == (1, 1) and source.video_frame() is None


def test_the_engine_gives_a_clone_its_sources_size_and_keeps_that_source_awake():
    from sprigcast.render.engine import Engine

    engine = Engine.__new__(Engine)

    class Sized:
        def __init__(self, size):
            self.size = size

    engine._sources = {"cam": Sized((640, 360)), "c1": Sized((1, 1)), "lost": Sized((1, 1))}
    engine._clones = {"c1": "cam", "lost": "gone"}
    assert engine._sizes() == {"cam": (640, 360), "c1": (640, 360)}
    assert engine._with_cloned({"c1", "other"}) == {"c1", "other", "cam"}


def test_the_native_snapshot_draws_a_clone_from_its_source_with_its_own_filters():
    from sprigcast import sprigcore
    from sprigcast.render import native_snapshot
    from sprigcast.render.native_snapshot import SceneDraw

    scene = Scene(id="s1", name="Main", canvas="main", items=[SceneItem(source="cam"), SceneItem(source="c1"),
                                                              SceneItem(source="c2")])
    effects = {"cam": VideoEffects(blur=4.0), "c1": VideoEffects(pixelate=8.0)}
    built = native_snapshot.build([SceneDraw("main", scene, (160, 90))], effects, clones={"c1": "cam", "c2": "cam"})
    items = [built.struct.items[i] for i in range(3)]
    assert [it.source for it in items] == [sprigcore.key("cam")] * 3
    assert items[0].effects != items[1].effects and items[0].effects >= 0 and items[1].effects >= 0
    assert items[2].effects == -1  # a Clone with no filters: plain, not its source's blur


def test_the_compositor_draws_a_clone_from_its_sources_picture():
    from sprigcast.render.compositor import Compositor

    try:
        comp = Compositor()
    except Exception as exc:  # noqa: BLE001 (no graphics here)
        pytest.skip(f"no OpenGL: {exc}")
    try:
        red = np.zeros((20, 20, 4), np.uint8)
        red[..., 0] = red[..., 3] = 255
        comp.upload("cam", red, "RGBA", None)
        comp.clones = {"c1": "cam"}
        comp.effects = {"cam": VideoEffects(saturation=0.0)}  # the first one is gray; its Clone is not
        sizes = {"cam": (20, 20), "c1": (20, 20)}
        scene = Scene(id="s1", name="Main", canvas="main", items=[
            SceneItem(source="cam", x=0, y=0, align="top_left"), SceneItem(source="c1", x=30, y=0, align="top_left")])
        canvas = Canvas(id="main", name="Main", width=60, height=20)
        comp.render(canvas, scene, sizes)
        out = np.frombuffer(comp.read("main"), dtype=np.uint8).reshape(20, 60, 4)
        first, second = out[10, 10], out[10, 40]
        assert abs(int(first[0]) - int(first[1])) <= 2  # gray
        assert second[0] > 250 and second[1] < 5 and out[10, 25, 3] == 0  # the Clone: red as it came
        alone = comp.render_source("c1", sizes, "main")
        assert alone is not None and alone.shape == (20, 20, 4) and alone[10, 10, 0] > 250 and alone[10, 10, 1] < 5
        assert comp.render_source("lost", sizes, "main") is None
    finally:
        comp.release()
