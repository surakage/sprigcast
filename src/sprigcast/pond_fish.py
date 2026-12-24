"""Pond Cast's fish and the odd things that bite (no Qt): 162 of our own fish and 60 real kinds, each tied to a spot (or any), seasons and day or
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
import zlib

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
Sunflare Trout|e|fish|gold|u|d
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

# Real fish (user 2026-12-23 "use real world fishes as well ... and get the real life look"): freshwater kinds of
# ponds, marshes and lakes, with their real lengths, drawn by pond_art from their form, colours and markings.
# name | rarity | form | spots (g garden, m marsh, l lantern, p pine, * all) | seasons | time | cm from-to |
# back, side, belly, fins | markings (pond_art._marks)
REAL = """
Bluegill|c|sunfish|gml|*|d|12-25|#3d5a52,#7f9a7a,#e9c27a,#5a6f5c|bars:#2e3f3a:7;ear:dark;redbelly:#e39a4a
Pumpkinseed|c|sunfish|gm|*|d|10-22|#5f7a54,#a9a26a,#f0a245,#8a8a50|speckle:#d96a3a;ear:red;redbelly:#f08a2a
Yellow Perch|c|perch|gpl|*|*|15-30|#4f6b2f,#c9c35a,#f2ecd2,#c98a3a|bars:#2f3d1c:7
Golden Shiner|c|minnow|gm|*|*|8-20|#6b7a4a,#e3c66a,#f6efd0,#d8b25a|scaleshine
Fathead Minnow|c|minnow|gm|*|*|5-9|#5b5a45,#a19a7a,#e6e0cc,#7d7760|stripe:#3e3a2c
Creek Chub|c|minnow|gp|swu|d|10-25|#4e5a5a,#a6b0a8,#eef0ea,#8c948e|stripe:#2e3434
Common Carp|c|carp|gm|swuf|*|35-80|#5a4a28,#b08a3c,#e9d79a,#8a6a34|
Goldfish|c|goldfish|gl|*|*|8-25|#e8792a,#f39a2a,#fbd27a,#f2a24a|scaleshine
Black Crappie|c|crappie|ml|*|n|15-30|#2e3a36,#b8bca8,#e8eadc,#6a6e5e|mottle:#1e2420:0.7
White Crappie|c|crappie|gm|*|d|15-30|#4a5c56,#c9cfc0,#f0f2ea,#8a8e7e|bars:#3a463e:8
Rock Bass|c|sunfish|mp|*|*|15-25|#4a3e2a,#8c7a4e,#d8c08a,#6a5a3a|spots:#2a2014:0.8:0.8
Green Sunfish|c|sunfish|gm|swu|d|10-20|#3e5a48,#6e8a6a,#e2c47a,#5a7a5e|speckle:#7ad0d8;ear:dark
Brown Bullhead|c|bullhead|ml|*|n|20-35|#3a2c1e,#6b543a,#e8d8b0,#4a3a28|mottle:#2a2016:0.9
Yellow Bullhead|c|bullhead|gm|*|n|15-30|#5a4a20,#a08a3c,#f2e6a8,#7a6a2c|
Roach|c|minnow|gm|*|*|15-30|#3c4a52,#b6c0c4,#eef2f2,#d8603a|scaleshine
Rudd|c|minnow|gm|swu|d|15-30|#5a5a2e,#c6b45a,#efe2b0,#e0482a|scaleshine
Tench|c|carp|m|swu|n|20-50|#2e4020,#5e7a36,#c9c27a,#3e5228|
Common Bream|c|shad|gm|*|*|25-50|#4a4a3a,#a89a6a,#e0d8b8,#5a5446|scaleshine
Gizzard Shad|c|shad|ml|swuf|*|20-35|#3a5a6a,#c0ccd2,#f2f4f4,#9aa4a8|spots:#2a3a44:0.05:1.4
Mosquitofish|c|minnow|g|swu|d|3-6|#6a6a52,#b0aa8c,#e8e4d6,#8a866c|speckle:#2e2c22
Largemouth Bass|u|bass|gm|swuf|d|25-60|#3e5a2e,#8aa25a,#ece6c6,#6a7a46|mottle:#2a3a1c:1.1;stripe:#2a3a1c
Smallmouth Bass|u|bass|p|swu|d|25-50|#5a4a2a,#a08a4e,#e8dcb4,#7a6a40|bars:#4a3a1e:9
Rainbow Trout|u|trout|p|wsf|d|30-60|#4e6a5a,#b8c4b6,#f2f0ea,#8a9a8a|band:#e8708a;spots:#1e2620:0.6:0.8
Brown Trout|u|trout|p|wsf|*|30-60|#5a4a2a,#b49a5a,#f2e4b8,#9a7e46|halo:#2a1e12:0.7:1;halo:#c8402a:0.4:0.7
Brook Trout|u|trout|p|wf|d|20-40|#2e4232,#6a7a52,#e8804a,#a85a32|worms:#d8d8a0;halo:#e84a3a:0.6:0.7;redbelly:#e8703a
Channel Catfish|u|catfish|ml|suf|n|35-80|#4a5462,#9aa4b0,#eef0f2,#6a7480|speckle:#2a3038
Northern Pike|u|pike|mp|wsf|d|50-100|#3a4a26,#6e8a3e,#ece8c4,#7a8a4a|mottle:#d8d89a:1.0
Walleye|u|walleye|pl|wsf|n|35-70|#5a5a2a,#b8a84e,#f0ead0,#8a7a3a|mottle:#3a3a1a:1.2
Chain Pickerel|u|pike|m|wsf|d|35-60|#3a4a26,#7a8a44,#ece8c4,#6a7a3e|worms:#2a3414
Lake Whitefish|u|salmon|p|wf|*|35-60|#5a6a72,#c6ced2,#f4f6f6,#a6b0b4|scaleshine
Koi|u|carp|gl|*|d|30-70|#f2f0ea,#f6f4ee,#fbfaf6,#f6e8e0|koi:#e84a2a;koi:#1e1e22
White Bass|u|bass|ml|su|d|25-40|#4a5a6a,#c6ccd2,#f2f4f6,#9aa2aa|stripe:#3a4048:many
Freshwater Drum|u|drum|ml|suf|n|30-60|#5a6266,#b6bcbe,#eceeee,#8a9294|scaleshine
Grass Carp|u|carp|gm|su|d|60-110|#4a5a3a,#a0aa7a,#e8eacc,#6a7a52|
Zander|u|walleye|pl|wf|n|40-80|#4a5a5a,#a8b4ae,#eef0ea,#7a8a86|bars:#2e3a36:8
Barbel|u|carp|p|su|n|40-80|#5a5236,#a69a6a,#eae2c6,#c8803a|
Ide|u|minnow|gm|sf|d|30-50|#3a4a52,#c6c8b8,#f0f0e6,#e0703a|scaleshine
Tilapia|u|tilapia|g|su|d|20-40|#4a5a5a,#9aa8a2,#e6eae2,#7a8a84|bars:#3a4642:7
Arctic Char|r|salmon|p|w|*|40-70|#2e4a5a,#6a8a9a,#e8603a,#c8503a|halo:#f2d8c8:0.6:0.8;redbelly:#e85a2a
Lake Trout|r|salmon|p|wf|*|50-90|#3a4a46,#7a8a82,#eef0ea,#6a7a74|worms:#e2e6d8;speckle:#e2e6d8
Grayling|r|grayling|p|wsf|d|30-50|#3e4a56,#9aa2b0,#e8eaee,#7a6a9a|speckle:#1e2228;scaleshine
Muskellunge|r|pike|mp|wsf|d|80-130|#4a5a3a,#9aa46a,#eeeacc,#a88a4a|bars:#3a4626:10
Flathead Catfish|r|catfish|m|su|n|50-110|#5a4a2a,#a08a5a,#eae0c0,#7a6a46|mottle:#3a2e18:1.3
Blue Catfish|r|catfish|ml|suf|n|60-120|#3a4a6a,#8a9ab8,#eef0f4,#5a6a88|
Longnose Gar|r|gar|m|su|d|60-120|#4a5a36,#a0a676,#eee8cc,#8a8a5a|spots:#2a2e1a:0.6:0.8
Bowfin|r|bowfin|m|suf|n|45-75|#3a4a2e,#6e7a4e,#d8d6aa,#4e5a36|mottle:#2a3420:1.1
Burbot|r|burbot|p|w|n|35-80|#4a4a2a,#8a8250,#dcd6aa,#6a6436|mottle:#2a2814:1.2
Sauger|r|walleye|l|wf|n|30-50|#4a4a2a,#a89a5a,#eee8d0,#8a7a46|mottle:#2a2a14:1.0
Chinook Salmon|r|salmon|p|f|*|70-110|#3a4a56,#a8b2b8,#f2f2f0,#6a7882|spots:#1e2428:0.3:1.0
Coho Salmon|r|salmon|p|f|d|50-75|#3a5a4a,#c84a3a,#e8d8c8,#6a3a30|spots:#1e2420:0.2:0.8;redbelly:#c03a30
Cutthroat Trout|r|trout|p|swu|d|30-55|#5a6a46,#c2b47a,#f0e6c8,#9a8a5a|spots:#1e2014:0.7:0.9;band:#e0583a
Golden Trout|e|trout|p|u|d|25-40|#7a6a2a,#e8c23a,#f06a3a,#e0a83a|band:#e0402a;bars:#6a7a4a:9;spots:#2a2414:0.3:0.7
Tiger Muskie|e|pike|m|sf|d|90-130|#5a6a3a,#b8b06a,#f0ead0,#a88a46|bars:#2e3418:14
Peacock Bass|e|bass|gl|u|d|30-60|#4a6a2a,#c8c03a,#f2e6a0,#d0602a|bars:#1e2a14:3;eyespot
Mahseer|e|carp|p|su|d|60-120|#5a4a2a,#d8a84a,#f2e2b0,#c8803a|scaleshine
Alligator Gar|l|gar|m|su|*|150-250|#4a5236,#8a8a62,#e6e0c4,#6a6a46|mottle:#2a2a1a:1.2
Lake Sturgeon|l|sturgeon|p|swf|*|120-200|#4a4a46,#8a8a84,#e6e4dc,#6a6a64|
Paddlefish|l|paddlefish|m|s|*|110-180|#4a5462,#8a94a2,#eef0f2,#6a7482|speckle:#3a404a
Wels Catfish|l|catfish|ml|suf|n|130-250|#2e2e2a,#5a5a4a,#d8d4c0,#3a3a32|mottle:#1a1a16:1.4
Taimen|l|salmon|p|w|*|90-150|#4a3a3a,#a8707a,#e8dcd8,#c85a3a|halo:#1e1414:0.5:1.0;redbelly:#b84a3a
Red Swamp Crayfish|c|crayfish|gm|*|*|8-14|#7a2a1e,#b0402a,#e8a070,#9a3024|
Signal Crayfish|u|crayfish|p|swf|n|10-16|#4e4234,#76604a,#d8b890,#5e4a36|claws:#f2f0e8
Ghost Shrimp|c|shrimp|gl|*|*|3-5|#b8ccc4,#d4e2dc,#eef6f2,#c0d4cc|
Freshwater Crab|u|crab|m|su|n|5-10|#5e5034,#857048,#e8d8b0,#76643e|
Freshwater Mussel|c|mussel|mp|*|*|6-15|#33331f,#545030,#e0d4b0,#46422a|
Apple Snail|c|snail|gl|su|*|4-10|#5e4e24,#9a8440,#e8d8a0,#6e5e2a|bands:#4a3a1a
River Stingray|e|ray|m|su|*|40-90|#4e3e2a,#6a5438,#ece2d0,#4e3e2a|ocelli:#f0a030
Bull Shark|l|shark|m|u|*|200-340|#6e746e,#929892,#eeeeea,#6e746e|
Atlantic Mackerel|c|salmon|c|*|*|25-45|#1e5a5a,#9ab8b8,#f4f6f4,#4a6a6a|worms:#0e2a2e
Black Sea Bass|u|bass|c|*|*|25-50|#22262a,#3a4046,#8a9096,#2e3438|speckle:#c8d0d8
Red Snapper|u|bass|c|su|d|35-70|#c8384a,#e05a5a,#f6c8c0,#e0605a|
Blue Crab|c|crab|c|suf|*|10-23|#3e6070,#5e8296,#f2ece0,#3a78d0|
Shore Crab|c|crab|c|*|*|5-9|#3e5a2e,#66783a,#e8d8a0,#56682e|
Hermit Crab|c|hermit|c|*|*|3-10|#c85a2e,#e8804a,#f2d2b0,#b84a26|shell:#d8b888
Pink Shrimp|c|shrimp|c|*|*|8-15|#e08a7a,#f2b0a0,#f8e0d8,#e88a7a|
American Lobster|u|lobster|c|wsf|n|25-60|#2a3830,#46583a,#d8a050,#34442e|
Spiny Lobster|r|spiny|c|suf|n|20-45|#7a3e22,#b8683a,#f0d8b0,#9a5230|spots:#f0e0c0
Mantis Shrimp|e|mantis|c|su|d|10-30|#22886a,#36b088,#f2d84a,#e8503a|
Red King Crab|e|kingcrab|c|w|*|20-28|#9a2a24,#c44a3a,#f0c8a0,#9a2a24|
Hard Clam|c|clam|c|*|*|5-12|#7e7464,#b0a690,#e8e0d0,#6a5a8a|
Eastern Oyster|c|oyster|c|wf|*|5-15|#5e5e50,#8e8a76,#e8e4d8,#6e6858|
Bay Scallop|c|scallop|c|suf|*|4-8|#c06a36,#e8a060,#f6e0c0,#d07a3a|
Blue Mussel|c|mussel|c|*|*|4-10|#1a2440,#2c3a5a,#d8c8a0,#34447a|
Sand Dollar|c|sanddollar|c|*|*|5-10|#bca480,#d6c4a4,#e8dcc8,#a08a6a|
Sea Star|c|starfish|c|*|*|10-30|#d05a26,#e8803a,#f0b070,#c04a1e|
Queen Conch|u|conch|c|su|d|15-30|#dcbc94,#eed6b6,#f4a0a0,#e88a8a|
Chambered Nautilus|r|nautilus|c|*|n|15-25|#f2ece0,#f6f0e6,#fbf8f2,#a85a32|
Southern Stingray|u|ray|c|su|*|60-150|#6e6048,#86765c,#f2ece0,#62543e|
Spotted Eagle Ray|r|eagleray|c|su|d|100-250|#242e40,#303c54,#f2f2f0,#242e40|spots:#f2f2f0
Manta Ray|l|manta|c|su|d|300-700|#1a2028,#262e3a,#f2f4f6,#1a2028|
Leopard Shark|u|shark|c|suf|*|90-180|#7e7e74,#a4a496,#f0f0ea,#7e7e74|saddles:#3a3a34
Blacktip Shark|u|shark|c|su|d|120-180|#6e7e8c,#94a2ae,#f2f4f4,#6e7e8c|tips:#1a1a1a
Scalloped Hammerhead|e|hammerhead|c|suf|*|200-400|#5e6e7c,#84949e,#f0f2f2,#5e6e7c|
Great White Shark|l|shark|c|*|*|350-600|#525c66,#747e88,#f6f6f4,#525c66|
Whale Shark|l|whaleshark|c|su|d|500-1200|#2a3a52,#3a4c6a,#e8ecee,#2a3a52|spots:#e8ecee
Longfin Squid|u|squid|c|*|n|20-45|#e09a96,#f2c0b8,#f8e4e0,#e09a96|spots:#a8382a
Cuttlefish|r|cuttlefish|c|wsf|*|15-45|#9a7860,#c09a82,#f0e0d0,#b89078|zebra:#4a3424
Common Octopus|r|octopus|c|*|n|60-120|#b05a36,#c8784a,#f0c0a0,#b05a36|
Blue-ringed Octopus|e|octopus|c|su|n|12-20|#ceaa4c,#e4c46c,#f6e8c0,#ceaa4c|rings:#2a6ae8
Giant Pacific Octopus|e|octopus|c|wf|n|300-500|#9e3628,#bc4a3a,#f0b0a0,#9e3628|
Giant Squid|l|squid|c|w|n|800-1300|#9e2c26,#bc4638,#f0c8b8,#9e2c26|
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


SPOT_LETTERS = {"g": "garden", "m": "marsh", "l": "lantern", "p": "pine", "c": "cove"}
SEA = "cove"  # the seaside spot: only sea creatures (and the odd boot) there, never the pond fish that bite everywhere
# What each real creature is, from its body plan (fish otherwise): the Book and chat words use these.
GROUPS = {**{f: "crustacean" for f in ("crab", "hermit", "kingcrab", "lobster", "spiny", "crayfish", "shrimp", "mantis")},
          **{f: "shellfish" for f in ("clam", "oyster", "scallop", "mussel", "conch", "snail", "nautilus",
                                       "sanddollar", "starfish")},
          **{f: "ray" for f in ("ray", "eagleray", "manta")},
          **{f: "shark" for f in ("shark", "hammerhead", "whaleshark")},
          **{f: "squid" for f in ("squid", "cuttlefish", "octopus")}}


# Weather (user 2026-12-24: "make sure the fishes that are caught are specific to the season, time of day and
# weather"). About four fish in ten bite only in their own weather; the rest bite in any. A fish's name can say which
# ("Frost", "Mist", "Storm"); the others get theirs from their name's checksum, so it never changes between versions.
WEATHERS = ("clear", "wind", "rain", "fog", "storm", "snow")
WEATHER_NAMES = {"clear": "clear skies", "wind": "wind", "rain": "rain", "fog": "fog", "storm": "storms", "snow": "snow"}
WET = ("rain", "storm", "snow")  # rain turns to snow in winter, so a rain fish still bites then
WEATHER_HINTS = ((r"snow|frost|ice|icicle|blizzard|glacier|arctic", ("snow",)),
                 (r"storm|thunder|lightning|tempest", ("storm",)),
                 (r"rain|puddle|drizzle|dew|drop", WET),
                 (r"mist|fog|cloud|ghost|phantom|shadow|smoke", ("fog",)),
                 (r"breeze|wind|gale|kite|feather|whisper|reed", ("wind",)),
                 (r"sun|gold|lemon|honey|amber", ("clear",)))
WEATHER_SHARE = 42  # of every hundred fish, how many are tied to a weather


def weather_of(row: dict) -> tuple[str, ...]:
    """The weather this fish would like to keep to (tag_weather() decides whether it may)."""
    winter_only = row["seasons"] == ("winter",)
    name = row["name"].lower()
    for pattern, likes in WEATHER_HINTS:
        if re.search(pattern, name):
            if likes == ("snow",) and not winter_only:
                likes = ("snow", "fog") if "winter" in row["seasons"] else ("fog",)
            if likes == ("storm",) and winter_only:  # no storms in winter
                likes = ("snow",)
            return likes
    pick = zlib.crc32(("weather " + row.get("kind", row["id"])).encode()) % 100
    if winter_only:
        return (("snow",), ("fog",), ("clear",), ("wind",))[pick % 4]
    if row["rarity"] in ("epic", "legendary") and pick < 14:
        return ("storm", "snow") if "winter" in row["seasons"] else ("storm",)
    return (("clear",), ("wind",), WET, ("fog",), ("clear", "wind"), ("fog", "rain", "storm", "snow"))[pick % 6]


def tag_weather(rows: list[dict]) -> None:
    """Gives rows their "weather" (the kinds it bites in; every kind when it has no tie). A fish is tied only while
    another of its rarity that bites in any weather stays at every spot, season and time it swims in, so no weather
    ever empties a rarity."""
    def pools(row: dict):
        spots = [s for s in SPOT_LETTERS.values() if row["spot"] in (s, "*") and not (row["spot"] == "*" and s == SEA)]
        return [(spot, season, time, row["rarity"]) for spot in spots for season in row["seasons"] for time in row["times"]]

    free: dict[tuple, int] = {}
    for row in rows:
        row["weather"] = WEATHERS
        if not row["curio"]:
            for key in pools(row):
                free[key] = free.get(key, 0) + 1
    order = sorted((r for r in rows if not r["curio"]), key=lambda r: zlib.crc32(r.get("kind", r["id"]).encode()))
    likes: dict[str, tuple[str, ...]] = {}  # a real fish keeps one weather at all its spots
    for row in order:
        kind = row.get("kind", row["id"])
        if zlib.crc32(("tied " + kind).encode()) % 100 >= WEATHER_SHARE and kind not in likes:
            continue
        if any(free[key] < 2 for key in pools(row)):
            continue
        likes.setdefault(kind, weather_of(row))
        row["weather"] = likes[kind]
        for key in pools(row):
            free[key] -= 1


def real_rows() -> list[dict]:
    """The real fish: one row per spot it swims in (ids "<kind>@<spot>" past the first, so the Book counts the kind
    once a spot)."""
    rows = []
    for line in REAL.strip().splitlines():
        name, rarity, form, spots, seasons, times, cm, palette, marks = (part.strip() for part in line.split("|"))
        low, high = (int(v) for v in cm.split("-"))
        colors = palette.split(",")
        where = ("*",) if spots == "*" else tuple(SPOT_LETTERS[c] for c in spots)
        for spot in where:
            rows.append({"id": slug(name) if spot == where[0] else f"{slug(name)}@{spot}", "kind": slug(name),
                         "name": name, "rarity": RARITY_CODES[rarity], "shape": "fish", "color": "", "body": colors[1],
                         "fin": colors[3], "spot": spot, "seasons": _seasons(seasons), "times": _times(times),
                         "curio": False, "real": True, "form": form, "palette": colors, "marks": marks,
                         "cm": (low, high), "group": GROUPS.get(form, "fish")})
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
