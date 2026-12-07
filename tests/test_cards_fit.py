"""Card words stay inside the card's frame in every look (user's PC, 0.6 test build 1: the Pixel look's big
words touched the frame and the blocks sat on it)."""

import numpy as np
import pytest

pytest.importorskip("PySide6.QtWidgets")


def _pixels(image):
    from PySide6.QtGui import QImage

    image = image.convertToFormat(QImage.Format.Format_ARGB32)
    data = bytes(image.constBits())
    return np.frombuffer(data, np.uint8).reshape(image.height(), image.bytesPerLine())


@pytest.mark.parametrize("look_name", ["Night Canopy pixel", "SprigCast leaf", "Neon", "Cozy"])
def test_big_words_and_the_bar_stay_inside_the_frame(look_name):
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from sprigcast.core import cards, style

    look = cards.look_of(dict(style.LOOKS[look_name]))
    words = cards.Words("Ads in 0:45", "Quick break coming", vine=0.7)
    width = cards.card_width([words], look)
    drawn = _pixels(cards.paint(width, words, look=look))
    card = _pixels(cards.paint(width, cards.Words(" "), look=look))  # the card alone
    rows = (drawn != card).any(axis=1).nonzero()[0]
    clear = 24  # the card's edge (it sits a little inside its box) and its frame, with air: before the fix the
    #             Pixel look drew from row 17 to row 199 of 220, over its 12-unit frame
    assert rows.min() >= clear and rows.max() < drawn.shape[0] - clear
