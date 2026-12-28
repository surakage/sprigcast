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
    p.carried = False  # (a file from before the fresh start counts as carried: old picks never come back)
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

    assert len(json.dumps(p.view("twitch:1"))) < 1000  # its four moves and every move it has learned


def test_an_alert_with_only_a_name_finds_the_key(tmp_path, monkeypatch):
    p = fresh(tmp_path)
    monkeypatch.setattr(partners, "PARTNERS", p)
    monkeypatch.setattr(partners, "_BY_NAME", {"version": -1, "names": {}})
    p.choose_starter("twitch:1", "Fern", 4)
    assert partners.key_by_name("twitch", "@fern") == "twitch:1"
    assert partners.key_by_name("kick", "Fern") is None and partners.key_by_name("twitch", "") is None
    assert partners.cheer(partners.key_by_name("twitch", "Fern"))["critter"] == "cinderpup"


# Swapping moves (user 2026-12-25: "allow them to be able to swap moves if they have unlocked any") ---------------

def grown(tmp_path, monkeypatch, level=22):
    p = fresh(tmp_path)
    monkeypatch.setattr(partners, "PARTNERS", p)
    monkeypatch.setattr(partners, "_stream_start", lambda: None)
    p.give("twitch:1", "Fern", 2, False, level)  # Mosslow
    p.switch("twitch:1", "Fern", 2, False)
    return p


def test_a_viewer_swaps_in_a_move_they_unlocked(tmp_path, monkeypatch):
    p = grown(tmp_path, monkeypatch)
    assert partners.moves_of("twitch:1", 2, 22) == ["Quick Step", "Root Hold", "Vine Whip", "Headbutt"]
    assert partners.swap("twitch:1", "Quick Step", "Bramble Crash") == partners.SWAP_NOT_LEARNED  # learned at 36
    assert partners.swap("twitch:1", "Scratch", "Leaf Swipe") == partners.SWAP_NOT_ACTIVE
    assert partners.swap("twitch:1", "Quick Step", "Vine Whip") == partners.SWAP_ALREADY
    assert partners.swap("twitch:2", "Quick Step", "Scratch") == partners.SWAP_NO_PARTNER
    assert partners.swap("twitch:1", "quick step", "LEAF SWIPE") == "Leaf Swipe is in for Quick Step!"
    four = ["Leaf Swipe", "Root Hold", "Vine Whip", "Headbutt"]  # in the same place
    assert partners.moves_of("twitch:1", 2, 22) == four
    card = p.view("twitch:1")
    assert [m[0] for m in card["moves"]] == four
    assert [m[0] for m in card["learned"]] == partners.unlocked(2, 22) and len(card["learned"]) == 6
    assert "Leaf Swipe" in partners.show("twitch:1", "Fern")
    assert Partners(p.path).moves_of("twitch:1", 2, 22) == four  # kept in the file
    assert partners.moves_of("twitch:9", 2, 22) == partners.moves(2, 22)  # nobody else's changed
    p.give("twitch:1", "Fern", 5, False, 30)
    p.switch("twitch:1", "Fern", 5, False)
    assert partners.moves_of("twitch:1", 5, 30) == partners.moves(5, 30)  # each critter has its own four
    p.switch("twitch:1", "Fern", 2, False)
    assert partners.moves_of("twitch:1", 2, 22) == four


def test_swapped_moves_stay_when_it_learns_and_grows(tmp_path, monkeypatch):
    p = grown(tmp_path, monkeypatch)
    partners.swap("twitch:1", "Quick Step", "Scratch")
    four = partners.moves_of("twitch:1", 2, 22)
    said = []
    partners.feed("twitch:1", partners.xp_for(27) - partners.xp_for(22), said.append)
    assert said == ["Fern's Mosslow learned Fern Ear Fan and Mossy Mend!"]  # (24: its signature move; 27)
    assert partners.moves_of("twitch:1", 2, 27) == four
    partners.feed("twitch:1", partners.xp_for(36) - partners.xp_for(27), said.append)
    assert p.partner("twitch:1") == (3, False, 36) and partners.moves_of("twitch:1", 3, 36) == four


def test_swapping_back_to_the_newest_four_lets_new_moves_in_again(tmp_path, monkeypatch):
    p = grown(tmp_path, monkeypatch)
    partners.swap("twitch:1", "Quick Step", "Scratch")
    partners.swap("twitch:1", "Scratch", "Quick Step")
    assert not p.viewers["twitch:1"]["picks"]
    partners.feed("twitch:1", partners.xp_for(27) - partners.xp_for(22))
    assert "Mossy Mend" in partners.moves_of("twitch:1", 2, 27)


def test_one_move_that_hits_always_stays(tmp_path, monkeypatch):
    p = grown(tmp_path, monkeypatch, 45)
    for num in range(1, 152):
        p.give("twitch:1", "Fern", num, False, 100)
        p.switch("twitch:1", "Fern", num, False)
        for spare in partners.unlocked(num, 100):
            now = partners.moves_of("twitch:1", num, 100)
            if spare not in now:
                strikes = [m for m in now if partners._strikes([m])]
                assert len(partners.swap("twitch:1", strikes[0], spare)) <= 60
        assert partners._strikes(partners.moves_of("twitch:1", num, 100))
        assert len(partners.moves_of("twitch:1", num, 100)) == 4


def test_swap_in_chat(tmp_path, monkeypatch):
    grown(tmp_path, monkeypatch)
    listed = partners.swap_line("twitch:1", "Fern", "")
    assert "1 Quick Step" in listed and "Also learned: Scratch, Leaf Swipe" in listed
    assert partners.swap_line("twitch:1", "Fern", "1 leaf swipe") == "Fern: Leaf Swipe is in for Quick Step!"
    assert partners.swap_line("twitch:1", "Fern", "Leaf Swipe, Scratch") == "Fern: Scratch is in for Leaf Swipe!"
    assert partners.swap_line("twitch:1", "Fern", "quick step scratch") == "Fern: Quick Step is in for Scratch!"
    assert "Also learned" in partners.swap_line("twitch:1", "Fern", "scratch")
    assert partners.swap_line("twitch:1", "Fern", "9 scratch") == "Fern: " + partners.SWAP_NOT_ACTIVE
    assert "!starter" in partners.swap_line("twitch:2", "Moss", "")
    longest = max(len(partners.community.words(partners.SWAP_LIST, name="F" * 25, critter="Terracolossus Glimmer",
                                               moves=", ".join(partners.moves(n, 100)) + " 1 2 3 4 ",
                                               spare=", ".join(partners.unlocked(n, 100)))) for n in range(1, 152))
    assert longest < 450  # one chat line


def test_a_fight_uses_the_chosen_four(tmp_path, monkeypatch):
    from sprigcast import walker_battle

    grown(tmp_path, monkeypatch)
    monkeypatch.setattr(walker_battle, "CRITTER_OF", [lambda key: (2, 22)])
    partners.swap("twitch:1", "Quick Step", "Scratch")
    assert walker_battle.fighter("twitch:1", 1)["moves"] == ["Scratch", "Root Hold", "Vine Whip", "Headbutt"]
    assert walker_battle.fighter("twitch:2", 1)["moves"] == partners.moves(2, 22)


def test_the_guide_command_links_the_site_or_one_critters_page(monkeypatch):
    clock = [100.0]
    monkeypatch.setattr(partners.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(partners, "_GUIDED", {})
    assert partners.guide_line("twitch:1", "Fern").endswith("https://sprigcast.slothbloom.com/critters")
    assert partners.guide_line("twitch:1", "Fern", "moplet") == ""  # answered a moment ago (or by the other leaf)
    for i, wanted in enumerate(("Moplet", "#1", "1", "moplet glimmer")):
        assert partners.guide_line(f"twitch:{i + 2}", "Moss", wanted).endswith("/critters/moplet")
    line = partners.guide_line("twitch:9", "Moss", "http://bad.example")
    assert "no critter by that name" in line and "bad" not in line  # never says back what was typed
    clock[0] += partners.GUIDE_SAY_S
    assert partners.guide_line("twitch:1", "Fern", "151")
    assert all(name.isalpha() and name.isascii() for _n, name, _s in partners.rows())  # each name is a plain address


def test_a_repeat_catch_gives_a_share_of_the_level_the_partner_is_on(monkeypatch):
    """(user 2026-12-26 "Make xp gain percentage base") The same share at any level; more for a stronger wild one."""
    from sprigcast import partners

    fed = []
    monkeypatch.setattr(partners, "feed", lambda key, amount, say=None: fed.append(amount))
    for level in (5, 40):
        monkeypatch.setattr(partners.PARTNERS, "partner", lambda key, level=level: (4, False, level))
        takes = partners.xp_for(level + 1) - partners.xp_for(level)
        assert partners.earn("twitch:1", "again", level) == max(1, round(takes * 0.10))  # its own level: a tenth
        assert partners.earn("twitch:1", "again", level * 2) == max(1, round(takes * 0.20))  # twice as strong
        assert partners.earn("twitch:1", "again", 1) == max(1, round(takes * 0.10 * max(0.25, 1 / level)))
    assert len(fed) == 6


def test_how_a_starter_was_picked_is_kept_and_logged_without_names(tmp_path, monkeypatch, caplog):
    book = partners.Partners(tmp_path / "p.json")
    monkeypatch.setattr(partners, "PARTNERS", book)
    monkeypatch.setattr(partners, "_STARTED", {})
    with caplog.at_level("INFO"):
        partners.starter("kick:fernfan", "FernFan", "Cinderpup")
        assert book.choose_starter("twitch:42", "Ann", 7, "extension")
        assert not book.choose_starter("twitch:42", "Ann", 4)  # a second pick changes nothing
    assert "Cinderpup, by chat on kick" in caplog.text and "Puddlepip, by extension on twitch" in caplog.text
    assert "fernfan" not in caplog.text.lower() and "Ann" not in caplog.text and "42" not in caplog.text
    book.flush()
    saved = partners.Partners(tmp_path / "p.json").viewers
    assert saved["kick:fernfan"]["via"] == "chat" and saved["twitch:42"]["via"] == "extension"
    assert saved["twitch:42"]["picked_at"] > 1_700_000_000


def with_team(tmp_path, monkeypatch):
    p = fresh(tmp_path)
    monkeypatch.setattr(partners, "PARTNERS", p)
    monkeypatch.setattr(partners, "_EARNED", {})
    monkeypatch.setattr(partners, "_TEAMED", {})
    p.choose_starter("twitch:1", "Fern", 1)  # Moplet, Lv 5
    for num, glimmer, level in ((100, True, 12), (136, False, 30), (7, False, 9)):
        p.give("twitch:1", "Fern", num, glimmer, level)
    return p


def test_a_team_is_the_partner_and_the_strongest_until_chosen(tmp_path, monkeypatch):
    p = with_team(tmp_path, monkeypatch)
    assert partners.team_of("twitch:1") == [(1, False, 5), (136, False, 30), (100, True, 12)]
    assert partners.team_of("twitch:9") == []
    p.choose_starter("twitch:2", "Moss", 4)
    assert partners.team_of("twitch:2") == [(4, False, 5)]  # one critter: a team of one
    assert partners.set_team("twitch:1", [(7, False), (1, False)]) == "Your team is ready. Puddlepip leads!"
    assert p.partner("twitch:1")[0] == 7  # the lead walks with them
    assert partners.team_of("twitch:1") == [(7, False, 9), (1, False, 5), (136, False, 30)]
    assert Partners(p.path).team("twitch:1") == partners.team_of("twitch:1")  # kept in the file
    p.switch("twitch:1", "Fern", 1, False)  # !walker: another one of the team leads
    assert [t[0] for t in partners.team_of("twitch:1")] == [1, 7, 136]
    assert p.view("twitch:1")["team"] == [[1, False, 5], [7, False, 9], [136, False, 30]]


def test_a_team_that_cannot_be_changes_nothing(tmp_path, monkeypatch):
    p = with_team(tmp_path, monkeypatch)
    before = partners.team_of("twitch:1")
    assert partners.set_team("twitch:1", [(1, False), (2, False)]) == "You don't have Mosslow yet."
    assert partners.set_team("twitch:1", [(100, False)]) == "You don't have Kettlekit yet."  # only the Glimmer
    assert partners.set_team("twitch:1", [(1, False), (1, False)]) == partners.TEAM_TWICE
    assert partners.set_team("twitch:1", []) == partners.set_team("twitch:1", [(1, False)] * 4) == partners.TEAM_NONE
    assert partners.set_team("twitch:9", [(1, False)]) == partners.SWAP_NO_PARTNER
    assert partners.team_of("twitch:1") == before and "team" not in p.viewers["twitch:1"]
    longest = max(len(partners.name_of(n, True)) for n in range(1, 152))
    assert max(len(partners.community.words(t, critter="x" * longest))
               for t in (partners.TEAM_SET, partners.TEAM_NOT_YOURS, partners.TEAM_TWICE, partners.TEAM_NONE)) <= 60


def test_a_team_can_use_everything_in_the_field_journal(tmp_path, monkeypatch):
    """The Team card offers what the Field Journal has: a form that grew is still in there, but not theirs any more."""
    p = with_team(tmp_path, monkeypatch)

    def broken(*_a):
        raise ValueError("no journal")

    monkeypatch.setattr(partners, "IN_JOURNAL", {
        "broken": broken, "walkers": lambda key, num, glimmer: 14 if (key, num, glimmer) == ("twitch:1", 4, False) else None})
    assert partners.set_team("twitch:1", [(4, False), (5, False)]) == f"You don't have {partners.name_of(5)} yet."
    assert not p.owns("twitch:1", 4)  # all of it or nothing
    assert partners.set_team("twitch:1", [(1, False), (4, False)]) == "Your team is ready. Moplet leads!"
    assert partners.team_of("twitch:1")[:2] == [(1, False, 5), (4, False, 14)]


def test_a_team_in_chat(tmp_path, monkeypatch):
    p = with_team(tmp_path, monkeypatch)
    shown = partners.team_line("twitch:1", "Fern")
    assert shown.startswith("Fern's team: Moplet Lv 5, ") and "Moplet leads" in shown
    assert partners.team_line("twitch:1", "Fern") == ""  # the other leaf that hears it stays quiet
    assert partners.team_line("twitch:1", "Fern", "Puddlepip, kettlekit, #1") == "Fern: Your team is ready. Puddlepip leads!"
    assert [t[:2] for t in partners.team_of("twitch:1")] == [(7, False), (100, True), (1, False)]
    assert partners.team_line("twitch:1", "Fern", "kettlekit glimmer moplet") == "Fern: Your team is ready. Kettlekit Glimmer leads!"
    assert p.partner("twitch:1")[:2] == (100, True)
    assert partners.team_line("twitch:1", "Fern", "pikapuff") == "Fern: There's no critter called pikapuff."
    assert "!starter" in partners.team_line("twitch:9", "Moss", "moplet")


def test_a_won_team_battle_is_shared_and_teammates_grow(tmp_path, monkeypatch):
    p = with_team(tmp_path, monkeypatch)
    at = partners.grows_at(1)
    p.viewers["twitch:1"]["own"]["1"] = partners.xp_for(at) - 10  # Moplet is about to grow
    partners.set_team("twitch:1", [(7, False), (1, False), (136, False)])
    own = dict(p.viewers["twitch:1"]["own"])
    said = []
    assert partners.earn_team("twitch:1", 30, said.append) == 30
    now = p.viewers["twitch:1"]["own"]
    assert now["7"] - own["7"] == 30 and now["136"] - own["136"] == 15 and now["2"] - own["1"] == 15
    assert any("grew into Mosslow" in line for line in said)
    assert [t[0] for t in partners.team_of("twitch:1")] == [7, 2, 136]  # it keeps its place, and the lead leads
    assert p.partner("twitch:1")[0] == 7
    assert [partners.earn_team("twitch:1", 30) for _ in range(6)] == [30, 30, 30, 30, 0, 0]  # 300 an hour in all
    assert partners.earn("twitch:1", "win", 30) == 0  # the same hour as every other game
    assert partners.earn_team("twitch:9", 30) == partners.earn_team("test:1", 30) == 0


def test_teammates_fight_with_the_moves_their_viewer_chose(tmp_path, monkeypatch):
    p = with_team(tmp_path, monkeypatch)
    p.give("twitch:1", "Fern", 2, False, 22)
    p.switch("twitch:1", "Fern", 2, False)
    partners.swap("twitch:1", "Quick Step", "Scratch")
    four = partners.moves_of("twitch:1", 2, 22)
    partners.set_team("twitch:1", [(1, False), (2, False)])
    assert partners.moves_of("twitch:1", 2, 22) == four and "Scratch" in four
