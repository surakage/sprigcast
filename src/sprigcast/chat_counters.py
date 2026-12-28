"""Counters for anything (wins, deaths in a run, "times chat said pog"): `!count name` shows one, moderators change it
(`!count name +1`, `-1`, `+5`, `set 10`, `reset`), `!count add name` and `!count remove name` make and drop one, and
`!counts` is the board. A reply can show one with {count:name}.

Kept in plugins-data/chat-bot-counters.json: {"month", "counters": {name: {"value", "monthly"}}}. A counter with
Monthly Reset on starts from 0 when a new month begins. Back Up copies the file, Clear empties it.
"""

from __future__ import annotations

import json
import logging
import re
import threading
import time
from pathlib import Path
from typing import Any

from sprigcast import community

log = logging.getLogger(__name__)

FILE = "chat-bot-counters.json"
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,24}$")
MOST = 100
BIGGEST = 999_999_999
BOARD_MOST = 10


class Counters:
    """One for the app (one()); tests make their own with a path (or None: memory only)."""

    def __init__(self, path: Any = "file", month=lambda: time.strftime("%Y-%m")):
        self._path: Path | None = community.data_file(FILE) if path == "file" else path
        self._month = month
        self._lock = threading.Lock()
        self._data: dict[str, Any] | None = None

    def _load(self) -> dict[str, Any]:
        """The counters, with a new month's resets done (the lock is held)."""
        if self._data is None:
            raw = community.load_json(self._path) if self._path is not None else {}
            rows = raw.get("counters") if isinstance(raw, dict) else None
            self._data = {"month": str(raw.get("month") or "") if isinstance(raw, dict) else "", "counters": {
                str(name): {"value": _number(row.get("value")), "monthly": bool(row.get("monthly"))}
                for name, row in (rows.items() if isinstance(rows, dict) else ())
                if isinstance(row, dict) and NAME_RE.match(str(name))}}
        month = self._month()
        if self._data["month"] != month:
            reset = [n for n, row in self._data["counters"].items() if row["monthly"] and row["value"]]
            if self._data["month"] and reset:
                for name in reset:
                    self._data["counters"][name]["value"] = 0
                log.info("chat counters: a new month, %d counters start from 0", len(reset))
            self._data["month"] = month
            self._save()
        return self._data

    def _save(self) -> None:
        if self._path is not None and self._data is not None:
            community.save_json(self._path, {"month": self._data["month"], "counters": {
                n: dict(row) for n, row in self._data["counters"].items()}})

    def all(self) -> list[dict[str, Any]]:
        """Every counter, biggest first: {name, value, monthly}."""
        with self._lock:
            rows = [{"name": n, **row} for n, row in self._load()["counters"].items()]
        return sorted(rows, key=lambda r: (-r["value"], r["name"]))

    def value(self, name: str) -> int | None:
        with self._lock:
            row = self._load()["counters"].get(str(name).lower())
            return row["value"] if row else None

    def add(self, name: str, monthly: bool = False) -> None:
        """Make a counter (at 0). Raises ValueError worded for the window and chat."""
        name = str(name or "").strip().lower()
        if not NAME_RE.match(name):
            raise ValueError("A counter's name is letters, numbers, - or _ (up to 25).")
        with self._lock:
            counters = self._load()["counters"]
            if name in counters:
                raise ValueError(f"There's a {name} counter already.")
            if len(counters) >= MOST:
                raise ValueError(f"That's the most counters ({MOST}). Remove one first.")
            counters[name] = {"value": 0, "monthly": bool(monthly)}
            self._save()
        log.info("chat counters: one added (%d now)", len(counters))

    def remove(self, name: str) -> bool:
        with self._lock:
            gone = self._load()["counters"].pop(str(name).lower(), None) is not None
            if gone:
                self._save()
        return gone

    def change(self, name: str, by: int | None = None, to: int | None = None, monthly: bool | None = None) -> int:
        """Add `by` (or set `to`), and/or set Monthly Reset. The new value. Raises KeyError when there's none."""
        with self._lock:
            row = self._load()["counters"][str(name).lower()]
            if to is not None:
                row["value"] = _number(to)
            if by is not None:
                row["value"] = _number(row["value"] + int(by))
            if monthly is not None:
                row["monthly"] = bool(monthly)
            self._save()
            return row["value"]

    def backup(self, to_path: str | Path) -> int:
        """Back Up: a .json copy at to_path. How many counters it holds. Raises OSError."""
        with self._lock:
            data = self._load()
            copy = {"month": data["month"], "counters": {n: dict(r) for n, r in data["counters"].items()}}
        Path(to_path).write_text(json.dumps(copy, ensure_ascii=False, indent=1), encoding="utf-8")
        return len(copy["counters"])

    def clear(self) -> int:
        """Clear: every counter goes. How many went."""
        with self._lock:
            counters = self._load()["counters"]
            gone = len(counters)
            counters.clear()
            self._save()
        log.info("chat counters: cleared (%d)", gone)
        return gone


def _number(value: Any) -> int:
    try:
        return max(0, min(BIGGEST, int(value)))
    except (TypeError, ValueError):
        return 0


_STEP = re.compile(r"^[+-]\d{0,9}$")


def command(word: str, args: list[str], boss: bool, book: Counters | None = None) -> str | None:
    """!count and !counts in chat: the answer ("" for none), or None when the word isn't one of them. boss: a
    moderator or the streamer (only they change, make or remove counters)."""
    if word not in ("count", "counts"):
        return None
    book = book or one()
    if word == "counts" or not args:
        rows = book.all()[:BOARD_MOST]
        return " | ".join(f"{r['name']}: {r['value']:,}" for r in rows) if rows else ""
    first = args[0].lower()
    try:
        if first in ("add", "remove") and len(args) > 1:
            if not boss:
                return ""
            name = args[1].lower()
            if first == "add":
                book.add(name, monthly=len(args) > 2 and args[2].lower() == "monthly")
                return f"Counter {name} added."
            return f"Counter {name} removed." if book.remove(name) else f"There's no {name} counter."
        if book.value(first) is None:
            return f"There's no {first} counter." if boss else ""
        if len(args) > 1 and boss:
            step = args[1].lower()
            if step == "reset":
                book.change(first, to=0)
            elif step == "set" and len(args) > 2 and args[2].isdigit():
                book.change(first, to=int(args[2]))
            elif _STEP.match(step):
                book.change(first, by=int(step) if len(step) > 1 else int(step + "1"))
            else:
                return f"Try !count {first} +1, -1, set 10 or reset."
        return f"{first}: {book.value(first):,}"
    except ValueError as exc:
        return str(exc)


_FILL = re.compile(r"\{count:([a-z0-9_-]{1,25})\}", re.IGNORECASE)


def fill(text: str, book: Counters | None = None) -> str:
    """{count:name} in a reply becomes that counter's number (left as typed when there's no such counter)."""
    if "{count:" not in text.lower():
        return text
    book = book or one()

    def number(match: re.Match) -> str:
        value = book.value(match.group(1))
        return match.group(0) if value is None else f"{value:,}"

    return _FILL.sub(number, text)


_ONE: dict[str, Counters] = {}
_ONE_LOCK = threading.Lock()


def one() -> Counters:
    with _ONE_LOCK:
        if "it" not in _ONE:
            _ONE["it"] = Counters()
        return _ONE["it"]
