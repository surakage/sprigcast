import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")
from PySide6.QtCore import QCoreApplication, QPointF, QSettings, Qt  # noqa: E402
from PySide6.QtWidgets import QApplication, QMenu  # noqa: E402

from sprigcast.core.scene import Canvas, Output, Scene, SceneCollection, SceneItem, SourceConfig  # noqa: E402


@pytest.fixture
def app():
    return QApplication.instance() or QApplication([])


def _texts(menu: QMenu) -> list[str]:
    return [a.text() for a in menu.actions() if not a.isSeparator()]


def _collection():
    return SceneCollection(
        canvases=[Canvas(id="horizontal", width=1920, height=1080)],
        sources=[SourceConfig(id="bg", kind="color", name="Background")],
        scenes=[Scene(id="h1", name="Main", canvas="horizontal", items=[SceneItem(source="bg")]),
                Scene(id="h2", name="BRB", canvas="horizontal")],
        active_scenes={"horizontal": "h1"},
        outputs=[Output(id="tw", type="stream", service="twitch", canvas="horizontal", key_ref="k/tw")],
    )


def test_right_click_in_a_preview_selects_and_asks_for_a_menu(app):
    from PySide6.QtGui import QMouseEvent

    from sprigcast.app.preview import Preview

    preview = Preview("horizontal", "Horizontal", (1920, 1080))
    preview.resize(984, 564)
    preview.scene = Scene(id="h1", name="Main", canvas="horizontal", items=[SceneItem(source="bg")])
    preview.sizes = {"bg": (1920, 1080)}
    selected, menus = [], []
    preview.selected.connect(lambda cid, i: selected.append(i))
    preview.menu_requested.connect(lambda cid, i, where: menus.append(i))
    inside = preview.to_widget(100, 100)
    event = QMouseEvent(QMouseEvent.Type.MouseButtonPress, QPointF(inside.x(), inside.y()), QPointF(0, 0),
                        Qt.MouseButton.RightButton, Qt.MouseButton.RightButton, Qt.KeyboardModifier.NoModifier)
    preview.mousePressEvent(event)
    assert selected == [0] and menus == [0] and preview._drag is None  # selected, nothing dragged
    preview.editable = False  # Live mode: previews only show, and right-click offers projectors
    preview.mousePressEvent(event)
    assert menus == [0, -1] and selected == [0]


def test_live_scene_and_destination_menus(app):
    from sprigcast.app.live_panel import LivePanel

    shown, edited = [], []
    panel = LivePanel(shown.append, on_edit=edited.append)
    added = []
    panel.on_project = lambda menu, sid: added.append(sid)
    assert _texts(panel.scene_menu("h2")) == [] and added == ["h2"]  # the window adds the Live options
    assert shown == [] and edited == []  # a click puts a bloom on air; editing is Build's job


def test_main_window_menus(app, tmp_path, monkeypatch):
    import keyring

    monkeypatch.setattr(keyring, "get_password", lambda svc, ref: None)
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName("RightClickTest")
    QSettings().clear()
    from sprigcast.app.main_window import MainWindow

    w = MainWindow(_collection(), tmp_path / "scenes.json")
    try:
        w._on_preview_selected("horizontal", 0)
        on_item = _texts(w._preview_menu("horizontal", 0))
        assert "Settings…" in on_item and "Remove" in on_item and "Transform" in on_item
        # most used first, Remove last (user, 2026-11-20); no Barrel roll entry (it's a filter)
        assert on_item.index("Settings…") < on_item.index("Transform") < on_item.index("Order") \
            < on_item.index("Hide") < on_item.index("Projector") < on_item.index("Remove")
        assert on_item[-1] == "Remove"
        # no filters or effects listed: Filters… shows them (user, 2026-11-20)
        assert not {"Shape", "Color Look"} & set(on_item)
        assert not any(t.startswith(("Barrel Roll", "Pixelate", "Black Out", "Freeze")) for t in on_item)
        menu = w._preview_menu("horizontal", 0)
        size_menu = next(a.menu() for a in menu.actions() if a.text() == "Transform")
        fit = next(a for a in size_menu.actions() if a.text() == "Fit to Canvas")
        assert fit.shortcut().toString() == "Ctrl+F"  # the shortcut shows in the menu
        assert _texts(w._preview_menu("horizontal", -1)) == ["Add", "Quick Layout", "Fit to View", "Zoom", "Show What Hangs Off", "Projector", "Snapping", "Canvas…", "Screenshot"]  # (Petal README 13 rccanvas)
        w._set_mode("live")
        w._edit_in_build("h2")
        assert w.mode == "build" and w.selected_scene_id == "h2"
    finally:
        w.close()
        QSettings().clear()


def test_window_capture_sound_menu(app, tmp_path, monkeypatch):
    import keyring

    monkeypatch.setattr(keyring, "get_password", lambda svc, ref: None)
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName("RightClickTest")
    QSettings().clear()
    from sprigcast.app.main_window import MainWindow

    col = _collection()
    col.sources.append(SourceConfig(id="win", kind="window_capture", name="Game",
                                    settings={"title": "Game", "process": "game.exe"}))
    col.scenes[0].items = [SceneItem(source="win")]
    w = MainWindow(col, tmp_path / "scenes.json")
    try:
        w._on_preview_selected("horizontal", 0)
        menu = w._preview_menu("horizontal", 0)
        sound = next(a.menu() for a in menu.actions() if a.text() == "Sound")
        assert _texts(sound)[:2] == ["No Sound of Its Own", "The App's Own Sound"]
        next(a for a in sound.actions() if a.text() == "The App's Own Sound").trigger()
        made = next(s for s in w.collection.sources if s.settings.get("capture_of") == "win")
        assert made.kind == "app_audio" and made.settings["apps"] == ["game.exe"]
        sound = next(a.menu() for a in w._preview_menu("horizontal", 0).actions() if a.text() == "Sound")
        assert next(a for a in sound.actions() if a.text() == "The App's Own Sound").isChecked()
    finally:
        w.close()
        QSettings().clear()


def test_right_click_on_a_leaf_in_an_open_sprig(app, tmp_path, monkeypatch):
    """PC test, 2026-11-20: right-clicking a leaf on the canvas of an open sprig showed no menu."""
    import keyring

    monkeypatch.setattr(keyring, "get_password", lambda svc, ref: None)
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName("RightClickSprigTest")
    QSettings().clear()
    from sprigcast.app.main_window import MainWindow

    col = _collection()
    col.scenes.append(Scene(id="p1", name="Frame", canvas="horizontal", kind="part", items=[SceneItem(source="bg")]))
    w = MainWindow(col, tmp_path / "scenes.json")
    try:
        w._set_mode("build")
        w.selected_scene_id = "p1"
        w._refresh_scenes()
        w._show_part_editor()
        canvas = w.part_preview.canvas_id
        assert canvas == "part:p1"
        w._on_preview_selected(canvas, 0)
        on_item = _texts(w._preview_menu(canvas, 0))
        assert "Settings…" in on_item and "Transform" in on_item and on_item[-1] == "Remove"
        assert _texts(w._preview_menu(canvas, -1)) == ["Add a Sprig…", "Projector", "Snapping"]  # (Petal README 13)
    finally:
        w.close()
        QSettings().clear()



def test_right_click_on_the_sprigs_heading_is_not_a_folder(app):
    """CRGPlays, 2026-11-27: StopIteration three times: the Sprigs heading's key isn't a folder id."""
    from sprigcast.app.library import PART_ROOT

    col = _collection()
    assert col.find_folder(PART_ROOT) is None and col.find_folder("") is None and col.find_folder(None) is None
    folder = col.add_folder("horizontal", "Main Scenes")
    assert col.find_folder(folder.id) is folder



def test_the_preview_and_the_list_give_one_menu(app, tmp_path, monkeypatch):
    """(Dew C10, Petal) right-click a sprig in the preview or in the list: the same menu, Settings first, Paste beside
    Copy, Remove last. It opens inside the window, never past its top."""
    import keyring
    from PySide6.QtCore import QPoint

    monkeypatch.setattr(keyring, "get_password", lambda svc, ref: None)
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName("RightClickC10")
    QSettings().clear()
    from sprigcast.app.main_window import MainWindow

    w = MainWindow(_collection(), tmp_path / "scenes.json")
    try:
        w._on_preview_selected("horizontal", 0)
        from_preview = _texts(w._preview_menu("horizontal", 0))
        from_list = _texts(w._source_menu(True))
        assert from_list == from_preview
        rows = [t for t in from_preview if t not in ("Set Up", "Copy", "Place", "More")]
        assert rows[0] == "Settings…" and rows[-1] == "Remove"
        assert from_preview[from_preview.index("Paste") - 1] == "Copy"
        w.resize(900, 600)
        w.show()
        QApplication.processEvents()
        box = w.frameGeometry()
        menu = w._source_menu(True)
        assert w._menu_inside(menu, QPoint(box.left() + 40, box.bottom() - 10)).y() >= box.top()
    finally:
        w.close()
        QSettings().clear()


def test_a_live_bloom_keeps_its_light_while_its_menu_is_up():
    """(Dew, build 18, G5) right-clicking a bloom on Live lit only the bloom on air, so the menu seemed to be for it."""
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    from sprigcast.app.live_panel import BloomTile, LivePanel

    QApplication.instance() or QApplication([])
    tile = BloomTile("Gaming")
    seen = []

    class Menu:
        def exec(self, _where):
            seen.append(tile.menu_open)

        def deleteLater(self):
            pass

    LivePanel._run_menu(Menu(), None, tile)
    assert seen == [True] and not tile.menu_open
