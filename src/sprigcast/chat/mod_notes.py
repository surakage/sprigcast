"""Mod Notes: your own note on a chatter, one per chatter per place ("asked to stop spoilers twice").

SprigCast's own, kept only on your computer in plugins-data/mod-notes.json: no platform sees them. Back Up copies
the file and Clear empties it. The logbook never holds a name or a note's words.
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

FILE = "mod-notes.json"
TEXT_MAX = 500
MOST = 5000


class ModNotes:
    """One for the app (one()); tests make their own with a path (or None: memory only)."""

    def __init__(self, path: Any = "file"):
        self._path: Path | None = community.data_file(FILE) if path == "file" else path
        self._lock = threading.Lock()
        self._notes: dict[str, dict[str, Any]] | None = None  # read the first time it's needed

    def _load(self) -> dict[str, dict[str, Any]]:
        if self._notes is None:
            data = community.load_json(self._path) if self._path is not None else {}
            rows = data.get("notes") if isinstance(data, dict) else None
            self._notes = {str(k): {"place": str(v.get("place") or ""), "user": str(v.get("user") or ""),
                                    "text": str(v.get("text") or "")[:TEXT_MAX], "at": float(v.get("at") or 0)}
                           for k, v in (rows.items() if isinstance(rows, dict) else ()) if isinstance(v, dict)}
        return self._notes

    def get(self, place: str, user: str, user_id: str = "") -> dict[str, Any] | None:
        """This chatter's note there ({place, user, text, at}), or None."""
        with self._lock:
            row = self._load().get(_key(place, user, user_id))
            return dict(row) if row else None

    def set(self, place: str, user: str, text: str, user_id: str = "") -> dict[str, Any] | None:
        """Keep (or change) the note; empty words remove it. The note as kept, or None when removed."""
        text = " ".join(str(text or "").split())[:TEXT_MAX]
        with self._lock:
            notes, key = self._load(), _key(place, user, user_id)
            if not text:
                gone = notes.pop(key, None) is not None
                row = None
            else:
                gone = False
                row = notes[key] = {"place": str(place), "user": str(user), "text": text, "at": round(time.time(), 3)}
                if len(notes) > MOST:  # the ones not touched longest go first
                    for old in sorted(notes, key=lambda k: notes[k]["at"])[: len(notes) - MOST]:
                        del notes[old]
            snapshot = {"notes": {k: dict(v) for k, v in notes.items()}}
        if row is not None or gone:
            self._save(snapshot)
            log.info("mod notes: a note %s on %s", "kept" if row else "removed", place)
        return dict(row) if row else None

    def all(self, place: str = "") -> list[dict[str, Any]]:
        """Every note (only this place's when given), newest first."""
        with self._lock:
            rows = [dict(v) for v in self._load().values() if not place or v["place"] == place]
        return sorted(rows, key=lambda r: r["at"], reverse=True)

    def backup(self, to_path: str | Path) -> int:
        """Back Up: a .json copy at to_path. How many notes it holds. Raises OSError."""
        with self._lock:
            snapshot = {"notes": {k: dict(v) for k, v in self._load().items()}}
        Path(to_path).write_text(json.dumps(snapshot, ensure_ascii=False, indent=1), encoding="utf-8")
        log.info("mod notes: backed up (%d notes)", len(snapshot["notes"]))
        return len(snapshot["notes"])

    def clear(self) -> int:
        """Clear: every note goes. How many went."""
        with self._lock:
            notes = self._load()
            gone = len(notes)
            notes.clear()
        self._save({"notes": {}})
        log.info("mod notes: cleared (%d notes)", gone)
        return gone

    def _save(self, snapshot: dict[str, Any]) -> None:
        if self._path is not None:
            community.save_json(self._path, snapshot)


def _key(place: str, user: str, user_id: str) -> str:
    """The platform's id for the chatter when it's known (a renamed account keeps its note), else the name."""
    return f"{place}:{user_id or str(user).lower()}"


_ONE: dict[str, ModNotes] = {}
_ONE_LOCK = threading.Lock()


def one() -> ModNotes:
    with _ONE_LOCK:
        if "it" not in _ONE:
            _ONE["it"] = ModNotes()
        return _ONE["it"]
