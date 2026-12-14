"""Auto Mod: SprigCast watches Twitch, YouTube and Kick chat for spam bots, blocked words and sites, and the usual
spam (too many links, shouting, stretched letters, walls of text, the same line again), and can act on its own.

The user (2026-12-13): "if a bot account send a message to my channel i can auto ban them", "just overall moderation
features", "for the three platforms". Built like StreamBridge's Chat Guard, lighter: one quick check per chat line
on the hub's thread (precompiled patterns, no web calls), and any action on a worker through chat/moderation.py,
as the account you signed in with, so it only works where that account may moderate.

* Watching ("on") alone acts on nothing on the platform: a matched line is kept off chat on stream and out of
  plugins (like the Ignore List), the Chat panel still shows it, and the counts say what would have been done.
* Acting ("act") also warns, deletes, times out or bans, as "action" says. Spam-bot phrases ban at once
  ("bot_ban") whatever "action" is. Someone who keeps matching ("offender_count" times in "offender_window_s")
  is timed out for "offender_timeout_s". The Auto Mod tab asks before turning "act" on.
* Never acted on: your own channel's owner, moderators and VIPs, announced events (subs, raids), your own Chat Bot
  and the known chat bots (Nightbot, StreamElements...), and subscribers/members when "trust_subs" is on.
* Safety: at most "per_minute" actions a minute in all, and one per chatter every "cooldown_s".
* Kick's API has no delete: there a delete only keeps the line off your stream. YouTube has no warn in its API, so a
  warn there is a chat message as you (Kick and Twitch too).

Kept in plugins-data/auto-mod.json (keys in DEFAULTS). The log says which rule, which place and what was done:
never a name or the words.
"""

from __future__ import annotations

import logging
import re
import threading
import time
from collections import deque
from typing import Any

from sprigcast import community
from sprigcast.chat import word_filter
from sprigcast.core.quiet import Every

log = logging.getLogger(__name__)

FILE = "auto-mod.json"
PLACES = ("twitch", "youtube", "kick")
ACTIONS = ("observe", "warn", "delete", "timeout", "ban")
# Rule keys, the order they're checked in (the first that matches is the one acted on).
RULES = ("bot", "word", "site", "first_link", "links", "caps", "letters", "long", "repeat")
RULE_WORDS = {
    "bot": "spam bot", "word": "blocked word", "site": "blocked site", "first_link": "first-time chatter's link",
    "links": "too many links", "caps": "too many capitals", "letters": "stretched letters", "long": "long message",
    "repeat": "same message again",
}
TRUSTED = ("broadcaster", "moderator", "vip", "owner")
SUBS = ("subscriber", "member", "founder")
MOST_WORDS = 500

# Phrases no real viewer types: the sellers of viewers and followers (their bots join, post one line and leave).
SPAM_BOT_PHRASES = (
    "best viewers on", "cheap viewers", "buy followers", "buy viewers", "get more viewers at", "promote your channel",
    "grow your channel fast", "want to become famous", "bot liva", "botliva", "make your stream fire",
    "ai-powered chatbot", "chat stays active around the clock", "viewers and followers", "upgrade your stream",
    "remove the space", "dogehype", "streamboo", "bigfollows",
)
SPAM_BOT_SITES = ("bigfollows.com", "streamboo.com", "bestviewers.com", "viewers.shop", "dogehype.com",
                  "streamrise.net", "twitchgrowth.com")
# Hate, threats and harm streamers don't want in chat. Whole words; edit or clear them in the Auto Mod tab.
BLOCKED_WORDS = (
    "nigger", "nigga", "faggot", "kike", "wetback", "tranny", "chink", "gook", "spic", "beaner", "raghead",
    "white power", "heil hitler", "kill yourself", "go kill yourself", "kys", "rape you", "dox you", "swat you",
    "child porn",
)

DEFAULTS: dict[str, Any] = {
    "on": False,  # watch chat
    "act": False,  # also act on the platform (the tab asks first)
    "places": list(PLACES),  # whose chat is watched
    "action": "delete",  # what a matched line gets: observe, warn, delete, timeout or ban
    "timeout_s": 60,
    "warning": "Please keep chat friendly and follow the channel rules.",
    "rules": {"bot": True, "word": True, "site": True, "first_link": False, "links": False, "caps": False,
              "letters": False, "long": False, "repeat": False},
    "bot_ban": True,  # spam-bot phrases ban at once
    "bot_phrases": list(SPAM_BOT_PHRASES),
    "words": list(BLOCKED_WORDS),
    "sites": list(SPAM_BOT_SITES),
    "max_links": 2,
    "caps_percent": 70,
    "caps_min_letters": 12,
    "max_repeat_letters": 12,
    "max_length": 400,
    "repeat_count": 3,  # the same words this many times...
    "repeat_window_s": 60,  # ...within this long
    "trust_subs": False,
    "offender_timeout": True,
    "offender_count": 3,
    "offender_window_s": 600,
    "offender_timeout_s": 600,
    "per_minute": 5,
    "cooldown_s": 60,
}
LIMITS = {  # number keys: (lowest, highest)
    "timeout_s": (10, 1209600), "max_links": (0, 20), "caps_percent": (30, 100), "caps_min_letters": (4, 200),
    "max_repeat_letters": (4, 200), "max_length": (50, 2000), "repeat_count": (2, 20), "repeat_window_s": (10, 3600),
    "offender_count": (2, 10), "offender_window_s": (30, 3600), "offender_timeout_s": (10, 1209600),
    "per_minute": (1, 30), "cooldown_s": (10, 3600),
}
_HOST = re.compile(r"(?:https?://)?(?:www\.)?((?:[\w-]+\.)+[a-z]{2,})(?:[/:?#]\S*)?", re.IGNORECASE)
_LETTERS = re.compile(r"(.)\1+", re.DOTALL)
_LOG = Every(300)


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
        elif key in ("bot_phrases", "words"):
            value = _words(value, default)
        elif key == "sites":
            value = _words(value, default, site=True)
        else:
            value = bool(value)
        out[key] = value
    return out


def _phrases(words: list[str]) -> re.Pattern | None:
    return word_filter.pattern(words)


class AutoMod:
    """The checks and what they lead to. One for the app (AUTOMOD); tests make their own."""

    def __init__(self, path: Any = "file", clock=time.monotonic):
        self._path = community.data_file(FILE) if path == "file" else path
        self._clock = clock
        self._lock = threading.Lock()
        self.settings: dict[str, Any] = {}
        self._seen: dict[tuple[str, str], deque] = {}  # (place, user) -> recent (time, words) for "repeat"
        self._offences: dict[tuple[str, str], deque] = {}
        self._acted_at: dict[tuple[str, str], float] = {}
        self._minute: deque = deque()
        self._chatted: set[tuple[str, str]] = set()  # who has chatted this session (first_link off Twitch)
        self.counts: dict[str, int] = {"matched": 0, "acted": 0, "failed": 0, "held_back": 0}
        self.by_rule: dict[str, int] = {}
        self.run = self._run_on_worker  # tests swap this to see the actions
        self.channel = _channel
        self.apply(community.load_json(self._path) if self._path is not None else {}, save=False)

    # Settings ------------------------------------------------------------------------------------------

    def apply(self, data: dict[str, Any], save: bool = True) -> dict[str, Any]:
        """Keep new settings (keys not given stay as they were). Returns them all, tidied."""
        with self._lock:
            merged = {**self.settings, **(data if isinstance(data, dict) else {})}
            if isinstance(data, dict) and isinstance(data.get("rules"), dict):
                merged["rules"] = {**self.settings.get("rules", {}), **data["rules"]}
            self.settings = s = tidy(merged)
            self._bot = _phrases(s["bot_phrases"])
            self._word = _phrases(s["words"])
            self._sites = frozenset(s["sites"])
        if save:
            if self._path is not None:
                community.save_json(self._path, s)
            log.info("auto mod saved: %s, %s, everyday action %s, %d rules on, %d words, %d sites",
                     "on" if s["on"] else "off", "acting" if s["act"] else "watching only", s["action"],
                     sum(s["rules"].values()), len(s["words"]), len(s["sites"]))
        return self.get()

    def get(self) -> dict[str, Any]:
        with self._lock:
            s = self.settings
            return {**s, "places": list(s["places"]), "rules": dict(s["rules"]), "bot_phrases": list(s["bot_phrases"]),
                    "words": list(s["words"]), "sites": list(s["sites"])}

    def status(self) -> dict[str, Any]:
        """What Auto Mod has done since SprigCast opened (counts only)."""
        return {**self.counts, "rules": dict(self.by_rule)}

    # Checking ------------------------------------------------------------------------------------------

    def rules_for(self, text: str, platform: str = "twitch", badges: tuple[str, ...] = (), user: str = "",
                  remember: bool = False) -> list[str]:
        """Every rule this line breaks, in RULES order (the first one is the one acted on). The tab's tester
        calls it with only the words."""
        s, rules = self.settings, self.settings["rules"]
        out: list[str] = []
        hosts = [m.group(1).lower() for m in _HOST.finditer(text)] if "." in text else []
        if rules["bot"] and self._bot is not None and self._bot.search(text):
            out.append("bot")
        if rules["word"] and self._word is not None and self._word.search(text):
            out.append("word")
        if rules["site"] and any(_listed(h, self._sites) for h in hosts):
            out.append("site")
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
        if rules["long"] and len(text) > s["max_length"]:
            out.append("long")
        if user and remember:
            self._chatted.add(key)
            if len(self._chatted) > 20000:  # a very long, very busy stream: start again rather than grow
                self._chatted.clear()
        if rules["repeat"] and user:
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

    def trusted(self, message: Any) -> bool:
        badges = set(getattr(message, "badges", ()) or ())
        if getattr(message, "notice", False) or badges & set(TRUSTED):
            return True
        if self.settings["trust_subs"] and badges & set(SUBS):
            return True
        from sprigcast import ignored

        return getattr(message, "ignored", "") in (ignored.BOT, ignored.YOUR_BOT, ignored.OWN)

    def check(self, message: Any) -> str:
        """The chat hub, for each line: the rule it breaks ("" none). A matched line is marked so chat on stream and
        plugins leave it out, and the action (when acting) goes to a worker. Never raises."""
        s = self.settings
        if not s["on"] or getattr(message, "platform", "") not in s["places"]:
            return ""
        try:
            if self.trusted(message):
                self._chatted.add((message.platform, message.user.lower()))
                return ""
            broken = self.rules_for(message.text, message.platform, tuple(message.badges), message.user,
                                    remember=True)
        except Exception:  # noqa: BLE001  (Auto Mod never stops chat)
            log.debug("auto mod: a line couldn't be checked", exc_info=True)
            return ""
        if not broken:
            return ""
        rule = broken[0]
        self.counts["matched"] += 1
        self.by_rule[rule] = self.by_rule.get(rule, 0) + 1
        if not getattr(message, "ignored", ""):
            message.ignored = "auto mod"
        action, seconds = self._action(message, rule)
        if action == "observe":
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
        self.run(message, rule, action, seconds)
        return rule

    def _action(self, message: Any, rule: str) -> tuple[str, int]:
        s = self.settings
        if not s["act"]:
            return "observe", 0
        if rule == "bot" and s["bot_ban"]:
            return "ban", 0
        action, seconds = s["action"], (s["timeout_s"] if s["action"] == "timeout" else 0)
        if s["offender_timeout"] and message.user_id:
            now = self._clock()
            seen = self._offences.setdefault((message.platform, message.user_id), deque(maxlen=20))
            while seen and now - seen[0] > s["offender_window_s"]:
                seen.popleft()
            seen.append(now)
            if len(self._offences) > 5000:
                self._offences.clear()
            if len(seen) >= s["offender_count"] and action != "ban" and seconds < s["offender_timeout_s"]:
                seen.clear()
                return "timeout", s["offender_timeout_s"]
        return action, seconds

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

        channel = self.channel(message.platform)
        workers.run(self.act, message, rule, action, seconds, channel, name="auto-mod")

    def act(self, message: Any, rule: str, action: str, seconds: int, channel: str) -> bool:
        """Do it on the platform (a worker). True when it was done. Logs the rule, place and action only."""
        from sprigcast.chat import moderation

        platform = message.platform
        if not channel:
            return self._failed(rule, platform, action, "SprigCast isn't reading that chat")
        try:
            if action == "warn":  # split by the place's own limit (YouTube 200), as the Chat Bot's replies are
                from sprigcast import chat_bot

                parts = chat_bot.split_message(f"@{message.user} {self.settings['warning']}",
                                               chat_bot.CHAT_LIMITS.get(platform, 200), most=2)
                for n, part in enumerate(parts):
                    if n:
                        time.sleep(chat_bot.PART_GAP_S)
                    moderation.say(platform, channel, part)
            elif action in moderation.POWERS.get(platform, ()):
                moderation.act(platform, channel, action, user_id=message.user_id, message_id=message.id,
                               seconds=seconds, text=message.text)
            else:
                log.info("auto mod: %s on %s: %s can't %s through its API, so the line is only kept off your stream",
                         RULE_WORDS[rule], platform, platform.title(), action)
                return False
        except moderation.ModerationError as exc:
            return self._failed(rule, platform, action, str(exc) or type(exc).__name__)
        except Exception as exc:  # noqa: BLE001  (a web error never reaches chat)
            return self._failed(rule, platform, action, type(exc).__name__)
        self.counts["acted"] += 1
        what = f"timed out for {moderation.length_words(seconds)}" if action == "timeout" else {
            "warn": "warned", "delete": "deleted", "ban": "banned"}.get(action, action)
        log.info("auto mod: %s on %s: %s", RULE_WORDS[rule], platform, what)  # no names, no words
        return True

    def _failed(self, rule: str, platform: str, action: str, why: str) -> bool:
        self.counts["failed"] += 1
        log.warning("auto mod: %s on %s: %s didn't work (%s)", RULE_WORDS[rule], platform, action, why)
        return False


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
