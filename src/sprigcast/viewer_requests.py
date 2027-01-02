"""Viewer Requests (user 2026-12-23, Twitch extension idea 3): viewers spend Chat Bot points (your "Leaves") on a
list you write, and you approve each one. Critter Memes waits here for your OK too.

The list and the waiting requests are kept in plugins-data/viewer-requests.json, beside the Chat Bot's files:

    {"enabled": false, "list": "Sing a song, 1000\\nPlay my pick next, 500", "say": true,
     "waiting": [{"n", "kind", "key", "name", "what", "id", "note", "cost", "at", ...}], "next": 1}

A request takes its points when it's asked (so nobody asks for more than they have), and gives them back when you
say no. Yes or no is said in your Twitch chat (Say In Chat). The Twitch extension window (Tools → Twitch Extension)
has the list and the Waiting for You card. Nothing here writes a viewer's name or note to the log.

The Points Shop (user 2026-12-28, "add all the missing... make it an overall experience") grows this list: each item
in "shop" has its price, whether it waits for your OK or happens at once, what it does at once (the same Also Does
as a chat command: a sound, a card, a bloom, a filter, a voice, a clip...), how many are left, how many each viewer
may buy a stream, a cooldown, a chat level it needs and the places it's sold on. Viewers buy with !buy (any chat),
the Twitch extension or the phone; !shop lists it. Points come from the Chat Bot's one ledger, and Ignore List
accounts can't buy. With no shop items, the typed list above is the shop (each one waits for your OK).
"""

from __future__ import annotations

import logging
import re
import threading
import time
from collections.abc import Callable
from typing import Any

log = logging.getLogger(__name__)

FILE = "viewer-requests.json"
WAITING_MOST = 100
NOTE_MOST = 100
LIST_MOST = 30
DEFAULTS: dict[str, Any] = {"enabled": False, "list": "Sing a song, 1000\nPick my next game, 2500\nSay hi on stream, 200",
                            "say": True, "shop": []}
SHOP_MOST = 50
OK_KINDS = ("ask", "now")  # waits for your OK, or happens at once
ITEM_DEFAULTS: dict[str, Any] = {"id": "", "name": "", "cost": 0, "about": "", "ok": "ask", "also": [], "stock": -1,
                                 "each": 0, "cooldown_s": 0, "level": 0, "places": ["twitch", "youtube", "kick", "tiktok"],
                                 "on": True}
SHOP_WORDS = ("shop", "store")
BUY_WORDS = ("buy", "redeem")

_LOCK = threading.RLock()
_DATA: dict[str, Any] = {}
_APPROVED: dict[str, Callable[[dict], Any]] = {}  # kind -> what a yes does (Critter Memes shows the meme); False: it
# couldn't, so the points go back
_DECLINED: dict[str, Callable[[dict], None]] = {}  # kind -> what a no lets go of (a meme's webcam still)
_CHANGED: list[Callable[[], None]] = []  # windows that show the waiting list
VERSION = [0]  # goes up with each change to what's waiting


def _file():
    from sprigcast import community

    return community.account_file(FILE)


def load() -> dict[str, Any]:
    with _LOCK:
        if not _DATA:
            from sprigcast import community

            got = community.load_json(_file())
            _DATA.update({**DEFAULTS, "waiting": [], "next": 1, **{k: v for k, v in got.items() if k in
                                                                    (*DEFAULTS, "waiting", "next")}})
            _DATA["shop"] = tidy_shop(_DATA.get("shop"))
            if not isinstance(_DATA.get("waiting"), list):
                _DATA["waiting"] = []
        return _DATA


def save() -> None:
    from sprigcast import community

    with _LOCK:
        community.save_json(_file(), dict(load()))
    VERSION[0] += 1
    for fn in _CHANGED:
        try:
            fn()
        except Exception:
            log.debug("viewer requests: a window couldn't be told", exc_info=True)


def forget() -> None:
    """Read the file again next time (the account changed, or a test)."""
    with _LOCK:
        _DATA.clear()


def on_changed(fn: Callable[[], None]) -> None:
    _CHANGED.append(fn)


def on_approved(kind: str, fn: Callable[[dict], Any]) -> None:
    _APPROVED[kind] = fn


def on_declined(kind: str, fn: Callable[[dict], None]) -> None:
    _DECLINED[kind] = fn


def poke() -> None:
    """Something a waiting row shows changed (a meme's picture is ready, on any thread): Waiting for You looks at
    VERSION each second and shows it again. Windows aren't called from here (it may not be their thread)."""
    VERSION[0] += 1


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", str(name).lower()).strip("-")[:40] or "request"


PRICED = re.compile(r"(.*?)[,;:\s]\s*(\d{1,3}(?:,\d{3})+|\d[\d_ ]*)\s*$")  # "1,000" is one price, not ", 000"


def split_line(line: str) -> tuple[str, int | None]:
    """One typed line: (name, price), price None when the line has none (it's free)."""
    line = str(line).strip()
    m = PRICED.match(line)
    if m and m[1].strip():
        return m[1].strip(" ,;:"), int(re.sub(r"\D", "", m[2]) or 0)
    return line, None


def parse(text: str) -> list[dict[str, Any]]:
    """The list as typed, one a line: "Sing a song, 1000" (no number: free). [{"id", "name", "cost"}]."""
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for line in str(text or "").splitlines():
        line = line.strip()
        if not line:
            continue
        name, cost = split_line(line)
        cost = cost or 0
        name = name[:60]
        made = slug(name)
        if made in seen:
            continue
        seen.add(made)
        out.append({"id": made, "name": name, "cost": min(cost, 10_000_000)})
        if len(out) >= LIST_MOST:
            break
    return out


def tidy_item(raw: Any) -> dict[str, Any] | None:
    """One shop item with every key, in its limits; None when it has no name."""
    if not isinstance(raw, dict):
        return None
    item = {**ITEM_DEFAULTS, **{k: raw[k] for k in ITEM_DEFAULTS if k in raw}}
    item["name"] = " ".join(str(item["name"]).split())[:60]
    if not item["name"]:
        return None
    item["id"] = slug(item["id"] or item["name"])
    item["about"] = " ".join(str(item["about"]).split())[:120]
    item["ok"] = item["ok"] if item["ok"] in OK_KINDS else "ask"
    for key, most in (("cost", 10_000_000), ("each", 1000), ("cooldown_s", 86_400), ("level", 1000)):
        try:
            item[key] = max(0, min(most, int(item[key])))
        except (TypeError, ValueError):
            item[key] = ITEM_DEFAULTS[key]
    try:
        item["stock"] = max(-1, min(1_000_000, int(item["stock"])))
    except (TypeError, ValueError):
        item["stock"] = -1
    item["places"] = [p for p in item["places"] if p in ITEM_DEFAULTS["places"]] if isinstance(item["places"], list) \
        else list(ITEM_DEFAULTS["places"])
    item["also"] = [a for a in item["also"] if isinstance(a, dict) and a.get("kind")][:5] \
        if isinstance(item["also"], list) else []
    item["on"] = bool(item["on"])
    return item


def tidy_shop(raw: Any) -> list[dict[str, Any]]:
    out, seen = [], set()
    for row in raw if isinstance(raw, list) else []:
        item = tidy_item(row)
        if item is not None and item["id"] not in seen:
            seen.add(item["id"])
            out.append(item)
    return out[:SHOP_MOST]


def items(place: str = "") -> list[dict[str, Any]]:
    """What viewers can buy now (on `place`, when given): the shop's turned-on items, or the typed list."""
    data = load()
    if not data.get("enabled"):
        return []
    if data.get("shop"):
        return [i for i in data["shop"] if i["on"] and (not place or place in i["places"]) and i["stock"] != 0]
    return [{**ITEM_DEFAULTS, **i} for i in parse(data.get("list", ""))]


def set_shop(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Replace the shop's items (the Rewards window, an app). Returns them tidied."""
    data = load()
    with _LOCK:
        data["shop"] = tidy_shop(rows)
    save()
    return list(data["shop"])


def set_settings(enabled: bool | None = None, text: str | None = None, say: bool | None = None) -> None:
    data = load()
    if enabled is not None:
        data["enabled"] = bool(enabled)
    if text is not None:
        data["list"] = str(text)[:4000]
    if say is not None:
        data["say"] = bool(say)
    save()


def waiting() -> list[dict[str, Any]]:
    return list(load()["waiting"])


def _points(place: str = "twitch") -> tuple[bool, str]:
    """(Points are on for this place, what they're called)."""
    try:
        from sprigcast import chat_bot

        points = chat_bot.load()["points"]
        return bool(points["enabled"] and place in points["places"]), str(points.get("name") or "points")
    except Exception:  # noqa: BLE001 (no chat bot file yet)
        return False, "points"


def charge(key: str, cost: int, place: str = "twitch") -> str:
    """Takes `cost` points: "" when it went (or it's free), else why not, said to the viewer. `place`: where they
    asked from (Critter Memes' !meme on YouTube or Kick); the extension is Twitch."""
    if cost <= 0:
        return ""
    on, unit = _points(place)
    if not on:
        return f"{unit.title()} aren't on in the streamer's Chat Bot right now."
    from sprigcast import chat_bot

    if not chat_bot.spend(key, cost):
        return f"That takes {cost:,} {unit}, and you have {chat_bot.points_of(key):,}."
    chat_bot.save_points()
    return ""


def give_back(key: str, cost: int, name: str = "") -> None:
    if cost > 0:
        from sprigcast import chat_bot

        chat_bot.refund(key, cost, name)
        chat_bot.save_points()


def lowered(key: str, amount: int, since: float) -> None:
    """A subscriber got `amount` of a waiting request's points back already (extension_acts): a no gives back only
    the rest, so nobody gains points by asking."""
    with _LOCK:
        rows = [w for w in load()["waiting"] if w["key"] == key and float(w.get("at") or 0) >= since]
        if rows:
            rows[-1]["cost"] = max(0, int(rows[-1].get("cost") or 0) - int(amount))
    if rows:
        save()


def ask(kind: str, key: str, name: str, what: str, cost: int, place: str = "twitch", **more: Any) -> tuple[bool, str]:
    """A viewer's request (or meme) for the streamer's OK: its points are taken now. (asked, what to tell them)."""
    data = load()
    if len(data["waiting"]) >= WAITING_MOST:
        return False, "The streamer has a lot waiting already. Try again later."
    if sum(1 for w in data["waiting"] if w["key"] == key) >= 3:
        return False, "You have 3 waiting already. Wait for the streamer to answer those first."
    why = charge(key, cost, place)
    if why:
        return False, why
    with _LOCK:
        row = {"n": int(data.get("next") or 1), "kind": kind, "key": key, "name": str(name)[:40], "what": str(what)[:60],
               "cost": int(cost), "at": time.time(), **more}
        data["next"] = row["n"] + 1
        data["waiting"].append(row)
    save()
    log.info("viewer requests: a %s waits for the streamer's OK", kind)
    from sprigcast import needs_you

    needs_you.ping(kind, "" if more.get("anon") else name)  # SprigCast's alert: only the streamer sees it
    from sprigcast import phone_actions

    phone_actions.came_in(row)  # a linked phone's alert, with Allow and Skip (nothing while no phone is linked)
    return True, "Sent! The streamer will say yes or no." if kind == "request" else "Sent! It shows once the streamer says yes."


def request(key: str, name: str, item_id: str, note: str = "") -> str:
    """Viewer Requests from the extension: what to tell the viewer."""
    if not any(i["id"] == item_id for i in items("twitch")):
        return "That request isn't on the list anymore."
    return buy(key, name, item_id, "twitch", note)


# The Points Shop --------------------------------------------------------------------------------------------

_BOUGHT: dict[tuple[str, str], int] = {}  # (item id, viewer key) -> bought this stream
_LAST: dict[str, float] = {}  # item id -> when it was last bought


def new_stream() -> None:
    """A stream started: each viewer may buy their "each" again."""
    _BOUGHT.clear()


def find(word: str, place: str = "") -> dict[str, Any] | None:
    """A shop item by its number in !shop, its id or its name (start of it is enough when only one fits)."""
    sold = items(place)
    word = " ".join(str(word or "").lower().split())
    if not word:
        return None
    if word.isdigit():
        n = int(word) - 1
        return sold[n] if 0 <= n < len(sold) else None
    exact = [i for i in sold if word in (i["id"], i["name"].lower())]
    if exact:
        return exact[0]
    starts = [i for i in sold if i["name"].lower().startswith(word) or i["id"].startswith(slug(word))]
    return starts[0] if len(starts) == 1 else None


def why_not(item: dict[str, Any], key: str, place: str, level: int = 0, now: float | None = None) -> str:
    """"" when the viewer may buy it now, else why not, said to them."""
    now = time.time() if now is None else now
    if place not in item["places"]:
        return f"{item['name']} isn't sold here."
    if item["stock"] == 0:
        return f"{item['name']} is sold out."
    if item["level"] and level < item["level"]:
        return f"{item['name']} needs chat level {item['level']}."
    if item["each"] and _BOUGHT.get((item["id"], key), 0) >= item["each"]:
        return f"You've had your {item['each']} of {item['name']} this stream."
    left = item["cooldown_s"] - (now - _LAST.get(item["id"], -1e12))
    if left > 0:
        return f"{item['name']} is ready again in {int(left // 60) + 1} min." if left >= 60 else \
            f"{item['name']} is ready again in {int(left) + 1} s."
    return ""


def buy(key: str, name: str, item_id: str, place: str = "twitch", note: str = "", level: int | None = None,
        message: Any = None) -> str:
    """A viewer buys a shop item (chat's !buy, the extension, the phone): what to tell them. Its points are taken
    now; one that waits for your OK gives them back on a no, and one that happens at once gives them back when
    it couldn't be done."""
    item = find(item_id, place) or next((i for i in items(place) if i["id"] == item_id), None)
    if item is None:
        return "That isn't in the shop right now. Type !shop to see what is."
    if level is None:
        try:
            from sprigcast import chat_bot

            level = chat_bot.level_of(key)
        except Exception:  # noqa: BLE001 (no chat bot file yet)
            level = 0
    why = why_not(item, key, place, level)
    if why:
        return why
    note = " ".join(str(note or "").split())[:NOTE_MOST]
    if item["ok"] == "ask":
        asked, told = ask("request", key, name, item["name"], item["cost"], place, id=item["id"], note=note)
        if asked:
            _bought(item, key)
        return told
    why = charge(key, item["cost"], place)
    if why:
        return why
    _bought(item, key)
    if item["also"]:
        _run_also(item, key, name, place, note, message)
    log.info("points shop: an item was bought")
    return f"@{name} got {item['name']}!" if name else f"Got {item['name']}!"


def _bought(item: dict[str, Any], key: str) -> None:
    _BOUGHT[(item["id"], key)] = _BOUGHT.get((item["id"], key), 0) + 1
    _LAST[item["id"]] = time.time()
    if item["stock"] > 0:
        with _LOCK:
            for row in load()["shop"]:
                if row["id"] == item["id"] and row["stock"] > 0:
                    row["stock"] -= 1
        save()


def _run_also(item: dict[str, Any], key: str, name: str, place: str, note: str, message: Any) -> None:
    """What an item does at once: the Chat Bot's own Also Does runners, on a helper thread. The first one refused
    gives the points back (nothing happened for them)."""
    from types import SimpleNamespace

    from sprigcast import chat_bot

    try:
        import sprigcast.chat_actions  # noqa: F401  (the runners register themselves)
    except ImportError:
        pass
    who = message or SimpleNamespace(platform=place, user=name, user_id=key.split(":", 1)[-1], text=note, id="",
                                     badges=(), room="")
    runners = [(a, chat_bot.ACTION_RUNNERS.get(a["kind"])) for a in item["also"]]
    runners = [(a, r) for a, r in runners if r is not None]
    if not runners:
        return
    from sprigcast.core import workers

    def run() -> None:
        for n, (also, runner) in enumerate(runners):
            try:
                if also["kind"] in chat_bot.TARGET_KINDS:
                    runner(who, note.split(), target=also.get("target", ""),
                           **({"back_s": also["back_s"]} if also.get("back_s") else {}))
                else:
                    runner(who, note.split())
            except Exception as exc:  # noqa: BLE001 (worded by the runner, or logged)
                log.info("points shop: an item's %s didn't work (%s)", also["kind"], type(exc).__name__)
                if n == 0:
                    give_back(key, item["cost"], name)
                return

    workers.run(run, name="points-shop")


def shop_words(place: str, unit: str = "") -> str:
    """!shop: the items sold here, numbered, with their prices (short, for chat)."""
    sold = items(place)
    if not sold:
        return ""
    unit = unit or _points(place)[1]
    parts = [f"{n}. {i['name']} ({i['cost']:,})" if i["cost"] else f"{n}. {i['name']} (free)"
             for n, i in enumerate(sold, 1)]
    return (f"Shop ({unit}): " + " · ".join(parts) + " · Type !buy and the number.")[:480]


def chat_command(word: str, args: list[str], message: Any) -> str | None:
    """The Chat Bot's !shop and !buy (None: not one of these, so a command of yours may answer)."""
    if word not in SHOP_WORDS + BUY_WORDS or not load().get("enabled"):
        return None
    from sprigcast import chat_bot, ignored

    place = str(getattr(message, "platform", "") or "")
    if word in SHOP_WORDS:
        return shop_words(place) or "The shop is empty right now."
    if ignored.skip(message):
        return ""
    if not args:
        return "Type !buy and the number from !shop."
    return buy(chat_bot.viewer_key(message), str(getattr(message, "user", "")), args[0], place,
               " ".join(args[1:]), message=message)


def _take(n: int) -> dict | None:
    with _LOCK:
        data = load()
        row = next((w for w in data["waiting"] if w["n"] == n), None)
        if row is not None:
            data["waiting"].remove(row)
        return row


def _say(text: str) -> None:
    if load().get("say", True):
        from sprigcast import community

        community.say(text)


def approve(n: int) -> bool:
    """Yes: a meme shows, a request is said in chat. Its points stay spent."""
    row = _take(n)
    if row is None:
        return False
    save()
    if row["kind"] == "request":
        _say(f"@{row['name']} your request \"{row['what']}\" is a yes!")
    fn = _APPROVED.get(row["kind"])
    if fn is not None:
        try:
            shown = fn(row)
        except Exception:
            log.info("viewer requests: an approved %s couldn't be shown", row["kind"], exc_info=True)
            shown = False
        if shown is False:  # (a meme with Critter Memes off, or its webcam still gone): nothing showed, nothing spent
            give_back(row["key"], int(row.get("cost") or 0), row.get("name", ""))
    return True


def decline(n: int) -> bool:
    """No: its points go back."""
    row = _take(n)
    if row is None:
        return False
    give_back(row["key"], int(row.get("cost") or 0), row.get("name", ""))
    save()
    fn = _DECLINED.get(row["kind"])
    if fn is not None:
        try:
            fn(row)
        except Exception:
            log.debug("viewer requests: a declined %s couldn't let go", row["kind"], exc_info=True)
    if row["kind"] == "request":
        _say(f"@{row['name']} your request \"{row['what']}\" wasn't picked this time. Your points are back.")
    return True


def decline_all() -> int:
    count = 0
    for row in waiting():
        count += decline(row["n"])
    return count
