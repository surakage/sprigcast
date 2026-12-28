"""Auto Mod: SprigCast watches Twitch, YouTube and Kick chat for spam bots, blocked words and sites, and the usual
spam (too many links, shouting, stretched letters, walls of text, the same line again), and can act on its own.

The user (2026-12-13): "if a bot account send a message to my channel i can auto ban them", "just overall moderation
features", "for the three platforms". Built like StreamBridge's Chat Guard, lighter: one quick check per chat line
on the hub's thread (precompiled patterns, no web calls), and any action on a worker through chat/moderation.py,
as the account you signed in with, so it only works where that account may moderate.

* Watching ("on") alone acts on nothing on the platform: a matched line is kept off chat on stream and out of
  plugins (like the Ignore List), the Chat panel still shows it, and the counts say what would have been done.
* Acting ("act") also warns, deletes, times out or bans. Spam-bot phrases ban at once ("bot_ban"). Everything else
  climbs the ladder ("ladder", on by default): a chatter's first match is warned, the next timed out for a minute,
  then ten minutes, then banned ("ladder_steps"), with the line deleted each time, and a day without a match
  ("ladder_reset_s") starts them over. With the ladder off every match gets "action". The Auto Mod tab asks before
  turning "act" on.
* Levels ("level"): Light, Balanced and Strict set every rule and its numbers at once (LEVEL_SETTINGS). Changing
  any of those by hand makes the level "custom"; it is worked out from the settings, never kept on its own.
* A moderator's !permit (permit()) lets one chatter past every rule for "permit_s"; !nuke (nuke_find(), nuke())
  times out everyone who typed a word lately. The Chat Bot hears both (chat_bot._mod_command).
* Never acted on: your own channel's owner, moderators and VIPs, announced events (subs, raids), your own Chat Bot
  and the known chat bots (Nightbot, StreamElements...), and subscribers/members when "trust_subs" is on.
* Safety: at most "per_minute" actions a minute in all, and one per chatter every "cooldown_s".
* Kick's API has no delete: there a delete only keeps the line off your stream. YouTube has no warn in its API, so a
  warn there is a chat message as you (Kick and Twitch too).

Kept in plugins-data/auto-mod.json (keys in DEFAULTS). The log says which rule, which place and what was done:
never a name or the words.
"""

from __future__ import annotations

import functools
import hashlib
import logging
import re
import threading
import time
import unicodedata
from collections import deque
from typing import Any

from sprigcast import community
from sprigcast.chat import bot_defense, scam_sites, word_filter
from sprigcast.core.quiet import Every

log = logging.getLogger(__name__)

FILE = "auto-mod.json"
PLACES = ("twitch", "youtube", "kick")
ACTIONS = ("observe", "warn", "delete", "timeout", "ban")
# Rule keys, the order they're checked in (the first that matches is the one acted on).
RULES = ("bot", "sales", "word", "site", "scam", "first_link", "links", "caps", "letters", "emotes", "symbols", "language",
         "long", "repeat")
RULE_WORDS = {
    "bot": "spam bot", "sales": "seller's words", "word": "blocked word", "site": "blocked site",
    "scam": "scam link", "first_link": "first-time chatter's link",
    "links": "too many links", "caps": "too many capitals", "letters": "stretched letters", "emotes": "too many emotes",
    "symbols": "too many symbols", "language": "another alphabet", "long": "long message",
    "repeat": "same message again",
    "raid": "hate raid",  # (Bot Defense's, chat/bot_defense.py: not a rule of RULES)
}
# The Language rule: a line mostly in an alphabet you didn't pick. Yours to choose, so no level turns it on.
ALPHABETS = ("latin", "cyrillic", "greek", "arabic", "hebrew", "cjk", "hangul", "thai", "devanagari")
_ALPHABET_NAMES = (("LATIN", "latin"), ("CYRILLIC", "cyrillic"), ("GREEK", "greek"), ("ARABIC", "arabic"),
                   ("HEBREW", "hebrew"), ("CJK", "cjk"), ("HIRAGANA", "cjk"), ("KATAKANA", "cjk"),
                   ("HANGUL", "hangul"), ("THAI", "thai"), ("DEVANAGARI", "devanagari"))
TRUSTED = ("broadcaster", "moderator", "vip", "owner")
SUBS = ("subscriber", "member", "founder")
MOST_WORDS = 500

# Phrases no real viewer types: the sellers of viewers and followers (their bots join, post one line and leave).
# Laurel's list A (/mnt/project-files/chat/spam-bot-phrases.md, 2026-12-15) with StreamBridge Chat Guard's Kick AI
# chat-bot ads: a match bans at once (bot_ban).
SPAM_BOT_PHRASES = (
    "streamboo", "dogehype", "bigfollows", "best viewers on", "ai viewers", "wanna become famous? buy followers",
    "buy followers, primes and viewers", "buy users at", "cheap viewers on", "free twitch viewers",
    "want to become famous", "get more viewers at", "promote your channel at", "grow your channel fast",
    "bot liva", "botliva", "!noads", "ai-powered chatbot", "make your stream fire",
    "chat stays active around the clock", "viewers and followers", "upgrade your stream",
    # The Kick AI bot wave of 2026-12-18 (Laurel's list A; user: "take the key phrases ... and then ban them")
    "liva com", "livacom", "bot liva com", "with our ai service", "chat stays online 24/7",
    "your chat stays online 24/7", "to stop receiving messages", "simply type !noads",
)
# List B: sellers' words a real viewer might also type ("do people really buy followers?"). With a link, a seller's
# site or a list A phrase in the same line it is a spam bot (banned); alone the line is only deleted and logged.
SPAM_SALES = (
    "buy viewers", "buy followers", "buy subs", "buy primes", "cheap viewers", "cheap followers", "grow your channel",
    "promote your channel", "promote your stream", "promotion for your stream", "i can help you grow",
    "add me on discord", "dm me on discord", "remove the space",
)
MOVED_TO_SALES = ("buy followers", "buy viewers", "cheap viewers", "promote your channel", "remove the space")
SPAM_BOT_SITES = ("bigfollows.com", "streamboo.com", "bestviewers.com", "viewers.shop", "dogehype.com",
                  "streamrise.net", "twitchgrowth.com")
# Hate, threats and harm streamers don't want in chat. Whole words; edit or clear them in the Auto Mod tab.
BLOCKED_WORDS = (
    "nigger", "nigga", "faggot", "kike", "wetback", "tranny", "chink", "gook", "spic", "beaner", "raghead",
    "white power", "heil hitler", "kill yourself", "go kill yourself", "kys", "rape you", "dox you", "swat you",
    "child porn",
)

# A game on stream that chat plays by typing (Word Bloom) lists a check here: a line it's waiting for isn't "the
# same message again", however often a viewer types it (Maple, the 24/7 stream: five of one guess tripped the rule).
GAME_GUESSES: list = []


def _game_guess(text: str) -> bool:
    for check in GAME_GUESSES:
        try:
            if check(text):
                return True
        except Exception:  # noqa: BLE001 (a plugin's check must never stop chat)
            log.debug("auto mod: a game's guess check failed", exc_info=True)
    return False


# The ladder as it comes: a warning first, then longer timeouts, then a ban.
LADDER = ({"action": "warn", "seconds": 0}, {"action": "timeout", "seconds": 60},
          {"action": "timeout", "seconds": 600}, {"action": "ban", "seconds": 0})
LADDER_ACTIONS = ("warn", "delete", "timeout", "ban")
LADDER_MOST = 6
LONGEST_TIMEOUT_S = 1209600  # two weeks, Twitch's longest

DEFAULTS: dict[str, Any] = {
    "on": False,  # watch chat
    "act": False,  # also act on the platform (the tab asks first)
    "places": list(PLACES),  # whose chat is watched
    "action": "delete",  # what a matched line gets: observe, warn, delete, timeout or ban
    "timeout_s": 60,
    "warning": "Please keep chat friendly and follow the channel rules.",
    "rules": {"bot": True, "sales": True, "word": True, "site": True, "scam": False, "first_link": False, "links": False,
              "caps": False, "letters": False, "emotes": False, "symbols": False, "language": False, "long": False,
              "repeat": False},
    "bot_ban": True,  # spam-bot phrases ban at once
    "bot_phrases": list(SPAM_BOT_PHRASES),
    "bot_sales": list(SPAM_SALES),
    "words": list(BLOCKED_WORDS),
    "sites": list(SPAM_BOT_SITES),
    "max_links": 2,
    "caps_percent": 70,
    "caps_min_letters": 12,
    "max_repeat_letters": 12,
    "max_emotes": 12,  # emotes (each place's own, 7TV, BetterTTV, FrankerFaceZ) and emoji in one line
    "symbols_percent": 50,  # this much of the line is symbols (not letters, numbers, spaces or emotes)...
    "symbols_min": 8,  # ...counted from this many symbols
    "languages": ["latin"],  # the alphabets chat may use (ALPHABETS), for the Language rule
    "language_percent": 60,  # this much of a line's letters are in another alphabet...
    "language_min": 6,  # ...counted from this many letters
    "max_length": 400,
    "repeat_count": 3,  # the same words this many times...
    "repeat_window_s": 60,  # ...within this long
    "trust_subs": False,
    "trust_regulars": True,  # anyone who chatted on regular_streams past streams (days) is never acted on
    "regular_streams": 3,
    "rule_actions": {},  # a filter's own action: {rule: {"action", "seconds"}}; a rule not here follows the ladder
    "rule_warnings": {},  # a filter's own warning words: {rule: text}; a rule not here says "warning"
    "ladder": True,  # a chatter's matches climb ladder_steps; off: every match gets "action"
    "ladder_steps": [dict(step) for step in LADDER],
    "ladder_reset_s": 86400,  # this long without a match and they start at the first step again
    "permit_s": 60,  # how long a moderator's !permit lasts
    "mod_commands": True,  # moderators' !permit, !nuke, !warn and !lock in chat (the Chat Bot hears them)
    "log_monthly": True,  # the moderation log (chat/mod_log.py) drops last month's lines when a month starts
    "per_minute": 5,
    "cooldown_s": 60,
}
LIMITS = {  # number keys: (lowest, highest)
    "timeout_s": (10, 1209600), "max_links": (0, 20), "caps_percent": (30, 100), "caps_min_letters": (4, 200),
    "max_repeat_letters": (4, 200), "max_length": (50, 2000), "repeat_count": (2, 20), "repeat_window_s": (10, 3600),
    "max_emotes": (1, 100), "symbols_percent": (20, 100), "symbols_min": (3, 200),
    "language_percent": (20, 100), "language_min": (2, 200),
    "ladder_reset_s": (600, 2592000), "permit_s": (10, 600),
    "per_minute": (1, 30), "cooldown_s": (10, 3600), "regular_streams": (2, 50),
}
# Light, Balanced, Strict: every rule and its numbers at once. Light is how Auto Mod comes.
_NUMBERS = ("max_links", "caps_percent", "caps_min_letters", "max_repeat_letters", "max_emotes", "symbols_percent",
            "symbols_min", "max_length", "repeat_count", "repeat_window_s")
OWN_ACTION_RULES = tuple(r for r in RULES if r not in ("bot", "sales", "raid"))  # (those three have their own)
LEVELS = ("light", "balanced", "strict")
_LEVEL_RULES = {rule: on for rule, on in DEFAULTS["rules"].items() if rule != "language"}  # (Language is yours)
LEVEL_SETTINGS: dict[str, dict[str, Any]] = {
    "light": {"rules": dict(_LEVEL_RULES), "rule_actions": {}, **{key: DEFAULTS[key] for key in _NUMBERS}},
    "balanced": {"rules": {**_LEVEL_RULES, "scam": True, "first_link": True, "links": True, "caps": True, "letters": True,
                           "emotes": True, "symbols": True, "repeat": True},
                 "rule_actions": {}, **{key: DEFAULTS[key] for key in _NUMBERS}},
    "strict": {"rules": dict.fromkeys(_LEVEL_RULES, True), "rule_actions": {},
               **{key: DEFAULTS[key] for key in _NUMBERS}, "max_links": 1, "caps_percent": 60, "caps_min_letters": 8,
               "max_repeat_letters": 8, "max_emotes": 8, "symbols_percent": 40, "symbols_min": 6, "max_length": 300,
               "repeat_count": 2, "repeat_window_s": 120},
}


def level_of(settings: dict[str, Any]) -> str:
    """The level these settings are ("custom" when they match none): worked out, never kept on its own."""
    for level, wanted in LEVEL_SETTINGS.items():
        rules = settings.get("rules") or {}
        if all(rules.get(rule) == on for rule, on in wanted["rules"].items()) and all(
                settings.get(key) == value for key, value in wanted.items() if key != "rules"):
            return level
    return "custom"


def _steps(value: Any, fallback: list) -> list[dict[str, Any]]:
    """The ladder's steps as kept: one to LADDER_MOST of {action, seconds}, seconds only on a timeout."""
    out: list[dict[str, Any]] = []
    for step in value if isinstance(value, (list, tuple)) else ():
        action = step.get("action") if isinstance(step, dict) else None
        if action not in LADDER_ACTIONS or len(out) >= LADDER_MOST:
            continue
        seconds = 0
        if action == "timeout":
            try:
                seconds = min(LONGEST_TIMEOUT_S, max(10, int(step.get("seconds") or 0)))
            except (TypeError, ValueError):
                seconds = 60
        out.append({"action": action, "seconds": seconds})
    return out or [dict(step) for step in fallback]
def _rule_actions(value: Any) -> dict[str, dict[str, Any]]:
    """A filter's own action, tidied: {rule: {"action", "seconds"}}. "default" (or anything else) takes it out, so
    the rule follows the ladder or the everyday action again."""
    out: dict[str, dict[str, Any]] = {}
    for rule in OWN_ACTION_RULES:
        row = value.get(rule) if isinstance(value, dict) else None
        action = row.get("action") if isinstance(row, dict) else row
        if action not in ACTIONS:
            continue
        try:
            seconds = min(LONGEST_TIMEOUT_S, max(1, int(row.get("seconds") or 0))) if action == "timeout" else 0
        except (AttributeError, TypeError, ValueError):
            seconds = 0
        out[rule] = {"action": action, "seconds": (seconds or DEFAULTS["timeout_s"]) if action == "timeout" else 0}
    return out


LISTS = ("bot_phrases", "bot_sales", "words", "sites")  # the lists that come with defaults (missing(), defaults_seen)
LIST_DEFAULTS = {"bot_phrases": SPAM_BOT_PHRASES, "bot_sales": SPAM_SALES, "words": BLOCKED_WORDS,
                 "sites": SPAM_BOT_SITES}
REGULARS_FILE = "auto-mod-regulars.json"
REGULARS_KEEP = 20000
BANS_FILE = "auto-mod-bans.json"
BANS_KEEP = 50
RECENT_KEEP = 10  # each chatter's last lines kept for the sweep
NUKE_KEEP = 400  # chat's last lines kept (memory only) for a moderator's !nuke
NUKE_LOOK_S = 300  # how far back !nuke looks
NUKE_TIMEOUT_S = 60  # what everyone who typed the word gets
NUKE_MOST = 50  # chatters one !nuke may time out
_HOST = re.compile(r"(?:https?://)?(?:www\.)?((?:[\w-]+\.)+[a-z]{2,})(?:[/:?#]\S*)?", re.IGNORECASE)
_LETTERS = re.compile(r"(.)\1+", re.DOTALL)
_LOG = Every(300)
_JOINERS = frozenset("\u200d\ufe0e\ufe0f")  # what holds an emoji together: neither an emoji nor a symbol


def _emoji(char: str) -> bool:
    code = ord(char)
    return code >= 0x1F000 or 0x2600 <= code <= 0x27BF or 0x2B00 <= code <= 0x2BFF or code in (0x00A9, 0x00AE)


@functools.lru_cache(maxsize=4096)
def _alphabet(char: str) -> str:
    """The alphabet a letter belongs to (one of ALPHABETS, "other" for one not listed), "" for what isn't a
    letter."""
    if not char.isalpha():
        return ""
    name = unicodedata.name(char, "")
    return next((alphabet for start, alphabet in _ALPHABET_NAMES if name.startswith(start)), "other")


def emotes_and_symbols(text: str, spans: Any = ()) -> tuple[int, int, int]:
    """(emotes, symbols, characters counted) of a line. Emotes: the place's own and the extra ones (`spans`, a
    message's (start, end inclusive, id) list) and emoji. Symbols: what's left that isn't a letter, a number or a
    space. Spaces, and the words that are emotes, count as nothing."""
    inside = [False] * len(text)
    emotes = 0
    for span in spans or ():
        start, end = int(span[0]), int(span[1])
        if 0 <= start <= end < len(text):
            emotes += 1
            inside[start:end + 1] = [True] * (end + 1 - start)
    symbols = counted = 0
    for at, char in enumerate(text):
        if inside[at] or char.isspace() or char in _JOINERS:
            continue
        if _emoji(char):
            emotes += 1
            continue
        counted += 1
        if not char.isalnum() and unicodedata.category(char)[0] in "PS":
            symbols += 1
    return emotes, symbols, counted


_DOT = re.compile(r"\s*(?:\(\s*(?:\.|dot)\s*\)|\[\s*(?:\.|dot)\s*\]|\{\s*(?:\.|dot)\s*\}|\s+dot\s+)\s*",
                  re.IGNORECASE)
_SPACED = re.compile(r"(?<!\S)(?:[^\W_]|\.)(?: (?:[^\W_]|\.)){3,}(?!\S)")  # s t r e a m b o o . c o m


def clean(text: str) -> str:
    """The line as spam bots mean it, for the bot, sales and site checks: zalgo marks and accents gone, fancy
    letters plain (NFKC), " dot " / "(.)" / "[dot]" as ".", spaced-out letters closed up, lowercase."""
    text = unicodedata.normalize("NFKC", text or "")
    text = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))
    text = text.lower()
    text = _DOT.sub(".", text)
    return _SPACED.sub(lambda m: m.group(0).replace(" ", ""), text)


_LOOSE = re.compile(r"[\"'`\u2018\u2019\u201a\u201b\u201c\u201d\u201e\u00ab\u00bb.\u00b7\u2022\u2026]+")


def loose(plain: str) -> str:
    """clean()'s line with quotes and dots as spaces, for the spam-bot phrases: '"Bot Liva.com"' -> 'bot liva com'."""
    return " ".join(_LOOSE.sub(" ", plain).split())


def _words(value: Any, fallback: list[str], site: bool = False) -> list[str]:
    if isinstance(value, str):
        value = word_filter.parse(value)
    if not isinstance(value, (list, tuple)):
        return list(fallback)
    out: list[str] = []
    for item in value:
        word = str(item or "").strip().lower()[:80]
        if site:
            word = re.sub(r"^(https?://)?(www\.)?", "", word).split("/", 1)[0]
        if word and word not in out and len(out) < MOST_WORDS:
            out.append(word)
    return out


def tidy(data: Any) -> dict[str, Any]:
    """Settings as kept: every key there, each the right type and within its limits. Unknown keys are dropped."""
    data = data if isinstance(data, dict) else {}
    out: dict[str, Any] = {}
    for key, default in DEFAULTS.items():
        value = data.get(key, default)
        if key in LIMITS:
            low, high = LIMITS[key]
            try:
                value = min(high, max(low, int(value)))
            except (TypeError, ValueError):
                value = default
        elif key == "places":
            value = [p for p in PLACES if p in (value if isinstance(value, (list, tuple)) else default)]
        elif key == "action":
            value = value if value in ACTIONS else default
        elif key == "warning":
            value = " ".join(str(value or "").split())[:300] or default
        elif key == "rules":
            given = value if isinstance(value, dict) else {}
            value = {rule: bool(given.get(rule, on)) for rule, on in default.items()}
        elif key == "languages":
            given = value if isinstance(value, (list, tuple)) else default
            value = [a for a in ALPHABETS if a in given] or list(default)
        elif key == "ladder_steps":
            value = _steps(value, default)
        elif key == "rule_actions":
            value = _rule_actions(value)
        elif key == "rule_warnings":
            given = value if isinstance(value, dict) else {}
            value = {rule: words for rule in OWN_ACTION_RULES
                     if (words := " ".join(str(given.get(rule) or "").split())[:300])}
        elif key in ("bot_phrases", "bot_sales", "words"):
            value = _words(value, default)
        elif key == "sites":
            value = _words(value, default, site=True)
        else:
            value = bool(value)
        out[key] = value
    seen = data.get("defaults_seen")
    out["defaults_seen"] = {k: [str(w) for w in (seen.get(k) or [])][:MOST_WORDS] for k in LISTS
                            if isinstance(seen, dict) and isinstance(seen.get(k), list)} if isinstance(seen, dict) else {}
    out["level"] = level_of(out)
    return out


def with_new_defaults(data: Any) -> dict[str, Any]:
    """Saved settings with the defaults added since they were saved, once each: a default the user removed stays
    removed ("defaults_seen" says which were offered). A file from before list B gets list B's words out of its
    spam-bot list."""
    data = dict(data) if isinstance(data, dict) else {}
    if not data:
        return data
    seen = data.get("defaults_seen") if isinstance(data.get("defaults_seen"), dict) else {}
    if "ladder" not in data and "offender_timeout" in data:  # the one fixed timeout the ladder took the place of
        data["ladder"] = bool(data["offender_timeout"])
    if "bot_sales" not in data and isinstance(data.get("bot_phrases"), list):
        data["bot_phrases"] = [w for w in data["bot_phrases"] if str(w).lower() not in MOVED_TO_SALES]
    for key in LISTS:
        defaults = list(LIST_DEFAULTS[key])
        if key not in data:
            seen[key] = defaults  # the full defaults come in through tidy()
            continue
        if not isinstance(data[key], list):
            continue
        offered = set(seen.get(key) or ([] if key in ("bot_sales",) else _FIRST_DEFAULTS.get(key, ())))
        have = [str(w).lower() for w in data[key]]
        data[key] = list(data[key]) + [w for w in defaults if w not in offered and w not in have]
        seen[key] = defaults
    data["defaults_seen"] = seen
    return data


# What the lists held before defaults_seen (build 13): a saved file without it was offered these already.
_FIRST_DEFAULTS = {
    "bot_phrases": ("best viewers on", "cheap viewers", "buy followers", "buy viewers", "get more viewers at",
                    "promote your channel", "grow your channel fast", "want to become famous", "bot liva", "botliva",
                    "make your stream fire", "ai-powered chatbot", "chat stays active around the clock",
                    "viewers and followers", "upgrade your stream", "remove the space", "dogehype", "streamboo",
                    "bigfollows"),
    "words": BLOCKED_WORDS,
    "sites": SPAM_BOT_SITES,
}


def _phrases(words: list[str]) -> re.Pattern | None:
    return word_filter.pattern(words)


class AutoMod:
    """The checks and what they lead to. One for the app (AUTOMOD); tests make their own."""

    def __init__(self, path: Any = "file", clock=time.monotonic):
        self._scam_asked = -60.0
        self._path = community.data_file(FILE) if path == "file" else path
        self._clock = clock
        self._lock = threading.Lock()
        self.settings: dict[str, Any] = {}
        self._seen: dict[tuple[str, str], deque] = {}  # (place, user) -> recent (time, words) for "repeat"
        self._offences: dict[tuple[str, str], deque] = {}
        self._acted_at: dict[tuple[str, str], float] = {}
        self._minute: deque = deque()
        self._chatted: set[tuple[str, str]] = set()  # who has chatted this session (first_link off Twitch)
        # (place, user id) -> their recent lines this session [(message id, words)]: a spam bot's friendly warm-up
        # lines ("Hey king, how's your day?") go too once it's banned (the sweep)
        self._recent: dict[tuple[str, str], deque] = {}
        self._lines: deque = deque(maxlen=NUKE_KEEP)  # chat's last lines, for !nuke (memory only)
        self._ladder: dict[tuple[str, str], tuple[int, float]] = {}  # chatter -> (steps taken, when the last was)
        self._permits: dict[str, float] = {}  # name -> until when a moderator's !permit lets them past
        self.logged = _log_it if path == "file" else (lambda *a, **k: False)  # the moderation log (tests swap it)
        self.counts: dict[str, int] = {"matched": 0, "acted": 0, "failed": 0, "held_back": 0, "warn": 0,
                                       "delete": 0, "timeout": 0, "ban": 0}
        self.by_rule: dict[str, int] = {}
        self.run = self._run_on_worker  # tests swap this to see the actions
        self.channel = _channel
        self.today = lambda: time.strftime("%Y-%m-%d")  # a stream a day, for regulars (tests swap it)
        folder = None if self._path is None else self._path.parent
        self._regulars_path = None if folder is None else folder / REGULARS_FILE
        self._bans_path = None if folder is None else folder / BANS_FILE
        self._regulars: dict[str, list] | None = None  # read the first time it's needed
        self._regulars_dirty = False
        self._regulars_saved = 0.0
        self._bans: list[dict[str, Any]] | None = None
        self._ban_ids = 0
        saved = community.load_json(self._path) if self._path is not None else {}
        self.apply(with_new_defaults(saved), save=bool(saved) and saved != with_new_defaults(saved))

    # Settings ------------------------------------------------------------------------------------------

    def apply(self, data: dict[str, Any], save: bool = True) -> dict[str, Any]:
        """Keep new settings (keys not given stay as they were). Returns them all, tidied."""
        with self._lock:
            data = dict(data) if isinstance(data, dict) else {}
            level = data.pop("level", None)
            merged = {**self.settings, **data}
            for key in ("rules", "rule_actions", "rule_warnings"):  # (one filter given: the others stay)
                if isinstance(data.get(key), dict):
                    merged[key] = {**self.settings.get(key, {}), **data[key]}
            if level in LEVEL_SETTINGS and level != self.settings.get("level"):
                # a level that's picked sets every rule and number; one that only comes back with the page's
                # other settings (it was the level already) changes nothing, so a rule changed beside it wins
                wanted = LEVEL_SETTINGS[level]
                merged.update({**wanted, "rules": {**merged.get("rules", {}), **wanted["rules"]}})
            self.settings = s = tidy(merged)
            self._bot = _phrases(s["bot_phrases"])
            self._sales = _phrases(s["bot_sales"])
            self._word = _phrases(s["words"])
            self._sites = frozenset(s["sites"])
        if save:
            if self._path is not None:
                community.save_json(self._path, s)
            log.info("auto mod saved: %s, %s, level %s, %s, %d rules on, %d words, %d sites",
                     "on" if s["on"] else "off", "acting" if s["act"] else "watching only", s["level"],
                     f"ladder of {len(s['ladder_steps'])}" if s["ladder"] else f"everyday action {s['action']}",
                     sum(s["rules"].values()), len(s["words"]), len(s["sites"]))
        return self.get()

    def get(self) -> dict[str, Any]:
        with self._lock:
            s = self.settings
            out = {**s, "places": list(s["places"]), "rules": dict(s["rules"]), "bot_phrases": list(s["bot_phrases"]),
                   "bot_sales": list(s["bot_sales"]), "words": list(s["words"]), "sites": list(s["sites"]),
                   "ladder_steps": [dict(step) for step in s["ladder_steps"]], "languages": list(s["languages"])}
            out.pop("defaults_seen", None)
            return out

    def missing(self, key: str) -> list[str]:
        """The defaults of a list (bot_phrases, bot_sales, words, sites) not in it now: the tab's "Add Missing
        Defaults"."""
        if key not in LIST_DEFAULTS:
            return []
        with self._lock:
            have = set(self.settings.get(key) or [])
        return [w for w in LIST_DEFAULTS[key] if w not in have]

    def status(self) -> dict[str, Any]:
        """What Auto Mod has done since SprigCast opened (counts only): matched, acted, failed, held_back, and how
        many of each action (warn, delete, timeout, ban)."""
        return {**self.counts, "rules": dict(self.by_rule)}

    # Checking ------------------------------------------------------------------------------------------

    def rules_for(self, text: str, platform: str = "twitch", badges: tuple[str, ...] = (), user: str = "",
                  remember: bool = False, emotes: Any = ()) -> list[str]:
        """Every rule this line breaks, in RULES order (the first one is the one acted on). The tab's tester
        calls it with only the words."""
        s, rules = self.settings, self.settings["rules"]
        out: list[str] = []
        plain = clean(text)
        hosts = [m.group(1).lower() for m in _HOST.finditer(plain)] if "." in plain else []
        bot = self._bot is not None and bool(self._bot.search(plain) or self._bot.search(loose(plain)))
        site = any(_listed(h, self._sites) for h in hosts)
        if rules.get("sales") and self._sales is not None and self._sales.search(plain):
            # a seller's words: with a link, a seller's site or a list A phrase it's a spam bot; else only deleted
            if rules["bot"] and (bot or site or word_filter.has_link(plain) or bool(hosts)):
                bot = True
            else:
                out.append("sales")
        if rules["bot"] and bot:
            out.insert(0, "bot")
        if rules["word"] and self._word is not None and self._word.search(text):
            out.append("word")
        if rules["site"] and site:
            out.append("site")
        if rules["scam"] and hosts and any(scam_sites.has(h) for h in hosts):
            out.append("scam")  # on today's list of phishing sites (checked here, in memory: nothing is sent)
        links = sum(1 for _ in _HOST.finditer(text)) if word_filter.has_link(text) else 0
        key = (platform, user.lower())
        first = "first" in badges or (platform != "twitch" and bool(user) and key not in self._chatted)
        if rules["first_link"] and links and first:
            out.append("first_link")
        if rules["links"] and links > s["max_links"]:
            out.append("links")
        letters = [c for c in text if c.isalpha()]
        if rules["caps"] and len(letters) >= s["caps_min_letters"]:
            if sum(c.isupper() for c in letters) * 100 >= s["caps_percent"] * len(letters):
                out.append("caps")
        if rules["letters"] and any(len(m.group(0)) > s["max_repeat_letters"] for m in _LETTERS.finditer(text)):
            out.append("letters")
        if rules["emotes"] or rules["symbols"]:
            pictures, symbols, counted = emotes_and_symbols(text, emotes)
            if rules["emotes"] and pictures > s["max_emotes"]:
                out.append("emotes")
            if rules["symbols"] and symbols >= s["symbols_min"] and symbols * 100 >= s["symbols_percent"] * counted:
                out.append("symbols")
        if rules["language"]:
            known = [a for a in map(_alphabet, unicodedata.normalize("NFKC", text)) if a]
            other = sum(1 for a in known if a not in s["languages"])
            if len(known) >= s["language_min"] and other * 100 >= s["language_percent"] * len(known):
                out.append("language")
        if rules["long"] and len(text) > s["max_length"]:
            out.append("long")
        if user and remember:
            self._chatted.add(key)
            if len(self._chatted) > 20000:  # a very long, very busy stream: start again rather than grow
                self._chatted.clear()
        if rules["repeat"] and user and not _game_guess(text):
            now, said = self._clock(), " ".join(text.lower().split())
            seen = self._seen.setdefault(key, deque(maxlen=20))
            while seen and now - seen[0][0] > s["repeat_window_s"]:
                seen.popleft()
            if said and sum(1 for _, words in seen if words == said) + 1 >= s["repeat_count"]:
                out.append("repeat")
            if remember:
                seen.append((now, said))
                if len(self._seen) > 5000:
                    self._seen.clear()
        return out

    def _hate_raid(self, message: Any) -> bool:
        """Bot Defense's Hate Raids (chat/bot_defense.py): True when this first-time chatter's line is part of one,
        and the line is marked to stay off your stream. Never raises."""
        defense = bot_defense.one()
        if not defense.settings["hate_raid"] or getattr(message, "platform", "") not in PLACES \
                or getattr(message, "notice", False) or not getattr(message, "user", ""):
            return False
        try:
            if set(getattr(message, "badges", ()) or ()) & {"broadcaster", "moderator", "owner"}:
                defense.staff_said(message.platform, clean(message.text))
            first = self.first_time(message)
            self._chatted.add((message.platform, message.user.lower()))
            if not first or self.trusted(message) or not defense.line(message, clean(message.text)):
                return False
        except Exception:  # noqa: BLE001  (never stops chat)
            log.debug("auto mod: a line couldn't be checked for a hate raid", exc_info=True)
            return False
        self.counts["matched"] += 1
        self.by_rule["raid"] = self.by_rule.get("raid", 0) + 1
        if not getattr(message, "ignored", ""):
            message.ignored = "auto mod"
        return True

    def first_time(self, message: Any) -> bool:
        """A first-time chatter: Twitch's own mark, or (elsewhere) someone not seen while chat was read."""
        if "first" in (getattr(message, "badges", ()) or ()):
            return True
        return message.platform != "twitch" and bool(message.user) and (
            message.platform, message.user.lower()) not in self._chatted

    def trusted(self, message: Any) -> bool:
        badges = set(getattr(message, "badges", ()) or ())
        if getattr(message, "notice", False) or badges & set(TRUSTED):
            return True
        if self.settings["trust_subs"] and badges & set(SUBS):
            return True
        if self.settings["trust_regulars"] and self.regular(message):
            return True
        from sprigcast import ignored

        return getattr(message, "ignored", "") in (ignored.BOT, ignored.YOUR_BOT, ignored.OWN)

    # Regulars -----------------------------------------------------------------------------------------

    def _regular_key(self, message: Any) -> str:
        who = f"{getattr(message, 'platform', '')}:{getattr(message, 'user_id', '') or str(getattr(message, 'user', '')).lower()}"
        return hashlib.sha1(who.encode()).hexdigest()[:16]  # the file keeps no names

    def _load_regulars(self) -> dict[str, list]:
        if self._regulars is None:
            data = community.load_json(self._regulars_path) if self._regulars_path is not None else {}
            self._regulars = {k: v for k, v in (data.get("chatters") or {}).items()
                              if isinstance(v, list) and len(v) == 2} if isinstance(data, dict) else {}
        return self._regulars

    def regular(self, message: Any) -> bool:
        """Chatted on regular_streams past streams (days) before today."""
        row = self._load_regulars().get(self._regular_key(message))
        if not row:
            return False
        days, last = int(row[0]), str(row[1])
        return days - (1 if last == self.today() else 0) >= self.settings["regular_streams"]

    def _chatted_today(self, message: Any) -> None:
        if not getattr(message, "user", "") or getattr(message, "notice", False):
            return
        chatters, today, key = self._load_regulars(), self.today(), self._regular_key(message)
        row = chatters.get(key)
        if row and row[1] == today:
            return
        chatters[key] = [(int(row[0]) if row else 0) + 1, today]
        if len(chatters) > REGULARS_KEEP:  # the ones not seen longest go first
            for old in sorted(chatters, key=lambda k: chatters[k][1])[: len(chatters) - REGULARS_KEEP]:
                del chatters[old]
        self._regulars_dirty = True
        now = self._clock()
        if self._regulars_path is not None and now - self._regulars_saved > 60:
            self._regulars_saved, self._regulars_dirty = now, False
            snapshot = {"chatters": dict(chatters)}
            from sprigcast.core import workers

            workers.run(community.save_json, self._regulars_path, snapshot, name="auto-mod-regulars")

    def save_regulars(self) -> None:
        """At close: the day's last new chatters."""
        if self._regulars_dirty and self._regulars_path is not None and self._regulars is not None:
            self._regulars_dirty = False
            community.save_json(self._regulars_path, {"chatters": dict(self._regulars)})

    # Bans ----------------------------------------------------------------------------------------------

    def _load_bans(self) -> list[dict[str, Any]]:
        if self._bans is None:
            data = community.load_json(self._bans_path) if self._bans_path is not None else {}
            rows = data.get("bans") if isinstance(data, dict) else None
            self._bans = [r for r in rows if isinstance(r, dict) and r.get("id")][:BANS_KEEP] if isinstance(rows, list) else []
            self._ban_ids = max([int(str(r["id"]).split("-")[-1]) for r in self._bans
                                 if str(r["id"]).split("-")[-1].isdigit()] or [0])
        return self._bans

    def bans(self) -> list[dict[str, Any]]:
        """Auto Mod's bans, newest first (the last BANS_KEEP, kept across restarts): {id, when, platform, user, rule,
        text, places, undone}. For the tab's ban log; the logbook never has names or words."""
        with self._lock:
            return [{**row, "places": list(row.get("places", {}))} for row in self._load_bans()]

    def _remember_ban(self, message: Any, rule: str, places: dict[str, dict[str, str]]) -> None:
        with self._lock:
            rows = self._load_bans()
            self._ban_ids += 1
            rows.insert(0, {"id": f"ban-{self._ban_ids}", "when": time.time(), "platform": message.platform,
                            "user": message.user, "rule": rule, "text": str(message.text)[:300], "places": places,
                            "undone": False})
            del rows[BANS_KEEP:]
            snapshot = {"bans": [dict(r) for r in rows]}
        if self._bans_path is not None:
            community.save_json(self._bans_path, snapshot)

    def undo(self, ban_id: str) -> bool:
        """Unban everywhere that ban was made (call on a worker: it asks each platform). True when every place
        unbanned."""
        from sprigcast.chat import moderation

        with self._lock:
            row = next((r for r in self._load_bans() if r.get("id") == ban_id), None)
        if row is None or row.get("undone"):
            return False
        ok = True
        for platform, where in dict(row.get("places") or {}).items():
            try:
                moderation.unban(platform, self.channel(platform), user_id=str(where.get("user_id", "")),
                                 ban_id=str(where.get("ban_id", "")))
            except Exception as exc:  # noqa: BLE001  (worded for the log; the tab says it didn't work)
                ok = False
                log.warning("auto mod: undoing a ban on %s didn't work (%s)", platform,
                            str(exc) if isinstance(exc, moderation.ModerationError) else type(exc).__name__)
        if ok:
            with self._lock:
                row["undone"] = True
                snapshot = {"bans": [dict(r) for r in self._load_bans()]}
            if self._bans_path is not None:
                community.save_json(self._bans_path, snapshot)
            log.info("auto mod: a ban was undone on %s", ", ".join(row.get("places") or {}) or "no place")
        return ok

    def undo_soon(self, ban_id: str, done=None) -> None:
        """undo() on a worker; done(ok) afterwards (on the worker: queue it to the window's thread)."""
        from sprigcast.core import workers

        def run() -> None:
            ok = self.undo(ban_id)
            if done is not None:
                done(ok)
        workers.run(run, name="auto-mod-undo")

    def check(self, message: Any) -> str:
        """The chat hub, for each line: the rule it breaks ("" none). A matched line is marked so chat on stream and
        plugins leave it out, and the action (when acting) goes to a worker. Never raises."""
        s = self.settings
        if s["mod_commands"] and not getattr(message, "notice", False) and getattr(message, "id", ""):
            self._lines.append((self._clock(), message))  # for !nuke, whether Auto Mod is on or not
        if self._hate_raid(message):  # Bot Defense's, with its own switch: whether Auto Mod is on or not
            return "raid"
        if not s["on"] or getattr(message, "platform", "") not in s["places"]:
            return ""
        try:
            self._chatted_today(message)
            if self.trusted(message) or self.permitted(message.user):
                self._recent.pop((message.platform, message.user_id), None)
                self._chatted.add((message.platform, message.user.lower()))
                return ""
            broken = self.rules_for(message.text, message.platform, tuple(message.badges), message.user,
                                    remember=True, emotes=getattr(message, "emotes", ()))
        except Exception:  # noqa: BLE001  (Auto Mod never stops chat)
            log.debug("auto mod: a line couldn't be checked", exc_info=True)
            return ""
        if message.user_id and message.id:
            recent = self._recent.setdefault((message.platform, message.user_id), deque(maxlen=RECENT_KEEP))
            recent.append((message.id, message.text))
            if len(self._recent) > 5000:
                self._recent.clear()
        if not broken:
            return ""
        rule = broken[0]
        self.counts["matched"] += 1
        self.by_rule[rule] = self.by_rule.get(rule, 0) + 1
        if not getattr(message, "ignored", ""):
            message.ignored = "auto mod"
        if not s["act"]:
            if _LOG.allow(("seen", rule, message.platform)):
                log.info("auto mod: %s on %s, kept off your stream (watching only)%s", RULE_WORDS[rule],
                         message.platform, _LOG.skipped(("seen", rule, message.platform)))
            return rule
        if not self._may_act(message):
            self.counts["held_back"] += 1
            if _LOG.allow(("held", message.platform)):
                log.info("auto mod: %s on %s held back (at most %d actions a minute, one a chatter every %d s)%s",
                         RULE_WORDS[rule], message.platform, s["per_minute"], s["cooldown_s"],
                         _LOG.skipped(("held", message.platform)))
            return rule
        action, seconds = self._action(message, rule)  # (after the limits: a match held back climbs no step)
        if action != "observe":
            self.run(message, rule, action, seconds)
        return rule

    def sweeps(self, rule: str) -> bool:
        """A spam bot that's banned has everything it said this session taken off chat on stream and the panel
        too (the hub does that at once, before the line shows), and off the platform (act())."""
        s = self.settings
        return rule == "bot" and bool(s["act"] and s["bot_ban"])

    def _earlier(self, message: Any) -> list[tuple[str, str]]:
        """The sender's other lines this session (not this one), oldest first, and forgets them."""
        lines = self._recent.pop((message.platform, message.user_id), None) or ()
        return [(i, t) for i, t in lines if i != message.id]

    def _action(self, message: Any, rule: str) -> tuple[str, int]:
        s = self.settings
        if not s["act"]:
            return "observe", 0
        if rule == "bot" and s["bot_ban"]:
            return "ban", 0
        if rule == "sales":  # never a ban, never a step up the ladder: deleted (and logged)
            return "delete", 0
        own = s["rule_actions"].get(rule)
        if own:  # the filter's own action: always that, and no step up the ladder
            return own["action"], own["seconds"]
        if not s["ladder"]:
            return s["action"], (s["timeout_s"] if s["action"] == "timeout" else 0)
        key = (message.platform, message.user_id or message.user.lower())
        now, steps = self._clock(), s["ladder_steps"]
        taken, last = self._ladder.get(key, (0, now))
        if now - last > s["ladder_reset_s"]:
            taken = 0
        step = steps[min(taken, len(steps) - 1)]
        self._ladder[key] = (taken + 1, now)
        if len(self._ladder) > 5000:  # a very busy day: the ones past their reset go
            self._ladder = {k: v for k, v in self._ladder.items() if now - v[1] <= s["ladder_reset_s"]}
        return step["action"], step["seconds"]

    def listed(self, text: str) -> bool:
        """Does this hold one of your blocked words or spam-bot lines? (The Chat Bot asks before saying anything a
        web service sent back.) The lists as they are, whether Auto Mod or those rules are on or not."""
        text = clean(str(text))
        return bool((self._word is not None and self._word.search(text))
                    or (self._bot is not None and self._bot.search(text)))

    def scam_tick(self) -> None:
        """Once a second from the Chat Bot (the UI thread): at most once a minute, and only while the Scam Links
        rule is on, asks for today's list (a worker fetches it, once a day). Off: nothing is ever downloaded."""
        s, now = self.settings, self._clock()
        if s["on"] and s["rules"]["scam"] and now - self._scam_asked >= 60:
            self._scam_asked = now
            scam_sites.refresh_if_due()

    def rule_action(self, rule: str) -> dict[str, Any]:
        """What a filter's match gets now, for its card: {"action", "seconds", "own" (its own action is set),
        "ladder" (it follows the ladder: action and seconds are the first step's)}."""
        s = self.settings
        own = s["rule_actions"].get(rule)
        if rule == "raid":
            return {"action": "observe", "seconds": 0, "own": True, "ladder": False}  # (Bot Defense's own settings)
        if not s["act"]:
            return {"action": "observe", "seconds": 0, "own": False, "ladder": False}
        if rule == "bot" and s["bot_ban"]:
            return {"action": "ban", "seconds": 0, "own": True, "ladder": False}
        if rule == "sales":
            return {"action": "delete", "seconds": 0, "own": True, "ladder": False}
        if own:
            return {**own, "own": True, "ladder": False}
        if s["ladder"]:
            return {**s["ladder_steps"][0], "own": False, "ladder": True}
        return {"action": s["action"], "seconds": s["timeout_s"] if s["action"] == "timeout" else 0, "own": False,
                "ladder": False}

    def ladder_step(self, platform: str, user_id: str) -> int:
        """How many steps this chatter has taken (0: none, or long enough ago to start over)."""
        taken, last = self._ladder.get((platform, user_id), (0, 0.0))
        return taken if self._clock() - last <= self.settings["ladder_reset_s"] else 0

    # A moderator's !permit and !nuke --------------------------------------------------------------------

    def permit(self, name: str, seconds: int | None = None) -> int:
        """Let this chatter (by name, on every place) past every rule for a while. How long, in seconds."""
        name = str(name or "").strip().lstrip("@").lower()
        seconds = int(self.settings["permit_s"] if seconds is None else seconds)
        if not name or seconds <= 0:
            return 0
        now = self._clock()
        self._permits = {n: until for n, until in self._permits.items() if until > now}
        self._permits[name] = now + seconds
        return seconds

    def permitted(self, name: str) -> bool:
        until = self._permits.get(str(name or "").lower())
        return until is not None and until > self._clock()

    def nuke_find(self, word: str) -> list[Any]:
        """The lines of the last NUKE_LOOK_S with this word or phrase (whole words, capitals or not), oldest
        first. Never the owner's, a moderator's, a VIP's, a bot's or your own."""
        from sprigcast import ignored

        pattern = _phrases([" ".join(str(word or "").lower().split())[:80]])
        if pattern is None:
            return []
        now = self._clock()
        return [message for at, message in list(self._lines)
                if now - at <= NUKE_LOOK_S and message.user_id and not set(message.badges or ()) & set(TRUSTED)
                and getattr(message, "ignored", "") not in (ignored.BOT, ignored.YOUR_BOT, ignored.OWN)
                and pattern.search(message.text)]

    def nuke(self, word: str, mod: str = "") -> tuple[int, int]:
        """Time out everyone who typed `word` lately and take those lines off chat (a worker: it asks each
        platform). -> (chatters timed out, lines)."""
        from sprigcast.chat import moderation, to_apps

        lines = self.nuke_find(word)
        people: dict[tuple[str, str], Any] = {}
        for message in lines:
            people.setdefault((message.platform, message.user_id), message)
        done = 0
        for (platform, user_id), message in list(people.items())[:NUKE_MOST]:
            channel = (getattr(message, "room", "") if platform == "youtube" else "") or self.channel(platform)
            try:
                if not channel:
                    continue
                moderation.act(platform, channel, "timeout", user_id=user_id, seconds=NUKE_TIMEOUT_S)
                done += 1
                self.logged("timeout", platform, by="mod", mod=mod, user=message.user, why="nuke",
                            seconds=NUKE_TIMEOUT_S)
            except Exception as exc:  # noqa: BLE001  (the rest still go)
                log.info("auto mod: a nuke's timeout on %s didn't work (%s)", platform,
                         str(exc) if isinstance(exc, moderation.ModerationError) else type(exc).__name__)
                continue
            for line in (m for m in lines if (m.platform, m.user_id) == (platform, user_id)):
                self._delete(platform, channel, line.id, line.text)  # (Twitch's timeout clears them itself)
            cleared = getattr(to_apps.HUB, "_cleared", None)
            if cleared is not None:
                cleared(platform, user_id)  # off chat on stream and the panel too
        log.info("auto mod: nuke: %d chatter%s timed out, %d line%s", done, "" if done == 1 else "s", len(lines),
                 "" if len(lines) == 1 else "s")  # never the word or a name
        return done, len(lines)

    def _may_act(self, message: Any) -> bool:
        s, now = self.settings, self._clock()
        while self._minute and now - self._minute[0] > 60:
            self._minute.popleft()
        key = (message.platform, message.user_id or message.user.lower())
        if len(self._minute) >= s["per_minute"] or now - self._acted_at.get(key, -1e9) < s["cooldown_s"]:
            return False
        self._minute.append(now)
        self._acted_at[key] = now
        if len(self._acted_at) > 5000:
            self._acted_at = {k: t for k, t in self._acted_at.items() if now - t < s["cooldown_s"]}
        return True

    # Acting --------------------------------------------------------------------------------------------

    def _run_on_worker(self, message: Any, rule: str, action: str, seconds: int) -> None:
        from sprigcast.core import workers

        channel = getattr(message, "room", "") if message.platform == "youtube" else ""
        channel = channel or self.channel(message.platform)  # YouTube: the live stream the line was written in
        workers.run(self.act, message, rule, action, seconds, channel, name="auto-mod")

    def act(self, message: Any, rule: str, action: str, seconds: int, channel: str) -> bool:
        """Do it on the platform (a worker). True when it was done. Logs the rule, place and action only."""
        from sprigcast.chat import moderation

        platform = message.platform
        if not channel:
            return self._failed(rule, platform, action, "SprigCast isn't reading that chat")
        try:
            s = self.settings
            takes_line = (s["ladder"] or rule in s["rule_actions"]) and rule not in ("bot", "sales")
            if takes_line and action != "delete":  # a ladder step, or a filter's own action, takes the line off too
                self._delete(platform, channel, message.id, message.text, twitch=action == "warn")
            if action == "warn":
                self.warn(platform, channel, message.user, message.user_id, s["rule_warnings"].get(rule) or s["warning"])
            elif action in moderation.POWERS.get(platform, ()):
                sweep = action == "ban" and self.sweeps(rule)
                if sweep:  # the line itself first (a ban on YouTube or Kick leaves it in chat), then the ban
                    self._delete(platform, channel, message.id, message.text)
                ban_id = moderation.act(platform, channel, action, user_id=message.user_id, message_id=message.id,
                                        seconds=seconds, text=message.text)
                if action == "ban":
                    places = {platform: {"user_id": message.user_id, "ban_id": str(ban_id or "")}}
                    if rule == "bot":
                        places.update(self._ban_elsewhere(message))
                    self._remember_ban(message, rule, places)
                if sweep:
                    swept = sum(self._delete(platform, channel, i, t) for i, t in self._earlier(message))
                    if swept:
                        log.info("auto mod: spam bot's %d earlier line%s deleted on %s", swept,
                                 "" if swept == 1 else "s", platform)
            else:
                log.info("auto mod: %s on %s: %s can't %s through its API, so the line is only kept off your stream",
                         RULE_WORDS[rule], platform, platform.title(), action)
                return False
        except moderation.ModerationError as exc:
            return self._failed(rule, platform, action, str(exc) or type(exc).__name__)
        except Exception as exc:  # noqa: BLE001  (a web error never reaches chat)
            return self._failed(rule, platform, action, type(exc).__name__)
        self.counts["acted"] += 1
        self.counts[action] = self.counts.get(action, 0) + 1
        what = f"timed out for {moderation.length_words(seconds)}" if action == "timeout" else {
            "warn": "warned", "delete": "deleted", "ban": "banned"}.get(action, action)
        log.info("auto mod: %s on %s: %s", RULE_WORDS[rule], platform, what)  # no names, no words
        self.logged(action, platform, by="sprigcast", user=message.user, why=RULE_WORDS[rule], seconds=seconds)
        return True

    def warn(self, platform: str, channel: str, user: str, user_id: str, reason: str) -> bool:
        """Warn one chatter (a worker): the place's own warning where it has one (True), else a chat line as you,
        split by the place's own limit (YouTube 200) as the Chat Bot's replies are (False)."""
        from sprigcast import chat_bot
        from sprigcast.chat import moderation

        if user_id and moderation.warn(platform, channel, user_id=user_id, reason=reason):
            return True
        parts = chat_bot.split_message(f"@{user} {reason}", chat_bot.CHAT_LIMITS.get(platform, 200), most=2)
        for n, part in enumerate(parts):
            if n:
                time.sleep(chat_bot.PART_GAP_S)
            moderation.say(platform, channel, part)
        return False

    def _delete(self, platform: str, channel: str, message_id: str, text: str, twitch: bool = False) -> bool:
        """Delete one line on the platform, where SprigCast can (Twitch's timeout or ban clears that chatter's
        lines itself, so there only when `twitch` says so; Kick only with the sign-in allowing it). Never raises."""
        from sprigcast.chat import moderation

        if (platform == "twitch" and not twitch) or not message_id:
            return False
        try:
            if platform == "kick":
                return moderation.kick_delete(channel, message_id)
            if "delete" in moderation.POWERS.get(platform, ()):
                moderation.act(platform, channel, "delete", message_id=message_id, text=text)
                return True
        except Exception as exc:  # noqa: BLE001  (the ban still goes ahead)
            log.info("auto mod: a spam line on %s couldn't be deleted (%s)", platform,
                     str(exc) if isinstance(exc, moderation.ModerationError) else type(exc).__name__)
        return False

    def _ban_elsewhere(self, message: Any) -> dict[str, dict[str, str]]:
        """A spam bot's name seen on the other places' chats is banned there too (the Chat Bot's "Also Does")."""
        from sprigcast.chat import moderation, to_apps

        out: dict[str, dict[str, str]] = {}
        for platform, (user_id, badges) in to_apps.seen(message.user).items():
            if platform == message.platform or platform not in self.settings["places"] or set(badges) & set(TRUSTED):
                continue
            channel = self.channel(platform)
            if not channel or "ban" not in moderation.POWERS.get(platform, ()):
                continue
            try:
                ban_id = moderation.act(platform, channel, "ban", user_id=user_id)
            except Exception as exc:  # noqa: BLE001
                log.warning("auto mod: spam bot ban on %s too didn't work (%s)", platform,
                            str(exc) if isinstance(exc, moderation.ModerationError) else type(exc).__name__)
                continue
            out[platform] = {"user_id": user_id, "ban_id": str(ban_id or "")}
            log.info("auto mod: spam bot banned on %s too", platform)
        return out

    def _failed(self, rule: str, platform: str, action: str, why: str) -> bool:
        self.counts["failed"] += 1
        log.warning("auto mod: %s on %s: %s didn't work (%s)", RULE_WORDS[rule], platform, action, why)
        return False


def _log_it(action: str, place: str, **more: Any) -> bool:
    from sprigcast.chat import mod_log

    return mod_log.note(action, place, **more)


def _listed(host: str, hosts: frozenset[str]) -> bool:
    """bigfollows.com, or any of its subdomains."""
    return any(host == h or host.endswith("." + h) for h in hosts)


def _channel(platform: str) -> str:
    """Where to act: the channel the hub reads, or YouTube's live video."""
    from sprigcast.chat import to_apps

    hub = to_apps.HUB
    if hub is None:
        return ""
    if platform == "youtube":
        return str(getattr(getattr(hub, "readers", {}).get("youtube"), "video", "") or "")
    return str(hub.names().get(platform) or "")


_ONE: dict[str, AutoMod] = {}
_ONE_LOCK = threading.Lock()


def one() -> AutoMod:
    """The app's Auto Mod (read from its file the first time it's asked for)."""
    with _ONE_LOCK:
        if "it" not in _ONE:
            _ONE["it"] = AutoMod()
        return _ONE["it"]
