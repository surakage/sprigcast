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


def test_a_bloom_folder_never_hides_a_bloom_from_live():
    """(user 2026-12-29 "my blooms are missing on live tab") Co-Stream or Get Started adds a Main Scenes folder."""
    col = _collection()
    before = [s.id for s in col.scenes_for("horizontal")]
    col.scene("h1").folder = col.add_folder("horizontal", "Main Scenes").id
    assert [[s.id for s in shows] for _f, shows in col.live_scenes("horizontal")] == [before]
    col.scene("h2").show_on_live = False  # switched off by hand: stays off, in and after a folder
    col.flatten_bloom_folders()
    assert not col.scene("h2").show_on_live and col.scene("h3").show_on_live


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
    main = col.add_folder("horizontal", "Main Scenes")
    other = col.add_folder("horizontal", "Browser Scenes")
    sprigs = col.add_folder("horizontal", "Overlays", holds="part")
    col.scene("h1").folder = other.id
    col.scene("h3").folder = main.id
    # shown today: h2 (loose), then Main Scenes (h3), then Browser Scenes (h1)
    assert col.flatten_bloom_folders() == 2
    assert [s.id for s in col.scenes_for("horizontal")] == ["h2", "h3", "h1"]
    assert [s.id for s in col.scenes_for("horizontal") if s.show_on_live] == ["h2", "h3", "h1"]  # none leaves Live
    assert col.scene("v1").show_on_live
    assert [f.id for f in col.folders] == [sprigs.id]  # sprig folders stay
    assert all(s.folder is None for s in col.scenes)
    assert [[s.id for s in shows] for _, shows in col.live_scenes("horizontal")] == [["h2", "h3", "h1"]]
    assert col.flatten_bloom_folders() == 0  # once
    again = SceneCollection.from_json(col.model_dump_json())
    assert again.scene("h2").show_on_live and again.scene("h3").show_on_live
    for s in col.scenes_for("horizontal"):
        s.show_on_live = False
    assert [[s.id for s in shows] for _, shows in col.live_scenes("horizontal")] == [["h2", "h3", "h1"]]  # never empty
