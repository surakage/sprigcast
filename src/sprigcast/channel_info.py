"""Your channel's category (game) and title, read once for everything that shows them.

Cover Art, Playing Now and the chat bot's {game} each asked Twitch (or Kick) for the same category every minute.
They ask here now: one read per platform per minute at most, whoever asks first, and the others take that answer.
Twitch's box art address is read again only when the category changes. Call category() from a worker thread: it
may wait on the network. A failure (signed out, offline) is kept for the same minute too, so nobody retries early.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass

READ_EVERY_S = 60.0


@dataclass(frozen=True)
class Category:
    key: str = ""  # "twitch-509658" / "kick-15": the same category reads the same key
    name: str = ""
    art_url: str = ""  # Twitch: {width} and {height} still in it; Kick: the thumbnail as it is
    title: str = ""  # the stream title on that channel (the chat bot's {title}), read in the same call


def _twitch(last: Category) -> Category:
    from sprigcast.output import twitch_auth

    rows = twitch_auth.helix_get(lambda uid: f"/channels?broadcaster_id={uid}").get("data") or []
    row = rows[0] if rows else {}
    game, name = str(row.get("game_id") or ""), str(row.get("game_name") or "")
    title = str(row.get("title") or "")
    if not game.isdigit() or game == "0":
        return Category(name=name, title=title)
    key = f"twitch-{game}"
    if key == last.key and last.art_url:
        return Category(key, name, last.art_url, title)  # same category: its art address hasn't changed
    games = twitch_auth.helix_get(lambda uid: f"/games?id={game}").get("data") or []
    return Category(key, name, str((games[0] if games else {}).get("box_art_url") or ""), title)


def _kick(last: Category) -> Category:
    from sprigcast.output import stream_details as sd

    def call(token: str) -> Category:
        rows = sd._call("GET", f"{sd.KICK_API}/channels", token, who="Kick").get("data") or []
        row = rows[0] if rows and isinstance(rows[0], dict) else {}
        category = row.get("category") if isinstance(row.get("category"), dict) else {}
        name, cid = str(category.get("name") or ""), str(category.get("id") or "")
        title = str(row.get("stream_title") or "")
        if not name or not cid.isdigit():
            return Category(title=title)  # an id with no name is Kick's offline placeholder
        return Category(f"kick-{cid}", name, str(category.get("thumbnail") or ""), title)

    return sd._with_token("kick", call)


READERS = {"twitch": _twitch, "kick": _kick}


class _Kept:
    def __init__(self):
        self.lock = threading.Lock()  # one read at a time per platform: the others wait for its answer
        self.value = Category()
        self.error: Exception | None = None
        self.read_at = -1e9


_KEPT: dict[str, _Kept] = {}
_KEPT_LOCK = threading.Lock()


def category(where: str = "twitch", max_age: float = READ_EVERY_S) -> Category:
    """The category on `where` ("twitch" or "kick"), at most max_age seconds old. Raises what the read raised
    (kept for the same max_age)."""
    where = where if where in READERS else "twitch"
    with _KEPT_LOCK:
        kept = _KEPT.setdefault(where, _Kept())
    with kept.lock:
        if time.monotonic() - kept.read_at >= max_age:
            try:
                kept.value, kept.error = READERS[where](kept.value), None
            except Exception as exc:  # noqa: BLE001 (signed out, offline: handed to every asker this minute)
                kept.error = exc
            kept.read_at = time.monotonic()
        if kept.error is not None:
            raise kept.error
        return kept.value


def forget() -> None:
    """Read afresh next time (a sign-in changed; tests)."""
    with _KEPT_LOCK:
        _KEPT.clear()
