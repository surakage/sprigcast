"""Sponsors' pop-up Preview: the first banner in its box, or a "Your banner here" box before a folder is picked."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")


def test_sponsors_preview_shows_a_banner_or_its_box(tmp_path, store_imports_undone):
    from PIL import Image
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    import sprigcast.store.sponsors as sponsors
    from sprigcast.app.source_preview import _as_rgba, has_sample

    cls = sponsors.SponsorsSource
    assert has_sample(cls)
    empty = _as_rgba(cls, {"width": 600, "height": 160})
    assert empty.shape == (160, 600, 4) and empty[..., 3].max() == 255
    Image.new("RGBA", (300, 300), (200, 40, 40, 255)).save(tmp_path / "a.png")
    banner = _as_rgba(cls, {"folder": str(tmp_path), "width": 600, "height": 160})
    assert banner.shape == (160, 600, 4)
    assert tuple(banner[80, 300]) == (200, 40, 40, 255) and banner[80, 10, 3] == 0  # fitted, see-through edges
