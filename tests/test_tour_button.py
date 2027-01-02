"""User 2027-01-02: "pip tour should have a button at the top for easier access instead of just going to help to find
it". Petal: left of Search, hidden while live or recording, the first to give way on a narrow window."""

import os

import keyring
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")


def test_the_tour_button_sits_left_of_search_and_hides_while_going_out(tmp_path, monkeypatch):
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    monkeypatch.setattr(keyring, "get_password", lambda *a: None)
    from sprigcast.app import tour
    from sprigcast.app.main_window import MainWindow
    from sprigcast.core.scene import Canvas, Scene, SceneCollection

    col = SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080)],
                          scenes=[Scene(id="a", name="A", canvas="horizontal")], active_scenes={"horizontal": "a"})
    w = MainWindow(col, tmp_path / "scenes.json")
    try:
        w.resize(1920, 1080)
        w.show()
        QApplication.processEvents()
        assert 0 < w.palette_button.x() - w.tour_button.x() < 60  # right before Search
        assert w._tour_slot.isVisible() and w.tour_button.accessibleName() == "Take the Tour with Pip"
        started = []
        monkeypatch.setattr(tour, "start", lambda window, **kw: started.append(window))
        w.tour_button.click()
        QApplication.processEvents()
        assert started == [w]
        w.recording = object()
        w._show_tour_button()
        assert not w._tour_slot.isVisible()
        w.recording = None
        w._show_tour_button()
        assert w._tour_slot.isVisible()
    finally:
        w.recording = None
        w.close()
