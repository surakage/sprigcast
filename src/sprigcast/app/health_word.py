"""The one word in the status bar (Smooth / Busy / Struggling), judged the way a viewer would notice.

It was judged one second at a time from the drawing alone, so a few late frames in one second said "Struggling"
while the stream dropped 0 of 69,955 frames (user's Mac, build 38, SC-6L7MSM). The user (2026-12-03): "i want
information that is fed to streamers using it to be as accurate as possible". Now:

- The drawing is judged over the last WINDOW_S seconds, not one: a burst of late frames in a bloom switch is Busy
  at most, a PC that keeps drawing 21 of 30 frames a second is Struggling.
- While live or recording, what viewers get comes first: a stream that drops frames or is reconnecting, or a
  recording missing frames, is what says Struggling.
- Struggling stays until CLEAR_S seconds in a row are fine, so the word doesn't blink.
- The cause is named (the tooltip), from the same numbers.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass

from sprigcast.core.systems import MACHINE

WINDOW_S = 10  # seconds the word is judged over
CLEAR_S = 5  # seconds in a row that must be fine before Struggling lets go
# The first seconds after start-up or a wake: the drawing alone says Busy at most. The Mac said "Struggling (drawing
# 49 of 60 frames a second)" 37 times, 33 just after a wake and 4 at start (Maple, build 9, 2026-12-12).
SETTLE_S = 8.0
WAKE_GAP_S = 5.0  # no second fed this long: the computer slept (or the app stood still)
LEAST_S = 3  # seconds needed before the drawing alone can say Struggling (a start-up second never does)

SLOW, VERY_SLOW = 0.95, 0.85  # frames drawn a second, as a share of the canvas's rate: Busy, Struggling
LATE, VERY_LATE = 0.01, 0.05  # late frames as a share of the frames due: Busy, Struggling
HEAVY = 0.6  # each frame's drawing as a share of its time: Busy
LIGHT_GPU = 40  # % card use under which late frames are another app's work going first, not SprigCast's load
BUSY_CPU = 90  # % whole-PC CPU at which late frames are the CPU being full (the drawing waited for its turn)
# Once Busy, it lets go only below these (half the late frames, nearly the full rate, lighter frames). With one bar
# for both, a 2018 MacBook idling at 4-12 late frames per 10 s flipped Busy/Smooth about 40 times in 5 minutes
# (V1 build 7, 2026-12-05); the user wants the word judged over several seconds and accurate.
LATE_CLEAR, SLOW_CLEAR, HEAVY_CLEAR = LATE / 2, 0.97, 0.5
# Struggling from the drawing alone lets go only at this share: an Ubuntu VM drawing about 25 of 30 a second with
# nothing live flipped Busy/Struggling every 20-30 s, 33 times (Lichen, 0.6 build 5).
VERY_SLOW_CLEAR = 0.9
STREAM_LOSS = 0.01  # a stream dropping this share of its frames (or more) is Struggling; any at all is Busy
RECORD_LOSS = 0.05  # a recording missing this share of its frames is Struggling; 1% is Busy
RECORD_SOME = 0.01
BACKLOG_S = 1.0  # this much picture waiting to go out: frames dropped then are the connection's
FEW_LOST = 10  # fewer missed frames than this are named by count
START_S = 3.0  # a recording's first seconds: frames missed while its encoder starts say Busy at most


@dataclass
class Second:
    """One second of numbers. The output counts are what changed in that second (0 when not live/recording)."""

    fps: float
    target: float
    late: int = 0
    render_ms: float = 0.0
    live: bool = False
    stream_frames: int = 0
    stream_dropped: int = 0
    stream_backlog: float = 0.0  # seconds of picture waiting to be sent (the connection), the most of any place
    stream_places: tuple = ()  # the places that lost frames that second (their names)
    stream_congested: bool = False  # a place that lost frames was skipping them to catch up (the connection's doing)
    reconnecting: bool = False
    reconnecting_places: tuple = ()
    unseen_places: tuple = ()  # places that say they show no stream on the key sent to (YouTube: nothing waiting)
    recording: bool = False
    record_due: float = 0.0
    record_lost: int = 0
    record_start: bool = False  # a second that began in the recording's first START_S (its encoder is starting)
    gpu: float | None = None  # the graphics card's use in % (the meter), None when it can't be read
    cpu: float | None = None  # the whole PC's CPU use in % that second, None when it can't be read
    screens: bool = False  # the screens turned on or off around this second (core/screens.py)


def _places(names: list[str]) -> str:
    """"TikTok", "Twitch and TikTok", "Twitch, Kick and TikTok": each once, in the order they came."""
    seen = list(dict.fromkeys(n for n in names if n))
    return seen[0] if len(seen) == 1 else ", ".join(seen[:-1]) + " and " + seen[-1] if seen else ""


def _level(seconds: list[Second], least: int = LEAST_S, holding: bool = False,
           struggling: bool = False, settling: bool = False) -> tuple[int, str]:
    """(0 fine, 1 busy, 2 struggling) and the cause, for these seconds taken together."""
    target = max(1.0, seconds[-1].target)
    due = sum(max(1.0, s.target) for s in seconds)
    fps = sum(s.fps for s in seconds) / len(seconds)
    late = sum(s.late for s in seconds)
    render = sum(s.render_ms for s in seconds) / len(seconds)
    budget = 1000 / target
    span = f"{len(seconds)} s"
    causes: list[tuple[int, str]] = []
    # What the stream and recording lost counts only while they still run: after a recording stopped, the word
    # said "the recording missed 7 frames" for up to 10 s more (PC, build 43, 2026-12-05).
    live, recording = seconds[-1].live, seconds[-1].recording
    if live and any(s.reconnecting for s in seconds[-2:]):
        where = _places([p for s in seconds[-2:] for p in s.reconnecting_places])
        causes.append((2, f"the stream to {where} is reconnecting" if where else "the stream is reconnecting"))
    if live and seconds[-1].unseen_places:
        # Sent, but nobody can watch it: YouTube had no broadcast waiting on the key (Dew 01-01, 2 minutes "live")
        causes.append((2, f"{_places(list(seconds[-1].unseen_places))} isn't showing this stream"))
    sent = sum(s.stream_frames for s in seconds)
    dropped = sum(s.stream_dropped for s in seconds)
    if live and dropped:
        share = dropped / max(1, sent + dropped)
        backlog = max(s.stream_backlog for s in seconds)
        # Which one, from what was waiting: picture queued to send is the connection (Mikedog151, build 19: a 4 s
        # backlog, 3.2 ms encodes, said "the connection or the encoder")
        # A place lets frames go only once it fell MAX_BACKLOG behind, and then until it has caught up, so what is
        # still waiting can read small while it skips: the New Year live said "the encoder or this PC couldn't keep
        # up" for TikTok's drops at 22 to 39% CPU, its connection 3.9 s behind (user's PC, build 17)
        skipping = any(s.stream_congested for s in seconds)
        why = (f"the connection: {backlog:.1f} s of picture waiting to be sent" if backlog >= BACKLOG_S else
               "the connection: it fell behind and skips frames to catch up" if skipping else
               f"the encoder or this {MACHINE} couldn't keep up")
        where = _places([p for s in seconds for p in s.stream_places])
        causes.append((2 if share >= STREAM_LOSS else 1,
                       f"the stream{f' to {where}' if where else ''} dropped {dropped} frames in the last {span} "
                       f"({why})"))
    record_due = sum(s.record_due for s in seconds)
    lost = sum(s.record_lost for s in seconds)
    if recording and record_due and lost:
        # Frames found missing are counted when they're found: after a 2.6 s freeze they came all at once and the
        # line said "missing 123% of its frames" (Ubuntu VM, V1 build 5, 2026-12-04). Never more than were due.
        # Counted against at least one second of frames: a recording a third of a second old with 1 frame not
        # drawn in time said "missing 6%" (PC, build 42, 2026-12-05, 1 of 601 frames over that start).
        share = min(1.0, lost / max(record_due, target))
        # Frames missed while the recording's encoder starts (its first START_S seconds) say Busy at most, for as
        # long as they're in the window: they said Struggling for the first 10 s of every recording on the PC with
        # 0 dropped over the whole 2 minutes (build 43, 2026-12-05). Only loss after the start says Struggling.
        after_due = sum(s.record_due for s in seconds if not s.record_start)
        after_lost = sum(s.record_lost for s in seconds if not s.record_start)
        after_share = min(1.0, after_lost / max(after_due, target)) if after_due else 0.0
        at_start = after_lost == 0
        if share >= RECORD_SOME:
            when = "as it started" if at_start else f"in the last {span}"
            if lost < FEW_LOST:  # a handful is said as it is, not as a share of a few frames
                said = f"the recording missed {lost} frame{'s' if lost != 1 else ''} {when}"
            else:
                said = (f"the recording is missing {'nearly all' if share >= 0.995 else f'{share:.0%}'} of its "
                        f"frames {when}")
            causes.append((2 if after_share >= RECORD_LOSS else 1, said))
    enough = len(seconds) >= least
    # While live or recording, only what viewers or the file lose says Struggling (user 2026-12-03, accurate
    # information): the drawing alone is Busy at most. Mikedog151's build 39 said Struggling with 0 of 46,525 stream
    # frames dropped, from late-drawn frames.
    worst_drawing = 1 if any(s.live or s.recording for s in seconds) else 2
    drawing_from = len(causes)  # the causes from here on are the drawing's own
    if fps < target * (VERY_SLOW_CLEAR if struggling else VERY_SLOW) and enough:
        causes.append((worst_drawing, f"drawing {fps:.0f} of {target:.0f} frames a second"))
    elif fps < target * (SLOW_CLEAR if holding else SLOW):
        causes.append((1, f"drawing {fps:.0f} of {target:.0f} frames a second"))
    # Late frames alone are hitches, Busy at most, live or not: the user's 2018 MacBook said Struggling 20 s after
    # start-up from "42 frames drawn late in the last 10 s" (7%) while it still drew 57 of 60 a second, idle, with
    # nothing lost (test build 40 / V1 build 4, 2026-12-04). A PC that really can't keep up draws fewer frames a
    # second, and that (above) still says Struggling when nothing is live.
    if late > max(1.0, due * (LATE_CLEAR if holding else LATE)):  # one hitch isn't "busy"
        # Late frames on a card that's barely used: its queue had other apps' work ahead of ours. Said as "drawn
        # late" alone, it read as SprigCast being heavy at 12% card use once Streamer.bot's pages started (PC,
        # 2026-12-05); the user wants the cause named accurately.
        used = [s.gpu for s in seconds if s.gpu is not None]
        cpus = [s.cpu for s in seconds if s.cpu is not None]
        cpu = sum(cpus) / len(cpus) if cpus else 0.0
        if any(s.screens for s in seconds):
            # Windows waking the monitors holds the drawing ~750 ms (owner's PC, build 19): that, not a busy card
            from sprigcast.core import screens

            causes.append((1, f"{late} frames drawn late in the last {span}, while {screens.waking_words()}"))
        elif cpu >= BUSY_CPU:
            # The CPU was full: the drawing thread waited for its turn, not on the graphics card. An E2-7110 at
            # 95-100% said "waited on the graphics card while it was only 3% used" all stream (report 2026-12-13).
            causes.append((1, f"{late} frames drawn late in the last {span}, with the CPU {cpu:.0f}% busy"))
        elif used and render <= budget * HEAVY_CLEAR and max(used) < LIGHT_GPU:
            # What was measured, not a guess at whose work went first (said ~200 times on the Mac; Maple, build 9)
            # Both numbers, no guess: "waited on the graphics card" while it was 7% used blamed the card on an
            # E2-7110 with 4 GB that was paging and its CPU busy (Mikedog151, build 19)
            busy = f", the CPU {cpu:.0f}% busy" if cpus else ""
            causes.append((1, f"{late} frames drawn late in the last {span} (the graphics card only "
                              f"{max(used):.0f}% used{busy})"))
        else:
            causes.append((1, f"{late} frames drawn late in the last {span}"))
    if render > budget * (HEAVY_CLEAR if holding else HEAVY):
        causes.append((1, f"each frame takes {render:.1f} ms of its {budget:.1f}"))
    if settling:
        # Settling (the first SETTLE_S after start or a wake): the drawing alone says nothing. It said Busy in the
        # first 3 to 7 s of 30 of 138 start-ups on the user's PC (Dec 16 to 30: "drawing 56 of 60", "each frame
        # takes 11 ms of its 16.7"), gone a second or two later, with nothing live and nothing lost (user
        # 2026-12-30: a report that turns out false costs their trust). What viewers or a file lose still counts.
        causes = causes[:drawing_from]
    if not causes:
        return 0, ""
    worst = max(level for level, _ in causes)
    return worst, "; ".join(text for level, text in causes if level == worst)


class HealthJudge:
    """Feed it a Second each second; it answers (word, cause)."""

    WORDS = ("Smooth", "Busy", "Struggling")

    def __init__(self, clock=None, settle_s: float = SETTLE_S) -> None:
        import time

        self.clock = clock or time.monotonic
        self.seconds: deque[Second] = deque(maxlen=WINDOW_S)
        self.word = "Smooth"
        self.cause = ""
        self._fed = self.clock()
        self.settle_s = settle_s
        self._settle_until = self._fed + settle_s

    def drawing(self) -> tuple[float, float] | None:
        """(frames drawn a second, ms a frame takes) averaged over the window, or None before LEAST_S seconds. The
        Stream doctor reads these: one second's numbers said "The preview runs at 41 of 60 fps" from a bloom switch."""
        seconds = list(self.seconds)
        if len(seconds) < LEAST_S:
            return None
        return (sum(s.fps for s in seconds) / len(seconds), sum(s.render_ms for s in seconds) / len(seconds))

    def feed(self, second: Second) -> tuple[str, str]:
        now = self.clock()
        if now - self._fed > WAKE_GAP_S:  # asleep, or the app stood still: start the window over and settle
            self.seconds.clear()
            self.word, self.cause = "Smooth", ""  # judged anew: a word from before the sleep no longer holds
            self._settle_until = now + self.settle_s
        self._fed = now
        settling = now < self._settle_until
        self.seconds.append(second)
        level, cause = _level(list(self.seconds), settling=settling)
        if self.word == "Busy" and level == 0:
            held, why = _level(list(self.seconds), holding=True, settling=settling)
            if held:
                return self.word, why  # still more than a hitch: Busy holds, with today's why
        if self.word == "Struggling" and level < 2:
            held, why = _level(list(self.seconds), struggling=True, settling=settling)
            if held == 2:
                return self.word, why  # still drawing too few: holds until it's clearly better
            recent = list(self.seconds)[-CLEAR_S:]
            if len(recent) < CLEAR_S or any(_level([s], least=1)[0] == 2 for s in recent):
                return self.word, self.cause  # not fine for long enough yet: the word holds, with why it came
        self.word, self.cause = self.WORDS[level], cause
        return self.word, self.cause
