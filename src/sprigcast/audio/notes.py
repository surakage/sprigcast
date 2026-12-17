"""What the sound side tells the streamer, and which sounds were heard lately.

The mixer runs on its own thread and the window can't be reached from there: a heads-up goes in a small queue the
window empties each time sources report (app/main_window.py shows it as a note), and the mixer marks the last time
each sound was heard so a sound's thread (Audio Split's desktop sound, sources/audio.py) can ask without the
mixer.
"""

from __future__ import annotations

import threading
import time

HEARD_DB = -50.0  # a sound peaking above this counts as heard (the levels line names sounds above -60 dB)

_lock = threading.Lock()
_queue: list[tuple[str, str, str]] = []  # (title, detail, the microphone a "Clean up" click fixes or "")
_heard: dict[str, float] = {}  # sound id -> monotonic time it was last heard


def say(title: str, detail: str = "", mic: str = "") -> None:
    """A heads-up for the streamer (shown over the window). The same one twice in a row is said once. mic: a sound
    id whose note offers one-click Clean up (audio/mic_fix.py)."""
    with _lock:
        if (title, detail, mic) not in _queue:
            _queue.append((title, detail, mic))


def take() -> list[tuple[str, str, str]]:
    """The heads-ups waiting, oldest first (the window's thread)."""
    with _lock:
        out, _queue[:] = list(_queue), []
    return out


def levels(meters: dict[str, tuple[float, float]], now: float | None = None) -> None:
    """The mixer's meters this block (peak dB, rms dB): the sounds above HEARD_DB were heard now."""
    now = time.monotonic() if now is None else now
    for sid, (peak, _rms) in meters.items():
        if peak > HEARD_DB:
            _heard[sid] = now


def silent_for(sid: str, now: float | None = None) -> float:
    """Seconds since this sound was last heard; since SprigCast started for one never heard."""
    now = time.monotonic() if now is None else now
    return now - _heard.get(sid, _STARTED)


def heard_within(sid: str, seconds: float, now: float | None = None) -> bool:
    """Whether this sound was really heard in the last `seconds` (never heard: False)."""
    now = time.monotonic() if now is None else now
    at = _heard.get(sid)
    return at is not None and now - at < seconds


def forget() -> None:
    """Tests: nothing heard, nothing to say."""
    with _lock:
        _queue.clear()
    _heard.clear()


_STARTED = time.monotonic()
