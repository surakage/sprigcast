"""What every sound's settings mean in the mix, for the engine's mixer (audio/native_mixer.py) and the windows: its
volume, whether it's a voice, and which tracks it goes to. The mix itself is the engine's (native/core/src/mixer.cpp).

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
  silent while it's held ("mute"); letting go counts release_ms later.
- Sound per bloom: sources in bloom_out (picked to play only in blooms that aren't on air) fade out
  over BLOOM_FADE_S, and fade back in when one of their blooms goes on air.
"""

from __future__ import annotations

import logging
import math
import re
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np


log = logging.getLogger(__name__)

BLOCK = 1024
FLOOR_DB = -60.0
LEVELS_EVERY = 3  # blocks between level reports (about 15 per second)
BLOOM_FADE_S = 0.25  # a sound fading out or in as its blooms go off or on air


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


def levels(block: np.ndarray, gain: float = 1.0) -> tuple[float, float]:
    """(peak dBFS, RMS dBFS) of a block, as if multiplied by gain (without making that copy)."""
    if not len(block):
        return FLOOR_DB, FLOOR_DB
    peak = max(float(block.max()), -float(block.min()))
    rms = math.sqrt(float(np.vdot(block, block)) / block.size)
    return to_db(peak * gain), to_db(rms * gain)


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


class NoMixer:
    """Stands in where the engine's sound library isn't there (make_mixer): it keeps what it's told and mixes nothing."""

    native = False
    duck_gain = 1.0

    def __init__(self, report: Callable[[dict[str, tuple[float, float]]], None]):
        self.report = report
        self._sources: list = []
        self._taps: list[tuple[Callable, tuple[str, ...]]] = []
        self._monitor_taps: list[Callable] = []
        self.ducking = Ducking()
        self.clean_out: frozenset[str] = frozenset()
        self.bloom_out: frozenset[str] = frozenset()
        self.followed: frozenset[str] = frozenset()

    def set_sources(self, sources: list) -> None:
        self._sources = [s for s in sources if hasattr(s, "read_block")]

    def set_ducking(self, ducking: Ducking) -> None:
        self.ducking = ducking

    def add_tap(self, callback: Callable, tracks: tuple[str, ...] = ("stream",)) -> None:
        self._taps = [*self._taps, (callback, tuple(tracks))]

    def remove_tap(self, callback: Callable) -> None:
        self._taps = [t for t in self._taps if t[0] != callback]

    def add_monitor_tap(self, callback: Callable) -> None:
        self._monitor_taps = [*self._monitor_taps, callback]

    def remove_monitor_tap(self, callback: Callable) -> None:
        self._monitor_taps = [t for t in self._monitor_taps if t != callback]

    def same_mix(self, a: str, b: str) -> bool:
        return True

    def _nothing(self, *_args, **_kw) -> None:
        pass

    add_extra = remove_extra = set_push = push_key = start = stop = _nothing
