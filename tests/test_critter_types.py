"""Village Critter types: an even chart, a reason and an icon for every pairing, and every critter has a type."""
import json
from pathlib import Path

from sprigcast import critter_types as ct

VILLAGE = Path(ct.__file__).parent / "store" / "assets" / "critters" / "village.json"


def test_every_type_is_strong_against_two_and_weak_to_two():
    assert sorted(ct.TYPES) == sorted(ct.STRONG) == sorted(ct.COLORS) == sorted(ct.ABOUT)
    for kind in ct.TYPES:
        assert len(ct.STRONG[kind]) == 2 and len(ct.WEAK[kind]) == 2 and kind not in ct.STRONG[kind]
        for other in ct.STRONG[kind]:
            assert kind not in ct.STRONG[other]  # never both ways
            assert ct.REASONS[(kind, other)].endswith(".")
        assert ct.icon(kind).read_text("utf-8").startswith("<svg ")
    assert len(ct.REASONS) == 14


def test_two_types_share_strengths_and_cover_weaknesses():
    assert ct.strong_against("Moss") == ("Stone", "Night") and ct.weak_to("Moss") == ("Bloom", "Ember")
    assert ct.strong_against("Brook / Night") == ("Bloom", "Ember", "Stone")
    assert ct.neutral_to("Moss") == ("Moss", "Brook", "Spirit") and ct.neutral_to("Brook / Night") == ("Brook", "Night")
    assert ct.weak_to("Brook / Night") == ("Moss", "Spirit")  # Night beats Bloom, so Bloom is no weakness
    # never strong against or weak to a type it is itself (Moss beats Stone, yet a Moss / Stone critter is even with both)
    assert ct.strong_against("Moss / Stone") == ("Bloom", "Night", "Spirit") and ct.weak_to("Moss / Stone") == ("Brook", "Ember")
    assert ct.neutral_to("Moss / Stone") == ("Moss", "Stone") and ct.times("Moss", "Moss / Stone") == 1.0
    assert ct.times("Brook", "Ember") == ct.STRONG_TIMES and ct.times("Ember", "Brook") == ct.WEAK_TIMES
    assert ct.times("Moss", "Brook") == 1.0 and ct.times("", "Brook") == 1.0 and ct.types_of("Sky") == ()


def test_every_critter_has_known_types_and_a_journal_entry_of_its_own():
    rows = json.loads(VILLAGE.read_text("utf-8"))
    assert len(rows) == 151 and len({row[5] for row in rows}) == 151
    for num, name, _rarity, kind, _stage, entry, _weight in rows:
        assert ct.types_of(kind) and len(ct.types_of(kind)) == len(kind.split("/")), name
        assert ct.strong_against(kind) and ct.weak_to(kind), name
        assert entry.startswith(name) and entry.endswith(".") and 60 <= len(entry) <= 200, (num, len(entry))


def test_the_guide_facts_cover_every_critter_but_the_guardians_and_families_grow():
    """facts.json (Ivy's, for the guide website): a kind, a size, a home and a snack; each form bigger than the last."""
    from sprigcast import critter_growth

    facts = json.loads((VILLAGE.parent / "facts.json").read_text("utf-8"))
    rows = json.loads(VILLAGE.read_text("utf-8"))
    assert {int(num) for num in facts} == {row[0] for row in rows if row[2] != "guardian"}
    for num, fact in facts.items():
        assert fact["kind"].endswith(" Critter") and fact["home"] and fact["snack"], num
        assert fact["height_cm"] > 0 and fact["weight_kg"] > 0, num
    for num in critter_growth.GROWS:
        small, big = facts[str(num)], facts[str(num + 1)]
        assert big["height_cm"] > small["height_cm"] and big["weight_kg"] > small["weight_kg"], num
