"""The Ignore List: accounts SprigCast leaves out of everything that reads chat or events.

One list for the whole app (user 2026-12-08, Bramble's mockup in Tools > Chat Bot > Ignore List): an ignored account
gets no walker, no chat line on stream, no First Five spot, no catch, no check-in, no crown, no alert, no emote on the
wall, no spoken line and no Chat Bot points. The Chat panel still shows its lines (that's chat/hidden.py's job), and
nothing happens on the platform itself: this blocks, times out or bans no one.

Who is on it:
- Known chat bots (Nightbot, StreamElements...), when "Known Chat Bots" is on (it is, at first).
- Your own Chat Bot accounts, always: they join by themselves when signed in on the Bot Account tab.
- Your own account, when "My Own Account" is on (off at first). Your commands still work then.
- Names you add, for one place or for all of them.

Kept in plugins-data/ignore-list.json: {"known_bots": true, "own_account": false, "names": [{"name", "place"}]}, place
"" meaning every place. Reads are cheap: the file is read once and kept until save(); your bot and own account names
are looked up at most once a minute. Plain Python, no Qt objects (QSettings and QStandardPaths only, when there).
"""

from __future__ import annotations

import logging
import re
import threading
import time
from pathlib import Path
from typing import Any

from sprigcast import community

log = logging.getLogger(__name__)

FILE = "ignore-list.json"
PLACES = ("twitch", "youtube", "kick")
# Chat bots most streams have. The union of what Chat Walkers and the Chat panel's Hide box offered before.
KNOWN_BOTS = frozenset((
    "nightbot", "streamelements", "streamlabs", "moobot", "fossabot", "sery_bot", "wizebot", "botrix", "kickbot",
    "soundalerts", "kofistreambot", "pokemoncommunitygame", "commanderroot", "streamer.bot", "blerp",
    "streamstickers", "frostytoolsdotcom", "own3d", "lumiastream", "tangiabot", "creatisbot",
))
MOST_NAMES = 500
NAMES_EVERY_S = 60.0  # how often your bot and own account names are looked up again
_NAME = re.compile(r"^[\w.\-· ]{1,50}$")

# Why an account is left out (what why() returns): "" it isn't.
BOT = "bot"  # a known chat bot
YOUR_BOT = "your bot"  # one of your own Chat Bot accounts
OWN = "own"  # your own account (My Own Account on)
LISTED = "listed"  # a name you added

_LOCK = threading.RLock()
_CACHE: dict[str, Any] = {"data": None}
_NAMES: dict[str, Any] = {"at": -1e9, "bots": {}, "own": {}}


def clean(name: Any) -> str:
    """A typed or shown name as it's kept: no @, no capitals, no spaces around. "" when it isn't a name."""
    name = str(name or "").strip().lstrip("@").strip().lower()
    return name if _NAME.match(name) else ""


def _path() -> Path | None:
    return community.data_file(FILE)


def _tidy(data: Any) -> dict[str, Any]:
    data = data if isinstance(data, dict) else {}
    names: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for entry in data.get("names") or ():
        if isinstance(entry, str):
            entry = {"name": entry, "place": ""}
        if not isinstance(entry, dict):
            continue
        name = clean(entry.get("name"))
        place = str(entry.get("place") or "").lower()
        place = place if place in PLACES else ""
        if name and (name, place) not in seen and len(names) < MOST_NAMES:
            seen.add((name, place))
            names.append({"name": name, "place": place})
    return {"known_bots": bool(data.get("known_bots", True)), "own_account": bool(data.get("own_account", False)),
            "names": names}


def load() -> dict[str, Any]:
    """The list as kept (a copy): {"known_bots", "own_account", "names": [{"name", "place"}]}."""
    with _LOCK:
        if _CACHE["data"] is None:
            _CACHE["data"] = _tidy(community.load_json(_path()))
        data = _CACHE["data"]
        return {**data, "names": [dict(n) for n in data["names"]]}


def save(data: dict[str, Any]) -> dict[str, Any]:
    """Keep a new list (what isn't given stays as it was). Returns it tidied, as load() would."""
    with _LOCK:
        merged = {**load(), **(data if isinstance(data, dict) else {})}
        tidy = _tidy(merged)
        community.save_json(_path(), tidy)
        _CACHE["data"] = tidy
        log.info("ignore list saved: %d names, known bots %s, own account %s", len(tidy["names"]),
                 "on" if tidy["known_bots"] else "off", "on" if tidy["own_account"] else "off")
        return load()


def add(name: str, place: str = "") -> bool:
    """Add one name (place "" = every place). False when it isn't a name or is already there."""
    name, place = clean(name), (place if place in PLACES else "")
    data = load()
    if not name or any(n["name"] == name and n["place"] in ("", place) for n in data["names"]):
        return False
    data["names"].append({"name": name, "place": place})
    save(data)
    return True


def remove(name: str, place: str = "") -> bool:
    name = clean(name)
    data = load()
    keep = [n for n in data["names"] if not (n["name"] == name and n["place"] == (place if place in PLACES else ""))]
    if len(keep) == len(data["names"]):
        return False
    data["names"] = keep
    save(data)
    return True


def forget() -> None:
    """Tests, and after a backup restore: read the file and the account names again."""
    with _LOCK:
        _CACHE["data"] = None
        _NAMES["at"] = -1e9


def _accounts(now: float) -> tuple[dict[str, str], dict[str, str]]:
    """(your bot's name, your own account's name) per place, lower case, looked up at most once a minute."""
    if now - _NAMES["at"] < NAMES_EVERY_S:
        return _NAMES["bots"], _NAMES["own"]
    _NAMES["at"] = now
    bots: dict[str, str] = {}
    own: dict[str, str] = {}
    try:
        from sprigcast import chat_bot

        bots = {p: clean(chat_bot.bot_account(p)) for p in PLACES}
    except Exception:  # noqa: BLE001  (no bot signed in, or no Qt)
        log.debug("ignore list: bot names not read", exc_info=True)
    try:
        from sprigcast.output import stream_details

        own = {p: clean(stream_details.account(p)) for p in PLACES}
    except Exception:  # noqa: BLE001
        log.debug("ignore list: own account names not read", exc_info=True)
    _NAMES["bots"] = {p: n for p, n in bots.items() if n}
    _NAMES["own"] = {p: n for p, n in own.items() if n}
    return _NAMES["bots"], _NAMES["own"]


def own_names(now: float | None = None) -> dict[str, str]:
    """Your own account's name on each place you're signed in to (lower case)."""
    return dict(_accounts(time.monotonic() if now is None else now)[1])


def bot_names(now: float | None = None) -> dict[str, str]:
    """Your Chat Bot account's name on each place it's signed in to (lower case)."""
    return dict(_accounts(time.monotonic() if now is None else now)[0])


def why(platform: str, name: str, badges: tuple[str, ...] | list[str] = (), now: float | None = None) -> str:
    """Why this account is left out ("bot", "your bot", "own", "listed"), or "" when it isn't.
    badges: the chat line's badges, when there is one ("broadcaster" / "owner" marks your own account)."""
    who = clean(name)
    if not who:
        return ""
    platform = str(platform or "").lower()
    data = load()
    now = time.monotonic() if now is None else now
    bots, own = _accounts(now)
    if who in bots.values():  # a bot name on one place is the same bot on another
        return YOUR_BOT
    if data["known_bots"] and who in KNOWN_BOTS:
        return BOT
    if any(n["name"] == who and n["place"] in ("", platform) for n in data["names"]):
        return LISTED
    if data["own_account"] and (who == own.get(platform) or bool(set(badges or ()) & {"broadcaster", "owner"})):
        return OWN
    return ""


def is_ignored(platform: str, name: str, user_id: str = "", badges: tuple[str, ...] | list[str] = (),
               now: float | None = None) -> bool:
    """Is this account left out? user_id is kept for later (names can change); names decide today."""
    del user_id
    return bool(why(platform, name, badges, now))


def who(message: Any) -> str:
    """Whose chat line this is, for the phone's chat peek (viewers only there): "you" (your own account, whatever My
    Own Account says), "bot" (yours or a known one), "listed" (on the Ignore List), or "viewer"."""
    name, platform = clean(getattr(message, "user", "")), str(getattr(message, "platform", "") or "").lower()
    badges = set(getattr(message, "badges", ()) or ())
    if name and (badges & {"broadcaster", "owner"} or name == own_names().get(platform)):
        return "you"
    if name and (name in bot_names().values() or name in KNOWN_BOTS):
        return "bot"
    return "listed" if getattr(message, "ignored", "") == LISTED else "viewer"


def skip(message: Any, commands: bool = False) -> bool:
    """A chat line (ChatMessage) a plugin should leave out. commands=True: a command from your own account still
    counts (My Own Account only stops your lines from counting, not your commands)."""
    reason = getattr(message, "ignored", "")
    return bool(reason) and not (commands and reason == OWN)


def mark(message: Any, now: float | None = None) -> str:
    """The chat hub, as a line arrives: note on the line why it's left out ("" when it isn't)."""
    try:
        reason = why(getattr(message, "platform", ""), getattr(message, "user", ""),
                     tuple(getattr(message, "badges", ()) or ()), now)
    except Exception:  # noqa: BLE001  (a broken list never stops chat)
        log.debug("ignore list: a line couldn't be checked", exc_info=True)
        reason = ""
    try:
        message.ignored = reason
    except AttributeError:
        pass
    return reason


def entries(now: float | None = None) -> list[dict[str, str]]:
    """What the Ignore List tab shows: your bots first (tag "your bot", no Remove), then the names you added
    (tag "added"). Each: {"name", "place", "tag"}; place "" = every place."""
    out = [{"name": name, "place": place, "tag": YOUR_BOT} for place, name in sorted(bot_names(now).items())]
    out += [{"name": n["name"], "place": n["place"], "tag": "added"} for n in load()["names"]]
    return out
