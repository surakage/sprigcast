"""New followers for the Activity tab.

Follows never come through Twitch or YouTube chat, so while your own chat is being read this looks now and then:
* Twitch: Helix's follower list for your channel (needs moderator:read:followers: connect Twitch once more after
  updating; until then the Activity tab says so);
* YouTube: your recent subscribers, with the YouTube sign-in you already have (YouTube lists only people who keep
  their subscriptions public);
* Kick: nothing here, the Kick relay sends follows as they happen (chat/kick.py, "channel.followed").

The first look only notes who already follows, so nobody old shows up as new. Calls run on a worker thread and a
failure is a quiet log line and another try later, never a dialog.
"""

from __future__ import annotations

import logging
import threading

from PySide6.QtCore import QObject, QTimer, Signal

from sprigcast.chat import ChatMessage

log = logging.getLogger(__name__)

KIND = "Follow"
EVERY_MS = {"twitch": 45_000, "youtube": 120_000}  # YouTube costs quota: every 2 minutes is ~720 units a day at most
KEEP_SEEN = 500
BACK_OFF_MS = 600_000  # a look that keeps failing (signed out, offline) waits at most 10 minutes


def _twitch() -> list[tuple[str, str]]:
    from sprigcast.output import twitch_auth

    data = twitch_auth.helix_get(lambda uid: f"/channels/followers?broadcaster_id={uid}&first=20",
                                 twitch_auth.FOLLOWERS_SCOPE)
    return [(str(r.get("user_id") or ""), str(r.get("user_name") or r.get("user_login") or "someone"))
            for r in data.get("data") or [] if isinstance(r, dict) and r.get("user_id")]


def _youtube() -> list[tuple[str, str]]:
    from sprigcast.output import stream_details

    rows = []
    for item in stream_details.youtube_recent_subscribers():
        who = item.get("subscriberSnippet") or {} if isinstance(item, dict) else {}
        channel = str(who.get("channelId") or "")
        if channel:
            rows.append((channel, str(who.get("title") or "someone")))
    return rows


READERS = {"twitch": _twitch, "youtube": _youtube}


def own_channels(wanted: dict[str, str]) -> set[str]:
    """The platforms in `wanted` (platform -> channel read) whose chat is the signed-in account's own."""
    from sprigcast.output import stream_details

    mine = set()
    for platform, name in wanted.items():
        if platform not in READERS:
            continue
        account = stream_details.account(platform).lstrip("@").lower()
        if account and (platform == "youtube" or account == name.lstrip("@").lower()):
            mine.add(platform)  # YouTube chat is read by handle, the sign-in knows a title: signed in is enough
    return mine


class FollowWatch(QObject):
    message = Signal(object)  # ChatMessage(kind="Follow")
    note = Signal(str, str)  # platform, what stands in the way ("" once it works)
    _found = Signal(str, object, str)  # worker -> UI thread: platform, [(id, name)] newest first, problem

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self.on: set[str] = set()
        self._seen: dict[str, list[str]] = {}
        self._busy: set[str] = set()
        self._timers: dict[str, QTimer] = {}
        self._found.connect(self._take)
        self._waiting: set[str] = set()  # platforms paused until Twitch is connected again (the sign-in lacks a scope)
        self._failed: dict[str, int] = {}  # looks that failed in a row: each waits twice as long (up to BACK_OFF_MS)
        try:
            from sprigcast.output import twitch_auth

            twitch_auth.account_events().changed.connect(self._account_changed)
        except Exception:  # noqa: BLE001 (no Twitch module: nothing to wait for)
            log.debug("follows: couldn't listen for Twitch sign-ins", exc_info=True)

    def watch(self, platforms: set[str]) -> None:
        for platform in self.on - platforms:
            self._timers.pop(platform).stop()
            self._waiting.discard(platform)
            self._seen.pop(platform, None)
        for platform in platforms - self.on:
            timer = self._timers[platform] = QTimer(self)
            timer.setInterval(EVERY_MS[platform])
            timer.timeout.connect(lambda p=platform: self._look(p))
            timer.start()
            self._look(platform)
        self.on = set(platforms)

    def _account_changed(self, login: str) -> None:
        """Twitch connected again: look again where a missing permission paused it."""
        if not login:
            return
        for platform in list(self._failed):  # signed in again: back to the usual pace at once
            self._failed.pop(platform, None)
            timer = self._timers.get(platform)
            if timer is not None and platform in self.on and platform not in self._waiting:
                timer.setInterval(EVERY_MS[platform])
                self._look(platform)
        for platform in list(self._waiting):
            self._waiting.discard(platform)
            timer = self._timers.get(platform)
            if timer is not None and platform in self.on:
                timer.start()
                self._look(platform)

    def _look(self, platform: str) -> None:
        if platform in self._busy:
            return
        self._busy.add(platform)
        threading.Thread(target=self._read, args=(platform,), name=f"follows-{platform}", daemon=True).start()

    def _read(self, platform: str) -> None:
        rows, problem, failed = [], "", ""
        try:
            rows = READERS[platform]()
        except Exception as exc:  # noqa: BLE001 (offline, signed out, old sign-in: tried again later)
            from sprigcast.output import twitch_auth

            if isinstance(exc, twitch_auth.MissingScope):
                problem = "Connect Twitch again once to see follows."
            failed = type(exc).__name__  # no names
        self._found.emit(platform, rows, f"{problem}\n{failed}" if failed else problem)

    def _take(self, platform: str, rows: list, problem: str) -> None:
        self._busy.discard(platform)
        if platform not in self.on:
            return
        problem, _, failed = problem.partition("\n")
        self._pace(platform, failed)
        self.note.emit(platform, problem)
        if problem:
            # Asking again can't help until Twitch is connected again: it was a log line every 45 s (Bramble's Mac,
            # 2026-12-04). Paused; a new sign-in starts it again.
            self._waiting.add(platform)
            timer = self._timers.get(platform)
            if timer is not None:
                timer.stop()
            return
        if not rows:
            return
        seen = self._seen.get(platform)
        if seen is None:  # the first look: these already followed
            self._seen[platform] = [i for i, _ in rows]
            return
        new = [(i, n) for i, n in rows if i not in seen]
        for user_id, name in reversed(new):  # oldest first, so the newest lands on top
            self.message.emit(ChatMessage(platform=platform, user="", text=f"{name} {'subscribed' if platform == 'youtube' else 'followed'}", notice=True,
                                          kind=KIND, user_id=user_id, count=1))
        self._seen[platform] = (seen + [i for i, _ in new])[-KEEP_SEEN:]

    def _pace(self, platform: str, failed: str) -> None:
        """A look that failed (signed out, offline) waits twice as long before the next, up to BACK_OFF_MS, and is
        logged the first time and then once each time it reaches the longest wait: signed out of Twitch it was a
        line every 45 s (14 in 20 min, PC build 6). One that works goes back to the usual pace."""
        timer = self._timers.get(platform)
        if not failed:
            if self._failed.pop(platform, 0) and timer is not None:
                timer.setInterval(EVERY_MS[platform])
                log.info("follows %s: looking again", platform)
            return
        count = self._failed[platform] = self._failed.get(platform, 0) + 1
        wait = min(BACK_OFF_MS, EVERY_MS[platform] * 2 ** min(count, 8))
        if count == 1 or (wait == BACK_OFF_MS and timer is not None and timer.interval() != BACK_OFF_MS):
            log.info("follows %s: couldn't look: %s (next look in %d s)", platform, failed, wait // 1000)
        if timer is not None:
            timer.setInterval(wait)
