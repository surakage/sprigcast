"""The leaf quick bar (user 2026-12-16 "quick bar with words"): Fit, Fill, Center, Align, Lock and Crop over the
picked leaf on Build's canvas. It sits above the leaf (below when there's no room), hides while dragging, and its
clicks reach the main window as Preview.quick_action."""

import pytest

pytest.importorskip("PySide6.QtWidgets")

from sprigcast.core.scene import Scene, SceneItem  # noqa: E402


@pytest.fixture
def preview():
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from sprigcast.app.preview import Preview

    p = Preview("main", "Main", (1920, 1080))
    p.resize(1100, 700)
    p.scene = Scene(id="b", name="Bloom", canvas="main", items=[SceneItem(source="cam", x=600, y=400, scale=0.5)])
    p.sizes = {"cam": (1280, 720)}
    p.selected_index = 0
    yield p
    p.deleteLater()


def _box_top(p):
    item, size = p._selected_item()
    return min(p.to_widget(x, y).y() for x, y in item.box(size))


def test_above_the_leaf_with_words(preview):
    rect, words = preview._quick_bar()
    assert words and rect.bottom() < _box_top(preview)


def test_below_when_no_room_above(preview):
    preview.scene.items[0].y = 0
    rect, _ = preview._quick_bar()
    item, size = preview._selected_item()
    assert rect.top() > max(preview.to_widget(x, y).y() for x, y in item.box(size))


def test_inside_when_it_fills_the_canvas(preview):
    item = preview.scene.items[0]
    item.x = item.y = 0
    item.scale = 1.5
    rect, _ = preview._quick_bar()
    assert preview.rect().contains(rect.toRect())


def test_icons_only_on_a_narrow_canvas(preview):
    preview.resize(330, 300)
    rect, words = preview._quick_bar()
    assert not words and rect.width() <= 322


def test_hidden_while_dragging_and_in_live(preview):
    from PySide6.QtCore import QPointF

    preview._drag = ("move", None, QPointF(0, 0), preview.scene.items[0].model_copy())
    assert preview._quick_bar() is None
    preview._drag = None
    preview.editable = False
    assert preview._quick_bar() is None


def test_clicks_reach_the_window(preview):
    from sprigcast.app import quick_bar

    got = []
    preview.quick_action.connect(lambda c, a: got.append(a))
    rect, words = preview._quick_bar()
    for key in ("fit", "fill", "center", "lock"):
        cell = quick_bar.cells(rect, words)[key]
        assert preview._quick_at(cell.center()) == key
        preview._quick_click(key)
    assert got == ["fit", "fill", "center", "lock"]


def test_locked_only_unlocks(preview):
    got = []
    preview.quick_action.connect(lambda c, a: got.append(a))
    preview.scene.items[0].locked = True
    for key in ("fit", "crop", "align"):
        preview._quick_click(key)
    assert got == [] and not preview.cropping()
    preview._quick_click("lock")
    assert got == ["lock"]


def test_crop_makes_handles_crop_until_esc(preview):
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QKeyEvent

    preview._quick_click("crop")
    assert preview.cropping()
    preview.selected_index = None
    assert not preview.cropping()  # another pick: back to resizing
    preview.selected_index = 0
    assert preview.cropping()
    preview.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier))
    assert not preview.cropping()


def test_align_grid_picks_a_side(preview):
    from sprigcast.app import quick_bar

    pop = quick_bar.AlignPop()
    got = []
    pop.picked.connect(got.append)
    pop.buttons["right"].click()
    assert got == ["right"] and [k for k, *_ in quick_bar.SIDES] == ["left", "h_middle", "right", "top",
                                                                       "v_middle", "bottom"]


def test_paints(preview):
    from PySide6.QtGui import QImage

    image = QImage(preview.size(), QImage.Format.Format_ARGB32)
    preview.render(image)
    preview.scene.items[0].locked = True
    preview.render(image)


def test_main_window_runs_the_actions(tmp_path, monkeypatch):
    import keyring
    from PySide6.QtCore import QCoreApplication, QSettings
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(keyring, "get_password", lambda *a: None)
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName("QuickBarTest")
    QSettings().clear()
    from sprigcast.app.main import load_collection
    from sprigcast.app.main_window import MainWindow
    from sprigcast.core.scene import SourceConfig

    col = load_collection(tmp_path / "s.json")
    w = MainWindow(col, tmp_path / "s.json")
    try:
        show = w._scene()
        col.sources.append(SourceConfig(id="qb", kind="color", name="QB", settings={"width": 640, "height": 360}))
        show.items.append(SceneItem(source="qb", x=5, y=5))
        w.source_sizes["qb"] = (640, 360)
        w._refresh_sources()
        w.source_list.setCurrentRow(0)
        app.processEvents()
        item = w._item()
        assert item is show.items[-1]
        canvas = col.canvas(show.canvas)
        w._on_quick_action(show.canvas, "align:right")
        assert round(item.x + 640 * item.scale) == canvas.width
        w._on_quick_action(show.canvas, "fit")
        assert round(item.scale * 640) == canvas.width
        w._on_quick_action(show.canvas, "lock")
        assert w._item() is item and item.locked
        x = item.x
        w._on_quick_action(show.canvas, "align:left")
        assert item.x == x  # locked: left alone
        w._on_quick_action(show.canvas, "lock")
        assert not item.locked
    finally:
        w.close()
        w.deleteLater()


def test_never_across_a_tall_leaf_on_a_short_canvas():
    """(Lichen, build 16: Vertical canvas in a short window) with no room above or below, the bar sat inside the
    picked leaf and hid most of it: now it folds into two rows beside the leaf."""
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from sprigcast.app.preview import Preview

    p = Preview("main", "Main", (1080, 1920))
    p.sizes = {"cam": (400, 1600)}
    p.scene = Scene(id="b", name="B", canvas="main", items=[SceneItem(source="cam", x=340, y=160, scale=1.0)])
    p.selected_index = 0
    p.resize(1000, 260)
    try:
        rect, _words = p._quick_bar()
        item, size = p._selected_item()
        ys = [p.to_widget(x, y).y() for x, y in item.box(size)]
        xs = [p.to_widget(x, y).x() for x, y in item.box(size)]
        assert rect.left() > max(xs) or rect.right() < min(xs)  # beside the leaf: none of it covered
        assert p.rect().contains(rect.toRect())
        from sprigcast.app import quick_bar

        spots = quick_bar.cells(rect, _words)
        assert len({round(r.top()) for r in spots.values()}) == 2  # two rows of three
        assert all(rect.contains(r) for r in spots.values())
    finally:
        p.deleteLater()
