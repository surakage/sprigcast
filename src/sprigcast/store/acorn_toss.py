"""Acorn Toss: viewers throw acorns, berries and more at your stream from the SprigCast Twitch extension, and each
one splats where they aimed. Drawn by SprigCast itself (no web page, no browser overlay).

Add Acorn Toss (+ → Plugins → Acorn Toss) to the blooms it should show on: it gets its own sprig filling the canvas,
on top of everything else, and stays see-through. Viewers open the extension on Twitch (the Throw tab, or the
button on the video), pick something, tap where it should land, and it flies in from the bottom and splats there.
Each costs Chat Bot points (your "Leaves"), set per item; a viewer waits Each Viewer Waits between throws.

    Acorn, Berry, Pinecone, Leaf Pile, Mud Ball, Tomato, Egg, Snowball, Cream Pie, Water Balloon, Slime, Banana,
    Rubber Duck, Donut, Pillow, Glitter Bomb, Spaghetti, Fish, Paint Bomb, Cupcake, Honey Pot, Mushroom, Popcorn
                       our own throwables, each with its own splat and sound (on/off and a cost each)
    My Pictures        a folder of your own pictures: each one is a throwable named after its file (Your Cost each);
                       a small copy of each (96 px) goes to the extension so viewers see what they pick
    Free Throw Every   each viewer gets one free throw this often (off)
    Acorn Storm        once viewers spend Storm Goal points on throws in a stream, every throw is free for Storm
                       Lasts, with a bar on stream (off)
    Most On Screen     past it, the oldest splat goes first (12)
    Size               Small, Medium or Large
    Splats Stay        how long a splat stays before it drips off (4 s)
    Sounds             each throwable has its own volume

(user 2026-12-23, our own take on what Viewer Attack has)
    Specials           Owl Swoop, Bee Swarm, Peck Peck, Stink Cloud, Big Bark, Critter Stampede, Chimeling Says: the
                       Village Critters take over the screen with their own sounds (acorn_specials); Bits by default
    Scares             Ghost Scare, Bat Swarm, Spider Drop, Lights Out: a fright with a loud sound (acorn_pranks)
    Memes              Cool Shades, Clown Nose, Party Hat, Crown, Fancy Mustache, Googly Eyes stick on the
                       streamer's face (they follow the face the webcam sees, core.faces; with no webcam or no face found, they sit
                       where the viewer tapped; Meme Size), and Air Horn, Ba Dum Tss, Sad Trombone
    Screen Shows       (user 2026-12-24) Rain Shower, Thunderstorm, Fireworks, Blizzard, Autumn Gust, Confetti Party,
                       Meteor Shower, Bubble Bath, Fog Bank: weather and parties over the whole screen (acorn_weather)
    Sound Pranks, Screen Trouble, Sticky Messes   (user 2026-12-26: "to annoy the streamer ... block his view or play
                       sounds or cause stuff") acorn_trouble: sounds alone; Earthquake, Upside Down, Blurry Vision,
                       Ink Splash; Tar Splat, Bubble Gum, Spider Web stay until wiped (a hotkey, right-click,
                       !toss wipe, acorns.clear) or Messes Stay At Most
    Paid With          Leaves only, Bits only, both, or Free, for each throwable, special, scare, meme and your own
    Set Them All       one Paid With, Leaves price and Bits price for a whole group (or everything) at once
    The Pouch          what a viewer bought and didn't throw yet (bundles, a Stamp Card's prize, a saved Bits Basket,
                       Bits that couldn't play): kept on this PC between streams (acorn_extras); nothing runs out
    Bundles            10 or 25 of one thing for Leaves, 10% and 20% off (you set both)
    Medals             Bronze, Silver, Gold, Platinum for 5, 10, 15, 25 of one thing; a Platinum shows on stream
    Stamp Card         a stamp a stream day; Stamps In a Row fill it and win a special; Bits buy a missed day
    Golden Acorn       a Bits goal: whoever's Bits reach it throws the Golden Acorn
    Acorn Storm        a Leaves goal and a Bits goal: either one starts it
    Moderators         !toss on|off <thing>, !toss price <thing|all> <n>, !toss bits <thing|all> <n>,
                       !toss free <thing|all>, !toss storm, !toss clear

Light on purpose: nothing is drawn while nothing is on screen, each picture is made once, and with the new engine
the throws are a list the engine draws.

Apps: {"do": "acorns.throw", "item": "acorn", "x": 0.5, "y": 0.4} throws one (a test, or your own events),
{"do": "acorns.special", "special": "tar"} plays a special as a test, {"do": "acorns.clear"} wipes the screen.

A SprigCast store plugin: add it from Tools → Plugin store.
"""

from __future__ import annotations

import itertools
import logging
import math
import random
import sys
import threading
import time
import weakref
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from sprigcast import acorn_extras, acorn_pranks, acorn_specials, acorn_trouble, art_packs
from sprigcast.chat.feed import CHAT_READERS, FEED
from sprigcast.control.native import ApiError, commit_settings, register_action
from sprigcast.core import drawn, motion, painted
from sprigcast.core.lang import tr
from sprigcast.core.source import Source, register
from sprigcast.plugin_hooks import register_hotkeys, register_item_menu

log = logging.getLogger(__name__)

PLUGIN = {"id": "acorn_toss", "name": "Acorn Toss", "version": 109, "adds": "Source", "platforms": ("twitch",),
          "works_with": "The SprigCast Twitch extension",
          "needs": ("The SprigCast Twitch extension, for viewers to throw",
                    "Chat Bot points (Leaves), for throws paid with Leaves (optional)",
                    "Bits turned on for the extension, for throws paid with Bits (optional)",
                    "A webcam, for memes that follow your face (optional)"),
          "about": "Viewers throw acorns, berries and more at your stream from the Twitch extension. Each splats where they aim.",
          "new": "Set Them All asks before it changes many prices, and Back Up, Restore and Clear Data keep viewers' "
                 "stamps and medals safe. Before: Chat's settings are on the Goals step, so Extras is shorter."}

KIND = "acorn_toss"
W, H = 1920, 1080
# (id, name, usual cost, colour of its splat): our own art, drawn below (user 2026-12-23: own art only)
# (user 2026-12-23 "implement bits as well") Bits a throw costs, from the extension's products in the developer
# console (throw-<n>: the Bits amounts in BITS_TIERS); 0: Leaves only
BITS_TIERS = (0, 10, 25, 50, 100, 250, 500, 1000)
BITS_DEFAULT = {"acorn": 10, "berry": 10, "pinecone": 25, "leaves": 25, "mud": 50, "tomato": 10, "egg": 10,
                "snowball": 10, "pie": 50, "balloon": 25, "slime": 50,
                "banana": 10, "duck": 25, "donut": 25, "pillow": 10, "glitter": 50, "spaghetti": 25, "fish": 25, "paint": 50, "cupcake": 25, "honey": 50, "mushroom": 25, "popcorn": 10}
# (user 2026-12-23 "acorn toss points for some bits for others") how each throwable is paid for in the Twitch extension
PAY_WAYS = (("both", "Leaves or Bits"), ("leaves", "Leaves Only"), ("bits", "Bits Only"),
            # (user 2026-12-23 "allow the streamer to modify the points, and the bits ... they can set for free")
            ("free", "Free"))
BITS_DEFAULT.update({f"sp_{sid}": bits for sid, _n, _c, _s, bits, _a in acorn_specials.SPECIALS})
SPECIALS = acorn_specials.SPECIALS  # (user 2026-12-23 "premium ones like sounds") scenes with the Village Critters
SP = tuple(f"sp:{sid}" for sid, *_rest in SPECIALS)  # their ids as things to throw
SP_COST = 1000  # Leaves, if a streamer sells one for Leaves too
STAMP_PRIZES = (("random", "A Random Special"), *((f"sp:{sid}", name) for sid, name, *_r in SPECIALS))
MOD_HELP = ("!toss on|off <thing>, !toss price <thing|all> <Leaves>, !toss bits <thing|all> <Bits>, "
            "!toss free <thing|all>, !toss storm, !toss wipe, !toss clear, !toss pause, !toss resume")
SPECIALS_AT_ONCE = 2
ITEMS = (("acorn", "Acorn", 50, "#8a5a2b"), ("berry", "Berry", 50, "#c0304a"), ("pinecone", "Pinecone", 100, "#6d4a2a"),
         ("leaves", "Leaf Pile", 100, "#d9822b"), ("mud", "Mud Ball", 200, "#5e4128"),
         # (user 2026-12-23 "add more throwables")
         ("tomato", "Tomato", 100, "#d8342a"), ("egg", "Egg", 100, "#f3c21f"), ("snowball", "Snowball", 100, "#eef5ff"),
         ("pie", "Cream Pie", 250, "#fff6e4"), ("balloon", "Water Balloon", 150, "#6cc4f2"), ("slime", "Slime", 250, "#7fd23e"),
         # (user 2026-12-23 "need more throwables", "more options")
         ("banana", "Banana", 100, "#f5d23c"),
         ("duck", "Rubber Duck", 150, "#ffd83a"),
         ("donut", "Donut", 150, "#ff8fc4"),
         ("pillow", "Pillow", 100, "#e6e0fa"),
         ("glitter", "Glitter Bomb", 250, "#e86ad0"),
         ("spaghetti", "Spaghetti", 200, "#e0402a"),
         ("fish", "Fish", 200, "#7fb8d8"),
         ("paint", "Paint Bomb", 250, "#b06aff"),
         ("cupcake", "Cupcake", 150, "#ffb0d6"),
         ("honey", "Honey Pot", 250, "#f0a020"),
         ("mushroom", "Mushroom", 150, "#e8382e"),
         ("popcorn", "Popcorn", 100, "#fff2c8"))
# (user 2026-12-26) "tossed items can be points", and "things that will affect the stream completely should be bits":
# what is thrown is for Leaves, every special for Bits (a streamer can change either, thing by thing)
PAY_DEFAULT = {**{i: "leaves" for i, _n, _c, _s in ITEMS}, "custom": "leaves",
               **{f"sp_{sid}": "bits" for sid in acorn_specials.IDS}}
NAMES = {i: n for i, n, _c, _s in ITEMS}
FLY_S = 0.35  # (user 2026-12-26 "instant or faster") it is there almost as it is thrown
POP_S = 0.18
FADE_S = 0.8
MOST_FPS = 30
PICTURE_TYPES = (".png", ".webp", ".jpg", ".jpeg", ".gif")
CUSTOM_MOST = 12
_LEAVES: weakref.WeakValueDictionary = weakref.WeakValueDictionary()
CHAT_READERS.add(KIND)  # moderators' !toss
PLAYING: list = []  # specials on screen now (acorn_specials.Special), under _LOCK
GOLD = {"bits": 0}  # this stream's Bits toward the Golden Acorn
BANNER = {"words": "", "until": 0.0}  # a line across the top a few seconds (a Platinum medal, the Golden Acorn)
_CHAT = {"version": -1, "seen": None}


@dataclass
class Throw:
    item: str
    x: float  # where it lands, 0 to 1 of the canvas
    y: float
    born: float
    name: str = ""
    turn: float = 0.0
    seed: int = 0
    side: float = 0.0  # where it comes from along the bottom, -1 to 1 of a third of the width
    heard: set = field(default_factory=set)  # its sounds already played: (where, sound)
    tag: bool = True  # who threw it is shown beside where it landed (not for each of a Barrage's two dozen)


_LOCK = threading.Lock()
THROWS: list[Throw] = []
_LAST: dict[str, float] = {}  # viewer key -> when they last threw
_FREE: dict[str, float] = {}  # viewer key -> when they last threw for free
_SETTINGS: dict[str, Any] = {}  # the leaf's settings, for the extension (the UI thread)
SIZES = (("small", "Small"), ("medium", "Medium"), ("large", "Large"))
# (user 2026-12-26: it is "to annoy the streamer ... block his view") a splat is big enough to be in the way
SPLAT_SIZES = (*SIZES, ("huge", "Huge"))
SIZE_PX = {"small": 140, "medium": 240, "large": 360, "huge": 520}
MESS_LONGEST_S = 6 * 3600.0  # "until I wipe it off": this long at the very most
STORM = {"spent": 0, "bits": 0, "until": 0.0, "bar_until": 0.0}  # this stream's points toward the Acorn Storm, and the storm


def size_px(settings: dict[str, Any]) -> float:
    return SIZE_PX.get(str(settings.get("size_pick") or "large"), SIZE_PX["large"])


def storm_on(now: float) -> bool:
    return STORM["until"] > now


def storm_view(settings: dict[str, Any], now: float) -> dict | None:
    """For the extension: {"goal", "spent"} toward the storm, or {"until": unix s} while it blows."""
    goal = int(_n(settings, "storm_goal", 0, 0, 10_000_000))
    bits_goal = int(_n(settings, "storm_bits_goal", 0, 0, 1_000_000))
    if not goal and not bits_goal:
        return None
    if storm_on(now):
        return {"until": int(time.time() + STORM["until"] - now)}
    return {"goal": goal, "spent": min(goal, int(STORM["spent"])), "bits_goal": bits_goal,
            "bits": min(bits_goal, int(STORM["bits"]))}


def new_stream() -> None:
    """The stream started again: the storm's goal starts from nothing."""
    STORM.update(spent=0, bits=0, until=0.0, bar_until=0.0)
    GOLD["bits"] = 0


def _n(settings: dict[str, Any], key: str, default: float, low: float, high: float) -> float:
    try:
        return min(high, max(low, float(settings.get(key, default))))
    except (TypeError, ValueError):
        return default


def custom_pictures(settings: dict[str, Any]) -> list[Path]:
    folder = str(settings.get("folder") or "").strip().strip('"')
    if not folder:
        return []
    try:
        found = sorted(p for p in Path(folder).iterdir() if p.suffix.lower() in PICTURE_TYPES and p.is_file())
    except OSError:
        return []
    return found[:CUSTOM_MOST]


def menu(settings: dict[str, Any], now: float | None = None) -> list[list]:
    """What viewers can throw: [id, name, cost in points (-1: not for points), Bits (0: none)] (the extension's Throw tab)."""
    s = {**AcornTossSource.defaults, **settings}
    out = [[i, n, leaves_cost(s, i), bits_of(s, i), ""] for i, n, _c, _ in ITEMS if s.get(f"on_{i}", True)]
    cost = leaves_cost(s, "custom")
    out += [[f"my:{p.stem[:30]}", p.stem.replace("_", " ").replace("-", " ").title()[:30], cost, bits_of(s, "custom"), ""]
            for p in custom_pictures(s)]
    out += [[f"sp:{sid}", name, leaves_cost(s, f"sp_{sid}"), bits_of(s, f"sp_{sid}"), "note" if sid == "chime" else acorn_specials.GROUP[sid]]
            for sid, name, *_rest in SPECIALS if s.get(f"on_sp_{sid}", True)]
    now = time.monotonic() if now is None else now
    for row in out:
        _seen_price(_part(row[0]), row[3], now)
    return [row for row in out if row[2] >= 0 or row[3] > 0]  # one that can't be paid for at all isn't shown


# (Heather/Primrose 2026-12-23) a Bits receipt pays only for what costs that much: a throw-10 product can't buy a
# 500 Bits special. A price that changed in the last two minutes still takes the old one (the viewer's extension
# may not have the new list yet); a purchase too small for the thing asked for goes in the Pouch as what it can buy.
PRICE_GRACE_S = 120.0
_PRICES: dict[str, list] = {}  # part -> [Bits price now, the price before, monotonic time it changed]


def _part(item: str) -> str:
    """The settings part of something to throw: "acorn", "sp_owl", "custom" for the streamer's own."""
    if item.startswith("sp:"):
        return f"sp_{item[3:]}"
    return "custom" if item.startswith("my:") else item


def _seen_price(part: str, price: int, now: float) -> None:
    known = _PRICES.get(part)
    if known is None:
        _PRICES[part] = [price, price, -1e9]
    elif known[0] != price:
        _PRICES[part] = [price, known[0], now]


def bits_needed(settings: dict[str, Any], item: str, now: float) -> int:
    """The fewest Bits a purchase of `item` may be for now (its Bits price, or the old one for two minutes after a
    change). Something not sold for Bits needs its usual Bits price."""
    part = _part(item)
    price = bits_of(settings, part) or int(BITS_DEFAULT.get(part, 25))
    _seen_price(part, price, now)
    current, before, changed = _PRICES[part]
    return min(current, before) if now - changed < PRICE_GRACE_S else current


def _credit(settings: dict[str, Any], bits: int) -> str:
    """The best throwable `bits` pays for at today's prices (an Acorn when nothing is that cheap)."""
    rows = [(bits_of(settings, i) or int(BITS_DEFAULT.get(i, 25)), i) for i, _n, _c, _s in ITEMS]
    fits = [row for row in rows if row[0] <= bits]
    return max(fits)[1] if fits else "acorn"


def pay_way(settings: dict[str, Any], item: str) -> str:
    way = str(settings.get(f"pay_{item}", PAY_DEFAULT.get(item, "both")))
    return way if way in dict(PAY_WAYS) else "both"


def _leaves_ok(settings: dict[str, Any], item: str) -> bool:
    return bool(settings.get("pay_points", True)) and pay_way(settings, item) in ("both", "leaves")


def cost_key(item: str) -> str:
    """The setting that holds `item`'s price in Leaves ("acorn", "custom" for the streamer's own, "sp_owl")."""
    return "custom_cost" if item == "custom" else f"cost_{item}"


def _usual_cost(item: str) -> int:
    if item == "custom":
        return 100
    if item.startswith("sp_"):
        return SP_COST
    return next((c for i, _n, c, _s in ITEMS if i == item), 100)


def leaves_cost(settings: dict[str, Any], item: str) -> int:
    """Leaves a throw of `item` costs: 0 when the streamer made it Free, -1 when it isn't for Leaves."""
    if pay_way(settings, item) == "free":
        return 0
    if not _leaves_ok(settings, item):
        return -1
    return int(_n(settings, cost_key(item), _usual_cost(item), 0, 10_000_000))


# (user 2026-12-23 "allow the streamer to modify the points, and the bits they want") Set Them All: one price for a group
ALL_GROUPS = (("everything", "Everything"), ("throwables", "Throwables"), ("custom", "Your Own Pictures"),
              ("special", "Specials"), ("scare", "Scares"), ("meme", "Memes"), ("show", "Screen Shows"),
              ("sound", "Sound Pranks"), ("trouble", "Screen Trouble"), ("mess", "Sticky Messes"))


def parts_of(group: str) -> list[str]:
    """The setting parts ("acorn", "custom", "sp_owl") in a Set Them All group."""
    throwables = [i for i, _n, _c, _s in ITEMS]
    if group == "throwables":
        return throwables
    if group == "custom":
        return ["custom"]
    specials = [f"sp_{sid}" for sid in acorn_specials.IDS]
    if group in ("special", "scare", "meme", "show", "sound", "trouble", "mess"):
        return [p for p in specials if acorn_specials.GROUP[p[3:]] == group]
    return [*throwables, "custom", *specials]


def set_all(group: str, way: str, leaves: int, bits: int) -> dict[str, Any]:
    """The settings that give every part of `group` the same Paid With, Leaves price and Bits price (a price only
    where that way of paying uses it)."""
    way = way if way in dict(PAY_WAYS) else "leaves"
    out: dict[str, Any] = {}
    for part in parts_of(group):
        out[f"pay_{part}"] = way
        if way in ("both", "leaves"):
            out[cost_key(part)] = max(0, min(10_000_000, int(leaves)))
        if way in ("both", "bits") and bits in BITS_TIERS and bits:
            out[f"bits_{part}"] = str(bits)
    return out


def bits_of(settings: dict[str, Any], item: str) -> int:
    """Bits a throw of `item` costs in the Twitch extension (0: not for Bits)."""
    if pay_way(settings, item) in ("leaves", "free"):
        return 0
    try:
        bits = int(settings.get(f"bits_{item}", BITS_DEFAULT.get(item, 25)))
    except (TypeError, ValueError):
        return 0
    return bits if bits in BITS_TIERS else 0


def _made(item: str, x: float, y: float, name: str, born: float, tag: bool = True) -> Throw:
    rnd = random.Random()
    return Throw(item, min(1.0, max(0.0, x)), min(1.0, max(0.0, y)), born, name, rnd.uniform(-1, 1),
                 rnd.randrange(1 << 30), rnd.uniform(-1, 1), tag=tag)


def throw(item: str, x: float, y: float, name: str = "", now: float | None = None, tag: bool = True) -> Throw:
    t = _made(item, x, y, name, time.monotonic() if now is None else now, tag)
    with _LOCK:
        THROWS.append(t)
    return t


def label_of(item: str) -> str:
    if item in NAMES:
        return NAMES[item]
    if item.startswith("sp:"):
        return acorn_specials.NAMES.get(item[3:], "Special")
    if item == "golden":
        return "Golden Acorn"
    return item[3:].replace("_", " ").replace("-", " ").title()[:30] if item.startswith("my:") else item


def _known(item: str) -> bool:
    return item in NAMES or item in SP or (item.startswith("my:") and 3 < len(item) <= 33)


def bundle_price(settings: dict[str, Any], cost: int, n: int) -> int:
    """Leaves for n of something that costs `cost` (10 or 25: the bundle's discount off)."""
    off = {10: _n(settings, "bundle_10", 10, 0, 90), 25: _n(settings, "bundle_25", 20, 0, 90)}.get(n, 0)
    return round(cost * n * (100 - off) / 100)


def _say(text: str) -> None:
    from sprigcast import community

    community.say(text)


def _storm_add(settings: dict[str, Any], now: float, leaves: int = 0, bits: int = 0) -> None:
    """Leaves or Bits spent move the Acorn Storm on (each has its own goal; either one reached starts it)."""
    if storm_on(now):
        return
    goal = int(_n(settings, "storm_goal", 0, 0, 10_000_000))
    bits_goal = int(_n(settings, "storm_bits_goal", 0, 0, 1_000_000))
    moved = False
    if goal and leaves > 0:
        STORM["spent"] += leaves
        moved = True
    if bits_goal and bits > 0:
        STORM["bits"] += bits
        moved = True
    if not moved:
        return
    STORM["bar_until"] = now + 6
    if (goal and STORM["spent"] >= goal) or (bits_goal and STORM["bits"] >= bits_goal):
        STORM.update(spent=0, bits=0, until=now + _n(settings, "storm_s", 60, 10, 600))
        if settings.get("say_storm", True):
            _say("ACORN STORM! Every throw is free for a little while. Open the SprigCast extension to throw!")


def _golden_add(settings: dict[str, Any], key: str, name: str, bits: int, now: float) -> None:
    """Bits toward the Golden Acorn: whoever's Bits reach the goal throws it (it flies on its own, somewhere)."""
    goal = int(_n(settings, "golden_goal", 0, 0, 1_000_000))
    if not goal or bits <= 0:
        return
    GOLD["bits"] += bits
    if GOLD["bits"] < goal:
        return
    GOLD["bits"] = 0
    rnd = random.Random()
    throw("golden", rnd.uniform(0.25, 0.75), rnd.uniform(0.25, 0.6), name, now + 0.8)
    times = acorn_extras.golden(key, name)
    banner(f"{name} threw the GOLDEN ACORN!", now + 0.8)
    if settings.get("say_golden", True):
        more = f" That's their {_nth(times)}!" if times > 1 else ""
        _say(f"✨ {name}'s Bits reached the goal: the Golden Acorn is theirs!{more}")


def _nth(n: int) -> str:
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def banner(words: str, now: float, seconds: float = 4.0) -> None:
    BANNER.update(words=words[:60], until=now + seconds, at=now)


def blocked_words(settings: dict[str, Any]) -> list[str]:
    return [w.strip().lower() for w in str(settings.get("blocked") or "").replace("\n", ",").split(",") if w.strip()]


def clean_note(text: str, settings: dict[str, Any]) -> str:
    """What Chimeling Says shows: one line, no links, never a blocked word (it's shown as ***)."""
    import re

    text = re.sub(r"https?://\S+|www\.\S+", "(link)", " ".join(str(text or "").split()))[:acorn_specials.NOTE_MOST]
    for word in blocked_words(settings):
        text = re.sub(re.escape(word), "***", text, flags=re.IGNORECASE)
    return text


def special(kind: str, x: float, y: float, name: str = "", note: str = "", now: float | None = None):
    """Starts a special (after the ones playing, when SPECIALS_AT_ONCE are on)."""
    now = time.monotonic() if now is None else now
    beside = (*acorn_pranks.STICKERS, *acorn_trouble.STICKY)  # stuck on: they play beside the rest, with no wait
    sticker = kind in beside
    with _LOCK:
        playing = [sp for sp in PLAYING if acorn_specials.alive(sp, now) and sp.kind not in beside]
        if not sticker and len(playing) >= SPECIALS_AT_ONCE:
            now = min(sp.born + sp.seconds for sp in playing)
    mess = kind in acorn_trouble.STICKY
    size = 1.0 if mess else acorn_pranks.MEME_SIZES.get(str(_SETTINGS.get("meme_size") or "medium"), 1.0)
    sp = acorn_specials.make(kind, x, y, now, name, note, size)
    if mess:  # until the streamer wipes it off, or Messes Stay At Most
        sp.lasts = _n({**AcornTossSource.defaults, **_SETTINGS}, "mess_stay", 120, 0, 3600) or MESS_LONGEST_S
    if kind in acorn_trouble.ENGINE:
        _TROUBLE_WAITING.append((kind, sp.seconds, sp.born))
        _soon()
    if kind == "barrage":
        flying = barrage_throws({**AcornTossSource.defaults, **_SETTINGS}, sp.seed, name, now)
        with _LOCK:
            THROWS.extend(flying)
    if _SETTINGS.get("sound", True):  # its sounds made here, before it plays: never on the sound's own thread
        for _at, sound in acorn_specials.CUES.get(kind, ()):
            acorn_specials.sfx(sound)
    if kind in acorn_pranks.STICKERS and not _SETTINGS.get("follow_face", True):
        sp.track["off"] = True  # stays where the viewer tapped
    with _LOCK:
        PLAYING.append(sp)
        del PLAYING[:-12]
    return sp


def wipe(now: float | None = None) -> int:
    """The streamer wipes the screen: every splat goes, and every sticky mess slides off. How many things went."""
    now = time.monotonic() if now is None else now
    with _LOCK:
        gone = len(THROWS)
        THROWS.clear()
        for sp in PLAYING:
            if sp.kind in acorn_trouble.STICKY and sp.born + sp.seconds - now > acorn_trouble.WIPE_S:
                sp.lasts = max(0.01, now - sp.born) + acorn_trouble.WIPE_S
                gone += 1
    return gone


# (user 2026-12-27 "take the ones that you think would benefit us most", after a look at how another throw overlay was
# switched off when viewers flooded it) the streamer's stop: while throws are paused nothing new lands and nothing is
# taken from a viewer (Bits go in their Pouch). Never saved: a new start of SprigCast always takes throws again.
PAUSE = {"on": False}


def pause(on: bool | None = None, now: float | None = None) -> bool:
    """Pauses throws (and cleans the screen) or takes them again; None switches. True while paused."""
    PAUSE["on"] = (not PAUSE["on"]) if on is None else bool(on)
    if PAUSE["on"]:
        wipe(now)  # the rest of a Barrage goes too; a special already paid for still plays out its few seconds
    return PAUSE["on"]


# Screen trouble the engine does: Earthquake, Upside Down and Blurry Vision put the engine's own Shake, Hang and Blur on
# everything the bloom on stream shows, for their seconds, in the engine's copy only (never saved, no step to undo).
_TROUBLE_WAITING: list[tuple[str, float, float]] = []  # (kind, seconds, when it starts)
_TROUBLE_ON: list[tuple[float, list[tuple[str, str]]]] = []  # (when it ends, [(source id, filter id)])
_RUNS = itertools.count(int(time.time()) % 1_000_000_000)


def _soon() -> None:
    """Starts waiting trouble at once when this is the UI thread of the running app (else the 1 s look does)."""
    try:
        from PySide6.QtCore import QThread, QTimer
        from PySide6.QtWidgets import QApplication

        app = QApplication.instance()
        if app is not None and QThread.currentThread() is app.thread():
            from sprigcast import community

            QTimer.singleShot(0, lambda: _look(community.window_api()))
    except Exception:  # noqa: BLE001 (no app: a test, the packer)
        log.debug("acorn toss: trouble waits for the next look", exc_info=True)


def _on_stream(col) -> list:
    """What the blooms on stream show, top level (a sprig as placed there), but never Acorn Toss itself."""
    ours = {s.id for s in col.sources if s.kind == KIND}
    configs = {s.id: s for s in col.sources}
    scenes = {s.id: s for s in col.scenes}
    found, seen = [], set()
    for bloom_id in col.active_scenes.values():
        bloom = scenes.get(bloom_id)
        for item in bloom.items if bloom is not None else ():
            config = configs.get(item.source)
            if config is None or not item.visible or config.id in ours or config.id in seen:
                continue
            part = col.part_of(config)
            if part is not None and any(i.source in ours for i in col.shape_for(part, bloom.canvas).items):
                continue  # Acorn Toss's own sprig: what is thrown stays the right way up
            seen.add(config.id)
            found.append(config)
    return found


def trouble(api, now: float) -> None:
    """Once a second (and at once when one is thrown) on the UI thread: starts waiting trouble, ends what is over."""
    from sprigcast import quick_looks
    from sprigcast.core.scene import Filter, new_filter_id
    from sprigcast.plugin_hooks import find_filter, target_by_id

    changed = False
    for ends, put in [row for row in _TROUBLE_ON if row[0] <= now]:
        _TROUBLE_ON.remove((ends, put))
        for source_id, filter_id in put:
            target = target_by_id(api.col, source_id)  # (the collection may be another copy now)
            left = [f for f in target.filters if f.id != filter_id] if target is not None else None
            if left is not None and len(left) != len(target.filters):
                target.filters[:] = left
                changed = True
    for row in [row for row in _TROUBLE_WAITING if row[2] <= now]:
        _TROUBLE_WAITING.remove(row)
        kind, seconds, born = row
        seconds -= now - born
        if seconds < 0.5:
            continue  # nothing was there to do it in time
        fkind, run, until = acorn_trouble.ENGINE[kind], next(_RUNS), time.time() + seconds
        settings = {"look_shake": {"size": acorn_trouble.QUAKE_SIZE, "seconds": seconds, "run": run, "until": until + 0.1},
                    "look_blur": {"size": acorn_trouble.BLUR_SIZE, "seconds": seconds, "run": run, "until": until},
                    "hang": {"how": "upside_down", "until": until}}[fkind]
        put = []
        for target in _on_stream(api.col):
            if find_filter(target, fkind) is not None:
                continue  # the streamer's own (or one already going): left as it is
            flt = Filter(id=new_filter_id(), kind=fkind, name=f"Acorn Toss: {acorn_specials.NAMES[kind]}",
                         settings=settings)
            flt.enabled = True
            target.filters.append(flt)
            put.append((target.id, flt.id))
        if put:
            _TROUBLE_ON.append((now + seconds, put))
            changed = True
    if changed:
        quick_looks._commit(api)


def _tts(name: str, text: str) -> None:
    """Chimeling Says is read out by Text to Speech when it's added (and on air)."""
    import sys

    from sprigcast.core.source import source_class

    try:
        module = sys.modules.get(source_class("text_to_speech").__module__)
    except Exception:  # noqa: BLE001 (Text to Speech isn't added)
        return
    for source in list(getattr(module, "_SOURCES", ()) or ()):
        try:
            words = module.clean(text, source.settings, module.blocked_words(source.settings))
            source.offer(f"{name} says {words}", name=name)
        except Exception:
            log.debug("acorn toss: Text to Speech couldn't take Chimeling's line", exc_info=True)


def _launch(settings: dict[str, Any], key: str, name: str, item: str, x: float, y: float, now: float,
            note: str = "") -> None:
    """It flies (or the special plays), and it counts toward the viewer's medals."""
    if item.startswith("sp:"):
        words = clean_note(note, settings) if item == "sp:chime" else ""
        special(item[3:], x, y, name, words, now)
        if words:
            _tts(name, words)
    else:
        throw(item, x, y, name, now)
    if not settings.get("medals", True):
        return
    medal = acorn_extras.count_throw(key, item, name)
    if medal:
        what = f"{acorn_extras.MEDAL_NAMES[medal]} {label_of(item)} medal"
        if medal == "platinum" and settings.get("show_medals", True):
            banner(f"{name} earned the Platinum {label_of(item)} medal!", now + 0.7)
        if settings.get("say_medals", True):
            _say(f"🏅 {name} earned the {what}!")


SEEN_S = 5.0  # a leaf whose picture was asked for this lately is on stream


def showing() -> bool:
    """True while Acorn Toss is really on stream: the engine asked a leaf for its picture lately. A leaf asleep in a
    bloom that is off stream can't show a throw, so nothing is taken for one (Bits go in the Pouch). With no leaf
    made yet (the UI thread alone, tests) the settings say."""
    leaves = list(_LEAVES.values())
    if not leaves:
        return bool(_SETTINGS)
    now = time.monotonic()
    return any(0 <= now - leaf._asked_at < SEEN_S for leaf in leaves)


def from_viewer(key: str, name: str, item: str, x: float, y: float, now: float | None = None, bits: int = 0,
                n: int = 1, pouch: bool = False, note: str = "") -> str:
    """A throw from the Twitch extension (extension_acts, the UI thread): what to tell the viewer.

    `bits`: paid with that many Bits (Twitch's receipt checked by the helper): it plays with no wait and no points,
    and a Bits purchase is never lost: when it can't play now (Acorn Toss isn't on, the streamer took it off) it
    goes in the viewer's Pouch. `n` 10 or 25: a bundle for Leaves, into the Pouch. `pouch`: thrown from the Pouch.
    `note`: Chimeling Says' message."""
    from sprigcast import viewer_requests

    settings = {**AcornTossSource.defaults, **_SETTINGS}
    paused = PAUSE["on"]
    on_screen = showing() and not paused
    now = time.monotonic() if now is None else now
    choice = next((row for row in menu(settings, now) if row[0] == item), None)
    label = choice[1] if choice else label_of(item)
    if bits > 0:
        acorn_extras.earned(item, bits=bits)
        _storm_add(settings, now, bits=bits)
        _golden_add(settings, key, name, bits, now)
        if _known(item) and bits < bits_needed(settings, item, now):  # too small for what was asked: kept, as credit
            got = _credit(settings, bits)
            acorn_extras.pouch_add(key, got, 1, name)
            log.info("acorn toss: a Bits purchase below the item's price went in the viewer's Pouch")
            return (f"{label} is {bits_needed(settings, item, now)} Bits now, so your {bits} Bits put "
                    f"{_a(NAMES[got])} in your Pouch instead.")
        if not on_screen or choice is None:
            if not _known(item):
                item, label = "acorn", "Acorn"
            acorn_extras.pouch_add(key, item, 1, name)
            log.info("acorn toss: a Bits purchase went in the viewer's Pouch (it couldn't play now)")
            if paused:
                return (f"The streamer paused throws for now, so your {label} is saved in your Pouch. "
                        "Throw it when throws are back: no more Bits needed.")
            if not on_screen:
                return (f"Acorn Toss isn't on stream right now, so your {label} is saved in your Pouch. "
                        "Throw it when Acorn Toss is back: no more Bits needed.")
            return f"Thanks for the {bits} Bits! Your {label} is in your Pouch: throw it any time."
        _launch(settings, key, name, item, x, y, now, note)
        log.info("acorn toss: a viewer threw with Bits from the Twitch extension")
        if settings.get("say_chat", False) or settings.get("say_bits", True):
            _say(f"{name} threw {_a(label)} for {bits} Bits!")
        return f"Your {label} is on its way! Thanks for the {bits} Bits."
    if paused:
        return "The streamer paused throws for now, so nothing was taken. Try again in a little while."
    if not on_screen:
        return "Acorn Toss isn't on stream right now, so nothing was taken. Try again when it's back."
    if choice is None:
        return "That isn't something you can throw right now."
    if pouch:
        if not acorn_extras.pouch_take(key, item):
            return f"There's no {label} in your Pouch."
        _launch(settings, key, name, item, x, y, now, note)
        left = acorn_extras.pouch(key).get(item, 0)
        return f"Your {label} is on its way! {left} more in your Pouch." if left else f"Your {label} is on its way!"
    if choice[2] < 0 and not storm_on(now):  # the Storm makes every throw free, the Bits-only ones too
        return f"{label}s are for Bits only here." if not item.startswith("sp:") else f"{label} is for Bits only here."
    if n in (10, 25):
        if not settings.get("bundles", True) or choice[2] <= 0:
            return "Bundles aren't on here."
        price = bundle_price(settings, choice[2], n)
        why = viewer_requests.charge(key, price)
        if why:
            return why
        acorn_extras.pouch_add(key, item, n, name)
        acorn_extras.earned(item, leaves=price)
        _storm_add(settings, now, leaves=price)
        return f"{n} {label}s are in your Pouch, for {price:,}. Throw them any time."
    gap = _n(settings, "cooldown", 3, 0, 3600)
    free_every = _n(settings, "free_every", 0, 0, 86400)
    free = storm_on(now) or (choice[2] > 0 and not item.startswith("sp:") and free_every > 0
                             and now - _FREE.get(key, -1e9) >= free_every)
    # (user 2026-12-26: it is "a purchased item", and on the phone "Some land but then nothing after") the wait is
    # for throws that cost nothing; one that is paid for always goes
    if (free or choice[2] == 0) and now - _LAST.get(key, -1e9) < gap:
        return f"Your arm needs a rest: throw again in {max(1, int(gap - (now - _LAST[key]) + 0.999))} s."
    if not free:
        why = viewer_requests.charge(key, choice[2])
        if why:
            return why
        acorn_extras.earned(item, leaves=choice[2])
        _storm_add(settings, now, leaves=choice[2])
    elif not storm_on(now):
        _FREE[key] = now
    _LAST[key] = now
    for k in [k for k, at in _LAST.items() if now - at > max(gap, 60)]:
        del _LAST[k]
    for k in [k for k, at in _FREE.items() if now - at > max(free_every, 60)]:  # their free throw is back: forgotten
        del _FREE[k]
    _launch(settings, key, name, item, x, y, now, note)
    log.info("acorn toss: a viewer threw from the Twitch extension")
    if settings.get("say_chat", False):
        _say(f"{name} threw {_a(label)}!")
    return f"Your free {label} is on its way!" if free or choice[2] == 0 else f"Your {label} is on its way!"


def from_stamp(key: str, name: str, bits: int = 0, now: float | None = None) -> str:
    """A viewer's stamp for today (or, with Bits, for the stream day they missed). A full card puts a special in
    their Pouch."""
    settings = {**AcornTossSource.defaults, **_SETTINGS}
    now = time.monotonic() if now is None else now
    goal = int(_n(settings, "stamp_goal", 5, 2, 30))
    if 0 < bits < bits_needed(settings, "stamp", now):  # too small for a missed stamp: kept, as credit
        acorn_extras.earned("stamp", bits=bits)
        got = _credit(settings, bits)
        acorn_extras.pouch_add(key, got, 1, name)
        return (f"A missed stamp is {bits_needed(settings, 'stamp', now)} Bits now, so your {bits} Bits put "
                f"{_a(NAMES[got])} in your Pouch instead.")
    if bits > 0:
        acorn_extras.earned("stamp", bits=bits)
        _storm_add(settings, now, bits=bits)
        _golden_add(settings, key, name, bits, now)
    elif not _SETTINGS or not settings.get("stamps", True):
        return "The Stamp Card isn't on right now."
    what, row = acorn_extras.stamp(key, goal, name, bought=bits > 0)
    if what == "nothing missed" and bits > 0:  # bought with nothing to fill: today's, or three Acorns, never lost
        what, row = acorn_extras.stamp(key, goal, name)
        if what == "already":
            acorn_extras.pouch_add(key, "acorn", 3, name)
            return f"Thanks for the {bits} Bits! You had every stamp already, so 3 Acorns are in your Pouch."
    if what == "already":
        return "You have today's stamp. Come back next stream!"
    if what == "full":
        prize = str(settings.get("stamp_prize") or "random")
        if prize not in SP:
            on = [p for p in SP if settings.get(f"on_{p.replace(':', '_')}", True)] or list(SP)
            prize = random.choice(on)
        acorn_extras.pouch_add(key, prize, 1, name)
        if settings.get("say_stamps", True):
            _say(f"🎟️ {name} filled their Stamp Card and won a free {label_of(prize)}!")
        return f"Your Stamp Card is full! A free {label_of(prize)} is in your Pouch."
    return f"Stamped! {row} of {goal} in a row." + (f" Thanks for the {bits} Bits." if bits else "")


def extension_view(settings: dict[str, Any], now: float) -> dict[str, Any]:
    """For everyone's extension: the bundles' prices off, the Stamp Card, the Golden Acorn's goal."""
    s = {**AcornTossSource.defaults, **settings}
    out: dict[str, Any] = {}
    if s.get("bundles", True):
        out["bundles"] = [int(_n(s, "bundle_10", 10, 0, 90)), int(_n(s, "bundle_25", 20, 0, 90))]
    if s.get("stamps", True):
        out["stamps"] = {"goal": int(_n(s, "stamp_goal", 5, 2, 30)), "bits": bits_of(s, "stamp")}
    goal = int(_n(s, "golden_goal", 0, 0, 1_000_000))
    if goal:
        out["golden"] = {"goal": goal, "got": min(goal, GOLD["bits"])}
    out["medals"] = bool(s.get("medals", True))
    out["wait"] = int(_n(s, "cooldown", 3, 0, 3600))  # after a throw that cost nothing (a paid one never waits)
    out["on"] = showing() and not PAUSE["on"]  # False: the panel says a throw would wait (nothing is taken, Bits go in the Pouch)
    if PAUSE["on"]:
        out["paused"] = True  # the streamer's own stop, so the panel can say why
    return out


def _a(name: str) -> str:
    return f"an {name}" if name[:1].lower() in "aeiou" else f"a {name}"


# Our own art: each throwable and its splat, painted once at the size asked ---------------------------------------


def _painter(px: int):
    from PySide6.QtGui import QImage, QPainter

    image = QImage(px, px, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(0)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    return image, p


def paint_item(item: str, px: int = 128):
    """One throwable as a picture (also the extension's own picture of it: tools/pack.py)."""
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QBrush, QColor, QPainterPath, QPen, QRadialGradient

    image, p = _painter(px)
    try:
        p.scale(px / 100, px / 100)
        outline = QPen(QColor("#2b1d12"), 3.2)
        outline.setJoinStyle(Qt.PenJoinStyle.RoundJoin)

        def shaded(rect: QRectF, light: str, dark: str) -> QBrush:
            g = QRadialGradient(rect.center() + QPointF(-rect.width() * 0.2, -rect.height() * 0.25), rect.width() * 0.7)
            g.setColorAt(0, QColor(light))
            g.setColorAt(1, QColor(dark))
            return QBrush(g)

        if item == "acorn":
            body = QRectF(24, 34, 52, 58)
            path = QPainterPath()
            path.moveTo(24, 46)
            path.cubicTo(22, 74, 40, 92, 50, 96)
            path.cubicTo(60, 92, 78, 74, 76, 46)
            path.closeSubpath()
            p.setPen(outline)
            p.setBrush(shaded(body, "#e0a066", "#9a5f2c"))
            p.drawPath(path)
            cap = QRectF(18, 24, 64, 30)
            p.setBrush(shaded(cap, "#a37a4c", "#5c3d1f"))
            p.drawChord(cap, 0, 180 * 16)
            p.drawRect(QRectF(18, 38, 64, 9))
            p.setPen(QPen(QColor("#3c2814"), 1.6))
            for i in range(6):
                p.drawLine(QPointF(24 + i * 10, 30), QPointF(20 + i * 10, 46))
            p.setPen(outline)
            p.setBrush(QColor("#5c3d1f"))
            p.drawRoundedRect(QRectF(46, 10, 8, 16), 3, 3)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 255, 255, 90))
            p.drawEllipse(QRectF(34, 54, 9, 18))
        elif item == "berry":
            p.setPen(outline)
            for cx, cy in ((38, 58), (62, 58), (50, 40), (50, 74), (34, 76), (66, 76)):
                rect = QRectF(cx - 17, cy - 17, 34, 34)
                p.setBrush(shaded(rect, "#ff7a8a", "#a01c34"))
                p.drawEllipse(rect)
            p.setBrush(QColor("#4f9a3c"))
            leaf = QPainterPath()
            leaf.moveTo(50, 26)
            leaf.cubicTo(36, 8, 22, 18, 30, 26)
            leaf.cubicTo(38, 32, 46, 30, 50, 26)
            leaf.cubicTo(54, 30, 62, 32, 70, 26)
            leaf.cubicTo(78, 18, 64, 8, 50, 26)
            p.drawPath(leaf)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 255, 255, 110))
            p.drawEllipse(QRectF(28, 50, 7, 7))
            p.drawEllipse(QRectF(54, 50, 7, 7))
        elif item == "pinecone":
            p.setPen(outline)
            p.setBrush(shaded(QRectF(26, 12, 48, 82), "#b9895a", "#5e3c1e"))
            p.drawEllipse(QRectF(26, 12, 48, 82))
            p.setPen(QPen(QColor("#3a2412"), 2.2))
            p.setBrush(QColor("#8c6238"))
            for row in range(6):
                y = 22 + row * 12
                count = 3 if row in (0, 5) else 4
                for i in range(count):
                    x = 50 + (i - (count - 1) / 2) * 11
                    p.drawChord(QRectF(x - 6, y - 4, 12, 12), 180 * 16, 180 * 16)
            p.setPen(outline)
            p.setBrush(QColor("#4f9a3c"))
            p.drawRoundedRect(QRectF(46, 4, 8, 12), 3, 3)
        elif item == "leaves":
            for colour, angle, dx in (("#e0a12b", -35, -12), ("#c4452c", 25, 12), ("#f0c23a", 0, 0)):
                p.save()
                p.translate(50 + dx, 54)
                p.rotate(angle)
                leaf = QPainterPath()
                leaf.moveTo(0, -38)
                leaf.cubicTo(26, -20, 22, 20, 0, 36)
                leaf.cubicTo(-22, 20, -26, -20, 0, -38)
                p.setPen(outline)
                p.setBrush(QColor(colour))
                p.drawPath(leaf)
                p.setPen(QPen(QColor("#6b3a14"), 2))
                p.drawLine(QPointF(0, -32), QPointF(0, 40))
                p.restore()
        else:  # mud: a lumpy ball
            path = QPainterPath()
            rnd = random.Random(3)
            points = [(50 + math.cos(a) * r, 52 + math.sin(a) * r) for a, r in
                      ((i * math.tau / 12, 34 + rnd.uniform(-5, 5)) for i in range(12))]
            path.moveTo(*points[0])
            for i in range(12):
                a, b = points[i], points[(i + 1) % 12]
                path.quadTo(a[0], a[1], (a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
            path.closeSubpath()
            p.setPen(outline)
            p.setBrush(shaded(QRectF(16, 18, 68, 68), "#9b7448", "#4a3018"))
            p.drawPath(path)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#3a2412"))
            for cx, cy, r in ((40, 44, 5), (60, 62, 6), (56, 38, 3), (36, 66, 4)):
                p.drawEllipse(QRectF(cx - r, cy - r, 2 * r, 2 * r))
    finally:
        p.end()
    return image


def paint_splat(item: str, colour: str, px: int = 256, seed: int = 0):
    """Where it hit: a splash in its colour with drops around it, and a bit of it left in the middle."""
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QPainterPath

    image, p = _painter(px)
    try:
        rnd = random.Random(seed)
        p.scale(px / 200, px / 200)
        base = QColor(colour)
        p.setPen(Qt.PenStyle.NoPen)
        if item == "leaves":  # leaves scatter instead of splashing
            for i in range(9):
                p.save()
                p.translate(100 + rnd.uniform(-70, 70), 100 + rnd.uniform(-60, 60))
                p.rotate(rnd.uniform(0, 360))
                p.setBrush(QColor(rnd.choice(("#e0a12b", "#c4452c", "#f0c23a", "#d9822b"))))
                leaf = QPainterPath()
                leaf.moveTo(0, -18)
                leaf.cubicTo(12, -9, 10, 9, 0, 17)
                leaf.cubicTo(-10, 9, -12, -9, 0, -18)
                p.drawPath(leaf)
                p.restore()
            return image
        path = QPainterPath()
        spikes = 14
        points = []
        for i in range(spikes * 2):
            a = i * math.pi / spikes + rnd.uniform(-0.08, 0.08)
            r = (52 if i % 2 else 70) + rnd.uniform(-10, 14)
            points.append((100 + math.cos(a) * r, 100 + math.sin(a) * r))
        path.moveTo(*points[0])
        for i in range(len(points)):
            a, b = points[i], points[(i + 1) % len(points)]
            path.quadTo(a[0], a[1], (a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
        path.closeSubpath()
        dark = QColor(base)
        dark.setAlpha(230)
        p.setBrush(dark)
        p.drawPath(path)
        light = base.lighter(135)
        light.setAlpha(200)
        p.setBrush(light)
        p.drawEllipse(QRectF(70, 66, 50, 40))
        p.setBrush(dark)
        for _ in range(10):
            a, r, s = rnd.uniform(0, math.tau), rnd.uniform(78, 96), rnd.uniform(4, 11)
            p.drawEllipse(QRectF(100 + math.cos(a) * r - s, 100 + math.sin(a) * r - s, 2 * s, 2 * s))
        for _ in range(3):  # drips, running down past the splash's edge
            x = rnd.uniform(72, 128)
            p.drawRoundedRect(QRectF(x - 5, 120, 10, rnd.uniform(62, 80)), 5, 5)
        if item in NAMES:
            piece = paint_item(item, 70)
            p.setOpacity(0.9)
            p.drawImage(QRectF(68, 64, 64, 64), piece)
    finally:
        p.end()
    return image


def _custom_picture(path: Path, px: int):
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage

    image = QImage(str(path))
    if image.isNull():
        return None
    return image.scaled(px, px, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)


# (user 2026-12-23 "why is there nothing for tomato") small pictures of the streamer's own throwables, so the extension
# shows the real thing: sent to the helper once each changes, never the full pictures
THUMB_PX = 96
THUMB_MOST = 12 * 1024  # characters in one picture's data URL
_THUMBS: dict[tuple[str, int], str] = {}


def thumbnails(settings: dict[str, Any]) -> dict[str, str]:
    """{"my:<name>": "data:image/...;base64,..."} for the streamer's own throwables (on the UI thread)."""
    out = {}
    for path in custom_pictures({**AcornTossSource.defaults, **settings}):
        try:
            key = (str(path), path.stat().st_mtime_ns)
        except OSError:
            continue
        if key not in _THUMBS:
            _THUMBS[key] = _thumb(path)
            if len(_THUMBS) > 4 * CUSTOM_MOST:
                _THUMBS.pop(next(iter(_THUMBS)))
        if _THUMBS[key]:
            out[f"my:{path.stem[:30]}"] = _THUMBS[key]
    return out


def _thumb(path: Path) -> str:
    import base64

    from PySide6.QtCore import QBuffer, QByteArray, QIODevice

    image = _custom_picture(path, THUMB_PX)
    if image is None:
        return ""
    for kind, quality in (("webp", 80), ("png", -1), ("webp", 50)):
        data = QByteArray()
        buffer = QBuffer(data)
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        if image.save(buffer, kind.upper(), quality) and data.size():
            url = f"data:image/{kind};base64," + base64.b64encode(bytes(data)).decode("ascii")
            if len(url) <= THUMB_MOST:
                return url
    return ""


SPLATS_EACH = 3  # <item>-splat-<n>.webp


def _art_folder() -> Path:
    return art_packs.folder("acorn_toss")


def drawn_art(kind: str, item: str, px: int, seed: int = 0):
    """(user 2026-12-23 "draw the throwables properly with proper splatter") the throwable or one of its splats as
    modelled to look like the real thing (tools/critter_art/models/throwables.py), at px; None when it isn't there."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage

    name = f"{item}.webp" if kind == "item" else f"{item}-splat-{seed % SPLATS_EACH}.webp"
    image = QImage(str(_art_folder() / name))
    if image.isNull():
        return None
    return image.scaled(px, px, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)


class _Pictures:
    def __init__(self):
        self._made: dict[tuple, Any] = {}

    def get(self, kind: str, item: str, px: int, folder: list[Path], seed: int = 0):
        key = (kind, item, px, seed % 4)
        if key in self._made:
            return self._made[key]
        image = None
        if item == "golden":
            image = acorn_specials.golden_art(kind, px)
        elif item in NAMES:
            colour = next(c for i, _n, _c, c in ITEMS if i == item)
            image = drawn_art(kind, item, px, seed) or (paint_item(item, px) if kind == "item" else
                                                         paint_splat(item, colour, px, seed % 4))
        elif item.startswith("my:"):
            path = next((p for p in folder if p.stem[:30] == item[3:]), None)
            if path is not None:
                image = _custom_picture(path, px)
                if image is not None and kind == "splat":
                    image = _squashed(image)
        self._made[key] = image
        if len(self._made) > 80:
            self._made.pop(next(iter(self._made)))
        return image

    def forget(self) -> None:
        self._made.clear()


def _squashed(image):
    """Your own picture where it hit: a little flatter and wider, as if it smacked into the screen."""
    from PySide6.QtCore import Qt

    return image.scaled(int(image.width() * 1.25), int(image.height() * 0.8), Qt.AspectRatioMode.IgnoreAspectRatio,
                        Qt.TransformationMode.SmoothTransformation)


PICTURES = _Pictures()


def _here(pack: str) -> None:
    """The throwables' pictures were downloaded: what was painted in their place is made again from them."""
    if pack == "acorn_toss":
        PICTURES._made.clear()
        acorn_specials._PAINTED.clear()
        acorn_trouble._PAINTED.clear()


art_packs.on_ready(_here)


def spot(t: Throw, size: tuple[int, int] = (W, H), keep: float = 0.0,
         view: tuple[float, float, float, float] | None = None) -> tuple[float, float]:
    """Where it lands, in the leaf's own pixels: inside what is in view of it (`view`: left, top, right, bottom; all
    of it when None) and at least `keep` px in from every edge of that, so a splat aimed at an edge still lands
    whole. Where the view is too small for that it lands in the middle."""
    x0, y0, x1, y1 = view or (0.0, 0.0, float(size[0]), float(size[1]))
    kx, ky = min(keep, (x1 - x0) / 2), min(keep, (y1 - y0) / 2)
    return (min(max(x0 + t.x * (x1 - x0), x0 + kx), x1 - kx),
            min(max(y0 + t.y * (y1 - y0), y0 + ky), y1 - ky))


def place(t: Throw, now: float, stay: float, size: tuple[int, int] = (W, H), keep: float = 0.0,
          view: tuple[float, float, float, float] | None = None) -> tuple[str, float, float, float, float, float]:
    """(what's drawn: "item" or "splat" or "", centre x, centre y, scale, turn in degrees, opacity) at this moment."""
    w, h = size
    age = now - t.born
    tx, ty = spot(t, size, keep, view)
    if age < FLY_S:  # it flies in from below the bottom edge, in an arc, spinning
        share = age / FLY_S
        sx, sy = tx + t.side * w / 3, h + 120
        peak = min(ty, sy) - h * 0.18
        x = sx + (tx - sx) * share
        y = (1 - share) ** 2 * sy + 2 * (1 - share) * share * peak + share ** 2 * ty
        return "item", x, y, 1.5 - 0.5 * share, (age * 720 * (1 if t.turn >= 0 else -1)) % 360, 1.0
    age -= FLY_S
    if age < POP_S:  # it hits: the splat pops out a little past its size
        share = age / POP_S
        return "splat", tx, ty, 0.5 + 0.6 * math.sin(share * math.pi / 2) + 0.05 * share, t.turn * 40, 1.0
    if age < stay:
        return "splat", tx, ty, 1.0, t.turn * 40, 1.0
    age -= stay
    if age < FADE_S:  # it drips off and fades
        return "splat", tx, ty + 40 * age / FADE_S, 1.0, t.turn * 40, 1.0 - age / FADE_S
    return "", tx, ty, 0.0, 0.0, 0.0


_BAR: dict[str, Any] = {}


def storm_bar(settings: dict[str, Any], now: float):
    """(picture, its words) of the Acorn Storm bar at the top: while it blows, and a few seconds after each paid throw
    moves it on. None: nothing to show. Painted only when its words change."""
    view = storm_view(settings, now)
    if view is None or (not storm_on(now) and now >= STORM["bar_until"]):
        return None
    if storm_on(now):
        words, share = f"ACORN STORM! Everything's free for {max(0, int(STORM['until'] - now + 0.999))} s", 1.0
    else:
        parts = ([f"{view['spent']:,} / {view['goal']:,}"] if view["goal"] else []) + \
                ([f"{view['bits']:,} / {view['bits_goal']:,} Bits"] if view["bits_goal"] else [])
        words = "Acorn Storm " + " · ".join(parts)
        share = max(view["spent"] / max(1, view["goal"]) if view["goal"] else 0.0,
                    view["bits"] / max(1, view["bits_goal"]) if view["bits_goal"] else 0.0)
    key = f"{words}:{share:.2f}"
    if _BAR.get("key") != key:
        _BAR.update(key=key, image=_paint_bar(words, share))
    return _BAR["image"], key


def banner_picture(now: float):
    """(picture, key) of the line across the top (a Platinum medal, the Golden Acorn), or None."""
    if not BANNER["words"] or not (BANNER.get("at", 0.0) <= now < BANNER["until"]):
        return None
    key = f"banner:{BANNER['words']}"
    if _BAR.get("banner_key") != key:
        _BAR.update(banner_key=key, banner=_paint_bar(BANNER["words"], 1.0, "#f0c23a"))
    return _BAR["banner"], key


def _paint_bar(words: str, share: float, colour: str = ""):
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPen

    w, h = 640, 64
    image = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(0)
    p = QPainter(image)
    try:
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor("#2b1d12"), 3))
        p.setBrush(QColor(21, 28, 25, 225))
        p.drawRoundedRect(QRectF(2, 2, w - 4, h - 4), 30, 30)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(colour or ("#e0a066" if share < 1 else "#f0c23a")))
        p.drawRoundedRect(QRectF(8, 8, max(48.0, (w - 16) * share), h - 16), 24, 24)
        font = QFont("Nunito")
        font.setPixelSize(26)
        font.setWeight(QFont.Weight.Black)
        p.setFont(font)
        p.setPen(QColor("#ffffff"))
        p.drawText(QRectF(0, 0, w, h), Qt.AlignmentFlag.AlignCenter, words)
    finally:
        p.end()
    return image


# (user 2026-12-27 "make sure it size properly when resized") the streamer resizes and crops the sprig on Build like any
# other; once a second boxes() reads what is left in view of each leaf on the blooms on stream, so throws land inside
# that (whole: KEEP of a splat's width in from every edge) and a name stays readable however small the sprig is made.
KEEP = 1.0
TAG_FONT_PX = 26
TAG_LEAST_PX = 14  # a name's letters on the canvas never get smaller than this (Petal)
BOXES: dict[str, tuple[float, float, float, float, float]] = {}  # leaf id -> (left, top, right, bottom in its own px, scale)


def boxes(col) -> dict[str, tuple[float, float, float, float, float]]:
    """What is in view of each Acorn Toss leaf on the blooms on stream, and how big its pixels are on the canvas."""
    ours = {s.id: s for s in col.sources if s.kind == KIND}
    found: dict[str, tuple[float, float, float, float, float]] = {}
    if not ours:
        return found
    configs = {s.id: s for s in col.sources}
    scenes = {s.id: s for s in col.scenes}
    for bloom_id in col.active_scenes.values():
        bloom = scenes.get(bloom_id)
        for item in bloom.items if bloom is not None else ():
            config = configs.get(item.source)
            part = col.part_of(config) if config is not None and item.visible else None
            if part is None:
                continue
            shape = col.shape_for(part, bloom.canvas)
            canvas = col.canvas(shape.canvas)
            left, top, right, bottom = item.crop
            view = (left, top, canvas.width - right, canvas.height - bottom)  # of the sprig, in the sprig's pixels
            for leaf in shape.items:
                if leaf.source not in ours or leaf.source in found or leaf.scale <= 0 or leaf.sy <= 0:
                    continue
                lw, lh = (H, W) if ours[leaf.source].settings.get("follows") else (W, H)
                cl, ct, cr, cb = leaf.crop
                x0 = max(cl, cl + (view[0] - leaf.x) / leaf.scale)
                y0 = max(ct, ct + (view[1] - leaf.y) / leaf.sy)
                x1 = min(lw - cr, cl + (view[2] - leaf.x) / leaf.scale)
                y1 = min(lh - cb, ct + (view[3] - leaf.y) / leaf.sy)
                if x1 - x0 < 8 or y1 - y0 < 8:
                    continue
                found[leaf.source] = (x0, y0, x1, y1, min(leaf.scale * item.scale, leaf.sy * item.sy))
    return found
TAG_S = 4.0  # who threw it shows this long beside where it landed (less when splats stay less)
_TAGS: dict[str, Any] = {}  # name -> its tag's picture (let go in rest())


def name_tag(name: str):
    """The small dark pill with the thrower's name, painted once per name."""
    name = " ".join(str(name or "").split())[:25]
    if not name:
        return None
    image = _TAGS.get(name)
    if image is None:
        image = _TAGS[name] = _paint_tag(name)
        if len(_TAGS) > 40:
            _TAGS.pop(next(iter(_TAGS)))
    return image


def _paint_tag(name: str):
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QFont, QFontMetricsF, QImage, QPainter, QPen

    font = QFont("Nunito")
    font.setPixelSize(26)
    font.setWeight(QFont.Weight.Black)
    w, h = int(QFontMetricsF(font).horizontalAdvance(name) + 0.999) + 44, 46
    image = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(0)
    p = QPainter(image)
    try:
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor("#2b1d12"), 3))
        p.setBrush(QColor(21, 28, 25, 225))
        p.drawRoundedRect(QRectF(2, 2, w - 4, h - 4), 21, 21)
        p.setFont(font)
        p.setPen(QColor("#ffffff"))
        p.drawText(QRectF(0, 0, w, h - 2), Qt.AlignmentFlag.AlignCenter, name)
    finally:
        p.end()
    return image


def tag_place(t: Throw, now: float, stay: float, side: float, tag_w: float, tag_h: float,
              size: tuple[int, int] = (W, H), keep: float = 0.0,
              view: tuple[float, float, float, float] | None = None) -> tuple[float, float, float] | None:
    """(left, top, opacity) of the thrower's name under a landed splat `side` px across, kept whole inside the view;
    None before it lands and after its few seconds."""
    w, h = size
    age = now - t.born - FLY_S
    lasts = min(TAG_S, POP_S + stay)
    if not t.tag or not t.name or not 0 <= age < lasts:
        return None
    tx, ty = spot(t, size, keep, view)
    x0, y0, x1, y1 = view or (0.0, 0.0, float(w), float(h))
    left = max(x0 + 8, min(tx - tag_w / 2, x1 - tag_w - 8))
    top = max(y0 + 8, min(ty + side * 0.2, y1 - tag_h - 8))
    return left, top, max(0.0, min(1.0, age / 0.15, (lasts - age) / 0.5))


def alive(t: Throw, now: float, stay: float) -> bool:
    return now - t.born < FLY_S + POP_S + stay + FADE_S


# Sound: a whoosh as it's thrown, a splat as it lands (made once, on the first throw) -----------------------------

_SFX: dict[str, np.ndarray] = {}


def sfx(name: str) -> np.ndarray:
    if name in _SFX:
        return _SFX[name]
    from sprigcast.sources.audio import SAMPLE_RATE

    rnd = np.random.default_rng(7 + len(name))
    if name == "whoosh":
        n = int(SAMPLE_RATE * 0.35)
        t = np.linspace(0, 1, n, dtype=np.float32)
        noise = rnd.standard_normal(n).astype(np.float32)
        smooth = np.convolve(noise, np.ones(24, dtype=np.float32) / 24, mode="same")  # softer, airy
        mono = acorn_specials.loud(smooth * np.sin(np.pi * t) ** 2, 0.6)
    elif name in LANDINGS:
        mono = acorn_specials.loud(LANDINGS[name](SAMPLE_RATE, rnd))
    else:  # "splat", "thud" (a pinecone, an acorn: harder), "rustle" (leaves)
        n = int(SAMPLE_RATE * (0.45 if name == "rustle" else 0.3))
        t = np.arange(n, dtype=np.float32) / SAMPLE_RATE
        noise = rnd.standard_normal(n).astype(np.float32)
        if name == "rustle":
            mono = noise * 0.18 * np.exp(-t * 6) * (0.6 + 0.4 * np.sin(t * 90))
        else:
            low = np.sin(2 * np.pi * (140 if name == "thud" else 90) * t * (1 - t)) * np.exp(-t * 18)
            wet = np.convolve(noise, np.ones(6, dtype=np.float32) / 6, mode="same") * np.exp(-t * (30 if name == "thud" else 14))
            mono = (low * 0.6 + wet * (0.25 if name == "thud" else 0.45)).astype(np.float32)
        mono = acorn_specials.loud(mono)
    _SFX[name] = acorn_specials.both_ears(mono)
    return _SFX[name]


REST_S = 120.0  # this long with nothing on screen, and every picture and sound made for the throws is let go


def rest() -> None:
    """Lets go of everything made for throws, splats, specials, scares, memes and shows (pictures and sounds): it's
    made again, quickly, the next time one is thrown. The critters' films are critter_stage's, which lets go of its
    own."""
    PICTURES.forget()
    _SFX.clear()
    _BAR.clear()
    _TAGS.clear()
    acorn_specials.rest()


def _wet(rate: int, rnd, seconds: float, low_hz: float, low: float, k: int, decay: float) -> np.ndarray:
    t = np.arange(int(rate * seconds), dtype=np.float32) / rate
    noise = rnd.standard_normal(len(t)).astype(np.float32)
    body = np.sin(2 * np.pi * low_hz * t * (1 - t)) * np.exp(-t * 16) * low
    return (body + np.convolve(noise, np.ones(k, dtype=np.float32) / k, mode="same") * np.exp(-t * decay)).astype(np.float32)


def _egg(rate: int, rnd) -> np.ndarray:  # a crack, then a wet slap
    crack = np.zeros(int(rate * 0.5), np.float32)
    for k in range(6):
        at = int(rate * (0.004 * k))
        tick = rnd.standard_normal(int(rate * 0.02)).astype(np.float32) * np.exp(-np.arange(int(rate * 0.02)) / rate * 200)
        crack[at:at + len(tick)] += tick * 0.7
    wet = _wet(rate, rnd, 0.42, 80, 0.4, 7, 12)
    crack[int(rate * 0.04):int(rate * 0.04) + len(wet)] += wet[:len(crack) - int(rate * 0.04)]
    return crack


def _snow(rate: int, rnd) -> np.ndarray:  # a soft packed thump and a powdery hiss
    t = np.arange(int(rate * 0.5), dtype=np.float32) / rate
    noise = rnd.standard_normal(len(t)).astype(np.float32)
    hiss = (noise - np.convolve(noise, np.ones(4, dtype=np.float32) / 4, mode="same")) * np.exp(-t * 9) * 0.6
    return (np.sin(2 * np.pi * 110 * t) * np.exp(-t * 30) * 0.8 + hiss).astype(np.float32)


def _splash(rate: int, rnd) -> np.ndarray:  # a pop, then water everywhere
    t = np.arange(int(rate * 0.8), dtype=np.float32) / rate
    noise = rnd.standard_normal(len(t)).astype(np.float32)
    pop = noise * np.exp(-t * 300) * 1.2
    water = np.convolve(noise, np.ones(3, dtype=np.float32) / 3, mode="same") * np.exp(-t * 5) * 0.7
    drops = sum(np.sin(2 * np.pi * f * t) * np.exp(-np.maximum(0, t - a) * 40) * (t > a) * 0.25
                for f, a in ((900, 0.12), (1300, 0.2), (700, 0.3), (1100, 0.42)))
    return (pop + water + drops).astype(np.float32)


def _slime(rate: int, rnd) -> np.ndarray:  # a deep gloopy splat with bubbles
    t = np.arange(int(rate * 0.7), dtype=np.float32) / rate
    gloop = np.sin(2 * np.pi * (70 + 120 * np.exp(-t * 8)) * t) * np.exp(-t * 6) * 0.8
    bubbles = sum(np.sin(2 * np.pi * (300 + 900 * (t - a)) * (t - a)) * np.exp(-np.maximum(0, t - a) * 30) * (t > a) * 0.3
                  for a in (0.15, 0.28, 0.4))
    return (gloop + bubbles + _wet(rate, rnd, 0.7, 60, 0.0, 10, 9) * 0.5).astype(np.float32)


def _tone(rate: int, seconds: float, f0: float, f1: float, decay: float) -> np.ndarray:
    t = np.arange(int(rate * seconds), dtype=np.float32) / rate
    f = f0 + (f1 - f0) * t / seconds
    return (np.sin(2 * np.pi * np.cumsum(f) / rate) * np.exp(-t * decay)).astype(np.float32)


def _at(out: np.ndarray, part: np.ndarray, rate: int, when: float, gain: float = 1.0) -> np.ndarray:
    a = int(rate * when)
    n = max(0, min(len(part), len(out) - a))
    out[a:a + n] += part[:n] * gain
    return out


def _squeak(rate: int, rnd) -> np.ndarray:  # a rubber duck: a soft bonk, two squeaks
    out = _wet(rate, rnd, 0.7, 120, 0.6, 6, 26)
    for when, f0, f1 in ((0.05, 1400, 2100), (0.28, 1700, 1250)):
        sq = _tone(rate, 0.16, f0, f1, 6) + 0.4 * _tone(rate, 0.16, f0 * 2, f1 * 2, 8)
        _at(out, sq * np.sin(np.linspace(0, np.pi, len(sq))).astype(np.float32), rate, when, 0.8)
    return out


def _slip(rate: int, rnd) -> np.ndarray:  # a squelch and a slide whistle going down
    out = _wet(rate, rnd, 1.0, 90, 0.5, 6, 14)
    return _at(out, _tone(rate, 0.6, 1500, 350, 2), rate, 0.1, 0.6)


def _fwump(rate: int, rnd) -> np.ndarray:  # a pillow: a soft whump and feathers fluttering
    t = np.arange(int(rate * 0.9), dtype=np.float32) / rate
    noise = rnd.standard_normal(len(t)).astype(np.float32)
    whump = np.sin(2 * np.pi * 70 * t) * np.exp(-t * 14) * 0.9
    flutter = np.convolve(noise, np.ones(12, dtype=np.float32) / 12, mode="same") * np.exp(-t * 3) * (0.5 + 0.5 * np.sin(t * 70)) * 0.8
    return (whump + flutter).astype(np.float32)


def _sparkle(rate: int, rnd) -> np.ndarray:  # glitter: a pop, then bright tinkles
    out = _wet(rate, rnd, 1.1, 200, 0.3, 2, 40)
    for k in range(9):
        f = float(rnd.choice((1760, 2093, 2349, 2637, 3136)))
        _at(out, _tone(rate, 0.3, f, f, 14), rate, 0.05 + k * 0.09, 0.35)
    return out


def _slap(rate: int, rnd) -> np.ndarray:  # a wet fish slap and a flop
    out = _wet(rate, rnd, 0.7, 160, 0.5, 2, 30)
    return _at(out, _wet(rate, rnd, 0.3, 120, 0.4, 3, 30), rate, 0.32, 0.6)


def _drizzle(rate: int, rnd) -> np.ndarray:  # honey: a thick glug and slow drips
    out = _wet(rate, rnd, 1.2, 60, 0.8, 14, 5)
    for when in (0.35, 0.7, 1.0):
        _at(out, _tone(rate, 0.12, 500, 900, 30), rate, when, 0.4)
    return out


def _boing(rate: int, rnd) -> np.ndarray:  # a mushroom: a springy boing and a spore puff
    out = _snow(rate, rnd)
    t = np.arange(int(rate * 0.6), dtype=np.float32) / rate
    boing = np.sin(2 * np.pi * np.cumsum(180 + 80 * np.sin(t * 50) * np.exp(-t * 4)) / rate) * np.exp(-t * 6)
    return _at(np.pad(out, (0, int(rate * 0.2))), boing.astype(np.float32), rate, 0.0, 0.8)


def _pops(rate: int, rnd) -> np.ndarray:  # popcorn: a scatter of pops
    out = np.zeros(int(rate * 0.9), np.float32)
    for _ in range(14):
        pop = rnd.standard_normal(int(rate * 0.012)).astype(np.float32) * np.exp(-np.arange(int(rate * 0.012)) / rate * 400)
        _at(out, pop, rate, float(rnd.uniform(0, 0.75)), float(rnd.uniform(0.4, 1.0)))
    return out


LANDINGS = {"tomato": lambda r, rnd: _wet(r, rnd, 0.4, 90, 0.6, 5, 11), "egg": _egg, "poof": _snow,
            "pie": lambda r, rnd: _wet(r, rnd, 0.55, 70, 0.7, 9, 8), "splash": _splash, "gloop": _slime,
            "squeak": _squeak, "slip": _slip, "fwump": _fwump, "sparkle": _sparkle, "slap": _slap, "drizzle": _drizzle,
            "boing": _boing, "pops": _pops, "squish": lambda r, rnd: _wet(r, rnd, 0.5, 80, 0.6, 8, 10),
            "slop": lambda r, rnd: _wet(r, rnd, 0.7, 70, 0.5, 6, 7)}
LAND_SOUND = {"acorn": "thud", "pinecone": "thud", "leaves": "rustle", "golden": "thud", "tomato": "tomato",
              "egg": "egg", "snowball": "poof", "pie": "pie", "balloon": "splash", "slime": "gloop",
              "banana": "slip", "duck": "squeak", "donut": "squish", "pillow": "fwump", "glitter": "sparkle",
              "spaghetti": "slop", "fish": "slap", "paint": "splash", "cupcake": "squish", "honey": "drizzle",
              "mushroom": "boing", "popcorn": "pops"}


BITS_CHOICES = tuple((str(b), f"{b} Bits" if b else "Off") for b in BITS_TIERS)


def _special_rows(*groups: str) -> tuple[str, ...]:
    """The settings rows of the specials of these kinds (acorn_specials.GROUP), in their order."""
    return tuple(k for sid in acorn_specials.IDS if acorn_specials.GROUP[sid] in groups
                 for k in (f"on_sp_{sid}", f"pay_sp_{sid}", f"cost_sp_{sid}", f"bits_sp_{sid}", f"vol_sp_{sid}"))


# Build > Preview: one of each kind of special, so a streamer sees them before a viewer pays (Dew, build 6)
PREVIEWS = (("barrage", "Barrage"), ("ink", "Ink Splash"), ("tar", "Tar Splat"), ("quake", "Earthquake"))
PREVIEW_GROUPS = (("special", "A Critter Special"), ("show", "A Screen Show"), ("scare", "A Scare"), ("meme", "A Face Meme"),
                  ("sound", "A Sound Prank"), ("trouble", "Screen Trouble"), ("mess", "A Sticky Mess"))
PREVIEW_MESS_S = 8.0  # a sticky mess in a preview goes by itself


def draw_all(d, shown: list[Throw], scenes: list, look: dict[str, Any], now: float, box: tuple[int, int] = (W, H),
             view: tuple[float, float, float, float] | None = None, shown_at: float = 1.0) -> None:
    """The throws, who threw them, and the specials over them, as they are at `now` (the sprig, and a Test in its
    settings). `view`: what is in view of the sprig; `shown_at`: how small it is shown."""
    stay = _n(look, "stay", 8, 1, 30)
    view = view or (0.0, 0.0, float(box[0]), float(box[1]))
    folder = custom_pictures(look) if any(t.item.startswith("my:") for t in shown) else []
    size = max(40.0, min(size_px(look), (view[2] - view[0]) / 2, (view[3] - view[1]) / 2))  # a whole splat fits what's in view
    keep = size * KEEP
    grow = min(4.0, max(1.0, TAG_LEAST_PX / (TAG_FONT_PX * max(shown_at, 0.01))))  # names stay readable
    names = bool(look.get("show_names", True))
    tags = []
    for t in shown:
        what, x, y, scale, turn, opacity = place(t, now, stay, box, keep, view)
        if not what or opacity <= 0:
            continue
        px = int(size * (2 if what == "splat" else 1))
        picture = PICTURES.get(what, t.item, px, folder, t.seed)
        if picture is None:
            continue
        iw, ih = picture.width(), picture.height()
        side = px * scale
        w, h = (side * iw / ih, side) if ih >= iw else (side, side * ih / iw)
        d.save()
        d.translate(x, y)
        if turn:
            d.rotate(turn)
        d.opacity(opacity)
        d.image(f"acorn:{what}:{t.item}:{px}:{t.seed % 4}", picture, -w / 2, -h / 2, w, h)
        d.restore()
        if names and what == "splat" and t.tag and t.name:
            tags.append((t, px))
    for t, px in tags:  # who threw it, over every splat so a later one never hides a name
        tag = name_tag(t.name)
        tw, th = (tag.width() * grow, tag.height() * grow) if tag is not None else (0, 0)
        at = tag_place(t, now, stay, px, tw, th, box, keep, view) if tag is not None else None
        if at is None:
            continue
        d.save()
        d.opacity(at[2])
        d.image(f"acorn:tag:{t.name}", tag, at[0], at[1], tw, th)
        d.restore()
    for sp in scenes:  # the specials over the splats
        acorn_specials.draw(d, sp, now, *box)


def barrage_throws(settings: dict[str, Any], seed: int, name: str, born: float) -> list[Throw]:
    """A Barrage's two dozen of what viewers throw here, one after another, all over the view."""
    things = [i for i, _name, _c, _s in ITEMS if settings.get(f"on_{i}", True)] or ["acorn"]
    rnd = random.Random(seed)
    return [_made(rnd.choice(things), rnd.uniform(0.06, 0.94), rnd.uniform(0.1, 0.9), name,
                  born + 0.2 + acorn_trouble.BARRAGE_S * n / acorn_trouble.BARRAGE, tag=False)
            for n in range(acorn_trouble.BARRAGE)]


def pick_preview(simulation: str, settings: dict[str, Any], rnd: random.Random) -> tuple[list[str], str]:
    """What a Preview or Test plays: (three things thrown, "") or ([], the special), or ([], "") for neither."""
    if simulation == "twitch:throw":  # three of the things viewers throw here (never a special: those have
        things = [i for i, _name, _c, _s in ITEMS if settings.get(f"on_{i}", True)] or ["acorn"]  # no picture to throw)
        return [rnd.choice(things) for _ in range(3)], ""
    kind = ""
    if simulation.startswith("twitch:sp:"):
        kind = simulation[len("twitch:sp:"):]
    elif simulation.startswith("twitch:group:"):
        group = simulation[len("twitch:group:"):]
        kind = rnd.choice([sid for sid in acorn_specials.IDS if acorn_specials.GROUP[sid] == group] or [""])
    return [], kind if kind in acorn_specials.IDS else ""


class Film:
    """A Test in the settings, played in their own Preview (Dew, build 11: every pick showed one still picture): the
    throws or the special as they look on stream, over a made-up stream, with their sounds. It touches nothing of the
    real one: no throw lands there, the face finder isn't started, and the bloom isn't shaken."""

    steady = True  # the whole screen, always: a throw flies in instead of the picture zooming to it
    DETAIL = 0.4

    def __init__(self, simulation: str, settings: dict[str, Any]):
        self.settings = settings
        rnd = random.Random()
        things, kind = pick_preview(simulation, settings, rnd)
        self.throws = [_made(item, x, rnd.uniform(0.25, 0.65), "Tester", 0.2 + n * 0.7)
                       for n, (item, x) in enumerate(zip(things, rnd.sample((0.22, 0.5, 0.78), 3)))]
        self.special = None
        self.seconds = 4.5
        self._behind = _stand_in(int(W * self.DETAIL), int(H * self.DETAIL), kind == "blurry")
        if kind:
            on_face = acorn_specials.GROUP[kind] == "meme"
            x, y = STAND_IN_FACE if on_face else (rnd.uniform(0.35, 0.65), rnd.uniform(0.35, 0.55))
            size = 1.0 if kind in acorn_trouble.STICKY else acorn_pranks.MEME_SIZES.get(str(settings.get("meme_size")), 1.0)
            sp = self.special = acorn_specials.make(kind, x, y, 0.0, "Tester", "", size)
            sp.track["off"] = True  # stays on the made-up streamer: never the webcam
            if kind in acorn_trouble.STICKY:
                sp.lasts = PREVIEW_MESS_S
            self.seconds = sp.seconds
            if kind == "barrage":
                self.throws = barrage_throws(settings, sp.seed, "Tester", 0.0)
                self.seconds = 5.0

    def picture(self, t: float):
        t = max(0.0, min(t, self.seconds))
        w, h = int(W * self.DETAIL), int(H * self.DETAIL)
        d = drawn.Drawn(w, h)
        kind = self.special.kind if self.special is not None else ""
        d.save()
        if kind == "quake":  # what the engine does to the bloom on stream, done to the made-up one
            far = acorn_trouble.QUAKE_SIZE * h * min(1.0, (self.seconds - t) / 0.5)
            d.translate(far * math.sin(t * 47) - 0.04 * w, far * math.sin(t * 61 + 1) - 0.04 * h)
            d.scale(1.08, 1.08)  # its edges stay out of sight
        elif kind == "flip":
            d.translate(w, h)
            d.rotate(180)
        d.image("acorn:stand-in", self._behind, 0, 0, w, h)
        d.restore()
        d.scale(self.DETAIL, self.DETAIL)
        shown = [x for x in self.throws if x.born <= t and alive(x, t, _n(self.settings, "stay", 8, 1, 30))]
        most = int(_n(self.settings, "on_screen", 24, 1, 60))
        draw_all(d, shown[-most:], [self.special] if self.special is not None else [], self.settings, t,
                 shown_at=0.15)  # about what a settings window shows it at: names stay readable
        return d.paint()

    def sound(self) -> np.ndarray | None:
        """All of it, 48 kHz stereo, at the settings' own volumes. None with Sounds off."""
        from sprigcast.sources.audio import SAMPLE_RATE

        if not self.settings.get("sound", True):
            return None
        out = np.zeros((int(self.seconds * SAMPLE_RATE), 2), dtype=np.float32)
        cues = [cue for t in self.throws for cue in throw_cues(t, self.settings)]
        if self.special is not None:
            cues += [(at, acorn_specials.sfx, name, _n(self.settings, f"vol_sp_{self.special.kind}", 100, 0, 200) / 100)
                     for at, name in acorn_specials.CUES.get(self.special.kind, ())]
        for at, make, name, volume in cues:
            start = int(at * SAMPLE_RATE)
            part = make(name)[:max(0, len(out) - start)]
            out[start:start + len(part)] += part * volume
        return _loudness(out, self.settings)


def throw_cues(t: Throw, look: dict[str, Any]) -> list[tuple]:
    """A throw's sounds: (when, what makes it, its name, how loud)."""
    land = t.born + FLY_S
    out = [(t.born, sfx, "whoosh", 1.0), (land, sfx, LAND_SOUND.get(t.item, "splat"), _n(look, f"vol_{t.item}", 100, 0, 200) / 100)]
    return out + [(land, acorn_specials.sfx, "sparkle", 1.0)] if t.item == "golden" else out


SOUND_TOP = 0.63  # (Dew, build 14: +2.7 dB in a recording) -4 dB: the loudest it gets at 100%, however much piles on


def _loudness(block: np.ndarray, look: dict[str, Any]) -> np.ndarray:
    level = _n(look, "sound_level", 100, 0, 200) / 100
    top = min(1.0, SOUND_TOP * max(1.0, level))  # over 100% it may go higher, never over full scale
    return (np.tanh(block * (1.3 * level)) * top).astype(np.float32)  # bends towards the top, never cut flat at it


STAND_IN_FACE = (0.5, 0.5)  # the made-up streamer's face, 0 to 1 of the screen


def _stand_in(w: int, h: int, blurred: bool = False):
    """A made-up stream for a Test: hills, a sun and a streamer in plain colors, light enough for ink and tar to show."""
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter

    if blurred:
        sharp = _stand_in(w, h)
        smooth, whole = Qt.TransformationMode.SmoothTransformation, Qt.AspectRatioMode.IgnoreAspectRatio
        image = sharp.scaled(max(1, w // 24), max(1, h // 24), whole, smooth).scaled(w, h, whole, smooth)
    else:
        image = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
        p = QPainter(image)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        sky = QLinearGradient(0, 0, 0, h)
        sky.setColorAt(0, QColor("#6fa9c9"))
        sky.setColorAt(1, QColor("#cfe3cf"))
        p.fillRect(0, 0, w, h, sky)
        p.setBrush(QColor("#f6dc8c"))
        p.drawEllipse(QPointF(0.84 * w, 0.2 * h), 0.08 * h, 0.08 * h)
        for colour, x, y, rx, ry in (("#8fbd8a", 0.15, 1.0, 0.5, 0.42), ("#79ad78", 0.88, 1.05, 0.55, 0.42)):
            p.setBrush(QColor(colour))
            p.drawEllipse(QPointF(x * w, y * h), rx * w, ry * h)
        fx, fy = STAND_IN_FACE[0] * w, STAND_IN_FACE[1] * h
        p.setBrush(QColor("#4f7f8f"))  # shoulders
        p.drawRoundedRect(QRectF(fx - 0.36 * h, fy + 0.24 * h, 0.72 * h, 0.6 * h), 0.2 * h, 0.2 * h)
        p.setBrush(QColor("#6b4a34"))  # hair
        p.drawEllipse(QPointF(fx, fy - 0.06 * h), 0.19 * h, 0.2 * h)
        p.setBrush(QColor("#e8bf9a"))
        p.drawRect(QRectF(fx - 0.06 * h, fy + 0.12 * h, 0.12 * h, 0.16 * h))
        p.drawEllipse(QPointF(fx, fy + 0.02 * h), 0.165 * h, 0.19 * h)
        p.setBrush(QColor("#3a2a20"))
        for side in (-1, 1):
            p.drawEllipse(QPointF(fx + side * 0.066 * h, fy - 0.036 * h), 0.013 * h, 0.018 * h)
        p.drawChord(QRectF(fx - 0.05 * h, fy + 0.05 * h, 0.1 * h, 0.08 * h), 180 * 16, 180 * 16)
        p.end()
    return image


@register(KIND)
class AcornTossSource(Source):
    label = "Acorn Toss"
    defaults = {**{f"on_{i}": True for i, _n, _c, _s in ITEMS}, **{f"cost_{i}": c for i, _n, c, _s in ITEMS},
                **{f"vol_{i}": 100 for i, _n, _c, _s in ITEMS},
                "folder": "", "custom_cost": 100, "cooldown": 3, "free_every": 0, "storm_goal": 0, "storm_s": 60,
                "say_storm": True, "on_screen": 24, "size_pick": "large", "stay": 8, "mess_stay": 120,
                "sound": True, "sound_level": 100, "say_chat": False, "show_names": True,
                **{f"bits_{i}": str(BITS_DEFAULT[i]) for i, _n, _c, _s in ITEMS}, "bits_custom": "25", "say_bits": True, "tiktok_gifts": "",
                "pay_points": True, **{f"pay_{i}": PAY_DEFAULT[i] for i in (*(i for i, _n, _c, _s in ITEMS), "custom")},
                # (user 2026-12-23 "All of the list") specials, bundles, the Pouch, medals, stamps, Bits goals, mods
                **{f"on_sp_{sid}": True for sid in acorn_specials.IDS},
                **{f"pay_sp_{sid}": "bits" for sid in acorn_specials.IDS},
                **{f"bits_sp_{sid}": str(bits) for sid, _n, _c, _s, bits, _a in SPECIALS},
                **{f"cost_sp_{sid}": SP_COST for sid in acorn_specials.IDS},
                **{f"vol_sp_{sid}": 100 for sid in acorn_specials.IDS},
                "blocked": "", "bundles": True, "bundle_10": 10, "bundle_25": 20,
                "stamps": True, "stamp_goal": 5, "bits_stamp": "50", "stamp_prize": "random", "say_stamps": True,
                "medals": True, "say_medals": True, "show_medals": True,
                "storm_bits_goal": 0, "golden_goal": 0, "say_golden": True, "mods": True, "meme_size": "medium",
                "follow_face": True, "all_group": "everything", "all_pay": "leaves", "all_cost": 100, "all_bits": "25"}
    _PAYS = (*(i for i, _n, _c, _s in ITEMS), "custom", *(f"sp_{sid}" for sid in acorn_specials.IDS))
    choices = {"size_pick": SPLAT_SIZES, **{f"pay_{i}": PAY_WAYS for i in _PAYS},
               **{f"bits_{i}": BITS_CHOICES for i in _PAYS}, "bits_stamp": BITS_CHOICES, "stamp_prize": STAMP_PRIZES,
               "meme_size": SIZES, "all_group": ALL_GROUPS, "all_pay": PAY_WAYS, "all_bits": BITS_CHOICES}
    ranges = {**{f"cost_{i}": (0, 10_000_000, 10, "") for i, _n, _c, _s in ITEMS}, "custom_cost": (0, 10_000_000, 10, ""),
              **{f"vol_{i}": (0, 200, 5, "%") for i, _n, _c, _s in ITEMS},
              **{f"cost_sp_{sid}": (0, 10_000_000, 50, "") for sid in acorn_specials.IDS},
              **{f"vol_sp_{sid}": (0, 200, 5, "%") for sid in acorn_specials.IDS},
              "cooldown": (0, 3600, 1, "s"), "on_screen": (1, 60, 1, ""), "free_every": (0, 86400, 30, "s"),
              "storm_goal": (0, 10_000_000, 100, " leaves"), "storm_s": (10, 600, 5, "s"),
              "stay": (1, 30, 1, "s"), "mess_stay": (0, 3600, 10, "s"), "sound_level": (0, 200, 5, "%"),
              "bundle_10": (0, 90, 5, "%"), "bundle_25": (0, 90, 5, "%"), "stamp_goal": (2, 30, 1, ""),
              "storm_bits_goal": (0, 1_000_000, 100, " Bits"), "golden_goal": (0, 1_000_000, 100, " Bits"),
              "all_cost": (0, 10_000_000, 10, "")}
    labels = {**{f"on_{i}": n for i, n, _c, _s in ITEMS}, **{f"cost_{i}": f"{n} for Leaves" for i, n, _c, _s in ITEMS},
              "folder": "My Pictures", "custom_cost": "Each of Yours for Leaves", "cooldown": "Wait After a Free Throw",
              **{f"vol_{i}": f"{n} Volume" for i, n, _c, _s in ITEMS},
              "on_screen": "Most On Screen", "size_pick": "Splat Size", "stay": "Splats Stay", "mess_stay": "Stay At Most", "sound": "Sounds",
              "say_chat": "Say Each Throw in Chat", "show_names": "Show Who Threw It", "free_every": "One Every",
              "storm_goal": "Leaves to Fill It", "storm_s": "Storm Lasts", "say_storm": "Say the Storm in Chat",
              **{f"bits_{i}": f"{n} for Bits" for i, n, _c, _s in ITEMS}, "bits_custom": "Each of Yours for Bits",
              "say_bits": "Thank Bits Throws in Chat", "tiktok_gifts": "What Each Gift Throws", "pay_points": "Viewers Can Pay With Chat Bot Points",
              **{f"pay_{i}": f"{n} Is Paid With" for i, n, _c, _s in ITEMS}, "pay_custom": "Yours Are Paid With",
              **{f"on_sp_{sid}": name for sid, name, *_r in SPECIALS},
              **{f"pay_sp_{sid}": f"{name} Is Paid With" for sid, name, *_r in SPECIALS},
              **{f"bits_sp_{sid}": f"{name} for Bits" for sid, name, *_r in SPECIALS},
              **{f"cost_sp_{sid}": f"{name} for Leaves" for sid, name, *_r in SPECIALS},
              **{f"vol_sp_{sid}": f"{name} Volume" for sid, name, *_r in SPECIALS},
              "blocked": "Words Chimeling Never Says (commas)", "bundles": "Bundles (into the Pouch)",
              "bundle_10": "Discount for 10 of One", "bundle_25": "Discount for 25 of One", "stamps": "Stamp Card",
              "stamp_goal": "Stamps in a Row", "bits_stamp": "A Missed Stamp for Bits", "stamp_prize": "A Full Card Wins",
              "say_stamps": "Say Full Cards in Chat", "medals": "Medals", "say_medals": "Say New Medals in Chat",
              "show_medals": "Show Platinum Medals on Stream", "storm_bits_goal": "Bits to Fill It",
              "golden_goal": "Bits to Fill It", "say_golden": "Say the Golden Acorn in Chat",
              "mods": "Moderators Can Use !toss", "meme_size": "Meme Size (on the streamer's face)",
              "follow_face": "Face Memes Follow My Face (webcam)", "all_group": "Set Prices For",
              "all_pay": "Paid With", "all_cost": "Leaves Each", "all_bits": "Bits Each"}
    _SPECIAL_KEYS, _SCARE_KEYS, _MEME_KEYS, _SHOW_KEYS, _SOUND_KEYS, _TROUBLE_KEYS, _MESS_KEYS = (
        tuple(k for sid in acorn_specials.IDS if acorn_specials.GROUP[sid] == group
              for k in (f"on_sp_{sid}", f"pay_sp_{sid}", f"bits_sp_{sid}", f"cost_sp_{sid}"))
        for group in ("special", "scare", "meme", "show", "sound", "trouble", "mess"))
    _ALL = ("all_pay", "all_cost", "all_bits", "all_group")
    _PAYING = ("pay_points", *(k for i, _n, _c, _s in ITEMS for k in (f"pay_{i}", f"bits_{i}")), "pay_custom",
               "bits_custom", "say_bits")
    _EXTRAS = ("bundles", "bundle_10", "bundle_25", "stamps", "stamp_goal", "bits_stamp", "stamp_prize", "say_stamps",
               "medals", "say_medals", "show_medals")
    _GOALS = ("storm_goal", "storm_bits_goal", "storm_s", "say_storm", "golden_goal", "say_golden")
    _SOUNDS = ("sound", "sound_level", *(f"vol_{i}" for i, _n, _c, _s in ITEMS),
               *(f"vol_sp_{sid}" for sid in acorn_specials.IDS))
    cards = (("Throwables", tuple(k for i, _n, _c, _s in ITEMS for k in (f"on_{i}", f"cost_{i}"))),
             ("Your Own", ("folder", "custom_cost")),
             ("Set Them All", _ALL),
             ("Specials", (*_SPECIAL_KEYS, "blocked")),
             ("Scares", _SCARE_KEYS),
             ("Memes", (*_MEME_KEYS, "meme_size", "follow_face")),
             ("Screen Shows", _SHOW_KEYS),
             ("Sound Pranks", _SOUND_KEYS),
             ("Screen Trouble", _TROUBLE_KEYS),
             ("Sticky Messes", (*_MESS_KEYS, "mess_stay")),
             ("Throwing", ("cooldown", "free_every", "on_screen", "size_pick", "stay", "mess_stay", "show_names", "say_chat")),
             ("Paying", _PAYING),
             ("Pouch, Stamps and Medals", _EXTRAS),
             ("Acorn Storm and Golden Acorn", _GOALS),
             ("Moderators", ("mods",)),
             ("Sound", _SOUNDS))
    shows_when = {**{f"bits_{i}": (f"pay_{i}", ("both", "bits")) for i in _PAYS},
                  "all_cost": ("all_pay", ("both", "leaves")), "all_bits": ("all_pay", ("both", "bits")),
                  **{f"cost_sp_{sid}": (f"pay_sp_{sid}", ("both", "leaves")) for sid in acorn_specials.IDS},
                  **{f"cost_{i}": (f"pay_{i}", ("both", "leaves")) for i, _n, _c, _s in ITEMS},
                  "custom_cost": ("pay_custom", ("both", "leaves")), "pay_custom": ("folder", None),
                  **{f"pay_{i}": (f"on_{i}", (True,)) for i, _n, _c, _s in ITEMS},
                  **{f"pay_sp_{sid}": (f"on_sp_{sid}", (True,)) for sid in acorn_specials.IDS},
                  "sound_level": ("sound", (True,)),
                  **{f"vol_{i}": ("sound", (True,)) for i, _n, _c, _s in ITEMS},
                  **{f"vol_sp_{sid}": ("sound", (True,)) for sid in acorn_specials.IDS},
                  **{k: ("bundles", (True,)) for k in ("bundle_10", "bundle_25")},
                  **{k: ("stamps", (True,)) for k in ("stamp_goal", "bits_stamp", "stamp_prize", "say_stamps")},
                  **{k: ("medals", (True,)) for k in ("say_medals", "show_medals")},
                  # (Storm Lasts always shows: a moderator's !toss storm starts one with both goals off)
                  "say_storm": (("storm_goal", "storm_bits_goal"), None), "say_golden": ("golden_goal", None)}
    # (user 2026-12-23 "follow the new lighter design") five steps, each its own tab; every throwable's switch,
    # Paid With and prices sit together, its price boxes only for the way it's paid, greyed while it's off
    # (Petal 2026-12-27, the rule for every plugin's pop-up) step 1 is Quick Start: only what gets it running, already
    # filled in. The throwables ship turned on with prices, so the whole grid waits on step 2.
    steps = (("Quick Start", ("size_pick", "stay", "on_screen", "show_names", "sound", "sound_level")),
             ("Viewer Throws", (*(k for i, _n, _c, _s in ITEMS for k in (f"on_{i}", f"pay_{i}", f"cost_{i}", f"bits_{i}", f"vol_{i}")),
                                     "folder", "pay_custom", "custom_cost", "bits_custom")),
             # (Dew, 0.7 test build 6: 45 rows in one step ran off the screen) the specials, a kind to a step
             ("Specials and Shows", (*_special_rows("special", "show"), "blocked")),
             ("Scares and Memes", (*_special_rows("scare", "meme"), "meme_size", "follow_face")),
             ("Pranks and Messes", (*_special_rows("sound", "trouble", "mess"), "mess_stay")),
             ("TikTok Gifts", ("tiktok_gifts",)),
             ("Prices for All", (*_ALL, "pay_points", "say_bits", "free_every", "cooldown")),
             ("Goals", (*_GOALS, "say_chat", "mods")),
             ("Extras", _EXTRAS))
    # (Petal 12-31) a switch turns each on; still one saved number, 0 when it's off, as gardens had it
    off_at_zero = {"free_every": ("Free Throws", 3600), "storm_goal": ("Storm From Leaves", 5000),
                   "storm_bits_goal": ("Storm From Bits", 500), "golden_goal": ("Golden Acorn From Bits", 1000),
                   "mess_stay": ("Messes Wipe on Their Own", 120)}
    step_bars = {"free_every": "Free Throws", "storm_goal": "Acorn Storm", "golden_goal": "Golden Acorn",
                 "bundles": "Bundles", "stamps": "Stamp Card", "medals": "Medals", "say_chat": "Chat"}
    tables = {"tiktok_gifts": (("Gift", "choice", lambda: gift_choices()),
                               ("Throws||gift", "choice", lambda: throw_choices()))}
    empty_tables = ("tiktok_gifts",)  # (Dew, build 18: "None, Acorn") no gift set, no row
    quiet_names = ("tiktok_gifts",)  # (Petal: less text) the card's "TikTok Gifts" names the table
    greys_when = {**{f"{k}_{i}": ((f"on_{i}",), lambda v, i=i: not v.get(f"on_{i}", True))
                     for i, _n, _c, _s in ITEMS for k in ("cost", "bits")},
                  **{f"{k}_sp_{sid}": ((f"on_sp_{sid}",), lambda v, sid=sid: not v.get(f"on_sp_{sid}", True))
                     for sid in acorn_specials.IDS for k in ("cost", "bits")},
                  **{k: (("folder",), lambda v: not str(v.get("folder") or "").strip()) for k in ("custom_cost", "bits_custom")}}
    # (Petal 2026-12-23) one raised row per thing: its name and switch, then how it's paid and its prices
    row_groups = {**{f"on_{i}": (f"pay_{i}", f"cost_{i}", f"bits_{i}", f"vol_{i}") for i, _n, _c, _s in ITEMS},
                  **{f"on_sp_{sid}": (f"pay_sp_{sid}", f"cost_sp_{sid}", f"bits_sp_{sid}", f"vol_sp_{sid}")
                     for sid in acorn_specials.IDS},
                  "folder": ("pay_custom", "custom_cost", "bits_custom")}
    row_labels = {**{f"{k}_{p}": w for p in (*(i for i, _n, _c, _s in ITEMS), "custom", *(f"sp_{sid}" for sid in acorn_specials.IDS))
                     for k, w in (("pay", "Paid With"), ("bits", "Bits Each"))},
                  **{f"cost_{p}": "Leaves Each" for p in (*(i for i, _n, _c, _s in ITEMS), *(f"sp_{sid}" for sid in acorn_specials.IDS))},
                  "custom_cost": "Leaves Each",
                  **{f"vol_{p}": "Volume" for p in (*(i for i, _n, _c, _s in ITEMS), *(f"sp_{sid}" for sid in acorn_specials.IDS))}}
    grid_rest = {"Specials and Shows": "For Chimeling Says", "Scares and Memes": "For All Face Memes",
                 "Pranks and Messes": "For All Messes"}  # the bar over the rest
    step_tabs = {"Quick Start": "Start", "Viewer Throws": "Throw", "Specials and Shows": "Specials",
                 "Scares and Memes": "Memes", "Pranks and Messes": "Pranks", "TikTok Gifts": "Gifts", "Prices for All": "Prices",
                 "Goals": "Goals", "Extras": "Extras"}
    hints = {"folder": "A folder of your own pictures: PNG, WebP, JPG or GIF, up to 12.", 
             "mods": "!toss free, price and Bits, for one thing or all; !toss pause and resume.",
             "show_names": "The viewer's name beside where it landed, for a few seconds."}
    sleeps = True
    own_sprig = (W, H)
    # (user 2026-12-27 "Sprig only ... the user would manually add it to the scenes they want", "Works for both
    # horizontal n vertical") it is its own sprig, put on the blooms the streamer wants, moved and resized like any
    # other; on a vertical canvas a twin of its own (settings: follows) fills that shape, with the same throws.
    tall_twin = (H, W)
    channel_order = painted.Frame.channel_order

    @classmethod
    def sample(cls, settings: dict[str, Any], detail: float = 1.0, simulation: str | None = None):
        """A few throws on their way and landed (the pop-up's Preview)."""
        from PySide6.QtCore import QRectF

        s = {**cls.defaults, **settings}
        image, p = painted.canvas(W, H, detail)
        stay = _n(s, "stay", 8, 1, 30)
        size = size_px(s)
        rows = [r for r in menu(s) if r[0] in NAMES] or [["acorn", "Acorn", 0]]
        spots = ((0.3, 0.4, 1.2), (0.62, 0.3, 0.3), (0.75, 0.62, 1.5), (0.45, 0.7, 0.9))
        for n, (x, y, age) in enumerate(spots):
            t = Throw(rows[n % len(rows)][0], x, y, 0.0, turn=0.3 * n - 0.4, seed=n, side=0.5 - 0.3 * n)
            what, cx, cy, scale, turn, opacity = place(t, age, stay)
            picture = PICTURES.get(what, t.item, int(size * (2 if what == "splat" else 1)), [], t.seed)
            if picture is None:
                continue
            side = size * (2 if what == "splat" else 1) * scale
            p.save()
            p.translate(cx, cy)
            p.rotate(turn)
            p.setOpacity(opacity)
            p.drawImage(QRectF(-side / 2, -side / 2, side, side), picture)
            p.restore()
        p.end()
        return image

    @classmethod
    def simulations(cls, settings: dict[str, Any]) -> list[tuple[str, str, str]]:
        return [("twitch:throw", "A Viewer Throws", "twitch"),
                *((f"twitch:sp:{sid}", name, "twitch") for sid, name in PREVIEWS),
                *((f"twitch:group:{group}", name, "twitch") for group, name in PREVIEW_GROUPS)]

    @classmethod
    def film(cls, settings: dict[str, Any], simulation: str) -> Film | None:
        full = {**cls.defaults, **settings}
        return Film(simulation, full) if simulation in {sid for sid, _n, _p in cls.simulations(full)} else None

    def simulate(self, simulation: str) -> bool:
        rnd = random.Random()
        things, kind = pick_preview(simulation, {**self.defaults, **self.look}, rnd)
        for i, item in enumerate(things):
            throw(item, rnd.uniform(0.2, 0.8), rnd.uniform(0.2, 0.7), "Tester", time.monotonic() + i * 0.35)
        if not kind:
            return bool(things)
        sp = special(kind, rnd.uniform(0.3, 0.7), rnd.uniform(0.3, 0.6), "Tester")
        if kind in acorn_trouble.STICKY:
            sp.lasts = PREVIEW_MESS_S
        return True

    def __init__(self, source_id: str, settings: dict[str, Any]):
        super().__init__(source_id, settings)
        self._last = 0.0
        self._empty_sent = False
        self._playing: list[list] = []
        self._quiet: np.ndarray | None = None
        self._shown_at = 0.0  # when something was last on screen; 0: nothing since the last rest
        self._asked_at = -1e9  # when the engine last asked for a picture: lately = on stream (showing())
        self.status = "waiting for a throw"
        _LEAVES[source_id] = self
        self._settle()

    def _settle(self) -> None:
        if not self.follows:  # a vertical twin runs by its leader's settings: it never speaks for the plugin
            _SETTINGS.clear()
            _SETTINGS.update({**self.defaults, **self.settings})

    @property
    def follows(self) -> str:
        """A vertical twin (made with the sprig on a portrait canvas) keeps only {"follows": its leader's id}."""
        return str(self.settings.get("follows") or "")

    @property
    def look(self) -> dict[str, Any]:
        """The settings it draws and sounds by: its own, or a twin's leader's (the plugin's while that isn't made)."""
        if not self.follows:
            return self.settings
        leader = _LEAVES.get(self.follows)
        return leader.settings if leader is not None else {**self.defaults, **_SETTINGS}

    def update(self, settings: dict[str, Any]) -> None:
        super().update(settings)
        self._settle()

    @property
    def size(self) -> tuple[int, int]:
        return (H, W) if self.follows else (W, H)  # on a vertical canvas it fills that shape

    def wake(self) -> None:
        self._settle()

    def sleep(self) -> None:
        self._playing = []
        self._shown_at, self._asked_at = 0.0, -1e9
        rest()

    def video_frame(self) -> np.ndarray | drawn.Drawn | None:
        now = time.monotonic()
        self._asked_at = now
        look = self.look
        W, H = self.size  # a vertical twin draws the same throws for its own shape
        stay = _n(look, "stay", 8, 1, 30)
        most = int(_n(look, "on_screen", 24, 1, 60))
        with _LOCK:
            THROWS[:] = [t for t in THROWS if alive(t, now, stay)][-most:]
            shown = [t for t in THROWS if t.born <= now]
            PLAYING[:] = [sp for sp in PLAYING if acorn_specials.alive(sp, now)]
            scenes = [sp for sp in PLAYING if sp.born <= now]
        if not shown and not scenes and storm_bar(look, now) is None and banner_picture(now) is None:
            self.status = "throws paused" if PAUSE["on"] else "waiting for a throw"
            if self._shown_at and now - self._shown_at > REST_S:
                self._shown_at, self._playing = 0.0, []
                rest()
            if self._empty_sent:
                return None
            self._empty_sent = True
            return painted.clear_frame(W, H)
        if now - self._last < 1.0 / motion.fps(MOST_FPS) - 0.002:
            return None
        self._last, self._empty_sent, self._shown_at = now, False, now
        self.status = f"{len(shown) + len(scenes)} on screen"
        d = drawn.Drawn(W, H)
        box = BOXES.get(self.id)  # what the streamer left in view of the sprig, and how small they made it
        view, shown_at = (box[:4], box[4]) if box else ((0.0, 0.0, float(W), float(H)), 1.0)
        draw_all(d, shown, scenes, look, now, (W, H), view, shown_at)
        bar = storm_bar(look, now)
        top, mid = view[1] + 24, (view[0] + view[2]) / 2
        if bar is not None:
            d.image(f"acorn:bar:{bar[1]}", bar[0], mid - bar[0].width() / 2, top, bar[0].width(), bar[0].height())
            top += bar[0].height() + 10
        line = banner_picture(now)
        if line is not None:
            d.save()
            d.opacity(min(1.0, (BANNER["until"] - now) / 0.4, (now - BANNER.get("at", now)) / 0.25 + 0.2))
            d.image(f"acorn:{line[1]}", line[0], mid - line[0].width() / 2, top, line[0].width(), line[0].height())
            d.restore()
        return d if drawn.wanted() else d.picture()

    # Sound (mixer thread) ------------------------------------------------------------------------------------------

    def read_block(self, count: int) -> np.ndarray:
        look, where = self.look, self.heard_on
        # One that's silent (muted, off air, asleep) takes no sound: another one may be heard. Each sound is given once
        # for each place it's heard, so one on both canvases isn't twice as loud
        if look.get("sound", True) and not self.asleep and where != ():
            now = time.monotonic()
            with _LOCK:
                throws = list(THROWS)
            for t in throws:
                age = now - t.born
                if 0 <= age < 0.3 and (where, "whoosh") not in t.heard:
                    t.heard.add((where, "whoosh"))
                    self._playing.append([sfx("whoosh"), 0, 1.0])
                if FLY_S <= age < FLY_S + 0.4 and (where, "land") not in t.heard:
                    t.heard.add((where, "land"))
                    volume = _n(look, f"vol_{t.item}", 100, 0, 200) / 100
                    self._playing.append([sfx(LAND_SOUND.get(t.item, "splat")), 0, volume])
                    if t.item == "golden":
                        self._playing.append([acorn_specials.sfx("sparkle"), 0, 1.0])
            with _LOCK:
                scenes = list(PLAYING)
            for sp in scenes:
                age = now - sp.born
                volume = _n(look, f"vol_sp_{sp.kind}", 100, 0, 200) / 100
                for at, name in acorn_specials.CUES.get(sp.kind, ()):
                    if at <= age < at + 0.5 and (where, at, name) not in sp.heard:
                        sp.heard.add((where, at, name))
                        self._playing.append([acorn_specials.sfx(name), 0, volume])
        if not self._playing:
            if self._quiet is None or len(self._quiet) != count:
                self._quiet = np.zeros((count, 2), dtype=np.float32)
            return self._quiet
        block = np.zeros((count, 2), dtype=np.float32)
        for playing in self._playing:
            sound, at, volume = playing  # the kept sound itself (never a louder or quieter copy of all of it)
            part = sound[at:at + count]
            block[:len(part)] += part if volume == 1.0 else part * volume
            playing[1] = at + count
        self._playing = [p for p in self._playing if p[1] < len(p[0])][-8:]
        return _loudness(block, look)


# Moderators: !toss in chat (user 2026-12-23, from Viewer Attack's "moderators can enable or disable attacks and
# change their prices") ------------------------------------------------------------------------------------------

MODS = {"moderator", "broadcaster", "owner"}


def _thing(word: str) -> str:
    """The setting's part for a throwable or special named in chat ("acorn", "leaf pile", "owl", "owl swoop",
    "yours"), or ""."""
    word = " ".join(word.lower().replace("_", " ").split())
    for i, n, _c, _s in ITEMS:
        if word in (i, n.lower(), n.lower().rstrip("s"), n.lower() + "s"):
            return i
    for sid, n, *_r in SPECIALS:
        if word in (sid, n.lower(), n.lower().split()[-1], n.lower().split()[0]):
            return f"sp_{sid}"
    return "custom" if word in ("yours", "custom", "mine", "pictures") else ""


def mod_command(text: str, settings: dict[str, Any], now: float) -> tuple[dict[str, Any], str]:
    """(settings to change, what to say) for a moderator's !toss; ({}, "") when it isn't one."""
    words = text.strip().split()
    if not words or words[0].lower() != "!toss":
        return {}, ""
    if len(words) == 1:
        return {}, f"Acorn Toss: {MOD_HELP}"
    what = words[1].lower()
    if what == "storm":
        STORM.update(spent=0, bits=0, until=now + _n(settings, "storm_s", 60, 10, 600), bar_until=now + 6)
        return {}, "ACORN STORM! Every throw is free for a little while."
    if what == "wipe":
        return {}, "Acorn Toss: wiped." if wipe(now) else "Acorn Toss: nothing to wipe."
    if what in ("pause", "resume"):
        pause(what == "pause", now)
        return {}, ("Acorn Toss: throws are paused. Nothing is taken from anyone until !toss resume."
                    if what == "pause" else "Acorn Toss: throws are back on!")
    if what == "clear":
        with _LOCK:
            THROWS.clear()
            PLAYING.clear()
        return {}, "Acorn Toss: the screen is clean."
    if what in ("on", "off") and len(words) >= 3:
        part = _thing(" ".join(words[2:]))
        if not part or part == "custom":
            return {}, f"Acorn Toss: I don't know {' '.join(words[2:])!r}."
        return {f"on_{part}": what == "on"}, f"Acorn Toss: {label_of(_item(part))} is {what}."
    if what == "free" and len(words) >= 3:
        named = " ".join(words[2:])
        parts = parts_of("everything") if named.lower() == "all" else [p for p in (_thing(named),) if p]
        if not parts:
            return {}, f"Acorn Toss: I don't know {named!r}."
        said = "Everything" if len(parts) > 1 else label_of(_item(parts[0]))
        return {f"pay_{p}": "free" for p in parts}, f"Acorn Toss: {said} is free now."
    if what in ("price", "bits") and len(words) >= 4 and words[-1].isdigit():
        named, amount = " ".join(words[2:-1]), int(words[-1])
        parts = parts_of("everything") if named.lower() == "all" else [p for p in (_thing(named),) if p]
        if not parts:
            return {}, f"Acorn Toss: I don't know {named!r}."
        said = "Everything" if len(parts) > 1 else label_of(_item(parts[0]))
        changes: dict[str, Any] = {}
        if what == "bits":
            if amount not in BITS_TIERS:
                return {}, f"Acorn Toss: Bits can be {', '.join(str(b) for b in BITS_TIERS)}."
            for p in parts:
                changes[f"bits_{p}"] = str(amount)
                if pay_way(settings, p) in ("free", "leaves") and amount:  # a Bits price means it sells for Bits
                    changes[f"pay_{p}"] = "bits" if pay_way(settings, p) == "free" else "both"
            return changes, f"Acorn Toss: {said} {'is' if len(parts) == 1 else 'are'} {amount} Bits now."
        amount = min(amount, 10_000_000)
        for p in parts:
            changes[cost_key(p)] = amount
            if pay_way(settings, p) in ("free", "bits"):  # a Leaves price means it sells for Leaves
                changes[f"pay_{p}"] = "leaves" if pay_way(settings, p) == "free" else "both"
        return changes, f"Acorn Toss: {said} {'costs' if len(parts) == 1 else 'cost'} {amount:,} now."
    return {}, f"Acorn Toss: {MOD_HELP}"


def _item(part: str) -> str:
    return f"sp:{part[3:]}" if part.startswith("sp_") else ("my:Yours" if part == "custom" else part)


def read_chat(api, now: float) -> None:
    """Moderators' !toss, on the UI thread once a second (only while Acorn Toss is added and Moderators Can is on)."""
    sources = [src for src in api.col.sources if src.kind == KIND] if api is not None else []
    version = FEED.version
    if not sources or version == _CHAT["version"]:
        return
    _CHAT["version"], lines = FEED.snapshot()
    if _CHAT["seen"] is None:  # what chat said before it was added isn't for it
        _CHAT["seen"] = max((line.at for line in lines), default=0.0)
        return
    settings = {**AcornTossSource.defaults, **sources[0].settings}
    newest = _CHAT["seen"]
    for line in lines:
        if line.at <= _CHAT["seen"]:
            continue
        newest = max(newest, line.at)
        message = line.message
        if message.notice or getattr(message, "ignored", "") or not message.text.lower().startswith("!toss") \
                or not (MODS & set(message.badges)) or not settings.get("mods", True):
            continue
        changes, reply = mod_command(message.text, settings, now)
        if changes:
            for src in sources:
                src.settings = {**src.settings, **changes}
            commit_settings(api.host, sources, "acorn toss")
            settings.update(changes)
        if reply:
            _say(reply)
    _CHAT["seen"] = newest


def _look(api) -> None:
    try:
        read_chat(api, time.monotonic())
    except Exception:
        log.debug("acorn toss: chat couldn't be read", exc_info=True)
    try:
        if api is not None:  # a short walk over the blooms on stream
            found = boxes(api.col)
            BOXES.clear()
            BOXES.update(found)
    except Exception:
        log.debug("acorn toss: the sprig's box couldn't be read", exc_info=True)
    try:
        if api is not None and (_TROUBLE_WAITING or _TROUBLE_ON):
            trouble(api, time.monotonic())
    except Exception:
        log.debug("acorn toss: screen trouble couldn't be started or ended", exc_info=True)


def _timer():
    from sprigcast import community

    return community.every(1000, _look)


_TIMER = _timer()


def _set_them_all(values: dict[str, Any], _secrets: dict[str, str], dialog=None) -> None:
    """The settings pop-up's Set Them All: fills every price box of the group picked, to be kept with Apply."""
    v = {**AcornTossSource.defaults, **values}
    try:
        bits = int(v.get("all_bits") or 0)
    except (TypeError, ValueError):
        bits = 0
    changes = set_all(str(v.get("all_group") or "everything"), str(v.get("all_pay") or "leaves"),
                      int(_n(v, "all_cost", 100, 0, 10_000_000)), bits)
    if dialog is None or not _all_ready(v):
        return
    now = {**AcornTossSource.defaults, **dialog.values()}
    if len([k for k in changes if k.startswith("pay_")]) > 1 and any(now.get(k) != to for k, to in changes.items()):
        from sprigcast.app import message

        if not message.confirm(dialog, tr("Set Them All"), _all_asks(v), "Set Them All", "Keep", danger=False):
            return
    for key, value in changes.items():
        try:
            dialog.set_quietly(key, value)  # a thing never picked keeps it, its rows not made for this
        except KeyError:
            continue
    dialog._show_rows()  # the grids' prices


def all_note(values: dict[str, Any]) -> str:
    """The line under Set Prices For: what Set Them All will do, in words short enough for one line."""
    if not _all_ready(values):
        return tr("Pick a Bits price first.")
    what, price = _all_words(values)
    return tr("Sets {what} to {price}, then Save.", what=what, price=price)


def _all_words(values: dict[str, Any]) -> tuple[str, str]:
    """("all 69", "100 Leaves") for what Set Them All is set to now."""
    v = {**AcornTossSource.defaults, **values}
    group = str(v.get("all_group") or "everything")
    way = str(v.get("all_pay") or "leaves")
    n = len(parts_of(group))
    try:
        bits = int(v.get("all_bits") or 0)
    except (TypeError, ValueError):
        bits = 0
    leaves = tr("{n} Leaves", n=f"{int(_n(v, 'all_cost', 100, 0, 10_000_000)):,}")
    bits_said = tr("{n} Bits", n=bits) if bits else tr("their own Bits")
    price = {"free": tr("Free"), "leaves": leaves, "bits": bits_said,
             "both": tr("{leaves} or {bits}", leaves=leaves, bits=bits_said)}.get(way, leaves)
    what = tr("all {n}", n=n) if n > 1 else tr(dict(ALL_GROUPS).get(group, "it"))
    return what, price


def _all_asks(values: dict[str, Any]) -> str:
    """(Dew, build 18: every price changed without asking) what goes, before Set Them All."""
    what, price = _all_words(values)
    return tr("Set {what} to {price}? This replaces how each one is paid for now.", what=what, price=price)


def _all_ready(values: dict[str, Any]) -> bool:
    v = {**AcornTossSource.defaults, **values}
    return not (str(v.get("all_pay")) == "bits" and str(v.get("all_bits") or "0") == "0")


AcornTossSource.card_buttons = {"Set Them All": (("Set Them All", _set_them_all),)}  # (the tabbed pop-up)
AcornTossSource.notes = {"all_group": (("all_group", "all_pay", "all_cost", "all_bits"), all_note)}
AcornTossSource.note_buttons = {"all_group": ("Set Them All", "Fill in every price box of the group picked",
                                              lambda dialog: _set_them_all(dialog.values(), {}, dialog),
                                              _all_ready)}


# (user 2026-12-27 "all data should have a backup or clear option") Back Up, Restore and Clear Data in the pop-up's foot.
# No table of viewers, so nothing shows in the step it names
if hasattr(acorn_extras, "clear_counts"):
    from sprigcast import community

    AcornTossSource.leaderboard = community.Leaderboard(
        "Extras", (), None, files=(acorn_extras.FILE,), clear=acorn_extras.clear_counts,
        clear_asks="Clear every viewer's stamps, medals and Golden Acorns, and your earnings? What's in their Pouches stays. "
                   "It's backed up first, so Restore can undo it.")


# TikTok gifts ----------------------------------------------------------------------------------------------------
# (user 2026-12-30 "make all things that might benefit from gifts be integrated with tiktok", optional; Peony's spec)
# A "TikTok Gifts" table, Gift | What It Throws, Windows only and shown while TikFinity is on: the gift throws that
# thing (a streak once). Only what's turned on in the menu; never stamps, the Golden Acorn, the Storm or medals.
GIFTS_ON = sys.platform == "win32"
_GIFTS_SEEN: set[str] = set()


def gift_choices() -> list[tuple]:
    """The TikTok Gift column: None, then every gift TikFinity knows or saw, by its coins (the closed box shows the
    name alone when the whole label won't fit: a price is never cut in half)."""
    from sprigcast.chat import tikfinity

    out = [("", "None")]
    for gift, coins in tikfinity.gift_choices():
        out.append((gift.lower(), tr("{gift} ({coins} coins)", gift=gift, coins=f"{coins:,}") if coins > 1
                    else tr("{gift} (1 coin)", gift=gift) if coins else gift, gift))
    return out


def throw_choices() -> list[tuple]:
    """What It Throws: every throwable, then every special."""
    return [*((i, n) for i, n, _c, _s in ITEMS), *((f"sp:{sid}", n) for sid, n, *_rest in SPECIALS)]


def gift_rows(settings: dict[str, Any]) -> dict[str, list[str]]:
    """{gift lower: [what it throws, ...]} from the table's lines "gift | item"."""
    out: dict[str, list[str]] = {}
    for line in str(settings.get("tiktok_gifts") or "").splitlines():
        parts = [p.strip() for p in line.split("|")]
        if len(parts) >= 2 and parts[0] and parts[1]:
            from sprigcast.chat import tikfinity

            out.setdefault(tikfinity.gift_key(parts[0]), []).append(parts[1])
    return out


def from_gift(event, now: float | None = None) -> str:
    """A TikTok gift (the UI thread): what it threw ("acorn", "acorn+sp:chime" for two rows), or why not ("" when no
    row names it). (Peony: never by chance, it was paid for) every row that names the gift throws, in table order."""
    if not GIFTS_ON or getattr(event, "platform", "") != "tiktok" or getattr(event, "kind", "") != "cheer":
        return ""
    if not _SETTINGS:
        return ""
    settings = {**AcornTossSource.defaults, **_SETTINGS}
    sent = str(getattr(event, "reward", "") or "").rsplit(" ×", 1)[0].strip()
    from sprigcast.chat import tikfinity

    wanted = gift_rows(settings).get(tikfinity.gift_key(sent))
    if not sent or not wanted:
        return ""
    from sprigcast import community

    if community.ignored_event(event):
        return "ignored"
    ref = str(getattr(event, "id", "") or "")
    if ref:
        if ref in _GIFTS_SEEN:
            return "seen"
        if len(_GIFTS_SEEN) > 2000:
            _GIFTS_SEEN.clear()
        _GIFTS_SEEN.add(ref)
    now = time.monotonic() if now is None else now
    if PAUSE["on"]:
        return "paused"
    if not showing():
        return "not on stream"
    on = {row[0]: row[1] for row in menu(settings, now)}
    items = [i for i in wanted if i in on and (i.startswith("sp:") or i in NAMES)]
    if not items:
        return "not on"
    name = str(getattr(event, "user", "") or "")
    if any(word in name.lower() for word in blocked_words(settings)):
        name = ""  # (Peony) a nickname with a blocked word throws with no name tag
    for item in items:
        x, y = random.uniform(0.2, 0.8), random.uniform(0.2, 0.7)  # (where it lands, as the extension's own taps)
        if item.startswith("sp:"):
            special(item[3:], x, y, name, "", now)  # (Chimeling Says without a message: a gift carries none)
        else:
            throw(item, x, y, name, now)
    log.info("acorn toss: a TikTok gift threw something")
    if settings.get("say_bits", True) and name:
        things = [_a(on[item]) for item in items]
        _tiktok_say(f"{name} threw {' and '.join(things)} with {sent}!")
    return "+".join(items)


def _tiktok_say(text: str) -> None:
    try:
        from sprigcast import chat_bot

        chat_bot.say(text, ("tiktok",))
    except Exception:  # noqa: BLE001 - a line that can't go is only a line
        log.debug("acorn toss: a TikTok line couldn't go", exc_info=True)


def _heard(event) -> None:
    try:
        from_gift(event)
    except Exception:  # noqa: BLE001
        log.debug("acorn toss: a TikTok gift couldn't be read", exc_info=True)


class _GiftsShown:
    """The steps, with TikTok Gifts before Prices for All only while TikFinity is on (Windows); the table is kept as
    saved while it's hidden."""

    def __init__(self, steps: tuple):
        self.steps = steps

    def __get__(self, obj, owner=None) -> tuple:
        try:
            from sprigcast.chat import tikfinity

            on = GIFTS_ON and tikfinity.enabled()
        except Exception:  # noqa: BLE001
            on = False
        if self.steps is None:  # (as `unshown`: the table kept, on no card)
            return () if on else ("tiktok_gifts",)
        return self.steps if on else tuple(step for step in self.steps if step[0] != "TikTok Gifts")


AcornTossSource.steps = _GiftsShown(AcornTossSource.steps)
AcornTossSource.unshown = _GiftsShown(None)


# Apps ------------------------------------------------------------------------------------------------------------


def _throw(api, data):
    if not any(s.kind == KIND for s in api.col.sources):
        raise ApiError("not_found", "Add Acorn Toss first (+ → Plugins → Acorn Toss).")
    item = str(data.get("item") or "acorn")
    if item not in NAMES and not item.startswith("my:"):
        raise ApiError("bad_request", f"item: one of {', '.join(NAMES)} (or my:<your picture's name>)")
    try:
        x, y = float(data.get("x", random.uniform(0.2, 0.8))), float(data.get("y", random.uniform(0.2, 0.7)))
    except (TypeError, ValueError):
        raise ApiError("bad_request", "x and y: 0 to 1 of the canvas") from None
    throw(item, x, y, str(data.get("name") or ""))
    return {"thrown": item}


def _special(api, data):
    """A test of any special, as a viewer's would play (nothing is paid)."""
    if not any(s.kind == KIND for s in api.col.sources):
        raise ApiError("not_found", "Add Acorn Toss first (+ → Plugins → Acorn Toss).")
    kind = str(data.get("special") or "")
    if kind not in acorn_specials.IDS:
        raise ApiError("bad_request", f"special: one of {', '.join(acorn_specials.IDS)}")
    try:
        x, y = float(data.get("x", 0.5)), float(data.get("y", 0.45))
    except (TypeError, ValueError):
        raise ApiError("bad_request", "x and y: 0 to 1 of the canvas") from None
    special(kind, x, y, str(data.get("name") or ""), str(data.get("note") or "")[:80])
    return {"played": kind}


def _clear(api, data):
    return {"wiped": wipe()}


def _state(api, data):
    """For a deck button: are throws paused, is Acorn Toss on stream, how much is on screen."""
    with _LOCK:
        n = len(THROWS) + len(PLAYING)
    return {"paused": PAUSE["on"], "onStream": showing(), "onScreen": n}


def _paused(on: bool | None):
    return lambda api, data: {"paused": pause(on)}


WIPE_HOTKEY = "acorns:wipe"
PAUSE_HOTKEY = "acorns:pause"


def _hotkeys(collection):
    if not any(s.kind == KIND for s in collection.sources):
        return []
    return [(WIPE_HOTKEY, "Acorn Toss: Wipe the Screen"), (PAUSE_HOTKEY, "Acorn Toss: Pause or Resume Throws")]


def _run_hotkey(api, hid):
    if hid == PAUSE_HOTKEY:
        return "Acorn Toss: throws are paused." if pause() else "Acorn Toss: throws are back on."
    if hid != WIPE_HOTKEY:
        return None
    n = wipe()
    return "Acorn Toss: wiped." if n else "Acorn Toss: nothing to wipe."


def _menu(api, source, add):
    if source is not None and source.kind == KIND:
        add("Wipe the Screen", lambda: _run_hotkey(api, WIPE_HOTKEY))
        add("Resume Throws" if PAUSE["on"] else "Pause Throws", lambda: _run_hotkey(api, PAUSE_HOTKEY))


register_hotkeys(_hotkeys, _run_hotkey)
register_item_menu(_menu)


register_action("acorns.throw", "Throw something at the stream with Acorn Toss.",
                {"item": "?acorn, berry, pinecone, leaves, mud (default acorn)", "x": "?0 to 1 across", "y": "?0 to 1 down"},
                _throw)
register_action("acorns.special", "Play one of Acorn Toss's specials on the stream, as a test (nothing is paid).",
                {"special": "owl, rain, tar, barrage, quake and the rest", "x": "?0 to 1 across", "y": "?0 to 1 down",
                 "name": "?who threw it", "note": "?its message, where it has one"}, _special)
register_action("acorns.clear", "Wipe every splat and sticky mess off the stream.", {}, _clear)
register_action("acorns.pause", "Pause viewers' throws and clean the screen: nothing is taken from anyone meanwhile.",
                {}, _paused(True))
register_action("acorns.resume", "Take viewers' throws again.", {}, _paused(False))
register_action("acorns.togglePause", "Pause viewers' throws, or take them again.", {}, _paused(None))
register_action("acorns.get", "Acorn Toss now: {paused, onStream, onScreen}.", {}, _state)


from sprigcast.events import EVENTS  # noqa: E402 - (TikTok gifts; the feed only sends them on Windows)

EVENTS.listen(_heard)
