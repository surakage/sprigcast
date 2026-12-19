"""(Mike's build 19 log, 2026-12-18) Pressing Go Live held a 4 GB E2 window 723 ms building the "You're live!"
card. It's now built a few seconds after the window opens, and shown just after Go Live finishes its own work."""

import os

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
    QCoreApplication.setOrganizationName("SprigCastLiveCheerTest")
    QSettings().clear()
    from sprigcast.app.main_window import MainWindow
    from sprigcast.core.scene import Canvas, Scene, SceneCollection

    col = SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080)],
                          scenes=[Scene(id="h1", name="Gaming", canvas="horizontal")],
                          active_scenes={"horizontal": "h1"})
    w = MainWindow(col, tmp_path / "scenes.json")
    yield w
    w.close()


def test_cheer_is_ready_before_go_live(window):
    assert getattr(window, "live_cheer", None) is None
    window._ready_live_cheer()
    cheer = window.live_cheer
    assert cheer.isHidden()
    window._ready_live_cheer()
    assert window.live_cheer is cheer  # built once


def test_no_cheer_when_the_stream_already_ended(window):
    window.streaming = None
    window._cheer_live()
    assert getattr(window, "live_cheer", None) is None
