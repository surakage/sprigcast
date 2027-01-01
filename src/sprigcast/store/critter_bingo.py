"""Critter Bingo: free bingo cards of Village Critters. SprigCast calls a critter every few seconds on its own
scoreboard, every card marks itself, and the first to call Bingo with a winning card wins Chat Bot points (your
"Leaves").

Add Critter Bingo (+ → Plugins → Critter Bingo) to the bloom you play in: it gets its own sprig with the scoreboard
(the critter just called, the ones before it, who has won). Start a game by right-clicking it (Start Game), with a
hotkey, a mod's "!bingo start" in chat, the Stream Deck or Control API (bingo.start), or let Play Again start the
next one by itself.

Viewers play two ways:
    Twitch extension  the Bingo tab under the video: a card made from the game and their Twitch id, so nobody can
                      swap theirs and SprigCast can check a Bingo without keeping any cards
    Chat (Twitch, YouTube, Kick)  "!bingo" deals a 3 x 3 card in chat, "!bingo" again with a winning card calls
                      Bingo, "!bingo card" shows it again with the called critters ticked

    Card Size        3 x 3, 4 x 4 or 5 x 5 (the middle is free) for the extension's cards
    Way to Win       any line, four corners, an X, the full card, or a different one each game
    Critters per Game how many critters can be called in a game (30): fewer, Bingo comes sooner
    Calls Every      seconds between calls (15)
    First Prize      points for the first Bingo (500); the next places get half the one before
    Winners          how many Bingos end the game (3)
    Play Again       start the next game by itself, after a short break (off)

Your own squares (On the Cards): type what might happen on stream, one a line ("Rage quits", "Cat on the desk",
"Someone raids"), and pick Your Own, or Both to mix them with critters SprigCast calls by
itself. Your squares are never called by themselves: you or a mod tick each one off when it happens, from the
scoreboard's right-click menu, a hotkey or Stream Deck button for each (bingo.mark), or "!bingo mark rage" in chat
(part of its words or its number on the list; "!bingo unmark ..." takes a tick back). A picture in Square Pictures
named like a square ("rage quits.png") shows on the scoreboard; without one, its words do.

Viewers' Squares: viewers type "!bingo add Cat walks by" in chat. Every idea waits for your or a mod's OK (every
viewer sees a card's words, so nothing goes on one unchecked): Waiting for You (Tools → Twitch Extension), the
scoreboard's right-click menu (OK Viewer's Square / No to), or "!bingo ok" (the oldest, or its words or its number),
"!bingo no ...", "!bingo ideas" in chat. One idea waits per viewer; no links, never a word blocked in chat (the Chat
panel's list) or in Critter Bingo's own Blocked Words. OKed
squares are kept (in the account's critter-bingo-squares.json) and go on the cards from the next game, ticked like
yours; on a critters card they mix in. "!bingo no <words>" takes one off the list for good.

Fair calls: a Bingo counts from the call that finished the card, not from when the press arrived, as long as it
comes before the next call (and a few seconds more). Two viewers finished by the same call share the place and its
prize, so a slow phone never loses to a fast one.

Light: the scoreboard redraws only when something changes (a call, a Bingo, a short pop after each), calls only
happen while the scoreboard is on screen, the three sounds are made once, and chat is read only when it changed.

Cards cost nothing and need no Bits. Prizes need the Chat Bot's points on; without them, Bingo still plays for fun.

A SprigCast store plugin: add it from Tools → Plugin store.
"""

from __future__ import annotations

import functools
import logging
import random
import threading
import time
from collections import deque
from pathlib import Path
from typing import Any

import numpy as np

from sprigcast import community
from sprigcast.chat.feed import CHAT_READERS, FEED
from sprigcast.control.native import ApiError, register_action
from sprigcast.core import painted, showing
from sprigcast.core.source import Source, register
from sprigcast.plugin_hooks import live_for_viewers, register_hotkeys, register_item_menu

log = logging.getLogger(__name__)

PLUGIN = {"id": "critter_bingo", "name": "Critter Bingo", "version": 82, "adds": "Source",
          "platforms": ("twitch", "youtube", "kick"),
          "works_with": "The SprigCast Twitch extension, or chat on Twitch, YouTube and Kick",
          "needs": ("The SprigCast Twitch extension, for cards under the video (optional: cards also work in chat)",
                    "Chat Bot points (Leaves), for prizes (optional)",),
          "about": "Free critter bingo cards in the Twitch extension and in chat: SprigCast calls critters, the first "
                   "Bingo wins points.",
          "new": "An empty Blocked Words box says how to fill it. "
                 "Before: it was a bare box."}

KIND = "critter_bingo"
CHAT_READERS.add(KIND)
W, H = 560, 330
SIZES = (("3", "3 x 3"), ("4", "4 x 4"), ("5", "5 x 5"))
WINS = (("line", "Any Line"), ("corners", "Four Corners"), ("x", "An X"), ("full", "Full Card"),
        ("mix", "A Different One Each Game"))
WIN_WORDS = {"line": "a full line (across, down or corner to corner)", "corners": "all four corners",
             "x": "an X (both corner-to-corner lines)", "full": "every square"}
PLACES = ("twitch", "youtube", "kick")
MODS = {"moderator", "broadcaster", "owner"}
SHOWN_BEFORE = 6  # the calls before the last one, on the scoreboard
CALLS_A_LINE = 4  # Overlay: Hide, Chat Only: this many calls are said in one chat line
SLEEP_AFTER_S = 15.0  # the scoreboard not drawn this long (not in the bloom on screen): no calls, no new games
LATE_S = 4.0  # a Bingo still counts from its call this long after the next call was due (the extension asks every 3 s)
TIE_S = 6.0  # after the last winner, claims finished by the same call can still come in this long
POP_S, POP_STEP_S = 0.6, 0.15  # the critter just called pops in this long, redrawn at these steps
WON_S = 5.0  # the gold BINGO! banner stays up this long
CHAT_SIZE = 3  # chat cards are 3 x 3: nine names fit in one chat line everywhere (YouTube: 200 characters)
CHAT_MOST = 500  # chat players a game
TELL_EVERY_S = 15.0  # one card line a viewer this often ("!bingo card", "not yet")
LINES_A_TICK = 2  # card lines sent each second, the rest wait their turn (a crowd typing !bingo at the start)
DECKS = (("critters", "Critters"), ("own", "Your Own"), ("mixed", "Both"))
OWN = 1000  # your own squares are numbered OWN + 1, OWN + 2 ... on cards (critters are 1 to 151)
SQUARES_MOST, SQUARE_LONGEST = 40, 28  # what fits a card, a chat line and the extension's 4 KB snapshot
CHAT_SQUARE = 14  # a square's words on a chat card are cut to this

_LOCK = threading.Lock()
GAME: dict[str, Any] = {"round": "", "pool": [], "called": [], "times": [], "winners": [], "next": 0.0, "over": True,
                        "deck": "critters", "squares": {},
                        "ended": 0.0, "size": 4, "win": "line", "next_wall": 0, "closing": 0.0, "last_done": 0,
                        "called_at": float("-inf"), "won_at": float("-inf")}
CHAT: dict[str, Any] = {"players": {}, "told": {}, "version": None, "seen": None, "same": [], "out": deque(maxlen=60)}
CUES: list[tuple[int, str]] = []  # (number, sound name): moments for the sprig to play, newest last
_SETTINGS: dict[str, Any] = {}
# Viewers' squares: "!bingo add <words>" in chat waits in Waiting for You (viewer_requests, kind "bingo") for your
# or a mod's OK: every viewer sees a card's words in the extension, so Twitch wants them moderated first (Heather).
# "ok": [words, name], kept in the account's file till removed, and on the cards from the next game on
VIEWER: dict[str, Any] = {"ok": None}
WAITING_MOST = 20  # ideas waiting for an OK at once (one each viewer)
VIEWERS_FILE = "critter-bingo-squares.json"
_SEEN = [float("-inf")]  # when the scoreboard was last drawn


def _n(settings: dict[str, Any], key: str, default: float, low: float, high: float) -> float:
    try:
        return min(high, max(low, float(settings.get(key, default))))
    except (TypeError, ValueError):
        return default


def _cue(name: str) -> None:
    CUES.append(((CUES[-1][0] + 1) if CUES else 1, name))
    del CUES[:-8]


# Cards: the same numbers here and in the extension (frontend/app.js bingoCard) --------------------------------


def fnv(text: str) -> int:
    """FNV-1a, 32 bits, of the text's UTF-8."""
    h = 0x811C9DC5
    for byte in text.encode("utf-8"):
        h = ((h ^ byte) * 0x01000193) & 0xFFFFFFFF
    return h


def mulberry(seed: int):
    """mulberry32: a tiny random number maker JavaScript can match bit for bit. Numbers in 0..1."""
    state = [seed & 0xFFFFFFFF]

    def imul(a: int, b: int) -> int:
        return (a * b) & 0xFFFFFFFF

    def next_number() -> float:
        state[0] = (state[0] + 0x6D2B79F5) & 0xFFFFFFFF
        a = state[0]
        t = imul(a ^ (a >> 15), 1 | a)
        t = ((t + imul(t ^ (t >> 7), 61 | t)) & 0xFFFFFFFF) ^ t
        return ((t ^ (t >> 14)) & 0xFFFFFFFF) / 4294967296

    return next_number


def pick(items: list, count: int, seed_text: str) -> list:
    """`count` of `items`, in a shuffled order made from seed_text (a partial Fisher-Yates)."""
    rand = mulberry(fnv(seed_text))
    out = list(items)
    count = min(count, len(out))
    for i in range(count):
        j = i + int(rand() * (len(out) - i))
        out[i], out[j] = out[j], out[i]
    return out[:count]


def village_nums() -> list[int]:
    return [num for num, _name, _art in community.village()]


def pool_of(round_id: str, count: int) -> list[int]:
    """The critters a game can call (village numbers)."""
    return pick(village_nums(), count, f"{round_id}:pool")


def card_of(round_id: str, uid: str, pool: list[int], size: int) -> list[int]:
    """A viewer's extension card, row by row (0: the free middle of a 5 x 5)."""
    cells = size * size - (1 if size == 5 else 0)
    chosen = pick(pool, cells, f"{round_id}:{uid}")
    if size == 5:
        chosen.insert(12, 0)
    return chosen


def chat_card_of(round_id: str, key: str, pool: list[int]) -> list[int]:
    """A chat player's 3 x 3 card ("twitch:123", "youtube:UC..."): its own seed, so it's never the extension card."""
    return pick(pool, CHAT_SIZE * CHAT_SIZE, f"{round_id}:chat:{key}")


def shapes(size: int, win: str = "line") -> list[list[int]]:
    """The groups of squares that win (any one of them, every square in it marked)."""
    if win == "corners":
        return [[0, size - 1, size * (size - 1), size * size - 1]]
    if win == "x":
        return [sorted({i * size + i for i in range(size)} | {i * size + size - 1 - i for i in range(size)})]
    if win == "full":
        return [list(range(size * size))]
    lines = [[r * size + c for c in range(size)] for r in range(size)]
    lines += [[r * size + c for r in range(size)] for c in range(size)]
    return lines + [[i * size + i for i in range(size)], [i * size + size - 1 - i for i in range(size)]]


def has_bingo(card: list[int], called: set[int], size: int, win: str = "line") -> bool:
    marked = [n == 0 or n in called for n in card]
    return any(all(marked[i] for i in group) for group in shapes(size, win))


def done_at(card: list[int], called: list[int], size: int, win: str = "line") -> int:
    """The call (1 = the first) that finished the card, or 0 when it isn't finished yet."""
    when = {num: i + 1 for i, num in enumerate(called)}
    best = 0
    for group in shapes(size, win):
        steps = [0 if card[i] == 0 else when.get(card[i], -1) for i in group]
        if -1 not in steps:
            finished = max(steps) or 1
            best = finished if not best else min(best, finished)
    return best


# The game -------------------------------------------------------------------------------------------------------


def prize_for(settings: dict[str, Any], place: int) -> int:
    """Points for the `place`th Bingo (1 = first): half the one before."""
    return int(_n(settings, "prize", 500, 0, 10_000_000)) >> max(0, place - 1)


def _say(text: str, places: tuple[str, ...] | None = None) -> None:
    """A bot line (a helper thread). The game's own lines go to Twitch and Kick: YouTube's bot lines cost its daily
    quota, so YouTube only gets the answers its own players asked for. places: an answer's; else where you're live."""
    own = places is None
    places = tuple(p for p in places or ("twitch", "kick") if _SETTINGS.get(f"play_{p}", True))  # only where chat plays (Quick Start)
    if not text or not places:
        return
    try:
        from sprigcast import chat_bot, chat_extras

        chat_bot.say(text, chat_extras.still_live(places, "critter bingo's line") if own else places,
                     what="critter bingo")
    except Exception:
        log.debug("critter bingo: nothing said", exc_info=True)


def cut(words: str) -> str:
    """A square's words on one line, cut to SQUARE_LONGEST at the last space (mid-word only with no space)."""
    words = " ".join(str(words or "").split())
    if len(words) <= SQUARE_LONGEST:
        return words
    head = words[:SQUARE_LONGEST + 1]
    return (head.rsplit(" ", 1)[0] if " " in head else words[:SQUARE_LONGEST]).strip()


def squares_of(settings: dict[str, Any]) -> list[str]:
    """Your own squares, one a line (Your Squares), each said once, cut to fit."""
    out: list[str] = []
    for line in str(settings.get("squares") or "").splitlines():
        words = cut(line)
        if words and words.lower() not in {w.lower() for w in out}:
            out.append(words)
    return out[:SQUARES_MOST]


def viewers_add(settings: dict[str, Any]) -> bool:
    """Viewers can add squares (each waits for your or a mod's OK). Saved as "ask" or "off" before version 76."""
    return settings.get("viewer_squares", True) not in ("off", False, 0, "", None)


def pictures_home() -> Path:
    """Where Add Pictures keeps a square's picture when no folder was picked: Pictures/SprigCast Bingo Squares."""
    from PySide6.QtCore import QStandardPaths

    pictures = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.PicturesLocation)
    return (Path(pictures) if pictures else Path.home() / "Pictures") / "SprigCast Bingo Squares"


def viewer_ok() -> list[list[str]]:
    """The viewers' squares that were OKed: [words, who], read from the account's file the first time."""
    if VIEWER["ok"] is None:
        data = community.load_json(community.account_file(VIEWERS_FILE)) or {}
        VIEWER["ok"] = [[cut(w), str(n)[:40]] for w, n in data.get("ok") or [] if str(w).strip()]
    return VIEWER["ok"]


community.board(VIEWERS_FILE, VIEWER, lambda kept, _path: kept.__setitem__("ok", None))  # (Restore: read again)


def _save_viewers() -> None:
    community.save_json(community.account_file(VIEWERS_FILE), {"ok": viewer_ok()})


def _requests():
    from sprigcast import viewer_requests

    return viewer_requests


def waiting_ideas() -> list[dict]:
    """The viewers' squares waiting for an OK (in Waiting for You), oldest first."""
    return [row for row in _requests().waiting() if row.get("kind") == "bingo"]


def _chat_filter():
    """The Chat panel's blocked words (the same list chat uses), as one pattern; None when there are none."""
    try:
        from sprigcast.chat import word_filter

        return word_filter.pattern(word_filter.load()[0])
    except Exception:  # noqa: BLE001 (no app settings: tests)
        return None


def clean_square(words: str, settings: dict[str, Any]) -> tuple[str, str]:
    """(the square, "") or ("", why not): one line, no links, no blocked word (chat's or Critter Bingo's own)."""
    from sprigcast.chat import word_filter

    words = " ".join(str(words or "").split())
    if word_filter.has_link(words):
        return "", "no links on the cards."
    own = word_filter.pattern(word_filter.parse(str(settings.get("blocked") or "")))
    chat = _chat_filter()
    if any(p is not None and p.search(words) for p in (own, chat)):
        return "", "that one can't go on the cards."
    words = cut(words)
    if len(words) < 3:
        return "", f"say what might happen, like: !{settings.get('command') or 'bingo'} add Cat walks by"
    taken = {w.lower() for w in squares_of(settings)} | {w.lower() for w, _n in viewer_ok()} | {
        str(r.get("square", "")).lower() for r in waiting_ideas()}
    if words.lower() in taken:
        return "", "that square is on the list already."
    return words, ""


def suggest(words: str, name: str, key: str, settings: dict[str, Any]) -> str:
    """A viewer's idea for a square: it waits for your or a mod's OK. What to tell them."""
    if not viewers_add(settings):
        return "viewers' squares are off right now."
    ideas = waiting_ideas()
    if any(r.get("key") == key for r in ideas):
        return "your last idea is still waiting for a mod. One at a time!"
    if len(ideas) >= WAITING_MOST:
        return "lots of ideas are waiting already. Try again in a bit!"
    square, why = clean_square(words, settings)
    if why:
        return why
    asked, told = _requests().ask("bingo", key, name, f"Bingo square: {square}", 0, square=square)
    return f'thanks! "{square}" is waiting for a mod to OK it.' if asked else told


def _find(words: str, rows: list[str]) -> tuple[int, str]:
    """(index, "") of the one named by its number in the list or its words, else (-1, why)."""
    words = " ".join(str(words or "").split()).lower()
    if not words:
        return 0, ""
    if words.isdigit():
        n = int(words) - 1
        return (n, "") if 0 <= n < len(rows) else (-1, f"there's no idea {words}.")
    found = [i for i, row in enumerate(rows) if words in row.lower()]
    if len(found) == 1 or (found and rows[found[0]].lower() == words):
        return found[0], ""
    return -1, ("Which one? " + ", ".join(rows[i] for i in found[:4])) if found else f'No idea says "{words}".'


def _approved(row: dict) -> None:
    """Yes in Waiting for You (or a mod's !bingo ok): on the cards from the next game."""
    with _LOCK:
        square = cut(row.get("square", ""))
        if not square or square.lower() in {w.lower() for w, _n in viewer_ok()}:
            return
        if len(viewer_ok()) >= SQUARES_MOST:
            viewer_ok().pop(0)  # the list is full: the oldest makes room
        viewer_ok().append([square, str(row.get("name", ""))[:40]])
        _save_viewers()
    platform = str(row.get("key", "twitch")).partition(":")[0] or "twitch"
    _tell(str(row.get("key", "")), platform, f'@{row.get("name", "")} "{square}" goes on the cards from the next game!',
          time.monotonic(), always=True)
    log.info("critter bingo: a viewer's square was OKed")


def approve(words: str = "") -> str:
    """OK a waiting idea (the oldest when no words). "" or why not."""
    ideas = waiting_ideas()
    if not ideas:
        return "no ideas are waiting."
    i, why = _find(words, [str(r.get("square", "")) for r in ideas])
    if why:
        return why
    return "" if _requests().approve(ideas[i]["n"]) else "that one was answered already."


def refuse(words: str = "") -> str:
    """Say no to a waiting idea, or take an OKed square off the list. "" or why not."""
    ideas = waiting_ideas()
    i, why = _find(words, [str(r.get("square", "")) for r in ideas]) if ideas else (-1, "no ideas are waiting.")
    if not why:
        _requests().decline(ideas[i]["n"])
        return ""
    if not words:
        return why
    with _LOCK:
        i, why = _find(words, [w for w, _n in viewer_ok()])
        if why:
            return why if viewer_ok() else "there are no viewers' squares."
        viewer_ok().pop(i)
        _save_viewers()
    return ""


try:
    _requests().on_approved("bingo", _approved)
except Exception:  # noqa: BLE001 (tests without the app)
    log.debug("critter bingo: Waiting for You isn't here")


def deck_of(settings: dict[str, Any]) -> str:
    deck = str(settings.get("deck") or "critters")
    return deck if deck in dict(DECKS) else "critters"


def label(num: int) -> str:
    """A square's words: a critter's name or one of your own."""
    if num > OWN:
        return GAME["squares"].get(num, "?")
    return next((name for n, name, _art in community.village() if n == num), "?")


def start(settings: dict[str, Any] | None = None, now: float | None = None) -> str:
    settings = {**CritterBingoSource.defaults, **(settings or _SETTINGS)}
    now = time.monotonic() if now is None else now
    size = int(_n(settings, "size", 4, 3, 5))
    cells = size * size - (1 if size == 5 else 0)
    count = int(_n(settings, "pool", 30, 12, 80))
    win = str(settings.get("win") or "line")
    if win not in WIN_WORDS:
        win = random.choice(tuple(WIN_WORDS)) if win == "mix" else "line"
    deck = deck_of(settings)
    round_id = f"{random.randrange(36**6):06x}"
    mine = squares_of(settings) if deck != "critters" else []
    if viewers_add(settings):  # the viewers' squares join yours (on a critters card they mix in)
        have = {w.lower() for w in mine}
        mine += [w for w, _n in viewer_ok() if w.lower() not in have][:max(0, SQUARES_MOST - len(mine))]
        if deck == "critters" and mine:
            deck = "mixed"
    own = {OWN + 1 + i: words for i, words in enumerate(mine)}
    if deck == "own":
        pool = pick(list(own), len(own), f"{round_id}:pool")
        if len(pool) < max(cells, CHAT_SIZE * CHAT_SIZE if settings.get("chat_cards", True) else 0):
            need = max(cells, CHAT_SIZE * CHAT_SIZE)
            return f"Critter Bingo needs at least {need} of Your Squares for this card size ({len(pool)} now)."
    else:
        critters = max(count, cells) - (len(own) if deck == "mixed" else 0)
        pool = pool_of(round_id, max(critters, cells // 2)) + list(own)
        if len(pool) < cells:
            return "Critter Bingo needs the Village Critters (Critter Catch's art)."
    with _LOCK:
        GAME.update(round=round_id, pool=pool, called=[], times=[], winners=[], over=False, ended=0.0, size=size,
                    win=win, next=now + 6.0, next_wall=int(time.time() + 6) if deck != "own" else 0, closing=0.0, last_done=0,
                    called_at=float("-inf"), won_at=float("-inf"), deck=deck, squares=own)
        CHAT["players"].clear()
        CHAT["told"].clear()
    _cue("start")
    log.info("critter bingo: a game started (%s)", win)
    if settings.get("say_chat", True):
        how = " or type !bingo in chat" if settings.get("chat_cards", True) else ""
        _say(f"Critter Bingo is starting! To win: {WIN_WORDS[win]}. Open the SprigCast extension under the video "
             f"for your free card{how}.")
    return ""


def call(settings: dict[str, Any], now: float, num: int | None = None) -> int | None:
    """The next critter called (its number), or None when every one is out. With `num`: that square, ticked by
    hand (your own squares are only ever ticked by hand, when they happen on stream)."""
    with _LOCK:
        left = [n for n in GAME["pool"] if n not in GAME["called"] and (n <= OWN or num is not None)]
        if num is not None:
            left = [num] if num in left else []
        if GAME["over"] or GAME["closing"] or not left:
            return None
        num = random.choice(left)
        GAME["called"].append(num)
        GAME["times"].append(now)
        GAME["called_at"] = now
        gap = _n(settings, "call_s", 15, 5, 120)
        GAME["next"] = now + gap
        GAME["next_wall"] = int(time.time() + gap)
    _cue("call")
    return num


def find_square(words: str) -> tuple[list[int], str]:
    """Your squares on this game's cards that `words` names: its number on the list (1, 2 ...), its words, or a
    part of them. ([matches], what to say when it isn't exactly one)."""
    words = " ".join(str(words or "").lower().split())
    own = GAME["squares"]
    if not own:
        return [], "This game has no squares of your own."
    if words.isdigit():
        num = OWN + int(words)
        return ([num], "") if num in own else ([], f"There's no square {words}.")
    exact = [n for n, w in own.items() if w.lower() == words]
    found = exact or [n for n, w in own.items() if words and words in w.lower()]
    if not found:
        return [], f'No square has "{words}" in it.'
    if len(found) > 1:
        return found, "Which one? " + ", ".join(own[n] for n in found[:4])
    return found, ""


def mark(words: str, now: float | None = None) -> str:
    """Tick one of your squares off: it happened on stream. "" or why not."""
    now = time.monotonic() if now is None else now
    if GAME["over"] or not GAME["round"]:
        return "No game of Critter Bingo is on."
    found, why = find_square(words)
    if len(found) != 1:
        return why
    if found[0] in GAME["called"]:
        return f"{GAME['squares'][found[0]]} is already ticked."
    if call({**CritterBingoSource.defaults, **_SETTINGS}, now, found[0]) is None:
        return "The game already has its winners."
    if showing.chat_only(_SETTINGS):
        _say(f"Critter Bingo: {GAME['squares'][found[0]]} is ticked! Type "
             f"!{str(_SETTINGS.get('command') or 'bingo').strip().lstrip('!') or 'bingo'} to check your card or call Bingo.")
    log.info("critter bingo: a square of yours was ticked")
    return ""


def unmark(words: str) -> str:
    """Take a tick back (a mistake). Bingos already won stay won. "" or why not."""
    found, why = find_square(words)
    if len(found) != 1:
        return why
    with _LOCK:
        if found[0] not in GAME["called"]:
            return f"{GAME['squares'][found[0]]} isn't ticked."
        at = GAME["called"].index(found[0])
        del GAME["called"][at]
        if at < len(GAME["times"]):
            del GAME["times"][at]
    return ""


def end(now: float, why: str = "") -> None:
    with _LOCK:
        if GAME["over"]:
            return
        GAME.update(over=True, ended=now, next_wall=0, closing=0.0)
    log.info("critter bingo: a game ended%s", f" ({why})" if why else "")


def _calls_line(settings: dict[str, Any]) -> str:
    """The newest calls, for chat when there's no board to see them on."""
    named = {num: name for num, name, _art in community.village()}
    said = [GAME["squares"].get(num) or named.get(num, "?") for num in GAME["called"][-CALLS_A_LINE:]]
    word = str(settings.get("command") or "bingo").strip().lstrip("!") or "bingo"
    return f"Critter Bingo called: {', '.join(said)}. Type !{word} to check your card or call Bingo."


def tick(_api=None, now: float | None = None) -> None:
    """Every second on the UI thread: chat's !bingo, the next call when it's time, the end of a game that has its
    winners, Play Again's next game, and the card lines waiting to go out."""
    now = time.monotonic() if now is None else now
    leaf = community.settings_of(_api, KIND, CritterBingoSource.defaults) if _api is not None else None
    if leaf is not None and showing.chat_only(leaf):  # no board to be drawn: it plays wherever the sprig is
        _SETTINGS.update(leaf, viewer_squares=viewers_add(leaf), say_chat=True, chat_cards=True)
        _SEEN[0] = now
    settings = dict(_SETTINGS)
    unseen = showing.chat_only(settings)
    if not settings or now - _SEEN[0] > SLEEP_AFTER_S:
        return
    read_chat(settings, now)
    if GAME["closing"] and now >= GAME["closing"]:
        end(now, "enough winners")
    elif not GAME["over"] and not GAME["closing"] and now >= GAME["next"] and GAME.get("deck") != "own":
        if call(settings, now) is None:
            if all(n in GAME["called"] for n in GAME["pool"]):
                end(now, "every square called")
            else:  # every critter is out; your own squares wait to be ticked
                GAME["next"], GAME["next_wall"] = float("inf"), 0
        elif unseen and len(GAME["called"]) % CALLS_A_LINE == 0:
            _say(_calls_line(settings))
    elif GAME["over"] and settings.get("again", False) and GAME["round"] \
            and (not unseen or live_for_viewers() is not None) \
            and now - GAME["ended"] >= _n(settings, "again_s", 60, 15, 3600):
        start(settings, now)
    for _ in range(LINES_A_TICK):
        if not CHAT["out"]:
            break
        text, places = CHAT["out"].popleft()
        _say(text, places)


_TIMER = community.every(1000, tick)


def claim(key: str, name: str, card: list[int], size: int, now: float, settings: dict[str, Any]) -> tuple[str, int]:
    """A Bingo called with this card: (what to tell the viewer, the points given). Counts from the call that finished
    the card when it comes in time (fair to slow phones); ties share a place."""
    with _LOCK:
        if GAME["over"]:
            return "This game is over. Watch for the next one!", 0
        if any(w[0] == key for w in GAME["winners"]):
            return "You already got Bingo this game!", 0
        win = GAME["win"]
        done = done_at(card, GAME["called"], size, win)
        if not done:
            return f"Not yet: you need {WIN_WORDS[win]}.", 0
        times = GAME["times"]
        finished = times[done - 1] if done - 1 < len(times) else now
        if now - finished > _n(settings, "call_s", 15, 5, 120) + LATE_S:
            done = len(GAME["called"])  # late: it counts from the call on now
        if GAME["closing"] and done > GAME["last_done"]:
            return "So close! The game already has its winners.", 0
        place = 1 + len({w[2] for w in GAME["winners"] if w[2] < done})
        GAME["winners"].append((key, str(name)[:40], done, place))
        GAME["won_at"] = now
        if len(GAME["winners"]) >= int(_n(settings, "winners", 3, 1, 20)) and not GAME["closing"]:
            GAME["closing"] = now + TIE_S  # no more calls; a tie from the same call can still come in
            GAME["last_done"] = done
    prize = prize_for(settings, place)
    given = 0
    if prize:
        from sprigcast import chat_bot

        given = chat_bot.reward(key, prize, name, "Critter Bingo")
    _cue("bingo")
    if settings.get("say_chat", True):
        won = f" and wins {given:,} points" if given else ""
        _say(f"BINGO! {name} got {WIN_WORDS[GAME['win']].split(' (')[0]}{won}!")
    log.info("critter bingo: a viewer got Bingo (place %d)", place)
    places = {1: "first", 2: "second", 3: "third"}
    return f"BINGO! You're {places.get(place, f'number {place}')}" + (f" and won {given:,} points!" if given
                                                                       else "!"), given


def from_viewer(key: str, name: str, round_id: str, now: float | None = None) -> str:
    """Bingo pressed in the Twitch extension (extension_acts, the UI thread): the card is checked. What to tell
    the viewer."""
    settings = {**CritterBingoSource.defaults, **_SETTINGS}
    if not _SETTINGS:
        return "Critter Bingo isn't on screen right now."
    now = time.monotonic() if now is None else now
    uid = key.partition(":")[2]
    with _LOCK:
        if round_id != GAME["round"]:
            return "That card is from another game. Your new card is up now."
        card = card_of(GAME["round"], uid, GAME["pool"], GAME["size"])
        size = GAME["size"]
    return claim(key, name, card, size, now, settings)[0]


# Chat: !bingo on Twitch, YouTube and Kick ----------------------------------------------------------------------


def _names(card: list[int], called: set[int]) -> str:
    named = {num: name for num, name, _art in community.village()}
    cells = [("✓" if num in called else "") + (GAME["squares"].get(num, "?")[:CHAT_SQUARE].strip() if num > OWN
                                                else named.get(num, "?")) for num in card]
    return " | ".join(" ".join(cells[r * CHAT_SIZE:(r + 1) * CHAT_SIZE]) for r in range(CHAT_SIZE))


def _tell(key: str, platform: str, text: str, now: float, always: bool = False) -> None:
    if not always and now - CHAT["told"].get(key, float("-inf")) < TELL_EVERY_S:
        return  # said to them a moment ago: quiet, so a crowd can't flood chat
    CHAT["told"][key] = now
    CHAT["out"].append((text, (platform,)))


def chat_command(text: str, name: str, key: str, platform: str, mod: bool, settings: dict[str, Any],
                 now: float) -> str:
    """One "!bingo ..." line. What it did (for tests)."""
    parts = text[1:].split()
    sub = parts[1].lower() if len(parts) > 1 else ""
    if mod and sub in ("mark", "tick", "unmark", "untick"):
        words = " ".join(parts[2:])
        said = unmark(words) if sub.startswith("un") else mark(words, now)
        if said:
            _tell(key, platform, f"@{name} {said}", now, always=True)
        return sub
    if sub in ("add", "idea", "suggest"):
        said = suggest(" ".join(parts[2:]), name, key, settings)
        _tell(key, platform, f"@{name} {said}", now, always=said.startswith(("thanks", '"')))
        return "add"
    if mod and sub in ("ok", "yes", "no", "nope", "ideas"):
        if sub == "ideas":
            rows = waiting_ideas()
            said = ("Waiting: " + "; ".join(f"{i}. {r.get('square', '')} ({r.get('name', '')})"
                                            for i, r in enumerate(rows[:6], 1)) if rows else "No ideas are waiting.")
        else:
            words = " ".join(parts[2:])
            said = (approve(words) if sub in ("ok", "yes") else refuse(words)) or (
                "OK: on the cards from the next game." if sub in ("ok", "yes") else "Taken off.")
        _tell(key, platform, f"@{name} {said}", now, always=True)
        return sub
    if mod and sub in ("start", "stop", "end", "call"):
        if sub == "start":
            if not GAME["over"]:
                return "busy"
            why = start(settings, now)
            if why:
                _tell(key, platform, f"@{name} {why}", now, always=True)
            return "start"
        if sub == "call":
            call(settings, now)
            return "call"
        end(now, "stopped by a mod")
        return "stop"
    if not settings.get("chat_cards", True):
        return ""
    if GAME["over"] or not GAME["round"]:
        _tell(key, platform, f"@{name} no Critter Bingo game is on right now.", now)
        return "none"
    with _LOCK:
        joined = key in CHAT["players"]
        if not joined:
            if len(CHAT["players"]) >= CHAT_MOST or len(CHAT["out"]) >= CHAT["out"].maxlen:
                return "full"  # not dealt in: a !bingo a moment later still gets them a card
            CHAT["players"][key] = name
        card = chat_card_of(GAME["round"], key, GAME["pool"])
        called = set(GAME["called"])
    if not joined:
        _tell(key, platform, f"@{name} your Bingo card: {_names(card, called)}", now, always=True)
        return "card"
    if sub != "card" and done_at(card, GAME["called"], CHAT_SIZE, GAME["win"]):
        told, _given = claim(key, name, card, CHAT_SIZE, now, settings)
        if not told.startswith("BINGO!"):
            _tell(key, platform, f"@{name} {told}", now, always=True)
        elif platform == "youtube" or not settings.get("say_chat", True):
            _tell(key, platform, f"@{name} {told}", now, always=True)  # YouTube doesn't hear the game's own lines
        return "claim"
    _tell(key, platform, f"@{name} {'no Bingo yet. Your' if sub != 'card' else 'your'} card: {_names(card, called)}", now)
    return "shown"


def read_chat(settings: dict[str, Any], now: float) -> None:
    """New chat lines since the last look: the !bingo ones. Nothing is read while chat hasn't changed."""
    version = FEED.version
    if version == CHAT["version"]:
        return
    CHAT["version"], lines = FEED.snapshot()
    if CHAT["seen"] is None:  # what chat said before the plugin came isn't for it
        CHAT["seen"] = max((line.at for line in lines), default=0.0)
        CHAT["same"] = [line for line in lines if line.at == CHAT["seen"]]
        return
    word = "!" + (str(settings.get("command") or "bingo").strip().lstrip("!").lower() or "bingo")
    seen, same, newest = CHAT["seen"], CHAT["same"], CHAT["seen"]
    for line in lines:
        if line.at < seen or (line.at == seen and any(line is old for old in same)):
            continue
        newest = max(newest, line.at)
        message = line.message
        said = str(message.text or "").strip()
        if not said.lower().startswith(word) or (len(said) > len(word) and not said[len(word)].isspace()):
            continue
        if message.notice or getattr(message, "ignored", "") or message.platform not in PLACES:
            continue
        if not settings.get(f"play_{message.platform}", True):  # Quick Start: chat plays only where it's on
            continue
        key = f"{message.platform}:{message.user_id or str(message.user).lower()}"
        chat_command(said, message.user or "Someone", key, message.platform,
                     bool(MODS & set(message.badges or ())), settings, now)
    CHAT["seen"], CHAT["same"] = newest, [line for line in lines if line.at == newest]


def extension_view(now: float, wall: float) -> dict | None:
    """For the extension's Bingo tab: the game (its id makes each card), what's called, who won, the way to win."""
    with _LOCK:
        if not GAME["round"]:
            return None
        out = {"round": GAME["round"], "count": len(GAME["pool"]), "size": GAME["size"], "win": GAME["win"],
               "called": list(GAME["called"]), "winners": [w[1] for w in GAME["winners"]][:10],
               "over": GAME["over"], "next": 0 if GAME["over"] or GAME["closing"] else GAME["next_wall"]}
        if GAME.get("squares"):  # your own squares: the extension can't make the pool, so it's sent, with the words
            out["pool"] = list(GAME["pool"])
            out["squares"] = {str(n): w for n, w in GAME["squares"].items()}
        return out


# Sounds: three short ones, made once from tones (no sound files) --------------------------------------------------

RATE = 48_000
_SOUNDS: dict[str, np.ndarray] = {}


def _tone(buf: np.ndarray, freq: float, at: float, dur: float, vol: float) -> None:
    n = min(int(dur * RATE), len(buf) - int(at * RATE))
    t = np.arange(n, dtype=np.float32) / RATE
    wave = np.sin(2 * np.pi * freq * t) + 0.25 * np.sin(4 * np.pi * freq * t) * np.exp(-t * 10)
    env = np.minimum(1.0, t / 0.005) * np.exp(-t / (dur * 0.3)) * np.minimum(1.0, (dur - t) / 0.02)
    buf[int(at * RATE):int(at * RATE) + n] += (wave * env * vol).astype(np.float32)


def sounds() -> dict[str, np.ndarray]:
    """{"call", "bingo", "start"}: mono float32 at the mix rate (about 0.4 MB in all), made the first time."""
    if not _SOUNDS:
        made = {"call": (0.35, ((659.25, 0.0, 0.2, 0.2), (987.77, 0.08, 0.35, 0.18))),  # a bright two-note pop
                "bingo": (1.2, tuple((f, i * 0.09, 0.9, 0.17) for i, f in enumerate((523.25, 659.25, 783.99, 1046.5,
                                                                                    1318.5)))),  # a chord rolling up
                "start": (0.6, ((392.0, 0.0, 0.3, 0.16), (523.25, 0.14, 0.55, 0.16)))}
        for name, (seconds, notes) in made.items():
            buf = np.zeros(int(seconds * RATE), np.float32)
            for note in notes:
                _tone(buf, *note)
            buf *= 0.6 / (float(np.max(np.abs(buf))) or 1.0)
            _SOUNDS[name] = buf
    return _SOUNDS


# The scoreboard -------------------------------------------------------------------------------------------------


PICTURE_TYPES = (".png", ".webp", ".jpg", ".jpeg", ".gif")


def _slug(text: str) -> str:
    return "".join(c for c in str(text).lower() if c.isalnum())


def square_picture(folder: str, words: str) -> str:
    """The picture in Your Pictures named like the square ("Rage quits" -> rage-quits.png, Rage Quits.webp ...),
    or ""."""
    folder = str(folder or "").strip().strip('"')
    if not folder or not words:
        return ""
    try:
        found = [f for f in Path(folder).iterdir() if f.suffix.lower() in PICTURE_TYPES and _slug(f.stem) == _slug(words)]
        found.sort(key=lambda f: -f.stat().st_mtime)  # (the newest, when Change Picture left one of another type)
    except OSError:
        return ""
    return str(found[0]) if found else ""


@functools.lru_cache(maxsize=SHOWN_BEFORE + 2)  # the squares on the board now: read from disk once, not per redraw
def _art(num: int, words: str = "", folder: str = ""):
    from PySide6.QtGui import QImage

    if num > OWN:
        path = square_picture(folder, words)
        image = QImage(path) if path else None
        return (image if image is not None and not image.isNull() else None), words
    critter = next((c for c in community.village() if c[0] == num), None)
    path = community.sample_art(critter[2]) if critter else ""
    return (QImage(path), critter[1]) if path else (None, critter[1] if critter else "")


def _color(text: str, default: str):
    """"#rrggbb" or "#rrggbbaa" (SprigCast's colour boxes keep the see-through last; Qt reads it first)."""
    from PySide6.QtGui import QColor

    text = str(text or default).strip()
    if len(text) == 9 and text.startswith("#"):
        color = QColor(text[:7])
        color.setAlpha(int(text[7:], 16))
        return color
    color = QColor(text)
    return color if color.isValid() else _color(default, default)


def _pop(phase: float) -> float:
    """How big the critter just called is, 0..1 through its pop: in small, a little past full, then settled."""
    if phase >= 1.0:
        return 1.0
    return 0.7 + 0.37 * phase if phase < 0.7 else 1.0 + 0.06 * (1.0 - phase) / 0.3


def paint_board(view: dict, settings: dict[str, Any], detail: float = 1.0):
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QFont, QFontMetrics, QPen

    image, p = painted.canvas(W, H, detail)
    try:
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(_color(settings.get("card_color"), "#151c19e8"))
        p.drawRoundedRect(QRectF(0, 0, W, H), 26, 26)
        accent = _color(settings.get("accent_color"), "#f5c842")

        def text(x, y, w, h, words, size, color, weight=QFont.Weight.Bold, align=Qt.AlignmentFlag.AlignLeft, fit=0):
            font = QFont("Nunito")
            font.setPixelSize(size)
            font.setWeight(weight)
            if fit:  # one line: smaller until it fits (down to `fit` px), then cut with "…"
                while size > fit and QFontMetrics(font).horizontalAdvance(words) > w:
                    size -= 1
                    font.setPixelSize(size)
                words = QFontMetrics(font).elidedText(words, Qt.TextElideMode.ElideRight, int(w))
            p.setFont(font)
            p.setPen(QColor(color))
            p.drawText(QRectF(x, y, w, h), int(align | Qt.AlignmentFlag.AlignVCenter), words)

        text(26, 14, 300, 40, "CRITTER BINGO", 30, accent, QFont.Weight.Black)
        called = view.get("called") or []
        status = "Game over" if view.get("over") else (f"Call {len(called)} of {view.get('count', 0)}" if called
                                                        else "Starting…")
        text(W - 236, 14, 210, 40, status, 22, "#cfe3d6", align=Qt.AlignmentFlag.AlignRight)
        # how far the game is: a thin bar under the title
        count = max(1, int(view.get("count", 0) or 1))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255, 22))
        p.drawRoundedRect(QRectF(26, 56, W - 52, 5), 2.5, 2.5)
        if called:
            p.setBrush(accent)
            p.drawRoundedRect(QRectF(26, 56, max(5.0, (W - 52) * min(1.0, len(called) / count)), 5), 2.5, 2.5)
        # the critter just called, big, in a ring that pops in with it
        scale = _pop(float(view.get("pop", 1.0)))
        ring = QRectF(26, 66, 170, 170)
        p.setBrush(QColor(255, 255, 255, 18))
        p.setPen(QPen(accent, 4) if scale != 1.0 else Qt.PenStyle.NoPen)
        p.drawEllipse(ring.adjusted(*(85 * (1 - scale),) * 2, *(-85 * (1 - scale),) * 2))
        p.setPen(Qt.PenStyle.NoPen)
        own = view.get("squares") or {}
        folder = str(settings.get("folder") or "")
        if called:
            art, name = _art(called[-1], own.get(called[-1], ""), folder)
            side = 142 * scale
            if art is not None and not art.isNull():
                p.drawImage(QRectF(111 - side / 2, 151 - side / 2, side, side), art)
            elif called[-1] > OWN:  # one of your own squares with no picture: its words in the ring
                font = QFont("Nunito")
                font.setPixelSize(max(12, int((26 if len(name) <= 12 else 20) * scale)))
                font.setWeight(QFont.Weight.Black)
                p.setFont(font)
                p.setPen(accent)
                p.drawText(QRectF(111 - side / 2, 151 - side / 2, side, side),
                           int(Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap), name)
                p.setPen(Qt.PenStyle.NoPen)
            big = 40 if len(name) <= 12 else 30 if len(name) <= 18 else 24
            text(206, 92, W - 230, 50, name, big, "#ffffff", QFont.Weight.Black, fit=20)
            text(206, 140, W - 230, 30, "it happened: it's marked on your card" if called[-1] > OWN
                 else "just called: it's marked on your card", 20, "#9fb8a8", fit=15)
        else:
            text(206, 104, W - 230, 60, "Get your free card in the\nSprigCast extension or !bingo", 22, "#ffffff")
        # the calls before it
        before = list(reversed(called[:-1]))[:SHOWN_BEFORE]
        for i, num in enumerate(before):
            x = 206 + i * 56
            p.setBrush(QColor(255, 255, 255, 22))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(QRectF(x, 182, 50, 50))
            art, words = _art(num, own.get(num, ""), folder)
            if art is not None and not art.isNull():
                p.drawImage(QRectF(x + 4, 186, 42, 42), art)
            elif num > OWN:  # its first letters
                text(x, 182, 50, 50, "".join(w[0] for w in words.split()[:2]).upper(), 18, accent, QFont.Weight.Black,
                     Qt.AlignmentFlag.AlignHCenter)
        winners = view.get("winners") or []
        win = WIN_WORDS.get(view.get("win", "line"), WIN_WORDS["line"]).split(" (")[0]
        line = ("Bingo: " + ", ".join(winners[:4])) if winners else f"To win: {win}" + ("  ·  type !bingo" if settings.get("chat_cards", True) else "")
        p.setBrush(QColor(0, 0, 0, 70))
        p.drawRoundedRect(QRectF(18, H - 76, W - 36, 56), 18, 18)
        text(36, H - 76, W - 72, 56, line, 22, accent if winners else "#cfe3d6", fit=16)
        if view.get("banner"):  # someone just got Bingo: a gold banner over the board
            grow = _pop(float(view.get("banner_pop", 1.0)))
            band = QRectF(W / 2 - 250 * grow, H / 2 - 62 * grow, 500 * grow, 124 * grow)
            p.setBrush(accent)
            p.setPen(QPen(QColor("#ffffff"), 4))
            p.drawRoundedRect(band, 28, 28)
            text(band.x(), band.y() + 8 * grow, band.width(), 64 * grow, "BINGO!", int(56 * grow), "#1c160a",
                 QFont.Weight.Black, Qt.AlignmentFlag.AlignHCenter)
            text(band.x(), band.y() + 66 * grow, band.width(), 44 * grow, view["banner"][:28], int(28 * grow),
                 "#1c160a", QFont.Weight.Black, Qt.AlignmentFlag.AlignHCenter)
    finally:
        p.end()
    return image


SAMPLE_VIEW = {"round": "sample", "count": 30, "size": 4, "called": [1, 7, 13, 22, 28, 40, 4], "winners": ["Fern"],
               "over": False, "win": "line"}


def board_view(now: float) -> dict[str, Any]:
    """What the scoreboard shows now. The pop and banner move in POP_STEP_S steps, so a call costs a handful of
    redraws and nothing is redrawn while the board is still."""
    with _LOCK:
        view = {"round": GAME["round"], "count": len(GAME["pool"]), "called": list(GAME["called"]),
                "winners": [w[1] for w in GAME["winners"]], "over": GAME["over"], "win": GAME["win"],
                "squares": {n: w for n, w in GAME["squares"].items() if n in GAME["called"][-SHOWN_BEFORE - 1:]}}
        since_call, since_win = now - GAME["called_at"], now - GAME["won_at"]
    if since_call < POP_S:
        view["pop"] = round(int(since_call / POP_STEP_S) * POP_STEP_S / POP_S, 3)
    if since_win < WON_S and view["winners"]:
        view["banner"] = view["winners"][-1]
        if since_win < POP_S:
            view["banner_pop"] = round(int(since_win / POP_STEP_S) * POP_STEP_S / POP_S, 3)
    return view


@register(KIND)
class CritterBingoSource(Source):
    label = "Critter Bingo"
    defaults = {"size": "4", "win": "line", "command": "bingo", "play_twitch": True, "play_youtube": True,
                "play_kick": True, "deck": "critters", "squares": "", "folder": "", "viewer_squares": True,
                "blocked": "", "pool": 30, "call_s": 15, "again": False, "again_s": 60, "winners": 3, "prize": 500,
                "on_screen": showing.STAY, "sounds": True, "sound_level": 80, "say_chat": True, "chat_cards": True,
                "card_color": "#151c19e8", "accent_color": "#f5c842"}
    ranges = {"pool": (12, 80, 1, ""), "call_s": (5, 120, 1, "s"), "prize": (0, 10_000_000, 50, " points"),
              "winners": (1, 20, 1, ""), "again_s": (15, 3600, 5, "s"), "sound_level": (0, 200, 5, "%")}
    choices = {"size": SIZES, "win": WINS, "deck": DECKS, "on_screen": showing.OVERLAY}
    long_text = ("squares",)
    placeholders = {"blocked": "Words, split by commas"}  # (Petal 12-31) never a bare box
    labels = {"play_twitch": "Twitch", "play_youtube": "YouTube", "play_kick": "Kick", "command": "Chat Command",
              "deck": "On the Cards", "squares": "Your Squares", "folder": "Square Pictures",
              "chat_cards": "Cards in Chat", "viewer_squares": "Viewers Can Add Squares", "blocked": "Blocked Words",
              "size": "Card Size", "win": "Way to Win", "pool": "Critters per Game", "call_s": "A Call Every",
              "prize": "First Prize", "winners": "Winners per Game", "again": "Restart on Its Own",
              "again_s": "Break Between Games", "on_screen": showing.LABEL, "say_chat": "The Game", "sounds": "Sounds",
              "sound_level": "Sound Level", "card_color": "Card Color", "accent_color": "Accent Color"}
    cards = (("Quick Start", ("size", "win", "command", "on_screen", "play_twitch", "play_youtube", "play_kick")),
             ("Squares", ("deck", "squares", "folder", "viewer_squares", "blocked")),
             ("The Game", ("pool", "call_s", "again", "again_s", "winners", "prize")),
             ("Sound and Chat", ("sounds", "sound_level", "say_chat", "chat_cards")))
    # (Petal's card style for every game, GAMES-SPEC.md, user 2026-12-27 "looks better") short steps of cards: Quick
    # Start is the card's size, the way to win, the command and where chat plays; Squares has what's on the cards as
    # three cards and your own squares as tiles; then The Game and Sound and Chat. The colors fall into Pick a Look
    # by themselves (plugin_steps.plan). Critter Bingo keeps no counts between games, so it has no Leaderboard step.
    step_tabs = {"Quick Start": "Start", "Squares": "Squares", "The Game": "Game", "Sound and Chat": "Sound",
                 "Pick a Look": "Look"}
    steps = cards
    step_bars = {"play_twitch": "Chat Plays", "deck": "On the Cards", "squares": "Your Squares",
                 "viewer_squares": "Viewers' Squares", "pool": "Game", "winners": "Prizes", "sounds": "Sound",
                 "say_chat": "Chat Lines"}
    pick_pills = ("size",)
    number_only = ("pool", "call_s", "again_s", "winners", "prize")
    place_cards = ("play_twitch", "play_youtube", "play_kick")
    pick_cards = {"deck": {"critters": ("paw", "Village critters"), "own": ("pencil", "Only yours"),
                           "mixed": ("copy", "Mixed together")}}
    word_tiles = {"squares": {"across": 3, "most": SQUARES_MOST, "length": SQUARE_LONGEST, "edit": "Words",
                              "pictures": "folder", "home": lambda: str(pictures_home())}}
    # rows that only matter once their switch or pick is on stay away till then
    shows_when = {"again_s": ("again", (True,)), "blocked": ("viewer_squares", (True,)),
                  "squares": ("deck", ("own", "mixed"))}
    # what it keeps is the viewers' squares you OKed: Back Up, Restore and Clear Data in the foot (no table to show)
    leaderboard = community.Leaderboard("Squares", (), None, files=(VIEWERS_FILE,))
    sleeps = True
    keeps_picture = True
    sharp = True
    own_sprig = (W, H)
    own_sprig_corner = "top_right"
    own_sprig_height = 0.3
    channel_order = painted.Frame.channel_order

    @classmethod
    def sample(cls, settings: dict[str, Any], detail: float = 1.0, simulation: str | None = None):
        view = {**SAMPLE_VIEW, "banner": SAMPLE_VIEW["winners"][-1]} if simulation else SAMPLE_VIEW
        return paint_board(view, {**cls.defaults, **settings}, detail)

    @classmethod
    def simulations(cls, settings: dict[str, Any]) -> list[tuple[str, str, str]]:
        return [("twitch:bingo", "A Game With a Winner", "twitch")]

    def simulate(self, simulation: str) -> bool:
        """A made-up game with a winner on this sprig for a few seconds: no game starts or stops, no card is dealt and
        nothing is said in chat (it used to start a real one, which chat was told of)."""
        if simulation != "twitch:bingo" or showing.chat_only(self.settings):
            return False
        self._trial.show(SAMPLE_VIEW, WON_S + 2.0)
        if self.settings.get("sounds", True) and "bingo" in _SOUNDS:
            self._playing.append([_SOUNDS["bingo"] * (_n(self.settings, "sound_level", 80, 0, 200) / 100), 0])
        return True

    def __init__(self, source_id: str, settings: dict[str, Any]):
        super().__init__(source_id, settings)
        self._frame = painted.Frame()
        self._card = painted.Aside(self._frame)
        self._trial = community.Trial()  # a Preview's made-up game (simulate)
        self.status = "no game yet"
        self._heard = CUES[-1][0] if CUES else 0  # a moment from before this leaf came isn't played
        self._playing: list[list] = []  # [sound, at] playing now (mixer thread)
        self._quiet: np.ndarray | None = None
        self._remember()

    def _remember(self) -> None:
        if "viewer_squares" in self.settings:  # ("ask" or "off" before version 76: the switch reads a yes or no)
            self.settings["viewer_squares"] = viewers_add(self.settings)
        _SETTINGS.clear()
        _SETTINGS.update({**self.defaults, **self.settings})
        if _SETTINGS.get("sounds", True) and not showing.chat_only(_SETTINGS):
            sounds()  # tiny: made here once, never on the mixer thread

    @property
    def size(self) -> tuple[int, int]:
        return W, H

    def update(self, settings: dict[str, Any]) -> None:
        super().update(settings)
        self._remember()
        self._card.forget()

    def wake(self) -> None:
        self._remember()

    def sleep(self) -> None:
        self._frame.release()

    def read_block(self, count: int) -> np.ndarray:
        """Its sounds (mixer thread): each new moment once. Silence is one block kept and handed back."""
        if CUES and CUES[-1][0] != self._heard:
            made = _SOUNDS if self.settings.get("sounds", True) and not showing.chat_only(self.settings) else {}
            level = _n(self.settings, "sound_level", 80, 0, 200) / 100
            for seq, name in CUES:
                if seq > self._heard and name in made:
                    self._playing.append([made[name] * level, 0])
            self._heard = CUES[-1][0]
        if not self._playing:
            if self._quiet is None or len(self._quiet) != count:
                self._quiet = np.zeros((count, 2), dtype=np.float32)
            return self._quiet
        block = np.zeros((count, 2), dtype=np.float32)
        for playing in self._playing:
            sound, at = playing
            part = sound[at:at + count]
            block[:len(part)] += part[:, None]  # mono into both sides
            playing[1] = at + count
        self._playing = [p for p in self._playing if p[1] < len(p[0])][-4:]
        return block

    def video_frame(self) -> np.ndarray | None:
        if showing.chat_only(self.settings):  # (tick keeps the game going)
            return showing.nothing(self, W, H)
        now = time.monotonic()
        _SEEN[0] = now
        view = self._trial.now() or board_view(now)
        if self._trial.what is not None:
            since = now - self._trial.start
            view = {**view, "win": GAME["win"] if self.settings.get("win") == "mix" else self.settings.get("win", "line")}
            if since < WON_S:
                view["banner"] = view["winners"][-1]
                if since < POP_S:
                    view["banner_pop"] = round(int(since / POP_STEP_S) * POP_STEP_S / POP_S, 3)
        self.status = "no game yet" if not view["round"] else "game over" if view["over"] else "playing"
        key = (view["round"], len(view["called"]), tuple(view["winners"]), view["over"], view["win"],
               view.get("pop"), view.get("banner"), view.get("banner_pop"), self.settings.get("card_color"),
               self.settings.get("accent_color"), self.detail)
        return self._card.picture(key, paint_board, view, dict(self.settings), self.detail)


def _need(api) -> None:
    if not any(s.kind == KIND for s in api.col.sources):
        raise ApiError("not_found", "Add Critter Bingo first (+ → Plugins → Critter Bingo).")


def _start(api, data):
    _need(api)
    why = start()
    if why:
        raise ApiError("not_ready", why)
    return {"round": GAME["round"]}


def _call(api, data):
    _need(api)
    num = call({**CritterBingoSource.defaults, **_SETTINGS}, time.monotonic())
    return {"called": num}


def _stop(api, data):
    _need(api)
    end(time.monotonic(), "stopped")
    return {}


def _get(api, data):
    return extension_view(time.monotonic(), time.time()) or {"round": None}


def _mark(api, data):
    _need(api)
    why = mark(str((data or {}).get("name", "")))
    if why:
        raise ApiError("not_ready", why)
    return {"called": GAME["called"][-1]}


ACTIONS = {"bingo.start": ("Start a game of Critter Bingo.", _start, "Start Game"),
           "bingo.call": ("Call the next critter now.", _call, "Call the Next Critter"),
           "bingo.stop": ("End the game of Critter Bingo.", _stop, "End Game")}
# each written out, so the app can tell which plugin brings an action before it's added
register_action("bingo.start", ACTIONS["bingo.start"][0], {}, _start)
register_action("bingo.call", ACTIONS["bingo.call"][0], {}, _call)
register_action("bingo.stop", ACTIONS["bingo.stop"][0], {}, _stop)
register_action("bingo.get", "The game of Critter Bingo now.", {}, _get)
register_action("bingo.mark", "Tick one of Your Squares off: it happened on stream.",
                {"name": "the square: its number on your list (1, 2 ...), its words, or a part of them"}, _mark)

HOTKEYS = {f"bingo:{do.split('.', 1)[1]}": (f"Critter Bingo: {label.lower()}", fn)
           for do, (_about, fn, label) in ACTIONS.items()}


def _hotkeys(collection):
    if not any(s.kind == KIND for s in collection.sources):
        return []
    squares = squares_of(_SETTINGS) if deck_of(_SETTINGS) != "critters" else []
    return [(hid, label) for hid, (label, _fn) in HOTKEYS.items()] + \
        [(f"bingo:mark:{i + 1}", f"Critter Bingo: tick {words}") for i, words in enumerate(squares)]


def _run_hotkey(api, hid):
    if hid.startswith("bingo:mark:"):
        why = mark(hid.rpartition(":")[2])
        return why or None
    entry = HOTKEYS.get(hid)
    if entry is None:
        return None
    try:
        entry[1](api, {})
    except ApiError as exc:
        return exc.message
    return None


register_hotkeys(_hotkeys, _run_hotkey)


def _menu(api, source, add):
    """Right-click on the scoreboard: Start Game while none is on, else Call the Next Critter and End Game."""
    if source is None or source.kind != KIND:
        return
    playing = not GAME["over"]
    for do, (_about, fn, label) in ACTIONS.items():
        if (do == "bingo.start") == playing:
            continue

        def run(fn=fn):
            try:
                fn(api, {})
            except ApiError as exc:
                log.info("critter bingo: %s", exc.message)

        add(label, run)
    if playing:
        for num, words in GAME["squares"].items():
            if num not in GAME["called"]:
                add(f"Tick: {words}", lambda num=num: mark(str(num - OWN)))
    for i, row in enumerate(waiting_ideas()[:8], 1):
        add(f"OK Viewer's Square: {row.get('square', '')} ({row.get('name', '')})", lambda i=i: approve(str(i)))
        add(f"No to: {row.get('square', '')}", lambda i=i: refuse(str(i)))


register_item_menu(_menu)
