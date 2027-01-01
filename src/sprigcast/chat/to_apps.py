"""Chat for apps: each line the Chat panel gets goes to connected apps that asked for chat (Control API group
"chat", high volume, so only apps that ask for it by name get it), and the last 50 lines read are kept for
chat.recent, so an app opened mid-stream starts with the chat so far.

The phone chat page (sprigcast/phone/, Tools → Phone Chat) is the first such app: it shows the merged chat and
answers with chat.send. While an app wants chat, chat is read even with the Chat panel off screen (the hub's
"apps" reason), and only then: nothing is read or kept for apps that aren't there.
"""

from __future__ import annotations

import logging
from collections import deque
from collections.abc import Callable
from typing import Any

log = logging.getLogger(__name__)

KEEP = 50  # lines chat.recent can give
LINES: deque[dict[str, Any]] = deque(maxlen=KEEP)
STATES: dict[str, str] = {}  # platform -> the reader's state ("live", "waiting: ...") while chat is read
MODERATE_KEEP = 200  # lines an app can still delete, time out or pin by id (the ChatMessage itself)
MESSAGES: dict[tuple[str, str], Any] = {}
PLACES = ("twitch", "youtube", "kick")
SEEN_KEEP = 5000  # chatters remembered by name, for the Chat Bot's !timeout / !ban <name> (chat_actions.py)
SEEN: dict[tuple[str, str], tuple[str, tuple[str, ...]]] = {}  # (platform, name lower case) -> (user id, badges)
HUB: Any = None  # the Chat panel's hub (chat.delete/timeout/ban need its channel names)
EMOTE_URL = "https://static-cdn.jtvnw.net/emoticons/v2/{id}/default/dark/2.0"  # Twitch's own (chat_panel too)
EMOTE_H = 28  # the size parts' w and h are given at (an emote's shape, for laying out before it loads)
BADGE_TITLES = {"broadcaster": "Broadcaster", "moderator": "Moderator", "vip": "VIP", "subscriber": "Subscriber",
                "member": "Member", "founder": "Founder", "verified": "Verified", "partner": "Partner",
                "staff": "Staff", "first": "First Time Chatter", "owner": "Owner", "og": "OG"}


def parts(message: Any) -> list[dict[str, Any]]:
    """The line in order: {"text"} pieces and {"emote", "url", "w", "h"} pictures (Twitch, 7TV, BetterTTV,
    FrankerFaceZ, Kick, YouTube: whatever the Chat panel shows as a picture)."""
    text = message.text or ""
    out: list[dict[str, Any]] = []
    at = 0
    for start, end, emote_id in sorted(getattr(message, "emotes", None) or [], key=lambda e: e[0]):
        if start < at or end >= len(text) or end < start:
            continue  # overlapping or outside the words: left as text
        if start > at:
            out.append({"text": text[at:start]})
        ratio = (getattr(message, "ratios", None) or {}).get(emote_id, 1.0)
        url = (getattr(message, "images", None) or {}).get(emote_id) or (
            EMOTE_URL.format(id=emote_id) if message.platform == "twitch" else "")
        if not url:  # no picture known: its word stays
            out.append({"text": text[start:end + 1]})
        else:
            out.append({"emote": text[start:end + 1], "url": url, "w": round(EMOTE_H * ratio), "h": EMOTE_H})
        at = end + 1
    if at < len(text):
        out.append({"text": text[at:]})
    return out


NOT_NAMED = "no channel named (Chat panel, Names)"


def channel_of(platform: str) -> str:
    """The public channel this PC reads on a place (Twitch login, Kick slug, YouTube '@name' or 'channel/UC…'), or ''.
    The phone keeps it so that away from home Wi-Fi it can read the same chat itself, as a guest (user 2027-01-01:
    chat on mobile data while the PC is live). Only the name: never a sign-in."""
    named = getattr(HUB, "names", None) if HUB is not None else None
    try:
        name = str((named() if callable(named) else {}).get(platform) or "").strip()
    except Exception:  # noqa: BLE001 - a hint only
        return ""
    return "" if name.startswith("v:") else name  # one chosen video isn't a channel the phone can follow


def state_of(platform: str) -> dict[str, Any]:
    """One chat's reading as apps get it: connected, connecting, failed or off, and why when there's a reason, plus
    the channel's public name when there is one."""
    readers = getattr(HUB, "readers", {}) if HUB is not None else {}
    raw = (getattr(HUB, "states", {}) or {}).get(platform, "") if platform in readers else ""
    channel = channel_of(platform) if platform in PLACES else ""
    named = {"channel": channel} if channel else {}
    if not raw:
        unnamed = bool(getattr(HUB, "reasons", None)) and callable(getattr(HUB, "names", None)) and not channel
        # Reading chat, but no channel there: the Chat panel's Names has none for it (or no sign-in named one).
        return {"platform": platform, "state": "off", **({"why": NOT_NAMED} if unnamed else {}), **named}
    word, _, why = raw.partition(": ")
    state = {"live": "connected", "connecting": "connecting", "waiting": "connecting"}.get(word, "failed")
    return {"platform": platform, "state": state, **({"why": why} if why else {}), **named}


def status() -> list[dict[str, Any]]:
    return [state_of(p) for p in PLACES] + tiktok()


def tiktok() -> list[dict[str, Any]]:
    """TikTok's chat, only while TikFinity is linked on this PC (Tools → TikFinity; Windows only). send: Send TikTok
    Chat is on too, so an app offers TikTok to write in only then (the feature chat.send.tiktok says SprigCast can,
    not that it's turned on). User 2026-12-22: "if tiktok is linked as tikfinity then show on the phone"."""
    from sprigcast.chat import tikfinity, tikfinity_send

    if not tikfinity.enabled():
        return []
    out = state_of("tiktok")
    if out["state"] == "off":  # not read yet (TikFinity has no channel name to set)
        out = {"platform": "tiktok", "state": "connecting"}
    return [{**out, "send": tikfinity_send.ready()}]


def find(platform: str, message_id: str) -> Any:
    return MESSAGES.get((platform, message_id))


def by_user(platform: str, user_id: str) -> Any:
    """The newest kept line from this chatter (to check who they are before a timeout or ban)."""
    return next((m for (p, _), m in reversed(MESSAGES.items()) if p == platform and m.user_id == user_id), None)


def seen(name: str) -> dict[str, tuple[str, tuple[str, ...]]]:
    """Where a chatter with this name has written while chat was read: {platform: (user id, badges)}."""
    name = str(name or "").strip().lstrip("@").lower()
    return {p: SEEN[(p, name)] for p in PLACES if (p, name) in SEEN}


def _who(message: Any) -> str:
    try:
        from sprigcast import ignored

        return ignored.who(message)
    except Exception:  # noqa: BLE001 - a mark only: a broken list never stops chat
        log.debug("chat: whose line it is couldn't be checked", exc_info=True)
        return "viewer"


def line(message: Any) -> dict[str, Any]:
    """A ChatMessage as apps get it (chat.received): plain text, no pictures."""
    return {"platform": message.platform, "id": message.id, "user": message.user, "userId": message.user_id,
            "text": message.text, "color": message.color, "badges": list(message.badges), "action": message.action,
            "notice": message.notice, "kind": message.kind, "amountText": message.amount, "time": round(message.at, 3),
            "first": "first" in message.badges, "parts": parts(message),
            "who": _who(message),  # you, bot, listed (Ignore List) or viewer: the phone's chat peek shows viewers
            "room": getattr(message, "room", ""),  # YouTube: the live stream it came from (live twice: two chats)
            # (the Chat panel draws badges as words, so no pictures yet: url stays "" until it has them)
            "badgeInfo": [{"id": b, "title": BADGE_TITLES.get(b, b.replace("_", " ").title()), "url": ""}
                          for b in message.badges]}


def recent(count: int = KEEP) -> list[dict[str, Any]]:
    return list(LINES)[-max(0, count):] if count else []


class ChatToApps:
    """Wires a ChatHub to the control server: lines out as events, and the hub reading while an app wants chat."""

    def __init__(self, hub: Any, send: Callable[[str, dict[str, Any]], None]):
        self.hub, self.send = hub, send
        globals()["HUB"] = hub
        self.on = False
        self._status: list[dict[str, Any]] = []
        hub.message.connect(self._message)
        hub.deleted.connect(self._deleted)
        hub.cleared.connect(self._cleared)
        hub.changed.connect(self._states)

    def wanted(self, on: bool) -> None:
        """An app asked for chat (or the last one that did left)."""
        if on == self.on:
            return
        self.on = on  # (lines stay kept: a phone opened mid-stream shows the chat so far, not an empty page)
        self.hub.want("apps", on)
        log.info("chat: %s", "an app wants chat, so chat is read" if on else "no app wants chat any more")

    def _message(self, message: Any) -> None:
        # Kept whenever chat is read (the Chat panel reads it too), not only while an app wants it: the phone page
        # asks for the last lines when it opens, and opened mid-stream it showed nothing until someone wrote
        # (user 2026-12-09: "the chat does not show on phone"). 50 short lines.
        out = line(message)
        LINES.append(out)
        if message.user_id and not message.notice:
            key = (message.platform, str(message.user).lower().lstrip("@"))
            SEEN.pop(key, None)  # newest last, so the oldest go first when it's full
            SEEN[key] = (message.user_id, tuple(message.badges))
            while len(SEEN) > SEEN_KEEP:
                SEEN.pop(next(iter(SEEN)))
        if message.id and not message.notice:
            MESSAGES[(message.platform, message.id)] = message
            while len(MESSAGES) > MODERATE_KEEP:
                MESSAGES.pop(next(iter(MESSAGES)))
        if self.on:
            self.send("chat.received", out)

    def _deleted(self, platform: str, message_id: str) -> None:
        MESSAGES.pop((platform, message_id), None)
        for i, kept in enumerate(LINES):
            if kept["platform"] == platform and kept["id"] == message_id:
                del LINES[i]
                break
        if self.on:
            self.send("chat.deleted", {"platform": platform, "id": message_id})

    def _cleared(self, platform: str, user_id: str) -> None:
        keep = [k for k in LINES if k["platform"] != platform or (user_id and k["userId"] != user_id)]
        LINES.clear()
        LINES.extend(keep)
        for key in [k for k, m in MESSAGES.items() if k[0] == platform and (not user_id or m.user_id == user_id)]:
            del MESSAGES[key]
        if self.on:
            self.send("chat.cleared", {"platform": platform, "userId": user_id})

    def _states(self) -> None:
        STATES.clear()
        STATES.update({p: s for p, s in getattr(self.hub, "states", {}).items() if p in getattr(self.hub, "readers", {})})
        now = status()
        if now != self._status:
            self._status = now
            if self.on:
                self.send("chat.status", {"places": now})
