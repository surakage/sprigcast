"""(user 2026-12-16) a sprig added to a bloom goes in its twin on the other canvas too, leaves stay on the canvas
they're added on; and no two blooms, sprigs or leaves share a name."""
from sprigcast.core.scene import Canvas, PART_KIND, Scene, SceneCollection, SceneItem, SourceConfig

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


def test_a_sprig_goes_in_both_blooms_but_leaves_stay_where_added(tmp_path, monkeypatch):
    """(user 2026-12-16 "single sprigs can be added but leaves added to those sprigs should not be added to both
    unless i set them up")"""
    col = _pair()
    col.scenes += [Scene(id="fr", name="Frame", canvas=H, kind="part"),
                   Scene(id="ss", name="Soon", canvas=H, kind="part"),
                   Scene(id="ss-v", name="Soon", canvas=V, kind="part", shape_of="ss")]
    w = _window(tmp_path, monkeypatch, col)
    try:
        w._pick_bloom("b")
        w._add_from_class("text", "Text")
        sprig = col.leaf_sprig(col.scene("b"))
        assert [col.source(i.source).kind for i in sprig.items] == ["text"]
        assert col.leaf_sprig(col.scene("bv")) is None  # the vertical bloom is set up on its own
        w._add_part_source("fr", "b")  # a horizontal-only sprig: fitted inside the tall canvas, shape kept
        w._add_part_source("ss", "b")  # one with a tall layout: fills it
        placed = {col.part_of(col.source(i.source)).id: i for i in col.scene("bv").items}
        assert set(placed) == {"fr", "ss"}
        assert round(1920 * placed["fr"].scale) == 1080 and round(placed["fr"].y) == 656
        assert (placed["ss"].x, placed["ss"].y, placed["ss"].scale) == (0, 0, 1.0)
        w._add_part_source("ss", "b")  # already in the twin: not placed twice there
        assert sum(1 for i in col.scene("bv").items if col.part_of(col.source(i.source)).id == "ss") == 1
    finally:
        w.close()


def test_names_are_never_shared(tmp_path, monkeypatch):
    col = _pair()
    col.sources.append(SourceConfig(id="cam", kind="color", name="Camera"))
    assert col.free_name("camera", "leaf") == "camera"  # (user 2027-01-02) in no bloom: it doesn't hold the name
    col.scene("b").items.append(SceneItem(source="cam"))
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


def test_text_from_add_starts_a_little_in_from_the_corner(tmp_path, monkeypatch):
    """(Maple, build 16) + Add's Text sat at 0, 0 on both canvases; the Control API put it 5% in."""
    col = _pair()
    w = _window(tmp_path, monkeypatch, col)
    try:
        for bloom in ("b", "bv"):
            w._pick_bloom(bloom)
            w._add_blank("text", "Text")
            sprig = col.leaf_sprig(col.scene(bloom))
            item = sprig.items[-1]
            assert col.source(item.source).kind == "text"
            canvas = col.canvas(sprig.canvas)
            assert item.x == round(canvas.width * 0.05, 2) and item.y > 0
    finally:
        w.close()
