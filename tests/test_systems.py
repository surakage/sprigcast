"""The Linux and macOS versions' foundation (core/systems.py): where its files go, how it saves secrets, and what it says
about the parts that aren't on Linux yet."""

import sys
from pathlib import Path

import pytest

from sprigcast.control import secret_store
from sprigcast.core import systems

on_linux = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux only")


def test_state_folder_follows_the_desktop(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    assert systems.state_dir() == tmp_path / "SprigCast"
    monkeypatch.setenv("XDG_STATE_HOME", "relative/path")  # the desktop's rule: a relative one is ignored
    assert systems.state_dir() == Path.home() / ".local" / "state" / "SprigCast"
    monkeypatch.delenv("XDG_STATE_HOME")
    assert systems.state_dir() == Path.home() / ".local" / "state" / "SprigCast"


@on_linux
def test_logs_go_to_the_state_folder_not_documents(monkeypatch, tmp_path):
    from sprigcast.app import logbook

    monkeypatch.delenv("SPRIGCAST_LOG_DIR", raising=False)
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    assert logbook.log_dir() == tmp_path / "SprigCast" / "Logs"
    monkeypatch.setenv("SPRIGCAST_LOG_DIR", str(tmp_path / "mine"))  # a folder asked for still wins
    assert logbook.log_dir() == tmp_path / "mine"


def test_words_and_folders_per_system(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    assert systems.not_yet("Virtual camera") == "unavailable: Virtual camera isn't on Linux yet"
    line = systems.start_line()
    assert line == "Linux: not built yet here: Game capture"  # X11: screens, windows and v4l2loopback camera are in
    monkeypatch.setattr(systems, "has", lambda feature: False)  # Wayland with no screen-sharing portal
    assert systems.start_line() == "Linux: not built yet here: Screen, window and game capture; Virtual camera"
    assert "Microphone" not in line and "Sound from one app" not in line
    assert systems.log_dir() == systems.state_dir() / "Logs"
    monkeypatch.setattr(sys, "platform", "darwin")
    assert systems.not_yet("Virtual camera") == "unavailable: Virtual camera isn't on macOS yet"
    assert systems.start_line().startswith("macOS: not built yet here: ")
    monkeypatch.setattr(systems, "has", lambda feature: True)  # the Mac's camera extension and ScreenCaptureKit
    assert systems.start_line() == "macOS: not built yet here: Game capture"  # not "Virtual camera" (V1 build 7)
    assert systems.log_dir() == Path.home() / "Library" / "Logs" / "SprigCast"
    monkeypatch.setattr(sys, "platform", "win32")
    assert systems.log_dir() is None  # Windows: Documents, as ever


@on_linux
def test_sound_and_capture_sources_say_not_on_linux_yet():
    from sprigcast.sources import audio, capture

    with pytest.raises(RuntimeError, match="Microphone and desktop sound isn't on Linux yet"):
        audio._pyaudio()
    with pytest.raises(RuntimeError, match="Screen, window and game capture isn't on Linux yet"):
        capture._load_backend()


@on_linux
def test_a_pc_without_a_password_store_says_so_in_plain_words(monkeypatch):
    import keyring

    from sprigcast.output import keys

    def no_store(*_args):
        raise keyring.errors.NoKeyringError("No recommended backend was available.")

    monkeypatch.setattr(keyring, "set_password", no_store)
    monkeypatch.setattr(keyring, "delete_password", no_store)
    monkeypatch.setattr(keyring, "get_password", no_store)
    with pytest.raises(RuntimeError, match="GNOME Keyring or KWallet"):
        keys.set_key("sprigcast/out-1", "live_abc")
    keys.set_key("sprigcast/out-1", "")  # nothing to remove: no error
    # The Control API's password is kept as it was, and still reads back.
    assert secret_store.protect("leafy") == "leafy" and secret_store.unprotect("leafy") == "leafy"
    assert secret_store.unprotect("keyring:abc") == ""


def test_a_keyring_value_cannot_be_read_off_linux(monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    assert secret_store.is_protected("keyring:abc") and secret_store.unprotect("keyring:abc") == ""


@on_linux
def test_general_settings_keep_their_name_across_starts(tmp_path):
    """Qt's .ini file writes the "general" group as [%General] and reads it back as "General": the optimizer's
    "offered once" flag was saved and never found again (sim PC, 2026-11-28)."""
    from PySide6.QtCore import QSettings

    path = tmp_path / "SprigCast.conf"
    path.write_text("[%General]\noptimized=true\ntheme=night\n\n[live]\nx=1\n", encoding="utf-8")  # as Qt wrote it
    q = QSettings(str(path), QSettings.Format.IniFormat)
    assert q.value("general/optimized", False, type=bool) is False  # the trouble itself
    assert systems.mend_general_settings(q) == 2
    assert q.value("general/optimized", False, type=bool) is True and q.value("general/theme") == "night"
    assert not [key for key in q.allKeys() if key.startswith("General/")] and q.value("live/x") == "1"
    q.sync()
    assert systems.mend_general_settings(QSettings(str(path), QSettings.Format.IniFormat)) in (0, 2)


def test_general_settings_are_left_alone_off_linux(monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    assert systems.mend_general_settings() == 0


def test_a_small_screen_at_a_large_text_size_is_drawn_smaller_to_fit():
    """A 1366x768 laptop at 125% has 1093x574 scaled pixels free: too short for the window (user 2026-11-28)."""
    from sprigcast.core import systems

    factor = systems.fit_scale((1093, 574), 1.25)  # 1366x768 at 125%, taskbar taken off
    assert factor is not None and 0.74 <= factor < 0.75 and 574 / factor >= systems.WINDOW_NEEDS[1] - 1
    assert systems.fit_scale((1536, 824), 1.25) is None  # a 1920x1080 screen at 125%: room enough
    # A 768-high screen at 100% has 728 free: the status bar sat behind the taskbar (sim PC, 2026-11-28).
    assert systems.fit_scale((1366, 728), 1.0) == systems.fit_scale((1024, 728), 1.0) == 0.943
    assert systems.fit_scale((1920, 1040), 1.0) is None
    assert systems.fit_scale((683, 344), 2.0) == 0.45  # never under 0.9 of the screen's real pixels
    # Big screens at 100% are drawn larger, never past twice; a scaling the person picked is left alone.
    assert systems.fit_scale((2560, 1400), 1.0) == 1.3  # 1440p
    assert systems.fit_scale((3840, 2120), 1.0) == 2.0  # 4K
    assert systems.fit_scale((5120, 1400), 1.0) == 1.3  # ultrawide: held by its height
    assert systems.fit_scale((1920, 1160), 1.0) is None  # 1920x1200: near enough
    assert systems.fit_scale((2560, 1400), 1.5) is None  # 4K at 150%: the person's own choice
    env = {}
    assert systems.shrink_to_fit(env, ((1093, 574), 1.25), "win32") == env["QT_SCALE_FACTOR"]
    assert systems.shrink_to_fit({"QT_SCALE_FACTOR": "1"}, ((1093, 574), 1.25), "win32") is None  # the user's own
    assert systems.shrink_to_fit({}, ((1093, 574), 1.25), "linux") is None


def test_a_small_scaled_screen_on_linux_is_fitted_once_qt_knows_the_screen():
    """Ubuntu test PC, 2026-11-28: 1920x1080 at 150% and 200% gave SprigCast 1280x720 and 960x540, and the window
    ran off every edge. Linux can only say how big the screen is once the app is made."""
    from sprigcast.core import systems

    class Area:
        def __init__(self, w, h):
            self.w, self.h = w, h

        def width(self):
            return self.w

        def height(self):
            return self.h

    class Screen:
        def __init__(self, w, h, ratio, whole=None):
            self.area, self.ratio = Area(w, h), ratio
            self.whole = Area(*(whole or (w, h + 32)))  # the desktop said what its bars take, unless given

        def geometry(self):
            return self.whole

        def availableGeometry(self):  # noqa: N802 (Qt's name)
            return self.area

        def devicePixelRatio(self):  # noqa: N802
            return self.ratio

    env = {}
    factor = systems.shrink_after_start(Screen(1280, 720, 1.5), env, "linux")
    assert factor == env["QT_SCALE_FACTOR"] and 720 / float(factor) >= systems.WINDOW_NEEDS[1] - 1
    twice = systems.shrink_after_start(Screen(960, 540, 2.0), {}, "linux")
    assert 540 / float(twice) >= systems.WINDOW_NEEDS[1] - 1 and 960 / float(twice) >= systems.WINDOW_NEEDS[0]
    assert float(twice) * 2.0 >= systems.SMALLEST_DRAWN  # still at least 0.9 of the screen's real pixels
    assert systems.shrink_after_start(Screen(1920, 1048, 1.0), {}, "linux") is None  # room enough
    assert systems.shrink_after_start(Screen(1280, 720, 1.5), {"QT_SCALE_FACTOR": "1"}, "linux") is None  # the user's own
    assert systems.shrink_after_start(Screen(1280, 720, 1.5), {}, "win32") is None  # Windows fitted before the app
    assert systems.shrink_after_start(None, {}, "linux") is None
    assert systems.shrink_after_start(Screen(1280, 720, 1.5), {}, "darwin") is not None
    # Wayland doesn't say what the dock and top bar take: 1024x768 was cut beside the dock (958 free across)
    unknown = systems.shrink_after_start(Screen(1024, 768, 1.0, whole=(1024, 768)), {}, "linux")
    assert 958 / float(unknown) >= systems.WINDOW_NEEDS[0] - 6 and float(unknown) >= systems.SMALLEST_DRAWN
    assert systems.shrink_after_start(Screen(1920, 1080, 1.0, whole=(1920, 1080)), {}, "linux") is None
    # Only the top bar said (build 23, 1024x768): the dock is still allowed for, so the window fits across.
    top_only = systems.shrink_after_start(Screen(1024, 720, 1.0, whole=(1024, 768)), {}, "linux")
    assert 954 / float(top_only) >= systems.LINUX_WINDOW_NEEDS[0] - 1
    at_125 = systems.shrink_after_start(Screen(819, 566, 1.25, whole=(819, 614)), {}, "linux")
    assert float(at_125) == max(round(749 / systems.LINUX_WINDOW_NEEDS[0], 3), systems.SMALLEST_DRAWN / 1.25)
    assert 749 / float(at_125) >= 1036  # the Live window with Ubuntu Sans 11 still fits across beside the dock


def test_the_app_made_again_draws_at_the_fitted_scale():
    """Qt reads the scale when an app is made, so main.py lets the first one go and makes another."""
    import subprocess
    import sys

    code = ("import os, sys\n"
            "from PySide6.QtWidgets import QApplication\n"
            "app = QApplication(sys.argv)\n"
            "before = app.primaryScreen().devicePixelRatio()\n"
            "os.environ['QT_SCALE_FACTOR'] = '0.8'\n"
            "app.shutdown(); del app\n"
            "app = QApplication(sys.argv)\n"
            "print(before, app.primaryScreen().devicePixelRatio())\n")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120,
                         env={**__import__("os").environ, "QT_QPA_PLATFORM": "offscreen", "QT_SCALE_FACTOR": ""})
    assert out.stdout.split() == ["1.0", "0.8"], out.stderr[-400:]


def test_the_app_made_again_is_named_again(monkeypatch):
    """Letting the first app go loses the desktop name Qt was given (GNOME then said "python3", row 100): main.py
    names the app again after making it again."""
    import inspect

    from sprigcast.app import main

    source = inspect.getsource(main)
    remade = source.index("refit = systems.shrink_after_start")
    after = source[remade:source.index("app.setApplicationName", remade)]
    assert "linux_desktop.name_app()" in after


def test_mac_and_linux_run_the_engines_parts_that_need_no_direct3d(monkeypatch, tmp_path):
    """User 2026-12-05: "transfer ... whatever needs to move over" to the new engine. Off Windows the engine's player,
    mixer, sound filters and writers run (libsprigcore.dylib / .so); Python still draws."""
    from sprigcast import sprigcore

    for name in ("SPRIGCAST_ENGINE", "SPRIGCAST_NO_NATIVE_PARTS", "SPRIGCAST_MEDIA_LIB"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(sprigcore, "_python_only", False)
    monkeypatch.setattr(sys, "platform", "darwin")
    assert sprigcore.native_parts() and sprigcore.engine_choice() == "python"  # parts yes, drawing still Python
    assert sprigcore.parts_path().name == "libsprigcore.dylib" and sprigcore.parts_path().parent.name == "engine"
    monkeypatch.setattr(sys, "platform", "linux")
    assert sprigcore.parts_path().name == "libsprigcore.so"
    monkeypatch.setenv("SPRIGCAST_MEDIA_LIB", str(tmp_path / "mine.so"))
    assert sprigcore.parts_path() == tmp_path / "mine.so"
    monkeypatch.setenv("SPRIGCAST_NO_NATIVE_PARTS", "1")  # the off switch
    assert not sprigcore.native_parts()
    monkeypatch.delenv("SPRIGCAST_NO_NATIVE_PARTS")
    monkeypatch.setenv("SPRIGCAST_ENGINE", "python")
    assert not sprigcore.native_parts()
    monkeypatch.delenv("SPRIGCAST_ENGINE")
    monkeypatch.setattr(sprigcore, "_python_only", True)  # safe mode
    assert not sprigcore.native_parts()


def test_the_macs_ffmpeg_libraries_are_found_where_its_wheel_keeps_them(tmp_path):
    """PyAV's Mac wheels keep FFmpeg in av/.dylibs: without looking there the Mac's engine parts never started."""
    import types

    from sprigcast import sprigcore

    package = tmp_path / "av"
    (package / ".dylibs").mkdir(parents=True)
    (package / "__init__.py").write_text("")
    (package / ".dylibs" / "libavcodec.61.19.100.dylib").write_bytes(b"")
    fake = types.ModuleType("av")
    fake.__file__ = str(package / "__init__.py")
    sprigcore._ffmpeg_file.cache_clear()
    try:
        assert sprigcore._ffmpeg_file(fake, "avcodec").endswith("libavcodec.61.19.100.dylib")
    finally:
        sprigcore._ffmpeg_file.cache_clear()


def test_a_preview_on_a_retina_screen_is_copied_at_most_720p_worth():
    """2018 MacBook Pro, V1 build 7 (2026-12-05): the 1080p canvas copied whole 30 times a second for a Retina
    preview, graphics card at 100% with nothing live."""
    from sprigcast.app.main_window import SHARP_PREVIEW_PIXELS, sharp_screen_cap

    cap = sharp_screen_cap(900, 506, 2.0, "darwin")  # a 900x506 preview on a Retina screen: 1800x1012 pixels
    assert cap < 1.0 and (900 * 2 * cap) * (506 * 2 * cap) <= SHARP_PREVIEW_PIXELS * 1.01
    assert 900 * 2 * cap >= 900  # never under one pixel a point
    assert sharp_screen_cap(900, 506, 2.0, "win32") == 1.0  # Windows: the native engine copies on the card
    assert sharp_screen_cap(900, 506, 1.0, "darwin") == 1.0  # an ordinary screen: as before
    assert sharp_screen_cap(400, 225, 2.0, "linux") == 1.0  # a small preview: all its pixels
