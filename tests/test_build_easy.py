"""Build made easier: shape tabs, Sound in the library, foldable inspector, smart + Add, undo,
plain problems and the starter kit."""

import os

import pytest

from sprigcast.core.scene import Canvas, Scene, SceneCollection, SceneItem, SourceConfig


def _collection():
    return SceneCollection(
        canvases=[Canvas(id="horizontal", width=1920, height=1080), Canvas(id="vertical", width=1080, height=1920)],
        sources=[SourceConfig(id="mic", kind="audio_input", name="Mic", settings={"device": "default"}),
                 SourceConfig(id="bg", kind="color", name="Moss", settings={"color": "#00ff00"})],
        scenes=[Scene(id="h1", name="Main", canvas="horizontal", items=[SceneItem(source="bg")]),
                Scene(id="v1", name="Main (vertical)", canvas="vertical", linked_to="h1")],
        active_scenes={"horizontal": "h1", "vertical": "v1"},
    )


def _window(tmp_path, monkeypatch, name):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6.QtWidgets")
    import keyring
    from PySide6.QtCore import QCoreApplication, QSettings
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    monkeypatch.setattr(keyring, "get_password", lambda svc, ref: None)
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName(name)
    QSettings().clear()
    from sprigcast.app.main_window import MainWindow

    col = _collection()
    return col, MainWindow(col, tmp_path / "scenes.json")


def test_plain_problems_say_what_to_do():
    from sprigcast.app.names import plain_problem

    assert plain_problem("ok", "camera") is None and plain_problem("paused (not on screen)", "camera") is None
    text, fix = plain_problem("camera busy", "camera")
    assert "Another app is using this camera" in text and fix == "retry"
    assert plain_problem("window not found", "window_capture")[1] == "pick"
    assert plain_problem("device disconnected", "audio_input")[0].startswith("The mic was unplugged")
    assert plain_problem("waiting for first frame", "camera")[1] == ""


def test_starter_kit_makes_blooms_once_per_sound(tmp_path):
    from sprigcast.app.starter import StarterChoice, build_starter, is_fresh

    col = SceneCollection(
        canvases=[Canvas(id="horizontal", width=1920, height=1080), Canvas(id="vertical", width=1080, height=1920)],
        sources=[SourceConfig(id="mic", kind="audio_input", name="Mic", settings={"device": "default"}),
                 SourceConfig(id="bg-moss", kind="color", name="Moss", settings={})],
        scenes=[Scene(id="starting", name="Starting soon", canvas="horizontal", items=[SceneItem(source="bg-moss")]),
                Scene(id="starting-v", name="Starting soon (vertical)", canvas="vertical")],
        active_scenes={"horizontal": "starting", "vertical": "starting-v"},
    )
    assert is_fresh(col)
    made = build_starter(col, StarterChoice(
        camera={"name": "Cam", "path": "p", "width": 1280, "height": 720, "fps": 30, "mirror": False},
        monitor=(1, 2560, 1440), mic="default"))
    shows = [col.scene(sid) for sid in made]
    assert [s.name for s in shows if s.canvas == "horizontal"] == [
        "Starting soon", "Just Chatting", "Gaming", "Be right back", "Ending"]
    assert len([s for s in shows if s.canvas == "vertical"]) == 5
    assert all(s.linked_to for s in shows if s.canvas == "vertical")
    assert "starting" not in {s.id for s in col.scenes} and "bg-moss" not in {c.id for c in col.sources}
    assert [p.name for p in col.parts()] == ["Webcam", "Starting soon", "Just Chatting", "Gaming", "Be right back",
                                             "Ending"]  # blooms hold sprigs only: one each, named after it
    assert all(len(s.items) == 1 and col.bloom_sprig(s) is not None for s in shows)
    assert all(col.bloom_sprig(s) is col.bloom_sprig(col.scene(s.linked_to)) for s in shows if s.linked_to)
    chatting = {s.canvas: col.shape_for(col.bloom_sprig(s), s.canvas) for s in shows
                if s.name.startswith("Just Chatting")}
    cam = next(c for c in col.sources if c.kind == "camera")
    full = next(i for i in chatting["horizontal"].items if i.source == cam.id)
    assert full.drawn_size((1280, 720)) == (1920, 1080)  # the camera fills the canvas: no empty strips
    tall = next(i for i in chatting["vertical"].items if i.source == cam.id)
    w, h = tall.drawn_size((1280, 720))
    assert 1080 <= w < 1086 and 1920 <= h < 1926  # cropped to the tall shape, not squashed
    assert [c.kind for c in col.sources].count("audio_input") == 1  # the mic was already there
    assert [c.kind for c in col.sources].count("audio_output") == 1
    folders = col.folders_for("horizontal")
    assert [f.name for f in folders] == ["Main Scenes"] and folders[0].live
    assert col.active_scenes["horizontal"] == made[0]
    again = SceneCollection.from_json(col.model_dump_json())  # what it made is valid
    assert len(again.scenes) == len(col.scenes)
    assert not is_fresh(col)



def test_starter_desktop_sound_picks_speakers_or_none():
    from sprigcast.app.starter import StarterChoice, build_starter

    def fresh():
        return SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080)], sources=[], scenes=[])

    col = fresh()
    build_starter(col, StarterChoice(mic=None, desktop="Headphones (Arctis 7)", blooms=["Ending"]))
    outs = [c for c in col.sources if c.kind == "audio_output"]
    assert [c.settings["device"] for c in outs] == ["Headphones (Arctis 7)"]
    col = fresh()
    build_starter(col, StarterChoice(mic=None, desktop=None, blooms=["Ending"]))
    assert not [c for c in col.sources if c.kind == "audio_output"]
    col = fresh()
    build_starter(col, StarterChoice(mic=None, desktop=True, blooms=["Ending"]))  # older callers
    assert [c.settings["device"] for c in col.sources if c.kind == "audio_output"] == ["default"]

def test_build_tabs_sound_sections_add_undo(tmp_path, monkeypatch):
    from PySide6.QtCore import QSettings

    from sprigcast.app import main_window as mw
    from sprigcast.app.library import ROLE_ID, ROLE_ROW, SOUND_ROOT, ROLE_FOLDER

    col, w = _window(tmp_path, monkeypatch, "BuildEasyTest")
    try:
        w.show()
        # One shape at a time: the other shape's canvas isn't on screen.
        assert w.canvas_tabs.isVisible()
        assert w.canvas_columns["horizontal"].isVisible() and not w.canvas_columns["vertical"].isVisible()
        w.canvas_tabs.setCurrentIndex(1)
        assert w.canvas_columns["vertical"].isVisible() and not w.canvas_columns["horizontal"].isVisible()
        # Sound is listed once, as strips under the canvas, on both tabs (the left rail is blooms and sprigs).
        assert list(w.sound_strips.strips) == ["mic"]
        assert w.scene_tree.topLevelItemCount() == 2
        w.canvas_tabs.setCurrentIndex(0)
        assert list(w.sound_strips.strips) == ["mic"]
        # Adding the same mic again doesn't double it; it picks its strip instead. Its settings are a pop-up
        # now (mockup 41): the inspector keeps the leaf.
        w._add_audio("audio_input", "default")
        assert [c.kind for c in col.sources].count("audio_input") == 1
        assert w.selected_sound_id == "mic" and w.build_stage.right_stack.currentIndex() == 0
        w._close_build_sound()
        assert w.selected_sound_id is None
        # (Petal inspector2, user 12-27) the leaf's own card, then Place and Crop: cards on the well, no tabs
        assert [c.title.text() for c in (w.place_card, w.crop_card)] == ["Place", "Crop"]
        assert w.prop_fit.parentWidget() is not None and w.prop_uncrop.parentWidget() is not None
        # + Add lists real devices (here: none found, so it says so).
        monkeypatch.setattr(mw, "list_cameras", lambda: [])
        w._fill_add_source_menu()
        titles = [a.text() for a in w.add_source_menu.actions() if not a.isSeparator()]
        # a bloom takes sprigs only; Plugin (its own sprig) and Co-Stream Bloom follow New Sprig. Guest Link is in
        # Tools only (user 2026-12-16)
        assert titles[-3:] == ["New Sprig…", "Plugin Sprig", "Co-Stream Bloom…"]
        assert "Video Capture" not in titles
        # Undo and redo the whole collection.
        w._copy_bloom("h1")
        assert len(col.scenes_for("horizontal")) == 2
        w.undo()
        assert [s.id for s in col.scenes_for("horizontal")] == ["h1"]
        w.redo()
        assert len(col.scenes_for("horizontal")) == 2
        w.undo()
        w.undo()  # the mute is undone too
        assert not col.source("mic").settings.get("muted")
    finally:
        w.close()
        QSettings().clear()


def test_tabs_hide_with_one_shape_and_hints_fade(tmp_path, monkeypatch):
    from PySide6.QtCore import QSettings

    col, w = _window(tmp_path, monkeypatch, "BuildEasyOneShape")
    try:
        w.show()
        w.show_canvases("horizontal")
        assert not w.canvas_tabs.isVisible()
        assert not hasattr(w, "inside_tools")  # no button row: each row has its own icons
        w.source_list.setCurrentRow(0)
        assert not w.learned
        from sprigcast.app.build_stage import ROLE_LOCKED, ROLE_TAG

        scene = w._scene()
        top = scene.items[-1]
        assert not top.locked and not w.source_list.item(0).data(ROLE_LOCKED)
        assert w.source_list.item(0).data(ROLE_TAG) in ("", None)  # no "colour"/"sprig" type tags
        w.source_list.action_clicked.emit(0, "lock")  # the lock at the end of the top row
        assert w._scene().items[-1].locked and w.source_list.item(0).data(ROLE_LOCKED)
        w.source_list.action_clicked.emit(0, "lock")
        assert not w._scene().items[-1].locked
        count = len(w._scene().items)
        from PySide6.QtWidgets import QMessageBox

        from sprigcast.app import card, message

        monkeypatch.setattr(message, "question", lambda *a, **k: QMessageBox.StandardButton.Yes)
        monkeypatch.setattr(card, "ask_choice", lambda *a, **k: 0)
        w.source_list.action_clicked.emit(0, "remove")  # the bin asks, as Delete does
        assert len(w._scene().items) == count - 1
    finally:
        w.close()
    QSettings().setValue("build/sessions", 9)
    from sprigcast.app.main_window import MainWindow

    w = MainWindow(_collection(), tmp_path / "scenes2.json")
    try:
        w.show()
        assert w.learned and not w.prop_empty.isVisible()
    finally:
        w.close()
        QSettings().clear()


def test_cover_fills_a_canvas_by_cropping_evenly():
    from sprigcast.core.edit import cover

    crop, scale = cover((1200, 720), (1920, 1080))  # a 5:3 camera on a 16:9 canvas
    item = SceneItem(source="cam", crop=crop, scale=scale)
    w, h = item.drawn_size((1200, 720))
    assert 1920 <= w < 1926 and 1080 <= h < 1086 and crop[0] == 0 and crop[1] == crop[3] > 0


def test_the_canvas_tabs_and_an_open_sprig_show_the_same_canvas(tmp_path, monkeypatch):
    """With a sprig open, Vertical kept showing the sprig's horizontal layout (user 2026-11-28)."""
    from PySide6.QtWidgets import QApplication

    col, w = _window(tmp_path, monkeypatch, "BuildSprigTabsTest")
    try:
        col.scenes.append(Scene(id="p1", name="Starting", canvas="horizontal", kind="part",
                                items=[SceneItem(source="bg")]))
        col.scenes.append(Scene(id="p2", name="Both", canvas="horizontal", kind="part"))
        col.scenes.append(Scene(id="p2-v", name="Both", canvas="vertical", kind="part", shape_of="p2"))
        w.show()
        w._refresh_scenes()

        def open_sprig(scene_id):
            w.selected_scene_id = scene_id
            w._refresh_scenes()
            w._show_part_editor()

        # A sprig with one layout: Vertical leaves it for the vertical canvas's bloom.
        open_sprig("p1")
        assert w.center.currentIndex() == 1
        w.canvas_tabs.setCurrentIndex(1)
        assert w.build_canvas == "vertical" and w.selected_scene_id == "v1" and w.center.currentIndex() == 0
        assert w.canvas_columns["vertical"].isVisible() and not w.canvas_columns["horizontal"].isVisible()
        # A sprig with a layout for each canvas: the tabs go between its layouts.
        w.canvas_tabs.setCurrentIndex(0)
        open_sprig("p2")
        w.canvas_tabs.setCurrentIndex(1)
        assert w.selected_scene_id == "p2-v" and w.center.currentIndex() == 1
        assert w.part_preview.aspect == (1080, 1920)
        w.canvas_tabs.setCurrentIndex(0)
        assert w.selected_scene_id == "p2" and w.part_preview.aspect == (1920, 1080)
        # Opened from the Vertical tab, a sprig with only a horizontal layout takes the tabs to Horizontal.
        w.canvas_tabs.setCurrentIndex(1)
        w._tabs_follow("horizontal", "p2-v")
        assert w.build_canvas == "vertical"  # nothing to follow: that layout is the vertical one, still open
        open_sprig("p1")
        w._tabs_follow("horizontal", "p1")
        QApplication.processEvents()
        assert w.build_canvas == "horizontal" and w.canvas_tabs.currentIndex() == 0
        assert w.selected_scene_id == "p1" and w.center.currentIndex() == 1
    finally:
        w.close()


def test_opening_a_sprig_of_the_other_shape_keeps_the_sprigs_list(tmp_path, monkeypatch):
    """(user's recording, 2026-12-05) clicking a vertical sprig moved the canvas to Vertical and the list was made
    again by that canvas, so a sprig only Horizontal has vanished, and came back on the next click."""
    from PySide6.QtWidgets import QApplication

    from sprigcast.app.library import ROLE_ID, ROLE_ROW

    col, w = _window(tmp_path, monkeypatch, "BuildSprigListKeeps")
    try:
        col.scenes.append(Scene(id="lone", name="Break Guard", canvas="horizontal", kind="part"))
        col.scenes.append(Scene(id="tall", name="Alerts (Vertical)", canvas="vertical", kind="part"))
        # (user 2026-12-05 "vertical sprigs should only show on the vertical list", "likewise horizontal") even
        # placed in a horizontal bloom, a vertical sprig stays off the Horizontal list
        col.sources.append(SourceConfig(id="tall-in-h", kind="scene", name="Alerts (Vertical)",
                                        settings={"scene": "tall"}))
        col.scene("h1").items.append(SceneItem(source="tall-in-h"))
        w.canvas_tabs.setCurrentIndex(0)
        w.show()

        def listed():
            out, stack = set(), [w.scene_tree.invisibleRootItem()]
            while stack:
                item = stack.pop()
                if item.data(0, ROLE_ROW) == "sprig":
                    out.add(item.data(0, ROLE_ID))
                stack.extend(item.child(i) for i in range(item.childCount()))
            return out

        w._refresh_scenes()
        assert "lone" in listed() and "tall" not in listed()
        w.selected_scene_id = "tall"
        w._refresh_scenes()
        w._show_part_editor()
        w._tabs_follow("vertical", "tall")
        QApplication.processEvents()
        assert w.build_canvas == "vertical" and "lone" in listed()
        w.canvas_tabs.setCurrentIndex(1)  # the tabs themselves still change what the list shows
        w.canvas_tabs.setCurrentIndex(0)
        assert w.sprig_canvas == "horizontal" and "lone" in listed() and "tall" not in listed()
        w.canvas_tabs.setCurrentIndex(1)
        assert "tall" in listed() and "lone" not in listed()
    finally:
        w.close()


def test_also_in_vertical_puts_the_leaf_in_the_linked_bloom_and_takes_it_out(tmp_path, monkeypatch):
    """V1 mockup 10: Also in Vertical beside the leaf's name. The linked vertical bloom gets the same leaf, scaled
    to its shape; Only Here takes it out again."""
    col, w = _window(tmp_path, monkeypatch, "also-in")
    try:
        w._set_mode("build")
        w.selected_scene_id = "h1"
        w._refresh_sources()
        w.source_list.setCurrentRow(0)
        item = w._item()
        item.x, item.y, item.scale = 960.0, 540.0, 1.0
        w._refresh_properties()
        assert not w.prop_also.isHidden() and w.prop_also.text().strip() == "Only This Bloom"
        w._set_also(True)
        copy = next(i for i in col.scene("v1").items if i.source == "bg")
        assert (round(copy.x), round(copy.y), round(copy.scale, 4)) == (540, 960, round(1080 / 1920, 4))
        assert w.prop_also.text().strip() == "Also in Vertical"
        w._set_also(False)
        assert not any(i.source == "bg" for i in col.scene("v1").items) and w.prop_also.text().strip() == "Only This Bloom"
    finally:
        w.close()


def test_also_in_knows_a_sprig_placed_by_its_own_leaf_on_the_linked_bloom(tmp_path, monkeypatch):
    """(Dew, 0.7 build 5) a new Plugin Sprig puts its own sprig leaf on the vertical bloom: the inspector says Also in
    Vertical, and pressing it never adds a second copy of the sprig there."""
    from sprigcast.core.scene import PART_KIND, Scene, SceneItem, SourceConfig

    col, w = _window(tmp_path, monkeypatch, "also-in-sprig")
    try:
        col.scenes.append(Scene(id="sp", name="Critter Faces", canvas="horizontal", kind="part"))
        col.sources += [SourceConfig(id="ps-h", kind=PART_KIND, name="Critter Faces", settings={"scene": "sp"}),
                        SourceConfig(id="ps-v", kind=PART_KIND, name="Critter Faces", settings={"scene": "sp"})]
        col.scene("h1").items.insert(0, SceneItem(source="ps-h"))
        col.scene("v1").items.append(SceneItem(source="ps-v"))
        w._set_mode("build")
        w.selected_scene_id = "h1"
        w._refresh_sources()
        w.source_list.setCurrentRow(w.source_list.count() - 1)  # the list runs top first: the bloom's first item last
        item = w._item()
        assert item.source == "ps-h"
        w._refresh_properties()
        assert w.prop_also.text().strip() == "Also in Vertical"
        before = len(col.scene("v1").items)
        w._set_also(True)
        assert len(col.scene("v1").items) == before
    finally:
        w.close()
