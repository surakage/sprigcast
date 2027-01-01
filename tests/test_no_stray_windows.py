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


def _strays(app, monkeypatch, open_and_visit):
    """Every widget shown with no parent and no title while open_and_visit runs, with where it was shown from."""
    import keyring
    from PySide6.QtCore import QCoreApplication, QEvent, QObject, QSettings
    from PySide6.QtWidgets import QWidget

    monkeypatch.setattr(keyring, "get_password", lambda *a: None)
    QCoreApplication.setOrganizationName("SprigCastStrayTest")
    QSettings().clear()
    shown = []

    class Watch(QObject):
        def eventFilter(self, obj, event):  # noqa: N802
            if (event.type() == QEvent.Type.Show and isinstance(obj, QWidget) and obj.isWindow()
                    and obj.parentWidget() is None and not obj.windowTitle()):
                import traceback

                where = [f"{f.name}:{f.lineno}" for f in traceback.extract_stack(limit=6)[:-1]]
                shown.append(f"{type(obj).__name__}:{obj.objectName()} {' < '.join(reversed(where))}")
            return False

    watch = Watch()
    app.installEventFilter(watch)
    try:
        open_and_visit()
    finally:
        app.removeEventFilter(watch)
        QSettings().clear()
    return shown


def _pump(app, s):
    end = time.time() + s
    while time.time() < end:
        app.processEvents()


def test_brand_kit_and_its_lights_show_no_stray_window(monkeypatch):
    """(Dew, build 15) Brand Kit's Lights step showed the reward boxes and their marks before they were in their line
    (69 and 60 ms each)."""
    from PySide6.QtWidgets import QApplication, QWidget

    from sprigcast.core.scene import Canvas, SceneCollection, SourceConfig

    from sprigcast import key_lights

    monkeypatch.setattr(key_lights, "lights", lambda: [])  # (no look for real lights on the network)
    monkeypatch.setattr(key_lights, "has_lights", lambda: False)
    app = QApplication.instance() or QApplication([])
    made = []

    def visit():
        from sprigcast.app.brand_kit_window import BrandKitWindow

        win = QWidget()
        win.collection = SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080)],
                                         sources=[SourceConfig(id="t", kind="text", name="Card")])
        win.seeds = None
        win._refresh_all = lambda: None
        w = BrandKitWindow(win, "brand")
        made.extend([w, win])
        w.show()
        _pump(app, 0.3)
        for key in ("seeds", "lights", "brand"):
            w.open_page(key)
            _pump(app, 0.4)

    try:
        strays = _strays(app, monkeypatch, visit)
        assert not strays, strays
    finally:
        for w in made:
            w.close()
            w.deleteLater()


def test_garden_check_redraws_its_checks_with_no_stray_window(monkeypatch):
    """(Dew, build 16) "a stray window shows: QLabel checkChip": the old chips were taken out of the page while
    showing (setParent(None)), a window each for a moment."""
    from PySide6.QtWidgets import QApplication

    from sprigcast.app.garden_check import GardenCheckPage, GardenSnapshot

    app = QApplication.instance() or QApplication([])
    snaps = [GardenSnapshot(checks=[("Mic heard", True, ""), ("Disk has room", True, "")],
                            rows=[("Twitch", "Main", "good", "Good")])]
    page = GardenCheckPage(lambda: snaps[-1], [])
    page.resize(900, 700)
    page.show()
    _pump(app, 0.2)

    def redraw():
        snaps.append(GardenSnapshot(checks=[("Mic heard", True, ""), ("Disk has room", False, "low")],
                                    rows=[("Twitch", "Main", "warning", "Slow"), ("Kick", "Main", "good", "Good")]))
        page.refresh()
        _pump(app, 0.3)

    try:
        strays = _strays(app, monkeypatch, redraw)
        assert not strays, strays
    finally:
        page.close()
        page.deleteLater()


def test_a_picture_sprigs_settings_open():
    """(Petal, build 16) opening a Picture sprig's settings failed: "CardDialog" wasn't imported in by_bloom.py."""
    from PySide6.QtWidgets import QApplication, QDialog

    from sprigcast.app.by_bloom import PictureCard

    QApplication.instance() or QApplication([])
    dialog = PictureCard({"path": ""}, [("b1", "Main"), ("b2", "Break")])
    assert isinstance(dialog, QDialog)
    dialog.close()
    dialog.deleteLater()


def test_a_stray_window_is_logged_without_python_seeing_every_event(caplog, monkeypatch):
    """Qt asked Python about every event of every widget, each waiting its turn for Python's lock: a sound's settings
    took 11.6 s to open on Mikedog151's PC while live (report SC-5RJ2HK)."""
    import logging

    from PySide6.QtWidgets import QApplication, QDialog, QLabel, QPushButton, QVBoxLayout, QWidget

    from sprigcast.app import main_window
    from sprigcast.app.main_window import StartWatch

    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(QWidget, "show", QWidget.show)  # (put back after)
    monkeypatch.setattr(QWidget, "setVisible", QWidget.setVisible)
    monkeypatch.setattr(StartWatch, "_one", None)
    asked = []
    monkeypatch.setattr(StartWatch, "_seen", lambda self, obj, kind, was=StartWatch._seen: (
        asked.append(obj), was(self, obj, kind)))
    window = QWidget()
    box = QVBoxLayout(window)
    StartWatch.begin(window)
    asked.clear()
    button = QPushButton("Quiet")
    box.addWidget(button)
    button.show()
    button.setText("Still quiet")
    app.processEvents()
    assert button not in asked  # an ordinary widget's events never come to Python
    with caplog.at_level(logging.INFO, logger=main_window.__name__):
        stray = QLabel("x")
        stray.setObjectName("loose")
        stray.setVisible(True)
        box.addWidget(stray)  # put in place: no longer a window
        dialog = QDialog(window)
        dialog.setWindowTitle("A pop-up")
        dialog.show()
        dialog.close()
    lines = [r.getMessage() for r in caplog.records]
    assert any("a stray window shows: QLabel loose" in t and "test_no_stray_windows.test_a_stray" in t for t in lines)
    assert any("the stray QLabel loose was a window for" in t for t in lines)
    assert not any("stray window shows" in t and "loose" not in t for t in lines)  # the pop-up and the button aren't strays
    assert any("a window shows: QDialog" in t for t in lines)
    asked.clear()
    stray.setText("y")
    app.processEvents()
    assert stray not in asked  # let go once it is in place


def test_no_part_of_sprigcast_listens_to_every_event_of_the_app():
    import re
    from pathlib import Path

    src = Path(__file__).resolve().parents[1] / "src" / "sprigcast"
    found = {p.name for p in src.rglob("*.py")
             if re.search(r"(?:\bapp|QApplication\.instance\(\)|qApp)\.installEventFilter", p.read_text("utf-8"))}
    # a tour while it runs, the birthday fireworks while they play, the safe mode question before the window
    assert found <= {"tour.py", "birthday_fireworks.py", "safe_mode.py"}
