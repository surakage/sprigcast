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

WINDOW_S = 10  # seconds the word is judged over
CLEAR_S = 5  # seconds in a row that must be fine before Struggling lets go
LEAST_S = 3  # seconds needed before the drawing alone can say Struggling (a start-up second never does)

SLOW, VERY_SLOW = 0.95, 0.85  # frames drawn a second, as a share of the canvas's rate: Busy, Struggling
LATE, VERY_LATE = 0.01, 0.05  # late frames as a share of the frames due: Busy, Struggling
HEAVY = 0.6  # each frame's drawing as a share of its time: Busy
STREAM_LOSS = 0.01  # a stream dropping this share of its frames (or more) is Struggling; any at all is Busy
RECORD_LOSS = 0.05  # a recording missing this share of its frames is Struggling; 1% is Busy
RECORD_SOME = 0.01
FEW_LOST = 10  # fewer missed frames than this are named by count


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
    reconnecting: bool = False
    recording: bool = False
    record_due: float = 0.0
    record_lost: int = 0


def _level(seconds: list[Second], least: int = LEAST_S) -> tuple[int, str]:
    """(0 fine, 1 busy, 2 struggling) and the cause, for these seconds taken together."""
    target = max(1.0, seconds[-1].target)
    due = sum(max(1.0, s.target) for s in seconds)
    fps = sum(s.fps for s in seconds) / len(seconds)
    late = sum(s.late for s in seconds)
    render = sum(s.render_ms for s in seconds) / len(seconds)
    budget = 1000 / target
    span = f"{len(seconds)} s"
    causes: list[tuple[int, str]] = []
    if any(s.reconnecting for s in seconds[-2:]):
        causes.append((2, "the stream is reconnecting"))
    sent = sum(s.stream_frames for s in seconds)
    dropped = sum(s.stream_dropped for s in seconds)
    if dropped:
        share = dropped / max(1, sent + dropped)
        causes.append((2 if share >= STREAM_LOSS else 1,
                       f"the stream dropped {dropped} frames in the last {span} (the connection or the encoder)"))
    record_due = sum(s.record_due for s in seconds)
    lost = sum(s.record_lost for s in seconds)
    if record_due and lost:
        # Frames found missing are counted when they're found: after a 2.6 s freeze they came all at once and the
        # line said "missing 123% of its frames" (Ubuntu VM, V1 build 5, 2026-12-04). Never more than were due.
        # Counted against at least one second of frames: a recording a third of a second old with 1 frame not
        # drawn in time said "missing 6%" (PC, build 42, 2026-12-05, 1 of 601 frames over that start).
        share = min(1.0, lost / max(record_due, target))
        # A recording's first seconds are Busy at most: a few frames not drawn in time while its encoder starts were
        # most of a short first second, and the word said Struggling for 1-2 s with 0 dropped over the whole
        # recording (PC, build 40 and V1 build 4, 2026-12-04). Past LEAST_S seconds, loss counts in full.
        settled = sum(1 for s in seconds if s.recording) >= LEAST_S
        if share >= RECORD_SOME:
            if lost < FEW_LOST:  # a handful is said as it is, not as a share of a few frames
                said = f"the recording missed {lost} frame{'s' if lost != 1 else ''} in the last {span}"
            else:
                said = (f"the recording is missing {'nearly all' if share >= 0.995 else f'{share:.0%}'} of its "
                        f"frames in the last {span}")
            causes.append((2 if share >= RECORD_LOSS and settled else 1, said))
    enough = len(seconds) >= least
    # While live or recording, only what viewers or the file lose says Struggling (user 2026-12-03, accurate
    # information): the drawing alone is Busy at most. Mikedog151's build 39 said Struggling with 0 of 46,525 stream
    # frames dropped, from late-drawn frames.
    worst_drawing = 1 if any(s.live or s.recording for s in seconds) else 2
    if fps < target * VERY_SLOW and enough:
        causes.append((worst_drawing, f"drawing {fps:.0f} of {target:.0f} frames a second"))
    elif fps < target * SLOW:
        causes.append((1, f"drawing {fps:.0f} of {target:.0f} frames a second"))
    # Late frames alone are hitches, Busy at most, live or not: the user's 2018 MacBook said Struggling 20 s after
    # start-up from "42 frames drawn late in the last 10 s" (7%) while it still drew 57 of 60 a second, idle, with
    # nothing lost (test build 40 / V1 build 4, 2026-12-04). A PC that really can't keep up draws fewer frames a
    # second, and that (above) still says Struggling when nothing is live.
    if late > max(1.0, due * LATE):  # one hitch isn't "busy"
        causes.append((1, f"{late} frames drawn late in the last {span}"))
    if render > budget * HEAVY:
        causes.append((1, f"each frame takes {render:.1f} ms of its {budget:.1f}"))
    if not causes:
        return 0, ""
    worst = max(level for level, _ in causes)
    return worst, "; ".join(text for level, text in causes if level == worst)


class HealthJudge:
    """Feed it a Second each second; it answers (word, cause)."""

    WORDS = ("Smooth", "Busy", "Struggling")

    def __init__(self) -> None:
        self.seconds: deque[Second] = deque(maxlen=WINDOW_S)
        self.word = "Smooth"
        self.cause = ""

    def drawing(self) -> tuple[float, float] | None:
        """(frames drawn a second, ms a frame takes) averaged over the window, or None before LEAST_S seconds. The
        Stream doctor reads these: one second's numbers said "The preview runs at 41 of 60 fps" from a bloom switch."""
        seconds = list(self.seconds)
        if len(seconds) < LEAST_S:
            return None
        return (sum(s.fps for s in seconds) / len(seconds), sum(s.render_ms for s in seconds) / len(seconds))

    def feed(self, second: Second) -> tuple[str, str]:
        self.seconds.append(second)
        level, cause = _level(list(self.seconds))
        if self.word == "Struggling" and level < 2:
            recent = list(self.seconds)[-CLEAR_S:]
            if len(recent) < CLEAR_S or any(_level([s], least=1)[0] == 2 for s in recent):
                return self.word, self.cause  # not fine for long enough yet: the word holds, with why it came
        self.word, self.cause = self.WORDS[level], cause
        return self.word, self.cause
