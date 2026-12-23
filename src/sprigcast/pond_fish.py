"""Pond Cast's fish and the odd things that bite (no Qt): 164 fish, each tied to a spot (or any), seasons and day or
night, plus 20 curios. Our own names and looks.

User 2026-12-23: "add over 151 unique fishes, with legendary fishes, and other random items that can be caught,
with seasonal levels, winter, spring, summer and fall ... also day and night tracker that have specific fish during
the day and night".

Each spot has 36 fish laid out so every spot, season and time of day still has every rarity: 4 commons any time and
2 more for day or night; an uncommon for each season and 2 more for day or night; a rare and an epic for each season
and time; a legendary for each season. 20 more swim everywhere. A row: name | rarity | shape | colour | seasons | time,
seasons "*" or letters w (winter) s (spring) u (summer) f (fall), time "*", "d" (day) or "n" (night).
"""

from __future__ import annotations

import re

SEASONS = ("winter", "spring", "summer", "fall")
SEASON_LETTERS = {"w": "winter", "s": "spring", "u": "summer", "f": "fall"}
TIMES = ("day", "night")
RARITY_CODES = {"c": "common", "u": "uncommon", "r": "rare", "e": "epic", "l": "legendary"}

# colour word -> (body, fins)
COLORS = {"moss": ("#8fae6a", "#5d7c45"), "rose": ("#f5a3b8", "#d0718b"), "sand": ("#c9c27a", "#9a944f"),
          "leaf": ("#6fbf8a", "#3f8f5f"), "gold": ("#f2b84b", "#c98d27"), "amber": ("#ffb86b", "#e08a3d"),
          "ink": ("#3a3f5c", "#7b86c9"), "lime": ("#b7f5d0", "#5bd69a"), "snow": ("#eef4fb", "#b9cde0"),
          "plum": ("#7f7bd6", "#5550a8"), "sky": ("#9ad6e8", "#62a9bf"), "koi": ("#ffffff", "#ff7a6b"),
          "berry": ("#e0457b", "#7b2ff2"), "coral": ("#ff8f7a", "#f2c14b"), "ember": ("#f28a5b", "#c2462f"),
          "cocoa": ("#a07850", "#6b4a2e"), "teal": ("#5fd0c4", "#2f8f9a"), "silver": ("#cfd6dc", "#8d99a6"),
          "night": ("#2a2f66", "#b18cf2")}

TABLE = {
    "garden": """
Moss Minnow|c|fish|moss|*|*
Petal Perch|c|fish|rose|*|*
Reed Darter|c|long|sand|*|*
Clover Chub|c|fish|leaf|*|*
Sunny Dace|c|fish|gold|*|d
Bumble Goby|c|round|amber|*|d
Owl Loach|c|long|ink|*|n
Glowworm Dart|c|long|lime|*|n
Blossom Carp|u|fish|rose|s|*
Lemonade Bream|u|fish|gold|u|*
Pumpkin Perch|u|fish|ember|f|*
Frost Bitterling|u|fish|snow|w|*
Fern Trout|u|fish|leaf|*|d
Teacup Puffer|u|round|sky|*|d
Moth Gudgeon|u|fish|plum|*|n
Lamplight Eel|u|long|amber|*|n
Lily Koi|r|fish|koi|s|d
Dewdrop Tetra|r|fish|sky|s|n
Sunflower Sunfish|r|round|gold|u|d
Cricket Catfish|r|long|sand|u|n
Acorn Puffer|r|round|cocoa|f|d
Harvest Moon Gar|r|long|ember|f|n
Holly Betta|r|fish|berry|w|d
Snowdrop Shiner|r|fish|snow|w|n
Tulip Angelfish|e|fish|rose|s|d
Starling Ray|e|round|night|s|n
Trellis Rainbow Trout|e|fish|coral|u|d
Firefly Pike|e|long|lime|u|n
Maple Arowana|e|long|ember|f|d
Scarecrow Catfish|e|long|sand|f|n
Hearth Goldfish|e|round|gold|w|d
Aurora Minnow|e|fish|teal|w|n
Gardener's Grandkoi|l|fish|koi|s|*
Golden Hammock Carp|l|fish|gold|u|*
Lord Pumpkinscale|l|round|ember|f|*
Snowglobe Sturgeon|l|long|snow|w|*
""",
    "marsh": """
Mud Skipper|c|long|cocoa|*|*
Lily Pad Puff|c|round|leaf|*|*
Cattail Chub|c|fish|sand|*|*
Bog Bubble|c|round|moss|*|*
Sunset Shiner|c|fish|coral|*|d
Dragonfly Dace|c|fish|teal|*|d
Croak Goby|c|round|moss|*|n
Wisp Loach|c|long|lime|*|n
Tadpole Carp|u|fish|moss|s|*
Marshmallow Puffer|u|round|snow|u|*
Rusty Bullhead|u|fish|ember|f|*
Peat Burbot|u|long|cocoa|w|*
Heron Pike|u|long|silver|*|d
Frog Fish|u|round|lime|*|d
Bog Lantern Eel|u|long|amber|*|n
Hollow Reed Catfish|u|long|sand|*|n
Willow Koi|r|fish|koi|s|d
Mist Mudminnow|r|fish|silver|s|n
Sunset Gar|r|long|coral|u|d
Cicada Bass|r|fish|leaf|u|n
Cranberry Bream|r|fish|berry|f|d
Wisp Pike|r|long|teal|f|n
Sleet Sucker|r|fish|snow|w|d
Frostfen Eel|r|long|sky|w|n
Orchid Angelfish|e|fish|plum|s|d
Moonlily Ray|e|round|snow|s|n
Emerald Bowfin|e|long|leaf|u|d
Glowbog Arapaima|e|long|lime|u|n
Copper Snakehead|e|long|ember|f|d
Ghostfen Gar|e|long|silver|f|n
Rime Bowfin|e|long|sky|w|d
Northern Lights Koi|e|fish|teal|w|n
Marsh Queen|l|fish|rose|s|*
Old Marsh King|l|fish|moss|u|*
Hollow Bog Leviathan|l|long|ink|f|*
Frostfen Monarch|l|fish|snow|w|*
""",
    "lantern": """
Pebble Puff|c|round|silver|*|*
Paper Goby|c|fish|sand|*|*
Inkling Loach|c|long|ink|*|*
Lantern Dace|c|fish|amber|*|*
Shrine Minnow|c|fish|rose|*|d
Teapot Chub|c|round|teal|*|d
Firefly Tetra|c|fish|gold|*|n
Candlewick Darter|c|long|amber|*|n
Sakura Smelt|u|long|rose|s|*
Festival Ryukin|u|round|coral|u|*
Lacquer Bream|u|fish|berry|f|*
Snowlantern Puffer|u|round|snow|w|*
Bubble Bloater|u|round|sky|*|d
Kite-tail Guppy|u|fish|coral|*|d
Ribbon Eel|u|long|plum|*|n
Bell Carp|u|fish|gold|*|n
Plum Blossom Koi|r|fish|koi|s|d
Rice Paper Ray|r|round|snow|s|n
Parasol Puffer|r|round|sky|u|d
Glowfin|r|fish|lime|u|n
Ginkgo Goldfish|r|round|gold|f|d
Lantern Ray|r|round|amber|f|n
Ink Brush Eel|r|long|ink|w|d
Silver Bell Shiner|r|fish|silver|w|n
Dragon Dance Arowana|e|long|coral|s|d
Moon Viewing Koi|e|fish|snow|s|n
Paper Crane Angelfish|e|fish|snow|u|d
Dusk Pike|e|long|plum|u|n
Maple Koi|e|fish|ember|f|d
Harvest Lantern Fish|e|round|amber|f|n
Jade Sturgeon|e|long|teal|w|d
Starfall Betta|e|fish|night|w|n
Blossom Dragon|l|long|rose|s|*
Sun Festival Koi|l|fish|gold|u|*
Thousand Lantern Carp|l|fish|amber|f|*
Midwinter Dragon|l|long|snow|w|*
""",
    "pine": """
Pine Cod|c|fish|moss|*|*
Silver Smelt|c|long|silver|*|*
Granite Sculpin|c|round|cocoa|*|*
Needle Chub|c|fish|leaf|*|*
Brook Char|c|fish|coral|*|d
Bluegill Pip|c|fish|sky|*|d
Owlet Burbot|c|long|cocoa|*|n
Starlit Whitefish|c|fish|snow|*|n
Snowmelt Trout|u|fish|sky|s|*
Canoe Bass|u|fish|leaf|u|*
Fiery Kokanee|u|fish|ember|f|*
Snow Puff|u|round|snow|w|*
Ranger Perch|u|fish|moss|*|d
Pinecone Puffer|u|round|cocoa|*|d
Moonlit Muskie|u|long|silver|*|n
Cave Lamprey|u|long|ink|*|n
Wildflower Grayling|r|fish|plum|s|d
Mistveil Whitefish|r|fish|snow|s|n
Campfire Trout|r|fish|ember|u|d
Loon Pike|r|long|ink|u|n
Timber Salmon|r|fish|coral|f|d
Antler Sturgeon|r|long|sand|f|n
Crystal Pike|r|long|sky|w|d
Iceberg Bass|r|fish|snow|w|n
Thunderhead Trout|e|fish|teal|s|d
Echo Muskie|e|long|night|s|n
Golden Trout|e|fish|gold|u|d
Shooting Star Char|e|fish|night|u|n
Copperleaf Sturgeon|e|long|ember|f|d
Howling Pike|e|long|silver|f|n
Avalanche Char|e|fish|snow|w|d
Aurora Eel|e|long|teal|w|n
Old Mossback|l|round|moss|s|*
Summit Salmon|l|fish|coral|u|*
Bigfoot Bass|l|fish|cocoa|f|*
Yeti Carp|l|fish|snow|w|*
""",
    "*": """
Puddle Pup|c|round|sky|*|*
Tiny Tadfin|c|fish|moss|*|*
Button Minnow|c|fish|sand|*|*
Speckled Dace|c|fish|silver|*|*
Twig Goby|c|long|cocoa|*|*
Sprig Shiner|c|fish|leaf|*|*
Bubblegum Guppy|u|fish|rose|*|*
Rainy Day Carp|u|fish|sky|*|*
Lucky Clover Bream|u|fish|leaf|*|*
Polka Puffer|u|round|berry|*|*
Rainbow Ribbonfish|r|long|coral|s|*
Watermelon Wrasse|r|fish|berry|u|*
Cinnamon Swirl Koi|r|fish|ember|f|*
Peppermint Pike|r|long|rose|w|*
Prism Angelfish|e|fish|coral|*|d
Nebula Betta|e|fish|night|*|n
Sleepy Slothfish|l|round|cocoa|*|d
Moonscale|l|fish|sky|*|n
""",
}

# The odd things on the hook: name | kind (junk = 1 Leaf, treasure = its Leaves) | Leaves | shape | colour | seasons
CURIOS = """
Old Garden Boot|junk|1|boot|cocoa|*
Tin Can|junk|1|box|silver|*
Soggy Map|junk|1|box|sand|*
Tangled Line|junk|1|orb|snow|*
Bent Spoon|junk|1|box|silver|*
Chipped Teacup|junk|1|orb|teal|*
Lost Mitten|junk|1|boot|berry|w
Broken Kite|junk|1|box|coral|s
Flip-Flop|junk|1|boot|sky|u
Pinecone|junk|1|orb|cocoa|f
Rubber Duck|treasure|20|orb|gold|*
Message in a Bottle|treasure|40|orb|teal|*
Painted Egg|treasure|60|orb|rose|s
Sun Hat|treasure|30|box|gold|u
Pumpkin|treasure|30|orb|ember|f
Snow Globe|treasure|60|orb|snow|w
Pirate Coin|treasure|80|orb|gold|*
Ancient Pond Key|treasure|120|box|amber|*
Golden Acorn|treasure|150|orb|gold|*
Treasure Chest|treasure|300|box|cocoa|*
"""


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def _seasons(code: str) -> tuple[str, ...]:
    return SEASONS if code.strip() == "*" else tuple(SEASON_LETTERS[c] for c in code.strip())


def _times(code: str) -> tuple[str, ...]:
    return TIMES if code.strip() == "*" else ({"d": "day", "n": "night"}[code.strip()],)


def fish_rows() -> list[dict]:
    rows = []
    for spot, text in TABLE.items():
        for line in text.strip().splitlines():
            name, rarity, shape, color, seasons, times = (part.strip() for part in line.split("|"))
            body, fin = COLORS[color]
            rows.append({"id": slug(name), "name": name, "rarity": RARITY_CODES[rarity], "shape": shape,
                         "color": color, "body": body, "fin": fin, "spot": spot, "seasons": _seasons(seasons),
                         "times": _times(times), "curio": False})
    return rows


def curio_rows() -> list[dict]:
    rows = []
    for line in CURIOS.strip().splitlines():
        name, kind, leaves, shape, color, seasons = (part.strip() for part in line.split("|"))
        body, fin = COLORS[color]
        rows.append({"id": slug(name), "name": name, "rarity": kind, "leaves": int(leaves), "shape": shape,
                     "color": color, "body": body, "fin": fin, "spot": "*", "seasons": _seasons(seasons),
                     "times": TIMES, "curio": True})
    return rows
