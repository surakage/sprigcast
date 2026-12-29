"""(user 2026-12-29) One sprig in several places: linked across the canvases or by its name, its settings are shared
and its place and size stay each bloom's own."""

import os

import pytest

from sprigcast.core.scene import PART_KIND, Canvas, Scene, SceneCollection, SceneItem, SourceConfig


def _placed(n, part, name):
    return SourceConfig(id=f"p{n}", kind=PART_KIND, name=name, settings={"scene": part})


def _collection():
    col = SceneCollection(
        canvases=[Canvas(id="horizontal", width=1920, height=1080), Canvas(id="vertical", width=1080, height=1920)],
        sources=[SourceConfig(id="red", kind="color", name="Card", settings={"color": "#ff0000"}),
                 SourceConfig(id="blue", kind="color", name="Back", settings={"color": "#0000ff"}),
                 SourceConfig(id="green", kind="color", name="Moss", settings={"color": "#00ff00"}),
                 _placed(1, "h", "Card"), _placed(2, "h", "Card"), _placed(3, "v", "Back"), _placed(4, "o", "Moss")],
        scenes=[Scene(id="h", name="Card", canvas="horizontal", kind="part", items=[SceneItem(source="red")]),
                Scene(id="v", name="Back", canvas="vertical", kind="part", items=[SceneItem(source="blue")]),
                Scene(id="o", name="Moss", canvas="horizontal", kind="part", items=[SceneItem(source="green")]),
                Scene(id="b1", name="Main", canvas="horizontal", items=[SceneItem(source="p1", x=10, y=20)]),
                Scene(id="b2", name="Break", canvas="horizontal",
                      items=[SceneItem(source="p2", x=300, y=400, scale=0.5), SceneItem(source="p4", x=70, y=80)]),
                Scene(id="b3", name="Tall", canvas="vertical", items=[SceneItem(source="p3", x=33, y=44, scale=0.7)])],
        active_scenes={"horizontal": "b1", "vertical": "b3"},
    )
    return col


@pytest.fixture
def window(tmp_path, monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6.QtWidgets")
    import keyring
    from PySide6.QtCore import QCoreApplication, QSettings
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    monkeypatch.setattr(keyring, "get_password", lambda svc, ref: None)
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName("link-sprigs")
    QSettings().clear()
    from sprigcast.app.main_window import MainWindow

    w = MainWindow(_collection(), tmp_path / "scenes.json")
    w._set_mode("build")
    yield w
    w.close()


def _pick(w, bloom, placed):
    w.build_canvas = w.collection.scene(bloom).canvas
    w.selected_scene_id = bloom
    w._refresh_sources()
    items = w.collection.scene(bloom).items
    index = next(i for i, item in enumerate(items) if item.source == placed)
    w.source_list.setCurrentRow(len(items) - 1 - index)
    assert w._item().source == placed
    w._refresh_properties()


def _spot(col, bloom, n=0):
    item = col.scene(bloom).items[n]
    return item.x, item.y, item.scale, item.sy, item.crop


def _thing(col, placed, canvas):
    part = col.part_of(col.source(placed))
    return col.source(col.shape_for(part, canvas).items[0].source)


def _answer(monkeypatch, yes):
    from PySide6.QtWidgets import QMessageBox

    from sprigcast.app import main_window

    asked = []
    B = QMessageBox.StandardButton
    monkeypatch.setattr(main_window.msgbox, "question", lambda *a, **k: asked.append(a[2]) or (B.Yes if yes else B.No))
    return asked


def test_a_vertical_sprig_links_with_a_horizontal_one_from_the_inspector(window):
    w, col = window, window.collection
    _pick(w, "b1", "p1")
    assert w.prop_link.isHidden()  # the horizontal one is what others link with
    _pick(w, "b3", "p3")
    assert not w.prop_link.isHidden() and w.prop_link.text().strip() == "Link with Horizontal"
    w._fill_sprig_link_menu()
    assert [a.text() for a in w.prop_link_menu.actions()] == ["Card", "Moss"]
    before = _spot(col, "b3")
    w.prop_link_menu.actions()[0].trigger()
    placed = col.scene("b3").items[0].source
    assert _thing(col, placed, "vertical").settings["color"] == "#ff0000"
    assert _thing(col, placed, "vertical") is _thing(col, "p1", "horizontal")
    assert _spot(col, "b3") == before
    assert col.source(placed).name == "Card (Vertical)" and col.source("p1").name == "Card"
    assert w.prop_name.text() == "Card (Vertical)" and w.prop_link.text().strip() == "Linked with Card"


def test_renaming_the_horizontal_one_renames_the_linked_one_and_unlink_keeps_the_settings(window):
    w, col = window, window.collection
    _pick(w, "b3", "p3")
    w._link_sprig("h")
    _pick(w, "b1", "p1")
    w.prop_name.setText("Cam")
    w._on_name_edited()
    placed = col.scene("b3").items[0].source
    assert col.source("p1").name == col.source("p2").name == "Cam" and col.source(placed).name == "Cam (Vertical)"
    _pick(w, "b3", placed)
    w._fill_sprig_link_menu()
    w.prop_link_menu.actions()[0].trigger()
    mine = _thing(col, col.scene("b3").items[0].source, "vertical")
    assert mine is not _thing(col, "p1", "horizontal") and mine.settings["color"] == "#ff0000"
    assert w.prop_link.text().strip() == "Link with Horizontal"


def test_moving_it_in_one_bloom_leaves_the_others_where_they_are(window):
    w, col = window, window.collection
    _pick(w, "b3", "p3")
    w._link_sprig("h")
    second, tall = _spot(col, "b2"), _spot(col, "b3")
    _pick(w, "b1", "p1")
    w.spin["x"].setValue(555)
    w.spin["y"].setValue(222)
    assert _spot(col, "b1")[:2] != (10, 20)
    assert _spot(col, "b2") == second and _spot(col, "b3") == tall


def test_the_name_of_another_sprig_asks_and_makes_it_that_sprig(window, monkeypatch):
    w, col = window, window.collection
    asked = _answer(monkeypatch, True)
    _pick(w, "b2", "p4")
    before = _spot(col, "b2", 1)
    w.prop_name.setText("card")
    w._on_name_edited()
    placed = col.scene("b2").items[1].source
    assert len(asked) == 1 and col.source(placed).name == "Card"
    assert _thing(col, placed, "horizontal") is _thing(col, "p1", "horizontal") and _spot(col, "b2", 1) == before


def test_no_keeps_it_a_sprig_of_its_own_with_a_free_name(window, monkeypatch):
    w, col = window, window.collection
    asked = _answer(monkeypatch, False)
    _pick(w, "b2", "p4")
    w.prop_name.setText("Card")
    w._on_name_edited()
    assert len(asked) == 1 and col.source("p4").name == "Card 2"
    assert _thing(col, "p4", "horizontal").settings["color"] == "#00ff00"


def test_by_mouse_link_and_drag_the_number_boxes_stay_apart(window):
    """The whole walk with real clicks: the vertical tab, the sprig's row, Link with Horizontal, its menu's row."""
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    w, col = window, window.collection
    w.resize(1440, 900)
    w.show()
    w.canvas_tabs.setCurrentIndex(1)
    QTest.qWait(300)
    tree = w.scene_tree

    def rows(item=None):
        kids = [tree.topLevelItem(i) for i in range(tree.topLevelItemCount())] if item is None else \
            [item.child(i) for i in range(item.childCount())]
        for kid in kids:
            yield kid
            yield from rows(kid)

    row = next(r for r in rows() if r.text(0) == "Back")
    tree.scrollToItem(row)
    QTest.mouseClick(tree.viewport(), Qt.MouseButton.LeftButton, pos=tree.visualItemRect(row).center())
    QTest.qWait(100)
    assert w._item() is not None and w._item().source == "p3" and w.prop_link.isVisible()
    before = _spot(col, "b3")
    w._fill_sprig_link_menu()
    menu = w.prop_link_menu
    menu.popup(w.prop_link.mapToGlobal(w.prop_link.rect().bottomLeft()))
    QTest.qWait(100)
    act = next(a for a in menu.actions() if a.text() == "Card")
    QTest.mouseClick(menu, Qt.MouseButton.LeftButton, pos=menu.actionGeometry(act).center())
    QTest.qWait(200)
    assert w.prop_link.text().strip() == "Linked with Card" and _spot(col, "b3") == before
    assert any(r.text(0) == "Card (Vertical)" for r in rows())
    if os.environ.get("LINK_SHOT"):
        w.grab().save(os.environ["LINK_SHOT"])


def _grouped(col):
    """The horizontal Card (in two blooms) and the vertical Back each become a group of two, and Moss too."""
    for n, (part, colour) in enumerate((("h", "#111111"), ("v", "#222222"), ("o", "#333333"))):
        col.sources.append(SourceConfig(id=f"x{n}", kind="color", name=f"Extra {n}", settings={"color": colour}))
        col.scene(part).items.append(SceneItem(source=f"x{n}", x=5 * n, y=9))


def test_a_vertical_group_links_with_a_horizontal_one(window):
    w, col = window, window.collection
    _grouped(col)
    w._refresh_all()
    _pick(w, "b3", "p3")
    assert not w.prop_link.isHidden() and w.prop_link.text().strip() == "Link with Horizontal"
    before, inside = _spot(col, "b3"), [(i.x, i.y) for i in col.scene("v").items]
    w._fill_sprig_link_menu()
    next(a for a in w.prop_link_menu.actions() if a.text() == "Card").trigger()
    placed = col.scene("b3").items[0].source
    layout = col.shape_for(col.part_of(col.source(placed)), "vertical")
    assert [i.source for i in layout.items] == [i.source for i in col.scene("h").items]
    assert _spot(col, "b3") == before and [(i.x, i.y) for i in layout.items] == inside
    assert col.source(placed).name == "Card (Vertical)" and w.prop_link.text().strip() == "Linked with Card"


def test_a_group_of_other_things_has_nothing_to_link_with(window):
    w, col = window, window.collection
    _grouped(col)
    col.source("x1").kind = "text"
    w._refresh_all()
    _pick(w, "b3", "p3")
    assert w.prop_link.isHidden()


def test_a_group_is_renamed_in_every_bloom_and_another_groups_name_asks(window, monkeypatch):
    w, col = window, window.collection
    _grouped(col)
    w._refresh_all()
    _pick(w, "b1", "p1")
    w.prop_name.setText("Desk")
    w._on_name_edited()
    assert col.source("p1").name == col.source("p2").name == "Desk"
    asked = _answer(monkeypatch, True)
    _pick(w, "b2", "p4")
    before = _spot(col, "b2", 1)
    w.prop_name.setText("Desk")
    w._on_name_edited()
    placed = col.scene("b2").items[1].source
    assert len(asked) == 1 and col.part_of(col.source(placed)).id == "h" and _spot(col, "b2", 1) == before
