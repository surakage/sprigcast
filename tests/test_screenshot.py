

def test_a_long_name_is_cut_in_the_file_name(tmp_path):
    """A 300 letter bloom name made a file name no disk takes (sim PC, 2026-11-28)."""
    from sprigcast.app import screenshot

    path = screenshot.path_for(tmp_path, "x" * 300)
    assert len(path.name) < 110
    path.write_bytes(b"")  # the disk takes it
    assert screenshot.path_for(tmp_path, "horizontal").name.startswith("screenshot horizontal ")


def test_a_canvas_nobody_watches_is_pictured_with_its_images(monkeypatch, tmp_path):
    """Its leaves rest while no preview or stream takes it: a screenshot had the plugins and a black background
    (Maple, Mac build 4, 2026-12-26)."""
    import time

    import pytest
    from PIL import Image

    from sprigcast import sprigcore
    from sprigcast.app import screenshot
    from sprigcast.core.scene import Canvas, Scene, SceneCollection, SceneItem, SourceConfig
    from sprigcast.render import engine as engine_module

    monkeypatch.setenv("SPRIGCAST_ENGINE", "native")
    if not sprigcore.use_native():
        pytest.skip("no native engine here")
    monkeypatch.setattr(engine_module, "UNTAKEN_SLEEP_AFTER", 0.2)
    Image.new("RGB", (36, 64), (0, 200, 0)).save(tmp_path / "back.png")
    engine = engine_module.Engine(SceneCollection(
        canvases=[Canvas(id="h", width=64, height=36), Canvas(id="v", width=36, height=64)],
        scenes=[Scene(id="tall", name="Main", canvas="v", items=[SceneItem(source="back")])],
        sources=[SourceConfig(id="back", kind="image", name="Back", settings={"path": str(tmp_path / "back.png")})],
        active_scenes={"v": "tall"}))
    engine.previews = frozenset({"h", "v"})
    engine.start()
    try:
        def until(answer):
            end = time.monotonic() + 15
            while not answer() and time.monotonic() < end:
                time.sleep(0.05)
            return answer()

        assert until(lambda: "back" in engine._sources and not engine._sources["back"].asleep)
        engine.previews = frozenset({"h"})
        assert until(lambda: engine._sources["back"].asleep)
        image = screenshot.grab(engine, ["v"])["v"]
        assert image.pixelColor(18, 32).getRgb()[:3] == (0, 200, 0)
        assert engine.pictured == () and until(lambda: engine._sources["back"].asleep)  # and rests again
    finally:
        engine.stop()
