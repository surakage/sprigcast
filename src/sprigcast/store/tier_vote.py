"""Tier Vote: chat ranks things together, one at a time, into tiers on your stream (Twitch, YouTube and Kick).

Add Tier Vote (+ → Plugins → Tier Vote): it gets a sprig of its own with the tier list. Lists: one a row, a topic
and its items with commas between (up to 12 items). Each item comes up in turn; chat votes by typing a tier letter (S, A,
B, C, D or F) on its own, or !tier S. When Vote Time ends the item goes to the tier most of chat picked (a tie goes
to the middle of the tied ones) and everyone who picked that tier gets Leaves (Chat Bot points) for reading the room.
After the last item the finished list stays up; Restart On Its Own starts the next list after a pause, else it waits
for you. A month's board counts who matched chat the most; each viewer's best list is kept too. An item nobody
voted on is left off the list. How Chat Votes can ask for !tier S only, so a lone "F" in chat isn't a vote.

Pictures: Pictures Folder gives each item its picture: one named like the item ("popcorn.png" for popcorn, or
"Ice Cream.jpg"). SprigCast's own pictures (assets/tier_vote) fill in for an item your folder doesn't have. An
item with no picture shows as its name. Lists can be anything: shows, movies, anime, characters, food.

Your own lists, two ways: type them in Lists (a topic and its items), or make a folder inside the Pictures Folder
and drop pictures in it: the folder's name is the topic and each picture's name is an item ("My Games/Zelda.png"),
up to 12, no typing. Folder lists play along with the typed ones.

Find Pictures Online (Any Picture at first; user's choice 2026-12-23): for an item with no picture of yours, SprigCast looks its name and the list's
topic up on Wikipedia, once, on a worker, and keeps the small picture it finds (plugins-data/tier_vote_pictures, the
newest 400). "Free Pictures Only" takes only pictures under a free licence; "Any Picture" takes posters and cover
art too, which are copyrighted: none of them ships with SprigCast, and showing them is the streamer's choice. The
card says "Pictures: Wikipedia" while one shows.

My Pick Against Chat: your own tier for each item (a hotkey or Stream Deck key for each tier, or !tier S typed by
you) stays hidden and isn't counted with chat; when the item lands its chip shows a tick where you agreed or your
letter where you didn't, and the end counts how often you matched. With no vote from chat, your pick places it.

The finished list is saved as a picture (your recordings folder → Tier Lists) when Save Finished Lists is on.

Viewers Suggest Items: !tier ask <topic> (or Ask Chat for Ideas) opens ideas for a list; viewers type !suggest and
their idea. Nothing shows on stream until you or a moderator lets it in: !tier ok <item>, !tier ok all, !tier no
<item>. With two or more in, that list plays next. Each idea that comes in rings SprigCast's own alert (only you
see and hear it) and counts in "waiting for you".

Controls (right-click, Tools → Hotkeys → Plugins, the Stream Deck's Run action, the phone's deck, apps):
tiervote.get, tiervote.start (the next list now, or {"list": "Snacks"} for one by name; also before you go live, to
try it), tiervote.next (place this item now), tiervote.stop, tiervote.pick ({"tier": "S"}: your own pick),
tiervote.ask ({"topic": "Pizza toppings"}), tiervote.approve ({"item": "pineapple"}, or every idea with no item).
Moderators: !tier start (or !tier start snacks), !tier next, !tier stop, !tier ask, !tier ok, !tier no.

Light: it reads the chat SprigCast already has once a second, only while the leaf is in your garden. The card draws
30 pictures a second only while an item flies to its tier, 20 while vote bars grow, 5 while only the time bar runs
down, none between lists. The list itself is drawn once and kept; a moving bar draws only the vote panel over it.
An item's picture is read once and kept small.

A SprigCast store plugin: add it from Tools → Plugin store.
"""

from __future__ import annotations

import functools
import hashlib
import json
import logging
import math
import queue
import random
import threading
import time
import urllib.parse
import urllib.request
from collections import Counter
from pathlib import Path
from collections.abc import Callable
from typing import Any

import numpy as np

from sprigcast import community, needs_you, stream_games as sg
from sprigcast.chat.feed import CHAT_READERS, FEED
from sprigcast.control.native import register_action
from sprigcast.core import painted
from sprigcast.core.source import Source, register

log = logging.getLogger(__name__)

PLUGIN = {"id": "tier_vote", "name": "Tier Vote", "version": 92, "adds": "Source",
          "platforms": ("twitch", "youtube", "kick"),
          "works_with": "Chat on Twitch, YouTube and Kick",
          "about": "Chat ranks things into S to F tiers together, one item at a time, on your stream.",
          "new": "Quick Start opens the Tier Board, and I Drag picks its First List there. Your own tiers: name, color, "
                 "reorder, add or remove them (2 to 10) in the step The Tiers."}

KIND = "tier_vote"
CHAT_READERS.add(KIND)
W, H = 1280, 720
TIERS = ("S", "A", "B", "C", "D", "F")
TIER_COLORS = ("#ff6b6b", "#f2b84b", "#f5e06b", "#8fd16a", "#6bc5f2", "#b18cf2")
MORE_COLORS = ("#ff7eb6", "#4fd1c5", "#f58a5a", "#3d5a99")  # for a seventh tier and on (Add takes the next unused)
TIER_TEXT = "\n".join(f"{t} | {c}" for t, c in zip(TIERS, TIER_COLORS))  # the "tiers" setting: a line a tier
FEWEST_TIERS, MOST_TIERS, TIER_LETTERS = 2, 10, 12
Tiers = list[tuple[str, str]]  # (name, color), the top tier first
START_TIERS: Tiers = list(zip(TIERS, TIER_COLORS))
MOST_ITEMS = 12
SLIDE_S, FLY_S = 0.45, 0.75  # a vote bar growing, and an item flying to its tier
BAR_RATE, SLIDE_RATE = 5, 20  # pictures a second while only the time bar moves, and while vote bars grow
LISTS = ("Snacks | Chips, Popcorn, Cookies, Pretzels, Fruit, Ice Cream, Candy, Cheese\n"
         "Pets | Dog, Cat, Rabbit, Hamster, Fish, Parrot, Turtle, Snake\n"
         "Seasons and Weather | Spring, Summer, Autumn, Winter, Rain, Snow, Thunder, Fog\n"
         "Breakfast | Pancakes, Waffles, Cereal, Toast, Eggs, Bagel, Oatmeal, Smoothie\n"
         "Fruit | Apple, Banana, Orange, Strawberry, Grapes, Watermelon, Pineapple, Mango\n"
         "Fast Food | Burger, Pizza, Hot Dog, Fries, Taco, Sushi, Fried Chicken, Burrito\n"
         "Movies | Titanic, Jaws, Shrek, The Matrix, Toy Story, Jurassic Park, Frozen, Star Wars\n"
         "TV Shows | The Office, Friends, Breaking Bad, Stranger Things, The Simpsons, Game of Thrones, "
         "SpongeBob SquarePants, Seinfeld\n"
         "Anime | Naruto, One Piece, Dragon Ball Z, Attack on Titan, Pokémon, Sailor Moon, Death Note, "
         "My Hero Academia\n"
         "Video Game Characters | Mario, Sonic, Pikachu, Link, Kirby, Donkey Kong, Pac-Man, Lara Croft\n"
         "Game Genres | Platformer, Puzzle, Racing, Shooter, Farming, Horror, Rhythm, Strategy")
PICTURE_TYPES = (".png", ".jpg", ".jpeg", ".webp")
ART = Path(__file__).resolve().parent / "assets" / "tier_vote"
STREAMER = {"broadcaster", "owner"}
MOST_IDEAS = 30


def lists_of(text: str) -> list[tuple[str, list[str]]]:
    out = []
    for line in str(text or "").splitlines():
        topic, _, items = line.partition("|") if "|" in line else line.partition(":")
        names = [i.strip() for i in items.split(",") if i.strip()][:MOST_ITEMS]
        if topic.strip() and len(names) >= 2:
            out.append((topic.strip()[:40], [n[:28] for n in names]))
    return out


def tiers_of(text: Any) -> Tiers:
    """The streamer's tiers from the "tiers" setting ("Name | #color" lines): 2 to 10, names of 12 letters at most
    and no two alike (capitals ignored). Anything less than two good lines: S to F."""
    out: Tiers = []
    for line in str(text or "").splitlines():
        name, _, color = line.partition("|")
        name, color = " ".join(name.split())[:TIER_LETTERS].strip(), color.strip().lower()
        if not name or name.lower() in {n.lower() for n, _c in out}:
            continue
        if not (len(color) == 7 and color[0] == "#" and all(c in "0123456789abcdef" for c in color[1:])):
            color = next_color(out)
        out.append((name, color))
    return out[:MOST_TIERS] if len(out) >= FEWEST_TIERS else list(START_TIERS)


def next_color(tiers: Tiers) -> str:
    """The first color no tier has yet, for a tier that's added."""
    used = {c for _n, c in tiers}
    return next((c for c in (*TIER_COLORS, *MORE_COLORS) if c not in used), TIER_COLORS[len(tiers) % len(TIER_COLORS)])


def tier_text(tiers: Tiers) -> str:
    return "\n".join(f"{name} | {color}" for name, color in tiers)


def names_of(tiers: Tiers | None) -> tuple[str, ...]:
    return tuple(name for name, _color in tiers) if tiers else TIERS


def name_ink(color: str) -> str:
    """A tier's color for its name written on a dark panel: a dark color (navy) is lifted until it reads."""
    if dark_words(color):
        return color
    r, g, b = (int(color[i:i + 2], 16) for i in (1, 3, 5))
    return "#" + "".join(f"{round(c + (255 - c) * 0.45):02x}" for c in (r, g, b))


def dark_words(color: str) -> bool:
    """Words on this tier color read better dark (else white)."""
    try:
        r, g, b = (int(color[i:i + 2], 16) for i in (1, 3, 5))
    except (ValueError, IndexError):
        return True
    return (0.299 * r + 0.587 * g + 0.114 * b) > 140


def vote_of(text: str, how: str = "letters", tiers: tuple[str, ...] = TIERS) -> str:
    """"S" from "s", "S!", "!tier s"; "" for anything else. With how "command" only "!tier s" is a vote. A tier is
    voted for by its name or its row's number, capitals ignored; a tier named with a number wins over a row."""
    words = " ".join(str(text or "").split()).lower()
    if how == "command" and not words.startswith("!tier"):
        return ""
    words = words.removeprefix("!tier").strip(" !.?")
    named = next((t for t in tiers if t.lower() == words), "")
    if named or not words.isdigit():
        return named
    return tiers[int(words) - 1] if 1 <= int(words) <= len(tiers) else ""


def winner_of(votes: dict[str, str], tiers: tuple[str, ...] = TIERS) -> str:
    """The tier most picked; a tie goes to the middle of the tied tiers (rounded toward the higher one)."""
    counts = Counter(t for t in votes.values() if t in tiers)
    if not counts:
        return ""
    most = max(counts.values())
    tied = sorted((tiers.index(t) for t, n in counts.items() if n == most))
    return tiers[tied[(len(tied) - 1) // 2]]


def average_of(votes: dict[str, str], tiers: tuple[str, ...] = TIERS) -> str:
    """The tier nearest the average of every vote (the first is the top; a tie between two tiers goes to the
    higher), so a split chat lands an item between its camps."""
    places = [tiers.index(t) for t in votes.values() if t in tiers]
    if not places:
        return ""
    return tiers[math.ceil(sum(places) / len(places) - 0.5)]


# Pictures -------------------------------------------------------------------------------------------------------

def _art_folder() -> Path:
    if ART.is_dir():
        return ART
    from sprigcast import plugin_store  # installed in the plugins folder: the art stays with SprigCast

    return plugin_store.STORE_DIR / "assets" / "tier_vote"


def _files(folder: Path) -> dict[str, str]:
    """{plain name: file} of a folder's pictures ("Ice Cream.png" is ice cream's)."""
    try:
        found = sorted(p for p in folder.iterdir() if p.suffix.lower() in PICTURE_TYPES)[:400]
    except OSError:
        return {}
    return {sg.plain(p.stem.replace("_", " ").replace("-", " ")): str(p) for p in found}


def folder_lists(settings: dict[str, Any]) -> list[tuple[str, list[str]]]:
    """The lists made by folders of pictures inside the Pictures Folder: (folder's name, its pictures' names)."""
    own = str(settings.get("folder") or "").strip()
    if not own or not settings.get("pictures", True):
        return []
    try:
        folders = sorted((p for p in Path(own).expanduser().iterdir() if p.is_dir()), key=lambda p: p.name.lower())[:40]
    except OSError:
        return []
    out = []
    for folder in folders:
        try:
            names = sorted((p.stem.replace("_", " ").strip() for p in folder.iterdir()
                            if p.suffix.lower() in PICTURE_TYPES), key=str.lower)
        except OSError:
            continue
        names = [n[:28] for n in dict.fromkeys(names) if n][:MOST_ITEMS]
        if len(names) >= 2:
            out.append((folder.name[:40], names))
    return out


def _own_pictures(topic: str = "") -> Path | None:
    """Where the pictures picked in the settings' list editor are kept (SprigCast's own data, a folder a list)."""
    base = community.data_file("tier_vote_own")
    if base is None:
        return None
    name = "".join(c if c.isalnum() or c in " -_" else "_" for c in sg.plain(topic)).strip()
    return base / name if topic else base


def picture_of(topic: str, item: str) -> str:
    """The picture picked for an item in the list editor, or the one in SprigCast's own art, or ""."""
    folder = _own_pictures(topic)
    mine = _files(folder) if folder is not None and folder.is_dir() else {}
    return mine.get(sg.plain(item)) or _files(_art_folder()).get(sg.plain(item)) or ""


def keep_picture(topic: str, item: str, source) -> str:
    """Keep a picked (or pasted) picture as this item's, small: the file kept."""
    from sprigcast.app.list_cards import kept_picture

    folder = _own_pictures(topic)
    if folder is None or not sg.plain(item):
        return ""
    name = "".join(c if c.isalnum() or c in " -_" else "_" for c in item).strip() or "item"
    kept = kept_picture(source, folder / f"{name}.png")
    return kept


def art_of(items: list[str], settings: dict[str, Any], topic: str = "") -> dict[str, str]:
    """{item: picture file} for the items that have one: the streamer's folder first, then SprigCast's own, then
    one found online before (only with Find Pictures Online on; looking one up is find_pictures' job)."""
    if not settings.get("pictures", True):
        return {}
    own = str(settings.get("folder") or "").strip()
    mine = _files(Path(own).expanduser()) if own else {}
    if own and topic:  # the list's own folder of pictures first
        try:
            inside = [p for p in Path(own).expanduser().iterdir() if p.is_dir() and sg.plain(p.name) == sg.plain(topic)]
        except OSError:
            inside = []
        for folder in inside[:1]:
            mine = {**mine, **_files(folder)}
    ours = _files(_art_folder())
    picked = _own_pictures(topic) if topic else None  # the ones picked in the list editor come first
    chosen = _files(picked) if picked is not None and picked.is_dir() else {}
    how, out = find_how(settings), {}
    for item in items:
        file = chosen.get(sg.plain(item)) or mine.get(sg.plain(item)) or ours.get(sg.plain(item))
        if not file and how != "off":
            kept = _kept(item, topic, how)
            file = str(kept) if kept is not None and kept.is_file() else ""
        if file:
            out[item] = file
    return out


# Pictures found online ------------------------------------------------------------------------------------------

WIKI = "https://en.wikipedia.org/w/api.php"
PICTURE_HOST = "upload.wikimedia.org"  # the only place a found picture is fetched from
MOST_KEPT, MISS_DAYS = 400, 7
FOUND: queue.SimpleQueue = queue.SimpleQueue()  # (topic, item, file) from the worker to the next tick
_FINDING = threading.Lock()


def find_how(settings: dict[str, Any]) -> str:
    how = str(settings.get("find_online") or "any")
    return how if how in ("free", "any") and settings.get("pictures", True) else "off"


def _kept(item: str, topic: str, how: str) -> Path | None:
    """Where this item's found picture is kept (free and any are kept apart, so free never shows a poster)."""
    base = community.data_file("tier_vote_pictures")
    if base is None:
        return None
    name = hashlib.sha1(f"{sg.plain(topic)}|{sg.plain(item)}|{how}".encode()).hexdigest()[:24]  # noqa: S324
    return base / f"{name}.jpg"


def _get(url: str) -> bytes:
    from sprigcast import __version__

    request = urllib.request.Request(url, headers={"User-Agent": f"SprigCast/{__version__} (Tier Vote pictures)"})
    with urllib.request.urlopen(request, timeout=10) as reply:  # noqa: S310 (Wikipedia and its picture host only)
        return reply.read(3_000_000)


def picture_link(item: str, topic: str, how: str, get: Callable[[str], bytes] = _get) -> str:
    """The link of Wikipedia's small picture for an item ("" when it has none): the item with its topic first
    ("Titanic Movies" finds the film), then the item alone."""
    for words in dict.fromkeys((f"{item} {topic}".strip(), item)):
        ask = urllib.parse.urlencode({
            "action": "query", "format": "json", "generator": "search", "gsrsearch": words, "gsrlimit": 3,
            "prop": "pageimages", "piprop": "thumbnail", "pithumbsize": 330,
            "pilicense": "any" if how == "any" else "free"})
        pages = (json.loads(get(f"{WIKI}?{ask}")).get("query") or {}).get("pages") or {}
        for page in sorted(pages.values(), key=lambda p: p.get("index", 99)):
            link = str((page.get("thumbnail") or {}).get("source") or "")
            if urllib.parse.urlsplit(link).scheme == "https" and urllib.parse.urlsplit(link).hostname == PICTURE_HOST:
                return link
    return ""


GAP_S, MOST_WAIT_S, TRIES = 1.2, 90.0, 3  # between two requests, the longest wait when told to slow down, tries


def _patient(get: Callable[[str], bytes], still: Callable[[], bool], wait: Callable[[float], None]):
    """get, kept gentle: never two requests closer than GAP_S, and when Wikipedia says "429 Too Many Requests" (or
    503) it waits as long as Retry-After asks, then asks again (Dew, 0.7 test build 4: five quick lookups got a 429
    and the rest of the list went without pictures)."""
    import urllib.error

    last = [0.0]

    def ask(url: str) -> bytes:
        for attempt in range(TRIES):
            wait(max(0.0, last[0] + GAP_S - time.monotonic()))
            try:
                return get(url)
            except urllib.error.HTTPError as exc:
                if exc.code not in (429, 503) or attempt == TRIES - 1 or not still():
                    raise
                try:
                    pause = float(exc.headers.get("Retry-After") or 0)
                except (TypeError, ValueError):
                    pause = 0.0
                pause = min(MOST_WAIT_S, max(5.0 * (attempt + 1), pause))
                log.info("tier vote: Wikipedia asked to slow down, waiting %.0f s", pause)
                wait(pause)
            finally:
                last[0] = time.monotonic()
        raise OSError("no answer")

    return ask


def find_pictures(items: list[str], topic: str, how: str, get: Callable[[str], bytes] = _get,
                  still: Callable[[], bool] = lambda: True, wait: Callable[[float], None] = time.sleep) -> None:
    """Look up and keep a picture for each item (a worker's job; one list at a time). An item with none is marked,
    so it isn't asked for again for a week."""
    ask, file = _patient(get, still, wait), None
    for item in items:
        file = _kept(item, topic, how)
        if file is None or not still():
            return
        miss = file.with_suffix(".none")
        try:
            if file.is_file() or (miss.is_file() and time.time() - miss.stat().st_mtime < MISS_DAYS * 86400):
                continue
            file.parent.mkdir(parents=True, exist_ok=True)
            link = picture_link(item, topic, how, ask)
            if not link:
                miss.write_bytes(b"")
                continue
            part = file.with_suffix(".part")
            part.write_bytes(ask(link))
            part.replace(file)
            FOUND.put((topic, item, str(file)))
        except Exception as exc:  # noqa: BLE001
            log.info("tier vote: no picture found online for %r (%s); the rest wait for the next list", item, exc)
            return  # offline, or still asked to slow down
    _prune(file.parent if file is not None else None)


def _prune(folder: Path | None) -> None:
    try:
        kept = sorted(folder.glob("*.jpg"), key=lambda p: p.stat().st_mtime) if folder is not None else []
        for old in kept[:-MOST_KEPT]:
            old.unlink(missing_ok=True)
    except OSError:
        pass


def _find_later(items: list[str], topic: str, how: str) -> None:
    def run() -> None:
        if not _FINDING.acquire(blocking=False):
            return
        try:
            find_pictures(items, topic, how, still=lambda: GAME.topic == topic and GAME.state != "stopped")
        finally:
            _FINDING.release()

    threading.Thread(target=run, name="tier-vote-pictures", daemon=True).start()


_ART: dict[tuple[str, int, int], Any] = {}  # (file, width, height) -> the picture at that size, read once
_SHAPES: dict[str, float] = {}  # file -> how wide its tile is for its height
SHAPES = (0.62, 1.78)  # the narrowest and widest tile: a poster to a wide screenshot; past these the edges are cut


def _shape(file: str) -> float:
    """How wide the picture's tile is for its height: the picture's own shape, so a poster stays tall and a wide
    logo stays wide and neither is cut (only the file's header is read, once)."""
    if file not in _SHAPES:
        from PySide6.QtGui import QImageReader

        if len(_SHAPES) > 400:
            _SHAPES.clear()
        reader = QImageReader(file)
        reader.setAutoTransform(True)
        size = reader.size()
        turned = bool(reader.transformation() & reader.transformation().TransformationRotate90)
        w, h = (size.height(), size.width()) if turned else (size.width(), size.height())
        _SHAPES[file] = min(SHAPES[1], max(SHAPES[0], w / h)) if w > 0 and h > 0 else 1.0
    return _SHAPES[file]


BIG = (236.0, 148.0)  # the room for the picture on the vote panel


def _box(file: str) -> tuple[float, float]:
    """The picture's size on the vote panel: as big as fits there, in its own shape."""
    shape = _shape(file)
    tall = min(BIG[1], BIG[0] / shape)
    return tall * shape, tall


def _picture(file: str, w: int, h: int):
    """The picture at `w` by `h`, scaled evenly to fill it and its overhang cut (None when it can't be read)."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImageReader

    w, h = max(1, w), max(1, h)
    key = (file, w, h)
    if key not in _ART:
        if len(_ART) > 96:
            _ART.clear()
        reader = QImageReader(file)
        reader.setAutoTransform(True)
        image = reader.read()
        if not image.isNull():
            image = image.scaled(w, h, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                                 Qt.TransformationMode.SmoothTransformation)
            image = image.copy((image.width() - w) // 2, (image.height() - h) // 2, w, h)
        _ART[key] = None if image.isNull() else image
    return _ART[key]


# Viewers' ideas -------------------------------------------------------------------------------------------------

class Ideas:
    """Items viewers suggest for a list. None shows on stream until the streamer or a moderator lets it in."""

    def __init__(self):
        self.topic, self.open = "", False
        self.waiting: dict[str, tuple[str, str, str]] = {}  # viewer key -> (item, viewer name, plain item)
        self.inside: list[str] = []
        self.by: dict[str, tuple[str, str]] = {}  # item let in -> (viewer key, viewer name)

    def ask(self, topic: str) -> None:
        self.__init__()
        self.topic, self.open = (topic.strip() or "Chat's Picks")[:40], True

    def suggest(self, key: str, name: str, item: str) -> bool:
        item = " ".join(item.split())[:28]
        same = sg.plain(item)
        if not self.open or not same or same in {sg.plain(i) for i in self.inside} \
                or any(k != key and w[2] == same for k, w in self.waiting.items()):
            return False
        if key not in self.waiting and len(self.waiting) >= MOST_IDEAS:
            return False
        self.waiting[key] = (item, name, same)  # one idea each: a new one replaces theirs
        return True

    def let_in(self, item: str = "") -> list[tuple[str, str, str]]:
        """Let one idea in (by its words), or all of them: [(item, viewer key, viewer name)]."""
        same, out = sg.plain(item), []
        for key, (words, name, plain) in list(self.waiting.items()):
            if len(self.inside) >= MOST_ITEMS:
                break
            if not same or plain == same:
                del self.waiting[key]
                self.inside.append(words)
                self.by[words] = (key, name)
                out.append((words, key, name))
        if same and not out and self.open and len(self.inside) < MOST_ITEMS \
                and same not in {sg.plain(i) for i in self.inside}:
            self.inside.append(" ".join(item.split())[:28])  # the streamer's own item
        if len(self.inside) >= MOST_ITEMS:
            self.open = False
        return out

    def drop(self, item: str) -> bool:
        same = sg.plain(item)
        gone = [k for k, w in self.waiting.items() if w[2] == same]
        for key in gone:
            del self.waiting[key]
        kept = [i for i in self.inside if sg.plain(i) != same]
        gone_in, self.inside = len(kept) != len(self.inside), kept
        return bool(gone) or gone_in

    def ready(self) -> bool:
        return len(self.inside) >= 2


class Game:
    def __init__(self):
        self.state = "stopped"  # "voting", "ranking" (the streamer's own), "done" (the list stays), "waiting", "stopped"
        self.mine = False  # this list is the streamer's own: dragged into tiers by hand, no votes
        self.tray: list[str] = []  # the streamer's own list: items not in a tier yet
        self.held_left: float | None = None  # paused: the seconds this item had left
        self.list_index = -1
        self.topic = ""
        self.items: list[str] = []
        self.at = 0  # the item being voted on
        self.tiers: Tiers = list(START_TIERS)  # this list's tiers, as they were when it started
        self.placed: dict[str, list[str]] = {t: [] for t in TIERS}
        self.skipped: list[str] = []  # nobody voted on these
        self.votes: dict[str, str] = {}
        self.names: dict[str, tuple[str, str]] = {}
        self.ends = 0.0
        self.next_at: float | None = None
        self.matches: dict[str, int] = {}  # this list: key -> items they matched chat on
        self.version = 0
        self.opened = 0.0  # when this item came up
        self.before: dict[str, int] = {}  # the bars before the newest votes, and when those came
        self.voted_at = 0.0
        self.landed: tuple[str, str, float] | None = None  # the item placed last: (item, tier, when)
        self.pick = ""  # the streamer's own tier for this item
        self.picks: dict[str, str] = {}  # item -> the streamer's tier, once it has landed
        self.done_at = 0.0
        self.art: dict[str, str] = {}
        self.art_from: tuple = ()
        self.credit, self.credit_for = False, None

    def start(self, lists: list[tuple[str, list[str]]], now: float, settings: dict[str, Any],
              which: str = "", rng: random.Random | None = None) -> bool:
        if not lists:
            return False
        named = [i for i, (topic, _items) in enumerate(lists) if which and sg.plain(topic) == sg.plain(which)]
        if which.strip().isdigit() and 1 <= int(which) <= len(lists):
            named = [int(which) - 1]
        if named:
            self.list_index = named[0]
        elif settings.get("order") == "shuffle" and len(lists) > 1:
            others = [i for i in range(len(lists)) if i != self.list_index]
            self.list_index = (rng or random).choice(others)
        else:
            self.list_index = (self.list_index + 1) % len(lists)
        return self.play(*lists[self.list_index], now, settings)

    def play(self, topic: str, items: list[str], now: float, settings: dict[str, Any]) -> bool:
        self.topic, self.items = topic, list(items)
        self.tiers = tiers_of(settings.get("tiers"))
        self.at, self.placed, self.matches, self.landed = 0, {t: [] for t in self.rows}, {}, None
        self.skipped, self.picks, self.art_from = [], {}, ()
        self.mine, self.tray, self.held_left = settings.get("mode") == "mine", [], None
        if self.mine:  # every item waits in the tray; no clock and no votes
            self.state, self.tray, self.votes, self.next_at, self.pick = "ranking", list(items), {}, None, ""
            self.version += 1
        else:
            self._open(now, settings)
        return True

    @property
    def rows(self) -> tuple[str, ...]:
        return names_of(self.tiers)

    def retier(self, tiers: Tiers) -> bool:
        """The streamer changed the tiers while sorting their own list. The same count: each row keeps its items
        (a new name or color). Another count: a tier keeps its items by name, and a removed tier's go back to the
        tray (chat's list keeps the tiers it started with: a change there starts with the next list)."""
        if tiers == self.tiers:
            return False
        old, new = self.rows, names_of(tiers)
        if len(old) == len(new):
            placed = {n: self.placed.get(o, []) for o, n in zip(old, new)}
            renamed = dict(zip(old, new))
        else:
            by_name = {o.lower(): o for o in old}
            renamed = {by_name[n.lower()]: n for n in new if n.lower() in by_name}
            placed = {n: [] for n in new}
            for o, n in renamed.items():
                placed[n] = self.placed.get(o, [])
            for o in old:
                if o not in renamed:
                    self.tray += self.placed.get(o, [])
                    if self.placed.get(o) and self.state == "waiting":
                        self.state = "ranking"
        self.picks = {i: renamed[t] for i, t in self.picks.items() if t in renamed}
        self.tiers, self.placed, self.landed = list(tiers), placed, None
        self.version += 1
        return True

    # The streamer's own list ----------------------------------------------------------------------------------

    def move(self, item: str, tier: str, at: int | None = None, now: float = 0.0) -> bool:
        """The streamer puts an item in a tier (at a place in it, or its end), or back in the tray with no tier.
        Works while ranking and after Finish (a second thought)."""
        if self.state not in ("ranking", "voting", "done", "waiting") or tier not in (*self.rows, ""):
            return False
        item = next((i for i in self.items if sg.plain(i) == sg.plain(item)), "")
        was = next((t for t in self.rows if item in self.placed[t]), "")
        if not item or not (self.mine or (was and tier)):  # chat's list: only a placed item moves, row to row
            return False
        old = self.placed[was].index(item) if was else -1
        if was:
            self.placed[was].remove(item)
        elif item in self.tray:
            self.tray.remove(item)
        if tier:
            row = self.placed[tier]
            if at is not None and was == tier and at > old:
                at -= 1  # it left a place before the one it's dropped on
            where = len(row) if at is None else max(0, min(int(at), len(row)))
            row.insert(where, item)
            self.landed = (item, tier, now) if not was and where == len(row) - 1 and self.state == "ranking" else None
        else:
            self.tray.append(item)
            self.landed = None
            if self.state == "waiting":
                self.state = "ranking"  # a finished list with an item taken back out is being sorted again
        self.version += 1
        return True

    def finish(self, now: float) -> bool:
        """The streamer's list is done (what's still in the tray is left off)."""
        if not self.mine or self.state != "ranking":
            return False
        self.state, self.done_at, self.skipped, self.next_at = "waiting", now, list(self.tray), None
        self.version += 1
        return True

    # Pause, Resume, Skip ------------------------------------------------------------------------------------------

    def pause(self, now: float) -> bool:
        if self.state != "voting" or self.held_left is not None:
            return False
        self.held_left = max(0.0, self.ends - now)
        self.version += 1
        return True

    def resume(self, now: float) -> bool:
        if self.state != "voting" or self.held_left is None:
            return False
        whole = self.ends - self.opened
        self.ends, self.held_left = now + self.held_left, None
        self.opened = self.ends - whole  # the time bar goes on from where it stopped
        self.version += 1
        return True

    def skip(self, now: float, settings: dict[str, Any]) -> bool:
        """This item is left off the list, whatever its votes."""
        if self.state != "voting":
            return False
        self.votes, self.pick = {}, ""
        self.place(now, settings)
        return True

    def _open(self, now: float, settings: dict[str, Any]) -> None:
        self.state, self.votes, self.next_at, self.pick = "voting", {}, None, ""
        self.opened, self.before, self.voted_at, self.held_left = now, {}, now, None
        self.ends = now + max(5, int(settings.get("vote_s", 20) or 20))
        self.version += 1

    def vote(self, key: str, name: str, place: str, tier: str) -> bool:
        if self.state != "voting" or not tier:
            return False
        changed = self.votes.get(key) != tier
        self.votes[key] = tier  # a viewer can change their mind until time's up
        self.names[key] = (name, place)
        if changed:
            self.version += 1
        return changed

    def my_pick(self, tier: str) -> bool:
        if self.state != "voting" or tier not in self.rows:
            return False
        self.pick = tier
        self.version += 1
        return True

    def place(self, now: float, settings: dict[str, Any]) -> tuple[str, str, list[str]]:
        """Time's up on this item: (item, tier, the keys that matched). No vote and no pick: no tier, it's left off."""
        item = self.items[self.at]
        tier = (average_of if settings.get("score") == "average" else winner_of)(self.votes, self.rows) or self.pick
        if tier:
            self.placed[tier].append(item)
            if self.pick:
                self.picks[item] = self.pick
        else:
            self.skipped.append(item)
        self.landed = (item, tier, now)
        matched = [k for k, t in self.votes.items() if t == tier]
        for key in matched:
            self.matches[key] = self.matches.get(key, 0) + 1
        self.at += 1
        if self.at < len(self.items):
            self._open(now, settings)
        else:
            self.state, self.done_at, self.pick = "done", now, ""
            self.next_at = now + max(5, int(settings.get("next_s", 30) or 30)) \
                if settings.get("auto_restart", True) else None
            if self.next_at is None:
                self.state = "waiting"
            self.version += 1
        return item, tier, matched

    def agreed(self) -> tuple[int, int]:
        """(items the streamer put where chat did, items the streamer picked)."""
        where = {item: tier for tier, items in self.placed.items() for item in items}
        return sum(1 for item, tier in self.picks.items() if where.get(item) == tier), len(self.picks)

    def stop(self) -> None:
        self.state, self.next_at, self.pick = "stopped", None, ""
        self.version += 1


GAME = Game()
IDEAS = Ideas()
BOARD = sg.account_board("tier_vote.json")
READER = sg.ChatReader()
_STATE: dict[str, Any] = {"held": False}


def _lists(settings: dict[str, Any]) -> list[tuple[str, list[str]]]:
    typed = lists_of(settings.get("lists") or LISTS)
    taken = {sg.plain(topic) for topic, _items in typed}
    return typed + [(topic, items) for topic, items in folder_lists(settings) if sg.plain(topic) not in taken]


def first_lists(settings: dict[str, Any]) -> list[tuple[str, str]]:
    """What First List offers: every list there is now, by its name (typed ones, then the Pictures Folder's)."""
    try:
        return [(topic, topic) for topic, _items in _lists({**TierVoteSource.defaults, **settings})]
    except Exception:  # noqa: BLE001 (a folder that can't be read now: the typed lists)
        return [(topic, topic) for topic, _items in lists_of(settings.get("lists") or LISTS)]


def _first(settings: dict[str, Any]) -> str:
    """The list I Drag starts with, once: First List when it's set, hasn't been played yet and is still there.
    A new pick in the pop-up counts again."""
    wanted = str(settings.get("first_list") or "") if settings.get("mode") == "mine" else ""
    if not wanted or _STATE.get("first") == wanted:
        return ""
    _STATE["first"] = wanted
    return wanted if any(sg.plain(topic) == sg.plain(wanted) for topic, _items in _lists(settings)) else ""


def api_of(widget):
    """SprigCast's plugin API as a Tools entry gets it, found from a widget of the settings pop-up."""
    at = widget
    while at is not None:
        if getattr(at, "api", None) is not None:
            return at.api
        at = at.parent() if callable(getattr(at, "parent", None)) else None
    if _STATE.get("api") is not None:  # the one the game itself was handed
        return _STATE["api"]
    try:
        from PySide6.QtWidgets import QApplication

        for window in QApplication.topLevelWidgets():
            if getattr(window, "api", None) is not None and hasattr(window.api, "col"):
                return window.api
    except Exception:  # noqa: BLE001
        log.debug("tier vote: no app to ask", exc_info=True)
    return None


def _start(settings: dict[str, Any], now: float, which: str = "") -> None:
    which = which or _first(settings)
    if sg.live_now():  # a try before a stream never touches the month's board
        sg.turn_month(BOARD, settings, "Tier Vote", time.time())
    if IDEAS.ready() and not which:  # chat's own list goes first
        started = GAME.play(IDEAS.topic, IDEAS.inside[:MOST_ITEMS], now, settings)
        IDEAS.__init__()
    else:
        started = GAME.start(_lists(settings), now, settings, which)
    if started and GAME.mine and settings.get("say_rounds", True):
        sg.say(f"Tier Vote: {GAME.topic}! The streamer ranks these {len(GAME.items)} live.", settings)
    elif started and settings.get("say_rounds", True):
        how = type_line(GAME.tiers, settings.get("vote_how") == "command")
        sg.say(f"Tier Vote: {GAME.topic}! Type {how} for each one. First up: {GAME.items[0]}", settings)


def _place(settings: dict[str, Any], now: float) -> None:
    _item, _tier, matched = GAME.place(now, settings)
    leaves = int(settings.get("match_leaves", 5) or 0)
    for key in matched:
        name, _place_ = GAME.names.get(key, (key, ""))
        sg.reward(key, name, leaves, settings, "Tier Vote")
    if GAME.state in ("done", "waiting"):
        if GAME.matches and sg.live_now():  # the month's board: only what happened on stream
            for key, count in GAME.matches.items():
                BOARD.add(key, GAME.names.get(key, (key, ""))[0], count, time.time())
            BOARD.save()
        if settings.get("say_rounds", True):
            top = ", ".join(f"{t}: {', '.join(GAME.placed[t])}" for t in GAME.rows if GAME.placed[t])
            same, picked = GAME.agreed()
            mine = f" The streamer matched chat on {same} of {picked}." if picked else ""
            sg.say((f"Chat's {GAME.topic} tier list: {top}."[:400] if top else f"Nobody voted on {GAME.topic}.") + mine,
                   settings)
        if settings.get("save_lists", True) and any(GAME.placed.values()):
            save_picture(settings)


def _finished(settings: dict[str, Any]) -> None:
    """The streamer's own list is done: said in chat and saved as a picture."""
    if settings.get("say_rounds", True):
        top = ", ".join(f"{t}: {', '.join(GAME.placed[t])}" for t in GAME.rows if GAME.placed[t])
        sg.say(f"The streamer's {GAME.topic} tier list: {top}."[:400] if top else f"Nothing was ranked in {GAME.topic}.",
               settings)
    if settings.get("save_lists", True) and any(GAME.placed.values()):
        save_picture(settings)


def save_picture(settings: dict[str, Any], folder: Path | None = None) -> Path | None:
    """The finished list as a PNG in the recordings folder's Tier Lists (painted here, written on a worker)."""
    folder = folder or _STATE.get("folder")
    if folder is None:
        return None
    try:
        from PySide6.QtGui import QGuiApplication

        if QGuiApplication.instance() is None:
            return None
        image = paint(final_view(), settings, 1.5)
        name = "".join(c for c in GAME.topic if c.isalnum() or c in " -_").strip() or "list"
        file = Path(folder) / f"Tier Vote {name} {time.strftime('%Y-%m-%d %H-%M-%S')}.png"

        def write() -> None:
            try:
                file.parent.mkdir(parents=True, exist_ok=True)
                image.save(str(file), "PNG")
                log.info("tier vote: list saved to %s", file.name)
            except Exception:  # noqa: BLE001
                log.warning("tier vote: the list's picture wasn't saved", exc_info=True)

        threading.Thread(target=write, name="tier-vote-save", daemon=True).start()
        return file
    except Exception:  # noqa: BLE001
        log.debug("tier vote: no picture of the list", exc_info=True)
        return None


def _let_in(settings: dict[str, Any], item: str = "") -> None:
    leaves = int(settings.get("idea_leaves", 10) or 0)
    for _words, key, name in IDEAS.let_in(item):
        sg.reward(key, name, leaves, settings, "Tier Vote idea")
    GAME.version += 1


def _command(message, settings: dict[str, Any], now: float) -> bool:
    """A moderator's !tier line (True when it was one)."""
    low = message.text.strip().lower()
    if not low.startswith("!tier ") or not sg.is_mod(message):
        return False
    word, _, rest = message.text.strip()[6:].strip().partition(" ")
    word, rest = word.lower(), rest.strip()
    if word == "start":
        start_now(settings, now, {"list": rest})
    elif word == "next":
        next_item(settings, now)
    elif word == "stop":
        stop(settings, now)
    elif word in ("pause", "resume", "skip", "finish"):
        {"pause": pause, "resume": resume, "skip": skip_item, "finish": finish}[word](settings, now)
    elif word == "ask" and settings.get("ideas", True):
        ask(settings, now, {"topic": rest})
    elif word == "ok" and rest:
        _let_in(settings, "" if rest.lower() == "all" else rest)
    elif word == "no" and rest:
        IDEAS.drop(rest)
        GAME.version += 1
    elif word == "close":
        IDEAS.open = False
        GAME.version += 1
    else:
        return False
    return True


def tick(settings: dict[str, Any], now: float) -> None:
    if not sg.allowed(_STATE, settings):
        if GAME.state != "stopped":
            GAME.stop()
        return
    if GAME.mine and GAME.state in ("ranking", "waiting"):
        GAME.retier(tiers_of(settings.get("tiers")))  # the streamer's own list takes a changed tier at once
    if GAME.state != "stopped" and GAME.mine != (settings.get("mode") == "mine"):
        GAME.stop()  # Who Ranks was changed: the list starts again in the other way
    if GAME.state == "stopped":
        _start(settings, now)
    how = find_how(settings)
    looks = (bool(settings.get("pictures", True)), str(settings.get("folder") or ""), GAME.topic, len(GAME.items), how)
    if looks != GAME.art_from:  # once a list, and when the pictures' settings change
        GAME.art, GAME.art_from = art_of(GAME.items, settings, GAME.topic), looks
        lacking = [item for item in GAME.items if item not in GAME.art]
        if how != "off" and lacking and GAME.state != "stopped":
            _find_later(lacking, GAME.topic, how)
    while not FOUND.empty():  # pictures the worker found since the last look
        topic, item, file = FOUND.get_nowait()
        if topic == GAME.topic and item in GAME.items and item not in GAME.art:
            GAME.art = {**GAME.art, item: file}
            GAME.version += 1
    before, changed = dict(Counter(GAME.votes.values())), False
    vote_how = str(settings.get("vote_how") or "letters")
    ask_word = str(settings.get("idea_command") or "!suggest").strip().lower()
    for message in READER.new(FEED, settings):
        text = message.text.strip()
        if _command(message, settings, now):
            before = {}  # another item: its bars start empty
            continue
        if IDEAS.open and ask_word and text.lower().startswith(ask_word + " "):
            if IDEAS.suggest(sg.key_of(message), message.user or "Someone", text[len(ask_word):]):
                GAME.version += 1
                needs_you.ping(KIND, message.user or "")  # SprigCast's own alert: an idea waits for a yes or no
            continue
        tier = "" if GAME.mine else vote_of(text, vote_how, GAME.rows)
        if tier and settings.get("my_pick", True) and STREAMER & set(getattr(message, "badges", ()) or ()):
            GAME.my_pick(tier)  # the streamer's own: beside chat's, never counted with it
            continue
        changed = GAME.vote(sg.key_of(message), message.user or "Someone", message.platform, tier) or changed
    if changed:
        GAME.before, GAME.voted_at = before, now
    if GAME.state == "voting" and GAME.held_left is None and now >= GAME.ends:
        _place(settings, now)
    elif GAME.state == "done" and GAME.next_at is not None and now >= GAME.next_at:
        _start(settings, now)


def _folder(api) -> Path | None:
    try:
        own = str(api.col.recording.folder or "").strip()
        if not own:
            from PySide6.QtCore import QStandardPaths

            movies = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.MoviesLocation)
            own = str(Path(movies or Path.home()) / "SprigCast")
        return Path(own) / "Tier Lists"
    except Exception:  # noqa: BLE001
        return None


def look_now(api) -> None:
    settings = community.settings_of(api, KIND, TierVoteSource.defaults)
    if settings is None:
        if GAME.state != "stopped":
            GAME.stop()
        READER.reset()
        if _STATE.pop("listed", False):
            needs_you.remove_list(KIND)
        return
    if not _STATE.get("listed"):  # the ideas that wait count toward SprigCast's "waiting for you"
        needs_you.add_list(KIND, "Tier Vote ideas", lambda: len(IDEAS.waiting), None, "an idea")
        _STATE["listed"] = True
    _STATE["folder"], _STATE["api"] = _folder(api), api
    tick(settings, time.monotonic())


_TIMER = community.every(1000, look_now)


def start_now(settings: dict[str, Any], now: float, data: dict | None = None) -> None:
    _STATE["held"], _STATE["by_hand"] = False, True
    _start(settings, now, str((data or {}).get("list") or ""))


def next_item(settings: dict[str, Any], now: float, data: dict | None = None) -> None:
    if GAME.state == "voting":
        _place(settings, now)
    elif GAME.state in ("done", "waiting", "stopped"):
        start_now(settings, now)


def stop(settings: dict[str, Any], now: float, data: dict | None = None) -> None:
    _STATE["held"], _STATE["by_hand"] = True, False
    GAME.stop()


def pick(settings: dict[str, Any], now: float, data: dict | None = None) -> None:
    GAME.my_pick(vote_of(str((data or {}).get("tier") or ""), "letters", GAME.rows))


def pause(settings: dict[str, Any], now: float, data: dict | None = None) -> None:
    GAME.pause(now)


def resume(settings: dict[str, Any], now: float, data: dict | None = None) -> None:
    GAME.resume(now)


def skip_item(settings: dict[str, Any], now: float, data: dict | None = None) -> None:
    if GAME.state == "voting":
        GAME.votes, GAME.pick = {}, ""
        _place(settings, now)


def move(settings: dict[str, Any], now: float, data: dict | None = None) -> None:
    data = data or {}
    at = data.get("at")
    GAME.move(str(data.get("item") or ""), vote_of(str(data.get("tier") or ""), "letters", GAME.rows),
              int(at) if isinstance(at, (int, float)) and not isinstance(at, bool) else None, now)
    if GAME.mine and GAME.state == "ranking" and not GAME.tray:
        finish(settings, now)  # the last one is in: the list is done


def finish(settings: dict[str, Any], now: float, data: dict | None = None) -> None:
    if GAME.finish(now):
        _finished(settings)


def ask(settings: dict[str, Any], now: float, data: dict | None = None) -> None:
    IDEAS.ask(str((data or {}).get("topic") or settings.get("idea_topic") or ""))
    GAME.version += 1
    word = str(settings.get("idea_command") or "!suggest").strip()
    sg.say(f"Tier Vote wants your ideas for: {IDEAS.topic}! Type {word} and your idea.", settings)


def approve(settings: dict[str, Any], now: float, data: dict | None = None) -> None:
    _let_in(settings, str((data or {}).get("item") or ""))


def _answer() -> dict[str, Any]:
    out: dict[str, Any] = {"state": "paused" if _STATE["held"] else GAME.state, "topic": GAME.topic,
                           "tiers": {t: list(v) for t, v in GAME.placed.items()}, "month": BOARD.top(),
                           "skipped": list(GAME.skipped), "picks": dict(GAME.picks),
                           "ideas": {"topic": IDEAS.topic, "open": IDEAS.open, "in": list(IDEAS.inside),
                                     "waiting": [{"item": w[0], "by": w[1]} for w in IDEAS.waiting.values()]}}
    out["mode"] = "mine" if GAME.mine else "chat"
    if GAME.mine and GAME.state != "stopped":
        out["tray"] = list(GAME.tray)
    if GAME.state == "voting":
        left = GAME.held_left if GAME.held_left is not None else GAME.ends - time.monotonic()
        out.update(item=GAME.items[GAME.at], votes=dict(Counter(GAME.votes.values())), pick=GAME.pick,
                   secondsLeft=max(0, int(left + 0.999)), clockPaused=GAME.held_left is not None)
    return out


def _act(fn):
    def run(api, data):
        settings = sg.need(api, KIND, "Tier Vote", TierVoteSource.defaults)
        _STATE["folder"] = _folder(api)
        fn(settings, time.monotonic(), data if isinstance(data, dict) else {})
        return _answer()
    return run


def _pick_of(tier: str):
    """A hot key's pick: its row, so "My pick S" is the first tier whatever it's called now."""
    return lambda settings, now, data=None: pick(settings, now, {"tier": str(TIERS.index(tier) + 1)})


ACTIONS = {"tiervote.start": ("Tier Vote: the next list now.", start_now, "Start a list"),
           "tiervote.next": ("Tier Vote: place this item now.", next_item, "Place this item now"),
           "tiervote.stop": ("Tier Vote: stop (the card waits).", stop, "End game"),
           "tiervote.pause": ("Tier Vote: pause this item's clock.", pause, "Pause the clock"),
           "tiervote.resume": ("Tier Vote: the clock goes on.", resume, "Resume the clock"),
           "tiervote.skip": ("Tier Vote: leave this item off the list.", skip_item, "Skip this item"),
           "tiervote.finish": ("Tier Vote: my own list is done.", finish, "Finish my list"),
           "tiervote.ask": ("Tier Vote: ask chat for ideas for a list.", ask, "Ask chat for ideas"),
           "tiervote.approve": ("Tier Vote: let chat's ideas in.", approve, "Let every idea in"),
           **{f"tiervote.pick_{t.lower()}": (f"Tier Vote: my pick is {t}.", _pick_of(t), f"My pick {t}") for t in TIERS}}
register_action("tiervote.get", "Tier Vote: the list, the item being voted on, the votes so far and chat's ideas.", {},
                lambda api, data: (sg.need(api, KIND, "Tier Vote", TierVoteSource.defaults), _answer())[1])
register_action("tiervote.start", "Tier Vote: the next list now, or the one named.", {"list": "str?"}, _act(start_now))
register_action("tiervote.next", ACTIONS["tiervote.next"][0], {}, _act(next_item))
register_action("tiervote.stop", ACTIONS["tiervote.stop"][0], {}, _act(stop))
register_action("tiervote.pause", ACTIONS["tiervote.pause"][0], {}, _act(pause))
register_action("tiervote.resume", ACTIONS["tiervote.resume"][0], {}, _act(resume))
register_action("tiervote.skip", ACTIONS["tiervote.skip"][0], {}, _act(skip_item))
register_action("tiervote.move", "Tier Vote, I Rank It Myself: put an item in a tier (at a place in it), or back in the tray with no tier.",
                {"item": "str", "tier": "str?", "at": "int?"}, _act(move))
register_action("tiervote.finish", ACTIONS["tiervote.finish"][0], {}, _act(finish))
register_action("tiervote.pick", "Tier Vote: your own tier for this item (its name or its row's number), beside chat's.",
                {"tier": "str"}, _act(pick))
register_action("tiervote.ask", "Tier Vote: ask chat for ideas for a list on this topic.", {"topic": "str?"}, _act(ask))
register_action("tiervote.approve", "Tier Vote: let one of chat's ideas in, or all of them with no item.",
                {"item": "str?"}, _act(approve))


# The card -------------------------------------------------------------------------------------------------------

def _ideas_view() -> dict[str, Any] | None:
    if not (IDEAS.open or IDEAS.inside):
        return None
    return {"topic": IDEAS.topic, "open": IDEAS.open, "waiting": len(IDEAS.waiting), "in": list(IDEAS.inside)}


def _online(art: dict[str, str]) -> bool:
    base = community.data_file("tier_vote_pictures")
    return base is not None and any(Path(file).parent == base for file in art.values())


def final_view() -> dict[str, Any]:
    """The finished list at rest, as its saved picture shows it."""
    best = sorted(GAME.matches.items(), key=lambda kv: -kv[1])[:3]
    return {"state": "waiting", "topic": GAME.topic, "placed": {t: list(v) for t, v in GAME.placed.items()},
            "tiers": list(GAME.tiers), "art": dict(GAME.art), "picks": dict(GAME.picks), "agreed": GAME.agreed(),
            "saved": True,
            "credit": _online(GAME.art), **({"mine": True} if GAME.mine else {}),
            "best": [(GAME.names.get(k, (k, ""))[0], n) for k, n in best], "items": len(GAME.items)}


def view(now: float) -> dict[str, Any]:
    out = {"state": "paused" if _STATE["held"] else GAME.state, "topic": GAME.topic,
           "placed": {t: list(v) for t, v in GAME.placed.items()}, "art": dict(GAME.art), "picks": dict(GAME.picks),
           "tiers": list(GAME.tiers)}
    ideas = _ideas_view()
    if ideas is not None:
        out["ideas"] = ideas
    if GAME.credit_for is not GAME.art:  # worked out once for each set of pictures, not every frame
        GAME.credit, GAME.credit_for = _online(GAME.art), GAME.art
    if GAME.credit:
        out["credit"] = True
    if GAME.mine and GAME.state != "stopped":
        out["mine"] = True
    if GAME.state == "ranking":
        out.update(tray=list(GAME.tray), of=len(GAME.items))
    if GAME.state == "voting" and GAME.held_left is not None:  # paused: the clock and its bar stand still
        whole = max(1.0, GAME.ends - GAME.opened)
        out.update(item=GAME.items[GAME.at], number=GAME.at + 1, of=len(GAME.items), held=True,
                   votes=dict(Counter(GAME.votes.values())), left=sg.clock(GAME.held_left), picked=bool(GAME.pick),
                   bar=max(0.0, GAME.held_left / whole))
    elif GAME.state == "voting":
        out.update(item=GAME.items[GAME.at], number=GAME.at + 1, of=len(GAME.items),
                   votes=dict(Counter(GAME.votes.values())), left=sg.clock(GAME.ends - now), picked=bool(GAME.pick),
                   bar=max(0.0, 1 - sg.moment(now - GAME.opened, BAR_RATE) / max(1.0, GAME.ends - GAME.opened)))
        if now - GAME.voted_at < SLIDE_S:
            out.update(before=GAME.before, slide=sg.moment(now - GAME.voted_at, SLIDE_RATE))
        if now - GAME.opened < FLY_S:
            out["fresh"] = sg.moment(now - GAME.opened)
    if GAME.landed is not None and GAME.state != "stopped" and now - GAME.landed[2] < FLY_S + 0.4:
        out["landed"] = (*GAME.landed[:2], sg.moment(now - GAME.landed[2]))
    if GAME.state in ("done", "waiting"):
        best = sorted(GAME.matches.items(), key=lambda kv: -kv[1])[:3]
        out["best"] = [(GAME.names.get(k, (k, ""))[0], n) for k, n in best]
        out["items"] = len(GAME.items)
        out["agreed"] = GAME.agreed()
        party = now - GAME.done_at - FLY_S
        if 0 <= party < sg.CONFETTI_S:
            out["party"] = sg.moment(party)
    if GAME.state == "done" and GAME.next_at is not None:
        out["next"] = sg.clock(GAME.next_at - now)
    return out


LOW_CHIP = 34.0  # a chip lower than this grows toward its tier's height before its words get smaller
CHIP_WORDS = 0.6  # the most of a chip's height its words take (ten tiers: "Cookies" touched its chip's edge)


def layout(pen, items: list[str], room: float, tall: float) -> list[tuple[str, float, float, float, float, float]]:
    """Where a tier's items go: (words, size, x, y, width, height), as big as lets every one of them fit."""
    for size, lines in ((24, 1), (21, 1), (18, 2), (16, 2), (14, 2), (13, 3), (11, 3)):
        gap = 6.0
        h = min(tall - 20, 44.0) if lines == 1 else (tall - 8 - gap * (lines - 1) * 0.6) / lines
        if lines == 1 and h < LOW_CHIP:  # (Petal 2026-12-31) a low tier: its chips take the tier's height first
            h = max(h, min(LOW_CHIP, tall - 6))
        size = min(size, h * CHIP_WORDS)  # and the words follow the chip, with room over and under them
        out, x, line = [], 0.0, 0
        for item in items:
            width = min(room, pen.width(item, size) + (28 if lines == 1 else 18))
            if x and x + width > room:
                x, line = 0.0, line + 1
            out.append((item, size, x, line, width, h))
            x += width + gap
        if line < lines:
            used = line + 1
            step = h + gap * 0.6
            top = (tall - used * h - (used - 1) * gap * 0.6) / 2
            return [(i, sz, x, top + n * step, w, h) for i, sz, x, n, w, h in out]
    return [(i, sz, x, 4 + n * h, w, h) for i, sz, x, n, w, h in out if n < 3]


def picture_layout(pen, items: list[str], art: dict[str, str], room: float,
                   tall: float) -> list[tuple[str, float, float, float, float, float]]:
    """A tier with pictures in it: a tile in each picture's own shape, a chip for each plain name. All of them are
    one height and shrink together until every one is inside the row; a full row goes to two lines when that
    leaves them bigger. None touches another or leaves the row."""
    gap, edge = 6.0, 4.0

    def lay(lines: int, k: float):
        side = (tall - 2 * edge - gap * (lines - 1)) / lines * k
        size = max(8.0, min(20.0, side * 0.34))
        out, x, line = [], 0.0, 0
        for item in items:
            w, h = (side * _shape(art[item]), side) if item in art else \
                (pen.width(item, size) + size * 1.2, min(44.0, max(side * 0.7, size * 1.5), side))
            if w > room:
                return None
            if x and x + w > room:
                x, line = 0.0, line + 1
            out.append((item, size, x, line, w, h))
            x += w + gap
        return (side, line + 1, out) if line < lines else None

    best = None
    for lines in (1, 2):
        for step in range(20, 0, -1):
            found = lay(lines, step / 20)
            if found is not None:
                if best is None or found[0] > best[0] + 0.5:
                    best = found
                break
    if best is None:  # more than fits at any size: the first of them, small
        return picture_layout(pen, items[:max(1, len(items) // 2)], art, room, tall)
    side, used, out = best
    top = (tall - used * side - (used - 1) * gap) / 2
    return [(i, sz, x, top + n * (side + gap) + (side - h) / 2, w, h) for i, sz, x, n, w, h in out]


ROWS = (146.0, 72.0, 78.0)  # the first tier's top, a tier's height, from one tier to the next
OWN_ROWS = (146.0, 86.0, 92.0)  # I Drag: no "Type S, A..." line under the tiers, so they take its room (Petal)
ROW_W = (696.0, 1096.0)  # a tier's width beside the right panel, and with nothing beside it


def rows_of(v: dict[str, Any]) -> tuple[tuple[float, float, float], float]:
    """((top, height, step), width) of the tiers in this view. The streamer's own list has taller tiers, and the
    whole card's width once nothing is left to rank (the finished list and its saved picture look complete)."""
    top, tall, step = OWN_ROWS if v.get("mine") else ROWS
    wide = ROW_W[1] if v.get("mine") and not v.get("tray") else ROW_W[0]
    many = len(v.get("tiers") or TIERS)
    if many != len(TIERS):  # more or fewer tiers share the same room evenly
        gap, step = step - tall, step * len(TIERS) / many
        tall = step - gap
    return (top, tall, step), wide - (name_block(v) - NAME_W[0])


NAME_W = (84.0, 176.0)  # a tier's name block: for a letter or two, and the most a long name gets


def name_block(v: dict[str, Any]) -> float:
    """How wide every tier's name block is: what the longest name needs."""
    longest = max((len(name) for name, _color in v.get("tiers") or ()), default=1)
    return NAME_W[0] if longest <= 2 else min(NAME_W[1], NAME_W[0] + (longest - 2) * 11.0)


def type_line(tiers: Tiers | None, command: bool) -> str:
    """What chat types: the tiers' names when they're short enough to read in a line, else how it's done."""
    names = names_of(tiers)
    if command:
        return f"!tier {names[0]}, !tier {names[1]} … !tier {names[-1]}" if len(" ".join(names)) <= 30 \
            else "!tier and a tier's name or number"
    listed = ", ".join(names[:-1]) + f" or {names[-1]}"
    return listed if len(listed) <= 44 else "a tier's name or its number"


_BASE: list = [None]  # (key, picture) of the card's still part, kept so a moving bar doesn't draw the list again


def _list(p, v: dict[str, Any], settings: dict[str, Any], detail: float, rows: str = "all"):
    """The card's still part: its glass and title, the topic, the tiers and what's placed in them. Returns the pen
    and the item in flight (drawn last, over everything). rows (for paint_layers, while an item lands) "skip":
    without the inside of the row it lands in; "only": nothing but that inside."""
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QFont

    black, center = QFont.Weight.Black, Qt.AlignmentFlag.AlignCenter
    tiers = v.get("tiers") or START_TIERS
    how = type_line(tiers, settings.get("vote_how") == "command")
    block = name_block(v)
    left = 48 + block + 8  # where a tier's row starts, right of its name block
    numbered = bool(v.get("item")) and "number" in how
    only = rows == "only"
    pen = sg.Pen(p, settings) if only else sg.frame(p, W, H, settings, str(settings.get("title") or "Tier Vote"), "",
                                                    f"Type {how} in chat" if v.get("item") else "")
    if v.get("topic") and not only:
        pen.text(QRectF(48, 94, 780, 44), v["topic"], 30, pen.text_color, weight=QFont.Weight.DemiBold)
    (top, row_h, step), wide = rows_of(v)
    landed = v.get("landed")
    art, picks = v.get("art") or {}, v.get("picks") or {}
    flying = None
    for i, (tier, tint) in enumerate(tiers):
        y = top + i * step
        color = QColor(tint)
        lands = landed is not None and landed[1] == tier
        hit = lands and landed[2] >= FLY_S * 0.8
        glow = max(0.0, 1 - (landed[2] - FLY_S * 0.8) / 0.5) if hit else 0.0  # the row lights up as an item lands
        round_ = min(18.0, row_h * 0.3)
        if not only:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(color)
            p.drawRoundedRect(QRectF(48, y, block, row_h), round_, round_)
            ink = QColor("#1b1b12" if dark_words(tint) else "#ffffff")
            lead = 0.0
            if numbered:  # the line says "or its number": each tier shows its own, small, at the left of its block
                lead = min(22.0, row_h * 0.62)
                faint = QColor(ink)
                faint.setAlpha(235)
                pen.text(QRectF(52, y, lead, row_h), str(i + 1), min(15.0, row_h * 0.42), faint, center, black,
                         fit=False)
            pen.text(QRectF(54 + lead, y, block - 12 - lead, row_h), tier,
                     min(42.0 if len(tier) <= 2 else 28.0, row_h * 0.6), ink, center, black)
        if (only and not lands) or (rows == "skip" and lands):
            continue
        p.setPen(Qt.PenStyle.NoPen)  # (Petal) no outline on a row: the name's white ink drew one on dark tiers
        wash = QColor(color)
        wash.setAlpha(int(30 + 110 * glow))
        p.setBrush(wash)
        p.drawRoundedRect(QRectF(left, y, wide, row_h), round_, round_)
        items = v["placed"].get(tier, [])
        spots = picture_layout(pen, items, art, wide - 20, row_h) if any(i in art for i in items) \
            else layout(pen, items, wide - 20, row_h)
        for n, (words, size, x, dy, w, h) in enumerate(spots):
            spot = QRectF(left + 10 + x, y + dy, w, h)
            if landed is not None and landed[1] == tier and n == len(items) - 1 and landed[2] < FLY_S:
                flying = (words, size, spot, color, landed[2] / FLY_S)
                continue
            _chip(p, pen, spot, words, size, color, file=art.get(words), detail=detail)
            if words in picks:
                _mark(p, pen, spot, picks[words], tier, dict(tiers))
    if v.get("credit") and not only:
        pen.text(QRectF(left, top + step * len(tiers) - 6, wide, 20), "Pictures: Wikipedia", 14, pen.dim,
                 Qt.AlignmentFlag.AlignRight, fit=False)
    return pen, flying


def paint(v: dict[str, Any], settings: dict[str, Any], detail: float = 1.0, part: str = "all"):
    """The whole card. part "under" (for paint_layers): without the clock at the top right, the vote's bars and
    its numbers, which the native engine stacks over it."""
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QPainter

    image, p = painted.canvas(W, H, detail)
    right = (f"{v['number']} of {v['of']} · " + ("Paused" if v.get("held") else v["left"]) if v.get("item") else
             f"{v['of'] - len(v['tray'])} of {v['of']} ranked" if "tray" in v else
             f"Next list in {v['next']}" if v.get("next") else "")
    (top, _row_h, step), wide = rows_of(v)
    art = v.get("art") or {}
    if "landed" in v and part == "under":  # (the row it lands in and the item itself are pictures of their own)
        pen, flying = _list(p, v, settings, detail, "skip")[0], None
    elif "landed" in v:  # an item in flight and its row's glow: the list changes every picture
        pen, flying = _list(p, v, settings, detail)
    else:
        # The list is drawn once and kept (Maple, Intel Mac, 0.7 test build 4: the whole card was drawn again for
        # every step of the time bar and every vote, 5 ms a frame). Only the vote panel is drawn over it.
        key = (detail, repr(sorted(settings.items())), v.get("topic"), repr(v["placed"]), repr(sorted(art.items())),
               repr(sorted((v.get("picks") or {}).items())), bool(v.get("item")), bool(v.get("credit")),
               rows_of(v), repr(v.get("tiers")))
        kept = _BASE[0]
        if kept is None or kept[0] != key:
            base, q = painted.canvas(W, H, detail)
            _list(q, v, settings, detail)
            q.end()
            kept = _BASE[0] = (key, base)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
        p.drawImage(QRectF(0, 0, W, H), kept[1])
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
        pen, flying = sg.Pen(p, settings), None
    if right and part == "all":
        pen.text(QRectF(*CLOCK_BOX), right, 28, align=Qt.AlignmentFlag.AlignRight)
    if v.get("item"):
        _votes(p, pen, v, detail, part)
    elif v.get("tray"):
        _tray(p, pen, v, detail)
    elif v.get("mine") and v.get("state") in ("ranking", "done", "waiting"):
        pass  # every item is ranked: the tiers have the whole card
    elif v.get("state") in ("done", "waiting"):
        lines = [("Chat's list is done!", 32, pen.gold)]
        if v.get("best"):
            lines.append(("Read the room best", 22, pen.dim))
            lines += [(f"{name}  ·  {n} of {v.get('items', n)}", 25, pen.text_color) for name, n in v["best"]]
        same, picked = v.get("agreed") or (0, 0)
        if picked:
            lines.append((f"Streamer matched chat on {same} of {picked}", 21, pen.accent))
        if not v.get("saved"):
            lines.append((f"Next list in {v['next']}" if v.get("next") else "Next list when you start it", 20, pen.dim))
        sg.panel(p, pen, QRectF(864, 190, 372, 340), lines)
    elif v.get("state") in ("stopped", "paused") and not v.get("ideas"):
        sg.panel(p, pen, QRectF(864, 220, 372, 280),
                 [("Game over" if v["state"] == "paused" else "Tier Vote", 34, pen.gold),
                  ("Starts when you go live" if v["state"] == "stopped" else "Start a list to play again",
                   22, pen.text_color)])
    ideas = v.get("ideas")
    if ideas and not v.get("item") and not v.get("saved"):
        word = str(settings.get("idea_command") or "!suggest").strip()
        count = len(ideas["in"])
        lines = [("Your ideas wanted" if ideas["open"] else "Chat's list is next", 26, pen.gold),
                 (ideas["topic"], 28, pen.text_color)]
        if ideas["open"]:
            lines.append((f"Type {word} and your idea", 20, pen.dim))
        lines.append((f"{count} in" + (f" · {ideas['waiting']} waiting" if ideas["waiting"] else ""), 20, pen.accent))
        idle = v.get("state") in ("stopped", "paused")
        sg.panel(p, pen, QRectF(864, 300, 372, 200) if idle else QRectF(864, 540, 372, 150), lines)
    elif ideas and ideas["open"] and v.get("item"):
        word = str(settings.get("idea_command") or "!suggest").strip()
        pen.text(QRectF(600, H - 84, W - 648, 50), f"Next list: {ideas['topic']} · {word} your idea", 22, pen.gold,
                 Qt.AlignmentFlag.AlignRight)
    if flying is not None:  # over everything: from the vote to its place on the list
        _fly(p, pen, flying, art, detail)
    if "party" in v:
        sg.confetti(p, QRectF(48 + name_block(v) + 8, top, wide, step * len(v.get("tiers") or TIERS)), v["party"])
    p.end()
    return image


def fly_box(flying, art: dict[str, str]):
    """Where the item in flight is now, on its way from the vote to its place on the list."""
    from PySide6.QtCore import QRectF

    words, _size, spot, _color, t = flying
    k = sg.ease_out(t)
    file = art.get(words)
    bw, bh = _box(file) if file else (0.0, 0.0)
    big = QRectF(1050 - bw / 2, 228 - bh / 2, bw, bh) if file else QRectF(884, 170, 332, 64)
    return QRectF(big.x() + (spot.x() - big.x()) * k, big.y() + (spot.y() - big.y()) * k,
                  big.width() + (spot.width() - big.width()) * k, big.height() + (spot.height() - big.height()) * k)


def _fly(p, pen, flying, art: dict[str, str], detail: float) -> None:
    words, size, _spot, color, t = flying
    k = sg.ease_out(t)
    _chip(p, pen, fly_box(flying, art), words, 40 + (size - 40) * k, color, solid=1 - k * 0.7, file=art.get(words),
          detail=detail, moving=True)


def tray_spots(v: dict[str, Any]) -> tuple[tuple[float, float, float, float], int, float, float, float]:
    """The Not Ranked Yet panel: (its box, tiles across, a tile's width, its height, the gap between tiles)."""
    items, art = v["tray"], v.get("art") or {}
    across = 2 if len(items) <= 6 else 3
    down = -(-len(items) // across)
    gap, room = 8.0, 500.0
    w = (372 - 32 - gap * (across - 1)) / across
    h = min(96.0 if any(i in art for i in items) else 52.0, (room - 72 - gap * max(0, down - 1)) / max(1, down))
    tall = 74 + down * h + gap * max(0, down - 1) if items else 64.0  # the panel is as tall as what it holds
    return (864.0, 150 + (room - tall) / 2, 372.0, tall), across, w, h, gap


def _tray(p, pen, v: dict[str, Any], detail: float) -> None:
    """The streamer's own list: what isn't in a tier yet, as tiles in a panel on the right."""
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QPainterPath, QPen

    items, art = v["tray"], v.get("art") or {}
    spot, across, w, h, gap = tray_spots(v)
    box = QRectF(*spot)
    path = QPainterPath()
    path.addRoundedRect(box, 28, 28)
    p.fillPath(path, QColor(16, 22, 19, 200))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(pen.gold, 2))
    p.drawPath(path)
    pen.text(QRectF(box.x() + 20, box.y() + 12, box.width() - 40, 36), "Not Ranked Yet", 24, pen.gold,
             Qt.AlignmentFlag.AlignCenter)
    top = box.y() + 58
    for n, words in enumerate(items):
        spot = QRectF(box.x() + 16 + (n % across) * (w + gap), top + (n // across) * (h + gap), w, h)
        _chip(p, pen, spot, words, 20 if across == 2 else 16, pen.dim, file=art.get(words), detail=detail)


def _chip(p, pen, rect, words: str, size: float, color, solid: float = 0.3, file: str | None = None,
          detail: float = 1.0, moving: bool = False) -> None:
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QPainterPath, QPen

    edge = QColor(color)
    edge.setAlpha(190)
    # a moving picture is drawn from the vote panel's copy, so a flight reads no new sizes
    w, h = _box(file) if file and moving else (rect.width(), rect.height())
    picture = _picture(file, round(w * detail), round(h * detail)) if file else None
    if picture is None:
        p.setPen(edge)
        p.setBrush(QColor(20, 26, 23, int(150 + 80 * solid)))
        r = min(14.0, rect.height() / 2)
        p.drawRoundedRect(rect, r, r)
        pen.text(QRectF(rect.x() + 4, rect.y(), rect.width() - 8, rect.height()), words, size, None,
                 Qt.AlignmentFlag.AlignCenter)
        return
    r = min(12.0, min(rect.width(), rect.height()) / 5)
    path = QPainterPath()
    path.addRoundedRect(rect, r, r)
    p.save()
    p.setClipPath(path)
    p.setRenderHint(p.RenderHint.SmoothPixmapTransform, True)
    p.drawImage(rect, picture)
    # its name along the bottom, when there's room to read it (Petal: in a low row the picture stands alone)
    if words and rect.width() >= 44 and rect.height() >= 46:
        band = max(13.0, rect.height() * 0.24)
        p.fillRect(QRectF(rect.x(), rect.bottom() - band, rect.width(), band), QColor(14, 19, 17, 205))
        size = max(9.0, band * 0.68)
        pen.text(QRectF(rect.x() + 2, rect.bottom() - band, rect.width() - 4, band),
                 pen.short(words, size, rect.width() - 6), size, None, Qt.AlignmentFlag.AlignCenter, fit=False)
    p.restore()
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(edge, 2))
    p.drawPath(path)


def _mark(p, pen, rect, mine: str, tier: str, colors: dict[str, str] | None = None) -> None:
    """The streamer's pick on a placed item: a tick where it matched chat's tier, else the streamer's tier (its
    first letter, on its color)."""
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QFont

    side = max(10.0, min(22.0, rect.height() * 0.42))
    out = min(3.0, side * 0.28)  # under half the space between two items, so it never reaches the next one
    dot = QRectF(rect.right() - side + out, rect.y() - out, side, side)
    p.setPen(Qt.PenStyle.NoPen)
    tint = (colors or dict(START_TIERS)).get(mine, "#f2f7f3")
    p.setBrush(QColor("#f2f7f3") if mine == tier else QColor(tint))
    p.drawEllipse(dot)
    ink = QColor("#1b1b12" if mine == tier or dark_words(tint) else "#ffffff")
    pen.text(dot, "✓" if mine == tier else mine[:1].upper(), side * 0.72, ink, Qt.AlignmentFlag.AlignCenter,
             QFont.Weight.Black, fit=False)


def vote_rows(v: dict[str, Any], pictured: bool) -> dict[str, Any]:
    """Where the vote panel's bars are: {"more", "bar_y", "name_y", "name_size", "name_w", "longest", "bar_x",
    "bar_w", "tall", "round", "rows": [(tier, tint, y)]}. One place for the painter and for the engine's bars."""
    tiers = v.get("tiers") or START_TIERS
    more = 34.0 if len(tiers) > len(TIERS) else 0.0  # seven tiers and up: the panel runs lower, for bigger bars
    # with a picture: it sits on top, and the name, time bar and vote bars move down and sit closer
    name_y, name_size, bar_y, first, pitch, tall = (328, 32, 356, 374, 32, 26) if pictured \
        else (202, 46, 252, 278, 46, 36)
    if len(tiers) != len(TIERS):  # more or fewer tiers: their bars share the same room
        gap = (pitch - tall) if len(tiers) < len(TIERS) else 4.0
        pitch = (pitch * len(TIERS) + more) / len(tiers)
        tall = pitch - gap
    longest = max(len(name) for name, _c in tiers)
    name_w = 40.0 if longest <= 2 else min(124.0, 40.0 + (longest - 2) * 9.0)  # the names' column, then the bars
    return {"more": more, "bar_y": bar_y, "name_y": name_y, "name_size": name_size, "name_w": name_w,
            "longest": longest, "bar_x": 892 + name_w, "bar_w": 320 - name_w, "tall": tall,
            "round": min(12.0, tall / 2), "rows": [(tier, tint, first + i * pitch) for i, (tier, tint) in enumerate(tiers)]}


def vote_shares(v: dict[str, Any]) -> dict[str, tuple[float, bool]]:
    """Each tier's bar right now: {tier: (its share 0 to 1, sliding from the vote before, whether it leads)}."""
    votes, before = v.get("votes") or {}, v.get("before")
    total, was = sum(votes.values()), sum((before or {}).values())
    k = sg.ease_out(v["slide"] / SLIDE_S) if before is not None and "slide" in v else 1.0
    most = max(votes.values(), default=0)
    out = {}
    for tier, n in votes.items():
        now, then = n / max(1, total), (before or {}).get(tier, 0) / max(1, was)
        out[tier] = (then + (now - then) * k, n == most and n > 0)
    for tier in (before or {}):
        if tier not in out:
            out[tier] = ((before[tier] / max(1, was)) * (1 - k), False)
    return out


def _votes(p, pen, v: dict[str, Any], detail: float = 1.0, part: str = "all") -> None:
    """The item chat votes on now: its picture and name, the time left and a bar for each tier. part "under": the
    panel without what moves (bars, the item's name popping in) and what a vote changes (numbers); "over": only
    those numbers; "name": only the item's name and picture."""
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QFont

    black, center = QFont.Weight.Black, Qt.AlignmentFlag.AlignCenter
    under, over = part in ("all", "under"), part in ("all", "over")
    votes = v.get("votes") or {}
    total = sum(votes.values())
    grow = sg.pop((v["fresh"] - 0.25) / 0.4) if "fresh" in v else 1.0  # it pops in once the last one has left
    file = (v.get("art") or {}).get(v["item"])
    bw, bh = _box(file) if file else (0.0, 0.0)
    picture = _picture(file, round(bw * detail), round(bh * detail)) if file else None
    at = vote_rows(v, picture is not None)
    more, name_y, name_size, bar_y = at["more"], at["name_y"], at["name_size"], at["bar_y"]
    name_w, longest, bar_x, bar_w, tall, round_ = (at[k] for k in ("name_w", "longest", "bar_x", "bar_w", "tall",
                                                                  "round"))
    if under:
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255, 16))
        p.drawRoundedRect(QRectF(*PANEL_BOX[:3], PANEL_BOX[3] + more), 28, 28)
    if grow > 0 and part in ("all", "name"):
        p.save()
        p.translate(1050, 228 if picture is not None else name_y)
        p.scale(grow, grow)
        if picture is not None:
            _chip(p, pen, QRectF(-bw / 2, -bh / 2, bw, bh), "", 0, QColor(255, 255, 255, 90), file=file, detail=detail,
                  moving=True)
            pen.text(QRectF(-174, name_y - 228 - 22, 348, 44), v["item"], name_size, pen.gold, center, black)
        else:
            pen.text(QRectF(-174, -38, 348, 76), v["item"], name_size, pen.gold, center, black)
        p.restore()
    bar = float(v.get("bar", 1.0))
    if under:
        sg.time_bar(p, QRectF(*TIME_BAR[:2], TIME_BAR[2], TIME_BAR[3]).translated(0, bar_y),
                    bar if part == "all" else 0.0, pen.accent if bar > 0.25 else QColor(LOW_TIME))
    shares = vote_shares(v)
    for tier, tint, y in at["rows"]:
        n = votes.get(tier, 0)
        share, leads = shares.get(tier, (0.0, False))
        if under:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 255, 255, 20))
            p.drawRoundedRect(QRectF(bar_x, y, bar_w, tall), round_, round_)
        if share > 0.004 and part == "all":
            fill = QColor(tint)
            fill.setAlpha(255 if leads else 150)
            p.setBrush(fill)
            p.drawRoundedRect(QRectF(bar_x, y, max(24.0, bar_w * share), tall), round_, round_)
        if under:
            pen.text(QRectF(884, y, name_w, tall), tier, min(22.0, tall * 0.82) if longest > 2 else tall * 0.78,
                     QColor(name_ink(tint)), center if longest <= 2 else Qt.AlignmentFlag.AlignLeft, black)
        if n and over:
            now = n / max(1, total)
            words = f"{round(now * 100)}%"
            inside = bar_w * share > 74
            pen.text(QRectF(bar_x + 12, y, 200, tall) if inside
                     else QRectF(bar_x + max(24.0, bar_w * share) + 8, y, 100, tall),
                     words, max(tall * 0.56, min(tall * 0.8, 12.0)),
                     QColor("#1b1b12" if dark_words(tint) else "#ffffff") if inside
                     else pen.text_color, weight=black)
    if over:
        words = f"{total} vote{'' if total == 1 else 's'}" if total else "Be the first to vote"
        if v.get("picked"):
            words += " · streamer's pick is in"
        pen.text(QRectF(884, 566 + more, 332, 34), words, 20, pen.gold if v.get("picked") else pen.dim, center)


# The vote's card as pictures the native engine stacks -----------------------------------------------------------
# (Maple 2026-12-30, the 24/7 stream on a 2018 MacBook Pro, build 14: 5.0 to 5.1 ms a frame, so the card was drawn
# every second frame.) While chat votes, the whole card was painted and sent again for each step of the time bar
# (5 a second) and of a growing vote bar (20 a second). Now the engine keeps the card's still part and draws the
# bars itself: a step of a bar sends no picture, and a vote or a new second sends two small ones.

CLOCK_BOX = (W * 0.5, 36.0, W * 0.5 - 48, 60.0)  # "4 of 8 · 0:12", top right
PANEL_BOX = (864.0, 146.0, 372.0, 462.0)  # the vote panel (34 lower with seven tiers and up)
TIME_BAR = (888.0, 0.0, 324.0, 10.0)  # (its y comes from vote_rows)
LOW_TIME = "#ff6b6b"
MOVED = ("bar", "slide", "before")  # what of a vote's view the engine moves: never a reason to paint
_UNDER: list = [None]  # (key, picture) of the card under the bars
_CAPS: dict = {}  # a bar's rounded ends, by color, size and detail
_WORDS: list = [None]  # (key, picture) of the numbers a vote changes
_CLOCK: list = [None]  # (key, picture) of the clock at the top right


_NAME: list = [None]  # (key, picture, box) of the item's name and picture, once it has popped in
_ROW: list = [None]  # (key, picture, box, the item in flight) of the row an item lands in
EDGE = 6.0  # a moving part's picture reaches this far past its box (a pick's badge, a soft edge)


def stacked(v: dict[str, Any]) -> bool:
    """A vote's card, which the engine can stack (also while the item before lands and the new one pops in)."""
    return bool(v.get("item")) and "party" not in v


def _part(box: tuple[float, float, float, float], detail: float):
    """A see-through picture of only `box` of the card, and a painter on it in the card's own units."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage, QPainter

    x, y, w, h = box
    image = QImage(max(1, round(w * detail)), max(1, round(h * detail)), QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    p = QPainter(image)
    for hint in (QPainter.RenderHint.Antialiasing, QPainter.RenderHint.TextAntialiasing,
                 QPainter.RenderHint.SmoothPixmapTransform):
        p.setRenderHint(hint)
    p.scale(image.width() / w, image.height() / h)
    p.translate(-x, -y)
    return image, p


def _cap(rgba: tuple[int, int, int, int], round_: float, tall: float, detail: float):
    """A bar's two rounded ends as one small picture (left half, right half)."""
    key = (rgba, round(round_, 2), round(tall, 2), detail)
    found = _CAPS.get(key)
    if found is None:
        from PySide6.QtCore import QRectF, Qt
        from PySide6.QtGui import QColor

        found, p = _part((0.0, 0.0, 2 * round_, tall), detail)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(*rgba))
        p.drawRoundedRect(QRectF(0, 0, 2 * round_, tall), round_, round_)
        p.end()
        if len(_CAPS) > 64:
            _CAPS.clear()
        _CAPS[key] = found
    return found


def _bar(d, rgba: tuple[int, int, int, int], x: float, y: float, w: float, tall: float, round_: float,
         detail: float) -> None:
    """A rounded bar for the engine: its two ends as pictures and one color between them, met on whole pixels."""
    cap = _cap(rgba, round_, tall, detail)
    half = cap.width() / 2
    left, right = round((x + round_) * detail) / detail, round((x + w - round_) * detail) / detail
    d.image(f"tier-vote:cap:{rgba}:{round_:.2f}:{tall:.2f}", cap, left - round_, y, round_, tall, (0, 0, half, cap.height()))
    if right > left:
        d.fill(rgba, left, y, right - left, tall)
    d.image(f"tier-vote:cap:{rgba}:{round_:.2f}:{tall:.2f}", cap, right, y, round_, tall,
            (half, 0, half, cap.height()))


class Layers:
    """A vote's card for the engine: the still card, the numbers a vote changes, the clock and what moves on its
    own (the item's name, the row an item lands in, the item in flight), with where the bars go. at(view) stacks
    them with the bars as they are now."""

    places = ()  # (core/painted.Aside hands over, unchanged, what has `places`)
    width, height = W, H

    def __init__(self, under, words, clock, rows: dict[str, Any], accent: tuple[int, int, int, int], detail: float,
                 over: list[tuple[str, Any, tuple[float, float, float, float]]]):
        self.under, self.words, self.clock, self.rows, self.accent = under, words, clock, rows, accent
        self.detail, self.over = detail, over

    def at(self, v: dict[str, Any]):
        from PySide6.QtGui import QColor

        from sprigcast.core import drawn

        d = drawn.Drawn(W, H)
        d.image("tier-vote:under", self.under, 0, 0, W, H)
        rows, bar = self.rows, float(v.get("bar", 1.0))
        if bar > 0:
            low = QColor(LOW_TIME)
            x, _y, wide, tall = TIME_BAR
            _bar(d, self.accent if bar > 0.25 else (low.red(), low.green(), low.blue(), 255), x, rows["bar_y"],
                 max(tall, wide * min(1.0, bar)), tall, tall / 2, self.detail)
        shares = vote_shares(v)
        for tier, tint, y in rows["rows"]:
            share, leads = shares.get(tier, (0.0, False))
            if share > 0.004:
                c = QColor(tint)
                _bar(d, (c.red(), c.green(), c.blue(), 255 if leads else 150), rows["bar_x"], y,
                     max(24.0, rows["bar_w"] * share), rows["tall"], rows["round"], self.detail)
        d.image("tier-vote:words", self.words, PANEL_BOX[0], PANEL_BOX[1], PANEL_BOX[2], PANEL_BOX[3] + rows["more"])
        d.image("tier-vote:clock", self.clock, *CLOCK_BOX)
        for key, image, box in self.over:
            d.image(key, image, *box)
        return d


def paint_layers(v: dict[str, Any], settings: dict[str, Any], detail: float = 1.0) -> Layers:
    """A vote's pictures (v: the view without what MOVED names). The card under the bars is kept until the list,
    the item or the look changes; a vote or a new second paints only the numbers or the clock, and an item landing
    or popping in only its own small picture."""
    from PySide6.QtCore import QRectF, Qt

    landed, art = v.get("landed"), v.get("art") or {}
    still = {k: x for k, x in v.items()
             if k not in ("votes", "left", "number", "of", "held", "picked", "fresh", "landed", *MOVED)}
    if landed is not None:  # (while it lands, the row it lands in is a picture of its own)
        still["landed"] = (*landed[:2], 0.0)
    key = (detail, repr(sorted(settings.items())), repr(sorted(still.items())))
    kept = _UNDER[0]
    if kept is None or kept[0] != key:
        kept = _UNDER[0] = (key, paint({**still, "votes": {}, "left": "", "number": 0, "of": 0}, settings, detail,
                                       "under"))
    file = (v.get("art") or {}).get(v["item"])
    rows = vote_rows(v, bool(file) and _picture(file, *(round(n * detail) for n in _box(file))) is not None)
    look = (detail, repr(sorted(settings.items())))
    # (each kept while it reads the same: a vote in the same second sends no clock, a new second no numbers)
    said = (look, repr(sorted((v.get("votes") or {}).items())), bool(v.get("picked")), repr(rows))
    if _WORDS[0] is None or _WORDS[0][0] != said:
        words, p = _part((*PANEL_BOX[:3], PANEL_BOX[3] + rows["more"]), detail)
        _votes(p, sg.Pen(p, settings), v, detail, "over")
        p.end()
        _WORDS[0] = (said, words)
    right = f"{v['number']} of {v['of']} · " + ("Paused" if v.get("held") else v["left"])
    if _CLOCK[0] is None or _CLOCK[0][0] != (look, right):
        clock, p = _part(CLOCK_BOX, detail)
        sg.Pen(p, settings).text(QRectF(*CLOCK_BOX), right, 28, align=Qt.AlignmentFlag.AlignRight)
        p.end()
        _CLOCK[0] = ((look, right), clock)
    words, clock = _WORDS[0][1], _CLOCK[0][1]
    from sprigcast.core.style import qcolor

    tint = qcolor(str(settings.get("accent_color") or "#8fd16a"))  # (sg.Pen's accent)
    accent = (tint.red(), tint.green(), tint.blue(), tint.alpha())
    over = []
    # (popping in, it swells a little past the panel's top and sides for a moment)
    box = (PANEL_BOX[0] - 20, PANEL_BOX[1] - 30, PANEL_BOX[2] + 40, rows["bar_y"] - 2 - PANEL_BOX[1] + 30)
    named = (look, v["item"], file, v.get("fresh"), repr(rows))
    if _NAME[0] is None or _NAME[0][0] != named:  # the item's name: a picture a frame only while it pops in
        name, p = _part(box, detail)
        _votes(p, sg.Pen(p, settings), v, detail, "name")
        p.end()
        _NAME[0] = (named, name)
    over.append(("tier-vote:name", _NAME[0][1], box))
    if landed is not None:
        (top, row_h, step), wide = rows_of(v)
        tiers = names_of(v.get("tiers") or START_TIERS)
        y = top + (tiers.index(landed[1]) if landed[1] in tiers else 0) * step
        box = (48 + name_block(v) + 8 - EDGE, y - EDGE, wide + 2 * EDGE, row_h + 2 * EDGE)
        hit = landed[2] >= FLY_S * 0.8  # (its glow; before that the row stands still: painted once)
        in_row = (look, repr(v["placed"]), repr(sorted(art.items())), repr(sorted((v.get("picks") or {}).items())),
                  repr(v.get("tiers")), landed[:2], landed[2] if hit else None, landed[2] >= FLY_S, box)
        if _ROW[0] is None or _ROW[0][0] != in_row:
            row, p = _part(box, detail)
            _pen, flying = _list(p, {**v, "landed": (*landed[:2], landed[2] if hit else 0.0)}, settings, detail, "only")
            p.end()
            _ROW[0] = (in_row, row, flying)
        over.append(("tier-vote:row", _ROW[0][1], box))
        flying = _ROW[0][2]
        if flying is not None and landed[2] < FLY_S:
            flying = (*flying[:4], landed[2] / FLY_S)
            at = fly_box(flying, art).adjusted(-EDGE, -EDGE, EDGE, EDGE)
            box = (at.x(), at.y(), at.width(), at.height())
            chip, p = _part(box, detail)
            _fly(p, sg.Pen(p, settings), flying, art, detail)
            p.end()
            over.append(("tier-vote:flying", chip, box))
    return Layers(kept[1], words, clock, rows, accent, detail, over)


PREVIEWS = {"vote": "A Vote", "drag": "I Drag"}  # right-click > Preview
PREVIEW_S = 8.0
# (Petal's review of every plugin, 2026-12-31: "a preview you can read") the settings' small Preview shows the part of
# the card a step is about, close up, in the Preview box's own shape so it fills the box. The real painter draws the
# whole card larger and the part is cut from it. (The larger preview and the Test menu still get the whole card.)
CLOSE_UPS = ("tab:start", "tab:lists", "tab:tiers", "tab:look")
CLOSE_SHAPE = 1280 / 1050  # the box's shape, less the clear room the Preview puts round a sample
CLOSE_AIR = 12.0  # the same small room round every part
CLOSE_MOST = 400.0  # The Lists and Pick a Look: as many whole tiers as end above this


def close_part(v: dict[str, Any], moment: str) -> tuple[tuple[float, float, float, float], bool]:
    """(the part of the card that moment shows as (x, y, w, h) in the box's shape, whether it stands alone). A part
    that stands alone (the vote panel, the tray) is taller than the box is wide: what the cut takes in beside it is
    painted over with the card's own colour, so no slice of the tiers shows at its edge."""
    (top, tall, step), _wide = rows_of(v)
    many = len(v.get("tiers") or TIERS)
    if moment == "tab:start":
        if "tray" in v:
            x, y, w, h = tray_spots(v)[0]
        else:
            x, y, w, h = PANEL_BOX[0], PANEL_BOX[1], PANEL_BOX[2], PANEL_BOX[3] + vote_rows(v, False)["more"]
        high = max(h + 2 * CLOSE_AIR, (w + 2 * CLOSE_AIR) / CLOSE_SHAPE)  # all of it, whichever way it is long
        return (x + w / 2 - high * CLOSE_SHAPE / 2, y + h / 2 - high / 2, high * CLOSE_SHAPE, high), True
    if moment == "tab:tiers":  # every tier, and the start of what's in them
        high = (many - 1) * step + tall + 2 * CLOSE_AIR
        return (48 - CLOSE_AIR, top - CLOSE_AIR, high * CLOSE_SHAPE, high), False
    whole = max(1, min(many, int((CLOSE_MOST - top + (step - tall)) // step)))
    foot = top + whole * step - 1  # ends after a whole tier, just short of the next one
    y = 0.0 if moment == "tab:look" else 40 - CLOSE_AIR  # Pick a Look: the card's own corner and edge
    x = 0.0 if moment == "tab:look" else 48 - CLOSE_AIR
    return (x, y, (foot - y) * CLOSE_SHAPE, foot - y), False


def close_up(view: dict[str, Any], settings: dict[str, Any], detail: float, moment: str):
    """That part of the card, as wide as the card and in the Preview box's shape."""
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QImage, QPainter

    (x, y, w, h), alone = close_part(view, moment)
    k = detail * W / w
    whole = paint(view, settings, k)
    out = QImage(round(W * detail), round(W * detail / CLOSE_SHAPE), QImage.Format.Format_ARGB32_Premultiplied)
    out.fill(0)
    p = QPainter(out)
    p.drawImage(QRectF(-x * k, -y * k, whole.width(), whole.height()), whole)
    if alone:  # the card's colour either side of it (read from the card, between the tiers and the panel)
        half = PANEL_BOX[2] / 2  # (the tray is as wide as the panel)
        color = whole.pixelColor(round((x + w / 2 - half - 10) * k), round((y + h / 2) * k))
        mid, side = out.width() / 2, (half + CLOSE_AIR) * k
        p.fillRect(QRectF(0, 0, mid - side, out.height()), color)
        p.fillRect(QRectF(mid + side, 0, out.width(), out.height()), color)
    p.end()
    return out


def sample_view(mine: bool = False, tiers: Tiers | None = None) -> dict[str, Any]:
    """A list part-way through, in the streamer's own tiers: what the settings' preview shows."""
    items = ["Cookies", "Chips", "Pretzels", "Popcorn"]
    tiers = tiers or list(START_TIERS)
    rows = names_of(tiers)
    at = [min(i, len(rows) - 1) for i in (0, 1, 2, 3)]  # where the sample's items and votes sit: the first rows
    placed: dict[str, list[str]] = {t: [] for t in rows}
    for item, row in (("Cookies", at[0]), ("Chips", at[1]), ("Pretzels", at[3])):
        placed[rows[row]].append(item)
    base = {"topic": "Snacks", "art": art_of(items, {}, "Snacks"), "placed": placed, "tiers": tiers}
    if mine:  # I Drag: the board being sorted, what's left waiting beside it
        return {**base, "state": "ranking", "mine": True, "picks": {}, "of": 8,
                "tray": ["Popcorn", "Fruit", "Ice Cream", "Candy", "Cheese"]}
    votes: dict[str, int] = {}
    for row, n in zip(at, (9, 14, 4, 1)):
        votes[rows[row]] = votes.get(rows[row], 0) + n
    return {**base, "state": "voting", "item": "Popcorn", "number": 4, "of": 8, "left": "0:12", "bar": 0.6,
            "votes": votes, "picks": {"Cookies": rows[at[0]], "Chips": rows[at[2]]}, "picked": True}


FILM_VOTE_S, FILM_S = 4.0, 6.5  # the Test's vote stays open this long; the whole of either Test


class Film:
    """A Test played in the settings pop-up's own Preview (Dew, build 13: "A Vote" made no visible change and
    "I Drag" stood still): the made-up list moving. A vote comes in, its clock runs down and the item lands in the
    tier that won; or, in I Drag, the waiting items go into rows one by one. It touches nothing of a real game."""

    def __init__(self, kind: str, settings: dict[str, Any]):
        self.kind, self.settings, self.seconds = kind, settings, FILM_S
        self.tiers = tiers_of(settings.get("tiers"))

    def view(self, t: float) -> dict[str, Any]:
        rows = names_of(self.tiers)
        if self.kind == "drag":
            out = sample_view(True, self.tiers)
            waiting = list(out["tray"])
            gone = min(len(waiting), int(t / (FILM_S / (len(waiting) + 1))))
            for n, item in enumerate(waiting[:gone]):  # one more of them in a row every second or so
                tier = rows[(2 * n + 1) % len(rows)]
                out["placed"][tier].append(item)
                if n == gone - 1:
                    since = t - gone * (FILM_S / (len(waiting) + 1))
                    if since < FLY_S + 0.4:
                        out["landed"] = (item, tier, since)
            out["tray"] = waiting[gone:]
            return out
        out = sample_view(False, self.tiers)
        if t < FILM_VOTE_S:  # the votes come in while the clock runs down
            share = min(1.0, (t + 0.4) / (FILM_VOTE_S - 0.6))
            out["votes"] = {tier: n for tier, n in ((tier, int(n * share)) for tier, n in out["votes"].items()) if n}
            out.update(left=sg.clock(FILM_VOTE_S - t), bar=max(0.0, 1 - t / FILM_VOTE_S))
            if t < FLY_S:
                out["fresh"] = t
            return out
        won = max(out["votes"], key=out["votes"].get, default=rows[0])  # the vote closes: it lands, and the next item is up
        out["placed"][won].append(out["item"])
        since = t - FILM_VOTE_S
        out.update(item="Fruit", number=5, votes={}, left=sg.clock(FILM_VOTE_S), bar=1.0, picked=False,
                   landed=("Popcorn", won, since))
        if since < FLY_S:
            out["fresh"] = since
        return out

    def picture(self, t: float, detail: float = 0.5):
        return paint(self.view(max(0.0, min(t, self.seconds))), self.settings, detail)

    def sound(self) -> None:
        return None  # (Tier Vote has no sounds)


@register(KIND)
class TierVoteSource(Source):
    label = "Tier Vote"
    defaults = {"mode": "chat", "first_list": "", "score": "most", "tiers": TIER_TEXT, "lists": LISTS, "order": "in_order", "vote_s": 20, "vote_how": "letters", "auto_restart": True, "next_s": 30,
                "only_live": True, "hide_idle": False, "pictures": True, "folder": "", "find_online": "any", "my_pick": True,
                "save_lists": True, "ideas": True, "idea_command": "!suggest", "idea_topic": "Chat's Picks",
                "idea_leaves": 10,
                **sg.PLACE_DEFAULTS, "give_leaves": True, "match_leaves": 5, "monthly_reset": True,
                "say_rounds": True, "say_winner": True, "title": "Tier Vote", **sg.LOOK_DEFAULTS}
    ranges = {"vote_s": (5, 300, 5, "s"), "next_s": (5, 600, 5, "s"), "match_leaves": (0, 10_000, 1, " leaves"),
              "idea_leaves": (0, 10_000, 1, " leaves")}
    choices = {"mode": [("chat", "Chat Votes"), ("mine", "I Drag")],
               "score": [("most", "Most Votes"), ("average", "Average Vote")],
               "order": [("in_order", "In Order"), ("shuffle", "Shuffled")],
               "vote_how": [("letters", "A Tier's Name or !tier"), ("command", "Only !tier")],
               "find_online": [("off", "Off"), ("free", "Free Pictures"), ("any", "Any Picture")]}
    labels = {"tiers": "", "mode": "Who Ranks", "first_list": "First List", "score": "An Item Lands On", "lists": "", "order": "List Order", "vote_s": "Vote Time", "vote_how": "How Chat Votes",
              "auto_restart": "Restart On Its Own",
              "next_s": "Pause Between Lists", "only_live": "Only While Live", "hide_idle": "Hide When Not Playing", **sg.PLACE_LABELS,
              "pictures": "Show Pictures", "folder": "Pictures Folder", "find_online": "Find Pictures Online", "my_pick": "My Pick Against Chat",
              "save_lists": "Save Finished Lists", "ideas": "Viewers Suggest Items", "idea_command": "Idea Command",
              "idea_topic": "Ideas Topic", "idea_leaves": "Leaves for an Idea Let In",
              "give_leaves": "Give Leaves", "match_leaves": "Leaves for Matching Chat",
              "say_rounds": "Say Each List", "say_winner":
              "Say the Month's Winner", "title": "Title"}
    # (user 2026-12-27: "does not look clunky and a long list... something similar like punishment") the lists are
    # cards; one opens to its name and its items as picture tiles (app/list_cards.py). An older SprigCast without
    # the cards still shows the table.
    tables = {"lists": (("Topic", "text", "Snacks"), ("Items, with commas", "text", "chips, popcorn, cookies"))}
    place_cards = ("play_twitch", "play_youtube", "play_kick", "play_tiktok")  # where chat votes: a card each
    pick_pills = ("mode",)  # Who Ranks: the two-way pick (app/step_controls.py), a drop-down before it
    list_cards = {"lists": {"title": "Lists", "icon": "pack:layers", "new": "New List", "most": MOST_ITEMS,
                            "count": ("{n} items", "1 item"), "picture": picture_of, "keep": keep_picture,
                            "hides": ("order", "pictures", "folder", "find_online")}}
    shows_when = {**{key: ("mode", ("chat",)) for key in (  # what only chat's votes use hides in I Drag
        "play_twitch", "play_youtube", "play_kick", "play_tiktok", "vote_how", "vote_s", "score", "my_pick",
        "give_leaves", "ideas")},
                  "first_list": ("mode", ("mine",)),  # the list I rank first: only I Drag asks
                  "next_s": ("auto_restart", (True,)), "match_leaves": ("give_leaves", (True,)),
                  "folder": ("pictures", (True,)), "find_online": ("pictures", (True,)), "idea_command": ("ideas", (True,)), "idea_topic": ("ideas", (True,)),
                  "idea_leaves": ("ideas", (True,))}
    cards = (("Game", ("lists", "order", "vote_s", "vote_how", "auto_restart", "next_s", "only_live", "my_pick")),
             ("Pictures", ("pictures", "folder", "find_online", "save_lists")),
             ("Chat", ("play_twitch", "play_youtube", "play_kick", "give_leaves", "match_leaves", "say_rounds")),
             ("Viewers' Ideas", ("ideas", "idea_command", "idea_topic", "idea_leaves")),
             ("Board", ("monthly_reset", "say_winner")),
             ("Card", ("hide_idle", "title", "accent_color", "text_color", "card_color", "font")))
    # (user 2026-12-27, Petal's rules for the shared plugin pop-up) Quick Start is all a new streamer needs: where
    # chat plays and how chat votes (Tier Vote's command is always !tier). Then a step for each thing the rest is
    # about; nothing is left for More. The lists' row has no name: its panel is called Lists.
    step_tabs = {"Quick Start": "Start", "The Lists": "Lists", "The Tiers": "Tiers", "The Game": "Game", "Leaves and Ideas": "Leaves",
                 "Leaderboard": "Board", "Pick a Look": "Look"}
    steps = (("Quick Start", ("mode", "first_list", "board", "play_twitch", "play_youtube", "play_kick", "play_tiktok", "vote_how")),
             ("The Lists", ("lists", "order", "pictures", "folder", "find_online")),
             ("The Tiers", ("tiers",)),
             ("The Game", ("vote_s", "score", "only_live", "auto_restart", "next_s", "my_pick", "save_lists", "say_rounds")),
             ("Leaves and Ideas", ("give_leaves", "match_leaves", "ideas", "idea_command", "idea_topic", "idea_leaves")),
             ("Leaderboard", ("monthly_reset", "say_winner")),
             ("Pick a Look", ("hide_idle", "title", "accent_color", "text_color", "card_color", "font")))
    # (Petal 2026-12-27, the less-text rule) no grey lines under the rows: a number's meaning is its unit
    # the streamer's own tiers as colored tiles (Petal's tiervote-tiers drawing); the editor is made further down
    own_fields = {"tiers": lambda text, dialog: tier_tiles(text, dialog)}
    # (Petal's Tier Vote spec, Quick Start) I Drag asks which list comes first, from the lists as they are in the
    # pop-up now; the Tier Board opens from here in both ways (Bramble's shared rows)
    live_choices = {"first_list": lambda values: first_lists(values)}
    row_buttons = {"board": ("Tier Board", "Open Board", lambda values, dialog: open_board(api_of(dialog)))}
    tab_samples = {"Quick Start": "tab:start", "The Lists": "tab:lists", "The Tiers": "tab:tiers",
                   "The Game": "tab:start", "Pick a Look": "tab:look"}
    step_bars = {"play_twitch": "Chat Plays", "tiers": "Tiers", "lists": "Lists", "pictures": "Pictures", "give_leaves": "Leaves", "ideas": "Viewers' Ideas"}
    sleeps = True
    keeps_picture = True
    sharp = True
    own_sprig = (W, H)
    own_sprig_corner = "top_left"
    own_sprig_height = 0.5
    channel_order = painted.Frame.channel_order

    @classmethod
    def sample(cls, settings: dict[str, Any], detail: float = 1.0, simulation: str | None = None):
        mine = simulation == "drag" if simulation in PREVIEWS else settings.get("mode") == "mine"
        shown, settings = sample_view(mine, tiers_of(settings.get("tiers"))), {**cls.defaults, **settings}
        if simulation in CLOSE_UPS:  # a step of the settings: what it is about, close enough to read
            return close_up(shown, settings, detail, simulation)
        return paint(shown, settings, detail)

    @classmethod
    def simulations(cls, settings: dict[str, Any]) -> list[tuple[str, str, str]]:
        # (Dew 2026-12-30) right-click > Preview: the card as it looks in a vote, or while I drag, before a real one
        return [(sid, label, "") for sid, label in PREVIEWS.items()]

    @classmethod
    def film(cls, settings: dict[str, Any], simulation: str) -> Film | None:
        return Film(simulation, {**cls.defaults, **settings}) if simulation in PREVIEWS else None

    def simulate(self, simulation: str) -> bool:
        """The made-up list part-way through, on the card for a few seconds, in the streamer's own tiers. No vote
        counts, nothing is said in chat and no board changes. With a list on, the card already shows the real one."""
        if simulation not in PREVIEWS:
            return False
        if GAME.state == "stopped":
            _STATE["preview"] = (simulation == "drag", time.monotonic() + PREVIEW_S)
        return True

    def __init__(self, source_id: str, settings: dict[str, Any]):
        super().__init__(source_id, settings)
        self._frame = painted.Frame()
        self._card = painted.Aside(self._frame)
        self._layers, self._moved = None, None  # a vote's pictures for the engine, and how its bars last stood
        self._stacks = False  # the last frame asked for was the engine's stack, not one painted picture
        self.status = "ok"

    @property
    def size(self) -> tuple[int, int]:
        return W, H

    def update(self, settings: dict[str, Any]) -> None:
        super().update(settings)
        self._card.forget()

    def sleep(self) -> None:
        self._frame.release()
        self._layers = None

    def video_frame(self):
        now = time.monotonic()
        mine, until = _STATE.get("preview") or (False, 0.0)
        if until and (now >= until or GAME.state != "stopped"):  # over, or a real list began
            _STATE.pop("preview", None)
            until = 0.0
        if until:
            self._way(False)
            return sg.show_card(self, sample_view(mine, tiers_of(self.settings.get("tiers"))), True, paint, W, H)
        shown = view(now)
        from sprigcast.core import drawn

        if drawn.wanted() and stacked(shown):
            # the native engine stacks the vote's card and draws its bars: a bar's step paints and sends nothing
            self._way(True)
            settings = {**self.defaults, **self.settings}
            still = {k: x for k, x in shown.items() if k not in MOVED}
            landed = self._card.picture(("layers", repr(sorted(still.items())), repr(sorted(settings.items())),
                                         self.detail), paint_layers, still, settings, self.detail)
            moved = repr([shown.get(k) for k in MOVED])
            if landed is not None:
                self._layers = landed
            elif self._layers is None or moved == self._moved:
                return None
            self._moved = moved
            return self._layers.at(shown)
        self._way(False)
        return sg.show_card(self, shown, shown["state"] not in ("stopped", "paused"), paint, W, H)

    def _way(self, stacks: bool) -> None:
        """The card goes from one painted picture to the engine's stack, or back: a painting of the other kind that
        is still running is never handed over (Alder 2026-12-31: a vote that ended while its card was painted gave
        the stack to the engine as pixels, and the engine was started again; a vote that began while the list was
        painted took a plain picture for the stack)."""
        if stacks != self._stacks:
            self._stacks, self._layers, self._moved = stacks, None, None
            self._card.drop()


sg.controls(KIND, "Tier Vote", ACTIONS, TierVoteSource.defaults)

# The Tiers step ----------------------------------------------------------------------------------------------------
# (user 2026-12-28 "looks good", Petal's tiervote-tiers drawing) The streamer's own tiers: a colored tile each, five
# across, a dashed Add last. A pressed tile opens a card under them with its Name, Color and Order, a trash in its bar.

TIERS_ACROSS, TIER_TILE_H = 5, 52


def tier_tiles(text: str, dialog):
    """The "tiers" setting's editor for the settings pop-up (own_fields). It holds the setting's text like a text
    box does (text, setText, textChanged)."""
    return _tier_tiles_class()(text, dialog)


@functools.cache
def _tier_tiles_class():
    """The editor's class, made once (no Qt at import). (Dew 2026-12-30) A class made anew for each pop-up was never
    let go by Qt, and it held the pop-up it was made for: every opening stayed in memory."""
    from PySide6.QtCore import QRectF, Qt, Signal
    from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPainterPath, QPen
    from PySide6.QtWidgets import (
        QAbstractButton,
        QFrame,
        QGridLayout,
        QHBoxLayout,
        QLabel,
        QLineEdit,
        QPushButton,
        QVBoxLayout,
        QWidget,
    )

    from sprigcast.app import settings_parts, theme
    from sprigcast.app.card import FIELD_STYLE
    from sprigcast.core.lang import tt

    class _Tile(QAbstractButton):
        def __init__(self, name: str = "", color: str = "") -> None:
            super().__init__()
            self.name, self.color, self.picked = name, color, False
            self.setFixedHeight(TIER_TILE_H)
            self.setMinimumWidth(56)
            self.setCursor(Qt.CursorShape.PointingHandCursor)
            self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            self.setAccessibleName(name or tt("Add"))

        def paintEvent(self, _event) -> None:  # noqa: N802
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            box = QRectF(self.rect())
            font = QFont(self.font())
            if not self.color:  # the last one: a dashed edge and a plain green "+ Add"
                lit = self.hasFocus() or self.underMouse()
                pen = QPen(QColor(theme.ACCENT if lit else theme.EDGE_STRONG), 1.0)
                pen.setDashPattern([3, 3])
                p.setPen(pen)
                p.drawRoundedRect(box.adjusted(0.5, 0.5, -0.5, -0.5), 9, 9)
                font.setPixelSize(13)
                font.setBold(True)
                p.setFont(font)
                p.setPen(QColor(theme.ACCENT))
                p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "+  " + tt("Add"))
                return
            inner = box.adjusted(4, 4, -4, -4) if self.picked else box
            path = QPainterPath()
            path.addRoundedRect(inner, 7 if self.picked else 9, 7 if self.picked else 9)
            p.fillPath(path, QColor(self.color))
            if self.picked:  # the open one: a ring around it, a little apart
                p.setPen(QPen(QColor(theme.ACCENT), 2))
                p.drawRoundedRect(box.adjusted(1, 1, -1, -1), 10, 10)
            size = 20 if len(self.name) <= 2 else 14
            font.setPixelSize(size)
            font.setWeight(QFont.Weight.Black if size == 20 else QFont.Weight.ExtraBold)
            while size > 9 and QFontMetricsF(font).horizontalAdvance(self.name) > inner.width() - 8:
                size -= 1  # never cut: the longest name in the narrowest tile goes a size smaller
                font.setPixelSize(size)
            p.setFont(font)
            p.setPen(QColor("#1b1b12" if dark_words(self.color) else "#ffffff"))
            p.drawText(inner, Qt.AlignmentFlag.AlignCenter, self.name)

    def small(words: str) -> QPushButton:
        button = QPushButton(tt(words))
        button.setStyleSheet(theme.button_style(12, "3px 14px"))
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setAutoDefault(False)
        button.setFixedHeight(28)
        return button

    def rule() -> QFrame:
        line = QFrame()
        line.setFixedHeight(1)
        line.setStyleSheet(f"background: {theme.PANE_LINE}; border: none;")
        return line

    class TierTiles(QWidget):
        textChanged = Signal(str)  # noqa: N815 (Qt's name, so the form treats it like a text box)
        own_row = True  # the whole width of its panel, no name beside it

        def __init__(self, text: str, dialog) -> None:
            super().__init__()
            self.tiers: Tiers = tiers_of(text)
            self.at, self.busy, self.reset = -1, False, None
            lay = QVBoxLayout(self)
            lay.setContentsMargins(0, 8, 0, 10)
            lay.setSpacing(10)
            self.grid = QGridLayout()
            self.grid.setContentsMargins(0, 0, 0, 0)
            self.grid.setSpacing(8)
            for column in range(TIERS_ACROSS):
                self.grid.setColumnStretch(column, 1)
            lay.addLayout(self.grid)
            self.tiles: list[_Tile] = []
            self.add = _Tile()
            self.add.setParent(self)
            self.add.clicked.connect(self.add_one)
            self.card = QFrame()
            self.card.setObjectName("tierCard")
            self.card.setStyleSheet(f"#tierCard {{ background: {theme.RAISED}; border: 1px solid {theme.EDGE_STRONG};"
                                    " border-radius: 10px; }")
            inside = QVBoxLayout(self.card)
            inside.setContentsMargins(12, 6, 12, 6)
            inside.setSpacing(0)
            bar = QHBoxLayout()
            self.title = QLabel()
            self.title.setObjectName("setRowName")
            bar.addWidget(self.title, 1)
            self.bin = QPushButton()
            self.bin.setObjectName("listBin")
            self.bin.setAutoDefault(False)
            self.bin.setCursor(Qt.CursorShape.PointingHandCursor)
            self.bin.setToolTip(tt("Remove"))
            self.bin.setAccessibleName(tt("Remove"))
            self.bin.setFixedSize(30, 30)
            self.bin.setStyleSheet("QPushButton#listBin { background: transparent; border: none; }")
            self.bin.clicked.connect(self.remove)
            bar.addWidget(self.bin)
            inside.addLayout(bar)
            self.name = QLineEdit()
            self.name.setMaxLength(TIER_LETTERS)
            self.name.setStyleSheet(FIELD_STYLE)
            self.name.setFixedWidth(200)
            self.name.setAccessibleName(tt("Name"))
            self.name.textEdited.connect(self._named)
            self.name.editingFinished.connect(self._name_done)
            inside.addWidget(rule())
            inside.addWidget(settings_parts.SetRow("Name", self.name))
            self.color = QLineEdit()  # the whole code; the shared color pill shows and edits it
            self.color.setAccessibleName(tt("Color"))
            self.color.textChanged.connect(self._colored)
            pill = dialog._color_row(self.color) if hasattr(dialog, "_color_row") else self.color
            pill.setFixedWidth(200)
            inside.addWidget(rule())
            inside.addWidget(settings_parts.SetRow("Color", pill))
            self.earlier, self.later = small("Earlier||order"), small("Later||order")  # (Poppy) not "later in time"
            self.earlier.clicked.connect(lambda: self.move(-1))
            self.later.clicked.connect(lambda: self.move(1))
            order = QHBoxLayout()
            order.setContentsMargins(0, 0, 0, 0)
            order.setSpacing(8)
            order.addWidget(self.earlier)
            order.addWidget(self.later)
            inside.addWidget(rule())
            inside.addWidget(settings_parts.SetRow("Order", order))
            lay.addWidget(self.card)
            self.deal()

        # the setting's text, as a text box holds it
        def text(self) -> str:
            return tier_text(self.tiers)

        def setText(self, words: str) -> None:  # noqa: N802
            tiers = tiers_of(words)
            if tiers != self.tiers:
                self.tiers, self.at = tiers, -1
                self.deal()
                self.textChanged.emit(self.text())

        def _changed(self) -> None:
            self.textChanged.emit(self.text())

        # the tiles
        def deal(self) -> None:
            while len(self.tiles) < len(self.tiers):
                tile = _Tile("-", "#000000")
                tile.setParent(self)  # shown with no parent it is a window of its own for a moment: a blink
                tile.clicked.connect(lambda _on=False, n=len(self.tiles): self.pick(n))
                self.tiles.append(tile)
            for n, tile in enumerate(self.tiles):
                self.grid.removeWidget(tile)
                shown = n < len(self.tiers)
                tile.setVisible(shown)
                if shown:
                    tile.name, tile.color = self.tiers[n]
                    tile.picked = n == self.at
                    tile.setAccessibleName(tile.name)
                    tile.setToolTip(tile.name)
                    self.grid.addWidget(tile, *divmod(n, TIERS_ACROSS))
                    tile.update()
            self.grid.removeWidget(self.add)
            room = len(self.tiers) < MOST_TIERS
            self.add.setVisible(room)
            if room:
                self.grid.addWidget(self.add, *divmod(len(self.tiers), TIERS_ACROSS))
            self._show_card()

        def _show_card(self) -> None:
            open_ = 0 <= self.at < len(self.tiers)
            self.card.setVisible(open_)
            if not open_:
                return
            name, color = self.tiers[self.at]
            self.busy = True
            self.title.setText(name)
            if self.name.text() != name:
                self.name.setText(name)
            if self.color.text().lower() != color:
                self.color.setText(color)
            self.busy = False
            few = len(self.tiers) <= FEWEST_TIERS
            self.bin.setEnabled(not few)  # two at least: the trash goes gray
            try:
                from sprigcast.app.menu_look import line_icon

                self.bin.setIcon(line_icon("trash", 18, theme.MUTED if few else theme.CLOSE_RED))
            except Exception:  # noqa: BLE001 - no icon: the word
                self.bin.setText("×")
            self.earlier.setEnabled(self.at > 0)
            self.later.setEnabled(self.at < len(self.tiers) - 1)

        def pick(self, n: int) -> None:
            self.at = -1 if n == self.at else n  # (a second press closes its card)
            self.deal()

        def add_one(self) -> None:
            if len(self.tiers) >= MOST_TIERS:
                return
            taken = {name.lower() for name, _color in self.tiers}
            name = next(n for n in ("New Tier", *(f"New Tier {i}" for i in range(2, 20))) if n.lower() not in taken)
            self.tiers.append((name, next_color(self.tiers)))
            self.at = len(self.tiers) - 1
            self.deal()
            self._changed()
            self.name.setFocus()
            self.name.selectAll()

        def remove(self) -> None:
            if not 0 <= self.at < len(self.tiers) or len(self.tiers) <= FEWEST_TIERS:
                return
            del self.tiers[self.at]
            self.at = -1
            self.deal()
            self._changed()

        def move(self, by: int) -> None:
            to = self.at + by
            if not (0 <= self.at < len(self.tiers) and 0 <= to < len(self.tiers)):
                return
            self.tiers[self.at], self.tiers[to] = self.tiers[to], self.tiers[self.at]
            self.at = to
            self.deal()
            self._changed()

        def _named(self, words: str) -> None:
            """A new name as it's typed: taken when it isn't empty and no other tier has it (capitals ignored)."""
            if self.busy or not 0 <= self.at < len(self.tiers):
                return
            name = " ".join(words.split())[:TIER_LETTERS].strip()
            others = {n.lower() for i, (n, _c) in enumerate(self.tiers) if i != self.at}
            if not name or name.lower() in others or name == self.tiers[self.at][0]:
                return
            self.tiers[self.at] = (name, self.tiers[self.at][1])
            self.title.setText(name)
            tile = self.tiles[self.at]
            tile.name = name
            tile.setAccessibleName(name)
            tile.update()
            self._changed()

        def _name_done(self) -> None:
            if 0 <= self.at < len(self.tiers) and self.name.text() != self.tiers[self.at][0]:
                self.name.setText(self.tiers[self.at][0])  # an empty name, or another tier's: the old one stays

        def _colored(self, code: str) -> None:
            if self.busy or not 0 <= self.at < len(self.tiers):
                return
            code = code.strip().lower()[:7]
            if len(code) != 7 or code[0] != "#" or any(c not in "0123456789abcdef" for c in code[1:]):
                return
            if code != self.tiers[self.at][1]:
                self.tiers[self.at] = (self.tiers[self.at][0], code)
                self.tiles[self.at].color = code
                self.tiles[self.at].update()
                self._changed()

        # Reset Tiers, in the bar of the panel this sits in
        def showEvent(self, event) -> None:  # noqa: N802
            super().showEvent(event)
            if self.reset is not None:
                return
            panel = self.parentWidget()
            while panel is not None and not hasattr(panel, "title_head"):
                panel = panel.parentWidget()
            if panel is None:
                return
            self.reset = small("Reset Tiers")
            self.reset.clicked.connect(self.reset_tiers)
            panel.title_head.addWidget(self.reset)

        def reset_tiers(self, _on: bool = False, sure: bool | None = None) -> None:
            """S to F again, after asking."""
            if sure is None:
                from sprigcast.app.message import confirm

                sure = confirm(self.window(), "Reset Tiers?", "Your tiers go back to S, A, B, C, D and F.",
                               "Reset Tiers", "Cancel")
            if sure:
                self.setText(TIER_TEXT)

    return TierTiles


# The Tier Board ----------------------------------------------------------------------------------------------------
# (user 2026-12-27: "a mode we can drag and drop ourselves", "more control of tier vote also voting mode"; Petal's
# drawing tiervote-board, which the user called "a lot better") One window for both ways. I Drag: every item waits in
# "Not Ranked Yet" and is dragged into a row (or pressed, then S, A, B, C, D or F). Chat Votes: the same board fills
# as chat votes, with the vote on now beside it, and a placed item can still be dragged to another row.

BOARD_ROW, BOARD_LETTER, BOARD_TILE, BOARD_GAP = 72, 54, (78.0, 60.0), 6.0
BOARD_BESIDE = 12  # between the rows and Voting Now
BOARD_CHROME = 146  # the Tier Board's head, foot and edges around its rows
BOARD_LOW = 60.0  # a row lower than this (eight tiers and up) holds wide tiles: the name beside the picture
_TOOL: dict[str, Any] = {"window": None}


def board_name(tiers: Tiers | None) -> float:
    """How wide the Tier Board's name blocks are: what the longest name needs, 54 at least and 112 at most."""
    longest = max((len(name) for name, _color in tiers or ()), default=1)
    return float(BOARD_LETTER) if longest <= 2 else min(112.0, max(float(BOARD_LETTER), 22 + longest * 9.5))


def board_spots(placed: dict[str, list[str]], tray: list[str] | None, width: float,
                tiers: Tiers | None = None, room_for: int = 0, fill: float = 0.0) -> dict[str, Any]:
    """Where everything on the Tier Board is, for its painter and its pointer: {"rows": {tier: (x, y, w, h)},
    "tray": (x, y, w, h) or None, "tiles": [(item, tier or "", place, (x, y, w, h))], "height", "name"}. A row
    with more than fits shrinks its tiles, never cuts one; the tray wraps onto more lines. More or fewer tiers
    than six share the same height evenly."""
    rows, tiles, y = {}, [], 0.0
    tw, th = BOARD_TILE
    names = names_of(tiers)
    name = board_name(tiers)
    tall = float(BOARD_ROW) if len(names) == len(TIERS) else \
        (len(TIERS) * (BOARD_ROW + BOARD_GAP) - len(names) * BOARD_GAP) / len(names)
    if tray is None and fill > len(names) * (tall + BOARD_GAP) - BOARD_GAP:
        # fill: the height the board has with its tray (I Drag). Without one (Chat Votes) the rows share that
        # room evenly, so the window is one height whoever ranks (Petal, PR 3113)
        tall = (fill + BOARD_GAP) / len(names) - BOARD_GAP
    room = width - name - 2 * BOARD_GAP
    for tier in names:
        rows[tier] = (0.0, y, width, tall)
        items = placed.get(tier, [])
        if tall < BOARD_LOW:  # a low row: the name beside the picture in a wider tile, whole, at its usual size
            high = tall - 8
            wides = [high * 1.3 + 16 + len(item) * 7.2 for item in items]
            k = min(1.0, room / max(1.0, sum(wides) + BOARD_GAP * (len(items) - 1))) if items else 1.0
            x = name + BOARD_GAP
            for n, (item, wide) in enumerate(zip(items, wides)):
                tiles.append((item, tier, n, (x, y + 4, wide * k, high)))
                x += wide * k + BOARD_GAP
        else:
            k = min(1.0, room / max(1.0, len(items) * (tw + BOARD_GAP) - BOARD_GAP)) if items else 1.0
            for n, item in enumerate(items):
                tiles.append((item, tier, n, (name + BOARD_GAP + n * (tw + BOARD_GAP) * k,
                                             y + (tall - th * k) / 2, tw * k, th * k)))
        y += tall + BOARD_GAP
    box = None
    if tray is not None:
        across = max(1, int((width - 28 + BOARD_GAP) // (tw + BOARD_GAP)))
        # room_for: the whole list's count, so the tray keeps its height as items leave it (Dew, build 16: the
        # window changed height after each drop)
        down = max(1, -(-max(len(tray), room_for) // across))
        top = y + 6
        box = (0.0, top, width, 36 + 14 + down * (th + BOARD_GAP) - BOARD_GAP + 14)
        for n, item in enumerate(tray):
            tiles.append((item, "", n, (14 + (n % across) * (tw + BOARD_GAP),
                                       top + 50 + (n // across) * (th + BOARD_GAP), tw, th)))
        y = top + box[3]
    else:
        y -= BOARD_GAP
    return {"rows": rows, "tray": box, "tiles": tiles, "height": y, "name": name}


def board_drop(spots: dict[str, Any], x: float, y: float, moving: str = "") -> tuple[str, int] | None:
    """Where an item let go at (x, y) lands: (tier, its place in the row), ("", 0) for the tray, None for nowhere."""
    for tier, (rx, ry, rw, rh) in spots["rows"].items():
        if rx <= x < rx + rw and ry - BOARD_GAP / 2 <= y < ry + rh + BOARD_GAP / 2:
            here = [(n, box) for item, t, n, box in spots["tiles"] if t == tier]
            return tier, sum(1 for _n, (bx, _by, bw, _bh) in here if x > bx + bw / 2)
    box = spots["tray"]
    if box is not None and box[0] <= x < box[0] + box[2] and box[1] <= y < box[1] + box[3]:
        return "", 0
    return None


def _tool_settings(api) -> dict[str, Any] | None:
    return community.settings_of(api, KIND, TierVoteSource.defaults)


def _set_setting(api, key: str, value: Any) -> None:
    """One of Tier Vote's settings changed from the Tier Board (Who Ranks): kept on its sprig like the pop-up does."""
    for source in getattr(getattr(api, "col", None), "sources", ()) or ():
        if source.kind == KIND:
            source.settings[key] = value
            changed = getattr(api, "settings_changed", None) or getattr(api, "changed", None)
            if callable(changed):
                try:
                    changed()
                except Exception:  # noqa: BLE001 (an API of another version)
                    log.debug("tier vote: the change wasn't announced", exc_info=True)
            return


def _dim(widget, dim: bool) -> None:
    """A pick that can't be used looks it (half as strong), and looks itself again when it can."""
    if dim == (widget.graphicsEffect() is not None):
        return
    if not dim:
        widget.setGraphicsEffect(None)
        return
    from PySide6.QtWidgets import QGraphicsOpacityEffect

    faint = QGraphicsOpacityEffect(widget)
    faint.setOpacity(0.45)
    widget.setGraphicsEffect(faint)


def open_board(api) -> None:
    """Show the Tier Board (one at a time; it raises the one already open)."""
    window = _TOOL.get("window")
    if window is not None:
        try:
            window.show()
            window.raise_()
            window.activateWindow()
            return
        except RuntimeError:  # its Qt side was deleted
            _TOOL["window"] = None
    window = _TOOL["window"] = BoardWindow(api)
    from sprigcast.app.modal import over_popup

    over_popup(window)  # (opened from its settings pop-up: takes clicks while that is open)
    window.show()


open_board.over_plugins = True  # opened from its card in Tools > Plugins it stays over that window: Done goes back there


def BoardWindow(api, width: int = 980):  # noqa: N802
    return _board_class()(api, width)


@functools.cache
def _board_class():
    """The Tier Board's class, made once on first use (no Qt at import; a class per window is never let go)."""
    from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
    from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPainterPath, QPen
    from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

    from sprigcast.app import card, plugin_steps, pop_look, theme
    from sprigcast.app.segmented import Segmented
    from sprigcast.core.lang import tr

    def rect(box) -> QRectF:
        return QRectF(*box)

    class _Bar(QWidget):
        """A tier's share of the vote: rounded at both ends, and with any votes at all at least a dot."""

        def __init__(self, color: str) -> None:
            super().__init__()
            self.color, self.share = color, 0
            self.setFixedHeight(10)

        def value(self) -> int:
            return self.share

        def setValue(self, share: int) -> None:  # noqa: N802
            if share != self.share:
                self.share = share
                self.update()

        def paintEvent(self, event) -> None:  # noqa: N802
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setPen(Qt.PenStyle.NoPen)
            h = float(self.height())
            p.setBrush(QColor(theme.BG))
            p.drawRoundedRect(QRectF(0, 0, self.width(), h), h / 2, h / 2)
            if self.share > 0:
                p.setBrush(QColor(self.color))
                p.drawRoundedRect(QRectF(0, 0, max(h, self.width() * self.share / 100), h), h / 2, h / 2)
            p.end()

    class _Rows(QWidget):
        """The rows S to F and the tray, painted, with the dragging done here."""

        def __init__(self, owner) -> None:
            super().__init__()
            self.owner = owner
            self.picked = ""  # the tile pressed last: S, A, B, C, D or F sends it to that row
            self.drag: tuple[str, QPointF, QPointF] | None = None  # (item, where it was pressed, where it is)
            self.setMouseTracking(True)
            self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            self.setAccessibleName("Tier Board")

        def spots(self) -> dict[str, Any]:
            tray = [i for i in GAME.tray if i != self._moving()] if GAME.mine and GAME.state != "stopped" else None
            tiers, items = self.owner.tiers(), self.owner.items_now()
            fill = 0.0
            if tray is None and items:  # as tall as it is with the whole list waiting in the tray
                fill = board_spots({}, list(items), float(self.width() + self.owner.beside()), tiers,
                                   len(items))["height"]
                fill = min(fill, self.owner.most_rows())  # on a small screen: no taller than fits without a scroll
            return board_spots(GAME.placed if GAME.state != "stopped" else {}, tray, float(self.width()), tiers,
                               len(items) if tray is not None else 0, fill)

        def _moving(self) -> str:
            """The item being dragged, once the pointer has really moved."""
            drag = self.drag
            return drag[0] if drag is not None and (drag[2] - drag[1]).manhattanLength() > 6 else ""

        def fit(self) -> None:
            if not self._moving():  # never a jump in size under the pointer
                self.setFixedHeight(int(self.spots()["height"]) + 2)

        def _movable(self, item: str, tier: str) -> bool:
            return GAME.mine or bool(tier)

        def _tile_at(self, pos) -> tuple[str, str] | None:
            for item, tier, _n, box in reversed(self.spots()["tiles"]):
                if rect(box).contains(pos):
                    return item, tier
            return None

        def mousePressEvent(self, event) -> None:  # noqa: N802
            hit = self._tile_at(event.position()) if event.button() == Qt.MouseButton.LeftButton else None
            if hit is not None and self._movable(*hit):
                self.picked = hit[0]
                self.drag = (hit[0], event.position(), event.position())
                self.setFocus()
            else:
                self.picked = ""
            self.update()
            event.accept()  # never the window's own drag

        def mouseMoveEvent(self, event) -> None:  # noqa: N802
            if self.drag is not None:
                self.drag = (self.drag[0], self.drag[1], event.position())
                self.update()
            else:
                hit = self._tile_at(event.position())
                self.setCursor(Qt.CursorShape.OpenHandCursor if hit and self._movable(*hit)
                               else Qt.CursorShape.ArrowCursor)
            event.accept()

        def mouseReleaseEvent(self, event) -> None:  # noqa: N802
            drag, self.drag = self.drag, None
            if drag is not None and (drag[2] - drag[1]).manhattanLength() > 6:  # a press alone only picks it
                to = board_drop(self.spots(), drag[2].x(), drag[2].y())
                if to is not None:
                    self.owner.move_item(drag[0], to[0], to[1] if to[0] else None)
            self.update()
            event.accept()

        def keyPressEvent(self, event) -> None:  # noqa: N802
            # without dragging: press a tile, then its tier's name (when that's one letter) or its row's number
            tier = vote_of("10" if event.text() == "0" else event.text(), "letters", names_of(self.owner.tiers()))
            if self.picked and tier:
                self.owner.move_item(self.picked, tier, None)
            elif self.picked and GAME.mine and event.key() in (Qt.Key.Key_Backspace, Qt.Key.Key_Delete):
                self.owner.move_item(self.picked, "", None)
            else:
                super().keyPressEvent(event)

        def _tile(self, p, box: QRectF, item: str, lit: bool = False, lifted: bool = False) -> None:
            path = QPainterPath()
            path.addRoundedRect(box, 9, 9)
            p.fillPath(path, QColor(theme.RAISED))
            file = self.owner.art.get(item)
            band = min(20.0, box.height() * 0.34)
            if box.width() > box.height() * 1.9:  # a low row's wide tile: the picture at the left, its name beside
                side = box.height() * 1.3 if file else 0.0
                picture = None
                if file:
                    try:
                        picture = _picture(file, int(side * 2), int(box.height() * 2))
                    except Exception:  # noqa: BLE001 (a file that went away)
                        picture = None
                if picture is not None:
                    p.save()
                    p.setClipPath(path)
                    p.drawImage(QRectF(box.x(), box.y(), side, box.height()), picture)
                    p.restore()
                font = QFont(self.font())
                font.setPixelSize(12)
                font.setWeight(QFont.Weight.DemiBold)
                p.setFont(font)
                p.setPen(QColor(theme.TEXT_BRIGHT))
                room = QRectF(box.x() + side + 6, box.y(), box.width() - side - 12, box.height())
                p.drawText(room, Qt.AlignmentFlag.AlignCenter,
                           p.fontMetrics().elidedText(item, Qt.TextElideMode.ElideRight, int(room.width())))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.setPen(QPen(QColor(theme.ACCENT), 2) if lit or lifted else QPen(QColor(theme.EDGE_STRONG), 1))
                p.drawPath(path)
                return
            if file:
                try:
                    picture = _picture(file, int(box.width() * 2), int(box.height() * 2))
                except Exception:  # noqa: BLE001 (a file that went away)
                    picture = None
                if picture is not None:
                    p.save()
                    p.setClipPath(path)
                    p.drawImage(box, picture)
                    p.fillRect(QRectF(box.x(), box.bottom() - band, box.width(), band), QColor(10, 14, 12, 190))
                    p.restore()
            font = QFont(self.font())
            font.setPixelSize(max(9, int(min(12.0, box.height() * 0.2))))
            font.setWeight(QFont.Weight.DemiBold)
            p.setFont(font)
            p.setPen(QColor("#f2f7f3") if file else QColor(theme.TEXT_BRIGHT))  # on a picture's dark band: light
            words = p.fontMetrics().elidedText(item, Qt.TextElideMode.ElideRight, int(box.width() - 8))
            where = QRectF(box.x() + 4, box.bottom() - band, box.width() - 8, band) if file else box
            p.drawText(where, Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap if not file
                       else Qt.AlignmentFlag.AlignCenter, item if not file and " " in item else words)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(theme.ACCENT), 2) if lit or lifted else QPen(QColor(theme.EDGE_STRONG), 1))
            p.drawPath(path)

        def paintEvent(self, event) -> None:  # noqa: N802
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            spots = self.spots()
            moving = self._moving()
            to = board_drop(spots, self.drag[2].x(), self.drag[2].y()) if moving else None
            bold = QFont(self.font())
            bold.setPixelSize(24)
            bold.setWeight(QFont.Weight.Black)
            name_w = spots["name"]
            for tier, tint in self.owner.tiers():
                row = rect(spots["rows"][tier])
                path = QPainterPath()
                path.addRoundedRect(row, 10, 10)
                p.fillPath(path, QColor(theme.PANE_FILL))
                p.save()
                p.setClipPath(path)
                p.fillRect(QRectF(row.x(), row.y(), name_w, row.height()), QColor(tint))
                p.restore()
                size = min(24.0 if len(tier) <= 2 else 16.0, row.height() * 0.5)
                bold.setPixelSize(int(size))
                while size > 9 and QFontMetricsF(bold).horizontalAdvance(tier) > name_w - 10:
                    size -= 1  # the longest name in the widest block: a size smaller, never cut
                    bold.setPixelSize(int(size))
                p.setFont(bold)
                p.setPen(QColor("#1b1b12" if dark_words(tint) else "#ffffff"))
                p.drawText(QRectF(row.x(), row.y(), name_w, row.height()), Qt.AlignmentFlag.AlignCenter, tier)
                p.setBrush(Qt.BrushStyle.NoBrush)
                if to is not None and to[0] == tier:  # the row the item would land in
                    p.setPen(QPen(QColor(theme.ACCENT), 2))
                    p.drawRoundedRect(row.adjusted(1, 1, -1, -1), 10, 10)
                else:
                    p.setPen(QPen(QColor(theme.PANE_LINE), 1))
                    p.drawPath(path)
            box = spots["tray"]
            if box is not None:
                tray = rect(box)
                path = QPainterPath()
                path.addRoundedRect(tray, 10, 10)
                p.fillPath(path, QColor(theme.PANE_FILL))
                p.save()
                p.setClipPath(path)
                p.fillRect(QRectF(tray.x(), tray.y(), tray.width(), 36), QColor(theme.PANE_TITLE))  # its title bar
                p.restore()
                p.setPen(QPen(QColor(theme.ACCENT if to is not None and to[0] == "" else theme.PANE_LINE),
                              2 if to is not None and to[0] == "" else 1))
                p.drawPath(path)
                title = QFont(self.font())
                title.setPixelSize(13)
                title.setWeight(QFont.Weight.ExtraBold)
                p.setFont(title)
                p.setPen(QColor(theme.TEXT_BRIGHT))
                p.drawText(QRectF(tray.x() + 14, tray.y(), tray.width() - 28, 36),
                           Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                           tr("Not Ranked Yet"))
                p.setPen(QPen(QColor(theme.PANE_LINE), 1))
                p.drawLine(QPointF(tray.x() + 1, tray.y() + 36), QPointF(tray.right() - 1, tray.y() + 36))
            gap_at = None
            for item, tier, n, tile in spots["tiles"]:
                spot = rect(tile)
                if moving and to is not None and to[0] == tier and tier and n >= to[1] and item != moving:
                    spot.translate(spot.width() + BOARD_GAP, 0)  # the others make room where it will land
                if item == moving:
                    continue
                self._tile(p, spot, item, lit=item == self.picked and not moving)
            if moving and to is not None and to[0]:
                here = [rect(t) for _i, tr_, _n, t in spots["tiles"] if tr_ == to[0] and _i != moving]
                w, h = (here[0].width(), here[0].height()) if here else BOARD_TILE
                h = min(h, rect(spots["rows"][to[0]]).height() - 8)
                row = rect(spots["rows"][to[0]])
                x = spots["name"] + BOARD_GAP + to[1] * (w + BOARD_GAP)
                gap_at = QRectF(min(x, row.right() - w - BOARD_GAP), row.y() + (row.height() - h) / 2, w, h)
                pen = QPen(QColor(theme.ACCENT), 1.5, Qt.PenStyle.DashLine)
                p.setPen(pen)
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawRoundedRect(gap_at, 9, 9)
            if moving:
                at = self.drag[2]
                self._tile(p, QRectF(at.x() - BOARD_TILE[0] / 2, at.y() - BOARD_TILE[1] / 2, *BOARD_TILE), moving,
                           lifted=True)
            p.end()

    class _Board(card.CardDialog):
        def __init__(self, api, width: int) -> None:
            super().__init__("Tier Board", None, width=width)
            self.setModal(False)
            self.api = api
            self.art: dict[str, str] = {}
            self._seen = None
            self._idle: list[str] = []
            self.flat_shell(None)
            plugin_steps.frame_head(self, "pack:layers")  # the settings pop-up's head: line icon, 48 high, its band
            self.body.setContentsMargins(0, 0, 0, 0)
            self.body.setSpacing(0)
            head = self._head.layout()
            self.lists = card.combo(14)  # the app's own drop-down: thin arrow, its whole border
            self.lists.setFixedWidth(200)
            self.lists.setAccessibleName("List")
            self.lists.activated.connect(lambda _i: self._start(self.lists.currentText()))
            head.setStretchFactor(self.heading, 0)  # the list pick sits beside the title
            head.addWidget(self.lists)
            head.addStretch(1)
            self.mode = Segmented([("chat", "Chat Votes"), ("mine", "I Drag")], "chat")
            self.mode.picked.connect(self._mode)
            head.addWidget(self.mode)

            well = QWidget()  # the darkest: the rows, the tray and Voting Now are cards on it
            well.setObjectName("boardWell")
            well.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
            well.setStyleSheet(f"#boardWell {{ background: {theme.BG}; border: none; }}")
            middle = QHBoxLayout(well)
            middle.setContentsMargins(14, 14, 14, 14)
            middle.setSpacing(BOARD_BESIDE)
            self.rows = _Rows(self)
            left = QVBoxLayout()
            left.setSpacing(0)
            # (the PC check of 0.7 test build 15) with no Tier Vote on a bloom the picks did nothing and didn't say why
            self.note = QWidget()
            line = QHBoxLayout(self.note)
            line.setContentsMargins(0, 0, 0, 12)  # on the rows' left edge
            line.setSpacing(8)
            mark = QLabel()  # (Petal) amber: it needs you
            try:
                from sprigcast.app import menu_look

                mark.setPixmap(menu_look.line_icon("pack:info", 18, theme.WARN).pixmap(18, 18))
            except Exception:  # noqa: BLE001 (an app without that icon: the words say it)
                mark.hide()
            line.addWidget(mark)
            self.note_words = pop_look.text("Add Tier Vote to a bloom to use the board.",
                                            f"color: {theme.TEXT_BRIGHT}; font-size: 14px; font-weight: 700;")
            line.addWidget(self.note_words, 1)
            self.note.hide()
            left.addWidget(self.note)
            left.addWidget(self.rows)
            left.addStretch(1)
            middle.addLayout(left, 1)

            # Voting Now: the item chat votes on, how it's going, Place Now and Skip
            self.voting = QWidget()
            self.voting.setObjectName("votingNow")
            self.voting.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
            self.voting.setFixedWidth(320)
            self.voting.setStyleSheet(f"#votingNow {{ background: {theme.PANE_FILL}; border: 1px solid"
                                      f" {theme.PANE_LINE}; border-radius: 10px; }}")
            card_box = QVBoxLayout(self.voting)
            card_box.setContentsMargins(1, 1, 1, 0)
            card_box.setSpacing(0)
            bar_top = QWidget()  # its title bar, as Not Ranked Yet's: 36 high on the band colour, a line under it
            bar_top.setObjectName("votingBar")
            bar_top.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
            bar_top.setFixedHeight(36)
            bar_top.setStyleSheet(f"#votingBar {{ background: {theme.PANE_TITLE}; border: none; border-bottom: 1px solid"
                                  f" {theme.PANE_LINE}; border-top-left-radius: 9px; border-top-right-radius: 9px; }}")
            top = QHBoxLayout(bar_top)
            top.setContentsMargins(13, 0, 13, 0)
            name = pop_look.text("Voting Now", f"color: {theme.TEXT_BRIGHT}; font-size: 13px; font-weight: 800;"
                                               " background: transparent;", wrap=False)
            top.addWidget(name)
            top.addStretch(1)
            self.left = pop_look.text("", pop_look.NOTE, wrap=False)
            top.addWidget(self.left)
            card_box.addWidget(bar_top)
            side = QVBoxLayout()
            side.setContentsMargins(13, 10, 13, 14)
            side.setSpacing(8)
            card_box.addLayout(side)
            what = QHBoxLayout()
            what.setSpacing(12)
            self.thumb = QLabel()  # the item's picture, when it has one
            self.thumb.setFixedSize(int(BOARD_TILE[0]), int(BOARD_TILE[1]))
            self.thumb.setStyleSheet("background: transparent;")
            what.addWidget(self.thumb)
            names = QVBoxLayout()
            names.setSpacing(2)
            self.item = pop_look.text("", f"color: {theme.TEXT_BRIGHT}; font-size: 17px; font-weight: 800;"
                                          " background: transparent;")
            names.addStretch(1)
            names.addWidget(self.item)
            self.count = pop_look.text("", pop_look.NOTE, wrap=False)
            names.addWidget(self.count)
            names.addStretch(1)
            what.addLayout(names, 1)
            side.addLayout(what)
            self.bars: dict[str, tuple[_Bar, QLabel]] = {}
            self.bar_lines = QVBoxLayout()
            self.bar_lines.setSpacing(6)
            self._bars_for: Tiers = []
            side.addLayout(self.bar_lines)
            self._fill_bars()
            acts = QHBoxLayout()
            acts.setSpacing(8)
            small = theme.button_style(16, "7px 14px") + \
                "QPushButton { border-radius: 16px; padding: 7px 14px; font-size: 14px; font-weight: 800; }"  # three in a narrow card
            self.b_place = self._button(acts, "Place Now", small + theme.APPLY_COLORS, lambda: self._do(next_item))
            self.b_hold = self._button(acts, "Pause", small,
                                       lambda: self._do(resume if GAME.held_left is not None else pause))
            self.b_skip = self._button(acts, "Skip", small, lambda: self._do(skip_item))
            acts.addStretch(1)
            side.addLayout(acts)
            side.addStretch(1)
            wrap = QVBoxLayout()
            wrap.addWidget(self.voting)
            wrap.addStretch(1)
            middle.addLayout(wrap)
            self.body.addWidget(well)

            done = self.add_buttons("Done", None, close=True)
            row = self.button_row
            self.foot_plain = theme.button_style(15, "4px 16px") + \
                "QPushButton { font-size: 14px; font-weight: 800; min-height: 20px; }"  # the pop-up's foot: 30 high
            self.b_vote = pop_look.button("Start Voting", self.foot_plain + theme.SAVE_COLORS)
            self.b_vote.clicked.connect(self._vote)
            self.b_over = pop_look.button("Start Over", self.foot_plain)
            self.b_over.clicked.connect(lambda: self._start(GAME.topic))
            self.b_save = pop_look.button("Save Picture", self.foot_plain)
            self.b_save.clicked.connect(self._save)
            for n, button in enumerate((self.b_vote, self.b_over, self.b_save)):
                button.setAutoDefault(False)
                button.setFixedHeight(30)
                row.insertWidget(n, button)
            done.setStyleSheet(theme.button_style(15, "4px 26px") + theme.CANCEL_COLORS  # Cancel's rounded slate
                               + "QPushButton { font-size: 14px; font-weight: 800; min-height: 20px; }")
            done.setFixedHeight(34)
            self.foot_edge(14)
            done.setAutoDefault(False)
            self._timer = QTimer(self)
            self._timer.setInterval(250)
            self._timer.timeout.connect(self.refresh)
            self.refresh()

        def _button(self, row, words, style, run) -> QPushButton:
            button = pop_look.button(words, style)
            button.setAutoDefault(False)
            button.clicked.connect(run)
            row.addWidget(button)
            return button

        def showEvent(self, event) -> None:  # noqa: N802
            super().showEvent(event)
            self._timer.start()  # it looks again only while it's open
            self.refresh()

        def hideEvent(self, event) -> None:  # noqa: N802
            self._timer.stop()
            super().hideEvent(event)

        # What its buttons do ---------------------------------------------------------------------------------------

        def _do(self, fn, data: dict | None = None) -> None:
            settings = _tool_settings(self.api)
            if settings is not None:
                fn(settings, time.monotonic(), data)
                self.refresh()

        def move_item(self, item: str, tier: str, at: int | None) -> None:
            self._do(move, {"item": item, "tier": tier, **({} if at is None else {"at": at})})
            self.rows.picked = item if any(item in row for row in GAME.placed.values()) or item in GAME.tray else ""

        def _start(self, topic: str) -> None:
            self._do(start_now, {"list": topic})

        def _mode(self, value: str) -> None:
            _set_setting(self.api, "mode", value)
            topic = GAME.topic if GAME.state != "stopped" else self.lists.currentText()
            self._start(topic)  # the same list, the other way

        def _vote(self) -> None:
            self._do(stop if GAME.state == "voting" else start_now,
                     None if GAME.state == "voting" else {"list": self.lists.currentText()})

        def _save(self) -> None:
            settings = _tool_settings(self.api)
            if settings is not None:
                save_picture(settings, _folder(self.api))

        # What it shows ---------------------------------------------------------------------------------------------

        def items_now(self) -> list[str]:
            """The list on the board: the running one, else the one picked."""
            if GAME.state != "stopped":
                return list(GAME.items)
            return self._idle

        def most_rows(self) -> float:
            """The tallest the rows can be before the window no longer fits its screen."""
            try:
                return float(card.screen_room(self).height() - BOARD_CHROME)
            except Exception:  # noqa: BLE001 (no screen to ask: tests)
                return 1e9

        def beside(self) -> int:
            """How much wider the rows are without Voting Now beside them (I Drag)."""
            return 0 if self.voting.isHidden() else self.voting.width() + BOARD_BESIDE

        def tiers(self) -> Tiers:
            """The tiers on the board: the running list's own, else the ones in the settings."""
            if GAME.state != "stopped":
                return GAME.tiers
            return tiers_of((_tool_settings(self.api) or TierVoteSource.defaults).get("tiers"))

        def _fill_bars(self) -> None:
            """A bar for each tier of this list, made again when the tiers change."""
            tiers = self.tiers()
            if tiers == self._bars_for:
                return
            self._bars_for = list(tiers)
            while self.bar_lines.count():
                line = self.bar_lines.takeAt(0)
                while line.layout() is not None and line.layout().count():
                    widget = line.layout().takeAt(0).widget()
                    if widget is not None:
                        widget.deleteLater()
            self.bars = {}
            # a light theme writes the names in its dark text: yellow on cream can't be read
            pale = QColor(theme.TEXT_BRIGHT).lightness() < 128
            longest = max(len(name) for name, _color in tiers)
            for tier, tint in tiers:
                line = QHBoxLayout()
                line.setSpacing(8)
                letter = QLabel(tier)
                letter.setFixedWidth(14 if longest <= 2 else min(96, 12 + longest * 8))
                letter.setStyleSheet(f"color: {theme.TEXT_BRIGHT if pale else name_ink(tint)}; font-weight: 800;"
                                     " background: transparent;")
                bar = _Bar(tint)
                share = QLabel("0%")
                share.setFixedWidth(38)
                share.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                share.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 700; background: transparent;")
                line.addWidget(letter)
                line.addWidget(bar, 1)
                line.addWidget(share)
                self.bar_lines.addLayout(line)
                self.bars[tier] = (bar, share)

        def refresh(self) -> None:
            from sprigcast.core.lang import tr  # (words set after it opens stayed English in Spanish and French)

            settings = _tool_settings(self.api)
            added = settings is not None
            settings = settings or dict(TierVoteSource.defaults)
            mine = settings.get("mode") == "mine"
            votes = Counter(GAME.votes.values())
            seen = (added, mine, GAME.version, GAME.state, GAME.held_left is not None, tuple(sorted(votes.items())),
                    repr(GAME.placed), tuple(GAME.tray), tuple(sorted(GAME.art.items())), repr(self.tiers()),
                    self.lists.currentText())
            now = time.monotonic()
            if GAME.state == "voting":
                left = GAME.held_left if GAME.held_left is not None else GAME.ends - now
                self.left.setText(tr("Paused") if GAME.held_left is not None else f"{max(0, int(left + 0.999))} s")
            if seen == self._seen:
                return
            self._seen = seen
            self.art = dict(GAME.art) if settings.get("pictures", True) else {}
            every = _lists(settings)
            topics = [topic for topic, _items in every]
            if [self.lists.itemText(i) for i in range(self.lists.count())] != topics:
                self.lists.clear()
                self.lists.addItems(topics)
            if GAME.topic in topics and GAME.state != "stopped":
                self.lists.setCurrentIndex(topics.index(GAME.topic))
            picked = self.lists.currentText()  # the list that waits: the board is as tall as it will be with it
            self._idle = next((list(items) for topic, items in every if topic == picked), [])
            self.mode.set_value("mine" if mine else "chat")
            self.note.setVisible(not added)
            for widget in (self.lists, self.mode, self.rows):
                widget.setEnabled(added)
                _dim(widget, not added)
            # (Petal; Dew, build 16) at full strength Voting Now, the foot's buttons and the pick looked usable
            for widget in (self.voting, self.b_vote, self.b_over, self.b_save):
                _dim(widget, not added)
            voting = GAME.state == "voting"
            self.voting.setVisible(not mine)
            total = sum(votes.values())
            self.item.setText(GAME.items[GAME.at] if voting else "")
            file = self.art.get(GAME.items[GAME.at]) if voting else None
            self.thumb.setVisible(bool(file))
            if file:
                from PySide6.QtGui import QPixmap

                ratio = self.devicePixelRatioF()
                w, h = self.thumb.width(), self.thumb.height()
                try:
                    shot = QPixmap(int(w * ratio), int(h * ratio))
                    shot.fill(Qt.GlobalColor.transparent)
                    q = QPainter(shot)
                    q.setRenderHint(QPainter.RenderHint.Antialiasing)
                    clip = QPainterPath()
                    clip.addRoundedRect(QRectF(0, 0, w * ratio, h * ratio), 8 * ratio, 8 * ratio)
                    q.setClipPath(clip)  # rounded like the tiles
                    q.drawImage(0, 0, _picture(file, int(w * ratio), int(h * ratio)))
                    q.end()
                    shot.setDevicePixelRatio(ratio)
                    self.thumb.setPixmap(shot)
                except Exception:  # noqa: BLE001 (a file that went away)
                    self.thumb.hide()
            if not voting:
                self.count.setText(tr("No vote is on"))
            elif total == 1:
                self.count.setText(tr("{at} of {of} · 1 vote", at=GAME.at + 1, of=len(GAME.items)))
            else:
                self.count.setText(tr("{at} of {of} · {n} votes", at=GAME.at + 1, of=len(GAME.items), n=total))
            if not voting:
                self.left.setText("")
            self._fill_bars()
            for tier, (bar, share) in self.bars.items():
                part = round(100 * votes.get(tier, 0) / total) if voting and total else 0
                bar.setValue(part)
                share.setText(f"{part}%")
            for button in (self.b_place, self.b_hold, self.b_skip):
                button.setEnabled(voting)
            self.b_hold.setText(tr("Resume") if GAME.held_left is not None else tr("Pause"))
            self.b_vote.setVisible(not mine)
            self.b_vote.setEnabled(added)
            self.b_vote.setText(tr("Stop Voting") if voting else tr("Start Voting"))
            # (Petal) the red pill's own padding made it 2 px taller than the foot's other buttons: a last jump
            stop_look = theme.REMOVE_PILL + "QPushButton { font-size: 14px; padding: 4px 16px; }"
            self.b_vote.setStyleSheet(stop_look if voting else self.foot_plain + theme.SAVE_COLORS)
            self.b_over.setEnabled(added and GAME.state != "stopped")
            self.b_save.setEnabled(added and any(GAME.placed.values()))
            self.rows.fit()
            self.rows.update()

    return _Board


try:
    from sprigcast.plugin_hooks import register_tool

    register_tool("Tier Vote", open_board)
except Exception:  # noqa: BLE001 (an older SprigCast without plugin tools)
    log.debug("tier vote: no Tools entry", exc_info=True)



# The Leaderboard step in its settings, and Back Up, Restore and Clear Data in the pop-up's foot (user 2026-12-27:
# "a leaderboard within the plugin option", "all data should have a backup or clear option") --------------------

def board_rows() -> list[tuple]:
    """This month's board, best first: who, the items they put where chat did, and the lists they played."""
    return [(row.get("name", ""), f"{int(row.get('score', 0)):,}", f"{int(row.get('plays', 0)):,}")
            for _key, row in BOARD.ranked()]


def past_winners() -> list[tuple]:
    return [(community.month_name(w.get("month", "")), w.get("name", ""), f"{int(w.get('score', 0)):,} Matches")
            for w in reversed(BOARD.winners)]


def reset_month_now() -> None:
    """Reset Now: this month's scores start again (nobody is made the month's winner; best lists and past winners
    stay)."""
    BOARD.rows = {}
    BOARD.save()


if hasattr(community, "Leaderboard"):  # the shared plugin pop-up draws it
    TierVoteSource.leaderboard = community.Leaderboard("Leaderboard", ("Matches", "Lists"), board_rows, past_winners,
                                                       reset_month_now, files=("tier_vote.json",))
