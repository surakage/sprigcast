"""Each system shows only what works there (user 2026-11-29): features that aren't on a system are hidden, not
shown as "not available", and the ones a Mac or Linux has its own way of doing use that way."""

import sys

from sprigcast.core import systems

REAL_HAS, REAL_RUNS_HERE = systems.has, systems.runs_here  # taken when the file loads: conftest offers everything during each test


def _as(monkeypatch, platform):
    monkeypatch.setattr(sys, "platform", platform)
    monkeypatch.setattr(systems, "has", REAL_HAS)
    monkeypatch.setattr(systems, "runs_here", REAL_RUNS_HERE)


def test_windows_has_everything_and_others_only_theirs(monkeypatch):
    from sprigcast.output import enhanced

    monkeypatch.setattr(enhanced, "_CHIP", [False])  # an Intel Mac (an Apple chip's is in test_mac_enhanced.py)
    monkeypatch.delenv("SPRIGCAST_TRY_ENHANCED", raising=False)
    _as(monkeypatch, "win32")
    assert all(systems.has(f) for f in ("virtual_camera", "screen_capture", "process_priority",
                                        "enhanced_broadcasting"))
    for other in ("darwin", "linux"):
        _as(monkeypatch, other)
        assert not systems.has("enhanced_broadcasting")
        assert systems.has("virtual_camera") == (other == "linux")  # v4l2loopback; a Mac's only in a build that carries it (test_mac_camera.py)
        assert systems.has("sound")  # anything not listed is everywhere


def test_add_menu_and_settings_leave_out_what_isnt_here(monkeypatch):
    from sprigcast.app import main_window, settings_window
    from sprigcast.sources import app_audio

    _as(monkeypatch, "linux")
    assert not main_window.kind_here("display_capture") and not main_window.kind_here("game_capture")
    assert main_window.kind_here("camera") and main_window.kind_here("android_screen")
    labels = [label for label, _where, _x in settings_window.searchable()]
    assert "Process priority" not in labels and "Twitch Enhanced Broadcasting" not in labels
    assert "Theme" in labels
    assert "games" not in [t.key for t in app_audio.sound_types()]  # pick the game by name instead
    _as(monkeypatch, "win32")
    assert main_window.kind_here("game_capture") and "games" in [t.key for t in app_audio.sound_types()]


def test_windows_only_store_plugins_arent_offered_elsewhere(monkeypatch):
    from sprigcast import plugin_store

    plugin_store._headers.clear()
    _as(monkeypatch, "linux")
    assert "now_playing" not in [p.id for p in plugin_store.catalog()]
    _as(monkeypatch, "win32")
    assert "now_playing" in [p.id for p in plugin_store.catalog()]


def test_start_at_sign_in_on_a_mac_and_linux(tmp_path, monkeypatch):
    from sprigcast.app import autostart

    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    for platform, where in (("linux", tmp_path / ".config" / "autostart" / "sprigcast.desktop"),
                            ("darwin", tmp_path / "Library" / "LaunchAgents" / "com.slothbloom.sprigcast.plist")):
        monkeypatch.setattr(sys, "platform", platform)
        autostart._known = None
        assert autostart.supported() and not autostart.enabled(fresh=True)
        autostart.set_enabled(True)
        assert where.is_file() and autostart.enabled(fresh=True)
        assert "--minimized" in where.read_text()
        autostart.set_enabled(False)
        assert not where.exists() and not autostart.enabled(fresh=True)
