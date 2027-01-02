"""Stream Helpers for the Chat Bot: small jobs around raids, ad breaks and breaks in the show. Each has its own
switch, and every one is off until you turn it on.

* Raid help. `raid_snooze`: when a raid arrives and Twitch's next ad break is due within `raid_snooze_within_s`
  (5 minutes), the ad is snoozed, so the raiders aren't met by ads (Twitch only; it uses one of your snoozes, and does
  nothing when none is left). `raid_out`: when you raid a channel, chat gets who and the link (Twitch tells us).
  `raid_thanks`: everyone who raided this stream is thanked in one line as your stream's ending starts or you raid
  out, and by a moderator's `!raiders`.
* Raid shoutouts. `raid_shoutout`: a raid of `raid_shoutout_least` viewers or more gets a line with their link
  `raid_shoutout_wait_s` after it lands, and on Twitch its own shoutout too. A Sprout that already answers that raid
  with a Shoutout step wins: the raid is never shouted out twice.
* Ad notices. `ad_notices`: a line about a minute before an ad break, as it starts and as it ends (a line left
  empty isn't said). `next_ad`: `!nextad` for everyone. Twitch only: no other place tells an app its ad breaks.
* Go-live check. `live_check`: when you go live and Twitch chat is still in Slow Mode, Followers-Only Chat,
  Subscriber-Only Chat or Emote-Only Chat, SprigCast tells you (modes_on(), note(), on_note()): never chat.
  turn_off(key) ends one from there; leave_on(key) takes its row away.
* Chat timers. `timers`: a moderator's `!timer 10m snack break`, `!timer` (the list) and `!timer cancel snack
  break`. Kept in memory: a restart forgets them.
* Group shoutout. `group_shoutout`: a moderator's `!soall name name ...` (up to GROUP_MOST) in one line.
* Facts. `facts`: `!fact`, `!slothfact` and `!critterfact` (chat_facts.py: our own list, nothing fetched).

Kept in plugins-data/chat-bot-helpers.json. tick() is one quick look a second on the window's thread; everything
that asks Twitch runs on a helper thread. The logbook says what happened and where: never a name or the words.
"""

from __future__ import annotations

import logging
import re
import threading
import time
from collections.abc import Callable
from types import SimpleNamespace
from typing import Any

from sprigcast import chat_facts, community
from sprigcast.core.heard import Heard

log = logging.getLogger(__name__)

FILE = "chat-bot-helpers.json"
WORDS = ("nextad", "timer", "timers", "raiders", "soall", "fact", "slothfact", "critterfact")
BOSS_WORDS = ("timer", "timers", "raiders", "soall")
SWITCHES = ("raid_snooze", "raid_out", "raid_thanks", "raid_shoutout", "ad_notices", "next_ad", "live_check",
            "timers", "group_shoutout", "facts")
TEXTS: dict[str, str] = {
    "raid_out_text": "We're raiding {name}! Come along: {link}",
    "raid_thanks_text": "Thank you for the raids today: {names} 💚",
    "raid_shoutout_text": "Thank you for the raid, {name}! Everyone go give them a follow: {link}",
    "ad_soon_text": "Heads up: an ad break starts in about a minute.",
    "ad_start_text": "An ad break is running ({length}). Thanks for sticking around!",
    "ad_end_text": "The ads are over. Welcome back!",
    "timer_text": "⏰ {name}: time's up!",
    "group_text": "Go give these streamers a follow: {links}",
}
NUMBERS = {"raid_shoutout_least": (5, 1, 100_000), "raid_shoutout_wait_s": (20, 0, 300),
           "raid_snooze_within_s": (300, 60, 900)}
TEXT_MAX = 300
TWITCH_ONLY = ("raid_snooze", "raid_out", "ad_notices", "next_ad", "live_check")  # what the page says is Twitch's
SOON_S = 60  # the "about a minute" notice
READ_EVERY_S, READ_CLOSE_S = 300, 60  # how often the ad schedule is read (closer once the next ad is near)
TIMERS_MOST, TIMER_NAME_MAX = 10, 40
TIMER_LEAST_S, TIMER_MOST_S = 5, 24 * 3600
GROUP_MOST = 10
RAIDERS_MOST = 50
LINKS = {"twitch": "https://twitch.tv/{}", "kick": "https://kick.com/{}", "youtube": "https://youtube.com/@{}"}
_LOGIN = re.compile(r"[A-Za-z0-9_]{2,25}\Z")
_SPAN = re.compile(r"(?:(\d{1,3})h)?(?:(\d{1,4})m)?(?:(\d{1,5})s)?\Z", re.IGNORECASE)
MODE_NAMES = (("slow", "Slow Mode"), ("followersOnly", "Followers-Only Chat"),
              ("subsOnly", "Subscriber-Only Chat"), ("emoteOnly", "Emote-Only Chat"))


def tidy(data: Any) -> dict[str, Any]:
    data = data if isinstance(data, dict) else {}
    out: dict[str, Any] = {key: bool(data.get(key, False)) for key in SWITCHES}
    for key, default in TEXTS.items():
        value = data.get(key, default)
        out[key] = " ".join(str(value).split())[:TEXT_MAX] if isinstance(value, str) else default
    for key, (default, low, high) in NUMBERS.items():
        try:
            out[key] = min(high, max(low, int(data.get(key, default))))
        except (TypeError, ValueError):
            out[key] = default
    return out


def seconds_of(word: str) -> int:
    """"10m", "90s", "1h30m", "2:30" (minutes:seconds) or a bare number of minutes. 0 when it isn't a length."""
    word = word.strip().lower()
    if not word:
        return 0
    if word.isdigit():
        return int(word) * 60 if len(word) <= 4 else 0
    if re.fullmatch(r"\d{1,3}:[0-5]\d", word):
        minutes, _, secs = word.partition(":")
        return int(minutes) * 60 + int(secs)
    match = _SPAN.match(word)
    if not match or not any(match.groups()):
        return 0
    hours, minutes, secs = (int(g or 0) for g in match.groups())
    return hours * 3600 + minutes * 60 + secs


def span_words(seconds: float) -> str:
    """"1h 5m", "9m 12s", "45s": short, for a chat line."""
    seconds = max(0, round(seconds))
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    if hours:
        return f"{hours}h {minutes}m" if minutes else f"{hours}h"
    if minutes:
        return f"{minutes}m {secs}s" if secs and minutes < 10 else f"{minutes}m"
    return f"{secs}s"


def long_words(seconds: float) -> str:
    """"about 12 minutes", "about a minute", "less than a minute", "about 2 hours"."""
    minutes = round(max(0, seconds) / 60)
    if seconds < 45:
        return "less than a minute"
    if minutes <= 1:
        return "about a minute"
    if minutes < 90:
        return f"about {minutes} minutes"
    return f"about {round(minutes / 60)} hours"


def link_for(place: str, name: str) -> str:
    """The channel's link on that place; just the name when it can't be made into one."""
    name = name.strip().lstrip("@")
    return LINKS[place].format(name.lower()) if place in LINKS and _LOGIN.match(name) else name


def _fill(text: str, **words: str) -> str:
    for key, value in words.items():
        text = text.replace("{" + key + "}", value)
    return text


class Helpers:
    """One for the app (one()); tests make their own and swap the hooks (run, say, twitch, sprout_shouts)."""

    def __init__(self, path: Any = "file", clock: Callable[[], float] = time.time,
                 mono: Callable[[], float] = time.monotonic):
        self._path = community.data_file(FILE) if path == "file" else path
        self._clock, self._mono = clock, mono
        self._lock = threading.RLock()
        self.settings = tidy(community.load_json(self._path) if self._path is not None else {})
        self.raiders: list[dict[str, Any]] = []  # this stream's: {name, amount, place}
        self._thanked = False
        self._shouts: list[tuple[float, str, str]] = []  # (when, name, place) still to shout out
        self.timers: list[dict[str, Any]] = []  # {name, ends (mono), place}
        self.next_ad = 0.0  # epoch of Twitch's next ad break (0: none known)
        self.ad_until = 0.0  # epoch the running ad break ends (0: none running)
        self.ad_length = 0
        self.snoozes = -1  # -1: not read yet
        self._read_at = -1e9
        self._busy = False
        self._soon_for = 0.0  # the next_ad the "about a minute" line was said for
        self._note = ""
        self._modes: list[str] = []  # the go-live check's finds still on (MODE_NAMES keys)
        self._watchers = Heard()  # fn(words): a window's method is let go with its window
        self.run: Callable[..., Any] = _on_worker
        self.say: Callable[[str, str], None] = _say
        self.live: Callable[[], bool] = _live
        self.twitch: Any = SimpleNamespace(ads=_twitch_ads, snooze=_twitch_snooze, shoutout=_twitch_shoutout,
                                           modes=_twitch_modes, set_modes=_twitch_set_modes,
                                           signed_in=_twitch_signed_in)
        self.sprout_shouts: Callable[[str, int], bool] = _sprout_shouts

    # Settings ------------------------------------------------------------------------------------------

    def get(self) -> dict[str, Any]:
        with self._lock:
            return dict(self.settings)

    def apply(self, **values) -> dict[str, Any]:
        """Change any of the switches, lines and numbers (the rest stay). A line set to None goes back to ours."""
        with self._lock:
            merged = {**self.settings, **{k: v for k, v in values.items() if v is not None}}
            for key in (k for k, v in values.items() if v is None and k in TEXTS):
                merged[key] = TEXTS[key]
            self.settings = kept = tidy(merged)
            if self._path is not None:
                community.save_json(self._path, kept)
        log.info("chat bot helpers saved: %s on", ", ".join(k for k in SWITCHES if kept[k]) or "none")
        return dict(kept)

    def wants_events(self) -> bool:
        """Do any of these need the stream events link (raids, ad breaks)?"""
        s = self.settings
        return any(s[k] for k in ("raid_snooze", "raid_out", "raid_thanks", "raid_shoutout", "ad_notices"))

    def status(self) -> dict[str, Any]:
        """For the page: {raiders, timers: [{name, left}], nextAdIn (seconds or None), adLeft, snoozesLeft, note}."""
        now, mono = self._clock(), self._mono()
        with self._lock:
            return {"raiders": [dict(r) for r in self.raiders],
                    "timers": [{"name": t["name"], "left": max(0, round(t["ends"] - mono))} for t in self.timers],
                    "nextAdIn": round(self.next_ad - now) if self.next_ad > now else None,
                    "adLeft": round(self.ad_until - now) if self.ad_until > now else None,
                    "snoozesLeft": self.snoozes if self.snoozes >= 0 else None, "note": self._note,
                    "modes": self.modes_on()}

    # The stream's start and end ------------------------------------------------------------------------

    def went_live(self) -> None:
        """A new stream: last stream's raiders are forgotten, and the go-live check looks at Twitch chat."""
        with self._lock:
            self.raiders, self._thanked, self._shouts = [], False, []
            self._read_at = -1e9
        self.clear_note()
        if self.settings["live_check"] and self.twitch.signed_in():
            self.run(self._check_modes)

    def went_offline(self) -> None:
        with self._lock:
            self.next_ad = self.ad_until = self._soon_for = 0.0
        self.clear_note()

    def ending(self, data: dict) -> None:
        """Break & End Guard's ending (community.on_ending): the raiders are thanked as it starts."""
        if isinstance(data, dict) and data.get("step") == "start":
            self.thank_raiders()

    # The go-live check ---------------------------------------------------------------------------------

    def on_note(self, fn: Callable[[str], None]) -> None:
        """fn(words) when the go-live check has something to tell you ("" takes it away). It can come from a
        helper thread: hop to the window's thread before touching widgets."""
        if fn not in self._watchers:
            self._watchers.append(fn)

    def note(self) -> str:
        return self._note

    def modes_on(self) -> list[dict[str, str]]:
        """The go-live check's finds, one row each: [{"key": "slow", "name": "Slow Mode"}]."""
        names = dict(MODE_NAMES)
        return [{"key": key, "name": names[key]} for key in list(self._modes)]

    def clear_note(self) -> None:
        self._modes = []
        self._set_note("")

    def leave_on(self, key: str) -> None:
        """Leave On: that row goes, the mode stays."""
        self._modes = [k for k in self._modes if k != key]
        self._set_note(self._modes_words())

    def turn_off(self, key: str) -> None:
        """Turn Off: Twitch is asked on a helper thread; the row goes when it worked."""
        if key in self._modes:
            self.run(self._turn_off, key)

    def _turn_off(self, key: str) -> None:
        try:
            self.twitch.set_modes({key: -1 if key == "followersOnly" else 0 if key == "slow" else False})
        except Exception as exc:  # noqa: BLE001 (Twitch's refusal: the row stays)
            log.info("chat bot helpers: a Twitch chat mode couldn't be turned off (%s)", type(exc).__name__)
            return
        log.info("chat bot helpers: a Twitch chat mode left on at go-live was turned off")
        self.leave_on(key)

    def _modes_words(self) -> str:
        on = [name for key, name in MODE_NAMES if key in self._modes]
        if not on:
            return ""
        return f"Twitch chat is still in {on[0] if len(on) == 1 else ', '.join(on[:-1]) + ' and ' + on[-1]}."

    def _set_note(self, words: str) -> None:
        if words == self._note:
            return
        self._note = words
        for fn in list(self._watchers):
            try:
                fn(words)
            except Exception:
                log.debug("chat bot helpers: a go-live note watcher failed", exc_info=True)

    def _check_modes(self) -> None:
        try:
            modes = self.twitch.modes()
        except Exception as exc:  # noqa: BLE001 (signed out, offline: nothing to tell)
            log.info("chat bot helpers: the go-live check couldn't read Twitch chat (%s)", type(exc).__name__)
            return
        on = [key for key, _name in MODE_NAMES
              if (modes.get(key, -1) >= 0 if key == "followersOnly" else bool(modes.get(key)))]
        if not on:
            return
        self._modes = on
        log.info("chat bot helpers: live with %d Twitch chat mode(s) still on", len(on))
        self._set_note(self._modes_words())

    # Events --------------------------------------------------------------------------------------------

    def event(self, event: Any) -> None:
        """A stream event (the window's thread). Never raises. A made-up one (events.test, a Preview) does nothing:
        its raider would be shouted out and thanked in the real chat, its ad announced (Dew, build 14)."""
        if getattr(event, "test", False):
            return
        try:
            kind = getattr(event, "kind", "")
            if kind == "raid":
                from sprigcast.chat import bot_defense

                bot_defense.one().friendly_raid(str(getattr(event, "platform", "") or ""))  # guests, not a hate raid
                self._raided(event)
            elif kind == "ad" and getattr(event, "platform", "twitch") == "twitch":
                self._ad_began(int(getattr(event, "amount", 0) or 0))
            elif kind == "offline" and getattr(event, "platform", "twitch") == "twitch":
                self.went_offline()
        except Exception:
            log.debug("chat bot helpers: an event couldn't be handled", exc_info=True)

    def _raided(self, event: Any) -> None:
        s = self.settings
        name, place = str(getattr(event, "user", "") or "").strip(), str(getattr(event, "platform", "") or "")
        amount = int(getattr(event, "amount", 0) or 0)
        if not name or not self.live():
            return
        with self._lock:
            if not any(r["name"].lower() == name.lower() and r["place"] == place for r in self.raiders):
                self.raiders.append({"name": name, "amount": amount, "place": place})
                del self.raiders[:-RAIDERS_MOST]
        if s["raid_snooze"] and place == "twitch":
            self.run(self._snooze_if_close)
        if s["raid_shoutout"] and amount >= s["raid_shoutout_least"]:
            if self.sprout_shouts(place, amount):
                log.info("chat bot helpers: a Sprout shouts this raid out, so the raid shoutout stays quiet")
            else:
                with self._lock:
                    self._shouts.append((self._mono() + s["raid_shoutout_wait_s"], name, place))

    def raided_out(self, name: str, login: str = "") -> None:
        """You raided a channel (Twitch said so). Any thread."""
        s = self.settings
        if s["raid_thanks"]:
            self.thank_raiders()
        name = str(name or login or "").strip()
        if not s["raid_out"] or not name or not s["raid_out_text"]:
            return
        log.info("chat bot helpers: raid-out line said on twitch")
        self.say(_fill(s["raid_out_text"], name=name, link=link_for("twitch", login or name)), "twitch")

    def thank_raiders(self, forced: bool = False, place: str = "") -> str:
        """One thank-you for this stream's raiders, on each place they came from (forced: a moderator's !raiders,
        answered on `place` even a second time). The line said, "" for none."""
        s = self.settings
        with self._lock:
            if not s["raid_thanks"] or not s["raid_thanks_text"] or (self._thanked and not forced):
                return ""
            raiders = [dict(r) for r in self.raiders]
            if raiders and not forced:
                self._thanked = True
        if not raiders:
            return ""
        names = ", ".join(f"{r['name']} ({r['amount']:,})" if r["amount"] else r["name"] for r in raiders)
        line = _fill(s["raid_thanks_text"], names=names)
        if forced:
            return line
        for where in sorted({r["place"] for r in raiders}):
            self.say(line, where)
        log.info("chat bot helpers: thanked %d raider(s)", len(raiders))
        return line

    # Ad breaks -----------------------------------------------------------------------------------------

    def _ads_wanted(self) -> bool:
        s = self.settings
        return bool(s["ad_notices"] or s["next_ad"] or s["raid_snooze"])

    def _take(self, row: dict[str, Any]) -> None:
        with self._lock:
            self.next_ad = _when(row.get("next_ad_at"))
            self.ad_length = int(_when(row.get("duration")) or self.ad_length)
            if "snooze_count" in row:
                try:
                    self.snoozes = max(0, int(row["snooze_count"]))
                except (TypeError, ValueError):
                    pass

    def _read(self) -> None:
        try:
            self._take(self.twitch.ads())
        except Exception as exc:  # noqa: BLE001 (signed out, an old sign-in, offline: tried again later)
            log.info("chat bot helpers: the ad schedule couldn't be read (%s)", type(exc).__name__)
        finally:
            self._busy = False

    def _snooze_if_close(self) -> None:
        try:
            self._take(self.twitch.ads())
            left = self.next_ad - self._clock()
            if not (0 < left <= self.settings["raid_snooze_within_s"]) or self.snoozes == 0:
                return
            self._take(self.twitch.snooze())
            self._soon_for = 0.0
            log.info("chat bot helpers: a raid arrived with ads %d s away, so the ad was snoozed", round(left))
        except Exception as exc:  # noqa: BLE001
            log.info("chat bot helpers: the ad couldn't be snoozed for a raid (%s)", type(exc).__name__)

    def _ad_began(self, length: int) -> None:
        s, now = self.settings, self._clock()
        with self._lock:
            self.ad_length = length or self.ad_length
            self.ad_until = now + max(0, length)
            if self.next_ad and self.next_ad <= now + 5:
                self.next_ad = 0.0
            self._read_at = self._mono() + max(0, length) - READ_EVERY_S + 5  # read again as it ends
        if s["ad_notices"] and s["ad_start_text"] and self.live():
            self.say(_fill(s["ad_start_text"], length=span_words(length) if length else "a short one"), "twitch")

    def _ads_tick(self, mono: float, now: float) -> None:
        s = self.settings
        if self.ad_until and now >= self.ad_until:
            self.ad_until = 0.0
            if s["ad_notices"] and s["ad_end_text"]:
                self.say(s["ad_end_text"], "twitch")
        if not self._ads_wanted():
            return
        left = self.next_ad - now if self.next_ad else 0.0
        if s["ad_notices"] and s["ad_soon_text"] and 0 < left <= SOON_S and self._soon_for != self.next_ad:
            self._soon_for = self.next_ad
            if left >= 15:  # read too late to be a heads-up: the start line says it
                self.say(s["ad_soon_text"], "twitch")
        every = READ_CLOSE_S if 0 < left <= s["raid_snooze_within_s"] + READ_CLOSE_S else READ_EVERY_S
        if not self._busy and mono - self._read_at >= every and self.twitch.signed_in():
            self._busy, self._read_at = True, mono
            self.run(self._read)

    # The once-a-second look ----------------------------------------------------------------------------

    def tick(self, mono: float | None = None) -> None:
        """The window's thread, once a second. Never raises."""
        mono = self._mono() if mono is None else mono
        try:
            if self.timers:
                with self._lock:
                    done = [t for t in self.timers if t["ends"] <= mono]
                    self.timers = [t for t in self.timers if t["ends"] > mono]
                for timer in done:
                    self.say(_fill(self.settings["timer_text"] or TEXTS["timer_text"], name=timer["name"]),
                             timer["place"])
            if self._shouts:
                with self._lock:
                    due = [x for x in self._shouts if x[0] <= mono]
                    self._shouts = [x for x in self._shouts if x[0] > mono]
                for _at, name, place in due:
                    self.run(self._shout, name, place)
            if self.live():
                self._ads_tick(mono, self._clock())
        except Exception:
            log.debug("chat bot helpers: the look failed", exc_info=True)

    def _shout(self, name: str, place: str) -> None:
        text = self.settings["raid_shoutout_text"]
        if text:
            self.say(_fill(text, name=name, link=link_for(place, name)), place)
        if place == "twitch":
            try:
                self.twitch.shoutout(name)
            except Exception as exc:  # noqa: BLE001 (Twitch's own limits: one every 2 minutes, live only)
                log.info("chat bot helpers: Twitch didn't send the raid's shoutout (%s)", type(exc).__name__)
        log.info("chat bot helpers: raid shoutout on %s", place)

    # Chat words ----------------------------------------------------------------------------------------

    def command(self, word: str, args: list[str], boss: bool, place: str, platform: str = "") -> str | None:
        """The answer to one of WORDS ("" for none), or None when the word isn't ours, its helper is off or it
        isn't theirs to use. place: where the answer (and a timer's last line) goes."""
        s = self.settings
        platform = platform or place.partition("@")[0]
        if word not in WORDS or (word in BOSS_WORDS and not boss):
            return None
        if word in ("fact", "slothfact", "critterfact"):
            return chat_facts.fact(word.removesuffix("fact")) if s["facts"] else None
        if word == "nextad":
            if not s["next_ad"] or platform != "twitch":
                return None
            return self._next_ad_words()
        if word == "raiders":
            if not s["raid_thanks"]:
                return None
            return self.thank_raiders(forced=True, place=place) or "No raids yet this stream."
        if word == "soall":
            return self._group(args, platform) if s["group_shoutout"] else None
        return self._timer(args, place) if s["timers"] else None  # timer, timers

    def _next_ad_words(self) -> str:
        now = self._clock()
        if self.ad_until > now:
            return f"An ad break is running: back in {span_words(self.ad_until - now)}."
        if not self.live():
            return "No ad breaks while the stream is offline."
        if self.next_ad > now:
            return f"The next ad break is in {long_words(self.next_ad - now)}."
        return "No ad break is scheduled right now."

    def _group(self, args: list[str], platform: str) -> str:
        names: list[str] = []
        for raw in args:
            name = raw.strip().lstrip("@").rstrip(",")
            if _LOGIN.match(name) and name.lower() not in (n.lower() for n in names):
                names.append(name)
        if not names:
            return f"Name up to {GROUP_MOST} channels: !soall name name name"
        names = names[:GROUP_MOST]
        links = ", ".join(link_for(platform, n).removeprefix("https://") for n in names)
        return _fill(self.settings["group_text"] or TEXTS["group_text"], links=links, names=", ".join(names))

    def _timer(self, args: list[str], place: str) -> str:
        mono = self._mono()
        first = args[0].lower() if args else ""
        if not args or first == "list":
            with self._lock:
                rows = sorted(self.timers, key=lambda t: t["ends"])
            if not rows:
                return "No timers running. Start one: !timer 10m snack break"
            return "Timers: " + ", ".join(f"{t['name']} ({span_words(t['ends'] - mono)})" for t in rows)
        if first in ("cancel", "stop", "remove"):
            name = " ".join(args[1:]).strip().lower()
            with self._lock:
                if not name and len(self.timers) == 1:
                    name = self.timers[0]["name"].lower()
                found = next((t for t in self.timers if t["name"].lower() == name), None)
                if found is not None:
                    self.timers.remove(found)
            if found is None:
                return "No timer by that name. !timer lists them."
            return f"Timer {found['name']} canceled."
        length = seconds_of(first)
        if not TIMER_LEAST_S <= length <= TIMER_MOST_S:
            return "Like this: !timer 10m snack break (5 seconds to 24 hours)."
        name = " ".join(args[1:]).strip()[:TIMER_NAME_MAX] or "Timer"
        with self._lock:
            same = next((t for t in self.timers if t["name"].lower() == name.lower()), None)
            if same is None and len(self.timers) >= TIMERS_MOST:
                return f"{TIMERS_MOST} timers are running already. Cancel one first: !timer cancel name"
            if same is not None:
                self.timers.remove(same)
            self.timers.append({"name": name, "ends": mono + length, "place": place})
        log.info("chat bot helpers: a moderator's timer (%d s)", length)
        return f"Timer {name} set: {span_words(length)}."


def _when(value: Any) -> float:
    """Twitch's times: a number of seconds, or an RFC 3339 text. 0 for none."""
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value or "").strip()
    if not text:
        return 0.0
    try:
        return float(text)
    except ValueError:
        pass
    try:
        from datetime import datetime

        return datetime.fromisoformat(text).timestamp()
    except ValueError:
        return 0.0


# What asks SprigCast and Twitch (swapped in tests) -----------------------------------------------------------

def _on_worker(job: Callable[..., Any], *args: Any) -> None:
    from sprigcast.core import workers

    workers.run(job, *args, name="chat-helpers")


def _say(text: str, place: str) -> None:
    from sprigcast import chat_bot

    chat_bot.say(text, (place,))


def _live() -> bool:
    from sprigcast import chat_bot

    return chat_bot._viewers_live()


def _twitch_signed_in() -> bool:
    from sprigcast.output import twitch_auth

    return bool(twitch_auth.connected_account())


def _twitch_ads() -> dict[str, Any]:
    from sprigcast.output import twitch_auth

    rows = twitch_auth.helix_get(lambda uid: f"/channels/ads?broadcaster_id={uid}",
                                 twitch_auth.ADS_SCOPE).get("data") or []
    return rows[0] if rows and isinstance(rows[0], dict) else {}


def _twitch_snooze() -> dict[str, Any]:
    from sprigcast.output import twitch_auth

    data = twitch_auth.helix_send("POST", lambda uid: f"/channels/ads/schedule/snooze?broadcaster_id={uid}", None,
                                  scope=twitch_auth.SNOOZE_SCOPE)
    rows = (data or {}).get("data") or [] if isinstance(data, dict) else []
    return rows[0] if rows and isinstance(rows[0], dict) else {}


def _twitch_shoutout(name: str) -> None:
    from sprigcast import chat_actions

    chat_actions.shoutout(SimpleNamespace(platform="twitch", user=""), [name])


def _twitch_modes() -> dict[str, Any]:
    from sprigcast import chat_modes

    return chat_modes.get()["places"].get("twitch") or {}


def _twitch_set_modes(changes: dict[str, Any]) -> None:
    from sprigcast import chat_modes

    chat_modes.set_modes(changes, "twitch")


def _sprout_shouts(place: str, amount: int) -> bool:
    """Does a Sprout that's on answer a raid this size on this place with a Shoutout step?"""
    try:
        from sprigcast import sprouts

        for sprout in sprouts.all_sprouts():
            if not sprout.get("on") or not any(s.get("kind") == "shoutout" for s in sprout.get("do") or ()):
                continue
            if any(w.get("kind") == "raid" and place in (w.get("places") or ()) and amount >= int(w.get("least") or 0)
                   for w in sprout.get("when") or ()):
                return True
    except Exception:
        log.debug("chat bot helpers: Sprouts couldn't be looked at", exc_info=True)
    return False


def sprout_shouts_raiders(place: str = "") -> bool:
    """For the page: is a Sprout that's on set to shout raiders out (a Raid trigger with a Shoutout step), on
    `place` or, with "", anywhere? Raid Shoutouts stays quiet for the raids such a Sprout answers."""
    try:
        from sprigcast import sprouts

        return any(
            sprout.get("on") and any(s.get("kind") == "shoutout" for s in sprout.get("do") or ())
            and any(w.get("kind") == "raid" and (not place or place in (w.get("places") or ()))
                    for w in sprout.get("when") or ())
            for sprout in sprouts.all_sprouts())
    except Exception:
        log.debug("chat bot helpers: Sprouts couldn't be looked at", exc_info=True)
        return False


_ONE: dict[str, Helpers] = {}
_ONE_LOCK = threading.Lock()


def one() -> Helpers:
    with _ONE_LOCK:
        if "it" not in _ONE:
            _ONE["it"] = Helpers()
        return _ONE["it"]
