"""(user 2026-12-08) "make sure the numbers are not too close to the edge and that they can be edited properly"."""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.mark.parametrize("low,high,decimals,suffix,start,typed,want", [
    (-20000, 20000, 0, "", 960, "1234", 1234), (-360, 360, 1, "°", 0, "45", 45), (-360, 360, 1, "°", 0, "-12.5", -12.5),
    (0, 40000, 0, "", 1920, "640", 640)])
def test_clicking_a_number_and_typing_replaces_it(low, high, decimals, suffix, start, typed, want):
    pytest.importorskip("PySide6.QtWidgets")
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QLineEdit, QVBoxLayout, QWidget

    app = QApplication.instance() or QApplication([])
    from sprigcast.app.inspector_fields import NumberField

    win = QWidget()
    lay = QVBoxLayout(win)
    other = QLineEdit()
    lay.addWidget(other)
    got = []
    field = NumberField("X", low, high, decimals, suffix, got.append)
    field.box.setValue(start)
    got.clear()
    lay.addWidget(field)
    win.show()
    other.setFocus()
    app.processEvents()
    edit = field.box.lineEdit()
    QTest.mouseClick(edit, Qt.MouseButton.LeftButton, pos=edit.rect().center())
    app.processEvents()
    QTest.keyClicks(edit, typed)
    QTest.keyClick(edit, Qt.Key.Key_Return)
    assert field.box.value() == want and got == [want]
    assert field.box.alignment() & Qt.AlignmentFlag.AlignHCenter  # centred, never against the box's edge
    assert field.field.layout().contentsMargins().left() >= 12
    win.close()


@pytest.mark.parametrize("decimals,suffix,widest,value", [(0, "", "-0000", -1920), (0, "", "0000", 9999),
                                                          (1, "°", "-360.0°", -360)])
def test_a_snug_box_still_shows_its_longest_number(decimals, suffix, widest, value):
    """(user 2026-12-08) "shrink the box to match the most numbers it can enter"."""
    pytest.importorskip("PySide6.QtWidgets")
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from sprigcast.app import theme
    from sprigcast.app.inspector_fields import NumberField

    theme.apply_theme(QApplication.instance())
    field = NumberField("X", -20000, 20000, decimals, suffix, widest=widest)
    field.box.setValue(value)
    field.show()
    QApplication.instance().processEvents()
    edit = field.box.lineEdit()
    assert field.field.width() < 160  # snug, not the whole row
    assert edit.fontMetrics().horizontalAdvance(edit.text()) <= edit.width()
    field.close()
