"""Mixes every audio source into one 48 kHz stereo track and measures levels.

Runs on its own thread, one 1024-sample block (about 21 ms) at a time, paced by the clock.
Every mixed block is handed to each tap (recordings and streams).

Two extras on top of the plain mix:

- Ducking: while a voice source (your mic) is above a threshold, every other source glides down
  by a set amount, and glides back up a moment after you stop talking.
- Monitoring: sources marked "monitor" are also summed into a second mix for your speakers. That
  mix never reaches the stream; the stream always gets every unmuted source.
- Named tracks: each source goes to some of "stream", "recording", "voice" and "clips" (its
  "tracks" setting; by default everything goes to stream, recording and clips, and voices also
  to the voice track), plus "vod" (VOD-safe: everything recorded except music) and "track4" and
  "track5" (your own picks); see source_tracks. Only the tracks some output asks for are mixed.
- Source record's "clean" track: the recording track less the sources in clean_out.
- Push to talk (set_push / push_key): one sound (your mic) is heard only while a key is held ("talk"), or is
  silent while it's held ("mute"); letting go counts release_ms later. The engine's mixer does the same.
- Sound per bloom: sources in bloom_out (picked to play only in blooms that aren't on air) fade out
  over BLOOM_FADE_S, and fade back in when one of their blooms goes on air.
"""

from __future__ import annotations

import logging
import math
import re
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

from sprigcast.audio import listen, notes, peek
from sprigcast.core.filters import SOUND_LEVELS
from sprigcast.sources.audio import SAMPLE_RATE

log = logging.getLogger(__name__)

BLOCK = 1024
FLOOR_DB = -60.0
LEVELS_EVERY = 3  # blocks between level reports (about 15 per second)
BLOOM_FADE_S = 0.25  # a sound fading out or in as its blooms go off or on air
SAY_AGAIN_S = 60.0  # the same problem with one sound (or one output) is logged at most this often


def source_gain(source) -> float:
    """A sound's level for the mix. A plugin's sound with no `gain` of its own (Alerts, Text to Speech: they set their
    own level inside read_block) plays at its fader (volume_db), unless muted. V1 build 8: Alerts had no `gain`, the mixer logged an
    error each minute and played it at nothing."""
    if not hasattr(source, "gain"):  # its fader (volume_db) still counts (Alder 12-29: TTS at -20 dB played at 1.0)
        settings = getattr(source, "settings", None) or {}
        if settings.get("muted"):
            return 0.0
        try:
            return float(10 ** (float(settings.get("volume_db", 0.0) or 0.0) / 20))
        except (TypeError, ValueError):
            return 1.0
    return float(source.gain)


def to_db(value: float) -> float:
    return FLOOR_DB if value <= 10 ** (FLOOR_DB / 20) else max(FLOOR_DB, 20 * math.log10(value))


def _asleep_silent(source) -> bool:
    """Put to sleep by the engine (not on screen) and so making no sound: skipped by the mix. A web page kept
    running can still play while hidden, so pages are always read."""
    return bool(getattr(source, "asleep", False)) and getattr(source, "kind", "") != "browser"


def levels(block: np.ndarray, gain: float = 1.0) -> tuple[float, float]:
    """(peak dBFS, RMS dBFS) of a block, as if multiplied by gain (without making that copy)."""
    if not len(block):
        return FLOOR_DB, FLOOR_DB
    peak = max(float(block.max()), -float(block.min()))
    rms = math.sqrt(float(np.vdot(block, block)) / block.size)
    return to_db(peak * gain), to_db(rms * gain)


def mix(blocks: list[tuple[np.ndarray, float]]) -> np.ndarray:
    """Sum (block, gain) pairs and clip to [-1, 1]."""
    out = np.zeros((BLOCK, 2), dtype=np.float32)
    for block, gain in blocks:
        if gain:
            out += block * gain
    np.clip(out, -1.0, 1.0, out=out)
    return out


@dataclass(frozen=True)
class Ducking:
    """How other sources make room for your voice."""

    enabled: bool = False
    amount_db: float = -14.0  # how far the others go down while you talk
    threshold_db: float = -38.0  # voice level (RMS dBFS, after volume) that counts as talking
    attack_ms: float = 250.0  # how quickly the others fade down
    release_ms: float = 900.0  # how quickly they come back up
    hold_ms: float = 400.0  # how long to wait after you stop before coming back up (no pumping between words)


def is_music_mode(source) -> bool:
    """Music Mode (M1, user 2026-12-09): one switch on a sound for music. It stays stereo (its Mono is ignored),
    skips the filters made for speech (core/filters.MUSIC_SKIPS), never leads ducking, and recordings carry its
    sound at 320 kbps."""
    return bool((getattr(source, "settings", {}) or {}).get("music_mode"))


def is_mono(source_or_settings) -> bool:
    settings = source_or_settings if isinstance(source_or_settings, dict) else \
        (getattr(source_or_settings, "settings", {}) or {})
    return bool(settings.get("mono")) and not settings.get("music_mode")


def is_voice(source) -> bool:
    """Whether a source leads ducking: mics do unless switched off ("duck_voice": False). A sound in Music Mode
    never does (an instrument on a mic input would duck the game under the music)."""
    settings = getattr(source, "settings", {}) or {}
    if settings.get("music_mode"):
        return False
    kind = getattr(source, "kind", "")
    # A Phone Camera's sound is the phone's mic: a voice too, even one added before new ones were marked so
    # (26r, 2026-11-26: the recording's voice track, named "Mic", stayed silent with only the phone's mic).
    return bool(settings.get("duck_voice", kind == "audio_input" or (kind == "browser" and bool(settings.get("phone")))))


def is_duck_kept(source) -> bool:
    """A sound Ducking leaves alone ("duck_keep": True, Tools > Sound > Ducking): it doesn't lead ducking and is
    never turned down. Missing = goes down under a voice like every other non-voice sound, as before. A voice
    wins (it is never ducked anyway)."""
    return bool((getattr(source, "settings", {}) or {}).get("duck_keep")) and not is_voice(source)


def is_monitored(source) -> bool:
    """True for "me + stream" and "just me" (monitor: True or "only")."""
    return bool((getattr(source, "settings", {}) or {}).get("monitor", False))


TRACKS = ("stream", "recording", "vod", "voice", "clips", "track4", "track5")
MAIN_TRACKS = ("stream", "recording", "clips")
_MUSIC = re.compile(r"music|spotify|song|pretzel|playlist|radio", re.IGNORECASE)


def is_music(source) -> bool:
    """Music by its Sound group ("Music"), or for a sound never put in a group, by its name."""
    settings = getattr(source, "settings", {}) or {}
    group = settings.get("group")
    if group:
        return group == "Music"
    if settings.get("preset") == "music":  # the Music sound by type (sources/app_audio.py)
        return True
    return getattr(source, "kind", "") != "audio_input" and bool(_MUSIC.search(getattr(source, "name", "") or ""))


def source_tracks(source) -> tuple[str, ...]:
    """The named tracks a source goes to. A "just me" source goes to none.

    "stream", "recording", "voice" and "clips" come from its "tracks" setting (by default stream +
    recording + clips, + voice for a voice). On top of that, recording tracks 2, 4 and 5:
    - "vod" (VOD-safe): everything in "recording" except sounds kept out ("vod": False; music by default),
    - "track4" and "track5": only sounds put there ("track4": True / "track5": True).
    """
    if is_monitor_only(source):
        return ()
    settings = getattr(source, "settings", {}) or {}
    chosen = settings.get("tracks")
    if chosen is None:
        base = (*MAIN_TRACKS, "voice") if is_voice(source) else MAIN_TRACKS
    else:
        base = tuple(t for t in TRACKS if t in chosen and t not in EXTRA_TRACKS)
    extra = []
    if "recording" in base and settings.get("vod", not is_music(source)):
        extra.append("vod")
    extra += [t for t in ("track4", "track5") if settings.get(t)]
    return tuple(t for t in TRACKS if t in base or t in extra)


def planned_tracks(source) -> tuple[str, ...]:
    """The tracks a sound goes to once it's no longer "Just me": what source_tracks gives, as if it weren't.
    Shown while it's Just me, so switching back keeps them (PC 2026-11-20: Just me → Stream saved no tracks)."""
    settings = dict(getattr(source, "settings", {}) or {})
    if settings.get("monitor") != "only":
        return source_tracks(source)
    settings["monitor"] = False
    from types import SimpleNamespace

    return source_tracks(SimpleNamespace(id=getattr(source, "id", None), kind=getattr(source, "kind", ""),
                                         name=getattr(source, "name", ""), settings=settings))


EXTRA_TRACKS = ("vod", "track4", "track5")  # set by their own switches, never by the "tracks" list


def is_monitor_only(source) -> bool:
    """'Just me': on your speakers, never in the stream or recordings."""
    return (getattr(source, "settings", {}) or {}).get("monitor") == "only"


MONITOR_DB_RANGE = (-60.0, 12.0)  # headphone volume (App Split): -60 dB is silent


def monitor_db(source) -> float:
    """Headphone volume in dB on top of the stream volume (settings "monitor_db", 0 = the same). App Split's own
    headphone slider: the stream keeps its level while you hear a strip louder or quieter."""
    try:
        value = float((getattr(source, "settings", {}) or {}).get("monitor_db", 0.0) or 0.0)
    except (TypeError, ValueError):
        return 0.0
    low, high = MONITOR_DB_RANGE
    return 0.0 if math.isnan(value) else min(high, max(low, value))


def monitor_gain(source) -> float:
    """monitor_db as a multiplier for the monitor mix (0 at the bottom of the range)."""
    db = monitor_db(source)
    return 0.0 if db <= MONITOR_DB_RANGE[0] else 1.0 if db == 0.0 else 10 ** (db / 20)


MAX_DELAY_MS = 2000


def shape(block: np.ndarray, settings: dict, pending: dict, key: str) -> np.ndarray:
    """Per-source mono, left/right balance and delay (sync offset), after the filters.

    settings: "mono" (bool), "balance" (-1 left .. 0 centre .. 1 right), "delay_ms" (0..2000).
    pending[key] holds the delayed samples between blocks."""
    if is_mono(settings):
        both = block.mean(axis=1, keepdims=True)
        block = np.repeat(both, 2, axis=1)
    balance = max(-1.0, min(1.0, float(settings.get("balance", 0.0) or 0.0)))
    if balance:
        block = block * np.array([min(1.0, 1.0 - balance), min(1.0, 1.0 + balance)], dtype=np.float32)
    delay = int(max(0, min(MAX_DELAY_MS, int(settings.get("delay_ms", 0) or 0))) * SAMPLE_RATE / 1000)
    if delay:
        held = pending.get(key)
        if held is None or len(held) != delay:
            held = np.zeros((delay, 2), dtype=np.float32)  # a new delay starts with silence
        joined = np.concatenate([held, block.astype(np.float32, copy=False)])
        block, pending[key] = joined[: len(block)], joined[len(block):]
    else:
        pending.pop(key, None)
    return block


class Mixer:
    def __init__(self, report: Callable[[dict[str, tuple[float, float]]], None]):
        self.report = report
        self.ducking = Ducking()
        self.duck_gain = 1.0  # current gain on non-voice sources, 1.0 = not ducked
        self._hold_left = 0.0
        self._monitor_taps: list[Callable[[np.ndarray], None]] = []
        self._taps: list[tuple[Callable, tuple[str, ...]]] = []  # (callback, tracks it wants)
        self._sources: list = []
        self._extras: list = []  # short-lived sounds that are not sources, like a stinger clip
        self._delays: dict[str, np.ndarray] = {}
        # Source record: its "clean" track is the "recording" track without these sources' sound.
        self.clean_out: frozenset[str] = frozenset()
        # Sound per bloom: these sources are quiet in the blooms on air now (the engine sets it).
        self.bloom_out: frozenset[str] = frozenset()
        self._bloom_gates: dict[str, float] = {}
        self._push_source, self._push_mode = "", "off"  # push to talk: the sound it holds, and "talk" / "mute"
        self._push_release, self._push_down, self._push_hold = 0, False, 0  # blocks; key held; blocks left
        self._push_gain = 1.0
        # Sounds some Ducking filter follows: their levels go to SOUND_LEVELS (the engine sets it).
        self.followed: frozenset[str] = frozenset()  # source id -> gain now, while fading or quiet
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="sprigcast-audio", daemon=True)
        # One sound (or one output) failing is silent (or skipped) for that block only: the mix, the other
        # sounds and every other output carry on, and this thread never ends over it. what -> last said.
        self._said: dict[str, tuple[str, float]] = {}

    def _problem(self, what: str, exc: Exception) -> None:
        """Log a problem once, and again only if it changes or SAY_AGAIN_S passed (never every block)."""
        problem = f"{type(exc).__name__}: {exc}"
        now = time.monotonic()
        said = self._said.get(what)
        if said is None or said[0] != problem or now - said[1] >= SAY_AGAIN_S:
            self._said[what] = (problem, now)
            log.error("sound: %s failed: %s", what, problem, exc_info=exc)

    def _read(self, source) -> np.ndarray:
        """The source's next block, or silence if it fails or hands back something that isn't one."""
        try:
            block = source.read_block(BLOCK)
            if getattr(block, "shape", None) != (BLOCK, 2):
                block = np.asarray(block, dtype=np.float32).reshape(BLOCK, 2)
            elif block.dtype != np.float32:
                block = block.astype(np.float32)
            return block
        except Exception as exc:
            self._problem(f"source {getattr(source, 'id', '?')}", exc)
            return np.zeros((BLOCK, 2), dtype=np.float32)

    def set_sources(self, sources: list) -> None:
        """Called by the engine whenever sources change. Only sources with read_block() are mixed."""
        with self._lock:
            self._sources = [s for s in sources if hasattr(s, "read_block")]

    def add_extra(self, player) -> None:
        """Mix something with read_block(), gain, id and settings (a stinger clip) until remove_extra()."""
        with self._lock:
            if player not in self._extras:
                self._extras = [*self._extras, player]

    def remove_extra(self, player) -> None:
        with self._lock:
            self._extras = [p for p in self._extras if p is not player]

    def same_mix(self, a: str, b: str) -> bool:
        """Whether tracks a and b hear exactly the same sounds now (every source goes to both or neither): then
        one encoder's sound serves both (clips kept in the stream's encoder, output/shared.py SharedReplay)."""
        with self._lock:
            sources = self._sources + self._extras
        for source in sources:
            tracks = source_tracks(source)
            if (a in tracks) != (b in tracks):
                return False
        return True

    def add_tap(self, callback: Callable, tracks: tuple[str, ...] = ("stream",)) -> None:
        """Hand every mixed block, float32 (BLOCK, 2), to callback on the mixer thread. It must not block.

        With one track the callback gets that track's block; with several, a tuple of blocks in order."""
        with self._lock:
            self._taps = [*self._taps, (callback, tuple(tracks))]

    def remove_tap(self, callback: Callable) -> None:
        with self._lock:
            self._taps = [t for t in self._taps if t[0] != callback]

    def set_ducking(self, ducking: Ducking) -> None:
        self.ducking = ducking

    def add_monitor_tap(self, callback: Callable[[np.ndarray], None]) -> None:
        """Hand the monitor mix (monitored sources only) to callback on the mixer thread."""
        with self._lock:
            self._monitor_taps = [*self._monitor_taps, callback]

    def remove_monitor_tap(self, callback: Callable[[np.ndarray], None]) -> None:
        with self._lock:
            self._monitor_taps = [t for t in self._monitor_taps if t != callback]

    def set_push(self, source_id: str, mode: str, release_ms: int) -> None:
        """Push to talk on one sound: mode "talk", "mute" or "off" (or no source)."""
        mode = mode if source_id and mode in ("talk", "mute") else "off"
        changed = (source_id, mode) != (self._push_source, self._push_mode)
        self._push_source, self._push_mode = (source_id if mode != "off" else ""), mode
        ms = max(0, min(2000, int(release_ms)))
        self._push_release = (ms * SAMPLE_RATE // 1000 + BLOCK - 1) // BLOCK
        if changed:
            self._push_hold = 0
            self._push_gain = self._push_target()

    def push_key(self, down: bool) -> None:
        """The push-to-talk key went down or up (from whatever hears the keyboard; any thread)."""
        was, self._push_down = self._push_down, bool(down)
        if was and not self._push_down:
            self._push_hold = self._push_release
        if self._push_down:
            self._push_hold = 0

    def _push_target(self) -> float:
        held = self._push_down or self._push_hold > 0
        return 1.0 if (self._push_mode == "talk") == held else 0.0

    def _push_gate(self) -> np.ndarray | float:
        target, start = self._push_target(), self._push_gain
        self._push_gain = target
        if start == target:
            return target
        return np.linspace(start, target, BLOCK, dtype=np.float32)[:, None]

    def _bloom_gate(self, source_id: str) -> np.ndarray | float:
        """This block's gain for a sound per bloom: 1.0 normally, 0.0 while quiet, a ramp while fading."""
        target = 0.0 if source_id in self.bloom_out else 1.0
        start = self._bloom_gates.get(source_id, 1.0)
        if start == target:
            if target == 1.0:
                self._bloom_gates.pop(source_id, None)
            return target
        step = BLOCK / SAMPLE_RATE / BLOOM_FADE_S
        end = min(target, start + step) if target > start else max(target, start - step)
        self._bloom_gates[source_id] = end
        return np.linspace(start, end, BLOCK, dtype=np.float32)[:, None]

    def _duck_ramp(self, voice_db: float) -> np.ndarray | float:
        """Per-sample gain for non-voice sources this block: a glide from the last gain toward the target."""
        d = self.ducking
        block_s = BLOCK / SAMPLE_RATE
        if d.enabled and voice_db > d.threshold_db:
            self._hold_left = d.hold_ms / 1000
        else:
            self._hold_left = max(0.0, self._hold_left - block_s)
        talking = d.enabled and self._hold_left > 0
        target = 10 ** (d.amount_db / 20) if talking else 1.0
        start = self.duck_gain
        if abs(target - start) < 1e-4:
            self.duck_gain = target
            return target
        tau = (d.attack_ms if target < start else d.release_ms) / 1000
        end = start + (target - start) * (1 - math.exp(-block_s / max(tau, 1e-3)))
        self.duck_gain = end
        return np.linspace(start, end, BLOCK, dtype=np.float32)[:, None]

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(timeout=2)

    def tick(self, measure: bool = True) -> np.ndarray:
        """Mix one block. Returns it and, when measure, collects per-source levels (after gain and ducking).

        Meters are reported every LEVELS_EVERY blocks, so the blocks in between skip measuring them.
        """
        with self._lock:
            sources, taps, monitor_taps = self._sources + self._extras, self._taps, self._monitor_taps
        processed, meters = [], {}
        if not self._push_down and self._push_hold > 0:
            self._push_hold -= 1  # a let-go waits out its delay block by block
        listened = self.followed
        heard = listen.LISTENERS  # plugins hearing a sound (the audio visualizer); usually empty
        voice_db = FLOOR_DB
        for source in sources:
            if _asleep_silent(source):
                if measure:  # off screen: nothing to read, mix or measure (40 sleeping plugin leaves cost ~5% CPU)
                    meters[source.id] = (FLOOR_DB, FLOOR_DB)
                continue
            block = self._read(source)
            watchers = peek.WATCHERS.get(source.id) if peek.WATCHERS else None
            if watchers:  # the Filters window hears it before its filters
                peek.hand(watchers, block)
            chain = getattr(source, "audio_chain", None)
            if chain is not None:
                try:
                    block = chain.process(block)
                except Exception:
                    log.exception("audio filters on %s failed; turning them off", source.id)
                    source.audio_chain = None
            settings = getattr(source, "settings", {}) or {}
            if is_mono(settings) or settings.get("balance") or settings.get("delay_ms") \
                    or source.id in self._delays:
                block = shape(block, settings, self._delays, source.id)
            gate = self._bloom_gate(source.id) if (self.bloom_out or self._bloom_gates) else 1.0
            if isinstance(gate, np.ndarray) or gate != 1.0:
                block = block * gate
            if self._push_mode != "off" and source.id == self._push_source:
                talk = self._push_gate()
                if isinstance(talk, np.ndarray) or talk != 1.0:
                    block = block * talk
            try:
                gain = source_gain(source)
            except Exception as exc:  # a plugin's sound: quiet this block rather than the whole mix
                self._problem(f"source {getattr(source, 'id', '?')} volume", exc)
                gain = 0.0
            if source.id in listened:  # a Ducking filter follows this sound
                SOUND_LEVELS[source.id] = float(np.max(np.abs(block))) * gain if gain and len(block) else 0.0
            if heard and source.id in heard:
                listen.hand(heard[source.id], block * np.float32(gain) if gain != 1.0 else block)
            voice = is_voice(source)
            if voice and gain:
                voice_db = max(voice_db, levels(block, gain)[1])
            processed.append((source, block, gain, voice or is_duck_kept(source)))
        duck = self._duck_ramp(voice_db)
        wanted = {"stream"}.union(*(tracks for _, tracks in taps))
        blocks: dict[str, list] = {track: [] for track in wanted}
        monitored = []
        for source, block, gain, unducked in processed:  # a voice, or a sound Ducking leaves alone
            if not unducked and not (isinstance(duck, float) and duck == 1.0):
                block = block * duck
            tracks = source_tracks(source)
            for track in tracks:
                if track in blocks:
                    blocks[track].append((block, gain))
            if "clean" in blocks and "recording" in tracks and source.id not in self.clean_out:
                blocks["clean"].append((block, gain))
            if measure:
                meters[source.id] = levels(block, gain) if gain else (FLOOR_DB, FLOOR_DB)
            if monitor_taps and gain and is_monitored(source):
                in_ears = gain * monitor_gain(source)  # App Split: its own headphone volume
                if in_ears:
                    monitored.append((block, in_ears))
        mixes, done = {}, {}
        for track, parts in blocks.items():  # tracks with the same sources share one mix
            key = tuple(id(b) for b, _ in parts)
            if key not in done:
                done[key] = mix(parts)
            mixes[track] = done[key]
        mixed = mixes["stream"]
        if heard and listen.MIX in heard:
            listen.hand(heard[listen.MIX], mixed)
        if measure:
            meters["master"] = levels(mixed)
            duck_db = to_db(self.duck_gain)
            meters["duck"] = (duck_db, duck_db)
            self._meters = meters
        for tap, tracks in taps:
            try:
                tap(mixes[tracks[0]] if len(tracks) == 1 else tuple(mixes[t] for t in tracks))
            except Exception as exc:  # one output's problem: the others still get this block
                self._problem(f"output {getattr(tap, '__qualname__', '?')}", exc)
        if monitor_taps:
            monitor_mix = mix(monitored)
            for tap in monitor_taps:
                try:
                    tap(monitor_mix)
                except Exception as exc:
                    self._problem("monitoring", exc)
        return mixed

    def _run(self) -> None:
        interval = BLOCK / SAMPLE_RATE
        next_at = time.perf_counter()
        count = 0
        while not self._stop.is_set():
            count += 1
            try:
                self.tick(measure=count % LEVELS_EVERY == 0)
                if count % LEVELS_EVERY == 0:
                    notes.levels(self._meters)
                    self.report(self._meters)
            except Exception as exc:  # never end the sound thread: the next block tries again
                self._problem("mixing", exc)
            next_at += interval
            delay = next_at - time.perf_counter()
            if delay > 0:
                self._stop.wait(delay)
            elif delay < -0.5:
                next_at = time.perf_counter()  # fell far behind (machine asleep): resync
