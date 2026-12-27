"""A preview's picture is kept in the form Qt copies straight to the window (sprigcore.preview_keep), and only the
part that changed is painted. What is on screen must be the same, pixel for pixel, as the old way
(SPRIGCAST_OLD_PREVIEW_PAINT=1)."""
import os
import random

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")

from PySide6.QtCore import QRect  # noqa: E402
from PySide6.QtGui import QImage  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from sprigcast import sprigcore  # noqa: E402
from sprigcast.app import preview as preview_mod  # noqa: E402

W, H = 160, 90


def _needs_library():
    if sprigcore.preview_keep(bytes(4), bytearray(4), 1, 1) is None:
        pytest.skip("the engine's library isn't built here")


def _noise(seed, alpha=None):
    rng = random.Random(seed)
    data = bytearray(rng.randbytes(W * H * 4))
    for i in range(0, len(data), 4):
        a = data[i + 3] = rng.randrange(256) if alpha is None else alpha
        for c in range(3):  # premultiplied, as the engine hands them over
            data[i + c] = data[i + c] * a // 255
    return data


def _with(data, x, y, pixel):
    data = bytearray(data)
    data[(y * W + x) * 4:(y * W + x) * 4 + 4] = bytes(pixel)
    return data


def test_the_box_is_round_what_changed_and_the_colours_are_swapped():
    _needs_library()
    kept, first = bytearray(W * H * 4), _noise(1, alpha=255)
    assert sprigcore.preview_keep(first, kept, W, H) == ((0, 0, W, H), True)
    assert bytes(kept[:4]) == bytes([first[2], first[1], first[0], 255])
    assert sprigcore.preview_keep(first, kept, W, H) == (None, True)
    one = _with(first, 40, 12, (1, 2, 3, 255))
    two = _with(one, 90, 70, (1, 2, 3, 255))
    assert sprigcore.preview_keep(two, kept, W, H) == ((40, 12, 91, 71), True)
    clear = _with(two, W - 1, H - 1, (0, 0, 0, 0))
    assert sprigcore.preview_keep(bytes(clear), kept, W, H) == ((W - 1, H - 1, W, H), False)
    assert sprigcore.preview_keep(first[:-1], kept, W, H) is None  # too short: never read past its end


def _screens(monkeypatch, old, pictures, size):
    """The widget's own pixels after each picture, painted as a window paints it: only what was asked for."""
    monkeypatch.setenv("SPRIGCAST_OLD_PREVIEW_PAINT", "1" if old else "0")
    view = preview_mod.Preview("main", "Main", (1920, 1080))
    view.show_title = False
    view.resize(*size)
    asked = []
    view.update = lambda *a: asked.append(a[0] if a else QRect(0, 0, *size))
    screen = QImage(*size, QImage.Format.Format_ARGB32_Premultiplied)
    screen.fill(0)
    seen, boxes = [], []
    for data in pictures:
        asked.clear()
        view.set_frame(data, W, H, (1920, 1080))
        boxes.append(list(asked))
        for part in asked:
            view.render(screen, part.topLeft(), part)
        seen.append(screen.copy())
    return seen, boxes


@pytest.mark.parametrize("size", [(W, 120), (W * 2, H * 2 + 40), (207, 131)])
def test_the_screen_is_the_same_as_the_old_way(monkeypatch, size):
    _needs_library()
    QApplication.instance() or QApplication([])
    solid, see = _noise(2, alpha=255), _noise(3)
    pictures = [solid, _with(solid, 50, 40, (0, 0, 0, 255)), _with(solid, 0, 0, (9, 9, 9, 255)), see,
                _with(see, 159, 89, (0, 0, 0, 0)), see, see, solid]
    new, boxes = _screens(monkeypatch, False, pictures, size)
    old, _ = _screens(monkeypatch, True, pictures, size)
    for i, (a, b) in enumerate(zip(new, old, strict=True)):
        worst = max((abs(x - y) for x, y in zip(bytes(a.constBits()), bytes(b.constBits()), strict=True)), default=0)
        assert worst <= 1, f"picture {i}: {worst}"
    assert boxes[6] == []  # the same picture again: nothing painted
    assert boxes[1][0].width() < size[0] / 4 and boxes[1][0].height() < size[1] / 4  # one pixel: a small part


def test_without_the_library_it_paints_as_before(monkeypatch):
    QApplication.instance() or QApplication([])
    monkeypatch.setattr(sprigcore, "preview_keep", lambda *a: None)
    view = preview_mod.Preview("main", "Main", (16, 9))
    view.set_frame(_noise(4), W, H)
    assert view._image.format() == QImage.Format.Format_RGBA8888_Premultiplied and not view._solid
