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
from collections import deque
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
    if path is None:
        return {}
    waiting = _UNSAVED.get(path)  # (save_soon) saved a moment ago and not on the disk yet
    if waiting is None and not path.exists():
        return {}
    try:
        data = json.loads(path.read_text("utf-8") if waiting is None else waiting)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        log.info("community plugin: a saved file couldn't be read; starting fresh")
        return {}


SEASON = 2  # (user 2026-12-25 "reset all captures for the new update as well so they all start as new") what viewers
# caught, their partners and who walks as what start empty once: a file saved before this season is read as empty
# (a copy kept beside it), and saved with this number from then on, so no later update wipes anyone again


def in_season(data: dict) -> bool:
    try:
        return int(data.get("season") or 0) >= SEASON
    except (TypeError, ValueError):
        return False


def keep_copy(path: Path | None) -> bool:
    """<name>.before-season-<n> beside a file about to start over (made once, never overwritten). False when the
    copy couldn't be made (a full disk, a file held open on Windows): the caller then leaves the old file alone
    (nothing saved over it this run) and tries again the next time it is read (Fennel)."""
    if path is None:
        return True
    try:
        if not path.exists():
            return True
        raw = path.read_bytes()
        for mark in ("", "-b", "-c", "-d", "-e"):
            # (a copy is there already with other bytes: someone went back to an older build, played, and updated
            # again; this one goes beside it under the next free name)
            copy = path.with_name(f"{path.name}.before-season-{SEASON}{mark}")
            if not copy.exists():
                tmp = copy.with_name(copy.name + ".tmp")
                tmp.write_bytes(raw)
                tmp.replace(copy)  # (swapped in whole: a copy that exists is complete)
                return True
            if copy.read_bytes() == raw:
                return True
        return True  # five copies already: the first ones hold what mattered
    except OSError:
        log.warning("community plugin: a copy of a file starting over couldn't be kept; it is left as it is for now")
        return False


def forget_at_extension(path: Path | None, viewers: dict) -> None:
    """The viewers of a file starting over who have a copy at the Twitch extension's helper (phone_viewers.uid_of)
    are added to extension-forget.json beside it ({"ids": [...]}): the Twitch extension's side works that file off, so the helper drops its copies of their Field
    Journal and partner card (Heather)."""
    if path is None:
        return
    from sprigcast import phone_viewers

    ids = {uid for key in viewers if (uid := phone_viewers.uid_of(key))}
    if not ids:
        return
    file = path.with_name("extension-forget.json")
    with _SAVING:  # (Fennel) the Journal and the partners may start over on different threads: no id is lost
        had = load_json(file).get("ids")
        save_json(file, {"ids": sorted(ids | {str(uid) for uid in had or [] if phone_viewers.key_of(uid)})})


_SAVING = threading.RLock()  # one writer at a time: plugins save shared files (reward-ids.json) from helper threads


def save_json(path: Path | None, data: dict) -> None:
    """Write through a temporary file of this thread's own, then swap it in. Windows refuses the swap while another
    thread or a virus scanner has the file open (WinError 32 / 5: Dew, build 50 lost 2 of 9 reward ids at start),
    so it tries again a few times."""
    if path is None:
        return
    older = _UNSAVED.get(path)
    text = json.dumps(data)
    with _SAVING:
        with _SOON:
            if older is not None and _UNSAVED.get(path) is older:
                del _UNSAVED[path]  # (an older version still waiting is never written over this one)
        _write(path, text)


def _write(path: Path, text: str) -> None:
    with _SAVING:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_name(f"{path.name}.{threading.get_ident()}.tmp")
            tmp.write_text(text, "utf-8")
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

# Files that change with the chat (a viewer's Baskets, their Field Journal, a critter's health) are saved many times a
# minute from the window's thread. A busy disk held one of those writes for 0.8 and 0.9 s on the 24/7 Mac (Maple, 0.7
# test build 8), and the window with it: save_soon keeps the newest version of each file here for a helper thread.
_UNSAVED: dict[Path, str] = {}  # what isn't on the disk yet; load_json reads it from here
_SOON = threading.Lock()  # held only to look at or change _UNSAVED, never while writing
_SAVER = [False]  # the helper is running


def save_soon(path: Path | None, data: dict) -> None:
    """save_json without the wait: `data` as it is now, written at once by a helper thread. Saved again before that,
    only the newest version is written. The helper isn't a daemon, so Python lets it finish when SprigCast closes."""
    if path is None:
        return
    text = json.dumps(data)
    with _SOON:
        _UNSAVED[path] = text
        if _SAVER[0]:
            return
        _SAVER[0] = True
    try:
        threading.Thread(target=_write_waiting, args=(True,), name="community-save").start()
    except RuntimeError:  # (no new thread to be had, or Python is closing) written here, then
        with _SOON:
            _SAVER[0] = False
        finish_saves()


def _write_waiting(helper: bool = False) -> None:
    """One file that can't be written is logged and let go; the others are still written, and the next save starts
    a helper again (0.7 build 12: one bad entry stopped every save until SprigCast closed)."""
    try:
        while True:
            with _SAVING:
                with _SOON:
                    path, text = next(iter(_UNSAVED.items()), (None, ""))
                    if path is None:
                        if helper:
                            _SAVER[0] = False
                        return
                try:
                    _write(path, text)
                except Exception:  # noqa: BLE001 (whatever is wrong with this one, the rest still has to be saved)
                    log.warning("community plugin: a file couldn't be saved; going on with the others", exc_info=True)
                with _SOON:
                    if _UNSAVED.get(path) is text:
                        del _UNSAVED[path]
    except BaseException:
        if helper:
            with _SOON:
                _SAVER[0] = False
        raise


def finish_saves() -> None:
    """Everything save_soon still holds is on the disk when this returns (before a file is copied, swapped or
    removed, and as SprigCast closes)."""
    if _UNSAVED:
        _write_waiting()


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
    from sprigcast.core import previews
    from sprigcast.output import twitch_auth

    if previews.on():
        return  # made up: never in the real chat
    login = twitch_auth.connected_account() if text else None
    if not login:
        return
    from sprigcast import chat_bot

    if chat_bot.bot_account():  # a bot account is signed in (Tools > Chat Bot): the plugins' lines are the bot's
        chat_bot.say(text, ("twitch",))
    else:
        who = chat_bot.sender_name()
        log.info("community plugin: a line goes to your Twitch chat (%s)", who)  # no words

        def send_chat(channel: str, line: str) -> None:  # (a failure is said by twitch_call)
            twitch_auth.send_chat(channel, line)
            log.info("community plugin: the line from %s was sent", who)

        twitch_call(send_chat, login, text)


def say_on(platform: str, text: str) -> None:
    """The plugin's line in the chat the viewer is in: say() on Twitch, the chat bot's path on Kick."""
    if platform != "kick":
        say(text)
    elif text:
        from sprigcast import chat_bot

        chat_bot.say(text, ("kick",), what="plugin")


def tell(places, text: str, what: str = "a plugin's line") -> None:
    """A line no viewer asked for, on these places (Twitch, Kick): only where you're still live."""
    from sprigcast import chat_extras

    for place in chat_extras.still_live(places, what) if text else ():
        say_on(place, text)


def viewer_key(event) -> str:
    """Who a board counts: a Twitch viewer's bare id, as boards always kept it; a Kick one's behind "kick:", since
    the two places hand out the same numbers to different people."""
    uid = str(getattr(event, "user_id", "") or "")
    return f"kick:{uid or str(event.user).lower()}" if event.platform == "kick" else uid


def viewer_of(key: str) -> tuple[str, str]:
    """viewer_key turned back: (platform, id)."""
    key = str(key or "")
    return ("kick", key[5:]) if key.startswith("kick:") else ("twitch", key)


def redeemed(event, *rewards):
    """The one of these rewards this event redeems, on its own platform, or None."""
    if event.kind != "redeem" or not event.reward_id:
        return None
    return next((r for r in rewards if r.id and r.id == event.reward_id
                 and getattr(r, "platform", "twitch") == event.platform), None)


class NewStream:
    """A new stream, heard once. Twitch says when one starts; Kick doesn't, so with a Kick reward picked SprigCast's
    own going live counts, once WAIT_S pass without Twitch's word."""

    WAIT_S = 60.0

    def __init__(self):
        self.said = -1e9  # when Twitch last said so (time.monotonic())
        self.seen: float | None = None  # the stream (when it went live) look() has judged
        self.ours: float | None = None  # and one look() started itself

    def twitch(self, now: float | None = None) -> bool:
        """Twitch says a stream started: False when look() already counted this one."""
        now = time.monotonic() if now is None else now
        self.said = now
        return self.ours is None or now - self.ours > 600

    def look(self, now: float | None = None) -> bool:
        from sprigcast.plugin_hooks import live_for_viewers

        since = live_for_viewers()
        now = time.monotonic() if now is None else now
        if since is None or since == self.seen or now - since < self.WAIT_S:
            return False
        self.seen = since
        if self.said >= since - self.WAIT_S:
            return False
        self.ours = since
        return True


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


_GIVEN_BACK: dict[str, None] = {}  # redemptions whose points went back, the newest last


def _given_back(redemption_id: str) -> None:
    _GIVEN_BACK[str(redemption_id)] = None
    while len(_GIVEN_BACK) > 500:
        _GIVEN_BACK.pop(next(iter(_GIVEN_BACK)))


def given_back(event) -> bool:
    """Did this redemption's plugin turn it down (a second Roll Call today, a First Five place that's taken)? Alerts
    asks once for each redeem at the head of its queue and drops it when so, which the log says (Dew, build 15)."""
    ref = str(getattr(event, "ref", "") or "")
    if ref not in _GIVEN_BACK:
        return False
    log.info("rewards: a redeem of %s was given back by its plugin; Alerts leaves out its card",
             getattr(event, "reward_id", "") or "a reward")
    return True


def of_a_plugin(event) -> bool:
    """Is this a redemption of a reward one of SprigCast's plugins runs?"""
    rid = str(getattr(event, "reward_id", "") or "")
    return bool(rid) and any(r.id == rid for r in list(_REWARDS))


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
        self._old: str | None = None  # the id of the reward this plugin made before, once read
        self._old_for = ""  # the Twitch account _old was read for
        self.manages_on = False  # its plugin turns it on and off itself (First Five, Critter Catch's jars)
        self.wanted = ""  # the pick last given to ensure(), also while the account's reward list isn't read yet
        _REWARDS.append(self)

    def ensure(self, title: str | None = None, cost: int | None = None, also: tuple[str, ...] = (),
               picked: str | None = None, set_cost: bool = False) -> None:
        """Use the reward the streamer picked for this plugin (user 2026-12-08: plugins never make their own rewards;
        you make them in Tools > Rewards and pick one from a drop-down). picked: its id, "" for none, None when the
        plugin's setting was never set (an older setup: the reward this plugin made before stays picked). A title or
        the plugin changes later still goes to Twitch. A cost goes to Twitch only with set_cost (Fan Crown's price
        after a claim): (user 2026-12-27) "dont allow plugins to set the reward cost for channel redemption... since
        when you make it you have to set the cost... only allow it to select the correct reward"."""
        del also
        title, cost = title or self.title, cost or self.cost
        picked = (self.id or self._made_before()) if picked is None else str(picked or "")
        self.wanted = picked
        picked = _this_accounts(self.key, picked)
        if picked != self.id:
            self.id, self._asked, self._cost_given = picked, title, cost
            self.live_cost = _picked_cost("twitch", picked)
            # its key names the plugin ("critter_catch"), never the reward (Dew, build 16: 114 lines naming nothing)
            log.info("community: %s's reward %s", self.key, "picked" if picked else "unpicked")
            return
        if not self.id:
            return
        if self._asked and title != self._asked:  # the plugin's title changed: on Twitch too
            self._asked = title
            self.change(title=title)
        if set_cost and self._cost_given is not None and cost != self._cost_given:
            self.change(cost=cost)

    def _made_before(self) -> str:
        """The id of the reward this plugin made before rewards were picked (plugins-data/reward-ids.json)."""
        account = _account()
        if self._old is None or self._old_for != account:  # (per Twitch account)
            self._old, self._old_for = str(_remembered(self.key).get("id", "") or ""), account
        return self._old

    def settle(self, redemption_id: str, keep: bool) -> None:
        from sprigcast.output import twitch_auth

        if self.id and redemption_id:
            if not keep:
                _given_back(redemption_id)
            twitch_call(twitch_auth.settle, self.id, redemption_id, keep)

    def change(self, title: str | None = None, cost: int | None = None, paused: bool | None = None,
               enabled: bool | None = None) -> None:
        if self.id:
            if cost is not None:  # (Fan Crown's price after a claim) the cost ensure() compares against
                self._cost_given = self.live_cost = cost
            args = (self.id, None if title is None else title[:45], cost, paused)
            twitch_call(self.change_reward, *(args if enabled is None else (*args, enabled)))

    def change_reward(self, reward_id: str, *args) -> None:
        """change_reward on a helper thread. A reward Twitch no longer has (deleted there) is said once, by name,
        and not tried again until another is picked (Dew, build 16: 23 tries at rewards Twitch said don't exist)."""
        from sprigcast.output import twitch_auth

        try:
            twitch_auth.change_reward(reward_id, *args)
        except twitch_auth.NotFound:
            gone_reward(reward_id, self.title)
            if self.id == reward_id:
                self.id = ""


_REDEEMED: set[tuple[str, str]] = set()  # (account, reward id) redeemed there this run: it's that account's for sure
_READING: set[str] = set()  # Twitch accounts whose reward list is being read now
_UNREADABLE: set[str] = set()  # accounts whose list couldn't be read this run: their picks are used as before
_ASKED_AT: dict[str, float] = {}  # account -> when its list was last read again for a reward it didn't have


def on_this_account(reward_id: str) -> bool:
    """Whether the signed-in Twitch account has this reward (user 2026-12-16: rewards are per account; signed in as
    another account, the first one's rewards aren't used, and they come back when it signs in again). Signed out:
    no. The account's list not read yet: not for now (it is read once, on a helper thread)."""
    from sprigcast import rewards

    account = _account()
    if not reward_id or not account:
        return False
    if (account, reward_id) in _REDEEMED:
        return True
    if account in _UNREADABLE:
        return True  # no list to go by (a missing permission, Twitch unreachable): Twitch says if it's not there
    listed = rewards.LAST_FOR.get("twitch") == account
    if listed and any(r.id == reward_id for r in rewards.LAST.get("twitch", [])):
        return True
    now = time.monotonic()
    if account not in _READING and (not listed or now - _ASKED_AT.get(account, -1e9) > RELIST_S):
        _READING.add(account)
        _ASKED_AT[account] = now

        def read() -> None:
            try:
                rewards.list_rewards("twitch")
            except Exception as exc:  # noqa: BLE001
                _UNREADABLE.add(account)
                log.info("community: the Twitch rewards couldn't be read (%s); picked rewards are used as they are",
                         exc)
            finally:
                _READING.discard(account)

        twitch_call(read)
    return False


# Boards per Twitch account (user 2026-12-16 "yes": like rewards and Chat Bot points) ------------------------------

def legacy_owner() -> str:
    """The Twitch login today's (pre-accounts) plugin files belong to: the account with the most rewards in
    plugins-data/reward-ids.json (only that account's rewards are there), "" when it holds none."""
    data = load_json(_ids_file())
    owners = [(len(v), k) for k, v in data.items() if k and k != "kick" and isinstance(v, dict) and v]
    return max(owners)[1] if owners else ""


def account_file(name: str) -> Path | None:
    """plugins-data/accounts/twitch-<login>/<name> for the Twitch account signed in now, or kick-<name>/<name> with
    only Kick signed in (Kick rewards count there too); None signed out (the board
    is paused: nothing read or written, nothing deleted). The old plugins-data/<name> moves to the account it
    belongs to (legacy_owner, else the first account signed in), kept beside as <name>.before-accounts."""
    base = data_file(name)
    account = _account().strip().lower()
    place, who = ("twitch", account) if account else ("kick", _kick_account())
    if base is None or not who:
        return None
    safe = "".join(c for c in who if c.isalnum() or c in "_-") or "account"
    path = base.parent / "accounts" / f"{place}-{safe}" / name
    try:
        if account and base.exists() and not path.exists() and (legacy_owner().lower() or account) == account:
            with _SAVING:
                path.parent.mkdir(parents=True, exist_ok=True)
                raw = base.read_bytes()
                path.write_bytes(raw)
                base.with_name(name + ".before-accounts").write_bytes(raw)
                base.unlink()
            log.info("community: a plugin board moved to its Twitch account's folder (backup kept)")
    except OSError as exc:
        log.info("community: a plugin board couldn't move to its account's folder (%s)", exc)
    return path


_BOARDS: list[tuple[str, Any, Callable[[Any, Path | None], None]]] = []  # (file name, object, reload(obj, path))
_BOARDS_FOR = [""]  # the Twitch account the boards were loaded for


def board(name: str, obj: Any, reload: Callable[[Any, Path | None], None]) -> Any:
    """A plugin's board object (made with its account's file), loaded again by reload(obj, path) when the signed-in
    Twitch account changes (follow_accounts, on the window thread)."""
    _BOARDS.append((name, obj, reload))
    return obj


def follow_accounts() -> None:
    """Once a second on the window thread: another Twitch account signed in (or signed out), every board loads that
    account's file (signed out: an empty, paused board). Each saved after every change, so nothing is lost."""
    account = _account().strip().lower() or (f"kick:{_kick_account()}" if _kick_account() else "")
    if account == _BOARDS_FOR[0]:
        return
    _BOARDS_FOR[0] = account
    for name, obj, reload in list(_BOARDS):
        try:
            reload(obj, account_file(name))
        except Exception:  # noqa: BLE001
            log.info("community: a plugin board didn't load for the account", exc_info=True)
    log.info("community: plugin boards follow the account now %s", "signed in" if account else "(signed out)")


# A plugin's data: its leaderboard, and Back Up, Restore and Clear (user 2026-12-27) ----------------------------------
# "these should have a leaderboard within the plugin option to track the leader and also the option to reset each
# month or not"; "all data should have a backup or clear option". One piece for every plugin that keeps counts.

BACKUPS_KEPT = 10  # copies of one board kept for each Twitch account; the oldest goes when an 11th is made


class Leaderboard:
    """What a plugin's settings show as its leaderboard and data controls (app/plugin_steps.py draws it).

    step: the step it heads. columns: the names after # and Viewer ("Points", "Captures"). rows(): best first,
    (viewer, value, value...) as words. winners(): past months, (month, viewer, value) newest first, or None.
    reset_now(): the month's scores start again now (by hand), or None. files: the board files (community.board
    names) that Back Up, Restore and Clear work on."""

    def __init__(self, step: str, columns: tuple[str, ...], rows: Callable[[], list[tuple]],
                 winners: Callable[[], list[tuple]] | None = None, reset_now: Callable[[], None] | None = None,
                 files: tuple[str, ...] = (), first: str = "Viewer", clear: Callable[[], None] | None = None,
                 clear_asks: str = ""):
        self.step, self.columns, self.rows, self.winners = step, tuple(columns), rows, winners
        self.reset_now, self.files, self.first = reset_now, tuple(files), first  # first: the name column's head
        # (Violet) clear(): what Clear Data empties when a file holds more than the board (Critter Catch's journals
        # stay); None: every file in `files` is emptied. Back Up and Restore always copy the whole files
        self.clear = clear
        self.clear_asks = clear_asks  # what Clear Data asks first, when some of it stays ("" the usual question)


def _backup_dir(name: str) -> Path | None:
    """plugins-data/backups/twitch-<login>/<board> for the account signed in now (None signed out)."""
    path = account_file(name)
    if path is None:
        return None
    return path.parent.parent.parent / "backups" / path.parent.name / Path(name).stem


def backups(name: str) -> list[Path]:
    """This board's backups for the account signed in now, newest first."""
    folder = _backup_dir(name)
    if folder is None or not folder.is_dir():
        return []
    return sorted(folder.glob("*.json"), key=lambda f: f.name, reverse=True)


def back_up(name: str, now: float | None = None) -> Path | None:
    """A copy of the board as saved now (None: nothing saved yet, or signed out). The 10 newest are kept."""
    finish_saves()
    path, folder = account_file(name), _backup_dir(name)
    if path is None or folder is None or not path.exists():
        return None
    stamp = datetime.fromtimestamp(time.time() if now is None else now).strftime("%Y-%m-%d %H-%M-%S")
    with _SAVING:
        folder.mkdir(parents=True, exist_ok=True)
        copy = folder / f"{stamp}.json"
        n = 2
        while copy.exists():
            copy = folder / f"{stamp} ({n}).json"
            n += 1
        part = copy.with_suffix(".part")  # (Root) written whole, then swapped in: a crash never leaves half a copy
        part.write_bytes(path.read_bytes())
        part.replace(copy)
    for old in backups(name)[BACKUPS_KEPT:]:
        try:
            old.unlink()
        except OSError:
            pass
    log.info("community: %s backed up (%d kept)", name, min(len(backups(name)), BACKUPS_KEPT))
    return copy


def _reload(name: str) -> None:
    for board_name, obj, reload in list(_BOARDS):
        if board_name == name:
            reload(obj, account_file(name))


def restore(name: str, backup: Path) -> bool:
    """The board as it was in this backup. What it holds now is backed up first, so a restore can be undone."""
    path = account_file(name)
    if path is None or not Path(backup).exists():
        return False
    back_up(name)
    raw = Path(backup).read_bytes()
    try:
        if not isinstance(json.loads(raw.decode("utf-8")), dict):
            return False
    except ValueError:
        return False
    with _SAVING:
        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_suffix(".restoring")
        part.write_bytes(raw)
        part.replace(path)
    _reload(name)
    log.info("community: %s restored from a backup", name)
    return True


def clear_data(board: "Leaderboard") -> bool:
    """Clear Data for a plugin: its files backed up first, then its own clear() or every file emptied."""
    if board.clear is None:
        return all([clear(name) for name in board.files]) if board.files else False
    for name in board.files:
        back_up(name)
    board.clear()
    log.info("community: a plugin's board was cleared (its files backed up)")
    return True


def clear(name: str) -> bool:
    """The board emptied, after a backup of it (so Clear can be undone with Restore)."""
    path = account_file(name)
    if path is None:
        return False
    back_up(name)
    with _SAVING:
        try:
            path.unlink()
        except FileNotFoundError:
            pass
    _reload(name)
    log.info("community: %s cleared", name)
    return True


_PICKS_BY_ACCOUNT: dict | None = None  # plugins-data/reward-picks.json: {Twitch login: {plugin reward key: id}}


def _picks_file() -> Path | None:
    return data_file("reward-picks.json")


def _this_accounts(key: str, picked: str) -> str:
    """The reward a plugin uses with the Twitch account signed in now (user 2026-12-16: rewards are per account).
    A pick the account has is remembered for it; one it doesn't have (picked while another account was signed in)
    gives way to this account's own pick from before, so signing in again brings its rewards back as they were.
    Signed out, or nothing of this account's: none."""
    global _PICKS_BY_ACCOUNT
    account = _account()
    if not account:
        return ""
    if _PICKS_BY_ACCOUNT is None:
        _PICKS_BY_ACCOUNT = load_json(_picks_file())
    mine = _PICKS_BY_ACCOUNT.get(account)
    mine = mine if isinstance(mine, dict) else {}
    if picked and not is_gone(picked) and on_this_account(picked):
        chosen = picked
    elif picked:
        back = str(mine.get(key) or "")
        return back if back and not is_gone(back) and on_this_account(back) else ""
    else:
        chosen = ""  # None picked with this account signed in: forgotten for it too
    if str(mine.get(key) or "") != chosen:
        with _SAVING:
            if chosen:
                mine[key] = chosen
            else:
                mine.pop(key, None)
            _PICKS_BY_ACCOUNT[account] = mine
            save_json(_picks_file(), _PICKS_BY_ACCOUNT)
    return chosen


RELIST_S = 60.0  # a picked reward the account's list doesn't have: the list is read again at most this often

GONE: set[tuple[str, str]] = set()  # (account, reward id) Twitch said that account doesn't have: not asked again


def is_gone(reward_id: str) -> bool:
    return (_account(), reward_id) in GONE


def gone_reward(reward_id: str, title: str = "") -> None:
    """A picked reward Twitch no longer has: said once (by its name) and left alone from now on."""
    if is_gone(reward_id):
        return
    GONE.add((_account(), reward_id))
    from sprigcast import rewards

    listed = next((r for r in rewards.LAST.get("twitch", []) if r.id == reward_id), None)
    title = str(getattr(listed, "title", "") or title)  # its name on Twitch when last read, else the plugin's
    log.warning('community: the signed-in Twitch account has no reward "%s" (another account\'s, or deleted on '
                "Twitch), so SprigCast leaves it alone. Pick or make one in Tools › Chat › Rewards and the plugin's settings.",
                title[:45] or "a reward")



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
        self._old: str | None = None
        self.live_cost: int | None = None  # as OwnReward's
        self.manages_on = False  # as OwnReward's
        _REWARDS.append(self)

    def ensure(self, title: str | None = None, cost: int | None = None, picked: str | None = None,
               set_cost: bool = False) -> None:
        """OwnReward.ensure for Kick: use the picked reward (None: the one this plugin made before), never make one;
        a cost goes to Kick only with set_cost (user 2026-12-27, see OwnReward.ensure)."""
        title, cost = (title or self.title)[:50], cost or self.cost
        if picked is None:
            if self._old is None:
                self._old = str(_remembered(self.key, account="kick").get("id", "") or "")
            picked = self.id or self._old
        picked = str(picked or "")
        if picked != self.id:
            self.id, self._asked, self._cost_given = picked, title, cost
            self.live_cost = _picked_cost("kick", picked)
            return
        renamed = bool(self._asked and title != self._asked)
        repriced = set_cost and self._cost_given is not None and cost != self._cost_given
        if self.id and (renamed or repriced):
            self._asked = title
            if repriced:
                self._cost_given = cost
            self.change(title=title if renamed else None, cost=cost if repriced else None)

    def settle(self, redemption_id: str, keep: bool) -> None:
        from sprigcast import rewards

        if self.id and redemption_id:
            if not keep:
                _given_back(redemption_id)
            twitch_call(rewards.kick_settle, [redemption_id], keep)

    def change(self, title: str | None = None, cost: int | None = None, paused: bool | None = None,
               enabled: bool | None = None) -> None:
        from sprigcast import rewards

        if not self.id:
            return
        if cost is not None:  # the cost ensure() compares against, as OwnReward's
            self._cost_given = self.live_cost = cost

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


_LISTED: set[str] = set()  # platforms whose reward list was asked for this run (for the drop-downs)


def _picked_cost(platform: str, reward_id: str) -> int | None:
    from sprigcast import rewards

    if not reward_id:
        return None
    found = next((r for r in rewards.LAST.get(platform, []) if r.id == reward_id), None)
    if found is not None:
        return int(found.cost)
    if platform == "twitch":
        from sprigcast.output import twitch_auth

        return twitch_auth.COSTS.get(reward_id)
    return None


def reward_choices(platform: str = "twitch") -> list[tuple[str, str]]:
    """A plugin's reward drop-down: [("", "None"), (id, title)...] with the rewards SprigCast can handle on that
    place (the ones made in Tools > Rewards, and those plugins made before). Cheap: the list last read; the first
    time this run it is also read again on a helper thread, so the next look has any made since."""
    from sprigcast import rewards

    if platform not in _LISTED:
        _LISTED.add(platform)

        def read():
            try:
                rewards.list_rewards(platform)
            except rewards.RewardError as exc:  # not signed in, or Kick rewards off
                log.debug("community: rewards not listed (%s)", exc)

        twitch_call(read)
    out = {r.id: r.title for r in rewards.LAST.get(platform, []) if r.ours and r.id}
    account = "kick" if platform == "kick" else _account()
    for held in load_json(_ids_file()).get(account, {}).values() if platform in ("twitch", "kick") else ():
        if isinstance(held, dict) and held.get("id") and held["id"] not in out and not rewards.LAST.get(platform):
            out[str(held["id"])] = str(held.get("title") or "Reward")
    return [("", "None"), *sorted(out.items(), key=lambda item: item[1].lower())]


def twitch_reward_choices() -> list[tuple[str, str]]:
    return reward_choices("twitch")


def picked_reward(settings: dict, key: str, reward) -> str:
    """What a reward drop-down shows as picked: the setting, or (never set) the reward this plugin uses now."""
    value = settings.get(key)
    return reward.id if value is None else str(value or "")


def kick_reward_ids() -> set[str]:
    """The ids of the Kick rewards SprigCast's plugins made (empty: nothing to look for)."""
    return {r.id for r in list(_REWARDS) if getattr(r, "platform", "twitch") == "kick" and r.id}


_KICK_ALL: set[str] = set()  # plugins that want every Kick redemption, not just their own reward's


def hear_kick_redeems(who: str, on: bool) -> None:
    """A plugin that plays on any Kick reward (Alerts, Text to Speech by a reward's name) asks for all of them."""
    (_KICK_ALL.add if on else _KICK_ALL.discard)(who)


def hears_all_kick() -> bool:
    return bool(_KICK_ALL)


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


def ignored_event(event) -> bool:
    """Is this alert or redemption by an account on the Ignore List (sprigcast/ignored.py)? Never raises."""
    try:
        from sprigcast import ignored

        return ignored.is_ignored(str(getattr(event, "platform", "") or ""), str(getattr(event, "user", "") or ""),
                                  str(getattr(event, "user_id", "") or ""))
    except Exception:  # noqa: BLE001
        log.debug("ignore list: an event couldn't be checked", exc_info=True)
        return False


def gated(event, group: str, reward: "OwnReward") -> str:
    """gate(), with a "too fast" redemption refunded: "" means go on, else what to return. A redemption by an
    account on the Ignore List is "ignored", refunded too (user 2026-12-08: no First Five spot, no check-in...)."""
    if not getattr(event, "test", False) and ignored_event(event):
        reward.settle(getattr(event, "ref", ""), False)
        return "ignored"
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
# own) can't say how long it plays, so it holds the stage for the waiting plugin's "Wait for Other Apps' Rewards" seconds.
# Queues (user 2026-12-08, from Streamer.bot's): each redemption plugin picks a queue, or None. A Blocking queue shows
# one redemption at a time, in turn; one that isn't lets them overlap; a Paused one holds everything in it. The
# Redemptions queue is always there (Blocking). Critter Catch and other things that aren't redemptions use None, so
# they never wait. Queues are kept in plugins-data/queues.json; what is on screen lives only in memory.
QUEUE_KEY = "queue"
MAIN_QUEUE = "Redemptions"
NO_QUEUE = ""  # None: never waits, never holds anyone up
QUEUE_FILE = "queues.json"
_QUEUES: dict[str, dict] = {}  # name -> {"blocking": bool, "paused": bool}, in order made
_HOLDS: dict[str, dict] = {}  # queue -> {"who", "until"}: the redemption on screen in it
_WAITING: dict[str, set] = {}  # queue -> plugins waiting in it (for the counts)
_DONE: dict[str, int] = {}  # queue -> redemptions shown this session
_BOOKED: dict[str, list[tuple[float, float, str]]] = {}  # queue -> booked turns (start, end, who): who is on now
_OTHER_AT = [-1e9]  # when a reward SprigCast didn't make was last redeemed (time.monotonic())
_REWARDS: list = []  # every OwnReward: their ids are SprigCast's own


def managed_by_plugin(platform: str, reward_id: str) -> bool:
    """A plugin turns this reward on and off itself (Tools → Rewards → Show In leaves it to the plugin)."""
    return bool(reward_id) and any(r.manages_on and r.id == reward_id and getattr(r, "platform", "twitch") == platform
                                   for r in _REWARDS)
WAIT_KEYS = (QUEUE_KEY, "other_redeem_wait")  # the settings each waiting plugin has
WAIT_DEFAULTS = {QUEUE_KEY: MAIN_QUEUE, "other_redeem_wait": 10}
WAIT_RANGES = {"other_redeem_wait": (0, 120, 1, "s")}
# (Petal 12-31) "Queue: Redemptions" and "Wait After Other Redeems" didn't say what they do
WAIT_LABELS = {QUEUE_KEY: "Redeem Queue", "other_redeem_wait": "Wait for Other Apps' Rewards"}


def _queues_file() -> Path | None:
    return data_file(QUEUE_FILE)


def _load_queues() -> None:
    if _QUEUES:
        return
    saved = load_json(_queues_file()).get("queues") or []
    _QUEUES[MAIN_QUEUE] = {"blocking": True, "paused": False}
    for row in saved if isinstance(saved, list) else []:
        name = str((row or {}).get("name") or "").strip()[:40]
        if name:
            _QUEUES[name] = {"blocking": bool(row.get("blocking", True)), "paused": bool(row.get("paused", False))}


def _save_queues() -> None:
    save_json(_queues_file(), {"queues": [{"name": n, **q} for n, q in _QUEUES.items()]})


def queues() -> list[dict[str, Any]]:
    """Every queue for the window: name, blocking, paused, on (who is on screen, ""), waiting (how many), done."""
    _load_queues()
    now = time.monotonic()
    out = []
    for name, q in _QUEUES.items():
        # The turn on screen now, not the last one booked (Dew, 0.6 build 4: Fan Crown read "on" while it waited
        # behind Roll Call).
        on = next((who for start, end, who in _BOOKED.get(name, ()) if start <= now < end), "")
        out.append({"name": name, "blocking": q["blocking"], "paused": q["paused"], "on": on,
                    "waiting": len(_WAITING.get(name, ())), "done": _DONE.get(name, 0),
                    "built_in": name == MAIN_QUEUE})
    return out


def queue_choices() -> list[tuple[str, str]]:
    """A plugin's Queue picker: every queue, then None."""
    _load_queues()
    return [(name, name) for name in _QUEUES] + [(NO_QUEUE, "None")]


def add_queue(name: str, blocking: bool = True) -> None:
    """A new queue. Raises ValueError (worded for the window) for an empty or used name."""
    _load_queues()
    name = str(name or "").strip()[:40]
    if not name:
        raise ValueError("Give the queue a name.")
    if name.lower() in (n.lower() for n in _QUEUES) or name.lower() == "none":
        raise ValueError(f"There's already a queue called {name}.")
    _QUEUES[name] = {"blocking": bool(blocking), "paused": False}
    _save_queues()
    log.info("queues: one added (%s)", "blocking" if blocking else "not blocking")


def remove_queue(name: str) -> None:
    """Remove a queue (not Redemptions): plugins that picked it use Redemptions."""
    _load_queues()
    if name == MAIN_QUEUE:
        raise ValueError("The Redemptions queue stays.")
    if _QUEUES.pop(name, None) is not None:
        _HOLDS.pop(name, None)
        _WAITING.pop(name, None)
        _save_queues()


def set_queue(name: str, blocking: bool | None = None, paused: bool | None = None) -> None:
    _load_queues()
    q = _QUEUES.get(name)
    if q is None:
        raise ValueError(f"There's no queue called {name}.")
    if blocking is not None:
        q["blocking"] = bool(blocking)
    if paused is not None:
        q["paused"] = bool(paused)
        log.info("queues: one %s", "paused" if paused else "resumed")
    _save_queues()


def pause_all(paused: bool) -> None:
    _load_queues()
    for q in _QUEUES.values():
        q["paused"] = bool(paused)
    _save_queues()
    log.info("queues: all %s", "paused" if paused else "resumed")


def queue_of(settings: dict[str, Any]) -> str:
    """The queue a plugin's settings pick: Redemptions for one that hasn't picked (or picked one since removed);
    None for "" and for the old Wait for Other Redeems switch turned off."""
    _load_queues()
    if QUEUE_KEY not in settings:
        return MAIN_QUEUE if settings.get("wait_for_redeems", True) else NO_QUEUE
    name = str(settings.get(QUEUE_KEY) or "")
    return name if not name or name in _QUEUES else MAIN_QUEUE


def stage_busy(who: str, settings: dict[str, Any], now: float | None = None) -> bool:
    """True while `who` should wait in its queue: the queue is paused; or it's Blocking and another plugin's
    redemption is on screen in it, or a reward SprigCast didn't make was redeemed less than Wait for Other Apps' Rewards
    seconds ago. None never waits."""
    name = queue_of(settings)
    if not name:
        return False
    q = _QUEUES[name]
    now = time.monotonic() if now is None else now
    hold = _HOLDS.get(name) or {}
    busy = q["paused"] or (q["blocking"] and (
        (hold.get("who") and hold["who"] != who and now < hold.get("until", 0.0) + TURN_GAP_S)
        or now - _OTHER_AT[0] < number(settings, "other_redeem_wait", 10, 0, 120)))
    waiting = _WAITING.setdefault(name, set())
    if busy:
        waiting.add(who)
    else:
        waiting.discard(who)
    return bool(busy)


def stage_hold(who: str, seconds: float, now: float | None = None, settings: dict[str, Any] | None = None) -> None:
    """`who` is showing or saying a redemption for about `seconds`: the others in its queue wait (settings: the
    plugin's, for its queue; none given: Redemptions)."""
    name = queue_of(settings) if settings is not None else MAIN_QUEUE
    if not name:
        return
    now = time.monotonic() if now is None else now
    log.info("redemption on screen: %s for %.0f s (queue %s)", who, max(0.0, seconds),
             "Redemptions" if name == MAIN_QUEUE else "of your own")
    hold = _HOLDS.setdefault(name, {"who": "", "until": 0.0})
    hold.update(who=who, until=max(hold["until"] if hold["who"] == who else now, now + max(0.0, seconds)))
    _BOOKED[name] = [b for b in _BOOKED.get(name, ()) if b[1] > now and b[2] != who][-20:] + [(now, hold["until"], who)]
    _WAITING.setdefault(name, set()).discard(who)
    _DONE[name] = _DONE.get(name, 0) + 1


TURN_GAP_S = 2.0  # (user 2026-12-08: redeems "do not overlap or trigger the same time") a breath between two in turn


def take_turn(who: str, seconds: float, settings: dict[str, Any] | None = None,
              now: float | None = None, simulated: bool = False) -> tuple[float, float]:
    """A redemption card's turn on screen in its queue: (start, end) in time.monotonic(). In a Blocking queue it
    starts TURN_GAP_S after whatever is on screen or booked there ends (another plugin's, or this one's own last
    card), and after a reward SprigCast didn't make has had its Wait for Other Apps' Rewards; the queue is then held
    until it ends. None, or a queue that isn't Blocking: now. The claim itself (points, chat, board) happens at once;
    only the card waits. Hide, Chat Only has no card: no turn, and nobody waits for it. simulated: a Simulate press (Trial), booked like a real one so streamers can watch the queue
    work (Dew, 0.6 build 3: Roll Call and Fan Crown simulated together overlapped), but not counted as shown."""
    name = queue_of(settings) if settings is not None else MAIN_QUEUE
    now = time.monotonic() if now is None else now
    seconds = max(0.0, float(seconds))
    from sprigcast.core import showing  # here: numpy comes with it, and the phone's critter pack reads this file

    if settings is not None and showing.chat_only(settings):
        # (user's live 2026-12-31) a chat-only Roll Call held the line 20 s for a card nobody saw
        log.info("%s in chat only: %s, no turn on screen", "simulated redemption" if simulated else "redemption", who)
        return now, now
    if not name:
        return now, now + seconds
    q = _QUEUES[name]
    start = now
    if q["blocking"]:
        hold = _HOLDS.get(name) or {}
        if hold.get("who") and hold.get("until", 0.0) + TURN_GAP_S > now:
            start = hold["until"] + TURN_GAP_S
        other = number(settings or {}, "other_redeem_wait", 10, 0, 120)
        start = max(start, _OTHER_AT[0] + other if _OTHER_AT[0] + other > now else now)
    hold = _HOLDS.setdefault(name, {"who": "", "until": 0.0})
    hold.update(who=who, until=start + seconds)
    _BOOKED[name] = [b for b in _BOOKED.get(name, ()) if b[1] > now][-20:] + [(start, start + seconds, who)]
    if not simulated:
        _WAITING.setdefault(name, set()).discard(who)
        _DONE[name] = _DONE.get(name, 0) + 1
    log.info("%s on screen: %s for %.0f s in %.0f s (queue %s)", "simulated redemption" if simulated else "redemption",
             who, seconds, start - now, "Redemptions" if name == MAIN_QUEUE else "of your own")
    return start, start + seconds


class Turns:
    """A card plugin's booked turns on screen (take_turn): on() while one of them is now."""

    def __init__(self):
        self.windows: list[tuple[float, float]] = []

    def add(self, window: tuple[float, float]) -> None:
        now = time.monotonic()
        self.windows = [w for w in self.windows if w[1] > now][-20:] + [window]

    def on(self, now: float | None = None) -> bool:
        now = time.monotonic() if now is None else now
        return any(start <= now < end for start, end in self.windows)

    def clear(self) -> None:
        self.windows.clear()


def stage_free(who: str) -> None:
    for hold in _HOLDS.values():
        if hold.get("who") == who:
            hold.update(who="", until=0.0)
    now = time.monotonic()
    for name, booked in _BOOKED.items():  # its turn on screen ends now (later booked ones stay)
        _BOOKED[name] = [b for b in booked if not (b[2] == who and b[0] <= now < b[1])]


def stage_clear() -> None:
    """Tests: no queue holds anyone, and only Redemptions exists (read again from the file next time)."""
    _HOLDS.clear()
    _BOOKED.clear()
    _WAITING.clear()
    _DONE.clear()
    _QUEUES.clear()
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


# This stream's redemptions, for Tools → Rewards' This Session (newest last; who, which reward, when). Cleared when
# the stream ends (session_redeems sees a new stream start).
_SESSION_REDEEMS: deque = deque(maxlen=300)
_SESSION_REDEEMS_FOR = [None]  # the stream they were heard in (plugin_hooks.output_since("stream"))


def session_redeems(platform: str, reward_id: str) -> list[dict]:
    """Who redeemed this reward during the stream running now, newest first ([] while not live).
    Each: {"user", "at" (time.monotonic())}. A plain read: cheap, from the UI thread."""
    from sprigcast import plugin_hooks

    since = plugin_hooks.live_for_viewers()
    if since is None or _SESSION_REDEEMS_FOR[0] != since:
        return []
    return [{"user": e[2], "at": e[3]} for e in reversed(list(_SESSION_REDEEMS))
            if e[0] == platform and e[1] == reward_id and e[3] >= since]


def _keep_redeem(event) -> None:
    from sprigcast import plugin_hooks

    since = plugin_hooks.live_for_viewers()
    if since is None or getattr(event, "test", False):
        return  # offline (or a test from events.test): not part of a stream's session
    if _SESSION_REDEEMS_FOR[0] != since:  # a new stream: the last one's are gone
        _SESSION_REDEEMS.clear()
        _SESSION_REDEEMS_FOR[0] = since
    _SESSION_REDEEMS.append((str(event.platform), str(getattr(event, "reward_id", "") or ""),
                             str(getattr(event, "user", "") or ""),
                             float(getattr(event, "at", 0.0) or time.monotonic())))


def _heard_redeem(event) -> None:
    """Any channel point redemption: one of a reward SprigCast didn't make holds the stage for the waiting plugins."""
    if getattr(event, "kind", "") != "redeem" or getattr(event, "platform", "") not in ("twitch", "kick"):
        return
    _keep_redeem(event)
    rid = str(getattr(event, "reward_id", "") or "")
    if rid and event.platform == "twitch" and not is_gone(rid):  # just opened, the account's reward list not read
        for reward in list(_REWARDS):  # yet: a redeem of the picked reward is proof enough (plugins hear it after this)
            if not reward.id and getattr(reward, "wanted", "") == rid:
                _REDEEMED.add((_account(), rid))
                reward.id = rid
                log.info("community: a redeem came before the reward list was read; its plugin takes it")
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
    try:
        from sprigcast.control.native import ApiError, register_action

        def _paused(data: dict, paused: bool) -> dict:
            name = str((data or {}).get("queue") or "")
            try:
                pause_all(paused) if not name else set_queue(name, paused=paused)
            except ValueError as exc:
                raise ApiError("bad_request", str(exc)) from exc
            return {"queues": queues()}

        def _pause(_api, data: dict) -> dict:
            return _paused(data, True)

        def _resume(_api, data: dict) -> dict:
            return _paused(data, False)

        register_action("queue.pause", "Pause a queue by name (none given: every queue): its redemptions wait.",
                        {"queue": "string"}, _pause)
        register_action("queue.resume", "Resume a queue by name (none given: every queue).", {"queue": "string"},
                        _resume)
        register_action("queue.list", "Every queue: blocking, paused, what's on screen, how many wait.", {},
                        lambda _api, _data: {"queues": queues()})
    except Exception:  # noqa: BLE001
        log.debug("community: no queue actions", exc_info=True)
    _ignore_actions()


def _ignore_actions() -> None:
    """ignore.get / ignore.set / ignore.add / ignore.remove: the one Ignore List (sprigcast/ignored.py)."""
    try:
        from sprigcast import ignored
        from sprigcast.control.native import ApiError, register_action
    except Exception:  # noqa: BLE001
        log.debug("community: no ignore list actions", exc_info=True)
        return

    def _list() -> dict:
        data = ignored.load()
        return {"knownBots": data["known_bots"], "ownAccount": data["own_account"], "names": data["names"],
                "yourBots": [{"name": n, "place": p} for p, n in sorted(ignored.bot_names().items())]}

    def _set(_api, data: dict) -> dict:
        data = data or {}
        change: dict[str, Any] = {}
        if "knownBots" in data:
            change["known_bots"] = bool(data["knownBots"])
        if "ownAccount" in data:
            change["own_account"] = bool(data["ownAccount"])
        if "names" in data:
            if not isinstance(data["names"], list):
                raise ApiError("bad_request", "names is a list of {name, place} (or of names)")
            change["names"] = data["names"]
        ignored.save(change)
        return _list()

    def _one(data: dict, adding: bool) -> dict:
        name, place = str((data or {}).get("name") or ""), str((data or {}).get("place") or "").lower()
        if not ignored.clean(name):
            raise ApiError("bad_request", "name is a chat name")
        if place and place not in ignored.PLACES:
            raise ApiError("bad_request", "place is twitch, youtube or kick (none: every place)")
        (ignored.add if adding else ignored.remove)(name, place)
        return _list()

    register_action("ignore.get", "The Ignore List: known bots on or off, your own account on or off, the names "
                    "you added and your Chat Bot accounts (always ignored).", {}, lambda _api, _data: _list())
    register_action("ignore.set", "Change the Ignore List: knownBots, ownAccount, names (every name, replacing "
                    "the list). What isn't given stays.", {"knownBots": "boolean", "ownAccount": "boolean",
                                                          "names": "array"}, _set)
    register_action("ignore.add", "Add a name to the Ignore List (place: twitch, youtube or kick; none: every "
                    "place).", {"name": "string", "place": "string"}, lambda _api, data: _one(data, True))
    register_action("ignore.remove", "Take a name off the Ignore List (with the place it was added for).",
                    {"name": "string", "place": "string"}, lambda _api, data: _one(data, False))


_listen_redeems()


def _ids_file() -> Path | None:
    return data_file("reward-ids.json")


def _kick_account() -> str:
    from sprigcast.output import stream_details

    return stream_details.account("kick").strip().lower()


LOGIN_KEPT_S = 5.0
_LOGIN: tuple = (None, 0.0, "")  # (what it was read with, when, the login)


def _account() -> str:
    """The Twitch login signed in, read from the settings at most every LOGIN_KEPT_S, and at once after a sign-in or
    sign-out: every reward of every plugin asks each second on the window's thread, and one read held the window
    460 ms (user's live 2026-12-31, Streamer Punishments)."""
    global _LOGIN
    from sprigcast.output import twitch_auth

    by, now = (twitch_auth.remembered_login, twitch_auth.login_changes), time.monotonic()
    if _LOGIN[0] == by and now - _LOGIN[1] < LOGIN_KEPT_S:
        return _LOGIN[2]
    login = str(twitch_auth.remembered_login() or "")
    took = time.monotonic() - now
    if took > 0.1:
        log.info("rewards: reading the Twitch sign-in from the settings took %d ms", round(took * 1000))
    _LOGIN = (by, now, login)
    return login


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


def village() -> list[tuple[int, str, str]]:
    """The Village Critters as (number, name, picture name), read from their art (never by importing Critter Catch:
    that would run a second copy of the plugin beside the loaded one)."""
    if not _VILLAGE:
        try:
            rows = json.loads((Path(__file__).parent / "store" / "assets" / "critters" / "village.json").read_text("utf-8"))
            _VILLAGE.extend((int(r[0]), str(r[1]), str(r[1]).lower()) for r in rows)
        except (OSError, ValueError, IndexError):
            return []
    return _VILLAGE


_VILLAGE: list[tuple[int, str, str]] = []


def sample_art(name: str = "moplet") -> str:
    """A Village Critter's picture (store/assets/critters), the stand-in art of a plugin's Preview sample (a cover,
    an emote); "" when it isn't there."""
    path = Path(__file__).parent / "store" / "assets" / "critters" / f"{name.lower()}.webp"
    return str(path) if path.exists() else ""


class Trial:
    """A Simulate moment on a live leaf: the card's words shown for a few seconds, nothing else touched. Given `who`
    (a redemption card's plugin), it waits its turn in that card's queue like a real redemption (take_turn)."""

    def __init__(self):
        self.what = None
        self.start = self.until = 0.0

    def show(self, what, seconds: float, who: str = "", settings: dict[str, Any] | None = None) -> None:
        seconds = max(1.0, float(seconds))
        if who:
            self.start, self.until = take_turn(who, seconds, settings, simulated=True)
        else:
            self.start = time.monotonic()
            self.until = self.start + seconds
        self.what = what

    def now(self):
        at = time.monotonic()
        if self.what is not None and at >= self.until:
            self.what = None
        return self.what if at >= self.start else None
