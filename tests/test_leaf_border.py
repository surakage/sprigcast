"""The picked leaf's border sits right beside its own pixels (user 2026-12-22 "make sure it is accurate to the pixel
around the leaf")."""

import random

import numpy as np
import pytest

pytest.importorskip("PySide6.QtWidgets")

from PySide6.QtCore import QPointF

from sprigcast.app import leaf_border
from sprigcast.core.scene import Scene, SceneItem


def _picture(w, h, box, alpha=255):
    pixels = np.zeros((h, w, 4), dtype=np.uint8)
    pixels[box[1]:box[3], box[0]:box[2]] = (200, 100, 50, alpha)
    return pixels


def test_the_solid_part_of_a_picture():
    pixels = _picture(100, 60, (4, 5, 97, 59))
    pixels[1:3, 1:3] = (0, 0, 0, 60)  # a soft shadow isn't the leaf
    assert leaf_border.ink_of(pixels) == (4, 5, 97, 59)
    assert leaf_border.ink_of(np.zeros((9, 9, 4), np.uint8)) is None and leaf_border.ink_of(None) is None
    assert leaf_border.scaled((4, 5, 97, 59), (100, 60), (200, 120)) == (8, 10, 194, 118)


def test_a_thin_clear_rim_is_left_out_and_empty_room_is_not():
    none = (0, 0, 0, 0)
    assert leaf_border.trimmed((100, 50), none, (4, 5, 98, 50)) == pytest.approx((.04, .1, .98, 1))
    assert leaf_border.trimmed((400, 300), none, (4, 200, 396, 296)) == (0, 0, 1, 1)  # a chat: its room is its own
    assert leaf_border.trimmed((100, 50), (10, 0, 0, 0), (4, 0, 100, 50)) == (0, 0, 1, 1)  # cropped past its rim
    assert leaf_border.trimmed((100, 50), none, None) == (0, 0, 1, 1)


def test_an_unturned_box_is_whole_pixels_and_a_turned_one_is_not():
    def corners(x, y, w, h):
        return [QPointF(x, y), QPointF(x + w, y), QPointF(x, y + h), QPointF(x + w, y + h)]

    assert leaf_border.edges(corners(10.4, 20.6, 30.3, 9.7), 1.0).getRect() == (10, 21, 31, 9)
    assert leaf_border.edges(corners(10.4, 20.6, 30.3, 9.7), 2.0).getRect() == (10.5, 20.5, 30, 10)
    turned = [QPointF(0, 0), QPointF(10, 2), QPointF(-2, 10), QPointF(8, 12)]
    assert leaf_border.edges(turned, 1.0) is None


@pytest.mark.parametrize("size", [(701, 433), (640, 400), (333, 512)])
def test_the_border_covers_none_of_the_leaf_and_leaves_no_gap(size):
    """The canvas picture painted with a leaf in it: every green pixel is outside the leaf, right beside it."""
    from PySide6.QtGui import QImage

    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])  # noqa: F841 (kept while the preview lives)
    from sprigcast.app import theme
    from sprigcast.app.preview import Preview

    pv = Preview("horizontal", "Horizontal", (1920, 1080))
    pv.editable, pv.show_quick_bar = True, False
    pv.resize(*size)
    rect = pv.canvas_rect()
    w, h = round(rect.width()), round(rect.height())
    assert (rect.x(), rect.y(), rect.width(), rect.height()) == tuple(map(round, (rect.x(), rect.y(), w, h)))
    rng = random.Random(3)
    for _ in range(6):
        item = SceneItem(source="m", x=rng.uniform(100, 800), y=rng.uniform(100, 500), scale=rng.uniform(.4, 1.2))
        item.locked = True  # the outline only: no handles over it
        pv.scene, pv.sizes, pv.selected_index = Scene(id="b", name="B", canvas="horizontal", items=[item]), {"m": (640, 360)}, 0
        left, top, right, bottom = (round(v) for v in (item.x, item.y, item.x + 640 * item.scale, item.y + 360 * item.scale))
        k, kv = w / 1920, h / 1080
        frame = np.zeros((h, w, 4), np.uint8)
        frame[..., 3] = 255
        x0, y0, x1, y1 = round(left * k), round(top * kv), round(right * k), round(bottom * kv)
        frame[y0:y1, x0:x1] = (255, 0, 255, 255)
        pv.set_frame(frame.tobytes(), w, h, (1920, 1080))
        shot = pv.grab().toImage().convertToFormat(QImage.Format.Format_RGBA8888)
        got = np.frombuffer(shot.constBits(), np.uint8).reshape(shot.height(), shot.width(), 4).astype(int)
        ox, oy = round(rect.x()), round(rect.y())
        x0, y0, x1, y1 = x0 + ox, y0 + oy, x1 + ox, y1 + oy
        magenta = (got[..., 0] > 200) & (got[..., 1] < 40) & (got[..., 2] > 200)
        ys, xs = np.where(magenta)
        assert (xs.min(), ys.min(), xs.max() + 1, ys.max() + 1) == (x0, y0, x1, y1)  # not one pixel covered
        green = [int(theme.ACCENT[i:i + 2], 16) for i in (1, 3, 5)]
        x, y = x0 + 9, y0 + 9
        for px in ((x, y0 - 1), (x, y0 - 2), (x, y1), (x, y1 + 1), (x0 - 1, y), (x0 - 2, y), (x1, y), (x1 + 1, y)):
            assert list(got[px[1], px[0], :3]) == green, px  # and no gap
    pv.deleteLater()
