"""Audio monitoring: play the sources you choose on your speakers or headphones.

The mixer hands every block of the monitored sources (48 kHz stereo) to write(). A WASAPI output
stream on the default playback device pulls it back out at the device's own rate. Monitoring never
changes what goes to the stream or the recording: those always get every unmuted source.

The stream opens when the first source is monitored and closes when none are, so an idle monitor
costs nothing.

A Mac plays through Core Audio with PortAudio (sounddevice), and Linux through PulseAudio or PipeWire (pacat),
since the engine's own playback and PyAudioWPatch are Windows only.
"""

from __future__ import annotations

import logging
import shutil
import subprocess
import sys
import threading

import numpy as np

from sprigcast.sources import audio as audio_sources
from sprigcast.sources.audio import SAMPLE_RATE, AudioRing, PortAudio

log = logging.getLogger(__name__)

# How this system plays sound: "wasapi" (Windows, PyAudioWPatch), "coreaudio" (a Mac, sounddevice) or "pulse" (Linux,
# pacat). Tests of one way set it on any system.
BACKEND = "coreaudio" if sys.platform == "darwin" else "pulse" if sys.platform.startswith("linux") else "wasapi"
LATENCY_S = 0.12  # buffered at most; older audio is dropped so monitoring never drifts behind
RETRY_SECONDS = 2.0
# A Mac (Core Audio through sounddevice): the mixer's blocks come late when the Mac is busy (late ticks every 10-20 s
# on the 2018 MacBook Pro), and every block that came late left the speaker a gap of silence: static all through a
# phone's music, while the recording, written from the same mix, was clean (Hawthorn/user, 0.6 build 5). So the Mac
# keeps more in hand, gathers a little before playing again after it ran dry, fades a dry run's edges instead of
# clicking, and asks Core Audio for its roomier ("high") latency.
MAC_LATENCY_S = 0.3
MAC_PRIME_S = 0.06
FADE = 96  # samples (2 ms)
DRY_LOG_S = 60.0


class SmoothReader:
    """Reads a ring for a device callback: primes after a dry run, fades its edges, counts dry runs and underruns
    (said at most once a minute)."""

    def __init__(self, ring: AudioRing, prime: int, name: str = "monitor"):
        self.ring, self.prime, self.name = ring, prime, name
        self._primed = False
        self._fade_in = False
        self.dry = 0
        self.underruns = 0
        self._said_at = 0.0

    def read(self, n: int) -> np.ndarray:
        if not self._primed:
            if len(self.ring) < max(n, self.prime):
                return np.zeros((n, 2), np.float32)
            self._primed = True
        have = len(self.ring)
        out = self.ring.read(n)
        if self._fade_in:
            k = min(FADE, n)
            out[:k] *= np.linspace(0.0, 1.0, k, dtype=np.float32)[:, None]
            self._fade_in = False
        if have < n:
            self._primed, self._fade_in = False, True
            k = min(FADE, have)
            if k:
                out[have - k:have] *= np.linspace(1.0, 0.0, k, dtype=np.float32)[:, None]
            if have:
                self.dry += 1
        return out

    def note_status(self, status) -> None:
        if status and getattr(status, "output_underflow", False):
            self.underruns += 1

    def say(self, now: float) -> str | None:
        """A log line when something happened and a minute has passed since the last, else None."""
        if not (self.dry or self.underruns) or now - self._said_at < DRY_LOG_S:
            return None
        line = (f"{self.name}: sound ran dry {self.dry} time(s) (the mix came late), "
                f"{self.underruns} device underrun(s)")
        self.dry = self.underruns = 0
        self._said_at = now
        return line


class Monitor:
    """Plays what write() gets on a playback device: the default one (monitoring), or a named one
    (device=..., e.g. a virtual cable that TikTok LIVE Studio listens to)."""

    def __init__(self, device: str | None = None):
        self.device = device
        self.status = "off"
        self._ring: AudioRing | None = None
        self._resampler = None
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> None:
        if self.running:
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="sprigcast-monitor", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=3)
        self._thread = None
        with self._lock:
            self._ring = self._resampler = None
        self.status = "off"

    def write(self, block: np.ndarray) -> None:
        """A block of 48 kHz stereo float32 from the mixer thread. Dropped until the device is open."""
        with self._lock:
            ring, resampler = self._ring, self._resampler
        if ring is None:
            return
        if resampler is not None:
            block = resampler.resample_chunk(np.ascontiguousarray(block, dtype=np.float32))
        ring.write(np.ascontiguousarray(block, dtype=np.float32))

    def _callback(self, pa_mod, channels: int, ring: AudioRing):
        def callback(in_data, frame_count, time_info, status_flags):
            try:
                stereo = ring.read(frame_count)
                if channels == 2:
                    out = stereo
                else:
                    out = np.zeros((frame_count, channels), dtype=np.float32)
                    if channels == 1:
                        out[:, 0] = stereo.mean(axis=1)
                    else:
                        out[:, :2] = stereo  # front left and right of a surround device
                return (np.ascontiguousarray(out, dtype=np.float32).tobytes(), pa_mod.paContinue)
            except Exception as exc:  # never let an exception escape into PortAudio's thread
                log.warning("monitor: dropped audio: %s", exc)
                return (bytes(frame_count * channels * 4), pa_mod.paContinue)

        return callback

    def _device_info(self, pa, pa_mod) -> dict:
        if not self.device:
            return pa.get_default_wasapi_device(d_out=True)
        for info in pa.get_device_info_generator_by_host_api(host_api_type=pa_mod.paWASAPI):
            if (not info.get("isLoopbackDevice") and info["maxOutputChannels"] > 0
                    and str(info["name"]) == self.device):
                return info
        raise RuntimeError(f"{self.device} isn't plugged in")

    def _run(self) -> None:
        if BACKEND == "coreaudio":
            self._run_mac()
            return
        if BACKEND == "pulse":
            self._run_pulse()
            return
        try:
            pa_mod = audio_sources._pyaudio()
        except RuntimeError as exc:
            self.status = str(exc)
            return
        import soxr

        while not self._stop.is_set():
            stream = None
            try:
                with PortAudio.lock:
                    pa = PortAudio.get(pa_mod)
                    info = self._device_info(pa, pa_mod)
                    rate = int(info["defaultSampleRate"])
                    channels = max(1, int(info.get("maxOutputChannels", 2)))
                    ring = AudioRing(capacity=int(rate * LATENCY_S))
                    stream = pa.open(
                        format=pa_mod.paFloat32,
                        channels=channels,
                        rate=rate,
                        output=True,
                        output_device_index=int(info["index"]),
                        frames_per_buffer=rate // 100,  # 10 ms
                        stream_callback=self._callback(pa_mod, channels, ring),
                    )
                    PortAudio.opened()
                with self._lock:
                    self._ring = ring
                    self._resampler = (
                        soxr.ResampleStream(SAMPLE_RATE, rate, 2, dtype="float32") if rate != SAMPLE_RATE else None
                    )
                self.status = f"playing on {info['name']}"
                while not self._stop.is_set():
                    if not stream.is_active():
                        self.status = "playback device lost, retrying"
                        break
                    self._stop.wait(0.5)
            except Exception as exc:  # no playback device, exclusive mode, driver errors
                self.status = f"error: {exc}"
                log.info("monitor: playback failed: %s", exc)
            finally:
                with self._lock:
                    self._ring = self._resampler = None
                if stream is not None:
                    with PortAudio.lock:
                        try:
                            stream.stop_stream()
                            stream.close()
                        except Exception:
                            pass
                        PortAudio.closed()
            self._stop.wait(RETRY_SECONDS)

    def _open_ring(self, rate: int, latency_s: float = LATENCY_S) -> AudioRing:
        import soxr

        ring = AudioRing(capacity=int(rate * latency_s))
        with self._lock:
            self._ring = ring
            self._resampler = soxr.ResampleStream(SAMPLE_RATE, rate, 2, dtype="float32") if rate != SAMPLE_RATE else None
        return ring

    def _close_ring(self) -> None:
        with self._lock:
            self._ring = self._resampler = None

    def _run_mac(self) -> None:
        """Core Audio through PortAudio: the Mac's default output (as it was when monitoring started), or a named one."""
        try:
            import sounddevice
        except (ImportError, OSError) as exc:
            self.status = f"error: no sound playback here ({exc})"
            log.warning("monitor: %s", self.status)
            return
        said = ""
        while not self._stop.is_set():
            stream = None
            try:
                index = None
                if self.device:
                    index = next((i for i, d in enumerate(sounddevice.query_devices())
                                  if str(d["name"]) == self.device and int(d["max_output_channels"]) > 0), None)
                    if index is None:
                        raise RuntimeError(f"{self.device} isn't plugged in")
                info = sounddevice.query_devices(index, "output")
                rate = int(info["default_samplerate"]) or SAMPLE_RATE
                channels = 1 if int(info["max_output_channels"]) == 1 else 2
                ring = self._open_ring(rate, MAC_LATENCY_S)
                reader = SmoothReader(ring, int(rate * MAC_PRIME_S))

                def callback(outdata, frames, _time, status, reader=reader, channels=channels):
                    try:
                        reader.note_status(status)
                        stereo = reader.read(frames)
                        outdata[:] = stereo.mean(axis=1, keepdims=True) if channels == 1 else stereo
                    except Exception:  # noqa: BLE001 - never let an exception into PortAudio's thread
                        outdata.fill(0)

                stream = sounddevice.OutputStream(device=index, samplerate=rate, channels=channels, dtype="float32",
                                                  blocksize=rate // 100, latency="high", callback=callback)
                stream.start()
                self.status = f"playing on {info['name']}"
                if said != self.status:
                    log.info("monitor: %s at %d Hz (device latency %.0f ms)", self.status, rate,
                             1000 * float(getattr(stream, "latency", 0) or 0))
                    said = self.status
                import time

                while not self._stop.is_set() and stream.active:
                    self._stop.wait(0.5)
                    line = reader.say(time.monotonic())
                    if line:
                        log.info("monitor: %s", line)
                if not self._stop.is_set():
                    self.status = "playback device lost, retrying"
            except Exception as exc:  # noqa: BLE001 - no output device, unplugged headphones, Core Audio errors
                self.status = f"error: {exc}"
                if said != self.status:
                    log.info("monitor: playback failed: %s", exc)
                    said = self.status
            finally:
                self._close_ring()
                if stream is not None:
                    try:
                        stream.stop()
                        stream.close()
                    except Exception:  # noqa: BLE001
                        pass
            self._stop.wait(RETRY_SECONDS)

    def _run_pulse(self) -> None:
        """PulseAudio or PipeWire: pacat plays 48 kHz stereo float on the default output or a named one."""
        from sprigcast.sources import pulse

        native = not shutil.which("pacat") and bool(shutil.which("pw-play"))  # PipeWire without pulseaudio-utils
        if not shutil.which("pacat") and not native:
            self.status = "error: needs pw-play (pipewire-bin) or pacat (pulseaudio-utils)"
            log.warning("monitor: %s", self.status)
            return
        said = ""
        while not self._stop.is_set():
            proc = None
            try:
                sink = None
                if self.device:
                    sink = pulse.find_sink(self.device)
                    if sink is None:
                        raise RuntimeError(f"{self.device} isn't plugged in")
                if native:
                    args = pulse.play_args(sink, SAMPLE_RATE)
                else:
                    args = ["pacat", "--playback", "--raw", "--format=float32le", f"--rate={SAMPLE_RATE}",
                            "--channels=2", f"--latency-msec={int(LATENCY_S * 500)}", "--client-name=SprigCast",
                            "--stream-name=Monitoring"] + ([f"--device={sink}"] if sink else [])
                ring = self._open_ring(SAMPLE_RATE)
                proc = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                        stderr=subprocess.DEVNULL)
                if native and not pulse.pw_raw():  # an older pw-play reads a WAV file: it gets a header first
                    proc.stdin.write(pulse.wav_header(SAMPLE_RATE))
                self.status = f"playing on {self.device or 'the default output'}"
                if said != self.status:
                    log.info("monitor: %s", self.status)
                    said = self.status
                while not self._stop.is_set() and proc.poll() is None:
                    waiting = len(ring)
                    if waiting:
                        proc.stdin.write(ring.read(waiting).tobytes())  # pacat paces it: blocks while its buffer is full
                        proc.stdin.flush()
                    self._stop.wait(0.01)
                if not self._stop.is_set():
                    self.status = "playback ended, retrying"
            except Exception as exc:  # noqa: BLE001 - no sound server, a sink gone, a broken pipe
                self.status = f"error: {exc}"
                if said != self.status:
                    log.info("monitor: playback failed: %s", exc)
                    said = self.status
            finally:
                self._close_ring()
                if proc is not None:
                    try:
                        proc.stdin.close()
                    except Exception:  # noqa: BLE001
                        pass
                    try:
                        proc.wait(timeout=2)
                    except subprocess.TimeoutExpired:
                        proc.kill()
            self._stop.wait(RETRY_SECONDS)
