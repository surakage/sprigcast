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
    assert [k.data(0, ROLE_NAME) for k in kids] == ["Facecam", "Chatting Frame", "Backdrop", "Add a Sprig"]
    assert [k.data(0, ROLE_ROW) for k in kids] == ["item", "item", "item", "add"]
    assert not kids[0].data(0, ROLE_GROUP) and kids[0].childCount() == 0  # one thing: shows as the thing
    assert kids[1].data(0, ROLE_GROUP)
    assert [kids[1].child(i).data(0, ROLE_NAME) for i in range(kids[1].childCount())] == ["Name Text", "Frame Art"]
    other, others = _kids(w, "b1")
    assert others == [] and not other.data(0, ROLE_OPEN)
    assert not hasattr(w.library, "count")  # (one plain list: no count on the title)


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


def test_group_then_ungroup(window):
    """(Petal ONE-PANEL-SPEC) Group ticks the sprigs in the list (the picked ones come ticked); Group N makes the
    group where they were, its row shows how many things it holds; with it picked the button reads Ungroup."""
    from sprigcast.app.library import ROLE_COUNT, ROLE_NAME, ROLE_ROW, ROLE_TICK, ROLE_UNGROUP

    col, w, app = window
    _bloom, kids = _kids(w)
    picks = [w._tree_row_key(kids[0])]
    w._focus_tree_row(picks[0], picks)
    for k in kids:
        if k.data(0, ROLE_ROW) == "item" and k.data(0, ROLE_NAME) == "Facecam":
            k.setSelected(True)
    w._group_button()
    app.processEvents()
    _bloom, kids = _kids(w)
    rows = {k.data(0, ROLE_NAME): k for k in kids if k.data(0, ROLE_ROW) == "item"}
    assert rows["Facecam"].data(0, ROLE_TICK) is True
    assert rows["Backdrop"].data(0, ROLE_TICK) is False
    assert rows["Chatting Frame"].data(0, ROLE_TICK) is None  # a group doesn't go in a group
    assert rows["Chatting Frame"].data(0, ROLE_COUNT) == 2
    assert kids[-1].data(0, ROLE_ROW) == "grouping"
    assert not w._grouping_widgets[1].isEnabled()  # one ticked: not yet
    w._tree_icon_clicked("tick", w.scene_tree.indexFromItem(rows["Backdrop"]))
    assert w._grouping_widgets[1].text() == "Group 2" and w._grouping_widgets[1].isEnabled()
    w._grouping_widgets[0].setText("Cam and Back")
    w._finish_grouping()
    bloom = col.scene("b2")
    assert len(bloom.items) == 2
    _bloom, kids = _kids(w)
    group = next(k for k in kids if k.data(0, ROLE_NAME) == "Cam and Back")
    assert group.data(0, ROLE_COUNT) == 2
    w._focus_tree_row(w._tree_row_key(group))
    w._refresh_kids()
    _bloom, kids = _kids(w)
    assert kids[-1].data(0, ROLE_ROW) == "add" and kids[-1].data(0, ROLE_UNGROUP)
    w._group_button()
    assert len(col.scene("b2").items) == 3


def test_ticking_is_called_off_and_esc_stops_it(window):
    from sprigcast.app.library import ROLE_ROW, ROLE_TICK

    col, w, app = window
    w._start_grouping(set())
    _bloom, kids = _kids(w)
    assert any(k.data(0, ROLE_TICK) is not None for k in kids)
    w.scene_tree.escaped.emit()
    _bloom, kids = _kids(w)
    assert all(k.data(0, ROLE_TICK) is None for k in kids)
    assert kids[-1].data(0, ROLE_ROW) == "add"
    assert len(col.scene("b2").items) == 3


def test_a_new_order_restacks_the_open_bloom(window):
    """(Petal) a sprig dragged down the open bloom goes further back; the order reads top = front. (The drag itself:
    test_row_icons.)"""
    from sprigcast.app.library import ROLE_ID

    col, w, app = window
    w.scene_tree.restacked.emit("b2", "", ["s_frame", "bd", "s_cam"])
    app.processEvents()
    scene = next(s for s in col.scenes if s.id == "b2")
    assert [i.source for i in scene.items] == ["s_cam", "bd", "s_frame"]  # back to front
    assert [k.data(0, ROLE_ID) for k in _kids(w)[1]][:3] == ["s_frame", "bd", "s_cam"]


def test_one_plain_list_no_bloom_folders_and_show_on_live(window):
    """(user 12-28 "we dont need bloom folder") no folder rows and no New Folder for blooms; each bloom has Show on
    Live in its menu instead of a folder's Live switch."""
    col, w, app = window
    from sprigcast.app.library import ROLE_ROW

    rows = w._library_rows()
    assert not any(r.data(0, ROLE_ROW) == "folder" for r in rows)
    assert not any("folder" in a.text().lower() for a in w.new_menu.actions() if "{" not in a.text()
                   and "sprig" not in a.text().lower())
    w._show_on_live("b1", False)
    assert col.scene("b1").show_on_live is False
    assert "b1" not in [s.id for _f, blooms in col.live_scenes("horizontal") for s in blooms]


def test_a_sprig_renames_and_removes_from_the_list(window, monkeypatch):
    """(Dew, build 6) F2 / right-click Rename / double-click rename a bloom's sprig on its own row, and Delete /
    right-click Remove take it out: both read the hidden Inside list before and did nothing."""
    from PySide6.QtWidgets import QMessageBox

    from sprigcast.app import main_window as mw
    from sprigcast.app.library import ROLE_ID

    col, w, app = window
    _bloom, kids = _kids(w)
    back = next(k for k in kids if k.data(0, ROLE_ID) == "bd")
    w._focus_tree_row(w._tree_row_key(back))
    w.scene_tree.setFocus()
    app.processEvents()
    monkeypatch.setattr(mw.QApplication, "focusWidget", staticmethod(lambda: w.scene_tree))
    monkeypatch.setattr(mw.popups, "ask_text", lambda *a, **k: ("Paper Backdrop", True))  # (the window isn't shown)
    w._rename_selected()
    app.processEvents()
    assert col.source("bd").name == "Paper Backdrop"
    monkeypatch.setattr(mw.msgbox, "question", lambda *a, **k: QMessageBox.StandardButton.Yes)
    _bloom, kids = _kids(w)
    back = next(k for k in kids if k.data(0, ROLE_ID) == "bd")
    w._focus_tree_row(w._tree_row_key(back))
    w._delete_key()
    app.processEvents()
    assert [i.source for i in col.scene("b2").items] == ["s_frame", "s_cam"]


def test_a_double_click_on_a_sprig_renames_it(window, monkeypatch):
    """(Dew, build 7) a double-click on a sprig in the list didn't start a rename (right-click Rename did)."""
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    from sprigcast.app.library import ROLE_GROUP, ROLE_NAME, ROLE_ROW

    col, w, app = window
    w.show()  # (the rename starts once the press is over, if the list is still on screen)
    app.processEvents()
    renamed = []
    monkeypatch.setattr(w, "_rename_tree_thing", lambda row: renamed.append(row.data(0, ROLE_NAME)))
    _bloom, kids = _kids(w)
    row = next(k for k in kids if k.data(0, ROLE_ROW) == "item" and not k.data(0, ROLE_GROUP))
    name = row.data(0, ROLE_NAME)
    tree = w.scene_tree
    spot = tree.visualItemRect(row).center()
    QTest.mouseClick(tree.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, spot)
    for _ in range(5):
        app.processEvents()  # (a real double-click: the first click's pick runs in between)
    QTest.mouseDClick(tree.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, spot)
    for _ in range(5):
        app.processEvents()
    assert renamed == [name]


def test_group_with_no_open_bloom_does_nothing(window):
    """(Dew, build 7) Group with no bloom open raised StopIteration (collection.scene finds nothing)."""
    col, w, app = window
    w._open_bloom_id = lambda: None
    w._group_button()  # no error


def test_a_blooms_menu_leads_with_add_a_sprig(window, monkeypatch):
    """(Dew, build 7) right-click on a bloom had only New > Sprig; it leads with Add a Sprig… for that bloom."""
    from sprigcast.app import main_window as mwm
    from sprigcast.app.library import ROLE_ID, ROLE_ROW
    from sprigcast.app.menu_look import GROUP

    col, w, app = window
    opened, shown = [], []
    monkeypatch.setattr(w, "open_add_leaf", lambda *a, **k: opened.append(w.selected_scene_id))
    monkeypatch.setattr(mwm.V1Menu, "exec", lambda self, *a: shown.append(self))
    w._pick_bloom("b1")
    app.processEvents()
    row = next(r for r in w._library_rows() if r.data(0, ROLE_ROW) == "bloom" and r.data(0, ROLE_ID) == "b1")
    w._scene_context_menu(w.scene_tree.visualItemRect(row).center())
    named = [a for a in shown[-1].actions() if a.text() and not a.property(GROUP)]
    # (Dew C22, Petal) New Bloom… first, then Add a Sprig… for that bloom; Delete alone at the foot, no New there
    assert named[0].text() == "New Bloom…" and named[1].text() == "Add a Sprig…"
    assert named[-1].text() == "Delete" and "New" not in [a.text() for a in named]
    assert "Comes in With" in [a.text() for a in named]
    first = named[1]
    first.trigger()
    for _ in range(5):
        app.processEvents()
    assert opened == ["b1"]


def test_the_rows_own_add_a_sprig_opens_add_a_sprig(window, monkeypatch):
    """(Dew, build 7) a click on "+ Add a Sprig" under a bloom opened nothing: the bloom's Scene went where its id
    belongs (StopIteration). A real click on the row's words opens Add a Sprig for that bloom."""
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QStyleOptionViewItem

    from sprigcast.app.library import ROLE_ROW

    col, w, app = window
    opened = []
    monkeypatch.setattr(w, "open_add_leaf", lambda *a, **k: opened.append(w.selected_scene_id))
    bloom, kids = _kids(w)
    add = kids[-1]
    assert add.data(0, ROLE_ROW) == "add"
    tree = w.scene_tree
    tree.scrollToItem(add)
    app.processEvents()
    index = tree.indexFromItem(add)
    option = QStyleOptionViewItem()
    option.rect = tree.visualRect(index)
    hit = tree.itemDelegate().geometry(option, index)["sprig_hit"].center()
    QTest.mouseClick(tree.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                     QPoint(int(hit.x()), int(hit.y())))
    for _ in range(5):
        app.processEvents()
    assert opened == ["b2"]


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


def test_a_plugins_own_sprig_is_one_row_with_a_gear_and_a_plugin_sprig_when_opened(window):
    """(Lichen, Linux build 17) Random Clip Player's sprig (the player and its frame) showed as "Group · 2 sprigs" in
    the list and on its card, with no gear."""
    from sprigcast.app.library import ROLE_COUNT, ROLE_GROUP, ROLE_ID
    from sprigcast.core.source import create_source

    pytest.importorskip("sprigcast.store.clip_player")
    col, w, app = window
    config = SourceConfig(id="clips-1", kind="clip_player", name="Random Clip Player", settings={})
    cls = type(create_source("clip_player", "x", {}))
    w._place_itself(cls, config, col.scene("b2"))
    app.processEvents()
    w._refresh_kids()
    _row, kids = _kids(w)
    placed = next(c for c in col.sources if c.kind == "scene" and c.settings.get("scene") not in ("pcam", "pframe"))
    row = next(k for k in kids if k.data(0, ROLE_ID) == placed.id)
    assert not row.data(0, ROLE_GROUP) and row.data(0, ROLE_COUNT) is None  # one thing, not "2"
    frame_row = next(k for k in kids if k.data(0, ROLE_ID) == "s_frame")
    assert frame_row.data(0, ROLE_GROUP) and frame_row.data(0, ROLE_COUNT) == 2  # a real group still is one
    part = col.scene(placed.settings["scene"])
    assert part.folder == col.plugins_folder().id
    w.selected_scene_id = part.id
    w._fill_bloom_card()
    assert w.prop_head.kind.text() == "Plugin Sprig"


def test_several_picked_get_group_in_the_list_and_the_preview(window, monkeypatch):
    """(Dew C10: only the preview had Swap With and only the list had Group) one menu: two sprigs picked, Group in
    both; Swap With sits beside Order."""
    from sprigcast.app import main_window as mwm
    from sprigcast.app.library import ROLE_ROW

    col, w, app = window
    shown = []
    monkeypatch.setattr(mwm.V1Menu, "exec", lambda self, *a: shown.append(self))
    w._pick_bloom("b2")
    app.processEvents()
    rows = [r for r in _kids(w)[1] if r.data(0, ROLE_ROW) == "item"][:2]
    w.scene_tree.clearSelection()
    for r in rows:
        r.setSelected(True)
    w._scene_context_menu(w.scene_tree.visualItemRect(rows[0]).center())
    listed = [a.text() for a in shown[-1].actions() if a.text()]
    assert "Group" in listed
    preview = [a.text() for a in w._preview_menu(w.build_canvas, 0).actions() if a.text()]
    assert "Group" in preview
