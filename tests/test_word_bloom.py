"""Word Bloom: the levels, finds, stars, restarts, boards, chat and controls."""

from __future__ import annotations

import random
from collections import Counter
from types import SimpleNamespace

import pytest

from sprigcast import word_bloom as wb

SETTINGS = {"level_s": 180, "find_wait_s": 5, "auto_restart": True, "next_s": 12, "stars_skip": True}


def test_the_word_list_ships_and_has_no_rude_words():
    easy, every = wb.words()
    assert len(easy) > 5000 and len(every) > 20000 and easy <= every
    assert all(3 <= len(w) <= 8 and w.isalpha() for w in every)
    for rude in ("shit", "fuck", "bitch", "cunt", "porn", "rape"):
        assert rude not in every


@pytest.mark.parametrize("number,size", [(1, 5), (6, 6), (16, 7), (41, 8)])
def test_a_level_hides_words_in_its_letters(number, size):
    level = wb.make_level(number, random.Random(number))
    assert len(level.letters) == size and sorted(level.letters) == sorted(level.root)
    assert level.root in level.rows and wb.FEWEST_SLOTS <= len(level.rows) <= wb.MOST_SLOTS
    have = Counter(level.root)
    assert all(wb.spells(w, have) and len(w) >= 3 for w in level.rows)
    assert level.rows == sorted(level.rows, key=lambda w: (len(w), w))
    assert 0 <= level.hidden < size and level.shown_letters().count("?") == (2 if size >= 7 else 1)


def test_no_bloom_word_repeats_until_all_are_used():
    rng, deck = random.Random(1), {}
    count = len(wb.roots_of(5))
    seen = [wb.deal(5, deck, rng) for _ in range(count)]
    assert len(set(seen)) == count  # every one once
    assert wb.deal(5, deck, rng) in seen and deck["5"][1] == 1  # then a new order starts


def test_the_deck_carries_on_from_the_book():
    book = wb.Book()
    game = wb.Game(random.Random(2))
    game.deck = book.deck
    game.start(0.0, SETTINGS, 1)
    assert book.deck["5"][1] >= 1


def test_blocked_words_never_come_up():
    level = wb.make_level(3, random.Random(2))
    blocked = {level.rows[0], level.root}
    again = wb.make_level(3, random.Random(2), blocked)
    assert not blocked & set(again.rows) and again.root not in blocked


def test_guesses_are_one_word_of_letters():
    assert wb.guess_of("  Flower! ") == "flower"
    assert wb.guess_of("flower power") == "" and wb.guess_of("hi") == "" and wb.guess_of("n1ce") == ""
    assert wb.guess_of("é" * 4) == ""


def _game(number=7, seed=1):
    game = wb.Game(random.Random(seed))
    game.start(0.0, SETTINGS, number)
    return game


def test_the_first_finder_takes_the_row_and_waits():
    game = _game()
    level = game.level
    word = next(w for w in level.rows if w != level.root)
    found = game.guess(word, "twitch:1", "Fern", "twitch", 1.0, SETTINGS)
    assert found["leaves"] == len(word) and level.found[word]["name"] == "Fern"
    assert game.guess(word, "kick:2", "Ivy", "kick", 3.0, SETTINGS) is None  # taken already
    assert game.guess(word, "twitch:1", "Fern", "twitch", 1.2, SETTINGS) is None  # not twice
    other = next(w for w in level.rows if w not in level.found and w != level.root)
    assert game.guess(other, "twitch:1", "Fern", "twitch", 4.0, SETTINGS) is None  # still waiting
    assert game.guess(other, "twitch:1", "Fern", "twitch", 6.5, SETTINGS)
    assert level.scores["twitch:1"]["words"] == 2


def test_a_tie_from_slower_chat_shares_the_find():
    game = _game()
    word = game.level.rows[0]
    game.guess(word, "twitch:1", "Fern", "twitch", 1.0, SETTINGS)
    tie = game.guess(word, "youtube:2", "Moss", "youtube", 2.0, SETTINGS)  # YouTube's chat came a second later
    assert tie["tie"] and tie["leaves"] == len(word)
    assert game.level.found[word]["also"] == ["youtube:2"] and game.level.earned() == len(word)
    assert game.level.scores["youtube:2"]["leaves"] == len(word)


def test_the_bloom_word_gives_double():
    game = _game()
    found = game.guess(game.level.root, "youtube:9", "Moss", "youtube", 1.0, SETTINGS)
    assert found["bloom"] and found["leaves"] == 2 * len(game.level.root)


def test_the_hidden_petal_opens_halfway():
    game = _game()
    level = game.level
    assert level.hidden >= 0
    game.tick(level.started + 89, SETTINGS)
    assert level.hidden >= 0
    game.tick(level.started + 91, SETTINGS)
    assert level.hidden == -1 and "?" not in level.shown_letters()


def test_stars_skip_levels_and_restart_on_its_own():
    game = _game(number=7)
    level = game.level
    for i, word in enumerate(level.rows):
        game.guess(word, f"twitch:{i}", f"V{i}", "twitch", float(i * 10), SETTINGS)
    result = game.tick(200.0, SETTINGS)  # all found ends it at once
    assert result["stars"] == 3 and result["passed"] and game.number == 10
    assert game.state == "between" and game.next_at == 212.0
    assert game.tick(211.0, SETTINGS) is None and game.state == "between"
    game.tick(212.0, SETTINGS)
    assert game.state == "playing" and game.level.number == 10


def test_time_up_without_the_goal_tries_the_level_again():
    game = _game(number=4)
    result = game.tick(181.0, SETTINGS)
    assert result["stars"] == 0 and not result["passed"] and game.number == 4


def test_restart_by_hand_waits_for_the_streamer():
    game = _game(number=2)
    game.tick(181.0, {**SETTINGS, "auto_restart": False})
    assert game.state == "waiting" and game.next_at is None
    game.tick(10_000.0, {**SETTINGS, "auto_restart": False})
    assert game.state == "waiting"


def test_no_time_limit():
    game = wb.Game(random.Random(3))
    game.start(0.0, {**SETTINGS, "level_s": 0}, 1)
    assert game.level.ends is None and wb.seconds_left(game.level, 99999) is None
    assert game.tick(99999.0, SETTINGS) is None and game.state == "playing"


def test_the_month_board_resets_and_the_best_round_never_does():
    book = wb.Book()
    book.turn_month("2026-12")
    book.add_round([{"key": "twitch:1", "name": "Fern", "leaves": 12, "words": 3}], 5, 1.0)
    book.add_round([{"key": "twitch:1", "name": "Fern", "leaves": 7, "words": 2},
                    {"key": "kick:2", "name": "Ivy", "leaves": 9, "words": 2}], 6, 2.0)
    assert book.rows["twitch:1"]["leaves"] == 19 and book.rank("kick:2") == 2
    assert book.best["twitch:1"]["best"] == 12 and book.best["twitch:1"]["level"] == 5  # the single best, not added up
    winner = book.turn_month("2027-01")
    assert winner["name"] == "Fern" and winner["leaves"] == 19 and book.rows == {}
    assert book.best["twitch:1"]["best"] == 12 and book.best_ranked()[0][0] == "twitch:1"
    book.add_round([{"key": "twitch:1", "name": "Fern", "leaves": 15, "words": 4}], 9, 3.0)
    assert book.best["twitch:1"]["best"] == 15


def test_the_board_can_keep_adding_up():
    book = wb.Book()
    book.turn_month("2026-12")
    book.add_round([{"key": "twitch:1", "name": "Fern", "leaves": 4, "words": 1}], 1, 1.0)
    assert book.turn_month("2027-01", monthly=False) is None and book.rows["twitch:1"]["leaves"] == 4


def test_the_book_saves_and_loads(tmp_path):
    import json

    path = tmp_path / "word_bloom.json"
    book = wb.Book(path, lambda p: {}, lambda p, d: p.write_text(json.dumps(d)))
    book.turn_month("2026-12")
    book.add_round([{"key": "twitch:1", "name": "Fern", "leaves": 4, "words": 1}], 3, 1.0)
    book.level = 8
    book.save()
    again = wb.Book(path, lambda p: json.loads(p.read_text()), None)
    assert again.level == 8 and again.best["twitch:1"]["best"] == 4 and again.month == "2026-12"


# The plugin: chat, Leaves, controls, the card ---------------------------------------------------------------

@pytest.fixture()
def plugin(monkeypatch):
    from sprigcast.store import word_bloom as plugin

    said, given = [], []
    monkeypatch.setattr(plugin, "_say", lambda text, settings, places=None: said.append(text))
    monkeypatch.setattr(plugin, "_reward", lambda key, name, leaves, settings: given.append((key, leaves)))
    monkeypatch.setattr(plugin, "_blocked", lambda: set())
    monkeypatch.setattr(plugin, "BOOK", wb.Book())
    monkeypatch.setattr(plugin, "GAME", wb.Game(random.Random(4)))
    monkeypatch.setattr(plugin, "_STATE", {"held": False, "seen": None, "version": -1, "mixed": 0.0, "settings": {}})
    monkeypatch.setattr(plugin, "output_since", lambda what: 1.0)
    plugin.said, plugin.given = said, given
    return plugin


def _line(text, platform="twitch", user="Fern", uid="1", at=10.0, badges=()):
    return SimpleNamespace(at=at, message=SimpleNamespace(text=text, platform=platform, user=user, user_id=uid,
                                                          notice=False, ignored="", badges=badges))


def test_chat_finds_give_leaves_on_every_place(plugin, monkeypatch):
    settings = dict(plugin.WordBloomSource.defaults)
    plugin.tick(settings, 0.0)
    level = plugin.GAME.level
    assert level is not None and plugin.said and "Word Bloom level 1" in plugin.said[0]
    words = [w for w in level.rows if w != level.root][:3]
    feed = SimpleNamespace(version=1, snapshot=lambda: (1, [_line("hello", at=1.0)]))
    monkeypatch.setattr(plugin, "FEED", feed)
    plugin.read_chat(settings, 1.0)  # the first look only marks where chat is
    lines = [_line(words[0].upper(), at=2.0), _line(words[1], "kick", "Ivy", "2", at=3.0),
             _line(f"{words[2]}!", "youtube", "Moss", "3", at=4.0)]
    feed.version, feed.snapshot = 2, lambda: (2, lines)
    plugin.read_chat(settings, 2.0)
    assert {k for k, _ in plugin.given} == {"twitch:1", "kick:2", "youtube:3"} and len(level.found) == 3


def test_kick_can_be_left_out(plugin, monkeypatch):
    settings = {**plugin.WordBloomSource.defaults, "play_kick": False}
    plugin.tick(settings, 0.0)
    word = plugin.GAME.level.rows[0]
    feed = SimpleNamespace(version=1, snapshot=lambda: (1, []))
    monkeypatch.setattr(plugin, "FEED", feed)
    plugin.read_chat(settings, 1.0)
    feed.version, feed.snapshot = 2, lambda: (2, [_line(word, "kick", at=2.0)])
    plugin.read_chat(settings, 2.0)
    assert not plugin.given


def test_only_while_live(plugin, monkeypatch):
    settings = dict(plugin.WordBloomSource.defaults)
    monkeypatch.setattr(plugin, "output_since", lambda what: None)
    plugin.tick(settings, 0.0)
    assert plugin.GAME.state == "stopped"
    plugin.tick({**settings, "only_live": False}, 1.0)
    assert plugin.GAME.state == "playing"
    plugin.tick(settings, 2.0)
    assert plugin.GAME.state == "stopped"


def test_controls_next_restart_start_over_pause(plugin):
    settings = dict(plugin.WordBloomSource.defaults)
    plugin.tick(settings, 0.0)
    first = plugin.GAME.level
    plugin.next_level(settings, 5.0)
    assert plugin.GAME.state == "playing" and plugin.GAME.level is not first
    number = plugin.GAME.level.number
    plugin.restart_level(settings, 6.0)
    assert plugin.GAME.level.number == number and not plugin.GAME.level.found
    plugin.start_over(settings, 7.0)
    assert plugin.GAME.level.number == 1
    plugin.pause(settings, 8.0)
    plugin.tick(settings, 9.0)
    assert plugin.GAME.state == "stopped" and plugin._answer()["state"] == "paused"
    plugin.resume(settings, 10.0)
    assert plugin.GAME.state == "playing"


def test_next_level_by_hand_when_restart_is_off(plugin):
    settings = {**plugin.WordBloomSource.defaults, "auto_restart": False, "level_s": 10}
    plugin.tick(settings, 0.0)
    plugin.tick(settings, 11.0)
    assert plugin.GAME.state == "waiting"
    plugin.next_level(settings, 50.0)
    assert plugin.GAME.state == "playing"


def test_chat_commands(plugin):
    settings = dict(plugin.WordBloomSource.defaults)
    plugin.tick(settings, 0.0)
    assert plugin.command("!bloom", "Fern", "twitch:1", "twitch", False, settings, 1.0) == "letters"
    assert plugin.command("!bloom mix", "Fern", "twitch:1", "twitch", False, settings, 20.0) == "mix"
    assert plugin.command("!bloom mix", "Fern", "twitch:1", "twitch", False, settings, 21.0) == ""  # just mixed
    assert plugin.command("!bloom best", "Fern", "twitch:1", "twitch", False, settings, 22.0) == "best"
    assert plugin.command("!bloom next", "Fern", "twitch:1", "twitch", False, settings, 23.0) == "letters"  # not a mod
    level = plugin.GAME.level
    assert plugin.command("!bloom next", "Mod", "twitch:5", "twitch", True, settings, 24.0) == "next"
    assert plugin.GAME.level is not level
    assert plugin.command("!other", "Fern", "twitch:1", "twitch", False, settings, 25.0) is None


def test_a_level_end_fills_the_boards(plugin):
    settings = dict(plugin.WordBloomSource.defaults)
    plugin.tick(settings, 0.0)
    level = plugin.GAME.level
    plugin.GAME.guess(level.rows[0], "twitch:1", "Fern", "twitch", 1.0, settings)
    plugin.next_level(settings, 2.0)
    assert plugin.BOOK.rows["twitch:1"]["leaves"] == len(level.rows[0])
    assert plugin.BOOK.best["twitch:1"]["best"] == len(level.rows[0])


def test_the_word_is_the_plugins_own_in_the_chat_bot():
    from sprigcast import chat_bot

    assert chat_bot.PLUGIN_WORDS["word_bloom"] == ("command", "bloom")


def test_the_twitch_extension_shows_the_month_board():
    from sprigcast import extension_link

    files = {"word_bloom": {"month": "2026-12", "rows": {"twitch:1": {"name": "Fern", "leaves": 19, "first": 1},
                                                         "kick:2": {"name": "Ivy", "leaves": 9, "first": 2}}}}
    boards = extension_link.boards({"word_bloom"}, files, {"word_bloom": True})
    assert boards["word_bloom"]["rows"] == [["Fern", 19], ["Ivy", 9]] and boards["word_bloom"]["resets"] == "Jan 1"


def test_the_card_paints(qapp=None):
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from sprigcast.store import word_bloom as plugin

    image = plugin.WordBloomSource.sample({}, 1.0)
    assert (image.width(), image.height()) == (plugin.W, plugin.H)
    waiting = plugin.paint(plugin.sample_waiting(), plugin.WordBloomSource.defaults, 0.5)
    assert waiting.width() == plugin.W // 2


def test_global_round_needs_three_players_and_lists_words():
    from sprigcast import word_bloom as wb

    result = {"number": 4, "letters": "planet", "scores": [
        {"key": "twitch:1", "name": "A", "leaves": 6, "found": ["plan", "ant", "plan"]},
        {"key": "kick:2", "name": "B", "leaves": 3, "found": ["net"]},
        {"key": "youtube:3", "name": "C", "leaves": 0, "found": []}]}
    assert wb.global_round(result, "twitch:me") is None  # only two with a find
    result["scores"].append({"key": "twitch:4", "name": "D", "leaves": 4, "found": ["lane"]})
    body = wb.global_round(result, "twitch:me")
    assert body["channel"] == "twitch:me" and body["level"] == 4 and body["letters"] == "planet"
    assert body["players"][0] == {"key": "twitch:1", "name": "A", "words": ["plan", "ant"]}
    assert len(body["players"]) == 3 and wb.global_round(result, "") is None


def test_guess_keeps_each_viewers_words_for_the_global_board():
    from sprigcast import word_bloom as wb

    game = wb.Game()
    game.start(0.0, {}, 1)
    word = game.level.rows[0]
    assert game.guess(word, "twitch:1", "A", "twitch", 1.0, {"find_wait_s": 0})
    result = game.end_level(2.0, {"auto_restart": False})
    assert result["scores"][0]["found"] == [word]
    assert sorted(result["letters"]) == sorted("".join(game.level.letters))


def test_global_round_keeps_inside_the_boards_limits():
    from sprigcast import word_bloom as wb

    scores = [{"key": f"twitch:{n}", "name": f"V{n}", "leaves": 30 - n, "first": float(n), "found": ["plan"]}
              for n in range(30)]
    body = wb.global_round({"number": 4, "letters": "planet", "scores": scores}, "twitch:me")
    assert [p["key"] for p in body["players"]] == ["twitch:0", "twitch:1", "twitch:2"]  # one word, 3 holders
    for row in scores:
        row["found"] = ["plan", row["key"]]
    body = wb.global_round({"number": 4, "letters": "planet", "scores": scores}, "twitch:me")
    assert len(body["players"]) == wb.GLOBAL_MOST_PLAYERS
    assert sum("plan" in p["words"] for p in body["players"]) == wb.GLOBAL_MOST_SHARING


def test_the_card_shows_a_fresh_find_and_first_letters_near_the_end(monkeypatch):
    from sprigcast.store import word_bloom as plugin

    game = wb.Game(random.Random(3))
    monkeypatch.setattr(plugin, "GAME", game)
    monkeypatch.setitem(plugin._STATE, "held", False)
    game.start(100.0, {**SETTINGS, "level_s": 120}, 1)
    word = game.level.rows[0]
    assert game.guess(word, "twitch:a", "Ada", "twitch", 101.0, SETTINGS)
    now = plugin.view(101.2)
    assert now["fresh"] == {word: 1} and now["tips"] is False and now["secs"] == 119
    assert plugin.view(103.0)["fresh"] == {}  # the pop is over a second later
    assert plugin.view(100.0 + 120 * 0.8)["tips"] is True  # the last quarter: first letters show
    assert plugin.WordBloomSource.defaults["first_letters"] is True
    assert plugin.paint(plugin.view(101.2), dict(plugin.WordBloomSource.defaults), 0.5).width() == plugin.W // 2


def test_only_a_line_that_is_just_the_word_is_a_guess():
    assert wb.guess_of("Flower") == "flower" and wb.guess_of("  flower!! ") == "flower"
    for line in ("i think it is flower", "flower?? maybe", "flower lower", "@Moss flower", "flow3r", "fl", "!flower now"):
        assert wb.guess_of(line) == "", line
    game = _game()
    assert game.guess(wb.guess_of(f"is it {game.level.rows[0]}"), "twitch:1", "Fern", "twitch", 1.0, SETTINGS) is None
    assert not game.level.found


def test_big_blooms_hide_two_petals_that_open_one_at_a_time():
    game = wb.Game(random.Random(5))
    level = game.start(100.0, {**SETTINGS, "level_s": 200}, 20)  # 7 petals
    assert len(level.letters) == 7 and len(level.hiddens) == 2 and level.shown_letters().count("?") == 2
    first, second = (level.letters[i] for i in level.hiddens)
    level.shuffle(random.Random(1))
    assert [level.letters[i] for i in level.hiddens] == [first, second]
    game.tick(199.0, SETTINGS)
    assert len(level.hiddens) == 2
    game.tick(201.0, SETTINGS)  # halfway: one opens
    assert len(level.hiddens) == 1 and level.letters[level.hiddens[0]] == second
    game.tick(249.0, SETTINGS)
    assert len(level.hiddens) == 1
    game.tick(251.0, SETTINGS)  # three quarters in: the other
    assert not level.hiddens and level.hidden == -1 and "?" not in level.shown_letters()


def test_a_find_with_a_hidden_letter_opens_that_petal():
    game = wb.Game(random.Random(5))
    level = game.start(100.0, {**SETTINGS, "level_s": 200}, 20)
    late = level.letters[level.hiddens[1]]
    early = level.letters[level.hiddens[0]]
    word = next((w for w in level.rows if late in w and early not in w), None)
    if word is None:
        word = level.root
    found = game.guess(word, "twitch:1", "Fern", "twitch", 101.0, SETTINGS)
    assert found["opened"] and len(level.hiddens) == 1


def test_the_golden_word_gives_triple_and_counts_toward_the_goal():
    game = _game()
    level = game.level
    assert level.golden in level.rows and len(level.golden) != len(level.root)
    plain = sum(wb.Level.leaves_of(w, level.root) for w in level.rows)
    assert level.total() == plain + 2 * len(level.golden)
    found = game.guess(level.golden, "twitch:1", "Fern", "twitch", 1.0, SETTINGS)
    assert found["golden"] and found["leaves"] == 3 * len(level.golden) and level.earned() == found["leaves"]
    off = wb.Game(random.Random(3))
    assert off.start(0.0, {**SETTINGS, "golden_word": False}, 1).golden == ""


def test_finds_in_the_last_seconds_give_double():
    game = wb.Game(random.Random(3))
    level = game.start(100.0, {**SETTINGS, "level_s": 120, "golden_word": False}, 1)
    a, b, c = level.rows[:3]
    assert game.guess(a, "twitch:1", "Fern", "twitch", 199.0, SETTINGS)["leaves"] == len(a)
    found = game.guess(b, "twitch:2", "Moss", "twitch", 201.0, SETTINGS)
    assert found["rush"] and found["leaves"] == 2 * len(b)
    tie = game.guess(b, "kick:3", "Bud", "kick", 201.5, SETTINGS)
    assert tie["leaves"] == found["leaves"]
    assert game.guess(c, "kick:4", "Ivy", "kick", 205.0, {**SETTINGS, "rush": False})["leaves"] == len(c)
    short = wb.Game(random.Random(3))
    quick = short.start(0.0, {**SETTINGS, "level_s": 30}, 1)
    assert not quick.rush(15.0)  # a level this short has no last-seconds double
