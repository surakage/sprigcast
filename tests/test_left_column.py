"""(Petal left-column-final, user 12-27) Build's one list: the open bloom's sprigs right under it, a group's things
under the group, Group for several picked, Ungroup on a group."""

import os

import pytest

from sprigcast.core.scene import Canvas, Scene, SceneCollection, SceneItem, SourceConfig


def _collection():
    def item(s, **k):
        return SceneItem(source=s, x=0, y=0, width=400, height=300, **k)

    things = [SourceConfig(id="cam", kind="camera", name="Facecam", settings={}),
              SourceConfig(id="art", kind="color", name="Frame Art", settings={"color": "#112233"}),
              SourceConfig(id="txt", kind="color", name="Name Text", settings={"color": "#223344"}),
              SourceConfig(id="bd", kind="color", name="Backdrop", settings={"color": "#334455"})]
    parts = [Scene(id="pcam", name="Facecam", canvas="horizontal", kind="part", items=[item("cam")]),
             Scene(id="pframe", name="Chatting Frame", canvas="horizontal", kind="part", items=[item("art"), item("txt")])]
    places = [SourceConfig(id="s_cam", kind="scene", name="Facecam", settings={"scene": "pcam"}),
              SourceConfig(id="s_frame", kind="scene", name="Chatting Frame", settings={"scene": "pframe"})]
    return SceneCollection(
        canvases=[Canvas(id="horizontal", width=1920, height=1080), Canvas(id="vertical", width=1080, height=1920)],
        sources=things + places,
        scenes=parts + [Scene(id="b1", name="Starting Soon", canvas="horizontal"),
                        Scene(id="b2", name="Just Chatting", canvas="horizontal",
                              items=[item("bd"), item("s_frame"), item("s_cam")]),
                        Scene(id="v1", name="Vertical", canvas="vertical")],
        active_scenes={"horizontal": "b2", "vertical": "v1"})


@pytest.fixture
def window(tmp_path, monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6.QtWidgets")
    import keyring
    from PySide6.QtCore import QCoreApplication, QSettings
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(keyring, "get_password", lambda svc, ref: None)
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName("LeftColumn")
    QSettings().clear()
    from sprigcast.app.main_window import MainWindow

    col = _collection()
    w = MainWindow(col, tmp_path / "scenes.json")
    w._set_mode("build")
    w._pick_bloom("b2")
    app.processEvents()
    w._refresh_kids()
    yield col, w, app
    w.close()


def _kids(w, bloom_id="b2"):
    from sprigcast.app.library import ROLE_ID, ROLE_ROW

    row = next(r for r in w._library_rows() if r.data(0, ROLE_ROW) == "bloom" and r.data(0, ROLE_ID) == bloom_id)
    return row, [row.child(i) for i in range(row.childCount())]


def test_open_bloom_lists_its_sprigs_front_first(window):
    from sprigcast.app.library import ROLE_GROUP, ROLE_NAME, ROLE_OPEN, ROLE_ROW

    _col, w, _app = window
    assert w.build_stage.inside_card.isHidden()  # one list: no second pane
    assert not w.library.tab_buttons  # no Blooms | Sprigs tabs
    bloom, kids = _kids(w)
    assert bloom.data(0, ROLE_OPEN)
    assert [k.data(0, ROLE_NAME) for k in kids] == ["Facecam", "Chatting Frame", "Backdrop", "Add"]
    assert [k.data(0, ROLE_ROW) for k in kids] == ["item", "item", "item", "add"]
    assert not kids[0].data(0, ROLE_GROUP) and kids[0].childCount() == 0  # one thing: shows as the thing
    assert kids[1].data(0, ROLE_GROUP)
    assert [kids[1].child(i).data(0, ROLE_NAME) for i in range(kids[1].childCount())] == ["Name Text", "Frame Art"]
    other, others = _kids(w, "b1")
    assert others == [] and not other.data(0, ROLE_OPEN)
    assert w.library.count.text() == "2"


def test_picking_a_row_picks_it_for_the_canvas(window):
    _col, w, _app = window
    _bloom, kids = _kids(w)
    w._focus_tree_row(w._tree_row_key(kids[2]))
    assert w._item().source == "bd"


def test_eye_hides_and_a_groups_thing_hides_here(window):
    col, w, _app = window
    _bloom, kids = _kids(w)
    key = w._tree_row_key(kids[2])
    w._tree_icon_act("eye", key)
    bloom = col.scene("b2")
    assert next(i for i in bloom.items if i.source == "bd").visible is False
    _bloom, kids = _kids(w)
    inner = w._tree_row_key(kids[1].child(0))
    w._tree_icon_act("eye", inner)
    assert "txt" in col.hidden_here(col.source("s_frame"))


def test_group_then_ungroup(window, monkeypatch):
    from sprigcast.app import card as popups
    from sprigcast.app.library import ROLE_NAME

    col, w, _app = window
    _bloom, kids = _kids(w)
    picks = [w._tree_row_key(kids[0]), w._tree_row_key(kids[2])]
    w._focus_tree_row(picks[0], picks)
    assert len(w.source_list.selectedItems()) == 2
    monkeypatch.setattr(popups, "ask_text", lambda *a, **k: ("Cam and Back", True))
    w._group_picked()
    bloom = col.scene("b2")
    assert len(bloom.items) == 2
    _bloom, kids = _kids(w)
    group = next(k for k in kids if k.data(0, ROLE_NAME) == "Cam and Back")
    w._focus_tree_row(w._tree_row_key(group))
    w._ungroup_picked()
    assert len(col.scene("b2").items) == 3


def test_drag_restacks_sprigs_in_the_open_bloom(window):
    """(Petal) a sprig dragged down the open bloom goes further back; the order reads top = front."""
    col, w, app = window
    from sprigcast.app.library import ROLE_ID, ROLE_ROW

    bloom = next(r for r in w._library_rows() if r.data(0, ROLE_ROW) == "bloom" and r.data(0, ROLE_ID) == "b2")
    rows = [bloom.child(k) for k in range(bloom.childCount())]
    assert [r.data(0, ROLE_ID) for r in rows if r.data(0, ROLE_ROW) == "item"] == ["s_cam", "s_frame", "bd"]
    first = bloom.takeChild(0)  # Facecam, the front one, dropped under Backdrop
    bloom.insertChild(2, first)
    w._scenes_dropped()
    app.processEvents()
    scene = next(s for s in col.scenes if s.id == "b2")
    assert [i.source for i in scene.items] == ["s_cam", "bd", "s_frame"]  # back to front


def test_folders_are_cards_with_a_foot(window):
    """(Petal) the list ends in a foot row; a folder's row is taller than a bloom's (its gap and bar)."""
    col, w, app = window
    from sprigcast.app.library import ROLE_ROW

    head = w.scene_tree.topLevelItem(0)
    assert head.child(head.childCount() - 1).data(0, ROLE_ROW) == "end"
    w.library.set_folded(True)
    assert all(head.child(k).isHidden() for k in range(head.childCount())
               if head.child(k).data(0, ROLE_ROW) not in ("folder", "end"))
    w.library.set_folded(False)
    assert not head.child(0).isHidden()


def test_the_open_blooms_old_rows_are_let_go(window):
    """Each change to the open bloom makes its rows again. The old ones stayed for good (takeChildren keeps them alive
    in PySide): a 24/7 show kept every row it ever made, about 2 KB each."""
    import gc

    from PySide6.QtWidgets import QTreeWidgetItem

    def rows():
        gc.collect()
        return sum(type(o) is QTreeWidgetItem for o in gc.get_objects())

    _col, w, _app = window
    before = rows()
    for _ in range(5):
        w._refresh_kids()
    assert before > 0 and rows() == before
