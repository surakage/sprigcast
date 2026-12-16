"""Chat modes for the phone's Bot tab (Control API chat.modes.get / chat.modes.set / chat.clear): slow, followers
only, subscribers only, emote only and Shield Mode, as the Chat panel's mod bar sets them.

Only Twitch's API lets an app set these, so only "twitch" is in places; YouTube and Kick are left out until their
APIs can (a missing place or key means the phone hides it). Everything here asks the web: workers only.
"""

from __future__ import annotations

import logging
from typing import Any

log = logging.getLogger(__name__)

KEYS = ("slow", "followersOnly", "subsOnly", "emoteOnly", "shield")


def _twitch_channel() -> str:
    from sprigcast import chat_bot

    return chat_bot._channel("twitch") or ""


def get() -> dict[str, Any]:
    """{"places": {"twitch": {slow: seconds|0, followersOnly: minutes|-1 (off), subsOnly, emoteOnly, shield}}}.
    A place you aren't signed in to (or can't moderate) is left out."""
    from sprigcast.output import twitch_auth

    places: dict[str, Any] = {}
    channel = _twitch_channel()
    if channel:
        try:
            found = twitch_auth.chat_settings(channel)
            places["twitch"] = {
                "slow": int(found.get("slow_mode_wait_time") or 0) if found.get("slow_mode") else 0,
                "followersOnly": int(found.get("follower_mode_duration") or 0) if found.get("follower_mode") else -1,
                "subsOnly": bool(found.get("subscriber_mode")), "emoteOnly": bool(found.get("emote_mode")),
                "shield": bool(found.get("shield"))}
        except Exception as exc:  # noqa: BLE001 (signed out, an old sign-in, offline: left out)
            log.info("chat modes: Twitch's couldn't be read (%s)", exc)
    return {"places": places}


def set_modes(changes: dict[str, Any], place: str = "") -> dict[str, Any]:
    """Change some modes on `place` ("" = every place that can). Raises ValueError worded for the app."""
    from sprigcast.output import twitch_auth

    unknown = sorted(set(changes) - set(KEYS))
    if unknown:
        raise ValueError(f"unknown modes: {', '.join(unknown)}.")
    if place and place != "twitch":
        raise ValueError(f"{place.title()} doesn't let apps change chat modes.")
    channel = _twitch_channel()
    if not channel:
        raise ValueError("Sign in to Twitch to change chat modes.")
    body: dict[str, Any] = {}
    if "slow" in changes:
        seconds = int(changes["slow"] or 0)
        body["slow_mode"] = seconds > 0
        if seconds > 0:
            body["slow_mode_wait_time"] = max(3, min(120, seconds))  # Twitch allows 3 to 120
    if "followersOnly" in changes:
        minutes = int(changes["followersOnly"])
        body["follower_mode"] = minutes >= 0
        if minutes >= 0:
            body["follower_mode_duration"] = max(0, min(129600, minutes))  # up to 3 months
    if "subsOnly" in changes:
        body["subscriber_mode"] = bool(changes["subsOnly"])
    if "emoteOnly" in changes:
        body["emote_mode"] = bool(changes["emoteOnly"])
    if body:
        twitch_auth.set_chat_settings(channel, body)
    if "shield" in changes:
        twitch_auth.set_chat_mode(channel, "shield", bool(changes["shield"]))
    return get()


def clear(place: str = "") -> dict[str, Any]:
    """Clear the whole chat where an app may (Twitch). -> {"cleared": [places]}."""
    from sprigcast.output import twitch_auth

    if place and place != "twitch":
        raise ValueError(f"{place.title()} doesn't let apps clear chat.")
    channel = _twitch_channel()
    if not channel:
        raise ValueError("Sign in to Twitch to clear chat.")
    twitch_auth.clear_chat(channel)
    return {"cleared": ["twitch"]}
