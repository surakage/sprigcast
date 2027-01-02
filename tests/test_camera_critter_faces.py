"""User 2027-01-02: "need a way when i set it to a sprig that i can access easily" the Critter Faces Filter Gallery, and
"plugins that does not show up as a sprig like face critter make a simple way to access it from the sprig it links
to": a camera Critter Faces is worn on shows a "Critter Faces" row on its card and a line in its right-click menu; a
mic Voice Changer changes opens Voices from its Sound menu (app/plugin_links.py)."""

import os
import sys

import keyring
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")


@pytest.fixture
def qapp():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def _window(tmp_path, monkeypatch):
    from sprigcast.app.main_window import MainWindow
    from sprigcast.core.scene import Canvas, Scene, SceneCollection, SceneItem, SourceConfig

    monkeypatch.setattr(keyring, "get_password", lambda *a: None)
    col = SceneCollection(
        canvases=[Canvas(id="horizontal", width=1920, height=1080)],
        sources=[SourceConfig(id="cam", kind="camera", name="Webcam", settings={"name": "Cam"}),
                 SourceConfig(id="cam2", kind="camera", name="Other", settings={"name": "Cam 2"})],
        scenes=[Scene(id="a", name="A", canvas="horizontal", items=[SceneItem(source="cam"), SceneItem(source="cam2")])],
        active_scenes={"horizontal": "a"})
    return MainWindow(col, tmp_path / "scenes.json")


def _pick(w, source_id):
    scene = w._scene()
    row = list(reversed(scene.items)).index(next(i for i in scene.items if i.source == source_id))
    w.source_list.setCurrentRow(row)
    w._refresh_properties_now()


def _faces(tmp_path, monkeypatch):
    from sprigcast import plugin_store

    plugin = next(p for p in plugin_store.catalog() if p.id == "critter_faces")
    assert plugin_store.install(tmp_path / "plugins", plugin) is None
    module = sys.modules["sprigcast_plugin_critter_faces"]
    monkeypatch.setattr(module, "_file", lambda: tmp_path / "critter-faces.json")
    module._SAVED.clear()
    return module


def test_no_row_without_a_linked_plugin(qapp, tmp_path, monkeypatch):
    from sprigcast.app import plugin_links

    monkeypatch.setattr(plugin_links, "_tools", lambda: [])
    w = _window(tmp_path, monkeypatch)
    try:
        _pick(w, "cam")
        assert not any(not row.isHidden() for row in w.prop_links.values())
    finally:
        w.close()


def test_the_row_shows_on_the_cameras_it_is_worn_on(qapp, tmp_path, monkeypatch):
    from sprigcast.app import plugin_links

    module = _faces(tmp_path, monkeypatch)
    w = _window(tmp_path, monkeypatch)
    try:
        assert [plugin_links.label(t) for t in plugin_links.linked_tools(w.collection, "cam2")] == ["Critter Faces"]
        (tmp_path / "critter-faces.json").write_text('{"camera": "cam"}', "utf-8")  # an older single camera
        module._SAVED.clear()
        assert plugin_links.linked_tools(w.collection, "cam2") == []
        opened = []
        monkeypatch.setattr(module.CritterFaces, "open_gallery", classmethod(lambda cls, window: opened.append(window)))
        _pick(w, "cam")
        row = w.prop_links["critter_faces"]
        assert not row.isHidden() and row.label.text() == "Critter Faces"
        rows = w.leaf_card.body
        assert rows.indexOf(row) == rows.indexOf(w.prop_extra_row) + 1  # right under Camera Settings
        row.go.click()
        assert opened == [w]
        _pick(w, "cam2")
        assert row.isHidden()
    finally:
        w.close()


def test_voice_changer_links_to_its_mics(qapp, tmp_path, monkeypatch):
    from sprigcast.app import plugin_links
    from sprigcast.core.scene import SourceConfig
    import sprigcast.store.voice_changer as vc

    monkeypatch.setattr(plugin_links, "_tools", lambda: [vc.TOOL])
    w = _window(tmp_path, monkeypatch)
    try:
        mic = SourceConfig(id="mic", kind="audio_input", name="Mic", settings={"device": "Mic"})
        w.collection.sources.append(mic)
        monkeypatch.setattr("sprigcast.voice_actions.mic_targets", lambda col: [mic])
        assert plugin_links.linked_tools(w.collection, "mic") == [vc.TOOL]
        assert plugin_links.linked_tools(w.collection, "cam") == []
        opened = []
        monkeypatch.setattr(w, "open_voices", lambda where="": opened.append(where), raising=False)
        plugin_links.open_tool(vc.TOOL, w, "sound menu")
        assert opened == ["store"]
    finally:
        w.close()
