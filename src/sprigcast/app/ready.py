"""One answer to "is my mic working?", for Garden check and Stream doctor alike.

Dew's app sweep (2026-12-08, #25): Garden check said "Mic heard" and Stream doctor, two minutes later, said the mic
"heard nothing". Each had its own rule: Garden check counted any sound in the last two minutes, the doctor only the
few seconds it listened (a streamer not talking then got "check it's the right device"). Both ask this module now,
with the same evidence, so they can't disagree.
"""

from __future__ import annotations

from collections.abc import Iterable

HEARD_DB = -50.0  # a sound's level (RMS, dBFS) above the hiss: something was heard
QUIET_S = 120.0  # a mic not heard for this long is quiet
LISTEN_PEAK_DB = -50.0  # the doctor's few seconds: a peak above this is the mic hearing something

HEARD, MUTED, QUIET = "heard", "muted", "quiet"


def mics(sources: Iterable) -> list:
    """The mics among sources: audio inputs that aren't a capture card's own sound (that's the game, not a mic)."""
    return [s for s in sources if s.kind == "audio_input" and not s.settings.get("capture_of")]


def note_levels(heard_at: dict[str, float], levels: dict[str, tuple[float, float]], now: float) -> None:
    """Each engine level reading: (peak, rms) per source. A source above the hiss is heard now."""
    for source_id, (_peak, rms) in levels.items():
        if rms > HEARD_DB:
            heard_at[source_id] = now


def mic_state(source, heard_at: dict[str, float], now: float, loudest: dict[str, float] | None = None) -> str:
    """HEARD, MUTED or QUIET for one mic: muted in the mixer; heard in the last two minutes or while the doctor
    listened; or neither."""
    if source.settings.get("muted"):
        return MUTED
    if now - heard_at.get(source.id, float("-inf")) < QUIET_S:
        return HEARD
    peak = (loudest or {}).get(source.id)
    if peak is not None and peak >= LISTEN_PEAK_DB:
        return HEARD
    return QUIET


def mic_states(sources: Iterable, heard_at: dict[str, float], now: float,
               loudest: dict[str, float] | None = None) -> list[tuple[object, str]]:
    """(mic, state) for every mic in sources."""
    return [(s, mic_state(s, heard_at, now, loudest)) for s in mics(sources)]
