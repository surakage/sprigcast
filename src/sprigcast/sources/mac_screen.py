"""Screens and windows on a Mac, for Display Capture and Window Capture, through ScreenCaptureKit.

SprigCast's small helper (packaging/unix/mac_screen.m, Contents/Helpers/SprigCastScreen.app in the app) lists what can be
captured and captures one screen or one window. Its pictures go into a shared file it makes (three slots of 32-bit
BGRA), so a 1080p60 screen never crosses a pipe; its stdout says which slot holds each new picture. The helper
stops when its stdin closes, so it never outlives SprigCast.

macOS asks the person once before an app may record the screen (Privacy & Security > Screen & System Audio
Recording). Until they allow it, the helper is refused and the source's status says what to switch on.
"""

from __future__ import annotations

import json
import logging
import mmap
import os
import subprocess
import sys
import threading
import time
import weakref
from pathlib import Path

import numpy as np

from sprigcast.sources.win32_enum import MonitorInfo, WindowInfo

log = logging.getLogger(__name__)

HELPER = "SprigCastScreen"
ENV = "SPRIGCAST_SCREEN_HELPER"  # another helper, for tests and development
LIST_TTL_S = 2.0  # a picker opening and a source starting share one listing
REFUSED = ("refused: allow SprigCast under System Settings > Privacy & Security > Screen & System Audio Recording, "
           "then start SprigCast again")
EXITS = {2: "waiting for target", 3: REFUSED}

_lock = threading.Lock()
# Guards _refreshing only: _lock is held by a listing while the helper runs (0.5-1 s), and the UI thread waited on
# it here (Maple, 0.6 test build 4: the Display Capture pop-up froze 751 ms in _refresh_later).
_refresh_lock = threading.Lock()
_listed: dict[bool, tuple[float, dict]] = {}
_refreshing: set[bool] = set()
_said: set[str] = set()


def here() -> bool:
    """Whether screen and window capture go through ScreenCaptureKit here (a Mac)."""
    return sys.platform == "darwin"


def helper_path() -> Path | None:
    """The helper inside SprigCast.app (Contents/Helpers/SprigCastScreen.app), or ENV's."""
    given = os.environ.get(ENV)
    if given:
        return Path(given) if Path(given).exists() else None
    try:
        contents = Path(sys.executable).resolve().parents[3]  # Contents/Resources/python/bin/python3.12
    except IndexError:
        return None
    # Its own background-only app in Contents/Helpers (no Dock icon, row 196); builds before 34 had it in MacOS.
    for found in (contents / "Helpers" / f"{HELPER}.app" / "Contents" / "MacOS" / HELPER, contents / "MacOS" / HELPER):
        if found.exists():
            return found
    return None


def supported() -> bool:
    return here() and helper_path() is not None


def _say_once(text: str) -> None:
    if text not in _said:
        _said.add(text)
        log.info("Mac screens: %s", text)


def _on_ui_thread() -> bool:
    return threading.current_thread() is threading.main_thread()


def _refresh_later(include_own: bool) -> None:
    """A new listing on a worker; the next ask gets it."""
    with _refresh_lock:
        if include_own in _refreshing:
            return
        _refreshing.add(include_own)

    def job() -> None:
        try:
            listing(include_own, fresh=True)
        finally:
            with _refresh_lock:
                _refreshing.discard(include_own)

    threading.Thread(target=job, name="mac-screen-list", daemon=True).start()


def _allowed() -> bool:
    """macOS already lets SprigCast record the screen. Asks nothing: listing before then would bring up the
    permission question for someone who opened + Add for a camera."""
    try:
        import ctypes
        import ctypes.util

        graphics = ctypes.cdll.LoadLibrary(ctypes.util.find_library("CoreGraphics") or
                                           "/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")
        graphics.CGPreflightScreenCaptureAccess.restype = ctypes.c_bool
        return bool(graphics.CGPreflightScreenCaptureAccess())
    except (OSError, AttributeError):
        return False


def warm() -> None:
    """List on a worker (+ Add opening), so the Display or Window capture card opens without waiting on the helper."""
    if not here() or helper_path() is None:
        return
    kept = _listed.get(False)
    if kept is not None and time.monotonic() - kept[0] < LIST_TTL_S:
        return
    if kept is None and not _allowed():
        return
    _refresh_later(False)


def listing(include_own: bool = False, fresh: bool = False, windows: bool = False) -> dict:
    """{"displays": [...], "windows": [...]} from the helper, kept LIST_TTL_S. Empty lists when it can't list.

    On the UI thread a held listing comes back at once, however old, and a new one is made on a worker: the
    helper's listing held the Display capture card 0.5-1.1 s on the Mac (build 32, row 189). windows: the caller
    needs the windows, so a held listing without any isn't reused (Window capture said "no windows" on the Mac
    from one, build 34, row 210)."""
    helper = helper_path()
    if helper is None:
        return {"displays": [], "windows": []}
    if not fresh and _on_ui_thread():
        kept = _listed.get(include_own)
        if kept is not None and kept[1].get("displays") and (kept[1].get("windows") or not windows):
            if time.monotonic() - kept[0] >= LIST_TTL_S:
                _refresh_later(include_own)
            return kept[1]
    with _lock:
        kept = _listed.get(include_own)
        if kept is not None and not fresh and time.monotonic() - kept[0] < LIST_TTL_S:
            return kept[1]
        args = [str(helper), "list", *(["--own"] if include_own else [])]
        got: dict = {"displays": [], "windows": []}
        try:
            done = subprocess.run(args, capture_output=True, timeout=15, stdin=subprocess.DEVNULL)
            if done.returncode == 0:
                got = json.loads(done.stdout.decode("utf-8", "replace").strip() or "{}")
                got.setdefault("displays", [])
                got.setdefault("windows", [])
            else:
                _say_once(REFUSED if done.returncode == 3 else
                          f"listing failed ({done.returncode}): {done.stderr.decode('utf-8', 'replace').strip()[:200]}")
        except (OSError, subprocess.SubprocessError, ValueError) as exc:
            _say_once(f"listing failed: {exc}")
        if not got["windows"]:  # what was looked for and found, so a picker that says "none" can be traced
            _say_once(f"the helper listed {len(got['displays'])} screen(s) and no windows "
                      f"({'with' if include_own else 'without'} SprigCast's own; screen recording allowed: {_allowed()})")
        _listed[include_own] = (time.monotonic(), got)
        return got


def list_monitors() -> list[MonitorInfo]:
    """Each screen, the main one first as Monitor 1 (as on Windows), then left to right."""
    displays = sorted(listing()["displays"], key=lambda d: (not d.get("main"), d.get("x", 0), d.get("y", 0)))
    return [MonitorInfo(index=i + 1, name=str(d["id"]), width=int(d["width"]), height=int(d["height"]),
                        primary=bool(d.get("main")), x=int(d.get("x", 0)), y=int(d.get("y", 0)))
            for i, d in enumerate(displays)]


def list_windows(include_own: bool = False) -> list[WindowInfo]:
    """Windows on screen with a title; process is the app's bundle id (stays the same when its title changes)."""
    return [WindowInfo(hwnd=int(w["id"]), title=str(w.get("title") or ""), process=str(w.get("bundle") or w.get("app") or ""),
                       app=str(w.get("app") or ""), pid=int(w.get("pid") or 0))
            for w in listing(include_own, windows=True)["windows"]]


def display_id(index: int) -> int | None:
    """The display id for Monitor <index> (1-based), the first one when that one is gone."""
    monitors = list_monitors()
    found = next((m for m in monitors if m.index == index), monitors[0] if monitors else None)
    return None if found is None else int(found.name)


# Windows left out of every Display Capture: SprigCast's own small ones, such as Record My Screen's bar. (macOS 15.4 and
# newer record windows marked "sharing none" anyway, so only ScreenCaptureKit's own filter keeps one out.)
_without: frozenset[int] = frozenset()
_running: weakref.WeakSet[Capture] = weakref.WeakSet()  # display captures, told when _without changes
_running_lock = threading.Lock()  # captures start and stop on other threads than the window's


def leave_out(ids) -> None:
    """Leave these windows (window_id) out of every Display Capture, running or started later; () for none. Returns
    at once: left_out() says when they are out."""
    global _without
    with _running_lock:
        _without = frozenset(int(i) for i in ids)
        running = list(_running)
    for capture in running:
        capture.leave_out(_without)


def left_out(window: int) -> bool:
    """Whether the window is out of every Display Capture running now, as each helper has said (none running: once
    leave_out has it, since one started later leaves it out from its first picture)."""
    with _running_lock:
        running = list(_running)
    return window in _without and all(window in c.without for c in running if c.alive)


def window_id(widget) -> int | None:
    """A Qt window's number on macOS, as ScreenCaptureKit knows it. The widget must be shown first; None elsewhere."""
    if not here():
        return None
    try:
        import ctypes
        import ctypes.util

        objc = ctypes.cdll.LoadLibrary(ctypes.util.find_library("objc"))
        objc.sel_registerName.restype = ctypes.c_void_p
        objc.sel_registerName.argtypes = [ctypes.c_char_p]
        obj = ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)(("objc_msgSend", objc))
        number = ctypes.CFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.c_void_p)(("objc_msgSend", objc))
        window = obj(int(widget.winId()), objc.sel_registerName(b"window"))  # winId is its NSView
        found = number(window, objc.sel_registerName(b"windowNumber")) if window else 0
        return found if found > 0 else None
    except Exception as exc:  # noqa: BLE001 (only one window left in the picture)
        log.warning("Mac screens: a window's number couldn't be read: %s", exc)
        return None


class Feed(str):
    """A helper's pictures for the native engine: the string ("fd:<descriptor>:<inode>") is what the engine is told
    (render/native_bridge.py attach_media, like a capture helper's block), and once the render thread links it, each
    picture's place goes straight to the engine (sprigcore.Engine.shared_frame) as the helper says it. The engine
    maps the file itself and copies each picture onto the card: Python never copies the screen (a Retina picture is
    28 MB, ~10 ms of Python's lock at 60 a second on a 2018 MacBook Pro)."""

    holds = True  # a freeze keeps it attached, held (render/engine.py)

    def __new__(cls, name: str, capture: "Capture"):
        self = super().__new__(cls, name)
        self._capture = capture
        self._link = None
        return self

    def link(self, engine, source_id: str = "") -> None:
        self._link = (engine, source_id) if engine is not None else None
        if self._link is not None:
            log.info("Mac screens: the engine maps the helper's pictures for %s", source_id or "a source")
            self._capture.tell_engine()  # the newest picture at once, not at the helper's next

    @property
    def linked(self) -> bool:
        return self._link is not None

    @property
    def told(self) -> bool:
        return self._capture.shown > 0

    def state(self) -> tuple[int, int, int, int]:
        from sprigcast import sprigcore

        w, h = self._capture.size
        return (sprigcore.SCREEN_RUNNING if self.told else sprigcore.SCREEN_NONE, w, h, self._capture.shown)

    def read(self):
        """The newest picture, for a picture Python needs itself (BGRA rows), or None."""
        return self._capture.newest()

    def said(self, slot: int, w: int, h: int, stride: int, slot_bytes: int) -> None:
        link = self._link
        if link is None:
            return
        try:
            link[0].shared_frame(link[1], slot, w, h, stride, slot_bytes)
        except Exception as exc:  # noqa: BLE001 (the engine closed: the render thread lets go of it)
            log.debug("Mac screens: the engine didn't take a picture: %s", exc)


def engine_feeds() -> bool:
    """Mac screens go to the native engine without Python copying them (Feed), unless SPRIGCAST_NO_NATIVE_SCREEN=1."""
    if not here() or os.environ.get("SPRIGCAST_NO_NATIVE_SCREEN"):
        return False
    from sprigcast import sprigcore

    return sprigcore.engine_choice() == "native"


class Capture:
    """One running helper. take() gives the newest picture (height x width x 4 BGRA) or None; with the native engine
    its feed (Feed) hands the pictures to the engine instead."""

    def __init__(self, target: dict, fps: int, cursor: bool, max_height: int = 0):
        helper = helper_path()
        if helper is None:
            raise OSError("the screen helper isn't in this SprigCast")
        args = [str(helper), "capture", "--fps", str(int(fps)), "--cursor", "1" if cursor else "0"]
        if "mac_window" in target:
            args += ["--window", str(int(target["mac_window"]))]
        else:
            args += ["--display", str(int(target["mac_display"]))]
            left = _without
            if left:
                args += ["--without", ",".join(str(i) for i in sorted(left))]
        if max_height:
            args += ["--max-height", str(int(max_height))]
        self.proc = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self._map: mmap.mmap | None = None
        self._slot_bytes = 0
        self._latest: tuple[int, int, int, int] | None = None
        self._count = 0
        self._taken = 0
        self.size = (0, 0)
        self.error = ""
        self.alive = True
        self.without: frozenset[int] = frozenset()  # windows the helper says are out of its picture
        self.shown = 0  # pictures the helper has given
        self._fd = -1  # Python's copy of the file's descriptor, for the engine to map it (Feed)
        self.feed: Feed | None = None
        self._lock = threading.Lock()
        self._thread = threading.Thread(target=self._read, name="mac-screen", daemon=True)
        self._thread.start()
        if "mac_window" not in target:
            with _running_lock:
                _running.add(self)
            if _without != left:  # changed while the helper started
                self.leave_out(_without)

    def leave_out(self, ids: frozenset[int]) -> None:
        try:
            self.proc.stdin.write(("without " + ",".join(str(i) for i in sorted(ids)) + "\n").encode())
            self.proc.stdin.flush()
        except (OSError, ValueError) as exc:  # stopping
            log.debug("Mac screens: the helper wasn't told which windows to leave out: %s", exc)

    def _read(self) -> None:
        try:
            for raw in self.proc.stdout:
                line = raw.decode("utf-8", "replace")
                parts = line.split()
                if parts[:1] == ["hello"] and len(parts) >= 4:  # row 196: who owns a Dock icon, if one shows
                    said = line.split(None, 4)
                    policy = {"0": "regular", "1": "accessory", "2": "prohibited"}.get(said[2], said[2])
                    log.info("Mac screens: helper started, pid %s, activation policy %s, LSUIElement %s, in %s",
                             said[1], policy, "yes" if said[3] == "1" else "no",
                             said[4].strip().rsplit("/", 1)[-1] if len(said) > 4 else "?")
                elif len(parts) == 4 and parts[0] == "shm":
                    path, self._slot_bytes = parts[1], int(parts[2])
                    with open(path, "r+b") as f:
                        self._map = mmap.mmap(f.fileno(), self._slot_bytes * int(parts[3]))
                        if engine_feeds():
                            self._fd = os.dup(f.fileno())
                            self.feed = Feed(f"fd:{self._fd}:{os.fstat(self._fd).st_ino}", self)
                            log.info("Mac screens: the helper's pictures are offered to the engine")
                        else:
                            log.info("Mac screens: Python copies the helper's pictures (%s)", "switched off"
                                     if os.environ.get("SPRIGCAST_NO_NATIVE_SCREEN") else "no engine to take them")
                    try:
                        os.unlink(path)  # mapped: the file needn't stay in the folder
                    except OSError:
                        pass
                elif parts[:1] == ["without"]:
                    self.without = frozenset(int(i) for i in parts[1].split(",")) if len(parts) > 1 else frozenset()
                    log.info("Mac screens: %d of SprigCast's windows left out of the picture", len(self.without))
                elif len(parts) == 5 and parts[0] == "frame":
                    slot, w, h, stride = (int(p) for p in parts[1:])
                    with self._lock:
                        self._latest = (slot, w, h, stride)
                        self._count += 1
                        self.shown += 1
                        self.size = (w, h)
                    feed = self.feed
                    if feed is not None:
                        feed.said(slot, w, h, stride, self._slot_bytes)
        except (OSError, ValueError):
            pass
        self.alive = False
        try:
            text = (self.proc.stderr.read() or b"").decode("utf-8", "replace").strip()
            self.error = text.splitlines()[0][:200] if text else ""
        except (OSError, ValueError):
            self.error = ""

    def take(self) -> np.ndarray | None:
        """The newest picture since the last take, copied out of its slot (the helper fills the other two)."""
        with self._lock:
            latest, count = self._latest, self._count
        if latest is None or count == self._taken or self._map is None:
            return None
        self._taken = count
        slot, w, h, stride = latest
        rows = np.frombuffer(self._map, dtype=np.uint8, count=stride * h, offset=slot * self._slot_bytes)
        return rows.reshape(h, stride)[:, : w * 4].reshape(h, w, 4).copy()

    def tell_engine(self) -> None:
        """The engine was just linked: where the newest picture is."""
        with self._lock:
            latest = self._latest
        if latest is not None and self.feed is not None:
            self.feed.said(*latest, self._slot_bytes)

    def newest(self) -> np.ndarray | None:
        """The newest picture whether taken before or not (a picture Python needs while the engine has the feed)."""
        with self._lock:
            latest = self._latest
        if latest is None or self._map is None:
            return None
        slot, w, h, stride = latest
        rows = np.frombuffer(self._map, dtype=np.uint8, count=stride * h, offset=slot * self._slot_bytes)
        return rows.reshape(h, stride)[:, : w * 4].reshape(h, w, 4).copy()

    def exit_code(self) -> int | None:
        return self.proc.poll()

    def close(self) -> None:
        self.alive = False
        with _running_lock:
            _running.discard(self)
        proc = self.proc
        try:
            if proc.stdin is not None:
                proc.stdin.close()  # the helper stops when its stdin closes
        except OSError:
            pass
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=2)
        self._thread.join(timeout=2)
        feed, self.feed = self.feed, None
        if feed is not None:
            feed.link(None)
        if self._fd >= 0:  # the engine maps its own copy: closing ours never pulls the picture from under it
            try:
                os.close(self._fd)
            except OSError:
                pass
            self._fd = -1
        if self._map is not None:
            try:
                self._map.close()
            except (BufferError, ValueError):
                pass
            self._map = None
