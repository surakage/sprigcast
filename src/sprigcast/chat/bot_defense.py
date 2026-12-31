"""Bot Defense beside Follow Floods (chat/follow_flood.py): Hate Raids and Offline Lock. Both off until turned on.

* Hate Raids: the same line from `raid_accounts` (5) different first-time chatters within `raid_window_s` is a hate
  raid. Twitch's Shield Mode goes on (`raid_shield`), those accounts are banned (`raid_ban`) and so is each one
  that joins in with the same line, until `raid_quiet_s` passes without one; then Shield Mode goes off again, if
  SprigCast turned it on. Only an account the platform says was made in the last `raid_new_days` is banned (Twitch
  and YouTube say; Kick doesn't, so there the lines are only kept off your stream): an older one is likely a real
  viewer who typed what everyone typed. Short lines ("hi", "gg") never count. Bans go in Auto Mod's ban log, with
  Undo, and in the moderation log. Real newcomers who type together are left alone (Alder, 2026-12-28): nothing
  counts for FRIENDLY_RAID_S after a raid lands on that place (a raid's viewers paste the same raid line), a
  !command never counts, and neither does a line you or a moderator said in the last ECHO_S ("type this to
  enter"). Lines are compared by their first KEY_CHARS letters and digits, so a random tail on each copy doesn't
  make them different.
* Offline Lock: Shield Mode on `offline_after_s` (5 minutes) after your stream ends, off again when you go live.
  Twitch only, and only while SprigCast is open.

One quick look per first-time chatter's line on the chat thread; everything that asks a platform runs on a worker.
Kept in plugins-data/bot-defense.json. The logbook says the place and how many: never a name or the words.
"""

from __future__ import annotations

import hashlib
import logging
import threading
import time
from collections import deque
from typing import Any

from sprigcast import community

log = logging.getLogger(__name__)

FILE = "bot-defense.json"
LOCKED_KEY = "offline_locked"  # beside the settings in FILE: Offline Lock's Shield Mode is still on
DEFAULTS: dict[str, Any] = {
    "hate_raid": False,
    "raid_accounts": 5,
    "raid_window_s": 60,
    "raid_shield": True,
    "raid_ban": True,
    "raid_new_days": 30,
    "raid_quiet_s": 600,
    "offline_lock": False,
    "offline_after_s": 300,
}
LIMITS = {"raid_accounts": (3, 50), "raid_window_s": (10, 600), "raid_new_days": (1, 3650),
          "raid_quiet_s": (60, 3600), "offline_after_s": (0, 3600)}
RAID_MIN_CHARS = 12  # shorter lines are what real newcomers type together
RAID_MOST = 200  # accounts one hate raid may ban
FRIENDLY_RAID_S = 300  # after a raid lands, its viewers' same line isn't a hate raid
ECHO_S = 120  # a line you or a moderator said this recently is fine to repeat
KEY_CHARS = 24


def key_of(plain: str) -> str:
    """What two copies of a line share: its first KEY_CHARS letters and digits, lower case."""
    return "".join(c for c in plain.lower() if c.isalnum())[:KEY_CHARS]
BUCKETS_MOST = 500


def tidy(data: Any) -> dict[str, Any]:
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
        else:
            value = bool(value)
        out[key] = value
    return out


class Raid:
    def __init__(self, platform: str, now: float):
        self.platform = platform
        self.last = now  # when the newest matching line came
        self.seen: set[str] = set()  # user ids handled
        self.banned = 0
        self.shield = False  # SprigCast turned Shield Mode on for it


class BotDefense:
    """One for the app (one()); tests make their own."""

    def __init__(self, path: Any = "file", clock=time.monotonic):
        self._path = community.data_file(FILE) if path == "file" else path
        self._clock = clock
        self._lock = threading.Lock()
        saved = community.load_json(self._path) if self._path is not None else {}
        self.settings = tidy(saved)
        self._buckets: dict[tuple[str, str], deque] = {}  # (place, line) -> (when, message) of first-time chatters
        self.raids: dict[tuple[str, str], Raid] = {}
        self._friendly: dict[str, float] = {}  # place -> when a raid landed there
        self._staff: deque = deque(maxlen=20)  # (when, place, key) of your and your moderators' lines
        self.counts = {"raids": 0, "banned": 0}
        self._was_live: bool | None = None  # None: not looked yet (SprigCast opening offline locks nothing)
        self._ended_at: float | None = None
        # Offline Lock's Shield Mode is on (ours to turn off). Kept in the file: SprigCast closed (or updated) while
        # locked would otherwise start with Shield Mode on and nobody to turn it off at the next go-live
        self.locked = isinstance(saved, dict) and saved.get(LOCKED_KEY) is True
        self.run = _on_worker  # tests swap this to see the jobs
        self.channel = _channel

    def apply(self, data: dict[str, Any], save: bool = True) -> dict[str, Any]:
        with self._lock:
            self.settings = tidy({**self.settings, **(data if isinstance(data, dict) else {})})
            kept = dict(self.settings)
            unlock = self.locked and not kept["offline_lock"]  # Offline Lock turned off while it had chat locked
            if unlock:
                self.locked = False
        if unlock:
            self.run(self._shield, False, "offline lock turned off")
        if save or unlock:
            self._save()
        if save:
            log.info("bot defense saved: hate raids %s, offline lock %s", "on" if kept["hate_raid"] else "off",
                     "on" if kept["offline_lock"] else "off")
            try:  # the stream events link follows Hate Raids (a raid landing excuses its guests)
                from sprigcast import chat_bot

                chat_bot.thanks_wanted()
            except Exception:
                log.debug("bot defense: the events link couldn't be asked for", exc_info=True)
        return kept

    def _save(self) -> None:
        if self._path is None:
            return
        with self._lock:
            kept = {**self.settings, **({LOCKED_KEY: True} if self.locked else {})}
        try:
            community.save_json(self._path, kept)
        except Exception as exc:  # noqa: BLE001
            log.info("bot defense: couldn't save (%s)", type(exc).__name__)

    def _set_locked(self, on: bool) -> None:
        self.locked = on
        self._save()

    def get(self) -> dict[str, Any]:
        return dict(self.settings)

    def status(self) -> dict[str, Any]:
        """{raids, banned} since SprigCast opened, `raiding` (places with a hate raid going) and `locked`."""
        return {**self.counts, "raiding": sorted({r.platform for r in self.raids.values()}), "locked": self.locked}

    # Hate raids ----------------------------------------------------------------------------------------

    def friendly_raid(self, place: str) -> None:
        """A raid landed on `place`: its viewers typing the same line are guests, not a hate raid."""
        self._friendly[place] = self._clock()

    def staff_said(self, place: str, plain: str) -> None:
        """You or a moderator said this: newcomers repeating it soon after are doing what they were asked."""
        if self.settings["hate_raid"]:
            key = key_of(plain)
            if len(key) >= RAID_MIN_CHARS:
                self._staff.append((self._clock(), place, key))

    def line(self, message: Any, plain: str) -> bool:
        """A first-time chatter's line (`plain`: as Auto Mod cleans it). True when it's part of a hate raid: the
        caller keeps it off your stream. Never raises."""
        s = self.settings
        if not s["hate_raid"] or not getattr(message, "user_id", ""):
            return False
        try:
            said = key_of(plain)
            if len(said) < RAID_MIN_CHARS or plain.lstrip().startswith("!"):
                return False
            key = (message.platform, hashlib.sha1(said.encode()).hexdigest()[:16])
            now = self._clock()
            if key not in self.raids:  # (a hate raid already going isn't excused by a raid landing after it)
                if now - self._friendly.get(message.platform, -1e9) < FRIENDLY_RAID_S:
                    return False
                if any(now - at < ECHO_S and place == message.platform and said == echo
                       for at, place, echo in self._staff):
                    return False
            raid = self.raids.get(key)
            if raid is not None:
                raid.last = now
                self.run(self._act, raid, [message])
                return True
            bucket = self._buckets.setdefault(key, deque(maxlen=50))
            while bucket and now - bucket[0][0] > s["raid_window_s"]:
                bucket.popleft()
            bucket.append((now, message))
            if len(self._buckets) > BUCKETS_MOST:
                self._buckets = {k: b for k, b in self._buckets.items() if b and now - b[-1][0] <= s["raid_window_s"]}
            people = {m.user_id: m for _at, m in bucket}
            if len(people) < s["raid_accounts"]:
                return False
            self._buckets.pop(key, None)
            raid = self.raids[key] = Raid(message.platform, now)
            self.counts["raids"] += 1
            log.info("bot defense: hate raid on %s: the same line from %d first-time chatters", message.platform,
                     len(people))
            if s["raid_shield"] and message.platform == "twitch":
                raid.shield = True
                self.run(self._shield, True, "hate raid")
            self.run(self._act, raid, list(people.values()))
            return True
        except Exception:  # (a check never stops chat)
            log.debug("bot defense: a line couldn't be checked", exc_info=True)
            return False

    def _act(self, raid: Raid, messages: list[Any]) -> None:
        """Ban a hate raid's accounts (worker), and take their lines off chat."""
        from sprigcast.chat import automod, mod_log, moderation, to_apps

        s = self.settings
        cutoff = time.time() - s["raid_new_days"] * 86400
        for message in messages:
            platform, uid = message.platform, message.user_id
            with self._lock:
                if uid in raid.seen or raid.banned >= RAID_MOST:
                    continue
                raid.seen.add(uid)
            cleared = getattr(to_apps.HUB, "_cleared", None)
            if cleared is not None:
                cleared(platform, uid)  # off chat on stream and the panel
            if not s["raid_ban"]:
                continue
            channel = (getattr(message, "room", "") if platform == "youtube" else "") or self.channel(platform)
            try:
                made = moderation.account_made(platform, uid)
                if not made or _iso_time(made) < cutoff:
                    continue  # an older account, or the place doesn't say: nobody is banned on a guess
                if not channel:
                    continue
                ban_id = moderation.act(platform, channel, "ban", user_id=uid, message_id=message.id,
                                        text=message.text)
            except Exception as exc:  # noqa: BLE001 (the others still go)
                log.info("bot defense: a hate raid ban on %s didn't work (%s)", platform,
                         str(exc) if isinstance(exc, moderation.ModerationError) else type(exc).__name__)
                continue
            raid.banned += 1
            self.counts["banned"] += 1
            automod.one()._remember_ban(message, "raid", {platform: {"user_id": uid, "ban_id": str(ban_id or "")}})
            mod_log.note("ban", platform, by="sprigcast", user=message.user, why="hate raid")
        log.info("bot defense: hate raid on %s: %d banned so far", raid.platform, raid.banned)

    # Offline lock and the clock ------------------------------------------------------------------------

    def tick(self, live: bool) -> None:
        """Once a second (the Chat Bot's tick): a hate raid gone quiet ends, and Offline Lock follows the stream."""
        s, now = self.settings, self._clock()
        for key, raid in list(self.raids.items()):
            if now - raid.last > s["raid_quiet_s"]:
                del self.raids[key]
                log.info("bot defense: hate raid on %s over, %d banned", raid.platform, raid.banned)
                if raid.shield and not self.locked:
                    self.run(self._shield, False, "hate raid over")
        if live and self.locked:  # also the first look after a start that found the lock kept from before
            self._set_locked(False)
            self.run(self._shield, False, "offline lock: live again")
        if self._was_live is None:
            self._was_live = live
            return
        if live and not self._was_live:
            self._ended_at = None
        elif self._was_live and not live:
            self._ended_at = now
        self._was_live = live
        if (s["offline_lock"] and not live and not self.locked and self._ended_at is not None
                and now - self._ended_at >= s["offline_after_s"]):
            self._ended_at = None
            self._set_locked(True)
            self.run(self._shield, True, "offline lock")

    def _shield(self, on: bool, why: str) -> None:
        from sprigcast.chat import mod_log
        from sprigcast.output import twitch_auth

        channel = self.channel("twitch")
        if not channel:
            return
        try:
            twitch_auth.set_chat_mode(channel, "shield", on)
        except twitch_auth.TwitchAuthError as exc:
            log.info("bot defense: Shield Mode not changed (%s)", type(exc).__name__)
            return
        log.info("bot defense: Shield Mode %s (%s)", "on" if on else "off", why)
        mod_log.note("shield" if on else "shield off", "twitch", by="sprigcast", why=why)


def _iso_time(made: str) -> float:
    from datetime import datetime

    try:
        return datetime.fromisoformat(made).timestamp()
    except ValueError:
        return 0.0  # unreadable: counts as old, so nobody is banned on a guess


def _channel(platform: str) -> str:
    from sprigcast.chat import automod

    return automod._channel(platform)


def _on_worker(job, *args) -> None:
    from sprigcast.core import workers

    workers.run(job, *args, name="bot-defense")


_ONE: dict[str, BotDefense] = {}
_ONE_LOCK = threading.Lock()


def one() -> BotDefense:
    with _ONE_LOCK:
        if "it" not in _ONE:
            _ONE["it"] = BotDefense()
        return _ONE["it"]
