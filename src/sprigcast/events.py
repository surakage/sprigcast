"""Stream events (follows, subs, gifts, cheers, raids, channel point redemptions, going live and offline), shared by
every plugin that reacts to them: alerts, the Emote wall's showers, redemption cards.

A platform link turns what the platform sends into a StreamEvent and calls EVENTS.push() on the UI thread: Twitch
(chat/twitch_events.py), YouTube members, milestones, gifted memberships and Super Chats from its chat
(chat/youtube.py) and new subscribers (output/youtube_subscribers.py), Kick follows, subs, gifts and Kicks through
the chat relay (chat/kick.py), TikTok follows, subs, shares, gifts and like milestones through the TikFinity app
(chat/tikfinity.py). Plugins on the UI thread listen(); sources on the render thread read snapshot()
when `version` has moved, as chat sources read the chat FEED. Plain Python with a lock: no Qt here.

The link runs only while something wants events: a source whose kind is in EVENT_READERS sits in a bloom, or a
plugin said EVENTS.want("<its name>", True). Nothing wanting them: no connection, no cost.
"""

from __future__ import annotations

import logging
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import asdict, dataclass

log = logging.getLogger(__name__)

KEEP = 50
KINDS = ("follow", "sub", "resub", "gift", "cheer", "raid", "redeem", "share", "likes", "online", "offline",
         "ad", "hype")
EVENT_READERS: set[str] = set()  # source kinds that react to stream events (their plugins add themselves)
# What Twitch won't send because the sign-in predates its permission ("follows and subs"; "" when none), set by the
# events link (chat/twitch_events.py): a plugin waiting for those says to connect Twitch again once.
TWITCH_MISSING = [""]


@dataclass(frozen=True)
class StreamEvent:
    kind: str  # one of KINDS
    platform: str  # "twitch", "youtube", "kick", "tiktok" (through TikFinity)
    user: str = ""  # who did it (shown name); "" for anonymous gifts and cheers
    user_id: str = ""
    amount: int = 0  # bits (cheer; TikTok: coins), viewers (raid), subs given (gift), months in all (resub),
    # points (redeem), the like milestone reached (likes, TikTok),
    # the ad break's seconds (ad), the train's level (hype)
    text: str = ""  # their message (resub, cheer) or what they typed for a reward
    reward: str = ""  # the channel point reward's title (redeem); the gift's name (Kicks, TikTok gifts: "Rose ×5")
    reward_id: str = ""
    tier: str = ""  # "1", "2", "3" or "prime" (sub, resub, gift)
    money: str = ""  # what was paid, as the platform shows it ("$5.00" for a Super Chat, "100 Kicks"): cheers
    test: bool = False  # sent by "events.test", not the platform
    id: str = ""  # the platform's id, so the same event twice (a reconnect) shows once
    ref: str = ""  # the platform's id of the thing itself: a redemption's, to fulfil or refund it
    at: float = 0.0  # time.monotonic() when it arrived here
    picture: str = ""  # the viewer's profile picture's address, when the platform sent it (YouTube, Kick)

    def data(self) -> dict:
        """As apps get it (Control API "alert" group)."""
        out = asdict(self)
        out.pop("at", None)
        return out


class Events:
    def __init__(self):
        self._lock = threading.Lock()
        self._recent: deque[StreamEvent] = deque(maxlen=KEEP)
        self._seen: deque[str] = deque(maxlen=200)
        self._listeners: list[Callable[[StreamEvent], None]] = []
        self._wants: set[str] = set()
        self.version = 0  # moves on every event; reading an int needs no lock
        self.on_want_changed: Callable[[], None] | None = None  # the app looks again whether to run the links
        # Asked first about every event: False keeps it from every plugin (a follow flood: chat/follow_flood.py)
        self.gate: Callable[[StreamEvent], bool] | None = None

    # Who wants events ------------------------------------------------------------------------------------------

    def want(self, reason: str, on: bool) -> None:
        before = bool(self._wants)
        (self._wants.add if on else self._wants.discard)(reason)
        if bool(self._wants) != before and self.on_want_changed is not None:
            self.on_want_changed()

    def wanted(self) -> bool:
        return bool(self._wants)

    # Events in and out -----------------------------------------------------------------------------------------

    def listen(self, fn: Callable[[StreamEvent], None]) -> None:
        """fn(event) on the UI thread for each event. Added again (a plugin reinstalled), it replaces the old one."""
        name = (getattr(fn, "__module__", None), getattr(fn, "__qualname__", None))
        self._listeners = [f for f in self._listeners
                           if (getattr(f, "__module__", None), getattr(f, "__qualname__", None)) != name] + [fn]

    def unlisten(self, fn: Callable[[StreamEvent], None]) -> None:
        self._listeners = [f for f in self._listeners if f is not fn]

    def push(self, event: StreamEvent) -> bool:
        """Share one event. False when it was seen already (the same id again)."""
        if event.id:
            if event.id in self._seen:
                return False
            self._seen.append(event.id)
        if not event.at:
            event = StreamEvent(**{**asdict(event), "at": time.monotonic()})
        if self.gate is not None and not self.gate(event):
            return False
        with self._lock:
            self._recent.append(event)
            self.version += 1
        for fn in list(self._listeners):
            try:
                fn(event)
            except Exception:  # one plugin's mistake doesn't stop the others hearing it
                log.exception("stream event listener %s failed", getattr(fn, "__qualname__", fn))
        return True

    def snapshot(self) -> tuple[int, list[StreamEvent]]:
        with self._lock:
            return self.version, list(self._recent)


EVENTS = Events()


def sample(kind: str, platform: str = "twitch") -> StreamEvent:
    """A made-up event of this kind, for "events.test" (try an alert without waiting for a real follow)."""
    base = {"follow": {}, "sub": {"tier": "1"}, "resub": {"tier": "1", "amount": 6, "text": "Six months already!"},
            "gift": {"tier": "1", "amount": 5}, "cheer": {"amount": 100, "text": "Cheer100 nice play"},
            "raid": {"amount": 12}, "redeem": {"reward": "Hydrate!", "amount": 500},
            "share": {}, "likes": {"amount": 1000}, "online": {}, "offline": {},
            "ad": {"amount": 60}, "hype": {"amount": 1}}.get(kind)
    if base is None:
        raise ValueError(f"kind: one of {', '.join(KINDS)}")
    if platform == "tiktok" and kind == "cheer":
        base = {"amount": 5, "money": "5 coins", "reward": "Rose ×5"}
    user = "" if kind in ("online", "offline", "ad", "hype") else "SprigTester"
    return StreamEvent(kind=kind, platform=platform, user=user, user_id="0", test=True, **base)


# Simulate (user 2026-12-06: "a test button to just preview how it would look with filled in test data ... each
# that uses twitch youtube and kick"). Each made-up event a plugin's Preview offers: id -> (label, kind,
# extra). Only a plugin's Preview or its own leaf shows one; nothing goes to a platform, chat or the event bus.
SIMULATED = {
    "twitch:follow": ("Follow", "follow", {}),
    "twitch:sub": ("Sub", "sub", {"tier": "1"}),
    "twitch:resub": ("Resub", "resub", {"tier": "1", "amount": 6, "text": "Six months already!"}),
    "twitch:gift": ("Gift Subs", "gift", {"tier": "1", "amount": 5}),
    "twitch:cheer": ("Bits", "cheer", {"amount": 500, "text": "Cheer500 nice play"}),
    "twitch:raid": ("Raid", "raid", {"amount": 24}),
    "twitch:redeem": ("Channel Points", "redeem", {"reward": "Hydrate!", "amount": 500}),
    "twitch:hype": ("Hype Train", "hype", {"amount": 1, "user": ""}),
    "youtube:follow": ("Subscriber", "follow", {}),
    "youtube:sub": ("Member", "sub", {"tier": "1"}),
    "youtube:resub": ("Member Milestone", "resub", {"tier": "1", "amount": 3, "text": "Three months!"}),
    "youtube:gift": ("Gift Members", "gift", {"tier": "1", "amount": 5}),
    "youtube:cheer": ("Super Chat", "cheer", {"amount": 5, "money": "$5.00", "text": "Love the stream!"}),
    "kick:follow": ("Follow", "follow", {}),
    "kick:sub": ("Sub", "sub", {"tier": "1"}),
    "kick:resub": ("Resub", "resub", {"tier": "1", "amount": 4, "text": "Four months of hype!"}),
    "kick:gift": ("Gift Subs", "gift", {"tier": "1", "amount": 5}),
    "kick:cheer": ("Kicks", "cheer", {"amount": 100, "money": "100 Kicks", "text": "Full send!"}),
    "kick:raid": ("Host", "raid", {"amount": 15}),
    "tiktok:follow": ("Follow", "follow", {}),
    "tiktok:sub": ("Sub", "sub", {"tier": "1"}),
    "tiktok:resub": ("Resub", "resub", {"tier": "1", "amount": 2}),
    "tiktok:cheer": ("Gift", "cheer", {"amount": 5, "money": "5 coins", "reward": "Rose ×5"}),
    "tiktok:share": ("Share", "share", {}),
    "tiktok:likes": ("Likes", "likes", {"amount": 1000}),
    # (plan part 5, user 2026-12-25) Alerts' Partner Hello: a viewer's first chat line of the day, with their partner
    **{f"{place}:hello": ("Partner Hello", "hello", {"text": "Hi everyone, we made it!"})
       for place in ("twitch", "youtube", "kick", "tiktok")},
}
SIMULATED_USER = "SprigTester"


def simulations_for(kinds, platforms=("twitch", "youtube", "kick")) -> list[tuple[str, str, str]]:
    """The made-up events of these kinds, as a plugin's simulations(): [(id, label, platform)], Twitch first."""
    return [(sid, label, sid.split(":")[0]) for sid, (label, kind, _) in SIMULATED.items()
            if kind in kinds and sid.split(":")[0] in platforms]


def simulated(simulation: str) -> StreamEvent:
    """The made-up event for a Simulate id ("twitch:follow"): test=True, never sent anywhere."""
    found = SIMULATED.get(str(simulation or ""))
    if found is None:
        raise ValueError(f"simulation: one of {', '.join(SIMULATED)}")
    _label, kind, extra = found
    return StreamEvent(kind=kind, platform=simulation.split(":")[0], user_id="0", test=True,
                       **{"user": SIMULATED_USER, **extra})


def register_actions() -> None:
    """The Control API's events.test (main_window calls it once the events link is set up)."""
    from sprigcast.control.native import register_action

    register_action("events.test", "Send a made-up stream event to every plugin and app, to try alerts without "
                    "waiting for a real one. Apps hear it as alert.<kind> with test true. Nothing is said in chat.",
                    {"kind": "?follow (default), sub, resub, gift, cheer, raid, redeem, share, likes, online, "
                             "offline, ad or hype",
                     "platform": "?twitch (default), youtube, kick or tiktok"}, test_action)


def test_action(api, data: dict) -> dict:
    """The "events.test" action: {"kind": "follow"} sends a made-up follow to every plugin and app."""
    from sprigcast.control.native import ApiError

    try:
        event = sample(str(data.get("kind") or "follow"), str(data.get("platform") or "twitch"))
    except ValueError as exc:
        raise ApiError("bad_request", str(exc)) from exc
    from sprigcast.core import previews

    with previews.quiet():  # made up: whatever hears it says nothing in the real chat, here or on its workers
        EVENTS.push(event)
    return {"sent": event.kind}


# Twitch EventSub -> StreamEvent -------------------------------------------------------------------------------

def _tier(value) -> str:
    value = str(value or "")
    return {"1000": "1", "2000": "2", "3000": "3"}.get(value, "prime" if value.lower() == "prime" else value)


def from_twitch(kind: str, event: dict, message_id: str = "") -> StreamEvent | None:
    """One EventSub notification (subscription type, its "event") -> a StreamEvent, or None for one not shown."""
    name = str(event.get("user_name") or event.get("user_login") or "")
    uid = str(event.get("user_id") or "")
    common = {"platform": "twitch", "id": message_id}
    if kind == "channel.follow":
        return StreamEvent("follow", user=name, user_id=uid, **common)
    if kind == "channel.subscribe":
        if event.get("is_gift"):  # the gift event shows the giver once, not each gifted sub
            return None
        return StreamEvent("sub", user=name, user_id=uid, tier=_tier(event.get("tier")), **common)
    if kind == "channel.subscription.message":
        text = str((event.get("message") or {}).get("text") or "")
        return StreamEvent("resub", user=name, user_id=uid, tier=_tier(event.get("tier")), text=text,
                           amount=int(event.get("cumulative_months") or 0), **common)
    if kind == "channel.subscription.gift":
        anonymous = bool(event.get("is_anonymous"))
        return StreamEvent("gift", user="" if anonymous else name, user_id="" if anonymous else uid,
                           tier=_tier(event.get("tier")), amount=int(event.get("total") or 1), **common)
    if kind == "channel.cheer":
        anonymous = bool(event.get("is_anonymous"))
        return StreamEvent("cheer", user="" if anonymous else name, user_id="" if anonymous else uid,
                           amount=int(event.get("bits") or 0), text=str(event.get("message") or ""), **common)
    if kind == "channel.raid":
        return StreamEvent("raid", user=str(event.get("from_broadcaster_user_name") or ""),
                           user_id=str(event.get("from_broadcaster_user_id") or ""),
                           amount=int(event.get("viewers") or 0), **common)
    if kind == "channel.ad_break.begin":
        return StreamEvent("ad", amount=int(event.get("duration_seconds") or 0), **common)
    if kind == "channel.hype_train.begin":
        return StreamEvent("hype", amount=int(event.get("level") or 1), **common)
    if kind == "channel.channel_points_custom_reward_redemption.add":
        reward = event.get("reward") or {}
        return StreamEvent("redeem", user=name, user_id=uid, text=str(event.get("user_input") or ""),
                           reward=str(reward.get("title") or ""), reward_id=str(reward.get("id") or ""),
                           amount=int(reward.get("cost") or 0), ref=str(event.get("id") or ""), **common)
    if kind == "stream.online":
        return StreamEvent("online", **common)
    if kind == "stream.offline":
        return StreamEvent("offline", **common)
    return None
