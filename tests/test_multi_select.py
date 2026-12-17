"""(user 2026-12-17) Shift picks a run of sprigs, Ctrl picks one more, and Delete removes them all after one pop-up."""

import pytest

from sprigcast.core.scene import Scene, SceneItem, SourceConfig


@pytest.fixture(scope="module")
def app():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def _rows(tree):
    stack = [tree.topLevelItem(i) for i in range(tree.topLevelItemCount())]
    while stack:
        item = stack.pop(0)
        yield item
        stack.extend(item.child(i) for i in range(item.childCount()))


def _window(tmp_path, monkeypatch, name):
    import keyring
    from PySide6.QtCore import QCoreApplication, QSettings

    from sprigcast.app.main import load_collection
    from sprigcast.app.main_window import MainWindow

    monkeypatch.setattr(keyring, "get_password", lambda svc, ref: None)
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName(name)
    QSettings().clear()
    col = load_collection(tmp_path / "scenes.json")
    canvas = col.canvases[0].id
    for n in range(5):
        col.scenes.append(Scene(id=f"part-t{n}", name=f"Sprig {n}", canvas=canvas, kind="part"))
    bloom = col.scenes_for(canvas)[0]
    col.sources.append(SourceConfig(id="use-t1", kind="scene", name="Sprig 1", settings={"scene": "part-t1"}))
    bloom.items.append(SceneItem(source="use-t1"))
    w = MainWindow(col, tmp_path / "scenes.json")
    w.show()
    from sprigcast.app.library import PART_ROOT

    w.library.set_tab(PART_ROOT)
    w._refresh_scenes()
    app_events()
    return w, col


def app_events():
    from PySide6.QtWidgets import QApplication

    for _ in range(3):
        QApplication.processEvents()


def _click(w, scene_id, modifier=None):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    row = next(r for r in _rows(w.scene_tree) if r.data(0, _role_id()) == scene_id)
    w.scene_tree.scrollToItem(row)
    rect = w.scene_tree.visualItemRect(row)
    QTest.mouseClick(w.scene_tree.viewport(), Qt.MouseButton.LeftButton,
                     modifier or Qt.KeyboardModifier.NoModifier, rect.center())


def _role_id():
    from sprigcast.app.library import ROLE_ID

    return ROLE_ID


def test_shift_and_ctrl_pick_several_sprigs_and_delete_removes_them_after_one_pop_up(app, tmp_path, monkeypatch):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QMessageBox

    from sprigcast.app import message as msgbox

    asked = []
    monkeypatch.setattr(msgbox, "question", lambda *a, **k: (asked.append(a[1:]), QMessageBox.StandardButton.Yes)[1])
    w, col = _window(tmp_path, monkeypatch, "MultiPick")
    try:
        _click(w, "part-t0")
        _click(w, "part-t2", Qt.KeyboardModifier.ShiftModifier)  # Sprig 0, 1 and 2
        _click(w, "part-t4", Qt.KeyboardModifier.ControlModifier)  # and Sprig 4
        picked = {r.data(0, _role_id()) for r in w._picked_rows()}
        assert picked >= {"part-t0", "part-t2", "part-t4"} and "part-t3" not in picked
        w._refresh_scenes()  # a list rebuild keeps the pick
        assert {r.data(0, _role_id()) for r in w._picked_rows()} == picked
        w._delete_key_in_list()
        assert len(asked) == 1  # one pop-up for all of them
        title, words = asked[0][0], asked[0][1]
        assert str(len(picked)) in title and "Sprig 4" in words and "Gaming" not in title
        ids = {s.id for s in col.scenes}
        assert not ids & picked and "part-t3" in ids
        assert all(s.source != "use-t1" for b in col.scenes for s in b.items)  # gone from the bloom too
    finally:
        w.close()


def test_one_picked_row_still_gets_its_own_pop_up(app, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    from sprigcast.app import message as msgbox

    asked = []
    monkeypatch.setattr(msgbox, "question", lambda *a, **k: (asked.append(a[1:]), QMessageBox.StandardButton.No)[1])
    w, col = _window(tmp_path, monkeypatch, "MultiPickOne")
    try:
        _click(w, "part-t3")
        w._delete_key_in_list()
        assert len(asked) == 1 and "Sprig 3" in asked[0][1] and col.scene("part-t3") is not None
    finally:
        w.close()


def test_several_picked_leaves_go_after_one_pop_up(app, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    from sprigcast.app import message as msgbox

    asked = []
    monkeypatch.setattr(msgbox, "question", lambda *a, **k: (asked.append(a[1:]), QMessageBox.StandardButton.Yes)[1])
    w, col = _window(tmp_path, monkeypatch, "MultiPickLeaves")
    try:
        bloom = col.scenes_for(col.canvases[0].id)[0]
        for n in range(3):
            col.sources.append(SourceConfig(id=f"col-{n}", kind="color", name=f"Colour {n}",
                                            settings={"color": "#ff0000ff", "width": 8, "height": 8}))
            bloom.items.append(SceneItem(source=f"col-{n}"))
        w.selected_scene_id = bloom.id
        w._refresh_sources()
        before = len(bloom.items)
        w.source_list.setCurrentRow(0)
        w.source_list.item(1).setSelected(True)
        w.item_actions["remove"].trigger()
        assert len(asked) == 1 and "2" in asked[0][0]
        assert len(bloom.items) == before - 2
        assert [i.source for i in bloom.items][-1] != "col-2"  # the top rows went
    finally:
        w.close()
