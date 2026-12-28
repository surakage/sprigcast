"""The icons on a row of the Blooms list, pressed with a real click (user 2026-12-28, build 7: the lock and the bin on a
picked sprig "when press does nothing"). The eye was always there; those two only show on the picked row."""

import pytest

from tests.test_left_column import _kids, window  # noqa: F401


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
