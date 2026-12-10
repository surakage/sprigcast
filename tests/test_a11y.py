"""A4: painted rows work from the keyboard and are named for screen readers; search boxes are named."""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")

from PySide6.QtCore import QEvent, Qt  # noqa: E402
from PySide6.QtGui import QAccessible, QFocusEvent, QKeyEvent  # noqa: E402
from PySide6.QtWidgets import QApplication, QToolButton, QWidget  # noqa: E402

from sprigcast.app import a11y  # noqa: E402


@pytest.fixture
def app():
    return QApplication.instance() or QApplication([])


def _name(widget):
    return QAccessible.queryAccessibleInterface(widget).text(QAccessible.Text.Name)


def test_enter_and_space_click_a_painted_row(app):
    clicks = []
    row = a11y.clickable(QWidget(), "Tune Mic", lambda: clicks.append(1))
    assert row.focusPolicy() == Qt.FocusPolicy.TabFocus and row.accessibleName() == "Tune Mic"
    for key in (Qt.Key.Key_Return, Qt.Key.Key_Space):
        app.sendEvent(row, QKeyEvent(QEvent.Type.KeyPress, key, Qt.KeyboardModifier.NoModifier))
    assert clicks == [1, 1]
    app.sendEvent(row, QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_A, Qt.KeyboardModifier.NoModifier))
    assert clicks == [1, 1]


def test_tab_shows_a_ring_and_names_by_tip(app):
    row = a11y.clickable(QWidget(), "", lambda: None)
    row.setToolTip("Show the Voice sounds")
    row.resize(200, 40)
    app.sendEvent(row, QFocusEvent(QEvent.Type.FocusIn, Qt.FocusReason.TabFocusReason))
    keys = row._a11y_keys
    assert keys.ring is not None and keys.ring.geometry() == row.rect()
    assert row.accessibleName() == "Show the Voice sounds"
    app.sendEvent(row, QFocusEvent(QEvent.Type.FocusOut, Qt.FocusReason.TabFocusReason))
    assert keys.ring is None


def test_mouse_focus_leaves_no_ring(app):
    row = a11y.clickable(QWidget(), "Row", lambda: None)
    app.sendEvent(row, QFocusEvent(QEvent.Type.FocusIn, Qt.FocusReason.MouseFocusReason))
    assert row._a11y_keys.ring is None


def test_search_fields_are_named(app):
    from sprigcast.app.sound_pickers import search_field

    edit = search_field("Search help")
    assert _name(edit) == edit.placeholderText()
    names = sorted(b.accessibleName() for b in edit.findChildren(QToolButton))
    assert names and all(names)
