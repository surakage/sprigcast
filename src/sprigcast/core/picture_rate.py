"""The log's lines for too few pictures: a preview that shows fewer than it wants, a camera that gives fewer than it was
asked for. In Dew's 13 s screen recording of build 18 the whole preview moved about 14 times a second, and the log held
neither how many pictures the preview got nor how many the webcam gave (2027-01-02). They only tell, they never act.
SPRIGCAST_NO_FEW_PICTURES_LINE=1 says nothing."""

from __future__ import annotations

import logging
import os

log = logging.getLogger(__name__)


def off() -> bool:
    return os.environ.get("SPRIGCAST_NO_FEW_PICTURES_LINE", "0") not in ("", "0")


class Short:
    """Says once that a rate has been clearly under what it should be for a while, and once that it is back. A rate that
    comes and goes is said again at most every AGAIN_S."""

    AGAIN_S = 60.0

    def __init__(self, after_s: float = 5.0, share: float = 0.7) -> None:
        self.after_s, self.share = after_s, share
        self.short = False  # said, and not back yet
        self.least = 0.0
        self._since: float | None = None  # when it went the other way
        self._began = 0.0
        self._said = float("-inf")
        self.lasted = 0.0

    def again(self) -> None:
        """What it is measured against changed: a while starts from here."""
        self._since = None

    def feed(self, rate: float, wanted: float, now: float) -> str | None:
        """"short" or "back" when that is to be said now. now: the end of the time `rate` was counted over."""
        low = rate < wanted * self.share
        if low:
            self.least = min(self.least, rate) if (self.short or self._since is not None) else rate
        if low == self.short:
            self._since = None
            return None
        if self._since is None:
            self._since = now
            return None
        if now - self._since < self.after_s:
            return None
        if low and now - self._said < self.AGAIN_S:
            return None
        began, self._since = self._since, None
        self.short = low
        if low:
            self._began, self._said = began, now
            return "short"
        self.lasted = began - self._began
        return "back"


class PreviewRate:
    """The render thread and the window count here; the render thread looks about once a second."""

    EVERY_S = 1.0
    BUSY = 3.0  # times a second the card was too busy for a picture: fewer is nothing to see

    def __init__(self) -> None:
        self.off = off()
        self._drew: float | None = None  # frames a second, as the engine last told (about once a second)
        self._shown: dict[str, int] = {}    # the window's thread writes these, the render thread reads them
        self._fetched: dict[str, int] = {}
        self._made: dict[str, int] = {}     # the engine's own number of its newest picture
        self._was: tuple | None = None
        self._rates: dict[str, Short] = {}

    def fetched(self, key: str, number: int | None) -> None:
        """The render thread copied a picture (the engine's number for it, if it told)."""
        self._fetched[key] = self._fetched.get(key, 0) + 1
        self._made[key] = number if number is not None else self._fetched[key]

    def shown(self, key: str) -> None:
        """The window took one."""
        self._shown[key] = self._shown.get(key, 0) + 1

    def due(self, now: float) -> bool:
        return not self.off and (self._was is None or now - self._was[0] >= self.EVERY_S)

    def look(self, now: float, keys: frozenset[str] | None, wanted: float, missed: dict[str, int],
             pace: tuple[float, int] | None, canvas_fps: float) -> list[str]:
        """The lines due (logged too). keys: the previews on screen; wanted: pictures a second each asks for; missed:
        frames the card was too busy to make each one's picture; pace: the engine's clock and the frames it drew so
        far; canvas_fps: how many a second it should."""
        keys = keys or frozenset()
        now_is = (now, keys, wanted, pace, dict(self._shown), dict(self._fetched), dict(self._made), missed)
        was, self._was = self._was, now_is
        if was is not None and pace and was[3] and pace[0] > was[3][0]:
            self._drew = (pace[1] - was[3][1]) / (pace[0] - was[3][0])
        if was is None or was[1] != keys or was[2] != wanted or not pace or not was[3] or pace[1] < was[3][1]:
            self._drew = None
            self._rates = {k: r for k, r in self._rates.items() if k in keys}
            for rate in self._rates.values():
                rate.again()
            return []  # other previews, another pace or a new engine: counted from here
        if self._drew is None:
            return []
        span, drew = now - was[0], self._drew
        lines = []
        for key in sorted(keys):
            shown, fetched, made, late = ((now_is[i].get(key, 0) - was[i].get(key, 0)) / span for i in (4, 5, 6, 7))
            # A still bloom makes few pictures and that is fine. Short: the window shows fewer than were made, the card
            # was too busy to make them, or the engine itself draws fewer than the preview wants.
            held_up = late >= self.BUSY or drew < min(wanted, canvas_fps) * 0.7
            rate = self._rates.setdefault(key, Short())
            say = rate.feed(shown, wanted if held_up else min(wanted, made), now)
            if say == "short":
                lines.append(f"preview {key}: {shown:.0f} pictures a second shown for {rate.after_s:.0f} s, {wanted:.0f} "
                             f"wanted: the engine draws {drew:.0f} frames a second of {canvas_fps:.0f} and made {made:.0f} "
                             f"preview pictures (the card was too busy for one {late:.0f} times a second), the render "
                             f"thread fetched {fetched:.0f}")
            elif say == "back":
                lines.append(f"preview {key}: no longer short of pictures, {shown:.0f} a second now, after "
                             f"{rate.lasted:.0f} s (least {rate.least:.0f})")
        for line in lines:
            log.info("%s", line)
        return lines


class CameraRate:
    """How many pictures a second a camera really gives, against what it was asked for."""

    EVERY_S = 2.0

    def __init__(self, name: str, asked: float) -> None:
        self.name, self.asked = name, asked
        self.off = off() or asked <= 0
        self._rate = Short(after_s=8.0)
        self._was: tuple[float, int] | None = None

    def look(self, now: float, pictures: int) -> str | None:
        """pictures: how many it has given so far. The line, when one is due (logged too)."""
        if self.off:
            return None
        if self._was is None or pictures < self._was[1]:
            self._was = (now, pictures)
            return None
        span = now - self._was[0]
        if span < self.EVERY_S:
            return None
        rate = (pictures - self._was[1]) / span
        self._was = (now, pictures)
        say = self._rate.feed(rate, self.asked, now)
        if say is None:
            return None
        if say == "short":
            line = (f"{self.name}: the camera gives {rate:.0f} pictures a second, {self.asked:.0f} were asked for "
                    "(many webcams slow down in a dark room to take in more light)")
        else:
            line = (f"{self.name}: the camera gives {rate:.0f} pictures a second again, after {self._rate.lasted:.0f} s "
                    f"(least {self._rate.least:.0f})")
        log.info("%s", line)
        return line
