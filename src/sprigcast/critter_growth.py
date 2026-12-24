"""The levels the Village Critters grow and turn up at: one table for Critter Catch (the level a wild one comes at) and
the partner critters (the level a form grows into its next), so the two can never disagree.

(user 2026-12-24) "Levels should be set n can't change" and "each as different levels to evolve not set one specific
level": every family grows at its own levels, the same for every streamer, and nothing here is a setting. The families
are village.json's own order: a form that grows is followed by the form it grows into (number + 1).
"""

from __future__ import annotations

# number -> the level that form grows into the next one (Fennel, Starter Critter Office). A number not here is a last
# form, a critter that never grows, or a Guardian.
GROWS: dict[int, int] = {
    1: 16, 2: 36, 4: 16, 5: 36, 7: 16, 8: 36, 10: 14, 11: 36, 13: 16, 14: 32, 16: 18, 17: 35, 19: 13, 20: 31, 22:
    15, 23: 34, 25: 17, 26: 37, 28: 12, 29: 33, 31: 14, 32: 36, 34: 16, 35: 32, 37: 18, 38: 35, 40: 13, 41: 31, 43:
    15, 44: 34, 46: 17, 47: 37, 49: 12, 50: 33, 52: 14, 53: 36, 55: 16, 56: 32, 58: 18, 59: 35, 61: 13, 62: 31, 64:
    15, 65: 34, 67: 17, 68: 37, 70: 12, 71: 33, 73: 14, 74: 36, 76: 16, 77: 32, 79: 18, 80: 35, 82: 13, 83: 31, 85:
    15, 86: 34, 88: 17, 89: 37, 91: 12, 92: 33, 94: 14, 95: 36, 97: 16, 98: 32, 100: 21, 102: 24, 104: 20, 106: 23,
    108: 19, 110: 22, 112: 18, 114: 21, 116: 24, 118: 20, 120: 23, 122: 19, 124: 22, 126: 18, 128: 21, 130: 24, 132:
    20, 134: 23}
STAGES = {"Sprout": (2, 14), "Bloomed": (15, 29), "Elder": (30, 45), "Never grows": (5, 40), "Guardian": (50, 50)}
ELDER_SPAN = 12  # an Elder turns up from the level its Bloomed grows at to this many above


def grows_at(num: int) -> int | None:
    """The level this form grows into its next one; None when it doesn't."""
    return GROWS.get(int(num))


def wild_range(num: int, stage: str) -> tuple[int, int]:
    """The lowest and highest level a wild one turns up at: never past the level it would have grown at, never under
    the level the form before it grows at. One with no family in the table gets its stage's plain range."""
    num = int(num)
    low, high = STAGES.get(stage) or STAGES["Never grows"]
    own, before = GROWS.get(num), GROWS.get(num - 1)
    if stage == "Sprout" and own:
        return low, max(low, own - 1)
    if stage == "Bloomed" and before:
        return before, max(before, own - 1) if own else max(high, before + 8)
    if stage == "Elder" and before:
        return before, before + ELDER_SPAN
    return low, high
