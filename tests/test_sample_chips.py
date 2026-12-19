"""(Dew, 0.6 test build 5) a "Sample" chip sat on the card above it when sample cards were stacked: each chip now
goes beside its own box, clear of every other sample's box and chip."""

from PySide6.QtCore import QRectF
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QApplication

from sprigcast.app.preview import Preview
from sprigcast.core.scene import Scene, SceneItem

APP = QApplication.instance() or QApplication([])


def _grey(w: int, h: int) -> QImage:
    image = QImage(w, h, QImage.Format.Format_RGBA8888_Premultiplied)
    image.fill(QColor(90, 90, 90))
    return image


def test_stacked_sample_cards_keep_their_chips_off_each_other(monkeypatch):
    preview = Preview("main", "Main", (1920, 1080))
    preview.show_samples = True
    preview.show_title = False
    preview.show_zoom_bar = False
    preview.resize(960, 540)
    preview.set_frame(bytes([0, 0, 0, 255]) * (960 * 540), 960, 540, (1920, 1080))
    preview.editable = True
    # three cards stacked down the left with 8 px gaps (Goal, Ads Soon, Break on NC Gaming)
    items = [SceneItem(source=f"c{i}", x=40, y=160 + i * 208) for i in range(3)]
    preview.scene = Scene(id="b", name="B", canvas="main", kind="part", items=items)
    preview.sizes = {f"c{i}": (400, 200) for i in range(3)}
    preview.statuses = {f"c{i}": "idle" for i in range(3)}
    preview.samples = {f"c{i}": (_grey(400, 200), f"Card {i}") for i in range(3)}
    placed: list[QRectF] = []
    real = QPainter.drawRoundedRect

    def spy(painter, rect, *args):
        if isinstance(rect, QRectF) and rect.height() == 18:
            placed.append(QRectF(rect))
        return real(painter, rect, *args)

    monkeypatch.setattr(QPainter, "drawRoundedRect", spy)
    preview.grab()
    boxes = []
    for item in items:
        a = preview.to_widget(item.x, item.y)
        b = preview.to_widget(item.x + 400, item.y + 200)
        boxes.append(QRectF(a, b))
    assert len(placed) == 3, placed
    for chip in placed:
        assert sum(chip.intersects(box) for box in boxes) == 0, (chip, boxes)
    assert not any(placed[i].intersects(placed[j]) for i in range(3) for j in range(i + 1, 3))


def test_a_plugin_the_engine_never_opened_shows_its_sample_at_the_samples_size(monkeypatch):
    """Dew, build 18: Break & End Guard's sprig opened from the Sprigs list stayed empty on Horizontal: the engine
    hadn't opened it, so it had no status and no size, and the sample the window painted was never drawn."""
    preview = Preview("main", "Main", (1920, 1080))
    preview.show_samples = True
    preview.show_title = False
    preview.show_zoom_bar = False
    preview.resize(960, 540)
    preview.set_frame(bytes([0, 0, 0, 255]) * (960 * 540), 960, 540, (1920, 1080))
    preview.scene = Scene(id="b", name="B", canvas="main", kind="part", items=[SceneItem(source="guard", x=40, y=40)])
    preview.sizes, preview.statuses = {}, {}
    preview.samples = {"guard": (_grey(400, 200), "Break & End Guard")}
    drawn = []
    monkeypatch.setattr(Preview, "_paint_sample_in", lambda self, p, sid, shape, clip=None: drawn.append(
        (sid, round(shape.boundingRect().width()))))
    preview.grab()
    assert [sid for sid, _ in drawn] == ["guard"] and 180 <= drawn[0][1] <= 210  # 400 canvas px, about half
