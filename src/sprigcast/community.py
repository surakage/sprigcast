"""What community plugins (Fan Crown, Roll Call, First Five, Viewer Spotlight...) share: a channel point reward
SprigCast made itself, a chat line, Twitch calls off the UI thread, a monthly leaderboard kept in a small file, and
the few-seconds look that finds the plugin's leaf.

Twitch lets only the app that made a reward fulfil or refund its redemptions, so each plugin makes its own reward
(OwnReward) the first time Twitch is connected while the plugin is added, and finds it again by title after that.
"""

from __future__ import annotations

import json
import logging
import math
import threading
import time
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

TRY_AGAIN_S = 120.0


def number(settings: dict[str, Any], key: str, default: float, low: float, high: float) -> float:
    try:
        value = float(settings.get(key, default))
    except (TypeError, ValueError):
        return default
    return min(high, max(low, value)) if math.isfinite(value) else default


def words(template: str, **fill) -> str:
    """template with {name}-style fill-ins; numbers get thousands commas, unknown ones stay as typed."""
    class Missing(dict):
        def __missing__(self, key):
            return "{" + key + "}"

    try:
        return template.format_map(Missing({k: (f"{v:,}" if isinstance(v, int) and not isinstance(v, bool) else v)
                                            for k, v in fill.items()}))
    except (ValueError, IndexError):
        return template


def month_of(when: float) -> str:
    return datetime.fromtimestamp(when).strftime("%Y-%m")


def day_of(when: float) -> str:
    return datetime.fromtimestamp(when).strftime("%Y-%m-%d")


def month_name(month: str) -> str:
    try:
        return datetime.strptime(month, "%Y-%m").strftime("%B %Y")
    except ValueError:
        return month


def data_file(name: str) -> Path | None:
    """Where a plugin keeps its small file (beside SprigCast's settings), or None without Qt (tests)."""
    try:
        from PySide6.QtCore import QStandardPaths

        base = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppConfigLocation)
        return Path(base) / "plugins-data" / name if base else None
    except Exception:
        return None


def load_json(path: Path | None) -> dict:
    if path is None or not path.exists():
        return {}
    try:
        data = json.loads(path.read_text("utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        log.info("community plugin: a saved file couldn't be read; starting fresh")
        return {}


_SAVING = threading.RLock()  # one writer at a time: plugins save shared files (reward-ids.json) from helper threads


def save_json(path: Path | None, data: dict) -> None:
    """Write through a temporary file of this thread's own, then swap it in. Windows refuses the swap while another
    thread or a virus scanner has the file open (WinError 32 / 5: Dew, build 50 lost 2 of 9 reward ids at start),
    so it tries again a few times."""
    if path is None:
        return
    with _SAVING:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_name(f"{path.name}.{threading.get_ident()}.tmp")
            tmp.write_text(json.dumps(data), "utf-8")
            for attempt in range(SAVE_TRIES):
                try:
                    tmp.replace(path)
                    return
                except PermissionError:
                    if attempt == SAVE_TRIES - 1:
                        raise
                    time.sleep(0.05 * (attempt + 1))
        except OSError:
            log.info("community plugin: couldn't save", exc_info=True)


SAVE_TRIES = 6  # about 0.75 s in all


# Twitch ------------------------------------------------------------------------------------------------------

def twitch_call(job: Callable, *args) -> None:
    """A Twitch call on a helper thread; a failure is logged (no names), never raised at the UI."""
    from sprigcast.core import workers

    def run():
        try:
            job(*args)
        except Exception as exc:
            log.info("community plugin: %s didn't go through (%s)", getattr(job, "__name__", "a Twitch call"), exc)

    workers.run(run, name="community")


def say(text: str) -> None:
    """A line in your own Twitch chat (on a helper thread): as the chat bot's account when one is signed in, else
    as yours."""
    from sprigcast.output import twitch_auth

    login = twitch_auth.connected_account() if text else None
    if not login:
        return
    from sprigcast import chat_bot

    if chat_bot.bot_account():  # a bot account is signed in (Tools > Chat Bot): the plugins' lines are the bot's
        chat_bot.say(text, ("twitch",))
    else:
        twitch_call(twitch_auth.send_chat, login, text)


def own_id() -> str:
    from sprigcast.output import twitch_auth

    return str((twitch_auth._load() or {}).get("user_id") or "")


TAKEN: dict[str, str] = {}  # reward title -> why Twitch won't make it (another app's reward has its name)


def taken_words(titles) -> str:
    """The plain words for the first of these rewards another app's reward blocks ("" when none is)."""
    blocked = [TAKEN[t] for t in titles if t in TAKEN]
    if not blocked:
        return ""
    return blocked[0] + (f" ({len(blocked) - 1} more like it.)" if len(blocked) > 1 else "")


class OwnReward:
    """A channel point reward SprigCast made for one plugin: ensure() makes or finds it (once, on a helper thread).

    Found again by the id Twitch gave it (kept in plugins-data/reward-ids.json, per Twitch account), so a reward the
    streamer renamed on Twitch is still this one, not made again beside it. Its name changes on Twitch only when the
    plugin's own name setting changes (Dew, 2026-12-06: names found by title alone broke on a rename)."""

    def __init__(self, title: str, cost: int, prompt: str = "", key: str = "", ask_text: bool = False):
        self.title, self.cost, self.prompt = title, cost, prompt
        self.ask_text = ask_text  # the viewer types a message with it (Text to Speech)
        self.key = key or title  # stable: the reward's first name, not a name setting that may change
        self.id = ""
        self.live_cost: int | None = None  # what it costs on Twitch, read when found (the streamer may set it there)
        self._cost_given: int | None = None  # the plugin's cost setting last given to ensure() once made or found
        self._tried = -TRY_AGAIN_S
        self._asked = ""  # the name setting last given to ensure() once made or found
        _REWARDS.append(self)

    def ensure(self, title: str | None = None, cost: int | None = None, also: tuple[str, ...] = ()) -> None:
        from sprigcast.output import twitch_auth

        title, cost = title or self.title, cost or self.cost
        if self.id:
            if self._asked and title != self._asked:  # the name setting changed: rename it on Twitch
                self._asked = title
                self.change(title=title)
                _remember(self.key, self.id, title)
            if self._cost_given is not None and cost != self._cost_given:  # the cost setting changed: on Twitch too
                self.change(cost=cost)  # (a cost set on Twitch is never written over by an old setting: only a
                # change made in SprigCast goes there. Dew, V1 build 11)
            return
        login = twitch_auth.remembered_login()
        if time.monotonic() - self._tried < TRY_AGAIN_S or not login:
            return
        self._tried = time.monotonic()

        def make():
            held = _remembered(self.key)
            try:
                found = twitch_auth.make_reward(title, cost, self.prompt, ask_text=self.ask_text, also=also,
                                                known_id=held.get("id", ""))
            except twitch_auth.RewardTaken as exc:
                TAKEN[self.title] = str(exc)
                return
            TAKEN.pop(self.title, None)
            if found and held.get("id") == found and held.get("title") and held["title"] != title:
                twitch_auth.change_reward(found, title=title[:45])  # renamed in SprigCast while it was closed
            if found:
                _remember(self.key, found, title)
            self.live_cost = twitch_auth.COSTS.get(found) if found else None
            self._cost_given = cost
            self._asked, self.id = title, found

        twitch_call(make)

    def settle(self, redemption_id: str, keep: bool) -> None:
        from sprigcast.output import twitch_auth

        if self.id and redemption_id:
            twitch_call(twitch_auth.settle, self.id, redemption_id, keep)

    def change(self, title: str | None = None, cost: int | None = None, paused: bool | None = None,
               enabled: bool | None = None) -> None:
        from sprigcast.output import twitch_auth

        if self.id:
            if cost is not None:  # (Fan Crown's price after a claim) the cost ensure() compares against
                self._cost_given = self.live_cost = cost
            args = (self.id, None if title is None else title[:45], cost, paused)
            twitch_call(twitch_auth.change_reward, *(args if enabled is None else (*args, enabled)))



class KickReward:
    """The Kick twin of OwnReward (user 2026-12-08: Critter Catch on Kick by channel reward): ensure() makes or finds
    the plugin's reward on Kick (once Kick rewards are turned on in Tools > Rewards), settle() accepts or refunds a
    redemption, change() renames, re-prices, pauses or turns it off. Its redemptions arrive as StreamEvent(kind=
    "redeem", platform="kick", reward_id, ref=the redemption's id) on the events bus: the Kick chat reader looks for
    waiting ones every few seconds while any KickReward has an id (chat/kick.py)."""

    platform = "kick"

    def __init__(self, title: str, cost: int, prompt: str = "", key: str = "", ask_text: bool = False):
        self.title, self.cost, self.prompt, self.ask_text = title, cost, prompt, ask_text
        self.key = key or title
        self.id = ""
        self._asked = ""
        self._cost_given: int | None = None
        self._tried = -TRY_AGAIN_S
        _REWARDS.append(self)

    def ensure(self, title: str | None = None, cost: int | None = None) -> None:
        title, cost = (title or self.title)[:50], cost or self.cost
        if self.id:
            if (self._asked and title != self._asked) or (self._cost_given is not None and cost != self._cost_given):
                self._asked, self._cost_given = title, cost
                self.change(title=title, cost=cost)
                _remember(self.key, self.id, title, account="kick")
            return
        if time.monotonic() - self._tried < TRY_AGAIN_S:
            return
        self._tried = time.monotonic()

        def make():
            from sprigcast import rewards

            held = _remembered(self.key, account="kick")
            try:
                mine = [r for r in rewards._kick_list() if r.ours]
                found = next((r for r in mine if held.get("id") and r.id == held["id"]), None) \
                    or next((r for r in mine if r.title.strip().lower() == title.strip().lower()), None)
                if found is None:
                    found = rewards._kick_save(rewards.Reward(platform="kick", title=title, cost=max(1, int(cost)),
                                                              prompt=self.prompt, ask_text=self.ask_text))
            except rewards.RewardError as exc:  # Kick rewards off, or not signed in: quietly later
                log.debug("community: no Kick reward yet (%s)", exc)
                return
            if found.id:
                _remember(self.key, found.id, title, account="kick")
                self._asked, self._cost_given, self.id = title, cost, found.id

        twitch_call(make)

    def settle(self, redemption_id: str, keep: bool) -> None:
        from sprigcast import rewards

        if self.id and redemption_id:
            twitch_call(rewards.kick_settle, [redemption_id], keep)

    def change(self, title: str | None = None, cost: int | None = None, paused: bool | None = None,
               enabled: bool | None = None) -> None:
        from sprigcast import rewards

        if not self.id:
            return

        def save():
            now = next((r for r in rewards._kick_list() if r.id == self.id), None)
            if now is None:
                return
            if title is not None:
                now.title = title[:50]
            if cost is not None:
                now.cost = max(1, int(cost))
            if paused is not None:
                now.paused = paused
            if enabled is not None:
                now.enabled = enabled
            rewards._kick_save(now)

        twitch_call(save)


def kick_reward_ids() -> set[str]:
    """The ids of the Kick rewards SprigCast's plugins made (empty: nothing to look for)."""
    return {r.id for r in list(_REWARDS) if getattr(r, "platform", "twitch") == "kick" and r.id}

GATE_ON = True  # tests that redeem the same thing over and over turn it off (tests/conftest.py)
GATE_S = 5.0  # one redemption per viewer per plugin this often; quicker ones are refunded quietly
_GATE_REFS: dict[str, float] = {}  # redemption id -> when it was first heard (time.monotonic())
_GATE_LAST: dict[tuple[str, str], float] = {}  # (plugin, viewer) -> when their last redemption went through


def gate(event, group: str, now: float | None = None) -> str:
    """The spam gate every SprigCast reward goes through before its plugin looks at a redemption (user 2026-12-06
    "make sure to gate all the redemptions from being spammed"). "" lets it through; "seen" is a redemption already
    heard (Twitch can send one twice): do nothing with it; "too fast" is a viewer redeeming this plugin's rewards again
    within GATE_S seconds: refund it without a chat line, so a spammer can't flood chat with refund notes either."""
    if not GATE_ON:
        return ""
    now = time.monotonic() if now is None else now
    if len(_GATE_REFS) > 2000 or len(_GATE_LAST) > 2000:  # a long stream: forget what's well past
        for book in (_GATE_REFS, _GATE_LAST):
            for k in [k for k, t in book.items() if now - t > 600]:
                del book[k]
    ref = str(getattr(event, "ref", "") or "")
    if ref:
        if ref in _GATE_REFS:
            return "seen"
        _GATE_REFS[ref] = now
    viewer = str(getattr(event, "user_id", "") or "").strip() or str(getattr(event, "user", "") or "").lower()
    key = (group, viewer)
    last = _GATE_LAST.get(key)
    if viewer and last is not None and now - last < GATE_S:
        return "too fast"
    _GATE_LAST[key] = now
    return ""


def gated(event, group: str, reward: "OwnReward") -> str:
    """gate(), with a "too fast" redemption refunded: "" means go on, else what to return."""
    why = gate(event, group)
    if why == "too fast":
        reward.settle(getattr(event, "ref", ""), False)
    return why


def gate_clear() -> None:
    _GATE_REFS.clear()
    _GATE_LAST.clear()


# One redemption on screen at a time (user 2026-12-08: "redemptions should wait on each other ... the punishment
# overlaps with other channel redemptions, add the option to wait until another redeem is done"). A plugin showing or
# saying something for a redemption holds the stage for as long as it takes; another plugin with "Wait for Other
# Redeems" on waits until it's free. A redemption of a reward SprigCast didn't make (Streamer.bot, StreamBridge, your
# own) can't say how long it plays, so it holds the stage for the waiting plugin's "Wait After Other Redeems" seconds.
_STAGE = {"who": "", "until": 0.0}
_OTHER_AT = [-1e9]  # when a reward SprigCast didn't make was last redeemed (time.monotonic())
_REWARDS: list = []  # every OwnReward: their ids are SprigCast's own
WAIT_KEYS = ("wait_for_redeems", "other_redeem_wait")  # the settings each waiting plugin has
WAIT_DEFAULTS = {"wait_for_redeems": True, "other_redeem_wait": 10}
WAIT_RANGES = {"other_redeem_wait": (0, 120, 1, "s")}
WAIT_LABELS = {"wait_for_redeems": "Wait for Other Redeems", "other_redeem_wait": "Wait After Other Redeems"}


def stage_busy(who: str, settings: dict[str, Any], now: float | None = None) -> bool:
    """True while `who` should wait: its Wait for Other Redeems is on and another plugin holds the stage, or a reward
    SprigCast didn't make was redeemed less than its Wait After Other Redeems seconds ago."""
    if not settings.get("wait_for_redeems", True):
        return False
    now = time.monotonic() if now is None else now
    if _STAGE["who"] and _STAGE["who"] != who and now < _STAGE["until"]:
        return True
    return now - _OTHER_AT[0] < number(settings, "other_redeem_wait", 10, 0, 120)


def stage_hold(who: str, seconds: float, now: float | None = None) -> None:
    """`who` is showing or saying a redemption for about `seconds`: the others wait."""
    now = time.monotonic() if now is None else now
    log.info("redemption on screen: %s for %.0f s", who, max(0.0, seconds))
    _STAGE.update(who=who, until=max(_STAGE["until"] if _STAGE["who"] == who else now, now + max(0.0, seconds)))


def stage_free(who: str) -> None:
    if _STAGE["who"] == who:
        _STAGE.update(who="", until=0.0)


def stage_clear() -> None:
    _STAGE.update(who="", until=0.0)
    _OTHER_AT[0] = -1e9


# The ending (Break & End Guard) ------------------------------------------------------------------------------
_ENDING_WATCHERS: list[Callable[[dict], None]] = []


def on_ending(fn: Callable[[dict], None]) -> None:
    """fn(data) each time Break & End Guard's ending moves on: data["step"] is "start", "ad", "wait", "raid",
    "offline" or "stopped", with "seconds" (that step's length) and, for "raid": "raid" (name), "raidLogin", "game",
    "viewers", "picture" (their profile picture URL, "" if unknown) and "list". It can come from a helper thread:
    hop to the UI thread before touching widgets."""
    if fn not in _ENDING_WATCHERS:
        _ENDING_WATCHERS.append(fn)


def ending_changed(data: dict) -> None:
    for fn in list(_ENDING_WATCHERS):
        try:
            fn(dict(data))
        except Exception:  # noqa: BLE001 (a watcher's mistake never stops the ending)
            log.debug("community: an ending watcher failed", exc_info=True)


def _heard_redeem(event) -> None:
    """Any channel point redemption: one of a reward SprigCast didn't make holds the stage for the waiting plugins."""
    if getattr(event, "kind", "") != "redeem" or getattr(event, "platform", "") not in ("twitch", "kick"):
        return
    rid = str(getattr(event, "reward_id", "") or "")
    own = next((r for r in list(_REWARDS) if r.id and r.id == rid), None)
    # Said in the log (Dew 2026-12-08: no redemption showed there, so overlaps couldn't be checked); no viewer name
    log.info("redemption: %s (%s)", own.title if own else str(getattr(event, "reward_title", "") or "a reward"),
             "SprigCast's" if own else "another app's")
    if own is not None:
        return
    _OTHER_AT[0] = time.monotonic()


def _listen_redeems() -> None:
    try:
        from sprigcast.events import EVENTS

        EVENTS.listen(_heard_redeem)
    except Exception:  # noqa: BLE001 (no events: nothing to wait on)
        log.debug("community: not listening for redemptions", exc_info=True)


_listen_redeems()


def _ids_file() -> Path | None:
    return data_file("reward-ids.json")


def _account() -> str:
    from sprigcast.output import twitch_auth

    return str(twitch_auth.remembered_login() or "")


def _remembered(key: str, account: str | None = None) -> dict:
    held = load_json(_ids_file()).get(_account() if account is None else account, {}).get(key)
    return held if isinstance(held, dict) else {}


def _remember(key: str, reward_id: str, title: str, account: str | None = None) -> None:
    path = _ids_file()
    account = _account() if account is None else account
    with _SAVING:  # read, change and write as one: several plugins make their rewards at once at start
        data = load_json(path)
        mine = data.setdefault(account, {})
        if not isinstance(mine, dict):
            mine = data[account] = {}
        if mine.get(key) != {"id": reward_id, "title": title}:
            mine[key] = {"id": reward_id, "title": title}
            save_json(path, data)


# Finding the plugin's leaf every few seconds ------------------------------------------------------------------

def window_api():
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    for widget in app.topLevelWidgets() if app is not None else []:
        if isinstance(getattr(type(widget), "api", None), property) and getattr(widget, "control", None) is not None:
            try:
                return widget.api
            except Exception:
                return None
    return None


def every(ms: int, look: Callable[[Any], None]):
    """A QTimer calling look(api) every ms on the UI thread, made now if the app is running (plugins load there)."""
    try:
        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import QApplication

        if QApplication.instance() is None:
            return None
        timer = QTimer()
        timer.setInterval(ms)
        timer.timeout.connect(lambda: look(window_api()))
        timer.start()
        return timer
    except Exception:
        log.debug("community plugin: no timer", exc_info=True)
        return None


def settings_of(api, kind: str, defaults: dict[str, Any]) -> dict[str, Any] | None:
    """The first leaf of this kind's settings (with its defaults), or None when none is added."""
    found = [s for s in api.col.sources if s.kind == kind] if api is not None else []
    return {**defaults, **found[0].settings} if found else None


SAMPLE_NAMES = ("Moplet", "Fernbeetle", "Budling", "Kettlekit", "Hootlet")  # Village Critters stand in for viewers


def sample_art(name: str = "moplet") -> str:
    """A Village Critter's picture (store/assets/critters), the stand-in art of a plugin's Preview sample (a cover,
    an emote); "" when it isn't there."""
    path = Path(__file__).parent / "store" / "assets" / "critters" / f"{name.lower()}.webp"
    return str(path) if path.exists() else ""


class Trial:
    """A Simulate moment on a live leaf: the card's words shown for a few seconds, nothing else touched."""

    def __init__(self):
        self.what = None
        self.until = 0.0

    def show(self, what, seconds: float) -> None:
        self.what, self.until = what, time.monotonic() + max(1.0, float(seconds))

    def now(self):
        if self.what is not None and time.monotonic() >= self.until:
            self.what = None
        return self.what
