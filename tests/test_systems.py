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
    assert line.startswith("Linux: not built yet here: ") and all(part in line for part in systems.NOT_YET)
    assert systems.log_dir() == systems.state_dir() / "Logs"
    monkeypatch.setattr(sys, "platform", "darwin")
    assert systems.not_yet("Virtual camera") == "unavailable: Virtual camera isn't on macOS yet"
    assert systems.start_line().startswith("macOS: not built yet here: ")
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
    env = {}
    assert systems.shrink_to_fit(env, ((1093, 574), 1.25), "win32") == env["QT_SCALE_FACTOR"]
    assert systems.shrink_to_fit({"QT_SCALE_FACTOR": "1"}, ((1093, 574), 1.25), "win32") is None  # the user's own
    assert systems.shrink_to_fit({}, ((1093, 574), 1.25), "linux") is None
