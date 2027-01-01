"""SprigCast's own small chat bot: a bot account, custom commands and timed messages (Tools > Chat Bot).

Light on purpose: no connection of its own. It reads the chat lines SprigCast already reads (chat/feed.py FEED),
looks once a second, and only at lines with a "!" in them. Timed messages go out only while you're live, from
the same once-a-second look.

Everything lives in one small file, plugins-data/chat-bot.json:

    {"enabled": true,
     "bot": {"twitch": {"login": "mybot", "user_id": "123"}},        # who the bot is; its tokens are in the keyring
     "commands": [{"name": "discord", "aliases": ["dc"], "reply": "Join us: ...", "places": ["twitch", "kick"],
                   "who": "everyone", "cooldown_s": 30, "viewer_cooldown_s": 5, "enabled": true, "count": 0,
                   "location": "start", "send_as": "bot", "group": "", "cost": 0}],
     "timed": {"enabled": true, "every_min": 15, "min_lines": 5, "shuffle": true,
               "items": [{"id": "t1", "text": "Stay hydrated!", "places": ["twitch"], "enabled": true}]},
     "points": {...}}

A reply (or a timed message) may use the fill-ins in FILLS: {user} (who asked), {target} (the name after the
command, else who asked: "{user} hugged {target}"), {args} and {1}..{9} (the words after it), {channel}, {place},
{uptime}, {count} (times used), {commands} (the commands that place can use), {points}/{pointsname},
{randomuser} (someone who chatted lately), {random:1-100}, {pick:a|b|c} and {time}; and what each place says:
{game}, {title}, {viewers} (read at most once a minute while live, only when a reply uses them), {targetgame} (a
shout-out's last category, Twitch and Kick) and {followage} (Twitch), which ask as the reply goes out. Like StreamElements' ${touser}
and Streamlabs' $randnum (ideas only). Each place has its own character limit (CHAT_LIMITS): a reply answers on the
place it was asked on, and a longer one goes out as up to MOST_PARTS messages, split between words (user
2026-12-13). A command's "replies" (a timed message's "texts") hold each place's own words, {place: text}, written
in the window's Replies pop-up; a place without its own says "reply" ("text"): words_for(). Commands are made in Tools > Chat Bot only,
as Streamer.bot's (user 2026-12-08: "streamer should be able to set it up themselves not use a command"): its
names, where in a line it counts (Location: at the Start, Anywhere, or the Exact line), the whole-chat cooldown
(GCD) and each viewer's (UCD), who may use it, and whether the bot account or your own account answers.

A store plugin's own command (!catch, !tts, !punish...) always wins over a custom one with the same name, and
saving refuses such a clash so you know.

With a bot account signed in on a place, every bot line there (and on Twitch the plugins' lines, through
community.say) is written by the bot (unless a command says Send As: Main Account); without one, by your own
account. Twitch's bot signs in with a device code; YouTube's (a second Google account with a channel) and Kick's (a
second Kick account) sign in in the browser, like your own, and are kept apart from yours (user 2026-12-08).
"""

from __future__ import annotations

import json
import logging
import random
import re
import threading
import time
import urllib.parse
from typing import Any, Callable

from sprigcast import (
    chat_ai,
    chat_aids,
    chat_counters,
    chat_draws,
    chat_emote_games,
    chat_extras,
    chat_facts,
    chat_games,
    chat_levels,
    chat_queue,
    chat_sap,
    chat_unfollows,
    youtube_names,
)
from sprigcast.chat import moderation as _moderation

log = logging.getLogger(__name__)

FILE = "chat-bot.json"
PLACES = ("twitch", "youtube", "kick")
# (user 2026-12-16) commands and timed messages can answer in TikTok chat too, through TikFinity
# (chat/tikfinity_send.py): offered only while Tools → TikFinity sends TikTok chat. Bot accounts stay PLACES.
SAY_PLACES = (*PLACES, "tiktok")
# (user 2026-12-26 "points for tiktok") Points can count on TikTok too, where TikFinity reads its chat. It's a pick
# like the others, off until turned on. There's no TikTok sign-in to name, so its points are kept under the one
# TikTok that TikFinity is linked to (TIKTOK_OWNER), and wait, never deleted, while Tools → TikFinity is off.
POINT_PLACES = (*PLACES, "tiktok")
TIKTOK_OWNER = "tiktok:tikfinity"
WHO = ("everyone", "subscribers", "vips", "moderators")
NAME_RE = re.compile(r"^[a-z0-9_\-]{1,25}$")
REPLY_MAX = 800  # what a reply or timed message can hold; each place gets it in pieces of its own limit
# (user 2026-12-13 "each platform as a character limit ... if it passes the character limit it sends it in different
# messages") Twitch's chat takes 500 characters, YouTube's live chat 200, Kick's 500
TWITCH_TEXT_MAX = 500
CHAT_LIMITS = {"twitch": TWITCH_TEXT_MAX, "youtube": _moderation.YOUTUBE_TEXT_MAX, "kick": _moderation.KICK_TEXT_MAX,
               "tiktok": _moderation.TIKTOK_TEXT_MAX}  # (user 2026-12-16 "makes sure they follow the character limit")
MOST_PARTS_ON = {"tiktok": 2}  # TikFinity posts 2 lines every 15 s: a reply there is at most 2 of them
MOST_PARTS = 4  # one reply never floods chat with more lines than this
PART_GAP_S = 1.2  # between the pieces of one reply, so they arrive in order and inside each place's rate limit
# The fill-ins as the window lists them (Add a Fill-in): the text to put in, and what it becomes
FILLS = (
    ("{user}", "Who used the command"),
    ("{target}", "The name after the command, else who used it (\"{user} hugged {target}\")"),
    ("{args}", "Everything typed after the command"),
    ("{1}", "The first word after the command ({2} the second, up to {9})"),
    ("{commands}", "The commands viewers can use on that place"),
    ("{randomuser}", "Someone who chatted in the last 10 minutes"),
    ("{random:1-100}", "A random number in that range"),
    ("{random:1-12:keep}", "A random number that stays the same for each viewer all stream"),
    ("{sap:name.field}", "Live data from a Sap (Chat Bot › Sap); .gained .start .high .low, {sap:name.age}"),
    ("{sap:https://...}", "The text a web link sends back (like customapi / urlfetch)"),
    ("{pick:yes|no|maybe}", "One of the choices, at random"),
    ("{count}", "How many times the command was used"),
    ("{deaths}", "The Death count plugin's number (0 without one)"),
    ("{count:name}", "One of your counters (!count)"),
    ("{points}", "The viewer's points ({pointsname}: what points are called)"),
    ("{uptime}", "How long you've been live"),
    ("{game}", "Your category on that place (YouTube uses Twitch's, else Kick's)"),
    ("{title}", "Your stream title on that place"),
    ("{viewers}", "How many are watching on that place"),
    ("{targetgame}", "What the name after the command last streamed (Twitch, Kick: for shout-outs)"),
    ("{followage}", "How long the viewer has followed you (Twitch)"),
    ("{channel}", "Your channel's name on that place"),
    ("{place}", "Twitch, YouTube or Kick"),
    ("{platform}", "Where the viewer is chatting: Twitch, YouTube or Kick"),
    ("{bloom}", "The bloom on air"),
    ("{recording}", "Whether you're recording: yes or no"),
    ("{streak}", "How many streams in a row the viewer has chatted on"),
    ("{quote}", "A random quote (#n for that one, or words to find one with them)"),
    ("{addquote}", "Adds the words after the command as a quote"),
    ("{editquote}", "Changes a quote: its number, then the new words"),
    ("{subquote}", "Deletes the quote with the number after the command"),
    ("{join}", "Puts the viewer in the raffle (says how many are in)"),
    ("{raffle}", "Draws the raffle's winner from every place"),
    ("{time}", "Your local time"),
    ("{math:2+2}", "A sum worked out (+ - * / and brackets); fill-ins work inside: {math:{1}*2}"),
    ("{fact}", "A sloth or critter fact from SprigCast's own list; {fact:sloth} for a sloth one"),
)
PLACE_NAMES = {"twitch": "Twitch", "youtube": "YouTube", "kick": "Kick"}
RECENT_S = 600.0  # {randomuser}: who chatted this long ago at most
TICK_MS = 1000
INFO_EVERY_S = 60.0  # {game}, {title}, {viewers}: read again at most this often, only while live and in use
INFO_WORDS = ("{game}", "{title}", "{viewers}")
SLOW_WORDS = ("{targetgame}", "{followage}")  # asked about someone, so filled on a helper thread as the reply goes
LOCATIONS = ("start", "anywhere", "exact")  # where the command counts: first word, any word, the whole line
SEND_AS = ("bot", "main")
# Store plugins' own commands win over custom ones: (plugin kind, its setting with the word, the word unchanged)
PLUGIN_WORDS: dict[str, tuple[str, str]] = {
    "critter_catch": ("command", "catch"),
    "chat_walkers": ("command", "walker"),
    "text_to_speech": ("chat_command", "tts"),
    "word_bloom": ("command", "bloom"),
    "pond_cast": ("command", "cast"),
    "canopy_quiz": ("command", "quiz"),
    "wheel_puzzle": ("command", "wheel"),
}
# A plugin's words that can't be renamed. Chat Walkers' !jump !wave !dance !sleep were missing, so typo help
# answered "!wave" with "Did you mean !wake?" on the 24/7 stream (user 2026-12-20).
PLUGIN_FIXED: dict[str, tuple[str, ...]] = {"punishments": ("punish", "punishments", "done"),
                                            "chat_walkers": ("jump", "wave", "dance", "sleep", "cheer", "run", "guard",
                                                             "dodge", "punch", "wins", "champions", "starter", "critter", "moves",
                                                             "swap", "team", "critters"),
                                            "critter_catch": ("critters", "starter", "baskets", "heal"),
                                            "video_requests": ("skip", "sr", "wrongsong"), "tier_vote": ("tier",),
                                            "picture_peek": ("peek",), "letter_race": ("letters", "nope"),
                                            "pond_cast": ("pond", "reel", "fishhelp", "dex", "fishdex",
                                                          "fishtop", "fishstats"),
                                            "wheel_puzzle": ("solve", "join", "spin", "buy")}
# Words a plugin lets you rename, kept as "!word" or "word" under this settings key (default), and the setting that
# must be on for chat to use it ("" = always).
PLUGIN_ASKS: dict[str, tuple[str, str, str]] = {"video_requests": ("chat_command", "vr", ""),
                                                "instant_replay": ("chat_command", "replay", "chat_on")}
PLUGIN_NAMES = {"critter_catch": "Critter Catch", "chat_walkers": "Chat Walkers", "text_to_speech": "Text to Speech",
                "punishments": "Punishments", "word_bloom": "Word Bloom", "canopy_quiz": "Canopy Quiz",
                "video_requests": "Video Requests", "instant_replay": "Instant Replay", "tier_vote": "Tier Vote",
                "picture_peek": "Picture Peek", "letter_race": "Letter Race", "pond_cast": "Pond Cast",
                "wheel_puzzle": "Lucky Leaf Wheel"}

# Groups (user 2026-12-13 "ability to organize by type and ability to minimize and maximize type along with
# organizing them in alphabetical order"): a command's or timed message's "group"; "" shows as NO_GROUP
GROUP_MAX = 30
NO_GROUP = "My Commands"
# What a command does besides its reply (user 2026-12-13: !so with the platform's shoutout, !clip, !marker, one
# shared !timeout / !ban). The doing lives in ACTION_RUNNERS, filled by the backend: runner(message, args) -> an
# extra line to say or "", on a helper thread. An action with no runner yet does nothing but the reply.
ACTIONS = ("", "shoutout", "clip", "marker", "timeout", "ban")
ACTION_NAMES = {"": "Nothing Else", "shoutout": "Shout-Out", "clip": "Save a Clip", "marker": "Stream Marker",
                "timeout": "Timeout Everywhere", "ban": "Ban Everywhere"}
ACTION_RUNNERS: dict[str, Callable] = {}
# Also Does (user 2026-12-16): any number of things a command does, each with its own cooldown and level. Those in
# TARGET_KINDS name what they act on (a sound or media leaf, a card leaf, a bloom), handed to the runner as target=.
ALSO_KINDS = ("clip", "marker", "sound", "card", "bloom", "filter", "voice", "shoutout", "timeout", "ban")
TARGET_KINDS = ("sound", "card", "bloom", "filter", "voice")  # filter: "<source> / <filter>" (chat_actions.FILTER_SPLIT)
# voice: a voice's id or "surprise" (voice_actions.py), for back_s seconds
# Go Back After (Maple 2026-12-19, 24/7 stream): a bloom comes back off air, a card hides again, after back_s seconds
BACK_KINDS = ("card", "bloom", "filter", "voice")
BACK_MAX_S = 3600
ALSO_MAX = 5
ALSO_WORDS = {"clip": "Saves a clip", "marker": "Adds a stream marker", "sound": "Plays {target}",
              "card": "Shows {target} on screen", "bloom": "Switches to the {target} bloom",
              "filter": "Turns on {target}", "voice": "Changes your voice to {target}",
              "shoutout": "Gives a shout-out", "timeout": "Times them out everywhere", "ban": "Bans them everywhere"}
STREAK_TEXT = "Welcome back {user}, {streak} streams in a row! 🔥"
# Feels responsive to chat (user 2026-12-19, 24/7 stream "begin"): each off until you turn it on.
# Says: a command also answers a plain line holding one of its phrases ("is it free"), no "!" needed.
SAYS_MAX = 10
SAYS_LEN = 80
SAYS_COOLDOWN_S = 60
# First-time chatters: one hello per viewer ever, per signed-in account (chat_extras.first_time).
FIRST_TEXT = "Welcome to the stream, {user}! 🌱"
# Thank-yous for stream events, words per kind ("" = none for that kind). {user}, {amount}, {what}, {tier}.
THANKS_KINDS = ("follow", "sub", "resub", "gift", "raid", "cheer")
THANKS_TEXT = {"follow": "Thanks for the follow, {user}! 💚", "sub": "Thanks for subscribing, {user}! 🎉",
               "resub": "Thanks for {amount} months, {user}! 🎉", "gift": "Thanks for the {amount} gifts, {user}! 🎁",
               "raid": "Thanks for the raid, {user}! Welcome in, raiders! 🎉", "cheer": "Thanks for the {what}, {user}! ✨"}
THANKS_GAP_S = 5.0  # one thank-you a kind per place this often at most (a follow wave says one, not fifty)

# Ready-made commands anyone can add (user 2026-12-13 "add preset commands like 8ball, hug, love etc... that is
# universal so that the user can have ready set commands prepared"); words by Laurel (chat/preset-commands.md),
# no names or links, each under YouTube's 200. (name, reply, who, group, places or None for all, action)
PRESETS = (
    ("8ball", "🎱 {user} asks: {args} ... {pick:Yes!|No way.|Ask again later.|Without a doubt.|Maybe.|Not today.|"
              "Absolutely.|Don't count on it.}", "everyone", "Fun", None, ""),
    ("hug", "{user} gives {target} a big warm hug 🤗", "everyone", "Fun", None, ""),
    ("bonk", "{user} bonks {target} 🔨 Bonk!", "everyone", "Fun", None, ""),
    ("love", "{user} and {target} are {random:1-100}% compatible 💚", "everyone", "Fun", None, ""),
    ("roll", "{user} rolls a d20 and gets... {random:1-20}! 🎲", "everyone", "Fun", None, ""),
    ("coinflip", "{user} flips a coin... {pick:Heads!|Tails!} 🪙", "everyone", "Fun", None, ""),
    ("highfive", "{user} high-fives {target} ✋", "everyone", "Fun", None, ""),
    ("rps", "{user} throws {args}... {channel} throws {pick:rock 🪨|paper 📄|scissors ✂️}!", "everyone", "Fun",
     None, ""),
    ("join", "{user} is in the raffle! ({join} in so far) 🎟️", "everyone", "Fun", None, ""),
    ("raffle", "And the winner is... {raffle}! 🎉", "moderators", "Fun", None, ""),
    ("joke", ("{sap:https://v2.jokeapi.dev/joke/Any?safe-mode&type=single"
              "&blacklistFlags=nsfw,religious,political,racist,sexist,explicit#joke|No joke right now, try again soon.}"),
     "everyone", "Fun", None, ""),
    ("define", ("📖 {1}: {sap:https://en.wiktionary.org/api/rest_v1/page/definition/{1}#en.0.definitions.0.definition"
                "|I couldn't find that word.}"), "everyone", "Fun", None, ""),
    ("quote", "{quote}", "everyone", "Fun", None, ""),
    ("addquote", "{addquote}", "moderators", "Fun", None, ""),
    ("editquote", "{editquote}", "moderators", "Fun", None, ""),
    ("subquote", "{subquote}", "moderators", "Fun", None, ""),
    ("lurk", "{user} is lurking now. Enjoy the stream! 👀", "everyone", "Chat Basics", None, ""),
    ("unlurk", "{user} is back from lurking. Welcome back! 👋", "everyone", "Chat Basics", None, ""),
    ("hydrate", "Water break! {user} says grab a drink 💧", "everyone", "Chat Basics", None, ""),
    ("uptime", "{channel} has been live for {uptime} 🕒", "everyone", "Chat Basics", None, ""),
    ("game", "We're playing {game} 🎮", "everyone", "Chat Basics", None, ""),
    ("title", "Stream title: {title}", "everyone", "Chat Basics", None, ""),
    ("commands", "Here's what you can type, {user}: {commands}", "everyone", "Chat Basics", None, ""),
    ("followage", "{user} has been following for {followage} 💚", "everyone", "Chat Basics", ("twitch",), ""),
    ("deaths", "Deaths this game: {deaths} 💀", "everyone", "Chat Basics", None, ""),
    ("so", "Go check out {target}! They were last playing {targetgame} 💚", "moderators", "Mod Tools", None,
     "shoutout"),
    ("clip", "Clip saved! Thanks, {user} 🎬", "moderators", "Mod Tools", None, "clip"),
    ("marker", "Marked this moment for the VOD 📍", "moderators", "Mod Tools", None, "marker"),
    ("timeout", "{target} is timed out everywhere.", "moderators", "Mod Tools", None, "timeout"),
    ("ban", "{target} is banned everywhere.", "moderators", "Mod Tools", None, "ban"),
    ("permit", "{target}, Auto Mod lets your lines through for the next 60 seconds 🔗", "moderators", "Mod Tools", None,
     ""),
    ("raidwelcome", "Welcome raiders from {target}'s channel! Thanks for the raid, {target} 🎉", "moderators",
     "Mod Tools", None, ""),
)
# A line the Ready-Made list shows under a preset that needs more than the command itself.
PRESET_NOTES = {
    "joke": "A joke from JokeAPI (free, safe mode). Anything with one of your blocked words is never said.",
    "define": "Type !define and a word: its meaning from Wiktionary (free).",
    "join": "Works only while a raffle is open: a moderator types !raffle open first.",
    "raffle": "Moderators type !raffle open to start one, then !raffle to draw a winner (that closes it).",
    "addquote": "Moderators type !addquote and the words to save a quote; !quote shows one.",
    "quote": "!quote shows a random quote, !quote 12 shows #12, !quote and a word finds one with it.",
    "editquote": "Moderators type !editquote, the number, then the new words, like !editquote 12 Cake is great.",
    "subquote": "Moderators type !subquote and the number to delete it (numbers never shift). Change or read "
                "every quote in Chat Bot › Quotes.",
}


def preset(name: str) -> dict:
    """One ready-made command, as a command is kept."""
    found = next(p for p in PRESETS if p[0] == name)
    _name, reply, who, group, places, action = found
    return _command({"name": _name, "reply": reply, "who": who, "group": group, "action": action,
                     "places": list(places or PLACES)})


def add_presets(data: dict, names) -> tuple[dict, list[str]]:
    """data with the ready-made commands `names` added (any you already have by that name or another name for it
    is left as yours). Returns (the new data, unsaved; the names added)."""
    have = {_word(w) for c in data["commands"] for w in (c.get("name", ""), *(c.get("aliases") or ()))}
    added = [n for n in names if n not in have and any(p[0] == n for p in PRESETS)]
    return {**data, "commands": [*data["commands"], *(preset(n) for n in added)]}, added


def grouped(entries: list[dict], key: str = "name") -> list[tuple[str, list[dict]]]:
    """[(group, its entries A-Z)], groups A-Z with yours (no group) first."""
    groups: dict[str, list[dict]] = {}
    for entry in entries:
        groups.setdefault(entry.get("group") or "", []).append(entry)
    order = sorted(groups, key=lambda g: (g != "", g.lower()))
    return [(g, sorted(groups[g], key=lambda e: str(e.get(key) or "").lower())) for g in order]


SUBS = {"subscriber", "founder", "member", "og"}
VIPS = {"vip"}
MODS = {"moderator", "broadcaster", "owner"}

BOT_REF = "twitch/bot-oauth"  # keyring: the bot account's {"access_token", "refresh_token", "expires_at", ...}
BOT_SCOPES = "user:write:chat user:bot"


class BotError(Exception):
    """Something to show in the Chat Bot window, worded for the streamer."""


# The file ---------------------------------------------------------------------------------------------------

POINT_DEFAULTS = {"enabled": False, "name": "Leaves", "amount": 10, "every_min": 5, "active_min": 15,
                  "per_message": 1, "places": list(PLACES), "points_word": "points", "top_word": "top",
                  "give_word": "givepoints", "top_count": 5, "stats_word": "watchtime",
                  # Earn More: subscribers, VIPs and moderators earn this many times the points (1 = the same)
                  "earn_more": {"subscribers": 1, "vips": 1, "moderators": 1},
                  # more kinds of points beside the main one: [{"key", "name", "word", "per_message", "amount"}]
                  "extra": []}
EARN_MORE_MOST = 10
EXTRA_KINDS_MOST = 3


LIVE_TEXT = "We're live! {title}"
DISCORD_TEXT = "{channel} is live: {title} {link}"
DISCORD_MAX = 1500  # (Discord takes 2,000; the fill-ins need room)


def defaults() -> dict[str, Any]:
    return {"enabled": True, "bot": {}, "commands": [], "saps": [], "typo_help": True,
            "streak": {"enabled": True, "text": STREAK_TEXT, "min": 3},
            "first": {"enabled": False, "text": FIRST_TEXT},
            "live": {"enabled": False, "text": LIVE_TEXT},
            "discord": {"enabled": False, "text": DISCORD_TEXT},
            "walk_ons": {"enabled": False, "items": []},
            "thanks": {"enabled": False, "on": dict.fromkeys(THANKS_KINDS, True), **THANKS_TEXT},
            "new": {"who": "everyone", "places": ["twitch"], "cooldown_s": 30, "viewer_cooldown_s": 5},
            "timed": {"enabled": True, "every_min": 15, "min_lines": 5, "shuffle": True, "items": [],
                      "pause_on_breaks": True, "skip_if_used_s": 300, "no_repeat": True},
            "points": dict(POINT_DEFAULTS), "games": chat_games.clean({}), "levels": chat_levels.defaults()}


def _word(name: Any) -> str:
    return str(name or "").strip().lstrip("!").lower()


def _places(value: Any) -> list[str]:
    picked = [p for p in (value or []) if p in SAY_PLACES]
    return list(dict.fromkeys(picked)) or ["twitch"]


def _int(value: Any, default: int, low: int, high: int) -> int:
    try:
        return max(low, min(high, int(value)))
    except (TypeError, ValueError):
        return default


def _own_texts(raw: Any) -> dict[str, str]:
    """(user 2026-12-13) each place's own words: {place: text}, only places with some."""
    raw = raw if isinstance(raw, dict) else {}
    return {p: str(raw[p]).strip()[:REPLY_MAX] for p in SAY_PLACES if str(raw.get(p) or "").strip()}


def words_for(entry: dict, platform: str, key: str = "reply") -> str:
    """What a command (key "reply") or timed message (key "text") says on one place: its own words there, else
    the shared ones."""
    own = entry.get("replies" if key == "reply" else "texts") or {}
    return str(own.get(platform) or entry.get(key) or "")


def _command(raw: dict) -> dict:
    name = _word(raw.get("name"))
    if not NAME_RE.match(name):
        raise ValueError(f"\"{raw.get('name', '')}\" can't be a command: use letters, numbers, - or _ (up to 25).")
    replies = {p: chat_sap.convert(t) for p, t in _own_texts(raw.get("replies")).items()}
    reply = chat_sap.convert(str(raw.get("reply") or "").strip()) or next(iter(replies.values()), "")
    if reply == OLD_DEATHS:  # the ready-made !deaths said how often !deaths was used, not the Death count's number
        reply = OLD_DEATHS.replace("{count}", "{deaths}")
    if not reply:
        raise ValueError(f"!{name} needs a reply.")
    aliases = [a for a in dict.fromkeys(_word(a) for a in raw.get("aliases") or []) if a and a != name]
    for alias in aliases:
        if not NAME_RE.match(alias):
            raise ValueError(f"\"{alias}\" can't be another name for !{name}.")
    who = raw.get("who") if raw.get("who") in WHO else "everyone"
    return {"name": name, "aliases": aliases, "reply": reply[:REPLY_MAX], "replies": replies,
            "places": _places(raw.get("places")),
            "who": who, "cooldown_s": _int(raw.get("cooldown_s"), 30, 0, 3600),
            "viewer_cooldown_s": _int(raw.get("viewer_cooldown_s"), 5, 0, 3600),
            "enabled": bool(raw.get("enabled", True)), "count": _int(raw.get("count"), 0, 0, 10 ** 9),
            "cost": _int(raw.get("cost"), 0, 0, 10 ** 9),
            "cost_kind": re.sub(r"[^a-z0-9]", "", str(raw.get("cost_kind") or "").lower())[:20],  # "" = the main points
            "location": raw.get("location") if raw.get("location") in LOCATIONS else "start",
            "send_as": raw.get("send_as") if raw.get("send_as") in SEND_AS else "bot",
            "group": str(raw.get("group") or "").strip()[:GROUP_MAX],
            "blooms": [str(b).strip()[:80] for b in raw.get("blooms") or [] if str(b).strip()][:50],
            "says": _says_of(raw.get("says")),
            "says_cooldown_s": _int(raw.get("says_cooldown_s"), SAYS_COOLDOWN_S, 0, 3600),
            "users": _users_of(raw.get("users")),
            **_also_of(raw, name)}


USERS_MAX = 25


def _users_of(raw: Any) -> list[str]:
    """(user 2026-12-20 "user specific commands, like i set !penny and that username only can use it") the only
    viewers a command answers: names, or "kick:name" for one place only. Empty = everyone its Who allows."""
    names = []
    for item in raw if isinstance(raw, (list, tuple)) else str(raw or "").replace(",", " ").split():
        name = str(item).strip().lstrip("@").lower()[:60]
        if name and name not in names:
            names.append(name)
    return names[:USERS_MAX]


def user_allowed(command: dict, message) -> bool:
    """Is this viewer one the command answers (its Only These Viewers list, by name or platform:name)?"""
    users = command.get("users") or ()
    if not users:
        return True
    name = str(getattr(message, "user", "") or "").lower()
    uid = str(getattr(message, "user_id", "") or "").lower()
    mine = {name, uid, f"{message.platform}:{name}", f"{message.platform}:{uid}"} - {"", f"{message.platform}:"}
    return bool(mine & set(users))


def plain_words(text: str) -> str:
    """Lower case, letters and numbers only, single spaces: how a Says phrase and a chat line are compared."""
    return " ".join(re.sub(r"[^\w]+", " ", str(text or "").lower()).split())


def _says_of(raw) -> list[str]:
    out = []
    for phrase in raw if isinstance(raw, list) else []:
        words = plain_words(phrase)[:SAYS_LEN]
        if words and words not in out:
            out.append(words)
    return out[:SAYS_MAX]


def _also_of(raw: dict, name: str) -> dict:
    """"also" checked; an old command's one "action" is read as one. "action" stays the first one the old window
    knows, so it still shows."""
    picked = []
    for item in raw.get("also") or []:
        if not isinstance(item, dict) or item.get("kind") not in ALSO_KINDS:
            continue
        kind = item["kind"]
        target = str(item.get("target") or "").strip()[:80]
        if kind in TARGET_KINDS and not target:
            raise ValueError(f"!{name}'s {ALSO_WORDS[kind].split()[0].lower()} needs something to act on.")
        default_who = "moderators" if kind in ("bloom", "timeout", "ban") else "everyone"
        row = {"kind": kind, "target": target, "cooldown_s": _int(item.get("cooldown_s"), 0, 0, 3600),
               "who": item.get("who") if item.get("who") in WHO else default_who}
        if kind in BACK_KINDS and item.get("back_s"):
            row["back_s"] = _int(item.get("back_s"), 0, 0, BACK_MAX_S)
            row["cooldown_s"] = max(row["cooldown_s"], row["back_s"])  # not again before it went back
        picked.append(row)
    action = raw.get("action") if raw.get("action") in ACTIONS else ""
    if not picked and action:
        picked = [{"kind": action, "target": "", "cooldown_s": 0, "who": "everyone"}]
    first = next((a["kind"] for a in picked if a["kind"] in ACTIONS), "")
    return {"also": picked[:ALSO_MAX], "action": first}


def _points(raw: dict) -> dict:
    base = dict(POINT_DEFAULTS)
    words = {}
    for key in ("points_word", "top_word", "give_word", "stats_word"):
        word = _word(raw.get(key) or base[key])
        words[key] = word if NAME_RE.match(word) else base[key]
    more = raw.get("earn_more") if isinstance(raw.get("earn_more"), dict) else {}
    words["earn_more"] = {who: _int(more.get(who), 1, 1, EARN_MORE_MOST) for who in base["earn_more"]}
    kinds, seen = [], {words[key] for key in ("points_word", "top_word", "give_word", "stats_word")}
    for item in (raw.get("extra") if isinstance(raw.get("extra"), list) else []):
        name = str((item or {}).get("name") or "").strip()[:20] if isinstance(item, dict) else ""
        key = re.sub(r"[^a-z0-9]", "", name.lower())[:20]
        word = _word(item.get("word") or key) if name else ""
        if not key or not NAME_RE.match(word) or word in seen or key in {k["key"] for k in kinds}:
            continue
        seen.add(word)
        kinds.append({"key": key, "name": name, "word": word,
                      "per_message": _int(item.get("per_message"), 0, 0, 1000),
                      "amount": _int(item.get("amount"), 0, 0, 100000)})
    words["extra"] = kinds[:EXTRA_KINDS_MOST]
    return {"enabled": bool(raw.get("enabled", base["enabled"])),
            "name": (str(raw.get("name") or "").strip() or base["name"])[:20],
            "amount": _int(raw.get("amount"), base["amount"], 0, 100000),
            "every_min": _int(raw.get("every_min"), base["every_min"], 1, 120),
            "active_min": _int(raw.get("active_min"), base["active_min"], 1, 240),
            "per_message": _int(raw.get("per_message"), base["per_message"], 0, 1000),
            "places": [p for p in dict.fromkeys(raw.get("places") or base["places"]) if p in POINT_PLACES],
            "top_count": _int(raw.get("top_count"), base["top_count"], 1, 10), **words}


# A timed message on a schedule: "at" holds clock times ("18:30", your local time). It's said at those times while
# you're live, and leaves the every-so-many-minutes rotation.
_CLOCK = re.compile(r"(?:[01]\d|2[0-3]):[0-5]\d")
TIMED_AT_MOST = 12


def _timed(raw: dict) -> dict:
    base = defaults()["timed"]
    items, seen = [], set()
    for n, item in enumerate(raw.get("items") or []):
        texts = {p: chat_sap.convert(t) for p, t in _own_texts((item or {}).get("texts")).items()}
        text = (chat_sap.convert(str((item or {}).get("text") or "").strip())
                or next(iter(texts.values()), ""))[:REPLY_MAX]
        if not text:
            continue
        key = str(item.get("id") or "").strip() or f"t{n + 1}"
        while key in seen:
            key += "x"
        seen.add(key)
        at = sorted({m.group(0) for a in (item.get("at") if isinstance(item.get("at"), list) else [])
                     if (m := _CLOCK.fullmatch(str(a).strip().zfill(5)))})[:TIMED_AT_MOST]
        items.append({"id": key, "text": text, "texts": texts, "places": _places(item.get("places")), "at": at,
                      "enabled": bool(item.get("enabled", True)),
                      "group": str(item.get("group") or "").strip()[:GROUP_MAX],
                      "send_as": item.get("send_as") if item.get("send_as") in SEND_AS else "bot"})
    return {"enabled": bool(raw.get("enabled", base["enabled"])),
            "every_min": _int(raw.get("every_min"), base["every_min"], 1, 240),
            "min_lines": _int(raw.get("min_lines"), base["min_lines"], 0, 500),
            "shuffle": bool(raw.get("shuffle", base["shuffle"])), "items": items,
            "pause_on_breaks": bool(raw.get("pause_on_breaks", True)),
            "skip_if_used_s": _int(raw.get("skip_if_used_s"), 300, 0, 3600),
            "no_repeat": bool(raw.get("no_repeat", True))}


def clean(data: dict) -> dict:
    """The file's data checked and filled in. Raises ValueError, worded for the window, on a bad command or a
    name used twice."""
    out = defaults()
    out["enabled"] = bool(data.get("enabled", True))
    bot = data.get("bot") if isinstance(data.get("bot"), dict) else {}
    out["bot"] = {p: {"login": str(v.get("login", "")), "user_id": str(v.get("user_id", ""))}
                  for p, v in bot.items() if p in PLACES and isinstance(v, dict) and v.get("login")}
    commands, used = [], {}
    for raw in data.get("commands") or []:
        command = _command(raw if isinstance(raw, dict) else {})
        for word in (command["name"], *command["aliases"]):
            if word in used:
                raise ValueError(f"!{word} is used twice (by !{used[word]} and !{command['name']}).")
            used[word] = command["name"]
        commands.append(command)
    out["commands"] = sorted(commands, key=lambda c: c["name"])
    out["timed"] = _timed(data.get("timed") if isinstance(data.get("timed"), dict) else {})
    out["saps"] = chat_sap.clean(data.get("saps"))
    out["typo_help"] = bool(data.get("typo_help", True))
    streak = data.get("streak") if isinstance(data.get("streak"), dict) else {}
    out["streak"] = {"enabled": bool(streak.get("enabled", True)),
                     "text": chat_sap.convert(str(streak.get("text") or "").strip())[:REPLY_MAX] or STREAK_TEXT,
                     "min": _int(streak.get("min"), 3, 2, 100)}
    first = data.get("first") if isinstance(data.get("first"), dict) else {}
    out["first"] = {"enabled": bool(first.get("enabled", False)),
                    "text": chat_sap.convert(str(first.get("text") or "").strip())[:REPLY_MAX] or FIRST_TEXT}
    for key, words, most in (("live", LIVE_TEXT, REPLY_MAX), ("discord", DISCORD_TEXT, DISCORD_MAX)):
        row = data.get(key) if isinstance(data.get(key), dict) else {}
        out[key] = {"enabled": bool(row.get("enabled", False)),
                    "text": chat_sap.convert(str(row.get("text") or "").strip())[:most] or words}
    out["walk_ons"] = _walk_ons(data.get("walk_ons"))
    thanks = data.get("thanks") if isinstance(data.get("thanks"), dict) else {}
    on = thanks.get("on") if isinstance(thanks.get("on"), dict) else {}
    out["thanks"] = {"enabled": bool(thanks.get("enabled", False)),
                     "on": {k: bool(on.get(k, True)) for k in THANKS_KINDS},
                     **{k: str(thanks.get(k, THANKS_TEXT[k]) or "").strip()[:REPLY_MAX] for k in THANKS_KINDS}}
    new = data.get("new") if isinstance(data.get("new"), dict) else {}
    out["new"] = {"who": new.get("who") if new.get("who") in WHO else "everyone", "places": _places(new.get("places")),
                  "cooldown_s": _int(new.get("cooldown_s"), 30, 0, 3600),
                  "viewer_cooldown_s": _int(new.get("viewer_cooldown_s"), 5, 0, 3600)}
    out["points"] = _points(data.get("points") if isinstance(data.get("points"), dict) else {})
    if out["points"]["enabled"]:
        for key in ("points_word", "top_word", "give_word"):
            word = out["points"][key]
            if word in used:
                raise ValueError(f"!{word} is the points command; rename !{used[word]}.")
    out["games"] = chat_games.clean(data.get("games"))
    if out["points"]["enabled"]:
        points_words = {out["points"][k] for k in ("points_word", "top_word", "give_word")}
        for word, game in chat_games.words(out["games"]).items():
            if game == "wins" and (word in used or word in points_words):
                out["games"]["on"]["wins"] = False  # (added 2026-12-23) your own !bigwins command keeps its word
                continue
            if word in used:
                raise ValueError(f"!{word} is a points game; rename !{used[word]}.")
            if word in points_words:
                raise ValueError(f"!{word} is both a points game and a points command.")
    taken_words = set(used) | {out["points"][k] for k in ("points_word", "top_word", "give_word")}
    taken_words |= set(chat_games.words(out["games"]))
    out["levels"] = chat_levels.clean(data.get("levels"), lambda word: word not in taken_words)
    return out


_DATA: dict[str, Any] = {}
_LOCK = threading.RLock()
_TRYING = threading.local()  # .on: Test Chat is asking (nothing is changed or sent); .taken: plugin words given
_TRYING.on = False
OLD_DEATHS = "Deaths this game: {count} 💀"


def _path():
    from sprigcast import community

    return community.data_file(FILE)


_TEXT = [""]  # _DATA as JSON, made once per change (_write): load() is called a lot, from the window's thread too


def load() -> dict[str, Any]:
    """The bot's settings (a copy: change it and hand it to save())."""
    with _LOCK:
        if not _DATA:
            _TEXT[0] = ""
            from sprigcast import community

            raw = community.load_json(_path())
            try:
                _DATA.update(clean(raw))
            except ValueError:
                log.info("chat bot: the saved file had a mistake; its commands were left out")
                try:
                    _DATA.update(clean({**raw, "commands": []}))
                except ValueError:
                    _DATA.update(clean({**raw, "commands": [], "saps": []}))
        if not _TEXT[0]:
            _TEXT[0] = json.dumps(_DATA)
        return json.loads(_TEXT[0])


def save(data: dict, taken: dict[str, str] | None = None) -> dict[str, Any]:
    """Check and keep the bot's settings. Raises ValueError worded for the window (a clash with a plugin's own
    command too). taken: {word: plugin name}, else read from your blooms."""
    checked = clean(data)
    taken = plugin_words() if taken is None else taken
    for command in checked["commands"]:
        for word in (command["name"], *command["aliases"]):
            if word in taken:
                raise ValueError(f"!{word} belongs to {taken[word]}. Pick another name.")
    with _LOCK:
        _DATA.clear()
        _DATA.update(checked)
        _changed()
    RUN.bag.clear()  # timed messages changed: a fresh round
    _chat_wanted_changed()
    thanks_wanted()
    _tell_apps(checked["timed"]["enabled"])
    log.info("chat bot: saved (%d commands, %d timed messages)", len(checked["commands"]),
             len(checked["timed"]["items"]))
    return load()


def _tell_apps(_timers_on: bool = True) -> None:
    """chatbot.changed (group "chat") for the phone: with no keys it reads chatbot.list again (commands added,
    removed or renamed; the list carries timersPaused). Only from the window's thread, with a window."""
    try:
        from PySide6.QtCore import QCoreApplication, QThread

        from sprigcast import community
        from sprigcast.control import native

        app = QCoreApplication.instance()
        if app is None or QThread.currentThread() is not app.thread():
            return
        api = community.window_api()
        if api is not None:
            native.send_event(api, "chatbot.changed", {}, group="chat")
    except Exception:  # noqa: BLE001 (no window, no apps: nobody to tell)
        log.debug("chat bot: apps not told", exc_info=True)


def _changed() -> None:
    """_DATA changed (always under _LOCK): load()'s JSON copy is made again, and the file is written."""
    _TEXT[0] = ""
    _write()


def _write() -> None:
    from sprigcast import community

    community.save_json(_path(), _DATA)


def plugin_words(api=None) -> dict[str, str]:
    """{word: plugin name} for the store plugins' own chat commands in your blooms. (Test Chat on a helper thread
    gets what the window's thread read.)"""
    from sprigcast import community

    given = getattr(_TRYING, "taken", None)
    if api is None and given is not None:
        return dict(given)

    if api is None:
        try:
            api = community.window_api()
        except Exception:
            api = None
    words: dict[str, str] = {}
    for source in getattr(getattr(api, "col", None), "sources", None) or []:
        kind = getattr(source, "kind", "")
        name = PLUGIN_NAMES.get(kind, kind)
        if kind in PLUGIN_WORDS:
            key, word = PLUGIN_WORDS[kind]
            words[_word((source.settings or {}).get(key) or word)] = name
        for word in PLUGIN_FIXED.get(kind, ()):
            words[word] = name
        settings = source.settings or {}
        if kind in PLUGIN_ASKS:
            key, word, needs = PLUGIN_ASKS[kind]
            if not needs or settings.get(needs):
                words[_word(str(settings.get(key) or word).lstrip("!"))] = name
        if kind == "alerts":  # My Alerts' own commands
            from sprigcast.core import alert_versions

            words.update({w: "Alerts" for w in alert_versions.chat_words(settings)})
        if kind == "chat_walkers" and settings.get("duels"):
            words["duel"] = words["accept"] = name  # walkers bump on screen: its duel answers, not the chat game's
        if kind == "chat_walkers" and settings.get("royale"):
            words["royale"] = name  # not "join": the ready-made !join raffle keeps it (Walkers hears it only mid-royale)
        if kind == "chat_walkers":
            words.update({w: name for w, on in (("teams", "teams"), ("tourney", "tourney")) if settings.get(on)})
    try:  # Tools > Lights' viewer colours (!light purple), while they're on
        from sprigcast import light_viewers

        words.update(light_viewers.chat_words())
    except Exception:  # noqa: BLE001
        log.debug("chat bot: the lights' word couldn't be read", exc_info=True)
    from sprigcast import sprouts

    words.update(sprouts.chat_words())  # a Sprout's own !flash
    return words


def deaths_now(api=None) -> str:
    """The Death count plugin's number (the first one in your blooms), "0" without one. The window's thread only
    (Test Chat on a helper gets what the window's thread read)."""
    from sprigcast import community

    given = getattr(_TRYING, "deaths", None)
    if api is None and given is not None:
        return str(given)
    if api is None:
        try:
            api = community.window_api()
        except Exception:  # noqa: BLE001 (no window yet: no Death count)
            api = None
    for source in getattr(getattr(api, "col", None), "sources", None) or []:
        if getattr(source, "kind", "") == "death_count":
            try:
                return f"{max(0, int((source.settings or {}).get('count', 0) or 0)):,}"
            except (TypeError, ValueError):
                return "0"
    return "0"


def import_streambridge(path) -> dict[str, Any]:
    """Timed messages from StreamBridge's bridge.local.json (timedActions), added to yours (same words once).
    Returns the new settings unsaved: the window shows them and saves on Apply. Raises ValueError."""
    from pathlib import Path

    try:
        raw = json.loads(Path(path).read_text("utf-8"))
    except (OSError, ValueError) as exc:
        raise ValueError("That file couldn't be read as StreamBridge settings.") from exc
    definitions = ((raw.get("timedActions") or {}).get("definitions") or []) if isinstance(raw, dict) else []
    data = load()
    have = {item["text"].lower() for item in data["timed"]["items"]}
    added, everies, gates = 0, [], []
    for definition in definitions:
        if not isinstance(definition, dict) or not definition.get("enabled", True):
            continue
        places = [p for p in ((definition.get("target") or {}).get("deliveryPlatforms") or []) if p in PLACES]
        selection = definition.get("selection") or {}
        texts = list(selection.get("messages") or [])
        for platform, lines in (selection.get("messagesByPlatform") or {}).items():
            texts += [t for t in lines or [] if platform in PLACES]
        if not texts:
            continue
        everies.append(_int(definition.get("everyMinutes"), 15, 1, 240))
        gates.append(_int(((definition.get("gates") or {}).get("activity") or {}).get("minimumMessages"), 0, 0, 500))
        for text in texts:
            text = str(text).strip()[:REPLY_MAX]
            if text and text.lower() not in have:
                have.add(text.lower())
                data["timed"]["items"].append({"id": f"sb{len(data['timed']['items']) + 1}", "text": text,
                                               "places": places or ["twitch"], "enabled": True})
                added += 1
    if not added:
        raise ValueError("No timed messages were found in that file.")
    data["timed"]["every_min"] = min(everies) if everies else data["timed"]["every_min"]
    data["timed"]["min_lines"] = max(gates) if gates else data["timed"]["min_lines"]
    log.info("chat bot: %d timed messages brought in from StreamBridge", added)
    return clean(data)


# The bot account (Twitch) -----------------------------------------------------------------------------------

_BOT_TOKENS: list = [None]  # read from the keyring once, then kept here


def _bot_tokens() -> dict | None:
    if _BOT_TOKENS[0] is None:
        from sprigcast.output.keys import get_key

        try:
            _BOT_TOKENS[0] = json.loads(get_key(BOT_REF) or "{}")
        except (ValueError, Exception):
            _BOT_TOKENS[0] = {}
    return _BOT_TOKENS[0] or None


def _keep_bot(tokens: dict) -> None:
    from sprigcast.output.keys import set_key

    set_key(BOT_REF, json.dumps(tokens) if tokens else "")
    _BOT_TOKENS[0] = tokens or {}


BROWSER_BOTS = ("youtube", "kick")  # sign in in the browser (service_signin, bot=True); Twitch by device code


def bot_account(platform: str = "twitch") -> str:
    """The bot's name on a place, "" when no bot is signed in there (lines go out as your own account then).
    Cheap: Twitch's is kept in memory, YouTube's and Kick's in QSettings."""
    if platform in BROWSER_BOTS:
        from sprigcast.output import stream_details

        return stream_details.account(f"{platform}-bot")
    if platform != "twitch":
        return ""
    tokens = _bot_tokens()
    return str(tokens.get("login", "")) if tokens else ""


def bot_names() -> set[str]:
    """Every place's bot name, lower case (Chat Walkers never walks them)."""
    return {name.strip().lower() for name in (bot_account(p) for p in ("twitch", *BROWSER_BOTS)) if name.strip()}


def sign_in_bot(platform: str = "twitch"):
    """Start the bot's sign-in.

    Twitch: a twitch_auth.DeviceCode. Show its user_code and verification_uri (sign in there AS THE BOT ACCOUNT: a
    private browser window helps), then call poll_bot(code) every code.interval seconds.
    YouTube and Kick: a service_signin.Flow, made on the UI thread. Open flow.url in the browser (sign in AS THE BOT
    ACCOUNT: Google lets you pick it; for Kick a private window helps), then call finish_bot(flow) on a worker."""
    from sprigcast.output import twitch_auth

    if platform in BROWSER_BOTS:
        from sprigcast.output import service_signin

        try:
            return service_signin.begin(platform, bot=True)
        except service_signin.SignInError as exc:
            raise BotError(str(exc)) from exc
    if platform != "twitch":
        raise BotError("A bot account works on Twitch, YouTube and Kick.")
    cid = twitch_auth.client_id()
    reply = twitch_auth._post(twitch_auth.DEVICE_URL, {"client_id": cid, "scopes": BOT_SCOPES})
    if "error" in reply:
        raise BotError(f"Twitch refused to start sign-in: {reply['error'].get('message', reply['error'])}")
    return twitch_auth.DeviceCode(
        device_code=reply["device_code"], user_code=reply["user_code"],
        verification_uri=twitch_auth._with_code(reply["verification_uri"], reply["user_code"]),
        interval=int(reply.get("interval", 5)), expires_at=time.time() + int(reply.get("expires_in", 1800)))


def poll_bot(code) -> str:
    """One check of the bot's sign-in: its login once approved; raises twitch_auth.Pending while waiting and
    BotError when it can't be used (expired, declined, or it's your own account)."""
    from sprigcast.output import twitch_auth

    cid = twitch_auth.client_id()
    if time.time() > code.expires_at:
        raise BotError("The code expired. Click Sign In again.")
    reply = twitch_auth._post(twitch_auth.TOKEN_URL, {
        "client_id": cid, "scopes": BOT_SCOPES, "device_code": code.device_code,
        "grant_type": "urn:ietf:params:oauth:grant-type:device_code"})
    if "error" in reply:
        message = str(reply["error"].get("message", ""))
        if message in ("authorization_pending", "slow_down"):
            raise twitch_auth.Pending(message)
        raise BotError("Sign-in was declined on Twitch." if message == "access_denied"
                       else f"Twitch sign-in failed: {message or reply['error']}")
    users = twitch_auth._get("/users", reply["access_token"], cid).get("data") or []
    if not users:
        raise BotError("Twitch didn't return the bot account.")
    login, user_id = users[0]["login"], users[0]["id"]
    if login.lower() == str(twitch_auth.connected_account() or "").lower():
        raise BotError("That's your own account. Sign in with the bot account (a private window helps).")
    _keep_bot({"access_token": reply["access_token"], "refresh_token": reply.get("refresh_token", ""),
               "expires_at": time.time() + int(reply.get("expires_in", 3600)) - 60,
               "scope": list(reply.get("scope") or []), "login": login, "user_id": user_id})
    data = load()
    data["bot"]["twitch"] = {"login": login, "user_id": user_id}
    with _LOCK:
        _DATA.update(clean(data))
        _changed()
    log.info("chat bot: bot account signed in")
    return login


def finish_bot(flow, cancelled: threading.Event | None = None) -> str:
    """Wait for a YouTube or Kick bot's browser sign-in (sign_in_bot's Flow) and keep it: the bot's name. Worker
    thread. Raises BotError worded for the streamer (declined, timed out, or it's your own account) and
    service_signin.Cancelled when `cancelled` is set."""
    from sprigcast.output import service_signin

    try:
        fetched = flow.finish(cancelled)
    except service_signin.Cancelled:
        raise
    except service_signin.SignInError as exc:
        raise BotError(str(exc)) from exc
    data = load()
    data["bot"][flow.service] = {"login": fetched.account, "user_id": fetched.key}
    with _LOCK:
        _DATA.update(clean(data))
        _changed()
    log.info("chat bot: %s bot account signed in", flow.service)
    return fetched.account


def sign_out_bot(platform: str = "twitch") -> None:
    if platform in BROWSER_BOTS:
        from sprigcast.output import stream_details

        stream_details.sign_out(f"{platform}-bot")  # here and on the platform (best effort): a worker
    else:
        _keep_bot({})
    data = load()
    data["bot"].pop(platform, None)
    with _LOCK:
        _DATA.update(clean(data))
        _changed()
    log.info("chat bot: bot account signed out")


_BOT_LOCK = threading.Lock()


def _bot_refresh(tokens: dict) -> dict:
    from sprigcast.output import twitch_auth

    with _BOT_LOCK:
        latest = _bot_tokens() or tokens
        if latest.get("access_token") != tokens.get("access_token"):
            return latest
        reply = twitch_auth._post(twitch_auth.TOKEN_URL, {"client_id": twitch_auth.client_id(),
                                                          "grant_type": "refresh_token",
                                                          "refresh_token": latest.get("refresh_token", "")})
        if "error" in reply or not latest.get("refresh_token"):
            raise BotError("The bot's Twitch sign-in expired. Sign it in again (Tools › Chat › Chat Bot).")
        fresh = {**latest, "access_token": reply["access_token"],
                 "refresh_token": reply.get("refresh_token") or latest["refresh_token"],
                 "expires_at": time.time() + int(reply.get("expires_in", 3600)) - 60}
        _keep_bot(fresh)
        return fresh


_BROADCASTERS: dict[str, str] = {}


def _bot_send(channel: str, text: str) -> None:
    """Say text in a Twitch channel's chat as the bot account (Helix chat/messages, sender = the bot)."""
    from sprigcast.output import twitch_auth

    tokens = _bot_tokens()
    if not tokens:
        raise BotError("No bot account is signed in.")
    cid = twitch_auth.client_id()
    if time.time() >= float(tokens.get("expires_at", 0)):
        tokens = _bot_refresh(tokens)
    channel = channel.lower().lstrip("#")

    def attempt(tok: dict) -> dict:
        broadcaster = _BROADCASTERS.get(channel)
        if not broadcaster:
            own = twitch_auth._load() or {}
            if channel == str(own.get("login", "")).lower() and own.get("user_id"):
                broadcaster = str(own["user_id"])
            else:
                rows = twitch_auth._get(f"/users?login={urllib.parse.quote(channel)}", tok["access_token"],
                                        cid).get("data") or []
                if not rows:
                    raise BotError(f"No Twitch channel called {channel}.")
                broadcaster = str(rows[0]["id"])
            _BROADCASTERS[channel] = broadcaster
        return twitch_auth._post_json("/chat/messages", {"broadcaster_id": broadcaster, "sender_id": tok["user_id"],
                                                         "message": text[:CHAT_LIMITS["twitch"]]}, tok["access_token"], cid)

    try:
        reply = attempt(tokens)
    except PermissionError:
        reply = attempt(_bot_refresh(tokens))
    sent = (reply.get("data") or [{}])[0]
    if not sent.get("is_sent", False):
        raise BotError((sent.get("drop_reason") or {}).get("message") or "Twitch didn't post it")


# Saying a line ----------------------------------------------------------------------------------------------

_HUB: list = [None]  # the Chat panel's hub: which channel each place reads, YouTube's live video


def _channel(platform: str) -> str:
    if platform == "tiktok":  # no channel to name: TikFinity knows it; only while SprigCast can write there
        from sprigcast.chat import tikfinity, tikfinity_send

        return tikfinity.CHANNEL if tikfinity_send.ready() else ""
    if platform == "twitch":
        from sprigcast.output import twitch_auth

        return str(twitch_auth.connected_account() or "")
    hub = _HUB[0]
    if hub is None:
        return ""
    if platform == "youtube":
        return str(getattr(hub.readers.get("youtube"), "video", "") or "")
    try:
        return str(hub.names().get(platform) or "")
    except Exception:
        return ""


def split_message(text: str, limit: int, most: int = MOST_PARTS) -> list[str]:
    """text in pieces of at most `limit` characters, split between words (a word longer than a piece is cut), at
    most `most` pieces: the last one ends where its room does."""
    text = " ".join(str(text or "").split())
    if not text:
        return []
    limit = max(10, int(limit))
    parts: list[str] = []
    while text and len(parts) < most:
        if len(text) <= limit:
            parts.append(text)
            break
        cut = text.rfind(" ", 0, limit + 1)
        if cut <= limit // 3:  # one long word (a link): cut it rather than leave a tiny piece
            cut = limit
        parts.append(text[:cut].rstrip())
        text = text[cut:].lstrip()
    return parts


def parts_for(text: str, platform: str) -> list[str]:
    """The messages a line becomes on a place (the window counts them too)."""
    return split_message(text, CHAT_LIMITS.get(platform, 500), MOST_PARTS_ON.get(platform, MOST_PARTS))


# What a place refused, so the Chat Bot window and the phone can say so on the row (Dew, 2026-12-18: 8 Kick refusals
# in the logs and the streamer was never told). {"timer:<id>" | "command:<name>": {place: {"why", "at"}}}; a line
# that goes out on that place clears it.
_REFUSED: dict[str, dict[str, dict[str, Any]]] = {}
_REFUSED_LOCK = threading.Lock()


def refusals() -> dict[str, dict[str, str]]:
    """{"timer:<id>" | "command:<name>": {place: why}} for lines a place refused last time."""
    with _REFUSED_LOCK:
        return {what: {p: row["why"] for p, row in places.items()} for what, places in _REFUSED.items() if places}


_PLAIN_REFUSALS = (  # a place's own code -> words for the streamer (shown on the row)
    ("NO_LINKS_ERROR", "it doesn't take links from the bot here. Make the bot a moderator, or give it its own "
                       "wording without the link."),
    ("MAX_SPECIAL_CHARS_ERROR", "too many emoji or symbols. Use fewer, or give it its own wording."),
)


def plain_refusal(why: str) -> str:
    """A refusal as the streamer reads it: Kick's codes in words; anything else as the place worded it."""
    for code, words in _PLAIN_REFUSALS:
        if code in why:
            return words
    return why


def _refused(what: str, platform: str, why: str) -> None:
    if not what:
        return
    why = plain_refusal(why)
    with _REFUSED_LOCK:
        if why:
            _REFUSED.setdefault(what, {})[platform] = {"why": why[:300], "at": time.time()}
        elif what in _REFUSED:
            _REFUSED[what].pop(platform, None)


# YouTube's chat costs quota (Maple 2026-12-20, the 24/7 stream): each line sent is liveChatMessages.insert, 20
# units of the daily quota that every SprigCast user shares (10,000 a day unless Google raised it). Twitch and Kick
# have no such limit. So the bot's YouTube lines are budgeted per YouTube day (quota resets at midnight Pacific):
# YOUTUBE_LINES_A_DAY in all (~2,000 units, a fifth), of which game lines (a level, a find: GAME_LINES) take at most
# YOUTUBE_GAME_LINES_A_DAY and one per YOUTUBE_GAME_GAP_S, so replies to viewers still go out. Once YouTube says the
# quota is used up, no more YouTube lines until its next day. Your own lines typed in the chat panel aren't counted.
YOUTUBE_LINES_A_DAY = 100
YOUTUBE_GAME_LINES_A_DAY = 30
YOUTUBE_GAME_GAP_S = 300.0
GAME_LINES = ("word bloom",)  # what= of lines a game says on its own (no viewer asked)
ANSWER_LINES = ("right or wrong",)  # what= of a game telling viewers if their answer was right (stream_games.Verdicts)
YOUTUBE_ANSWER_LINES_A_DAY = 30
QUOTA_GONE = "daily limit for SprigCast is used up"  # stream_details._worded's quotaExceeded words
_YT_BUDGET: dict[str, Any] = {"day": "", "all": 0, "games": 0, "game_at": -1e9, "answers": 0, "gone": False,
                              "told": False}
_YT_LOCK = threading.Lock()


def _youtube_day() -> str:
    """YouTube's quota day: the date in Pacific time, when the quota resets."""
    import datetime

    try:
        from zoneinfo import ZoneInfo

        return datetime.datetime.now(ZoneInfo("America/Los_Angeles")).date().isoformat()
    except Exception:  # noqa: BLE001 (no time zone data): UTC-8, close enough for a daily count
        return (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=8)).date().isoformat()


def _youtube_may_send(what: str, parts: int = 1, now: float | None = None) -> str:
    """"" when this bot line (in `parts` messages) may go to YouTube now, and it's counted; else why not, worded for
    the streamer ("game": a game's own line skipped there quietly)."""
    now = time.monotonic() if now is None else now
    game, answer = what in GAME_LINES, what in ANSWER_LINES
    with _YT_LOCK:
        b = _YT_BUDGET
        day = _youtube_day()
        if b["day"] != day:
            b.update(day=day, all=0, games=0, game_at=-1e9, answers=0, gone=False, told=False)
        if b["gone"]:
            why = "YouTube's daily limit for SprigCast is used up, so YouTube gets no bot lines until tomorrow."
        elif b["all"] + parts > YOUTUBE_LINES_A_DAY:
            why = (f"the bot sent its {YOUTUBE_LINES_A_DAY} YouTube lines for today (each costs YouTube quota), "
                   "so this went to the other places only.")
        elif game and (b["games"] >= YOUTUBE_GAME_LINES_A_DAY or now - b["game_at"] < YOUTUBE_GAME_GAP_S):
            return "game"  # a game's own line: quietly Twitch/Kick only this time (YouTube sees the board on stream)
        elif answer and b["answers"] >= YOUTUBE_ANSWER_LINES_A_DAY:
            return "game"
        else:
            b["all"] += parts
            if answer:
                b["answers"] += 1
            if game:
                b["games"], b["game_at"] = b["games"] + 1, now
            return ""
        if not b["told"]:
            b["told"] = True
            log.info("chat bot: YouTube lines held back for today (%d sent; YouTube quota)", b["all"])
        return why


def _youtube_said_no(why: str) -> None:
    if QUOTA_GONE in why:
        with _YT_LOCK:
            _YT_BUDGET["gone"] = True


def youtube_budget() -> dict[str, Any]:
    """Today's YouTube bot lines: {"day", "sent", "games", "limit", "gameLimit", "quotaGone"} (chatbot.list)."""
    with _YT_LOCK:
        b = dict(_YT_BUDGET)
    return {"day": b["day"], "sent": b["all"], "games": b["games"], "limit": YOUTUBE_LINES_A_DAY,
            "gameLimit": YOUTUBE_GAME_LINES_A_DAY, "quotaGone": b["gone"]}


def reply_place(message) -> str:
    """Where a reply to `message` goes: its place, and on YouTube the live stream it was written in
    ("youtube@<video>"; Maple 2026-12-20: horizontal and vertical are two broadcasts with a chat each)."""
    platform = str(getattr(message, "platform", "") or "")
    room = str(getattr(message, "room", "") or "")
    return f"youtube@{room}" if platform == "youtube" and room else platform


def youtube_rooms() -> list[str]:
    """Every live YouTube stream whose chat is read now (the first is the one /live shows)."""
    hub = _HUB[0]
    reader = getattr(hub, "readers", {}).get("youtube") if hub is not None else None
    videos = [str(v) for v in (getattr(reader, "videos", None) or []) if v]
    if not videos:
        video = _channel("youtube")
        videos = [video] if video else []
    return videos


def _targets(place: str) -> list[tuple[str, str]]:
    """(platform, channel) a line for `place` goes to: "youtube@<video>" that stream's chat, plain "youtube" every
    live chat's, once each (two streams sharing a chat get it once; each line counted against the day's YouTube
    budget), the others their one channel."""
    platform, _, room = place.partition("@")
    if platform == "youtube":
        if room:
            rooms = [room]
        else:
            from sprigcast.chat import moderation

            rooms = moderation.youtube_one_per_chat(youtube_rooms())
        return [("youtube", r) for r in rooms]
    channel = _channel(platform)
    return [(platform, channel)] if channel else []


def can_say(place: str) -> bool:
    """A line for `place` has somewhere to go now (signed in on Twitch, a YouTube live chat read, a Kick channel named,
    TikFinity sending): the API's chat.send leaves the others out instead of saying it sent there."""
    try:
        if place == "tiktok":
            from sprigcast.chat import tikfinity_send

            if tikfinity_send.blocked():  # TikFinity is closed: it would be refused
                return False
        return bool(_targets(place))
    except Exception:  # noqa: BLE001 (a look, never a failed send)
        return False


PLUGIN_MODULE = "sprigcast_plugin_"  # the module name a plugin file is loaded under (plugins.load_plugin_file)


def sender_name(skip: tuple[str, ...] = ()) -> str:
    """Which part of SprigCast is sending a line: the first module on the call stack outside the chat paths (a
    plugin's file name, like "critter_catch"), for the log only (Dew 2026-12-23: a Test Only stream's lines took
    a while to trace)."""
    import sys

    paths = ("sprigcast.chat_bot", "sprigcast.community", "sprigcast.core.workers") + tuple(skip)
    frame = sys._getframe(1)
    while frame is not None:
        module = str(frame.f_globals.get("__name__", ""))
        if module.startswith(PLUGIN_MODULE):  # a plugin loaded from its file (plugins.load_plugin_file): its own
            return module[len(PLUGIN_MODULE):]  # name, never the engine or chat bot that called it (Maple, 12-26)
        if module.startswith("sprigcast.") and module not in paths:
            return module.rpartition(".")[2]
        frame = frame.f_back
    return "chat bot"


def _send_now(text: str, places, as_bot: bool = True, what: str = "", who: str = "") -> None:
    """Send on each place (a helper thread). what ("timer:<id>", "command:<name>"): whose line, so a refusal shows on
    its row. who: what sent it, for the log (sender_name())."""
    from sprigcast.chat import moderation

    sent: dict[str, int] = {}  # place -> how many of its chats took the line
    for platform, channel in [t for place in places for t in _targets(place)]:
        parts = parts_for(text, platform)
        if platform == "youtube" and (held := _youtube_may_send(what, len(parts))):
            if held != "game":
                _refused(what, platform, held)
            continue
        went = True
        for n, part in enumerate(parts):
            if n:
                time.sleep(PART_GAP_S)  # (a helper thread)
            try:
                if not _bot_say(platform, channel, part, as_bot):
                    moderation.say(platform, channel, part)
            except Exception as exc:  # worded for the streamer; never stops the other places
                log.info("chat bot: a %s line didn't go out (%s)", platform, exc)
                if platform == "youtube":
                    _youtube_said_no(str(exc))
                _refused(what, platform, str(exc) or type(exc).__name__)
                went = False
                break
        if went:
            RUN.spoke = time.monotonic()
            sent[platform] = sent.get(platform, 0) + 1
            _refused(what, platform, "")
    if sent.pop("tiktok", 0):  # TikFinity has yet to take it: "tiktok send:" says if it went (18 were dropped, 12-31)
        log.info("chat bot: line queued for tiktok (%s)", who or what or "chat bot")
    if sent:  # one line per send (Maple 2026-12-26: two YouTube broadcasts logged every send twice); no words
        log.info("chat bot: line sent on %s (%s)", ", ".join(p if n == 1 else f"{p} x{n}" for p, n in sent.items()),
                 who or what or "chat bot")


BOT_SIGNED_OUT = ("No bot account is signed in", "sign-in expired", "bot in again")  # BotError / ModerationError words


def _bot_unusable(exc: Exception) -> bool:
    """The bot can't send at all (not signed in, sign-in expired, a scope missing), as opposed to the place refusing
    the line (Kick's no-links rule, a ban, a timeout after the line may already be up): only the first falls back."""
    from sprigcast.chat import moderation
    from sprigcast.output import stream_details, twitch_auth

    if isinstance(exc, (moderation.NeedsAllow, stream_details.NeedsSignIn, twitch_auth.NeedsReconnect,
                        twitch_auth.MissingScope)):
        return True
    return isinstance(exc, (BotError, moderation.ModerationError)) and any(w in str(exc) for w in BOT_SIGNED_OUT)


def _bot_say(platform: str, channel: str, part: str, as_bot: bool) -> bool:
    """Send one part as the bot; False when it should go as your own account instead: no bot signed in there, or the
    bot's sign-in is unusable (user 2026-12-19 "so it never sends an error if a bot isnt signed in"). A refusal by
    the place itself (Fir: Kick's NO_LINKS_ERROR, a network error after the line went up) stays a refusal, so the
    amber note can still say to mod the bot and nothing posts twice or slips past the channel's rules."""
    from sprigcast.chat import moderation

    if not as_bot:
        return False
    try:
        if platform == "twitch" and bot_account():
            _bot_send(channel, part)
            return True
        if platform in BROWSER_BOTS and bot_account(platform):
            moderation.say(platform, channel, part, as_bot=True)
            return True
    except Exception as exc:
        if not _bot_unusable(exc):
            raise
        log.info("chat bot: the %s bot isn't signed in (%s), sending as your account", platform, exc)
    return False


def say(text: str, places=("twitch",), as_bot: bool = True, what: str = "") -> None:
    """The one path every bot line takes, on a helper thread: on each place the bot account when one is signed in
    there, else your own account."""
    from sprigcast.core import previews, workers

    text = str(text or "").strip()[:REPLY_MAX]
    if not text or previews.on():  # (a Preview's line is made up: never in the real chat)
        return

    # "chat game" and "plugin" say what kind of line it is, not whose: the log names the plugin itself (Dew, 01-01: a
    # Pond Cast catch was said, but its "(chat game)" line read as if the pond had said nothing)
    who = sender_name(_SPEND_PATHS) if what in ("", "chat game", "plugin") else what
    workers.run(_send_now, text, tuple(p for p in places if p.partition("@")[0] in SAY_PLACES), as_bot, what, who,
                name="chat-bot")


# Takes Over (Tools > AI, off until turned on): hellos, thank-yous, level-ups and shoutouts, worded a new way each
# time. Your own message is what goes out whenever the model can't, so nothing is ever left unsaid.

def _sends(kind: str, platform: str, data: dict) -> bool:
    """A first-time hello ("first"), welcome back ("back") or thank-you ("follow", "raid"...) goes out there: its switch
    is on, and its sender works there (the AI, else the Chat Bot). Either way it goes through _say_own(), once."""
    return _message_on(kind, data) and (chat_ai.voice_wants(kind, platform) or bool(data["enabled"]))


def ai_took(kind: str) -> tuple[str, ...]:
    """The places where the AI sends this kind of Chat Bot message, of the ones you're connected to (all of its places
    when you aren't connected anywhere yet)."""
    here = tuple(p for p in SAY_PLACES if _channel(p)) or tuple(chat_ai.load()["places"])
    return tuple(p for p in here if chat_ai.voice_wants(kind, p))


# Messages (user 2026-12-22 "main thing is to not have overlaps"): the Chat window's rows. Each has your words, one switch
# and one sender. The switch and words are kept with the Chat Bot's settings, the sender with the AI's.
MESSAGES = (("first", "First-Time Hello"), ("back", "Welcome Back"), ("follow", "Thank You (Follow)"),
            ("sub", "Thank You (Sub)"), ("resub", "Thank You (Resub)"), ("gift", "Thank You (Gift)"),
            ("raid", "Thank You (Raid)"), ("cheer", "Thank You (Cheer)"), ("levels", "Level Up"),
            ("shoutouts", "Shoutout"), ("live", "Go Live"))
BOT_ONLY = ("live",)  # rows only the Chat Bot sends (the AI has nothing to add to "we're live")


_MESSAGE_KEY = {"first": "first", "back": "streak", "live": "live"}  # the rows kept as {"enabled", "text"}


def _shout_command(data: dict) -> dict | None:
    """The command the Shoutout row stands for: !so, else the first one that gives a shoutout."""
    found = [c for c in data["commands"] if _shout_target(c, ["x"])]
    return next((c for c in found if c["name"] == "so"), found[0] if found else None)


def _message_on(kind: str, data: dict) -> bool:
    if kind in THANKS_KINDS:
        thanks = data["thanks"]
        return bool(thanks["enabled"] and thanks["on"][kind] and thanks[kind])
    if kind == "levels":
        return any(place["announce"] for place in data["levels"]["platforms"].values())
    if kind == "shoutouts":
        return bool((_shout_command(data) or {}).get("enabled"))
    return bool(data[_MESSAGE_KEY[kind]]["enabled"])


def _message_words(kind: str, data: dict) -> list[str]:
    """Its words, more than one when places have their own."""
    if kind in THANKS_KINDS:
        return [data["thanks"][kind]]
    if kind == "levels":
        return list(dict.fromkeys(place["text"] for place in data["levels"]["platforms"].values()))
    if kind == "shoutouts":
        command = _shout_command(data)
        return list(dict.fromkeys([command["reply"], *command["replies"].values()])) if command else [""]
    return [data[_MESSAGE_KEY[kind]]["text"]]


def messages(data: dict | None = None) -> list[dict[str, Any]]:
    """One row for each of MESSAGES: {"kind", "name", "words", "own_words" (some places have their own), "on",
    "by" ("bot" or "ai", as picked), "sent_by" (the one pick the window shows: "off", "bot" or "ai"), "ai_ok" (False
    for a row only the Chat Bot sends), "ai_places" (where the AI really sends it; the Chat Bot does the rest), "why"}.
    why, when it doesn't go as picked: "ai_off" (AI Replies is off or not set up, so the Chat Bot sends it), "bot_off",
    "levels_off", "no_command" (there's no shoutout command; turning the row on adds !so), else ""."""
    data = load() if data is None else data
    setting = chat_ai.load()
    rows = []
    for kind, name in MESSAGES:
        words = _message_words(kind, data)
        ai_ok = kind not in BOT_ONLY
        by = "ai" if ai_ok and setting["voice"]["enabled"] and setting["voice"][kind] else "bot"
        places = ai_took(kind) if ai_ok else ()
        why = ""
        if kind == "shoutouts" and _shout_command(data) is None:
            why = "no_command"
        elif kind == "levels" and not data["levels"]["enabled"]:
            why = "levels_off"
        elif not data["enabled"] and (kind in ("shoutouts", *BOT_ONLY) or (kind != "levels" and not places)):
            why = "bot_off"
        elif by == "ai" and not places:
            why = "ai_off"
        on = _message_on(kind, data)
        rows.append({"kind": kind, "name": name, "words": words[0], "own_words": len(words) > 1, "on": on, "by": by,
                     "sent_by": by if on else "off", "ai_ok": ai_ok, "ai_places": places, "why": why})
    return rows


def set_message(kind: str, on: bool | None = None, by: str | None = None, words: str | None = None) -> dict[str, Any]:
    """Change one row: its switch, its sender ("bot" or "ai") or its words (on every place). by "off" turns the row
    off and keeps its sender (Sent By's third pick; send on=True with "bot" or "ai" to turn it back on).
    Saved right away; the row as it is now. Raises ValueError worded for the window."""
    if kind not in dict(MESSAGES) or by not in (None, "bot", "ai", "off"):
        raise ValueError(f"No such message: {kind}")
    if by == "ai" and kind in BOT_ONLY:
        raise ValueError("Only the Chat Bot sends this one.")
    if by == "off":
        on = False
    if by == "off" or kind in BOT_ONLY:
        by = None
    if on is not None or words is not None:
        data = load()
        if on is not None:
            _switch_message(kind, on, data)
        if words is not None:
            _reword_message(kind, words.strip(), data)
        save(data)
    if by is not None:
        setting = chat_ai.load()
        voice = setting["voice"]
        if not voice["enabled"]:  # none was the AI's: only this one becomes it
            voice.update(dict.fromkeys(chat_ai.VOICE, False))
        voice[kind] = by == "ai"
        voice["enabled"] = any(voice[k] for k in chat_ai.VOICE)
        chat_ai.save(setting)
    return next(row for row in messages() if row["kind"] == kind)


def _switch_message(kind: str, on: bool, data: dict) -> None:
    if kind in THANKS_KINDS:
        thanks = data["thanks"]
        if not thanks["enabled"]:  # none went out: only this one starts
            thanks["on"] = dict.fromkeys(THANKS_KINDS, False)
        thanks["on"][kind] = on
        thanks["enabled"] = any(thanks["on"].values())
        if on and not thanks[kind]:
            thanks[kind] = THANKS_TEXT[kind]
    elif kind == "levels":
        for place in data["levels"]["platforms"].values():
            place["announce"] = on
    elif kind == "shoutouts":
        if _shout_command(data) is None and on:
            data["commands"].append(preset("so"))
        elif command := _shout_command(data):
            command["enabled"] = on
    else:
        data[_MESSAGE_KEY[kind]]["enabled"] = on


def _reword_message(kind: str, words: str, data: dict) -> None:
    if kind in THANKS_KINDS:
        data["thanks"][kind] = words or THANKS_TEXT[kind]
    elif kind == "levels":
        for place in data["levels"]["platforms"].values():
            place["text"] = words
    elif kind == "shoutouts":
        command = _shout_command(data)
        if command is None:
            raise ValueError("Turn on Shoutout first: it adds the !so command.")
        command["reply"], command["replies"] = words or preset("so")["reply"], {}
    else:
        data[_MESSAGE_KEY[kind]]["text"] = words or {"live": LIVE_TEXT}.get(kind, "")


def shared() -> dict[str, Any]:
    """Setup's Who, Places and Waits: what a new command starts with ("new" in the settings)."""
    return load()["new"]


def set_shared(**values) -> dict[str, Any]:
    """Change who, places, cooldown_s or viewer_cooldown_s once for both: new commands start with it, and the AI's
    replies use it too (their who, places and each viewer's wait). Commands you already have keep their own."""
    data = load()
    data["new"].update({k: v for k, v in values.items() if k in data["new"]})
    kept = save(data)["new"]
    setting = chat_ai.load()
    for key, mine in (("who", "who"), ("places", "places"), ("viewer_cooldown_s", "cooldown_s")):
        if key in values:
            setting[mine] = kept[key]
    chat_ai.save(setting)
    return kept


def _then(words: str, after: str) -> str:
    """`words`, then `after` in the same message. Words that end on a letter or number get a full stop first (Maple
    2026-12-26: "...see what's on with !schedule Choose a starter critter..." ran two sentences together)."""
    words, after = str(words or "").strip(), str(after or "").strip()
    if words and after and words[-1].isalnum():
        words += "."
    return f"{words} {after}".strip()


def _say_own(kind: str, words: str, place: str, who: tuple[str, ...] = (), about: str = "", line: str = "",
             viewer: str = "", after: str = "") -> None:
    """say(), in the AI's own words when it does this kind there. place: as reply_place() gives it. after: goes in
    the same message as it is, never reworded (a command to type)."""
    if not words or not chat_ai.voice_wants(kind, place.partition("@")[0]):
        say(_then(words, after), (place,))
        return
    from sprigcast.core import workers

    def job() -> None:
        _send_now(_then(_in_own_words(words, place, who, about, line, viewer), after), (place,), True)

    workers.run(job, name="chat-ai")


def _in_own_words(words: str, place: str, who: tuple[str, ...] = (), about: str = "", line: str = "",
                  viewer: str = "", to: str = "") -> str:
    """`words` the AI's way, or as they are. A helper thread only."""
    platform = place.partition("@")[0]
    setting = chat_ai.load()
    try:
        said = chat_ai.own_words(setting, _ai_system(setting, platform, viewer), words, who, about, line,
                                 CHAT_LIMITS.get(platform, REPLY_MAX), to)
    except Exception:  # whatever went wrong there, the message still goes out
        log.info("chat bot: the AI couldn't word a message", exc_info=True)
        said = ""
    if said:
        chat_ai.said(said)
        log.info("chat bot: a message in the AI's own words on %s", platform)  # no words or names
    return said or words


def _ai_system(setting: dict, platform: str, viewer: str = "") -> str:
    """The persona, what it remembers, and (Knows Your Viewers) what the Chat Bot knows about them."""
    bot = bot_account(platform) or next(iter(setting.get("names") or ()), "the bot")
    out = chat_ai.persona_for(setting, bot, _channel(platform) or "") + chat_ai.notes_for(viewer)
    return out


def viewer_facts(key: str, name: str, data: dict | None = None) -> str:
    """What the Chat Bot knows about a viewer, in words for the AI ("" for nothing): level, title, points, streak."""
    data = load() if data is None else data
    platform = key.partition(":")[0]
    if not name or not data["enabled"]:
        return ""
    known, levels, points = [], data["levels"], data["points"]
    level = level_of(key, data) if platform in levels["places"] else 0
    if level:
        title = chat_levels.title_for(level, levels)
        known.append(f"level {level}" + (f", with the title {title}" if title else ""))
    if points["enabled"] and platform in points["places"] and (have := points_of(key)):
        known.append(f"has {have:,} {points['name']}")
    if (streak := chat_extras.streak_of(key)) > 1:
        known.append(f"watched {streak} streams in a row")
    return f"{name} is {'; '.join(known)}." if known else ""


_MY = r"\b(?:my|i|i'm|im|me)\b"
_ASKS_LEVEL = re.compile(rf"(?=.*{_MY}).*\b(?:level|lvl|xp|title|rank)\b", re.IGNORECASE)
_ASKS_LIVE = re.compile(r"\bhow long\b.*\b(?:live|stream\w*|been on|online)\b|\buptime\b", re.IGNORECASE)
_ASKS_GAME = re.compile(r"\b(?:what|which|name of)\b.{0,20}\bgame\b|\bwhat (?:are|r) (?:you|we|they|u) playing\b",
                        re.IGNORECASE)


_ASKS_BOT = re.compile(r"\b(?:are|r)\s+(?:you|u)\s+(?:really\s+)?(?:a\s+|an\s+)?(?:real\b|human|bot|ai\b|robot|person)|"
                       r"\b(?:you['’]?re|ur|you\s+are)\s+(?:just\s+|only\s+)?(?:a\s+|an\s+)?(?:bot|ai\b|robot)", re.IGNORECASE)


def known_answer(text: str, message, data: dict) -> tuple[str, tuple[str, ...]]:
    """What the Chat Bot knows for certain about this question: (the plain answer, the words it must have), or
    ("", ()). Their own level, title and points, how long you've been live, the game, and a command that answers it."""
    platform, key, levels, points = message.platform, viewer_key(message), data["levels"], data["points"]
    mine = re.search(_MY, text, re.IGNORECASE)
    if data["enabled"] and levels["enabled"] and platform in levels["places"] and _ASKS_LEVEL.search(text):
        level = level_of(key, data)
        title = chat_levels.title_for(level, levels)
        return (f"You're level {level}" + (f" and your title is {title}." if title else "."),
                tuple(w for w in (str(level), title) if w))
    unit = points["name"].lower()
    if data["enabled"] and points["enabled"] and platform in points["places"] and mine and \
            re.search(rf"\bhow many\b.*\b(?:points|{re.escape(unit)})\b", text, re.IGNORECASE):
        have = f"{points_of(key):,}"
        return f"You have {have} {points['name']}.", (have,)
    if _ASKS_BOT.search(text):  # always the truth (platforms ask that AI replies are plain about it)
        return "Yep, I'm the stream's AI chat bot.", ("bot",)
    if _ASKS_LIVE.search(text) and _live_since() is not None:
        return f"The stream has been live for {uptime()}.", tuple(re.findall(r"\d+", uptime()))
    if _ASKS_GAME.search(text) and (game := _info(platform, "game")):
        return f"It's {game}.", (game,)
    asked = set(re.findall(r"\w+", text.lower()))
    word = next((c["name"] for c in data["commands"] if data["enabled"] and c["enabled"] and c["who"] == "everyone"
                 and c["name"] in asked and platform in c["places"] and not c.get("users") and "?" in text), "")
    return (f"Type !{word} in chat for that.", (f"!{word}",)) if word else ("", ())


def stream_facts(platform: str, data: dict | None = None) -> str:
    """What's on right now, for the AI's answers: the game, the title, how long you've been live and your commands."""
    data = load() if data is None else data
    out = []
    if _live_since() is not None:
        if game := _info(platform, "game"):
            out.append(f"The stream is showing {game}.")
        if title := _info(platform, "title"):
            out.append(f"The stream's title is \"{title[:140]}\".")
        out.append(f"It has been live for {uptime()}.")
    if data["enabled"] and (words := commands_for(platform, data)[:15]):
        out.append("Commands viewers can type: " + ", ".join("!" + w for w in words) + ".")
    return " ".join(out)


# Points and leaderboards ------------------------------------------------------------------------------------
# Viewers earn points while you're live: `amount` every `every_min` minutes for each one who chatted in the last
# `active_min` minutes, and `per_message` for each line (no viewer-list calls: chat is all it reads, so it works the
# same on Twitch, YouTube and Kick). A custom command can cost points. The ledger is its own file,
# plugins-data/chat-bot-points.json: {"month": "2026-12", "viewers": {"twitch:123": {"name", "points", "earned",
# "month"}}}: points to spend, earned all time, earned this month (leaderboards).

POINTS_FILE = "chat-bot-points.json"
_LEDGER: dict[str, Any] = {}
_LEDGER_LOCK = threading.RLock()


def _ledger_path():
    from sprigcast import community

    return community.data_file(POINTS_FILE)


# Points belong to the account you're signed in with on each place (user 2026-12-16 "points should be set to the
# account as well"): Twitch viewers' points under your Twitch account, Kick's under Kick's, YouTube's under YouTube's.
# Signed out of a place = its points wait (never deleted); another account has its own; signing back in brings them
# back. The file: {"month", "accounts": {"twitch:suraruisuh": {viewer key: row}}}; _LEDGER["viewers"] is the
# accounts signed in now, put together (viewer keys start with their place, so they split back by it).
OWNERS_EVERY_S = 5.0  # who's signed in is read again at most this often (QSettings, cheap)
_STORE: dict[str, dict[str, dict]] = {}
_OWNERS: dict[str, Any] = {"at": -1e9, "now": None}


def _row(v: dict) -> dict:
    return {"name": str(v.get("name", ""))[:40], "points": _int(v.get("points"), 0, 0, 10 ** 12),
            "earned": _int(v.get("earned"), 0, 0, 10 ** 12), "month": _int(v.get("month"), 0, 0, 10 ** 12),
            "xp": _int(v.get("xp"), 0, 0, 10 ** 12), "vip": bool(v.get("vip", False)),
            **{k: _int(v.get(k), 0, 0, 10 ** 12) for k in GAME_FIELDS if v.get(k)},  # only for viewers who played
            **{k: _int(v.get(k), 0, 0, 10 ** 12) for k in STAT_FIELDS if v.get(k)},
            **({"extra": more} if (more := {str(k)[:20]: _int(n, 0, 0, 10 ** 12) for k, n in v["extra"].items()}
                                   if isinstance(v.get("extra"), dict) else {}) else {}),
            **({"spent": kept} if (kept := _spent(v.get("spent"))) else {})}  # and only for ones who spent


# Where the points went (Maple 2026-12-26, the 24/7 show: a viewer's Leaves dropped 100 and only 50 could be traced).
# Each viewer's last SPENT_KEPT spends ride in their row as [when (epoch seconds), points, what for]; points given
# back are a row below 0. The log gets one line per spend with the amount, what for and the place, never who.
SPENT_KEPT = 10
SPENT_WHY_MAX = 24


def _spent(raw) -> list[list]:
    rows = [[_int(r[0], 0, 0, 10 ** 11), _int(r[1], 0, -10 ** 12, 10 ** 12), str(r[2])[:SPENT_WHY_MAX]]
            for r in (raw if isinstance(raw, list) else []) if isinstance(r, (list, tuple)) and len(r) == 3]
    return rows[-SPENT_KEPT:]


def _note_spend(row: dict, key: str, amount: int, why: str) -> None:
    """Under _LEDGER_LOCK. amount below 0: given back."""
    why = (why or "chat bot")[:SPENT_WHY_MAX]
    row["spent"] = [*row.get("spent", []), [int(time.time()), int(amount), why]][-SPENT_KEPT:]
    log.info("chat bot: %s points %s (%s, %s)", f"{abs(int(amount)):,}", "spent" if amount > 0 else "given back", why,
             key.split(":", 1)[0])  # never who


def spends(key: str) -> list[dict[str, Any]]:
    """A viewer's last spends, newest first: [{"at" (epoch seconds), "amount" (below 0: given back), "why"}]."""
    with _LEDGER_LOCK:
        row = _ledger()["viewers"].get(key) or {}
        return [{"at": at, "amount": amount, "why": why} for at, amount, why in reversed(row.get("spent", []))]


_SPEND_PATHS = ("sprigcast.stream_games",)  # passes a plugin's spend or chat line on: the plugin is whose it was


# The points games' board (chat_games !bigwins): kept in the same rows, only once a viewer has played. win_best: the
# biggest single win this month, streak: wins in a row now, streak_best: the longest this month. The month's two
# start again with the month's points board; win_ever is the biggest win of all time.
GAME_FIELDS = ("win_best", "win_ever", "streak", "streak_best")
# A viewer's stats: chat lines typed while you were live, minutes watched (counted with the points clock), and when
# they were first and last seen (epoch seconds).
STAT_FIELDS = ("lines", "watch_min", "first", "last")
_MONTH_GAME_FIELDS = ("win_best", "streak_best")


def _signed_in(platform: str) -> str:
    try:
        from sprigcast.output import stream_details

        return str(stream_details.account(platform) or "").strip().lower()
    except Exception:  # noqa: BLE001 (no Qt settings yet: nobody)
        return ""


def _tikfinity_on() -> bool:
    try:
        from sprigcast.chat import tikfinity

        return bool(tikfinity.enabled())
    except Exception:  # noqa: BLE001 (no Qt settings yet: off)
        return False


def owners(now: float | None = None) -> dict[str, str]:
    """{place: "place:account"} for each place signed in now (read at most every OWNERS_EVERY_S). TikTok, which
    has no sign-in, is there as TIKTOK_OWNER while Tools → TikFinity is on."""
    now = time.monotonic() if now is None else now
    if _OWNERS["now"] is None or now - _OWNERS["at"] >= OWNERS_EVERY_S:
        _OWNERS["at"] = now
        _OWNERS["now"] = {p: f"{p}:{a}" for p in PLACES if (a := _signed_in(p))}
        if _tikfinity_on():
            _OWNERS["now"]["tiktok"] = TIKTOK_OWNER
    return dict(_OWNERS["now"])


def _split_back() -> None:
    """The rows on show go back to their accounts (a place signed in only)."""
    shown = _LEDGER.get("owners") or {}
    for platform, owner in shown.items():
        _STORE[owner] = {k: v for k, v in _LEDGER["viewers"].items() if k.split(":", 1)[0] == platform}


def _show(found: dict[str, str]) -> None:
    """The accounts signed in now on show. A place's points from before accounts (kept as "place:") go to the
    first account that signs in there."""
    merged: dict[str, dict] = {}
    for platform, owner in found.items():
        waiting = _STORE.pop(f"{platform}:", None)
        if waiting:
            _STORE.setdefault(owner, {}).update({k: v for k, v in waiting.items() if k not in _STORE[owner]})
            log.info("chat bot: %s points from before accounts moved to the account signed in", platform)
        merged.update(_STORE.get(owner) or {})
    _LEDGER["viewers"] = merged
    _LEDGER["owners"] = dict(found)


def _legacy_twitch_owner() -> str:
    """Whose Twitch points the ones from before accounts are: the account that made your rewards (Root's
    community.legacy_owner(), else the login with the most entries in reward-ids.json). "" when unknown: then they
    wait for the first account that signs in on Twitch."""
    from sprigcast import community

    try:
        finder = getattr(community, "legacy_owner", None)
        if finder is not None:
            return str(finder() or "").strip().lower()
        held = community.load_json(community.data_file("reward-ids.json"))
        counts = {str(k).strip().lower(): len(v) for k, v in held.items() if isinstance(v, dict) and v and k}
        return max(counts, key=counts.get) if counts else ""
    except Exception:  # noqa: BLE001 (no file: unknown)
        return ""


def _ledger() -> dict[str, Any]:
    from sprigcast import community

    with _LEDGER_LOCK:
        if not _LEDGER:
            raw = community.load_json(_ledger_path())
            accounts = raw.get("accounts") if isinstance(raw.get("accounts"), dict) else {}
            _STORE.clear()
            for owner, viewers in accounts.items():
                if isinstance(viewers, dict):
                    _STORE[str(owner)] = {str(k): _row(v) for k, v in viewers.items() if isinstance(v, dict)}
            old = raw.get("viewers") if isinstance(raw.get("viewers"), dict) else {}
            if old:  # from before accounts: each place's go to the account signed in there now (a copy kept)
                path = _ledger_path()
                if path is not None:
                    community.save_json(path.with_name("chat-bot-points.before-accounts.json"), raw)
                found = owners()
                first = _legacy_twitch_owner()
                if first:  # Twitch's go to the account that made your rewards, not whoever is signed in now
                    found["twitch"] = f"twitch:{first}"
                for k, v in old.items():
                    if isinstance(v, dict):
                        platform = str(k).split(":", 1)[0]
                        _STORE.setdefault(found.get(platform, f"{platform}:"), {})[str(k)] = _row(v)
            _LEDGER.update(month=str(raw.get("month") or ""), viewers={}, owners={})
            _show(owners())
            if old:
                save_points()
        else:
            found = owners()
            if found != _LEDGER.get("owners"):  # signed in, out or as someone else: save, then theirs on show
                _split_back()
                _show(found)
                save_points()
        month = community.month_of(time.time())
        if _LEDGER["month"] != month:  # a new month: its leaderboard starts from nothing, for every account
            _split_back()
            for viewers in _STORE.values():
                for row in viewers.values():
                    row["month"] = 0
                    for k in _MONTH_GAME_FIELDS:
                        row.pop(k, None)
            _LEDGER["month"] = month
        return _LEDGER


def save_points() -> None:
    from sprigcast import community

    with _LEDGER_LOCK:
        if _LEDGER:
            _split_back()
            path = _ledger_path()
            if path is not None:
                community.save_json(path, {"month": _LEDGER["month"], "accounts": _STORE})


def _owned(key: str) -> bool:
    """A viewer's place has an account signed in (else their points wait)."""
    return key.split(":", 1)[0] in (_ledger().get("owners") or {})


def viewer_key(message) -> str:
    return f"{message.platform}:{getattr(message, 'user_id', '') or str(message.user).lower()}"


def points_of(key: str) -> int:
    row = _ledger()["viewers"].get(key)
    return row["points"] if row else 0


def add_points(key: str, amount: int, name: str = "", earned: bool = True, why: str = "") -> int:
    """Give (or, below 0, take) points; earned and this month's count only go up. The new balance. earned=False
    moves points without counting them as earned (the points games: a win is points won from the house or another
    viewer, so betting often never climbs the boards). why: what points taken were for (else the part of SprigCast
    that took them), kept in the viewer's last spends."""
    with _LEDGER_LOCK:
        if not _owned(key):
            return 0  # signed out there: points wait for the account
        row = _ledger()["viewers"].setdefault(key, {"name": name or key.split(":", 1)[-1], "points": 0, "earned": 0,
                                                    "month": 0})
        if name:
            row["name"] = name[:40]
        had = row["points"]
        row["points"] = max(0, had + int(amount))
        if amount < 0 and had > row["points"]:
            _note_spend(row, key, had - row["points"], why or sender_name(_SPEND_PATHS))
        if amount > 0 and earned:
            row["earned"] += int(amount)
            row["month"] += int(amount)
        return row["points"]


# Levels (chat_levels): XP beside the points, in the same rows --------------------------------------------------

def _not_a_viewer(key: str) -> bool:
    """Bots and your own accounts never level up (user 2026-12-20 "ignore bots and ur own accounts")."""
    platform, _, who = key.partition(":")
    names = {n.lower() for n in bot_names()} | {(_channel(platform) or "").lower()}
    row = _ledger()["viewers"].get(key) or {}
    return who.lower() in names or str(row.get("name", "")).lower() in names


def xp_of(key: str) -> int:
    row = _ledger()["viewers"].get(key)
    return int(row.get("xp", 0)) if row else 0


def level_of(key: str, data: dict | None = None) -> int:
    setting = (data or load())["levels"]
    return chat_levels.level_of(xp_of(key), setting) if setting["enabled"] else 0


def _feed_partner(key: str, amount: int, platform: str) -> None:
    """(user 2026-12-24) The viewer's partner critter levels with the XP they earn, and says once when it grows.
    Quick: a dict change, the file written later on a timer; never raises into the chat bot."""
    try:
        from sprigcast import partners

        partners.feed(key, amount, lambda words: _say_own("partners", words, platform, viewer=key))
    except Exception:  # noqa: BLE001
        log.info("chat bot: partner critter XP not given", exc_info=True)


def add_xp(key: str, amount: int, name: str = "", why: str = "chat", data: dict | None = None) -> int:
    """Give XP (levels on, their place counted, not a bot or you). Says a level-up in their chat, and (Twitch) makes
    them a VIP at vip_level once. The level now (0 for none given)."""
    data = load() if data is None else data
    setting = data["levels"]
    platform = key.split(":", 1)[0]
    if amount <= 0 or not _owned(key) or _not_a_viewer(key) or _TRYING.on:
        return 0
    _feed_partner(key, amount, platform)  # their partner critter earns it too, Levels on or off (partners.py)
    if not setting["enabled"] or platform not in setting["places"]:
        return 0
    with _LEDGER_LOCK:
        row = _ledger()["viewers"].setdefault(key, {"name": name or key.split(":", 1)[-1], "points": 0, "earned": 0,
                                                    "month": 0, "xp": 0, "vip": False})
        if name:
            row["name"] = name[:40]
        before = chat_levels.level_of(row.get("xp", 0), setting)
        row["xp"] = int(row.get("xp", 0)) + int(amount)
        after = chat_levels.level_of(row["xp"], setting)
        shown = row["name"]
        place = setting["platforms"][platform]
        vip_level = place.get("vip_level", 0)
        vip = bool(vip_level) and after >= vip_level and not row.get("vip")
        if vip:
            row["vip"] = True  # asked once: a refused VIP (no free slot) isn't asked again each level
    if after > before:
        log.info("chat bot: a viewer reached level %d on %s (%s)", after, platform, why)  # no names
        if place["announce"]:
            title = chat_levels.new_title(before, after, setting)
            text = place["title_text"] if title else place["text"]
            words = (text.replace("{user}", chat_levels.named(shown, after, setting)).replace("{name}", shown)
                     .replace("{level}", str(after)).replace("{title}", title))
            _say_own("levels", words, platform, (shown, title), viewer=key)
        save_points()
    if vip:
        _make_vip(key.split(":", 1)[1])
    return after


def _make_vip(user_id: str) -> None:
    """Twitch only: Kick's public API has no VIP or OG call, YouTube has no VIP role. A helper thread."""
    from sprigcast.core import workers

    def job() -> None:
        from sprigcast.output import twitch_auth

        try:
            twitch_auth.helix_send("POST", lambda uid: f"/channels/vips?broadcaster_id={uid}&user_id="
                                   f"{urllib.parse.quote(user_id)}", None, scope=twitch_auth.VIPS_SCOPE)
            log.info("chat bot: a viewer's level made them a VIP")
        except twitch_auth.TwitchAuthError as exc:  # no free VIP slot, a moderator already, or the sign-in is old
            log.info("chat bot: level VIP not given (%s)", str(exc)[:120])

    if user_id.isdigit():
        workers.run(job, name="chat-bot")


def _named(message, data: dict | None = None) -> str:
    """How the bot names someone: their title first ("Sprout Fern") once they've reached one."""
    user = str(getattr(message, "user", "") or "")
    data = load() if data is None else data
    setting = data["levels"]
    if not user or not setting["enabled"] or not setting["titles_in_replies"]:
        return user
    return chat_levels.named(user, chat_levels.level_of(xp_of(viewer_key(message)), setting), setting)


def _level_command(word: str, args: list[str], message, data: dict) -> str | None:
    setting = data["levels"]
    if not setting["enabled"] or word != setting["level_word"] or message.platform not in setting["places"]:
        return None
    if _find(word, data) is not None:
        return None  # a command of yours with that name wins
    key = _find_viewer(message.platform, args[0]) if args else viewer_key(message)
    row = _ledger()["viewers"].get(key or "")
    if not row:
        return f"No XP yet for {args[0].lstrip('@')}." if args else f"{message.user}, chat to earn XP!"
    got = chat_levels.progress(row.get("xp", 0), setting)
    who = chat_levels.named(row["name"], got["level"], setting)
    return f"{who} is level {got['level']} ({got['into']:,}/{got['next']:,} XP to the next)."


def reward(key: str, amount: Any, name: str = "", why: str = "a plugin") -> int:
    """A store plugin's thank-you in Chat Bot points (user 2026-12-17: First Five, Roll Call, Fan Crown, Critter
    Catch, Chat Walkers): only while Points are on and the viewer's place is one Points count on. Saved now. What
    was given (0 for nothing)."""
    try:
        amount = int(amount or 0)
        points = load()["points"]
    except Exception:  # noqa: BLE001 (no chat bot file yet)
        return 0
    if amount <= 0 or not points["enabled"] or key.split(":", 1)[0] not in points["places"] or not _owned(key):
        return 0
    add_points(key, amount, name)
    save_points()
    log.info("chat bot: %s gave points", why)
    data = load()
    if data["levels"]["per_reward"]:
        add_xp(key, data["levels"]["per_reward"], name, why, data)
    return amount


def spend(key: str, amount: int, why: str = "") -> bool:
    """Take `amount` points if the viewer has them (for a command's cost, or a plugin). why: what for, a few words
    ("!hydrate"; else the plugin's file name), kept in the viewer's last spends and said in the log."""
    why = why or sender_name(_SPEND_PATHS)
    with _LEDGER_LOCK:
        row = _ledger()["viewers"].get(key)
        if amount <= 0:
            return True
        if row is None or row["points"] < amount:
            return False
        row["points"] -= int(amount)
        _note_spend(row, key, int(amount), why)
        return True


def refund(key: str, amount: int, name: str = "") -> None:
    """Give back points spend() took: not earned again, so the leaderboards and levels don't move."""
    with _LEDGER_LOCK:
        row = _ledger()["viewers"].get(key) if _owned(key) else None
        if row is not None and amount > 0:
            row["points"] += int(amount)
            _note_spend(row, key, -int(amount), sender_name(_SPEND_PATHS))


def leaders(period: str = "month", count: int = 10) -> list[dict[str, Any]]:
    """The leaderboard: [{"key", "name", "score", "points"}], highest first. period "month" (earned this month),
    "all" (earned all time) or "points" (what they have to spend now)."""
    from sprigcast import ignored

    field = {"month": "month", "all": "earned", "points": "points"}.get(period, "month")
    rows = [{"key": k, "name": v["name"], "score": v[field], "points": v["points"]}
            for k, v in _ledger()["viewers"].items()
            if v[field] > 0 and not ignored.is_ignored(k.split(":", 1)[0], v["name"])]  # Ignore List: no place
    rows.sort(key=lambda r: (-r["score"], r["name"].lower()))
    return rows[:max(1, int(count))]


def rank_of(key: str, period: str = "month") -> int:
    for n, row in enumerate(leaders(period, 10 ** 6), 1):
        if row["key"] == key:
            return n
    return 0


def standings() -> tuple[list[dict[str, Any]], dict[str, int], str]:
    """For the Twitch extension (extension_link), on the UI thread: everyone on this month's board as leaders()
    gives it, each viewer's points to spend now {key: points}, and the month, read together."""
    with _LEDGER_LOCK:
        ledger = _ledger()
        return (leaders("month", 10 ** 6), {k: v["points"] for k, v in ledger["viewers"].items()},
                str(ledger["month"]))


def level_standings() -> list[dict[str, Any]]:
    """For the Twitch extension's Levels board: everyone with XP, [{"key", "name", "xp"}], most first."""
    from sprigcast import ignored

    with _LEDGER_LOCK:
        rows = [{"key": k, "name": v["name"], "xp": int(v.get("xp", 0))} for k, v in _ledger()["viewers"].items()
                if v.get("xp", 0) > 0]
    rows = [r for r in rows if not ignored.is_ignored(r["key"].split(":", 1)[0], r["name"])]
    rows.sort(key=lambda r: (-r["xp"], r["name"].lower()))
    return rows


def forget_viewer(key: str) -> None:
    """Their points, level and boards go (Delete My Data in the phone app: forget_viewer.py)."""
    with _LEDGER_LOCK:
        gone = _ledger()["viewers"].pop(key, None)
    if gone is not None:
        save_points()


def reset_points(what: str = "month") -> None:
    """The window's Reset: "month" (this month's board), or "all" (everyone's points and boards)."""
    with _LEDGER_LOCK:
        ledger = _ledger()
        if what == "all":
            ledger["viewers"].clear()
        else:
            for row in ledger["viewers"].values():
                row["month"] = 0
                for k in _MONTH_GAME_FIELDS:
                    row.pop(k, None)
    save_points()
    log.info("chat bot: points reset (%s)", what)


def backup_points(to_path) -> None:
    """Leaderboards' Back Up: everyone's points, levels and stats copied to a file (as kept now)."""
    import shutil

    save_points()
    path = _ledger_path()
    if path is None or not path.exists():
        raise ValueError("There are no points to back up yet.")
    shutil.copyfile(path, to_path)


def restore_points(from_path) -> None:
    """Leaderboards' Restore: a file Back Up made takes the place of today's points (today's kept beside it as
    chat-bot-points.before-restore.json). ValueError, worded for the window, when it isn't one."""
    from sprigcast import community

    raw = community.load_json(from_path)
    if not isinstance(raw, dict) or not isinstance(raw.get("accounts") or raw.get("viewers"), dict):
        raise ValueError("That file isn't a SprigCast points back-up.")
    path = _ledger_path()
    if path is None:
        raise ValueError("Points can't be kept on this computer.")
    with _LEDGER_LOCK:
        save_points()
        if path.exists():
            community.save_json(path.with_name("chat-bot-points.before-restore.json"), community.load_json(path))
        community.save_json(path, raw)
        _LEDGER.clear()  # read again from the file on the next look
    log.info("chat bot: points restored from a back-up")


def find_viewers(text: str, count: int = 8) -> list[dict[str, Any]]:
    """Leaderboards' Find a Viewer: [{"key", "name"}] whose name holds the words, most earned first."""
    text = text.strip().lstrip("@").lower()
    if not text:
        return []
    with _LEDGER_LOCK:
        rows = [(k, v) for k, v in _ledger()["viewers"].items() if text in str(v.get("name", "")).lower()]
    rows.sort(key=lambda kv: (-int(kv[1].get("earned", 0)), str(kv[1].get("name", "")).lower()))
    return [{"key": k, "name": v["name"]} for k, v in rows[:count]]


def _find_viewer(platform: str, name: str) -> str:
    name = name.lstrip("@").lower()
    for key, row in _ledger()["viewers"].items():
        if key.startswith(platform + ":") and row["name"].lower() == name:
            return key
    return ""


def earn_more(badges, points: dict) -> int:
    """Earn More: how many times the points this chatter earns (the biggest of what their badges give)."""
    badges, more = set(badges or ()), points["earn_more"]
    return max(1, more["subscribers"] if badges & SUBS else 1, more["vips"] if badges & VIPS else 1,
               more["moderators"] if badges & MODS else 1)


def _stat(key: str, name: str = "", lines: int = 0, watch_min: int = 0) -> None:
    """A viewer's stats move: a line typed, minutes watched; first and last seen are kept with them."""
    with _LEDGER_LOCK:
        if not _owned(key):
            return
        row = _ledger()["viewers"].setdefault(key, {"name": name or key.split(":", 1)[-1], "points": 0, "earned": 0,
                                                    "month": 0})
        now = int(time.time())
        row.setdefault("first", now)
        row["last"] = now
        if lines:
            row["lines"] = int(row.get("lines", 0)) + lines
        if watch_min:
            row["watch_min"] = int(row.get("watch_min", 0)) + watch_min


def viewer_stats(key: str) -> dict[str, Any] | None:
    """One viewer, for their card on Leaderboards: {name, points, earned, month, xp, lines, watch_min, first, last
    (epoch seconds, 0 unknown), extra ({kind: points}), spends (their last ones)}; None when they aren't known."""
    with _LEDGER_LOCK:
        row = _ledger()["viewers"].get(key)
        if row is None:
            return None
        out = {k: row.get(k, 0) for k in ("points", "earned", "month", "xp", *STAT_FIELDS)}
        out.update(name=row["name"], extra=dict(row.get("extra") or {}))
    out["spends"] = spends(key)
    return out


def _watched(minutes: int) -> str:
    hours, minutes = divmod(int(minutes), 60)
    return f"{hours:,} h {minutes} min" if hours else f"{minutes} min"


def extra_of(key: str, kind: str) -> int:
    """A viewer's balance of one of the extra kinds of points."""
    with _LEDGER_LOCK:
        return int(((_ledger()["viewers"].get(key) or {}).get("extra") or {}).get(kind, 0))


def add_extra(key: str, kind: str, amount: int, name: str = "") -> int:
    """Give (or, below 0, take) one of the extra kinds of points; never below 0. The new balance."""
    with _LEDGER_LOCK:
        if not _owned(key):
            return 0
        row = _ledger()["viewers"].setdefault(key, {"name": name or key.split(":", 1)[-1], "points": 0, "earned": 0,
                                                    "month": 0})
        have = row.setdefault("extra", {})
        have[kind] = max(0, int(have.get(kind, 0)) + int(amount))
        return have[kind]


def spend_extra(key: str, kind: str, amount: int) -> bool:
    """Take `amount` of an extra kind if the viewer has them."""
    with _LEDGER_LOCK:
        if amount <= 0:
            return True
        if not _owned(key) or extra_of(key, kind) < amount:
            return False
        add_extra(key, kind, -amount)
        return True


def _extra_command(word: str, args: list[str], message, points: dict) -> str | None:
    """An extra kind's own word: !gems shows yours (or !gems @name), and a moderator's !gems give @name 50 gives
    (below 0 takes). None when the word isn't one."""
    kind = next((k for k in points["extra"] if k["word"] == word), None)
    if kind is None:
        return None
    if args and args[0].lower() == "give":
        if not (set(getattr(message, "badges", ()) or ()) & MODS):
            return ""
        key = _find_viewer(message.platform, args[1]) if len(args) > 2 else ""
        if len(args) < 3 or not re.fullmatch(r"-?\d{1,9}", args[2]):
            return f"Use !{word} give @name amount"
        if not key:
            return f"No {kind['name']} yet for {args[1].lstrip('@')}."
        left = add_extra(key, kind["key"], int(args[2]))
        save_points()
        log.info("chat bot: a moderator gave an extra kind of points")
        return f"{_ledger()['viewers'][key]['name']} now has {left:,} {kind['name']}."
    key = _find_viewer(message.platform, args[0]) if args else viewer_key(message)
    if not key:
        return f"No {kind['name']} yet for {args[0].lstrip('@')}."
    row = _ledger()["viewers"].get(key)
    return f"{row['name'] if row else message.user} has {extra_of(key, kind['key']):,} {kind['name']}."


def _points_command(word: str, args: list[str], message, data: dict) -> str | None:
    """!points, !top and the moderators' !givepoints: the answer, or None when the word isn't one of them."""
    points = data["points"]
    if not points["enabled"] or message.platform not in points["places"]:
        return None
    unit = points["name"]
    extra = _extra_command(word, args, message, points)
    if extra is not None:
        return extra
    if word == points["stats_word"]:
        key = _find_viewer(message.platform, args[0]) if args else viewer_key(message)
        stats = viewer_stats(key) if key else None
        if stats is None:
            return f"Nothing yet for {args[0].lstrip('@') if args else message.user}."
        since = time.strftime("%b %Y", time.localtime(stats["first"])) if stats["first"] else ""
        return (f"{stats['name']} has watched for {_watched(stats['watch_min'])} and typed {stats['lines']:,} "
                f"line{'' if stats['lines'] == 1 else 's'}" + (f" (here since {since})." if since else "."))
    if word == points["points_word"]:
        key = _find_viewer(message.platform, args[0]) if args else viewer_key(message)
        if not key:
            return f"No {unit} yet for {args[0].lstrip('@')}."
        row = _ledger()["viewers"].get(key)
        who = row["name"] if row else message.user
        rank = rank_of(key)
        return f"{who} has {points_of(key):,} {unit}" + (f" (#{rank} this month)." if rank else ".")
    if word == points["top_word"]:
        top = leaders("month", points["top_count"])
        if not top:
            return f"No {unit} earned this month yet."
        return f"Top {unit} this month: " + " · ".join(f"{n}. {r['name']} {r['score']:,}" for n, r in enumerate(top, 1))
    if word == points["give_word"]:
        if not (set(getattr(message, "badges", ()) or ()) & MODS):
            return ""
        if len(args) < 2:
            return f"Use !{word} @name amount"
        try:
            amount = int(args[1])
        except ValueError:
            return f"Use !{word} @name amount"
        key = _find_viewer(message.platform, args[0])
        if not key:
            return f"No {unit} yet for {args[0].lstrip('@')}."
        left = add_points(key, amount)
        save_points()
        log.info("chat bot: a moderator gave points")
        return f"{_ledger()['viewers'][key]['name']} now has {left:,} {unit}."
    return None


def games_record(key: str, net: int, name: str = "") -> None:
    """A points game ended for a viewer: net won (above 0) or lost. Keeps their biggest win and their streak."""
    with _LEDGER_LOCK:
        row = _ledger()["viewers"].get(key)
        if row is None or not net:
            return
        if net > 0:
            row["win_best"] = max(int(row.get("win_best", 0)), net)
            row["win_ever"] = max(int(row.get("win_ever", 0)), net)
            row["streak"] = int(row.get("streak", 0)) + 1
            row["streak_best"] = max(int(row.get("streak_best", 0)), row["streak"])
        else:
            row.pop("streak", None)


def games_board(key: str = "", count: int = 10) -> dict[str, Any]:
    """!bigwins and the Twitch extension: {"wins": [{"key", "name", "best"}] biggest single win this month first,
    "streak": {"name", "best"} (the month's longest, or None), "mine": {"best", "streak"} for key (or None)}. The
    Ignore List keeps a viewer off it."""
    from sprigcast import ignored

    with _LEDGER_LOCK:
        viewers = _ledger()["viewers"]
        rows = [(k, v) for k, v in viewers.items() if v.get("win_best") or v.get("streak_best")]
        mine = viewers.get(key) if key else None
        mine = {"best": int(mine.get("win_best", 0)), "streak": int(mine.get("streak", 0))} if mine else None
    rows = [(k, v) for k, v in rows if not ignored.is_ignored(k.split(":", 1)[0], v["name"])]
    wins = sorted((r for r in rows if r[1].get("win_best")), key=lambda r: (-r[1]["win_best"], r[1]["name"].lower()))
    longest = min(rows, key=lambda r: (-int(r[1].get("streak_best", 0)), r[1]["name"].lower()), default=None)
    return {"wins": [{"key": k, "name": v["name"], "best": int(v["win_best"])} for k, v in wins[:max(1, count)]],
            "streak": ({"name": longest[1]["name"], "best": int(longest[1].get("streak_best", 0))}
                       if longest and longest[1].get("streak_best") else None),
            "mine": mine}


def _bank() -> "chat_games.Bank":
    def move(key: str, amount: int, name: str = "") -> int:
        return add_points(key, amount, name, earned=False)  # a win isn't earned: the boards stay fair

    return chat_games.Bank(points_of, move, save_points, load()["points"]["name"], games_record,
                           lambda key: games_board(key, chat_games.BOARD_NAMES), _partner_cheer)


def _partner_cheer(key: str, won: bool) -> dict | None:
    """The viewer's partner critter cheering their win or drooping at their loss (partners.cheer), None without one
    (the games show no critter then)."""
    try:
        from sprigcast import partners

        return partners.cheer(key, won)
    except Exception:  # noqa: BLE001 (no partner data: no critter)
        return None


def _games_command(word: str, args: list[str], message, data: dict, now: float,
                   taken: dict[str, str] | None = None) -> str | None:
    """The points games (chat_games): the answer ("" for a quiet one), or None when the word isn't a game. A
    store plugin's own word (Chat Walkers' !duel while its duels are on) wins."""
    points = data["points"]
    if not points["enabled"] or message.platform not in points["places"]:
        return None
    game = chat_games.words(data["games"]).get(word)
    if game is None or word in (plugin_words() if taken is None else taken):
        return None
    if _TRYING.on:
        return chat_games.describe(game, data["games"], points["name"])
    key = viewer_key(message)
    if not _owned(key):
        return ""  # signed out there: no points to play with

    def find(name: str) -> tuple[str, str]:
        other = _find_viewer(message.platform, name)
        return (other, _ledger()["viewers"][other]["name"]) if other else ("", "")

    boss = bool(set(getattr(message, "badges", ()) or ()) & MODS)
    # heard() says the answer it gets back, so play() itself stays quiet here: saying it in both places posted every
    # game result twice (user 2026-12-19, !roulette and !slots)
    challenged = key in chat_games.TABLE.duels
    answer = chat_games.play(game, args, key, _named(message, data), message.platform, boss, data["games"], _bank(),
                             now, _live_since() is not None, lambda text: None, find)
    # XP only for a game really played (a bet placed, or a duel taken): a help line ("Use !slots <bet>") gives none
    played = chat_games.TABLE.played.get(key) == now or (challenged and key not in chat_games.TABLE.duels)
    if answer and played and game not in chat_games.ITEM_GAMES and data["levels"]["per_game"]:
        add_xp(key, data["levels"]["per_game"], message.user, "a game", data)
    return answer


def _emote_game_done(done: dict, place: str, data: dict) -> None:
    """An Emote Combo ended or an Emote Pyramid was finished: the prize is paid (where points are on) and it's said."""
    points = data["points"]
    pays = bool(done["prize"] and points["enabled"] and place in points["places"])
    if pays:
        winners = done["who"] if done["game"] == "combo" else {done["key"]: done["name"]}
        for key, name in winners.items():
            add_points(key, done["prize"], name)
        save_points()
    say(chat_emote_games.words(done, points["name"] if pays else ""), (place,))


def _games_tick(now: float) -> None:
    for done in chat_emote_games.one().tick(now):
        _emote_game_done(done, done["place"], load())
    if chat_games.TABLE.busy():
        data = load()
        chat_games.tick(now, _bank() if data["points"]["enabled"] else None,
                        lambda text, place: say(text, (place,)), games=data["games"])


def _bingo_line(text: str, message, data: dict, now: float) -> str:
    """Emote Bingo (chat_games): a plain chat line that posts the secret emote wins, with XP for the win like a game.
    Nothing is checked while no bingo is open."""
    if message.platform not in chat_games.TABLE.bingos or getattr(_TRYING, "on", False):
        return ""
    points = data["points"]
    if not points["enabled"] or message.platform not in points["places"] or getattr(message, "ignored", ""):
        return ""
    key = viewer_key(message)
    if not _owned(key):
        return ""
    answer = chat_games.bingo_heard(text, key, _named(message, data), message.platform, data["games"], _bank(), now)
    if answer:
        if data["levels"]["per_game"]:
            add_xp(key, data["levels"]["per_game"], message.user, "a game", data)
        say(answer, (reply_place(message),))
    return answer


def _earn(now: float) -> None:
    """Points for the viewers who chatted lately, every `every_min` minutes while live."""
    data = load()
    points, levels = data["points"], data["levels"]
    if not (points["enabled"] or levels["enabled"]) or not _viewers_live():
        RUN.earn_at = None
        return
    every = points["every_min"] * 60.0
    if RUN.earn_at is None:
        RUN.earn_at = now + every
        return
    if now < RUN.earn_at:
        return
    RUN.earn_at = now + every
    recent = now - points["active_min"] * 60.0
    given = 0
    for key, (name, at) in list(RUN.active.items()):
        if at < recent:
            del RUN.active[key]
            continue
        boost = RUN.boost.get(key, 1)
        if points["enabled"] and points["amount"]:
            add_points(key, points["amount"] * boost, name)
            given += 1
        for kind in points["extra"] if points["enabled"] else ():
            if kind["amount"]:
                add_extra(key, kind["key"], kind["amount"] * boost, name)
        _stat(key, name, watch_min=points["every_min"])
    for key, (name, at) in list(RUN.watching.items()):
        if at < recent:
            del RUN.watching[key]
        elif levels["enabled"] and levels["per_watch"]:
            add_xp(key, levels["per_watch"], name, "watching", data)
    save_points()
    if given:
        log.info("chat bot: points for %d viewers", given)


# Running: commands and timed messages ------------------------------------------------------------------------

class _Run:
    def __init__(self):
        self.seen = -1  # FEED version last read
        self.newest = None  # arrival time of the newest line read (None: nothing read yet)
        self.used: dict[str, float] = {}  # command -> when it last answered
        self.viewer: dict[tuple[str, str], float] = {}  # (command, viewer) -> when they last used it
        self.lines = 0  # chat lines since the last timed message
        self.next_at: float | None = None  # when the next timed message is due (None: not live)
        self.bag: list[str] = []  # timed message ids left in this round
        self.info: dict[str, dict[str, str]] = {}  # place -> {"game", "title", "viewers"} as last read
        self.info_at = -1e9
        self.clock_minute = ""  # the last clock minute the scheduled timed messages were looked at
        self.active: dict[str, tuple[str, float]] = {}  # viewer -> (name, last chatted): who earns points
        self.boost: dict[str, int] = {}  # viewer -> their Earn More multiplier (from their last line's badges)
        self.watching: dict[str, tuple[str, float]] = {}  # the same for XP (levels on without points too)
        self.xp_at: dict[str, float] = {}  # viewer -> when a chat line last gave XP
        self.walked: set[str] = set()  # viewers whose walk-on sound played this stream
        self.earn_at: float | None = None
        self.stream_since: float | None = None  # the stream per-stream things belong to
        self.kept: dict[tuple[str, ...], int] = {}  # {random:a-b:keep}: (command, viewer, range) -> number
        self.also_used: dict[tuple[str, int], float] = {}  # (command, its n-th Also Does) -> when it last ran
        self.last_timed = ""  # the timed message sent last: never twice in a row
        self.says_used: dict[str, float] = {}  # command -> when a Says phrase last answered
        self.greet = ""  # a hello waiting for the AI to put it in its answer to the same line
        self.spoke = -1e9  # time.monotonic() of the last line that went out
        self.thanked: dict[tuple[str, str], float] = {}  # (kind, place) -> when it last thanked
        self.nuke: tuple[str, str, float] = ("", "", -1e9)  # a moderator's !nuke waiting for its second go
        self.locked = False  # a moderator's !lock is on (so !unlock and its timer only undo ours)

    def reset(self) -> None:
        self.__init__()


RUN = _Run()


def _live_since() -> float | None:
    from sprigcast.plugin_hooks import live_for_viewers

    return live_for_viewers()  # a Test Only stream isn't live for chat


_NOT_TWITCH = [False]  # live, but not on Twitch, at the last look (logged once each time it starts)


def _twitch_live() -> bool:
    """Live on Twitch, for Offline Lock (Twitch's Shield Mode): a YouTube-only live turned Shield Mode off (Dew 01-01,
    "offline lock: live again"). Places that can't be told (no window yet) count as live, as before."""
    if _live_since() is None:
        _NOT_TWITCH[0] = False
        return False
    places = chat_extras.live_places()
    # a custom place to a server it can't name may be a restream to Twitch: that one still counts
    elsewhere = places is not None and "twitch" not in places and not places & {"", "custom"}
    if elsewhere and not _NOT_TWITCH[0]:
        log.info("bot defense: live, but not on Twitch, so Offline Lock keeps Twitch chat as it is")
    _NOT_TWITCH[0] = elsewhere
    return not elsewhere


def _viewers_live() -> bool:
    """Live where viewers see it: not only Twitch's bandwidth test (Dew, build 21: a hidden test stream counted as
    a stream). Unknown places (no window yet) count as live, as before. The window's thread only."""
    return _live_since() is not None and chat_extras.live_places() != set()


def uptime(now_mono: float | None = None) -> str:
    since = _live_since()
    if since is None:
        return "offline"
    seconds = int(max(0.0, (time.monotonic() if now_mono is None else now_mono) - since))
    hours, minutes = seconds // 3600, seconds % 3600 // 60
    return f"{hours}h {minutes}m" if hours else f"{minutes}m"


def _rank_ok(who: str, badges) -> bool:
    badges = set(badges or ())
    if who == "moderators":
        return bool(badges & MODS)
    if who == "vips":
        return bool(badges & (MODS | VIPS))
    if who == "subscribers":
        return bool(badges & (MODS | VIPS | SUBS))
    return True


_FILL = re.compile(r"\{([a-z0-9]+)(?::([^{}]*))?\}", re.IGNORECASE)


def commands_for(platform: str, data: dict | None = None) -> list[str]:
    """{commands}: what viewers can type on a place: your commands that are on there, the points words, and the
    plugins' own (A to Z, no doubles)."""
    data = load() if data is None else data
    words = {c["name"] for c in data["commands"] if c["enabled"] and platform in c["places"]
             and not situational(c, platform)}
    points = data["points"]
    if points["enabled"] and platform in points["places"]:
        words |= {points["points_word"], points["top_word"], points["stats_word"]}
        words |= {k["word"] for k in points["extra"]}
        words |= {w for w in chat_games.words(data["games"]) if w != "accept"}
    try:
        words |= set(plugin_words()) - SITUATIONAL  # Chat Walkers' !accept and !royale only mean something mid-game
    except Exception:  # noqa: BLE001 (no window yet: yours only)
        pass
    return sorted(words)


def _random_user(platform: str, now_mono: float | None = None) -> str:
    from sprigcast.chat.feed import FEED

    now_mono = time.monotonic() if now_mono is None else now_mono
    _, lines = FEED.snapshot()
    names = sorted({line.message.user for line in lines if getattr(line.message, "platform", "") == platform
                    and not line.message.notice and not getattr(line.message, "ignored", "")
                    and now_mono - line.at < RECENT_S and line.message.user})
    return random.choice(names) if names else ""


def _random_number(spec: str, keep_for: tuple[str, ...] = ()) -> str:
    """{random:1-100}; {random:1-12:keep}: the same viewer gets the same number all stream, for this command
    (keep_for: (command, viewer)); a new stream rolls fresh ones."""
    spec, _, keep = (spec or "1-100").partition(":")
    low, _, high = spec.strip().partition("-")
    try:
        a, b = int(low), int(high or low)
    except ValueError:
        a, b = 1, 100
    if keep.strip().lower() != "keep" or not keep_for or not keep_for[-1]:
        return str(random.randint(min(a, b), max(a, b)))
    _new_stream_check()
    key = (*keep_for, f"{min(a, b)}-{max(a, b)}")
    if key not in RUN.kept:
        if len(RUN.kept) > 20000:  # a huge chat over a very long stream: never grows without end
            RUN.kept.clear()
        RUN.kept[key] = random.randint(min(a, b), max(a, b))
    return str(RUN.kept[key])


def _new_stream_check() -> bool:
    """True once when a new stream started (or the first look): per-stream things start over."""
    since = _live_since()
    if since is not None and since != RUN.stream_since:
        if chat_extras.live_places() == set():  # only test streams viewers never see: not a stream (Dew, b21)
            return False  # looked at again each second, so a real place joining later still counts it
        RUN.stream_since = since
        RUN.kept.clear()
        RUN.walked.clear()
        return True
    return False


_MATH = re.compile(r"\{math:((?:[^{}]|\{[a-z0-9]+(?::[^{}]*)?\})*)\}", re.IGNORECASE)
_MATH_OK = re.compile(r"^[0-9+\-*/%().,\sx×÷^]{1,80}$")


def math_words(sum_text: str) -> str:
    """{math:...}: the answer of a small sum ("" when it isn't one). Numbers, + - * / % ^ and brackets only, worked
    out by hand here (never eval), with the size of everything kept small."""
    import ast
    import operator

    text = sum_text.replace(",", "").replace("x", "*").replace("×", "*").replace("÷", "/").replace("^", "**")
    if not _MATH_OK.match(sum_text):
        return ""
    ops = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
           ast.Mod: operator.mod, ast.FloorDiv: operator.floordiv}

    def work(node) -> float:
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and abs(node.value) < 1e15:
            return node.value
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
            value = work(node.operand)
            return -value if isinstance(node.op, ast.USub) else value
        if isinstance(node, ast.BinOp):
            left, right = work(node.left), work(node.right)
            if isinstance(node.op, ast.Pow):
                if abs(left) > 1e6 or abs(right) > 20:
                    raise ValueError("too big")
                return left ** right
            if type(node.op) in ops:
                return ops[type(node.op)](left, right)
        raise ValueError("not a sum")

    try:
        value = work(ast.parse(text.strip(), mode="eval").body)
    except (SyntaxError, ValueError, ZeroDivisionError, OverflowError, TypeError, RecursionError):
        return ""
    if isinstance(value, complex) or abs(value) >= 1e15:
        return ""
    return f"{int(value):,}" if float(value).is_integer() else f"{value:,.2f}".rstrip("0").rstrip(".")


def fill_words(template: str, platform: str, message=None, args=(), count: int = 0, data: dict | None = None,
               slow: bool = False, command: str = "") -> str:
    """template with its fill-ins (FILLS) for a place; one not known stays as typed. message None: a timed message
    (no one asked: {user} and {target} are left empty). slow: also the ones that ask the web about someone
    ({targetgame}, {followage}) and fetch a Sap's link: only on a helper thread (otherwise empty, and a Sap gives
    its last answer). command: whose {random:a-b:keep} it is."""
    args = [str(a) for a in args]
    user = str(getattr(message, "user", "") or "") if message is not None else ""
    data = load() if data is None else data
    template = chat_counters.fill(template)  # {count:name}: one of your counters
    template = chat_facts.fill(template)  # {fact}, {fact:sloth}: from our own list

    def one(match: re.Match) -> str:
        key, extra = match.group(1).lower(), match.group(2)
        if key.isdigit():
            n = int(key)
            return args[n - 1] if 1 <= n <= len(args) else ""
        if key == "user":
            return _named(message, data) if message is not None else user
        if key in ("target", "touser"):
            return args[0].lstrip("@") if args else user
        if key in ("args", "query"):
            return " ".join(args)
        if key == "channel":
            return _channel(platform) or ""
        if key in ("place", "platform"):
            return PLACE_NAMES.get(platform, platform.title())
        if key == "bloom":
            return chat_extras.bloom_name()
        if key == "recording":
            return chat_extras.recording()
        if key == "streak":
            return str(chat_extras.streak_of(viewer_key(message))) if message is not None else ""
        if key == "quote":
            return chat_extras.quote(args)
        if key == "addquote":
            if _TRYING.on:  # Test Chat changes nothing
                return "Quote added."
            return chat_extras.add_quote(args, user, platform, _info(platform, "game")) if message is not None else ""
        if key in ("editquote", "subquote", "delquote"):
            from sprigcast import chat_quotes

            if _TRYING.on or message is None:
                number = (args or [""])[0].lstrip("#")
                number = number if number.isdigit() else "12"  # a preview sample may hold a name, not a number
                return f"Quote #{number} {'changed' if key == 'editquote' else 'deleted'}."
            return chat_quotes.chat_edit(list(args)) if key == "editquote" else chat_quotes.chat_delete(list(args))
        if key == "join":
            if _TRYING.on:
                return str(len(chat_extras.STREAM.entries) + 1)
            return chat_extras.join(viewer_key(message), user, platform) if message is not None else ""
        if key == "raffle":
            return "(someone who typed !join)" if _TRYING.on else chat_extras.draw()
        if key == "uptime":
            return uptime()
        if key in ("game", "title", "viewers"):
            return _info(platform, key)
        if key in ("targetgame", "followage"):
            return _asked(key, platform, message, args) if slow else ""
        if key == "count":
            return match.group(0) if extra else f"{count:,}"  # {count:name} with no such counter stays as typed
        if key == "deaths":
            return deaths_now()
        if key == "commands":
            return ", ".join("!" + w for w in commands_for(platform, data))
        if key == "points":
            return f"{points_of(viewer_key(message)):,}" if message is not None else ""
        if key == "pointsname":
            return data["points"]["name"]
        if key == "randomuser":
            return _random_user(platform)
        if key == "random":
            viewer = f"{platform}:{getattr(message, 'user_id', '') or user.lower()}" if message is not None else ""
            return _random_number(extra or "", (command, viewer))
        if key == "pick":
            choices = [c.strip() for c in (extra or "").split("|") if c.strip()]
            return random.choice(choices) if choices else ""
        if key == "time":
            return time.strftime("%I:%M %p").lstrip("0")
        return match.group(0)

    def in_link(match: re.Match) -> str:  # a quick Sap link's own fill-ins, made link-safe
        said = one(match)
        return said if said == match.group(0) else urllib.parse.quote(said, safe="")

    if "{math:" in template.lower():  # (its own fill-ins first: {math:{1}*2})
        template = _MATH.sub(lambda m: math_words(_FILL.sub(one, m.group(1))), template)
    found = chat_sap.spans(template)
    if not found:
        return " ".join(_FILL.sub(one, template).split())
    # Each {sap:...} is set aside first (it may hold {user} inside), and what a site sends back is never read as
    # fill-ins of ours
    held, pieces, at = [], [], 0
    for start, end, _inside in found:
        pieces.append(template[at:start] + f"\x00{len(held)}\x00")
        held.append(template[start:end])
        at = end
    pieces.append(template[at:])
    filled = _FILL.sub(one, "".join(pieces))
    def fill_with(text: str, safe) -> str:  # a named Sap's own link, body or field name: our fill-ins, made safe
        return _FILL.sub(lambda m: said if (said := one(m)) == m.group(0) else safe(said), text)

    answers = [chat_sap.fill(sap, lambda link: _FILL.sub(in_link, link), fetch=slow, ok=_sap_ok, fill_with=fill_with)
               for sap in held]
    filled = re.sub("\x00(\\d+)\x00", lambda m: answers[int(m.group(1))].replace("\x00", ""), filled)
    return " ".join(filled.split())




def fill(reply: str, message, args: list[str], count: int, command: str = "") -> str:
    return fill_words(reply, message.platform, message, args, count, command=command)


def dry_fill(reply: str, message, args: list[str], count: int, command: str = "") -> str:
    """fill() for a preview (Ready-Made samples, the replies editor): like Test Chat, nothing changes. No quote is
    saved, nobody joins, no raffle is drawn or closed, no points or XP (Dew, 0.7 test build 1: opening Ready-Made
    saved a real quote from the !addquote sample)."""
    before = getattr(_TRYING, "on", False)
    _TRYING.on = True
    try:
        return fill(reply, message, args, count, command)
    finally:
        _TRYING.on = before


def _find(word: str, data: dict) -> dict | None:
    for command in data["commands"]:
        if word == command["name"] or word in command["aliases"]:
            return command
    return None


def _match(text: str, data: dict) -> tuple[dict, str, list[str]] | None:
    """The command a chat line uses, the word it used, and the words after it (Location Start only)."""
    low = text.strip().lower()
    words = low.split()
    for command in data["commands"]:
        for word in (command["name"], *command["aliases"]):
            trigger = "!" + word
            where = command["location"]
            if where == "exact" and low == trigger:
                return command, word, []
            if where == "start" and words and words[0] == trigger:
                return command, word, text.split()[1:]
            if where == "anywhere" and trigger in words:
                return command, word, []
    return None


def heard(message, now: float | None = None, taken: dict[str, str] | None = None) -> str:
    """One chat line: the bot's answer ("" for none), already sent. now: time.monotonic()."""
    now = time.monotonic() if now is None else now
    text = str(getattr(message, "text", "") or "")
    if getattr(message, "notice", False):
        return ""
    if getattr(message, "ignored", "") != "" and chat_ai.is_echo(text):
        return ""  # what the AI just said, shown back from your own account: "try !discord" isn't you asking
    data = load()
    if not data["enabled"]:  # Tools > AI is its own section: it answers even with the Chat Bot off
        if not chat_ai.on() or getattr(message, "ignored", "") not in ("", "own"):
            return ""
        if text.lstrip().lower().split()[:1] == ["!recap"]:
            return _ai_recap(message, now)
        return "" if text.lstrip().startswith("!") else _ai_reply(text, message, data, now)
    if text.lstrip().startswith("!"):
        return _bang(text, message, data, now, taken)
    if "!" in text:  # a command used anywhere in the line ("gg !lurk")
        answer = _bang(text, message, data, now, taken)
        if answer:
            return answer
    if not getattr(message, "ignored", ""):
        for done in chat_emote_games.one().line(message, viewer_key(message), message.user, now):
            _emote_game_done(done, message.platform, data)
    won = _bingo_line(text, message, data, now)
    if won:
        return won
    found = _says(text, message, data, now)
    return _answer(found, message, data, now, taken) if found else _ai_reply(text, message, data, now)


def _ai_reply(text: str, message, data: dict, now: float) -> str:
    """Free AI replies (chat_ai, off until turned on): a plain line that talks to the bot gets the model's short
    answer, from a helper thread. "" here: the answer comes later, or not at all (busy, cooldown, no runner)."""
    setting = chat_ai.load()  # its own section, Tools > AI
    if not setting["enabled"] or not chat_ai.allowed(setting) or message.platform not in setting["places"]:
        return ""
    if getattr(message, "ignored", "") or not _rank_ok(setting.get("who", "everyone"), message.badges):
        return ""
    # Never your bot accounts or your own signed-in account (user 2026-12-22: "should still ignore bot accounts and
    # the streamer own account"), whatever the Ignore List says.
    user = str(getattr(message, "user", "")).lower()
    bots = bot_names()
    if user in bots | {(_channel(message.platform) or "").lower()} or set(message.badges or ()) & {"broadcaster",
                                                                                                    "owner"}:
        return ""
    if not chat_ai.addressed(text, set(ai_answers_to())):
        return ""
    key = viewer_key(message)
    turn = chat_ai.GATE.take(key, now, setting["cooldown_s"])
    if not turn:
        log.info("chat bot: AI reply skipped on %s (busy, or asked again too soon)", message.platform)
        return ""
    from sprigcast.core import workers

    system = _ai_system(setting, message.platform, f"{message.platform}:{user}")
    if setting["knows"]:
        facts = " ".join(f for f in (stream_facts(message.platform, data), viewer_facts(key, message.user, data)) if f)
        system += f" What you know, to use only when it fits: {facts}" if facts else ""
    greet, RUN.greet = RUN.greet, ""  # their hello goes into this answer, so they get one message, not two
    small = not (chat_ai.hosted(setting) or chat_ai.member(setting))
    if greet and small:
        system += " They were just welcomed, so don't say hello: only answer."  # (your hello goes in front, as it is)
    elif greet:
        system += f" They just arrived, so start with a few words of this hello: \"{greet}\""
    fact, must = known_answer(text, message, data) if setting["knows"] else ("", ())
    asked = chat_ai.reply_line(setting, message.user, text, fact)
    turns = chat_ai.talk_with(key, message.user)  # what the two of them said just before
    platform, who, place = message.platform, message.user, reply_place(message)
    shown = _at_named(message, data)

    def job() -> None:
        if turn == "wait" and not chat_ai.GATE.wait_take(chat_ai.GATE_WAIT_S):
            if greet:
                _send_now(greet, (place,), True)
            return
        words = ""
        try:
            if fact and not chat_ai.follows_chat(setting):
                words = fact  # nothing to ask: the smallest free models get even a fact they were given wrong
            else:
                words = chat_ai.tidy(chat_ai.ask(setting, system, asked, most=1600, turns=turns),
                                     setting["max_words"], CHAT_LIMITS.get(platform, REPLY_MAX))
            if fact:
                words = chat_ai.sure(words, fact, must)
            if words:
                chat_ai.talked(key, text, _unnamed(words, who))
                words = f"{greet} {_unnamed(words, who)}" if greet and small else f"{shown} {_unnamed(words, who)}"
                words = words[:CHAT_LIMITS.get(platform, REPLY_MAX)]
                chat_ai.said(words)
                _send_now(words, (place,), True)
                log.info("chat bot: AI reply sent on %s", platform)  # no words or names
            chat_ai.went("" if words else "The model answered with nothing.")
        except chat_ai.AIError as exc:
            chat_ai.went(str(exc))
            log.info("chat bot: no AI reply (%s)", exc)
        finally:
            chat_ai.GATE.done()
            if greet and not words:
                _send_now(greet, (place,), True)

    workers.run(job, name="chat-ai")
    return ""


def _at_named(message, data: dict) -> str:
    """"Sprout @Fern": their title, once they've earned one, before the name the bot answers."""
    named = _named(message, data)
    return f"{named[:-len(message.user)]}@{message.user}"


def _unnamed(words: str, who: str) -> str:
    """The answer without the name the model began it with (the bot puts it there itself)."""
    rest = re.sub(rf"^(?:hey|hi|hello)?[\s,]*@?{re.escape(who)}\b(?!['’])[\s,:!.-]*", "", words, count=1, flags=re.IGNORECASE)
    rest = re.sub(rf"\s*@{re.escape(who)}\b,?", "", rest, flags=re.IGNORECASE).strip()  # ("🤔 @Moss, I think...")
    return rest or words


_RECAP_LAST = [-1e9]


def _ai_recap(message, now: float) -> str:
    """!recap (Tools > AI, off until turned on): the model sums up recent chat for a viewer who just came in, from
    a helper thread, once per its cooldown for the whole chat."""
    setting = chat_ai.load()
    recap = setting["recap"]
    if not (setting["enabled"] and recap["enabled"] and chat_ai.allowed(setting)) or message.platform not in setting["places"]:
        return ""
    if getattr(message, "ignored", "") not in ("", "own") or not _rank_ok(recap["who"], message.badges):
        return ""
    if now - _RECAP_LAST[0] < recap["cooldown_s"]:
        return ""
    _RECAP_LAST[0] = now
    from sprigcast.core import workers

    platform, channel = message.platform, _channel(message.platform) or ""

    def job() -> None:
        line = chat_ai.recap_line(CHAT_LIMITS.get(platform, REPLY_MAX), channel)
        if line:
            chat_ai.said(line)
            _send_now(line, (platform,), True)
            log.info("chat bot: recap sent on %s", platform)

    workers.run(job, name="chat-ai")
    return ""


def ai_answers_to() -> list[str]:
    """The names a chat line can use to get an AI reply: its Name, your bot accounts', then Also Answers To. With none,
    "@bot", so it never sits there turned on with nobody able to ask it anything."""
    setting = chat_ai.load()
    own = [setting["name"].lower()] if setting.get("name") else []
    return list(dict.fromkeys([*own, *sorted(bot_names()), *(setting.get("names") or ())])) or ["bot"]


def _ai_auto() -> None:
    """Chat Summary by itself, and the recap in chat when that's turned on and you're live, on a helper thread."""
    from sprigcast.core import workers

    setting = chat_ai.load()
    channel = next((c for c in (_channel(p) for p in PLACES) if c), "")
    places: tuple[str, ...] = ()
    if setting["auto"]["post"] and _viewers_live():
        live = chat_extras.live_places()
        places = tuple(p for p in setting["places"] if live is None or p in live)

    def job() -> None:
        if not chat_ai.auto_summary(channel=channel) or not places:
            return
        line = chat_ai.recap_line(min(CHAT_LIMITS.get(p, REPLY_MAX) for p in places), channel)
        if line:
            chat_ai.said(line)
            _send_now(line, places, True)
            log.info("chat bot: recap by itself sent on %s", ", ".join(places))

    workers.run(job, name="chat-ai")


JOIN_QUIET_S = 45.0  # Join In waits this long after anything else the bot said (a timed message, a hello, an answer)


def _ai_join(now: float) -> None:
    """Join In: the bot answers a viewer nobody aimed at it, or asks chat a question, on a helper thread."""
    from sprigcast.core import workers

    setting = chat_ai.load()
    live = chat_extras.live_places()
    places = tuple(p for p in setting["places"] if live is None or p in live)
    bots = bot_names()
    mine = {(_channel(p) or "").lower() for p in PLACES}
    pick = chat_ai.join_pick(now, bots | mine, set(ai_answers_to())) if places else None
    if pick is None:
        return
    what, platform, who, _text = pick
    if what == "answer":
        if platform not in places:
            return
        places = (platform,)
    if chat_ai.GATE.take("join", now, 0) is not True:
        return
    system = _ai_system(setting, places[0], f"{platform}:{who.lower()}" if who else "")
    if setting["knows"] and (facts := stream_facts(places[0])):
        system += f" What you know, to use only when it fits: {facts}"
    limit = min(CHAT_LIMITS.get(p, REPLY_MAX) for p in places)

    def job() -> None:
        try:
            words = chat_ai.join_line(setting, system, pick, limit)
            if words and who and not words.lower().lstrip("@").startswith(who.lower()):
                words = f"@{who} {words}"[:limit]
            if words:
                chat_ai.said(words)
                _send_now(words, places, True)
            log.info("chat bot: joined in on %s (%s)", ", ".join(places), what if words else "nothing to add")
        except chat_ai.AIError as exc:
            log.info("chat bot: didn't join in (%s)", exc)
        finally:
            chat_ai.GATE.done()

    workers.run(job, name="chat-ai")


def _ai_learn() -> None:
    """Chat Memory: the model reads the newest chat for notes worth keeping, on a helper thread."""
    from sprigcast.core import workers

    channel = next((c for c in (_channel(p) for p in PLACES) if c), "")
    workers.run(chat_ai.learn, channel, name="chat-ai")


def _says(text: str, message, data: dict, now: float):
    """A plain line holding a command's Says phrase: (command, its name, []), or None. Never for a bot, the Ignore
    List or your own lines, never for a line starting with "!", and each command's Says waits says_cooldown_s."""
    if text.lstrip().startswith("!") or getattr(message, "ignored", ""):
        return None
    if str(getattr(message, "user", "")).lower() in bot_names() | {(_channel(message.platform) or "").lower()}:
        return None
    command = says_command(text, data, message.platform)
    if command is None:
        return None
    if now - RUN.says_used.get(command["name"], -1e9) < command.get("says_cooldown_s", SAYS_COOLDOWN_S):
        return None
    RUN.says_used[command["name"]] = now
    log.info("chat bot: !%s answered a Says phrase", command["name"])
    return command, command["name"], []


def says_command(text: str, data: dict, platform: str) -> dict | None:
    """The first turned-on command on `platform` with a Says phrase in the plain line `text` (whole words)."""
    line = f" {plain_words(text)} "
    for command in data["commands"]:
        if command.get("says") and command["enabled"] and platform in command["places"] \
                and any(f" {phrase} " in line for phrase in command["says"]):
            return command
    return None


def _sap_ok(words: str) -> bool:
    """May the bot say what a site sent back? Not when it holds one of Auto Mod's blocked words or spam-bot lines
    (whether Auto Mod is on or not: the lists are yours)."""
    try:
        from sprigcast.chat import automod

        return not automod.one().listed(words)
    except Exception:  # noqa: BLE001 (the check never stops a reply)
        return True


def _draws_wallet(data: dict) -> chat_draws.Wallet:
    """The Chat Bot's points for the ticket giveaway and bets: points won or given back aren't earned again."""
    return chat_draws.Wallet(spend, lambda key, amount, name="": add_points(key, amount, name, earned=False),
                             data["points"]["name"])


def _draws_command(word: str, args: list[str], message, data: dict) -> str | None:
    """The ticket giveaway and bets (chat_draws), where points are on: the answer, or None when the word isn't one."""
    points = data["points"]
    if word not in chat_draws.WORDS or not points["enabled"] or message.platform not in points["places"]:
        return None
    if _TRYING.on:  # Test Chat changes nothing
        return {"bet": "Bets: !bet open Will we win? | Yes | No, then viewers type !bet 1 100."}.get(
            word, "Ticket giveaway: !giveaway open, then viewers type !ticket.")
    key, badges = viewer_key(message), set(message.badges or ())
    if not _owned(key):
        return ""  # signed out there: no points to put in
    who = {"key": key, "name": _named(message, data), "place": message.platform, "boss": bool(badges & MODS),
           "sub": bool(badges & SUBS), "vip": bool(badges & VIPS)}
    return chat_draws.command(word, args, who, _draws_wallet(data))


def _queue_command(word: str, args: list[str], message, data: dict) -> str | None:
    """The viewer queue's words (chat_queue.WORDS), while it's turned on: the answer ("" for none), or None when the
    word isn't one. Joining can cost Chat Bot points, given back to whoever leaves or is cleared before their turn."""
    queue = chat_queue.one()
    if word not in chat_queue.WORDS or not queue.enabled:
        return None
    boss = bool(set(message.badges or ()) & MODS)
    if word in chat_queue.BOSS_WORDS and not boss:
        return ""
    key, named = viewer_key(message), _named(message, data)
    points = data["points"]
    cost = queue.cost if points["enabled"] and message.platform in points["places"] else 0
    if word == "joinq":
        at = queue.position(key)
        if at:
            return f"{named}, you're #{at} in the queue."
        if not queue.open:
            return "The queue is closed right now."
        if cost and not spend(key, cost, "!joinq"):
            return f"{named}, joining the queue costs {cost:,} {points['name']}."
        at = queue.join(key, message.user, message.platform)
        if not at:
            if cost:
                refund(key, cost, message.user)
            return "The queue is full."
        return f"{named} joined the queue at #{at}."
    if word == "posq":
        at = queue.position(key)
        return f"{named}, you're #{at} of {len(queue.people)} in the queue." if at else \
            f"{named}, you're not in the queue. Type !joinq to join."
    if word == "leaveq":
        if not queue.leave(key):
            return ""
        if cost:
            refund(key, cost, message.user)
        return f"{named} left the queue."
    if word == "nextq":
        called = queue.next(int(args[0]) if args and args[0].isdigit() else 1)
        if not called:
            return "The queue is empty."
        names = ", ".join(f"{p['name']} ({p['place'].title()})" if p["place"] != message.platform else p["name"]
                          for p in called)
        left = len(queue.people)
        return f"Up next: {names}!" + (f" {left} still waiting." if left else "")
    if word == "clearq":
        for person in queue.clear():
            if queue.cost and points["enabled"]:
                refund(person["key"], queue.cost, person["name"])
        return "The queue is cleared."
    queue.apply(open=word == "openq")
    return "The queue is open. Type !joinq to join." if word == "openq" else "The queue is closed."


MOD_WORDS = ("permit", "nuke", "warn", "lock", "unlock")
NUKE_ASK_S = 30  # how long a !nuke waits for the same moderator to type it again
LOCK_MINUTES = 10  # how long !lock keeps Twitch chat followers-only


def _mod_command(word: str, args: list[str], message, data: dict, now: float) -> str | None:
    """Moderators' !permit, !nuke, !warn, !lock and !unlock (Auto Mod's "mod_commands"): the answer ("" for one
    that says nothing), or None when the word isn't one of them or isn't theirs to use. A command of yours with
    the same name wins, except !permit: the pass is given and your command still answers. Everything that asks a
    platform runs on a helper thread and says its own line when it's done."""
    if word not in MOD_WORDS or not set(message.badges or ()) & MODS:
        return None
    from sprigcast.chat import automod, mod_log
    from sprigcast.core import workers

    mod = automod.one()
    if not mod.settings["mod_commands"]:
        return None
    own = _find(word, data)
    name = (args[0] if args else "").lstrip("@")
    place, platform = reply_place(message), message.platform
    if word == "permit":
        seconds = mod.permit(name)
        if not seconds:
            return None if own else ""
        mod_log.note("permit", platform, by="mod", mod=message.user, user=name, seconds=seconds)
        log.info("chat bot: a moderator's permit on %s (%d s)", platform, seconds)  # no names
        return None if own else f"@{name}, Auto Mod lets your lines through for the next {seconds} seconds."
    if own is not None:
        return None
    if word == "nuke":
        phrase = " ".join(args).lower()
        if not phrase:
            return ""
        asked, who, until = RUN.nuke
        if (asked, who) == (phrase, viewer_key(message)) and now <= until:
            RUN.nuke = ("", "", -1e9)

            def nuke() -> None:
                people, _lines = mod.nuke(phrase, mod=message.user)
                if people:
                    _send_now(f"{people} chatter{'' if people == 1 else 's'} timed out for "
                              f"{_moderation.length_words(automod.NUKE_TIMEOUT_S)}.", (place,), True)

            workers.run(nuke, name="chat-bot-nuke")
            return ""
        found = mod.nuke_find(phrase)
        if not found:
            return "No line in the last few minutes has that."
        RUN.nuke = (phrase, viewer_key(message), now + NUKE_ASK_S)
        people = len({(m.platform, m.user_id) for m in found})
        return (f"{len(found)} line{'' if len(found) == 1 else 's'} from {people} chatter{'' if people == 1 else 's'} "
                f"{'has' if len(found) == 1 else 'have'} that. Type the same !nuke again within {NUKE_ASK_S} seconds "
                f"to time them out.")
    if word == "warn":
        return _mod_warn(mod, name, " ".join(args[1:]), message)
    off = word == "unlock" or (args[:1] and args[0].lower() in ("off", "end", "stop"))
    workers.run(lock_chat, not off, message.user, place, name="chat-bot-lock")
    return ""


def _mod_warn(mod, name: str, reason: str, message) -> str:
    """!warn name reason: the place's own warning where it has one, else a chat line as you. Never the channel's
    owner or a moderator; someone chat hasn't seen on that place gets nothing."""
    from sprigcast.chat import mod_log, to_apps
    from sprigcast.core import workers

    platform = message.platform
    user_id, badges = to_apps.seen(name).get(platform, ("", ()))
    if not name or not user_id:
        return f"SprigCast hasn't seen {name} in this chat." if name else ""
    if set(badges) & MODS:
        return ""
    channel = (str(getattr(message, "room", "") or "") if platform == "youtube" else "") or mod.channel(platform)
    reason = " ".join(reason.split())[:300] or mod.settings["warning"]

    def warn() -> None:
        try:
            mod.warn(platform, channel, name, user_id, reason)
        except Exception as exc:  # noqa: BLE001 (worded for the logbook: no name, no words)
            log.info("chat bot: a moderator's warning on %s didn't work (%s)", platform,
                     str(exc) if isinstance(exc, _moderation.ModerationError) else type(exc).__name__)
            return
        mod_log.note("warn", platform, by="mod", mod=message.user, user=name, why=reason)
        log.info("chat bot: a moderator's warning on %s", platform)

    workers.run(warn, name="chat-bot-warn")
    return ""


def lock_chat(on: bool = True, mod: str = "", place: str = "twitch") -> bool:
    """Lock 10 Min (a moderator's !lock, or the Quick Mode: mod "" = you): Twitch chat followers-only for
    LOCK_MINUTES, then open again; off ends it early. Asks Twitch, so call it on a helper thread. Only Twitch lets
    an app change this. A followers-only chat that was on already is left as it is. True when it changed."""
    from sprigcast import chat_actions, chat_modes
    from sprigcast.chat import mod_log

    by = "mod" if mod else "you"
    try:
        if not on:
            if not RUN.locked:
                return False
            RUN.locked = False
            chat_modes.set_modes({"followersOnly": -1}, "twitch")
            mod_log.note("unlock", "twitch", by=by, mod=mod)
            _send_now("Chat is open to everyone again.", (place,), True)
            return True
        if (chat_modes.get()["places"].get("twitch") or {}).get("followersOnly", -1) >= 0:
            return False  # followers-only already (yours, or a lock still running)
        chat_modes.set_modes({"followersOnly": 0}, "twitch")
        RUN.locked = True
        mod_log.note("lock", "twitch", by=by, mod=mod, seconds=LOCK_MINUTES * 60)
        log.info("chat bot: lock: Twitch chat followers-only for %d minutes", LOCK_MINUTES)
        _send_now(f"Chat is followers-only for {LOCK_MINUTES} minutes.", (place,), True)
        chat_actions._later(LOCK_MINUTES * 60, lambda: lock_chat(False, mod, place), "followers-only chat")
        return True
    except Exception as exc:  # noqa: BLE001 (not signed in to Twitch, an old sign-in, offline)
        log.info("chat bot: lock didn't work (%s)", str(exc) if isinstance(exc, ValueError) else type(exc).__name__)
        return False


def _bang(text: str, message, data: dict, now: float, taken) -> str:
    parts = text[1:].split() if text.startswith("!") else []
    if parts and parts[0].lower() == "recap" and _find("recap", data) is None:
        return _ai_recap(message, now)  # Tools > AI's !recap (a command of yours named recap wins)
    if parts:
        answer = _mod_command(parts[0].lower(), parts[1:], message, data, now)
        if answer is None:
            answer = _points_command(parts[0].lower(), parts[1:], message, data)
        if answer is None and _find(parts[0].lower(), data) is None:  # (a command of yours with the name wins)
            answer = chat_counters.command(parts[0].lower(), parts[1:], bool(set(message.badges or ()) & MODS))
            if answer is None:
                answer = _queue_command(parts[0].lower(), parts[1:], message, data)
            if answer is None:
                answer = _draws_command(parts[0].lower(), parts[1:], message, data)
            if answer is None:  # Stream Helpers: !nextad, !fact, and the moderators' !timer, !soall, !raiders
                answer = chat_aids.one().command(parts[0].lower(), parts[1:], bool(set(message.badges or ()) & MODS),
                                                 reply_place(message), message.platform)
        if answer is None:
            answer = _level_command(parts[0].lower(), parts[1:], message, data)
        if answer is None:
            answer = _games_command(parts[0].lower(), parts[1:], message, data, now, taken)
        if answer is None and _find(parts[0].lower(), data) is None:  # the Points Shop (a command of yours wins)
            from sprigcast import viewer_requests

            answer = viewer_requests.chat_command(parts[0].lower(), parts[1:], message)
        if answer is not None:
            if answer:
                say(answer, (reply_place(message),))
            return answer
    found = _match(text, data)
    if found is None:
        taken = plugin_words() if taken is None else taken
        answer = _typo(text, message, data, taken, now)
        if answer:
            say(answer, (reply_place(message),))
        return answer
    return _answer(found, message, data, now, taken)


RAFFLE_OPEN_WORDS = ("open", "start")
RAFFLE_OPENED = "🎟️ A raffle is open! Type !{join} to enter."


def _raffle_gate(command: dict, message, args: list[str], boss: bool) -> str | None:
    """(Maple, 24/7 stream 2026-12-20) the raffle only while one is open: !join says nothing until a moderator's
    "!raffle open" (which announces it), and !raffle with nobody in and none open says how to start one. None: go
    on as usual."""
    reply = words_for(command, message.platform)
    if "{join}" in reply and not chat_extras.raffle_open():
        return ""
    if "{raffle}" not in reply or not boss:
        return None
    if args and str(args[0]).lower() in RAFFLE_OPEN_WORDS:
        chat_extras.open_raffle()
        join = next((c["name"] for c in load()["commands"] if c["enabled"] and "{join}" in words_for(
            c, message.platform)), "join")
        answer = RAFFLE_OPENED.replace("{join}", join)
    elif not chat_extras.raffle_open() and not chat_extras.STREAM.entries:
        answer = f"No raffle is open. Start one with !{command['name']} open."
    else:
        return None
    say(answer, (reply_place(message),))
    return answer


SITUATIONAL = {"accept", "decline", "join", "royale", "skip"}  # only while a game runs, or moderators': not listed


def situational(command: dict, platform: str = "twitch") -> bool:
    """A command that only answers while something is running (the raffle's !join): left out of the lists viewers
    see; the game says it when it starts."""
    return "{join}" in words_for(command, platform)


def _answer(found, message, data: dict, now: float, taken) -> str:
    """One command's answer to a line (its "!" word or a Says phrase), with every check a command has."""
    badges = set(getattr(message, "badges", ()) or ())
    boss = bool(badges & MODS)
    command, word, args = found
    if not command["enabled"] or message.platform not in command["places"]:
        return ""
    if word in (plugin_words() if taken is None else taken):
        return ""  # the plugin answers its own command
    if not _rank_ok(command["who"], badges):
        return ""
    if not user_allowed(command, message):
        return ""  # Only These Viewers: someone else's command does nothing, not even an answer
    if not chat_extras.in_blooms(command.get("blooms") or []):
        return ""  # Works In: not in the bloom on air
    raffle = _raffle_gate(command, message, args, boss)
    if raffle is not None:
        return raffle
    viewer = (command["name"], f"{message.platform}:{getattr(message, 'user_id', '') or message.user.lower()}")
    if not boss:
        if now - RUN.used.get(command["name"], -1e9) < command["cooldown_s"]:
            return ""
        if now - RUN.viewer.get(viewer, -1e9) < command["viewer_cooldown_s"]:
            return ""
    cost = command.get("cost", 0) if data["points"]["enabled"] and not boss else 0
    kind = next((k for k in data["points"]["extra"] if k["key"] == command.get("cost_kind")), None)
    paid = (spend_extra(viewer_key(message), kind["key"], cost) if kind
            else spend(viewer_key(message), cost, why=f"!{command['name']}")) if cost else True
    if not paid:
        unit = kind["name"] if kind else data["points"]["name"]
        have = extra_of(viewer_key(message), kind["key"]) if kind else points_of(viewer_key(message))
        answer = f"{message.user}, !{command['name']} costs {cost:,} {unit} (you have {have:,})."
        say(answer, (reply_place(message),))
        return answer
    RUN.used[command["name"]] = RUN.viewer[viewer] = now
    chat_extras.used(command["name"], message.platform)
    with _LOCK:
        for kept in _DATA["commands"]:
            if kept["name"] == command["name"]:
                kept["count"] = command["count"] = kept["count"] + 1
        _changed()
    log.info("chat bot: !%s answered", command["name"])
    as_bot = command["send_as"] == "bot"
    reply = words_for(command, message.platform)  # each place its own words (user 2026-12-13)
    so = _shout_target(command, args) if chat_ai.voice_wants("shoutouts", message.platform) else ""
    if so or any(word in reply.lower() for word in SLOW_WORDS) or chat_sap.uses(reply):
        from sprigcast.core import workers

        def later(reply=reply, count=command["count"], name=command["name"]):
            said = fill_words(reply, message.platform, message, args, count, slow=True, command=name)
            said = str(said or "").strip()[:REPLY_MAX]
            if said and so:
                game = "" if "{targetgame}" in reply.lower() else _asked("targetgame", message.platform, message, args)
                said = _in_own_words(said, message.platform, (so,), f"{so} last streamed {game}." if game else "",
                                     viewer=f"{message.platform}:{so.lower()}",
                                     to="everyone in chat, telling them to go and watch that streamer")
            if said:
                _send_now(said, (reply_place(message),), as_bot, f"command:{name}")

        if not _act(command, message, args, as_bot, then=later, paid=cost):
            workers.run(later, name="chat-bot")
        return fill(reply, message, args, command["count"], command["name"])
    answer = fill(reply, message, args, command["count"], command["name"])
    what = f"command:{command['name']}"
    if not _act(command, message, args, as_bot, paid=cost,
                then=lambda: _send_now(str(answer or "").strip()[:REPLY_MAX], (reply_place(message),), as_bot, what)):
        say(answer, (reply_place(message),), as_bot=as_bot, what=what)
    return answer


def _shout_target(command: dict, args: list[str]) -> str:
    """Who a shoutout command is about ("" when this isn't one, or nobody was named)."""
    does = command["name"] == "so" or any(item["kind"] == "shoutout" for item in command.get("also") or [])
    return args[0].lstrip("@") if does and args else ""


def _typo(text: str, message, data: dict, taken: dict, now: float) -> str:
    """Typo help: "!discrod" -> "Did you mean !discord?" (once a minute per viewer, never for a plugin's own words
    or the points words)."""
    if not data.get("typo_help", True) or not text.startswith("!"):
        return ""
    word = text[1:].split()[0].lower() if text[1:].split() else ""
    points = data["points"]
    if not word or word in taken or (points["enabled"] and word in (points["points_word"], points["top_word"],
                                                                     points["give_word"], points["stats_word"],
                                                                     *(k["word"] for k in points["extra"]))):
        return ""
    mine = [c for c in data["commands"] if c["enabled"] and message.platform in c["places"]
            and _rank_ok(c["who"], getattr(message, "badges", ()) or ())]
    if any(word in (c["name"], *c["aliases"]) for c in mine):
        return ""  # someone else's own command (Only These Viewers): no typo help either
    known = [w for c in mine if user_allowed(c, message) for w in (c["name"], *c["aliases"])]
    guess = chat_extras.did_you_mean(word, known)
    if not guess or not chat_extras.may_tell(viewer_key(message), now):
        return ""
    return f"Did you mean !{guess}?"


def _also_now(command: dict, message, now: float, dry: bool = False) -> list[dict]:
    """The command's Also Does that may run now: each its own level and cooldown (Mods skip cooldowns)."""
    badges = set(getattr(message, "badges", ()) or ())
    out = []
    for n, item in enumerate(command.get("also") or []):
        if not _rank_ok(item["who"], badges):
            continue
        key = (command["name"], n)
        if not badges & MODS and now - RUN.also_used.get(key, -1e9) < item["cooldown_s"]:
            continue
        if not dry:
            RUN.also_used[key] = now
        out.append(item)
    return out


def does_words(items: list[dict]) -> list[str]:
    return [ALSO_WORDS[i["kind"]].replace("{target}", i["target"] or "it")
            + (f", back after {_seconds_words(i['back_s'])}" if i.get("back_s") else "") for i in items]


def _seconds_words(seconds: int) -> str:
    return f"{seconds} s" if seconds < 60 or seconds % 60 else f"{seconds // 60} min"


def _act(command: dict, message, args: list[str], as_bot: bool, then=None, now: float | None = None,
         paid: int = 0) -> bool:
    """The command's Also Does (ALSO_KINDS), in order, on a helper thread. The reply (then) is said only once they
    worked, so "!ban x" never says "x is banned everywhere" when the ban was refused; a refusal is said instead (and
    the rest aren't done), and a line a runner gives back is said after the reply. False when there's nothing to do
    (the caller says the reply). paid: the points this use cost, given back when the first thing it does is refused
    (nothing happened for them); once one worked, the points stay spent."""
    items = _also_now(command, message, time.monotonic() if now is None else now)
    if not items:
        return False
    try:  # the backend's runners register themselves (imported here, not at the top: no import loop)
        import sprigcast.chat_actions  # noqa: F401
    except ImportError:
        pass
    runners = [(i, ACTION_RUNNERS.get(i["kind"])) for i in items]
    runners = [(i, r) for i, r in runners if r is not None]
    if not runners:
        return False
    from sprigcast.core import workers

    def run() -> None:
        extras = []
        for item, runner in runners:
            try:
                extra = (runner(message, list(args), target=item["target"], **(
                    {"back_s": item["back_s"]} if item.get("back_s") else {})) if item["kind"] in TARGET_KINDS
                         else runner(message, list(args)))
            except Exception as exc:  # noqa: BLE001 (worded for chat by the runner, or logged)
                log.info("chat bot: !%s's %s didn't work (%s)", command["name"], item["kind"], exc)
                said = str(exc) if isinstance(exc, ValueError) or type(exc).__name__ == "ActionError" else ""
                if said:
                    _send_now(said[:REPLY_MAX], (reply_place(message),), as_bot)
                if paid and item is runners[0][0]:
                    kind = next((k for k in load()["points"]["extra"] if k["key"] == command.get("cost_kind")), None)
                    if kind:
                        add_extra(viewer_key(message), kind["key"], paid, message.user)
                    else:
                        refund(viewer_key(message), paid, message.user)
                    log.info("chat bot: !%s's points given back", command["name"])
                return
            if extra:
                extras.append(str(extra))
        if then is not None:
            then()
        for extra in extras:
            _send_now(extra[:REPLY_MAX], (reply_place(message),), as_bot)

    workers.run(run, name="chat-bot")
    return True


def _said_lately(item: dict, data: dict, now: float) -> bool:
    """A command that says the same as this timed message was used in the last skip_if_used_s seconds."""
    wait = data["timed"].get("skip_if_used_s", 0)
    if not wait:
        return False
    text = " ".join(str(item["text"]).lower().split())
    return any(now - RUN.used.get(c["name"], -1e9) < wait for c in data["commands"]
               if " ".join(str(c["reply"]).lower().split()) == text)


def _next_timed(data: dict, now: float | None = None) -> dict | None:
    """The next timed message of this round (shuffled or in order). Smart timers: skipped when a command just
    said the same; never the same one twice in a row (a new round doesn't start with the last one)."""
    now = time.monotonic() if now is None else now
    items = [i for i in data["timed"]["items"] if i["enabled"] and not i.get("at")]
    if not items:
        return None
    ids = [i["id"] for i in items]
    RUN.bag[:] = [i for i in RUN.bag if i in ids]
    for _ in range(2 * len(ids) + 1):
        if not RUN.bag:
            RUN.bag[:] = ids
            if data["timed"]["shuffle"]:
                random.shuffle(RUN.bag)
            if data["timed"].get("no_repeat", True) and len(RUN.bag) > 1 and RUN.bag[0] == RUN.last_timed:
                RUN.bag.append(RUN.bag.pop(0))
        wanted = RUN.bag.pop(0)
        pick = next(i for i in items if i["id"] == wanted)
        if not _said_lately(pick, data, now):
            RUN.last_timed = pick["id"]
            return pick
    return None


def timed(now: float | None = None) -> str:
    """A timed message when one is due (live, its minutes passed, enough chat since the last): its words, sent."""
    now = time.monotonic() if now is None else now
    data = load()
    every = data["timed"]["every_min"] * 60.0
    if _live_since() is None or not data["enabled"] or not data["timed"]["enabled"]:
        RUN.next_at = None
        return ""
    if RUN.next_at is None:  # just went live (or turned on): the first one after a full wait
        RUN.next_at, RUN.lines = now + every, 0
        return ""
    minute = time.strftime("%H:%M")
    if minute != RUN.clock_minute:  # once a minute: the ones on a schedule (by the clock, whatever chat is doing)
        RUN.clock_minute = minute
        said = ""
        for item in data["timed"]["items"]:
            if item["enabled"] and minute in item.get("at", ()):
                said = _say_timed(item, data)
        if said:
            return said
    if now < RUN.next_at or RUN.lines < data["timed"]["min_lines"]:
        return ""
    if data["timed"].get("pause_on_breaks", True) and chat_extras.on_break():
        return ""  # waits: the next one goes out once you're back
    item = _next_timed(data, now)
    RUN.next_at, RUN.lines = now + every, 0
    if item is None:
        return ""
    return _say_timed(item, data)


def _say_timed(item: dict, data: dict) -> str:
    """One timed message, said on each of its places you're live on. Its words (the last place's)."""
    log.info("chat bot: timed message going out")  # each place logs "line sent" once it's taken
    chat_extras.timer_sent(item["id"])
    said = ""
    as_bot = item.get("send_as", "bot") == "bot"
    # Only places you're live on now (Dew 2026-12-16, build 16: Kick refused a timed message while the stream went to
    # Twitch and YouTube only)
    live = chat_extras.live_places()
    places = [p for p in item["places"] if live is None or p in live or (p == "tiktok" and _tiktok_live())]
    for platform in sorted(set(item["places"]) - set(places)):
        log.info("chat bot: timed message not sent on %s (not live there)", platform)
    for platform in places:  # each place its own fill-ins ({commands}, {channel}) and its own limit
        words = words_for(item, platform, "text")
        said = fill_words(words, platform, data=data)
        if chat_sap.uses(words):  # a Sap reads the web: filled and sent from a helper thread
            from sprigcast.core import workers

            def later(words=words, platform=platform):
                text = fill_words(words, platform, data=data, slow=True).strip()[:REPLY_MAX]
                if text:
                    _send_now(text, (platform,), as_bot, f"timer:{item['id']}")

            workers.run(later, name="chat-bot")
            continue
        say(said, (platform,), as_bot=as_bot, what=f"timer:{item['id']}")
    return said


def _tiktok_live() -> bool:
    """TikFinity is reading a TikTok LIVE now (you may go live there from TikTok LIVE Studio, not SprigCast)."""
    from sprigcast.chat import tikfinity

    return tikfinity.tiktok_live()


def _info(platform: str, key: str) -> str:
    """{game}, {title}, {viewers} on a place, as last read (never waits on the web). YouTube has no game of its own:
    the one you set on Twitch, else on Kick."""
    value = (RUN.info.get(platform) or {}).get(key, "")
    if not value and key == "game" and platform == "youtube":
        value = (RUN.info.get("twitch") or {}).get("game") or (RUN.info.get("kick") or {}).get("game") or ""
    return value


def _youtube_now(video: str) -> dict[str, str]:
    """The live YouTube video chat reads: its title and how many watch (1 unit of YouTube's daily quota)."""
    from sprigcast.output import stream_details as sd

    def call(token: str) -> dict[str, str]:
        items = sd._yt(token, "GET", f"videos?part=snippet,liveStreamingDetails&id={video}").get("items") or []
        item = items[0] if items else {}
        watching = (item.get("liveStreamingDetails") or {}).get("concurrentViewers")
        return {"title": str((item.get("snippet") or {}).get("title") or ""),
                "viewers": f"{int(watching):,}" if str(watching or "").isdigit() else ""}

    return sd._with_token("youtube", call)


def _info_lookup(platforms: tuple[str, ...], video: str) -> None:
    """On a helper thread: each place's game, title and viewers, read the way the rest of SprigCast reads them
    (the category every plugin shares; Control API's viewer counts)."""
    from sprigcast import channel_info
    from sprigcast.output import viewer_counts

    for platform in platforms:
        got: dict[str, str] = {}
        try:
            if platform in ("twitch", "kick"):
                found = channel_info.category(platform)  # shared with Cover Art and Playing Now
                got = {"game": found.name, "title": found.title}
                watching = (viewer_counts._twitch if platform == "twitch" else viewer_counts._kick)()
                got["viewers"] = f"{watching:,}" if watching is not None else ""
            elif platform == "youtube" and video:
                got = _youtube_now(video)
        except Exception as exc:  # noqa: BLE001 (signed out, offline: the last answer stays)
            log.info("chat bot: no %s details for fill-ins (%s)", platform, exc)
            continue
        RUN.info[platform] = {**(RUN.info.get(platform) or {}), **{k: v for k, v in got.items() if v}}


def _uses(data: dict, words) -> bool:
    texts = [words_for(c, p) for c in data["commands"] if c["enabled"] for p in SAY_PLACES]
    texts += [words_for(t, p, "text") for t in data["timed"]["items"] for p in SAY_PLACES]
    return any(word in text.lower() for text in texts for word in words)


def _wants_info(now: float) -> None:
    if _live_since() is None or now - RUN.info_at < INFO_EVERY_S:
        return
    RUN.info_at = now
    data = load()
    ai = chat_ai.on() and chat_ai.load()["knows"]  # its answers know the game and title too
    if not ai and (not data["enabled"] or not _uses(data, INFO_WORDS)):
        return
    platforms = tuple(p for p in PLACES if _channel(p))
    if not platforms:
        return
    from sprigcast.core import workers

    video = _channel("youtube") if "youtube" in platforms else ""
    workers.run(_info_lookup, platforms, video, name="chat-bot")


def _target_game(platform: str, name: str) -> str:
    """What `name` last streamed on Twitch or Kick ("" when unknown or on YouTube)."""
    from urllib.parse import quote

    name = name.lstrip("@").strip()
    if not name or platform not in ("twitch", "kick"):
        return ""
    if platform == "twitch":
        from sprigcast.output import twitch_auth

        users = twitch_auth.helix_get(lambda _uid: f"/users?login={quote(name.lower())}").get("data") or []
        if not users:
            return ""
        uid = str(users[0].get("id") or "")
        rows = twitch_auth.helix_get(lambda _uid: f"/channels?broadcaster_id={uid}").get("data") or []
        return str((rows[0] if rows else {}).get("game_name") or "")
    from sprigcast.output import stream_details as sd

    def call(token: str) -> str:
        rows = sd._call("GET", f"{sd.KICK_API}/channels?slug={quote(name.lower())}", token, who="Kick").get("data")
        row = rows[0] if isinstance(rows, list) and rows and isinstance(rows[0], dict) else {}
        category = row.get("category") if isinstance(row.get("category"), dict) else {}
        return str(category.get("name") or "")

    return sd._with_token("kick", call)


def _since(stamp: str) -> str:
    """'2024-03-05T18:00:00Z' -> '1 year, 2 months' (or days for under a month)."""
    import datetime as dt

    start = dt.datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    days = max(0, (dt.datetime.now(dt.timezone.utc) - start).days)
    years, months = days // 365, days % 365 // 30
    if not years and not months:
        return f"{days} day{'s' if days != 1 else ''}"
    parts = [f"{years} year{'s' if years != 1 else ''}"] if years else []
    if months:
        parts.append(f"{months} month{'s' if months != 1 else ''}")
    return ", ".join(parts)


def _follow_age(platform: str, message) -> str:
    """How long the viewer has followed you (Twitch only: Kick and YouTube don't say). 'not following yet' when
    Twitch says they aren't."""
    viewer = str(getattr(message, "user_id", "") or "")
    if platform != "twitch" or not viewer.isdigit():
        return ""
    from sprigcast.output import twitch_auth

    rows = twitch_auth.helix_get(lambda uid: f"/channels/followers?broadcaster_id={uid}&user_id={viewer}",
                                 scope="moderator:read:followers").get("data") or []
    stamp = str((rows[0] if rows else {}).get("followed_at") or "")
    return _since(stamp) if stamp else "not following yet"


def _asked(key: str, platform: str, message, args) -> str:
    """{targetgame} and {followage}: they ask the web, so only from a helper thread. "" when it can't tell."""
    try:
        if key == "targetgame":
            return _target_game(platform, str(args[0]) if args else "")
        return _follow_age(platform, message)
    except Exception as exc:  # noqa: BLE001 (signed out, a name that isn't there, offline)
        log.info("chat bot: {%s} couldn't be read (%s)", key, exc)
        return ""


def _chatted(message, now: float) -> None:
    """A chat line: its viewer counts as watching (for points), and earns per_message while live."""
    data = load()
    points, levels = data["points"], data["levels"]
    if not _viewers_live():
        return
    key = viewer_key(message)
    if points["enabled"] and message.platform in points["places"]:
        RUN.active[key] = (message.user, now)
        RUN.boost[key] = boost = earn_more(getattr(message, "badges", ()), points)
        if points["per_message"]:
            add_points(key, points["per_message"] * boost, message.user)
        for kind in points["extra"]:
            if kind["per_message"]:
                add_extra(key, kind["key"], kind["per_message"] * boost, message.user)
        _stat(key, message.user, lines=1)
    elif levels["enabled"] and message.platform in levels["places"]:
        _stat(key, message.user, lines=1)
    if levels["enabled"] and message.platform in levels["places"]:
        RUN.watching[key] = (message.user, now)
        if levels["per_message"] and now - RUN.xp_at.get(key, -1e9) >= levels["message_gap_s"]:
            RUN.xp_at[key] = now
            add_xp(key, levels["per_message"], message.user, "chat", data)


def tick(now: float | None = None) -> None:
    """Once a second on the UI thread: new chat lines (only when the feed moved), then timed messages."""
    from sprigcast import sprouts
    from sprigcast.chat.feed import FEED

    now = time.monotonic() if now is None else now
    if FEED.version != RUN.seen:
        RUN.seen, lines = FEED.snapshot()
        if RUN.newest is None:  # what chat said before the bot started isn't asked now
            RUN.newest = max((line.at for line in lines), default=0.0)
        else:
            newest, taken = RUN.newest, None
            data_now = load()  # a plain line may be a Says phrase, or talk to the AI replies
            ai_on = chat_ai.on()
            said = sprouts.wants("word")
            says = any(c.get("says") for c in data_now["commands"]) or ai_on
            for line in lines:
                if line.at <= RUN.newest or line.message.notice:
                    continue
                newest = max(newest, line.at)
                RUN.lines += 1
                if ai_on:
                    chat_ai.hear(line.message)  # Chat Summary and Chat Memory (in memory only; line.at is another clock)
                # The Ignore List: no points; commands only from your own account.
                ignored = getattr(line.message, "ignored", "")
                if not ignored:
                    _chatted(line.message, now)
                    _first_time(line.message)
                    _walk_on(line.message)
                    _welcome_back(line.message)
                if ("!" in line.message.text or says) and ignored in ("", "own"):
                    taken = plugin_words() if taken is None else taken
                    try:
                        if heard(line.message, now, taken):
                            chat_ai.handled(line.message)
                    except Exception:
                        log.info("chat bot: a command failed", exc_info=True)
                if ("!" in line.message.text or said) and ignored in ("", "own"):
                    try:
                        sprouts.heard_line(line.message)
                    except Exception:
                        log.info("sprouts: a command failed", exc_info=True)
                greet, RUN.greet = RUN.greet, ""
                if greet:  # the AI didn't answer that line after all
                    say(greet, (reply_place(line.message),))
            RUN.newest = newest
    if chat_ai.on():  # by the clock too: a chat gone quiet still gets its summary
        if chat_ai.auto_wanted(now):
            _ai_auto()
        elif chat_ai.learn_wanted(now):
            _ai_learn()
        elif now - RUN.spoke >= JOIN_QUIET_S and chat_ai.join_wanted(now) and _viewers_live():
            _ai_join(now)
    from sprigcast.events import EVENTS

    if EVENTS.gate is not None:
        from sprigcast.chat import follow_flood

        follow_flood.one().tick()  # a quiet flood ends (Shield Mode off again)
    from sprigcast.chat import bot_defense

    from sprigcast.chat import automod

    automod.one().scam_tick()  # today's scam list, only while that rule is on
    bot_defense.one().tick(_twitch_live())  # a hate raid gone quiet ends; Offline Lock follows the Twitch stream
    if _new_stream_check():
        chat_extras.went_live()
        _went_live()
    _wants_info(now)
    timed(now)
    _earn(now)
    _games_tick(now)
    chat_aids.one().tick(now)  # moderators' timers, raid shoutouts, ad notices
    chat_unfollows.tick(now)
    youtube_names.tick(now)  # once a day: YouTube viewers' names read again (YouTube's 30-day rule)


WALK_ONS_MAX = 200


def _walk_ons(raw: Any) -> dict[str, Any]:
    """Walk-on sounds (user 2026-12-20): {"enabled", "items": [{"user", "platform" ("" = any), "sound"}]}: a sound
    (a media leaf, by name) plays on that viewer's first chat line of each stream."""
    raw = raw if isinstance(raw, dict) else {}
    items, seen = [], set()
    for item in raw.get("items") or []:
        if not isinstance(item, dict):
            continue
        user = str(item.get("user") or "").strip().lstrip("@").lower()[:60]
        platform = item.get("platform") if item.get("platform") in PLACES else ""
        sound = str(item.get("sound") or "").strip()[:120]
        if user and sound and (platform, user) not in seen:
            seen.add((platform, user))
            items.append({"user": user, "platform": platform, "sound": sound})
    return {"enabled": bool(raw.get("enabled", False)), "items": items[:WALK_ONS_MAX]}


def walk_on_for(message, data: dict) -> str:
    """The walk-on sound for this viewer ("" for none): one for their place first, then one for any place."""
    setting = data.get("walk_ons") or {}
    if not setting.get("enabled"):
        return ""
    name = str(getattr(message, "user", "") or "").lower()
    uid = str(getattr(message, "user_id", "") or "").lower()
    found = ""
    for item in setting["items"]:
        if item["user"] in (name, uid) and item["platform"] in ("", message.platform):
            if item["platform"]:
                return item["sound"]
            found = found or item["sound"]
    return found


def _walk_on(message) -> None:
    """A viewer's first line this stream: their walk-on sound, once, while viewers can see you're live."""
    data = load()
    if not data["enabled"] or not _viewers_live() or getattr(message, "notice", False):
        return
    key = viewer_key(message)
    if key in RUN.walked:
        return
    sound = walk_on_for(message, data)
    if not sound:
        return
    RUN.walked.add(key)
    from sprigcast.core import workers

    def job() -> None:
        from sprigcast import chat_actions

        try:
            chat_actions.sound(message, [], target=sound)
            log.info("chat bot: walk-on sound on %s", message.platform)  # no names
        except Exception as exc:  # noqa: BLE001 (no such sound leaf, the window busy)
            log.info("chat bot: walk-on sound didn't play (%s)", exc)

    workers.run(job, name="chat-bot")


def _first_time(message) -> None:
    """(user 2026-12-19, 24/7 stream) a viewer's first line ever in your chat (on the account signed in there): the
    first-time hello. Only while live, never for the bot's or your own lines. Twitch marks a first line itself; on
    the others it's a viewer SprigCast has never seen chat or earn points there."""
    data = load()
    setting = data.get("first") or {}
    from sprigcast import sprouts

    hello, sprout = _sends("first", message.platform, data), sprouts.wants("first")
    if not (hello or sprout) or not _viewers_live() or getattr(message, "notice", False):
        return
    if str(getattr(message, "user", "")).lower() in bot_names() | {(_channel(message.platform) or "").lower()}:
        return
    key = viewer_key(message)
    owner = owners().get(message.platform) or f"{message.platform}:"
    known = key in (_ledger().get("viewers") or {}) or chat_extras.streak_of(key) > 0
    if message.platform == "twitch":
        known = "first" not in set(getattr(message, "badges", ()) or ())
    if not chat_extras.first_time(owner, key, known):
        return
    if sprout:
        sprouts.first_chat(message)
    if not hello:
        return
    log.info("chat bot: first-time hello on %s", message.platform)  # no names
    _hello("first", fill_words(setting["text"], message.platform, message, data=data), message, data)


def _hello(kind: str, words: str, message, data: dict) -> None:
    """A first-time hello or a welcome back. When their line also asks the AI something, it goes into that answer."""
    chat_ai.handled(message)
    key = viewer_key(message)
    after = _starter_invite(key, message.text)
    if chat_ai.on() and message.platform in chat_ai.load()["places"] and \
            chat_ai.addressed(message.text, set(ai_answers_to())):
        RUN.greet = words  # "hi sprout": one message, whoever says the hello
        if after:  # on its own: the AI would reword the command to type
            say(after, (reply_place(message),))
        return
    facts = viewer_facts(key, message.user, data) if chat_ai.load()["knows"] else ""
    text = message.text if not message.text.lstrip().startswith("!") else ""
    _say_own(kind, words, reply_place(message), (_named(message, data),), facts, text,
             f"{message.platform}:{message.user.lower()}", after)


def _starter_invite(key: str, text: str) -> str:
    """(user 2026-12-25) How to pick a starter critter, after the welcome of a viewer who has none ("" otherwise)."""
    try:
        from sprigcast import partners

        return partners.invite(key, text)
    except Exception:  # noqa: BLE001 (the welcome goes out whatever happens here)
        log.info("chat bot: starter invite not made", exc_info=True)
        return ""


def _thanks_words(event) -> str:
    """The thank-you for a stream event, filled ("" for none: off, a kind without words, a test, anonymous...)."""
    data = load()
    setting = data.get("thanks") or {}
    words = setting.get(event.kind, "") if event.kind in THANKS_KINDS and _sends(event.kind, event.platform, data) else ""
    if not words or getattr(event, "test", False) or event.platform not in SAY_PLACES:
        return ""
    user = _event_named(event, data) or "someone"
    what = event.money or event.reward or (f"{event.amount:,} bits" if event.amount else "")
    for key, value in (("{user}", user), ("{amount}", f"{event.amount:,}" if event.amount else ""),
                       ("{what}", what), ("{tier}", "Prime" if event.tier == "prime" else event.tier)):
        words = words.replace(key, value)
    return " ".join(fill_words(words, event.platform, data=data).split())[:REPLY_MAX]


def _event_named(event, data: dict) -> str:
    """Who an event is from, with the title they earned in chat."""
    levels = data["levels"]
    if not event.user or event.platform not in levels["places"]:
        return event.user
    return chat_levels.named(event.user, level_of(_event_key(event), data), levels)


def _event_key(event) -> str:
    return f"{event.platform}:{event.user_id or event.user.lower()}"


def _thanked(event) -> None:
    """EVENTS listener (UI thread): follows, subs, gifts, raids and cheers get their thank-you, while live."""
    if event.kind not in THANKS_KINDS or not _viewers_live():
        return
    now = time.monotonic()
    if now - RUN.thanked.get((event.kind, event.platform), -1e9) < THANKS_GAP_S:
        return
    words = _thanks_words(event)
    if not words:
        return
    RUN.thanked[(event.kind, event.platform)] = now
    log.info("chat bot: thanked a %s on %s", event.kind, event.platform)  # no names
    data = load()
    about = viewer_facts(_event_key(event), event.user, data) if event.user and chat_ai.load()["knows"] else ""
    if event.kind == "raid" and event.amount:
        about = f"The raid brought {event.amount:,} viewers. {about}".strip()
    _say_own(event.kind, words, event.platform, (_event_named(event, data),), about, event.text,
             f"{event.platform}:{event.user.lower()}")


def thanks_wanted() -> None:
    """Thank-yous need the stream events link running (EVENTS.want), only while they're on."""
    from sprigcast.events import EVENTS

    data = load()
    EVENTS.want("chat bot thanks", any(_sends(kind, place, data) for kind in THANKS_KINDS
                                             for place in SAY_PLACES))
    EVENTS.want("chat bot helpers", chat_aids.one().wants_events())
    from sprigcast.chat import bot_defense

    EVENTS.want("hate raids", bool(bot_defense.one().settings["hate_raid"]))  # a raid landing excuses its guests


def helpers() -> dict[str, Any]:
    """Stream Helpers' settings (chat_aids.py), for the page."""
    return chat_aids.one().get()


def set_helpers(**values) -> dict[str, Any]:
    """Change Stream Helpers' switches, lines and numbers; the stream events link follows what's on now."""
    kept = chat_aids.one().apply(**values)
    thanks_wanted()
    return kept


def _welcome_back(message) -> None:
    """Regulars: on a viewer's first line of a stream, after 3 or more streams in a row (the streak's min), the
    welcome back line. Only while live, never for the bot's or your own lines."""
    if not _viewers_live() or getattr(message, "notice", False):
        return
    if str(getattr(message, "user", "")).lower() in bot_names() | {(_channel(message.platform) or "").lower()}:
        return
    data = load()
    streak = chat_extras.first_line(viewer_key(message))
    setting = data["streak"]
    if not _sends("back", message.platform, data) or streak < setting["min"]:
        return
    _hello("back", fill_words(setting["text"], message.platform, message, data=data), message, data)


DISCORD_KEY = "chatbot-discord-webhook"  # the webhook's address, in the credential store (it is a password)
DISCORD_HOSTS = ("discord.com", "discordapp.com", "ptb.discord.com", "canary.discord.com")
DISCORD_GAP_S = 1800.0  # a stream that dropped and came back doesn't ping your server twice
LIVE_LINKS = {"twitch": "https://twitch.tv/{channel}", "kick": "https://kick.com/{channel}",
              "youtube": "https://youtube.com/watch?v={channel}"}
_DISCORD_LAST = [-1e9]


def set_discord_webhook(url: str) -> None:
    """Keep (or with "" remove) your Discord channel's webhook address in the credential store. Raises ValueError
    worded for the window when it isn't a Discord webhook; the store's own error if it can't be used."""
    from sprigcast.output import keys

    url = str(url or "").strip()
    if url:
        parts = urllib.parse.urlsplit(url)
        if parts.scheme != "https" or parts.hostname not in DISCORD_HOSTS or not parts.path.startswith(
                "/api/webhooks/"):
            raise ValueError("That isn't a Discord webhook address. In Discord: Edit Channel, Integrations, "
                             "Webhooks, Copy Webhook URL.")
    keys.set_key(DISCORD_KEY, url)
    log.info("chat bot: Discord webhook %s", "kept" if url else "removed")


def _discord_webhook() -> str:
    from sprigcast.output import keys

    try:
        return keys.get_key(DISCORD_KEY) or ""
    except Exception:  # the store can't be read here
        log.debug("chat bot: key store read failed", exc_info=True)
        return ""


def has_discord_webhook() -> bool:
    """A webhook address is kept (never shows the address itself)."""
    return bool(_discord_webhook())


def discord_post(words: str) -> None:
    """Post `words` in your Discord channel through its webhook (a helper thread: it asks Discord). Raises
    ValueError worded for the window."""
    import urllib.error
    import urllib.request

    url = _discord_webhook()
    if not url:
        raise ValueError("Add your Discord webhook address first.")
    body = json.dumps({"content": str(words)[:2000]}).encode()
    request = urllib.request.Request(url, data=body, method="POST",  # (https and Discord's host only)
                                     headers={"Content-Type": "application/json", "User-Agent": "SprigCast"})
    try:
        with urllib.request.urlopen(request, timeout=10):
            pass
    except urllib.error.HTTPError as exc:
        raise ValueError("Discord doesn't know that webhook any more. Copy it again from your channel."
                         if exc.code in (401, 403, 404) else f"Discord said no ({exc.code}).") from None
    except OSError as exc:
        raise ValueError("Discord couldn't be reached.") from exc


def live_words(template: str, places: tuple[str, ...], data: dict | None = None) -> str:
    """A go-live line's fill-ins, as the first of `places` knows them, with {link}: where to watch, each place."""
    links = " ".join(LIVE_LINKS[p].replace("{channel}", _channel(p) or "") for p in places if p in LIVE_LINKS)
    first = places[0] if places else "twitch"
    return " ".join(fill_words(template.replace("{link}", links), first, data=data).split())


def _say_live(data: dict) -> None:
    """You went live: the Go Live line in each place's chat (Messages), and the post in your Discord. The title is
    read first, on a helper thread, so both say what you're streaming now."""
    post = data["discord"]["enabled"] and time.monotonic() - _DISCORD_LAST[0] >= DISCORD_GAP_S
    line = data["enabled"] and data["live"]["enabled"]
    if not (post or line):
        return
    live = chat_extras.live_places()
    places = tuple(p for p in PLACES if _channel(p) and (live is None or p in live))
    if not places:
        return
    if post:
        _DISCORD_LAST[0] = time.monotonic()
    from sprigcast.core import workers

    def job() -> None:
        _info_lookup(places, _channel("youtube") if "youtube" in places else "")
        if line:
            for place in places:
                _send_now(live_words(data["live"]["text"], (place,), data)[:CHAT_LIMITS.get(place, REPLY_MAX)],
                          (place,), True, "", "go live")
        if post:
            try:
                discord_post(live_words(data["discord"]["text"], places, data))
                log.info("chat bot: go-live post sent to Discord")
            except ValueError as exc:
                log.info("chat bot: no go-live post in Discord (%s)", exc)

    workers.run(job, name="chat-bot-live")


def _went_live() -> None:
    """A new stream: the Saps a .gained / .start / .high / .low uses are read once now (on a helper thread)."""
    chat_games.TABLE.reset()  # last stream's cooldowns, duels and pots
    chat_aids.one().went_live()  # last stream's raiders go; the go-live check looks at Twitch chat
    data = load()
    _say_live(data)
    if chat_ai.on():
        from sprigcast.core import workers

        workers.run(_ai_ready, name="chat-ai")
    if not data["enabled"] or not data.get("saps"):
        return
    texts = [words_for(c, p) for c in data["commands"] if c["enabled"] for p in SAY_PLACES]
    texts += [words_for(t, p, "text") for t in data["timed"]["items"] if t["enabled"] for p in SAY_PLACES]
    texts = [t for t in texts if chat_sap.uses(t)]
    if texts:
        from sprigcast.core import workers

        workers.run(chat_sap.went_live, texts, name="chat-bot")


def _ai_ready() -> None:
    """The free model is loaded as you go live, so the first hello or question doesn't wait for it."""
    setting = chat_ai.load()
    try:
        if not chat_ai.member(setting):
            chat_ai.warm(setting)
    except chat_ai.AIError as exc:
        log.info("chat bot: the AI isn't ready yet (%s)", exc)


def wanted(_collection=None) -> bool:
    """Your chats are read for the bot while it's on with a command or a timed message."""
    data = load()
    if chat_ai.on():
        return True  # Tools > AI reads chat to answer, sum up and learn
    from sprigcast import sprouts

    if any(sprouts.wants(k) for k in ("command", "word", "first")):
        return True
    return data["enabled"] and (data["points"]["enabled"] or data["levels"]["enabled"] or data["walk_ons"]["enabled"]
                                or any(c["enabled"] for c in data["commands"])
                                or (data["timed"]["enabled"] and any(i["enabled"] for i in data["timed"]["items"])))


_TIMER: list = [None]
_ON_WANTED: list[Callable[[], None]] = []


def _chat_wanted_changed() -> None:
    for fn in list(_ON_WANTED):
        try:
            fn()
        except Exception:
            log.debug("chat bot: chat want refresh failed", exc_info=True)


def start(hub=None, on_wanted: Callable[[], None] | None = None) -> None:
    """The main window, once: the bot's once-a-second look and its say in whether chat is read. hub: the Chat
    panel's ChatHub (which channel each place reads). on_wanted: called after a save, to read chat again or not."""
    from sprigcast import plugin_hooks

    _HUB[0] = hub
    if on_wanted is not None and on_wanted not in _ON_WANTED:
        _ON_WANTED.append(on_wanted)
    plugin_hooks.register_event_watcher(_no_event, wants=wanted)
    from sprigcast.events import EVENTS

    from sprigcast.chat import follow_flood

    EVENTS.gate = follow_flood.one().allow  # follow floods reach no alert, goal or thank-you
    EVENTS.listen(_thanked)  # thank-yous for follows, subs, raids... (off until you turn them on)
    EVENTS.listen(chat_aids.one().event)  # Stream Helpers: raids and ad breaks (each off until turned on)
    from sprigcast import community

    community.on_ending(chat_aids.one().ending)  # the raiders' thank-you as your ending starts
    thanks_wanted()
    from sprigcast.core import workers

    workers.run(chat_ai.can_run, name="chat-ai")  # Tools > AI: can this computer run a model (graphics names)
    if _TIMER[0] is None:
        try:
            from PySide6.QtCore import QTimer

            timer = QTimer()
            timer.setInterval(TICK_MS)
            timer.timeout.connect(_safe_tick)
            timer.start()
            _TIMER[0] = timer
        except Exception:
            log.info("chat bot: couldn't start", exc_info=True)


def _no_event(_api, _message) -> None:
    """The bot reads chat lines, not events; registering only gives it a say in whether chat is read."""


def _safe_tick() -> None:
    try:
        tick()
    except Exception:
        log.info("chat bot: tick failed", exc_info=True)


def test_command(name: str, user: str = "Moplet") -> str:
    """What !name would answer right now (nothing sent, no cooldown, count not raised): for the window's Test."""
    from sprigcast.chat import ChatMessage

    data = load()
    command = _find(_word(name), data)
    if command is None:
        raise ValueError(f"There's no !{_word(name)}.")
    place = command["places"][0]
    return fill(words_for(command, place), ChatMessage(platform=place, user=user, text=f"!{name}"), [],
                command["count"] + 1)


# Test Chat, stats ------------------------------------------------------------------------------------------------

TRY_BADGES = {"everyone": (), "subscribers": ("subscriber",), "vips": ("vip",), "moderators": ("moderator",)}


def try_line(text: str, platform: str = "twitch", who: str = "everyone", user: str = "Moplet",
             taken: dict[str, str] | None = None, on_air: list | None = None,
             deaths: str | None = None) -> dict[str, Any]:
    """Test Chat: what the bot would answer if `user` typed `text` on `platform` as `who` (everyone, subscribers,
    vips, moderators). Sends nothing, does nothing, no cooldown, count not raised, raffle and quotes untouched.
    A Sap in the reply reads the web, so call it on a worker, with taken (plugin_words()) and on_air
    (chat_extras.blooms_on_air()) read on the window's thread first: a helper thread never reads the window (Dew,
    build 16: a 1.7 s window hold on the first Test Chat). -> {"reply", "does": [what Also Does would do], "why":
    why there's no reply ("")}."""
    _TRYING.taken, _TRYING.deaths, chat_extras._GIVEN.on_air = taken, deaths, on_air
    try:
        return _try_line(text, platform, who, user)
    finally:
        _TRYING.taken = _TRYING.deaths = chat_extras._GIVEN.on_air = None


def _try_line(text: str, platform: str, who: str, user: str) -> dict[str, Any]:
    from sprigcast.chat import ChatMessage

    platform = platform if platform in SAY_PLACES else "twitch"
    message = ChatMessage(platform=platform, user=user or "Moplet", text=str(text or ""),
                          badges=TRY_BADGES.get(who, ()), user_id="try")
    data = load()
    out: dict[str, Any] = {"reply": "", "does": [], "why": ""}
    if not data["enabled"]:
        out["why"] = "The Chat Bot is off."
        return out
    parts = message.text[1:].split() if message.text.startswith("!") else []
    if parts and data["points"]["enabled"]:
        word = parts[0].lower()
        if word in plugin_words():
            pass
        elif word in chat_games.words(data["games"]):
            _TRYING.on = True
            try:
                out["reply"] = _games_command(word, parts[1:], message, data, time.monotonic()) or ""
            finally:
                _TRYING.on = False
            return out
    found = _match(message.text, data)
    if found is None and "!" not in message.text:
        said = says_command(message.text, data, platform)
        found = (said, said["name"], []) if said else None
    if found is None:
        guess = _typo(message.text, message, data, plugin_words(), time.monotonic()) if \
            chat_extras.may_tell("try:" + str(time.monotonic()), time.monotonic()) else ""
        out["reply"] = guess
        out["why"] = "" if guess else "No command matches that line."
        return out
    command, word, args = found
    name = "!" + command["name"]
    if word in plugin_words():
        out["why"] = f"{name} belongs to a plugin, which answers it."
    elif not command["enabled"]:
        out["why"] = f"{name} is turned off."
    elif platform not in command["places"]:
        out["why"] = f"{name} isn't on {PLACE_NAMES[platform]}."
    elif not _rank_ok(command["who"], message.badges):
        out["why"] = f"Only {command['who'].title()} can use {name}."
    elif not user_allowed(command, message):
        out["why"] = f"Only {', '.join(command['users'])} can use {name}."
    elif not chat_extras.in_blooms(command.get("blooms") or []):
        out["why"] = f"{name} only works in: {', '.join(command['blooms'])}."
    if out["why"]:
        return out
    _TRYING.on = True
    try:
        out["reply"] = fill_words(words_for(command, platform), platform, message, args, command["count"] + 1,
                                  slow=True, command=command["name"])
    finally:
        _TRYING.on = False
    out["does"] = does_words(_also_now(command, message, time.monotonic(), dry=True))
    return out


def stats() -> dict[str, Any]:
    """Command Stats for this stream (or the last one, until you go live again): {"commands": {name: {"used",
    "top"}}, "timers": {id: n}, "never": [enabled commands nobody used], "last": the stream before's}."""
    data = load()
    out = chat_extras.stats([c["name"] for c in data["commands"] if c["enabled"]])
    out["last"] = chat_extras.last_stats()
    return out


def turn_off(names) -> dict[str, Any]:
    """Turn Off Unused: these commands off (saved). Returns the settings."""
    names = {_word(n) for n in names or ()}
    data = load()
    for command in data["commands"]:
        if command["name"] in names:
            command["enabled"] = False
    return save(data)


# The phone's Bot tab (Briar's companion app; Control API chatbot.list / chatbot.run / chatbot.timers) -------------

LEVELS = {"everyone": "everyone", "subscribers": "subs", "vips": "subs", "moderators": "mods"}
_ASKS_WORDS = re.compile(r"\{(?:args|query|[1-9])\}", re.IGNORECASE)
_ASKS_USER = re.compile(r"\{(?:target|touser)\}", re.IGNORECASE)


def phone_list() -> dict[str, Any]:
    """chatbot.list: {commands: [{name "!x", about?, level everyone|subs|mods, alsoDoes?, on, places, group?, asks?}],
    timers: [{id, name, everyMin, on, places}], timersPaused, youtubeLines (youtube_budget), automod: {on}}. places: where it's said (twitch,
    youtube, kick, tiktok). asks: "user" when the reply names someone
    ({target}), "words" when it uses what's typed after ({args}, {1}..), so the phone can ask first."""
    data = load()
    refused_now = refusals()
    commands = []
    for c in data["commands"]:
        row: dict[str, Any] = {"name": "!" + c["name"], "level": LEVELS.get(c["who"], "everyone"), "on": c["enabled"],
                               "places": list(c["places"])}
        about = " ".join(str(c["reply"]).split())
        if about:
            row["about"] = about[:80] + ("…" if len(about) > 80 else "")
        does = does_words(c.get("also") or [])
        if does:
            row["alsoDoes"] = ", ".join(does)
        if c.get("group"):
            row["group"] = c["group"]
        refused = refused_now.get(f"command:{c['name']}")
        if refused:
            row["refused"] = refused
        reply = " ".join(words_for(c, p) for p in c["places"])
        if _ASKS_USER.search(reply):
            row["asks"] = "user"
        elif _ASKS_WORDS.search(reply):
            row["asks"] = "words"
        commands.append(row)
    timers = [{"id": t["id"], "name": " ".join(t["text"].split())[:40], "everyMin": data["timed"]["every_min"],
               "on": t["enabled"], "places": list(t["places"]),
               **({"refused": refused_now[f"timer:{t['id']}"]} if refused_now.get(f"timer:{t['id']}") else {})}
              for t in data["timed"]["items"]]
    try:
        from sprigcast.chat import automod

        mod_on = bool(automod.one().get().get("on"))
    except Exception:  # noqa: BLE001 (Auto Mod not made yet)
        mod_on = False
    return {"commands": commands, "timers": timers, "timersPaused": not data["timed"]["enabled"],
            "youtubeLines": youtube_budget(),
            "automod": {"on": mod_on}, "games": {"on": data["games"]["enabled"]}}


def phone_run(name: str, args: str = "") -> dict[str, Any]:
    """chatbot.run: the command as you (Mod level, no cooldowns), on each place it's on. -> {sent, why?}."""
    from sprigcast.chat import ChatMessage

    data = load()
    command = _find(_word(name), data)
    if command is None:
        return {"sent": False, "why": f"There's no !{_word(name)}."}
    if not command["enabled"]:
        return {"sent": False, "why": f"!{command['name']} is turned off."}
    if not chat_extras.in_blooms(command.get("blooms") or []):
        return {"sent": False, "why": f"!{command['name']} only works in: {', '.join(command['blooms'])}."}
    words = str(args or "").split()
    places = [p for p in command["places"] if _channel(p)] or command["places"][:1]
    with _LOCK:
        for kept in _DATA["commands"]:
            if kept["name"] == command["name"]:
                kept["count"] = command["count"] = kept["count"] + 1
        _changed()
    chat_extras.used(command["name"], places[0])
    as_bot = command["send_as"] == "bot"
    for n, platform in enumerate(places):
        me = ChatMessage(platform=platform, user=_channel(platform) or "you", text=f"!{command['name']} {args}",
                         badges=("broadcaster",), user_id="phone")
        reply = words_for(command, platform)

        def send(reply=reply, platform=platform, me=me):
            said = fill_words(reply, platform, me, words, command["count"], slow=True,
                              command=command["name"]).strip()[:REPLY_MAX]
            if said:
                _send_now(said, (platform,), as_bot, f"command:{command['name']}")

        if n == 0 and _act(command, me, words, as_bot, then=send):
            continue  # Also Does runs once, then the first place's reply
        from sprigcast.core import workers

        workers.run(send, name="chat-bot")
    log.info("chat bot: !%s run from the phone", command["name"])
    return {"sent": True}


def set_games_on(on: bool | None = None) -> dict[str, Any]:
    """chatbot.games (phone, Stream Deck): turn the points games on or off, or None to only read. Turning them off
    ends nothing mid-way: a duel or pot already open still pays out. {"on", "pointsOn"}."""
    data = load()
    if on is not None and bool(on) != data["games"]["enabled"]:
        data["games"] = {**data["games"], "enabled": bool(on)}
        save(data)
        log.info("chat bot: points games turned %s by an app", "on" if on else "off")
    return {"on": data["games"]["enabled"], "pointsOn": data["points"]["enabled"]}


def set_timers_paused(paused: bool) -> bool:
    """chatbot.timers: pause or resume every timed message (kept). Returns paused."""
    data = load()
    data["timed"]["enabled"] = not paused
    save(data)
    return bool(paused)
