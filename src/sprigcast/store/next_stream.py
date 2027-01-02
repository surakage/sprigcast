"""Next stream: when you're on next, in a small card for your Starting and Ending blooms.

Add Next Stream (+ → Plugins → Next Stream): it gets a sprig of its own with the card at the bottom right of your
bloom. When: a day and a time, "Friday 7 PM", "Fri 19:30" or just "8:30 PM" (the next time it's that). The card
shows it ("Friday 7 PM") under Label ("Next stream"), with how soon it is (Show how soon: "today", "tomorrow",
"in 3 days", "in 2 hours"). Once that time has passed it moves on to the same day next week, so a weekly stream
needs setting once. Other Days: the rest of your week ("Monday 7 PM, Wednesday 8:30 PM"): the card shows whichever
is soonest, and the SprigCast Twitch extension shows them all, in each viewer's own time, live or not.

It's SprigCast's clock card with a calendar, drawn only when the words on it change.

A SprigCast store plugin: add it from Tools → Plugin store.
"""

from __future__ import annotations

import logging
import re
from datetime import datetime, timedelta
from typing import Any

import numpy as np

from sprigcast.core import cards, moments, painted
from sprigcast.core.source import Source, register

log = logging.getLogger(__name__)

PLUGIN = {"id": "next_stream", "name": "Next Stream", "version": 74, "adds": "Source",
          "works_with": "Works on its own",
          "about": "When you're on next (\"Friday 7 PM\", in 2 days), for your Starting and Ending blooms.",
          "new": "Your days and times are one list, each with its own time. "
                 "Before: one day had a time and the other days followed it."}

KIND = "next_stream"
H = cards.H
W = 600
DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
GRACE = timedelta(minutes=30)  # "today" a little past the start (you might be running late)


def _day(word: str) -> int | None:
    """0 for Monday to 6 for Sunday ("Wed", "wednesday"), or None."""
    word = str(word or "").strip().rstrip(".").lower()
    return next((i for i, d in enumerate(DAYS) if len(word) >= 3 and d.startswith(word)), None)


def parse(text: str, now: datetime) -> datetime | None:
    """The next moment When means: "Friday 7 PM" (this Friday, or next week's once it's over), or "7 PM"."""
    text = str(text or "").strip()
    m = re.match(r"\s*([a-z]+)\.?\s+(.*)$", text, re.I)
    day = None
    if m:
        word = m[1].lower()
        day = _day(word)
        if day is not None:
            text = m[2]
        elif word in ("today", "tonight"):
            text = m[2]
    clock = cards.until_time(text, now)
    if clock is None:
        return None
    target = now.replace(hour=clock.hour, minute=clock.minute, second=0, microsecond=0)
    if day is not None:
        target += timedelta(days=(day - now.weekday()) % 7)
    if target + GRACE < now:
        target += timedelta(days=7 if day is not None else 1)
    return target


def all_times(settings: dict[str, Any], now: datetime) -> list[datetime]:
    """When and each of Other Days, soonest first (the ones that make sense)."""
    when = str(settings.get("when", "") or "").strip()
    first, _, rest = when.partition(" ")
    clock = rest if _day(first) is not None or first.lower() in ("today", "tonight") else when
    texts = [when]
    for part in str(settings.get("week", "") or "").replace(";", ",").split(","):
        part = part.strip()
        texts.append(f"{part} {clock}" if _day(part) is not None else part)  # a day by itself: at When's time
    found = {parse(t, now) for t in texts if str(t).strip()}
    return sorted(t for t in found if t is not None)


def schedule(settings: dict[str, Any], now: datetime | None = None) -> dict | None:
    """For the Twitch extension: {"next", "slots" (Unix seconds, soonest first), "label"}, or None for no times."""
    now = now or datetime.now()
    times = all_times(settings, now)
    if not times:
        return None
    stamps = [int(t.timestamp()) for t in times][:14]
    return {"next": stamps[0], "slots": stamps, "label": str(settings.get("label", "") or "")[:40]}


def when_text(target: datetime) -> str:
    hour = target.strftime("%I").lstrip("0")
    minutes = f":{target.minute:02d}" if target.minute else ""
    return f"{DAYS[target.weekday()].capitalize()} {hour}{minutes} {target.strftime('%p')}"


def soon_text(target: datetime, now: datetime) -> str:
    days = (target.date() - now.date()).days
    if days <= 0:
        hours = (target - now).total_seconds() / 3600
        if hours <= 0:
            return "starting now"
        return "today" if hours >= 1.5 else ("in an hour" if hours >= 0.75 else "soon")
    return "tomorrow" if days == 1 else f"in {days} days"


def words(settings: dict[str, Any], now: datetime) -> tuple[str, str] | None:
    times = all_times(settings, now)
    if not times:
        return None
    target = times[0]
    label = str(settings.get("label", "") or "").strip()
    small = label
    if settings.get("show_soon", True):
        small = f"{label}  ·  {soon_text(target, now)}" if label else soon_text(target, now)
    return when_text(target), small


def paint_fitted(big: str, small: str, settings: dict[str, Any], detail: float = 1.0):
    look = cards.look_of(settings)
    shown = cards.Words(big, small, small_on_top=True, badge="calendar")
    return cards.paint(cards.card_width([shown], look), shown, detail=detail, look=look)


@register(KIND)
class NextStreamSource(Source):
    label = "Next Stream"
    defaults = {"when": "Friday 7 PM", "week": "", "label": "Next stream", "show_soon": True,
                "text_color": "#f2f7f3", "card_color": "#151c19e0", "accent_color": "#4fd88f", "font": "",
                "text_scale": 100, "corners": "leaf", "custom_look": ""}
    # (user 2026-12-22, Petal's step pages) numbered steps; the look keys go to Pick a Look by themselves
    # (user 2026-12-27 "Looks good" on Petal's plugins11) Quick Start; (Petal 12-31) no step for a lone row
    steps = (("Quick Start", ("when", "week", "label", "show_soon")),)
    step_bars = {"when": "Days and Times", "label": "The Card"}
    labels = {"when": "Days and Times"}
    days_times = {"when": "week"}  # (Petal 12-31) one list: the first row is `when`, the others `week`
    # (user 2026-12-05 "all plugins need a v1 makeover") titled cards on Settings, units beside the boxes
    cards = (("Next Stream", ("when", "week", "label")),)
    sleeps = True
    keeps_picture = True
    sharp = True
    own_sprig = (W, H)
    own_sprig_corner = "bottom_right"
    own_sprig_height = 0.14
    channel_order = painted.Frame.channel_order

    @classmethod
    def sample(cls, settings: dict[str, Any], detail: float = 1.0):
        """The card two days ahead of the stream, whatever the day is now."""
        return _moment({**cls.defaults, **settings}, "days", 0, detail, None)

    def __init__(self, source_id: str, settings: dict[str, Any]):
        super().__init__(source_id, settings)
        self._frame = painted.Frame()
        self._card = painted.Aside(self._frame)
        self._bad: str | None = None
        self._w = W
        self.status = "ok"

    @property
    def size(self) -> tuple[int, int]:
        return self._w, H

    def update(self, settings: dict[str, Any]) -> None:
        super().update(settings)
        self._bad = None
        self._card.forget()

    def sleep(self) -> None:
        self._frame.release()

    def video_frame(self) -> np.ndarray | None:
        settings = self.settings
        shown = words(settings, datetime.now())
        if shown is None:
            self.status = f'When "{settings.get("when", "")}" isn\'t a day and time (try Friday 7 PM).'
            if self._bad == settings.get("when"):
                return None
            self._bad = settings.get("when")
            self._card.drop()
            return painted.clear_frame(self._w, H)
        self.status, self._bad = "ok", None
        key = (*shown, cards.look_of(settings).key, self.detail)
        frame = self._card.picture(key, paint_fitted, *shown, dict(settings), self.detail)
        if frame is not None:
            self._w = self._card.width(frame)
        return frame

# Right-click > Preview (user 2026-12-22): this plugin's own moments ---------------------------------------------


def _moment(settings, moment, _gone, detail, _size):
    now = datetime.now()
    target = parse(settings.get("when", ""), now) or now.replace(hour=19, minute=0, second=0, microsecond=0)
    seen = target - (timedelta(days=2) if moment == "days" else timedelta(hours=1))  # the day it's looked at
    label = str(settings.get("label", "") or "").strip()
    soon = soon_text(target, seen) if settings.get("show_soon", True) else ""
    return paint_fitted(when_text(target), "  ·  ".join(w for w in (label, soon) if w), settings, detail)


moments.add(NextStreamSource, (("days", "Days Away"), ("soon", "Almost Time")), _moment)
