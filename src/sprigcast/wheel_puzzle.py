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
And on top: Toss-Ups (a toss-up before each round) and Speed Final (the last round is a Speed Round: one spin sets a
value for every consonant, vowels are free, letters are called quickly).

Wedges are our own: values, Wilt (this round's points wilt away), Nap (the wheel naps: no letter this time), Free Pick
(a letter that can't go wrong) and Golden Acorn (a value, plus Leaves for everyone who called a right letter).
"""

from __future__ import annotations

import json
import logging
import random
import re
import time
import unicodedata
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any

log = logging.getLogger(__name__)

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

    def start(self, puzzles: list[Puzzle], now: float, settings: dict[str, Any]) -> list[dict]:
        rounds = int(_num(settings, "rounds", 3, 1, MOST_ROUNDS))
        if not puzzles:
            return []
        self.reset()
        self.mode = str(settings.get("mode") or "everyone")
        if self.mode not in ("everyone", "contestants", "tossup"):
            self.mode = "everyone"
        self.puzzles = list(puzzles[:rounds])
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
            return self.finish(now)
        self.round += 1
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

    def finish(self, now: float) -> list[dict]:
        for p in self.players.values():  # Everyone Plays: an unsolved round's points still bank
            if self.mode != "contestants":
                p.score += p.round
            p.round = 0
        self.state = "over"
        self.results = [{"key": p.key, "name": p.name, "platform": p.platform, "score": p.score, "acorns": p.acorns,
                         "solves": p.solves} for p in self.ranked() if p.score > 0 or p.acorns or p.solves]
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
            self.cue("buzz")
            ev = [{"kind": "no_letter"}]
            if self.kind == "speed":
                return ev + self._speed_turn(now, settings)
            return ev + self._again(now, settings)
        letter = tally[0][0]
        voters = [k for k, (l, _at) in self.votes.items() if l == letter]
        value = self.speed_value if self.kind == "speed" else (self.spin.value if self.spin else 0)
        return self._turn_over(letter, now, voters, value, settings, by=f"{len(voters)} in chat")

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
                self.cue("buzz")
                return [{"kind": "too_slow"}] + self._pass_turn(now, settings, why="time")
            return self.close_call(now, settings)
        if self.state == "turning":
            return self._after_turn(now, settings)
        if self.state == "tossup":
            return self._tossup_step(now, settings)
        if self.state == "between":
            return self._next_round(now, settings)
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


def leaves_for(results: list[dict], rate: int, top: tuple[int, ...]) -> list[tuple[dict, int]]:
    """Each player's Leaves: 1 for every `rate` game points, a bonus for the top places (only with points), plus
    Golden Acorn Leaves. Never below 0."""
    out = []
    for i, row in enumerate(results):
        leaves = max(0, int(row.get("score", 0)) // max(1, rate))
        if i < len(top) and row.get("score", 0) > 0:
            leaves += top[i]
        leaves += int(row.get("acorns") or 0)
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


# Sayings from Wiktionary ------------------------------------------------------------------------------------------
# Real, published sayings: the page titles of Wiktionary's English proverbs and idioms categories, fetched through its
# public API. Wiktionary's text is CC BY-SA 4.0; the board credits it while one of its sayings is up. Only titles are
# read (no definitions), one call at least CALL_GAP_S apart, and what came is kept in a small file on the PC.

WIKTIONARY_API = "https://en.wiktionary.org/w/api.php"
WIKTIONARY_CREDIT = "Saying from Wiktionary · CC BY-SA 4.0"
WIKTIONARY_LISTS = (("English proverbs", "Proverb"), ("English idioms", "Saying"))
CALL_GAP_S = 5.0
FETCH_EACH = 500  # titles a call (the API's most)
STOCK_EACH = 400  # usable sayings wanted from each list
MOST_KEPT = 1500  # sayings kept from each list
RETRY_S = 6 * 3600  # after a call fails or a list ends, leave it this long
# Words that keep a saying off a family stream (matched as whole words); the streamer's blocked words are added
RUDE = frozenset("""ARSE ASS ASSES BALLS BASTARD BITCH BLOODY BOLLOCKS BONER BOOB BOOBS BUGGER BUTT COCK CRAP CUNT DAMN
DAMNED DEAD DEATH DEVIL DICK DIE DIES DRUNK DYING FART FUCK FUCKING GOD GODS HELL HOOKER JESUS KILL KILLED KILLS
KNOB LORD MURDER NAKED NUDE NUTS PECKER PISS PISSED PISSING PORN PRICK PUSSY RAPE SATAN SCREW SEX SHAG SHIT SHITS
SLUT SUICIDE TIT TITS TURD WANK WHORE""".split())


def saying_from(title: str, category: str, blocked: frozenset[str] = frozenset()) -> Puzzle | None:
    """A Wiktionary page title as a puzzle, or None when it doesn't suit: too short or long for the board, a single
    word, a name with brackets or a placeholder ("one's", "someone"), or a word unfit for a family stream."""
    title = str(title or "").strip()
    if ":" in title or "(" in title or "/" in title or any(ch.isdigit() for ch in title):
        return None
    answer = clean_answer(title)
    words = plain(answer).split()
    if len(words) < 2 or not 8 <= len(letters_of(answer)) <= 40 or lay_out(answer) is None:
        return None
    if {"ONE", "ONES", "ONESELF", "SOMEONE", "SOMEONES", "SOMEBODY", "SOMETHING"} & set(plain(answer.replace("'", "")).split()):
        return None  # dictionary forms ("pull someone's leg") read oddly on the board
    if (RUDE | {b.upper() for b in blocked}) & set(words):
        return None
    return Puzzle(category, answer, "wiktionary")


def http_json(url: str, timeout: float = 15.0) -> dict:
    request = urllib.request.Request(url, headers={"user-agent": "SprigCast (https://sprigcast.slothbloom.com)"})
    with urllib.request.urlopen(request, timeout=timeout) as response:  # en.wiktionary.org, https only
        return json.loads(response.read() or b"{}")


class Sayings:
    """Wiktionary's sayings, kept in a small file and filled one call at a time (step(), on a helper thread)."""

    def __init__(self, path=None, load: Callable = lambda p: {}, save: Callable = lambda p, d: None,
                 get: Callable[[str], dict] = http_json):
        self.path, self._save, self._get = path, save, get
        data = load(path) or {}
        self.lists: dict[str, list[str]] = {name: [str(t) for t in (data.get("lists") or {}).get(name) or []][:MOST_KEPT]
                                            for name, _label in WIKTIONARY_LISTS}
        self.next: dict[str, str] = {str(k): str(v) for k, v in (data.get("next") or {}).items()}
        self.rest: dict[str, float] = {str(k): float(v) for k, v in (data.get("rest") or {}).items()}
        self.last_call = 0.0
        self.error = ""
        self.version = 0

    def save(self) -> None:
        self._save(self.path, {"lists": self.lists, "next": self.next, "rest": self.rest})

    def wanted(self, now: float | None = None) -> list[str]:
        now = time.time() if now is None else now
        return [name for name, _label in WIKTIONARY_LISTS
                if len(self.lists.get(name, ())) < STOCK_EACH and (name not in self.rest or now - self.rest[name] >= RETRY_S)]

    def step(self, now: float | None = None) -> bool:
        """One call to Wiktionary if one is due and a list is short. True when a call was made."""
        now = time.time() if now is None else now
        todo = self.wanted(now)
        if now - self.last_call < CALL_GAP_S or not todo:
            return False
        name = todo[0]
        self.last_call = now
        query = {"action": "query", "list": "categorymembers", "cmtitle": f"Category:{name}", "cmtype": "page",
                 "cmnamespace": "0", "cmlimit": str(FETCH_EACH), "format": "json", "maxlag": "5"}
        if self.next.get(name):
            query["cmcontinue"] = self.next[name]
        try:
            answer = self._get(f"{WIKTIONARY_API}?{urllib.parse.urlencode(query)}")
            members = answer["query"]["categorymembers"]
        except Exception as exc:  # noqa: BLE001 (offline, a busy site, an answer in another shape)
            self.error = "offline"
            self.rest[name] = now - RETRY_S + 600  # try again in 10 minutes
            log.info("wheel: sayings not fetched (%s)", type(exc).__name__)
            return True
        self.error = ""
        label = dict(WIKTIONARY_LISTS)[name]
        have = set(self.lists.setdefault(name, []))
        for member in members:
            puzzle = saying_from(member.get("title", ""), label)
            if puzzle is not None and puzzle.answer not in have and len(have) < MOST_KEPT:
                have.add(puzzle.answer)
                self.lists[name].append(puzzle.answer)
        more = str(((answer.get("continue") or {}).get("cmcontinue")) or "")
        self.next[name] = more
        if not more:  # the list's end: nothing more to ask for a while
            self.rest[name] = now
        self.version += 1
        self.save()
        log.info("wheel: %d sayings kept from Wiktionary's %s", len(self.lists[name]), name)
        return True

    def puzzles(self, blocked: frozenset[str] = frozenset()) -> list[Puzzle]:
        out = []
        for name, label in WIKTIONARY_LISTS:
            for title in self.lists.get(name, ()):
                puzzle = saying_from(title, label, blocked)
                if puzzle is not None:
                    out.append(puzzle)
        return out
