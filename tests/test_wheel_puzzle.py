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


# The plugin: chat, Leaves, controls, the picture -----------------------------------------------------------------

@pytest.fixture
def plugin(monkeypatch):
    pytest.importorskip("PySide6")
    from sprigcast.store import wheel_puzzle as mod

    said, paid = [], []
    monkeypatch.setattr(mod, "_say", lambda text, settings, places=None: said.append(text))
    monkeypatch.setattr(mod, "_reward", lambda key, name, leaves, settings: paid.append((key, leaves)) or leaves)
    mod.GAME.__init__(random.Random(5))
    mod._STATE.update(seen=None, version=-1, pack=None, pack_key=None, played=[])
    yield mod, said, paid
    mod.GAME.__init__()


def test_chat_plays_a_whole_game_and_gets_leaves(plugin):
    mod, said, paid = plugin
    s = {**mod.WheelPuzzleSource.defaults, "rounds": 1, "own_puzzles": "Thing | ALARM CLOCK", "only_own": True}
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


def test_the_pack_is_read_once_and_own_puzzles_come_first(plugin):
    mod, _said, _paid = plugin
    s = {**mod.WheelPuzzleSource.defaults, "own_puzzles": "Mine | SLOTH VILLAGE"}
    both = mod.pack(s)
    assert both[0].answer == "SLOTH VILLAGE" and len(both) > 1000 and mod.pack(s) is both
    assert len(mod.pack({**s, "only_own": True})) == 1


def test_every_setting_has_a_step_and_a_label(plugin):
    mod, _said, _paid = plugin
    cls = mod.WheelPuzzleSource
    stepped = [key for _title, keys in cls.steps for key in keys]
    assert sorted(stepped) == sorted(cls.defaults) and len(set(stepped)) == len(stepped)
    known = {"text_color", "card_color", "accent_color", "font"}
    assert not [k for k in cls.defaults if k not in cls.labels and k not in known]
    assert set(cls.step_tabs) == {title for title, _keys in cls.steps}


def test_the_card_paints_in_every_state(plugin):
    from PySide6.QtWidgets import QApplication

    _app = QApplication.instance() or QApplication([])
    mod, _said, _paid = plugin
    s = dict(mod.WheelPuzzleSource.defaults)
    assert mod.paint(mod.view(0.0), s, 0.5).width() == 640  # nothing on
    mod.start_game({**s, "own_puzzles": "Thing | ALARM CLOCK", "only_own": True, "rounds": 1}, 0.0)
    spinning = mod.view(1.0)
    assert spinning["state"] == "spinning" and spinning["wheel"] != mod.view(2.0)["wheel"]
    for state in ("calling", "solved"):
        image = mod.paint(mod._sample(state), s, 0.5)
        assert not image.isNull() and image.pixelColor(120, 200).alpha() > 0  # the wheel's art is there
    assert (mod._art_folder() / "wedges.webp").exists()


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
    s = {**mod.WheelPuzzleSource.defaults, "rounds": 1, "own_puzzles": "Thing | ALARM CLOCK", "only_own": True}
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

@pytest.mark.parametrize("title,ok", [
    ("a stitch in time saves nine", True), ("the early bird gets the worm", True), ("kick the bucket", True),
    ("pull someone's leg", False), ("mind one's own business", False), ("proverb", False), ("Appendix:English", False),
    ("go to hell", False), ("catch-22 situation", False), ("a rolling stone gathers no moss (proverb)", False),
    ("supercalifragilisticexpialidocious word", False), ("up to", False)])
def test_only_sayings_that_suit_the_board_and_a_family_stream_are_kept(title, ok):
    got = wp.saying_from(title, "Proverb")
    assert (got is not None) == ok, title
    if ok:
        assert got.source == "wiktionary" and got.answer == title.upper()


def test_the_streamers_blocked_words_keep_a_saying_out():
    assert wp.saying_from("kick the bucket", "Saying", frozenset({"bucket"})) is None


def _site(pages):
    calls = []

    def get(url):
        calls.append(url)
        return pages[len(calls) - 1] if len(calls) <= len(pages) else {"query": {"categorymembers": []}}

    return get, calls


def test_sayings_come_one_call_at_a_time_and_are_kept():
    kept = {}
    page1 = {"query": {"categorymembers": [{"title": "a stitch in time saves nine"}, {"title": "go to hell"},
                                           {"title": "haste makes waste"}]}, "continue": {"cmcontinue": "page|2"}}
    page2 = {"query": {"categorymembers": [{"title": "still waters run deep"}, {"title": "haste makes waste"}]}}
    get, calls = _site([page1, page2])
    stock = wp.Sayings("f", lambda p: {}, lambda p, d: kept.update(d), get)
    assert stock.step(100.0) and len(calls) == 1 and "English+proverbs" in calls[0] and "cmcontinue" not in calls[0]
    assert not stock.step(102.0)  # too soon: one call every 5 seconds at most
    assert stock.step(106.0) and "cmcontinue=page%7C2" in calls[1]
    assert kept["lists"]["English proverbs"] == ["A STITCH IN TIME SAVES NINE", "HASTE MAKES WASTE",
                                                 "STILL WATERS RUN DEEP"]
    assert stock.wanted(120.0) == ["English idioms"]  # the proverbs list ended: left alone for now
    again = wp.Sayings("f", lambda p: kept, lambda p, d: None, get)
    assert [p.answer for p in again.puzzles()][:1] == ["A STITCH IN TIME SAVES NINE"]
    assert again.puzzles()[0].category == "Proverb"


def test_a_failed_call_waits_and_the_game_still_has_puzzles(plugin):
    def down(url):
        raise OSError("offline")

    stock = wp.Sayings("f", get=down)
    assert stock.step(100.0) and stock.error == "offline" and stock.wanted(110.0) == ["English idioms"]
    assert "English proverbs" in stock.wanted(100.0 + 601)
    mod, _said, _paid = plugin
    assert len(mod.pack(dict(mod.WheelPuzzleSource.defaults))) > 1000


def test_wiktionary_sayings_join_the_pack_with_their_credit(plugin, monkeypatch):
    mod, _said, _paid = plugin
    stock = wp.Sayings("f")
    stock.lists["English proverbs"] = ["STILL WATERS RUN DEEP", "BETTER LATE THAN NEVER"]
    stock.version = 99
    monkeypatch.setattr(mod, "SAYINGS", stock)
    s = dict(mod.WheelPuzzleSource.defaults)
    both = mod.pack(s)
    theirs = [p for p in both if p.source == "wiktionary"]
    assert [p.answer for p in theirs] == ["STILL WATERS RUN DEEP"]  # one already in our pack isn't doubled
    assert not [p for p in mod.pack({**s, "online_sayings": False}) if p.source]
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
