"""Pin a chat line, and announcements, in the platforms' own chats where their APIs allow it.

* Twitch: pin a line (30 s to 30 min, or until the stream ends), change how long, unpin, see what's pinned; send a
  line already pinned (Twitch keeps those 20 minutes); announcements in five colours.
* YouTube: its API has no pin and no announcement. (The Pinned message plugin still pins a line on your stream.)
* Kick: its public API has no pin and no announcement.
* TikTok: no public chat API at all.

Pinning on stream is the Pinned message plugin's (chat.pin); these pin inside the platform's chat. Web calls: run
them on a worker. Nothing here writes names or lines to the log.
"""

from __future__ import annotations

import logging
import urllib.parse

log = logging.getLogger(__name__)

PIN_SCOPE = "moderator:manage:chat_messages"  # already asked (deleting a line)
ANNOUNCE_SCOPE = "moderator:manage:announcements"  # already asked (/announce)
CAN_PIN = ("twitch",)
CAN_ANNOUNCE = ("twitch",)
PIN_LEAST, PIN_MOST = 30, 1800  # Twitch's limits; 0 = until the stream ends
ANNOUNCE_MOST = 500
COLORS = ("primary", "blue", "green", "orange", "purple")  # primary: your channel's accent colour


class PinError(Exception):
    """Worded for the person."""


def _moderate(channel: str, scope: str, call):
    from sprigcast.output import twitch_auth

    try:
        return twitch_auth._as_moderator(channel or _own(), scope, call)
    except twitch_auth.NeedsReconnect as exc:
        raise PinError("Connect Twitch again once to allow this (Settings › Going Live › Destinations).") from exc
    except twitch_auth.NotFound as exc:
        raise PinError("Twitch can't find that line any more.") from exc
    except twitch_auth.TwitchAuthError as exc:
        raise PinError(str(exc)) from exc


def _own() -> str:
    from sprigcast.output import twitch_auth

    return str((twitch_auth._load() or {}).get("login") or "")


def _length(seconds: int) -> str:
    seconds = int(seconds or 0)
    return f"&duration_seconds={max(PIN_LEAST, min(PIN_MOST, seconds))}" if seconds > 0 else ""


def pin(message_id: str, seconds: int = 0, channel: str = "") -> None:
    """Pin a Twitch line for `seconds` (30 to 1800; 0 = until the stream ends). It replaces a line already pinned."""
    from sprigcast.output import twitch_auth

    query = f"&message_id={urllib.parse.quote(str(message_id))}{_length(seconds)}"
    _moderate(channel, PIN_SCOPE, lambda token, where, cid: twitch_auth._send(
        "PUT", f"/chat/pins?{where}{query}", None, token, cid))
    log.info("twitch chat: line pinned")


def pin_for(message_id: str, seconds: int = 0, channel: str = "") -> None:
    """Change how long the pinned line stays, from now."""
    from sprigcast.output import twitch_auth

    query = f"&message_id={urllib.parse.quote(str(message_id))}{_length(seconds)}"
    _moderate(channel, PIN_SCOPE, lambda token, where, cid: twitch_auth._send(
        "PATCH", f"/chat/pins?{where}{query}", None, token, cid))


def unpin(message_id: str, channel: str = "") -> None:
    from sprigcast.output import twitch_auth

    query = f"&message_id={urllib.parse.quote(str(message_id))}"
    _moderate(channel, PIN_SCOPE, lambda token, where, cid: twitch_auth._send(
        "DELETE", f"/chat/pins?{where}{query}", None, token, cid))
    log.info("twitch chat: line unpinned")


def pinned(channel: str = "") -> dict:
    """The line pinned in Twitch chat now ({} when none): Twitch's own fields (message_id, text, ends_at...)."""
    from sprigcast.output import twitch_auth

    found = _moderate(channel, PIN_SCOPE, lambda token, where, cid: twitch_auth._send(
        "GET", f"/chat/pins?{where}", None, token, cid))
    return ((found or {}).get("data") or [{}])[0] or {}


def say_pinned(text: str) -> None:
    """Send a line in your Twitch chat as you, pinned at once (Twitch keeps it 20 minutes)."""
    from sprigcast.output import twitch_auth

    text = " ".join(str(text or "").split())[:ANNOUNCE_MOST]
    if not text:
        raise PinError("Type what to pin.")

    def call(token, where, cid):
        uid = where.rsplit("moderator_id=", 1)[-1]
        twitch_auth._send("POST", "/chat/messages", {"broadcaster_id": uid, "sender_id": uid, "message": text,
                                                      "pin": True}, token, cid)

    _moderate("", PIN_SCOPE, call)


def announce(text: str, color: str = "primary", channel: str = "") -> None:
    """A Twitch announcement (a highlighted line) in `color` (COLORS)."""
    from sprigcast.output import twitch_auth

    text = " ".join(str(text or "").split())[:ANNOUNCE_MOST]
    if not text:
        raise PinError("Type what to announce.")
    if color not in COLORS:
        raise ValueError(f"color is one of {COLORS}")
    _moderate(channel, ANNOUNCE_SCOPE, lambda token, where, cid: twitch_auth._send(
        "POST", f"/chat/announcements?{where}", {"message": text, "color": color}, token, cid))
    log.info("twitch chat: announcement sent")
