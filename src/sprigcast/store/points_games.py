"""Points Games Card: the Chat Bot's points games on stream, for their big moments only.

The games themselves live in the Chat Bot (Tools › Chat Bot › Games: !roulette, !slots, !coinflip, !duel, !pot,
!bigwins) and answer in chat; this card is the opt-in picture (user 2026-12-17 chose chat only; 2026-12-23 "implement
all", "make sure it is lightweight"). Add Points Games Card (+ → Plugins) and it shows:
    a jackpot or three alike at the slots, and any win of 500 or more (roulette, coin flip, slots)
    a duel's winner
    an open pot with what's in it, how many are in and a vine for the time left; then its winner
    a heist's crew gathering (with its vine), then how many made it out (user 2026-12-28, the chat bot review)
    an Emote Bingo while it's open (with its vine), then who found the emote
Each for Card Seconds (8), then the card hides. Show Wins (with Emote Bingo), Show Duels and Show Pots (with
heists) pick which.

A viewer's partner critter (partners.py, user 2026-12-25) stands beside the card: its still picture hops for a
moment at a win, and a duel's loser droops beside the winner (tilted, a little faded). A viewer with no partner gets
no critter. Only the critter's one small picture is read (kept, PARTNER_KEEP), never its whole film.

Light: nothing is drawn between moments. The card reads chat_games.SHOWN (swapped whole by the games) and paints
only when its words change: once per moment, and once a second while a pot is open. With the card in no bloom
nothing runs at all.

A SprigCast store plugin: add it from Tools → Plugin store.
"""

from __future__ import annotations

import logging
import time
from typing import Any

import numpy as np

from sprigcast import chat_games
from sprigcast.core import cards, moments, painted
from sprigcast.core.source import Source, register

log = logging.getLogger(__name__)

PLUGIN = {"id": "points_games", "name": "Points Games Card", "version": 7, "adds": "Source",
          "platforms": ("twitch", "youtube", "kick"),
          "works_with": "The Chat Bot's points games (Twitch, YouTube and Kick chat)",
          "needs": ("The Chat Bot with Points and Games on (Tools › Chat Bot)",),
          "about": "Jackpots, big wins, duels and pots from the Chat Bot's points games, on stream for a moment.",
          "new": "What the card shows is picked with cards. "
                 "Before: each one was a line that began with Show."}

KIND = "points_games"
H = cards.H
W = 760
EYEBROWS = {"jackpot": "Jackpot", "slots": "Slots", "win": "Big Win", "duel": "Duel", "pot": "Pot Open",
            "pot_win": "Pot", "heist": "Heist", "heist_win": "Heist", "heist_lost": "Heist", "bingo": "Emote Bingo",
            "bingo_win": "Bingo"}
WHICH = {"jackpot": "show_wins", "slots": "show_wins", "win": "show_wins", "duel": "show_duels", "pot": "show_pots",
         "pot_win": "show_pots", "heist": "show_pots", "heist_win": "show_pots", "heist_lost": "show_pots",
         "bingo": "show_wins", "bingo_win": "show_wins"}
TIMED = ("pot", "heist", "bingo")  # open with a vine for the time left


def _seconds(settings: dict[str, Any]) -> float:
    try:
        return max(1.0, min(60.0, float(settings.get("card_seconds", 8) or 8)))
    except (TypeError, ValueError):
        return 8.0


HOP_S = 1.2  # a cheering partner hops for this long, in HOP_STEPS pictures (then it stands still: no more painting)
HOP_STEPS = 12
PARTNER_KEEP = 6  # partner pictures kept (a few viewers' critters)
_PICTURES: dict[str, Any] = {}


def partner_picture(critter: str):
    """A partner critter's still picture (QImage), read once and kept; None when it has none."""
    if critter in _PICTURES:
        return _PICTURES[critter]
    from PySide6.QtGui import QImage

    from sprigcast import plugin_store

    image = QImage(str(plugin_store.STORE_DIR / "assets" / "critters" / f"{critter}.webp"))
    while len(_PICTURES) >= PARTNER_KEEP:
        _PICTURES.pop(next(iter(_PICTURES)))
    _PICTURES[critter] = None if image.isNull() else image
    return _PICTURES[critter]


def pals_of(shown: dict[str, Any], now: float) -> tuple:
    """((critter, move, touch, hop step), ...) for the moment's partners: a cheer hops through its steps, then rests
    on step 0; a droop has none."""
    step = int((now - shown["at"]) / HOP_S * HOP_STEPS)
    step = step if 0 <= step < HOP_STEPS else 0
    return tuple((str(c.get("critter") or ""), str(c.get("move") or "cheer"), str(c.get("touch") or ""),
                  step if c.get("move") == "cheer" else 0) for c in shown.get("partners") or () if c.get("critter"))


def showing(settings: dict[str, Any], now: float) -> tuple[str, str, str, float | None, tuple] | None:
    """(eyebrow, big, small, share of the pot's time left or None, partners (pals_of)) while a moment is up, else
    None."""
    shown = chat_games.SHOWN
    kind = shown["kind"]
    if not kind or not settings.get(WHICH.get(kind, ""), True):
        return None
    if kind in TIMED:
        ends, at = shown["ends"], shown["at"]
        if now >= ends:
            return None
        left = int(ends - now + 0.999)
        return (EYEBROWS[kind], shown["big"], f"{shown['small']} · {left}s",
                max(0.0, min(1.0, (ends - now) / max(1.0, ends - at))), ())
    if now - shown["at"] >= _seconds(settings):
        return None
    pals = pals_of(shown, now) if settings.get("show_partners", True) else ()
    return EYEBROWS.get(kind, ""), shown["big"], shown["small"], None, pals


def paint_fitted(eyebrow: str, big: str, small: str, share: float | None, settings: dict[str, Any],
                 detail: float = 1.0, pals: tuple = ()):
    look = cards.look_of(settings)
    shown = cards.Words(big, small, badge="hourglass" if share is not None else "gamepad", eyebrow=eyebrow,
                        vine=share)
    card = cards.paint(cards.house(shown, look, 22, 48), shown, detail=detail, look=look)
    pictures = [(partner_picture(c), move, touch, step) for c, move, touch, step in pals]
    pictures = [x for x in pictures if x[0] is not None]
    return with_partners(card, pictures, look) if pictures else card


TOUCH_INK = {"glow": "#fff1a8", "sparkle": "#ffffff", "trail": "#9fe8ff", "crown": "#f2c14e"}


def with_partners(card, pictures: list, look):
    """The card with the partners standing at its left, each in a square as tall as the card: the first (the winner)
    nearest the card. A cheer hops (step 0..HOP_STEPS), a droop leans and fades a little. touch: a soft glow, a few
    sparkles, a crown or a trail (cosmetic, from their bond)."""
    import math

    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QImage, QPainter, QPolygonF, QRadialGradient

    side = card.height()
    out = QImage(card.width() + side * len(pictures), side, QImage.Format.Format_ARGB32_Premultiplied)
    out.fill(Qt.GlobalColor.transparent)
    p = QPainter(out)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    for n, (image, move, touch, step) in enumerate(pictures):
        x0 = side * (len(pictures) - 1 - n)
        fit = side * 0.7  # room above for its hop and its crown or sparkles, all inside the picture (Test cut them)
        scale = fit / max(image.width(), image.height())
        w, h = image.width() * scale, image.height() * scale
        hop = math.sin(math.pi * (step % (HOP_STEPS // 2)) / (HOP_STEPS // 2)) * side * 0.1 if step else 0.0
        cx, foot = x0 + side / 2, side * (0.88 if move == "droop" else 0.96) - hop  # a lean dips a corner
        ink = TOUCH_INK.get(touch)
        if touch == "glow" or touch == "trail":
            glow = QRadialGradient(QPointF(cx, foot - h / 2), w * 0.62)
            colour = QColor(ink)
            colour.setAlpha(110)
            glow.setColorAt(0, colour)
            colour.setAlpha(0)
            glow.setColorAt(1, colour)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(glow)
            p.drawEllipse(QPointF(cx, foot - h / 2), w * 0.62, h * 0.62)
        p.save()
        p.translate(cx, foot)
        if move == "droop":
            p.rotate(-10)
            p.setOpacity(0.78)
        p.drawImage(QRectF(-w / 2, -h, w, h), image)
        p.restore()
        p.setOpacity(1.0)
        if touch == "sparkle" or (touch == "crown" and move == "cheer"):
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(ink))
            if touch == "crown":
                top, half = foot - h - side * 0.02, side * 0.12
                p.drawPolygon(QPolygonF([QPointF(cx - half, top), QPointF(cx - half, top - half * 0.9),
                                         QPointF(cx - half / 2, top - half * 0.45), QPointF(cx, top - half),
                                         QPointF(cx + half / 2, top - half * 0.45), QPointF(cx + half, top - half * 0.9),
                                         QPointF(cx + half, top)]))
            else:
                for k, (dx, dy) in enumerate(((-0.38, -0.8), (0.4, -0.62), (0.3, -0.98))):
                    r = side * (0.025 + 0.012 * ((step + k) % 3))
                    p.drawEllipse(QPointF(cx + dx * w, foot + dy * h), r, r)
    p.drawImage(side * len(pictures), 0, card)
    p.end()
    return out


@register(KIND)
class PointsGamesSource(Source):
    label = "Points Games Card"
    defaults = {"show_wins": True, "show_duels": True, "show_pots": True, "show_partners": True, "card_seconds": 8,
                "text_color": "#f2f7f3", "card_color": "#151c19e0", "accent_color": "#f2c14e", "font": "",
                "text_scale": 100, "corners": "leaf", "custom_look": ""}
    # (Petal's plugins11 layout, user "Looks good" 2026-12-27; Petal's check 421) one step: Quick Start holds how long
    # the card shows, then the four Show switches in their own What Shows panel, since they decide what the card does
    steps = (("Quick Start", ("card_seconds", "show_wins", "show_duels", "show_pots", "show_partners")),)
    step_bars = {"show_wins": "What Shows"}
    switch_cards = {"show_wins": "trophy", "show_duels": "swords", "show_pots": "cup", "show_partners": "bug"}
    labels = {"show_wins": "Big Wins", "show_duels": "Duels", "show_pots": "Pots", "show_partners": "Partner Critters",
              "card_seconds": "Show Card For"}
    hints = {"show_wins": "Jackpots, Wins Of 500 Or More And Emote Bingo",
             "show_pots": "Pots And Heists With A Timer, Then Who Won",
             "show_partners": "A Viewer's Partner Critter Cheers Beside Their Win"}
    ranges = {"card_seconds": (1, 60, 1, "s")}
    cards = (("Points Games Card", ("show_wins", "show_duels", "show_pots", "show_partners", "card_seconds")),)
    units = {"card_seconds": "s"}
    sleeps = True
    keeps_picture = True
    sharp = True
    own_sprig = (W, H)
    own_sprig_corner = "top_left"
    own_sprig_height = 0.12
    channel_order = painted.Frame.channel_order

    def __init__(self, source_id: str, settings: dict[str, Any]):
        super().__init__(source_id, settings)
        self._frame = painted.Frame()
        self._card = painted.Aside(self._frame)
        self._hidden_key: tuple | None = None
        self._w = W
        self.status = "ok"

    @property
    def size(self) -> tuple[int, int]:
        return self._w, H

    def update(self, settings: dict[str, Any]) -> None:
        super().update(settings)
        self._hidden_key = None
        self._card.forget()

    def sleep(self) -> None:
        self._frame.release()

    def video_frame(self) -> np.ndarray | None:
        settings = self.settings
        now = showing(settings, time.monotonic())
        if now is None:
            key = ("hidden", self._w)
            if key == self._hidden_key:
                return None  # nothing changed: no work at all
            self._hidden_key = key
            self._card.drop()
            self._frame.release()
            return painted.clear_frame(self._w, H)
        self._hidden_key = None
        eyebrow, big, small, share, pals = now
        vine = None if share is None else round(share, 2)  # a pot's vine moves in steps, not every frame
        key = (eyebrow, big, small, vine, pals, cards.look_of(settings).key, self.detail)
        frame = self._card.picture(key, paint_fitted, eyebrow, big, small, vine, dict(settings), self.detail, pals)
        if frame is not None:
            self._w = self._card.width(frame)
        return frame


# (user 2026-12-05) Source.sample: its look in Build and Preview while no game is on
def _sample(cls, settings: dict[str, Any]):
    return paint_fitted("Jackpot", "Fern wins 1,500 Leaves!", "Three Sloths!", None, settings)


PointsGamesSource.sample = classmethod(_sample)


# Right-click > Preview (user 2026-12-22): each moment as the games show it -------------------------------------


def _moment(settings, moment, _gone, detail, _size):
    if moment == "duel":
        return paint_fitted("Duel", "Moss beats Fern!", "Duel for 250 Leaves", None, settings, detail,
                            (("pilfurr", "cheer", "", 0), ("moplet", "droop", "", 0)))
    if moment == "pot":
        return paint_fitted("Pot Open", "Pot: 1,200 Leaves", "4 in · !pot <bet> to join · 42s", 0.7, settings, detail)
    if moment == "pot_win":
        return paint_fitted("Pot", "Rue wins the pot!", "1,200 Leaves from 4 players", None, settings, detail)
    if moment == "heist":
        return paint_fitted("Heist", "Heist: 3 in the crew", "600 Leaves at stake · !heist <bet> to join · 38s", 0.6,
                            settings, detail)
    if moment == "heist_win":
        return paint_fitted("Heist", "2 of 3 made it out!", "Heist · 600 Leaves at stake", None, settings, detail,
                            (("moplet", "cheer", "", 3),))
    if moment == "bingo_win":
        return paint_fitted("Bingo", "Rue found it!", "Emote Bingo · 200 Leaves", None, settings, detail,
                            (("pilfurr", "cheer", "", 3),))
    return paint_fitted("Jackpot", "Fern wins 1,500 Leaves!", "Three Sloths!", None, settings, detail,
                        (("moplet", "cheer", "sparkle", 3),))


moments.add(PointsGamesSource, (("jackpot", "Jackpot"), ("duel", "Duel"), ("pot", "Open Pot"),
                                ("pot_win", "Pot Winner"), ("heist", "Heist Crew"), ("heist_win", "Heist Getaway"),
                                ("bingo_win", "Emote Bingo Winner")), _moment)
