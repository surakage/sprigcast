"""While live to several places: say once when this PC can't make every frame for them (report SC-QEEB52).

Mikedog151's 4 GB PC streamed to Twitch, Kick and YouTube on one encoder: from his bloom switch at 5:28 the CPU sat
at 98-100% and 5-13% of frames were never made, for 25 minutes, until he turned two places off. Auto-pilot only
lowers the bitrate when the network backs up, so nothing stepped down, and "Your PC is busy... Optimize" said
nothing about the places. KeepUpWatch reads the frames each place's encoder never made (LiveClock.frames_short)
and says it once, with what helps. It never changes a live stream by itself: the streamer picks.
"""

from __future__ import annotations

import time
from collections import deque

from sprigcast.core.systems import MACHINE

WINDOW_S = 60.0  # frames short are looked at over this long
SHORT_SHARE = 0.05  # this share of the frames due, never made, over WINDOW_S: said
BUSY_PCT = 80.0  # and the whole computer this busy on average (a slow camera alone isn't the PC's fault)
SAY_EVERY_S = 1200.0  # said again at most this often, while it goes on


def _encoder(streamer) -> int:
    """The encoder a place is fed by: its shared encoder, else itself."""
    return id(getattr(streamer, "shared", None) or streamer)


class KeepUpWatch:
    """feed() every couple of seconds while live; it returns the words to show when it's time, else None."""

    def __init__(self, clock=time.monotonic):
        self._clock = clock
        self._seen: deque[tuple[float, int, float, float | None]] = deque()  # (when, short, due, cpu)
        self._said = float("-inf")

    def reset(self) -> None:
        self._seen.clear()
        self._said = float("-inf")

    def feed(self, streamers, cpu: float | None) -> tuple[str, str] | None:
        """streamers: (canvas id, streamer) of every place on now. (title, detail) when it's time to say it."""
        now = self._clock()
        live = [(canvas, st) for canvas, st in streamers if getattr(st, "connected", False)]
        if len(live) < 2:
            self._seen.clear()
            return None
        # Per encoder, the place it fed best: a place whose own network fell behind doesn't count against the PC
        best: dict[int, tuple[int, float]] = {}
        for _canvas, st in live:
            if not hasattr(st, "frames_short") or not hasattr(st, "live_seconds"):
                continue  # a place without a live clock: left out
            short = int(st.frames_short())
            due = float(st.live_seconds()) * float(getattr(st, "fps", 0) or 0)
            key = _encoder(st)
            if key not in best or short < best[key][0]:
                best[key] = (short, due)
        if not best:
            return None
        self._seen.append((now, sum(s for s, _d in best.values()), sum(d for _s, d in best.values()), cpu))
        while self._seen and now - self._seen[0][0] > WINDOW_S:
            self._seen.popleft()
        first, last = self._seen[0], self._seen[-1]
        if last[0] - first[0] < WINDOW_S * 0.9 or now - self._said < SAY_EVERY_S:
            return None
        due = last[2] - first[2]
        share = (last[1] - first[1]) / due if due > 0 else 0.0
        cpus = [c for *_rest, c in self._seen if c is not None]
        if share < SHORT_SHARE or not cpus or sum(cpus) / len(cpus) < BUSY_PCT:
            return None
        self._said = now
        return words(len(live), share, encoders_split(live))


def encoders_split(live) -> bool:
    """More stream encoders than canvases: places on one canvas that could share an encoder each run their own."""
    canvases = {canvas for canvas, _st in live}
    return len({_encoder(st) for _canvas, st in live}) > len(canvases)


def words(places: int, share: float, split: bool) -> tuple[str, str]:
    """(title, detail) for the note, in the streamer's language."""
    from sprigcast.core.lang import tr

    title = tr("This {machine} can't keep up with {count} places", machine=MACHINE, count=places)
    percent = max(1, round(share * 100))
    if split:
        detail = tr("About {percent}% of frames aren't being made. Giving your places the same size and frame rate "
                    "lets them share one encoder, or turn one off for now.", percent=percent)
    else:
        detail = tr("About {percent}% of frames aren't being made. Turning a place off gives it room, and Optimize "
                    "can pick lighter settings for your next stream.", percent=percent)
    return title, detail
