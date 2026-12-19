"""Word Bloom: a word game chat plays together on your stream, on Twitch, YouTube and Kick.

Add Word Bloom (+ → Plugins → Word Bloom): it gets a sprig of its own with the game card. Letters sit on the petals
of a flower; chat finds the words those letters spell by typing them (one word a line, any case). Each word has its
row of boxes: the first viewer to type it fills the row with their name and gets a Leaf (Chat Bot point) a letter;
the bloom word, every letter, gives double. One petal starts hidden and opens halfway. Reach the goal to pass the
level with a star, more found gives two, all of them three, and the stars skip levels ahead. After a find a viewer
waits a few seconds, so one fast typist can't take the whole board.

Restart On Its Own (on): the next level starts after a short pause, and a level that runs out of time starts again
with new letters. Off: the card waits for you (Next Level from its right-click, a hotkey, the Stream Deck or the
phone's deck). Only While Live (on): it plays while you're live (any place), and waits otherwise.

Boards: this month's (letters found, starts again on the 1st; chat hears the winner) and each viewer's best round
ever (their single highest score in one level, never added up, never reset). Twitch viewers see this month's board
in the SprigCast Twitch extension.

Chat: !bloom (the letters), !bloom mix (shuffle the petals), !bloom best (your best round and this month's rank);
moderators: !bloom next, !bloom again, !bloom start, !bloom stop.

Apps, the Stream Deck's Run action and the phone's deck: {"do": "wordbloom.get"}, wordbloom.next,
wordbloom.restart, wordbloom.startOver, wordbloom.shuffle, wordbloom.pause, wordbloom.resume. Hotkeys under
Tools → Hotkeys → Plugins.

Light: it reads the chat SprigCast already has once a second, only while the leaf is in your garden; the card is
painted only when something on it changes. The words are a small list shipped with it (SCOWL, see NOTICE.txt).

A SprigCast store plugin: add it from Tools → Plugin store.
"""

from __future__ import annotations

import logging
import json
import math
import threading
import time
import urllib.request
from typing import Any

import numpy as np

from sprigcast import community, word_bloom
from sprigcast.chat.feed import CHAT_READERS, FEED
from sprigcast.control.native import ApiError, register_action
from sprigcast.core import painted
from sprigcast.core.source import Source, register
from sprigcast.plugin_hooks import output_since, register_hotkeys, register_item_menu

log = logging.getLogger(__name__)

PLUGIN = {"id": "word_bloom", "name": "Word Bloom", "version": 2, "adds": "Source",
          "platforms": ("twitch", "youtube", "kick"),
          "works_with": "Chat on Twitch, YouTube and Kick",
          "about": "A word game chat plays together: find the words in the flower's letters, earn Leaves, "
                   "climb this month's board.",
          "new": "New: chat finds words in a flower of letters together, with Leaves, stars, a monthly board "
                 "and each viewer's best round."}

KIND = "word_bloom"
CHAT_READERS.add(KIND)
W, H = 1280, 720
PLACES = ("twitch", "youtube", "kick")
NAME_W = 130  # room beside a filled row for who found it
PLACE_COLORS = {"twitch": "#9146ff", "youtube": "#ff2d48", "kick": "#3ccf12"}
MIX_EVERY_S = 15.0
MODS = {"moderator", "broadcaster", "owner"}
LEVEL_WORDS = "Word Bloom level {level}: {letters} and one hidden petal. Type any word you can make!"
DONE_WORDS = "Level {level} {result}! {top}"
WINNER_WORDS = "{name} won Word Bloom for {month} with {leaves} letters found!"


class Book(word_bloom.Book):
    def __init__(self, path=None):
        super().__init__(path, community.load_json, community.save_json)
        game = globals().get("GAME")
        if game is not None:  # another Twitch account's board: its own place in the game and its own deck
            game.number, game.deck = self.level, self.deck


BOOK = community.board("word_bloom.json", Book(community.account_file("word_bloom.json")), Book.__init__)
GAME = word_bloom.Game()
GAME.number = BOOK.level
GAME.deck = BOOK.deck
_STATE: dict[str, Any] = {"held": False, "seen": None, "version": -1, "mixed": 0.0, "settings": {}}


def _blocked() -> set[str]:
    """The streamer's own blocked chat words never come up as a row or a bloom word."""
    try:
        from sprigcast.chat import word_filter

        return {w.rstrip("*") for w in word_filter.load()[0] if w.rstrip("*").isalpha()}
    except Exception:  # noqa: BLE001 (no settings yet)
        return set()


def _places(settings: dict[str, Any]) -> tuple[str, ...]:
    on = tuple(p for p in PLACES if settings.get(f"play_{p}", True))
    try:
        from sprigcast import chat_extras

        live = chat_extras.live_places()
    except Exception:  # noqa: BLE001
        live = None
    return on if live is None else tuple(p for p in on if p in live)


def _say(text: str, settings: dict[str, Any], places: tuple[str, ...] | None = None) -> None:
    if not text:
        return
    try:
        from sprigcast import chat_bot

        chat_bot.say(text, places if places is not None else _places(settings), what="word bloom")
    except Exception:  # noqa: BLE001
        log.debug("word bloom: nothing said", exc_info=True)


def _letters_line(level: word_bloom.Level) -> str:
    return " ".join(c.upper() for c in level.shown_letters() if c != "?")


def _start(now: float, settings: dict[str, Any], number: int | None = None) -> None:
    level = GAME.start(now, settings, number, _blocked())
    if level is None:
        log.info("word bloom: no words to play with")
        return
    BOOK.level = GAME.number
    BOOK.save()
    if settings.get("say_levels", True):
        _say(community.words(str(settings.get("level_words") or LEVEL_WORDS), level=level.number,
                             letters=_letters_line(level), words=len(level.rows)), settings)


def _finish(result: dict, settings: dict[str, Any], now: float) -> None:
    """A level ended: its scores onto the boards, Leaves already given, chat hears how it went."""
    _turn_month(settings)
    BOOK.add_round(result["scores"], result["number"], time.time())
    BOOK.level = GAME.number
    BOOK.save()
    _send_global(result, settings)
    if settings.get("say_levels", True):
        stars = result["stars"]
        said = (f"passed with {stars} star{'s' if stars != 1 else ''}" if stars else
                f"ran out of time ({result['found']} of {result['rows']} found)")
        top = ", ".join(f"{r['name']} {r['leaves']}" for r in result["top"][:3])
        _say(community.words(str(settings.get("done_words") or DONE_WORDS), level=result["number"], result=said,
                             top=f"Top: {top}." if top else "", word=result["root"].upper()), settings)


HIDE_EVERY_S = 6.0  # the board takes 10 calls a minute from one place, rounds included
GLOBAL_URL = "https://wordbloom.slothbloom.com/wordbloom"


def _global_post(path: str, body: dict) -> None:
    """One call to the global board on its own thread: no retries (the board asks for none), errors only logged."""
    def send() -> None:
        try:
            request = urllib.request.Request(f"{GLOBAL_URL}/{path}", data=json.dumps(body).encode(), method="POST",
                                             headers={"content-type": "application/json", "user-agent": "SprigCast"})
            with urllib.request.urlopen(request, timeout=10) as response:  # our own https address
                answer = json.loads(response.read() or b"{}")
            if not answer.get("ok"):
                log.info("word bloom: global board skipped the %s (%s)", path, answer.get("error", "no reason"))
        except Exception as exc:  # noqa: BLE001 (offline, 429, not deployed yet: the game goes on)
            log.info("word bloom: global board %s not sent (%s)", path, exc)

    threading.Thread(target=send, name="word-bloom-global", daemon=True).start()


def _channel() -> str:
    try:
        from sprigcast import chat_bot

        owners = chat_bot.owners()
    except Exception:  # noqa: BLE001
        return ""
    return next((owners[p] for p in ("twitch", "youtube", "kick") if owners.get(p)), "")


def _send_global(result: dict, settings: dict[str, Any]) -> None:
    if not settings.get("global_board", True):
        return
    body = word_bloom.global_round(result, _channel())
    if body is not None:
        _global_post("round", body)


def _turn_month(settings: dict[str, Any]) -> None:
    winner = BOOK.turn_month(community.month_of(time.time()), bool(settings.get("monthly_reset", True)))
    if winner and settings.get("say_winner", True):
        _say(community.words(str(settings.get("winner_words") or WINNER_WORDS), name=winner["name"],
                             leaves=winner["leaves"], month=community.month_name(winner["month"])), settings)


def _reward(key: str, name: str, leaves: int, settings: dict[str, Any]) -> None:
    if not settings.get("give_leaves", True):
        return
    try:
        from sprigcast import chat_bot

        chat_bot.reward(key, leaves, name, "Word Bloom")
    except Exception:  # noqa: BLE001
        log.debug("word bloom: no Leaves given", exc_info=True)


def command(text: str, name: str, key: str, platform: str, boss: bool, settings: dict[str, Any],
            now: float) -> str | None:
    """A !bloom line from chat: what it did ("letters", "mix", "best", "next", ...) or None (not ours)."""
    word = str(settings.get("command") or "bloom").strip().lstrip("!").lower() or "bloom"
    parts = text.strip().lower().split()
    if not parts or parts[0] != f"!{word}":
        return None
    sub = parts[1] if len(parts) > 1 else ""
    level = GAME.level
    if sub in ("mix", "shuffle"):
        if level is None or GAME.state != "playing" or now - _STATE["mixed"] < MIX_EVERY_S:
            return ""
        _STATE["mixed"] = now
        level.shuffle(GAME.rng)
        GAME.changed()
        return "mix"
    if sub == "best":
        best = BOOK.best.get(key)
        rank = BOOK.rank(key)
        row = BOOK.rows.get(key)
        if best is None and row is None:
            _say(f"@{name} you haven't found a word yet. Type one you see on the flower!", settings, (platform,))
        else:
            month = f" This month: {row['leaves']} letters, #{rank}." if row else ""
            _say(f"@{name} your best round: {best['best'] if best else 0} letters (level "
                 f"{best['level'] if best else '-'}).{month}", settings, (platform,))
        return "best"
    if sub in ("hide", "show"):
        if not settings.get("global_board", True):
            return sub
        if now - _STATE.get("hid", -60.0) < HIDE_EVERY_S:
            _say(f"@{name} try that again in a few seconds.", settings, (platform,))
            return sub
        _STATE["hid"] = now
        _global_post("hide", {"key": key, "hidden": sub == "hide"})
        _say(f"@{name} you're {'off' if sub == 'hide' else 'back on'} the global Word Bloom board.", settings,
             (platform,))
        return sub
    if boss and sub in ("next", "skip", "again", "restart", "start", "stop"):
        {"next": next_level, "skip": next_level, "again": restart_level, "restart": restart_level,
         "start": resume, "stop": pause}[sub](settings, now)
        return sub
    if level is not None and GAME.state == "playing":
        found = len(level.found)
        _say(f"Word Bloom level {level.number}: {_letters_line(level)}"
             f"{' + a hidden petal' if level.hidden >= 0 else ''}. {found} of {len(level.rows)} found.",
             settings, (platform,))
    return "letters"


def read_chat(settings: dict[str, Any], now: float) -> None:
    version = FEED.version
    if version == _STATE["version"]:
        return
    _STATE["version"], lines = FEED.snapshot()
    if _STATE["seen"] is None:  # what chat said before the game was added isn't a guess now
        _STATE["seen"] = max((line.at for line in lines), default=0.0)
        return
    newest = _STATE["seen"]
    for line in lines:
        if line.at <= _STATE["seen"]:
            continue
        newest = max(newest, line.at)
        message = line.message
        if message.notice or getattr(message, "ignored", "") or message.platform not in PLACES \
                or not settings.get(f"play_{message.platform}", True):
            continue
        key = f"{message.platform}:{message.user_id or str(message.user).lower()}"
        name = message.user or "Someone"
        if message.text.startswith("!"):
            command(message.text, name, key, message.platform, bool(MODS & set(message.badges)), settings, now)
            continue
        found = GAME.guess(word_bloom.guess_of(message.text), key, name, message.platform, now, settings)
        if found:
            _reward(key, name, found["leaves"], settings)
            if settings.get("say_finds", False):
                _say(f"{name} found {found['word'].upper()} +{found['leaves']}", settings, (message.platform,))
    _STATE["seen"] = newest


def _playing_allowed(settings: dict[str, Any]) -> bool:
    return not _STATE["held"] and (not settings.get("only_live", True) or output_since("stream") is not None)


def tick(settings: dict[str, Any], now: float) -> None:
    """Once a second on the window thread: start or wait, chat's guesses, the clock, the next level."""
    if not _playing_allowed(settings):
        if GAME.state != "stopped":
            GAME.stop()
        return
    if GAME.state == "stopped":
        _turn_month(settings)
        _start(now, settings, BOOK.level)
    read_chat(settings, now)
    before = GAME.state
    result = GAME.tick(now, settings)
    if result is not None:
        _finish(result, settings, now)
    elif before == "between" and GAME.state == "playing":
        BOOK.level = GAME.number
        BOOK.save()
        if settings.get("say_levels", True) and GAME.level is not None:
            _say(community.words(str(settings.get("level_words") or LEVEL_WORDS), level=GAME.level.number,
                                 letters=_letters_line(GAME.level), words=len(GAME.level.rows)), settings)


def look_now(api) -> None:
    settings = community.settings_of(api, KIND, WordBloomSource.defaults)
    if settings is None:
        if GAME.state != "stopped":
            GAME.stop()
        _STATE["seen"] = None
        return
    _STATE["settings"] = settings
    tick(settings, time.monotonic())


_TIMER = community.every(1000, look_now)


# The controls: right-click, hotkeys, the Stream Deck, the phone ------------------------------------------------

def next_level(settings: dict[str, Any], now: float) -> None:
    """End this level now (its finds count) and start the next one; between levels, start it now."""
    if GAME.state == "playing":
        result = GAME.end_level(now, settings)
        _finish(result, settings, now)
    if GAME.state in ("between", "waiting") or (GAME.state == "stopped" and _playing_allowed(settings)):
        _start(now, settings)


def restart_level(settings: dict[str, Any], now: float) -> None:
    """This level again with new letters (what was found so far still counts on the boards)."""
    level = GAME.level
    number = level.number if level is not None and GAME.state == "playing" else GAME.number
    if level is not None and GAME.state == "playing" and level.scores:
        BOOK.add_round(list(level.scores.values()), level.number, time.time())
    _start(now, settings, number)


def start_over(settings: dict[str, Any], now: float) -> None:
    _start(now, settings, 1)


def pause(settings: dict[str, Any], now: float) -> None:
    _STATE["held"] = True
    GAME.stop()


def resume(settings: dict[str, Any], now: float) -> None:
    _STATE["held"] = False
    if GAME.state == "stopped" and _playing_allowed(settings):
        _start(now, settings, BOOK.level)


def shuffle(settings: dict[str, Any], now: float) -> None:
    if GAME.level is not None and GAME.state == "playing":
        GAME.level.shuffle(GAME.rng)
        GAME.changed()


def _need(api) -> dict[str, Any]:
    settings = community.settings_of(api, KIND, WordBloomSource.defaults)
    if settings is None:
        raise ApiError("not_found", "Add Word Bloom first (+ → Plugins → Word Bloom).")
    return settings


def _answer() -> dict[str, Any]:
    level = GAME.level
    out: dict[str, Any] = {"state": "paused" if _STATE["held"] else GAME.state, "level": GAME.number,
                           "month": [{"name": r["name"], "leaves": r["leaves"]} for _k, r in BOOK.ranked()[:10]],
                           "best": [{"name": r["name"], "best": r["best"]} for _k, r in BOOK.best_ranked()[:10]]}
    if level is not None and GAME.state == "playing":
        out.update(level=level.number, letters="".join(level.shown_letters()).upper(), found=len(level.found),
                   words=len(level.rows), goal=level.goal(), earned=level.earned(),
                   secondsLeft=word_bloom.seconds_left(level, time.monotonic()))
    return out


def _act(fn):
    def run(api, data):
        settings = _need(api)
        fn(settings, time.monotonic())
        return _answer()
    return run


def _get(api, data):
    _need(api)
    return _answer()


ACTIONS = {
    "wordbloom.next": ("Word Bloom: next level now (this level's finds count).", next_level, "Next level"),
    "wordbloom.restart": ("Word Bloom: this level again with new letters.", restart_level, "Restart level"),
    "wordbloom.startOver": ("Word Bloom: start over at level 1.", start_over, "Start over at level 1"),
    "wordbloom.shuffle": ("Word Bloom: shuffle the petals.", shuffle, "Shuffle the petals"),
    "wordbloom.pause": ("Word Bloom: pause the game (the card waits).", pause, "Pause"),
    "wordbloom.resume": ("Word Bloom: carry on after a pause.", resume, "Carry on"),
}
register_action("wordbloom.get", "Word Bloom: the level on now, this month's board and the best rounds.", {}, _get)
# each written out, so the app can tell which plugin brings an action before it's added
register_action("wordbloom.next", ACTIONS["wordbloom.next"][0], {}, _act(next_level))
register_action("wordbloom.restart", ACTIONS["wordbloom.restart"][0], {}, _act(restart_level))
register_action("wordbloom.startOver", ACTIONS["wordbloom.startOver"][0], {}, _act(start_over))
register_action("wordbloom.shuffle", ACTIONS["wordbloom.shuffle"][0], {}, _act(shuffle))
register_action("wordbloom.pause", ACTIONS["wordbloom.pause"][0], {}, _act(pause))
register_action("wordbloom.resume", ACTIONS["wordbloom.resume"][0], {}, _act(resume))

HOTKEYS = {f"wordbloom:{do.split('.', 1)[1]}": (f"Word Bloom: {label.lower()}", _act(fn))
           for do, (_about, fn, label) in ACTIONS.items()}


def _hotkeys(collection):
    if not any(s.kind == KIND for s in collection.sources):
        return []
    return [(hid, label) for hid, (label, _fn) in HOTKEYS.items()]


def _run_hotkey(api, hid):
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
    if source is None or source.kind != KIND:
        return
    for do, (_about, fn, label) in ACTIONS.items():
        if do == "wordbloom.resume" and not _STATE["held"] or do == "wordbloom.pause" and _STATE["held"]:
            continue
        add(label, lambda fn=fn: _act(fn)(api, {}))


register_item_menu(_menu)


# The card ------------------------------------------------------------------------------------------------------

def view(now: float) -> dict[str, Any]:
    """What the card shows now, as plain values (painted on the pictures lane)."""
    level = GAME.level
    out: dict[str, Any] = {"state": "paused" if _STATE["held"] else GAME.state, "number": GAME.number,
                           "lines": [w for _k, w in GAME.lines[-2:]], "result": None}
    if level is not None:
        out.update(level=level.number, letters=level.shown_letters(), hidden=level.hidden,
                   rows=[(w, (level.found.get(w) or {}).get("name", ""), (level.found.get(w) or {}).get("platform", ""),
                          w in level.found, len(w) == len(level.root)) for w in level.rows],
                   earned=level.earned(), total=level.total(), goal=level.goal(), found=len(level.found),
                   left=word_bloom.clock(word_bloom.seconds_left(level, now)),
                   top=[(r["name"], r["leaves"], r.get("platform", "")) for r in level.ranked()[:3]])
    if GAME.result is not None and GAME.state in ("between", "waiting"):
        result = GAME.result
        wait = None if GAME.next_at is None else max(0, int(GAME.next_at - now + 0.999))
        out["result"] = {"number": result["number"], "stars": result["stars"], "found": result["found"],
                         "rows": result["rows"], "root": result["root"].upper(), "next": GAME.number,
                         "wait": wait, "top": [(r["name"], r["leaves"], r.get("platform", "")) for r in result["top"][:3]]}
    return out


def _key(v: dict[str, Any]) -> tuple:
    return tuple(sorted((k, repr(x)) for k, x in v.items()))


def paint(v: dict[str, Any], settings: dict[str, Any], detail: float = 1.0):
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QBrush, QColor, QFont, QPainterPath, QPen

    from sprigcast.core.style import qcolor

    image, p = painted.canvas(W, H, detail)
    text_color = qcolor(str(settings.get("text_color") or "#f2f7f3"))
    accent = qcolor(str(settings.get("accent_color") or "#8fd16a"))
    gold = QColor("#f2b84b")
    petal = qcolor(str(settings.get("petal_color") or "#f5c6d6"))
    box_dark = QColor("#24312b")
    family = str(settings.get("font") or "") or "Nunito"

    def font(size: float, weight=QFont.Weight.Bold) -> QFont:
        f = QFont(family)
        f.setPixelSize(max(1, round(size)))
        f.setWeight(weight)
        return f

    def text(rect: QRectF, words: str, size: float, color: QColor, align=Qt.AlignmentFlag.AlignLeft,
             weight=QFont.Weight.Bold) -> None:
        p.setFont(font(size, weight))
        p.setPen(color)
        p.drawText(rect, int(align | Qt.AlignmentFlag.AlignVCenter), words)

    def fitted(words: str, size: float, room: float, weight=QFont.Weight.Bold) -> float:
        from PySide6.QtGui import QFontMetricsF

        while size > 10 and QFontMetricsF(font(size, weight)).horizontalAdvance(words) > room:
            size -= 1
        return size

    card = QPainterPath()
    card.addRoundedRect(QRectF(4, 4, W - 8, H - 8), 44, 44)
    p.fillPath(card, qcolor(str(settings.get("card_color") or "#151c19e8")))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(QColor(143, 209, 106, 70), 3))
    p.drawPath(card)

    title = str(settings.get("title") or "Word Bloom")
    from PySide6.QtGui import QFontMetricsF

    size = fitted(title, 52, 440, QFont.Weight.Black)
    text(QRectF(48, 30, 460, 70), title, size, accent, weight=QFont.Weight.Black)
    if v.get("level"):
        after = 48 + QFontMetricsF(font(size, QFont.Weight.Black)).horizontalAdvance(title) + 22
        text(QRectF(after, 40, 200, 60), f"Level {v['level']}", 30,
             QColor(text_color.red(), text_color.green(), text_color.blue(), 200), weight=QFont.Weight.DemiBold)
    if v.get("rows") is not None:
        right = f"{v['found']} of {len(v['rows'])} found" + (f" · {v['left']} left" if v.get("left") else "")
        text(QRectF(640, 36, W - 640 - 48, 60), right, 28, text_color, Qt.AlignmentFlag.AlignRight)

        # the goal bar: the share of Leaves found, a mark at the goal
        bar = QRectF(48, 112, W - 96, 16)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255, 30))
        p.drawRoundedRect(bar, 8, 8)
        share = min(1.0, v["earned"] / max(1, v["total"]))
        if share > 0:
            p.setBrush(accent if v["earned"] < v["goal"] else gold)
            p.drawRoundedRect(QRectF(bar.x(), bar.y(), max(16, bar.width() * share), bar.height()), 8, 8)
        mark = bar.x() + bar.width() * v["goal"] / max(1, v["total"])
        p.setBrush(gold)
        p.drawEllipse(QPointF(mark, bar.center().y()), 13, 13)
        text(QRectF(mark - 13, bar.center().y() - 13, 26, 26), "★", 17, QColor("#1b1b12"), Qt.AlignmentFlag.AlignCenter)

        _paint_rows(p, v["rows"], QRectF(48, 156, 700, 470), text, fitted, accent, gold, box_dark, text_color)
        _paint_flower(p, v, QPointF(1016, 478), text, petal, gold, box_dark, accent)

        # this round's top finders, above the flower
        for i, (name, leaves, place) in enumerate(v.get("top") or []):
            y = 150 + i * 36
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(PLACE_COLORS.get(place, "#8fd16a")))
            p.drawRoundedRect(QRectF(800, y + 13, 12, 12), 3, 3)
            text(QRectF(822, y, 300, 34), f"{i + 1}. {name}", fitted(f"{i + 1}. {name}", 24, 300), text_color)
            text(QRectF(1120, y, 112, 34), f"{leaves}", 24, accent, Qt.AlignmentFlag.AlignRight)

    hint = (v.get("lines") or [""])[-1] if v.get("state") == "playing" and v.get("lines") else ""
    bottom = hint if hint and " found " in hint else str(settings.get("hint") or "Type any word you see in chat")
    text(QRectF(48, H - 84, 700, 50), bottom, fitted(bottom, 28, 700), QColor(text_color.red(),
         text_color.green(), text_color.blue(), 220), weight=QFont.Weight.DemiBold)

    if v.get("result") is not None or v.get("state") in ("paused", "stopped"):
        _paint_result(p, v, text, fitted, accent, gold, text_color)
    p.end()
    return image


def _paint_rows(p, rows, area, text, fitted, accent, gold, box_dark, text_color) -> None:
    """The word rows in columns, short words first: filled ones show the word and who found it."""
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QFont, QPen

    if not rows:
        return
    best = None
    for columns in (1, 2, 3):  # the most columns that give the biggest boxes (a name beside each filled row)
        per = math.ceil(len(rows) / columns)
        groups = [g for g in (rows[i * per:(i + 1) * per] for i in range(columns)) if g]
        letters = sum(max(len(w) for w, *_ in g) for g in groups)
        tall = (area.height() - (per - 1) * 10) / per
        wide = (area.width() - 20 * (len(groups) - 1) - NAME_W * len(groups)) / letters - 6
        size = min(56.0, tall, wide)
        if best is None or size > best[0] + 0.5:
            best = (size, groups)
    size, groups = best
    widths = [max(len(w) for w, *_ in g) * (size + 6) + NAME_W for g in groups]
    x = area.x()
    for group, width in zip(groups, widths):
        for i, (word, name, place, found, bloom) in enumerate(group):
            y = area.y() + i * (size + 10)
            for j, letter in enumerate(word):
                box = QRectF(x + j * (size + 6), y, size, size)
                p.setPen(QPen(gold if bloom else (accent if found else QColor(255, 255, 255, 30)), 2.5))
                p.setBrush(QColor("#2f6b3a") if found else box_dark)
                p.drawRoundedRect(box, size * 0.2, size * 0.2)
                if found:
                    text(box, letter.upper(), size * 0.6, QColor("#f2f7f3"), Qt.AlignmentFlag.AlignCenter,
                         weight=QFont.Weight.Black)
            after = x + len(word) * (size + 6) + 4
            if found and name:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(PLACE_COLORS.get(place, "#8fd16a")))
                p.drawRoundedRect(QRectF(after, y + size / 2 - 6, 12, 12), 3, 3)
                label = f"{name} +{len(word) * (2 if bloom else 1)}"
                room = width - (after - x) - 18
                text(QRectF(after + 18, y, room, size), label, fitted(label, min(22, size * 0.45), room),
                     QColor(text_color.red(), text_color.green(), text_color.blue(), 220))
            elif bloom:
                text(QRectF(after + 4, y, 80, size), "★ ×2", min(22, size * 0.45), gold)
        x += width + 20


def _paint_flower(p, v, centre, text, petal, gold, box_dark, accent) -> None:
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QPen

    letters = v.get("letters") or []
    count = max(1, len(letters))
    ring = 160 if count <= 6 else 172
    radius = 64 if count <= 6 else 56
    for i, letter in enumerate(letters):
        angle = -math.pi / 2 + i * 2 * math.pi / count
        at = QPointF(centre.x() + ring * math.cos(angle), centre.y() + ring * math.sin(angle))
        rect = QRectF(at.x() - radius, at.y() - radius, radius * 2, radius * 2)
        if letter == "?":
            p.setPen(QPen(accent, 3, Qt.PenStyle.DashLine))
            p.setBrush(box_dark)
            p.drawEllipse(rect)
            text(rect, "?", radius * 0.95, accent, Qt.AlignmentFlag.AlignCenter)
            continue
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, 60))
        p.drawEllipse(rect.translated(0, 6))
        p.setBrush(petal)
        p.drawEllipse(rect)
        text(rect, letter.upper(), radius * 1.0, QColor("#3a1622"), Qt.AlignmentFlag.AlignCenter)
    core = QRectF(centre.x() - 74, centre.y() - 74, 148, 148)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(gold)
    p.drawEllipse(core)
    text(QRectF(core.x(), core.y() + 22, core.width(), 34), "Goal", 24, QColor("#2b2108"), Qt.AlignmentFlag.AlignCenter)
    text(QRectF(core.x(), core.y() + 54, core.width(), 40), f"{v.get('earned', 0)}/{v.get('goal', 0)}", 32,
         QColor("#2b2108"), Qt.AlignmentFlag.AlignCenter)
    text(QRectF(core.x(), core.y() + 92, core.width(), 30), "letters", 20, QColor("#2b2108"),
         Qt.AlignmentFlag.AlignCenter)


def _paint_result(p, v, text, fitted, accent, gold, text_color) -> None:
    """Between levels (or paused): a panel over the board with how the level went and what's next."""
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QPainterPath, QPen

    panel = QRectF(240, 170, W - 480, 400)
    path = QPainterPath()
    path.addRoundedRect(panel, 36, 36)
    p.fillPath(path, QColor(16, 22, 19, 244))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(gold, 3))
    p.drawPath(path)
    result = v.get("result")
    if result is None:
        paused = v.get("state") == "paused"
        text(QRectF(panel.x(), panel.y() + 110, panel.width(), 70), "Paused" if paused else "Word Bloom", 52, gold,
             Qt.AlignmentFlag.AlignCenter)
        after = f"Level {v.get('number', 1)} is next" if paused else \
            f"Level {v.get('number', 1)} starts when you go live"
        text(QRectF(panel.x(), panel.y() + 200, panel.width(), 50), after, 30, text_color, Qt.AlignmentFlag.AlignCenter)
        return
    stars = result["stars"]
    head = f"Level {result['number']} passed!" if stars else "Time's up!"
    text(QRectF(panel.x(), panel.y() + 24, panel.width(), 70), head, 50, gold if stars else accent,
         Qt.AlignmentFlag.AlignCenter)
    text(QRectF(panel.x(), panel.y() + 96, panel.width(), 60), "★" * stars + "☆" * (3 - stars), 52, gold,
         Qt.AlignmentFlag.AlignCenter)
    found = f"{result['found']} of {result['rows']} found · the bloom word was {result['root']}"
    text(QRectF(panel.x() + 20, panel.y() + 160, panel.width() - 40, 44), found, fitted(found, 26, panel.width() - 40),
         text_color, Qt.AlignmentFlag.AlignCenter)
    for i, (name, leaves, _place) in enumerate(result["top"]):
        line = f"{i + 1}. {name}  {leaves}"
        text(QRectF(panel.x(), panel.y() + 212 + i * 38, panel.width(), 36), line, 26, accent,
             Qt.AlignmentFlag.AlignCenter)
    after = (f"Level {result['next']} in {word_bloom.clock(result['wait'])}" if result.get("wait") is not None
             else f"Level {result['next']} starts when the streamer says")
    text(QRectF(panel.x(), panel.y() + panel.height() - 64, panel.width(), 44), after, 28, text_color,
         Qt.AlignmentFlag.AlignCenter)


def sample_view() -> dict[str, Any]:
    """A level part found, with stand-in viewers (the Preview)."""
    rows = [("flow", "Moplet", "twitch", True, False), ("fowl", "Budling", "kick", True, False),
            ("lore", "", "", False, False), ("role", "Hootlet", "youtube", True, False),
            ("wolf", "", "", False, False), ("lower", "Fernbeetle", "twitch", True, False),
            ("rowel", "", "", False, False), ("flower", "", "", False, True)]
    return {"state": "playing", "number": 7, "level": 7, "letters": list("rlo?ef"), "hidden": 3, "rows": rows,
            "earned": 21, "total": 45, "goal": 27, "found": 4, "left": "1:24", "lines": ["Fernbeetle found LOWER +5"],
            "top": [("Fernbeetle", 9, "twitch"), ("Moplet", 4, "twitch"), ("Budling", 4, "kick")], "result": None}


@register(KIND)
class WordBloomSource(Source):
    label = "Word Bloom"
    defaults = {"command": "bloom", "level_s": word_bloom.LEVEL_S_DEFAULT, "find_wait_s": word_bloom.WAIT_DEFAULT,
                "auto_restart": True, "next_s": word_bloom.NEXT_S_DEFAULT, "stars_skip": True, "only_live": True,
                "play_twitch": True, "play_youtube": True, "play_kick": True, "give_leaves": True,
                "global_board": True, "monthly_reset": True, "say_levels": True, "say_finds": False, "say_winner": True,
                "level_words": LEVEL_WORDS, "done_words": DONE_WORDS, "winner_words": WINNER_WORDS,
                "title": "Word Bloom", "hint": "Type any word you see in chat",
                "text_color": "#f2f7f3", "card_color": "#151c19e8", "accent_color": "#8fd16a",
                "petal_color": "#f5c6d6", "font": ""}
    ranges = {"level_s": (0, 1800, 15, "s"), "find_wait_s": (0, 120, 1, "s"), "next_s": (3, 300, 1, "s")}
    labels = {"command": "Chat Command", "level_s": "Level Time", "find_wait_s": "Wait After a Find",
              "auto_restart": "Restart On Its Own", "next_s": "Pause Between Levels", "stars_skip": "Stars Skip Levels",
              "only_live": "Only While Live", "play_twitch": "Twitch", "play_youtube": "YouTube", "play_kick": "Kick",
              "give_leaves": "Give Leaves (Chat Bot Points)", "monthly_reset": "Reset Board Each Month",
              "global_board": "Send Best Rounds to the Global Board",
              "say_levels": "Say Each Level", "say_finds": "Say Each Find", "say_winner": "Say the Month's Winner",
              "level_words": "Level Words", "done_words": "Done Words", "winner_words": "Winner Words",
              "title": "Title", "hint": "Bottom Line", "petal_color": "Petal Color"}
    shows_when = {"next_s": ("auto_restart", (True,)), "level_words": ("say_levels", (True,)),
                  "done_words": ("say_levels", (True,)), "winner_words": ("say_winner", (True,))}
    cards = (
        ("Game", ("level_s", "find_wait_s", "auto_restart", "next_s", "stars_skip", "only_live")),
        ("Chat", ("play_twitch", "play_youtube", "play_kick", "command", "give_leaves", "say_levels", "level_words",
                  "done_words", "say_finds")),
        ("Board", ("global_board", "monthly_reset", "say_winner", "winner_words")),
        ("Card", ("title", "hint", "accent_color", "petal_color", "text_color", "card_color", "font")),
    )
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
        shown = view(time.monotonic()) if GAME.level is not None or _STATE["held"] else sample_waiting()
        key = (_key(shown), repr(sorted(settings.items())), self.detail)
        return self._card.picture(key, paint, shown, settings, self.detail)


def sample_waiting() -> dict[str, Any]:
    """Before the first level (not live yet, with Only While Live): the card says it waits."""
    return {"state": "stopped", "number": GAME.number, "lines": [], "result": None}
