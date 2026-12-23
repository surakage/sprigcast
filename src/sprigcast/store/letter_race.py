"""Letter Race: a letter and a category on your stream, and chat races to answer (Twitch, YouTube and Kick).

Add Letter Race (+ → Plugins → Letter Race): it gets a sprig of its own with the round card. Each round picks a
letter and a category ("An animal", "Something in a kitchen"). Viewers type an answer that starts with that letter;
each viewer's first answer counts. When Answer Time ends the answers show for Review Time: moderators can throw one
out with !nope <answer>. Then an answer only one viewer gave wins Unique Leaves, one that others gave too wins Shared
Leaves (Chat Bot points). Restart On Its Own (on): the next round starts after the review; off, it waits for you.
Your blocked chat words never count.

Boards: this month's (Leaves won, starts again on the 1st) and each viewer's best round. Controls (right-click,
hotkeys, the Stream Deck's Run action, the phone's deck, apps): letterrace.get, letterrace.next, letterrace.stop.
Moderators: !letters next, !letters stop, !nope <answer>.

Light: it reads the chat SprigCast already has once a second, only while the leaf is in your garden.

A SprigCast store plugin: add it from Tools → Plugin store.
"""

from __future__ import annotations

import logging
import random
import time
from typing import Any

import numpy as np

from sprigcast import community, stream_games as sg
from sprigcast.chat.feed import CHAT_READERS, FEED
from sprigcast.control.native import register_action
from sprigcast.core import painted
from sprigcast.core.source import Source, register

log = logging.getLogger(__name__)

PLUGIN = {"id": "letter_race", "name": "Letter Race", "version": 1, "adds": "Source",
          "platforms": ("twitch", "youtube", "kick"),
          "works_with": "Chat on Twitch, YouTube and Kick",
          "about": "A letter and a category: chat races to answer, and answers nobody else gave win more Leaves.",
          "new": "New: a letter, a category, and chat's answers; unique answers win double."}

KIND = "letter_race"
CHAT_READERS.add(KIND)
W, H = 1280, 720
LETTERS = "ABCDEFGHIJKLMNOPRSTW"
CATEGORIES = "\n".join((
    "An animal", "A food", "Something in a kitchen", "A city", "A country", "A fruit or vegetable", "A job",
    "Something you take on a trip", "A sport or game", "A color", "Something in a garden", "A drink",
    "A name", "Something cold", "Something that flies", "A musical instrument", "Something in a bedroom",
    "A word that describes the weather", "Something you wear", "A hobby", "A school subject", "A plant or flower",
    "A breakfast food", "Something round", "Something you find at the beach", "A dessert", "A vehicle",
    "Something with buttons", "A board or card game", "Something soft"))
MOST_SHOWN = 18


def categories_of(text: str) -> list[str]:
    return [c.strip()[:48] for c in str(text or "").splitlines() if c.strip()]


def fits(text: str, letter: str) -> str:
    """The answer as compared ("" when it doesn't start with the letter or isn't an answer)."""
    if not text or text.lstrip().startswith(("!", "@")):
        return ""
    answer = sg.plain(text)
    if not answer or len(answer) < 2 or len(answer) > 40 or len(answer.split()) > 5:
        return ""
    return answer if answer[0] == letter.lower() else ""


class Game:
    def __init__(self, rng: random.Random | None = None):
        self.rng = rng or random.Random()
        self.state = "stopped"  # "answering", "review", "done" (scored, the pause), "waiting", "stopped"
        self.letter = ""
        self.category = ""
        self.answers: dict[str, dict] = {}  # key -> {"name", "place", "answer", "shown"}
        self.thrown: set[str] = set()
        self.ends = 0.0
        self.next_at: float | None = None
        self.scores: list[dict] = []
        self.version = 0
        self._order: list[str] = []

    def start(self, categories: list[str], now: float, settings: dict[str, Any]) -> bool:
        if not categories:
            return False
        if not self._order:
            self._order = categories[:]
            self.rng.shuffle(self._order)
        self.category = self._order.pop()
        self.letter = self.rng.choice(LETTERS)
        self.answers, self.thrown, self.scores, self.next_at = {}, set(), [], None
        self.ends = now + max(10, int(settings.get("answer_s", 40) or 40))
        self.state = "answering"
        self.version += 1
        return True

    def answer(self, key: str, name: str, place: str, text: str) -> bool:
        if self.state != "answering" or key in self.answers:
            return False
        answer = fits(text, self.letter)
        if not answer:
            return False
        self.answers[key] = {"name": name, "place": place, "answer": answer, "shown": " ".join(text.split())[:40]}
        self.version += 1
        return True

    def throw_out(self, text: str) -> bool:
        answer = sg.plain(text)
        if self.state not in ("answering", "review") or not answer:
            return False
        self.thrown.add(answer)
        self.version += 1
        return True

    def counts(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for row in self.answers.values():
            if row["answer"] not in self.thrown:
                out[row["answer"]] = out.get(row["answer"], 0) + 1
        return out

    def score(self, settings: dict[str, Any]) -> list[dict]:
        counts = self.counts()
        unique, shared = int(settings.get("unique_leaves", 20) or 0), int(settings.get("shared_leaves", 8) or 0)
        self.scores = [{"key": k, "name": r["name"], "place": r["place"], "answer": r["shown"],
                        "leaves": unique if counts[r["answer"]] == 1 else shared}
                       for k, r in self.answers.items() if r["answer"] in counts]
        return self.scores

    def tick(self, now: float, settings: dict[str, Any]) -> str:
        """"review" (answers close), "scored" (review over: score now), "next" (start a round now) or ""."""
        if self.state == "answering" and now >= self.ends:
            self.state, self.ends = "review", now + max(0, int(settings.get("review_s", 10) or 0))
            self.version += 1
            return "review"
        if self.state == "review" and now >= self.ends:
            auto = settings.get("auto_restart", True)
            self.state = "done" if auto else "waiting"
            self.next_at = now + max(3, int(settings.get("next_s", 8) or 8)) if auto else None
            self.version += 1
            return "scored"
        if self.state == "done" and self.next_at is not None and now >= self.next_at:
            return "next"
        return ""

    def stop(self) -> None:
        self.state, self.next_at = "stopped", None
        self.version += 1


GAME = Game()
BOARD = sg.account_board("letter_race.json")
READER = sg.ChatReader()
_STATE = {"held": False}


def _blocked():
    try:
        from sprigcast.chat import word_filter

        return word_filter.pattern(word_filter.load()[0])
    except Exception:  # noqa: BLE001
        return None


def _start(settings: dict[str, Any], now: float) -> None:
    sg.turn_month(BOARD, settings, "Letter Race", time.time())
    if GAME.start(categories_of(settings.get("categories") or CATEGORIES), now, settings) \
            and settings.get("say_rounds", True):
        sg.say(f"Letter Race: {GAME.category} starting with {GAME.letter}! One answer each, go!", settings)


def _scored(settings: dict[str, Any]) -> None:
    scores = GAME.score(settings)
    for row in scores:
        sg.reward(row["key"], row["name"], row["leaves"], settings, "Letter Race")
        BOARD.add(row["key"], row["name"], row["leaves"], time.time())
    BOARD.save()
    if settings.get("say_rounds", True) and scores:
        unique = [r["name"] for r in scores if r["leaves"] == int(settings.get("unique_leaves", 20) or 0)]
        sg.say(f"Letter Race done: {len(scores)} answers count" +
               (f". Unique: {', '.join(unique[:5])}" if unique else ""), settings)


def tick(settings: dict[str, Any], now: float) -> None:
    allowed = not _STATE["held"] and (not settings.get("only_live", True) or sg.live_now())
    if not allowed:
        if GAME.state != "stopped":
            GAME.stop()
        return
    if GAME.state == "stopped":
        _start(settings, now)
    blocked = None
    for message in READER.new(FEED, settings):
        text = message.text.strip()
        low = text.lower()
        if sg.is_mod(message):
            if low.startswith("!nope "):
                GAME.throw_out(text[6:])
                continue
            if low in ("!letters next", "!letters stop"):
                (next_round if low == "!letters next" else stop)(settings, now)
                continue
        if blocked is None:
            blocked = _blocked() or False
        if blocked and blocked.search(text):
            continue
        GAME.answer(sg.key_of(message), message.user or "Someone", message.platform, text)
    happened = GAME.tick(now, settings)
    if happened == "scored":
        _scored(settings)
    elif happened == "next":
        _start(settings, now)


def look_now(api) -> None:
    settings = community.settings_of(api, KIND, LetterRaceSource.defaults)
    if settings is None:
        if GAME.state != "stopped":
            GAME.stop()
        READER.reset()
        return
    tick(settings, time.monotonic())


_TIMER = community.every(1000, look_now)


def next_round(settings: dict[str, Any], now: float) -> None:
    _STATE["held"] = False
    if GAME.state in ("answering", "review"):
        GAME.state = "review"
        GAME.ends = now
        GAME.tick(now, {**settings, "auto_restart": False})
        _scored(settings)
    _start(settings, now)


def stop(settings: dict[str, Any], now: float) -> None:
    _STATE["held"] = True
    GAME.stop()


def _answer() -> dict[str, Any]:
    out: dict[str, Any] = {"state": "paused" if _STATE["held"] else GAME.state, "letter": GAME.letter,
                           "category": GAME.category, "answers": len(GAME.answers), "month": BOARD.top()}
    if GAME.state in ("answering", "review"):
        out["secondsLeft"] = max(0, int(GAME.ends - time.monotonic() + 0.999))
    return out


def _act(fn):
    def run(api, data):
        fn(sg.need(api, KIND, "Letter Race", LetterRaceSource.defaults), time.monotonic())
        return _answer()
    return run


ACTIONS = {"letterrace.next": ("Letter Race: score this round now and start the next.", next_round, "Next round"),
           "letterrace.stop": ("Letter Race: stop (the card waits).", stop, "Stop")}
register_action("letterrace.get", "Letter Race: the round on now and this month's board.", {},
                lambda api, data: (sg.need(api, KIND, "Letter Race", LetterRaceSource.defaults), _answer())[1])
register_action("letterrace.next", ACTIONS["letterrace.next"][0], {}, _act(next_round))
register_action("letterrace.stop", ACTIONS["letterrace.stop"][0], {}, _act(stop))


# The card -------------------------------------------------------------------------------------------------------

def view(now: float) -> dict[str, Any]:
    counts = GAME.counts()
    rows = [(r["shown"], r["name"], r["place"], counts.get(r["answer"], 0)) for r in
            list(GAME.answers.values())[-MOST_SHOWN:]] if GAME.state != "answering" else []
    out: dict[str, Any] = {"state": "paused" if _STATE["held"] else GAME.state, "letter": GAME.letter,
                           "category": GAME.category, "count": len(GAME.answers), "rows": rows,
                           "top": [(r["name"], r["score"]) for r in BOARD.top(3)]}
    if GAME.state in ("answering", "review"):
        out["left"] = sg.clock(GAME.ends - now)
    elif GAME.state == "done" and GAME.next_at is not None:
        out["next"] = sg.clock(GAME.next_at - now)
    return out


def paint(v: dict[str, Any], settings: dict[str, Any], detail: float = 1.0):
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QFont

    image, p = painted.canvas(W, H, detail)
    state = v.get("state")
    right = {"answering": f"{v.get('count', 0)} answers · {v.get('left', '')} left",
             "review": f"Review · {v.get('left', '')}", "done": f"Next round in {v.get('next', '')}"}.get(state, "")
    bottom = {"answering": "Type one answer that starts with the letter",
              "review": "Moderators: !nope <answer> throws one out"}.get(state, "")
    pen = sg.frame(p, W, H, settings, str(settings.get("title") or "Letter Race"), right, bottom)
    if v.get("letter") and state not in ("stopped", "paused"):
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(pen.gold)
        p.drawEllipse(QPointF(200, 330), 140, 140)
        pen.text(QRectF(60, 190, 280, 280), v["letter"], 190, QColor("#2b2108"), Qt.AlignmentFlag.AlignCenter,
                 QFont.Weight.Black)
        pen.text(QRectF(48, 500, 320, 90), v.get("category", ""), 34, pen.text_color, Qt.AlignmentFlag.AlignCenter,
                 QFont.Weight.Black)
    area = QRectF(400, 120, 832, 500)
    if state == "answering":
        pen.text(QRectF(area.x(), area.y() + 140, area.width(), 70), f"{v.get('count', 0)} answers so far", 44,
                 pen.accent, Qt.AlignmentFlag.AlignCenter, QFont.Weight.Black)
        pen.text(QRectF(area.x(), area.y() + 220, area.width(), 50), "They show when time's up", 26, pen.dim,
                 Qt.AlignmentFlag.AlignCenter)
    elif state in ("review", "done", "waiting"):
        rows = v.get("rows") or []
        if not rows:
            pen.text(QRectF(area.x(), area.y() + 180, area.width(), 60), "No answers this round", 34, pen.dim,
                     Qt.AlignmentFlag.AlignCenter)
        per = 9
        for i, (shown, name, place, count) in enumerate(rows):
            column, row = divmod(i, per)
            x, y = area.x() + column * 420, area.y() + row * 54
            if column > 1:
                break
            unique = count == 1
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(242, 184, 75, 60) if unique else QColor(255, 255, 255, 22 if count else 8))
            p.drawRoundedRect(QRectF(x, y, 404, 46), 12, 12)
            sg.place_dot(p, x + 12, y + 17, place)
            pen.text(QRectF(x + 32, y, 220, 46), shown, 22, pen.text_color if count else pen.dim)
            pen.text(QRectF(x + 256, y, 136, 46), name if count else "thrown out", 18,
                     pen.gold if unique else pen.dim, Qt.AlignmentFlag.AlignRight)
        if state == "waiting":
            pen.text(QRectF(area.x(), area.bottom() - 30, area.width(), 40), "Next round when you start it", 24,
                     pen.dim, Qt.AlignmentFlag.AlignCenter)
    else:
        sg.panel(p, pen, QRectF(340, 220, 600, 260),
                 [("Paused" if state == "paused" else "Letter Race", 44, pen.gold),
                  ("Start the next round to carry on" if state == "paused" else "Starts when you go live", 26,
                   pen.text_color)])
    p.end()
    return image


def sample_view() -> dict[str, Any]:
    rows = [("Bear", "Moplet", "twitch", 2), ("Beaver", "Budling", "kick", 1), ("Bat", "Hootlet", "youtube", 1),
            ("Bear", "Fernbeetle", "twitch", 2), ("Bison", "Kettlekit", "twitch", 1), ("Bunny", "Ivy", "kick", 0)]
    return {"state": "review", "letter": "B", "category": "An animal", "count": 6, "rows": rows, "left": "0:07",
            "top": []}


@register(KIND)
class LetterRaceSource(Source):
    label = "Letter Race"
    defaults = {"categories": CATEGORIES, "answer_s": 40, "review_s": 10, "auto_restart": True, "next_s": 8,
                "only_live": True, **sg.PLACE_DEFAULTS, "give_leaves": True, "unique_leaves": 20, "shared_leaves": 8,
                "monthly_reset": True, "say_rounds": True, "say_winner": True, "title": "Letter Race",
                **sg.LOOK_DEFAULTS}
    ranges = {"answer_s": (10, 600, 5, "s"), "review_s": (0, 120, 1, "s"), "next_s": (3, 300, 1, "s"),
              "unique_leaves": (0, 10_000, 1, ""), "shared_leaves": (0, 10_000, 1, "")}
    labels = {"categories": "Categories", "answer_s": "Answer Time", "review_s": "Review Time",
              "auto_restart": "Restart On Its Own", "next_s": "Pause Between Rounds", "only_live": "Only While Live",
              **sg.PLACE_LABELS, "give_leaves": "Give Leaves (Chat Bot Points)", "unique_leaves": "Unique Leaves",
              "shared_leaves": "Shared Leaves", "monthly_reset": "Reset Board Each Month",
              "say_rounds": "Say Each Round", "say_winner": "Say the Month's Winner", "title": "Title"}
    tables = {"categories": (("Category", "text", "An animal"),)}
    shows_when = {"next_s": ("auto_restart", (True,)), "unique_leaves": ("give_leaves", (True,)),
                  "shared_leaves": ("give_leaves", (True,))}
    cards = (("Game", ("categories", "answer_s", "review_s", "auto_restart", "next_s", "only_live")),
             ("Chat", ("play_twitch", "play_youtube", "play_kick", "give_leaves", "unique_leaves", "shared_leaves",
                       "say_rounds")),
             ("Board", ("monthly_reset", "say_winner")),
             ("Card", ("title", "accent_color", "text_color", "card_color", "font")))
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
        self.status = "ok"

    @property
    def size(self) -> tuple[int, int]:
        return W, H

    def update(self, settings: dict[str, Any]) -> None:
        super().update(settings)
        self._card.forget()

    def sleep(self) -> None:
        self._frame.release()

    def video_frame(self) -> np.ndarray | None:
        settings = {**self.defaults, **self.settings}
        shown = view(time.monotonic())
        key = (repr(sorted(shown.items())), repr(sorted(settings.items())), self.detail)
        return self._card.picture(key, paint, shown, settings, self.detail)


sg.controls(KIND, "Letter Race", ACTIONS, LetterRaceSource.defaults)
