"""The viewer queue (viewer games, "who's up next"): `!joinq`, `!posq`, `!leaveq` for everyone; moderators'
`!nextq` (or `!nextq 3`: the next few are called up and leave the queue), `!openq`, `!closeq` and `!clearq`.

One queue for every place: a viewer is who they are on the place they typed from, and the queue shows their name
and where they're from. Kept in plugins-data/chat-bot-queue.json so a restart keeps the line: {"enabled", "open",
"most", "cost", "people": [{key, name, place}]}. `cost` (Chat Bot points, 0 = free) is taken by the Chat Bot when
someone joins and given back if they leave before being called. Clear empties it; Back Up copies the file.
"""

from __future__ import annotations

import json
import logging
import threading
from pathlib import Path
from typing import Any

from sprigcast import community

log = logging.getLogger(__name__)

FILE = "chat-bot-queue.json"
WORDS = ("joinq", "posq", "leaveq", "nextq", "openq", "closeq", "clearq")
BOSS_WORDS = ("nextq", "openq", "closeq", "clearq")
MOST = 500


class Queue:
    """One for the app (one()); tests make their own with a path (or None: memory only)."""

    def __init__(self, path: Any = "file"):
        self._path: Path | None = community.data_file(FILE) if path == "file" else path
        self._lock = threading.Lock()
        raw = community.load_json(self._path) if self._path is not None else {}
        raw = raw if isinstance(raw, dict) else {}
        self.enabled = bool(raw.get("enabled", False))
        self.open = bool(raw.get("open", True))
        self.most = _int(raw.get("most"), 50, 1, MOST)
        self.cost = _int(raw.get("cost"), 0, 0, 1_000_000)
        self.people: list[dict[str, str]] = [
            {"key": str(p["key"]), "name": str(p.get("name") or ""), "place": str(p.get("place") or "")}
            for p in (raw.get("people") if isinstance(raw.get("people"), list) else ())
            if isinstance(p, dict) and p.get("key")][:MOST]

    def get(self) -> dict[str, Any]:
        with self._lock:
            return {"enabled": self.enabled, "open": self.open, "most": self.most, "cost": self.cost,
                    "people": [dict(p) for p in self.people]}

    def apply(self, **values) -> dict[str, Any]:
        """Change enabled, open, most or cost (others stay)."""
        with self._lock:
            if "enabled" in values:
                self.enabled = bool(values["enabled"])
            if "open" in values:
                self.open = bool(values["open"])
            if "most" in values:
                self.most = _int(values["most"], self.most, 1, MOST)
            if "cost" in values:
                self.cost = _int(values["cost"], self.cost, 0, 1_000_000)
            self._save()
        return self.get()

    def _save(self) -> None:
        if self._path is not None:
            community.save_json(self._path, {"enabled": self.enabled, "open": self.open, "most": self.most,
                                             "cost": self.cost, "people": [dict(p) for p in self.people]})

    def position(self, key: str) -> int:
        """1 for the front; 0 when they aren't in it."""
        with self._lock:
            return next((n for n, p in enumerate(self.people, 1) if p["key"] == key), 0)

    def join(self, key: str, name: str, place: str) -> int:
        """Their place in line (already in: where they are). 0 when it's closed or full."""
        with self._lock:
            at = next((n for n, p in enumerate(self.people, 1) if p["key"] == key), 0)
            if at:
                return at
            if not self.open or len(self.people) >= self.most:
                return 0
            self.people.append({"key": key, "name": name, "place": place})
            self._save()
            return len(self.people)

    def leave(self, key: str) -> bool:
        with self._lock:
            before = len(self.people)
            self.people = [p for p in self.people if p["key"] != key]
            if len(self.people) != before:
                self._save()
            return len(self.people) != before

    def next(self, count: int = 1) -> list[dict[str, str]]:
        """The next `count` from the front: called up, so they leave the queue."""
        with self._lock:
            count = max(1, min(int(count), len(self.people))) if self.people else 0
            called, self.people = self.people[:count], self.people[count:]
            if called:
                self._save()
            return [dict(p) for p in called]

    def clear(self) -> list[dict[str, str]]:
        """Everyone leaves. Who was in it (so the Chat Bot can give a cost back)."""
        with self._lock:
            gone, self.people = self.people, []
            if gone:
                self._save()
        log.info("chat queue: cleared (%d)", len(gone))
        return gone

    def backup(self, to_path: str | Path) -> int:
        data = self.get()
        Path(to_path).write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        return len(data["people"])


def _int(value: Any, default: int, low: int, high: int) -> int:
    try:
        return max(low, min(high, int(value)))
    except (TypeError, ValueError):
        return default


_ONE: dict[str, Queue] = {}
_ONE_LOCK = threading.Lock()


def one() -> Queue:
    with _ONE_LOCK:
        if "it" not in _ONE:
            _ONE["it"] = Queue()
        return _ONE["it"]
