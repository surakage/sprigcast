"""Stream health: how the last stream went, kept so it can be read back without opening the logs.

While live, `SessionHealth` watches each destination (frames, drops, reconnects, auto-pilot), the
render loop (hitches: a second with more than one late frame) and SprigCast's memory. When the stream
ends it is saved to QSettings ("health/sessions", the last few streams) and Live's Health pop-up
shows it. `notice()` is the short line Live shows on the stage while a destination reconnects or
auto-pilot has lowered its bitrate.
"""

from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime

KEEP = 5  # streams remembered
SHORT_OUTAGE_S = 30  # a place back within this (each time it dropped) came back by itself: a note, not "Rough"
QUICK_COMEBACKS = 3  # more quick comebacks than this in one stream is rough all the same
DEEP_DIP = 0.75  # an auto-pilot dip under this share of the bitrate set is a bump; above it, nothing a viewer sees
KEY = "health/sessions"


@dataclass
class PlaceHealth:
    name: str
    frames: int = 0
    dropped: int = 0
    reconnects: int = 0
    lowest_kbps: int = 0  # auto-pilot's lowest bitrate; 0 when it never stepped down
    target_kbps: int = 0
    steps_down: int = 0
    lowered_s: int = 0  # seconds auto-pilot kept the bitrate under the set one (a softer picture)
    comebacks: int = -1  # times it came back live after dropping (`reconnects` counts every try); -1: not kept then
    stopped_after: int = 0  # seconds into the stream when it stopped for good; 0: it ran to the end
    offline_s: int = -1  # seconds it was down in all; -1: not kept then

    @property
    def quick_comeback(self) -> bool:
        """It lost its connection and came back by itself within moments, every time, and ran to the end: a 3 s
        YouTube blip with nothing dropped rated a whole 1 h stream "Rough" and "bumpy" in red (user, 2026-12-17)."""
        if not self.reconnects or self.stopped_after or self.comebacks < 1:
            return False
        if self.offline_s >= 0:
            return self.offline_s <= SHORT_OUTAGE_S * self.comebacks
        return self.reconnects <= 3 * self.comebacks  # kept before downtime was: a try or two each time

    @property
    def deep_dip(self) -> bool:
        """Auto-pilot took its bitrate down far enough to show: 4800 of 6000 kbps isn't (user's stream, 12-16)."""
        return bool(self.steps_down and self.lowest_kbps and self.target_kbps
                    and self.lowest_kbps < DEEP_DIP * self.target_kbps)

    @property
    def dropped_pct(self) -> float:
        return 100 * self.dropped / max(1, self.frames + self.dropped)


@dataclass
class HealthRecord:
    started: str  # local time, "2026-11-15 20:10"
    seconds: int = 0
    places: list[PlaceHealth] = field(default_factory=list)
    peak_mb: int = 0
    peak_all: bool = False  # peak_mb counts the helpers too (streams kept before build 19: the main program alone)
    hitches: int = 0  # seconds with a tenth or more of their frames late (HITCH_SHARE): a stutter viewers can see
    late_frames: int = 0

    @property
    def dropped(self) -> int:
        return sum(p.dropped for p in self.places)

    @property
    def reconnects(self) -> int:
        return sum(p.reconnects for p in self.places)

    @property
    def comebacks(self) -> int | None:
        """Times places came back live after dropping, or None for a stream kept before these were counted."""
        if any(p.comebacks < 0 for p in self.places):
            return None
        return sum(p.comebacks for p in self.places)

    def verdict(self) -> tuple[str, str]:
        """(level, one short line) for the top of the page."""
        # What happened, not a guess at why: dropped frames are as often the encoder or the PC as the connection.
        from sprigcast.core.lang import tr

        rough = [p for p in self.places if p.reconnects and not p.quick_comeback]
        quick = [p for p in self.places if p.quick_comeback]
        back = sum(p.comebacks for p in quick)
        if rough or back > QUICK_COMEBACKS:
            count = sum(max(1, p.comebacks) if p.comebacks >= 0 else p.reconnects for p in rough + quick)
            return "bad", (tr("Rough: a place lost its connection.") if count == 1 else
                           tr("Rough: places lost their connection {count} times.", count=count))
        lossy = [p for p in self.places if p.dropped_pct > 1]
        if lossy:
            worst = max(lossy, key=lambda p: p.dropped_pct)
            return "bad", tr("Rough: {name} dropped {pct}% of its frames.", name=worst.name,
                             pct=format(worst.dropped_pct, ".1f"))
        if quick:
            name = quick[0].name.split(" (")[0]
            return "warning", (tr("Mostly smooth: {name} reconnected by itself in moments.", name=name) if back == 1
                               else tr("Mostly smooth: places reconnected by themselves {count} times.", count=back))
        # Each "Mostly smooth" says what the bump was (user 2026-12-17: "make sure it is accurate, cause it is
        # misleading"): a vague "a few bumps" didn't say whether to look at the PC, the connection or nothing.
        if self.dropped:
            # The place's own share, not one spread over every place: TikTok lost 354 of its 211,472 (0.17%) and the
            # line said "under 0.1%" by counting Twitch's clean frames too (user's PC, build 18; user 2027-01-02:
            # "dont need misleading information"). Its row below says the same share.
            losing = [p for p in self.places if p.dropped]
            worst = max(losing, key=lambda p: p.dropped_pct)
            share = "under 0.1%" if worst.dropped_pct < 0.1 else f"{worst.dropped_pct:.1f}%"
            name = worst.name.split(" (")[0]
            if len(losing) == 1:
                return "warning", tr("Mostly smooth: {name} dropped {count} frames ({share}).", name=name,
                                     count=worst.dropped, share=share)
            return "warning", tr("Mostly smooth: places dropped {count} frames, {name} the most ({share}).",
                                 count=self.dropped, name=name, share=share)
        if self.stuttered:
            return "warning", tr("Mostly smooth: the picture stuttered in {count} seconds.", count=self.hitches)
        deep = [p for p in self.places if p.deep_dip]
        if deep:
            worst = min(deep, key=lambda p: p.lowest_kbps / max(1, p.target_kbps))
            return "warning", tr("Mostly smooth: auto-pilot lowered {name} to {low} of {target} kbps for a while.",
                                 name=worst.name.split(" (")[0], low=worst.lowest_kbps, target=worst.target_kbps)
        return "good", "Smooth all the way."

    @property
    def stuttered(self) -> bool:
        """More hitches than a viewer would notice: over one a minute on average (and over 3)."""
        return self.hitches > max(3, self.seconds // HITCH_EVERY_S)

    @property
    def lossy(self) -> bool:
        """A place lost over 1% of its frames: rough."""
        return any(p.dropped_pct > 1 for p in self.places)

    def quick_comebacks(self) -> int:
        """Times places came back by themselves within moments (PlaceHealth.quick_comeback)."""
        return sum(p.comebacks for p in self.places if p.quick_comeback)

    @classmethod
    def from_dict(cls, data: dict) -> HealthRecord:
        places = [PlaceHealth(**p) for p in data.get("places", [])]
        return cls(**{**data, "places": places})


# A hitch is a second with this share of its frames late or more: two late frames in 60 is nothing a viewer sees, and
# "Last stream: 499 PC hitches" with 0 frames dropped in 28 minutes told a streamer nothing to act on (Maple, build
# 14 Mac, 2026-12-15). More than one hitch a minute on average makes a stream "a few bumps".
HITCH_SHARE = 0.1
HITCH_EVERY_S = 60


class SessionHealth:
    """Watches one stream. Call tick() about once a second and render() with each render Stats."""

    def __init__(self, session, clock=time.monotonic, now: datetime | None = None, memory_mb=None):
        """memory_mb: SprigCast's memory with its helpers, now (0 or None when not read yet)."""
        self.session = session
        self.clock = clock
        self._started = clock()
        self.record = HealthRecord(started=f"{(now or datetime.now()):%Y-%m-%d %H:%M}")
        self._late_before: int | None = None
        self._memory_mb = memory_mb or _memory_mb
        self.record.peak_all = memory_mb is not None
        # Every place that was live at any time, in the order first seen: name -> [its streamer, its numbers now,
        # what earlier streamers of that name had counted]. The report listed only the places live at the end, so
        # three of five and 3,961 of 10,045 dropped frames were missing (user's stream, 2026-11-27).
        self._seen: dict[str, list] = {}
        self._down: dict[str, float] = {}  # name -> seconds it was down in all (PlaceHealth.offline_s)
        self._ticked = self._started

    def tick(self) -> None:
        now_s = self.clock()
        step, self._ticked = max(0.0, now_s - self._ticked), now_s
        self.record.seconds = int(now_s - self._started)
        live = set()
        for _, st in self.session.streamers:
            if not getattr(st, "connected", True) and int(getattr(st, "reconnects", 0)):
                self._down[st.name] = self._down.get(st.name, 0.0) + step  # (dropped, not just starting up)
            pilot = getattr(st, "autopilot", None)
            now = PlaceHealth(
                name=st.name, frames=int(getattr(st, "frames", 0)), dropped=int(getattr(st, "dropped", 0)),
                reconnects=int(getattr(st, "reconnects", 0)),
                lowest_kbps=pilot.lowest_kbps if pilot is not None and pilot.steps_down else 0,
                target_kbps=pilot.target_kbps if pilot is not None else int(getattr(st, "bitrate_kbps", 0) or 0),
                steps_down=pilot.steps_down if pilot is not None else 0,
                lowered_s=round(getattr(pilot, "lowered_s", 0.0)) if pilot is not None else 0,
                comebacks=int(getattr(st, "comebacks", 0)))
            live.add(st.name)
            entry = self._seen.get(st.name)
            if entry is None:
                self._seen[st.name] = [st, now, None]
            else:
                if entry[0] is not st:  # switched off and on again: a new streamer, counting from 0
                    entry[2] = _sum(entry[2], entry[1])
                    entry[0] = st
                entry[1] = now
        places = []
        for name, (_st, now, before) in self._seen.items():
            place = _sum(before, now)
            if name not in live:
                if not now.stopped_after:
                    now.stopped_after = max(1, self.record.seconds)
                place.stopped_after = now.stopped_after
            else:
                now.stopped_after = 0
            place.offline_s = round(self._down.get(name, 0.0))
            places.append(place)
        self.record.places = places
        mb = self._memory_mb()
        if mb:
            self.record.peak_mb = max(self.record.peak_mb, int(mb))

    def render(self, stats) -> None:
        """A render Stats event (about once a second): count late frames and hitches."""
        late_total = int(getattr(stats, "dropped_ticks", 0))
        if self._late_before is None:
            self._late_before = late_total
            return
        late = max(0, late_total - self._late_before)
        self._late_before = late_total
        self.record.late_frames += late
        fps = float(getattr(stats, "fps", 0) or 0)
        if late > 1 and late >= HITCH_SHARE * max(fps, 30.0):
            self.record.hitches += 1

    def finish(self, settings) -> HealthRecord:
        self.tick()
        save(settings, self.record)
        return self.record


def _sum(before: PlaceHealth | None, now: PlaceHealth) -> PlaceHealth:
    """A place's numbers with what its earlier streamers in this stream had counted."""
    if before is None:
        return PlaceHealth(**asdict(now))
    lows = [k for k in (before.lowest_kbps, now.lowest_kbps) if k]
    return PlaceHealth(
        name=now.name, frames=before.frames + now.frames, dropped=before.dropped + now.dropped,
        reconnects=before.reconnects + now.reconnects, lowest_kbps=min(lows) if lows else 0,
        target_kbps=now.target_kbps or before.target_kbps, steps_down=before.steps_down + now.steps_down,
        lowered_s=before.lowered_s + now.lowered_s, comebacks=max(0, before.comebacks) + max(0, now.comebacks))


def _memory_mb() -> float:
    try:
        import psutil

        return psutil.Process().memory_info().rss / 2**20
    except Exception:
        return 0.0


def save(settings, record: HealthRecord) -> None:
    sessions = [record] + load(settings)
    settings.setValue(KEY, json.dumps([asdict(r) for r in sessions[:KEEP]]))


def load(settings) -> list[HealthRecord]:
    """The remembered streams, newest first."""
    try:
        raw = json.loads(str(settings.value(KEY, "[]") or "[]"))
        return [HealthRecord.from_dict(r) for r in raw]
    except (ValueError, TypeError, KeyError):
        return []


OFFLINE_WORDS = "can't reach the internet"  # output/stream.py retry_plan puts it in the status
BACK_LIVE_S = 8.0  # how long "Back live" shows after a place reconnects


def notice(streamers) -> tuple[str, str]:
    """(level, text) for Live's stage while something needs a glance; ("", "") when all is well.

    Places sharing one encoder are lowered together, so they share one phrase: "Bitrate lowered to 3,600 kbps:
    Twitch, Kick and YouTube (horizontal)", not the same words once per place (live 2026-11-22: four of them made a
    banner as big as the preview)."""
    from sprigcast.output.stream import REFUSED_SAY

    parts, level = [], ""
    lowered: dict[int, list[str]] = {}
    waiting, offline, back = [], [], []
    for _, st in streamers:
        status = str(getattr(st, "status", ""))
        if not getattr(st, "connected", True) and getattr(st, "reconnects", 0) and \
                status.startswith(("reconnecting", "disconnected")):
            if getattr(st, "refused", 0) >= REFUSED_SAY:  # say it plainly, not "try 80"
                parts.append(f"{st.name} may have ended this stream. Start a new one there, or check its "
                             "stream key")
            else:
                waiting.append(st)
                if OFFLINE_WORDS in status:
                    offline.append(st)
            level = "bad"
            continue
        if getattr(st, "connected", False) and time.monotonic() - getattr(st, "back_live_at", -1e9) < BACK_LIVE_S:
            back.append(str(st.name))
        pilot = getattr(st, "autopilot", None)
        if pilot is not None and pilot.lowered:
            lowered.setdefault(int(pilot.current_kbps), []).append(str(st.name))
            level = level or "warning"
    every = len(waiting) == len(streamers) and len(streamers) > 1
    if waiting and (every or len(offline) == len(waiting)) and (offline or every):
        # Not one place's trouble: every place dropped together, or this PC can't look the servers up (the
        # user's stream, 2026-11-27: five "Reconnecting to…" in a row said nothing about the internet).
        parts.insert(0, "Your internet seems down. Waiting for it to come back, retrying…" if every or
                     len(waiting) > 1 else f"Waiting for internet, retrying {waiting[0].name}…")
    else:
        parts[:0] = [f"Reconnecting to {st.name}… try {st.reconnects}" for st in waiting]
    if back and not level:
        return "good", f"Back live: {_names(back)}"
    for kbps, names in lowered.items():
        parts.append(f"Bitrate lowered to {kbps} kbps: {_names(names)}")
    return level, "  ·  ".join(parts)


def _names(names: list[str]) -> str:
    """"Twitch, Kick and YouTube (horizontal)": a canvas they all share is said once, at the end."""
    import re

    canvases = {m.group(1) if (m := re.search(r" \(([^()]+)\)$", n)) else None for n in names}
    tail = ""
    if len(names) > 1 and len(canvases) == 1 and None not in canvases:
        tail = f" ({canvases.pop()})"
        names = [re.sub(r" \([^()]+\)$", "", n) for n in names]
    joined = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]
    return joined + tail


def duration(seconds: int) -> str:
    h, m = seconds // 3600, seconds // 60 % 60
    return f"{h} h {m} min" if h else f"{m} min" if m else f"{seconds} s"
