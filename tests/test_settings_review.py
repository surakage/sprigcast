"""The Settings review (2026-11-17): what moved out of Settings, settings files, Preview while live, the
first overload's one-tap note, thread names in the memory line and the cap on Chromium page processes."""

import json
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")
from PySide6.QtCore import QCoreApplication, QSettings  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from sprigcast.core.scene import Canvas, RecordingSettings, SceneCollection  # noqa: E402


@pytest.fixture
def app(monkeypatch):
    import keyring

    monkeypatch.setattr(keyring, "get_password", lambda svc, ref: None)
    app = QApplication.instance() or QApplication([])
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName("SettingsReviewTest")
    QSettings().clear()
    yield app
    QSettings().clear()


def _collection():
    return SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080)], sources=[], scenes=[])


def test_settings_file_travels_without_secrets(app, tmp_path):
    from sprigcast.app import settings_file

    q = QSettings()
    q.setValue("general/theme", "light")
    q.setValue("control/password", "hunter2")  # stays on this PC
    q.setValue("control/obs_door", True)
    q.setValue("general/pc_tier", "best")  # this PC's, not the other one's
    q.setValue("window/geometry", "x")
    col = _collection()
    col.stream_encoder.preset = "p3"
    col.recording.folder = "D:/Mine"
    col.recording.split_minutes = 60
    col.hotkeys = {"stream.toggle": "Ctrl+Alt+S"}
    path = tmp_path / "settings.json"
    settings_file.export_settings(col, path)
    text = path.read_text()
    assert "hunter2" not in text and "D:/Mine" not in text and "pc_tier" not in text and "geometry" not in text
    data = json.loads(text)
    assert data["format"] == "sprigcast-settings" and data["options"]["general/theme"] == "light"

    q.clear()
    other = _collection()
    other.recording.folder = "E:/Theirs"
    done = settings_file.import_settings(other, path)
    assert done == ["Stream encoder", "Recording and clips", "Hotkeys", "App options"]
    assert other.stream_encoder.preset == "p3" and other.recording.split_minutes == 60
    assert other.recording.folder == "E:/Theirs" and other.hotkeys == {"stream.toggle": "Ctrl+Alt+S"}
    assert QSettings().value("general/theme") == "light" and QSettings().value("control/password") is None

    bad = tmp_path / "bad.json"
    bad.write_text('{"hello": 1}')
    with pytest.raises(ValueError, match="isn't a SprigCast settings file"):
        settings_file.import_settings(other, bad)
    bad.write_text("not json")
    with pytest.raises(ValueError, match="Can't read"):
        settings_file.import_settings(other, bad)


def test_same_as_stream_is_on_for_new_setups():
    assert RecordingSettings().same_as_stream


def test_thread_names_group_the_numbered_ones():
    from sprigcast.core.pacing import thread_names

    class T:
        def __init__(self, name):
            self.name = name

    names = thread_names([T("MainThread"), T("sprigcast-worker-1"), T("sprigcast-worker-2"), T("Thread-3 (run)"),
                          T("Thread-4 (run)"), T("sprigcast-audio")])
    assert names == "MainThread, Thread (run) ×2, sprigcast-audio, sprigcast-worker ×2"
    assert "python threads" in __import__("sprigcast.core.pacing", fromlist=["x"]).memory_line()


def test_chromium_is_given_a_smaller_graphics_budget_on_big_pcs(monkeypatch):
    """PC 2026-11-24: 34 overlays held 1.9 GB in the page helper; told 512 MB, 344 MB less. (Autoplay, the page
    process cap and precise memory are set by SprigCastPages itself, native/pages.)"""
    from pathlib import Path

    from sprigcast.app import browser_host, cef_pages

    monkeypatch.delenv("SPRIGCAST_PAGES_FLAGS", raising=False)
    monkeypatch.setattr(browser_host, "_big_memory", lambda: True)
    assert "--force-gpu-mem-available-mb=512" in cef_pages.command(Path("SprigCastPages"))
    monkeypatch.setattr(browser_host, "_big_memory", lambda: False)
    assert not any("force-gpu-mem" in a for a in cef_pages.command(Path("SprigCastPages")))  # small PCs: Chromium's


@pytest.fixture
def window(app, tmp_path):
    from sprigcast.app.main_window import MainWindow

    w = MainWindow(_collection(), tmp_path / "scenes.json")
    yield w
    w.close()


def test_hotkeys_open_in_settings_and_plugins_in_their_own_window(window, monkeypatch):
    from sprigcast.app import main_window as mw

    opened = []
    monkeypatch.setattr(mw, "modal", lambda w: opened.append(w.current_tab()))
    monkeypatch.setattr(window, "open_plugin_store", lambda: opened.append("plugins"))
    window.open_hotkeys()
    window._open_settings("Plugins")
    assert opened == ["Hotkeys", "plugins"]
    tools = window._tools_menu
    assert tools.title() == "&Tools"
    # (Petal's 0.7 mockup, user OK 2026-12-22) 8 entries in 4 groups, what belongs together behind one of them
    from sprigcast.app.menu_look import GROUP, plain_words

    groups = [plain_words(a.text()) for a in tools.actions() if a.property(GROUP)]
    assert groups == ["Set Up", "Chat & Viewers", "Phone & Guests", "Look & Sound"]
    rows = [plain_words(a.text()) for a in tools.actions() if not a.property(GROUP)]
    assert rows == ["Get Started", "Stream Doctor", "Chat", "Twitch Extension", "Phone & Guests", "Brand Kit", "Sound",
                    "Plugins"]
    assert "Plugin Store…" in [a.text() for a in window._plugins_menu.actions()]


def test_the_command_search_still_finds_every_tool(window):
    """What moved into a group (or into Settings) is still found by its own name."""
    titles = [c.title for c in window._palette_commands()]
    for name in ("Get Started", "Stream Doctor", "Settings: Hotkeys", "Plugin Store", "Seeds", "Brand Kit", "Rewards", "Chat Bot",
                 "Phone Companion", "Guest Link", "Twitch Extension", "AI", "Audio Split",
                 "Loudness Meter", "Lights", "Check for updates"):
        assert name in titles, name


def test_settings_opens_hotkeys_over_itself(window, monkeypatch):
    """Hotkeys left Tools for Settings → General: its window opens over Settings, not behind it."""
    from sprigcast.app import hotkeys_dialog, main_window
    from sprigcast.app.settings_window import SettingsWindow

    made = []
    monkeypatch.setattr(hotkeys_dialog, "HotkeysWindow", lambda collection, parent=None, **k: made.append(parent))
    monkeypatch.setattr(main_window, "modal", lambda made: 0)
    settings = SettingsWindow(window.collection, default_recordings_folder="", encoder="", audio_devices={}, tab="General",
                              parent=window)
    settings.on_hotkeys = lambda: window.open_hotkeys(settings)
    settings.hotkeys_button.click()
    assert made == [settings]
    settings.deleteLater()


def test_snapping_lives_in_builds_right_click(window):
    window._set_mode("build")
    menu = window._preview_menu("horizontal", -1)
    snap = next(a.menu() for a in menu.actions() if a.text() == "Snapping")
    texts = [a.text() for a in snap.actions()]
    assert texts[:1] == ["Snap"] and "To the Center" in texts and "Sensitivity" in texts
    edges = next(a for a in snap.actions() if a.text() == "To Canvas Edges")
    edges.setChecked(False)
    from sprigcast.app.preview import snap_settings

    assert snap_settings()["edges"] is False
    reach = next(a.menu() for a in snap.actions() if a.text() == "Sensitivity")
    next(a for a in reach.actions() if a.text() == "20 px").trigger()
    assert snap_settings()["distance"] == 20.0
    menu.deleteLater()


def test_preview_while_live(window, app, monkeypatch):
    from sprigcast.app.settings_window import PREVIEW_LIVE

    window.show()
    app.processEvents()
    window._poll_engine()
    assert window._preview_mode() == "smooth" and window.engine.preview_fps == 30
    QSettings().setValue(PREVIEW_LIVE, "light")
    window._after_settings()
    assert window._preview_mode() == "smooth"  # nothing on air: always smooth
    window.recording = object()
    try:
        assert window._preview_mode() == "light"
    finally:
        window.recording = None
    mode = ["light"]
    monkeypatch.setattr(window, "_preview_mode", lambda: mode[0])
    window._poll_engine()
    assert window.engine.preview_fps == 15 and not window.previews["horizontal"].paused
    mode[0] = "off"
    window._poll_engine()
    assert window.previews["horizontal"].paused and "horizontal" not in window.engine.previews
    mode[0] = "smooth"
    window._poll_engine()
    assert not window.previews["horizontal"].paused and window.engine.preview_fps == 30


def test_an_overload_offers_the_fix_and_says_it_again_while_it_lasts(window, monkeypatch):
    import sprigcast.app.main_window as mw

    notes = []
    now = [1000.0]
    monkeypatch.setattr(mw.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(window, "_saved_note", lambda title, *a, **k: notes.append((title, k)))
    monkeypatch.setattr(window, "_make_encoding_lighter", lambda: "Lighter settings saved.")
    window._lighter_offered = None
    window._offer_lighter(["stream"])
    window._offer_lighter(["recording"])
    assert len(notes) == 1 and "stream" in notes[0][0] and notes[0][1]["link"] == "Make it lighter"
    notes[0][1]["on_click"]()
    assert notes[-1][0] == "Lighter settings saved."
    now[0] += mw.OVERLOAD_RESAY_S  # still behind two minutes on (row 175: said once in 46 min)
    window._offer_lighter(["recording"])
    assert "recording" in notes[-1][0] and notes[-1][1]["link"] == "Make it lighter"


def test_a_recording_that_lost_most_of_its_frames_makes_the_next_one_lighter(window, monkeypatch, caplog):
    """Row 175 (build 32): a preset alone took a 1080p recording from 99% missing to 98%. A whole step now."""
    from types import SimpleNamespace

    notes = []
    monkeypatch.setattr(window, "_saved_note", lambda title, *a, **k: notes.append((title, k)))
    import sprigcast.app.main_window as mw

    monkeypatch.setattr(mw.QTimer, "singleShot", staticmethod(lambda ms, *a: a[-1]()))
    r = window.collection.recording
    for cv in window.collection.canvases:
        if cv.id in r.canvases:
            cv.width, cv.height = 1920, 1080
    r.short_side, r.bitrate_kbps, r.encoder.x264_preset = None, 12000, "veryfast"
    session = SimpleNamespace(recorders=[(None, SimpleNamespace(codec="libx264"))])
    window._step_down_recording(session, 0.99)
    assert (r.short_side, r.bitrate_kbps, r.encoder.x264_preset) == (720, 8000, "superfast")
    assert "99%" in notes[-1][0] and "720p" in notes[-1][1]["detail"] and notes[-1][1]["ms"] >= 60000
    window._step_down_recording(session, 0.99)
    assert (r.short_side, r.bitrate_kbps, r.encoder.x264_preset) == (480, 4000, "ultrafast")
    window._step_down_recording(session, 0.99)  # 360p: the recording-only last rung (row 175, build 33)
    assert (r.short_side, r.bitrate_kbps) == (360, 2500) and "360p" in notes[-1][1]["detail"]
    with caplog.at_level("WARNING", logger="sprigcast.app.main_window"):
        window._step_down_recording(session, 0.99)  # already the lightest: says what's left to try
    assert "Settings" in notes[-1][1]["detail"]
    assert "already as light as it goes" in caplog.text  # always in the log too

def test_restart_now_waits_for_the_stream(window, app):
    window.streaming = object()
    try:
        window.restart_app()
        assert not app.property("sprigcast_restart")
    finally:
        window.streaming = None
    window.restart_app()
    assert app.property("sprigcast_restart")
    app.setProperty("sprigcast_restart", False)


def test_the_camera_tab_lists_speakers_off_the_window_thread(app, monkeypatch):
    """Waiting for PortAudio (busy with Settings' device scan) froze the window 300 ms on the PC."""
    import threading
    import time

    from sprigcast.app.output_page import CameraTab
    from sprigcast.sources import audio

    asked_on = []
    monkeypatch.setattr(audio, "list_playback_devices",
                        lambda rescan=False: asked_on.append(threading.current_thread()) or ["CABLE Input"])
    tab = CameraTab(_collection())
    end = time.monotonic() + 3
    while tab.sound.findData("CABLE Input") < 0 and time.monotonic() < end:
        app.processEvents()
        time.sleep(0.01)
    assert tab.sound.findData("CABLE Input") > 0 and asked_on and asked_on[0] is not threading.main_thread()


def test_preview_is_one_right_click_away_on_live(window):
    from sprigcast.app.settings_window import PREVIEW_LIVE, PREVIEW_SHOWN, preview_on

    window._set_mode("live")
    menu = window._preview_menu("horizontal", -1)
    act = next(a for a in menu.actions() if a.text() == "Preview")
    assert act.isCheckable() and act.isChecked() and act.menu() is None  # just on or off
    act.setChecked(False)
    assert not preview_on() and window._preview_mode() == "off"  # off any time, live or not
    window._set_mode("build")
    assert window._preview_mode() == "smooth"  # Build keeps drawing
    window._set_mode("live")
    window._set_preview_shown(True)
    QSettings().setValue(PREVIEW_LIVE, "light")
    window._preview_live = None
    assert window._preview_mode() == "smooth"  # Preview while live is its own setting: only on air
    window.recording = object()
    try:
        assert window._preview_mode() == "light"
    finally:
        window.recording = None
    menu.deleteLater()
    QSettings().remove(PREVIEW_LIVE)
    QSettings().remove(PREVIEW_SHOWN)


def test_live_right_click_is_one_canvas_card(window):
    """The user's pick (2026-11-27, "B"): Preview as a switch, Projector screens as buttons, Canvas… at the end."""
    from sprigcast.app.settings_window import preview_on

    window._set_mode("live")
    opened, projected = [], []
    window._open_settings = opened.append
    window.open_projector = lambda canvas, screen, *a: projected.append((canvas, screen))
    card = window._live_canvas_card("horizontal")
    texts = card.texts()
    assert texts[:3] == ["Preview", "Projector", "Screen 1 Main"] and texts[-2:] == ["Window", "Canvas…"]
    assert "Safe Zones" not in texts  # only tall canvases
    assert card.preview.isChecked()
    card.preview.setChecked(False)
    assert not preview_on()
    card.window_button.click()
    assert projected == [("horizontal", None)]
    card = window._live_canvas_card("horizontal")
    card.canvas_button.click()
    assert opened == ["Video"]
    card = window._live_canvas_card("horizontal")
    card.screen_buttons[0].click()
    assert projected[-1][1] is not None


def test_chromium_draws_pages_on_the_engines_card(monkeypatch):
    """CRGPlays, 2026-11-27: Chromium drew pages on the laptop's HD 630 while the engine drew on the GTX 1070."""
    from pathlib import Path

    from sprigcast.app import browser_host, cef_pages

    monkeypatch.delenv("SPRIGCAST_PAGES_FLAGS", raising=False)
    monkeypatch.setattr(browser_host, "_big_memory", lambda: False)
    assert "--use-adapter-luid=0,53666" in cef_pages.command(Path("p"), card=(0xD1A2, 0))  # "<high>,<low>" decimal
    assert not any("--use-adapter-luid" in a for a in cef_pages.command(Path("p")))
