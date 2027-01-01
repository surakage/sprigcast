"""Sound on Linux: microphones, desktop sound and one app's sound through PulseAudio or PipeWire.

Every current desktop Linux runs one of the two, and PipeWire answers PulseAudio's tools too, so SprigCast asks
the same two small tools on both (from pulseaudio-utils, there by default on Ubuntu and most desktops):

    pactl -f json list sources       microphones, and each output's "monitor" (what that output plays)
    pactl -f json list sink-inputs   the apps playing sound right now, with their process ids
    parec -d NAME ...                one of those, as 48 kHz stereo float on its stdout
    parec --monitor-stream=N ...     one app's sound only (Application Audio)

"@DEFAULT_SOURCE@" and "@DEFAULT_MONITOR@" follow the system's default mic and output as they change.

A stock Ubuntu 24.04 runs PipeWire without pulseaudio-utils (Dew's Ubuntu PC, build 29, row 143: no sound at all).
There, PipeWire's own tools do the same jobs (TOOLS == "pipewire"):

    pw-dump                          every node: microphones (Audio/Source), outputs (Audio/Sink), apps' streams
    pw-record --raw ... -            a microphone, an output's sound (stream.capture.sink) or one app's stream
    pw-play --raw ... -              monitoring (audio/monitor.py)
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import threading
import time

import numpy as np

log = logging.getLogger(__name__)

DEFAULT_MIC = "@DEFAULT_SOURCE@"
DEFAULT_OUTPUT = "@DEFAULT_MONITOR@"
CHUNK = 4096 * 8  # bytes per read: about 21 ms of 48 kHz stereo float
NEEDS = ("needs PipeWire or PulseAudio with their tools: install pipewire-bin (pw-record) or pulseaudio-utils "
         "(pactl and parec)")
LIST_TTL_S = 1.0  # a picker opening and a source starting share one listing

_lock = threading.Lock()
_cached: dict[str, tuple[float, list[dict]]] = {}


TOOLS_TTL_S = 5.0  # asked for every desktop sound at every step of the mixer: PATH is looked through this often
_tools: tuple[float, str, str] | None = None  # when, in which PATH, and the answer


def tools() -> str:
    """Which tools this Linux has: "pulse" (pactl and parec, on PulseAudio or PipeWire), "pipewire" (PipeWire's own
    pw-dump and pw-record) or "" (no sound). Kept for TOOLS_TTL_S: looking through PATH each time was a seventh of the
    sound thread's Python."""
    global _tools
    now, path = time.monotonic(), os.environ.get("PATH", "")
    if _tools is None or _tools[1] != path or not 0 <= now - _tools[0] < TOOLS_TTL_S:
        _tools = now, path, _look_for_tools()
    return _tools[2]


def _look_for_tools() -> str:
    if shutil.which("pactl") and shutil.which("parec"):
        return "pulse"
    if shutil.which("pw-dump") and shutil.which("pw-record"):
        return "pipewire"
    return ""


_raw: list[bool] = []


def pw_raw() -> bool:
    """Whether pw-record and pw-play take --raw (PipeWire 1.2 and later). Ubuntu 24.04's 1.0.5 doesn't: "pw-record:
    unrecognized option '--raw'" (Dew's Ubuntu PC, build 30, row 143). Without it they read and write a WAV file:
    SprigCast skips the header pw-record writes and gives pw-play one of its own."""
    if not _raw:
        try:
            done = subprocess.run(["pw-record", "--help"], capture_output=True, timeout=5)
            _raw.append(b"--raw" in done.stdout + done.stderr)
        except (OSError, subprocess.SubprocessError):
            _raw.append(True)
        if not _raw[0]:
            log.info("pw-record has no --raw (an older PipeWire): sound goes through WAV headers")
    return _raw[0]


def wav_header(rate: int, channels: int = 2) -> bytes:
    """A WAV header for 32-bit float of unknown length, for pw-play without --raw."""
    import struct

    block = 4 * channels
    fmt = struct.pack("<HHIIHH", 3, channels, rate, rate * block, block, 32)
    return (b"RIFF" + struct.pack("<I", 0xFFFFFFFF) + b"WAVE" + b"fmt " + struct.pack("<I", len(fmt)) + fmt
            + b"data" + struct.pack("<I", 0xFFFFFFFF))


def skip_wav_header(data: bytes) -> bytes | None:
    """The sound after a WAV header at the start of `data`, or None while the header isn't all there yet."""
    if not data.startswith(b"RIFF"):
        return data if len(data) >= 4 else None
    at = data.find(b"data", 12)
    if at < 0 or len(data) < at + 8:
        return None if len(data) < 65536 else data  # no header after 64 KB: take it as it comes
    return data[at + 8:]


MAX_SAMPLE = 16.0  # +24 dB: past this a "sample" is not sound (see Parec._only_sound)


def tool_name() -> str:
    return "pw-record" if tools() == "pipewire" else "parec"


def available() -> bool:
    return bool(tools())


def _pw_nodes() -> list[dict]:
    """PipeWire's audio nodes from pw-dump, as {"id", "serial", "class", "name", "label", "pid", "app"}."""
    with _lock:
        now = time.monotonic()
        hit = _cached.get("pw-dump")
        if hit is not None and now - hit[0] < LIST_TTL_S:
            return hit[1]
        try:
            out = subprocess.run(["pw-dump"], capture_output=True, timeout=3, check=True)
            dump = json.loads(out.stdout.decode("utf-8", "replace") or "[]")
        except (OSError, subprocess.SubprocessError, ValueError) as exc:
            log.info("pw-dump couldn't list the sound devices: %s", exc)
            dump = []
        found = []
        for item in dump if isinstance(dump, list) else []:
            if not isinstance(item, dict) or item.get("type") != "PipeWire:Interface:Node":
                continue
            props = (item.get("info") or {}).get("props") or {}
            kind = str(props.get("media.class") or "")
            if kind not in ("Audio/Source", "Audio/Sink", "Audio/Duplex", "Stream/Output/Audio"):
                continue
            name = str(props.get("node.name") or "")
            try:
                pid = int(props.get("application.process.id") or 0)
            except (TypeError, ValueError):
                pid = 0
            found.append({"id": int(item.get("id") or 0), "serial": str(props.get("object.serial") or item.get("id")),
                          "class": kind, "name": name, "label": str(props.get("node.description") or name),
                          "pid": pid,
                          "app": str(props.get("application.process.binary") or props.get("application.name") or "")})
        _cached["pw-dump"] = (now, found)
        return found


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
    if tools() == "pipewire":  # an output's sound is read from the output itself (stream.capture.sink)
        out: list[dict[str, str | bool]] = []
        for node in _pw_nodes():
            if node["class"] in ("Audio/Source", "Audio/Duplex") and node["name"]:
                out.append({"name": node["name"], "label": node["label"], "monitor": False})
            elif node["class"] == "Audio/Sink" and node["name"]:
                out.append({"name": node["name"] + ".monitor", "label": "Monitor of " + node["label"],
                            "monitor": True})
        return out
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
    if tools() == "pipewire":
        return [{"name": n["name"], "label": n["label"]} for n in _pw_nodes() if n["class"] == "Audio/Sink" and n["name"]]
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
    if tools() == "pipewire":  # a stream is read by its serial (pw-record --target)
        return [{"index": int(n["serial"]) if str(n["serial"]).isdigit() else n["id"], "pid": n["pid"], "app": n["app"]}
                for n in _pw_nodes() if n["class"] == "Stream/Output/Audio"]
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


def said_why(text: str) -> str:
    """The line of a tool's error output that says what went wrong, not the last line of its usage text (build 30:
    "parec ended:   -q  --quality  Resampler quality...")."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    for line in lines:
        if any(word in line.lower() for word in ("error", "unrecognized", "invalid", "failed", "not found", "no such",
                                                 "refused", "can't", "cannot")):
            return line[:200]
    return lines[0][:200] if lines else ""


class Parec:
    """One parec reading into `ring` (an AudioRing) on its own thread until closed or it ends."""

    def __init__(self, ring, owner: str, device: str | None = None, stream: int | None = None):
        self.ring, self.owner = ring, owner
        self.tool = tool_name()
        self._header = self.tool == "pw-record" and not pw_raw()  # a WAV header comes first
        args = (record_args(owner, device, stream) if tools() == "pipewire" else
                ["parec", "--format=float32le", "--rate=48000", "--channels=2", "--latency-msec=20",
                 "--client-name=SprigCast", f"--stream-name={owner}"]
                + ([f"--monitor-stream={stream}"] if stream is not None else ["-d", device or DEFAULT_MIC]))
        self.proc = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                     stderr=subprocess.PIPE, bufsize=0)
        self.alive = True
        self.error = ""
        # Named for the tool that reads: pw-record's thread was still "parec-mic" (Ubuntu VM, build 31, row 177).
        self._thread = threading.Thread(target=self._read, name=f"{self.tool}-{owner}", daemon=True)
        self._thread.start()

    def _next_chunk(self) -> bytes:
        """Waits for the tool's next sound. Its own call, so the stall watch sees a wait here (pacing._IDLE_CALLS),
        not a busy reader: "everything waited 1,016 ms ... parec-mic at pulse.py:253" was this read waiting."""
        return self.proc.stdout.read(CHUNK)

    def _read(self) -> None:
        left = b""
        try:
            while True:
                data = self._next_chunk()
                if not data:
                    break
                data = left + data
                if self._header:
                    after = skip_wav_header(data)
                    if after is None:
                        left = data
                        continue
                    self._header, data = False, after
                whole = len(data) - len(data) % 8
                left = data[whole:]
                if whole:
                    self.ring.write(self._only_sound(np.frombuffer(data[:whole], dtype=np.float32).reshape(-1, 2)))
        except (OSError, ValueError):
            pass
        self.alive = False
        try:
            self.error = said_why((self.proc.stderr.read() or b"").decode("utf-8", "replace"))
        except (OSError, ValueError):
            self.error = ""

    _junk_said = False

    def _only_sound(self, frames: np.ndarray) -> np.ndarray:
        """The samples, with anything no sound can be (not a number, or past +24 dB) silenced. When PipeWire
        restarted, pw-record's own words came through as samples: a "+646 dB" peak and the master at 0 dB, 3 of 3
        times (Ubuntu test PC, build 50). One max per chunk keeps this cheap."""
        peak = float(np.max(np.abs(frames))) if frames.size else 0.0
        if np.isfinite(peak) and peak <= MAX_SAMPLE:
            return frames.copy()
        clean = np.nan_to_num(frames, nan=0.0, posinf=0.0, neginf=0.0)
        clean[np.abs(clean) > MAX_SAMPLE] = 0.0
        if not self._junk_said:
            self._junk_said = True
            log.warning("%s for %s sent something that isn't sound (peak %s); it was silenced", self.tool,
                        self.owner, "not a number" if not np.isfinite(peak) else f"{peak:.3g}")
        return clean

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


def record_args(owner: str, device: str | None = None, stream: int | None = None) -> list[str]:
    """pw-record reading 48 kHz stereo float to its stdout: a mic, an output's sound or one app's stream."""
    args = ["pw-record", *(["--raw"] if pw_raw() else []), "--format=f32", "--rate=48000", "--channels=2",
            "-P", f"media.name=SprigCast {owner}", "-P", "node.name=SprigCast"]
    if stream is not None:
        args += ["--target", str(stream)]
    else:
        target = device or DEFAULT_MIC
        if target == DEFAULT_OUTPUT:
            args += ["-P", "stream.capture.sink=true"]  # the default output's sound
        elif target.endswith(".monitor"):
            args += ["-P", "stream.capture.sink=true", "--target", target[: -len(".monitor")]]
        elif target != DEFAULT_MIC:
            args += ["--target", target]
    return [*args, "-"]


def play_args(sink: str | None, rate: int) -> list[str]:
    """pw-play taking 48 kHz stereo float on its stdin, for monitoring (audio/monitor.py)."""
    args = ["pw-play", *(["--raw"] if pw_raw() else []), "--format=f32", f"--rate={rate}", "--channels=2", "-P", "media.name=SprigCast Monitoring"]
    if sink:
        args += ["--target", sink]
    return [*args, "-"]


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
