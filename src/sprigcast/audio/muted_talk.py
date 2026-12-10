""""You're muted": a muted mic that hears you talk for a few seconds says so (upgrade list Q1, user 2026-12-09).

While live or recording, each muted voice sound (mics, a phone's mic: mixer.is_voice) is heard before its filters
and volume through peek.py, the way the Filters window hears it. Nothing is watched while unmuted, off air, or for
a sound that isn't a voice, so it costs nothing then. Speech is judged plainly: 50 ms pieces louder than the room
(the quietest tenth of the last 10 s, plus MARGIN_DB) and above FLOOR_DB, for most of TALK_S seconds, in several
separate stretches (words). A fan or a hum sets the room's own level and doesn't count, nor does a fan switching
off (one stretch); clapping once doesn't last long enough.
"""

from __future__ import annotations

import math
import threading
import time
from collections import deque

import numpy as np

from sprigcast.audio import peek

PIECE = 2400  # samples in a 50 ms piece at 48 kHz (short enough to see the gaps between words)
TALK_S = 3.0  # this long of talking
SHARE = 0.4  # of the pieces in TALK_S louder than the room
FLOOR_DB = -45.0  # quieter than this is never talking (raw mic, before gain)
MARGIN_DB = 12.0  # over the room's own level
ROOM_S = 10.0  # the room's level is the quietest tenth of this long
STARTS = 3  # loud stretches that start within TALK_S: words, not one long noise
AGAIN_S = 60.0  # said at most this often for one mic while it stays muted


class Ear:
    """One muted mic: feed() it raw blocks on the mixer's thread; talking() says (once per spell) it heard speech."""

    def __init__(self, clock=time.monotonic):
        self._clock = clock
        self._left = np.zeros(0, dtype=np.float32)
        self._pieces: deque[float] = deque(maxlen=int(ROOM_S * 20))  # each piece's level, dB
        self._lock = threading.Lock()
        self._heard_at: float | None = None
        self.said_at = float("-inf")

    def feed(self, block: np.ndarray) -> None:
        mono = np.asarray(block, dtype=np.float32)
        if mono.ndim == 2:
            mono = mono.mean(axis=1)
        data = np.concatenate([self._left, mono]) if self._left.size else mono
        whole = len(data) - len(data) % PIECE
        self._left = data[whole:].copy()
        if not whole:
            return
        rms = np.sqrt(np.mean(np.square(data[:whole].reshape(-1, PIECE)), axis=1))
        with self._lock:
            for value in rms:
                self._pieces.append(20 * math.log10(max(float(value), 1e-9)))
            if self._speaking():
                self._heard_at = self._clock()

    def _speaking(self) -> bool:
        need = int(TALK_S * 20)
        if len(self._pieces) < need:
            return False
        levels = list(self._pieces)
        room = sorted(levels)[len(levels) // 10]
        bar = max(FLOOR_DB, room + MARGIN_DB)
        recent = levels[-need:]
        above = [level > bar for level in recent]
        starts = sum(1 for before, now in zip(above, above[1:]) if now and not before)
        # Talking comes and goes with words; a fan switching off leaves one long loud stretch and no starts.
        return sum(above) >= SHARE * need and starts >= STARTS

    def talking(self) -> bool:
        """True once when it heard talking since the last time it said so (and AGAIN_S has passed)."""
        with self._lock:
            heard, self._heard_at = self._heard_at, None
        now = self._clock()
        if heard is None or now - self.said_at < AGAIN_S:
            return False
        self.said_at = now
        return True


class MutedTalk:
    """Which muted voices to listen to, kept in step by sync() (the window calls it about twice a second)."""

    def __init__(self, add=peek.add, remove=peek.remove):
        self._add, self._remove = add, remove
        self.ears: dict[str, Ear] = {}
        self._fns: dict[str, object] = {}

    def sync(self, sources, on_air: bool) -> list[str]:
        """sources: the garden's sounds. Returns the names of muted voices that heard talking just now."""
        from sprigcast.audio.mixer import is_voice

        wanted = {}
        if on_air:
            for source in sources:
                settings = getattr(source, "settings", None) or {}
                if settings.get("muted") and is_voice(source) and not settings.get("muted_talk_off"):
                    wanted[source.id] = getattr(source, "name", None) or source.id
        for sid in [s for s in self.ears if s not in wanted]:
            self._remove(sid, self._fns.pop(sid))
            del self.ears[sid]
        for sid in wanted:
            if sid not in self.ears:
                ear = self.ears[sid] = Ear()
                self._fns[sid] = ear.feed
                self._add(sid, ear.feed)
        return [wanted[sid] for sid, ear in self.ears.items() if ear.talking()]

    def stop(self) -> None:
        for sid, fn in self._fns.items():
            self._remove(sid, fn)
        self.ears.clear()
        self._fns.clear()
