"""The inspector's number boxes (user 2026-12-04): 1920 without a comma, and typing never jumps the cursor."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication


def test_width_is_one_plain_number_and_counts_once_typed():
    _app = QApplication.instance() or QApplication([])
    from sprigcast.app.inspector_fields import NumberField

    seen = []
    field = NumberField("W", 0, 40000, on_change=seen.append)
    field.box.setValue(1920)
    assert field.box.text() == "1920"  # not "1,920"
    seen.clear()
    field.show()
    field.box.setFocus()
    field.box.selectAll()
    QTest.keyClicks(field.box, "1280")
    assert seen == []  # not 1, 12 and 128 on the way
    assert field.box.lineEdit().cursorPosition() == 4  # the cursor stayed after what was typed
    QTest.keyClick(field.box, Qt.Key.Key_Return)
    assert seen == [1280.0] and field.box.text() == "1280"


def test_inspector2_boxes_and_cards():
    """(Petal inspector2, user 12-27 "looks good") a muted letter in the box, the number whole beside it; cards with
    rows on hairlines, none above the first row that shows."""
    _app = QApplication.instance() or QApplication([])
    from sprigcast.app.inspector_fields import InspCard, NumberField

    field = NumberField("", -20000, 20000, prefix="W")
    field.box.setValue(1920)
    field.resize(110, 30)
    field.show()
    _app.processEvents()
    assert field.box.width() >= field.box.fontMetrics().horizontalAdvance("1920")
    card = InspCard("Camera")
    first = card.add_row("Device", NumberField("", 0, 10))
    second = card.add_row("Filters", NumberField("", 0, 10))
    assert "border-top" not in first.styleSheet() and "border-top" in second.styleSheet()
    card.show_row(first, False)
    assert "border-top" not in second.styleSheet()
