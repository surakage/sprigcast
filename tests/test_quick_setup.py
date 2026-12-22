"""(user 2026-12-16 "get live faster ... build up their blooms with less hassle") fewer repeated steps: New Bloom
on every canvas at once, one sprig into many blooms, the edit-once line and its copy just for this bloom."""
from sprigcast.core.scene import Canvas, PART_KIND, Scene, SceneCollection, SceneItem, SourceConfig

H, V = "horizontal", "vertical"


def _window(tmp_path, monkeypatch, col):
    import keyring
    from PySide6.QtCore import QCoreApplication, QSettings
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    monkeypatch.setattr(keyring, "get_password", lambda *a: None)
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName("QuickSetupTest")
    QSettings().clear()
    from sprigcast.app.main_window import MainWindow

    return MainWindow(col, tmp_path / "s.json")


def _col():
    return SceneCollection(canvases=[Canvas(id=H, width=1920, height=1080), Canvas(id=V, width=1080, height=1920)],
                           scenes=[Scene(id="b", name="Main", canvas=H),
                                   Scene(id="bv", name="Main (Vertical)", canvas=V, linked_to="b"),
                                   Scene(id="c", name="BRB", canvas=H),
                                   Scene(id="fr", name="Frame", canvas=H, kind="part")],
                           active_scenes={H: "b", V: "bv"})


def test_new_bloom_is_made_on_every_canvas_linked(tmp_path, monkeypatch):
    from sprigcast.app import new_bloom

    col = _col()
    w = _window(tmp_path, monkeypatch, col)
    try:
        monkeypatch.setattr(new_bloom, "ask", lambda window: new_bloom.Choice("Starting Soon", [H, V]))
        w.build_canvas = V
        w._add_scene()
        made = [s for s in col.scenes if s.kind == "show" and s.name.startswith("Starting Soon")]
        assert sorted((s.canvas, s.name) for s in made) == [(H, "Starting Soon"), (V, "Starting Soon (Vertical)")]
        main = next(s for s in made if s.canvas == H)
        assert next(s for s in made if s.canvas == V).linked_to == main.id
        assert w._scene().canvas == V  # you're on the vertical tab: that one's picked
        w._add_scene()  # the same name again: both get "2"
        again = sorted(s.name for s in col.scenes if s.kind == "show" and s.name.startswith("Starting Soon 2"))
        assert again == ["Starting Soon 2", "Starting Soon 2 (Vertical)"]
    finally:
        w.close()


def test_one_sprig_into_many_blooms_and_the_edit_once_line(tmp_path, monkeypatch):
    col = _col()
    w = _window(tmp_path, monkeypatch, col)
    try:
        w._add_part_to_blooms("fr", ["b", "c", "b"])
        users = {s.id for s in col.part_uses("fr")}
        assert users == {"b", "bv", "c"}  # its twin too, and never twice
        assert sum(1 for i in col.scene("b").items if col.part_of(col.source(i.source)).id == "fr") == 1
        w.last_bloom_id = "b"
        assert [s.id for s in w.sprig_shared_with(col.scene("fr"))] == ["c"]  # the twin isn't "another bloom"
        w.selected_scene_id = "fr"
        w.copy_sprig_just_here()
        copy = w._scene()
        assert copy.id != "fr" and copy.name == "Frame (Main)"
        assert {s.id for s in col.part_uses(copy.id)} == {"b", "bv"}
        assert {s.id for s in col.part_uses("fr")} == {"c"}
        assert w.sprig_shared_with(copy) == []
    finally:
        w.close()


def test_leaf_groups_search_and_swap_choices():
    from sprigcast.app import leaf_groups

    col = SceneCollection(canvases=[Canvas(id=H, width=1920, height=1080)], scenes=[Scene(id="b", name="Main", canvas=H)])
    col.sources += [SourceConfig(id="c1", kind="camera", name="Face Cam"),
                    SourceConfig(id="c2", kind="camera", name="Desk Cam"),
                    SourceConfig(id="p1", kind="android_screen", name="Phone"),
                    SourceConfig(id="g1", kind="game_capture", name="Game"),
                    SourceConfig(id="m1", kind="audio_input", name="Mic")]
    face = col.source("c1")
    assert leaf_groups.matches(face, "face") and leaf_groups.matches(face, "CAM face")
    assert leaf_groups.matches(face, "", "cameras") and not leaf_groups.matches(face, "", "screens")
    assert leaf_groups.matches(face, "cameras") and not leaf_groups.matches(face, "game")
    assert leaf_groups.group_of("someones_plugin") == "plugins"
    assert [c.id for c in leaf_groups.swap_choices(col, "c1")] == ["c2", "p1"]  # A to Z: Desk Cam, Phone
    assert leaf_groups.swap_choices(col, "m1") == []  # sounds aren't swapped
    assert leaf_groups.swap_choices(col, "nope") == []


def test_swap_leaf_keeps_its_place_and_shown_width(tmp_path, monkeypatch):
    col = _col()
    col.sources += [SourceConfig(id="c1", kind="camera", name="Face Cam"),
                    SourceConfig(id="c2", kind="camera", name="Desk Cam")]
    col.scene("b").items.append(SceneItem(source="c1", x=100, y=50, scale=0.5, crop=(0, 0, 320, 0)))
    w = _window(tmp_path, monkeypatch, col)
    try:
        w.source_sizes["c1"], w.source_sizes["c2"] = (1920, 1080), (1280, 720)
        w.selected_scene_id = "b"
        monkeypatch.setattr(w, "_item", lambda: col.scene("b").items[-1])
        w._swap_leaf("c2")
        item = col.scene("b").items[-1]
        assert item.source == "c2" and (item.x, item.y) == (100, 50)
        assert item.crop == (0, 0, 0, 0)
        assert abs(1280 * item.scale - (1920 - 320) * 0.5) < 1e-6  # the same width on screen
        assert col.source("c1") is not None  # the old leaf stays in the garden
    finally:
        w.close()


def test_quick_layout_from_the_window_and_undo(tmp_path, monkeypatch):
    col = _col()
    col.sources += [SourceConfig(id="c1", kind="camera", name="Face Cam"),
                    SourceConfig(id="g1", kind="game_capture", name="Game")]
    col.scene("b").items += [SceneItem(source="c1"), SceneItem(source="g1")]
    w = _window(tmp_path, monkeypatch, col)
    try:
        w.source_sizes["c1"], w.source_sizes["g1"] = (1280, 720), (1920, 1080)
        w.selected_scene_id = "b"
        menu = w._source_menu(False)
        quick = next(a.menu() for a in menu.actions() if a.menu() and a.text().replace("&", "") == "Quick Layout")
        assert [a.text().replace("&", "") for a in quick.actions()] == ["Cam in the Corner", "Game and Cam",
                                                                        "Just Chatting"]
        w._quick_layout("cam_corner")
        items = col.scene("b").items
        assert [i.source for i in items] == ["g1", "c1"] and items[0].scale == 1.0
        w.undo()
        assert [i.source for i in col.scene("b").items] == ["c1", "g1"]
    finally:
        w.close()


def test_a_blooms_own_sprig_and_one_rename(tmp_path, monkeypatch):
    col = _col()
    w = _window(tmp_path, monkeypatch, col)
    try:
        main = col.new_bloom("Gaming", [H, V])
        twin = col.linked_with(main.id)[1]
        twin.name = "Gaming (Vertical)"
        own = col.own_sprig_of(main)
        assert own is not None and own.name == "Gaming" and col.own_sprig_of(twin) is own
        assert col.own_sprigs()[own.id] == main.id
        w._add_part_to_blooms("fr", [main.id])  # a shared sprig isn't the bloom's own
        assert "fr" not in col.own_sprigs()
        w._name_scene(main, "Games")
        assert (main.name, twin.name, own.name) == ("Games", "Games (Vertical)", "Games")
        assert col.own_sprig_of(main) is own  # still its own after the rename
        w._add_part_to_blooms(own.id, ["c"])  # now BRB shows it too: shared, so no longer its own
        assert col.own_sprig_of(main) is None
        w._name_scene(main, "Gaming")
        assert own.name == "Games"  # a shared sprig keeps its name
    finally:
        w.close()


def test_add_to_blooms_lists_each_bloom_once_with_the_ones_holding_it_greyed(tmp_path, monkeypatch):
    """(mockup 289/3b) one tick per bloom (twins left out), already-in ones ticked and greyed, one Add."""
    from sprigcast.app import blooms_pick

    col = _col()
    w = _window(tmp_path, monkeypatch, col)
    try:
        w._add_part_to_blooms("fr", ["b"])
        rows = blooms_pick.families(col, col.scene("fr"))
        assert rows == [("b", "Main", True), ("c", "BRB", False)]
        dialog = blooms_pick.BloomsPickDialog("Frame", rows, w)
        assert not dialog.ok.isEnabled() and dialog.picked() == []
        dialog.boxes[0][1].setChecked(True)
        assert dialog.picked() == ["c"] and dialog.ok.text() == "Add to 1 Bloom" and dialog.ok.isEnabled()
        monkeypatch.setattr("sprigcast.app.main_window.modal", lambda d: (d.boxes[0][1].setChecked(True), True)[1])
        w._pick_blooms_for("fr")
        assert {s.id for s in col.part_uses("fr")} == {"b", "bv", "c"}
    finally:
        w.close()


def test_bloom_add_menu_has_plugin_in_one_step(tmp_path, monkeypatch):
    """(mockup 289/3) + Add in a bloom → Plugin: its own sprig, put in this bloom and its twin at once."""
    from sprigcast.app import main_window
    from sprigcast import plugin_store
    from sprigcast.app.menu_look import NOTE

    plugin_store.install(tmp_path / "plugins", next(p for p in plugin_store.catalog() if p.id == "slide_show"))
    col = _col()
    w = _window(tmp_path, monkeypatch, col)
    try:
        w.selected_scene_id = "b"
        w._fill_add_source_menu()
        plugin = next(a for a in w.add_source_menu.actions() if a.menu() and a.text().replace("&", "") == "Plugin Sprig")
        assert plugin.property(NOTE) == "Adds Its Own Sprig"
        plugin.menu().aboutToShow.emit()
        assert any(a.text() == "Slide Show" for a in plugin.menu().actions())

        class Accept:
            def __init__(self, _title, values, *_a, **_k):
                self._values = dict(values)

            def values(self):
                return self._values

        monkeypatch.setattr(main_window, "SettingsDialog", Accept)
        monkeypatch.setattr(main_window, "modal", lambda _d: True)
        w._add_plugin_to_bloom("slideshow", "Slide Show", "b")
        made = next(p for p in col.parts() if p.id != "fr")
        assert {s.id for s in col.part_uses(made.id)} >= {"b"}
        assert w._scene().id == "b"
    finally:
        w.close()
        plugin_store.remove(tmp_path / "plugins", "slide_show")


def test_quick_layout_pills_show_only_with_something_to_lay_out(tmp_path, monkeypatch):
    col = _col()
    col.sources += [SourceConfig(id="c1", kind="camera", name="Face Cam")]
    w = _window(tmp_path, monkeypatch, col)
    try:
        w.selected_scene_id = "fr"
        w._refresh_quick_layouts(col.scene("fr"))
        assert w.quick_layouts.isHidden()
        col.scene("fr").items.append(SceneItem(source="c1"))
        w.source_sizes["c1"] = (1280, 720)
        w._refresh_quick_layouts(col.scene("fr"))
        assert not w.quick_layouts.isHidden()
        assert [p.text() for p in w.quick_layouts.pills] == ["Cam in the Corner", "Game and Cam", "Just Chatting"]
        picked = []
        monkeypatch.setattr(w, "_quick_layout", picked.append)
        w.quick_layouts.picked.disconnect()
        w.quick_layouts.picked.connect(w._quick_layout)
        w.quick_layouts.pills[2].click()
        assert picked == ["just_chatting"]
        w.quick_layouts.set_short(True)
        assert w.quick_layouts.folded.isVisibleTo(w.quick_layouts) and w.quick_layouts.pills[0].isHidden()
    finally:
        w.close()
