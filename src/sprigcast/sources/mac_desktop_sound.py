"""A Mac's desktop sound: everything the Mac plays except SprigCast's own sound, as on Windows.

macOS has no loopback device. Since macOS 14.2, Core Audio can "tap" what apps play, and SprigCast's small helper
(packaging/unix/mac_desktop_audio.m, Contents/MacOS/SprigCastDesktopAudio in the app) does that, leaving
SprigCast's own process out. It writes 32-bit float stereo to its stdout and says its sample rate once on stderr
("format 48000 2"); here that becomes 48 kHz stereo in the source's buffer, which the mixer reads like any other
desktop sound. The helper stops when its stdin closes, so it never outlives SprigCast.

macOS asks the person once before an app may record what the Mac plays; until they say yes the tap gives
silence. A Mac older than 14.2 has no taps: the helper says so and the source's status passes it on.
"""

from __future__ import annotations

import logging
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import numpy as np

log = logging.getLogger(__name__)

HELPER = "SprigCastDesktopAudio"
ENV = "SPRIGCAST_DESKTOP_AUDIO_HELPER"  # another helper, for tests and development
CHUNK = 4096 * 8  # bytes per read: about 21 ms at 48 kHz
STATUS = {2: "desktop sound needs macOS 14.2 or newer", 3: "macOS refused to share what the Mac plays"}
SILENT_SAY_S = 20.0  # only silence this long after starting is said once (nothing playing, or not allowed)
AGAIN = 9  # the helper's code for "a process left out started playing: start me again" (also SprigCast's own)
LOOK_S = 10.0  # how often SprigCast looks for programs it started since, to leave their sound out too


def left_out() -> list[int]:
    """SprigCast and every program it started (its page helper, sound players): their sound never goes back into
    the stream. A Mac echoed SprigCast's own listening about 0.4 s late (Maple, 0.6 build 5)."""
    own = os.getpid()
    try:
        from sprigcast.core import processes

        running = processes.snapshot()
    except OSError:
        return [own]
    children: dict[int, list[int]] = {}
    for item in running:
        # The desktop sound helper itself never: it hears nothing of its own, and each new one counted as "a program
        # SprigCast started" restarted the helper every 20 s, its dead pid piling onto the list (Maple, build 9).
        if Path(item.name).name != HELPER:
            children.setdefault(item.parent, []).append(item.pid)
    found, waiting = [own], [own]
    while waiting:
        for child in children.get(waiting.pop(), []):
            if child not in found:
                found.append(child)
                waiting.append(child)
    return sorted(found)


def helper_path() -> Path | None:
    """The helper inside SprigCast.app (Contents/MacOS, next to the launcher), or ENV's."""
    given = os.environ.get(ENV)
    if given:
        return Path(given) if Path(given).exists() else None
    try:
        contents = Path(sys.executable).resolve().parents[3]  # Contents/Resources/python/bin/python3.12
    except IndexError:
        return None
    found = contents / "MacOS" / HELPER
    return found if found.exists() else None


def parse_format(line: str) -> int | None:
    """The sample rate from the helper's "format <rate> <channels>" line, or None for any other line."""
    parts = line.split()
    if len(parts) == 3 and parts[0] == "format":
        try:
            rate = int(float(parts[1]))
        except ValueError:
            return None
        return rate if rate > 0 else None
    return None


ENGINE_OFF = "SPRIGCAST_NO_NATIVE_MAC_DESKTOP"  # =1: Python runs the helper and reads its sound, as before


class EngineDevice:
    """What the engine runs for a Mac's desktop sound (sc_capture_open's "helper" device, capture.cpp): the helper
    and its --exclude-pid list, tab-separated. The engine runs it and its sound goes straight into the mix; Python
    copied every 21 ms piece through a reader thread, numpy and soxr. Asked for every mix block, so the list of
    programs SprigCast started is looked at on a thread of its own every LOOK_S; one seen on two looks in a row
    joins it, and the new text makes the engine start the helper again with it left out."""

    def __init__(self):
        self._pids = left_out()
        self._seen: set[int] = set()
        self._looked = time.monotonic()
        self._looking = False

    def text(self, helper: Path) -> str:
        now = time.monotonic()
        if not self._looking and now - self._looked >= LOOK_S:
            self._looking, self._looked = True, now
            threading.Thread(target=self._look, name="desktop-sound-look", daemon=True).start()
        args = ["helper", str(helper)]
        for pid in self._pids:
            args += ["--exclude-pid", str(pid)]
        return "\t".join(args)

    def _look(self) -> None:
        try:
            now = set(left_out())
            new, self._seen = (now - set(self._pids)) & self._seen, now - set(self._pids)
            if new:
                log.info("desktop sound: SprigCast started %d more program(s), leaving their sound out too", len(new))
                self._pids = sorted((set(self._pids) & now) | new)  # the ones that have ended drop off
        finally:
            self._looking = False


def engine_device(source) -> str:
    """The engine's device text for this source's desktop sound; RuntimeError when the engine shouldn't run it
    (switched off, or no helper in this build: Python says why)."""
    if os.environ.get(ENGINE_OFF):
        raise RuntimeError(f"{ENGINE_OFF} is set")
    helper = helper_path()
    if helper is None:
        raise RuntimeError(f"{HELPER} not found in the app")
    found = source.__dict__.get("_engine_device")
    if found is None:
        found = source.__dict__["_engine_device"] = EngineDevice()
    return found.text(helper)


def run(source) -> None:
    """Capture until the source stops: start the helper, feed its sound to source.ring, start it again if it
    ends. Problems are logged once each, not every retry."""
    from sprigcast.sources.audio import RETRY_SECONDS

    said: set[str] = set()

    def say_once(text: str) -> None:
        if text not in said:
            said.add(text)
            log.info("%s: %s", source.id, text)

    while not source._stop.is_set():
        source._restart.clear()
        if getattr(source, "_engine_has_it", False):
            return  # the engine runs the helper now (engine_device)
        helper = helper_path()
        if helper is None:
            source.status = "desktop sound helper missing from this build"
            say_once(f"desktop sound: {HELPER} not found in the app (trying again every {RETRY_SECONDS:g} s)")
            source._restart.wait(RETRY_SECONDS)
            continue
        code = _capture(source, helper, say_once)
        if code == AGAIN:
            continue  # at once: something of SprigCast's started playing, or it started another program
        if code in STATUS:
            source.status = STATUS[code]
            say_once(f"desktop sound: {STATUS[code]}")
            if code == 2:
                return  # no taps on this macOS: retrying won't change that
        if not (source._stop.is_set() or source._restart.is_set()):
            source._restart.wait(RETRY_SECONDS)


def _capture(source, helper: Path, say_once) -> int | None:
    """One run of the helper. Returns its exit code (None when SprigCast stopped it)."""
    import soxr

    from sprigcast.sources.audio import CHANNELS, SAMPLE_RATE

    pids = left_out()
    args = [str(helper)]
    for pid in pids:
        args += ["--exclude-pid", str(pid)]
    again = threading.Event()
    try:
        proc = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                bufsize=0)
    except OSError as exc:
        say_once(f"desktop sound: the helper didn't start ({exc})")
        return None
    rate: list[int] = []
    ready = threading.Event()

    def read_stderr() -> None:
        for raw in iter(proc.stderr.readline, b""):
            line = raw.decode("utf-8", "replace").strip()
            found = parse_format(line)
            if found and not rate:
                rate.append(found)
                ready.set()
                log.info("%s: desktop sound: the Mac's sound at %d Hz, leaving SprigCast out", source.id, found)
            elif line.startswith("again:"):
                log.info("%s: desktop sound: %s", source.id, line[6:].strip())
            elif line:
                say_once(f"desktop sound helper: {line}")
        ready.set()

    threading.Thread(target=read_stderr, name=f"audio-{source.id}-helper", daemon=True).start()
    stopper = threading.Thread(target=_stop_when_asked, args=(source, proc, set(pids), again), name=f"audio-{source.id}-stop",
                               daemon=True)
    stopper.start()
    try:
        ready.wait(10)
        if not rate:
            if proc.poll() is None:
                proc.wait(timeout=5)
            return proc.poll()
        resampler = soxr.ResampleStream(rate[0], SAMPLE_RATE, CHANNELS, dtype="float32") \
            if rate[0] != SAMPLE_RATE else None
        source.status = "capturing everything but SprigCast"
        frame = 4 * CHANNELS
        left = b""
        started, heard = time.monotonic(), False
        while not (source._stop.is_set() or source._restart.is_set()):
            data = proc.stdout.read(CHUNK)
            if not data:
                break
            data = left + data
            whole = len(data) - len(data) % frame
            left = data[whole:]
            samples = np.frombuffer(data[:whole], dtype=np.float32).reshape(-1, CHANNELS)
            if not heard:
                if samples.size and float(np.abs(samples).max()) > 1e-4:
                    heard = True
                    say_once("desktop sound: hearing the Mac's sound")
                elif time.monotonic() - started > SILENT_SAY_S:
                    say_once(f"desktop sound: only silence for {SILENT_SAY_S:g} s (nothing playing, or macOS "
                             "hasn't allowed recording the Mac's sound)")
            if resampler is not None:
                samples = resampler.resample_chunk(samples)
            source.ring.write(np.ascontiguousarray(samples, dtype=np.float32))
        if source._stop.is_set() or source._restart.is_set():
            return None
        code = proc.wait(timeout=5)
        if again.is_set() or code == AGAIN:
            return AGAIN
        source.status = "desktop sound stopped, retrying"
        return code
    except Exception as exc:  # noqa: BLE001 (the helper went away mid-read)
        say_once(f"desktop sound stopped: {exc}")
        return None
    finally:
        _end(proc)


def _stop_when_asked(source, proc, pids: set[int] | None = None, again: threading.Event | None = None) -> None:
    """Closing the helper's stdin ends it: done as soon as the source stops or changes device, or (again set)
    when SprigCast started a program whose sound the running tap doesn't leave out."""
    looked, seen = time.monotonic(), set()
    while proc.poll() is None:
        if source._restart.wait(0.5) or source._stop.is_set():
            _end(proc)
            return
        if pids is not None and again is not None and time.monotonic() - looked >= LOOK_S:
            looked = time.monotonic()
            # Only a program seen on two looks in a row: short runs (ps itself, a quick tool) come and go.
            now = set(left_out()) - pids - {proc.pid}
            new, seen = now & seen, now
            if new:
                log.info("%s: desktop sound: SprigCast started %d more program(s), leaving their sound out too",
                         source.id, len(new))
                again.set()
                _end(proc)
                return


def _end(proc) -> None:
    try:
        if proc.stdin and not proc.stdin.closed:
            proc.stdin.close()
    except OSError:
        pass
    try:
        proc.wait(timeout=2)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=2)


class AppCapture:
    """One app's sound on a Mac (Application Audio): the helper tapping only that app's processes, read into
    `ring` at 48 kHz on its own thread. Like Windows' process loopback for sources/app_audio.py."""

    START_S = 5.0

    def __init__(self, pids: set[int], name: str, owner: str):
        import soxr

        from sprigcast.sources.audio import CHANNELS, SAMPLE_RATE, AudioRing

        helper = helper_path()
        if helper is None:
            raise RuntimeError(f"{HELPER} not found in the app")
        self.pid, self.name, self.owner = min(pids), name, owner
        self.ring = AudioRing()
        args = [str(helper)]
        for pid in sorted(pids):
            args += ["--include-pid", str(pid)]
        self.proc = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                     bufsize=0)
        self._rate = 0
        self._ready = threading.Event()
        self._last = ""
        threading.Thread(target=self._read_stderr, name=f"app-audio-{owner}-{self.pid}-say", daemon=True).start()
        self._ready.wait(self.START_S)
        if not self._rate:
            _end(self.proc)
            raise RuntimeError(self._last.removeprefix("error: ") or "the Mac's sound tap didn't start")
        self._resampler = soxr.ResampleStream(self._rate, SAMPLE_RATE, CHANNELS, dtype="float32") \
            if self._rate != SAMPLE_RATE else None
        self._thread = threading.Thread(target=self._read, name=f"app-audio-{owner}-{self.pid}", daemon=True)
        self._thread.start()

    def _read_stderr(self) -> None:
        for raw in iter(self.proc.stderr.readline, b""):
            line = raw.decode("utf-8", "replace").strip()
            found = parse_format(line)
            if found and not self._rate:
                self._rate = found
                self._ready.set()
            elif line:
                self._last = line
        self._ready.set()

    def _read(self) -> None:
        left = b""
        while True:
            try:
                data = self.proc.stdout.read(CHUNK)
            except (OSError, ValueError):
                break
            if not data:
                break
            data = left + data
            whole = len(data) - len(data) % 8
            left = data[whole:]
            samples = np.frombuffer(data[:whole], dtype=np.float32).reshape(-1, 2)
            if self._resampler is not None:
                samples = self._resampler.resample_chunk(samples)
            self.ring.write(np.ascontiguousarray(samples, dtype=np.float32))

    @property
    def alive(self) -> bool:
        return self.proc.poll() is None

    def close(self) -> None:
        _end(self.proc)
