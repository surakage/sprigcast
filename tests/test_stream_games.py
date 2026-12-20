"""The chat games: Tier Vote, Picture Peek, Letter Race, Pond Cast, Seed Race, and what they share."""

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

def test_pond_cast_line_and_catches(monkeypatch, quiet):
    from sprigcast.store import pond_cast as pc

    feed = Feed()
    _fresh(pc, monkeypatch, feed)
    monkeypatch.setattr(pc, "POND", pc.Pond(random.Random(3)))
    settings = dict(pc.PondCastSource.defaults)
    pc.tick(settings, 0.0)
    feed.say(_message("!cast"), _message("!cast", "kick", "Ivy", "2"), _message("!cast"))
    pc.tick(settings, 1.0)
    assert [c["key"] for c in pc.POND.line] == ["kick:2"] and pc.POND.now["key"] == "twitch:1"
    for second in range(2, 40):
        pc.tick(settings, float(second))
    assert {k for k, _ in quiet.given} == {"twitch:1", "kick:2"}
    assert pc.BOARD.rows["twitch:1"]["score"] >= 1 and pc._book("twitch:1")
    assert pc.POND.cast("twitch:1", "Fern", "twitch", 10.0, settings) == "waiting"  # Cast Wait
    assert pc.POND.cast("twitch:1", "Fern", "twitch", 70.0, settings) == "cast"


def test_every_fish_is_drawn_and_catches_are_fair():
    from sprigcast.store import pond_cast as pc

    rng = random.Random(4)
    caught = [pc.catch(rng) for _ in range(3000)]
    common = sum(c["rarity"] == "common" for c in caught) / len(caught)
    assert 0.5 < common < 0.7 and any(c["rarity"] == "legendary" for c in caught)
    assert all(c["leaves"] >= 1 for c in caught)


# Seed Race --------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("map_id", [m["id"] for m in __import__("sprigcast.seed_tracks", fromlist=["MAPS"]).MAPS])
def test_every_map_gets_every_seed_home(map_id):
    from sprigcast import seed_tracks as st

    course = st.track(map_id)
    for count in (2, 30):
        race = st.run(course, count, random.Random(5))
        assert sorted(race["order"]) == list(range(count)) and len(race["home"]) == count
        assert race["order"][0] == min(race["home"], key=race["home"].get)
        assert race["frames"].shape[1:] == (count, 3) and float(race["frames"][-1, :, 0].min()) >= 1.0


def test_knockout_drops_the_last_seeds_and_still_has_a_winner():
    from sprigcast import seed_tracks as st

    race = st.run(st.track("tumble"), 12, random.Random(3), "knockout")
    assert race["out"] and len(race["home"]) + len(race["out"]) == 12
    assert race["order"][0] in race["home"] and race["order"][-1] in race["out"]


def test_a_longer_race_takes_longer_and_maps_take_turns():
    from sprigcast import seed_tracks as st

    short = st.run(st.track("clover"), 6, random.Random(2), "race", 0.6)
    long = st.run(st.track("clover"), 6, random.Random(2), "race", 2.0)
    assert len(long["frames"]) > len(short["frames"]) * 1.5
    ids = [m["id"] for m in st.MAPS]
    assert st.next_map("rotate", ids[0], random.Random(1)) == ids[1] and st.next_map("frost", None, random.Random(1)) == "frost"
    assert st.next_map("random", ids[0], random.Random(1)) != ids[0]


def test_the_view_cuts_between_seeds_and_ends_on_the_finish():
    from sprigcast import seed_tracks as st
    from sprigcast.store import seed_race as sr

    course = st.track("whirl")
    race = st.run(course, 8, random.Random(4))
    assert sr.direct(race, 0.5, course)[0] == 0  # opens on the whole map
    seen = {sr.direct(race, t, course) for t in range(3, int(len(race["frames"]) / st.FPS))}
    assert len({cam for cam, _seed in seen}) >= 3 and len({seed for _cam, seed in seen}) >= 3
    assert len(sr.cameras(course)) == sr.CLOSE_CAMS + 1 and course.hidden(sum(course.burrows[0]) / 2)


def test_ten_maps_each_with_pits_and_spinners_and_a_track_that_never_touches_itself():
    import numpy as np

    from sprigcast import seed_tracks as st

    assert len(st.MAPS) == 10 and len({m["id"] for m in st.MAPS}) == 10
    for spec in st.MAPS:
        course = st.track(spec["id"])
        assert course.pits and course.spinners and course.long > 450, spec["id"]
        if course.burrows:  # a burrow passes under the track on purpose
            continue
        at, half, along = course.xyz[::6][:, [0, 2]], course.half[::6], course.cum[::6]
        apart = np.hypot(at[:, None, 0] - at[None, :, 0], at[:, None, 1] - at[None, :, 1]) - half[:, None] - half[None, :]
        assert np.where(np.abs(along[:, None] - along[None, :]) > 45, apart, 99).min() > 2.0, spec["id"]


def test_a_pit_drops_a_seed_back_and_it_still_gets_home():
    from sprigcast import seed_tracks as st

    spec = dict(st.MAP_BY_ID["clover"], id="pit-test", on=((0.3, 0.0, "pit"),), lifts=(), wides=None)
    race = st.run(st.Track(spec), 6, random.Random(2))
    sank = race["frames"][:, :, 2].min(axis=0) < -1.0
    assert sank.any() and len(race["home"]) == 6  # some fell in, and everyone finished all the same


def test_the_follow_camera_rides_behind_a_seed_and_stays_above_ground():
    from sprigcast import seed_tracks as st
    from sprigcast.store import seed_race as sr

    course = st.track("tumble")
    eye, look = sr.follow(course, 0.4, 1.0)
    seed = course.point(0.4, 1.0)
    assert eye[1] > seed[1] + 5 and 10 < math.dist(eye[::2], seed[::2]) < 30
    whirl = st.track("whirl")
    assert sr.follow(whirl, sum(whirl.burrows[0]) / 2, 0.0) is None  # no riding through the burrow
    assert sr.SeedRaceSource.defaults["camera"] == "follow"


def test_seed_race_round(monkeypatch, quiet):
    from sprigcast.store import seed_race as sr

    feed = Feed()
    _fresh(sr, monkeypatch, feed)
    monkeypatch.setattr(sr, "RACE", sr.Race(random.Random(6), wait=True))
    settings = {**sr.SeedRaceSource.defaults, "join_s": 10, "prize": 100, "map": "clover", "race_length": 0.5}
    sr.tick(settings, 0.0)
    assert sr.RACE.state == "joining"
    feed.say(_message("!join"), _message("!join", "kick", "Ivy", "2"), _message("!join", "youtube", "Moss", "3"),
             _message("!join"))
    sr.tick(settings, 1.0)
    assert len(sr.RACE.racers) == 3
    sr.tick(settings, 11.0)
    assert sr.RACE.state == "racing"
    for second in range(12, 120):
        sr.tick(settings, float(second))
    assert sr.RACE.state == "finished" and sorted(a for _k, a in quiet.given) == [10, 25, 100]


def test_seed_race_needs_two(monkeypatch, quiet):
    from sprigcast.store import seed_race as sr

    feed = Feed()
    _fresh(sr, monkeypatch, feed)
    monkeypatch.setattr(sr, "RACE", sr.Race(random.Random(6)))
    settings = {**sr.SeedRaceSource.defaults, "join_s": 10}
    sr.tick(settings, 0.0)
    feed.say(_message("!join"))
    sr.tick(settings, 1.0)
    sr.tick(settings, 11.0)
    assert sr.RACE.state == "finished" and sr.RACE.note and not quiet.given


# The cards and the wiring -----------------------------------------------------------------------------------

@pytest.mark.parametrize("name", ["tier_vote", "picture_peek", "letter_race", "pond_cast", "seed_race"])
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
