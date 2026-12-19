"""Pond Cast: viewers cast a line into the garden pond on your stream and see what bites (Twitch, YouTube, Kick).

Add Pond Cast (+ → Plugins → Pond Cast): it gets a sprig of its own with the pond. A viewer types !cast; casts wait
their turn in a line, one at a time on the pond. The bobber floats, something bites, and the catch shows with its
size: a fish from the pond's own list (common to legendary) or the odd old boot. Each catch is worth Leaves (Chat Bot
points) by how rare and big it is. Each viewer waits Cast Wait between casts.

Every viewer has a Pond Book of what they've caught: !pond book says how many of the pond's fish they've found;
!pond best their biggest catch and this month's rank. Boards: this month's (Leaves caught, starts again on the 1st)
and each viewer's best single catch. Controls (right-click, hotkeys, the Stream Deck's Run action, the phone's
deck, apps): pondcast.get, pondcast.skip (the cast on now), pondcast.clear (empty the line), pondcast.pause,
pondcast.resume. Moderators: !cast for @name casts for a viewer.

Light: the pond is drawn only when it changes (a few times a cast); chat is read once a second.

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

PLUGIN = {"id": "pond_cast", "name": "Pond Cast", "version": 1, "adds": "Source",
          "platforms": ("twitch", "youtube", "kick"),
          "works_with": "Chat on Twitch, YouTube and Kick",
          "about": "Viewers !cast into the garden pond and catch fish for Leaves, with a Pond Book and boards.",
          "new": "New: !cast into the pond, catch fish from common to legendary, and fill your Pond Book."}

KIND = "pond_cast"
CHAT_READERS.add(KIND)
W, H = 1100, 620
RARITY = {"common": (60, 6, "#cfd8d3"), "uncommon": (25, 14, "#8fd16a"), "rare": (11, 30, "#6bc5f2"),
          "epic": (3.5, 70, "#b18cf2"), "legendary": (0.5, 200, "#f2b84b")}  # weight, Leaves, colour
# (id, name, rarity, body colour, fin colour, shape: "fish" | "round" | "long" | "boot")
FISH = (
    ("minnow", "Moss Minnow", "common", "#8fae6a", "#5d7c45", "fish"),
    ("perch", "Petal Perch", "common", "#f5a3b8", "#d0718b", "fish"),
    ("pebble", "Pebble Puff", "common", "#a7a39a", "#7d796f", "round"),
    ("reed", "Reed Darter", "common", "#c9c27a", "#9a944f", "long"),
    ("boot", "Old Garden Boot", "common", "#7a5a3c", "#57402a", "boot"),
    ("carp", "Sunny Carp", "uncommon", "#f2b84b", "#c98d27", "fish"),
    ("trout", "Fern Trout", "uncommon", "#6fbf8a", "#3f8f5f", "fish"),
    ("bubble", "Bubble Bloater", "uncommon", "#9ad6e8", "#62a9bf", "round"),
    ("eel", "Ribbon Eel", "uncommon", "#7f7bd6", "#5550a8", "long"),
    ("koi", "Lily Koi", "rare", "#ffffff", "#ff7a6b", "fish"),
    ("glow", "Glowfin", "rare", "#b7f5d0", "#5bd69a", "fish"),
    ("acorn", "Acorn Puffer", "rare", "#c48a52", "#8e5c2d", "round"),
    ("dusk", "Dusk Pike", "epic", "#5b4b8a", "#f2b84b", "long"),
    ("berry", "Berry Betta", "epic", "#e0457b", "#7b2ff2", "fish"),
    ("moon", "Moonscale", "legendary", "#e8f0ff", "#9fb4ff", "fish"),
    ("sloth", "Sleepy Slothfish", "legendary", "#a07850", "#6fbf8a", "round"),
)
FISH_BY_ID = {f[0]: f for f in FISH}
BITE_S = (3.0, 7.0)  # how long the bobber floats before a bite
SHOW_S = 6.0  # how long a catch stays up
MOST_WAITING = 25


def catch(rng: random.Random) -> dict:
    """What bites: a fish (by rarity weight) and its size, and its Leaves."""
    fish = rng.choices(FISH, [RARITY[f[2]][0] / sum(1 for g in FISH if g[2] == f[2]) for f in FISH])[0]
    size = round(rng.uniform(0.6, 1.4), 2)  # times its usual size
    leaves = max(1, round(RARITY[fish[2]][1] * size)) if fish[0] != "boot" else 1
    return {"id": fish[0], "name": fish[1], "rarity": fish[2], "size": size, "leaves": leaves,
            "cm": round({"common": 12, "uncommon": 20, "rare": 30, "epic": 45, "legendary": 70}[fish[2]] * size)}


class Pond:
    def __init__(self, rng: random.Random | None = None):
        self.rng = rng or random.Random()
        self.line: list[dict] = []  # waiting casts: {"key", "name", "place"}
        self.now: dict | None = None  # the cast on the pond: {"key", "name", "place", "bite_at", "caught"?, "until"?}
        self.waits: dict[str, float] = {}
        self.paused = False
        self.version = 0

    def cast(self, key: str, name: str, place: str, now: float, settings: dict[str, Any]) -> str:
        """"cast", "waiting" (in the line already or too soon) or "full"."""
        if self.waits.get(key, 0.0) > now or any(c["key"] == key for c in self.line) or \
                (self.now is not None and self.now["key"] == key):
            return "waiting"
        if len(self.line) >= MOST_WAITING:
            return "full"
        self.line.append({"key": key, "name": name, "place": place})
        self.waits[key] = now + max(0, int(settings.get("cast_wait_s", 60) or 0))
        self.version += 1
        return "cast"

    def tick(self, now: float) -> dict | None:
        """The catch that landed now (to be given), if any."""
        if self.paused:
            return None
        cast = self.now
        if cast is None:
            if self.line:
                self.now = {**self.line.pop(0), "bite_at": now + self.rng.uniform(*BITE_S)}
                self.version += 1
            return None
        if "caught" not in cast and now >= cast["bite_at"]:
            cast["caught"] = catch(self.rng)
            cast["until"] = now + SHOW_S
            self.version += 1
            return cast
        if "caught" in cast and now >= cast["until"]:
            self.now = None
            self.version += 1
        return None


POND = Pond()
BOARD = sg.account_board("pond_cast.json")
READER = sg.ChatReader()


def _book(key: str) -> list[str]:
    return list((BOARD.extra.get("books") or {}).get(key) or [])


def _add_to_book(key: str, fish: str) -> bool:
    books = BOARD.extra.setdefault("books", {})
    have = books.setdefault(key, [])
    if fish in have:
        return False
    have.append(fish)
    return True


def _landed(cast: dict, settings: dict[str, Any]) -> None:
    caught = cast["caught"]
    sg.turn_month(BOARD, settings, "Pond Cast", time.time())
    sg.reward(cast["key"], cast["name"], caught["leaves"], settings, "Pond Cast")
    BOARD.add(cast["key"], cast["name"], caught["leaves"], time.time())
    new = _add_to_book(cast["key"], caught["id"])
    BOARD.save()
    cast["new"] = new
    if settings.get("say_catches", True):
        sg.say(f"{cast['name']} caught a {caught['name']} ({caught['cm']} cm, {caught['rarity']})! "
               f"+{caught['leaves']}{' New in your Pond Book!' if new and caught['id'] != 'boot' else ''}",
               settings, (cast["place"],))


def command(message, settings: dict[str, Any], now: float) -> str | None:
    text = message.text.strip()
    low = text.lower()
    word = "!" + (str(settings.get("command") or "cast").strip().lstrip("!").lower() or "cast")
    key, name, place = sg.key_of(message), message.user or "Someone", message.platform
    if low == word or low.startswith(word + " "):
        rest = text[len(word):].strip()
        if rest.lower().startswith("for ") and sg.is_mod(message):
            other = rest[4:].strip().lstrip("@")
            if other:
                return POND.cast(f"{place}:{other.lower()}", other, place, now, settings)
        return POND.cast(key, name, place, now, settings)
    if low in ("!pond book", "!pond"):
        found = [f for f in _book(key) if f != "boot"]
        sg.say(f"@{name} your Pond Book: {len(found)} of {len(FISH) - 1} fish found.", settings, (place,))
        return "book"
    if low == "!pond best":
        best = BOARD.best.get(key)
        row = BOARD.rows.get(key)
        sg.say(f"@{name} best catch: {best['best'] if best else 0} Leaves."
               + (f" This month: {row['score']} Leaves, #{BOARD.rank(key)}." if row else ""), settings, (place,))
        return "best"
    return None


def tick(settings: dict[str, Any], now: float) -> None:
    if settings.get("only_live", True) and not sg.live_now():
        return
    for message in READER.new(FEED, settings):
        if message.text.startswith("!"):
            command(message, settings, now)
    landed = POND.tick(now)
    if landed is not None:
        _landed(landed, settings)


def look_now(api) -> None:
    settings = community.settings_of(api, KIND, PondCastSource.defaults)
    if settings is None:
        READER.reset()
        return
    tick(settings, time.monotonic())


_TIMER = community.every(1000, look_now)


def skip(settings: dict[str, Any], now: float) -> None:
    POND.now = None
    POND.version += 1


def clear(settings: dict[str, Any], now: float) -> None:
    POND.line.clear()
    POND.version += 1


def pause(settings: dict[str, Any], now: float) -> None:
    POND.paused = True
    POND.version += 1


def resume(settings: dict[str, Any], now: float) -> None:
    POND.paused = False
    POND.version += 1


def _answer() -> dict[str, Any]:
    cast = POND.now
    return {"paused": POND.paused, "waiting": len(POND.line), "month": BOARD.top(),
            "casting": cast["name"] if cast else "", "caught": (cast or {}).get("caught", {}).get("name", "")}


def _act(fn):
    def run(api, data):
        fn(sg.need(api, KIND, "Pond Cast", PondCastSource.defaults), time.monotonic())
        return _answer()
    return run


ACTIONS = {"pondcast.skip": ("Pond Cast: end the cast on the pond now.", skip, "Skip this cast"),
           "pondcast.clear": ("Pond Cast: empty the line of waiting casts.", clear, "Empty the line"),
           "pondcast.pause": ("Pond Cast: pause the pond.", pause, "Pause"),
           "pondcast.resume": ("Pond Cast: carry on after a pause.", resume, "Carry on")}
register_action("pondcast.get", "Pond Cast: who's casting, the line and this month's board.", {},
                lambda api, data: (sg.need(api, KIND, "Pond Cast", PondCastSource.defaults), _answer())[1])
register_action("pondcast.skip", ACTIONS["pondcast.skip"][0], {}, _act(skip))
register_action("pondcast.clear", ACTIONS["pondcast.clear"][0], {}, _act(clear))
register_action("pondcast.pause", ACTIONS["pondcast.pause"][0], {}, _act(pause))
register_action("pondcast.resume", ACTIONS["pondcast.resume"][0], {}, _act(resume))


# The card -------------------------------------------------------------------------------------------------------

def view(now: float) -> dict[str, Any]:
    cast = POND.now
    out: dict[str, Any] = {"paused": POND.paused, "line": [c["name"] for c in POND.line[:4]],
                           "waiting": len(POND.line), "top": [(r["name"], r["score"]) for r in BOARD.top(3)]}
    if cast is not None:
        out.update(name=cast["name"], place=cast["place"], caught=cast.get("caught"), new=cast.get("new", False),
                   bob=int(now * 2) % 2 if "caught" not in cast else 0)
    return out


def draw_fish(p, fish_id: str, cx: float, cy: float, length: float) -> None:
    """One of the pond's fish, drawn in shapes (no picture files)."""
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QPainterPath, QPen, QPolygonF

    _id, _name, rarity, body, fin, shape = FISH_BY_ID[fish_id]
    p.save()
    p.setPen(QPen(QColor(30, 30, 30, 140), max(2.0, length / 60)))
    if shape == "boot":
        path = QPainterPath()
        path.moveTo(cx - length * 0.2, cy - length * 0.45)
        path.lineTo(cx + length * 0.1, cy - length * 0.45)
        path.lineTo(cx + length * 0.1, cy + length * 0.05)
        path.lineTo(cx + length * 0.45, cy + length * 0.1)
        path.lineTo(cx + length * 0.45, cy + length * 0.3)
        path.lineTo(cx - length * 0.2, cy + length * 0.3)
        path.closeSubpath()
        p.setBrush(QColor(body))
        p.drawPath(path)
        p.restore()
        return
    tall = {"fish": 0.42, "round": 0.7, "long": 0.22}[shape] * length
    body_w = length * (0.75 if shape != "round" else 0.6)
    tail = QPolygonF([QPointF(cx - body_w / 2 + 6, cy), QPointF(cx - length / 2, cy - tall * 0.5),
                      QPointF(cx - length / 2, cy + tall * 0.5)])
    p.setBrush(QColor(fin))
    p.drawPolygon(tail)
    p.drawEllipse(QRectF(cx - body_w * 0.1, cy - tall * 0.75, body_w * 0.3, tall * 0.5))  # top fin
    p.setBrush(QColor(body))
    p.drawEllipse(QRectF(cx - body_w / 2, cy - tall / 2, body_w, tall))
    if fish_id == "koi":
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(fin))
        p.drawEllipse(QRectF(cx - body_w * 0.05, cy - tall * 0.35, body_w * 0.22, tall * 0.4))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#1b1b12"))
    eye = max(3.0, tall * 0.12)
    p.drawEllipse(QPointF(cx + body_w * 0.3, cy - tall * 0.08), eye, eye)
    p.setBrush(QColor(255, 255, 255, 220))
    p.drawEllipse(QPointF(cx + body_w * 0.3 + eye * 0.35, cy - tall * 0.08 - eye * 0.35), eye * 0.35, eye * 0.35)
    p.restore()


def paint(v: dict[str, Any], settings: dict[str, Any], detail: float = 1.0):
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainterPath, QPen

    image, p = painted.canvas(W, H, detail)
    right = "Paused" if v.get("paused") else (f"{v['waiting']} waiting" if v.get("waiting") else "")
    word = "!" + (str(settings.get("command") or "cast").strip().lstrip("!") or "cast")
    pen = sg.frame(p, W, H, settings, str(settings.get("title") or "Pond Cast"), right, f"Type {word} in chat")
    pond = QRectF(48, 112, 680, 400)
    path = QPainterPath()
    path.addRoundedRect(pond, 120, 120)
    water = QLinearGradient(pond.topLeft(), pond.bottomLeft())
    water.setColorAt(0, QColor("#3f8fa8"))
    water.setColorAt(1, QColor("#1f5a6e"))
    p.fillPath(path, water)
    p.setPen(Qt.PenStyle.NoPen)
    for x, y, r in ((130, 180, 46), (640, 190, 44), (668, 300, 26)):  # lily pads
        p.setBrush(QColor("#4f9b52"))
        p.drawPie(QRectF(x - r, y - r, r * 2, r * 2), 30 * 16, 300 * 16)
    p.setBrush(QColor("#f5c6d6"))
    p.drawEllipse(QPointF(642, 186), 11, 11)
    caught = v.get("caught")
    if v.get("name") and not caught:
        bob = QPointF(390, 330 + (6 if v.get("bob") else 0))
        p.setPen(QPen(QColor(255, 255, 255, 120), 2))
        p.drawLine(QPointF(390, 112), bob)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#ff6b6b"))
        p.drawEllipse(bob, 16, 16)
        p.setBrush(QColor("#ffffff"))
        p.drawPie(QRectF(bob.x() - 16, bob.y() - 16, 32, 32), 0, 180 * 16)
        p.setPen(QPen(QColor(255, 255, 255, 90), 2))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(QPointF(bob.x(), bob.y() + 12), 40, 10)
        pen.text(QRectF(pond.x(), pond.bottom() - 64, pond.width(), 44), f"{v['name']} is fishing…", 28,
                 pen.text_color, Qt.AlignmentFlag.AlignCenter)
    elif caught:
        glow = QColor(RARITY[caught["rarity"]][2])
        glow.setAlpha(70)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(glow)
        p.drawEllipse(QPointF(390, 290), 170, 130)
        draw_fish(p, caught["id"], 390, 290, 120 + 160 * min(1.4, caught["size"]) / 1.4)
        pen.text(QRectF(pond.x(), pond.bottom() - 92, pond.width(), 44), f"{v['name']} caught a {caught['name']}!",
                 30, pen.text_color, Qt.AlignmentFlag.AlignCenter, QFont.Weight.Black)
        pen.text(QRectF(pond.x(), pond.bottom() - 52, pond.width(), 36),
                 f"{caught['cm']} cm · {caught['rarity'].title()} · +{caught['leaves']}"
                 + (" · New!" if v.get("new") and caught["id"] != "boot" else ""), 24,
                 QColor(RARITY[caught["rarity"]][2]), Qt.AlignmentFlag.AlignCenter)
    else:
        pen.text(QRectF(pond.x(), pond.center().y() - 30, pond.width(), 60), "The pond is quiet", 32,
                 QColor(255, 255, 255, 200), Qt.AlignmentFlag.AlignCenter)
    side = QRectF(760, 120, 292, 400)
    if v.get("line"):
        pen.text(QRectF(side.x(), side.y(), side.width(), 34), "Next up", 24, pen.dim)
        for i, name in enumerate(v["line"]):
            pen.text(QRectF(side.x(), side.y() + 40 + i * 36, side.width(), 34), name, 24)
    if v.get("top"):
        pen.text(QRectF(side.x(), side.y() + 220, side.width(), 34), "This month", 24, pen.dim)
        for i, (name, score) in enumerate(v["top"]):
            y = side.y() + 260 + i * 36
            pen.text(QRectF(side.x(), y, 200, 34), f"{i + 1}. {name}", 22)
            pen.text(QRectF(side.x() + 200, y, 92, 34), f"{score:,}", 22, pen.accent, Qt.AlignmentFlag.AlignRight)
    p.end()
    return image


def sample_view() -> dict[str, Any]:
    return {"paused": False, "line": ["Budling", "Hootlet"], "waiting": 2, "name": "Moplet", "place": "twitch",
            "caught": {"id": "koi", "name": "Lily Koi", "rarity": "rare", "size": 1.2, "leaves": 36, "cm": 36},
            "new": True, "top": [("Moplet", 240), ("Budling", 120), ("Kettlekit", 75)]}


@register(KIND)
class PondCastSource(Source):
    label = "Pond Cast"
    defaults = {"command": "cast", "cast_wait_s": 60, "only_live": True, **sg.PLACE_DEFAULTS, "give_leaves": True,
                "say_catches": True, "monthly_reset": True, "say_winner": True, "title": "Pond Cast",
                **sg.LOOK_DEFAULTS}
    ranges = {"cast_wait_s": (0, 3600, 10, "s")}
    labels = {"command": "Chat Command", "cast_wait_s": "Cast Wait", "only_live": "Only While Live",
              **sg.PLACE_LABELS, "give_leaves": "Give Leaves (Chat Bot Points)", "say_catches": "Say Each Catch",
              "monthly_reset": "Reset Board Each Month", "say_winner": "Say the Month's Winner", "title": "Title"}
    cards = (("Game", ("command", "cast_wait_s", "only_live")),
             ("Chat", ("play_twitch", "play_youtube", "play_kick", "give_leaves", "say_catches")),
             ("Board", ("monthly_reset", "say_winner")),
             ("Card", ("title", "accent_color", "text_color", "card_color", "font")))
    sleeps = True
    keeps_picture = True
    sharp = True
    own_sprig = (W, H)
    own_sprig_corner = "top_left"
    own_sprig_height = 0.45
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


sg.controls(KIND, "Pond Cast", ACTIONS, PondCastSource.defaults)

