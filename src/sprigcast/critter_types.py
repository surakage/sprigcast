"""Village Critter types: which type is strong against which (user 2026-12-25: "there type strength and weakness",
"icons to represent types and weakness chart").

Seven types, the ones village.json already gives each critter ("Moss", or two as "Brook / Night"). Every type is
strong against two others and weak to two others, so the chart is even and nobody has to learn an exception:

    the ring    Brook > Ember > Moss > Stone > Spirit > Night > Bloom > Brook
    the star    each type also beats the one three steps on in that ring (Brook > Stone, Ember > Spirit, ...)

The list itself is store/assets/critters/types.json (the guide website reads the same file); each pairing has a
plain reason there (REASONS), which is what the chart and the guide show. This module only says who
beats whom; it changes no game by itself. Icons: store/assets/critters/types/<type>.svg (drawn here, own art).
"""
from __future__ import annotations

import json
from pathlib import Path

FOLDER = Path(__file__).parent / "store" / "assets" / "critters"
_FILE = json.loads((FOLDER / "types.json").read_text("utf-8"))  # the one list the games and the guide website share
TYPES = tuple(t["name"] for t in _FILE["types"])  # the order the chart and lists show them in
COLORS = {t["name"]: t["color"] for t in _FILE["types"]}
ABOUT = {t["name"]: t["about"] for t in _FILE["types"]}
STRONG = {kind: tuple(beats) for kind, beats in _FILE["strong"].items()}
WEAK = {kind: tuple(other for other in TYPES if kind in STRONG[other]) for kind in TYPES}
REASONS = {(kind, other): why for kind, beats in _FILE["strong"].items() for other, why in beats.items()}
# for a game that wants numbers: an attack on a type it beats, or loses to
STRONG_TIMES, WEAK_TIMES = float(_FILE["times"]["strong"]), float(_FILE["times"]["weak"])
ICONS = FOLDER / "types"


def types_of(kind: str) -> tuple[str, ...]:
    """A critter's types from village.json's words: "Moss" -> ("Moss",), "Brook / Night" -> ("Brook", "Night")."""
    return tuple(part for part in (p.strip().title() for p in str(kind).split("/")) if part in STRONG)


def strong_against(kind: str) -> tuple[str, ...]:
    """Every type this critter beats (either of its types beats it), in chart order. Never one of its own types:
    a Moss / Stone critter is even with Moss and with Stone, though Moss beats Stone."""
    mine = types_of(kind)
    return tuple(t for t in TYPES if t not in mine and any(t in STRONG[m] for m in mine))


def weak_to(kind: str) -> tuple[str, ...]:
    """Every type that beats this critter, in chart order. A second type covers a weakness when it beats that type
    itself (a Brook / Night critter is not weak to Bloom: its Night half beats Bloom)."""
    mine = types_of(kind)
    return tuple(t for t in TYPES if t not in mine and any(t in WEAK[m] for m in mine)
                 and not any(t in STRONG[m] for m in mine))


def neutral_to(kind: str) -> tuple[str, ...]:
    """Every type that is neither: an even matchup for this critter, in chart order (its own types among them)."""
    strong, weak = strong_against(kind), weak_to(kind)
    return tuple(t for t in TYPES if t not in strong and t not in weak)


def times(attacker: str, defender: str) -> float:
    """How hard `attacker`'s move lands on `defender` (both as village.json words): STRONG_TIMES, 1.0 or WEAK_TIMES.
    The attacker's best type counts."""
    theirs, best = types_of(defender), 0.0
    for mine in types_of(attacker) or ("",):
        if mine in theirs:  # a type the defender is itself: even
            got = 1.0
        elif any(t in STRONG.get(mine, ()) for t in theirs) and not any(mine in STRONG[t] for t in theirs):
            got = STRONG_TIMES
        elif any(mine in STRONG[t] for t in theirs) and not any(t in STRONG.get(mine, ()) for t in theirs):
            got = WEAK_TIMES
        else:
            got = 1.0
        best = max(best, got)
    return best or 1.0


def icon(kind: str) -> Path:
    """The picture of one type (a round badge, 64 x 64 SVG)."""
    return ICONS / f"{kind.strip().lower()}.svg"
