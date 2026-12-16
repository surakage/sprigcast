"""On a Linux desktop SprigCast has its name, icon and launcher entry (GNOME called it "python3", 2026-11-28)."""
import os

from sprigcast.app import linux_desktop
from sprigcast.core import systems


def _env(tmp_path, launcher=True):
    folder = tmp_path / "Sprig Cast $1"
    folder.mkdir(exist_ok=True)
    file = folder / "SprigCast"
    if launcher:
        file.write_text("#!/bin/sh\n")
    return {"HOME": str(tmp_path), linux_desktop.LAUNCHER_ENV: str(file)}


def test_the_entry_is_written_once_and_follows_the_folder(tmp_path, monkeypatch):
    monkeypatch.setattr(systems, "is_linux", lambda: True)
    env = _env(tmp_path)
    path = linux_desktop.keep_entry("/x/logo.svg", env)
    assert path == tmp_path / ".local/share/applications/sprigcast.desktop"
    text = path.read_text()
    assert "Name=SprigCast\n" in text and "Icon=/x/logo.svg\n" in text and "Terminal=false\n" in text
    assert f'Exec="{tmp_path}/Sprig Cast \\$1/SprigCast"\n' in text
    assert f"StartupWMClass={linux_desktop.APP_ID}\n" in text
    assert linux_desktop.keep_entry("/x/logo.svg", env) is None  # already right: not written again
    moved = tmp_path / "elsewhere"
    moved.mkdir()
    (moved / "SprigCast").write_text("#!/bin/sh\n")
    env[linux_desktop.LAUNCHER_ENV] = str(moved / "SprigCast")
    assert linux_desktop.keep_entry("/x/logo.svg", env) == path and "elsewhere" in path.read_text()
    assert not list(path.parent.glob("*.new"))


def test_nothing_is_written_from_source_or_on_other_systems(tmp_path, monkeypatch):
    monkeypatch.setattr(systems, "is_linux", lambda: True)
    assert linux_desktop.keep_entry("/x/logo.svg", {"HOME": str(tmp_path)}) is None  # from source: no launcher
    assert linux_desktop.keep_entry("/x/logo.svg", _env(tmp_path, launcher=False)) is None  # launcher gone
    monkeypatch.setattr(systems, "is_linux", lambda: False)
    assert linux_desktop.keep_entry("/x/logo.svg", _env(tmp_path)) is None
    assert not linux_desktop.name_app()
    assert not (tmp_path / ".local").exists()


def test_a_folder_that_cannot_be_written_is_only_noted(tmp_path, monkeypatch):
    monkeypatch.setattr(systems, "is_linux", lambda: True)
    env = _env(tmp_path)
    (tmp_path / ".local").write_text("a file where the folder should be")
    assert linux_desktop.keep_entry("/x/logo.svg", env) is None


def test_the_app_names_its_entry_and_the_launcher_says_where_it_is(monkeypatch):
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    monkeypatch.setattr(systems, "is_linux", lambda: True)
    before = QGuiApplication.desktopFileName()
    try:
        assert linux_desktop.name_app() and QGuiApplication.desktopFileName() == linux_desktop.APP_ID
    finally:
        QGuiApplication.setDesktopFileName(before)
    script = open(os.path.join(os.path.dirname(__file__), "..", "packaging", "build_unix.sh")).read()
    assert f'{linux_desktop.LAUNCHER_ENV}="${{APPIMAGE:-$here/SprigCast}}" exec' in script


def test_cpu_drawing_leaves_a_core_for_the_window(monkeypatch):
    """Mesa's CPU drawing took every core and the window didn't answer for 5.7 s (sim PC, 2026-11-28)."""
    monkeypatch.setattr(systems, "is_linux", lambda: True)
    env = {}
    assert systems.spare_a_core(env, cores=4) == "3" and env == {"LP_NUM_THREADS": "3"}
    assert systems.spare_a_core({"LP_NUM_THREADS": "8"}, cores=4) is None  # someone chose: left alone
    assert systems.spare_a_core({}, cores=1) is None
    monkeypatch.setattr(systems, "is_linux", lambda: False)
    env = {}
    assert systems.spare_a_core(env, cores=8) is None and env == {}


def test_say_desktop_names_xwayland_wayland_and_x11():
    from sprigcast.app.linux_desktop import say_desktop

    wl = {"XDG_SESSION_TYPE": "wayland", "XDG_CURRENT_DESKTOP": "ubuntu:GNOME", "WAYLAND_DISPLAY": "wayland-0"}
    assert say_desktop("xcb", wl) == "desktop: ubuntu:GNOME, wayland session; SprigCast's windows use XWayland (Qt xcb)"
    assert "use Wayland (Qt wayland)" in say_desktop("wayland", wl)
    assert "x11 session; SprigCast's windows use X11 (Qt xcb)" in say_desktop("xcb", {"XDG_SESSION_TYPE": "x11"})
    assert "desktop: unknown, wayland session" in say_desktop("wayland", {"WAYLAND_DISPLAY": "wayland-0"})


def test_helpers_name_themselves_for_the_dock():
    from pathlib import Path

    src = Path(__file__).resolve().parents[1] / "src" / "sprigcast" / "app"
    # (Web pages run in SprigCastPages now, not a Python helper: browser_helper.py only talks to it.)
    assert "linux_desktop.name_app()" in (src / "plugin_helper.py").read_text(encoding="utf-8")


def test_wayland_desktops_run_sprigcasts_windows_through_xwayland(monkeypatch):
    monkeypatch.setattr(systems, "is_linux", lambda: True)
    env = {"WAYLAND_DISPLAY": "wayland-0", "XDG_SESSION_TYPE": "wayland", "DISPLAY": ":0"}
    assert linux_desktop.prefer_xwayland(env) and env["QT_QPA_PLATFORM"] == "xcb"
    for kept in ({"QT_QPA_PLATFORM": "wayland"}, {"SPRIGCAST_NATIVE_WAYLAND": "1"}, {"DISPLAY": ""}):
        env = {"WAYLAND_DISPLAY": "wayland-0", "DISPLAY": ":0", **kept}
        before = dict(env)
        assert not linux_desktop.prefer_xwayland(env) and env == before
    env = {"XDG_SESSION_TYPE": "x11", "DISPLAY": ":0"}
    assert not linux_desktop.prefer_xwayland(env) and "QT_QPA_PLATFORM" not in env
    monkeypatch.setattr(systems, "is_linux", lambda: False)
    assert not linux_desktop.prefer_xwayland({"WAYLAND_DISPLAY": "w", "DISPLAY": ":0"})


def test_an_appimage_keeps_its_logo_outside_its_moving_mount(tmp_path, monkeypatch):
    """A1 (2026-12-09): an AppImage's files sit under /tmp/.mount_... which changes each run, so the launcher
    entry points at a logo copied into the desktop's own icons folder, by its theme name."""
    monkeypatch.setattr(systems, "is_linux", lambda: True)
    logo = tmp_path / "mount" / "logo.svg"
    logo.parent.mkdir()
    logo.write_text("<svg/>")
    env = _env(tmp_path)
    env["APPIMAGE"] = env[linux_desktop.LAUNCHER_ENV]
    path = linux_desktop.keep_entry(str(logo), env)
    assert f"Icon={linux_desktop.APP_ID}\n" in path.read_text()
    kept = tmp_path / ".local/share/icons/hicolor/scalable/apps" / f"{linux_desktop.APP_ID}.svg"
    assert kept.read_text() == "<svg/>"
    logo.unlink()  # the next run's mount is somewhere else; a missing logo leaves the kept one alone
    assert linux_desktop.keep_entry(str(logo), env) is None and kept.read_text() == "<svg/>"
