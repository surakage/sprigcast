"""Leaf Record: next to the recording, a file of its own for each leaf you pick (a capture card, a camera).

(user 2026-12-15) "attach it to my capture card it records that source ... and then i would do another with my
webcam so it record that separately ... i dont want it similar to obs, i want it simplified and lightweight
without overworking the encoders". It replaces the old "copy without" file.

Each leaf with settings["leaf_record"] on (set from the leaf itself) is one file, named after the leaf:

- its picture is the leaf's own, after its filters and before it's placed in a bloom, at its own size and
  frame rate (the engine's source tap, converted on the graphics card): no new decoding;
- its sound is what you send it from each sound's Goes To (settings["leaf_records"]: leaf ids, as tracks are
  set), after filters and volume (audio/listen.py), mixed into one track; with none sent, the leaf's own sound
  (a capture's, core/capture_sound.py). Your mic sent to the camera's, say. No track setup;
- it is encoded on the graphics card with a light preset at a bitrate for its size, never on a CPU-only PC
  beyond one file (iso_max).

They start and stop with the recording. When the recording or the stream starts losing frames, these files stop
first (WithSourceRecord.shed), so the files that matter keep their frames.
"""

from __future__ import annotations

import logging
import time
from datetime import datetime
from pathlib import Path

from sprigcast.output.recorder import Recorder, container_for, is_hardware, recording_path, resolve_codec

log = logging.getLogger(__name__)

TITLE = "Leaf Record"
ON = "leaf_record"  # a leaf's settings: it has a file of its own
SENT = "leaf_records"  # a sound's settings: the leaves whose files it goes into
ISO_LIMIT = 3  # files at once with a graphics card's encoder
CPU_LIMIT = 1  # on a PC that encodes on the CPU
LIGHT = {"preset": "p3", "multipass": "disabled", "lookahead": False, "b_frames": 0}  # lowend.LIGHT_PRESET's choices
TRACK = "iso"


def iso_max(encoder=None, codec: str | None = None) -> int:
    """How many sources may have a file of their own here: 3 with a graphics card's encoder, 1 without."""
    try:
        codec = codec or resolve_codec(encoder)
    except Exception:  # noqa: BLE001 (no encoder could be checked: count it as the CPU)
        codec = "libx264"
    return ISO_LIMIT if is_hardware(codec) else CPU_LIMIT


def iso_kbps(width: int, height: int, fps: float) -> int:
    """A file's bitrate for its size and frame rate: 8,000 kbps at 1080p30, 12,000 at 1080p60, 4,000-40,000."""
    pixels = max(1, width * height) / (1920 * 1080)
    pace = 1.0 + 0.5 * (max(1.0, float(fps)) / 30.0 - 1.0)
    return int(min(40000, max(4000, round(8000 * pixels * pace / 500) * 500)))


def light_encoder(encoder):
    """The recording's encoder choices with the light preset (no look-ahead, no B-frames, one pass)."""
    if encoder is None:
        return None
    wanted = dict(LIGHT)
    try:
        if int(str(encoder.preset)[1:]) <= int(LIGHT["preset"][1:]):
            wanted.pop("preset")  # already lighter
    except (AttributeError, ValueError):
        wanted.pop("preset", None)
    fields = getattr(type(encoder), "model_fields", {})
    return encoder.model_copy(update={k: v for k, v in wanted.items() if k in fields})


def source_size(engine, source) -> tuple[int, int, float]:
    """A source's own picture size and frame rate: what the engine has now, else its settings (1080p30)."""
    fps = float((source.settings or {}).get("capture_fps") or (source.settings or {}).get("fps") or 30)
    size = None
    ask = getattr(engine, "source_size", None)
    if ask is not None:
        try:
            size = ask(source.id)
        except Exception:  # noqa: BLE001 (not drawn yet: its settings say)
            size = None
    if not size:
        settings = source.settings or {}
        size = (int(settings.get("width") or 1920), int(settings.get("height") or 1080))
    w, h = int(size[0]), int(size[1])
    return max(2, w - w % 2), max(2, h - h % 2), fps


def canvas_fps(collection) -> float:
    """The pace the engine's source taps go at: the first canvas that's on (Oak's engine.add_source_tap)."""
    for canvas in collection.canvases:
        if getattr(canvas, "enabled", True):
            return float(getattr(canvas, "fps", 30) or 30)
    return 30.0


def recorded_leaves(collection) -> list:
    """The leaves with a Leaf Record file, in Leaves order."""
    return [s for s in collection.sources if (s.settings or {}).get(ON)]


def sounds_for(collection, leaf_id: str) -> list:
    """The sounds a leaf's file records: those sent to it in Goes To, else its own sound (a capture's), else none."""
    from sprigcast.core.capture_sound import capture_sound

    sent = [s for s in collection.sources if leaf_id in ((s.settings or {}).get(SENT) or ())]
    if sent:
        return sent
    own = capture_sound(collection, leaf_id)
    return [own] if own is not None else []


class SoundMix:
    """Several sounds into one track: each sound's blocks wait until every sound has one, then go in summed. A
    sound that stops coming (left the mix) is waited for at most WAIT blocks, then the rest go on without it."""

    WAIT = 24  # blocks (about half a second)

    def __init__(self, ids: list[str], push):
        self.push = push
        self.waiting: dict[str, list] = {i: [] for i in ids}

    def hear_from(self, sound_id: str):
        def hear(block) -> None:
            self.add(sound_id, block)
        return hear

    def add(self, sound_id: str, block) -> None:
        if len(self.waiting) == 1:
            self.push(block)
            return
        self.waiting[sound_id].append(block)
        while True:
            ready = [q for q in self.waiting.values() if q]
            if not ready:
                return
            if len(ready) < len(self.waiting) and max(len(q) for q in ready) <= self.WAIT:
                return
            total = None
            for q in ready:
                b = q.pop(0)
                total = b.copy() if total is None else total + b
            self.push(total)


class IsoFile:
    """One source's file: its recorder, the engine's source tap and its sound's listener."""

    def __init__(self, engine, source, sounds: list, recorder: Recorder):
        self.engine, self.source, self.sounds, self.recorder = engine, source, sounds, recorder
        self.stopped = False
        self.tap = None  # the engine's name for its source tap
        self.mix = SoundMix([s.id for s in sounds], recorder.push_audio)
        self.hearing = [(s.id, self.mix.hear_from(s.id)) for s in sounds]

    @property
    def name(self) -> str:
        return self.source.name

    def listen(self) -> None:
        from sprigcast.audio import listen

        for sound_id, fn in self.hearing:
            listen.add(sound_id, fn)

    def stop(self) -> None:
        if self.stopped:
            return
        self.stopped = True
        from sprigcast.audio import listen

        try:
            if self.tap is not None:
                self.engine.remove_source_tap(self.tap, self.recorder.push_frame)
        except Exception:  # noqa: BLE001 (the engine already let it go)
            log.debug("source tap of %s was already gone", self.source.id, exc_info=True)
        for sound_id, fn in self.hearing:
            listen.remove(sound_id, fn)
        self.recorder.stop()


class SourceRecording:
    def __init__(self, files: list[IsoFile], skipped: list[str]):
        self.files = files
        self.skipped = skipped  # names of the leaves left out (past iso_max, or no picture tap)
        self.started_at = time.monotonic()

    @classmethod
    def start(cls, engine, collection, folder: Path, encoder=None, container: str = "mkv",
              when: datetime | None = None, start_time: float | None = None,
              codec: str | None = None) -> SourceRecording:
        codec = codec or resolve_codec(encoder)
        container = container_for(codec, container)
        when = when or datetime.now()
        start_time = time.perf_counter() if start_time is None else start_time
        light = light_encoder(encoder)
        limit = iso_max(codec=codec)
        files: list[IsoFile] = []
        skipped: list[str] = []
        for source in recorded_leaves(collection):
            if len(files) >= limit or getattr(engine, "add_source_tap", None) is None:
                skipped.append(source.name)
                continue
            w, h, own_fps = source_size(engine, source)
            fps = canvas_fps(collection)  # the engine hands the leaf over at the canvas's pace
            path = recording_path(folder, source.name, when, container)
            sounds = sounds_for(collection, source.id)
            rec = Recorder(path, w, h, max(1, round(fps)), iso_kbps(w, h, min(fps, own_fps)), codec, start_time,
                           container, encoder=light, tracks=(TRACK,))
            rec.name_tracks = True
            rec.track_titles[TRACK] = " + ".join(s.name for s in sounds) if sounds else TITLE
            rec.start()
            iso = IsoFile(engine, source, sounds, rec)
            try:
                iso.tap = engine.add_source_tap(source.id, rec.push_frame, rec.gpu_size)
            except Exception:  # noqa: BLE001 (this source only: the others and the recording go on)
                log.exception("leaf record: %s gave no picture tap", source.id)
                rec.stop()
                skipped.append(source.name)
                continue
            iso.listen()
            files.append(iso)
        if files:
            log.info("leaf record: %d file%s (%s)", len(files), "" if len(files) == 1 else "s",
                     ", ".join(f"{f.recorder.out_width}x{f.recorder.out_height} {f.recorder.bitrate_kbps} kbps"
                               for f in files))
        if skipped:
            log.info("leaf record: %d source%s left out", len(skipped), "" if len(skipped) == 1 else "s")
        return cls(files, skipped)

    @property
    def running(self) -> list[IsoFile]:
        return [f for f in self.files if not f.stopped]

    @property
    def elapsed(self) -> float:
        return time.monotonic() - self.started_at

    @property
    def dropped(self) -> int:
        return sum(f.recorder.dropped for f in self.files)

    @property
    def errors(self) -> list[str]:
        return [f"{TITLE.lower()} {f.name}: {f.recorder.error}" for f in self.files if f.recorder.error]

    @property
    def paths(self) -> list[Path]:
        return [f.recorder.path for f in self.files]

    def stop(self) -> None:
        for f in self.files:
            try:
                f.stop()
            except Exception:  # noqa: BLE001 (the next file still closes)
                log.exception("leaf record: %s didn't stop cleanly", f.source.id)


class WithSourceRecord:
    """The recording and its Leaf Record files as one session (what the app holds while recording). The
    recording leads: its stats, chapters and errors are the session's; a Leaf Record file that fails or has to
    make room is stopped on its own (shed)."""

    def __init__(self, main, extra: SourceRecording):
        self.main, self.extra = main, extra
        self._main_dropped = int(getattr(main, "dropped", 0) or 0)
        self._stream_dropped: int | None = None

    def __getattr__(self, name):  # the rest (eased, missed_share, label...) is the recording's
        if name in ("main", "extra"):
            raise AttributeError(name)
        return getattr(self.main, name)

    @property
    def recorders(self):
        return list(self.main.recorders)  # the stats panel follows the main recording

    @property
    def elapsed(self) -> float:
        return self.main.elapsed

    @property
    def dropped(self) -> int:
        return self.main.dropped

    @property
    def errors(self) -> list[str]:
        return self.main.errors  # a Leaf Record file's own trouble stops only that file (shed)

    @property
    def paths(self) -> list[Path]:
        return self.main.paths + self.extra.paths

    @property
    def paused(self) -> bool:
        return self.main.paused

    def pause(self) -> bool:
        for f in self.extra.running:
            f.recorder.pause()
        return self.main.pause()

    def resume(self) -> bool:
        for f in self.extra.running:
            f.recorder.resume()
        return self.main.resume()

    def mark_chapter(self, name: str) -> bool:
        return self.main.mark_chapter(name)

    @property
    def chapters(self) -> dict:
        return self.main.chapters

    def shed(self, stream_dropped: int | None = None) -> tuple[list[str], str]:
        """Call about once a second. Stops a Leaf Record file that failed, and all of them (newest first) as soon
        as the recording or the stream loses frames. Returns the names stopped and why ("" when none)."""
        failed = [f for f in self.extra.running if f.recorder.error]
        for f in failed:
            log.warning("leaf record: %s stopped: %s", f.source.id, f.recorder.error)
            f.stop()
        main_now = int(getattr(self.main, "dropped", 0) or 0)
        main_lost = main_now > self._main_dropped
        self._main_dropped = main_now
        stream_lost = False
        if stream_dropped is not None:
            stream_lost = self._stream_dropped is not None and stream_dropped > self._stream_dropped
            self._stream_dropped = stream_dropped
        running = self.extra.running
        if (main_lost or stream_lost) and running:
            why = "the recording was losing frames" if main_lost else "the stream was losing frames"
            for f in reversed(running):
                f.stop()
            log.warning("leaf record: %d file%s stopped to make room (%s)", len(running),
                        "" if len(running) == 1 else "s", why)
            return [f.name for f in running], why
        if failed:
            return [f.name for f in failed], "its encoder stopped"
        return [], ""

    def stop(self) -> None:
        try:
            self.extra.stop()
        finally:
            self.main.stop()
