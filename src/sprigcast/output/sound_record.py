"""Sound-only recording (P1, user 2026-12-09): just the sound, to WAV, FLAC or MP3, with no picture and no video
encoder at all. For podcasts and voice-overs: a fraction of the PC a recording takes.

The mixer hands each tap float32 blocks of shape (n, 2) at 48 kHz (audio/mixer.py add_tap); a thread writes them to
the file, so the mixer never waits on the disk. The object answers like a SharedRecording (output/shared.py), so the
window's recording button, timer, pause, status and space watch all work with it.
"""

from __future__ import annotations

import logging
import queue
import threading
import time
from datetime import datetime
from pathlib import Path

import numpy as np

log = logging.getLogger(__name__)

RATE = 48_000
FORMATS = ("wav", "flac", "mp3")
# (container, codec, sample format, extra options). WAV 24-bit: room for quiet speech without noise. MP3 at 320 kbps.
CODECS = {
    "wav": ("wav", "pcm_s24le", "s32", {}),
    "flac": ("flac", "flac", "s32", {}),
    "mp3": ("mp3", "libmp3lame", "fltp", {"b": "320k"}),
}
QUEUE_BLOCKS = 2000  # ~20 s of 10 ms blocks: the disk may stall that long before sound is lost


def file_path(folder: Path, when: datetime, fmt: str) -> Path:
    """`SprigCast 2026-12-09 21-40-05 sound.flac`, from the same file names pattern as video recordings."""
    from sprigcast.output import naming

    return naming.unique(folder, naming.recording_name("sound", when), fmt)


class SoundRecorder:
    """Writes one track's sound (push_audio) into one file."""

    def __init__(self, path: Path, fmt: str = "flac", track: str = "stream"):
        if fmt not in FORMATS:
            raise ValueError(f"not a sound format: {fmt}")
        self.path, self.fmt, self.track = path, fmt, track
        self.tracks = (track,)
        self.error: str | None = None
        self.bytes_out = 0
        self.samples = 0
        self.lost = 0  # blocks let go because the disk stalled (said in the log, and as `dropped`)
        self._paused = False
        self._queue: queue.Queue = queue.Queue(QUEUE_BLOCKS)
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name=f"sprigcast-sound-{path.stem}", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def push_audio(self, block) -> None:
        if self._paused or self._stop.is_set() or self.error is not None:
            return
        if isinstance(block, tuple):
            block = block[0]
        try:
            self._queue.put_nowait(block)
        except queue.Full:
            self.lost += 1

    def pause(self, paused: bool) -> None:
        self._paused = paused

    def stop(self, timeout: float = 15.0) -> None:
        self._stop.set()
        self._thread.join(timeout)

    def _open(self):
        import av

        container_name, codec, layout_format, options = CODECS[self.fmt]
        out = av.open(str(self.path), "w", format=container_name)
        try:
            stream = out.add_stream(codec, rate=RATE, layout="stereo")
        except Exception:  # noqa: BLE001 (an FFmpeg without LAME): FLAC keeps the sound, said in the log
            if self.fmt != "mp3":
                raise
            out.close()
            self.path.unlink(missing_ok=True)
            log.warning("sound recording: no MP3 encoder here; writing FLAC instead")
            self.fmt, self.path = "flac", self.path.with_suffix(".flac")
            return self._open()
        if options:
            stream.options = dict(options)
        if self.fmt == "mp3":
            stream.bit_rate = 320_000
        return out, stream, layout_format

    def _run(self) -> None:
        import av

        try:
            out, stream, sample_format = self._open()
        except Exception as exc:  # noqa: BLE001
            self.error = f"couldn't open {self.path.name}: {exc}"
            log.warning("sound recording: %s", self.error)
            return
        try:
            while not (self._stop.is_set() and self._queue.empty()):
                try:
                    block = self._queue.get(timeout=0.2)
                except queue.Empty:
                    continue
                data = np.ascontiguousarray(np.asarray(block, dtype=np.float32).reshape(-1, 2))
                if not len(data):
                    continue
                if sample_format == "fltp":
                    frame = av.AudioFrame.from_ndarray(np.ascontiguousarray(data.T), format="fltp", layout="stereo")
                else:
                    ints = (np.clip(data, -1.0, 1.0) * 2147483647.0).astype(np.int32)
                    frame = av.AudioFrame.from_ndarray(ints.reshape(1, -1), format="s32", layout="stereo")
                frame.sample_rate = RATE
                frame.pts = self.samples
                self.samples += len(data)
                for packet in stream.encode(frame):
                    out.mux(packet)
                    self.bytes_out += packet.size
            for packet in stream.encode(None):
                out.mux(packet)
                self.bytes_out += packet.size
        except Exception as exc:  # noqa: BLE001
            self.error = f"writing {self.path.name}: {exc}"
            log.warning("sound recording: %s", self.error)
        finally:
            try:
                out.close()
            except Exception as exc:  # noqa: BLE001
                log.warning("sound recording: closing %s: %s", self.path.name, exc)
        if self.lost:
            log.warning("sound recording: %d blocks of sound lost while the disk was slow", self.lost)


class SoundRecording:
    """A sound-only recording, answering like SharedRecording."""

    def __init__(self, mixer, recorder: SoundRecorder):
        self.mixer, self.recorder = mixer, recorder
        self.recorders: list = []  # no video encoders: what reads encoders (stats panel, encoder room) skips it
        self.parts = [[recorder.path]]
        self.borrowed: dict = {}
        self.started_at = time.monotonic()
        self.paused_since: float | None = None
        self.paused_total = 0.0
        self.sound_only = True

    @classmethod
    def start(cls, mixer, folder: Path, fmt: str = "flac", track: str = "stream") -> SoundRecording:
        folder.mkdir(parents=True, exist_ok=True)
        rec = SoundRecorder(file_path(folder, datetime.now(), fmt), fmt, track)
        rec.start()
        mixer.add_tap(rec.push_audio, (track,))
        log.info("sound-only recording to %s (%s)", rec.path.name, fmt.upper())
        return cls(mixer, rec)

    @property
    def label(self) -> str:
        """What the recording line says in place of the video encoder: "FLAC"."""
        return self.recorder.fmt.upper()

    @property
    def bytes_out(self) -> int:
        return self.recorder.bytes_out

    @property
    def dropped(self) -> int:
        return 0

    @property
    def paused(self) -> bool:
        return self.paused_since is not None

    @property
    def elapsed(self) -> float:
        now = time.monotonic()
        return now - self.started_at - self.paused_total - ((now - self.paused_since) if self.paused else 0.0)

    def pause(self) -> bool:
        if self.paused:
            return False
        self.recorder.pause(True)
        self.paused_since = time.monotonic()
        return True

    def resume(self) -> bool:
        if not self.paused:
            return False
        self.recorder.pause(False)
        self.paused_total += time.monotonic() - self.paused_since
        self.paused_since = None
        return True

    def mark_chapter(self, name: str) -> bool:
        return False  # WAV/FLAC/MP3 hold no chapters here

    chapters: dict = {}
    eased = missed = 0

    def short_share(self) -> float:
        return 0.0

    def missing_share(self) -> float:
        return 0.0

    def missed_share(self) -> float:
        return 0.0

    def wrote_nothing(self) -> bool:
        return self.elapsed >= 10 and self.recorder.samples == 0

    @property
    def errors(self) -> list[str]:
        return [self.recorder.error] if self.recorder.error else []

    @property
    def paths(self) -> list[Path]:
        return [self.recorder.path]

    def stop(self, later: list | None = None) -> None:
        """`later` (as SharedRecording.stop): the file is closed on the window's finishing thread, not here."""
        self.mixer.remove_tap(self.recorder.push_audio)
        self.recorder._stop.set()  # no more sound from now
        if later is not None:
            later.append(self.recorder)
        else:
            self.recorder.stop()
