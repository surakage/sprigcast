"""The preview copies a picture already at its on-screen size as it is, and fills only round the canvas: smoothing
every pixel of every frame was half of an idle Mac's CPU (Bramble, build 41, 2026-12-04)."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")
from PySide6.QtGui import QColor, QPainter  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def _preview(w: int, h: int):
    from sprigcast.app.preview import Preview

    view = Preview("horizontal", "Horizontal", (1920, 1080))
    view.resize(w, h)
    view.show_title = False
    view.show_zoom_bar = False
    return view


def _frame(view, w: int, h: int, colour: str) -> None:
    data = bytes(QColor(colour).getRgb()) * (w * h)
    view.set_frame(data, w, h, (1920, 1080))


def test_a_picture_at_the_previews_size_is_copied_not_smoothed(app, monkeypatch):
    view = _preview(640, 364)
    r = view.canvas_rect()
    w, h = int(r.width()), int(r.height())
    _frame(view, w, h, "#ff0000")
    smoothed = []
    real = QPainter.setRenderHint
    monkeypatch.setattr(QPainter, "setRenderHint", lambda p, hint, on=True: (
        smoothed.append(hint) if hint == QPainter.RenderHint.SmoothPixmapTransform else None, real(p, hint, on))[1])
    picture = view.grab().toImage()
    assert QPainter.RenderHint.SmoothPixmapTransform not in smoothed
    centre = picture.pixelColor(int(r.center().x()), int(r.center().y()))
    assert (centre.red(), centre.green(), centre.blue()) == (255, 0, 0)
    corner = picture.pixelColor(int(r.x() + 1), int(r.y() + 1))  # the canvas covers its own edge: no panel line
    assert (corner.red(), corner.green(), corner.blue()) == (255, 0, 0)


def test_a_picture_of_another_size_is_still_smoothed_to_fit(app, monkeypatch):
    view = _preview(640, 364)
    _frame(view, 192, 108, "#00ff00")
    smoothed = []
    real = QPainter.setRenderHint
    monkeypatch.setattr(QPainter, "setRenderHint", lambda p, hint, on=True: (
        smoothed.append(hint) if hint == QPainter.RenderHint.SmoothPixmapTransform else None, real(p, hint, on))[1])
    picture = view.grab().toImage()
    assert QPainter.RenderHint.SmoothPixmapTransform in smoothed
    r = view.canvas_rect()
    centre = picture.pixelColor(int(r.center().x()), int(r.center().y()))
    assert (centre.red(), centre.green(), centre.blue()) == (0, 255, 0)


def test_the_margins_round_the_canvas_are_still_filled(app):
    from sprigcast.app import theme

    view = _preview(800, 300)  # wide: margins left and right of the canvas
    r = view.canvas_rect()
    _frame(view, int(r.width()), int(r.height()), "#0000ff")
    picture = view.grab().toImage()
    assert r.x() > 4
    assert picture.pixelColor(1, 150).name() == QColor(theme.PANEL).name()
