"""Letter Race: a letter and a category on your stream, and chat races to answer (Twitch, YouTube and Kick).

Add Letter Race (+ → Plugins → Letter Race): it gets a sprig of its own with the round card. Each round picks a
letter and a category ("An animal", "Something in a kitchen"). Viewers type an answer that starts with that letter;
each viewer's first answer counts, and their name pops in on the card (the answer stays hidden). When Answer Time ends the answers show for Review Time: moderators can throw one
out with !nope <answer>. Then an answer only one viewer gave wins Unique Leaves, one that others gave too wins Shared
Leaves (Chat Bot points). Restart On Its Own (on): the next round starts after the review; off, it waits for you.
Your blocked chat words never count.

Boards: this month's (Leaves won, starts again on the 1st) and each viewer's best round. Controls (right-click,
hotkeys, the Stream Deck's Run action, the phone's deck, apps): letterrace.get, letterrace.start (also
before you go live, to try it), letterrace.next, letterrace.stop.
Moderators: !letters start, !letters next, !letters stop, !nope <answer>.

Light: it reads the chat SprigCast already has once a second, only while the leaf is in your garden. The card draws
30 pictures a second only for the moment something moves, 10 while the time runs down, none between rounds.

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

PLUGIN = {"id": "letter_race", "name": "Letter Race", "version": 70, "adds": "Source",
          "platforms": ("twitch", "youtube", "kick"),
          "works_with": "Chat on Twitch, YouTube and Kick",
          "about": "A letter and a category: chat races to answer, and answers nobody else gave win more Leaves.",
          "new": "New: the letter spins, names pop in as chat answers, and answers nobody else gave win the most."}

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
MOST_SHOWN, MOST_NAMES = 16, 24
SPIN_S, POP_S, ROW_S = 1.1, 0.35, 0.07  # the letter spinning, a name popping in, one answer after another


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
        self.started = 0.0
        self.changed_at = 0.0  # when the newest answers came, or the answers were shown
        self.before = 0  # how many had answered before those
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
        self.started, self.changed_at, self.before = now, now, 0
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
            self.changed_at = now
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
    if not sg.allowed(_STATE, settings):
        if GAME.state != "stopped":
            GAME.stop()
        return
    if GAME.state == "stopped":
        _start(settings, now)
    blocked, before = None, len(GAME.answers)
    for message in READER.new(FEED, settings):
        text = message.text.strip()
        low = text.lower()
        if sg.is_mod(message):
            if low.startswith("!nope "):
                GAME.throw_out(text[6:])
                continue
            if low in ("!letters start", "!letters next", "!letters stop"):
                (stop if low == "!letters stop" else next_round)(settings, now)
                before = 0
                continue
        if blocked is None:
            blocked = _blocked() or False
        if blocked and blocked.search(text):
            continue
        GAME.answer(sg.key_of(message), message.user or "Someone", message.platform, text)
    if len(GAME.answers) > before:
        GAME.before, GAME.changed_at = before, now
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
                           "category": GAME.category, "answers": len(GAME.answers), "month": BOARD.top()}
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
    counts, state = GAME.counts(), GAME.state
    everyone = list(GAME.answers.values())
    out: dict[str, Any] = {"state": "paused" if _STATE["held"] else state, "letter": GAME.letter,
                           "category": GAME.category, "count": len(everyone),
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
    elif state in ("review", "done", "waiting"):  # the unique ones first, then the shared, then any thrown out
        rows = sorted(everyone, key=lambda r: (counts.get(r["answer"], 0) != 1, not counts.get(r["answer"], 0)))
        out["rows"] = [(r["shown"], r["name"], r["place"], counts.get(r["answer"], 0)) for r in rows[:MOST_SHOWN]]
        out["more"] = max(0, len(rows) - MOST_SHOWN)
        if state == "review":
            out["left"] = sg.clock(GAME.ends - now)
            if now - GAME.changed_at < POP_S + ROW_S * MOST_SHOWN:
                out["since"] = sg.moment(now - GAME.changed_at)
        elif GAME.next_at is not None:
            out["next"] = sg.clock(GAME.next_at - now)
    return out


def _letter(p, pen, v: dict[str, Any]) -> None:
    """The gold letter with the time left as a ring round it; at the start of a round it spins, then lands."""
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QFont, QPen, QRadialGradient

    letter, grow = v["letter"], 1.0
    if "spin" in v:
        t = v["spin"]
        if t < SPIN_S:  # quick at first, slower as it nears its letter
            turn = int(22 * sg.ease_out(t / SPIN_S))
            letter = LETTERS[(LETTERS.find(letter) - 22 + turn) % len(LETTERS)] if turn < 22 else letter
        else:
            grow = 0.86 + 0.14 * sg.pop((t - SPIN_S) / POP_S)
    ring = QRectF(52, 156, 296, 296)
    if "bar" in v:
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(255, 255, 255, 34), 12))
        p.drawEllipse(ring)
        bar = float(v["bar"])
        p.setPen(QPen(pen.accent if bar > 0.25 else QColor("#ff6b6b"), 12, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawArc(ring, 90 * 16, int(360 * 16 * bar))
    p.save()
    p.translate(ring.center())
    p.scale(grow, grow)
    p.setPen(Qt.PenStyle.NoPen)
    shine = QRadialGradient(QPointF(-40, -56), 210)
    shine.setColorAt(0.0, QColor("#ffe08a"))
    shine.setColorAt(0.6, pen.gold)
    shine.setColorAt(1.0, QColor("#c98a1e"))
    p.setBrush(shine)
    p.drawEllipse(QPointF(0, 0), 130, 130)
    pen.text(QRectF(-130, -134, 260, 260), letter, 176, QColor("#2b2108"), Qt.AlignmentFlag.AlignCenter, QFont.Weight.Black)
    p.restore()
    words, lines = v.get("category", "").split(), [""]
    for word in words:  # on two lines when it's long
        if lines[-1] and len(lines) < 2 and pen.width(f"{lines[-1]} {word}", 34, QFont.Weight.Black) > 320:
            lines.append("")
        lines[-1] = f"{lines[-1]} {word}".strip()
    size = min(pen.fit(line, 34, 330, QFont.Weight.Black) for line in lines)
    for i, line in enumerate(lines):
        pen.text(QRectF(35, 478 + i * 42, 330, 44), line, size, pen.text_color, Qt.AlignmentFlag.AlignCenter,
                 QFont.Weight.Black)


def _names(p, pen, v: dict[str, Any], area) -> None:
    """Who has answered so far, each name popping in (what they said stays hidden until time's up)."""
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor

    names, x, y = v.get("names") or [], 0.0, 96.0
    fresh = len(names) - int(v.get("new", 0))
    for i, (name, place) in enumerate(names):
        width = min(300.0, pen.width(name, 24) + 58)
        if x + width > area.width():
            x, y = 0.0, y + 58
        if y + 50 > area.height():
            break
        grow = sg.pop((v["since"] - 0.08 * max(0, i - fresh)) / POP_S) if "since" in v and i >= fresh else 1.0
        if grow > 0:
            p.save()
            p.translate(area.x() + x + width / 2, area.y() + y + 24)
            p.scale(grow, grow)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 255, 255, 26))
            p.drawRoundedRect(QRectF(-width / 2, -24, width, 48), 24, 24)
            sg.place_dot(p, -width / 2 + 18, -7, place, 14)
            pen.text(QRectF(-width / 2 + 40, -24, width - 54, 48), pen.short(name, 18, width - 54), 24)
            p.restore()
        x += width + 12


def paint(v: dict[str, Any], settings: dict[str, Any], detail: float = 1.0):
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QFont

    image, p = painted.canvas(W, H, detail)
    black, center = QFont.Weight.Black, Qt.AlignmentFlag.AlignCenter
    state, count = v.get("state"), v.get("count", 0)
    right = {"answering": f"{v.get('left', '')} left", "review": f"Scores in {v.get('left', '')}",
             "done": f"Next round in {v.get('next', '')}"}.get(state, "")
    bottom = {"answering": f"Type one answer that starts with {v.get('letter', '')}",
              "review": "Moderators: !nope <answer> throws one out"}.get(state, "")
    if "spin" in v and v["spin"] < SPIN_S:
        bottom = "Here comes the letter..."
    pen = sg.frame(p, W, H, settings, str(settings.get("title") or "Letter Race"), right, bottom)
    playing = state in ("answering", "review", "done", "waiting")
    if v.get("letter") and playing:
        _letter(p, pen, v)
    area = QRectF(410, 124, 822, 500)
    if state == "answering":
        words = f"{count} answer{'' if count == 1 else 's'} so far" if count else "Be the first to answer"
        pen.text(QRectF(area.x(), area.y(), area.width(), 48), words, 38, pen.accent, weight=black)
        pen.text(QRectF(area.x(), area.y() + 46, area.width(), 34), "Answers show when time's up. One nobody else gives wins the most.",
                 21, pen.dim)
        _names(p, pen, v, area)
    elif playing:
        rows = v.get("rows") or []
        if not rows:
            pen.text(QRectF(area.x(), area.y() + 180, area.width(), 60), "No answers this round", 34, pen.dim, center)
        pays, scored = settings.get("give_leaves", True), state != "review"
        for i, (shown, name, place, same) in enumerate(rows):
            column, row = divmod(i, MOST_SHOWN // 2)
            t = sg.ease_out((v["since"] - i * ROW_S) / POP_S) if "since" in v else 1.0
            if t <= 0:
                continue
            x, y = area.x() + column * 416 + 40 * (1 - t), area.y() + row * 56
            unique = same == 1
            p.setOpacity(t)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(242, 184, 75, 64) if unique else QColor(255, 255, 255, 24 if same else 9))
            p.drawRoundedRect(QRectF(x, y, 406, 48), 14, 14)
            sg.place_dot(p, x + 14, y + 17, place, 14)
            pen.text(QRectF(x + 38, y, 206, 48), shown, 23, pen.text_color if same else pen.dim, weight=black)
            leaves = int(settings.get("unique_leaves" if unique else "shared_leaves", 0) or 0)
            badge = f"+{leaves}" if pays and scored and same and leaves else ""
            room = 146.0 - (52 if badge else 0)
            pen.text(QRectF(x + 248, y, room, 48), pen.short(name if same else "thrown out", 17, room), 19,
                     pen.dim, Qt.AlignmentFlag.AlignRight)
            if badge:
                pen.text(QRectF(x + 346, y, 50, 48), badge, 22, pen.gold if unique else pen.accent,
                         Qt.AlignmentFlag.AlignRight, black)
            p.setOpacity(1.0)
        foot = [f"and {v['more']} more"] if v.get("more") else []
        if state == "waiting":
            foot.append("Next round when you start it")
        if rows and any(r[3] == 1 for r in rows):
            foot.insert(0, "Gold: nobody else said it")
        pen.text(QRectF(area.x(), 576, area.width(), 40), " · ".join(foot), 22, pen.dim)
    else:
        sg.panel(p, pen, QRectF(340, 220, 600, 260),
                 [("Game over" if state == "paused" else "Letter Race", 44, pen.gold),
                  ("Start a round to play again" if state == "paused" else "Starts when you go live", 26,
                   pen.text_color)])
    p.end()
    return image


def sample_view() -> dict[str, Any]:
    rows = [("Beaver", "Budling", "kick", 1), ("Bat", "Hootlet", "youtube", 1), ("Bison", "Kettlekit", "twitch", 1),
            ("Bear", "Moplet", "twitch", 2), ("Bear", "Fernbeetle", "twitch", 2), ("Bunny", "Ivy", "kick", 0)]
    return {"state": "done", "letter": "B", "category": "An animal", "count": 6, "rows": rows, "next": "0:07",
            "more": 0, "top": []}


@register(KIND)
class LetterRaceSource(Source):
    label = "Letter Race"
    defaults = {"categories": CATEGORIES, "answer_s": 40, "review_s": 10, "auto_restart": True, "next_s": 8,
                "only_live": True, "hide_idle": False, **sg.PLACE_DEFAULTS, "give_leaves": True, "unique_leaves": 20, "shared_leaves": 8,
                "monthly_reset": True, "say_rounds": True, "say_winner": True, "title": "Letter Race",
                **sg.LOOK_DEFAULTS}
    ranges = {"answer_s": (10, 600, 5, "s"), "review_s": (0, 120, 1, "s"), "next_s": (3, 300, 1, "s"),
              "unique_leaves": (0, 10_000, 1, ""), "shared_leaves": (0, 10_000, 1, "")}
    labels = {"categories": "Categories", "answer_s": "Answer Time", "review_s": "Review Time",
              "auto_restart": "Restart On Its Own", "next_s": "Pause Between Rounds", "only_live": "Only While Live", "hide_idle": "Hide When Not Playing",
              **sg.PLACE_LABELS, "give_leaves": "Give Leaves", "unique_leaves": "Unique Leaves",
              "shared_leaves": "Shared Leaves", "monthly_reset": "Reset Board Each Month",
              "say_rounds": "Say Each Round", "say_winner": "Say the Month's Winner", "title": "Title"}
    tables = {"categories": (("Category", "text", "An animal"),)}
    shows_when = {"next_s": ("auto_restart", (True,)), "unique_leaves": ("give_leaves", (True,)),
                  "shared_leaves": ("give_leaves", (True,))}
    cards = (("Game", ("categories", "answer_s", "review_s", "auto_restart", "next_s", "only_live")),
             ("Chat", ("play_twitch", "play_youtube", "play_kick", "give_leaves", "unique_leaves", "shared_leaves",
                       "say_rounds")),
             ("Board", ("monthly_reset", "say_winner")),
             ("Card", ("hide_idle", "title", "accent_color", "text_color", "card_color", "font")))
    steps = (("Who Plays", ("play_twitch", "play_youtube", "play_kick", "only_live", "give_leaves", "unique_leaves",
                            "shared_leaves")),
             ("The Rounds", ("categories", "answer_s", "review_s", "auto_restart", "next_s", "say_rounds",
                             "monthly_reset", "say_winner")),
             ("Pick a Look", ("hide_idle", "title", "accent_color", "text_color", "card_color", "font")))
    hints = {"give_leaves": "Chat Bot Points", "only_live": "Start It by Hand to Try It",
             "unique_leaves": "Nobody Else Said It", "shared_leaves": "Someone Else Said It Too",
             "review_s": "Time to Throw Out Bad Answers"}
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
        shown = view(time.monotonic())
        return sg.show_card(self, shown, shown["state"] not in ("stopped", "paused"), paint, W, H)


sg.controls(KIND, "Letter Race", ACTIONS, LetterRaceSource.defaults)
