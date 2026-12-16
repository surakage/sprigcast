"""(user 2026-12-16 "add it to both and name it for both") a new leaf goes on both canvases, as one leaf with one
name; and no two blooms, sprigs or leaves share a name."""
from sprigcast.core.scene import Canvas, PART_KIND, Scene, SceneCollection, SourceConfig

H, V = "horizontal", "vertical"


def _window(tmp_path, monkeypatch, col):
    import keyring
    from PySide6.QtCore import QCoreApplication, QSettings
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    monkeypatch.setattr(keyring, "get_password", lambda *a: None)
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName("AddToBothTest")
    QSettings().clear()
    import sprigcast.app.main_window as mw

    monkeypatch.setattr(mw, "modal", lambda dialog: True)
    return mw.MainWindow(col, tmp_path / "s.json")


def _pair():
    return SceneCollection(canvases=[Canvas(id=H, width=1920, height=1080), Canvas(id=V, width=1080, height=1920)],
                           scenes=[Scene(id="b", name="Main", canvas=H),
                                   Scene(id="bv", name="Main (Vertical)", canvas=V, linked_to="b")],
                           active_scenes={H: "b", V: "bv"})


def test_a_new_leaf_goes_on_both_canvases(tmp_path, monkeypatch):
    col = _pair()
    w = _window(tmp_path, monkeypatch, col)
    try:
        w._pick_bloom("b")
        w._add_from_class("text", "Text")
        w._add_item(SourceConfig(id="pic", kind="color", name="Pic", settings={"width": 1280, "height": 720}))
        w._place_new_sources({"pic": (1280, 720)})
        sprig = col.leaf_sprig(col.scene("b"))
        tall = col.shape_for(col.leaf_sprig(col.scene("bv")), V)
        assert tall.canvas == V and col.main_part(tall) is col.main_part(sprig)
        wide = col.shape_for(sprig, H)
        for layout in (wide, tall):
            kinds = [col.source(i.source).kind for i in layout.items]
            assert kinds == ["text", "color"]
        assert len([c for c in col.sources if c.kind == "text"]) == 1  # one leaf, one name on both
        text_w, text_t = wide.items[0], tall.items[0]
        assert (text_w.x, text_w.y) == (96, 54) and (text_t.x, text_t.y) == (54, 230.4)
        pic_t = tall.items[1]
        assert round(1280 * pic_t.scale) == 1080  # placed by the tall canvas's rules: as wide as it
    finally:
        w.close()


def test_names_are_never_shared(tmp_path, monkeypatch):
    col = _pair()
    col.sources.append(SourceConfig(id="cam", kind="color", name="Camera"))
    assert col.free_name("camera", "leaf") == "camera 2"
    assert col.free_name("Camera", "leaf", col.source("cam")) == "Camera"  # its own name is free to it
    assert col.free_name("Main", "bloom") == "Main 2"
    assert col.free_name("Main", "bloom", col.scene("bv")) == "Main"  # its twin on the other canvas shares it
    assert col.free_name("Main", "sprig") == "Main"  # a bloom's own sprig may share its name
    w = _window(tmp_path, monkeypatch, col)
    try:
        w._pick_bloom("b")
        w._add_item(SourceConfig(id="cam2", kind="color", name="Camera"))
        assert col.source("cam2").name == "Camera 2"
        w._set_sound_name("cam2", "Camera")
        assert col.source("cam2").name == "Camera 2"
        sprig = col.leaf_sprig(col.scene("b"))
        other = Scene(id="s2", name="Frame", canvas=H, kind="part")
        col.scenes.append(other)
        w._name_scene(other, sprig.name)
        assert other.name == f"{sprig.name} 2"
        assert all(c.kind != PART_KIND or c.name for c in col.sources)
    finally:
        w.close()


def test_a_nested_sprig_is_set_up_on_each_canvas_on_its_own(tmp_path, monkeypatch):
    """(user 2026-12-16 "only add to both if [a bloom] but setting up the nested scenes should be separate")"""
    col = _pair()
    col.scenes += [Scene(id="fr", name="Frame", canvas=H, kind="part"),
                   Scene(id="fr-v", name="Frame", canvas=V, kind="part", shape_of="fr")]
    w = _window(tmp_path, monkeypatch, col)
    try:
        w.last_bloom_id = "b"
        w.selected_scene_id = "fr"
        w._refresh_scenes(); w._show_part_editor()
        assert w._scene().id == "fr"
        w._add_item(SourceConfig(id="pic", kind="color", name="Pic", settings={"width": 100, "height": 100}))
        assert [i.source for i in col.scene("fr").items] == ["pic"]
        assert col.scene("fr-v").items == []
    finally:
        w.close()
