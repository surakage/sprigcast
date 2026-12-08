"""(Lichen, 0.6 test build 2: memory climbed after Settings, Rewards and Optimize) a closed Settings window takes its
never-placed widgets with it: before, they and the whole window stayed, about 40 widgets each open."""

import pathlib
import tempfile


def test_settings_closed_leaves_no_widgets_behind(monkeypatch):
    import keyring
    from PySide6.QtCore import QCoreApplication, QEvent, QSettings
    from PySide6.QtWidgets import QApplication

    monkeypatch.setattr(keyring, "get_password", lambda *a: None)
    app = QApplication.instance() or QApplication([])
    QCoreApplication.setOrganizationName("SprigCastLetsGo")
    QSettings().clear()
    from sprigcast.app.main import load_collection
    from sprigcast.app.settings_window import SettingsWindow

    def open_close() -> None:
        s = SettingsWindow(load_collection(pathlib.Path(tempfile.mkdtemp()) / "scenes.json"), default_recordings_folder=tempfile.gettempdir(), encoder="x264",
                           audio_devices={"audio_input": [], "audio_output": []}, tab="General")
        s.show()
        s.ensure_all()
        app.processEvents()
        s.done(0)
        s.deleteLater()
        for _ in range(3):
            app.processEvents()
            app.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)

    open_close()
    before = len(app.allWidgets())
    open_close()
    open_close()
    assert len(app.allWidgets()) <= before + 2
