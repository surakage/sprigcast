"""Scam sites: a free, daily list of phishing domains that Auto Mod's "scam" rule checks chat links against.

The user (2026-12-28): "Any api that is free and could be utilize integrate", after the public-apis review named a
scam link check for Auto Mod. The list is Phishing.Database's phishing-domains-ACTIVE.txt (MIT licence, Mitchell
Krog, Nissar Chababy and contributors), served at phish.co.za with its sha256 on raw.githubusercontent.com. URLhaus
and Google Safe Browsing were left out: both now need a key for every streamer.

Private and light on purpose:

* Chat never leaves the PC. The whole list comes down at most once a day and every check is local, so no link, name
  or word is ever sent to anyone.
* has(host) is the only call Auto Mod makes per line: a few hashes and a binary search in memory, never a file read or
  a download, and False until a list is loaded.
* The list is kept as sorted 8-byte hashes (scam-sites.bin), not as text: about 1.6 MB of memory for 200,000 domains
  where a Python set of strings would take ten times that.
* The sha256 file is fetched first. Same sum as last time: nothing else comes down. A list whose sum doesn't match is
  thrown away (it was caught mid-update), and the last good one stays.
* All fetching, reading and writing happens on a worker (refresh_if_due, update_now); a run never overlaps another.
* Never flagged: the big sites streamers' chat links to every day (NEVER) and anything under them, so a stray entry
  in the list can't time out everyone who posts a YouTube link.

Kept in plugins-data/: scam-sites.bin (the hashes) and scam-sites.json ({"fetched", "tried", "sha256", "count"}).
clear() deletes both. Nothing here is worth a backup: update_now() brings a fresh list back.
The log says counts and how a fetch went: never a host.
"""

from __future__ import annotations

import hashlib
import heapq
import logging
import threading
import time
import urllib.request
from array import array
from bisect import bisect_left
from collections.abc import Callable
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

LIST_URL = "https://phish.co.za/latest/phishing-domains-ACTIVE.txt"
SUM_URL = ("https://raw.githubusercontent.com/Phishing-Database/checksums/refs/heads/master/"
           "phishing-domains-ACTIVE.txt.sha256")
SOURCE = "Phishing.Database (MIT license)"
FILE = "scam-sites.bin"
STATE_FILE = "scam-sites.json"

EVERY_S = 24 * 3600  # a fresh list once a day
RETRY_S = 3600  # after a failed try, wait an hour
TIMEOUT_S = 30.0
MAX_BYTES = 64 * 1024 * 1024  # the list is a few MB; anything this big is not it
MAX_ENTRIES = 2_000_000
PIECE = 20_000  # domains sorted at a time (a few ms each)
MAX_LEVELS = 6  # a host is checked with at most this many of its parents (a.b.c.d.example.com)

# Hosts (and everything under them) never called a scam, whatever the list says.
NEVER = frozenset({
    "twitch.tv", "twitch.com", "youtube.com", "youtu.be", "kick.com", "tiktok.com", "discord.com", "discord.gg",
    "google.com", "goo.gl", "github.com", "githubusercontent.com", "x.com", "twitter.com", "instagram.com",
    "facebook.com", "reddit.com", "wikipedia.org", "microsoft.com", "apple.com", "amazon.com", "steampowered.com",
    "steamcommunity.com", "spotify.com", "imgur.com", "7tv.app", "betterttv.net", "frankerfacez.com",
    "streamelements.com", "streamlabs.com", "ko-fi.com", "patreon.com", "slothbloom.com",
})

_HASHES: array | None = None  # sorted unsigned 64-bit hashes of the loaded list; swapped whole, never changed
_LOCK = threading.Lock()
_BUSY = [False]
_STATE: dict[str, Any] = {}


def _key(host: str) -> int:
    return int.from_bytes(hashlib.blake2b(host.encode("utf-8", "ignore"), digest_size=8).digest(), "big")


def _clean(host: str) -> str:
    host = host.strip().strip(".").lower()
    host = host.removeprefix("www.")
    return host


def _never(host: str) -> bool:
    return any(host == n or host.endswith("." + n) for n in NEVER)


def has(host: str) -> bool:
    """Is this host (bare, lower case, like Auto Mod's) or a parent of it on the loaded scam list? Memory only."""
    hashes = _HASHES
    if not hashes or not host or "." not in host:
        return False
    host = _clean(host)
    if _never(host):
        return False
    parts = host.split(".")
    for n in range(max(0, len(parts) - MAX_LEVELS), len(parts) - 1):  # the host, then each parent down to a.tld
        k = _key(".".join(parts[n:]))
        i = bisect_left(hashes, k)
        if i < len(hashes) and hashes[i] == k:
            return True
    return False


def loaded() -> int:
    """How many domains the list in memory holds (0 = none yet)."""
    hashes = _HASHES
    return len(hashes) if hashes else 0


def status() -> dict[str, Any]:
    """For the Auto Mod page: {"count", "fetched" (time or 0), "source"}."""
    return {"count": loaded() or int(_STATE.get("count", 0) or 0), "fetched": float(_STATE.get("fetched", 0) or 0),
            "source": SOURCE}


# Files ----------------------------------------------------------------------------------------------------------

def _paths() -> tuple[Path | None, Path | None]:
    from sprigcast import community

    return community.data_file(FILE), community.data_file(STATE_FILE)


def _read_state(path: Path | None) -> dict[str, Any]:
    from sprigcast import community

    return community.load_json(path)


def _write_state(path: Path | None, state: dict[str, Any]) -> None:
    from sprigcast import community

    community.save_json(path, state)


def _read_hashes(path: Path | None) -> array | None:
    if path is None or not path.exists():
        return None
    try:
        data = path.read_bytes()
    except OSError:
        return None
    if len(data) % 8:
        return None
    out = array("Q")
    out.frombytes(data)
    return out


def _write_hashes(path: Path | None, hashes: array) -> None:
    if path is None:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".part")
    tmp.write_bytes(hashes.tobytes())
    tmp.replace(path)


# Fetching -------------------------------------------------------------------------------------------------------

def _open(url: str, timeout: float = TIMEOUT_S):
    request = urllib.request.Request(url, headers={"user-agent": "SprigCast"})
    return urllib.request.urlopen(request, timeout=timeout)  # https only, both addresses above


def _fetch_sum(opener: Callable = _open) -> str:
    """The list's sha256 from the checksums file ("<hex> *phishing-domains-ACTIVE.txt"), or "" if it can't be read."""
    with opener(SUM_URL) as response:
        text = response.read(4096).decode("ascii", "ignore")
    word = text.strip().split()[0].lower() if text.strip() else ""
    return word if len(word) == 64 and all(c in "0123456789abcdef" for c in word) else ""


def parse(lines, digest=None) -> array:
    """Sorted, unique hashes of the domains in a list's lines (bytes or str). Comments, blanks, IPs and junk skipped."""
    keys: list[int] = []
    size = 0
    for raw in lines:
        size += len(raw)
        if size > MAX_BYTES:
            raise ValueError("the scam list is far bigger than it should be")
        if digest is not None:
            digest.update(raw if isinstance(raw, bytes) else raw.encode("utf-8"))
        line = raw.decode("utf-8", "ignore") if isinstance(raw, bytes) else raw
        line = line.split("#", 1)[0]
        host = _clean(line)
        if not host or "." not in host or " " in host or "/" in host or host.replace(".", "").isdigit():
            continue
        keys.append(_key(host))
        if len(keys) > MAX_ENTRIES:
            raise ValueError("the scam list has far more entries than it should")
    # Sorted in pieces, then merged: one sorted(set()) of 387,842 held Python, and the window, 440 ms on the 24/7
    # Mac (Maple, build 17). Each piece is a few ms; the merge lets the others run between its steps.
    pieces = [sorted(keys[i:i + PIECE]) for i in range(0, len(keys), PIECE)]
    out, last = array("Q"), None
    for key in heapq.merge(*pieces):
        if key != last:
            out.append(key)
            last = key
    return out


def _fetch_list(want_sum: str, opener: Callable = _open) -> array:
    digest = hashlib.sha256()
    with opener(LIST_URL) as response:
        hashes = parse(response, digest)
    if want_sum and digest.hexdigest() != want_sum:
        raise ValueError("the scam list didn't match its checksum (it was being updated)")
    return hashes


# Keeping it fresh -----------------------------------------------------------------------------------------------

def _due(state: dict[str, Any], now: float) -> bool:
    fetched = float(state.get("fetched", 0) or 0)
    tried = float(state.get("tried", 0) or 0)
    if now - fetched < EVERY_S:
        return False
    return now - tried >= RETRY_S


def refresh(now: float | None = None, force: bool = False, opener: Callable = _open,
            paths: tuple[Path | None, Path | None] | None = None) -> bool:
    """On a worker: load the saved list if none is in memory, then fetch a new one if it is due (or force).
    True if a new list was loaded."""
    global _HASHES
    now = time.time() if now is None else now
    bin_path, state_path = paths if paths is not None else _paths()
    state = _read_state(state_path)
    _STATE.clear()
    _STATE.update(state)
    if _HASHES is None:
        saved = _read_hashes(bin_path)
        if saved is not None:
            _HASHES = saved
            log.info("scam sites: %d domains loaded from disk", len(saved))
    if not force and _HASHES is not None and not _due(state, now):
        return False
    if not force and _HASHES is None and now - float(state.get("tried", 0) or 0) < RETRY_S:
        return False
    state["tried"] = now
    try:
        want = _fetch_sum(opener)
        if want and want == state.get("sha256") and _HASHES is not None:
            state["fetched"] = now
            _write_state(state_path, state)  # (kept, or it stayed due: asked again every minute, day and night)
            _STATE.update(state)
            log.info("scam sites: list unchanged")
            return False
        started = time.monotonic()
        hashes = _fetch_list(want, opener)
        took = 1000 * (time.monotonic() - started)
    except (OSError, ValueError) as exc:  # no network, site down, mid-update: keep the last good list
        log.info("scam sites: couldn't update the list (%s)", type(exc).__name__)
        _write_state(state_path, state)
        _STATE.update(state)
        return False
    _write_hashes(bin_path, hashes)
    _HASHES = hashes
    state.update({"fetched": now, "sha256": want, "count": len(hashes)})
    _write_state(state_path, state)
    _STATE.clear()
    _STATE.update(state)
    log.info("scam sites: %d domains loaded (fetched and sorted in %.0f ms, %d pieces)", len(hashes), took,
             -(-len(hashes) // PIECE))
    return True


def _start(force: bool, run: Callable | None) -> bool:
    with _LOCK:
        if _BUSY[0]:
            return False
        _BUSY[0] = True

    def job():
        try:
            return refresh(force=force)
        finally:
            _BUSY[0] = False

    if run is None:
        from sprigcast.core import workers

        run = workers.run
    try:
        run(job, name="scam sites")
    except Exception:
        _BUSY[0] = False
        raise
    return True


def refresh_if_due(now: float | None = None, run: Callable | None = None) -> bool:
    """Cheap, for a once-a-minute tick: starts a worker when nothing is loaded yet or a day has passed. True if it
    started one. Only Auto Mod's "scam" rule being on should call it, so a streamer who doesn't use it downloads
    nothing."""
    now = time.time() if now is None else now
    if _BUSY[0]:
        return False
    if _STATE:
        if _HASHES is not None and not _due(_STATE, now):
            return False
        if _HASHES is None and now - float(_STATE.get("tried", 0) or 0) < RETRY_S:
            return False
    return _start(False, run)


def update_now(run: Callable | None = None) -> bool:
    """The page's Update now: fetch the list again whatever the time (still one run at a time)."""
    return _start(True, run)


def clear(paths: tuple[Path | None, Path | None] | None = None) -> None:
    """Forget the list and delete its files. Auto Mod's "scam" rule then matches nothing until the next refresh."""
    global _HASHES
    _HASHES = None
    _STATE.clear()
    for path in (paths if paths is not None else _paths()):
        if path is not None:
            try:
                path.unlink()
            except FileNotFoundError:
                pass
            except OSError:
                log.info("scam sites: couldn't delete a file")
    log.info("scam sites: list cleared")
