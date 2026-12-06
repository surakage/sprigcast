"""(user 2026-12-06) Build on Horizontal lists only horizontal versions of leaves and plugins, on Vertical only
vertical ones, by where each is placed: a leaf used on both shapes shows on both, one placed nowhere isn't hidden."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")


@pytest.fixture
def window(tmp_path, monkeypatch):
    import keyring
    from PySide6.QtCore import QCoreApplication, QSettings
    from PySide6.QtWidgets import QApplication

    monkeypatch.setattr(keyring, "get_password", lambda *a: None)
    QApplication.instance() or QApplication([])
    QCoreApplication.setOrganizationName("SprigCastCanvasListsTest")
    QSettings().clear()
    from sprigcast.app.main_window import MainWindow
    from sprigcast.core.scene import Canvas, Scene, SceneCollection, SceneItem, SourceConfig

    col = SceneCollection(
        canvases=[Canvas(id="horizontal", width=1920, height=1080), Canvas(id="vertical", width=1080, height=1920)],
        sources=[SourceConfig(id="wide", kind="color", name="Emote Wall", settings={"color": "#112233ff"}),
                 SourceConfig(id="tall", kind="color", name="Emote Wall (Full Vertical)", settings={"color": "#112233ff"}),
                 SourceConfig(id="cam", kind="color", name="Camera", settings={"color": "#112233ff"})],
        scenes=[Scene(id="h1", name="Gaming", canvas="horizontal", items=[SceneItem(source="wide"), SceneItem(source="cam")]),
                Scene(id="v1", name="Gaming", canvas="vertical", items=[SceneItem(source="tall"), SceneItem(source="cam")]),
                Scene(id="h2", name="Chatting", canvas="horizontal"),
                Scene(id="v2", name="Chatting", canvas="vertical")],
        active_scenes={"horizontal": "h1", "vertical": "v1"})
    w = MainWindow(col, tmp_path / "scenes.json")
    yield w
    w.close()


def test_add_lists_only_this_shapes_versions(window):
    window.selected_scene_id = "h2"
    assert [c.name for c in window._existing_of_kind("color")] == ["Camera", "Emote Wall"]
    window.selected_scene_id = "v2"
    assert [c.name for c in window._existing_of_kind("color")] == ["Camera", "Emote Wall (Full Vertical)"]
