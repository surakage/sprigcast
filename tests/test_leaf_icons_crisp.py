"""Leaf tiles are drawn on whole screen pixels (user 2026-12-04: "looks fuzzy for each leaf")."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QRectF
from PySide6.QtGui import QColor, QPixmap, QPainter
from PySide6.QtWidgets import QApplication


def _draw(ratio: float, y: float):
    from sprigcast.app.build_stage import paint_kind_icon

    pix = QPixmap(round(60 * ratio), round(60 * ratio))
    pix.setDevicePixelRatio(ratio)
    pix.fill(QColor("#000000"))
    p = QPainter(pix)
    paint_kind_icon(p, QRectF(10, y, 26, 26), "camera")
    p.end()
    return pix.toImage()


def test_a_tile_at_a_half_pixel_lands_on_whole_screen_pixels():
    _app = QApplication.instance() or QApplication([])
    for ratio in (1.0, 1.25, 1.5, 2.0):
        whole, half = _draw(ratio, 10.0), _draw(ratio, 10.5)
        # the half-pixel row draws the same tile as a whole-pixel one, just moved: never a smudged copy
        snapped = round(10.5 * ratio) - round(10.0 * ratio)
        for y in range(round(12 * ratio), round(30 * ratio)):
            for x in range(round(12 * ratio), round(30 * ratio), 3):
                assert half.pixel(x, y + snapped) == whole.pixel(x, y)


def test_every_leaf_kind_is_drawn_from_the_icon_pack():
    from sprigcast.app import icon_pack
    from sprigcast.app.build_stage import KIND_TILES

    for kind, (name, shade) in KIND_TILES.items():
        assert name is not None, kind  # no hand-drawn odd one out (user 2026-12-04)
        assert icon_pack.APP_NAMES.get(name, name) in icon_pack.PATHS, kind
        assert shade in icon_pack.TILE, kind
