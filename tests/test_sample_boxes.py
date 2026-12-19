"""(user 2026-12-19 "the border does not actually cover the leaf properly") In Build, an Ad Break card that hadn't
drawn yet had a box from its 560 start width while its card is 638 wide: a plugin's box follows its sample until
the real card has drawn."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")


def test_an_undrawn_card_takes_its_samples_box():
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from sprigcast.app.main_window import sample_sizes
    from sprigcast.store import ad_break

    picture = ad_break.AdBreakSource.sample(dict(ad_break.AdBreakSource.defaults))
    source = ad_break.AdBreakSource("ad", dict(ad_break.AdBreakSource.defaults))
    assert source.size[0] < picture.width()  # the start width is only a stand-in
    samples = {"ad": (picture, "Ad Break"), "drawn": (picture, "Drawn"), "page": (None, "Page")}
    assert sample_sizes(samples, {"ad", "page"}) == {"ad": (picture.width(), picture.height())}
    assert sample_sizes(samples, set()) == {}  # a card that has drawn keeps the engine's size
