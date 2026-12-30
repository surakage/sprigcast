"""Picture Peek: a hidden picture slowly comes clear on your stream, and chat races to name it (Twitch, YouTube, Kick).

Add Picture Peek (+ → Plugins → Picture Peek): it gets a sprig of its own with the picture card. Each round hides a
picture and shows more of it over Round Time: a blur that clears, tiles that lift off, or a close-up that zooms out
(How It Shows; each in turn at first). The first viewer to type its name wins Leaves (Chat Bot points): more the sooner
they get it, and the card says what it's worth right now. One wrong letter in a long name is fine. Halfway, the name's
shape shows (_ _ _ _ _) with its first letter, and later a few more letters. Nobody gets it: the name shows and the
next round starts.

Pictures: every pack at first, or one of them: Wild Animals, Plants, Fruit and Mushrooms, Famous People (photos shared
for free use, credits in the help), the Village Critters and Pond Cast's real fish and sea creatures. Or your own folder:
each picture's file name is its answer ("Mario Kart (MK8).png" takes "Mario Kart" or "MK8"; _ and - count as spaces).

Look: a wooden picture frame on a plank wall with a chalkboard for the hint and the board, or the plain card in your
own colours.

Restart On Its Own (on): the next round starts after a pause; off, it waits for you. Boards: this month's (Leaves
won, starts again on the 1st) and each viewer's best round. Controls (right-click, hotkeys, the Stream Deck's Run
action, the phone's deck, apps): picturepeek.get, picturepeek.start (also before you go live, to try it),
picturepeek.next, picturepeek.reveal, picturepeek.stop. Moderators: !peek start, !peek next, !peek stop.

Light: the picture is read once a round and a few steps of it are kept; the frame is two pictures, let go when the
card sleeps; chat is read once a second. The card draws 30
pictures a second only for the moment something moves, 10 while the time runs down, none between rounds.

A SprigCast store plugin: add it from Tools → Plugin store.
"""

from __future__ import annotations

import functools
import logging
import os
import random
import re
import threading
import time
from pathlib import Path
from typing import Any

import numpy as np

from sprigcast import art_packs, community, stream_games as sg
from sprigcast.chat.feed import CHAT_READERS, FEED
from sprigcast.control.native import register_action
from sprigcast.core import painted
from sprigcast.core.source import Source, register

log = logging.getLogger(__name__)

PLUGIN = {"id": "picture_peek", "name": "Picture Peek", "version": 77, "adds": "Source",
          "platforms": ("twitch", "youtube", "kick"),
          "works_with": "Chat on Twitch, YouTube and Kick",
          "about": "A hidden picture comes clear bit by bit; chat races to name it for Leaves.",
          "new": "Viewers are told in chat if their guess is right or wrong (Say Right or Wrong, in Rounds). "
                 "Before: One kind of picture always stays on: the last switch still on can't be turned off."}

KIND = "picture_peek"
CHAT_READERS.add(KIND)
W, H = 1280, 720
STEPS = (6, 9, 13, 18, 26, 38, 56, 84, 130, 0)  # the picture's width while it comes clear (0: sharp)
PICTURE_TYPES = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp")
_HERE = Path(__file__).resolve().parent / "assets" / "critters"
PACKS = {"animals": "Wild Animals", "plants": "Plants, Fruit and Mushrooms", "people": "Famous People"}
_BLURRED: dict[tuple, Any] = {}  # (file, step, box) -> the picture, so a clock tick doesn't read the file again
STYLES = ("blur", "tiles", "zoom")
TILES = (8, 6)
FADE_S, LIFT_S = 0.7, 0.35  # one blur step melting into the next, and a tile lifting off


def _critters() -> Path:
    if (_HERE / "village.json").exists():
        return _HERE
    from sprigcast import plugin_store  # installed in the plugins folder: the art stays with SprigCast

    return plugin_store.STORE_DIR / "assets" / "critters"


def _art() -> Path:
    """The frame's pictures and the photo packs."""
    here = _HERE.parent / "picture_peek"
    if (here / "frame.webp").exists():
        return here
    from sprigcast import plugin_store

    return plugin_store.STORE_DIR / "assets" / "picture_peek"


def near(guess: str, answer: str) -> bool:
    """The answer, or one letter off it (swapped, missing, extra or wrong) when the name has 6 letters or more."""
    if guess == answer:
        return True
    if len(answer) < 6 or abs(len(guess) - len(answer)) > 1:
        return False
    first = next((i for i, (a, b) in enumerate(zip(guess, answer)) if a != b), min(len(guess), len(answer)))
    if len(guess) == len(answer):
        swapped = guess[first:first + 2] == answer[first:first + 2][::-1] and guess[first + 2:] == answer[first + 2:]
        return swapped or guess[first + 1:] == answer[first + 1:]
    longer, shorter = (guess, answer) if len(guess) > len(answer) else (answer, guess)
    return longer[first + 1:] == shorter[first:]


def answers_of(stem: str) -> list[str]:
    """The names a picture takes from its file name: "Mario Kart (MK8)" -> ["mario kart", "mk8"]."""
    text = stem.replace("_", " ").replace("-", " ")
    extra = re.findall(r"\(([^)]*)\)", text)
    main = re.sub(r"\([^)]*\)", " ", text)
    names = [sg.plain(n) for n in [main, *extra]]
    return [n for n in dict.fromkeys(names) if n]


def shown_name(stem: str) -> str:
    return " ".join(re.sub(r"\([^)]*\)", " ", stem.replace("_", " ").replace("-", " ")).split())


def _files_in(folder: Path) -> set[str]:
    """The names of a folder's files, asked once instead of once a picture (a round starts on the window's thread)."""
    try:
        return set(os.listdir(folder))
    except OSError:
        return set()


@functools.lru_cache(maxsize=8)
def _critter_pictures() -> list[tuple[Path, str]]:
    try:
        import json

        folder = _critters()
        rows = json.loads((folder / "village.json").read_text("utf-8"))
    except (OSError, ValueError):
        return []
    here = _files_in(folder)
    return [(folder / f"{str(r[1]).lower()}.webp", str(r[1])) for r in rows if f"{str(r[1]).lower()}.webp" in here]


@functools.lru_cache(maxsize=8)
def _pack_pictures(pack: str) -> list[tuple[Path, str]]:
    """A photo pack: its list holds each file and its name, with other answers in brackets ("Red Fox (fox)")."""
    try:
        import json

        folder = art_packs.folder(f"picture_peek/{pack}")
        rows = json.loads((_art() / f"{pack}.json").read_text("utf-8"))
    except (OSError, ValueError):
        return []
    here = _files_in(folder)
    return [(folder / f"{r[0]}.webp", str(r[1])) for r in rows if f"{r[0]}.webp" in here]


@functools.lru_cache(maxsize=8)
def _fish_pictures() -> list[tuple[Path, str]]:
    """Pond Cast's real fish and sea creatures. A name's last word is enough when no other fish has it
    ("hammerhead" for the Scalloped Hammerhead, but not "trout" for the Brown Trout)."""
    from collections import Counter

    from sprigcast import pond_art, pond_fish

    names: dict[str, str] = {}
    for row in pond_fish.real_rows():
        names.setdefault(row["kind"], row["name"])
    last = Counter(sg.plain(n).split()[-1] for n in names.values())
    out = []
    folder = pond_art.renders()
    here = _files_in(folder)
    for kind, name in names.items():
        file, word = f"{kind}.webp", sg.plain(name).split()[-1]
        if file in here:
            out.append((folder / file, f"{name} ({word})" if last[word] == 1 and word not in (sg.plain(name), "dollar", "star") else name))
    return out


def _here(_pack: str = "") -> None:
    """Downloaded pictures landed: the lists, kept between rounds, are made again."""
    for made in (_critter_pictures, _pack_pictures, _fish_pictures):
        made.cache_clear()
    _WARMED.clear()


art_packs.on_ready(_here)


# (user 2026-12-27, Petal's card drawing) each kind of picture has its own switch, so several can be on at once
KINDS = ("pic_critters", "pic_fish", "pic_animals", "pic_plants", "pic_people", "pic_folder")
_OLD_PICK = {"all": KINDS[:5], "both": KINDS[:2], "critters": KINDS[:1], "fish": KINDS[1:2], "animals": KINDS[2:3],
             "plants": KINDS[3:4], "people": KINDS[4:5], "folder": KINDS[5:]}


def carried(settings: dict[str, Any]) -> dict[str, Any]:
    """The settings with an older setup's one pick ("pictures") turned into the switches it stood for."""
    old = settings.get("pictures")
    if old is None or any(k in settings for k in KINDS):
        return {k: v for k, v in settings.items() if k != "pictures"} if old is not None else settings
    on = _OLD_PICK.get(str(old) or "all", KINDS[:5])
    return {**{k: v for k, v in settings.items() if k != "pictures"}, **{k: k in on for k in KINDS}}


def _folder_pictures(folder: str) -> list[tuple[Path, str]]:
    try:
        return [(p, p.stem) for p in sorted(Path(folder).expanduser().iterdir()) if p.suffix.lower() in PICTURE_TYPES]
    except OSError:
        return []


def pictures(settings: dict[str, Any]) -> list[tuple[Path, str]]:
    """(file, name) of every picture a round can use; a name's brackets hold other answers it takes. Each kind that
    is switched on adds its pictures; with none on (or only an empty folder) the built-in ones all play."""
    settings = carried(settings)
    on = {k: bool(settings.get(k, k != "pic_folder")) for k in KINDS}
    folder = str(settings.get("folder") or "").strip()
    out: list[tuple[Path, str]] = []
    for pack in PACKS:
        if on[f"pic_{pack}"]:
            out += _pack_pictures(pack)
    if on["pic_critters"]:
        out += _critter_pictures()
    if on["pic_fish"]:
        out += _fish_pictures()
    if on["pic_folder"] and folder:
        out += _folder_pictures(folder)
    return out or [row for pack in PACKS for row in _pack_pictures(pack)] + _critter_pictures() + _fish_pictures()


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
        self.order: list[tuple[Path, str]] = []
        self.names: frozenset[str] = frozenset()  # every name in play: what a wrong guess can be
        self.of: tuple = ()  # the pictures the order was made from
        self.style = "blur"
        self.rounds = 0
        self.shown_at = 0.0
        self.version = 0

    def start(self, found: list[tuple[Path, str]], now: float, settings: dict[str, Any]) -> bool:
        if not found:
            return False
        if not self.order or self.of != tuple(found):  # every picture once before any comes back
            self.order, self.of = list(found), tuple(found)
            self.names = frozenset(name for _file, stem in found for name in answers_of(stem))
            self.rng.shuffle(self.order)
            if len(found) > 1 and self.order[-1][0] == self.file:
                self.order.insert(0, self.order.pop())
        self.file, stem = self.order.pop()
        self.name, self.answers = shown_name(stem), answers_of(stem)
        style = str(settings.get("reveal") or "mix")
        self.style = style if style in STYLES else STYLES[self.rounds % len(STYLES)]
        self.rounds += 1
        self.started, self.winner, self.next_at = now, None, None
        self.ends = now + max(10, int(settings.get("round_s", 60) or 60))
        self.state = "guessing"
        self.version += 1
        return True

    def share(self, now: float) -> float:
        return max(0.0, min(1.0, (now - self.started) / max(1.0, self.ends - self.started)))

    def step(self, now: float) -> int:
        return min(len(STEPS) - 2, int(self.share(now) * (len(STEPS) - 1)))

    def worth(self, now: float, settings: dict[str, Any]) -> int:
        """What a right answer wins now."""
        most = int(settings.get("most_leaves", 50) or 0)
        return max(min(5, most), round(most * (1 - self.share(now))))

    def guess(self, text: str, key: str, name: str, place: str, now: float, settings: dict[str, Any]) -> int:
        """The Leaves won (-1: not right, or not guessing)."""
        words = sg.plain(text)
        if self.state != "guessing" or not words or not any(near(words, a) for a in self.answers):
            return -1
        leaves = self.worth(now, settings)
        self.winner = {"key": key, "name": name, "place": place, "leaves": leaves}
        self._show(now, settings)
        return leaves

    def wrong(self, text: str) -> bool:
        """Is this line another picture's name? Only that is surely a guess: the rest may be chat talking."""
        return self.state == "guessing" and sg.plain(text) in self.names

    def _show(self, now: float, settings: dict[str, Any]) -> None:
        self.state, self.shown_at = "shown", now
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
VERDICTS = sg.Verdicts()
_STATE = {"held": False}
_WARMED: list[bool] = []  # the lists were made ahead of the first round


def _start(settings: dict[str, Any], now: float) -> None:
    sg.turn_month(BOARD, settings, "Picture Peek", time.time())
    if GAME.start(pictures(settings), now, settings) and settings.get("say_rounds", False):
        sg.say("Picture Peek: what's in the picture? Type its name!", settings)


def _pays(settings: dict[str, Any]) -> bool:
    return bool(settings.get("give_leaves", True)) and int(settings.get("most_leaves", 50) or 0) > 0


def tick(settings: dict[str, Any], now: float) -> None:
    if not sg.allowed(_STATE, settings):
        if GAME.state != "stopped":
            GAME.stop()
        if not _WARMED:  # so going live, the busiest second of all, doesn't start with looking through the pictures
            _WARMED.append(True)
            threading.Thread(target=pictures, args=(dict(settings),), name="picture-peek-lists", daemon=True).start()
        return
    if GAME.state == "stopped":
        _start(settings, now)
    for message in READER.new(FEED, settings):
        low = message.text.strip().lower()
        if sg.is_mod(message) and low in ("!peek start", "!peek next", "!peek stop"):
            (stop if low == "!peek stop" else next_round)(settings, now)
            continue
        if low.startswith("!"):
            continue
        key, name = sg.key_of(message), message.user or "Someone"
        leaves = GAME.guess(message.text, key, name, message.platform, now, settings)
        if leaves >= 0:
            sg.reward(key, name, leaves, settings, "Picture Peek")
            BOARD.add(key, name, leaves, time.time())
            BOARD.save()
            VERDICTS.clear()
            if settings.get("say_guesses", True) or settings.get("say_rounds", False):
                sg.say(f"{name} got it: {GAME.name}!" + (f" +{leaves}" if _pays(settings) else ""), settings)
        elif GAME.wrong(message.text):
            VERDICTS.add(message.platform, name, f"Not it, @{name}. Keep looking!", "Not it: {names}.")
    happened = GAME.tick(now, settings)
    if GAME.state != "guessing" or not settings.get("say_guesses", True):
        VERDICTS.clear()
    else:
        VERDICTS.tell(settings, now)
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
    _STATE["held"], _STATE["by_hand"] = False, True
    _start(settings, now)


def reveal(settings: dict[str, Any], now: float) -> None:
    if GAME.state == "guessing":
        GAME._show(now, settings)


def stop(settings: dict[str, Any], now: float) -> None:
    _STATE["held"], _STATE["by_hand"] = True, False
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


ACTIONS = {"picturepeek.start": ("Picture Peek: start a round now, also before you go live.", next_round, "Start a round"),
           "picturepeek.next": ("Picture Peek: the next picture now.", next_round, "Next picture"),
           "picturepeek.reveal": ("Picture Peek: show the answer now.", reveal, "Show the answer"),
           "picturepeek.stop": ("Picture Peek: stop (the card waits).", stop, "End game")}
register_action("picturepeek.get", "Picture Peek: the round on now and this month's board.", {},
                lambda api, data: (sg.need(api, KIND, "Picture Peek", PicturePeekSource.defaults), _answer())[1])
register_action("picturepeek.start", ACTIONS["picturepeek.start"][0], {}, _act(next_round))
register_action("picturepeek.next", ACTIONS["picturepeek.next"][0], {}, _act(next_round))
register_action("picturepeek.reveal", ACTIONS["picturepeek.reveal"][0], {}, _act(reveal))
register_action("picturepeek.stop", ACTIONS["picturepeek.stop"][0], {}, _act(stop))


# The card -------------------------------------------------------------------------------------------------------

def view(now: float, settings: dict[str, Any] | None = None) -> dict[str, Any]:
    settings = settings or PicturePeekSource.defaults
    out: dict[str, Any] = {"state": "paused" if _STATE["held"] else GAME.state, "file": str(GAME.file or ""),
                           "style": GAME.style, "seed": GAME.rounds,
                           "top": [(r["name"], r["score"]) for r in BOARD.top(3)]}
    if GAME.state == "guessing":
        share, passed = GAME.share(now), now - GAME.started
        long = GAME.ends - GAME.started
        out.update(left=sg.clock(GAME.ends - now), hint=hint_of(GAME.name, share),
                   bar=max(0.0, 1 - sg.moment(passed, sg.BAR_FPS) / max(1.0, long)))
        if _pays(settings):
            out["worth"] = GAME.worth(now, settings)
        step = GAME.step(now)
        out["step"] = step
        if GAME.style == "blur":
            since = passed - step * long / (len(STEPS) - 1)
            if step and since < FADE_S:
                out["fade"] = sg.moment(since)
        elif GAME.style == "tiles":
            each = long / (TILES[0] * TILES[1])
            out["gone"] = gone = int(passed / each)
            if passed - gone * each < LIFT_S:
                out["fade"] = sg.moment(passed - gone * each)
        else:
            out["zoom"] = min(1.0, round(sg.moment(passed, sg.BAR_FPS) / long, 4))  # a late tick is still the end
    elif GAME.state in ("shown", "waiting"):
        out.update(name=GAME.name, winner=GAME.winner,
                   next=sg.clock(GAME.next_at - now) if GAME.next_at is not None else "")
        if now - GAME.shown_at < sg.CONFETTI_S:
            out["since"] = sg.moment(now - GAME.shown_at)
            out["was"] = (GAME.step(GAME.shown_at), round(GAME.share(GAME.shown_at), 3))
    return out


def _blurred(file: str, step: int, box: tuple[float, float]):
    """The picture fitted into box, shrunk to the step's width and grown back smooth (a soft blur)."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage, QPainter

    key = (file, step, round(box[0]), round(box[1]))
    if key in _BLURRED:
        return _BLURRED[key]
    whole = key[:1] + (len(STEPS) - 1,) + key[2:]
    image = _BLURRED.get(whole)
    if image is None:
        image = QImage(file)
        if image.isNull():
            return None
        if image.hasAlphaChannel():  # a cut-out sits inside with air round it
            image = image.scaled(int(box[0] * 0.94), int(box[1] * 0.94), Qt.AspectRatioMode.KeepAspectRatio,
                                 Qt.TransformationMode.SmoothTransformation)
        else:  # a photo fills the frame when it has about its shape, else stands in it at full height
            fills = abs(image.width() / max(1, image.height()) / (box[0] / box[1]) - 1) < 0.16
            image = image.scaled(int(box[0]), int(box[1]), Qt.AspectRatioMode.KeepAspectRatioByExpanding if fills
                                 else Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        room = QImage(int(box[0]), int(box[1]), QImage.Format.Format_ARGB32_Premultiplied)
        room.fill(Qt.GlobalColor.transparent)
        q = QPainter(room)  # with clear space round it, so a blur has no cut-off edges
        q.drawImage((room.width() - image.width()) // 2, (room.height() - image.height()) // 2, image)
        q.end()
        image = room
        _BLURRED.clear()  # one round's picture kept: whole, and its newest two steps
        _BLURRED[whole] = image
    if STEPS[step]:
        small = image.scaledToWidth(max(2, STEPS[step]), Qt.TransformationMode.SmoothTransformation)
        image = small.scaled(image.width(), image.height(), Qt.AspectRatioMode.IgnoreAspectRatio,
                             Qt.TransformationMode.SmoothTransformation)
        if len(_BLURRED) > 2:
            _BLURRED.pop(next(k for k in _BLURRED if k != whole))
        _BLURRED[key] = image
    return image


def _hidden(p, v: dict[str, Any], box, detail: float, sharp, wood=None) -> None:
    """The picture as the round shows it now: part blurred, part covered or close up. `wood`: the frame look's
    sheet of tiles (the whole card's size), else the tiles are painted."""
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QLinearGradient, QPen

    last, room = len(STEPS) - 1, (box.width() * detail, box.height() * detail)

    def show(picture, alpha: float = 1.0) -> None:
        if picture is not None and alpha > 0:
            w, h = picture.width() / detail, picture.height() / detail
            p.setOpacity(alpha)
            p.drawImage(QRectF(box.x() + (box.width() - w) / 2, box.y() + (box.height() - h) / 2, w, h), picture)
            p.setOpacity(1.0)

    style, step = v.get("style", "blur"), max(0, min(last - 1, int(v.get("step", 0))))
    share = max(0.0, min(1.0, float(v.get("zoom", 0.0))))  # past 1 the zoom's power would not be a real number
    if style == "blur":
        if "fade" in v:
            k = sg.ease_out(v["fade"] / FADE_S)
            show(_blurred(v["file"], step - 1, room), 1.0)
            show(_blurred(v["file"], step, room), k)
        else:
            show(_blurred(v["file"], step, room))
    elif style == "zoom":
        rng = random.Random(v.get("seed", 0))
        big = 1 + 7.5 * (1 - share) ** 1.6
        w, h = sharp.width() / detail, sharp.height() / detail
        x, y = _middle(v["file"], sharp, rng)  # the close-up starts on the creature, not beside it
        k = min(1.0, share * 1.15)
        fx, fy = x + (0.5 - x) * k, y + (0.5 - y) * k
        p.save()
        p.setRenderHint(p.RenderHint.SmoothPixmapTransform)
        p.translate(box.center())
        p.scale(big, big)
        p.drawImage(QRectF(-fx * w, -fy * h, w, h), sharp)
        p.restore()
    else:
        show(_blurred(v["file"], last, room))
        across, down = TILES
        order = list(range(across * down))
        random.Random(v.get("seed", 0)).shuffle(order)
        gone = int(v.get("gone", 0))
        w, h = box.width() / across, box.height() / down
        for n, tile in enumerate(order):
            lift = 0.0
            if n < gone:
                if n < gone - 1 or "fade" not in v:
                    continue
                lift = sg.ease_out(v["fade"] / LIFT_S)
            x, y = box.x() + tile % across * w, box.y() + tile // across * h
            grow = 1 - 0.5 * lift
            if wood is not None:  # the tile with its shadow, cut from the sheet where it lies
                k, cut = wood.width() / W, QRectF(x - 3, y - 2, w + 8, h + 9)
                p.setOpacity(1 - lift)
                p.drawImage(QRectF(cut.center().x() - cut.width() * grow / 2, cut.center().y() - cut.height() * grow / 2,
                                   cut.width() * grow, cut.height() * grow),
                            wood, QRectF(cut.x() * k, cut.y() * k, cut.width() * k, cut.height() * k))
                continue
            spot = QRectF(x + w * (1 - grow) / 2 + 2, y + h * (1 - grow) / 2 + 2, w * grow - 4, h * grow - 4)
            shade = QLinearGradient(QPointF(spot.x(), spot.y()), QPointF(spot.right(), spot.bottom()))
            shade.setColorAt(0.0, QColor("#4a7d58"))
            shade.setColorAt(1.0, QColor("#2c5240"))
            p.setOpacity(1 - lift)
            p.setPen(QPen(QColor(255, 255, 255, 40), 1.5))
            p.setBrush(shade)
            p.drawRoundedRect(spot, 12, 12)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 255, 255, 26))
            p.drawEllipse(spot.center(), 13 * grow, 13 * grow)
        p.setOpacity(1.0)


_SPOTS: dict[str, tuple[float, float]] = {}


def _middle(file: str, picture, rng: random.Random) -> tuple[float, float]:
    """A place on the picture that isn't see-through (0 to 1 across and down)."""
    if file not in _SPOTS:
        _SPOTS.clear()
        spot = (0.5, 0.5)
        for _ in range(60):
            x, y = rng.uniform(0.25, 0.75), rng.uniform(0.25, 0.75)
            if picture.pixelColor(int(x * picture.width()), int(y * picture.height())).alpha() > 200:
                spot = (x, y)
                break
        _SPOTS[file] = spot
    return _SPOTS[file]


_SCENE: dict[float, Any] = {}  # the frame look's wall and tiles at the card's size; let go when the card sleeps
OPEN, SLATE, SIGN, PLATE = (64, 128, 712, 468), (852, 112, 380, 500), (36, 18, 392, 66), (1052, 22, 180, 58)


def _scene(detail: float):
    """(the wall with its frames, the sheet of tiles) for the frame look, or None when the art is missing."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage

    key = round(detail, 3)
    if key not in _SCENE:
        _SCENE.clear()
        folder = _art()
        both = [QImage(str(folder / name)) for name in ("frame.webp", "tiles.webp")]
        _SCENE[key] = None if any(i.isNull() for i in both) else tuple(
            i.scaled(round(W * detail), round(H * detail), Qt.AspectRatioMode.IgnoreAspectRatio,
                     Qt.TransformationMode.SmoothTransformation) for i in both)
    return _SCENE[key]


class _Chalk(sg.Pen):
    """The frame look's writing: chalk colours whatever the card's colours are, with a soft shadow under each line."""

    def __init__(self, p, settings: dict[str, Any]):
        from PySide6.QtGui import QColor

        super().__init__(p, settings)
        self.text_color, self.accent = QColor(236, 240, 232), QColor(160, 222, 124)
        self.gold, self.dim, self.ink = QColor(255, 205, 110), QColor(176, 188, 180), QColor(38, 66, 40)

    def text(self, rect, words: str, size: float, color=None, align=None, weight=None, fit: bool = True) -> None:
        from PySide6.QtGui import QColor

        if color is not self.ink:
            super().text(rect.translated(1.5, 2), words, size, QColor(0, 0, 0, 150), align, weight, fit)
        super().text(rect, words, size, color, align, weight, fit)


def paint(v: dict[str, Any], settings: dict[str, Any], detail: float = 1.0):
    from PySide6.QtCore import QLineF, QRectF, Qt
    from PySide6.QtGui import QColor, QFont, QPainterPath, QPen, QRadialGradient

    image, p = painted.canvas(W, H, detail)
    black, centre = QFont.Weight.Black, Qt.AlignmentFlag.AlignCenter
    guessing, over = v.get("state") == "guessing", v.get("state") in ("shown", "waiting")
    right = f"{v['left']} left" if v.get("left") else (f"Next in {v['next']}" if v.get("next") else "")
    title, bottom = str(settings.get("title") or "Picture Peek"), "Type what you see in chat" if guessing else ""
    scene = _scene(detail) if str(settings.get("look") or "frame") == "frame" else None
    path = QPainterPath()
    if scene is not None:
        wall = QPainterPath()
        wall.addRoundedRect(QRectF(0, 0, W, H), 30, 30)
        p.save()
        p.setClipPath(wall)
        p.setRenderHint(p.RenderHint.SmoothPixmapTransform)
        p.drawImage(QRectF(0, 0, W, H), scene[0])
        p.restore()
        pen = _Chalk(p, settings)
        pen.text(QRectF(SIGN[0] + 22, SIGN[1], SIGN[2] - 44, SIGN[3]), pen.short(title, 22, SIGN[2] - 44, black), 38,
                 pen.ink, centre, black)
        if right:
            pen.text(QRectF(PLATE[0] + 14, PLATE[1], PLATE[2] - 28, PLATE[3]), right, 26, align=centre)
        if bottom:
            pen.text(QRectF(OPEN[0] + 2, 664, OPEN[2], 36), bottom, 22, weight=QFont.Weight.DemiBold)
        box, side = QRectF(*OPEN), QRectF(SLATE[0] + 26, SLATE[1] + 24, SLATE[2] - 52, SLATE[3] - 48)
        month, bar_at = SLATE[1] + 330, QRectF(OPEN[0] + 3, 648, OPEN[2] - 6, 10)
        path.addRoundedRect(box, 12, 12)
        if v.get("top"):
            p.setPen(QPen(QColor(236, 240, 232, 70), 1.5))
            p.drawLine(QLineF(side.x(), month - 14, side.right(), month - 14))
    else:
        pen = sg.frame(p, W, H, settings, title, right, bottom)
        box, side, month, bar_at = QRectF(48, 112, 760, 500), QRectF(840, 124, 392, 500), 440, QRectF(64, 622, 728, 10)
        path.addRoundedRect(box, 28, 28)
        glow = QRadialGradient(box.center(), 460)
        glow.setColorAt(0.0, QColor(255, 255, 255, 54))
        glow.setColorAt(1.0, QColor(255, 255, 255, 12))
        p.fillPath(path, glow)
    def line(rect, words: str, size: float, least: float, color=None, align=None, weight=None) -> None:
        """One line that shrinks to `least` and then ends in "…": a long name stays readable."""
        size = max(least, pen.fit(words, size, rect.width(), weight))
        pen.text(rect, pen.short(words, size, rect.width(), weight), size, color, align, weight, fit=False)

    since = v.get("since")
    if v.get("file") and (guessing or over):
        room = (box.width() * detail, box.height() * detail)
        sharp = _blurred(v["file"], len(STEPS) - 1, room)
        if sharp is not None:
            p.save()
            p.setClipPath(path)
            if guessing:
                _hidden(p, v, box, detail, sharp, scene[1] if scene is not None else None)
            else:
                grow = 0.94 + 0.06 * sg.pop(since / 0.5) if since is not None else 1.0
                w, h = sharp.width() / detail * grow, sharp.height() / detail * grow
                if since is not None and since < 0.4 and v.get("was"):
                    step = v["was"][0]
                    p.setOpacity(1 - since / 0.4)
                    p.drawImage(QRectF(box.center().x() - w / 2, box.center().y() - h / 2, w, h),
                                _blurred(v["file"], step, room))
                    p.setOpacity(since / 0.4)
                p.setRenderHint(p.RenderHint.SmoothPixmapTransform)
                p.drawImage(QRectF(box.center().x() - w / 2, box.center().y() - h / 2, w, h), sharp)
                p.setOpacity(1.0)
            p.restore()
    if guessing:
        bar = float(v.get("bar", 1.0))
        sg.time_bar(p, bar_at, bar, pen.accent if bar > 0.25 else QColor("#ff6b6b"))
    if guessing:
        pen.text(QRectF(side.x(), side.y(), side.width(), 44), "Who or what is it?", 32, pen.gold, weight=black)
        if v.get("worth") is not None:
            pen.text(QRectF(side.x(), side.y() + 50, side.width(), 34), f"Worth {v['worth']} Leaves now", 24, pen.accent)
        if v.get("hint"):
            words = v["hint"].split("   ")
            size = min(pen.fit(w, 34, side.width(), black) for w in words)
            for i, word in enumerate(words[:4]):  # one word a line, so long names stay big
                pen.text(QRectF(side.x(), side.y() + 104 + i * 46, side.width(), 44), word, size, pen.text_color, weight=black)
        else:
            pen.text(QRectF(side.x(), side.y() + 104, side.width(), 40), "A hint comes halfway", 22, pen.dim)
    elif over:
        winner, grow = v.get("winner"), sg.pop(since / 0.45) if since is not None else 1.0
        name, room = [str(v.get("name", ""))], side.width() / max(1.0, grow)
        words = name[0].split()
        if len(words) > 1 and pen.width(name[0], 30, black) > room:  # a long name takes two lines, not small letters
            cut = min(range(1, len(words)), key=lambda i: abs(len(" ".join(words[:i])) - len(" ".join(words[i:]))))
            name = [" ".join(words[:cut]), " ".join(words[cut:])]
        down = 44 * (len(name) - 1)
        if grow > 0:
            p.save()
            p.translate(side.x(), side.y() + 32)
            p.scale(grow, grow)
            for i, part in enumerate(name):
                line(QRectF(0, -32 + i * 44, room, 64 if len(name) == 1 else 48), part, 42 if len(name) == 1 else 34, 24,
                     pen.gold, weight=black)
            p.restore()
        if winner:
            got = " got it!"
            who = pen.short(str(winner["name"]), 24, side.width() - pen.width(got, 24, black), black)
            line(QRectF(side.x(), side.y() + 72 + down, side.width(), 44), who + got, 30, 24, pen.text_color, weight=black)
            if settings.get("give_leaves", True) and winner["leaves"]:
                pen.text(QRectF(side.x(), side.y() + 118 + down, side.width(), 40), f"+{winner['leaves']} Leaves", 28, pen.accent, weight=black)
        else:
            pen.text(QRectF(side.x(), side.y() + 72 + down, side.width(), 40), "Nobody got it this time", 26, pen.dim)
        if v.get("state") == "waiting":
            pen.text(QRectF(side.x(), side.y() + 172 + down, side.width(), 40), "Next when you start it", 22, pen.dim)
    else:
        sg.panel(p, pen, QRectF(box.center().x() - 280, box.center().y() - 130, 560, 260),
                 [("Game over" if v.get("state") == "paused" else "Picture Peek", 44, pen.gold),
                  ("Start a round to play again" if v.get("state") == "paused" else "Starts when you go live", 26,
                   pen.text_color)])
    if v.get("top"):
        pen.text(QRectF(side.x(), month, side.width(), 34), "This month", 24, pen.dim)
        for i, (name, score) in enumerate(v["top"]):
            y = month + 38 + i * 40
            line(QRectF(side.x(), y, side.width() - 110, 36), f"{i + 1}. {name}", 24, 20)
            pen.text(QRectF(side.right() - 102, y, 102, 36), f"{score:,}", 24, pen.accent, Qt.AlignmentFlag.AlignRight)
    if since is not None and v.get("winner"):
        p.save()
        p.setClipPath(path)  # the burst stays inside the picture
        sg.confetti(p, box, since)
        p.restore()
    p.end()
    return image


def sample_view() -> dict[str, Any]:
    found = pictures({})
    file = str(found[0][0]) if found else ""
    return {"state": "guessing", "file": file, "style": "tiles", "gone": 26, "seed": 4, "step": 4, "left": "0:27", "bar": 0.46,
            "worth": 23, "hint": hint_of(shown_name(found[0][1]) if found else "Moplet", 0.6),
            "top": [("Moplet", 120), ("Budling", 85), ("Hootlet", 40)]}


@register(KIND)
class PicturePeekSource(Source):
    label = "Picture Peek"
    defaults = {"reveal": "mix", "only_live": True, **sg.PLACE_DEFAULTS,
                "pic_critters": True, "pic_fish": True, "pic_animals": True, "pic_plants": True, "pic_people": True,
                "pic_folder": False, "folder": "",
                "round_s": 60, "auto_restart": True, "next_s": 8, "say_guesses": True, "say_rounds": False,
                "give_leaves": True, "most_leaves": 50, "monthly_reset": True, "say_winner": True,
                "look": "frame", "hide_idle": False, "title": "Picture Peek", **sg.LOOK_DEFAULTS}
    ranges = {"round_s": (10, 600, 5, "s"), "next_s": (3, 300, 1, "s"), "most_leaves": (0, 10_000, 5, " leaves")}
    choices = {"look": [("frame", "Picture Frame"), ("plain", "Plain Card")],
               "reveal": [("mix", "Each in Turn"), ("blur", "Blur Clears"), ("tiles", "Tiles Lift Off"),
                          ("zoom", "Zooms Out")]}
    labels = {"pic_critters": "Village Critters", "pic_fish": "Fish and Sea Life", "pic_animals": "Wild Animals",
              "pic_plants": "Plants and Fruit", "pic_people": "Famous People", "pic_folder": "My Own Pictures",
              "folder": "Pictures Folder", "look": "Look", "reveal": "How It Shows",
              "hide_idle": "Hide When Not Playing", "round_s": "Round Time",
              "auto_restart": "Restart on Its Own", "next_s": "Pause Between Rounds", "only_live": "Only While Live",
              **sg.PLACE_LABELS, "give_leaves": "Give Leaves", "most_leaves": "Most Leaves",
              "monthly_reset": "Reset Board Each Month", "say_guesses": "Say Right or Wrong",
              "say_rounds": "Say Each Round",
              "say_winner": "Say the Month's Winner", "title": "Title"}
    shows_when = {"folder": ("pic_folder", (True,)), "accent_color": ("look", ("plain",)),
                  "text_color": ("look", ("plain",)), "card_color": ("look", ("plain",)), "next_s": ("auto_restart", (True,)), "most_leaves": ("give_leaves", (True,))}
    cards = (("Game", ("reveal", *KINDS, "folder", "round_s", "auto_restart", "next_s", "only_live")),
             ("Chat", (*sg.PLACE_DEFAULTS, "give_leaves", "most_leaves", "say_guesses", "say_rounds")),
             ("Board", ("monthly_reset", "say_winner")),
             ("Card", ("look", "hide_idle", "title", "accent_color", "text_color", "card_color", "font")))
    # (user 2026-12-27 "looks better", Petal's card drawing peek-settings) short steps of cards: Quick Start is how
    # the picture shows (a card each) and where chat plays (there is no command: viewers just type what they see);
    # Pictures is a switch card for each kind, several on at once; Rounds holds the rounds and the Leaves.
    step_tabs = {"Quick Start": "Start", "Pictures": "Pictures", "Rounds": "Rounds", "Leaderboard": "Board",
                 "Pick a Look": "Look"}
    steps = (("Quick Start", ("reveal", "only_live", *sg.PLACE_DEFAULTS)),
             ("Pictures", (*KINDS, "folder")),
             ("Rounds", ("round_s", "auto_restart", "next_s", "say_guesses", "say_rounds", "give_leaves", "most_leaves")),
             ("Leaderboard", ("monthly_reset", "say_winner")),
             ("Pick a Look", ("look", "hide_idle", "title", "accent_color", "text_color", "card_color", "font")))
    step_bars = {"reveal": "How It Shows", "play_twitch": "Chat Plays", "round_s": "Rounds", "give_leaves": "Leaves"}
    pick_cards = {"reveal": {"mix": ("refresh", "All three ways"), "blur": ("drop", "Slowly sharpens"),
                             "tiles": ("grid", "Piece by piece"), "zoom": ("search", "Starts close up")}}
    place_cards = tuple(sg.PLACE_DEFAULTS)
    switch_cards = {"pic_critters": "bug", "pic_fish": "fish", "pic_animals": "walkers", "pic_plants": "leaf",
                    "pic_people": "people", "pic_folder": "folder"}
    keep_one = (KINDS,)  # (Petal 2026-12-27) the last kind still on can't be turned off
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
        super().__init__(source_id, carried(settings))
        self._frame = painted.Frame()
        self._card = painted.Aside(self._frame)
        self.status = "ok"

    @property
    def size(self) -> tuple[int, int]:
        return W, H

    def update(self, settings: dict[str, Any]) -> None:
        super().update(carried(settings))
        self._card.forget()

    def sleep(self) -> None:
        self._frame.release()
        _SCENE.clear()

    def video_frame(self) -> np.ndarray | None:
        shown = view(time.monotonic(), {**self.defaults, **self.settings})
        return sg.show_card(self, shown, shown["state"] not in ("stopped", "paused"), paint, W, H)


sg.controls(KIND, "Picture Peek", ACTIONS, PicturePeekSource.defaults)


# The Leaderboard step in its settings, and Back Up, Restore and Clear Data in the pop-up's foot (user 2026-12-27:
# "a leaderboard within the plugin option", "all data should have a backup or clear option") --------------------

def board_rows() -> list[tuple]:
    """This month's board, best first: who, the Leaves they won, the pictures they named and their best round."""
    return [(row.get("name", ""), f"{int(row.get('score', 0)):,}", f"{int(row.get('plays', 0)):,}",
             f"{int(BOARD.best.get(key, {}).get('best', 0)):,}") for key, row in BOARD.ranked()]


def past_winners() -> list[tuple]:
    return [(community.month_name(w.get("month", "")), w.get("name", ""), f"{int(w.get('score', 0)):,} Leaves")
            for w in reversed(BOARD.winners)]


def reset_month_now() -> None:
    """Reset Now: this month's scores start again (nobody is made the month's winner; best rounds and past winners
    stay)."""
    BOARD.rows = {}
    BOARD.save()
    GAME.version += 1  # the card's own board is drawn again


if hasattr(community, "Leaderboard"):  # the shared plugin pop-up draws it
    PicturePeekSource.leaderboard = community.Leaderboard("Leaderboard", ("Leaves", "Pictures", "Best Round"),
                                                          board_rows, past_winners, reset_month_now,
                                                          files=("picture_peek.json",))
