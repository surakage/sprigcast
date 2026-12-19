"""(Dew, build 15 on the user's PC: "random windows popup quickly and closing") a widget shown before it has a
parent opens, for a moment, as a window of its own on Windows: 46 in the Plugin Store, 1-2 in Settings, 1 in Seeds.
Opening these windows must show no window but the window itself (and its menus and tooltips)."""

import os
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")


@pytest.fixture
def window(tmp_path, monkeypatch):
    import keyring
    from PySide6.QtCore import QCoreApplication, QSettings
    from PySide6.QtWidgets import QApplication

    monkeypatch.setattr(keyring, "get_password", lambda *a: None)
    QApplication.instance() or QApplication([])
    QCoreApplication.setOrganizationName("SprigCastFlashTest")
    QSettings().clear()
    from sprigcast.app import privacy
    from sprigcast.app.main_window import MainWindow
    from sprigcast.core.scene import Canvas, Scene, SceneCollection

    monkeypatch.setattr(privacy, "supported", lambda: True)  # Settings' Privacy card, as on Windows
    col = SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080)],
                          scenes=[Scene(id="a", name="A", canvas="horizontal")], active_scenes={"horizontal": "a"})
    col.recording.replay_seconds = 75  # a Custom clip length: its seconds box shows
    w = MainWindow(col, tmp_path / "scenes.json")
    w.show()
    yield w
    w.close()


def _windows_shown(w, monkeypatch, open_it, settle: float = 1.5):
    """Open a window the way its menu does; return the names of any other top-level widget shown meanwhile."""
    from PySide6.QtCore import QEvent, QObject
    from PySide6.QtWidgets import QApplication, QMenu, QWidget

    from sprigcast.app import main_window

    app = QApplication.instance()
    seen, opened = [], []

    class Watch(QObject):
        def eventFilter(self, obj, event):  # noqa: N802
            if event.type() == QEvent.Type.Show and isinstance(obj, QWidget) and obj.isWindow() \
                    and obj is not w and obj not in opened and not isinstance(obj, QMenu) \
                    and not obj.inherits("QTipLabel"):
                seen.append(f"{type(obj).__name__} {obj.objectName()!r} {obj.width()}x{obj.height()}")
            return False

    def fake_modal(dialog):
        opened.append(dialog)
        dialog.show()
        end = time.monotonic() + settle
        while time.monotonic() < end:
            app.processEvents()
            time.sleep(0.01)
        dialog.done(0)
        return False

    monkeypatch.setattr(main_window, "modal", fake_modal)
    watch = Watch()
    app.installEventFilter(watch)
    try:
        open_it()
    finally:
        app.removeEventFilter(watch)
    return seen


def test_plugin_store_opens_without_flashing_windows(window, monkeypatch):
    assert _windows_shown(window, monkeypatch, window.open_plugin_store, settle=2.5) == []


@pytest.mark.parametrize("tab", ["General", "Recording"])
def test_settings_opens_without_flashing_windows(window, monkeypatch, tab):
    assert _windows_shown(window, monkeypatch, lambda: window._open_settings(tab), settle=3.0) == []


def test_seeds_opens_without_flashing_windows(window, monkeypatch):
    if window.seeds is None:
        pytest.skip("Seeds are off here")
    assert _windows_shown(window, monkeypatch, window.open_seeds) == []


def _shown_while(make):
    from PySide6.QtCore import QEvent, QObject
    from PySide6.QtWidgets import QApplication, QWidget

    seen = []

    class Watch(QObject):
        def eventFilter(self, obj, event):  # noqa: N802
            if event.type() == QEvent.Type.Show and isinstance(obj, QWidget) and obj.isWindow():
                seen.append(f"{type(obj).__name__} {obj.width()}x{obj.height()}")
            return False

    watch = Watch()
    QApplication.instance().installEventFilter(watch)
    try:
        made = make()
    finally:
        QApplication.instance().removeEventFilter(watch)
    return seen, made


def test_a_question_card_shows_no_window_while_made(window):
    """(Dew, build 16: Remove Sprig's question flashed 432x129) its words were shown before they were placed."""
    from sprigcast.app.message import MessageCard

    seen, card = _shown_while(lambda: MessageCard("Remove", "Remove the sprig 'PC Gaming'?", window))
    card.deleteLater()
    assert seen == []


def test_settings_stream_with_twitch_enhanced_shows_no_flash(window, monkeypatch):
    """(Dew, build 16: Settings > Stream flashed 320x95) the Enhanced Broadcasting line, shown before placed."""
    from sprigcast.app import output_page

    monkeypatch.setattr(output_page, "enhanced_in_use", lambda collection: True)
    assert _windows_shown(window, monkeypatch, lambda: window._open_settings("Stream"), settle=3.0) == []
