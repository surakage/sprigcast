"""Gardens (scene collections) and paths (profiles): core/gardens.py."""

from importlib import resources

import pytest

from sprigcast.core.gardens import (
    PathSettings,
    Shelf,
    ShelfError,
    blank_garden,
    file_name,
    missing_files,
    replace_file,
)
from sprigcast.core.scene import Canvas, Output, SceneCollection, SceneItem


def _starter() -> SceneCollection:
    text = resources.files("sprigcast.data").joinpath("default_scenes.json").read_text(encoding="utf-8")
    col = SceneCollection.from_json(text)
    col.wrap_blooms()
    return col


@pytest.fixture
def setup(tmp_path):
    col = _starter()
    col.save(tmp_path / "scenes.json")
    shelf = Shelf(tmp_path)
    shelf.sync_path(col)
    return tmp_path, shelf, col


def test_first_run_makes_one_of_each_from_the_existing_setup(setup):
    folder, shelf, col = setup
    assert [g.name for g in shelf.gardens()] == ["Main"]
    assert shelf.garden_file() == folder / "scenes.json"
    assert [p.name for p in shelf.paths()] == ["Main"]
    assert shelf.path_file().exists()
    again = Shelf(folder)
    assert again.index == shelf.index


def test_paths_switch_outputs_and_keep_each_ones_settings(setup):
    folder, shelf, col = setup
    col.outputs = [Output(id="out-1", type="stream", service="twitch", canvas="horizontal", enabled=True)]
    col.recording.bitrate_kbps = 9000
    record = shelf.new_path("Recording only", col)
    shelf.use_path(record.id, col)
    assert col.outputs == [] and col.recording.bitrate_kbps == 12000
    col.recording.bitrate_kbps = 40000
    shelf.use_path("main", col)  # by name, any case
    assert [o.service for o in col.outputs] == ["twitch"] and col.recording.bitrate_kbps == 9000
    shelf.use_path("Recording only", col)
    assert col.recording.bitrate_kbps == 40000
    assert shelf.taken_output_ids() == {"out-1"}


def test_duplicate_path_copies_the_live_settings(setup):
    folder, shelf, col = setup
    col.outputs = [Output(id="out-3", type="stream", service="youtube", canvas="vertical")]
    copy = shelf.new_path("Multistream", col, copy=shelf.path())
    assert [o.id for o in shelf.load_path(copy).outputs] == ["out-3"]


def test_names_are_unique_and_lists_are_a_to_z(setup):
    folder, shelf, col = setup
    shelf.new_garden("zoo", col)
    shelf.new_garden("Art", col)
    assert [g.name for g in shelf.gardens()] == ["Art", "Main", "zoo"]
    with pytest.raises(ShelfError):
        shelf.new_garden("art", col)
    with pytest.raises(ShelfError):
        shelf.rename("garden", "zoo", "  MAIN ")
    assert shelf.rename("garden", "zoo", "Zoo  day").name == "Zoo day"


def test_switching_garden_carries_the_path_and_canvases(setup):
    folder, shelf, col = setup
    col.outputs = [Output(id="out-1", type="stream", service="kick", canvas="vertical")]
    event = shelf.new_garden("Event", col)
    garden = shelf.load_garden(event)
    assert [s.name for s in garden.scenes if s.kind == "show"] == ["Bloom", "Bloom"]
    assert {s.id for s in garden.sources} >= set(col.global_device_ids())
    col.canvases[0].fps = 30
    entry, shown = shelf.use_garden("Event", col)
    assert entry.id == event.id and shelf.garden().id == event.id
    assert shown.canvases[0].fps == 30
    assert [o.service for o in shown.outputs] == ["kick"]


def test_copy_of_the_garden_on_screen_takes_it_as_it_is(setup):
    folder, shelf, col = setup
    col.scenes[0].name = "Renamed just now"
    copy = shelf.new_garden("Copy", col, copy=shelf.garden())
    assert shelf.load_garden(copy).scenes[0].name == "Renamed just now"


def test_remove_keeps_the_file_and_guards_the_one_in_use(setup):
    folder, shelf, col = setup
    with pytest.raises(ShelfError):
        shelf.remove("garden", "Main")  # the only one
    other = shelf.new_garden("Other", col)
    with pytest.raises(ShelfError):
        shelf.remove("garden", "Main")  # in use
    shelf.remove("garden", other.id)
    assert [g.name for g in shelf.gardens()] == ["Main"]
    assert list((folder / "removed").glob("*.json"))


def test_export_and_import(setup, tmp_path_factory):
    folder, shelf, col = setup
    out = tmp_path_factory.mktemp("out")
    shelf.export("garden", "Main", out / "Gaming.json", col)
    shelf.export("path", "Main", out / "Twitch only.json", col)
    garden = shelf.import_file("garden", out / "Gaming.json")
    path = shelf.import_file("path", out / "Twitch only.json")
    assert garden.name == "Gaming" and path.name == "Twitch only"
    assert shelf.import_file("garden", out / "Gaming.json").name == "Gaming 2"
    (out / "junk.json").write_text("{}", encoding="utf-8")
    with pytest.raises(ShelfError):
        shelf.import_file("garden", out / "junk.json")


def test_garden_from_other_canvases_is_fitted(setup):
    folder, shelf, col = setup
    odd = blank_garden(col)
    odd.canvases = [Canvas(id="main", width=2560, height=1440)]
    for scene in odd.scenes:
        scene.canvas, scene.linked_to = "main", None
        scene.items = [SceneItem(source=odd.sources[0].id, x=100, y=200, scale=2.0)]
    odd.scenes = odd.scenes[:1]
    odd.active_scenes = {"main": odd.scenes[0].id}
    odd.outputs = []
    (folder / "odd.json").write_text(odd.model_dump_json(), encoding="utf-8")
    entry = shelf.import_file("garden", folder / "odd.json")
    _, shown = shelf.use_garden(entry.id, col)
    assert [c.id for c in shown.canvases] == ["horizontal", "vertical"]
    wide = shown.scene(shown.active_scenes["horizontal"])
    sprig = shown.scene(shown.source(wide.items[0].source).settings["scene"])
    assert sprig.items[0].x == 75 and sprig.items[0].scale == 1.5  # 2560 wide -> 1920 wide
    assert wide.items[0].scale == 1.0
    assert shown.active_scenes["vertical"]  # an empty bloom for the canvas it didn't have


def test_lost_index_finds_the_files_again(setup):
    folder, shelf, col = setup
    shelf.new_garden("Gaming", col)
    shelf.new_path("Twitch only", col)
    (folder / "gardens.json").unlink()
    again = Shelf(folder)
    assert {g.name for g in again.gardens()} == {"Main", "Gaming"}
    assert {p.name for p in again.paths()} >= {"Twitch only"}


def test_export_names_and_folder_are_safe(setup, tmp_path_factory):
    folder, shelf, col = setup
    assert file_name('My: "show"/<1>') == "My show1"
    assert file_name("con") == "SprigCast con"
    with pytest.raises(ShelfError):
        shelf.export("garden", "Main", folder / "gardens" / "x.json", col)
    col.outputs = [Output(id="out-1", type="stream", service="twitch", canvas="horizontal", key_ref="sprigcast/out-1")]
    out = tmp_path_factory.mktemp("exports") / "Twitch.json"
    shelf.export("path", "Main", out, col)
    text = out.read_text(encoding="utf-8")
    assert "sprigcast/out-1" in text and "live_" not in text  # the key's name only: keys stay in Windows


def test_import_reads_a_file_with_a_bom(setup, tmp_path_factory):
    folder, shelf, col = setup
    out = tmp_path_factory.mktemp("bom") / "Saved.json"
    out.write_bytes(b"\xef\xbb\xbf" + col.model_dump_json().encode())
    assert shelf.import_file("garden", out).name == "Saved"


def test_path_on_a_missing_canvas_falls_back():
    col = _starter()
    settings = PathSettings(outputs=[Output(id="o", type="stream", canvas="square")])
    settings.recording.canvases = ["square"]
    settings.apply_to(col)
    assert col.outputs[0].canvas == "horizontal" and col.recording.canvases == ["horizontal"]


def test_a_path_that_records_nothing_still_records_nothing_after_a_switch():
    """Dew, build 18: switching path turned recording.canvases [] into ['horizontal']."""
    col = SceneCollection(canvases=[Canvas(id="horizontal", width=1280, height=720)])
    settings = PathSettings.of(col)
    settings.recording.canvases = []
    settings.apply_to(col)
    assert col.recording.canvases == []


def test_missing_files_and_locate(tmp_path):
    col = _starter()
    here = tmp_path / "here.png"
    here.write_bytes(b"x")
    gone = str(tmp_path / "gone.png")
    col.sources[0].kind = "image"
    col.sources[0].settings = {"path": gone}
    col.sources[1].kind = "image"
    col.sources[1].settings = {"path": "art:sloth-happy.png"}
    col.transition.stinger.path = gone
    col.transition.wipe_image = str(here)
    assert missing_files(col) == [gone]
    assert replace_file(col, gone, str(here)) == 2
    assert missing_files(col) == []


# The window: menus, switching, and the APIs -------------------------------------------------------


@pytest.fixture
def window(tmp_path, monkeypatch):
    pytest.importorskip("PySide6.QtWidgets")
    import keyring
    from PySide6.QtCore import QCoreApplication, QSettings
    from PySide6.QtWidgets import QApplication

    from sprigcast.app.main import load_collection
    from sprigcast.app.main_window import MainWindow

    QApplication.instance() or QApplication([])
    monkeypatch.setattr(keyring, "get_password", lambda svc, ref: None)
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName("GardensTest")
    QSettings().clear()
    w = MainWindow(load_collection(tmp_path / "scenes.json"), tmp_path / "scenes.json")
    yield w
    w.close()


def test_window_switches_gardens_and_paths(window, tmp_path):
    from sprigcast.app.control_server import WindowHost
    from sprigcast.control.api import ControlApi
    from sprigcast.control.native import NativeApi

    w = window
    starter_blooms = {s.name for s in w.collection.scenes if s.kind == "show"}
    assert "Main" in w.windowTitle()
    menus = [a.text() for a in w.menuBar().actions()]
    assert "Gardens" in menus and "Paths" in menus

    host = WindowHost(w)
    obs, native = ControlApi(host), NativeApi(host)
    obs.changes(), native.changes()
    assert native.run("garden.new", {"name": "Event"}) == {"garden": "Event"}
    assert w.scenes_path == tmp_path / "gardens" / "garden-event.json"
    assert {s.name for s in w.collection.scenes if s.kind == "show"} == {"Bloom"}
    assert "Event" in w.windowTitle()
    events = dict((e, d) for e, _, d in obs.changes())
    assert events["CurrentSceneCollectionChanged"] == {"sceneCollectionName": "Event"}
    assert ("garden.changed", {"garden": "Event"}) in native.changes()

    w._pop_out_canvas()  # PC test, 2026-11-20: a popped-out canvas stayed open across a switch
    assert w.canvas_window is not None
    obs.handle("SetCurrentSceneCollection", {"sceneCollectionName": "Main"})
    assert w.canvas_window is None and w.center.window() is w and not w.pop_canvas_button.isChecked()
    assert w.scenes_path == tmp_path / "scenes.json"
    assert {s.name for s in w.collection.scenes if s.kind == "show"} == starter_blooms
    assert obs.handle("GetSceneCollectionList", {}) == {"currentSceneCollectionName": "Main",
                                                       "sceneCollections": ["Event", "Main"]}

    w.collection.recording.bitrate_kbps = 7777
    w._changed()
    obs.handle("CreateProfile", {"profileName": "Recording only"})
    assert w.collection.recording.bitrate_kbps == 12000
    assert obs.handle("GetProfileList", {})["currentProfileName"] == "Recording only"
    native.run("path.switch", {"path": "Main"})
    assert w.collection.recording.bitrate_kbps == 7777
    obs.handle("RemoveProfile", {"profileName": "Recording only"})
    assert native.run("paths.list", {}) == {"path": "Main", "paths": ["Main"]}


def test_window_imports_an_obs_scene_collection(window, tmp_path):
    import json

    from test_convert import obs_file

    w = window
    file = tmp_path / "Streaming.json"
    file.write_text(json.dumps(obs_file()), encoding="utf-8")
    assert w.gardens.import_garden(file, show_notes=False) is None
    assert w.gardens.shelf.garden().name == "Streaming"
    assert {s.name for s in w.collection.scenes if s.kind == "show"} == {"Just Chatting", "BRB"}
    assert w.gardens.last_notes
    (tmp_path / "junk.json").write_text("[]", encoding="utf-8")
    assert "isn't a scene collection" in w.gardens.import_garden(tmp_path / "junk.json")


def test_find_missing_files_in_a_folder(tmp_path):
    from sprigcast.core.gardens import find_in_folder

    (tmp_path / "Overlays" / "old").mkdir(parents=True)
    (tmp_path / "Overlays" / "frame.png").write_bytes(b"x")
    (tmp_path / "Other").mkdir()
    (tmp_path / "Other" / "frame.png").write_bytes(b"x")
    found = find_in_folder(["C:\\Stream\\Overlays\\frame.png", "D:/gone/nowhere.webm"], tmp_path)
    assert found == {"C:\\Stream\\Overlays\\frame.png": str(tmp_path / "Overlays" / "frame.png")}


def test_window_chip_and_switch_hotkeys(window, tmp_path):
    from sprigcast.app import hotkeys

    w = window
    g = w.gardens
    assert g.chip.text() == "Main  ·  Main"
    event = g.shelf.new_garden("Event", w.collection)
    twitch = g.shelf.new_path("Twitch only", w.collection)
    actions = dict(hotkeys.actions(w.collection))
    assert actions[f"garden:{event.id}"] == "Garden: Event" and actions[f"path:{twitch.id}"] == "Path: Twitch only"
    w.collection.hotkeys[f"garden:{event.id}"] = "Ctrl+F9"
    w._on_hotkey(f"path:{twitch.id}")
    assert g.shelf.path().name == "Twitch only" and g.chip.text() == "Main  ·  Twitch only"
    w._on_hotkey(f"garden:{event.id}")
    assert g.shelf.garden().name == "Event"
    assert w.collection.hotkeys[f"garden:{event.id}"] == "Ctrl+F9"  # came along to the other garden


def test_window_imports_a_garden_pack(window, tmp_path, monkeypatch):
    from sprigcast.core import pack

    w = window
    logo = tmp_path / "logo.png"
    logo.write_bytes(b"png")
    col = w.collection.model_copy(deep=True)
    col.sources[0].kind, col.sources[0].settings = "image", {"path": str(logo)}
    target = tmp_path / f"Party{pack.PACK_SUFFIX}"
    pack.export_pack(col, target)
    monkeypatch.setattr(w.gardens, "_media", lambda: tmp_path / "Media")
    assert w.gardens.import_garden(target, show_notes=False) is None
    assert w.gardens.shelf.garden().name == "Party"
    assert w.collection.sources[0].settings["path"] == str((tmp_path / "Media" / "Party" / "1" / "logo.png").resolve())
    from PySide6.QtWidgets import QMenu

    garden_menu = QMenu()
    w.gardens.fill(garden_menu, "garden")
    texts = [a.text() for a in garden_menu.actions()]
    assert texts[0] == "New…" and not any(t.startswith("Party") for t in texts)  # switching is the header chip
    assert ("Garden", "Party", True) in [c[:3] for c in w.gardens.switch_choices()]  # and the palette
    export = next(a.menu() for a in garden_menu.actions() if a.text() == "Export")
    assert [a.text() for a in export.actions()] == ["Just the Garden…", "With Its Files…"]
    assert not any(a.isCheckable() for a in garden_menu.actions())


def test_set_aside_files_are_not_gardens(setup):
    folder, shelf, col = setup
    entry = shelf.new_garden("Gaming", col)
    file = shelf.garden_file(entry)
    file.with_suffix(".broken.json").write_text("{", encoding="utf-8")
    file.with_suffix(".before-sprigs.json").write_text("{}", encoding="utf-8")
    file.with_suffix(".before-sound-files.json").write_text("{}", encoding="utf-8")  # (Maple, Mac build 22)
    for kind in ("tools", "sprig-only", "one-list", "one-sprig", "vertical-twins", "vertical-cards",
                 "built-in-plugins"):  # every copy app/main.py makes on open (Dew, 0.7 build 11)
        file.with_suffix(f".before-{kind}.json").write_text("{}", encoding="utf-8")
    shelf.index_path.unlink()  # a lost list is rebuilt from the files: the set-aside copies stay out of it
    again = Shelf(folder)
    assert sorted(g.name for g in again.gardens()) == ["Gaming", "Main"]


def test_window_import_while_live_asks_first(window, tmp_path, monkeypatch):
    import json

    from PySide6.QtWidgets import QMessageBox

    from sprigcast.app import message as msgbox
    from test_convert import obs_file

    w = window
    file = tmp_path / "Streaming.json"
    file.write_text(json.dumps(obs_file()), encoding="utf-8")
    asked = []
    monkeypatch.setattr(msgbox, "question", lambda *a, **k: asked.append(a) or QMessageBox.StandardButton.No)
    w.streaming = object()
    assert w.gardens.import_garden(file, show_notes=False) is None
    assert asked and w.gardens.shelf.garden().name == "Main"  # added, but the show on air stays
    assert "Streaming" in [g.name for g in w.gardens.shelf.gardens()]
    w.streaming = None


def test_window_waits_for_packing_and_open_windows(window, monkeypatch):
    from PySide6.QtWidgets import QApplication

    w = window
    w.gardens.do("garden", "new", "Other")
    w.gardens.working = True
    assert w.gardens.do("garden", "switch", "Other") == "Wait for the pack to finish."
    assert w.gardens.switch("garden", "Other") == "Wait for the pack to finish."
    w.gardens.working = False
    monkeypatch.setattr(QApplication, "activeModalWidget", staticmethod(lambda: w))  # e.g. Settings is open
    assert w.gardens.do("garden", "switch", "Other") == "Close the open window first."
    w.gardens.hotkey(f"garden:{w.gardens.shelf.find('garden', 'Other').id}")
    assert w.gardens.shelf.garden().name == "Main"


def test_background_work_hands_back_its_result_and_errors(window):
    from sprigcast.app.gardens_menu import _Progress

    assert _Progress(window, "x").run(lambda p: (p(1, 2), 42)[1]) == 42
    with pytest.raises(ValueError):
        _Progress(window, "x").run(lambda p: (_ for _ in ()).throw(ValueError("no")))


def test_missing_files_window_looks_on_a_worker_and_lists_them(tmp_path):
    """Looked for on the window's thread, opening it held the window 110 ms on the PC while live."""
    import time

    from PySide6.QtWidgets import QApplication, QLabel, QWidget

    from sprigcast.app.gardens_menu import MissingFiles

    app = QApplication.instance() or QApplication([])
    col = _starter()
    gone = str(tmp_path / "gone.png")
    col.sources[0].kind = "image"
    col.sources[0].settings = {"path": gone}
    host = QWidget()
    host.collection = col
    box = MissingFiles(host)
    box.looked.result(timeout=10)
    end = time.monotonic() + 5
    names = []
    while "gone.png" not in names and time.monotonic() < end:
        app.processEvents()
        names = [label.text() for label in box.rows.findChildren(QLabel)]
    assert "gone.png" in names and box.look.isVisibleTo(box)


def test_a_backup_is_never_a_garden_and_remove_tidies_up(setup):
    """A garden's .bak copy was listed as a garden of its own ("Gaming 2.bak", PC 2026-11-20); removing a garden
    leaves its .bak, dated copies and bloom pictures behind no more."""
    from datetime import date

    from sprigcast.core import backups
    from sprigcast.core.gardens import Entry

    folder, shelf, col = setup
    other = shelf.new_garden("Other", col)
    file = folder / other.file
    file.write_text(file.read_text(encoding="utf-8"), encoding="utf-8")
    backups.keep(file, date(2026, 11, 19))
    assert backups.last_good(file).exists() and backups.copies(file)
    thumbs = file.parent / "thumbs" / file.stem
    thumbs.mkdir(parents=True)
    (thumbs / "b1.png").write_bytes(b"x")
    # An older version listed the .bak as a garden; it's dropped on the next start, and never added again.
    shelf.index.gardens.append(Entry(id="x.bak", name="Other.bak", file=f"gardens/{backups.last_good(file).name}"))
    shelf.save()
    shelf = Shelf(folder)
    assert [g.name for g in shelf.gardens()] == ["Main", "Other"]
    shelf.remove("garden", other.id)
    assert not backups.last_good(file).exists() and not backups.copies(file) and not thumbs.exists()
    assert list((folder / "removed").glob("*.json"))  # the garden itself is kept


def test_a_question_card_lets_apps_switch_and_a_settings_window_is_named(window, monkeypatch):
    """The "Help improve SprigCast?" card blocked garden.switch from apps (PC test, 2026-11-21); a window that does
    hold the garden is named in the answer."""
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication

    from sprigcast.app import gardens_menu, share_reports
    from sprigcast.app.message import MessageCard

    w = window
    w.gardens.do("garden", "new", "Other")
    seen = {}

    def while_open():
        top = QApplication.activeModalWidget()
        seen["free"] = bool(top is not None and top.property(gardens_menu.FREE_OF_GARDEN))
        seen["switch"] = w.gardens.do("garden", "switch", "Other")
        seen["garden"] = w.gardens.shelf.garden().name
        top.reject()

    QTimer.singleShot(50, while_open)

    class Settings:
        def value(self, key, default=None, type=None):  # noqa: A002
            return default

        def setValue(self, key, value):  # noqa: N802
            pass

    share_reports.maybe_ask(w, 300, Settings())
    assert seen == {"free": True, "switch": None, "garden": "Other"}
    # A pop-up that holds the garden (Settings): refused, and the answer says which one.
    card = MessageCard("Settings", "", w)
    monkeypatch.setattr(QApplication, "activeModalWidget", staticmethod(lambda: card))
    assert w.gardens.do("garden", "switch", "Main") == "Close the open window first (Settings)."
    card.deleteLater()


def test_a_garden_switch_writes_the_garden_out_once(window, monkeypatch):
    """garden.switch wrote the incoming garden out as text four times on the window's thread (one of them
    304 ms on the PC with a big garden, 2026-11-21): now once, for both gardens' files and undo."""
    from sprigcast.core.scene import SceneCollection

    w = window
    w.gardens.do("garden", "new", "Other")
    written = []
    real = SceneCollection.to_text
    monkeypatch.setattr(SceneCollection, "to_text", lambda self: written.append(self) or real(self))
    assert w.gardens.do("garden", "switch", "Other") is None
    assert len(written) == 2  # the garden left (saved) and the one coming in
    assert w._undo_current == real(w.collection) and not w._undo
    import time

    end = time.monotonic() + 5  # (written on a worker: Dew, 0.7 build 11, 1.1 s held on the window's thread)
    while w.scenes_path.read_text(encoding="utf-8") != real(w.collection) and time.monotonic() < end:
        time.sleep(0.02)
    assert w.scenes_path.read_text(encoding="utf-8") == real(w.collection)


def test_the_garden_switched_to_is_written_off_the_windows_thread(window, monkeypatch):
    import threading

    from sprigcast.core import scene

    w = window
    w.gardens.do("garden", "new", "Other")
    threads = []
    real = scene.write_garden
    monkeypatch.setattr(scene, "write_garden", lambda *a: threads.append(threading.current_thread()) or real(*a))
    assert w.gardens.do("garden", "switch", "Other") is None
    import time

    end = time.monotonic() + 5
    while len(threads) < 2 and time.monotonic() < end:
        time.sleep(0.02)
    assert threads[0] is threading.main_thread() and threads[1] is not threading.main_thread()


def test_window_restores_an_earlier_version_of_the_garden(window):
    """Upgrade list Q4: Gardens > Restore Earlier Version puts a saved copy back, and what was there becomes the
    last save (so it can be undone the same way)."""
    from sprigcast.core import backups

    w = window
    w.collection.save(w.scenes_path)
    before = {s.name for s in w.collection.scenes if s.kind == "show"}
    w.collection.scenes[0].name = "Changed Bloom"
    w.collection.save(w.scenes_path)  # the earlier one is now the last good copy
    versions = w.gardens.earlier_versions()
    assert versions and versions[0][0] == backups.last_good(w.scenes_path)
    assert versions[0][1].startswith("Before the last save")
    assert w.gardens.restore_earlier(versions[0][0]) is None
    assert {s.name for s in w.collection.scenes if s.kind == "show"} == before
    assert "Changed Bloom" in backups.last_good(w.scenes_path).read_text(encoding="utf-8")
    w.streaming = object()
    assert "Stop streaming" in w.gardens.restore_earlier(versions[0][0])
    w.streaming = None


def test_gardens_menu_offers_earlier_versions_and_asks_first(window, monkeypatch):
    """Q4 UI: Gardens > Restore Earlier Version lists the copies when it opens, and puts one back only after a Yes."""
    from PySide6.QtWidgets import QMessageBox

    from sprigcast.app import gardens_menu
    from sprigcast.app.menu_look import V1Menu

    w = window
    menu = V1Menu("Gardens")
    w.gardens._build(menu, "garden", w.gardens.shelf.gardens())
    earlier = next(a.menu() for a in menu.actions() if a.menu() is not None and "Earlier" in a.text())
    earlier.aboutToShow.emit()
    assert [a.text() for a in earlier.actions()] == ["No earlier versions yet"] or earlier.actions()
    w.collection.save(w.scenes_path)
    w.collection.scenes[0].name = "Changed Bloom"
    w.collection.save(w.scenes_path)
    earlier.aboutToShow.emit()
    first = earlier.actions()[0]
    assert first.text().startswith("Before the last save") and first.isEnabled()
    answers = [QMessageBox.StandardButton.No, QMessageBox.StandardButton.Yes]
    monkeypatch.setattr(gardens_menu.msgbox, "question", lambda *a, **k: answers.pop(0))
    first.trigger()
    assert any(s.name == "Changed Bloom" for s in w.collection.scenes)  # No: nothing changed
    first.trigger()
    assert not any(s.name == "Changed Bloom" for s in w.collection.scenes)


def test_unmute_named_unmutes_that_sound(window):
    """Q1: Unmute on the "You're Muted" note unmutes the sound it names."""
    mic = next(s for s in window.collection.sources if s.kind == "audio_input")
    mic.settings = {**mic.settings, "muted": True}
    window._unmute_named(mic.name)
    assert not window.collection.source(mic.id).settings.get("muted")


def test_the_chip_opens_the_two_column_panel(tmp_path, monkeypatch):
    """(Petal's Build pop-ups s14, user OK 2026-12-22) Gardens | Paths in one drop-down: a row switches, ✎ renames in
    place, ⋯ holds Duplicate and Remove, and the feet keep New, Import, Missing Files, Set Up, New Path, Import or Export."""
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    import keyring
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    monkeypatch.setattr(keyring, "get_password", lambda *a: None)
    from sprigcast.app import gardens_panel
    from sprigcast.app.main_window import MainWindow
    from sprigcast.app.menu_look import V1Menu
    from sprigcast.core.scene import Canvas, Scene, SceneCollection

    col = SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080)],
                          scenes=[Scene(id="b", name="Main", canvas="horizontal")], active_scenes={"horizontal": "b"})
    w = MainWindow(col, tmp_path / "scenes.json", tmp_path / "plugins")
    try:
        g = w.gardens
        assert g.do("garden", "new", "Cozy Nights") is None
        menu = V1Menu("", w)
        panel = gardens_panel.fill(g, menu)
        names = [r.entry.name for r in panel.rows["garden"]]
        assert "Cozy Nights" in names and [r.current for r in panel.rows["path"]].count(True) == 1
        assert set(panel.foots) == {"new", "import", "missing", "setup", "new_path", "path_io"}
        cozy = next(r for r in panel.rows["garden"] if r.entry.name == "Cozy Nights")
        cozy.start_rename()
        cozy.edit.setText("Cozy Evenings")
        cozy._rename_done()
        assert "Cozy Evenings" in [e.name for e in g.shelf.gardens()] and cozy.name.text() == "Cozy Evenings"
        picked = []
        monkeypatch.setattr(g, "_pick", lambda kind, entry_id: picked.append((kind, entry_id)))
        panel.pick("garden", cozy.entry.id)
        for _ in range(3):
            QApplication.processEvents()
        assert picked == [("garden", cozy.entry.id)]
    finally:
        w.close()


def test_a_garden_whose_leaf_became_a_tool_says_so_and_keeps_a_copy(setup, caplog):
    # (Dew, 0.7 test build 5: a garden changed on opening got no log line and no copy of its own. Critter Faces became
    # a tool on 2026-12-27: its leaves go, what they had is kept for the tool)
    from sprigcast.core.scene import Canvas, Scene, SceneItem, SourceConfig

    folder, shelf, col = setup
    if not any(c.height > c.width for c in col.canvases):
        col.canvases.append(Canvas(id="tall", width=1080, height=1920))
    tall = next(c.id for c in col.canvases if c.height > c.width)
    col.sources.append(SourceConfig(id="faces-1", kind="critter_faces", name="Critter Faces", settings={"filter": "fox"}))
    col.scenes.append(Scene(id="part-f", name="Critter Faces", canvas=tall, kind="part",
                            items=[SceneItem(source="faces-1", scale=0.5625)]))
    entry = shelf.new_garden("Faces", col, copy=shelf.garden())
    file = shelf.garden_file(entry)
    before = file.read_bytes()
    with caplog.at_level("INFO"):
        garden = shelf.load_garden(entry)
    assert not any(s.kind == "critter_faces" for s in garden.sources) and not any(s.id == "part-f" for s in garden.scenes)
    assert garden.retired == {"critter_faces": {"filter": "fox"}}
    assert "now a tool in Tools › Plugins" in caplog.text and "Critter Faces" in caplog.text
    copy = file.with_suffix(".before-tools.bak")
    assert copy.read_bytes() == before
    assert "Faces" in [g.name for g in shelf.gardens()] and len([g for g in shelf.gardens() if "before" in g.name]) == 0

def test_a_garden_with_bloom_folders_opens_as_one_list_and_keeps_a_copy(setup):
    _, shelf, col = setup
    shows = [s for s in col.scenes if s.kind == "show"]
    live = col.add_folder(shows[0].canvas, "Main Scenes")
    shows[0].folder = live.id
    entry = shelf.new_garden("Folders", col)
    path = shelf.garden_file(entry)
    col.save(path)
    garden = shelf.load_garden(entry)
    assert not garden.folders_for(shows[0].canvas) and all(s.folder is None for s in garden.scenes if s.kind == "show")
    assert garden.scene(shows[0].id).show_on_live
    assert path.with_suffix(".before-one-list.bak").exists()


def test_a_garden_switch_says_so_in_the_log(window, caplog):
    """(Dew, overnight 01-02, G25) switching gardens left no line of its own."""
    import logging

    w = window
    w.gardens.do("garden", "new", "Other")
    with caplog.at_level(logging.INFO, logger="sprigcast.app.gardens_menu"):
        assert w.gardens.switch("garden", "Other") is None
    assert w.gardens.shelf.garden().name == "Other"
    assert "gardens: switched to garden " in caplog.text and " ms" in caplog.text
    assert "Other" not in [r.getMessage() for r in caplog.records if "switched to garden" in r.getMessage()][0]
