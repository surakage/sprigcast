"""A web page's sound for SprigCast's mixer. SprigCastPages (CEF) hands over what each page plays, as float32
stereo at 48 kHz, over its pipe (app/browser_helper.py); the page's strip in Sound reads it here.

So an alert's sound gets its own row in the Sound card: volume, mute, filters, monitoring and ducking under your
mic, like any other sound.
"""

from __future__ import annotations

import logging
import threading
import time

import numpy as np

from sprigcast.sources.audio import AudioRing

log = logging.getLogger(__name__)

SAMPLE_RATE = 48000
PRIME = 4096  # samples gathered after a quiet spell before playing: two of a page's 2048-sample pieces (~85 ms),
# so one piece arriving late doesn't run it dry (2048 left no slack: 14 ms gaps every few seconds in a phone's sound,
# user/Briar 2026-12-09)
FADE = 96  # samples (2 ms) faded at a dry run's edges, so a gap is a soft dip instead of a click
IDLE_S = 0.13  # a page that hands over nothing for this long has stopped playing (its pieces come every ~43 ms)
DRY_LOG_S = 60.0  # dry runs are logged at most this often, with a count


class PageSound:
    """One page's sound: the pipe writes write(). With the engine's mixer each piece goes straight into it (feed);
    otherwise the mixer reads read()."""

    def __init__(self):
        self.ring = AudioRing(capacity=SAMPLE_RATE)  # at most a second behind
        self._heard = False  # said once in the log: the first sound this page sent to the mixer
        self.on_desktop_reason = ""
        self.silent = False  # the page's Silent switch: what the page still sends is thrown away here
        self._resamplers: dict[int, object] = {}
        self._primed = False
        self._fade_in = False  # the next read after a dry run starts with a fade
        self._dry = 0  # dry runs since the last log line
        self._dry_logged = 0.0
        self._lock = threading.Lock()
        self._out = None  # (push(samples), quiet() -> bool): the engine's mixer, when it's fed from here
        self._quiet = False  # the engine queues this page's silence itself (sprigcore.SoundMixer.quiet)
        self._wrote = 0.0

    def write(self, samples: np.ndarray, rate: int = SAMPLE_RATE) -> None:
        """Stereo float32 frames (n, 2) the page played."""
        if self.silent:
            return
        if not self._heard:
            self._heard = True
            log.info("browser source sound: the page's first sound reached the mixer (%d Hz)", rate)
        if rate != SAMPLE_RATE:
            stream = self._resamplers.get(rate)
            if stream is None:
                import soxr

                stream = self._resamplers[rate] = soxr.ResampleStream(rate, SAMPLE_RATE, 2, dtype="float32")
            samples = stream.resample_chunk(samples)
        samples = np.ascontiguousarray(samples, dtype=np.float32)
        with self._lock:
            if self._out is not None and self._hand_on(samples):
                return
        self.ring.write(samples)

    def feed(self, out) -> None:
        """``out``: (push, quiet) of the engine's mixer, which gets every piece as it comes, on the pipe's thread: a
        page's sound no longer waits for Python's sound thread to come round. None: read() again."""
        with self._lock:
            self._out, self._quiet, self._primed = out, False, False
            waiting = len(self.ring)
            if out is not None and waiting:
                self._hand_on(self.ring.read(waiting))

    @property
    def fed(self) -> bool:
        return self._out is not None

    def rest_if_idle(self) -> None:
        """The page plays nothing just now: the engine keeps silence queued, so its next sound isn't cut into."""
        if self._quiet or time.monotonic() - self._wrote < IDLE_S:
            return
        with self._lock:
            if self._out is not None and not self._quiet and time.monotonic() - self._wrote >= IDLE_S:
                self._hand_on(None)

    def _hand_on(self, samples) -> bool:
        push, quiet = self._out
        try:
            if samples is None or not samples.any():
                if not self._quiet:
                    self._quiet = quiet()
                    if not self._quiet:  # an engine that can't: silence is pushed like any sound
                        push(samples if samples is not None else np.zeros((1024, 2), np.float32))
            else:
                if self.on_desktop_reason:
                    return True
                push(samples)
                self._quiet, self._wrote = False, time.monotonic()
            return True
        except Exception as exc:  # noqa: BLE001 (its mixer closed: read() again)
            log.info("browser source sound: the engine's mixer takes it no more (%s)", exc)
            self._out = None
            return False

    def read(self, n: int) -> np.ndarray:
        """n frames for the mixer. After a quiet spell, waits for a little sound to gather first. Running dry fades
        out what's left instead of cutting to silence, and the sound fades back in once it has gathered again."""
        with self._lock:
            if not self._primed:
                if len(self.ring) < max(n, PRIME):
                    return np.zeros((n, 2), dtype=np.float32)
                self._primed = True
            dry = len(self.ring) < n
            have = len(self.ring)
            out = self.ring.read(n)
            if self._fade_in:
                k = min(FADE, n)
                out[:k] *= np.linspace(0.0, 1.0, k, dtype=np.float32)[:, None]
                self._fade_in = False
            if dry:
                self._primed = False  # ran dry: the next sound starts cleanly
                self._fade_in = True
                k = min(FADE, have)
                if k:
                    out[have - k:have] *= np.linspace(1.0, 0.0, k, dtype=np.float32)[:, None]
                if have:  # sound stopped mid-flow (not just a page going quiet): worth a line
                    self._dry += 1
                    self._say_dry()
            return out

    def _say_dry(self) -> None:
        now = time.monotonic()
        if self._dry_logged and now - self._dry_logged < DRY_LOG_S:
            return
        log.info("browser source sound: the page's sound ran dry %d time(s) (pieces came late)", self._dry)
        self._dry, self._dry_logged = 0, now
