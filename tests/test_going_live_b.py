"""Dew's overnight list B, build 18: the Ready check says which camera the bloom on air shows (B1), and Stream Setup
opened from Settings brings Settings back when it closes (B8)."""

import os

import pytest

pytest.importorskip("PySide6.QtWidgets")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def _window(tmp_path, monkeypatch):
    import keyring
    from PySide6.QtCore import QCoreApplication, QSettings
    from PySide6.QtWidgets import QApplication

    monkeypatch.setattr(keyring, "get_password", lambda *a: None)
    QApplication.instance() or QApplication([])
    QCoreApplication.setOrganizationName("SprigCastGoingLiveB")
    QSettings().clear()
    from sprigcast.app.main_window import MainWindow
    from sprigcast.core.scene import Canvas, Scene, SceneCollection, SceneItem, SourceConfig

    col = SceneCollection(
        canvases=[Canvas(id="horizontal", width=1920, height=1080)],
        sources=[SourceConfig(id="cam", kind="camera", name="Facecam", settings={"name": "Facecam"}),
                 SourceConfig(id="bg", kind="color", name="Moss", settings={"color": "#224433ff"})],
        scenes=[Scene(id="main", name="Main", canvas="horizontal", items=[SceneItem(source="cam")]),
                Scene(id="brb", name="Be Right Back", canvas="horizontal", items=[SceneItem(source="bg")])],
        active_scenes={"horizontal": "brb"})
    return col, MainWindow(col, tmp_path / "s.json")


def test_the_camera_check_is_the_bloom_on_airs(tmp_path, monkeypatch):
    col, w = _window(tmp_path, monkeypatch)
    try:
        w.source_sizes["cam"] = (1920, 1080)
        assert w._cameras_on_air() == ([], [])  # Be Right Back on air: no camera in it
        check = next(c for c in w._garden_checks(w._garden_snapshot()) if c[0] == "Camera on")
        assert check[1] is None and "no camera" in check[2]
        col.active_scenes["horizontal"] = "main"
        assert w._cameras_on_air() == (["Facecam"], ["Facecam"])
        w.source_sizes["cam"] = (0, 0)
        check = next(c for c in w._garden_checks(w._garden_snapshot()) if c[0] == "Camera on")
        assert check[1] is False and check[2] == "No picture from Facecam"
    finally:
        w.close()


def test_stream_setup_from_settings_comes_back_to_settings(tmp_path, monkeypatch):
    from PySide6.QtWidgets import QApplication

    col, w = _window(tmp_path, monkeypatch)
    try:
        opened = []
        monkeypatch.setattr(w, "open_stream_setup", lambda *a, **k: opened.append("setup") or False)
        monkeypatch.setattr(w, "_open_settings", lambda tab="My Setup", output_id=None: opened.append(tab))
        w._stream_setup_from_settings()
        for _ in range(3):
            QApplication.processEvents()
        assert opened == ["setup", "Going Live/Destinations"]
    finally:
        w.close()
