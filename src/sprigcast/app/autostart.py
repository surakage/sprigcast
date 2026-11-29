"""Start SprigCast when Windows starts, and start it minimised.

"Start with Windows" is a value under HKEY_CURRENT_USER\\...\\Run, the same place Task Manager's
Startup apps tab lists and can switch off, so the registry is the only record of it. An installed copy
runs SprigCast.exe (the launcher next to the bundled Python, no console window) with ``--minimized``;
a copy run from source uses pythonw.exe with ``-m sprigcast.app.main --minimized``. Either way a Windows
start never puts a window in front of you.

A Mac starts it with a LaunchAgent (~/Library/LaunchAgents/com.slothbloom.sprigcast.plist, which System Settings
lists under Login Items), and Linux with an autostart entry (~/.config/autostart/sprigcast.desktop, the
freedesktop way every desktop follows). Both run the app's own launcher with --minimized.

"Start minimised" is a setting for every start, picked in Settings → General.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE = "SprigCast"
MINIMIZED_FLAG = "--minimized"
START_MINIMIZED = "general/start_minimized"


MAC_LABEL = "com.slothbloom.sprigcast"


def supported() -> bool:
    return sys.platform in ("win32", "darwin") or sys.platform.startswith("linux")


def entry_file() -> Path | None:
    """Where a Mac or Linux keeps the start-at-sign-in entry (None on Windows: the registry)."""
    if sys.platform == "darwin":
        return Path.home() / "Library" / "LaunchAgents" / f"{MAC_LABEL}.plist"
    if sys.platform.startswith("linux"):
        base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
        return base / "autostart" / "sprigcast.desktop"
    return None


def unix_command() -> list[str]:
    """What a Mac or Linux runs at sign-in: the app's launcher (SprigCast.app/Contents/MacOS/SprigCast, or the
    Linux download's SprigCast next to its python folder), or this Python from a source copy."""
    exe = Path(sys.executable)
    try:
        home = exe.resolve().parents[2]  # .../python/bin/python3.12 -> the folder holding python/
    except IndexError:
        home = exe.parent
    for launcher in (home.parent / "MacOS" / "SprigCast", home / "SprigCast"):
        if launcher.is_file() and os.access(launcher, os.X_OK):
            return [str(launcher), MINIMIZED_FLAG]
    return [str(exe), "-m", "sprigcast.app.main", MINIMIZED_FLAG]


def entry_text(argv: list[str]) -> str:
    """The LaunchAgent plist (Mac) or .desktop entry (Linux) that runs argv at sign-in."""
    if sys.platform == "darwin":
        from html import escape

        args = "".join(f"<string>{escape(a)}</string>" for a in argv)
        return ('<?xml version="1.0" encoding="UTF-8"?>\n'
                '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" '
                '"http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n'
                f'<plist version="1.0"><dict><key>Label</key><string>{MAC_LABEL}</string>'
                f'<key>ProgramArguments</key><array>{args}</array>'
                '<key>RunAtLoad</key><true/><key>ProcessType</key><string>Interactive</string></dict></plist>\n')
    quoted = " ".join('"' + a.replace("\\", "\\\\").replace('"', '\\"') + '"' for a in argv)
    return ("[Desktop Entry]\nType=Application\nName=SprigCast\n"
            f"Exec={quoted}\nX-GNOME-Autostart-enabled=true\nTerminal=false\n")


def command() -> str:
    """The command line Windows runs at sign-in."""
    exe = Path(sys.executable)
    launcher = exe.with_name("SprigCast.exe")
    # In a development checkout's virtual environment "SprigCast.exe" is pip's console script for `sprigcast`
    # (Windows names aren't case-sensitive): it would start with a console window. Only the installed one counts.
    in_venv = (exe.parent.parent / "pyvenv.cfg").exists()
    if launcher.exists() and not in_venv:
        return f'"{launcher}" {MINIMIZED_FLAG}'
    windowless = exe.with_name("pythonw.exe")
    if windowless.exists():
        exe = windowless
    return f'"{exe}" -m sprigcast.app.main {MINIMIZED_FLAG}'


_known: bool | None = None  # what the registry said last (read at start-up, kept up to date by set_enabled)


def enabled(fresh: bool = False) -> bool:
    """Whether Windows starts SprigCast. Read once (at start-up, off the window's thread: see refresh) and then
    remembered: read again when Settings → General was made, it was 141 ms of the warm-up while live on the PC
    (2026-11-18). fresh: read the registry again."""
    global _known
    if not supported():
        return False
    if _known is not None and not fresh:
        return _known
    entry = entry_file()
    if entry is not None:
        _known = entry.is_file()
        return _known
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            winreg.QueryValueEx(key, VALUE)
        _known = True
    except OSError:
        _known = False
    return _known


def set_enabled(on: bool) -> None:
    """Add or remove the Run entry. Raises OSError if Windows refuses."""
    if not supported():
        return
    global _known
    entry = entry_file()
    if entry is not None:
        _known = None
        if on:
            entry.parent.mkdir(parents=True, exist_ok=True)
            entry.write_text(entry_text(unix_command()), encoding="utf-8")
        elif entry.exists():
            entry.unlink()
        _known = bool(on)
        return
    import winreg

    _known = None  # read again next time, should this fail part way
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
        if on:
            winreg.SetValueEx(key, VALUE, 0, winreg.REG_SZ, command())
        else:
            try:
                winreg.DeleteValue(key, VALUE)
            except FileNotFoundError:
                pass
    _known = bool(on)


def refresh() -> None:
    """Keep the Run entry pointing at this copy of SprigCast (the folder or Python may have moved)."""
    try:
        if enabled():
            set_enabled(True)
    except OSError:
        pass


def start_minimized(argv: list[str]) -> bool:
    from PySide6.QtCore import QSettings

    return MINIMIZED_FLAG in argv or QSettings().value(START_MINIMIZED, False, type=bool)
