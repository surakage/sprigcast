"""Maple, 24/7 Mac build 16: Picture Peek and Critter Bingo said "settings changed" with the same keys 6 times in
2.5 s. Each keeps its settings its own way (an old key dropped, a word made a yes or no), so the engine's copy of the
garden never matched them and every send updated them again. Only a real change in the garden updates a source now."""

from sprigcast.core.scene import Canvas, Scene, SceneCollection, SceneItem, SourceConfig


def test_the_same_settings_again_dont_update_a_source_that_keeps_its_own(monkeypatch):
    from sprigcast.render import engine as engine_mod
    from sprigcast.render.pictures import Pictures

    col = SceneCollection(canvases=[Canvas(id="h", width=64, height=36)],
                          sources=[SourceConfig(id="bg", kind="color", name="B",
                                                settings={"color": "#ff0000ff", "old": "word"})],
                          scenes=[Scene(id="a", name="A", canvas="h", items=[SceneItem(source="bg")])],
                          active_scenes={"h": "a"})
    eng = engine_mod.Engine(col)
    eng._sync_sources(Pictures())
    source = eng._sources["bg"]
    updates = []
    real = source.update

    def update(settings):
        updates.append(dict(settings))
        real(settings)
        source.settings.pop("old", None)  # keeps its settings its own way, as carried() and _remember() do

    source.update = update
    source.settings.pop("old", None)
    for _ in range(3):
        eng._sync_sources(Pictures())  # every send of the same garden
    assert updates == []
    eng._collection.source("bg").settings = {"color": "#00ff00ff", "old": "word"}
    eng._sync_sources(Pictures())
    eng._sync_sources(Pictures())
    assert [u["color"] for u in updates] == ["#00ff00ff"]  # a real change: once
    eng._update_settings({"bg": {"color": "#0000ffff", "old": "word"}})
    eng._sync_sources(Pictures())
    assert [u["color"] for u in updates] == ["#00ff00ff", "#0000ffff"]
