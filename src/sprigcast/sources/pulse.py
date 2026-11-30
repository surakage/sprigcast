"""Sound on Linux: microphones, desktop sound and one app's sound through PulseAudio or PipeWire.

Every current desktop Linux runs one of the two, and PipeWire answers PulseAudio's tools too, so SprigCast asks
the same two small tools on both (from pulseaudio-utils, there by default on Ubuntu and most desktops):

    pactl -f json list sources       microphones, and each output's "monitor" (what that output plays)
    pactl -f json list sink-inputs   the apps playing sound right now, with their process ids
    parec -d NAME ...                one of those, as 48 kHz stereo float on its stdout
    parec --monitor-stream=N ...     one app's sound only (Application Audio)

"@DEFAULT_SOURCE@" and "@DEFAULT_MONITOR@" follow the system's default mic and output as they change.
"""

from __future__ import annotations

import json
import logging
import shutil
import subprocess
import threading
import time

import numpy as np

log = logging.getLogger(__name__)

DEFAULT_MIC = "@DEFAULT_SOURCE@"
DEFAULT_OUTPUT = "@DEFAULT_MONITOR@"
CHUNK = 4096 * 8  # bytes per read: about 21 ms of 48 kHz stereo float
NEEDS = "needs PulseAudio or PipeWire with pulseaudio-utils (pactl and parec)"
LIST_TTL_S = 1.0  # a picker opening and a source starting share one listing

_lock = threading.Lock()
_cached: dict[str, tuple[float, list[dict]]] = {}


def available() -> bool:
    return bool(shutil.which("pactl") and shutil.which("parec"))


def _pactl(what: str) -> list[dict]:
    """`pactl -f json list <what>`, shared for a second. Empty when pactl can't answer."""
    with _lock:
        now = time.monotonic()
        hit = _cached.get(what)
        if hit is not None and now - hit[0] < LIST_TTL_S:
            return hit[1]
        try:
            out = subprocess.run(["pactl", "-f", "json", "list", what], capture_output=True, timeout=3, check=True)
            found = json.loads(out.stdout.decode("utf-8", "replace") or "[]")
        except (OSError, subprocess.SubprocessError, ValueError) as exc:
            log.info("pactl couldn't list %s: %s", what, exc)
            found = []
        found = found if isinstance(found, list) else []
        _cached[what] = (now, found)
        return found


def sources() -> list[dict[str, str | bool]]:
    """Every source as {"name", "label", "monitor"}: monitors carry what an output plays."""
    out = []
    for item in _pactl("sources"):
        name = str(item.get("name") or "")
        if not name:
            continue
        monitor = str(item.get("monitor_of_sink") or "n/a") not in ("n/a", "", "None") or name.endswith(".monitor")
        out.append({"name": name, "label": str(item.get("description") or name), "monitor": monitor})
    return out


def sinks() -> list[dict[str, str]]:
    """Every output (speakers, headphones, a virtual sink) as {"name", "label"}."""
    out = []
    for item in _pactl("sinks"):
        name = str(item.get("name") or "")
        if name:
            out.append({"name": name, "label": str(item.get("description") or name)})
    return out


def find_sink(label: str) -> str | None:
    """An output's name from the label SprigCast saved (its description), or None when it isn't plugged in."""
    for item in sinks():
        if label in (item["label"], item["name"]):
            return item["name"]
    return None


def find(label: str) -> str | None:
    """A source's name from the label SprigCast saved (its description), or None when it isn't plugged in."""
    for item in sources():
        if item["label"] == label or item["name"] == label:
            return str(item["name"])
    return None


def app_streams() -> list[dict[str, str | int]]:
    """Apps playing sound now: {"index", "pid", "app"} per stream."""
    out = []
    for item in _pactl("sink-inputs"):
        props = item.get("properties") or {}
        try:
            pid = int(props.get("application.process.id") or 0)
        except (TypeError, ValueError):
            pid = 0
        app = str(props.get("application.process.binary") or props.get("application.name") or "")
        if "index" in item:
            out.append({"index": int(item["index"]), "pid": pid, "app": app})
    return out


class Parec:
    """One parec reading into `ring` (an AudioRing) on its own thread until closed or it ends."""

    def __init__(self, ring, owner: str, device: str | None = None, stream: int | None = None):
        self.ring, self.owner = ring, owner
        args = ["parec", "--format=float32le", "--rate=48000", "--channels=2", "--latency-msec=20",
                "--client-name=SprigCast", f"--stream-name={owner}"]
        args += [f"--monitor-stream={stream}"] if stream is not None else ["-d", device or DEFAULT_MIC]
        self.proc = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                     stderr=subprocess.PIPE, bufsize=0)
        self.alive = True
        self.error = ""
        self._thread = threading.Thread(target=self._read, name=f"parec-{owner}", daemon=True)
        self._thread.start()

    def _read(self) -> None:
        left = b""
        try:
            while True:
                data = self.proc.stdout.read(CHUNK)
                if not data:
                    break
                data = left + data
                whole = len(data) - len(data) % 8
                left = data[whole:]
                if whole:
                    self.ring.write(np.frombuffer(data[:whole], dtype=np.float32).reshape(-1, 2).copy())
        except (OSError, ValueError):
            pass
        self.alive = False
        try:
            self.error = (self.proc.stderr.read() or b"").decode("utf-8", "replace").strip().splitlines()[-1:][0]
        except (OSError, ValueError, IndexError):
            self.error = ""

    def close(self) -> None:
        self.alive = False
        proc = self.proc
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=2)
        if self._thread is not threading.current_thread():
            self._thread.join(timeout=2)


class SumRing:
    """Several rings read as one: an app with a few sound streams (a browser's tabs) comes through as one sound."""

    def __init__(self) -> None:
        self.rings: list = []

    def read(self, n: int) -> np.ndarray:
        out = np.zeros((n, 2), dtype=np.float32)
        for ring in list(self.rings):
            out += ring.read(n)
        return out


class AppCapture:
    """One app's sound on Linux (its process and the processes it started), like Windows' process loopback:
    every sound stream it plays, each read with parec --monitor-stream. Streams it starts later (another tab
    playing) are picked up as they come; it ends once the app plays nothing."""

    CHECK_S = 2.0

    def __init__(self, pids: set[int], name: str, owner: str):
        self.pid, self.name, self.owner = min(pids), name, owner
        self.pids = set(pids)
        self.ring = SumRing()
        self._readers: dict[int, tuple[Parec, object]] = {}
        self._alive = True
        self._follow(self._mine())
        if not self._readers:
            raise RuntimeError("it plays no sound yet")
        self._checked = time.monotonic()

    def _mine(self) -> set[int]:
        return {int(s["index"]) for s in app_streams() if s["pid"] in self.pids}

    def _follow(self, streams: set[int]) -> None:
        from sprigcast.sources.audio import AudioRing

        for index in set(self._readers) - streams:
            reader, ring = self._readers.pop(index)
            reader.close()
            self.ring.rings.remove(ring)
        for index in streams - set(self._readers):
            ring = AudioRing()
            self.ring.rings.append(ring)
            self._readers[index] = (Parec(ring, f"{self.owner}-{self.name}", stream=index), ring)

    @property
    def alive(self) -> bool:
        if not self._alive:
            return False
        now = time.monotonic()
        if now - self._checked >= self.CHECK_S:
            self._checked = now
            mine = self._mine()
            self._follow({i for i in mine if i not in self._readers or self._readers[i][0].alive})
            self._alive = bool(self._readers)
        return self._alive

    def close(self) -> None:
        self._alive = False
        for reader, _ring in list(self._readers.values()):
            reader.close()
