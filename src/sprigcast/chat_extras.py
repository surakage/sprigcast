"""The Chat Bot's extras (user approved all ten upgrades, 2026-12-16): what's on air, regulars' streaks, quotes, one
raffle across every place, typo help and command stats. chat_bot.py calls in here; everything stays on the PC.

Kept in plugins-data/chat-bot-extras.json (small; written only when something in it changes):

    {"streams": 12,                                             # streams counted so far (Go Lives)
     "viewers": {"twitch:123": {"last": 12, "streak": 4}},      # regulars: the stream they last chatted on
     "quotes": [],                                              # moved to the quote book (chat_quotes.py)
     "last_stats": {...}}                                       # the last stream's command stats

The raffle's entries and this stream's stats live in memory only (a raffle never outlives the app).
"""

from __future__ import annotations

import logging
import random
import threading
from typing import Any

log = logging.getLogger(__name__)

FILE = "chat-bot-extras.json"
VIEWERS_MAX = 20000  # the oldest regulars drop off past this, so the file stays small
QUOTES_MAX = 500
QUOTE_MAX = 300
TYPO_GAP_S = 60.0  # one "Did you mean" per viewer per minute
BREAK_WORDS = ("break", "brb", "be right back", "ending", "end screen", "intermission")

_LOCK = threading.RLock()
_DATA: dict[str, Any] = {}


def _path():
    from sprigcast import community

    return community.data_file(FILE)


def _load() -> dict[str, Any]:
    with _LOCK:
        if not _DATA:
            from sprigcast import community

            raw = community.load_json(_path()) if _path() is not None else {}
            viewers = raw.get("viewers") if isinstance(raw.get("viewers"), dict) else {}
            _DATA.update(streams=int(raw.get("streams") or 0) if str(raw.get("streams") or "0").isdigit() else 0,
                         viewers={str(k): {"last": int(v.get("last") or 0), "streak": int(v.get("streak") or 0)}
                                  for k, v in viewers.items() if isinstance(v, dict)},
                         quotes=[q for q in raw.get("quotes") or [] if isinstance(q, dict) and q.get("text")],
                         last_stats=raw.get("last_stats") if isinstance(raw.get("last_stats"), dict) else {},
                         greeted={str(k): [str(x) for x in v][-GREETED_MAX:] for k, v in
                                  (raw.get("greeted") if isinstance(raw.get("greeted"), dict) else {}).items()
                                  if isinstance(v, list)})
        return _DATA


def _save() -> None:
    from sprigcast import community

    path = _path()
    if path is not None:
        with _LOCK:
            community.save_json(path, _DATA)


class _Stream:
    def __init__(self):
        self.seen: set[str] = set()  # viewers who chatted this stream
        self.entries: dict[str, tuple[str, str]] = {}  # raffle: viewer key -> (name, platform)
        self.raffle_open = False  # !join only counts while a moderator's "!raffle open" has opened one
        self.commands: dict[str, dict[str, int]] = {}  # command -> {platform: uses}
        self.timers: dict[str, int] = {}
        self.typo: dict[str, float] = {}  # viewer -> when they were last told "Did you mean"


STREAM = _Stream()


def reset() -> None:
    """Tests."""
    with _LOCK:
        _DATA.clear()
        STREAM.__init__()


def went_live() -> None:
    """A new stream: one more stream counted, this stream's stats start over (the last ones are kept for the
    window), and the raffle empties."""
    with _LOCK:
        data = _load()
        if STREAM.commands or STREAM.timers:
            data["last_stats"] = stats()
        data["streams"] += 1
        STREAM.__init__()
        _save()
    from sprigcast import viewer_requests

    viewer_requests.new_stream()  # the Points Shop's "each viewer, each stream" starts over


# On air ------------------------------------------------------------------------------------------------------

_GIVEN = threading.local()  # .on_air: what the window's thread read, for a helper thread (Test Chat)


def blooms_on_air() -> list[tuple[str, str]]:
    """(id, name) of each bloom on air now, the main shape first. [] without a window. The window's thread only
    (a helper thread gets what the window's thread handed over, in _GIVEN)."""
    given = getattr(_GIVEN, "on_air", None)
    if given is not None:
        return list(given)
    try:
        from sprigcast import community

        api = community.window_api()
        col = getattr(api, "col", None) if api is not None else None
        if col is None:
            return []
        out = []
        for canvas in list(col.active_scenes):
            scene = col.active_scene(canvas)
            if scene is not None and (scene.id, scene.name) not in out:
                out.append((str(scene.id), str(scene.name)))
        return out
    except Exception:  # noqa: BLE001 (no window yet, a garden loading: nothing on air)
        return []


def bloom_name() -> str:
    on_air = blooms_on_air()
    return on_air[0][1] if on_air else ""


def in_blooms(wanted: list[str], on_air: list[tuple[str, str]] | None = None) -> bool:
    """A command's Works In: empty = every bloom; else one of them is on air (by id or name)."""
    if not wanted:
        return True
    on_air = blooms_on_air() if on_air is None else on_air
    names = {w.strip().lower() for w in wanted}
    return any(i.lower() in names or n.lower() in names for i, n in on_air)


def on_break() -> bool:
    """A break, BRB or ending bloom is on air, by its name (Break & End Guard puts yours on air too)."""
    return any(word in name.lower() for _, name in blooms_on_air() for word in BREAK_WORDS)


def live_places() -> set[str] | None:
    """The chat places you're streaming to right now (twitch, youtube, kick), from the places being sent to; None
    when it can't be told (no window yet), so callers keep their old way. The window's thread only."""
    try:
        from sprigcast import community

        api = community.window_api()
        host = getattr(api, "host", None) if api is not None else None
        col = getattr(api, "col", None) if api is not None else None
        running = getattr(host, "stream_places", None)
        if col is None or running is None:
            return None
        sending = running() or {}
        return {place_of(o) for o in col.outputs if o.type == "stream" and o.id in sending and not test_only(o)}
    except Exception:  # noqa: BLE001 (a window still starting: unknown)
        return None


def still_live(places, what: str = "a line") -> tuple[str, ...]:
    """The ones of these chat places you're live on now, for a line nobody there asked for (a critter wandered in, a
    game started). Critter Catch wrote to Kick's chat 17 minutes after Kick had ended while Twitch went on (New Year
    live, 2026-12-31). TikTok counts while its LIVE is heard, whichever app sends it. All of them when SprigCast
    streams nowhere viewers see, or can't tell: you may be live from another app, and a custom place may be a restream
    to any of them (Violet). An answer to a viewer never asks."""
    places = tuple(places)
    live = live_places()
    if not live or "custom" in live:
        return places
    from sprigcast.chat import tikfinity

    on = tuple(p for p in places if p in live or (p == "tiktok" and tikfinity.tiktok_live()))
    for place in places:
        if place not in on:
            log.info("chat: %s not said on %s (not live there)", what, place)
    return on


# A custom place sent to a chat place's own server is that place (Maple, Mac 24/7: YouTube as Custom RTMP to
# rtmp://a.rtmp.youtube.com/live2, and timed messages skipped YouTube). Kick's server (live-video.net) is shared
# with other Amazon IVS services, so only hosts that name the place count.
_SERVER_PLACES = (("youtube.com", "youtube"), ("twitch.tv", "twitch"), ("kick.com", "kick"))


def place_of(output) -> str:
    """The chat place an output streams to: its service, or a custom place's server host when it names one."""
    service = str(getattr(output, "service", "") or "")
    if service not in ("", "custom"):
        return service
    from urllib.parse import urlsplit

    host = (urlsplit(str(getattr(output, "server", "") or "")).hostname or "").lower()
    for domain, place in _SERVER_PLACES:
        if host == domain or host.endswith("." + domain):
            return place
    return service


def test_only(output) -> bool:
    """A stream viewers never see: Twitch's bandwidth test (Dew, build 21: one bumped the stream count)."""
    from sprigcast.output.stream import SERVICES

    service = SERVICES.get(str(getattr(output, "service", "")))
    return bool(getattr(output, "bandwidth_test", False) and service is not None and service.bandwidth_test)


def recording() -> str:
    from sprigcast.plugin_hooks import output_since

    return "yes" if output_since("record") is not None else "no"


# Regulars ----------------------------------------------------------------------------------------------------

def first_line(key: str) -> int:
    """A viewer's line: on their first line this stream, their streak (streams in a row, this one counted); 0 on
    any later line. Only call while live."""
    with _LOCK:
        if key in STREAM.seen:
            return 0
        STREAM.seen.add(key)
        data = _load()
        now = max(1, data["streams"])
        row = data["viewers"].get(key) or {"last": 0, "streak": 0}
        row["streak"] = row["streak"] + 1 if row["last"] == now - 1 else (row["streak"] if row["last"] == now else 1)
        row["last"] = now
        data["viewers"].pop(key, None)
        data["viewers"][key] = row  # newest last, so the oldest drop off first
        while len(data["viewers"]) > VIEWERS_MAX:
            data["viewers"].pop(next(iter(data["viewers"])))
        _save()
        return row["streak"]


GREETED_MAX = 20000  # first-time hellos remembered per account (the oldest drop off first)


def first_time(owner: str, key: str, known: bool) -> bool:
    """True once per viewer ever on `owner` (the account signed in there, chat_bot.owners()): their first-time
    hello is due. known: SprigCast or the platform already knows them (Twitch's own first-line mark, points, a
    streak), so they're only remembered. The hello list lives in chat-bot-extras.json's "greeted"."""
    with _LOCK:
        data = _load()
        greeted = data.setdefault("greeted", {}).setdefault(owner, [])
        if key in greeted:
            return False
        greeted.append(key)
        del greeted[:-GREETED_MAX]
        _save()
        return not known


def streak_of(key: str) -> int:
    with _LOCK:
        row = _load()["viewers"].get(key)
        return row["streak"] if row and row["last"] >= _load()["streams"] - 1 else 0


# Quotes and the raffle -----------------------------------------------------------------------------------------

def quote(args: list[str]) -> str:
    """{quote}: now the quote book's (chat_quotes)."""
    from sprigcast import chat_quotes

    return chat_quotes.pick(args)


def add_quote(args: list[str], by: str, platform: str = "", game: str = "") -> str:
    from sprigcast import chat_quotes

    return chat_quotes.chat_add(args, by, platform, game)


def raffle_open() -> bool:
    return STREAM.raffle_open


def open_raffle() -> None:
    """A moderator's "!raffle open": entries start from nobody, and !join counts until the draw."""
    with _LOCK:
        STREAM.entries.clear()
        STREAM.raffle_open = True


def join(key: str, name: str, platform: str) -> str:
    """{join}: the viewer is in the raffle (once); says how many are in."""
    with _LOCK:
        STREAM.entries.setdefault(key, (name, platform))
        return str(len(STREAM.entries))


def draw() -> str:
    """{raffle}: a winner from everyone who joined, on any place ("Fern on Kick"); the raffle empties."""
    from sprigcast.chat_bot import PLACE_NAMES

    with _LOCK:
        if not STREAM.entries:
            return "nobody yet (type !join)"
        name, platform = random.choice(list(STREAM.entries.values()))
        STREAM.entries.clear()
        STREAM.raffle_open = False
        return f"{name} on {PLACE_NAMES.get(platform, platform)}"


# Typo help ---------------------------------------------------------------------------------------------------

def _distance(a: str, b: str, most: int = 2) -> int:
    if abs(len(a) - len(b)) > most:
        return most + 1
    row = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        prev, row[0] = row[0], i
        for j, cb in enumerate(b, 1):
            prev, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, prev + (ca != cb))
    return row[-1]


def did_you_mean(word: str, known: list[str]) -> str:
    """The closest known command within 2 letters ("" when none, or the word is too short to guess)."""
    if len(word) < 3:
        return ""
    best = sorted((_distance(word, k), k) for k in known if k != word and len(k) >= 3)
    return best[0][1] if best and best[0][0] <= 2 else ""


def may_tell(key: str, now: float) -> bool:
    with _LOCK:
        if now - STREAM.typo.get(key, -1e9) < TYPO_GAP_S:
            return False
        STREAM.typo[key] = now
        if len(STREAM.typo) > 5000:
            STREAM.typo.clear()
        return True


# Stats -------------------------------------------------------------------------------------------------------

def used(command: str, platform: str) -> None:
    with _LOCK:
        places = STREAM.commands.setdefault(command, {})
        places[platform] = places.get(platform, 0) + 1


def timer_sent(timer_id: str) -> None:
    with _LOCK:
        STREAM.timers[timer_id] = STREAM.timers.get(timer_id, 0) + 1


def stats(commands: list[str] | None = None) -> dict[str, Any]:
    """This stream's uses: {"commands": {name: {"used": n, "top": platform}}, "timers": {id: n}, "never": [...]}.
    commands: every enabled command's name, for "never"."""
    with _LOCK:
        out = {name: {"used": sum(p.values()), "top": max(p, key=p.get)} for name, p in STREAM.commands.items()}
        never = sorted(set(commands or ()) - set(out))
        return {"commands": out, "timers": dict(STREAM.timers), "never": never}


def last_stats() -> dict[str, Any]:
    with _LOCK:
        return dict(_load().get("last_stats") or {})
