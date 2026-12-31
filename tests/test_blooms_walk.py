"""The Blooms list the way a streamer uses it, by mouse (user 2026-12-28, build 7: "the biggest thing is the blooms and
sprigs"): what a press on each row and each right-click entry does."""

import pytest

from tests.test_left_column import window  # noqa: F401 (a fixture)
from tests.test_row_icons import _ids, _press, _sprig, shown  # noqa: F401 (shown is a fixture)


@pytest.fixture
def linked(shown):  # noqa: F811
    """Just Chatting with its vertical twin, Facecam and the frame in both."""
    from sprigcast.core.scene import SceneItem

    col, w, app, message = shown
    twin = next(s for s in col.scenes if s.id == "v1")
    twin.linked_to = "b2"
    twin.items = [SceneItem(source=i, x=0, y=0, width=400, height=300) for i in ("s_frame", "s_cam")]
    from sprigcast.core.scene import Scene

    col.scenes.append(Scene(id="v2", name="Vertical 2", canvas="vertical"))
    w._refresh_all()
    app.processEvents()
    return col, w, app, twin


def _answers(monkeypatch, at):
    from sprigcast.app import card

    asked = []
    monkeypatch.setattr(card, "ask_choice", lambda _p, title, label, items, *_a, **_k: asked.append((title, items)) or at)
    return asked


@pytest.mark.parametrize("at, stays", [(0, False), (1, True), (None, True)])
def test_the_bin_asks_once_for_both_canvases(linked, monkeypatch, at, stays):
    col, w, app, twin = linked
    asked = _answers(monkeypatch, at)
    bloom = next(s for s in col.scenes if s.id == "b2")
    _press(w, app, lambda: _sprig(w, "s_cam"), "name")
    _press(w, app, lambda: _sprig(w, "s_cam"), "trash")
    assert len(asked) == 1 and asked[0][1] == ["Both Horizontal and Vertical", "Only Horizontal"]
    assert any(i.source == "s_cam" for i in bloom.items) is (at is None)
    assert any(i.source == "s_cam" for i in twin.items) is stays


@pytest.mark.parametrize("at, stays", [(0, False), (1, True)])
def test_a_bloom_goes_with_its_twin(linked, monkeypatch, at, stays):
    col, w, app, _twin = linked
    _answers(monkeypatch, at)
    w.selected_scene_id = "b2"
    w._remove_scene()
    left = {s.id for s in col.scenes}
    assert "b2" not in left and ("v1" in left) is stays
    assert col.active_scenes["horizontal"] == "b1"
    assert col.active_scenes["vertical"] == ("v1" if stays else "v2")


def test_show_on_live_covers_the_twin(linked):
    col, w, _app, twin = linked
    w._show_on_live("b2", False)
    assert not twin.show_on_live
    assert not {"b2", "v1"} & {s.id for c in ("horizontal", "vertical") for _f, group in col.live_scenes(c) for s in group}
    w._show_on_live("b2", True)
    assert twin.show_on_live


def test_delete_takes_every_picked_sprig(shown, monkeypatch):  # noqa: F811
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QMessageBox

    col, w, app, message = shown
    asked = []
    monkeypatch.setattr(message, "question", lambda _p, _t, words, *a, **k: asked.append(words) or QMessageBox.StandardButton.Yes)
    _press(w, app, lambda: _sprig(w, "s_cam"), "name")
    at = w.scene_tree.visualItemRect(_sprig(w, "bd")).center()
    QTest.mouseClick(w.scene_tree.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ControlModifier, at)
    app.processEvents()
    w._delete_key_in_list()
    assert len(asked) == 1 and "Facecam" in asked[0] and "Backdrop" in asked[0]
    assert [i.source for i in next(s for s in col.scenes if s.id == "b2").items] == ["s_frame"]


@pytest.mark.parametrize("at, stays", [(0, False), (1, True), (None, True)])
def test_delete_several_asks_once_for_both_canvases(linked, monkeypatch, at, stays):
    """(Dew, build 11: five went, their copies on Vertical stayed and nothing said so)"""
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    col, w, app, twin = linked
    asked = _answers(monkeypatch, at)
    bloom = next(s for s in col.scenes if s.id == "b2")
    had = [i.source for i in bloom.items]
    _press(w, app, lambda: _sprig(w, "s_cam"), "name")
    there = w.scene_tree.visualItemRect(_sprig(w, "bd")).center()  # (Backdrop is on Horizontal only)
    QTest.mouseClick(w.scene_tree.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ControlModifier, there)
    app.processEvents()
    w._delete_key_in_list()
    assert asked == [("Remove 2 Sprigs", ["Both Horizontal and Vertical", "Only Horizontal"])]
    assert [i.source for i in bloom.items] == (had if at is None else ["s_frame"])
    assert [i.source for i in twin.items] == (["s_frame", "s_cam"] if stays else ["s_frame"])


@pytest.mark.parametrize("source_id", ["s_cam", "s_frame"])
def test_rename_in_the_menu_renames_on_the_row(shown, source_id):  # noqa: F811
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QLineEdit

    col, w, app, _message = shown
    _press(w, app, lambda: _sprig(w, source_id), "name")
    w._rename_item()
    app.processEvents()
    box = next(e for e in w.scene_tree.findChildren(QLineEdit) if e.isVisible())
    box.setText("Renamed")
    QTest.keyClick(box, Qt.Key.Key_Return)
    QTest.qWait(50)
    assert "Renamed" in {c.name for c in col.sources} | {s.name for s in col.scenes}


def test_a_double_click_on_a_group_opens_it(shown):  # noqa: F811
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    _col, w, app, _message = shown
    was = _sprig(w, "s_frame").isExpanded()
    at = w.scene_tree.visualItemRect(_sprig(w, "s_frame")).center()
    for press in (QTest.mouseClick, QTest.mouseDClick):
        press(w.scene_tree.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, at)
    QTest.qWait(100)
    assert (w.in_place is not None, _sprig(w, "s_frame").isExpanded()) == (True, True), was


def test_a_folded_blooms_arrow_opens_it_with_one_press(shown):  # noqa: F811
    """(user 2026-12-29, build 8: "i have to press it twice each time") a bloom folded earlier came back folded, its
    arrow pointing down over no sprigs: the first press only picked it."""
    from sprigcast.app.library import ROLE_ID, ROLE_ROW

    _col, w, app, _message = shown

    def bloom(scene_id):
        return next(r for r in w._library_rows() if r.data(0, ROLE_ROW) == "bloom" and r.data(0, ROLE_ID) == scene_id)

    def press(scene_id, part="arrow"):
        _press(w, app, lambda: bloom(scene_id), part)
        app.processEvents()

    assert w._open_bloom_id() == "b2" and bloom("b2").isExpanded()
    press("b2")
    assert not bloom("b2").isExpanded()
    press("b1")
    assert bloom("b1").isExpanded() and w._open_bloom_id() == "b1"
    press("b2")
    assert w._open_bloom_id() == "b2" and bloom("b2").isExpanded()
    press("b2")
    press("b1")
    press("b2", "name")  # its name opens it with its sprigs showing, too
    assert bloom("b2").isExpanded()
