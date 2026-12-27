"""Voices: the voice changer (user 2026-12-24, Sorrel). A voice is a sound filter on a mic, made from a recipe.

A recipe is a pitch and formant shift (semitones), a few named blocks (echo, drive, buzz, ...) and how much of the
original voice is mixed back in. Blocks are SprigCast's own names with numbers kept inside their ranges, so a recipe
file someone shares can only ever make these effects: it never carries FFmpeg's own filter text, so it can't open a
file, load a plugin or run anything else.

    {"name": "Cave Bat", "pitch": 5, "formant": 3, "mix": 0,
     "blocks": [{"block": "echo", "delays": [110, 230], "decays": [0.45, 0.3]}, {"block": "low_cut", "hz": 200}]}

How it runs:
- The new engine (sprigcore.has_voice_filter()): one FILTER_VOICE step, the pitch and formant shift (Signalsmith
  Stretch, MIT), then the blocks as an FFmpeg graph, then the original mixed back in. About 32 ms later with a shift,
  no later without one, about 1.2% of one core for the shift (measured 2026-12-24 on a 2.1 GHz Xeon) plus 0.1 to 2%
  for the blocks.
- Anything else (an older engine, Python's mixer): the blocks as an FFmpeg graph, the pitch moved the old way
  (asetrate + atempo: the voice's character moves with it, so a deep voice sounds slowed), no mix with the original.

The voice filter costs nothing until it is on a sound, as every filter. Voices viewers put on for a while are
voice.set (voice_actions.py), a filter kind of their own so the streamer's own voice filter is never changed.
"""

from __future__ import annotations

import json
import logging
import math
from dataclasses import dataclass, field
from typing import Any

log = logging.getLogger(__name__)

MAX_BLOCKS = 8
PITCH_RANGE = (-24.0, 24.0)
FORMANT_RANGE = (-12.0, 12.0)  # as the engine takes them (Oak, PR 2396)
LEVEL_RANGE = (0.25, 4.0)
LATENCY_MS = 32  # the shift's own wait, shown in the filter's note


# Blocks ------------------------------------------------------------------------------------------------------------
# name -> ({setting: (default, low, high)}, builder(settings) -> [(FFmpeg filter, its arguments)])
# A list setting is a list of numbers (echo taps, chorus voices): up to 4, each in range.

def _n(value: float, digits: int = 3) -> str:
    text = f"{float(value):.{digits}f}"
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text if text not in ("", "-0") else "0"


def _taps(values) -> str:
    return "|".join(_n(v) for v in values)


def _echo(s):
    delays, decays = s["delays"], s["decays"]
    count = min(len(delays), len(decays))
    return [("aecho", f"{_n(s['in_gain'])}:{_n(s['out_gain'])}:{_taps(delays[:count])}:{_taps(decays[:count])}")]


def _chorus(s):
    d, k, sp, dp = s["delays"], s["decays"], s["speeds"], s["depths"]
    count = min(len(d), len(k), len(sp), len(dp))
    return [("chorus", f"{_n(s['in_gain'])}:{_n(s['out_gain'])}:{_taps(d[:count])}:{_taps(k[:count])}:"
                       f"{_taps(sp[:count])}:{_taps(dp[:count])}")]


def _drive(s):
    kind = s["kind"] if s["kind"] in ("tanh", "atan", "hard") else "tanh"
    out = []
    if s["push"] != 1:
        out.append(("volume", _n(s["push"])))
    out.append(("asoftclip", f"type={kind}" + (f":param={_n(s['amount'])}" if kind != "hard" else "")))
    if s["after"] != 1:
        out.append(("volume", _n(s["after"])))
    return out


# A whisper keeps each sound's loudness but gives it a random phase; robot sets every phase to zero.
_WHISPER = ("afftfilt", "real='hypot(re,im)*cos(6.2832*random(0))':imag='hypot(re,im)*sin(6.2832*random(1))'"
                        ":win_size=1024:overlap=0.75")
_ROBOT = ("afftfilt", "real='hypot(re,im)':imag='0':win_size=1024:overlap=0.75")

BLOCKS: dict[str, tuple[dict[str, tuple], Any]] = {
    "low_cut": ({"hz": (100, 20, 2000)}, lambda s: [("highpass", f"f={_n(s['hz'], 0)}")]),
    "high_cut": ({"hz": (4000, 200, 20000)}, lambda s: [("lowpass", f"f={_n(s['hz'], 0)}")]),
    "band": ({"hz": (1000, 100, 8000), "octaves": (2.0, 0.3, 6.0)},
             lambda s: [("bandpass", f"f={_n(s['hz'], 0)}:width_type=o:w={_n(s['octaves'])}")]),
    "tone": ({"hz": (1000, 40, 16000), "db": (0.0, -12.0, 12.0), "q": (1.0, 0.3, 4.0)},
             lambda s: [("equalizer", f"f={_n(s['hz'], 0)}:t=q:w={_n(s['q'])}:g={_n(s['db'])}")]),
    "echo": ({"delays": ([120], 1, 2000), "decays": ([0.4], 0.0, 0.95), "in_gain": (0.8, 0.0, 1.0),
              "out_gain": (0.6, 0.0, 1.0)}, _echo),
    "chorus": ({"delays": ([30], 1, 100), "decays": ([0.4], 0.0, 1.0), "speeds": ([0.3], 0.05, 10.0),
                "depths": ([2.0], 0.1, 10.0), "in_gain": (0.6, 0.0, 1.0), "out_gain": (0.9, 0.0, 1.0)}, _chorus),
    "flanger": ({"delay": (2.0, 0.0, 30.0), "depth": (3.0, 0.0, 10.0), "speed": (0.5, 0.1, 10.0),
                 "regen": (0.0, -95.0, 95.0)},
                lambda s: [("flanger", f"delay={_n(s['delay'])}:depth={_n(s['depth'])}:speed={_n(s['speed'])}"
                                       f":regen={_n(s['regen'])}")]),
    "phaser": ({"speed": (0.5, 0.1, 2.0), "decay": (0.5, 0.0, 0.99)},
               lambda s: [("aphaser", f"speed={_n(s['speed'])}:decay={_n(s['decay'])}")]),
    "vibrato": ({"hz": (5.0, 0.1, 20.0), "depth": (0.3, 0.0, 1.0)},
                lambda s: [("vibrato", f"f={_n(s['hz'])}:d={_n(s['depth'])}")]),
    "tremolo": ({"hz": (5.0, 0.1, 40.0), "depth": (0.5, 0.0, 1.0)},
                lambda s: [("tremolo", f"f={_n(s['hz'])}:d={_n(s['depth'])}")]),
    "drive": ({"kind": ("tanh",), "amount": (2.0, 0.01, 3.0), "push": (1.0, 0.25, 4.0), "after": (1.0, 0.25, 4.0)},
              _drive),
    "crunch": ({"bits": (8, 1, 24), "samples": (1, 1, 250), "mix": (0.5, 0.0, 1.0), "soft": (True,)},
               lambda s: [("acrusher", f"bits={_n(s['bits'], 0)}:samples={_n(s['samples'], 0)}:mix={_n(s['mix'])}"
                                       + (":mode=log" if s["soft"] else ""))]),
    "buzz": ({"hz": (160, 1, 2000), "depth": (0.45, 0.0, 1.0)},
             lambda s: [("aeval", f"'val(ch)*({_n(1 - s['depth'])}+{_n(s['depth'])}*sin(2*PI*{_n(s['hz'])}*t))'"
                                  ":channel_layout=same")]),
    "shift": ({"hz": (100, -1000, 1000)}, lambda s: [("afreqshift", f"shift={_n(s['hz'])}")]),
    "robot": ({}, lambda s: [_ROBOT]),
    "whisper": ({}, lambda s: [_WHISPER]),
    "clean": ({"db": (12.0, 1.0, 40.0)}, lambda s: [("afftdn", f"nr={_n(s['db'])}:nf=-50:tn=1")]),
    "de_ess": ({"amount": (0.4, 0.0, 1.0)}, lambda s: [("deesser", f"i={_n(s['amount'])}:m=0.5:f=0.25:s=o")]),
    "compress": ({"threshold": (0.1, 0.001, 1.0), "ratio": (3.0, 1.0, 20.0), "attack": (10.0, 0.01, 2000.0),
                  "release": (150.0, 0.01, 9000.0), "makeup": (2.0, 1.0, 64.0)},
                 lambda s: [("acompressor", f"threshold={_n(s['threshold'], 4)}:ratio={_n(s['ratio'])}:attack="
                                            f"{_n(s['attack'])}:release={_n(s['release'])}:makeup={_n(s['makeup'])}")]),
    "limit": ({"level": (0.9, 0.0625, 1.0)}, lambda s: [("alimiter", f"limit={_n(s['level'])}")]),
    "level": ({"gain": (1.0, 0.0, 4.0)}, lambda s: [("volume", _n(s["gain"]))]),
}


def _clean_value(spec: tuple, value: Any) -> Any:
    default = spec[0]
    if len(spec) == 1:  # a word or a yes/no: its default's type, else the default
        return value if type(value) is type(default) else default
    low, high = spec[1], spec[2]
    if isinstance(default, list):
        if not isinstance(value, list):
            return list(default)
        kept = [min(high, max(low, float(v))) for v in value[:4]
                if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)]
        return kept or list(default)
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return default
    return min(high, max(low, value))


def clean_block(raw: Any) -> dict | None:
    """A block as SprigCast runs it: known name, known settings, every number inside its range. None: unknown."""
    if not isinstance(raw, dict) or raw.get("block") not in BLOCKS:
        return None
    specs, _build = BLOCKS[raw["block"]]
    return {"block": raw["block"], **{key: _clean_value(spec, raw.get(key, spec[0])) for key, spec in specs.items()}}


def block_graph(block: dict) -> list[tuple[str, str]]:
    return BLOCKS[block["block"]][1](block)


# Recipes -----------------------------------------------------------------------------------------------------------

@dataclass
class Voice:
    id: str
    name: str
    group: str = "Mine"
    icon: str = "mic"
    color: str = "teal"
    blurb: str = ""
    pitch: float = 0.0
    formant: float = 0.0
    mix: float = 0.0  # how much of the original voice is mixed back in (0: none)
    blocks: list[dict] = field(default_factory=list)
    level: float = 1.0  # after the blocks, so the voice is as loud as the one that went in (LEVELS)

    @property
    def shifts(self) -> bool:
        return abs(self.pitch) > 0.01 or abs(self.formant) > 0.01

    def graph(self) -> list[tuple[str, str]]:
        """The blocks as FFmpeg filters, in order."""
        out: list[tuple[str, str]] = []
        for block in self.blocks:
            out.extend(block_graph(block))
        if abs(self.level - 1.0) > 0.005:
            out.append(("volume", _n(self.level)))
        return out

    def to_json(self) -> dict:
        return {"name": self.name, "group": self.group, "icon": self.icon, "color": self.color, "blurb": self.blurb,
                "pitch": self.pitch, "formant": self.formant, "mix": self.mix, "blocks": self.blocks,
                "level": self.level}


def from_json(data: Any, voice_id: str = "custom") -> Voice:
    """A recipe from a file or a setting, made safe: unknown blocks are left out, numbers kept in range."""
    if isinstance(data, str):
        try:
            data = json.loads(data)
        except ValueError:
            data = {}
    if not isinstance(data, dict):
        data = {}

    def number(key: str, low: float, high: float) -> float:
        value = data.get(key, 0)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            return 0.0
        return float(min(high, max(low, value)))

    def text(key: str, usual: str, longest: int = 60) -> str:
        value = data.get(key)
        return value.strip()[:longest] if isinstance(value, str) and value.strip() else usual

    raw_blocks = data.get("blocks") if isinstance(data.get("blocks"), list) else []
    blocks = [b for b in (clean_block(r) for r in raw_blocks[:MAX_BLOCKS]) if b is not None]
    return Voice(id=voice_id, name=text("name", "My Voice"), group=text("group", "Mine", 30),
                 icon=text("icon", "mic", 30), color=text("color", "teal", 20), blurb=text("blurb", "", 140),
                 pitch=number("pitch", *PITCH_RANGE), formant=number("formant", *FORMANT_RANGE),
                 mix=number("mix", 0.0, 1.0), blocks=blocks,
                 level=number("level", *LEVEL_RANGE) if "level" in data else 1.0)


def _b(name: str, **settings) -> dict:
    block = clean_block({"block": name, **settings})
    assert block is not None, name
    return block


def _v(vid, name, group, icon, color, blurb, pitch=0, formant=0, mix=0.0, blocks=()):
    return Voice(vid, name, group, icon, color, blurb, float(pitch), float(formant), float(mix), list(blocks),
                 LEVELS.get(vid, 1.0))


# Each built-in voice's level: measured, so speech comes out as loud as it went in and its tops no higher (the
# recipes alone ran from 15 dB quieter to 7 dB louder; PC 2026-12-27). tools/voice_levels.py works them out.
LEVELS: dict[str, float] = {
    "deep": 1.07, "high": 1.17, "kid": 0.76, "giant": 2.24, "tiny": 3.15, "whisper": 0.85, "female": 1.03,
    "male": 0.99, "clear": 1.04, "sleepy_sloth": 0.97, "squirrel_rush": 1.36, "wise_owl": 1.9, "frog_croak": 1.08,
    "busy_bee": 0.82, "bear_rumble": 1.07, "mouse_squeak": 1.28, "raccoon_rascal": 0.9, "parrot": 1.64, "pixie": 3.03,
    "dragon": 0.97, "troll": 0.55, "wizard": 4.0, "mermaid": 3.3, "forest_spirit": 1.89, "ghost": 1.18, "demon": 2.02,
    "zombie": 1.32, "haunted_doll": 3.83, "witch": 0.87, "possessed": 4.0, "banshee": 1.56, "shadow_monster": 2.5,
    "cursed_radio": 2.32, "nightmare": 3.32, "robot": 0.85, "retro_robot": 0.68, "alien": 2.34, "space_helmet": 0.94,
    "hologram": 2.04, "cyborg": 1.61, "intergalactic": 2.85, "radio": 1.21, "old_phone": 0.51, "walkie_talkie": 1.13,
    "megaphone": 2.61, "cave": 1.46, "cathedral": 1.22, "in_a_jar": 1.01, "underwater": 0.88, "old_record": 0.83,
    "arcade": 1.27, "stadium": 2.16, "helium": 1.0, "slow_mo": 1.01, "wobbly": 1.3, "choir": 4.0, "echo_echo": 1.14,
    "holiday_elf": 1.67, "snowman": 2.83, "jack_o_lantern": 4.0, "vampire": 1.54, "werewolf": 0.83, "skeleton": 2.55,
    "movie_trailer": 3.92, "superhero": 2.81, "villain": 1.09, "knight": 1.1,
}


GROUPS = ("Basics", "Critters", "Fantasy", "Scary", "Sci-Fi", "Places", "Silly", "Seasonal", "Heroes & Villains")

# The built-in voices (user 2026-12-24: "the voices so far are really good"). Sample clips of each, made with these
# same settings, were checked by the user; keep them as they are unless the user asks.
BUILT_IN: tuple[Voice, ...] = (
    # Basics
    _v("deep", "Deep Voice", "Basics", "deep", "blue", "Much lower and fuller, still clearly you.", -8, -1.5,
       blocks=[_b("tone", hz=110, q=1, db=4)]),
    _v("high", "High Voice", "Basics", "high", "amber", "Much higher, without the chipmunk squeak.", 8, 1.5,
       blocks=[_b("low_cut", hz=160)]),
    _v("kid", "Kid", "Basics", "kid", "rose", "Small, bright and bouncy.", 5.5, 6,
       blocks=[_b("low_cut", hz=200), _b("tone", hz=1200, q=1.5, db=5)]),
    _v("giant", "Giant", "Basics", "giant", "cocoa", "Huge and booming, with a big room around it.", -10, -7,
       blocks=[_b("echo", delays=[90, 170], decays=[0.35, 0.2])]),
    _v("tiny", "Tiny", "Basics", "tiny", "lime", "Pocket-sized, like you shrank.", 9, 9,
       blocks=[_b("low_cut", hz=500), _b("echo", delays=[12], decays=[0.3], out_gain=0.4)]),
    _v("whisper", "Whisper", "Basics", "whisper", "violet", "Every word comes out as a breathy whisper.",
       blocks=[_b("whisper"), _b("low_cut", hz=300), _b("level", gain=2)]),
    _v("female", "Female", "Basics", "female", "magenta", "A lighter, feminine voice that still sounds natural.", 4, 3,
       blocks=[_b("low_cut", hz=140), _b("tone", hz=3200, q=1.2, db=2.5)]),
    _v("male", "Male", "Basics", "male", "teal", "A deeper, masculine voice that still sounds natural.", -3.5, -3.5,
       blocks=[_b("tone", hz=180, q=1, db=2)]),
    _v("clear", "Clear Voice", "Basics", "clear", "green", "Cleans you up: less noise, less hiss, more presence.",
       blocks=[_b("low_cut", hz=90), _b("clean", db=12), _b("de_ess", amount=0.4), _b("tone", hz=250, q=1.2, db=-2),
               _b("tone", hz=4500, q=1.5, db=3), _b("compress", threshold=0.1, ratio=3, attack=10, release=150,
                                                    makeup=2), _b("limit", level=0.9)]),
    # Critters
    _v("sleepy_sloth", "Sleepy Sloth", "Critters", "sloth", "green", "Slow, low and cozy, with a lazy wobble.", -3, -2,
       blocks=[_b("vibrato", hz=1.2, depth=0.25), _b("high_cut", hz=3500)]),
    _v("squirrel_rush", "Squirrel Rush", "Critters", "acorn", "orange", "Quick, squeaky and full of acorn energy.", 9, 5,
       blocks=[_b("tremolo", hz=9, depth=0.25)]),
    _v("wise_owl", "Wise Owl", "Critters", "owl", "amber", "Warm and low, with a soft hoot echoing through the trees.",
       -4, -1, blocks=[_b("high_cut", hz=2600), _b("tone", hz=400, q=1.2, db=5),
                       _b("echo", delays=[260, 520], decays=[0.3, 0.15], out_gain=0.5)]),
    _v("frog_croak", "Frog Croak", "Critters", "frog", "lime", "Ribbity and croaky, from the bottom of the pond.", -6, 2,
       blocks=[_b("tremolo", hz=28, depth=0.6), _b("band", hz=900, octaves=3)]),
    _v("busy_bee", "Busy Bee", "Critters", "bee", "yellow", "Your voice with a buzz running through it.", 3, 3,
       blocks=[_b("buzz", hz=210, depth=0.9), _b("low_cut", hz=250), _b("level", gain=1.5)]),
    _v("bear_rumble", "Bear Rumble", "Critters", "bear", "cocoa", "Deep and growly, like a bear woke up grumpy.", -8, -5,
       blocks=[_b("drive", kind="atan", amount=2), _b("high_cut", hz=3000)]),
    _v("mouse_squeak", "Mouse Squeak", "Critters", "mouse", "rose", "As high as it goes, with a squeaky trill.", 12, 6,
       blocks=[_b("vibrato", hz=11, depth=0.3), _b("low_cut", hz=600)]),
    _v("raccoon_rascal", "Raccoon Rascal", "Critters", "raccoon", "blue", "Nasal, chittery and up to no good.", 3, -2,
       blocks=[_b("band", hz=1400, octaves=2.2), _b("tremolo", hz=14, depth=0.45), _b("level", gain=2)]),
    _v("parrot", "Parrot", "Critters", "parrot", "red", "Bright, and says it twice. Says it twice.", 4, 4,
       blocks=[_b("echo", delays=[70], decays=[0.45], in_gain=0.9), _b("low_cut", hz=250)]),
    # Fantasy
    _v("pixie", "Pixie", "Fantasy", "pixie", "magenta", "Tiny and sparkly, with a shimmer behind it.", 7, 6,
       blocks=[_b("chorus", delays=[25, 40], decays=[0.4, 0.3], speeds=[0.25, 0.4], depths=[2, 1.3]),
               _b("echo", delays=[60, 120], decays=[0.25, 0.15], out_gain=0.5)]),
    _v("dragon", "Dragon", "Fantasy", "flame", "red", "Low and fiery, rumbling through a cave.", -7, -4,
       blocks=[_b("drive", kind="tanh", amount=3), _b("echo", delays=[140, 260], decays=[0.3, 0.2])]),
    _v("troll", "Troll", "Fantasy", "troll", "green", "Big body, small head: thick, honky and grumbling.", -6, 5,
       blocks=[_b("tone", hz=550, q=2, db=9), _b("drive", kind="tanh", amount=2), _b("high_cut", hz=3800)]),
    _v("wizard", "Wizard", "Fantasy", "wizard", "violet", "Wise and swirly, with a magic echo.", -2, -1,
       blocks=[_b("phaser", speed=0.4, decay=0.5), _b("echo", delays=[180, 360], decays=[0.3, 0.15])]),
    _v("mermaid", "Mermaid", "Fantasy", "shell", "teal", "Bubbly and wavy, as if under the sea.", 3, 2,
       blocks=[_b("high_cut", hz=1100), _b("vibrato", hz=4, depth=0.3), _b("phaser", speed=0.8)]),
    _v("forest_spirit", "Forest Spirit", "Fantasy", "mushroom", "lime", "Soft and airy, echoing through the woods.",
       2, 1, 0.35, [_b("echo", delays=[300, 600, 900], decays=[0.35, 0.22, 0.12], out_gain=0.8),
                    _b("low_cut", hz=200)]),
    # Scary
    _v("ghost", "Ghost", "Scary", "ghost", "slate", "A haunting whisper that drifts and echoes.", 1, 0, 0.25,
       [_b("whisper"), _b("vibrato", hz=0.8, depth=0.4),
        _b("echo", delays=[400, 800], decays=[0.4, 0.25], out_gain=0.8), _b("level", gain=2)]),
    _v("demon", "Demon", "Scary", "demon", "red", "Very deep, gritty and doubled, like a movie monster.", -12, -6, 0.3,
       [_b("drive", kind="atan", amount=3), _b("echo", delays=[60, 130], decays=[0.3, 0.2])]),
    _v("zombie", "Zombie", "Scary", "zhand", "lime", "Crunchy, slow and moaning.", -5, -1,
       blocks=[_b("vibrato", hz=1, depth=0.6), _b("crunch", bits=5, mix=0.7), _b("tremolo", hz=3, depth=0.5),
               _b("high_cut", hz=2600)]),
    _v("haunted_doll", "Haunted Doll", "Scary", "doll", "magenta", "A tiny toy speaker, hollow and a little too sweet.",
       5, 7, blocks=[_b("band", hz=1900, octaves=1.8), _b("vibrato", hz=1.5, depth=0.5),
                     _b("phaser", speed=1.5, decay=0.6), _b("echo", delays=[35], decays=[0.4], out_gain=0.5),
                     _b("level", gain=1.8)]),
    _v("witch", "Witch", "Scary", "cauldron", "green", "Screechy, cackly and shaky over a bubbling pot.", 4, -2,
       blocks=[_b("tone", hz=3000, q=1.5, db=9), _b("drive", kind="atan", amount=2.5),
               _b("vibrato", hz=7, depth=0.45), _b("low_cut", hz=350)]),
    _v("possessed", "Possessed", "Scary", "possessed", "orange", "Two voices at once, one far too deep.", -10, -6, 0.5,
       [_b("drive", kind="atan", amount=2), _b("phaser", speed=0.3, decay=0.6),
        _b("echo", delays=[120, 260], decays=[0.3, 0.2], out_gain=0.7)]),
    _v("banshee", "Banshee", "Scary", "banshee", "teal", "A high, wailing cry that echoes away.", 7, 4,
       blocks=[_b("vibrato", hz=5, depth=0.5),
               _b("echo", delays=[300, 600, 900], decays=[0.4, 0.28, 0.16], out_gain=0.85), _b("low_cut", hz=300)]),
    _v("shadow_monster", "Shadow Monster", "Scary", "shadow", "violet", "Deep and swirling, from the dark corner.", -9, -5,
       blocks=[_b("flanger", delay=5, depth=6, speed=0.15, regen=50), _b("high_cut", hz=2500),
               _b("echo", delays=[200, 450], decays=[0.35, 0.2], out_gain=0.8)]),
    _v("cursed_radio", "Cursed Radio", "Scary", "cursedradio", "amber", "A crackling broadcast that keeps cutting out.",
       blocks=[_b("low_cut", hz=500), _b("high_cut", hz=3000), _b("tremolo", hz=6, depth=0.9),
               _b("crunch", bits=7, mix=0.5), _b("echo", delays=[400], decays=[0.3], out_gain=0.7)]),
    _v("nightmare", "Nightmare", "Scary", "moon", "blue", "Slow, warped and dreamlike. Wake up.", -5, -3,
       blocks=[_b("vibrato", hz=0.6, depth=0.5), _b("phaser", speed=0.2, decay=0.7),
               _b("echo", delays=[350, 700], decays=[0.4, 0.25], out_gain=0.85)]),
    # Sci-Fi
    _v("robot", "Robot", "Sci-Fi", "robot", "green", "Flat, buzzing robot speech.",
       blocks=[_b("robot"), _b("level", gain=3)]),
    _v("retro_robot", "Retro Robot", "Sci-Fi", "tvbot", "orange", "Old sci-fi movie robot, crunchy and buzzy.",
       blocks=[_b("buzz", hz=45, depth=1), _b("crunch", bits=8, samples=3, mix=0.6, soft=False), _b("level", gain=2)]),
    _v("alien", "Alien", "Sci-Fi", "alien", "lime", "Shifted and wobbling, from another planet.",
       blocks=[_b("shift", hz=120), _b("vibrato", hz=6, depth=0.4),
               _b("echo", delays=[20], decays=[0.3], out_gain=0.5)]),
    _v("space_helmet", "Space Helmet", "Sci-Fi", "helmet", "blue", "A crackly call from inside a spacesuit.",
       blocks=[_b("band", hz=1700, octaves=1.6), _b("crunch", bits=7, mix=0.35),
               _b("echo", delays=[9, 18], decays=[0.6, 0.4], in_gain=0.9, out_gain=0.8), _b("level", gain=1.8)]),
    _v("hologram", "Hologram", "Sci-Fi", "hologram", "teal", "Shimmery and swirling, like a message from far away.", 2, 1,
       blocks=[_b("flanger", delay=2, depth=3, speed=0.6),
               _b("chorus", delays=[30], decays=[0.4], speeds=[0.3], depths=[2])]),
    _v("cyborg", "Cyborg", "Sci-Fi", "cyborg", "red", "Half you, half machine.", -3, -2, 0.35,
       [_b("robot"), _b("buzz", hz=70, depth=0.6), _b("level", gain=3)]),
    _v("intergalactic", "Intergalactic", "Sci-Fi", "planet", "violet", "Floating through space, wide and shimmering.",
       2, 1, blocks=[_b("shift", hz=35), _b("flanger", delay=3, depth=4, speed=0.25, regen=40),
                     _b("echo", delays=[180, 360, 540], decays=[0.35, 0.22, 0.12], out_gain=0.7),
                     _b("chorus", delays=[25], decays=[0.4], speeds=[0.3], depths=[1.5])]),
    # Places
    _v("radio", "Radio", "Places", "radio", "amber", "A warm old radio show, squashed and a little fuzzy.",
       blocks=[_b("low_cut", hz=250), _b("high_cut", hz=3800), _b("tone", hz=2000, q=1, db=4),
               _b("compress", threshold=0.05, ratio=8, attack=3, release=80, makeup=3),
               _b("drive", kind="tanh", amount=1.5)]),
    _v("old_phone", "Old Phone", "Places", "deskphone", "orange", "A thin, honky phone call from 1995.",
       blocks=[_b("band", hz=1700, octaves=0.9), _b("tone", hz=1800, q=3, db=10), _b("crunch", bits=8, mix=0.5),
               _b("level", gain=2)]),
    _v("walkie_talkie", "Walkie-Talkie", "Places", "walkie", "green", "Squashed, gritty and breaking up. Over.",
       blocks=[_b("low_cut", hz=900), _b("high_cut", hz=2300), _b("drive", kind="hard", push=4, after=0.5),
               _b("crunch", bits=6, samples=5, mix=0.8, soft=False), _b("tremolo", hz=11, depth=0.35)]),
    _v("megaphone", "Megaphone", "Places", "megaphone", "red", "Loud, harsh and bouncing off buildings.",
       blocks=[_b("low_cut", hz=650), _b("high_cut", hz=4200), _b("drive", kind="atan", amount=3, push=3, after=0.5),
               _b("echo", delays=[120], decays=[0.2], out_gain=0.4)]),
    _v("cave", "Cave", "Places", "cave", "cocoa", "Your words bounce back from a big cave.",
       blocks=[_b("echo", delays=[110, 230, 380], decays=[0.45, 0.3, 0.18], out_gain=0.7)]),
    _v("cathedral", "Cathedral", "Places", "cathedral", "violet", "Long, soft echo in a huge stone hall.",
       blocks=[_b("echo", delays=[250, 500, 800, 1200], decays=[0.4, 0.3, 0.2, 0.12], out_gain=0.85),
               _b("high_cut", hz=6000)]),
    _v("in_a_jar", "In a Jar", "Places", "jar", "teal", "Muffled and boxy, as if trapped in a jar.",
       blocks=[_b("high_cut", hz=1500), _b("echo", delays=[4, 7], decays=[0.6, 0.4], in_gain=0.9, out_gain=0.8),
               _b("level", gain=1.3)]),
    _v("underwater", "Underwater", "Places", "underwater", "blue", "Muffled and wobbling under the water.",
       blocks=[_b("high_cut", hz=650), _b("vibrato", hz=2.5, depth=0.35), _b("level", gain=1.8)]),
    _v("old_record", "Old Record", "Places", "gramophone", "yellow", "Warbling in and out of tune, like a warped old record.",
       1, 0, blocks=[_b("vibrato", hz=0.8, depth=0.9), _b("low_cut", hz=350), _b("high_cut", hz=3000),
                     _b("tone", hz=900, q=1, db=5), _b("tremolo", hz=6.5, depth=0.2)]),
    _v("arcade", "Arcade 8-Bit", "Places", "joystick", "magenta", "Crunchy pixel sound from an old game console.", 3, 0,
       blocks=[_b("crunch", bits=5, samples=6, mix=0.85, soft=False), _b("high_cut", hz=5000)]),
    _v("stadium", "Stadium Announcer", "Places", "stadium", "lime", "Big, loud and echoing round the stadium.", -1, -1,
       blocks=[_b("low_cut", hz=300), _b("drive", kind="atan", amount=2),
               _b("echo", delays=[300, 620], decays=[0.3, 0.18], out_gain=0.5)]),
    # Silly
    _v("helium", "Helium Balloon", "Silly", "balloon", "rose", "Same pitch, squeaky throat: the real helium sound.",
       2, 11),
    _v("slow_mo", "Slow-Mo", "Silly", "snail", "green", "Deep, droopy and dragged out, like slow motion.", -9, -9,
       blocks=[_b("vibrato", hz=0.5, depth=0.5), _b("high_cut", hz=2800)]),
    _v("wobbly", "Wobbly", "Silly", "jelly", "yellow", "Your voice on a jelly that won't stop wobbling.",
       blocks=[_b("vibrato", hz=4.5, depth=1), _b("tremolo", hz=4.5, depth=0.5)]),
    _v("choir", "Choir of You", "Silly", "choir", "blue", "A choir in harmony, every one of them you.", 4, 0, 0.5,
       [_b("chorus", in_gain=0.5, delays=[40, 55, 70], decays=[0.4, 0.35, 0.3], speeds=[0.25, 0.35, 0.3],
           depths=[2, 2.3, 1.7]), _b("echo", delays=[90], decays=[0.25], out_gain=0.7)]),
    _v("echo_echo", "Echo Echo", "Silly", "echo", "teal", "Echo... echo... echo...",
       blocks=[_b("echo", delays=[333, 666, 999], decays=[0.5, 0.33, 0.2], in_gain=0.9, out_gain=0.8)]),
    # Seasonal
    _v("holiday_elf", "Holiday Elf", "Seasonal", "elf", "green", "Bright and jingly, helping in the workshop.", 7, 5,
       blocks=[_b("flanger", delay=0.5, depth=1, speed=2, regen=80), _b("tone", hz=5000, q=1, db=5),
               _b("low_cut", hz=250)]),
    _v("snowman", "Snowman", "Seasonal", "snowman", "blue", "Icy, glassy and a little chilly.", 2, -2,
       blocks=[_b("flanger", delay=1, depth=2, speed=0.3, regen=70), _b("tone", hz=6000, q=1, db=7),
               _b("low_cut", hz=300), _b("echo", delays=[25, 50], decays=[0.4, 0.25], out_gain=0.6)]),
    _v("jack_o_lantern", "Jack-o'-Lantern", "Seasonal", "pumpkin", "orange",
       "Hollow and glowing, from inside a carved pumpkin.", -4, -1,
       blocks=[_b("phaser", speed=0.5, decay=0.5), _b("high_cut", hz=3500),
               _b("echo", delays=[50, 110], decays=[0.35, 0.2])]),
    _v("vampire", "Vampire", "Seasonal", "vampire", "red", "Smooth, deep and echoing round the castle.", -3, -2,
       blocks=[_b("tone", hz=150, q=1, db=3), _b("vibrato", hz=4, depth=0.15),
               _b("echo", delays=[250, 500], decays=[0.3, 0.18], out_gain=0.8)]),
    _v("werewolf", "Werewolf", "Seasonal", "wolf", "cocoa", "Growling and rough, mid-change under the moon.", -6, -3,
       blocks=[_b("buzz", hz=38, depth=0.75), _b("drive", kind="atan", amount=3), _b("high_cut", hz=3200),
               _b("level", gain=1.5)]),
    _v("skeleton", "Skeleton", "Seasonal", "skull", "violet", "Thin and rattling, bones and all.", 3, 1,
       blocks=[_b("low_cut", hz=500), _b("tremolo", hz=22, depth=0.7),
               _b("echo", delays=[15], decays=[0.5], in_gain=0.9)]),
    # Heroes & Villains
    _v("movie_trailer", "Movie Trailer", "Heroes & Villains", "popcorn", "amber", "In a world... big, deep and dramatic.",
       -3, -2, blocks=[_b("tone", hz=120, q=1, db=4), _b("compress", threshold=0.08, ratio=4, attack=5, release=120,
                                                          makeup=2.5), _b("echo", delays=[90], decays=[0.15], out_gain=0.4)]),
    _v("superhero", "Superhero", "Heroes & Villains", "heromask", "blue", "Bold and bright, ready to save the day.", -2, -1,
       blocks=[_b("tone", hz=3000, q=1.5, db=3), _b("compress", threshold=0.1, ratio=3, makeup=2),
               _b("echo", delays=[150, 300], decays=[0.25, 0.12], out_gain=0.5)]),
    _v("villain", "Villain", "Heroes & Villains", "villain", "violet", "Dark, smooth and up to something.", -4, -3,
       blocks=[_b("tone", hz=200, q=1, db=3), _b("drive", kind="tanh", amount=1.5),
               _b("echo", delays=[220, 440], decays=[0.3, 0.18], out_gain=0.8)]),
    _v("knight", "Knight in Armor", "Heroes & Villains", "knight", "teal", "Speaking from inside a metal helmet.", -1, -1,
       blocks=[_b("high_cut", hz=2800), _b("echo", delays=[6, 11], decays=[0.55, 0.35], in_gain=0.9, out_gain=0.7),
               _b("level", gain=1.3)]),
)

BY_ID: dict[str, Voice] = {v.id: v for v in BUILT_IN}
CUSTOM = "custom"


def voice_for(settings: dict) -> Voice | None:
    """The voice a filter's settings pick: a built-in one by id, or its own recipe (Make a Voice). None: no voice."""
    vid = str(settings.get("voice") or "")
    if vid == CUSTOM:
        return from_json(settings.get("recipe") or {}, CUSTOM)
    return BY_ID.get(vid)


def fallback_pitch(semitones: float) -> list[tuple[str, str]]:
    """The old way to move pitch, for an engine without the voice step: play faster or slower (asetrate), then stretch
    back to the same length (atempo). The voice's character moves with the pitch."""
    if abs(semitones) < 0.01:
        return []
    ratio = 2 ** (semitones / 12)
    out = [("asetrate", f"{48000 * ratio:.1f}"), ("aresample", "48000")]
    tempo = 1 / ratio
    while tempo < 0.5:  # atempo takes 0.5 to 2 at a time on older FFmpeg
        out.append(("atempo", "0.5"))
        tempo /= 0.5
    while tempo > 2.0:
        out.append(("atempo", "2"))
        tempo /= 2.0
    out.append(("atempo", f"{tempo:.5f}"))
    return out
