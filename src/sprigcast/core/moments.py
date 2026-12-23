"""A plugin's own previews (user 2026-12-22 "place it as a right click with each having its own set of previews
specific to that plugin"): Ads Coming Soon and Ads Playing for Ad Break, On Break and Raid for Break & End Guard...

Right-click the plugin on the canvas > Preview lists them. A pick shows that moment on the leaf itself for a few
seconds, at its real place and size, then the leaf goes back to what it was doing. Nothing real is touched: no
schedule, count, chat or stream.

A plugin that already plays made-up events through its own machinery (Alerts, Roll Call...) has simulations() and
simulate() of its own. One that only draws a card says here how the card looks in each moment:

    moments.add(AdBreakSource, (("soon", "Ads Coming Soon"), ("playing", "Ads Playing")), _moment)

    def _moment(settings, moment, gone, detail, size):   # gone: whole seconds into it; size: the leaf's box now
        return a picture, as sample() does

Light: a moment is painted when it starts and once a second after, on the pictures lane, and nothing at all while no
preview runs.
"""
from __future__ import annotations

import functools
import time
from typing import Any, Callable

from sprigcast.core import painted

SECONDS = 8.0
PREFIX = "moment:"


class _Trial:
    """One leaf's preview: which moment, since when, and its painting."""

    def __init__(self, moment: str, seconds: float):
        self.moment, self.until = moment, time.monotonic() + seconds
        self.since = time.monotonic()
        self.card = painted.Aside(painted.Frame())
        self.box: tuple[int, int] | None = None


def add(cls: type, sets, paint: Callable[..., Any], seconds: float = SECONDS) -> None:
    """Give the source class `cls` its set of previews. `sets`: ((id, label), ...), or a function of the settings
    giving them (Socials: one for each of yours)."""

    def listed(settings: dict[str, Any]) -> list[tuple[str, str]]:
        full = {**(getattr(cls, "defaults", None) or {}), **(settings or {})}
        return [(PREFIX + key, label) for key, label in (sets(full) if callable(sets) else sets)]

    plain_sample, plain_frame, plain_size, plain_sleep = cls.sample, cls.video_frame, cls.size, cls.sleep

    def simulations(_cls, settings: dict[str, Any]) -> list[tuple[str, str, str]]:
        return [(key, label, "") for key, label in listed(settings)]

    def sample(_cls, settings: dict[str, Any], detail: float = 1.0, simulation: str | None = None):
        if simulation and simulation.startswith(PREFIX):
            full = {**(getattr(cls, "defaults", None) or {}), **settings}
            return paint(full, simulation[len(PREFIX):], 0, detail, None)
        return plain_sample(settings, detail) if detail != 1.0 else plain_sample(settings)

    def simulate(self, simulation: str) -> bool:
        if simulation not in {key for key, _label in listed(self.settings)}:
            return False
        self._moment = _Trial(simulation[len(PREFIX):], seconds)
        return True

    @functools.wraps(plain_frame)
    def video_frame(self, *args, **kwargs):  # a plugin's own video_frame may take more (Audio Visualizer: now)
        trial = self.__dict__.get("_moment")
        if trial is None:
            return plain_frame(self, *args, **kwargs)
        now = time.monotonic()
        if now >= trial.until:
            self._moment = None
            self.update(self.settings)  # forget what it last drew: its own picture (or none) comes back
            frame = plain_frame(self, *args, **kwargs)
            return frame if frame is not None else painted.clear_frame(*(int(v) for v in plain_size.fget(self)))
        gone = int(now - trial.since)
        settings = {**(getattr(cls, "defaults", None) or {}), **self.settings}
        frame = trial.card.picture((trial.moment, gone, repr(sorted(settings.items(), key=lambda kv: kv[0])),
                                    self.detail), _as_card, paint, settings, trial.moment, gone, self.detail,
                                   plain_size.fget(self))
        if frame is not None:
            trial.box = trial.card.box or (int(frame.shape[1]), int(frame.shape[0]))
        return frame

    def size(self) -> tuple[int, int]:
        trial = self.__dict__.get("_moment")
        return trial.box if trial is not None and trial.box else plain_size.fget(self)

    @functools.wraps(plain_sleep)
    def sleep(self) -> None:
        self._moment = None  # off the canvas: over
        plain_sleep(self)

    cls.simulations, cls.sample = classmethod(simulations), classmethod(sample)
    cls.simulate, cls.video_frame, cls.size, cls.sleep = simulate, video_frame, property(size), sleep


def _as_card(paint, *args):
    """The moment as a QImage, whatever the plugin's painter gives (some give premultiplied B, G, R, A pixels)."""
    made = paint(*args)
    if hasattr(made, "ndim"):
        from PySide6.QtGui import QImage

        import numpy as np

        h, w = made.shape[:2]
        data = np.ascontiguousarray(made)
        return QImage(data.data, w, h, w * 4, QImage.Format.Format_ARGB32_Premultiplied).copy()
    return made
