from sprigcast.app.resources import describe
from sprigcast.core.scene import Canvas, Scene, SceneCollection
from sprigcast.render.engine import Engine
from test_native_bridge import FakeNative, FakePictures


def _engine():
    col = SceneCollection(
        canvases=[Canvas(id="h", width=64, height=36), Canvas(id="v", width=36, height=64)],
        scenes=[Scene(id="a", name="A", canvas="h"), Scene(id="b", name="B", canvas="v")],
        active_scenes={"h": "a", "v": "b"},
    )
    engine = Engine(col)
    engine._native = FakeNative()
    return engine


def _run(engine, fake, seconds=1.0, fps=60):
    for i in range(int(seconds * fps)):
        engine._tick(fake, 10.0 + i / fps)


def test_unwatched_canvases_are_not_copied():
    engine, fake = _engine(), FakePictures()
    engine.previews = frozenset()  # minimised
    _run(engine, fake)
    assert engine.readbacks == 0


def test_previews_are_copied_at_most_30_times_a_second(monkeypatch):
    monkeypatch.setenv("SPRIGCAST_NO_REST", "1")
    engine, fake = _engine(), FakePictures()
    engine.previews = frozenset({"h"})
    _run(engine, fake)
    assert 29 <= engine.readbacks <= 31
    assert engine.frames["h"].take() is not None and engine.frames["v"].take() is None


def test_outputs_get_every_frame_whether_watched_or_not():
    engine, fake = _engine(), FakePictures()
    engine.previews = frozenset()
    got = []
    engine.add_frame_tap("v", got.append, (36, 64))
    _run(engine, fake)
    assert len(got) == 60
    assert engine.frames["v"].take() is None  # not shown, so not handed to the UI


def test_meter_text():
    assert describe({}) == ""
    assert describe({"cpu": 3.6, "ram_mb": 311.8, "gpu": None}) == "CPU 4% · RAM 312 MB"
    assert describe({"cpu": 3.6, "ram_mb": 311.8, "gpu": 18.2}).endswith("· GPU 18%")


def test_outputs_of_one_size_share_one_nv12_conversion():
    engine, fake = _engine(), FakePictures()
    engine.previews = frozenset()
    a, b, c = [], [], []
    engine.add_frame_tap("h", a.append, (32, 18))
    engine.add_frame_tap("h", b.append, (32, 18))
    engine.add_frame_tap("h", c.append, (16, 8))
    engine._tick(fake, 10.0)
    assert engine._native.outputs["h"][0] == [((16, 8), False), ((32, 18), False)]
    assert a[0] is b[0] and a[0].fmt == "nv12"
    engine.remove_frame_tap("h", b.append)
    assert len(engine._taps["h"]) == 2


def test_engine_picks_preview_sizes(monkeypatch):
    from sprigcast.render import engine as engine_module
    from sprigcast.render.engine import Engine

    eng = Engine.__new__(Engine)
    eng.preview_sizes = {"horizontal": (600, 338), "vertical": (1080, 1920)}
    monkeypatch.setattr(engine_module, "EXACT_PREVIEWS", False)  # Windows: the native engine's steps
    assert eng._preview_size("horizontal", (1920, 1080)) == (720, 405)  # rounded up in 1/16 steps
    monkeypatch.setattr(engine_module, "EXACT_PREVIEWS", True)  # Mac, Linux: exactly what the preview covers
    assert eng._preview_size("horizontal", (1920, 1080)) == (600, 338)
    eng.preview_sizes["horizontal"] = (1800, 1013)  # nearly full size: still shrunk on the GPU, not by the window
    assert eng._preview_size("horizontal", (1920, 1080)) == (1800, 1013)
    monkeypatch.setattr(engine_module, "EXACT_PREVIEWS", False)
    assert eng._preview_size("vertical", (1080, 1920)) is None  # shown at full size: no shrinking
    assert eng._preview_size("next:horizontal", (1920, 1080)) is None  # size unknown
