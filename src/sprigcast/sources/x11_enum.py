"""Screens and windows on Linux (X11), for Display Capture and Window Capture, as win32_enum does on Windows.

Screens come from RandR's monitor list (one entry per screen, with where it sits on the desktop), windows from the
window manager's list (_NET_CLIENT_LIST), each with its title (_NET_WM_NAME) and program (_NET_WM_PID, then
/proc/<pid>/comm). python-xlib speaks X11 in Python: nothing to build. Each call opens its own connection, so the
window's thread and a capture thread never share one (python-xlib isn't safe across threads).

Wayland lets no app see another's windows, so there it is not offered (supported()).
"""

from __future__ import annotations

import logging
import os
import sys

from sprigcast.sources.win32_enum import MonitorInfo, WindowInfo

log = logging.getLogger(__name__)

SKIPPED_TYPES = ("_NET_WM_WINDOW_TYPE_DOCK", "_NET_WM_WINDOW_TYPE_DESKTOP", "_NET_WM_WINDOW_TYPE_SPLASH",
                 "_NET_WM_WINDOW_TYPE_TOOLBAR", "_NET_WM_WINDOW_TYPE_NOTIFICATION")


def here() -> bool:
    """Whether screen and window capture go through X11 here (Linux). Tests of the Windows path turn it off."""
    return sys.platform.startswith("linux")


def supported(environ=None) -> bool:
    """An X11 session: on Wayland no app can see the screen or another app's windows this way."""
    env = os.environ if environ is None else environ
    if env.get("WAYLAND_DISPLAY") or env.get("XDG_SESSION_TYPE", "").lower() == "wayland":
        return False
    return bool(env.get("DISPLAY"))


def _open():
    from Xlib import display

    return display.Display()


def list_monitors() -> list[MonitorInfo]:
    """Each screen with its place on the desktop; the primary one is Monitor 1, as on Windows."""
    if not supported():
        return []
    try:
        d = _open()
    except Exception as exc:  # noqa: BLE001 (no X server to talk to)
        log.info("screens: X11 can't be reached (%s)", exc)
        return []
    try:
        root = d.screen().root
        found = []
        try:
            for m in root.xrandr_get_monitors().monitors:
                found.append((not m.primary, m.x, m.y, m.width_in_pixels, m.height_in_pixels, d.get_atom_name(m.name),
                              bool(m.primary)))
        except Exception:  # noqa: BLE001 (no RandR 1.5: the whole desktop as one screen)
            geo = root.get_geometry()
            found.append((False, 0, 0, geo.width, geo.height, "screen", True))
        found.sort(key=lambda m: (m[0], m[1], m[2]))  # the primary first, then left to right
        if found and not any(m[6] for m in found):
            first = found[0]
            found[0] = (False, *first[1:6], True)  # none marked primary: the first one is
        return [MonitorInfo(index=i + 1, name=str(name or f"Screen {i + 1}"), width=int(w), height=int(h),
                            primary=primary, x=int(x), y=int(y))
                for i, (_order, x, y, w, h, name, primary) in enumerate(found)]
    finally:
        d.close()


def _process(pid: int) -> str:
    """The program's file name, as PulseAudio names an app's sound (application.process.binary), so a window
    capture's own sound finds the same app. /proc/<pid>/comm (cut to 15 letters) when the file can't be read."""
    try:
        return os.path.basename(os.readlink(f"/proc/{pid}/exe"))
    except OSError:
        pass
    try:
        with open(f"/proc/{pid}/comm", encoding="utf-8", errors="replace") as f:
            return f.read().strip()
    except OSError:
        return ""


def _app(window) -> str:
    """The program's own name for itself: the class half of WM_CLASS ("Firefox", "obs")."""
    try:
        got = window.get_wm_class()
    except Exception:  # noqa: BLE001
        return ""
    return str(got[1]) if got and len(got) > 1 and got[1] else ""


def _title(d, window) -> str:
    try:
        prop = window.get_full_property(d.intern_atom("_NET_WM_NAME"), d.intern_atom("UTF8_STRING"))
        if prop is not None and prop.value:
            value = prop.value
            return (value.decode("utf-8", "replace") if isinstance(value, bytes) else str(value)).strip()
        name = window.get_wm_name()
        return (name.decode("latin-1") if isinstance(name, bytes) else str(name or "")).strip()
    except Exception:  # noqa: BLE001 (the window closed while it was asked)
        return ""


def list_windows(include_own: bool = False) -> list[WindowInfo]:
    """The windows the window manager lists, newest last, that have a title; not docks, panels or the desktop.
    include_own: SprigCast's own windows too."""
    if not supported():
        return []
    try:
        d = _open()
    except Exception as exc:  # noqa: BLE001
        log.info("windows: X11 can't be reached (%s)", exc)
        return []
    own = os.getpid()
    out: list[WindowInfo] = []
    try:
        root = d.screen().root
        listed = root.get_full_property(d.intern_atom("_NET_CLIENT_LIST"), 0)
        ids = list(listed.value) if listed is not None else []
        type_atom, pid_atom = d.intern_atom("_NET_WM_WINDOW_TYPE"), d.intern_atom("_NET_WM_PID")
        skipped = {d.intern_atom(name) for name in SKIPPED_TYPES}
        for xid in ids:
            try:
                window = d.create_resource_object("window", int(xid))
                kinds = window.get_full_property(type_atom, 0)
                if kinds is not None and any(k in skipped for k in kinds.value):
                    continue
                title = _title(d, window)
                if not title:
                    continue
                got = window.get_full_property(pid_atom, 0)
                pid = int(got.value[0]) if got is not None and len(got.value) else 0
                if pid == own and not include_own:
                    continue
                out.append(WindowInfo(hwnd=int(xid), title=title, process=_process(pid) if pid else "",
                                      app=_app(window), pid=pid))
            except Exception:  # noqa: BLE001 (closed while it was being looked at)
                continue
    finally:
        d.close()
    return out


def window_alive(xid: int) -> bool:
    if not supported():
        return False
    try:
        d = _open()
    except Exception:  # noqa: BLE001
        return False
    try:
        d.create_resource_object("window", int(xid)).get_geometry()
        return True
    except Exception:  # noqa: BLE001 (BadWindow: it's gone)
        return False
    finally:
        d.close()
