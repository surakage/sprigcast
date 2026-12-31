"""Lucky Leaf Wheel: spin the wheel, call letters and solve the hidden phrase, played by chat on Twitch, YouTube and Kick.

Add Lucky Leaf Wheel (+ → Plugins → Lucky Leaf Wheel): it gets a sprig of its own with the wheel and the letter board.
Start a game from the leaf's right-click, a hotkey, the Stream Deck or the phone's deck (or a moderator's !wheel
start). A game is a few puzzles; each shows its category and blank tiles.

Everyone Plays (the default): the wheel spins, then chat has a few seconds to type one letter. The letter most of
chat typed is played, and everyone who typed it scores the wedge's value for each time it shows. Anyone can type
!solve and the whole answer at any time: the first right one wins the Solve Bonus and the round. With Lock the Puzzle
to the Solver on, a bare !solve holds the puzzle for that viewer: the letter clock stands still and only their next
line counts, as the whole answer (a wrong solve waits
a little before trying again). The last puzzle is a Speed Round: one spin sets the value, and letters come fast.
Contestants: up to three viewers who typed !join take turns with !spin, a letter, !buy and a vowel, and !solve.
Toss-Up Race: no wheel; letters turn over one by one and the first right !solve wins.

The wheel's wedges: values, Wilt (this round's points wilt away), Nap (no letter this spin), Free Pick and the Golden
Acorn (Leaves for everyone who called a right letter). At the end game points turn into Leaves (Chat Bot points):
1 Leaf for every 10 points, plus a bonus for the top 3. Nobody ever loses Leaves to the wheel.

The puzzles: more than 700 real, published proverbs whose wording comes from Wiktionary (CC BY-SA 4.0, credited on
the card while one is up; store/assets/wheel_puzzle/sayings.txt, each one read through for family streams), and
SprigCast's own pack of everyday phrases, places, foods, animals and things (puzzles.txt, with its source note).
Both ship with the app, so a game never needs the internet, and a saying with one of your blocked chat words never
comes up. Add your own under Your Puzzles: one a line, "Category | ANSWER".

Chat: !wheel (how to play), !wheel score, !solve <answer>; moderators: !wheel start, end, skip, pause, resume, spin.

Apps, the Stream Deck's Run action and the phone's deck: {"do": "wheel.get"}, wheel.start, wheel.end, wheel.spin,
wheel.call (play chat's letter now), wheel.skip, wheel.pause, wheel.resume. Hotkeys under Tools → Hotkeys → Plugins.

Sounds (the Sound tab): the wheel ticks as each peg passes the leaf, a bell for a letter on the board, a soft thud
for one that isn't, Wilt, Nap, a solved puzzle and the end. All are made by SprigCast itself, so they are safe for
streams and saved videos, and each has its own volume.

Light: it reads the chat SprigCast already has once a second, only while the leaf is in your garden. The board is
painted only when something on it changes; the wheel is drawn 30 times a second only for the seconds it turns.

A SprigCast store plugin: add it from Tools → Plugin store.
"""

from __future__ import annotations

import logging
import math
import time
from pathlib import Path
from typing import Any

import numpy as np

from sprigcast import community
from sprigcast import stream_games as sg
from sprigcast import wheel_puzzle as wp
from sprigcast import wheel_puzzle_sound as wps
from sprigcast.chat.feed import CHAT_READERS, FEED
from sprigcast.control.native import ApiError, register_action
from sprigcast.core import moments, painted
from sprigcast.core.source import Source, register
from sprigcast.plugin_hooks import register_hotkeys, register_item_menu

log = logging.getLogger(__name__)

NAME = "Lucky Leaf Wheel"  # (Thyme 2026-12-25) PLUGIN below spells it out: the store reads the header as plain values
PLUGIN = {"id": "wheel_puzzle", "name": "Lucky Leaf Wheel", "version": 86, "adds": "Source",
          "platforms": ("twitch", "youtube", "kick"),
          "works_with": "Chat on Twitch, YouTube and Kick",
          "about": "Spin the wheel, call letters and solve the hidden phrase: chat plays together, you host, and "
                   "viewers earn Leaves.",
          "new": "Every !solve gets an answer in chat: right, wrong, or why it can't count yet. "
                 "Before: A board that lasts: this month's points, games and wins, with !wheel stats and !wheel top. Each game opens with a toss-up for everyone, and a free letter turns when chat goes quiet."}

KIND = "wheel_puzzle"
CHAT_READERS.add(KIND)
W, H = 1280, 720
PLACES = ("twitch", "youtube", "kick")
PLACE_COLORS = {"twitch": "#9146ff", "youtube": "#ff2d48", "kick": "#3ccf12"}
PLACE_NAMES = {"twitch": "Twitch", "youtube": "YouTube", "kick": "Kick"}
MODS = {"moderator", "broadcaster", "owner"}
ART = Path(__file__).parent / "assets" / "wheel_puzzle"
START_WORDS = ("{name} is starting! When the wheel stops, type one letter in chat. Know the answer? Type "
               "!solve and the whole thing.")
JOIN_WORDS = "{name} is starting! Type !join in the next {seconds} seconds for a seat at the wheel."
SOLVED_WORDS = "{who} solved it: {answer}! +{bonus} points."
OVER_WORDS = "{name} is over! {top}"

GAME = wp.Game()
# This month's board, kept between games per Twitch account (user 2026-12-27: wins and points that last): each
# viewer's points and games this month, with their wins; the month's winner is kept when the month turns
BOARD = sg.account_board("wheel_puzzle.json")
VERDICTS = sg.Verdicts()
_STATE: dict[str, Any] = {"seen": None, "version": -1, "settings": {}, "pack": None, "pack_key": None, "played": []}


def _art_folder() -> Path:
    if ART.exists():
        return ART
    from sprigcast import (
        plugin_store,  # installed in the plugins folder: the art stays with SprigCast
    )

    return plugin_store.STORE_DIR / "assets" / "wheel_puzzle"


def _places(settings: dict[str, Any]) -> tuple[str, ...]:
    on = tuple(p for p in PLACES if settings.get(f"play_{p}", True))
    try:
        from sprigcast import chat_extras

        live = chat_extras.live_places()
    except Exception:
        live = None
    return on if not live else tuple(p for p in on if p in live)


def _say(text: str, settings: dict[str, Any], places: tuple[str, ...] | None = None) -> None:
    if not text or not settings.get("say_in_chat", True):
        return
    try:
        from sprigcast import chat_bot

        chat_bot.say(text, places if places is not None else _places(settings), what="lucky leaf wheel")
    except Exception:
        log.debug("wheel: nothing said", exc_info=True)


def _reward(key: str, name: str, leaves: int, settings: dict[str, Any]) -> int:
    if not settings.get("give_leaves", True) or leaves <= 0:
        return 0
    try:
        from sprigcast import chat_bot

        return int(chat_bot.reward(key, leaves, name, NAME) or 0)
    except Exception:
        log.debug("wheel: no Leaves given", exc_info=True)
        return 0


def _command_word(settings: dict[str, Any]) -> str:
    return str(settings.get("command") or "wheel").strip().lstrip("!").lower() or "wheel"


def _title(settings: dict[str, Any]) -> str:
    return str(settings.get("title") or NAME)


# Puzzles --------------------------------------------------------------------------------------------------------

def _blocked() -> frozenset[str]:
    """The streamer's own blocked chat words and Auto Mod's: a saying with one never comes up."""
    out: set[str] = set()
    try:
        from sprigcast.chat import word_filter

        out |= {w.rstrip("*").upper() for w in word_filter.load()[0] if w.rstrip("*").isalpha()}
    except Exception:  # noqa: BLE001 (no settings yet)
        pass
    try:
        from sprigcast.chat import automod

        out |= {str(w).strip().upper() for w in automod.one().get().get("words") or [] if str(w).strip().isalpha()}
    except Exception:  # noqa: BLE001 (Auto Mod never set up)
        pass
    return frozenset(out)


def packs_on(settings: dict[str, Any]) -> tuple[bool, bool, bool]:
    """Which puzzle packs are in play: (Built-In, Sayings, Yours). At least one stays on: with all three off, or
    Yours on alone with no puzzle typed, the Built-In pack plays. Settings saved before the packs were cards had
    Only My Puzzles, which is Yours alone."""
    yours = bool(settings.get("own_pack", True)) and bool(wp.puzzles_from(str(settings.get("own_puzzles") or "")))
    if settings.get("only_own") and yours:
        return False, False, True
    built_in, sayings = bool(settings.get("builtin_pack", True)), bool(settings.get("online_sayings", True))
    return (built_in or not (sayings or yours)), sayings, yours


def pack(settings: dict[str, Any]) -> list[wp.Puzzle]:
    """The puzzles in play, from the packs that are on: the streamer's own (Yours), the real sayings from
    Wiktionary (Sayings) and SprigCast's pack (Built-In). Read once and kept until the settings for it, or the
    streamer's blocked words, change."""
    own = str(settings.get("own_puzzles") or "")
    built_in, online, yours = packs_on(settings)
    blocked = _blocked() if online else frozenset()
    key = (own, built_in, online, yours, blocked)
    if _STATE["pack_key"] == key and _STATE["pack"] is not None:
        return _STATE["pack"]
    mine = wp.puzzles_from(own) if yours else []
    ours: list[wp.Puzzle] = []
    theirs: list[wp.Puzzle] = []
    try:
        if built_in:
            ours = wp.puzzles_from((_art_folder() / "puzzles.txt").read_text(encoding="utf-8"))
        if online:
            theirs = wp.sayings_from((_art_folder() / "sayings.txt").read_text(encoding="utf-8"), blocked)
    except OSError:
        log.warning("wheel: a puzzle pack is missing")
    have = {p.answer for p in theirs}
    ours = [p for p in ours if p.answer not in have]  # the same saying keeps its credit
    _STATE["pack"], _STATE["pack_key"] = mine + theirs + ours, key
    return _STATE["pack"]


# Ready-made setups (user 2026-12-27, from the free games online: a streamer picks a game's length, not ten boxes).
# Pressing one on Quick Start fills these settings in; when one is changed by hand later, no setup is picked.
SETUPS = (("quick", "Quick Game", {"rounds": 1, "opener": False, "speed_final": False, "bonus_round": False}),
          ("full", "Full Show", {"rounds": 3, "opener": True, "speed_final": True, "bonus_round": True}),
          ("marathon", "Marathon", {"rounds": wp.MOST_ROUNDS, "opener": True, "speed_final": True, "bonus_round": True}))


def setup_of(settings: dict[str, Any]) -> str:
    """The ready-made setup these settings are ("" when something was changed by hand)."""
    for name, _title, values in SETUPS:
        if all(settings.get(key, WheelPuzzleSource.defaults[key]) == value for key, value in values.items()):
            return name
    return ""


def use_setup(settings: dict[str, Any], name: str) -> dict[str, Any]:
    """These settings with a ready-made setup filled in (an unknown name changes nothing)."""
    return {**settings, **next((values for key, _title, values in SETUPS if key == name), {})}


# The game's moments ---------------------------------------------------------------------------------------------

def start_game(settings: dict[str, Any], now: float) -> None:
    """A new game (one already on is left alone; a paused one carries on)."""
    if GAME.state not in ("stopped", "over"):
        if GAME.held:
            resume(settings, now)
        return
    rounds = int(community.number(settings, "rounds", 3, 1, wp.MOST_ROUNDS))
    played = set(_STATE["played"][-200:])
    extra = 1 if settings.get("bonus_round", True) else 0  # one more for the Bonus Round
    opens = bool(settings.get("opener", True)) and settings.get("mode") != "tossup"  # and one to open the game
    puzzles = wp.pick_puzzles(pack(settings), rounds + extra + opens, GAME.rng, played)
    if not puzzles:
        log.warning("wheel: no puzzles to play")
        return
    _STATE["played"] = (_STATE["played"] + [p.answer for p in puzzles])[-400:]
    opener = puzzles.pop() if opens and len(puzzles) == rounds + extra + 1 else None  # only with a puzzle to spare
    _happened(GAME.start(puzzles, now, settings, opener=opener), settings)
    log.info("wheel: a game starts (%s, %d puzzles)", GAME.mode, len(puzzles))


def end_game(settings: dict[str, Any], now: float) -> None:
    if GAME.state in ("stopped", "over"):
        GAME.changed()
        return
    _happened(GAME.finish(now), settings)


def spin(settings: dict[str, Any], now: float) -> None:
    _happened(GAME.spin_by_host(now, settings), settings)


def call(settings: dict[str, Any], now: float) -> None:
    _happened(GAME.call_now(now, settings), settings)


def skip(settings: dict[str, Any], now: float) -> None:
    _happened(GAME.skip(now, settings), settings)


def pause(settings: dict[str, Any], now: float) -> None:
    GAME.pause(now)


def resume(settings: dict[str, Any], now: float) -> None:
    GAME.resume(now)


def _happened(events: list[dict] | None, settings: dict[str, Any]) -> None:
    """What the game did, for chat and the Leaves."""
    for event in events or ():
        kind = event["kind"]
        if kind in ("solved", "unsolved", "bonus_won", "bonus_lost"):
            VERDICTS.clear()  # the answer is up: a "Not it" still waiting would come too late
        if kind == "start":
            if event["mode"] == "contestants":
                _say(community.words(JOIN_WORDS, name=_title(settings),
                                     seconds=int(community.number(settings, "join_s", wp.JOIN_S_DEFAULT, 5, 300))),
                     settings)
            else:
                _say(community.words(str(settings.get("start_words") or START_WORDS), name=_title(settings)),
                     settings)
        elif kind == "seated":
            _say("At the wheel: " + ", ".join(event["names"]) + ". Your turn comes with !spin, !buy <vowel> or "
                 "!solve <answer>.", settings)
        elif kind == "no_players":
            _say("Nobody joined this time.", settings)
        elif kind == "round" and settings.get("say_rounds", True):
            what = {"tossup": "Toss-Up", "speed": "Speed Round"}.get(event["type"], f"Puzzle {event['round']}")
            if event.get("opener"):
                _say(f"Opening Toss-Up, for everyone: the category is {event['category']}. Letters turn one by one. "
                     "Know it? Type !solve and the answer.", settings)
            else:
                _say(f"{what}: the category is {event['category']}.", settings)
        elif kind == "letter" and event.get("helped") and settings.get("say_rounds", True):
            n = event["count"]
            _say(f"Quiet out there, so here's a free letter: {event['letter']} ({n} tile{'' if n == 1 else 's'}).",
                 settings)
        elif kind == "letter" and GAME.mode == "contestants" and GAME.kind == "spin" and event.get("by"):
            n = event["count"]
            _say(f"Yes, @{event['by']}! {event['letter']} is on {n} tile{'' if n == 1 else 's'}." if n
                 else f"No {event['letter']}, @{event['by']}.", settings)
        elif kind == "turn" and event.get("name"):
            _say(f"@{event['name']} it's your turn: !spin, !buy <vowel> or !solve <answer>.", settings)
        elif kind == "claim":
            _say(f"@{event['name']} is solving! {event['secs']} seconds to type the whole answer.", settings)
        elif kind == "wrong_solve" and not event.get("quiet"):
            _say(f"@{event['name']} ran out of time. The puzzle is open again." if event.get("slow")
                 else f"Not it, @{event['name']}. The puzzle is open again.", settings)
        elif kind == "solved":
            who = f"@{event['name']}"
            _say(community.words(str(settings.get("solved_words") or SOLVED_WORDS), who=who, answer=event["answer"],
                                 bonus=f"{event['bonus']:,}"), settings)
        elif kind == "unsolved" and settings.get("say_rounds", True):
            _say(f"Nobody solved it. It was: {event['answer']}.", settings)
        elif kind == "bonus":
            _say(f"Bonus Round for @{event['name']}! The category is {event['category']}. R S T L N E are free. "
                 f"@{event['name']}, type 3 more consonants and a vowel in one message, like: C D M A", settings)
        elif kind == "bonus_bad":
            _say(f"@{event['name']} that needs 3 new consonants and 1 new vowel, like: C D M A", settings)
        elif kind == "bonus_letters":
            picks = " ".join(event["letters"]) or "no letters"
            _say(f"@{event['name']} picked {picks}. {event['secs']} seconds: type the answer!", settings)
        elif kind == "bonus_won":
            leaves = int(community.number(settings, "bonus_leaves", wp.BONUS_LEAVES_DEFAULT, 0, 10000))
            _say(f"@{event['name']} wins the Bonus Round: {event['answer']}!"
                 + (f" +{leaves:,} Leaves." if leaves and settings.get("give_leaves", True) else ""), settings)
        elif kind == "bonus_lost":
            _say(f"So close, @{event['name']}. It was: {event['answer']}.", settings)
        elif kind == "over":
            _finish(event["results"], settings)


def _finish(results: list[dict], settings: dict[str, Any]) -> None:
    rate = int(community.number(settings, "leaf_rate", wp.LEAF_RATE_DEFAULT, 1, 1000))
    top = tuple(int(community.number(settings, f"top{i}_leaves", d, 0, 10000))
                for i, d in enumerate(wp.TOP_LEAVES_DEFAULT, 1))
    paid = 0
    teams = GAME.teams() if settings.get("teams") else []
    team = teams[0][0] if len(teams) > 1 and teams[0][1] > teams[1][1] else ""  # a win needs a rival and no tie
    for row, leaves in wp.leaves_for(
            results, rate, top, int(community.number(settings, "bonus_leaves", wp.BONUS_LEAVES_DEFAULT, 0, 10000)),
            team, int(community.number(settings, "team_leaves", wp.TEAM_LEAVES_DEFAULT, 0, 10000))):
        given = _reward(row["key"], row["name"], leaves, settings)
        row["leaves"] = given
        paid += given
    log.info("wheel: game over, %d players, %d Leaves paid", len(results), paid)
    _keep(results, settings, time.time())
    best = ", ".join(f"{i}. {r['name']} {r['score']:,}" for i, r in enumerate(results[:3], 1))
    if team:
        best = f"Team {PLACE_NAMES[team]} wins! " + best
    _say(community.words(str(settings.get("over_words") or OVER_WORDS), name=_title(settings),
                         top=(f"{best}. Leaves are paid out." if best else "Nobody scored this time.")), settings)


def _keep(results: list[dict], settings: dict[str, Any], now_wall: float) -> None:
    """A finished game onto this month's board: every scorer's points and one more game, and a win for the top
    scorer. A new month starts the board again first (Reset Board Each Month), keeping last month's winner."""
    sg.turn_month(BOARD, settings, _title(settings), now_wall)
    scored = [row for row in results if row.get("score", 0) > 0]
    for row in scored:
        BOARD.add(row["key"], row["name"], int(row["score"]), now_wall)
    if scored:
        won = BOARD.rows[scored[0]["key"]]
        won["wins"] = int(won.get("wins", 0)) + 1
        BOARD.save()


def board_rows() -> list[tuple]:
    """This month's board for its settings, best first: who, their points, games played and games won."""
    return [(row.get("name", ""), f"{int(row.get('score', 0)):,}", str(int(row.get("plays", 0))),
             str(int(row.get("wins", 0)))) for _key, row in BOARD.ranked()]


def past_winners() -> list[tuple]:
    from sprigcast.core.lang import tt

    return [(community.month_name(w.get("month", "")), w.get("name", ""),
             tt("{points} points", points=f"{int(w.get('score', 0)):,}")) for w in reversed(BOARD.winners)]


def reset_month_now() -> None:
    """Reset Now in its settings: this month's board starts again (nobody is made the month's winner; each
    viewer's best game stays)."""
    BOARD.rows = {}
    BOARD.save()


def _stats(key: str, name: str) -> str:
    row, rank = BOARD.rows.get(key), BOARD.rank(key)
    if not row or not rank:
        return f"@{name} you aren't on this month's board yet. Score in a game to get on it."
    games, wins = int(row.get("plays", 0)), int(row.get("wins", 0))
    best = int((BOARD.best.get(key) or {}).get("best", 0))
    return (f"@{name} this month: #{rank} with {int(row.get('score', 0)):,} points in {games} game"
            f"{'' if games == 1 else 's'}, {wins} win{'' if wins == 1 else 's'}. Your best game: {best:,}.")


def _cant_solve(key: str, now: float) -> str:
    """Why this viewer's try at the puzzle can't count now, in words for them ("" when it can)."""
    game = GAME
    if game.claim is not None and game.claim[0] != key:
        return f"{game.claim[1]} is solving right now."
    if game.mode == "contestants" and game.kind == "spin" and key != game.mover:
        return "Only the contestant at the wheel can solve."
    if key in game.locked:
        return "You've had your try at this one."
    wait = game.wrong_until.get(key, 0) - now
    return f"You can try again in {int(math.ceil(wait))} seconds." if wait > 0 else ""


def _solve(key: str, name: str, platform: str, guess: str, settings: dict[str, Any], now: float) -> None:
    """!solve from chat: every one is answered there, right or wrong, or why it couldn't count (user 2026-12-30)."""
    state = GAME.state
    why = ("The game is paused." if GAME.held else
           "That puzzle is over. The next one comes soon." if state == "between" else
           "No puzzle is up right now." if state in ("stopped", "over", "joining") or GAME.puzzle is None else
           "Only the Bonus Round player answers this one." if state in wp.BONUS_STATES and key != GAME.bonus_player else
           "Pick your letters first." if state == "bonus_pick" else
           _cant_solve(key, now) if state not in wp.BONUS_STATES else "")
    if not why and not guess.strip() and (state == "bonus_solve" or not settings.get("solve_lock", True)):
        why = "Type !solve, then the whole answer."
    if why:
        many = "Wait a little before another try: {names}." if why.startswith("You can try again") else why + " ({names})"
        VERDICTS.add(platform, name, f"@{name} {why}", many, now, once_s=10.0)
        return
    if state == "bonus_solve":
        _bonus_guess(key, name, platform, guess, settings, now)
        return
    events = (GAME.solve(key, name, platform, guess, now, settings) if guess.strip()
              else GAME.claim_solve(key, name, platform, now, settings))
    _happened(events, settings)
    if any(e["kind"] == "wrong_solve" and e.get("quiet") for e in events):  # (the rest _happened said)
        again = _cant_solve(key, now)
        VERDICTS.add(platform, name, f"Not it, @{name}. {again or 'Try again!'}", "Not it: {names}.")
    elif not events:
        VERDICTS.add(platform, name, f"@{name} The puzzle can't be solved right now.",
                     "The puzzle can't be solved right now. ({names})", now, once_s=10.0)


def _bonus_guess(key: str, name: str, platform: str, guess: str, settings: dict[str, Any], now: float) -> None:
    events = GAME.bonus_guess(key, guess, now, settings)
    _happened(events, settings)
    if not events and guess.strip() and not GAME.held:
        VERDICTS.add(platform, name, f"Not it, @{name}. Keep trying!", "Not it: {names}.")


def _move(key: str, name: str, platform: str, what: str, arg: str, settings: dict[str, Any], now: float) -> None:
    """A contestant's spin, vowel or letter: one that can't be played is answered too."""
    events = GAME.move(key, what, arg, now, settings)
    _happened(events, settings)
    for event in events or ():
        said = {"bad_letter": f"{event.get('letter') or 'That'} can't be called now.",
                "cant_buy": f"A vowel costs {event.get('cost', 0):,} points."}.get(event["kind"])
        if said:
            VERDICTS.add(platform, name, f"@{name} {said}", said + " ({names})")


def command(text: str, name: str, key: str, platform: str, boss: bool, settings: dict[str, Any],
            now: float) -> str | None:
    """A ! line from chat that is ours: what it did, or None (not ours)."""
    word = _command_word(settings)
    parts = text.strip().split()
    first = parts[0].lower() if parts else ""
    rest = " ".join(parts[1:])
    here = (platform,)
    if first == "!solve":
        _solve(key, name, platform, rest, settings, now)
        return "solve"
    if first == "!join":
        return "join" if GAME.join(key, name, platform, settings) else ""
    if first in ("!spin", "!buy") and GAME.mode == "contestants":
        _move(key, name, platform, first[1:], rest.strip()[:1], settings, now)
        return first[1:]
    if first != f"!{word}":
        return None
    sub = parts[1].lower() if len(parts) > 1 else ""
    controls = {"start": start_game, "end": end_game, "stop": end_game, "skip": skip, "pause": pause,
                "resume": resume, "spin": spin, "call": call}
    if boss and sub in controls:
        controls[sub](settings, now)
        return sub
    if sub == "score":
        player = GAME.players.get(key)
        rank = next((i for i, p in enumerate(GAME.ranked(), 1) if p.key == key), None)
        _say(f"@{name} " + (f"you have {player.total:,} points, #{rank} this game." if player
                            else "you haven't scored yet this game."), settings, here)
        return "score"
    if sub == "stats":
        _say(_stats(key, name), settings, here)
        return "stats"
    if sub == "top":
        top = " · ".join(f"{i}. {row['name']} {row['score']:,}" for i, row in enumerate(BOARD.top(5), 1))
        _say(f"{_title(settings)}, this month: {top}." if top else "Nobody is on this month's board yet.",
             settings, here)
        return "top"
    if not sub:
        _say(f"@{name} {_title(settings)}: when the wheel stops, type one letter. Everyone who typed the letter "
             "chat picks scores. Know the answer? Type !solve, then the whole thing.", settings, here)
        return "help"
    return ""


def read_chat(settings: dict[str, Any], now: float) -> None:
    version = FEED.version
    if version == _STATE["version"]:
        return
    _STATE["version"], lines = FEED.snapshot()
    if _STATE["seen"] is None:  # what chat said before the wheel was added isn't a letter now
        _STATE["seen"] = max((line.at for line in lines), default=0.0)
        _STATE["seen_same"] = [line for line in lines if line.at == _STATE["seen"]]
        return
    seen, same = _STATE["seen"], _STATE.get("seen_same") or []
    newest = seen
    for line in lines:
        if line.at < seen or (line.at == seen and any(line is old for old in same)):
            continue
        newest = max(newest, line.at)
        message = line.message
        if message.notice or getattr(message, "ignored", "") or message.platform not in PLACES \
                or not settings.get(f"play_{message.platform}", True):
            continue
        key = f"{message.platform}:{message.user_id or str(message.user).lower()}"
        name = message.user or "Someone"
        if GAME.claim is not None and GAME.claim[0] == key and not message.text.startswith("!"):
            _happened(GAME.answer(key, message.text, now, settings), settings)  # the solver's line is the answer
            continue
        if GAME.state in wp.BONUS_STATES and key == GAME.bonus_player and not message.text.startswith("!"):
            if GAME.state == "bonus_pick":
                _happened(GAME.bonus_letters(key, message.text, now, settings), settings)
            else:
                _bonus_guess(key, name, message.platform, message.text, settings, now)
            continue
        if message.text.startswith("!"):
            command(message.text, name, key, message.platform, bool(MODS & set(message.badges)), settings, now)
            continue
        letter = wp.letter_call(message.text)
        if not letter:
            continue
        if GAME.mode == "contestants" and GAME.kind == "spin":
            _move(key, name, message.platform, "letter", letter, settings, now)
        else:
            GAME.vote(key, name, message.platform, letter, now)
    _STATE["seen"], _STATE["seen_same"] = newest, [line for line in lines if line.at == newest]


def tick(settings: dict[str, Any], now: float) -> None:
    """Once a second on the window thread: chat's letters and solves, then the game's clock."""
    read_chat(settings, now)
    _happened(GAME.tick(now, settings), settings)
    if settings.get("say_in_chat", True):
        VERDICTS.tell(settings, now)
    else:
        VERDICTS.clear()


def look_now(api) -> None:
    settings = community.settings_of(api, KIND, WheelPuzzleSource.defaults)
    if settings is None:
        if GAME.state not in ("stopped", "over"):
            GAME.stop()
        _STATE["seen"] = None
        return
    _STATE["settings"] = settings
    tick(settings, time.monotonic())


_TIMER = community.every(1000, look_now)


# The Twitch extension: the board, and a viewer's taps played as if typed in Twitch chat ---------------------------

EXTENSION_DOES = ("letter", "solve", "join", "spin", "buy", "pick")


def _wall_at(name: str, at: float, now: float, wall: float) -> int:
    """A game time as Unix seconds, worked out once for each new time: the two clocks drift a little, and a time
    that flipped by a second now and then would send the whole snapshot to every viewer again (Heather, PR 2422)."""
    kept = _STATE.setdefault("walls", {})
    if kept.get(name, (None, 0))[0] != at:
        kept[name] = (at, round(wall + at - now))
    return kept[name][1]


def extension_view(now: float, wall: float) -> dict | None:
    """The puzzle for the extension's Wheel page, while a game is on (extension_link, the UI thread). Nothing in it
    changes from second to second: a turn's end is sent as a time (Unix seconds) and the page counts down. Names
    only, never a viewer's id, and never anything a viewer typed."""
    settings = _STATE.get("settings")
    if not settings or GAME.state in ("stopped", "over") or not settings.get("play_twitch", True):
        return None
    game = GAME
    out: dict[str, Any] = {"id": game.puzzle_id, "state": "paused" if game.held else game.state, "mode": game.mode,
                           "kind": game.kind, "round": game.round, "rounds": len(game.puzzles),
                           "top": [[p.name[:20], p.total] for p in game.ranked()[:3]]}
    if game.state == "joining":
        out["joined"] = len(game.joined)
    if game.puzzle is not None and game.state != "joining":
        out["cat"] = game.puzzle.category[:24]
        out["board"] = game.board()
        out["used"] = "".join(game.called)
        if game.spin is not None and game.state != "spinning":
            out["wedge"] = wp.wedge_label(game.spin.wedge)
        if game.kind == "speed" and game.state != "spinning":
            out["wedge"] = f"{game.speed_value:,}"
    ticking = game.state in ("joining", "calling", *wp.BONUS_STATES) and game.until != float("inf")
    if ticking and not game.held and game.claim is None:
        out["ends"] = _wall_at("ends", game.until, now, wall)
        if game.state == "calling" and game.opens_at > now:
            out["opens"] = _wall_at("opens", game.opens_at, now, wall)
    if game.state == "calling":
        mover = game.players.get(game.mover or "") if game.kind == "spin" else None
        if mover is not None:
            out["mover"] = mover.name[:20]
        out["spun"] = game.spin is not None
        if game.mode == "contestants":
            out["vowel"] = int(community.number(settings, "vowel_cost", wp.VOWEL_COST_DEFAULT, 0, 100000))
    if game.claim is not None and not game.held:
        out["solving"] = game.claim[1][:20]
        out["ends"] = _wall_at("solving", game.claim[3], now, wall)
    if game.kind == "bonus":
        player = game.players.get(game.bonus_player or "")
        out["bonus"] = player.name[:20] if player else ""
    if game.state == "between":
        solver = game.players.get(game.solver or "")
        out["solver"] = solver.name[:20] if solver else ""
    if settings.get("solve_lock", True):
        out["lock"] = True
    return out


def _told(events: list[dict] | None, name: str, settings: dict[str, Any]) -> str:
    """What one viewer's act did, in words for them alone ("" when the game took nothing from it)."""
    for event in events or ():
        kind = event["kind"]
        if kind in ("solved", "bonus_won") and event.get("name") == name:
            return f"You solved it: {event['answer']}!"
        if kind == "wrong_solve" and event.get("name") == name:
            wait = int(community.number(settings, "solve_wait_s", wp.SOLVE_WAIT_S_DEFAULT, 0, 300))
            return "Not it." + (f" You can try again in {wait} seconds." if wait and GAME.mode != "contestants" else "")
        if kind == "claim":
            return f"The puzzle is yours for {event['secs']} seconds: send the whole answer."
        if kind == "bad_letter":
            return f"{event['letter']} can't be called now."
        if kind == "bonus_bad":
            return "Pick 3 new consonants and 1 new vowel."
        if kind == "bonus_letters":
            return f"Your letters are in. {event['secs']} seconds: send the answer!"
    return ""


def from_viewer(key: str, name: str, do: str, value: str, puzzle: str, now: float | None = None) -> str:
    """A tap or an answer from the SprigCast Twitch extension (extension_acts, the UI thread), played exactly as if
    typed in Twitch chat. What to tell that viewer. An answer is only compared with the puzzle: it is never shown,
    said in chat or written to the log."""
    settings = _STATE.get("settings")
    if not settings or GAME.state in ("stopped", "over"):
        return f"{NAME} isn't being played right now."
    if not settings.get("play_twitch", True):
        return f"{NAME} isn't open to Twitch right now."
    if do not in EXTENSION_DOES:
        return ""
    if puzzle != GAME.puzzle_id and do != "join":
        return "That puzzle is over. The new one is up now."
    if GAME.held:
        return "The game is paused."
    now = time.monotonic() if now is None else now
    game, state = GAME, GAME.state
    mine = game.mode == "contestants" and game.kind == "spin"  # turns: only the contestant at the wheel plays
    if do == "join":
        if state != "joining":
            return "Seats are only taken at the start of a game."
        return "You're in the draw for a seat!" if game.join(key, name, "twitch", settings) else "You're already in."
    if do == "pick":
        if state != "bonus_pick" or key != game.bonus_player:
            return "Only the Bonus Round player picks letters."
        events = game.bonus_letters(key, value, now, settings)
        _happened(events, settings)
        return _told(events, name, settings) or "Pick 3 new consonants and 1 new vowel."
    if do == "solve":
        if state in wp.BONUS_STATES:
            if key != game.bonus_player:
                return "Only the Bonus Round player answers this one."
            if state != "bonus_solve":
                return "Pick your letters first."
            events = game.bonus_guess(key, value, now, settings)
            _happened(events, settings)
            return _told(events, name, settings) or "Not it. Keep trying!"
        why = _cant_solve(key, now)
        if why:
            return why
        if not value.strip():
            events = game.claim_solve(key, name, "twitch", now, settings) if settings.get("solve_lock", True) else []
        else:
            events = game.solve(key, name, "twitch", value, now, settings)
        _happened(events, settings)
        return _told(events, name, settings) or "The puzzle can't be solved right now."
    if do in ("spin", "buy") or (do == "letter" and mine):
        if not mine:
            return "The wheel spins by itself in this game."
        if key != game.mover:
            mover = game.players.get(game.mover or "")
            return f"It's {mover.name}'s turn." if mover else "It isn't your turn."
        events = game.move(key, do, value[:1], now, settings)
        _happened(events, settings)
        if events is None:
            return "Spin first." if do != "spin" and game.spin is None and do == "letter" else "Not right now."
        return _told(events, name, settings) or {"spin": "The wheel is spinning!", "buy": f"You bought {value[:1].upper()}.",
                                                 "letter": f"You called {value[:1].upper()}."}[do]
    # a letter in Everyone Plays or the Speed Round: one each call, the first counts
    letter = value[:1].upper()
    if game.claim is not None:
        return f"{game.claim[1]} is solving right now."
    if state != "calling" or game.spin is None and game.kind != "speed":
        return "Letters open when the wheel stops."
    if now < game.opens_at:
        return "Letters open in a moment."
    if key in game.votes:
        return f"Your letter this turn is {game.votes[key][0]}."
    if not game.vote(key, name, "twitch", letter, now):
        return f"{letter} can't be called now."
    return f"Your letter is in: {letter}."


# The controls: right-click, hotkeys, the Stream Deck, the phone ------------------------------------------------

def _need(api) -> dict[str, Any]:
    settings = community.settings_of(api, KIND, WheelPuzzleSource.defaults)
    if settings is None:
        raise ApiError("not_found", f"Add {NAME} first (+ → Plugins → {NAME}).")
    return settings


def _answer() -> dict[str, Any]:
    out: dict[str, Any] = {"state": "paused" if GAME.held else GAME.state, "mode": GAME.mode, "round": GAME.round,
                           "rounds": len(GAME.puzzles),
                           "scores": [{"name": p.name, "platform": p.platform, "score": p.total}
                                      for p in GAME.ranked()[:10]]}
    if GAME.puzzle is not None and GAME.state not in ("stopped", "over"):
        out["category"] = GAME.puzzle.category
        out["board"] = [row.replace("#", " ") for row in GAME.board()]
        out["called"] = "".join(GAME.called)
        if GAME.spin is not None:
            out["wedge"] = wp.wedge_label(GAME.spin.wedge)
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
    "wheel.start": (f"{NAME}: start a new game (a paused one carries on).", start_game, "Start Game"),
    "wheel.end": (f"{NAME}: end the game now; Leaves are paid for the scores so far.", end_game, "End Game"),
    "wheel.spin": (f"{NAME}: spin the wheel (when it waits for a spin).", spin, "Spin the Wheel"),
    "wheel.call": (f"{NAME}: play chat's letter now, without waiting for the clock.", call, "Play Chat's Letter Now"),
    "wheel.skip": (f"{NAME}: show this puzzle's answer and go to the next one.", skip, "Skip Puzzle"),
    "wheel.pause": (f"{NAME}: pause the game (the clock stops).", pause, "Pause"),
    "wheel.resume": (f"{NAME}: carry on after a pause.", resume, "Carry On"),
}

register_action("wheel.get", f"{NAME}: the game on now, its board, the letters called and the scores.", {}, _get)
for _do, (_about, _fn, _label) in ACTIONS.items():
    register_action(_do, _about, {}, _act(_fn))

HOTKEYS = {f"wheel:{do.split('.', 1)[1]}": (f"{NAME}: {label.lower()}", _act(fn))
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
    playing = GAME.state not in ("stopped", "over")
    waits = GAME.state == "calling" and GAME.spin is None
    shown = {"wheel.start": not playing or GAME.held, "wheel.end": playing, "wheel.spin": playing and waits,
             "wheel.call": GAME.state == "calling" and GAME.spin is not None and GAME.mode != "contestants",
             "wheel.skip": playing and GAME.state not in ("joining", "between"),
             "wheel.pause": playing and not GAME.held, "wheel.resume": GAME.held}
    for do, (_about, fn, label) in ACTIONS.items():
        if shown.get(do):
            add(label, lambda fn=fn: _act(fn)(api, {}))


register_item_menu(_menu)


# The picture ----------------------------------------------------------------------------------------------------

SPIN_FPS = 30
TURN_STEPS = 8  # a tile turns over in this many frames
TILE_GAP_S = 0.16  # each tile of a letter turns this long after the last


def _ease(share: float) -> float:
    """Ease out: quick at first, settling softly (every timed move in SprigCast eases)."""
    share = max(0.0, min(1.0, share))
    return 1 - (1 - share) ** 3


def wheel_spot(now: float) -> float:
    """Where the wheel is now, in turns (the part of it under the pointer)."""
    spin_ = GAME.spin
    if GAME.state == "spinning" and spin_ is not None and not GAME.held:
        share = (now - spin_.started) / wp.SPIN_S
        return (GAME.wheel_at + spin_.turns * _ease(share)) % 1.0
    return GAME.wheel_at


def view(now: float) -> dict[str, Any]:
    """What the card shows now, as plain values (painted on the pictures lane)."""
    settings = _STATE["settings"] or {}
    state = "paused" if GAME.held else GAME.state
    out: dict[str, Any] = {"state": state, "mode": GAME.mode, "round": GAME.round, "rounds": len(GAME.puzzles),
                           "kind": GAME.kind, "wedges": wp.wedges_of(settings.get("wedges") or wp.DEFAULT_WEDGES),
                           "top": [(p.name, p.total, p.platform) for p in GAME.ranked()[:4]]}
    spot = wheel_spot(now)
    out["wheel"] = round(spot * 360 * 4) / (360 * 4) if GAME.state == "spinning" else round(spot, 4)
    if GAME.puzzle is not None and GAME.state not in ("stopped", "over", "joining"):
        out["category"] = GAME.puzzle.category
        out["board"] = tuple(GAME.board())
        out["called"] = "".join(GAME.called)
        if GAME.puzzle.source == "wiktionary":
            out["credit"] = wp.WIKTIONARY_CREDIT
        if GAME.state == "turning" and GAME.turning and GAME.turning[1]:
            letter, _count, at = GAME.turning
            out["turning"] = (letter, int((now - at) * SPIN_FPS))
        if GAME.spin is not None and GAME.state != "spinning":
            out["wedge"] = wp.wedge_label(GAME.spin.wedge)
            out["wedge_kind"] = GAME.spin.kind
        if GAME.kind == "speed" and GAME.state != "spinning":
            out["wedge"] = f"{GAME.speed_value:,}"
    if GAME.state == "calling" and not GAME.held:
        mover = GAME.players.get(GAME.mover or "")
        if now < GAME.opens_at:
            out["ready"] = int(math.ceil(GAME.opens_at - now))
        elif GAME.until != float("inf"):
            span = max(1.0, GAME.until - GAME.opens_at)
            out["left"] = round(max(0.0, min(1.0, (GAME.until - now) / span)), 2)
            out["secs"] = int(math.ceil(max(0.0, GAME.until - now)))
        if mover is not None and GAME.kind == "spin":
            out["mover"] = mover.name
            out["needs_spin"] = GAME.spin is None
        else:
            out["tally"] = tuple(GAME.tally()[:5])
            out["needs_spin"] = GAME.spin is None
    if GAME.claim is not None and not GAME.held:
        out["claim"] = (GAME.claim[1], int(math.ceil(max(0.0, GAME.claim[3] - now))))
        out.pop("left", None)
    if GAME.state in wp.BONUS_STATES or (GAME.kind == "bonus" and GAME.state == "between"):
        player = GAME.players.get(GAME.bonus_player or "")
        out["bonus"] = player.name if player else ""
        out["picks"] = "".join(GAME.bonus_picks)
        if GAME.state != "between" and not GAME.held:
            out["secs"] = int(math.ceil(max(0.0, GAME.until - now)))
    if settings.get("teams") and GAME.state not in ("stopped", "joining"):
        out["teams"] = tuple(GAME.teams())
    if GAME.state == "joining":
        out["joined"] = len(GAME.joined)
        out["secs"] = int(math.ceil(max(0.0, GAME.until - now)))
    if GAME.state == "between":
        solver = GAME.players.get(GAME.solver or "")
        out["solver"] = (solver.name, solver.platform) if solver else None
    if GAME.last_letter is not None and GAME.state == "turning":
        out["last"] = GAME.last_letter
        if GAME.helped:
            out["helped"] = True
    if GAME.state == "over" and GAME.results is not None:
        out["results"] = tuple((r["name"], r["score"], r["platform"], int(r.get("leaves") or 0))
                               for r in GAME.results[:5])
    return out


def _key(v: dict[str, Any]) -> tuple:
    return tuple(sorted((k, repr(x)) for k, x in v.items()))


_ART: dict[Any, Any] = getattr(painted, "Kept", dict)()
painted.at_rest("wheel puzzle", _ART.clear)
WEDGE_COLORS = ("#2fae5a", "#f4c03c", "#ee4f82", "#2f9be6", "#9a62e0", "#ff8a2a")
SPECIAL_COLORS = {"wilt": "#221915", "nap": "#f6efe0", "acorn": "#e8c25a", "free": "#3fd6c4"}
WHEEL_PX = 760  # the wheel's art is this many pixels across
ART_SPAN = 2.34  # the art shows this many wheel radii across (the camera's width when it was drawn)


def _image(name: str):
    from PySide6.QtGui import QImage

    image = _ART.get(name)
    if image is None:
        image = QImage(str(_art_folder() / name))
        if not image.isNull():
            image = image.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
        _ART[name] = image
    return image


def wedge_colors(wedges: tuple) -> tuple[str, ...]:
    """Each wedge's colour on the wheel, in wheel order (the wheel's face and the wedge tiles in its settings)."""
    out, plain = [], 0
    for wedge in wedges:
        if isinstance(wedge, str):
            out.append(SPECIAL_COLORS.get(wedge, "#888888"))
        else:
            out.append("#c9a227" if wedge >= 2000 else WEDGE_COLORS[plain % len(WEDGE_COLORS)])
            plain += 1
    return tuple(out)


def wheel_face(wedges: tuple, family: str):
    """The wheel's turning part with this set of wedges: the lacquered disc tinted wedge by wedge, each wedge's
    label, then the pegs and the hub. Made once for a set of wedges and kept."""
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPainterPath

    key = ("face", wedges, family)
    face = _ART.get(key)
    if face is not None:
        return face
    base, top = _image("wedges.webp"), _image("top.webp")
    size = WHEEL_PX
    face = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    face.fill(Qt.GlobalColor.transparent)
    p = QPainter(face)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    c = size / 2
    unit = size / ART_SPAN  # one wheel radius in pixels
    if not base.isNull():
        p.drawImage(QRectF(0, 0, size, size), base)
    count = len(wedges)
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Multiply)
    p.setPen(Qt.PenStyle.NoPen)
    for i, color in enumerate(map(QColor, wedge_colors(wedges))):
        # the wedge's slice: Qt's angles run counter-clockwise from 3 o'clock, like the art's
        path = QPainterPath()
        outer = QRectF(c - unit * 0.96, c - unit * 0.96, unit * 1.92, unit * 1.92)
        inner = QRectF(c - unit * 0.195, c - unit * 0.195, unit * 0.39, unit * 0.39)
        start, sweep = 360.0 * i / count, 360.0 / count
        path.arcMoveTo(outer, start)
        path.arcTo(outer, start, sweep)
        path.arcTo(inner, start + sweep, -sweep)
        path.closeSubpath()
        p.setClipPath(path)
        p.fillRect(face.rect(), color)
    p.setClipping(False)
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
    if not base.isNull():  # keep the disc's own edge: the tint must not spill past it
        p.drawImage(QRectF(0, 0, size, size), base)
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
    for i, wedge in enumerate(wedges):  # labels: letters stacked from the rim inward, tops to the rim
        label = wp.wedge_label(wedge).replace(",", "")
        label = {"GOLDEN ACORN": "ACORN", "FREE PICK": "FREE"}.get(label, label)
        dark = wedge == "nap" or wedge == "acorn"
        px = unit * (0.098 if len(label) <= 3 else 0.082 if len(label) == 4 else 0.07)
        font = QFont(family or "Nunito")
        font.setPixelSize(max(1, round(px)))
        font.setWeight(QFont.Weight.Black)
        p.setFont(font)
        angle = -360.0 * (i + 0.5) / count  # this wedge's middle, clockwise from 3 o'clock on screen
        r = unit * 0.775
        for ch in label:
            p.save()
            p.translate(c + r * math.cos(math.radians(angle)), c + r * math.sin(math.radians(angle)))
            p.rotate(angle + 90)
            box = QRectF(-px, -px, px * 2, px * 2)
            p.setPen(QColor(255, 255, 255, 90) if dark else QColor(0, 0, 0, 120))
            p.drawText(box.translated(1.5, 2), int(Qt.AlignmentFlag.AlignCenter), ch)
            p.setPen(QColor("#2a1f18") if dark else QColor("#fffaee"))
            p.drawText(box, int(Qt.AlignmentFlag.AlignCenter), ch)
            p.restore()
            r -= px * 0.86
    if not top.isNull():
        p.drawImage(QRectF(0, 0, size, size), top)
    p.end()
    for old in [k for k in list(_ART) if isinstance(k, tuple) and k[0] == "face" and k != key]:
        _ART.pop(old, None)  # one set of wedges at a time
    _ART[key] = face
    return face


WHEEL_BOX = (-12.0, 150.0, 560.0, 560.0)  # where the wheel stands on the card (x, y, width, height)
BOARD_BOX = (520.0, 26.0, 736.0, 262.0)  # the board
TILE_GAP = 3.0
TILE_W = (BOARD_BOX[2] - 40 - TILE_GAP * (wp.COLUMNS - 1)) / wp.COLUMNS
TILE_H = (BOARD_BOX[3] - 40 - TILE_GAP * (wp.ROWS - 1)) / wp.ROWS
WORDS_BOX = (556.0, 414.0, 664.0, 74.0)  # what's happening now, in the panel under the board
BAR_BOX = (556.0, 492.0, 664.0, 9.0)  # the time left, under those words


def tile_spot(row: int, column: int) -> tuple[float, float]:
    return (BOARD_BOX[0] + 20 + column * (TILE_W + TILE_GAP), BOARD_BOX[1] + 20 + row * (TILE_H + TILE_GAP))


def tile_turn(order: int, step: int | None) -> tuple[float, bool, bool]:
    """A turning letter's tile number `order`, `step` frames into the turn (None: it's over): how wide it looks
    (0 to 1), whether it's lit, and whether its letter shows."""
    if step is None:
        return 1.0, False, True
    step -= int(order * TILE_GAP_S * SPIN_FPS)
    if step < 0:
        return 1.0, False, False
    if step < TURN_STEPS:
        share = step / TURN_STEPS
        return abs(math.cos(math.pi * share)), True, share >= 0.5
    return 1.0, step < TURN_STEPS * 3, True


def paint_tile(p, letter: str, lit: bool, family: str, gold) -> None:
    """One wooden tile with its letter ("": hidden), its corner at 0, 0."""
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QFont

    box, wood = QRectF(0, 0, TILE_W, TILE_H), _image("tile-face.webp")
    p.setPen(Qt.PenStyle.NoPen)
    if not wood.isNull():
        p.drawImage(box, wood)
    else:
        p.setBrush(QColor("#f7f1e3"))
        p.drawRoundedRect(box, 5, 5)
    if lit:
        p.setBrush(QColor(gold.red(), gold.green(), gold.blue(), 90))
        p.drawRoundedRect(box.adjusted(3, 3, -3, -3), 4, 4)
    if letter:
        font = QFont(family)
        font.setPixelSize(max(1, round(TILE_H * 0.62)))
        font.setWeight(QFont.Weight.Black)
        p.setFont(font)
        p.setPen(QColor("#221c16"))
        p.drawText(box, int(Qt.AlignmentFlag.AlignCenter), letter)
        p.setPen(Qt.PenStyle.NoPen)


def _words(v: dict[str, Any], settings: dict[str, Any]) -> tuple[str, str, str]:
    """What's happening now: the panel's heading, its line, and the hint on its right."""
    state = v.get("state")
    command = _command_word(settings)
    head, line, hint = "", "", "!solve to answer"
    if state == "stopped":
        head, line, hint = "Ready to Spin", f"Start a game from the right-click menu, or a mod's !{command} start", ""
    elif state == "joining":
        head, line, hint = "Take a Seat", f"Type !join  ·  {v.get('joined', 0)} joined  ·  {v.get('secs', 0)} s", ""
    elif state == "spinning":
        head, line = "Spinning…", "Get your letter ready"
    elif state == "tossup":
        head, line = "Toss-Up", "Letters are turning: first right !solve wins"
    elif state == "between":
        solver = v.get("solver")
        head = f"{solver[0]} solved it!" if solver else "Nobody solved it"
        line, hint = "Next puzzle in a moment", ""
        if v.get("kind") == "bonus":
            head = f"{solver[0]} wins the Bonus Round!" if solver else "So close!"
            line = "That's the game"
    elif state == "bonus_pick":
        head, hint = "Bonus Round", f"{v.get('secs', 0)} s"
        line = f"{v.get('bonus')}: type 3 more consonants and a vowel"
    elif state == "bonus_solve":
        head, hint = "Bonus Round", f"{v.get('secs', 0)} s"
        line = f"{v.get('bonus')}: type the answer!"
    elif state == "over":
        head, line, hint = "Game Over", "Thanks for playing! Leaves are paid out.", ""
        rivals = v.get("teams") or ()
        if len(rivals) > 1 and rivals[0][1] > rivals[1][1]:
            line = f"Team {PLACE_NAMES.get(rivals[0][0], rivals[0][0])} wins! Leaves are paid out."
    elif state == "paused":
        head, line = "Paused", "Back in a moment"
    elif state == "turning":
        last = v.get("last")
        if last and last[0]:
            head = f"{last[0]}  ×  {last[1]}" if last[1] else f"No {last[0]}"
            line = "On the board!" if last[1] else "Not in this one"
            if v.get("helped"):
                line = "A free letter, because chat was quiet"
        else:
            head = str(v.get("wedge") or "")
            line = {"wilt": "This puzzle's points wilt away", "nap": "The wheel naps: no letter this spin"}.get(
                str(v.get("wedge_kind") or ""), "")
    elif state == "calling":
        wedge = str(v.get("wedge") or "")
        head = wedge
        if v.get("mover"):
            head = f"{v['mover']}'s turn" + (f"  ·  {wedge}" if wedge else "")
            line = "!spin, !buy a vowel, or !solve" if v.get("needs_spin") else "Type a consonant"
        elif v.get("needs_spin"):
            head, line = "Waiting for a Spin", "The host spins the wheel"
        elif v.get("ready") is not None:
            line = f"Get ready… letters open in {v['ready']}"
        else:
            tally = v.get("tally") or ()
            line = "Chat: type one letter now" + (
                "  ·  " + "  ".join(f"{k} {n}" for k, n in tally) if tally else "")
        if v.get("secs") is not None and v.get("ready") is None:
            line += f"  ·  {v['secs']} s"
    if v.get("claim") and state in ("spinning", "calling", "turning", "tossup"):
        who, secs = v["claim"]
        head, hint = f"{who} is solving", f"{secs} s"
        line = f"Only {who}'s next message counts: the whole answer"
    return head, line, hint


def _bar_color(v: dict[str, Any], settings: dict[str, Any]) -> str:
    return "#ff7a6b" if v.get("secs", 99) <= 3 else str(settings.get("accent_color") or "#2fae5a")


def paint(v: dict[str, Any], settings: dict[str, Any], detail: float = 1.0, layer: str = "all"):
    """The card as one picture. `layer` gives one part of it alone, for the engine to stack (see Layers): "back" is
    the stage behind the wheel, "front" what is over the wheel's turning face and stays a while (its rim, the board
    without a turning letter's tiles, the scores), "words" only what's happening now (WORDS_BOX)."""
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import (
        QColor,
        QFont,
        QFontMetricsF,
        QLinearGradient,
        QPainterPath,
        QPen,
        QRadialGradient,
    )

    from sprigcast.core.style import qcolor

    if layer == "words":
        image, p = painted.canvas(int(WORDS_BOX[2]), int(WORDS_BOX[3]), detail)
        p.translate(-WORDS_BOX[0], -WORDS_BOX[1])
    else:
        image, p = painted.canvas(W, H, detail)
    text_color = qcolor(str(settings.get("text_color") or "#f4f1e8"))
    accent = qcolor(str(settings.get("accent_color") or "#2fae5a"))
    gold = qcolor(str(settings.get("value_color") or "#f4c03c"))
    base = qcolor(str(settings.get("card_color") or "#10201af2"))
    muted = QColor(text_color.red(), text_color.green(), text_color.blue(), 150)
    family = str(settings.get("font") or "") or "Nunito"
    state = v.get("state")

    def alpha(color: QColor, a: int) -> QColor:
        return QColor(color.red(), color.green(), color.blue(), a)

    def font(size: float, weight=QFont.Weight.Bold) -> QFont:
        f = QFont(family)
        f.setPixelSize(max(1, round(size)))
        f.setWeight(weight)
        return f

    def fitted(words: str, size: float, wide: float, weight=QFont.Weight.Bold) -> float:
        while size > 10 and QFontMetricsF(font(size, weight)).horizontalAdvance(words) > wide:
            size -= 1
        return size

    def text(rect: QRectF, words: str, size: float, color: QColor, align=Qt.AlignmentFlag.AlignLeft,
             weight=QFont.Weight.Bold, fit: bool = True) -> None:
        p.setFont(font(fitted(words, size, rect.width(), weight) if fit else size, weight))
        p.setPen(color)
        p.drawText(rect, int(align | Qt.AlignmentFlag.AlignVCenter), words)
        p.setPen(Qt.PenStyle.NoPen)

    def say_now() -> None:
        head, line, hint = _words(v, settings)
        box = QRectF(*WORDS_BOX)
        text(QRectF(box.x(), box.y(), box.width() * 0.62, 40), head, 32, gold, weight=QFont.Weight.Black)
        if hint:
            text(QRectF(box.x() + box.width() * 0.62, box.y(), box.width() * 0.38, 40), hint, 19,
                 alpha(accent.lighter(150), 230), Qt.AlignmentFlag.AlignRight)
        text(QRectF(box.x(), box.y() + 40, box.width(), 32), line, 22, text_color)

    if layer == "words":
        say_now()
        p.end()
        return image

    # the card: a deep green stage with warm light where the wheel stands
    card = QPainterPath()
    card.addRoundedRect(QRectF(4, 4, W - 8, H - 8), 36, 36)
    wheel = QRectF(*WHEEL_BOX)
    if layer != "front":
        back = QLinearGradient(0, 0, 0, H)
        back.setColorAt(0.0, base.lighter(135))
        back.setColorAt(1.0, base)
        p.fillPath(card, back)
    p.save()
    p.setClipPath(card)
    if layer != "front":
        glow = QRadialGradient(QPointF(268, 430), 520)
        glow.setColorAt(0.0, alpha(gold, 46))
        glow.setColorAt(1.0, alpha(gold, 0))
        p.fillRect(QRectF(0, 0, W, H), glow)
        shadow = QRadialGradient(wheel.center() + QPointF(10, 22), wheel.width() * 0.5)
        shadow.setColorAt(0.80, QColor(0, 0, 0, 120))
        shadow.setColorAt(1.0, QColor(0, 0, 0, 0))
        p.fillRect(wheel.adjusted(-40, -40, 60, 60), shadow)
    if layer == "back":
        p.restore()  # (ended with it still saved, Qt said so in the log: the 24/7 Mac, 2026-12-31)
        p.end()
        return image

    # the wheel: its turning face, then the rim, bulbs and leaf pointer that stay still
    if layer == "all":
        face = wheel_face(tuple(v.get("wedges") or wp.DEFAULT_WEDGES), family)
        p.save()
        p.translate(wheel.center())
        p.rotate(wheel_turn(v))
        p.drawImage(QRectF(-wheel.width() / 2, -wheel.height() / 2, wheel.width(), wheel.height()), face)
        p.restore()
    rim = _image("rim.webp")
    if not rim.isNull():
        p.drawImage(wheel, rim)
    p.restore()
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(alpha(gold, 90), 3))
    p.drawPath(card)
    p.setPen(Qt.PenStyle.NoPen)

    # the title, over the wheel
    title = _title(settings)
    text(QRectF(34, 22, 470, 54), title, 40, gold, weight=QFont.Weight.Black)
    sub = ""
    if v.get("rounds") and state not in ("stopped", "over", "joining"):
        sub = {"tossup": "Toss-Up", "speed": "Speed Round"}.get(v.get("kind"), "Puzzle") + \
              f" {v['round']} of {v['rounds']}"
        if not v["round"]:
            sub = "Opening Toss-Up"
        if v.get("kind") == "bonus":
            sub = "Bonus Round"
    if state == "paused":
        sub = "Paused"
    if sub:
        text(QRectF(36, 76, 470, 34), sub, 24, muted)

    # the board: 4 rows of 15 wooden tiles
    area = QRectF(*BOARD_BOX)
    frame = QPainterPath()
    frame.addRoundedRect(area, 22, 22)
    wood = QLinearGradient(area.topLeft(), area.bottomLeft())
    wood.setColorAt(0.0, QColor("#5a3820"))
    wood.setColorAt(1.0, QColor("#3a2414"))
    p.fillPath(frame, wood)
    p.setPen(QPen(QColor("#d8aa55"), 3))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRoundedRect(area.adjusted(6, 6, -6, -6), 17, 17)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#1e140c"))
    p.drawRoundedRect(area.adjusted(11, 11, -11, -11), 13, 13)
    rows = v.get("board") or ("#" * wp.COLUMNS,) * wp.ROWS
    empty = _image("tile-empty.webp")
    turning = v.get("turning")
    order = 0
    for r, row in enumerate(rows):
        for c, ch in enumerate(row):
            x, y = tile_spot(r, c)
            if ch == "#":
                if not empty.isNull():
                    p.drawImage(QRectF(x, y, TILE_W, TILE_H), empty)
                continue
            squeeze, lit, show = 1.0, False, ch != "_"
            if turning and ch == turning[0]:  # this letter's tiles turn over one after another
                if layer == "front":
                    continue  # (the engine turns them: Layers)
                squeeze, lit, show = tile_turn(order, turning[1])
                order += 1
            p.save()
            p.translate(x + TILE_W * (1 - squeeze) / 2, y)
            p.scale(max(1.0 / TILE_W, squeeze), 1.0)
            paint_tile(p, ch if show and ch != "_" else "", lit, family, gold)
            p.restore()

    right = QRectF(area.x(), area.bottom() + 12, area.width(), H - area.bottom() - 36)
    if v.get("category"):
        words = str(v["category"]).upper()
        wide = QFontMetricsF(font(24, QFont.Weight.Black)).horizontalAdvance(words) + 64
        pill = QRectF(right.center().x() - wide / 2, right.y(), wide, 40)
        p.setBrush(accent)
        p.drawRoundedRect(pill, 20, 20)
        text(pill, words, 24, QColor("#fffaee"), Qt.AlignmentFlag.AlignCenter, QFont.Weight.Black)
        # the alphabet: called letters go dark, vowels are gold
        called = set(v.get("called") or "")
        x, y = right.x() + 14, right.y() + 54
        step = (right.width() - 28) / 26
        for ch in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
            box = QRectF(x, y, step - 4, 32)
            used = ch in called
            p.setBrush(QColor(255, 255, 255, 22) if used else QColor("#f6d678") if ch in wp.VOWELS
                       else QColor("#f7f1e3"))
            p.drawRoundedRect(box, 6, 6)
            text(box, ch, 19, alpha(text_color, 90) if used else QColor("#281e18"), Qt.AlignmentFlag.AlignCenter,
                 QFont.Weight.Black, fit=False)
            x += step

    if v.get("credit"):  # where this saying comes from, small, under the wheel's title
        text(QRectF(36, 110, 300, 22), str(v["credit"]), 14, alpha(text_color, 130))

    # the panel: what's happening, then the scores
    panel = QRectF(right.x() + 14, right.y() + 102, right.width() - 28, right.bottom() - right.y() - 102)
    p.setBrush(QColor(8, 16, 12, 200))
    p.setPen(QPen(alpha(gold, 150), 2))
    p.drawRoundedRect(panel, 18, 18)
    p.setPen(Qt.PenStyle.NoPen)
    inner = panel.adjusted(22, 12, -22, -12)
    if layer != "front":
        say_now()
    if v.get("left") is not None:
        bar = QRectF(*BAR_BOX)
        p.setBrush(QColor(255, 255, 255, 30))
        p.drawRoundedRect(bar, 4.5, 4.5)
        if v["left"] > 0 and layer != "front":
            p.setBrush(qcolor(_bar_color(v, settings)))
            p.drawRoundedRect(QRectF(bar.x(), bar.y(), max(9.0, bar.width() * v["left"]), bar.height()), 4.5, 4.5)
    rows_y = inner.y() + 98
    teams = v.get("teams") or ()
    if teams:  # Platform Teams: one line of team averages above the players
        x = inner.x()
        for place, average, _count in teams[:3]:
            p.setBrush(QColor(PLACE_COLORS.get(place, "#888888")))
            p.drawEllipse(QPointF(x + 8, rows_y + 13), 6, 6)
            label = f"{PLACE_NAMES.get(place, place)} {average:,}"
            text(QRectF(x + 22, rows_y, 220, 26), label, 19, text_color)
            x += 22 + 11.5 * len(label) + 18
        rows_y += 30
    results = v.get("results")
    listed = [(n, s, pl, lv) for n, s, pl, lv in results] if results else [(n, s, pl, 0) for n, s, pl in v.get("top") or ()]
    row_h = max(20.0, min(36.0, (inner.bottom() - rows_y) / max(1, min(4, len(listed) or 1))))
    for i, (name, score, place, leaves) in enumerate(listed[:4]):
        y = rows_y + i * row_h
        p.setBrush(QColor(PLACE_COLORS.get(place, "#888888")))
        p.drawEllipse(QPointF(inner.x() + 8, y + row_h / 2), 6, 6)
        text(QRectF(inner.x() + 26, y, inner.width() * 0.6, row_h), name, row_h * 0.74, text_color)
        worth = f"{score:,}" + (f"  ·  {leaves:,} Leaves" if leaves else "")
        text(QRectF(inner.x() + inner.width() * 0.5, y, inner.width() * 0.5, row_h), worth, row_h * 0.74, gold,
             Qt.AlignmentFlag.AlignRight)
    p.end()
    return image


def wheel_turn(v: dict[str, Any]) -> float:
    """How far the wheel's face is turned, in degrees: that part of the wheel comes under the pointer on top."""
    return 360.0 * float(v.get("wheel") or 0.0) - 90.0


class Layers:
    """The card in pictures for the native engine to stack: the stage, the wheel's turning face, what is over it, and
    the words that say what's happening. The engine keeps each on the graphics card, and turns the wheel, turns a
    called letter's tiles and shortens the time bar itself, so none of those send a picture. The whole card was
    painted and sent for each frame of a spin (Maple 2026-12-30, the 24/7 stream on a 2018 MacBook Pro: 5.1 ms a
    frame, drawn every second frame to keep up), then still for each frame of a letter's tiles and each step of the
    bar, 13 to 30 times a second in a Speed Round (5.0 to 5.4 ms there, 2026-12-31)."""

    places = ()  # (core/painted.Aside hands over, unchanged, what has `places`)
    width, height = W, H

    def __init__(self, back, face, front, words, bars=(), tiles=(), spots=(), detail: float = 1.0,
                 slot: int = 0):
        self.back, self.face, self.front, self.words = back, face, front, words
        self.bars = bars  # the time bar, full: in its colour, and for the last seconds
        self.tiles = tiles  # the turning letter's tile, by (lit, its letter shows)
        self.spots = spots  # ...and where it stands on the board
        self.detail = detail if detail > 0 else 1.0
        self.slot = slot  # which of two names the front goes by: a new one never shows with the last one's list

    def turned(self, degrees: float, left: float | None = None, late: bool = False, step: int | None = None):
        """The card with the wheel turned this far, this share of the time `left` (None: no bar; `late`: its last
        seconds), and the turning letter `step` frames into its turn (None: over)."""
        from sprigcast.core import drawn

        def put(name: str, image, *box) -> None:  # (named by its picture: a new one never shows with the last list)
            d.image(f"wheel:{name}:{image.cacheKey()}", image, *box)

        d = drawn.Drawn(W, H)
        x, y, wide, high = WHEEL_BOX
        put("back", self.back, 0, 0, W, H)
        d.save()
        d.translate(x + wide / 2, y + high / 2)
        d.rotate(degrees)
        put("face", self.face, -wide / 2, -high / 2, wide, high)
        d.restore()
        d.image(f"wheel:front:{self.slot}", self.front, 0, 0, W, H)  # (two names, not one for each: it's the big one)
        k = self.detail
        for order, (x, y) in enumerate(self.spots):
            squeeze, lit, show = tile_turn(order, step)
            image = self.tiles[(lit, show)]
            wide, high = image.width() / k, image.height() / k
            if squeeze < 1.0:
                put("tile", image, x + TILE_W * (1 - squeeze) / 2, y, max(1.0, wide * squeeze), high)
            else:  # (on whole pixels, so it's as sharp as the tiles round it)
                put("tile", image, round(x * k) / k, round(y * k) / k, wide, high)
        put("words", self.words, *WORDS_BOX)
        if left and self.bars:  # the full bar's start, then its round end
            image, (x, y, wide, high) = self.bars[1 if late else 0], BAR_BOX
            px, tall = image.width() / wide, image.height()
            end = high / 2
            start = max(high, wide * min(1.0, left)) - end
            key = f"wheel:bar:{image.cacheKey()}"
            d.image(key, image, x, y, start, high, (0, 0, start * px, tall))
            d.image(key, image, x + start, y, end, high, ((wide - end) * px, 0, end * px, tall))
        return d


# What each picture over the wheel shows (the rest of view() is told to the engine frame by frame, see video_frame)
FRONT_SHOWS = ("state", "kind", "round", "rounds", "board", "category", "called", "credit", "teams", "results", "top",
               "left", "turning")


def layered(v: dict[str, Any]) -> dict[str, Any]:
    """view() without what the engine moves by itself: the wheel, the time bar's length, a turning tile's step."""
    out = {k: x for k, x in v.items() if k != "wheel"}
    if out.get("left") is not None:
        out["left"] = 1.0
    if out.get("turning"):
        out["turning"] = (out["turning"][0], 0)
    return out


def paint_layers(v: dict[str, Any], settings: dict[str, Any], detail: float = 1.0,
                 kept: dict[str, tuple] | None = None) -> Layers:
    """The card's pictures (v: layered()). `kept` (one for each source) holds the last ones: only a picture that
    shows something new is painted again. The stage and the face change only with the look or the wedges."""
    from sprigcast.core.style import qcolor

    kept = {} if kept is None else kept
    look = tuple(str(settings.get(k) or "") for k in ("card_color", "value_color")) + (detail,)
    back = _ART.get(("back", look))
    if back is None:
        for old in [k for k in _ART if isinstance(k, tuple) and k[0] == "back"]:
            _ART.pop(old, None)
        back = _ART[("back", look)] = paint(v, settings, detail, "back")
    family = str(settings.get("font") or "") or "Nunito"
    face = wheel_face(tuple(v.get("wedges") or wp.DEFAULT_WEDGES), family)
    every = (repr(sorted(settings.items())), detail)

    def keep(name: str, shows, make):
        shows = (shows, every)
        if name not in kept or kept[name][0] != shows:
            kept[name] = (shows, make(), 1 - kept[name][2] if name in kept else 0)
        return kept[name][1]

    front = keep("front", _key({k: v[k] for k in FRONT_SHOWS if k in v}), lambda: paint(v, settings, detail, "front"))
    words = keep("words", _words(v, settings), lambda: paint(v, settings, detail, "words"))
    bars: tuple = ()
    if v.get("left") is not None:
        bars = keep("bars", "", lambda: tuple(_bar(_bar_color({"secs": secs}, settings), detail) for secs in (99, 0)))
    tiles, spots = {}, ()
    if v.get("turning"):
        letter = v["turning"][0]
        gold = qcolor(str(settings.get("value_color") or "#f4c03c"))
        tiles = keep("tiles", letter, lambda: {
            (lit, show): _tile(letter if show else "", lit, family, gold, detail)
            for lit in (False, True) for show in (False, True)})
        spots = tuple(tile_spot(r, c) for r, row in enumerate(v.get("board") or ()) for c, ch in enumerate(row)
                      if ch == letter)
    return Layers(back, face, front, words, bars, tiles, spots, detail, kept["front"][2])


def _tile(letter: str, lit: bool, family: str, gold, detail: float):
    image, p = painted.canvas(math.ceil(TILE_W), math.ceil(TILE_H), detail)
    paint_tile(p, letter, lit, family, gold)
    p.end()
    return image


def _bar(color: str, detail: float):
    """The time bar, full."""
    from PySide6.QtCore import QRectF, Qt

    from sprigcast.core.style import qcolor

    image, p = painted.canvas(int(BAR_BOX[2]), int(BAR_BOX[3]), detail)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(qcolor(color))
    p.drawRoundedRect(QRectF(0, 0, BAR_BOX[2], BAR_BOX[3]), 4.5, 4.5)
    p.end()
    return image


def _sample(state: str = "calling") -> dict[str, Any]:
    game = wp.Game()
    game.puzzle = wp.Puzzle("Phrase", "A BIRD IN THE HAND IS WORTH TWO IN THE BUSH")
    game.shown = set("TRSNH")
    out = {"state": state, "mode": "everyone", "round": 1, "rounds": 3, "kind": "spin", "wedges": wp.DEFAULT_WEDGES,
           "wheel": 7.5 / 24, "category": "Phrase", "board": tuple(game.board()), "called": "TRSNHLD",
           "top": [("Moplet", 2600, "twitch"), ("Fernbeetle", 1950, "youtube"), ("Budling", 1300, "kick")],
           "wedge": "350", "wedge_kind": "value", "left": 0.62, "secs": 9, "tally": (("E", 14), ("A", 6), ("G", 2))}
    if state == "solved":
        game.shown = set(game.puzzle.needs)
        out.update(state="between", board=tuple(game.board()), solver=("Moplet", "twitch"))
        out.pop("left"), out.pop("secs")
    return out


@register(KIND)
class WheelPuzzleSource(Source):
    label = NAME
    defaults = {"mode": "everyone", "rounds": 3, "command": "wheel", "speed_final": True, "auto_spin": True,
                "opener": True, "stuck_help": True, "stuck_after": wp.STUCK_AFTER_DEFAULT,
                "monthly_reset": True, "say_winner": True,
                "call_s": wp.CALL_S_DEFAULT, "fair_start_s": wp.FAIR_START_S_DEFAULT,
                "solve_bonus": wp.SOLVE_BONUS_DEFAULT, "solve_wait_s": wp.SOLVE_WAIT_S_DEFAULT,
                "solve_lock": True, "solve_lock_s": wp.SOLVE_LOCK_S_DEFAULT,
                "bonus_round": True, "bonus_pick_s": wp.BONUS_PICK_S_DEFAULT,
                "bonus_solve_s": wp.BONUS_SOLVE_S_DEFAULT, "bonus_leaves": wp.BONUS_LEAVES_DEFAULT,
                "teams": False, "team_leaves": wp.TEAM_LEAVES_DEFAULT,
                "between_s": wp.BETWEEN_S_DEFAULT, "tossup_value": wp.TOSSUP_VALUE_DEFAULT,
                "seats": 3, "seat_by": "draw", "join_s": wp.JOIN_S_DEFAULT, "turn_s": wp.TURN_LIMIT_S_DEFAULT,
                "vowel_cost": wp.VOWEL_COST_DEFAULT,
                "wedges": ", ".join(str(w) for w in wp.DEFAULT_WEDGES), "own_puzzles": "",
                "builtin_pack": True, "online_sayings": True, "own_pack": True,
                "play_twitch": True, "play_youtube": True, "play_kick": True,
                "give_leaves": True, "leaf_rate": wp.LEAF_RATE_DEFAULT, "top1_leaves": wp.TOP_LEAVES_DEFAULT[0],
                "top2_leaves": wp.TOP_LEAVES_DEFAULT[1], "top3_leaves": wp.TOP_LEAVES_DEFAULT[2],
                "acorn_leaves": wp.ACORN_LEAVES_DEFAULT,
                "sounds": True, "sound_level": 80, **{f"sound_{n}": 100 for n in wps.NAMES},
                "say_in_chat": True, "say_rounds": True, "start_words": START_WORDS, "solved_words": SOLVED_WORDS,
                "over_words": OVER_WORDS,
                "title": NAME, "text_color": "#f4f1e8", "card_color": "#10201af2", "accent_color": "#2fae5a",
                "value_color": "#f4c03c", "font": ""}
    choices = {"mode": [("everyone", "Everyone Plays"), ("contestants", "Contestants"), ("tossup", "Toss-Up Race")],
               "seat_by": [("draw", "A Lucky Draw"), ("first", "First to Join")]}
    ranges = {"rounds": (1, wp.MOST_ROUNDS, 1, ""), "stuck_after": (1, 10, 1, " quiet turns"), "call_s": (5, 120, 1, "s"), "fair_start_s": (0, 15, 1, "s"),
              "solve_bonus": (0, 100000, 50, " points"), "solve_wait_s": (0, 300, 5, "s"), "solve_lock_s": (5, 60, 1, "s"), "bonus_pick_s": (10, 120, 1, "s"),
              "bonus_solve_s": (5, 60, 1, "s"), "bonus_leaves": (0, 10000, 5, " leaves"), "team_leaves": (0, 10000, 1, " leaves"), "between_s": (3, 60, 1, "s"),
              "tossup_value": (0, 100000, 50, " points"), "seats": (1, 6, 1, ""), "join_s": (5, 300, 5, "s"),
              "turn_s": (8, 120, 1, "s"), "vowel_cost": (0, 10000, 50, " points"), "leaf_rate": (1, 1000, 1, " points"),
              "top1_leaves": (0, 10000, 5, " leaves"), "top2_leaves": (0, 10000, 5, " leaves"), "top3_leaves": (0, 10000, 5, " leaves"),
              "acorn_leaves": (0, 10000, 5, " leaves"), "sound_level": (0, 200, 5, "%"),
              **{f"sound_{n}": (0, 200, 5, "%") for n in wps.NAMES}}
    labels = {"mode": "How It's Played", "rounds": "Puzzles per Game", "command": "Chat Command",
              "speed_final": "Speed Round Last", "auto_spin": "Spins on Its Own",
              "opener": "Toss-Up Opener", "stuck_help": "Help When Chat Is Stuck",
              "stuck_after": "Help After",
              "monthly_reset": "Reset Board Each Month", "say_winner": "Say the Month's Winner",
              "call_s": "Time to Call a Letter", "fair_start_s": "Fair Start", "solve_bonus": "Solve Bonus",
              "solve_wait_s": "Wait After a Wrong Solve", "solve_lock": "Lock to the Solver",
              "solve_lock_s": "Time to Type the Answer", "bonus_round": "Bonus Round",
              "bonus_pick_s": "Time to Pick Letters", "bonus_solve_s": "Time to Solve",
              "bonus_leaves": "Bonus Round Win", "teams": "Platform Teams",
              "team_leaves": "Each Winning Teammate", "between_s": "Show the Answer For",
              "tossup_value": "Toss-Up Prize", "seats": "Seats", "seat_by": "Seats Go To", "join_s": "Time to Join",
              "turn_s": "Time for Each Move", "vowel_cost": "A Vowel Costs", "wedges": "Wedges",
              "own_puzzles": "Your Puzzles", "builtin_pack": "Built-In", "online_sayings": "Sayings",
              "own_pack": "Yours",
              "play_twitch": "Twitch", "play_youtube": "YouTube", "play_kick": "Kick", "give_leaves": "Give Leaves",
              "leaf_rate": "Points for 1 Leaf", "top1_leaves": "First Place", "top2_leaves": "Second Place",
              "top3_leaves": "Third Place", "acorn_leaves": "Golden Acorn",
              "say_in_chat": "Talk in Chat", "say_rounds": "Say Each Puzzle's Category",
              "start_words": "Start Words", "solved_words": "Solved Words", "over_words": "End Words",
              "title": "Title", "value_color": "Value Color",
              "sounds": "Sounds", "sound_level": "Sound Level", **{f"sound_{n}": wps.LABELS[n] for n in wps.NAMES}}
    # (Petal 2026-12-27, the less-text rule) no grey lines under the rows: a number's meaning is its unit, and an
    # empty box shows how to fill it
    placeholders = {"own_puzzles": "One a Line: Category | ANSWER"}
    shows_when = {"seats": ("mode", ("contestants",)), "seat_by": ("mode", ("contestants",)),
                  "join_s": ("mode", ("contestants",)), "turn_s": ("mode", ("contestants",)),
                  "vowel_cost": ("mode", ("contestants",)), "call_s": ("mode", ("everyone",)),
                  "auto_spin": ("mode", ("everyone",)), "speed_final": ("mode", ("everyone", "contestants")),
                  "opener": ("mode", ("everyone", "contestants")),
                  "stuck_after": ("stuck_help", (True,)), "solve_bonus": ("mode", ("everyone", "contestants")),
                  "solve_lock_s": ("solve_lock", (True,)), "bonus_pick_s": ("bonus_round", (True,)),
                  "bonus_solve_s": ("bonus_round", (True,)),
                  "leaf_rate": ("give_leaves", (True,)), "top1_leaves": ("give_leaves", (True,)),
                  "top2_leaves": ("give_leaves", (True,)), "top3_leaves": ("give_leaves", (True,)),
                  "acorn_leaves": ("give_leaves", (True,)), "bonus_leaves": ("give_leaves", (True,)),
                  "team_leaves": ("teams", (True,)), "say_rounds": ("say_in_chat", (True,)),
                  "start_words": ("say_in_chat", (True,)), "solved_words": ("say_in_chat", (True,)),
                  "over_words": ("say_in_chat", (True,)), "say_winner": ("say_in_chat", (True,)),
                  "own_puzzles": ("own_pack", (True,)),
                  "sound_level": ("sounds", (True,)), **{f"sound_{n}": ("sounds", (True,)) for n in wps.NAMES}}
    long_text = ("start_words", "solved_words", "over_words", "own_puzzles", "wedges")
    # (user 2026-12-27 "looks good" on Petal's card drawing, petal/pc-08/LEAF-WHEEL-SPEC.md) eight short steps,
    # each about one thing, in cards of a few rows. Nothing was removed, only moved: the clocks fill a step of
    # their own, sounds and chat lines share one, and Only My Puzzles became the three packs' switches.
    step_tabs = {"Quick Start": "Start", "The Game": "Game", "Clocks": "Clocks", "Wheel and Puzzles": "Wheel",
                 "Leaves": "Leaves", "Sound and Chat": "Sound", "Leaderboard": "Board", "Pick a Look": "Look"}
    steps = (("Quick Start", ("mode", "seats", "seat_by", "command", "play_twitch", "play_youtube", "play_kick")),
             ("The Game", ("rounds", "stuck_help", "stuck_after", "solve_bonus", "vowel_cost", "tossup_value",
                           "auto_spin", "speed_final", "opener", "teams", "solve_lock")),
             ("Clocks", ("fair_start_s", "call_s", "solve_lock_s", "solve_wait_s", "between_s", "join_s", "turn_s",
                         "bonus_round", "bonus_pick_s", "bonus_solve_s")),
             ("Wheel and Puzzles", ("wedges", "builtin_pack", "online_sayings", "own_pack", "own_puzzles")),
             ("Leaves", ("give_leaves", "leaf_rate", "acorn_leaves", "bonus_leaves", "team_leaves",
                        "top1_leaves", "top2_leaves", "top3_leaves")),
             ("Sound and Chat", ("sounds", "sound_level", *(f"sound_{n}" for n in wps.NAMES),
                                 "say_in_chat", "say_rounds", "say_winner", "start_words", "solved_words",
                                 "over_words")),
             ("Leaderboard", ("monthly_reset",)),
             ("Pick a Look", ("title", "accent_color", "value_color", "text_color", "card_color", "font")))
    # Each step's cards, by the row that heads one (the pop-up draws them). Each Sound opens from a Choose button.
    step_bars = {"mode": "Quick Start", "play_twitch": "Chat Plays", "rounds": "Game", "auto_spin": "Extras",
                 "fair_start_s": "Letters and Answers", "bonus_round": "Bonus Round",
                 "wedges": "Wedges", "builtin_pack": "Puzzles", "give_leaves": "Leaves", "top1_leaves": "Winners",
                 "sounds": "Sounds", "say_in_chat": "Chat Lines"}
    # The cards of Petal's drawing, drawn by the shared pop-up (Thyme's step cards): on/off extras and the puzzle
    # packs as switch cards, where chat plays as three logo cards, the ready-made setups, the wheel as 24 tiles,
    # and the long lists behind a button in the same panel
    switch_cards = {"auto_spin": "refresh", "speed_final": "stopwatch", "opener": "bulb", "teams": "people",
                    "solve_lock": "lock", "builtin_pack": ("bloom", "Comes With the Game"),
                    "online_sayings": ("globe", "From Wiktionary"),
                    "own_pack": ("edit", ("own_puzzles", lambda text: len(wp.puzzles_from(str(text or ""))),
                                          "{n} Puzzles", "1 Puzzle"))}
    place_cards = ("play_twitch", "play_youtube", "play_kick")
    row_places = {"play_twitch": "twitch", "play_youtube": "youtube", "play_kick": "kick"}
    setups = {"step": "Quick Start",
              # each card's second line is spelled out, so Spanish and French can find it
              "cards": tuple((title, line, icon, values) for (_name, title, values), (line, icon) in zip(
                  SETUPS, (("1 puzzle", "next"), ("3 puzzles", "star"), ("8 puzzles", "stopwatch"))))}
    tile_grid = {"wedges": {"across": 6, "count": wp.WEDGE_COUNT, "reset": "Reset Wedges", "edit": "This Wedge",
                            "kinds": (("points", "Points"), *wp.WEDGE_NAMES.items()),
                            "short": {"free": "Free", "acorn": "Acorn"}, "number": (50, 100000, 50),
                            "start": ", ".join(str(w) for w in wp.DEFAULT_WEDGES),
                            "colors": lambda text: wedge_colors(wp.wedges_of(text))}}
    edit_words = {"say_in_chat": ("start_words", "solved_words", "over_words")}
    opens = {f"sound_{wps.NAMES[0]}": ("Each Sound", "Choose", tuple(f"sound_{n}" for n in wps.NAMES))}
    # Your Puzzles as tiles, two across (answers are long): the answer big, its category under it; a tile opens
    # its Answer and Category below; Paste Many keeps the plain text box (the shared pop-up's word tiles)
    word_tiles = {"own_puzzles": {"across": 2, "columns": ("Category", "Answer"), "title": 1, "under": 0,
                                  "notes": "#", "paste": "Paste Many", "length": 50,
                                  "fits": lambda line: bool(wp.puzzles_from(line))}}
    cards = tuple((title, keys) for title, keys in steps)
    sleeps = True
    keeps_picture = True
    sharp = True
    own_sprig = (W, H)
    own_sprig_corner = "top_left"
    own_sprig_height = 0.5
    channel_order = painted.Frame.channel_order

    @classmethod
    def sample(cls, settings: dict[str, Any], detail: float = 1.0):
        return paint(_sample(), {**cls.defaults, **settings}, detail)

    def __init__(self, source_id: str, settings: dict[str, Any]):
        super().__init__(source_id, settings)
        self._frame = painted.Frame()
        self._card = painted.Aside(self._frame)
        self._kept: dict[str, tuple] = {}  # the card's pictures over the wheel, kept while they show the same
        self.status = "ok"
        self._heard = GAME.cues[-1][0] if GAME.cues else 0  # a moment from before this leaf came isn't played
        self._playing: list[list] = []  # [sound, at] playing now; at < 0: it starts that many samples from now
        self._quiet: np.ndarray | None = None
        wps.warm()

    def read_block(self, count: int) -> np.ndarray:
        """Its sounds, mixed (mixer thread): each new moment of the game once (GAME.cues), each at its own volume. A
        spin is played peg by peg, at the moments the wheel's pegs pass the pointer, so it slows with the picture.
        Nothing is made here: a sound not ready yet is skipped (wps.warm makes them on its own thread)."""
        settings = {**self.defaults, **self.settings}
        cues = GAME.cues
        if cues and cues[-1][0] != self._heard:
            if settings.get("sounds", True):
                level = community.number(settings, "sound_level", 80, 0, 200) / 100
                for seq, name in cues:
                    if seq <= self._heard:
                        continue
                    spin_ = GAME.spin
                    if name == "spin" and spin_ is not None:
                        peg = wps.sfx("peg")
                        gain = level * community.number(settings, "sound_peg", 100, 0, 200) / 100
                        if peg is not None and gain > 0:
                            peg = peg * gain
                            late = time.monotonic() - spin_.started  # how long ago the wheel set off
                            for at in wps.peg_times(GAME.wheel_at, spin_.turns, wp.SPIN_S, wp.WEDGE_COUNT):
                                if at >= late:
                                    self._playing.append([peg, -int((at - late) * wps.RATE)])
                        continue
                    sound = wps.sfx(wps.CUES.get(name, ""))
                    gain = level * community.number(settings, f"sound_{wps.CUES.get(name, '')}", 100, 0, 200) / 100
                    if sound is not None and gain > 0:
                        self._playing.append([sound * gain, 0])
            self._heard = cues[-1][0]
        if not self._playing:
            if self._quiet is None or len(self._quiet) != count:
                self._quiet = np.zeros((count, 2), dtype=np.float32)
            return self._quiet
        block = np.zeros((count, 2), dtype=np.float32)
        for playing in self._playing:
            sound, at = playing
            if at + count > 0:
                start = max(0, -at)  # where in this block it begins
                part = sound[max(0, at):max(0, at) + count - start]
                block[start:start + len(part)] += part
            playing[1] = at + count
        self._playing = [p for p in self._playing if p[1] < len(p[0])][-200:]
        return block

    @property
    def size(self) -> tuple[int, int]:
        return W, H

    _layers: Layers | None = None  # the card's pictures on the graphics card now (the native engine)
    _moves: tuple = ()  # ...and how they stand: the wheel's turn, the time left, a turning letter's step

    def update(self, settings: dict[str, Any]) -> None:
        super().update(settings)
        self._card.forget()

    def sleep(self) -> None:
        self._frame.release()
        self._layers, self._kept = None, {}  # (a new one: the last picture may still be being made with the old)

    def video_frame(self):
        from sprigcast.core import drawn

        settings = {**self.defaults, **self.settings}
        shown = view(time.monotonic())
        look = (repr(sorted(settings.items())), self.detail)
        if not drawn.wanted():
            self._layers = None
            return self._card.picture((_key(shown), *look), paint, shown, settings, self.detail)
        # the native engine stacks the card's pictures and moves what moves on them (the wheel, a letter's tiles, the
        # time bar): a picture is painted and sent only when what it says changes
        still = layered(shown)
        landed = self._card.picture(("layers", _key(still), *look), paint_layers, still, settings, self.detail,
                                    self._kept)
        turning = shown.get("turning")
        moves = (wheel_turn(shown), shown.get("left"), shown.get("secs", 99) <= 3, turning[1] if turning else None)
        if landed is not None:
            self._layers = landed
        elif self._layers is None or moves == self._moves:
            return None
        self._moves = moves
        return self._layers.turned(*moves)


# Right-click > Preview: this plugin's own moments ----------------------------------------------------------------

moments.add(WheelPuzzleSource, (("letters", "Calling a Letter"), ("solved", "A Puzzle Solved")),
            lambda settings, moment, _gone, detail, _size: paint(
                _sample("solved" if moment == "solved" else "calling"), settings, detail))


# The Leaderboard step in its settings, with Back Up, Restore and Clear Data (the shared plugin pop-up draws them)
WheelPuzzleSource.leaderboard = community.Leaderboard("Leaderboard", ("Points", "Games", "Wins"), board_rows,
                                                      past_winners, reset_month_now, files=("wheel_puzzle.json",))
