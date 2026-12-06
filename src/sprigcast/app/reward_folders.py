"""(user 2026-12-06) Folders for the Rewards window: SprigCast's own grouping (Twitch and Kick have none). Your own
folders hold your rewards; rewards another app made sit in their own "Other Apps" folder by themselves. A folder
can be shut, and everything lists A-Z. Kept in the settings file, one set per platform."""

from __future__ import annotations

import json

from PySide6.QtCore import QSettings

KEY = "rewards/folders"  # {"twitch": {"folders": {name: [reward ids]}, "shut": [names]}, "kick": {...}}
OTHER = "Other Apps"  # the automatic folder of rewards another app made (never renamed, never deleted)
MOST = 40  # a folder name's length


def _all() -> dict:
    try:
        data = json.loads(str(QSettings().value(KEY, "") or "{}"))
    except (TypeError, ValueError):
        data = {}
    return data if isinstance(data, dict) else {}


class Folders:
    """One platform's folders: names -> reward ids, and which are shut."""

    def __init__(self, platform: str):
        self.platform = platform
        mine = _all().get(platform) or {}
        raw = mine.get("folders") if isinstance(mine.get("folders"), dict) else {}
        self.folders: dict[str, list[str]] = {str(n): [str(i) for i in ids if i] for n, ids in raw.items()
                                              if isinstance(ids, list) and str(n).strip() and n != OTHER}
        self.shut: set[str] = {str(n) for n in (mine.get("shut") or []) if isinstance(n, str)}

    def save(self) -> None:
        data = _all()
        data[self.platform] = {"folders": self.folders, "shut": sorted(self.shut)}
        QSettings().setValue(KEY, json.dumps(data))

    def names(self) -> list[str]:
        """Your folders, A-Z (Other Apps isn't one of them)."""
        return sorted(self.folders, key=str.lower)

    def folder_of(self, reward_id: str) -> str | None:
        return next((name for name, ids in self.folders.items() if reward_id in ids), None)

    def add(self, name: str = "New Folder") -> str:
        """A new empty folder; a name already used gets a number ("New Folder 2")."""
        base = (name.strip() or "New Folder")[:MOST]
        name, n = base, 2
        while self._taken(name):
            name, n = f"{base} {n}", n + 1
        self.folders[name] = []
        self.save()
        return name

    def _taken(self, name: str, but: str | None = None) -> bool:
        low = name.strip().lower()
        return low == OTHER.lower() or any(n.lower() == low and n != but for n in self.folders)

    def rename(self, old: str, new: str) -> str:
        """The folder's name after the rename (unchanged when the new one is empty or taken)."""
        new = new.strip()[:MOST]
        if old not in self.folders or not new or new == old or self._taken(new, but=old):
            return old
        self.folders = {(new if n == old else n): ids for n, ids in self.folders.items()}
        if old in self.shut:
            self.shut = (self.shut - {old}) | {new}
        self.save()
        return new

    def remove(self, name: str) -> None:
        """The folder goes; its rewards stay, out of any folder."""
        self.folders.pop(name, None)
        self.shut.discard(name)
        self.save()

    def move(self, reward_id: str, name: str | None) -> None:
        """Into folder `name`, or out of every folder (None)."""
        for ids in self.folders.values():
            if reward_id in ids:
                ids.remove(reward_id)
        if name in self.folders:
            self.folders[name].append(reward_id)
        self.save()

    def toggle(self, name: str) -> bool:
        """Open a shut folder or shut an open one: True when it's open now."""
        self.shut ^= {name}
        self.save()
        return name not in self.shut

    def prune(self, known: set[str]) -> None:
        """Forget rewards that are gone from the platform (deleted there, or here)."""
        changed = False
        for ids in self.folders.values():
            kept = [i for i in ids if i in known]
            if kept != ids:
                ids[:] = kept
                changed = True
        if changed:
            self.save()
