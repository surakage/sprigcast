"""Night Canopy Pixel (user 2026-12-09: "give all of them this style round and square"): the pixel look is the
same glass card as every other look, square, in pixel letters, so its cards keep the same shape as Night Canopy's."""

import pytest


@pytest.fixture
def qt():
    pytest.importorskip("PySide6.QtWidgets")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def test_pixel_cards_are_square_glass_cards_of_the_same_shape(qt):
    from sprigcast.core import cards, people_card, style

    pixel = style.resolve(style.LOOKS["Night Canopy Pixel"])
    canopy = style.resolve(style.LOOKS["Night Canopy"])
    assert people_card.is_square(pixel) and not people_card.is_square(canopy)
    words = cards.Words(cards.marked("Fernbeetle") + " is 1st!", eyebrow="First Five", chip="1 of 5")
    people = [people_card.Person("Fernbeetle", None, "1st", crown=True), people_card.Person("", None, "2nd", open=True)]
    a = people_card.paint_podium(780, words, people, pixel)
    b = people_card.paint_podium(780, words, people, canopy)
    assert (a.width(), a.height()) == (b.width(), b.height()) == (780, people_card.TALL)
