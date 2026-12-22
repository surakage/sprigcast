"""Viewers change your lights (user 2026-12-20: "commands to change the colors of lights and other things so the
viewers can get involved... like a reward they type the color in and change the light to that color"):

- a chat command (!light purple) on the places you pick, with a wait for the whole chat and for each viewer, and
  who may use it (everyone, subscribers, VIPs, moderators);
- a reward the viewer types into (Twitch channel points, Kick), picked in Tools > Lights from the ones made in
  Tools > Rewards. A word that isn't a color gets the points back.

What they may type: light_kinds/colors.py (a color's name, #hex, or a white: warm, cool, 4000K). A color goes
only to the lights that show colors (an Elgato Key Light is white only: it takes warm, cool and kelvins).
Brightness is never theirs: a color is shown at the light's own brightness, so no one can make it dark.
"Go Back After" puts each light back as it was once the time is up (0: it stays).

Off until turned on, and only while a light is added: key_lights.py's once-a-second look calls tick() then, and
nothing here runs otherwise. Settings live in key-lights.json's "viewers".
"""

from __future__ import annotations

import logging
import time
from dataclasses import asdict
from typing import Any

from sprigcast import community, key_lights
from sprigcast.events import EVENTS
from sprigcast.light_kinds import can_color, colors
from sprigcast.light_kinds.base import State

log = logging.getLogger(__name__)

KIND = "key_lights"  # the spam gate's group
PLACES = ("twitch", "youtube", "kick")
WHO = ("everyone", "subscribers", "vips", "moderators")
DEFAULTS: dict[str, Any] = {"on": False, "chat": True, "word": "light", "places": list(PLACES), "who": "everyone",
                            "cooldown_s": 10, "viewer_cooldown_s": 60, "twitch_reward": "", "kick_reward": "",
                            "lights": [], "back_s": 0, "only_live": True, "replies": True}
MOST_S = 3600

CHANGED = "{name} changed the lights to {color}!"
UNKNOWN = "{name}, I don't know that color. Try " + ", ".join(colors.SAMPLE[:-1]) + " or " + colors.SAMPLE[-1] + "."
WHITE_ONLY = "{name}, these lights show white only: try warm, cool or 4000K."
CLOSED = "{name}, light colors open when the stream does."
HOW = "Change the lights: !{word} red, !{word} #ff8800 or !{word} warm."
HOW_WHITE = "Change the lights: !{word} warm, !{word} cool or !{word} 4000K."
POINTS_BACK = " Your points are back."

REWARD = community.OwnReward("Light Color", 300, "Type a color: red, purple, #ff8800 or warm", key=KIND,
                             ask_text=True)
KICK_REWARD = community.KickReward("Light Color", 300, "Type a color: red, purple, #ff8800 or warm",
                                   key=f"{KIND}:kick", ask_text=True)


# Settings ---------------------------------------------------------------------------------------------------------

def settings() -> dict[str, Any]:
    saved = key_lights.store().viewers
    out = {**DEFAULTS, **{k: v for k, v in saved.items() if k in DEFAULTS}}
    out["places"] = [p for p in out["places"] if p in PLACES] if isinstance(out["places"], list) else list(PLACES)
    out["who"] = out["who"] if out["who"] in WHO else "everyone"
    out["word"] = word_of(out["word"])
    out["lights"] = [str(x) for x in out["lights"]] if isinstance(out["lights"], list) else []
    for key in ("cooldown_s", "viewer_cooldown_s", "back_s"):
        out[key] = int(community.number(out, key, DEFAULTS[key], 0, MOST_S))
    for key in ("on", "chat", "only_live", "replies"):
        out[key] = bool(out[key])
    return out


def word_of(text) -> str:
    word = "".join(c for c in str(text or "").strip().lstrip("!").lower() if c.isalnum() or c == "_")[:24]
    return word or DEFAULTS["word"]


def set_settings(**changes: Any) -> dict[str, Any]:
    s = key_lights.store()
    s.viewers = {**settings(), **{k: v for k, v in changes.items() if k in DEFAULTS}}
    s.viewers = settings()
    key_lights.save()
    if not s.viewers["on"]:  # turned off before the time was up: back now (nothing looks at the time after this)
        go_back(float("inf"))
    return s.viewers


def wanted() -> bool:
    """Whether viewers may change colors now that lights exist (key_lights runs its look for it)."""
    return key_lights.has_lights() and settings()["on"]


def targets(s: dict[str, Any] | None = None) -> list:
    """The lights viewers may change: the ones ticked, or every light when none is."""
    s = settings() if s is None else s
    every = key_lights.lights()
    picked = [x for x in every if x.id in s["lights"]]
    return picked or every


def shows_color(s: dict[str, Any] | None = None) -> bool:
    """Whether any light viewers may change shows colors (a Key Light is white only)."""
    return any(can_color(x) for x in targets(s))


def chat_words() -> dict[str, str]:
    """{word: "Lights"} for chat_bot.plugin_words while the chat command is on: a custom command can't take it."""
    s = settings()
    return {s["word"]: "Lights"} if key_lights.has_lights() and s["on"] and s["chat"] else {}


# A viewer asks ------------------------------------------------------------------------------------------------------

_BACK: dict[str, Any] = {"at": None}  # when the lights go back to key_lights.GOING_BACK


def ask(text: str, name: str, live: bool = True, now: float | None = None,
        s: dict[str, Any] | None = None) -> tuple[bool, str]:
    """A viewer typed `text` (a chat command's words or a reward's). (changed, the reply)."""
    s = settings() if s is None else s
    name = str(name or "Someone")[:40]
    if s["only_live"] and not live:
        return False, community.words(CLOSED, name=name)
    said = colors.words(text)
    if said is None:
        return False, community.words(UNKNOWN if shows_color(s) else WHITE_ONLY, name=name)
    what, value = said
    lights = targets(s)
    if what == "color":
        lights = [x for x in lights if can_color(x)]
        if not lights:
            return False, community.words(WHITE_ONLY, name=name)
    now = time.monotonic() if now is None else now
    before = dict(key_lights.GOING_BACK)  # each light's look before its first change goes back, not a viewer's
    if s["back_s"]:
        _BACK["at"] = now + s["back_s"]
        for x in lights:
            st = key_lights.settled(x.id)
            if st is not None:
                before.setdefault(x.id, State(**asdict(st)))
    key_lights.GOING_BACK.clear()
    for x in lights:
        if what == "color":
            key_lights.change(x.id, on=True, color=value)
        else:
            key_lights.change(x.id, on=True, kelvin=value)
    key_lights.GOING_BACK.update(before)
    shown = colors.plain(text) if colors.plain(text) in colors.NAMES or colors.plain(text) in colors.WHITES \
        else (value if what == "color" else f"{value} K")
    log.info("lights: a viewer changed %d light(s)", len(lights))
    return True, community.words(CHANGED, name=name, color=shown)


def go_back(now: float | None = None) -> bool:
    """Go Back After: the time is up, so the lights are as they were before the viewers' changes."""
    now = time.monotonic() if now is None else now
    if _BACK["at"] is None or now < _BACK["at"]:
        return False
    looks, _BACK["at"] = dict(key_lights.GOING_BACK), None
    key_lights.GOING_BACK.clear()
    for light_id, st in looks.items():
        key_lights.change(light_id, on=st.on, brightness=st.brightness, kelvin=st.kelvin, color=st.color)
    log.info("lights: back as they were (%d)", len(looks))
    return True


def _reply(platform: str, text: str, s: dict[str, Any]) -> None:
    if not text or not s["replies"]:
        return
    try:
        if platform == "twitch":
            community.say(text)
        else:
            from sprigcast import chat_bot

            chat_bot.say(text, (platform,))
    except Exception:
        log.debug("lights: chat reply not sent", exc_info=True)


# Chat ----------------------------------------------------------------------------------------------------------------

_SEEN: list = [-1, None]  # chat FEED version, and the newest line's time read (None: not read yet)
_USED: dict[str, float] = {}  # "" (the whole chat) or a viewer -> when they last changed the lights
_HELPED = "?"  # in _USED: when chat was last told how (one answer for everyone, not one for each try)
QUIET_S = 10


def heard_line(message, s: dict[str, Any], live: bool, now: float) -> str | None:
    """One chat line: the reply when it was the command, else None."""
    from sprigcast import chat_bot

    words = str(getattr(message, "text", "") or "").strip().split(None, 1)
    if not words or words[0].lower() != "!" + s["word"]:
        return None
    platform = str(getattr(message, "platform", "") or "")
    if platform not in s["places"]:
        return None
    badges = set(getattr(message, "badges", ()) or ())
    if not chat_bot._rank_ok(s["who"], badges):
        return None
    user = str(getattr(message, "user", "") or "")
    mod = bool(badges & chat_bot.MODS)
    quiet = not mod and now - _USED.get(_HELPED, -1e9) < max(QUIET_S, s["cooldown_s"])
    if len(words) < 2:
        if quiet:
            return None
        _USED[_HELPED] = now
        return community.words(HOW if shows_color(s) else HOW_WHITE, word=s["word"])
    viewer = f"{platform}:{getattr(message, 'user_id', '') or user.lower()}"
    waiting = now - _USED.get("", -1e9) < s["cooldown_s"] or now - _USED.get(viewer, -1e9) < s["viewer_cooldown_s"]
    if waiting and not mod:
        return None  # waits quietly, as Chat Bot commands do
    changed, reply = ask(words[1], user, live, now, s)
    if changed:
        _USED[""] = _USED[viewer] = now
    elif quiet:
        return None
    else:
        _USED[_HELPED] = now
    return reply


def read_chat(s: dict[str, Any], live: bool, now: float) -> None:
    from sprigcast.chat.feed import FEED

    if FEED.version == _SEEN[0]:
        return
    _SEEN[0], lines = FEED.snapshot()
    if _SEEN[1] is None:  # what chat said before this was on isn't asked now
        _SEEN[1] = max((line.at for line in lines), default=0.0)
        return
    newest = _SEEN[1]
    for line in lines:
        if line.at <= _SEEN[1]:
            continue
        newest = max(newest, line.at)
        message = line.message
        if getattr(message, "notice", False) or getattr(message, "ignored", "") not in ("", "own"):
            continue
        reply = heard_line(message, s, live, now)
        if reply:
            _reply(message.platform, reply, s)
    _SEEN[1] = newest


# Rewards -------------------------------------------------------------------------------------------------------------

_LIVE = [False]


def heard(event) -> str | None:
    """A redemption of the picked reward (UI thread). What happened, or None when it isn't this one."""
    if getattr(event, "kind", "") != "redeem" or not wanted():
        return None
    reward = KICK_REWARD if event.platform == "kick" else REWARD
    if not reward.id or event.reward_id != reward.id:
        return None
    if why := community.gated(event, KIND, reward):
        return why
    s = settings()
    changed, reply = ask(event.text, event.user, _LIVE[0] or bool(getattr(event, "test", False)), s=s)
    reward.settle(getattr(event, "ref", ""), changed)
    _reply(event.platform, reply if changed else reply + POINTS_BACK, s)
    return "changed" if changed else "refunded"


def _heard(event) -> None:
    heard(event)


EVENTS.listen(_heard)


# Once a second (key_lights' look) --------------------------------------------------------------------------------

def tick(live: bool, now: float | None = None) -> None:
    now = time.monotonic() if now is None else now
    _LIVE[0] = live
    s = settings()
    on = key_lights.has_lights() and s["on"]
    REWARD.ensure(picked=s["twitch_reward"] if on else "")
    KICK_REWARD.ensure(picked=s["kick_reward"] if on else "")
    go_back(now)
    if on and s["chat"]:
        read_chat(s, live, now)
    else:
        _SEEN[:] = [-1, None]
