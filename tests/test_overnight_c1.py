"""Dew's overnight list C, build 18: a new Camera opens nothing until one is picked (C1), and + Add opens the new
thing's settings as the Add window says, with no "double-click it" toast (C3)."""

import os

import pytest

pytest.importorskip("PySide6.QtWidgets")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from test_add_menu import _window  # noqa: E402


def test_none_picked_opens_none(monkeypatch, caplog):
    from sprigcast.sources import camera

    listed = []
    monkeypatch.setattr(camera, "list_cameras", lambda: listed.append(1) or [camera.CameraDevice(0, "", "")])
    assert camera.find_camera("", "") is None and listed == []  # not even listed, so never "the first camera"
    opened = []
    monkeypatch.setattr(camera._Feed, "start", lambda self, after=None: opened.append(self.id))
    source = camera.CameraSource("capture-3", {"blank": True, "name": "", "path": "", "only": "camera"})
    caplog.set_level("INFO")
    source.start()
    assert opened == [] and source.status == "no camera picked" and not camera._feeds.get(
        camera._feed_key(source.settings))
    assert "capture-3: no camera picked, so none is opened" in caplog.text
    source.update({**source.settings, "name": "Facecam", "path": "p0"})  # picked: it opens now
    assert opened == ["capture-3"] and "capture-3: a camera was picked, so it opens now" in caplog.text
    source.stop()
    asleep = camera.CameraSource("capture-4", {"name": "", "path": ""})
    asleep.update({"name": "Facecam", "path": "p0"})  # never started: picking doesn't open it
    assert opened == ["capture-3"]


def test_add_opens_the_new_things_settings(tmp_path, monkeypatch):
    from PySide6.QtWidgets import QApplication

    from sprigcast.sources import camera

    col, w = _window(tmp_path, monkeypatch)
    try:
        monkeypatch.setattr(camera, "list_cameras", lambda: [camera.CameraDevice(0, "Facecam", "p0")])
        asked = []
        monkeypatch.setattr(w, "_camera_dialog", lambda settings, source_id: asked.append(source_id) or None)
        w.selected_scene_id = "a"  # a bloom: the camera goes in a one-thing sprig of its own
        w._refresh_all()
        w._add_new("camera:camera", "Camera")
        added = next(c for c in col.sources if c.kind == "camera")
        assert w.prop_pick.text() == "Choose a Camera"  # the panel says none is open
        for _ in range(3):
            QApplication.processEvents()
        assert asked == [added.id]  # its settings opened, as the Add window says
        assert "Double-click" not in w.statusBar().currentMessage()
    finally:
        w.close()
