"""Letter Race: a letter and a category on your stream, and chat races to answer (Twitch, YouTube and Kick).

Add Letter Race (+ → Plugins → Letter Race): it gets a sprig of its own with the round's board, a walnut tray with a
felt bed and the letter on a gold medallion. Each round picks a category ("An animal", "Something in a kitchen") and
a letter that category has right answers for. Viewers type an answer that starts with that letter; each viewer's
first right answer counts, and their name pops in on the board (the answer stays hidden). When Answer Time ends the
answers show for Review Time: moderators can throw one out with !nope <answer>. Then an answer only one viewer gave
wins Unique Leaves, one that others gave too wins Shared Leaves (Chat Bot points). Restart On Its Own (on): the next
round starts after the review; off, it waits for you. Your blocked chat words never count.

Way to Play: Classic (an answer nobody else gave wins the most), Fastest First (the first three right answers),
Many Answers (up to eight each) or Longest Word. Rounds per Game (0: it never ends) closes a game with its three
winners and Winner's Leaves; Fastest Bonus is for a round's first gold answer, Streak Bonus for gold answers several
rounds running. Sounds: Word Bloom's soft tones for a round starting, answers coming in, the last five seconds and
the results.

Check Answers (on): only an answer that fits the category is placed. Each built-in category has its list of right
answers (WordNet 3.0 and lists written for SprigCast, see letter_words.py), "bees" and "bee" are one answer, and an
answer that doesn't fit ("banana" for an animal) isn't placed and doesn't use up the viewer's turn. A right answer the
list misses: a moderator types !yes <answer> and it counts from then on. A category of your own is checked against
the answers you write beside it (apart by commas); with none, every answer with the right letter counts.

Boards: this month's (Leaves won, starts again on the 1st) and each viewer's best round. Controls (right-click,
hotkeys, the Stream Deck's Run action, the phone's deck, apps): letterrace.get, letterrace.start (also
before you go live, to try it), letterrace.next, letterrace.stop.
Moderators: !letters start, !letters next, !letters stop, !nope <answer>, !yes <answer>.

Light: it reads the chat SprigCast already has once a second, only while the leaf is in your garden. The board draws
30 pictures a second only for the moment something moves, 10 while the time runs down, none between rounds. The engine
puts the board together from parts that are kept: while the time runs down only the ring is painted (_Listed). Its
pictures (the board, 26 medallions, two answer slips: under 500 KB) and the answer lists (222 KB) are read once, the
first time they are needed.

A SprigCast store plugin: add it from Tools → Plugin store.
"""

from __future__ import annotations

import copy
import functools
import logging
import random
import time
from typing import Any

import numpy as np

from sprigcast import community, letter_words as lw, plugin_store, stream_games as sg, word_bloom_sound as sounds
from sprigcast.chat.feed import CHAT_READERS, FEED
from sprigcast.control.native import register_action
from sprigcast.core import drawn, painted, showing, workers
from sprigcast.core.source import Source, register

log = logging.getLogger(__name__)

PLUGIN = {"id": "letter_race", "name": "Letter Race", "version": 80, "adds": "Source",
          "platforms": ("twitch", "youtube", "kick"),
          "works_with": "Chat on Twitch, YouTube and Kick",
          "about": "A letter and a category: chat races to answer, and answers nobody else gave win more Leaves.",
          "new": "The board takes less work to draw, so SprigCast stays quick during a round. "
                 "Before: Answers and names are larger while there are only a few."}

KIND = "letter_race"
CHAT_READERS.add(KIND)
W, H = 1280, 720
LETTERS = "ABCDEFGHIJKLMNOPRSTW"
HARD_LETTERS = "QUVXYZ"
# From SprigCast, not from beside this file: adding a plugin copies only its .py, so its pictures were never found
ASSETS = plugin_store.STORE_DIR / "assets" / "letter_race"
CATEGORIES = "\n".join((
    "An animal", "A food", "Something in a kitchen", "A city", "A country", "A fruit or vegetable", "A job",
    "Something you take on a trip", "A sport or game", "A color", "Something in a garden", "A drink",
    "A name", "Something cold", "Something that flies", "A musical instrument", "Something in a bedroom",
    "A word that describes the weather", "Something you wear", "A hobby", "A school subject", "A plant or flower",
    "A breakfast food", "Something round", "Something you find at the beach", "A dessert", "A vehicle",
    "Something with buttons", "A board or card game", "Something soft"))
MOST_SHOWN, MOST_NAMES = 16, 24
SLIP_MOST, CHIP_SIZES = 2.0, (1.6, 1.3, 1.0)  # an answer's slip at its largest, and a name's chip: larger while few
MODES = [("classic", "Classic"), ("fastest", "Fastest First"), ("many", "Many Answers"),
         ("longest", "Longest Word")]
WORDS_CHECKED = 3  # a longer line that isn't in the category is chat talking, not a wrong answer
MANY_EACH = 8  # Many Answers: this many from each viewer in a round
FIRST_SHARES = (1.0, 0.75, 0.5)  # Fastest First: the first three win this share of Unique Leaves
STREAK_MOST = 4  # the streak bonus stops growing after this many rounds in a row
CUES_KEPT = 12
SPIN_S, POP_S, ROW_S = 1.1, 0.35, 0.07  # the letter spinning, a name popping in, one answer after another


def categories_of(text: str) -> list[tuple[str, str]]:
    """[(category, its own right answers apart by commas or "")] from the Categories table ("A tree | oak, elm")."""
    out = []
    for line in str(text or "").splitlines():
        name, _bar, own = line.partition("|")
        if name.strip():
            out.append((name.strip()[:48], own.strip()))
    return out


def fits(text: str, letter: str) -> str:
    """The answer as compared ("" when it doesn't start with the letter or isn't an answer)."""
    if not text or text.lstrip().startswith(("!", "@")):
        return ""
    answer = sg.plain(text)
    if not answer or len(answer) < 2 or len(answer) > 40 or len(answer.split()) > 5:
        return ""
    return answer if answer[0] == letter.lower() else ""


def shown_of(text: str) -> str:
    """An answer as the board writes it: its letters and digits, a capital first ("bat!!" = "Bat")."""
    words = " ".join("".join(c if c.isalnum() or c in "'-" else " " for c in str(text or "")).split())[:40]
    return words[:1].upper() + words[1:]


class Game:
    def __init__(self, rng: random.Random | None = None):
        self.rng = rng or random.Random()
        self.state = "stopped"  # "answering", "review", "done" (scored, the pause), "waiting", "stopped"
        self.letter = ""
        self.category = ""
        self.answers: dict[str, dict] = {}  # key -> {"name", "place", "answer", "shown"}
        self.refused: dict[str, dict] = {}  # the same, for a viewer's newest answer that didn't fit (for !yes)
        self.allowed: frozenset[str] | None = None  # the category's right answers (None: nothing to check against)
        self.also: set[str] = set()  # answers a moderator has let in for this category
        self.thrown: set[str] = set()
        self.ends = 0.0
        self.next_at: float | None = None
        self.scores: list[dict] = []
        self.version = 0
        self.started = 0.0
        self.changed_at = 0.0  # when the newest answers came, or the answers were shown
        self.before = 0  # how many had answered before those
        self.mode = "classic"
        self.round = 0  # the round of this game (Rounds per Game)
        self.totals: dict[str, dict] = {}  # this game: viewer -> {"name", "place", "leaves", "first"}
        self.streaks: dict[str, int] = {}  # viewer -> rounds in a row with a gold answer
        self.podium: list[dict] = []  # the game's winners, while state is "over"
        self.cues: list[tuple[int, str]] = []  # (count, moment) for the sounds: each leaf plays a new one once
        self._order: list = []

    def start(self, categories: list[tuple[str, str]], now: float, settings: dict[str, Any],
              also: dict[str, list[str]] | None = None) -> bool:
        """A new round: the next category, and a letter it has right answers for (never the last round's letter
        when another will do). `also`: {category as compared: answers moderators have let in}."""
        among = LETTERS + (HARD_LETTERS if settings.get("hard_letters") else "")
        check = bool(settings.get("check_answers", True))
        for _try in range(max(1, len(categories))):
            if not categories:
                return False
            if not self._order or any(c not in categories for c in self._order):
                self._order = categories[:]
                self.rng.shuffle(self._order)
            category, own = self._order.pop()
            allowed = lw.answers(category, own) if check else None
            extra = set((also or {}).get(lw.key(category)) or ()) if allowed is not None else set()
            letters = lw.letters(allowed | extra if allowed is not None else None, among)
            if letters:
                break
        else:
            return False  # no category has enough right answers for any letter
        fresh = letters.replace(self.letter, "") if self.letter else letters
        self.category, self.allowed, self.also = category, allowed, extra
        self.letter = self.rng.choice(fresh or letters)
        self.answers, self.refused, self.thrown, self.scores, self.next_at = {}, {}, set(), [], None
        self.mode = str(settings.get("mode") or "classic")
        rounds = rounds_of(settings)
        if self.state == "over" or not self.round or (rounds and self.round >= rounds):  # a new game
            self.totals, self.podium, self.round = {}, [], 0
        self.round += 1
        self.cue("level")
        self.started, self.changed_at, self.before = now, now, 0
        self.ends = now + max(10, int(settings.get("answer_s", 40) or 40))
        self.state = "answering"
        self.version += 1
        return True

    def answer(self, key: str, name: str, place: str, text: str) -> bool:
        if self.state != "answering":
            return False
        mine = [r["answer"] for r in self.answers.values() if r["who"] == key]
        if len(mine) >= (MANY_EACH if self.mode == "many" else 1):
            return False
        said = fits(text, self.letter)
        if not said:
            return False
        row = {"who": key, "name": name, "place": place, "answer": said, "shown": shown_of(text)}
        answer = lw.right(said, self.allowed, self.also)
        if not answer:  # it doesn't fit the category: not placed, and the viewer may try again
            self.refused[key] = row
            return False
        if answer in mine:  # Many Answers: the same one twice
            return False
        self.refused.pop(key, None)
        self.answers[key if not mine else f"{key}|{len(mine)}"] = {**row, "answer": answer}
        self.version += 1
        return True

    def cue(self, name: str) -> None:
        count = self.cues[-1][0] + 1 if self.cues else 1
        self.cues = [*self.cues, (count, name)][-CUES_KEPT:]

    def let_in(self, text: str) -> str:
        """A moderator's !yes <answer>: it counts for this category from now on, and whoever said it this round is
        placed. Returns the answer as kept ("" when there is nothing to let in)."""
        answer = sg.plain(text)
        if self.state not in ("answering", "review") or self.allowed is None or not answer:
            return ""
        self.also.add(answer)
        self.thrown.discard(answer)
        for key, row in list(self.refused.items()):
            counted = lw.right(row["answer"], self.allowed, self.also)
            mine = [r["answer"] for r in self.answers.values() if r["who"] == key]
            if counted and counted not in mine and len(mine) < (MANY_EACH if self.mode == "many" else 1):
                self.answers[key if not mine else f"{key}|{len(mine)}"] = {**row, "answer": counted}
                del self.refused[key]
        self.version += 1
        return answer

    def throw_out(self, text: str) -> bool:
        answer = sg.plain(text)
        if self.state not in ("answering", "review") or not answer:
            return False
        self.thrown.add(lw.right(answer, self.allowed, self.also) or answer)
        self.also.discard(answer)
        self.version += 1
        return True

    def counts(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for row in self.answers.values():
            if row["answer"] not in self.thrown:
                out[row["answer"]] = out.get(row["answer"], 0) + 1
        return out

    def judge(self, settings: dict[str, Any]) -> dict[str, tuple[str, int]]:
        """Each answer on the board -> ("gold" | "plain" | "out", its Leaves), by the way being played:
        classic and many: gold when nobody else said it (Unique Leaves), plain when shared (Shared Leaves), and the
        first gold answer of the round wins the Fastest Bonus too; fastest: the first three right answers are gold
        (all, three quarters and half of Unique Leaves), the rest plain; longest: the longest answer is gold (a tie:
        each of them), the rest plain."""
        counts = self.counts()
        unique, shared = int(settings.get("unique_leaves", 20) or 0), int(settings.get("shared_leaves", 8) or 0)
        fast = int(settings.get("fast_bonus", 5) or 0)
        live = [(k, r) for k, r in self.answers.items() if r["answer"] in counts]
        longest = max((len(r["answer"].replace(" ", "")) for _k, r in live), default=0)
        out: dict[str, tuple[str, int]] = {k: ("out", 0) for k in self.answers}
        first_gold = True
        for n, (key, row) in enumerate(live):
            if self.mode == "fastest":
                gold = n < len(FIRST_SHARES)
                leaves = round(unique * FIRST_SHARES[n]) if gold else shared
            elif self.mode == "longest":
                gold = len(row["answer"].replace(" ", "")) == longest
                leaves = unique if gold else shared
            else:
                gold = counts[row["answer"]] == 1
                leaves = unique + (fast if gold and first_gold else 0) if gold else shared
                first_gold = first_gold and not gold
            out[key] = ("gold" if gold else "plain", leaves)
        return out

    def score(self, settings: dict[str, Any]) -> list[dict]:
        """The round's Leaves, one row a viewer (Many Answers adds a viewer's answers up), the streak bonus on top:
        Streak Bonus for each round in a row with a gold answer, from the second, up to STREAK_MOST of them."""
        marks, rows = self.judge(settings), {}
        for key, row in self.answers.items():
            kind, leaves = marks[key]
            if kind == "out":
                continue
            mine = rows.setdefault(row["who"], {"key": row["who"], "name": row["name"], "place": row["place"],
                                                "answer": row["shown"], "leaves": 0, "gold": False})
            mine["leaves"] += leaves
            mine["gold"] = mine["gold"] or kind == "gold"
        bonus = int(settings.get("streak_bonus", 5) or 0)
        for who in list(self.streaks):
            if who not in rows or not rows[who]["gold"]:
                del self.streaks[who]
        for who, mine in rows.items():
            if mine["gold"]:
                self.streaks[who] = self.streaks.get(who, 0) + 1
                mine["streak"] = self.streaks[who]
                mine["leaves"] += bonus * min(self.streaks[who] - 1, STREAK_MOST)
            total = self.totals.setdefault(who, {"name": mine["name"], "place": mine["place"], "leaves": 0,
                                                 "first": len(self.totals)})
            total.update(name=mine["name"], leaves=total["leaves"] + mine["leaves"])
        self.scores = list(rows.values())
        return self.scores

    def winners(self) -> list[dict]:
        """This game's best three so far."""
        ranked = sorted(self.totals.items(), key=lambda kv: (-kv[1]["leaves"], kv[1]["first"]))
        return [{"key": k, **t} for k, t in ranked[:3] if t["leaves"] > 0]

    def tick(self, now: float, settings: dict[str, Any]) -> str:
        """"review" (answers close), "scored" (review over: score now), "next" (start a round now) or ""."""
        if self.state == "answering" and now >= self.ends:
            self.state, self.ends = "review", now + max(0, int(settings.get("review_s", 10) or 0))
            self.changed_at = now
            self.version += 1
            self.cue("bud")
            return "review"
        if self.state == "answering" and 0 < self.ends - now <= 5:
            self.cue("tick")
        if self.state == "review" and now >= self.ends:
            auto = settings.get("auto_restart", True)
            self.state = "done" if auto else "waiting"
            self.next_at = now + max(3, int(settings.get("next_s", 8) or 8)) if auto else None
            self.version += 1
            return "scored"
        rounds = rounds_of(settings)
        if self.state == "done" and self.next_at is not None and now >= self.next_at:
            if rounds and self.round >= rounds:  # the game's last round is scored: its winners, then a new game
                self.state, self.podium, self.changed_at = "over", self.winners(), now
                self.next_at = now + max(8, int(settings.get("next_s", 8) or 8))
                self.version += 1
                self.cue("bloom")
                return "over"
            return "next"
        if self.state == "over" and self.next_at is not None and now >= self.next_at:
            return "next"
        return ""

    def stop(self) -> None:
        self.state, self.next_at = "stopped", None
        self.round, self.totals, self.podium = 0, {}, []
        self.version += 1


GAME = Game()
_READING: list = []  # the worker reading the answer lists, once
BOARD = sg.account_board("letter_race.json")
READER = sg.ChatReader()
VERDICTS = sg.Verdicts()
_STATE = {"held": False}


def _blocked():
    try:
        from sprigcast.chat import word_filter

        return word_filter.pattern(word_filter.load()[0])
    except Exception:  # noqa: BLE001
        return None


def _start(settings: dict[str, Any], now: float) -> None:
    sg.turn_month(BOARD, settings, "Letter Race", time.time())
    if GAME.start(categories_of(settings.get("categories") or CATEGORIES), now, settings, BOARD.extra.get("also")) \
            and settings.get("say_rounds", True):
        how = {"fastest": "The first three win the most, go!", "many": f"Up to {MANY_EACH} answers each, go!",
               "longest": "The longest answer wins the most, go!"}.get(GAME.mode, "One answer each, go!")
        sg.say(f"Letter Race: {GAME.category} starting with {GAME.letter}! {how}", settings)


def _scored(settings: dict[str, Any]) -> None:
    scores = GAME.score(settings)
    for row in scores:
        sg.reward(row["key"], row["name"], row["leaves"], settings, "Letter Race")
        BOARD.add(row["key"], row["name"], row["leaves"], time.time())
    BOARD.save()
    GAME.cue("pass" if any(r["gold"] for r in scores) else "fail")
    if settings.get("say_rounds", True) and scores:
        gold = [r["name"] for r in scores if r["gold"]]
        word = {"fastest": "Fastest", "longest": "Longest"}.get(GAME.mode, "Unique")
        sg.say(f"Letter Race done: {len(scores)} {'viewer scores' if len(scores) == 1 else 'viewers score'}" +
               (f". {word}: {', '.join(gold[:5])}" if gold else ""), settings)


def _over(settings: dict[str, Any]) -> None:
    """The game's last round is done: the winner's Leaves, and who won, said once."""
    if not GAME.podium:
        return
    best, prize = GAME.podium[0], int(settings.get("winner_leaves", 50) or 0)
    if prize:
        sg.reward(best["key"], best["name"], prize, settings, "Letter Race")
        BOARD.add(best["key"], best["name"], prize, time.time())
        BOARD.save()
        best["leaves"] += prize
    if settings.get("say_rounds", True):
        others = ", ".join(f"{r['name']} {r['leaves']:,}" for r in GAME.podium[1:])
        sg.say(f"{best['name']} wins Letter Race with {best['leaves']:,} Leaves!" +
               (f" Then: {others}." if others else ""), settings)


def tick(settings: dict[str, Any], now: float) -> None:
    if not sg.allowed(_STATE, settings):
        if GAME.state != "stopped":
            GAME.stop()
        return
    if GAME.state == "stopped":
        _start(settings, now)
    _STATE["settings"] = settings
    blocked, before = None, len(GAME.answers)
    had, round_was = before, GAME.round
    for message in READER.new(FEED, settings):
        text = message.text.strip()
        low = text.lower()
        if sg.is_mod(message):
            if low.startswith("!nope "):
                GAME.throw_out(text[6:])
                continue
            if low.startswith("!yes "):
                _let_in(text[5:])
                continue
            if low in ("!letters start", "!letters next", "!letters stop"):
                (stop if low == "!letters stop" else next_round)(settings, now)
                before = 0
                continue
        if blocked is None:
            blocked = _blocked() or False
        if blocked and blocked.search(text):
            continue
        _answered(message, text)
    if len(GAME.answers) > before:
        GAME.before, GAME.changed_at = before, now
    if len(GAME.answers) > had and GAME.round == round_was:
        GAME.cue("find")
    happened = GAME.tick(now, settings)
    if happened or not settings.get("say_rounds", True):
        VERDICTS.clear()  # the board shows how every answer did
    else:
        VERDICTS.tell(settings, now)
    if happened == "scored":
        _scored(settings)
    elif happened == "over":
        _over(settings)
    elif happened == "next":
        _start(settings, now)


def _answered(message, text: str) -> None:
    """An answer from chat: whether it counts is said there at once; how rare it was, only when the round is scored."""
    key, name = sg.key_of(message), message.user or "Someone"
    before = GAME.refused.get(key)
    if GAME.answer(key, name, message.platform, text):
        if GAME.allowed is not None:  # with Check Answers off nothing was checked, so there's nothing to say
            VERDICTS.add(message.platform, name, f"Yes, @{name}, that counts!", "These count: {names}.")
    elif GAME.refused.get(key) is not before and len(text.split()) <= WORDS_CHECKED:
        VERDICTS.add(message.platform, name, f"Not one for {GAME.category}, @{name}. Try again!",
                     f"Not one for {GAME.category}: {{names}}. Try again!")


def _let_in(text: str) -> None:
    answer = GAME.let_in(text)
    if answer:  # kept with the boards, so it counts in later rounds and after a restart
        kept = BOARD.extra.setdefault("also", {}).setdefault(lw.key(GAME.category), [])
        if answer not in kept:
            kept.append(answer)
            del kept[:-200]
            BOARD.save()


def rounds_of(settings: dict[str, Any]) -> int:
    """Rounds in a game, 0 when it never ends (Endless Rounds on, or a garden saved with 0 rounds)."""
    rounds = int(settings.get("rounds", 0) or 0)
    return 0 if rounds <= 0 or settings.get("endless", False) else rounds


def _carry_endless(api) -> None:
    """A garden saved before Endless Rounds was a switch: 0 rounds opens with it on, a number with it off."""
    for source in (api.col.sources if api is not None else ()):
        if source.kind == KIND and "endless" not in source.settings and "rounds" in source.settings:
            rounds = int(source.settings.get("rounds", 0) or 0)
            source.settings["endless"] = rounds <= 0
            if rounds <= 0:
                source.settings["rounds"] = LetterRaceSource.defaults["rounds"]


def look_now(api) -> None:
    _carry_endless(api)
    settings = community.settings_of(api, KIND, LetterRaceSource.defaults)
    if settings is None:
        if GAME.state != "stopped":
            GAME.stop()
        READER.reset()
        return
    if showing.chat_only(settings):
        settings["say_rounds"] = True  # chat is all there is
    if not lw.ready():  # read ahead, off the window's thread; a game that could start now waits for the next look
        if not _READING:
            _READING.append(workers.run(lw.load, name="letter race answers"))
        if not _READING[0].done():
            return
    tick(settings, time.monotonic())


_TIMER = community.every(1000, look_now)


def next_round(settings: dict[str, Any], now: float) -> None:
    _STATE["held"], _STATE["by_hand"] = False, True
    if GAME.state in ("answering", "review"):
        GAME.state = "review"
        GAME.ends = now
        GAME.tick(now, {**settings, "auto_restart": False})
        _scored(settings)
    _start(settings, now)


def stop(settings: dict[str, Any], now: float) -> None:
    _STATE["held"], _STATE["by_hand"] = True, False
    GAME.stop()


def _answer() -> dict[str, Any]:
    out: dict[str, Any] = {"state": "paused" if _STATE["held"] else GAME.state, "letter": GAME.letter,
                           "category": GAME.category, "answers": len(GAME.answers), "month": BOARD.top(),
                           "mode": GAME.mode, "round": GAME.round,
                           "winners": [{"name": r["name"], "leaves": r["leaves"]} for r in GAME.winners()]}
    if GAME.state in ("answering", "review"):
        out["secondsLeft"] = max(0, int(GAME.ends - time.monotonic() + 0.999))
    return out


def _act(fn):
    def run(api, data):
        fn(sg.need(api, KIND, "Letter Race", LetterRaceSource.defaults), time.monotonic())
        return _answer()
    return run


ACTIONS = {"letterrace.start": ("Letter Race: start a round now, also before you go live.", next_round, "Start a round"),
           "letterrace.next": ("Letter Race: score this round now and start the next.", next_round, "Next round"),
           "letterrace.stop": ("Letter Race: stop (the card waits).", stop, "End game")}
register_action("letterrace.get", "Letter Race: the round on now and this month's board.", {},
                lambda api, data: (sg.need(api, KIND, "Letter Race", LetterRaceSource.defaults), _answer())[1])
register_action("letterrace.start", ACTIONS["letterrace.start"][0], {}, _act(next_round))
register_action("letterrace.next", ACTIONS["letterrace.next"][0], {}, _act(next_round))
register_action("letterrace.stop", ACTIONS["letterrace.stop"][0], {}, _act(stop))


# The card -------------------------------------------------------------------------------------------------------

def view(now: float) -> dict[str, Any]:
    state = GAME.state
    everyone = list(GAME.answers.values())
    settings = _STATE.get("settings") or LetterRaceSource.defaults
    rounds = rounds_of(settings)
    out: dict[str, Any] = {"state": "paused" if _STATE["held"] else state, "letter": GAME.letter,
                           "category": GAME.category, "count": len(everyone), "mode": GAME.mode,
                           "round": (GAME.round, rounds) if rounds and GAME.round else None,
                           "top": [(r["name"], r["score"]) for r in BOARD.top(3)]}
    if state == "answering":
        passed = now - GAME.started
        out.update(left=sg.clock(GAME.ends - now), names=[(r["name"], r["place"]) for r in everyone[-MOST_NAMES:]],
                   bar=max(0.0, 1 - sg.moment(passed, sg.BAR_FPS) / max(1.0, GAME.ends - GAME.started)))
        if passed < SPIN_S + POP_S:
            out["spin"] = sg.moment(passed)
        new = len(everyone) - GAME.before
        if new and now - GAME.changed_at < POP_S + 0.08 * min(new, 12):
            out.update(new=new, since=sg.moment(now - GAME.changed_at))
    elif state in ("review", "done", "waiting"):  # the gold ones first, then the rest, then any thrown out
        marks, order = GAME.judge(settings), {"gold": 0, "plain": 1, "out": 2}
        streaks = {r["key"]: r.get("streak", 0) for r in GAME.scores} if state != "review" else {}
        rows = sorted(GAME.answers.items(), key=lambda kr: order[marks[kr[0]][0]])
        out["rows"] = [(r["shown"], r["name"], r["place"], *marks[k], streaks.get(k, 0)) for k, r in rows[:MOST_SHOWN]]
        out["more"] = max(0, len(rows) - MOST_SHOWN)
        if state == "review":
            out["left"] = sg.clock(GAME.ends - now)
            if now - GAME.changed_at < POP_S + ROW_S * MOST_SHOWN:
                out["since"] = sg.moment(now - GAME.changed_at)
        elif GAME.next_at is not None:
            out["next"] = sg.clock(GAME.next_at - now)
    elif state == "over":
        out["winners"] = [(r["name"], r["place"], r["leaves"]) for r in GAME.podium]
        out["next"] = sg.clock((GAME.next_at or now) - now)
        if now - GAME.changed_at < POP_S + 0.25 * 3:
            out["since"] = sg.moment(now - GAME.changed_at)
    return out


# The board is 1280 x 720: a walnut rim about 40 wide, then felt. Everything written stays inside SAFE, clear of the
# rim and its shadow (a category once ran over the wood: tests/test_stream_games.py paints the worst cases).
SAFE = (62.0, 40.0, 1218.0, 672.0)
COLUMN = (62.0, 392.0)  # the letter's column: the medallion, the time ring, the category under it
GOLD, INK, INK_SOFT, CHIP = "#f2c45f", "#231b08", "#4a4233", "#efe8d6"
GOLD_INK, OUT_INK = "#3b2a05", "#f7f1e2"  # a name and its Leaves on brass; the words of an answer thrown out
_PICTURES: dict[str, Any] = {}
_BARE = False  # tests: nothing but what is written and drawn over the board


def _picture(name: str):
    """A picture of the board's (assets/letter_race/<name>.webp), read once. A null image when the file is missing."""
    image = _PICTURES.get(name)
    if image is None:
        from PySide6.QtGui import QImage

        image = QImage(str(ASSETS / f"{name}.webp"))
        if image.isNull():
            log.warning("letter race: picture %s.webp is missing, painting it plainly", name)
        else:
            image = image.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
        _PICTURES[name] = image
    return image


_WIDTHS: dict[tuple, float] = {}  # how wide words are, measured once: (font, size, weight, words)


class Pen(sg.Pen):
    """The games' pen, measuring the same words once: a full board asked Qt about 70 times a picture."""

    def width(self, words: str, size: float, weight=None) -> float:
        key = (self.family, max(1, round(size)), weight, words)
        found = _WIDTHS.get(key)
        if found is None:
            if len(_WIDTHS) > 4000:
                _WIDTHS.clear()
            found = _WIDTHS[key] = super().width(words, size, weight)
        return found

    def on(self, p) -> Pen:
        """The same pen on another painter."""
        pen = copy.copy(self)
        pen.p = p
        return pen


class _Whole:
    """The board painted whole on one QPainter (previews, and without the native engine)."""

    def __init__(self, p):
        self.p = p

    def part(self, _name: str, _shows, box, draw, dx: float = 0.0, dy: float = 0.0, grow: float = 1.0,
             seen: float = 1.0) -> None:
        self.p.save()
        _move(self.p, box, dx, dy, grow)
        draw(self.p, seen)
        self.p.restore()


class _Listed:
    """The board as a list the engine draws: each part is painted when what it shows changes and kept until then, so
    a tick of the time ring paints the ring alone. The whole board, 2 to 4 ms with Python's lock held, was painted 10
    times a second all round long and the 24/7 Mac's window waited for it (Maple, build 16, 2026-12-31)."""

    def __init__(self, d: drawn.Drawn, parts: drawn.Parts, detail: float):
        self.d, self.parts, self.detail = d, parts, detail
        self.painted = 0  # how many parts had to be painted this time

    def part(self, name: str, shows, box, draw, dx: float = 0.0, dy: float = 0.0, grow: float = 1.0,
             seen: float = 1.0) -> None:
        self.d.save()
        _move(self.d, box, dx, dy, grow)
        self.d.opacity(seen)
        self.parts.put(self.d, name, shows, box, self.detail, functools.partial(self._paint, draw))
        self.d.restore()

    def _paint(self, draw, p) -> None:
        self.painted += 1
        draw(p, 1.0)


def _move(p, box, dx: float, dy: float, grow: float) -> None:
    """Moved by dx, dy and larger round the middle of its box (x0, y0, x1, y1)."""
    if dx or dy:
        p.translate(dx, dy)
    if grow != 1.0:
        cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
        p.translate(cx, cy)
        p.scale(grow, grow)
        p.translate(-cx, -cy)


def _words(pen, rect, words: str, size: float, color=None, align=None, weight=None, shadow: bool = True) -> None:
    """One line inside rect: made smaller until it fits, ending in "…" at the smallest size, over a soft shadow so it
    reads on the felt."""
    from PySide6.QtGui import QColor

    size = pen.fit(words, size, rect.width(), weight)
    words = pen.short(words, size, rect.width(), weight)
    if shadow:
        pen.text(rect.translated(0, 2), words, size, QColor(0, 0, 0, 150), align, weight, fit=False)
    pen.text(rect, words, size, color, align, weight, fit=False)


def _say(on, pen, name: str, rect, words: str, size: float, color=None, align=None, weight=None) -> None:
    """_words as a part of the board, painted again when the words or their look change."""
    shows = (words, size, pen.family, (color or pen.text_color).rgba(), align, weight)
    box = (rect.left() - 8, rect.top() - 8, rect.right() + 8, rect.bottom() + 10)
    on.part(name, shows, box, lambda p, _seen: _words(pen.on(p), rect, words, size, color, align, weight))


def wrap(pen, words: str, size: float, room: float, most: int = 3, least: float = 18, weight=None):
    """The category on up to `most` lines, its type made smaller until every line fits the column: (lines, size).
    At the smallest size a line that still doesn't fit ends in "…"."""
    while True:
        lines = [""]
        for word in words.split():
            if lines[-1] and pen.width(f"{lines[-1]} {word}", size, weight) > room:
                lines.append("")
            lines[-1] = f"{lines[-1]} {word}".strip()
        fits_ = len(lines) <= most and all(pen.width(line, size, weight) <= room for line in lines)
        if fits_ or size <= least:
            return [pen.short(line, size, room, weight) for line in lines[:most]], size
        size -= 1


def _medallion(p, pen, letter: str, cx: float, cy: float, side: float) -> None:
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QFont, QRadialGradient

    image = _picture(f"letters/{letter}") if letter else None
    if image is not None and not image.isNull():
        p.drawImage(QRectF(cx - side / 2, cy - side / 2, side, side), image)
        return
    p.save()  # the picture is missing: a plain gold disc with the letter
    p.setPen(Qt.PenStyle.NoPen)
    shine = QRadialGradient(QPointF(cx - side * 0.12, cy - side * 0.18), side * 0.7)
    shine.setColorAt(0.0, QColor("#ffe08a"))
    shine.setColorAt(1.0, QColor("#c98a1e"))
    p.setBrush(shine)
    p.drawEllipse(QPointF(cx, cy), side * 0.38, side * 0.38)
    pen.text(QRectF(cx - side * 0.38, cy - side * 0.4, side * 0.76, side * 0.76), letter, side * 0.5, QColor(INK),
             Qt.AlignmentFlag.AlignCenter, QFont.Weight.Black)
    p.restore()


def _letter(on, pen, v: dict[str, Any]) -> None:
    """The letter's medallion with the time left as a ring round it and the category under it; at the start of a round
    the medallions flick past, quick then slower, and the round's own lands with a little bounce."""
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QFont, QPen

    letter, grow, cx = v["letter"], 1.0, (COLUMN[0] + COLUMN[1]) / 2
    if "spin" in v:
        t = v["spin"]
        if t < SPIN_S:
            turn = int(22 * sg.ease_out(t / SPIN_S))
            letter = LETTERS[(LETTERS.find(letter) - 22 + turn) % len(LETTERS)] if turn < 22 else letter
        else:
            grow = 0.86 + 0.14 * sg.pop((t - SPIN_S) / POP_S)
    on.part("coin", (letter, pen.family), (cx - 150, 150, cx + 150, 450),
            lambda p, _seen: _medallion(p, pen.on(p), letter, cx, 300, 300), grow=grow)
    if "bar" in v:
        around, bar = QRectF(cx - 146, 154, 292, 292), float(v["bar"])
        color = pen.accent if bar > 0.25 else QColor("#ff6b6b")

        def ring(p, _seen):
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(255, 255, 255, 30), 7))
            p.drawEllipse(around)
            p.setPen(QPen(color, 7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawArc(around, 90 * 16, -int(360 * 16 * bar))

        on.part("ring", (int(360 * 16 * bar), color.rgba()), (cx - 151, 149, cx + 151, 451), ring)
    room, black = COLUMN[1] - COLUMN[0] - 12, QFont.Weight.Black
    lines, size = wrap(pen, v.get("category", ""), 32, room, weight=black)
    for i, line in enumerate(lines):
        _say(on, pen, f"category {i}", QRectF(cx - room / 2, 468 + i * size * 1.22, room, size * 1.3), line, size,
             pen.text_color, Qt.AlignmentFlag.AlignCenter, black)


def _chips(widths: list[float], room: float, height: float) -> tuple[float, list[tuple[float, float]]]:
    """Where each name's chip goes and how large they all are: the largest of CHIP_SIZES with every name on the board;
    at the smallest, the ones that don't fit are left out."""
    spots: list[tuple[float, float]] = []
    for size in CHIP_SIZES:
        spots, x, y = [], 0.0, 114.0
        for width in widths:
            if x and x + width * size > room:
                x, y = 0.0, y + 60 * size
            if y + 50 * size > height:
                break
            spots.append((x, y))
            x += (width + 12) * size
        if len(spots) == len(widths):
            break
    return size, spots


def _names(on, pen, v: dict[str, Any], area) -> None:
    """Who has answered so far, each name popping in on a cream chip (what they said stays hidden until time's up).
    The chips are larger while there are few."""
    names = [(pen.short(name, 24, 240), place) for name, place in v.get("names") or []]
    fresh = len(names) - int(v.get("new", 0))
    widths = [pen.width(name, 24) + 58 for name, _place in names]
    size, spots = _chips(widths, area.width(), area.height())
    for i, ((name, place), width, (x, y)) in enumerate(zip(names, widths, spots)):
        grow = sg.pop((v["since"] - 0.08 * max(0, i - fresh)) / POP_S) if "since" in v and i >= fresh else 1.0
        if grow <= 0:
            continue
        cx, cy = area.x() + x + width * size / 2, area.y() + y + 24 * size
        half, tall = width * size / 2 + 2, 24 * size + 5
        on.part(f"name {i}", (name, place, size, pen.family), (cx - half, cy - tall, cx + half, cy + tall),
                functools.partial(_chip, pen, name, place, width, size, cx, cy), grow=grow)


def _chip(pen, name: str, place: str, width: float, size: float, cx: float, cy: float, p, _seen: float) -> None:
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor

    p.translate(cx, cy)
    p.scale(size, size)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(0, 0, 0, 70))
    p.drawRoundedRect(QRectF(-width / 2, -21, width, 48), 24, 24)
    p.setBrush(QColor(CHIP))
    p.drawRoundedRect(QRectF(-width / 2, -24, width, 48), 24, 24)
    sg.place_dot(p, -width / 2 + 16, -7, place, 14)
    pen.on(p).text(QRectF(-width / 2 + 40, -24, width - 54, 48), name, 24, QColor("#27221a"), fit=False)


def _slip(p, x: float, y: float, gold: bool, width: float = 372.0) -> None:
    """An answer's slip, 48 tall; a wider one keeps its ends as they are and only its middle is stretched."""
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor

    slip = _picture("slip-brass" if gold else "slip-paper")
    if slip.isNull():
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#e2b757" if gold else CHIP))
        p.drawRoundedRect(QRectF(x, y, width, 48), 12, 12)
    elif width == 372:
        p.drawImage(QRectF(x - 10, y - 8, 392, 64), slip)
    else:
        end, wide, tall = 40.0, slip.width(), slip.height()
        cut, middle = end * wide / 392, width + 20 - 2 * end
        p.drawImage(QRectF(x - 10, y - 8, end, 64), slip, QRectF(0, 0, cut, tall))
        p.drawImage(QRectF(x - 10 + end, y - 8, middle, 64), slip, QRectF(cut, 0, wide - 2 * cut, tall))
        p.drawImage(QRectF(x - 10 + end + middle, y - 8, end, 64), slip, QRectF(wide - cut, 0, cut, tall))


def _spots(count: int, most: float = SLIP_MOST) -> tuple[float, float, list[tuple[float, float]]]:
    """How large the slips are, how wide (before they are made larger), and where each goes: up to eight in one column
    across the board, larger the fewer they are and level with the medallion; more than that in two even columns."""
    half = MOST_SHOWN // 2
    if count > half:
        half = (count + 1) // 2
        return 1.0, 372.0, [(424.0 + i // half * 396, 140.0 + i % half * 58) for i in range(count)]
    size = min(most, half / max(1, count))
    top = max(140.0, 300.0 - (count * 58 - 10) * size / 2)
    return size, 768.0 / size, [(424.0, top + i * 58 * size) for i in range(count)]


def _snug(pen, words: str, size: float, least: float, room: float, weight=None) -> tuple[str, float]:
    """Words on a slip made larger: back towards their usual size before any are cut to "…"."""
    while size - 0.5 >= least and pen.width(words, size, weight) > room:
        size -= 0.5
    return pen.short(words, size, room, weight), size


def _on_slip(pen, shown: str, who: str, room: float, wide: float, size: float):
    """The answer and who gave it, each as (words, size), and whether the name goes under the answer: on a slip made
    larger, when the two don't fit side by side, so a larger slip never shows less of an answer than a small one."""
    from PySide6.QtGui import QFont

    black = QFont.Weight.Black
    if pen.width(shown, 23, black) + 12 + pen.width(who, 19) <= room:
        return (shown, 23), (who, 19), False
    if size > 1:
        shown, big = _snug(pen, shown, 21, 23 / size, room, black)
        small = max(19 / size, min(14, big * 0.8))  # the name stays the smaller of the two
        return (shown, big), (pen.short(who, small, room), small), True
    who = pen.short(who, 19, max(120.0, wide * 0.3))
    return (pen.short(shown, 23, room - pen.width(who, 19) - 12, black), 23), (who, 19), False


def _laid(pen, rows: list[tuple[str, str, str]]):
    """The slips as large as they go with no answer cut that a smaller slip would show whole: the size, the width,
    where each goes and what each says. rows: (the answer, who gave it, its Leaves)."""
    from PySide6.QtGui import QFont

    for most in (SLIP_MOST, 1.75, 1.5, 1.25, 1.0):
        size, wide, spots = _spots(len(rows), most)
        rooms = [wide - 40 - (pen.width(badge, 22, QFont.Weight.Black) + 12 if badge else 0) for _a, _w, badge in rows]
        said = [_on_slip(pen, shown, who, room, wide, size) for (shown, who, _b), room in zip(rows, rooms)]
        if size <= 1 or all(words[0][0] == shown for words, (shown, _w, _b) in zip(said, rows)):
            break
    return size, wide, spots, said


def _rows(on, pen, v: dict[str, Any], settings: dict[str, Any], scored: bool) -> None:
    """The answers on their slips, sliding in one after another."""
    pays = settings.get("give_leaves", True)
    rows = (v.get("rows") or [])[:MOST_SHOWN]
    written = [(shown, "thrown out" if kind == "out" else f"{name} x{streak}" if streak > 1 else name,
                f"+{leaves}" if pays and scored and kind != "out" and leaves else "")
               for shown, name, _place, kind, leaves, streak in rows]
    size, wide, spots, said = _laid(pen, written)
    for i, ((_shown, _name, place, kind, _leaves, _streak), (x, y)) in enumerate(zip(rows, spots)):
        t = sg.ease_out((v["since"] - i * ROW_S) / POP_S) if "since" in v else 1.0
        if t <= 0:
            continue
        badge = written[i][2]
        on.part(f"answer {i}", (said[i], badge, place, kind, size, wide, pen.family),
                (x - 10 * size, y - 8 * size, x + (wide + 10) * size, y + 56 * size),
                functools.partial(_answer_slip, pen, said[i], badge, place, kind, size, wide, x, y),
                dx=40 * (1 - t), seen=t)


def _answer_slip(pen, said, badge: str, place: str, kind: str, size: float, wide: float, x: float, y: float, p,
                 seen: float) -> None:
    """One answer: brass for a gold one, paper for the rest, and a faint one with light words and a line through the
    answer for one thrown out."""
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QFont

    black, to_right = QFont.Weight.Black, Qt.AlignmentFlag.AlignRight
    gold, out = kind == "gold", kind == "out"
    ink, soft = QColor(OUT_INK if out else INK), QColor(OUT_INK if out else GOLD_INK if gold else INK_SOFT)
    pen = pen.on(p)
    p.translate(x, y)
    p.scale(size, size)
    p.setOpacity(seen * (0.22 if out else 1.0))
    _slip(p, 0, 0, gold, wide)
    p.setOpacity(seen * (0.6 if out else 1.0))
    sg.place_dot(p, 6, 17, place, 14)
    p.setOpacity(seen)
    room = wide - 40 - (pen.width(badge, 22, black) + 12 if badge else 0)
    (shown, big), (who, small), under = said
    top = 24 - (big + small) * 0.62  # the two lines, together in the middle of the slip
    line = QRectF(30, top, room, big * 1.24) if under else QRectF(30, 0, room, 48)
    pen.text(line, shown, big, ink, weight=black, fit=False)
    if out:
        p.fillRect(QRectF(30, line.center().y() + 1, pen.width(shown, big, black), 2 / size), ink)
    if under:
        pen.text(QRectF(30, line.bottom(), room, small * 1.24), who, small, soft, fit=False)
    else:
        pen.text(QRectF(30, 0, room, 48), who, small, soft, to_right, fit=False)
    if badge:
        pen.text(QRectF(wide - 140, 0, 130, 48), badge, 22, QColor(GOLD_INK if gold else "#2f6a1c"), to_right, black,
                 fit=False)


def _podium(on, pen, v: dict[str, Any], settings: dict[str, Any]) -> None:
    """The game's winners: first on brass, second and third on paper, each sliding in."""
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QFont

    winners = v.get("winners") or []
    _say(on, pen, "winners", QRectF(240, 132, 800, 60), "Winners" if winners else "Nobody scored this game", 44,
         QColor(GOLD), Qt.AlignmentFlag.AlignCenter, QFont.Weight.Black)
    for i, (name, place, leaves) in enumerate(winners[:3]):
        t = sg.ease_out((v["since"] - i * 0.25) / POP_S) if "since" in v else 1.0
        if t <= 0:
            continue
        total = f"{leaves:,}" if settings.get("give_leaves", True) else ""
        cx, cy = 640.0, 254.0 + i * 96
        on.part(f"winner {i}", (name, place, total, pen.family), (cx - 294, cy - 48, cx + 294, cy + 48),
                functools.partial(_winner_slip, pen, i, name, place, total, cx, cy), dy=30 * (1 - t), seen=t)


def _winner_slip(pen, i: int, name: str, place: str, total: str, cx: float, cy: float, p, seen: float) -> None:
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QFont

    black, pen = QFont.Weight.Black, pen.on(p)
    p.setOpacity(seen)
    p.translate(cx, cy)
    p.scale(1.5, 1.5)
    _slip(p, -186, -24, i == 0)
    sg.place_dot(p, -180, -7, place, 14)
    room = 300 - pen.width(total, 22, black)
    pen.text(QRectF(-156, -24, room, 48), pen.short(f"{('1st', '2nd', '3rd')[i]}  {name}", 23, room, black), 23,
             QColor(INK), weight=black, fit=False)
    pen.text(QRectF(46, -24, 130, 48), total, 22, QColor(GOLD_INK if i == 0 else "#2f6a1c"),
             Qt.AlignmentFlag.AlignRight, black, fit=False)


def _board(p, _seen: float) -> None:
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QColor, QPainterPath

    board = _picture("board")
    if board.isNull():  # the picture is missing: plain felt
        felt = QPainterPath()
        felt.addRoundedRect(QRectF(4, 4, W - 8, H - 8), 44, 44)
        p.fillPath(felt, QColor("#1c2f27"))
    else:
        p.drawImage(QRectF(0, 0, W, H), board)


def paint(v: dict[str, Any], settings: dict[str, Any], detail: float = 1.0):
    """The board at one moment, painted whole."""
    image, p = painted.canvas(W, H, detail)
    try:
        _draw(_Whole(p), v, settings)
    finally:  # a painter left open on a picture brings SprigCast down
        p.end()
    return image


def listed(parts: drawn.Parts, v: dict[str, Any], settings: dict[str, Any], detail: float = 1.0) -> drawn.Drawn:
    """The same board as a list the engine draws. `parts` keeps what holds still."""
    began = time.perf_counter()
    painted.brand_fonts()
    d = drawn.Drawn(W, H)
    on = _Listed(d, parts, detail)
    _draw(on, v, settings)
    parts.done()
    _slow(time.perf_counter() - began, on.painted, len(d.places), v)
    return d


SLOW_S, SLOW_EVERY_S = 0.05, 60.0  # a board that took this long is noted, at most this often
_SLOW = {"at": float("-inf"), "more": 0}


def _slow(took: float, painted_now: int, parts: int, v: dict[str, Any]) -> None:
    """Notes a board that was slow to draw (docs/log-lines.md): its thread holds Python's lock meanwhile."""
    if took < SLOW_S:
        return
    now = time.monotonic()
    if now - _SLOW["at"] < SLOW_EVERY_S:
        _SLOW["more"] += 1
        return
    more = f", and {_SLOW['more']} more since the last line" if _SLOW["more"] else ""
    log.info("letter race: drawing the board took %.0f ms (%s, %d of %d parts painted%s)", took * 1000, v.get("state"),
             painted_now, parts, more)
    _SLOW.update(at=now, more=0)


def _draw(on, v: dict[str, Any], settings: dict[str, Any]) -> None:
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QFont

    pen = Pen(None, settings)
    black, center, right_side = QFont.Weight.Black, Qt.AlignmentFlag.AlignCenter, Qt.AlignmentFlag.AlignRight
    if not _BARE:
        on.part("board", "", (0, 0, W, H), _board)
    state, count = v.get("state"), v.get("count", 0)
    mode, of = v.get("mode") or "classic", v.get("round")
    last = bool(of) and of[0] >= of[1]
    right = {"answering": f"{v.get('left', '')} left", "review": f"Scores in {v.get('left', '')}",
             "done": f"{'Winners' if last else 'Next round'} in {v.get('next', '')}",
             "over": f"New game in {v.get('next', '')}"}.get(state, "")
    if of and state in ("answering", "review", "done"):
        right = f"Round {of[0]} of {of[1]} · {right}"
    ask = {"many": f"Type up to {MANY_EACH} answers that start with", "longest": "Type your longest answer that starts with",
           "fastest": "Be quick: type one answer that starts with"}.get(mode, "Type one answer that starts with")
    bottom = {"answering": f"{ask} {v.get('letter', '')}",
              "review": "Moderators: !nope <answer> throws one out"}.get(state, "")
    if "spin" in v and v["spin"] < SPIN_S:
        bottom = "Here comes the letter..."
    _say(on, pen, "title", QRectF(80, 44, 620, 62), str(settings.get("title") or "Letter Race"), 46,
         QColor(GOLD), weight=black)
    if right:
        _say(on, pen, "right", QRectF(720, 52, 480, 48), right, 28, pen.text_color, right_side)
    playing = state in ("answering", "review", "done", "waiting")
    area = QRectF(430, 124, 770, 500)
    note = ""
    if playing and v.get("letter"):
        _letter(on, pen, v)
    if state == "answering":
        words = f"{count} answer{'' if count == 1 else 's'} so far" if count else "Be the first to answer"
        _say(on, pen, "answers so far", QRectF(area.x(), area.y() + 8, area.width(), 48), words, 38,
             pen.accent, weight=black)
        tip = {"fastest": "Answers show when time's up. The first three win the most.",
               "longest": "Answers show when time's up. The longest one wins the most.",
               "many": "Answers show when time's up. Each one nobody else gives wins the most."}.get(
                   mode, "Answers show when time's up. One nobody else gives wins the most.")
        _say(on, pen, "tip", QRectF(area.x(), area.y() + 58, area.width(), 34), tip, 21, pen.dim)
        _names(on, pen, v, area)
    elif playing:
        rows = v.get("rows") or []
        if not rows:
            _say(on, pen, "no answers", QRectF(area.x(), area.y() + 180, area.width(), 60),
                 "No answers this round", 34, pen.dim, center)
        _rows(on, pen, v, settings, state != "review")
        gold = {"fastest": "Gold: the first three", "longest": "Gold: the longest answer"}.get(
            mode, "Gold: nobody else said it")
        foot = [gold] if any(r[3] == "gold" for r in rows) else []
        if v.get("more"):
            foot.append(f"and {v['more']} more")
        if state == "waiting":
            bottom = "Next round when you start it"
        note = " · ".join(foot)
    elif state == "over":
        _podium(on, pen, v, settings)
    else:
        letter = v.get("letter") or "L"
        on.part("coin", (letter, pen.family), (W / 2 - 150, 150, W / 2 + 150, 450),
                lambda p, _seen: _medallion(p, pen.on(p), letter, W / 2, 300, 300))
        words = "Start a round to play again" if state == "paused" else "Starts when you go live"
        if state == "paused":
            _say(on, pen, "game over", QRectF(240, 462, 800, 56), "Game over", 40, QColor(GOLD), center,
                 black)
        _say(on, pen, "waits", QRectF(240, 520 if state == "paused" else 480, 800, 50), words, 30,
             pen.text_color, center, black)
    if note:
        _say(on, pen, "note", QRectF(820, 612, 380, 44), note, 22, pen.dim, right_side)
    if bottom:
        _say(on, pen, "bottom", QRectF(80, 612, 720 if note else 1120, 44), bottom, 24, pen.dim,
             weight=QFont.Weight.DemiBold)


def sample_view() -> dict[str, Any]:
    rows = [("Beaver", "Budling", "kick", "gold", 25, 0), ("Bat", "Hootlet", "youtube", "gold", 20, 2),
            ("Bison", "Kettlekit", "twitch", "gold", 20, 0), ("Bobcat", "Ivy", "kick", "gold", 20, 0),
            ("Bear", "Moplet", "twitch", "plain", 8, 0), ("Bear", "Fernbeetle", "twitch", "plain", 8, 0)]
    return {"state": "done", "letter": "B", "category": "An animal", "count": 6, "rows": rows, "next": "0:07",
            "more": 0, "top": []}


@register(KIND)
class LetterRaceSource(Source):
    label = "Letter Race"
    defaults = {"categories": CATEGORIES, "answer_s": 40, "review_s": 10, "auto_restart": True, "next_s": 8,
                "check_answers": True, "hard_letters": False,
                "mode": "classic", "endless": True, "rounds": 5, "winner_leaves": 50, "fast_bonus": 5, "streak_bonus": 5,
                "sounds": True, "sound_level": 80,
                "on_screen": showing.STAY, "only_live": True, "hide_idle": False, **sg.PLACE_DEFAULTS, "give_leaves": True, "unique_leaves": 20, "shared_leaves": 8,
                "monthly_reset": True, "say_rounds": True, "say_winner": True, "title": "Letter Race",
                **sg.LOOK_DEFAULTS}
    ranges = {"answer_s": (10, 600, 5, "s"), "review_s": (0, 120, 1, "s"), "next_s": (3, 300, 1, "s"),
              "unique_leaves": (0, 10_000, 1, " leaves"), "shared_leaves": (0, 10_000, 1, " leaves"),
              "rounds": (1, 50, 1, ""), "winner_leaves": (0, 100_000, 1, " leaves"),
              "fast_bonus": (0, 10_000, 1, " leaves"), "streak_bonus": (0, 10_000, 1, " leaves"),
              "sound_level": (0, 200, 5, "%")}
    labels = {"categories": "", "mode": "", "answer_s": "Answer Time", "review_s": "Review Time",
              "auto_restart": "Restart on Its Own", "next_s": "Pause Between Rounds", "only_live": "Only While Live", "hide_idle": "Hide When Not Playing",
              "check_answers": "Check Answers", "hard_letters": "Hard Letters",
              "endless": "Endless Rounds", "rounds": "Rounds per Game", "winner_leaves": "The Winner", "fast_bonus": "Fastest",
              "streak_bonus": "Streak", "on_screen": showing.LABEL, "sounds": "Sounds", "sound_level": "Sound Level",
              **sg.PLACE_LABELS, "give_leaves": "Give Leaves", "unique_leaves": "A Unique Answer",
              "shared_leaves": "A Shared Answer", "monthly_reset": "Reset Board Each Month",
              "say_rounds": "Each Round", "say_winner": "The Month's Winner", "title": "Title"}
    long_text = ("categories",)
    # (Petal's games drawing) categories as small tiles; a press edits one in a card under them (app/word_tiles.py)
    word_tiles = {"categories": {"across": 3, "columns": ("Category", "Right Answers"), "least": 1}}
    choices = {"mode": MODES, "on_screen": showing.OVERLAY}
    shows_when = {"rounds": ("endless", (False,)), "next_s": ("auto_restart", (True,)), "unique_leaves": ("give_leaves", (True,)),
                  "shared_leaves": ("give_leaves", (True,)), "fast_bonus": ("give_leaves", (True,)),
                  "streak_bonus": ("give_leaves", (True,)), "winner_leaves": ("give_leaves", (True,)),
                  "sound_level": ("sounds", (True,))}
    cards = (("Game", ("mode", "endless", "rounds", "categories", "check_answers", "hard_letters", "answer_s", "review_s",
                       "auto_restart", "next_s", "only_live")),
             ("Chat", ("play_twitch", "play_youtube", "play_kick", "give_leaves", "unique_leaves", "shared_leaves",
                       "fast_bonus", "streak_bonus", "winner_leaves", "say_rounds")),
             ("Sound", ("sounds", "sound_level")),
             ("This Month", ("monthly_reset", "say_winner")),
             ("Board", ("on_screen", "hide_idle", "title", "accent_color", "text_color", "font")))
    # (user 2026-12-27 "looks better", Petal's games drawing letterrace-settings) short steps of cards: the way to
    # play as four cards and where chat plays on Quick Start, then a step for each thing a streamer changes. The
    # pop-up draws the cards (app/step_cards.py). No grey lines under rows: a number's meaning is its unit.
    step_tabs = {"Quick Start": "Start", "Rounds": "Rounds", "Categories": "Words", "Leaves": "Leaves",
                 "Sound and Chat": "Sound", "Leaderboard": "Board", "Pick a Look": "Look"}
    steps = (("Quick Start", ("mode", "on_screen", "only_live", "play_twitch", "play_youtube", "play_kick", "play_tiktok")),
             ("Rounds", ("answer_s", "review_s", "endless", "rounds", "auto_restart", "next_s", "check_answers",
                         "hard_letters")),
             ("Categories", ("categories",)),
             ("Leaves", ("give_leaves", "unique_leaves", "shared_leaves", "fast_bonus", "streak_bonus",
                         "winner_leaves")),
             ("Sound and Chat", ("sounds", "sound_level", "say_rounds", "say_winner")),
             ("Leaderboard", ("monthly_reset",)),
             ("Pick a Look", ("hide_idle", "title", "accent_color", "text_color", "font")))
    step_bars = {"mode": "Way to Play", "play_twitch": "Chat Plays", "answer_s": "Rounds", "check_answers": "Extras",
                 "give_leaves": "Leaves", "fast_bonus": "Bonuses", "sounds": "Sound", "say_rounds": "Chat Lines"}
    pick_cards = {"mode": {"classic": ("star", "Nobody Else Said It"), "fastest": ("stopwatch", "Quick Answers Win"),
                           "many": ("checklist", "As Many as You Can"), "longest": ("type", "Long Words Win")}}
    place_cards = ("play_twitch", "play_youtube", "play_kick", "play_tiktok")
    switch_cards = {"check_answers": "shield", "hard_letters": "dice"}
    sleeps = True
    keeps_picture = True
    sharp = True
    own_sprig = (W, H)
    own_sprig_corner = "top_left"
    own_sprig_height = 0.5
    channel_order = painted.Frame.channel_order

    @classmethod
    def sample(cls, settings: dict[str, Any], detail: float = 1.0):
        return paint(sample_view(), {**cls.defaults, **settings}, detail)

    def __init__(self, source_id: str, settings: dict[str, Any]):
        super().__init__(source_id, settings)
        self._frame = painted.Frame()
        self._card = painted.Aside(self._frame)
        self._parts = drawn.Parts()  # the board's parts, kept between pictures (the engine draws them)
        self.status = "ok"
        self._heard = GAME.cues[-1][0] if GAME.cues else 0  # a moment from before this leaf came isn't played
        self._playing: list[list] = []  # [sound, at] playing now (mixer thread)
        self._quiet: np.ndarray | None = None
        if {**self.defaults, **settings}.get("sounds", True) and not showing.chat_only(settings):
            sounds.warm(False)

    @property
    def size(self) -> tuple[int, int]:
        return W, H

    def update(self, settings: dict[str, Any]) -> None:
        super().update(settings)
        self._card.forget()
        if {**self.defaults, **settings}.get("sounds", True) and not showing.chat_only(settings):
            sounds.warm(False)

    def read_block(self, count: int) -> np.ndarray:
        """Its sounds (mixer thread): each new moment of the game once (GAME.cues). They are Word Bloom's soft tones,
        made by word_bloom_sound on a thread of its own: one not ready yet is skipped, nothing is made here."""
        cues = GAME.cues
        if cues and cues[-1][0] != self._heard:
            settings = {**self.defaults, **self.settings}
            if settings.get("sounds", True) and not showing.chat_only(settings):
                level = community.number(settings, "sound_level", 80, 0, 200) / 100
                for seq, name in cues:
                    sound = sounds.sfx(name) if seq > self._heard else None
                    if sound is not None:
                        self._playing.append([sound * level if level != 1.0 else sound, 0])
            self._heard = cues[-1][0]
        if not self._playing:
            if self._quiet is None or len(self._quiet) != count:
                self._quiet = np.zeros((count, 2), dtype=np.float32)
            return self._quiet
        block = np.zeros((count, 2), dtype=np.float32)
        for playing in self._playing:
            sound, at = playing
            part = sound[at:at + count]
            block[:len(part)] += part
            playing[1] = at + count
        self._playing = [p for p in self._playing if p[1] < len(p[0])][-6:]
        return block

    def sleep(self) -> None:
        self._frame.release()
        self._parts = drawn.Parts()

    def video_frame(self) -> np.ndarray | None:
        if showing.chat_only(self.settings):
            return showing.nothing(self, W, H)
        shown = view(time.monotonic())
        look = paint
        if drawn.wanted():
            look, shown["listed"] = functools.partial(listed, self._parts), True  # (in its key: the other way repaints)
        return sg.show_card(self, shown, shown["state"] not in ("stopped", "paused"), look, W, H)


sg.controls(KIND, "Letter Race", ACTIONS, LetterRaceSource.defaults)


# The Leaderboard step in its settings, and Back Up, Restore and Clear Data in the pop-up's foot (user 2026-12-27:
# "a leaderboard within the plugin option", "all data should have a backup or clear option") --------------------

def board_rows() -> list[tuple]:
    """This month's board, best first: who, their Leaves, and the rounds they scored in."""
    return [(row.get("name", ""), f"{int(row.get('score', 0)):,}", f"{int(row.get('plays', 0)):,}")
            for _key, row in BOARD.ranked()]


def past_winners() -> list[tuple]:
    return [(community.month_name(w.get("month", "")), w.get("name", ""), f"{int(w.get('score', 0)):,} Leaves")
            for w in reversed(BOARD.winners)]


def reset_month_now() -> None:
    """Reset Now: this month's scores start again (nobody is made the month's winner; past winners stay)."""
    BOARD.rows = {}
    BOARD.save()
    GAME.version += 1


def clear_board() -> None:
    """Clear Data: the scores, bests and past winners go; the answers the streamer let in with !yes stay."""
    BOARD.rows, BOARD.best, BOARD.winners = {}, {}, []
    BOARD.save()
    GAME.version += 1


if hasattr(community, "Leaderboard"):  # the shared plugin pop-up draws it
    LetterRaceSource.leaderboard = community.Leaderboard("Leaderboard", ("Leaves", "Rounds"), board_rows, past_winners,
                                                         reset_month_now, files=("letter_race.json",),
                                                         clear=clear_board)
