"""Word Bloom: the levels, finds, stars, restarts, boards, chat and controls."""

from __future__ import annotations

import random
from collections import Counter
from types import SimpleNamespace

import pytest

from sprigcast import word_bloom as wb

SETTINGS = {"trick_petal": False, "level_s": 180, "find_wait_s": 5, "auto_restart": True, "next_s": 12, "stars_skip": True, "idle_pause": False, "pass_bonus": 0,
            "when_failed": "again"}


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
    assert found["leaves"] == wb.points(word) and level.found[word]["name"] == "Fern"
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
    assert tie["tie"] and tie["leaves"] == wb.points(word)
    assert game.level.found[word]["also"] == ["youtube:2"] and game.level.earned() == wb.points(word)
    assert game.level.scores["youtube:2"]["leaves"] == wb.points(word)


def test_the_bloom_word_gives_double():
    game = _game()
    found = game.guess(game.level.root, "youtube:9", "Moss", "youtube", 1.0, SETTINGS)
    assert found["bloom"] and found["leaves"] == 2 * wb.points(game.level.root)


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

REAL: dict = {}  # the store plugin's own _say and _reward, before the fixture stands in for them


@pytest.fixture()
def plugin(monkeypatch):
    from sprigcast.store import word_bloom as plugin

    said, given = [], []
    REAL.setdefault("say", plugin._say)
    REAL.setdefault("reward", plugin._reward)
    monkeypatch.setattr(plugin, "_say", lambda text, settings, places=None: said.append(text))
    monkeypatch.setattr(plugin, "_reward", lambda key, name, leaves, settings: given.append((key, leaves)))
    monkeypatch.setattr(plugin, "_blocked", lambda: set())
    monkeypatch.setattr(plugin, "BOOK", wb.Book())
    monkeypatch.setattr(wb, "today", lambda: "2026-12-24")
    plugin.BOOK.daily = "2026-12-24"  # today's Daily Bloom was played: these tests play normal levels
    monkeypatch.setattr(plugin, "GAME", wb.Game(random.Random(4)))
    monkeypatch.setattr(plugin, "_STATE", {"held": False, "seen": None, "version": -1, "mixed": 0.0, "settings": {}})
    monkeypatch.setattr(plugin, "live_for_viewers", lambda: 1.0)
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
    monkeypatch.setattr(plugin, "live_for_viewers", lambda: None)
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
    level = plugin.GAME.level
    word = level.rows[0]
    plugin.GAME.guess(word, "twitch:1", "Fern", "twitch", 7.5, settings)
    left = wb.seconds_left(level, 8.0)
    plugin.pause(settings, 8.0)
    plugin.tick(settings, 9.0)
    plugin.tick(settings, 500.0)
    assert plugin._answer()["state"] == "paused" and plugin.view(500.0)["state"] == "paused"
    assert plugin.GAME.level is level and word in level.found  # the level and its finds are kept
    assert not plugin.is_guess(level.rows[1])
    plugin.resume(settings, 600.0)
    assert plugin.GAME.state == "playing" and plugin.GAME.level is level
    assert wb.seconds_left(level, 600.0) == left and plugin.is_guess(level.rows[1])  # and so is the time left


def test_next_level_by_hand_when_restart_is_off(plugin):
    settings = {**plugin.WordBloomSource.defaults, "auto_restart": False, "level_s": 10,
                "when_failed": "again"}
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
    level = game.start(100.0, {**SETTINGS, "level_s": 200}, 21)  # 7 petals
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
    level = game.start(100.0, {**SETTINGS, "level_s": 200}, 21)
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
    assert level.total() == plain + 2 * wb.points(level.golden)
    found = game.guess(level.golden, "twitch:1", "Fern", "twitch", 1.0, SETTINGS)
    assert found["golden"] and found["leaves"] == 3 * wb.points(level.golden) and level.earned() == found["leaves"]
    off = wb.Game(random.Random(3))
    assert off.start(0.0, {**SETTINGS, "golden_word": False}, 1).golden == ""


def test_finds_in_the_last_seconds_give_double():
    game = wb.Game(random.Random(3))
    level = game.start(100.0, {**SETTINGS, "level_s": 120, "golden_word": False}, 1)
    a, b, c = level.rows[:3]
    assert game.guess(a, "twitch:1", "Fern", "twitch", 199.0, SETTINGS)["leaves"] == wb.points(a)
    found = game.guess(b, "twitch:2", "Moss", "twitch", 201.0, SETTINGS)
    assert found["rush"] and found["leaves"] == 2 * wb.points(b)
    tie = game.guess(b, "kick:3", "Bud", "kick", 201.5, SETTINGS)
    assert tie["leaves"] == found["leaves"]
    assert game.guess(c, "kick:4", "Ivy", "kick", 205.0, {**SETTINGS, "rush": False})["leaves"] == wb.points(c)
    short = wb.Game(random.Random(3))
    quick = short.start(0.0, {**SETTINGS, "level_s": 30}, 1)
    assert not quick.rush(15.0)  # a level this short has no last-seconds double


def _off_board(level, short=0):
    """A real word with no row: one the letters spell (short=0) or one letter off (short=1)."""
    _easy, every = wb.words()
    have = Counter(level.letters)
    for word in sorted(every):
        if 3 <= len(word) <= len(level.letters) and word not in level.rows \
                and sum((Counter(word) - have).values()) == short:
            return word
    return None


def test_a_real_word_with_no_row_is_a_bonus_word_once():
    game = wb.Game(random.Random(2))
    level = game.start(0.0, {**SETTINGS, "find_wait_s": 0}, 30)  # a boss level: more words than rows
    word = _off_board(level)
    assert word, "no bonus word in this bloom"
    found = game.guess(word, "twitch:1", "Fern", "twitch", 1.0, {**SETTINGS, "find_wait_s": 0})
    assert found["bonus"] and found["leaves"] == wb.BONUS_LEAVES and word in level.bonus
    assert word not in level.found and level.earned() == 0  # no row filled, nothing toward the goal
    assert level.scores["twitch:1"]["leaves"] == wb.BONUS_LEAVES and level.scores["twitch:1"]["found"] == []
    assert game.guess(word, "twitch:2", "Moss", "twitch", 2.0, SETTINGS) is None  # once a level
    other = wb.Game(random.Random(2))
    other.start(0.0, SETTINGS, 30)
    assert other.guess(word, "twitch:1", "Fern", "twitch", 1.0, {**SETTINGS, "bonus_words": False}) is None


def test_a_real_word_one_letter_off_only_shakes_the_flower():
    game = _game()
    level = game.level
    word = _off_board(level, short=1)
    assert game.guess(word, "twitch:1", "Fern", "twitch", 5.0, SETTINGS) is None
    assert game.wobble_at == 5.0 and game.cues[-1][1] == "miss" and not level.scores
    game.guess(word, "twitch:2", "Moss", "twitch", 5.5, SETTINGS)
    assert game.wobble_at == 5.0  # not again so soon
    assert game.guess("zzzzz", "twitch:3", "Bud", "twitch", 9.0, SETTINGS) is None and game.wobble_at == 5.0


def test_the_third_find_in_a_level_puts_a_viewer_on_a_roll():
    game = wb.Game(random.Random(1))
    quick = {**SETTINGS, "find_wait_s": 0, "golden_word": False}
    level = game.start(0.0, quick, 7)
    finds = [game.guess(w, "twitch:1", "Fern", "twitch", 1.0 + i, quick) for i, w in enumerate(level.rows[:4])]
    assert [f["streak"] for f in finds] == [0, 0, wb.STREAK_BONUS, 0]
    row = level.scores["twitch:1"]
    assert row["roll"] and row["leaves"] == sum(wb.points(w) for w in level.rows[:4]) + wb.STREAK_BONUS
    assert level.earned() == sum(wb.points(w) for w in level.rows[:4])  # the goal counts the words only


def test_every_tenth_level_is_a_boss_level_and_stars_never_skip_it():
    assert wb.is_boss(10) and wb.is_boss(40) and not wb.is_boss(11) and not wb.is_boss(0)
    assert wb.after(8, 3) == 10 and wb.after(9, 1) == 10 and wb.after(10, 3) == 13 and wb.after(3, 2) == 5
    game = wb.Game(random.Random(4))
    quick = {**SETTINGS, "find_wait_s": 0, "golden_word": False, "streaks": False, "rush": False}
    level = game.start(0.0, quick, 10)
    assert level.boss and len(level.letters) == wb.letters_for(10) + 1 and level.ends == 270.0
    for i, word in enumerate(level.rows):
        game.guess(word, f"twitch:{i % 2}", "Fern" if i % 2 == 0 else "Moss", "twitch", 1.0 + i, quick)
    before = {k: r["leaves"] for k, r in level.scores.items()}
    result = game.tick(100.0, quick)
    assert result["boss"] and result["doubled"] and result["stars"] == 3 and game.number == 13
    assert {r["key"]: r["leaves"] for r in result["scores"]} == {k: 2 * n for k, n in before.items()}
    assert {r["key"]: r["boss"] for r in result["scores"]} == before
    plain = wb.Game(random.Random(4))
    assert not plain.start(0.0, {**quick, "boss_levels": False}, 10).boss


def test_the_game_cues_a_sound_for_each_moment():
    game = wb.Game(random.Random(1))
    quick = {**SETTINGS, "find_wait_s": 0}
    level = game.start(0.0, quick, 7)
    assert game.cues[-1] == (1, "level")
    game.guess(level.golden, "twitch:1", "Fern", "twitch", 1.0, quick)
    game.guess(level.root, "twitch:2", "Moss", "twitch", 2.0, quick)
    names = [name for _n, name in game.cues]
    assert "golden" in names and "bloom" in names
    assert [n for n, _ in game.cues] == list(range(1, len(game.cues) + 1))
    for i in range(60):
        game.cue("tick")
    assert len(game.cues) == wb.CUES_KEPT and game.cues[-1][0] == len(names) + 60


def test_the_clock_waits_while_chat_is_quiet_and_runs_on_a_guess():
    game = wb.Game(random.Random(1))
    quick = {**SETTINGS, "level_s": 300, "idle_s": 60, "idle_pause": True}
    level = game.start(0.0, quick, 7)
    for now in range(1, 60):
        game.tick(float(now), quick)
    assert not game.idle and wb.seconds_left(level, 59.0) == 241
    for now in range(60, 200):
        game.tick(float(now), quick)
    assert game.idle and wb.seconds_left(level, 199.0) == 241 and len(level.hiddens) == 1  # nothing moved on
    game.guess("zzzzz", "twitch:1", "Fern", "twitch", 199.5, quick)  # any guess wakes it
    assert not game.idle
    game.tick(200.0, quick)
    game.tick(210.0, quick)
    assert wb.seconds_left(level, 210.0) == 230
    off = wb.Game(random.Random(1))
    still = off.start(0.0, {**quick, "idle_pause": False}, 7)
    for now in range(1, 200):
        off.tick(float(now), {**quick, "idle_pause": False})
    assert not off.idle and wb.seconds_left(still, 199.0) == 101
    endless = wb.Game(random.Random(1))
    endless.start(0.0, {**quick, "level_s": 0}, 7)
    endless.tick(500.0, {**quick, "level_s": 0})
    assert not endless.idle  # no clock, nothing to pause


def test_the_board_tells_of_word_counts_reached_and_new_best_rounds():
    book = wb.Book()
    assert book.add_round([{"key": "twitch:1", "name": "Fern", "leaves": 40, "words": 24}], 3, 1.0) == []
    marks = book.add_round([{"key": "twitch:1", "name": "Fern", "leaves": 12, "words": 3},
                            {"key": "kick:2", "name": "Moss", "leaves": 5, "words": 1}], 4, 2.0)
    assert marks == [{"key": "twitch:1", "name": "Fern", "kind": "words", "value": 25}]
    assert book.best["twitch:1"]["words"] == 27 and book.best["twitch:1"]["best"] == 40
    marks = book.add_round([{"key": "twitch:1", "name": "Fern", "leaves": 55, "words": 30},
                            {"key": "kick:2", "name": "Moss", "leaves": 7, "words": 2}], 5, 3.0)
    assert {"key": "twitch:1", "name": "Fern", "kind": "best", "value": 55} in marks
    assert {"key": "twitch:1", "name": "Fern", "kind": "words", "value": 50} in marks
    assert all(m["key"] != "kick:2" for m in marks)  # a small new best isn't news
    assert book.best["twitch:1"]["words"] == 57


def test_a_newcomers_chat_shows_how_to_play_once(plugin, monkeypatch):
    settings = dict(plugin.WordBloomSource.defaults)
    plugin._STATE.update(tip_at=-999.0, greeted=set())
    plugin.tick(settings, 0.0)
    feed = SimpleNamespace(version=1, snapshot=lambda: (1, []))
    monkeypatch.setattr(plugin, "FEED", feed)
    plugin.read_chat(settings, 1.0)
    feed.version, feed.snapshot = 2, lambda: (2, [_line("hi everyone", at=2.0)])
    plugin.read_chat(settings, 2.0)
    assert plugin.view(3.0)["tip"] == "" and plugin.view(2.0 + plugin.TIP_S + 1)["tip"] is None
    feed.version, feed.snapshot = 3, lambda: (3, [_line("what is this", "kick", "Ivy", "2", at=20.0)])
    plugin.read_chat(settings, 20.0)
    assert plugin._STATE["tip_at"] == 2.0  # not again so soon
    word = plugin.GAME.level.rows[0]
    feed.version, feed.snapshot = 4, lambda: (4, [_line(word, at=200.0), _line("nice one", at=201.0)])
    plugin.read_chat(settings, 201.0)
    assert plugin._STATE["tip_at"] == 2.0  # someone who has played isn't a newcomer


def test_milestones_are_one_chat_line(plugin):
    line = plugin.milestone_words([{"key": "a", "name": "Fern", "kind": "best", "value": 31},
                                   {"key": "b", "name": "Moss", "kind": "words", "value": 1000}])
    assert line == "Word Bloom: Moss has found 1,000 words · Fern set a new best round (31 Leaves)!"


def test_a_ready_made_look_paints_its_own_colours(plugin):
    from PySide6.QtWidgets import QApplication

    _app = QApplication.instance() or QApplication([])
    settings = dict(plugin.WordBloomSource.defaults)
    own = plugin.paint(plugin.sample_view(), settings, 0.5)
    night = plugin.paint(plugin.sample_view(), {**settings, "theme": "night"}, 0.5)
    assert own.size() == night.size() and own != night
    assert set(plugin.THEMES) == {k for k, _ in plugin.WordBloomSource.choices["theme"]} - {"own"}


def test_a_level_carries_on_after_the_stream_or_sprigcast_stops(plugin, monkeypatch):
    settings = dict(plugin.WordBloomSource.defaults)
    plugin.tick(settings, 0.0)
    level = plugin.GAME.level
    word = level.rows[0]
    feed = SimpleNamespace(version=1, snapshot=lambda: (1, []))
    monkeypatch.setattr(plugin, "FEED", feed)
    plugin.read_chat(settings, 1.0)
    feed.version, feed.snapshot = 2, lambda: (2, [_line(word, at=30.0)])
    plugin.read_chat(settings, 30.0)
    kept = plugin.BOOK.kept
    assert kept and word in kept["found"] and kept["left"] == 150.0  # kept as each word is found
    monkeypatch.setattr(plugin, "live_for_viewers", lambda: None)
    plugin.tick(settings, 40.0)
    assert plugin.GAME.state == "stopped" and plugin.BOOK.kept["left"] == 140.0 and not plugin.BOOK.rows
    # SprigCast closed and opened: a new game reads the board's file
    import json

    monkeypatch.setattr(plugin, "GAME", wb.Game(random.Random(9)))
    plugin.BOOK.kept = json.loads(json.dumps(plugin.BOOK.kept))
    monkeypatch.setattr(plugin, "live_for_viewers", lambda: 1.0)
    plugin.tick(settings, 5000.0)
    back = plugin.GAME.level
    assert back.root == level.root and back.letters == level.letters and back.rows == level.rows
    assert word in back.found and back.hiddens == level.hiddens and back.golden == level.golden
    assert wb.seconds_left(back, 5000.0) == 140 and "twitch:1" in back.scores
    assert "carries on" in plugin.GAME.lines[-1][1] and plugin.BOOK.kept is None
    plugin.next_level(settings, 5001.0)
    assert plugin.BOOK.rows["twitch:1"]["words"] == 1  # counted once, when the level ends


def test_a_kept_level_not_carried_on_still_counts(plugin, monkeypatch):
    settings = dict(plugin.WordBloomSource.defaults)
    plugin.tick(settings, 0.0)
    level = plugin.GAME.level
    plugin.GAME.guess(level.rows[0], "twitch:1", "Fern", "twitch", 1.0, settings)
    monkeypatch.setattr(plugin, "live_for_viewers", lambda: None)
    plugin.tick(settings, 2.0)
    monkeypatch.setattr(plugin, "live_for_viewers", lambda: 1.0)
    plugin.start_over(settings, 3.0)
    assert plugin.GAME.level.root != level.root or plugin.GAME.level.found == {}
    assert plugin.BOOK.rows["twitch:1"]["words"] == 1 and plugin.BOOK.kept is None
    assert wb.Level.from_kept({"number": 1, "root": "flower", "letters": list("flowre"), "rows": ["flow"]}, 0.0) is None
    assert wb.Level.from_kept(level.kept(5.0), 9.0, blocked={level.rows[1]}) is None


def test_risky_words_are_never_asked_of_chat(plugin, monkeypatch):
    easy, every = wb.words()
    assert not (wb.NEVER & every) and len(every) > 24_000
    from sprigcast.chat import automod

    assert not {w for w in automod.BLOCKED_WORDS if w.isalpha()} & every
    fake = SimpleNamespace(get=lambda: {"words": ["Flower", "two words", "lower"]})
    monkeypatch.setattr(automod, "one", lambda: fake)
    monkeypatch.undo()  # (the fixture's own stand-in for _blocked goes too)
    monkeypatch.setattr(automod, "one", lambda: fake)
    blocked = plugin._blocked()
    assert {"flower", "lower"} <= blocked and "two words" not in blocked


def test_auto_mod_does_not_call_a_guess_the_same_message_again(plugin, tmp_path):
    from sprigcast.chat import automod

    assert plugin.is_guess in automod.GAME_GUESSES
    mod = automod.AutoMod(tmp_path / "automod.json")
    mod.apply({"on": True, "rules": {"repeat": True}, "repeat_count": 3}, save=False)
    settings = dict(plugin.WordBloomSource.defaults)
    plugin.tick(settings, 0.0)
    word = plugin.GAME.level.rows[0]
    said = [mod.rules_for(word, "twitch", (), "fern", remember=True) for _ in range(5)]
    assert all("repeat" not in rules for rules in said)
    chatter = [mod.rules_for("first first first", "twitch", (), "fern", remember=True) for _ in range(3)]
    assert "repeat" in chatter[-1]  # anything that isn't a guess is still counted
    plugin.GAME.stop()
    again = [mod.rules_for(word, "twitch", (), "moss", remember=True) for _ in range(3)]
    assert "repeat" in again[-1]  # and so is the same word when no level is on


def test_a_level_not_passed_stays_until_it_is():
    game = wb.Game(random.Random(1))
    stay = {**SETTINGS, "when_failed": "stay", "find_wait_s": 0, "golden_word": False, "rush": False}
    level = game.start(0.0, stay, 7)
    game.guess(level.rows[0], "twitch:1", "Fern", "twitch", 1.0, stay)
    assert game.tick(181.0, stay) is None  # time's up, short of the goal: the same board carries on
    assert game.state == "playing" and game.level is level and level.rows[0] in level.found
    assert level.more_time == 1 and level.ends == 361.0 and game.number == 7
    at = 182.0
    for word in level.rows[1:]:
        if level.stars():
            break
        game.guess(word, "twitch:1", "Fern", "twitch", at, stay)
        at += 1
    assert level.stars() >= 1 and game.state == "playing"  # passed, and the clock still runs for more
    result = game.tick(361.0, stay)
    assert result["passed"] and game.state == "between" and game.number > 7


def test_a_level_not_passed_is_game_over_and_the_next_game_starts_at_level_one():
    game = wb.Game(random.Random(1))
    rules = {**SETTINGS, "when_failed": "over"}
    game.start(0.0, rules, 7)
    result = game.tick(181.0, rules)
    assert result["over"] and not result["ended"] and not result["passed"] and result["number"] == 7
    assert game.number == 1 and game.state == "between"
    game.tick(181.0 + 13, rules)
    assert game.state == "playing" and game.level.number == 1
    by_hand = wb.Game(random.Random(1))
    by_hand.start(0.0, {**rules, "auto_restart": False}, 7)
    by_hand.tick(181.0, {**rules, "auto_restart": False})
    assert by_hand.state == "waiting" and by_hand.number == 1


def test_reaching_the_goal_moves_on_when_the_time_runs_out():
    game = wb.Game(random.Random(1))
    rules = {**SETTINGS, "when_failed": "over", "find_wait_s": 0}
    level = game.start(0.0, rules, 7)
    at = 1.0
    for word in level.rows:
        if level.stars():
            break
        game.guess(word, "twitch:1", "Fern", "twitch", at, rules)
        at += 1
    result = game.tick(181.0, rules)
    assert result["passed"] and not result["over"] and game.number > 7


def test_start_and_end_game_by_button_command_and_api(plugin, monkeypatch):
    settings = dict(plugin.WordBloomSource.defaults)
    assert {"wordbloom.start", "wordbloom.end"} <= set(plugin.ACTIONS)
    assert {"wordbloom:start", "wordbloom:end"} <= set(plugin.HOTKEYS)
    plugin.tick(settings, 0.0)
    plugin.next_level(settings, 1.0)
    level = plugin.GAME.level
    plugin.GAME.guess(level.rows[0], "twitch:1", "Fern", "twitch", 2.0, settings)
    plugin.end_game(settings, 3.0)
    assert plugin._answer()["state"] == "ended" and plugin.BOOK.rows["twitch:1"]["words"] == 1
    assert plugin.GAME.result["over"] and plugin.GAME.result["ended"] and "ended" in plugin.said[-1]
    for now in (4.0, 60.0, 600.0):
        plugin.tick(settings, now)
    assert plugin.GAME.state == "waiting" and plugin.view(600.0)["result"]["ended"]  # nothing starts on its own
    plugin.start_game(settings, 601.0)
    assert plugin._answer()["state"] == "playing" and plugin.GAME.level.number == 1
    # moderators in chat
    feed = SimpleNamespace(version=1, snapshot=lambda: (1, []))
    monkeypatch.setattr(plugin, "FEED", feed)
    plugin.read_chat(settings, 602.0)
    feed.version, feed.snapshot = 2, lambda: (2, [_line("!bloom end", at=603.0)])
    plugin.read_chat(settings, 603.0)
    assert plugin._answer()["state"] == "playing"  # not from a viewer
    feed.version, feed.snapshot = 3, lambda: (3, [_line("!bloom end", at=604.0, badges=("moderator",))])
    plugin.read_chat(settings, 604.0)
    assert plugin._answer()["state"] == "ended"
    feed.version, feed.snapshot = 4, lambda: (4, [_line("!bloom start", at=605.0, badges=("broadcaster",))])
    plugin.tick(settings, 605.0)
    assert plugin._answer()["state"] == "playing" and plugin.GAME.level.number == 1


def test_game_over_shows_on_the_card_and_in_chat(plugin):
    settings = {**plugin.WordBloomSource.defaults, "level_s": 30, "idle_pause": False}
    plugin.tick(settings, 0.0)
    plugin.tick(settings, 31.0)
    assert plugin._answer()["state"] == "over" and "Game over at level 1" in plugin.said[-1]
    shown = plugin.view(32.0)
    assert shown["result"]["over"] and shown["result"]["next"] == 1
    from PySide6.QtWidgets import QApplication

    _app = QApplication.instance() or QApplication([])
    assert not plugin.paint(shown, settings, 0.5).isNull()


def test_passing_a_level_gives_more_for_each_word_a_viewer_found():
    game = wb.Game(random.Random(1))
    rules = {**SETTINGS, "pass_bonus": 2, "find_wait_s": 0, "golden_word": False, "streaks": False, "rush": False}
    level = game.start(0.0, rules, 7)
    game.guess(level.rows[0], "kick:9", "Moss", "kick", 1.0, rules)  # one word
    at = 2.0
    for word in level.rows[1:]:
        if level.stars():
            break
        game.guess(word, "twitch:1", "Fern", "twitch", at, rules)  # several
        at += 1
    before = {k: (r["leaves"], r["words"]) for k, r in level.scores.items()}
    assert before["twitch:1"][1] > 1
    result = game.tick(181.0, rules)
    assert result["passed"] and result["pass_bonus"] == 2
    rows = {r["key"]: r for r in result["scores"]}
    assert rows["kick:9"]["pass"] == 2 and rows["kick:9"]["leaves"] == before["kick:9"][0] + 2
    assert rows["twitch:1"]["pass"] == 2 * before["twitch:1"][1]
    assert rows["twitch:1"]["leaves"] == before["twitch:1"][0] + 2 * before["twitch:1"][1]
    missed = wb.Game(random.Random(1))
    lost = missed.start(0.0, rules, 7)
    missed.guess(lost.rows[0], "kick:9", "Moss", "kick", 1.0, rules)
    result = missed.tick(181.0, rules)
    assert not result["passed"] and result["pass_bonus"] == 0 and "pass" not in result["scores"][0]


def test_the_pass_bonus_is_given_as_leaves(plugin):
    settings = {**plugin.WordBloomSource.defaults, "find_wait_s": 0, "streaks": False}
    plugin.tick(settings, 0.0)
    level = plugin.GAME.level
    for i, word in enumerate(level.rows):
        plugin.GAME.guess(word, "twitch:1", "Fern", "twitch", 1.0 + i, settings)
    plugin.tick(settings, 60.0)
    assert plugin.given[-1] == ("twitch:1", 2 * len(level.rows)) and "+2 Leaves for each word" in plugin.said[-1]


def test_a_word_gives_leaves_by_how_hard_it_is():
    easy, every = wb.words()
    common = next(w for w in sorted(easy) if len(w) == 4)
    rare = next(w for w in sorted(every - easy) if len(w) == 4)
    assert wb.points(common) == 4 and wb.points(rare) == 4 + wb.RARE_LEAVES
    lengths = [wb.points(next(w for w in sorted(easy) if len(w) == n)) for n in range(3, 9)]
    assert lengths == [3, 4, 6, 8, 11, 14] and lengths == sorted(lengths)
    root = next(w for w in sorted(easy) if len(w) == 6)
    assert wb.points(root, root) == 16 and wb.Level.leaves_of(root, root) == 16


def test_chat_hears_who_found_each_word_and_what_it_gave(plugin, monkeypatch):
    settings = {**plugin.WordBloomSource.defaults, "golden_word": False}
    plugin.tick(settings, 0.0)
    level = plugin.GAME.level
    a, b = [w for w in level.rows if w != level.root][:2]
    feed = SimpleNamespace(version=1, snapshot=lambda: (1, []))
    monkeypatch.setattr(plugin, "FEED", feed)
    plugin.read_chat(settings, 1.0)
    feed.version, feed.snapshot = 2, lambda: (2, [_line(a, at=2.0), _line(b, "kick", "Ivy", "2", at=2.5),
                                                  _line("not a guess at all", "kick", "Ivy", "2", at=2.6)])
    plugin.said.clear()
    plugin.read_chat(settings, 3.0)
    assert plugin.said == [f"✓ Fern found {a.upper()} +{wb.points(a)} · Ivy found {b.upper()} +{wb.points(b)}"]
    assert plugin.given == [("twitch:1", wb.points(a)), ("kick:2", wb.points(b))]
    shown = dict((row[0], row[6]) for row in plugin.view(3.0)["rows"])
    assert shown[level.root] == wb.points(level.root, level.root)  # each empty row shows what it's worth
    quiet = {**settings, "say_finds": False}
    c = next(w for w in level.rows if w not in (a, b, level.root))
    feed.version, feed.snapshot = 3, lambda: (3, [_line(c, "youtube", "Moss", "3", at=10.0)])
    plugin.said.clear()
    plugin.read_chat(quiet, 10.0)
    assert not plugin.said and c in level.found


def test_quick_answers_all_count_and_a_wait_keeps_them_in_line():
    game = wb.Game(random.Random(4))
    level = game.start(0.0, {**SETTINGS, "find_wait_s": 0}, 30)
    words = [w for w in level.rows if w != level.root][:4]
    quick = {**SETTINGS, "find_wait_s": 0}
    assert all(game.guess(w, "twitch:1", "Fern", "twitch", 1.0, quick) for w in words)  # no wait: every one counts
    game = wb.Game(random.Random(4))
    level = game.start(0.0, SETTINGS, 30)
    words = [w for w in level.rows if w != level.root][:3]
    assert game.guess(words[0], "twitch:1", "Fern", "twitch", 1.0, SETTINGS)
    assert game.guess(words[1], "twitch:1", "Fern", "twitch", 1.2, SETTINGS) is None  # waiting: kept, not lost
    assert game.guess(words[2], "twitch:1", "Fern", "twitch", 1.4, SETTINGS) is None
    assert game.due(3.0, SETTINGS) == []
    assert [f["word"] for _k, f in game.due(6.1, SETTINGS)] == [words[1]]  # one after each wait, in the order typed
    assert game.guess(words[2], "kick:2", "Ivy", "kick", 7.0, SETTINGS)  # someone else got there first
    assert game.due(12.0, SETTINGS) == [] and not game.queued
    assert level.scores["twitch:1"]["words"] == 2
    assert wb.WAIT_DEFAULT == 0


def test_answers_that_arrive_in_the_same_instant_are_all_read(plugin, monkeypatch):
    settings = dict(plugin.WordBloomSource.defaults)
    plugin.tick(settings, 0.0)
    level = plugin.GAME.level
    words = [w for w in level.rows if w != level.root][:3]
    lines = [_line("hello", at=1.0)]
    feed = SimpleNamespace(version=1, snapshot=lambda: (feed.version, list(lines)))
    monkeypatch.setattr(plugin, "FEED", feed)
    plugin.read_chat(settings, 1.0)
    lines.append(_line(words[0], at=2.0))
    feed.version = 2
    plugin.read_chat(settings, 2.0)
    lines.extend([_line(words[1], at=2.0), _line(words[2], at=2.0)])  # the same instant as the one read already
    feed.version = 3
    plugin.read_chat(settings, 3.0)
    assert len(level.found) == 3 and len(plugin.given) == 3
    assert sum(text.startswith("✓") for text in plugin.said) == 2


def test_when_time_runs_out_the_missed_words_fill_in_before_the_result(plugin):
    settings = {**plugin.WordBloomSource.defaults, "next_s": 12}
    plugin.tick(settings, 0.0)
    level = plugin.GAME.level
    word = [w for w in level.rows if w != level.root][0]
    assert plugin.GAME.guess(word, "twitch:1", "Fern", "twitch", 1.0, settings)
    assert not any(row[7] for row in plugin.view(2.0)["rows"])  # nothing is given away while the level is on
    plugin.GAME.end_level(100.0, settings)
    first = plugin.view(100.1)
    assert first["reveal"] >= 1 and 1 <= sum(row[7] for row in first["rows"]) <= len(level.rows) - 1
    shown = plugin.view(102.0)
    assert sum(row[7] for row in shown["rows"]) == len(level.rows) - 1 and shown["reveal"] is not None
    assert not [row for row in shown["rows"] if row[0] == word][0][7]  # the found word stays a find
    later = plugin.view(100.0 + plugin.REVEAL_S + 0.1)
    assert "reveal" not in later and later["result"]["burst"] is not None or later["result"]["stars"] == 0
    assert sum(row[7] for row in later["rows"]) == len(level.rows) - 1  # still there behind the result
    plugin.paint(first, settings, 0.5), plugin.paint(later, settings, 0.5)


def test_every_row_can_be_spelled_from_the_letters_on_the_petals():
    game = wb.Game(random.Random(11))
    for number in [*range(1, 61)] * 5:
        level = game.start(0.0, SETTINGS, number)
        have = Counter(level.letters)
        assert level.root in level.rows and len(set(level.rows)) == len(level.rows)
        assert not [w for w in level.rows if Counter(w) - have], (number, level.letters, level.rows)


def test_rarer_real_words_count_as_bonus_words_but_are_never_asked_for():
    easy, every = wb.words()
    more = wb.accepted()
    assert every < more and "tine" in more and "tine" not in every and not (wb.NEVER & more)
    game = wb.Game(random.Random(4))
    quick = {**SETTINGS, "find_wait_s": 0}
    for number in range(1, 400):
        level = game.start(0.0, quick, 20)
        assert all(w in every for w in level.rows)
        have = Counter(level.letters)
        rare = [w for w in more - every if len(w) <= len(level.letters) and not (Counter(w) - have) and w not in level.blocked]
        if rare:
            found = game.guess(rare[0], "twitch:1", "Fern", "twitch", 1.0, quick)
            assert found and found["bonus"] and found["leaves"] == wb.BONUS_LEAVES
            return
    raise AssertionError("no level had a rarer word to try")


def test_a_hint_for_points_shows_a_letter_and_locks_the_word_to_the_buyer(plugin, monkeypatch):
    settings = {**plugin.WordBloomSource.defaults, "hint_cost": 25}
    plugin.tick(settings, 0.0)
    level = plugin.GAME.level
    purse = {"twitch:1": 60}

    def spend(key, cost):
        if purse.get(key, 0) < cost:
            return False
        purse[key] = purse.get(key, 0) - cost
        return True

    monkeypatch.setattr(plugin, "_spend", spend)
    assert plugin.command("!bloom hint", "Ivy", "kick:2", "kick", False, settings, 1.0) == "hint"
    assert "costs 25 points" in plugin.said[-1] and not getattr(level, "hints", {})  # no points: nothing happens
    plugin.command("!bloom hint", "Fern", "twitch:1", "twitch", False, settings, 2.0)
    (word, hint), = level.hints.items()
    assert purse["twitch:1"] == 35 and word != level.root and len(hint["shown"]) == 1 \
        and "locked to Fern. Fern, you have 30 seconds" in plugin.said[-1]
    row = [r for r in plugin.view(3.0)["rows"] if r[0] == word][0]
    assert row[8] == (tuple(hint["shown"]), "Fern")
    plugin.paint(plugin.view(3.0), settings, 0.5)
    assert plugin.GAME.guess(word, "kick:2", "Ivy", "kick", 4.0, settings) is None and word not in level.found
    plugin.command("!bloom tip", "Fern", "twitch:1", "twitch", False, settings, 5.0)  # another letter, same word
    assert purse["twitch:1"] == 10 and len(level.hints) == 1 and len(level.hints[word]["shown"]) == 2
    plugin.command("!bloom hint", "Fern", "twitch:1", "twitch", False, settings, 6.0)
    assert purse["twitch:1"] == 10 and ("costs 25" in plugin.said[-1] or "no hint to give" in plugin.said[-1])
    assert [r for r in plugin.view(60.0)["rows"] if r[0] == word][0][8][1] == ""  # the lock ran out: letters stay
    assert plugin.GAME.guess(word, "kick:2", "Ivy", "kick", 60.0, settings)  # now anyone can
    game = wb.Game(random.Random(2))
    level = game.start(0.0, SETTINGS, 3)
    hint = level.give_hint("twitch:1", "Fern", 1.0, 45, game.rng)
    assert game.guess(hint["word"], "twitch:1", "Fern", "twitch", 2.0, SETTINGS)  # the buyer answers it
    assert level.hint_for("twitch:1", 3.0) == ""


def test_a_word_duel_in_chat_pays_the_pot_and_keeps_both_out_of_the_level(plugin, monkeypatch):
    settings = dict(plugin.WordBloomSource.defaults)
    plugin.tick(settings, 0.0)
    level = plugin.GAME.level
    purse = {"twitch:1": 100, "twitch:2": 100}

    def spend(key, cost):
        if purse.get(key, 0) < cost:
            return False
        purse[key] -= cost
        return True

    monkeypatch.setattr(plugin, "_spend", spend)
    monkeypatch.setattr(plugin, "_points", lambda key: purse.get(key, 0))
    monkeypatch.setattr(plugin, "_give_points", lambda key, amount, name: purse.__setitem__(key, purse[key] + amount))
    plugin.command("!bloom duel @Ivy 500", "Fern", "twitch:1", "twitch", False, settings, 1.0)
    assert plugin._STATE.get("duel") is None and "don't have 500" in plugin.said[-1]
    plugin.command("!bloom duel @Ivy 40", "Fern", "twitch:1", "twitch", False, settings, 2.0)
    assert plugin._STATE["duel"]["stage"] == "asked" and "challenges you" in plugin.said[-1] and purse["twitch:1"] == 100
    plugin.command("!bloom accept", "Moss", "twitch:3", "twitch", False, settings, 3.0)  # not the one asked
    assert plugin._STATE["duel"]["stage"] == "asked"
    plugin.command("!bloom accept", "Ivy", "twitch:2", "twitch", False, settings, 4.0)
    duel = plugin._STATE["duel"]
    assert duel["stage"] == "on" and purse == {"twitch:1": 60, "twitch:2": 60} and "for 80 points" in plugin.said[-1]
    assert sorted(duel["letters"]) == sorted(duel["root"]) and duel["letters"] != duel["root"]
    inside = sorted(w for w in wb.words()[1] if wb.duel_word(w, duel["letters"]))
    assert len(inside) >= 3
    row = [w for w in level.rows if w != level.root][0]
    lines = [_line("hello", at=1.0)]
    feed = SimpleNamespace(version=1, snapshot=lambda: (feed.version, list(lines)))
    monkeypatch.setattr(plugin, "FEED", feed)
    plugin.read_chat(settings, 5.0)
    lines.extend([_line(inside[0], user="Fern", uid="1", at=6.0), _line(inside[0], user="Ivy", uid="2", at=6.1),
                  _line(inside[1], user="Fern", uid="1", at=6.2), _line(inside[2], user="Ivy", uid="2", at=6.3),
                  _line("zzzz", user="Ivy", uid="2", at=6.4), _line(row, user="Fern", uid="1", at=6.5)])
    feed.version = 2
    plugin.read_chat(settings, 7.0)
    extra = int(wb.duel_word(row, duel["letters"]) and row not in inside[:3])
    assert len(duel["a"]["words"]) == 2 + extra and duel["b"]["words"] == [inside[2]]
    assert row not in level.found  # a duelist's words never reach the level
    plugin.tick(settings, 30.0)
    assert plugin._STATE["duel"] is not None
    plugin.tick(settings, 65.0)
    assert plugin._STATE["duel"] is None and purse == {"twitch:1": 140, "twitch:2": 60}
    assert f"Fern beats Ivy {2 + extra} words to 1 and takes 80 points" in plugin.said[-1]
    plugin.command("!bloom duel @Ivy 10", "Fern", "twitch:1", "twitch", False, settings, 70.0)
    plugin.tick(settings, 70.0 + wb.DUEL_ASK_S + 1)  # nobody answered
    assert plugin._STATE["duel"] is None and purse["twitch:1"] == 140 and "is off" in plugin.said[-1]
    plugin.command("!bloom duel @Ivy 10", "Fern", "twitch:1", "twitch", False, settings, 200.0)
    plugin.command("!bloom accept", "ivy", "twitch:2", "twitch", False, settings, 201.0)
    plugin.tick(settings, 300.0)  # no words either side: a tie, the points go back
    assert purse == {"twitch:1": 140, "twitch:2": 60} and "a tie" in plugin.said[-1]


def test_a_word_duel_works_with_no_level_on(plugin, monkeypatch):
    settings = dict(plugin.WordBloomSource.defaults)
    monkeypatch.setattr(plugin, "live_for_viewers", lambda: None)  # not live: the game itself waits
    purse = {"twitch:1": 50, "twitch:2": 50}
    monkeypatch.setattr(plugin, "_spend", lambda key, cost: purse.get(key, 0) >= cost and not purse.__setitem__(key, purse[key] - cost))
    monkeypatch.setattr(plugin, "_points", lambda key: purse.get(key, 0))
    monkeypatch.setattr(plugin, "_give_points", lambda key, amount, name: purse.__setitem__(key, purse[key] + amount))
    lines = [_line("hello", at=1.0)]
    feed = SimpleNamespace(version=1, snapshot=lambda: (feed.version, list(lines)))
    monkeypatch.setattr(plugin, "FEED", feed)
    plugin.tick(settings, 1.0)
    assert plugin.GAME.state == "stopped"
    lines.append(_line("!bloom duel @Ivy 20", user="Fern", uid="1", at=2.0))
    feed.version = 2
    plugin.tick(settings, 2.0)
    lines.append(_line("!bloom accept", user="Ivy", uid="2", at=3.0))
    feed.version = 3
    plugin.tick(settings, 3.0)
    duel = plugin._STATE["duel"]
    assert duel["stage"] == "on" and plugin.GAME.state == "stopped"
    word = sorted(w for w in wb.words()[1] if wb.duel_word(w, duel["letters"]))[0]
    lines.append(_line(word, user="Ivy", uid="2", at=4.0))
    feed.version = 4
    plugin.tick(settings, 4.0)
    plugin.tick(settings, 70.0)
    assert purse == {"twitch:1": 30, "twitch:2": 70} and plugin.GAME.state == "stopped"


def test_the_logbook_has_a_line_for_each_level_start_and_end_without_names(plugin, caplog):
    import logging

    settings = dict(plugin.WordBloomSource.defaults)
    with caplog.at_level(logging.INFO):
        plugin.tick(settings, 0.0)
        level = plugin.GAME.level
        word = [w for w in level.rows if w != level.root][0]
        plugin.GAME.guess(word, "youtube:9", "Fernbeetle", "youtube", 1.0, settings)
        plugin.GAME.guess(level.rows[-1] if level.rows[-1] not in (word, level.root) else level.rows[1], "youtube:9",
                          "Fernbeetle", "youtube", 2.0, settings)
        plugin._finish(plugin.GAME.end_level(50.0, settings), settings, 50.0)
    said = [r.getMessage() for r in caplog.records if r.getMessage().startswith("word bloom: level")]
    assert "starts" in said[0] and f"{len(level.rows)} words" in said[0]
    assert "over after 50 s" in said[-1] and "players youtube 1" in said[-1] and "most words by one player 2" in said[-1]
    assert not any("Fernbeetle" in line or word in line for line in said)


def test_wordbloom_get_says_when_the_clock_waits_for_a_quiet_chat(plugin):
    settings = {**plugin.WordBloomSource.defaults, "idle_pause": True, "idle_s": 30}
    plugin.tick(settings, 0.0)
    assert plugin._answer()["idlePaused"] is False and plugin._answer()["state"] == "playing"
    plugin.GAME.tick(40.0, settings)
    assert plugin.GAME.idle and plugin._answer()["idlePaused"] is True


def test_a_vertical_canvas_gets_a_tall_card_that_only_shows():
    """On a vertical canvas the card is a twin of its own, the flower above the words, about the canvas's width;
    it reads no chat, plays no sound and wears its leader's look."""
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from sprigcast.core.scene import Canvas, Scene, SceneCollection, SourceConfig
    from sprigcast.store import word_bloom as plugin

    cls = plugin.WordBloomSource
    col = SceneCollection(
        canvases=[Canvas(id="horizontal", width=1920, height=1080), Canvas(id="vertical", width=1080, height=1920)],
        sources=[SourceConfig(id="wb", kind=plugin.KIND, name="Word Bloom", settings={"theme": "night"})],
        scenes=[Scene(id="h1", name="Main", canvas="horizontal"),
                Scene(id="v1", name="Main (vertical)", canvas="vertical", linked_to="h1")],
        active_scenes={"horizontal": "h1", "vertical": "v1"})
    part = col.own_sprig(col.scene("h1"), "wb", cls.own_sprig, "Word Bloom", cls.own_sprig_corner, cls.own_sprig_height)
    twins = [s for s in col.sources if s.kind == plugin.KIND and s.settings.get("follows") == "wb"]
    assert len(twins) == 1
    tall = next(s for s in col.shapes(part) if col.canvas(s.canvas).height > col.canvas(s.canvas).width)
    item = tall.items[0]
    assert item.source == twins[0].id
    shown_w, shown_h = plugin.TALL_W * item.scale, plugin.TALL_H * item.scale
    assert 900 <= shown_w <= 1040 and shown_h < 1920 * (1 - 0.12 - 0.225)  # clear of TikTok's bars

    class Api:
        pass

    Api.col = col
    assert plugin._settings_of(Api)["theme"] == "night"  # the leader plays, never the twin
    twin = cls(twins[0].id, dict(twins[0].settings))
    assert twin.size == (plugin.TALL_W, plugin.TALL_H) and cls.tall_twin == (plugin.TALL_W, plugin.TALL_H)
    assert not twin.read_block(64).any()
    plugin._STATE["settings"] = {"theme": "night"}
    assert twin._look()["theme"] == "night"
    image = plugin.paint(plugin.sample_view(), {**cls.defaults, "theme": "night"}, 1.0, twin.size)
    assert (image.width(), image.height()) == (plugin.TALL_W, plugin.TALL_H)


def test_the_daily_bloom_is_the_same_everywhere_and_once_a_day():
    """The Daily Bloom (user 2026-12-23): the same letters on every stream on a day, picked the way the global
    board picks them (board.js dailyRoot, its test has these days); played once a day; the level after it is the
    one that was due, passed or not."""
    from pathlib import Path

    from sprigcast import word_bloom as wb

    assert wb.daily_root("2026-12-23") == "renames" and wb.daily_root("2026-12-24") == "network"
    one, two = wb.make_daily(3, "2026-12-24"), wb.make_daily(40, "2026-12-24")
    assert one.letters == two.letters and one.rows == two.rows and one.hiddens == two.hiddens
    assert sorted(one.letters) == sorted("network") and one.daily == "2026-12-24"
    assert wb.make_daily(3, "2026-12-24", blocked={"network"}) is None  # a blocked word: a normal level instead
    board = (Path(wb.__file__).parents[2] / "integrations" / "wordbloom-board" / "board.js").read_text()
    never = board.split("export const NEVER = new Set(`", 1)[1].split("`", 1)[0].split()
    assert set(never) == set(wb.NEVER)  # the board leaves out the same words, so both pick from the same list

    game = wb.Game(random.Random(5))
    settings = {"level_s": 60, "when_failed": "over"}
    level = game.start(100.0, settings, 4, daily="2026-12-24")
    assert level.daily and len(level.letters) == wb.DAILY_SIZE and "Daily Bloom" in game.lines[-1][1]
    result = game.end_level(170.0, settings)  # nothing found: not passed
    assert result["daily"] == "2026-12-24" and not result["over"] and game.number == 4
    kept = wb.Level.from_kept(level.kept(120.0), 130.0)
    assert kept.daily == "2026-12-24"
    out = wb.global_round({**result, "scores": [
        {"key": f"twitch:{i}", "name": f"v{i}", "leaves": 5, "found": ["net"], "first": i} for i in range(3)]},
        "twitch:me")
    assert out["daily"] == "2026-12-24"


def test_word_bloom_plays_the_daily_bloom_first_each_day(monkeypatch):
    from sprigcast import word_bloom as wb
    from sprigcast.store import word_bloom as plugin

    monkeypatch.setattr(plugin, "BOOK", wb.Book())
    monkeypatch.setattr(plugin, "GAME", wb.Game(random.Random(2)))
    monkeypatch.setattr(plugin, "_say", lambda *a, **k: None)
    monkeypatch.setattr(wb, "today", lambda: "2026-12-24")
    settings = dict(plugin.WordBloomSource.defaults)
    plugin._start(10.0, settings, 6)
    assert plugin.GAME.level.daily == "2026-12-24" and plugin.BOOK.daily == "2026-12-24"
    plugin._start(20.0, settings, 6, fresh=True)
    assert not plugin.GAME.level.daily  # once a day
    plugin.BOOK.daily = ""
    plugin._start(30.0, {**settings, "daily_bloom": False}, 6, fresh=True)
    assert not plugin.GAME.level.daily  # turned off


def test_a_practice_round_saves_gives_and_sends_nothing(plugin, monkeypatch):
    """Practice Round (Dew 2026-12-23): try the game before going live. Today's Daily Bloom letters, Only While Live
    ignored; finds give no Leaves, nothing goes on the boards, the kept level or the global board, today's Daily
    Bloom stays unplayed, and the card is back as it was after."""
    from sprigcast import chat_bot

    monkeypatch.setattr(plugin, "_say", REAL["say"])  # the plain ones, not the fixture's stand-ins
    monkeypatch.setattr(plugin, "_reward", REAL["reward"])
    sent, saved, chat = [], [], []
    monkeypatch.setattr(chat_bot, "reward", lambda *a, **k: plugin.given.append(a))
    monkeypatch.setattr(chat_bot, "say", lambda *a, **k: chat.append(a), raising=False)
    monkeypatch.setattr(plugin, "_global_post", lambda path, body: sent.append(path))
    monkeypatch.setattr(plugin, "live_for_viewers", lambda: None)
    monkeypatch.setattr(plugin.BOOK, "save", lambda: saved.append(1))
    plugin.BOOK.daily, plugin.BOOK.level = "", 9
    settings = {**plugin.WordBloomSource.defaults, "level_s": 30, "idle_pause": False}
    plugin.tick(settings, 0.0)
    assert plugin.GAME.level is None  # Only While Live: nothing plays off air...
    card_before = plugin.view(0.5)
    plugin.practice(settings, 1.0)  # ...except a practice round
    level = plugin.GAME.level
    assert plugin._practicing() and level.daily == "" and level.number == 9 and plugin._answer()["practice"]
    assert plugin.view(1.5)["practice"]
    feed = SimpleNamespace(version=1, snapshot=lambda: (1, []))
    monkeypatch.setattr(plugin, "FEED", feed)
    plugin.tick(settings, 2.0)
    feed.version, feed.snapshot = 2, lambda: (2, [_line(w, at=3.0 + i, user=f"V{i}", uid=str(i))
                                                  for i, w in enumerate(level.rows[:3])])
    plugin.tick(settings, 4.0)
    assert len(level.found) == 3 and not plugin.given
    assert plugin._spend("twitch:0", 50)  # a practice hint is free
    plugin.tick(settings, 40.0)  # time's up: the result shows, the practice's own
    assert plugin.view(40.5)["result"]["practice"] and plugin._practicing()
    plugin.tick(settings, 40.0 + plugin.PRACTICE_SHOW_S + 1)
    assert not plugin._practicing() and plugin.GAME.state == "stopped"
    assert plugin.view(99.0) == card_before  # the card is exactly as it was
    assert not plugin.BOOK.rows and not plugin.BOOK.best and not plugin.BOOK.kept and plugin.BOOK.daily == ""
    assert not sent and not saved and not plugin.given and not chat
    # and a real stream afterwards still gets today's Daily Bloom first
    monkeypatch.setattr(plugin, "live_for_viewers", lambda: 1.0)
    plugin.tick(settings, 60.0)
    assert plugin.GAME.level.daily == "2026-12-24" and plugin.BOOK.daily == "2026-12-24"


def test_practice_waits_for_no_live_stream_and_going_live_drops_it(plugin, monkeypatch):
    settings = dict(plugin.WordBloomSource.defaults)
    plugin.practice(settings, 0.0)  # live (the fixture): no practice
    assert not plugin._practicing()
    monkeypatch.setattr(plugin, "live_for_viewers", lambda: None)
    plugin.practice(settings, 1.0)
    assert plugin._practicing()
    monkeypatch.setattr(plugin, "live_for_viewers", lambda: 2.0)
    plugin.tick(settings, 2.0)  # the stream went live: the real game, a level of its own
    assert not plugin._practicing() and plugin.GAME.level is not None and not plugin.view(2.0).get("practice")


def test_the_card_art_is_coloured_to_the_look_kept_and_never_breaks_a_paint(plugin):
    """The petal, bud, leaf, middle and tiles are pictures (tools/word_bloom_art): a look multiplies the near-white
    ones by its colour, each size is made once, and a missing picture draws nothing instead of failing."""
    from PySide6.QtWidgets import QApplication

    _app = QApplication.instance() or QApplication([])
    plugin._ART.clear()
    for name in ("petal", "bud", "leaf", "core", "tile", "tile-gold"):
        assert (plugin.ART / f"{name}.webp").is_file(), name
    white, pink = plugin._art("petal"), plugin._art("petal", "#f5c6d6")
    at = (white.width() * 2 // 3, white.height() // 2)
    plain, tinted = white.pixelColor(*at), pink.pixelColor(*at)
    assert plain.alpha() == 255 and plain.blue() > 200
    assert tinted.red() > tinted.green() and tinted.red() > tinted.blue()  # pink now, still lit
    assert plugin._art("petal", "#f5c6d6") is pink  # kept, not made again
    assert plugin._art("no-such-picture").pixelColor(2, 2).alpha() == 0
    settings = dict(plugin.WordBloomSource.defaults)
    plugin.paint(plugin.sample_view(), settings)
    kept = len(plugin._ART)
    plugin.paint(plugin.sample_view(), settings)
    assert len(plugin._ART) == kept  # a second paint only copies pixels
    for i in range(plugin._ART_MOST * 2):
        plugin._art("tile", f"#{i:06x}")
    assert len(plugin._ART) <= plugin._ART_MOST


def test_a_letter_for_bits_shows_for_everyone_and_is_kept_when_it_cannot_play(plugin):
    """The Twitch extension's boost: one more letter of a word still to find, nobody holds the word, no Leaves
    move. Not played (so the extension keeps it) with no level on, in practice, switched off, or nothing to show."""
    settings = dict(plugin.WordBloomSource.defaults)
    plugin._STATE["settings"] = settings
    assert plugin.extension_boost("twitch:1", "Fern", "hint", 1.0)[0] is False  # no level yet
    plugin._start(0.0, settings, 6, fresh=True)
    level = plugin.GAME.level
    assert plugin.extension_view(1.0, 1000.0)["boosts"] == [["hint", "Show One Letter", 50]]
    played, words = plugin.extension_boost("twitch:1", "Fern", "hint", 2.0)
    (word, hint), = level.hints.items()
    assert played and "for everyone" in words and word != level.root and len(hint["shown"]) == 1
    assert level.hint_of(word, 2.0) is None and level.hint_for("twitch:1", 2.0) == ""  # nobody holds it
    row = next(r for r in plugin.view(3.0)["rows"] if r[0] == word)
    assert row[8] == (tuple(hint["shown"]), "")
    assert plugin.GAME.guess(word, "kick:9", "Ivy", "kick", 4.0, settings)  # anyone may answer it
    assert plugin.extension_boost("twitch:1", "Fern", "other", 5.0)[0] is False
    for _ in range(200):  # until every word shows all but one letter
        if not plugin.extension_boost("twitch:1", "Fern", "hint", 6.0)[0]:
            break
    assert all(len(h["shown"]) <= len(w) - 1 for w, h in level.hints.items()) and level.root not in level.hints
    assert "no letter left" in plugin.extension_boost("twitch:1", "Fern", "hint", 7.0)[1]
    plugin._STATE["settings"] = {**settings, "bits_hint": False}
    assert "boosts" not in plugin.extension_view(8.0, 1000.0)
    assert plugin.extension_boost("twitch:1", "Fern", "hint", 8.0)[0] is False
    plugin._STATE["settings"] = settings
    plugin._STATE["practice"] = True
    assert plugin.extension_boost("twitch:1", "Fern", "hint", 9.0)[0] is False
    plugin._STATE["practice"] = False


def test_a_practice_round_plays_by_itself_off_air_and_puts_the_card_back(plugin, monkeypatch):
    """Dew's PC check (2026-12-25): off air nobody is in chat, so stand-in players find words (no Leaves, nothing
    saved); the clock is short and never waits for chat; and after it the game is exactly as it was, here a
    finished game's result still showing."""
    monkeypatch.setattr(plugin, "live_for_viewers", lambda: None)
    saved = []
    monkeypatch.setattr(plugin.BOOK, "save", lambda: saved.append(1))
    monkeypatch.setattr(plugin, "FEED", SimpleNamespace(version=1, snapshot=lambda: (1, [])))
    settings = {**plugin.WordBloomSource.defaults, "level_s": 600, "idle_pause": True, "idle_s": 5}
    over = {"number": 4, "stars": 0, "found": 1, "rows": 9, "root": "flower", "top": [], "over": True}
    plugin.GAME.state, plugin.GAME.result, plugin.GAME.number = "waiting", dict(over), 1
    before = plugin.view(0.0)
    plugin.practice(settings, 0.0)
    level = plugin.GAME.level
    assert level.ends - level.started == plugin.PRACTICE_S  # not the 10 minutes of the real game
    now = 0.0
    while plugin._practicing() and plugin.GAME.state == "playing" and now < 200:
        now += 1.0
        plugin.tick(settings, now)
        assert not plugin.GAME.idle  # quiet chat doesn't hold a practice clock
    names = {row["name"] for row in level.found.values()}
    assert names == {name for name, _place in plugin.PRACTICE_PLAYERS}
    assert level.earned() >= level.goal() and level.root not in level.found and len(level.found) < len(level.rows)
    assert now == plugin.PRACTICE_S and plugin.view(now)["result"]["practice"]  # it ran out by itself
    assert plugin.view(now)["result"]["stars"] >= 1
    plugin.tick(settings, now + plugin.PRACTICE_SHOW_S + 1)
    assert not plugin._practicing() and plugin.view(0.0) == before
    assert not plugin.given and not saved and not plugin.said


def test_the_card_is_solid_also_for_a_colour_kept_from_before(plugin):
    """User 2026-12-26 "Solid": nothing behind the card shows through, in every look and for the old kept colour."""
    for extra in ({}, {"theme": "night"}, {"theme": "own", "card_color": plugin.OLD_CARD}):
        image = plugin.paint(plugin.sample_view(), {**plugin.WordBloomSource.defaults, **extra}, 1.0,
                             (plugin.W, plugin.H))
        assert all(image.pixelColor(x, y).alpha() == 255 for x, y in ((640, 20), (60, 360), (640, 700), (300, 500)))
    own = plugin.paint(plugin.sample_view(), {**plugin.WordBloomSource.defaults, "theme": "own",
                                              "card_color": "#20304080"}, 1.0, (plugin.W, plugin.H))
    assert own.pixelColor(640, 20).alpha() < 255  # a see-through colour the streamer picked themselves stays


def test_the_words_inside_a_bloom_are_found_fast_and_are_the_same_words():
    """Maple 2026-12-26: finding a level's words held the window 365 ms at go-live on an old Mac. The quick way
    must give exactly the words the letter-by-letter count gives, also for bloom words with a letter twice."""
    from collections import Counter

    easy, every = wb.words()
    roots = wb.roots_of(5)[:40] + wb.roots_of(7)[:40] + wb.roots_of(8)[:40] + ["letters", "banana", "bookkeep"]
    for root in roots:
        slow = {w for w in every if len(w) <= len(root) and not Counter(w) - Counter(root)}
        assert set(wb._inside(root, every, len(root))) == slow, root
        assert set(wb._inside(root, every, 4)) == {w for w in slow if len(w) <= 4}, root


def test_a_practice_after_an_ended_game_shows_its_board_and_next_level_ends_the_round(plugin, monkeypatch):
    """Dew's PC check of v80 (2026-12-26): a practice started after End sat under the "A new game starts when the
    streamer says" panel and its state read "ended"; Next Level dropped the practice instead of ending its round;
    and the result had no time to show after the missed words."""
    monkeypatch.setattr(plugin, "live_for_viewers", lambda: None)
    saved = []
    monkeypatch.setattr(plugin, "FEED", SimpleNamespace(version=1, snapshot=lambda: (1, [])))
    settings = dict(plugin.WordBloomSource.defaults)
    plugin.end_game(settings, 0.0)  # ended by hand: nothing starts until Start
    monkeypatch.setattr(plugin.BOOK, "save", lambda: saved.append(1))
    before = plugin.view(1.0)
    assert before["state"] == "ended"
    plugin.practice(settings, 1.0)
    assert plugin.view(2.0)["state"] == "playing" and plugin._answer()["state"] == "playing"
    for now in range(2, 20):
        plugin.tick(settings, float(now))
    assert plugin.GAME.level.found  # it plays: the stand-in players find words
    plugin.next_level(settings, 20.0)
    assert plugin._practicing() and "next_level" in plugin._IN_PRACTICE  # still the practice: its round is over
    assert plugin.view(20.5).get("reveal") and plugin.view(20.5)["result"]["practice"]
    plugin.tick(settings, 20.0 + plugin.REVEAL_S + 6.0)
    late = plugin.view(20.0 + plugin.REVEAL_S + 6.0)
    assert plugin._practicing() and not late.get("reveal") and late["result"]["practice"]  # the result has its time
    plugin.tick(settings, 20.0 + plugin.PRACTICE_SHOW_S + 1)
    assert not plugin._practicing() and plugin.view(1.0) == before and not saved and not plugin.given


def test_its_settings_follow_the_shared_pop_up(plugin):
    """User 2026-12-27 (Petal's plugins10 drawing): Quick Start holds only where chat plays and the command; then
    The Game, Leaves and Hints, Sounds and Leaderboard; the chat lines fall to More and the colors to Pick a Look.
    Every setting has one place, and none is lost."""
    from sprigcast.app import plugin_steps

    cls = plugin.WordBloomSource
    steps = dict(plugin_steps.plan(cls, list(cls.defaults)))
    # (user 21:47Z "organize the settings properly ... like how we did tier vote": Petal's wordbloom-settings drawing)
    assert list(steps) == ["Quick Start", "Levels", "Extras", "Leaves and Hints", "Sound and Chat", "Leaderboard",
                           "Pick a Look"]
    assert steps["Quick Start"] == ["difficulty", "language", "command", "on_screen", "only_live", "play_twitch", "play_youtube", "play_kick", "play_tiktok"]
    assert steps["Leaderboard"] == ["monthly_reset", "share_rounds"]
    assert set(steps["Extras"]) == set(cls.switch_cards) and all(cls.defaults[k] in (True, False) for k in cls.switch_cards)
    assert max(len(keys) for name, keys in steps.items() if name != "Sound and Chat") <= 11  # short steps
    assert cls.place_cards == ("play_twitch", "play_youtube", "play_kick", "play_tiktok") and cls.pick_pills == ("difficulty",)
    assert all(k in cls.defaults and all(w in cls.long_text for w in ws) for k, ws in cls.edit_words.items())
    placed = [k for keys in steps.values() for k in keys]
    assert sorted(placed) == sorted(cls.defaults) and set(cls.step_tabs) >= set(steps) - {"More"}
    plugin.BOOK.add_round([{"key": "twitch:1", "name": "Fern", "leaves": 1200, "words": 31},
                           {"key": "kick:2", "name": "Moss", "leaves": 40, "words": 5}], 3, 100.0)
    assert plugin.board_rows() == [("Fern", "1,200", "31"), ("Moss", "40", "5")]
    plugin.BOOK.winners = [{"month": "2026-11", "name": "Fern", "leaves": 5600}]
    assert plugin.past_winners() == [("November 2026", "Fern", "5,600 Leaves")]
    plugin.reset_month_now()
    assert not plugin.BOOK.rows and plugin.BOOK.best and plugin.BOOK.winners


def test_every_step_is_small_named_cards_and_no_row_has_a_grey_line(plugin):
    """Petal 2026-12-27: each step is cards of a few rows with a plain title (the pop-up draws them from step_bars,
    tested in test_plugin_frame); no hint lines under rows."""
    cls = plugin.WordBloomSource
    assert not getattr(cls, "hints", None)
    firsts = {keys[0] for _name, keys in cls.steps}
    placed = [k for _name, keys in cls.steps for k in keys]
    assert set(cls.step_bars) <= set(placed) and {"difficulty", "level_s", "daily_bloom", "give_leaves", "sounds"} <= firsts
    assert cls.step_bars["level_s"] == "Clock" and cls.step_bars["when_failed"] == "Levels"


def test_a_trick_petal_is_in_no_word_and_never_counts():
    import random
    from sprigcast import word_bloom as wb

    rng = random.Random(7)
    assert wb.make_level(3, rng, trick=True).trick == -1  # the first levels have none
    level = wb.make_level(6, rng, trick=True)
    extra = level.letters[level.trick]
    assert extra not in level.root and sorted(level.real_letters()) == sorted(level.root)
    assert level.trick not in level.hiddens and all(extra not in w for w in level.rows)
    level.shuffle(rng)
    assert level.letters[level.trick] == extra and sorted(level.real_letters()) == sorted(level.root)
    back = wb.Level.from_kept(level.kept(0.0), 0.0)
    assert back is not None and back.trick == level.trick and back.letters == level.letters
    game = wb.Game(rng)
    game.level, game.state = level, "playing"
    _easy, every = wb.words()
    with_it = [w for w in wb._inside(level.root + extra, wb.accepted(), len(level.root)) if extra in w]
    for word in with_it[:3]:  # a real word that needs the trick petal: never a find, never a bonus word
        assert game.guess(word, "twitch:1", "Fern", "twitch", 1.0, {}) is None
    assert not level.bonus
    result = game.end_level(5.0, {})
    assert result["letters"] and sorted(result["letters"]) == sorted(level.root) and result["trick"] == extra


def test_difficulty_sets_the_clock_the_goal_and_the_hidden_petals_together():
    import random
    from sprigcast import word_bloom as wb

    def started(pick):
        game = wb.Game(random.Random(3))
        return game.start(100.0, {"difficulty": pick, "level_s": 200, "trick_petal": False}, number=2)

    relaxed, normal, hard = started("relaxed"), started("normal"), started("hard")
    assert relaxed.ends - 100.0 == normal.ends - 100.0 == hard.ends - 100.0 == 200  # the time is Level Time as typed
    assert (len(relaxed.hiddens), len(normal.hiddens), len(hard.hiddens)) == (0, 1, 2)
    assert relaxed.goal_share < normal.goal_share < hard.goal_share
    assert wb.Level.from_kept(hard.kept(100.0), 100.0).goal() == hard.goal()
    daily = wb.Game(random.Random(3)).start(100.0, {"difficulty": "hard", "level_s": 200}, number=2, daily="2026-12-27")
    assert daily.trick == -1 and daily.goal_share == wb.GOAL_SHARE and daily.ends - 100.0 == 200  # same for everyone


def test_levels_passed_in_a_row_give_every_finder_more_and_a_miss_starts_over():
    import random
    from sprigcast import word_bloom as wb

    game = wb.Game(random.Random(5))
    settings = {"level_s": 0, "pass_bonus": 0, "trick_petal": False, "when_failed": "again"}
    gains = []
    for _n in range(3):
        level = game.start(0.0, settings)
        for word in level.rows:
            game.guess(word, "twitch:1", "Fern", "twitch", 1.0, settings)
        before = level.scores["twitch:1"]["leaves"]
        result = game.end_level(2.0, settings)
        gains.append((result["run"], level.scores["twitch:1"]["leaves"] - before - level.scores["twitch:1"].get("boss", 0)))
    assert gains == [(1, 0), (2, 1), (3, 2)]
    game.start(0.0, settings)
    assert game.end_level(2.0, settings)["run"] == 0 and game.run == 0  # nothing found: the streak is over
    level = game.start(0.0, {**settings, "level_run": False})
    game.guess(level.root, "twitch:1", "Fern", "twitch", 1.0, settings)
    assert "run" not in level.scores["twitch:1"]


def test_rare_letters_give_two_leaves_more_each_when_on():
    from sprigcast import word_bloom as wb

    level = wb.Level(1, "quizes", list("quizes"), ["quiz", "sue"], [])
    plain = level.worth("quiz")
    level.letter_bonus = True
    assert level.worth("quiz") == plain + 4 and level.worth("sue") == wb.points("sue", "quizes")
    level.golden = "quiz"
    assert level.worth("quiz") == (plain + 4) * wb.GOLDEN_TIMES


def test_it_plays_in_spanish_and_french_and_takes_a_word_typed_with_or_without_accents(plugin):
    """User 2026-12-27 (idea 5): Spanish and French word lists. A guess counts typed either way, ñ is its own letter,
    the real spelling shows in chat, and the Daily Bloom and the global board stay English."""
    import random
    from sprigcast import word_bloom as wb

    try:
        for code, typed, plain, real in (("es", "Canción!", "cancion", "canción"), ("fr", "été", "ete", "été")):
            assert wb.set_language(code) and wb.language() == code
            easy, every = wb.words()
            assert len(easy) > 5000 and len(every) > 20000 and easy <= every
            assert wb.guess_of(typed) == plain == wb.guess_of(plain) and plain in every and wb.shown(plain) == real
            assert all(3 <= len(w) <= 8 and all(c in wb.ALPHABET[code] for c in w) for w in every)
            level = wb.make_level(12, random.Random(2), trick=True)
            assert level is not None and len(level.rows) >= wb.FEWEST_SLOTS and level.root in easy
            assert wb.make_daily(1, "2026-12-27") is None or code == "en"
        wb.set_language("es")
        assert "año" in wb.words()[1] and wb.guess_of("AÑO") == "año" != wb.guess_of("ano")
        assert not {"puta", "negro", "culo", "ano"} & wb.accepted()
        assert wb.letter_leaves("niño") == 2 and wb.letter_leaves("jota") == 0
        wb.set_language("fr")
        assert not {"pute", "con", "bite", "rape", "retard"} & wb.accepted()
        assert wb.guess_of("año") == ""  # ñ is no French letter
    finally:
        wb.set_language("en")
    assert wb.guess_of("café") == "" and wb.letter_leaves("quiz") == 4
    cls = plugin.WordBloomSource
    assert cls.defaults["language"] == "en" and [c for c, _n in cls.choices["language"]] == ["en", "es", "fr"]
    assert cls.fills["difficulty"]["relaxed"]["level_s"] > cls.fills["difficulty"]["hard"]["level_s"]


def test_a_practice_round_is_far_enough_in_to_show_the_trick_petal(plugin, monkeypatch):
    """Dew 2026-12-28: practice stayed on the real game's level, so on a new game the trick petal (level 4 on)
    could never be seen before going live. It never uses the day's Daily Bloom letters."""
    monkeypatch.setattr(plugin, "live_for_viewers", lambda: None)
    monkeypatch.setattr(plugin.BOOK, "save", lambda: None)
    plugin.BOOK.daily, plugin.BOOK.level = "", 1
    settings = {**plugin.WordBloomSource.defaults, "idle_pause": False}
    plugin.practice(settings, 1.0)
    level = plugin.GAME.level
    assert plugin._practicing() and level.number == plugin.word_bloom.TRICK_FROM and level.trick >= 0 and not level.daily
    plugin.stop_practice(settings, 2.0)
    assert plugin.GAME.number == 1 and plugin.BOOK.level == 1 and plugin.BOOK.daily == ""  # the real game is untouched


# The card's own words follow the game's Language (v85) ----------------------------------------------------------

def _said_on_the_card(plugin):
    """Every English line the card says, read from where it's drawn or written."""
    import ast

    out = set()
    for path in (plugin.__file__, wb.__file__):
        for node in ast.walk(ast.parse(open(path, encoding="utf-8").read())):
            if isinstance(node, ast.Call) and getattr(node.func, "id", "") in ("say", "card_words"):
                words = node.args[0] if node.func.id == "say" else node.args[1]
                out |= {n.value for n in _picked(words)}
    return out | {plugin.HINT_LINE}


def _picked(node):
    """The lines a say(...) can say: its own, or either side of an `a if b else c`."""
    import ast

    if isinstance(node, ast.IfExp):
        return _picked(node.body) + _picked(node.orelse)
    return [node] if isinstance(node, ast.Constant) else []


def test_every_line_of_the_card_has_its_spanish_and_french(plugin):
    import string

    from sprigcast.word_bloom_words import CARD

    said = _said_on_the_card(plugin)
    assert len(said) > 40 and set(CARD) == set(wb.LANGUAGES) - {"en"}
    for code, table in CARD.items():
        assert set(table) == said, (code, set(table) ^ said)
        for english, words in table.items():
            slots = [{f for _t, f, _s, _c in string.Formatter().parse(x) if f} for x in (english, words)]
            assert slots[0] == slots[1], (code, english)


def test_the_card_words_follow_the_game_and_an_own_line_stays():
    from sprigcast.word_bloom_words import card_words

    assert card_words("en", "Level {number}", number=3) == "Level 3" == card_words("xx", "Level {number}", number=3)
    assert card_words("es", "Level {number}", number=3) == "Nivel 3"
    assert card_words("fr", "my own {line}") == "my own {line}"  # typed by the streamer: never filled in or changed


def test_a_find_is_told_in_the_games_language_with_its_accents():
    try:
        wb.set_language("es")
        game = wb.Game(random.Random(3))
        game.start(0.0, {}, 1)
        word = game.level.rows[0]
        game.guess(word, "twitch:1", "Moplet", "twitch", 1.0, {})
        assert game.lines[-1][1].startswith(f"Moplet encontró {wb.shown(word).upper()} +")
    finally:
        wb.set_language("en")


def petals_hidden(root, petals):
    """The letter of the root that no petal shows."""
    return next(iter((Counter(root) - Counter(petals)).elements()))


def test_the_preview_plays_in_the_language_picked(plugin):
    try:
        for code in wb.LANGUAGES:
            wb.set_language(code)
            words, petals = plugin.SAMPLES[code]
            assert words[-1] in wb.words()[0] and (code == "en" or set(words) <= wb.words()[1]), code
            assert sorted(words[-1].replace(petals_hidden(words[-1], petals), "?")) == sorted(petals), code
    finally:
        wb.set_language("en")
    pictures = [plugin.WordBloomSource.sample({"language": code}, 0.5) for code in wb.LANGUAGES]
    assert pictures[0] != pictures[1] != pictures[2] != pictures[0]


def test_a_practice_rounds_results_name_no_level_and_say_nothing_was_saved(plugin, monkeypatch):
    """Dew on build 7: one short practice round said "Reached level 4" (practice borrows a level)."""
    said = []
    monkeypatch.setattr(plugin, "card_words", lambda code, text, /, **k: said.append(text) or text)
    result = {"number": 4, "stars": 0, "found": 3, "rows": 6, "root": "FLOWER", "next": 1, "wait": None, "top": [],
              "over": True}
    for practice in (True, False):
        said.clear()
        plugin.paint({**plugin.sample_view(), "state": "between", "result": {**result, "practice": practice}},
                     dict(plugin.WordBloomSource.defaults), 0.5)
        assert ("Reached level {number}" in said) is not practice
        assert ("Practice round: nothing was saved" in said) is practice
        assert ("A new game starts when the streamer says" in said) is not practice


def test_a_wrong_word_is_answered_and_talk_is_not(plugin, monkeypatch):
    """User 2026-12-30: "all plugin games give feed back if right or wrong"."""
    told = []
    monkeypatch.setattr(plugin.sg, "say", lambda text, settings, where=None, what="": told.append((text, where)))
    monkeypatch.setattr(plugin, "VERDICTS", plugin.sg.Verdicts())
    settings = {**plugin.WordBloomSource.defaults, "only_live": False}
    plugin.tick(settings, 0.0)
    level = plugin.GAME.level
    level.hiddens.clear()
    wrong = next(w for w in (level.root[i:] + level.root[:i] for i in range(1, len(level.root))) if w not in level.rows)
    plugin._missed(wrong, "twitch:1", "Fern", "twitch")
    plugin._missed("zzzq", "kick:2", "Ivy", "kick")
    plugin._missed("hello there", "kick:2", "Ivy", "kick")
    plugin._tell_missed(settings, 1.0)
    assert told == [("Not one of the words, @Fern.", ("twitch",))]  # and the word itself is never said back
    level.found[level.root] = {"key": "kick:2", "at": 0.0, "also": []}
    plugin._missed(level.root, "twitch:1", "Fern", "twitch")
    plugin._tell_missed(settings, 9.0)
    assert told[-1][0] == f"@Fern {wb.shown(level.root).upper()} was found already."
    plugin._missed(wrong, "twitch:1", "Fern", "twitch")
    plugin._tell_missed({**settings, "say_finds": False}, 20.0)
    assert len(told) == 2


# What leaves the PC (Dew's overnight check, E22) and TikTok chat (E16), v90 ---------------------------------------

def _round(*keys):
    return {"number": 4, "letters": "planet", "scores": [
        {"key": key, "name": key, "found": [word], "leaves": 4, "first": i}
        for i, (key, word) in enumerate(zip(keys, ("plant", "plane", "panel", "petal")))]}


def test_viewers_names_go_to_the_public_board_only_once_the_streamer_turns_it_on(plugin, monkeypatch):
    sent = []
    monkeypatch.setattr(plugin, "_global_post", lambda path, body: sent.append((path, body)))
    monkeypatch.setattr(plugin, "_channel", lambda: "twitch:me")
    result = _round("twitch:1", "youtube:2", "kick:3")
    defaults = dict(plugin.WordBloomSource.defaults)
    plugin._send_global(result, {})
    plugin._send_global(result, defaults)
    plugin._send_global(result, {**defaults, "global_board": True})  # saved from when it was on without being asked
    assert sent == []
    plugin._send_global(result, {**defaults, "share_rounds": True})
    (path, body), = sent
    assert path == "round"
    # everything that is sent, and the words under the switch say each of these
    assert set(body) == {"channel", "level", "letters", "players"}
    assert all(set(p) == {"key", "name", "words"} for p in body["players"])
    for part in ("channel", "level", "letters", "name", "account ID", "words", "Anyone can see"):
        assert part in plugin.SHARE_NOTE
    assert plugin.WordBloomSource.notes["share_rounds"][1]({}) == plugin.SHARE_NOTE


def test_a_viewer_can_leave_the_board_while_nothing_is_sent(plugin, monkeypatch):
    sent = []
    monkeypatch.setattr(plugin, "_global_post", lambda path, body: sent.append((path, body)))
    monkeypatch.setattr(plugin, "_say", lambda *a, **k: None)
    monkeypatch.setitem(plugin._STATE, "hid", -60.0)
    settings = dict(plugin.WordBloomSource.defaults)
    plugin.command("!bloom hide", "Ann", "tiktok:9", "tiktok", False, settings, 100.0)  # never on the board
    assert sent == []
    plugin.command("!bloom hide", "Ann", "twitch:1", "twitch", False, settings, 100.0)
    assert sent == [("hide", {"key": "twitch:1", "hidden": True})]


def test_tiktok_chat_plays_once_it_is_on_and_never_goes_to_the_board(plugin):
    settings = dict(plugin.WordBloomSource.defaults)
    assert not plugin._plays("tiktok", settings) and not plugin._plays("tiktok", {}) and plugin._plays("kick", {})
    assert plugin._plays("tiktok", {**settings, "play_tiktok": True})
    body = wb.global_round(_round("twitch:1", "youtube:2", "tiktok:9", "kick:3"), "twitch:me")
    assert [p["key"] for p in body["players"]] == ["twitch:1", "youtube:2", "kick:3"]
    assert wb.global_round(_round("twitch:1", "youtube:2", "tiktok:9"), "twitch:me") is None


def test_the_daily_bloom_line_names_the_global_board_only_while_rounds_go_there(plugin, monkeypatch):
    said = []
    monkeypatch.setattr(plugin, "_say", lambda text, *a, **k: said.append(text))
    level = wb.Game(random.Random(3)).start(0.0, {}, 4, daily="2026-12-24")
    for on in (False, True):
        plugin._say_level(level, {"share_rounds": on})
        assert ("global board" in said[-1]) is on
