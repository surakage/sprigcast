"""The chat games: Tier Vote, Picture Peek, Letter Race, Pond Cast, and what they share."""

from __future__ import annotations

import math
import random
import sys
from types import SimpleNamespace

import numpy as np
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


@pytest.fixture(autouse=True)
def _pouch_of_its_own(monkeypatch, tmp_path):
    """Bait is kept in the viewers' Pouch: every test gets an empty one, never the real file."""
    from sprigcast import acorn_extras

    monkeypatch.setattr(acorn_extras, "_file", lambda: tmp_path / "pouch.json")
    acorn_extras.forget()
    pond = sys.modules.get("sprigcast.store.pond_cast")
    if pond is not None:  # nobody has had the day's Worms yet
        pond._DAILY.update(day=0, seen=set(), names=[], since=None)
    yield
    acorn_extras.forget()


@pytest.fixture(autouse=True)
def _no_tier_vote_look_each_second():
    """(Linux CI, run 53246600024: the Tier Board test lost its game at "Item 8") Tier Vote's own look each second
    runs on the real clock whenever a test lets events through, finds no Tier Vote in the app and stops the game. A
    slow run took over a second. Here the tests move the game themselves, with the time they give."""
    from sprigcast.store import tier_vote as tv

    timer = tv._TIMER
    ran = timer is not None and timer.isActive()
    if ran:
        timer.stop()
    yield
    if ran:
        timer.start()


@pytest.fixture()
def quiet(monkeypatch):
    said, given = [], []
    monkeypatch.setattr(sg, "say", lambda text, settings, where=None, what="": said.append(text))
    monkeypatch.setattr(sg, "reward", lambda key, name, leaves, settings, why: given.append((key, leaves)) or leaves)
    monkeypatch.setattr(sg, "live_now", lambda: True)
    monkeypatch.setattr(sg, "spend", lambda key, amount: True)
    return SimpleNamespace(said=said, given=given)


def _fresh(module, monkeypatch, feed):
    if hasattr(module, "_find_later"):
        monkeypatch.setattr(module, "_find_later", lambda *a: None)  # no test goes online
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
    assert tv.GAME.state == "done" and tv.GAME.skipped == ["popcorn"]  # no votes: left off the list
    assert not any(tv.GAME.placed[t] for t in "ABCDF") and tv.BOARD.rows["twitch:1"]["score"] == 1


def test_tier_vote_only_the_command_when_asked():
    from sprigcast.store import tier_vote as tv

    assert tv.vote_of("F", "command") == "" and tv.vote_of("!tier f", "command") == "F"


def test_tier_vote_streamers_pick_stays_beside_chats(monkeypatch, quiet):
    from sprigcast.store import tier_vote as tv

    feed = Feed()
    _fresh(tv, monkeypatch, feed)
    monkeypatch.setattr(tv, "GAME", tv.Game())
    monkeypatch.setattr(tv, "IDEAS", tv.Ideas())
    settings = {**tv.TierVoteSource.defaults, "lists": "Snacks | chips, popcorn, fruit", "vote_s": 10,
                "save_lists": False}
    tv.tick(settings, 0.0)
    feed.say(_message("F", user="Me", uid="9", badges=("broadcaster",)), _message("A"))
    tv.tick(settings, 1.0)
    assert tv.GAME.pick == "F" and tv.GAME.votes == {"twitch:1": "A"} and tv.view(1.0)["picked"]
    tv.tick(settings, 11.0)
    assert tv.GAME.placed["A"] == ["chips"] and tv.GAME.picks == {"chips": "F"}
    tv.pick(settings, 12.0, {"tier": "b"})  # a hotkey; nobody in chat votes: the streamer's pick places it
    tv.tick(settings, 22.0)
    assert tv.GAME.placed["B"] == ["popcorn"] and tv.GAME.agreed() == (1, 2)
    tv.tick(settings, 33.0)
    assert tv.GAME.state == "done" and tv.GAME.skipped == ["fruit"]
    assert any("matched chat on 1 of 2" in said for said in quiet.said)
    feed.say(_message("S", user="Me", uid="9", badges=("broadcaster",)))  # with My Pick off the streamer is chat
    tv.start_now({**settings, "my_pick": False}, 40.0)
    tv.tick({**settings, "my_pick": False}, 41.0)
    assert tv.GAME.votes == {"twitch:9": "S"} and not tv.GAME.pick


def test_tier_vote_lists_by_name_and_shuffled(monkeypatch, quiet):
    from sprigcast.store import tier_vote as tv

    lists = tv.lists_of("One | a, b\nTwo | c, d\nThree | e, f")
    game = tv.Game()
    assert game.start(lists, 0.0, {}, "three") and game.topic == "Three"
    assert game.start(lists, 0.0, {}, "2") and game.topic == "Two"
    assert game.start(lists, 0.0, {}) and game.topic == "Three"  # in order from there
    seen, rng = set(), random.Random(1)
    for _ in range(12):
        before = game.topic
        game.start(lists, 0.0, {"order": "shuffle"}, rng=rng)
        assert game.topic != before  # never the same list twice in a row
        seen.add(game.topic)
    assert len(seen) == 3


def test_tier_vote_pictures_come_from_the_folder_by_name(tmp_path, monkeypatch):
    from sprigcast.store import tier_vote as tv

    (tmp_path / "Ice_Cream.png").write_bytes(b"")
    (tmp_path / "notes.txt").write_bytes(b"")
    found = tv.art_of(["ice cream", "notes", "mystery"], {"folder": str(tmp_path)})
    assert found == {"ice cream": str(tmp_path / "Ice_Cream.png")}
    assert tv.art_of(["ice cream"], {"folder": str(tmp_path), "pictures": False}) == {}
    monkeypatch.setattr(tv, "ART", tmp_path / "ours")  # SprigCast's own pictures fill in; the folder's come first
    (tmp_path / "ours").mkdir()
    (tmp_path / "ours" / "ice-cream.webp").write_bytes(b"")
    (tmp_path / "ours" / "popcorn.webp").write_bytes(b"")
    found = tv.art_of(["ice cream", "popcorn"], {"folder": str(tmp_path)})
    assert found == {"ice cream": str(tmp_path / "Ice_Cream.png"), "popcorn": str(tmp_path / "ours" / "popcorn.webp")}


def test_tier_vote_finds_pictures_online_only_when_asked(monkeypatch, quiet, tmp_path):
    import json
    import urllib.parse

    from sprigcast.store import tier_vote as tv

    monkeypatch.setattr(tv.community, "data_file", lambda name: tmp_path / name)
    asked = []

    def get(url):
        asked.append(url)
        if url.startswith(tv.WIKI):
            q = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
            words, free = q["gsrsearch"][0], q["pilicense"][0] == "free"
            pages = {"1": {"index": 2, "thumbnail": {"source": "https://upload.wikimedia.org/a/second.jpg"}},
                     "2": {"index": 1, "thumbnail": {"source": "https://upload.wikimedia.org/a/naruto.jpg"}}}
            if words.startswith("Mystery") or (free and words.startswith("Naruto")):
                pages = {"3": {"index": 1}}  # a page with no picture
            if words.startswith("Trick"):
                pages = {"4": {"index": 1, "thumbnail": {"source": "https://elsewhere.example/x.jpg"}}}
            return json.dumps({"query": {"pages": pages}}).encode()
        return b"picture bytes"

    assert tv.picture_link("Naruto", "Anime", "any", get) == "https://upload.wikimedia.org/a/naruto.jpg"  # the top result
    assert "gsrsearch=Naruto+Anime" in asked[0] and "pilicense=any" in asked[0]
    assert tv.picture_link("Naruto", "Anime", "free", get) == "" and "pilicense=free" in asked[-1]
    assert tv.picture_link("Trick", "Anime", "any", get) == ""  # only Wikipedia's own picture host
    monkeypatch.setattr(tv.time, "sleep", lambda s: None)
    tv.find_pictures(["Naruto", "Mystery"], "Anime", "any", get)
    kept = tv._kept("Naruto", "Anime", "any")
    assert kept.read_bytes() == b"picture bytes" and tv._kept("Mystery", "Anime", "any").with_suffix(".none").exists()
    before = len(asked)
    tv.find_pictures(["Naruto", "Mystery"], "Anime", "any", get)  # kept, and a miss remembered: nothing asked again
    assert len(asked) == before
    settings = {"find_online": "any"}
    assert tv.art_of(["Naruto", "Mystery"], settings, "Anime") == {"Naruto": str(kept)}
    assert tv.art_of(["Naruto"], {"find_online": "off"}, "Anime") == {}  # off: never online, never a found picture
    assert tv.art_of(["Naruto"], {"find_online": "free"}, "Anime") == {}  # free never shows what "any" found
    assert tv.TierVoteSource.defaults["find_online"] == "any"  # the user's choice, 2026-12-23

    feed = Feed()  # in a game: the worker's finds reach the card at the next look, with the credit
    _fresh(tv, monkeypatch, feed)
    monkeypatch.setattr(tv, "GAME", tv.Game())
    monkeypatch.setattr(tv, "IDEAS", tv.Ideas())
    later = []
    monkeypatch.setattr(tv, "_find_later", lambda items, topic, how: later.append((items, topic, how)))
    play = {**tv.TierVoteSource.defaults, "lists": "Anime | Naruto, Bleach", "find_online": "any", "save_lists": False}
    tv.tick(play, 0.0)
    assert later == [(["Bleach"], "Anime", "any")] and tv.view(0.0)["credit"]
    tv.find_pictures(["Bleach"], "Anime", "any", get)
    tv.tick(play, 1.0)
    assert set(tv.GAME.art) == {"Naruto", "Bleach"}
    later.clear()
    monkeypatch.setattr(tv, "GAME", tv.Game())
    tv.tick({**play, "find_online": "off"}, 0.0)
    assert not later and not tv.GAME.art and "credit" not in tv.view(0.0)


def test_tier_vote_a_folder_of_pictures_is_a_list(tmp_path):
    from sprigcast.store import tier_vote as tv

    games = tmp_path / "My Games"
    games.mkdir()
    for name in ("Zelda.png", "Stardew_Valley.jpg", "notes.txt"):
        (games / name).write_bytes(b"")
    (tmp_path / "Lonely").mkdir()
    (tmp_path / "Lonely" / "one.png").write_bytes(b"")  # one picture isn't a list
    (tmp_path / "Snacks").mkdir()  # a typed list of that name wins
    for name in ("a.png", "b.png"):
        (tmp_path / "Snacks" / name).write_bytes(b"")
    settings = {"folder": str(tmp_path), "lists": "Snacks | chips, popcorn"}
    assert tv.folder_lists(settings)[0] == ("My Games", ["Stardew Valley", "Zelda"])
    assert tv._lists(settings) == [("Snacks", ["chips", "popcorn"]), ("My Games", ["Stardew Valley", "Zelda"])]
    assert tv.art_of(["Stardew Valley", "Zelda"], {**settings, "find_online": "off"}, "My Games") == {
        "Stardew Valley": str(games / "Stardew_Valley.jpg"), "Zelda": str(games / "Zelda.png")}
    assert tv.folder_lists({**settings, "pictures": False}) == []


def test_tier_vote_waits_when_wikipedia_says_slow_down(monkeypatch, tmp_path):
    import json
    import urllib.error

    from sprigcast.store import tier_vote as tv

    monkeypatch.setattr(tv.community, "data_file", lambda name: tmp_path / name)
    calls, waits = [], []

    def get(url):
        calls.append(url)
        if len(calls) in (2, 3):  # told to slow down twice, on the second item's lookup
            raise urllib.error.HTTPError(url, 429, "Too Many Requests", {"Retry-After": "7"}, None)
        if url.startswith(tv.WIKI):
            return json.dumps({"query": {"pages": {"1": {"index": 1, "thumbnail": {
                "source": "https://upload.wikimedia.org/a/p.jpg"}}}}}).encode()
        return b"picture"

    tv.find_pictures(["Naruto", "Bleach", "One Piece"], "Anime", "any", get, wait=waits.append)
    assert all(tv._kept(item, "Anime", "any").is_file() for item in ("Naruto", "Bleach", "One Piece"))  # none lost
    assert [w for w in waits if w >= 5] == [7.0, 10.0]  # Retry-After, then longer
    assert sum(1 for w in waits if 0 < w < 5) >= 5  # and a gap before each other request

    def refused(url):
        raise urllib.error.HTTPError(url, 429, "Too Many Requests", {}, None)

    waits.clear()
    tv.find_pictures(["Sailor Moon", "Death Note"], "Anime", "any", refused, wait=waits.append)
    assert len([w for w in waits if w >= 5]) == tv.TRIES - 1  # it gives up on the list, with nothing marked missing
    assert not tv._kept("Sailor Moon", "Anime", "any").with_suffix(".none").exists()


def test_tier_vote_a_try_before_the_stream_leaves_the_board_alone(monkeypatch, quiet):
    from sprigcast.store import tier_vote as tv

    feed = Feed()
    _fresh(tv, monkeypatch, feed)
    monkeypatch.setattr(tv, "GAME", tv.Game())
    monkeypatch.setattr(sg, "live_now", lambda: False)
    saves = []
    monkeypatch.setattr(tv.BOARD, "save", lambda: saves.append(1))
    settings = {**tv.TierVoteSource.defaults, "lists": "Snacks | chips, popcorn", "vote_s": 10, "save_lists": False}
    tv.start_now(settings, 0.0)
    feed.say(_message("before"))
    tv.tick(settings, 0.5)
    feed.say(_message("S"))
    tv.tick(settings, 1.0)
    tv.tick(settings, 11.0)
    tv.tick(settings, 22.0)
    assert tv.GAME.state == "done" and tv.GAME.placed["S"] == ["chips"]
    assert not saves and not tv.BOARD.rows and not tv.BOARD.month


def test_tier_vote_settings_follow_the_shared_pop_up(monkeypatch):
    """User 2026-12-27 (the designer's rules for the shared plugin pop-up): Quick Start holds only where chat plays
    and how chat votes; then The Lists, The Game, Leaves and Ideas and Leaderboard; no grey hint lines; long steps
    are two panels. Every setting has one place and none is lost."""
    from sprigcast.app import plugin_steps
    from sprigcast.store import tier_vote as tv

    cls = tv.TierVoteSource
    steps = dict(plugin_steps.plan(cls, list(cls.defaults)))
    assert list(steps) == ["Quick Start", "The Lists", "The Tiers", "The Game", "Leaves and Ideas", "Leaderboard",
                           "Pick a Look"]
    # (the Tier Board's row is a button, not a setting: it sits after First List, in the first panel)
    assert steps["Quick Start"] == ["mode", "first_list", "play_twitch", "play_youtube", "play_kick", "play_tiktok",
                                    "vote_how"]
    for key in ("play_twitch", "vote_how", "vote_s", "score", "my_pick", "give_leaves", "ideas"):
        assert cls.shows_when[key] == ("mode", ("chat",)), key  # only chat's votes use it: hidden in I Drag
    assert steps["The Game"][-1] == "say_rounds" and steps["Leaderboard"] == ["monthly_reset", "say_winner"]
    assert cls.labels["lists"] == ""  # the panel is called Lists; the row under it has no second name
    placed = [k for keys in steps.values() for k in keys]
    assert sorted(placed) == sorted(cls.defaults) and set(cls.step_tabs) == set(steps)
    assert not getattr(cls, "hints", None)
    for first, name in cls.step_bars.items():  # each panel starts inside one step, the first at the step's top
        assert any(first in keys for keys in steps.values()), name
    assert steps["The Lists"][0] == "lists" and steps["Leaves and Ideas"][0] == "give_leaves"
    assert not any("cost" in k or k in ("every_bloom", "only_blooms") for k in cls.defaults)  # no reward cost, no Shows In
    board = sg.Board()
    monkeypatch.setattr(tv, "BOARD", board)
    board.add("twitch:1", "Fern", 1200, 5.0)
    board.add("kick:2", "Moss", 4, 6.0)
    board.add("kick:2", "Moss", 3, 7.0)
    assert tv.board_rows() == [("Fern", "1,200", "1"), ("Moss", "7", "2")]
    board.winners = [{"month": "2026-11", "name": "Fern", "score": 5600}]
    assert tv.past_winners() == [("November 2026", "Fern", "5,600 Matches")]
    tv.reset_month_now()
    assert not board.rows and board.best and board.winners


def test_tier_vote_i_drag_is_the_streamers_own_list(monkeypatch, quiet, tmp_path):
    """User 2026-12-27: "a mode we can drag and drop ourselves". Every item waits in a tray, the streamer puts each
    in a tier (or back), chat's letters don't count, and Finish saves the list."""
    pytest.importorskip("PySide6.QtWidgets")
    from PySide6.QtWidgets import QApplication

    from sprigcast.store import tier_vote as tv

    _app = QApplication.instance() or QApplication([])
    feed = Feed()
    _fresh(tv, monkeypatch, feed)
    monkeypatch.setattr(tv, "GAME", tv.Game())
    saved = []
    monkeypatch.setattr(tv, "save_picture", lambda settings, folder=None: saved.append(1))
    settings = {**tv.TierVoteSource.defaults, "mode": "mine", "lists": "Snacks | chips, popcorn, cookies, nachos"}
    tv.tick(settings, 0.0)
    game = tv.GAME
    assert game.state == "ranking" and game.tray == ["chips", "popcorn", "cookies", "nachos"]
    feed.say(_message("S"))
    tv.tick(settings, 500.0)  # no clock and no votes
    assert game.state == "ranking" and not game.votes and not any(game.placed.values())
    tv.move(settings, 1.0, {"item": "Popcorn", "tier": "s"})
    tv.move(settings, 2.0, {"item": "chips", "tier": "S", "at": 0})
    tv.move(settings, 3.0, {"item": "cookies", "tier": "S", "at": 1})
    assert game.placed["S"] == ["chips", "cookies", "popcorn"] and game.tray == ["nachos"]
    tv.move(settings, 4.0, {"item": "chips", "tier": "S", "at": 3})  # along its own row: to the end
    assert game.placed["S"] == ["cookies", "popcorn", "chips"]
    tv.move(settings, 5.0, {"item": "popcorn", "tier": "B"})
    tv.move(settings, 6.0, {"item": "cookies", "tier": ""})  # back in the tray
    assert game.placed["S"] == ["chips"] and game.placed["B"] == ["popcorn"] and game.tray == ["nachos", "cookies"]
    assert not game.move("pizza", "S") and not game.move("chips", "Z")
    view = tv.view(6.0)
    assert view["tray"] == ["nachos", "cookies"] and view["of"] == 4 and view["mine"]
    assert not tv.paint(view, settings).isNull()
    tv.finish(settings, 7.0)
    assert game.state == "waiting" and game.skipped == ["nachos", "cookies"] and saved == [1]
    assert "chips" in quiet.said[-1] and not quiet.given and not tv.BOARD.rows
    tv.move(settings, 8.0, {"item": "nachos", "tier": "F"})  # a second thought after Finish
    assert game.placed["F"] == ["nachos"] and not tv.paint(tv.view(30.0), settings).isNull()
    tv.move(settings, 9.0, {"item": "nachos", "tier": ""})  # taken back out: it's being sorted again
    assert game.state == "ranking" and game.tray == ["cookies", "nachos"] and saved == [1]
    tv.move(settings, 10.0, {"item": "nachos", "tier": "D"})
    tv.move(settings, 11.0, {"item": "cookies", "tier": "D"})  # the last one in finishes the list by itself
    assert game.state == "waiting" and not game.tray and saved == [1, 1]
    tv.tick({**settings, "mode": "chat"}, 40.0)  # Who Ranks changed: the list starts again as chat's
    assert game.state == "voting" and not game.mine


def test_tier_vote_pause_skip_average_and_a_moved_item(monkeypatch, quiet):
    """User 2026-12-27: "we need more control of tier vote also voting mode". The clock pauses and goes on from
    where it stopped, an item can be skipped, votes can count by their average, and the streamer can move an item
    chat placed."""
    from sprigcast.store import tier_vote as tv

    assert tv.average_of({"1": "S", "2": "F"}) == "B"  # between the camps (2.5 goes to the higher tier)
    assert tv.average_of({"1": "S", "2": "S", "3": "A", "4": "F"}) == "A" and tv.average_of({}) == ""
    assert tv.winner_of({"1": "S", "2": "S", "3": "A", "4": "F"}) == "S"
    feed = Feed()
    _fresh(tv, monkeypatch, feed)
    monkeypatch.setattr(tv, "GAME", tv.Game())
    settings = {**tv.TierVoteSource.defaults, "lists": "Snacks | chips, popcorn, cookies", "vote_s": 10,
                "score": "average", "save_lists": False}
    tv.tick(settings, 0.0)
    game = tv.GAME
    tv.pause(settings, 4.0)
    feed.say(_message("S"), _message("f", "kick", "Ivy", "2"))
    tv.tick(settings, 100.0)  # paused: votes still count, the clock stands still
    assert game.state == "voting" and game.at == 0 and len(game.votes) == 2
    view = tv.view(100.0)
    assert view["held"] and view["left"] == sg.clock(6.0) and abs(view["bar"] - 0.6) < 1e-6
    tv.resume(settings, 100.0)
    tv.tick(settings, 105.9)
    assert game.at == 0 and "held" not in tv.view(105.9)
    tv.tick(settings, 106.0)
    assert game.placed["B"] == ["chips"] and not quiet.given  # nobody voted B: nobody matched
    feed.say(_message("A"))
    tv.tick(settings, 107.0)
    tv.skip_item(settings, 108.0)  # left off, whatever its votes
    assert game.skipped == ["popcorn"] and game.at == 2 and not game.placed["A"]
    assert not game.move("cookies", "S")  # chat's list: an item not placed yet is chat's to place
    assert game.move("chips", "S") and game.placed["S"] == ["chips"] and not game.placed["B"]
    assert not game.move("chips", "")  # and none goes back to a tray


def test_tier_board_drops_an_item_where_the_pointer_is(monkeypatch, quiet):
    """User 2026-12-27: "a mode we can drag and drop ourselves" (the designer's Tier Board). A drop lands in the row
    under the pointer, at the gap it's over; a full row shrinks its tiles and cuts none; a pressed tile goes to a
    row by its letter, with no dragging."""
    pytest.importorskip("PySide6.QtWidgets")
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QKeyEvent
    from PySide6.QtWidgets import QApplication

    from sprigcast.store import tier_vote as tv

    placed = {**{t: [] for t in tv.TIERS}, "A": ["a", "b", "c"], "F": [str(n) for n in range(30)]}
    spots = tv.board_spots(placed, ["x", "y"], 900.0)
    row = spots["rows"]["A"]
    boxes = {item: box for item, tier, _n, box in spots["tiles"]}
    assert tv.board_drop(spots, boxes["a"][0] + 2, row[1] + 30) == ("A", 0)
    assert tv.board_drop(spots, boxes["b"][0] + boxes["b"][2] - 2, row[1] + 30) == ("A", 2)
    assert tv.board_drop(spots, 880, row[1] + 30) == ("A", 3) and tv.board_drop(spots, 880, 5) == ("S", 0)
    tray = spots["tray"]
    assert tv.board_drop(spots, 400, tray[1] + 20) == ("", 0) and tv.board_drop(spots, 400, spots["height"] + 50) is None
    last = boxes["29"]
    assert last[0] + last[2] <= 900 and last[2] < tv.BOARD_TILE[0]  # thirty in a row: smaller, all inside
    many = tv.board_spots({t: [] for t in tv.TIERS}, [str(n) for n in range(40)], 500.0)
    assert all(x + w <= 500 for _i, _t, _n, (x, _y, w, _h) in many["tiles"]) and many["height"] > spots["height"]

    _app = QApplication.instance() or QApplication([])
    _fresh(tv, monkeypatch, Feed())
    monkeypatch.setattr(tv, "GAME", tv.Game())
    monkeypatch.setattr(tv, "save_picture", lambda settings, folder=None: None)
    source = SimpleNamespace(kind=tv.KIND, settings={"lists": "Snacks | chips, popcorn, cookies\nPets | dog, cat"})
    api = SimpleNamespace(col=SimpleNamespace(sources=[source]))
    window = tv.BoardWindow(api)
    try:
        assert [window.lists.itemText(i) for i in range(window.lists.count())] == ["Snacks", "Pets"]
        window._mode("mine")  # Who Ranks is kept on the plugin, and the list starts the other way
        game = tv.GAME
        assert source.settings["mode"] == "mine" and game.state == "ranking" and game.topic == "Snacks"
        assert window.voting.isHidden() and window.b_vote.isHidden()
        window.move_item("popcorn", "S", None)
        window.move_item("chips", "S", 0)
        assert game.placed["S"] == ["chips", "popcorn"] and game.tray == ["cookies"]
        window.rows.picked = "cookies"
        window.rows.keyPressEvent(QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_B, Qt.KeyboardModifier.NoModifier, "b"))
        assert game.placed["B"] == ["cookies"] and game.state == "waiting"  # the last one in: done
        window._mode("chat")
        assert source.settings["mode"] == "chat" and game.state == "voting" and not window.voting.isHidden()
        game.votes = {"1": "S", "2": "S", "3": "B", "4": "B"}
        game.version += 1
        window.refresh()
        assert window.bars["S"][0].value() == 50 and window.bars["F"][1].text() == "0%"
        assert window.b_vote.text() == "Stop Voting" and window.item.text() == "chips"
        window.b_skip.click()
        assert game.skipped == ["chips"] and window.item.text() == "popcorn"
        window.b_vote.click()
        assert game.state == "stopped" and window.b_vote.text() == "Start Voting" and not window.b_place.isEnabled()
    finally:
        window.close()
        window.deleteLater()


def test_tier_vote_pictures_keep_their_shape_and_stay_in_their_tier(tmp_path, monkeypatch):
    """The user, 0.7 test build 4: "if pictures are used make sure they are scaled properly within the tier and
    not overlap". One to forty items in a tier, posters, wide logos and plain names mixed."""
    pytest.importorskip("PySide6.QtWidgets")
    from itertools import combinations

    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QColor, QImage, QPainter
    from PySide6.QtWidgets import QApplication

    from sprigcast import stream_games as sg
    from sprigcast.store import tier_vote as tv

    _app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(tv, "_SHAPES", {})
    sizes = [(40, 60), (80, 30), (50, 50), (64, 36), (30, 70), (120, 20)]
    names = [f"item {n}" + " long name" * (n % 4 == 0) for n in range(40)]
    art = {}
    for n, name in enumerate(names):
        if n % 5 != 3:  # every fifth has no picture: a plain name among them
            image = QImage(*sizes[n % len(sizes)], QImage.Format.Format_RGB32)
            image.fill(QColor("#447755"))
            assert image.save(str(tmp_path / f"{n}.png"))
            art[name] = str(tmp_path / f"{n}.png")
    assert tv._shape(art[names[0]]) == pytest.approx(40 / 60) and tv._shape(art[names[1]]) == tv.SHAPES[1]
    assert tv._shape(art[names[4]]) == tv.SHAPES[0] and tv._shape(str(tmp_path / "gone.png")) == 1.0
    assert tv._picture(art[names[0]], 20, 30).size().toTuple() == (20, 30)
    canvas = QImage(8, 8, QImage.Format.Format_ARGB32)
    p = QPainter(canvas)
    pen = sg.Pen(p, dict(tv.TierVoteSource.defaults))
    room, tall = 676.0, tv.ROWS[1]
    for count in range(1, 41):
        spots = tv.picture_layout(pen, names[:count], art, room, tall)
        assert [s[0] for s in spots] == names[:count], count  # every one of them is shown
        tiles = [QRectF(x, y, w, h) for _n, _s, x, y, w, h in spots]
        for (name, _s, _x, _y, w, h), tile in zip(spots, tiles, strict=True):
            assert tile.left() >= 0 and tile.right() <= room + 0.01 and tile.top() >= 0 and tile.bottom() <= tall + 0.01
            if name in art:
                assert w / h == pytest.approx(tv._shape(art[name])), (count, name)  # its own shape, never squeezed
        assert not any(a.intersects(b) for a, b in combinations(tiles, 2)), count
        assert len({round(t.height(), 3) for (n, *_), t in zip(spots, tiles, strict=True) if n in art}) <= 1
    p.end()
    one = tv.picture_layout(pen, names[:1], art, room, tall)[0]
    assert one[5] == tall - 8  # a lone picture takes the row's height


def test_tier_vote_keeps_the_list_drawn_while_only_the_bars_move(monkeypatch):
    pytest.importorskip("PySide6.QtWidgets")
    from PySide6.QtWidgets import QApplication

    from sprigcast.store import tier_vote as tv

    _app = QApplication.instance() or QApplication([])
    settings = dict(tv.TierVoteSource.defaults)
    shown = {**tv.sample_view(), "art": {}}
    lists = []
    drawn = tv._list
    monkeypatch.setattr(tv, "_list", lambda *a: lists.append(1) or drawn(*a))
    monkeypatch.setattr(tv, "_BASE", [None])
    for detail in (1.0, 1.25):
        lists.clear()
        first = tv.paint(shown, settings, detail)
        again = tv.paint(shown, settings, detail)
        moved = tv.paint({**shown, "bar": 0.3, "left": "0:06", "votes": {"S": 20}}, settings, detail)
        assert len(lists) == 1 and first == again and moved != first  # the list drawn once for all three
        kept = tv._BASE[0][1]
        x, y = round(400 * detail), round(300 * detail)  # in the tiers: the kept picture, pixel for pixel
        assert moved.pixel(x, y) == kept.pixel(x, y) and moved.size() == kept.size()
    tv.paint({**shown, "placed": {**shown["placed"], "B": ["popcorn"]}}, settings, 1.25)  # the list changed
    tv.paint({**shown, "landed": ("popcorn", "B", 0.1)}, settings, 1.25)  # an item in flight: drawn straight
    assert len(lists) == 3


def test_tier_vote_ideas_wait_for_a_yes(monkeypatch, quiet):
    from sprigcast.store import tier_vote as tv

    feed = Feed()
    _fresh(tv, monkeypatch, feed)
    monkeypatch.setattr(tv, "GAME", tv.Game())
    monkeypatch.setattr(tv, "IDEAS", tv.Ideas())
    monkeypatch.setattr(sg, "live_now", lambda: True)
    settings = {**tv.TierVoteSource.defaults, "lists": "Snacks | chips, popcorn", "vote_s": 10, "auto_restart": False,
                "save_lists": False}
    mod = ("moderator",)
    from sprigcast import needs_you

    start = needs_you.VERSION[0]
    monkeypatch.setitem(needs_you.WORDS, "tier_vote", "an idea")
    pings = []
    tv.tick(settings, 0.0)
    feed.say(_message("!suggest olives"))  # not asked yet: nothing kept
    feed.say(_message("!tier ask Pizza toppings", user="Mod", uid="5", badges=mod))
    tv.tick(settings, 1.0)
    assert tv.IDEAS.open and tv.IDEAS.topic == "Pizza toppings" and not tv.IDEAS.waiting
    feed.say(_message("!suggest pineapple"), _message("!suggest Pineapple!", "kick", "Ivy", "2"),
             _message("!suggest ham", "kick", "Ivy", "2"), _message("!suggest something rude", "youtube", "Moss", "3"),
             _message("!tier ok all"))  # not a moderator
    tv.tick(settings, 2.0)
    pings = needs_you.since(start)
    assert [w[0] for w in tv.IDEAS.waiting.values()] == ["pineapple", "ham", "something rude"]
    assert [(p[1], p[2], p[3]) for p in pings] == [("tier_vote", "Fern", "an idea"), ("tier_vote", "Ivy", "an idea"),
                                                   ("tier_vote", "Moss", "an idea")]  # the same idea twice rings once
    assert tv.view(2.0)["ideas"] == {"topic": "Pizza toppings", "open": True, "waiting": 3, "in": []}  # no words shown
    feed.say(_message("!tier no something rude", user="Mod", uid="5", badges=mod),
             _message("!tier ok all", user="Mod", uid="5", badges=mod))
    tv.tick(settings, 3.0)
    assert tv.IDEAS.inside == ["pineapple", "ham"] and ("kick:2", 10) in quiet.given
    tv.tick(settings, 11.0)
    tv.tick(settings, 22.0)
    assert tv.GAME.state == "waiting"
    tv.next_item(settings, 23.0)  # chat's own list goes first
    assert tv.GAME.topic == "Pizza toppings" and tv.GAME.items == ["pineapple", "ham"] and not tv.IDEAS.inside


def test_tier_vote_saves_the_finished_list(monkeypatch, quiet, tmp_path):
    pytest.importorskip("PySide6.QtWidgets")
    import time as clock

    from PySide6.QtWidgets import QApplication

    from sprigcast.store import tier_vote as tv

    _app = QApplication.instance() or QApplication([])
    feed = Feed()
    _fresh(tv, monkeypatch, feed)
    monkeypatch.setattr(tv, "GAME", tv.Game())
    tv._STATE["folder"] = tmp_path / "Tier Lists"
    settings = {**tv.TierVoteSource.defaults, "lists": "Snacks | chips, popcorn", "vote_s": 10}
    tv.tick(settings, 0.0)
    feed.say(_message("S"))
    tv.tick(settings, 1.0)
    tv.tick(settings, 11.0)
    tv.tick(settings, 22.0)
    for _ in range(100):
        if list((tmp_path / "Tier Lists").glob("Tier Vote Snacks *.png")):
            break
        clock.sleep(0.05)
    assert len(list((tmp_path / "Tier Lists").glob("Tier Vote Snacks *.png"))) == 1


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
    settings = {**pp.PicturePeekSource.defaults, **{k: k == "pic_folder" for k in pp.KINDS}, "folder": str(tmp_path), "round_s": 60}
    pp.tick(settings, 0.0)
    assert pp.GAME.state == "guessing" and pp.GAME.name == "Sunny Carp"
    feed.say(_message("sunny cat"), _message("Sunny Carp!", "kick", "Ivy", "2"))
    pp.tick(settings, 15.0)
    assert pp.GAME.state == "shown" and quiet.given == [("kick:2", 38)]  # 50 x three quarters left
    pp.tick(settings, 24.0)
    assert pp.GAME.state == "guessing"


def test_verdicts_share_a_line_in_a_busy_chat_and_stay_in_their_own(monkeypatch):
    said = []
    monkeypatch.setattr(sg, "say", lambda text, settings, where=None, what="": said.append((text, where, what)))
    v = sg.Verdicts()
    v.add("twitch", "Fern", "Not it, @Fern.", "Not it: {names}.")
    v.tell({}, 10.0)
    assert said == [("Not it, @Fern.", ("twitch",), "right or wrong")]
    for n in range(9):
        v.add("twitch", f"V{n}", f"Not it, @V{n}.", "Not it: {names}.")
    v.add("youtube", "Ivy", "Not it, @Ivy.", "Not it: {names}.")
    v.tell({}, 11.0)
    assert said[1:] == [("Not it, @Ivy.", ("youtube",), "right or wrong")]  # Twitch had a line a second ago
    v.tell({}, 14.0)
    assert said[-1][0] == "Not it: V0, V1, V2, V3, V4, V5 and 3 more." and len(said) == 3
    v.add("youtube", "Ivy", "Not it, @Ivy.", "Not it: {names}.")
    v.tell({}, 40.0)
    v.clear()
    v.tell({}, 200.0)
    assert len(said) == 3  # YouTube waits a minute, and the puzzle was over by then
    for at in (300.0, 305.0, 311.0):
        v.add("kick", "Moss", "@Moss wait.", "Not yet: {names}.", at, once_s=10.0)
        v.tell({}, at)
    assert len(said) == 5


def test_picture_peek_says_right_or_wrong(monkeypatch, quiet, tmp_path):
    """User 2026-12-30: "all plugin games give feed back if right or wrong"."""
    from sprigcast.store import picture_peek as pp

    for name in ("Sunny Carp", "Red Fox (fox)"):
        (tmp_path / f"{name}.png").write_bytes(b"")
    feed = Feed()
    _fresh(pp, monkeypatch, feed)
    monkeypatch.setattr(pp, "GAME", pp.Game(random.Random(1)))
    monkeypatch.setattr(pp, "VERDICTS", sg.Verdicts())
    settings = {**pp.PicturePeekSource.defaults, **{k: k == "pic_folder" for k in pp.KINDS}, "folder": str(tmp_path)}
    pp.tick(settings, 0.0)
    right = pp.GAME.name
    other = "fox" if right == "Sunny Carp" else "sunny carp"
    feed.say(_message(other), _message("hello all", "kick", "Ivy", "2"))
    pp.tick(settings, 5.0)
    assert quiet.said == ["Not it, @Fern. Keep looking!"]  # plain talk isn't a guess
    feed.say(_message(right))
    pp.tick(settings, 10.0)
    assert quiet.said[1].startswith(f"Fern got it: {right}!") and len(quiet.said) == 2


def test_picture_peek_uses_the_village_critters():
    from sprigcast.store import picture_peek as pp

    found = pp.pictures({})
    assert len(found) > 100 and all(path.exists() for path, _ in found[:5])


def test_picture_peek_nobody_gets_it(monkeypatch, quiet, tmp_path):
    from sprigcast.store import picture_peek as pp

    (tmp_path / "Fern.png").write_bytes(b"")
    _fresh(pp, monkeypatch, Feed())
    monkeypatch.setattr(pp, "GAME", pp.Game(random.Random(1)))
    settings = {**pp.PicturePeekSource.defaults, **{k: k == "pic_folder" for k in pp.KINDS}, "folder": str(tmp_path), "round_s": 20, "auto_restart": False}
    pp.tick(settings, 0.0)
    pp.tick(settings, 21.0)
    assert pp.GAME.state == "waiting" and pp.GAME.winner is None and not quiet.given


def test_picture_peek_forgives_one_letter_in_a_long_name():
    from sprigcast.store import picture_peek as pp

    for guess in ("mosslet", "moslet", "mossslet", "mozslet", "msoslet"):
        assert pp.near(guess, "mosslet"), guess
    for guess in ("moss", "mosslets now", "tosslit"):
        assert not pp.near(guess, "mosslet"), guess
    assert not pp.near("kol", "koi")  # a short name has to be right


def test_picture_peek_pictures_and_ways_to_show_them(monkeypatch, quiet):
    from sprigcast.store import picture_peek as pp

    critters, fish = pp.pictures({"pictures": "critters"}), pp.pictures({"pictures": "fish"})
    assert len(critters) > 20 and len(fish) >= 90 and len(pp.pictures({"pictures": "both"})) == len(critters) + len(fish)
    names = {pp.shown_name(n): pp.answers_of(n) for _f, n in fish}
    assert names["Scalloped Hammerhead"] == ["scalloped hammerhead", "hammerhead"]
    assert names["Brown Trout"] == ["brown trout"]  # there is more than one trout
    game, settings = pp.Game(random.Random(2)), {**pp.PicturePeekSource.defaults}
    seen, styles = set(), []
    for n in range(len(fish)):
        assert game.start(fish, float(n), settings)
        seen.add(game.file)
        styles.append(game.style)
    assert len(seen) == len(fish) and styles[:4] == ["blur", "tiles", "zoom", "blur"]  # none twice, each way in turn
    assert game.start(critters, 0.0, {**settings, "reveal": "tiles"}) and game.style == "tiles"
    assert game.file in {f for f, _n in critters}  # other pictures: a new order


def test_picture_peek_photo_packs():
    import json

    from sprigcast.store import picture_peek as pp

    packs = {pack: pp.pictures({"pictures": pack}) for pack in pp.PACKS}
    assert len(packs["animals"]) >= 150 and len(packs["plants"]) >= 80 and len(packs["people"]) >= 100
    everything = pp.pictures({})
    assert len(everything) == sum(map(len, packs.values())) + len(pp.pictures({"pictures": "both"}))
    assert len({file for file, _name in everything}) == len(everything)
    for pack, found in packs.items():  # every listed photo is there, none is left over, each has an answer
        listed = json.loads((pp._art() / f"{pack}.json").read_text("utf-8"))
        assert len(found) == len(listed) == len(list((pp._art() / pack).glob("*.webp")))
        assert all(pp.answers_of(name) and pp.shown_name(name) for _file, name in found)
    names = {pp.shown_name(n): pp.answers_of(n) for _f, n in packs["animals"] + packs["people"]}
    assert names["Red Fox"] == ["red fox", "fox"] and "twain" in names["Mark Twain"]
    credits = (pp._art() / "CREDITS.txt").read_text("utf-8")
    assert "CC BY 4.0" in credits and "Library of Congress" in credits and "Poly Haven" in credits


def test_picture_peek_paints_both_looks():
    pytest.importorskip("PySide6.QtWidgets")
    from PySide6.QtWidgets import QApplication

    from sprigcast.store import picture_peek as pp

    _app = QApplication.instance() or QApplication([])

    people = pp.pictures({"pictures": "people"})
    views = [pp.sample_view(),
             {"state": "guessing", "file": str(people[0][0]), "style": "blur", "step": 3, "seed": 2, "left": "0:41", "bar": 0.7},
             {"state": "guessing", "file": str(people[0][0]), "style": "zoom", "zoom": 0.4, "seed": 2, "left": "0:30", "bar": 0.5},
             {"state": "guessing", "file": str(people[0][0]), "style": "zoom", "zoom": 1.02, "seed": 2, "left": "0:00", "bar": 0.0},
             {"state": "shown", "file": str(people[0][0]), "name": "Abraham Lincoln", "since": 0.3, "was": (4, 0.5),
              "winner": {"name": "Fern", "leaves": 33}, "next": "0:07", "top": [("Fern", 33)]},
             {"state": "stopped", "file": ""}, {"state": "paused", "file": ""}]
    for look in ("frame", "plain"):
        settings = {**pp.PicturePeekSource.defaults, "look": look}
        for view in views:
            image = pp.paint(view, settings, 1.0)
            assert (image.width(), image.height()) == (pp.W, pp.H)
        corner, wall = image.pixelColor(2, 2), image.pixelColor(pp.W // 2, 100)
        assert corner.alpha() == 0  # rounded corners in both looks
        assert (wall.alpha() == 255) == (look == "frame")  # a solid wall, or the card's glass
    assert pp._SCENE and pp._scene(1.0) is not None


def test_picture_peek_a_late_tick_never_zooms_past_the_end(monkeypatch, quiet):
    from sprigcast.store import picture_peek as pp

    _fresh(pp, monkeypatch, Feed())
    game = pp.Game(random.Random(1))
    monkeypatch.setattr(pp, "GAME", game)
    settings = {**pp.PicturePeekSource.defaults, "reveal": "zoom", "round_s": 20}
    assert game.start(pp.pictures({"pictures": "people"}), 0.0, settings) and game.style == "zoom"
    shown = pp.view(20.4, settings)  # the round's time is up but its tick hasn't come yet
    assert shown["state"] == "guessing" and shown["zoom"] == 1.0 and shown["step"] <= len(pp.STEPS) - 2


def test_picture_peek_settings_follow_the_shared_pop_up(monkeypatch, quiet):
    """User 2026-12-27 (Petal's card drawing, "looks better"): short steps of cards. Quick Start is how the picture
    shows and where chat plays, Pictures a switch card for each kind (several on at once), Rounds the rounds and the
    Leaves, then Leaderboard and Pick a Look. Every setting has one place and no row has a grey line. An older
    setup's one pick becomes the switches it stood for."""
    from sprigcast.app import plugin_steps
    from sprigcast.store import picture_peek as pp

    cls = pp.PicturePeekSource
    steps = dict(plugin_steps.plan(cls, list(cls.defaults)))
    assert list(steps) == ["Quick Start", "Pictures", "Rounds", "Leaderboard", "Pick a Look"]
    assert steps["Quick Start"] == ["reveal", "only_live", "play_twitch", "play_youtube", "play_kick", "play_tiktok"]
    assert steps["Pictures"] == [*pp.KINDS, "folder"] and set(cls.switch_cards) == set(pp.KINDS)
    assert cls.keep_one == (pp.KINDS,)  # one kind of picture always stays on
    assert steps["Rounds"] == ["round_s", "auto_restart", "next_s", "say_guesses", "say_rounds", "give_leaves",
                               "most_leaves"]
    assert steps["Leaderboard"] == ["monthly_reset", "say_winner"]
    placed = [k for keys in steps.values() for k in keys]
    assert sorted(placed) == sorted(cls.defaults) and set(cls.step_tabs) == set(steps)
    assert not getattr(cls, "hints", None) and "pictures" not in cls.defaults
    assert cls.place_cards == tuple(sg.PLACE_DEFAULTS) and set(cls.pick_cards["reveal"]) == {k for k, _ in cls.choices["reveal"]}
    assert all(k not in cls.defaults for k in ("every_bloom", "only_blooms")) and not any("cost" in k for k in cls.defaults)

    critters, fish, people = (pp.pictures({k: k == f"pic_{kind}" for k in pp.KINDS}) for kind in ("critters", "fish", "people"))
    both = pp.pictures({**{k: False for k in pp.KINDS}, "pic_critters": True, "pic_people": True})
    assert len(both) == len(critters) + len(people) and len(fish) >= 90
    everything = pp.pictures(dict(cls.defaults))
    assert pp.pictures({k: False for k in pp.KINDS}) == everything  # nothing on: the built-in ones all play
    assert pp.carried({"pictures": "both", "round_s": 30}) == {"round_s": 30, **{k: k in pp.KINDS[:2] for k in pp.KINDS}}
    assert pp.carried({"pictures": "all", "pic_fish": False}) == {"pic_fish": False}  # the switches win once saved
    assert pp.pictures({"pictures": "people"}) == people

    _fresh(pp, monkeypatch, Feed())
    pp.BOARD.add("twitch:1", "Fern", 38, 100.0)
    pp.BOARD.add("twitch:1", "Fern", 1200, 101.0)
    pp.BOARD.add("kick:2", "Moss", 40, 102.0)
    assert pp.board_rows() == [("Fern", "1,238", "2", "1,200"), ("Moss", "40", "1", "40")]
    pp.BOARD.winners = [{"month": "2026-11", "key": "twitch:1", "name": "Fern", "score": 5600}]
    assert pp.past_winners() == [("November 2026", "Fern", "5,600 Leaves")]
    before = pp.GAME.version
    pp.reset_month_now()
    assert not pp.BOARD.rows and pp.BOARD.best and pp.BOARD.winners and pp.GAME.version == before + 1


def test_a_round_can_be_tried_before_going_live(monkeypatch, quiet):
    from sprigcast.store import letter_race as lr
    from sprigcast.store import picture_peek as pp
    from sprigcast.store import tier_vote as tv

    monkeypatch.setattr(sg, "live_now", lambda: False)
    for module, start, on in ((tv, "start_now", "voting"), (pp, "next_round", "guessing"), (lr, "next_round", "answering")):
        _fresh(module, monkeypatch, Feed())
        monkeypatch.setattr(module, "GAME", module.Game())
        settings = dict(next(v for k, v in vars(module).items() if k.endswith("Source") and k != "Source").defaults)
        module.tick(settings, 0.0)
        assert module.GAME.state == "stopped"
        getattr(module, start)(settings, 1.0)
        module.tick(settings, 2.0)
        assert module.GAME.state == on
        module.stop(settings, 3.0)
        module.tick(settings, 4.0)
        assert module.GAME.state == "stopped"


@pytest.mark.parametrize("name", ["tier_vote", "picture_peek", "letter_race"])
def test_a_round_card_paints_at_every_moment_and_can_hide(name, monkeypatch, quiet):
    pytest.importorskip("PySide6.QtWidgets")
    import importlib

    from PySide6.QtWidgets import QApplication

    _app = QApplication.instance() or QApplication([])
    module = importlib.import_module(f"sprigcast.store.{name}")
    feed = Feed()
    _fresh(module, monkeypatch, feed)
    monkeypatch.setattr(module, "GAME", module.Game())
    source = next(v for k, v in vars(module).items() if k.endswith("Source") and k != "Source")
    settings = {**source.defaults, "vote_s": 5, "round_s": 10, "answer_s": 10, "review_s": 3, "next_s": 5}
    feed.say(_message("before"))
    states = set()
    for n in range(200):
        now = n * 0.25
        if n % 4 == 0:
            if n == 8:
                letter = getattr(module.GAME, "letter", "") or "S"
                feed.say(_message("S" if name == "tier_vote" else f"{letter}ox"))
            module.tick(settings, now)
        shown = module.view(now)
        states.add(shown["state"])
        assert not module.paint(shown, settings, 0.25).isNull()
    assert len(states) >= 2
    card = source("x", {"hide_idle": True})
    monkeypatch.setattr(module, "GAME", module.Game())
    frame = card.video_frame()
    assert frame is not None and frame[..., 3].max() == 0 and card.video_frame() is None  # empty, sent once


# Letter Race ------------------------------------------------------------------------------------------------

def _letter_round(lr, monkeypatch, feed, category="An animal", letter="B", **more):
    """A Letter Race round on `category` that asks for `letter`."""
    _fresh(lr, monkeypatch, feed)
    game = lr.Game(random.Random(2))
    monkeypatch.setattr(lr, "GAME", game)
    monkeypatch.setattr(lr, "_blocked", lambda: None)
    monkeypatch.setattr(lr.lw, "letters", lambda allowed, among, enough=lr.lw.ENOUGH: letter)
    settings = {**lr.LetterRaceSource.defaults, "categories": category, "answer_s": 20, "review_s": 5,
                "endless": "rounds" not in more, **more}  # a test that names its rounds has the switch off
    lr.tick(settings, 0.0)
    assert (game.state, game.letter, game.category) == ("answering", letter, category.partition("|")[0].strip())
    return game, settings


def test_letter_race_answers_and_scores(monkeypatch, quiet):
    from sprigcast.store import letter_race as lr

    assert lr.fits("Bear", "B") == "bear" and lr.fits("!bear", "B") == "" and lr.fits("cat", "B") == ""
    assert lr.shown_of("bat!!") == "Bat" and lr.shown_of("  polar   bear ") == "Polar bear"
    assert lr.categories_of("An animal\nA tree | oak, elm\n\n") == [("An animal", ""), ("A tree", "oak, elm")]
    feed = Feed()
    game, settings = _letter_round(lr, monkeypatch, feed)
    feed.say(_message("bear"), _message("Bear", "kick", "Ivy", "2"), _message("bat", "youtube", "Moss", "3"),
             _message("bison", user="Fern", uid="1"),  # a second answer from Fern doesn't count
             _message("bison", user="Rue", uid="4"),
             _message("!nope bison", user="Mod", uid="9", badges=("moderator",)))
    lr.tick(settings, 1.0)
    lr.tick(settings, 21.0)
    assert game.state == "review" and len(game.answers) == 4
    lr.tick(settings, 27.0)
    given = dict(quiet.given)
    assert given == {"twitch:1": 8, "kick:2": 8, "youtube:3": 25}  # shared, shared, unique and first; Rue's thrown out


def test_letter_race_places_only_answers_that_fit_the_category(monkeypatch, quiet):
    from sprigcast.store import letter_race as lr

    feed = Feed()
    game, settings = _letter_round(lr, monkeypatch, feed)
    mod = dict(user="Mod", uid="9", badges=("moderator",))
    feed.say(_message("banana"),  # a fruit: not placed, and Fern may try again
             _message("table", "kick", "Ivy", "2"),  # the wrong letter
             _message("bxqz", "youtube", "Moss", "3"),  # no word at all
             _message("Bees!", user="Rue", uid="4"), _message("bee", "kick", "Sky", "5"),  # one answer, said two ways
             _message("butterflies", "youtube", "Ash", "6"),
             _message("blorptail", user="Kit", uid="7"))  # nobody's list has it, until a moderator says so
    lr.tick(settings, 1.0)
    assert set(game.answers) == {"twitch:4", "kick:5", "youtube:6"}
    assert game.answers["twitch:4"]["answer"] == "bee" and game.answers["twitch:4"]["shown"] == "Bees"
    assert game.answers["youtube:6"]["answer"] == "butterfly"
    feed.say(_message("bear"), _message("!yes blorptail", **mod))
    lr.tick(settings, 2.0)
    assert {"twitch:1", "twitch:7"} <= set(game.answers)  # Fern's second try, and Kit's let in
    assert lr.BOARD.extra["also"] == {"animal": ["blorptail"]}
    lr.tick(settings, 21.0)
    lr.tick(settings, 27.0)
    assert dict(quiet.given) == {"twitch:4": 8, "kick:5": 8, "youtube:6": 25, "twitch:1": 20, "twitch:7": 20}  # 25: fastest
    game.start([("An animal", "")], 30.0, settings, lr.BOARD.extra["also"])  # kept for the rounds after
    assert game.answer("twitch:7", "Kit", "twitch", "Blorptail")

    off, settings = _letter_round(lr, monkeypatch, Feed(), check_answers=False)  # Check Answers off: the letter decides
    assert off.allowed is None and off.answer("twitch:1", "Fern", "twitch", "banana")
    own, settings = _letter_round(lr, monkeypatch, Feed(), "A tree in my yard | birch, Beech", "B")  # the streamer's own
    assert not own.answer("twitch:1", "Fern", "twitch", "bear") and own.answer("twitch:1", "Fern", "twitch", "beeches")
    free, settings = _letter_round(lr, monkeypatch, Feed(), "Something I said on stream", "B")  # nothing to check against
    assert free.allowed is None and free.answer("twitch:1", "Fern", "twitch", "banana")


def test_letter_race_says_if_an_answer_counts(monkeypatch, quiet):
    from sprigcast.store import letter_race as lr

    feed = Feed()
    monkeypatch.setattr(lr, "VERDICTS", sg.Verdicts())
    game, settings = _letter_round(lr, monkeypatch, feed)
    quiet.said.clear()
    feed.say(_message("bear"), _message("banana", user="Ivy", uid="2"), _message("table", user="Moss", uid="3"),
             _message("but why is it so late", user="Rue", uid="4"))
    lr.tick(settings, 1.0)
    assert quiet.said == [f"Yes, @Fern, that counts! Not one for {game.category}, @Ivy. Try again!"]
    feed.say(_message("banana", user="Ash", uid="5"))
    lr.tick({**settings, "say_rounds": False}, 9.0)
    assert len(quiet.said) == 1


def test_letter_race_asks_only_letters_a_category_has_answers_for():
    from sprigcast import letter_words as lw
    from sprigcast.store import letter_race as lr

    every = lr.categories_of(lr.CATEGORIES)
    assert len(every) == 30
    for category, _own in every:
        allowed = lw.answers(category)
        assert allowed and len(allowed) >= 100, category  # every built-in category has its list
        letters = lw.letters(allowed, lr.LETTERS)
        assert len(letters) >= 9, (category, letters)
        for letter in letters:
            assert sum(1 for w in allowed if w[0] == letter.lower()) >= lw.ENOUGH
    assert "K" not in lw.letters(lw.answers("A color"), lr.LETTERS)  # no colour most people know starts with K
    assert lw.right("sunny", lw.answers("A word that describes the weather")) == "sunny"
    assert lw.right("bat", lw.answers("A word that describes the weather")) == ""
    assert lw.right("Ice cream!", lw.answers("Something cold")) == "ice cream"
    assert lw.right("foxes", lw.answers("An animal")) == "fox" and lw.right("the fox", lw.answers("An animal")) == "fox"
    game, last = lr.Game(random.Random(5)), ""
    for n in range(120):
        assert game.start(every, float(n), {"check_answers": True})
        assert game.letter != last  # never the same letter twice in a row
        assert game.letter in lw.letters(game.allowed, lr.LETTERS)
        last = game.letter
    assert not lr.Game().start([("A thing", "oak")], 0.0, {})  # one right answer: no letter can be asked
    hard = lr.Game(random.Random(1))
    seen = set()
    for n in range(400):
        hard.start([("An animal", "")], float(n), {"hard_letters": True})
        seen.add(hard.letter)
    assert seen & set(lr.HARD_LETTERS) and not set("QUVXYZ") & {g for g in lr.LETTERS}


def test_letter_race_ways_to_play_rounds_and_bonuses(monkeypatch, quiet):
    from sprigcast.store import letter_race as lr

    def play(mode, lines, **more):
        feed = Feed()
        game, settings = _letter_round(lr, monkeypatch, feed, mode=mode, **more)
        quiet.given.clear()
        feed.say(*lines)
        lr.tick(settings, 1.0)
        lr.tick(settings, 21.0)
        lr.tick(settings, 27.0)
        totals: dict[str, int] = {}
        for key, leaves in quiet.given:
            totals[key] = totals.get(key, 0) + leaves
        return game, settings, totals

    lines = [_message("bear"), _message("bat", "kick", "Ivy", "2"), _message("bear", "youtube", "Moss", "3"),
             _message("bumblebee", user="Rue", uid="4"), _message("boa", user="Kit", uid="5")]
    _game, _s, given = play("fastest", lines)  # the first three: all, three quarters, half; then Shared Leaves
    assert given == {"twitch:1": 20, "kick:2": 15, "youtube:3": 10, "twitch:4": 8, "twitch:5": 8}
    _game, _s, given = play("longest", lines)  # "bumblebee" is the longest
    assert given == {"twitch:1": 8, "kick:2": 8, "youtube:3": 8, "twitch:4": 20, "twitch:5": 8}
    game, _s, given = play("many", [_message("bear"), _message("bat"), _message("Bats"), _message("banana"),
                                    _message("bear", "kick", "Ivy", "2"),
                                    *(_message(w, "youtube", "Moss", "3") for w in
                                      ("bee", "boa", "bison", "badger", "baboon", "bobcat", "beaver", "bull", "bug"))])
    assert [r["answer"] for r in game.answers.values() if r["who"] == "twitch:1"] == ["bear", "bat"]  # not twice
    assert len([r for r in game.answers.values() if r["who"] == "youtube:3"]) == lr.MANY_EACH
    assert given == {"twitch:1": 8 + 20 + 5, "kick:2": 8, "youtube:3": lr.MANY_EACH * 20}  # Fern's bat came first

    # Rounds per Game: two rounds, a streak for a gold answer in both, then the winners and the winner's Leaves
    feed = Feed()
    game, settings = _letter_round(lr, monkeypatch, feed, rounds=2, next_s=5, winner_leaves=50)
    quiet.given.clear()
    feed.say(_message("bear"), _message("bat", "kick", "Ivy", "2"))
    for now in (1.0, 21.0, 27.0):
        lr.tick(settings, now)
    assert game.state == "done" and lr.view(27.0)["round"] == (1, 2)
    lr.tick(settings, 33.0)
    assert (game.state, game.round) == ("answering", 2)
    feed.say(_message("bison"), _message("bear", "kick", "Ivy", "2"), _message("bear", "youtube", "Moss", "3"))
    for now in (34.0, 54.0, 60.0):
        lr.tick(settings, now)
    assert [r for r in game.scores if r["key"] == "twitch:1"][0]["streak"] == 2
    lr.tick(settings, 66.0)
    assert game.state == "over" and [w["key"] for w in game.podium] == ["twitch:1", "kick:2", "youtube:3"]
    totals: dict[str, int] = {}
    for key, leaves in quiet.given:
        totals[key] = totals.get(key, 0) + leaves
    assert totals == {"twitch:1": (20 + 5) + (20 + 5 + 5) + 50, "kick:2": 20 + 8, "youtube:3": 8}
    assert any(s.startswith("Fern wins Letter Race with 105 Leaves") for s in quiet.said)
    shown = lr.view(66.5)
    assert shown["state"] == "over" and shown["winners"][0] == ("Fern", "twitch", 105)
    lr.tick(settings, 80.0)
    assert (game.state, game.round, game.totals) == ("answering", 1, {})  # a new game
    assert [name for _n, name in game.cues][-3:] == ["pass", "bloom", "level"]


def test_letter_race_plays_each_moment_once(monkeypatch, quiet):
    from sprigcast import word_bloom_sound
    from sprigcast.store import letter_race as lr

    feed = Feed()
    game, settings = _letter_round(lr, monkeypatch, feed)
    monkeypatch.setattr(word_bloom_sound, "sfx", lambda name: np.ones((100, 2), np.float32))
    monkeypatch.setattr(word_bloom_sound, "warm", lambda with_music=True: None)
    leaf = lr.LetterRaceSource("x", {})
    assert not leaf.read_block(64).any()  # the round began before the leaf came: not played
    feed.say(_message("bear"))
    lr.tick(settings, 1.0)
    assert leaf.read_block(64).max() == pytest.approx(0.8) and leaf.read_block(64)[:36].all()  # "find", at Sound Level
    assert not leaf.read_block(64).any()
    muted = lr.LetterRaceSource("y", {"sounds": False})
    game.cue("pass")
    assert not muted.read_block(64).any() and leaf.read_block(64).any()


def test_letter_race_writes_nothing_over_the_boards_rim():
    """Every category, the widest names and the longest answers: all that is written stays on the felt."""
    pytest.importorskip("PySide6.QtWidgets")
    from PySide6.QtGui import QImage
    from PySide6.QtWidgets import QApplication

    from sprigcast.store import letter_race as lr

    _app = QApplication.instance() or QApplication([])
    for letter in lr.LETTERS + lr.HARD_LETTERS:
        assert not lr._picture(f"letters/{letter}").isNull(), letter
    assert not lr._picture("board").isNull() and not lr._picture("slip-paper").isNull() and not lr._picture("slip-brass").isNull()
    settings = dict(lr.LetterRaceSource.defaults)
    wide = [("W" * 25, "twitch")] * lr.MOST_NAMES
    long_rows = [("Bioluminescent jellyfish in the deep sea", "a_very_long_viewer_name_here", "kick",
                  ("gold", "plain", "out")[i % 3], 100_000, 12) for i in range(lr.MOST_SHOWN)]
    categories = [c for c, _own in lr.categories_of(lr.CATEGORIES)]
    categories += ["Something you would never ever want to find", "W" * 48, "Supercalifragilisticexpialidocious things"]
    views = []
    for category in categories:
        views.append({"state": "answering", "letter": "W", "category": category, "count": 24, "left": "10:00",
                      "names": wide, "bar": 0.5})
        views.append({"state": "done", "letter": "M", "category": category, "count": 30, "next": "10:00",
                      "rows": long_rows, "more": 14})
    views += [{"state": "review", "letter": "B", "category": categories[0], "count": 30, "left": "10:00",
               "rows": long_rows, "more": 14},
              {"state": "waiting", "letter": "B", "category": categories[0], "count": 0, "rows": [], "more": 0},
              {"state": "stopped", "letter": ""}, {"state": "paused", "letter": "T"},
              {"state": "over", "letter": "B", "next": "10:00", "winners": [("W" * 25, "twitch", 1_000_000)] * 3},
              {"state": "over", "letter": "B", "next": "10:00", "winners": []}]
    views += [{**v, "mode": mode, "round": (50, 50)} for v in views[:2] for mode in ("fastest", "many", "longest")]
    for count in range(1, 10):  # (Petal's review, 2026-12-31) slips and names are larger while there are few
        views += [{**views[0], "count": count, "names": wide[:count]}, {**views[1], "count": count, "rows": long_rows[:count]}]
    long_title = {**settings, "title": "My Extremely Long Letter Race Title That Goes On And On And On"}
    left, top, right, bottom = (int(v) for v in lr.SAFE)
    lr._BARE = True
    try:
        for view in views:
            for look in (settings, long_title):
                image = lr.paint(view, look, 1.0).convertToFormat(QImage.Format.Format_ARGB32)
                alpha = np.frombuffer(image.constBits(), np.uint8).reshape(lr.H, lr.W, 4)[..., 3]
                assert alpha[top:bottom, left:right].any()
                outside = alpha.copy()
                outside[top:bottom, left:right] = 0
                assert not outside.any(), (view["state"], view.get("category"))
    finally:
        lr._BARE = False


def test_letter_race_answers_and_names_are_larger_while_few():
    """(Petal's review, 2026-12-31) A few answers sat small in a corner of an empty board."""
    from sprigcast.store import letter_race as lr

    sizes = [lr._spots(n)[0] for n in range(1, lr.MOST_SHOWN + 1)]
    assert sizes[0] == lr.SLIP_MOST and sizes[-1] == 1.0 and sizes == sorted(sizes, reverse=True)
    for count in range(1, lr.MOST_SHOWN + 1):
        size, wide, spots = lr._spots(count)
        assert len(spots) == count and wide * size <= 768.01
        assert all(x + wide * size <= 1192.01 and y >= 140 and y + 48 * size <= 604.01 for x, y in spots)  # over the foot
        columns = {}
        for x, y in spots:
            columns.setdefault(x, []).append(y)
        assert all(b - a >= 48 * size for ys in columns.values() for a, b in zip(ys, ys[1:]))  # none over another
        assert len({len(ys) for ys in columns.values()}) == 1 or count % 2

    last = 99.0
    for count in range(1, lr.MOST_NAMES + 1):
        size, spots = lr._chips([150.0] * count, 770, 500)
        assert size <= last and len(spots) == count  # never one left out to keep the rest large
        assert all(x + 150 * size <= 770 and y + 48 * size <= 500 for x, y in spots)
        last = size
    assert lr._chips([150.0], 770, 500)[0] == lr.CHIP_SIZES[0] and last == lr.CHIP_SIZES[-1]


def test_letter_race_a_larger_slip_never_shows_less_of_an_answer():
    """(Petal, 2026-12-31) One long answer alone was cut sooner than the same one among eight."""
    pytest.importorskip("PySide6.QtWidgets")
    from PySide6.QtGui import QImage, QPainter
    from PySide6.QtWidgets import QApplication

    from sprigcast.store import letter_race as lr

    _app = QApplication.instance() or QApplication([])
    image = QImage(8, 8, QImage.Format.Format_ARGB32)
    p = QPainter(image)
    pen = lr.sg.Pen(p, dict(lr.LetterRaceSource.defaults))

    def seen(count, words, who):
        size, _wide, _spots, said = lr._laid(pen, [(words, who, "+1000")] * count)
        (shown, big), (name, _small), under = said[0]
        assert big * size >= 22  # never smaller than on the full board
        return len(shown), len(name), under

    try:
        for words in ("Bioluminescent jellyfish in the deep sea", "Mammoth woolly mammal wandering homeward", "Bat"):
            for who in ("a_very_long_viewer_name_here", "Ivy"):
                full = seen(8, words, who)
                assert not full[2]
                for count in range(1, 8):
                    answer, name, _under = seen(count, words, who)
                    assert answer >= full[0] and name >= full[1], (count, words, who)
        assert seen(1, "Bioluminescent jellyfish in the deep sea", "a_very_long_viewer_name_here")[:2] == (40, 28)
        assert not seen(1, "Bat", "Ivy")[2]  # short ones stay side by side
    finally:
        p.end()


def _race_moments(lr):
    names = [(n, "twitch") for n in ("Budling", "Hootlet", "Kettlekit", "Moplet", "Fernbeetle", "Ivy")]
    asked = {"state": "answering", "letter": "B", "category": "Something you find at the beach", "left": "0:24",
             "mode": "classic", "count": 6, "names": names, "bar": 0.63}
    slips = [("Bioluminescent jellyfish in the deep sea", "a_very_long_viewer_name", "kick", kind, 100, 3)
             for kind in ("gold", "plain", "out")]
    done = lr.sample_view()
    return {"answering": asked, "spinning": {**asked, "names": [], "count": 0, "spin": 0.4}, "low": {**asked, "bar": 0.1},
            "done": done, "long": {**done, "rows": slips}, "review": {**done, "state": "review", "left": "0:08", "more": 3},
            "none": {**done, "state": "waiting", "rows": []},
            "over": {"state": "over", "letter": "B", "next": "0:08", "winners": [("Moplet", "kick", 120)]},
            "stopped": {"state": "stopped", "letter": ""}, "paused": {"state": "paused", "letter": "T"}}


def test_letter_race_the_engines_board_looks_like_the_painted_one():
    """The board handed to the engine as kept parts (Maple's 24/7 Mac, 2026-12-31) is the board painted whole."""
    pytest.importorskip("PySide6.QtWidgets")
    from PySide6.QtWidgets import QApplication

    from sprigcast.core import drawn, painted
    from sprigcast.store import letter_race as lr

    _app = QApplication.instance() or QApplication([])
    settings, parts = dict(lr.LetterRaceSource.defaults), drawn.Parts()
    for name, view in _race_moments(lr).items():
        whole = painted.Frame()(lr.paint(view, settings, 1.0)).astype(int)
        assert np.abs(whole - lr.listed(parts, view, settings, 1.0).picture()).max() <= 3, name


def test_letter_race_a_tick_of_the_ring_paints_only_the_ring(monkeypatch, caplog):
    pytest.importorskip("PySide6.QtWidgets")
    from PySide6.QtWidgets import QApplication

    from sprigcast.core import drawn
    from sprigcast.store import letter_race as lr

    _app = QApplication.instance() or QApplication([])
    settings, parts = dict(lr.LetterRaceSource.defaults), drawn.Parts()
    asked = _race_moments(lr)["answering"]

    def art(view):
        return {p.key for p in lr.listed(parts, view, settings, 1.0).places}

    first = art(asked)
    assert {k.split(":")[0] for k in art({**asked, "bar": 0.62}) - first} == {"ring"}
    assert {k.split(":")[0] for k in art({**asked, "bar": 0.62, "left": "0:23"}) - first} == {"ring", "right"}
    one_more = {**asked, "bar": 0.62, "left": "0:23", "count": 7, "names": [*asked["names"], ("Willow", "kick")]}
    before = art({**one_more, "count": 6, "names": asked["names"]})
    assert {k.split(":")[0] for k in art(one_more) - before} == {"answers so far", "name 6"}

    source = lr.LetterRaceSource("race", {})  # the engine gets the list; without it, a picture as before
    monkeypatch.setattr(lr, "view", lambda now: dict(asked))
    monkeypatch.setattr("sprigcast.core.painted.DRAW_ASIDE", False)
    monkeypatch.setattr(drawn, "ENGINE", True)
    assert isinstance(source.video_frame(), drawn.Drawn) and source.video_frame() is None
    monkeypatch.setattr(drawn, "ENGINE", False)
    assert isinstance(source.video_frame(), np.ndarray)

    monkeypatch.setattr(lr, "_SLOW", {"at": float("-inf"), "more": 0})  # a slow board says so, once a minute
    with caplog.at_level("INFO"):
        lr._slow(0.01, 1, 12, asked)
        lr._slow(0.12, 2, 12, asked)
        lr._slow(0.12, 2, 12, asked)
    said = [r.getMessage() for r in caplog.records if "letter race" in r.getMessage()]
    assert said == ["letter race: drawing the board took 120 ms (answering, 2 of 12 parts painted)"]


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

    assert pg.FISH_COUNT > 151 + 50 and len(pg.CURIOS) >= 20 and len(pg.FISH_BY_ID) == len(pg.ROWS)  # ids unique
    assert pg.REAL_COUNT >= 60 and len({r["name"] for r in pg.ROWS if not r.get("real")}) == 182  # ours: unique names
    assert sum(1 for r in pg.ROWS if r["rarity"] == "legendary" and not r.get("real")) >= 16
    for spot in pg.SPOTS:
        ours = sum(1 for f in pg.SPOTS[spot]["fish"] if not pg.ROW_BY_ID[f].get("real"))
        assert ours == (0 if spot == pg.SEA else 36)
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


def test_seaside_cove_has_only_sea_creatures_and_ponds_get_shellfish():
    from sprigcast import pond_game as pg

    sea = {pg.ROW_BY_ID[f]["kind"] for f in pg.SPOTS[pg.SEA]["fish"]}
    assert {"great-white-shark", "manta-ray", "common-octopus", "giant-squid", "blue-crab", "american-lobster",
            "hard-clam", "queen-conch"} <= sea and len(sea) >= 30
    groups = {pg.ROW_BY_ID[f]["group"] for f in pg.SPOTS[pg.SEA]["fish"]}
    assert {"crustacean", "shellfish", "ray", "shark", "squid", "fish"} <= groups
    for season in pg.SEASONS:
        for time in pg.TIMES:
            for f in pg.pool(pg.SEA, season, time):
                row = pg.ROW_BY_ID[f]
                assert row["curio"] or row["spot"] == pg.SEA  # no bluegill in the sea
    pond = {pg.ROW_BY_ID[f].get("group") for spot in ("garden", "marsh", "pine") for f in pg.SPOTS[spot]["fish"]}
    assert {"crustacean", "shellfish"} <= pond
    assert "bull-shark" in pg.SPOTS["marsh"]["fish"] and "river-stingray" in pg.SPOTS["marsh"]["fish"]
    assert 2 < pg.kilos(pg.ROW_BY_ID["giant-squid"], 1000) < 400  # mostly arms
    assert 0.2 < pg.kilos(pg.ROW_BY_ID["blue-crab"], 17) < 1.0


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


def test_the_shop_takes_leaves_and_bait_is_owned_and_used_up(monkeypatch, quiet, tmp_path):
    from sprigcast.store import pond_cast as pc

    feed = Feed()
    _fresh(pc, monkeypatch, feed)
    _own_pouch(pc, monkeypatch, tmp_path)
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
    # bait is owned: a viewer who chats gets the day's Worms once, buys more, and each cast uses one up
    assert pc.bag_of("twitch:1") == {"worm": 5}  # for chatting today, and only once however much they chat
    feed.say(_message("!pond rod bamboo"), _message("!cast honey"))
    pc.tick(settings, 4.0)
    assert pc.POND.now is None and any("no Honey Drop in your bag" in s for s in quiet.said)  # none owned: no cast
    feed.say(_message("!pond buy honey 2"), _message("!pond buy worm 50"), _message("!cast honey"))
    pc.tick(settings, 5.0)
    assert wallet["twitch:1"] == 600 - 2 * 60 - 50 * 5 - 25  # two Honey Drops, fifty Worms, then the cast
    assert pc.POND.now["bait"] == "honey" and pc.POND.now["rod"] == "bamboo"
    assert pc.bag_of("twitch:1") == {"worm": 55, "honey": 1}
    feed.say(_message("!pond bait"), _message("!cast mystery", "kick", "Ivy", "2"))
    pc.tick(settings, 6.0)
    assert any("55 Worm, 1 Honey Drop" in s for s in quiet.said)
    assert not any(c["key"] == "kick:2" for c in pc.POND.line)  # unknown bait: told the shop, no cast
    assert pc.bag_of("kick:2") == {"worm": 5}
    for n in range(5):  # a plain cast uses a Worm while there is one, and says when the last one went
        pc.POND.now = None
        pc.POND.cast("kick:2", "Ivy", "kick", 7.0 + n, settings, paid=True)
        pc.tick(settings, 7.0 + n)
        assert pc.POND.now["key"] == "kick:2" and pc.POND.now["bait"] == "worm"
    assert pc.bag_of("kick:2") == {} and sum("that was your last Worm" in s for s in quiet.said) == 1
    pc.POND.now = None
    pc.POND.cast("kick:2", "Ivy", "kick", 20.0, settings, "star", paid=True)
    pc.tick(settings, 20.0)
    assert pc.POND.now["key"] == "kick:2" and pc.POND.now["bait"] == ""  # nothing in the bag: a bare hook
    shop = pc.extension_shop(settings)["items"]
    assert shop[0] == ["worm", "Worm", 5, "fewer boots, more uncommon fish"] and len(shop) == len(pc.pg.BAIT)
    assert all(len(row[3]) <= 60 for row in shop)  # the extension's whole snapshot is small
    from sprigcast import acorn_extras

    assert acorn_extras.pouch("twitch:1")["bait-worm"] == 55  # where the extension's page reads the bag
    pc.tick(settings, 60.0)  # the thanks for the day's Worms are said together, once
    assert sum("Worms for chatting today" in s for s in quiet.said) == 1 and "Fern, Ivy got 5 Worms" in "".join(quiet.said)
    wallet["twitch:1"] = 5000
    assert pc.extension_buy(settings, "twitch:1", "Fern", "worm", 200) == "Bought 44 Worm: you have 99 now."
    assert pc.extension_buy(settings, "twitch:1", "Fern", "worm", 3) == "Your bag is full of Worms."
    wallet["twitch:1"] = 10
    assert pc.extension_buy(settings, "twitch:1", "Fern", "star", 1) == "1 Star Crumb costs 200 Leaves."
    assert pc.extension_buy(settings, "twitch:1", "Fern", "boot", 1) == "No bait called that."


def test_each_bait_draws_its_own_creatures():
    from sprigcast import pond_game as pg

    def share(bait, kinds):
        table = pg.weights("cove", "twig", bait)
        total = sum(w for _f, w in table)
        return sum(w for f, w in table if not pg.ROW_BY_ID[f]["curio"] and pg.type_of(pg.kind_of(f) or f) in kinds) / total

    assert share("dough", ("crustacean", "shellfish")) > share("", ("crustacean", "shellfish")) + 0.2
    assert share("shrimp", ("shark", "ray", "squid")) > 2 * share("", ("shark", "ray", "squid"))
    assert all(set(draws) <= set(pg.TYPES) for draws in pg.BAIT_DRAWS.values())
    assert set(pg.BAIT_DRAWS) == set(pg.BAIT) == set(pg.BAIT_SAYS) and pg.REGULAR_BAIT in pg.BAIT
    pond = pg.Pond(random.Random(1))
    pond.cast("a", "A", "twitch", 0.0, {})
    pond.cast("b", "B", "twitch", 0.0, {})
    bare = pond.next_cast(0.0, lambda cast: ("twig", ""))["bite_at"]
    pond.now = None
    pond.rng = random.Random(1)
    assert pond.next_cast(0.0, lambda cast: ("twig", "worm"))["bite_at"] < bare  # bait: a bite comes sooner


def _own_pouch(pc, monkeypatch, tmp_path):
    """A Pouch file of the test's own (bait is kept there), and nobody has had the day's Worms yet."""

    monkeypatch.setattr(pc, "_DAILY", {"day": 0, "seen": set(), "names": [], "since": None, "place": "twitch", "count": 0})


def _hook(pc, rarity, now, settings, rng_seed=1, rod="twig"):
    """Put a cast with this rarity on the line (a fish picked by hand) and let it bite."""
    from sprigcast import pond_game as pg

    fish = next(r for r in pg.ROWS if r["rarity"] == rarity and not r["curio"])
    pc.POND.now = {"key": "twitch:1", "name": "Fern", "place": "twitch", "bait": "", "rod": rod, "bite_at": now}
    real = pg.catch

    def fixed(rng, spot="garden", rod="twig", bait="", season="summer", time="day", boost=None, weather=""):
        got = real(rng, spot, rod, bait, season, time, boost, weather)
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
    feed.say(_message("!reel"), _message("!reel", "kick", "Ivy", "2"), _message("!reel", "kick", "Ivy", "2"))
    pc.tick(settings, 2.0)
    assert fight.reels == 1  # Fern cast it and can't help; Ivy counts once a second
    feed.say(_message("!reel", "kick", "Ivy", "2"), _message("!reel", "youtube", "Oak", "3"),
             _message("!reel", "youtube", "Moss", "4"))
    pc.tick(settings, 3.5)
    feed.say(_message("!reel", "kick", "Ivy", "2"), _message("!reel", "youtube", "Oak", "3"))
    pc.tick(settings, 5.0)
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
    fight.snap_at, fight.reels = 5.0, fight.need + 2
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
    kinds = {pg.kind_of(f) for f in pg.SPOTS[spot]["fish"]}
    assert book.found("k", spot) == len(pg.SPOTS[spot]["fish"]) and book.found("k") == len(kinds)
    assert book.total() == pg.FISH_COUNT
    again = book.add("j", "Ivy", {"id": "yeti-carp", "cm": 200, "spot": spot, "rarity": "legendary"})
    assert again["record"] and book.records["yeti-carp"]["name"] == "Ivy" and not again["page"]
    assert not book.add("j", "Ivy", {"id": "old-garden-boot", "cm": 30, "spot": spot, "rarity": "junk"})["new"]
    duck = book.add("j", "Ivy", {"id": "rubber-duck", "cm": 20, "spot": spot, "rarity": "treasure"})
    assert duck["new"] and not duck["record"] and book.curios("j") == 2 and book.found("j") == 1


def test_the_log_keeps_details_and_makes_size_boards():
    from sprigcast import pond_game as pg

    log = pg.Log({})

    def caught(kind, cm, kg):
        return {"id": kind, "cm": cm, "kg": kg, "stars": 2, "spot": "cove", "season": "summer", "time": "day"}

    log.add("t:1", "Fern", caught("bull-shark", 200, 90), 10.0, "moon", "star", ("Ivy",))
    entry = log.add("t:1", "Fern", caught("bull-shark", 180, 70), 20.0)
    assert entry["n"] == 2 and entry["cm"] == 200 and entry["at"] == 10 and entry["helped"] == ["Ivy"]
    log.add("k:2", "Ivy", caught("great-white-shark", 200, 95), 30.0)
    log.add("k:2", "Ivy", caught("blue-crab", 20, 0.5), 31.0)
    assert log.add("k:2", "Ivy", {"id": "rubber-duck", "cm": 20, "curio": True}, 32.0) is None
    assert [r["name"] for r in log.biggest()] == ["Fern", "Ivy"]  # a tie: the earlier catch
    assert [r["name"] for r in log.biggest("", "kg")] == ["Ivy", "Fern"]
    assert [r["kind"] for r in log.biggest("shark")] == ["bull-shark", "great-white-shark"]
    assert [r["name"] for r in log.biggest("crustacean")] == ["Ivy"] and not log.biggest("ray")
    assert [r["cm"] for r in log.biggest("bull-shark")] == [200]
    assert log.who("@fern") == "t:1" and log.pages("k:2")[0][0] == "great-white-shark"
    old = pg.Log({})
    old.take_old({"t:9": {"blue-crab": 18, "rubber-duck": 20}}, {"t:9": "Oak"})
    assert old.biggest()[0]["name"] == "Oak" and list(old.fish["t:9"]) == ["blue-crab"]


def test_reel_shares_follow_the_pulls():
    from sprigcast import pond_game as pg

    assert pg.shares(100, {"a": 3, "b": 1}) == {"a": 75, "b": 25} and pg.shares(10, {}) == {}
    split = pg.shares(100, {"a": 1, "b": 1, "c": 1})
    assert sum(split.values()) == 100 and max(split.values()) - min(split.values()) == 1
    assert pg.shares(4, {"a": 9, "b": 1}, 5) == {"a": 5, "b": 5}


def test_helpers_get_their_share_and_the_book_opens(monkeypatch, quiet):
    from PySide6.QtWidgets import QApplication

    _app = QApplication.instance() or QApplication([])
    from sprigcast.store import pond_cast as pc

    feed = Feed()
    _fresh(pc, monkeypatch, feed)
    monkeypatch.setitem(pc._STATE, "sheet", None)
    settings = {**pc.PondCastSource.defaults, "help_share": 50, "help_leaves": 5, "daily_bait": 0}
    fish = {"id": "bull-shark", "name": "Bull Shark", "rarity": "legendary", "cm": 210, "kg": 95.0, "stars": 3,
            "leaves": 200, "spot": "marsh", "season": "summer", "time": "day", "curio": False}
    fight = pc.pg.Fight(fish, "twig", 0.0, random.Random(1), {"snaps": False}, "twitch:1")
    for t in range(3):
        assert fight.reel("twitch:2", "Ivy", t * 2.0)
    assert fight.reel("kick:3", "Oak", 1.0) and not fight.reel("twitch:1", "Fern", 1.0)
    cast = {"key": "twitch:1", "name": "Fern", "place": "twitch", "rod": "moon", "caught": fish, "fight": fight}
    pc._landed(cast, settings)
    assert ("twitch:2", 75) in quiet.given and ("kick:3", 25) in quiet.given and ("twitch:1", 200) in quiet.given
    assert cast["helped"] == [("Ivy", 3, 75), ("Oak", 1, 25)]
    assert pc._log().helpers["twitch:2"] == {"name": "Ivy", "fish": 1, "pulls": 3, "leaves": 75}
    pc.tick(settings, 0.0)
    feed.say(_message("!dex bull shark"))
    pc.tick(settings, 1.0)
    assert "210 cm, 95.0 kg" in quiet.said[-1] and "Ivy, Oak" in quiet.said[-1] and "#1 of 1" in quiet.said[-1]
    shown = pc.view(1.0)["sheet"]
    assert shown["who"] == "Fern" and shown["rows"][0][0] == "bull-shark" and "sheet" not in pc.view(50.0)
    feed.say(_message("!fishtop sharks", user="Ivy", uid="2"))
    pc.tick(settings, 51.0)
    assert quiet.said[-1] == "Biggest Sharks: 1. Fern 210 cm Bull Shark." and pc.view(51.0)["sheet"]["kind"] == "sizes"
    for words, start in (("!fishtop weight", "Heaviest Catches: 1. Fern 95.0 kg"), ("!fishtop bull shark", "Biggest Bull Shark: 1. Fern"),
                         ("!fishtop helpers", "Best helpers: 1. Ivy 3 pulls"), ("!fishtop zzz", "No fish called"),
                         ("!dex @fern", "@Fern Fish Book")):
        feed.say(_message(words))
        pc.tick(settings, 52.0)
        assert quiet.said[-1].startswith(start), quiet.said[-1]
    for at in (52.0, 53.0):
        assert not pc.paint(pc.view(at), settings).isNull()
    answer = pc._book_answer({"viewer": "Fern", "what": "sharks"})
    assert answer["fish"][0]["type"] == "shark" and answer["longest"][0]["cm"] == 210


def test_a_tournament_pays_the_biggest_catches(monkeypatch, quiet):
    from sprigcast.store import pond_cast as pc

    feed = Feed()
    _fresh(pc, monkeypatch, feed)
    monkeypatch.setattr(pc, "POND", pc.pg.Pond(random.Random(8)))
    settings = {**pc.PondCastSource.defaults, "spot": "garden", "tournament_first": 100, "tournament_second": 50, "tournament_third": 0,
                "tournament_score": "biggest", "tournament_big_fish": 0}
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
    moments = [{"phase": "cast", "at": 0.5}, {"phase": "wait", "at": 0.3, "bite_in": 0.7},
               {"phase": "bite", "at": 0.2}, {"phase": "fight", "at": 2.0, "fight": (2.5, 7, 9, 3, "epic")},
               {"phase": "leap", "at": 0.3}, {"phase": "lost", "at": 0.4, "lost": ("snapped", "Moonscale", "legendary")},
               {"phase": "lost", "at": 1.4, "lost": ("away", "Bluegill", "common"), "weather": "storm"},
               {"phase": "idle", "name": None, "weather": "snow"}, {"phase": "wait", "at": 3, "weather": "fog"}]
    for moment in moments:
        v = {**pc.sample_view(), "spot": spot, "season": season, **moment}
        pc.paint(v, dict(pc.PondCastSource.defaults), 0.25)


def test_the_small_card_paints_every_moment_in_its_own_size():
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication

    from sprigcast.store import pond_cast as pc

    QApplication.instance() or QApplication([])
    settings = {**pc.PondCastSource.defaults, "card_size": "small"}
    book = {"kind": "book", "who": "Fern", "found": 3, "of": 40, "row": 1,
            "rows": [("rainbow-trout", "Rainbow Trout", "uncommon", 51, 1.6, 2, 4, "", "garden", False)]}
    board = {"kind": "board", "title": "Biggest Fish", "row": 2, "rows": [("Fern", "Rainbow Trout", "51 cm", "rainbow-trout")]}
    moments = [{}, {"phase": "cast", "at": 0.5}, {"phase": "wait", "at": 0.3, "bite_in": 0.7}, {"phase": "bite", "at": 0.2},
               {"phase": "fight", "at": 2.0, "fight": (2.5, 7, 9, 3, "epic")}, {"phase": "leap", "at": 0.8},
               {"phase": "lost", "at": 0.4, "lost": ("snapped", "Moonscale", "legendary")},
               {"phase": "idle", "name": None, "line": ["Fern"]}, {"phase": "idle", "sheet": book},
               {"phase": "idle", "sheet": board}]
    for moment in moments:
        image = pc.paint({**pc.sample_view(), **moment}, settings, 1.0)
        assert (image.width(), image.height()) == (pc.SMALL_W, pc.SMALL_H)


def test_the_small_card_is_empty_until_someone_fishes(monkeypatch, quiet):
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication

    from sprigcast.core import painted
    from sprigcast.store import pond_cast as pc

    QApplication.instance() or QApplication([])
    _fresh(pc, monkeypatch, Feed())
    monkeypatch.setattr(painted, "DRAW_ASIDE", False)
    source = pc.PondCastSource("pond", {"card_size": "small"})
    frame = source.video_frame()
    assert isinstance(frame, painted.Clear) and source.size == (pc.SMALL_W, pc.SMALL_H)
    assert source.video_frame() is None  # nothing more to draw while it is quiet
    rows = [("Fern", f"Fish {n}", "51 cm", "bluegill") for n in range(10)]
    monkeypatch.setitem(pc._STATE, "sheet", {"kind": "board", "title": "Biggest Fish", "rows": rows, "open": 100.0})
    assert [pc.view(100.0 + t, True)["sheet"]["row"] for t in (0, 2.1, 15.9)] == [1, 2, 8]  # one fish at a time
    assert "sheet" not in pc.view(116.0, True)
    source.update({"card_size": "full"})
    assert source.video_frame() is not None and source.size == (pc.W, pc.H)


def test_channel_points_bits_and_subs_cast_and_chat_casts_cost_leaves(monkeypatch, quiet):
    from sprigcast.events import StreamEvent
    from sprigcast.store import pond_cast as pc

    feed = Feed()
    _fresh(pc, monkeypatch, feed)
    monkeypatch.setattr(pc, "POND", pc.pg.Pond(random.Random(2)))
    monkeypatch.setattr(pc.sg, "live_now", lambda: True)
    settled = []

    class Reward:
        id = "r1"

        def settle(self, ref, keep):
            settled.append((ref, keep))

    monkeypatch.setitem(pc.REWARDS, "twitch", Reward())
    wallet = {"youtube:9": 30}
    monkeypatch.setattr(pc.sg, "spend", lambda key, n: wallet.get(key, 0) >= n and not wallet.update({key: wallet[key] - n}))
    settings = {**pc.PondCastSource.defaults, "twitch_reward_id": "r1", "cast_delay_s": 3,
                "twitch_chat_too": False}  # (on by default: chat casts beside the reward)
    assert pc.heard(StreamEvent("redeem", "twitch", "Fern", "1", reward_id="r1", ref="x"), settings, 0.0) == "cast"
    assert settled == [("x", True)] and not pc.POND.line  # waits Cast Delay for the alert first
    assert pc.heard(StreamEvent("redeem", "twitch", "Fern", "1", reward_id="other"), settings, 0.0) is None
    assert pc.heard(StreamEvent("cheer", "twitch", "Ivy", "2", amount=250), settings, 0.0) == "cast"  # 2 casts
    assert pc.heard(StreamEvent("gift", "twitch", "Oak", "3", amount=3), settings, 0.0) == "cast"  # 3 casts
    assert pc.heard(StreamEvent("cheer", "twitch", "Ivy", "2", amount=50), settings, 0.0) is None  # too few Bits
    # a TikTok gift is a "cheer" too, with coins in its amount: coins aren't Bits, so it doesn't cast
    assert pc.heard(StreamEvent("cheer", "tiktok", "Oak", "3", amount=500), settings, 0.0) is None
    pc._later(3.0, settings)
    assert [c["name"] for c in pc.POND.line] == ["Fern", "Ivy", "Ivy", "Oak", "Oak", "Oak"]
    pc.tick(settings, 3.5)  # (the first look only marks where chat is)
    feed.say(_message("!cast"), _message("!cast", "youtube", "Moss", "9"))
    pc.tick(settings, 4.0)
    assert any("channel point reward" in s for s in quiet.said)  # Twitch casts by its reward here
    assert wallet["youtube:9"] == 5 and pc.POND.line[-1]["name"] == "Moss"  # YouTube pays Leaves
    feed.say(_message("!cast", "youtube", "Moss", "9"))
    pc.tick(settings, 70.0)
    assert sum(c["name"] == "Moss" for c in pc.POND.line) == 1


def test_the_angler_cant_reel_and_the_fish_pulls_back():
    from sprigcast import pond_game as pg

    fight = pg.Fight({"rarity": "legendary"}, "twig", 0.0, random.Random(1), {"snaps": False}, "twitch:1")
    assert not fight.reel("twitch:1", "Fern", 1.0) and fight.reel("kick:2", "Ivy", 1.0)
    assert fight.progress(1.0) > fight.progress(9.0)  # with nobody reeling it swims back out
    moon = pg.Fight({"rarity": "legendary"}, "moon", 0.0, random.Random(1), {"snaps": False}, "twitch:1")
    assert moon.pull < 0  # a moon rod out-pulls a fish on its own, slowly


def test_frenzies_weather_and_rare_boost_lift_rare_fish(monkeypatch, quiet):
    from sprigcast.store import pond_cast as pc

    monkeypatch.setattr(pc, "POND", pc.pg.Pond(random.Random(2)))
    monkeypatch.setattr(pc, "_STATE", {"held": False})
    settings = {**pc.PondCastSource.defaults, "weather": "storm", "rare_boost": 200}
    pc._weather_clock(settings, 0.0)
    pc.start_frenzy(settings, 0.0)
    pc._boost(settings, 1.0)
    assert pc.POND.boost["rare"] == 4.0 and pc.POND.boost["legendary"] > 7 and pc.POND.quick == 0.5
    calm = dict(pc.pg.weights("garden"))
    lifted = dict(pc.pg.weights("garden", boost=pc.POND.boost))
    legend = next(f for f in calm if pc.pg.FISH_BY_ID[f][2] == "legendary")
    assert lifted[legend] > calm[legend] * 7 and any("frenzy" in s for s in quiet.said)
    pc._boost(settings, 200.0)
    assert pc.POND.quick == 1.0  # the frenzy is over


def test_own_catches_from_a_picture_folder(tmp_path, monkeypatch):
    from sprigcast.store import pond_cast as pc

    monkeypatch.setattr(pc, "_STATE", {"held": False})
    for name in ("Golden Boot (epic).png", "Mystery_Cat.webp", "notes.txt"):
        (tmp_path / name).write_bytes(b"")
    pc._own_catches({"own_folder": str(tmp_path)})
    assert pc.pg.ROW_BY_ID["own-golden-boot"]["rarity"] == "epic" and pc.pg.ROW_BY_ID["own-mystery-cat"]["rarity"] == "rare"
    assert "own-golden-boot" in dict(pc.pg.weights("pine", season="winter", time="night"))
    pc._own_catches({"own_folder": ""})
    assert "own-golden-boot" not in pc.pg.ROW_BY_ID


def test_real_fish_have_their_own_lengths_weights_and_stars():
    from sprigcast import pond_game as pg

    rng = random.Random(4)
    for _ in range(300):
        got = pg.catch(rng, "pine", "moon", "", "winter", "day")
        row = pg.ROW_BY_ID[got["id"]]
        if row.get("real"):
            low, high = row["cm"]
            assert low <= got["cm"] <= high and got["kg"] > 0 and got["stars"] in (1, 2, 3)
    assert pg.kilos(pg.ROW_BY_ID["bluegill"], 20) > pg.kilos(pg.ROW_BY_ID["rainbow-trout"], 20)  # deep body, heavier


def test_the_card_moves_through_a_cast(monkeypatch, quiet):
    from sprigcast.store import pond_cast as pc

    feed = Feed()
    _fresh(pc, monkeypatch, feed)
    monkeypatch.setattr(pc, "POND", pc.pg.Pond(random.Random(5)))
    settings = {**pc.PondCastSource.defaults, "fights": False, "cast_cost": 0}
    pc.tick(settings, 0.0)
    feed.say(_message("!cast"))
    pc.tick(settings, 1.0)
    assert pc.view(1.5)["phase"] == "cast" and pc.view(3.0)["phase"] == "wait"
    assert pc.view(1.5)["at"] != pc.view(1.55)["at"]  # a new picture each frame while it moves
    bite = pc.POND.now["bite_at"]
    pc.tick(settings, bite + 0.1)
    assert pc.view(bite + 0.3)["phase"] == "bite" and pc.view(bite + 0.1 + pc.pg.LEAP_S + 0.5)["phase"] == "leap"
    assert pc.view(1000.0)["phase"] in ("leap", "idle")
    idle = pc.view(5000.0) if pc.POND.now is None else None
    assert idle is None or idle["phase"] == "idle"


def test_help_top_and_stats_in_chat(monkeypatch, quiet):
    from sprigcast.store import pond_cast as pc

    feed = Feed()
    _fresh(pc, monkeypatch, feed)
    settings = {**pc.PondCastSource.defaults, "twitch_reward_id": "r1"}
    pc.tick(settings, 0.0)
    feed.say(_message("!fishhelp"), _message("!fishtop"), _message("!fishstats"), _message("!dex"))
    pc.tick(settings, 1.0)
    assert any("Twitch channel points" in s and "!reel" in s for s in quiet.said)
    assert any(s.startswith("This month") for s in quiet.said) and any("fish found" in s for s in quiet.said)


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


def test_every_pond_look_has_its_picture_and_a_missing_one_falls_back():
    pytest.importorskip("PySide6.QtWidgets")
    from PySide6.QtWidgets import QApplication

    from sprigcast import pond_game
    from sprigcast.store import pond_cast as pc

    _app = QApplication.instance() or QApplication([])
    for spot in pond_game.SPOTS:
        for season in ("spring", "summer", "fall", "winter"):
            for time in ("day", "night"):
                assert (pc.ponds_art() / f"{spot}-{season}-{time}.webp").is_file(), (spot, season, time)
    assert pc._real_pond(1.0, "garden", "summer", "day") is not None
    assert pc._real_pond(1.0, "nowhere", "summer", "day") is None


def test_a_hooked_fish_comes_in_as_chat_reels_and_stays_at_the_hole_under_ice():
    from sprigcast.store import pond_cast as pc

    def middle(share, ice=False):
        places = [pc._fish_at(n * 0.05, share, ice) for n in range(400)]
        return sum(x for x, _z in places) / 400, sum(z for _x, z in places) / 400, max(x for x, _z in places) - min(x for x, _z in places)

    far, near = middle(0.0), middle(1.0)
    gap = lambda at: math.hypot(at[0] - pc.LAND[0], at[1] - pc.LAND[1])
    assert gap(near) < gap(far) / 3 and near[2] < far[2]  # closer to the dock, and tired: shorter runs
    hole = middle(0.5, ice=True)
    assert abs(hole[0] - pc.BOBBER[0]) < 0.2 and hole[2] <= 1.0


def test_the_pond_card_paints_every_moment_of_a_cast_in_every_kind_of_pond():
    pytest.importorskip("PySide6.QtWidgets")
    from PySide6.QtWidgets import QApplication

    from sprigcast.store import pond_cast as pc

    _app = QApplication.instance() or QApplication([])
    settings = dict(pc.PondCastSource.defaults)
    base = {k: v for k, v in pc.sample_view().items() if k not in ("caught", "new", "phase", "at")}
    fish = pc.sample_view()["caught"]
    moments = [("cast", 0.4, {}), ("wait", 2.0, {"bite_in": 0.7}), ("bite", 0.1, {}),
               ("fight", 1.5, {"fight": (2.0, 7, 3, 2, "epic")}), ("fight", 1.5, {"fight": (0.0, 0, 5, 0, "rare")}),
               ("leap", 0.3, {"caught": fish, "fought": True}), ("leap", 1.4, {"caught": fish, "new": True, "left": 5.0}),
               ("lost", 0.2, {"lost": ("snapped", "Koi", "legendary")}), ("lost", 0.9, {"lost": ("away", "Koi", "rare")})]
    for spot, season in (("garden", "summer"), ("pine", "winter"), ("cove", "winter")):
        for phase, at, more in moments:
            view = {**base, "spot": spot, "season": season, "time": "day", "phase": phase, "at": at, "clock": 12.3, **more}
            image = pc.paint(view, settings, 0.5)
            assert not image.isNull() and image.width() == pc.W // 2, (spot, phase)


def test_some_fish_bite_only_in_their_weather_and_no_weather_empties_a_rarity():
    """User 2026-12-24: "make sure the fishes that are caught are specific to the season, time of day and weather"."""
    import random
    from collections import Counter

    from sprigcast import pond_game as pg

    tied = [r for r in pg.ROWS if len(r["weather"]) < len(pg.WEATHERS)]
    assert len(tied) >= 100 and not any(r["curio"] for r in tied)
    assert {w for r in tied for w in r["weather"]} == set(pg.WEATHERS)  # every weather has fish of its own
    for spot in pg.SPOTS:
        for season in pg.SEASONS:
            for time in pg.TIMES:
                every = {pg.ROW_BY_ID[f]["rarity"] for f in pg.pool(spot, season, time)}
                for weather in pg.WEATHERS:
                    here = pg.pool(spot, season, time, weather)
                    assert {pg.ROW_BY_ID[f]["rarity"] for f in here} == every, (spot, season, time, weather)
    rng = random.Random(3)
    for weather in pg.WEATHERS:  # a cast only ever brings up what bites here and now
        for season, time in (("summer", "day"), ("winter", "night")):
            for _ in range(400):
                got = pg.catch(rng, "marsh", season=season, time=time, weather=weather)
                row = pg.ROW_BY_ID[got["id"]]
                assert weather in row["weather"] and season in row["seasons"] and time in row["times"]
                assert row["spot"] in ("marsh", "*") and got["weather"] == weather
    fog = Counter(pg.catch(rng, "garden", weather="fog")["id"] for _ in range(3000))
    clear = Counter(pg.catch(rng, "garden", weather="clear")["id"] for _ in range(3000))
    assert set(fog) - set(clear) and set(clear) - set(fog)  # the two bring up different fish
    kinds: dict[str, set] = {}
    for row in pg.ROWS:  # a real fish keeps one weather wherever it swims... or none at one spot, to keep a rarity
        if len(row["weather"]) < len(pg.WEATHERS):
            kinds.setdefault(row.get("kind", row["id"]), set()).add(row["weather"])
    assert all(len(v) == 1 for v in kinds.values())


def test_the_pond_tells_chat_its_weather_fish_and_paints_every_weather(tmp_path, monkeypatch):
    pytest.importorskip("PySide6.QtWidgets")
    from PySide6.QtWidgets import QApplication

    from sprigcast import pond_game as pg
    from sprigcast.store import pond_cast as pc

    _app = QApplication.instance() or QApplication([])
    row = next(r for r in pg.ROWS if r["weather"] == ("fog",))
    assert "only in fog." in pc._when_line(row["id"])
    free = next(r for r in pg.ROWS if len(r["weather"]) == len(pg.WEATHERS) and not r["curio"])
    assert "in any weather." in pc._when_line(free["id"])
    assert set(pc.WEATHER) == set(pg.WEATHERS) == set(pc.WEATHER_WORDS)
    settings = dict(pc.PondCastSource.defaults)
    base = {k: v for k, v in pc.sample_view().items() if k not in ("caught", "new", "phase", "at")}
    for weather in pc.WEATHER:
        for season in ("fall", "winter"):
            for phase, more in (("wait", {"bite_in": 3.0}), ("fight", {"fight": (2.0, 6, 7, 2, "epic")})):
                view = {**base, "season": season, "weather": weather, "phase": phase, "at": 0.4, "clock": 12.5, **more}
                assert not pc.paint(view, settings, 0.5).isNull(), (weather, season, phase)


def test_tournaments_are_scored_the_ways_real_ones_are(monkeypatch, quiet):
    """User 2026-12-24: "research how fishing competitions are and the way they grade fishes by size, weight, lenght"."""
    from sprigcast import pond_game as pg
    from sprigcast.store import pond_cast as pc

    def fish(kg, cm, kind="bluegill", rarity="common"):
        return {"id": kind, "name": kind.title(), "rarity": rarity, "cm": cm, "kg": kg}

    limit = pg.Tournament(10.0, "limit")  # five heaviest: a sixth only counts by replacing a lighter one
    for kg in (1.0, 2.0, 0.5, 3.0, 1.5):
        assert limit.add("a", "A", "twitch", fish(kg, 30))
    assert limit.rows["a"]["points"] == 8.0
    assert not limit.add("a", "A", "twitch", fish(0.4, 20))  # too light to make the five
    assert limit.add("a", "A", "twitch", fish(2.5, 44)) and limit.rows["a"]["points"] == 10.0  # culls the 0.5
    length = pg.Tournament(10.0, "length")
    for cm in (30, 41, 22, 55, 38, 47):
        length.add("a", "A", "twitch", fish(1.0, cm))
    assert length.rows["a"]["points"] == 30 + 41 + 55 + 38 + 47
    weight = pg.Tournament(10.0, "weight")
    weight.add("a", "A", "twitch", fish(1.25, 30))
    assert not weight.add("a", "A", "twitch", fish(0.05, 8))  # under the scorable weight
    weight.add("a", "A", "twitch", fish(0.75, 25))
    assert weight.rows["a"]["points"] == 2.0
    slam = pg.Tournament(10.0, "slam")
    assert slam.add("a", "A", "twitch", fish(1, 30, "bluegill"))
    assert not slam.add("a", "A", "twitch", fish(2, 35, "bluegill"))  # the same kind counts once
    assert slam.add("a", "A", "twitch", fish(1, 30, "walleye"))
    slam.add("b", "B", "kick", fish(1, 30, "walleye"))
    slam.add("b", "B", "kick", fish(1, 30, "bluegill"))
    assert [k for k, _r in slam.standings()] == ["a", "b"]  # level: whoever got there first
    assert not slam.add("b", "B", "kick", {"id": "old-garden-boot", "name": "Boot", "rarity": "treasure", "cm": 20, "curio": True})
    assert slam.big["key"] == "a" and slam.big["kg"] == 2  # the heaviest single fish is the Big Fish
    assert pg.points_text(8.0, "limit") == "8.00 kg" and pg.points_text(2, "slam") == "2 kinds"
    assert pg.points_text(1, "slam") == "1 kind" and pg.points_text(211, "length") == "211 cm"
    feed = Feed()
    _fresh(pc, monkeypatch, feed)
    monkeypatch.setattr(pc, "POND", pg.Pond(random.Random(8)))
    settings = {**pc.PondCastSource.defaults, "tournament_first": 100, "tournament_second": 0, "tournament_big_fish": 40}
    pc.start_tournament(settings, 0.0, 1)
    assert pc.POND.tournament.score == "limit"  # the default: a five-fish limit
    pc.POND.tournament.add("twitch:1", "Fern", "twitch", fish(1.0, 30))
    pc.POND.tournament.add("kick:2", "Ivy", "kick", fish(3.0, 60))
    pc.POND.tournament.add("twitch:1", "Fern", "twitch", fish(2.5, 50))
    quiet.given.clear()
    pc.end_tournament(settings)
    assert quiet.given == [("twitch:1", 100), ("kick:2", 40)]  # Fern's two outweigh Ivy's one; Ivy has the Big Fish


def test_the_fish_dex_keeps_its_numbers_and_fits_in_a_small_message():
    import json
    import zlib

    from sprigcast import pond_facts
    from sprigcast import pond_game as pg

    # A fish's Dex number is shown to viewers and sent to the Twitch extension, so it must never move: add new fish
    # at the END of their table (ours in pond_fish.TABLE, real ones in REAL), then pin the first 263 again here.
    assert zlib.crc32(" ".join(pg.KINDS[:263]).encode()) == 4148814495, "the first 263 Dex numbers moved"
    assert pg.DEX["moss-minnow"] == 1 and pg.DEX["bluegill"] == 163 and pg.DEX["giant-squid"] == 263
    assert [row[0] for row in pg.dex_list()] == list(range(1, pg.FISH_COUNT + 1))

    everything = pg.dex_of({kind: {"cm": 30 + n} for n, kind in enumerate(pg.KINDS)})
    assert everything["n"] == everything["of"] == pg.FISH_COUNT and len(json.dumps(everything)) < 200
    some = pg.dex_of({"bluegill": {"cm": 21}, "moss-minnow": {"cm": 9}, "old-boot": {"cm": 30}, "gone-fish": {"cm": 99}})
    assert some["n"] == 2 and some["best"] == [163, 21]  # curios and fish that no longer exist don't count
    assert int(some["v"], 16) == 1 | 1 << 162
    assert pg.dex_of({}) == {"v": "0", "n": 0, "of": pg.FISH_COUNT, "best": []}

    usual = pg.usual_cm("bluegill")
    assert [pg.grade("bluegill", usual * share) for share in (0.5, 0.85, 1.0, 1.15, 1.4)] == \
        ["Small", "Keeper", "Quality", "Memorable", "Trophy"]
    real = {pg.ROW_BY_ID[k]["name"] for k in pg.KINDS if pg.ROW_BY_ID[k].get("real")}
    assert real == set(pond_facts.FACTS), "every real fish has its facts, and nothing else does"
    assert all(len(f["note"]) <= 90 and f["species"] and f["lives"] and f["eats"] for f in pond_facts.FACTS.values())
    assert pg.facts_of("bluegill")["species"] == "Lepomis macrochirus" and pg.facts_of("moss-minnow") == {}


def test_a_cast_from_outside_chat_says_why_not_and_a_quiet_pond_stays_alive(quiet):
    from PySide6.QtWidgets import QApplication

    from sprigcast.store import pond_cast as pc

    _app = QApplication.instance() or QApplication([])
    settings = dict(pc.PondCastSource.defaults)
    assert settings["twitch_chat_too"] and settings["cast_views"] and settings["idle_life"]
    assert pc.cast_for("twitch", "Fern", "twitch:1", {**settings, "play_twitch": False}, 0.0) == "off"
    live = pc.sg.live_now
    try:
        pc.sg.live_now = lambda: False
        assert pc.cast_for("twitch", "Fern", "twitch:1", settings, 0.0) == "offline"
        pc.sg.live_now = lambda: True
        assert pc.cast_for("twitch", "Fern", "twitch:1", settings, 0.0) == "ok"
        assert pc._STATE["later"][-1][1:] == ("twitch:1", "Fern", "twitch")
        pc._STATE["later"] = [(0.0, "k", "n", "twitch")] * pc.pg.MOST_WAITING
        assert pc.cast_for("twitch", "Ivy", "twitch:2", settings, 0.0) == "full"  # nothing taken: the caller keeps it
        assert pc.extension_boost("twitch:2", "Ivy", "cast")[0] is False  # the extension saves it for later
        assert pc.extension_boost("twitch:2", "Ivy", "rod") == (False, "Pond Cast doesn't have that.")
        # a cast in the extension is for Leaves, what !cast costs, and never for Bits
        assert pc.extension_boosts({"bits_per_cast": 120, "cast_cost": 40, "bits_pond": False}) == [["cast", "Cast Now", 0, 40]]
        assert pc.extension_boosts({"cast_cost": 0})[0] == ["cast", "Cast Now", 0, 0]
    finally:
        pc.sg.live_now = live
        pc._STATE["later"] = []

    # Quiet, the pond's sign turns every few seconds and a fish jumps now and then; in between nothing is redrawn.
    pc.POND.now, pc.POND.paused = None, False
    assert "jump" in pc.view(pc.JUMP_EVERY_S * 3 + 0.5) and "jump" not in pc.view(pc.JUMP_EVERY_S * 3 + 5.0)
    assert pc.view(100.0)["idle"] == pc.view(101.0)["idle"] != pc.view(100.0 + pc.IDLE_LINE_S)["idle"]
    base = {k: v for k, v in pc.sample_view().items() if k not in ("caught", "new", "name", "phase", "at")}
    still = pc.paint({**base, "phase": "idle", "idle": 0}, settings, 0.5)
    for turn, jump in ((1, None), (2, None), (0, (3, 0.5)), (0, (3, 1.4))):
        shown = {**base, "phase": "idle", "idle": turn, **({"jump": jump} if jump else {})}
        assert pc.paint(shown, settings, 0.5) != still
    # every view of a cast paints, with the angler's poses all there
    for phase, at, more in (("cast", 0.2, {}), ("cast", 0.5, {}), ("wait", 1.0, {"bite_in": 0.7}), ("bite", 0.2, {}),
                            ("fight", 1.0, {"fight": (2.0, 7, 9, 2, "epic")}), ("lost", 0.5, {"lost": ("snapped", "Koi", "rare")})):
        shown = {**base, "name": "Moplet", "spot": "garden", "season": "summer", "time": "day", "phase": phase, "at": at, **more}
        assert pc.paint(shown, settings, 0.5) != pc.paint(shown, {**settings, "cast_views": False}, 0.5) or phase == "lost"
    for pose in [f"stand{i}" for i in range(6)] + [f"back{i}" for i in range(3)] + [f"throw{i}" for i in range(6)] + \
            [f"pull{i}" for i in range(8)]:
        assert (pc.angler_art() / f"moplet-{pose}.webp").is_file(), pose
    # the default angler has its own full fishing set, with a grip point for every picture (user 2026-12-24: each
    # critter gets its own fishing animation and grip, "so it does not look like its floating")
    poses = [f"{move}{i}" for move, n in (("stand", 6), ("back", 3), ("throw", 6), ("strike", 2), ("pull", 8), ("cheer", 3),
                                          ("droop", 2)) for i in range(n)]
    critters = sorted(path.name[:-len("-fishing.json")] for path in pc.angler_art().glob("*-fishing.json"))
    assert pc.ANGLER_DEFAULT in critters and {"brickling", "chimnipede"} <= set(critters)
    for critter in critters:  # every critter with a fishing set has the whole of it
        layout = pc.fishing_set(critter)
        for pose in poses:
            assert (pc.angler_art() / f"{critter}-{pose}.webp").is_file(), (critter, pose)
            assert len(layout["grip"][pose]) == 2 and pose in layout["over"], (critter, pose)
        # the rod rests on the pond's side of the body, whatever holds it (a rod held on top of the head, like
        # Cocoonrose's, swings back over the feet in a cast or a pull, so only the resting pictures are held to it)
        assert layout["foot"][0] < min(layout["grip"][f"stand{i}"][0] for i in range(6)), critter
    assert all((pc.LURES / f"{look}.webp").is_file() for look in pc.ROD_LURES.values())
    # a viewer with no critter chosen fishes without one: the rod stands in a holder, in every view
    assert pc.angler_of("twitch:nobody-has-this-key") == ""
    for phase, at, more in (("cast", 0.5, {}), ("fight", 1.0, {"fight": (2.0, 7, 9, 2, "epic")}), ("lost", 0.5, {"lost": ("away", "Koi", "rare")})):
        shown = {**base, "name": "Fern", "spot": "garden", "season": "summer", "time": "day", "phase": phase, "at": at, **more}
        assert pc.paint({**shown, "angler": ""}, settings, 0.5) != pc.paint(shown, settings, 0.5)
    assert {pc.view_of(p) for p in ("cast", "wait", "bite", "fight", "leap", "lost", "idle")} == {"behind", "close", "fight", ""}


def test_pond_cast_is_heard_each_sound_once_and_lets_its_sounds_go(monkeypatch, quiet):
    """User 2026-12-24: "did u add sound effects"."""
    import numpy as np

    from sprigcast import pond_sounds
    from sprigcast.store import pond_cast as pc

    for name in pond_sounds.NAMES:  # every sound is real, short, two ears of one array, and never too loud
        sound = pond_sounds.sfx(name)
        assert sound.shape[1] == 2 and 0.05 * pond_sounds.RATE < len(sound) < 2.0 * pond_sounds.RATE, name
        assert 0.3 < float(np.max(np.abs(sound))) <= 1.0 and abs(float(sound[-1, 0])) < 0.01, name
        assert sound.base is not None and sound.base.nbytes == len(sound) * 4, name  # one ear's worth of memory

    feed = Feed()
    _fresh(pc, monkeypatch, feed)
    monkeypatch.setattr(pc, "_HEARD", {})
    monkeypatch.setattr(pc, "POND", pc.pg.Pond(random.Random(5)))
    settings = {**pc.PondCastSource.defaults, "fights": False, "cast_cost": 0, "snaps": False, "spot": "garden",
                "season": "summer"}
    pc.tick(settings, 0.0)
    feed.say(_message("!cast"))
    pc.tick(settings, 1.0)
    start = pc.POND.now["start"]
    assert [n for n, _g in pc.sound_cues(start + 0.05)] == ["cast"] and pc.sound_cues(start + 0.1) == []
    assert [n for n, _g in pc.sound_cues(start + pc.pg.CAST_S + 0.05)] == ["plop"]
    bite = pc.POND.now["bite_at"]
    heard = [n for at in (bite - 1.55, bite - 1.5, bite - 0.65) for n, _g in pc.sound_cues(at)]
    assert heard == ["nibble", "nibble"]
    pc.tick(settings, bite + 0.1)
    assert [n for n, _g in pc.sound_cues(bite + 0.15)] == ["bite"]
    out = [n for at in (0.05, 0.3, 0.6) for n, _g in pc.sound_cues(bite + 0.1 + pc.pg.LEAP_S + at)]
    assert out[0] in ("splash", "thud") and len(out) <= 2 and set(out[1:]) <= {"catch", "rare", "legend"}

    # A fight clicks the reel again and again, and a fish that gets away is heard going.
    _fresh(pc, monkeypatch, feed)
    monkeypatch.setattr(pc, "POND", pc.pg.Pond(random.Random(2)))
    settings = {**pc.PondCastSource.defaults, "spot": "garden", "snaps": False}
    pc.tick(settings, 0.0)
    monkeypatch.setattr(pc.pg, "catch", _hook(pc, "legendary", 1.0, settings))
    pc.tick(settings, 1.0)
    hooked = pc.POND.now["hooked_at"]
    fight = [n for tenth in range(30) for n, _g in pc.sound_cues(hooked + tenth / 10)]
    assert fight[0] == "bite" and fight.count("reel") == 6 and fight.count("bite") == 1
    for second in range(2, 21):
        pc.tick(settings, float(second))
    assert [n for n, _g in pc.sound_cues(pc.POND.now["lost_at"] + 0.1)] == ["away"]
    assert pc.sound_cues(pc.POND.now["lost_at"] + 5.0) == []  # a card added late plays nothing old

    # A quiet pond: only a jumping fish, and none through ice, on the small strip or with the lively pond off.
    monkeypatch.setattr(pc, "POND", pc.pg.Pond(random.Random(2)))
    at = pc.JUMP_EVERY_S * 4 + 0.1
    assert [n for n, _g in pc.sound_cues(at)] == ["jump"] and pc.sound_cues(at + 0.1) == []
    assert pc.sound_cues(at + pc.JUMP_EVERY_S, lively=False) == []
    pc.POND.season = "winter"
    assert pc.sound_cues(at + 2 * pc.JUMP_EVERY_S) == []

    # The card itself: silence is one kept block, a sound is mixed in, Sound Effects off is silent, and sleep lets go.
    clock = [pc.JUMP_EVERY_S * 50 + 0.1]
    monkeypatch.setattr(pc.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(pc, "POND", pc.pg.Pond(random.Random(2)))
    source = pc.PondCastSource.__new__(pc.PondCastSource)
    source.settings = {**pc.PondCastSource.defaults, "sound": False}
    source._playing, source._quiet, source._heard_at, source.asleep = [], None, 0.0, False
    assert not source.read_block(480).any() and source.read_block(480) is source.read_block(480)
    source.settings["sound"] = True
    block = source.read_block(480)
    assert block.shape == (480, 2) and block.dtype == np.float32 and block.any() and float(np.max(np.abs(block))) <= 1.0
    source.settings["sound_level"] = 0
    assert not source.read_block(480).any()
    # A catch at the usual volume stays near -4.5 dB (a new pond was at -1 dB before anything was set), and even
    # eight sounds at once at 200% stay well under full (about -2 dB).
    for level, many, most in ((100, 1, pc.SOUND_TOP), (200, 8, 0.81)):
        source.settings["sound_level"] = level
        source._playing = [[pond_sounds.sfx("catch"), 0, 1.0] for _ in range(many)]
        top = max(float(np.max(np.abs(source.read_block(4800)))) for _ in range(6))
        assert top <= most + 0.001 and (many > 1 or top > 0.5), (level, top)
    assert pond_sounds._SFX
    clock[0] += pc.SOUND_REST_S + 30.0  # past the jump and its sound: nothing heard for two minutes
    source._playing = []
    source.read_block(480)
    assert not pond_sounds._SFX


class _Partnered:
    """Stands in for the partners record: these viewers have that critter (number) at level 5."""

    def __init__(self, who: dict):
        self.who = who

    def partner(self, key: str):
        num = self.who.get(key)
        return None if num is None else (num, False, 5)


def test_a_brook_partner_reels_a_little_and_other_partners_dont(monkeypatch):
    from sprigcast import partners
    from sprigcast import pond_game as pg
    from sprigcast.store import pond_cast as pc

    # Puddlepip (7) is Brook, Moplet (1) is Moss, twitch:9 has no partner
    monkeypatch.setattr(partners, "PARTNERS", _Partnered({"twitch:1": 7, "twitch:2": 1}))
    assert partners.type_of(7) == "Brook" and "Brook" not in partners.type_of(1)
    assert pc._partner_ease("twitch:1") == pg.PARTNER_PULL
    assert pc._partner_ease("twitch:2") == 0.0 and pc._partner_ease("twitch:9") == 0.0
    rare = {"rarity": "rare"}
    plain = pg.Fight(rare, "twig", 0.0, random.Random(1), {"snaps": False}, "twitch:2")
    brook = pg.Fight(rare, "twig", 0.0, random.Random(1), {"snaps": False}, "twitch:1", pg.PARTNER_PULL)
    assert plain.need == brook.need and plain.length == brook.length  # the same fight, only the pull back is less
    assert 0 < brook.pull < plain.pull and round(plain.pull - brook.pull, 6) == pg.PARTNER_PULL
    for fight in (plain, brook):
        for second in range(3):
            fight.reel("kick:5", "Ivy", float(second))
    assert brook.progress(10.0) > plain.progress(10.0)  # the same three pulls bring the fish in further


def test_a_cast_goes_out_with_its_partners_help_and_a_caught_fish_is_partner_experience(monkeypatch, quiet):
    from sprigcast import partners
    from sprigcast.store import pond_cast as pc

    feed = Feed()
    _fresh(pc, monkeypatch, feed)
    monkeypatch.setattr(pc, "POND", pc.pg.Pond(random.Random(2)))
    monkeypatch.setattr(partners, "PARTNERS", _Partnered({"twitch:1": 7}))
    earned = []

    def earn(key, why, level=0, say=None):
        earned.append((key, why, level))
        say("Fern's Puddlepip reached Lv 6!")
        return 5

    monkeypatch.setattr(partners, "earn", earn)
    settings = {**pc.PondCastSource.defaults, "spot": "garden", "snaps": False}
    pc.tick(settings, 0.0)
    monkeypatch.setattr(pc.pg, "catch", _hook(pc, "rare", 1.0, settings))
    going = {"key": "twitch:1", "name": "Fern", "place": "twitch", "bait": ""}
    assert pc._send_out(going, settings) == ("twig", "") and going["ease"] == pc.pg.PARTNER_PULL
    pc.POND.now["ease"] = going["ease"]
    pc.tick(settings, 1.0)
    fight = pc.POND.now["fight"]
    assert fight.ease == pc.pg.PARTNER_PULL and any("Brook partner is reeling too" in s for s in quiet.said)
    assert not earned  # nothing for a fish still on the line
    for second, who in enumerate((("Ivy", "2"), ("Oak", "3"), ("Moss", "4"), ("Ash", "5"), ("Elm", "6"))):
        feed.say(_message("!reel", "kick", *who))
        pc.tick(settings, 2.0 + second * 0.2)
    assert "caught" in pc.POND.now
    assert earned == [("twitch:1", "fish", 0)] and any("reached Lv 6" in s for s in quiet.said)


def test_a_curio_is_no_partner_experience(monkeypatch, quiet):
    from sprigcast import partners
    from sprigcast.store import pond_cast as pc

    _fresh(pc, monkeypatch, Feed())
    earned = []
    monkeypatch.setattr(partners, "earn", lambda *a, **k: earned.append(a) or 5)
    curio = next(r for r in pc.pg.ROWS if r["curio"])
    cast = {"key": "twitch:1", "name": "Fern", "place": "twitch", "rod": "twig", "bait": "",
            "caught": {**curio, "leaves": 3, "cm": 0, "kg": 0.0, "stars": 0}}
    pc._landed(cast, {**pc.PondCastSource.defaults})
    assert not earned


def test_the_extensions_cast_costs_what_a_chat_cast_costs(quiet, monkeypatch):
    from sprigcast.store import pond_cast as pc

    settings = {**pc.PondCastSource.defaults, "cast_cost": 40, "only_live": True}
    monkeypatch.setattr(pc, "_SETTINGS", settings)
    monkeypatch.setattr(pc, "POND", pc.pg.Pond())
    purse = {"twitch:1": 100, "twitch:2": 10}

    def spend(key, amount):
        if purse.get(key, 0) < amount:
            return False
        purse[key] -= amount
        return True

    monkeypatch.setattr(pc.sg, "spend", spend)
    assert pc.extension_points("twitch:1", "Fern", "rod") == "Pond Cast doesn't have that."
    monkeypatch.setattr(pc.sg, "live_now", lambda: False)
    assert pc.extension_points("twitch:1", "Fern", "cast") == "The stream isn't live." and purse["twitch:1"] == 100
    monkeypatch.setattr(pc.sg, "live_now", lambda: True)
    assert pc.extension_points("twitch:2", "Ivy", "cast") == "A cast costs 40 Leaves." and purse["twitch:2"] == 10
    assert pc.extension_points("twitch:1", "Fern", "cast") == "Your line is going out!" and purse["twitch:1"] == 60
    assert any(c["key"] == "twitch:1" for c in pc.POND.line) or pc.POND.now["key"] == "twitch:1"
    assert pc.extension_points("twitch:1", "Fern", "cast") == "Your line is already out." and purse["twitch:1"] == 60
    monkeypatch.setattr(pc, "_SETTINGS", {**settings, "play_twitch": False})
    assert pc.extension_points("twitch:1", "Fern", "cast") == "Pond Cast isn't out right now."
    monkeypatch.setattr(pc, "_SETTINGS", {})
    assert pc.extension_points("twitch:1", "Fern", "cast") == "Pond Cast isn't out right now."


def test_bits_change_the_pond_for_everyone_and_never_one_viewers_catch(monkeypatch, quiet, tmp_path):
    from sprigcast.store import pond_cast as pc

    feed = Feed()
    _fresh(pc, monkeypatch, feed)
    _own_pouch(pc, monkeypatch, tmp_path)
    monkeypatch.setattr(pc, "POND", pc.pg.Pond(random.Random(3)))
    monkeypatch.setattr(pc, "_STATE", {})
    settings = {**pc.PondCastSource.defaults, "spot": "garden", "weather": "clear_only", "daytime": "day",
                "season": "summer", "frenzy": False}
    monkeypatch.setattr(pc, "_SETTINGS", settings)
    pc.tick(settings, 0.0)
    rows = pc.extension_boosts(settings)
    assert rows[0] == ["cast", "Cast Now", 0, 25] and all(len(r) == 3 for r in rows[1:])
    assert {r[2] for r in rows[1:]} <= {25, 50, 100, 250, 500}  # the extension's Bits products
    assert all(len(r[0]) <= 20 and r[0].replace("_", "").isalnum() for r in rows)  # what the extension lets through
    small = {"min"}  # the panel shows the labels as sent: Title Case, every word
    assert all(w[:1].isupper() or w in small or not w[:1].isalpha() for r in rows for w in r[1].split()), rows
    ids = [r[0] for r in rows]
    assert "move_garden" not in ids and "move_cove" in ids and "monster" in ids and "prank_splash" in ids
    monkeypatch.setattr(pc.time, "monotonic", lambda: 10.0)

    def use(boost):
        return pc.extension_boost("twitch:9", "Juno", boost)

    assert use("frenzy")[0] and pc._frenzy_left(10.0) == pc.BITS_FRENZY_S and "Juno called a feeding frenzy" in quiet.said[-1]
    assert use("frenzy") == (False, "A feeding frenzy is already on.")  # not played: the extension keeps it for them
    assert use("weather_fog")[0] and use("weather_rain")[0] is False
    assert use("night")[0] and use("move_cove")[0]
    pc.tick(settings, 11.0)  # the streamer's own settings (Always Clear, Always Day, Garden Pond) wait their turn
    assert (pc.POND.weather, pc.POND.time, pc.POND.spot) == ("fog", "night", "cove")
    pc.tick(settings, 11.0 + pc.BITS_HOLD_S)
    assert (pc.POND.weather, pc.POND.time, pc.POND.spot) == ("clear", "day", "garden")
    assert use("tournament")[0] and pc.POND.tournament is not None and use("tournament")[0] is False
    assert pc.POND.tournament.left(10.0) == pc.BITS_TOURNAMENT_MIN * 60
    assert use("move_marsh") == (False, "The pond stays put during a tournament.")
    # Bait for All: each viewer's next cast goes out with a free Glow Bug, once, and their own bait stays in the bag
    assert use("bait_all")[0] and use("bait_all")[0] is False
    for n in range(2):
        pc.POND.now = None
        pc.POND.cast("twitch:1", "Fern", "twitch", 12.0, settings, paid=True)
        pc.POND.next_cast(12.0, lambda cast: pc._send_out(cast, settings))
        assert pc.POND.now["bait"] == ("bug" if n == 0 else "")
    pc.POND.now = None
    assert use("prank_splash")[0] and use("prank_fish") == (False, "A prank is already showing.")
    assert use("rod") == (False, "Pond Cast doesn't have that.")
    monkeypatch.setattr(pc, "_SETTINGS", {})
    assert use("frenzy") == (False, "Pond Cast isn't out right now.")


def test_the_pond_monster_is_reeled_in_by_everyone_and_every_helper_is_paid(monkeypatch, quiet, tmp_path):
    from sprigcast.store import pond_cast as pc

    feed = Feed()
    _fresh(pc, monkeypatch, feed)
    _own_pouch(pc, monkeypatch, tmp_path)
    monkeypatch.setattr(pc, "POND", pc.pg.Pond(random.Random(4)))
    monkeypatch.setattr(pc, "_STATE", {})
    settings = {**pc.PondCastSource.defaults, "spot": "garden", "weather": "clear_only", "frenzy": False,
                "daily_bait": 0}
    monkeypatch.setattr(pc, "_SETTINGS", settings)
    monkeypatch.setattr(pc.time, "monotonic", lambda: 0.0)
    pc.POND.cast("twitch:1", "Fern", "twitch", 0.0, settings)  # someone is waiting: the monster goes first
    assert pc.extension_boost("twitch:9", "Juno", "monster")[0]
    assert pc.extension_boost("twitch:8", "Ivy", "monster") == (False, "A Pond Monster is already about.")
    pc.tick(settings, 0.0)
    assert pc.POND.now["monster"] and pc.POND.now["by"] == "Juno" and len(pc.POND.line) == 1
    pc.tick(settings, 5.0)
    fight = pc.POND.now["fight"]
    assert pc.POND.now["hooked"]["monster"] and fight.need == pc.pg.MONSTER_REELS and fight.snap_at is None
    assert "POND MONSTER IS ON THE LINE" in quiet.said[-1]
    for second in range(1, 14):  # the caller reels too: nobody is the angler
        feed.say(_message("!reel", "twitch", "Juno", "9"), _message("!reel", "twitch", "Fern", "1"))
        pc.tick(settings, 5.0 + second)
    cast = pc.POND.now
    assert "caught" in cast and [h[0] for h in cast["helped"]] == ["Juno", "Fern"]
    assert sorted(quiet.given) == [("twitch:1", 100), ("twitch:9", 100)]  # Leaves for Each Monster Helper, no more
    assert pc._book().found("twitch:9") == 0 and not pc.BOARD.rows  # nobody keeps it
    assert "The chat landed the Monster" in quiet.said[-1] and "Thanks Juno" in quiet.said[-1]
    # one that isn't reeled gets away, and nothing is given
    quiet.given.clear()
    pc.POND.now = None
    pc.POND.line.clear()
    assert pc.POND.monster("Ivy", "twitch", 100.0)
    pc.tick(settings, 100.0)
    pc.tick(settings, 105.0)
    pc.tick(settings, 105.0 + pc.pg.MONSTER_S + 1)
    assert pc.POND.now["lost"] == "away" and not quiet.given and "got away" in quiet.said[-1]


def test_letter_race_settings_are_short_steps_of_cards():
    """User 2026-12-27 "looks better" (Petal's games drawing): the way to play as four cards and where chat plays on
    Quick Start, then Rounds, Categories, Leaves, Sound and Chat, Leaderboard and Pick a Look; every setting has one
    place; no grey lines under rows; a number box holds numbers only."""
    from sprigcast.app import plugin_steps
    from sprigcast.store import letter_race as plugin

    cls = plugin.LetterRaceSource
    steps = dict(plugin_steps.plan(cls, list(cls.defaults)))
    assert list(steps) == ["Quick Start", "Rounds", "Categories", "Leaves", "Sound and Chat", "Leaderboard",
                           "Pick a Look"]
    assert steps["Quick Start"] == ["mode", "on_screen", "only_live", "play_twitch", "play_youtube", "play_kick", "play_tiktok"]
    assert steps["Categories"] == ["categories"] and steps["Leaderboard"] == ["monthly_reset"]
    placed = [k for keys in steps.values() for k in keys]
    assert sorted(placed) == sorted(cls.defaults) and set(cls.step_tabs) >= set(steps)
    assert not getattr(cls, "hints", None) and not getattr(cls, "zero_words", None)
    # the cards the pop-up draws: a card for each way to play, a logo card for each place, two switch cards
    assert set(cls.pick_cards["mode"]) == {value for value, _name in plugin.MODES}
    assert cls.place_cards == tuple(plugin.sg.PLACE_DEFAULTS) and set(cls.switch_cards) == {"check_answers", "hard_letters"}
    for first, step in (("mode", "Quick Start"), ("play_twitch", "Quick Start"), ("answer_s", "Rounds"),
                        ("check_answers", "Rounds"), ("give_leaves", "Leaves"), ("fast_bonus", "Leaves"),
                        ("sounds", "Sound and Chat"), ("say_rounds", "Sound and Chat")):
        assert first in cls.step_bars and first in steps[step]  # each panel starts inside its step
    for key in ("unique_leaves", "shared_leaves", "fast_bonus", "streak_bonus", "winner_leaves"):
        assert cls.ranges[key][3] == " leaves"
    # categories are tiles with a card under them, not a table (and so no sample words in a box)
    assert cls.word_tiles["categories"]["columns"] == ("Category", "Right Answers") and "categories" in cls.long_text
    assert not cls.labels["categories"] and "categories" not in (getattr(cls, "tables", None) or {})
    # (user 2026-12-27 "it ask for numbers") a number box holds numbers only: endless is a switch, rounds start at 1
    rounds = steps["Rounds"]
    assert cls.defaults["endless"] is True and cls.ranges["rounds"][0] == 1
    assert cls.shows_when["rounds"] == ("endless", (False,)) and rounds[rounds.index("endless") + 1] == "rounds"
    assert plugin.rounds_of(cls.defaults) == 0 and plugin.rounds_of({**cls.defaults, "endless": False}) == 5
    assert plugin.rounds_of({"rounds": 3}) == 3 and plugin.rounds_of({"rounds": 0}) == 0
    old = [SimpleNamespace(kind=plugin.KIND, settings={"rounds": 0}), SimpleNamespace(kind=plugin.KIND, settings={"rounds": 4}),
           SimpleNamespace(kind=plugin.KIND, settings={})]
    plugin._carry_endless(SimpleNamespace(col=SimpleNamespace(sources=old)))  # gardens saved before the switch
    assert [s.settings for s in old] == [{"rounds": 5, "endless": True}, {"rounds": 4, "endless": False}, {}]


def test_letter_race_cards_keep_their_settings_in_the_pop_up(monkeypatch):
    """Opening and saving changes nothing, and a press on a card turns its own setting."""
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication

    from sprigcast.app.settings_dialog import SettingsDialog
    from sprigcast.chat import tikfinity
    from sprigcast.store import letter_race as plugin

    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(tikfinity, "SUPPORTED", True)  # (TikTok's card is Windows only: the page as it is there)
    monkeypatch.setattr("sprigcast.app.shown_places.signed_in", set)  # (nowhere: every platform shows)
    monkeypatch.setattr("sprigcast.app.settings_dialog._store_plugin", lambda cls: True)
    cls = plugin.LetterRaceSource
    d = SettingsDialog("Letter Race", dict(cls.defaults), dict(cls.defaults), None, cls=cls)
    d.show()
    app.processEvents()
    assert {k: d.values()[k] for k in cls.defaults} == cls.defaults
    d.rows["hard_letters"].pressed.emit()
    d.rows["play_tiktok"].pressed.emit()
    next(g for g in d.card_grids if g.kind == "pick").cards[3].pressed.emit()
    after = d.values()
    assert (after["hard_letters"], after["play_tiktok"], after["mode"]) == (True, True, "longest")
    assert {k for k, v in after.items() if k in cls.defaults and v != cls.defaults[k]} == {
        "hard_letters", "play_tiktok", "mode"}
    d.close()


def test_letter_race_names_its_leaderboard(monkeypatch):
    """This month's board, past winners, Reset Now, and Clear Data that keeps the answers let in with !yes."""
    from sprigcast.store import letter_race as plugin

    board = sg.Board()
    monkeypatch.setattr(plugin, "BOARD", board)
    board.add("twitch:1", "Fern", 1200, 1.0)
    board.add("kick:2", "Moss", 40, 2.0)
    board.add("kick:2", "Moss", 5, 3.0)
    assert plugin.board_rows() == [("Fern", "1,200", "1"), ("Moss", "45", "2")]
    board.winners = [{"month": "2026-11", "name": "Fern", "score": 5600}]
    assert plugin.past_winners() == [("November 2026", "Fern", "5,600 Leaves")]
    board.extra["also"] = {"a tree": ["yew"]}
    plugin.reset_month_now()
    assert not board.rows and board.winners and board.best
    plugin.clear_board()
    assert not board.best and not board.winners and board.extra["also"] == {"a tree": ["yew"]}



def test_pond_cast_settings_follow_the_shared_pop_up(monkeypatch, tmp_path):
    """User 2026-12-27 "looks better" (Petal's pondcast-settings drawing): eight short steps of cards. Where chat plays
    is logo cards, the on/off extras are switch cards, the card's size is two pick cards, day and night share a row,
    each prize has a box, and no number box holds a word. Every setting has one place and none is lost."""
    from sprigcast import community
    from sprigcast.app import plugin_steps
    from sprigcast.store import pond_cast as pc

    cls = pc.PondCastSource
    keys = [*cls.defaults, *cls.reward_picks]
    steps = dict(plugin_steps.plan(cls, keys))
    assert list(steps) == ["Quick Start", "Casting", "The Pond", "Fights", "Tournaments",
                           "Sound and Chat", "Leaderboard", "Pick a Look"]  # nothing is left for More
    assert steps["Quick Start"] == ["command", "on_screen", "twitch_reward_id", "kick_reward_id", "only_live",
                                    "play_twitch", "play_youtube", "play_kick", "play_tiktok"]
    placed = [k for members in steps.values() for k in members]
    assert sorted(placed) == sorted(keys) and set(cls.step_tabs) == set(steps)
    assert not getattr(cls, "hints", None) and not getattr(cls, "zero_words", None)
    cards = {t: [cls.step_bars[k] for k in members if k in cls.step_bars] for t, members in steps.items()}
    assert cards == {"Quick Start": ["Quick Start", "Chat Plays"], "Casting": ["Casts", "Subs and Bits", "Extras",
                                                                                    "Leaves and Shop"],
                     "The Pond": ["Spot", "Sky", "Fish"], "Fights": ["Fights", "Helpers"],
                     "Tournaments": ["Tournaments", "Prizes"],
                     "Sound and Chat": ["Sound", "Chat Lines"], "Leaderboard": [],
                     "Pick a Look": ["On Screen", "Extras", "Title and Colors"]}
    for title, names in cards.items():  # a step with cards names its first one at its first key
        assert not names or steps[title][0] in cls.step_bars, title
    # the card pieces name settings that are there, of the right kind
    assert cls.place_cards == tuple(steps["Quick Start"][5:])
    assert all(isinstance(cls.defaults[k], bool) for k in (*cls.switch_cards, *cls.place_cards))
    assert set(cls.pick_cards["card_size"]) == {k for k, _w in cls.choices["card_size"]}
    assert cls.number_pairs == {"day_from": ("night_from", "to")} and cls.choices["day_from"] is pc.hours
    assert [h for h, _w in pc.hours()] == list(range(24)) and "day_from" not in cls.ranges
    assert steps["Casting"][-6:-4] == ["bits_many", "bits_pond"] and steps["Pick a Look"][1:4] == ["cast_views", "idle_life", "hide_idle"]
    # (user 2026-12-27) no words in a number box: a timer and a frenzy are switches with their minutes under them
    for switch, minutes in (("auto_tournaments", "auto_tournament_min"), ("frenzy", "frenzy_every_min")):
        assert cls.ranges[minutes][0] == 5 and cls.shows_when[minutes] == (switch, (True,))
        assert steps["Tournaments" if switch == "auto_tournaments" else "The Pond"].count(minutes) == 1
    assert cls.defaults["auto_tournaments"] is False and cls.defaults["frenzy"] is True
    old = {"auto_tournament_min": 30, "frenzy_every_min": 0, "tournament_prizes": "500, 200"}
    off = {"auto_tournament_min": 0, "frenzy_every_min": 20}
    new = {"auto_tournaments": False, "auto_tournament_min": 30, "frenzy": True, "tournament_first": 10,
           "tournament_prizes": "1, 2, 3"}
    for saved in (old, off, new):
        pc.mend_saved(saved)  # saved before the cards: minutes above 0 meant on, the prizes were one line
    assert old == {"auto_tournament_min": 30, "auto_tournaments": True, "frenzy_every_min": 0, "frenzy": False,
                   "tournament_first": 500, "tournament_second": 200, "tournament_third": 0}
    assert off == {"auto_tournament_min": 0, "frenzy_every_min": 20}
    assert new["auto_tournaments"] is False and new["tournament_first"] == 10 and "tournament_second" not in new
    assert pc.prizes_of(cls.defaults) == (300, 150, 75) and pc.prizes_of(old) == (500, 200)
    assert pc.prizes_of({**cls.defaults, "tournament_second": 0}) == (300,)  # a place at 0 ends the prizes
    monkeypatch.setattr(pc, "POND", pc.pg.Pond(random.Random(3)))
    monkeypatch.setitem(pc._STATE, "tourney_at", 5.0)
    pc._tournament_clock({**cls.defaults}, 10.0)  # the switch off: no timer, whatever the minutes say
    assert pc._STATE["tourney_at"] is None
    pc._tournament_clock({**cls.defaults, "auto_tournaments": True}, 10.0)
    assert pc._STATE["tourney_at"] == 10.0 + 30 * 60
    monkeypatch.setitem(pc._STATE, "frenzy_at", 5.0)
    pc._frenzy_clock({**cls.defaults, "frenzy": False}, 10.0)
    assert pc._STATE["frenzy_at"] is None
    assert cls.board_above == ("show_book",) and steps["Leaderboard"] == ["show_book", "monthly_reset"]
    assert cls.labels["own_folder"] == "Your Own Catches"
    for key in ("cast_cost", "page_bonus", "help_leaves", "monster_leaves", "tournament_big_fish", *pc.PRIZE_KEYS):
        assert cls.ranges[key][3] == " leaves", key  # with no grey line, a number's unit says what it is
    assert max(len(words) for _k, words in cls.choices["season"]) <= 27  # the long one was cut off in its box

    board = pc.sg.Board()
    monkeypatch.setattr(pc, "BOARD", board)
    board.add("twitch:1", "Fern", 1200, 1.0)
    board.add("twitch:1", "Fern", 300, 2.0)
    board.add("kick:2", "Moss", 40, 3.0)
    board.winners = [{"month": "2026-11", "name": "Fern", "score": 5600}]
    board.extra["gear"] = {"twitch:1": {"rod": "bamboo"}}
    assert pc.board_rows() == [("Fern", "1,500", "2"), ("Moss", "40", "1")]
    assert pc.past_winners() == [("November 2026", "Fern", "5,600 Leaves")]
    pc.reset_month_now()
    assert not board.rows and board.best and board.winners and board.extra["gear"]
    shown = cls.leaderboard
    assert isinstance(shown, community.Leaderboard)
    assert (shown.step, shown.columns, shown.files) == ("Leaderboard", ("Leaves", "Catches"), ("pond_cast.json",))
    board.add("twitch:1", "Fern", 10, 4.0)
    shown.clear()  # Clear Data: the boards start again; what viewers own and found stays
    assert not board.rows and not board.best and not board.winners and board.extra["gear"]


def test_tier_vote_has_a_right_click_preview(monkeypatch):
    """Dew 2026-12-30: Tier Vote had no right-click Preview, so nobody could try its card before a vote. It offers
    the card in a vote and while the streamer drags; the card shows the made-up list for a few seconds and nothing
    of a real game changes."""
    from PySide6.QtWidgets import QApplication

    from sprigcast.store import tier_vote as tv

    _app = QApplication.instance() or QApplication([])
    cls = tv.TierVoteSource
    assert cls.simulations(dict(cls.defaults)) == [("vote", "A Vote", ""), ("drag", "I Drag", "")]
    game = tv.Game()
    monkeypatch.setattr(tv, "GAME", game)
    monkeypatch.setattr(tv, "_STATE", {"held": False})
    shown = []
    monkeypatch.setattr(tv.sg, "show_card", lambda src, view, awake, *a: shown.append((view, awake)))
    leaf = cls("x", dict(cls.defaults))
    assert not leaf.simulate("nope") and "preview" not in tv._STATE
    assert leaf.simulate("drag")
    leaf.video_frame()
    assert shown[-1][0]["state"] == "ranking" and shown[-1][0]["mine"] and shown[-1][1]
    assert leaf.simulate("vote")
    leaf.video_frame()
    assert shown[-1][0]["state"] == "voting" and game.state == "stopped" and not any(game.placed.values())
    tv._STATE["preview"] = (False, 0.001)  # its few seconds are over: the card as it was
    leaf.video_frame()
    assert shown[-1][0]["state"] == "stopped" and "preview" not in tv._STATE
    leaf.simulate("vote")
    game.play("Snacks", ["Chips", "Cookies"], 0.0, dict(cls.defaults))
    leaf.video_frame()
    assert shown[-1][0]["topic"] == "Snacks" and "preview" not in tv._STATE  # a real list wins at once
    assert leaf.simulate("vote") and "preview" not in tv._STATE  # with a list on, the card shows the real one
    assert cls.sample(dict(cls.defaults), simulation="drag") is not None


def test_tier_vote_bars_move_without_a_new_picture(monkeypatch):
    """Maple 2026-12-30 (the 24/7 Mac, build 14): Tier Vote took 5.0 to 5.1 ms a frame and was drawn every second
    frame, because the whole card was painted and sent again for each step of the time bar and of a vote bar. With
    the native engine the card is stacked from kept pictures and the engine draws the bars: a bar's step sends no
    picture, a vote sends only the small one with the numbers, and the stacked card looks like the painted one.
    Without the engine the card is one painted picture, as before."""
    import numpy as np
    from PySide6.QtWidgets import QApplication

    from sprigcast.core import drawn, painted
    from sprigcast.store import tier_vote as tv

    _app = QApplication.instance() or QApplication([])
    cls = tv.TierVoteSource
    settings = dict(cls.defaults)

    def same(v, most=0.002):  # the stacked card against the card painted in one (edges may differ by a hair)
        whole = np.array(painted.Frame()(tv.paint(v, settings, 1.0)), copy=True).astype(int)
        still = {k: x for k, x in v.items() if k not in tv.MOVED}
        stacked = np.array(tv.paint_layers(still, settings, 1.0).at(v).picture(), copy=True).astype(int)
        off = (np.abs(stacked - whole).max(axis=2) > 48).mean()
        assert stacked.shape == whole.shape and off < most, (off, sorted(v))

    base = tv.sample_view(False, None)
    for more in ({}, {"bar": 0.13}, {"held": True}, {"votes": {}, "picked": False}, {"fresh": 0.5},
                 {"tiers": tv.tiers_of("Love It | #ff6b6b\nFine | #f2b84b\nNope | #6bc5ff"),
                  "placed": {"Love It": ["Cookies"], "Fine": [], "Nope": []}, "votes": {"Fine": 3, "Nope": 1},
                  "picks": {}}):
        same({**base, **more})
    landing = {**base, "placed": {**base["placed"], "A": ["Chips", "Fruit"]}}
    for t in (0.0, 0.3, 0.7, 0.9, 1.1):
        same({**landing, "landed": ("Fruit", "A", t), **({"fresh": t} if t < tv.FLY_S else {})})
    assert not tv.stacked({**base, "party": 0.1}) and not tv.stacked(tv.sample_view(True, None))

    monkeypatch.setattr(painted, "DRAW_ASIDE", False)  # painted at once, so each frame's answer is its own
    monkeypatch.setattr(tv, "GAME", tv.Game())
    monkeypatch.setattr(tv, "_STATE", {"held": False})
    monkeypatch.setattr(tv.sg, "say", lambda *a, **k: None)
    monkeypatch.setattr(tv.sg, "live_now", lambda *a, **k: False)
    clock = [5000.0]
    monkeypatch.setattr(tv.time, "monotonic", lambda: clock[0])
    play = {**settings, "pictures": False, "say_rounds": False, "vote_s": 20}

    def run(engine: bool):
        monkeypatch.setattr(drawn, "ENGINE", engine)
        tv.GAME.__init__()
        leaf = cls("x", play)
        tv.start_now(play, clock[0])
        clock[0] += 2.0  # the first item has popped in
        sent, lists, seen = [], 0, set()
        for frame in range(30 * 6):
            clock[0] += 1 / 30
            if frame == 60:
                assert tv.GAME.vote("twitch:1", "Fern", "twitch", "A")
            out = leaf.video_frame()
            if out is None:
                continue
            if isinstance(out, drawn.Drawn):
                lists += 1
                for place in out.places:
                    if (place.key, place.image.cacheKey()) not in seen:
                        seen.add((place.key, place.image.cacheKey()))
                        sent.append((place.key.split(":")[1], place.image.width() * place.image.height()))
            else:
                sent.append(("card", out.shape[0] * out.shape[1]))
        return sent, lists

    painted_sent, lists = run(False)
    assert lists == 0 and len(painted_sent) > 30 and {kind for kind, _px in painted_sent} == {"card"}
    sent, lists = run(True)
    assert lists > 30  # the bars still step, as lists of what goes where
    kinds = [kind for kind, _px in sent]
    assert kinds.count("under") == 1  # the card itself: sent once
    assert kinds.count("words") == 2 and 6 <= kinds.count("clock") <= 8  # a vote: its numbers; a second: the clock
    assert sum(px for _kind, px in sent) < sum(px for _kind, px in painted_sent) / 15


def test_tier_vote_tests_move_and_end_in_the_settings_preview():
    """Dew, build 13: in the settings window, Test > "A Vote" made no visible change and "I Drag" stood still. Both
    are films now: the vote's clock runs down and its item lands in the tier that won; in I Drag the waiting items
    go into rows one by one. Each has an end, and the streamer's own tiers are used."""
    from PySide6.QtWidgets import QApplication

    from sprigcast.store import tier_vote as tv

    _app = QApplication.instance() or QApplication([])
    cls = tv.TierVoteSource
    assert cls.film(dict(cls.defaults), "nope") is None
    vote = cls.film(dict(cls.defaults), "vote")
    assert vote.seconds == tv.FILM_S and vote.sound() is None
    early, late, landed = vote.view(0.5), vote.view(3.5), vote.view(tv.FILM_VOTE_S + 0.2)
    assert early["state"] == "voting" and early["item"] == "Popcorn"
    assert sum(early["votes"].values()) < sum(late["votes"].values()) and early["bar"] > late["bar"]
    assert early["left"] != late["left"]
    assert "Popcorn" in landed["placed"]["A"] and landed["landed"][:2] == ("Popcorn", "A") and landed["item"] == "Fruit"
    drag = cls.film(dict(cls.defaults), "drag")
    first, last = drag.view(0.0), drag.view(tv.FILM_S)
    assert first["state"] == "ranking" and len(first["tray"]) == 5 and last["tray"] == []
    assert sum(len(v) for v in last["placed"].values()) == 8
    seen = {len(drag.view(t / 4)["tray"]) for t in range(int(tv.FILM_S * 4) + 1)}
    assert seen == {0, 1, 2, 3, 4, 5}  # one at a time
    own = cls.film({**cls.defaults, "tiers": "Love It | #ff6b6b\nNope | #6bc5ff"}, "vote")
    assert set(own.view(5.0)["placed"]) == {"Love It", "Nope"} and "Popcorn" in sum(own.view(5.0)["placed"].values(), [])
    for film in (vote, drag, own):
        for t in (0.0, 2.0, tv.FILM_VOTE_S + 0.1, tv.FILM_S, 99.0):
            assert film.picture(t) is not None


def test_tier_vote_settings_and_board_are_let_go_when_closed():
    """Dew 2026-12-30 (build 12 review): each opening of Tier Vote's settings stayed in memory, because the tiers
    editor's class was made anew for each pop-up and held it. The classes are made once; a closed pop-up and a
    closed Tier Board are let go."""
    import gc
    import weakref
    from types import SimpleNamespace

    import shiboken6
    from PySide6.QtCore import QEvent
    from PySide6.QtWidgets import QApplication

    from sprigcast.app.settings_dialog import SettingsDialog
    from sprigcast.store import tier_vote as tv

    app = QApplication.instance() or QApplication([])
    cls = tv.TierVoteSource
    assert tv._tier_tiles_class() is tv._tier_tiles_class() and tv._board_class() is tv._board_class()

    def drain():
        for _ in range(4):
            app.processEvents()
            app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
            gc.collect()

    def once():
        d = SettingsDialog("Tier Vote", dict(cls.defaults), dict(cls.defaults), None, cls=cls)
        d.show()
        app.processEvents()
        tiles = d.fields["tiers"]
        assert type(tiles) is tv._tier_tiles_class()
        d.close()
        d.deleteLater()
        return weakref.ref(d), weakref.ref(tiles)

    for _ in range(2):  # (what the first openings keep for good: caches, icons)
        once()
    drain()
    before = len(app.allWidgets())
    refs = [once() for _ in range(5)]
    drain()
    gone = [r() is None or not shiboken6.isValid(r()) for pair in refs for r in pair]
    assert all(gone), gone
    assert len(app.allWidgets()) <= before + 2, (before, len(app.allWidgets()))

    api = SimpleNamespace(col=SimpleNamespace(sources=[]))
    boards = []
    for _ in range(3):
        window = tv.BoardWindow(api)
        window.show()
        app.processEvents()
        boards.append(weakref.ref(window))
        window.close()
        window.deleteLater()
        del window
    drain()
    assert all(r() is None or not shiboken6.isValid(r()) for r in boards)


def test_tier_vote_quick_start_picks_the_first_list_and_opens_the_board(monkeypatch):
    """Petal's Tier Vote spec: in I Drag, Quick Start asks which list comes first (from the lists as they are now)
    and has a Tier Board row with Open Board; Open Board shows in Chat Votes too. The first list plays once, then
    the lists go on in order; a new pick counts again."""
    from sprigcast.app.settings_dialog import SettingsDialog
    from sprigcast.store import tier_vote as tv

    cls = tv.TierVoteSource
    assert cls.shows_when["first_list"] == ("mode", ("mine",)) and "board" not in cls.shows_when
    assert cls.labels["first_list"] == "First List" and cls.row_buttons["board"][:2] == ("Tier Board", "Open Board")
    lists = "Snacks: Chips, Cookies\nGames: Chess, Tag\nPets: Cat, Dog"
    assert tv.first_lists({"lists": lists, "pictures": False}) == [("Snacks", "Snacks"), ("Games", "Games"),
                                                                   ("Pets", "Pets")]
    game = tv.Game()
    monkeypatch.setattr(tv, "GAME", game)
    monkeypatch.setattr(tv, "_STATE", {"held": False})
    monkeypatch.setattr(tv.sg, "say", lambda *a, **k: None)
    monkeypatch.setattr(tv.sg, "live_now", lambda *a, **k: False)
    settings = {**cls.defaults, "lists": lists, "pictures": False, "mode": "mine", "first_list": "Games"}
    tv.start_now(settings, 0.0)
    assert game.topic == "Games"
    tv.start_now(settings, 1.0)
    assert game.topic == "Pets"  # once: then on in order
    tv.start_now({**settings, "first_list": "Snacks"}, 2.0)
    assert game.topic == "Snacks"  # a new pick counts again
    tv.start_now({**settings, "first_list": "Gone"}, 3.0)
    assert game.topic == "Games"  # a list that isn't there any more: the next in order
    game2 = tv.Game()
    monkeypatch.setattr(tv, "GAME", game2)
    monkeypatch.setattr(tv, "_STATE", {"held": False})
    tv.start_now({**settings, "mode": "chat"}, 4.0)
    assert game2.topic == "Snacks"  # chat's votes start at the top, whatever First List holds

    from PySide6.QtWidgets import QApplication

    _app = QApplication.instance() or QApplication([])
    opened = []
    monkeypatch.setattr(tv, "open_board", lambda api: opened.append(api))
    d = SettingsDialog("Tier Vote", dict(cls.defaults), {**cls.defaults, "lists": lists, "pictures": False,
                                                         "mode": "mine", "first_list": "Games"}, None, cls=cls)
    pick = d.fields["first_list"]
    assert [pick.itemText(i) for i in range(pick.count())] == ["Snacks", "Games", "Pets"]
    assert pick.currentData() == "Games" and d.values()["first_list"] == "Games"
    assert "board" in d.rows and "board" not in d.values()
    from PySide6.QtWidgets import QPushButton

    d.rows["board"].findChild(QPushButton).click()
    assert len(opened) == 1
    d.close()


def test_tier_vote_tiers_can_be_renamed_recolored_added_and_removed():
    """User 2026-12-28 (the designer's The Tiers drawing, "looks good"): 2 to 10 tiers with their own names (12
    letters, no two alike) and colors; chat votes by a tier's name or its row's number, and a tier named with a
    number wins over a row; a list keeps the tiers it started with."""
    from sprigcast.store import tier_vote as tv

    assert tv.tiers_of("") == tv.START_TIERS and tv.tiers_of("Only One | #ffffff") == tv.START_TIERS
    own = tv.tiers_of("Love It | #FF7EB6\nGreat | #f2b84b\nlove it | #000000\nOkay\nNo Thanks and more | #3d5a99")
    assert tv.names_of(own) == ("Love It", "Great", "Okay", "No Thanks an")
    assert own[0][1] == "#ff7eb6" and own[2][1] not in {c for n, c in own if n != "Okay"}  # no color given: a free one
    assert len(tv.tiers_of("\n".join(f"T{i} | #101010" for i in range(14)))) == 10
    assert tv.tiers_of(tv.tier_text(own)) == own
    names = tv.names_of(own)
    assert tv.vote_of("love it", "letters", names) == "Love It" and tv.vote_of("!tier GREAT", "command", names) == "Great"
    assert tv.vote_of("3", "letters", names) == "Okay" and tv.vote_of("5", "letters", names) == ""
    assert tv.vote_of("great", "command", names) == "" and tv.vote_of("s", "letters", names) == ""
    assert tv.vote_of("2", "letters", ("1", "2", "3")) == "2" and tv.vote_of("1", "letters", ("3", "2", "1")) == "1"
    assert tv.winner_of({"a": "Great", "b": "Great", "c": "Okay"}, names) == "Great"
    assert tv.average_of({"a": "Love It", "b": "Okay"}, names) == "Great"
    assert tv.dark_words("#f5e06b") and not tv.dark_words("#3d5a99")

    settings = {**tv.TierVoteSource.defaults, "tiers": tv.tier_text(own)}
    game = tv.Game()
    game.play("Snacks", ["Chips", "Popcorn"], 0.0, settings)
    assert game.rows == names and list(game.placed) == list(names)
    game.vote("k1", "Ann", "twitch", tv.vote_of("2", "letters", game.rows))
    item, tier, _matched = game.place(20.0, settings)
    assert (item, tier) == ("Chips", "Great") and game.placed["Great"] == ["Chips"]


def test_tier_vote_my_own_list_takes_a_changed_tier_at_once():
    """The designer's rules: on the streamer's own list a renamed tier keeps its items, and a removed tier's items
    go back to Not Ranked Yet."""
    from sprigcast.store import tier_vote as tv

    settings = {**tv.TierVoteSource.defaults, "mode": "mine"}
    game = tv.Game()
    game.play("Snacks", ["Chips", "Popcorn", "Candy"], 0.0, settings)
    assert game.move("Chips", "S") and game.move("Popcorn", "F") and game.tray == ["Candy"]
    renamed = [("Best", "#ff6b6b"), *tv.START_TIERS[1:]]
    assert game.retier(renamed) and game.placed["Best"] == ["Chips"] and "S" not in game.placed
    assert not game.retier(renamed)
    fewer = renamed[:3]
    assert game.retier(fewer) and game.placed == {"Best": ["Chips"], "A": [], "B": []}
    assert game.tray == ["Candy", "Popcorn"] and game.move("Popcorn", "B") and not game.move("Candy", "F")


def test_tier_board_and_card_share_the_room_among_the_tiers():
    """Ten tiers fit where six did, on the Tier Board and on the stream card; a long name widens every name block."""
    from PySide6.QtWidgets import QApplication

    from sprigcast.store import tier_vote as tv

    app = QApplication.instance() or QApplication([])
    six = tv.board_spots({}, None, 900.0)
    ten_tiers = [(f"Tier {i}", "#3d5a99") for i in range(1, 11)]
    ten = tv.board_spots({"Tier 3": ["a", "b"]}, None, 900.0, ten_tiers)
    assert len(ten["rows"]) == 10 and abs(ten["height"] - six["height"]) < 1
    row = ten["rows"]["Tier 3"]
    for _item, _tier, _n, (x, y, w, h) in ten["tiles"]:
        assert x >= ten["name"] and row[1] <= y and y + h <= row[1] + row[3]
    assert six["name"] == 54 and 54 < ten["name"] <= 112
    assert tv.board_name([("No Thanks and", "#000000"), ("S", "#ffffff")]) == 112
    for tiers in (ten_tiers, [("Love It", "#ff7eb6"), ("No Thanks", "#3d5a99")]):
        view = tv.sample_view(False, tiers)
        (top, tall, step), wide = tv.rows_of(view)
        assert top + step * len(tiers) <= tv.ROWS[0] + tv.ROWS[2] * 6 + 0.01 and tall > 20 and wide > 500
        assert not tv.paint(view, dict(tv.TierVoteSource.defaults)).isNull()
        assert not tv.paint(tv.sample_view(True, tiers), dict(tv.TierVoteSource.defaults)).isNull()
    assert app is not None


def test_the_tiers_step_edits_the_tiers_as_tiles(monkeypatch):
    """The Tiers step: a tile each, Add makes "New Tier" with an unused color, a name another tier has is not taken,
    the trash stops at two, Reset Tiers brings back S to F."""
    from PySide6.QtWidgets import QApplication

    from sprigcast.app.settings_dialog import SettingsDialog
    from sprigcast.store import tier_vote as tv

    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr("sprigcast.app.settings_dialog._store_plugin", lambda cls: True)
    cls = tv.TierVoteSource
    dialog = SettingsDialog("Tier Vote", dict(cls.defaults), dict(cls.defaults), None, cls=cls)
    dialog.show()
    app.processEvents()
    try:
        tiles = dialog.fields["tiers"]
        assert tiles.text() == tv.TIER_TEXT and tiles.card.isHidden()
        tiles.pick(0)
        tiles.name.setText("Best")
        tiles.name.textEdited.emit("Best")
        tiles.name.setText("a")
        tiles.name.textEdited.emit("a")  # another tier's name (capitals ignored): not taken
        assert tv.names_of(tv.tiers_of(tiles.text()))[:2] == ("Best", "A")
        tiles.color.setText("#3d5a99")
        tiles.move(1)
        assert tv.tiers_of(tiles.text())[:2] == [("A", "#f2b84b"), ("Best", "#3d5a99")]
        tiles.add_one()
        added = tv.tiers_of(tiles.text())
        assert len(added) == 7 and added[-1][0] == "New Tier" and added[-1][1] not in {c for _n, c in added[:-1]}
        for _ in range(8):
            tiles.pick(0)
            tiles.remove()
        assert len(tv.tiers_of(tiles.text())) == 2
        tiles.reset_tiers(sure=True)
        assert tiles.text() == tv.TIER_TEXT
    finally:
        dialog.close()


def test_pond_cast_previews_play_on_the_card_and_change_nothing(monkeypatch, quiet, tmp_path):
    """(Dew, build 6) right-click > Preview: a catch, a fight and a Bits event, played by the leaf, nothing counted."""
    from sprigcast.store import pond_cast as pc

    _fresh(pc, monkeypatch, Feed())
    _own_pouch(pc, monkeypatch, tmp_path)
    monkeypatch.setattr(pc, "POND", pc.pg.Pond(random.Random(3)))
    monkeypatch.setattr(pc, "_STATE", {})
    from PySide6.QtWidgets import QApplication

    _app = QApplication.instance() or QApplication([])  # words are drawn
    leaf = pc.PondCastSource("p1", dict(pc.PondCastSource.defaults))
    sims = leaf.simulations(leaf.settings)
    assert [(s[0], s[2]) for s in sims] == [("twitch:catch", ""), ("twitch:fight", ""), ("twitch:bits", "twitch")]
    off = leaf.simulations({**leaf.settings, "play_twitch": False})  # Bits come from Twitch; a catch from anywhere
    assert [s[0] for s in off] == ["twitch:catch", "twitch:fight"]
    from sprigcast.app import shown_places
    from sprigcast.app.source_preview import simulate_button

    monkeypatch.setattr(shown_places, "chat_hidden", lambda: frozenset())  # whatever places a test before this one hid
    button = simulate_button(sims, print)
    rows = [(act.text(), act.icon().isNull()) for act in button.sim_menu.actions() if act.text()]
    assert ("A Catch", True) in rows and ("A Bits Event", False) in rows  # no empty tile beside one of no site
    assert not leaf.simulate("twitch:nothing")
    for fish in (pc.DEMO_CATCH, pc.DEMO_BIG):  # real rows, at sizes they grow to
        row = pc.ROW_BY_ID[fish["id"]]
        assert (row["name"], pc.FISH_BY_ID[fish["id"]][2]) == (fish["name"], fish["rarity"])
        assert row["cm"][0] <= fish["cm"] <= row["cm"][1]

    def phases(kind, now):
        assert pc.preview(kind, now)
        assert not pc.preview("catch", now + 0.1)  # one at a time
        seen, sounds, t = [], [], now
        while t < now + 30:
            shown = pc.view(t)
            sounds += [name for name, _gain in pc.sound_cues(t, False)]
            if not seen or seen[-1] != shown["phase"]:
                seen.append(shown["phase"])
                assert pc.paint(shown, leaf.settings) is not None
            t += 0.1
        return seen, sounds

    seen, sounds = phases("catch", 1000.0)
    assert seen == ["cast", "wait", "bite", "leap", "idle"]
    assert {"cast", "plop", "bite", "splash", "catch"} <= set(sounds)
    seen, sounds = phases("fight", 2000.0)
    assert seen == ["cast", "wait", "fight", "leap", "idle"]
    assert {"reel", "rare"} <= set(sounds)
    assert pc.preview("bits", 3000.0) and pc.view(3001.0)["prank"][0] == "fish"
    assert pc.bits_event("twitch:9", "Ann", "prank_splash", leaf.settings, 3002.0)[0]  # a viewer's own takes its place
    assert pc.view(3002.5)["prank"][0] == "splash" and not pc.preview("bits", 3003.0)
    assert not quiet.said and not quiet.given and not pc.BOARD.ranked() and pc.POND.now is None and not pc.POND.line
    assert pc.preview("fight", 4000.0)
    monkeypatch.setattr(pc.POND, "now", {"name": "Ann", "place": "twitch", "key": "twitch:9", "start": 4001.0, "bite_at": 4009.0})
    assert pc.view(4001.2)["name"] == "Ann" and pc._STATE["demo"] is None  # a real cast always comes first
    assert not pc.preview("catch", 4002.0)
    for sid, _label, _place in sims:
        assert leaf.sample(leaf.settings, simulation=sid) is not None
    pc.POND.now = None
    pc._STATE.clear()
    quiet_leaf = pc.PondCastSource("p2", {**leaf.settings, "hide_idle": True})
    quiet_leaf.video_frame()
    assert quiet_leaf._card.landed[0] == "hidden"
    assert quiet_leaf.simulate("twitch:bits")
    quiet_leaf.video_frame()
    assert pc._STATE.get("busy_at")  # a Bits event brings a hidden pond back
    strip = {**leaf.settings, "card_size": "small"}
    assert [s[0] for s in leaf.simulations(strip)] == ["twitch:catch", "twitch:fight"]  # the strip shows no pranks


def test_pond_cast_test_in_its_settings_moves_and_sounds(monkeypatch, quiet, tmp_path):
    """(user 2026-12-28) "doesnt show the actual preview properly or does it make any sounds": the settings' Test showed
    one still picture, silent, and the pond's sounds went to the stream only."""
    from PySide6.QtWidgets import QApplication

    from sprigcast.app import source_preview
    from sprigcast.app.main_window import hear_plugins
    from sprigcast.audio import play_here
    from sprigcast.store import pond_cast as pc

    _app = QApplication.instance() or QApplication([])
    _fresh(pc, monkeypatch, Feed())
    monkeypatch.setattr(pc, "POND", pc.pg.Pond(random.Random(3)))
    monkeypatch.setattr(pc, "_STATE", {})
    cls, settings = pc.PondCastSource, dict(pc.PondCastSource.defaults)
    monkeypatch.setattr("sprigcast.app.main_window.source_class", lambda _kind: cls)
    leaf, off = (SimpleNamespace(kind="pond_cast", settings=s) for s in ({}, {"monitor": False}))
    hear_plugins(SimpleNamespace(sources=[leaf, off]))
    assert leaf.settings["monitor"] is True and off.settings["monitor"] is False  # your own pick is kept

    for sid, want in (("twitch:catch", ["cast", "wait", "bite", "leap"]), ("twitch:fight", ["cast", "wait", "fight", "leap"])):
        film = cls.film(settings, sid)
        seen: list = []
        for step in range(int(film.seconds * 10)):
            phase = film.view(step / 10)["phase"]
            if not seen or seen[-1] != phase:
                seen.append(phase)
        assert seen == want and film.view(0.5)["phase"] == "cast"  # and again from its start
        sound = film.sound()
        assert sound.shape == (int(film.seconds * 48000), 2) and 0.2 < float(abs(sound).max()) <= pc.SOUND_TOP + 0.01
    assert cls.film({**settings, "sound": False}, "twitch:catch").sound() is None
    assert cls.film(settings, "twitch:nothing") is None
    assert pc.POND.now is None and "demo" not in pc._STATE and not quiet.said  # nothing of the real pond is touched

    heard: list = []
    monkeypatch.setattr(play_here, "Playing", lambda make, device, began: heard.append(device) or SimpleNamespace(stop=lambda: heard.append("stop")))
    clock = [100.0]
    monkeypatch.setattr("time.monotonic", lambda: clock[0])
    grab = source_preview.SampleGrab(cls)
    grab.device = "Headphones"
    grab.show(settings)
    got: list = []
    grab("x", got.append, False, 480)
    grab.simulate("twitch:catch")
    for _ in range(2):
        clock[0] += 0.5
        grab("x", got.append, False, 480)
    assert heard == ["Headphones"] and got[1].tobytes() != got[2].tobytes()  # it moves
    clock[0] += grab.seconds()
    grab("x", got.append, False, 480)
    assert grab.film is None and heard[-1] == "stop" and got[-1].shape == got[0].shape  # the plain picture is back
    grab.on_air = lambda: True
    grab.simulate("twitch:fight")
    assert heard == ["Headphones", "stop"] and grab.film is not None  # live: the picture only
    grab.stop()


def test_a_settings_sound_plays_in_step_and_stops(monkeypatch):
    from sprigcast.audio import monitor, play_here

    wrote: list = []

    class Speaker:
        def __init__(self, device=None):
            self.device, self._ring = device, None

        def start(self):
            self._ring = object()

        def write(self, block):
            wrote.append(len(block))

        def stop(self):
            wrote.append("stopped")

    monkeypatch.setattr(monitor, "Monitor", Speaker)
    playing = play_here.Playing(lambda: np.ones((9600, 2), np.float32))
    playing.thread.join(5)
    assert wrote[-1] == "stopped" and 7000 < sum(wrote[:-1]) <= 9600
    wrote.clear()
    playing = play_here.Playing(lambda: np.ones((480000, 2), np.float32))
    playing.stop()
    playing.thread.join(5)
    assert not playing.thread.is_alive() and sum(n for n in wrote if n != "stopped") < 48000


def _pond_moments(pc):
    base = {**pc.sample_view(), "clock": 3.0}
    epic = {**base["caught"], "rarity": "epic"}
    return base, {"cast": {"phase": "cast", "at": 0.6}, "wait": {"phase": "wait", "at": 3.0, "bite_in": 0.8},
                  "bite": {"phase": "bite", "at": 0.3},
                  "fight": {"phase": "fight", "at": 2.0, "fight": (2, 5, 8.0, 1, "rare"), "weather": "wind"},
                  "leap": {"phase": "leap", "at": 0.35}, "card": {"phase": "leap", "at": 2.2},
                  "rare card": {"phase": "leap", "at": 2.2, "caught": epic, "record": True},
                  "lost": {"phase": "lost", "at": 0.4, "lost": ("snapped", "Trout", "rare")},
                  "giant fish": {"phase": "wait", "at": 3.0, "bite_in": 4.0, "weather": "rain",
                                 "prank": ("fish", 2.0, "Fern", "rainbow-trout")},
                  "no critter": {"phase": "fight", "at": 2.0, "fight": (2, 5, 8.0, 1, "rare"), "angler": ""}}


def test_the_engine_draws_the_pond_as_it_is_painted(monkeypatch):
    """User 2026-12-30: what's still painted in Python moves to the engine. The list shows what the painter showed."""
    from sprigcast.core import drawn, painted
    from sprigcast.store import pond_cast as pc

    monkeypatch.setattr(drawn, "ENGINE", True)
    base, moments = _pond_moments(pc)
    parts, settings = drawn.Parts(), pc.PondCastSource.defaults
    for name, more in moments.items():
        for clock in (3.0, 3.4):
            v = {**base, **more, "clock": clock}
            was = np.asarray(painted.Frame()(pc.paint(v, settings))).astype(int)
            now = pc.listed(parts, v, settings).picture().astype(int)
            off = np.abs(was - now).max(axis=2)
            assert (off > 24).mean() < 0.001 and off.mean() < 0.2, name


def test_a_landed_catch_paints_its_card_once(monkeypatch):
    from sprigcast.core import drawn
    from sprigcast.store import pond_cast as pc

    base, moments = _pond_moments(pc)
    parts, settings = drawn.Parts(), pc.PondCastSource.defaults
    keys = [{p.key for p in pc.listed(parts, {**base, **moments["card"], "at": at}, settings).places
             if p.key.startswith("card ")} for at in (2.2, 2.3, 2.4)]
    assert keys[0] == keys[1] == keys[2]
    assert {k.partition(":")[0] for k in keys[0]} == {"card paper", "card halo", "card words"}


def test_pond_cast_hands_the_engine_a_list(monkeypatch):
    from sprigcast.core import drawn, painted
    from sprigcast.store import pond_cast as pc

    base, moments = _pond_moments(pc)
    monkeypatch.setattr(pc, "view", lambda now, small=False: {**base, **moments["wait"]})
    monkeypatch.setattr(painted, "DRAW_ASIDE", False)
    monkeypatch.setattr(drawn, "ENGINE", True)
    source = pc.PondCastSource("pond-1", {})
    assert isinstance(source.video_frame(), drawn.Drawn)
    monkeypatch.setattr(pc, "PAINTED", True)  # SPRIGCAST_POND_PAINTED=1 goes back
    assert isinstance(source.video_frame(), np.ndarray)


def test_layered_paints_and_places_like_a_painter():
    """Shapes, words, clips, turned and mirrored pictures, in their order."""
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen

    from sprigcast.core import drawn, painted

    art = QImage(30, 20, QImage.Format.Format_ARGB32_Premultiplied)
    art.fill(QColor(200, 90, 40, 210))

    def paint(p) -> None:
        window = QPainterPath()
        window.addRoundedRect(QRectF(10, 10, 180, 100), 20, 20)
        p.setClipPath(window)
        p.fillRect(QRectF(0, 0, 200, 60), QColor(20, 60, 90))
        p.drawImage(QRectF(60, 30, 60, 40), art)  # over the box: after it
        p.setPen(QPen(QColor(255, 255, 255, 180), 4))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(QPointF(90, 50), 40, 20)  # over the picture: after that
        p.drawImage(QRectF(0, 80, 60, 40), art)  # the window's corner cuts it
        p.save()
        p.setClipRect(QRectF(140, 20, 30, 30), Qt.ClipOperation.IntersectClip)
        p.translate(150, 40)
        p.rotate(30)
        p.setOpacity(0.5)
        p.drawImage(QRectF(-20, -10, 40, 20), art)
        p.restore()
        p.save()
        p.translate(160, 85)
        p.scale(-1, 1)
        p.drawImage(QRectF(-10, -8, 20, 16), art)
        p.restore()
        p.drawLine(QPointF(20, 100), QPointF(180, 100))

    whole = QImage(200, 120, QImage.Format.Format_ARGB32_Premultiplied)
    whole.fill(0)
    q = QPainter(whole)
    for hint in (QPainter.RenderHint.Antialiasing, QPainter.RenderHint.SmoothPixmapTransform):
        q.setRenderHint(hint)
    paint(q)
    q.end()
    p = drawn.Layered(drawn.Parts(), 200, 120)
    paint(p)
    got = p.finish().picture().astype(int)
    assert np.abs(np.asarray(painted.Frame()(whole)).astype(int) - got).max() <= 4


def test_a_moving_pond_reuses_its_pictures(monkeypatch):
    """Maple, build 17 on the 24/7 Mac (2027-01-01): every frame of a pond made 1 to 2.5 MB of new pictures and new
    textures (5,000 to 11,000 page faults a second). What moves is painted on two papers in turn: the same few
    pictures and names come back, and the list on screen is never painted on."""
    from sprigcast.core import drawn
    from sprigcast.store import pond_cast as pc

    monkeypatch.setattr(drawn, "ENGINE", True)
    parts, film = drawn.Parts(), pc.Film("catch", pc.PondCastSource.defaults)
    film._rest["weather"] = "rain"
    settings, keys, pictures, last = pc.PondCastSource.defaults, set(), {}, None
    for i in range(20):
        now = pc.listed(parts, film.view(1.0 + i / 30), settings)
        pieces = [p for p in now.places if p.key.startswith("piece")]
        assert pieces
        assert len({p.key for p in now.places if p.key[:5] == "piece"}) == len(pieces)
        if last is not None:
            assert not {p.key for p in pieces} & {p.key for p in last[0]}
            assert [p.image.cacheKey() for p in last[0]] == last[1]  # still as it was handed over
        last = pieces, [p.image.cacheKey() for p in pieces]
        keys |= {p.key for p in pieces}
        pictures.update((id(p.image), p.image) for p in pieces)
    assert len(keys) <= 8 and len(pictures) <= 12


def test_a_card_that_starts_over_never_paints_on_a_name_on_screen():
    from sprigcast.core import drawn

    def key(parts) -> str:
        d = drawn.Drawn(40, 20)
        parts.put(d, "words", None, (0, 0, 40, 20), 1.0, lambda p: None)
        parts.done()
        return d.places[0].key

    parts = drawn.Parts()
    first, second, third = key(parts), key(parts), key(parts)
    assert first == third != second
    parts.clear()
    assert len({first, second, key(parts), key(drawn.Parts())}) == 4


def test_tier_vote_tiles_are_never_windows_of_their_own():
    """Bramble 2026-12-31 (build 14, the user saw windows blink as they open): a new tier tile was shown before it
    had a place in the editor, so Windows flashed it as a small window. Every tile belongs to the editor first."""
    from types import SimpleNamespace

    from PySide6.QtCore import QEvent, QObject
    from PySide6.QtWidgets import QApplication

    from sprigcast.store import tier_vote as tv

    app = QApplication.instance() or QApplication([])

    class Watch(QObject):
        shown: list = []

        def eventFilter(self, thing, event):  # noqa: N802
            if event.type() == QEvent.Type.Show and thing.isWidgetType() and thing.isWindow():
                self.shown.append(type(thing).__name__)
            return False

    watch = Watch()
    app.installEventFilter(watch)
    try:
        tiles = tv.tier_tiles("", SimpleNamespace())
        assert tiles.tiles and tiles.add.parent() is tiles and all(t.parent() is tiles for t in tiles.tiles)
        tiles.show()
        while tiles.add.isVisible():
            tiles.add_one()
        assert len(tiles.tiles) == tv.MOST_TIERS
    finally:
        app.removeEventFilter(watch)
    assert watch.shown == [type(tiles).__name__]
    tiles.close()
    tiles.deleteLater()


def test_tier_vote_never_hands_a_late_painting_to_the_wrong_side(monkeypatch):
    """Alder 2026-12-31 (24/7 show, Tier Vote 87): a vote that ended while its card was still being painted gave the
    engine's stack to the engine as pixels ("int() argument must be ... not 'Layers'", and the engine was started
    again); a vote that began while the list was still being painted took a plain picture for the stack. A painting
    of the other kind, landing late, is dropped."""
    import numpy as np
    from PySide6.QtWidgets import QApplication

    from sprigcast.core import drawn, painted, workers
    from sprigcast.store import tier_vote as tv

    QApplication.instance() or QApplication([])

    class Late:  # a painting held back until the test lets it land
        def __init__(self, work):
            self.work, self.out = work, None

        def done(self):
            return self.out is not None

        def result(self):
            return self.out

        def land(self):
            self.out = self.work()

    held: list[Late] = []
    monkeypatch.setattr(workers, "picture", lambda work, name="": held.append(Late(work)) or held[-1])
    monkeypatch.setattr(painted, "DRAW_ASIDE", True)
    monkeypatch.setattr(drawn, "ENGINE", True)
    monkeypatch.setattr(tv, "GAME", tv.Game())
    monkeypatch.setattr(tv, "_STATE", {"held": False})
    monkeypatch.setattr(tv.sg, "say", lambda *a, **k: None)
    monkeypatch.setattr(tv.sg, "live_now", lambda *a, **k: False)
    clock = [5000.0]
    monkeypatch.setattr(tv.time, "monotonic", lambda: clock[0])
    cls = tv.TierVoteSource
    play = {**cls.defaults, "pictures": False, "say_rounds": False, "vote_s": 20}
    leaf = cls("x", play)

    def frames(n=3):
        out = []
        for _ in range(n):
            clock[0] += 1 / 30
            out.append(leaf.video_frame())
        return out

    def right(out, stacks):
        for frame in out:
            assert frame is None or isinstance(frame, drawn.Drawn if stacks else np.ndarray), type(frame)

    # the list (one painted picture) is still being painted when a vote starts
    right(frames(), False)
    assert len(held) == 1 and not held[0].done()
    tv.start_now(play, clock[0])
    clock[0] += 2.0
    assert tv.stacked(tv.view(clock[0]))
    right(frames(), True)
    held[0].land()  # the list's picture, late: not the stack
    right(frames(), True)
    for late in held:
        late.out is None and late.land()
    got = frames()
    right(got, True)
    assert any(isinstance(frame, drawn.Drawn) for frame in got)

    # the vote's stack is still being painted when the vote is stopped
    assert tv.GAME.vote("twitch:1", "Fern", "twitch", "A")  # its numbers: a new stack is painted
    before = len(held)
    right(frames(), True)
    assert len(held) == before + 1 and not held[-1].done()
    tv.stop(play, clock[0])
    assert not tv.stacked(tv.view(clock[0]))
    right(frames(), False)
    held[before].land()  # the stack, late: not pixels
    right(frames(), False)
    for late in held:
        late.out is None and late.land()
    got = frames()
    right(got, False)
    assert any(isinstance(frame, np.ndarray) for frame in got)


def test_tier_board_says_why_it_is_off_without_a_tier_vote():
    """(the PC check of 0.7 test build 15) Opened from Tools with no Tier Vote on any bloom, the Tier Board's "I Drag"
    did nothing and nothing said why. It says so, its picks look off, and they come back with a Tier Vote."""
    from types import SimpleNamespace

    from PySide6.QtWidgets import QApplication

    from sprigcast.store import tier_vote as tv

    app = QApplication.instance() or QApplication([])
    api = SimpleNamespace(col=SimpleNamespace(sources=[]))
    board = tv.BoardWindow(api)
    board.show()
    board.refresh()
    app.processEvents()
    assert board.note.isVisible() and "Tier Vote" in board.note_words.text()
    for pick in (board.lists, board.mode, board.rows):
        assert not pick.isEnabled() and pick.graphicsEffect() is not None
    for off in (board.voting, board.b_vote, board.b_over, board.b_save):  # (Dew, build 16) the foot looked usable
        assert off.graphicsEffect() is not None
    api.col.sources.append(SimpleNamespace(kind=tv.KIND, settings={}))  # added while the board is open
    board.refresh()
    assert not board.note.isVisible() and board.voting.graphicsEffect() is None
    assert board.b_vote.graphicsEffect() is None and board.b_over.graphicsEffect() is None
    for pick in (board.lists, board.mode, board.rows):
        assert pick.isEnabled() and pick.graphicsEffect() is None
    board.close()
    board.deleteLater()


def test_tier_board_keeps_its_height_while_a_list_is_ranked(monkeypatch):
    """(Dew, build 16) The Tier Board changed height on the switch to I Drag and again after each drop. The tray
    keeps room for the whole list; in Chat Votes the rows share that room evenly (Petal), so the board is one height
    whoever ranks, from the start."""
    from types import SimpleNamespace

    from PySide6.QtWidgets import QApplication

    from sprigcast.store import tier_vote as tv

    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(tv, "GAME", tv.Game())
    monkeypatch.setattr(tv.sg, "say", lambda *a, **k: None)
    monkeypatch.setattr(tv.sg, "live_now", lambda *a, **k: False)
    full = tv.board_spots({}, [str(n) for n in range(20)], 600.0)
    few = tv.board_spots({}, ["1"], 600.0)
    kept = tv.board_spots({}, ["1"], 600.0, None, 20)
    assert few["height"] < full["height"] == kept["height"]
    plain = tv.board_spots({"A": ["x"]}, None, 600.0)
    filled = tv.board_spots({"A": ["x"]}, None, 600.0, None, 0, full["height"])
    assert abs(filled["height"] - full["height"]) < 0.01 and plain["height"] < filled["height"]
    tall = {box[3] for box in filled["rows"].values()}
    assert len(tall) == 1 and tall.pop() > tv.BOARD_ROW  # the rows share the room evenly
    (_item, _tier, _n, (_x, y, _w, h)), row = filled["tiles"][0], filled["rows"]["A"]
    assert abs((y + h / 2) - (row[1] + row[3] / 2)) < 0.01  # its card in the middle of the taller row

    items = ", ".join(f"Item {n}" for n in range(1, 13))
    src = SimpleNamespace(kind=tv.KIND, settings={"mode": "chat", "pictures": False, "find_online": "off",
                                                  "say_rounds": False, "lists": "Things | " + items})
    api = SimpleNamespace(col=SimpleNamespace(sources=[src]))

    def play():
        return {**tv.TierVoteSource.defaults, **src.settings}

    from PySide6.QtCore import QRect

    from sprigcast.app import card

    monkeypatch.setattr(card, "screen_room", lambda _w=None: QRect(0, 0, 1920, 1040))
    board = tv.BoardWindow(api)
    board.show()
    assert board.most_rows() == 1040 - tv.BOARD_CHROME  # on a small screen the taller rows stop where it fits

    def height():
        for _ in range(3):
            board.refresh()
            app.processEvents()
        return board.rows.height(), board.height()

    tall = height()  # nothing started yet, Chat Votes: already as tall as the list will need
    tv.start_now(play(), 0.0, {"list": "Things"})
    assert height() == tall
    src.settings["mode"] = "mine"
    tv.start_now(play(), 1.0, {"list": "Things"})
    assert height() == tall
    for n in range(1, 12):  # all but the last: the list isn't done
        assert tv.GAME.move(f"Item {n}", "SABCDF"[n % 6])
        assert height() == tall, n
    src.settings["mode"] = "chat"
    tv.start_now(play(), 2.0, {"list": "Things"})
    assert height() == tall
    board.close()
    board.deleteLater()


def test_pond_casts_site_cards_say_how_viewers_cast():
    """(Dew 12-31, a real PC) Critter Catch's cards said "!catch" or "By Rewards", Pond Cast's said nothing."""
    from sprigcast.store import pond_cast as pc

    base = dict(pc.PondCastSource.defaults)
    assert pc.PondCastSource.place_notes["play_youtube"](base) == "!cast"
    picked = {**base, "twitch_reward_id": "r1", "kick_reward_id": "r2"}
    assert pc._plays("twitch", picked) == "!cast"  # by its reward, and by chat too
    assert pc._plays("twitch", {**picked, "twitch_chat_too": False}) == "By Rewards" == pc._plays(
        "kick", {**picked, "twitch_chat_too": False})
    assert pc._plays("youtube", {**picked, "twitch_chat_too": False, "command": "fish"}) == "!fish"
    assert pc._plays("tiktok", {**base, "play_tiktok": False}) == "Off"


def test_pond_casts_hours_read_as_the_computers_clock(monkeypatch):
    """(Petal 12-31) "6 to 19 h" is 6 AM to 7 PM, or 6:00 to 19:00 where clocks run to 24."""
    from PySide6.QtCore import QLocale

    from sprigcast.store import pond_cast as pc

    was = QLocale()
    try:
        QLocale.setDefault(QLocale("en_US"))
        said = dict(pc.hours())
        assert (said[0], said[6], said[12], said[19]) == ("12 AM", "6 AM", "12 PM", "7 PM")
        QLocale.setDefault(QLocale("fr_FR"))
        assert dict(pc.hours())[19] == "19:00"
    finally:
        QLocale.setDefault(was)


def test_letter_race_reads_its_answers_on_a_worker_before_the_first_game(monkeypatch):
    """Maple 2026-12-31: the first game cleaned all 48,000 answers on the window's thread and held it for 329 ms.
    Now a worker reads them ahead, a game waits for the next look, and no answer is cleaned again."""
    import threading

    from sprigcast import letter_words as lw
    from sprigcast.store import letter_race as lr

    settings = dict(lr.LetterRaceSource.defaults)
    api = SimpleNamespace(col=SimpleNamespace(sources=[SimpleNamespace(kind=lr.KIND, settings=settings)]))
    go, read_on, ticks, load = threading.Event(), [], [], lw.load

    def slow():
        read_on.append(threading.current_thread())
        assert go.wait(10)
        return load()

    monkeypatch.setattr(lw, "_LISTS", None)
    monkeypatch.setattr(lw, "load", slow)
    monkeypatch.setattr(lr, "_READING", [])
    monkeypatch.setattr(lr, "tick", lambda *_a: ticks.append(lw.ready()))
    lr.look_now(api)
    lr.look_now(api)
    assert not ticks  # still being read: the window goes on, and no game starts
    go.set()
    lr._READING[0].result(10)
    lr.look_now(api)
    assert ticks == [True] and len(read_on) == 1 and read_on[0] is not threading.main_thread()

    cleaned, plain = [], sg.plain
    monkeypatch.setattr(sg, "plain", lambda text: cleaned.append(text) or plain(text))
    assert "bear" in lw.answers("An animal")
    assert cleaned == ["", "An animal"]  # the streamer's own answers and the category's name, not the 7,600 packed ones


def test_letter_race_answers_are_packed_as_they_are_compared():
    """The game reads the packed words as they are, so each must already be in the form an answer is compared in."""
    from sprigcast import letter_words as lw

    lists = lw.load()
    assert len(lists) == 30
    assert not [w for words in lists.values() for w in words.split("|") if not w or lw.key(w) != w]


@pytest.mark.parametrize("broken", [b"not packed", b"\x1f\x8b\x08\x00\x00\x00\x00\x00\x02\xff"])
def test_letter_race_plays_on_when_its_answers_cannot_be_read(monkeypatch, tmp_path, broken):
    from sprigcast import letter_words as lw

    (tmp_path / "answers.txt.gz").write_bytes(broken)
    monkeypatch.setattr(lw, "FILE", tmp_path / "answers.txt.gz")
    monkeypatch.setattr(lw, "_LISTS", None)
    assert lw.load() == {} and lw.ready() and lw.answers("An animal") is None  # any answer with the letter counts


def test_tier_vote_settings_preview_shows_each_step_close_up():
    """(Petal's review of every plugin, 2026-12-31) The settings' Preview was the whole card at 190 px: nothing on it
    could be read. Each step that has something to show gets that part of the real card, as large as the card."""
    from PySide6.QtWidgets import QApplication

    from sprigcast.store import tier_vote as tv

    _app = QApplication.instance() or QApplication([])
    cls = tv.TierVoteSource
    titles = [title for title, _keys in cls.steps]
    assert set(cls.tab_samples) <= set(titles) and set(cls.tab_samples.values()) == set(tv.CLOSE_UPS)
    assert not set(tv.CLOSE_UPS) & {sid for sid, _l, _p in cls.simulations(dict(cls.defaults))}  # not in the Test menu
    whole = cls.sample(dict(cls.defaults))
    assert (whole.width(), whole.height()) == (tv.W, tv.H)  # the Test menu and the larger preview: the whole card
    ten = "\n".join(f"T{n} | #88aa66" for n in range(10))
    for extra in ({}, {"mode": "mine"}, {"tiers": ten}, {"tiers": ten, "mode": "mine"}):
        settings = {**cls.defaults, **extra}
        view = tv.sample_view(settings.get("mode") == "mine", tv.tiers_of(settings.get("tiers")))
        (top, tall, step), _wide = tv.rows_of(view)
        seen = set()
        for moment in tv.CLOSE_UPS:
            (x, y, w, h), alone = tv.close_part(view, moment)
            assert abs(w / h - tv.CLOSE_SHAPE) < 0.001  # the Preview box's shape: it fills the box
            if moment == "tab:start":  # all of the panel or the tray, with room round it
                bx, by, bw, bh = tv.tray_spots(view)[0] if "tray" in view else tv.PANEL_BOX
                assert alone and x < bx and y < by and x + w > bx + bw and y + h >= by + bh + tv.CLOSE_AIR - 0.01
            elif moment == "tab:tiers":  # every tier
                assert y < top and y + h > top + (len(view["tiers"]) - 1) * step + tall
            else:  # ends after a whole tier, never on a sliver of the next one
                at = (y + h - top) / step
                assert at >= 1 and 0 < top + round(at) * step - (y + h) < step - tall
            near = cls.sample(settings, simulation=moment)
            assert (near.width(), near.height()) == (tv.W, round(tv.W / tv.CLOSE_SHAPE))
            seen.add(near.cacheKey())
        assert len(seen) == len(tv.CLOSE_UPS)
    half = cls.sample(dict(cls.defaults), 0.5, "tab:tiers")
    assert half.width() == tv.W // 2


def test_tier_vote_words_fit_their_chip_in_low_tiers():
    """(Petal 2026-12-31) With ten tiers the chips got lower but their words did not get smaller: "Cookies" touched
    its chip's edge, top and bottom. A low chip takes its tier's height first, then its words follow it."""
    from PySide6.QtGui import QImage, QPainter
    from PySide6.QtWidgets import QApplication

    from sprigcast.store import tier_vote as tv

    _app = QApplication.instance() or QApplication([])
    canvas = QImage(8, 8, QImage.Format.Format_ARGB32_Premultiplied)
    p = QPainter(canvas)
    pen = tv.sg.Pen(p, dict(tv.TierVoteSource.defaults))
    try:
        for many in range(2, 11):
            for own in (False, True):
                (_top, tall, _step), wide = tv.rows_of({"mine": own, "tray": ["x"], "tiers": [("T", "#fff")] * many})
                for items in (["Spaghetti"], ["Spaghetti", "Jalapeño Poppers", "Egg", "Gummy Frogs", "Yogurt"]):
                    for _words, size, _x, y, _w, h in tv.layout(pen, items, wide - 20, tall):
                        assert size <= h * tv.CHIP_WORDS + 0.01, (many, own, size, h)
                        assert y >= 0 and y + h <= tall + 0.01
        (_top, tall, _step), wide = tv.rows_of({"tiers": [("T", "#fff")] * 6})
        assert tv.layout(pen, ["Cookies"], wide - 20, tall)[0][1] == 24  # six tiers: as before
    finally:
        p.end()


def test_a_games_chat_line_carries_its_own_name_in_the_log(monkeypatch):
    """(Dew, 01-01: a Pond Cast catch told in chat only was logged as "(chat game)", so it read as never said)"""
    from sprigcast.core import showing, workers
    from sprigcast.store import pond_cast as pc

    sent = []
    monkeypatch.setattr(workers, "run", lambda fn, text, places, as_bot, what, who, name="": sent.append((text, places, what, who)))
    feed = Feed()
    _fresh(pc, monkeypatch, feed)
    monkeypatch.setattr(pc, "POND", pc.pg.Pond(random.Random(5)))
    settings = {**pc.PondCastSource.defaults, showing.KEY: showing.CHAT, "only_live": False, "fights": False}
    assert pc.paid_cast("twitch:1", "Ivy", "twitch", 0.0, settings, "test") == 1
    for second in range(30):
        pc.tick(settings, float(second))
    caught = [s for s in sent if s[0].startswith(("Ivy caught", "Ivy fished up"))]
    assert len(caught) == 1 and caught[0][1:] == (("twitch",), "chat game", "pond_cast")


def test_tier_board_opened_from_plugins_comes_back_to_plugins(monkeypatch):
    """(Dew, build 18, row E24) Tier Vote > Open on its card closed the Plugins window first, so the board's Done
    landed on Live. The board works over a pop-up, so it opens over Plugins: Done goes back there, and closing
    Plugins leaves the board open on its own."""
    from types import SimpleNamespace

    from PySide6.QtCore import QTimer
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QDialog

    from sprigcast.app import plugins_window
    from sprigcast.app.modal import modal
    from sprigcast.store import tier_vote as tv

    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(tv, "GAME", tv.Game())
    monkeypatch.setitem(tv._TOOL, "window", None)
    api = SimpleNamespace(col=SimpleNamespace(sources=[]))
    plugins = QDialog()  # stands in for the Plugins window, up as it really is
    closed, seen = [], {}
    host = SimpleNamespace(window_=SimpleNamespace(api=api), _after=[], accept=lambda: closed.append(True))

    def inside():
        plugins_window.PluginsWindow._run_after(host, tv.open_board)
        board = tv._TOOL["window"]
        QTest.qWait(30)
        seen.update(board=board, closed=list(closed), waiting=list(host._after), shown=board.isVisible(),
                    over=board.parentWidget() is plugins)
        board.close()  # Done
        QTest.qWait(30)
        seen["back"] = plugins.isVisible() and QApplication.activeModalWidget() is plugins
        tv.open_board(api)  # open again, then Plugins closes
        QTest.qWait(30)
        plugins.accept()

    QTimer.singleShot(0, inside)
    QTimer.singleShot(5000, plugins, plugins.reject)  # (never hangs the run)
    modal(plugins)
    app.processEvents()
    assert seen["shown"] and seen["over"] and not seen["closed"] and not seen["waiting"]  # Plugins stayed open
    assert seen["back"]  # Done: back in Plugins
    board = seen["board"]
    assert board.isVisible() and board.parentWidget() is None  # Plugins closed: the board is a window of its own
    board.close()
    board.deleteLater()

    # a tool that doesn't say so still opens once Plugins has closed (the Filter Gallery needs the main window)
    ran = []
    plugins_window.PluginsWindow._run_after(host, lambda _api: ran.append(1))
    assert closed and not ran and len(host._after) == 1
