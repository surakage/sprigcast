"""A projector of something with nothing to draw says so for a few seconds, instead of plain black (PC 2026-12-08:
every black projector in Build was a leaf or sprig with no picture: a window not open, a page with nothing on it, an
idle plugin)."""

import os

import pytest

pytest.importorskip("PySide6.QtWidgets")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication  # noqa: E402

from sprigcast.app import projector  # noqa: E402


def _app():
    return QApplication.instance() or QApplication([])


def test_a_see_through_picture_is_empty_and_any_drawn_pixel_is_not():
    w, h = 64, 36
    clear = bytes(w * h * 4)
    assert projector.empty_picture(clear)
    one = bytearray(clear)
    one[(10 * w + 60) * 4 + 3] = 255  # one pixel of a gold frame in a corner
    assert not projector.empty_picture(bytes(one))
    opaque_black = bytes([0, 0, 0, 255]) * (w * h)  # a black picture is still a picture
    assert not projector.empty_picture(opaque_black)


def test_an_empty_view_projector_shows_the_note_then_plain_black(monkeypatch):
    _app()
    p = projector.Projector("horizontal", "Watch Party Window", None, lambda _p: None, view="projector1")
    try:
        p.resize(640, 360)
        p.set_frame(bytes(64 * 36 * 4), 64, 36)
        assert p.empty
        shot = p.grab().toImage()
        lit = sum(1 for x in range(0, 640, 4) for y in range(150, 210, 2) if shot.pixelColor(x, y).lightness() > 100)
        assert lit > 20  # the note's words
        monkeypatch.setattr(projector, "NOTE_S", 0.0)
        shot = p.grab().toImage()
        assert all(shot.pixelColor(x, y).lightness() < 10 for x in range(0, 640, 8) for y in range(0, 360, 8))
        drawn = bytearray(64 * 36 * 4)
        drawn[3::4] = b"\xff" * (64 * 36)
        drawn[0::4] = b"\xff" * (64 * 36)
        p._looked = 0.0
        p.set_frame(bytes(drawn), 64, 36)
        assert not p.empty
    finally:
        p.close()


def test_right_click_on_an_open_sprigs_empty_space_offers_its_projector(tmp_path, monkeypatch):
    """PC 2026-12-08: in Build, right-click on the open sprig showed only Snapping."""
    from test_add_menu import _window

    col, w = _window(tmp_path, monkeypatch)
    try:
        menu = w._preview_menu("part:p", -1)
        assert [a.text() for a in menu.actions() if a.text()] == ["Add a Sprig…", "Projector", "Snapping"]  # (Petal README 13)
    finally:
        w.close()
