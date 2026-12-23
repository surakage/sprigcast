"""(Petal's Build pop-ups s16, user OK 2026-12-22) Record My Screen's bar: time, mic, Pause and Stop."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def test_the_bar_shows_while_record_my_screen_runs(tmp_path, monkeypatch):
    import keyring
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    monkeypatch.setattr(keyring, "get_password", lambda *a: None)
    from sprigcast.app import screen_record_bar as sb
    from sprigcast.app.main_window import MainWindow
    from sprigcast.core.scene import Canvas, Scene, SceneCollection, SourceConfig

    assert (sb.clock(5), sb.clock(192), sb.clock(3723)) == ("00:05", "03:12", "1:02:03")
    col = SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080)],
                          scenes=[Scene(id="b", name="Main", canvas="horizontal")], active_scenes={"horizontal": "b"},
                          sources=[SourceConfig(id="mic", kind="audio_input", name="Mic", settings={"muted": True})])
    w = MainWindow(col, tmp_path / "scenes.json", tmp_path / "plugins")
    try:
        assert not sb.mic_on(col)
        calls = []
        monkeypatch.setattr(w, "_start_recording", lambda **k: {"started": True})
        monkeypatch.setattr(w, "pause_recording", lambda p=None: calls.append("pause"))
        assert w.record_my_screen().get("started")
        bar = w._screen_bar
        assert bar is not None and not bar.isHidden()
        assert bar.floating == sb.privacy.supported()  # floats only where it's kept out of the recording
        assert "Mic Muted" in bar.mic.text() and bar.pause.text() == "Pause"
        assert ("Never in the Recording" in bar.hint.text()) == bar.floating
        bar.pause.setEnabled(True)
        bar.pause.click()
        assert calls == ["pause"]
        w._end_screen_recording()
        assert w._screen_bar is None
    finally:
        w.close()
