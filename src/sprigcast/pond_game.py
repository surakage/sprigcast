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

from sprigcast import pond_fish

RARITIES = ("junk", "treasure", "common", "uncommon", "rare", "epic", "legendary")
# rarity -> (weight, Leaves at usual size, colour, usual length in cm); a curio's Leaves are its own
RARITY = {"junk": (7, 1, "#a7a39a", 26), "treasure": (2.2, 40, "#f2d16b", 20), "common": (50, 6, "#cfd8d3", 12),
          "uncommon": (25, 14, "#8fd16a", 20), "rare": (11, 30, "#6bc5f2", 30), "epic": (3.5, 70, "#b18cf2", 45),
          "legendary": (0.5, 200, "#f2b84b", 70)}

ROWS = pond_fish.fish_rows() + pond_fish.real_rows() + pond_fish.curio_rows()
pond_fish.tag_weather(ROWS)
WEATHERS, WEATHER_NAMES = pond_fish.WEATHERS, pond_fish.WEATHER_NAMES
# (id, name, rarity, body colour, fin colour, shape) as the card draws them
FISH = tuple((r["id"], r["name"], r["rarity"], r["body"], r["fin"], r["shape"]) for r in ROWS)
FISH_BY_ID = {f[0]: f for f in FISH}
ROW_BY_ID = {r["id"]: r for r in ROWS}
SEASONS, TIMES = pond_fish.SEASONS, pond_fish.TIMES

SPOTS: dict[str, dict[str, Any]] = {
    "garden": {"name": "Garden Pond"}, "marsh": {"name": "Willow Marsh"},
    "lantern": {"name": "Lantern Pond"}, "pine": {"name": "Pine Lake"}, "cove": {"name": "Seaside Cove"}}
for _sid, _spot in SPOTS.items():
    _spot["fish"] = tuple(r["id"] for r in ROWS if r["spot"] == _sid and not r["curio"])
SEA = pond_fish.SEA
EVERYWHERE = tuple(r["id"] for r in ROWS if r["spot"] == "*" and not r["curio"])
CURIOS = tuple(r["id"] for r in ROWS if r["curio"])
SPOT_IDS = tuple(SPOTS)
KINDS = tuple(dict.fromkeys(r.get("kind", r["id"]) for r in ROWS if not r["curio"]))  # each fish once
FISH_COUNT = len(KINDS)
REAL_COUNT = sum(1 for k in dict.fromkeys(r["kind"] for r in ROWS if r.get("real")))


def kind_of(fish_id: str) -> str:
    """A fish's kind: a real fish found at two spots is one kind (its ids differ by "@spot")."""
    return fish_id.split("@")[0]


# How heavy a creature is for its size (cm: a crab's or ray's width, a squid's or octopus's whole reach), in place of
# a fish's body depth; a few kinds of their own where length alone would be far off (a giant squid is mostly arms).
HEFT = {"crab": 2.5, "hermit": 1.5, "kingcrab": 6.0, "lobster": 0.9, "spiny": 0.9, "crayfish": 0.9, "shrimp": 0.2,
        "mantis": 0.4, "clam": 3.0, "oyster": 2.0, "scallop": 3.0, "mussel": 2.0, "conch": 2.5, "snail": 4.0,
        "nautilus": 3.0, "sanddollar": 0.8, "starfish": 0.5, "ray": 0.3, "eagleray": 0.3, "manta": 0.3, "shark": 0.16,
        "hammerhead": 0.14, "whaleshark": 0.2, "squid": 0.06, "cuttlefish": 0.4, "octopus": 0.25}
HEFT_KIND = {"giant-squid": 0.0045, "whale-shark": 0.45, "giant-pacific-octopus": 0.009}


def kilos(row: dict, cm: float) -> float:
    """Its weight from its length and how deep its body is (a sunfish is heavy for its length, an eel light)."""
    from sprigcast import pond_art

    form = row.get("form") or ""
    depth = HEFT_KIND.get(row.get("kind", ""), HEFT.get(form)) or \
        pond_art.FORMS.get(form, {}).get("depth", 0.3 if row.get("shape") != "long" else 0.12)
    return round(0.000045 * depth * cm ** 3, 2 if cm < 40 else 1)


def season_of(month: int, south: bool = False) -> str:
    """Winter Dec-Feb, spring Mar-May, summer Jun-Aug, fall Sep-Nov (flipped south of the equator)."""
    season = SEASONS[(month % 12) // 3]
    return SEASONS[(SEASONS.index(season) + 2) % 4] if south else season


def time_of(hour: int, day_from: int = 6, night_from: int = 19) -> str:
    return "day" if day_from <= hour < night_from else "night"


OWN_IDS: list[str] = []  # the streamer's own catches (a picture folder), added by set_own()


def set_own(pictures: list[tuple[str, str, str]]) -> None:
    """The streamer's own catches: (id, name, rarity) from their pictures, catchable at every spot and time."""
    for old in OWN_IDS:
        FISH_BY_ID.pop(old, None)
        ROW_BY_ID.pop(old, None)
    OWN_IDS.clear()
    for fish_id, name, rarity in pictures:
        row = {"id": fish_id, "name": name, "rarity": rarity, "shape": "own", "color": "", "body": "#ffffff",
               "fin": "#ffffff", "spot": "*", "seasons": SEASONS, "times": TIMES, "weather": WEATHERS,
               "curio": False, "own": True}
        ROW_BY_ID[fish_id] = row
        FISH_BY_ID[fish_id] = (fish_id, name, rarity, "#ffffff", "#ffffff", "own")
        OWN_IDS.append(fish_id)


def pool(spot: str, season: str, time: str, weather: str = "") -> tuple[str, ...]:
    """Everything that can bite at this spot, season and time of day, in this weather (in any, when none is given).
    At the sea only its own creatures (and the curios) bite: the pond fish that swim everywhere stay in fresh water."""
    return tuple(r["id"] for r in ROWS if (r["spot"] == spot or (r["spot"] == "*" and (spot != SEA or r["curio"])))
                 and season in r["seasons"] and time in r["times"] and (not weather or weather in r["weather"]))


def weather_words(row: dict) -> str:
    """ "rain, storms or snow" for a fish tied to its weather, "" for one that bites in any."""
    likes = row.get("weather", WEATHERS)
    if len(likes) >= len(WEATHERS):
        return ""
    names = [WEATHER_NAMES[w] for w in likes]
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " or " + names[-1]


# id -> (name, price in Leaves, luck (rare and up bite more), size bonus, colour)
RODS = {"twig": ("Twig Rod", 0, 1.0, 0.0, "#8a5f3a"),
        "bamboo": ("Bamboo Rod", 400, 1.3, 0.05, "#c9b36a"),
        "willow": ("Willow Rod", 1500, 1.7, 0.1, "#6f8f5a"),
        "moon": ("Moon Rod", 6000, 2.3, 0.15, "#9fb4ff")}
# id -> (name, price in Leaves for one, {rarity: weight times}, the spot where it works twice as well, or "")
# Bait is owned and used up, one a cast (user 2026-12-26: "add bait to the shop to buy for fishing, they get regular
# bait when they talk in chat for the day as a reward but then eventually will need to buy, and bait helps with
# catch, and they type of fish it catches as well"). A Worm is the regular bait, given for chatting.
BAIT = {"worm": ("Worm", 5, {"junk": 0.4, "uncommon": 1.5}, ""),
        "dough": ("Dough Ball", 15, {"junk": 0.5, "uncommon": 1.3, "rare": 1.3}, "garden"),
        "bug": ("Glow Bug", 25, {"junk": 0.5, "rare": 2.0}, "lantern"),
        "shrimp": ("Shrimp Bit", 40, {"junk": 0.5, "rare": 1.6, "epic": 1.4}, "cove"),
        "honey": ("Honey Drop", 60, {"junk": 0.5, "rare": 1.3, "epic": 2.5}, "marsh"),
        "star": ("Star Crumb", 200, {"junk": 0.3, "epic": 1.5, "legendary": 4.0}, "pine")}
REGULAR_BAIT = "worm"
# What each bait draws: {type of creature (type_of): times as likely}, on top of its rarities.
BAIT_DRAWS = {"worm": {"fish": 1.25},
              "dough": {"crustacean": 4.0, "shellfish": 4.0},
              "bug": {"fish": 1.5},
              "shrimp": {"shark": 3.0, "ray": 3.0, "squid": 3.0},
              "honey": {"fish": 1.25, "ray": 1.5},
              "star": {}}
BAIT_QUICK = 0.8  # times the wait for a bite with any bait on the hook
BAIT_MOST = 99  # of one bait in a viewer's bag (kept in their Pouch: store/pond_cast.py)


# What each bait is good for, in a few words (the shop, the Twitch extension's Bait row: 60 letters at most).
BAIT_SAYS = {"worm": "fewer boots, more uncommon fish",
             "dough": "crabs and shells; best at Garden Pond",
             "bug": "rare fish; best at Lantern Pond",
             "shrimp": "sharks, rays and squid; best at Seaside Cove",
             "honey": "epic fish and rays; best at Willow Marsh",
             "star": "legendary fish; best at Pine Lake"}

BITE_S = (3.0, 7.0)  # how long the bobber floats before a bite
SHOW_S = 7.0  # how long a catch stays up
CAST_S = 1.2  # the bobber's flight out to the water, drawn before the wait for a bite starts
LEAP_S = 1.0  # a bite with no fight: the "!" and the strike before the fish comes up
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


def weights(spot: str, rod: str = "twig", bait: str = "", season: str = "summer",
            time: str = "day", boost: dict[str, float] | None = None, weather: str = "") -> list[tuple[str, float]]:
    """(id, chance weight) for one cast here and now with this rod and bait. Luck lifts rare and up (uncommon by
    its square root); bait multiplies its rarities, twice as much at its own spot."""
    luck = RODS.get(rod, RODS["twig"])[2]
    lift = {r: 1.0 for r in RARITIES}
    lift.update(uncommon=math.sqrt(luck), rare=luck, epic=luck, legendary=luck, treasure=math.sqrt(luck))
    if bait in BAIT:
        _name, _price, times, home = BAIT[bait]
        for rarity, k in times.items():
            lift[rarity] *= (k if home != spot else (k * 2 if k >= 1 else k / 2))
    for rarity, k in (boost or {}).items():  # Rare Boost, a feeding frenzy, the weather
        lift[rarity] = lift.get(rarity, 1.0) * k
    ids = pool(spot if spot in SPOTS else "garden", season, time, weather) + tuple(OWN_IDS)
    count = {r: sum(1 for f in ids if FISH_BY_ID[f][2] == r) for r in RARITIES}
    draws = BAIT_DRAWS.get(bait) or {}

    def draw(fish_id: str) -> float:  # the bait's own creatures come up more
        row = ROW_BY_ID.get(fish_id) or {}
        return 1.0 if not draws or row.get("curio") else draws.get(row.get("group") or "fish", 1.0)

    return [(f, RARITY[FISH_BY_ID[f][2]][0] * lift[FISH_BY_ID[f][2]] / count[FISH_BY_ID[f][2]] * draw(f)) for f in ids]


def catch(rng: random.Random, spot: str = "garden", rod: str = "twig", bait: str = "", season: str = "summer",
          time: str = "day", boost: dict[str, float] | None = None, weather: str = "") -> dict:
    """What bites: a fish or curio (by rarity weight), its size (times its usual), its length and its Leaves."""
    table = weights(spot, rod, bait, season, time, boost, weather)
    row = ROW_BY_ID[rng.choices([f for f, _w in table], [w for _f, w in table])[0]]
    bonus = RODS.get(rod, RODS["twig"])[3]
    size = round(min(1.6, rng.uniform(0.6, 1.4) + bonus * rng.random()), 2)
    _weight, leaves, _color, cm = RARITY[row["rarity"]]
    if row["curio"]:
        leaves, size = row["leaves"], 1.0
    length = cm * size
    if row.get("cm"):  # a real fish: somewhere in its own range, bigger with a bigger roll
        low, high = row["cm"]
        length = low + (high - low) * max(0.0, min(1.0, (size - 0.6) / 0.9))
    out = {"id": row["id"], "name": row["name"], "rarity": row["rarity"], "size": size, "spot": spot,
           "season": season, "time": time, "weather": weather, "curio": row["curio"],
           "leaves": max(1, round(leaves * size)), "cm": max(1, round(length))}
    if not row["curio"]:
        out["kg"] = kilos(row, out["cm"])
        out["stars"] = 3 if size >= 1.25 else 2 if size >= 0.95 else 1
    return out


def monster_of(spot: str, season: str = "summer", time: str = "day") -> dict:
    """The Pond Monster here: the spot's biggest legendary fish, MONSTER_SIZE times its usual length."""
    ids = [f for f in pool(spot if spot in SPOTS else "garden", season, time) if FISH_BY_ID[f][2] == "legendary"
           and not ROW_BY_ID[f]["curio"]] or [f for f in FISH_BY_ID if FISH_BY_ID[f][2] == "legendary"]
    row = ROW_BY_ID[max(ids, key=lambda f: (ROW_BY_ID[f].get("cm") or (0, RARITY["legendary"][3]))[1])]
    # (a real fish is past its record by half; one of ours, small on paper, is MONSTER_SIZE times its usual)
    cm = max(1, round(row["cm"][1] * 1.5 if row.get("cm") else RARITY["legendary"][3] * MONSTER_SIZE))
    return {"id": row["id"], "name": f"Monster {row['name']}", "rarity": "legendary", "size": MONSTER_SIZE,
            "spot": spot, "season": season, "time": time, "weather": "", "curio": False, "leaves": 0, "cm": cm,
            "kg": kilos(row, cm), "stars": 3, "monster": True}


# Fights (user 2026-12-23 "ability to break the line, lose the fish, but make it work as a streaming game"). Chat
# runs seconds behind the stream, so nothing here asks for timing: a hooked fish needs this many !reel pulls (anyone
# in chat, each viewer once a second) before Time to Land It runs out, or it gets away. The line can snap at a moment set
# when the fish bites, more often for big fish and less with a better rod; reeling never makes it snap.
REELS = {"junk": 0, "treasure": 0, "common": 0, "uncommon": 2, "rare": 4, "epic": 7, "legendary": 10}
SNAP = {"junk": 0.0, "treasure": 0.0, "common": 0.02, "uncommon": 0.05, "rare": 0.1, "epic": 0.16,
        "legendary": 0.22}
ROD_HOLD = {"twig": 1.0, "bamboo": 0.8, "willow": 0.6, "moon": 0.4}  # times the snap chance
FIGHT_S = {"junk": 0, "treasure": 0, "common": 0, "uncommon": 10, "rare": 12, "epic": 15, "legendary": 18}


# A fish on the line pulls back all the time and the rod pulls a little on its own (a better rod, more), so chat has
# to keep reeling, and a small stream with a good rod still lands its big ones. Pulls a second, by rarity and rod.
FISH_PULL = {"uncommon": 0.05, "rare": 0.08, "epic": 0.12, "legendary": 0.16}
ROD_PULL = {"twig": 0.0, "bamboo": 0.06, "willow": 0.12, "moon": 0.2}
# The Pond Monster (a viewer's Bits in the Twitch extension call it up for the whole chat): the biggest legendary of
# the spot, far past its record size. Everyone types !reel, the caller too; nobody keeps it, every helper is paid.
MONSTER_KEY = "pond:monster"
MONSTER_REELS = 20
MONSTER_S = 40.0
MONSTER_PULL = 0.15
MONSTER_BITE_S = 2.5
MONSTER_SIZE = 3.0  # times the usual length of its kind
PARTNER_PULL = 0.04  # a Brook partner on the rod reels a little as well: about a bamboo rod's worth less


class Fight:
    """A fish worth a fight: everyone but the angler types !reel (each once a second). Pulls so far, plus the rod's,
    less the fish's, must reach `need` before the time runs out; a line can snap at a moment picked at the bite."""

    def __init__(self, caught: dict, rod: str, now: float, rng: random.Random, settings: dict[str, Any],
                 angler: str = "", ease: float = 0.0):
        rarity = caught["rarity"]
        scale = max(0, int(settings.get("fight_reels", 100) or 0)) / 100
        monster = bool(caught.get("monster"))  # the Pond Monster: the whole chat reels, the line never snaps
        self.need = round((MONSTER_REELS if monster else REELS.get(rarity, 0)) * scale)
        self.length = (MONSTER_S if monster else FIGHT_S.get(rarity, 0)) * max(0.5, float(settings.get("fight_time", 100) or 100) / 100)
        self.start = now
        self.until = now + self.length
        self.reels = 0
        self.angler = angler  # the one who cast can't help: the others reel it in for them
        self.ease = max(0.0, float(ease))  # pulls a second the angler's partner adds (a Brook partner: PARTNER_PULL)
        self.pull = (MONSTER_PULL if monster else FISH_PULL.get(rarity, 0.0) - ROD_PULL.get(rod, 0.0) - self.ease) * scale
        self.helpers: dict[str, float] = {}  # key -> when they last counted
        self.names: list[str] = []
        self.named: dict[str, str] = {}  # key -> shown name
        self.pulls: dict[str, int] = {}  # key -> how many of the pulls were theirs (their share)
        chance = 0.0 if monster else SNAP.get(rarity, 0.0) * ROD_HOLD.get(rod, 1.0) * (1.0 if settings.get("snaps", True) else 0.0)
        self.snap_at = now + rng.uniform(0.25, 0.85) * self.length if rng.random() < chance else None

    def reel(self, key: str, name: str, now: float) -> bool:
        if key == self.angler or now - self.helpers.get(key, -99.0) < 1.0:
            return False
        self.helpers[key] = now
        self.named[key] = name
        self.pulls[key] = self.pulls.get(key, 0) + 1
        if name not in self.names:
            self.names.append(name)
        self.reels += 1
        return True

    def progress(self, now: float) -> float:
        """How far in the fish is, in pulls (0 .. need)."""
        return max(0.0, min(float(self.need), self.reels - self.pull * max(0.0, min(now, self.until) - self.start)))

    def state(self, now: float) -> str:
        """"fighting", "landed", "snapped" or "away"."""
        done = self.progress(now) >= self.need
        if self.snap_at is not None and now >= self.snap_at and not done:
            return "snapped"
        if done:
            return "landed"
        if now >= self.until:
            return "away"
        return "fighting"


def an(name: str) -> str:
    return f"{'an' if name[:1].upper() in 'AEIOU' else 'a'} {name}"


# How a tournament is scored, after how real ones are (user 2026-12-24: "research how fishing competitions are and the
# way they grade fishes by size, weight, lenght"):
#   biggest  a big-fish derby: each angler's one longest fish
#   limit    a five-fish limit, as in bass tournaments: the weight of each angler's five heaviest fish; a sixth fish
#            only counts by replacing a lighter one ("culling")
#   length   catch, photo, release, as in kayak tournaments: the length of each angler's five longest fish
#   weight   catch, weigh, release: every fish over the scorable weight counts, added up
#   slam     most different kinds (a "slam"); the same kind twice counts once
#   total    every fish's length added up (the first way Pond Cast had)
# Curios never score. Level scores go to whoever got there first, as at a real weigh-in. The heaviest single fish of
# the contest is its Big Fish, with a prize of its own.
SCORING = {"biggest": ("Big Fish", "longest fish", "cm"), "limit": ("Five-Fish Limit", "five heaviest fish", "kg"),
           "length": ("Catch and Release", "five longest fish", "cm"), "weight": ("Every Fish Counts", "all weight added up", "kg"),
           "slam": ("Slam", "most kinds of fish", "kinds"), "total": ("Total Length", "all lengths added up", "cm")}
LIMIT = 5  # fish in a limit
SCORABLE_KG = 0.1  # "Every Fish Counts": a fish lighter than this is let go unscored


def points_text(points: float, score: str) -> str:
    unit = SCORING.get(score, SCORING["biggest"])[2]
    if unit == "kg":
        return f"{points:.2f} kg" if points < 10 else f"{points:.1f} kg"
    return f"{int(points)} {unit if points != 1 or unit != 'kinds' else 'kind'}"


class Tournament:
    """A timed contest, scored one of the ways in SCORING; prizes for the top places and one for the Big Fish."""

    def __init__(self, until: float, score: str = "biggest", prizes: tuple[int, ...] = (300, 150, 75)):
        self.until, self.score, self.prizes = until, score if score in SCORING else "biggest", tuple(prizes)
        self.rows: dict[str, dict] = {}  # key -> {"name", "place", "points", "fish", "bag", "kinds", "at"}
        self.big: dict | None = None  # the heaviest fish so far: {"key", "name", "fish", "kg", "cm"}
        self.count = 0  # catches so far: who reached a score first

    def add(self, key: str, name: str, place: str, caught: dict) -> bool:
        """True when this catch moved the viewer's score up."""
        if caught["rarity"] == "junk" or caught.get("curio"):
            return False
        self.count += 1
        row = self.rows.setdefault(key, {"name": name, "place": place, "points": 0, "fish": "", "bag": [], "kinds": [],
                                         "at": self.count})
        kg, cm = float(caught.get("kg") or 0.0), int(caught["cm"])
        if self.big is None or kg > self.big["kg"]:
            self.big = {"key": key, "name": name, "place": place, "fish": caught["name"], "kg": kg, "cm": cm}
        before = row["points"]
        if self.score == "total":
            row["points"] += cm
        elif self.score == "weight":
            if kg >= SCORABLE_KG:
                row["points"] = round(row["points"] + kg, 2)
        elif self.score == "slam":
            kind = kind_of(caught["id"]) or caught["id"]
            if kind not in row["kinds"]:
                row["kinds"].append(kind)
            row["points"] = len(row["kinds"])
        elif self.score in ("limit", "length"):
            row["bag"] = sorted([*row["bag"], kg if self.score == "limit" else cm], reverse=True)[:LIMIT]
            row["points"] = round(sum(row["bag"]), 2)
        elif cm > row["points"]:
            row["points"] = cm
        if row["points"] > before:
            row.update(fish=caught["name"], at=self.count)
            return True
        return False

    def standings(self) -> list[tuple[str, dict]]:
        return sorted(self.rows.items(), key=lambda kv: (-kv[1]["points"], kv[1]["at"]))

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
        self.season, self.time = "summer", "day"
        self.weather = ""  # "" = any weather's fish (the card sets it: "clear", "wind", "rain", "fog", "storm", "snow")
        self.tournament: Tournament | None = None
        self.boost: dict[str, float] = {}  # rarity -> times as likely (Rare Boost, frenzy, weather)
        self.quick = 1.0  # times the wait for a bite (rain and frenzies: sooner)
        self.version = 0

    def cast(self, key: str, name: str, place: str, now: float, settings: dict[str, Any], bait: str = "",
             paid: bool = False) -> str:
        """"cast", "waiting" (in the line already or too soon) or "full". A paid cast (channel points, Bits, a sub)
        always joins the line, even beside the viewer's own."""
        if not paid and (self.waits.get(key, 0.0) > now or any(c["key"] == key for c in self.line) or
                         (self.now is not None and self.now["key"] == key)):
            return "waiting"
        if len(self.line) >= MOST_WAITING:
            return "full"
        self.line.append({"key": key, "name": name, "place": place, "bait": bait, "paid": paid})
        if paid:
            self.version += 1
            return "cast"
        wait = settings.get("tournament_wait_s", 20) if self.tournament else settings.get("cast_wait_s", 60)
        self.waits[key] = now + max(0, int(wait or 0))
        self.version += 1
        return "cast"

    def next_cast(self, now: float, gear) -> dict | None:
        """Put the next waiting cast on the pond; `gear(cast)` -> (rod, bait it could pay for)."""
        if self.paused or self.now is not None or not self.line:
            return None
        cast = self.line.pop(0)
        if cast.get("monster"):
            self.now = {**cast, "rod": "moon", "bait": "", "start": now, "bite_at": now + CAST_S + MONSTER_BITE_S}
            self.version += 1
            return self.now
        rod, bait = gear(cast)
        self.now = {**cast, "rod": rod, "bait": bait, "start": now,
                    "bite_at": now + CAST_S + self.rng.uniform(*BITE_S) * self.quick * (BAIT_QUICK if bait else 1.0)}
        self.version += 1
        return self.now

    def tick(self, now: float, settings: dict[str, Any] | None = None) -> dict | None:
        """The cast whose ending happened now, if any: landed ("caught", to be given) or "lost" ("snapped"/"away").
        A cast that hooks a fish worth a fight gets "hooked" (the catch, not shown yet) and a Fight first."""
        if self.paused:
            return None
        cast = self.now
        if cast is None:
            return None
        settings = settings or {}
        if "hooked" not in cast and now >= cast["bite_at"]:
            cast["hooked"] = monster_of(self.spot, self.season, self.time) if cast.get("monster") else \
                catch(self.rng, self.spot, cast.get("rod", "twig"), cast.get("bait", ""), self.season,
                      self.time, self.boost, self.weather)
            self.version += 1
            cast["hooked_at"] = now
            fight = Fight(cast["hooked"], cast.get("rod", "twig"), now, self.rng, settings, cast["key"],
                          float(cast.get("ease", 0.0) or 0.0)) if settings.get("fights", True) else None
            if fight is not None and (fight.need > 0 or fight.snap_at is not None):
                cast["fight"] = fight
                return cast  # hooked: the fight starts (no "caught" or "lost" yet)
            return self._land(cast, now)
        fight = cast.get("fight")
        if fight is not None and "until" not in cast:
            state = fight.state(now)
            if state == "landed":
                return self._land(cast, now)
            if state in ("snapped", "away"):
                cast["lost"] = state
                cast["lost_at"] = now
                cast["until"] = now + SHOW_S
                self.version += 1
                return cast
            return None
        if "until" in cast and now >= cast["until"]:
            self.now = None
            self.version += 1
        return None

    def _land(self, cast: dict, now: float) -> dict:
        cast["caught"] = cast["hooked"]
        cast["landed_at"] = now
        cast["until"] = now + SHOW_S + (LEAP_S if "fight" not in cast else 0.0)
        self.version += 1
        return cast

    def monster(self, name: str, place: str, now: float) -> bool:
        """The Pond Monster surfaces next (ahead of the line), called up by `name`. False while one is about."""
        if (self.now or {}).get("monster") or any(c.get("monster") for c in self.line):
            return False
        self.line.insert(0, {"key": MONSTER_KEY, "name": "Everyone", "place": place, "bait": "", "paid": True,
                             "monster": True, "by": name})
        self.version += 1
        return True

    def reel(self, key: str, name: str, now: float) -> bool:
        """A !reel from chat for the fish on the line now (anyone can help, each once a second)."""
        cast = self.now
        fight = (cast or {}).get("fight")
        if fight is None or "until" in cast or self.paused:
            return False
        if fight.reel(key, name, now):
            self.version += 1
            return True
        return False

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
        row = ROW_BY_ID[fish]
        new = fish not in mine and row["rarity"] != "junk"
        mine[fish] = max(cm, int(mine.get(fish, 0)))
        out = {"new": new, "record": False, "page": ""}
        kind = kind_of(fish)
        best = self.records.get(kind)
        usual = sum(row["cm"]) / 2 if row.get("cm") else RARITY[FISH_BY_ID[fish][2]][3]
        if not row["curio"] and cm >= usual * RECORD_SIZE and (best is None or cm > int(best.get("cm", 0))):
            self.records[kind] = {"cm": cm, "name": name, "key": key}
            out["record"] = best is not None  # the very first catch of a kind sets it without a fanfare
        spot = caught.get("spot", "")
        done = self.pages.setdefault(key, [])
        if new and spot in SPOTS and spot not in done and all(f in mine for f in SPOTS[spot]["fish"]):
            done.append(spot)
            out["page"] = spot
        return out

    def found(self, key: str, spot: str = "") -> int:
        mine = self.books.get(key) or {}
        if spot in SPOTS:
            return sum(1 for f in SPOTS[spot]["fish"] if f in mine)
        return len({kind_of(f) for f in mine if f in ROW_BY_ID and not ROW_BY_ID[f]["curio"]})

    def curios(self, key: str) -> int:
        mine = self.books.get(key) or {}
        return sum(1 for f in CURIOS if f in mine)

    @staticmethod
    def total(spot: str = "") -> int:
        return len(SPOTS[spot]["fish"]) if spot in SPOTS else FISH_COUNT


# The Fishing Book: every viewer's catches with their details, the size boards made from them, and what each viewer
# earned by reeling for others.
TYPES = {"fish": "Fish", "shark": "Sharks", "ray": "Rays", "crustacean": "Crustaceans", "shellfish": "Shellfish",
         "squid": "Squid and Octopus"}
TYPE_WORDS = {"fish": "fish", "fishes": "fish", "shark": "shark", "sharks": "shark", "ray": "ray", "rays": "ray",
              "stingrays": "ray", "crustacean": "crustacean", "crustaceans": "crustacean", "crabs": "crustacean",
              "shellfish": "shellfish", "shells": "shellfish", "squid": "squid", "squids": "squid",
              "octopus": "squid", "octopuses": "squid"}


# The Fish Dex: every kind of fish has a number, in the order of KINDS. The numbers are what viewers see ("No. 164")
# and what the Twitch extension's Dex page is sent, so they must never move: a new fish goes at the END of its table
# (pond_fish.TABLE for ours, REAL for real ones, which come after) -- tests/test_stream_games.py pins the order.
DEX = {kind: n for n, kind in enumerate(KINDS, 1)}
# How a catch is graded by its length against the usual for its kind, the way anglers' record programs name sizes.
GRADES = ((1.25, "Trophy"), (1.1, "Memorable"), (0.95, "Quality"), (0.8, "Keeper"), (0.0, "Small"))


def usual_cm(kind: str) -> float:
    row = ROW_BY_ID[kind]
    return sum(row["cm"]) / 2 if row.get("cm") else float(RARITY[row["rarity"]][3])


def grade(kind: str, cm: float) -> str:
    """"Small", "Keeper", "Quality", "Memorable" or "Trophy"."""
    share = cm / (usual_cm(kind) or 1.0)
    return next(word for least, word in GRADES if share >= least)


def facts_of(kind: str) -> dict[str, str]:
    """A real fish's {"species", "lives", "eats", "note"}; {} for one of our own."""
    from sprigcast import pond_facts

    return pond_facts.FACTS.get(ROW_BY_ID[kind]["name"], {}) if kind in ROW_BY_ID and ROW_BY_ID[kind].get("real") else {}


def dex_list() -> list[list]:
    """Every fish for the Dex page, in number order: [number, id, name, type, rarity, real (1) or ours (0)]."""
    return [[n, kind, ROW_BY_ID[kind]["name"], type_of(kind), ROW_BY_ID[kind]["rarity"], 1 if ROW_BY_ID[kind].get("real") else 0]
            for kind, n in DEX.items()]


def dex_of(mine: dict) -> dict:
    """One viewer's Dex, small enough to send to the Twitch extension with everything else (under 200 bytes):
    {"v": which numbers they have caught, as hex (bit n-1 for No. n), "n": how many, "of": all of them,
    "best": [number, cm] of their longest}. `mine` is their entries in the Log ({kind: {"cm", ...}})."""
    bits, best = 0, None
    for kind, entry in (mine or {}).items():
        n = DEX.get(kind)
        if not n:
            continue
        bits |= 1 << (n - 1)
        cm = int(entry.get("cm", 0)) if isinstance(entry, dict) else int(entry)
        if best is None or cm > best[1]:
            best = [n, cm]
    return {"v": f"{bits:x}", "n": bin(bits).count("1"), "of": FISH_COUNT, "best": best or []}


def type_of(kind: str) -> str:
    """"fish", "shark", "ray", "crustacean", "shellfish" or "squid"."""
    return (ROW_BY_ID.get(kind) or {}).get("group") or "fish"


def shares(total: int, pulls: dict[str, int], least: int = 0) -> dict[str, int]:
    """`total` Leaves split by how many pulls each helper made, whole Leaves that add up to it (the biggest leftover
    parts get the odd ones), and never under `least` each."""
    every = sum(pulls.values())
    if not every:
        return {}
    exact = {k: total * n / every for k, n in pulls.items()}
    out = {k: int(v) for k, v in exact.items()}
    for k in sorted(exact, key=lambda k: -(exact[k] - out[k]))[:max(0, total - sum(out.values()))]:
        out[k] += 1
    return {k: max(least, v) for k, v in out.items()}


class Log:
    """{"names": {key: name}, "fish": {key: {kind: entry}}, "helpers": {key: {"name", "fish", "pulls", "leaves"}}}.
    An entry is the viewer's biggest of that kind and how many they caught: {"n", "cm", "kg", "stars", "at" (when the
    biggest was caught), "first", "spot", "season", "time", "rod", "bait", "helped" (names)}."""

    def __init__(self, data: dict):
        self.names = data.setdefault("names", {})
        self.fish = data.setdefault("fish", {})
        self.helpers = data.setdefault("helpers", {})

    def take_old(self, books: dict, names: dict[str, str]) -> None:
        """Books from before the details: their biggest sizes carry over, the rest isn't known."""
        for key, have in books.items():
            if key in self.fish or not isinstance(have, dict):
                continue
            mine = self.fish.setdefault(key, {})
            self.names.setdefault(key, names.get(key) or key.split(":", 1)[-1])
            for fish, cm in have.items():
                row, kind = ROW_BY_ID.get(fish), kind_of(fish)
                if row is None or row["curio"] or int(cm) <= int(mine.get(kind, {}).get("cm", 0)):
                    continue
                mine[kind] = {"n": 1, "cm": int(cm), "kg": kilos(row, int(cm)), "spot": row["spot"]}

    def add(self, key: str, name: str, caught: dict, at: float, rod: str = "", bait: str = "",
            helped: tuple[str, ...] = ()) -> dict | None:
        """Write a catch down; its entry (None for a curio)."""
        self.names[key] = name
        if caught.get("curio"):
            return None
        mine = self.fish.setdefault(key, {})
        kind = kind_of(caught["id"])
        have = mine.get(kind)
        if have is None:
            have = mine[kind] = {"n": 0, "cm": 0, "first": int(at)}
        have["n"] += 1
        if caught["cm"] > have["cm"]:
            have.update(cm=caught["cm"], kg=caught.get("kg", 0), stars=caught.get("stars", 1), at=int(at),
                        spot=caught.get("spot", ""), season=caught.get("season", ""), time=caught.get("time", ""),
                        rod=rod, bait=bait, helped=list(helped[:5]))
        return have

    def help(self, key: str, name: str, pulls: int, leaves: int) -> None:
        row = self.helpers.setdefault(key, {"name": name, "fish": 0, "pulls": 0, "leaves": 0})
        row.update(name=name, fish=row["fish"] + 1, pulls=row["pulls"] + pulls, leaves=row["leaves"] + leaves)

    def pages(self, key: str) -> list[tuple[str, dict]]:
        """A viewer's fish, the rarest first, then the biggest."""
        mine = [(k, e) for k, e in (self.fish.get(key) or {}).items() if k in ROW_BY_ID]
        return sorted(mine, key=lambda ke: (-RARITIES.index(ROW_BY_ID[ke[0]]["rarity"]), -ke[1]["cm"], ke[0]))

    def who(self, name: str) -> str:
        """The viewer with this name ("" when nobody has it)."""
        word = name.strip().lstrip("@").lower()
        return next((k for k, n in self.names.items() if word and n.lower() == word), "")

    def biggest(self, what: str = "", by: str = "cm", count: int = 5) -> list[dict]:
        """The size board: each viewer's biggest by length ("cm") or weight ("kg"), of every kind (""), one type
        ("shark") or one kind ("bluegill"); one place each, the earlier catch first on a tie."""
        rows = []
        for key, mine in self.fish.items():
            best = None
            for kind, e in mine.items():
                if kind not in ROW_BY_ID or (what and what != kind and (what not in TYPES or type_of(kind) != what)):
                    continue
                if best is None or e.get(by, 0) > best[1].get(by, 0):
                    best = (kind, e)
            if best is not None:
                kind, e = best
                rows.append({"key": key, "name": self.names.get(key, ""), "kind": kind, "fish": ROW_BY_ID[kind]["name"],
                             "cm": e["cm"], "kg": e.get("kg", 0), "at": e.get("at", 0)})
        return sorted(rows, key=lambda r: (-r[by], r["at"], r["name"]))[:count]

    def top_helpers(self, count: int = 5) -> list[dict]:
        return sorted(self.helpers.values(), key=lambda r: (-r["pulls"], r["name"]))[:count]
