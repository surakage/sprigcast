"""(Petal's Build pop-ups, user OK 2026-12-22) Add a Leaf: the + beside Leaves while a sprig is open."""

import os

import pytest

from sprigcast.core.scene import Canvas, Scene, SceneCollection, SceneFolder, SceneItem, SourceConfig


def _collection():
    S = SourceConfig
    return SceneCollection(
        canvases=[Canvas(id="horizontal", width=1920, height=1080)],
        sources=[S(id="cam", kind="camera", name="Face Cam", settings={}), S(id="game", kind="game_capture", name="Game", settings={}),
                 S(id="al", kind="color", name="Alerts Box", settings={}), S(id="pa", kind="scene", name="Alerts", settings={"scene": "alerts"}),
                 S(id="sx", kind="text", name="Handle", settings={}), S(id="ps", kind="scene", name="Socials", settings={"scene": "soc"}),
                 S(id="mic", kind="audio_input", name="Mic", settings={})],
        scenes=[Scene(id="b1", name="Gaming", canvas="horizontal", items=[SceneItem(source="cam"), SceneItem(source="pa")]),
                Scene(id="gp", name="Gameplay", canvas="horizontal", kind="part", items=[SceneItem(source="game")]),
                Scene(id="alerts", name="Alerts", canvas="horizontal", kind="part", folder="fp", items=[SceneItem(source="al")]),
                Scene(id="soc", name="Socials", canvas="horizontal", kind="part", items=[SceneItem(source="sx")])],
        folders=[SceneFolder(id="fp", name="Plugins", canvas="horizontal", holds="part")],
        active_scenes={"horizontal": "b1"},
    )


@pytest.fixture
def window(tmp_path, monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    import keyring
    from PySide6.QtCore import QCoreApplication, QSettings
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    monkeypatch.setattr(keyring, "get_password", lambda *a: None)
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName("add-leaf")
    QSettings().clear()
    from sprigcast.app.main_window import MainWindow

    w = MainWindow(_collection(), tmp_path / "scenes.json")
    w.selected_scene_id = "gp"
    yield w
    w.close()
    QSettings().clear()


def test_plugin_sprigs_and_what_can_be_used_again(window):
    from sprigcast.app import add_leaf

    plugins, again = add_leaf.offers(window)
    assert [(c.what, c.id) for c in plugins] == [("sprig", "alerts")]
    # other sprigs, then leaves from elsewhere; never this sprig's own, a plugin's leaves, or a sound
    assert [(c.what, c.id) for c in again] == [("sprig", "soc"), ("leaf", "cam"), ("leaf", "sx")]


def test_the_plus_opens_the_sheet_in_a_sprig_and_the_menu_in_a_bloom(window, monkeypatch):
    from PySide6.QtWidgets import QApplication

    from sprigcast.app import add_leaf

    asked = []
    monkeypatch.setattr(add_leaf, "ask", lambda w: asked.append(w) or add_leaf.Picked(kind=add_leaf.SHOW_ME[0]))
    added = []
    monkeypatch.setattr(window, "_add_new", lambda kind, label: added.append((kind, label)))
    window.add_button.pressed.emit()
    assert window.add_button.menu() is None  # Qt's own press opens nothing
    for _ in range(3):
        QApplication.processEvents()
    assert asked == [window] and added == [("camera:camera", "Camera")]
    window.selected_scene_id = "b1"
    window.add_button.pressed.emit()
    assert window.add_button.menu() is window.add_source_menu and window.add_source_menu.actions()


def test_a_chip_nests_its_sprig_or_shares_its_leaf(window, monkeypatch):
    from sprigcast.app import add_leaf

    picks = iter([add_leaf.Picked(chip=add_leaf.Chip("sprig", "soc", "Socials", "sprig")),
                  add_leaf.Picked(chip=add_leaf.Chip("leaf", "cam", "Face Cam", "camera"))])
    monkeypatch.setattr(add_leaf, "ask", lambda w: next(picks))
    window.open_add_leaf()
    window.open_add_leaf()
    sprig = window.collection.scene("gp")
    sources = [i.source for i in sprig.items]
    assert "cam" in sources and any(window.collection.part_of(window.collection.source(s)) is not None
                                    and window.collection.part_of(window.collection.source(s)).id == "soc" for s in sources)


def test_the_sheet_picks_finds_and_names_phones(window):
    from sprigcast.app import add_leaf

    plugins, again = add_leaf.offers(window)
    sheet = add_leaf.AddLeafSheet(window, "Gameplay", plugins=plugins, again=again)
    try:
        # (Dew, build 18, G3) nothing picked at first, so Enter adds nothing (Camera came picked and opened a camera)
        assert len(sheet.tiles) == 12 and sheet.current() is None and not sheet.add.isEnabled()
        assert sheet.sum.text() == "Pick what to add."
        sheet.tiles["browser:phone"].click()
        assert sheet.phone_row.isVisibleTo(sheet) and sheet.add.text() == "Add Phone"
        sheet.phone.buttons["android_screen"].click()
        sheet.add_picked()
        assert add_leaf.label_of(sheet.picked) == ("android_screen", "Phone Screen (USB)")
        sheet.find.setText("pict")
        assert [k for k, t in sheet.tiles.items() if t.isEnabled()] == ["image"] and sheet.current().kind.key == "image"
        sheet.find.setText("zzz")
        assert sheet.current() is None and not sheet.add.isEnabled()
    finally:
        sheet.deleteLater()


def test_one_pick_across_capture_and_decorate(window):
    """(Lichen, 0.7-3 Linux) with Camera picked, a click or double click on a Decorate tile added a Camera: each
    card's tiles were only exclusive among themselves."""
    from sprigcast.app import add_leaf

    plugins, again = add_leaf.offers(window)
    sheet = add_leaf.AddLeafSheet(window, "Gameplay", plugins=plugins, again=again)
    try:
        sheet.tiles["camera:camera"].click()
        camera = sheet.current()
        assert camera.kind.key == "camera:camera"
        sheet.tiles["text"].click()
        assert not camera.isChecked() and sheet.current().kind.key == "text" and sheet.add.text() == "Add Text"
        sheet.tiles["image"].mouseDoubleClickEvent(None)  # (not QTest.mouseDClick: it leaves the button held)
        assert add_leaf.label_of(sheet.picked)[0] == "image"
    finally:
        sheet.deleteLater()


def test_chips_keep_to_one_line_and_the_rest_go_under_more(window):
    from PySide6.QtWidgets import QApplication

    from sprigcast.app import add_leaf

    chips = [add_leaf.Chip("leaf", f"l{i}", f"Leaf Number {i}", "text") for i in range(12)]
    line = add_leaf.ChipLine(chips, "None", lambda c: None)
    line.resize(500, 38)
    line.show()
    QApplication.processEvents()
    shown = [c for b, c in line.buttons if b.isVisibleTo(line)]
    assert 0 < len(shown) < 12 and len(shown) + len(line.rest) == 12
    assert line.more.isVisibleTo(line) and line.more.text() == f"+{len(line.rest)} More"
    line.close()


def test_a_plugin_sprig_in_no_bloom_can_be_deleted(window, monkeypatch):
    """(Dew, build 11) Pond Cast taken off every bloom had no bin anywhere."""
    from PySide6.QtWidgets import QMessageBox, QToolButton

    from sprigcast.app import add_leaf, modal
    from sprigcast.app import message as msgbox

    col = window.collection
    assert [c.id for c in add_leaf.loose_sprigs(window)] == ["soc"]  # Alerts is in Gaming
    next(s for s in col.scenes if s.id == "b1").items.pop()
    assert [c.id for c in add_leaf.loose_sprigs(window)] == ["alerts", "soc"]
    monkeypatch.setattr(msgbox, "question", lambda *a, **k: QMessageBox.StandardButton.Yes)
    said = []

    def look(sheet):
        plugins, _again, loose = sheet.lines
        said.append(plugins.none.text())
        assert not plugins.buttons and [c.id for _b, c in loose.buttons] == ["alerts", "soc"]
        loose.buttons[0][0].findChild(QToolButton, "chipBin").click()
        return False

    monkeypatch.setattr(modal, "modal", look)
    add_leaf.ask(window)
    assert said == ["No Others to Add"]  # (not "No Plugin Sprigs Yet": the garden has one)
    assert "alerts" not in {s.id for s in col.scenes} and "al" not in {c.id for c in col.sources}


def test_a_sprig_in_no_bloom_is_picked_first_then_added(window, monkeypatch):
    """(Dew G22: one click put it in at once, and a near miss added the wrong one) click picks it, Add puts it in;
    a tile picked after lets it go."""
    from sprigcast.app import add_leaf, modal

    seen = {}

    def look(sheet):
        _plugins, _again, loose = sheet.lines
        button, chip = loose.buttons[0]
        button.click()
        seen["picked"] = sheet.picked
        seen["add"] = sheet.add.text()
        assert button.isChecked() and sheet.add.isEnabled()
        tile = next(iter(sheet.tiles.values()))
        tile.click()
        assert not button.isChecked() and sheet._chip_picked is None
        button.click()
        sheet.add_picked()
        seen["chip"] = sheet.picked.chip.id if sheet.picked and sheet.picked.chip else None
        return False

    monkeypatch.setattr(modal, "modal", look)
    add_leaf.ask(window)
    assert seen["picked"].chip is None and seen["add"].endswith(add_leaf.loose_sprigs(window)[0].name)
    assert seen["chip"] == "soc"
