"""User 2027-01-02: "need a way when i set it to a sprig that i can access easily" the Critter Faces Filter Gallery:
a camera Critter Faces is worn on shows a "Critter Faces" row on its card and a line in its right-click menu."""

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


def test_no_row_without_the_plugin(qapp, tmp_path, monkeypatch):
    from sprigcast.app import face_filters_window

    monkeypatch.setattr("sprigcast.app.plugins_window.tool_class", lambda kind: None)
    assert not face_filters_window.worn_on("cam")
    w = _window(tmp_path, monkeypatch)
    try:
        _pick(w, "cam")
        assert w.prop_faces_row.isHidden()
    finally:
        w.close()


def test_the_row_shows_on_the_cameras_it_is_worn_on(qapp, tmp_path, monkeypatch):
    from sprigcast import plugin_store
    from sprigcast.app import face_filters_window

    plugin = next(p for p in plugin_store.catalog() if p.id == "critter_faces")
    assert plugin_store.install(tmp_path / "plugins", plugin) is None
    module = sys.modules["sprigcast_plugin_critter_faces"]
    monkeypatch.setattr(module, "_file", lambda: tmp_path / "critter-faces.json")
    module._SAVED.clear()
    assert face_filters_window.worn_on("cam") and face_filters_window.worn_on("cam2")  # none picked: every camera
    (tmp_path / "critter-faces.json").write_text('{"camera": "cam"}', "utf-8")  # an older single camera
    module._SAVED.clear()
    assert face_filters_window.worn_on("cam") and not face_filters_window.worn_on("cam2")
    opened = []
    monkeypatch.setattr(face_filters_window, "open_face_filters", lambda window: opened.append(window))
    w = _window(tmp_path, monkeypatch)
    try:
        _pick(w, "cam")
        assert not w.prop_faces_row.isHidden()
        rows = w.leaf_card.body
        assert rows.indexOf(w.prop_faces_row) == rows.indexOf(w.prop_extra_row) + 1  # right under Camera Settings
        w.prop_faces.click()
        assert opened == [w]
        _pick(w, "cam2")
        assert w.prop_faces_row.isHidden()
    finally:
        w.close()
