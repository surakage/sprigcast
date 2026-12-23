"""(Dew b19) Build's Leaves + menu is filled before Qt places it, so its first open stays on the screen."""

import os

import pytest

from sprigcast.core.scene import Canvas, Scene, SceneCollection, SceneItem, SourceConfig


def _collection():
    return SceneCollection(
        canvases=[Canvas(id="horizontal", width=1920, height=1080)],
        sources=[SourceConfig(id="cam", kind="camera", name="Camera", settings={}),
                 SourceConfig(id="pc-leaf", kind="scene", name="PC Gaming", settings={"scene": "pc"})],
        scenes=[Scene(id="b1", name="Just Chatting", canvas="horizontal", items=[SceneItem(source="pc-leaf")]),
                Scene(id="pc", name="PC Gaming", canvas="horizontal", kind="part", items=[SceneItem(source="cam")])],
        active_scenes={"horizontal": "b1"},
    )


def test_add_menu_is_full_and_on_screen_the_first_time(tmp_path, monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6.QtWidgets")
    import keyring
    from PySide6.QtCore import QCoreApplication, QSettings, QTimer
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(keyring, "get_password", lambda svc, ref: None)
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName("add-menu-first-open")
    QSettings().clear()
    from sprigcast.app.main_window import MainWindow

    window = MainWindow(_collection(), tmp_path / "scenes.json")
    try:
        window.resize(1085, 675)
        window.show()
        window.selected_scene_id = "b1"  # a bloom open: its menu of sprigs (a sprig open has the Add a Leaf sheet)
        app.processEvents()
        menu = window.add_source_menu
        menu.clear()
        # Qt measures the menu as the press opens it (before aboutToShow), so the press itself must fill it
        window.add_button.pressed.emit()
        assert len(menu.actions()) > 3
        seen = {}

        def look():
            seen["rows"] = len(menu.actions())
            seen["geo"] = menu.geometry()
            seen["screen"] = menu.screen().availableGeometry()
            menu.close()

        QTimer.singleShot(300, look)
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        QTest.mousePress(window.add_button, Qt.MouseButton.LeftButton)  # Qt's own popup slot runs after the fill
        for _ in range(40):
            if seen:
                break
            QTest.qWait(25)
        assert seen, "the menu never opened"
        assert seen["rows"] > 3
        assert seen["geo"].right() <= seen["screen"].right()
        assert seen["geo"].width() > 60  # measured full, not as an empty menu
    finally:
        window.close()
        window.deleteLater()
        QSettings().clear()


def test_refilling_add_does_not_keep_the_old_submenus(tmp_path, monkeypatch):
    """(Mike's E2 PC, build 19: 1,035 ms to fill + Add) every fill left its 13 submenus alive under the menu."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6.QtWidgets")
    import keyring
    from PySide6.QtCore import QCoreApplication, QEvent, QSettings, Qt
    from PySide6.QtWidgets import QApplication, QMenu

    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(keyring, "get_password", lambda svc, ref: None)
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName("add-menu-refill")
    QSettings().clear()
    from sprigcast.app.main_window import MainWindow

    window = MainWindow(_collection(), tmp_path / "scenes.json")
    try:
        window.show()
        window.selected_scene_id = "pc"
        app.processEvents()
        counts = []
        for _ in range(4):
            window._fill_add_source_menu()
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
            counts.append(len(window.add_source_menu.findChildren(QMenu, options=Qt.FindChildOption.FindDirectChildrenOnly)))
        assert counts[0] > 3 and counts[-1] == counts[0], counts
    finally:
        window.close()
        window.deleteLater()
        QSettings().clear()
