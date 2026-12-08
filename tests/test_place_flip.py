"""(user 2026-12-06) "transforms should have the option to flip horizontal axis or vertical in the transform area"."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def test_flips_fold_into_the_half_turn_hang_uses():
    from sprigcast.core.filters import VideoEffects, with_flips

    plain = VideoEffects()
    assert with_flips(plain, False, False) is plain
    assert with_flips(plain, True, False).tilt[:2] == (0.0, 180.0)  # mirrored: half a turn about the upright line
    assert with_flips(plain, False, True).tilt[:2] == (180.0, 0.0)  # upside down: half a lean
    both = with_flips(plain, True, True)
    assert both.tilt[:2] == (180.0, 180.0) and both.active


def test_a_saved_item_keeps_its_flips():
    from sprigcast.core.scene import SceneItem

    item = SceneItem(source="cam", flip_x=True)
    again = SceneItem.model_validate(item.model_dump())
    assert again.flip_x and not again.flip_y
    assert not SceneItem(source="old").flip_x  # gardens from before have none


def test_place_has_flip_buttons_that_flip_the_selected_leaf(tmp_path, monkeypatch):
    pytest.importorskip("PySide6.QtWidgets")
    import keyring
    from PySide6.QtWidgets import QApplication

    monkeypatch.setattr(keyring, "get_password", lambda *a: None)
    _app = QApplication.instance() or QApplication([])
    from sprigcast.app.main_window import MainWindow
    from sprigcast.core.scene import Canvas, Scene, SceneCollection, SceneItem, SourceConfig

    col = SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080)],
                          sources=[SourceConfig(id="bg", kind="color", name="Moss", settings={"color": "#224433ff"})],
                          scenes=[Scene(id="a", name="A", canvas="horizontal", items=[SceneItem(source="bg")])],
                          active_scenes={"horizontal": "a"})
    w = MainWindow(col, tmp_path / "scenes.json")
    try:
        w.selected_scene_id = "a"
        monkeypatch.setattr(w, "_item", lambda: col.scenes[0].items[0])
        w.flip_buttons["flip_x"].setChecked(True)
        assert col.scenes[0].items[0].flip_x and not col.scenes[0].items[0].flip_y
        w.flip_buttons["flip_y"].setChecked(True)
        w.flip_buttons["flip_x"].setChecked(False)
        assert not col.scenes[0].items[0].flip_x and col.scenes[0].items[0].flip_y
        w._show_spin_values(col.scenes[0].items[0])
        assert w.flip_buttons["flip_y"].isChecked() and not w.flip_buttons["flip_x"].isChecked()
    finally:
        w.close()


def test_the_transform_menu_flips_too(tmp_path, monkeypatch):
    """(user 2026-12-08) "add flip to the sub menu for transform as well"."""
    pytest.importorskip("PySide6.QtWidgets")
    import keyring
    from PySide6.QtWidgets import QApplication

    monkeypatch.setattr(keyring, "get_password", lambda *a: None)
    _app = QApplication.instance() or QApplication([])
    from sprigcast.app.main_window import MainWindow
    from sprigcast.core.scene import Canvas, Scene, SceneCollection, SceneItem, SourceConfig

    col = SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080)],
                          sources=[SourceConfig(id="bg", kind="color", name="Moss", settings={"color": "#224433ff"})],
                          scenes=[Scene(id="a", name="A", canvas="horizontal", items=[SceneItem(source="bg")])],
                          active_scenes={"horizontal": "a"})
    w = MainWindow(col, tmp_path / "scenes.json")
    try:
        w.selected_scene_id = "a"
        monkeypatch.setattr(w, "_item", lambda: col.scenes[0].items[0])
        menu = w._source_menu(True)
        transform = next(a.menu() for a in menu.actions() if a.menu() and "Transform" in a.text())
        flips = {a.text(): a for a in transform.actions() if a.text().startswith("Flip")}
        assert set(flips) == {"Flip Horizontal", "Flip Vertical"}
        flips["Flip Vertical"].setChecked(True)
        assert col.scenes[0].items[0].flip_y and w.flip_buttons["flip_y"].isChecked()
        assert w.pin_grid.bare and w.bounds_grid.bare  # just the dots, no box (user 2026-12-08)
    finally:
        w.close()
