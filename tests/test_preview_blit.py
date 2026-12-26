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
    assert picture.pixelColor(1, 150).name() == QColor(theme.BG).name()  # (0.8 flat) the stage's well


@pytest.mark.parametrize("old", ["0", "1"])
def test_a_reused_buffer_is_copied_into_the_picture_the_preview_keeps(app, monkeypatch, old):
    """E2-7110 PC in Build: 30-36k page faults a second. A new picture for every frame was fresh memory each time;
    a frame in a reused buffer now goes into the same picture, and bytes shown in place are never written to."""
    monkeypatch.setenv("SPRIGCAST_OLD_PREVIEW_PAINT", old)
    view = _preview(640, 360)
    buffer = bytearray(bytes(QColor("#ff0000").getRgb()) * (64 * 36))
    view.set_frame(buffer, 64, 36, (1920, 1080))
    first = view._image
    buffer[:4] = bytes(QColor("#00ff00").getRgb())
    view.set_frame(buffer, 64, 36, (1920, 1080))
    assert view._image is first
    assert QColor(view._image.pixel(0, 0)).green() == 255 and QColor(view._image.pixel(1, 0)).red() == 255
    shown = bytes(QColor("#0000ff").getRgb()) * (64 * 36)
    view.set_frame(shown, 64, 36, (1920, 1080))  # bytes: shown in place
    view.set_frame(buffer, 64, 36, (1920, 1080))  # then a buffer again: its own picture, not the bytes
    assert shown == bytes(QColor("#0000ff").getRgb()) * (64 * 36)
    assert QColor(view._image.pixel(0, 0)).green() == 255
    if not view._ready:  # (ready_picture never shows the bytes in place, so it keeps its one picture)
        assert view._image is not first
    view.set_frame(bytearray(4 * 32 * 18), 32, 18, (1920, 1080))  # another size: a new picture
    assert view._image.width() == 32
