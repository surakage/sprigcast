"""Partner critters (sprigcast/partners.py): starters, levels from chat XP, growing into the next form."""

from sprigcast import partners
from sprigcast.partners import Partners


def fresh(tmp_path):
    return Partners(tmp_path / "critter-partners.json")


def test_the_village_families_grow_in_order():
    assert partners.name_of(1) == "Moplet"
    assert partners.next_form(1) == 2 and partners.next_form(2) == 3  # Moplet > Mosslow > Grandbough
    assert partners.next_form(3) is None  # an Elder is a last form
    assert partners.next_form(100) == 101 and partners.next_form(101) is None  # Kettlekit > Steamtabby
    assert partners.next_form(136) is None and partners.next_form(148) is None  # never grows, Guardian
    assert partners.grows_at(1) == 16 and partners.grows_at(2) == 36  # the starters
    assert partners.grows_at(10) != partners.grows_at(13)  # each family its own levels
    assert all(partners.grows_at(n) for n in partners._NEXT) and partners.grows_at(3) is None
    assert partners.starters() == [1, 4, 7]


def test_a_starter_is_picked_once(tmp_path):
    p = fresh(tmp_path)
    assert p.partner("twitch:1") is None
    assert p.choose_starter("twitch:1", "Fern", 4)
    assert p.partner("twitch:1") == (4, False, partners.START_LEVEL)
    assert not p.choose_starter("twitch:1", "Fern", 1)
    again = Partners(tmp_path / "critter-partners.json")  # kept in the file
    assert again.partner("twitch:1") == (4, False, partners.START_LEVEL)


def test_chat_xp_levels_the_partner_and_it_grows_twice(tmp_path):
    p = fresh(tmp_path)
    p.choose_starter("twitch:1", "Fern", 1)
    got = p.feed("twitch:1", partners.xp_for(partners.grows_at(1)) - partners.xp_for(partners.START_LEVEL))
    assert got[0][0] == "grew" and got[0][1]["new"] == "Mosslow"
    assert p.partner("twitch:1")[:2] == (2, False)
    got = p.feed("twitch:1", partners.xp_for(partners.grows_at(2)))
    assert [w for w, _ in got if w != "learned"] == ["grew"] and p.partner("twitch:1")[0] == 3
    level = p.partner("twitch:1")[2]
    p.feed("twitch:1", 100_000)  # a last form only levels
    assert p.partner("twitch:1")[0] == 3 and p.partner("twitch:1")[2] > level


def test_a_big_gift_of_xp_grows_through_both_forms_at_once(tmp_path):
    p = fresh(tmp_path)
    p.choose_starter("twitch:1", "Fern", 7)
    got = p.feed("twitch:1", partners.xp_for(40))
    assert [fill["new"] for w, fill in got if w == "grew"] == ["Rillnewt", "Cascadrake"]


def test_caught_critters_keep_their_level_and_can_be_switched_to(tmp_path):
    p = fresh(tmp_path)
    p.choose_starter("twitch:1", "Fern", 1)
    p.give("twitch:1", "Fern", 136, False, 22)  # Letterwing, caught at Lv 22
    assert p.switch("twitch:1", "Fern", 136, False)
    assert p.partner("twitch:1") == (136, False, 22)
    p.give("twitch:1", "Fern", 136, False, 10)  # a lower catch doesn't lower it
    assert p.level("twitch:1", 136) == 22
    p.give("twitch:1", "Fern", 136, False, 30)  # a higher one raises it
    assert p.level("twitch:1", 136) == 30
    assert not p.switch("twitch:1", "Fern", 50, False)  # not theirs
    assert p.level("twitch:1", 1) == partners.START_LEVEL  # the starter waits at its own level


def test_a_glimmer_grows_into_a_glimmer(tmp_path):
    p = fresh(tmp_path)
    p.give("twitch:1", "Fern", 10, True, 14)
    p.switch("twitch:1", "Fern", 10, True)
    got = p.feed("twitch:1", partners.xp_for(partners.grows_at(1)))
    assert got[0][1]["new"] == "Saplimb Glimmer" and p.partner("twitch:1")[:2] == (11, True)


def test_growing_into_a_form_already_owned_keeps_the_higher_level(tmp_path):
    p = fresh(tmp_path)
    p.choose_starter("twitch:1", "Fern", 1)
    p.give("twitch:1", "Fern", 2, False, 25)  # caught a Mosslow at 25
    p.feed("twitch:1", partners.xp_for(partners.grows_at(1)))
    assert p.partner("twitch:1")[:2] == (2, False) and p.partner("twitch:1")[2] >= 25


def test_old_walker_picks_carry_over_only_when_caught(tmp_path):
    p = fresh(tmp_path)
    picks = {"twitch:1": {"name": "Fern", "num": 83, "g": False}, "twitch:2": {"name": "Ash", "num": 10, "g": False},
             "house:0": {"name": "Moss", "num": 10, "g": False}}
    moved = p.carry_over(picks, lambda key, num, glimmer: key == "twitch:1")
    assert moved == 1 and p.partner("twitch:1")[0] == 83 and p.partner("twitch:2") is None
    assert p.carry_over(picks, lambda *_a: True) == 0  # only once


def test_the_extension_view_is_small(tmp_path):
    p = fresh(tmp_path)
    p.choose_starter("twitch:1", "Fern", 4)
    view = p.view("twitch:1")
    first = {k: view[k] for k in ("key", "num", "glimmer", "level", "xp", "next", "at")}
    assert first == {"key": "cinderpup", "num": 4, "glimmer": False, "level": partners.START_LEVEL,
                    "xp": [0, partners.CURVE["base"] + partners.CURVE["growth"] * partners.START_LEVEL],
                    "next": "bellowhound", "at": 16}
    assert p.view("twitch:2") is None


def test_chat_words(tmp_path, monkeypatch):
    p = fresh(tmp_path)
    monkeypatch.setattr(partners, "PARTNERS", p)
    assert "Moplet, Cinderpup, Puddlepip" in partners.starter("twitch:1", "Fern", "")
    assert "isn't a starter" in partners.starter("twitch:1", "Fern", "Pilfurr")
    assert "picked Puddlepip" in partners.starter("twitch:1", "Fern", "puddlepip")
    assert "already picked" in partners.starter("twitch:1", "Fern", "moplet")
    assert "Puddlepip, Lv 5" in partners.show("twitch:1", "Fern") and "Rillnewt" in partners.show("twitch:1", "Fern")
    said, grown = [], []
    monkeypatch.setattr(partners, "ON_GROW", {"test": lambda *a: grown.append(a)})
    partners.feed("twitch:1", partners.xp_for(partners.grows_at(1)), said.append)
    assert said[0] == f"✨ Fern's Puddlepip grew into Rillnewt! Lv {p.partner('twitch:1')[2]}."
    assert said[1:] == ["Fern's Rillnewt learned Quick Step, Ripple Guard and Water Jet!"]  # one line for all three
    assert grown == [("twitch:1", "Fern", 8, False)]
    p.flush()


def test_a_game_can_ask_for_the_partner_picture_name(tmp_path, monkeypatch):
    p = fresh(tmp_path)
    monkeypatch.setattr(partners, "PARTNERS", p)
    assert partners.critter_id("twitch:1") is None
    p.choose_starter("twitch:1", "Fern", 1)
    assert partners.critter_id("twitch:1") == "moplet"
    p.give("twitch:1", "Fern", 83, True, 20)
    p.switch("twitch:1", "Fern", 83, True)
    assert partners.critter_id("twitch:1") == "pilfurr-glimmer"


def test_a_game_with_only_a_name_finds_the_partner_or_none(tmp_path, monkeypatch):
    p = fresh(tmp_path)
    monkeypatch.setattr(partners, "PARTNERS", p)
    assert partners.critter_by_name("twitch", "Fern") is None
    p.choose_starter("twitch:1", "Fern", 7)
    assert partners.critter_by_name("twitch", "@fern") == "puddlepip"
    assert partners.critter_by_name("kick", "Fern") is None  # another place is another viewer


# The battle plan, part 5 (user 2026-12-25): moves, stats, XP from games, bond ------------------------------------

def test_a_new_move_is_said_once_and_the_oldest_is_forgotten(tmp_path):
    p = fresh(tmp_path)
    p.choose_starter("twitch:1", "Fern", 1)  # Moplet Lv 5: Scratch, Leaf Swipe
    assert partners.moves(1, 5) == ["Scratch", "Leaf Swipe"]
    got = p.feed("twitch:1", partners.xp_for(7) - partners.xp_for(5))
    assert [(w, f["move"]) for w, f in got if w == "learned"] == [("learned", "Quick Step")]
    assert not [w for w, _ in p.feed("twitch:1", 1) if w == "learned"]  # nothing new: nothing said
    got = p.feed("twitch:1", partners.xp_for(16) - partners.xp_for(7))  # grows into Mosslow, learns Vine Whip
    learned = [f for w, f in got if w == "learned"]
    assert [w for w, _ in got][0] == "grew"
    assert [(f["move"], f["old"]) for f in learned] == [("Root Hold", ""), ("Vine Whip", "Scratch")]
    assert learned[-1]["critter"] == "Mosslow"
    assert len(partners.moves(2, 16)) == 4


def test_the_partner_card_has_stats_moves_and_bond(tmp_path):
    p = fresh(tmp_path)
    p.choose_starter("twitch:1", "Fern", 4)
    card = p.view("twitch:1")
    assert card["type"] == "Ember" and len(card["stats"]) == 4 and card["stats"][0] > card["stats"][3]
    assert [m[0] for m in card["moves"]] == ["Scratch", "Spark"] and card["moves"][1][1:3] == ["Ember", "strike"]
    assert card["bond"] == 0 and card["touch"] is None
    p.give("twitch:1", "Fern", 4, True, 5)
    p.switch("twitch:1", "Fern", 4, True)
    assert p.view("twitch:1")["stats"] == card["stats"]  # a Glimmer is no stronger


def test_games_give_xp_with_an_hourly_ceiling(tmp_path, monkeypatch):
    monkeypatch.setattr(partners, "PARTNERS", fresh(tmp_path))
    monkeypatch.setattr(partners, "_EARNED", {})
    monkeypatch.setattr(partners, "_stream_start", lambda: None)
    assert partners.earn("twitch:1", "win", 20) == 0  # no partner: nothing
    partners.PARTNERS.choose_starter("twitch:1", "Fern", 7)
    assert partners.earn("twitch:1", "win", 20) == 25 and partners.earn("twitch:1", "help", 20) == 10
    assert partners.earn("twitch:1", "fish") == 5 and partners.earn("twitch:1", "dance") == 0
    total = sum(partners.earn("twitch:1", "win", 100) for _ in range(50))
    assert total == partners.EARN_MOST_S[1] - 40 and partners.earn("twitch:1", "win", 5) == 0


def test_bond_counts_each_stream_once_and_only_touches_looks(tmp_path, monkeypatch):
    p = fresh(tmp_path)
    monkeypatch.setattr(partners, "PARTNERS", p)
    clock = [1_000_000.0]
    monkeypatch.setattr(partners, "_stream_start", lambda: clock[0])
    p.choose_starter("twitch:1", "Fern", 1)
    before = p.view("twitch:1")
    said = []
    for stream in range(3):
        for _ in range(3):
            partners.feed("twitch:1", 1, said.append)  # many lines in one stream: one bond
        clock[0] += partners.BOND_GAP_S + 60
    assert p.bond("twitch:1") == 3 and said[-1].startswith("💛") and "sparkle" in said[-1]
    partners.feed("twitch:1", 1)
    clock[0] += 60  # the stream dropped and started again a minute later
    partners.feed("twitch:1", 1)
    after = p.view("twitch:1")
    assert after["bond"] == 4 and after["touch"] == "sparkle"
    assert after["stats"] == before["stats"] and after["moves"] == before["moves"]
    assert partners.cheer("twitch:1", won=False) == {"critter": "moplet", "move": "droop", "level": 5,
                                                      "touch": "sparkle"}
    assert partners.cheer("twitch:2") is None
    monkeypatch.setattr(partners, "_stream_start", lambda: None)  # off air: no bond
    partners.feed("twitch:1", 1)
    assert p.bond("twitch:1") == 4


def test_the_chat_line_shows_stats_and_moves_and_fits(tmp_path, monkeypatch):
    monkeypatch.setattr(partners, "PARTNERS", fresh(tmp_path))
    name = "Terracolossus_Fan_25char"
    partners.PARTNERS.give("twitch:1", name, 138, True, 100)
    partners.PARTNERS.switch("twitch:1", name, 138, True)
    partners.PARTNERS.viewers["twitch:1"]["bond"] = 99
    line = partners.show("twitch:1", name)
    assert "HP " in line and "Moves: " in line and "Bond 99" in line and len(line) <= 300
    longest = max(range(1, 152), key=lambda n: len(", ".join(partners.moves(n, 100))))
    assert len(", ".join(partners.moves(longest, 100))) < 80


def test_the_card_stays_small_for_the_extension(tmp_path):
    p = fresh(tmp_path)
    p.give("twitch:1", "Fern", 3, True, 100)
    p.switch("twitch:1", "Fern", 3, True)
    import json

    assert len(json.dumps(p.view("twitch:1"))) < 500


def test_an_alert_with_only_a_name_finds_the_key(tmp_path, monkeypatch):
    p = fresh(tmp_path)
    monkeypatch.setattr(partners, "PARTNERS", p)
    monkeypatch.setattr(partners, "_BY_NAME", {"version": -1, "names": {}})
    p.choose_starter("twitch:1", "Fern", 4)
    assert partners.key_by_name("twitch", "@fern") == "twitch:1"
    assert partners.key_by_name("kick", "Fern") is None and partners.key_by_name("twitch", "") is None
    assert partners.cheer(partners.key_by_name("twitch", "Fern"))["critter"] == "cinderpup"
