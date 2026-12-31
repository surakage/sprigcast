"""Lucky Leaf Wheel: the rules (letters, solves, wedges, the modes), the puzzle pack, chat, Leaves and the picture."""

from __future__ import annotations

import random
from pathlib import Path

import pytest

from sprigcast import wheel_puzzle as wp

PACK = Path(__file__).resolve().parents[1] / "src" / "sprigcast" / "store" / "assets" / "wheel_puzzle" / "puzzles.txt"
SETTINGS = {"mode": "everyone", "rounds": 2, "call_s": 15, "fair_start_s": 3, "solve_bonus": 1000, "solve_wait_s": 20,
            "between_s": 8, "speed_final": False, "auto_spin": True, "wedges": "500, 500, 500, 500"}
PUZZLES = [wp.Puzzle("Phrase", "BETTER LATE THAN NEVER"), wp.Puzzle("Thing", "ALARM CLOCK")]


def game(settings=None, seed=1, puzzles=PUZZLES) -> tuple[wp.Game, dict]:
    settings = {**SETTINGS, **(settings or {})}
    g = wp.Game(random.Random(seed))
    g.start(list(puzzles), 0.0, settings)
    return g, settings


def to_calling(g: wp.Game, settings: dict, now: float) -> float:
    """Run the clock until letters are open (through spins that land on Wilt or Nap)."""
    for _ in range(200):
        if g.state == "calling" and g.spin is not None and now >= g.opens_at:
            return now
        now += 0.5
        g.tick(now, settings)
    raise AssertionError(f"never opened: {g.state}")


# Words and the pack ----------------------------------------------------------------------------------------------

def test_a_solve_ignores_case_spaces_and_marks():
    assert wp.is_solve("dont count your chickens before they hatch", "DON'T COUNT YOUR CHICKENS BEFORE THEY HATCH")
    assert wp.is_solve("  Salt & Pepper ", "SALT AND PEPPER")
    assert wp.is_solve("yoyo", "YO-YO")
    assert not wp.is_solve("better late then never", "BETTER LATE THAN NEVER")
    assert not wp.is_solve("", "ZOO")


@pytest.mark.parametrize("line,letter", [("t", "T"), ("T!", "T"), ("letter e", "E"), ("te", ""), ("hi", ""), ("7", ""),
                                         ("", "")])
def test_only_a_lone_letter_is_a_call(line, letter):
    assert wp.letter_call(line) == letter


def test_answers_are_cut_into_rows_that_fit_the_board():
    assert wp.lay_out("A BIRD IN THE HAND IS WORTH TWO IN THE BUSH") == ["A BIRD IN THE", "HAND IS WORTH", "TWO IN THE BUSH"]
    assert wp.lay_out("SUPERCALIFRAGILISTIC") is None
    assert wp.lay_out("ONE TWO THREE FOUR FIVE SIX SEVEN EIGHT NINE TEN ELEVEN TWELVE THIRTEEN FOURTEEN") is None


def test_the_shipped_pack_is_big_clean_and_fits():
    text = PACK.read_text(encoding="utf-8")
    puzzles = wp.puzzles_from(text)
    assert len(puzzles) >= 1000
    assert len({p.category for p in puzzles}) >= 15
    assert len({p.answer for p in puzzles}) == len(puzzles)
    for p in puzzles:
        rows = wp.lay_out(p.answer)
        assert rows and len(rows) <= wp.ROWS and all(len(r) <= wp.COLUMNS for r in rows), p.answer
    assert "Source and licence" in text  # the note saying where the puzzles come from stays with them


def test_a_streamers_own_lines_are_read_and_bad_ones_left_out():
    got = wp.puzzles_from("My Stream | Sloth Village\n# a note\nno bar here\nX | AB\nMy Stream | sloth village\n")
    assert [(p.category, p.answer) for p in got] == [("My Stream", "SLOTH VILLAGE")]


def test_the_wheel_always_has_24_wedges():
    assert wp.wedges_of("") == wp.DEFAULT_WEDGES and len(wp.DEFAULT_WEDGES) == wp.WEDGE_COUNT
    mine = wp.wedges_of("100, 200, Wilt, free pick, 300")
    assert len(mine) == 24 and mine[:5] == (100, 200, "wilt", "free", 300) and mine[5] == 100
    assert wp.wedges_of("wilt, nap, wilt, nap") == wp.DEFAULT_WEDGES  # no value at all: ours


def test_picks_spread_over_categories_and_skip_played():
    pack = wp.puzzles_from(PACK.read_text(encoding="utf-8"))
    picked = wp.pick_puzzles(pack, 5, random.Random(3))
    assert len(picked) == 5 and len({p.category for p in picked}) == 5
    again = wp.pick_puzzles(pack, 5, random.Random(3), {p.answer for p in picked})
    assert not {p.answer for p in again} & {p.answer for p in picked}


def test_the_bible_category_fits_the_board_and_keeps_the_king_james_wording():
    """User 2026-12-30: "for lucky leaf add a bible category". People, places and books by their usual names;
    phrases as the King James Version words them (public domain)."""
    pack = wp.puzzles_from(PACK.read_text(encoding="utf-8"))
    lines = [line for line in PACK.read_text(encoding="utf-8").splitlines() if line.startswith("Bible |")]
    bible = [p.answer for p in pack if p.category == "Bible"]
    assert len(bible) == len(lines) >= 100  # every one fits the board, none is a double of another puzzle
    for answer in ("DAVID AND GOLIATH", "THE LORD IS MY SHEPHERD", "JONAH AND THE GREAT FISH",
                   "DANIEL IN THE DEN OF LIONS", "SEEK AND YE SHALL FIND", "THE LORD'S PRAYER", "NEBUCHADNEZZAR"):
        assert answer in bible
    assert not [a for a in bible if "WHALE" in a or "THREE WISE" in a]  # the text's own words, not the retellings


# Everyone Plays ---------------------------------------------------------------------------------------------------

def test_chats_letter_is_played_and_its_callers_score():
    g, s = game()
    assert g.state == "spinning" and g.board()[1].count("_") > 0
    assert not g.vote("twitch:1", "Moss", "twitch", "T", 1.0)  # the wheel is still turning
    now = to_calling(g, s, 0.0)
    assert g.vote("twitch:1", "Moss", "twitch", "T", now)
    assert g.vote("youtube:2", "Fern", "youtube", "t", now)
    assert g.vote("kick:3", "Bud", "kick", "Z", now)
    assert not g.vote("twitch:1", "Moss", "twitch", "E", now)  # one letter each
    assert g.tally()[0] == ("T", 2)
    events = g.tick(g.until, s)
    assert events[0]["kind"] == "letter" and events[0]["letter"] == "T" and events[0]["count"] == 4
    assert g.players["twitch:1"].round == 2000 and g.players["youtube:2"].round == 2000 and g.players["kick:3"].round == 0
    assert "T" in g.shown and g.state == "turning"
    g.tick(g.until, s)
    assert g.state == "spinning"  # it spins again on its own
    now = to_calling(g, s, g.until - 0.5)
    assert not g.vote("kick:3", "Bud", "kick", "T", now)  # already called


def test_a_tie_goes_to_the_letter_called_first_and_vowels_score_nothing():
    g, s = game()
    now = to_calling(g, s, 0.0)
    g.vote("a:1", "A", "twitch", "E", now)
    g.vote("a:2", "B", "twitch", "N", now + 1)
    events = g.tick(g.until, s)
    assert events[0]["letter"] == "E" and events[0]["count"] == 5
    assert g.players["a:1"].round == 0 and "E" in g.shown


def test_nobody_calling_spins_again_and_before_fair_start_nothing_counts():
    g, s = game()
    g.tick(wp.SPIN_S, s)
    assert g.state == "calling" and g.opens_at == wp.SPIN_S + 3
    assert not g.vote("a:1", "A", "twitch", "T", wp.SPIN_S + 1)
    assert g.tick(g.until, s)[0]["kind"] == "no_letter"
    g.tick(g.until, s)
    assert g.state == "spinning"


def test_the_first_right_solve_wins_and_a_wrong_one_waits():
    g, s = game()
    assert g.solve("a:1", "A", "twitch", "better late than ever", 1.0, s)[0]["kind"] == "wrong_solve"
    assert g.solve("a:1", "A", "twitch", "better late than never", 5.0, s) == []  # still waiting
    events = g.solve("a:2", "B", "kick", "Better late than never!", 6.0, s)
    assert events[0]["kind"] == "solved" and events[0]["bonus"] == 1000
    assert g.state == "between" and g.players["a:2"].score == 1000 and "_" not in "".join(g.board())
    assert g.solve("a:1", "A", "twitch", "better late than never", 30.0, s) == []
    g.tick(g.until, s)
    assert g.round == 2 and g.puzzle.answer == "ALARM CLOCK" and g.shown == set()


def test_wilt_takes_only_this_puzzles_points_and_nap_skips_the_letter():
    g, s = game({"wedges": "wilt, 500, wilt, 500"}, seed=2)
    p = g.player("a:1", "A", "twitch")
    p.score, p.round = 700, 900
    g.spin = wp.Spin(0, "wilt", 0.0, 3.0)
    g.state, g.until = "spinning", 1.0
    events = g.tick(1.0, s)
    assert [e["kind"] for e in events][:2] == ["landed", "wilt"] and p.round == 0 and p.score == 700
    g.spin = wp.Spin(0, "nap", 0.0, 3.0)
    g.state, g.until = "spinning", 2.0
    g.last_letter = ("T", 4)
    assert "nap" in [e["kind"] for e in g.tick(2.0, s)]
    assert g.state == "turning" and g.last_letter is None  # the card names the wedge, not the letter before it
    g.tick(g.until, s)
    assert g.state == "spinning"


def test_the_golden_acorn_gives_leaves_to_right_callers_only():
    g, s = game({"acorn_leaves": 25})
    now = to_calling(g, s, 0.0)
    g.spin = wp.Spin(0, "acorn", 0.0, 3.0)
    g.vote("a:1", "A", "twitch", "T", now)
    g.tick(g.until, s)
    assert g.players["a:1"].acorns == 25 and g.players["a:1"].round == wp.ACORN_VALUE * 4
    g.tick(g.until, s)
    now = to_calling(g, s, g.until - 0.5)
    g.spin = wp.Spin(0, "acorn", 0.0, 3.0)
    g.vote("a:1", "A", "twitch", "Z", now)
    g.tick(g.until, s)
    assert g.players["a:1"].acorns == 25


def test_a_whole_game_ends_with_leaves_for_points():
    g, s = game()
    g.solve("a:1", "A", "twitch", "better late than never", 1.0, s)
    g.tick(g.until, s)
    g.solve("a:2", "B", "kick", "alarm clock", g.until, s)
    events = g.tick(g.until, s)
    assert g.state == "over" and events[-1]["kind"] == "over"
    rows = wp.leaves_for(g.results, 10, (50, 25, 10))
    assert sorted(leaves for _row, leaves in rows) == [125, 150]
    assert wp.leaves_for([{"score": 0, "acorns": 0}], 10, (50,)) == []


def test_when_every_letter_is_out_the_answer_shows_and_points_stay():
    g, s = game(puzzles=[wp.Puzzle("Thing", "DICE"), wp.Puzzle("Thing", "ALARM CLOCK")])
    now = 0.0
    for letter in "DCIE":
        now = to_calling(g, s, now)
        g.vote("a:1", "A", "twitch", letter, now)
        g.tick(g.until, s)
        now = g.until
        events = g.tick(now, s)
    assert events[0]["kind"] == "unsolved" and g.state == "between" and g.players["a:1"].score == 1000


def test_pause_stops_the_clock():
    g, s = game()
    g.pause(1.0)
    assert g.tick(100.0, s) == [] and g.state == "spinning"
    g.resume(100.0)
    assert g.until == pytest.approx(100.0 + wp.SPIN_S - 1.0)


# Speed Round, Toss-Up, Contestants -------------------------------------------------------------------------------

def test_the_last_puzzle_can_be_a_speed_round_with_one_value_for_all():
    g, s = game({"speed_final": True})
    g.solve("a:1", "A", "twitch", "better late than never", 1.0, s)
    g.tick(g.until, s)
    assert g.kind == "speed" and g.state == "spinning" and g.spin.kind == "value"
    now = to_calling(g, s, g.until - 0.5)
    assert g.speed_value == 500 + wp.SPEED_ADD
    g.vote("a:2", "B", "kick", "L", now)
    g.tick(g.until, s)
    assert g.players["a:2"].round == 1500 * 2
    g.tick(g.until, s)
    assert g.state == "calling" and g.spin is not None  # no new spin: letters come straight away


def test_toss_up_race_turns_letters_until_someone_solves():
    g, s = game({"mode": "tossup", "tossup_value": 800})
    assert g.state == "tossup" and g.kind == "tossup"
    events = g.tick(g.until, s)
    assert events[0]["kind"] == "tossup_letter" and len(g.shown) == 1
    assert g.solve("a:1", "A", "twitch", "wrong", g.until - 1, s)[0]["kind"] == "wrong_solve"
    assert g.solve("a:1", "A", "twitch", "better late than never", g.until - 1, s) == []  # out of this toss-up
    assert g.solve("a:2", "B", "kick", "better late than never", g.until - 1, s)[0]["bonus"] == 800


def test_contestants_take_turns_and_only_the_solver_banks():
    g, s = game({"mode": "contestants", "seat_by": "first", "seats": 2, "join_s": 30, "turn_s": 25, "vowel_cost": 250})
    assert g.state == "joining"
    for key in ("a:1", "a:2", "a:3"):
        assert g.join(key, key, "twitch", s)
    assert not g.join("a:1", "a:1", "twitch", s)
    g.tick(30.0, s)
    assert g.contestants == ["a:1", "a:2"] and g.mover == "a:1" and g.state == "calling" and g.spin is None
    assert g.move("a:2", "spin", "", 31.0, s) is None  # not their turn
    assert g.vote("a:3", "x", "twitch", "T", 31.0) is False
    g.move("a:1", "spin", "", 31.0, s)
    g.tick(g.until, s)
    assert g.state == "calling" and g.spin is not None
    assert g.move("a:1", "letter", "E", g.opens_at, s)[0]["kind"] == "bad_letter"  # vowels are bought
    assert g.move("a:1", "letter", "T", g.opens_at, s)[0]["count"] == 4
    assert g.players["a:1"].round == 2000
    g.tick(g.until, s)
    assert g.mover == "a:1" and g.spin is None  # a right letter: they go on
    assert g.move("a:1", "buy", "E", g.until - 1, s)[0]["count"] == 5 and g.players["a:1"].round == 1750
    g.tick(g.until, s)
    g.move("a:1", "spin", "", g.until - 1, s)
    g.tick(g.until, s)
    g.move("a:1", "letter", "Z", g.opens_at, s)
    g.tick(g.until, s)
    assert g.mover == "a:2"  # a miss passes the turn
    assert g.solve("a:1", "a:1", "twitch", "better late than never", g.until - 1, s) == []
    g.players["a:2"].round = 300
    assert g.solve("a:2", "a:2", "twitch", "better late than never", g.until - 1, s)[0]["kind"] == "solved"
    assert g.players["a:2"].score == 1300 and g.players["a:1"].score == 0


def test_a_slow_contestant_loses_the_turn():
    g, s = game({"mode": "contestants", "seat_by": "first", "seats": 2})
    g.join("a:1", "A", "twitch", s)
    g.join("a:2", "B", "twitch", s)
    g.tick(g.until, s)
    events = g.tick(g.until, s)
    assert events[0]["kind"] == "too_slow" and g.mover == "a:2"


# The Opening Toss-Up and the Stuck Helper (user 2026-12-27, picked from what free chat games do) ------------------

OPENER = wp.Puzzle("Animal", "SLOTH")


def test_a_game_opens_with_a_toss_up_for_everyone_before_the_first_spin():
    g = wp.Game(random.Random(1))
    events = g.start(list(PUZZLES), 0.0, {**SETTINGS, "tossup_value": 700}, opener=OPENER)
    s = {**SETTINGS, "tossup_value": 700}
    assert events[1] == {"kind": "round", "round": 0, "of": 2, "category": "Animal", "type": "tossup", "opener": True}
    assert g.state == "tossup" and g.opening and g.round == 0 and g.puzzle is OPENER and len(g.puzzles) == 2
    first = g.puzzle_id
    assert g.tick(g.until, s)[0]["kind"] == "tossup_letter" and len(g.shown) == 1  # letters turn by themselves
    assert g.solve("kick:3", "Bud", "kick", "moss", 4.0, s)[0]["kind"] == "wrong_solve"
    assert g.solve("kick:3", "Bud", "kick", "sloth", 4.5, s) == []  # a wrong guess sits this one out
    solved = g.solve("twitch:1", "Moss", "twitch", "sloth", 5.0, s)
    assert solved[0]["kind"] == "solved" and solved[0]["bonus"] == 700 and g.players["twitch:1"].score == 700
    events = g.tick(g.until, s)  # then the game's own first puzzle, with the wheel
    assert events[0]["round"] == 1 and "opener" not in events[0] and not g.opening
    assert g.state == "spinning" and g.puzzle is PUZZLES[0] and g.puzzle_id != first
    assert g.players["twitch:1"].total == 700  # the opener's points stay


def test_an_opener_nobody_solves_shows_its_answer_and_the_game_goes_on():
    g = wp.Game(random.Random(1))
    g.start(list(PUZZLES), 0.0, SETTINGS, opener=OPENER)
    for _ in range(20):
        if g.state != "tossup":
            break
        events = g.tick(g.until, SETTINGS)
    assert events[0]["kind"] == "unsolved" and g.state == "between" and events[0]["round"] == 0
    g.tick(g.until, SETTINGS)
    assert g.round == 1 and g.state == "spinning"


def test_a_toss_up_race_has_no_opener_and_a_contestant_who_solves_it_goes_first():
    g = wp.Game(random.Random(1))
    g.start(list(PUZZLES), 0.0, {**SETTINGS, "mode": "tossup"}, opener=OPENER)
    assert g.opener is None and g.round == 1 and not g.opening
    s = {**SETTINGS, "mode": "contestants", "seat_by": "first", "seats": 2}
    g = wp.Game(random.Random(1))
    g.start(list(PUZZLES), 0.0, s, opener=OPENER)
    assert g.state == "joining"  # seats first, then the opener
    g.join("a:1", "A", "twitch", s)
    g.join("a:2", "B", "twitch", s)
    g.tick(g.until, s)
    assert g.state == "tossup" and g.opening
    assert g.solve("a:9", "Viewer", "twitch", "sloth", g.until - 1, s)[0]["kind"] == "solved"  # anyone may solve it
    g.tick(g.until, s)
    assert g.round == 1 and g.mover == "a:1"  # a viewer's win doesn't change whose turn is first


def test_the_opener_winner_among_the_contestants_takes_the_first_turn():
    s = {**SETTINGS, "mode": "contestants", "seat_by": "first", "seats": 2}
    g = wp.Game(random.Random(1))
    g.start(list(PUZZLES), 0.0, s, opener=OPENER)
    g.join("a:1", "A", "twitch", s)
    g.join("a:2", "B", "twitch", s)
    g.tick(g.until, s)
    assert g.solve("a:2", "B", "twitch", "sloth", g.until - 1, s)[0]["kind"] == "solved"
    g.tick(g.until, s)
    assert g.round == 1 and g.mover == "a:2" and g.state == "calling"


def test_after_two_quiet_turns_a_free_letter_turns_and_nobody_scores():
    g, s = game({"stuck_help": True, "stuck_after": 2})
    g.player("twitch:1", "Moss", "twitch")
    to_calling(g, s, 0.0)
    assert g.tick(g.until, s)[0]["kind"] == "no_letter" and g.quiet == 1  # one quiet turn: it only spins again
    to_calling(g, s, g.until - 0.5)
    events = g.tick(g.until, s)
    assert events == [{"kind": "letter", "letter": "T", "count": 4, "by": "helper", "gave": {}, "acorn": 0,
                       "helped": True}]  # the consonant that fills the most tiles
    assert "T" in g.shown and g.quiet == 0 and g.players["twitch:1"].total == 0 and g.state == "turning"
    g.tick(g.until, s)
    assert g.state == "spinning"  # and the game goes on


def test_a_called_letter_resets_the_quiet_count_and_the_helper_can_be_off():
    g, s = game({"stuck_after": 2})
    to_calling(g, s, 0.0)
    g.tick(g.until, s)
    now = to_calling(g, s, g.until - 0.5)
    g.vote("a:1", "A", "twitch", "Z", now)
    assert g.tick(g.until, s)[0]["by"] == "1 in chat" and g.quiet == 0
    g, s = game({"stuck_help": False})
    for _ in range(4):
        to_calling(g, s, g.until - 0.5 if g.until else 0.0)
        assert g.tick(g.until, s)[0]["kind"] == "no_letter"
    assert not g.shown


def test_a_quiet_speed_round_ends_instead_of_waiting_forever():
    g, s = game({"speed_final": True, "stuck_after": 1}, puzzles=[PUZZLES[0], wp.Puzzle("Thing", "TEA")])
    g.solve("a:1", "A", "twitch", "better late than never", 1.0, s)
    g.tick(g.until, s)
    assert g.kind == "speed"
    kinds = []
    for _ in range(40):
        if g.state == "between":
            break
        kinds += [e["kind"] for e in g.tick(g.until, s)]
    assert g.state == "between" and "letter" in kinds and kinds[-1] == "unsolved"


def test_contestants_who_all_sit_out_a_turn_get_a_free_letter():
    g, s = game({"mode": "contestants", "seat_by": "first", "seats": 2, "stuck_after": 1})
    g.join("a:1", "A", "twitch", s)
    g.join("a:2", "B", "twitch", s)
    g.tick(g.until, s)
    assert [e["kind"] for e in g.tick(g.until, s)] == ["too_slow", "turn"] and g.mover == "a:2"
    events = g.tick(g.until, s)  # the second in a row: every contestant has let one go by
    assert [e["kind"] for e in events] == ["too_slow", "letter"] and events[1]["helped"] and g.mover == "a:2"


# The plugin: chat, Leaves, controls, the picture -----------------------------------------------------------------

@pytest.fixture
def plugin(monkeypatch):
    pytest.importorskip("PySide6")
    from sprigcast.store import wheel_puzzle as mod

    said, paid = [], []
    monkeypatch.setattr(mod, "_say", lambda text, settings, places=None: said.append(text))
    monkeypatch.setattr(mod, "_reward", lambda key, name, leaves, settings: paid.append((key, leaves)) or leaves)
    mod.GAME.__init__(random.Random(5))
    mod._STATE.update(seen=None, version=-1, pack=None, pack_key=None, played=[], settings={}, walls={})
    board = mod.BOARD
    board.month, board.rows, board.best, board.winners = "", {}, {}, []
    yield mod, said, paid
    mod.GAME.__init__()


def test_chat_plays_a_whole_game_and_gets_leaves(plugin):
    mod, said, paid = plugin
    s = {**mod.WheelPuzzleSource.defaults, "rounds": 1, "own_puzzles": "Thing | ALARM CLOCK", "builtin_pack": False, "online_sayings": False}
    assert mod.command("!wheel start", "Viewer", "twitch:9", "twitch", False, s, 0.0) == ""  # not a mod
    assert mod.GAME.state == "stopped"
    assert mod.command("!wheel start", "Mod", "twitch:1", "twitch", True, s, 0.0) == "start"
    assert mod.GAME.state == "spinning" and mod.GAME.puzzle.answer == "ALARM CLOCK" and "starting" in said[0]
    assert mod.command("!wheel", "Viewer", "twitch:9", "twitch", False, s, 1.0) == "help"
    assert mod.command("!hello", "Viewer", "twitch:9", "twitch", False, s, 1.0) is None
    assert mod.command("!solve alarm clock", "Viewer", "twitch:9", "twitch", False, s, 2.0) == "solve"
    assert mod.GAME.state == "between" and any("solved it: ALARM CLOCK" in line for line in said)
    mod.tick(s, mod.GAME.until)
    assert mod.GAME.state == "over" and paid == [("twitch:9", 150)]
    assert mod._answer()["state"] == "over"


@pytest.fixture
def told(plugin, monkeypatch):
    """What each chat is told about its own answers."""
    mod, out = plugin[0], []
    monkeypatch.setattr(mod.sg, "say", lambda text, settings, where=None, what="": out.append((text, where)))
    monkeypatch.setattr(mod, "VERDICTS", mod.sg.Verdicts())
    return out


def test_every_solve_is_answered_in_chat(plugin, told):
    """User 2026-12-30: "when i do !solve for lucky leaf wheel give feedback in chat"."""
    mod, said, _paid = plugin
    s = {**mod.WheelPuzzleSource.defaults, "rounds": 1, "own_puzzles": "Thing | ALARM CLOCK", "builtin_pack": False,
         "online_sayings": False}

    def solve(name, words, now, place="twitch"):
        mod.command(f"!solve {words}".strip(), name, f"{place}:{name}", place, False, s, now)
        mod.VERDICTS.tell(s, now)
        return told[-1] if told else None

    assert solve("Ann", "alarm clock", 0.0) == ("@Ann No puzzle is up right now.", ("twitch",))
    mod.command("!wheel start", "Mod", "twitch:1", "twitch", True, s, 20.0)
    assert solve("Ann", "alarm bell", 21.0) == ("Not it, @Ann. You can try again in 20 seconds.", ("twitch",))
    assert solve("Ann", "alarm clock", 26.0) == ("@Ann You can try again in 15 seconds.", ("twitch",))
    count = len(told)
    solve("Ann", "alarm clock", 31.0)
    assert len(told) == count  # told a moment ago: quiet
    assert solve("Bud", "a big clock", 32.0, "kick") == ("Not it, @Bud. You can try again in 20 seconds.", ("kick",))
    mod.command("!solve", "Cat", "twitch:Cat", "twitch", False, s, 33.0)
    assert "Cat is solving" in said[-1]
    assert solve("Dot", "alarm clock", 40.0) == ("@Dot Cat is solving right now.", ("twitch",))
    mod._happened(mod.GAME.answer("twitch:Cat", "alarm clocks", 41.0, s), s)
    assert said[-1] == "Not it, @Cat. The puzzle is open again."
    count = len(told)
    solve("Dot", "alarm clock", 42.0)
    assert "@Dot solved it: ALARM CLOCK" in said[-1] and len(told) == count
    assert solve("Eve", "alarm clock", 50.0)[0] == "@Eve That puzzle is over. The next one comes soon."
    assert not any("ALARM" in text.upper() for text, _place in told)  # never the answer


def test_a_contestants_letter_is_answered_in_chat(plugin, told):
    mod, said, _paid = plugin
    s = {**mod.WheelPuzzleSource.defaults, "mode": "contestants"}
    mod.GAME.mode, mod.GAME.kind = "contestants", "spin"
    mod._happened([{"kind": "letter", "letter": "T", "count": 2, "by": "Ann", "gave": 0, "acorn": 0},
                   {"kind": "letter", "letter": "Q", "count": 0, "by": "Ann", "gave": 0, "acorn": 0}], s)
    assert said == ["Yes, @Ann! T is on 2 tiles.", "No Q, @Ann."]


def test_chat_hears_the_opening_toss_up_and_the_free_letter(plugin):
    mod, said, _paid = plugin
    s = {**mod.WheelPuzzleSource.defaults, "rounds": 1, "bonus_round": False, "stuck_after": 1,
         "own_puzzles": "Thing | ALARM CLOCK\nAnimal | SLOTH", "builtin_pack": False, "online_sayings": False}
    mod.command("!wheel start", "Mod", "twitch:1", "twitch", True, s, 0.0)
    g = mod.GAME
    assert g.state == "tossup" and g.opening and len(g.puzzles) == 1
    assert any(line.startswith("Opening Toss-Up, for everyone: the category is") for line in said)
    from PySide6.QtWidgets import QApplication

    _app = QApplication.instance() or QApplication([])
    mod._STATE["settings"] = s
    assert mod.paint(mod._answer(), s, 0.5) is not None  # the card says Opening Toss-Up, not "Puzzle 0 of 1"
    mod.command(f"!solve {g.puzzle.answer}", "Viewer", "twitch:9", "twitch", False, s, 1.0)
    assert g.state == "between"
    mod.tick(s, g.until)
    assert g.round == 1 and not g.opening
    for _ in range(60):
        if any("free letter" in line for line in said):
            break
        mod.tick(s, g.until)
    assert any(line.startswith("Quiet out there, so here's a free letter: ") for line in said)
    one = {**s, "own_puzzles": "Thing | ALARM CLOCK"}  # no puzzle to spare: the game starts with the wheel
    mod.GAME.__init__(random.Random(5))
    mod._STATE.update(pack=None, pack_key=None, played=[])
    mod.command("!wheel start", "Mod", "twitch:1", "twitch", True, one, 0.0)
    assert mod.GAME.state == "spinning" and not mod.GAME.opening
    mod.GAME.__init__(random.Random(5))
    mod._STATE.update(pack=None, pack_key=None, played=[])
    mod.command("!wheel start", "Mod", "twitch:1", "twitch", True, {**s, "opener": False}, 0.0)
    assert mod.GAME.state == "spinning"  # switched off


def test_a_finished_game_goes_on_this_months_board_with_games_and_wins(plugin):
    """User 2026-12-27: wins and points that last between games, a monthly reset, and a stats command."""
    mod, said, _paid = plugin
    s = dict(mod.WheelPuzzleSource.defaults)
    results = [{"key": "twitch:1", "name": "Fern", "score": 2400}, {"key": "kick:2", "name": "Moss", "score": 900},
               {"key": "kick:3", "name": "Bud", "score": 0, "acorns": 25}]
    december = 1798000000.0  # 2026-12-23
    mod._keep(results, s, december)
    mod._keep([{"key": "kick:2", "name": "Moss", "score": 1000}], s, december + 60)
    assert mod.board_rows() == [("Fern", "2,400", "1", "1"), ("Moss", "1,900", "2", "1")]  # no row for no points
    assert mod.BOARD.best["kick:2"]["best"] == 1000
    assert mod.command("!wheel stats", "Moss", "kick:2", "kick", False, s, 0.0) == "stats"
    assert said[-1] == "@Moss this month: #2 with 1,900 points in 2 games, 1 win. Your best game: 1,000."
    mod.command("!wheel stats", "New", "twitch:7", "twitch", False, s, 0.0)
    assert said[-1].startswith("@New you aren't on this month's board yet")
    assert mod.command("!wheel top", "New", "twitch:7", "twitch", False, s, 0.0) == "top"
    assert said[-1] == "Lucky Leaf Wheel, this month: 1. Fern 2,400 · 2. Moss 1,900."
    mod._keep([{"key": "kick:3", "name": "Bud", "score": 50}], s, december + 40 * 86400)  # a game in February
    assert mod.board_rows() == [("Bud", "50", "1", "1")] and mod.past_winners()[0][1:] == ("Fern", "2,400 Points")
    assert any(line.startswith("Fern won Lucky Leaf Wheel for December 2026") for line in said) or mod.BOARD.winners
    mod._keep([{"key": "kick:3", "name": "Bud", "score": 50}], {**s, "monthly_reset": False}, december + 90 * 86400)
    assert mod.board_rows() == [("Bud", "100", "2", "2")]  # with the reset off the board carries on
    mod.reset_month_now()
    assert mod.board_rows() == [] and mod.BOARD.best and mod.BOARD.winners  # bests and past winners stay
    cls = mod.WheelPuzzleSource
    assert cls.leaderboard.step == "Leaderboard" and cls.leaderboard.columns == ("Points", "Games", "Wins")
    assert cls.leaderboard.files == ("wheel_puzzle.json",) and dict(cls.steps)["Leaderboard"] == ("monthly_reset",)


def test_a_whole_game_in_chat_lands_on_the_board(plugin):
    mod, _said, _paid = plugin
    s = {**mod.WheelPuzzleSource.defaults, "rounds": 1, "own_puzzles": "Thing | ALARM CLOCK", "builtin_pack": False, "online_sayings": False}
    mod.command("!wheel start", "Mod", "twitch:1", "twitch", True, s, 0.0)
    mod.command("!solve alarm clock", "Viewer", "twitch:9", "twitch", False, s, 2.0)
    mod.tick(s, mod.GAME.until)
    assert mod.GAME.state == "over" and mod.board_rows() == [("Viewer", "1,000", "1", "1")]


def test_the_pack_is_read_once_and_own_puzzles_come_first(plugin):
    mod, _said, _paid = plugin
    s = {**mod.WheelPuzzleSource.defaults, "own_puzzles": "Mine | SLOTH VILLAGE"}
    both = mod.pack(s)
    assert both[0].answer == "SLOTH VILLAGE" and len(both) > 1000 and mod.pack(s) is both
    assert len(mod.pack({**s, "builtin_pack": False, "online_sayings": False})) == 1


def test_its_settings_are_eight_short_steps_of_cards(plugin):
    """User 2026-12-27 "looks good" on Petal's card drawing (petal/pc-08/LEAF-WHEEL-SPEC.md): eight short steps, each
    about one thing; the clocks fill their own; sounds and chat lines share one. Every setting has one place and
    none is lost."""
    from sprigcast.app import plugin_steps

    mod, _said, _paid = plugin
    cls = mod.WheelPuzzleSource
    steps = dict(plugin_steps.plan(cls, list(cls.defaults)))
    assert list(steps) == ["Quick Start", "The Game", "Clocks", "Wheel and Puzzles", "Leaves", "Sound and Chat",
                           "Leaderboard", "Pick a Look"]  # no More
    assert steps["Quick Start"] == ["mode", "seats", "seat_by", "command", "play_twitch", "play_youtube", "play_kick"]
    assert all(key.endswith("_s") or key == "bonus_round" for key in steps["Clocks"])  # every time in one place
    assert not [key for key in cls.defaults if key.endswith("_s") and key not in steps["Clocks"]]
    assert cls.shows_when["team_leaves"] == ("teams", (True,))  # the teammates' Leaves only while teams play
    placed = [k for keys in steps.values() for k in keys]
    assert sorted(placed) == sorted(cls.defaults) and len(set(placed)) == len(placed)
    known = {"text_color", "card_color", "accent_color", "font"}
    assert not [k for k in cls.defaults if k not in cls.labels and k not in known]
    assert set(cls.step_tabs) == set(steps) and not getattr(cls, "hints", None)
    assert sorted(k for _title, keys in cls.cards for k in keys) == sorted(cls.defaults)  # the old page loses none


def test_each_step_is_cards_that_always_have_a_head(plugin):
    """Petal: a step is cards of a few rows with a plain title, each starting at a row whose card can show; on/off
    extras, the packs, the places, the setups, the wedges and the long lists are the shared pop-up's cards."""
    mod, _said, _paid = plugin
    cls = mod.WheelPuzzleSource
    order = [key for _title, keys in cls.steps for key in keys]
    heads = sorted(cls.step_bars, key=order.index)
    assert [cls.step_bars[key] for key in heads] == [
        "Quick Start", "Chat Plays", "Game", "Extras", "Letters and Answers", "Bonus Round", "Wedges", "Puzzles",
        "Leaves", "Winners", "Sounds", "Chat Lines"]
    assert not getattr(cls, "step_shut", None) and cls.opens["sound_start"][:2] == ("Each Sound", "Choose")
    cards = list(cls.switch_cards)
    assert cards == ["auto_spin", "speed_final", "opener", "teams", "solve_lock", "builtin_pack", "online_sayings",
                     "own_pack"] and all(cls.defaults[key] in (True, False) for key in cards)
    game = list(dict(cls.steps)["The Game"])
    assert game[game.index("auto_spin"):] == cards[:5] and cls.step_bars["auto_spin"] == "Extras"
    _icon, (key, count, many, one) = cls.switch_cards["own_pack"]
    assert (key, count("Thing | ALARM CLOCK\nnot a puzzle\nAnimal | SLOTH"), many, one) == (
        "own_puzzles", 2, "{n} Puzzles", "1 Puzzle")
    assert cls.place_cards == ("play_twitch", "play_youtube", "play_kick")
    assert cls.edit_words == {"say_in_chat": ("start_words", "solved_words", "over_words")}
    assert len(cls.opens["sound_start"][2]) == 9 and set(cls.tile_grid) == {"wedges"}
    grid = cls.tile_grid["wedges"]
    assert grid["count"] == 24 and len(grid["colors"](grid["start"])) == 24 and cls.defaults["wedges"] == grid["start"]
    assert grid["colors"]("wilt, 500, 2500, free")[:4] == ("#221915", "#2fae5a", "#c9a227", "#3fd6c4")


def test_your_puzzles_are_tiles_and_one_that_will_not_fit_says_so(plugin):
    """User 2026-12-28 (project chat): the puzzle tiles "should be done". Petal's drawing: two across, the answer
    big and its category under it, Paste Many for the plain text box."""
    mod, _said, _paid = plugin
    tiles = mod.WheelPuzzleSource.word_tiles["own_puzzles"]
    assert (tiles["across"], tiles["columns"], tiles["title"], tiles["under"]) == (2, ("Category", "Answer"), 1, 0)
    assert tiles["paste"] == "Paste Many" and tiles["notes"] == "#"
    assert tiles["fits"]("Thing | ALARM CLOCK") and not tiles["fits"]("Thing | " + "SUPERCALIFRAGILISTIC " * 4)
    assert not tiles["fits"]("Thing | OX")  # too short to be a puzzle


def test_a_ready_made_setup_fills_the_game_in_and_lets_go_when_changed(plugin):
    """User 2026-12-27 (All four): Quick Game, Full Show and Marathon on Quick Start."""
    mod, _said, _paid = plugin
    cls = mod.WheelPuzzleSource
    assert [(title, line) for title, line, _icon, _values in cls.setups["cards"]] == [
        ("Quick Game", "1 puzzle"), ("Full Show", "3 puzzles"), ("Marathon", "8 puzzles")]
    assert cls.setups["step"] == "Quick Start" and mod.setup_of(dict(cls.defaults)) == "full"  # as it comes
    quick = mod.use_setup(dict(cls.defaults), "quick")
    assert (quick["rounds"], quick["opener"], quick["bonus_round"]) == (1, False, False)
    assert mod.setup_of(quick) == "quick" and mod.setup_of({**quick, "rounds": 2}) == ""
    assert mod.setup_of(mod.use_setup(quick, "marathon")) == "marathon" and mod.use_setup(quick, "nope") == quick
    assert all(key in cls.defaults for _t, _l, _i, values in cls.setups["cards"] for key in values)
    mod.start_game({**quick, "own_puzzles": "Thing | ALARM CLOCK\nAnimal | SLOTH"}, 0.0)
    assert mod.GAME.round == 1 and not mod.GAME.opening and mod.GAME.bonus_puzzle is None  # one puzzle, straight in


def test_the_three_puzzle_packs_switch_on_their_own_and_one_always_plays(plugin):
    """Petal's drawing: Built-In, Sayings and Yours are cards with a switch; Built-In off is what Only My Puzzles
    was; at least one pack stays on."""
    mod, _said, _paid = plugin
    s = {**mod.WheelPuzzleSource.defaults, "own_puzzles": "Mine | SLOTH VILLAGE"}
    assert mod.packs_on(s) == (True, True, True)
    assert mod.packs_on({**s, "builtin_pack": False}) == (False, True, True)
    sayings = mod.pack({**s, "builtin_pack": False, "own_pack": False})
    assert len(sayings) > 500 and all(p.source for p in sayings[:5]) if hasattr(sayings[0], "source") else sayings
    assert mod.packs_on({**s, "builtin_pack": False, "online_sayings": False, "own_pack": False}) == (True, False, False)
    assert mod.packs_on({**s, "builtin_pack": False, "online_sayings": False, "own_puzzles": ""}) == (True, False, False)
    assert mod.packs_on({**s, "only_own": True}) == (False, False, True)  # saved before the packs were cards
    assert [p.answer for p in mod.pack({**s, "only_own": True})] == ["SLOTH VILLAGE"]
    assert "only_own" not in mod.WheelPuzzleSource.defaults


def test_the_card_paints_in_every_state(plugin):
    from PySide6.QtWidgets import QApplication

    _app = QApplication.instance() or QApplication([])
    mod, _said, _paid = plugin
    s = dict(mod.WheelPuzzleSource.defaults)
    assert mod.paint(mod.view(0.0), s, 0.5).width() == 640  # nothing on
    mod.start_game({**s, "own_puzzles": "Thing | ALARM CLOCK", "builtin_pack": False, "online_sayings": False, "rounds": 1}, 0.0)
    spinning = mod.view(1.0)
    assert spinning["state"] == "spinning" and spinning["wheel"] != mod.view(2.0)["wheel"]
    for state in ("calling", "solved"):
        image = mod.paint(mod._sample(state), s, 0.5)
        assert not image.isNull() and image.pixelColor(120, 200).alpha() > 0  # the wheel's art is there
    assert (mod._art_folder() / "wedges.webp").exists()


def test_the_engine_stacks_the_card_and_turns_the_wheel_itself(plugin, monkeypatch):
    """Maple 2026-12-30 (the 24/7 stream on a 2018 MacBook Pro): the card took 5.1 ms a frame and was drawn every
    second frame, because a spin painted and sent the whole card for each frame. With the native engine the stage,
    the wheel's face and what is over it are pictures of their own: a spin only turns the face."""
    import numpy as np
    from PySide6.QtWidgets import QApplication

    from sprigcast.core import drawn, painted

    _app = QApplication.instance() or QApplication([])
    mod, _said, _paid = plugin
    s = dict(mod.WheelPuzzleSource.defaults)
    calling = mod._sample("calling")
    turning = {k: x for k, x in calling.items() if k not in ("left", "secs", "tally")}
    turning.update(state="turning", last=("T", 4), board=tuple(calling["board"]))
    for v in (calling, mod._sample("solved"), {**calling, "secs": 2, "left": 0.11}, {**calling, "left": 0.0},
              *({**turning, "turning": ("T", step)} for step in (0, 3, 6, 11, 40))):  # as it was painted in one
        v = {**v, "wheel": 0.31}
        whole = painted.Frame()(mod.paint(v, s, 1.0)).astype(int)
        layers = mod.paint_layers(mod.layered(v), s, 1.0)
        stacked = layers.turned(mod.wheel_turn(v), v.get("left"), v.get("secs", 99) <= 3,
                                v["turning"][1] if "turning" in v else None).picture().astype(int)
        off = np.abs(whole - stacked)
        assert whole.shape == stacked.shape and off.mean() < 0.6 and (off > 40).mean() < 0.002, (off.mean(), off.max())
    assert mod.paint_layers(mod._sample("calling"), s, 1.0).back is layers.back  # the stage is painted once

    monkeypatch.setattr(painted, "DRAW_ASIDE", False)
    monkeypatch.setattr(drawn, "ENGINE", True)
    painted_times = []
    real = mod.paint
    monkeypatch.setattr(mod, "paint", lambda *a, **k: painted_times.append(a[3:] or k.get("layer")) or real(*a, **k))
    source = mod.WheelPuzzleSource("wheel-1", {})
    now = [100.0]
    monkeypatch.setattr(mod.time, "monotonic", lambda: now[0])
    mod.start_game({**s, "own_puzzles": "Thing | ALARM CLOCK", "builtin_pack": False, "online_sayings": False,
                    "rounds": 1, "opener": False}, now[0])
    mod.spin(s, now[0])
    assert mod.GAME.state == "spinning"
    first = source.video_frame()
    assert isinstance(first, drawn.Drawn) and [place.key.split(":")[1] for place in first.places] == [
        "back", "face", "front", "words"]
    count = len(painted_times)
    turns = []
    for _ in range(20):  # a spin: twenty frames, none of them painted
        now[0] += 1 / 30
        frame = source.video_frame()
        assert isinstance(frame, drawn.Drawn) and frame.places[2].image is first.places[2].image
        turns.append(frame.places[1].transform)
    assert len(painted_times) == count and len(set(turns)) == 20
    assert source.video_frame() is None  # nothing moved: nothing is sent

    # a Speed Round (Maple 2026-12-31, build 14: 5.0 ms at the end of a game): the time bar and a called letter's
    # tiles move by themselves too, so only the seconds in the words are painted, never the card
    game = mod.GAME
    now[0] += 5
    mod.tick(s, now[0])
    assert game.state == "calling"
    now[0] = game.opens_at + 0.01
    source.video_frame()
    painted_times.clear()
    lists = 0
    while now[0] < game.until - 0.1:
        now[0] += 1 / 30
        lists += source.video_frame() is not None
    assert lists > 60 and ("front",) not in painted_times and len(painted_times) <= mod.wp.CALL_S_DEFAULT
    game.state, game.turning, game.shown = "turning", ("C", 2, now[0]), {"C"}
    source.video_frame()
    painted_times.clear()
    widths = set()
    for _ in range(50):
        now[0] += 1 / 30
        frame = source.video_frame()
        if frame is not None:
            tiles = [place for place in frame.places if place.key.startswith("wheel:tile")]
            assert len(tiles) == 2  # ALARM CLOCK's C's
            widths.update(round(place.w, 1) for place in tiles)
    assert painted_times == [] and len(widths) > 3
    monkeypatch.setattr(drawn, "ENGINE", False)  # without the engine, the card is one painted picture as before
    now[0] += 1 / 30
    assert isinstance(source.video_frame(), np.ndarray)


# Sounds ----------------------------------------------------------------------------------------------------------

def test_pegs_tick_when_they_pass_the_pointer_and_slow_down():
    from sprigcast import wheel_puzzle_sound as wps

    times = wps.peg_times(0.01, 3.5, wp.SPIN_S, 24)
    assert len(times) == 84 and times == sorted(times) and 0 < times[0] < 0.05 and times[-1] <= wp.SPIN_S
    gaps = [b - a for a, b in zip(times, times[1:])]
    assert gaps[-1] > gaps[0] * 5  # quick at first, slow at the end
    for at in times[::10]:  # each tick is where the picture has a peg under the pointer
        spot = 0.01 + 3.5 * (1 - (1 - at / wp.SPIN_S) ** 3)
        assert abs(spot * 24 - round(spot * 24)) < 1e-3
    assert wps.peg_times(0.5, 0.0, wp.SPIN_S, 24) == []


def test_every_sound_is_made_quiet_enough_and_has_a_volume(plugin):
    import numpy as np

    from sprigcast import wheel_puzzle_sound as wps

    mod, _said, _paid = plugin
    for name in wps.NAMES:
        sound = wps.make(name)
        assert sound.dtype == np.float32 and sound.shape[1] == 2 and 0.05 < float(np.abs(sound).max()) <= 0.61, name
        assert f"sound_{name}" in mod.WheelPuzzleSource.defaults and name in wps.LABELS
    assert set(wps.CUES.values()) | {"peg"} == set(wps.NAMES)


def test_the_leaf_plays_each_moment_once_and_a_spin_peg_by_peg(plugin, monkeypatch):
    import numpy as np

    from sprigcast import wheel_puzzle_sound as wps

    mod, _said, _paid = plugin
    wps.warm()
    wps.wait()
    source = mod.WheelPuzzleSource("w1", {})
    assert not source.read_block(480).any()
    s = {**mod.WheelPuzzleSource.defaults, "rounds": 1, "own_puzzles": "Thing | ALARM CLOCK", "builtin_pack": False, "online_sayings": False}
    monkeypatch.setattr(mod.time, "monotonic", lambda: 0.0)
    mod.start_game(s, 0.0)  # cues: start, spin
    heard = np.concatenate([source.read_block(4800) for _ in range(50)])  # 5 seconds
    assert heard[:4800].any() and np.abs(heard).max() <= 2.0
    last_peg = wps.peg_times(mod.GAME.wheel_at, mod.GAME.spin.turns, wp.SPIN_S, 24)[-1]
    at = int(last_peg * wps.RATE)
    assert heard[at:at + 480].any()  # the last peg ticks right where the wheel has it
    assert not source.read_block(4800).any()  # nothing plays twice
    source.settings = {"sounds": False}
    mod.GAME.cue("ding")
    assert not source.read_block(4800).any()


# Sayings from Wiktionary ------------------------------------------------------------------------------------------

SAYINGS = Path(__file__).resolve().parents[1] / "src/sprigcast/store/assets/wheel_puzzle/sayings.txt"


def test_the_sayings_pack_names_its_source_and_every_saying_fits_the_board():
    text = SAYINGS.read_text(encoding="utf-8")
    assert "Wiktionary" in text and "CC BY-SA 4.0" in text
    sayings = wp.sayings_from(text)
    assert len(sayings) > 600 and len({p.answer for p in sayings}) == len(sayings)
    for p in sayings:
        assert p.source == "wiktionary" and p.category == "Proverb" and wp.lay_out(p.answer), p.answer
    words = {w for p in sayings for w in wp.plain(p.answer).split()}
    assert not words & {"DICKS", "HOES", "BULLSHIT", "ASSHOLES", "HYMEN", "BOOB", "WOKE"}


def test_the_streamers_blocked_words_keep_a_saying_out():
    text = "Proverb | HASTE MAKES WASTE\nProverb | STILL WATERS RUN DEEP\n"
    assert [p.answer for p in wp.sayings_from(text, frozenset({"waste"}))] == ["STILL WATERS RUN DEEP"]


def test_sayings_join_the_pack_with_their_credit_and_can_be_switched_off(plugin):
    mod, _said, _paid = plugin
    s = dict(mod.WheelPuzzleSource.defaults)
    both = mod.pack(s)
    theirs = [p for p in both if p.source == "wiktionary"]
    assert len(theirs) > 600 and len({p.answer for p in both}) == len(both)  # the same saying isn't in twice
    assert not [p for p in mod.pack({**s, "online_sayings": False}) if p.source]
    assert len(mod.pack({**s, "online_sayings": False})) > 1000
    mod.GAME.start([theirs[0]], 0.0, {**s, "rounds": 1})
    assert mod.view(1.0)["credit"] == wp.WIKTIONARY_CREDIT


# Solve Lock -------------------------------------------------------------------------------------------------------

def _calling(settings=None):
    """A game in Everyone Plays with the wheel stopped on a value and letters open."""
    game = wp.Game(random.Random(3))
    s = {"rounds": 1, "speed_final": False, "fair_start_s": 0, **(settings or {})}
    game.start([wp.Puzzle("Phrase", "BETTER LATE THAN NEVER")], 0.0, s)
    now = 0.0
    while not (game.state == "calling" and game.spin is not None and game.spin.kind == "value"):
        now += 0.5
        game.tick(now, s)
        assert now < 300
    return game, s, now


def test_a_bare_solve_holds_the_puzzle_for_that_viewer():
    game, s, now = _calling()
    until = game.until
    assert game.claim_solve("t:ann", "Ann", "twitch", now, s) == [{"kind": "claim", "name": "Ann", "secs": 15}]
    assert not game.vote("t:bob", "Bob", "twitch", "T", now + 1)  # letters wait
    assert game.solve("t:bob", "Bob", "twitch", "better late than never", now + 1, s) == []  # and so do other solves
    assert game.claim_solve("t:bob", "Bob", "twitch", now + 1, s) == []
    assert game.answer("t:bob", "better late than never", now + 2, s) == []
    assert game.tick(now + 6, s) == [] and game.state == "calling"
    assert game.until == pytest.approx(until + 6)  # the letter clock stood still
    got = game.answer("t:ann", "Better late than never!", now + 8, s)
    assert got[0]["kind"] == "solved" and got[0]["name"] == "Ann" and game.claim is None


def test_a_wrong_answer_opens_the_puzzle_again_and_that_viewer_waits():
    game, s, now = _calling()
    left = game.until - now
    game.claim_solve("t:ann", "Ann", "twitch", now, s)
    got = game.answer("t:ann", "better late than ever", now + 5, s)
    assert got == [{"kind": "wrong_solve", "name": "Ann", "quiet": False, "slow": False}]
    assert game.claim is None and game.state == "calling" and game.until - (now + 5) == pytest.approx(left)
    assert game.claim_solve("t:ann", "Ann", "twitch", now + 10, s) == []  # 20 s wait
    assert game.vote("t:bob", "Bob", "twitch", "T", now + 6)
    assert game.claim_solve("t:bob", "Bob", "twitch", now + 6, s)


def test_a_solver_who_never_answers_times_out_and_waits_longer():
    game, s, now = _calling()
    game.claim_solve("t:ann", "Ann", "twitch", now, s)
    assert game.tick(now + 14, s) == []
    got = game.tick(now + 15, s)
    assert got == [{"kind": "wrong_solve", "name": "Ann", "quiet": False, "slow": True}] and game.claim is None
    assert game.wrong_until["t:ann"] == pytest.approx(now + 15 + 60)


def test_the_wheel_still_comes_to_rest_while_someone_solves_and_a_pause_holds_their_time():
    game = wp.Game(random.Random(3))
    s = {"rounds": 1, "speed_final": False}
    game.start([wp.Puzzle("Phrase", "BETTER LATE THAN NEVER")], 0.0, s)
    now = 0.0
    while game.state != "spinning":
        now += 0.5
        game.tick(now, s)
    game.claim_solve("t:ann", "Ann", "twitch", now, s)
    game.tick(now + wp.SPIN_S + 0.1, s)
    assert game.state != "spinning" and game.claim is not None
    game.pause(now + 6)
    assert game.answer("t:ann", "better late than never", now + 7, s) == []
    game.resume(now + 30)
    assert game.tick(now + 31, s) == [] and game.claim is not None  # 6 s used, 9 left
    assert game.answer("t:ann", "better late than never", now + 32, s)[0]["kind"] == "solved"


def test_solve_lock_in_chat_only_the_solvers_next_line_counts(plugin):
    mod, said, _paid = plugin
    s = {**mod.WheelPuzzleSource.defaults, "rounds": 1, "speed_final": False, "fair_start_s": 0}
    game, _s, now = _calling()
    mod.GAME.__dict__.update(game.__dict__)
    assert mod.command("!solve", "Ann", "twitch:ann", "twitch", False, s, now) == "solve"
    assert mod.GAME.claim[0] == "twitch:ann" and any("Ann is solving" in line for line in said)
    assert mod.view(now + 1)["claim"] == ("Ann", 14)
    mod.command("!solve better late than never", "Bob", "twitch:bob", "twitch", False, s, now + 1)
    assert mod.GAME.state == "calling"
    mod._happened(mod.GAME.answer("twitch:ann", "better late than never", now + 2, s), s)
    assert mod.GAME.state == "between" and mod.GAME.players[mod.GAME.solver].name == "Ann"
    game, _s, now = _calling()
    mod.GAME.__dict__.update(game.__dict__)
    mod.command("!solve", "Ann", "twitch:ann", "twitch", False, {**s, "solve_lock": False}, now)
    assert mod.GAME.claim is None  # switched off: a bare !solve does nothing
    mod.paint({**mod._sample(), "claim": ("Ann", 9)}, s)


# Bonus Round and Platform Teams -----------------------------------------------------------------------------------

def _to_bonus(settings=None):
    """A one-puzzle game solved by Ann, run on to the Bonus Round (the bonus answer: GARDEN PATH)."""
    game = wp.Game(random.Random(3))
    s = {"rounds": 1, "speed_final": False, "fair_start_s": 0, **(settings or {})}
    game.start([wp.Puzzle("Phrase", "BETTER LATE THAN NEVER"), wp.Puzzle("Place", "GARDEN PATH")], 0.0, s)
    game.solve("t:ann", "Ann", "twitch", "better late than never", 1.0, s)
    at = game.until
    return game, s, at, game.tick(at, s)


def test_the_top_scorer_gets_a_bonus_round_with_six_free_letters():
    game, s, now, events = _to_bonus()
    assert events == [{"kind": "bonus", "name": "Ann", "platform": "twitch", "category": "Place"}]
    assert game.state == "bonus_pick" and game.kind == "bonus" and game.shown == set("RENT")
    assert game.bonus_letters("t:bob", "G D P A", now + 1, s) == []  # only the bonus player
    assert game.bonus_letters("t:ann", "lol this is hard", now + 1, s) == []  # chatter isn't a pick
    assert game.bonus_letters("t:ann", "G D P R", now + 1, s) == [{"kind": "bonus_bad", "name": "Ann"}]  # R is out
    assert game.bonus_letters("t:ann", "G D A E", now + 1, s) == [{"kind": "bonus_bad", "name": "Ann"}]  # 2 vowels
    got = game.bonus_letters("t:ann", "g, d, p, a", now + 2, s)
    assert got == [{"kind": "bonus_letters", "name": "Ann", "letters": ("G", "D", "P", "A"), "secs": 15}]
    assert game.state == "bonus_solve" and "".join(game.board()).count("_") == 1  # only the H is hidden
    assert game.bonus_guess("t:ann", "garden bath", now + 3, s) == []  # a wrong try costs nothing
    assert game.bonus_guess("t:bob", "garden path", now + 3, s) == []
    won = game.bonus_guess("t:ann", "Garden Path", now + 4, s)
    assert won[0]["kind"] == "bonus_won" and game.state == "between"
    over = game.tick(game.until, s)
    assert over[0]["kind"] == "over" and over[0]["results"][0]["bonus"] is True
    assert wp.leaves_for(over[0]["results"], 10, (50, 25, 10), bonus=100) == [(over[0]["results"][0], 250)]


def test_a_slow_bonus_player_solves_with_the_free_letters_or_runs_out_of_time():
    game, s, now, _events = _to_bonus()
    assert game.tick(now + 24, s) == []
    assert game.tick(now + 25, s) == [{"kind": "bonus_letters", "name": "Ann", "letters": (), "secs": 15}]
    lost = game.tick(now + 40, s)
    assert lost == [{"kind": "bonus_lost", "name": "Ann", "platform": "twitch", "answer": "GARDEN PATH"}]
    over = game.tick(game.until, s)
    assert over[0]["kind"] == "over" and over[0]["results"][0]["bonus"] is False


def test_no_bonus_round_when_it_is_off_or_nobody_scored():
    game, s, _now, events = _to_bonus({"bonus_round": False})
    assert events[0]["kind"] == "over" and game.state == "over"
    game = wp.Game(random.Random(3))
    s = {"rounds": 1, "speed_final": False}
    game.start([wp.Puzzle("Phrase", "BETTER LATE THAN NEVER"), wp.Puzzle("Place", "GARDEN PATH")], 0.0, s)
    game.skip(1.0, s)
    assert game.tick(game.until, s)[0]["kind"] == "over"


def test_platform_teams_score_by_average_and_winners_get_team_leaves():
    game = wp.Game()
    for key, platform, score in (("t:a", "twitch", 900), ("t:b", "twitch", 100), ("t:c", "twitch", 0),
                                 ("y:a", "youtube", 800), ("k:a", "kick", 300)):
        game.player(key, key, platform).score = score
    assert game.teams() == [("youtube", 800, 1), ("twitch", 500, 2), ("kick", 300, 1)]
    results = [{"key": "t:a", "platform": "twitch", "score": 900}, {"key": "y:a", "platform": "youtube", "score": 800}]
    assert [n for _row, n in wp.leaves_for(results, 10, (), team="youtube", team_leaves=10)] == [90, 90]


def test_the_bonus_round_and_teams_in_chat_and_on_the_card(plugin):
    mod, said, paid = plugin
    s = {**mod.WheelPuzzleSource.defaults, "rounds": 1, "speed_final": False, "fair_start_s": 0, "teams": True}
    game, _s, now, _events = _to_bonus()
    game.player("youtube:bob", "Bob", "youtube").score = 400
    mod.GAME.__dict__.update(game.__dict__)
    mod._STATE["settings"] = s
    view = mod.view(now + 1)
    assert view["bonus"] == "Ann" and view["teams"] == (("twitch", 1000, 1), ("youtube", 400, 1))
    mod.paint(view, s)
    mod._happened(mod.GAME.bonus_letters("t:ann", "GDPA", now + 2, s), s)
    assert any("Ann picked G D P A" in line for line in said)
    mod.paint(mod.view(now + 3), s)
    mod.command("!solve garden path", "Ann", "t:ann", "twitch", False, s, now + 4)
    assert any("wins the Bonus Round: GARDEN PATH" in line for line in said)
    mod.paint(mod.view(now + 5), s)
    mod.tick(s, mod.GAME.until)
    assert mod.GAME.state == "over" and ("t:ann", 100 + 50 + 100 + 10) in paid and ("youtube:bob", 40 + 25) in paid
    assert any("Team Twitch wins!" in line for line in said)


# The Twitch extension ---------------------------------------------------------------------------------------------

def _ext(plugin, game, settings=None):
    mod, said, _paid = plugin
    s = {**mod.WheelPuzzleSource.defaults, "rounds": 1, "speed_final": False, "fair_start_s": 0, **(settings or {})}
    mod.GAME.__dict__.update(game.__dict__)
    mod._STATE["settings"] = s
    return mod, s, said


def test_the_extension_sees_the_board_with_times_not_seconds_and_no_answer(plugin):
    game, _s, now = _calling()
    mod, s, _said = _ext(plugin, game)
    assert mod.extension_view(now, 1_900_000_000.0) == mod.extension_view(now, 1_900_000_000.0)
    view = mod.extension_view(now, 1_900_000_000.0)
    assert view["id"] == mod.GAME.puzzle_id and view["state"] == "calling" and view["cat"] == "Phrase"
    assert view["board"] == mod.GAME.board() and view["spun"] is True and view["lock"] is True
    assert view["ends"] == round(1_900_000_000.0 + mod.GAME.until - now)
    later = mod.extension_view(now + 3, 1_900_000_003.0)
    assert later == view  # nothing ticks: the page counts down by itself
    assert mod.extension_view(now + 4, 1_900_000_004.6) == view  # nor when the two clocks drift apart a little
    text = str(view)
    assert "BETTER" not in text and "twitch:" not in text and len(text) < 1000
    mod._STATE["settings"] = {**s, "play_twitch": False}
    assert mod.extension_view(now, 0.0) is None
    mod.GAME.stop()
    mod._STATE["settings"] = s
    assert mod.extension_view(now, 0.0) is None


def test_a_letter_tapped_in_the_extension_counts_like_one_typed_in_chat(plugin):
    game, _s, now = _calling()
    mod, s, _said = _ext(plugin, game)
    pid = mod.GAME.puzzle_id
    assert mod.from_viewer("twitch:7", "Fern", "letter", "T", "old1", now) == "That puzzle is over. The new one is up now."
    assert mod.from_viewer("twitch:7", "Fern", "letter", "T", pid, now) == "Your letter is in: T."
    assert mod.GAME.votes["twitch:7"][0] == "T" and mod.GAME.players["twitch:7"].platform == "twitch"
    assert mod.from_viewer("twitch:7", "Fern", "letter", "N", pid, now + 1) == "Your letter this turn is T."
    assert mod.from_viewer("twitch:8", "Moss", "spin", "", pid, now + 1) == "The wheel spins by itself in this game."
    assert mod.from_viewer("twitch:8", "Moss", "hack", "", pid, now + 1) == ""
    assert mod.from_viewer("twitch:8", "Moss", "join", "", "", now + 1) == "Seats are only taken at the start of a game."
    mod.GAME.pause(now + 2)
    assert mod.from_viewer("twitch:8", "Moss", "letter", "N", pid, now + 2) == "The game is paused."


def test_an_answer_from_the_extension_solves_or_waits_and_is_never_said(plugin):
    game, _s, now = _calling()
    mod, s, said = _ext(plugin, game)
    pid = mod.GAME.puzzle_id
    assert mod.from_viewer("twitch:7", "Fern", "solve", "better late than ever", pid, now).startswith("Not it. You can try")
    assert not any("ever" in line.lower() for line in said)  # a wrong answer is told to nobody
    assert mod.from_viewer("twitch:7", "Fern", "solve", "better late than never", pid, now + 1) == \
        "You can try again in 19 seconds."
    mod.GAME.claim_solve("youtube:1", "Ann", "youtube", now + 2, s)
    assert mod.from_viewer("twitch:8", "Moss", "solve", "better late than never", pid, now + 3) == "Ann is solving right now."
    assert mod.from_viewer("twitch:8", "Moss", "letter", "T", pid, now + 3) == "Ann is solving right now."
    assert mod.extension_view(now + 3, 100.0)["solving"] == "Ann"
    mod.GAME.answer("youtube:1", "nope", now + 4, s)
    assert mod.from_viewer("twitch:8", "Moss", "solve", "Better Late Than Never", pid, now + 5) == \
        "You solved it: BETTER LATE THAN NEVER!"
    assert mod.GAME.state == "between" and any("Moss solved it" in line for line in said)
    assert mod.extension_view(now + 5, 100.0)["solver"] == "Moss"


def test_contestants_and_the_bonus_round_play_from_the_extension(plugin):
    mod, said, _paid = plugin
    s = {**mod.WheelPuzzleSource.defaults, "mode": "contestants", "rounds": 1, "seats": 2, "join_s": 30, "fair_start_s": 0}
    mod._STATE["settings"] = s
    mod.GAME.start([wp.Puzzle("Phrase", "BETTER LATE THAN NEVER"), wp.Puzzle("Place", "GARDEN PATH")], 0.0, s)
    assert mod.extension_view(1.0, 101.0)["state"] == "joining" and mod.extension_view(1.0, 101.0)["ends"] == 130
    assert mod.from_viewer("twitch:7", "Fern", "join", "", "", 1.0) == "You're in the draw for a seat!"
    assert mod.from_viewer("twitch:7", "Fern", "join", "", "", 2.0) == "You're already in."
    mod.GAME.join("youtube:1", "Ann", "youtube", s)
    mod.tick(s, 30.0)
    pid, mover = mod.GAME.puzzle_id, mod.GAME.mover
    other = "youtube:1" if mover == "twitch:7" else "twitch:7"
    view = mod.extension_view(31.0, 131.0)
    assert view["mover"] in ("Fern", "Ann") and view["spun"] is False and view["vowel"] == 250
    if mover != "twitch:7":
        assert mod.from_viewer("twitch:7", "Fern", "spin", "", pid, 31.0) == "It's Ann's turn."
        mod.GAME._pass_turn(31.0, s)
    assert mod.GAME.mover == "twitch:7"
    assert mod.from_viewer("twitch:7", "Fern", "spin", "", pid, 32.0) == "The wheel is spinning!"
    assert mod.GAME.state == "spinning"
    assert mod.from_viewer("twitch:7", "Fern", "solve", "better late than never", pid, 33.0).startswith("You solved it")
    mod.tick(s, mod.GAME.until)
    assert mod.GAME.state == "bonus_pick" and mod.GAME.bonus_player == "twitch:7"
    pid = mod.GAME.puzzle_id
    assert mod.from_viewer("twitch:9", "Pip", "pick", "GDPA", pid, 50.0) == "Only the Bonus Round player picks letters."
    assert mod.from_viewer("twitch:7", "Fern", "pick", "GDPR", pid, 50.0) == "Pick 3 new consonants and 1 new vowel."
    assert mod.from_viewer("twitch:7", "Fern", "pick", "GDPA", pid, 51.0).startswith("Your letters are in.")
    assert mod.from_viewer("twitch:7", "Fern", "solve", "garden bath", pid, 52.0) == "Not it. Keep trying!"
    assert mod.from_viewer("twitch:7", "Fern", "solve", "garden path", pid, 53.0) == "You solved it: GARDEN PATH!"
    assert other and mod.extension_view(54.0, 154.0)["bonus"] == "Fern"


def test_the_extension_hands_wheel_acts_to_the_plugin(plugin, monkeypatch):
    from sprigcast import extension_acts, extension_link

    game, _s, _now = _calling()
    mod, _settings, _said = _ext(plugin, game)
    seen = []
    monkeypatch.setattr(extension_acts, "_loaded", lambda kind: mod)
    monkeypatch.setattr(mod, "from_viewer", lambda *args: seen.append(args) or "ok")
    act = {"user": "7", "name": "Fern", "kind": "wheel", "do": "letter", "value": "T", "round": "ab1"}
    assert extension_acts._one(act, {"wheel_puzzle": {}}) == "ok"
    assert seen == [("twitch:7", "Fern", "letter", "T", "ab1")]
    assert extension_acts._one(act, {}) == "Lucky Leaf Wheel isn't on right now."
    assert "wheel_puzzle" in extension_link.KINDS and "wheel_puzzle" in extension_link.ACTS_KINDS
    assert extension_link.STORE_NAMES["wheel_puzzle"] == "Lucky Leaf Wheel"
