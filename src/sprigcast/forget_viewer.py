"""Delete My Data in the SprigCast phone app: a viewer asked for what this SprigCast keeps about them to go (their
points and level, partner and its health, Field Journal, Pouch, fish, and their rows on the games' boards, past winners included).

What stays is the streamer's: moderation (Auto Mod, the Ignore List), what's waiting for a yes or no, and what they
earned from Bits, which has no names in it. A viewer who chats or plays again starts as new.

The boards are changed in their files and then read again the way a change of Twitch account does it: a copy of a plugin
loaded earlier can still hold an old board, and saving that one would put old rows back over the live ones.
"""

from __future__ import annotations

import logging
from typing import Any

from sprigcast import community

log = logging.getLogger(__name__)

BY_ID = ("roll_call.json", "first_five.json", "fan_crown.json")  # Twitch's own rewards: rows by the bare Twitch id
KEEP = ("punishments.json",)  # what the streamer still owes, not about the viewer
ALSO = ("canopy_quiz-wins.json",)  # per account like the boards, read from its file each time
WINNERS = ("hall", "winners")  # past months: [{"month", "name", ...}]


def _without(data: Any, key: str, names: set[str], part: str = "") -> Any:
    """`data` (what a board's file holds) without anything that is this viewer's."""
    if isinstance(data, dict):
        return {k: _without(v, key, names, str(k)) for k, v in data.items()
                if k != key and not (isinstance(v, dict) and v.get("key") == key)}
    if isinstance(data, list):
        return [_without(v, key, names, part) for v in data if not (
            (isinstance(v, dict) and (v.get("key") == key or part in WINNERS and v.get("name") in names))
            or (part == "helped" and v in names))]  # (Pond Cast: who helped with somebody's fish)
    return data


def _without_id(data: dict, uid: str) -> dict:
    """The same for a board by bare Twitch id: only where its ids are, as a number can mean something else too."""
    out = {}
    for part, value in data.items():
        if part in ("rows", "board") and isinstance(value, dict):
            value = {k: v for k, v in value.items() if k != uid}
        elif part in ("places", "winners") and isinstance(value, list):
            value = [v for v in value if not (isinstance(v, dict) and str(v.get("id")) == uid)]
        elif part == "holder" and isinstance(value, dict) and str(value.get("id")) == uid:
            value = None
        out[part] = value
    return out


def _names(key: str) -> set[str]:
    """What the viewer is called in the rows that go (past winners are kept by name only)."""
    from sprigcast import chat_bot, partners

    found = {str((partners.PARTNERS.viewers.get(key) or {}).get("name") or ""),
             str((chat_bot._ledger()["viewers"].get(key) or {}).get("name") or "")}
    keepers = community.load_json(community.account_file("critter-catch.json")).get("keepers") or {}
    return {*found, str((keepers.get(key) or {}).get("name") or "")} - {""}


def _boards(key: str) -> int:
    from sprigcast import partners

    names = _names(key)
    partners.PARTNERS.flush()  # (chat XP waits up to 15 s to be written)
    community.finish_saves()
    place, _, uid = key.partition(":")
    changed = 0
    for name in dict.fromkeys([*(row[0] for row in community._BOARDS), *ALSO]):
        path = community.account_file(name)
        if name in KEEP or path is None or not path.exists():
            continue
        data = community.load_json(path)
        left = _without(data, key, names)
        if name in BY_ID and place == "twitch":
            left = _without_id(left, uid)
        if left == data:
            continue
        community.save_json(path, left)
        changed += 1
        for board, obj, reload in list(community._BOARDS):
            if board == name:
                reload(obj, path)
    return changed


def forget(key: str, why: str = "as they asked in the phone app") -> None:
    """On the UI thread. Each part on its own: trouble with one never keeps the others."""
    from sprigcast import acorn_extras, chat_bot, critter_items, extension_link

    def walks() -> None:
        walkers = extension_link._loaded("chat_walkers")  # (its picks are one file for all accounts, not a board)
        if walkers is not None and walkers.PICKS.rows.pop(key, None) is not None:
            walkers.PICKS.save()

    for what, part in (("boards", lambda: _boards(key)), ("points", lambda: chat_bot.forget_viewer(key)),
                       ("pouch", lambda: acorn_extras.forget_viewer(key)), ("health", lambda: critter_items.forget_viewer(key)),
                       ("walker", walks),
                       ("link", lambda: extension_link.LINK.forget_viewer(key))):
        try:
            part()
        except Exception:  # noqa: BLE001
            log.warning("forget viewer: the %s part didn't go", what, exc_info=True)
    community.finish_saves()  # gone from the disk too before it's said
    log.info("forget viewer: a viewer's data was deleted, %s", why)  # (no name, no id)
