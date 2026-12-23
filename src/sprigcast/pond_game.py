"""Pond Cast's rules (no Qt): the fishing spots and their fish, rods and bait bought with Leaves, what bites, the line
of casts, each viewer's Fish Book, the pond's records and timed tournaments. store/pond_cast.py draws it and reads
chat; everything here can be tested on its own.

User 2026-12-20 ("make it a bigger job along with the fishing") and 2026-12-23 (card "Bigger Pond Cast first"):
several spots, rods and bait for Leaves, a fish book, records and tournaments.
"""

from __future__ import annotations

import math
import random
from typing import Any

RARITIES = ("junk", "common", "uncommon", "rare", "epic", "legendary")
# rarity -> (weight, Leaves at usual size, colour, usual length in cm)
RARITY = {"junk": (8, 1, "#a7a39a", 26), "common": (52, 6, "#cfd8d3", 12), "uncommon": (25, 14, "#8fd16a", 20),
          "rare": (11, 30, "#6bc5f2", 30), "epic": (3.5, 70, "#b18cf2", 45), "legendary": (0.5, 200, "#f2b84b", 70)}

# (id, name, rarity, body colour, fin colour, shape: "fish" | "round" | "long" | "boot")
FISH = (
    ("boot", "Old Garden Boot", "junk", "#7a5a3c", "#57402a", "boot"),
    # Garden Pond
    ("minnow", "Moss Minnow", "common", "#8fae6a", "#5d7c45", "fish"),
    ("perch", "Petal Perch", "common", "#f5a3b8", "#d0718b", "fish"),
    ("reed", "Reed Darter", "common", "#c9c27a", "#9a944f", "long"),
    ("carp", "Sunny Carp", "uncommon", "#f2b84b", "#c98d27", "fish"),
    ("trout", "Fern Trout", "uncommon", "#6fbf8a", "#3f8f5f", "fish"),
    ("koi", "Lily Koi", "rare", "#ffffff", "#ff7a6b", "fish"),
    ("acorn", "Acorn Puffer", "rare", "#c48a52", "#8e5c2d", "round"),
    ("berry", "Berry Betta", "epic", "#e0457b", "#7b2ff2", "fish"),
    ("sloth", "Sleepy Slothfish", "legendary", "#a07850", "#6fbf8a", "round"),
    # Lantern Pond (night)
    ("pebble", "Pebble Puff", "common", "#a7a39a", "#7d796f", "round"),
    ("tetra", "Firefly Tetra", "common", "#ffe27a", "#f2b84b", "fish"),
    ("loach", "Ink Loach", "common", "#3a3f5c", "#7b86c9", "long"),
    ("bubble", "Bubble Bloater", "uncommon", "#9ad6e8", "#62a9bf", "round"),
    ("eel", "Ribbon Eel", "uncommon", "#7f7bd6", "#5550a8", "long"),
    ("glow", "Glowfin", "rare", "#b7f5d0", "#5bd69a", "fish"),
    ("ray", "Lantern Ray", "rare", "#ffb86b", "#ff7a3d", "round"),
    ("dusk", "Dusk Pike", "epic", "#5b4b8a", "#f2b84b", "long"),
    ("moon", "Moonscale", "legendary", "#e8f0ff", "#9fb4ff", "fish"),
    # Frost Hole (ice fishing)
    ("snowpuff", "Snow Puff", "common", "#eef4fb", "#b9cde0", "round"),
    ("char", "Ice Char", "common", "#9fc6e0", "#e8705a", "fish"),
    ("smelt", "Silver Smelt", "common", "#cfd6dc", "#8d99a6", "long"),
    ("frostpuff", "Frost Puffer", "uncommon", "#d9e6ff", "#7f9fd6", "round"),
    ("pinecod", "Pine Cod", "uncommon", "#7d9a86", "#4e6b58", "fish"),
    ("crystal", "Crystal Pike", "rare", "#bff0ff", "#6fd3ff", "long"),
    ("berg", "Iceberg Bass", "rare", "#e6f2f7", "#5f8fa8", "fish"),
    ("aurora", "Aurora Eel", "epic", "#7af2c8", "#b18cf2", "long"),
    ("yeti", "Yeti Carp", "legendary", "#f4f7fb", "#9fb4ff", "fish"),
    # Willow Marsh (sunset)
    ("mud", "Mud Skipper", "common", "#8a6a46", "#5e4630", "long"),
    ("padpuff", "Lily Pad Puff", "common", "#7cc47a", "#4f9a52", "round"),
    ("shiner", "Sunset Shiner", "common", "#f2a65b", "#d97a3a", "fish"),
    ("catfish", "Cattail Catfish", "uncommon", "#6e6a4a", "#a89a5c", "long"),
    ("frogfish", "Frog Fish", "uncommon", "#9bd65a", "#5a8f2d", "round"),
    ("gar", "Sunset Gar", "rare", "#f28a5b", "#f2c14b", "long"),
    ("willowkoi", "Willow Koi", "rare", "#f7e7c6", "#e06a5a", "fish"),
    ("orchid", "Orchid Angelfish", "epic", "#d98ee8", "#8a4fd6", "fish"),
    ("king", "Old Marsh King", "legendary", "#4a6b3a", "#f2b84b", "fish"),
)
FISH_BY_ID = {f[0]: f for f in FISH}

# id -> (name, the fish found there (the boot bites everywhere), how it looks)
SPOTS: dict[str, dict[str, Any]] = {
    "garden": {"name": "Garden Pond", "fish": ("minnow", "perch", "reed", "carp", "trout", "koi", "acorn", "berry",
                                                "sloth")},
    "lantern": {"name": "Lantern Pond", "fish": ("pebble", "tetra", "loach", "bubble", "eel", "glow", "ray", "dusk",
                                                  "moon")},
    "frost": {"name": "Frost Hole", "fish": ("snowpuff", "char", "smelt", "frostpuff", "pinecod", "crystal", "berg",
                                              "aurora", "yeti")},
    "marsh": {"name": "Willow Marsh", "fish": ("mud", "padpuff", "shiner", "catfish", "frogfish", "gar", "willowkoi",
                                                "orchid", "king")},
}
SPOT_IDS = tuple(SPOTS)

# id -> (name, price in Leaves, luck (rare and up bite more), size bonus, colour)
RODS = {"twig": ("Twig Rod", 0, 1.0, 0.0, "#8a5f3a"),
        "bamboo": ("Bamboo Rod", 400, 1.3, 0.05, "#c9b36a"),
        "willow": ("Willow Rod", 1500, 1.7, 0.1, "#6f8f5a"),
        "moon": ("Moon Rod", 6000, 2.3, 0.15, "#9fb4ff")}
# id -> (name, price in Leaves for one cast, {rarity: weight times}, the spot where it works twice as well, or "")
BAIT = {"worm": ("Worm", 5, {"junk": 0.4, "uncommon": 1.5}, ""),
        "bug": ("Glow Bug", 25, {"junk": 0.5, "rare": 2.0}, "lantern"),
        "honey": ("Honey Drop", 60, {"junk": 0.5, "rare": 1.3, "epic": 2.5}, "marsh"),
        "star": ("Star Crumb", 200, {"junk": 0.3, "epic": 1.5, "legendary": 4.0}, "frost")}

BITE_S = (3.0, 7.0)  # how long the bobber floats before a bite
SHOW_S = 6.0  # how long a catch stays up
MOST_WAITING = 25
RECORD_SIZE = 0.6  # a record needs at least this many times the usual size, so a first tiddler isn't "a record"


def price(base: int, settings: dict[str, Any]) -> int:
    scale = max(0, int(settings.get("price_scale", 100) or 0)) / 100
    return 0 if base <= 0 else max(1, round(base * scale))


def find(text: str, table: dict[str, tuple]) -> str:
    """A rod or bait id from what a viewer typed ("honey", "Honey Drop", "moon rod")."""
    word = " ".join(str(text or "").lower().replace("rod", " ").split())
    if not word:
        return ""
    for key, row in table.items():
        name = row[0].lower().replace(" rod", "")
        if word in (key, name) or name.startswith(word) or key.startswith(word):
            return key
    return ""


def fish_of(text: str) -> str:
    word = " ".join(str(text or "").lower().split())
    if not word:
        return ""
    for fish in FISH:
        if word in (fish[0], fish[1].lower()):
            return fish[0]
    return next((f[0] for f in FISH if word in f[1].lower()), "")


def spot_of(text: str) -> str:
    word = " ".join(str(text or "").lower().split())
    return next((k for k, s in SPOTS.items() if word and (word == k or word in s["name"].lower())), "")


def weights(spot: str, rod: str = "twig", bait: str = "") -> list[tuple[str, float]]:
    """(fish id, chance weight) for one cast at `spot` with this rod and bait. Luck lifts rare and up (uncommon by
    its square root); bait multiplies its rarities, twice as much at its own spot."""
    luck = RODS.get(rod, RODS["twig"])[2]
    lift = {"junk": 1.0, "common": 1.0, "uncommon": math.sqrt(luck), "rare": luck, "epic": luck, "legendary": luck}
    if bait in BAIT:
        _name, _price, times, home = BAIT[bait]
        for rarity, k in times.items():
            lift[rarity] *= (k if home != spot else (k * 2 if k >= 1 else k / 2))
    ids = ("boot",) + tuple(SPOTS.get(spot, SPOTS["garden"])["fish"])
    count = {r: sum(1 for f in ids if FISH_BY_ID[f][2] == r) for r in RARITIES}
    return [(f, RARITY[FISH_BY_ID[f][2]][0] * lift[FISH_BY_ID[f][2]] / count[FISH_BY_ID[f][2]]) for f in ids]


def catch(rng: random.Random, spot: str = "garden", rod: str = "twig", bait: str = "") -> dict:
    """What bites: a fish (by rarity weight), its size (times its usual), its length and its Leaves."""
    table = weights(spot, rod, bait)
    fish = FISH_BY_ID[rng.choices([f for f, _w in table], [w for _f, w in table])[0]]
    bonus = RODS.get(rod, RODS["twig"])[3]
    size = round(min(1.6, rng.uniform(0.6, 1.4) + bonus * rng.random()), 2)
    _weight, leaves, _color, cm = RARITY[fish[2]]
    return {"id": fish[0], "name": fish[1], "rarity": fish[2], "size": size, "spot": spot,
            "leaves": max(1, round(leaves * size)), "cm": max(1, round(cm * size))}


def an(name: str) -> str:
    return f"{'an' if name[:1].upper() in 'AEIOU' else 'a'} {name}"


class Tournament:
    """A timed contest: each viewer's biggest catch (cm) or all they catch added up; prizes for the top places."""

    def __init__(self, until: float, score: str = "biggest", prizes: tuple[int, ...] = (300, 150, 75)):
        self.until, self.score, self.prizes = until, score, tuple(prizes)
        self.rows: dict[str, dict] = {}  # key -> {"name", "place", "points", "fish"}

    def add(self, key: str, name: str, place: str, caught: dict) -> bool:
        """True when this catch moved the viewer up."""
        if caught["rarity"] == "junk":
            return False
        row = self.rows.setdefault(key, {"name": name, "place": place, "points": 0, "fish": ""})
        if self.score == "total":
            row["points"] += caught["cm"]
            row["fish"] = caught["name"]
            return True
        if caught["cm"] > row["points"]:
            row.update(points=caught["cm"], fish=caught["name"])
            return True
        return False

    def standings(self) -> list[tuple[str, dict]]:
        return sorted(self.rows.items(), key=lambda kv: -kv[1]["points"])

    def left(self, now: float) -> float:
        return max(0.0, self.until - now)


class Pond:
    """The line of casts, the one on the pond now, the spot, the tournament."""

    def __init__(self, rng: random.Random | None = None):
        self.rng = rng or random.Random()
        self.line: list[dict] = []  # waiting casts: {"key", "name", "place", "bait"}
        self.now: dict | None = None  # on the pond: {..., "rod", "bait", "bite_at", "caught"?, "until"?}
        self.waits: dict[str, float] = {}
        self.paused = False
        self.spot = "garden"
        self.tournament: Tournament | None = None
        self.version = 0

    def cast(self, key: str, name: str, place: str, now: float, settings: dict[str, Any], bait: str = "") -> str:
        """"cast", "waiting" (in the line already or too soon) or "full"."""
        if self.waits.get(key, 0.0) > now or any(c["key"] == key for c in self.line) or \
                (self.now is not None and self.now["key"] == key):
            return "waiting"
        if len(self.line) >= MOST_WAITING:
            return "full"
        self.line.append({"key": key, "name": name, "place": place, "bait": bait})
        wait = settings.get("tournament_wait_s", 20) if self.tournament else settings.get("cast_wait_s", 60)
        self.waits[key] = now + max(0, int(wait or 0))
        self.version += 1
        return "cast"

    def next_cast(self, now: float, gear) -> dict | None:
        """Put the next waiting cast on the pond; `gear(cast)` -> (rod, bait it could pay for)."""
        if self.paused or self.now is not None or not self.line:
            return None
        cast = self.line.pop(0)
        rod, bait = gear(cast)
        self.now = {**cast, "rod": rod, "bait": bait, "bite_at": now + self.rng.uniform(*BITE_S)}
        self.version += 1
        return self.now

    def tick(self, now: float) -> dict | None:
        """The catch that landed now (to be given), if any."""
        if self.paused:
            return None
        cast = self.now
        if cast is None:
            return None
        if "caught" not in cast and now >= cast["bite_at"]:
            cast["caught"] = catch(self.rng, self.spot, cast.get("rod", "twig"), cast.get("bait", ""))
            cast["until"] = now + SHOW_S
            self.version += 1
            return cast
        if "caught" in cast and now >= cast["until"]:
            self.now = None
            self.version += 1
        return None

    def move(self, spot: str) -> bool:
        if spot not in SPOTS or spot == self.spot:
            return False
        self.spot = spot
        self.version += 1
        return True


def next_spot(spot: str) -> str:
    i = SPOT_IDS.index(spot) if spot in SPOT_IDS else -1
    return SPOT_IDS[(i + 1) % len(SPOT_IDS)]


def prizes_of(text: str) -> tuple[int, ...]:
    out = []
    for part in str(text or "").replace(";", ",").split(","):
        part = part.strip().replace(" ", "")
        if part.isdigit():
            out.append(int(part))
    return tuple(out[:5]) or (300, 150, 75)


class Gear:
    """Each viewer's rods and the one in hand: {key: {"rod": id, "rods": [ids]}} (kept in the board's extra)."""

    def __init__(self, data: dict):
        self.data = data

    def rod(self, key: str) -> str:
        rod = (self.data.get(key) or {}).get("rod", "twig")
        return rod if rod in RODS else "twig"

    def owns(self, key: str, rod: str) -> bool:
        return rod == "twig" or rod in (self.data.get(key) or {}).get("rods", [])

    def give(self, key: str, rod: str) -> None:
        mine = self.data.setdefault(key, {"rod": "twig", "rods": []})
        if rod not in mine["rods"] and rod != "twig":
            mine["rods"].append(rod)
        mine["rod"] = rod

    def hold(self, key: str, rod: str) -> bool:
        if not self.owns(key, rod):
            return False
        self.data.setdefault(key, {"rod": "twig", "rods": []})["rod"] = rod
        return True


class Book:
    """Each viewer's Fish Book ({key: {fish id: biggest cm}}), finished pages ({key: [spot ids]}) and the pond's
    records ({fish id: {"cm", "name", "key"}})."""

    def __init__(self, books: dict, pages: dict, records: dict):
        self.books, self.pages, self.records = books, pages, records

    def add(self, key: str, name: str, caught: dict) -> dict:
        """Write a catch down: {"new": first of its kind, "record": beat the pond's record, "page": a spot's page
        it finished (or "")}."""
        fish, cm = caught["id"], caught["cm"]
        mine = self.books.setdefault(key, {})
        new = fish not in mine and fish != "boot"
        mine[fish] = max(cm, int(mine.get(fish, 0)))
        out = {"new": new, "record": False, "page": ""}
        best = self.records.get(fish)
        usual = RARITY[FISH_BY_ID[fish][2]][3]
        if fish != "boot" and cm >= usual * RECORD_SIZE and (best is None or cm > int(best.get("cm", 0))):
            self.records[fish] = {"cm": cm, "name": name, "key": key}
            out["record"] = best is not None  # the very first catch of a kind sets it without a fanfare
        spot = caught.get("spot", "")
        done = self.pages.setdefault(key, [])
        if new and spot in SPOTS and spot not in done and all(f in mine for f in SPOTS[spot]["fish"]):
            done.append(spot)
            out["page"] = spot
        return out

    def found(self, key: str, spot: str = "") -> int:
        mine = self.books.get(key) or {}
        pool = SPOTS[spot]["fish"] if spot in SPOTS else [f[0] for f in FISH if f[0] != "boot"]
        return sum(1 for f in pool if f in mine)

    @staticmethod
    def total(spot: str = "") -> int:
        return len(SPOTS[spot]["fish"]) if spot in SPOTS else len(FISH) - 1
