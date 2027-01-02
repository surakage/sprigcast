"""The moderation log: one list of every moderation action, whoever made it.

* "sprigcast": Auto Mod (a rule, the ladder), Follow Floods.
* "you": the Chat panel, the send box's slash commands, the phone.
* "mod": a moderator's chat command (!permit, !warn, !nuke, !lock, !timeout, !ban), or an action a moderator made on
  the platform itself, when the platform reports it.

Kept in plugins-data/moderation-log.jsonl, one action a line: {at, by, mod, place, action, user, why, seconds}. It
holds names (it is the streamer's own record, like the ban log); the logbook never does. With Clear Monthly on
(Auto Mod's "log_monthly", on by default) last month's lines go when a new month starts; Back Up copies the file
and Clear empties it. At most MOST lines are kept either way.

note() is safe from any thread and never raises: the line goes to memory at once and to the file on a worker.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from pathlib import Path
from typing import Any

from sprigcast import community

log = logging.getLogger(__name__)

FILE = "moderation-log.jsonl"
MOST = 5000
BY = ("sprigcast", "you", "mod")
SAME_S = 10.0  # the same action on the same person again this soon is the platform reporting ours: logged once
KEYS = ("at", "by", "mod", "place", "action", "user", "why", "seconds")


class ModLog:
    """One for the app (one()); tests make their own with a path (or None: memory only)."""

    def __init__(self, path: Any = "file", clock=time.time, monthly=None):
        self._path: Path | None = community.data_file(FILE) if path == "file" else path
        self._clock = clock
        self._monthly = monthly or _monthly_setting
        self._lock = threading.Lock()
        self._rows: list[dict[str, Any]] | None = None  # read the first time it's needed
        self.run = _on_worker  # tests swap this to write at once

    # Reading -------------------------------------------------------------------------------------------

    def _load(self) -> list[dict[str, Any]]:
        if self._rows is None:
            rows: list[dict[str, Any]] = []
            try:
                if self._path is not None and self._path.exists():
                    for line in self._path.read_text(encoding="utf-8").splitlines()[-MOST:]:
                        row = _row(line)
                        if row is not None:
                            rows.append(row)
            except OSError as exc:
                log.warning("moderation log: couldn't be read (%s)", type(exc).__name__)
            self._rows = rows
        return self._rows

    def rows(self, place: str = "", action: str = "", by: str = "", limit: int = 200) -> list[dict[str, Any]]:
        """Newest first, only this place / kind of action / who made it when given."""
        with self._lock:
            self._new_month()
            found = [dict(r) for r in reversed(self._load())
                     if (not place or r["place"] == place) and (not action or r["action"] == action)
                     and (not by or r["by"] == by)]
        return found[:max(1, int(limit))]

    def count(self) -> int:
        with self._lock:
            return len(self._load())

    # Writing -------------------------------------------------------------------------------------------

    def note(self, action: str, place: str, *, by: str = "sprigcast", mod: str = "", user: str = "", why: str = "",
             seconds: int = 0) -> bool:
        """One action. False when it was left out (the same one again within SAME_S). Never raises."""
        try:
            row = {"at": round(float(self._clock()), 3), "by": by if by in BY else "sprigcast",
                   "mod": str(mod or "")[:60], "place": str(place or "")[:20], "action": str(action or "")[:20],
                   "user": str(user or "")[:60], "why": " ".join(str(why or "").split())[:120],
                   "seconds": max(0, int(seconds or 0))}
            with self._lock:
                rows = self._load()
                fresh = self._new_month()
                for old in reversed(rows[-20:]):
                    if row["at"] - old["at"] > SAME_S:
                        break
                    if (old["place"], old["action"], old["user"].lower()) == (
                            row["place"], row["action"], row["user"].lower()) and (row["user"] or row["action"] == "clear"):
                        return False
                rows.append(row)
                trimmed = len(rows) > MOST
                if trimmed:
                    del rows[: len(rows) - MOST]
                whole = [dict(r) for r in rows] if (trimmed or fresh) else None
            self.run(self._write, row, whole)
            return True
        except Exception:  # (a log line never stops a moderation action)
            log.debug("moderation log: a line couldn't be kept", exc_info=True)
            return False

    def _new_month(self) -> bool:
        """Clear Monthly: lines from before this month go. True when some went (the lock is held)."""
        rows = self._load()
        if not rows or not self._monthly():
            return False
        month = time.strftime("%Y-%m", time.localtime(self._clock()))
        keep = [r for r in rows if time.strftime("%Y-%m", time.localtime(r["at"])) >= month]
        if len(keep) == len(rows):
            return False
        log.info("moderation log: a new month, %d earlier lines cleared", len(rows) - len(keep))
        rows[:] = keep
        return True

    def _write(self, row: dict[str, Any], whole: list[dict[str, Any]] | None) -> None:
        if self._path is None:
            return
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            if whole is not None:
                self._path.write_text("".join(_line(r) for r in whole), encoding="utf-8")
            else:
                with self._path.open("a", encoding="utf-8") as file:
                    file.write(_line(row))
        except OSError as exc:
            log.warning("moderation log: couldn't be saved (%s)", type(exc).__name__)

    def backup(self, to_path: str | Path) -> int:
        """Back Up: a plain .jsonl copy at to_path. How many lines it holds. Raises OSError."""
        with self._lock:
            rows = [dict(r) for r in self._load()]
        Path(to_path).write_text("".join(_line(r) for r in rows), encoding="utf-8")
        log.info("moderation log: backed up (%d lines)", len(rows))
        return len(rows)

    def clear(self) -> int:
        """Clear: every line goes, here and in the file. How many went."""
        with self._lock:
            rows = self._load()
            gone = len(rows)
            rows.clear()
        self._write({}, [])
        log.info("moderation log: cleared (%d lines)", gone)
        return gone


def _line(row: dict[str, Any]) -> str:
    return json.dumps({k: row.get(k) for k in KEYS}, ensure_ascii=False, separators=(",", ":")) + "\n"


def _row(line: str) -> dict[str, Any] | None:
    try:
        data = json.loads(line)
        return {"at": float(data["at"]), "by": str(data.get("by") or "sprigcast"), "mod": str(data.get("mod") or ""),
                "place": str(data.get("place") or ""), "action": str(data["action"]),
                "user": str(data.get("user") or ""), "why": str(data.get("why") or ""),
                "seconds": int(data.get("seconds") or 0)}
    except (ValueError, KeyError, TypeError):
        return None


def _on_worker(job, *args) -> None:
    from sprigcast.core import workers

    workers.run(job, *args, name="moderation-log")


def _monthly_setting() -> bool:
    from sprigcast.chat import automod

    return bool(automod.one().settings.get("log_monthly", True))


_ONE: dict[str, ModLog] = {}
_ONE_LOCK = threading.Lock()


def one() -> ModLog:
    with _ONE_LOCK:
        if "it" not in _ONE:
            _ONE["it"] = ModLog()
        return _ONE["it"]


def note(action: str, place: str, *, by: str = "sprigcast", mod: str = "", user: str = "", why: str = "",
         seconds: int = 0) -> bool:
    """The app's log: see ModLog.note. Then each listener (listen()) hears it."""
    kept = one().note(action, place, by=by, mod=mod, user=user, why=why, seconds=seconds)
    if kept:
        row = {"action": str(action or ""), "place": str(place or ""), "by": by, "mod": str(mod or ""),
               "user": str(user or ""), "why": str(why or ""), "seconds": int(seconds or 0)}
        for fn in list(_LISTENERS):
            try:
                fn(dict(row))
            except Exception:  # noqa: BLE001 (a listener never stops a moderation action)
                log.warning("moderation log: a listener failed", exc_info=True)
    return kept


_LISTENERS: list = []


def listen(fn) -> None:
    """fn(row) for each action kept, from any thread ({action, place, by, mod, user, why, seconds}); keep it quick.
    The Discord plugin's Mod Log posts them. A plugin loaded again replaces its own listener."""
    key = (getattr(fn, "__module__", ""), getattr(fn, "__qualname__", ""))
    _LISTENERS[:] = [f for f in _LISTENERS if (getattr(f, "__module__", ""), getattr(f, "__qualname__", "")) != key]
    _LISTENERS.append(fn)
