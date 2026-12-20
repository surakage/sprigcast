"""Maple, Mac build 22 (2026-12-20): with a News Ticker moving, ~40% of a core went to Qt painting the Live preview on
the 2018 MacBook Pro's Retina screen: a 1280x720-worth copy smoothed up to the preview's pixels, and the
checkerboard under it filled from a 1x tile. Now a 2x screen gets one picture pixel a point, doubled as it is, and a
checker tile with the screen's own pixels."""

import pytest

pytest.importorskip("PySide6")


def test_a_retina_preview_is_copied_at_one_pixel_a_point_or_all_its_pixels():
    from sprigcast.app.main_window import sharp_screen_cap

    assert sharp_screen_cap(1000, 562, 2.0, "darwin") == 0.5  # 2000x1124 pixels: one a point, doubled
    assert sharp_screen_cap(560, 315, 2.0, "darwin") == 1.0  # a little over 720p worth: all of them
    assert sharp_screen_cap(1000, 562, 2.0, "win32") == 1.0
    cap = sharp_screen_cap(1000, 562, 1.5, "linux")  # a fractional scale keeps the smoothed copy
    assert 1 / 1.5 <= cap < 1.0


def test_the_off_switch_keeps_the_old_copy_size(monkeypatch):
    from sprigcast.app.main_window import sharp_screen_cap

    monkeypatch.setenv("SPRIGCAST_PREVIEW_SMOOTH_UP", "1")
    assert 0.5 < sharp_screen_cap(1000, 562, 2.0, "darwin") < 1.0


def _painted(dpr, smooth_up, monkeypatch):
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QColor, QImage, QPainter
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])

    from sprigcast.app import preview

    monkeypatch.setattr(preview, "SMOOTH_UP", smooth_up)
    monkeypatch.setattr(preview.Preview, "_checkers", {})
    out = QImage(400, 200, QImage.Format.Format_ARGB32_Premultiplied)
    out.setDevicePixelRatio(dpr)
    out.fill(QColor(0, 0, 0))
    p = QPainter(out)
    preview.Preview._paint_checker(p, QRectF(0, 0, 400 / dpr, 200 / dpr))
    p.end()
    return out


def test_the_checkerboard_looks_the_same_with_a_screen_sized_tile(monkeypatch):
    old = _painted(2.0, True, monkeypatch)
    new = _painted(2.0, False, monkeypatch)
    from sprigcast.app import preview

    assert list(preview.Preview._checkers) == [2.0]
    for x, y in [(1, 1), (30, 1), (1, 30), (30, 30), (60, 70), (399, 199)]:
        assert old.pixelColor(x, y) == new.pixelColor(x, y), (x, y)


def _drawn_edge(smooth_up, monkeypatch):
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QColor, QImage, QPainter
    from PySide6.QtWidgets import QApplication

    from sprigcast.app import preview

    QApplication.instance() or QApplication([])
    monkeypatch.setattr(preview, "SMOOTH_UP", smooth_up)
    picture = QImage(100, 50, QImage.Format.Format_RGBA8888_Premultiplied)
    picture.fill(QColor(255, 0, 0))
    for y in range(50):
        for x in range(50, 100):
            picture.setPixelColor(x, y, QColor(0, 0, 255))

    class Shown:
        _image = picture

        def devicePixelRatioF(self):
            return 2.0

    out = QImage(200, 100, QImage.Format.Format_ARGB32_Premultiplied)
    out.setDevicePixelRatio(2.0)
    out.fill(QColor(0, 0, 0))
    p = QPainter(out)
    preview.Preview._draw_image(Shown(), p, QRectF(0, 0, 100, 50))
    p.end()
    return out.pixelColor(99, 50), out.pixelColor(100, 50)


def test_a_point_sized_picture_is_doubled_as_it_is_on_a_2x_screen(monkeypatch):
    left, right = _drawn_edge(False, monkeypatch)
    assert (left.red(), left.blue()) == (255, 0) and (right.red(), right.blue()) == (0, 255)
