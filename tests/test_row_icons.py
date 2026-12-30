"""The Blooms list by real mouse: every icon, Group and Ungroup, and dragging (user 2026-12-28, build 7: the lock and the bin on a
picked sprig "when press does nothing"). The eye was always there; those two only show on the picked row.
Then "ungroup and group does not work" and "cant drag and drop the sprigs to put then in order"."""

import pytest

from tests.test_left_column import _kids, window  # noqa: F401 (window is a fixture)


def _press(w, app, find, part):
    """A real click on `part` of the row find() gives, where that row paints it."""
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QStyle, QStyleOptionViewItem

    tree = w.scene_tree
    tree.scrollToItem(find())
    app.processEvents()
    row = find()
    index = tree.indexFromItem(row)
    option = QStyleOptionViewItem()
    option.rect, option.widget = tree.visualRect(index), tree
    option.state |= QStyle.StateFlag.State_MouseOver
    if row.isSelected():
        option.state |= QStyle.StateFlag.State_Selected
    spot = tree.itemDelegate().geometry(option, index)[part].center()
    QTest.mouseClick(tree.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                     QPoint(int(spot.x()), int(spot.y())))
    for _ in range(8):
        app.processEvents()


def _sprig(w, source_id):
    from sprigcast.app.library import ROLE_ID

    return next(r for r in _kids(w)[1] if r.data(0, ROLE_ID) == source_id)


@pytest.fixture
def shown(window):  # noqa: F811
    from sprigcast.app import message

    col, w, app = window
    w.resize(1920, 1000)
    w.show()
    app.processEvents()
    return col, w, app, message


def _ids(w):
    from sprigcast.app.library import ROLE_ID, ROLE_ROW

    return [r.data(0, ROLE_ID) for r in _kids(w)[1] if r.data(0, ROLE_ROW) == "item"]


def test_the_lock_on_every_picked_sprig_locks_and_unlocks(shown):
    col, w, app, _message = shown
    bloom = next(s for s in col.scenes if s.id == "b2")
    for source_id in _ids(w):  # plain sprigs and groups alike
        item = next(i for i in bloom.items if i.source == source_id)
        before = item.locked
        _press(w, app, lambda: _sprig(w, source_id), "name")
        _press(w, app, lambda: _sprig(w, source_id), "lock")
        assert item.locked is not before, source_id
        _press(w, app, lambda: _sprig(w, source_id), "lock")
        assert item.locked is before, source_id


def test_the_bin_on_a_picked_sprig_removes_it(shown, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    col, w, app, message = shown
    monkeypatch.setattr(message, "question", lambda *a, **k: QMessageBox.StandardButton.Yes)
    bloom = next(s for s in col.scenes if s.id == "b2")
    for source_id in _ids(w):
        _press(w, app, lambda: _sprig(w, source_id), "name")
        _press(w, app, lambda: _sprig(w, source_id), "trash")
        assert source_id not in [i.source for i in bloom.items]


def test_a_groups_own_things_have_a_lock_and_a_bin_that_work(shown, monkeypatch):
    from sprigcast.app.library import ROLE_GROUP, ROLE_ID, ROLE_ROW

    _col, w, app, _message = shown
    group = next(i for i in _ids(w) if _sprig(w, i).data(0, ROLE_GROUP))
    _press(w, app, lambda: _sprig(w, group), "arrow")

    def inner():
        row = _sprig(w, group)
        return next(row.child(n) for n in range(row.childCount()) if row.child(n).data(0, ROLE_ROW) == "inner")

    source_id = inner().data(0, ROLE_ID)
    _press(w, app, inner, "name")
    assert inner().isSelected()
    heard = []
    monkeypatch.setattr(w, "_row_action", lambda row, action: heard.append((w._scene().id, row, action)))
    _press(w, app, inner, "lock")
    _press(w, app, inner, "trash")
    assert [h[2] for h in heard] == ["lock", "remove"]
    items = list(reversed(w._scene().items))
    assert all(items[row].source == source_id for _scene, row, _action in heard)


def _items(col, scene_id="b2"):
    return [i.source for i in reversed(next(s for s in col.scenes if s.id == scene_id).items)]  # top = front


def test_ungroup_takes_the_picked_group_apart(shown):
    col, w, app, _message = shown
    _press(w, app, lambda: _sprig(w, "s_frame"), "name")
    _press(w, app, lambda: _kids(w)[1][-1], "group_hit")
    assert w._grouping is None and _items(col) == ["s_cam", "txt", "art", "bd"]


def test_ungroup_with_a_thing_in_the_group_picked(shown):
    from sprigcast.app.library import ROLE_UNGROUP

    col, w, app, _message = shown
    _press(w, app, lambda: _sprig(w, "s_frame"), "arrow")
    _press(w, app, lambda: _sprig(w, "s_frame").child(0), "name")
    assert _kids(w)[1][-1].data(0, ROLE_UNGROUP)
    _press(w, app, lambda: _kids(w)[1][-1], "group_hit")
    assert _items(col) == ["s_cam", "txt", "art", "bd"]


def test_an_ungroup_that_cant_be_done_says_why(shown, monkeypatch):
    col, w, app, message = shown
    said = []
    monkeypatch.setattr(message, "information", lambda _w, _title, text, *a, **k: said.append(text))
    next(i for i in next(s for s in col.scenes if s.id == "b2").items if i.source == "s_frame").rotation = 30
    _press(w, app, lambda: _sprig(w, "s_frame"), "name")
    _press(w, app, lambda: _kids(w)[1][-1], "group_hit")
    assert len(said) == 1 and "turned" in said[0]


def test_group_starts_with_the_picked_sprig_ticked_and_makes_the_group(shown):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    col, w, app, _message = shown
    _press(w, app, lambda: _sprig(w, "s_cam"), "name")
    _press(w, app, lambda: _kids(w)[1][-1], "group_hit")
    assert w._grouping["ticked"] == {"s_cam"}
    _press(w, app, lambda: _sprig(w, "bd"), "tick")
    QTest.mouseClick(w._grouping_widgets[1], Qt.MouseButton.LeftButton)
    app.processEvents()
    assert w._grouping is None and len(_items(col)) == 2 and "s_frame" in _items(col)


def _drag(w, app, monkeypatch, row, to_y):
    """`row` dragged to the list's height to_y: a real press and move until the list starts its drag, then what Windows'
    drag loop would send the list (the offscreen screen has no drags of its own). Returns the lines it showed."""
    from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
    from PySide6.QtGui import QDragMoveEvent, QDropEvent
    from PySide6.QtTest import QTest

    from sprigcast.app import drag

    tree, handle = w.scene_tree, w.windowHandle()
    view = tree.viewport()
    start = tree.visualItemRect(row).center()
    left, none = Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier
    seen = []

    def loop(source, actions):
        assert source is tree and any(tree.model().flags(i) & Qt.ItemFlag.ItemIsDragEnabled for i in tree.selectedIndexes())
        data, move = tree.model().mimeData(tree.selectedIndexes()), Qt.DropAction.MoveAction
        w._refresh_scenes()  # (a rebuild asked for meanwhile waits: the rows being dragged stay)
        w._refresh_kids()
        over = QDragMoveEvent(QPoint(start.x(), to_y), move, data, left, none)
        tree.dragMoveEvent(over)
        seen.append(tree._drop_at)
        if over.isAccepted():
            drop = QDropEvent(QPointF(start.x(), to_y), move, data, left, none, QEvent.Type.Drop)
            tree.dropEvent(drop)
        return move

    monkeypatch.setattr(drag, "start_drag", loop)
    QTest.mousePress(handle, left, none, view.mapTo(w, start))
    w._refresh_scenes()  # the list is told to follow something between the press and the drag, as it is while live
    w._refresh_kids()
    for _ in range(3):
        app.processEvents()
    for step in (4, 12, 24):
        QTest.mouseMove(handle, view.mapTo(w, start + QPoint(0, step)))
        app.processEvents()
    QTest.mouseRelease(handle, left, none, view.mapTo(w, start))
    for _ in range(8):
        app.processEvents()
    assert seen and not tree.dragging
    return seen


def test_a_sprig_drags_up_and_down_its_bloom_past_an_open_group(shown, monkeypatch):
    col, w, app, _message = shown
    tree = w.scene_tree
    for item in next(s for s in col.scenes if s.id == "b2").items:
        item.locked = True  # a lock keeps its place on the canvas, not in the list
    _press(w, app, lambda: _sprig(w, "s_frame"), "arrow")  # the group's things show between the two
    assert _items(col) == ["s_cam", "s_frame", "bd"]
    seen = _drag(w, app, monkeypatch, _sprig(w, "s_cam"), tree.visualItemRect(_sprig(w, "bd")).bottom() - 4)
    assert seen[0] is not None
    assert _items(col) == ["s_frame", "bd", "s_cam"]
    _drag(w, app, monkeypatch, _sprig(w, "s_cam"), tree.visualItemRect(_sprig(w, "s_frame")).top() + 3)
    assert _items(col) == ["s_cam", "s_frame", "bd"]


def test_a_groups_things_drag_into_order(shown, monkeypatch):
    col, w, app, _message = shown
    tree = w.scene_tree
    _press(w, app, lambda: _sprig(w, "s_frame"), "arrow")
    assert _items(col, "pframe") == ["txt", "art"]
    group = _sprig(w, "s_frame")
    _drag(w, app, monkeypatch, group.child(0), tree.visualItemRect(group.child(1)).bottom() - 3)
    assert _items(col, "pframe") == ["art", "txt"] and _items(col) == ["s_cam", "s_frame", "bd"]


def test_a_groups_thing_let_go_off_its_group_stays(shown, monkeypatch):
    col, w, app, _message = shown
    tree = w.scene_tree
    _press(w, app, lambda: _sprig(w, "s_frame"), "arrow")
    seen = _drag(w, app, monkeypatch, _sprig(w, "s_frame").child(1), tree.viewport().height() - 5)
    assert seen == [None] and _items(col, "pframe") == ["txt", "art"]
