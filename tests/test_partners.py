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
    assert [w for w, _ in got] == ["grew"] and p.partner("twitch:1")[0] == 3
    level = p.partner("twitch:1")[2]
    p.feed("twitch:1", 100_000)  # a last form only levels
    assert p.partner("twitch:1")[0] == 3 and p.partner("twitch:1")[2] > level


def test_a_big_gift_of_xp_grows_through_both_forms_at_once(tmp_path):
    p = fresh(tmp_path)
    p.choose_starter("twitch:1", "Fern", 7)
    got = p.feed("twitch:1", partners.xp_for(40))
    assert [fill["new"] for _w, fill in got] == ["Rillnewt", "Cascadrake"]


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
    assert view == {"key": "cinderpup", "num": 4, "glimmer": False, "level": partners.START_LEVEL,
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
    assert said == [f"✨ Fern's Puddlepip grew into Rillnewt! Lv {p.partner('twitch:1')[2]}."]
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
