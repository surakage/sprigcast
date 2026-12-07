"""Build's canvas shows an idle plugin's sample even when the plugin sits in its own sprig (user 2026-12-06: most
plugins showed nothing on the canvas, because plugins live in sprigs of their own)."""

from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication

from sprigcast.app.preview import Preview
from sprigcast.core.scene import Scene, SceneItem

APP = QApplication.instance() or QApplication([])


def _red(w: int, h: int) -> QImage:
    image = QImage(w, h, QImage.Format.Format_RGBA8888_Premultiplied)
    image.fill(QColor(255, 0, 0))
    return image


def _canvas(placement: SceneItem, inner: SceneItem | None) -> tuple[Preview, QImage]:
    preview = Preview("main", "Main", (1920, 1080))
    preview.show_samples = True
    preview.show_title = False
    preview.show_zoom_bar = False
    preview.transparent = False
    preview.resize(960, 540)
    black = bytes([0, 0, 0, 255]) * (960 * 540)  # opaque: the canvas paints over its own area
    preview.set_frame(black, 960, 540, (1920, 1080))
    preview.editable = True
    preview.scene = Scene(id="b", name="B", canvas="main", kind="part", items=[placement])  # a sprig open
    preview.sizes = {"spot": (1920, 1080), "leaf": (400, 200)}
    preview.statuses = {"spot": "ok", "leaf": "idle"}
    preview.samples = {"leaf": (_red(400, 200), "Leaf")}
    preview.sprig_insides = {"spot": [inner]} if inner is not None else {}
    return preview, preview.grab().toImage()


def _reddish(image: QImage, canvas_x: float, canvas_y: float, preview: Preview) -> bool:
    point = preview.to_widget(canvas_x, canvas_y)
    dpr = image.devicePixelRatio() or 1.0
    colour = image.pixelColor(int(point.x() * dpr), int(point.y() * dpr))
    return colour.red() > 150 and colour.green() < 90 and colour.blue() < 90


def test_sample_of_a_plugin_in_its_own_sprig_shows_where_it_sits():
    preview, image = _canvas(SceneItem(source="spot"), SceneItem(source="leaf", x=1400, y=800))
    assert _reddish(image, 1600, 900, preview)
    assert not _reddish(image, 300, 300, preview)


def test_the_sprigs_own_place_moves_its_sample():
    preview, image = _canvas(SceneItem(source="spot", x=-1000, y=-600), SceneItem(source="leaf", x=1400, y=800))
    assert _reddish(image, 600, 300, preview)
    assert not _reddish(image, 1600, 900, preview)


def test_cut_to_the_sprigs_crop():
    # the sprig cropped to the left half of its picture: the sample on its right half doesn't show
    preview, image = _canvas(SceneItem(source="spot", crop=(0, 0, 960, 0)), SceneItem(source="leaf", x=1400, y=800))
    assert not _reddish(image, 1600, 900, preview)


def test_nothing_without_idle_plugins_inside():
    preview, image = _canvas(SceneItem(source="spot"), None)
    assert not _reddish(image, 1600, 900, preview)


def test_samples_off_shows_only_the_picked_one():
    preview, _ = _canvas(SceneItem(source="spot"), SceneItem(source="leaf", x=1400, y=800))
    preview.show_samples = False
    assert not _reddish(preview.grab().toImage(), 1600, 900, preview)
    preview.selected_index = 0  # the plugin's sprig picked: its sample shows so it can be placed
    assert _reddish(preview.grab().toImage(), 1600, 900, preview)


def test_the_canvas_menu_switch_reaches_every_canvas(monkeypatch):
    from sprigcast.app import preview as preview_module

    saved = {}
    monkeypatch.setattr("PySide6.QtCore.QSettings.setValue", lambda self, k, v: saved.__setitem__(k, v))
    one, _ = _canvas(SceneItem(source="spot"), None)
    two, _ = _canvas(SceneItem(source="spot"), None)
    preview_module.set_show_samples(False)
    assert saved[preview_module.SAMPLES_KEY] is False
    assert not one.show_samples and not two.show_samples


def test_a_bloom_shows_only_the_picked_ones_sample():
    """User 2026-12-06: samples show on sprigs (to arrange plugins in nested scenes), not on blooms."""
    preview, _ = _canvas(SceneItem(source="spot"), SceneItem(source="leaf", x=1400, y=800))
    preview.scene = Scene(id="b", name="B", canvas="main", items=preview.scene.items)  # a bloom
    assert not _reddish(preview.grab().toImage(), 1600, 900, preview)
    preview.selected_index = 0
    assert _reddish(preview.grab().toImage(), 1600, 900, preview)
