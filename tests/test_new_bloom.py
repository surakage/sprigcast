"""New Bloom's sheet (0.7): the bloom, its sprig and its leaves made in one go, from the devices that are there."""

import pytest

pytest.importorskip("PySide6")

from sprigcast.app import new_bloom as nb  # noqa: E402
from sprigcast.core.scene import PART_KIND, Canvas, Scene, SceneCollection, SourceConfig  # noqa: E402
from sprigcast.sources.camera import CameraDevice  # noqa: E402
from sprigcast.sources.win32_enum import MonitorInfo  # noqa: E402

H, V = "horizontal", "vertical"
CAM, CARD = CameraDevice(0, "Logitech C920", "cam"), CameraDevice(1, "Elgato HD60 X", "card")
SCREEN = MonitorInfo(index=1, name="1", width=2560, height=1440, primary=True, x=0, y=0)
FOUND = nb.Found([CameraDevice(2, "OBS Virtual Camera", ""), CARD, CAM], [SCREEN])


@pytest.fixture
def qapp():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def _collection(vertical=True):
    return SceneCollection(canvases=[Canvas(id=H, width=1920, height=1080), Canvas(id=V, width=1080, height=1920, enabled=vertical)],
                           scenes=[Scene(id="b", name="Main", canvas=H)], active_scenes={H: "b"})


def _settings(device):
    return {"name": device.name, "path": device.path, "width": 1280, "height": 720}


def _window(tmp_path, monkeypatch, col):
    import keyring
    from PySide6.QtCore import QCoreApplication, QSettings

    monkeypatch.setattr(keyring, "get_password", lambda *a: None)
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName("NewBloomTest")
    QSettings().clear()
    from sprigcast.app.main_window import MainWindow

    w = MainWindow(col, tmp_path / "s.json", tmp_path / "plugins")
    monkeypatch.setattr(w, "_device_source_settings", _settings)
    return w


def _kinds(col, layout):
    return [col.source(i.source).kind for i in layout.items]


def test_the_likeliest_device_comes_first():
    col = _collection()
    picks = nb.picks_for(col, FOUND)
    assert [p.name for p in picks["camera"]] == ["Logitech C920", "OBS Virtual Camera"]  # a real one before a virtual one
    assert picks["game"][0].name == "Elgato HD60 X"
    assert picks["screen"][0].device is SCREEN
    second = CameraDevice(3, "Desk Cam", "desk")
    col.sources.append(SourceConfig(id="c", kind="camera", name="Desk", settings={"name": "Desk Cam", "path": "desk"}))
    assert nb.picks_for(col, nb.Found([CAM, second]))["camera"][0].name == "Desk Cam"  # the garden's own before that


def test_gameplay_lays_out_both_canvases_and_uses_a_device_once():
    col = _collection()
    twins = [Scene(id="g", name="Gameplay", canvas=H), Scene(id="gv", name="Gameplay (Vertical)", canvas=V, linked_to="g")]
    col.scenes += twins
    parts = {"camera": nb.Pick(CAM.name, CAM), "game": nb.Pick(CARD.name, CARD), "chat": None}
    choice = nb.Choice("Gameplay", [H, V], "gameplay", parts)
    made = nb.make_leaves(col, twins[0], choice, _settings)
    assert sorted(c.kind for c in made) == ["camera", "camera", "chat", "color"]  # (the background is the tall one's)
    sprig = col.bloom_sprig(twins[0])
    assert sprig.name == "Gameplay" and all(col.source(i.source).kind == PART_KIND for b in twins for i in b.items)
    wide, tall = col.shape_for(sprig, H), col.shape_for(sprig, V)
    assert _kinds(col, wide) == ["camera", "camera", "chat"] and _kinds(col, tall) == ["color", "camera", "camera", "chat"]
    game, cam, _chat = wide.items
    assert col.source(game.source).name == "Capture Card"
    assert game.drawn_size((1280, 720)) == (1920, 1080)  # the game fills it, the camera's in the corner
    x, y, (w, h) = cam.x, cam.y, cam.drawn_size((1280, 720))
    assert x > 1300 and y > 700 and x + w <= 1920 and y + h <= 1080
    again = [Scene(id="k", name="Talk", canvas=H)]
    col.scenes += again
    new = nb.make_leaves(col, again[0], nb.Choice("Talk", [H], "chatting", {"camera": parts["camera"], "chat": None}), _settings)
    assert new == []  # the same camera and chat, never a second copy


@pytest.mark.parametrize("template", [t.key for t in nb.TEMPLATES])
@pytest.mark.parametrize("tall", [False, True])
def test_every_picture_stays_on_the_canvas(template, tall):
    import itertools

    keys = ("camera", "game", "screen", "chat")
    for n in range(5):
        for on in itertools.combinations(keys, n):
            placed = nb.boxes(template, set(on), tall)
            assert {part for part, _box in placed} == set(on)
            assert all(x >= 0 and y >= 0 and x + w <= 1.0001 and y + h <= 1.0001 for _p, (x, y, w, h) in placed)
            main = nb.main_part(template, set(on))
            assert main is None or placed[0][0] == main  # what fills it is at the back


def test_a_game_with_no_size_yet_gets_a_box_it_fills(qapp, tmp_path, monkeypatch):
    col = _collection()
    w = _window(tmp_path, monkeypatch, col)
    try:
        bloom = w.make_bloom(nb.Choice("Play", [H], "gameplay", {"game": nb.Pick("Any Full-Screen Game")}))
        item = col.bloom_sprig(bloom).items[0]
        assert item.bounds == "fill" and item.bounds_size == (1920, 1080)
        assert w._scene() is bloom and w.last_bloom_id == bloom.id
        assert any(c.kind == "app_audio" and c.settings.get("capture_of") == item.source for c in col.sources)
        w.undo()
        assert [s.name for s in col.scenes if s.kind == "show"] == ["Main"]  # one step undoes it all
    finally:
        w.close()


def test_only_vertical_turns_that_canvas_on_and_links_by_name(qapp, tmp_path, monkeypatch):
    col = _collection(vertical=False)
    w = _window(tmp_path, monkeypatch, col)
    try:
        bloom = w.make_bloom(nb.Choice("Main", [V], "blank", {"screen": nb.Pick("Screen 1", SCREEN)}))
        assert col.canvas(V).enabled and w.build_canvas == V and w._scene() is bloom
        assert bloom.canvas == V and bloom.linked_to == "b"  # it switches with the Horizontal one of that name
        assert col.scene("b").items == []  # nothing was put in the bloom that was there
        assert _kinds(col, col.bloom_sprig(bloom)) == ["display_capture"]
    finally:
        w.close()


def test_a_plugin_is_added_from_the_store_and_its_sprig_shared(qapp, tmp_path, monkeypatch):
    col = _collection()
    w = _window(tmp_path, monkeypatch, col)
    try:
        first = w.make_bloom(nb.Choice("One", [H, V], "starting", {"alerts": None}))
        second = w.make_bloom(nb.Choice("Two", [H, V], "brb", {"alerts": None}))
        assert (tmp_path / "plugins" / "alerts.py").exists()
        assert sum(c.kind == "alerts" and not c.settings.get("follows") for c in col.sources) == 1
        shown = [{col.part_of(col.source(i.source)).name for i in b.items} for bloom in (first, second)
                 for b in col.linked_with(bloom.id)]
        assert all("Alerts" in names and len(names) == 2 for names in shown) and len(shown) == 4
        part = next(p for p in col.parts() if p.name == "Alerts")
        assert part.folder == col.plugins_folder().id
    finally:
        w.close()


def test_the_sheet_follows_the_picked_start_until_you_choose(qapp, monkeypatch):
    monkeypatch.setattr(nb, "plugin_line", lambda kind, folder: ("Shown", "", True))
    sheet = nb.NewBloomSheet(None, _collection(), H, find=lambda: FOUND)
    try:
        assert sheet.canvas.value() == "both" and sheet.canvases() == [H, V]
        sheet.fill(FOUND)
        on = lambda: {k for k, r in sheet.rows.items() if r.switch.isChecked()}  # noqa: E731
        assert sheet.name.text() == "Gameplay" and on() == {"camera", "game", "chat", "alerts"}
        sheet.start_from("starting")
        assert sheet.name.text() == "Starting Soon" and on() == {"alerts"}
        sheet.rows["screen"].switch.click()  # yours: stays on whatever you start from
        sheet.name.setText("My Show")
        sheet._typed("My Show")
        sheet.start_from("chatting")
        assert sheet.name.text() == "My Show" and on() == {"camera", "chat", "alerts", "screen"}
        choice = sheet.choice()
        assert choice.template == "chatting" and choice.parts["camera"].device is CAM and choice.parts["screen"].device is SCREEN
        sheet.name.setText("  ")
        assert not sheet.create.isEnabled()
    finally:
        sheet.deleteLater()


def test_with_no_devices_their_switches_are_off(qapp, monkeypatch):
    monkeypatch.setattr(nb.systems, "has", lambda what: False)
    sheet = nb.NewBloomSheet(None, _collection(vertical=False), H, can_turn_on=False, find=nb.Found)
    try:
        assert sheet.canvas is None and sheet.canvases() == [H]  # one canvas, and live: nothing to pick
        sheet.fill(nb.Found())
        for key in ("camera", "game", "screen"):
            assert not sheet.rows[key].switch.isEnabled() and not sheet.rows[key].switch.isChecked()
        assert sheet.rows["camera"].detail.text() == "No Camera Found"
    finally:
        sheet.deleteLater()


def test_the_folder_sits_on_the_name_line_and_the_bloom_goes_in_it(qapp, tmp_path, monkeypatch):
    from sprigcast.core.scene import SceneFolder

    col = _collection()
    col.folders = [SceneFolder(id="fh", name="Main Blooms", canvas=H), SceneFolder(id="fv", name="Main Blooms", canvas=V),
                   SceneFolder(id="fo", name="Other", canvas=H)]
    sheet = nb.NewBloomSheet(None, col, H, find=lambda: FOUND, folder="fo")
    assert sheet.folder.text() == "Other" and sheet.choice().folder == "Other"
    sheet.folder.menu().actions()[0].trigger()
    assert sheet.choice().folder == "Main Blooms" and "Horizontal and Vertical" in sheet.sum.text()
    sheet.canvas.buttons[H].click()
    assert sheet.sum.text().startswith("Shows Horizontal only.")
    menu = sheet.folder.menu()
    assert [a.text() for a in menu.actions() if a.text()] == ["Main Blooms", "Other", "No Folder", "New Folder…"]
    from sprigcast.app.menu_look import TICKED

    assert [a.text() for a in menu.actions() if a.property(TICKED)] == ["Main Blooms"]  # its ✓ at the right
    from sprigcast.app import card as popups

    monkeypatch.setattr(popups, "ask_text", lambda *a, **k: ("Late Night", True))
    menu.actions()[-1].trigger()
    assert sheet.choice().folder == "Late Night" and sheet.folder.text() == "Late Night"
    w = _window(tmp_path, monkeypatch, col)
    try:
        bloom = w.make_bloom(nb.Choice("Gaming", [H, V], "blank", {}, "Main Blooms"))
        assert {s.folder for s in col.linked_with(bloom.id)} == {"fh", "fv"}
        none = w.make_bloom(nb.Choice("Loose", [H], "blank", {}, None))
        assert none.folder is None
        late = w.make_bloom(nb.Choice("Late", [H, V], "blank", {}, "Late Night"))  # New Folder… made by Create
        made = {f.canvas: f.id for f in col.folders if f.name == "Late Night"}
        assert set(made) == {H, V} and {s.canvas: s.folder for s in col.linked_with(late.id)} == made
    finally:
        w.close()
