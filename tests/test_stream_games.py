"""The chat games: Tier Vote, Picture Peek, Letter Race, Pond Cast, and what they share."""

from __future__ import annotations

import math
import random
from types import SimpleNamespace

import pytest

from sprigcast import stream_games as sg


def _message(text, platform="twitch", user="Fern", uid="1", badges=()):
    return SimpleNamespace(text=text, platform=platform, user=user, user_id=uid, notice=False, ignored="",
                           badges=badges)


class Feed:
    def __init__(self):
        self.version, self.lines, self.at = 0, [], 0.0

    def snapshot(self):
        return self.version, list(self.lines)

    def say(self, *messages):
        for m in messages:
            self.at += 1
            self.lines.append(SimpleNamespace(at=self.at, message=m))
        self.version += 1


def test_the_reader_skips_old_lines_and_places_left_out():
    feed, reader = Feed(), sg.ChatReader()
    feed.say(_message("before"))
    assert reader.new(feed, {}) == []  # the first look marks where chat is
    feed.say(_message("hi"), _message("yo", "kick", "Ivy", "2"))
    assert [m.text for m in reader.new(feed, {"play_kick": False})] == ["hi"]
    assert reader.new(feed, {}) == []  # nothing new


def test_plain_compares_answers():
    assert sg.plain("The Mario-Kart!") == "mario kart" and sg.plain("Salt & Pepper") == "salt and pepper"


def test_the_board_resets_monthly_and_keeps_the_best():
    board = sg.Board()
    board.turn_month("2026-12")
    board.add("t:1", "Fern", 30, 1.0)
    board.add("t:1", "Fern", 10, 2.0)
    board.add("k:2", "Ivy", 25, 3.0)
    assert board.rows["t:1"]["score"] == 40 and board.best["t:1"]["best"] == 30 and board.rank("k:2") == 2
    winner = board.turn_month("2027-01")
    assert winner["name"] == "Fern" and board.rows == {} and board.best["t:1"]["best"] == 30


@pytest.fixture()
def quiet(monkeypatch):
    said, given = [], []
    monkeypatch.setattr(sg, "say", lambda text, settings, where=None, what="": said.append(text))
    monkeypatch.setattr(sg, "reward", lambda key, name, leaves, settings, why: given.append((key, leaves)) or leaves)
    monkeypatch.setattr(sg, "live_now", lambda: True)
    monkeypatch.setattr(sg, "spend", lambda key, amount: True)
    return SimpleNamespace(said=said, given=given)


def _fresh(module, monkeypatch, feed):
    monkeypatch.setattr(module, "FEED", feed)
    monkeypatch.setattr(module, "READER", sg.ChatReader())
    monkeypatch.setattr(module, "BOARD", sg.Board())
    if hasattr(module, "_STATE"):
        monkeypatch.setattr(module, "_STATE", {"held": False})


# Tier Vote --------------------------------------------------------------------------------------------------

def test_tier_votes_and_ties(monkeypatch, quiet):
    from sprigcast.store import tier_vote as tv

    assert tv.vote_of("s") == "S" and tv.vote_of("!tier a") == "A" and tv.vote_of("snacks") == ""
    assert tv.winner_of({"1": "S", "2": "S", "3": "B"}) == "S"
    assert tv.winner_of({"1": "S", "2": "B"}) == "S"  # a tie of two: the higher of the middle
    assert tv.winner_of({"1": "S", "2": "A", "3": "B"}) == "A"
    assert tv.lists_of("Snacks | chips, popcorn\nPets: dog, cat\nbad line") == [
        ("Snacks", ["chips", "popcorn"]), ("Pets", ["dog", "cat"])]


def test_tier_vote_round(monkeypatch, quiet):
    from sprigcast.store import tier_vote as tv

    feed = Feed()
    _fresh(tv, monkeypatch, feed)
    monkeypatch.setattr(tv, "GAME", tv.Game())
    settings = {**tv.TierVoteSource.defaults, "lists": "Snacks | chips, popcorn", "vote_s": 10}
    tv.tick(settings, 0.0)
    assert tv.GAME.state == "voting" and tv.GAME.items == ["chips", "popcorn"]
    feed.say(_message("S"), _message("s", "kick", "Ivy", "2"), _message("B", "youtube", "Moss", "3"))
    tv.tick(settings, 1.0)
    tv.tick(settings, 11.0)
    assert tv.GAME.placed["S"] == ["chips"] and {k for k, _ in quiet.given} == {"twitch:1", "kick:2"}
    tv.tick(settings, 22.0)
    assert tv.GAME.state == "done" and tv.GAME.placed["C"] == ["popcorn"]  # no votes: the middle
    assert tv.BOARD.rows["twitch:1"]["score"] == 1


# Picture Peek -----------------------------------------------------------------------------------------------

def test_picture_answers_from_file_names():
    from sprigcast.store import picture_peek as pp

    assert pp.answers_of("Mario Kart (MK8)") == ["mario kart", "mk8"]
    assert pp.answers_of("the_legend-of_zelda") == ["legend of zelda"]
    assert pp.hint_of("Moplet", 0.2) == "" and pp.hint_of("Moplet", 0.6).startswith("M _")


def test_picture_peek_round(monkeypatch, quiet, tmp_path):
    from sprigcast.store import picture_peek as pp

    (tmp_path / "Sunny Carp.png").write_bytes(b"")
    feed = Feed()
    _fresh(pp, monkeypatch, feed)
    monkeypatch.setattr(pp, "GAME", pp.Game(random.Random(1)))
    settings = {**pp.PicturePeekSource.defaults, "folder": str(tmp_path), "round_s": 60}
    pp.tick(settings, 0.0)
    assert pp.GAME.state == "guessing" and pp.GAME.name == "Sunny Carp"
    feed.say(_message("sunny cap"), _message("Sunny Carp!", "kick", "Ivy", "2"))
    pp.tick(settings, 15.0)
    assert pp.GAME.state == "shown" and quiet.given == [("kick:2", 38)]  # 50 x three quarters left
    pp.tick(settings, 24.0)
    assert pp.GAME.state == "guessing"


def test_picture_peek_uses_the_village_critters():
    from sprigcast.store import picture_peek as pp

    found = pp.pictures({})
    assert len(found) > 100 and all(path.exists() for path, _ in found[:5])


def test_picture_peek_nobody_gets_it(monkeypatch, quiet, tmp_path):
    from sprigcast.store import picture_peek as pp

    (tmp_path / "Fern.png").write_bytes(b"")
    _fresh(pp, monkeypatch, Feed())
    monkeypatch.setattr(pp, "GAME", pp.Game(random.Random(1)))
    settings = {**pp.PicturePeekSource.defaults, "folder": str(tmp_path), "round_s": 20, "auto_restart": False}
    pp.tick(settings, 0.0)
    pp.tick(settings, 21.0)
    assert pp.GAME.state == "waiting" and pp.GAME.winner is None and not quiet.given


# Letter Race ------------------------------------------------------------------------------------------------

def test_letter_race_answers_and_scores(monkeypatch, quiet):
    from sprigcast.store import letter_race as lr

    assert lr.fits("Bear", "B") == "bear" and lr.fits("!bear", "B") == "" and lr.fits("cat", "B") == ""
    feed = Feed()
    _fresh(lr, monkeypatch, feed)
    game = lr.Game(random.Random(2))
    monkeypatch.setattr(lr, "GAME", game)
    monkeypatch.setattr(lr, "_blocked", lambda: None)
    settings = {**lr.LetterRaceSource.defaults, "categories": "An animal", "answer_s": 20, "review_s": 5}
    lr.tick(settings, 0.0)
    letter = game.letter
    words = {"B": ("bear", "bat", "bison")}.get(letter, (f"{letter}aa", f"{letter}bb", f"{letter}cc"))
    feed.say(_message(words[0]), _message(words[0], "kick", "Ivy", "2"), _message(words[1], "youtube", "Moss", "3"),
             _message(words[2], user="Fern", uid="1"),  # a second answer from Fern doesn't count
             _message(words[2], user="Rue", uid="4"),
             _message(f"!nope {words[2]}", user="Mod", uid="9", badges=("moderator",)))
    lr.tick(settings, 1.0)
    lr.tick(settings, 21.0)
    assert game.state == "review" and len(game.answers) == 4
    lr.tick(settings, 27.0)
    given = dict(quiet.given)
    assert given == {"twitch:1": 8, "kick:2": 8, "youtube:3": 20}  # shared, shared, unique; Rue's thrown out


# Pond Cast --------------------------------------------------------------------------------------------------

def _no_fights(settings):
    return {**settings, "fights": False}


def test_pond_cast_line_and_catches(monkeypatch, quiet):
    from sprigcast.store import pond_cast as pc

    feed = Feed()
    _fresh(pc, monkeypatch, feed)
    monkeypatch.setattr(pc, "POND", pc.pg.Pond(random.Random(3)))
    settings = _no_fights({**pc.PondCastSource.defaults, "spot": "garden"})
    pc.tick(settings, 0.0)
    feed.say(_message("!cast"), _message("!cast", "kick", "Ivy", "2"), _message("!cast"))
    pc.tick(settings, 1.0)
    assert [c["key"] for c in pc.POND.line] == ["kick:2"] and pc.POND.now["key"] == "twitch:1"
    for second in range(2, 40):
        pc.tick(settings, float(second))
    assert {k for k, _ in quiet.given} == {"twitch:1", "kick:2"}
    assert pc.BOARD.rows["twitch:1"]["score"] >= 1 and pc.BOARD.extra["books"]["twitch:1"]
    assert pc.POND.cast("twitch:1", "Fern", "twitch", 10.0, settings) == "waiting"  # Cast Wait
    assert pc.POND.cast("twitch:1", "Fern", "twitch", 70.0, settings) == "cast"


def test_over_151_fish_and_every_spot_season_and_time_has_every_rarity():
    from collections import Counter

    from sprigcast import pond_game as pg

    assert pg.FISH_COUNT > 151 and len(pg.CURIOS) >= 20 and len(pg.FISH_BY_ID) == len(pg.ROWS)  # names unique
    assert sum(1 for r in pg.ROWS if r["rarity"] == "legendary") >= 16
    for spot in pg.SPOTS:
        assert len(pg.SPOTS[spot]["fish"]) == 36
        for season in pg.SEASONS:
            for time in pg.TIMES:
                have = Counter(pg.FISH_BY_ID[f][2] for f in pg.pool(spot, season, time))
                assert all(have[r] for r in pg.RARITIES), (spot, season, time)
    winter_night = set(pg.pool("garden", "winter", "night"))
    summer_day = set(pg.pool("garden", "summer", "day"))
    assert "snowdrop-shiner" in winter_night - summer_day and "sunflower-sunfish" in summer_day - winter_night
    assert "moonscale" in winter_night and "moonscale" not in summer_day  # a night fish
    assert pg.season_of(12) == "winter" and pg.season_of(4) == "spring" and pg.season_of(7) == "summer"
    assert pg.season_of(10) == "fall" and pg.season_of(12, south=True) == "summer"
    assert pg.time_of(12) == "day" and pg.time_of(23) == "night" and pg.time_of(5) == "night"


def test_catches_are_fair_everywhere():
    from sprigcast import pond_game as pg

    rng = random.Random(4)
    for spot in pg.SPOTS:
        for season in pg.SEASONS:
            caught = [pg.catch(rng, spot, season=season, time="night") for _ in range(1500)]
            common = sum(c["rarity"] == "common" for c in caught) / len(caught)
            assert 0.45 < common < 0.65 and all(c["leaves"] >= 1 for c in caught)
            assert {c["id"] for c in caught} <= set(pg.pool(spot, season, "night"))
    curios = [c for c in (pg.catch(rng) for _ in range(3000)) if c["curio"]]
    assert curios and all(c["leaves"] == pg.ROW_BY_ID[c["id"]]["leaves"] for c in curios)


def test_better_rods_and_bait_bring_rarer_fish():
    from sprigcast import pond_game as pg

    def share(rod, bait, spot="garden", rarities=("rare", "epic", "legendary")):
        table = pg.weights(spot, rod, bait)
        total = sum(w for _f, w in table)
        return sum(w for f, w in table if pg.FISH_BY_ID[f][2] in rarities) / total

    assert share("twig", "") < share("bamboo", "") < share("willow", "") < share("moon", "")
    assert share("twig", "star", rarities=("legendary",)) > 3 * share("twig", "", rarities=("legendary",))
    assert share("twig", "bug", "lantern") > share("twig", "bug", "garden")  # bait works best at its own spot
    assert share("twig", "worm", rarities=("junk",)) < share("twig", "", rarities=("junk",))
    assert pg.find("honey", pg.BAIT) == "honey" and pg.find("Moon Rod", pg.RODS) == "moon"
    assert pg.find("nope", pg.BAIT) == "" and pg.fish_of("lily koi") == "lily-koi"


def test_the_shop_takes_leaves_and_bait_is_paid_each_cast(monkeypatch, quiet):
    from sprigcast.store import pond_cast as pc

    feed = Feed()
    _fresh(pc, monkeypatch, feed)
    monkeypatch.setattr(pc, "POND", pc.pg.Pond(random.Random(5)))
    wallet = {"twitch:1": 1000}

    def spend(key, amount):
        if wallet.get(key, 0) < amount:
            return False
        wallet[key] -= amount
        return True

    monkeypatch.setattr(pc.sg, "spend", spend)
    settings = {**pc.PondCastSource.defaults, "spot": "garden"}
    pc.tick(settings, 0.0)
    feed.say(_message("!pond buy moon"))
    pc.tick(settings, 1.0)
    assert wallet["twitch:1"] == 1000 and pc._gear().rod("twitch:1") == "twig"  # too dear
    feed.say(_message("!pond buy bamboo"))
    pc.tick(settings, 2.0)
    assert wallet["twitch:1"] == 600 and pc._gear().rod("twitch:1") == "bamboo"
    feed.say(_message("!pond rod twig"), _message("!pond rod willow"))
    pc.tick(settings, 3.0)
    assert pc._gear().rod("twitch:1") == "twig"
    feed.say(_message("!pond rod bamboo"), _message("!cast honey"))
    pc.tick(settings, 4.0)
    assert pc.POND.now["bait"] == "honey" and pc.POND.now["rod"] == "bamboo" and wallet["twitch:1"] == 540
    feed.say(_message("!cast mystery", "kick", "Ivy", "2"))
    pc.tick(settings, 5.0)
    assert not any(c["key"] == "kick:2" for c in pc.POND.line)  # unknown bait: told the shop, no cast
    pc.POND.now = None
    pc.POND.cast("kick:2", "Ivy", "kick", 6.0, settings, "star")
    pc.tick(settings, 6.0)
    assert pc.POND.now["key"] == "kick:2" and pc.POND.now["bait"] == ""  # couldn't pay: fishes without
    assert any("not enough Leaves" in s for s in quiet.said)


def _hook(pc, rarity, now, settings, rng_seed=1, rod="twig"):
    """Put a cast with this rarity on the line (a fish picked by hand) and let it bite."""
    from sprigcast import pond_game as pg

    fish = next(r for r in pg.ROWS if r["rarity"] == rarity and not r["curio"])
    pc.POND.now = {"key": "twitch:1", "name": "Fern", "place": "twitch", "bait": "", "rod": rod, "bite_at": now}
    real = pg.catch

    def fixed(rng, spot="garden", rod="twig", bait="", season="summer", time="day"):
        got = real(rng, spot, rod, bait, season, time)
        return {**got, "id": fish["id"], "name": fish["name"], "rarity": rarity, "curio": False}

    return fixed


def test_chat_reels_in_a_big_fish_and_helpers_get_leaves(monkeypatch, quiet):
    from sprigcast.store import pond_cast as pc

    feed = Feed()
    _fresh(pc, monkeypatch, feed)
    monkeypatch.setattr(pc, "POND", pc.pg.Pond(random.Random(2)))
    settings = {**pc.PondCastSource.defaults, "spot": "garden", "snaps": False}
    pc.tick(settings, 0.0)
    monkeypatch.setattr(pc.pg, "catch", _hook(pc, "rare", 1.0, settings))
    pc.tick(settings, 1.0)
    fight = pc.POND.now["fight"]
    assert fight.need == 4 and "caught" not in pc.POND.now and any("hooked something rare" in s for s in quiet.said)
    feed.say(_message("!reel"), _message("!reel"), _message("!reel", "kick", "Ivy", "2"))  # Fern counts once a second
    pc.tick(settings, 2.0)
    assert fight.reels == 2
    feed.say(_message("!reel"), _message("!reel", "youtube", "Oak", "3"))
    pc.tick(settings, 3.5)
    assert "caught" in pc.POND.now and ("kick:2", 5) in quiet.given and ("youtube:3", 5) in quiet.given
    assert ("twitch:1", 5) not in quiet.given  # the angler isn't paid for helping themselves


def test_a_fish_nobody_reels_gets_away(monkeypatch, quiet):
    from sprigcast.store import pond_cast as pc

    feed = Feed()
    _fresh(pc, monkeypatch, feed)
    monkeypatch.setattr(pc, "POND", pc.pg.Pond(random.Random(2)))
    settings = {**pc.PondCastSource.defaults, "spot": "garden", "snaps": False}
    pc.tick(settings, 0.0)
    monkeypatch.setattr(pc.pg, "catch", _hook(pc, "legendary", 1.0, settings))
    pc.tick(settings, 1.0)
    quiet.given.clear()
    for second in range(2, 21):
        pc.tick(settings, float(second))
    assert pc.POND.now["lost"] == "away" and not quiet.given and any("got away" in s for s in quiet.said)
    assert "away" in pc.view(21.0)["lost"]


def test_lines_snap_more_on_big_fish_and_less_with_a_good_rod():
    from sprigcast import pond_game as pg

    def snaps(rarity, rod):
        rng = random.Random(7)
        return sum(pg.Fight({"rarity": rarity}, rod, 0.0, rng, {}).snap_at is not None for _ in range(4000))

    assert snaps("common", "twig") < snaps("legendary", "twig") and snaps("legendary", "moon") < snaps("legendary", "twig")
    assert snaps("junk", "twig") == 0 and pg.Fight({"rarity": "legendary"}, "twig", 0, random.Random(1),
                                                    {"snaps": False}).snap_at is None
    fight = pg.Fight({"rarity": "epic"}, "twig", 0.0, random.Random(3), {"snaps": False})
    fight.snap_at = 5.0
    assert fight.state(6.0) == "snapped"
    fight.snap_at, fight.reels = 5.0, fight.need
    assert fight.state(6.0) == "landed"  # reeled in before the snap moment counts


def test_the_book_pages_and_records():
    from sprigcast import pond_game as pg

    book = pg.Book({}, {}, {})
    spot = "pine"
    marks = []
    for fish in pg.SPOTS[spot]["fish"]:
        rarity = pg.FISH_BY_ID[fish][2]
        marks.append(book.add("k", "Fern", {"id": fish, "cm": pg.RARITY[rarity][3], "spot": spot, "rarity": rarity}))
    assert all(m["new"] for m in marks) and marks[-1]["page"] == spot and not any(m["page"] for m in marks[:-1])
    assert not any(m["record"] for m in marks)  # the first of each kind sets the record quietly
    assert book.found("k", spot) == 36 and book.found("k") == 36 and book.total() == pg.FISH_COUNT
    again = book.add("j", "Ivy", {"id": "yeti-carp", "cm": 200, "spot": spot, "rarity": "legendary"})
    assert again["record"] and book.records["yeti-carp"]["name"] == "Ivy" and not again["page"]
    assert not book.add("j", "Ivy", {"id": "old-garden-boot", "cm": 30, "spot": spot, "rarity": "junk"})["new"]
    duck = book.add("j", "Ivy", {"id": "rubber-duck", "cm": 20, "spot": spot, "rarity": "treasure"})
    assert duck["new"] and not duck["record"] and book.curios("j") == 2 and book.found("j") == 1


def test_a_tournament_pays_the_biggest_catches(monkeypatch, quiet):
    from sprigcast.store import pond_cast as pc

    feed = Feed()
    _fresh(pc, monkeypatch, feed)
    monkeypatch.setattr(pc, "POND", pc.pg.Pond(random.Random(8)))
    settings = {**pc.PondCastSource.defaults, "spot": "garden", "tournament_prizes": "100, 50"}
    pc.tick(settings, 0.0)
    feed.say(_message("!pond tournament 2"))  # not a mod
    pc.tick(settings, 1.0)
    assert pc.POND.tournament is None
    feed.say(_message("!pond tournament 2", badges=("moderator",)))
    pc.tick(settings, 2.0)
    t = pc.POND.tournament
    assert t is not None and t.until == 122.0 and t.prizes == (100, 50)
    t.add("twitch:1", "Fern", "twitch", {"rarity": "rare", "cm": 30, "name": "Lily Koi"})
    t.add("kick:2", "Ivy", "kick", {"rarity": "common", "cm": 12, "name": "Moss Minnow"})
    assert not t.add("kick:2", "Ivy", "kick", {"rarity": "common", "cm": 9, "name": "Moss Minnow"})
    assert not t.add("kick:3", "Oak", "kick", {"rarity": "junk", "cm": 40, "name": "Old Garden Boot"})
    quiet.given.clear()
    pc.tick(settings, 130.0)
    assert pc.POND.tournament is None and quiet.given == [("twitch:1", 100), ("kick:2", 50)]
    total = pc.pg.Tournament(10.0, "total")
    total.add("a", "A", "twitch", {"rarity": "common", "cm": 10, "name": "x"})
    total.add("a", "A", "twitch", {"rarity": "common", "cm": 5, "name": "x"})
    assert total.rows["a"]["points"] == 15


def test_the_pond_moves_between_spots_and_follows_the_season(monkeypatch, quiet):
    from sprigcast.store import pond_cast as pc

    feed = Feed()
    _fresh(pc, monkeypatch, feed)
    monkeypatch.setattr(pc, "POND", pc.pg.Pond(random.Random(9)))
    settings = {**pc.PondCastSource.defaults, "spot": "rotate", "spot_minutes": 10}
    pc.tick(settings, 0.0)
    assert pc.POND.spot == "garden"
    pc.tick(settings, 601.0)
    assert pc.POND.spot == "marsh" and any("Willow Marsh" in s for s in quiet.said)
    feed.say(_message("!pond move pine", badges=("moderator",)))
    pc.tick(settings, 602.0)
    assert pc.POND.spot == "pine"
    pc.tick({**settings, "spot": "lantern", "season": "fall", "daytime": "night"}, 603.0)
    assert (pc.POND.spot, pc.POND.season, pc.POND.time) == ("lantern", "fall", "night")


@pytest.mark.parametrize("season", ["winter", "spring", "summer", "fall"])
@pytest.mark.parametrize("spot", ["garden", "marsh", "lantern", "pine"])
def test_each_spot_draws_in_every_season(spot, season):
    from PySide6.QtWidgets import QApplication

    from sprigcast.store import pond_cast as pc

    QApplication.instance() or QApplication([])
    for daytime in ("day", "night"):
        view = {**pc.sample_view(), "spot": spot, "season": season, "time": daytime,
                "tourney": (90, "biggest", (("Fern", 30),))}
        image = pc.paint(view, dict(pc.PondCastSource.defaults), 0.25)
        assert (image.width(), image.height()) == (round(pc.W / 4), round(pc.H / 4))
    fight = {**pc.sample_view(), "caught": None, "fight": (2, 7, 9, 3, "epic"), "spot": spot, "season": season}
    lost = {**pc.sample_view(), "caught": None, "lost": ("snapped", "Moonscale", "legendary")}
    for v in (fight, lost):
        pc.paint(v, dict(pc.PondCastSource.defaults), 0.25)


# All four --------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("name", ["tier_vote", "picture_peek", "letter_race", "pond_cast"])
def test_each_card_paints_and_is_wired(name):
    import importlib

    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    module = importlib.import_module(f"sprigcast.store.{name}")
    source = next(v for v in vars(module).values() if isinstance(v, type) and getattr(v, "own_sprig", None)
                  and v.__module__ == module.__name__)
    image = source.sample({}, 1.0)
    assert (image.width(), image.height()) == (module.W, module.H)

    from sprigcast import chat_bot, extension_link

    assert name in chat_bot.PLUGIN_NAMES and name in extension_link.KINDS
