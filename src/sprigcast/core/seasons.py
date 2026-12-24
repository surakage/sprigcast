"""Seasonal and holiday card looks (user 2026-12-08): one look per season and holiday for every family card,
alerts included. Generic on purpose, so any streamer can use them: no names, no brand art, no birthdays.

Each look keeps the card's size and layout and adds its own colours, a topper along the top edge, a corner
piece and a few faint particles. The art (data/seasons/*.svg) is always drawn at its own shape, never stretched.
"Auto" picks the look by the calendar.
"""
from __future__ import annotations

import datetime as _dt
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

FOLDER = Path(__file__).resolve().parents[1] / "data" / "seasons"
AUTO = "auto"


@dataclass(frozen=True)
class Season:
    id: str
    name: str
    card: str  # the card's fill
    edge: str  # its 3 px edge
    glow: str  # the soft glow in its top left (CSS #rrggbbaa)
    accent: str  # the top line, pills, bars and marked names
    particle: str  # snow, heart, leaf or petal


SEASONS: dict[str, Season] = {s.id: s for s in (
    Season("christmas", "Christmas", "#0e2a1ff2", "#e0b84f", "#ff4d5a59", "#ff5a66", "snow"),
    Season("new-year", "New Year", "#0f1020f2", "#f2d16b", "#f2d16b59", "#f2d16b", "snow"),
    Season("winter", "Winter", "#0c1828f2", "#cfe9ff", "#96dcff73", "#7cc4ff", "snow"),
    Season("valentines", "Valentine's Day", "#1f0c17f2", "#ff5c8a", "#ff5c8a73", "#ff5c8a", "heart"),
    Season("black-history", "Black History Month", "#0e0c0af2", "#ffd866", "#ffd86659", "#2f9a55", "leaf"),
    Season("spring", "Spring", "#182316f2", "#ff9ec7", "#ff9ec766", "#ff9ec7", "petal"),
    Season("easter", "Easter", "#181327f2", "#d6beff", "#d6beff80", "#b78cff", "petal"),
    Season("summer", "Summer", "#1e170ff2", "#ffb347", "#ff8c3c73", "#ff8a3c", "leaf"),
    Season("fall", "Fall", "#1e130bf2", "#e2702a", "#ff9a3c73", "#e2702a", "leaf"),
    Season("halloween", "Halloween", "#170f22f2", "#ff8a2a", "#ff8a2a59", "#ff8a2a", "leaf"),
    Season("veterans", "Veterans Day", "#0c1222f2", "#f6f8fa", "#7896e680", "#ff4a5e", "snow"),
    Season("thanksgiving", "Thanksgiving", "#20140cf2", "#e8b54a", "#e8b54a59", "#e0703a", "leaf"),
)}
IDS = tuple(SEASONS)
# The look names, the way the Looks list shows them ("Seasonal (Auto)" first, then the calendar's order)
LOOK_NAMES = {AUTO: "Seasonal (Auto)", **{s.id: s.name for s in SEASONS.values()}}


def easter(year: int) -> _dt.date:
    """Easter Sunday (the Gregorian computus)."""
    a, b, c = year % 19, year // 100, year % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    m = (32 + 2 * e + 2 * i - h - k) % 7
    n = (a + 11 * h + 22 * m) // 451
    month = (h + m - 7 * n + 114) // 31
    day = (h + m - 7 * n + 114) % 31 + 1
    return _dt.date(year, month, day)


def thanksgiving(year: int) -> _dt.date:
    """The fourth Thursday of November."""
    first = _dt.date(year, 11, 1)
    return first + _dt.timedelta(days=(3 - first.weekday()) % 7 + 21)


def for_date(day: _dt.date) -> str:
    """The season or holiday a date falls in (holidays first)."""
    md = day.month * 100 + day.day
    sunday = easter(day.year)
    if sunday - _dt.timedelta(days=7) <= day <= sunday + _dt.timedelta(days=1):
        return "easter"
    if 207 <= md <= 214:
        return "valentines"
    if 201 <= md <= 229:
        return "black-history"
    if 1025 <= md <= 1031:
        return "halloween"
    if 1108 <= md <= 1111:
        return "veterans"
    feast = thanksgiving(day.year)  # (user 2026-12-24 "seasonal variants and holidays") its week, to the day itself
    if feast - _dt.timedelta(days=6) <= day <= feast:
        return "thanksgiving"
    if 1201 <= md <= 1226:
        return "christmas"
    if md >= 1230 or md <= 102:
        return "new-year"
    if md >= 1227 or md <= 131:
        return "winter"
    if md <= 531:
        return "spring"
    if md <= 831:
        return "summer"
    return "fall"


def resolve(season: str | None, today: _dt.date | None = None) -> Season | None:
    """The Season a look names ("auto" = today's)."""
    if not season:
        return None
    if season == AUTO:
        season = for_date(today or _dt.date.today())
    return SEASONS.get(season)


@lru_cache(maxsize=64)
def renderer(name: str):
    """A drawn piece of art (cap, corner or particle), loaded once."""
    from PySide6.QtSvg import QSvgRenderer

    path = FOLDER / f"{name}.svg"
    r = QSvgRenderer(str(path)) if path.is_file() else None
    return r if r is not None and r.isValid() else None


def ratio(name: str) -> float:
    """Width over height of the art's own shape (its viewBox)."""
    r = renderer(name)
    if r is None:
        return 1.0
    box = r.viewBoxF()
    return box.width() / box.height() if box.height() else 1.0


def draw(p, name: str, x: float, y: float, height: float, opacity: float = 1.0) -> float:
    """Draws a piece `height` tall at its own shape; returns its width."""
    from PySide6.QtCore import QRectF

    r = renderer(name)
    w = height * ratio(name)
    if r is None:
        return w
    p.save()
    p.setOpacity(p.opacity() * opacity)
    r.render(p, QRectF(x, y, w, height))
    p.restore()
    return w


CARD_TOP = 10.0  # the card's box starts this far down its picture: the topper rests on its top edge (cards never
CAP_H = 20.0     # change size, so the room comes from the picture's own top padding, never the words')
CORNER_H = 0.28  # the corner piece's height, a share of the card's (drawn under the words, partly past the corner)
CORNER_IN = 6.0  # how far it sits in from the bottom right corner
# A few faint particles in the card's quiet spots: (x share, y share, size)
SPOTS = ((0.52, 0.32, 12.0), (0.70, 0.64, 9.0), (0.86, 0.42, 11.0))


def decorate(p, season: Season, w: float, h: float, radius: float) -> None:
    """The topper, corner piece and particles, inside the card's picture (cards never change size)."""
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QPainterPath

    box = QPainterPath()
    box.addRoundedRect(QRectF(0, CARD_TOP, w, h - CARD_TOP), radius, radius)
    p.save()
    p.setClipPath(box)
    for sx, sy, size in SPOTS:
        draw(p, f"particle-{season.particle}", sx * w, sy * h, size, 0.22)
    p.restore()
    # the topper: repeated at its own shape and centred, resting on the top edge, kept off the round corners
    p.save()
    p.setClipRect(QRectF(radius * 0.6, 0, w - radius * 1.2, h))
    cap = f"{season.id}-cap"
    one = CAP_H * ratio(cap)
    count = int(w // one) + 2
    x = (w - count * one) / 2
    for _ in range(count):
        draw(p, cap, x, 0, CAP_H)
        x += one
    p.restore()
    corner = f"{season.id}-corner"
    ch = max(36.0, min(64.0, CORNER_H * h))
    cw = ch * ratio(corner)
    p.save()
    draw(p, corner, w - cw - CORNER_IN + 14, h - ch - CORNER_IN + 12, ch, 0.9)
    p.restore()
