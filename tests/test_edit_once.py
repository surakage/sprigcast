"""The edit-once line (user 2026-12-16): editing a sprig other blooms show too says so over the canvas, with Copy
Just for This Bloom."""

import pytest

pytest.importorskip("PySide6.QtWidgets")


def _window(tmp_path, monkeypatch, blooms=("A", "B", "C")):
    import keyring
    from PySide6.QtCore import QCoreApplication, QSettings
    from PySide6.QtWidgets import QApplication

    monkeypatch.setattr(keyring, "get_password", lambda *a: None)
    QApplication.instance() or QApplication([])
    QCoreApplication.setOrganizationName("SprigCastEditOnceTest")
    QSettings().clear()
    from sprigcast.app.main_window import MainWindow
    from sprigcast.core.scene import PART_KIND, Canvas, Scene, SceneCollection, SceneItem, SourceConfig

    sources = [SourceConfig(id="cam", kind="camera", name="Face Cam")]
    scenes = [Scene(id="p", name="Webcam Frame", canvas="horizontal", kind="part", items=[SceneItem(source="cam")])]
    for name in blooms:
        sid = name.lower()
        sources.append(SourceConfig(id=f"use-{sid}", kind=PART_KIND, name="Webcam Frame", settings={"scene": "p"}))
        scenes.append(Scene(id=sid, name=name, canvas="horizontal", items=[SceneItem(source=f"use-{sid}")]))
    col = SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080)], sources=sources,
                          scenes=scenes, active_scenes={"horizontal": "a"})
    w = MainWindow(col, tmp_path / "scenes.json")
    w._set_mode("build")
    return col, w


def _open_sprig(w, bloom="a"):
    w.last_bloom_id = bloom
    w.selected_scene_id = "p"
    w._refresh_sources()


def test_says_the_other_blooms_and_offers_a_copy(tmp_path, monkeypatch):
    col, w = _window(tmp_path, monkeypatch)
    try:
        _open_sprig(w)
        line = w.build_stage.edit_once
        assert not line.isHidden() and "2 other blooms" in line.words.text()
        assert not line.button.isHidden() and "B" in line.words.toolTip()
        line.button.click()
        assert w._scene().id != "p"  # now editing the copy
        assert line.isHidden()  # the copy is only in A
        assert [s.id for s in col.part_uses("p")] == ["b", "c"]
    finally:
        w.close()


def test_one_other_bloom_is_named(tmp_path, monkeypatch):
    col, w = _window(tmp_path, monkeypatch, ("A", "Just Chatting"))
    try:
        _open_sprig(w)
        assert "Just Chatting" in w.build_stage.edit_once.words.text()
    finally:
        w.close()


def test_hidden_for_a_sprig_only_here_and_for_a_bloom(tmp_path, monkeypatch):
    col, w = _window(tmp_path, monkeypatch, ("A",))
    try:
        _open_sprig(w)
        assert w.build_stage.edit_once.isHidden()
        w.selected_scene_id = "a"
        w._refresh_sources()
        assert w.build_stage.edit_once.isHidden()
    finally:
        w.close()
