"""+ Add: A to Z like OBS, with Game capture, Slide show, Mirror and the sounds as their own entries."""

import os
import tempfile
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("PySide6.QtWidgets")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def _window(tmp_path, monkeypatch):
    import keyring
    from PySide6.QtCore import QCoreApplication, QSettings
    from PySide6.QtWidgets import QApplication

    monkeypatch.setattr(keyring, "get_password", lambda *a: None)
    _app = QApplication.instance() or QApplication([])
    QCoreApplication.setOrganizationName("SprigCastAddMenuTest")
    QSettings().clear()
    from sprigcast.app.main_window import MainWindow
    from sprigcast.core.scene import Canvas, Scene, SceneCollection, SceneItem, SourceConfig

    col = SceneCollection(
        canvases=[Canvas(id="horizontal", width=1920, height=1080)],
        sources=[SourceConfig(id="bg", kind="color", name="Moss", settings={"color": "#224433ff"})],
        scenes=[Scene(id="a", name="A", canvas="horizontal", items=[SceneItem(source="bg")]),
                Scene(id="b", name="B", canvas="horizontal"),
                Scene(id="p", name="Frame", canvas="horizontal", kind="part")],
        active_scenes={"horizontal": "a"},
    )
    w = MainWindow(col, tmp_path / "scenes.json")
    return col, w


def test_add_menu_is_a_to_z_with_the_new_entries(tmp_path, monkeypatch):
    col, w = _window(tmp_path, monkeypatch)
    try:
        w.selected_scene_id = "p"  # sources are added inside a sprig
        w._fill_add_source_menu()
        labels = [a.text() for a in w.add_source_menu.actions() if a.text() and not a.isSeparator()]
        # (user 2026-12-06) no Plugins here: plugins are added like sprigs, from + beside Sprigs
        assert labels[0] == "Sprig" and "Plugins" not in labels
        # (user 2026-12-11) Co-Stream Bloom at the foot; Guest Link only in Tools (user 2026-12-16)
        assert labels[-1] == "Co-Stream Bloom…" and not any("Guest Link" in t for t in labels)
        labels = labels[:-1]
        middle = labels[1:]
        assert middle == sorted(middle, key=str.lower)
        # User, 2026-11-20: professional names, and each entry adds one leaf (double-click picks what it shows)
        # Sounds are added from the Sound card's + (user, 2026-11-20), so they're not listed here
        # (0.6) Video Capture is Camera and Capture Card
        assert middle == ["Camera", "Capture Card", "Chat", "Color", "Display Capture", "Game Capture", "Image",
                          "Mirror", "Phone Camera", "Phone Screen (USB)", "Phone Screen (Wi-Fi)", "Text", "Video File", "Web Pages", "Window Capture"]
        submenus = [a.text() for a in w.add_source_menu.actions() if a.menu() is not None]
        assert submenus == labels  # every kind opens to New… and what you have of it
        assert all(not a.icon().isNull() for a in w.add_source_menu.actions() if a.menu() is not None)
    finally:
        w.close()


def test_mirror_and_game_capture(tmp_path, monkeypatch):
    col, w = _window(tmp_path, monkeypatch)
    try:
        w._pick_bloom("b")
        w._add_mirror("bg")
        assert [i.source for i in col.scene("b").items] == ["bg"]  # the same leaf, no new source
        assert len(col.sources) == 1
        w._add_game()
        game = next(c for c in col.sources if c.kind == "game_capture")
        assert game.settings["mode"] == "any" and game.settings["cursor"] is False
        sound = next(c for c in col.sources if c.settings.get("capture_of") == game.id)
        assert sound.kind == "app_audio" and sound.settings["auto_game"] is True
    finally:
        w.close()


def test_game_capture_keeps_the_last_game_and_follows_a_new_one(monkeypatch):
    from sprigcast.sources import app_audio, capture

    src = capture.GameCaptureSource("g", {"mode": "any"})
    front = [(11, 1, "game1.exe")]
    monkeypatch.setattr(app_audio, "fullscreen_window", lambda: front[0])
    monkeypatch.setattr(capture, "_window_alive", lambda hwnd: True)
    assert src._target() == {"window_hwnd": 11}
    front[0] = None  # alt-tabbed to the desktop: keep the game
    assert src._target() == {"window_hwnd": 11} and not src._should_retarget()
    front[0] = (22, 2, "game2.exe")
    src._checked = 0.0
    assert src._should_retarget()
    assert src._target() == {"window_hwnd": 22}


def test_bloom_add_menu_offers_sprigs_only_and_sources_go_into_its_sprig(tmp_path, monkeypatch):
    col, w = _window(tmp_path, monkeypatch)
    try:
        w.selected_scene_id = "b"
        assert w._empty_hint(col.scene("b"))[0] == "Empty Bloom"
        w._fill_add_source_menu()
        labels = [a.text() for a in w.add_source_menu.actions() if a.text() and not a.isSeparator()]
        # (user 2026-12-11) Co-Stream; Guest Link's place is Tools now (user 2026-12-14)
        assert labels == ["Add to B", "Frame", "New Sprig…", "Plugin Sprig", "Co-Stream Bloom…"]
        from sprigcast.core.scene import SourceConfig

        w._add_item(SourceConfig(id="t", kind="text", name="Title", settings={"text": "hi"}))
        show = col.scene("b")
        # (user 12-27 "like obs scenes and sources") each thing added to a bloom is a sprig of its own, named after it
        sprig = w._scene()
        assert sprig.kind == "part" and sprig.name == "Title" and len(show.items) == 1
        assert [i.source for i in sprig.items] == ["t"]
        assert w._empty_hint(show) is None and w._empty_hint(sprig) is None
        w.selected_scene_id = "b"
        w._add_item(SourceConfig(id="t2", kind="text", name="Two", settings={"text": "2"}))
        assert [i.source for i in sprig.items] == ["t"] and len(show.items) == 2  # a second sprig
    finally:
        w.close()


def test_add_puts_in_a_blank_leaf_and_double_click_picks_what_it_shows(tmp_path, monkeypatch):
    """User, 2026-11-20: "one leaf that you add then you double click to add the source"."""
    col, w = _window(tmp_path, monkeypatch)
    try:
        w.selected_scene_id = "p"
        w._refresh_scenes()
        w._fill_add_source_menu()
        for label in ("Window Capture", "Display Capture", "Capture Card", "Image", "Video File", "Web Pages"):
            kind = next(k for n, k in __import__("sprigcast.app.main_window", fromlist=["x"]).BLANK_KINDS.items()
                        if n == label)
            w._add_blank(kind, label)
        added = {c.name: c for c in col.sources if c.settings.get("blank")}
        assert set(added) == {"Window Capture", "Display Capture", "Capture Card", "Image", "Video File", "Web Page"}
        assert all(any(i.source == c.id for i in col.scene("p").items) for c in added.values())  # leaves now
        assert added["Window Capture"].settings["title"] == "" and added["Capture Card"].settings["name"] == ""
        assert added["Capture Card"].kind == "camera" and added["Capture Card"].settings["only"] == "card"

        # Double-click the display capture: pick monitor 2, and it's named after it
        display = added["Display Capture"]
        w.selected_scene_id = "p"
        index = next(n for n, i in enumerate(col.scene("p").items) if i.source == display.id)
        monkeypatch.setattr(w, "_item", lambda: col.scene("p").items[index])
        monkeypatch.setattr(w, "_display_dialog", lambda settings: {"monitor": 2, "cursor": True})
        w._edit_source_settings()
        assert display.name == "Monitor 2" and "blank" not in display.settings
    finally:
        w.close()


def test_each_kind_opens_to_new_and_what_you_have(tmp_path, monkeypatch):
    """User, 2026-11-20 (a video of the menu they liked): + Add → a kind → New… or one you already have.
    New… puts the leaf in and opens its picker at once."""
    from PySide6.QtWidgets import QApplication, QMenu

    col, w = _window(tmp_path, monkeypatch)
    try:
        w.selected_scene_id = "p"
        w._refresh_scenes()
        w._fill_add_source_menu()
        color = next(a.menu() for a in w.add_source_menu.actions() if a.text() == "Color")
        color.aboutToShow.emit()
        names = [a.text() for a in color.actions() if not a.isSeparator()]
        assert names == ["New…", "Moss"]  # Moss is in bloom A, not in this sprig
        color.actions()[-1].trigger()
        assert [i.source for i in col.scene("p").items] == ["bg"]  # the same leaf again
        assert len(col.sources) == 1

        opened = []
        monkeypatch.setattr(w, "_display_dialog", lambda settings: opened.append(1) or {"monitor": 2, "cursor": True})
        display = next(a.menu() for a in w.add_source_menu.actions() if a.text() == "Display Capture")
        display.aboutToShow.emit()
        assert [a.text() for a in display.actions()] == ["New…"]
        display.actions()[0].trigger()
        QApplication.processEvents()
        added = next(c for c in col.sources if c.kind == "display_capture")
        assert opened == [1] and added.name == "Monitor 2" and "blank" not in added.settings
        assert isinstance(display, QMenu)

        # Cancel in New…'s pop-up leaves nothing behind (PC test of #796)
        monkeypatch.setattr(w, "_window_dialog", lambda settings, had_sound: None)
        count = len(col.sources), len(col.scene("p").items)
        w._add_new("window_capture", "Window Capture")
        QApplication.processEvents()
        assert (len(col.sources), len(col.scene("p").items)) == count
        # Wayland: the system asks which window as the leaf shows; New… opens no "Share another?" question that
        # took the new leaf out on No (Ubuntu test PC, build 47)
        from sprigcast.sources import wayland_screen

        monkeypatch.setattr(wayland_screen, "session", lambda environ=None: True)
        asked = []
        monkeypatch.setattr(w, "_window_dialog", lambda settings, had_sound: asked.append(1))
        w._add_new("window_capture", "Window Capture")
        QApplication.processEvents()
        assert asked == [] and len(col.sources) == count[0] + 1
        assert next(c for c in reversed(col.sources) if c.kind == "window_capture").settings["wayland"]
        from sprigcast.app.capture_dialog import DisplayCaptureDialog

        dialog = DisplayCaptureDialog({"monitor": 1}, [])
        assert dialog.screens.accessibleName() == "Screen" and dialog.cursor.accessibleName() == "Mouse pointer"
    finally:
        w.close()


def test_a_sound_inspector_changes_its_source(tmp_path, monkeypatch):
    """User, 2026-11-20: sounds stay in Sound; "add the ability to change the source in its inspector, so I
    can change the mic to a different"."""
    from sprigcast.app import media_dialog
    from sprigcast.core.scene import SourceConfig

    col, w = _window(tmp_path, monkeypatch)
    try:
        col.sources.append(SourceConfig(id="mic", kind="audio_input", name="Mic",
                                        settings={"device": "default", "volume_db": -6.0, "muted": False}))
        col.sources.append(SourceConfig(id="song", kind="media", name="Rain",
                                        settings={"path": "C:/Music/Rain.mp3", "volume_db": 0.0, "muted": False}))
        mic, song = col.source("mic"), col.source("song")
        from sprigcast.core.systems import default_device_label

        assert w._sound_source_text(mic) == default_device_label() and w._sound_source_text(song) == "Rain.mp3"
        monkeypatch.setattr(w, "_pick_audio_device", lambda kind, current, title, primary: "Headset Mic (USB)")
        w._change_sound_source("mic")
        assert mic.settings["device"] == "Headset Mic (USB)" and mic.settings["volume_db"] == -6.0  # the rest stays
        assert "Headset" in w._sound_source_text(mic)

        shown = []

        def fake_modal(dialog):
            shown.append((dialog.only, dialog.path.placeholderText()))
            dialog.path.setText("C:/Music/Storm_Loop.wav")
            return True

        monkeypatch.setattr("sprigcast.app.main_window.modal", fake_modal)
        w._change_sound_source("song")
        assert shown == [("sound", "Pick a sound file")]  # only sound files
        assert song.settings["path"] == "C:/Music/Storm_Loop.wav" and song.name == "Storm Loop"
        assert media_dialog.MediaDialog("Video File", {}, only="video").path.placeholderText() == "Pick a video"

        from sprigcast.app.sound_card import TunePage

        page = TunePage(lambda *a: None, lambda sid: None, lambda: None, lambda sid: None)
        page.show_sound(w._sound_item(mic))
        assert page.apps_card.title() == "Source" and not page.apps_card.isHidden()
    finally:
        w.close()


def test_a_sprigs_icon_follows_its_leaves(tmp_path, monkeypatch):
    """User's PC, 2026-11-21: a leaf was added to an empty sprig and its icon in Sprigs still showed the +."""
    from sprigcast.app.main_window import ROLE_ID, ROLE_SOURCE_KIND
    from sprigcast.core.scene import SourceConfig

    col, w = _window(tmp_path, monkeypatch)
    try:
        w.selected_scene_id = "p"
        w._refresh_scenes()

        def icon_kind():
            stack = [w.scene_tree.topLevelItem(i) for i in range(w.scene_tree.topLevelItemCount())]
            while stack:
                row = stack.pop()
                stack.extend(row.child(i) for i in range(row.childCount()))
                if row.data(0, ROLE_ID) == "p":
                    return row.data(0, ROLE_SOURCE_KIND)

        assert icon_kind() == "empty"
        w._add_item(SourceConfig(id="cam", kind="camera", name="Facecam", settings={"name": "Facecam", "path": ""}))
        assert icon_kind() == "camera"  # one leaf: that leaf's own icon
        w._add_item(SourceConfig(id="cam2", kind="camera", name="Second cam", settings={"name": "Second", "path": ""}))
        assert icon_kind() == "nested"  # two or more leaves: the stacked layers, whatever they are (user 2026-11-28)
        w.source_list.setCurrentRow(0)
        w._remove_item()
        assert icon_kind() == "camera"  # back to one leaf
        w.source_list.setCurrentRow(0)
        w._remove_item()
        assert icon_kind() == "empty"
    finally:
        w.close()


def test_the_inspector_fits_beside_its_scroll_bar(tmp_path, monkeypatch):
    """26s (2026-11-26): on a 979 px tall window the inspector scrolled, and its scroll bar covered Filters and the
    right edge of every card. The page now fits in what the scroll bar leaves."""
    from PySide6.QtWidgets import QApplication, QScrollArea

    from sprigcast.app.inspector_fields import BAR_ROOM, CARD_PAD

    col, w = _window(tmp_path, monkeypatch)
    try:
        w.resize(1886, 979)
        w.show()
        w._set_mode("build")
        w.source_list.setCurrentRow(0)
        w._refresh_properties()
        QApplication.processEvents()
        area = w.prop_scroll  # (user 2026-12-29) one card: the name stays, its rows scroll under it
        room = 0 if area.scrolls else BAR_ROOM - CARD_PAD  # the bar lies over the rows' own free right side
        assert isinstance(area, QScrollArea) and not area.isAncestorOf(w.prop_name)
        assert area.widget().minimumSizeHint().width() <= area.width() - room
    finally:
        w.close()


def test_a_sounds_source_drop_down_switches_its_device(tmp_path, monkeypatch):
    """(user 2026-12-05) "a drop down would be better… save space and time": every mic, Default first; one click
    switches, with no picker window. (Adding one is Add a Sound's sheet: test_add_sound.)"""
    from types import SimpleNamespace

    from sprigcast.app import main_window

    col, w = _window(tmp_path, monkeypatch)
    try:
        monkeypatch.setattr(main_window, "list_audio_devices", lambda loopback, rescan=True, max_age=None: [
            SimpleNamespace(name="USB Microphone"), SimpleNamespace(name="Wave Link Stream")])
        monkeypatch.setattr(main_window.MainWindow, "_pick_audio_device",
                            lambda *a, **k: pytest.fail("no picker window"))
        w._add_audio("audio_input", "USB Microphone")
        mic = next(c for c in col.sources if c.kind == "audio_input")
        assert mic.settings["device"] == "USB Microphone"
        assert mic.name == main_window.sound_name("audio_input", "USB Microphone")

        names, _labels = w._sound_devices(mic.id)
        assert names == ["default", "USB Microphone", "Wave Link Stream"]
        w._set_sound_device(mic.id, "Wave Link Stream")
        assert mic.settings["device"] == "Wave Link Stream" and w._sound_item(mic).device == "Wave Link Stream"
    finally:
        w.close()


def test_camera_and_capture_card_each_list_their_own(tmp_path, monkeypatch):
    """(0.6) + Add's Camera lists cameras, Capture Card lists capture cards; Show All Devices lists every one, and is
    on by itself when none of that kind is plugged in."""
    from sprigcast.app.camera_dialog import CameraDialog
    from sprigcast.sources.camera import CameraDevice

    col, w = _window(tmp_path, monkeypatch)
    try:
        devices = [CameraDevice(0, "Facecam MK.2", "cam"), CameraDevice(1, "Elgato HD60 X", "card"),
                   CameraDevice(2, "OBS Virtual Camera", "virt")]
        card = CameraDialog(devices, {"name": "", "path": ""}, only="card")
        assert card.heading.text() == "Capture Card" and card.device_choice().name == "Elgato HD60 X"
        assert card.shown_devices() == [1] and not card.show_all.isChecked()
        card.show_all.setChecked(True)
        assert card.shown_devices() == [0, 1, 2]
        card.device.setCurrentIndex(0)
        card.show_all.setChecked(False)  # back to cards alone: the pick follows
        assert card.device_choice().name == "Elgato HD60 X"
        card.deleteLater()

        cam = CameraDialog(devices, {"name": "", "path": ""}, only="camera")
        assert cam.heading.text() == "Camera" and cam.device_choice().name == "Facecam MK.2"
        assert cam.shown_devices() == [0, 2] and not cam.none_of_kind.isVisibleTo(cam)
        cam.deleteLater()

        none = CameraDialog(devices[:1], {"name": "", "path": ""}, only="card")
        assert none.show_all.isChecked() and none.none_of_kind.isVisibleTo(none)
        assert none.device_choice().name == "Facecam MK.2"
        none.deleteLater()
    finally:
        w.close()


def test_guest_link_has_its_own_place_in_tools(tmp_path, monkeypatch):
    """(user 2026-12-14) Tools → Phone & Guests → Guest Link: one card to make the link, let the guest in, add them and end it."""
    from sprigcast.app import co_stream_card, guest

    col, w = _window(tmp_path, monkeypatch)
    try:
        # (0.7 batch 2) one Phone & Guests window: Your Phones, Add a Phone, Guest Link
        from sprigcast.app import phone_guests
        from sprigcast.app.menu_look import GROUP

        entry = next(a for a in w._tools_menu.actions() if a.text() == "Phone && Guests" and not a.property(GROUP))
        assert entry.menu() is None
        opened = []
        monkeypatch.setattr(phone_guests, "open_phone_guests", lambda window, page="": opened.append((window, page)))
        entry.trigger()
        assert opened == [(w, "")]

        room = {"room": "abcdefghijklmnop", "key": "k" * 32, "guest_url": "https://guest.slothbloom.com/g/abc",
                "host_url": "https://guest.slothbloom.com/h#abc.key"}
        monkeypatch.setattr(guest, "new_link", lambda *a, **k: guest.Session(**room, ask=True))
        monkeypatch.setattr(guest, "_request", lambda *a, **k: (200, {}))
        w._pick_bloom("a")
        session = w.start_guest_link()
        leaf = session.source_id
        assert col.source(leaf).settings["group"] == "Web Pages"
        w._pick_bloom("b")
        assert w.add_guest_here() is True and w.add_guest_here() is False
        assert any(i.source == leaf for s in col.scenes for i in s.items if s.id != "a")
        w.guest_link_ended("nobody joined in time")  # the service turned it off: its leaf goes
        assert w._guest_session is None and not any(guest.is_guest(c) for c in col.sources)
        with pytest.raises(guest.GuestError):
            w.add_guest_here()
    finally:
        w.close()


def test_tools_draws_every_tile_even_when_one_entry_is_gone(tmp_path, monkeypatch):
    """(Dew, 0.7 build 3 PC; build 5 again after store plugins updated at start) entries gone before their tiles were
    drawn left Tools rows bare (user 12-26 "make sure the icons are drawn ... not missing any"). Each open walks the
    rows Tools really has: every row and every row of its lists gets its 24 px tile, whatever went away."""
    import shiboken6

    from sprigcast.app.menu_look import GROUP

    col, w = _window(tmp_path, monkeypatch)
    try:
        tools = w._tools_menu

        def rows(menu):
            for action in menu.actions():
                if action.isSeparator() or action.property(GROUP) or not action.isVisible():
                    continue
                yield action
                if action.menu() is not None:
                    yield from rows(action.menu())

        before = list(rows(tools))
        assert len(before) >= 12 and all(a.text() in w._tools_tiles for a in before)  # every row has its tile
        shiboken6.delete(before[0])  # one entry gone before Tools ever opened
        tools.aboutToShow.emit()
        left = list(rows(tools))
        assert len(left) == len(before) - 1
        assert all(not a.icon().isNull() and a.property("toolsTile") for a in left), \
            [a.text() for a in left if a.icon().isNull()]
        tools.aboutToShow.emit()  # a second open: nothing to draw again, no error
    finally:
        w.close()


def test_a_bloom_add_menu_filled_again_never_focuses_a_deleted_find_field():
    """Dew 0.7 test build 3: "QLineEdit already deleted" when Add a Leaf opened, because every fill hooked a new
    focus call to the menu and the old fields were deleted on the next fill."""
    from unittest.mock import MagicMock

    import shiboken6
    from PySide6.QtWidgets import QApplication, QLineEdit, QMenu

    from sprigcast.app.main_window import MainWindow

    QApplication.instance() or QApplication([])
    menu = QMenu()
    host = MagicMock()
    for _ in range(3):  # filled three times, as the menu is each time something changes
        menu.clear()
        MainWindow._sprig_finder(host, menu)
    QApplication.processEvents()
    fields = menu.findChildren(QLineEdit)
    assert menu.receivers("2aboutToShow()") == 1
    menu.aboutToShow.emit()  # raised "already deleted" before the fix
    QApplication.processEvents()
    assert all(shiboken6.isValid(f) for f in fields)
    assert menu._sprig_find_field in fields
    menu.deleteLater()


def test_find_a_sprig_finds_every_word_in_folders_and_plugin_lists():
    """Dew, PC 0.7-3: "video req" found nothing. Every word counts, anywhere in the name, inside submenus too."""
    from unittest.mock import MagicMock

    from PySide6.QtWidgets import QApplication, QMenu

    from sprigcast.app.main_window import MainWindow

    QApplication.instance() or QApplication([])
    menu = QMenu()
    MainWindow._sprig_finder(MagicMock(), menu)
    new = menu.addAction("New Bloom…")
    plugins = menu.addMenu("Plugin Sprig")
    requests = plugins.addAction("Video Requests")
    alerts = plugins.addAction("Alerts")
    folder = menu.addMenu("Plugins")
    folder.menuAction().setProperty("sprigFolder", True)
    walkers = folder.addAction("Chat Walkers")
    menu._sprig_find_field.setText("video req")
    assert requests.isVisible() and plugins.menuAction().isVisible()
    assert not alerts.isVisible() and not new.isVisible() and not folder.menuAction().isVisible()
    menu._sprig_find_field.setText("walkers chat")  # words in any order
    assert walkers.isVisible() and folder.menuAction().isVisible() and not requests.isVisible()
    menu._sprig_find_field.setText("")
    assert all(a.isVisible() for a in (new, requests, alerts, walkers))
    menu.deleteLater()
