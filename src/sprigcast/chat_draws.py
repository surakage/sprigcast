"""Two things viewers put Chat Bot points into, on every place at once:

* A ticket giveaway. A moderator types `!giveaway open` (or `!giveaway open 50 10`: 50 points a ticket, at most 10
  each). Viewers type `!ticket` (or `!ticket 5`); `!tickets` says how many they hold. `!giveaway draw` picks a
  winner, each ticket one chance (subscribers' and VIPs' tickets can count for more: `sub_luck`, `vip_luck`), and a
  winner's tickets leave so the next draw picks someone else. `!giveaway close` stops entries, `!giveaway cancel`
  gives every point back, `!giveaway end` ends it (points stay spent).
* A bet on an outcome. A moderator types `!bet open Will we win? | Yes | No`. Viewers type `!bet 1 100` (the
  choice's number, then how many points). `!bet lock` stops bets, `!bet win 1` pays the whole pool to the winning
  side, split by what each put in; `!bet cancel` gives every point back.

Both are kept in plugins-data/chat-bot-draws.json, so points put in are never lost to a restart. Logs never hold
names or words. Back Up copies the file; Clear cancels both (points go back).
"""

from __future__ import annotations

import json
import logging
import random
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

from sprigcast import community

log = logging.getLogger(__name__)

FILE = "chat-bot-draws.json"
WORDS = ("giveaway", "ticket", "tickets", "bet")
MOST_TICKETS = 1000  # one viewer
MOST_CHOICES = 5
DEFAULTS = {"giveaway": True, "bets": True, "ticket_cost": 10, "ticket_most": 10, "sub_luck": 1, "vip_luck": 1,
            "bet_most": 10000}
_LIMITS = {"ticket_cost": (0, 1_000_000), "ticket_most": (1, MOST_TICKETS), "sub_luck": (1, 10), "vip_luck": (1, 10),
           "bet_most": (1, 100_000_000)}


class Wallet:
    """What this needs from the Chat Bot's points (tests hand in their own)."""

    def __init__(self, spend: Callable[[str, int, str], bool], give: Callable[[str, int, str], Any], unit: str):
        self.spend, self.give, self.unit = spend, give, unit


def _int(value: Any, default: int, low: int, high: int) -> int:
    try:
        return max(low, min(high, int(value)))
    except (TypeError, ValueError):
        return default


class Draws:
    """One for the app (one()); tests make their own with a path (or None: memory only)."""

    def __init__(self, path: Any = "file", rnd=random):
        self._path: Path | None = community.data_file(FILE) if path == "file" else path
        self._rnd = rnd
        self._lock = threading.RLock()
        raw = community.load_json(self._path) if self._path is not None else {}
        raw = raw if isinstance(raw, dict) else {}
        self.settings = self._tidy(raw.get("settings"))
        self.giveaway: dict[str, Any] | None = raw.get("giveaway") if isinstance(raw.get("giveaway"), dict) else None
        self.bet: dict[str, Any] | None = raw.get("bet") if isinstance(raw.get("bet"), dict) else None

    @staticmethod
    def _tidy(raw: Any) -> dict[str, Any]:
        raw = raw if isinstance(raw, dict) else {}
        return {key: _int(raw.get(key), default, *_LIMITS[key]) if key in _LIMITS else bool(raw.get(key, default))
                for key, default in DEFAULTS.items()}

    def get(self) -> dict[str, Any]:
        """Settings, and what's running: giveaway {open, cost, most, tickets (all), people}, bet {title, choices:
        [{name, points, people}], locked}; None while there's none."""
        with self._lock:
            g, b = self.giveaway, self.bet
            return {"settings": dict(self.settings),
                    "giveaway": None if g is None else {
                        "open": g["open"], "cost": g["cost"], "most": g["most"], "people": len(g["tickets"]),
                        "tickets": sum(row["count"] for row in g["tickets"].values())},
                    "bet": None if b is None else {
                        "title": b["title"], "locked": b["locked"], "choices": [
                            {"name": name, "points": sum(row["points"] for row in b["bets"].values() if row["on"] == n),
                             "people": sum(1 for row in b["bets"].values() if row["on"] == n)}
                            for n, name in enumerate(b["choices"])]}}

    def apply(self, values: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            self.settings = self._tidy({**self.settings, **(values if isinstance(values, dict) else {})})
            self._save()
        return self.get()

    def _save(self) -> None:
        if self._path is not None:
            community.save_json(self._path, {"settings": self.settings, "giveaway": self.giveaway, "bet": self.bet})

    # the giveaway ------------------------------------------------------------------------------------------------
    def giveaway_open(self, cost: int | None = None, most: int | None = None) -> dict[str, Any]:
        """Start one (or open a closed one again, keeping its tickets and price)."""
        with self._lock:
            if self.giveaway is None:
                self.giveaway = {"open": True, "tickets": {},
                                 "cost": _int(cost, self.settings["ticket_cost"], *_LIMITS["ticket_cost"]),
                                 "most": _int(most, self.settings["ticket_most"], *_LIMITS["ticket_most"])}
                log.info("chat draws: a ticket giveaway opened")
            self.giveaway["open"] = True
            self._save()
            return self.giveaway

    def buy(self, who: dict[str, Any], count: int, wallet: Wallet) -> tuple[int, str]:
        """Tickets for a viewer: (how many they hold now, "" or why not: "closed", "most", "points")."""
        with self._lock:
            g = self.giveaway
            if g is None or not g["open"]:
                return 0, "closed"
            row = g["tickets"].get(who["key"]) or {"name": who["name"], "place": who["place"], "count": 0, "luck": 1}
            count = min(max(1, int(count)), g["most"] - row["count"])
            if count <= 0:
                return row["count"], "most"
            if g["cost"] and not wallet.spend(who["key"], g["cost"] * count, "!ticket"):
                return row["count"], "points"
            luck = max(self.settings["sub_luck"] if who.get("sub") else 1, self.settings["vip_luck"] if who.get("vip") else 1)
            row.update(name=who["name"], count=row["count"] + count, luck=luck)
            g["tickets"][who["key"]] = row
            self._save()
            return row["count"], ""

    def tickets_of(self, key: str) -> int:
        with self._lock:
            return ((self.giveaway or {}).get("tickets", {}).get(key) or {}).get("count", 0)

    def draw(self) -> dict[str, Any] | None:
        """A winner {key, name, place, count}, each ticket one chance (times their luck); their tickets leave. None
        with no tickets."""
        with self._lock:
            g = self.giveaway
            if g is None or not g["tickets"]:
                return None
            keys = list(g["tickets"])
            key = self._rnd.choices(keys, weights=[g["tickets"][k]["count"] * g["tickets"][k].get("luck", 1)
                                                   for k in keys])[0]
            row = g["tickets"].pop(key)
            self._save()
        log.info("chat draws: a giveaway winner drawn (%d still in)", len(keys) - 1)
        return {"key": key, "name": row["name"], "place": row["place"], "count": row["count"]}

    def giveaway_close(self) -> bool:
        with self._lock:
            if self.giveaway is None:
                return False
            self.giveaway["open"] = False
            self._save()
            return True

    def giveaway_end(self, wallet: Wallet | None = None) -> int:
        """End it. With a wallet every ticket still in is paid back (Cancel). How many people were still in."""
        with self._lock:
            g, self.giveaway = self.giveaway, None
            if g is None:
                return 0
            if wallet is not None and g["cost"]:
                for key, row in g["tickets"].items():
                    wallet.give(key, g["cost"] * row["count"], row["name"])
            self._save()
        log.info("chat draws: the giveaway ended (%d still in, %s)", len(g["tickets"]),
                 "points given back" if wallet is not None else "points kept")
        return len(g["tickets"])

    # the bet -----------------------------------------------------------------------------------------------------
    def bet_open(self, title: str, choices: list[str]) -> bool:
        """Start one. False while another runs, or with fewer than two choices."""
        choices = [" ".join(str(c).split())[:40] for c in choices if str(c).strip()][:MOST_CHOICES]
        with self._lock:
            if self.bet is not None or len(choices) < 2:
                return False
            self.bet = {"title": " ".join(str(title).split())[:120], "choices": choices, "locked": False, "bets": {}}
            self._save()
        log.info("chat draws: a bet opened with %d choices", len(choices))
        return True

    def place(self, who: dict[str, Any], choice: int, points: int, wallet: Wallet) -> tuple[int, str]:
        """Put points on a choice (1 for the first): (what they have on it now, "" or why not: "closed", "choice",
        "other" (they already picked another), "most", "points")."""
        with self._lock:
            b = self.bet
            if b is None or b["locked"]:
                return 0, "closed"
            if not 1 <= choice <= len(b["choices"]):
                return 0, "choice"
            row = b["bets"].get(who["key"])
            if row and row["on"] != choice - 1:
                return row["points"], "other"
            had = row["points"] if row else 0
            points = min(int(points), self.settings["bet_most"] - had)
            if points <= 0:
                return had, "most"
            if not wallet.spend(who["key"], points, "!bet"):
                return had, "points"
            b["bets"][who["key"]] = {"name": who["name"], "on": choice - 1, "points": had + points}
            self._save()
            return had + points, ""

    def bet_lock(self) -> bool:
        with self._lock:
            if self.bet is None:
                return False
            self.bet["locked"] = True
            self._save()
            return True

    def bet_settle(self, choice: int, wallet: Wallet) -> dict[str, Any] | None:
        """Pay the pool to the winning side, split by what each put in (whole points; what's left over from rounding
        goes to the biggest winner). With nobody on the winning side every bet is given back. {"choice" (its name),
        "pool", "winners", "top" (name, points won) or None, "returned"}; None when there's no bet or no such choice."""
        with self._lock:
            b = self.bet
            if b is None or not 1 <= choice <= len(b["choices"]):
                return None
            self.bet = None
            pool = sum(row["points"] for row in b["bets"].values())
            winners = {k: row for k, row in b["bets"].items() if row["on"] == choice - 1}
            out = {"choice": b["choices"][choice - 1], "pool": pool, "winners": len(winners), "top": None,
                   "returned": not winners and bool(b["bets"])}
            if not winners:
                for key, row in b["bets"].items():
                    wallet.give(key, row["points"], row["name"])
            else:
                side = sum(row["points"] for row in winners.values())
                pays = {k: pool * row["points"] // side for k, row in winners.items()}
                best = max(pays, key=lambda k: (pays[k], k))
                pays[best] += pool - sum(pays.values())
                for key, amount in pays.items():
                    wallet.give(key, amount, winners[key]["name"])
                out["top"] = (winners[best]["name"], pays[best])
            self._save()
        log.info("chat draws: a bet was settled (%d winners)", out["winners"])
        return out

    def bet_cancel(self, wallet: Wallet) -> int:
        """Every bet given back. How many."""
        with self._lock:
            b, self.bet = self.bet, None
            if b is None:
                return 0
            for key, row in b["bets"].items():
                wallet.give(key, row["points"], row["name"])
            self._save()
        log.info("chat draws: a bet was cancelled (%d given back)", len(b["bets"]))
        return len(b["bets"])

    # the file ----------------------------------------------------------------------------------------------------
    def backup(self, to_path: str | Path) -> None:
        with self._lock:
            data = {"settings": self.settings, "giveaway": self.giveaway, "bet": self.bet}
            Path(to_path).write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")

    def clear(self, wallet: Wallet) -> int:
        """Clear: the giveaway and the bet are cancelled, every point given back. How many people got points back."""
        return self.giveaway_end(wallet) + self.bet_cancel(wallet)


def _number(text: str) -> int | None:
    text = str(text).replace(",", "")
    return int(text) if text.isdigit() and len(text) <= 9 else None


def command(word: str, args: list[str], who: dict[str, Any], wallet: Wallet, book: Draws | None = None) -> str | None:
    """!giveaway, !ticket, !tickets and !bet in chat: the answer ("" for none), or None when the word isn't one (or
    that part is turned off). who: {key, name (as the bot says it), place, boss, sub, vip}."""
    if word not in WORDS:
        return None
    book = book or one()
    s, name, unit = book.settings, who["name"], wallet.unit
    first = args[0].lower() if args else ""
    if word == "bet":
        return _bet(book, first, args, who, wallet) if s["bets"] else None
    if not s["giveaway"]:
        return None
    if word == "tickets":
        have = book.tickets_of(who["key"])
        return f"{name}, you hold {have:,} ticket{'' if have == 1 else 's'}." if book.giveaway else ""
    if word == "ticket":
        if book.giveaway is None:
            return ""
        count = _number(first) if first else 1
        if not count:
            return f"{name}, type !ticket or !ticket 5."
        have, why = book.buy(who, count, wallet)
        cost = book.giveaway["cost"] if book.giveaway else 0
        if why == "closed":
            return "The giveaway is closed to new tickets."
        if why == "most":
            return f"{name}, you hold the most tickets one viewer can ({have:,})."
        if why == "points":
            return f"{name}, a ticket costs {cost:,} {unit}."
        return f"{name} holds {have:,} ticket{'' if have == 1 else 's'}. 🎟️"
    if not who.get("boss"):
        g = book.get()["giveaway"]
        if g is None or not g["open"]:
            return ""
        price = f"{g['cost']:,} {unit} each" if g["cost"] else "free"
        return f"A giveaway is open! Type !ticket to enter ({price}, up to {g['most']:,})."
    if first in ("open", "start"):
        numbers = [_number(a) for a in args[1:3]]
        g = book.giveaway_open(*(n for n in numbers if n is not None))
        price = f"{g['cost']:,} {unit} a ticket" if g["cost"] else "tickets are free"
        return f"🎟️ A giveaway is open! Type !ticket to enter: {price}, up to {g['most']:,} each."
    if book.giveaway is None:
        return "No giveaway is running. Start one with !giveaway open."
    if first == "draw":
        winner = book.draw()
        if winner is None:
            return "Nobody holds a ticket."
        where = f" ({winner['place'].title()})" if winner["place"] != who["place"] else ""
        return f"🎉 The winner is {winner['name']}{where}, with {winner['count']:,} " \
               f"ticket{'' if winner['count'] == 1 else 's'}!"
    if first == "close":
        book.giveaway_close()
        return "The giveaway is closed to new tickets. !giveaway draw picks a winner."
    if first == "cancel":
        book.giveaway_end(wallet)
        return f"The giveaway is cancelled. Everyone's {unit} are back."
    if first == "end":
        book.giveaway_end()
        return "The giveaway is over. Thanks for entering!"
    g = book.get()["giveaway"]
    return f"{g['tickets']:,} tickets from {g['people']:,} viewers. Try !giveaway draw, close, cancel or end."


def _bet(book: Draws, first: str, args: list[str], who: dict[str, Any], wallet: Wallet) -> str:
    name, unit, boss = who["name"], wallet.unit, bool(who.get("boss"))
    if boss and first in ("open", "start"):
        parts = [p.strip() for p in " ".join(args[1:]).split("|")]
        if len(parts) < 3 or not all(parts[:3]):
            return "Type !bet open Will we win? | Yes | No"
        if not book.bet_open(parts[0], parts[1:]):
            return "A bet is running already. !bet win 1 pays it out, !bet cancel gives the points back."
        return f"🎲 {book.bet['title']} " + " ".join(
            f"[{n}] {c}" for n, c in enumerate(book.bet["choices"], 1)) + f" · Type !bet 1 100 to put 100 {unit} on 1."
    running = book.get()["bet"]
    if running is None:
        return "No bet is running. Start one with !bet open Will we win? | Yes | No" if boss and first else ""
    if boss and first == "lock":
        book.bet_lock()
        return "Bets are locked. Good luck!"
    if boss and first == "cancel":
        book.bet_cancel(wallet)
        return f"The bet is cancelled. Everyone's {unit} are back."
    if boss and first in ("win", "pay", "result"):
        choice = _number(args[1]) if len(args) > 1 else None
        done = book.bet_settle(choice or 0, wallet)
        if done is None:
            return f"Type !bet win and the winning number (1 to {len(running['choices'])})."
        if done["returned"]:
            return f"{done['choice']} it is! Nobody picked it, so everyone's {unit} are back."
        if not done["winners"]:
            return f"{done['choice']} it is! Nobody had a bet in."
        top = done["top"]
        return f"{done['choice']} it is! {done['pool']:,} {unit} go to {done['winners']:,} " \
               f"winner{'' if done['winners'] == 1 else 's'}. Biggest win: {top[0]} with {top[1]:,}. 🎉"
    choice, points = (_number(first) if first else None), (_number(args[1]) if len(args) > 1 else None)
    if not choice or not points:
        line = " ".join(f"[{n}] {c['name']} ({c['points']:,})" for n, c in enumerate(running["choices"], 1))
        return f"{running['title']} {line}" + ("" if running["locked"] else " · !bet 1 100")
    have, why = book.place(who, choice, points, wallet)
    if why == "closed":
        return "Bets are locked."
    if why == "choice":
        return f"{name}, pick a number from 1 to {len(running['choices'])}."
    if why == "other":
        return f"{name}, you're already on another choice."
    if why == "most":
        return f"{name}, that's the most one viewer can bet ({have:,})."
    if why == "points":
        return f"{name}, you don't have that many {unit}."
    return f"{name} has {have:,} {unit} on {running['choices'][choice - 1]['name']}."


_ONE: dict[str, Draws] = {}
_ONE_LOCK = threading.Lock()


def one() -> Draws:
    with _ONE_LOCK:
        if "it" not in _ONE:
            _ONE["it"] = Draws()
        return _ONE["it"]
