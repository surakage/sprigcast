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


def test_focus_names_a_row_by_its_tip(app):
    row = a11y.clickable(QWidget(), "", lambda: None)
    row.setToolTip("Show the Voice sounds")
    app.sendEvent(row, QFocusEvent(QEvent.Type.FocusIn, Qt.FocusReason.TabFocusReason))
    assert row.accessibleName() == "Show the Voice sounds"


def test_search_fields_are_named(app):
    from sprigcast.app.sound_pickers import search_field

    edit = search_field("Search help")
    assert _name(edit) == edit.placeholderText()
    names = sorted(b.accessibleName() for b in edit.findChildren(QToolButton))
    assert names and all(names)


def test_keyboard_ring_follows_tab_not_clicks(app):
    from PySide6.QtWidgets import QPushButton, QVBoxLayout

    ring = a11y.FocusRing(app)
    try:
        window = QWidget()
        box = QVBoxLayout(window)
        first, second = QPushButton("One"), QPushButton("Two")
        box.addWidget(first)
        box.addWidget(second)
        window.resize(200, 120)
        window.show()
        from PySide6.QtCore import QEvent, QPointF
        from PySide6.QtGui import QKeyEvent, QMouseEvent

        handle = window.windowHandle()
        ring._watch_window(handle)  # (the window the keyboard is in: focusWindowChanged)
        app.sendEvent(handle, QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Tab, Qt.KeyboardModifier.NoModifier))
        ring._moved(first, second)  # Tab from One to Two
        assert ring.ring is not None and ring.ring.parent() is second and ring.ring.isVisibleTo(second)
        assert ring.ring.geometry() == second.rect()
        ring._moved(second, first)
        assert ring.ring.parent() is first
        ring._moved(None, second)  # the window came back: no ring
        assert ring.target is None and not ring.ring.isVisible()
        # (Dew, build 10) a click, then Qt moving the focus once the button is up (Live/Build hid the focused part):
        # no ring
        app.sendEvent(handle, QMouseEvent(QEvent.Type.MouseButtonRelease, QPointF(5, 5), QPointF(5, 5),
                                          Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton,
                                          Qt.KeyboardModifier.NoModifier))
        ring._moved(second, first)
        assert ring.target is None and not ring.ring.isVisible()
        window.close()
    finally:
        app.focusChanged.disconnect(ring._moved)
        app.focusWindowChanged.disconnect(ring._watch_window)


def test_a_clicked_button_keeps_no_focus_edge(app, monkeypatch):
    """(Dew, build 13) a mouse click on a + left the button's own green :focus edge: a click no longer gives a
    button the focus; Tab still does."""
    from PySide6.QtWidgets import QPushButton, QVBoxLayout

    ring = a11y.FocusRing(app)
    try:
        window = QWidget()
        box = QVBoxLayout(window)
        plus = QPushButton("+")
        box.addWidget(plus)
        window.show()
        plus.setFocus()
        monkeypatch.setattr(QApplication, "mouseButtons", staticmethod(lambda: Qt.MouseButton.LeftButton))
        ring._moved(None, plus)
        assert not plus.hasFocus() and plus.focusPolicy() == Qt.FocusPolicy.TabFocus
        window.close()
    finally:
        app.focusChanged.disconnect(ring._moved)
        app.focusWindowChanged.disconnect(ring._watch_window)
