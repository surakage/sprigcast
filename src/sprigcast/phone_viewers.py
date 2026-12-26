"""Viewers playing from the SprigCast phone app (user 2026-12-25 "allow viewers to download the app as well to keep
track"): the streamer's switch, and who a viewer at the extension's helper is in SprigCast.

The helper names a Twitch viewer by their bare id (as the Twitch extension does), and a phone viewer from another place
by "youtube:UC..." or "kick:678". SprigCast's own keys always have the place ("twitch:123").

Off until the streamer turns it on: then viewers can find the channel in the app, and YouTube and Kick viewers' own
journal, partner, points and bag go to the helper beside the Twitch ones (extension_link).
"""

from __future__ import annotations

import logging
import re
import time
from typing import Any

from sprigcast import community

log = logging.getLogger(__name__)

FILE = "phone-viewers.json"  # {"on": the switch, "told": the helper was last told it's on}
PLACES = ("twitch", "youtube", "kick")
KEYS = 2  # said to the helper: this SprigCast knows "youtube:" and "kick:" viewers (an older one took every id as Twitch's)
KINDS = ("catch", "move", "swap", "team")  # what a phone can do: throw, buy, send a partner, a fight's move, swap a move, set a team
PICK_A_BASKET = "Pick a Basket from your bag, or get more in the shop."  # (a phone has no Bits button)
NOT_YET = "That isn't in the SprigCast app yet."
_ELSEWHERE = re.compile(r"youtube:UC[A-Za-z0-9_-]{22}|kick:[0-9]{1,20}")  # (as the helper's VIEWER_KEY)
_TWITCH = re.compile(r"[0-9]{1,20}")
_KEPT: dict[str, Any] = {"path": None, "data": None, "at": -1e9}
LOOK_S = 2.0  # which account is signed in is looked at this often: uid_of runs for every viewer


def _data() -> dict:
    now = time.monotonic()
    if _KEPT["data"] is None or now - _KEPT["at"] >= LOOK_S:
        path = community.account_file(FILE)
        if _KEPT["data"] is None or _KEPT["path"] != path:
            _KEPT.update(path=path, data=community.load_json(path))
        _KEPT["at"] = now
    return _KEPT["data"]


def _keep(**values: bool) -> None:
    data = {**_data(), **values}
    _KEPT["data"] = data
    community.save_json(_KEPT["path"], data)


def sharing() -> bool:
    return _data().get("on") is True


def told_on() -> bool:
    """The helper still lists this channel: turning the switch off has to reach it, now or after the next start."""
    return _data().get("told") is True


def told(on: bool) -> None:
    if told_on() != on:
        _keep(told=on)


def share(on: bool) -> None:
    """The streamer's switch."""
    if on == sharing():
        return
    _keep(on=bool(on))
    log.info("phone viewers: playing from the SprigCast app turned %s", "on" if on else "off")
    from sprigcast import extension_link

    # On: YouTube and Kick viewers' rows go up beside the Twitch ones. Off: the helper drops them itself when it
    # hears, so they'd have to go again the next time it's on.
    extension_link.LINK.resend()
    extension_link.LINK.share_soon()


def key_of(user: Any) -> str:
    """SprigCast's key for a viewer the helper named, "" for anything else."""
    user = str(user or "")
    if _TWITCH.fullmatch(user):
        return f"twitch:{user}"
    return user if _ELSEWHERE.fullmatch(user) else ""


def uid_of(key: Any) -> str:
    """The helper's name for this viewer, "" when nothing of theirs goes up: a viewer kept by name, TikTok, the
    streamer's own tests, and YouTube and Kick viewers while the switch is off."""
    key = str(key or "")
    place, _, uid = key.partition(":")
    if place == "twitch":
        return uid if _TWITCH.fullmatch(uid) else ""
    return key if sharing() and _ELSEWHERE.fullmatch(key) else ""


def cleaned(act: dict) -> dict:
    """An act from a phone never carries Bits (app stores don't allow them), whatever it says."""
    return {**act, "bits": 0} if act.get("from") == "phone" else act


def share_body() -> dict:
    """What the helper is told: the switch, and the names viewers find this streamer by."""
    from sprigcast.output import stream_details

    places = {}
    for place in PLACES if sharing() else ():
        try:
            name = str(stream_details.account(place) or "").strip()
        except Exception:  # noqa: BLE001 (that place's sign-in can't be read: the others still go)
            name = ""
        if name:
            places[place] = name[:40]
    return {"on": sharing(), "name": next(iter(places.values()), ""), "places": places, "keys": KEYS}
