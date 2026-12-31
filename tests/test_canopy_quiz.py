"""Canopy Quiz: answer checking, the questions stock, the game's rules, chat, Leaves and the board."""

from __future__ import annotations

import random
import urllib.parse
from types import SimpleNamespace

import pytest

from sprigcast import canopy_quiz as cq

SETTINGS = {"answer_s": 20, "fair_start_s": 3, "youtube_extra_s": 3, "reveal_s": 8, "pick_s": 12, "auto_pick": True,
            "wrong_cost": "half", "speed_bonus": True, "category_vote": False}


# Answers ---------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("guess,answer", [
    ("what is Mars", "Mars"), ("who is the beatles", "The Beatles"), ("MARS!", "Mars"), ("mercury", "Mercury (planet)"),
    ("burma", "Myanmar / Burma"), ("leonardo da vinci", "Leonardo da Vinci"), ("leonardo davinci", "Leonardo da Vinci"),
    ("leonrado da vinci", "Leonardo da Vinci"), ("seven", "7"), ("pokemon", "Pokémon"), ("salt and pepper", "Salt & Pepper"),
    ("wolves", "Wolf"), ("its jupiter", "Jupiter"), ("au", "Au"), ("rommel", "Erwin Rommel"),
    ("usa", "The United States of America"), ("ww2", "World War II")])
def test_right_answers_count_through_small_slips(guess, answer):
    assert cq.is_right(guess, cq.answers_of(answer)), (guess, answer)


@pytest.mark.parametrize("guess,answer", [("mars", "Venus"), ("ag", "Au"), ("8", "7"), ("1945", "1944"),
                                          ("cat", "Car"), ("", "Mars"), ("the", "The Who")])
def test_wrong_answers_stay_wrong(guess, answer):
    assert not cq.is_right(guess, cq.answers_of(answer))


def test_talk_and_commands_are_not_answers():
    for line in ("!quiz score", "@Moss hi", "x" * 70, "this is a very long line with far too many words in it", "?!"):
        assert cq.answer_of(line) == "", line
    assert cq.answer_of(" Mars ") == "Mars"


# The questions ---------------------------------------------------------------------------------------------------

def _item(q, a, difficulty="easy", kind="multiple", category="Science & Nature"):
    enc = lambda s: urllib.parse.quote(s, safe="")
    return {"type": kind, "difficulty": difficulty, "category": enc(category), "question": enc(q),
            "correct_answer": enc(a), "incorrect_answers": [enc("x")] * 3}


def test_only_questions_that_suit_a_typed_answer_are_kept():
    assert cq.clue_from_opentdb(_item("What is the capital of France?", "Paris")).answer == "Paris"
    assert cq.clue_from_opentdb(_item("Which of the following is a fish?", "Cod")) is None
    assert cq.clue_from_opentdb(_item("Which of these is NOT a planet?", "Moon")) is None
    assert cq.clue_from_opentdb(_item("Mars is red.", "True", kind="boolean")) is None
    assert cq.clue_from_opentdb(_item("Name it.", "A very long answer that nobody would ever type in a chat")) is None


def _fake_site(per_call=30):
    calls = []

    def get(url):
        calls.append(url)
        if "api_token" in url:
            return {"response_code": 0, "token": "tok"}
        cat = int(urllib.parse.parse_qs(urllib.parse.urlparse(url).query)["category"][0])
        levels = ("easy", "medium", "hard")
        return {"response_code": 0, "results": [_item(f"Question {cat}-{i}?", f"Answer {i}", levels[i % 3])
                                                for i in range(per_call)]}
    return get, calls


def test_the_stock_fills_one_call_at_a_time_five_seconds_apart(tmp_path):
    saved = {}
    get, calls = _fake_site()
    stock = cq.Stock(tmp_path / "q.json", lambda p: saved.get(p, {}), lambda p, d: saved.__setitem__(p, d), get)
    assert stock.step(now=1000.0) and calls[-1].endswith("command=request")
    assert not stock.step(now=1002.0)  # too soon: the site asks for 5 s between calls
    assert stock.step(now=1006.0) and "category=" in calls[-1] and "token=tok" in calls[-1]
    t = 1006.0
    for _ in range(30):
        t += 6.0
        stock.step(now=t)
    assert stock.ready_count() >= 12
    again = cq.Stock(tmp_path / "q.json", lambda p: saved.get(p, {}), lambda p, d: None, get)  # kept on disk
    assert again.ready_count() == stock.ready_count() and again.token == "tok"


def test_a_board_runs_easy_to_hard_and_never_repeats_a_played_clue(tmp_path):
    get, _ = _fake_site()
    stock = cq.Stock(None, get=get)
    t = 0.0
    for _ in range(14):
        t += 6.0
        stock.step(now=t)
    board, cats = stock.deal(6, random.Random(1))
    assert board is not None and len(board.columns) == 6 and len(set(cats)) == 6
    order = {"easy": 0, "medium": 1, "hard": 2}
    for column in board.columns:
        levels = [order[c.difficulty] for c in column.clues]
        assert levels == sorted(levels) and len(column.clues) == cq.ROWS
    clue = board.columns[0].clues[0]
    stock.mark_played(clue)
    assert all(c.id != clue.id for rows in stock.clues.values() for c in rows) and clue.id in stock.played
    two, _ = stock.deal(6, random.Random(2), round_no=2, skip=set(cats))
    assert two is None or not set(c.name for c in two.columns) & set(c.name for c in board.columns)


def test_an_empty_token_gets_a_new_one_and_offline_is_told():
    def gone(url):
        if "api_token" in url:
            return {"response_code": 0, "token": "t2"}
        return {"response_code": 4, "results": []}
    stock = cq.Stock(None, get=gone)
    stock.token, stock.token_at = "old", 0.0
    stock.step(cats=[9], now=100.0)
    assert stock.token == ""  # every question seen with that token: a new one next call

    def offline(url):
        raise OSError("no network")
    stock = cq.Stock(None, get=offline)
    stock.step(now=100.0)
    assert stock.error == "offline"


# The game --------------------------------------------------------------------------------------------------------

def _board(round_no=1, columns=3):
    cols = [cq.Column(f"Cat {c}", [cq.Clue(f"Clue {c}{r}?", f"Answer{c}{r}", f"Cat {c}") for r in range(5)])
            for c in range(columns)]
    return cq.Board(round_no, cols)


def _open(game, now=0.0, tile=(0, 0)):
    assert game.open_tile(*tile, now, SETTINGS)
    game.tick(game.open_at, SETTINGS)
    assert game.state == "open"
    return game.open_at


def test_everyone_scores_and_the_first_three_on_each_platform_get_a_bonus():
    game = cq.Game(random.Random(1))
    game.start([_board()], 0.0)
    at = _open(game)
    answer = game.clue.answer
    for i, (place, name) in enumerate([("twitch", "A"), ("twitch", "B"), ("youtube", "C"), ("twitch", "D"),
                                       ("twitch", "E"), ("kick", "F")]):
        assert game.answer(f"{place}:{name}", name, place, answer, at + i, SETTINGS)
    game.answer("kick:G", "G", "kick", "nope", at + 7, SETTINGS)
    game.tick(game.close_time("youtube", SETTINGS), SETTINGS)
    scores = {p.name: p.score for p in game.players.values()}
    assert scores == {"A": 120, "B": 110, "C": 120, "D": 105, "E": 100, "F": 120, "G": -50}
    assert game.state == "reveal" and game.picker == "twitch:A"


def test_only_the_first_answer_counts_and_none_before_the_green_bar():
    game = cq.Game(random.Random(1))
    game.start([_board()], 0.0)
    assert game.open_tile(0, 0, 0.0, SETTINGS)
    assert game.answer("twitch:A", "A", "twitch", game.clue.answer, 1.0, SETTINGS) is None  # still reading
    game.tick(game.open_at, SETTINGS)
    at = game.open_at
    assert game.answer("twitch:A", "A", "twitch", "wrong", at, SETTINGS)
    assert game.answer("twitch:A", "A", "twitch", game.clue.answer, at + 1, SETTINGS) is None
    late = game.close_at + 1
    assert game.answer("twitch:B", "B", "twitch", game.clue.answer, late, SETTINGS) is None  # Twitch is closed
    assert game.answer("youtube:C", "C", "youtube", game.clue.answer, late, SETTINGS)  # YouTube's chat is later


@pytest.mark.parametrize("cost,points", [("half", -50), ("full", -100), ("none", 0)])
def test_a_wrong_answer_costs_what_the_streamer_picked(cost, points):
    settings = {**SETTINGS, "wrong_cost": cost}
    game = cq.Game(random.Random(1))
    game.start([_board()], 0.0)
    game.open_tile(0, 0, 0.0, settings)
    game.tick(game.open_at, settings)
    game.answer("kick:A", "A", "kick", "nope", game.open_at, settings)
    game.reveal(game.close_at, settings)
    assert game.players["kick:A"].score == points


def test_the_host_can_count_an_answer_right_after_all():
    game = cq.Game(random.Random(1))
    game.start([_board()], 0.0)
    at = _open(game)
    game.answer("twitch:A", "A", "twitch", "Answer 00 the first", at, SETTINGS)
    game.answer("kick:B", "B", "kick", "answer 00 the first", at + 1, SETTINGS)
    game.reveal(game.close_time("youtube", SETTINGS), SETTINGS)
    assert game.players["twitch:A"].score == -50
    assert game.rule("Answer 00 the first", True, SETTINGS) == 2
    assert game.players["twitch:A"].score == 120 and game.players["kick:B"].score == 120
    game.after_reveal(game.next_at, SETTINGS)  # back on the board: the last clue can still be ruled on
    assert game.rule("answer 00 the first", False, SETTINGS) == 2 and game.players["kick:B"].score == -50


def test_the_picker_names_a_tile_and_sprigcast_picks_when_they_dont():
    game = cq.Game(random.Random(1))
    game.start([_board()], 0.0)
    at = _open(game)
    game.answer("twitch:A", "A", "twitch", game.clue.answer, at, SETTINGS)
    game.reveal(at + 30, SETTINGS)
    game.after_reveal(game.next_at, SETTINGS)
    assert game.state == "board" and game.picker == "twitch:A"
    assert not game.pick("kick:B", ["cat", "2", "300"], game.next_at, SETTINGS)  # only the picker picks
    assert game.pick("twitch:A", ["cat", "2", "300"], game.next_at, SETTINGS)
    assert game.tile == (2, 2)
    game.skip(game.next_at, SETTINGS)
    assert game.state == "board"
    game.tick(game.pick_until, SETTINGS)
    assert game.state == "reading"  # nobody picked in time: SprigCast did


def test_find_tile_reads_numbers_names_and_values():
    board = _board(columns=3)
    board.columns[1].name = "Science & Nature"
    assert cq.find_tile(board, ["science", "300"]) == (1, 2)
    assert cq.find_tile(board, ["2"]) == (1, 0)
    assert cq.find_tile(board, ["3", "500"]) == (2, 4)
    assert cq.find_tile(board, ["3", "600"]) is None and cq.find_tile(board, ["zebra"]) is None


def test_two_rounds_then_the_end_with_leaves_that_never_go_below_zero():
    game = cq.Game(random.Random(1))
    game.start([_board(1, 3), _board(2, 3)], 0.0, settings={"golden_acorns": False})
    now, events = 0.0, []
    for _ in range(4000):
        now += 1.0
        if game.state == "open" and game.clue and "kick:Z" not in game.answers:
            game.answer("twitch:A", "A", "twitch", game.clue.answer, now, SETTINGS)
            game.answer("kick:Z", "Z", "kick", "nope", now, SETTINGS)
        events += game.tick(now, SETTINGS)
        if game.state == "over":
            break
    kinds = [e["kind"] for e in events]
    assert "between" in kinds and "round" in kinds and kinds[-1] == "over"
    results = events[-1]["results"]
    assert results[0]["name"] == "A" and results[0]["score"] == 15 * 1.2 * (300 + 600)
    paid = dict((r["name"], n) for r, n in cq.leaves_for(results))
    assert paid["A"] == results[0]["score"] // 10 + 50 and "Z" not in paid


def test_pause_stops_the_clock():
    game = cq.Game(random.Random(1))
    game.start([_board()], 0.0)
    game.open_tile(0, 0, 0.0, SETTINGS)
    opens = game.open_at
    game.pause(1.0)
    assert game.tick(opens + 100, SETTINGS) == [] and game.state == "reading"
    game.resume(31.0)
    assert game.open_at == opens + 30


# The plugin: chat, Leaves, the board -----------------------------------------------------------------------------

@pytest.fixture()
def plugin(monkeypatch):
    from sprigcast.store import canopy_quiz as plugin

    said, given = [], []
    get, _ = _fake_site()
    stock = cq.Stock(None, get=get)
    t = 0.0
    for _ in range(30):
        t += 6.0
        stock.step(now=t)
    monkeypatch.setattr(plugin, "_say", lambda text, settings, places=None: said.append(text))
    monkeypatch.setattr(plugin, "_reward", lambda key, name, leaves, settings: given.append((key, leaves)) or leaves)
    monkeypatch.setattr(plugin, "STOCK", stock)
    monkeypatch.setattr(plugin, "_top_up", lambda now: None)
    monkeypatch.setattr(plugin, "GAME", cq.Game(random.Random(4)))
    monkeypatch.setattr(plugin, "_STATE", {"seen": None, "version": -1, "settings": {}, "loading": False,
                                           "fetching": False})
    monkeypatch.setitem(plugin.CanopyQuizSource.defaults, "category_vote", False)  # its own tests below
    plugin.said, plugin.given = said, given
    return plugin


def _line(text, platform="twitch", user="Fern", uid="1", at=10.0, badges=()):
    return SimpleNamespace(at=at, message=SimpleNamespace(text=text, platform=platform, user=user, user_id=uid,
                                                          notice=False, ignored="", badges=badges))


def test_a_moderator_starts_a_game_and_chat_plays_it_on_every_platform(plugin, monkeypatch):
    settings = dict(plugin.CanopyQuizSource.defaults)
    feed = SimpleNamespace(version=1, snapshot=lambda: (1, [_line("hi", at=1.0)]))
    monkeypatch.setattr(plugin, "FEED", feed)
    plugin.tick(settings, 1.0)  # the first look only marks where chat is
    feed.version, feed.snapshot = 2, lambda: (2, [_line("!quiz start", at=2.0, badges=("moderator",))])
    plugin.tick(settings, 2.0)
    game = plugin.GAME
    assert game.state == "board" and "Canopy Quiz is starting" in plugin.said[-1]
    plugin.tick(settings, 6.0)  # nobody to pick yet: SprigCast does
    assert game.state == "reading" and game.clue.id in plugin.STOCK.played
    plugin.tick(settings, game.open_at)
    assert game.state == "open" and "is open: answer in chat" in plugin.said[-1]
    answer, at = game.clue.answer, game.open_at
    lines = [_line(answer, at=at + 1), _line(answer.lower(), "youtube", "Ivy", "2", at=at + 2),
             _line("no idea", "kick", "Moss", "3", at=at + 3)]
    feed.version, feed.snapshot = 3, lambda: (3, lines)
    plugin.tick(settings, at + 4)
    assert set(game.answers) == {"twitch:1", "youtube:2", "kick:3"}
    plugin.tick(settings, game.close_time("youtube", settings))
    assert game.state == "reveal" and plugin.said[-1] == f"Time! It was {answer}. 2 got it. First: Fern, Ivy. Not this time: Moss."
    plugin.end_game(settings, game.next_at)
    assert game.state == "over" and dict(plugin.given) == {"twitch:1": 12 + 50, "youtube:2": 12 + 30}
    assert "Canopy Quiz is over! 1. Fern 120" in plugin.said[-1]


def test_too_few_questions_waits_until_they_are_in(plugin):
    plugin.STOCK.clues.clear()
    settings = dict(plugin.CanopyQuizSource.defaults)
    plugin.start_game(settings, 0.0)
    assert plugin._STATE["loading"] and plugin.view(0.0)["state"] == "loading"
    assert "0 of 12" in plugin.view(0.0)["loading"]


def test_the_board_paints_each_moment():
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from sprigcast.store import canopy_quiz as plugin

    settings = dict(plugin.CanopyQuizSource.defaults)
    for view in (plugin.sample_view(), plugin.sample_clue(), plugin.sample_reveal(), {"state": "stopped", "top": []}):
        assert plugin.paint(view, settings, 0.5).width() == plugin.W // 2


# Step 2: the look and the sounds ---------------------------------------------------------------------------------

def test_each_moment_cues_its_own_sound_once():
    game = cq.Game(random.Random(1))
    game.start([_board()], 0.0)
    game.open_tile(0, 0, 0.0, SETTINGS)
    game.tick(game.open_at, SETTINGS)
    for t in range(1, 6):
        game.tick(game.close_at - 5 + t - 0.5, SETTINGS)
    game.tick(game.close_time("youtube", SETTINGS), SETTINGS)
    names = [n for _seq, n in game.cues]
    assert names[:2] == ["pick", "open"] and names.count("tick") == 5 and names[-1] == "nobody"
    assert [s for s, _n in game.cues] == sorted(s for s, _n in game.cues)


def test_the_sounds_are_made_here_and_are_short():
    from sprigcast import canopy_quiz_sound as cqs

    for name in cqs.NAMES:
        sound = cqs.make(name)
        assert sound.dtype.name == "float32" and sound.shape[1] == 2 and 0 < len(sound) <= 2.1 * 48_000
        assert 0.05 < float(abs(sound).max()) <= 0.61


def test_the_leaf_plays_each_new_moment_at_its_own_volume(monkeypatch):
    from sprigcast import canopy_quiz_sound as cqs
    from sprigcast.store import canopy_quiz as plugin

    game = cq.Game(random.Random(1))
    monkeypatch.setattr(plugin, "GAME", game)
    monkeypatch.setattr(cqs, "sfx", lambda name: cqs.make(name))
    leaf = plugin.CanopyQuizSource("q", {"sound_open": 0, "sound_level": 100})
    assert not leaf.read_block(480).any()  # nothing yet
    game.cue("pick")
    assert abs(leaf.read_block(480)).max() > 0
    leaf._playing = []
    game.cue("open")  # turned down to 0: not played
    assert not leaf.read_block(480).any()


def test_a_clue_grows_out_of_its_tile_then_the_answer_pops_and_names_slide_in(monkeypatch):
    from sprigcast.store import canopy_quiz as plugin

    game = cq.Game(random.Random(1))
    monkeypatch.setattr(plugin, "GAME", game)
    monkeypatch.setitem(plugin._STATE, "loading", False)
    game.start([_board()], 0.0)
    game.open_tile(1, 2, 10.0, SETTINGS)
    assert plugin.view(10.0)["clue"]["grow"] == 0 and plugin.view(10.0)["clue"]["tile"] == (1, 2)
    assert "grow" not in plugin.view(10.0 + plugin.GROW_S + 0.01)["clue"]  # grown: the clue shows
    game.tick(game.open_at, SETTINGS)
    for i, name in enumerate("ABC"):
        game.answer(f"twitch:{name}", name, "twitch", game.clue.answer, game.open_at + i, SETTINGS)
    game.reveal(50.0, SETTINGS)
    clue = plugin.view(50.0)["clue"]
    assert clue["pop"] == 0 and clue["shown"] == 1
    assert "pop" not in plugin.view(51.0)["clue"] and "shown" not in plugin.view(51.5)["clue"]
    assert {name: gain for name, _s, _p, gain in plugin.view(51.0)["top"]} == {"A": 360, "B": 330, "C": 315}
    assert all(gain == 0 for *_x, gain in plugin.view(50.0 + plugin.GAIN_S + 1)["top"])


def test_a_line_typed_just_after_the_green_bar_counts(plugin, monkeypatch):
    settings = dict(plugin.CanopyQuizSource.defaults)
    feed = SimpleNamespace(version=1, snapshot=lambda: (1, []))
    monkeypatch.setattr(plugin, "FEED", feed)
    plugin.tick(settings, 1.0)
    plugin.start_game(settings, 1.0)
    plugin.open_clue(settings, 2.0)
    game = plugin.GAME
    at = game.open_at + 0.4  # the bar showed, and the next look at chat comes before the game's clock moves
    feed.version, feed.snapshot = 2, lambda: (2, [_line(game.clue.answer, at=at)])
    plugin.tick(settings, at + 0.5)
    assert "twitch:1" in game.answers and game.answers["twitch:1"].right


# Step 3: host controls ---------------------------------------------------------------------------------------------

def test_the_host_sees_every_different_answer_and_can_undo_a_ruling():
    game = cq.Game(random.Random(1))
    game.start([_board()], 0.0)
    at = _open(game)
    for i, (key, text) in enumerate([("twitch:A", "mars"), ("kick:B", "Mars"), ("youtube:C", "venus"),
                                     ("twitch:D", game.clue.answer)]):
        game.answer(key, key[-1], key.split(":")[0], text, at + i, SETTINGS)
    tally = game.tally()
    assert [(r["answer"], r["count"], r["right"]) for r in tally] == [("mars", 2, False), ("Answer00", 1, True),
                                                                     ("venus", 1, False)]
    game.reveal(game.close_time("youtube", SETTINGS), SETTINGS)
    assert game.rule("mars", True, SETTINGS) == 2 and game.players["kick:B"].score > 0
    assert game.undo(SETTINGS) == 2 and game.players["kick:B"].score == -50
    assert game.undo(SETTINGS) == 0  # nothing left to undo


def test_moderators_rule_in_chat_and_viewers_cannot(plugin):
    settings = dict(plugin.CanopyQuizSource.defaults)
    game = plugin.GAME
    plugin.start_game(settings, 0.0)
    game.open_tile(0, 0, 0.0, settings)
    game.tick(game.open_at, settings)
    game.answer("twitch:1", "Fern", "twitch", "zzqx", game.open_at, settings)
    assert plugin.command("!quiz right zzqx", "Ivy", "twitch:2", "twitch", False, settings, 1.0) is None or \
        not game.answers["twitch:1"].right
    assert plugin.command("!quiz right zzqx", "Moss", "twitch:3", "twitch", True, settings, 1.0) == "right"
    assert game.answers["twitch:1"].right and 'counted "zzqx" right: 1 answer changed.' in plugin.said[-1]
    plugin.command("!quiz undo", "Moss", "twitch:3", "twitch", True, settings, 1.0)
    assert not game.answers["twitch:1"].right


def test_autopilot_starts_the_next_game_while_live(plugin, monkeypatch):
    settings = {**plugin.CanopyQuizSource.defaults, "autopilot": True, "autopilot_gap_s": 60}
    monkeypatch.setattr(plugin, "FEED", SimpleNamespace(version=0, snapshot=lambda: (0, [])))
    monkeypatch.setattr(plugin, "_live", lambda: False)
    plugin.tick(settings, 0.0)
    assert plugin.GAME.state == "stopped"  # not live: it waits
    monkeypatch.setattr(plugin, "_live", lambda: True)
    plugin.tick(settings, 1.0)
    assert plugin.GAME.state == "board"
    plugin.end_game(settings, 10.0)
    plugin.tick(settings, 30.0)
    assert plugin.GAME.state == "over"
    plugin.tick(settings, 71.0)
    assert plugin.GAME.state == "board"


def test_the_host_window_shows_the_board_the_answer_and_chats_answers(plugin, monkeypatch):
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    settings = dict(plugin.CanopyQuizSource.defaults)
    monkeypatch.setattr(plugin, "_host_settings", lambda api: settings)
    plugin.start_game(settings, 0.0)
    window = plugin.HostWindow(None)
    assert window.b_end.isEnabled() and not window.b_start.isEnabled()
    window._open(0, 0)
    game = plugin.GAME
    assert game.state == "reading" and window.answer.text() == game.clue.answer
    game.tick(game.open_at, settings)
    game.answer("twitch:1", "Fern", "twitch", "zzqx", game.open_at, settings)
    window.refresh()
    window._rule("zzqx", True)
    assert game.answers["twitch:1"].right and window.b_undo.isEnabled()
    window.close()


def test_the_host_can_open_answers_before_the_reading_time_is_up(plugin):
    settings = dict(plugin.CanopyQuizSource.defaults)
    game = plugin.GAME
    plugin.start_game(settings, 0.0)
    game.open_tile(0, 0, 0.0, settings)
    length = game.close_at - game.open_at
    plugin.open_now(settings, 1.0)
    assert game.state == "open" and game.open_at == 1.0 and game.close_at - game.open_at == length
    assert "is open: answer in chat" in plugin.said[-1]



# Step 4: Golden Acorn, Final Bloom and the tiebreaker -----------------------------------------------------------

def _spare(n):
    return cq.Clue(f"Spare {n}?", f"Spare{n}", "Spare", "hard")


def test_a_golden_acorn_is_hidden_one_in_round_one_and_two_in_round_two():
    game = cq.Game(random.Random(3))
    game.start([_board(1), _board(2)], 0.0)
    assert len(game.boards[0].acorns) == 1 and len(game.boards[1].acorns) == 2
    assert all(r >= 1 for b in game.boards for _c, r in b.acorns)  # never on the top row
    off = cq.Game(random.Random(3))
    off.start([_board(1)], 0.0, settings={"golden_acorns": False})
    assert not off.boards[0].acorns


def test_the_picker_wagers_on_a_golden_acorn_and_plays_it_alone():
    game = cq.Game(random.Random(3))
    game.start([_board()], 0.0)
    game.players["twitch:A"] = cq.Player("twitch:A", "A", "twitch", score=300)
    game.picker = "twitch:A"
    spot = next(iter(game.board.acorns))
    assert game.open_tile(*spot, 0.0, SETTINGS) and game.state == "wager" and game.special == "acorn"
    assert game.most_wager("twitch:A") == 500  # up to the board's top value with fewer points
    assert game.wager("kick:B", 100, 1.0, SETTINGS) is None  # only the picker
    assert game.wager("twitch:A", 9999, 1.0, SETTINGS) == 500 and game.state == "reading"
    game.tick(game.open_at, SETTINGS)
    assert game.answer("kick:B", "B", "kick", game.clue.answer, game.open_at, SETTINGS) is None
    assert game.answer("twitch:A", "A", "twitch", game.clue.answer, game.open_at + 1, SETTINGS)
    event = game.reveal(game.close_time("youtube", SETTINGS), SETTINGS)
    assert game.players["twitch:A"].score == 800 and event["special"] == "acorn" and event["wager"] == 500


def test_a_golden_acorn_with_no_wager_plays_for_the_tiles_value():
    game = cq.Game(random.Random(3))
    game.start([_board()], 0.0)
    game.players["twitch:A"] = cq.Player("twitch:A", "A", "twitch", score=1000)
    game.picker = "twitch:A"
    spot = next(iter(game.board.acorns))
    game.open_tile(*spot, 0.0, SETTINGS)
    events = game.tick(game.wager_until, SETTINGS)
    assert events == [{"kind": "wagers_in"}] and game.wagers["twitch:A"] == game.board.values[spot[1]]
    game.tick(game.open_at, SETTINGS)
    game.answer("twitch:A", "A", "twitch", "nope", game.open_at, SETTINGS)
    game.reveal(game.close_time("youtube", SETTINGS), SETTINGS)
    assert game.players["twitch:A"].score == 1000 - game.board.values[spot[1]]


def _last_round_done(game):
    for column in game.board.columns:
        column.used = set(range(len(column.clues)))


def test_final_bloom_lets_everyone_with_points_wager_then_answer_once():
    game = cq.Game(random.Random(3))
    game.start([_board()], 0.0, _spare(1), None, {"golden_acorns": False})
    game.players = {"twitch:A": cq.Player("twitch:A", "A", "twitch", score=1000),
                    "kick:B": cq.Player("kick:B", "B", "kick", score=400),
                    "youtube:C": cq.Player("youtube:C", "C", "youtube", score=0)}
    _last_round_done(game)
    events = game.end_round(10.0, SETTINGS)
    assert events[0]["kind"] == "final" and game.state == "wager" and game.finalists == ["twitch:A", "kick:B"]
    assert game.wager("youtube:C", 100, 11.0, SETTINGS) is None  # no points, no Final Bloom
    assert game.wager("twitch:A", 600, 11.0, SETTINGS) == 600 and game.state == "wager"
    assert game.wager("kick:B", 9999, 12.0, SETTINGS) == 400 and game.state == "reading"  # all in: the clue shows
    game.tick(game.open_at, SETTINGS)
    game.answer("twitch:A", "A", "twitch", "wrong", game.open_at, SETTINGS)
    game.answer("kick:B", "B", "kick", game.clue.answer, game.open_at + 1, SETTINGS)
    game.reveal(game.close_time("youtube", SETTINGS), SETTINGS)
    assert game.players["twitch:A"].score == 400 and game.players["kick:B"].score == 800
    events = game.after_reveal(game.next_at, SETTINGS)
    assert events[-1]["kind"] == "over" and events[-1]["results"][0]["name"] == "B"


def test_a_finalist_who_says_nothing_loses_their_wager():
    game = cq.Game(random.Random(3))
    game.start([_board()], 0.0, _spare(1), None, {"golden_acorns": False})
    game.players = {"twitch:A": cq.Player("twitch:A", "A", "twitch", score=500)}
    _last_round_done(game)
    game.end_round(0.0, SETTINGS)
    game.wager("twitch:A", 500, 1.0, SETTINGS)
    game.tick(game.open_at, SETTINGS)
    game.reveal(game.close_time("youtube", SETTINGS), SETTINGS)
    assert game.players["twitch:A"].score == 0


def test_a_tie_at_the_top_goes_to_sudden_death():
    game = cq.Game(random.Random(3))
    game.start([_board()], 0.0, None, _spare(2), {"golden_acorns": False})
    game.players = {"twitch:A": cq.Player("twitch:A", "A", "twitch", score=700),
                    "kick:B": cq.Player("kick:B", "B", "kick", score=700),
                    "youtube:C": cq.Player("youtube:C", "C", "youtube", score=100)}
    _last_round_done(game)
    events = game.end_round(0.0, SETTINGS)  # no Final Bloom clue: straight to the tie
    assert events[0] == {"kind": "tie", "names": ["A", "B"]} and game.special == "tie"
    game.tick(game.open_at, SETTINGS)
    assert game.answer("youtube:C", "C", "youtube", game.clue.answer, game.open_at, SETTINGS) is None
    game.answer("kick:B", "B", "kick", game.clue.answer, game.open_at + 1, SETTINGS)
    event = game.tick(game.open_at + 2, SETTINGS)[0]  # the first right answer ends it at once
    assert event["kind"] == "reveal" and event["special"] == "tie" and game.players["kick:B"].score == 700
    over = game.after_reveal(game.next_at, SETTINGS)[-1]
    assert [r["name"] for r in over["results"]][:2] == ["B", "A"]


def test_chat_wagers_and_hears_about_the_specials(plugin):
    settings = dict(plugin.CanopyQuizSource.defaults)
    plugin.start_game(settings, 0.0)
    game = plugin.GAME
    assert game.final_clue is not None and game.tie_clue is not None  # dealt from categories off the boards
    on_board = {clue.id for b in game.boards for c in b.columns for clue in c.clues}
    assert game.final_clue.id not in on_board and game.tie_clue.id not in on_board
    game.players["twitch:1"] = cq.Player("twitch:1", "Fern", "twitch", score=200)
    game.picker = "twitch:1"
    spot = next(iter(game.board.acorns))
    plugin.open_clue(settings, 1.0, *spot)
    assert "Golden Acorn! Fern, you play this one alone" in plugin.said[-1]
    assert plugin.command("!quiz wager all", "Fern", "twitch:1", "twitch", False, settings, 2.0) == "wager"
    assert game.wagers["twitch:1"] == game.board.values[-1] and plugin.said[-1].startswith("Fern wagers")
    view = plugin.view(2.0)
    assert view["clue"]["special"] == "Golden Acorn" and view["clue"]["value"] == game.board.values[-1]


def test_the_specials_paint():
    from PySide6.QtWidgets import QApplication

    from sprigcast.store import canopy_quiz as plugin

    QApplication.instance() or QApplication([])
    settings = dict(plugin.CanopyQuizSource.defaults)
    base = plugin.sample_view()
    for wager in ({"kind": "acorn", "category": "History", "secs": "12", "name": "Fern", "most": 1000, "count": 0,
                   "of": 0},
                  {"kind": "final", "category": "Geography", "secs": "25", "name": "", "most": 0, "count": 2,
                   "of": 3}):
        image = plugin.paint({**base, "state": "wager", "wager": wager}, settings, 0.5)
        assert image is not None


# Step 5: Contestants and Platform Teams --------------------------------------------------------------------------

CONTEST = {**SETTINGS, "mode": "contestants", "contestants": 3, "join_s": 30, "buzz_s": 10, "contest_answer_s": 10,
           "golden_acorns": False, "play_along": True}


def _seated(joiners=("twitch:1", "youtube:2", "kick:3")):
    game = cq.Game(random.Random(2))
    game.start([_board()], 0.0, settings=CONTEST)
    assert game.state == "joining"
    for key in joiners:
        game.join(key, key.split(":")[0].title() + key[-1], key.split(":")[0])
    events = game.tick(30.0, CONTEST)
    assert events[0]["kind"] == "seated" and game.state == "board"
    return game


def test_contestants_join_then_three_are_seated_at_random_and_talkers_fill_empty_seats():
    game = cq.Game(random.Random(2))
    game.start([_board()], 0.0, settings=CONTEST)
    for i in range(6):
        game.join(f"twitch:{i}", f"P{i}", "twitch")
    game.hear("kick:9", "Talker", "kick")
    game.tick(30.0, CONTEST)
    assert len(game.contestants) == 3 and set(game.contestants) <= {f"twitch:{i}" for i in range(6)}
    assert set(game.players) == set(game.contestants) and game.picker == game.contestants[0]

    game = cq.Game(random.Random(2))
    game.start([_board()], 0.0, settings=CONTEST)
    game.join("twitch:1", "Fern", "twitch")
    game.hear("kick:9", "Talker", "kick")
    game.tick(30.0, CONTEST)
    assert set(game.contestants) == {"twitch:1", "kick:9"}  # one joined: the talker fills a seat

    game = cq.Game(random.Random(2))
    game.start([_board()], 0.0, settings=CONTEST)
    assert game.tick(30.0, CONTEST) == [{"kind": "no_contestants"}]
    assert game.mode == "everyone" and game.state == "board"  # nobody at all: Everyone Plays instead


def test_the_earliest_buzz_answers_allowing_for_youtubes_later_chat():
    game = _seated()
    game.open_tile(0, 2, 0.0, CONTEST)
    assert game.buzz("twitch:1", "twitch", 1.0, CONTEST) == "early"  # the light isn't on yet: locked a moment
    game.tick(game.open_at, CONTEST)
    assert game.state == "open" and game.close_at == game.open_at + 10
    t = game.open_at
    assert game.buzz("kick:3", "kick", t + 1.0, CONTEST) == "in"
    assert game.state == "buzzed"  # the clock stops; YouTube's buzz may still be on its way
    assert game.gather_until == pytest.approx(t + 1.0 + cq.BUZZ_GATHER_S + 3)
    assert game.buzz("youtube:2", "youtube", t + 3.5, CONTEST) == "in"  # pressed at t + 0.5: earlier than Kick's
    assert game.buzz("kick:3", "kick", t + 3.6, CONTEST) == ""  # one buzz each
    events = game.tick(game.gather_until, CONTEST)
    assert events == [{"kind": "buzzed", "name": "Youtube2"}] and game.answerer == "youtube:2"
    assert game.answer("kick:3", "Kick3", "kick", "Answer02", game.gather_until, CONTEST) is None  # not their go


def test_a_wrong_contestant_loses_and_the_others_buzz_with_the_time_left_then_one_gets_it():
    game = _seated()
    game.open_tile(0, 2, 0.0, CONTEST)  # 300 points
    game.tick(game.open_at, CONTEST)
    t = game.open_at
    game.buzz("twitch:1", "twitch", t + 2, CONTEST)
    game.tick(game.gather_until, CONTEST)
    assert game.state == "answering"
    game.answer("twitch:1", "Twitch1", "twitch", "no idea", game.gather_until + 1, CONTEST)
    events = game.tick(game.gather_until + 1, CONTEST)
    assert events[0]["kind"] == "miss" and events[0]["lost"] == 150 and game.players["twitch:1"].score == -150
    assert game.state == "open" and game.close_at == pytest.approx(game.gather_until + 1 + 8)  # 8 s were left
    assert game.buzz("twitch:1", "twitch", game.gather_until + 2, CONTEST) == ""  # they've had their go
    now = game.gather_until + 2
    game.buzz("kick:3", "kick", now, CONTEST)
    game.tick(game.gather_until, CONTEST)
    game.answer("kick:3", "Kick3", "kick", "answer02", game.gather_until + 1, CONTEST)
    events = game.tick(game.gather_until + 1, CONTEST)
    assert events[0]["kind"] == "reveal" and events[0]["first"] == ["Kick3"] and events[0]["contest"]
    assert game.players["kick:3"].score == 300 and game.picker == "kick:3"  # no speed bonus for contestants
    assert game.gains == {"twitch:1": -150, "kick:3": 300}


def test_a_contestant_who_says_nothing_loses_and_when_all_miss_the_answer_shows():
    game = _seated(("twitch:1",))
    game.open_tile(0, 0, 0.0, CONTEST)
    game.tick(game.open_at, CONTEST)
    game.buzz("twitch:1", "twitch", game.open_at + 1, CONTEST)
    game.tick(game.gather_until, CONTEST)
    events = game.tick(game.answer_until, CONTEST)
    assert events[0] == {"kind": "miss", "name": "Twitch1", "late": True, "lost": 50}
    assert events[1]["kind"] == "reveal" and events[1]["right"] == 0  # nobody left to buzz


def test_chat_plays_along_for_fun_points_that_never_cost_anything():
    game = _seated()
    game.open_tile(0, 1, 0.0, CONTEST)
    game.tick(game.open_at, CONTEST)
    t = game.open_at
    assert game.answer("twitch:1", "Twitch1", "twitch", "Answer01", t + 1, CONTEST) is None  # contestants buzz
    game.answer("twitch:7", "Fan", "twitch", "Answer01", t + 1, CONTEST)
    game.answer("kick:8", "Guess", "kick", "wrong", t + 1, CONTEST)
    reveal = game.reveal(t + 2, CONTEST)
    assert reveal["along"] == 1 and game.along["twitch:7"].score == 200 and game.along["kick:8"].score == 0
    assert "twitch:7" not in game.players  # play-along isn't on the board or paid
    over = game.finish(t + 3)
    assert over["along"] == [{"name": "Fan", "platform": "twitch", "score": 200}]


def test_the_host_rules_a_contestants_answer_right_after_all():
    game = _seated()
    game.open_tile(0, 0, 0.0, CONTEST)
    game.tick(game.open_at, CONTEST)
    game.buzz("twitch:1", "twitch", game.open_at + 1, CONTEST)
    game.tick(game.gather_until, CONTEST)
    game.answer("twitch:1", "Twitch1", "twitch", "Answr 00 really", game.gather_until + 1, CONTEST)
    game.tick(game.gather_until + 1, CONTEST)
    assert game.state == "open" and game.players["twitch:1"].score == -50
    assert game.rule("Answr 00 really", True, CONTEST) == 1
    events = game.tick(game.gather_until + 2, CONTEST)
    assert events[0]["kind"] == "reveal" and game.players["twitch:1"].score == 100


TEAMS = {**SETTINGS, "mode": "teams", "golden_acorns": False}


def test_platform_teams_score_for_their_platform_and_the_team_tiebreaker():
    game = cq.Game(random.Random(1))
    game.start([_board()], 0.0, settings=TEAMS)
    assert game.mode == "teams" and game.state == "board"
    t = _open(game)
    game.answer("twitch:1", "A", "twitch", "Answer00", t + 1, TEAMS)
    game.answer("twitch:2", "B", "twitch", "Answer00", t + 2, TEAMS)
    game.answer("kick:3", "C", "kick", "Answer00", t + 1, TEAMS)
    game.answer("youtube:4", "D", "youtube", "nope", t + 1, TEAMS)
    game.reveal(t + 30, TEAMS)
    teams = game.team_scores()
    assert [(x["place"], x["score"], x["players"]) for x in teams] == [("twitch", 230, 2), ("kick", 120, 1),
                                                                       ("youtube", -50, 1)]
    game.team_average = True
    assert game.team_scores()[0] == {"place": "kick", "score": 120, "players": 1}  # Twitch averages 115

    game = cq.Game(random.Random(1))
    game.start([_board()], 0.0, tie=cq.Clue("Tie?", "Knot", "Cat"), settings={**TEAMS, "final_bloom": False})
    game.players = {"twitch:1": cq.Player("twitch:1", "A", "twitch", 300),
                    "kick:2": cq.Player("kick:2", "B", "kick", 200), "kick:3": cq.Player("kick:3", "C", "kick", 100)}
    events = game._after_final(0.0, TEAMS)
    assert events == [{"kind": "tie", "names": ["Twitch", "Kick"], "teams": True}]
    assert set(game.tied) == {"twitch:1", "kick:2", "kick:3"}
    game.tick(game.open_at, TEAMS)
    game.answer("kick:3", "C", "kick", "knot", game.open_at + 1, TEAMS)
    game.tick(game.open_at + 1, TEAMS)
    over = game.after_reveal(game.next_at, TEAMS)[0]
    assert over["teams"][0]["place"] == "kick" and game.team_winner == "kick"


def test_contestants_through_chat_with_join_buzz_and_the_winning_team_bonus(plugin, monkeypatch):
    settings = {**plugin.CanopyQuizSource.defaults, "mode": "contestants", "golden_acorns": False}
    plugin.start_game(settings, 0.0)
    assert plugin.GAME.state == "joining" and "!quiz join" in plugin.said[-1]
    plugin.command("!join", "Fern", "twitch:1", "twitch", False, settings, 1.0)
    plugin.command("!quiz join", "Ivy", "youtube:2", "youtube", False, settings, 2.0)
    plugin.open_now(settings, 3.0)  # the host: pick the contestants now
    game = plugin.GAME
    assert set(game.contestants) == {"twitch:1", "youtube:2"} and "This game's contestants" in plugin.said[-1]
    plugin.open_clue(settings, 4.0)
    plugin.tick(settings, game.open_at)
    assert "Contestants, type !buzz" in plugin.said[-1]
    plugin.command("!buzz", "Fern", "twitch:1", "twitch", False, settings, game.open_at + 2, at=game.open_at + 1)
    assert game.buzzes == [(game.open_at + 1, "twitch:1")]
    v = plugin.view(game.open_at + 2)
    assert v["clue"]["buzzed"] and [s[0] for s in v["seats"]] == [game.players[k].name for k in game.contestants]
    plugin.tick(settings, game.gather_until)
    assert plugin.said[-1] == "Fern buzzed in! Type your answer in 10 s."
    assert plugin.view(game.gather_until)["clue"]["answering"]["name"] == "Fern"

    plugin.given.clear()
    teams = {**plugin.CanopyQuizSource.defaults, "mode": "teams", "team_leaves": 20}
    monkeypatch.setattr(plugin, "GAME", cq.Game(random.Random(3)))
    plugin._finish([{"key": "twitch:1", "name": "A", "platform": "twitch", "score": 300},
                    {"key": "kick:2", "name": "B", "platform": "kick", "score": 100}], teams,
                   [{"place": "twitch", "score": 300, "players": 1}, {"place": "kick", "score": 100, "players": 1}])
    assert ("twitch:1", 20) in plugin.given and ("kick:2", 20) not in plugin.given
    assert "Twitch wins with 300! Then Kick 100." in plugin.said[-1]


def test_the_new_ways_to_play_paint():
    from PySide6.QtWidgets import QApplication

    from sprigcast.store import canopy_quiz as plugin

    QApplication.instance() or QApplication([])
    settings = dict(plugin.CanopyQuizSource.defaults)
    base = plugin.sample_view()
    seats = (("Fernbeetle", 900, "twitch", 300, "answering"), ("Moplet", -150, "youtube", 0, "out"),
             ("Budling", 200, "kick", 0, ""))
    teams = (("twitch", 5400, 31, 600), ("youtube", 3200, 12, 0), ("kick", -100, 4, 0))
    clue = plugin.sample_clue()["clue"]
    for v in ({"state": "joining", "join": {"secs": "18", "count": 11, "seats": 3,
                                             "names": ("Fernbeetle", "Moplet", "Budling")}, "top": []},
              {**base, "seats": seats}, {**base, "teams": teams},
              {"state": "open", "seats": seats, "clue": {**clue, "buzz": True}},
              {"state": "answering", "seats": seats,
               "clue": {**clue, "left": None, "answering": {"name": "Fernbeetle", "platform": "twitch", "secs": "7",
                                                             "left": 0.7}}}):
        assert plugin.paint(v, settings, 0.5) is not None


# The Twitch extension page -------------------------------------------------------------------------------------

def _final_game(plugin):
    game = plugin.GAME
    game.start([_board()], 0.0, _spare(1), None, {"golden_acorns": False})
    game.players = {"twitch:11": cq.Player("twitch:11", "Fern", "twitch", score=1000),
                    "twitch:22": cq.Player("twitch:22", "Pip", "twitch", score=300),
                    "kick:3": cq.Player("kick:3", "Moss", "kick", score=0)}
    _last_round_done(game)
    game.end_round(10.0, SETTINGS)
    return game


def test_the_extension_sees_the_board_but_no_clue_before_answers_open_and_never_anyones_answer(plugin):
    assert plugin.extension_view(0.0, 1000.0) is None  # no game, no page
    game = plugin.GAME
    game.start([_board()], 0.0, _spare(1), None, {"golden_acorns": False})
    view = plugin.extension_view(0.0, 1000.0)
    assert view["cats"] == ["Cat 0", "Cat 1", "Cat 2"] and view["taken"] == [0, 0, 0] and "clue" not in view
    assert game.open_tile(0, 1, 0.0, SETTINGS) and game.state == "reading"
    assert "clue" not in plugin.extension_view(0.0, 1000.0)  # on stream first: the page waits
    game.tick(game.open_at, SETTINGS)
    game.answer("twitch:11", "Fern", "twitch", "a secret guess", game.open_at, SETTINGS)
    view = plugin.extension_view(game.open_at, 1000.0)
    assert view["clue"]["text"] == "Clue 01?" and view["clue"]["ends"] == round(1000 + game.close_at - game.open_at)
    assert "secret" not in str(view) and "answer" not in view["clue"]
    game.reveal(game.close_time("youtube", SETTINGS), SETTINGS)
    view = plugin.extension_view(game.next_at, 1000.0)
    assert view["clue"]["answer"] == "Answer01" and view["taken"][0] == 2 and "secret" not in str(view)


def test_each_twitch_viewer_gets_only_their_own_place_this_game_and_this_month(plugin, monkeypatch, tmp_path):
    monkeypatch.setattr(plugin.community, "account_file", lambda name: tmp_path / name)
    plugin._month_board([{"key": "twitch:22", "name": "Pip", "score": 900}, {"key": "twitch:11", "name": "Fern",
                         "score": -200}, {"key": "kick:3", "name": "Moss", "score": 50}])
    rows = plugin.community.load_json(tmp_path / plugin.WINS_FILE)["rows"]
    assert rows["twitch:22"] == {**rows["twitch:22"], "points": 900, "wins": 1} and rows["twitch:11"]["points"] == 0
    game = plugin.GAME
    game.start([_board()], 0.0, _spare(1), None, {})
    game.players = {"twitch:11": cq.Player("twitch:11", "Fern", "twitch", score=500),
                    "youtube:9": cq.Player("youtube:9", "Yew", "youtube", score=700)}
    places = plugin.extension_viewers()
    assert places == {"11": [2, 500, 0, 0], "22": [0, 0, 1, 900]}  # Twitch ids only; Fern's 0 points aren't a place


def test_final_bloom_from_the_extension_takes_one_wager_and_one_answer_for_the_open_round(plugin):
    game = _final_game(plugin)
    view = plugin.extension_view(10.0, 1000.0)
    round_id = view["final"]["id"]
    assert view["final"]["step"] == "wager" and round_id == game.game_id + "f"
    assert plugin.extension_answer("twitch:11", "Fern", "old-round", "", wager=5) == "Final Bloom isn't open right now."
    assert "Only players with points" in plugin.extension_answer("kick:3", "Moss", round_id, "", wager=5)
    assert plugin.extension_answer("twitch:11", "Fern", round_id, "", wager=600).startswith("Your wager is 600")
    assert plugin.extension_answer("twitch:22", "Pip", round_id, "", every=True).startswith("Your wager is 300")
    game.tick(game.open_at, SETTINGS)
    assert game.state == "open" and plugin.extension_view(game.open_at, 1000.0)["final"]["step"] == "answer"
    told = plugin.extension_answer("twitch:11", "Fern", round_id, "  " + game.clue.answer + " ")
    assert told == f"Your answer is in: {game.clue.answer}. Nobody else sees it."
    assert plugin.extension_answer("twitch:11", "Fern", round_id, "again").startswith("You've answered already")
    assert game.clue.answer not in str(plugin.extension_view(game.open_at + 1, 1000.0))  # never on anyone's page


def test_the_extension_answer_act_reaches_the_quiz():
    from sprigcast import extension_acts

    assert extension_acts.PART_OF["answer"] == "canopy_quiz"


def test_its_settings_follow_the_shared_pop_up(plugin, monkeypatch, tmp_path):
    """User 2026-12-27 "looks better" (Petal's card drawing): Quick Start has Way to Play as cards, the chat command
    and where chat plays; then The Game, Clocks, Leaves, Sound and Chat, Leaderboard and Pick a Look. Every setting
    has one place, none is lost, and no row has a grey line."""
    from sprigcast.app import plugin_steps

    cls = plugin.CanopyQuizSource
    steps = dict(plugin_steps.plan(cls, list(cls.defaults)))
    assert list(steps) == ["Quick Start", "The Game", "Questions", "Clocks", "Leaves", "Sound and Chat",
                           "Leaderboard", "Pick a Look"]
    assert steps["Quick Start"][0] == "mode" and steps["Quick Start"][-3:] == list(cls.place_cards[:3])
    placed = [k for keys in steps.values() for k in keys]
    assert sorted(placed) == sorted(cls.defaults) and set(cls.step_tabs) >= set(steps)
    assert not getattr(cls, "hints", None)
    every = {k for keys in steps.values() for k in keys}
    assert set(cls.step_bars) <= every and set(cls.switch_cards) <= set(steps["The Game"]) | set(steps["Questions"])
    assert set(cls.pick_cards["mode"]) == {v for v, _ in cls.choices["mode"]}
    worded = {w for words in cls.edit_words.values() for w in words}
    assert worded == set(cls.long_text) and set(cls.edit_words) <= set(steps["Sound and Chat"])
    contest = ("join_s", "buzz_s", "contest_answer_s")  # Petal: Contestants clocks live on Clocks, Quick Start stays short
    assert set(contest) <= set(steps["Clocks"]) and cls.step_bars["join_s"] == "Contestants"
    assert dict(cls.choices["mode"])["teams"] == "Teams"
    assert set(next(iter(cls.opens.values()))[2]) == {f"sound_{n}" for n in plugin.cqs.NAMES}
    monkeypatch.setattr(plugin.community, "account_file", lambda name: tmp_path / name)
    plugin._month_board([{"key": "twitch:1", "name": "Fern", "score": 1200}, {"key": "kick:2", "name": "Moss",
                         "score": 300}, {"key": "youtube:3", "name": "Yew", "score": -50}])
    assert plugin.board_rows() == [("Fern", "1,200", "1"), ("Moss", "300", "0")]  # nobody on 0 points
    plugin.reset_month_now()
    assert plugin.board_rows() == []


def test_the_month_board_can_be_left_off(plugin, monkeypatch, tmp_path):
    monkeypatch.setattr(plugin.community, "account_file", lambda name: tmp_path / name)
    plugin._finish([{"key": "twitch:1", "name": "Fern", "score": 500}], {**plugin.CanopyQuizSource.defaults,
                   "month_board": False, "give_leaves": False})
    assert plugin.board_rows() == []
    plugin._finish([{"key": "twitch:1", "name": "Fern", "score": 500}], {**plugin.CanopyQuizSource.defaults,
                   "give_leaves": False})
    assert plugin.board_rows() == [("Fern", "500", "1")]


def test_the_board_resets_each_month_unless_the_streamer_turns_that_off(plugin, monkeypatch, tmp_path):
    """User 2026-12-27: every plugin that keeps counts lets the streamer choose a monthly reset (on by default)."""
    from sprigcast import extension_link

    monkeypatch.setattr(plugin.community, "account_file", lambda name: tmp_path / name)
    month = ["2026-11"]
    monkeypatch.setattr(plugin.community, "month_of", lambda _t: month[0])
    game = [{"key": "twitch:1", "name": "Fern", "score": 500}]
    keep = {**plugin.CanopyQuizSource.defaults, "give_leaves": False, "monthly_reset": False}
    plugin._finish(game, keep)
    month[0] = "2026-12"
    plugin._STATE["settings"] = keep
    assert plugin.board_rows() == [("Fern", "500", "1")]  # off: November's points still count in December
    plugin._finish(game, keep)
    assert plugin.board_rows() == [("Fern", "1,000", "2")]
    data = plugin.community.load_json(tmp_path / plugin.WINS_FILE)
    month[0] = "2027-01"
    assert extension_link.boards({"canopy_quiz"}, {"canopy_quiz": data}, {"canopy_quiz": False})["canopy_quiz"]["rows"]
    plugin._STATE["settings"] = {**keep, "monthly_reset": True}  # on (the default): a new month starts empty
    assert plugin.board_rows() == []
    assert not extension_link.boards({"canopy_quiz"}, {"canopy_quiz": data}, {"canopy_quiz": True})["canopy_quiz"]["rows"]
    plugin._finish(game, {**keep, "monthly_reset": True})
    assert plugin.board_rows() == [("Fern", "500", "1")]


# Step 6: packs, themes and chat's category vote -------------------------------------------------------------------

PACK_CSV = """Pack,Category,Clue,Answer,Also Accepted,Golden Acorn
Sloth Facts,Sloths,This animal hangs upside down in the canopy,Sloth,sloths,
Sloth Facts,Sloths,Sloths come down from the trees about once a week to do this,Poop,go to the bathroom,
Sloth Facts,Sloths,The two kinds of sloth are named for how many of these they have,Toes,claws; fingers,Yes
Sloth Facts,Sloths,Sloth fur is green from this,Algae,,
Sloth Facts,Sloths,Central and South America's sloths live in this kind of forest,Rainforest,tropical rainforest,
Sloth Facts,Sloths,A sixth row is left out,Nothing,,
Sloth Facts,Leaves,,No clue here,,
"""


def test_packs_come_in_and_go_out_as_spreadsheet_files():
    packs = cq.read_packs(PACK_CSV)
    assert [p.name for p in packs] == ["Sloth Facts"] and [c.name for c in packs[0].categories] == ["Sloths"]
    cat = packs[0].categories[0]
    assert cat.ready() and len(cat.clues) == 5 and cat.marks == {2}  # 5 rows; the empty clue is left out
    assert cat.clues[2].also == ("claws", "fingers") and cat.clues[0].difficulty == "easy"
    assert cat.clues[0].source == "pack" and cat.column().marks == frozenset({2})
    again = cq.read_packs(cq.write_packs(packs))
    assert cq.write_packs(again) == cq.write_packs(packs)
    # no Pack column: the file's own name; the header's words in any case; "Question" read as Clue
    plain = cq.read_packs("category,question,ANSWER\nBirds,What bird is a symbol of peace?,Dove\n", "Bird Night")
    assert plain[0].name == "Bird Night" and plain[0].categories[0].clues[0].answer == "Dove"
    assert cq.read_packs("Name,Words\nx,y\n") == []  # not a pack
    merged = cq.merge_packs(packs, cq.read_packs(PACK_CSV.replace("Sloth Facts", "Other")) + plain)
    assert [p.name for p in merged] == ["Sloth Facts", "Other", "Bird Night"]


def test_themes_choose_the_official_categories():
    assert sorted(c for _n, _i, ids in cq.THEMES.values() for c in ids) == sorted(cq.CATEGORIES)  # each once
    only = {**{f"theme_{k}": False for k in cq.THEMES}, "theme_animals": True}
    assert cq.theme_categories(only) == [27]
    assert cq.theme_categories({f"theme_{k}": False for k in cq.THEMES}) == list(cq.CATEGORIES)


def test_a_pack_goes_on_the_board_with_its_own_golden_acorn(plugin):
    settings = {**plugin.CanopyQuizSource.defaults, "question_source": "packs", "my_packs": PACK_CSV, "rounds": "1",
                "columns": 3}
    boards = plugin._deal(settings)
    assert boards[0].columns[0].name == "Sloths" and len(boards[0].columns) == 3  # yours first, then Open Trivia
    plugin.GAME.start(boards, 0.0, None, None, settings)
    assert (0, 2) in boards[0].acorns
    site = plugin._deal({**settings, "question_source": "site"})
    assert "Sloths" not in [c.name for c in site[0].columns]


def test_chat_votes_for_the_first_category(plugin, monkeypatch):
    settings = {**plugin.CanopyQuizSource.defaults, "category_vote": True, "vote_options": 3, "vote_s": 20}
    feed = SimpleNamespace(version=1, snapshot=lambda: (1, [_line("hi", at=1.0)]))
    monkeypatch.setattr(plugin, "FEED", feed)
    plugin.tick(settings, 1.0)
    plugin.start_game(settings, 2.0)
    assert plugin.voting() and plugin.GAME.state == "stopped" and "Vote for a category: 1 " in plugin.said[-1]
    options = plugin._STATE["vote"]["options"]
    assert len(options) == 3 and plugin.view(3.0)["state"] == "vote"
    feed.version, feed.snapshot = 2, lambda: (2, [_line("3", at=4.0), _line("!vote 2", uid="2", user="Moss", at=4.1),
                                                  _line("!quiz vote 2", uid="3", user="Yew", at=4.2),
                                                  _line("hello", uid="4", at=4.3)])
    plugin.tick(settings, 5.0)
    assert plugin.vote_counts() == [0, 2, 1]
    assert plugin.view(5.0)["vote"]["options"][1] == (options[1], 2)
    plugin.tick(settings, 23.0)  # time's up
    assert not plugin.voting() and plugin.GAME.state == "board"
    assert plugin.GAME.board.columns[0].name == options[1] and f"Chat picked {options[1]}!" in plugin.said
    assert plugin.GAME.boards[1].columns[0].name == options[2]  # the runner-up leads round two


def test_the_host_ends_the_vote_early_and_nobody_voting_still_starts(plugin):
    settings = {**plugin.CanopyQuizSource.defaults, "category_vote": True}
    plugin.start_game(settings, 1.0)
    assert plugin.voting()
    plugin.open_now(settings, 2.0)
    assert not plugin.voting() and plugin.GAME.state == "board"
    plugin.end_game(settings, 3.0)
    plugin.start_game(settings, 4.0)
    plugin.end_game(settings, 5.0)  # ending during the vote: no game, no vote
    assert not plugin.voting() and plugin.GAME.state in ("stopped", "over")


def test_the_pack_editor_writes_the_setting(tmp_path):
    from PySide6.QtWidgets import QApplication

    from sprigcast.app.quiz_packs import PackCards

    QApplication.instance() or QApplication([])

    editor = PackCards(PACK_CSV)
    assert [p["name"] for p in editor.packs()] == ["Sloth Facts"]
    seen = []
    editor.textChanged.connect(seen.append)
    editor.add()  # a new pack
    assert editor.pack["name"] == "New Pack"
    editor.add()  # a new category in it
    card = editor.clue_card
    card.fields["text"].setPlainText("A slow tree mammal\n")  # one line: the Enter goes
    assert card.fields["text"].text() == "A slow tree mammal " and not seen  # no answer yet: nothing to save
    card.fields["answer"].textEdited.emit("Sloth")
    assert seen and "New Pack,New Category,A slow tree mammal,Sloth" in seen[-1]
    assert editor.tiles[0].styleSheet().count("solid") and "dashed" in editor.tiles[1].styleSheet()
    editor.pick(2)
    card.acorn.setChecked(True)
    assert card.fields["text"].text() == "" and editor.cat["slots"][2]["acorn"]
    editor.back()
    editor.back()
    out = tmp_path / "packs.csv"
    assert editor.export_file(editor.packs()[0], str(out))
    assert cq.read_packs(out.read_text(encoding="utf-8-sig"))[0].name == "Sloth Facts"
    bad = tmp_path / "bad.csv"
    bad.write_text("nothing,here\n")
    assert editor.import_file(str(bad)) == 0 and not editor.note.isHidden()
    other = tmp_path / "Bird_Night.csv"
    other.write_text("Category,Clue,Answer\nBirds,What bird is a symbol of peace?,Dove\n")
    assert editor.import_file(str(other)) == 1
    assert [p["name"] for p in editor.packs()] == ["Sloth Facts", "New Pack", "Bird Night"]
    editor.delete(editor.packs()[1])
    assert "New Pack" not in editor.text()
