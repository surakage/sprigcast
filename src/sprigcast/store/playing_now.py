"""Playing now: the category (game) you're streaming in, in a small card, kept up to date by itself.

Add Playing Now (+ → Plugins → Playing Now): it gets a sprig of its own with the card at the top left of your bloom.
It reads your category from Twitch (or Kick: From) with the sign-in SprigCast already has for Stream details, about
once a minute and only while a Playing now card is in your garden, so a change in Stream details (or on the
platform's own site) shows by itself. Text: your own words instead ("Just chatting with you all"). With nothing to
show (no category, not signed in) the card hides.

The card is SprigCast's clock card with a controller, drawn only when the category changes.

A SprigCast store plugin: add it from Tools → Plugin store.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Any

import numpy as np

from sprigcast.core import cards, moments, painted
from sprigcast.core.source import Source, register

log = logging.getLogger(__name__)

PLUGIN = {"id": "playing_now", "name": "Playing Now", "version": 73, "adds": "Source",
          "platforms": ("twitch", "kick"),
          "works_with": "Twitch or Kick category",
          "about": "The category (game) you're streaming in, from Twitch or Kick, kept up to date by itself.",
          "new": "A long game name keeps clear of the card's edges. "
                 "Before: it touched the bottom edge."}

KIND = "playing_now"
H = cards.H
W = 560
LOOK_EVERY_MS = 5000
READ_EVERY_S = 60.0
FROM = (("twitch", "Twitch"), ("kick", "Kick"))


def _read_name(where: str) -> str:
    """The category every plugin shares (sprigcast/channel_info.py: one read a minute for them all)."""
    from sprigcast import channel_info

    return channel_info.category(where).name


READERS = {"twitch": lambda: _read_name("twitch"), "kick": lambda: _read_name("kick")}


class Category:
    def __init__(self):
        self.lock = threading.Lock()
        self.name = ""
        self.where = ""
        self.read_at = -1e9
        self.busy = False

    def want(self, where: str) -> None:
        with self.lock:
            if where != self.where:
                self.where, self.name, self.read_at = where, "", -1e9
            if self.busy or time.monotonic() - self.read_at < READ_EVERY_S:
                return
            self.busy = True
        threading.Thread(target=self._read, args=(where,), name="playing-now", daemon=True).start()

    def _read(self, where: str) -> None:
        try:
            name = READERS.get(where, READERS["twitch"])()
        except Exception as exc:  # noqa: BLE001 (signed out, offline: the card hides, tried again later)
            log.info("playing now: couldn't read the category: %s", type(exc).__name__)
            name = ""
        with self.lock:
            if where == self.where:
                self.name = name.strip()[:80]
            self.read_at, self.busy = time.monotonic(), False


CATEGORY = Category()


def look_now(api) -> None:
    if api is None:
        return
    found = [s for s in api.col.sources if s.kind == KIND and not str(s.settings.get("text", "")).strip()]
    if found:
        CATEGORY.want(str(found[0].settings.get("from", "twitch")))


def _window_api():
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    for widget in app.topLevelWidgets() if app is not None else []:
        if isinstance(getattr(type(widget), "api", None), property) and getattr(widget, "control", None) is not None:
            try:
                return widget.api
            except Exception:
                return None
    return None


def _make_timer():
    from PySide6.QtCore import QTimer

    timer = QTimer()
    timer.setInterval(LOOK_EVERY_MS)
    timer.timeout.connect(lambda: look_now(_window_api()))
    timer.start()
    return timer


_TIMER = None
try:
    from PySide6.QtWidgets import QApplication as _App

    if _App.instance() is not None:
        _TIMER = _make_timer()
except Exception:  # pragma: no cover
    log.debug("playing now: no timer", exc_info=True)


def shown_text(settings: dict[str, Any]) -> str:
    own = str(settings.get("text", "") or "").strip()
    return own or CATEGORY.name


def paint_fitted(big: str, small: str, settings: dict[str, Any], detail: float = 1.0):
    look = cards.look_of(settings)
    shown = cards.Words(big, small, small_on_top=True, badge="gamepad")
    return cards.paint(cards.house(shown, look, 22, 40), shown, detail=detail, look=look)


@register(KIND)
class PlayingNowSource(Source):
    label = "Playing Now"
    defaults = {"from": "twitch", "text": "", "label": "Playing now",
                "text_color": "#f2f7f3", "card_color": "#151c19e0", "accent_color": "#4fd88f", "font": "",
                "text_scale": 100, "corners": "leaf", "custom_look": ""}
    choices = {"from": FROM}
    # (user 2026-12-22, Petal's step pages) numbered steps; the look keys go to Pick a Look by themselves
    # (user 2026-12-27 "Looks good" on Petal's plugins11) Quick Start; (Petal 12-31) no step for a lone row
    steps = (("Quick Start", ("from", "label", "text")),)
    labels = {"from": "Game From", "text": "Your Own Words", "label": "Small Words Above"}
    hints = {"text": "Empty: the Game From Your Stream Details"}
    # (user 2026-12-05 "all plugins need a v1 makeover") titled cards on Settings, units beside the boxes
    cards = (("Game", ("from", "text", "label")),)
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
        big = shown_text(settings)
        if not big:
            key = ("hidden", self._w)
            if key == self._hidden_key:
                return None
            self._hidden_key = key
            self._card.drop()
            self._frame.release()
            return painted.clear_frame(self._w, H)
        self._hidden_key = None
        small = str(settings.get("label", "") or "").strip()
        key = (big, small, cards.look_of(settings).key, self.detail)
        frame = self._card.picture(key, paint_fitted, big, small, dict(settings), self.detail)
        if frame is not None:
            self._w = self._card.width(frame)
        return frame


# (user 2026-12-05 "a preview feature to see the plugin while editing and also ... in the canvas") Source.sample
def _sample(cls, settings: dict[str, Any]):
    """The game being played: its Preview and its look in Build before the category is known."""
    return paint_fitted(str(settings.get("text", "") or "").strip() or "Stardew Valley", "Playing now", settings)


PlayingNowSource.sample = classmethod(_sample)


# Right-click > Preview (user 2026-12-22): this plugin's own moments ---------------------------------------------


def _moment(settings, moment, _gone, detail, _size):
    game = "The Legend of the Very Long Sloth Adventure" if moment == "long" else "Stardew Valley"
    return paint_fitted(game, str(settings.get("label", "") or "").strip(), settings, detail)


moments.add(PlayingNowSource, (("game", "Game Picked"), ("long", "Long Game Name")), _moment)
