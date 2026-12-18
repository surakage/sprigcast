"""How long a stream output was really live, for the summary's count of frames that never went out."""

from __future__ import annotations

from sprigcast.core.systems import MACHINE

import time

KEYFRAME_WAIT_S = 2.0  # each (re)connection starts at a keyframe: up to this long of frames is never sent, by design
SAY_SHORT_S = 5.0  # frames missing beyond the waits above: said once they add up to this many seconds of picture


class LiveClock:
    """`connected` as a property that adds up the seconds it was True, reconnects left out."""

    _connected = False
    _live_total = 0.0
    _live_since: float | None = None
    _connections = 0

    @property
    def connected(self) -> bool:
        return self._connected

    @connected.setter
    def connected(self, value: bool) -> None:
        value = bool(value)
        now = time.monotonic()
        if value and not self._connected:
            self._live_since = now
            self._connections += 1
        elif self._connected and not value and self._live_since is not None:
            self._live_total += now - self._live_since
            self._live_since = None
        self._connected = value

    def live_seconds(self) -> float:
        """Seconds this output was connected and live, over every connection so far."""
        running = time.monotonic() - self._live_since if self._connected and self._live_since is not None else 0.0
        return self._live_total + running

    def frames_short(self) -> int:
        """Frames that should have gone out while live but never reached the encoder or the network in time (the
        PC was too busy to make them), beyond the keyframe wait each connection has. Not counted in `dropped`: a
        4 GB PC sent 77 frames in its last 38 s and the summary said "0 of 117774 frames dropped" (Mikedog151,
        2026-12-04, report SC-2MHNVN)."""
        fps = float(getattr(self, "fps", 0) or 0)
        if fps <= 0:
            return 0
        # A stream delay's last seconds are still on their way when the summary is made: not short
        allowed = KEYFRAME_WAIT_S * self._connections + float(getattr(self, "delay_s", 0.0) or 0.0)
        due = (self.live_seconds() - allowed) * fps
        made = int(getattr(self, "frames", 0) or 0) + int(getattr(self, "dropped", 0) or 0)
        return max(0, int(due) - made)

    def short_note(self) -> str:
        """The summary's words for frames_short, or "" while it is under SAY_SHORT_S of picture."""
        short = self.frames_short()
        fps = float(getattr(self, "fps", 0) or 0)
        if fps <= 0 or short < SAY_SHORT_S * fps:
            return ""
        return (f"; about {short} more frames ({short / fps:.0f} s of picture) were never ready to send "
                f"because this {MACHINE} was too busy")
