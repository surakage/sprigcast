"""Tester row 104: with nothing picked in Build, the inspector kept the last leaf's size line ("1920x96")."""

import os

import keyring
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")


@pytest.fixture
def qapp():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def test_size_line_goes_when_nothing_is_picked(qapp, tmp_path, monkeypatch):
    from sprigcast.app.main_window import MainWindow
    from sprigcast.core.scene import Canvas, Scene, SceneCollection, SceneItem, SourceConfig

    monkeypatch.setattr(keyring, "get_password", lambda *a: None)
    col = SceneCollection(
        canvases=[Canvas(id="horizontal", width=1920, height=1080)],
        sources=[SourceConfig(id="t", kind="text", name="T", settings={"text": "hi"})],
        scenes=[Scene(id="a", name="A", canvas="horizontal", items=[SceneItem(source="t")])],
        active_scenes={"horizontal": "a"})
    w = MainWindow(col, tmp_path / "scenes.json")
    try:
        w.source_sizes["t"] = (1920, 96)
        w.source_list.setCurrentRow(0)
        assert w.prop_status.text() == "1920×96"
        w.source_list.clearSelection()  # Ctrl+click on the picked row: it stays current, picked no more
        assert w._item() is None and w.prop_status.text() == ""
        # nothing picked: no greyed Filters floating over the sloth (user's Mac, 2026-12-02)
        assert w.prop_filters.isHidden() and w.prop_status.isHidden()
        w.source_list.setCurrentRow(0)
        w.source_list.setCurrentRow(-1)
        assert w.prop_status.text() == ""
    finally:
        w.close()


def test_the_problem_line_follows_the_pictures_state(qapp, tmp_path, monkeypatch):
    """Row 176 (build 31): a picture picked after "no picture picked" kept the old problem on the card."""
    from sprigcast.app.main_window import MainWindow
    from sprigcast.core.events import SourceInfo
    from sprigcast.core.scene import Canvas, Scene, SceneCollection, SceneItem, SourceConfig

    monkeypatch.setattr(keyring, "get_password", lambda *a: None)
    col = SceneCollection(
        canvases=[Canvas(id="horizontal", width=1920, height=1080)],
        sources=[SourceConfig(id="p", kind="image", name="P", settings={"path": ""})],
        scenes=[Scene(id="a", name="A", canvas="horizontal", items=[SceneItem(source="p")])],
        active_scenes={"horizontal": "a"})
    w = MainWindow(col, tmp_path / "scenes.json")
    try:
        w.source_statuses["p"] = "no picture picked"
        w.source_list.setCurrentRow(0)
        assert not w.prop_problem.isHidden()
        w.engine.events.put(SourceInfo(sizes={"p": (640, 360)}, statuses={"p": "ok"}))
        w._poll_engine()
        assert w.prop_problem.isHidden()
    finally:
        w.close()


def test_the_screen_share_question_is_said_once(qapp, tmp_path, monkeypatch):
    """Row 185: GNOME's share question opened behind SprigCast with nothing saying it was waiting."""
    from sprigcast.app.main_window import MainWindow
    from sprigcast.core.scene import Canvas, Scene, SceneCollection

    monkeypatch.setattr(keyring, "get_password", lambda *a: None)
    w = MainWindow(SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080)],
                                   scenes=[Scene(id="a", name="A", canvas="horizontal")],
                                   active_scenes={"horizontal": "a"}), tmp_path / "scenes.json")
    try:
        notes = []
        monkeypatch.setattr(w, "_saved_note", lambda title, *a, **k: notes.append(title))
        asking = {"s": "waiting for your answer to the system's screen-share question"}
        w._say_share_question(asking)
        w._say_share_question(asking)
        assert len(notes) == 1 and "share" in notes[0]
        w._say_share_question({"s": "ok"})
        w._say_share_question(asking)  # asked again later: said again
        assert len(notes) == 2
    finally:
        w.close()


def test_place_follows_a_pictures_size_when_it_changes(qapp, tmp_path, monkeypatch):
    """Row 186 (build 33): a new 3841x2160 picture's Place kept X 20000, Y 12150, W 4000, H 2430, worked out from its
    first size, while the canvas drew it right. Place follows the size it really has now."""
    from sprigcast.app.main_window import MainWindow
    from sprigcast.core.events import SourceInfo
    from sprigcast.core.scene import Canvas, Scene, SceneCollection, SceneItem, SourceConfig

    monkeypatch.setattr(keyring, "get_password", lambda *a: None)
    col = SceneCollection(
        canvases=[Canvas(id="horizontal", width=1920, height=1080)],
        sources=[SourceConfig(id="p", kind="image", name="P", settings={"path": ""})],
        scenes=[Scene(id="a", name="A", canvas="horizontal", items=[SceneItem(source="p", scale=0.5)])],
        active_scenes={"horizontal": "a"})
    w = MainWindow(col, tmp_path / "scenes.json")
    try:
        w.engine.events.put(SourceInfo(sizes={"p": (1000, 600)}, statuses={"p": "ok"}))
        w._poll_engine()
        w.source_list.setCurrentRow(0)
        w._show_spin_values(w._item())
        assert w.spin["w"].value() == 500
        w.engine.events.put(SourceInfo(sizes={"p": (3840, 2160)}, statuses={"p": "ok"}))
        w._poll_engine()
        assert (w.spin["w"].value(), w.spin["h"].value()) == (1920, 1080)
    finally:
        w.close()
