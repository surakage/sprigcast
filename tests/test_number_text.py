"""A number box saves the number it shows, in each language, however it was typed (Petal 12-31)."""

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QLocale


@pytest.fixture(params=["en_US", "es_ES", "fr_FR"])
def spoken(request, qapp):
    before = QLocale()
    QLocale.setDefault(QLocale(request.param))
    yield request.param
    QLocale.setDefault(before)


def _typed(box, text):
    box.lineEdit().setText(text)
    box.interpretText()
    return box.value()


def test_a_decimal_is_read_as_it_is_shown(spoken):
    from sprigcast.app import sprout_boxes
    from sprigcast.app.settings_dialog import _TidyNumber

    tidy = _TidyNumber()
    tidy.setDecimals(2)
    tidy.setRange(0, 100)
    for box in (tidy, sprout_boxes.number_box(0, 0, 100, lambda _v: None)):
        box.setValue(2.5)
        assert box.text() == ("2.5" if spoken == "en_US" else "2,5")
        box.interpretText()  # Save, or leaving the box: it was 25 in Spanish
        assert box.value() == 2.5
        assert _typed(box, "0.5") == 0.5 and _typed(box, "0,5") == 0.5 and _typed(box, "7") == 7
        assert _typed(box, "250") == 7  # past its most: the last good one


def test_a_whole_number_typed_any_way(spoken):
    from sprigcast.app.number_text import CountBox
    from sprigcast.app.settings_dialog import with_commas

    box = CountBox()
    box.setRange(0, 100_000)
    with_commas(box)
    for value in (0, 7, 2000, 12_000, 100_000):
        box.setValue(value)
        box.interpretText()
        assert box.value() == value
    for text in ("2000", "2,000", "2.000", "2 000", "2\u202f000"):
        box.setValue(5)
        assert _typed(box, text) == 2000, text
    if spoken != "es_ES":  # (its own mark between thousands: read past, as Qt does while a digit is taken out)
        assert _typed(box, "2.5") == 2000  # no whole number: the last good one
    box.setValue(12_000)
    assert box.text() == {"en_US": "12,000", "es_ES": "12.000", "fr_FR": "12\u202f000"}[spoken]


def test_a_number_below_zero(spoken):
    from sprigcast.app.number_text import CountBox

    box = CountBox()
    box.setRange(-20, 20)
    assert _typed(box, "-15") == -15 and _typed(box, "-150") == -15
