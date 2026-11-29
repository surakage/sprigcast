"""WrapRow (app/wrap_row.py): side by side when there's room, one under another when there isn't."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication, QBoxLayout, QLabel, QPushButton  # noqa: E402


@pytest.fixture
def app():
    return QApplication.instance() or QApplication([])


def test_parts_stack_when_the_row_is_narrow(app):
    from sprigcast.app.wrap_row import WrapRow

    row = WrapRow()
    button, note = QPushButton("Connect Account (recommended)"), QLabel("Not connected")
    row.box.addWidget(button)
    row.box.addWidget(note)
    # As narrow as its widest part, not both side by side: the page around it can then fit its window.
    assert row.minimumSizeHint().width() < button.sizeHint().width() + note.sizeHint().width()
    row.show()
    row.resize(button.sizeHint().width() + note.sizeHint().width() + 40, 80)
    app.processEvents()
    assert row.box.direction() == QBoxLayout.Direction.LeftToRight
    row.resize(button.sizeHint().width() + 4, 80)
    app.processEvents()
    assert row.box.direction() == QBoxLayout.Direction.TopToBottom
    note.hide()  # a hidden part takes no room
    row.resize(button.sizeHint().width() + 4, 80)
    app.processEvents()
    assert row.box.direction() == QBoxLayout.Direction.LeftToRight
    row.close()
