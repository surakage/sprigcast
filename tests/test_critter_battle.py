"""Village Critter battle data: every critter has stats and a moveset that makes sense, and the sums behave."""
import json

from sprigcast import critter_battle as cb
from sprigcast import critter_growth, critter_types

ROWS = json.loads((critter_types.FOLDER / "village.json").read_text("utf-8"))


def test_every_move_is_whole_and_every_type_has_six():
    moves = cb.moves()
    assert len(moves) == 50
    for name, move in moves.items():
        assert move["type"] == "Plain" or move["type"] in critter_types.TYPES, name
        assert move["kind"] in ("strike", "guard", "boost", "swift", "heal", "weaken"), name
        assert (move["power"] > 0) == (move["kind"] == "strike") and move["about"].endswith("."), name
        assert move["plays"] in ("punch", "guard", "dodge", "cheer", "wave", "sleep", "finisher"), name
    for kind in critter_types.TYPES:
        assert sum(move["type"] == kind for move in moves.values()) == 6, kind


def test_every_critter_has_stats_and_learns_moves_of_its_own_types_in_level_order():
    for num, name, _rarity, kind, stage, _entry, _weight in ROWS:
        stats, learns = cb.base_stats(num), cb.learns(num)
        assert len(stats) == 4 and all(20 <= value <= 200 for value in stats), name
        assert [at for at, _ in learns] == sorted(at for at, _ in learns) and learns[0][0] == 1, name
        assert len({move for _, move in learns}) == len(learns) and all(move in cb.moves() for _, move in learns), name
        for mine in critter_types.types_of(kind):
            assert any(cb.moves()[move]["type"] == mine for _, move in learns), (name, mine)
        assert {cb.moves()[move]["type"] for _, move in learns} <= {"Plain", *critter_types.types_of(kind)}, name
        for level in (1, 5, 20, 50, 100):
            known = cb.moves_at(num, level)
            assert 2 <= len(known) <= cb.KNOWS and any(cb.moves()[m]["kind"] == "strike" for m in known), (name, level)
        if stage == "Guardian":
            assert sum(stats) >= 430, name


def test_a_family_grows_stronger_and_keeps_what_it_learnt():
    for num, grows in critter_growth.GROWS.items():
        assert sum(cb.base_stats(num + 1)) > sum(cb.base_stats(num)), num
        before = [pair for pair in cb.learns(num) if pair[0] <= grows]
        assert all(pair in cb.learns(num + 1) for pair in before), num  # growing never loses a move
    assert cb.stats_at(1, 40)[0] > cb.stats_at(1, 20)[0] > cb.stats_at(1, 5)[0]


def test_damage_follows_level_type_and_luck():
    plain = cb.damage("Splash", 20, 50, 50, "Brook", "Moss")
    assert cb.damage("Splash", 20, 50, 50, "Brook", "Ember") > plain > cb.damage("Splash", 20, 50, 50, "Brook", "Bloom")
    assert cb.damage("Splash", 40, 50, 50, "Brook", "Moss") > plain > cb.damage("Splash", 20, 50, 50, "Night", "Moss")
    assert cb.damage("Splash", 20, 50, 50, "Brook", "Moss", 1.0) >= plain >= cb.damage("Splash", 20, 50, 50, "Brook", "Moss", -1.0)
    assert cb.damage("Ripple Guard", 20, 50, 50, "Brook", "Moss") == 0 and cb.damage("Nope", 20, 50, 50, "Brook", "Moss") == 0
    assert cb.damage("Splash", 20, 50, 50, "Brook", "Moss", 0.0, True) > plain  # a lucky hit
    # an even fight lasts a handful of turns at any level, not one and not twenty
    for num, level in ((1, 5), (1, 20), (3, 60), (3, 100), (6, 40)):
        health, power, guard, _ = cb.stats_at(num, level)
        best = max(cb.damage(move, level, power, guard, "Moss", "Brook") for move in cb.moves_at(num, level))
        assert 3 <= health / best <= 10, (num, level, health / best)

def test_a_critter_picks_a_sensible_move_for_itself():
    known = ["Splash", "Ripple Guard", "Water Jet", "Catnap"]
    assert cb.pick(known, "Brook", "Ember") == "Water Jet"  # its hardest strike
    assert cb.pick(known, "Brook", "Ember", health=0.2, roll=0.1) == "Catnap"  # hurt: it rests
    assert cb.pick(known, "Brook", "Ember", health=0.2, roll=0.1, used=("Catnap", "Catnap")) == "Water Jet"
    assert cb.pick(known, "Brook", "Ember", roll=0.9) == "Ripple Guard" and cb.pick(known, "Brook", "Ember", roll=0.9, used=("Ripple Guard",)) == "Water Jet"
    assert cb.pick(["Headbutt", "Spark"], "Ember", "Brook") == "Headbutt" and cb.pick(["Headbutt", "Spark"], "Ember", "Moss") == "Spark"
    assert cb.pick([], "Ember", "Moss") == ""
