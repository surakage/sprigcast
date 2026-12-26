"""Village Critter battle data: every critter has stats and a moveset that makes sense, and the sums behave."""
import json

from sprigcast import critter_battle as cb
from sprigcast import critter_growth, critter_types

ROWS = json.loads((critter_types.FOLDER / "village.json").read_text("utf-8"))


def test_every_move_is_whole_and_every_type_has_six():
    moves = cb.moves()
    assert sum("only" not in move for move in moves.values()) == 50
    for name, move in moves.items():
        assert move["type"] == "Plain" or move["type"] in critter_types.TYPES, name
        assert move["kind"] in ("strike", "guard", "boost", "swift", "heal", "weaken"), name
        assert (move["power"] > 0) == (move["kind"] == "strike") and move["about"].endswith("."), name
        assert move["plays"] in ("punch", "guard", "dodge", "cheer", "wave", "sleep", "finisher"), name
    for kind in critter_types.TYPES:
        assert sum(move["type"] == kind and "only" not in move for move in moves.values()) == 6, kind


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
        before = [pair for pair in cb.learns(num) if pair[0] <= grows and pair[1] != cb.signature(num)]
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


def test_a_strong_move_has_few_uses():
    moves = cb.moves()
    for name, move in moves.items():
        assert 5 <= cb.uses(name) <= 30, name
    strikes = sorted((m for m in moves.values() if m["kind"] == "strike"), key=lambda m: m["power"])
    assert [m["uses"] for m in strikes] == sorted((m["uses"] for m in strikes), reverse=True)  # stronger: never more
    assert cb.uses("Tackle") == 30 and cb.uses("Ancient Grove") == 5 and cb.uses("No Such Move") == 0


def test_an_effect_comes_from_a_strong_typed_strike_and_is_shaken_off():
    effects, moves = cb.effects(), cb.moves()
    assert list(effects) == ["Singed", "Chilled", "Soaked", "Tangled", "Dazed", "Drowsy", "Spooked"]  # the user's list
    for name, effect in effects.items():
        assert 0 < effect["shake"] < 1 and effect["about"].endswith(".") and "{critter}" in effect["got"], name
        assert "{critter}" in effect["over"], name
        assert any(key in effect for key in ("health", "power", "guard", "speed", "skip", "miss")), name
    left = set()
    for name, move in moves.items():
        if "effect" in move:
            assert move["kind"] == "strike" and move["type"] != "Plain" and move["effect"] in effects, name
            assert 0 < move["odds"] <= 0.3, name
            left.add(move["effect"])
    assert left == set(effects)  # every effect has a move that leaves it
    assert cb.effect_of("Fire Slam", "Moss", 0.0) == "Singed" and cb.effect_of("Fire Slam", "Moss", 0.9) == ""
    assert cb.effect_of("Fire Slam", "Ember / Stone", 0.0) == ""  # never on a foe of the strike's own type
    assert cb.effect_of("Flood Surge", "Ember", 0.0) == "Chilled" and cb.effect_of("Riptide", "Ember", 0.0) == "Soaked"
    assert cb.effect_of("Tackle", "Moss", 0.0) == "" and cb.effect_of("Spark", "Moss", 0.0) == ""
    assert cb.shakes_off("Singed", 0, 0.2) and not cb.shakes_off("Singed", 0, 0.3)
    assert cb.shakes_off("Singed", 50, 0.45)  # a strong bond helps
    assert not cb.shakes_off("Singed", 1000, 0.8) and cb.shakes_off("No Such Effect")


def test_every_critter_has_one_signature_move_nobody_else_learns():
    own = {num: cb.signature(num) for num, *_rest in ROWS}
    assert all(own.values()) and len(set(own.values())) == len(ROWS) == 151
    for num, name, _rarity, kind, stage, _entry, _weight in ROWS:
        move = cb.moves()[own[num]]
        assert move["only"] == num and move["kind"] == "strike" and move["type"] in critter_types.types_of(kind), name
        assert move["look"] in ("throw", "swipe", "spray", "drop", "rush", "storm") and move["effect"] in cb.effects(), name
        assert [m for _, m in cb.learns(num)].count(own[num]) == 1, name
        for other, *_ in ROWS:
            assert other == num or own[num] not in [m for _, m in cb.learns(other)], (name, other)
        at = next(level for level, m in cb.learns(num) if m == own[num])
        assert own[num] in cb.moves_at(num, at), name  # it knows it the moment it reaches the level
    grown = {"Sprout": 60, "Bloomed": 75, "Elder": 90, "Never grows": 80, "Guardian": 120}
    assert all(cb.moves()[own[num]]["power"] == grown[stage] for num, _n, _r, _k, stage, *_ in ROWS)


def test_a_critter_thinks_its_turn_through():
    def side(num, level, health=None, **more):
        full, power, guard, speed = cb.stats_at(num, level)
        return {"types": ROWS[num - 1][3], "level": level, "power": power, "guard": guard, "speed": speed,
                "health": full if health is None else health, "full": full, **more}

    known = ["Splash", "Water Jet", "Flood Surge", "Catnap"]
    me, foe = side(8, 40), side(5, 40, moves=["Spark", "Flame Burst"])
    assert cb.plan(known, me, foe) == "Flood Surge"  # full health ahead: the fewest turns
    assert cb.plan(known, me, {**foe, "health": 12}) == "Splash"  # any strike ends it: the common one, the rare one kept
    assert cb.plan(known, me, {**foe, "health": 12}, left={"Splash": 0}) == "Water Jet"
    assert cb.plan(known, me, foe, left={"Flood Surge": 0}) == "Water Jet"  # a move with no uses left is never picked
    assert cb.plan(known, {**me, "health": 40}, foe) == "Catnap"  # hurt, and the rest gives more than the foe takes
    assert cb.plan(known, {**me, "health": 40}, {**foe, "health": 12}) == "Splash"  # ...but not when it can end it
    assert cb.plan(known, {**me, "health": 40}, foe, used=("Catnap", "Catnap")) == "Flood Surge"
    assert cb.plan(known, me, foe) == cb.plan(known, me, foe) and cb.plan([], me, foe) == ""  # no dice
    assert cb.plan(["Warm Up", "Brace"], me, foe) in ("Warm Up", "Brace")  # no strike: still a move
    for num, name, *_ in ROWS:  # every critter, at a few levels, picks one of its own usable moves
        for level in (5, 25, 50):
            four = cb.moves_at(num, level)
            assert cb.plan(four, side(num, level), side(5, level, moves=cb.moves_at(5, level))) in four, name

