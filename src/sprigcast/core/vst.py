"""VST plugins as a sound filter, each in a program of its own (native/vsthost, SprigCastVst).

User 2026-11-28: "add vst as a separate helper so users who use them have the option to". A plugin that crashes or
hangs takes only its helper down: the sound passes through unfiltered meanwhile, the filter says so, and the helper
is started again a little later. Nothing runs, and nothing costs anything, until a sound has a VST filter.

The sound goes to the helper and back through shared memory, a block at a time, without ever waiting: block N is
written, block N-1 (filtered while the mixer made block N) is taken back. So a VST filter's sound is one block
(about 21 ms) later; a plugin that holds sound back itself (a look-ahead limiter) adds its own delay to that, and the
filter's note says how much.

The plugin's own settings are kept in the filter ("state", the plugin's own saved data, base64). The Filters window
runs its own helper for the draft it shows (as every sound filter: nothing changes on the stream until Apply), and
"Open plugin window" opens that one; what's turned there comes back as the filter's new "state".

VST3 only (its kit is MIT licensed). VST2 plugins can't be hosted: Steinberg no longer licenses its kit.
"""

from __future__ import annotations

import itertools
import logging
import os
import struct
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

import numpy as np

log = logging.getLogger(__name__)

EXE = "SprigCastVst.exe" if sys.platform == "win32" else "SprigCastVst"
ENV_EXE = "SPRIGCAST_VST_HOST"  # the helper program, if not next to the engine (tests, a build from source)
MAGIC, VERSION = 0x53435653, 1
MAX_FRAMES = 4096
HEADER = 40  # magic, version, in_seq, out_seq, in_frames[2], out_frames[2]: native/vsthost/src/vsthost.cpp Shared
BLOCK_BYTES = MAX_FRAMES * 2 * 4
SIZE = HEADER + 4 * BLOCK_BYTES
RATE = 48000
READY_S = 10.0  # a plugin that hasn't loaded in this long (some check a licence) is given up on
RESTART_S = (2.0, 5.0, 15.0, 60.0)  # a helper that ended is started again after these waits, then every minute
_numbers = itertools.count(1)


# Finding plugins -----------------------------------------------------------------------------------------------

def plugin_folders() -> list[Path]:
    """Where VST3 plugins are installed (the folders every VST3 host looks in)."""
    if sys.platform == "win32":
        common = os.environ.get("COMMONPROGRAMFILES", r"C:\Program Files\Common Files")
        local = os.environ.get("LOCALAPPDATA", "")
        return [Path(common) / "VST3", *([Path(local) / "Programs" / "Common" / "VST3"] if local else [])]
    if sys.platform == "darwin":
        return [Path("/Library/Audio/Plug-Ins/VST3"), Path.home() / "Library/Audio/Plug-Ins/VST3"]
    return [Path.home() / ".vst3", Path("/usr/lib/vst3"), Path("/usr/local/lib/vst3")]


_found: tuple[float, list[tuple[str, str]]] | None = None


def installed(fresh: bool = False) -> list[tuple[str, str]]:
    """(path, name) of every .vst3 plugin in the usual folders, A-Z. A .vst3 is a file or a folder (a bundle); a
    bundle's insides aren't looked through. Kept 30 s: the Filters window asks each time it draws the form."""
    global _found
    if not fresh and _found is not None and time.monotonic() - _found[0] < 30:
        return _found[1]
    found: dict[str, str] = {}
    for folder in plugin_folders():
        try:
            stack = [(folder, 0)]
            while stack:
                here, depth = stack.pop()
                for entry in here.iterdir():
                    if entry.suffix.lower() == ".vst3":
                        found.setdefault(str(entry), entry.stem)
                    elif entry.is_dir() and depth < 3:  # makers' own subfolders
                        stack.append((entry, depth + 1))
        except OSError:
            continue
    _found = (time.monotonic(), sorted(found.items(), key=lambda pair: pair[1].lower()))
    return _found[1]


def helper_path() -> Path | None:
    """The helper program: SPRIGCAST_VST_HOST, else next to the engine. None when it isn't there."""
    override = os.environ.get(ENV_EXE)
    if override:
        return Path(override) if Path(override).is_file() else None
    try:
        from sprigcast import sprigcore

        path = Path(sprigcore.dll_path()).with_name(EXE)
    except Exception:  # noqa: BLE001
        return None
    return path if path.is_file() else None


# One helper ----------------------------------------------------------------------------------------------------

class Host:
    """One plugin in its helper. process() never waits; open_window() shows the plugin's own window."""

    def __init__(self, path: str, state: str = "", label: str = ""):
        from multiprocessing import shared_memory

        self.path, self.state, self.label = path, state, label or Path(path).stem
        self.name = Path(path).stem
        self.latency = 0  # samples the plugin itself holds sound back
        self.has_window = False
        self.problem = ""
        self.ready = False
        self.window_open = False
        self.edited_state: str | None = None  # what the plugin's window last sent back (taken by the window)
        self._lock = threading.Lock()
        self._proc: subprocess.Popen | None = None
        self._started = 0.0
        self._restarts = 0
        self._closed = False
        self.last_used = time.monotonic()
        self._seq = 0
        self._dry = np.zeros((0, 2), np.float32)  # the last block in: what goes out while the helper isn't answering
        self._shm = shared_memory.SharedMemory(create=True, size=SIZE)
        self._buf = self._shm.buf
        struct.pack_into("<IIQQ", self._buf, 0, MAGIC, VERSION, 0, 0)
        self._in = [np.ndarray((MAX_FRAMES * 2,), np.float32, self._buf, HEADER + i * BLOCK_BYTES) for i in (0, 1)]
        self._out = [np.ndarray((MAX_FRAMES * 2,), np.float32, self._buf, HEADER + (2 + i) * BLOCK_BYTES)
                     for i in (0, 1)]
        self._event = None
        self._event_name = ""
        if sys.platform == "win32":
            self._event_name = f"SprigCastVst-{os.getpid()}-{next(_numbers)}"
            self._event = _win_event(self._event_name)
        self._start()

    # The helper's life ------------------------------------------------------------------------------------------

    def _start(self) -> None:
        exe = helper_path()
        if exe is None:
            self.problem = "VST plugins need SprigCast's VST helper, which isn't in this version yet"
            return
        args = [str(exe), "--shm", self._shm.name]
        if self._event_name:
            args += ["--event", self._event_name]
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            self._proc = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                          stderr=subprocess.DEVNULL, creationflags=flags)
        except OSError as exc:
            self.problem = "SprigCast's VST helper couldn't start"
            log.warning("vst: helper didn't start: %s", exc)
            return
        self._started = time.monotonic()
        self.ready = False
        threading.Thread(target=self._read, args=(self._proc,), name="sprigcast-vst", daemon=True).start()
        self._send("load", self.path)
        if self.state:
            self._send("state", self.state)
        log.info("vst: %s started in its helper (pid %s)", self.name, self._proc.pid)

    def _send(self, *parts: str) -> None:
        proc = self._proc
        if proc is None or proc.stdin is None:
            return
        try:
            proc.stdin.write(("\t".join(p.replace("\t", " ").replace("\n", " ") for p in parts) + "\n").encode())
            proc.stdin.flush()
        except (OSError, ValueError):
            pass  # it has ended: _read saw it

    def _read(self, proc: subprocess.Popen) -> None:
        for raw in proc.stdout:
            what, _, rest = raw.decode("utf-8", "replace").rstrip("\r\n").partition("\t")
            parts = rest.split("\t")
            if what == "ready":
                self.name = parts[0] or self.name
                self.latency = _int(parts[1] if len(parts) > 1 else 0)
                self.has_window = len(parts) > 2 and parts[2] == "1"
                self.ready, self.problem, self._restarts = True, "", 0
                log.info("vst: %s ready (latency %d samples, window: %s)", self.name, self.latency, self.has_window)
            elif what == "latency":
                self.latency = _int(parts[0])
            elif what == "state":
                with self._lock:
                    self.state = self.edited_state = rest
            elif what == "closed":
                self.window_open = False
            elif what == "problem":
                # (a window that couldn't open isn't open: left marked open, the Filters window's copy of the
                # plugin never closed, Dew row 163)
                self.problem, self.window_open = rest, False
                log.info("vst: %s: %s", self.name, rest)
        code = proc.wait()
        if self._closed:
            return
        self.ready, self.window_open = False, False
        self.problem = "The plugin stopped. Its sound passes through unfiltered until it's back"
        wait = RESTART_S[min(self._restarts, len(RESTART_S) - 1)]
        self._restarts += 1
        log.warning("vst: %s's helper ended (code %s); started again in %.0f s", self.name, code, wait)
        timer = threading.Timer(wait, self._again)
        timer.daemon = True
        timer.start()

    def _again(self) -> None:
        if not self._closed:
            self._start()

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._send("quit")
        proc, self._proc = self._proc, None
        if proc is not None:
            try:
                proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                proc.kill()
        self._in = self._out = []
        self._buf = None
        try:
            self._shm.close()
            self._shm.unlink()
        except (OSError, BufferError):
            pass
        if self._event is not None:
            _win_close(self._event)
            self._event = None

    # Commands --------------------------------------------------------------------------------------------------

    def set_state(self, state: str) -> None:
        """Settings the plugin should take (an older save, or the Filters window's Apply)."""
        with self._lock:
            if state == self.state or not state:
                return
            self.state = state
        self._send("state", state)

    def open_window(self) -> bool:
        if not self.ready:
            return False
        if sys.platform == "win32" and self._proc is not None:
            try:  # the helper may bring its window to the front
                import ctypes

                ctypes.windll.user32.AllowSetForegroundWindow(self._proc.pid)
            except Exception:  # noqa: BLE001
                pass
        self.window_open = True
        self._send("editor")
        return True

    # The sound --------------------------------------------------------------------------------------------------

    def process(self, block: np.ndarray) -> np.ndarray:
        """Block N in, block N-1 out (filtered, or as it came if the helper didn't get to it). Never waits."""
        frames = min(len(block), MAX_FRAMES)
        buf = self._buf
        if buf is None or frames == 0 or block.ndim != 2 or block.shape[1] != 2:
            return block
        flat = np.ascontiguousarray(block[:frames], dtype=np.float32).reshape(-1)
        self._seq += 1
        slot = self._seq & 1
        self._in[slot][:frames * 2] = flat
        struct.pack_into("<I", buf, 24 + 4 * slot, frames)
        struct.pack_into("<Q", buf, 8, self._seq)  # after the block: the helper reads the number, then the block
        if self._event is not None:
            _win_set(self._event)
        dry, self._dry = self._dry, np.array(block[:frames], dtype=np.float32, copy=True)
        if self._seq == 1 or not self.ready:
            return _fit(dry, len(block))
        done = struct.unpack_from("<Q", buf, 16)[0]
        last = (self._seq - 1) & 1
        if done != self._seq - 1:
            return _fit(dry, len(block))  # not filtered in time: as it came, a block late, so the timing holds
        got = struct.unpack_from("<I", buf, 32 + 4 * last)[0]
        out = self._out[last][:got * 2].reshape(-1, 2).copy()
        return _fit(out, len(block))

    def note(self) -> str:
        if self.problem:
            return self.problem
        if not self.ready:
            return "Starting the plugin…"
        return f"{round((1024 + self.latency) * 1000 / RATE)} ms later"  # one block, and the plugin's own wait


def _fit(block: np.ndarray, frames: int) -> np.ndarray:
    """A stereo block of exactly `frames` (silence where there's nothing yet)."""
    if len(block) == frames:
        return block
    out = np.zeros((frames, 2), np.float32)
    take = min(frames, len(block))
    out[frames - take:] = block[len(block) - take:]
    return out


def _int(text) -> int:
    try:
        return int(text)
    except (TypeError, ValueError):
        return 0


# Windows' named event: the helper sleeps on it and wakes the moment a block is written -----------------------

def _win_event(name: str):
    import ctypes

    k32 = ctypes.windll.kernel32
    k32.CreateEventW.restype = ctypes.c_void_p
    handle = k32.CreateEventW(None, False, False, name)
    return handle or None


def _win_set(handle) -> None:
    import ctypes

    ctypes.windll.kernel32.SetEvent(ctypes.c_void_p(handle))


def _win_close(handle) -> None:
    import ctypes

    ctypes.windll.kernel32.CloseHandle(ctypes.c_void_p(handle))


# Helpers by filter -----------------------------------------------------------------------------------------------
# A filter's helper is found by the filter's id and who runs it: "live" (the sound itself) or "draft" (the Filters
# window's preview). Each runs its own copy of the plugin.

_hosts: dict[tuple[str, str], Host] = {}
_starting: set[tuple[str, str]] = set()
_hosts_lock = threading.Lock()
IDLE_S = 5.0  # a helper no sound has used in this long is closed (its filter was removed, turned off, or the
# Filters window that previewed it closed)
_reaper: threading.Thread | None = None


def host_for(filter_id: str, role: str, path: str, state: str) -> Host | None:
    """The filter's helper, or None while it's being started (on a thread of its own: starting a program on the
    mixer's thread would cost the sound a block)."""
    key = (filter_id, role)
    with _hosts_lock:
        host = _hosts.get(key)
        if host is not None and host.path != path:
            _hosts.pop(key)
            threading.Thread(target=host.close, name="sprigcast-vst-close", daemon=True).start()
            host = None
        if host is None:
            if key not in _starting:
                _starting.add(key)
                threading.Thread(target=_begin, args=(key, path, state), name="sprigcast-vst-start",
                                 daemon=True).start()
            return None
    host.last_used = time.monotonic()
    host.set_state(state)
    return host


def _begin(key: tuple[str, str], path: str, state: str) -> None:
    global _reaper
    try:
        host = Host(path, state)
    except Exception:  # noqa: BLE001 - no shared memory, say: the sound passes as it is
        log.exception("vst: couldn't set up a helper")
        host = None
    with _hosts_lock:
        _starting.discard(key)
        if host is not None:
            _hosts[key] = host
        if _reaper is None:
            _reaper = threading.Thread(target=_reap, name="sprigcast-vst-idle", daemon=True)
            _reaper.start()


def _reap() -> None:
    while True:
        time.sleep(1.0)
        now = time.monotonic()
        with _hosts_lock:
            idle = [k for k, h in _hosts.items() if now - h.last_used > IDLE_S and not h.window_open]
            gone = [_hosts.pop(k) for k in idle]
        for host in gone:
            log.info("vst: %s isn't used any more: its helper is closed", host.name)
            host.close()


def drop(filter_id: str, role: str) -> None:
    with _hosts_lock:
        host = _hosts.pop((filter_id, role), None)
    if host is not None:
        host.close()


def drop_all() -> None:
    with _hosts_lock:
        hosts = list(_hosts.values())
        _hosts.clear()
    for host in hosts:
        host.close()


def find(filter_id: str, role: str = "draft") -> Host | None:
    with _hosts_lock:
        return _hosts.get((filter_id, role)) or (_hosts.get((filter_id, "live")) if role == "draft" else None)


def open_window(filter_id: str) -> str:
    """Show the plugin's own window (the Filters window's draft). Returns a problem to show, or ""."""
    host = find(filter_id)
    if host is None:
        return "The plugin is still starting"
    if not host.ready:
        return host.note()
    if not host.has_window:
        return "This plugin has no window of its own"
    host.open_window()
    return ""


def edited_state(filter_id: str) -> str | None:
    """Settings turned in the plugin's window since the last call (None if nothing new)."""
    host = find(filter_id)
    if host is None:
        return None
    with host._lock:
        state, host.edited_state = host.edited_state, None
    return state


def note(filter_id: str) -> str:
    host = find(filter_id, "live") or find(filter_id)
    return host.note() if host is not None else ""


# The filter -------------------------------------------------------------------------------------------------------

def _fields(settings: dict[str, Any]):
    from sprigcast.core.filters import Field

    choices = [("", "Pick a plugin"), *installed()]
    picked = str(settings.get("plugin", ""))
    if picked and picked not in dict(choices):
        choices.append((picked, Path(picked).stem))  # a plugin that moved or was removed stays shown
    fields = [Field("plugin", "Plugin", "", choices=tuple(choices))]
    if picked:
        fields.append(Field("window_action", "Settings", "Open plugin window"))
    return fields


def _watch(flt) -> tuple[str, dict | None]:
    """The Filters window, twice a second: the plugin's note, and its settings if they were turned in its window."""
    if not flt.settings.get("plugin"):
        return ("No VST3 plugins found" if not installed() else ""), None
    state = edited_state(flt.id)
    changed = {"state": state, "state_for": str(flt.settings.get("plugin"))} if state is not None else None
    return note(flt.id), changed


def _act(flt, key: str) -> str:
    return open_window(flt.id) if key == "window_action" else ""


def register() -> None:
    from sprigcast.core.filters import AudioFilter, Field, FilterKind, _KINDS

    class VstFilter(AudioFilter):
        """A VST3 plugin, run by its helper. role and filter_id are set by AudioChain."""

        role = "live"
        filter_id = ""

        def process(self, block):
            path = str(self.settings.get("plugin") or "")
            if not path or not self.filter_id:
                return block
            # The plugin's saved settings, only for the plugin they came from (another one picked starts fresh).
            state = str(self.settings.get("state") or "") if self.settings.get("state_for") == path else ""
            host = host_for(self.filter_id, self.role, path, state)
            if host is None:
                return block
            try:
                return host.process(block)
            except Exception:  # noqa: BLE001 - closed under us: as it comes
                return block

    kept = [Field("state", "", "", hidden=True), Field("state_for", "", "", hidden=True)]
    _KINDS["vst"] = FilterKind("vst", "VST plugin", "audio", kept, VstFilter, more=_fields, watch=_watch, act=_act)
