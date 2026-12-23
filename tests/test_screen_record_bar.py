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


def _mac_bar(monkeypatch, says_out):
    from PySide6.QtWidgets import QApplication, QWidget
    QApplication.instance() or QApplication([])
    from sprigcast.app import screen_record_bar as sb

    told = []
    monkeypatch.setattr(sb.mac_screen, "window_id", lambda w: 77)
    monkeypatch.setattr(sb.mac_screen, "leave_out", lambda ids: told.append(tuple(ids)))
    monkeypatch.setattr(sb.mac_screen, "left_out", lambda wid: says_out())
    window = QWidget()
    window.resize(1000, 700)
    window.collection = type("C", (), {"sources": [], "scenes": []})()
    window.recording = None
    bar = sb.ScreenRecordBar(window, mac=True)
    window._screen_bar = bar
    bar.start()
    return sb, window, bar, told


def _wait(ms):
    from PySide6.QtCore import QEventLoop, QTimer
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def test_on_a_mac_the_bar_floats_only_once_the_helper_leaves_it_out(monkeypatch):
    """(Oak PR 2267) see-through until the Mac helper says it's out, then shown with 'Never in the Recording'."""
    answer = {"out": False}
    sb, window, bar, told = _mac_bar(monkeypatch, lambda: answer["out"])
    try:
        assert bar.floating and told == [(77,)]
        assert bar.windowOpacity() == 0.0 and bar.hint.isHidden()  # not claimed yet
        answer["out"] = True
        _wait(sb.MAC_LOOK_MS * 3)
        assert bar.windowOpacity() == 1.0 and not bar.hint.isHidden()
        assert "Never in the Recording" in bar.hint.text()
        bar.finish()
        assert told[-1] == ()  # nothing left out after
    finally:
        window.close()


def test_on_a_mac_with_no_answer_the_bar_moves_onto_the_window(monkeypatch):
    sb, window, bar, told = _mac_bar(monkeypatch, lambda: False)
    monkeypatch.setattr(sb, "MAC_WAIT_MS", 300)
    try:
        _wait(700)
        now = window._screen_bar
        assert now is not bar and not now.floating and now.parentWidget() is window
        assert "Never in the Recording" not in now.hint.text()
        assert told[-1] == ()
        now.finish()
    finally:
        window.close()
