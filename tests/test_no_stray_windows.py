"""(User, build 14: "it does the blinking screen bug again when i first load back sprigcast") a widget shown before
it has a parent is a window of its own for a moment, and Windows flashes it: Sound's new strips, the transition
choices and the inspector's card bars did that at every start. Only SprigCast's own window shows."""
import os
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def test_starting_and_switching_modes_shows_no_stray_window(tmp_path, monkeypatch):
    import keyring
    from PySide6.QtCore import QCoreApplication, QEvent, QObject, QSettings
    from PySide6.QtWidgets import QApplication, QWidget

    monkeypatch.setattr(keyring, "get_password", lambda *a: None)
    app = QApplication.instance() or QApplication([])
    QCoreApplication.setOrganizationName("SprigCastStrayTest")
    QSettings().clear()
    from sprigcast.app.main_window import MainWindow
    from sprigcast.core.scene import Canvas, Scene, SceneCollection, SceneItem, SourceConfig

    shown = []

    class Watch(QObject):
        def eventFilter(self, obj, event):  # noqa: N802
            if event.type() == QEvent.Type.Show and isinstance(obj, QWidget) and obj.isWindow():
                shown.append(type(obj).__name__ + ":" + obj.objectName())
            return False

    watch = Watch()
    sources = [SourceConfig(id="mic", kind="audio_input", name="Mic"),
               SourceConfig(id="desk", kind="audio_output", name="Desktop"),
               SourceConfig(id="t", kind="text", name="Title", settings={"text": "Hi"})]
    col = SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080)], sources=sources,
                          scenes=[Scene(id="a", name="Main", canvas="horizontal",
                                        items=[SceneItem(source=s.id) for s in sources])],
                          active_scenes={"horizontal": "a"})
    app.installEventFilter(watch)
    w = MainWindow(col, tmp_path / "scenes.json")

    def pump(s):
        end = time.time() + s
        while time.time() < end:
            app.processEvents()

    try:
        w.resize(1600, 900)
        w.show()
        pump(1.5)
        for mode in ("live", "build"):
            w._set_mode(mode)
            pump(0.5)
        assert shown == ["MainWindow:"] or all(s.startswith("MainWindow") for s in shown), shown
    finally:
        app.removeEventFilter(watch)
        w.close()
        QSettings().clear()


def test_opening_settings_and_every_page_shows_no_stray_window(monkeypatch):
    """(Dew, build 15) opening Settings: a row's side words (CardRow.say), the holiday effect's row and Hotkeys' trash
    buttons were shown before they were in place, a window of their own each for 30-50 ms."""
    import keyring
    from PySide6.QtCore import QCoreApplication, QEvent, QObject, QSettings
    from PySide6.QtWidgets import QApplication, QWidget

    monkeypatch.setattr(keyring, "get_password", lambda *a: None)
    app = QApplication.instance() or QApplication([])
    QCoreApplication.setOrganizationName("SprigCastStrayTest")
    QSettings().clear()
    QSettings().setValue("look/holiday_effect", "auto")
    from sprigcast.app.settings_window import TABS, SettingsWindow
    from sprigcast.core.scene import Canvas, SceneCollection, SourceConfig

    shown = []

    class Watch(QObject):
        def eventFilter(self, obj, event):  # noqa: N802
            if (event.type() == QEvent.Type.Show and isinstance(obj, QWidget) and obj.isWindow()
                    and obj.parentWidget() is None and not obj.windowTitle()):
                import traceback

                where = [f"{f.name}:{f.lineno}" for f in traceback.extract_stack(limit=6)[:-1]]
                shown.append(f"{type(obj).__name__}:{obj.objectName()} {' < '.join(reversed(where))}")
            return False

    col = SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080)],
                          sources=[SourceConfig(id="mic", kind="audio_input", name="Mic")])
    watch = Watch()
    app.installEventFilter(watch)
    w = SettingsWindow(col, default_recordings_folder="C:/Videos/SprigCast", encoder="NVENC")

    def pump(s):
        end = time.time() + s
        while time.time() < end:
            app.processEvents()

    try:
        w.show()
        pump(0.3)
        for tab in TABS:
            w.open_tab(tab)
            pump(0.2)
        assert not shown, shown
    finally:
        app.removeEventFilter(watch)
        w.close()
        w.deleteLater()
        QSettings().clear()
