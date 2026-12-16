"""Fit, Fill, Stretch and Center work on what actually shows (user 2026-12-16: "placement of leaves ... user
friendly"). A sprig shown cropped on its bloom only shows part of its canvas, so those actions use that part, and a
leaf turned a quarter keeps its turn and is fitted by its turned box."""
import pytest

from sprigcast.core.scene import Canvas, PART_KIND, Scene, SceneCollection, SceneItem, SourceConfig


def _bb(item, size):
    pts = item.box(size)
    xs = [a for a, _ in pts]
    ys = [b for _, b in pts]
    return round(min(xs)), round(min(ys)), round(max(xs)), round(max(ys))


def _col(canvas, W, H):
    return SceneCollection(
        canvases=[Canvas(id="horizontal", width=1920, height=1080), Canvas(id="vertical", width=1080, height=1920)],
        sources=[SourceConfig(id="cam", kind="color", name="Cam", settings={"width": 1280, "height": 720}),
                 SourceConfig(id="p", kind=PART_KIND, name="Frame", settings={"scene": "fr"}),
                 SourceConfig(id="pic", kind="color", name="Pic", settings={"width": 800, "height": 800})],
        scenes=[Scene(id="b", name="B", canvas=canvas, items=[SceneItem(source="p", x=W / 2, y=H / 2, crop=(W // 2, H // 2, 0, 0))]),
                Scene(id="fr", name="Frame", canvas=canvas, kind="part",
                      items=[SceneItem(source="cam", x=100, y=100), SceneItem(source="pic", x=10, y=10, rotation=90)])],
        active_scenes={canvas: "b"})


def test_view_region_follows_the_crop():
    col = _col("horizontal", 1920, 1080)
    k, x, y, left, top, w, h = col.view_region(col.scene("fr"))
    assert (k, x, y) == (1.0, 0.0, 0.0)
    assert (round(left), round(top), round(w), round(h)) == (960, 540, 960, 540)


@pytest.mark.parametrize("canvas,W,H", [("horizontal", 1920, 1080), ("vertical", 1080, 1920)])
def test_actions_use_what_shows(tmp_path, monkeypatch, canvas, W, H):
    import keyring
    from PySide6.QtCore import QCoreApplication, QSettings
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(keyring, "get_password", lambda *a: None)
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName("ShownAreaTest")
    QSettings().clear()
    from sprigcast.app.main_window import MainWindow

    w = MainWindow(_col(canvas, W, H), tmp_path / "s.json")
    try:
        w.source_sizes = {"cam": (1280, 720), "pic": (800, 800), "p": (W, H)}
        w.last_bloom_id = "b"
        w.selected_scene_id = "fr"
        w._refresh_scenes(); w._refresh_sources(); w._show_part_editor(); app.processEvents()
        sc = w._scene()
        assert sc.id == "fr"
        ox, oy, cw, ch = w._shown_area(sc)
        assert (round(ox), round(oy), round(cw), round(ch)) == (W // 2, H // 2, W // 2, H // 2)
        assert w._snap_area(sc) is not None

        def select(src):
            idx = next(i for i, it in enumerate(sc.items) if it.source == src)
            w.source_list.setCurrentRow(len(sc.items) - 1 - idx); app.processEvents()
            return sc.items[idx]

        it = select("cam")
        w._fit_item(); l, t, r, b = _bb(it, (1280, 720))
        assert l >= W // 2 - 1 and t >= H // 2 - 1 and r <= W + 1 and b <= H + 1
        assert abs(r - l - W // 2) < 2 or abs(b - t - H // 2) < 2
        w._fill_item(); l, t, r, b = _bb(it, (1280, 720))
        assert all(abs(a - e) <= 2 for a, e in zip((l, t, r, b), (W // 2, H // 2, W, H)))
        w._stretch_item()
        assert _bb(it, (1280, 720)) == (W // 2, H // 2, W, H)
        w._reset_item_size(); w._center_item(); l, t, r, b = _bb(it, (1280, 720))
        assert abs((l + r) / 2 - W * 0.75) < 2 and abs((t + b) / 2 - H * 0.75) < 2

        it = select("pic"); it.crop = (0, 0, 0, 400)
        w._fit_item(); l, t, r, b = _bb(it, (800, 800))
        assert it.rotation == 90
        assert l >= W // 2 - 1 and r <= W + 1 and t >= H // 2 - 1 and b <= H + 1
        w._center_item(); l, t, r, b = _bb(it, (800, 800))
        assert abs((l + r) / 2 - W * 0.75) < 2 and abs((t + b) / 2 - H * 0.75) < 2
    finally:
        w.close()


@pytest.mark.parametrize("canvas,W,H", [("horizontal", 1920, 1080), ("vertical", 1080, 1920)])
def test_align_and_copy_place(tmp_path, monkeypatch, canvas, W, H):
    """Align puts a leaf flush to a side, or the middle, of what shows; Copy and Paste place and size carry a
    leaf's place onto another (OBS's Copy Transform)."""
    import keyring
    from PySide6.QtCore import QCoreApplication, QSettings
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(keyring, "get_password", lambda *a: None)
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName("ShownAreaTest")
    QSettings().clear()
    from sprigcast.app.main_window import MainWindow

    w = MainWindow(_col(canvas, W, H), tmp_path / "s.json")
    try:
        w.source_sizes = {"cam": (1280, 720), "pic": (800, 800), "p": (W, H)}
        w.last_bloom_id = "b"
        w.selected_scene_id = "fr"
        w._refresh_scenes(); w._refresh_sources(); w._show_part_editor(); app.processEvents()
        sc = w._scene()

        def select(src):
            idx = next(i for i, it in enumerate(sc.items) if it.source == src)
            w.source_list.setCurrentRow(len(sc.items) - 1 - idx); app.processEvents()
            return sc.items[idx]

        cam = select("cam")
        cam.scale = 0.25  # 320 x 180
        w._align_item("left"); w._align_item("top")
        assert _bb(cam, (1280, 720))[:2] == (W // 2, H // 2)
        w._align_item("right"); w._align_item("bottom")
        assert _bb(cam, (1280, 720))[2:] == (W, H)
        w._align_item("h_middle"); w._align_item("v_middle")
        l, t, r, b = _bb(cam, (1280, 720))
        assert abs((l + r) / 2 - W * 0.75) < 1 and abs((t + b) / 2 - H * 0.75) < 1
        w._copy_place()
        pic = select("pic")
        w._paste_place()
        assert (pic.x, pic.y, pic.scale, pic.rotation) == (cam.x, cam.y, cam.scale, cam.rotation)
    finally:
        w.close()


def test_dragging_snaps_to_the_safe_zones_clear_middle():
    from PySide6.QtWidgets import QApplication

    from sprigcast.app import safe_zones
    from sprigcast.app.preview import Preview

    QApplication.instance() or QApplication([])
    pv = Preview("vertical", "Vertical", (1080, 1920))
    pv.editable = True
    assert pv._snap_rects() == []
    choice = next(c for c in safe_zones.CHOICES if c != "Off" and safe_zones.clear_area(c, 1080, 1920))
    pv.safe_zones = choice
    assert pv._snap_rects() == [safe_zones.clear_area(choice, 1080, 1920)]
    pv.shown_area = (540, 960, 540, 960)
    assert pv._snap_rects()[0] == (540, 960, 540, 960)


def test_a_leaf_snaps_to_even_spacing():
    """Dragged between two leaves it stops halfway; past a row of two it stops one gap further (user 2026-12-16:
    placement as easy as other apps)."""
    from sprigcast.core import edit
    from sprigcast.core.scene import SceneItem

    others = [(0, 100, 200, 100), (600, 100, 200, 100)]  # two 200 x 100 leaves, a 400 px gap between them
    start = SceneItem(source="x", x=0, y=100)
    item = start.model_copy()
    edit.move(item, start, (100, 100), (348, 0), (1920, 1080), 8, others=others)
    assert item.x == 350  # 150 px either side
    assert {(m[1], m[2]) for m in edit.even_marks(item, (100, 100), others)} == {(200, 350), (450, 600)}
    row = [(0, 100, 200, 100), (300, 100, 200, 100)]  # a 100 px gap
    item = start.model_copy()
    edit.move(item, start, (100, 100), (604, 0), (1920, 1080), 8, others=row)
    assert item.x == 600
    item = start.model_copy()
    edit.move(item, start, (100, 100), (604, 500), (1920, 1080), 8, others=row)
    assert item.x == 604  # not level with them: no spacing snap
