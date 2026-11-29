"""Rename in place (user 2026-11-28): blooms and sprigs on a double-click, leaves with F2 or a slow second click,
Enter saves, Esc keeps the old name, the pop-up only when the row isn't on screen."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")

from sprigcast.core.scene import Canvas, Scene, SceneCollection, SceneItem, SourceConfig  # noqa: E402


def _collection():
    return SceneCollection(
        canvases=[Canvas(id="horizontal", width=1920, height=1080), Canvas(id="vertical", width=1080, height=1920)],
        sources=[SourceConfig(id="bg", kind="color", name="Moss", settings={"color": "#00ff00"}),
                 SourceConfig(id="cam", kind="color", name="Camera", settings={"color": "#336655"})],
        scenes=[Scene(id="h1", name="Main", canvas="horizontal", items=[SceneItem(source="bg"), SceneItem(source="cam")]),
                Scene(id="v1", name="Main (vertical)", canvas="vertical", linked_to="h1")],
        active_scenes={"horizontal": "h1", "vertical": "v1"},
    )


@pytest.fixture
def window(tmp_path, monkeypatch):
    import keyring
    from PySide6.QtCore import QCoreApplication, QSettings
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(keyring, "get_password", lambda svc, ref: None)
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName("RenameInPlace")
    QSettings().clear()
    from sprigcast.app import card as popups
    from sprigcast.app.main_window import MainWindow

    asked = []
    monkeypatch.setattr(popups, "ask_text", lambda *a, **k: (asked.append(a), ("", False))[1])
    col = _collection()
    w = MainWindow(col, tmp_path / "scenes.json")
    w.resize(1440, 900)
    w.show()
    w._set_mode("build")
    _pump(app)
    yield app, w, col, asked
    w.close()
    QSettings().clear()


def _pump(app, n=8):
    for _ in range(n):
        app.processEvents()


def _box(view):
    from sprigcast.app.inline_rename import InlineRename

    boxes = [b for b in view.viewport().findChildren(InlineRename) if not b.done]
    return boxes[0] if boxes else None


def _type(app, box, text, key):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    box.selectAll()
    QTest.keyClicks(box, text)
    QTest.keyClick(box, key)
    _pump(app)


def test_a_bloom_renames_in_place_on_a_double_click(window):
    from PySide6.QtCore import Qt

    app, w, col, asked = window
    row = w._library_row("scene", "h1")
    assert row is not None
    w.scene_tree.rename_asked.emit(row)  # what a double-click on the row sends
    _pump(app)
    box = _box(w.scene_tree)
    assert box is not None and box.text() == "Main" and box.maxLength() == 200
    assert w.scene_tree.name_rect(row).contains(box.geometry().center())
    _type(app, box, "Just chatting", Qt.Key.Key_Return)
    assert col.scene("h1").name == "Just chatting" and not asked  # no pop-up


def test_escape_keeps_the_old_name(window):
    from PySide6.QtCore import Qt

    app, w, col, asked = window
    w._rename_bloom("h1")
    _pump(app)
    _type(app, _box(w.scene_tree), "Nope", Qt.Key.Key_Escape)
    assert col.scene("h1").name == "Main" and _box(w.scene_tree) is None


def test_a_leaf_renames_in_place_with_f2_and_a_slow_click(window):
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest

    app, w, col, asked = window
    w.source_list.setCurrentRow(0)
    _pump(app)
    w._rename_item()
    _pump(app)
    box = _box(w.source_list)
    assert box is not None
    picked = w._item().source
    _type(app, box, "Face cam", Qt.Key.Key_Enter)
    assert col.source(picked).name == "Face cam" and not asked
    # A slow second click on the picked row's name: renamed after the double-click time, never sooner.
    rect = w.source_list.name_rect(w.source_list.currentRow())
    QTest.mouseClick(w.source_list.viewport(), Qt.MouseButton.LeftButton, pos=QPoint(rect.x() + 20, rect.center().y()))
    _pump(app)
    assert _box(w.source_list) is None
    QTest.qWait(app.doubleClickInterval() + 150)
    _pump(app)
    assert _box(w.source_list) is not None
    _box(w.source_list).finish(False)


def test_a_double_click_on_a_leaf_never_renames_it(window, monkeypatch):
    """A leaf's double-click opens its settings (user 2026-11-28), so a double-click on the picked row's name
    must not also start a rename once the double-click time has passed."""
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest

    app, w, col, asked = window
    monkeypatch.setattr(w, "_edit_source_settings", lambda *a: None)  # its settings pop-up would wait for a click
    w.source_list.setCurrentRow(0)
    _pump(app)
    at = QPoint(w.source_list.name_rect(0).x() + 20, w.source_list.name_rect(0).center().y())
    QTest.mouseClick(w.source_list.viewport(), Qt.MouseButton.LeftButton, pos=at)
    QTest.mouseDClick(w.source_list.viewport(), Qt.MouseButton.LeftButton, pos=at)
    QTest.qWait(app.doubleClickInterval() + 150)
    _pump(app)
    assert _box(w.source_list) is None
