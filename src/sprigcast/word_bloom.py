"""Word Bloom's rules: the word list, levels, finds and the boards (no Qt here, so it tests fast).

A level is a bloom of 5 to 8 letters on petals. Chat finds the words hidden in it: every word of 3 letters or more
that those letters spell, each in its own row of empty boxes. The first viewer to type a word fills its row and gets
a Leaf for each letter (the bloom word, all the letters, gives double). One petal starts hidden and opens halfway
(or when a find uses its letter); blooms of 7 and 8 petals hide two, and the second opens three quarters in. One
row each level is the golden word (triple), and every find in the last 20 seconds of a timed level gives double.
A viewer's third find in a level puts them on a roll (a few Leaves more). A real word the letters spell that has no
row is a bonus word (1 Leaf, once a level); a real word one letter off only makes the flower wobble. Every 10th
level is a boss level: a petal more, half as long again, and everyone's Leaves doubled when chat passes it.
The group has a goal (most of the Leaves on the board): reach it and the level passes with 1 star, more found
gives 2, all of them 3, and the stars skip levels ahead. A level runs out of time (or never does), and the next one
starts on its own after a short pause, or when the streamer says (Restart On Its Own off).

Boards: this month's (letters found this month, starts again on the 1st) and each viewer's best round ever (their
single highest score in one level, never summed and never reset), kept per Twitch account like the other plugins.
"""

from __future__ import annotations

import datetime
import gzip
import hashlib
import random
import threading
from collections import Counter
from pathlib import Path
from typing import Any, Callable

from sprigcast.word_bloom_words import card_words

WORDS_FILE = Path(__file__).resolve().parent / "store" / "assets" / "word_bloom" / "words.txt.gz"
MOST_SLOTS = 16
FEWEST_SLOTS = 5
MAX_LETTERS = 8
WAIT_DEFAULT = 0  # seconds a viewer waits after a find. 0: every quick answer counts (a wait drops the words typed in it)
LEVEL_S_DEFAULT = 180
NEXT_S_DEFAULT = 12  # the pause between levels (the result shows)
GOAL_SHARE = 0.6
TWO_STARS = 0.8
ROUND_ROWS = 5
TIE_S = 1.5  # chat reaches SprigCast later from some places than others: the same word this soon after shares the find
FEED_ROWS = 4
TWO_BUDS_FROM = 7  # blooms this big hide two petals
GOLDEN_TIMES = 3  # the golden word's Leaves
RUSH_S = 20  # every find this close to the end of a timed level gives double
RUSH_TIMES = 2
STREAK_AT = 3  # a viewer's finds in one level that put them on a roll
STREAK_BONUS = 3  # the Leaves that gives, once a level
BONUS_LEAVES = 1  # a real word the letters spell that isn't a row
PASS_BONUS_DEFAULT = 2  # Leaves more for each word a viewer found in a level that chat passed in time
BOSS_EVERY = 10
BOSS_TIME = 1.5  # a boss level's clock, times the usual
BOSS_TIMES = 2  # everyone's Leaves when chat passes it
WOBBLE_EVERY_S = 1.5  # the flower wobbles for a near miss no more often than this
CUES_KEPT = 24
IDLE_S_DEFAULT = 120  # no guess for this long: a timed level's clock waits until someone guesses
WORD_MARKS = (25, 50, 100, 250, 500, 1000, 2500, 5000, 10000)  # words found ever: each is said once
BEST_WORTH_SAYING = 10  # a new best round is said from this many Leaves
LATE_SHARE = 0.75  # the second hidden petal opens this far in (time, or words found)
TRICK_FROM = 4  # the first level with a trick petal: a letter on the bloom that is in none of its words
# Leaves more for each of these in a word (Rare Letters): the letters that are rare in that language
LETTER_LEAVES = {"j": 2, "q": 2, "x": 2, "z": 2}
RARE_LETTERS = {"en": "jqxz", "es": "kwxñ", "fr": "kwxy"}


def letter_leaves(word: str) -> int:
    return 2 * sum(1 for c in word if c in RARE_LETTERS.get(_LANGUAGE, "jqxz"))
RUN_MOST = 5  # a level streak's bonus stops growing here: Leaves for every finder, one more per level in a row
# Difficulty: the share of the board's Leaves that passes the level, and how many petals start hidden (None: one,
# and two on blooms of 7 and 8). Picking one in the settings also fills in Level Time (DIFFICULTY_TIME), which
# can be typed over afterwards.
DIFFICULTY = {"relaxed": (0.5, 0), "normal": (GOAL_SHARE, None), "hard": (0.7, 2)}
DIFFICULTY_TIME = {"relaxed": 240, "normal": LEVEL_S_DEFAULT, "hard": 120}


def difficulty(settings: dict) -> tuple[float, "int | None"]:
    return DIFFICULTY.get(str(settings.get("difficulty") or "normal"), DIFFICULTY["normal"])


def trick_letter(root: str, every: frozenset[str], rng: random.Random) -> str:
    """A letter for the trick petal: not in the bloom word, and one that makes few real words with its letters
    (so a viewer is rarely turned away for a real word they can see)."""
    letters, has, most = set(root), Counter(root), len(root) + 1
    made = {c: 0 for c in ALPHABET.get(_LANGUAGE, ALPHABET["en"]) if c not in letters}
    for word in every:  # one walk of the list (this runs on the window's thread as a level starts)
        if len(word) > most:
            continue
        extra = set(word) - letters
        if len(extra) == 1 and not Counter(word) - has - Counter(extra):
            made[next(iter(extra))] += 1
    if not made:
        return ""
    # not always the giveaways: an everyday letter is picked when it makes about as few words as the rarest do
    plain = {c: n for c, n in made.items() if c not in RARE_LETTERS.get(_LANGUAGE, "jqxz")}
    pool = plain or made
    fewest = min(pool.values())
    return rng.choice(sorted(c for c, n in pool.items() if n <= fewest + 2))

# Words that never come up as a row, a bloom word or a bonus word, and so are never asked of chat: the ones a
# platform's own filters (or a channel's Auto Mod) would delete or strike a viewer for typing.
NEVER = frozenset("""abortion anuses behead beheaded beheads bondage booty buggers chink chinked chinking chinks cripple
crippled cripples crotch crotches enema enemas feces fetishes fondle fondled fondles fondling gassed gayer gayest genital
genitals genocide groin groins groped harlot harlots heroins homicide hornier horniest junkie junkies lesbian lesbians
lynch lynched lynches lynching massacre midget midgets molested molests nuder nudest opium oriental pussies pussiest
queered queerer queerest queering raping rapists retarded slaved slavery sodomy sperms spunk strangle suicidal suicides
testes testicle urinate urinated urinates virgin virgins vomited vomiting vomits""".split())

_LOCK = threading.Lock()
_WORDS: dict[str, tuple[frozenset[str], frozenset[str], frozenset[str]]] = {}
_SHOWN: dict[str, dict[str, str]] = {}  # per language: a word typed without accents -> its real spelling
# The languages the game plays in. English is SCOWL (words.txt.gz); the others are built by
# tools/word_bloom_words/build.py (words-<code>.txt.gz), their rude words taken out there.
LANGUAGES = {"en": "English", "es": "Español", "fr": "Français"}
ALPHABET = {"en": "abcdefghijklmnopqrstuvwxyz", "es": "abcdefghijklmnopqrstuvwxyzñ", "fr": "abcdefghijklmnopqrstuvwxyz"}
_LANGUAGE = "en"


def set_language(code: str) -> bool:
    """The language the game plays in from now on (one game, so one language at a time). True when it changed."""
    global _LANGUAGE
    code = code if code in LANGUAGES else "en"
    changed, _LANGUAGE = code != _LANGUAGE, code
    return changed


def language() -> str:
    return _LANGUAGE


def fold(word: str) -> str:
    """A word as chat types it without accents: "café" and "cafe" are the same guess. ñ stays its own letter
    (año is not ano), œ and æ become oe and ae."""
    if word.isascii():
        return word
    import unicodedata

    word = word.replace("œ", "oe").replace("æ", "ae")
    return "".join(c if c == "ñ" else "".join(x for x in unicodedata.normalize("NFD", c) if not unicodedata.combining(x))
                   for c in word)


def shown(word: str) -> str:
    """The word's real spelling, accents and all (for showing it), from how it's typed."""
    return _SHOWN.get(_LANGUAGE, {}).get(word, word)


def _read_words() -> tuple[frozenset[str], frozenset[str], frozenset[str]]:
    code = _LANGUAGE
    with _LOCK:
        if code not in _WORDS:
            easy, rest, more = set(), set(), set()
            file = WORDS_FILE if code == "en" else WORDS_FILE.with_name(f"words-{code}.txt.gz")
            try:
                text = gzip.decompress(file.read_bytes()).decode("utf-8")
            except OSError:
                text = ""
            into, real = easy, {}
            for line in text.split("\n"):
                if line == "#":
                    into = rest
                elif line == "+":
                    into = more
                elif line:
                    word, _tab, accented = line.partition("\t")
                    if code != "en" or word not in NEVER:
                        into.add(word)
                        if accented:
                            real[word] = accented
            _SHOWN[code] = real
            _WORDS[code] = (frozenset(easy), frozenset(easy | rest), frozenset(easy | rest | more))
        return _WORDS[code]


def words() -> tuple[frozenset[str], frozenset[str]]:
    """(familiar words, all words): the familiar ones are the bloom words; any of all can be a row."""
    return _read_words()[:2]


def accepted() -> frozenset[str]:
    """Every word a guess can be: the rows' words and the rarer real ones (never a row: too hard to ask for, but a
    viewer who knows one gets a bonus word for it)."""
    return _read_words()[2]


def letters_for(level: int) -> int:
    """How many petals a level has: 5 at first, up to 8."""
    return 5 if level <= 5 else 6 if level <= 15 else 7 if level <= 40 else 8


# What a word is worth, by how hard it is to find: longer words give more than a Leaf a letter, and a word outside
# the familiar ones (the rarer half of the list) gives a little more again. The bloom word gives double.
LENGTH_LEAVES = {3: 3, 4: 4, 5: 6, 6: 8, 7: 11, 8: 14}
RARE_LEAVES = 2


def points(word: str, root: str = "") -> int:
    """A word's Leaves by its difficulty (length, and whether it's a familiar word), doubled for the bloom word."""
    easy, _every = words()
    base = LENGTH_LEAVES.get(len(word), len(word)) + (0 if word in easy or not easy else RARE_LEAVES)
    return base * (2 if root and len(word) == len(root) else 1)


def is_boss(number: int) -> bool:
    return number > 0 and number % BOSS_EVERY == 0


def after(number: int, stars: int) -> int:
    """The level after `number` passed with `stars`: that many ahead, but never past a boss level."""
    boss = (number // BOSS_EVERY + 1) * BOSS_EVERY
    return min(number + max(1, stars), boss)


def _inside(root: str, every: frozenset[str], most: int) -> list[str]:
    """The words of `every`, `most` letters at longest, that the letters of `root` spell (each letter used once).
    This walks the whole word list, and it runs on the window's thread when a level starts (it held the window
    365 ms at go-live on an old Mac: Maple 2026-12-26), so nearly every word is turned away by the cheapest look:
    its letters aren't all among the root's. Only the few that are left are counted letter by letter."""
    letters, twice = set(root), len(set(root)) < len(root)
    out = []
    for word in every:
        if len(word) > most or not letters.issuperset(word):
            continue
        if len(set(word)) == len(word) or (twice and not Counter(word) - Counter(root)):
            out.append(word)  # no letter twice, or the root has that many of it
    return out


def rows_of(root: str, every: frozenset[str], blocked: set[str] = frozenset(),
            easy: frozenset[str] = frozenset()) -> list[str]:
    """The words a bloom hides: 3+ letters (3-letter ones only from the familiar words, so no odd short ones),
    longest kept first when there are too many, shown short to long."""
    found = [w for w in _inside(root, every, len(root))
             if w not in blocked and (len(w) > 3 or not easy or w in easy)]
    found.sort(key=lambda w: (-len(w), w))
    kept = found[:MOST_SLOTS]
    if root not in kept and root in found:
        kept[-1] = root
    return sorted(kept, key=lambda w: (len(w), w))


def roots_of(size: int, blocked: set[str] = frozenset()) -> list[str]:
    easy, _every = words()
    return sorted(w for w in easy if len(w) == size and len(set(w)) >= size - 1 and w not in blocked)


def deal(size: int, deck: dict | None, rng: random.Random, blocked: set[str] = frozenset()) -> str | None:
    """The next bloom word of this size from the deck: every word comes up once, in a shuffled order, before any
    comes back (then a new order). deck = {"<size>": [seed, next]}, kept in the board's file."""
    roots = roots_of(size, blocked)
    if not roots:
        return None
    if deck is None:
        return rng.choice(roots)
    seed, at = deck.get(str(size)) or [rng.randrange(1 << 30), 0]
    if at >= len(roots):
        seed, at = rng.randrange(1 << 30), 0
    order = roots[:]
    random.Random(seed).shuffle(order)
    deck[str(size)] = [seed, at + 1]
    return order[at]


DAILY_SIZE = 7  # the Daily Bloom's petals: the same on every stream that day


def today() -> str:
    """The Daily Bloom's day: the date in UTC, so every stream in the world shares it."""
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")


def daily_root(day: str) -> str | None:
    """The day's bloom word, the same in every SprigCast and on the global board (integrations/wordbloom-board
    board.js dailyRoot picks it the same way): a familiar word of DAILY_SIZE letters by a hash of the day."""
    roots = roots_of(DAILY_SIZE)
    if not roots:
        return None
    pick = int.from_bytes(hashlib.sha256(f"wordbloom-daily:{day}".encode()).digest()[:4], "big")
    return roots[pick % len(roots)]


def make_daily(number: int, day: str, blocked: set[str] = frozenset()) -> "Level | None":
    """The Daily Bloom: the day's word, its petals in the day's order, the same rows everywhere (None when the
    streamer has blocked a word of it: they play a normal level instead)."""
    if _LANGUAGE != "en":
        return None  # the day's word is one list for every stream and the global board: English
    root = daily_root(day)
    easy, every = words()
    if not root or root in blocked:
        return None
    rows = rows_of(root, every, blocked, easy)
    rng = random.Random(f"wordbloom-daily:{day}")
    letters = list(root)
    while "".join(letters) == root:
        rng.shuffle(letters)
    level = Level(number, root, letters, rows, rng.sample(range(len(letters)), 2 if len(letters) >= TWO_BUDS_FROM else 1))
    level.daily = day
    level.blocked = frozenset(blocked)
    return level


def make_level(number: int, rng: random.Random | None = None, blocked: set[str] = frozenset(),
               tries: int = 60, deck: dict | None = None, boss: bool = False, buds: int | None = None,
               trick: bool = False) -> "Level | None":
    """A new level: a familiar word of the level's size (its letters shuffled) with enough words inside it. A boss
    level has a petal more and the fullest board of a few words dealt."""
    rng = rng or random.Random()
    easy, every = words()
    size = min(MAX_LETTERS, letters_for(number) + 1) if boss else letters_for(number)
    if not roots_of(size, blocked):
        return None
    best = None
    for n in range(tries):
        root = deal(size, deck, rng, blocked)
        rows = rows_of(root, every, blocked, easy)
        if best is None or len(rows) > len(best[1]):
            best = (root, rows)
        if len(best[1]) >= (MOST_SLOTS if boss and n < 7 else FEWEST_SLOTS):
            break
    root, rows = best
    letters = list(root)
    while True:
        rng.shuffle(letters)
        if "".join(letters) != root or len(set(letters)) == 1:
            break
    if buds is None:
        buds = 2 if len(letters) >= TWO_BUDS_FROM else 1
    hidden = rng.sample(range(len(letters)), max(0, min(buds, len(letters) - 3)))
    level = Level(number, root, letters, rows, hidden)
    if trick and number >= TRICK_FROM and len(letters) < MAX_LETTERS:
        extra = trick_letter(root, every, rng)
        if extra:  # the trick petal takes a place among the others (the hidden ones keep theirs)
            at = rng.randrange(len(letters) + 1)
            level.letters.insert(at, extra)
            level.hiddens = [i + (i >= at) for i in level.hiddens]
            level.trick = at
    level.boss = boss
    level.blocked = frozenset(blocked)
    return level


class Level:
    def __init__(self, number: int, root: str, letters: list[str], rows: list[str], hidden: "int | list[int]"):
        self.number = number
        self.root = root
        self.letters = letters
        self.rows = rows
        # the petals still hidden (indexes in letters), in the order they open
        self.hiddens: list[int] = [hidden] if isinstance(hidden, int) else list(hidden)
        self.hiddens = [i for i in self.hiddens if 0 <= i < len(letters)]
        self.golden = ""  # the row that gives triple ("" for none)
        self.boss = False
        self.daily = ""  # the Daily Bloom's day ("" for a normal level)
        self.trick = -1  # the trick petal (index in letters): its letter is in no word. -1 for none
        self.goal_share = GOAL_SHARE  # the share of the board's Leaves that passes the level (Difficulty)
        self.letter_bonus = False  # Rare Letters Give More
        self.blocked: frozenset[str] = frozenset()
        self.bonus: dict[str, str] = {}  # bonus words found (real words with no row) -> who
        self.more_time = 0  # times the clock ran out short of the goal and started again on this same board
        self.found: dict[str, dict] = {}  # word -> {"key", "name", "platform", "leaves"}
        self.started = 0.0
        self.ends: float | None = None  # None: no time limit
        self.scores: dict[str, dict] = {}  # this round: key -> {"name", "leaves", "words"}

    def kept(self, now: float) -> dict:
        """The level as plain values (the board's file): it comes back as it was after the stream, or SprigCast,
        stops and starts."""
        return {"number": self.number, "root": self.root, "letters": list(self.letters), "rows": list(self.rows),
                "hiddens": list(self.hiddens), "golden": self.golden, "boss": self.boss, "daily": self.daily,
                "found": {w: {**row, "at": -99.0} for w, row in self.found.items()}, "bonus": dict(self.bonus),
                "scores": {k: dict(row) for k, row in self.scores.items()}, "more_time": self.more_time,
                "trick": self.trick, "goal_share": self.goal_share, "letter_bonus": self.letter_bonus,
                "played": max(0.0, now - self.started),
                "left": None if self.ends is None else max(0.0, self.ends - now)}

    @classmethod
    def from_kept(cls, data: dict, now: float, blocked: set[str] = frozenset()) -> "Level | None":
        """A kept level back, or None when it can't be played now (damaged, or a word of it is blocked since)."""
        try:
            root, letters, rows = str(data["root"]), [str(c) for c in data["letters"]], [str(w) for w in data["rows"]]
            trick = int(data.get("trick", -1))
            real = [c for i, c in enumerate(letters) if i != trick]
            if sorted(real) != sorted(root) or root not in rows or any(w in blocked for w in rows):
                return None
            level = cls(int(data["number"]), root, letters, rows, [int(i) for i in data.get("hiddens") or []])
            level.golden = str(data.get("golden") or "") if data.get("golden") in rows else ""
            level.boss, level.blocked = bool(data.get("boss")), frozenset(blocked)
            level.daily = str(data.get("daily") or "")
            level.trick = trick if 0 <= trick < len(letters) else -1
            level.hiddens = [i for i in level.hiddens if i != level.trick]
            level.goal_share = min(0.9, max(0.3, float(data.get("goal_share") or GOAL_SHARE)))
            level.letter_bonus = bool(data.get("letter_bonus"))
            level.found = {w: dict(row) for w, row in (data.get("found") or {}).items() if w in rows}
            level.bonus = {str(w): str(n) for w, n in (data.get("bonus") or {}).items()}
            level.scores = {str(k): dict(row) for k, row in (data.get("scores") or {}).items()}
            level.more_time = int(data.get("more_time") or 0)
            level.started = now - float(data.get("played") or 0.0)
            level.ends = None if data.get("left") is None else now + float(data["left"])
            return level
        except (KeyError, TypeError, ValueError):
            return None

    def hint_of(self, word: str, now: float) -> dict | None:
        """The hint on a word while its lock holds (only that viewer can answer it), else None."""
        hint = getattr(self, "hints", {}).get(word)
        return hint if hint and word not in self.found and hint["until"] > now else None

    def hint_for(self, key: str, now: float) -> str:
        """The word locked to this viewer now ("" for none)."""
        for word, hint in getattr(self, "hints", {}).items():
            if hint["key"] == key and word not in self.found and hint["until"] > now:
                return word
        return ""

    def hint_room(self, key: str, now: float) -> bool:
        """Is there a hint to give this viewer: another letter of their word, or a word nobody holds?"""
        mine = self.hint_for(key, now)
        if mine:
            return len(self.hints[mine]["shown"]) < len(mine) - 1
        return any(w not in self.found and w != self.root and self.hint_of(w, now) is None for w in self.rows)

    def give_hint(self, key: str, name: str, now: float, lock_s: float, rng: random.Random) -> dict | None:
        """A hint: one more letter shows in a word, and the word is this viewer's alone for `lock_s`. Their own
        locked word gets the next letter; otherwise a word nobody found or holds (never the bloom word). The hint
        ({"word", "shown", "new"}) or None when there's nothing to give."""
        if not hasattr(self, "hints"):
            self.hints = {}
        word = self.hint_for(key, now)
        new = not word
        if new:
            free = [w for w in self.rows if w not in self.found and w != self.root and self.hint_of(w, now) is None]
            if not free:
                return None
            word = rng.choice(free)
            shown = list((self.hints.get(word) or {}).get("shown") or [])  # an old hint's letters stay showing
        else:
            shown = list(self.hints[word]["shown"])
        left = [i for i in range(len(word)) if i not in shown]
        if len(left) <= 1:
            if not new:
                return None
        else:
            shown.append(rng.choice(left))
        self.hints[word] = {"key": key, "name": name, "shown": sorted(shown), "until": now + max(5.0, lock_s)}
        return {"word": word, "shown": sorted(shown), "new": new}

    def open_letter(self, now: float, rng: random.Random) -> dict | None:
        """One more letter shows in a word still to find, for everyone (nobody holds the word): a word with letters
        showing already gets the next, else any free word (never the bloom word, nor one a viewer holds). Always
        leaves a letter hidden. {"word", "shown"} or None when there's nothing to show."""
        if not hasattr(self, "hints"):
            self.hints = {}
        free = [w for w in self.rows if w not in self.found and w != self.root and self.hint_of(w, now) is None
                and len((self.hints.get(w) or {}).get("shown") or ()) < len(w) - 1]
        if not free:
            return None
        begun = [w for w in free if (self.hints.get(w) or {}).get("shown")]
        word = rng.choice(begun or free)
        shown = list((self.hints.get(word) or {}).get("shown") or [])
        shown.append(rng.choice([i for i in range(len(word)) if i not in shown]))
        self.hints[word] = {"key": "", "name": "", "shown": sorted(shown), "until": now}
        return {"word": word, "shown": sorted(shown)}

    @property
    def hidden(self) -> int:
        """The next petal to open (index in letters), -1 once all are open."""
        return self.hiddens[0] if self.hiddens else -1

    @staticmethod
    def leaves_of(word: str, root: str) -> int:
        return points(word, root)

    def worth(self, word: str) -> int:
        """A row's Leaves on this level (the golden word gives triple), before any last-seconds double."""
        letters = letter_leaves(word) if self.letter_bonus else 0
        return (self.leaves_of(word, self.root) + letters) * (GOLDEN_TIMES if word == self.golden else 1)

    def pick_golden(self, rng: random.Random) -> str:
        """One row, not the bloom word, turns golden."""
        rows = [w for w in self.rows if len(w) != len(self.root)]
        self.golden = rng.choice(rows) if rows else ""
        return self.golden

    def rush(self, now: float) -> bool:
        """The last seconds of a timed level (not when the whole level is that short)."""
        return self.ends is not None and self.ends - self.started > RUSH_S * 2 and 0 <= self.ends - now <= RUSH_S

    def total(self) -> int:
        return sum(self.worth(w) for w in self.rows)

    def goal(self) -> int:
        return max(1, round(self.total() * self.goal_share))

    def earned(self) -> int:
        return sum(row["leaves"] for row in self.found.values())  # a shared find counts once toward the goal

    def stars(self) -> int:
        earned, total = self.earned(), self.total()
        if len(self.found) == len(self.rows):
            return 3
        if earned >= total * max(TWO_STARS, self.goal_share + 0.1):
            return 2
        return 1 if earned >= self.goal() else 0

    def shown_letters(self) -> list[str]:
        return [("?" if i in self.hiddens else c) for i, c in enumerate(self.letters)]

    def open_hidden(self, word: str | None = None) -> bool:
        """Open one hidden petal: the next one, or with `word` the first whose letter that word uses."""
        for i in self.hiddens:
            if word is None or self.letters[i] in word:
                self.hiddens.remove(i)
                return True
        return False

    def shuffle(self, rng: random.Random | None = None) -> None:
        rng = rng or random.Random()
        order = list(range(len(self.letters)))
        rng.shuffle(order)  # order[new place] = old place
        self.letters = [self.letters[i] for i in order]
        self.hiddens = [order.index(i) for i in self.hiddens]
        if self.trick >= 0:
            self.trick = order.index(self.trick)

    def real_letters(self) -> list[str]:
        """The bloom word's own letters as they lie (without the trick petal)."""
        return [c for i, c in enumerate(self.letters) if i != self.trick]

    def halfway(self, now: float) -> bool:
        return self.far_in(now, 0.5)

    def far_in(self, now: float, share: float) -> bool:
        if len(self.found) >= len(self.rows) * share:
            return True
        return self.ends is not None and now >= self.started + (self.ends - self.started) * share

    def bud_due(self, now: float) -> bool:
        """A hidden petal should open now: the first halfway, the last one (of two) three quarters in."""
        if not self.hiddens:
            return False
        return self.far_in(now, 0.5 if len(self.hiddens) > 1 or not self.two_buds else LATE_SHARE)

    @property
    def two_buds(self) -> bool:
        return len(self.root) >= TWO_BUDS_FROM

    def ranked(self) -> list[dict]:
        return sorted(self.scores.values(), key=lambda r: (-r["leaves"], r["first"]))


def guess_of(text: str) -> str:
    """The word a chat line guesses ("" for none): one word of letters, any case, with "!" or punctuation around it
    left off."""
    word = str(text or "").strip().strip("!.?,;:'\"¡¿").lower()
    if _LANGUAGE != "en":
        word = fold(word)  # "canción" and "cancion" are the same guess
    if not (3 <= len(word) <= MAX_LETTERS) or any(c not in ALPHABET.get(_LANGUAGE, ALPHABET["en"]) for c in word):
        return ""
    return word


HINT_COST_DEFAULT, HINT_LOCK_S_DEFAULT = 25, 30  # a hint for points: a letter shows in a word that's theirs this long
DUEL_S_DEFAULT, DUEL_ASK_S, DUEL_LETTERS, DUEL_LEAST_WORDS = 60, 60, 6, 10  # a chat duel: time, time to accept
DUEL_MOST_DEFAULT = 1000  # the most points one viewer can put up


def spells(word: str, letters: str) -> bool:
    """Can `word` be made from these letters (each used once)?"""
    return bool(word) and not (Counter(word) - Counter(letters))


def duel_letters(rng: random.Random, blocked: set[str] = frozenset()) -> tuple[str, str]:
    """A jumble for a duel: (its word, the letters mixed). A familiar word with plenty of words inside it."""
    easy, every = words()
    roots = sorted(w for w in easy if len(w) == DUEL_LETTERS and w not in blocked)
    if not roots:
        return "", ""
    for _try in range(12):
        root = rng.choice(roots)
        if len(_inside(root, every, DUEL_LETTERS)) >= DUEL_LEAST_WORDS:
            break
    mixed = list(root)
    for _try in range(8):
        rng.shuffle(mixed)
        if "".join(mixed) != root:
            break
    return root, "".join(mixed)


def duel_word(word: str, letters: str, blocked: set[str] = frozenset()) -> bool:
    """Does this guess count in a duel: a real word of 3 letters or more from the jumble?"""
    return len(word) >= 3 and word in accepted() and word not in blocked and spells(word, letters)


QUEUE_KEPT = 12  # the words one viewer typed while waiting after a find: each has its turn when the wait is over


class Game:
    """One Word Bloom game: the level on now, between levels, or stopped. Changed on the window thread only."""

    def __init__(self, rng: random.Random | None = None):
        self.rng = rng or random.Random()
        self.level: Level | None = None
        self.number = 1
        self.state = "stopped"  # "playing", "between" (the result shows), "waiting" (for the streamer), "stopped"
        self.result: dict | None = None  # the last level's {"number", "stars", "passed", "found", "rows", "top"}
        self.next_at: float | None = None
        self.waits: dict[str, float] = {}
        self.queued: dict[str, list[tuple[str, str, str]]] = {}  # who's waiting: their (word, name, place) to come
        self.lines: list[tuple[str, str]] = []  # the card's last few happenings: (kind, words)
        self.version = 0  # goes up with each change (the card is painted again only then)
        self.deck: dict | None = None  # the bloom words still to come (Book.deck: none repeat until all are used)
        self.cues: list[tuple[int, str]] = []  # (count, moment) for the sounds: each leaf plays a new one once
        self.wobble_at = -99.0  # when a near miss last shook the flower
        self.ended_at = -99.0  # when the last level ended (the result's moment)
        self.active_at = 0.0  # the last guess (or the level's start)
        self.idle = False  # chat is quiet: the clock waits
        self.run = 0  # levels passed in a row (Level Streak Bonus)
        self._ticked = 0.0

    def wait(self, now: float) -> None:
        """Paused: time doesn't pass for the game (the level on, its finds and its clock are all kept)."""
        passed, self._ticked = max(0.0, now - self._ticked), now
        self.active_at += passed
        if self.level is not None and self.state == "playing":
            self.level.started += passed
            if self.level.ends is not None:
                self.level.ends += passed
            self.waits = {k: at + passed for k, at in self.waits.items()}
            for hint in getattr(self.level, "hints", {}).values():
                hint["until"] += passed
        if self.next_at is not None:
            self.next_at += passed

    def cue(self, name: str) -> None:
        count = self.cues[-1][0] + 1 if self.cues else 1
        self.cues = [*self.cues, (count, name)][-CUES_KEPT:]

    def changed(self) -> None:
        self.version += 1

    def note(self, kind: str, words_: str) -> None:
        self.lines = [*self.lines, (kind, words_)][-FEED_ROWS:]
        self.changed()

    def start(self, now: float, settings: dict[str, Any], number: int | None = None,
              blocked: set[str] = frozenset(), daily: str = "") -> Level | None:
        """A new level; with `daily` (a day), that day's Daily Bloom instead, if it can be played (make_daily)."""
        if number is not None:
            self.number = max(1, int(number))
        level = make_daily(self.number, daily, blocked) if daily else None
        boss = level is None and bool(settings.get("boss_levels", True)) and is_boss(self.number)
        share, buds = difficulty(settings)
        if level is None:  # (the Daily Bloom is the same for every stream: no trick petal, the usual difficulty)
            level = make_level(self.number, self.rng, blocked, deck=self.deck, boss=boss, buds=buds,
                               trick=bool(settings.get("trick_petal", True)))
            if level is not None:
                level.goal_share = share
                level.letter_bonus = bool(settings.get("letter_bonus", True))
        if level is None:
            return None
        level.started = now
        seconds = int(settings.get("level_s", LEVEL_S_DEFAULT) or 0)
        if boss:
            seconds = int(seconds * BOSS_TIME)
        level.ends = now + seconds if seconds > 0 else None
        if settings.get("golden_word", True):
            level.pick_golden(self.rng)
        self.level, self.state, self.next_at, self.waits = level, "playing", None, {}
        self.queued = {}
        self.active_at, self.idle, self._ticked = now, False, now
        self.lines = []
        self.note("level", f"Daily Bloom: {len(level.rows)} words to find" if level.daily else
                  f"{'Boss level' if boss else 'Level'} {level.number}: {len(level.rows)} words to find")
        self.cue("boss" if boss else "level")
        return level

    def carry_on(self, level: Level, now: float, settings: dict[str, Any]) -> Level:
        """A kept level is the one on again (Level.from_kept): its letters, finds and time left as they were. With
        the level timer since turned off (or on), the clock follows the setting."""
        seconds = int(settings.get("level_s", LEVEL_S_DEFAULT) or 0)
        if seconds <= 0:
            level.ends = None
        elif level.ends is None:
            level.ends = now + seconds * (BOSS_TIME if level.boss else 1)
        self.number = level.number
        self.level, self.state, self.next_at, self.waits = level, "playing", None, {}
        self.queued = {}
        self.active_at, self.idle, self._ticked = now, False, now
        self.lines = []
        self.note("level", f"Level {level.number} carries on: {len(level.rows) - len(level.found)} words to find")
        self.cue("level")
        return level

    def stop(self) -> None:
        self.level, self.state, self.next_at, self.result = None, "stopped", None, None
        self.queued = {}
        self.changed()

    def guess(self, word: str, key: str, name: str, platform: str, now: float,
              settings: dict[str, Any]) -> dict | None:
        """A viewer's guess: the find ({"word", "leaves", "name", "bloom", "opened", "golden", "rush"}) or None
        (not a row, or found already). A viewer waiting after a find loses nothing: the word is kept and has its
        turn when the wait is over (due())."""
        level = self.level
        if self.state != "playing" or level is None or not word:
            return None
        self.active_at = now
        if self.idle:  # someone guessed: the clock runs again
            self.idle = False
            self.changed()
        if self.waits.get(key, 0.0) > now:
            kept = self.queued.setdefault(key, [])
            if len(kept) < QUEUE_KEPT and all(word != w for w, _n, _p in kept):
                kept.append((word, name, platform))
            return None
        if word not in level.rows:
            return self._off_board(word, key, name, platform, now, settings)
        held = level.hint_of(word, now)
        if held is not None and held["key"] != key:
            return None  # a hint was bought for this word: for now it's that viewer's alone
        rush = bool(settings.get("rush", True)) and level.rush(now)
        leaves = level.worth(word) * (RUSH_TIMES if rush else 1)
        first = level.found.get(word)
        if first is not None:  # a tie (Twitch, YouTube and Kick chat arrive with different delays): both get it
            if first["key"] == key or key in first["also"] or now - first["at"] > TIE_S:
                return None
            first["also"].append(key)
            leaves, rush = first["leaves"], bool(first.get("rush"))  # a shared find gives both the same
        else:
            level.found[word] = {"key": key, "name": name, "platform": platform, "leaves": leaves, "at": now,
                                 "also": [], "rush": rush}
        row = level.scores.setdefault(key, {"key": key, "name": name, "leaves": 0, "words": 0, "first": now,
                                            "platform": platform, "found": []})
        row.update(name=name, leaves=row["leaves"] + leaves, words=row["words"] + 1)
        row.setdefault("found", []).append(word)
        wait = float(settings.get("find_wait_s", WAIT_DEFAULT) or 0)
        if wait > 0:
            self.waits[key] = now + wait
        opened = level.open_hidden(word)
        bloom = len(word) == len(level.root)
        golden = word == level.golden
        self.note("find", card_words(_LANGUAGE, "{name} also found {word} +{leaves}" if first is not None else
                                     "{name} found {word} +{leaves}", name=name, word=shown(word).upper(), leaves=leaves))
        streak = 0
        if row["words"] == STREAK_AT and not row.get("roll") and settings.get("streaks", True):
            streak = STREAK_BONUS
            row.update(roll=True, leaves=row["leaves"] + streak)
            self.note("roll", card_words(_LANGUAGE, "{name} is on a roll +{leaves}", name=name, leaves=streak))
        self.cue("bloom" if bloom else "golden" if golden else "find")
        if opened:
            self.cue("bud")
        if streak:
            self.cue("streak")
        return {"word": word, "leaves": leaves, "name": name, "bloom": bloom, "opened": opened,
                "tie": first is not None, "golden": golden, "rush": rush, "streak": streak, "bonus": False}

    def due(self, now: float, settings: dict[str, Any]) -> list[tuple[str, dict]]:
        """The words viewers typed while waiting after a find, now that their wait is over: [(key, find)]. Each
        viewer's words go in the order typed, and a find starts their next wait."""
        out: list[tuple[str, dict]] = []
        if self.state != "playing" or self.level is None:
            self.queued = {}
            return out
        for key in list(self.queued):
            kept = self.queued[key]
            while kept and self.waits.get(key, 0.0) <= now:
                word, name, platform = kept.pop(0)
                found = self.guess(word, key, name, platform, now, settings)
                if found:
                    out.append((key, found))
            if not kept:
                del self.queued[key]
        return out

    def _off_board(self, word: str, key: str, name: str, platform: str, now: float,
                   settings: dict[str, Any]) -> dict | None:
        """A guess with no row: a real word the letters spell is a bonus word (1 Leaf, once a level); a real word
        one letter off shakes the flower; anything else is nothing."""
        level = self.level
        every = accepted()
        if word not in every or word in level.blocked or len(word) > len(level.root):
            return None
        short = sum((Counter(word) - Counter(level.root)).values())  # (a word with the trick petal's letter: a miss)
        if short == 1:
            if now - self.wobble_at >= WOBBLE_EVERY_S:
                self.wobble_at = now
                self.cue("miss")
                self.changed()
            return None
        if short or word in level.bonus or not settings.get("bonus_words", True):
            return None
        level.bonus[word] = name
        row = level.scores.setdefault(key, {"key": key, "name": name, "leaves": 0, "words": 0, "first": now,
                                            "platform": platform, "found": []})
        row.update(name=name, leaves=row["leaves"] + BONUS_LEAVES, bonus=row.get("bonus", 0) + 1)
        wait = float(settings.get("find_wait_s", WAIT_DEFAULT) or 0)
        if wait > 0:
            self.waits[key] = now + wait
        self.note("bonus", card_words(_LANGUAGE, "{name} found a bonus word: {word} +{leaves}", name=name,
                                      word=shown(word).upper(), leaves=BONUS_LEAVES))
        self.cue("bonus")
        return {"word": word, "leaves": BONUS_LEAVES, "name": name, "bloom": False, "opened": False, "tie": False,
                "golden": False, "rush": False, "streak": 0, "bonus": True}

    def end_level(self, now: float, settings: dict[str, Any], ended: bool = False) -> dict:
        """The level on ends now. Passed (the goal reached, or every word found): the next level is due. Not passed:
        the game is over and the next one starts at level 1 (When a Level Isn't Passed: Game Over), or the same
        level comes again with new letters ("again"). `ended`: the streamer ended the game (its finds count)."""
        level = self.level
        stars = level.stars() if level else 0
        daily = level.daily if level else ""
        # the Daily Bloom is a round of its own: passed or not, the game goes on at the level it was on
        over = ended or (not daily and stars == 0 and str(settings.get("when_failed") or "over") != "again")
        bonus = max(0, int(settings.get("pass_bonus", PASS_BONUS_DEFAULT) or 0)) if level and stars > 0 else 0
        if bonus:  # the goal reached before the time ran out: more for everyone, by how many words they found
            for row in level.scores.values():
                row["pass"] = bonus * int(row.get("words", 0))
                row["leaves"] += row["pass"]
        doubled = bool(level and level.boss and stars > 0)
        if doubled:  # chat beat the boss level: everyone's Leaves again
            for row in level.scores.values():
                row["boss"] = row["leaves"] * (BOSS_TIMES - 1)
                row["leaves"] *= BOSS_TIMES
        if level and not daily:  # levels passed in a row: a little more for every finder, growing to RUN_MOST
            self.run = self.run + 1 if stars > 0 else 0
        run_bonus = min(self.run - 1, RUN_MOST) if level and not daily and settings.get("level_run", True) else 0
        if run_bonus > 0:
            for row in level.scores.values():
                row["run"] = run_bonus
                row["leaves"] += run_bonus
        top = level.ranked()[:ROUND_ROWS] if level else []
        self.ended_at = now
        self.cue("pass" if stars else "fail")
        self.result = {"number": level.number if level else self.number, "stars": stars, "passed": stars > 0,
                       "found": len(level.found) if level else 0, "rows": len(level.rows) if level else 0,
                       "top": top, "root": level.root if level else "",
                       "letters": "".join(level.real_letters()) if level else "", "scores": list(level.scores.values()) if level else [],
                       "boss": bool(level and level.boss), "doubled": doubled,
                       "bonus": len(level.bonus) if level else 0, "over": over, "ended": ended, "pass_bonus": bonus,
                       "daily": daily, "run": self.run if level and not daily else 0, "run_bonus": max(0, run_bonus),
                       "trick": level.letters[level.trick] if level and level.trick >= 0 else ""}
        if over:
            self.number, self.run = 1, 0  # a new game starts from the beginning
        elif daily:
            pass  # the level after the Daily Bloom is the one that was due
        elif stars > 0:
            self.number = after(self.number, stars if settings.get("stars_skip", True) else 1)
        if settings.get("auto_restart", True) and not ended:
            self.state = "between"
            self.next_at = now + max(3, int(settings.get("next_s", NEXT_S_DEFAULT) or NEXT_S_DEFAULT))
        else:
            self.state, self.next_at = "waiting", None
        self.changed()
        return self.result

    def tick(self, now: float, settings: dict[str, Any]) -> dict | None:
        """Once a second: the hidden petal opens halfway, a level ends (all found, or time up), the next starts.
        The ended level's result when one ends now."""
        level = self.level
        passed, self._ticked = max(0.0, now - self._ticked), now
        if self.state == "playing" and level is not None:
            quiet = float(settings.get("idle_s", IDLE_S_DEFAULT) or 0) if settings.get("idle_pause", True) else 0.0
            idle = quiet > 0 and level.ends is not None and now - self.active_at >= quiet
            if idle != self.idle:
                self.idle = idle
                self.changed()
            if idle:  # the clock waits: the level's start and end move along with the time
                level.started += passed
                level.ends += passed
                return None
            if level.bud_due(now):
                level.open_hidden()
                self.note("open", "A hidden petal opened" if level.two_buds else "The hidden petal opened")
                self.cue("bud")
            if len(level.found) == len(level.rows):
                return self.end_level(now, settings)
            if level.ends is not None and now >= level.ends:
                if level.stars() == 0 and not level.daily and str(settings.get("when_failed") or "over") == "stay":
                    # More Time: the same board and its finds stay and the clock starts again, until it's passed
                    again = max(30.0, level.ends - level.started)
                    level.started, level.ends = now, now + again
                    level.more_time += 1
                    self.note("more", card_words(_LANGUAGE, "More time! {leaves} more Leaves to pass",
                                                 leaves=level.goal() - level.earned()))
                    self.cue("level")
                    return None
                return self.end_level(now, settings)
        elif self.state == "between" and self.next_at is not None and now >= self.next_at:
            self.start(now, settings)
        return None


GLOBAL_MIN_PLAYERS = 3  # the global board counts a round only when this many viewers found a word
GLOBAL_PLACES = ("twitch", "youtube", "kick")  # the board refuses a key from anywhere else (TikTok)
GLOBAL_MOST_PLAYERS = 24  # the board refuses a round past these
GLOBAL_MOST_SHARING = 3  # viewers credited with one word (the first finder and the ones in its tie)
GLOBAL_MOST_WORDS = MOST_SLOTS


def global_round(result: dict, channel: str) -> dict | None:
    """The global board's round ({"channel", "level", "letters", "players"}) or None (too few players to count).
    Each word goes only with the viewers credited for it, and only viewers from GLOBAL_PLACES go. The board checks the words and scores them itself."""
    rows = [row for row in result.get("scores") or [] if row.get("found") and row.get("leaves", 0) > 0
            and str(row.get("key")).partition(":")[0] in GLOBAL_PLACES]
    rows.sort(key=lambda r: (-r.get("leaves", 0), r.get("first", 0.0)))
    shared: dict[str, int] = {}
    players = []
    for row in rows[:GLOBAL_MOST_PLAYERS]:
        words = []
        for word in dict.fromkeys(row["found"]):
            if shared.get(word, 0) < GLOBAL_MOST_SHARING and len(words) < GLOBAL_MOST_WORDS:
                shared[word] = shared.get(word, 0) + 1
                words.append(word)
        if words:
            players.append({"key": row["key"], "name": str(row.get("name") or "Someone")[:40], "words": words})
    if not channel or not result.get("letters") or len(players) < GLOBAL_MIN_PLAYERS:
        return None
    out = {"channel": channel, "level": int(result["number"]), "letters": result["letters"], "players": players}
    if result.get("daily"):
        out["daily"] = result["daily"]  # the board checks the letters are that day's and keeps a board for the day
    return out


def seconds_left(level: Level | None, now: float) -> int | None:
    if level is None or level.ends is None:
        return None
    return max(0, int(level.ends - now + 0.999))


def clock(seconds: int | None) -> str:
    return "" if seconds is None else f"{seconds // 60}:{seconds % 60:02d}"


class Book:
    """The boards: this month's (key -> {"name", "leaves", "words", "first"}, starts again each month) and each
    viewer's best round ever (key -> {"name", "best", "level", "at"}, never reset)."""

    def __init__(self, path=None, load: Callable[[Any], dict] | None = None, save: Callable[[Any, dict], None] | None = None):
        self.path = path
        self._save = save
        data = (load(path) if load and path is not None else {}) or {}
        self.month = str(data.get("month") or "")
        self.rows: dict[str, dict] = dict(data.get("rows") or {})
        self.best: dict[str, dict] = dict(data.get("best") or {})
        self.winners: list[dict] = list(data.get("winners") or [])[-24:]
        self.level = int(data.get("level") or 1)  # where the game was (it carries on from here next time)
        self.deck: dict = dict(data.get("deck") or {})  # {"<letters>": [seed, next]}: no bloom word repeats early
        self.kept: dict | None = data.get("kept") or None  # the level on when the game last stopped (Level.kept)
        self.daily = str(data.get("daily") or "")  # the last day a Daily Bloom was played here

    def save(self) -> None:
        if self._save is not None and self.path is not None:
            self._save(self.path, {"month": self.month, "rows": self.rows, "best": self.best,
                                   "winners": self.winners[-24:], "level": self.level,
                                   "deck": self.deck, **({"daily": self.daily} if self.daily else {}),
                                   **({"kept": self.kept} if self.kept else {})})

    def turn_month(self, month: str, monthly: bool = True) -> dict | None:
        if not self.month:
            self.month = month
            return None
        if month == self.month or not monthly:
            return None
        winner = None
        if self.rows:
            key, row = min(self.rows.items(), key=lambda kv: (-kv[1].get("leaves", 0), kv[1].get("first", 0)))
            winner = {"month": self.month, "key": key, "name": row.get("name", ""), "leaves": row.get("leaves", 0)}
            self.winners.append(winner)
        self.month, self.rows = month, {}
        self.save()
        return winner

    def add_round(self, scores: list[dict], number: int, now: float) -> list[dict]:
        """A level's scores into this month's board and each viewer's best round. The milestones it made:
        {"key", "name", "kind": "words" | "best", "value"} (a count of words found ever reached, a new best round)."""
        marks: list[dict] = []
        for score in scores:
            key, name, leaves = score["key"], score["name"], int(score["leaves"])
            row = self.rows.setdefault(key, {"name": name, "leaves": 0, "words": 0, "first": now})
            row.update(name=name, leaves=row["leaves"] + leaves, words=row["words"] + int(score["words"]))
            best = self.best.get(key)
            had = int((best or {}).get("words", 0))
            if best is None or leaves > int(best.get("best", 0)):
                if best is not None and leaves >= BEST_WORTH_SAYING:
                    marks.append({"key": key, "name": name, "kind": "best", "value": leaves})
                best = self.best[key] = {"name": name, "best": leaves, "level": number, "at": now}
            elif best.get("name") != name:
                best["name"] = name
            best["words"] = had + int(score["words"])  # found ever (counted from when this was added)
            mark = max((m for m in WORD_MARKS if had < m <= best["words"]), default=0)
            if mark:
                marks.append({"key": key, "name": name, "kind": "words", "value": mark})
        return marks

    def ranked(self) -> list[tuple[str, dict]]:
        return sorted(self.rows.items(), key=lambda kv: (-kv[1].get("leaves", 0), kv[1].get("first", 0)))

    def best_ranked(self) -> list[tuple[str, dict]]:
        return sorted(self.best.items(), key=lambda kv: (-kv[1].get("best", 0), kv[1].get("at", 0)))

    def rank(self, key: str) -> int:
        return next((i for i, (k, _) in enumerate(self.ranked(), 1) if k == key), 0)
