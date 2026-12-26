"""Build's path bar (0.7): Bloom › Sprig › Leaf, the level you're on lit, the ones above it a click away."""

import pytest

pytest.importorskip("PySide6")

from sprigcast.core.scene import Canvas, Scene, SceneCollection, SceneItem, SourceConfig  # noqa: E402


def _collection():
    def item(source):
        return SceneItem(source=source, width=100, height=100)

    return SceneCollection(
        canvases=[Canvas(id="horizontal", width=1280, height=720, fps=30)],
        sources=[SourceConfig(id="bg", kind="color", name="Background"), SourceConfig(id="cam", kind="color", name="Camera"),
                 SourceConfig(id="g", kind="scene", name="Gameplay Sprig", settings={"scene": "p1"}),
                 SourceConfig(id="in", kind="scene", name="Overlay Sprig", settings={"scene": "p2"})],
        scenes=[Scene(id="b1", name="Gameplay", canvas="horizontal", items=[item("bg"), item("g")]),
                Scene(id="p1", name="Gameplay Sprig", canvas="horizontal", kind="part", items=[item("in"), item("cam")]),
                Scene(id="p2", name="Overlay Sprig", canvas="horizontal", kind="part", items=[item("cam")]),
                Scene(id="p3", name="Spare", canvas="horizontal", kind="part", items=[item("cam")])],
        active_scenes={"horizontal": "b1"})


def _said(crumbs):
    return [(c.kind, c.name, c.on) for c in crumbs]


def test_the_path_names_every_level():
    from sprigcast.app.build_path import crumbs_for

    col = _collection()
    bloom, sprig, inner, spare = (col.scene(i) for i in ("b1", "p1", "p2", "p3"))
    pick, sprig_next = ("next", "Pick a Leaf", False), ("next", "Pick a Sprig", False)
    assert crumbs_for(col, None, None, None) == []
    assert _said(crumbs_for(col, bloom, None, None)) == [("bloom", "Gameplay", True), sprig_next]
    assert _said(crumbs_for(col, bloom, bloom.items[0], None)) == [("bloom", "Gameplay", False), ("leaf", "Background", True)]
    # a sprig picked in the bloom: the next level opens it
    path = crumbs_for(col, bloom, bloom.items[1], None)
    assert _said(path) == [("bloom", "Gameplay", False), ("sprig", "Gameplay Sprig", True), pick] and path[-1].id == "p1"
    # a sprig in a sprig: every one on the way down
    assert _said(crumbs_for(col, inner, inner.items[0], bloom)) == [
        ("bloom", "Gameplay", False), ("sprig", "Gameplay Sprig", False), ("sprig", "Overlay Sprig", False),
        ("leaf", "Camera", True)]
    # one the bloom doesn't show isn't drawn as if it were in it: the bloom is only the way back
    assert _said(crumbs_for(col, sprig, None, bloom))[0] == ("bloom", "Gameplay", False)
    assert _said(crumbs_for(col, spare, None, bloom)) == [("back", "Gameplay", False), ("sprig", "Spare", True), pick]


def test_long_names_end_in_dots_and_never_run_out_of_the_bar():
    from PySide6.QtWidgets import QApplication

    from sprigcast.app.build_path import Crumb, PathBar

    app = QApplication.instance() or QApplication([])
    bar = PathBar()
    bar.resize(320, 34)
    bar.show()
    long = "Just Chatting Camera & Overlay Sprig For Fridays"
    bar.show_path([Crumb("bloom", "Gameplay", "b", ("bloom", "green")), Crumb("sprig", long, "p", ("layers", "amber")), Crumb("leaf", "Camera", "c", on=True)])
    app.processEvents()
    # no room: the levels above are their tiles, the whole name in the tooltip; where you are keeps its words
    assert [b.text() for b in bar.buttons] == ["", "", "Camera"]
    assert bar.buttons[1].toolTip() == long and not bar.buttons[1].icon().isNull()
    assert bar.buttons[2].geometry().right() <= bar.width()
    bar.show_path([Crumb("bloom", "Gameplay", "b", ("bloom", "green")), Crumb("sprig", long, "p", ("layers", "amber"), on=True),
                   Crumb("next", "Pick a Leaf", "", ("plugleaf", "green"), tip="Pick one")])
    app.processEvents()
    assert [b.text() for b in bar.buttons][::2] == ["", ""] and bar.buttons[1].text().endswith("…")  # the longest it can be
    assert not bar.buttons[2].icon().isNull() and bar.buttons[2].toolTip() == "Pick a Leaf: Pick one"
    assert bar.buttons[2].geometry().right() <= bar.width()
    bar.resize(900, 34)
    app.processEvents()
    # (Petal's lighter toolbar 12-25) with its words, what's next has a down arrow, not its tile
    assert [b.text() for b in bar.buttons][::2] == ["Gameplay", "Pick a Leaf"] and not bar.buttons[2].icon().isNull()
    bar.show_path([Crumb("bloom", "Gameplay", "b", ("bloom", "green")), Crumb("sprig", long, "p", ("layers", "amber")), Crumb("leaf", "Camera", "c", on=True)])
    app.processEvents()
    bar.resize(900, 34)
    app.processEvents()
    assert bar.buttons[1].text() == long.replace("&", "&&")
    bar.deleteLater()


def test_the_path_follows_the_pick_and_goes_back_up(tmp_path, monkeypatch):
    import keyring
    from PySide6.QtWidgets import QApplication

    from sprigcast.app.main_window import MainWindow

    QApplication.instance() or QApplication([])
    monkeypatch.setattr(keyring, "get_password", lambda *a: None)
    w = MainWindow(_collection(), tmp_path / "scenes.json")
    try:
        w._set_mode("build")
        w.show()
        bar = w.build_stage.path_bar

        def on():
            return next(c.name for c in bar.crumbs if c.on)

        w._pick_bloom("b1")
        w.source_list.setCurrentRow(-1)
        assert on() == "Gameplay" and w.build_stage.inside_title.text() == "Sprigs"  # a bloom holds sprigs
        w.source_list.setCurrentRow(0)  # the top one: the sprig
        assert on() == "Gameplay Sprig" and w._scene().id == "b1"
        bar.buttons[-1].click()  # Pick a Leaf: opens it
        assert w._scene().id == "p1" and on() == "Gameplay Sprig"
        assert w.build_stage.inside_title.text() == "Leaves" and "leaf" in w.leaf_finder.field.placeholderText()
        w.source_list.setCurrentRow(1)  # the sprig inside it
        bar.buttons[-1].click()
        w.source_list.setCurrentRow(0)
        assert w._scene().id == "p2" and on() == "Camera"
        assert [c.name for c in bar.crumbs] == ["Gameplay", "Gameplay Sprig", "Overlay Sprig", "Camera"]
        bar.buttons[2].click()  # its own level: nothing picked
        assert w._scene().id == "p2" and on() == "Overlay Sprig"
        bar.buttons[1].click()
        assert w._scene().id == "p1"
        bar.buttons[0].click()
        assert w._scene().id == "b1" and w.build_stage.inside_title.text() == "Sprigs"
    finally:
        w.close()


def test_a_leafs_tile_is_the_one_leaves_shows():
    from sprigcast.app.build_path import crumbs_for
    from sprigcast.app.build_stage import KIND_TILES
    from sprigcast.app.main_window import MainWindow

    bloom = Scene(id="b", name="Console", canvas="horizontal", items=[SceneItem(source="cap"), SceneItem(source="cam")])
    col = SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080)], scenes=[bloom],
                          sources=[SourceConfig(id="cap", kind="camera", name="Elgato HD60 X"),
                                   SourceConfig(id="cam", kind="camera", name="Logitech C920")])
    tiles = [crumbs_for(col, bloom, item, None, MainWindow._look_kind)[-1].tile for item in bloom.items]
    assert tiles == [KIND_TILES["capture_card"], KIND_TILES["camera"]]


def test_blooms_and_sprigs_tabs_switch_what_is_open_at_once(tmp_path, monkeypatch):
    """(user 2026-12-23) Blooms shows a bloom's sprigs on the right, Sprigs a sprig's leaves, as soon as it's picked."""
    import keyring
    from PySide6.QtWidgets import QApplication

    from sprigcast.app.library import PART_ROOT
    from sprigcast.app.main_window import MainWindow

    QApplication.instance() or QApplication([])
    monkeypatch.setattr(keyring, "get_password", lambda *a: None)
    w = MainWindow(_collection(), tmp_path / "scenes.json")
    try:
        w._set_mode("build")
        w.show()
        w._pick_bloom("b1")
        w.source_list.setCurrentRow(-1)
        w.library.tab_buttons[PART_ROOT].click()
        assert w._scene().id == "p1" and w.build_stage.inside_title.text() == "Leaves"  # the bloom's own sprig
        w.library.tab_buttons[""].click()
        assert w._scene().id == "b1" and w.build_stage.inside_title.text() == "Sprigs"
        assert w.library.tab == ""
    finally:
        w.close()
