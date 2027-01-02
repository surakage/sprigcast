"""Word Bloom: a word game chat plays together on your stream, on Twitch, YouTube and Kick.

Add Word Bloom (+ → Plugins → Word Bloom): it gets a sprig of its own with the game card. Letters sit on the petals
of a flower; chat finds the words those letters spell by typing them (one word a line, any case). Each word has its
row of boxes: the first viewer to type it fills the row with their name and gets a Leaf (Chat Bot point) a letter;
the bloom word, every letter, gives double. One petal starts hidden and opens halfway (two on
blooms of 7 and 8 petals); one row is the golden word (triple); the last 20 seconds give double. Reach the goal to pass the
level with a star, more found gives two, all of them three, and the stars skip levels ahead. After a find a viewer
waits a few seconds, so one fast typist can't take the whole board.

Daily Bloom (on): the first level of each day (UTC) is the day's Daily Bloom, the same letters on every stream that
uses Word Bloom, so the global board's day board compares like with like. Passed or not, the game then goes on at
the level it was on.

Next Level on Its Own (on): the next level starts after a short pause, and a level that runs out of time starts again
with new letters. Off: the card waits for you (Next Level from its right-click, a hotkey, the Stream Deck or the
phone's deck). Only While Live (on): it plays while you're live (any place), and waits otherwise.

Boards: this month's (letters found, starts again on the 1st; chat hears the winner) and each viewer's best round
ever (their single highest score in one level, never added up, never reset). Twitch viewers see this month's board
in the SprigCast Twitch extension.

Chat: !bloom (the letters), !bloom mix (shuffle the petals), !bloom hint (a letter for points), !bloom best (your best round and this month's rank);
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
import random
import threading
import time
import urllib.request
from functools import partial
from typing import Any

import numpy as np

from sprigcast import community, stream_games as sg, word_bloom, word_bloom_sound
from sprigcast.chat.feed import CHAT_READERS, FEED
from sprigcast.control.native import ApiError, register_action
from sprigcast.core import moments, painted, showing
from sprigcast.core.lang import tr
from sprigcast.core.source import Source, register
from sprigcast.plugin_hooks import live_for_viewers, register_hotkeys, register_item_menu
from sprigcast.word_bloom_words import card_words

log = logging.getLogger(__name__)

PLUGIN = {"id": "word_bloom", "name": "Word Bloom", "version": 90, "adds": "Source",
          "platforms": ("twitch", "youtube", "kick", "tiktok"),
          "works_with": "Chat on Twitch, YouTube, Kick and TikTok (through TikFinity)",
          "needs": ("The Chat Bot with Points on, for Leaves and hints (optional)",
                    "The SprigCast Twitch extension, for viewers to play from the panel (optional)",
                    "The internet, for the Global Board (optional)"),
          "about": "A word game chat plays together: find the words in the flower's letters, earn Leaves, "
                   "climb this month's board.",
          "new": "The public Global Board is off until you turn it on, and its setting says what is sent. "
                 "TikTok chat can play too, through TikFinity. Before: the board was on from the start."}

KIND = "word_bloom"
CHAT_READERS.add(KIND)
W, H = 1280, 720
TALL_W, TALL_H = 1000, 1150  # a vertical canvas's own card (tall_twin): the flower above the words, nearly its width
TALL_FLOWER = 1.2  # the tall card's flower, this much bigger than the wide card's
TALL_SHARE = 1.065  # the tall card starts this share of the canvas's short side tall (about 1000 px wide on 1080x1920)
PLACES = ("twitch", "youtube", "kick", "tiktok")
# exactly what _send_global sends and what the board shows, under its switch
SHARE_NOTE = ("Each English round with 3 or more players sends your channel, the level and letters, and each player's name, "
              "account ID and words. Anyone can see the names and best scores online.")
HINT_LINE = "Type any word you see in chat"  # the bottom line until the streamer types their own
NAME_W = 130  # room beside a filled row for who found it
PLACE_COLORS = {"twitch": "#9146ff", "youtube": "#ff2d48", "kick": "#3ccf12", "tiktok": "#25f4ee"}
MIX_EVERY_S = 15.0
FRESH_S, FRESH_STEP_S = 0.9, 0.15  # a word just found pops on the card this long, redrawn at these steps
TIP_S, TIP_EVERY_S = 7.0, 90.0  # the new-viewer tip shows this long, no more often than this
GREETED_MOST = 4000
# Ready-made looks: (name, petal, accent, card, words). "own" uses the Card colours below it.
OLD_CARD = "#151c19" + "e8"  # the card was a little see-through until v80: the scene behind showed through
THEMES = {"cherry": ("Cherry Blossom", "#f5c6d6", "#8fd16a", "#151c19", "#f2f7f3"),
          "sunflower": ("Sunflower", "#ffd45c", "#9ccc54", "#1c1a10", "#fbf6e6"),
          "night": ("Night Garden", "#b9a6f5", "#6fd3c8", "#10121f", "#eef0fb"),
          "meadow": ("Spring Meadow", "#fdfdf6", "#7fcf8a", "#12201a", "#f2f7f3")}
MUSIC_PICKS = [("rotate", "Rotate All"), *((str(i), t[0]) for i, t in enumerate(word_bloom_sound.TRACKS))]
MUSIC_FADE_S = 1.5  # the lofi loop fades in and out over about this long
PRACTICE = "#d3dbd7"  # a practice round's tag: plain, so nobody takes it for a real round
DAILY = "#ffb38a"  # the Daily Bloom's tag (not gold: the boss level; not blue: a hint)
HINT = "#6ec5ff"  # a bought hint: its letters, and the edge of the word while it's one viewer's alone
MISSED_TILE = "#cfa9dc"  # the cream tile in this light is a missed word's tile
MISSED = "#c8a0d6"  # a word nobody found, shown when time runs out (not green: that is a find)
REVEAL_S, REVEAL_FILL_S = 5.0, 1.6  # time's up: the missed words fill in over this long and show before the result
WOBBLE_S, BURST_S = 0.6, 1.5  # a near miss shakes the flower this long; a passed level's stars fly in this long
TIPS_SHARE = 0.25  # in the last quarter of a level, each word still hidden shows its first letter
MODS = {"moderator", "broadcaster", "owner"}
LEVEL_WORDS = "Word Bloom level {level}: {letters} and {hidden}. Type any word you can make!"
OLD_LEVEL_WORDS = "Word Bloom level {level}: {letters} and one hidden petal. Type any word you can make!"
DONE_WORDS = "Level {level} {result}! {top}"
WINNER_WORDS = "{name} won Word Bloom for {month} with {leaves} Leaves!"
OLD_WINNER_WORDS = "{name} won Word Bloom for {month} with {leaves} letters found!"
FINDS_A_LINE = 6  # finds said in one chat line (the rest of a busy second go unsaid; the card shows them all)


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
VERDICTS = sg.Verdicts(6.0)  # every wrong word is a guess: a little longer between lines
_STATE: dict[str, Any] = {"held": False, "seen": None, "version": -1, "mixed": 0.0, "settings": {},
                          "tip_at": -999.0, "greeted": set()}


def _blocked() -> set[str]:
    """The streamer's own blocked chat words and Auto Mod's blocked words never come up as a row, a bloom word
    or a bonus word (Maple, the 24/7 stream: a guess of one was deleted by Auto Mod)."""
    out: set[str] = set()
    try:
        from sprigcast.chat import word_filter

        out |= {w.rstrip("*").lower() for w in word_filter.load()[0] if w.rstrip("*").isalpha()}
    except Exception:  # noqa: BLE001 (no settings yet)
        pass
    try:
        from sprigcast.chat import automod

        out |= {str(w).strip().lower() for w in automod.one().get().get("words") or [] if str(w).strip().isalpha()}
    except Exception:  # noqa: BLE001 (Auto Mod never set up)
        pass
    return out


def is_guess(text: str) -> bool:
    """A chat line that's a guess in the level on now (Auto Mod doesn't count those as the same message again:
    a viewer waiting after a find types their next word more than once)."""
    return GAME.state == "playing" and not _STATE["held"] and bool(word_bloom.guess_of(text))


try:
    from sprigcast.chat import automod as _automod

    _automod.GAME_GUESSES.append(is_guess)
except Exception:  # noqa: BLE001 (an older SprigCast: Auto Mod has no list of games)
    log.debug("word bloom: Auto Mod not told of guesses", exc_info=True)


def _plays(place: str, settings: dict[str, Any]) -> bool:
    """Chat there plays. TikTok is off until it's turned on: TikFinity lets only two lines out every 15 seconds."""
    return bool(settings.get(f"play_{place}", place != "tiktok"))


def _places(settings: dict[str, Any]) -> tuple[str, ...]:
    on = tuple(p for p in PLACES if _plays(p, settings))
    try:
        from sprigcast import chat_extras

        live = chat_extras.live_places()
    except Exception:  # noqa: BLE001
        live = None
    return on if live is None else tuple(p for p in on if p in live)


def _practicing() -> bool:
    """A practice round is on (practice()): nothing is saved, said in chat, given or taken."""
    return bool(_STATE.get("practice"))


def _say(text: str, settings: dict[str, Any], places: tuple[str, ...] | None = None) -> None:
    if not text or _practicing():
        return
    try:
        from sprigcast import chat_bot

        chat_bot.say(text, places if places is not None else _places(settings), what="word bloom")
    except Exception:  # noqa: BLE001
        log.debug("word bloom: nothing said", exc_info=True)


def _letters_line(level: word_bloom.Level) -> str:
    return " ".join(c.upper() for c in level.shown_letters() if c != "?")


def _hidden_words(level: word_bloom.Level) -> str:
    said = {0: "no hidden petals", 1: "one hidden petal"}.get(len(level.hiddens), f"{len(level.hiddens)} hidden petals")
    return f"{said} (one petal is a trick: it's in no word)" if level.trick >= 0 else said


def _left_words(level: word_bloom.Level, now: float) -> str:
    """What the card would show, said (Overlay: Hide, Chat Only): how long the words left are, and the time left."""
    sizes: dict[int, int] = {}
    for word in level.rows:
        if word not in level.found:
            sizes[len(word)] = sizes.get(len(word), 0) + 1
    left = word_bloom.seconds_left(level, now)
    return (" Left: " + ", ".join(f"{n} with {size} letters" for size, n in sorted(sizes.items())) + "." if sizes else "") \
        + (f" {int(left)} seconds to go." if left is not None else "")


def _pattern(hint: dict[str, Any], settings: dict[str, Any]) -> str:
    """The hinted word as its row shows it, " (_ A _ E)": said only when there's no card to see it on."""
    if not showing.chat_only(settings):
        return ""
    return " (" + " ".join(c.upper() if i in hint["shown"] else "_" for i, c in enumerate(hint["word"])) + ")"


def _say_unseen(level: word_bloom.Level | None, hidden: int, more: int, settings: dict[str, Any]) -> None:
    """Chat only: a petal that opened and a clock that started again, which only the card would show."""
    if level is None or level is not GAME.level or GAME.state != "playing" or not showing.chat_only(settings):
        return
    if len(level.hiddens) < hidden:
        _say(f"Word Bloom: a hidden petal opened! {_letters_line(level)}"
             f"{' and ' + _hidden_words(level) if level.hiddens else ''}.", settings)
    if level.more_time > more:
        _say(f"Word Bloom: more time! {level.goal() - level.earned()} more Leaves to pass.", settings)


def _say_level(level: word_bloom.Level, settings: dict[str, Any]) -> None:
    if not settings.get("say_levels", True):
        return
    if level.daily:
        _say(f"Word Bloom: today's Daily Bloom! Every stream has these same letters today: {_letters_line(level)} "
             f"({len(level.rows)} words)."
             f"{' Best round of the day goes on the global board.' if settings.get('share_rounds') else ''}", settings)
        return
    words = str(settings.get("level_words") or LEVEL_WORDS)
    if words == OLD_LEVEL_WORDS:  # the words saved before blooms could hide two petals
        words = LEVEL_WORDS
    _say(community.words(words, level=level.number, letters=_letters_line(level), words=len(level.rows),
                         hidden=_hidden_words(level)), settings)


def _start(now: float, settings: dict[str, Any], number: int | None = None, fresh: bool = False) -> None:
    """A level starts: the one kept from before the game stopped (the stream ended, SprigCast closed) carries on
    as it was when it's the level due and not `fresh`; else a new one, the kept one's finds going to the boards."""
    kept, BOOK.kept = BOOK.kept, None
    word_bloom.set_language(str(settings.get("language") or "en"))  # a level plays in one language start to end
    blocked = _blocked()
    level = None
    if kept and not fresh and int(kept.get("number") or 0) == (number if number is not None else GAME.number):
        level = word_bloom.Level.from_kept(kept, now, blocked)
        if level is not None and level.root not in word_bloom.words()[1]:
            level = None  # kept in another language than the one picked now
    if level is not None:
        GAME.deck = BOOK.deck
        GAME.carry_on(level, now, settings)
    else:
        if kept and GAME.level is None and kept.get("scores"):  # never carried on: what was found still counts
            try:
                BOOK.add_round(list(kept["scores"].values()), int(kept.get("number") or 1), time.time())
            except (AttributeError, KeyError, TypeError, ValueError):
                log.debug("word bloom: the kept level's finds weren't counted", exc_info=True)
        # (the Daily Bloom and the global board are the same word list for every stream: English)
        day = word_bloom.today() if (settings.get("daily_bloom", True) and BOOK.daily != word_bloom.today()
                                     and word_bloom.language() == "en") else ""
        level = GAME.start(now, settings, number, blocked, daily=day)
        if level is not None and level.daily:
            BOOK.daily = level.daily  # once a day: the next level is a normal one
        if level is None:
            log.info("word bloom: no words to play with")
            return
    BOOK.level = GAME.number
    BOOK.save()
    _log_start(level, now, carried=bool(level.found or level.scores))
    _say_level(level, settings)


def _log_start(level: word_bloom.Level, now: float, carried: bool = False) -> None:
    """One line in the logbook as a level starts (no words and no names: a count of each)."""
    left = word_bloom.seconds_left(level, now)
    log.info("word bloom: level %d %s (%d letters, %d words, goal %d Leaves, %s%s)", level.number,
             "carries on" if carried else "starts", len(level.letters), len(level.rows), level.goal(),
             "no time limit" if left is None else f"{int(left)} s", ", boss" if level.boss else "")


def _log_end(result: dict, now: float) -> None:
    """One line in the logbook as a level ends: how it ended, the finds, and who played from where (counts)."""
    level = GAME.level
    how = "ended by hand" if result.get("ended") else "game over" if result.get("over") else \
        f"passed, {result['stars']} star{'s' if result['stars'] != 1 else ''}" if result["stars"] else "not passed"
    places: dict[str, int] = {}
    for row in result.get("scores") or []:
        place = str(row.get("platform") or "?")
        places[place] = places.get(place, 0) + 1
    most = max((int(row.get("words") or 0) for row in result.get("scores") or []), default=0)
    log.info("word bloom: level %d over after %d s: %s, %d of %d words found, %d bonus words, players %s, "
             "most words by one player %d", result["number"],
             int(max(0.0, now - level.started)) if level is not None else 0, how, result["found"], result["rows"],
             int(result.get("bonus") or 0),
             ", ".join(f"{place} {count}" for place, count in sorted(places.items())) or "none", most)


def _keep_level(now: float) -> None:
    """The level on now into the board's file (after each find, and as the game stops), so it carries on later."""
    if _practicing():
        return  # a practice round is never kept
    level = GAME.level
    BOOK.kept = level.kept(now) if level is not None and GAME.state == "playing" else None
    BOOK.save()


def _finish(result: dict, settings: dict[str, Any], now: float) -> None:
    """A level ended: its scores onto the boards, Leaves already given, chat hears how it went."""
    _log_end(result, now)
    _turn_month(settings)
    for row in result["scores"]:  # the pass bonus (by words found), and a beaten boss level's doubled Leaves
        extra = int(row.get("pass") or 0) + int(row.get("boss") or 0)
        if extra:
            _reward(row["key"], row["name"], extra, settings)
    marks = BOOK.add_round(result["scores"], result["number"], time.time())
    BOOK.kept = None
    BOOK.level = GAME.number
    BOOK.save()
    _send_global(result, settings)
    if marks and settings.get("say_milestones", True):
        _say(milestone_words(marks), settings)
    if settings.get("say_levels", True):
        stars = result["stars"]
        if result.get("over"):
            top = ", ".join(f"{r['name']} {r['leaves']}" for r in result["top"][:3])
            how = "The game was ended" if result.get("ended") else "Game over"
            _say(f"Word Bloom: {how} at level {result['number']} ({result['found']} of {result['rows']} found, the "
                 f"bloom word was {word_bloom.shown(result['root']).upper()}).{' Top: ' + top + '.' if top else ''}", settings)
            return
        said = (f"passed with {stars} star{'s' if stars != 1 else ''}"
                + (f", +{result['pass_bonus']} Leaves for each word you found" if result.get("pass_bonus") else "")
                + (" (boss level: everyone's Leaves doubled)" if result.get("doubled") else "")
                + (f", {result['run']} levels in a row: +{result['run_bonus']} for every finder"
                   if result.get("run_bonus") else "")
                + (f", the trick petal was {result['trick'].upper()}" if result.get("trick") else "") if stars else
                f"ran out of time ({result['found']} of {result['rows']} found)")
        top = ", ".join(f"{r['name']} {r['leaves']}" for r in result["top"][:3])
        _say(community.words(str(settings.get("done_words") or DONE_WORDS), level=result["number"], result=said,
                             top=f"Top: {top}." if top else "", word=word_bloom.shown(result["root"]).upper()), settings)


def milestone_words(marks: list[dict], most: int = 3) -> str:
    """One chat line for a level's milestones (the biggest few): words found ever, new best rounds."""
    marks = sorted(marks, key=lambda m: (m["kind"] != "words", -int(m["value"])))[:most]
    said = [f"{m['name']} has found {m['value']:,} words" if m["kind"] == "words"
            else f"{m['name']} set a new best round ({m['value']} Leaves)" for m in marks]
    return "Word Bloom: " + " · ".join(said) + "!"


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
    """A finished round to the public board, only once the streamer has turned that on: it names viewers. (The
    setting was "global_board" and on from the start until v90; that one is no longer read, as nobody was asked.)"""
    if not settings.get("share_rounds", False) or word_bloom.language() != "en":
        return
    body = word_bloom.global_round(result, _channel())
    if body is not None:
        _global_post("round", body)


def _turn_month(settings: dict[str, Any]) -> None:
    winner = BOOK.turn_month(community.month_of(time.time()), bool(settings.get("monthly_reset", True)))
    if winner and settings.get("say_winner", True):
        words = str(settings.get("winner_words") or WINNER_WORDS)
        _say(community.words(WINNER_WORDS if words == OLD_WINNER_WORDS else words, name=winner["name"],
                             leaves=winner["leaves"], month=community.month_name(winner["month"])), settings)


def _reward(key: str, name: str, leaves: int, settings: dict[str, Any]) -> None:
    if not settings.get("give_leaves", True) or _practicing():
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
            _say(f"@{name} you haven't found a word yet. Type one you can make from the letters!", settings, (platform,))
        else:
            month = f" This month: {row['leaves']} Leaves, #{rank}." if row else ""
            _say(f"@{name} your best round: {best['best'] if best else 0} Leaves (level "
                 f"{best['level'] if best else '-'}).{month}", settings, (platform,))
        return "best"
    if sub in ("hide", "show"):
        # leaving works also while this stream sends nothing: an earlier round, or another stream, may have
        if _practicing() or platform not in word_bloom.GLOBAL_PLACES:
            return sub
        if now - _STATE.get("hid", -60.0) < HIDE_EVERY_S:
            _say(f"@{name} try that again in a few seconds.", settings, (platform,))
            return sub
        _STATE["hid"] = now
        _global_post("hide", {"key": key, "hidden": sub == "hide"})
        _say(f"@{name} you're {'off' if sub == 'hide' else 'back on'} the global Word Bloom board.", settings,
             (platform,))
        return sub
    if sub in ("hint", "tip"):
        _buy_hint(name, key, platform, settings, now)
        return "hint"
    if sub in ("duel", "accept", "decline"):
        if _practicing():
            return sub  # no word duels in a practice round (points would change hands)
        _duel_command(sub, parts[2:], name, key, platform, settings, now)
        return sub
    if boss and sub in ("next", "skip", "again", "restart", "start", "end", "stop", "pause", "resume"):
        {"next": next_level, "skip": next_level, "again": restart_level, "restart": restart_level,
         "start": start_game, "end": end_game, "stop": end_game, "pause": pause, "resume": resume}[sub](settings, now)
        return sub
    if level is not None and GAME.state == "playing":
        found = len(level.found)
        _say(f"Word Bloom level {level.number}: {_letters_line(level)}"
             f"{' + ' + _hidden_words(level) if level.hiddens else ''}. {found} of {len(level.rows)} found."
             f"{_left_words(level, now) if showing.chat_only(settings) else ''}",
             settings, (platform,))
    return "letters"


def _give_points(key: str, amount: int, name: str) -> None:
    if _practicing():
        return
    try:
        from sprigcast import chat_bot

        chat_bot.add_points(key, amount, name)
    except Exception:  # noqa: BLE001
        log.debug("word bloom: points couldn't be given", exc_info=True)


def _duel_command(sub: str, rest: list[str], name: str, key: str, platform: str, settings: dict[str, Any],
                  now: float) -> None:
    """!bloom duel @name 100 / !bloom accept / !bloom decline: two viewers put up the same Chat Bot points, get a
    jumble of their own in chat, and whoever finds more words from it takes both stakes. Chat only: nothing on the
    card, and the level on is untouched (the two sit it out until the duel is over)."""
    if not settings.get("duels", True):
        return
    duel = _STATE.get("duel")
    here = (platform,)
    if sub == "duel":
        if duel is not None:
            _say(f"@{name} a word duel is already on. Try again when it's over.", settings, here)
            return
        other = rest[0].lstrip("@").lower() if rest else ""
        most = max(1, int(settings.get("duel_most", word_bloom.DUEL_MOST_DEFAULT) or 1))
        try:
            stake = int(rest[1]) if len(rest) > 1 else 0
        except ValueError:
            stake = 0
        if not other or other == name.lower() or stake < 1:
            _say(f"@{name} to duel, type: !{_command_word(settings)} duel @name 50 (the points you each put up).",
                 settings, here)
            return
        stake = min(stake, most)
        if _points(key) < stake:
            _say(f"@{name} you don't have {stake} points to put up.", settings, here)
            return
        _STATE["duel"] = {"stage": "asked", "platform": platform, "stake": stake, "until": now + word_bloom.DUEL_ASK_S,
                          "a": {"key": key, "name": name, "words": []},
                          "b": {"key": "", "name": other, "words": []}}
        _say(f"@{other} {name} challenges you to a word duel for {stake} points each. Type !{_command_word(settings)} "
             f"accept within {word_bloom.DUEL_ASK_S} seconds (or !{_command_word(settings)} decline).", settings, here)
        return
    if duel is None or duel["stage"] != "asked" or platform != duel["platform"] or name.lower() != duel["b"]["name"].lower():
        return
    if sub == "decline":
        _STATE["duel"] = None
        _say(f"{name} turned down the word duel.", settings, here)
        return
    a, stake = duel["a"], duel["stake"]
    root, letters = word_bloom.duel_letters(GAME.rng, _blocked())
    if not letters:
        _STATE["duel"] = None
        return
    if not _spend(a["key"], stake):
        _STATE["duel"] = None
        _say(f"The word duel is off: {a['name']} no longer has {stake} points.", settings, here)
        return
    if not _spend(key, stake):
        _give_points(a["key"], stake, a["name"])
        _STATE["duel"] = None
        _say(f"The word duel is off: @{name} you don't have {stake} points to put up.", settings, here)
        return
    long = max(15, int(settings.get("duel_s", word_bloom.DUEL_S_DEFAULT) or word_bloom.DUEL_S_DEFAULT))
    duel.update(stage="on", until=now + long, root=root, letters=letters, said=set())
    duel["b"].update(key=key, name=name)
    _say(f"Word duel: {a['name']} vs {name} for {stake * 2} points! Your letters: {' '.join(letters.upper())}. "
         f"One word a message, {long} seconds, most words wins. Go!", settings, here)


def _command_word(settings: dict[str, Any]) -> str:
    return str(settings.get("command") or "bloom").strip().lstrip("!").lower() or "bloom"


def _points(key: str) -> int:
    try:
        from sprigcast import chat_bot

        return int(chat_bot.points_of(key))
    except Exception:  # noqa: BLE001
        return 0


def _duel_takes(key: str, text: str) -> bool:
    """Is this line from someone in the duel on now? Then it's theirs, not the level's: a real word from the
    jumble that neither has said yet counts for them."""
    duel = _STATE.get("duel")
    if duel is None or duel["stage"] != "on":
        return False
    side = next((duel[s] for s in ("a", "b") if duel[s]["key"] == key), None)
    if side is None:
        return False
    word = word_bloom.guess_of(text)
    if word and word not in duel["said"] and word_bloom.duel_word(word, duel["letters"], _blocked()):
        duel["said"].add(word)
        side["words"].append(word)
    return True


def _duel_tick(settings: dict[str, Any] | None, now: float, stop: bool = False) -> None:
    """Once a second: an unanswered challenge lapses; a duel whose time is up pays out (`stop`: the game was taken
    away mid-duel, so both get their points back)."""
    duel = _STATE.get("duel")
    if duel is None or (now < duel["until"] and not stop):
        return
    _STATE["duel"] = None
    here = (duel["platform"],)
    a, b, stake = duel["a"], duel["b"], duel["stake"]
    if duel["stage"] == "on":
        log.info("word bloom: a duel on %s ended %d words to %d (%d points each%s)", duel["platform"],
                 len(a["words"]), len(b["words"]), stake, ", stopped early" if stop else "")
    if duel["stage"] == "asked":
        if settings is not None:
            _say(f"@{a['name']} no answer: the word duel with {b['name']} is off.", settings, here)
        return
    if stop or len(a["words"]) == len(b["words"]):
        _give_points(a["key"], stake, a["name"])
        _give_points(b["key"], stake, b["name"])
        if settings is not None:
            _say(f"Word duel: a tie at {len(a['words'])} words each. {a['name']} and {b['name']} get their {stake} "
                 f"points back. The word was {duel['root'].upper()}.", settings, here)
        return
    won, lost = (a, b) if len(a["words"]) > len(b["words"]) else (b, a)
    _give_points(won["key"], stake * 2, won["name"])
    best = max(won["words"], key=len).upper()
    _say(f"Word duel: {won['name']} beats {lost['name']} {len(won['words'])} words to {len(lost['words'])} and takes "
         f"{stake * 2} points! Best word: {best}. The word was {duel['root'].upper()}.", settings, here)


def _spend(key: str, cost: int) -> bool:
    if _practicing():
        return True  # a practice hint is free: no points change hands
    try:
        from sprigcast import chat_bot

        return bool(chat_bot.spend(key, cost))
    except Exception:  # noqa: BLE001
        log.debug("word bloom: points couldn't be taken", exc_info=True)
        return False


def _buy_hint(name: str, key: str, platform: str, settings: dict[str, Any], now: float) -> bool:
    """!bloom hint: for Chat Bot points, a letter shows in a word and the word is that viewer's alone for a while."""
    level = GAME.level
    if not settings.get("buy_hints", True) or level is None or GAME.state != "playing" or _STATE["held"]:
        return False
    cost = max(0, int(settings.get("hint_cost", word_bloom.HINT_COST_DEFAULT) or 0))
    lock_s = float(settings.get("hint_lock_s", word_bloom.HINT_LOCK_S_DEFAULT) or word_bloom.HINT_LOCK_S_DEFAULT)
    if not level.hint_room(key, now):
        _say(f"@{name} there's no hint to give right now.", settings, (platform,))
        return False
    if not _spend(key, cost):
        _say(f"@{name} a hint costs {cost} points, and you don't have that many yet.", settings, (platform,))
        return False
    hint = level.give_hint(key, name, now, lock_s, GAME.rng)
    if hint is None:  # can't happen after hint_room, but nobody pays for nothing
        return False
    GAME.active_at = now
    GAME.cue("bud")
    GAME.note("hint", f"{name} used a hint")
    log.info("word bloom: a hint was bought on %s (%d points, %d letters showing)", platform, cost, len(hint["shown"]))
    spent = f" ({cost} points)" if cost else ""
    _say(f"{name} used a hint{spent}: {'a' if hint['new'] else 'another'} letter is showing in a "
         f"{len(hint['word'])}-letter word{_pattern(hint, settings)}, and that word is locked to {name}. {name}, you have {int(lock_s)} "
         f"seconds to guess it before it unlocks and anyone can.", settings, (platform,))
    return True


def _maybe_tip(key: str, now: float, settings: dict[str, Any]) -> None:
    """Someone who has never found a word chats during a level: the card shows how to play for a moment (each
    viewer once, and not often)."""
    level = GAME.level
    greeted = _STATE.setdefault("greeted", set())
    if GAME.state != "playing" or level is None or key in greeted or not settings.get("new_viewer_tip", True):
        return
    if len(greeted) < GREETED_MOST:
        greeted.add(key)
    if key in BOOK.best or key in BOOK.rows or key in level.scores or now - _STATE.get("tip_at", -999.0) < TIP_EVERY_S:
        return
    _STATE["tip_at"] = now
    GAME.changed()


def _found(found: dict, key: str, settings: dict[str, Any]) -> str:
    """A find: its Leaves go to the viewer; the words chat hears about it."""
    _reward(key, found["name"], found["leaves"] + found["streak"], settings)
    extra = ", golden word" if found["golden"] else ", bonus word" if found["bonus"] else \
        ", the bloom word" if found["bloom"] else ""
    extra += ", last seconds x2" if found["rush"] else ""
    extra += f", on a roll +{found['streak']}" if found["streak"] else ""
    return f"{found['name']} found {word_bloom.shown(found['word']).upper()} +{found['leaves']}{extra}"


def _missed(text: str, key: str, name: str, platform: str) -> None:
    """A guess that found nothing is told so. Only a word made of the letters that show is taken for a guess: the rest
    is chat talking, or would give away a hidden letter."""
    word, level = word_bloom.guess_of(text), GAME.level
    if not word or level is None or GAME.state != "playing" or GAME.queued.get(key):
        return
    left = [c for c in level.shown_letters() if c != "?"]
    for c in word:
        if c not in left:
            return
        left.remove(c)
    if word in level.found:
        VERDICTS.add(platform, name, f"@{name} {word_bloom.shown(word).upper()} was found already.", "Found already: {names}.")
    elif word not in level.rows:  # (a word held for whoever bought its hint stays unsaid)
        VERDICTS.add(platform, name, f"Not one of the words, @{name}.", "Not one of the words: {names}.")


def _tell_missed(settings: dict[str, Any], now: float) -> None:
    if GAME.state != "playing" or _practicing() or not settings.get("say_finds", True):
        VERDICTS.clear()
    else:
        VERDICTS.tell(settings, now)


def _say_finds(finds: list[str], settings: dict[str, Any]) -> None:
    if finds and settings.get("say_finds", True):  # who found what and what it gave, one line for the moment's finds
        more = len(finds) - FINDS_A_LINE
        _say("✓ " + " · ".join(finds[:FINDS_A_LINE]) + (f" · and {more} more" if more > 0 else ""), settings)


def read_chat(settings: dict[str, Any], now: float) -> None:
    version = FEED.version
    if version == _STATE["version"]:
        if GAME.queued and not _STATE["held"]:  # no new chat, but a viewer's wait may be over
            finds = [_found(found, key, settings) for key, found in GAME.due(now, settings)]
            if finds:
                _keep_level(now)
            _say_finds(finds, settings)
        return
    _STATE["version"], lines = FEED.snapshot()
    if _STATE["seen"] is None:  # what chat said before the game was added isn't a guess now
        _STATE["seen"] = max((line.at for line in lines), default=0.0)
        _STATE["seen_same"] = [line for line in lines if line.at == _STATE["seen"]]
        return
    seen, same = _STATE["seen"], _STATE.get("seen_same") or []
    newest = seen
    finds: list[str] = []
    for line in lines:
        # lines that arrive in the same instant share a time (a coarse clock, a burst of answers): one read may
        # catch only some of them, so the rest are told apart by the line itself, not dropped as already read
        if line.at < seen or (line.at == seen and any(line is old for old in same)):
            continue
        newest = max(newest, line.at)
        message = line.message
        if message.notice or getattr(message, "ignored", "") or message.platform not in PLACES \
                or not _plays(message.platform, settings):
            continue
        key = f"{message.platform}:{message.user_id or str(message.user).lower()}"
        name = message.user or "Someone"
        if _STATE["held"] and not message.text.startswith("!"):
            continue  # paused: a guess waits for the game
        if message.text.startswith("!"):
            command(message.text, name, key, message.platform, bool(MODS & set(message.badges)), settings, now)
            continue
        if _duel_takes(key, message.text):
            continue  # in a word duel: their words are for the duel, and they sit the level out until it's over
        found = GAME.guess(word_bloom.guess_of(message.text), key, name, message.platform, now, settings)
        if found:
            finds.append(_found(found, key, settings))
        else:
            _missed(message.text, key, name, message.platform)
            _maybe_tip(key, now, settings)
    for key, found in GAME.due(now, settings):  # typed while waiting after a find: counted now, in order
        finds.append(_found(found, key, settings))
    if finds:
        _keep_level(now)
    _say_finds(finds, settings)
    _STATE["seen"], _STATE["seen_same"] = newest, [line for line in lines if line.at == newest]


def _playing_allowed(settings: dict[str, Any]) -> bool:
    return not _STATE["held"] and (not settings.get("only_live", True) or live_for_viewers() is not None)


def tick(settings: dict[str, Any], now: float) -> None:
    """Once a second on the window thread: start or wait, chat's guesses, the clock, the next level."""
    if _practicing():
        if live_for_viewers() is None:
            _practice_tick(settings, now)
            return
        stop_practice(settings, now)  # the stream went live: the real game takes over, the practice is dropped
    _duel_tick(settings, now)
    if _STATE["held"] or _STATE.get("ended"):  # paused, or ended by hand: nothing moves (commands still work)
        GAME.wait(now)
        read_chat(settings, now)
        return
    if not _playing_allowed(settings):
        if GAME.state != "stopped":
            _keep_level(now)  # the stream ended: this level carries on when it's live again
            GAME.stop()
        read_chat(settings, now)  # no level on, but chat's commands still work (a word duel needs no level)
        return
    if GAME.state == "stopped":
        _turn_month(settings)
        _start(now, settings, BOOK.level)
    _STATE["rush"] = bool(settings.get("rush", True))
    if GAME.state == "playing" and GAME.level is not None and _STATE["rush"] and GAME.level.rush(now):
        GAME.cue("tick")
    level = GAME.level
    hidden, more = (len(level.hiddens), level.more_time) if level is not None else (0, 0)
    read_chat(settings, now)
    before = GAME.state
    result = GAME.tick(now, settings)
    _say_unseen(level, hidden, more, settings)
    _tell_missed(settings, now)
    if result is not None:
        _finish(result, settings, now)
    elif before == "between" and GAME.state == "playing":
        BOOK.level = GAME.number
        BOOK.save()
        if GAME.level is not None:
            _log_start(GAME.level, now)
            _say_level(GAME.level, settings)


def _settings_of(api) -> dict[str, Any] | None:
    """The playing leaf's settings: the first Word Bloom that isn't a vertical canvas's twin (a twin only shows)."""
    found = [s for s in api.col.sources if s.kind == KIND] if api is not None else []
    own = [s for s in found if not s.settings.get("follows")] or found
    if not own:
        return None
    settings = {**WordBloomSource.defaults, **own[0].settings}
    return {**settings, "say_levels": True} if showing.chat_only(settings) else settings  # (chat is all there is)


def look_now(api) -> None:
    settings = _settings_of(api)
    if settings is None:
        _STATE["practice"] = False
        if GAME.state != "stopped":
            GAME.stop()
        _STATE["seen"] = None
        _duel_tick(None, time.monotonic(), stop=True)  # the game was taken away mid-duel: points go back
        return
    _STATE["settings"] = settings
    tick(settings, time.monotonic())


_TIMER = community.every(1000, look_now)


def extension_guess(key: str, name: str, word: str, now: float | None = None) -> str:
    """A guess typed in the SprigCast Twitch extension (extension_acts, the UI thread): played as if typed in
    Twitch chat. What to tell the viewer."""
    settings = _STATE.get("settings")
    if not settings or GAME.state != "playing" or _STATE["held"] or GAME.level is None:
        return "Word Bloom isn't being played right now."
    if not settings.get("play_twitch", True):
        return "Word Bloom isn't open to Twitch right now."
    now = time.monotonic() if now is None else now
    if _duel_takes(key, word):
        return "You're in a word duel: your words count there."
    guess = word_bloom.guess_of(word)
    found = GAME.guess(guess, key, name, "twitch", now, settings)
    if found:
        line = _found(found, key, settings)
        _keep_level(now)
        _say_finds([line], settings)
        return f"You found {found['word'].upper()}! +{found['leaves']}"
    if GAME.queued.get(key):
        return "Got it. It counts once your short wait after a find is over."
    if guess in GAME.level.found:
        return f"{guess.upper()} was found already."
    _maybe_tip(key, now, settings)
    return "Not one of the words. Keep trying!"


def extension_view(now: float, wall: float) -> dict | None:
    """The board for the extension's Word Bloom tab, while a level is played: the letters ("?" for a hidden petal),
    each word's length and, once found, the word and who found it, and when time's up (Unix seconds)."""
    level = GAME.level
    if GAME.state != "playing" or level is None:
        return None
    rows = []
    for w in level.rows:
        got = level.found.get(w)
        rows.append([len(w), w.upper() if got else "", str((got or {}).get("name", ""))[:20]])
    out = {"level": level.number, "letters": "".join(level.shown_letters()).upper(), "rows": rows[:24]}
    if level.ends is not None:
        out["ends"] = int(wall + level.ends - now)
    if (_STATE.get("settings") or {}).get("bits_hint", True) and not _practicing():
        out["boosts"] = [list(b) for b in BOOSTS]
    return out


BOOSTS = (("hint", "Show One Letter", 50),)  # what the extension offers for Bits here: (id, label, Bits)


def extension_boost(key: str, name: str, boost: str, now: float | None = None) -> tuple[bool, str]:
    """A viewer used Bits in the Twitch extension for `boost`: (played, words for the viewer). "hint" shows one more
    letter of a word still to find, for everyone: nobody holds the word and no Leaves change hands. When it can't
    be played (no level on, nothing left to show) the extension keeps it for them to use later with no more Bits."""
    settings = _STATE.get("settings")
    if boost != "hint" or not (settings or {}).get("bits_hint", True):
        return False, "Word Bloom doesn't have that."
    level = GAME.level
    if not settings or GAME.state != "playing" or _STATE["held"] or level is None or _practicing():
        return False, "No level is being played right now."
    now = time.monotonic() if now is None else now
    hint = level.open_letter(now, GAME.rng)
    if hint is None:
        return False, "There's no letter left to show right now."
    GAME.active_at = now
    GAME.cue("bud")
    GAME.note("hint", f"{name} showed a letter")
    _keep_level(now)
    log.info("word bloom: a letter was shown for Bits (%d showing in that word)", len(hint["shown"]))
    _say(f"{name} showed a letter for everyone: look for the {len(hint['word'])}-letter word with a letter in it{_pattern(hint, settings)}.",
         settings, ("twitch",))
    return True, f"A letter is showing in a {len(hint['word'])}-letter word, for everyone."


# The controls: right-click, hotkeys, the Stream Deck, the phone ------------------------------------------------

def next_level(settings: dict[str, Any], now: float) -> None:
    """End this level now (its finds count) and start the next one; between levels, start it now. In a practice
    round there is no next level: the round ends now and shows its missed words and result, as when time runs out."""
    if _practicing():
        if GAME.state == "playing" and not _STATE["held"]:
            _practice_over(GAME.end_level(now, _practice_settings(settings)), now)
        return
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
    _start(now, settings, number, fresh=True)


def start_over(settings: dict[str, Any], now: float) -> None:
    _start(now, settings, 1, fresh=True)


def start_game(settings: dict[str, Any], now: float) -> None:
    """Start: a new game from level 1 after one ended (by hand or game over); a paused one carries on; one
    waiting for the streamer gets its next level. A game already playing is left alone."""
    was_ended = bool(_STATE.get("ended"))
    _STATE["ended"] = False
    if _STATE["held"]:
        resume(settings, now)
    elif GAME.state != "playing":
        if GAME.state == "stopped" and not was_ended and not _playing_allowed(settings):
            return  # Only While Live, and not live: it starts when the stream does
        over = was_ended or bool((GAME.result or {}).get("over"))
        _start(now, settings, 1 if over else None, fresh=over)


def end_game(settings: dict[str, Any], now: float) -> None:
    """End: the game is over now (what was found counts) and nothing starts again until Start. In a practice round,
    End just ends the practice."""
    if _practicing():
        stop_practice(settings, now)
        return
    if GAME.state == "playing":
        _finish(GAME.end_level(now, settings, ended=True), settings, now)
    else:
        GAME.number, GAME.state, GAME.next_at = 1, ("waiting" if GAME.result else "stopped"), None
        if GAME.result:
            GAME.result = {**GAME.result, "over": True, "ended": True}
        BOOK.level = 1
        BOOK.save()
    _STATE["held"], _STATE["ended"] = False, True
    GAME.changed()


def pause(settings: dict[str, Any], now: float) -> None:
    """The game waits where it is: the level, what's found and the time left are kept until Carry On."""
    if not _STATE["held"]:
        GAME._ticked = now  # the time up to now has passed; from here it doesn't
    _STATE["held"] = True
    GAME.changed()


def resume(settings: dict[str, Any], now: float) -> None:
    if _STATE["held"]:
        GAME.wait(now)
    _STATE["held"] = False
    GAME.changed()
    if GAME.state == "stopped" and _playing_allowed(settings):
        _start(now, settings, BOOK.level)


PRACTICE_SHOW_S = REVEAL_S + 8.0  # a practice round's missed words, then its result, show this long in all; then the card is as it was
PRACTICE_S = 90  # a practice round's clock at most: long enough to see finds and the time run out, short to sit through
PRACTICE_FIRST_S, PRACTICE_EVERY_S = 4.0, 6.0  # when the stand-in players find their first word, and each one after
PRACTICE_PLAYERS = (("Moplet", "twitch"), ("Budling", "kick"), ("Hootlet", "youtube"))  # the Preview's viewers


def _practice_settings(settings: dict[str, Any]) -> dict[str, Any]:
    """A practice round's own rules: a short clock that never waits for chat (there may be no chat off air)."""
    seconds = int(settings.get("level_s", word_bloom.LEVEL_S_DEFAULT) or 0)
    return {**settings, "level_s": min(seconds, PRACTICE_S) if seconds > 0 else PRACTICE_S, "idle_pause": False}


def practice(settings: dict[str, Any], now: float) -> None:
    """A practice round, to try Word Bloom before going live (Dew 2026-12-23): a normal level (from level 4 on, so
    the trick petal shows), ignoring Only While Live. Nothing is saved (boards, the kept level, today's Daily
    Bloom stays unplayed), nothing goes to the global board, no Leaves are given or taken and nothing is said in chat.
    Only while not live for viewers, and not over a level being played."""
    if _practicing() or live_for_viewers() is not None or (GAME.state == "playing" and GAME.level is not None):
        return
    before = {"level": GAME.level, "state": GAME.state, "number": GAME.number, "result": GAME.result,
              "next_at": GAME.next_at, "lines": list(GAME.lines), "held": _STATE["held"],
              "ended": bool(_STATE.get("ended"))}
    # a game ended by hand or paused before isn't this round's: its "starts when the streamer says" panel would
    # cover the practice board for the whole round (Dew 2026-12-26); both come back after
    _STATE["practice"], _STATE["practice_until"], _STATE["held"], _STATE["ended"] = True, None, False, False
    word_bloom.set_language(str(settings.get("language") or "en"))
    # (Dew 2026-12-28) a normal level, never the day's Daily Bloom (its word isn't given away before the stream), and
    # far enough in that every extra that's on shows, the trick petal too, whatever level the real game is on
    number = max(BOOK.level, word_bloom.TRICK_FROM)
    level = GAME.start(now, _practice_settings(settings), number, _blocked())
    if level is None:
        _STATE["practice"], _STATE["held"], _STATE["ended"] = False, before["held"], before["ended"]
        return
    _STATE["practice_before"], _STATE["practice_next"], _STATE["practice_turn"] = before, now + PRACTICE_FIRST_S, 0
    GAME.lines = []
    GAME.note("level", f"Practice round: {len(level.rows)} words to find")
    log.info("word bloom: a practice round starts (%d letters, %d words; nothing is saved)", len(level.letters),
             len(level.rows))


def _practice_tick(settings: dict[str, Any], now: float) -> None:
    if _STATE["held"]:
        GAME.wait(now)
        read_chat(settings, now)
        return
    until = _STATE.get("practice_until")
    if until is not None:
        if now >= until:
            stop_practice(settings, now)
        return
    settings = _practice_settings(settings)
    read_chat(settings, now)
    _practice_find(settings, now)
    _practice_over(GAME.tick(now, settings), now)


def _practice_over(result: dict | None, now: float) -> None:
    if result is not None:
        result["practice"] = True
        GAME.state, GAME.next_at = "waiting", None  # no next level: the practice ends after its result
        _STATE["practice_until"] = now + PRACTICE_SHOW_S
        log.info("word bloom: the practice round ended (%d of %d found)", result["found"], result["rows"])


def _practice_find(settings: dict[str, Any], now: float) -> None:
    """Off air there's often nobody in chat (Dew 2026-12-25), so stand-in players take turns finding a word: the
    streamer sees finds land, the goal fill and the level pass. They stop one word past the goal and never take the
    bloom word, so there's something left for the streamer to type and for the clock to run out on."""
    level = GAME.level
    if level is None or GAME.state != "playing" or now < _STATE.get("practice_next", 0.0):
        return
    _STATE["practice_next"] = now + PRACTICE_EVERY_S
    left = [w for w in level.rows if w not in level.found and w != level.root and level.hint_of(w, now) is None]
    if not left or _STATE.get("practice_past_goal", False):
        return
    turn = _STATE.get("practice_turn", 0)
    _STATE["practice_turn"] = turn + 1
    name, place = PRACTICE_PLAYERS[turn % len(PRACTICE_PLAYERS)]
    passed = level.earned() >= level.goal()
    # the find shows on the card like anyone's; no Leaves, no chat line and nothing kept, as for all of a practice
    if GAME.guess(min(left, key=len), f"practice:{turn % len(PRACTICE_PLAYERS)}", name, place, now, settings):
        _STATE["practice_past_goal"] = passed


def stop_practice(settings: dict[str, Any], now: float) -> None:
    """The practice round ends: the game and its card are put back exactly as they were before it (a level that
    was waiting, a result that was showing, a pause), and it starts again as it would have."""
    if not _practicing():
        return
    before = _STATE.pop("practice_before", None) or {}
    _STATE["practice"], _STATE["practice_until"] = False, None
    _STATE.pop("practice_past_goal", None)
    GAME.stop()
    GAME.level, GAME.state = before.get("level"), before.get("state", "stopped")
    GAME.number, GAME.result, GAME.next_at = before.get("number", BOOK.level), before.get("result"), before.get("next_at")
    GAME.lines = list(before.get("lines") or [])
    GAME.waits, GAME.idle = {}, False
    _STATE["held"], _STATE["ended"] = bool(before.get("held")), bool(before.get("ended"))
    _STATE["seen"] = None  # the practice's chat isn't read again as guesses
    GAME.changed()


def shuffle(settings: dict[str, Any], now: float) -> None:
    if GAME.level is not None and GAME.state == "playing":
        GAME.level.shuffle(GAME.rng)
        GAME.changed()


def _need(api) -> dict[str, Any]:
    settings = _settings_of(api)
    if settings is None:
        raise ApiError("not_found", "Add Word Bloom first (+ → Plugins → Word Bloom).")
    return settings


def _state_word() -> str:
    """"paused", "ended" (by hand: waits for Start), "over" (a level wasn't passed; the result shows), or the
    game's own: "playing", "between", "waiting", "stopped"."""
    if _STATE["held"]:
        return "paused"
    if _STATE.get("ended"):
        return "ended"
    if GAME.state in ("between", "waiting") and (GAME.result or {}).get("over"):
        return "over"
    return GAME.state


def _answer() -> dict[str, Any]:
    level = GAME.level
    quiet = GAME.state == "playing" and GAME.idle and not _STATE["held"]
    out: dict[str, Any] = {"state": _state_word(), "level": GAME.number, "practice": _practicing(),
                           # chat is quiet and Pause While Chat Is Quiet is on: the level waits for a guess
                           # and won't end by itself (the 24/7 keeper can move on: Maple 2026-12-21)
                           "idlePaused": quiet,
                           "month": [{"name": r["name"], "leaves": r["leaves"]} for _k, r in BOOK.ranked()[:10]],
                           "best": [{"name": r["name"], "best": r["best"]} for _k, r in BOOK.best_ranked()[:10]]}
    if level is not None and GAME.state == "playing":
        out.update(level=level.number, letters="".join(level.shown_letters()).upper(), found=len(level.found),
                   words=len(level.rows), goal=level.goal(), earned=level.earned(),
                   secondsLeft=word_bloom.seconds_left(level, time.monotonic()))
    return out


_IN_PRACTICE = {"end_game", "pause", "resume", "shuffle", "practice", "next_level"}  # the rest end the practice round first


def _act(fn):
    def run(api, data):
        settings = _need(api)
        now = time.monotonic()
        if _practicing() and fn.__name__ not in _IN_PRACTICE:
            stop_practice(settings, now)
        fn(settings, now)
        return _answer()
    return run


def _get(api, data):
    _need(api)
    return _answer()


ACTIONS = {
    "wordbloom.start": ("Word Bloom: start a game (a new one from level 1 after one ended; a paused one carries on).",
                        start_game, "Start game"),
    "wordbloom.end": ("Word Bloom: end the game now (its finds count); nothing starts until Start.", end_game,
                      "End game"),
    "wordbloom.next": ("Word Bloom: next level now (this level's finds count).", next_level, "Next level"),
    "wordbloom.restart": ("Word Bloom: this level again with new letters.", restart_level, "Restart level"),
    "wordbloom.startOver": ("Word Bloom: start over at level 1.", start_over, "Start over at level 1"),
    "wordbloom.shuffle": ("Word Bloom: shuffle the petals.", shuffle, "Shuffle the petals"),
    "wordbloom.pause": ("Word Bloom: pause the game (the card waits).", pause, "Pause"),
    "wordbloom.resume": ("Word Bloom: carry on after a pause.", resume, "Carry on"),
    "wordbloom.practice": ("Word Bloom: a practice round while not live (nothing is saved or said in chat).",
                           practice, "Practice round"),
}
register_action("wordbloom.get", "Word Bloom: the level on now, this month's board and the best rounds.", {}, _get)
# each written out, so the app can tell which plugin brings an action before it's added
register_action("wordbloom.start", ACTIONS["wordbloom.start"][0], {}, _act(start_game))
register_action("wordbloom.end", ACTIONS["wordbloom.end"][0], {}, _act(end_game))
register_action("wordbloom.next", ACTIONS["wordbloom.next"][0], {}, _act(next_level))
register_action("wordbloom.restart", ACTIONS["wordbloom.restart"][0], {}, _act(restart_level))
register_action("wordbloom.startOver", ACTIONS["wordbloom.startOver"][0], {}, _act(start_over))
register_action("wordbloom.shuffle", ACTIONS["wordbloom.shuffle"][0], {}, _act(shuffle))
register_action("wordbloom.pause", ACTIONS["wordbloom.pause"][0], {}, _act(pause))
register_action("wordbloom.resume", ACTIONS["wordbloom.resume"][0], {}, _act(resume))
register_action("wordbloom.practice", ACTIONS["wordbloom.practice"][0], {}, _act(practice))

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
        if do == "wordbloom.start" and GAME.state == "playing" and not _STATE["held"] \
                or do == "wordbloom.end" and _STATE.get("ended"):
            continue
        if do == "wordbloom.practice" and (_practicing() or live_for_viewers() is not None
                                           or GAME.state == "playing"):
            continue
        add(label, lambda fn=fn: _act(fn)(api, {}))


register_item_menu(_menu)


# The card ------------------------------------------------------------------------------------------------------

def view(now: float) -> dict[str, Any]:
    """What the card shows now, as plain values (painted on the pictures lane)."""
    level = GAME.level
    out: dict[str, Any] = {"state": _state_word(), "number": GAME.number,
                           "lines": [w for _k, w in GAME.lines[-2:]], "result": None,
                           "news": bool(GAME.lines) and GAME.lines[-1][0] in ("find", "roll", "bonus", "more")}
    if level is not None:
        out["lang"] = word_bloom.language()  # the language this level plays in (with none on, the picked one shows)
        out.update(level=level.number, letters=level.shown_letters(), hidden=level.hidden,
                   rows=[(w, (level.found.get(w) or {}).get("name", ""), (level.found.get(w) or {}).get("platform", ""),
                          w in level.found, len(w) == len(level.root), w == level.golden,
                          (level.found.get(w) or {}).get("leaves", level.worth(w)), False, _hint_shown(level, w, now))
                         for w in level.rows],
                   rush=GAME.state == "playing" and bool(_STATE.get("rush", True)) and level.rush(now),
                   earned=level.earned(), total=level.total(), goal=level.goal(), found=len(level.found),
                   left=word_bloom.clock(word_bloom.seconds_left(level, now)),
                   secs=word_bloom.seconds_left(level, now),
                   tips=level.more_time > 0 or (
                       level.ends is not None and level.ends - now <= (level.ends - level.started) * TIPS_SHARE),
                   more_time=level.more_time,
                   fresh={w: int((now - row["at"]) / FRESH_STEP_S) for w, row in level.found.items()
                          if GAME.state == "playing" and 0 <= now - row.get("at", -99.0) < FRESH_S},
                   boss=level.boss, daily=bool(level.daily), practice=_practicing(), bonus=len(level.bonus),
                   idle=GAME.idle and GAME.state == "playing", sway=int(now) % 2 if GAME.idle else 0,
                   tip=(_tip_example(level) if GAME.state == "playing" and 0 <= now - _STATE.get("tip_at", -999.0) < TIP_S
                        else None),
                   wobble=(int((now - GAME.wobble_at) / FRESH_STEP_S)
                           if GAME.state == "playing" and 0 <= now - GAME.wobble_at < WOBBLE_S else None),
                   top=[(r["name"], r["leaves"], r.get("platform", ""), bool(r.get("roll")))
                        for r in level.ranked()[:3]])
    reveal_s = 0.0
    if GAME.result is not None and GAME.state in ("between", "waiting") and level is not None:
        # time ran out: the words nobody found fill in, a row at a time, and show before the result comes up
        missed = [i for i, row in enumerate(out["rows"]) if not row[3]]
        out["letters"], out["hidden"] = list(level.letters), -1  # the level is over: no petal stays a bud
        out["trick"] = level.trick  # and the trick petal fades: it was in no word
        if missed:
            since = now - GAME.ended_at
            reveal_s = REVEAL_S if GAME.next_at is None else min(REVEAL_S, max(0.0, (GAME.next_at - GAME.ended_at) / 2))
            shown = len(missed) if since >= REVEAL_FILL_S else max(1, math.ceil(len(missed) * max(0.0, since) / REVEAL_FILL_S))
            for i in missed[:shown]:
                out["rows"][i] = (*out["rows"][i][:7], True, None)
            if 0 <= since < reveal_s:
                out["reveal"] = shown
    if GAME.result is not None and GAME.state in ("between", "waiting"):
        result = GAME.result
        out["over"], out["ended"] = bool(result.get("over")), bool(result.get("ended"))
        wait = None if GAME.next_at is None else max(0, int(GAME.next_at - now + 0.999))
        out["result"] = {"number": result["number"], "stars": result["stars"], "found": result["found"],
                         "rows": result["rows"], "root": word_bloom.shown(result["root"]).upper(), "next": GAME.number,
                         "wait": wait, "top": [(r["name"], r["leaves"], r.get("platform", "")) for r in result["top"][:3]],
                         "boss": bool(result.get("boss")), "doubled": bool(result.get("doubled")),
                         "daily": bool(result.get("daily")), "practice": bool(result.get("practice")),
                         "over": bool(result.get("over")), "ended": bool(result.get("ended")),
                         "pass_bonus": int(result.get("pass_bonus") or 0),
                         "bonus": int(result.get("bonus") or 0),
                         "burst": (int((now - GAME.ended_at - reveal_s) / FRESH_STEP_S)
                                   if 0 <= now - GAME.ended_at - reveal_s < BURST_S else None)}
    return out


def _hint_shown(level: word_bloom.Level, word: str, now: float) -> tuple | None:
    """A bought hint on a row still to find: (the places of its letters that show, whose it is while it's theirs
    alone, "" after). None for no hint."""
    hint = getattr(level, "hints", {}).get(word)
    if not hint or word in level.found:
        return None
    return (tuple(hint["shown"]), hint["name"] if hint["until"] > now else "")


def _tip_example(level: word_bloom.Level) -> str:
    """A word to show a newcomer how it's done: one already found (never one still hidden), or none."""
    return word_bloom.shown(min(level.found, key=len)).upper() if level.found else ""


def _key(v: dict[str, Any]) -> tuple:
    return tuple(sorted((k, repr(x)) for k, x in v.items()))


def paint(v: dict[str, Any], settings: dict[str, Any], detail: float = 1.0, shape: tuple[int, int] = (W, H)):
    """The card, wide (W x H) or, for a vertical canvas's twin, tall (TALL_W x TALL_H): the flower and this round's
    top finders above the word rows."""
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainterPath, QPen, QRadialGradient

    from sprigcast.core.style import qcolor

    w, h = shape
    tall = h > w
    say = partial(card_words, str(v.get("lang") or settings.get("language") or "en"))  # in the game's language
    image, p = painted.canvas(w, h, detail)
    FLOWER_AT = QPointF(290, 418) if tall else QPointF(1016, 486)  # the middle of the bloom
    theme = THEMES.get(str(settings.get("theme") or "own"))
    if theme is not None:  # a ready-made look sets the four colours together
        settings = {**settings, "petal_color": theme[1], "accent_color": theme[2], "card_color": theme[3],
                    "text_color": theme[4]}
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
        if len(words) > 12:  # a very long name, still too wide at a size people can read, ends in "…"
            words = p.fontMetrics().elidedText(words, Qt.TextElideMode.ElideRight, math.ceil(rect.width()) + 1)
        p.drawText(rect, int(align | Qt.AlignmentFlag.AlignVCenter), words)

    def fitted(words: str, size: float, room: float, weight=QFont.Weight.Bold) -> float:
        from PySide6.QtGui import QFontMetricsF

        while size > 10 and QFontMetricsF(font(size, weight)).horizontalAdvance(words) > room:
            size -= 1
        return size

    card = QPainterPath()
    card.addRoundedRect(QRectF(4, 4, w - 8, h - 8), 44, 44)
    card_color = str(settings.get("card_color") or "#151c19")
    if card_color.lower() == OLD_CARD:  # kept from before the card went solid (user 2026-12-26); an own pick stays
        card_color = "#151c19"
    p.fillPath(card, qcolor(card_color))
    p.save()  # light falls from the upper left, pools behind the flower and fades toward the corners
    p.setClipPath(card)
    sheen = QLinearGradient(0, 0, w * 0.55, h)
    sheen.setColorAt(0.0, QColor(255, 255, 255, 26))
    sheen.setColorAt(0.45, QColor(255, 255, 255, 0))
    sheen.setColorAt(1.0, QColor(0, 0, 0, 70))
    p.fillRect(QRectF(0, 0, w, h), sheen)
    glow = QRadialGradient(FLOWER_AT, 460)
    glow.setColorAt(0.0, QColor(accent.red(), accent.green(), accent.blue(), 64))
    glow.setColorAt(0.55, QColor(accent.red(), accent.green(), accent.blue(), 20))
    glow.setColorAt(1.0, QColor(accent.red(), accent.green(), accent.blue(), 0))
    p.fillRect(QRectF(0, 0, w, h), glow)
    rest = QRadialGradient(QPointF(FLOWER_AT.x() + 10, FLOWER_AT.y() + 26), 250)  # the flower rests on the card
    rest.setColorAt(0.0, QColor(0, 0, 0, 120))
    rest.setColorAt(0.7, QColor(0, 0, 0, 40))
    rest.setColorAt(1.0, QColor(0, 0, 0, 0))
    p.fillRect(QRectF(0, 0, w, h), rest)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(accent.red(), accent.green(), accent.blue(), 16))
    for x, y, turn, long in ((w - 30, 40, 200, 230), (w - 120, 0, 150, 170), (20, h - 10, 20, 250), (150, h + 10, -30, 180)):
        p.save()
        p.translate(x, y)
        p.rotate(turn)
        p.drawPath(_leaf(long, long * 0.42))
        p.restore()
    p.restore()
    p.setBrush(Qt.BrushStyle.NoBrush)  # the card's edge: a dark line, the look's colour, and a lit inner line
    p.setPen(QPen(QColor(0, 0, 0, 90), 6))
    p.drawPath(card)
    rim = QLinearGradient(0, 0, 0, h)
    rim.setColorAt(0.0, QColor(accent.lighter(135).red(), accent.lighter(135).green(), accent.lighter(135).blue(), 150))
    rim.setColorAt(1.0, QColor(accent.red(), accent.green(), accent.blue(), 60))
    p.setPen(QPen(rim, 3))
    p.drawPath(card)

    title = str(settings.get("title") or "Word Bloom")
    from PySide6.QtGui import QFontMetricsF

    size = fitted(title, 52, 440, QFont.Weight.Black)
    text(QRectF(48, 33, 460, 70), title, size, QColor(0, 0, 0, 110), weight=QFont.Weight.Black)
    text(QRectF(48, 30, 460, 70), title, size, accent, weight=QFont.Weight.Black)
    if v.get("level"):
        after = 48 + QFontMetricsF(font(size, QFont.Weight.Black)).horizontalAdvance(title) + 22
        if v.get("boss") or v.get("daily") or v.get("practice"):  # a boss level wears a gold tag; Daily, Practice own
            tag = say("PRACTICE") if v.get("practice") else say("DAILY BLOOM") if v.get("daily") else \
                say("BOSS LEVEL {number}", number=v["level"])
            wide = QFontMetricsF(font(24, QFont.Weight.Black)).horizontalAdvance(tag) + 32
            pill = QRectF(after, 50, wide, 40)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(0, 0, 0, 80))
            p.drawRoundedRect(pill.translated(0, 3), 20, 20)
            tone = QColor(PRACTICE) if v.get("practice") else QColor(DAILY) if v.get("daily") else gold
            enamel = QLinearGradient(pill.topLeft(), pill.bottomLeft())  # an enamel badge: lit above, deeper below
            enamel.setColorAt(0.0, tone.lighter(118))
            enamel.setColorAt(0.5, tone)
            enamel.setColorAt(1.0, tone.darker(125))
            p.setBrush(enamel)
            p.drawRoundedRect(pill, 20, 20)
            p.setBrush(QColor(255, 255, 255, 70))
            p.drawRoundedRect(QRectF(pill.x() + 10, pill.y() + 4, pill.width() - 20, 9), 4.5, 4.5)
            text(pill, tag, 24, QColor("#2b2108"), Qt.AlignmentFlag.AlignCenter, weight=QFont.Weight.Black)
        else:
            text(QRectF(after, 40, 200, 60), say("Level {number}", number=v["level"]), 30,
                 QColor(text_color.red(), text_color.green(), text_color.blue(), 200), weight=QFont.Weight.DemiBold)
    if v.get("rows") is not None:
        count = say("{found} of {all} found", found=v["found"], all=len(v["rows"]))
        right = count + (f" · {say('{time} left', time=v['left'])}" if v.get("left") else "")
        rush = bool(v.get("rush")) and v.get("state") == "playing"
        if v.get("idle") and v.get("state") == "playing":
            right = f"{count} · {say('waiting for a guess')}"
        if rush:
            right = f"{say('Double Leaves!')} · {right}"
        secs = v.get("secs")
        hurry = QColor("#ff7a6b") if secs is not None and secs <= 10 else gold if rush or (secs is not None and secs <= 30) \
            else text_color
        status = QRectF(48, 94, w - 96, 44) if tall else QRectF(640, 36, w - 640 - 48, 60)  # tall: a line of its own
        text(status, right, fitted(right, 28, status.width()), hurry if v.get("state") == "playing" else text_color,
             Qt.AlignmentFlag.AlignLeft if tall else Qt.AlignmentFlag.AlignRight)

        # the goal bar: the share of Leaves found, a mark at the goal
        bar = QRectF(48, 150 if tall else 112, w - 96, 16)
        groove = QLinearGradient(bar.topLeft(), bar.bottomLeft())  # a groove cut into the card
        groove.setColorAt(0.0, QColor(0, 0, 0, 130))
        groove.setColorAt(1.0, QColor(0, 0, 0, 60))
        p.setPen(QPen(QColor(255, 255, 255, 26), 1.5))
        p.setBrush(groove)
        p.drawRoundedRect(bar, 8, 8)
        p.setPen(Qt.PenStyle.NoPen)
        share = min(1.0, v["earned"] / max(1, v["total"]))
        if share > 0:
            tone = accent if v["earned"] < v["goal"] else gold
            filled = QRectF(bar.x() + 2, bar.y() + 2, max(14, bar.width() * share - 4), bar.height() - 4)
            sap = QLinearGradient(filled.topLeft(), filled.bottomLeft())  # filled like a glass tube of sap
            sap.setColorAt(0.0, tone.lighter(130))
            sap.setColorAt(0.5, tone)
            sap.setColorAt(1.0, tone.darker(140))
            p.setBrush(sap)
            p.drawRoundedRect(filled, 6, 6)
            p.setBrush(QColor(255, 255, 255, 90))
            p.drawRoundedRect(QRectF(filled.x() + 5, filled.y() + 2, filled.width() - 10, 3), 1.5, 1.5)
        mark = bar.x() + bar.width() * v["goal"] / max(1, v["total"])
        p.setBrush(QColor(0, 0, 0, 90))
        p.drawEllipse(QPointF(mark + 1, bar.center().y() + 3), 14, 14)
        coin = QRadialGradient(QPointF(mark - 4, bar.center().y() - 5), 20)  # the goal: a gold coin on the bar
        coin.setColorAt(0.0, gold.lighter(140))
        coin.setColorAt(0.6, gold)
        coin.setColorAt(1.0, gold.darker(150))
        p.setPen(QPen(gold.darker(170), 1.5))
        p.setBrush(coin)
        p.drawEllipse(QPointF(mark, bar.center().y()), 13, 13)
        text(QRectF(mark - 13, bar.center().y() - 13, 26, 26), "★", 17, QColor("#1b1b12"), Qt.AlignmentFlag.AlignCenter)

        fresh = v.get("fresh") or {}
        tips = bool(v.get("tips")) and bool(settings.get("first_letters", True)) and v.get("state") == "playing"
        rows_at = QRectF(48, 672, w - 96, 380) if tall else QRectF(48, 156, 700, 470)
        _paint_rows(p, v["rows"], rows_at, text, fitted, accent, gold, box_dark, text_color, fresh, tips, tall,
                    say=say)
        wobble = v.get("wobble") if v.get("state") == "playing" else None
        p.save()
        if wobble is not None:  # a near miss: the flower shakes its head
            p.translate(FLOWER_AT)
            p.rotate((7.0, -6.0, 4.0, -2.0)[min(3, int(wobble))])
            p.translate(-FLOWER_AT.x(), -FLOWER_AT.y())
        elif v.get("idle") and v.get("state") == "playing":  # chat is quiet: the flower sways while it waits
            p.translate(FLOWER_AT)
            p.rotate(3.0 if v.get("sway") else -3.0)
            p.translate(-FLOWER_AT.x(), -FLOWER_AT.y())
        if tall:  # more room above the words: a bigger flower
            p.translate(FLOWER_AT)
            p.scale(TALL_FLOWER, TALL_FLOWER)
            p.translate(-FLOWER_AT.x(), -FLOWER_AT.y())
        _paint_flower(p, v, FLOWER_AT, text, petal, gold, box_dark, accent, set("".join(fresh)), say, fitted)
        p.restore()
        if v.get("bonus") and v.get("tip") is None:
            count = int(v["bonus"])
            tally = say("+1 bonus word") if count == 1 else say("+{count} bonus words", count=count)
            if tall:  # under this round's top finders, beside the flower
                text(QRectF(580, 200 + 3 * 36 + 12, w - 628, 40), tally, 22, accent)
            else:
                text(QRectF(548, h - 84, 200, 50), tally, 22, accent, Qt.AlignmentFlag.AlignRight)

        # this round's top finders, above the flower
        left, right = (580, w - 48) if tall else (800, w - 48)  # tall: beside the flower
        for i, (name, leaves, place, *roll) in enumerate(v.get("top") or []):
            y = (200 if tall else 150) + i * 36
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(PLACE_COLORS.get(place, "#8fd16a")))
            p.drawRoundedRect(QRectF(left, y + 13, 12, 12), 3, 3)
            room = float(right - left - 132)
            if roll and roll[0]:  # three finds this level: on a roll
                room -= 104
                pill = QRectF(right - 204, y + 6, 96, 24)
                p.setBrush(QColor(gold.red(), gold.green(), gold.blue(), 44))
                p.setPen(QPen(gold, 1.5))
                p.drawRoundedRect(pill, 12, 12)
                text(pill, say("ON A ROLL"), 13, gold, Qt.AlignmentFlag.AlignCenter, weight=QFont.Weight.Black)
            text(QRectF(left + 22, y, room, 34), f"{i + 1}. {name}", max(15, fitted(f"{i + 1}. {name}", 24, room)),
                 text_color)
            text(QRectF(right - 112, y, 112, 34), f"{leaves}", 24, accent, Qt.AlignmentFlag.AlignRight)

    hint = (v.get("lines") or [""])[-1] if v.get("state") == "playing" and v.get("lines") else ""
    bottom_room = w - 96 if tall else 490 if v.get("bonus") and v.get("tip") is None else 700
    # the streamer's own Bottom Line shows as typed; the one it comes with follows the game's language
    bottom = hint if hint and v.get("news") else say(str(settings.get("hint") or HINT_LINE))
    tip = v.get("tip") if v.get("state") == "playing" else None
    if tip is not None:  # a newcomer chatted: how to play, in a banner where the bottom line is
        words = say("New here? Type a word made from the petals, like {word}", word=tip) if tip else \
            say("New here? Type a word made from the petals")
        size = fitted(words, 26, bottom_room - 84)
        wide = QFontMetricsF(font(size)).horizontalAdvance(words) + 84
        banner = QRectF(44, h - 88, wide, 54)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(accent)
        p.drawRoundedRect(banner, 27, 27)
        bubble = QPainterPath()  # a little speech bubble
        bubble.addRoundedRect(QRectF(banner.x() + 18, banner.y() + 14, 34, 22), 8, 8)
        bubble.moveTo(banner.x() + 26, banner.y() + 34)
        bubble.lineTo(banner.x() + 24, banner.y() + 44)
        bubble.lineTo(banner.x() + 36, banner.y() + 34)
        p.fillPath(bubble, QColor("#13201a"))
        text(QRectF(banner.x() + 64, banner.y(), wide - 76, 54), words, size, QColor("#13201a"))
    else:
        text(QRectF(48, h - 84, bottom_room, 50), bottom, fitted(bottom, 28, bottom_room), QColor(text_color.red(),
             text_color.green(), text_color.blue(), 220), weight=QFont.Weight.DemiBold)

    if v.get("reveal") is not None:  # time's up: the missed words show on the board before the result covers it
        note = QRectF(48, h - 88, min(700, w - 96), 56)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(MISSED))  # solid: it takes the bottom line's place
        p.drawRoundedRect(note, 18, 18)
        words = say("Time's up! Here's what was left to find")
        text(note, words, fitted(words, 28, note.width() - 40), QColor("#1d1420"), Qt.AlignmentFlag.AlignCenter,
             weight=QFont.Weight.Black)
    elif v.get("result") is not None or v.get("state") in ("paused", "stopped", "ended"):
        p.fillPath(card, QColor(8, 12, 10, 150))  # the board steps back behind the panel
        _paint_result(p, v, text, fitted, accent, gold, text_color, (w, h), say)
    p.end()
    return image


def _leaf(long: float, wide: float):
    """A leaf (or a petal) lying along x from 0 to `long`, `wide` across at its fullest."""
    from PySide6.QtGui import QPainterPath

    path = QPainterPath()
    path.moveTo(0, 0)
    path.cubicTo(long * 0.3, -wide * 0.72, long * 0.82, -wide * 0.62, long, 0)
    path.cubicTo(long * 0.82, wide * 0.62, long * 0.3, wide * 0.72, 0, 0)
    return path


def _paint_rows(p, rows, area, text, fitted, accent, gold, box_dark, text_color, fresh=None, tips=False,
               middle=False, *, say) -> None:
    """The word rows in columns, short words first: filled ones show the word and who found it. A word found a
    moment ago (`fresh`: word -> step) pops and its Leaves float up; with `tips`, a hidden word shows its first
    letter. middle: the rows sit in the middle of the area, top to bottom (the tall card)."""
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QFont, QLinearGradient, QPen

    if not rows:
        return
    fresh = fresh or {}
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
    if middle:
        most = max(len(g) for g in groups)
        area = QRectF(area.x(), area.y() + max(0.0, (area.height() - most * (size + 10) + 10) / 2), area.width(),
                      area.height())
    widths = [max(len(w) for w, *_ in g) * (size + 6) + NAME_W for g in groups]
    x = area.x()
    for group, width in zip(groups, widths):
        for i, (word, name, place, found, bloom, *more) in enumerate(group):
            golden = bool(more[0]) if more else False
            leaves = int(more[1]) if len(more) > 1 else len(word) * (2 if bloom else 1)
            missed = bool(more[2]) if len(more) > 2 else False  # nobody found it: shown when time ran out
            hint = more[3] if len(more) > 3 and more[3] and not found and not missed else None  # (places, whose)
            shiny = bloom or golden
            y = area.y() + i * (size + 10)
            step = fresh.get(word)
            pop = (1.22, 1.14, 1.08, 1.04, 1.02, 1.0)[min(5, step)] if step is not None else 1.0
            for j, letter in enumerate(word):
                box = QRectF(x + j * (size + 6), y, size, size)
                if pop != 1.0:
                    grow = size * (pop - 1) / 2
                    box = box.adjusted(-grow, -grow, grow, grow)
                held = box.adjusted(-box.width() * 0.1, -box.height() * 0.1, box.width() * 0.1, box.height() * 0.1)
                if found:  # a real tile dropped into its hollow: cream wood, gold for the bloom and golden words
                    _draw_art(p, "tile-gold" if shiny else "tile", held)
                    text(box.translated(0, 1), letter.upper(), size * 0.6 * pop, QColor(255, 255, 255, 120),
                         Qt.AlignmentFlag.AlignCenter, weight=QFont.Weight.Black)
                    text(box, letter.upper(), size * 0.6 * pop, QColor("#3a2606") if shiny else QColor("#1f3324"),
                         Qt.AlignmentFlag.AlignCenter, weight=QFont.Weight.Black)
                elif missed:
                    _draw_art(p, "tile", held, MISSED_TILE)
                    text(box, letter.upper(), size * 0.6, QColor("#33203c"), Qt.AlignmentFlag.AlignCenter,
                         weight=QFont.Weight.Black)
                else:
                    r = size * 0.2  # an empty hollow: dark inside, shaded under its top edge, lit along the bottom
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(QColor(255, 255, 255, 46))
                    p.drawRoundedRect(box.translated(0, 2), r, r)
                    hollow = QLinearGradient(box.topLeft(), box.bottomLeft())
                    hollow.setColorAt(0.0, QColor(14, 20, 17, 255))
                    hollow.setColorAt(0.3, QColor(40, 53, 46, 255))
                    hollow.setColorAt(1.0, QColor(60, 78, 68, 255))
                    p.setPen(QPen(QColor(255, 255, 255, 38), 1.5))
                    p.setBrush(hollow)
                    p.drawRoundedRect(box, r, r)
                    if hint and j in hint[0]:  # a bought hint's letter
                        text(box, letter.upper(), size * 0.6, QColor(HINT), Qt.AlignmentFlag.AlignCenter,
                             weight=QFont.Weight.Black)
                    elif tips and j == 0:
                        text(box, letter.upper(), size * 0.55,
                             QColor(text_color.red(), text_color.green(), text_color.blue(), 120),
                             Qt.AlignmentFlag.AlignCenter, weight=QFont.Weight.Black)
                edge = gold if step is not None or (shiny and not found) else QColor(HINT) if hint and hint[1] else None
                if edge is not None:  # just found, still to find and golden, or one viewer's alone for now
                    p.setPen(QPen(edge, 3.5 if step is not None else 2.5))
                    p.setBrush(Qt.BrushStyle.NoBrush)
                    p.drawRoundedRect(box.adjusted(1, 1, -1, -1), size * 0.2, size * 0.2)
            after = x + len(word) * (size + 6) + 4
            if found and name:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(PLACE_COLORS.get(place, "#8fd16a")))
                p.drawRoundedRect(QRectF(after, y + size / 2 - 6, 12, 12), 3, 3)
                label = f"{name} +{leaves}"
                room = width - (after - x) - 18
                text(QRectF(after + 18, y, room, size), label, fitted(label, min(22, size * 0.45), room),
                     gold if step is not None else QColor(text_color.red(), text_color.green(), text_color.blue(), 220))
                if step is not None:  # its Leaves float up and fade
                    rise = QColor(gold)
                    rise.setAlpha(max(0, 255 - step * 45))
                    text(QRectF(after + 18, y - 14 - step * 7, 120, 30), f"+{leaves}",
                         min(30, size * 0.6), rise)
                    p.setPen(Qt.PenStyle.NoPen)
                    for k in range(6):  # a little burst round the row's end
                        turn = k * math.pi / 3 + 0.4
                        reach = 10 + step * 9
                        p.setBrush(rise)
                        p.drawEllipse(QPointF(after - 4 + reach * math.cos(turn), y + size / 2 + reach * math.sin(turn)),
                                      max(1.0, 5 - step * 0.8), max(1.0, 5 - step * 0.8))
            elif hint and hint[1]:  # locked: only the viewer who bought the hint can answer it for now
                label = say("only {name}", name=hint[1])
                room = width - (after - x) - 6
                text(QRectF(after + 4, y, room, size), label,
                     max(min(14, size * 0.42), fitted(label, min(20, size * 0.42), room)), QColor(HINT))
            elif missed:
                label = say("missed")
                text(QRectF(after + 4, y, 90, size), label, fitted(label, min(18, size * 0.4), 90), QColor(MISSED))
            elif shiny:  # what the word is worth (harder words give more), the golden and bloom words starred
                text(QRectF(after + 4, y, 90, size), f"★ +{leaves}", min(22, size * 0.45), gold)
            else:
                text(QRectF(after + 4, y, 90, size), f"+{leaves}", min(20, size * 0.42),
                     QColor(text_color.red(), text_color.green(), text_color.blue(), 95))
        x += width + 20


ART = word_bloom.WORDS_FILE.parent  # petal, bud, leaf, core and tile pictures (tools/word_bloom_art renders them)
ART_MARGIN = 0.06  # see-through room round the petal, bud and leaf pictures, as a share of their length
_ART: dict[tuple, Any] = {}  # (name, tint, width in pixels) -> QImage
_ART_MOST = 120


def _art(name: str, tint: str = "", width: int = 0):
    """The picture `name` (rendered with real light, near white where a look colours it), multiplied by `tint`
    and scaled to `width` pixels. Each is made once and kept, so a paint only copies pixels."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QColor, QImage

    key = (name, tint, width)
    image = _ART.get(key)
    if image is not None:
        return image
    if width:
        full = _art(name, tint)
        image = full.scaled(width, max(1, round(full.height() * width / full.width())),
                            Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
    else:
        image = QImage(str(ART / f"{name}.webp")).convertToFormat(QImage.Format.Format_RGBA8888)
        if image.isNull():  # the picture is missing: nothing is drawn rather than a crash mid-stream
            image = QImage(8, 8, QImage.Format.Format_RGBA8888)
            image.fill(Qt.GlobalColor.transparent)
        if tint:
            c = QColor(tint)
            pixels = np.frombuffer(image.bits(), np.uint8).reshape(image.height(), image.bytesPerLine())
            rgba = pixels[:, :image.width() * 4].reshape(image.height(), image.width(), 4)
            for i, share in enumerate((c.red(), c.green(), c.blue())):
                rgba[..., i] = (rgba[..., i].astype(np.uint16) * share // 255).astype(np.uint8)
        image = image.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
    while len(_ART) >= _ART_MOST:
        _ART.pop(next(iter(_ART)))
    _ART[key] = image
    return image


def _draw_art(p, name: str, rect, tint: str = "") -> None:
    """Draw a picture into rect at the painter's real size (to the nearest 8 pixels, so a pop reuses pictures)."""
    from PySide6.QtCore import QRectF

    t = p.worldTransform()
    most = _art(name, tint).width()
    width = min(most, max(8, math.ceil(rect.width() * math.hypot(t.m11(), t.m12()) / 8) * 8))
    image = _art(name, tint, 0 if width >= most else width)
    p.drawImage(rect, image, QRectF(0, 0, image.width(), image.height()))


def _petal_half(u: float) -> float:
    """Half a petal's width (0-1) at u along it; tools/word_bloom_art/render.py shapes the picture the same way."""
    return math.sin(math.pi * u ** 1.35) ** 0.6 if 0 < u < 1 else 0.0


def _bud_half(u: float) -> float:
    return math.sin(math.pi * u ** 1.5) ** 0.75 if 0 < u < 1 else 0.0


def _outline(half, long: float, wide: float):
    """The outline of a petal picture lying along x from 0 to `long`: for its shadow and a gold rim."""
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QPainterPath, QPolygonF

    top = [(long * i / 28, half(i / 28) * wide / 2) for i in range(29)]
    path = QPainterPath()
    path.addPolygon(QPolygonF([QPointF(x, -y) for x, y in top] + [QPointF(x, y) for x, y in reversed(top)]))
    path.closeSubpath()
    return path


def _lying(long: float, wide: float):
    """Where a petal-like picture goes for a shape `long` by `wide` along x (the picture has room round it)."""
    from PySide6.QtCore import QRectF

    m = ART_MARGIN * long
    return QRectF(-m, -wide / 2 - m, long + 2 * m, wide + 2 * m)


def _shade(color, share: float) -> str:
    """color with its light scaled by share, as #rrggbb (a tint for _art)."""
    return "#%02x%02x%02x" % tuple(max(0, min(255, round(v * share))) for v in (color.red(), color.green(), color.blue()))


def _paint_flower(p, v, centre, text, petal, gold, box_dark, accent, lit, say, fitted) -> None:
    """The bloom: a petal for each letter round a golden middle, green leaves between them, and the hidden petal
    as a closed bud. Petals whose letters were just used (`lit`) swell and brighten. The petals, leaves and middle
    are pictures with real light on them, coloured to the look."""
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QPen

    letters = v.get("letters") or []
    count = max(1, len(letters))
    inner, long = 44.0, 172.0
    wide = min(150.0, 2 * (inner + long * 0.55) * math.sin(math.pi / count) * 0.94)
    p.setPen(Qt.PenStyle.NoPen)
    turned = p.worldTransform()
    spin = math.degrees(math.atan2(turned.m12(), turned.m11()))  # a swaying flower's shadows still fall down-right

    def shadow(shape, turn: float, reach: float = 7.0) -> None:
        fall = math.radians(55 - turn - spin)
        for k, alpha in ((1.0, 26), (0.62, 30), (0.3, 34)):  # three soft steps, darkest nearest the petal
            p.setBrush(QColor(0, 0, 0, alpha))
            p.drawPath(shape.translated(reach * k * math.cos(fall), reach * k * math.sin(fall)))

    leaf_long, leaf_wide = inner + long * 0.98, wide * 0.5
    leaf_tint = _shade(accent, 0.92)
    for i in range(count):  # the leaves peeping out between the petals
        turn = -90 + (i + 0.5) * 360 / count
        p.save()
        p.translate(centre)
        p.rotate(turn)
        _draw_art(p, "leaf", _lying(leaf_long, leaf_wide), leaf_tint)
        p.restore()
    for i, letter in enumerate(letters):
        hidden = letter == "?"
        glowing = not hidden and letter in lit
        faded = i == v.get("trick", -1)
        turn = -90 + i * 360 / count
        p.save()
        p.translate(centre)
        p.rotate(turn)
        p.translate(inner * 0.4, 0)
        if faded:
            p.setOpacity(0.32)
        if glowing:
            p.scale(1.07, 1.07)
        p.setPen(Qt.PenStyle.NoPen)
        if hidden:
            across = wide * 0.74
            shadow(_outline(_bud_half, long * 0.96, across), turn)
            _draw_art(p, "bud", _lying(long * 0.96, across), _shade(accent, 0.46))
        else:
            shape = _outline(_petal_half, long, wide)
            shadow(shape, turn)
            _draw_art(p, "petal", _lying(long, wide), _shade(petal, 1.0) if not glowing else _shade(petal.lighter(112), 1.0))
            if glowing or v.get("boss"):
                p.setPen(QPen(gold, 3.5 if glowing else 2.5))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawPath(shape)
        p.restore()
        angle = -math.pi / 2 + i * 2 * math.pi / count
        reach = inner * 0.4 + long * 0.62
        at = QPointF(centre.x() + reach * math.cos(angle), centre.y() + reach * math.sin(angle))
        size = min(64.0, wide * 0.5)
        ink = QColor(petal.darker(420))  # the letter in the petal's own deep shade
        ink.setHsv(max(0, ink.hue()), min(255, ink.saturation() + 60), min(ink.value(), 70))
        if faded:
            ink.setAlpha(90)
        box = QRectF(at.x() - 60, at.y() - 50, 120, 100)
        if hidden:
            text(box, "?", size, accent.lighter(125), Qt.AlignmentFlag.AlignCenter)
        else:
            text(box.translated(0, 1.5), letter.upper(), size, QColor(255, 255, 255, 110), Qt.AlignmentFlag.AlignCenter)
            text(box, letter.upper(), size, ink, Qt.AlignmentFlag.AlignCenter)
    core = QRectF(centre.x() - 72, centre.y() - 72, 144, 144)
    _draw_art(p, "core", QRectF(centre.x() - 90, centre.y() - 90, 180, 180))  # the dome is 0.8 of its picture
    ink = QColor("#3a2606")
    text(QRectF(core.x(), core.y() + 26, core.width(), 30), say("Goal"), fitted(say("Goal"), 21, 116), ink, Qt.AlignmentFlag.AlignCenter)
    text(QRectF(core.x(), core.y() + 52, core.width(), 40), f"{v.get('earned', 0)}/{v.get('goal', 0)}", 31,
         ink, Qt.AlignmentFlag.AlignCenter)
    text(QRectF(core.x(), core.y() + 88, core.width(), 28), say("Leaves"), 18, ink, Qt.AlignmentFlag.AlignCenter)


def _paint_result(p, v, text, fitted, accent, gold, text_color, shape: tuple[int, int],
                  say) -> None:
    """Between levels (or paused): a panel over the board with how the level went and what's next."""
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QFontMetricsF, QLinearGradient, QPainterPath, QPen

    w, h = shape
    panel = QRectF(60, (h - 400) / 2, w - 120, 400) if h > w else QRectF(240, 170, w - 480, 400)
    path = QPainterPath()
    path.addRoundedRect(panel, 36, 36)
    p.setPen(Qt.PenStyle.NoPen)
    for grow, alpha in ((18, 22), (11, 34), (5, 48)):  # the panel's soft shadow on the board
        p.setBrush(QColor(0, 0, 0, alpha))
        p.drawRoundedRect(panel.adjusted(-grow, -grow + 8, grow, grow + 8), 36 + grow, 36 + grow)
    lacquer = QLinearGradient(panel.topLeft(), panel.bottomLeft())  # dark lacquer, lit from above
    lacquer.setColorAt(0.0, QColor(38, 50, 44, 250))
    lacquer.setColorAt(0.5, QColor(20, 28, 24, 250))
    lacquer.setColorAt(1.0, QColor(12, 17, 15, 250))
    p.fillPath(path, lacquer)
    p.setBrush(Qt.BrushStyle.NoBrush)
    trim = QLinearGradient(panel.topLeft(), panel.bottomRight())  # a gold trim that catches the light
    trim.setColorAt(0.0, gold.lighter(135))
    trim.setColorAt(0.5, gold.darker(120))
    trim.setColorAt(1.0, gold.lighter(110))
    p.setPen(QPen(trim, 4))
    p.drawPath(path)
    p.setPen(QPen(QColor(gold.red(), gold.green(), gold.blue(), 70), 1.5))
    p.drawRoundedRect(panel.adjusted(9, 9, -9, -9), 28, 28)
    result = v.get("result")
    if result is None:
        paused = v.get("state") == "paused"
        head = say("Paused") if paused else "Word Bloom"
        text(QRectF(panel.x(), panel.y() + 110, panel.width(), 70), head, 52, gold, Qt.AlignmentFlag.AlignCenter)
        number = v.get("number", 1)
        after = (say("Level {number} carries on soon", number=v.get("level") or number) if v.get("rows") is not None
                 else say("Level {number} is next", number=number)) if paused else \
            say("A new game starts when the streamer says") if v.get("state") == "ended" else \
            say("Level {number} starts when you go live", number=number)
        text(QRectF(panel.x(), panel.y() + 200, panel.width(), 50), after, fitted(after, 30, panel.width() - 60),
             text_color, Qt.AlignmentFlag.AlignCenter)
        return
    stars = result["stars"]
    burst = result.get("burst")  # the first moments after a pass: 0, 1, 2 ... (None once settled)
    spread = 1.0 if burst is None else min(1.0, (burst + 1) / 7)
    if stars:  # petals burst from the middle of a passed level's panel and settle at its sides
        bits = random.Random(int(result["number"]) * 31 + stars)
        p.save()
        p.setClipPath(path)
        p.setPen(Qt.PenStyle.NoPen)
        middle = panel.center()
        for _ in range(14 * stars):
            side = bits.random() < 0.5
            x = panel.x() + (bits.uniform(0, 0.13) if side else bits.uniform(0.87, 1.0)) * panel.width()
            y = panel.y() + bits.random() * panel.height()
            color = bits.choice(("#f5c6d6", "#f2b84b", "#8fd16a", "#6bc5f2", "#b18cf2"))
            turn = bits.uniform(0, 360)
            p.save()
            p.translate(middle.x() + (x - middle.x()) * spread, middle.y() + (y - middle.y()) * spread)
            p.rotate(turn + (1 - spread) * 220)
            p.scale(0.4 + 0.6 * spread, 0.4 + 0.6 * spread)
            _draw_art(p, "petal", _lying(30, 20), color)  # real petals, small
            p.restore()
        p.restore()
    boss = bool(result.get("boss"))
    over = bool(result.get("over"))
    number = result["number"]
    head = say("Practice over") if result.get("practice") else \
        say("Game ended" if result.get("ended") else "Game over") if over else \
        say("Daily Bloom done!" if stars else "Daily Bloom: time's up!") if result.get("daily") else \
        say("Boss level {number} beaten!" if boss else "Level {number} passed!", number=number) if stars \
        else say("Time's up!")
    text(QRectF(panel.x(), panel.y() + 24, panel.width(), 70), head, fitted(head, 50, panel.width() - 60),
         gold if stars else accent, Qt.AlignmentFlag.AlignCenter)
    for i in range(3):  # the stars fly in one after another, each landing with a little bounce
        centre = panel.x() + panel.width() / 2 + (i - 1) * 76
        won = i < stars
        since = None if burst is None or not won else burst - i * 2
        if since is not None and since < 0:
            won = False  # not here yet: its empty place shows
        grow = 1.0 if since is None or since < 0 else (1.7, 1.3, 1.1)[since] if since < 3 else 1.0
        color = gold if won else QColor(gold.red(), gold.green(), gold.blue(), 70)
        text(QRectF(centre - 60, panel.y() + 90, 120, 72), "★" if won else "☆", 54 * grow, color,
             Qt.AlignmentFlag.AlignCenter)
    count = say("{found} of {all} found", found=result["found"], all=result["rows"])
    found = f"{count} · {say('the bloom word was {word}', word=result['root'])}"
    if over and not result.get("practice"):  # a practice round borrows a level: nobody climbed to it
        found = f"{say('Reached level {number}', number=number)} · {found}"
    if result.get("pass_bonus") and stars:
        found = f"{count} · {result['root']} · {say('+{leaves} Leaves a word', leaves=result['pass_bonus'])}"
    if result.get("doubled"):
        found = f"{found} · {say('Leaves doubled')}" if result.get("pass_bonus") else \
            f"{count} · {result['root']} · {say("everyone's Leaves doubled")}"
    text(QRectF(panel.x() + 20, panel.y() + 162, panel.width() - 40, 40), found, fitted(found, 26, panel.width() - 40),
         text_color, Qt.AlignmentFlag.AlignCenter)
    y = panel.y() + 206
    for i, (name, leaves, _place, *_more) in enumerate(result["top"]):
        if i == 0:  # the level's top finder, large
            line = f"{name}  {leaves}"
            size = fitted(line, 38, panel.width() - 220)
            wide = QFontMetricsF(_font_of(p, size)).horizontalAdvance(line)
            left = panel.x() + (panel.width() - wide) / 2
            for at, turn in ((left - 16, 200), (left + wide + 16, -20)):  # a gold leaf either side of the name
                p.save()
                p.translate(at, y + 26)
                p.rotate(turn)
                _draw_art(p, "leaf", _lying(36, 17), "#f2b84b")
                p.restore()
            text(QRectF(panel.x(), y, panel.width(), 50), line, size, gold, Qt.AlignmentFlag.AlignCenter)
            y += 52
        else:
            line = f"{i + 1}. {name}  {leaves}"
            text(QRectF(panel.x(), y, panel.width(), 32), line, 24, accent, Qt.AlignmentFlag.AlignCenter)
            y += 32
    wait = None if result.get("wait") is None else word_bloom.clock(result["wait"])
    after = say("Level {number} in {time}", number=result["next"], time=wait) if wait is not None else \
        say("Level {number} starts when the streamer says", number=result["next"])
    if result.get("daily"):
        after = f"{say('Same letters on every stream today')} · {after}"
    if result.get("practice"):
        after = say("Practice round: nothing was saved")
    elif over:
        after = say("New game in {time}", time=wait) if wait is not None else \
            say("A new game starts when the streamer says")
    text(QRectF(panel.x(), panel.y() + panel.height() - 62, panel.width(), 44), after,
         fitted(after, 26, panel.width() - (180 if stars else 60)), text_color,  # clear of the settled petals
         Qt.AlignmentFlag.AlignCenter)


def _font_of(p, size: float):
    from PySide6.QtGui import QFont

    f = QFont(p.font())
    f.setPixelSize(max(1, round(size)))
    return f


# the Preview's level in each language the game plays in: its words (short first), and the petals (one hidden)
SAMPLES = {"en": (("flow", "fowl", "lore", "role", "wolf", "lower", "rowel", "flower"), "rlo?ef"),
           "es": (("elfo", "flor", "lose", "oler", "rose", "roles", "soler", "flores"), "rlo?es"),
           "fr": (("elus", "fers", "fuse", "leur", "rues", "fleur", "refus", "fleurs"), "rlu?es")}


def sample_view(lang: str = "en") -> dict[str, Any]:
    """A level part found, with stand-in viewers (the Preview), in the language picked."""
    lang = lang if lang in SAMPLES else "en"
    words, petals = SAMPLES[lang]
    finds = (("Moplet", "twitch", True, False, False, 4), ("Budling", "kick", True, False, False, 4),
             ("", "", False, False, True, 12), ("Hootlet", "youtube", True, False, False, 4),
             ("", "", False, False, False, 4), ("Fernbeetle", "twitch", True, False, False, 6),
             ("", "", False, False, False, 8), ("", "", False, True, False, 16))
    line = card_words(lang, "{name} found {word} +{leaves}", name="Fernbeetle", word=words[5].upper(), leaves=6)
    return {"state": "playing", "number": 7, "level": 7, "letters": list(petals), "hidden": 3, "lang": lang,
            "rows": [(word, *find) for word, find in zip(words, finds)],
            "earned": 18, "total": 58, "goal": 35, "found": 4, "left": "1:24", "secs": 84, "tips": False,
            "rush": False, "fresh": {}, "lines": [line], "news": True,
            "boss": False, "bonus": 2, "wobble": None, "idle": False, "sway": 0, "tip": None, "more_time": 0,
            "top": [("Fernbeetle", 9, "twitch", True), ("Moplet", 4, "twitch"), ("Budling", 4, "kick")], "result": None}


@register(KIND)
class WordBloomSource(Source):
    label = "Word Bloom"
    defaults = {"command": "bloom", "level_s": word_bloom.LEVEL_S_DEFAULT, "find_wait_s": word_bloom.WAIT_DEFAULT,
                "auto_restart": True, "next_s": word_bloom.NEXT_S_DEFAULT, "stars_skip": True, "only_live": True,
                "first_letters": True, "golden_word": True, "rush": True, "streaks": True, "bonus_words": True,
                "boss_levels": True, "daily_bloom": True, "on_screen": showing.STAY, "sounds": True, "sound_level": 80, "music": False, "music_level": 50,
                "music_track": "rotate", "idle_pause": True, "idle_s": word_bloom.IDLE_S_DEFAULT,
                "difficulty": "normal", "language": "en", "trick_petal": True, "level_run": True, "letter_bonus": True,
                "when_failed": "over", "pass_bonus": word_bloom.PASS_BONUS_DEFAULT,
                "duels": True, "duel_s": word_bloom.DUEL_S_DEFAULT, "duel_most": word_bloom.DUEL_MOST_DEFAULT,
                "buy_hints": True, "bits_hint": True, "hint_cost": word_bloom.HINT_COST_DEFAULT,
                "hint_lock_s": word_bloom.HINT_LOCK_S_DEFAULT,
                "new_viewer_tip": True, "say_milestones": True, "theme": "own",
                "play_twitch": True, "play_youtube": True, "play_kick": True, "play_tiktok": False, "give_leaves": True,
                "share_rounds": False, "monthly_reset": True, "say_levels": True, "say_finds": True, "say_winner": True,
                "level_words": LEVEL_WORDS, "done_words": DONE_WORDS, "winner_words": WINNER_WORDS,
                "title": "Word Bloom", "hint": HINT_LINE,
                "text_color": "#f2f7f3", "card_color": "#151c19", "accent_color": "#8fd16a",
                "petal_color": "#f5c6d6", "font": ""}
    choices = {"on_screen": showing.OVERLAY, "theme": [("own", "Your Own Colors"), *((k, t[0]) for k, t in THEMES.items())],
               "music_track": MUSIC_PICKS,
               "difficulty": [("relaxed", "Relaxed"), ("normal", "Normal"), ("hard", "Hard")],
               "language": list(word_bloom.LANGUAGES.items()),
               "when_failed": [("over", "Game Over"), ("stay", "More Time"), ("again", "New Letters")]}
    ranges = {"duel_s": (15, 300, 5, "s"), "duel_most": (1, 100000, 10, " points"), "hint_cost": (0, 5000, 5, " points"), "hint_lock_s": (10, 300, 5, "s"), "pass_bonus": (0, 20, 1, " leaves"), "idle_s": (30, 1800, 30, "s"), "sound_level": (0, 200, 5, "%"), "music_level": (0, 200, 5, "%"), "level_s": (0, 1800, 15, "s"), "find_wait_s": (0, 120, 1, "s"), "next_s": (3, 300, 1, "s")}
    labels = {"command": "Chat Command", "level_s": "Level Time", "find_wait_s": "Wait After a Find",
              "auto_restart": "Next Level on Its Own", "next_s": "Pause Between Levels", "stars_skip": "Stars Skip Levels",
              "only_live": "Only While Live", "first_letters": "Letters at the End",
              "golden_word": "Golden Word", "rush": "Double at the End",
              "streaks": "On a Roll", "bonus_words": "Bonus Words",
              "difficulty": "Difficulty", "language": "Language", "trick_petal": "Trick Petal", "level_run": "Level Streak",
              "letter_bonus": "Rare Letters",
              "boss_levels": "Boss Levels", "daily_bloom": "Daily Bloom", "on_screen": showing.LABEL, "sounds": "Sounds", "sound_level": "Sound Level",
              "music": "Lofi Music", "music_level": "Music Level", "music_track": "Track",
              "idle_pause": "Pause While Chat Is Quiet",
              "when_failed": "When a Level Isn't Passed",
              "duels": "Duels in Chat", "duel_s": "Duel Time", "duel_most": "Most Points to Put Up",
              "buy_hints": "Hints for Points", "bits_hint": "One Letter for Bits", "hint_cost": "Hint Cost",
              "hint_lock_s": "Buyer's Head Start",
              "pass_bonus": "Pass Bonus", "idle_s": "Quiet For",
              "new_viewer_tip": "How to Play, for New Viewers", "say_milestones": "Milestones", "theme": "Look", "play_twitch": "Twitch", "play_youtube": "YouTube", "play_kick": "Kick", "play_tiktok": "TikTok",
              "give_leaves": "Give Leaves", "monthly_reset": "Reset Board Each Month",
              "share_rounds": "Send Rounds to the Public Global Board",
              "say_levels": "Each Level", "say_finds": "Each Find", "say_winner": "The Month's Winner",
              "level_words": "When a Level Starts", "done_words": "When a Level Ends", "winner_words": "Winner Words",
              "title": "Title", "hint": "Bottom Line", "petal_color": "Petal Color"}
    shows_when = {"duel_s": ("duels", (True,)), "duel_most": ("duels", (True,)), "hint_cost": ("buy_hints", (True,)), "hint_lock_s": ("buy_hints", (True,)),
                  "sound_level": ("sounds", (True,)), "music_level": ("music", (True,)),
                  "music_track": ("music", (True,)), "idle_s": ("idle_pause", (True,)),
                  "accent_color": ("theme", ("own",)), "petal_color": ("theme", ("own",)),
                  "text_color": ("theme", ("own",)), "card_color": ("theme", ("own",)),
                  "next_s": ("auto_restart", (True,)), "level_words": ("say_levels", (True,)),
                  "done_words": ("say_levels", (True,)), "winner_words": ("say_winner", (True,))}
    cards = (
        ("Game", ("level_s", "find_wait_s", "first_letters", "golden_word", "rush", "streaks", "bonus_words", "boss_levels", "daily_bloom", "buy_hints", "hint_cost", "hint_lock_s", "bits_hint", "duels", "duel_s", "duel_most",
                  "idle_pause", "idle_s", "when_failed", "pass_bonus", "new_viewer_tip", "auto_restart", "next_s", "stars_skip", "only_live")),
        ("Chat", ("play_twitch", "play_youtube", "play_kick", "play_tiktok", "command", "give_leaves", "say_levels", "level_words",
                  "done_words", "say_finds", "say_milestones")),
        ("Sound", ("sounds", "sound_level", "music", "music_track", "music_level")),
        ("Board", ("share_rounds", "monthly_reset", "say_winner", "winner_words")),
        ("Card", ("on_screen", "theme", "title", "hint", "accent_color", "petal_color", "text_color", "card_color", "font")),
    )
    # (user 2026-12-27, Petal's plugins10 drawing for the shared pop-up) Quick Start is all a new streamer needs:
    # where chat plays and the command. Then what people do change, a step for each thing it's about. The chat lines,
    # the how-to-play tip and the global board are in More.
    # (user 2026-12-27 "organize the settings properly ... like how we did tier vote"; Petal's wordbloom-settings
    # drawing, "looks good" 21:55Z) short steps, each about one thing, in small named cards; no step scrolls
    step_tabs = {"Quick Start": "Start", "Levels": "Levels", "Extras": "Extras", "Leaves and Hints": "Leaves",
                 "Sound and Chat": "Sound", "Leaderboard": "Board", "Pick a Look": "Look"}
    steps = (("Quick Start", ("difficulty", "language", "command", "on_screen", "only_live", "play_twitch", "play_youtube",
                              "play_kick", "play_tiktok")),
             ("Levels", ("level_s", "idle_pause", "idle_s", "when_failed", "find_wait_s", "auto_restart", "next_s")),
             ("Extras", ("daily_bloom", "boss_levels", "golden_word", "bonus_words", "rush", "streaks", "trick_petal",
                         "level_run", "letter_bonus", "stars_skip", "first_letters")),
             ("Leaves and Hints", ("give_leaves", "pass_bonus", "bits_hint", "buy_hints", "hint_cost", "hint_lock_s",
                                   "duels", "duel_s", "duel_most")),
             ("Sound and Chat", ("sounds", "sound_level", "music", "music_track", "music_level", "new_viewer_tip",
                                 "say_levels", "level_words", "done_words", "say_finds", "say_milestones",
                                 "say_winner", "winner_words")),
             ("Leaderboard", ("monthly_reset", "share_rounds")),
             ("Pick a Look", ("theme", "title", "hint", "accent_color", "petal_color", "text_color", "card_color",
                              "font")))
    long_text = ("level_words", "done_words", "winner_words")
    # each card's name, by the setting that starts it (the first names the step's own card)
    step_bars = {"difficulty": "Quick Start", "play_twitch": "Chat Plays", "level_s": "Clock", "when_failed": "Levels",
                 "daily_bloom": "Extras", "give_leaves": "Leaves", "bits_hint": "Hints", "duels": "Word Duels",
                 "sounds": "Sound", "new_viewer_tip": "Chat Lines"}
    pick_pills = ("difficulty",)  # Relaxed / Normal / Hard as one pill
    # (user 2026-12-27 "sliders are not necessary they can type them in manually") times, prices and counts are typed
    number_only = ("level_s", "idle_s", "find_wait_s", "next_s", "pass_bonus", "hint_cost", "hint_lock_s", "duel_s",
                   "duel_most")
    # picking a Difficulty by hand fills in Level Time; a time typed afterwards stays (Thyme's step cards)
    fills = {"difficulty": {pick: {"level_s": seconds} for pick, seconds in word_bloom.DIFFICULTY_TIME.items()}}
    # (Petal's "games with many settings" rules; Bramble draws these three in the shared frame)
    place_cards = ("play_twitch", "play_youtube", "play_kick", "play_tiktok")  # where chat plays: a small card each
    notes = {"share_rounds": (("share_rounds",), lambda _values: tr(SHARE_NOTE))}
    switch_cards = {"daily_bloom": "calendar", "boss_levels": "swords", "golden_word": "star", "bonus_words": "type",
                    "rush": "stopwatch", "streaks": "bars", "trick_petal": "eye", "level_run": "ribbon",
                    "letter_bonus": "bulb", "stars_skip": "flag", "first_letters": "target"}
    # a chat line whose words can change: Edit Words on its row opens them in the same card
    edit_words = {"say_levels": ("level_words", "done_words"), "say_winner": ("winner_words",)}
    # (user 2026-12-27 "it ask for numbers so having off makes no sense") a number that 0 turns off gets its own
    # switch, the number under it only while it's on (0 stays the saved value for off)
    off_at_zero = {"level_s": ("Level Clock", word_bloom.LEVEL_S_DEFAULT)}
    sleeps = True
    keeps_picture = True
    sharp = True
    own_sprig = (W, H)
    tall_twin = (TALL_W, TALL_H)  # on a vertical canvas: a twin following this one, the flower above the words
    tall_twin_height = TALL_SHARE
    own_sprig_corner = "top_left"
    own_sprig_height = 0.5
    channel_order = painted.Frame.channel_order

    @classmethod
    def sample(cls, settings: dict[str, Any], detail: float = 1.0):
        return paint(sample_view(str(settings.get("language") or "en")), {**cls.defaults, **settings}, detail)

    def __init__(self, source_id: str, settings: dict[str, Any]):
        super().__init__(source_id, settings)
        self._frame = painted.Frame()
        self._card = painted.Aside(self._frame)
        self.status = "ok"
        self._heard = GAME.cues[-1][0] if GAME.cues else 0  # a moment from before this leaf came isn't played
        self._playing: list[list] = []  # [sound, at] playing now (mixer thread)
        self._music_at = 0  # where the loop is (mixer thread)
        self._track = 0  # the track playing, and how many times it has gone round
        self._rounds = 0
        self._music_gain = 0.0  # the loop fades in and out rather than snapping
        self._quiet: np.ndarray | None = None
        if not showing.chat_only(settings):
            word_bloom_sound.warm(bool({**self.defaults, **settings}.get("music")))

    @property
    def follows(self) -> str:
        """The leaf this vertical twin follows ('' for a leaf of its own)."""
        return str(self.settings.get("follows") or "")

    @property
    def size(self) -> tuple[int, int]:
        return (TALL_W, TALL_H) if self.follows else (W, H)

    def _look(self) -> dict[str, Any]:
        """Its settings: a twin shows the game in its leader's look (the leaf that plays, see look_now)."""
        if self.follows:
            return {**self.defaults, **(_STATE.get("settings") or {})}
        return {**self.defaults, **self.settings}

    def update(self, settings: dict[str, Any]) -> None:
        super().update(settings)
        self._card.forget()
        if {**self.defaults, **settings}.get("music") and not showing.chat_only(settings):
            word_bloom_sound.warm(True)

    # Sound (mixer thread) -------------------------------------------------------------------------------------

    def read_block(self, count: int) -> np.ndarray:
        """Its sounds, mixed: each new moment of the game once (GAME.cues), over the lofi loop while a game is on.
        Nothing is made here: a sound not ready yet is skipped (word_bloom_sound.warm makes them on its thread)."""
        unseen = showing.chat_only(self.settings)
        if unseen and GAME.cues:
            self._heard = GAME.cues[-1][0]  # (what went by unheard isn't played once it's shown again)
        if self.follows or unseen:  # a vertical twin is only a picture: its leader plays the sounds, once
            if self._quiet is None or len(self._quiet) != count:
                self._quiet = np.zeros((count, 2), dtype=np.float32)
            return self._quiet
        settings = {**self.defaults, **self.settings}
        cues = GAME.cues
        if cues and cues[-1][0] != self._heard:
            if settings.get("sounds", True):
                level = community.number(settings, "sound_level", 80, 0, 200) / 100
                for seq, name in cues:
                    sound = word_bloom_sound.sfx(name) if seq > self._heard else None
                    if sound is not None:
                        self._playing.append([sound * level if level != 1.0 else sound, 0])
            self._heard = cues[-1][0]
        want = (community.number(settings, "music_level", 50, 0, 200) / 100
                if settings.get("music") and GAME.state != "stopped" and not _STATE["held"] else 0.0)
        pick = str(settings.get("music_track") or "rotate")
        tracks = len(word_bloom_sound.TRACKS)
        turn = (self._rounds >= word_bloom_sound.ROTATE_LOOPS if pick == "rotate"
                else pick.isdigit() and int(pick) % tracks != self._track)
        if turn and want:
            want = 0.0  # fade this track out, then the next comes in
            if self._music_gain == 0.0:
                self._track = (self._track + 1) % tracks if pick == "rotate" else int(pick) % tracks
                self._rounds, self._music_at = 0, 0
        if not self._playing and want == 0.0 and self._music_gain == 0.0:
            if self._quiet is None or len(self._quiet) != count:
                self._quiet = np.zeros((count, 2), dtype=np.float32)
            return self._quiet
        block = np.zeros((count, 2), dtype=np.float32)
        if want or self._music_gain:
            was = self._music_at
            loop, self._music_at = word_bloom_sound.music_block(self._music_at, count, self._track)
            if self._music_at < was:
                self._rounds += 1
            if loop is None:
                self._music_gain = 0.0
            else:
                step = count / (word_bloom_sound.RATE * MUSIC_FADE_S) * max(want, self._music_gain, 0.5)
                gain = min(want, self._music_gain + step) if want > self._music_gain else \
                    max(want, self._music_gain - step)
                block += loop * np.linspace(self._music_gain, gain, count, dtype=np.float32)[:, None]
                self._music_gain = gain
        for playing in self._playing:
            sound, at = playing
            part = sound[at:at + count]
            block[:len(part)] += part
            playing[1] = at + count
        self._playing = [p for p in self._playing if p[1] < len(p[0])][-6:]
        return block

    def sleep(self) -> None:
        self._frame.release()

    def video_frame(self) -> np.ndarray | None:
        settings = self._look()
        if showing.chat_only(settings):
            return showing.nothing(self, *self.size)
        shown = view(time.monotonic()) if GAME.level is not None or _STATE["held"] else sample_waiting()
        key = (_key(shown), repr(sorted(settings.items())), self.detail, self.size)
        return self._card.picture(key, paint, shown, settings, self.detail, self.size)


def sample_waiting() -> dict[str, Any]:
    """Before the first level (not live yet, with Only While Live): the card says it waits."""
    return {"state": "stopped", "number": GAME.number, "lines": [], "result": None}


# Right-click > Preview (user 2026-12-22): this plugin's own moments ---------------------------------------------

moments.add(WordBloomSource, (("level", "Level Being Played"),),
            lambda settings, _moment, _gone, detail, _size: paint(sample_view(str(settings.get("language") or "en")), settings, detail))


# The Leaderboard step in its settings, and Back Up, Restore and Clear Data in the pop-up's foot (user 2026-12-27:
# "a leaderboard within the plugin option", "all data should have a backup or clear option") --------------------

def board_rows() -> list[tuple]:
    """This month's board, best first: who, their Leaves, and the words they found."""
    return [(row.get("name", ""), f"{int(row.get('leaves', 0)):,}", f"{int(row.get('words', 0)):,}")
            for _key, row in BOOK.ranked()]


def past_winners() -> list[tuple]:
    return [(community.month_name(w.get("month", "")), w.get("name", ""), f"{int(w.get('leaves', 0)):,} Leaves")
            for w in reversed(BOOK.winners)]


def reset_month_now() -> None:
    """Reset Now: this month's scores start again (nobody is made the month's winner; best rounds and the level
    the game is on stay)."""
    BOOK.rows = {}
    BOOK.save()
    GAME.changed()


if hasattr(community, "Leaderboard"):  # the shared plugin pop-up draws it
    WordBloomSource.leaderboard = community.Leaderboard("Leaderboard", ("Leaves", "Words"), board_rows, past_winners,
                                                        reset_month_now, files=("word_bloom.json",))
