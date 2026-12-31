"""Build's library: blooms and sprigs in folders on the left (app/library.py)."""

import os

import pytest

from sprigcast.core.scene import PART_KIND, Canvas, Scene, SceneCollection, SceneItem, SourceConfig


def _collection():
    return SceneCollection(
        canvases=[Canvas(id="horizontal", width=1920, height=1080), Canvas(id="vertical", width=1080, height=1920)],
        sources=[SourceConfig(id="s-cam", kind=PART_KIND, name="Webcam frame", settings={"scene": "p1"})],
        scenes=[
            Scene(id="h1", name="Starting soon", canvas="horizontal"),
            Scene(id="h2", name="Just Chatting", canvas="horizontal", items=[SceneItem(source="s-cam")]),
            Scene(id="p1", name="Webcam frame", canvas="horizontal", kind="part"),
            Scene(id="p2", name="Alerts", canvas="horizontal", kind="part"),
            Scene(id="p2v", name="Alerts", canvas="vertical", kind="part", shape_of="p2"),
        ],
        active_scenes={"horizontal": "h1"},
    )


def test_sprig_folders_group_parts_apart_from_bloom_folders():
    col = _collection()
    main = col.add_folder("horizontal", "Main Scenes")
    browser = col.add_folder("horizontal", "Browser Scenes", holds="part")
    assert main.live and not browser.live and browser.holds == "part"
    assert col.folders_for("horizontal") == [main] and col.part_folders() == [browser]
    col.scene("p2").folder = browser.id
    assert [(f.name if f else None, [p.id for p in parts]) for f, parts in col.grouped_parts()] == [
        (None, ["p1"]), ("Browser Scenes", ["p2"])]
    # A bloom in a sprig folder, a sprig in a bloom folder, or another shape of a sprig is listed loose.
    data = col.model_dump()
    for scene in data["scenes"]:
        scene["folder"] = {"h1": browser.id, "p1": main.id, "p2v": browser.id}.get(scene["id"], scene["folder"])
    again = SceneCollection.model_validate(data)
    assert again.scene("h1").folder is None and again.scene("p1").folder is None
    assert again.scene("p2v").folder is None and again.scene("p2").folder == browser.id
    again.remove_folder(browser.id)
    assert again.scene("p2").folder is None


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


def test_library_lists_blooms_then_sprigs_and_files_sprigs_by_drag(tmp_path, monkeypatch):
    from PySide6.QtCore import QSettings
    from sprigcast.app import card as popups

    from sprigcast.app.library import PART_ROOT, ROLE_FOLDER, ROLE_ID, ROLE_ON_AIR, ROLE_ROW, ROLE_TAG, ROLE_UNUSED

    col, w = _window(tmp_path, monkeypatch, "LibraryTest")
    try:
        w.show()
        blooms, sprigs = w.scene_tree.topLevelItem(0), w.scene_tree.topLevelItem(1)
        assert blooms.data(0, ROLE_ROW) == sprigs.data(0, ROLE_ROW) == "heading"
        assert sprigs.data(0, ROLE_FOLDER) == PART_ROOT
        assert [blooms.child(i).data(0, ROLE_ID) for i in range(blooms.childCount())][:-1] == ["h1", "h2"]  # foot last
        assert blooms.child(0).data(0, ROLE_ON_AIR) and not blooms.child(1).data(0, ROLE_ON_AIR)
        assert [sprigs.child(i).data(0, ROLE_ID) for i in range(sprigs.childCount())][:-1] == ["p1", "p2"]
        # No "in 1" / "unused" words (user, 2026-11-19): an unused sprig is dimmed, the tooltip says it.
        assert not sprigs.child(0).data(0, ROLE_TAG) and not sprigs.child(1).data(0, ROLE_TAG)
        assert not sprigs.child(0).data(0, ROLE_UNUSED) and sprigs.child(1).data(0, ROLE_UNUSED)
        assert "not in any" in sprigs.child(1).toolTip(0)
        # A sprig folder, made from the Sprigs + menu, then a new sprig lands in it.
        monkeypatch.setattr(popups, "ask_text", lambda *a, **k: ("Browser Scenes", True))
        w._add_folder(holds="part")
        folder = col.part_folders()[0]
        assert w.selected_folder_id == folder.id and not col.folders_for("horizontal")
        sprigs = w.scene_tree.topLevelItem(1)
        holder = next(sprigs.child(i) for i in range(sprigs.childCount())
                      if sprigs.child(i).data(0, ROLE_FOLDER) == folder.id)
        # What a drag does to the rows: Alerts into the folder.
        alerts = next(sprigs.child(i) for i in range(sprigs.childCount()) if sprigs.child(i).data(0, ROLE_ID) == "p2")
        holder.addChild(sprigs.takeChild(sprigs.indexOfChild(alerts)))
        w._scenes_dropped()
        assert col.scene("p2").folder == folder.id and col.scene("p1").folder is None
        # A bloom dragged among the sprigs is put back.
        blooms, sprigs = w.scene_tree.topLevelItem(0), w.scene_tree.topLevelItem(1)
        sprigs.addChild(blooms.takeChild(0))
        w._scenes_dropped()
        assert col.scene("h1").folder is None
        assert w.scene_tree.topLevelItem(0).child(0).data(0, ROLE_ID) == "h1"
        # Search hides what doesn't match and opens folders that hold a match.
        col.folder(folder.id).collapsed = True
        w.library.search.setText("aler")
        blooms, sprigs = w.scene_tree.topLevelItem(0), w.scene_tree.topLevelItem(1)
        assert all(blooms.child(i).isHidden() for i in range(blooms.childCount()))
        holder = next(sprigs.child(i) for i in range(sprigs.childCount())
                      if sprigs.child(i).data(0, ROLE_FOLDER) == folder.id)
        assert not holder.isHidden() and holder.isExpanded() and col.folder(folder.id).collapsed
        w.library.search.clear()
        assert not w.scene_tree.topLevelItem(0).child(0).isHidden()
    finally:
        w.close()
        QSettings().clear()


def test_opening_a_sprig_says_where_it_shows_and_goes_back(tmp_path, monkeypatch):
    from PySide6.QtCore import QSettings

    col, w = _window(tmp_path, monkeypatch, "LibrarySprigTest")
    try:
        w.show()
        w._pick_bloom("h2")
        w.selected_scene_id = "p1"
        w._refresh_scenes()
        w._show_part_editor()
        assert w.center.currentIndex() == 1
        assert w.build_bar.where.text().endswith("Webcam frame")
        assert not w.part_preview.show_title  # the canvas has the card to itself (user, 2026-11-20)
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        w.part_preview.setFocus()
        QTest.keyClick(w.part_preview, Qt.Key.Key_Escape)  # Esc goes back
        assert w.selected_scene_id == "h2" and w.center.currentIndex() == 0
    finally:
        w.close()
        QSettings().clear()


def test_sprig_drops_copies_icons_and_links(tmp_path, monkeypatch):
    from PySide6.QtCore import QMimeData, QSettings
    from sprigcast.app import card as popups

    from sprigcast.app.build_stage import ROLE_KIND, ROLE_TAG
    from sprigcast.app.library import SPRIG_MIME

    col, w = _window(tmp_path, monkeypatch, "LibraryDropTest")
    try:
        w.show()
        w._pick_bloom("h1")
        # The library hands out the sprig's id when one is dragged...
        blooms, sprigs = w.scene_tree.topLevelItem(0), w.scene_tree.topLevelItem(1)
        data = w.scene_tree.mimeData([sprigs.child(1)])
        assert bytes(data.data(SPRIG_MIME)).decode() == "p2"
        assert not w.scene_tree.mimeData([blooms.child(0)]).hasFormat(SPRIG_MIME)
        # ...and dropping it on the canvas puts it in the bloom being edited.
        w.previews["horizontal"].sprig_dropped.emit("horizontal", "p2")
        placed = [col.source(i.source) for i in col.scene("h1").items]
        assert [c.settings.get("scene") for c in placed] == ["p2"]
        assert w.source_list.item(0).data(ROLE_KIND) == "empty"  # p2 holds nothing yet
        assert not w.source_list.item(0).data(ROLE_TAG)  # no type tags: you know what you added
        mime = QMimeData()
        mime.setData(SPRIG_MIME, b"p1")
        assert mime.hasFormat(SPRIG_MIME)
        w._sprig_dropped("", "nope")  # unknown ids are ignored
        assert len(col.scene("h1").items) == 1
        # Picking a sprig in Inside offers to open it and links the other blooms it's in.
        w._pick_bloom("h2")
        w.source_list.setCurrentRow(0)
        # (Petal inspector2, user 12-27) a sprig only this bloom shows says nothing about where else it is
        assert not w.prop_sprig.isVisibleTo(w)
        w.previews["horizontal"].sprig_dropped.emit("horizontal", "p2")
        w._pick_bloom("h1")
        w.source_list.setCurrentRow(0)
        assert 'href="h2"' in w.prop_used_in.text()
        w._jump_to_bloom("h2")
        assert w.selected_scene_id == "h2"
        # Copy a bloom: same things inside, but its sprig placements are its own.
        w._copy_bloom("h2")
        copy = col.scene(w.selected_scene_id)
        assert copy.name == "Just Chatting copy" and copy.id != "h2"
        assert len(copy.items) == len(col.scene("h2").items)
        assert {i.source for i in copy.items}.isdisjoint({i.source for i in col.scene("h2").items})
        assert [s.id for s in col.scenes].index(copy.id) == [s.id for s in col.scenes].index("h2") + 1
        # Make sprig from Inside's selection.
        monkeypatch.setattr(popups, "ask_text", lambda *a, **k: ("Pair", True))
        w.source_list.selectAll()
        w._turn_into_part()
        assert any(p.name == "Pair" for p in col.parts())
    finally:
        w.close()
        QSettings().clear()


def test_old_bloom_pictures_are_cleared_and_none_are_kept(tmp_path, monkeypatch):
    """(user 12-26 "remove the preview, this draws resources that is not needed or used") blooms keep no pictures:
    the ones an earlier version saved are cleared out, and the window holds none."""
    import time

    from PySide6.QtCore import QSettings
    from PySide6.QtGui import QImage
    from PySide6.QtWidgets import QApplication

    (tmp_path / "thumbs").mkdir()
    image = QImage(32, 18, QImage.Format.Format_RGB32)
    image.fill(0x336699)
    image.save(str(tmp_path / "thumbs" / "h2.png"))
    col, w = _window(tmp_path, monkeypatch, "LibraryThumbTest")
    try:
        end = time.monotonic() + 5
        while (tmp_path / "thumbs").exists() and time.monotonic() < end:
            QApplication.processEvents()
            time.sleep(0.005)
        assert not (tmp_path / "thumbs").exists()
        assert not hasattr(w.live_panel, "thumbs") and not hasattr(w, "_grab_thumbs")
    finally:
        w.close()
        QSettings().clear()


def test_a_click_on_a_row_that_just_went_does_nothing(tmp_path, monkeypatch):
    """The list is made again while the garden changes; a click landing on a row as it goes hands over no row
    at all (AttributeError: 'NoneType' object has no attribute 'data', PC 2026-11-19)."""
    _col, w = _window(tmp_path, monkeypatch, "LibraryGoneRow")
    try:
        w.scene_tree._toggle_folder(None, 0)
    finally:
        w.close()


def test_a_press_waits_for_the_release_so_a_drag_never_opens_the_row(tmp_path, monkeypatch):
    """Pressing a sprig to drag it onto the canvas opened it first, so the drop went into the sprig itself
    ("'T1' already contains this scene", PC 2026-11-20). A row now opens on release; a drag leaves it shut."""
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    from sprigcast.app.library import ROLE_ID

    _col, w = _window(tmp_path, monkeypatch, "LibraryPressWaits")
    try:
        w.show()
        w._pick_bloom("h2")
        tree = w.scene_tree

        def row(scene_id):
            stack = [tree.invisibleRootItem()]
            while stack:
                item = stack.pop()
                if item.data(0, ROLE_ID) == scene_id:
                    tree.scrollToItem(item)  # (the one list is long: the open bloom's sprigs are in it)
                    return tree.visualItemRect(item).center()
                stack += [item.child(i) for i in range(item.childCount())]
            raise AssertionError(scene_id)

        from sprigcast.app.library import PART_ROOT

        w.library.set_tab(PART_ROOT)  # (V1: sprigs show on their own tab)
        QApplication.processEvents()
        QTest.mousePress(tree.viewport(), Qt.MouseButton.LeftButton, pos=row("p1"))
        assert w.selected_scene_id == "h2"  # held: could still be a drag
        QTest.mouseRelease(tree.viewport(), Qt.MouseButton.LeftButton, pos=row("p1"))
        assert w.selected_scene_id == "p1"  # a click: open it

        w._pick_bloom("h2")
        w.library.set_tab(PART_ROOT)
        QApplication.processEvents()
        QTest.mousePress(tree.viewport(), Qt.MouseButton.LeftButton, pos=row("p2"))
        assert w.selected_scene_id == "h2"
        tree.holding = False  # what startDrag does once the drop is over
        tree.drag_ended.emit()
        QApplication.processEvents()
        assert w.selected_scene_id == "h2"
        assert [i.data(0, ROLE_ID) for i in tree.selectedItems()] == ["h2"]
    finally:
        w.close()


def test_new_text_starts_with_the_text_box_ready_to_type():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6.QtWidgets")
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    from sprigcast.app.main_window import source_class
    from sprigcast.app.settings_dialog import SettingsDialog

    cls = source_class("text")
    defaults = dict(cls.defaults)
    dialog = SettingsDialog("New Text", defaults, defaults, None, cls=cls)
    dialog.show()
    app.processEvents()
    assert dialog.focusWidget() is dialog.fields["text"]
    dialog.close()


def test_the_build_canvas_pops_out_and_comes_back(tmp_path, monkeypatch):
    """User, 2026-11-20: "allow the build canvas to pop out as well". The canvas (and an open sprig) is edited
    in its own window; the card says where it went; closing the window brings it back."""
    from PySide6.QtWidgets import QApplication

    _col, w = _window(tmp_path, monkeypatch, "LibraryPopCanvas")
    try:
        w.show()
        w._set_mode("build")
        w._pick_bloom("h2")
        w.pop_canvas_button.click()
        QApplication.processEvents()
        window = w.canvas_window
        assert window is not None and window.isVisible() and w.center.window() is window
        assert w.canvas_away.isVisible()
        assert any(a.shortcut().toString() == "Ctrl+Z" for a in window.actions())  # undo works there too
        w.selected_scene_id = "p1"  # a sprig opens in the window as well
        w._refresh_scenes()
        w._show_part_editor()
        assert w.center.currentIndex() == 1 and w.center.window() is window
        w._set_mode("live")  # Live borrows the canvases: the window waits for Build
        assert not window.isVisible()
        w._set_mode("build")
        assert window.isVisible()
        window.close()  # closing it puts the canvas back
        QApplication.processEvents()
        assert w.canvas_window is None and not w.pop_canvas_button.isChecked()
        assert w.center.window() is w and not w.canvas_away.isVisible()
        # PC test, 2026-11-20: "Bring it back" in the card did nothing. It now docks straight away.
        from PySide6.QtWidgets import QPushButton

        w.pop_canvas_button.click()
        assert w.canvas_window is not None and w.pop_canvas_button.isChecked()
        back = next(b for b in w.canvas_away.findChildren(QPushButton) if b.text() == "Bring It Back")
        back.click()
        QApplication.processEvents()
        assert w.canvas_window is None and not w.pop_canvas_button.isChecked()
        assert w.center.window() is w and not w.canvas_away.isVisible()
        w.pop_canvas_button.click()  # the monitor button brings it back too
        w.pop_canvas_button.click()
        assert w.canvas_window is None and w.center.window() is w
    finally:
        w.close()


def test_leaves_show_a_sprig_as_one_row_and_add_offers_only_this_shapes_sprigs(tmp_path, monkeypatch):
    """User, 2026-11-20: a sprig in Leaves is one row (no rows for what's inside it), nothing scrolls sideways,
    and + Add → Sprig on Horizontal lists only horizontal sprigs (and Vertical only vertical ones)."""
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication

    from sprigcast.app.build_stage import ROLE_CHILDREN

    col, w = _window(tmp_path, monkeypatch, "LibraryLeavesTidy")
    try:
        col.scenes.append(Scene(id="p3", name="Tall chat", canvas="vertical", kind="part"))
        w.show()
        w._pick_bloom("h2")
        assert w.source_list.horizontalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        assert w.source_list.item(0).data(ROLE_CHILDREN) == []  # Webcam frame: one row
        QApplication.processEvents()
        assert w.source_list.visualItemRect(w.source_list.item(0)).width() <= w.source_list.viewport().width()
        w.selected_scene_id = "p2"  # open a horizontal sprig and look at + Add → Sprig
        w._refresh_scenes()
        w._show_part_editor()
        w._fill_add_source_menu()
        sprigs = next(a.menu() for a in w.add_source_menu.actions() if a.menu() and a.text() == "Sprig")
        names = [a.text() for a in sprigs.actions()]
        assert "Webcam frame" in names and "Tall chat" not in names
        w.build_canvas = "vertical"
        w.selected_scene_id = "p2v"
        w._fill_add_source_menu()
        sprigs = next(a.menu() for a in w.add_source_menu.actions() if a.menu() and a.text() == "Sprig")
        assert "Tall chat" in [a.text() for a in sprigs.actions()]
    finally:
        w.close()


def test_a_sprig_folder_sorts_a_to_z_or_z_to_a(tmp_path, monkeypatch):
    """User, 2026-11-20: "add the option to organize your sprig folders in alphabetic order either a-z or z-a"."""
    from PySide6.QtWidgets import QMenu

    col, w = _window(tmp_path, monkeypatch, "LibrarySortFolder")
    try:
        folder = col.add_folder("horizontal", "Browser Scenes", holds="part")
        for i, name in enumerate(("chat 10", "Clips", "Chat 2", "alerts box")):
            col.scenes.append(Scene(id=f"x{i}", name=name, canvas="horizontal", kind="part", folder=folder.id))
        col.scene("p2").folder = folder.id
        w._changed()
        menu = QMenu()
        w._folder_menu(menu, folder)
        texts = [a.text() for a in menu.actions() if not a.isSeparator()]
        assert texts.index("Rename…") < texts.index("Sort A–Z") < texts.index("Sort Z–A") < texts.index("Delete Folder")

        def names():
            return [s.name for s in w.collection.scenes if s.folder == folder.id]
        others = [s.id for s in col.scenes if s.folder != folder.id]
        next(a for a in menu.actions() if a.text() == "Sort A–Z").trigger()
        assert names() == ["Alerts", "alerts box", "Chat 2", "chat 10", "Clips"]  # numbers count as numbers
        next(a for a in menu.actions() if a.text() == "Sort Z–A").trigger()
        assert names() == ["Clips", "chat 10", "Chat 2", "alerts box", "Alerts"]
        assert [s.id for s in col.scenes if s.folder != folder.id] == others  # everything else stays put
        before = w.collection.to_text()
        next(a for a in menu.actions() if a.text() == "Sort Z–A").trigger()  # sorted already: nothing changes
        assert w.collection.to_text() == before
        bloom_menu = QMenu()
        w._folder_menu(bloom_menu, w.collection.add_folder("horizontal", "Main Scenes"))
        assert "Sort A–Z" not in [a.text() for a in bloom_menu.actions()]
    finally:
        w.close()


def test_the_list_is_not_rebuilt_while_a_row_is_dragged(tmp_path, monkeypatch):
    """SC-XJR3BE (0.6 test build 1): a rebuild during drag.exec's own event loop deleted the rows Qt's drop then
    moved, a crash in Qt6Widgets. It waits for the drag to end."""
    from PySide6.QtCore import QCoreApplication, Qt
    from PySide6.QtGui import QDrag

    from sprigcast.app.library import ROLE_ROW

    col, w = _window(tmp_path, monkeypatch, "LibraryDragTest")
    try:
        w.show()
        tree = w.scene_tree
        row = next(tree.topLevelItem(0).child(i) for i in range(tree.topLevelItem(0).childCount())
                   if tree.topLevelItem(0).child(i).data(0, ROLE_ROW) == "bloom")
        during = {}

        def exec_(drag, actions, default=Qt.DropAction.IgnoreAction):
            w._refresh_scenes()  # something asks for a rebuild while the drag runs
            during["alive"] = row.text(0) is not None and tree.indexOfTopLevelItem(row.parent()) == 0
            return Qt.DropAction.IgnoreAction

        monkeypatch.setattr(QDrag, "exec", exec_)
        tree.clearSelection()
        row.setSelected(True)
        tree.startDrag(Qt.DropAction.MoveAction)
        assert during == {"alive": True} and not tree.dragging
        cleared = []
        monkeypatch.setattr(tree, "clear", lambda: cleared.append(True))
        for _ in range(3):
            QCoreApplication.processEvents()
        assert cleared  # rebuilt once it ended
    finally:
        w.close()


def test_a_sprigs_right_click_names_where_it_is_used_and_deletes_in_red(tmp_path, monkeypatch):
    """Petal README 13 (rclib): Rename near the top, Used In › lists the blooms that place it (picking one opens
    it), and Delete is red and says how many blooms lose it."""
    from sprigcast.app import menu_look
    from sprigcast.app.library import PART_ROOT, ROLE_ID

    col, w = _window(tmp_path, monkeypatch, "LibrarySprigMenu")
    try:
        tree = w.scene_tree
        w.library.set_tab(PART_ROOT)  # (sprigs show only while searching now)
        row = next(it for it in _rows(tree) if it.data(0, ROLE_ID) == "p1")
        tree.setCurrentItem(row)
        seen = []
        monkeypatch.setattr(menu_look.V1Menu, "exec", lambda self, *a: seen.append(self))
        w._scene_context_menu(tree.visualItemRect(row).center())
        menu = seen[0]
        texts = [a.text() for a in menu.actions() if not a.isSeparator() and not a.property(menu_look.GROUP)]
        assert texts[0] == "Rename…"
        # (user 2026-12-23 menus "categorized with icons") headed groups, each row on its job's tile
        assert [a.text() for a in menu.actions() if a.property(menu_look.GROUP)][0] == "Set Up"
        used = next(a.menu() for a in menu.actions() if a.text() == "Used In")
        assert [a.text() for a in used.actions()] == ["Just Chatting"]
        gone = next(a for a in menu.actions() if a.text() == "Delete")
        assert gone.property(menu_look.NOTE) == "In 1 Bloom"
        assert "Move to Folder" in texts and "Remove" not in texts
        used.actions()[0].trigger()
        assert w.selected_scene_id == "h2"
    finally:
        w.close()


def _rows(tree):
    stack = [tree.topLevelItem(i) for i in range(tree.topLevelItemCount())]
    while stack:
        item = stack.pop()
        yield item
        stack.extend(item.child(k) for k in range(item.childCount()))


def test_the_bloom_tag_is_pink_live_only_while_live(tmp_path, monkeypatch):
    """(Petal, build 16) a bloom wore the pink LIVE tag while SprigCast was offline: offline it says ON in grey."""
    from PySide6.QtGui import QColor

    from sprigcast.app import library, theme

    col, w = _window(tmp_path, monkeypatch, "LibraryLiveTag")
    try:
        w.resize(1600, 900)
        w.show()
        tree = w.scene_tree
        blooms = tree.topLevelItem(0)
        on_air = blooms.child(0)
        assert on_air.data(0, library.ROLE_ON_AIR)

        def pink() -> int:
            from PySide6.QtWidgets import QApplication

            QApplication.processEvents()
            rect = tree.visualItemRect(on_air)
            shot = tree.viewport().grab(rect).toImage()
            live = QColor(theme.LIVE)
            return sum(1 for x in range(shot.width()) for y in range(shot.height())
                       if shot.pixelColor(x, y).rgb() == live.rgb())

        assert pink() == 0
        w._blooms_live(True)
        assert pink() > 20
        w._blooms_live(False)
        assert pink() == 0
    finally:
        library.set_live_now(False)
        w.close()


def test_screenshot_keeps_its_brown_in_a_small_window(tmp_path, monkeypatch):
    """(Petal, build 16) in a small window the header refit gave Screenshot the plain white style: white on white."""
    from sprigcast.app.live_stage import SHOT_HUE

    col, w = _window(tmp_path, monkeypatch, "LibraryShotHue")
    try:
        w._round_size = 38
        w._round_buttons(32)
        assert SHOT_HUE.lower() in w.screenshot_button.styleSheet().lower()
        assert w.screenshot_button.width() == 32
    finally:
        w.close()
