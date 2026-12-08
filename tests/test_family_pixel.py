"""Night Canopy Pixel on the overlay card family (user 2026-12-08, 0.6 test build 2: the pixel cards were long
thin strips, "stretched and look weird"): the same shape as Night Canopy, in pixel letters and a stepped frame."""

import pytest


@pytest.fixture
def qt():
    pytest.importorskip("PySide6.QtWidgets")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def test_pixel_cards_take_the_family_shape(qt):
    from sprigcast.core import family, style

    pixel = style.resolve(style.LOOKS["Night Canopy Pixel"])
    canopy = style.resolve(style.LOOKS["Night Canopy"])
    assert family.kind_of(pixel) == "pixel" and family.wanted(pixel)
    card = family.Card(560, 220, family.LEAF, "Punishment", (), ("ring", 0.7, "10"), "Pushups in 0:30",
                       small="From Fernbeetle", foot=("bar", 0.7))
    a, b = family.paint(card, pixel, 220), family.paint(card, canopy, 220)
    assert (a.width(), a.height()) == (b.width(), b.height()) == (560, 220)
    assert not family._pixel()  # only while one is painted
