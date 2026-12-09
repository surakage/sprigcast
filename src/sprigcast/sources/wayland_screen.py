"""Screen and window capture on Wayland, through the desktop's screen-sharing portal.

Wayland lets no app look at the screen or at another app's windows by itself. The desktop asks the person
instead (GNOME's and KDE's "share your screen" question), through the xdg-desktop-portal ScreenCast interface
on D-Bus, and hands over a PipeWire video stream of what they picked. SprigCastPipeWire
(packaging/unix/linux_pipewire_screen.c) reads that stream into shared memory, the same way the macOS screen
helper does, and HelperFrames reads the pictures out.

The portal's restore token (persist_mode 2) is kept per leaf in screen-share.json, so the question is asked
once and the same screen or window comes back after a restart. Double-clicking the leaf asks again ("pick").
"""

from __future__ import annotations

import json
import logging
import mmap
import os
import secrets
import shutil
import subprocess
import sys
import threading
from pathlib import Path

import numpy as np

log = logging.getLogger(__name__)

HELPER = "SprigCastPipeWire"
ENV = "SPRIGCAST_PIPEWIRE_HELPER"
MONITOR, WINDOW = 1, 2  # the portal's source types
# The window the portal's question belongs to, so it opens over SprigCast: "x11:<id>" under XWayland, set by the
# main window once it's shown (main_window.showEvent). Native Wayland would need xdg-foreign, which Qt doesn't
# offer: there it stays "" and a note says the question may be behind the window (Dew row 185).
PARENT_WINDOW = ""
# Set once that window is on screen (main_window, a moment after it shows). A share asked at start-up waits for it
# (up to PARENT_WAIT_SECONDS): asked before GNOME knew the window, the portal said "Failed to associate portal
# window with parent window" and the question opened behind SprigCast on 2 of 4 starts (Ubuntu test PC, build 48).
PARENT_READY = threading.Event()
PARENT_WAIT_SECONDS = 10.0


def parent_expected(environ=None) -> bool:
    """SprigCast's windows go through XWayland here (app/linux_desktop.prefer_xwayland), so a parent will come."""
    env = os.environ if environ is None else environ
    return env.get("QT_QPA_PLATFORM", "").split(":")[0] == "xcb"


def set_parent(handle: str) -> None:
    global PARENT_WINDOW
    PARENT_WINDOW = handle
    if handle:
        PARENT_READY.set()


def wait_for_parent(stop: threading.Event | None = None, seconds: float | None = None) -> str:
    """The parent window for the share question: waits for SprigCast's window when one is coming."""
    if not PARENT_READY.is_set() and parent_expected():
        waited, limit = 0.0, PARENT_WAIT_SECONDS if seconds is None else seconds
        while waited < limit and not PARENT_READY.wait(0.1):
            if stop is not None and stop.is_set():
                break
            waited += 0.1
        if not PARENT_READY.is_set():
            log.info("screen share: SprigCast's window wasn't on screen yet; the question may open behind it")
    return PARENT_WINDOW
CURSOR_HIDDEN, CURSOR_EMBEDDED = 1, 2
PERSIST_UNTIL_REVOKED = 2
ANSWER_SECONDS = 600  # how long the system's question may stay open

PORTAL = "org.freedesktop.portal.Desktop"
PORTAL_PATH = "/org/freedesktop/portal/desktop"
SCREENCAST = "org.freedesktop.portal.ScreenCast"
REQUEST = "org.freedesktop.portal.Request"

CANCELLED = "The screen share was canceled. Double-click the leaf to pick again."
# The desktop said no without the person answering: GNOME's share helper (xdg-desktop-portal-gnome) crashed during
# quick bloom switches and the portal answered "refused" (Ubuntu test PC, 0.6 test build 3). Asked once more first.
REFUSED = "Your desktop stopped the screen share before you picked. Double-click the leaf to pick again."
REFUSED_AGAIN_SECONDS = 2.0
EXITS = {4: "the screen share stopped"}


def session(environ=None) -> bool:
    """A Wayland desktop with a session bus: screens come through the portal here."""
    env = os.environ if environ is None else environ
    if not sys.platform.startswith("linux"):
        return False
    wayland = bool(env.get("WAYLAND_DISPLAY")) or env.get("XDG_SESSION_TYPE", "").lower() == "wayland"
    return wayland and bool(env.get("DBUS_SESSION_BUS_ADDRESS") or env.get("XDG_RUNTIME_DIR"))


def helper_path() -> Path | None:
    """SprigCastPipeWire: beside SprigCast in a build, on PATH, or where SPRIGCAST_PIPEWIRE_HELPER says."""
    named = os.environ.get(ENV, "").strip()
    if named:
        return Path(named) if Path(named).is_file() else None
    launcher = os.environ.get("SPRIGCAST_LAUNCHER", "").strip()  # the download's folder (build_unix.sh)
    places = [Path(launcher).parent] if launcher else []
    places += [Path(sys.executable).parent, Path(sys.executable).parent.parent.parent]
    for candidate in (place / HELPER for place in places):
        if candidate.is_file():
            return candidate
    found = shutil.which(HELPER)
    return Path(found) if found else None


def helper_env(environ=None) -> dict:
    """The desktop's own library path for the helper: not the download's (the launcher may add its libva
    fallback), so libpipewire loads with the desktop's own libraries beside it."""
    env = dict(os.environ if environ is None else environ)
    launcher = env.get("SPRIGCAST_LAUNCHER", "").strip()
    paths = [p for p in env.get("LD_LIBRARY_PATH", "").split(":") if p]
    if launcher:
        own = str(Path(launcher).parent)
        paths = [p for p in paths if not (p == own or p.startswith(own + os.sep))]
    if paths:
        env["LD_LIBRARY_PATH"] = ":".join(paths)
    else:
        env.pop("LD_LIBRARY_PATH", None)
    return env


_works: dict[str, str] = {}


def helper_problem(run=subprocess.run) -> str:
    """"" when the helper starts here, else why not (asked once per helper). An older system can lack the
    C library or PipeWire it was built against: then screen capture isn't offered, rather than failing later."""
    helper = helper_path()
    if helper is None:
        return "this SprigCast has no screen-share helper"
    key = str(helper)
    if key not in _works:
        try:
            done = run([key, "--check"], capture_output=True, timeout=5, env=helper_env())
            text = (done.stdout or b"").decode("utf-8", "replace").strip()
            if done.returncode == 0 and text.startswith("ok"):
                _works[key] = ""
                log.info("screen share: helper ready (PipeWire %s)", text[2:].strip() or "?")
            else:
                said = (done.stderr or b"").decode("utf-8", "replace").strip().splitlines()
                _works[key] = f"the screen-share helper can't start here ({said[0][:160] if said else done.returncode})"
                log.info("screen share: %s", _works[key])
        except (OSError, subprocess.SubprocessError) as exc:
            _works[key] = f"the screen-share helper can't start here ({exc})"
            log.info("screen share: %s", _works[key])
    return _works[key]


def supported(environ=None) -> bool:
    return session(environ) and helper_path() is not None and not helper_problem()


# The restore tokens: {leaf id: {"token": ..., "pick": n}}. A token is good for one more start; the portal
# hands a fresh one back each time. "pick" is the leaf's pick count: once the leaf asks again, the old one is left.

def _tokens_file() -> Path:
    from sprigcast.core import systems

    return systems.state_dir() / "screen-share.json"


_tokens_lock = threading.Lock()


def _read_tokens(path: Path | None = None) -> dict:
    try:
        data = json.loads((path or _tokens_file()).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def restore_token(leaf: str, pick: int, path: Path | None = None) -> str:
    with _tokens_lock:
        entry = _read_tokens(path).get(leaf)
    if not isinstance(entry, dict) or entry.get("pick", 0) != pick:
        return ""
    return str(entry.get("token", ""))


def keep_token(leaf: str, pick: int, token: str, path: Path | None = None) -> None:
    path = path or _tokens_file()
    with _tokens_lock:
        data = _read_tokens(path)
        if token:
            data[leaf] = {"token": token, "pick": pick}
        else:
            data.pop(leaf, None)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(data, indent=1, sort_keys=True), encoding="utf-8")
            os.replace(tmp, path)
        except OSError as exc:
            log.info("screen share: the pick couldn't be kept (%s)", exc)


class Cancelled(Exception):
    """The person closed the system's question (or the desktop said no)."""


class Share:
    """One screen-share session with the portal: open() asks (or restores) and returns (PipeWire fd, node id).
    The session lasts while this object is open; close() ends it."""

    def __init__(self, kind: int, cursor: bool, token: str = "", connect=None):
        self.kind, self.cursor, self.token = kind, cursor, token
        self.new_token = ""
        self.size = (0, 0)
        self._connect = connect
        self._conn = None
        self._session = ""

    # D-Bus plumbing (jeepney: pure Python, already in SprigCast for the password store)

    def _call(self, method: str, signature: str, body: tuple, interface: str = SCREENCAST):
        from jeepney import DBusAddress, new_method_call
        from jeepney.wrappers import unwrap_msg

        address = DBusAddress(PORTAL_PATH, bus_name=PORTAL, interface=interface)
        return unwrap_msg(self._conn.send_and_get_reply(new_method_call(address, method, signature, body), timeout=10))

    def _property(self, name: str, fallback):
        from jeepney import DBusAddress, Properties
        from jeepney.wrappers import unwrap_msg

        try:
            msg = Properties(DBusAddress(PORTAL_PATH, bus_name=PORTAL, interface=SCREENCAST)).get(name)
            return unwrap_msg(self._conn.send_and_get_reply(msg, timeout=10))[0][1]
        except Exception:  # noqa: BLE001 (an older portal without that property)
            return fallback

    def _request(self, method: str, signature: str, args: tuple, options: dict, stop: threading.Event | None,
                 wait: float = 30) -> dict:
        """A portal call answered later by a Request's Response signal: its results, or Cancelled."""
        from jeepney import MatchRule, message_bus
        from jeepney.io.blocking import Proxy

        token = "sprigcast" + secrets.token_hex(6)
        sender = self._conn.unique_name.lstrip(":").replace(".", "_")
        path = f"{PORTAL_PATH}/request/{sender}/{token}"
        rule = MatchRule(type="signal", interface=REQUEST, member="Response", path=path)
        Proxy(message_bus, self._conn).AddMatch(rule)
        with self._conn.filter(rule) as queue:
            self._call(method, signature, (*args, {**options, "handle_token": ("s", token)}))
            waited = 0.0
            while True:
                if stop is not None and stop.is_set():
                    self._close_request(path)
                    raise Cancelled("stopped")
                try:
                    answer = self._conn.recv_until_filtered(queue, timeout=1.0)
                    break
                except TimeoutError:
                    waited += 1.0
                    if waited >= wait:
                        raise Cancelled("the system didn't answer") from None
        code, results = answer.body
        if code != 0:
            raise Cancelled("canceled" if code == 1 else "refused")
        return {key: value[1] for key, value in results.items()}

    def _close_request(self, path: str) -> None:
        """Takes back a question still open (the share dialog), so the portal isn't left answering a SprigCast that
        quit: GNOME's portal crashed (SIGSEGV) after SprigCast restarted with its share dialog up and then forgot the
        remembered choice (Ubuntu test PC, build 33, row 202)."""
        try:
            from jeepney import DBusAddress, new_method_call

            self._conn.send(new_method_call(DBusAddress(path, bus_name=PORTAL, interface=REQUEST), "Close"))
        except Exception:  # noqa: BLE001 (already answered or gone)
            pass

    def open(self, stop: threading.Event | None = None) -> tuple[int, int]:
        if self._connect is not None:
            self._conn = self._connect()
        else:
            from jeepney.io.blocking import open_dbus_connection

            self._conn = open_dbus_connection(bus="SESSION", enable_fds=True)
        version = int(self._property("version", 1))
        created = self._request("CreateSession", "a{sv}", (), {
            "session_handle_token": ("s", "sprigcast" + secrets.token_hex(6))}, stop)
        self._session = str(created.get("session_handle", ""))
        options = {"types": ("u", self.kind), "multiple": ("b", False)}
        cursors = int(self._property("AvailableCursorModes", 0))
        wanted = CURSOR_EMBEDDED if self.cursor else CURSOR_HIDDEN
        if cursors & wanted:
            options["cursor_mode"] = ("u", wanted)
        if version >= 4:
            options["persist_mode"] = ("u", PERSIST_UNTIL_REVOKED)
            if self.token:
                options["restore_token"] = ("s", self.token)
        self._request("SelectSources", "oa{sv}", (self._session,), options, stop)
        parent = wait_for_parent(stop)
        started = self._request("Start", "osa{sv}", (self._session, parent), {}, stop, wait=ANSWER_SECONDS)
        self.new_token = str(started.get("restore_token", ""))
        streams = started.get("streams") or []
        if not streams:
            raise Cancelled("nothing was shared")
        node, props = streams[0]
        size = props.get("size")
        if size:
            self.size = (int(size[1][0]), int(size[1][1]))
        self.node = int(node)
        return self.reopen()

    node = 0

    def reopen(self) -> tuple[int, int]:
        """(PipeWire fd, node id) for this session's stream, again: a share kept while its leaf was hidden goes on
        with no new question (see CaptureSource's held share)."""
        if self._conn is None or not self._session or not self.node:
            raise Cancelled("the share has ended")
        reply = self._call("OpenPipeWireRemote", "oa{sv}", (self._session, {}))
        fd = reply[0]
        fd = fd.to_raw_fd() if hasattr(fd, "to_raw_fd") else int(fd)
        return fd, self.node

    def close(self) -> None:
        conn, self._conn = self._conn, None
        if conn is None:
            return
        if self._session:
            try:
                from jeepney import DBusAddress, new_method_call

                address = DBusAddress(self._session, bus_name=PORTAL, interface="org.freedesktop.portal.Session")
                conn.send(new_method_call(address, "Close"))
            except Exception:  # noqa: BLE001 (the desktop already ended it)
                pass
        try:
            conn.close()
        except Exception:  # noqa: BLE001
            pass


class HelperFrames:
    """A running frame helper that prints "shm <path> <slot bytes> <slots>" and "frame <slot> <w> <h> <stride>"
    and stops when its stdin closes. take() gives the newest picture (height x width x 4) or None."""

    def __init__(self, args: list[str], pass_fds: tuple[int, ...] = (), name: str = "screen-frames", popen=None):
        self.proc = (popen or subprocess.Popen)(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                                 stderr=subprocess.PIPE, pass_fds=pass_fds, env=helper_env())
        self._map: mmap.mmap | None = None
        self._slot_bytes = 0
        self._latest: tuple[int, int, int, int] | None = None
        self._count = 0
        self._taken = 0
        self.size = (0, 0)
        self.error = ""
        self.alive = True
        self._lock = threading.Lock()
        self._thread = threading.Thread(target=self._read, name=name, daemon=True)
        self._thread.start()

    def _read(self) -> None:
        try:
            for raw in self.proc.stdout:
                parts = raw.decode("utf-8", "replace").split()
                if len(parts) == 4 and parts[0] == "shm":
                    path, slot_bytes = parts[1], int(parts[2])
                    with open(path, "r+b") as f:
                        mapped = mmap.mmap(f.fileno(), slot_bytes * int(parts[3]))
                    try:
                        os.unlink(path)  # mapped: the file needn't stay in the folder
                    except OSError:
                        pass
                    with self._lock:
                        old, self._map, self._slot_bytes, self._latest = self._map, mapped, slot_bytes, None
                    if old is not None:
                        try:
                            old.close()
                        except (BufferError, ValueError):
                            pass
                elif len(parts) == 5 and parts[0] == "frame":
                    slot, w, h, stride = (int(p) for p in parts[1:])
                    with self._lock:
                        self._latest = (slot, w, h, stride)
                        self._count += 1
                        self.size = (w, h)
        except (OSError, ValueError):
            pass
        self.alive = False
        try:
            text = (self.proc.stderr.read() or b"").decode("utf-8", "replace").strip()
            lines = [line for line in text.splitlines() if not line.startswith("format ")]
            self.error = lines[0][:200] if lines else ""
        except (OSError, ValueError):
            self.error = ""

    def take(self) -> np.ndarray | None:
        """The newest picture since the last take, copied out of its slot (the helper fills the other two)."""
        with self._lock:
            latest, count, mapped, slot_bytes = self._latest, self._count, self._map, self._slot_bytes
            if latest is None or count == self._taken or mapped is None:
                return None
            self._taken = count
            slot, w, h, stride = latest
            rows = np.frombuffer(mapped, dtype=np.uint8, count=stride * h, offset=slot * slot_bytes)
            return rows.reshape(h, stride)[:, : w * 4].reshape(h, w, 4).copy()

    def exit_code(self) -> int | None:
        return self.proc.poll()

    def close(self) -> None:
        self.alive = False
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
        with self._lock:
            mapped, self._map = self._map, None
        if mapped is not None:
            try:
                mapped.close()
            except (BufferError, ValueError):
                pass


def start_helper(fd: int, node: int, popen=None) -> HelperFrames:
    """The helper on the portal's PipeWire connection. (No --max-height: the desktop sends the screen at its own
    size, and a smaller limit would leave the two with no size to agree on.)"""
    helper = helper_path()
    if helper is None:
        raise OSError("the screen-share helper isn't in this SprigCast")
    args = [str(helper), "--fd", str(int(fd)), "--node", str(int(node))]
    return HelperFrames(args, pass_fds=(int(fd),), name="wayland-screen", popen=popen)
