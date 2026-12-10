"""U2: an idle canvas hands the preview the same picture again and again; it is neither copied nor repainted."""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")

from PySide6.QtWidgets import QApplication  # noqa: E402

from sprigcast.app import preview as preview_mod  # noqa: E402


@pytest.fixture
def view():
    QApplication.instance() or QApplication([])
    v = preview_mod.Preview("main", "Main", (16, 9))
    asked = []
    v.update = lambda *a: asked.append(1)  # count repaint asks
    v.asked = asked
    return v


def _picture(w, h, value):
    return bytearray([value]) * (w * h * 4)


def test_same_ring_picture_is_skipped_and_a_new_one_paints(view):
    view.set_frame(_picture(32, 18, 7), 32, 18)
    assert len(view.asked) == 1
    view.set_frame(_picture(32, 18, 7), 32, 18)  # another buffer, same pixels
    assert len(view.asked) == 1 and view.same_frames == 1
    changed = _picture(32, 18, 7)
    changed[-1] = 9  # one byte, at the very end
    view.set_frame(changed, 32, 18)
    assert len(view.asked) == 2
    view.set_frame(memoryview(_picture(32, 18, 7)), 32, 18)
    assert len(view.asked) == 3


def test_same_bytes_picture_is_skipped(view):
    view.set_frame(bytes(_picture(8, 8, 1)), 8, 8)
    view.set_frame(bytes(_picture(8, 8, 1)), 8, 8)
    assert len(view.asked) == 1
    view.set_frame(bytes(_picture(8, 8, 2)), 8, 8)
    assert len(view.asked) == 2


def test_new_size_always_paints(view):
    view.set_frame(_picture(8, 8, 1), 8, 8)
    view.set_frame(_picture(16, 4, 1), 16, 4)
    assert len(view.asked) == 2


def test_off_switch_repaints_every_frame(view, monkeypatch):
    monkeypatch.setenv("SPRIGCAST_REPAINT_EVERY_FRAME", "1")
    view.set_frame(_picture(8, 8, 1), 8, 8)
    view.set_frame(_picture(8, 8, 1), 8, 8)
    assert len(view.asked) == 2


def test_a_held_picture_paints_when_it_comes_again(view, monkeypatch):
    from sprigcast.app import theme

    monkeypatch.setattr(theme, "bursting", lambda: True)
    view.set_frame(_picture(8, 8, 1), 8, 8)
    assert not view.asked
    monkeypatch.setattr(theme, "bursting", lambda: False)
    view.set_frame(_picture(8, 8, 1), 8, 8)  # the same picture, never painted: paints now
    assert len(view.asked) == 1
