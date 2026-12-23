"""(user 2026-12-16) Picking and placing on the canvas: clicking the picked leaf again picks the one under it, arrow
nudges show the X/Y pill, and leaves can snap to the thirds lines."""
from sprigcast.core import edit
from sprigcast.core.scene import SceneItem


def _items():
    # bottom to top: a small camera, then a full-canvas page over it
    return [SceneItem(source="cam", x=100, y=100), SceneItem(source="page")], {"cam": (320, 180), "page": (1920, 1080)}


def test_clicking_again_picks_the_leaf_underneath():
    items, sizes = _items()
    assert edit.hits(items, sizes, (150, 150)) == [1, 0]
    assert edit.next_under(items, sizes, (150, 150), 1) == 0  # the page is picked: next is the camera
    assert edit.next_under(items, sizes, (150, 150), 0) == 1  # round to the top again
    assert edit.next_under(items, sizes, (1500, 900), 1) == 1  # only the page there
    assert edit.next_under(items, sizes, (150, 150), None) == 1


def test_snapping_to_thirds():
    start = SceneItem(source="x", x=0, y=0)
    item = start.model_copy()
    edit.move(item, start, (200, 100), (535, 300), (1920, 1080), 8, center=False, thirds=True)
    assert item.x == 540  # the middle onto the first thirds line (640)
    item = start.model_copy()
    edit.move(item, start, (200, 100), (535, 300), (1920, 1080), 8, center=False)
    assert item.x == 535  # off: no thirds
    assert (0, 640.0) in edit.snap_guides(SceneItem(source="x", x=640, y=0), (200, 100), (1920, 1080),
                                         center=False, thirds=True)


def test_preview_picks_underneath_and_shows_the_nudge_pill(monkeypatch):
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QKeyEvent
    from PySide6.QtWidgets import QApplication

    from sprigcast.app.preview import Preview
    from sprigcast.core.scene import Scene

    QApplication.instance() or QApplication([])
    pv = Preview("horizontal", "Horizontal", (1920, 1080))
    items, sizes = _items()
    pv.scene = Scene(id="s", name="S", canvas="horizontal", kind="part", items=items)
    pv.sizes = dict(sizes)
    pv.editable = True
    pv.selected_index = 1
    picked = []
    pv.selected.connect(lambda _c, i: picked.append(i))
    pv._pick_under((150, 150))
    assert pv.selected_index == 0 and picked == [0]
    pv._cycle_cancelled = True  # a double-click came: nothing changes
    pv._pick_under((150, 150))
    assert pv.selected_index == 0
    assert not pv._nudging()
    pv.keyPressEvent(QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_Right, Qt.KeyboardModifier.ShiftModifier))
    assert items[0].x == 110 and pv._nudging()


def test_start_from_the_other_canvas():
    """(user 2026-12-16) only when asked: a leaf takes its place from the other canvas, scaled, same corner."""
    from sprigcast.core.scene import Canvas, Scene, SceneCollection, SourceConfig

    col = SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080),
                                    Canvas(id="vertical", width=1080, height=1920)],
                          sources=[SourceConfig(id="cam", kind="color", name="Cam"),
                                   SourceConfig(id="pic", kind="color", name="Pic")],
                          scenes=[Scene(id="f", name="F", canvas="horizontal", kind="part",
                                        items=[SceneItem(source="cam", x=1600, y=40, scale=0.25)]),
                                  Scene(id="f-v", name="F", canvas="vertical", kind="part", shape_of="f",
                                        items=[SceneItem(source="cam"), SceneItem(source="pic", x=5)])])
    wide, tall = col.scene("f"), col.scene("f-v")
    assert col.layout_from(tall, wide, {"cam": (1280, 720)}) == 1
    cam = tall.items[0]
    assert abs(cam.scale - 0.25 * 1080 / 1920) < 1e-9
    w = 1280 * cam.scale
    assert abs(cam.x + w - 1080) < 1080 * 0.02  # still against the right edge, near the top
    assert cam.y < 100
    assert tall.items[1].x == 5  # not on the other canvas: left alone


def test_ctrl_b_switches_between_a_bloom_and_its_sprig(tmp_path, monkeypatch):
    import keyring
    from PySide6.QtCore import QCoreApplication, QSettings
    from PySide6.QtWidgets import QApplication

    from sprigcast.core.scene import Canvas, Scene, SceneCollection

    QApplication.instance() or QApplication([])
    monkeypatch.setattr(keyring, "get_password", lambda *a: None)
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName("QuickSwitchTest")
    QSettings().clear()
    from sprigcast.app.main_window import MainWindow

    col = SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080)],
                          scenes=[Scene(id="b", name="B", canvas="horizontal"),
                                  Scene(id="fr", name="Frame", canvas="horizontal", kind="part")])
    w = MainWindow(col, tmp_path / "s.json")
    try:
        w.mode = "build"
        w._pick_bloom("b")
        w.selected_scene_id = "fr"; w._refresh_scenes(); w._show_part_editor()
        w._quick_switch()
        assert w._scene().id == "b"
        w._quick_switch()
        assert w._scene().id == "fr"
    finally:
        w.close()


def test_keep_away_from_edges_snaps_a_little_in_and_only_when_picked(monkeypatch):
    """(Petal README 13 cv=drag) 48 px in on a 1080 canvas, the same share on others; off unless picked."""
    from PySide6.QtCore import QSettings

    from sprigcast.app import preview

    assert preview.edge_margin(1920, 1080) == 48 and preview.edge_margin(1080, 1920) == 48
    assert preview.edge_margin(1280, 720) == 32
    QSettings().remove("editing/snap_margin")
    assert preview.snap_settings()["margin"] is False  # snapping is as it always was until it's picked
    margin = [(48, 48, 1920 - 96, 1080 - 96)]
    start = SceneItem(source="x", x=0, y=0)
    item = start.model_copy()
    edit.move(item, start, (200, 100), (44, 300), (1920, 1080), 8, center=False, others=margin)
    assert item.x == 48
    assert (0, 48.0) in edit.snap_guides(item, (200, 100), (1920, 1080), center=False, others=margin)
