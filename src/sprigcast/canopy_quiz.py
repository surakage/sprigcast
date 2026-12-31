"""Canopy Quiz: the game itself (no Qt), for the store plugin in store/canopy_quiz.py.

A quiz-board game show chat plays on Twitch, YouTube and Kick at once. A round's board has up to 6 categories of
5 clues, worth 100 to 500 points (200 to 1,000 in round two). In Everyone Plays (the only mode so far) a clue shows
on stream, a short Fair Start wait covers stream delay, then chat has an answer window: each viewer's first line
in it is their answer, every right answer scores the clue's value, the first 3 right on each platform get a small
speed bonus, and a wrong one costs half the value (or the full value, or nothing). At the end each player's score
turns into Leaves (Chat Bot points), never below 0; nobody ever loses Leaves to the quiz.

The questions are real, published ones from the Open Trivia Database (opentdb.com, CC BY-SA 4.0): never made up,
never written by AI. Questions are fetched in the background, one call at a time and at least 5 seconds apart as the
site asks, and kept on disk (Stock), so a game never waits on the site once the stock is filled.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import logging
import random
import re
import time
import unicodedata
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Callable

log = logging.getLogger(__name__)

ROWS = 5
MOST_COLUMNS = 6
VALUES = {1: (100, 200, 300, 400, 500), 2: (200, 400, 600, 800, 1000)}
SPEED_BONUS = (0.2, 0.1, 0.05)  # the first 3 right answers on each platform: this share of the value on top
WRONG_COST = {"half": 0.5, "full": 1.0, "none": 0.0}
ANSWER_S_DEFAULT = 20
FAIR_START_S_DEFAULT = 3
YOUTUBE_EXTRA_S_DEFAULT = 3  # YouTube chat reaches SprigCast a few seconds after Twitch's and Kick's
REVEAL_S_DEFAULT = 8
PICK_S_DEFAULT = 12
WAGER_S_DEFAULT = 15  # a Golden Acorn's wager: the picker's time to say how much
FINAL_WAGER_S_DEFAULT = 30  # Final Bloom: everyone with points says how much, after seeing the category
FINAL_ANSWER_S_DEFAULT = 30
LEAST_WAGER = 5
# Ways to play: Everyone Plays (all of chat answers each clue), Contestants (a few viewers buzz in, as on the show),
# Platform Teams (Everyone Plays, but each right answer also scores for the viewer's platform)
MODES = ("everyone", "contestants", "teams")
PLACES = ("twitch", "youtube", "kick")
CONTESTANTS_DEFAULT = 3
JOIN_S_DEFAULT = 30  # Contestants: chat's time to !join before the game
BUZZ_S_DEFAULT = 10  # Contestants: time to buzz in once the light shows (the clock stops while someone answers)
BUZZ_GATHER_S = 1.5  # buzzes this long after the first are weighed together, so stream delay doesn't decide
EARLY_LOCK_S = 1.0  # buzzing before the light locks that contestant out this long
CONTEST_ANSWER_S_DEFAULT = 10  # Contestants: the one who buzzed has this long to type the answer
ROUND_BREAK_S = 10
LEAF_RATE_DEFAULT = 10  # game points for 1 Leaf
TOP_LEAVES_DEFAULT = (50, 30, 20)
LONGEST_ANSWER = 60  # characters: a longer chat line is talk, not an answer
MOST_ANSWER_WORDS = 8
NAMES_SHOWN = 5

# The Open Trivia Database's 24 categories (api_category.php), with the short names the board shows.
CATEGORIES = {9: "General Knowledge", 10: "Books", 11: "Film", 12: "Music", 13: "Musicals & Theatre",
              14: "Television", 15: "Video Games", 16: "Board Games", 17: "Science & Nature", 18: "Computers",
              19: "Mathematics", 20: "Mythology", 21: "Sports", 22: "Geography", 23: "History", 24: "Politics",
              25: "Art", 26: "Celebrities", 27: "Animals", 28: "Vehicles", 29: "Comics", 30: "Gadgets",
              31: "Anime & Manga", 32: "Cartoons"}
API = "https://opentdb.com"
CALL_GAP_S = 5.5  # the site allows one call per 5 seconds from one address
STOCK_EACH = 15  # usable clues kept per category (enough for two boards)
FETCH_EACH = 30
CREDIT = "Questions: Open Trivia Database (opentdb.com), CC BY-SA 4.0"
MOST_PLAYED = 6000  # clue ids remembered so a channel doesn't see them again too soon


# Answers ---------------------------------------------------------------------------------------------------------

_LEADS = re.compile(r"^(?:(?:what|who|where|when|which)(?:\s+(?:is|are|was|were))?|it\s+is|its|is\s+it|it\s+was|"
                    r"i\s+think(?:\s+it\s*s)?|maybe)\s+")
_ARTICLES = re.compile(r"^(?:the|a|an)\s+")
_NUMBERS = {"zero": "0", "one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6", "seven": "7",
            "eight": "8", "nine": "9", "ten": "10", "eleven": "11", "twelve": "12", "thirteen": "13",
            "fourteen": "14", "fifteen": "15", "sixteen": "16", "seventeen": "17", "eighteen": "18",
            "nineteen": "19", "twenty": "20", "thirty": "30", "forty": "40", "fifty": "50", "sixty": "60",
            "seventy": "70", "eighty": "80", "ninety": "90", "hundred": "100", "thousand": "1000"}


# Short names that mean the same answer (a typed "USA" for "The United States of America")
SAME_AS = {"united states of america": ("usa", "us", "united states", "america"), "united states": ("usa", "us", "america"),
           "united kingdom": ("uk", "britain", "great britain"), "united kingdom of great britain and northern ireland":
           ("uk", "united kingdom", "britain"), "soviet union": ("ussr",), "union of soviet socialist republics": ("ussr", "soviet union"),
           "new york city": ("nyc", "new york"), "united nations": ("un",), "world war ii": ("ww2", "wwii", "world war 2"),
           "world war i": ("ww1", "wwi", "world war 1")}


def normalise(text: str) -> str:
    """An answer as it's compared: no accents, capitals, punctuation, "what is", "the", plurals or number words."""
    text = unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode().lower()
    text = text.replace("&", " and ").replace("'", "")
    text = re.sub(r"[^a-z0-9]+", " ", text).strip()
    for _ in range(2):  # "what is the", "who was a"
        text = _LEADS.sub("", text)
        text = _ARTICLES.sub("", text)
    words = []
    for word in text.split():
        word = _NUMBERS.get(word, word)
        if len(word) > 3 and not word.isdigit():
            if word.endswith("ves") and len(word) > 4:
                word = word[:-3] + "f"
            elif word.endswith("ies") and len(word) > 4:
                word = word[:-3] + "y"
            elif word.endswith("es") and word[-3] in "sxz":
                word = word[:-2]
            elif word.endswith("s") and not word.endswith("ss"):
                word = word[:-1]
        words.append(word)
    return " ".join(words)


_SAME = {normalise(k): v for k, v in SAME_AS.items()}


def _typos_allowed(answer: str) -> int:
    letters = len(answer.replace(" ", ""))
    if any(c.isdigit() for c in answer) or letters <= 3:
        return 0  # a number or a short word must be exact
    return 1 if letters <= 7 else 2


def _distance(a: str, b: str, most: int) -> int:
    """Edit distance (a swap of two letters side by side counts as one), stopping once it's past `most`."""
    if abs(len(a) - len(b)) > most:
        return most + 1
    before = None
    row = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        now = [i] + [0] * len(b)
        for j, cb in enumerate(b, 1):
            now[j] = min(row[j] + 1, now[j - 1] + 1, row[j - 1] + (ca != cb))
            if before is not None and i > 1 and j > 1 and ca == b[j - 2] and a[i - 2] == cb:
                now[j] = min(now[j], before[j - 2] + 1)
        if min(now) > most:
            return most + 1
        before, row = row, now
    return row[-1]


def answers_of(answer: str, also: tuple[str, ...] = ()) -> tuple[str, ...]:
    """Every form of a clue's answer that counts: the answer, its other accepted answers, the part before a bracket
    ("Mercury (planet)"), and each side of a slash ("Myanmar / Burma")."""
    out: list[str] = []
    for raw in (answer, *also):
        raw = str(raw or "")
        forms = [raw, re.sub(r"\s*\([^)]*\)", "", raw)]
        forms += [part for part in re.split(r"\s*/\s*", raw) if part] if "/" in raw else []
        words = re.sub(r"\s*\([^)]*\)", "", raw).split()
        if 2 <= len(words) <= 3 and all(w[:1].isupper() and w.isalpha() for w in words) and len(words[-1]) >= 4:
            forms.append(words[-1])  # a name: the surname alone counts, as on the show ("Rommel")
        forms += _SAME.get(normalise(raw), ())
        for form in forms:
            form = normalise(form)
            if form and form not in out:
                out.append(form)
    return tuple(out)


def is_right(guess: str, answers: tuple[str, ...]) -> bool:
    guess = normalise(guess)
    if not guess:
        return False
    for answer in answers:
        if guess == answer or guess.replace(" ", "") == answer.replace(" ", ""):
            return True
        most = _typos_allowed(answer)
        if most and _distance(guess, answer, most) <= most:
            return True
    return False


def answer_of(text: str) -> str:
    """A chat line as an answer, or "" when it isn't one: a command, a reply to someone, a long line or no letters."""
    text = str(text or "").strip()
    if not text or text.startswith(("!", "@")) or len(text) > LONGEST_ANSWER or len(text.split()) > MOST_ANSWER_WORDS:
        return ""
    return text if normalise(text) else ""


# Clues and the board ----------------------------------------------------------------------------------------------

@dataclass
class Clue:
    text: str
    answer: str
    category: str
    difficulty: str = "medium"
    also: tuple[str, ...] = ()
    source: str = "opentdb"
    id: str = ""

    def __post_init__(self) -> None:
        if not self.id:
            self.id = hashlib.sha1(f"{self.text}|{self.answer}".encode()).hexdigest()[:16]

    def answers(self) -> tuple[str, ...]:
        return answers_of(self.answer, self.also)

    def kept(self) -> dict:
        return {"text": self.text, "answer": self.answer, "category": self.category, "difficulty": self.difficulty,
                "also": list(self.also), "source": self.source, "id": self.id}

    @classmethod
    def from_kept(cls, data: dict) -> Clue:
        return cls(str(data["text"]), str(data["answer"]), str(data.get("category") or ""),
                   str(data.get("difficulty") or "medium"), tuple(data.get("also") or ()),
                   str(data.get("source") or "opentdb"), str(data.get("id") or ""))


@dataclass
class Column:
    name: str
    clues: list[Clue]
    used: set[int] = field(default_factory=set)
    marks: frozenset = frozenset()  # rows a pack marked as Golden Acorns

    def open_rows(self) -> list[int]:
        return [r for r in range(len(self.clues)) if r not in self.used]


@dataclass
class Board:
    round: int
    columns: list[Column]
    acorns: set = field(default_factory=set)  # the hidden Golden Acorn tiles, (column, row)

    @property
    def values(self) -> tuple[int, ...]:
        return VALUES.get(self.round, VALUES[2])

    def open_tiles(self) -> list[tuple[int, int]]:
        return [(c, r) for c, col in enumerate(self.columns) for r in col.open_rows()]

    def done(self) -> bool:
        return not self.open_tiles()


_SKIP = re.compile(r"\b(following|these|NOT|EXCEPT|which one|this image|pictured|shown)\b")


def usable(question: str, answer: str) -> bool:
    """A question that works with a typed answer: no "which of the following" (it needs the choices), no true or
    false, and an answer short enough to type."""
    if _SKIP.search(question) or len(question) > 230 or not answer or len(answer) > 40:
        return False
    if normalise(answer) in ("true", "false", "") or "," in answer and len(answer.split(",")) > 2 \
            or len(answer.split()) > 5 or answer.endswith(".") and " " in answer:
        return False
    return True


def clue_from_opentdb(item: dict) -> Clue | None:
    """One api.php result (encode=url3986) as a clue, or None when it doesn't suit a typed answer."""
    try:
        if item.get("type") != "multiple":
            return None
        text = urllib.parse.unquote(str(item["question"])).strip()
        answer = urllib.parse.unquote(str(item["correct_answer"])).strip()
        category = urllib.parse.unquote(str(item.get("category") or ""))
        difficulty = urllib.parse.unquote(str(item.get("difficulty") or "medium"))
    except (KeyError, TypeError):
        return None
    if not usable(text, answer):
        return None
    return Clue(text, answer, category, difficulty)


def column_from(name: str, clues: list[Clue], rng: random.Random, played: set[str] = frozenset()) -> Column | None:
    """5 clues for one category, easy at the top and hard at the bottom; None when there aren't 5 fresh ones."""
    fresh = [c for c in clues if c.id not in played]
    if len(fresh) < ROWS:
        return None
    by = {d: [c for c in fresh if c.difficulty == d] for d in ("easy", "medium", "hard")}
    for pile in by.values():
        rng.shuffle(pile)
    want = ("easy", "easy", "medium", "medium", "hard")
    picked: list[Clue] = []
    for d in want:
        pile = by[d] or by["medium"] or by["easy"] or by["hard"]
        if pile:
            picked.append(pile.pop())
    if len(picked) < ROWS:
        return None
    order = {"easy": 0, "medium": 1, "hard": 2}
    picked.sort(key=lambda c: order.get(c.difficulty, 1))
    return Column(name, picked)


# Themes: the Open Trivia Database's 24 categories in 10 groups the streamer turns on or off ---------------------

THEMES = {"general": ("Everyday", "quiz", (9, 26)), "science": ("Science", "bulb", (17, 18, 19, 30)),
          "screen": ("Film and TV", "film", (11, 14, 31, 32)), "games": ("Games", "gamepad", (15, 16)),
          "music": ("Music", "note", (12, 13)), "books": ("Books", "palette", (10, 25, 29)),
          "world": ("World", "globe", (22, 24)), "history": ("History", "hourglass", (23, 20)),
          "sports": ("Sports", "target", (21, 28)), "animals": ("Animals", "fish", (27,))}


def theme_categories(settings: dict[str, Any]) -> list[int]:
    """The categories of the themes that are on (all of them when every theme is off)."""
    cats = [c for key, (_name, _icon, ids) in THEMES.items() if settings.get(f"theme_{key}", True) for c in ids]
    return cats or list(CATEGORIES)


# Your own packs: categories of 5 clues the streamer writes or imports as a spreadsheet file (CSV) -----------------

PACK_COLUMNS = ("Pack", "Category", "Clue", "Answer", "Also Accepted", "Golden Acorn")
PACK_ROWS = ("easy", "easy", "medium", "medium", "hard")  # a pack's 5 clues go from the top row to the bottom
MOST_PACKS, MOST_PACK_CATEGORIES = 40, 30
NAME_MOST, CLUE_MOST, ANSWER_MOST = 24, 230, 60
_YES = {"yes", "y", "true", "1", "x", "golden acorn", "acorn"}


@dataclass
class PackCategory:
    name: str
    clues: list[Clue] = field(default_factory=list)  # in board order, at most 5
    marks: set[int] = field(default_factory=set)  # rows marked as Golden Acorns

    def ready(self) -> bool:
        return len(self.clues) >= ROWS

    def column(self) -> Column:
        return Column(self.name, list(self.clues[:ROWS]), marks=frozenset(r for r in self.marks if 0 < r < ROWS))


@dataclass
class Pack:
    name: str
    categories: list[PackCategory] = field(default_factory=list)


def _cell(text: Any, most: int) -> str:
    return " ".join(str(text or "").replace("\r", " ").replace("\n", " ").split())[:most]


def pack_clue(pack: str, category: str, row: int, text: str, answer: str, also: tuple[str, ...] = ()) -> Clue:
    return Clue(_cell(text, CLUE_MOST), _cell(answer, ANSWER_MOST), category, PACK_ROWS[min(row, ROWS - 1)],
                tuple(a for a in (_cell(x, ANSWER_MOST) for x in also) if a), "pack",
                hashlib.sha1(f"{pack}|{category}|{text}|{answer}".encode()).hexdigest()[:16])


def read_packs(text: str, name: str = "My Pack") -> list[Pack]:
    """Packs from CSV text: a header row, then one clue a row (Pack, Category, Clue, Answer, Also Accepted, Golden
    Acorn; only Category, Clue and Answer are needed). Without a Pack column every row goes in `name`. A category's
    first 5 rows are its board, top to bottom; a row with no clue or answer is left out."""
    rows = list(csv.reader(io.StringIO(str(text or "").lstrip("\ufeff"))))
    if not rows:
        return []
    head = [h.strip().lower() for h in rows[0]]

    def at(*names: str) -> int:
        return next((head.index(n) for n in names if n in head), -1)

    where = {"pack": at("pack"), "category": at("category"), "clue": at("clue", "question"),
             "answer": at("answer"), "also": at("also accepted", "also", "other answers"),
             "acorn": at("golden acorn", "acorn")}
    if where["category"] < 0 or where["clue"] < 0 or where["answer"] < 0:
        return []
    packs: dict[str, Pack] = {}
    cats: dict[tuple[str, str], PackCategory] = {}
    fallback = _cell(name, NAME_MOST) or "My Pack"
    for row in rows[1:]:
        def get(key: str, most: int = CLUE_MOST) -> str:
            n = where[key]
            return _cell(row[n], most) if 0 <= n < len(row) else ""

        pack_name = get("pack", NAME_MOST) or fallback
        cat_name, clue, answer = get("category", NAME_MOST), get("clue"), get("answer", ANSWER_MOST)
        if not cat_name or not clue or not answer:
            continue
        pack = packs.get(pack_name.lower())
        if pack is None:
            if len(packs) >= MOST_PACKS:
                continue
            pack = packs[pack_name.lower()] = Pack(pack_name)
        cat = cats.get((pack.name.lower(), cat_name.lower()))
        if cat is None:
            if len(pack.categories) >= MOST_PACK_CATEGORIES:
                continue
            cat = cats[(pack.name.lower(), cat_name.lower())] = PackCategory(cat_name)
            pack.categories.append(cat)
        if len(cat.clues) >= ROWS:
            continue
        also = tuple(a for a in re.split(r"[;,|]", get("also")) if a.strip())
        if get("acorn", 20).lower() in _YES:
            cat.marks.add(len(cat.clues))
        cat.clues.append(pack_clue(pack.name, cat.name, len(cat.clues), clue, answer, also))
    return list(packs.values())


def write_packs(packs: list[Pack]) -> str:
    """The packs as CSV text, the way read_packs reads it (and Excel or Google Sheets open it)."""
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(PACK_COLUMNS)
    for pack in packs:
        for cat in pack.categories:
            for row, clue in enumerate(cat.clues[:ROWS]):
                writer.writerow((pack.name, cat.name, clue.text, clue.answer, "; ".join(clue.also),
                                 "Yes" if row in cat.marks else ""))
    return out.getvalue()


def merge_packs(have: list[Pack], new: list[Pack]) -> list[Pack]:
    """Imported packs added to the streamer's: one with a name already there takes its place."""
    names = {p.name.lower(): n for n, p in enumerate(have)}
    out = list(have)
    for pack in new:
        if pack.name.lower() in names:
            out[names[pack.name.lower()]] = pack
        elif len(out) < MOST_PACKS:
            names[pack.name.lower()] = len(out)
            out.append(pack)
    return out


# The stock of questions from the Open Trivia Database ------------------------------------------------------------

def http_json(url: str, timeout: float = 15.0) -> dict:
    request = urllib.request.Request(url, headers={"user-agent": "SprigCast"})
    with urllib.request.urlopen(request, timeout=timeout) as response:  # opentdb.com, https only
        return json.loads(response.read() or b"{}")


class Stock:
    """Usable clues per category, kept in a small file, filled one call at a time (step(), on a helper thread)."""

    def __init__(self, path=None, load: Callable = lambda p: {}, save: Callable = lambda p, d: None,
                 get: Callable[[str], dict] = http_json):
        self.path, self._load, self._save, self._get = path, load, save, get
        data = load(path) or {}
        self.token = str(data.get("token") or "")
        self.token_at = float(data.get("token_at") or 0.0)
        self.clues: dict[int, list[Clue]] = {}
        for cat, rows in (data.get("clues") or {}).items():
            try:
                self.clues[int(cat)] = [Clue.from_kept(r) for r in rows]
            except (KeyError, TypeError, ValueError):
                continue
        self.played: list[str] = [str(x) for x in data.get("played") or []][-MOST_PLAYED:]
        self.empty: dict[int, float] = {int(k): float(v) for k, v in (data.get("empty") or {}).items()}
        self.last_call = 0.0
        self.error = ""  # why the last call failed ("" when it worked)

    def save(self) -> None:
        self._save(self.path, {"token": self.token, "token_at": self.token_at,
                               "clues": {str(k): [c.kept() for c in v] for k, v in self.clues.items()},
                               "played": self.played[-MOST_PLAYED:],
                               "empty": {str(k): v for k, v in self.empty.items()}})

    def fresh(self, cat: int) -> list[Clue]:
        played = set(self.played)
        return [c for c in self.clues.get(cat, []) if c.id not in played]

    def ready(self, cat: int) -> bool:
        return column_from(CATEGORIES.get(cat, ""), self.fresh(cat), random.Random(0)) is not None

    def wanted(self, cats=None, now: float | None = None) -> list[int]:
        """Categories to top up next: the ones asked for first, then any short of stock (one that came back empty
        is left alone for a day)."""
        now = time.time() if now is None else now
        cats = list(cats or ()) + [c for c in CATEGORIES if c not in (cats or ())]
        return [c for c in cats if len(self.fresh(c)) < STOCK_EACH and not (c in self.empty and now - self.empty[c] < 86400)]

    def _call(self, path: str, now: float) -> dict:
        self.last_call = now
        return self._get(f"{API}/{path}")

    def step(self, cats=None, now: float | None = None) -> bool:
        """One call to the site if one is due and something needs it. True when a call was made."""
        now = time.time() if now is None else now
        if now - self.last_call < CALL_GAP_S:
            return False
        todo = self.wanted(cats, now)
        if not todo:
            return False
        try:
            if not self.token or now - self.token_at > 5 * 3600:  # tokens lapse after 6 hours unused
                answer = self._call("api_token.php?command=request", now)
                self.token, self.token_at = str(answer.get("token") or ""), now
                self.error = ""
                self.save()
                return True
            cat = todo[0]
            answer = self._call(f"api.php?amount={FETCH_EACH}&category={cat}&type=multiple&encode=url3986"
                                f"&token={urllib.parse.quote(self.token)}", now)
        except Exception as exc:
            self.error = "offline"
            log.info("canopy quiz: questions not fetched (%s)", type(exc).__name__)
            return True
        self.token_at = now
        code = int(answer.get("response_code", -1))
        if code == 5:  # too many calls: wait the gap again
            return True
        if code in (3, 4):  # token gone, or every question of this category seen with it: a new token
            self.token = ""
            if code == 4:
                self.empty[cat] = now
            self.save()
            return True
        if code == 1 and not answer.get("results"):
            self.empty[cat] = now
            self.save()
            return True
        if code != 0:
            self.error = f"site said {code}"
            return True
        self.error = ""
        have = {c.id for c in self.clues.get(cat, [])}
        got = [c for c in (clue_from_opentdb(r) for r in answer.get("results") or []) if c is not None]
        new = [c for c in got if c.id not in have]
        self.clues[cat] = (self.clues.get(cat, []) + new)[-STOCK_EACH * 3:]
        if not new:
            self.empty[cat] = now
        log.info("canopy quiz: %d new questions for %s", len(new), CATEGORIES.get(cat, cat))
        self.save()
        return True

    def deal(self, columns: int, rng: random.Random, cats=None, round_no: int = 1,
             skip: set[int] = frozenset()) -> tuple[Board | None, list[int]]:
        """A board of `columns` categories from what's in stock (the asked-for ones first, the rest at random), and
        the categories it used. None when fewer than `columns` are ready."""
        played = set(self.played)
        order = [c for c in (cats or ()) if c in CATEGORIES and c not in skip]
        rest = [c for c in CATEGORIES if c not in order and c not in skip]
        rng.shuffle(rest)
        picked: list[Column] = []
        used: list[int] = []
        for cat in order + rest:
            if len(picked) >= columns:
                break
            column = column_from(CATEGORIES[cat], self.clues.get(cat, []), rng, played)
            if column is not None:
                picked.append(column)
                used.append(cat)
        if len(picked) < columns:
            return None, []
        return Board(round_no, picked), used

    def mark_played(self, clue: Clue) -> None:
        if clue.id not in self.played:
            self.played.append(clue.id)
        self.played = self.played[-MOST_PLAYED:]
        for cat, rows in self.clues.items():
            self.clues[cat] = [c for c in rows if c.id != clue.id]

    def ready_count(self, cats=None) -> int:
        return sum(1 for c in (cats or CATEGORIES) if self.ready(c))


# The game --------------------------------------------------------------------------------------------------------

@dataclass
class Player:
    key: str
    name: str
    platform: str
    score: int = 0
    right: int = 0
    wrong: int = 0


@dataclass
class Answer:
    key: str
    name: str
    platform: str
    text: str
    norm: str
    at: float
    right: bool
    points: int = 0


class Game:
    """One game at a time. States: "stopped" (no game), "board" (a tile to pick), "reading" (the clue shows, Fair
    Start), "open" (chat answers), "reveal" (the answer and who got it), "between" (round two next), "over"."""

    def __init__(self, rng: random.Random | None = None):
        self.rng = rng or random.Random()
        self.state = "stopped"
        self.boards: list[Board] = []
        self.round = 0
        self.players: dict[str, Player] = {}
        self.picker: str = ""  # who picks the next tile (key), "" for the streamer or SprigCast
        self.pick_until: float | None = None
        self.tile: tuple[int, int] | None = None
        self.clue: Clue | None = None
        self.value = 0
        self.open_at = self.close_at = self.next_at = 0.0
        self.answers: dict[str, Answer] = {}
        self.last: dict | None = None  # the clue just revealed: {"clue", "value", "answers"}
        self.results: list[dict] | None = None
        self.version = 0
        self.held = False
        self.held_left: float | None = None
        self.started = 0.0
        self.game_id = ""
        self.opened_at = self.revealed_at = -99.0  # when the clue on now came up, and when its answer showed
        self.gains: dict[str, int] = {}  # what the clue just revealed gave (or took from) each player
        self.rulings: list[tuple[str, bool, str]] = []  # (answer, what it was before, clue id): for Undo
        # Golden Acorn, Final Bloom and the tiebreaker: "special" says which one the clue on now is ("" for none)
        self.special = ""
        self.wagers: dict[str, int] = {}
        self.wager_until = 0.0
        self.final_clue: Clue | None = None
        self.tie_clue: Clue | None = None
        self.finalists: list[str] = []
        self.tied: list[str] = []
        self.tie_winner = ""
        # the way to play; Contestants' seats and buzzers; Platform Teams' scores
        self.mode = "everyone"
        self.places: tuple[str, ...] = PLACES  # the platforms playing (the teams)
        self.team_average = False
        self.team_winner = ""
        self.team_results: list[dict] | None = None
        self.seats = CONTESTANTS_DEFAULT
        self.contestants: list[str] = []
        self.joined: dict[str, tuple[str, str]] = {}  # key: (name, platform), in the order they joined
        self.heard: dict[str, tuple[str, str]] = {}  # anyone who talked while joining: the random fill
        self.join_until = 0.0
        self.buzzes: list[tuple[float, str]] = []  # (when it was pressed, allowing for its platform's delay, key)
        self.gather_until = 0.0
        self.buzz_left = 0.0  # the buzz clock while it's stopped
        self.answerer = ""
        self.answer_until = 0.0
        self.answer_span = float(CONTEST_ANSWER_S_DEFAULT)
        self.locked: dict[str, float] = {}  # an early buzz: that contestant can't buzz again before this
        self.tried: set[str] = set()  # contestants who've had their go at the clue on now
        self.along: dict[str, Player] = {}  # Contestants: the rest of chat playing along, for fun points
        self.along_answers: dict[str, Answer] = {}
        self.before: dict[str, int] = {}  # scores when the clue opened (what it gave shows at the reveal)
        self.reveal_due = False
        self.cues: list[tuple[int, str]] = []  # the moments' sounds: (number, name), newest last
        self._cue = 0

    def changed(self) -> None:
        self.version += 1

    def cue(self, name: str) -> None:
        """A moment's sound, for the leaf to play once (it remembers the last number it played)."""
        self._cue += 1
        self.cues = [*self.cues[-7:], (self._cue, name)]

    @property
    def board(self) -> Board | None:
        return self.boards[self.round - 1] if 0 < self.round <= len(self.boards) else None

    # Starting and moving on

    def start(self, boards: list[Board], now: float, final: Clue | None = None, tie: Clue | None = None,
              settings: dict[str, Any] | None = None, places: tuple[str, ...] = PLACES) -> None:
        settings = settings or {}
        mode = str(settings.get("mode") or "everyone")
        self.mode = mode if mode in MODES else "everyone"
        self.places = tuple(places) or PLACES
        self.team_average = str(settings.get("team_score") or "total") == "average"
        self.team_winner, self.team_results = "", None
        self.seats = int(_num(settings, "contestants", CONTESTANTS_DEFAULT, 1, 4))
        self.answer_span = _num(settings, "contest_answer_s", CONTEST_ANSWER_S_DEFAULT, 5, 30)
        self.contestants, self.joined, self.heard, self.along, self.along_answers = [], {}, {}, {}, {}
        self._clear_buzz()
        self.boards, self.round = list(boards), 1
        self.final_clue = final if settings.get("final_bloom", True) else None
        self.tie_clue = tie if settings.get("tiebreaker", True) else None
        self.special, self.wagers, self.finalists, self.tied, self.tie_winner = "", {}, [], [], ""
        for board in self.boards:  # one Golden Acorn in round one, two in round two (never on the top row)
            board.acorns = set()
            if settings.get("golden_acorns", True):
                spots = [(c, r) for c in range(len(board.columns)) for r in range(1, len(board.columns[c].clues))]
                want = 1 if board.round == 1 else 2
                marked = [(c, r) for c, col in enumerate(board.columns) for r in sorted(col.marks)]  # a pack's own
                self.rng.shuffle(marked)
                board.acorns = set(marked[:want])
                rest = [s for s in spots if s not in board.acorns]
                board.acorns |= set(self.rng.sample(rest, min(len(rest), want - len(board.acorns))))
        self.players, self.answers, self.last, self.results = {}, {}, None, None
        self.picker, self.tile, self.clue = "", None, None
        self.held, self.held_left, self.started = False, None, now
        self.game_id = f"{self.rng.getrandbits(32):08x}"  # the Twitch extension's Final Bloom answers name it
        if self.mode == "contestants":  # chat joins first, then the seats are filled
            self.state = "joining"
            self.join_until = now + _num(settings, "join_s", JOIN_S_DEFAULT, 10, 120)
            self.changed()
            return
        self._to_board(now)

    # Contestants: joining, seats, buzzing

    def _clear_buzz(self) -> None:
        self.buzzes, self.answerer, self.locked, self.tried, self.reveal_due = [], "", {}, set(), False

    def contest(self) -> bool:
        """The clue on now is buzzed for (Contestants mode, and not a Golden Acorn, Final Bloom or tiebreaker)."""
        return self.mode == "contestants" and not self.special

    def join(self, key: str, name: str, platform: str) -> bool:
        if self.state != "joining" or self.held or key in self.joined:
            return False
        self.joined[key] = (name, platform)
        self.changed()
        return True

    def hear(self, key: str, name: str, platform: str) -> None:
        """Someone talked while chat was joining: if too few join, the empty seats go to talkers at random."""
        if self.state == "joining" and key not in self.heard:
            self.heard[key] = (name, platform)

    def seat(self, now: float, settings: dict[str, Any]) -> dict:
        """The joining time is up: the seats are filled from who joined (at random when more did), then from who
        talked. Nobody at all: the game is played Everyone Plays instead."""
        joined = list(self.joined)
        self.rng.shuffle(joined)
        picked = joined[:self.seats]
        talkers = [k for k in self.heard if k not in self.joined]
        self.rng.shuffle(talkers)
        picked += talkers[:self.seats - len(picked)]
        if not picked:
            self.mode = "everyone"
            self._to_board(now, _num(settings, "pick_s", PICK_S_DEFAULT, 3, 60))
            return {"kind": "no_contestants"}
        self.contestants = picked
        for key in picked:
            name, platform = self.joined.get(key) or self.heard[key]
            self.players[key] = Player(key, name, platform)
        self.picker = picked[0]
        self._to_board(now, _num(settings, "pick_s", PICK_S_DEFAULT, 3, 60))
        return {"kind": "seated", "names": [(self.players[k].name, self.players[k].platform) for k in picked],
                "picker": self.players[self.picker].name}

    def delay(self, platform: str, settings: dict[str, Any]) -> float:
        """How much later a platform's chat reaches SprigCast (YouTube's comes a few seconds after the others)."""
        return _num(settings, "youtube_extra_s", YOUTUBE_EXTRA_S_DEFAULT, 0, 15) if platform == "youtube" else 0.0

    def buzz(self, key: str, platform: str, now: float, settings: dict[str, Any]) -> str:
        """A contestant's !buzz: "in" (it counts), "early" (before the light: locked out a moment) or ""."""
        if not self.contest() or key not in self.contestants or key in self.tried or self.held:
            return ""
        pressed = now - self.delay(platform, settings)  # when they pressed it, as near as we can tell
        if self.state == "reading" or self.state == "open" and pressed < self.open_at:
            self.locked[key] = max(self.locked.get(key, 0.0), pressed + EARLY_LOCK_S)
            return "early"
        if self.state not in ("open", "buzzed") or pressed < self.locked.get(key, -1e9) \
                or any(k == key for _t, k in self.buzzes) or now > self.close_time(platform, settings):
            return ""
        self.buzzes.append((pressed, key))
        if self.state == "open":  # the first buzz: the clock stops while the others' buzzes catch up
            self.state = "buzzed"
            self.buzz_left = max(0.0, self.close_at - now)
            wait = BUZZ_GATHER_S
            if platform != "youtube" and any(self.players[k].platform == "youtube" for k in self.contestants
                                             if k != key and k not in self.tried):
                wait += self.delay("youtube", settings)  # a YouTube contestant's buzz arrives later
            self.gather_until = now + wait
            self.cue("buzz")
        self.changed()
        return "in"

    def _go_on(self, now: float, settings: dict[str, Any]) -> list[dict]:
        """After a contestant's wrong answer (or none): the others may buzz with the time left, else the answer."""
        left = [k for k in self.contestants if k not in self.tried]
        if not left or self.buzz_left <= 0.2:
            return [self.reveal(now, settings)]
        self.state, self.answerer, self.buzzes = "open", "", []
        self.close_at = now + self.buzz_left
        self.changed()
        return []

    def _to_board(self, now: float, pick_s: float = PICK_S_DEFAULT) -> None:
        self.state, self.tile, self.clue, self.answers = "board", None, None, {}
        self.pick_until = now + pick_s if self.picker else now + 3.0
        self.changed()

    def open_tile(self, column: int, row: int, now: float, settings: dict[str, Any]) -> bool:
        board = self.board
        if self.state != "board" or board is None or not (0 <= column < len(board.columns)) \
                or row not in board.columns[column].open_rows():
            return False
        board.columns[column].used.add(row)
        self.tile, self.clue, self.value = (column, row), board.columns[column].clues[row], board.values[row]
        self.answers = {}
        self.special = ""
        if (column, row) in board.acorns and self.picker in self.players:
            # A Golden Acorn: only the picker plays it, for as many of their points as they dare
            self.special, self.wagers, self.state = "acorn", {}, "wager"
            self.opened_at = now
            self.wager_until = now + _num(settings, "wager_s", WAGER_S_DEFAULT, 5, 60)
            self.cue("acorn")
            self.changed()
            return True
        self.cue("pick")
        self._read(now, settings)
        return True

    def _read(self, now: float, settings: dict[str, Any]) -> None:
        """The clue shows: time to read it, Fair Start, then answers open."""
        self.state = "reading"
        self.opened_at = now
        read = min(10.0, 2.0 + len(self.clue.text) * 0.045)  # long enough to read it out loud
        self.open_at = now + read + _num(settings, "fair_start_s", FAIR_START_S_DEFAULT, 0, 15)
        long = _num(settings, "final_answer_s", FINAL_ANSWER_S_DEFAULT, 10, 120) if self.special == "final" \
            else _num(settings, "buzz_s", BUZZ_S_DEFAULT, 5, 30) if self.contest() \
            else _num(settings, "answer_s", ANSWER_S_DEFAULT, 5, 120)
        self.close_at = self.open_at + long
        self._clear_buzz()
        self.along_answers = {}
        self.before = {k: p.score for k, p in self.players.items()}
        self.changed()

    def most_wager(self, key: str) -> int:
        """The most a player may wager now: a Golden Acorn lets them go up to the board's top value even with
        fewer points (as on the show); Final Bloom only up to what they have."""
        player = self.players.get(key)
        score = player.score if player else 0
        if self.special == "acorn":
            board = self.board
            return max(score, board.values[-1] if board else 0)
        return max(0, score)

    def wager(self, key: str, amount: int, now: float, settings: dict[str, Any]) -> int | None:
        """A player's wager (clamped to what's allowed), or None when they can't wager now."""
        if self.state != "wager" or self.held:
            return None
        if self.special == "acorn" and key != self.picker or self.special == "final" and key not in self.finalists:
            return None
        least = LEAST_WAGER if self.special == "acorn" else 0
        amount = max(least, min(int(amount), self.most_wager(key)))
        self.wagers[key] = amount
        self.changed()
        if self.special == "acorn" or all(k in self.wagers for k in self.finalists):
            self._read(now, settings)  # everyone's in: the clue shows now
        return amount

    def pick_any(self, now: float, settings: dict[str, Any]) -> bool:
        """SprigCast picks: the cheapest tile left in a random category (the show's usual way down a column)."""
        board = self.board
        if board is None or board.done():
            return False
        columns = [c for c, col in enumerate(board.columns) if col.open_rows()]
        column = self.rng.choice(columns)
        return self.open_tile(column, board.columns[column].open_rows()[0], now, settings)

    def pick(self, key: str, words: list[str], now: float, settings: dict[str, Any]) -> bool:
        """The picker's !quiz 3 400 (or !quiz science 400, or just !quiz science for its cheapest tile)."""
        if self.state != "board" or not self.picker or key != self.picker:
            return False
        board = self.board
        spot = find_tile(board, words) if board is not None else None
        return spot is not None and self.open_tile(*spot, now, settings)

    def close_time(self, platform: str, settings: dict[str, Any]) -> float:
        extra = _num(settings, "youtube_extra_s", YOUTUBE_EXTRA_S_DEFAULT, 0, 15) if platform == "youtube" else 0.0
        return self.close_at + extra

    def answer(self, key: str, name: str, platform: str, text: str, now: float,
               settings: dict[str, Any]) -> Answer | None:
        """A chat line while answers are open: the viewer's first answer for this clue counts, the rest are talk."""
        if self.contest():
            return self._contest_answer(key, name, platform, text, now, settings)
        if self.state != "open" or self.clue is None or key in self.answers or self.held:
            return None
        if (self.special == "acorn" and key != self.picker or self.special == "final" and key not in self.wagers
                or self.special == "tie" and key not in self.tied):
            return None  # this clue is only theirs
        if now > self.close_time(platform, settings):
            return None
        text = answer_of(text)
        if not text:
            return None
        right = is_right(text, self.clue.answers())
        got = Answer(key, name, platform, text, normalise(text), now, right)
        self.answers[key] = got
        player = self.players.get(key)
        if player is None:
            player = self.players[key] = Player(key, name, platform)
        player.name = name or player.name
        self.changed()
        return got

    def _contest_answer(self, key: str, name: str, platform: str, text: str, now: float,
                        settings: dict[str, Any]) -> Answer | None:
        """Contestants: the one who buzzed answers; the rest of chat may play along (not the other contestants)."""
        if self.clue is None or self.held or self.state not in ("open", "buzzed", "answering"):
            return None
        if key in self.contestants:
            if self.state != "answering" or key != self.answerer or key in self.answers:
                return None
        elif not settings.get("play_along", True) or key in self.along_answers:
            return None
        text = answer_of(text)
        if not text:
            return None
        got = Answer(key, name, platform, text, normalise(text), now, is_right(text, self.clue.answers()))
        if key in self.contestants:
            self.answers[key] = got
        else:
            self.along_answers[key] = got
            fan = self.along.get(key)
            if fan is None:
                fan = self.along[key] = Player(key, name, platform)
            fan.name = name or fan.name
        self.changed()
        return got

    def score_clue(self, settings: dict[str, Any]) -> None:
        """Every answer's points for the clue on now (again after a ruling changes one)."""
        cost = WRONG_COST.get(str(settings.get("wrong_cost") or "half"), 0.5)
        bonus = bool(settings.get("speed_bonus", True)) and not self.special and self.mode != "contestants"
        wagered = self.special in ("acorn", "final")
        placed: dict[str, int] = {}
        for got in sorted(self.answers.values(), key=lambda a: a.at):
            player = self.players.get(got.key)
            if player is None:
                continue
            player.score -= got.points
            if got.points > 0:
                player.right -= 1
            elif got.points < 0:
                player.wrong -= 1
            if self.special == "tie":
                got.points = 0  # the tiebreaker changes no score: it only says who's first
            elif wagered:
                got.points = self.wagers.get(got.key, 0) * (1 if got.right else -1)
                if got.right:
                    player.right += 1
                elif got.points:
                    player.wrong += 1
            elif got.right:
                n = placed.get(got.platform, 0)
                placed[got.platform] = n + 1
                got.points = self.value + (round(self.value * SPEED_BONUS[n]) if bonus and n < len(SPEED_BONUS) else 0)
                player.right += 1
            else:
                got.points = -round(self.value * cost)
                if got.points:
                    player.wrong += 1
            player.score += got.points

    def _ruled(self) -> dict[str, Answer]:
        """The answers a ruling changes: the clue being shown, or the last one once the board is back."""
        return self.answers if self.state in ("open", "buzzed", "answering", "reveal") \
            else (self.last or {}).get("answers") or {}

    def tally(self) -> list[dict]:
        """Every different answer to the clue on now (or the last one), most typed first: what the host rules on."""
        rows: dict[str, dict] = {}
        for got in sorted(self._ruled().values(), key=lambda a: a.at):
            row = rows.setdefault(got.norm, {"answer": got.text, "count": 0, "right": got.right})
            row["count"] += 1
        return sorted(rows.values(), key=lambda r: (-r["count"], r["answer"].lower()))

    def undo(self, settings: dict[str, Any]) -> int:
        """The host's last ruling taken back (only while its clue is still the one shown or the last one)."""
        if not self.rulings:
            return 0
        norm, was, clue_id = self.rulings[-1]
        clue = self.clue if self._ruled() is self.answers else (self.last or {}).get("clue")
        if clue is None or clue.id != clue_id:
            self.rulings = []
            return 0
        self.rulings.pop()
        return self.rule(norm, was, settings, record=False)

    def rule(self, answer: str, right: bool, settings: dict[str, Any], record: bool = True) -> int:
        """The host says an answer is right (or wrong) after all: everyone who typed it is scored again. How many
        answers it changed. Works on the clue being revealed, or the last one once the board is back."""
        norm = normalise(answer)
        if not norm:
            return 0
        answers = self._ruled()
        changed = 0
        for got in answers.values():
            if got.norm == norm and got.right != right:
                got.right = right
                changed += 1
        if changed and record:
            clue = self.clue if answers is self.answers else (self.last or {}).get("clue")
            self.rulings = [*self.rulings[-19:], (norm, not right, clue.id if clue else "")]
        if changed:
            if answers is not self.answers:  # the last clue: score it as it was
                keep = (self.answers, self.value, self.clue)
                self.answers, self.value, self.clue = answers, self.last["value"], self.last["clue"]
                self.score_clue(settings)
                self.answers, self.value, self.clue = keep
            else:
                self.score_clue(settings)
                if self.contest() and self.state in ("open", "buzzed", "answering") \
                        and any(a.right for a in self.answers.values()):
                    self.reveal_due = True  # a contestant's answer was right after all: show it
            self.changed()
        return changed

    def tick(self, now: float, settings: dict[str, Any]) -> list[dict]:
        """Once a second: the game's clock. What happened, for chat (each a dict with a "kind")."""
        if self.held or self.state in ("stopped", "over"):
            return []
        out: list[dict] = []
        if self.reveal_due and self.state in ("open", "buzzed", "answering"):
            out.append(self.reveal(now, settings))
        elif self.state == "joining" and now >= self.join_until:
            out.append(self.seat(now, settings))
        elif self.state == "buzzed" and now >= self.gather_until:
            pressed, key = min(self.buzzes)  # the earliest press, allowing for each platform's delay
            self.state, self.answerer, self.buzzes = "answering", key, []
            self.tried.add(key)
            self.answer_until = now + self.answer_span
            self.changed()
            out.append({"kind": "buzzed", "name": self.players[key].name})
        elif self.state == "answering" and (self.answerer in self.answers or now >= self.answer_until):
            got = self.answers.get(self.answerer)
            if got is not None and got.right:
                out.append(self.reveal(now, settings))
            else:
                player = self.players[self.answerer]
                if got is None:  # no answer in time: it costs the same as a wrong one
                    self.answers[self.answerer] = Answer(player.key, player.name, player.platform, "", "", now, False)
                self.score_clue(settings)
                self.cue("wrong")
                out.append({"kind": "miss", "name": player.name, "late": got is None,
                            "lost": -self.answers[self.answerer].points})
                out.extend(self._go_on(now, settings))
        elif self.state == "wager" and now >= self.wager_until:
            if self.special == "acorn":  # the picker said nothing: the tile's own value
                self.wagers.setdefault(self.picker, min(self.value, self.most_wager(self.picker)))
            for key in self.finalists:
                self.wagers.setdefault(key, 0)  # no wager: they play for nothing
            self._read(now, settings)
            out.append({"kind": "wagers_in"})
        elif self.state == "open" and self.special == "tie" and any(a.right for a in self.answers.values()):
            out.append(self.reveal(now, settings))  # the first right answer wins it at once
        elif self.state == "reading" and now >= self.open_at:
            self.state = "open"
            self.cue("open")
            self.changed()
            out.append({"kind": "open"})
        elif self.state == "open" and 0 < self.close_at - now <= 5.0:
            self.cue("tick")  # the last 5 seconds (Twitch's and Kick's window)
        elif self.state == "open" and now >= self.close_time("youtube", settings):
            out.append(self.reveal(now, settings))
        elif self.state == "open" and self.contest() and all(k in self.tried for k in self.contestants):
            out.append(self.reveal(now, settings))
        elif self.state == "reveal" and now >= self.next_at:
            out.extend(self.after_reveal(now, settings))
        elif self.state == "between" and now >= self.next_at:
            self.round += 1
            self.picker = self._lowest() or self.picker
            self._to_board(now, _num(settings, "pick_s", PICK_S_DEFAULT, 3, 60))
            out.append({"kind": "round", "round": self.round})
        elif self.state == "board" and self.pick_until is not None and now >= self.pick_until:
            if settings.get("auto_pick", True):
                if self.pick_any(now, settings):
                    out.append({"kind": "clue", "by": ""})
            else:
                self.pick_until = None  # waits for the streamer
                self.changed()
        return out

    def reveal(self, now: float, settings: dict[str, Any]) -> dict:
        if self.special == "final":  # a finalist who didn't answer loses their wager, as a wrong answer would
            for key in self.finalists:
                player = self.players.get(key)
                if key not in self.answers and player is not None and self.wagers.get(key):
                    self.answers[key] = Answer(key, player.name, player.platform, "", "", now, False)
        before = dict(self.before) if self.contest() else {k: p.score for k, p in self.players.items()}
        self.score_clue(settings)
        self.reveal_due = False
        if self.contest():  # chat playing along: fun points for a right answer, nothing lost for a wrong one
            for got in self.along_answers.values():
                fan = self.along.get(got.key)
                if fan is not None and got.right:
                    got.points = self.value
                    fan.score += self.value
                    fan.right += 1
        self.gains = {k: p.score - before.get(k, 0) for k, p in self.players.items() if p.score != before.get(k, 0)}
        self.state = "reveal"
        self.revealed_at = now
        self.next_at = now + _num(settings, "reveal_s", REVEAL_S_DEFAULT, 3, 30)
        right = sorted((a for a in self.answers.values() if a.right), key=lambda a: a.at)
        self.cue("right" if right else "nobody")
        if self.special == "tie" and right:
            self.tie_winner = right[0].key
        elif right and self.special != "final":
            self.picker = right[0].key
        self.last = {"clue": self.clue, "value": self.value, "answers": self.answers}
        contest = self.contest()
        self.answerer, self.buzzes = "", []
        self.changed()
        return {"kind": "reveal", "answer": self.clue.answer if self.clue else "", "right": len(right),
                "answered": len(self.answers), "first": [a.name for a in right[:6]], "special": self.special,
                "wager": self.wagers.get(self.picker, 0) if self.special == "acorn" else 0, "contest": contest,
                "along": sum(1 for a in self.along_answers.values() if a.right) if contest else 0,
                "wrong": [a.name for a in (self.along_answers if contest else self.answers).values()
                          if a.text and not a.right]}

    def after_reveal(self, now: float, settings: dict[str, Any]) -> list[dict]:
        special, self.special = self.special, ""
        if special == "final":
            return self._after_final(now, settings)
        if special == "tie":
            return [self.finish(now)]
        board = self.board
        if board is not None and not board.done():
            self._to_board(now, _num(settings, "pick_s", PICK_S_DEFAULT, 3, 60))
            return [{"kind": "board", "picker": self.players[self.picker].name if self.picker in self.players else ""}]
        return self.end_round(now, settings)

    def end_round(self, now: float, settings: dict[str, Any] | None = None) -> list[dict]:
        settings = settings or {}
        if self.round < len(self.boards):
            self.state, self.next_at, self.tile, self.clue = "between", now + ROUND_BREAK_S, None, None
            self.cue("round")
            self.changed()
            return [{"kind": "between", "round": self.round + 1}]
        finalists = [p.key for p in self.ranked() if p.score > 0]
        if self.final_clue is not None and finalists:
            # Final Bloom: the category shows, everyone with points wagers, then one clue and one answer each
            self.special, self.state, self.tile, self.answers = "final", "wager", None, {}
            self.clue, self.value, self.final_clue = self.final_clue, 0, None
            self.finalists, self.wagers = finalists, {}
            self.opened_at = now
            self.wager_until = now + _num(settings, "final_wager_s", FINAL_WAGER_S_DEFAULT, 10, 120)
            self.cue("final")
            self.changed()
            return [{"kind": "final", "category": self.clue.category, "players": len(finalists)}]
        return self._after_final(now, settings)

    def _after_final(self, now: float, settings: dict[str, Any]) -> list[dict]:
        """A tie at the top: one sudden-death clue between them (first right answer wins), else the end."""
        top = self.ranked()
        tied = [p.key for p in top if top and p.score == top[0].score] if top and top[0].score > 0 else []
        if self.mode == "teams":  # teams tied at the top: everyone on them plays the tiebreaker for their team
            teams = self.team_scores()
            best = [t["place"] for t in teams if teams and t["score"] == teams[0]["score"]] \
                if teams and teams[0]["score"] > 0 else []
            tied = [p.key for p in top if p.platform in best] if len(best) > 1 else []
        if self.tie_clue is not None and len(tied) > 1:
            self.special, self.tied, self.tile, self.answers, self.value = "tie", tied, None, {}, 0
            self.clue, self.tie_clue = self.tie_clue, None
            self.cue("round")
            self._read(now, settings)
            names = [self.places_named(t["place"]) for t in self.team_scores() if any(
                self.players[k].platform == t["place"] for k in tied)] if self.mode == "teams" \
                else [self.players[k].name for k in tied]
            return [{"kind": "tie", "names": names, **({"teams": True} if self.mode == "teams" else {})}]
        return [self.finish(now)]

    def finish(self, now: float) -> dict:
        """The game is over: its standings (best first)."""
        self.cue("over")
        self.state, self.tile, self.clue = "over", None, None
        self.results = [{"key": p.key, "name": p.name, "platform": p.platform, "score": p.score, "right": p.right,
                         "wrong": p.wrong} for p in self.ranked()]
        if self.mode == "teams" and self.tie_winner in self.players:
            self.team_winner = self.players[self.tie_winner].platform
        self.team_results = self.team_scores() if self.mode == "teams" else None
        along = sorted(self.along.values(), key=lambda p: (-p.score, p.name.lower()))
        self.changed()
        return {"kind": "over", "results": self.results, "teams": self.team_results,
                "along": [{"name": p.name, "platform": p.platform, "score": p.score} for p in along[:3] if p.score > 0]}

    def skip(self, now: float, settings: dict[str, Any]) -> list[dict]:
        """The clue on now is dropped (nobody scores) and the board comes back."""
        if self.state in ("reading", "open", "buzzed", "answering", "wager"):
            self.answers = {}
            for key, score in self.before.items():  # a contestant's miss on a dropped clue doesn't count
                if key in self.players and self.contest():
                    self.players[key].score = score
            self.last = None
            return self.after_reveal(now, settings)
        return []

    def next_round(self, now: float, settings: dict[str, Any]) -> list[dict]:
        if self.state in ("board", "reveal", "between") and self.round < len(self.boards):
            self.state, self.next_at = "between", now
            return self.tick(now, settings)
        if self.state in ("board", "reveal"):
            self.special = ""
            return self.end_round(now, settings)  # the last round: on to Final Bloom (or the end)
        return []

    def close_now(self, now: float, settings: dict[str, Any]) -> dict | None:
        if self.state == "wager":
            self.wager_until = now
            events = self.tick(now, settings)
            return events[0] if events else None
        if self.state == "joining":
            return self.seat(now, settings)
        if self.state == "reading":
            self.open_at = now
            self.state = "open"
            self.changed()
            return {"kind": "open"}
        if self.state in ("open", "buzzed", "answering"):
            return self.reveal(now, settings)
        return None

    def pause(self, now: float) -> None:
        if not self.held and self.state not in ("stopped", "over"):
            self.held = True
            self.held_at = now
            self.changed()

    def resume(self, now: float) -> None:
        if self.held:
            gone = now - getattr(self, "held_at", now)
            self.open_at += gone
            self.close_at += gone
            self.next_at += gone
            self.wager_until += gone
            self.join_until += gone
            self.gather_until += gone
            self.answer_until += gone
            if self.pick_until is not None:
                self.pick_until += gone
            self.held = False
            self.changed()

    # Reading it

    def team_scores(self) -> list[dict]:
        """Platform Teams: each team's score (the sum of its players', or their average), best first."""
        out = []
        for place in self.places:
            players = [p for p in self.players.values() if p.platform == place]
            total = sum(p.score for p in players)
            score = round(total / len(players)) if self.team_average and players else total
            out.append({"place": place, "score": score, "players": len(players)})
        order = {p: i for i, p in enumerate(self.places)}
        return sorted(out, key=lambda t: (-t["score"], t["place"] != self.team_winner, order[t["place"]]))

    @staticmethod
    def places_named(place: str) -> str:
        return {"twitch": "Twitch", "youtube": "YouTube", "kick": "Kick"}.get(place, place.title())

    def ranked(self) -> list[Player]:
        return sorted(self.players.values(), key=lambda p: (-p.score, p.key != self.tie_winner, -p.right,
                                                            p.name.lower()))

    def _lowest(self) -> str:
        """Round two starts with the lowest scorer who has played picking, as on the show."""
        players = [p for p in self.players.values() if p.right or p.wrong]
        return min(players, key=lambda p: (p.score, p.name.lower())).key if players else ""

    def counts(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for got in self.answers.values():
            out[got.platform] = out.get(got.platform, 0) + 1
        return out


def find_tile(board: Board, words: list[str]) -> tuple[int, int] | None:
    """A tile named in chat: a column by number (1-6) or by the start of its name, and a value (or the cheapest)."""
    words = [w.strip().lower().rstrip(",.") for w in words if w.strip()]
    if not words:
        return None
    value = None
    if words[-1].isdigit() and int(words[-1]) in board.values:
        value = int(words.pop())
    if not words:
        return None
    pick = " ".join(words)
    column = None
    if pick.isdigit() and 1 <= int(pick) <= len(board.columns):
        column = int(pick) - 1
    else:
        named = normalise(pick)
        for c, col in enumerate(board.columns):
            if named and normalise(col.name).startswith(named):
                column = c
                break
    if column is None:
        return None
    rows = board.columns[column].open_rows()
    if not rows:
        return None
    if value is None:
        return column, rows[0]
    row = board.values.index(value)
    return (column, row) if row in rows else None


def leaves_for(results: list[dict], rate: int = LEAF_RATE_DEFAULT,
               top: tuple[int, ...] = TOP_LEAVES_DEFAULT) -> list[tuple[dict, int]]:
    """Each player's Leaves at the end: their score / rate (never below 0), plus the top 3's bonus for a score
    above 0."""
    rate = max(1, int(rate))
    out = []
    for i, row in enumerate(results):
        leaves = max(0, int(row["score"])) // rate
        if i < len(top) and row["score"] > 0:
            leaves += max(0, int(top[i]))
        if leaves:
            out.append((row, leaves))
    return out


def clock(seconds: float | None) -> str:
    if seconds is None:
        return ""
    seconds = max(0, int(seconds + 0.999))
    return f"{seconds // 60}:{seconds % 60:02d}" if seconds >= 60 else str(seconds)


def _num(settings: dict[str, Any], key: str, default: float, low: float, high: float) -> float:
    try:
        value = float(settings.get(key, default))
    except (TypeError, ValueError):
        value = float(default)
    return min(high, max(low, value))
