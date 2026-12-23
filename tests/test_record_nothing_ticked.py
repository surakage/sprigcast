"""User, 0.7 test build 3: Record said "Tick at least one canvas to record." with only OK, and the Main path had
had nothing ticked for a week. The card names the path and records a canvas with one press."""

import pytest

pytest.importorskip("PySide6.QtWidgets")


def _window(tmp_path, monkeypatch):
    import keyring
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    monkeypatch.setattr(keyring, "get_password", lambda *a: None)
    from sprigcast.app.main_window import MainWindow
    from sprigcast.core.scene import Canvas, Scene, SceneCollection

    col = SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080),
                                    Canvas(id="vertical", width=1080, height=1920)],
                          scenes=[Scene(id="b", name="Main", canvas="horizontal")], active_scenes={"horizontal": "b"})
    col.recording.canvases = []
    return MainWindow(col, tmp_path / "scenes.json", tmp_path / "plugins")


def _press(monkeypatch, words):
    from sprigcast.app import main_window

    seen = {}

    def fake_modal(box):
        seen["buttons"] = [b.text() for b in box._buttons]
        seen["title"] = box.windowTitle()
        box.clicked = next(b for b in box._buttons if b.text() == words) if words else None
    monkeypatch.setattr(main_window, "modal", fake_modal)
    return seen


def test_record_with_nothing_ticked_offers_each_canvas_and_ticks_the_one_pressed(tmp_path, monkeypatch):
    w = _window(tmp_path, monkeypatch)
    try:
        seen = _press(monkeypatch, "Record Horizontal")
        assert w._tick_a_canvas_to_record() is True
        assert {"Cancel", "Recording Settings…", "Record Horizontal", "Record Vertical"} <= set(seen["buttons"])
        assert w.collection.recording.canvases == ["horizontal"]
    finally:
        w.close()
        w.deleteLater()


def test_cancel_leaves_nothing_ticked_and_recording_off(tmp_path, monkeypatch):
    w = _window(tmp_path, monkeypatch)
    try:
        _press(monkeypatch, "Cancel")
        answer = w._start_recording()
        assert answer == {"problem": "Tick at least one canvas to record."}
        assert w.recording is None and w.collection.recording.canvases == []
    finally:
        w.close()
        w.deleteLater()


def test_the_recording_page_says_when_nothing_is_ticked():
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from sprigcast.app.recording_dialog import RecordingPage
    from sprigcast.core.scene import Canvas, RecordingSettings

    settings = RecordingSettings()
    settings.canvases = []
    page = RecordingPage(settings, "", "x264", canvases=[Canvas(id="horizontal", width=1920, height=1080)])
    form = page.what_form
    assert form.isRowVisible(page.none_ticked)
    page.canvas_boxes["horizontal"].setChecked(True)
    assert not form.isRowVisible(page.none_ticked)
    page.deleteLater()


def test_recording_settings_opens_on_the_tab_with_the_record_row(tmp_path, monkeypatch):
    from PySide6.QtWidgets import QApplication

    from sprigcast.app.settings_window import where_is

    w = _window(tmp_path, monkeypatch)
    try:
        opened = []
        monkeypatch.setattr(w, "_open_settings", lambda tab="My Setup", output_id=None: opened.append(tab))
        _press(monkeypatch, "Recording Settings…")
        assert w._tick_a_canvas_to_record() is False
        for _ in range(5):
            QApplication.processEvents()
        assert opened == ["Recording/What to Record"] and where_is(opened[0]) == ("Recording", "What to Record")
    finally:
        w.close()
        w.deleteLater()


def test_no_warning_when_sound_only_records_without_a_canvas():
    """Dew: with Sound Only on, Record works with no canvas ticked, so the page mustn't say it won't."""
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from sprigcast.app.recording_dialog import RecordingPage
    from sprigcast.core.scene import Canvas, RecordingSettings

    settings = RecordingSettings()
    settings.canvases, settings.sound_only = [], "wav"
    page = RecordingPage(settings, "", "x264", canvases=[Canvas(id="horizontal", width=1920, height=1080)])
    assert not page.what_form.isRowVisible(page.none_ticked)
    page.follow_sound_only("off")
    assert page.what_form.isRowVisible(page.none_ticked)
    page.follow_sound_only("mp3")
    assert not page.what_form.isRowVisible(page.none_ticked)
    page.deleteLater()
