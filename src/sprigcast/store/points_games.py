"""Points Games Card: the Chat Bot's points games on stream, for their big moments only.

The games themselves live in the Chat Bot (Tools › Chat Bot › Games: !roulette, !slots, !coinflip, !duel, !pot,
!bigwins) and answer in chat; this card is the opt-in picture (user 2026-12-17 chose chat only; 2026-12-23 "implement
all", "make sure it is lightweight"). Add Points Games Card (+ → Plugins) and it shows:
    a jackpot or three alike at the slots, and any win of 500 or more (roulette, coin flip, slots)
    a duel's winner
    an open pot with what's in it, how many are in and a vine for the time left; then its winner
Each for Card Seconds (8), then the card hides. Show Wins, Show Duels and Show Pots pick which.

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

PLUGIN = {"id": "points_games", "name": "Points Games Card", "version": 2, "adds": "Source",
          "platforms": ("twitch", "youtube", "kick"),
          "works_with": "The Chat Bot's points games (Twitch, YouTube and Kick chat)",
          "needs": ("The Chat Bot with Points and Games on (Tools › Chat Bot)",),
          "about": "Jackpots, big wins, duels and pots from the Chat Bot's points games, on stream for a moment.",
          "new": "Its store page lists what it needs."}

KIND = "points_games"
H = cards.H
W = 760
EYEBROWS = {"jackpot": "Jackpot", "slots": "Slots", "win": "Big Win", "duel": "Duel", "pot": "Pot Open",
            "pot_win": "Pot"}
WHICH = {"jackpot": "show_wins", "slots": "show_wins", "win": "show_wins", "duel": "show_duels", "pot": "show_pots",
         "pot_win": "show_pots"}


def _seconds(settings: dict[str, Any]) -> float:
    try:
        return max(1.0, min(60.0, float(settings.get("card_seconds", 8) or 8)))
    except (TypeError, ValueError):
        return 8.0


def showing(settings: dict[str, Any], now: float) -> tuple[str, str, str, float | None] | None:
    """(eyebrow, big, small, share of the pot's time left or None) while a moment is up, else None."""
    shown = chat_games.SHOWN
    kind = shown["kind"]
    if not kind or not settings.get(WHICH.get(kind, ""), True):
        return None
    if kind == "pot":
        ends, at = shown["ends"], shown["at"]
        if now >= ends:
            return None
        left = int(ends - now + 0.999)
        return (EYEBROWS[kind], shown["big"], f"{shown['small']} · {left}s",
                max(0.0, min(1.0, (ends - now) / max(1.0, ends - at))))
    if now - shown["at"] >= _seconds(settings):
        return None
    return EYEBROWS.get(kind, ""), shown["big"], shown["small"], None


def paint_fitted(eyebrow: str, big: str, small: str, share: float | None, settings: dict[str, Any],
                 detail: float = 1.0):
    look = cards.look_of(settings)
    shown = cards.Words(big, small, badge="hourglass" if share is not None else "gamepad", eyebrow=eyebrow,
                        vine=share)
    return cards.paint(cards.house(shown, look, 22, 48), shown, detail=detail, look=look)


@register(KIND)
class PointsGamesSource(Source):
    label = "Points Games Card"
    defaults = {"show_wins": True, "show_duels": True, "show_pots": True, "card_seconds": 8,
                "text_color": "#f2f7f3", "card_color": "#151c19e0", "accent_color": "#f2c14e", "font": "",
                "text_scale": 100, "corners": "leaf", "custom_look": ""}
    steps = (("What It Shows", ("show_wins", "show_duels", "show_pots", "card_seconds")),)
    labels = {"show_wins": "Show Big Wins", "show_duels": "Show Duels", "show_pots": "Show Pots",
              "card_seconds": "Card Seconds"}
    hints = {"show_wins": "Jackpots, Three Alike And Wins Of 500 Or More",
             "show_pots": "An Open Pot With A Timer, Then Its Winner"}
    ranges = {"card_seconds": (1, 60, 1, "s")}
    cards = (("Points Games Card", ("show_wins", "show_duels", "show_pots", "card_seconds")),)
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
        eyebrow, big, small, share = now
        vine = None if share is None else round(share, 2)  # a pot's vine moves in steps, not every frame
        key = (eyebrow, big, small, vine, cards.look_of(settings).key, self.detail)
        frame = self._card.picture(key, paint_fitted, eyebrow, big, small, vine, dict(settings), self.detail)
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
        return paint_fitted("Duel", "Moss beats Fern!", "Duel for 250 Leaves", None, settings, detail)
    if moment == "pot":
        return paint_fitted("Pot Open", "Pot: 1,200 Leaves", "4 in · !pot <bet> to join · 42s", 0.7, settings, detail)
    if moment == "pot_win":
        return paint_fitted("Pot", "Rue wins the pot!", "1,200 Leaves from 4 players", None, settings, detail)
    return paint_fitted("Jackpot", "Fern wins 1,500 Leaves!", "Three Sloths!", None, settings, detail)


moments.add(PointsGamesSource, (("jackpot", "Jackpot"), ("duel", "Duel"), ("pot", "Open Pot"),
                                ("pot_win", "Pot Winner")), _moment)
