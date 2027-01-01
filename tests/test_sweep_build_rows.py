"""Dew's app sweep 2026-12-08: Build's Leaves rows and an open sprig's Back."""
import pytest

from sprigcast.core.scene import SceneItem, SourceConfig


@pytest.fixture
def qapp():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def _window(qapp, tmp_path, monkeypatch, name):
    import keyring
    from PySide6.QtCore import QCoreApplication, QSettings
    from sprigcast.app.main import load_collection
    from sprigcast.app.main_window import MainWindow
    from sprigcast.app import new_sprig

    monkeypatch.setattr(keyring, "get_password", lambda svc, ref: None)
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName(name)
    QSettings().clear()
    monkeypatch.setattr(new_sprig, "ask", lambda *a, **k: new_sprig.SprigChoice("Critter Catch", ["horizontal"]))
    col = load_collection(tmp_path / "scenes.json")
    return col, MainWindow(col, tmp_path / "scenes.json")


def _sprig_in_bloom(w, col, leaves):
    w._add_part()
    part = w._scene()
    for i in range(leaves):
        col.sources.append(SourceConfig(id=f"leaf{i}", kind="color", name=f"Leaf {i}", settings={"width": 64, "height": 36}))
        part.items.append(SceneItem(source=f"leaf{i}"))
    show = col.active_scene("horizontal")
    w.selected_scene_id = show.id
    w._refresh_sources()
    w._add_part_source(part.id)
    w._refresh_sources()
    row = next(r for r in range(w.source_list.count())
               if (w.source_list.setCurrentRow(r) or True) and w._item() is show.items[-1])
    return show, row


def test_one_leaf_sprig_gear_opens_its_leaf_settings(qapp, tmp_path, monkeypatch):
    """(sweep 1) a plugin's own sprig: the row's gear opens the leaf's settings, not the sprig."""
    from sprigcast.app.build_stage import ROLE_OPENS

    col, w = _window(qapp, tmp_path, monkeypatch, "SweepGear1")
    try:
        w.show()
        show, row = _sprig_in_bloom(w, col, 1)
        assert not w.source_list.item(row).data(ROLE_OPENS)  # a gear, not the open-sprig tile
        opened = []
        monkeypatch.setattr(w, "_edit_source_settings", lambda config=None: opened.append(config))
        w._row_action(row, "settings")
        assert opened and opened[0] is not None and opened[0].id == "leaf0"
        assert w.in_place is None  # the sprig didn't open
    finally:
        w.close()


def test_several_leaf_sprig_row_tool_opens_the_sprig(qapp, tmp_path, monkeypatch):
    from sprigcast.app.build_stage import ROLE_OPENS

    col, w = _window(qapp, tmp_path, monkeypatch, "SweepGear2")
    try:
        w.show()
        show, row = _sprig_in_bloom(w, col, 2)
        assert w.source_list.item(row).data(ROLE_OPENS)  # its tool is the green sprig tile
        w._row_action(row, "settings")
        assert w.in_place is not None
        # (user 12-26: no path bar) the way back is the bloom in Blooms, or leaving the sprig
        w._exit_in_place()
        assert w.in_place is None and w._scene() is show
    finally:
        w.close()


def test_leaves_rows_keep_the_scroll_bar_room(qapp):
    """(sweep 2) a row's tools sit in the same place whether the list scrolls or not."""
    from sprigcast.app.build_stage import InsideList

    short = InsideList()
    short.resize(300, 400)
    short.show()
    short.addItem("one")
    qapp.processEvents()
    long = InsideList()
    long.resize(300, 400)
    long.show()
    for i in range(40):
        long.addItem(f"row {i}")
    qapp.processEvents()
    assert long.verticalScrollBar().isVisible()
    assert short.viewport().width() == long.viewport().width()
    short.close()
    long.close()


def test_back_from_a_sprig_lands_on_the_shown_canvas(qapp, tmp_path, monkeypatch):
    """(Dew, 0.6 test build 4) a sprig open, the tabs switched to the other shape: Back goes to that shape's bloom
    (the one linked to the bloom you came from), never the other canvas's."""
    col, w = _window(qapp, tmp_path, monkeypatch, "SweepBackCanvas")
    try:
        w.show()
        ids = [c.id for c in col.canvases]
        if len(ids) < 2:
            pytest.skip("one canvas in the starter garden")
        show = col.active_scene(ids[0])
        w.selected_scene_id = show.id
        w.last_bloom_id = show.id
        w._add_part()
        w.canvas_tabs.setCurrentIndex(1)  # Vertical, the sprig still open
        w._close_part()
        back = w._scene()
        assert back is not None and back.kind == "show" and back.canvas == ids[1]
        twins = [s.id for s in col.linked_with(show.id) if s.canvas == ids[1]]
        if twins:
            assert back.id == twins[0]
    finally:
        w.close()


def test_source_settings_on_a_plugin_sprig_opens_its_leaf(qapp, tmp_path, monkeypatch):
    """(Dew, 0.6 test build 4) Source Settings on a one-leaf sprig in a bloom: the leaf's settings, not the sprig."""
    from sprigcast.app import main_window as mw

    col, w = _window(qapp, tmp_path, monkeypatch, "SweepSourceSettings")
    try:
        w.show()
        show, row = _sprig_in_bloom(w, col, 1)
        opened = []
        monkeypatch.setattr(mw, "modal", lambda dialog, *a, **k: opened.append(dialog) or False)
        monkeypatch.setattr(w, "_open_part_item", lambda: opened.append("sprig"))
        w._edit_source_settings()
        assert opened and "sprig" not in opened and w.in_place is None
    finally:
        w.close()


def test_add_to_a_bloom_moves_the_sound_panels_plays_in(qapp, tmp_path, monkeypatch):
    """(Dew, 0.6 test build 14) Add "<sprig>" To > another bloom jumps the editor there: the Sound panel's
    "Plays in <bloom>" (and ← Back) follow it, not the bloom picked before."""
    col, w = _window(qapp, tmp_path, monkeypatch, "SweepPlaysIn")
    try:
        w.show()
        first = col.active_scene(col.canvases[0].id)
        w.selected_scene_id = first.id
        w.last_bloom_id = first.id
        w._add_part()
        part = w._scene()
        other = next((s for s in col.scenes if s.kind == "show" and s.id != first.id
                      and s.canvas == first.canvas), None)
        if other is None:
            pytest.skip("one bloom in the starter garden")
        w._add_part_source(part.id, other.id)
        assert w.last_bloom_id == other.id
        assert other.name in w.sound_strips.where.text()
    finally:
        w.close()


def test_plays_in_follows_the_canvas_tabs_with_a_sprig_open(qapp, tmp_path, monkeypatch):
    """(Dew, 0.6 test build 15) a sprig open, Horizontal -> Vertical: the Sound panel's "Plays in" names the
    vertical bloom Back goes to, not the horizontal one you came from."""
    col, w = _window(qapp, tmp_path, monkeypatch, "SweepPlaysInCanvas")
    try:
        w.show()
        ids = [c.id for c in col.canvases]
        if len(ids) < 2:
            pytest.skip("one canvas in the starter garden")
        for scene in col.scenes:  # blooms with no shape on the other canvas linked to them
            scene.linked_to = None
        show = col.active_scene(ids[0])
        w.selected_scene_id = show.id
        w.last_bloom_id = show.id
        w._add_part()
        w.canvas_tabs.setCurrentIndex(1)
        said = w.sound_strips.where.text()
        w._close_part()
        back = w._scene()
        assert back is not None and back.canvas == ids[1]
        assert back.name in said  # "Plays in" named the bloom Back lands on
    finally:
        w.close()


def test_one_canvas_on_leaves_no_empty_shape_pill(qapp, tmp_path, monkeypatch):
    """(user 2026-12-16 "what is this for") with Vertical off the shape tabs hid but their pill stayed: an empty
    sliver over Build's canvas. The pill goes with the tabs and comes back with them."""
    col, w = _window(qapp, tmp_path, monkeypatch, "SweepShapePill")
    try:
        w.show()
        w._set_mode("build")
        if len(col.canvases) < 2:
            pytest.skip("one canvas in the starter garden")
        pill = w.canvas_tabs.parentWidget()
        col.canvases[1].enabled = False
        w._sync_canvas_choice()
        qapp.processEvents()
        assert not pill.isVisible()
        col.canvases[1].enabled = True
        w._sync_canvas_choice()
        qapp.processEvents()
        assert pill.isVisible() and w.canvas_tabs.isVisible()
    finally:
        w.close()


def _plugin_sprig(w, col, monkeypatch, nested):
    """Video Requests' own sprig in the bloom: its player beside its card; nested: inside a sprig holding just it."""
    from sprigcast.app import main_window
    from sprigcast.core.scene import PART_KIND, Scene

    monkeypatch.setattr(main_window, "_from_plugin", lambda c: c.id == "vr-1")
    col.sources += [SourceConfig(id="player-1", kind="browser", name="Video Requests player", settings={"url": ""}),
                    SourceConfig(id="vr-1", kind="color", name="Video Requests", settings={"player": "player-1"}),
                    SourceConfig(id="ps-1", kind=PART_KIND, name="Video Requests", settings={"scene": "vr-part"}),
                    SourceConfig(id="ps-2", kind=PART_KIND, name="Video Requests", settings={"scene": "vr-outer"})]
    col.scenes += [Scene(id="vr-part", name="Video Requests", canvas="horizontal", kind="part",
                         items=[SceneItem(source="player-1"), SceneItem(source="vr-1", visible=False)]),
                   Scene(id="vr-outer", name="Video Requests", canvas="horizontal", kind="part",
                         items=[SceneItem(source="ps-1")])]
    show = col.active_scene("horizontal")
    show.items.append(SceneItem(source="ps-2" if nested else "ps-1"))
    w.selected_scene_id = show.id
    w._refresh_sources()
    return next(r for r in range(w.source_list.count())
                if (w.source_list.setCurrentRow(r) or True) and w._item() is show.items[-1])


@pytest.mark.parametrize("nested", [False, True])
def test_a_plugin_beside_its_own_player_opens_its_settings(qapp, tmp_path, monkeypatch, nested):
    """(user 2026-12-31, build 17) "when i press settings for video request nothing pops up": the sprig opened in place,
    with no pop-up and no log line, as the plugin sits beside its player; in the user's garden, one sprig deeper too."""
    from sprigcast.app.build_stage import ROLE_OPENS

    col, w = _window(qapp, tmp_path, monkeypatch, "SweepGear3")
    try:
        w.show()
        row = _plugin_sprig(w, col, monkeypatch, nested)
        assert not w.source_list.item(row).data(ROLE_OPENS)
        owned = []
        monkeypatch.setattr(w, "_settings_owner", lambda c: owned.append(c.id) or col.source("sound"))
        col.sources.append(SourceConfig(id="sound", kind="app_audio", name="x", settings={}))
        monkeypatch.setattr(w, "_pick_app_sound_apps", lambda source_id: None)  # (stops before a real pop-up)
        w._edit_source_settings()  # Settings… in its right-click menu, and Ctrl+Enter
        w._row_action(row, "settings")  # its row's gear
        assert owned == ["vr-1", "vr-1"] and w.in_place is None
    finally:
        w.close()


def test_a_group_with_something_else_in_it_still_opens_in_place_and_the_log_says_so(qapp, tmp_path, monkeypatch, caplog):
    col, w = _window(qapp, tmp_path, monkeypatch, "SweepGear4")
    try:
        w.show()
        _plugin_sprig(w, col, monkeypatch, False)
        col.sources.append(SourceConfig(id="logo", kind="color", name="Logo", settings={}))
        col.scene("vr-part").items.append(SceneItem(source="logo"))
        with caplog.at_level("INFO", logger="sprigcast.app.main_window"):
            w._edit_source_settings()
        assert w.in_place is not None
        assert "settings: ps-1 is a group of things, so it opens in place, with no pop-up" in caplog.text
        w._exit_in_place()
    finally:
        w.close()
