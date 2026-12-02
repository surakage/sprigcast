"""Tester row 104: with nothing picked in Build, the inspector kept the last leaf's size line ("1920x96")."""

import os

import keyring
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")


@pytest.fixture
def qapp():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def test_size_line_goes_when_nothing_is_picked(qapp, tmp_path, monkeypatch):
    from sprigcast.app.main_window import MainWindow
    from sprigcast.core.scene import Canvas, Scene, SceneCollection, SceneItem, SourceConfig

    monkeypatch.setattr(keyring, "get_password", lambda *a: None)
    col = SceneCollection(
        canvases=[Canvas(id="horizontal", width=1920, height=1080)],
        sources=[SourceConfig(id="t", kind="text", name="T", settings={"text": "hi"})],
        scenes=[Scene(id="a", name="A", canvas="horizontal", items=[SceneItem(source="t")])],
        active_scenes={"horizontal": "a"})
    w = MainWindow(col, tmp_path / "scenes.json")
    try:
        w.source_sizes["t"] = (1920, 96)
        w.source_list.setCurrentRow(0)
        assert w.prop_status.text() == "1920×96"
        w.source_list.clearSelection()  # Ctrl+click on the picked row: it stays current, picked no more
        assert w._item() is None and w.prop_status.text() == ""
        # nothing picked: no greyed Filters floating over the sloth (user's Mac, 2026-12-02)
        assert w.prop_filters.isHidden() and w.prop_status.isHidden()
        w.source_list.setCurrentRow(0)
        w.source_list.setCurrentRow(-1)
        assert w.prop_status.text() == ""
    finally:
        w.close()
