"""Sap: live data from a website in Chat Bot replies and timed messages (user approved 2026-12-16).

In a tree, sap carries what the roots pull up to every leaf; here a Sap pulls live data from a web link into your
commands. Lives only inside Tools > Chat Bot. Ideas only from StreamElements' ${customapi.URL} and Nightbot's
$(urlfetch URL); no code from them.

Two ways to write one:

- Quick, like theirs: {sap:https://example.com/rp?user={user}} puts the text the site sends back into chat (the
  first line, at most QUICK_MAX characters, as Nightbot does). {user}, {target}, {args} and {1}..{9} work inside the
  link and are made link-safe. Pasted ${customapi.URL}, $(urlfetch URL) and $(customapi URL) become this
  (convert()), so imported StreamElements and Nightbot commands keep working.
- Named, set up in Chat Bot > Sap: {sap:apex.rp} is one field of the Sap "apex", picked by tapping it in the
  window (fields()). After the field: .gained (change since you went live, "+527"), .start (its value then),
  .high / .low (the most and least so far this stream); {sap:apex.age} says "12 s ago".

Any of them takes fallback text after a "|": {sap:apex.rp|unknown}; chat never sees an error.

Light on purpose: a Sap fetches only when a reply going out uses it, keeps the answer cache_s seconds (10-600,
default 30: spam can't hammer the site), waits at most TIMEOUT_S, reads at most MAX_BYTES, https only. The one
other fetch is at Go Live, for the Saps a .gained / .start / .high / .low uses. Fetching happens on helper threads
only (fill(..., fetch=True)); the UI thread reads the last answer and never waits.

A Sap's key (a free one from the site) is kept in the system's credential store like stream keys
(output/keys.py), never in chat-bot.json, never in chat or a log line.

The Saps are in chat-bot.json:
    "saps": [{"name": "apex", "url": "https://...", "cache_s": 30, "style": "commas", "key_in": "query:auth",
              "has_key": true, "preset": "apex"}]
"""

from __future__ import annotations

import html
import json
import logging
import re
import threading
import time
import urllib.parse
import urllib.request
from typing import Any
from collections.abc import Callable

log = logging.getLogger(__name__)

TIMEOUT_S = 3.0
MAX_BYTES = 64 * 1024
QUICK_MAX = 400  # the quick way's text, like Nightbot's urlfetch
CACHE_DEFAULT_S = 30
CACHE_LOW_S, CACHE_HIGH_S = 10, 600
STYLES = ("plain", "commas", "short")  # 12394 / 12,394 / 12.4k
NAME_RE = re.compile(r"^[a-z0-9_]{1,20}$")
MODS = ("gained", "start", "high", "low")
SAP_MAX = 20
FIELDS_MAX = 200  # fields shown in the picker; a huge reply doesn't flood the window
USER_AGENT = "SprigCast (https://sprigcast.slothbloom.com) Chat Bot Sap"
KEY_PREFIX = "chatbot-sap-"  # the credential store entry: chatbot-sap-<name>

# Ready-made Saps (free; a free key from the site where needed). "asks": what the window asks you for, put into
# the link's {player} and so on. Their fields are named in fields_hint; tap any other in the picker.
PRESETS: tuple[dict[str, Any], ...] = (
    # The host the Apex Legends Status docs name (2026-12). Saps saved with api.mozambiquehe.re still work.
    {"preset": "apex", "label": "Apex Legends", "site": "Apex Legends Status",
     "url": "https://api.apexlegendsstatus.com/bridge?player={player}&platform={platform}",
     "asks": {"player": "Player name", "platform": "PC, PS4 or X1"},
     "needs_key": True, "key_in": "query:auth", "key_link": "https://portal.apexlegendsapi.com/",
     "fields_hint": {"rp": "global.rank.rankScore", "rank": "global.rank.rankName",
                     "level": "global.level", "legend": "legends.selected.LegendName"}},
    {"preset": "valorant", "label": "Valorant", "site": "HenrikDev",
     "url": "https://api.henrikdev.xyz/valorant/v2/mmr/{region}/{name}/{tag}",
     "asks": {"region": "na, eu, ap or kr", "name": "Riot name", "tag": "Tag (after the #)"},
     "needs_key": True, "key_in": "header:Authorization", "key_link": "https://docs.henrikdev.xyz/",
     "fields_hint": {"rank": "data.current_data.currenttierpatched", "rr": "data.current_data.ranking_in_tier",
                     "last": "data.current_data.mmr_change_to_last_game"}},
    {"preset": "fortnite", "label": "Fortnite", "site": "Fortnite-API",
     "url": "https://fortnite-api.com/v2/stats/br/v2?name={name}",
     "asks": {"name": "Epic name"},
     "needs_key": True, "key_in": "header:Authorization", "key_link": "https://dash.fortnite-api.com/",
     "fields_hint": {"wins": "data.stats.all.overall.wins", "kd": "data.stats.all.overall.kd",
                     "matches": "data.stats.all.overall.matches"}},
    {"preset": "followers", "label": "Twitch followers", "site": "DecAPI",
     "url": "https://decapi.me/twitch/followcount/{channel}", "asks": {"channel": "Twitch channel"},
     "needs_key": False, "key_in": "", "key_link": "", "fields_hint": {"followers": ""}},
    {"preset": "song", "label": "Now playing", "site": "Last.fm",
     "url": "https://ws.audioscrobbler.com/2.0/?method=user.getrecenttracks&user={user_name}&limit=1&format=json",
     "asks": {"user_name": "Last.fm user name"},
     "needs_key": True, "key_in": "query:api_key", "key_link": "https://www.last.fm/api/account/create",
     "fields_hint": {"track": "recenttracks.track.0.name", "artist": "recenttracks.track.0.artist.#text"}},
    {"preset": "weather", "label": "Weather", "site": "Open-Meteo",
     "url": "https://api.open-meteo.com/v1/forecast?latitude={latitude}&longitude={longitude}"
            "&current=temperature_2m,wind_speed_10m",
     "asks": {"latitude": "Latitude", "longitude": "Longitude"},
     "needs_key": False, "key_in": "", "key_link": "",
     "fields_hint": {"temp": "current.temperature_2m", "wind": "current.wind_speed_10m"}},
)


def preset(name: str) -> dict[str, Any]:
    for item in PRESETS:
        if item["preset"] == name:
            return dict(item)
    raise ValueError(f"There's no ready-made Sap called {name}.")


def from_preset(name: str, sap_name: str = "", answers: dict[str, str] | None = None) -> dict[str, Any]:
    """A Sap made from a ready-made one, with what it asks filled in (link-safe). Not saved: hand it to Chat Bot's
    save() inside "saps" (and the key to save_key())."""
    item = preset(name)
    answers = answers or {}
    url = item["url"]
    for ask in item["asks"]:
        url = url.replace("{" + ask + "}", urllib.parse.quote(str(answers.get(ask, "")).strip(), safe=""))
    return clean_one({"name": sap_name or item["preset"], "url": url, "key_in": item["key_in"],
                      "preset": item["preset"], "style": "commas"})


# The settings ---------------------------------------------------------------------------------------------------

def _is_link(text: str) -> bool:
    return text.lower().startswith("https://")


def clean_one(raw: dict) -> dict[str, Any]:
    name = str(raw.get("name") or "").strip().lower()
    if not NAME_RE.match(name):
        raise ValueError(f"\"{raw.get('name', '')}\" can't be a Sap name: use letters, numbers or _ (up to 20).")
    url = str(raw.get("url") or "").strip()
    if not _is_link(url):
        raise ValueError(f"Sap {name} needs a link that starts with https://")
    key_in = str(raw.get("key_in") or "")
    kind, _, field = key_in.partition(":")
    if kind not in ("header", "query") or not field.strip():
        key_in = ""
    try:
        cache = int(raw.get("cache_s", CACHE_DEFAULT_S))
    except (TypeError, ValueError):
        cache = CACHE_DEFAULT_S
    return {"name": name, "url": url[:1000], "cache_s": max(CACHE_LOW_S, min(CACHE_HIGH_S, cache)),
            "style": raw.get("style") if raw.get("style") in STYLES else "plain", "key_in": key_in,
            "has_key": bool(raw.get("has_key")) and bool(key_in), "preset": str(raw.get("preset") or "")[:20]}


def clean(raw_list: Any) -> list[dict[str, Any]]:
    """chat-bot.json's "saps" checked. Raises ValueError worded for the window."""
    out, seen = [], set()
    for raw in (raw_list or [])[:SAP_MAX] if isinstance(raw_list, list) else []:
        sap = clean_one(raw if isinstance(raw, dict) else {})
        if sap["name"] in seen:
            raise ValueError(f"There are two Saps called {sap['name']}.")
        seen.add(sap["name"])
        out.append(sap)
    return out


def _saps() -> dict[str, dict]:
    from sprigcast import chat_bot

    return {s["name"]: s for s in chat_bot.load().get("saps") or []}


def save_key(name: str, key: str) -> None:
    """Keep (or with "" remove) a Sap's key in the credential store. Raises if the store can't be used."""
    from sprigcast.output import keys

    keys.set_key(KEY_PREFIX + str(name).lower(), str(key or "").strip())
    with _LOCK:
        for url in [u for u in _CACHE if _CACHE[u][2] == name]:
            del _CACHE[url]


def _key(name: str) -> str:
    from sprigcast.output import keys

    return keys.get_key(KEY_PREFIX + name) or ""


# Converting other bots' commands ----------------------------------------------------------------------------------

_THEIRS = (  # their fill-ins -> ours (inside a pasted link too)
    (re.compile(r"\$\{(?:customapi)\.(\S+?)\}"), r"{sap:\1}"),  # StreamElements ${customapi.URL}
    (re.compile(r"\$\((?:urlfetch|customapi)\s+(\S+?)\)(?=\s|$|[^\w)])"), r"{sap:\1}"),  # Nightbot
)
_THEIR_WORDS = {"user": "{user}", "sender": "{user}", "touser": "{target}", "query": "{args}", "channel": "{channel}",
                "uptime": "{uptime}", "game": "{game}", "title": "{title}", "count": "{count}",
                "querystring": "{args}"}
_WORD_RE = re.compile(r"\$[({](user|sender|touser|query|querystring|channel|uptime|game|title|count|[1-9])[)}]")


def convert(text: str) -> str:
    """A reply written for StreamElements or Nightbot in our words: ${customapi.URL}, $(urlfetch URL) and
    $(customapi URL) become {sap:URL}, and their ${user} / $(touser) / $(query) / ${1}... ours. Only when a link
    one is there, so a reply that merely shows a $ is left alone."""
    if "customapi" not in text and "urlfetch" not in text:
        return text
    text = _WORD_RE.sub(lambda m: "{" + m.group(1) + "}" if m.group(1).isdigit()
                        else _THEIR_WORDS[m.group(1)], text)
    for pattern, ours in _THEIRS:
        text = pattern.sub(ours, text)
    return text


# Finding {sap:...} in a reply (it may hold {user} inside, so the chat bot's one-level pattern can't) ----------------

def spans(template: str) -> list[tuple[int, int, str]]:
    """(start, end, inside) of each {sap:...}, braces inside counted."""
    out, at, low = [], 0, template.lower()
    while True:
        start = low.find("{sap:", at)
        if start < 0:
            return out
        depth, i = 0, start
        while i < len(template):
            if template[i] == "{":
                depth += 1
            elif template[i] == "}":
                depth -= 1
                if depth == 0:
                    break
            i += 1
        if depth:
            return out  # not closed: left as typed
        out.append((start, i + 1, template[start + 5:i]))
        at = i + 1


def uses(text: str) -> bool:
    return "{sap:" in str(text or "").lower()


def _split_fallback(inside: str) -> tuple[str, str | None]:
    """'apex.rp|unknown' -> ('apex.rp', 'unknown'). A '|' inside {...} (a fill-in) doesn't count."""
    depth = 0
    for i in range(len(inside) - 1, -1, -1):
        ch = inside[i]
        if ch == "}":
            depth += 1
        elif ch == "{":
            depth -= 1
        elif ch == "|" and depth == 0:
            return inside[:i], inside[i + 1:]
    return inside, None


# Fetching and reading --------------------------------------------------------------------------------------------

_LOCK = threading.Lock()
_CACHE: dict[str, tuple[float, Any, str]] = {}  # url -> (when, parsed, sap name or "")
_INFLIGHT: dict[str, threading.Event] = {}
Opener = Callable[..., Any]
_OPEN: list[Opener] = [urllib.request.urlopen]


class SapError(Exception):
    """Worded for the window."""


def _with_key(url: str, sap: dict | None, key: str | None = None) -> tuple[str, dict[str, str]]:
    # (Wikimedia and others turn away a user agent that doesn't say who it is and where to find them)
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json, text/plain;q=0.9, */*;q=0.5"}
    if not sap or not sap.get("key_in"):
        return url, headers
    key = _key(sap["name"]) if key is None else key
    if not key:
        return url, headers
    kind, _, field = sap["key_in"].partition(":")
    if kind == "header":
        headers[field] = key
    else:
        url += ("&" if "?" in url else "?") + urllib.parse.urlencode({field: key})
    return url, headers


def _parse(body: bytes, kind: str) -> Any:
    text = body.decode("utf-8", errors="replace")
    stripped = text.strip()
    if "json" in kind or stripped[:1] in ("{", "["):
        try:
            return json.loads(stripped)
        except ValueError:
            pass
    return stripped


def _get(url: str, sap: dict | None, key: str | None = None) -> Any:
    """The parsed answer (dict/list for JSON, text otherwise). Raises SapError."""
    if not _is_link(url):
        raise SapError("Only https:// links can be used.")
    full, headers = _with_key(url, sap, key)
    request = urllib.request.Request(full, headers=headers)
    try:
        with _OPEN[0](request, timeout=TIMEOUT_S) as reply:
            body = reply.read(MAX_BYTES + 1)
            kind = str(reply.headers.get("Content-Type") or "") if getattr(reply, "headers", None) else ""
    except urllib.error.HTTPError as exc:
        raise SapError(f"The site said {exc.code}" + (" (check the key)" if exc.code in (401, 403) else "")) from exc
    except Exception as exc:  # noqa: BLE001 (offline, slow, a bad name: all the same to chat)
        raise SapError("The site didn't answer in time" if "timed out" in str(exc).lower()
                       else "The site couldn't be reached") from exc
    if len(body) > MAX_BYTES:
        raise SapError("The site's answer is too big (over 64 KB)")
    return _parse(body, kind.lower())


def read(url: str, sap: dict | None = None, now: float | None = None, fetch: bool = True,
         key: str | None = None) -> tuple[Any, float]:
    """(parsed answer, its time.monotonic()) from the cache while it's fresh, else fetched (fetch=False: the last
    answer however old, never waiting). One fetch at a time per link: others asking meanwhile wait for it.
    Raises SapError."""
    cache_s = (sap or {}).get("cache_s", CACHE_DEFAULT_S)
    now = time.monotonic() if now is None else now
    with _LOCK:
        kept = _CACHE.get(url)
        if kept and (not fetch or now - kept[0] < cache_s):
            return kept[1], kept[0]
        if not fetch:
            raise SapError("Not read yet")
        waiting = _INFLIGHT.get(url)
        if waiting is None:
            _INFLIGHT[url] = threading.Event()
    if waiting is not None:
        waiting.wait(TIMEOUT_S + 1)
        with _LOCK:
            kept = _CACHE.get(url)
        if kept:
            return kept[1], kept[0]
        raise SapError("The site didn't answer in time")
    try:
        parsed = _get(url, sap, key)
        with _LOCK:
            _CACHE[url] = (time.monotonic(), parsed, (sap or {}).get("name", ""))
            if len(_CACHE) > 200:  # quick links with {user} in them: never grows without end
                for old in sorted(_CACHE, key=lambda u: _CACHE[u][0])[:50]:
                    del _CACHE[old]
        if sap and sap.get("name"):
            _track(sap["name"], parsed)
        return parsed, _CACHE[url][0]
    finally:
        with _LOCK:
            _INFLIGHT.pop(url).set()


def flatten(parsed: Any, prefix: str = "", out: dict[str, str] | None = None) -> dict[str, str]:
    """{"rank": {"name": "Gold"}, "rp": 5} -> {"rank.name": "Gold", "rp": "5"}; list items by number
    ("track.0.name"). Text answers are the one field "" (the whole first line)."""
    out = {} if out is None else out
    if len(out) >= FIELDS_MAX:
        return out
    if isinstance(parsed, dict):
        for key, value in parsed.items():
            flatten(value, f"{prefix}.{key}" if prefix else str(key), out)
    elif isinstance(parsed, list):
        for n, value in enumerate(parsed[:20]):
            flatten(value, f"{prefix}.{n}" if prefix else str(n), out)
    elif parsed is None:
        out[prefix] = ""
    elif isinstance(parsed, bool):
        out[prefix] = "yes" if parsed else "no"
    else:
        text = str(parsed)
        out[prefix] = text.strip().splitlines()[0][:QUICK_MAX] if prefix == "" and text.strip() else text
    return out


def _field(parsed: Any, path: str) -> str | None:
    if path == "":
        return flatten(parsed).get("") if not isinstance(parsed, (dict, list)) else None
    node = parsed
    for part in path.split("."):
        if isinstance(node, dict) and part in node:
            node = node[part]
        elif isinstance(node, list) and part.isdigit() and int(part) < len(node):
            node = node[int(part)]
        else:
            return None
    if isinstance(node, (dict, list)):
        return None
    return flatten(node, "x")["x"]


def _number(text: str) -> float | None:
    try:
        return float(str(text).replace(",", "").strip())
    except (TypeError, ValueError):
        return None


def styled(value: str | float, style: str) -> str:
    number = _number(value) if not isinstance(value, (int, float)) else float(value)
    if number is None or (style == "plain" and isinstance(value, str)):
        return str(value)
    whole = number == int(number)
    if style == "plain":
        return str(int(number)) if whole else f"{number:.2f}".rstrip("0").rstrip(".")
    if style == "short" and abs(number) >= 1000:
        for size, mark in ((1e9, "B"), (1e6, "M"), (1e3, "k")):
            if abs(number) >= size:
                return f"{number / size:.1f}".rstrip("0").rstrip(".") + mark
    return f"{int(number):,}" if whole else f"{number:,.2f}".rstrip("0").rstrip(".")


def ago(seconds: float) -> str:
    seconds = max(0, int(seconds))
    if seconds < 60:
        return f"{seconds} s ago"
    if seconds < 3600:
        return f"{seconds // 60} min ago"
    return f"{seconds // 3600} h ago"


# This stream: start values, highs and lows -----------------------------------------------------------------------

class _Stream:
    def __init__(self):
        self.since: float | None = None  # the Go Live these belong to
        self.start: dict[tuple[str, str], float] = {}
        self.high: dict[tuple[str, str], float] = {}
        self.low: dict[tuple[str, str], float] = {}


STREAM = _Stream()


def _live() -> float | None:
    from sprigcast.plugin_hooks import live_for_viewers

    return live_for_viewers()  # a Test Only stream isn't live for chat


def _track(name: str, parsed: Any) -> None:
    """A named Sap's numbers as read now: the stream's first reading is its start; highs and lows follow."""
    since = _live()
    if since is None:
        return
    with _LOCK:
        if STREAM.since != since:
            STREAM.__init__()
            STREAM.since = since
        for path, text in flatten(parsed).items():
            number = _number(text)
            if number is None:
                continue
            key = (name, path)
            STREAM.start.setdefault(key, number)
            STREAM.high[key] = max(STREAM.high.get(key, number), number)
            STREAM.low[key] = min(STREAM.low.get(key, number), number)


def went_live(templates: list[str]) -> None:
    """At Go Live (on a helper thread): read once each Sap a .gained / .start / .high / .low uses, so the start
    values are from the start."""
    wanted = set()
    for text in templates:
        for _, _, inside in spans(text):
            ref, _ = _split_fallback(inside)
            name, _, rest = ref.partition(".")
            if not _is_link(ref) and rest.rsplit(".", 1)[-1] in MODS:
                wanted.add(name.lower())
    saps = _saps()
    for name in sorted(wanted & set(saps)):
        try:
            read(saps[name]["url"], saps[name])
        except SapError as exc:
            log.info("chat bot: Sap %s couldn't be read at Go Live (%s)", name, exc)


# Filling a reply ------------------------------------------------------------------------------------------------

def _hinted(sap: dict, parsed: Any, path: str) -> str:
    """A ready-made Sap's short names (its fields_hint): {sap:apex.rp} reads global.rank.rankScore. A real path
    of the answer wins over a short name."""
    if _field(parsed, path) is not None or not sap.get("preset"):
        return path
    try:
        hint = preset(sap["preset"])["fields_hint"]
    except ValueError:
        return path
    return hint.get(path, path)


_TAG = re.compile(r"<[^>]{0,300}>")


def plain(text: str) -> str:
    """What a site sent, as chat words: tags out, &amp; and friends as their characters, one line."""
    return " ".join(html.unescape(_TAG.sub("", text)).split())


def _one(inside: str, fill_link: Callable[[str], str], fetch: bool, now: float | None,
         ok: Callable[[str], bool] | None = None) -> str:
    """One {sap:...}'s words. ok: the Chat Bot's check of anything a site sent (Auto Mod's blocked words); words
    that fail it are swapped for the fallback, so a site can't make the bot say them."""
    said = _read_one(inside, fill_link, fetch, now)
    if ok is None or not said or ok(said):
        return said
    log.info("chat bot: a Sap's answer held a blocked word, so the fallback was said instead")
    fallback = _split_fallback(inside)[1]
    return "" if fallback is None else fallback.strip()


def _read_one(inside: str, fill_link: Callable[[str], str], fetch: bool, now: float | None) -> str:
    ref, fallback = _split_fallback(inside)
    ref = ref.strip()
    fallback = "" if fallback is None else fallback.strip()
    try:
        if _is_link(ref) or ref.lower().startswith("http://"):  # the quick way
            ref, _, field = ref.partition("#")  # link#field: one field of a link that sends JSON back
            parsed, _ = read(fill_link(ref), None, now, fetch)
            if field:
                value = _field(parsed, field) if isinstance(parsed, (dict, list)) else None
                return plain(value)[:QUICK_MAX] if value else fallback
            text = parsed if isinstance(parsed, str) else json.dumps(parsed, ensure_ascii=False)
            line = text.strip().splitlines()[0] if text.strip() else ""
            return line[:QUICK_MAX] or fallback
        name, _, path = ref.partition(".")
        sap = _saps().get(name.lower())
        if sap is None:
            return fallback or "{sap:" + inside + "}"
        parsed, at = read(sap["url"], sap, now, fetch)
        if path == "age" and _field(parsed, "age") is None:
            return ago((time.monotonic() if now is None else now) - at)
        path = _hinted(sap, parsed, path)
        value = _field(parsed, path)
        mod = ""
        if value is None and "." in path and path.rsplit(".", 1)[1] in MODS:
            path, mod = path.rsplit(".", 1)
            path = _hinted(sap, parsed, path)
            value = _field(parsed, path)
        elif value is None and path in MODS:  # {sap:followers.gained}: a plain-text Sap
            path, mod = "", path
            value = _field(parsed, "")
        if value is None or value == "":
            return fallback
        if not mod:
            return styled(value, sap["style"])
        key = (sap["name"], path)
        with _LOCK:
            seen = {"start": STREAM.start, "high": STREAM.high, "low": STREAM.low,
                    "gained": STREAM.start}[mod].get(key) if STREAM.since == _live() else None
        if seen is None:
            return fallback
        if mod == "gained":
            change = (_number(value) or 0.0) - seen
            return ("+" if change >= 0 else "-") + styled(abs(change), sap["style"])
        return styled(seen, sap["style"])
    except SapError as exc:
        log.info("chat bot: a Sap couldn't be read (%s)", exc)
        return fallback


def fill(template: str, fill_link: Callable[[str], str], fetch: bool = True, now: float | None = None,
         ok: Callable[[str], bool] | None = None) -> str:
    """template with each {sap:...} filled. fill_link fills a quick link's own fill-ins ({user}...) link-safe.
    fetch False (the UI thread): only answers already read; never waits."""
    found = spans(template)
    if not found:
        return template
    out, at = [], 0
    for start, end, inside in found:
        out.append(template[at:start])
        out.append(_one(inside, fill_link, fetch, now, ok))
        at = end
    out.append(template[at:])
    return "".join(out)


def fields(sap: dict | str, key: str = "") -> dict[str, Any]:
    """For the window's field picker and Test (on a helper thread): {"fields": {path: value}, "error": ""}. A fresh
    read every time it's asked (it's what you'll get). sap: a saved Sap's name, a link, or a Sap not saved yet (a
    dict with url, key_in, style) with the key typed for it in key; nothing is saved."""
    unsaved = isinstance(sap, dict)
    if unsaved:
        url = str(sap.get("url") or "").strip()
        sap = {"name": "", "url": url, "key_in": str(sap.get("key_in") or ""),
               "style": sap.get("style") if sap.get("style") in STYLES else "plain", "cache_s": CACHE_DEFAULT_S}
    else:
        name_or_url = str(sap)
        sap = _saps().get(name_or_url.lower())
        url = sap["url"] if sap else name_or_url.strip()
    with _LOCK:
        _CACHE.pop(url, None)
    try:
        parsed, _ = read(url, sap, key=key if unsaved else None)
    except SapError as exc:
        return {"fields": {}, "error": str(exc)}
    found = flatten(parsed)
    if sap:
        found = {k: styled(v, sap["style"]) for k, v in found.items()}
    return {"fields": found, "error": ""}


def reset() -> None:
    """Tests."""
    with _LOCK:
        _CACHE.clear()
        _INFLIGHT.clear()
        STREAM.__init__()
