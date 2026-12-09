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
