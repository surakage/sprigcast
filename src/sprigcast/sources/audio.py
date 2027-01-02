"""Microphone and desktop-audio sources through WASAPI (the PyAudioWPatch package).

Desktop sound can also come from a sound mixer app's own outputs. Elgato Wave Link, for example,
adds a playback device per channel ("Game (Elgato Virtual Audio)", Music, System...: captured like
speakers; older versions say "Wave Link Game") and may list its mixes as recording devices: those
are listed with desktop sound too, first, and a desktop sound set to one records from it directly.

Each source converts whatever its device delivers (mono, 5.1, 44.1 kHz, ...) to 48 kHz stereo
float32 in the device callback, and keeps it in a short buffer the mixer reads from.
"""

from __future__ import annotations

import logging
import re
import sys
import threading
import time
from collections import deque
from dataclasses import dataclass
from typing import Any

import numpy as np

from sprigcast.core.source import Source, register

log = logging.getLogger(__name__)

SAMPLE_RATE = 48_000
CHANNELS = 2
MAX_BUFFER = SAMPLE_RATE // 5  # keep at most 200 ms queued, so latency never builds up
MIC_QUIET_GIVE_UP_S = 30.0  # a Mac mic with no sound this long is taken as gone (avfoundation.packets)
RETRY_SECONDS = 2.0
# Mac and Linux: how long a new source waits for the engine to take its device before Python opens it (the start-up
# log said "capturing ... through pw-record" just before the engine took over, Lichen 0.6 test build 3)
ENGINE_FIRST_WAIT = 1.5
DEFAULT_CHECK_S = 2.0  # how often a "Default" sound asks Windows whether its default device changed
DEFAULT = "default"  # follow the Windows default device


@dataclass(frozen=True)
class AudioDevice:
    name: str
    loopback: bool  # True = an output device captured as "what you hear"

    @property
    def mixer_app(self) -> bool:
        """One of a sound mixer app's devices (Elgato Wave Link)."""
        return is_mixer_app_device(self.name)


_MIXER_APP = re.compile(r"wave ?link|elgato virtual", re.IGNORECASE)  # never a plain Elgato mic


def is_mixer_app_device(name: str) -> bool:
    return bool(_MIXER_APP.search(name or ""))


_ELGATO_NAME = re.compile(r"^\s*(?:wave ?link\s+)?(?P<channel>.+?)\s*\((?:elgato virtual audio|elgato[^)]*)\)\s*$",
                          re.IGNORECASE)


def device_label(name: str) -> str:
    """How a device reads in pickers: Elgato Wave Link channels as "Game · Elgato Wave Link", and
    other apps' devices with their app ("… · Voicemod") when the name doesn't say."""
    if not is_mixer_app_device(name):
        from sprigcast.core.device_makers import label

        return label(name)
    match = _ELGATO_NAME.match(name)
    channel = match.group("channel") if match else re.sub(r"(?i)^wave ?link\s+", "", name)
    return f"{channel} · Elgato Wave Link"


def _pyaudio():
    try:
        import pyaudiowpatch
    except ImportError as exc:
        from sprigcast.core import systems

        if systems.is_linux() or systems.is_mac():
            raise RuntimeError(systems.not_yet("Microphone and desktop sound")) from exc
        raise RuntimeError("unavailable: needs Windows and PyAudioWPatch") from exc
    return pyaudiowpatch


class PortAudio:
    """The one PyAudio instance every audio source shares.

    PortAudio's initialise and terminate are global and not thread-safe: creating or terminating
    a PyAudio instance on one thread while another source's stream is running can crash the whole
    process. So all PortAudio calls go through this lock, and the instance is only re-created (to
    see devices plugged in later) while no stream is open.
    """

    lock = threading.RLock()
    _mod = None
    _pa = None
    _open_streams = 0

    @classmethod
    def get(cls, pa_mod, rescan: bool = False):
        """Call with `lock` held."""
        if cls._pa is not None and cls._mod is pa_mod and not (rescan and cls._open_streams == 0):
            return cls._pa
        if cls._pa is not None and cls._mod is pa_mod and cls._open_streams:
            return cls._pa  # streams are running: keep the current device list rather than risk a crash
        if cls._pa is not None:
            try:
                cls._pa.terminate()
            except Exception:
                pass
        cls._mod, cls._pa, cls._open_streams = pa_mod, pa_mod.PyAudio(), 0
        return cls._pa

    @classmethod
    def opened(cls) -> None:
        cls._open_streams += 1

    @classmethod
    def closed(cls) -> None:
        cls._open_streams = max(0, cls._open_streams - 1)


def list_audio_devices(loopback: bool, rescan: bool = True, max_age: float | None = None) -> list[AudioDevice]:
    """WASAPI microphones (loopback=False) or desktop sound to capture (loopback=True).

    Desktop sound is every output device ("what you hear"), plus a mixer app's mixes, which Windows
    lists as recording devices (Wave Link Stream...). Mixer app devices come first.
    rescan=False reuses the last scan: a rescan restarts PortAudio (a few hundred ms on Windows). On a Mac,
    max_age reuses a listing up to that many seconds old (a fresh one is most of a second).

    On a Mac the microphones come from AVFoundation (sources/avfoundation.py). Its desktop sound is "default"
    (everything the Mac plays, through SprigCast's helper: mac_desktop_sound) plus any loopback driver the Mac
    lists as an input (BlackHole, Loopback...), mixer apps' mixes as on Windows.

    On Linux both come from PulseAudio or PipeWire (sources/pulse.py): microphones, and each output's monitor."""
    if sys.platform.startswith("linux"):
        from sprigcast.sources import pulse

        if not pulse.available():
            return []
        return [AudioDevice(str(s["label"]), loopback) for s in pulse.sources() if bool(s["monitor"]) == loopback]
    if sys.platform == "darwin":
        from sprigcast.sources import avfoundation

        try:
            ages = {} if max_age is None else {"max_age": max_age}
            mics = [AudioDevice(name, False) for _i, name in avfoundation.list_devices(fresh=rescan, **ages)[1]]
        except Exception as exc:  # noqa: BLE001
            log.warning("could not list microphones: %s", exc)
            return []
        return [d for d in mics if is_mac_loopback(d.name)] if loopback else mics
    try:
        pa_mod = _pyaudio()
    except RuntimeError:
        return []
    with PortAudio.lock:
        pa = PortAudio.get(pa_mod, rescan=rescan)
        devices: dict[str, AudioDevice] = {}
        for info in pa.get_device_info_generator_by_host_api(host_api_type=pa_mod.paWASAPI):
            is_loop = bool(info.get("isLoopbackDevice"))
            name = str(info["name"]).replace(" [Loopback]", "")
            if loopback and is_loop:
                devices.setdefault(name, AudioDevice(name, True))
            elif not is_loop and info["maxInputChannels"] > 0 and (not loopback or is_mixer_app_device(name)):
                devices.setdefault(name, AudioDevice(name, False))
        found = list(devices.values())
    if loopback:
        return sorted(found, key=lambda d: not d.mixer_app)
    from sprigcast.audio import asio

    return found + [AudioDevice(label, False) for label in asio.inputs()]  # audio interfaces' own drivers


RESCAN_EVERY_S = 10.0  # background rescans no closer than this
_rescan = {"at": -1e9, "busy": False}


def rescan_in_background() -> bool:
    """Windows: restart PortAudio's device list on a worker thread, so the next picker that lists with rescan=False
    has devices plugged in since. A rescan on the UI thread held the sound device picker 0.6-0.8 s (Dew,
    2026-12-03). Never closer than RESCAN_EVERY_S, one at a time. Returns whether one started."""
    if sys.platform != "win32" or _rescan["busy"] or time.monotonic() - _rescan["at"] < RESCAN_EVERY_S:
        return False
    _rescan["busy"], _rescan["at"] = True, time.monotonic()

    def run() -> None:
        try:
            list_audio_devices(loopback=False, rescan=True)
        except Exception as exc:  # noqa: BLE001 (a listing that fails leaves the last one)
            log.info("background sound device rescan failed: %s", exc)
        finally:
            _rescan["busy"] = False

    threading.Thread(target=run, name="sound-device-rescan", daemon=True).start()
    return True


def list_playback_devices(rescan: bool = False) -> list[str]:
    """Speakers, headphones and virtual cables SprigCast can play to, by name: WASAPI outputs on Windows, Core Audio
    outputs on a Mac (through PortAudio, sounddevice), PulseAudio or PipeWire outputs on Linux."""
    if sys.platform.startswith("linux"):
        from sprigcast.sources import pulse

        return [s["label"] for s in pulse.sinks()] if pulse.available() else []
    if sys.platform == "darwin":
        return mac_outputs()
    try:
        pa_mod = _pyaudio()
    except RuntimeError:
        return []
    with PortAudio.lock:
        pa = PortAudio.get(pa_mod, rescan=rescan)
        names: list[str] = []
        for info in pa.get_device_info_generator_by_host_api(host_api_type=pa_mod.paWASAPI):
            name = str(info["name"])
            if not info.get("isLoopbackDevice") and info["maxOutputChannels"] > 0 and name not in names:
                names.append(name)
    from sprigcast.audio import asio

    return names + asio.outputs()  # audio interfaces' own drivers (ASIO), to hear the monitor on


def mac_outputs() -> list[str]:
    """A Mac's playback devices (built-in speakers, headphones, AirPods, BlackHole...), by name."""
    try:
        import sounddevice
    except (ImportError, OSError) as exc:
        log.info("no Mac playback list: %s", exc)
        return []
    names: list[str] = []
    try:
        for info in sounddevice.query_devices():
            name = str(info["name"])
            if int(info["max_output_channels"]) > 0 and name not in names:
                names.append(name)
    except Exception as exc:  # noqa: BLE001
        log.warning("could not list playback devices: %s", exc)
    return names


_MAC_LOOPBACK = ("blackhole", "loopback", "soundflower", "background music", "eqmac", "existential audio")


def is_mac_loopback(name: str) -> bool:
    """A Mac input that carries what the Mac plays (a loopback driver), listed under desktop sound too."""
    low = name.lower()
    return any(word in low for word in _MAC_LOOPBACK) or is_mixer_app_device(name)


def to_stereo(samples: np.ndarray) -> np.ndarray:
    """(N, C) float32 -> (N, 2): mono is duplicated, surround keeps front left and right."""
    if samples.ndim == 1:
        samples = samples[:, None]
    if samples.shape[1] == 1:
        return np.repeat(samples, 2, axis=1)
    return samples[:, :2]


class AudioRing:
    """Thread-safe FIFO of stereo samples with a hard cap (oldest samples are dropped)."""

    def __init__(self, capacity: int = MAX_BUFFER):
        self.capacity = capacity
        self._chunks: deque[np.ndarray] = deque()
        self._count = 0
        self._lock = threading.Lock()

    def __len__(self) -> int:
        return self._count

    def write(self, samples: np.ndarray) -> None:
        if not len(samples):
            return
        with self._lock:
            self._chunks.append(samples)
            self._count += len(samples)
            while self._count > self.capacity:
                excess = self._count - self.capacity
                head = self._chunks[0]
                if len(head) <= excess:
                    self._chunks.popleft()
                    self._count -= len(head)
                else:
                    self._chunks[0] = head[excess:]
                    self._count -= excess

    def read(self, n: int) -> np.ndarray:
        """Exactly n frames; silence fills any shortfall (nothing playing, device starting)."""
        out = np.zeros((n, CHANNELS), dtype=np.float32)
        filled = 0
        with self._lock:
            while filled < n and self._chunks:
                head = self._chunks[0]
                take = min(n - filled, len(head))
                out[filled : filled + take] = head[:take]
                filled += take
                self._count -= take
                if take == len(head):
                    self._chunks.popleft()
                else:
                    self._chunks[0] = head[take:]
        return out


class _WasapiSource(Source):
    """Base for audio sources. Settings: device (name or "default"), volume_db, muted."""

    loopback = False
    no_picture = True

    def __init__(self, source_id: str, settings: dict[str, Any]):
        super().__init__(source_id, settings)
        self.ring = AudioRing()
        self._stop = threading.Event()
        self._restart = threading.Event()
        self._thread: threading.Thread | None = None
        self._engine_has_it = False  # the engine's mixer reads the device itself (audio/native_mixer.py)
        self.status = "starting"

    @property
    def size(self) -> tuple[int, int]:
        return (0, 0)  # audio only

    @property
    def gain(self) -> float:
        if self.settings.get("muted"):
            return 0.0
        return float(10 ** (float(self.settings.get("volume_db", 0.0)) / 20))

    def read_block(self, n: int) -> np.ndarray:
        return self.ring.read(n)

    @property
    def engine_reads_here(self) -> bool:
        """The engine reads sound devices itself: Windows (WASAPI), Linux (PulseAudio/PipeWire, mics and desktop
        sound) and Mac mics (CoreAudio). A Mac's desktop sound: the engine runs SprigCast's helper itself
        (mac_desktop_sound.engine_device); another Mac output (a loopback driver) stays in Python.
        SPRIGCAST_NO_NATIVE_CAPTURE=1 keeps every device in Python."""
        if sys.platform == "win32" or sys.platform.startswith("linux"):
            return True
        return sys.platform == "darwin" and (not self.loopback or getattr(self, "leaves_out_sprigcast", False))

    def native_capture(self) -> tuple[str, bool]:
        """(device or "" for the default, desktop sound?) for the engine to capture itself. Windows and Mac: the
        device's name. Linux: PulseAudio's name for the saved label (Python's capture took 1-3% of a core in parec
        plus a reader thread per device)."""
        if not self.engine_reads_here:
            raise RuntimeError("the engine doesn't read this sound here")
        device = str(self.settings.get("device", DEFAULT))
        if device == DEFAULT:
            return ("", self.loopback)
        from sprigcast.audio import asio

        if not self.loopback and asio.is_label(device):
            return (asio.engine_device(device), False)  # an audio interface's own driver (ASIO, Windows)
        if sys.platform.startswith("linux"):
            from sprigcast.sources import pulse

            device = pulse.find(device) or device  # not plugged in: the engine says so and Python takes over
        return (device, self.loopback)

    def engine_captures(self, on: bool) -> None:
        """The engine reads the device itself (on): this source's own capture closes, and opens again when off."""
        if on != self._engine_has_it:
            self._engine_has_it = on
            log.info("audio %s: %s", self.id, "the engine reads this device; Python's capture of it closes" if on
                     else "Python captures this device again")
            self._restart.set()
    def start(self) -> None:
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name=f"audio-{self.id}", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._restart.set()
        if self._thread is not None:
            self._thread.join(timeout=3)

    def update(self, settings: dict[str, Any]) -> None:
        device_changed = settings.get("device") != self.settings.get("device")
        super().update(settings)  # volume and mute apply immediately through `gain`
        if device_changed:
            self._restart.set()

    def _windows_default(self) -> tuple[str, str] | None:
        """(ID, name) of the device Windows uses as the default now, when this sound follows the default."""
        if str(self.settings.get("device", DEFAULT)) != DEFAULT:
            return None
        from sprigcast.audio import default_device

        try:
            return default_device.default_endpoint(render=self.loopback)
        except Exception as exc:  # noqa: BLE001 (asking Windows must never stop the sound)
            log.debug("%s: default device check failed: %s", self.id, exc)
            return None

    def _find(self, pa, pa_mod) -> dict | None:
        wanted = str(self.settings.get("device", DEFAULT))
        if wanted == DEFAULT:
            # PortAudio only knows the default from when it started; Windows says what it is now.
            now = self._windows_default()
            if now and now[1]:
                for info in pa.get_device_info_generator_by_host_api(host_api_type=pa_mod.paWASAPI):
                    name = str(info["name"]).replace(" [Loopback]", "")
                    if name == now[1] and bool(info.get("isLoopbackDevice")) == self.loopback:
                        return info
            return pa.get_default_wasapi_loopback() if self.loopback else pa.get_default_wasapi_device(d_in=True)
        fallback = None
        for info in pa.get_device_info_generator_by_host_api(host_api_type=pa_mod.paWASAPI):
            name = str(info["name"]).replace(" [Loopback]", "")
            if name != wanted:
                continue
            if bool(info.get("isLoopbackDevice")) == self.loopback:
                return info
            if self.loopback and not info.get("isLoopbackDevice") and info["maxInputChannels"] > 0:
                fallback = info  # desktop sound from a mixer app's mix (a recording device, e.g. Wave Link Stream)
        return fallback

    def _run(self) -> None:
        import sys

        if sys.platform == "darwin":
            self._run_mac()
            return
        if sys.platform.startswith("linux"):
            self._run_pulse()
            return
        try:
            pa_mod = _pyaudio()
        except RuntimeError as exc:
            self.status = str(exc)
            return
        import soxr

        rescan = False
        failed_with = None  # the last failure said in the log
        while not self._stop.is_set():
            self._restart.clear()
            if self._engine_has_it:  # the engine captures it: nothing open here until it hands it back
                self.ring.read(len(self.ring))
                self._restart.wait()
                continue
            stream = None
            try:
                with PortAudio.lock:
                    pa = PortAudio.get(pa_mod, rescan=rescan)
                    info = self._find(pa, pa_mod)
                    if info is not None:
                        stream, channels = self._open(pa, pa_mod, info, soxr)
                        PortAudio.opened()
                if info is None:
                    self.status = "device not found, retrying"
                    rescan = True
                    self._restart.wait(RETRY_SECONDS)
                    continue
                rescan = False
                failed_with = None
                self.status = f"capturing {str(info['name']).replace(' [Loopback]', '')}"
                if channels > 2:
                    self.status += f" ({channels} channels mixed to stereo)"
                following = self._windows_default()
                checked = time.monotonic()
                while not (self._stop.is_set() or self._restart.is_set()):
                    if not stream.is_active():
                        self.status = "device lost, retrying"
                        rescan = True
                        break
                    if following is not None and time.monotonic() - checked >= DEFAULT_CHECK_S:
                        checked = time.monotonic()
                        now = self._windows_default()
                        if now is not None and now[0] != following[0]:  # Windows switched its default device
                            log.info("%s: Windows default changed to %s, following it", self.id, now[1])
                            rescan = True
                            self._restart.set()  # straight over, no retry pause
                            break
                    self._restart.wait(0.5)
            except Exception as exc:  # unplugged mid-open, exclusive mode, unsupported format, driver errors
                self.status = f"error: {exc}"
                # Said once per reason: a PC with no microphone logged the same line every 2 s (sim PC, 2026-11-28).
                if str(exc) != failed_with:
                    failed_with = str(exc)
                    log.info("%s: audio failed: %s (trying again every %g s; said once)", self.id, exc, RETRY_SECONDS)
                rescan = True
            finally:
                if stream is not None:
                    with PortAudio.lock:
                        try:
                            stream.stop_stream()
                            stream.close()
                        except Exception:
                            pass
                        PortAudio.closed()
            if not (self._stop.is_set() or self._restart.is_set()):
                self._restart.wait(RETRY_SECONDS)

    def _wait_for_engine(self) -> None:
        """At start: when the engine will most likely read this device, give it a moment to say so, so Python doesn't
        open its own reader (pw-record, parec, AVFoundation) only to close it again a moment later. Not taken in
        time (Python-only filters, a device the engine can't open): Python opens it as before."""
        import os

        from sprigcast import sprigcore

        if not self.engine_reads_here or os.environ.get("SPRIGCAST_NO_NATIVE_CAPTURE"):
            return
        try:
            likely = sprigcore.native_parts()
        except Exception:  # noqa: BLE001 (no engine: Python opens it now)
            likely = False
        if likely and not self._engine_has_it:
            self._restart.wait(ENGINE_FIRST_WAIT)

    def _run_pulse(self) -> None:
        """Linux: the device through PulseAudio or PipeWire (sources/pulse.py), 48 kHz stereo float from parec
        straight into the buffer the mixer reads. "Default" follows the system's default mic or output."""
        from sprigcast.sources import pulse

        said = None
        self._wait_for_engine()
        while not self._stop.is_set():
            self._restart.clear()
            if self._engine_has_it:  # the engine captures it: nothing open here until it hands it back
                self.ring.read(len(self.ring))
                self._restart.wait()
                continue
            wanted = str(self.settings.get("device", DEFAULT))
            if not pulse.available():
                reason = "unavailable: " + pulse.NEEDS
            elif wanted == DEFAULT:
                reason, target = "", pulse.DEFAULT_OUTPUT if self.loopback else pulse.DEFAULT_MIC
            else:
                target = pulse.find(wanted)
                reason = "" if target else "device not found, retrying"
            if reason:
                if reason != said:
                    said = reason
                    log.info("%s: %s (trying again every %g s; said once)", self.id, reason, RETRY_SECONDS)
                self.status = reason
                self._restart.wait(RETRY_SECONDS)
                continue
            try:
                reader = pulse.Parec(self.ring, self.id, device=target)
            except OSError as exc:
                self.status = f"couldn't start parec: {exc}"
                self._restart.wait(RETRY_SECONDS)
                continue
            plain = "the default " + ("output" if self.loopback else "microphone")
            self.status = f"capturing {plain if wanted == DEFAULT else wanted}"
            if not (said or "").startswith(f"{reader.tool} ended"):  # not again after each quick ending
                log.info("%s: %s through PulseAudio/PipeWire (%s)", self.id, self.status, reader.tool)
            began = time.monotonic()
            while reader.alive and not (self._stop.is_set() or self._restart.is_set()):
                self._restart.wait(0.5)
            reader.close()
            if not (self._stop.is_set() or self._restart.is_set()):
                self.status = "device lost, retrying"
                ended = f"{reader.tool} ended: {reader.error or 'no reason given'}"
                if time.monotonic() - began >= 10 * RETRY_SECONDS:
                    said = None  # it ran a good while: a new ending is news
                if ended != said:
                    log.info("%s: %s (trying again every %g s; said once)", self.id, ended, RETRY_SECONDS)
                said = ended if ended != said else said
                self._restart.wait(RETRY_SECONDS)
            else:
                said = None

    def _run_mac(self) -> None:
        """A Mac microphone through FFmpeg's AVFoundation input: its sound turned into 48 kHz stereo float as it
        comes, into the same buffer the mixer reads. "Default" is the mic chosen in System Settings."""
        import av

        from sprigcast.sources import avfoundation

        failed_with = None
        self._wait_for_engine()
        while not self._stop.is_set():
            self._restart.clear()
            if self._engine_has_it:  # the engine captures it: nothing open here until it hands it back
                self.ring.read(len(self.ring))
                self._restart.wait()
                continue
            wanted = str(self.settings.get("device", DEFAULT))
            container = avfoundation.open_microphone("default" if wanted == DEFAULT else wanted)
            if container is None:
                reason = "microphone not available: allow SprigCast in System Settings, Privacy & Security, Microphone"
                if reason != failed_with:
                    failed_with = reason
                    log.info("%s: %s (trying again every %g s; said once)", self.id, reason, RETRY_SECONDS)
                self.status = reason
                self._restart.wait(RETRY_SECONDS)
                continue
            failed_with = None
            # Its own channels kept, then made stereo as on Windows (to_stereo): FFmpeg's mono to stereo is 3 dB
            # quieter, so a Mac mic would read lower than the same mic on Windows.
            resampler = av.AudioResampler(format="flt", rate=SAMPLE_RATE, threads=1)
            self.status = f"capturing {'the default microphone' if wanted == DEFAULT else wanted}"
            try:
                stream = container.streams.audio[0]
                stopped = lambda: self._stop.is_set() or self._restart.is_set()  # noqa: E731
                # A quiet spell isn't a lost mic: macOS paused the mic's sound for over 5 s while live (Mac, V1 build 6), and
                # closing and opening it again said "device lost" for a mic that worked, and the reopen held the
                # window 1.45 s. It's kept open and waited on for MIC_QUIET_GIVE_UP_S before it's taken as gone.
                for packet in avfoundation.packets(container, stream, stopped, give_up_s=MIC_QUIET_GIVE_UP_S):
                    if stopped():
                        break
                    for frame in packet.decode():
                        for out in resampler.resample(frame):
                            channels = max(1, len(out.layout.channels))
                            samples = to_stereo(out.to_ndarray().reshape(-1, channels))  # packed: L R L R ...
                            self.ring.write(np.ascontiguousarray(samples, dtype=np.float32))
                else:
                    self.status = "device lost, retrying"
            except Exception as exc:  # noqa: BLE001 (unplugged, taken away, ...)
                log.info("%s: microphone stopped: %s", self.id, exc)
                self.status = "device lost, retrying"
            finally:
                container.close()
            if not (self._stop.is_set() or self._restart.is_set()):
                self._restart.wait(RETRY_SECONDS)

    def _open(self, pa, pa_mod, info: dict, soxr):
        """Open a capture stream, trying the device's own channel count first, then stereo, then mono.

        Some drivers (surround and virtual-surround headsets, Bluetooth hands-free) refuse the channel
        count they advertise, which PortAudio reports as "Invalid number of channels".
        """
        rate = int(info["defaultSampleRate"])
        advertised = int(info["maxInputChannels"])
        candidates = [c for c in dict.fromkeys([advertised, 2, 1]) if c > 0]
        last_error: Exception | None = None
        for channels in candidates:
            resampler = soxr.ResampleStream(rate, SAMPLE_RATE, CHANNELS, dtype="float32") if rate != SAMPLE_RATE else None
            try:
                stream = pa.open(
                    format=pa_mod.paFloat32,
                    channels=channels,
                    rate=rate,
                    input=True,
                    input_device_index=int(info["index"]),
                    frames_per_buffer=rate // 100,  # 10 ms
                    stream_callback=self._callback(pa_mod, channels, resampler),
                )
                return stream, channels
            except Exception as exc:
                log.info("%s: %d channels at %d Hz refused: %s", self.id, channels, rate, exc)
                last_error = exc
        raise last_error or RuntimeError("device has no input channels")

    def _callback(self, pa_mod, channels: int, resampler):
        def callback(in_data, frame_count, time_info, status_flags):
            try:
                samples = np.frombuffer(in_data, dtype=np.float32).reshape(-1, channels)
                samples = to_stereo(samples) if channels != 2 else samples
                if resampler is not None:
                    samples = resampler.resample_chunk(np.ascontiguousarray(samples))
                self.ring.write(np.ascontiguousarray(samples, dtype=np.float32))
            except Exception as exc:  # never let an exception escape into PortAudio's thread
                log.warning("%s: dropped audio: %s", self.id, exc)
            return (None, pa_mod.paContinue)

        return callback


@register("audio_input")
class MicSource(_WasapiSource):
    loopback = False


def leaves_out_sprigcast(settings: dict[str, Any]) -> bool:
    """Desktop sound on the Windows default: captured as every app's sound except SprigCast's own, so what you
    listen to through SprigCast never comes back into the stream (user 2026-11-20: it played SprigCast back into
    itself). Needs Windows 10 2004+; SPRIGCAST_PLAIN_DESKTOP_SOUND=1 goes back to plain loopback."""
    import os
    import sys

    if sys.platform == "darwin":  # the Mac's default desktop sound always leaves SprigCast out (mac_desktop_sound)
        return str(settings.get("device", DEFAULT)) == DEFAULT
    if sys.platform != "win32" or os.environ.get("SPRIGCAST_PLAIN_DESKTOP_SOUND"):
        return False
    from sprigcast.winver import windows_build

    return str(settings.get("device", DEFAULT)) == DEFAULT and windows_build() >= 19041


SPLIT_KEYS = ("split_apps", "split_pids", "split_game")  # written by audio/split.sync_desktop


def splits_off(settings: dict[str, Any]) -> bool:
    """App Split put apps in channels: this desktop sound leaves them out (everything else)."""
    return bool(settings.get("split_apps") or settings.get("split_pids") or settings.get("split_game"))


@register("audio_output")
class DesktopAudioSource(_WasapiSource):
    loopback = True

    def __init__(self, source_id: str, settings: dict[str, Any]):
        super().__init__(source_id, settings)
        self.leaves_out_sprigcast = leaves_out_sprigcast(settings)  # read by audio/native_mixer.py
        self._others = None  # the open "everything but SprigCast" capture (sources/app_audio._ProcessCapture)
        # Windows with apps split off: the programs playing sound but those, caught one by one (rest_targets)
        self.rest = self.leaves_out_sprigcast and sys.platform == "win32" and splits_off(settings)
        self._rest_apps: tuple[int, ...] = ()
        self._rest_reader = None  # Python's catch of them (an AppAudioSource by pids) when the engine doesn't
        self._game: tuple[int, str] | None = None  # the game in front, kept while you alt-tab (as App sound does)
        self._rest_blind = False  # Windows couldn't list the programs playing sound (every program is caught)
        self._unheard_since: dict[str, float] = {}  # split-off app -> when it began playing unheard (take_back)
        self.taken_back: set[str] = set()  # split-off apps this desktop sound catches again (take_back)

    @property
    def engine_apps(self) -> tuple[int, ...] | None:
        """The programs the engine reads (sprigcore.APPS) as everything else; None when not split."""
        return self._rest_apps if self.rest else None

    def read_block(self, n: int) -> np.ndarray:
        if self.rest:
            reader = self._rest_reader
            return reader.read_block(n) if reader is not None else np.zeros((n, CHANNELS), dtype=np.float32)
        if self.leaves_out_sprigcast and sys.platform == "win32":
            others = self._others
            return others.ring.read(n) if others is not None else np.zeros((n, CHANNELS), dtype=np.float32)
        return super().read_block(n)

    def needs_new(self, settings: dict[str, Any]) -> bool:
        """To or from the Windows default: a new source opens in the other way of capturing."""
        if leaves_out_sprigcast(settings) != self.leaves_out_sprigcast:
            return True
        return sys.platform == "win32" and self.leaves_out_sprigcast and splits_off(settings) != self.rest

    def update(self, settings: dict[str, Any]) -> None:
        split_changed = any(settings.get(k) != self.settings.get(k) for k in SPLIT_KEYS)
        super().update(settings)
        if split_changed and (self.rest or sys.platform == "darwin"):
            self._restart.set()  # look again at once (a Mac's helper starts again leaving the new apps out)

    def native_capture(self) -> tuple[str, bool | int]:
        """Leaving SprigCast out on Windows: the engine reads everything but SprigCast's own sound itself
        (sprigcore.OTHERS). Python's reader of it took 60-75% of a core on a 4 GB PC whenever a pop-up opened while
        live (Mikedog151, 2026-12-04, report SC-2MHNVN)."""
        if self.rest:
            from sprigcast.sprigcore import APPS

            return ("", APPS)  # the engine reads engine_apps, kept by _run_rest
        if self.leaves_out_sprigcast and sys.platform == "win32":
            from sprigcast.sprigcore import OTHERS

            return ("", OTHERS)
        if self.leaves_out_sprigcast and sys.platform == "darwin":
            from sprigcast.sources import mac_desktop_sound
            from sprigcast.sprigcore import OTHERS

            return (mac_desktop_sound.engine_device(self), OTHERS)
        return super().native_capture()

    def _rest_scan(self) -> dict[int, str]:
        """pid -> exe of everything else now: each program with a sound session but SprigCast and the apps split
        off (and the game in front while a channel follows it)."""
        import os

        from sprigcast.sources import app_audio

        processes = app_audio.running_processes()
        peaks = app_audio.playing_peaks()
        playing = set(peaks) if peaks is not None else None
        if playing is None:  # Windows couldn't say what plays: every program counts, so nothing goes quiet
            if not self._rest_blind:
                log.info("audio %s: the programs playing sound can't be listed; catching every program", self.id)
            self._rest_blind = True
            playing = {pid for pid, _up, _name in processes}
        else:
            self._rest_blind = False
        leave = {int(p) for p in self.settings.get("split_pids") or [] if str(p).lstrip("-").isdigit()}
        if self.settings.get("split_game"):
            alive = {pid for pid, _p, _n in processes}
            front = app_audio.fullscreen_app()
            if front is not None:
                self._game = front
            if self._game is not None and self._game[0] in alive:
                leave.add(self._game[0])
            else:
                self._game = None
        apps = {app_audio.plain_app(a) for a in self.settings.get("split_apps") or []}
        if peaks is not None:
            apps -= self.take_back(processes, peaks)
        return app_audio.rest_targets(processes, playing, apps, leave, os.getpid())

    TAKE_BACK_S = 60.0  # a split-off app playing while the sound catching it hears nothing this long comes back here
    PLAYS = 10 ** (-50 / 20)  # Windows' meter of an app's sound above this (-50 dB): it's playing

    def take_back(self, processes: list[tuple[int, int, str]], peaks: dict[int, float],
                  now: float | None = None) -> set[str]:
        """The apps split off that this desktop sound catches again: each one Windows says is playing while the
        sound it was put in (unmuted) has heard nothing for TAKE_BACK_S. Said once, with a note for the streamer;
        given back as soon as that sound is heard. Zoosie (build 15): Apex split off into Game, Game heard nothing
        and the game wasn't on the stream for 54 minutes, with nothing said."""
        from sprigcast.audio import notes
        from sprigcast.sources.app_audio import plain_app

        now = time.monotonic() if now is None else now
        by = {plain_app(app): str(sid) for app, sid in (self.settings.get("split_by") or {}).items()}
        loud = {plain_app(name) for pid, _up, name in processes if peaks.get(pid, 0.0) > self.PLAYS}
        for app in sorted(set(self.taken_back) - set(by)):
            self.taken_back.discard(app)  # no longer split off (or its sound muted): as App Split says now
        for app, sid in by.items():
            if app in self.taken_back:
                if notes.heard_within(sid, 5.0, now):
                    self.taken_back.discard(app)
                    log.info("audio split: %s hears %s again; desktop sound leaves it out again", sid, app)
                continue
            if app not in loud or notes.silent_for(sid, now) < self.TAKE_BACK_S:
                self._unheard_since.pop(app, None)
                continue
            since = self._unheard_since.setdefault(app, now)
            if now - since >= self.TAKE_BACK_S:
                self._unheard_since.pop(app, None)
                self.taken_back.add(app)
                log.warning("audio split: %s is playing, but %s has heard nothing of it for %.0f s; desktop sound "
                            "catches it again so it stays on the stream", app, sid, now - since)
                notes.say(f"{app} wasn't heard in its App Split channel",
                          "Desktop sound plays it for now. Check the app's sound in Tools › Sound › App Split.")
        return set(self.taken_back)

    def _run_rest(self) -> None:
        """Everything else on Windows: scanned every couple of seconds; the engine reads the programs (APPS), or
        Python's App sound reader does when the engine hands it back."""
        from sprigcast.sources import app_audio

        app_audio._com_init()
        said = None
        try:
            while not self._stop.is_set():
                self._restart.clear()
                try:
                    found = self._rest_scan()
                except Exception as exc:  # noqa: BLE001 (asking Windows must never stop the sound)
                    log.info("audio %s: everything-else scan failed: %s", self.id, exc)
                    found = None
                if found is not None:
                    self._rest_apps = tuple(sorted(found))
                    names = sorted({n[:-4] if n.lower().endswith(".exe") else n for n in found.values()},
                                   key=str.lower)
                    self.status = ("capturing everything else: " + ", ".join(names)) if names else \
                        "capturing everything else (nothing playing now)"
                    if names != said:
                        log.info("audio %s: everything else is %s (split off: %s)", self.id,
                                 ", ".join(names) or "nothing", ", ".join(self.settings.get("split_apps") or []))
                        said = names
                self._rest_python(not self._engine_has_it)
                self._restart.wait(app_audio.SCAN_SECONDS)
        finally:
            self._rest_python(False)

    def _rest_python(self, on: bool) -> None:
        """Python catches the programs itself while the engine doesn't (on), with App sound's reader by pids."""
        reader = self._rest_reader
        if not on:
            if reader is not None:
                self._rest_reader = None
                reader.stop()
            return
        from sprigcast.sources.app_audio import AppAudioSource

        settings = {"pids": list(self._rest_apps), "auto_game": False, "apps_own": True}
        if reader is None:
            reader = AppAudioSource(f"{self.id}-rest", settings)
            reader.engine_captures(False)
            reader.start()
            self._rest_reader = reader
        elif reader.settings.get("pids") != settings["pids"]:
            reader.update(settings)

    def _run(self) -> None:
        if self.rest:
            self._run_rest()
            return
        if not self.leaves_out_sprigcast:
            super()._run()
            return
        if sys.platform == "darwin":
            from sprigcast.sources import mac_desktop_sound

            self._wait_for_engine()
            while not self._stop.is_set():
                self._restart.clear()
                if self._engine_has_it:  # the engine runs the helper: nothing here until it hands it back
                    self.ring.read(len(self.ring))
                    self._restart.wait()
                    continue
                mac_desktop_sound.run(self)  # returns when stopped, the engine takes it, or there are no taps
                if not self._engine_has_it:
                    return
            return
        import os

        from sprigcast.sources import app_audio

        app_audio._com_init()
        wait = RETRY_SECONDS
        try:
            while not self._stop.is_set():
                if self._engine_has_it:  # the engine reads it: nothing open here until it hands it back
                    others, self._others = self._others, None
                    if others is not None:
                        others.close()
                    self._restart.clear()
                    if self._engine_has_it:
                        self._restart.wait()
                    continue
                others = self._others
                if others is None or not others.alive:
                    if others is not None:
                        others.close()
                        self._others = None
                    try:
                        self._others = app_audio._ProcessCapture(os.getpid(), "everything but SprigCast", self.id,
                                                                 exclude=True)
                        self.status = "capturing everything but SprigCast"
                        wait = RETRY_SECONDS
                    except Exception as exc:  # noqa: BLE001 - Windows refused: plain loopback instead
                        log.info("audio %s: can't leave SprigCast out (%s); plain desktop sound", self.id, exc)
                        self.leaves_out_sprigcast = False
                        super()._run()
                        return
                self._restart.wait(wait)  # stop and an engine hand-over set it too
                self._restart.clear()
        finally:
            others, self._others = self._others, None
            if others is not None:
                others.close()
