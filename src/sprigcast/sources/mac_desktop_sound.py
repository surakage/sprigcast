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
from pathlib import Path

import numpy as np

log = logging.getLogger(__name__)

HELPER = "SprigCastDesktopAudio"
ENV = "SPRIGCAST_DESKTOP_AUDIO_HELPER"  # another helper, for tests and development
CHUNK = 4096 * 8  # bytes per read: about 21 ms at 48 kHz
STATUS = {2: "desktop sound needs macOS 14.2 or newer", 3: "macOS refused to share what the Mac plays"}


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

    try:
        proc = subprocess.Popen([str(helper), "--exclude-pid", str(os.getpid())], stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0)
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
            elif line:
                say_once(f"desktop sound helper: {line}")
        ready.set()

    threading.Thread(target=read_stderr, name=f"audio-{source.id}-helper", daemon=True).start()
    stopper = threading.Thread(target=_stop_when_asked, args=(source, proc), name=f"audio-{source.id}-stop",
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
        while not (source._stop.is_set() or source._restart.is_set()):
            data = proc.stdout.read(CHUNK)
            if not data:
                break
            data = left + data
            whole = len(data) - len(data) % frame
            left = data[whole:]
            samples = np.frombuffer(data[:whole], dtype=np.float32).reshape(-1, CHANNELS)
            if resampler is not None:
                samples = resampler.resample_chunk(samples)
            source.ring.write(np.ascontiguousarray(samples, dtype=np.float32))
        if source._stop.is_set() or source._restart.is_set():
            return None
        source.status = "desktop sound stopped, retrying"
        return proc.wait(timeout=5)
    except Exception as exc:  # noqa: BLE001 (the helper went away mid-read)
        say_once(f"desktop sound stopped: {exc}")
        return None
    finally:
        _end(proc)


def _stop_when_asked(source, proc) -> None:
    """Closing the helper's stdin ends it: done as soon as the source stops or changes device."""
    while proc.poll() is None:
        if source._restart.wait(0.5) or source._stop.is_set():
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
