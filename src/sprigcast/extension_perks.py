"""Bits boosts and subscriber perks for the SprigCast Twitch extension (user 2026-12-24: "integrate bits and subs
in applicable places").

Subscribers: a viewer who is subscribed to the channel gets part of the points they use in the extension back (10%,
20% or 30% by tier, the streamer's numbers). SprigCast asks Twitch itself whether a viewer is subscribed (the
streamer's own Twitch sign-in, channel:read:subscriptions): the panel is never trusted with it. Asked on the
extension's helper thread, once per viewer every ten minutes, and only for viewers who just did something.

Boosts: a named thing in a game that a viewer uses Bits for (a hint in Word Bloom, a cast in Pond Cast). Twitch's
rules for Bits in extensions decide what a boost may be: a known, named thing that happens now. Never a bet, a
chance at a prize, something the streamer or a viewer wrote, or better odds. A game offers its boosts in its
extension view ("boosts": [[id, label, Bits]]) and plays them in extension_boost(key, name, id) -> (played, what to
tell the viewer). Bits are never lost: a boost that can't be played right now waits in the viewer's Pouch.

Kept in plugins-data/extension-perks.json: {"subs": true, "back": [10, 20, 30]}. No viewer is kept here.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Any

log = logging.getLogger(__name__)

FILE = "extension-perks.json"
DEFAULTS: dict[str, Any] = {"subs": True, "back": [10, 20, 30]}
BACK_MOST = 50  # percent
TIER_KEEP_S = 600.0
SCOPE = "channel:read:subscriptions"
BOOST_PARTS = ("word_bloom", "letter_race", "picture_peek", "tier_vote", "pond_cast", "chat_walkers", "punishments",
               "critter_faces", "voices")

_LOCK = threading.RLock()
_DATA: dict[str, Any] = {}
_TIERS: dict[str, tuple[int, float]] = {}  # Twitch id -> (0 not subscribed, 1, 2 or 3; when asked, monotonic)
WHY_NOT = [""]  # why subscribers can't be checked right now ("" when they can), for the streamer's card


def _file():
    from sprigcast import community

    return community.account_file(FILE)


def load() -> dict[str, Any]:
    with _LOCK:
        if not _DATA:
            from sprigcast import community

            got = community.load_json(_file())
            _DATA.update({**DEFAULTS, **{k: v for k, v in got.items() if k in DEFAULTS}})
            _DATA["back"] = _back(_DATA.get("back"))
        return _DATA


def _back(value: Any) -> list[int]:
    try:
        rows = [min(BACK_MOST, max(0, int(n))) for n in list(value)[:3]]
    except (TypeError, ValueError):
        rows = []
    return rows if len(rows) == 3 else list(DEFAULTS["back"])


def change(**values: Any) -> None:
    """The streamer's card: subs on or off, the three percentages."""
    from sprigcast import community

    with _LOCK:
        data = load()
        if "subs" in values:
            data["subs"] = bool(values["subs"])
        if "back" in values:
            data["back"] = _back(values["back"])
        community.save_json(_file(), dict(data))


def back_of(tier: int) -> int:
    """The percent of their points a subscriber of this tier gets back (0: none)."""
    data = load()
    if not data["subs"] or tier not in (1, 2, 3):
        return 0
    return int(data["back"][tier - 1])


def shown() -> list[int] | None:
    """For the snapshot: the three percentages while the perk is on and gives something back."""
    data = load()
    return list(data["back"]) if data["subs"] and any(data["back"]) else None


def tiers(uids: set[str], now: float | None = None) -> dict[str, int]:
    """Twitch id -> tier (0 when not subscribed or it can't be checked). Asks Twitch: NOT for the UI thread."""
    if not load()["subs"] or not any(load()["back"]):
        return {}
    now = time.monotonic() if now is None else now
    out: dict[str, int] = {}
    todo = []
    with _LOCK:
        for uid in uids:
            got = _TIERS.get(uid)
            if got is not None and now - got[1] < TIER_KEEP_S:
                out[uid] = got[0]
            elif str(uid).isdigit():
                todo.append(uid)
    for start in range(0, len(todo), 100):
        some = todo[start:start + 100]
        try:
            found = _ask(some)
        except Exception as exc:  # noqa: BLE001 (not signed in, an older sign-in, Twitch away: nobody gets the perk)
            WHY_NOT[0] = str(exc) if type(exc).__name__ in ("TwitchAuthError", "MissingScope") else \
                "Twitch couldn't be asked who is subscribed."
            log.info("twitch extension: subscribers couldn't be checked (%s)", type(exc).__name__)
            return out
        WHY_NOT[0] = ""
        with _LOCK:
            for uid in some:
                _TIERS[uid] = (found.get(uid, 0), now)
                out[uid] = found.get(uid, 0)
            for uid in [u for u, (_t, at) in _TIERS.items() if now - at > 6 * TIER_KEEP_S]:
                del _TIERS[uid]
    return out


def _ask(uids: list[str]) -> dict[str, int]:
    from urllib.parse import urlencode

    from sprigcast.output import twitch_auth

    query = urlencode([("user_id", u) for u in uids])
    data = twitch_auth.helix_get(lambda me: f"/subscriptions?broadcaster_id={me}&{query}&first=100", SCOPE)
    return {str(row.get("user_id")): {"1000": 1, "2000": 2, "3000": 3}.get(str(row.get("tier")), 1)
            for row in data.get("data") or []}


def boost_item(part: str, item: str) -> str:
    """A saved boost's name in the viewer's Pouch."""
    return f"boost:{part}:{item}"[:40]
