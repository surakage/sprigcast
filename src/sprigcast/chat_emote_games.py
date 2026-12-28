"""Two whole-chat games played with emotes, both off until turned on:

* Emote Combo: chat sends the same emote, line after line, from different viewers. When the run ends at `min` lines
  or more the bot says how long it got ("🔥 12x Kappa combo!") and everyone who joined gets `prize` points.
* Emote Pyramid: one viewer builds a pyramid of one emote, a line at a time (1, 2, 3, 2, 1). At `min` wide or more,
  the last line finishes it: the bot cheers and the builder gets `prize` points. Anyone else's line breaks it.

A line counts when it is nothing but one emote, repeated: an emote the place (or 7TV, BTTV, FFZ) marked, or an emoji.
Words never count, so "lol lol lol" starts nothing. Kept in memory per place; settings in
plugins-data/chat-bot-emote-games.json. Logs never hold names or words.
"""

from __future__ import annotations

import logging
import threading
from pathlib import Path
from typing import Any

from sprigcast import community
from sprigcast.chat.automod import _emoji

log = logging.getLogger(__name__)

FILE = "chat-bot-emote-games.json"
DEFAULTS = {"combo": {"enabled": False, "min": 5, "prize": 10},
            "pyramid": {"enabled": False, "min": 3, "prize": 50}}
_LIMITS = {"combo": (3, 100), "pyramid": (2, 10)}
COMBO_QUIET_S = 60.0  # a combo nobody adds to for this long is over
MOST_NAMES = 200  # joiners remembered for one combo


def emote_line(message: Any) -> tuple[str, int]:
    """(the emote, how many times) when a line is only one emote repeated; ("", 0) otherwise."""
    text = str(getattr(message, "text", "") or "")
    tokens = text.split()
    if not tokens or len(tokens) > 30 or len(set(tokens)) != 1:
        return "", 0
    token = tokens[0]
    spans = getattr(message, "emotes", None) or ()
    marked = any(text[start:end + 1] == token for start, end, *_ in spans)
    if not marked and not all(_emoji(ch) or ch in "\u200d\ufe0f" for ch in token):
        return "", 0
    return token, len(tokens)


class EmoteGames:
    """One for the app (one()); tests make their own with a path (or None: memory only)."""

    def __init__(self, path: Any = "file"):
        self._path: Path | None = community.data_file(FILE) if path == "file" else path
        self._lock = threading.Lock()
        raw = community.load_json(self._path) if self._path is not None else {}
        self.settings = self._tidy(raw)
        self._combo: dict[str, dict[str, Any]] = {}  # place -> {"emote", "count", "who": {key: name}, "at"}
        self._pyramid: dict[str, dict[str, Any]] = {}  # place -> {"key", "emote", "widths": [1, 2, ...]}

    @staticmethod
    def _tidy(raw: Any) -> dict[str, dict[str, Any]]:
        raw = raw if isinstance(raw, dict) else {}
        out = {}
        for game, base in DEFAULTS.items():
            given = raw.get(game) if isinstance(raw.get(game), dict) else {}
            low, high = _LIMITS[game]
            try:
                least = max(low, min(high, int(given.get("min", base["min"]))))
                prize = max(0, min(1_000_000, int(given.get("prize", base["prize"]))))
            except (TypeError, ValueError):
                least, prize = base["min"], base["prize"]
            out[game] = {"enabled": bool(given.get("enabled", base["enabled"])), "min": least, "prize": prize}
        return out

    def get(self) -> dict[str, dict[str, Any]]:
        return {game: dict(row) for game, row in self.settings.items()}

    def apply(self, values: dict[str, Any]) -> dict[str, dict[str, Any]]:
        """Change settings: {"combo": {"enabled": True}, ...} (what isn't given stays)."""
        with self._lock:
            merged = {game: {**row, **(values.get(game) if isinstance(values.get(game), dict) else {})}
                      for game, row in self.settings.items()}
            self.settings = self._tidy(merged)
            if self._path is not None:
                community.save_json(self._path, self.settings)
        return self.get()

    def line(self, message: Any, key: str, name: str, now: float) -> list[dict[str, Any]]:
        """A chat line (not a command). What happened, for the Chat Bot to say and pay: a list of
        {"game": "combo", "emote", "count", "who": {key: name}, "prize"} and
        {"game": "pyramid", "emote", "width", "key", "name", "prize"}."""
        s = self.settings
        if not (s["combo"]["enabled"] or s["pyramid"]["enabled"]):
            return []
        place = str(getattr(message, "platform", "") or "")
        emote, count = emote_line(message)
        out: list[dict[str, Any]] = []
        with self._lock:
            if s["combo"]["enabled"]:
                done = self._combo_line(place, emote if count == 1 else "", key, name, now)
                if done:
                    out.append(done)
            if s["pyramid"]["enabled"]:
                done = self._pyramid_line(place, emote, count, key, name)
                if done:
                    out.append(done)
        return out

    def _combo_end(self, place: str) -> dict[str, Any] | None:
        run = self._combo.pop(place, None)
        if run is None or run["count"] < self.settings["combo"]["min"] or len(run["who"]) < 2:
            return None  # (one viewer repeating an emote alone is no combo)
        log.info("emote games: a %d-line combo ended on %s", run["count"], place)
        return {"game": "combo", "emote": run["emote"], "count": run["count"], "who": run["who"],
                "prize": self.settings["combo"]["prize"]}

    def _combo_line(self, place: str, emote: str, key: str, name: str, now: float) -> dict[str, Any] | None:
        run = self._combo.get(place)
        if run is not None and (emote != run["emote"] or now - run["at"] > COMBO_QUIET_S):
            done = self._combo_end(place)
            if emote:
                self._combo[place] = {"emote": emote, "count": 1, "who": {key: name}, "at": now, "last": key}
            return done
        if not emote:
            return None
        if run is None:
            self._combo[place] = {"emote": emote, "count": 1, "who": {key: name}, "at": now, "last": key}
        elif run["last"] != key:  # the same viewer twice in a row adds nothing (and breaks nothing)
            run["count"] += 1
            run["at"], run["last"] = now, key
            if len(run["who"]) < MOST_NAMES:
                run["who"][key] = name
        return None

    def tick(self, now: float) -> list[dict[str, Any]]:
        """Once a second: combos gone quiet end (and are said)."""
        if not self._combo:
            return []
        with self._lock:
            quiet = [place for place, run in self._combo.items() if now - run["at"] > COMBO_QUIET_S]
            return [{**done, "place": place} for place in quiet if (done := self._combo_end(place))]

    def _pyramid_line(self, place: str, emote: str, count: int, key: str, name: str) -> dict[str, Any] | None:
        build = self._pyramid.get(place)
        if build is not None and build["key"] == key and emote == build["emote"]:
            widths = build["widths"]
            peak = max(widths)
            rising = widths[-1] == peak and widths == list(range(1, peak + 1))
            if rising and count == peak + 1 and count <= _LIMITS["pyramid"][1]:
                widths.append(count)
                return None
            if count == widths[-1] - 1 and peak >= 2:  # coming down
                widths.append(count)
                if count == 1:
                    del self._pyramid[place]
                    if peak >= self.settings["pyramid"]["min"]:
                        log.info("emote games: a %d-wide pyramid was built on %s", peak, place)
                        return {"game": "pyramid", "emote": emote, "width": peak, "key": key, "name": name,
                                "prize": self.settings["pyramid"]["prize"]}
                return None
        # anything else breaks what was being built; a single emote starts a new one
        self._pyramid.pop(place, None)
        if emote and count == 1:
            self._pyramid[place] = {"key": key, "emote": emote, "widths": [1]}
        return None

    def reset(self) -> None:
        with self._lock:
            self._combo.clear()
            self._pyramid.clear()


def words(done: dict[str, Any], unit: str = "") -> str:
    """What the bot says for one thing line() or tick() gave back."""
    prize = f" +{done['prize']:,} {unit}" if done["prize"] and unit else ""
    if done["game"] == "combo":
        each = f"{prize} each" if prize else ""
        return f"🔥 {done['count']}x {done['emote']} combo from {len(done['who'])} chatters!{each}"
    return f"🔺 {done['name']} built a {done['width']}-wide {done['emote']} pyramid!{prize}"


_ONE: dict[str, EmoteGames] = {}
_ONE_LOCK = threading.Lock()


def one() -> EmoteGames:
    with _ONE_LOCK:
        if "it" not in _ONE:
            _ONE["it"] = EmoteGames()
        return _ONE["it"]
