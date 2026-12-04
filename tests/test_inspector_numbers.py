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
    assert field.box.text().replace(",", "") == "1920"
    seen.clear()
    field.show()
    field.box.setFocus()
    field.box.selectAll()
    QTest.keyClicks(field.box, "1280")
    assert seen == []  # not 1, 12 and 128 on the way
    assert field.box.lineEdit().cursorPosition() == 4  # the cursor stayed after what was typed
    QTest.keyClick(field.box, Qt.Key.Key_Return)
    assert seen == [1280.0] and field.box.value() == 1280
