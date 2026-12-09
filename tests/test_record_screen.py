"""Record My Screen (R2): one click records the main display and the mic, and the garden is left as it was."""

from sprigcast.app import record_screen
from sprigcast.core.scene import Canvas, Scene, SceneCollection, SceneItem, SourceConfig


def _garden(mic=True):
    sources = [SourceConfig(id="bg", kind="color", name="Bg", settings={"color": "#000000ff"})]
    if mic:
        sources.append(SourceConfig(id="audio-in-1", kind="audio_input", name="Mic", settings={"device": "x"}))
    return SceneCollection(
        canvases=[Canvas(id="h", width=1920, height=1080), Canvas(id="v", width=1080, height=1920)],
        sources=sources,
        scenes=[Scene(id="gaming", name="Gaming", canvas="h", items=[SceneItem(source="bg")]),
                Scene(id="gaming-v", name="Gaming", canvas="v", items=[SceneItem(source="bg")])],
        active_scenes={"h": "gaming", "v": "gaming-v"},
    )


def test_it_records_the_screen_on_each_canvas_and_puts_the_garden_back():
    col = _garden()
    before = col.model_dump()
    session = record_screen.add(col, ["h", "v"], monitor=1)
    for canvas, size in (("h", (1920.0, 1080.0)), ("v", (1080.0, 1920.0))):
        bloom = col.scene(col.active_scenes[canvas])
        assert bloom.name == "Record My Screen" and bloom.canvas == canvas
        sprig = col.scene(col.source_by_id(bloom.items[0].source).settings["scene"])
        screen = col.source_by_id(sprig.items[0].source)
        assert screen.kind == "display_capture" and screen.settings["monitor"] == 1
        assert sprig.items[0].bounds == "fit" and sprig.items[0].bounds_size == size  # fitted, nothing cut off
    assert [c.id for c in col.sources if c.kind == "audio_input"] == ["audio-in-1"]  # the garden's own mic
    record_screen.remove(col, session)
    assert col.model_dump() == before


def test_with_no_mic_the_default_one_is_added_for_the_recording_only():
    col = _garden(mic=False)
    session = record_screen.add(col, ["h"])
    mics = [c for c in col.sources if c.kind == "audio_input"]
    assert len(mics) == 1 and mics[0].settings["device"] == "default"
    record_screen.remove(col, session)
    assert not [c for c in col.sources if c.kind == "audio_input"]


def test_a_garden_saved_mid_recording_is_tidied_at_the_next_start():
    col = _garden()
    record_screen.add(col, ["h"])
    again = SceneCollection.model_validate_json(col.model_dump_json())  # saved and opened again
    assert record_screen.tidy(again)
    assert again.active_scenes == {"h": "gaming", "v": "gaming-v"}
    assert not [s for s in again.scenes if s.id.startswith("record-screen")]
    assert not [c for c in again.sources if c.settings.get("record_screen")]
    assert record_screen.tidy(again) == []


def test_the_window_starts_it_stops_it_and_gives_the_garden_back(monkeypatch):
    from types import SimpleNamespace

    from sprigcast.app.main_window import MainWindow

    col = _garden()
    col.recording.canvases = ["h"]
    before = col.model_dump()
    sent = []
    win = SimpleNamespace(collection=col, recording=None, _from=lambda: "menu", _refresh_scenes=lambda: None,
                          _changed=lambda save=True: sent.append((save, dict(col.active_scenes))))
    win._end_screen_recording = lambda: MainWindow._end_screen_recording(win)

    def start(remote=False, force=False):
        win.recording = object()
        return {"started": True}

    def stop():
        win.recording = None
        win._end_screen_recording()

    win._start_recording, win._stop_recording = start, stop
    assert MainWindow.record_my_screen(win) == {"started": True}
    assert col.active_scenes["h"].startswith("record-screen") and sent[-1][0] is False  # engine told, not saved
    assert MainWindow.record_my_screen(win) == {"stopped": True}
    assert col.model_dump() == before and win._screen_session is None and sent[-1][0] is False
    win.recording = object()  # recording already (by hand): it doesn't take over
    assert "already" in MainWindow.record_my_screen(win)["problem"]

    win.recording = None
    win._start_recording = lambda remote=False, force=False: {"problem": "Could not start recording: x"}
    assert "problem" in MainWindow.record_my_screen(win) and col.model_dump() == before  # failed: nothing left


def test_the_menu_entry_names_itself_and_says_why_it_cant(monkeypatch):
    """File → Record My Screen (and the tray's): Stop Recording My Screen while it runs; a problem goes in a note."""
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from types import SimpleNamespace

    from PySide6.QtGui import QAction
    from PySide6.QtWidgets import QApplication

    from sprigcast.app.main_window import MainWindow

    QApplication.instance() or QApplication([])
    notes, answers = [], [{"started": True}, {"problem": "SprigCast is already recording."}]
    menu_action, tray_action = QAction("x"), QAction("y")
    win = SimpleNamespace(_screen_session=None, screen_record_action=menu_action,
                          tray=SimpleNamespace(screen_action=tray_action),
                          _saved_note=lambda title, **k: notes.append((title, k)))
    win._name_screen_record = lambda: MainWindow._name_screen_record(win)

    def record_my_screen():
        answer = answers.pop(0)
        win._screen_session = object() if answer.get("started") else None
        return answer

    win.record_my_screen = record_my_screen
    MainWindow._record_my_screen_clicked(win)
    assert menu_action.text() == tray_action.text() == "Stop Recording My Screen" and not notes
    MainWindow._record_my_screen_clicked(win)
    assert menu_action.text() == "Record My Screen"
    assert notes == [("Can't record your screen", {"detail": "SprigCast is already recording.", "kind": "warn"})]
