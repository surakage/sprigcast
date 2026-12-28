import os

import pytest

from sprigcast.core.scene import FOLDER_COLOURS, Canvas, Scene, SceneCollection


def _collection():
    return SceneCollection(
        canvases=[Canvas(id="horizontal", width=1920, height=1080), Canvas(id="vertical", width=1080, height=1920)],
        scenes=[
            Scene(id="h1", name="Starting Soon", canvas="horizontal"),
            Scene(id="h2", name="Gameplay", canvas="horizontal"),
            Scene(id="h3", name="Alerts", canvas="horizontal"),
            Scene(id="v1", name="Starting Soon", canvas="vertical", linked_to="h1"),
        ],
        active_scenes={"horizontal": "h1", "vertical": "v1"},
    )


def test_folders_group_shows_and_survive_a_round_trip():
    col = _collection()
    main = col.add_folder("horizontal", "Main Scenes")
    browser = col.add_folder("horizontal", "Browser Scenes")
    assert (main.colour, browser.colour) == FOLDER_COLOURS[:2]  # each new folder gets the next colour
    col.scene("h1").folder = main.id
    col.scene("h2").folder = main.id
    col.scene("h3").folder = browser.id
    groups = col.grouped_scenes("horizontal")
    assert [(f.name if f else None, [s.id for s in shows]) for f, shows in groups] == [
        (None, []), ("Main Scenes", ["h1", "h2"]), ("Browser Scenes", ["h3"])]
    assert col.grouped_scenes("vertical") == [(None, [col.scene("v1")])]
    again = SceneCollection.from_json(col.model_dump_json())
    assert again.scene("h3").folder == browser.id and again.folder(main.id).name == "Main Scenes"
    col.remove_folder(main.id)
    assert col.scene("h1").folder is None and col.scene("h2").folder is None  # shows stay, listed loose
    assert [f.id for f in col.folders] == [browser.id]


def test_a_folder_on_another_canvas_or_missing_is_ignored():
    data = _collection().model_dump()
    data["folders"] = [{"id": "folder-1", "name": "Main", "canvas": "horizontal"}]
    data["scenes"][3]["folder"] = "folder-1"  # the vertical scene can't sit in a horizontal folder
    data["scenes"][0]["folder"] = "gone"
    col = SceneCollection.model_validate(data)
    assert col.scene("v1").folder is None and col.scene("h1").folder is None


def test_live_lists_only_live_folders():
    col = _collection()
    main = col.add_folder("horizontal", "Main Scenes")
    other = col.add_folder("horizontal", "Browser Scenes")
    assert main.live and not other.live  # only the first folder starts as Live
    col.scene("h1").folder = main.id
    col.scene("h3").folder = other.id
    assert [(f.id, [s.id for s in shows]) for f, shows in col.live_scenes("horizontal")] == [(main.id, ["h1"])]
    col.scene("h2").folder = main.id  # adding a bloom to Main Scenes makes it a Live button
    assert [s.id for s in col.live_scenes("horizontal")[0][1]] == ["h1", "h2"]
    other.live = True
    assert [f.id for f, _ in col.live_scenes("horizontal")] == [main.id, other.id]


def test_folder_colour_row_picks_a_colour():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6.QtWidgets")
    from PySide6.QtCore import QPointF, QEvent, Qt
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtWidgets import QApplication, QMenu

    QApplication.instance() or QApplication([])
    from sprigcast.app.card import ColourRow, colour_row
    from sprigcast.core.scene import FOLDER_COLOURS

    picked = []
    menu = QMenu()
    action = colour_row(menu, FOLDER_COLOURS[0], picked.append)
    row = action.defaultWidget()
    assert isinstance(row, ColourRow) and row.current == FOLDER_COLOURS[0]
    centre = row._rect(2).center()
    row.mouseReleaseEvent(QMouseEvent(QEvent.Type.MouseButtonRelease, QPointF(centre), QPointF(centre),
                                      Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton,
                                      Qt.KeyboardModifier.NoModifier))
    assert picked == [FOLDER_COLOURS[2]] and row.current == FOLDER_COLOURS[2]


def test_bloom_folders_become_one_list_in_their_order_with_show_on_live():
    col = _collection()
    main = col.add_folder("horizontal", "Main Scenes")  # the first one is the Live folder
    other = col.add_folder("horizontal", "Browser Scenes")
    sprigs = col.add_folder("horizontal", "Overlays", holds="part")
    col.scene("h1").folder = other.id
    col.scene("h3").folder = main.id
    # shown today: h2 (loose), then Main Scenes (h3), then Browser Scenes (h1); Live lists only h3
    assert col.flatten_bloom_folders() == 2
    assert [s.id for s in col.scenes_for("horizontal")] == ["h2", "h3", "h1"]
    assert [s.id for s in col.scenes_for("horizontal") if s.show_on_live] == ["h3"]
    assert col.scene("v1").show_on_live  # no Live folder on vertical: Live listed every bloom there
    assert [f.id for f in col.folders] == [sprigs.id]  # sprig folders stay
    assert all(s.folder is None for s in col.scenes)
    assert [[s.id for s in shows] for _, shows in col.live_scenes("horizontal")] == [["h3"]]
    assert col.flatten_bloom_folders() == 0  # once
    again = SceneCollection.from_json(col.model_dump_json())
    assert not again.scene("h2").show_on_live and again.scene("h3").show_on_live
    for s in col.scenes_for("horizontal"):
        s.show_on_live = False
    assert [[s.id for s in shows] for _, shows in col.live_scenes("horizontal")] == [["h2", "h3", "h1"]]  # never empty
