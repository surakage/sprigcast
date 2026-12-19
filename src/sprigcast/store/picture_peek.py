"""Picture Peek: a blurred picture slowly comes clear on your stream, and chat races to name it (Twitch, YouTube, Kick).

Add Picture Peek (+ → Plugins → Picture Peek): it gets a sprig of its own with the picture card. Each round shows a
picture blurred; it sharpens step by step over Round Time. The first viewer to type its name wins Leaves (Chat Bot
points): more the sooner they get it. Halfway, the name's shape shows (_ _ _ _ _) with its first letter, and later
a few more letters. Nobody gets it: the name shows and the next round starts.

Pictures: the Village Critters at first (SprigCast's own art; chat names the critter). Your own folder instead: each
picture's file name is its answer ("Mario Kart (MK8).png" takes "Mario Kart" or "MK8"; _ and - count as spaces).

Restart On Its Own (on): the next round starts after a pause; off, it waits for you. Boards: this month's (Leaves
won, starts again on the 1st) and each viewer's best round. Controls (right-click, hotkeys, the Stream Deck's Run
action, the phone's deck, apps): picturepeek.get, picturepeek.next, picturepeek.reveal, picturepeek.stop.
Moderators: !peek next, !peek stop.

Light: the picture is read once a round, blurred in a few steps (not every frame); chat is read once a second.

A SprigCast store plugin: add it from Tools → Plugin store.
"""

from __future__ import annotations

import logging
import random
import re
import time
from pathlib import Path
from typing import Any

import numpy as np

from sprigcast import community, stream_games as sg
from sprigcast.chat.feed import CHAT_READERS, FEED
from sprigcast.control.native import register_action
from sprigcast.core import painted
from sprigcast.core.source import Source, register

log = logging.getLogger(__name__)

PLUGIN = {"id": "picture_peek", "name": "Picture Peek", "version": 1, "adds": "Source",
          "platforms": ("twitch", "youtube", "kick"),
          "works_with": "Chat on Twitch, YouTube and Kick",
          "about": "A blurred picture comes clear bit by bit; chat races to name it for Leaves.",
          "new": "New: guess the blurred picture, with the Village Critters or your own pictures."}

KIND = "picture_peek"
CHAT_READERS.add(KIND)
W, H = 1280, 720
STEPS = (6, 9, 13, 18, 26, 38, 56, 84, 130, 0)  # the picture's width while it comes clear (0: sharp)
PICTURE_TYPES = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp")
_HERE = Path(__file__).resolve().parent / "assets" / "critters"
_BLURRED: dict[tuple, Any] = {}  # (file, step, box) -> the picture, so a clock tick doesn't read the file again


def _critters() -> Path:
    if (_HERE / "village.json").exists():
        return _HERE
    from sprigcast import plugin_store  # installed in the plugins folder: the art stays with SprigCast

    return plugin_store.STORE_DIR / "assets" / "critters"


def answers_of(stem: str) -> list[str]:
    """The names a picture takes from its file name: "Mario Kart (MK8)" -> ["mario kart", "mk8"]."""
    text = stem.replace("_", " ").replace("-", " ")
    extra = re.findall(r"\(([^)]*)\)", text)
    main = re.sub(r"\([^)]*\)", " ", text)
    names = [sg.plain(n) for n in [main, *extra]]
    return [n for n in dict.fromkeys(names) if n]


def shown_name(stem: str) -> str:
    return " ".join(re.sub(r"\([^)]*\)", " ", stem.replace("_", " ").replace("-", " ")).split())


def pictures(settings: dict[str, Any]) -> list[tuple[Path, str]]:
    """(file, name) of every picture a round can use."""
    folder = str(settings.get("folder") or "").strip()
    if folder:
        try:
            found = sorted(p for p in Path(folder).expanduser().iterdir() if p.suffix.lower() in PICTURE_TYPES)
        except OSError:
            found = []
        if found:
            return [(p, shown_name(p.stem)) for p in found]
    try:
        import json

        folder = _critters()
        rows = json.loads((folder / "village.json").read_text("utf-8"))
    except (OSError, ValueError):
        return []
    return [(folder / f"{str(r[1]).lower()}.webp", str(r[1])) for r in rows
            if (folder / f"{str(r[1]).lower()}.webp").exists()]


def hint_of(name: str, share: float) -> str:
    """The name's shape: nothing before halfway, then "M _ _ _ _ _" with more letters later."""
    if share < 0.5:
        return ""
    letters = [c for c in name if c.isalnum()]
    show = {0} | ({i for i in range(len(letters)) if i % 3 == 0} if share >= 0.8 else set())
    out, i = [], 0
    for c in name:
        if c.isalnum():
            out.append(c.upper() if i in show else "_")
            i += 1
        elif c == " ":
            out.append("  ")
    return " ".join(out).replace("    ", "   ")


class Game:
    def __init__(self, rng: random.Random | None = None):
        self.rng = rng or random.Random()
        self.state = "stopped"  # "guessing", "shown" (the answer, between rounds), "waiting", "stopped"
        self.file: Path | None = None
        self.name = ""
        self.answers: list[str] = []
        self.started = 0.0
        self.ends = 0.0
        self.next_at: float | None = None
        self.winner: dict | None = None
        self.order: list[int] = []
        self.version = 0

    def start(self, found: list[tuple[Path, str]], now: float, settings: dict[str, Any]) -> bool:
        if not found:
            return False
        if not self.order:  # every picture once before any comes back
            self.order = list(range(len(found)))
            self.rng.shuffle(self.order)
        index = self.order.pop() % len(found)
        self.file, self.name = found[index]
        self.answers = answers_of(self.name)
        self.started, self.winner, self.next_at = now, None, None
        self.ends = now + max(10, int(settings.get("round_s", 60) or 60))
        self.state = "guessing"
        self.version += 1
        return True

    def share(self, now: float) -> float:
        return max(0.0, min(1.0, (now - self.started) / max(1.0, self.ends - self.started)))

    def step(self, now: float) -> int:
        return min(len(STEPS) - 2, int(self.share(now) * (len(STEPS) - 1)))

    def guess(self, text: str, key: str, name: str, place: str, now: float, settings: dict[str, Any]) -> int:
        """The Leaves won (0: not right, or not guessing)."""
        if self.state != "guessing" or not self.answers or sg.plain(text) not in self.answers:
            return 0
        most = int(settings.get("most_leaves", 50) or 0)
        leaves = max(min(5, most), round(most * (1 - self.share(now))))
        self.winner = {"key": key, "name": name, "place": place, "leaves": leaves}
        self._show(now, settings)
        return leaves

    def _show(self, now: float, settings: dict[str, Any]) -> None:
        self.state = "shown"
        self.next_at = now + max(3, int(settings.get("next_s", 8) or 8)) if settings.get("auto_restart", True) else None
        if self.next_at is None:
            self.state = "waiting"
        self.version += 1

    def tick(self, now: float, settings: dict[str, Any]) -> str:
        """"timeout" when nobody got it, "next" when a round should start now, else ""."""
        if self.state == "guessing" and now >= self.ends:
            self._show(now, settings)
            return "timeout"
        if self.state == "shown" and self.next_at is not None and now >= self.next_at:
            return "next"
        return ""

    def stop(self) -> None:
        self.state, self.next_at = "stopped", None
        self.version += 1


GAME = Game()
BOARD = sg.account_board("picture_peek.json")
READER = sg.ChatReader()
_STATE = {"held": False}


def _start(settings: dict[str, Any], now: float) -> None:
    sg.turn_month(BOARD, settings, "Picture Peek", time.time())
    if GAME.start(pictures(settings), now, settings) and settings.get("say_rounds", False):
        sg.say("Picture Peek: what's in the picture? Type its name!", settings)


def tick(settings: dict[str, Any], now: float) -> None:
    allowed = not _STATE["held"] and (not settings.get("only_live", True) or sg.live_now())
    if not allowed:
        if GAME.state != "stopped":
            GAME.stop()
        return
    if GAME.state == "stopped":
        _start(settings, now)
    for message in READER.new(FEED, settings):
        low = message.text.strip().lower()
        if sg.is_mod(message) and low in ("!peek next", "!peek stop"):
            (next_round if low == "!peek next" else stop)(settings, now)
            continue
        if low.startswith("!"):
            continue
        key, name = sg.key_of(message), message.user or "Someone"
        leaves = GAME.guess(message.text, key, name, message.platform, now, settings)
        if leaves:
            sg.reward(key, name, leaves, settings, "Picture Peek")
            BOARD.add(key, name, leaves, time.time())
            BOARD.save()
            if settings.get("say_rounds", False):
                sg.say(f"{name} got it: {GAME.name}! +{leaves}", settings)
    happened = GAME.tick(now, settings)
    if happened == "next":
        _start(settings, now)


def look_now(api) -> None:
    settings = community.settings_of(api, KIND, PicturePeekSource.defaults)
    if settings is None:
        if GAME.state != "stopped":
            GAME.stop()
        READER.reset()
        return
    tick(settings, time.monotonic())


_TIMER = community.every(1000, look_now)


def next_round(settings: dict[str, Any], now: float) -> None:
    _STATE["held"] = False
    _start(settings, now)


def reveal(settings: dict[str, Any], now: float) -> None:
    if GAME.state == "guessing":
        GAME._show(now, settings)


def stop(settings: dict[str, Any], now: float) -> None:
    _STATE["held"] = True
    GAME.stop()


def _answer() -> dict[str, Any]:
    out: dict[str, Any] = {"state": "paused" if _STATE["held"] else GAME.state, "month": BOARD.top()}
    if GAME.state == "guessing":
        out["secondsLeft"] = max(0, int(GAME.ends - time.monotonic() + 0.999))
    elif GAME.state in ("shown", "waiting"):
        out.update(name=GAME.name, winner=(GAME.winner or {}).get("name", ""))
    return out


def _act(fn):
    def run(api, data):
        fn(sg.need(api, KIND, "Picture Peek", PicturePeekSource.defaults), time.monotonic())
        return _answer()
    return run


ACTIONS = {"picturepeek.next": ("Picture Peek: the next picture now.", next_round, "Next picture"),
           "picturepeek.reveal": ("Picture Peek: show the answer now.", reveal, "Show the answer"),
           "picturepeek.stop": ("Picture Peek: stop (the card waits).", stop, "Stop")}
register_action("picturepeek.get", "Picture Peek: the round on now and this month's board.", {},
                lambda api, data: (sg.need(api, KIND, "Picture Peek", PicturePeekSource.defaults), _answer())[1])
register_action("picturepeek.next", ACTIONS["picturepeek.next"][0], {}, _act(next_round))
register_action("picturepeek.reveal", ACTIONS["picturepeek.reveal"][0], {}, _act(reveal))
register_action("picturepeek.stop", ACTIONS["picturepeek.stop"][0], {}, _act(stop))


# The card -------------------------------------------------------------------------------------------------------

def view(now: float) -> dict[str, Any]:
    out: dict[str, Any] = {"state": "paused" if _STATE["held"] else GAME.state, "file": str(GAME.file or ""),
                           "top": [(r["name"], r["score"]) for r in BOARD.top(3)]}
    if GAME.state == "guessing":
        share = GAME.share(now)
        out.update(step=GAME.step(now), left=sg.clock(GAME.ends - now), hint=hint_of(GAME.name, share))
    elif GAME.state in ("shown", "waiting"):
        out.update(step=len(STEPS) - 1, name=GAME.name, winner=GAME.winner,
                   next=sg.clock(GAME.next_at - now) if GAME.next_at is not None else "")
    return out


def _blurred(file: str, step: int, box: tuple[float, float]):
    """The picture fitted into box, shrunk to the step's width and grown back smooth (a soft blur)."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage

    key = (file, step, round(box[0]), round(box[1]))
    if key in _BLURRED:
        return _BLURRED[key]
    image = QImage(file)
    if image.isNull():
        return None
    image = image.scaled(int(box[0]), int(box[1]), Qt.AspectRatioMode.KeepAspectRatio,
                         Qt.TransformationMode.SmoothTransformation)
    width = STEPS[step]
    if width:
        small = image.scaledToWidth(max(2, width), Qt.TransformationMode.SmoothTransformation)
        image = small.scaled(image.width(), image.height(), Qt.AspectRatioMode.IgnoreAspectRatio,
                             Qt.TransformationMode.SmoothTransformation)
    _BLURRED.clear()  # one picture kept: the round's newest step
    _BLURRED[key] = image
    return image


def paint(v: dict[str, Any], settings: dict[str, Any], detail: float = 1.0):
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QFont, QPainterPath

    image, p = painted.canvas(W, H, detail)
    right = f"{v['left']} left" if v.get("left") else (f"Next in {v['next']}" if v.get("next") else "")
    pen = sg.frame(p, W, H, settings, str(settings.get("title") or "Picture Peek"), right,
                   "Type what you see in chat" if v.get("state") == "guessing" else "")
    box = QRectF(48, 112, 760, 520)
    path = QPainterPath()
    path.addRoundedRect(box, 28, 28)
    p.fillPath(path, QColor(255, 255, 255, 16))
    if v.get("file") and v.get("step") is not None:
        picture = _blurred(v["file"], v["step"], (box.width() * detail, box.height() * detail))
        if picture is not None:
            w, h = picture.width() / detail, picture.height() / detail
            at = QRectF(box.x() + (box.width() - w) / 2, box.y() + (box.height() - h) / 2, w, h)
            p.save()
            p.setClipPath(path)
            p.drawImage(at, picture)
            p.restore()
    side = QRectF(840, 120, 392, 500)
    if v.get("state") == "guessing":
        pen.text(QRectF(side.x(), side.y(), side.width(), 40), "Who or what is it?", 30, pen.gold,
                 weight=QFont.Weight.Black)
        if v.get("hint"):
            pen.text(QRectF(side.x(), side.y() + 60, side.width(), 60), v["hint"], 34, pen.text_color,
                     weight=QFont.Weight.Black)
        else:
            pen.text(QRectF(side.x(), side.y() + 60, side.width(), 40), "A hint comes halfway", 22, pen.dim)
    elif v.get("state") in ("shown", "waiting"):
        winner = v.get("winner")
        pen.text(QRectF(side.x(), side.y(), side.width(), 60), v.get("name", ""), 40, pen.gold,
                 weight=QFont.Weight.Black)
        pen.text(QRectF(side.x(), side.y() + 66, side.width(), 40),
                 f"{winner['name']} got it! +{winner['leaves']}" if winner else "Nobody got it this time", 26,
                 pen.accent if winner else pen.dim)
        if v.get("state") == "waiting":
            pen.text(QRectF(side.x(), side.y() + 112, side.width(), 40), "Next when you start it", 22, pen.dim)
    else:
        pen.text(QRectF(side.x(), side.y(), side.width(), 50), "Paused" if v.get("state") == "paused"
                 else "Starts when you go live", 30, pen.gold, weight=QFont.Weight.Black)
    if v.get("top"):
        pen.text(QRectF(side.x(), 420, side.width(), 34), "This month", 24, pen.dim)
        for i, (name, score) in enumerate(v["top"]):
            y = 460 + i * 40
            pen.text(QRectF(side.x(), y, 290, 36), f"{i + 1}. {name}", 24)
            pen.text(QRectF(side.x() + 290, y, 102, 36), f"{score:,}", 24, pen.accent, Qt.AlignmentFlag.AlignRight)
    p.end()
    return image


def sample_view() -> dict[str, Any]:
    found = pictures({})
    file = str(found[0][0]) if found else ""
    return {"state": "guessing", "file": file, "step": 3, "left": "0:31", "hint": hint_of("Moplet", 0.6),
            "top": [("Moplet", 120), ("Budling", 85), ("Hootlet", 40)]}


@register(KIND)
class PicturePeekSource(Source):
    label = "Picture Peek"
    defaults = {"folder": "", "round_s": 60, "auto_restart": True, "next_s": 8, "only_live": True,
                **sg.PLACE_DEFAULTS, "give_leaves": True, "most_leaves": 50, "monthly_reset": True,
                "say_rounds": False, "say_winner": True, "title": "Picture Peek", **sg.LOOK_DEFAULTS}
    ranges = {"round_s": (10, 600, 5, "s"), "next_s": (3, 300, 1, "s"), "most_leaves": (0, 10_000, 5, "")}
    labels = {"folder": "Your Pictures Folder (empty: Village Critters)", "round_s": "Round Time",
              "auto_restart": "Restart On Its Own", "next_s": "Pause Between Rounds", "only_live": "Only While Live",
              **sg.PLACE_LABELS, "give_leaves": "Give Leaves (Chat Bot Points)", "most_leaves": "Most Leaves",
              "monthly_reset": "Reset Board Each Month", "say_rounds": "Say Each Round",
              "say_winner": "Say the Month's Winner", "title": "Title"}
    shows_when = {"next_s": ("auto_restart", (True,)), "most_leaves": ("give_leaves", (True,))}
    cards = (("Game", ("folder", "round_s", "auto_restart", "next_s", "only_live")),
             ("Chat", ("play_twitch", "play_youtube", "play_kick", "give_leaves", "most_leaves", "say_rounds")),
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


sg.controls(KIND, "Picture Peek", ACTIONS, PicturePeekSource.defaults)
