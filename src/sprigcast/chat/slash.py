"""Slash commands typed in the Chat panel's send box (user 2026-12-19): /clear, /ban name, /slow 30...

Apps can't run a chat command by sending its text (Twitch ended that in 2023; Kick and YouTube never had it), so
each command is turned into that site's own moderation call here, and never goes into chat as words. A place
whose API can't do a command says so in the note instead.

* Twitch: almost everything (Helix).
* Kick: ban, unban, timeout, untimeout (its public API has no clear, slow or other modes).
* YouTube: ban, timeout, mod, unmod (no clear or modes; an unban needs the ban's id, so YouTube Studio).

"//words" sends "/words" as an ordinary message. Everything that calls a site runs on a worker. Names and words
never go to the log.
"""

from __future__ import annotations

import logging
import re
import urllib.parse
from dataclasses import dataclass

log = logging.getLogger(__name__)

TIMEOUT_DEFAULT_S = 600  # Twitch's own /timeout default
SLOW_DEFAULT_S = 30
TWITCH_SLOW = (3, 120)

TWITCH = {"ban", "unban", "timeout", "untimeout", "clear", "slow", "slowoff", "followers", "followersoff",
          "subscribers", "subscribersoff", "emoteonly", "emoteonlyoff", "shield", "shieldoff", "announce",
          "shoutout", "mod", "unmod", "vip", "unvip", "raid", "marker"}
KICK = {"ban", "unban", "timeout", "untimeout"}
YOUTUBE = {"ban", "timeout", "mod", "unmod"}
CAN = {"twitch": TWITCH, "kick": KICK, "youtube": YOUTUBE}
ALIASES = {"so": "shoutout", "subs": "subscribers", "subsoff": "subscribersoff", "slowmode": "slow",
           "followersonly": "followers", "followersonlyoff": "followersoff", "emoteonlyon": "emoteonly"}
NEEDS_NAME = {"ban", "unban", "timeout", "untimeout", "shoutout", "mod", "unmod", "vip", "unvip", "raid"}
SITE = {"twitch": "Twitch", "kick": "Kick", "youtube": "YouTube"}
WHY_NOT = {  # what a place's API can't do, worded for the note
    ("youtube", "unban"): "YouTube unbans only in YouTube Studio",
}



@dataclass
class Command:
    name: str  # "ban", "slow"...
    args: list[str]


def parse(text: str) -> Command | None:
    """The command in `text`, or None when it's an ordinary message ("//x" too)."""
    text = str(text or "").strip()
    if not text.startswith("/") or text.startswith("//") or len(text) < 2:
        return None
    words = text[1:].split()
    if not words:
        return None
    name = words[0].lower()
    return Command(ALIASES.get(name, name), words[1:])


def plain(text: str) -> str:
    """What an ordinary message sends: "//x" goes out as "/x"."""
    text = str(text or "").strip()
    return text[1:] if text.startswith("//") else text


def known(name: str) -> bool:
    return any(name in names for names in CAN.values())


def seconds_of(word: str, default: int) -> int | None:
    """"600", "10m", "1h", "2d", "30s" -> seconds; None when it isn't a length."""
    word = str(word or "").strip().lower()
    if not word:
        return default
    found = re.fullmatch(r"(\d+)\s*([smhdw]?)", word)
    if not found:
        return None
    return int(found.group(1)) * {"": 1, "s": 1, "m": 60, "h": 3600, "d": 86400, "w": 604800}[found.group(2)]


def _name(args: list[str]) -> str:
    return (args[0] if args else "").strip().lstrip("@").strip()


def recent_id(platform: str, name: str) -> str:
    """The user id of someone who chatted lately on `platform` (from the chat feed), "" when they haven't."""
    from sprigcast.chat.feed import FEED

    name = name.lower()
    _version, lines = FEED.snapshot()
    for line in reversed(lines):
        message = line.message
        if message.platform == platform and message.user_id and str(message.user).lower() == name:
            return str(message.user_id)
    return ""


# Each place ----------------------------------------------------------------------------------------------


def _twitch_user(name: str) -> str:
    from sprigcast.output import twitch_auth

    found = recent_id("twitch", name)
    if found:
        return found
    channel = twitch_auth.twitch_channel(name)
    if not channel:
        raise ValueError(f"no Twitch account called {name}")
    return str(channel["id"])


def _twitch(command: Command, channel: str) -> str:
    """Runs one command in your Twitch chat: the words for the note."""
    from sprigcast.output import twitch_auth

    name, args, quote = command.name, command.args, urllib.parse.quote
    who = _name(args)
    if name in ("ban", "timeout", "unban", "untimeout"):
        user = _twitch_user(who)
        if name == "timeout":
            length = seconds_of(args[1], TIMEOUT_DEFAULT_S) if len(args) > 1 else TIMEOUT_DEFAULT_S
            if length is None:
                raise ValueError("a timeout takes a length, like 10m")
            twitch_auth.moderate(channel, "timeout", user_id=user, seconds=length)
            return f"{who} timed out"
        twitch_auth.moderate(channel, "ban" if name == "ban" else "unban", user_id=user)
        return {"ban": f"{who} banned", "unban": f"{who} unbanned", "untimeout": f"{who}'s timeout ended"}[name]
    if name == "clear":
        twitch_auth.clear_chat(channel)
        return "chat cleared"
    if name in ("slow", "slowoff"):
        body: dict = {"slow_mode": name == "slow"}
        if name == "slow":
            wait = seconds_of(args[0], SLOW_DEFAULT_S) if args else SLOW_DEFAULT_S
            if wait is None:
                raise ValueError("slow mode takes seconds, like /slow 30")
            body["slow_mode_wait_time"] = max(TWITCH_SLOW[0], min(TWITCH_SLOW[1], wait))
        twitch_auth.set_chat_settings(channel, body)
        return f"slow mode on ({body['slow_mode_wait_time']} s)" if name == "slow" else "slow mode off"
    if name in ("followers", "followersoff"):
        body = {"follower_mode": name == "followers"}
        if name == "followers":
            wait = seconds_of(args[0], 0) if args else 0
            if wait is None:
                raise ValueError("followers-only takes a length, like /followers 10m")
            body["follower_mode_duration"] = max(0, min(129600, wait // 60))
        twitch_auth.set_chat_settings(channel, body)
        return "followers-only on" if name == "followers" else "followers-only off"
    if name in ("subscribers", "subscribersoff"):
        twitch_auth.set_chat_settings(channel, {"subscriber_mode": name == "subscribers"})
        return "subscribers-only on" if name == "subscribers" else "subscribers-only off"
    if name in ("emoteonly", "emoteonlyoff"):
        twitch_auth.set_chat_settings(channel, {"emote_mode": name == "emoteonly"})
        return "emote-only on" if name == "emoteonly" else "emote-only off"
    if name in ("shield", "shieldoff"):
        twitch_auth.set_chat_mode(channel, "shield", name == "shield")
        return "Shield Mode on" if name == "shield" else "Shield Mode off"
    if name == "announce":
        words = " ".join(args).strip()[:500]
        if not words:
            raise ValueError("type what to announce, like /announce Stream starts soon")
        twitch_auth.helix_send("POST", lambda uid: f"/chat/announcements?broadcaster_id={uid}&moderator_id={uid}",
                               {"message": words}, scope=twitch_auth.ANNOUNCE_SCOPE)
        return "announced"
    if name == "shoutout":
        to = _twitch_user(who)
        twitch_auth.helix_send("POST", lambda uid: f"/chat/shoutouts?from_broadcaster_id={uid}&to_broadcaster_id="
                               f"{quote(to)}&moderator_id={uid}", None, scope=twitch_auth.SHOUTOUT_SCOPE)
        return f"shoutout to {who}"
    if name in ("mod", "unmod"):
        user = _twitch_user(who)
        twitch_auth.helix_send("POST" if name == "mod" else "DELETE",
                               lambda uid: f"/moderation/moderators?broadcaster_id={uid}&user_id={quote(user)}",
                               None, scope=twitch_auth.MODERATORS_SCOPE)
        return f"{who} is a moderator now" if name == "mod" else f"{who} isn't a moderator now"
    if name in ("vip", "unvip"):
        user = _twitch_user(who)
        twitch_auth.helix_send("POST" if name == "vip" else "DELETE",
                               lambda uid: f"/channels/vips?broadcaster_id={uid}&user_id={quote(user)}",
                               None, scope=twitch_auth.VIPS_SCOPE)
        return f"{who} is a VIP now" if name == "vip" else f"{who} isn't a VIP now"
    if name == "raid":
        to = _twitch_user(who)
        twitch_auth.start_raid({"id": to, "name": who})
        return f"raid to {who} started"
    if name == "marker":
        label = " ".join(args).strip()[:140]
        twitch_auth.helix_send("POST", lambda uid: "/streams/markers", {"description": label} if label else {},
                               fill_id="user_id")
        return "marker set"
    raise ValueError("SprigCast can't do that on Twitch")


def _kick(command: Command, channel: str) -> str:
    from sprigcast.chat import moderation

    who = _name(command.args)
    user = recent_id("kick", who)
    if not user:  # every Kick account has a channel of the same name
        def find(token: str) -> int:
            return moderation._kick_broadcaster(token, who)

        user = str(moderation._kick(moderation.KICK_BAN_SCOPE, find) or "")
    if command.name in ("unban", "untimeout"):
        moderation.unban("kick", channel, user_id=user)
        return f"{who} unbanned" if command.name == "unban" else f"{who}'s timeout ended"
    length = 0
    if command.name == "timeout":
        length = seconds_of(command.args[1], TIMEOUT_DEFAULT_S) if len(command.args) > 1 else TIMEOUT_DEFAULT_S
        if length is None:
            raise ValueError("a timeout takes a length, like 10m")
    moderation.act("kick", channel, command.name, user_id=user, seconds=length)
    return f"{who} timed out" if command.name == "timeout" else f"{who} banned"


def _youtube(command: Command, video: str) -> str:
    from sprigcast.chat import moderation
    from sprigcast.output import stream_details as sd

    who = _name(command.args)
    user = recent_id("youtube", who)
    if not user:
        raise ValueError(f"{who} hasn't chatted on YouTube lately, so YouTube can't find them")
    if command.name in ("ban", "timeout"):
        length = 0
        if command.name == "timeout":
            length = seconds_of(command.args[1], TIMEOUT_DEFAULT_S) if len(command.args) > 1 else TIMEOUT_DEFAULT_S
            if length is None:
                raise ValueError("a timeout takes a length, like 10m")
        moderation.act("youtube", video, command.name, user_id=user, seconds=length)
        return f"{who} timed out" if length else f"{who} banned"
    if not video:
        raise ValueError("SprigCast hasn't found the YouTube stream's chat yet")

    def call(token: str) -> None:
        chat = moderation._youtube_chat_id(token, video)
        if command.name == "mod":
            sd._yt(token, "POST", "liveChat/moderators?part=snippet",
                   {"snippet": {"liveChatId": chat, "moderatorDetails": {"channelId": user}}})
            return
        found = sd._yt(token, "GET", f"liveChat/moderators?liveChatId={urllib.parse.quote(chat)}"
                                     "&part=snippet&maxResults=50")
        ids = [str(item.get("id") or "") for item in found.get("items") or []
               if ((item.get("snippet") or {}).get("moderatorDetails") or {}).get("channelId") == user]
        if not ids or not ids[0]:
            raise ValueError(f"{who} isn't a moderator there")
        sd._yt(token, "DELETE", f"liveChat/moderators?id={urllib.parse.quote(ids[0])}")

    moderation._youtube(call)
    return f"{who} is a moderator now" if command.name == "mod" else f"{who} isn't a moderator now"


RUNNERS = {"twitch": _twitch, "kick": _kick, "youtube": _youtube}


LOGGED = {"ban", "unban", "timeout", "untimeout", "clear", "mod", "unmod", "vip", "unvip"}  # kept in the moderation log


def run(command: Command, sends: list[tuple[str, str]]) -> tuple[str, bool]:
    """Runs `command` on each (place, channel) of `sends` (YouTube's channel is the live video's id). Worker.
    -> (the note for the panel, whether anything went wrong)."""
    from sprigcast.chat import mod_log, moderation
    from sprigcast.output import twitch_auth

    if not known(command.name):
        return f"/{command.name} isn't a chat command SprigCast knows. Type //{command.name} to send it as words.", True
    if command.name in NEEDS_NAME and not _name(command.args):
        return f"/{command.name} needs a name, like /{command.name} @someone", True
    done, problems = [], []
    for platform, channel in sends:
        site = SITE.get(platform, platform.title())
        if command.name not in CAN.get(platform, ()):
            problems.append(f"{site} can't: {WHY_NOT.get((platform, command.name), 'its API has no ' + command.name)}")
            continue
        try:
            done.append(f"{site}: {RUNNERS[platform](command, channel)}")
            if command.name in LOGGED:
                mod_log.note(command.name, platform, by="you", user=_name(command.args))
            log.info("chat slash: /%s done on %s", command.name, platform)  # no names or words
        except twitch_auth.MissingScope:
            problems.append(f"{site}: sign in to Twitch again once to allow /{command.name} (Settings › Going Live › Destinations)")
        except (twitch_auth.TwitchAuthError, moderation.ModerationError, ValueError) as exc:
            problems.append(f"{site}: {str(exc).rstrip('.')}")
            log.info("chat slash: /%s refused on %s", command.name, platform)
        except Exception:  # a surprise: logged, worded plainly
            log.info("chat slash: /%s failed on %s", command.name, platform, exc_info=True)
            problems.append(f"{site}: that didn't work")
    note = "; ".join(done + problems) or "Nothing to do."
    return note[:1].upper() + note[1:] + ("" if note.endswith(".") else "."), bool(problems)
