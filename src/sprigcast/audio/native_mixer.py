"""The engine's sound mixer, driven from Python (docs/native-engine.md "Sound").

The mix itself is made in C++ (sprigcore.SoundMixer) on a thread of
the engine's own, paced by the clock, so a busy Python (the GIL) never makes the sound stutter: per sound mono,
balance, delay, the fade of a sound per bloom, volume, ducking, every named track, the clean track and the monitor
mix. Sounds the engine plays itself (video and sound files) go straight from their player into the mix; the others
are still made in Python and pushed in by the feeder thread here, one block ahead, with their filters applied. The
feeder also hands the finished blocks to each output and the levels to the meters.

Microphones and desktop sounds with no filters are read by the engine too (sprigcore.SoundCapture, WASAPI on a
thread of its own pushing straight into the mix); one whose device the engine can't find goes back to Python's
capture.

Built-in filters (gain, noise gate, compressor, limiter, invert polarity, ducking) run in the mix too; a chain with
any other filter stays in Python. Monitoring and "Sound out" to a device are played by the engine
(sprigcore.SoundPlayback, WASAPI on its own thread) straight from the mix: EngineMonitor. Audio visualizers hear
and draw in the engine too (sprigcore.SoundVisual, NativeMixer.visual): their sound never passes through Python.

SPRIGCAST_NO_NATIVE_CAPTURE=1 keeps Python's capture;
SPRIGCAST_NO_NATIVE_FILTERS=1 runs every filter chain in Python; SPRIGCAST_NO_NATIVE_MONITOR=1 plays monitoring
from Python; SPRIGCAST_NO_NATIVE_VISUALIZER=1 draws audio visualizers in Python.
"""

from __future__ import annotations

import copy
import logging
import os
import sys
import threading
import time
import weakref
from collections.abc import Callable

import numpy as np

from sprigcast import sprigcore
from sprigcast.audio import listen, peek
from sprigcast.audio.mixer import (
    BLOCK,
    FLOOR_DB,
    LEVELS_EVERY,
    Ducking,
    is_monitor_only,
    is_monitored,
    is_mono,
    is_duck_kept,
    is_voice,
    monitor_db,
    source_gain,
    source_tracks,
    to_db,
)
from sprigcast.audio import notes
from sprigcast.core.filters import SOUND_LEVELS

SYSTEM_NAME = {"win32": "Windows", "darwin": "macOS"}.get(sys.platform, "Linux")  # log words per system (Lichen)
log = logging.getLogger(__name__)

CAPTURE_GIVE_UP_S = 4.0  # a capture that never found its device by then goes back to Python's
# A device delivering less than SLOW_SHARE of its rate for SLOW_FOR_S is opened again. A capture card's sound gave
# about 25,000 of 48,000 samples a second for 16 minutes of choppy game sound, with only "ran dry" lines in the log,
# and came right when something happened to reopen it (Mikedog151, build 38, 2026-12-03).
SLOW_SHARE = 0.9
# ...and back only at RECOVER_SHARE: a VM's sound card at 43,100 of 48,000 (just under 90%) flipped "choppy sound" and
# "full rate again" 19 times in 6.7 s (Lichen, Ubuntu VM, build 10). "Choppy" is said at most once a SAY_AGAIN_S.
RECOVER_SHARE = 0.95
SAY_AGAIN_S = 60.0
SLOW_FOR_S = 10.0
SLOW_REOPEN_EVERY_S = 60.0  # at most this often for one device
PAUSE_S = 1.5  # a device that delivered nothing this long paused (a sound server restarting): judged afresh after
SLOW_REOPENS = 3  # reopened this many times in a row without it helping: left as it is (said once)
# A device still short of its rate after being opened once, and close to it, is steady at that rate: opening it again
# doesn't help and each time is a real gap. A VM's sound card at ~43,000 of 48,000 was opened again 5 times in 20 min
# as it hovered round SLOW_SHARE (Lichen build 15); with "the same share again" as the test, its desktop sound
# wandering 85-90% was still opened again 4 times and the mic twice (Lichen build 16). It's left as it is: the
# engine evens a steady rate out. Only a recovery that has held RECOVERED_FOR_S starts the count over.
STEADY_FROM = 0.8  # (only close to its rate: one far under it is still tried SLOW_REOPENS times)
# SPRIGCAST_SLOW_DEVICE_SAME_SHARE=1: build 16's steady test (the share at the reopen, give or take this). Under
# STEADY_FROM, a device no better than this after a reopen isn't tried again (SPRIGCAST_SLOW_DEVICE_TRY_ALL=1: is).
STEADY_WITHIN = 0.03
RECOVERED_FOR_S = 600.0


def judged_by_speed(capture_key: tuple | None) -> bool:
    """Whether a capture's samples a second say anything: a recording device's do. What plays on Windows (desktop
    sound, App sound, everything else) comes only while something plays, so a voice chat between talkers gave
    "delivers only 39,500 of 48,000" and was opened again every few minutes while live, each time a real gap, and
    "gave nothing for 31 s" was only nobody talking (E2-7110, build 13, 2026-12-13). The engine evens those out."""
    if sys.platform != "win32" or not capture_key or len(capture_key) < 2:
        return True
    return not capture_key[1]  # (device, loopback): False for a recording device


def _plugin_effects(source) -> bool:
    """A plugin's own sound (a game's effects): it comes in bursts, like a web page's. Store plugins run from the
    plugins folder as sprigcast_plugin_<name> (plugins.load_plugin_file): Maple, Mac build 5, Pond Cast still "ran
    dry (gaps you hear)" with only the sprigcast.store name known here."""
    module = type(source).__module__
    return module.startswith("sprigcast.store.") or module.startswith("sprigcast_plugin_")


class SlowDevice:
    """Watches one captured device's delivery: feed(now, frames, rate) the counts as they come; it answers "reopen"
    once the device has delivered under SLOW_SHARE of its rate for SLOW_FOR_S, "started" the first time it's seen
    slow, "recovered" when it's back, else None. A device that delivers nothing at all (a capture card with no
    signal) isn't slow: it is quiet, and has no gaps to hear. Nor is one that stopped and came back (the sound server
    restarting): while stopped it isn't judged, and a stop of PAUSE_S or more starts the window again from where it
    delivers, so the reconnect gap isn't read as choppy sound (L1-Ubuntu 0.6-5: reopened in the same second as the engine's own reconnect, and
    twice of four the reconnected sound stayed silent)."""

    def __init__(self) -> None:
        self.samples: list[tuple[float, int]] = []
        self.moved_at: float | None = None  # when its count last went up
        self.paused_s = 0.0  # the last pause's length (said once it delivers again)
        self.slow_since: float | None = None
        self.reopened_at = float("-inf")
        self.reopens = 0
        self.gave_up = False
        self.share = 1.0
        self.said_at = float("-inf")  # when "started" was last said
        self.told = False  # this slow spell's start was said (so its end is too)
        self.reopened_share: float | None = None  # what it delivered when last opened again
        self.recovered_at: float | None = None  # when it last came back to its rate

    def feed(self, now: float, frames: int, rate: int) -> str | None:
        if self.samples and frames < self.samples[-1][1]:
            self.samples.clear()  # a new capture counts from 0
        if self.samples and frames == self.samples[-1][1]:
            return None  # stopped (a reconnect, no signal): not judged until it delivers again (below: a pause)
        if not self.samples or frames > self.samples[-1][1]:
            if self.moved_at is not None and now - self.moved_at >= PAUSE_S and self.samples:
                # Nothing at all for a while, then sound again: a pause (PipeWire restarting took about 2 s), not
                # choppy sound. Counted into the 10 s it said "delivers only ~38,000 of 48,000 (choppy sound)"
                # after every restart (Lichen, 0.6 build 5). Judged afresh from here.
                self.paused_s = now - self.moved_at
                self.moved_at = now
                self.samples = [(now, frames)]
                return "paused"
            self.moved_at = now
        self.samples.append((now, frames))
        while len(self.samples) > 2 and now - self.samples[1][0] >= SLOW_FOR_S:
            self.samples.pop(0)
        (t0, f0) = self.samples[0]
        if now - t0 < SLOW_FOR_S * 0.9 or rate <= 0:
            return None
        self.share = (frames - f0) / (now - t0) / rate
        limit = RECOVER_SHARE if self.slow_since is not None else SLOW_SHARE
        slow = 0 < self.share < limit
        if not slow:
            if self.slow_since is not None and self.share >= limit:
                self.slow_since = None
                self.recovered_at = now
                told, self.told = self.told, False
                return "recovered" if told else None
            return None
        said = None
        if self.slow_since is None:
            self.slow_since = now
            if self.recovered_at is not None and now - self.recovered_at >= RECOVERED_FOR_S:
                self.reopens = 0  # back at its rate a good while: a new spell, tried afresh
                self.reopened_share = None
                self.gave_up = False
            if now - self.said_at >= SAY_AGAIN_S:
                self.said_at, self.told = now, True
                said = "started"
        if self.gave_up or now - self.reopened_at < SLOW_REOPEN_EVERY_S:
            return said
        if self.reopens >= SLOW_REOPENS:
            self.gave_up = True
            return "gave up"
        if self.reopened_share is not None and self.share >= STEADY_FROM and (
                not os.environ.get("SPRIGCAST_SLOW_DEVICE_SAME_SHARE")
                or abs(self.share - self.reopened_share) <= STEADY_WITHIN):
            self.gave_up = True
            return "steady"
        if self.reopened_share is not None and self.share <= self.reopened_share + STEADY_WITHIN and \
                not os.environ.get("SPRIGCAST_SLOW_DEVICE_TRY_ALL"):
            # Opened again and no better (or worse): a VM's mic under load went 71%, 61%, 59%, 52% over three
            # reopens, each a gap (Lichen, build 18). The cause isn't the device's open state: left as it is.
            self.gave_up = True
            return "no better"
        self.reopened_share = self.share
        self.reopened_at = now
        self.reopens += 1
        self.samples.clear()  # judged afresh once it's open again
        return "reopen"
def pause_why(pause, seconds: float) -> tuple[float, str | None]:
    """How long a device gave nothing and whose doing that was, from the engine's own reader (SoundCapture.pause), for
    the log; None when nothing was missing. Mike's mic and capture card stopped together for 1.6 s while live (E2-7110,
    0.7 build 17) and the log said only "its sound system paused", whoever held it up."""
    try:
        said = pause() if pause is not None else None
    except Exception:  # noqa: BLE001 (only for the log)
        said = None
    if said is None:
        return seconds, "its sound system paused"
    new, length, late, lost = said
    if not new:
        return seconds, None
    if late >= length * 0.5:
        why = f"this computer was too busy: SprigCast's reader got no turn for {late:.1f} s"
    elif late >= 0:
        why = f"{SYSTEM_NAME} passed on no sound; SprigCast looked all the while, at most {late * 1000:.0f} ms apart"
    else:
        why = "its sound system paused"
    if lost >= 0.05:
        why += f"; {lost:.1f} s it recorded meanwhile never came"
    elif lost >= 0 and 0 <= late < length * 0.5:
        why += "; the device itself recorded nothing meanwhile"
    return length, why


PY_CUSHION = BLOCK * 2  # a sound Python pushes keeps about 43 ms queued ahead in the engine
# A web page's sound keeps more: switching to a bloom full of pages holds Python up for 50 to 100 ms a few times,
# and with two blocks a clips page ran dry 5 to 7 times in its first 30 s on air, every time (the user's stream,
# 2026-11-27; the engine's own growing reaches four blocks only after as many gaps, then gives it back). About
# 107 ms, close to how late a page's pictures already are.
PAGE_CUSHION = BLOCK * 5
# A page's sound fed straight in (_page): the engine alone covers a piece that comes late, so it keeps the 85 ms the
# page's own queue kept before as well, about.
PAGE_FED_CUSHION = BLOCK * 8
CATCH_UP = 4  # blocks pushed at most in one go after the feeder was held up (more would only add delay)
# ... the earlier ones are read and let go, so a sound that counts its own samples (a plugin's, a replay's) stays with
# its picture: unread, they made it late by as much for as long as it played (85 ms after the engine started again,
# Dew's fault run on 0.7 test build 12, 2026-12-30).
MISSED_MOST = 94  # blocks, about 2 s: held up for longer, it goes on from where it was
AHEAD_MOST = 24  # ... and of a sound kept well ahead (ahead_of), which hands on everything it has
WAIT_MS = 200
# A sound whose device the engine reads itself, with settings that stayed as they were, is looked at in full on every
# LOOK_EVERY-th block only (about 6 times a second): a tester's weak PC spent 17 to 19% of a core here at rest and
# live, with 7 such sounds (build 5, 2026-12-27). A change of its settings (volume, mute, device...) is still seen
# on the very next block; one the settings don't show (a filter's slider) within LOOK_EVERY blocks.
# SPRIGCAST_SOUND_LOOK_ALWAYS=1 looks in full on every block, as before.
LOOK_EVERY = 8


def wanted() -> bool:
    """Whether the engine's sound library is there to mix with."""
    try:
        return sprigcore.native_parts() and sprigcore._media_lib() is not None
    except Exception:  # noqa: BLE001 (no engine)
        return False


def make_monitor(mixer, device: str | None = None):
    """What plays monitoring (device None: the Windows default) or a mix on a named device: the engine itself when
    it mixes, else audio/monitor.py's Monitor. Same calls either way."""
    from sprigcast.audio.monitor import Monitor

    from sprigcast.audio import monitor

    # The engine plays sound itself on all three: WASAPI, a Mac's Core Audio (AudioQueue) and Linux's PulseAudio
    # (PipeWire's pulse server too). Python's monitor fed its device from Python and stuttered when the computer
    # got busy (Mac 0.6 test build 5). SPRIGCAST_NO_NATIVE_MONITOR=1 keeps Python's.
    if getattr(mixer, "native", False) and monitor.BACKEND in ("wasapi", "coreaudio", "pulse") and not os.environ.get(
            "SPRIGCAST_NO_NATIVE_MONITOR"):
        return EngineMonitor(mixer, device)
    return Monitor(device)


class EngineMonitor:
    """audio/monitor.py's Monitor, played by the engine. Handed to NativeMixer.add_monitor_tap or add_tap like a
    Monitor's write; the mixer then has the engine play that mix on the device instead of handing blocks to
    Python. If the engine can't, a Python Monitor plays it (write goes there)."""

    def __init__(self, mixer, device: str | None = None):
        self.device = device
        self._mixer = mixer
        self._playback = None  # sprigcore.SoundPlayback while attached
        self._python = None  # audio/monitor.py's Monitor, if the engine couldn't
        self._started = False
        self._lock = threading.Lock()

    @property
    def running(self) -> bool:
        return self._started

    @property
    def native(self) -> bool:
        return self._playback is not None

    def start(self) -> None:
        self._started = True

    def stop(self) -> None:
        self._started = False
        self.detach()

    def attach(self, what: int) -> bool:
        """Play mix `what` (sprigcore.MIXER_MONITOR or a track index) in the engine. False: Python plays it."""
        with self._lock:
            if self._playback is not None or self._python is not None:
                return self._playback is not None
            try:
                self._playback = self._mixer._engine.play(what, self._engine_device())
                return True
            except Exception as exc:  # noqa: BLE001 (Python plays it)
                log.warning("monitor: the engine can't play it (%s); Python plays it", exc)
                from sprigcast.audio.monitor import Monitor

                self._python = Monitor(self.device)
                self._python.start()
                return False

    def _engine_device(self) -> str:
        """The device as the engine finds it: Windows and a Mac by the name shown, Linux by its sink's name."""
        if not self.device:
            return ""
        from sprigcast.audio import asio, monitor

        if asio.is_label(self.device):
            return asio.engine_device(self.device)  # two outputs of an audio interface's own driver (ASIO)

        if monitor.BACKEND == "pulse":
            from sprigcast.sources import pulse

            return pulse.find_sink(self.device) or self.device
        return self.device

    def detach(self) -> None:
        with self._lock:
            playback, python, self._playback, self._python = self._playback, self._python, None, None
        if playback is not None:
            playback.close()
        if python is not None:
            python.stop()

    def write(self, block: np.ndarray) -> None:
        python = self._python
        if python is not None:
            python.write(block)

    @property
    def status(self) -> str:
        """As Monitor's: "off", "playing on <device>", or what is wrong."""
        python, playback = self._python, self._playback
        if python is not None:
            return python.status
        if playback is None:
            return "off"
        try:
            st = playback.stats()
        except Exception as exc:  # noqa: BLE001
            return f"error: {exc}"
        if st["state"] == "playing":
            return f"playing on {st['device']}"
        if st["state"] == "starting":
            return "starting"
        return f"error: {st['error'] or st['state']}"


class LevelLog:
    """Once a minute, each sound's loudest moment in that minute goes into the log: a meter that reads "quiet"
    on the PC can then be told apart from a sound that really is silent in the mix (2026-11-21)."""

    EVERY_S = 60.0
    SILENT_MINUTES = 3  # an open microphone or capture card that gives nothing this long is said, once
    CLIP_AGAIN_S = 600.0  # a sound that keeps going over 0 dB is said this often
    HOT_DB = -3.0  # a microphone or card peaking above this most minutes has no room left before it distorts
    HOT_MINUTES = 3
    HOT_AGAIN_S = 1800.0
    NOISY_DB = -45.0  # a microphone whose quietest moment in a minute stays above this lets the room through

    def __init__(self, now: float | None = None, inputs: Callable[[], dict[str, str]] | None = None):
        self.loudest: dict[str, float] = {}
        self.since = time.monotonic() if now is None else now
        self.inputs = inputs  # sound id -> its device's name, for the microphones and cards the engine has open
        self._silent: dict[str, int] = {}  # minutes in a row an input gave nothing (-1 once said)
        self._silent_said: set[str] = set()  # inputs whose silence was said: once a run each
        self.off_air: Callable[[], frozenset] = frozenset  # sounds left out of the mix in this bloom (bloom_out)
        self._clipped: dict[str, float] = {}  # when a sound going over 0 dB was last said
        self._hot: dict[str, int] = {}  # an input's hot minutes (up one each hot minute, down one each other)
        self._hot_said: dict[str, float] = {}
        self.quietest: dict[str, float] = {}  # each sound's quietest moment (rms dB) this minute: its noise floor
        self._noisy: dict[str, int] = {}
        self._noisy_said: dict[str, float] = {}

    @staticmethod
    def name(sid: str) -> str:
        """A sound's name in the log: an id that carries a file's path (a stinger's clip) keeps only the file."""
        kind, colon, rest = sid.partition(":")
        if colon and ("/" in rest or "\\" in rest):
            return f"{kind}:{rest.replace(chr(92), '/').rsplit('/', 1)[-1]}"
        return sid

    def feed(self, meters: dict[str, tuple[float, float]], now: float | None = None) -> str | None:
        """The line logged (None when it isn't time yet)."""
        for sid, (peak, rms) in meters.items():
            if sid != "duck" and peak > self.loudest.get(sid, FLOOR_DB - 1):
                self.loudest[sid] = peak
            if sid != "duck" and rms < self.quietest.get(sid, 1.0):
                self.quietest[sid] = rms
        now = time.monotonic() if now is None else now
        if now - self.since < self.EVERY_S:
            return None
        heard = {sid: db for sid, db in self.loudest.items() if db > FLOOR_DB}
        silent = len(self.loudest) - len(heard)
        self._say_clipping(heard, now)
        self._say_silent_inputs(heard)
        self._say_hot_inputs(heard, now)
        self._say_noisy_inputs(now)
        self.loudest, self.quietest, self.since = {}, {}, now
        if not heard:  # all silent: nothing to say ("10 silent" every minute, 2,408 lines; Dew 2026-12-12)
            return None
        # Only the sounds heard are named (~70 silent ones a minute filled the log, PC 2026-11-21), and a stinger
        # by its file's name, never its folder (privacy).
        parts = [f"{self.name(sid)} {db:.0f} dB" for sid, db in sorted(heard.items())]
        if silent:
            parts.append(f"{silent} silent")
        line = "sound levels, loudest in the last minute: " + ", ".join(parts)
        log.info(line)
        return line


    def _say_clipping(self, heard: dict[str, float], now: float) -> None:
        """A sound that went over 0 dB distorts on the stream, and nothing told the streamer: a capture card's
        sound peaked at +5 to +11 dB for a whole stream (Mikedog151, 2026-11-27)."""
        for sid, db in sorted(heard.items()):
            if db > 0.5 and now - self._clipped.get(sid, float("-inf")) >= self.CLIP_AGAIN_S:
                self._clipped[sid] = now
                log.warning("sound %s peaked at +%.0f dB. Above 0 dB it distorts: lower it by about %.0f dB",
                            self.name(sid), db, db + 3)

    def _say_hot_inputs(self, heard: dict[str, float], now: float) -> None:
        """A microphone or capture card peaking just under 0 dB minute after minute: one louder word distorts, and
        the mix (master follows it) has no room. Said with how far to lower it (Zoosie, build 15: the mic peaked at
        -2 dB most of a stream and the master with it)."""
        try:
            inputs = dict(self.inputs()) if self.inputs is not None else {}
        except Exception:  # noqa: BLE001 - a log line is never worth a mixer step
            return
        self._hot = {sid: n for sid, n in self._hot.items() if sid in inputs}
        for sid, device in inputs.items():
            db = heard.get(sid, FLOOR_DB)
            hot = self.HOT_DB < db <= 0.5  # over 0 dB is said as clipping instead
            self._hot[sid] = self._hot.get(sid, 0) + 1 if hot else max(0, self._hot.get(sid, 0) - 1)
            if not hot or self._hot[sid] < self.HOT_MINUTES or \
                    now - self._hot_said.get(sid, float("-inf")) < self.HOT_AGAIN_S:
                continue
            self._hot_said[sid] = now
            lower = max(3, round(db + 9))  # peaks near -9 dB leave room for a shout
            name = device or "the microphone"
            log.warning("sound %s (%s) peaks at %.0f dB minute after minute: almost no room before it distorts. "
                        "Lower it by about %d dB", sid, name, db, lower)
            notes.say(f"{name} is very loud",
                      f"It peaks at {db:.0f} dB, close to distorting. Lower it by about {lower} dB in Sound, or "
                      "clean it up (adds a Limiter, and a Noise Gate and Noise Suppression if it has none).", mic=sid)

    def _say_noisy_inputs(self, now: float) -> None:
        """A microphone that never gets quiet, even between words: the room (a door, cars outside, a fan) is on the
        stream. Said with one-click Clean up (Zoosie, build 15). A sound with a gate or suppression that works
        reads quiet between words, so it isn't said."""
        try:
            inputs = dict(self.inputs()) if self.inputs is not None else {}
        except Exception:  # noqa: BLE001
            return
        self._noisy = {sid: n for sid, n in self._noisy.items() if sid in inputs}
        for sid, device in inputs.items():
            floor = self.quietest.get(sid, FLOOR_DB)
            noisy = floor > self.NOISY_DB
            self._noisy[sid] = self._noisy.get(sid, 0) + 1 if noisy else max(0, self._noisy.get(sid, 0) - 1)
            if not noisy or self._noisy[sid] < self.HOT_MINUTES or \
                    now - self._noisy_said.get(sid, float("-inf")) < self.HOT_AGAIN_S:
                continue
            self._noisy_said[sid] = now
            name = device or "the microphone"
            log.warning("sound %s (%s) never gets quieter than %.0f dB, even between words: the room is on the "
                        "stream", sid, name, floor)
            notes.say(f"{name} picks up the room",
                      "Background noise comes through even when you're quiet. Clean up adds a Noise Gate, Noise "
                      "Suppression and a Limiter.", mic=sid)

    def _say_silent_inputs(self, heard: dict[str, float]) -> None:
        """An open microphone or capture card that gives only silence: said once, with what usually causes it. A
        card's sound strip was paired and open with a flat meter, and the log could not tell a console sending no
        sound from Windows keeping the device from desktop apps (Mikedog151, 2026-11-27)."""
        try:
            inputs = dict(self.inputs()) if self.inputs is not None else {}
        except Exception:  # noqa: BLE001 - a log line is never worth a mixer step
            return
        self._silent = {sid: n for sid, n in self._silent.items() if sid in inputs}
        off = self.off_air()
        for sid, device in inputs.items():
            # Off air in this bloom (Sound per bloom), it's left out of the mix and reads silent: not the device's
            # silence (Maple, build 14 Mac: "only silence from the mic" 3 min into a bloom without it).
            if sid in heard or sid not in self.loudest or sid in off:
                self._silent.pop(sid, None)
                continue
            minutes = self._silent.get(sid, 0)
            if minutes < 0:
                continue
            self._silent[sid] = minutes + 1
            if minutes + 1 >= self.SILENT_MINUTES:
                self._silent[sid] = -1
                if sid in self._silent_said:
                    continue  # once a run: a console that's off is silent after every bloom switch (Dew: 13 a day)
                self._silent_said.add(sid)
                blocked = microphone_blocked()
                # its usual silence is INFO: NVIDIA Broadcast with no voice, a capture card while the console is off
                normal = not blocked and ("nvidia broadcast" in (device or "").lower() or _card_sound(device))
                log.log(logging.INFO if normal else logging.WARNING,
                        "sound %s: only silence from %s for %d min, though the device is open. %s", sid,
                            device or "the default recording device", minutes + 1,
                            "Windows' microphone privacy is keeping it from desktop apps: turn on Settings › Privacy "
                            "> Microphone > \"Let desktop apps access your microphone\"" if blocked else
                            "NVIDIA Broadcast sends silence while it hears no voice (that's normal)" if
                            "nvidia broadcast" in (device or "").lower() else
                            "Is the console sending sound over HDMI (stereo, PCM)?" if _card_sound(device) else
                            f"Is it muted on the device or in {SYSTEM_NAME}?")


def _card_sound(device: str | None) -> bool:
    """A capture card's sound ("Digital Audio Interface (fifine Audio Capture)"): the hint names the console, not
    a muted microphone (Mike's log 2026-12-16 gave both hints for both of his devices)."""
    from sprigcast.sources.camera import is_capture_card

    return bool(device) and is_capture_card(device)


def microphone_blocked() -> bool:
    """Windows' privacy settings keep microphones (capture cards' sound too) from desktop apps: the device then
    opens and gives pure silence. False when it can't be told."""
    if sys.platform != "win32":
        return False
    try:
        import winreg

        base = r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\microphone"
        for root, path in ((winreg.HKEY_LOCAL_MACHINE, base), (winreg.HKEY_CURRENT_USER, base),
                           (winreg.HKEY_CURRENT_USER, base + r"\NonPackaged")):
            try:
                with winreg.OpenKey(root, path) as key:
                    if str(winreg.QueryValueEx(key, "Value")[0]).lower() == "deny":
                        return True
            except OSError:
                continue
    except Exception:  # noqa: BLE001
        return False
    return False


_CURRENT: Callable[[], NativeMixer | None] = lambda: None


def current() -> NativeMixer | None:
    """The engine's mixer running now, if sound is mixed by the engine."""
    return _CURRENT()


def make_mixer(report: Callable[[dict[str, tuple[float, float]]], None]):
    """The mixer render/engine.py uses: the engine's. Without the engine's library there is no sound (NoMixer)."""
    from sprigcast.audio.mixer import NoMixer

    if wanted():
        try:
            mixer = NativeMixer(report)
            log.info("sound: mixed by the engine (its own thread)")
            return mixer
        except Exception as exc:  # noqa: BLE001 (the picture goes on)
            log.error("sound: the engine's mixer didn't start (%s): no sound", exc)
            return NoMixer(report)
    log.error("sound: the engine's library isn't there: no sound")
    return NoMixer(report)


def _number(settings: dict, key: str) -> float:
    return float(settings[key])


def engine_filters(chain, engine_ids: dict) -> tuple | None:
    """A chain's filters as the engine runs them (sprigcore.SoundMixer.set_filters), or None if any of them is one
    only Python has. Settings are read each time: AudioChain.update() swaps them in place."""
    from sprigcast.core import filters as f

    processors = getattr(chain, "processors", None)
    if processors is None:
        return None
    out = []
    for proc in processors:
        s, kind = proc.settings, type(proc)
        if kind is f.GainFilter:
            out.append((sprigcore.FILTER_GAIN, 0, (_number(s, "db"),)))
        elif kind is f.NoiseGate:
            gate = [_number(s, k) for k in ("close_db", "open_db", "attack_ms", "hold_ms", "release_ms")]
            gate[0] = min(gate[0], gate[1])  # Close never above Open (core/filters.py NoiseGate)
            out.append((sprigcore.FILTER_NOISE_GATE, 0, tuple(gate)))
        elif kind is f.Limiter:  # before Compressor: a Limiter is one
            out.append((sprigcore.FILTER_LIMITER, 0, (_number(s, "threshold_db"), _number(s, "release_ms"))))
        elif kind is f.Compressor:
            out.append((sprigcore.FILTER_COMPRESSOR, 0, tuple(_number(s, k) for k in (
                "ratio", "threshold_db", "attack_ms", "release_ms", "output_db"))))
        elif kind is f.InvertPolarity:
            out.append((sprigcore.FILTER_INVERT, 0, ()))
        elif kind is f.Ducking:
            follow = engine_ids.get(str(s["sound_id"]), 0) if s["sound_id"] else 0
            out.append((sprigcore.FILTER_DUCKING, follow, tuple(_number(s, k) for k in (
                "amount_db", "threshold_db", "attack_ms", "hold_ms", "release_ms"))))
        elif isinstance(proc, f.VoiceFilter) and sprigcore.sound_filters_ready() and _has_voice_filter():
            # A voice (core/voices.py): pitch and formant, its blocks, the original mixed back in, one step.
            shifts, text = proc.engine_step()
            out.append((sprigcore.FILTER_VOICE, 0, shifts, text))
        elif isinstance(proc, f.FFmpegAudioFilter) and sprigcore.sound_filters_ready():
            # FFmpeg's filters (equalizer, RNNoise, low cut, ...) in the engine too: a mic with one of these was
            # pulled through Python a block at a time, and ran dry on a busy PC (2026-11-21).
            out.append((sprigcore.FILTER_GRAPH, 0, proc.engine_text()))
        else:
            return None
    return tuple(out)


def _has_voice_filter() -> bool:
    """The engine has the voice step (FILTER_VOICE); an older one runs a voice's blocks as a plain graph."""
    has = getattr(sprigcore, "has_voice_filter", None)
    try:
        return bool(has()) if callable(has) else False
    except Exception:  # an engine that can't say: the plain graph
        return False


def _plugin_sound(source) -> bool:
    """A sound a plugin makes in Python, which no player, device or phone of the engine's could take over."""
    return _plugin_effects(source) and not any(hasattr(source, name) for name in ("native_sound", "native_capture", "read_ahead"))


def _python_only(source) -> list[str]:
    """The kinds of a sound's filters that only Python runs (for the log)."""
    from sprigcast.core import filters as f

    native = (f.GainFilter, f.NoiseGate, f.Compressor, f.Limiter, f.InvertPolarity, f.Ducking)
    chain = getattr(source, "audio_chain", None)
    graphs = sprigcore.sound_filters_ready()
    names = [type(p).__name__ for p in getattr(chain, "processors", ())
             if type(p) not in native and not (graphs and isinstance(p, f.FFmpegAudioFilter))]
    return names or ["unknown"]


def ahead_of(source) -> int:
    """Frames a sound asks the engine to keep queued ahead of what plays (0: the usual small cushion). A sound that
    is late on purpose anyway (a phone's, shown a quarter second late with its pictures) keeps that lateness there
    and hands its blocks on with read_ahead(n) (None while it hasn't n frames), so a held-up Python isn't a gap."""
    if not callable(getattr(source, "read_ahead", None)):
        return 0
    try:
        return max(0, int(getattr(source, "sound_ahead", 0) or 0)) // BLOCK * BLOCK
    except (TypeError, ValueError):
        return 0


def _python_chain(source, sound) -> object | None:
    """The filters Python runs on this sound: none when the engine runs them."""
    return None if sound.filters is not None else getattr(source, "audio_chain", None)


def _capture_name(key: tuple) -> str:
    """How the log names what the engine captures for a (device, loopback) key."""
    if key[1] == 2:  # sprigcore.OTHERS
        return "everything but SprigCast's own sound"
    if key[1] == 3:  # sprigcore.APPS
        return "the apps' sound"
    return key[0] or "the default device"


def _page_of(source):
    """What can feed this sound into the engine itself (app/page_sound.py): a web page's, unless the Filters window
    listens to it."""
    get = getattr(source, "page_sound", None)
    if get is None or (peek.WATCHERS and peek.WATCHERS.get(getattr(source, "id", None))):
        return None
    try:
        return get()
    except Exception:  # noqa: BLE001 (read here instead)
        log.debug("a page's sound", exc_info=True)
        return None


class _Sound:
    """One sound as the engine knows it."""

    __slots__ = ("apps_sent", "asleep", "capture", "capture_key", "capture_since", "capture_said", "cushion", "direct", "direct_gain",
                 "filters", "id", "media", "obj", "page", "paged", "plain", "quiet", "refused", "seen", "seen_chain", "settings", "was_gone")

    def __init__(self, obj, native_id: int):
        self.obj = obj
        self.id = native_id
        self.settings: tuple | None = None
        self.seen: dict | None = None  # its source's settings at the last full look (_as_it_was)
        self.seen_chain = None
        self.plain = False  # a plugin's own sound: nothing but its settings says how it's mixed (_plugin_sound)
        self.quiet = False  # it's silent, and the engine queues the silence by itself (_go_quiet)
        self.media = None  # the engine player it reads straight from, if any
        self.paged = False  # a web page's: besides its settings, only what feeds it says how it's mixed (_page_of)
        self.page = None  # the web page's sound that feeds the engine itself, if any (_page)
        self.asleep: bool | None = None  # what the player was last told
        self.capture = None  # the engine's capture of its device, if any (sprigcore.SoundCapture)
        self.capture_key: tuple | None = None  # (device, loopback) it captures
        self.apps_sent: tuple | None = None  # App Sound: the process ids the engine capture was last given
        self.capture_since = 0.0
        self.refused: tuple | None = None  # a (device, loopback) the engine couldn't find: Python captures it
        self.capture_said = ""  # why Python or the engine captures it, as last logged
        self.filters: tuple | None = None  # the built-in filters the engine runs on it (None: Python runs its chain)
        self.cushion = 0  # frames the engine keeps queued ahead of it at least (PY_CUSHION for Python's sounds)
        self.direct = None  # low delay: its own playback, fed straight by its capture (sprigcore.SoundPlayback)
        self.direct_gain = 1.0
        self.was_gone = False  # its device went away since the last gap was said (a gap after that isn't a pause)


def _kept(settings: dict) -> dict:
    """A copy that a change to a list or dict inside the settings doesn't change with it."""
    return {k: copy.deepcopy(v) if isinstance(v, (list, dict, set)) else v for k, v in settings.items()}


def _asleep_silent(source) -> bool:
    """Put to sleep by the engine (not on screen) and so making no sound: not read again until it wakes. A web page
    kept running can still play while hidden, so pages are always read."""
    return bool(getattr(source, "asleep", False)) and getattr(source, "kind", "") != "browser"


class NativeMixer:
    """Every sound, mixed by the engine: the sounds go in, each output gets the tracks it asked for (add_tap)."""

    native = True
    _push_silence = False  # SPRIGCAST_PUSH_SILENCE, or an engine that can't keep silence itself (_push)
    _read_pages = False  # SPRIGCAST_PAGE_SOUND_READ (_page)

    def __init__(self, report: Callable[[dict[str, tuple[float, float]]], None], clocked: bool = True):
        self.report = report
        self.ducking = Ducking()
        self._look_always = os.environ.get("SPRIGCAST_SOUND_LOOK_ALWAYS") == "1"
        self._push_silence = os.environ.get("SPRIGCAST_PUSH_SILENCE") == "1"  # as before 2026-12-30 (_push)
        self._read_pages = os.environ.get("SPRIGCAST_PAGE_SOUND_READ") == "1"
        self._looks = 0  # blocks looked at (LOOK_EVERY)
        self._mix_seen: tuple = ()  # what else a full look depends on, at the last block
        self.clean_out: frozenset[str] = frozenset()
        self.bloom_out: frozenset[str] = frozenset()
        self.followed: frozenset[str] = frozenset()
        self._engine = sprigcore.SoundMixer(clocked=clocked)
        self._clocked = clocked
        self._lock = threading.Lock()
        self._sources: list = []
        self._extras: list = []
        self._taps: list[tuple[Callable, tuple[str, ...]]] = []
        self._monitor_taps: list[Callable[[np.ndarray], None]] = []
        self._known: dict[int, _Sound] = {}  # id(source object) -> its sound in the engine
        self._native_taps: dict[tuple, int] = {}  # (callback, tracks) -> the engine's tap
        self._writer_taps: dict[tuple, object] = {}  # keys of _native_taps the engine feeds into this writer itself
        self._listen_taps: dict[str, tuple[int, int]] = {}  # a sound (or listen.MIX) a plugin hears -> (tap, what)
        self._peek_taps: dict[str, tuple[int, int]] = {}  # a sound the Filters window hears -> (tap, its engine id)
        self._ducking_sent: Ducking | None = None
        self._push_wanted: tuple[str, str, int] = ("", "off", 0)  # push to talk: (source id, mode, release ms)
        self._push_sent: tuple | None = None
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="sprigcast-audio", daemon=True)
        self._said: dict[str, tuple[str, float]] = {}
        self._meters: dict[str, tuple[float, float]] = {}
        self._level_log = LevelLog(inputs=self._open_inputs)
        self._level_log.off_air = lambda: self.bloom_out
        self._fed = -1  # the last block number pushed for
        self._sounds: list = []  # (source, _Sound) as last fed
        self._visuals: dict = {}  # SoundVisual -> the sound it hears (a source id or listen.MIX); swapped whole
        self.ticks = 0
        global _CURRENT
        _CURRENT = weakref.ref(self)

    # What the rest of SprigCast calls -----------------------------------------------------------------

    @property
    def duck_gain(self) -> float:
        try:
            return float(self._engine.levels(sprigcore.MIXER_MASTER)[2])
        except Exception:  # noqa: BLE001 (closed)
            return 1.0

    def set_sources(self, sources: list) -> None:
        with self._lock:
            self._sources = [s for s in sources if hasattr(s, "read_block")]

    def set_push(self, source_id: str, mode: str, release_ms: int) -> None:
        """Push to talk on one sound (mode "talk", "mute" or "off"): sent to the engine with the sound's id there on the next block."""
        self._push_wanted = (source_id or "", mode if mode in ("talk", "mute") else "off", int(release_ms))

    def push_key(self, down: bool) -> None:
        self._engine.push_key(bool(down))

    def add_extra(self, player) -> None:
        with self._lock:
            if player not in self._extras:
                self._extras = [*self._extras, player]

    def remove_extra(self, player) -> None:
        with self._lock:
            self._extras = [p for p in self._extras if p is not player]

    def visual(self, sound: str):
        """An audio visualizer drawn by the engine, hearing `sound` (a source id or listen.MIX). It starts hearing
        on the mixer's next block (the feeder points it at the sound, and again whenever that sound comes back)."""
        made = self._engine.visual(-1)
        with self._lock:
            self._visuals = {**self._visuals, made: str(sound)}
        return made

    def visual_hears(self, visual, sound: str) -> None:
        with self._lock:
            if visual in self._visuals:
                self._visuals = {**self._visuals, visual: str(sound)}

    def drop_visual(self, visual) -> None:
        with self._lock:
            self._visuals = {v: s for v, s in self._visuals.items() if v is not visual}
        visual.close()

    def same_mix(self, a: str, b: str) -> bool:
        with self._lock:
            sources = self._sources + self._extras
        return all((a in source_tracks(s)) == (b in source_tracks(s)) for s in sources)

    def add_tap(self, callback: Callable, tracks: tuple[str, ...] = ("stream",)) -> None:
        owner = getattr(callback, "__self__", None)
        if isinstance(owner, EngineMonitor) and len(tracks) == 1 and tracks[0] in sprigcore.MIXER_TRACKS \
                and owner.attach(sprigcore.MIXER_TRACKS.index(tracks[0])):
            return  # the engine plays it on the device
        with self._lock:
            self._taps = [*self._taps, (callback, tuple(tracks))]

    def remove_tap(self, callback: Callable) -> None:
        owner = getattr(callback, "__self__", None)
        if isinstance(owner, EngineMonitor):
            owner.detach()
            if self.__dict__.get("_monitor_owner") is owner:
                self._monitor_owner = None
        with self._lock:
            self._taps = [t for t in self._taps if t[0] != callback]

    def set_ducking(self, ducking: Ducking) -> None:
        self.ducking = ducking

    def add_monitor_tap(self, callback: Callable[[np.ndarray], None]) -> None:
        owner = getattr(callback, "__self__", None)
        if isinstance(owner, EngineMonitor) and owner.attach(sprigcore.MIXER_MONITOR):
            self._monitor_owner = owner  # low-delay sounds play on its device too
            return  # the engine plays it on the speakers
        with self._lock:
            self._monitor_taps = [*self._monitor_taps, callback]

    def remove_monitor_tap(self, callback: Callable[[np.ndarray], None]) -> None:
        owner = getattr(callback, "__self__", None)
        if isinstance(owner, EngineMonitor):
            owner.detach()
        with self._lock:
            self._monitor_taps = [t for t in self._monitor_taps if t != callback]

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        global _CURRENT
        if _CURRENT() is self:
            _CURRENT = lambda: None
        self._stop.set()
        if self._thread.ident is not None:  # never started when ticked by hand (checks)
            self._thread.join(timeout=2)
        self._let_go_of_players()
        for sound in list(self._known.values()):
            self._end_capture(sound, hand_back=True)
            if sound.page is not None:
                sound.page.feed(None)
                sound.page = None
        self._engine.close()

    # The feeder ------------------------------------------------------------------------------------------

    def _problem(self, what: str, exc: Exception) -> None:
        problem = f"{type(exc).__name__}: {exc}"
        now = time.monotonic()
        said = self._said.get(what)
        if said is None or said[0] != problem or now - said[1] >= SAY_AGAIN_S:
            self._said[what] = (problem, now)
            log.error("sound: %s failed: %s", what, problem, exc_info=exc)

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                now = self._engine.wait(self._fed, WAIT_MS)
            except Exception as exc:  # noqa: BLE001 (closed under it: the loop ends)
                self._problem("waiting for the mixer", exc)
                if self._stop.wait(0.1):
                    break
                continue
            if now <= self._fed:
                continue
            try:
                self.step(now - self._fed if self._fed >= 0 else 1)
            except Exception as exc:  # noqa: BLE001 - never end the sound thread: the next block tries again
                self._problem("feeding the mixer", exc)
            self._fed = now

    def step(self, blocks: int = 1) -> None:
        """After the engine mixed a block: hand the finished blocks to the outputs (and now and then the levels to
        the meters), then push the next one of each Python sound."""
        self._drain()
        self._feed(blocks)

    def _feed(self, blocks: int) -> None:
        with self._lock:
            sources = self._sources + self._extras
        heard = listen.LISTENERS
        self._sounds = sounds = self._reconcile(sources, heard)
        self._send_ducking()
        self._send_push(sounds)
        self._sync_taps()
        missed = blocks - CATCH_UP
        blocks = min(CATCH_UP, blocks)
        if missed > 0:
            self._pass_by(sounds, min(missed, MISSED_MOST))
        for n in range(blocks):
            for source, sound in sounds:
                if sound.capture is not None:
                    sound.quiet = False
                    continue  # the engine reads its device itself
                if sound.page is not None and sound.media is None:
                    if sound.page.fed:
                        sound.page.rest_if_idle()
                        continue
                    sound.page = None  # the engine refused a piece: read here until the next look
                if sound.media is None:
                    if sound.cushion > PY_CUSHION and ahead_of(source):
                        if n == 0:
                            self._push_ahead(source, sound, heard)
                    elif not (sound.quiet and _asleep_silent(source)):  # (its silence was said once, when it slept)
                        self._push(source, sound, heard)
                else:
                    sound.quiet = False
                    kept = getattr(source, "sound_kept", None)
                    if kept is not None:
                        kept()

    def _pass_by(self, sounds, blocks: int) -> None:
        """The feeder was held up: what each Python sound had for the first blocks it missed is read and let go."""
        for source, sound in sounds:
            if sound.capture is not None or sound.page is not None or sound.media is not None \
                    or (sound.cushion > PY_CUSHION and ahead_of(source)):
                continue  # the engine reads it itself, or it hands on all it has (_push_ahead)
            try:
                for _ in range(blocks):
                    source.read_block(BLOCK)
            except Exception as exc:  # noqa: BLE001 (the next block tries again)
                self._problem(f"source {getattr(source, 'id', '?')}", exc)

    def _drain(self) -> None:
        self._hand_out(listen.LISTENERS)
        self.ticks += 1
        if self.ticks % LEVELS_EVERY == 0:
            self._levels(self._sounds)
            self._watch_captures(self._sounds)
            if self.ticks % (LEVELS_EVERY * 8) == 0:
                # the engine's own lines (captures, playback, the mixer's problems) into the log as they happen
                try:
                    sprigcore.drain_log()
                except Exception as exc:  # noqa: BLE001
                    self._problem("the engine's log", exc)

    def tick(self, measure: bool = True) -> None:
        """Unclocked (checks): mix one block now from what the sounds make now, for the tests."""
        self._feed(1)
        self._engine.tick(1)
        self._fed += 1
        self._drain()

    def _cushion(self, source, sound: _Sound) -> None:
        """A sound Python pushes (a web page's, a Python-captured desktop or app sound) keeps PY_CUSHION queued ahead
        in the engine, so a held Python lock isn't a gap: a page's clip starting while blooms switch ran dry about 20
        times in 30 s (PC 2026-11-21). Not a voice (lips stay in sync) or a sound the engine reads itself."""
        wanted = PY_CUSHION if (self._clocked and sound.capture is None and sound.media is None
                                and not is_voice(source)) else 0  # unclocked (checks): pushed and mixed in step
        if wanted:
            page = getattr(source, "kind", "") == "browser"
            wanted = max(PAGE_FED_CUSHION if sound.page is not None else PAGE_CUSHION if page else wanted,
                         ahead_of(source))
        if wanted != sound.cushion:
            try:
                self._engine.cushion(sound.id, wanted)
                sound.cushion = wanted
            except Exception as exc:  # noqa: BLE001 (an older engine: it grows its own when it runs dry)
                sound.cushion = wanted
                self._problem("keeping a sound ahead", exc)

    def _reconcile(self, sources: list, heard: dict) -> list:
        """Every sound known to the engine with its settings now; gone ones let go of."""
        out = []
        alive = set()
        self._looks += 1
        mix = (self.clean_out, self.bloom_out, self.__dict__.get("_monitor_owner"))
        look = (self._look_always or not self._clocked or len(mix) != len(self._mix_seen)
                or any(a is not b for a, b in zip(mix, self._mix_seen)))
        self._mix_seen = mix
        for n, source in enumerate(sources):
            key = id(source)
            alive.add(key)
            sound = self._known.get(key)
            if not look and sound is not None and (self._looks + n) % LOOK_EVERY and self._as_it_was(source, sound):
                out.append((source, sound))
                continue
            settings = self._settings(source)
            if sound is not None and sound.direct is not None:
                settings["monitor"] = False  # heard with low delay on its own: not twice through the monitor mix
            if sound is None:
                sound = self._known[key] = _Sound(source, self._engine.add_source(**settings))
                self._ids_kept = None
                sound.settings = tuple(settings.items())
            elif sound.settings != tuple(settings.items()):
                self._engine.set_source(sound.id, **settings)
                sound.settings = tuple(settings.items())
            self._filters(source, sound, heard)
            self._link(source, sound, heard)
            self._capture(source, sound, heard)
            self._low_delay(source, sound)
            self._page(source, sound)
            self._cushion(source, sound)
            sound.plain = not self._look_always and _plugin_sound(source)
            sound.paged = hasattr(source, "page_sound")
            if sound.capture is not None or sound.plain or sound.paged:
                sound.seen, sound.seen_chain = _kept(source.settings), getattr(source, "audio_chain", None)
            out.append((source, sound))
        for key in [k for k in self._known if k not in alive]:
            sound = self._known.pop(key)
            self._ids_kept = None
            self._end_capture(sound, hand_back=False)  # it's leaving: Python would open its device just to close it
            if sound.page is not None:
                sound.page.feed(None)
            if sound.media is not None:
                self._engine.link_media(sound.id, None)
                sound.media = None  # its player closing later has nothing left to let go of
            self._engine.remove_source(sound.id)
            SOUND_LEVELS.pop(getattr(sound.obj, "id", None), None)
        return out

    @staticmethod
    def _as_it_was(source, sound: _Sound) -> bool:
        """The engine reads this sound's device, a plugin makes it or a web page does, and nothing its settings say has
        changed since the last full look. A page nothing feeds (asleep, or silent so far) counts too: 30 such pages
        were looked at in full on every block, two thirds of this thread's Python (the user's garden, 2027-01-02)."""
        return ((sound.capture is not None or sound.plain or (sound.paged and sound.page is _page_of(source)))
                and sound.settings is not None and sound.seen is not None
                and source.settings == sound.seen and getattr(source, "audio_chain", None) is sound.seen_chain)

    def _settings(self, source) -> dict:
        settings = getattr(source, "settings", {}) or {}
        try:
            gain = source_gain(source)
        except Exception as exc:  # noqa: BLE001 (a plugin's sound: quiet rather than the whole mix)
            self._problem(f"source {getattr(source, 'id', '?')} volume", exc)
            gain = 0.0
        tracks = list(source_tracks(source))
        if "recording" in tracks and getattr(source, "id", None) not in self.clean_out:
            tracks.append("clean")
        monitor = is_monitored(source) or is_monitor_only(source)
        quiet = getattr(source, "id", None) in self.bloom_out
        if hasattr(source, "heard_on"):
            source.heard_on = () if quiet or gain <= 0 else (*tracks, monitor)
        return {"gain": gain, "mono": is_mono(settings),
                "balance": float(settings.get("balance", 0.0) or 0.0),
                "delay_ms": int(settings.get("delay_ms", 0) or 0), "tracks": tuple(tracks),
                "monitor": monitor, "monitor_db": monitor_db(source),
                "voice": is_voice(source), "duck_keep": is_duck_kept(source),
                "bloom_out": quiet}

    def _filters(self, source, sound: _Sound, heard: dict) -> None:
        """Built-in filters the engine has (gain, noise gate, compressor, limiter, invert, ducking) run there; a chain
        with any other filter stays in Python. A sound a plugin listens to keeps its filters in the engine: the plugin
        hears it through an engine tap after them (_sync_listens). Pulling it into Python whenever Live captions
        listened flipped the mic between the engine and Python every 15-30 s (PC 2026-12-06, 91 times a day)."""
        chain = getattr(source, "audio_chain", None)
        wanted = None
        if chain is not None and not os.environ.get("SPRIGCAST_NO_NATIVE_FILTERS"):
            try:
                wanted = engine_filters(chain, self._engine_ids())
            except Exception as exc:  # noqa: BLE001 (Python runs them)
                self._problem(f"source {getattr(source, 'id', '?')} filter settings", exc)
        if wanted == sound.filters:
            return
        try:
            self._engine.set_filters(sound.id, list(wanted or ()))
        except Exception as exc:  # noqa: BLE001 (Python runs them)
            self._problem(f"source {getattr(source, 'id', '?')} filters", exc)
            wanted = None
            try:
                self._engine.set_filters(sound.id, [])
            except Exception:  # noqa: BLE001
                pass
        sound.filters = wanted

    def _engine_ids(self, pushed: bool = True) -> dict:
        """Source id -> its sound in the engine (a ducking filter follows it there). pushed=False: only the
        sounds the engine reads itself (its own capture or player), not those Python pushes. Kept until a sound comes
        or goes: made again for each filter chain at each look, it took a sixth of this thread's Python on a garden
        with 50 sounds, while the window waited for its turn."""
        kept = self.__dict__.get("_ids_kept") if pushed else None
        if kept is not None:
            return kept
        ids = {}
        for sound in self._known.values():
            if not pushed and sound.capture is None and sound.media is None:
                continue
            sid = getattr(sound.obj, "id", None)
            if sid is not None:
                ids[str(sid)] = sound.id
        if pushed:
            self._ids_kept = ids
        return ids

    def _link(self, source, sound: _Sound, heard: dict) -> None:
        """A sound the engine plays itself, with no filters and no plugin listening: straight from its player."""
        player = None
        get = getattr(source, "native_sound", None)
        if get is not None and _python_chain(source, sound) is None:
            try:
                player = get()
            except Exception as exc:  # noqa: BLE001 (pushed from Python instead)
                self._problem(f"source {getattr(source, 'id', '?')} player", exc)
        asleep = bool(getattr(source, "asleep", False))
        if player is sound.media and (player is None or sound.asleep == asleep):
            return
        new = player is not None and player is not sound.media
        sound.media, sound.asleep = player, asleep  # before linking: a close from now on finds it linked
        try:
            self._engine.link_media(sound.id, player, asleep)
        except sprigcore.NativeError:  # closed meanwhile: pushed from Python until it has another
            sound.media, new = None, False
            self._engine.link_media(sound.id, None)
        if new:
            player.before_close(lambda engine=self._engine, s=sound, p=player: _unlink(engine, s, p))

    def _page(self, source, sound: _Sound) -> None:
        """A web page's sound goes into the engine piece by piece as the page's program hands it over, not read here
        for each block: this thread came late whenever Python was held up. With filters only Python has, or while the
        Filters window listens to it, it's read here. SPRIGCAST_PAGE_SOUND_READ=1: always, as before."""
        page = _page_of(source) if self._clocked and not self._read_pages and sound.media is None else None
        if page is not None and _python_chain(source, sound) is not None:
            page = None
        if page is sound.page and (page is None or page.fed):
            return
        if sound.page is not None and sound.page is not page:
            sound.page.feed(None)
        sound.page = page
        if page is not None:
            engine, native_id = self._engine, sound.id
            self._cushion(source, sound)
            page.feed((lambda samples: engine.push(native_id, samples), lambda: engine.quiet(native_id)))
            sound.quiet = False

    def _capture(self, source, sound: _Sound, heard: dict) -> None:
        """A microphone or desktop sound with no Python-only filters: the engine reads its device (a plugin listening
        hears it through a tap). Which one reads it, and why, is logged each time that changes."""
        get = getattr(source, "native_capture", None)
        if get is None:
            return
        sid = getattr(source, "id", "?")
        key, why = None, ""
        if os.environ.get("SPRIGCAST_NO_NATIVE_CAPTURE"):
            why = "SPRIGCAST_NO_NATIVE_CAPTURE is set"
        elif _python_chain(source, sound) is not None:
            why = "it has filters only Python has (" + ", ".join(_python_only(source)) + ")"
        elif getattr(source, "leaves_out_sprigcast", False) and sys.platform not in ("win32", "darwin"):
            why = "it leaves out SprigCast's own sound"
        elif not getattr(source, "engine_reads_here", True):
            why = "the engine doesn't read this kind of sound here"
        else:
            try:
                key = tuple(get())
            except Exception as exc:  # noqa: BLE001 (Python captures it)
                self._problem(f"source {sid} device", exc)
                why = f"its device couldn't be read ({exc})"
        if key is not None and key == sound.refused:
            key, why = None, "the engine couldn't capture its device"
        self._say_capture(sid, sound, f"the engine captures {_capture_name(key)}" if key is not None
                          else f"Python captures it: {why}")
        if key is None and sound.capture is None and getattr(source, "_engine_has_it", False):
            source.engine_captures(False)  # it left while the engine had it, and is back for Python to read
        if key == sound.capture_key:
            self._send_apps(source, sound)
            return
        self._end_capture(sound, hand_back=key is None)
        if key is None:
            return
        try:
            sound.capture = self._engine.capture(sound.id, key[0], key[1])
        except Exception as exc:  # noqa: BLE001 (Python captures it)
            self._problem(f"source {sid} capture", exc)
            sound.refused = key
            source.engine_captures(False)
            self._say_capture(sid, sound, f"Python captures it: the engine couldn't open it ({exc})")
            return
        sound.capture_key, sound.capture_since = key, time.monotonic()
        source.engine_captures(True)
        self._send_apps(source, sound)

    def _low_delay(self, source, sound: _Sound) -> None:
        """Low-delay monitoring (creator list M3, settings "monitor_low_delay"): an instrument or mic the engine
        captures is heard straight from its capture on the monitor device, at its volume and headphone level, not
        through the mix (21 ms blocks, up to 120 ms queued and a 50 ms card buffer); at most 20 ms waits. Its sound
        in the monitor mix is left out meanwhile, so it isn't heard twice. What it hears comes before the engine's
        filters (an instrument's sound as played). SPRIGCAST_NO_LOW_DELAY_MONITOR=1 turns it off."""
        settings = getattr(source, "settings", {}) or {}
        owner = self.__dict__.get("_monitor_owner")
        wanted = (bool(settings.get("monitor_low_delay")) and sound.capture is not None and owner is not None
                  and (is_monitored(source) or is_monitor_only(source))
                  and not os.environ.get("SPRIGCAST_NO_LOW_DELAY_MONITOR"))
        sid = getattr(source, "id", "?")
        if not wanted:
            if sound.direct is not None:
                self._end_direct(sound)
                log.info("sound %s: heard through the monitor mix again", sid)
            return
        try:
            gain = float(source_gain(source)) * float(10 ** (monitor_db(source) / 20))
        except Exception:  # noqa: BLE001
            gain = 1.0
        try:
            if sound.direct is None:
                sound.direct = sprigcore.open_direct_playback(owner._engine_device())
                sound.capture.direct(sound.direct, gain)
                sound.direct_gain = gain
                log.info("sound %s: heard with low delay, straight from its capture (not through the mix)", sid)
                self._engine.set_source(sound.id, **{**dict(sound.settings or ()), "monitor": False})
                sound.settings = tuple({**dict(sound.settings or ()), "monitor": False}.items())
            elif abs(gain - sound.direct_gain) > 1e-4:
                sound.capture.direct(sound.direct, gain)
                sound.direct_gain = gain
        except Exception as exc:  # noqa: BLE001 (heard through the mix instead)
            self._problem(f"source {sid} low-delay monitoring", exc)
            self._end_direct(sound)

    def _end_direct(self, sound: _Sound) -> None:
        direct, sound.direct = sound.direct, None
        if direct is not None:
            try:
                direct.close()  # lets go of its capture first
            except Exception as exc:  # noqa: BLE001
                self._problem("closing a low-delay playback", exc)
            sound.settings = None  # the monitor flag is sent again next block

    def _send_apps(self, source, sound: _Sound) -> None:
        """App Sound read by the engine: the apps it reads follow the source's scan (sources/app_audio.py)."""
        apps = getattr(source, "engine_apps", None)
        if apps is None or sound.capture is None or apps == sound.apps_sent:
            return
        try:
            sound.capture.set_apps(apps)
            sound.apps_sent = apps
        except Exception as exc:  # noqa: BLE001 (tried again next block)
            self._problem(f"source {getattr(source, 'id', '?')} apps", exc)

    def _open_inputs(self) -> dict[str, str]:
        """Sound id -> device name, for the microphones and capture cards the engine has open (not what plays on
        the PC: silence there is ordinary)."""
        from sprigcast.audio.mixer import source_gain

        out = {}
        for source, sound in list(self._sounds):
            key = sound.capture_key
            if sound.capture is not None and key is not None and not key[1]:
                try:
                    if source_gain(source) <= 0:
                        continue  # muted (or at no volume): its meter reads silence however loud it is (PC 0.6 b5)
                except Exception:  # noqa: BLE001
                    pass
                out[str(getattr(source, "id", ""))] = str(key[0] or "")
        return out

    @staticmethod
    def _say_capture(sid, sound: _Sound, said: str) -> None:
        if said != sound.capture_said:
            sound.capture_said = said
            log.info("sound %s: %s", sid, said)

    def _end_capture(self, sound: _Sound, hand_back: bool) -> None:
        self._end_direct(sound)
        if sound.capture is None:
            return
        capture, sound.capture, sound.capture_key, sound.apps_sent = sound.capture, None, None, None
        try:
            capture.close()
        except Exception as exc:  # noqa: BLE001 (closed with the mixer)
            self._problem("closing a capture", exc)
        if hand_back:
            give = getattr(sound.obj, "engine_captures", None)
            if give is not None:
                give(False)

    def _watch_captures(self, sounds) -> None:
        """Now and then: each engine capture's state on its source; one that never found its device goes back to
        Python's capture (its device list may know a name the engine doesn't)."""
        now = time.monotonic()
        for source, sound in sounds:
            capture = sound.capture
            if capture is None:
                continue
            try:
                st = capture.stats()
            except Exception as exc:  # noqa: BLE001
                self._problem("a capture's state", exc)
                continue
            if st["state"] in ("lost", "not found"):
                sound.was_gone = True  # its device went away: the gap that follows isn't the sound system pausing
            if st["state"] == "capturing":
                name = getattr(source, "name", None) or getattr(source, "id", "?")
                self.__dict__.setdefault("_capture_now", {})[name] = (now, st["frames"], st["gaps"], st["rate"],
                                                                     st["channels"])
                played = self.__dict__.setdefault("_capture_played", set())  # hears what plays, not a device
                (played.discard if judged_by_speed(sound.capture_key) else played.add)(name)
                if self._watch_speed(source, sound, now, st):
                    continue
                if getattr(source, "engine_apps", None) is not None:
                    continue  # App Sound names the apps it hears itself
                source.status = f"capturing {st['device']}"
                if st["channels"] > 2:
                    source.status += f" ({st['channels']} channels mixed to stereo)"
            elif st["state"] in ("not found", "failed") and not st["frames"] and now - sound.capture_since > \
                    CAPTURE_GIVE_UP_S:
                log.info("sound %s: the engine can't capture it (%s); Python captures it",
                         getattr(source, "id", "?"), st["error"])
                sound.refused = sound.capture_key
                self._end_capture(sound, hand_back=True)
                sound.capture_said = "Python captures it: the engine couldn't capture its device"
            elif st["error"]:
                source.status = st["error"]

    def _watch_speed(self, source, sound: _Sound, now: float, st: dict) -> bool:
        """A device delivering too few samples a second (SlowDevice): logged when it starts, opened again; True when
        it was closed here to be opened again on the next pass."""
        if not judged_by_speed(sound.capture_key):
            return False
        watches = self.__dict__.setdefault("_slow_devices", {})
        watch = watches.get(sound.id)
        if watch is None:
            watch = watches[sound.id] = SlowDevice()
        rate = int(st.get("rate") or 0)
        said = watch.feed(now, int(st.get("frames") or 0), rate)
        if said is None:
            return False
        sid, device = getattr(source, "id", "?"), st.get("device") or "its device"
        delivered = f"{watch.share * rate:,.0f} of {rate:,} samples a second"
        if said == "started":
            log.warning("sound %s: %s delivers only %s for %.0f s (choppy sound)", sid, device, delivered, SLOW_FOR_S)
        elif said == "recovered":
            log.info("sound %s: %s delivers its full rate again", sid, device)
        elif said == "paused":
            from sprigcast.core import awake

            # A warning while live or recording: those seconds of silence went out (Maple's Mac, build 9: 10 of
            # 655 during a test stream, said only as INFO)
            gone, sound.was_gone = sound.was_gone, False
            # Mikedog151's mic, build 19: unplugged for 169.5 s was put down to "its sound system paused"
            seconds, why = watch.paused_s, "its device was gone, then came back"
            if not gone:
                seconds, why = pause_why(getattr(sound.capture, "pause", None), seconds)
            if why is None:
                return False  # only this look was late: the engine had its sound all the while
            (log.warning if awake.held() else log.info)(
                "sound %s: %s gave nothing for %.1f s, then went on (%s)", sid, device, seconds, why)
        elif said == "steady":
            log.info("sound %s: %s delivers a steady %s, opened again or not; left as it is (the engine evens a "
                     "steady rate out)", sid, device, delivered)
        elif said == "gave up":
            log.warning("sound %s: %s still delivers only %s after opening it again %d times; left as it is",
                        sid, device, delivered, SLOW_REOPENS)
        elif said == "no better":
            log.warning("sound %s: %s still delivers only %s after opening it again %d time%s, no better than "
                        "before; left as it is", sid, device, delivered, watch.reopens, "" if watch.reopens == 1 else "s")
        elif said == "reopen":
            log.warning("sound %s: %s delivers only %s: opening it again (try %d of %d)", sid, device, delivered,
                        watch.reopens, SLOW_REOPENS)
            self._end_capture(sound, hand_back=False)  # the next pass opens it again (_capture)
            return True
        return False

    def _push_ahead(self, source, sound: _Sound, heard: dict) -> None:
        """A sound kept well ahead in the engine (a phone's: ahead_of) hands on every whole block it has and
        nothing when it has none: the engine plays from what is queued while Python or the phone is late, and what
        was late fills the queue again when it comes."""
        for _ in range(AHEAD_MOST):
            try:
                block = source.read_ahead(BLOCK)
            except Exception as exc:  # noqa: BLE001
                self._problem(f"source {getattr(source, 'id', '?')}", exc)
                return
            if block is None:
                return
            self._push(source, sound, heard, block)

    def _push(self, source, sound: _Sound, heard: dict, block=None) -> None:
        try:
            if block is None:
                block = source.read_block(BLOCK)
            if getattr(block, "shape", None) != (BLOCK, 2):
                block = np.asarray(block, dtype=np.float32).reshape(BLOCK, 2)
        except Exception as exc:  # noqa: BLE001 (silent this block)
            self._problem(f"source {getattr(source, 'id', '?')}", exc)
            block = np.zeros((BLOCK, 2), np.float32)
        chain = _python_chain(source, sound)
        sid = getattr(source, "id", None)
        watchers = peek.WATCHERS.get(sid) if peek.WATCHERS else None
        if watchers:  # the Filters window hears it before its filters (Python pushes it, so no engine tap)
            peek.hand(watchers, block)
        if chain is not None:
            try:
                block = chain.process(block)
            except Exception:
                log.exception("audio filters on %s failed; turning them off", getattr(source, "id", "?"))
                source.audio_chain = None
        elif not self._push_silence:
            # Silence, over and over, from a plugin with nothing to play or a page that says nothing: said once, and
            # the engine queues it. Each push takes Python's lock again, which a slow PC waits for (Mike, 12-29).
            if not block.any() and (sound.quiet or self._go_quiet(sound)):
                return
        sound.quiet = False
        self._engine.push(sound.id, block)  # (a plugin listening hears it from the engine's tap: _sync_listens)

    def _go_quiet(self, sound: _Sound) -> bool:
        try:
            sound.quiet = self._engine.quiet(sound.id)
        except Exception as exc:  # noqa: BLE001 (pushed as before)
            self._problem("a silent sound", exc)
        if not sound.quiet:
            self._push_silence = True
        return sound.quiet

    def _send_push(self, sounds) -> None:
        source_id, mode, release_ms = self._push_wanted
        native = next((sound.id for source, sound in sounds if getattr(source, "id", None) == source_id), 0)
        modes = {"talk": sprigcore.PUSH_TALK, "mute": sprigcore.PUSH_MUTE}
        wanted = (native, modes.get(mode, sprigcore.PUSH_OFF) if native else sprigcore.PUSH_OFF, release_ms)
        if wanted != self._push_sent:
            self._engine.set_push(*wanted)
            self._push_sent = wanted

    def _send_ducking(self) -> None:
        d = self.ducking
        if d != self._ducking_sent:
            self._engine.set_ducking(d.enabled, d.amount_db, d.threshold_db, d.attack_ms, d.release_ms, d.hold_ms)
            self._ducking_sent = d

    def _sync_taps(self) -> None:
        """The engine's taps for the outputs there are now (before the block they should get is mixed)."""
        with self._lock:
            taps, monitor_taps = self._taps, self._monitor_taps
        wanted = {(cb, tracks): [sprigcore.MIXER_TRACKS.index(t) for t in tracks] for cb, tracks in taps}
        wanted.update({(cb, ("monitor",)): [sprigcore.MIXER_MONITOR] for cb in monitor_taps})
        for key in [k for k in self._native_taps if k not in wanted]:
            self._engine.remove_tap(self._native_taps.pop(key)[0])
            self._writer_taps.pop(key, None)
        for key, what in wanted.items():
            if key not in self._native_taps:
                self._native_taps[key] = (self._engine.add_tap(what), len(what))
        visuals = self._visuals
        if visuals:
            ids = self._engine_ids()
            for visual, sound in visuals.items():
                what = 0 if sound == listen.MIX else (sprigcore.MIXER_SOURCE_TAP + ids[sound] if sound in ids else -1)
                try:
                    visual.listen(what)
                except Exception as exc:  # noqa: BLE001 - closed meanwhile, or the engine refused: it hears nothing
                    if not visual.closed:
                        self._problem("audio visualizer", exc)
        self._sync_peeks()
        self._sync_listens()

    def _sync_listens(self) -> None:
        """An engine tap for each sound a plugin listens to (after its filters and volume, as listen.py says), and for
        the stream mix. The sound stays where it is (the engine's capture, filters or player) while it's heard."""
        heard = listen.LISTENERS
        ids = self._engine_ids()
        wanted = {key: (0 if key == listen.MIX else sprigcore.MIXER_SOURCE_TAP + ids[key])
                  for key, fns in heard.items() if fns and (key == listen.MIX or key in ids)}
        for key, (tap, what) in list(self._listen_taps.items()):
            if wanted.get(key) != what:
                del self._listen_taps[key]
                try:
                    self._engine.remove_tap(tap)
                except Exception as exc:  # noqa: BLE001 (its sound is gone: so is the tap)
                    self._problem("a plugin's listening", exc)
        for key, what in wanted.items():
            if key not in self._listen_taps:
                self._listen_taps[key] = (self._engine.add_tap([what]), what)

    def _sync_peeks(self) -> None:
        """A tap of each sound the engine reads itself, before its filters (peek.py), while the window is open. A
        sound Python pushes is handed over in _push instead (one block earlier, the same sound)."""
        watched = peek.WATCHERS
        ids = self._engine_ids(pushed=False) if watched or self._peek_taps else {}
        for sid, (tap, native) in list(self._peek_taps.items()):
            if sid not in watched or ids.get(sid) != native:
                self._engine.remove_tap(tap)
                del self._peek_taps[sid]
        for sid in watched:
            if sid not in self._peek_taps and sid in ids:
                native = ids[sid]
                self._peek_taps[sid] = (self._engine.add_tap([sprigcore.MIXER_SOURCE_RAW_TAP + native]), native)

    def _hand_out(self, heard: dict) -> None:
        watched = peek.WATCHERS
        for sid, (tap, _native) in list(self._peek_taps.items()):
            while (got := self._engine.take(tap, 1)) is not None:
                fns = watched.get(sid)
                if fns:
                    peek.hand(fns, got[1][0])
        for key, (tap, count) in list(self._native_taps.items()):
            if key in self._writer_taps:
                self._to_writer(key, tap)  # (a new writer of the same output takes over)
                continue  # the engine hands its blocks to the output's writer itself
            while (got := self._engine.take(tap, count)) is not None:
                _index, data, _dropped = got
                callback, tracks = key
                try:
                    callback(data[0] if count == 1 else tuple(data[i] for i in range(count)))
                except Exception as exc:  # noqa: BLE001 - one output's problem: the others still get this block
                    self._problem("monitoring" if tracks == ("monitor",) else
                                  f"output {getattr(callback, '__qualname__', '?')}", exc)
            self._to_writer(key, tap)
        for key, (tap, _what) in list(self._listen_taps.items()):
            fns = heard.get(key) if heard else None
            while (got := self._engine.take(tap, 1)) is not None:
                if fns:
                    listen.hand(fns, got[1][0])

    def _to_writer(self, key: tuple, tap: int) -> None:
        """An output written by the engine's writer gets its sound from the engine from here on: the tap's blocks
        go straight into the writer on the mixer's thread, and none passes through Python (Recorder.sound_writer).
        What Python took until now is written first; the tap waits for that (Recorder._writer_audio)."""
        owner = getattr(key[0], "__self__", None)
        ask = getattr(owner, "sound_writer", None)
        if ask is None:
            return
        try:
            writer = ask()
            if writer is None or writer is self._writer_taps.get(key):
                return
            self._engine.tap_writer(tap, writer)
            self._writer_taps[key] = writer
            owner.sound_from_engine(self._engine, tap)
        except Exception as exc:  # noqa: BLE001 - it stays fed from here
            self._problem(f"handing sound to {getattr(key[0], '__qualname__', '?')}", exc)

    def _levels(self, sounds) -> None:
        meters = {}
        followed = self.followed
        short, loud, bursts = {}, {}, set()
        levels = self._engine.levels_of([sound.id for _source, sound in sounds] + [sprigcore.MIXER_MASTER])
        for (source, sound), (peak, rms, level, underruns) in zip(sounds, levels):
            name = getattr(source, "name", None) or getattr(source, "id", "?")
            short[name], loud[name] = underruns, peak
            if getattr(source, "label", "") == "Browser" or _plugin_effects(source):
                bursts.add(name)
            sid = getattr(source, "id", None)
            if sid is None:
                continue
            meters[sid] = (peak, rms)
            if sid in followed:
                SOUND_LEVELS[sid] = level
        peak, rms, duck, _ = levels[-1]
        meters["master"] = (peak, rms)
        duck_db = to_db(duck)
        meters["duck"] = (duck_db, duck_db)
        self._meters = meters
        notes.levels(meters)
        self._level_log.feed(meters)
        self._note_short(short, loud=loud, bursts=bursts)
        try:
            self.report(meters)
        except Exception as exc:  # noqa: BLE001
            self._problem("levels", exc)

    SHORT_EVERY_S = 30.0  # how often sounds that ran dry are summed up in the log
    SHORT_AT_LEAST = 3  # a sound ran dry at least this often in that time (one now and then is a pause)
    STOPPED_S = 0.5  # what plays on the computer, missing this much of that time with nothing lost: it had stopped
    SHORT_SILENT_DB = -60.0  # a sound never louder than this in that time: a gap in silence isn't heard

    def _note_short(self, totals: dict, now: float | None = None, loud: dict | None = None,
                    bursts: frozenset | set = frozenset()) -> str | None:
        """Sounds that ran dry (the mixer needed their next block and it hadn't come: a gap you hear) are logged
        every SHORT_EVERY_S with how often. Live on the PC (2026-11-21) viewers heard choppy voice and the log
        had nothing about sound."""
        now = time.monotonic() if now is None else now
        seen = self.__dict__.setdefault("_short_seen", {})
        window = self.__dict__.setdefault("_short_window", {})
        loudest = self.__dict__.setdefault("_short_loudest", {})
        for name, peak in (loud or {}).items():
            loudest[name] = max(loudest.get(name, -200.0), peak)
        for name, count in totals.items():
            before = seen.get(name, count)
            if count > before:
                window[name] = window.get(name, 0) + count - before
            seen[name] = count
        since = self.__dict__.setdefault("_short_since", now)
        if now - since < self.SHORT_EVERY_S:
            return None
        self._short_since = now
        # A capture card with no signal (the HD60 X with the console off, PC 2026-11-21) delivers nothing now and then:
        # silent all along, its gaps aren't heard, so they aren't said.
        worst = sorted(((n, c) for n, c in window.items() if c >= self.SHORT_AT_LEAST
                        and (loud is None or loudest.get(n, 0.0) > self.SHORT_SILENT_DB)), key=lambda nc: -nc[1])
        window.clear()
        loudest.clear()
        then, self._capture_then = self.__dict__.get("_capture_then", {}), dict(self.__dict__.get("_capture_now", {}))
        if not worst:
            return None
        # Windows sends desktop and App Sound only while something plays, so each stop reads as running dry: "gaps you
        # hear: desktop-audio 4 times" as a video ended (Dew, 0.7 build 13). Said apart too, as information.
        stopped = [(n, c) for n, c in worst if self._only_stopped(n, then)]
        worst = [(n, c) for n, c in worst if (n, c) not in stopped]
        if stopped:
            log.info("sound stopped and started in the last %.0f s: %s (%s sends nothing while nothing plays, and it "
                     "lost nothing)", self.SHORT_EVERY_S,
                     ", ".join(f"{name} {count} times" for name, count in stopped), SYSTEM_NAME)
        # A web page's sound comes in bursts (an alert, a stinger): it runs dry when each one ends, and when the
        # page is shown or hidden. Five pages "ran dry (gaps you hear)" at every Be Right Back switch and the
        # streamer heard nothing (2026-11-28), so those are said apart, as information, without that claim.
        # A plugin's sound effects (a game's splash or chime, Pond Cast on the 24/7 Mac, 0.7 build 4) are bursts too:
        # silent most of the time, they "ran dry" whenever the whole app was held up for a moment.
        pages = [(n, c) for n, c in worst if n in bursts]
        worst = [(n, c) for n, c in worst if n not in bursts]
        if pages:
            log.info("web page and plugin sound stopped and started in the last %.0f s: %s (normal when a sound "
                     "ends, or the page is shown or hidden; a gap only if it was heard mid-sound)", self.SHORT_EVERY_S,
                     ", ".join(f"{name} {count} times" for name, count in pages))
        if not worst:
            return None
        line = (f"sound ran dry (gaps you hear) in the last {self.SHORT_EVERY_S:.0f} s: "
                + ", ".join(f"{name} {count} times{self._capture_note(name, then)}" for name, count in worst))
        log.warning(line)
        return line

    def _only_stopped(self, name: str, then: dict) -> bool:
        """Desktop or App Sound on Windows that ran dry because nothing played for a while: STOPPED_S or more of the
        window never came, and Windows says none of it was lost. Sound that only came late is all there in the end."""
        before, now_st = then.get(name), self.__dict__.get("_capture_now", {}).get(name)
        if name not in self.__dict__.get("_capture_played", ()) or before is None or now_st is None:
            return False
        t1, frames1, gaps1, rate, _ = now_st
        if gaps1 != before[2] or frames1 < before[1] or not rate:
            return False  # lost some, or opened again since
        return (t1 - before[0]) - (frames1 - before[1]) / rate >= self.STOPPED_S

    def _capture_note(self, name: str, then: dict) -> str:
        """For a sound the engine captures: how fast its device really delivers and how often Windows said it lost
        samples, in this window (since `then`). A device that gives fewer than 48,000 a second (its clock, or a capture card
        following its HDMI source's) runs dry however much is kept ahead."""
        now_st = self.__dict__.get("_capture_now", {}).get(name)
        then = then.get(name)
        if now_st is None:
            return ""
        t1, frames1, gaps1, rate, channels = now_st
        if then is None or t1 - then[0] < 1.0 or frames1 < then[1]:
            return f" (engine capture, {rate} Hz {channels} ch)"
        per_s = (frames1 - then[1]) / (t1 - then[0])
        return (f" (engine capture, {rate} Hz {channels} ch: delivered {per_s:,.0f} a second of 48,000,"
                f" {gaps1 - then[2]} lost by {SYSTEM_NAME})")

    def _let_go_of_players(self) -> None:
        for sound in self._known.values():
            if sound.media is not None:
                try:
                    self._engine.link_media(sound.id, None)
                except Exception:  # noqa: BLE001, S110 - closed already
                    pass
                sound.media = None


def _unlink(engine, sound: _Sound, player) -> None:
    """A player is about to be freed: the mixer stops reading it (MediaPlayer.before_close). Only while this sound
    still reads that player: once the sound is gone from the mixer (a media leaf added or edited makes its sound
    again) or reads another player, asking logged "sc_mixer_source_media: no such sound" (PC, 2026-11-20)."""
    if sound.media is not player:
        return
    try:
        engine.link_media(sound.id, None)
    except Exception:  # noqa: BLE001, S110 - the mixer is gone already
        pass


__all__ = ["FLOOR_DB", "NativeMixer", "current", "make_mixer", "wanted"]
