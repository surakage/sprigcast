"""Follow floods: a burst of follows from bot accounts ("follow bots") all at once.

The user (2026-12-19, for the unattended 24/7 stream): "auto mod ... spam bots and mass follows". Follow bots
follow by the dozen in seconds; each would play a follow alert, move a follow goal and get a Chat Bot thank-you.

Watching costs nothing: every follow already passes EVENTS.push() (events.py), which asks allow() first. When
`count` follows come from one place within `window_s` seconds, that's a flood:
* Held (on by default): the flood's follows go to no plugin: no alerts, no goal counts, no thank-yous. The few that
  came before the flood was seen already went through (Alerts keeps at most 30 waiting anyway).
* Shield Mode (Twitch, off by default): turned on at the start, and off again `quiet_s` after the last flood follow,
  only if SprigCast turned it on.
* Remove them (Twitch, off by default): each flood account made in the last `new_days` days is blocked, which
  takes it off your followers too (at most REMOVE_MOST a flood, paced, on a helper thread).
* A raid brings real follows in a burst: for RAID_GRACE_S after a raid, nothing counts as a flood.
* Listeners (listen()) hear when a flood starts and ends, with how many follows: the window's note, the 24/7
  stream's Discord message. The log says the place and the counts, never a name.

Kept in plugins-data/follow-flood.json (keys in DEFAULTS).
"""

from __future__ import annotations

import logging
import threading
import time
from collections import deque
from collections.abc import Callable
from typing import Any

from sprigcast import community

log = logging.getLogger(__name__)

FILE = "follow-flood.json"
DEFAULTS: dict[str, Any] = {
    "enabled": True,
    "count": 15,  # this many follows...
    "window_s": 30,  # ...within this long, from one place, is a flood
    "hold": True,  # the flood's follows reach no plugin
    "shield": False,  # Twitch: Shield Mode on while it lasts
    "remove": False,  # Twitch: block the flood's new accounts (takes them off your followers)
    "new_days": 30,  # "new" for remove: made within this many days
    "quiet_s": 300,  # a flood ends after this long with no more fast follows
}
LIMITS = {"count": (5, 200), "window_s": (5, 600), "new_days": (1, 3650), "quiet_s": (60, 3600)}
RAID_GRACE_S = 180
STILL_FAST = 3  # a flood goes on while follows come at a third of the speed that started it, or faster
REMOVE_MOST = 200
REMOVE_GAP_S = 0.4  # between blocks: Twitch allows 800 calls a minute, and the rest of SprigCast needs some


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


class Flood:
    """One place's flood while it lasts."""

    def __init__(self, platform: str, started: float, users: list[tuple[str, str]]):
        self.platform = platform
        self.started = started
        self.last = started
        self.follows = len(users)  # every follow in it, the ones before it was seen too
        self.users = list(users)  # (user_id, name) of every follow in it, for remove
        self.shield = False  # SprigCast turned Shield Mode on for it


class FollowFlood:
    def __init__(self, path: Any = "file", clock=time.monotonic, run=None):
        self._path = community.data_file(FILE) if path == "file" else path
        self._clock = clock
        self._run = run  # fn(job) on a helper thread (tests: at once)
        self._lock = threading.Lock()
        self.settings = tidy(community.load_json(self._path) if self._path else {})
        self._recent: dict[str, deque] = {}  # place -> (time, user_id, name) of its newest follows
        self._raid_at: dict[str, float] = {}
        self.floods: dict[str, Flood] = {}
        self.last: dict[str, Any] = {}  # the last flood, for the window: {platform, follows, started, ended}
        self._listeners: list[Callable[[dict[str, Any]], None]] = []

    # Settings -------------------------------------------------------------------------------------------------

    def apply(self, data: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            self.settings = tidy({**self.settings, **(data or {})})
            if self._path:
                community.save_json(self._path, self.settings)
        log.info("follow floods: saved (on: %s)", self.settings["enabled"])
        return dict(self.settings)

    def get(self) -> dict[str, Any]:
        return dict(self.settings)

    def status(self) -> dict[str, Any]:
        """{"flood": {place: {"follows", "since_s"}}, "last": the last flood that ended or {}}."""
        now = self._clock()
        with self._lock:
            going = {p: {"follows": f.follows, "since_s": int(now - f.started)}
                     for p, f in self.floods.items()}
            return {"flood": going, "last": dict(self.last)}

    def listen(self, fn: Callable[[dict[str, Any]], None]) -> None:
        """fn({"what": "started"|"ended", "platform", "follows", "seconds"}) on the thread the follow came on."""
        if fn not in self._listeners:
            self._listeners.append(fn)

    # Every stream event (EVENTS.push) --------------------------------------------------------------------------

    def allow(self, event: Any) -> bool:
        """False: a flood's follow, held from every plugin. Raids open a grace time. Never raises."""
        try:
            return self._allow(event)
        except Exception:
            log.info("follow floods: check failed", exc_info=True)
            return True

    def _allow(self, event: Any) -> bool:
        kind, platform = getattr(event, "kind", ""), getattr(event, "platform", "")
        now = self._clock()
        if kind == "raid":
            self._raid_at[platform] = now
            return True
        if kind != "follow" or getattr(event, "test", False) or not self.settings["enabled"]:
            self._end_quiet(now)
            return True
        told = None
        with self._lock:
            s = self.settings
            recent = self._recent.setdefault(platform, deque(maxlen=s["count"] * 4))
            recent.append((now, str(getattr(event, "user_id", "") or ""), str(getattr(event, "user", "") or "")))
            while recent and now - recent[0][0] > s["window_s"]:
                recent.popleft()
            flood = self.floods.get(platform)
            if flood is not None:
                # Real follows still come, one at a time, after the burst: they go through and don't keep the flood on.
                fast = len(recent) >= max(3, s["count"] // STILL_FAST)
                if fast:
                    flood.last = now
                    flood.follows += 1
                    flood.users.append(recent[-1][1:])
                hold = fast and s["hold"]
            elif len(recent) >= s["count"] and now - self._raid_at.get(platform, -1e9) > RAID_GRACE_S:
                flood = self.floods[platform] = Flood(platform, now, [r[1:] for r in recent])
                told = {"what": "started", "platform": platform, "follows": len(recent), "seconds": 0}
                hold = s["hold"]
            else:
                hold = False
        if told:
            log.info("follow floods: a flood started on %s (%d follows in %d s)", platform, told["follows"],
                     self.settings["window_s"])
            self._started(flood)
            self._tell(told)
        self._end_quiet(now)
        return not hold

    def _end_quiet(self, now: float) -> None:
        """Floods with no fast follow for quiet_s end (looked at on each event and by tick())."""
        ended = []
        with self._lock:
            for platform, flood in list(self.floods.items()):
                if now - flood.last >= self.settings["quiet_s"]:
                    del self.floods[platform]
                    ended.append(flood)
        for flood in ended:
            follows = flood.follows
            self.last = {"platform": flood.platform, "follows": follows, "started": flood.started, "ended": now}
            log.info("follow floods: the flood on %s ended (%d follows, %d s)", flood.platform, follows,
                     int(flood.last - flood.started))
            if flood.shield:
                self._job(lambda: self._shield(False))
            self._tell({"what": "ended", "platform": flood.platform, "follows": follows,
                        "seconds": int(flood.last - flood.started)})

    def tick(self) -> None:
        """Now and then (the Chat Bot's once-a-second look): ends a flood that went quiet with no more follows."""
        if self.floods:
            self._end_quiet(self._clock())

    # What a flood leads to ------------------------------------------------------------------------------------

    def _started(self, flood: Flood) -> None:
        if flood.platform != "twitch":
            return
        if self.settings["shield"]:
            flood.shield = True
            self._job(lambda: self._shield(True))
        if self.settings["remove"]:
            self._job(lambda: self._remove(flood))

    def _job(self, fn: Callable[[], None]) -> None:
        if self._run is not None:
            self._run(fn)
            return
        from sprigcast.core import workers

        workers.run(fn, name="follow-flood")

    def _shield(self, on: bool) -> None:
        from sprigcast.output import twitch_auth

        channel = _twitch_channel()
        if not channel:
            return
        try:
            twitch_auth.set_chat_mode(channel, "shield", on)
        except twitch_auth.TwitchAuthError as exc:
            log.info("follow floods: Shield Mode not changed (%s)", type(exc).__name__)

    def _remove(self, flood: Flood) -> None:
        """Block the flood's new accounts (worker), the ones that keep coming in too, until it ends."""
        from sprigcast.chat import moderation
        from sprigcast.output import twitch_auth

        channel, done, removed = _twitch_channel(), set(), 0
        cutoff = time.time() - self.settings["new_days"] * 86400
        while channel and removed < REMOVE_MOST:
            with self._lock:
                todo = [(uid, name) for uid, name in flood.users if uid and uid not in done]
                going = self.floods.get(flood.platform) is flood
            if not todo:
                if not going:
                    break
                time.sleep(2.0)
                continue
            uid, _name = todo[0]
            done.add(uid)
            made = moderation.account_made("twitch", uid)
            if not made or _iso_time(made) < cutoff:
                continue  # older accounts are left alone: likely a real viewer caught in the burst
            try:
                twitch_auth.moderate(channel, "block", user_id=uid)
                removed += 1
            except twitch_auth.TwitchAuthError as exc:
                log.info("follow floods: couldn't remove (%s)", type(exc).__name__)
                break
            time.sleep(REMOVE_GAP_S)
        log.info("follow floods: removed %d new accounts on twitch", removed)

    def _tell(self, what: dict[str, Any]) -> None:
        for fn in list(self._listeners):
            try:
                fn(dict(what))
            except Exception:
                log.info("follow floods: a listener failed", exc_info=True)


def _iso_time(text: str) -> float:
    from datetime import datetime

    try:
        return datetime.fromisoformat(text).timestamp()
    except ValueError:
        return 0.0


def _twitch_channel() -> str:
    from sprigcast.chat import automod

    return automod._channel("twitch")


_ONE: dict[str, FollowFlood] = {}
_ONE_LOCK = threading.Lock()


def one() -> FollowFlood:
    """The app's follow flood watch (read from its file the first time)."""
    with _ONE_LOCK:
        if "it" not in _ONE:
            _ONE["it"] = FollowFlood()
        return _ONE["it"]
