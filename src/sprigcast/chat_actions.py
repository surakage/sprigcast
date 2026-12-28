"""What the Chat Bot's commands can DO besides answering (the user, 2026-12-13): !so gives the platform's own shoutout,
!clip and !marker use SprigCast's clip and marker, and one !timeout / !ban acts on Twitch, YouTube and Kick together.

Bramble's chat_bot.py calls ACTION_RUNNERS[action](message, args) on a worker after the command's reply: a runner
returns an extra line to say (or None), or raises ActionError worded for chat. Who may use each command is the
command's own Who (Mods for the mod tools). Everything goes as the account you signed in with, through each place's
official API. The log says what was done and where, never a name.

* shoutout: Twitch's /chat/shoutouts (moderator:manage:shoutouts; a sign-in from before it asks to connect again).
  Kick's and YouTube's APIs have no shoutout, so there the command's reply is the shoutout.
* clip / marker: the Control API's clip.save and stream.marker, on the window's thread.
* timeout / ban: <name> [seconds, default 600]: every place that name has chatted on while chat was read
  (chat/to_apps.seen), Twitch also by its name when it hasn't. Never your own channel's owner or a moderator.
"""

from __future__ import annotations

import logging
import threading
import urllib.parse
from collections.abc import Callable
from typing import Any

log = logging.getLogger(__name__)

TIMEOUT_S = 600
LONGEST_S = 1_209_600  # Twitch's longest timeout (two weeks); Kick's is a week and is capped there
WINDOW_WAIT_S = 10.0
PROTECTED = ("broadcaster", "owner", "moderator")


class ActionError(Exception):
    """Worded for chat: the bot says it."""


def _target(args: list[str], message: Any) -> str:
    name = str(args[0] if args else "").strip().lstrip("@")
    if not name:
        raise ActionError("Say who: the command, then their name.")
    if name.lower() == str(getattr(message, "user", "")).lower():
        raise ActionError("That's you.")
    return name


def _on_window(job: Callable[[], Any], timeout: float = WINDOW_WAIT_S) -> Any:
    """Run job on the window's thread and wait for its answer (the Control API lives there)."""
    from PySide6.QtCore import QCoreApplication, QThread, QTimer

    app = QCoreApplication.instance()
    if app is None or QThread.currentThread() is app.thread():
        return job()
    done = threading.Event()
    out: dict[str, Any] = {}

    def run():
        try:
            out["value"] = job()
        except Exception as exc:  # noqa: BLE001 (handed back to the worker)
            out["error"] = exc
        done.set()

    QTimer.singleShot(0, app, run)
    if not done.wait(timeout):
        raise ActionError("SprigCast was busy: try again in a moment.")
    if "error" in out:
        raise out["error"]
    return out.get("value")


def _api_run(name: str, data: dict[str, Any]) -> Any:
    from sprigcast import community

    def job():
        api = community.window_api()
        if api is None:
            raise ActionError("SprigCast isn't ready yet.")
        return api.run(name, data)

    try:
        return _on_window(job)
    except ActionError:
        raise
    except Exception as exc:  # noqa: BLE001 (an ApiError: its words are for people)
        raise ActionError(str(getattr(exc, "message", "") or exc) or "That didn't work.") from exc


# The runners ---------------------------------------------------------------------------------------------


def shoutout(message: Any, args: list[str]) -> str | None:
    if getattr(message, "platform", "") != "twitch":
        return None  # Kick and YouTube have no shoutout in their APIs: the command's own reply is the shoutout
    name = _target(args, message)
    from sprigcast.output import twitch_auth

    quote = urllib.parse.quote
    try:
        users = twitch_auth.helix_get(lambda uid: f"/users?login={quote(name.lower())}").get("data") or []
        if not users:
            raise ActionError(f"No Twitch channel called {name}.")
        to = str(users[0]["id"])
        twitch_auth.helix_send("POST", lambda uid: f"/chat/shoutouts?from_broadcaster_id={uid}&to_broadcaster_id="
                               f"{quote(to)}&moderator_id={uid}", None, scope=twitch_auth.SHOUTOUT_SCOPE)
    except twitch_auth.MissingScope as exc:
        raise ActionError("Shoutouts need Twitch connected again once (Settings › Going Live › Destinations).") from exc
    except twitch_auth.TwitchAuthError as exc:  # Twitch's own words: not live, once every 2 min, 1 h per channel
        raise ActionError(f"Twitch didn't send the shoutout: {exc}") from exc
    log.info("chat bot: shoutout sent on twitch")  # no names
    return None


def clip(message: Any, args: list[str]) -> str | None:
    del message, args
    out = _api_run("clip.save", {}) or {}
    if not out.get("clip"):
        raise ActionError("Clips are starting now: try again in a minute." if out.get("started")
                          else "The clip couldn't be saved.")
    log.info("chat bot: clip saved")
    return None


def marker(message: Any, args: list[str]) -> str | None:
    label = " ".join(str(a) for a in args).strip()[:140]
    if not label:
        label = f"Marked by {getattr(message, 'user', '')}".strip()
    _api_run("stream.marker", {"label": label})
    log.info("chat bot: marker set")
    return None


def _moderate(message: Any, args: list[str], action: str) -> str | None:
    from sprigcast.chat import automod, mod_log, moderation, to_apps

    name = _target(args, message)
    seconds = 0
    if action == "timeout":
        try:
            seconds = int(args[1]) if len(args) > 1 and str(args[1]).strip() else TIMEOUT_S
        except ValueError:
            seconds = TIMEOUT_S
        seconds = max(1, min(LONGEST_S, seconds))
    where = to_apps.seen(name)
    # A name never seen while chat was read is looked up on Twitch only when the command was asked on Twitch. Before,
    # Twitch was looked up whenever the name hadn't chatted there, so "!ban sam" for a Sam seen only on YouTube also
    # banned a different Twitch account called sam, whose badges nobody had seen.
    if not where and getattr(message, "platform", "") == "twitch":
        found = _twitch_id(name)
        if found:
            if _twitch_mod(found, name):
                raise ActionError(f"{name} is the channel's owner or a moderator.")
            where["twitch"] = (found, ())
    if not where:
        raise ActionError(f"SprigCast hasn't seen {name} in chat.")
    if any(set(badges) & set(PROTECTED) for _uid, badges in where.values()):
        raise ActionError(f"{name} is the channel's owner or a moderator.")
    done, failed = [], []
    for platform, (user_id, _badges) in where.items():
        channel = automod._channel(platform)
        if not channel:
            continue
        try:
            moderation.act(platform, channel, action, user_id=user_id, seconds=seconds)
            done.append(platform)
            mod_log.note(action, platform, by="mod", mod=str(getattr(message, "user", "")), user=name,
                         seconds=seconds if action == "timeout" else 0)
        except moderation.ModerationError as exc:
            failed.append(f"{platform.title()}: {exc}")
    log.info("chat bot: %s done on %s%s", action, ", ".join(done) or "no place",
             f" ({len(failed)} refused)" if failed else "")  # no names
    if not done:
        raise ActionError(failed[0] if failed else "SprigCast isn't reading that chat right now.")
    places = ", ".join(p.title() for p in done)
    if failed:
        return f"Done on {places}; {'; '.join(failed)}"
    return None


def _twitch_id(name: str) -> str:
    from sprigcast.output import twitch_auth

    try:
        users = twitch_auth.helix_get(lambda uid: f"/users?login={urllib.parse.quote(name.lower())}").get("data")
    except Exception:  # noqa: BLE001 (not signed in, or Twitch said no: the places seen still count)
        return ""
    return str((users or [{}])[0].get("id") or "")


def _twitch_mod(user_id: str, name: str) -> bool:
    """Whether a Twitch account found by name (not seen in chat, so no badges) is your channel or one of its
    moderators. Raises ActionError when Twitch can't say, so nobody is banned unchecked."""
    from sprigcast.output import twitch_auth

    own = str((twitch_auth._load() or {}).get("user_id") or "")  # the signed-in account: your own channel
    if own and user_id == own:
        return True
    try:
        return user_id in twitch_auth.moderator_ids()
    except twitch_auth.MissingScope as exc:
        raise ActionError(f"Connect Twitch again once (Settings › Going Live › Destinations) so {name} can be checked first.") from exc
    except Exception as exc:  # noqa: BLE001 (Twitch didn't answer: don't act on someone unchecked)
        raise ActionError(f"Twitch couldn't say whether {name} is a moderator: try again in a moment.") from exc


def timeout(message: Any, args: list[str]) -> str | None:
    return _moderate(message, args, "timeout")


def ban(message: Any, args: list[str]) -> str | None:
    return _moderate(message, args, "ban")


def sound(message: Any, args: list[str], target: str = "") -> str | None:
    """Also Does: play a sound (or any media leaf) by its name, from the start."""
    del message, args
    _api_run("media.play", {"media": target})
    log.info("chat bot: sound played")
    return None


def _later(seconds: float, job: Callable[[], None], what: str) -> None:
    """job after `seconds` on a timer thread (Go Back After); a failure is logged, never raised."""
    def run() -> None:
        try:
            job()
            log.info("chat bot: %s went back", what)
        except Exception as exc:  # noqa: BLE001 (the window closed, the bloom was removed...)
            log.info("chat bot: %s couldn't go back (%s)", what, exc)

    timer = threading.Timer(max(1.0, float(seconds)), run)
    timer.daemon = True
    timer.start()


def card(message: Any, args: list[str], target: str = "", back_s: int = 0) -> str | None:
    """Also Does: show a leaf (a card, a picture) by its name; back_s: hidden again after that many seconds."""
    del message, args
    _api_run("item.show", {"item": target})
    log.info("chat bot: card shown")
    if back_s:
        _later(back_s, lambda: _api_run("item.hide", {"item": target}), "card")
    return None


def bloom(message: Any, args: list[str], target: str = "", back_s: int = 0) -> str | None:
    """Also Does: put a bloom on air (Mods only unless you pick otherwise). back_s (Maple 2026-12-19, for a 24/7
    stream nobody watches over: !tour can't leave it stuck): after that many seconds the bloom that was on air before
    comes back, in each shape still showing this one (a shape someone switched since is left alone)."""
    del message, args
    before = (_api_run("bloom.current", {}) or {}).get("onAir") or {} if back_s else {}
    shown = _api_run("bloom.show", {"bloom": target}) or {}
    log.info("chat bot: bloom switched")
    if back_s:
        ours = dict(shown.get("shapes") or {})

        def back() -> None:
            now = (_api_run("bloom.current", {}) or {}).get("onAir") or {}
            for shape, old in before.items():
                if old and old.get("id") != ours.get(shape) and (now.get(shape) or {}).get("id") == ours.get(shape):
                    _api_run("bloom.show", {"bloom": old["id"], "shape": shape})

        _later(back_s, back, "bloom")
    return None


FILTER_SPLIT = " / "  # a filter item's target: "<source or leaf> / <filter name or kind>"


def filter_on(message: Any, args: list[str], target: str = "", back_s: int = 0) -> str | None:
    """Also Does: turn a filter on (a Prism look such as Old Tube on a leaf: Maple 2026-12-19, 24/7 stream);
    back_s: as it was again after that many seconds."""
    del message, args
    source, _, name = target.partition(FILTER_SPLIT)
    if not source.strip() or not name.strip():
        raise ActionError(f"Name the filter as <source>{FILTER_SPLIT}<filter>.")
    where = {"source": source.strip(), "filter": name.strip()}
    was = None
    if back_s:
        wanted = name.strip().lower()
        rows = (_api_run("filters.list", {"source": where["source"]}) or {}).get("filters") or []
        was = next((bool(f.get("on")) for f in rows if wanted in (str(f.get("name", "")).lower(),
                                                                  str(f.get("id", "")).lower(),
                                                                  str(f.get("kind", "")).lower())), None)
    _api_run("filter.set", {**where, "on": True})
    log.info("chat bot: filter turned on")
    if back_s and was is False:  # already on before: nothing to undo
        _later(back_s, lambda: _api_run("filter.set", {**where, "on": False}), "filter")
    return None


RUNNERS = {"shoutout": shoutout, "clip": clip, "marker": marker, "timeout": timeout, "ban": ban, "sound": sound,
           "card": card, "bloom": bloom, "filter": filter_on}


def register() -> None:
    try:
        from sprigcast import chat_bot
    except Exception:  # noqa: BLE001
        return
    runners = getattr(chat_bot, "ACTION_RUNNERS", None)
    if isinstance(runners, dict):
        runners.update(RUNNERS)


register()
