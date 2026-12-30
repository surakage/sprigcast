"""Dew, build 7: the Leaves list in a bloom of 15 plugin leaves stopped the mouse wheel part way down and jumped
between the top and the middle (every refresh rebuilt the list); a one-row drag sometimes did nothing (the drop was
measured from currentRow(), not the row pressed)."""

from tests.test_build_easy import _window
from tests.test_library_drop_scroll import _many, _settle


def _shown(tmp_path, monkeypatch, name):
    from PySide6.QtWidgets import QApplication

    col, w = _window(tmp_path, monkeypatch, name)
    _many(col)
    w.resize(1280, 600)
    w.show()
    w._set_mode("build")
    w._refresh_sources()
    app = QApplication.instance()
    _settle(app)
    return col, w, app


def test_a_refresh_with_the_same_leaves_keeps_the_rows_and_the_wheel(tmp_path, monkeypatch):
    from PySide6.QtCore import QPoint, QPointF, Qt
    from PySide6.QtGui import QWheelEvent

    col, w, app = _shown(tmp_path, monkeypatch, "LeavesSteady")
    rows = w.source_list
    first = [rows.item(n) for n in range(rows.count())]
    w.source_statuses["c3"] = "no signal"  # a status change: the row's tag changes, the row stays
    w._refresh_sources()
    assert [rows.item(n) for n in range(rows.count())] == first, "the same leaves: rows updated in place"
    from sprigcast.app.build_stage import ROLE_NAME, ROLE_TAG

    row = next(rows.item(n) for n in range(rows.count()) if rows.item(n).data(ROLE_NAME) == "Color 3")
    assert row.data(ROLE_TAG), "its tag shows the problem"
    rows.setCurrentRow(0)
    # (left column 12-27) the Inside list works out of sight behind the tree: shown here, short, so it scrolls
    rows.setParent(None)
    rows.resize(260, 160)
    rows.show()
    _settle(app)
    bar = rows.verticalScrollBar()
    for n in range(200):  # wheel down with a refresh between every notch, as plugins go on and off air
        pos = QPointF(rows.viewport().width() / 2, rows.viewport().height() / 2)
        app.sendEvent(rows.viewport(), QWheelEvent(pos, rows.viewport().mapToGlobal(pos), QPoint(), QPoint(0, -120),
                                                   Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
                                                   Qt.ScrollPhase.NoScrollPhase, False))
        w._refresh_sources()
        _settle(app)
        if bar.value() == bar.maximum():
            break
    assert bar.value() == bar.maximum() > 0, "the wheel reaches the last leaf"
    count = rows.count()
    col.scene("h1").items.pop()  # a leaf gone: rebuilt, still where it was scrolled
    w._refresh_sources()
    _settle(app)
    assert rows.count() == count - 1
    w.close()


def test_a_drag_starts_from_the_row_pressed(tmp_path, monkeypatch):
    from PySide6.QtCore import QPoint, QPointF, Qt
    from PySide6.QtGui import QMouseEvent

    col, w, app = _shown(tmp_path, monkeypatch, "LeavesDrag")
    rows = w.source_list
    rows.setCurrentRow(5)
    rect = rows.visualItemRect(rows.item(0))
    pos = QPointF(rect.center())
    app.sendEvent(rows.viewport(), QMouseEvent(QMouseEvent.Type.MouseButtonPress, pos, rows.viewport().mapToGlobal(pos),
                                               Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton,
                                               Qt.KeyboardModifier.NoModifier))
    assert rows._dragged_row() == 0
    rows.setCurrentRow(5)  # current moved on (a rebuild), the press still says row 0
    assert rows._dragged_row() == 0
    below = rows.visualItemRect(rows.item(1))
    # a third of the way into the next row down: past its first quarter, so the leaf moves one down
    assert rows._slot_at(below.top() + below.height() / 3, rows._dragged_row()) == 2
    w.close()


def test_record_my_screen_name_skips_a_deleted_menu_action(tmp_path, monkeypatch):
    """Dew, build 7: opening the menu logged "Internal C++ object (QAction) already deleted" from
    _name_screen_record: the menu it named had been rebuilt."""
    from PySide6.QtGui import QAction
    from shiboken6 import delete

    col, w, app = _shown(tmp_path, monkeypatch, "ScreenName")
    gone = QAction("Record My Screen")
    delete(gone)
    w.screen_record_action = gone
    w._name_screen_record()  # no RuntimeError
    w.close()
