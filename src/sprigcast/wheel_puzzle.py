"""The wheel puzzle game's rules: the wheel, the board, chat's letters and solves, the modes, and the scores.

Nothing here touches Qt, chat or the screen: the store plugin (store/wheel_puzzle.py) feeds it chat lines and the
clock, and paints what `Game` holds. Every rule is a plain method, so tests can play whole games.

Modes (setting "mode"):
- "everyone": Everyone Plays. The wheel spins on its own; then chat has Call Time to type one letter. The letter most
  of chat picked is played (a tie goes to the one picked first), and everyone who picked it scores the wedge's value
  for each time it shows. Vowels score nothing but cost nothing. Anyone can type !solve <the whole answer> at any
  time: the first right one wins the Solve Bonus and the round. A wrong solve has to wait Solve Wait.
  Solve Lock (on unless switched off): a bare !solve holds the puzzle for that viewer for Solve Lock seconds; the
  letter clock stands still, nobody else can solve or call, and only that viewer's next line counts, as the whole
  answer. Wrong, or too slow (3 times the wait), and the puzzle opens again.
- "contestants": three viewers who typed !join take turns: !spin, a letter, !buy <vowel>, !solve. Their round points
  only count once they solve (the round's winner banks them).
- "tossup": Toss-Up Race: no wheel. A letter turns every few seconds; the first right !solve wins.

Bonus Round (after the last puzzle, when it's on and somebody scored): the game's top scorer plays one more puzzle
alone. R S T L N E are turned over for free; they type three more consonants and a vowel in one message, then have a
few seconds to type the answer (as many tries as fit). A win pays Bonus Leaves. Nothing is lost on a miss.

Platform Teams (when it's on): Twitch, YouTube and Kick are teams. A team's score is the average of its scoring
players' points, so a small chat can beat a big one; every scoring player on the winning team gets Team Leaves.
And on top: Toss-Ups (a toss-up before each round) and Speed Final (the last round is a Speed Round: one spin sets a
value for every consonant, vowels are free, letters are called quickly).

Wedges are our own: values, Wilt (this round's points wilt away), Nap (the wheel naps: no letter this time), Free Pick
(a letter that can't go wrong) and Golden Acorn (a value, plus Leaves for everyone who called a right letter).
"""

from __future__ import annotations

import os
import random
import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

COLUMNS, ROWS = 15, 4
VOWELS = frozenset("AEIOU")
CONSONANTS = frozenset("BCDFGHJKLMNPQRSTVWXYZ")
COMMON = "RSTLNE"  # the six most-used letters in English text after the vowels (Bonus Round, step 4)

# One turn of the wheel lands on one of these. kind: value | wilt | nap | free | acorn
DEFAULT_WEDGES = ("wilt", 500, 300, 650, 400, 900, "acorn", 350, 600, 300, 700, 450,
                  "nap", 800, 300, 550, 400, 500, "wilt", 2500, 350, 600, "free", 450)
WEDGE_COUNT = 24
WEDGE_NAMES = {"wilt": "Wilt", "nap": "Nap", "free": "Free Pick", "acorn": "Golden Acorn"}
FREE_VALUE = 500  # what a consonant scores on Free Pick
ACORN_VALUE = 500  # what a consonant scores on the Golden Acorn (its Leaves come on top)

CALL_S_DEFAULT = 15  # how long chat has to call a letter
FAIR_START_S_DEFAULT = 3  # a wait after the wheel stops, so viewers further behind on the stream see it too
SPIN_S = 4.5  # the wheel turns this long
TURN_S = 2.4  # after a letter is called, its tiles turn over this long
BETWEEN_S_DEFAULT = 8  # the solved puzzle shows this long before the next round
SOLVE_WAIT_S_DEFAULT = 20  # after a wrong solve, that viewer waits this long
SOLVE_BONUS_DEFAULT = 1000
SOLVE_LOCK_S_DEFAULT = 15  # Solve Lock: the solver has this long to type the whole answer
SLOW_WAIT_TIMES = 3  # a solver who never answered waits this many times the usual wait
VOWEL_COST_DEFAULT = 250  # Contestants: buying a vowel
TOSSUP_VALUE_DEFAULT = 1000
TOSSUP_STEP_S = 2.5  # a toss-up turns a letter this often
SPEED_ADD = 1000  # Speed Round: the spin's value plus this, for every consonant
SPEED_CALL_S = 8
JOIN_S_DEFAULT = 30  # Contestants: time to !join
TURN_LIMIT_S_DEFAULT = 25  # Contestants: time for each move (long enough for stream delay)
LEAF_RATE_DEFAULT = 10  # game points for 1 Leaf
TOP_LEAVES_DEFAULT = (50, 25, 10)
ACORN_LEAVES_DEFAULT = 25
MOST_ROUNDS = 8
BONUS_PICK_S_DEFAULT = 25  # Bonus Round: time to type three consonants and a vowel
BONUS_SOLVE_S_DEFAULT = 15  # Bonus Round: time to type the answer
BONUS_LEAVES_DEFAULT = 100
TEAM_LEAVES_DEFAULT = 10
BONUS_STATES = ("bonus_pick", "bonus_solve")
STUCK_AFTER_DEFAULT = 2  # Stuck Helper: after this many quiet turns in a row, a free letter turns


# Words ----------------------------------------------------------------------------------------------------------

def plain(text: str) -> str:
    """Upper-case letters, digits and single spaces: accents dropped, & read as AND, other marks gone."""
    text = unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode()
    text = text.upper().replace("&", " AND ")
    return re.sub(r"\s+", " ", re.sub(r"[^A-Z0-9 ]", " ", text)).strip()


def letters_of(text: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", plain(text))


def is_solve(guess: str, answer: str) -> bool:
    """A solve counts when every letter is right, in order (spaces and marks don't matter)."""
    got = letters_of(guess)
    return bool(got) and got == letters_of(answer)


def letter_call(text: str) -> str:
    """A chat line that calls a letter: just that letter ("t", "T!", "letter t"), else ''."""
    t = plain(text)
    if t.startswith("LETTER "):
        t = t[7:].strip()
    return t if len(t) == 1 and t.isalpha() else ""


def lay_out(answer: str, columns: int = COLUMNS, rows: int = ROWS) -> list[str] | None:
    """The answer cut into board rows (words kept whole, each row centred later), or None when it can't fit."""
    words = answer.upper().split()
    if not words or any(len(w) > columns for w in words):
        return None
    lines: list[str] = []
    for word in words:
        if lines and len(lines[-1]) + 1 + len(word) <= columns:
            lines[-1] += " " + word
        else:
            lines.append(word)
    if len(lines) > rows:
        return None
    return lines


@dataclass
class Puzzle:
    category: str
    answer: str  # as shown: upper case, letters, digits, spaces and a few marks (' - & . ? ,)
    source: str = ""  # "wiktionary" for a saying fetched from there (the board credits it)

    @property
    def needs(self) -> frozenset[str]:
        return frozenset(c for c in self.answer if c.isalpha())

    def count(self, letter: str) -> int:
        return self.answer.count(letter)


SHOWN_MARKS = set("'-&.?,!:")


def clean_answer(text: str) -> str:
    text = unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode().upper()
    text = "".join(c for c in text if c.isalnum() or c == " " or c in SHOWN_MARKS)
    return re.sub(r"\s+", " ", text).strip()


def puzzles_from(text: str) -> list[Puzzle]:
    """Puzzles from a text pack: one per line, "Category | ANSWER". # starts a note. Ones that don't fit the board
    are left out."""
    out: list[Puzzle] = []
    seen: set[str] = set()
    for raw in str(text or "").splitlines():
        line = raw.split("#", 1)[0].strip()
        if "|" not in line:
            continue
        category, answer = (part.strip() for part in line.split("|", 1))
        answer = clean_answer(answer)
        if not category or len(letters_of(answer)) < 4 or lay_out(answer) is None or answer in seen:
            continue
        seen.add(answer)
        out.append(Puzzle(category[:24], answer))
    return out


# Players --------------------------------------------------------------------------------------------------------

@dataclass
class Player:
    key: str  # "twitch:1234"
    name: str
    platform: str
    score: int = 0  # banked game points
    round: int = 0  # this round's points, not banked yet
    acorns: int = 0  # Golden Acorn Leaves won (paid on top at the end)
    letters: int = 0  # right letters called
    solves: int = 0

    @property
    def total(self) -> int:
        return self.score + self.round


@dataclass
class Spin:
    index: int
    wedge: Any
    started: float
    turns: float  # how far the wheel turns, in whole turns plus the landing (for the look)

    @property
    def kind(self) -> str:
        return self.wedge if isinstance(self.wedge, str) else "value"

    @property
    def value(self) -> int:
        if self.kind == "value":
            return int(self.wedge)
        return {"free": FREE_VALUE, "acorn": ACORN_VALUE}.get(self.kind, 0)


def wedges_of(text: Any) -> tuple:
    """The streamer's wheel: a list or a comma-separated line of numbers and specials (wilt, nap, free, acorn)."""
    items = text if isinstance(text, (list, tuple)) else str(text or "").replace(";", ",").split(",")
    out: list[Any] = []
    for item in items:
        word = str(item).strip().lower().replace(" ", "")
        word = {"freepick": "free", "goldenacorn": "acorn", "bankrupt": "wilt", "loseaturn": "nap"}.get(word, word)
        if word in WEDGE_NAMES:
            out.append(word)
        elif word.isdigit() and 0 < int(word) <= 100000:
            out.append(int(word))
    if len(out) < 4 or not any(isinstance(w, int) for w in out):
        return DEFAULT_WEDGES
    return tuple(out[i % len(out)] for i in range(WEDGE_COUNT))  # the wheel always has 24 wedges: a short list repeats


def wedge_label(wedge: Any) -> str:
    return f"{wedge:,}" if isinstance(wedge, int) else WEDGE_NAMES.get(wedge, str(wedge)).upper()


def _num(settings: dict[str, Any], key: str, default: float, low: float, high: float) -> float:
    try:
        return max(low, min(high, float(settings.get(key, default))))
    except (TypeError, ValueError):
        return default


# The game -------------------------------------------------------------------------------------------------------

class Game:
    """One game: a few puzzle rounds. States:
    stopped | joining (Contestants) | spinning | calling | turning | tossup | between | over.
    Every rule returns a list of events (dicts with "kind") for chat, sounds and Leaves."""

    def __init__(self, rng: random.Random | None = None):
        self.rng = rng or random.Random()
        self.state = "stopped"
        self.version = 0
        self.held = False
        self.salt = os.urandom(2).hex()  # with serial: a name for each puzzle that says nothing about its answer
        self.serial = 0
        self.reset()

    def reset(self) -> None:
        self.players: dict[str, Player] = {}
        self.puzzles: list[Puzzle] = []
        self.round = 0
        self.puzzle: Puzzle | None = None
        self.kind = "spin"  # this round: spin | tossup | speed
        self.shown: set[str] = set()
        self.called: list[str] = []  # letters called this round, in order (used letters strip)
        self.spin: Spin | None = None
        self.votes: dict[str, tuple[str, float]] = {}  # key -> (letter, at)
        self.until = 0.0  # when this state ends
        self.opens_at = 0.0  # calling: letters count from then (Fair Start)
        self.turning: tuple[str, int, float] | None = None  # letter, count, started
        self.solver: str | None = None
        self.claim: tuple[str, str, str, float] | None = None  # Solve Lock: key, name, platform, until
        self.claim_seen = 0.0  # the clock was last held still for the claim then
        self.held_at = 0.0
        self.wrong_until: dict[str, float] = {}
        self.locked: set[str] = set()  # toss-up: wrong solvers sit this one out
        self.contestants: list[str] = []
        self.joined: list[str] = []
        self.turn = 0
        self.results: list[dict] | None = None
        self.cues: list[tuple[int, str]] = []  # (seq, sound name) for the sound mixer
        self.cue_seq = 0
        self.wheel_at = 0.0  # the wheel's resting angle, in turns (0..1, wedge 0 under the pointer at 0)
        self.held_left = 0.0
        self.last_letter: tuple[str, int] | None = None
        self.mode = "everyone"
        self.speed_value = 0
        self.bonus_puzzle: Puzzle | None = None
        self.bonus_player: str | None = None  # who plays the Bonus Round (set once it starts)
        self.bonus_won = False
        self.bonus_picks: tuple[str, ...] = ()
        self.opener: Puzzle | None = None  # the Opening Toss-Up's puzzle, until it is played
        self.opening = False  # the puzzle up now is the Opening Toss-Up (it isn't one of the game's rounds)
        self.quiet = 0  # Stuck Helper: turns in a row in which nobody called a letter
        self.helped = False  # the last letter played was the helper's

    @property
    def puzzle_id(self) -> str:
        """This puzzle's name for the Twitch extension: an act made for an earlier puzzle is told so."""
        return f"{self.salt}{self.serial}"

    def changed(self) -> None:
        self.version += 1

    def cue(self, name: str) -> None:
        self.cue_seq += 1
        self.cues = (self.cues + [(self.cue_seq, name)])[-12:]

    # players

    def player(self, key: str, name: str, platform: str) -> Player:
        p = self.players.get(key)
        if p is None:
            p = self.players[key] = Player(key, name, platform)
        elif name:
            p.name = name
        return p

    def ranked(self) -> list[Player]:
        return sorted(self.players.values(), key=lambda p: (-p.total, p.name.lower()))

    @property
    def mover(self) -> str | None:
        """Contestants: whose turn it is."""
        if self.mode != "contestants" or not self.contestants:
            return None
        return self.contestants[self.turn % len(self.contestants)]

    # starting and ending

    def start(self, puzzles: list[Puzzle], now: float, settings: dict[str, Any],
              opener: Puzzle | None = None) -> list[dict]:
        """A new game. `opener`: a puzzle for the Opening Toss-Up, played by everyone before the first round (not in
        a Toss-Up Race, which is toss-ups already)."""
        rounds = int(_num(settings, "rounds", 3, 1, MOST_ROUNDS))
        if not puzzles:
            return []
        self.reset()
        self.mode = str(settings.get("mode") or "everyone")
        if self.mode not in ("everyone", "contestants", "tossup"):
            self.mode = "everyone"
        self.puzzles = list(puzzles[:rounds])
        if settings.get("bonus_round", True) and len(puzzles) > rounds:
            self.bonus_puzzle = puzzles[rounds]
        self.opener = opener if self.mode != "tossup" else None
        self.held = False
        self.cue("start")
        events = [{"kind": "start", "mode": self.mode, "rounds": len(self.puzzles)}]
        if self.mode == "contestants":
            self.state = "joining"
            self.until = now + _num(settings, "join_s", JOIN_S_DEFAULT, 5, 300)
            self.changed()
            return events
        return events + self._next_round(now, settings)

    def _round_kind(self, settings: dict[str, Any]) -> str:
        if self.mode == "tossup":
            return "tossup"
        last = self.round == len(self.puzzles)
        if last and settings.get("speed_final", True) and len(self.puzzles) > 1:
            return "speed"
        return "spin"

    def _next_round(self, now: float, settings: dict[str, Any], tossup_first: bool | None = None) -> list[dict]:
        if self.round >= len(self.puzzles):
            return self._start_bonus(now, settings) if self._bonus_due() else self.finish(now)
        if self.round == 0 and self.opener is not None:
            return self._start_opener(now, settings)
        self.opening = False
        self.quiet = 0
        self.round += 1
        self.serial += 1
        self.puzzle = self.puzzles[self.round - 1]
        self.shown, self.called, self.votes, self.wrong_until, self.locked = set(), [], {}, {}, set()
        self.solver, self.turning, self.spin, self.last_letter = None, None, None, None
        for p in self.players.values():
            p.round = 0
        self.kind = self._round_kind(settings)
        events: list[dict] = [{"kind": "round", "round": self.round, "of": len(self.puzzles),
                               "category": self.puzzle.category, "type": self.kind}]
        if self.kind == "tossup":
            self.state = "tossup"
            self.until = now + TOSSUP_STEP_S + _num(settings, "fair_start_s", FAIR_START_S_DEFAULT, 0, 15)
        elif self.kind == "speed":
            events += self.spin_now(now, settings, by="")
        elif self.mode == "contestants":
            self.state = "calling"  # waits for the mover's !spin
            self.spin = None
            self.until = now + _num(settings, "turn_s", TURN_LIMIT_S_DEFAULT, 8, 120)
        else:
            events += self.spin_now(now, settings, by="")
        self.changed()
        return events

    def _start_opener(self, now: float, settings: dict[str, Any]) -> list[dict]:
        """The Opening Toss-Up: before the first spin, letters turn one by one and anyone in chat may solve, for the
        Toss-Up Prize. It warms chat up and gives everyone a first score; with Contestants, a contestant who solves
        it takes the first turn."""
        self.puzzle, self.opener = self.opener, None
        self.opening = True
        self.serial += 1
        self.shown, self.called, self.votes, self.wrong_until, self.locked = set(), [], {}, {}, set()
        self.solver, self.turning, self.spin, self.last_letter = None, None, None, None
        self.kind = "tossup"
        self.state = "tossup"
        self.until = now + TOSSUP_STEP_S + _num(settings, "fair_start_s", FAIR_START_S_DEFAULT, 0, 15)
        self.changed()
        assert self.puzzle is not None
        return [{"kind": "round", "round": 0, "of": len(self.puzzles), "category": self.puzzle.category,
                 "type": "tossup", "opener": True}]

    # the Bonus Round

    def _bonus_due(self) -> bool:
        ranked = self.ranked()
        return self.bonus_puzzle is not None and self.bonus_player is None and bool(ranked) and ranked[0].total > 0

    def _start_bonus(self, now: float, settings: dict[str, Any]) -> list[dict]:
        assert self.bonus_puzzle is not None
        for p in self.players.values():  # the last puzzle's points count before the top scorer is named
            if self.mode != "contestants":
                p.score += p.round
            p.round = 0
        player = self.ranked()[0]
        self.serial += 1
        self.bonus_player, self.puzzle, self.kind = player.key, self.bonus_puzzle, "bonus"
        self.shown, self.called = set(COMMON) & set(self.puzzle.needs), list(COMMON)
        self.votes, self.spin, self.turning, self.solver, self.last_letter, self.claim = {}, None, None, None, None, None
        self.state = "bonus_pick"
        self.until = now + _num(settings, "fair_start_s", FAIR_START_S_DEFAULT, 0, 15) + _num(
            settings, "bonus_pick_s", BONUS_PICK_S_DEFAULT, 10, 120)
        self.cue("start")
        self.changed()
        return [{"kind": "bonus", "name": player.name, "platform": player.platform,
                 "category": self.puzzle.category}]

    def bonus_letters(self, key: str, text: str, now: float, settings: dict[str, Any]) -> list[dict]:
        """The bonus player's three consonants and a vowel, in one line ("C D M A", "cdma", "c, d, m, a")."""
        if self.state != "bonus_pick" or key != self.bonus_player or self.held or self.puzzle is None:
            return []
        if not all(ch.isalpha() or ch in " ,.-/&+" for ch in text) or len(text) > 30:
            return []  # ordinary chat, not a pick
        picked = [ch for ch in plain(text) if ch.isalpha()]
        if len(picked) != 4:
            return []
        fresh = [ch for ch in dict.fromkeys(picked) if ch not in self.called]
        if len(fresh) != 4 or sum(ch in VOWELS for ch in fresh) != 1:
            return [{"kind": "bonus_bad", "name": self.players[key].name}]
        return self._bonus_solve(now, settings, tuple(fresh))

    def _bonus_solve(self, now: float, settings: dict[str, Any], picks: tuple[str, ...]) -> list[dict]:
        assert self.puzzle is not None and self.bonus_player is not None
        self.bonus_picks = picks
        self.called += list(picks)
        self.shown |= set(picks) & set(self.puzzle.needs)
        name = self.players[self.bonus_player].name
        if not self.letters_left():  # every letter is out: that is a win
            return self._bonus_over(now, settings, True)
        secs = _num(settings, "bonus_solve_s", BONUS_SOLVE_S_DEFAULT, 5, 60)
        self.state, self.until = "bonus_solve", now + secs
        self.cue("ding" if set(picks) & set(self.puzzle.needs) else "buzz")
        self.changed()
        return [{"kind": "bonus_letters", "name": name, "letters": picks, "secs": int(secs)}]

    def bonus_guess(self, key: str, text: str, now: float, settings: dict[str, Any]) -> list[dict]:
        """The bonus player's try at the answer: a right one wins; a wrong one costs nothing but time."""
        if self.state != "bonus_solve" or key != self.bonus_player or self.held or self.puzzle is None:
            return []
        return self._bonus_over(now, settings, True) if is_solve(text, self.puzzle.answer) else []

    def _bonus_over(self, now: float, settings: dict[str, Any], won: bool) -> list[dict]:
        assert self.puzzle is not None and self.bonus_player is not None
        player = self.players[self.bonus_player]
        self.bonus_won = won
        self.shown = set(self.puzzle.needs)
        self.solver = player.key if won else None
        if won:
            player.solves += 1
        self.state = "between"
        self.until = now + _num(settings, "between_s", BETWEEN_S_DEFAULT, 3, 60)
        self.cue("solve" if won else "buzz")
        self.changed()
        return [{"kind": "bonus_won" if won else "bonus_lost", "name": player.name, "platform": player.platform,
                 "answer": self.puzzle.answer}]

    # Platform Teams

    def teams(self) -> list[tuple[str, int, int]]:
        """Each platform with a scoring player: (platform, the average of its scoring players' points, how many),
        best first. An average, so a small chat can beat a big one."""
        totals: dict[str, list[int]] = {}
        for p in self.players.values():
            if p.total > 0:
                totals.setdefault(p.platform, []).append(p.total)
        rows = [(platform, round(sum(scores) / len(scores)), len(scores)) for platform, scores in totals.items()]
        return sorted(rows, key=lambda row: (-row[1], row[0]))

    def finish(self, now: float) -> list[dict]:
        for p in self.players.values():  # Everyone Plays: an unsolved round's points still bank
            if self.mode != "contestants":
                p.score += p.round
            p.round = 0
        self.state = "over"
        self.claim = None
        self.results = [{"key": p.key, "name": p.name, "platform": p.platform, "score": p.score, "acorns": p.acorns,
                         "solves": p.solves, "bonus": self.bonus_won and p.key == self.bonus_player}
                        for p in self.ranked() if p.score > 0 or p.acorns or p.solves]
        self.cue("over")
        self.changed()
        return [{"kind": "over", "results": self.results}]

    def stop(self) -> None:
        self.state = "stopped"
        self.held = False
        self.changed()

    # the wheel

    def spin_now(self, now: float, settings: dict[str, Any], by: str = "") -> list[dict]:
        wedges = wedges_of(settings.get("wedges") or DEFAULT_WEDGES)
        if self.kind == "speed":  # a Speed Round's one spin only lands on a value
            choices = [i for i, w in enumerate(wedges) if isinstance(w, int) and w < 2000] or \
                      [i for i, w in enumerate(wedges) if isinstance(w, int)]
        else:
            choices = list(range(len(wedges)))
        index = self.rng.choice(choices)
        # it turns 3 to 5 times and stops somewhere inside the wedge (not on a peg)
        land = (index + 0.15 + 0.7 * self.rng.random()) / len(wedges)
        turns = 3 + self.rng.randint(0, 2) + ((land - self.wheel_at) % 1.0)
        self.spin = Spin(index, wedges[index], now, turns)
        self.state = "spinning"
        self.until = now + SPIN_S
        self.votes = {}
        self.cue("spin")
        self.changed()
        return [{"kind": "spin", "by": by, "wedge": wedges[index]}]

    def landed(self, now: float, settings: dict[str, Any]) -> list[dict]:
        """The wheel has stopped: what its wedge does."""
        spin = self.spin
        assert spin is not None
        self.wheel_at = (self.wheel_at + spin.turns) % 1.0
        events: list[dict] = [{"kind": "landed", "wedge": spin.wedge, "label": wedge_label(spin.wedge)}]
        if spin.kind == "wilt":
            self.cue("wilt")
            if self.mode == "contestants":
                mover = self.players.get(self.mover or "")
                if mover:
                    mover.round = 0
                events += self._pass_turn(now, settings, why="wilt")
            else:
                lost = sum(p.round for p in self.players.values())
                for p in self.players.values():
                    p.round = 0
                events.append({"kind": "wilt", "lost": lost})
                events += self._again(now, settings)
            return events
        if spin.kind == "nap":
            self.cue("nap")
            events.append({"kind": "nap"})
            events += self._pass_turn(now, settings, why="nap") if self.mode == "contestants" \
                else self._again(now, settings)
            return events
        if self.kind == "speed":
            self.speed_value = spin.value + SPEED_ADD
        self.state = "calling"
        fair = _num(settings, "fair_start_s", FAIR_START_S_DEFAULT, 0, 15)
        call = SPEED_CALL_S if self.kind == "speed" else _num(
            settings, "turn_s" if self.mode == "contestants" else "call_s",
            TURN_LIMIT_S_DEFAULT if self.mode == "contestants" else CALL_S_DEFAULT, 5, 120)
        self.opens_at = now + fair
        self.until = self.opens_at + call
        self.votes = {}
        self.changed()
        return events

    def _again(self, now: float, settings: dict[str, Any]) -> list[dict]:
        """Everyone Plays: spin again after a short pause (it shows the wedge first)."""
        self.state = "turning"
        self.last_letter = None  # the panel shows the wedge, not the letter before it
        self.turning = ("", 0, now)
        self.until = now + TURN_S
        self.changed()
        return []

    def _pass_turn(self, now: float, settings: dict[str, Any], why: str = "") -> list[dict]:
        if self.mode != "contestants" or not self.contestants:
            return self._again(now, settings)
        self.turn += 1
        self.spin = None
        self.state = "calling"
        self.opens_at = now
        self.until = now + _num(settings, "turn_s", TURN_LIMIT_S_DEFAULT, 8, 120)
        self.changed()
        mover = self.players.get(self.mover or "")
        return [{"kind": "turn", "name": mover.name if mover else "", "why": why}]

    # letters

    def letters_left(self, vowels: bool | None = None) -> set[str]:
        if self.puzzle is None:
            return set()
        left = set(self.puzzle.needs) - self.shown
        if vowels is True:
            return left & VOWELS
        if vowels is False:
            return left - VOWELS
        return left

    def can_call(self, letter: str) -> bool:
        if letter in self.called:
            return False
        if letter in VOWELS:
            return True
        return bool(self.letters_left(vowels=False)) or letter not in CONSONANTS  # no consonants left: vowels only

    def vote(self, key: str, name: str, platform: str, letter: str, now: float) -> bool:
        """Everyone Plays / Speed Round: a viewer's letter for this call (their first counts)."""
        if self.state != "calling" or now < self.opens_at or self.held or key in self.votes or self.claim:
            return False
        if self.mode == "contestants" and self.kind != "speed":
            return False
        letter = letter.upper()
        if not self.can_call(letter):
            return False
        if self.kind == "speed" or self.kind == "spin":
            self.player(key, name, platform)
            self.votes[key] = (letter, now)
            self.changed()
            return True
        return False

    def tally(self) -> list[tuple[str, int]]:
        counts: dict[str, list] = {}
        for letter, at in self.votes.values():
            entry = counts.setdefault(letter, [0, at])
            entry[0] += 1
            entry[1] = min(entry[1], at)
        return [(k, v[0]) for k, v in sorted(counts.items(), key=lambda kv: (-kv[1][0], kv[1][1]))]

    def _turn_over(self, letter: str, now: float, scorers: Iterable[str], value: int, settings: dict[str, Any],
                   by: str = "") -> list[dict]:
        """A letter is played: its tiles turn and the callers score."""
        assert self.puzzle is not None
        self.helped = by == "helper"  # the card says this letter was a free one
        if not self.helped:
            self.quiet = 0  # somebody called a letter: chat isn't stuck
        self.called.append(letter)
        count = self.puzzle.count(letter)
        self.last_letter = (letter, count)
        gave: dict[str, int] = {}
        acorn = self.spin is not None and self.spin.kind == "acorn" and count > 0
        acorn_leaves = int(_num(settings, "acorn_leaves", ACORN_LEAVES_DEFAULT, 0, 10000))
        for key in scorers:
            p = self.players.get(key)
            if p is None:
                continue
            if count and letter not in VOWELS:
                p.round += value * count
                gave[key] = value * count
            if count:
                p.letters += 1
            if acorn and acorn_leaves:
                p.acorns += acorn_leaves
        if count:
            self.shown.add(letter)
            self.cue("ding")
        else:
            self.cue("buzz")
        self.state = "turning"
        self.turning = (letter, count, now)
        self.until = now + (TURN_S if count else TURN_S * 0.6)
        self.changed()
        return [{"kind": "letter", "letter": letter, "count": count, "by": by, "gave": gave,
                 "acorn": acorn_leaves if acorn else 0}]

    def close_call(self, now: float, settings: dict[str, Any]) -> list[dict]:
        """Everyone Plays: the call window ends; chat's letter is played (or the wheel spins again)."""
        tally = self.tally()
        if not tally:
            helped = self._help(now, settings)
            if helped:
                return helped
            self.cue("buzz")
            ev = [{"kind": "no_letter"}]
            if self.kind == "speed":
                return ev + self._speed_turn(now, settings)
            return ev + self._again(now, settings)
        letter = tally[0][0]
        voters = [k for k, (l, _at) in self.votes.items() if l == letter]
        value = self.speed_value if self.kind == "speed" else (self.spin.value if self.spin else 0)
        return self._turn_over(letter, now, voters, value, settings, by=f"{len(voters)} in chat")

    def _help(self, now: float, settings: dict[str, Any], least: int = 0) -> list[dict]:
        """Stuck Helper: a turn went by with no letter called. After a few of those in a row a free letter turns by
        itself (the one that fills the most tiles, consonants first), so a quiet chat never leaves a puzzle
        standing. Nobody scores for it. `least`: with Contestants, never before each of them has let a turn go by."""
        self.quiet += 1
        after = max(least, int(_num(settings, "stuck_after", STUCK_AFTER_DEFAULT, 1, 10)))
        if not settings.get("stuck_help", True) or self.quiet < after or self.puzzle is None:
            return []
        left = self.letters_left(vowels=False) or self.letters_left()
        if not left:
            return []
        letter = min(left, key=lambda ch: (-self.puzzle.count(ch), ch))
        self.quiet = 0
        events = self._turn_over(letter, now, (), 0, settings, by="helper")
        events[0]["helped"] = True
        return events

    def _speed_turn(self, now: float, settings: dict[str, Any]) -> list[dict]:
        if self.puzzle is not None and not self.letters_left():
            return self._unsolved(now, settings)
        self.state = "calling"
        self.opens_at = now
        self.until = now + SPEED_CALL_S
        self.votes = {}
        self.changed()
        return []

    # contestants

    def join(self, key: str, name: str, platform: str, settings: dict[str, Any]) -> bool:
        if self.state != "joining" or key in self.joined:
            return False
        self.player(key, name, platform)
        self.joined.append(key)
        self.changed()
        return True

    def seat(self, now: float, settings: dict[str, Any]) -> list[dict]:
        """Contestants: joining is over; up to three get a seat (first come, or drawn)."""
        seats = int(_num(settings, "seats", 3, 1, 6))
        pool = list(self.joined)
        if str(settings.get("seat_by") or "draw") == "draw":
            self.rng.shuffle(pool)
        self.contestants = pool[:seats]
        if not self.contestants:
            self.state = "over"
            self.results = []
            self.changed()
            return [{"kind": "no_players"}]
        self.turn = 0
        names = [self.players[k].name for k in self.contestants]
        return [{"kind": "seated", "names": names}] + self._next_round(now, settings)

    def move(self, key: str, what: str, arg: str, now: float, settings: dict[str, Any]) -> list[dict] | None:
        """Contestants: the mover's !spin, letter, !buy <vowel> or !solve. None when it isn't theirs to make."""
        if self.mode != "contestants" or self.kind == "speed" or key != self.mover or self.held or self.claim:
            return None
        if self.state == "calling" and self.spin is None:
            if what == "spin":
                return self.spin_now(now, settings, by=self.players[key].name)
            if what == "buy":
                return self._buy(key, arg, now, settings)
            if what == "solve":
                return self.solve(key, self.players[key].name, self.players[key].platform, arg, now, settings)
            return None
        if self.state == "calling" and self.spin is not None and what == "letter":
            letter = arg.upper()
            if letter in VOWELS or not self.can_call(letter):
                return [{"kind": "bad_letter", "letter": letter}]
            value = self.spin.value
            return self._turn_over(letter, now, [key], value, settings, by=self.players[key].name)
        if self.state == "calling" and self.spin is not None and what == "solve":
            return self.solve(key, self.players[key].name, self.players[key].platform, arg, now, settings)
        return None

    def _buy(self, key: str, letter: str, now: float, settings: dict[str, Any]) -> list[dict]:
        letter = letter.upper()
        p = self.players[key]
        cost = int(_num(settings, "vowel_cost", VOWEL_COST_DEFAULT, 0, 10000))
        if letter not in VOWELS or letter in self.called:
            return [{"kind": "bad_letter", "letter": letter}]
        if p.round < cost:
            return [{"kind": "cant_buy", "cost": cost}]
        p.round -= cost
        self.spin = None
        return self._turn_over(letter, now, [key], 0, settings, by=p.name)

    # solving

    def _may_solve(self, key: str, now: float) -> bool:
        if self.puzzle is None or self.state not in ("spinning", "calling", "turning", "tossup") or self.held:
            return False
        if self.mode == "contestants" and self.kind == "spin" and key != self.mover:
            return False
        return key not in self.locked and self.wrong_until.get(key, 0) <= now

    def claim_solve(self, key: str, name: str, platform: str, now: float, settings: dict[str, Any]) -> list[dict]:
        """Solve Lock: a bare !solve holds the puzzle for this viewer; only their next line counts (answer())."""
        if self.claim is not None or not self._may_solve(key, now):
            return []
        secs = _num(settings, "solve_lock_s", SOLVE_LOCK_S_DEFAULT, 5, 60)
        self.claim, self.claim_seen = (key, name, platform, now + secs), now
        self.cue("tick")
        self.changed()
        return [{"kind": "claim", "name": name, "secs": int(secs)}]

    def _hold(self, now: float) -> None:
        """While a viewer is solving, the clock for letters stands still (a spinning wheel still comes to rest)."""
        passed, self.claim_seen = max(0.0, now - self.claim_seen), now
        if self.state in ("calling", "tossup") and self.until != float("inf"):
            self.until += passed
            self.opens_at += passed

    def answer(self, key: str, text: str, now: float, settings: dict[str, Any]) -> list[dict]:
        """The solver's line while the puzzle is held for them: right wins, wrong opens the puzzle again."""
        if self.claim is None or self.claim[0] != key or self.held:
            return []
        _key, name, platform, _until = self.claim
        self._hold(now)
        self.claim = None
        return self.solve(key, name, platform, text, now, settings, claimed=True)

    def _claim_over(self, now: float, settings: dict[str, Any]) -> list[dict]:
        key, name, platform, _until = self.claim  # type: ignore[misc]
        self.claim = None
        return self.solve(key, name, platform, "", now, settings, claimed=True, slow=True)

    def solve(self, key: str, name: str, platform: str, guess: str, now: float,
              settings: dict[str, Any], claimed: bool = False, slow: bool = False) -> list[dict]:
        if self.claim is not None:  # the puzzle is held: only the solver's line counts
            return self.answer(key, guess, now, settings) if self.claim[0] == key and guess.strip() else []
        if not self._may_solve(key, now):
            return []
        assert self.puzzle is not None
        if not is_solve(guess, self.puzzle.answer):
            told = {"kind": "wrong_solve", "name": name, "quiet": not claimed, "slow": slow}
            if self.kind == "tossup":
                self.locked.add(key)
            elif self.mode == "contestants" and self.kind == "spin":
                self.cue("buzz")
                return [{**told, "quiet": False}] + self._pass_turn(now, settings, why="solve")
            else:
                self.wrong_until[key] = now + _num(settings, "solve_wait_s", SOLVE_WAIT_S_DEFAULT, 0, 300) * (
                    SLOW_WAIT_TIMES if slow else 1)
            if claimed:
                self.cue("buzz")
                self.changed()
            return [told]
        p = self.player(key, name, platform)
        bonus = int(_num(settings, "tossup_value" if self.kind == "tossup" else "solve_bonus",
                         TOSSUP_VALUE_DEFAULT if self.kind == "tossup" else SOLVE_BONUS_DEFAULT, 0, 100000))
        p.round += bonus
        p.solves += 1
        self.solver = key
        if self.opening and key in self.contestants:  # the Opening Toss-Up's winner takes the first turn
            self.turn = self.contestants.index(key)
        if self.mode == "contestants":  # only the solver banks the round
            for other in self.players.values():
                if other is not p:
                    other.round = 0
        for other in self.players.values():
            other.score += other.round
            other.round = 0
        self.shown = set(self.puzzle.needs)
        self.state = "between"
        self.until = now + _num(settings, "between_s", BETWEEN_S_DEFAULT, 3, 60)
        self.cue("solve")
        self.changed()
        return [{"kind": "solved", "name": p.name, "platform": p.platform, "answer": self.puzzle.answer,
                 "bonus": bonus, "round": self.round}]

    def _unsolved(self, now: float, settings: dict[str, Any]) -> list[dict]:
        assert self.puzzle is not None
        for p in self.players.values():
            if self.mode != "contestants":
                p.score += p.round
            p.round = 0
        self.shown = set(self.puzzle.needs)
        self.solver = None
        self.claim = None
        self.state = "between"
        self.until = now + _num(settings, "between_s", BETWEEN_S_DEFAULT, 3, 60)
        self.cue("buzz")
        self.changed()
        return [{"kind": "unsolved", "answer": self.puzzle.answer, "round": self.round}]

    # the clock

    def tick(self, now: float, settings: dict[str, Any]) -> list[dict]:
        if self.held or self.state in ("stopped", "over"):
            return []
        if self.claim is not None:
            self._hold(now)
            if now >= self.claim[3]:
                return self._claim_over(now, settings)
            if self.state != "spinning":
                return []
        if now < self.until:
            return []
        if self.state == "joining":
            return self.seat(now, settings)
        if self.state == "spinning":
            return self.landed(now, settings)
        if self.state == "calling":
            if self.mode == "contestants" and self.kind != "speed":
                helped = self._help(now, settings, least=len(self.contestants))
                if helped:  # every contestant let a turn go by: the helper turns a letter, and the turn stays
                    return [{"kind": "too_slow"}] + helped
                self.cue("buzz")
                return [{"kind": "too_slow"}] + self._pass_turn(now, settings, why="time")
            return self.close_call(now, settings)
        if self.state == "turning":
            return self._after_turn(now, settings)
        if self.state == "tossup":
            return self._tossup_step(now, settings)
        if self.state == "between":
            return self._next_round(now, settings)
        if self.state == "bonus_pick":  # no letters came: on to the answer with the free six
            return self._bonus_solve(now, settings, ())
        if self.state == "bonus_solve":
            return self._bonus_over(now, settings, False)
        return []

    def _after_turn(self, now: float, settings: dict[str, Any]) -> list[dict]:
        letter, count, _at = self.turning or ("", 0, now)
        self.turning = None
        if self.puzzle is not None and not self.letters_left():
            return self._unsolved(now, settings)
        if self.kind == "speed":
            return self._speed_turn(now, settings)
        if self.mode == "contestants":
            if letter and count:  # a right letter: the same contestant goes on (spin, buy or solve)
                self.state = "calling"
                self.spin = None
                self.until = now + _num(settings, "turn_s", TURN_LIMIT_S_DEFAULT, 8, 120)
                self.changed()
                return []
            return self._pass_turn(now, settings, why="miss" if letter else "")
        if settings.get("auto_spin", True):
            return self.spin_now(now, settings)
        self.state = "calling"  # waits for the streamer's (or a mod's) spin
        self.spin = None
        self.until = float("inf")
        self.changed()
        return []

    def _tossup_step(self, now: float, settings: dict[str, Any]) -> list[dict]:
        left = sorted(self.letters_left())
        if not left:
            return self._unsolved(now, settings)
        letter = self.rng.choice(left)
        self.shown.add(letter)
        self.called.append(letter)
        self.cue("tick")
        if not self.letters_left():
            return self._unsolved(now, settings)
        self.until = now + TOSSUP_STEP_S
        self.changed()
        return [{"kind": "tossup_letter", "letter": letter}]

    # host controls

    def pause(self, now: float) -> None:
        if self.held or self.state in ("stopped", "over"):
            return
        self.held = True
        self.held_at = now
        self.held_left = max(0.0, self.until - now) if self.until != float("inf") else float("inf")
        self.changed()

    def resume(self, now: float) -> None:
        if not self.held:
            return
        self.held = False
        if self.claim is not None:  # the solver's time stood still too
            key, name, platform, until = self.claim
            self.claim, self.claim_seen = (key, name, platform, until + max(0.0, now - self.held_at)), now
        shift = self.held_left
        self.until = now + shift if shift != float("inf") else float("inf")
        if self.state == "calling":
            self.opens_at = min(self.opens_at, now)
        self.changed()

    def skip(self, now: float, settings: dict[str, Any]) -> list[dict]:
        """Drop this puzzle (points from it still count in Everyone Plays) and go to the next."""
        if self.puzzle is None or self.state in ("stopped", "over", "joining", "between"):
            return []
        if self.state in BONUS_STATES:
            return self._bonus_over(now, settings, False)
        return self._unsolved(now, settings)

    def spin_by_host(self, now: float, settings: dict[str, Any]) -> list[dict]:
        if self.claim is not None:
            return []
        if self.state == "calling" and self.spin is None and self.kind == "spin" and self.mode != "contestants":
            return self.spin_now(now, settings, by="host")
        if self.mode == "contestants" and self.state == "calling" and self.spin is None and self.mover:
            return self.spin_now(now, settings, by=self.players[self.mover].name)
        return []

    def call_now(self, now: float, settings: dict[str, Any]) -> list[dict]:
        """Close the letter call early (Everyone Plays)."""
        if self.state == "calling" and self.spin is not None and self.mode != "contestants" and not self.claim:
            return self.close_call(now, settings)
        return []

    # what the board shows

    def board(self) -> list[str]:
        """The board's 4 rows of 15: '#' = no tile, '_' = a hidden letter, else the shown character."""
        rows = ["#" * COLUMNS] * ROWS
        if self.puzzle is None:
            return rows
        lines = lay_out(self.puzzle.answer) or []
        top = (ROWS - len(lines)) // 2 if len(lines) < 3 else 0
        out = list(rows)
        for i, line in enumerate(lines):
            start = (COLUMNS - len(line)) // 2
            cells = []
            for ch in line:
                if ch == " ":
                    cells.append("#")
                elif ch.isalpha() and ch not in self.shown:
                    cells.append("_")
                else:
                    cells.append(ch)
            out[top + i] = "#" * start + "".join(cells) + "#" * (COLUMNS - start - len(line))
        return out


def leaves_for(results: list[dict], rate: int, top: tuple[int, ...], bonus: int = 0, team: str = "",
               team_leaves: int = 0) -> list[tuple[dict, int]]:
    """Each player's Leaves: 1 for every `rate` game points, a bonus for the top places (only with points), plus
    Golden Acorn Leaves, Bonus Leaves for a won Bonus Round, and Team Leaves for scoring players of the winning
    platform. Never below 0."""
    out = []
    for i, row in enumerate(results):
        leaves = max(0, int(row.get("score", 0)) // max(1, rate))
        if i < len(top) and row.get("score", 0) > 0:
            leaves += top[i]
        leaves += int(row.get("acorns") or 0)
        if row.get("bonus"):
            leaves += max(0, bonus)
        if team and row.get("platform") == team and row.get("score", 0) > 0:
            leaves += max(0, team_leaves)
        if leaves > 0:
            out.append((row, leaves))
    return out


def pick_puzzles(pack: list[Puzzle], count: int, rng: random.Random, played: set[str] | None = None) -> list[Puzzle]:
    """`count` puzzles from different categories where it can, skipping ones played lately."""
    played = played or set()
    fresh = [p for p in pack if p.answer not in played] or list(pack)
    rng.shuffle(fresh)
    out: list[Puzzle] = []
    cats: set[str] = set()
    for p in fresh:
        if p.category not in cats:
            out.append(p)
            cats.add(p.category)
        if len(out) == count:
            return out
    for p in fresh:
        if p not in out:
            out.append(p)
        if len(out) == count:
            break
    return out


# Real sayings: store/assets/wheel_puzzle/sayings.txt holds proverbs whose wording comes from Wiktionary (CC BY-SA
# 4.0; made and read through by tools/wheel_puzzle/sayings.py). The card credits it while one of them is up.
WIKTIONARY_CREDIT = "Saying from Wiktionary · CC BY-SA 4.0"


def sayings_from(text: str, blocked: frozenset[str] = frozenset()) -> list[Puzzle]:
    """The sayings file as puzzles, without any that hold one of the streamer's blocked words."""
    blocked = frozenset(word.upper() for word in blocked)
    return [Puzzle(p.category, p.answer, "wiktionary") for p in puzzles_from(text)
            if not blocked & set(plain(p.answer).split())]
