"""Canopy Quiz: a quiz-board game show chat plays on your stream, on Twitch, YouTube and Kick at the same time.

Add Canopy Quiz (+ → Plugins → Canopy Quiz): it gets a sprig of its own with the board. Start a game from the
leaf's right-click, a hotkey, the Stream Deck or the phone's deck (or a moderator's !quiz start). A round's board
has 6 categories of 5 clues, 100 to 500 points (200 to 1,000 in round two). A clue grows over the board; after a
short Fair Start wait, so viewers further behind on the stream get a fair go, the green bar shows and chat has 20
seconds. Each viewer's first message counts as their answer. Every right answer scores the clue's value, the first
3 right on each platform get a small speed bonus, and a wrong answer costs half the value (you can make it the full
value or nothing). The fastest right answer picks the next tile (!quiz science 400, or !quiz 2 400); if they don't,
SprigCast picks. At the end each player's score turns into Leaves (Chat Bot points): 1 Leaf for every 10 points,
never below 0, plus a bonus for the top 3. Nobody ever loses Leaves to the quiz.

Three ways to play (Way to Play): Everyone Plays (above, the default); Contestants, where chat has 30 seconds to
!join, 3 are picked (at random when more join, then from whoever talked), and they !buzz once the light shows: buzzes
are weighed for 1.5 seconds after the first, allowing for YouTube's later chat, and the earliest press answers, with
10 seconds to type it (buzzing before the light locks a contestant out for a second; a wrong answer costs the same as
in Everyone Plays and the others may buzz with the time left; the rest of chat plays along for fun points); and
Platform Teams, Everyone Plays where every right answer also scores for the viewer's platform, Twitch vs YouTube vs
Kick (the team total, or its average per player), with a Leaves bonus for everyone on the winning team.

The questions are real, published trivia from the Open Trivia Database (opentdb.com, CC BY-SA 4.0, credited on the
board): nothing is made up or written by AI. SprigCast fetches them in the background, one call at least 5 seconds
apart as the site asks, and keeps a stock on your PC, so a game never waits for the site once it's filled.

Chat: !quiz (how to play), !quiz score, the picker's !quiz <category> <value>, !quiz wager <amount>, and in
Contestants !join (or !quiz join) and !buzz; moderators: !quiz start, !quiz end,
!quiz skip, !quiz pause, !quiz resume.

Apps, the Stream Deck's Run action and the phone's deck: {"do": "quiz.get"}, quiz.start, quiz.end, quiz.open
(column, row; none for SprigCast's pick), quiz.close, quiz.skip, quiz.nextRound, quiz.pause, quiz.resume,
quiz.accept and quiz.reject (answer: count it right or wrong after all). Hotkeys under Tools → Hotkeys → Plugins.

Light: it reads the chat SprigCast already has once a second, only while the leaf is in your garden; the board is
painted only when something on it changes, and the question site is called only while the stock is short.

A SprigCast store plugin: add it from Tools → Plugin store.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Any

import numpy as np

from sprigcast import canopy_quiz as cq
from sprigcast import canopy_quiz_sound as cqs
from sprigcast import stream_games as sg
from sprigcast import community
from sprigcast.chat.feed import CHAT_READERS, FEED
from sprigcast.control.native import ApiError, register_action
from sprigcast.core import moments, painted
from sprigcast.core.source import Source, register
from sprigcast.plugin_hooks import register_hotkeys, register_item_menu

log = logging.getLogger(__name__)

PLUGIN = {"id": "canopy_quiz", "name": "Canopy Quiz", "version": 81, "adds": "Source",
          "platforms": ("twitch", "youtube", "kick"),
          "works_with": "Chat on Twitch, YouTube and Kick",
          "needs": ("The internet, to fetch questions from the Open Trivia Database (kept on your computer after)",
                    "Chat Bot points (Leaves), for paying out scores (optional)",),
          "about": "A quiz-board game show chat plays together: real trivia questions, you host, viewers answer in "
                   "chat and earn Leaves.",
          "new": "The time left on the board is marked in seconds. "
                 "Before: it was a bare number."}

KIND = "canopy_quiz"
CHAT_READERS.add(KIND)
W, H = 1280, 720
PLACES = ("twitch", "youtube", "kick")
PLACE_COLORS = {"twitch": "#9146ff", "youtube": "#ff2d48", "kick": "#3ccf12"}
PLACE_NAMES = {"twitch": "Twitch", "youtube": "YouTube", "kick": "Kick"}
MODS = {"moderator", "broadcaster", "owner"}
START_WORDS = ("Canopy Quiz is starting! When a clue's green bar shows, type your answer in chat. Your first "
               "message counts, and a wrong answer costs {cost}.")
OPEN_WORDS = "{category} for {value} is open: answer in chat!"
REVEAL_WORDS = "Time! It was {answer}. {got}"
PICK_WORDS = "{name} picks next: type !{command} <category> <value>, like !{command} {example}."
OVER_WORDS = "Canopy Quiz is over! {top}"
JOIN_WORDS = ("Canopy Quiz Contestants! Type !{command} join in the next {secs} s to play. {seats} players get "
              "picked to buzz in; everyone else plays along in chat.")
TEAM_WORDS = ("Canopy Quiz Platform Teams: {teams}! Every right answer scores for your platform's team. When a "
              "clue's green bar shows, type your answer in chat. A wrong answer costs {cost}.")
MODE_NAMES = {"everyone": "Everyone Plays", "contestants": "Contestants", "teams": "Platform Teams"}

WINS_FILE = "canopy_quiz-wins.json"  # this month's board (the Twitch extension's Boards tab): points and wins by viewer
STOCK = cq.Stock(community.data_file("canopy_quiz.json"), community.load_json, community.save_json)
GAME = cq.Game()
_STATE: dict[str, Any] = {"seen": None, "version": -1, "settings": {}, "loading": False, "fetching": False}
_LOCK = threading.Lock()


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

        chat_bot.say(text, places if places is not None else _places(settings), what="canopy quiz")
    except Exception:
        log.debug("canopy quiz: nothing said", exc_info=True)


def _reward(key: str, name: str, leaves: int, settings: dict[str, Any]) -> int:
    if not settings.get("give_leaves", True) or leaves <= 0:
        return 0
    try:
        from sprigcast import chat_bot

        return int(chat_bot.reward(key, leaves, name, "Canopy Quiz") or 0)
    except Exception:
        log.debug("canopy quiz: no Leaves given", exc_info=True)
        return 0


def _left(clock: str) -> str:
    """The time left as the board says it: "12 s", "1:05" (Petal 12-31: "12 · 14 answered" read as two counts)."""
    return clock if ":" in clock else f"{clock} s"


def _command_word(settings: dict[str, Any]) -> str:
    return str(settings.get("command") or "quiz").strip().lstrip("!").lower() or "quiz"


def _cost_words(settings: dict[str, Any]) -> str:
    return {"full": "the clue's value", "none": "nothing"}.get(str(settings.get("wrong_cost") or "half"),
                                                                "half the clue's value")


def _columns(settings: dict[str, Any]) -> int:
    return int(community.number(settings, "columns", 6, 3, cq.MOST_COLUMNS))


def _rounds(settings: dict[str, Any]) -> int:
    return 2 if str(settings.get("rounds") or "2") == "2" else 1


# Questions ------------------------------------------------------------------------------------------------------

def _fetch_once() -> None:
    try:
        with _LOCK:
            STOCK.step(cq.theme_categories(_STATE["settings"] or {}))
    finally:
        _STATE["fetching"] = False
        GAME.changed()


def _top_up(now: float) -> None:
    """One call to the question site on a helper thread, when the stock is short and the last call was long enough
    ago (the site asks for one every 5 seconds at most)."""
    if _STATE["fetching"] or time.time() - STOCK.last_call < cq.CALL_GAP_S or not STOCK.wanted():
        return
    _STATE["fetching"] = True
    threading.Thread(target=_fetch_once, name="canopy-quiz-questions", daemon=True).start()


_PACKS: dict[str, Any] = {"text": None, "packs": []}


def packs_of(settings: dict[str, Any]) -> list[cq.Pack]:
    """The streamer's own packs (the setting's CSV text, read once each time it changes)."""
    text = str(settings.get("my_packs") or "")
    if text != _PACKS["text"]:
        _PACKS["text"], _PACKS["packs"] = text, cq.read_packs(text) if text.strip() else []
    return _PACKS["packs"]


def _choices(settings: dict[str, Any], played: set[str]) -> list[tuple[str, Any]]:
    """Every category a board can take now, as ("site", id) or ("pack", PackCategory), in the order they're tried:
    from My Packs First, the packs' categories lead; mixed, all are shuffled together. A pack category with a clue
    played lately goes last, so it comes back only when nothing else is left."""
    source = str(settings.get("question_source") or "both")
    site = [("site", c) for c in cq.theme_categories(settings) if c in cq.CATEGORIES]
    packs = [("pack", cat) for pack in (packs_of(settings) if source != "site" else ()) for cat in pack.categories
             if cat.ready()]
    GAME.rng.shuffle(site)
    GAME.rng.shuffle(packs)
    fresh = [c for c in packs if not any(clue.id in played for clue in c[1].clues[:cq.ROWS])]
    stale = [c for c in packs if c not in fresh]
    if source == "packs":
        return fresh + site + stale
    mixed = fresh + site
    GAME.rng.shuffle(mixed)
    return mixed + stale


def _name_of(choice: tuple[str, Any]) -> str:
    return cq.CATEGORIES[choice[1]] if choice[0] == "site" else choice[1].name


def _column_of(choice: tuple[str, Any], played: set[str]) -> cq.Column | None:
    if choice[0] == "pack":
        return choice[1].column()
    return cq.column_from(cq.CATEGORIES[choice[1]], STOCK.clues.get(choice[1], []), GAME.rng, played)


def _deal(settings: dict[str, Any], first: tuple[str, ...] = ()) -> list[cq.Board] | None:
    """The game's boards. `first`: the categories chat voted for, one to lead each round."""
    columns = _columns(settings)
    boards: list[cq.Board] = []
    used: set[str] = set()
    with _LOCK:
        played = set(STOCK.played)
        order = _choices(settings, played)
        for round_no in range(1, _rounds(settings) + 1):
            lead = first[round_no - 1].lower() if len(first) >= round_no else ""
            tries = sorted(order, key=lambda c: _name_of(c).lower() != lead) if lead else order
            picked: list[cq.Column] = []
            for choice in tries:
                name = _name_of(choice).lower()
                if name in used:
                    continue
                column = _column_of(choice, played)
                if column is not None:
                    picked.append(column)
                    used.add(name)
                if len(picked) >= columns:
                    break
            if len(picked) < columns:
                return None
            boards.append(cq.Board(round_no, picked))
    return boards


def _spares(boards: list[cq.Board]) -> tuple[cq.Clue | None, cq.Clue | None]:
    """Two hard clues from categories not on the boards: Final Bloom's and the tiebreaker's."""
    on_board = {c.name for b in boards for c in b.columns}
    played = set(STOCK.played) | {clue.id for b in boards for c in b.columns for clue in c.clues}
    with _LOCK:
        pool = [c for cat, rows in STOCK.clues.items() if cq.CATEGORIES.get(cat) not in on_board
                for c in rows if c.id not in played]
    if not pool:  # offline with packs only: a pack clue not on the boards
        pool = [c for pack in packs_of(_STATE["settings"] or {}) for cat in pack.categories
                if cat.name not in on_board for c in cat.clues if c.id not in played]
    hard = [c for c in pool if c.difficulty == "hard"] or [c for c in pool if c.difficulty == "medium"] or pool
    GAME.rng.shuffle(hard)
    final = hard[0] if hard else None
    tie = next((c for c in hard[1:] if c.category != (final.category if final else "")), hard[1] if len(hard) > 1
               else None)
    return final, tie


def loading_words() -> str:
    settings = _STATE["settings"] or {}
    need = _columns(settings) * _rounds(settings)
    played = set(STOCK.played)
    ready = min(need, sum(1 for c in _choices(settings, played) if c[0] == "pack" or STOCK.ready(c[1])))
    if STOCK.error == "offline":
        return "Can't reach the question site. Check your internet connection."
    return f"Getting questions: {ready} of {need} categories ready"


# The game's moments ---------------------------------------------------------------------------------------------

# Chat votes for the categories ------------------------------------------------------------------------------------

def voting() -> bool:
    return _STATE.get("vote") is not None


def _vote_options(settings: dict[str, Any]) -> list[str]:
    """`vote_options` categories ready to play now, at random (none when fewer than 2 are ready)."""
    played = set(STOCK.played)
    with _LOCK:
        ready = [_name_of(c) for c in _choices(settings, played) if _column_of(c, played) is not None]
    names = list(dict.fromkeys(ready))
    GAME.rng.shuffle(names)
    names = names[:int(community.number(settings, "vote_options", 4, 2, 5))]
    return names if len(names) >= 2 else []


def start_vote(settings: dict[str, Any], now: float) -> bool:
    options = _vote_options(settings)
    if not options:
        return False
    secs = community.number(settings, "vote_s", 20, 10, 60)
    _STATE["vote"] = {"options": options, "until": now + secs, "votes": {}}
    listed = ", ".join(f"{n} {name}" for n, name in enumerate(options, 1))
    _say(f"Vote for a category: {listed}. Type its number in chat! {int(secs)} s.", settings)
    GAME.changed()
    return True


def vote(key: str, text: str) -> bool:
    """A chat line during the vote: "2", "!vote 2" or "!quiz vote 2". The viewer's last vote counts."""
    held = _STATE.get("vote")
    if held is None:
        return False
    words = text.strip().lower().lstrip("!").split()
    if words and words[0] in ("vote", _command_word(_STATE["settings"] or {})):
        words = words[1:] if words[0] == "vote" else words[2:] if words[1:2] == ["vote"] else []
    if len(words) != 1 or not words[0].isdigit() or not 1 <= int(words[0]) <= len(held["options"]):
        return False
    held["votes"][key] = int(words[0]) - 1
    GAME.changed()
    return True


def vote_counts() -> list[int]:
    held = _STATE.get("vote") or {"options": [], "votes": {}}
    counts = [0] * len(held["options"])
    for pick in held["votes"].values():
        counts[pick] += 1
    return counts


def end_vote(settings: dict[str, Any], now: float) -> None:
    """The vote is over: the most-voted category leads round one, the next one round two (ties at random)."""
    held = _STATE.pop("vote", None)
    if held is None:
        return
    counts = [sum(1 for v in held["votes"].values() if v == i) for i in range(len(held["options"]))]
    order = [i for i in range(len(counts)) if counts[i]]
    GAME.rng.shuffle(order)
    order.sort(key=lambda i: -counts[i])
    winners = tuple(held["options"][i] for i in order)
    if winners:
        _say(f"Chat picked {winners[0]}!", settings)
    start_game(settings, now, winners or ("",), voted=True)


def start_game(settings: dict[str, Any], now: float, first: tuple[str, ...] = (), voted: bool = False) -> None:
    """A new game (one already on is left alone). With too few questions in stock, it waits until they're in. With
    Category Vote on, chat votes first."""
    if GAME.state not in ("stopped", "over"):
        if GAME.held:
            resume(settings, now)
        return
    if voting():
        return
    if not voted and settings.get("category_vote", True) and not _STATE.get("loading") and start_vote(settings, now):
        return
    if voted:
        _STATE["first"] = tuple(f for f in first if f)
    boards = _deal(settings, _STATE.get("first") or ())
    if boards is None:
        _STATE["loading"] = True
        GAME.changed()
        log.info("canopy quiz: waiting for questions (%s)", loading_words())
        return
    _STATE["loading"], _STATE["first"] = False, ()
    final, tie = _spares(boards)
    places = _places(settings) or PLACES
    mode = str(settings.get("mode") or "everyone")
    if mode == "teams" and len(places) < 2:
        _say("Platform Teams needs at least two platforms live, so this game is Everyone Plays.", settings)
        settings, mode = {**settings, "mode": "everyone"}, "everyone"
    GAME.start(boards, now, final, tie, settings, places)
    log.info("canopy quiz: a %s game starts (%d rounds, %d categories each)", GAME.mode, len(boards),
             len(boards[0].columns))
    if GAME.mode == "contestants":
        _say(community.words(JOIN_WORDS, command=_command_word(settings), seats=GAME.seats,
                             secs=int(community.number(settings, "join_s", cq.JOIN_S_DEFAULT, 10, 120))), settings)
    elif GAME.mode == "teams":
        _say(community.words(TEAM_WORDS, teams=" vs ".join(PLACE_NAMES[p] for p in GAME.places),
                             cost=_cost_words(settings)), settings)
    else:
        _say(community.words(str(settings.get("start_words") or START_WORDS), cost=_cost_words(settings)), settings)


def end_game(settings: dict[str, Any], now: float) -> None:
    _STATE["loading"], _STATE["first"] = False, ()
    if _STATE.pop("vote", None) is not None:
        GAME.changed()
    if GAME.state in ("stopped", "over"):
        GAME.changed()
        return
    if GAME.state == "open":
        _happened([GAME.reveal(now, settings)], settings)
    _happened([GAME.finish(now)], settings)


def _happened(events: list[dict], settings: dict[str, Any]) -> None:
    """What the game did, for chat and the Leaves."""
    word = _command_word(settings)
    for event in events:
        kind = event["kind"]
        if kind == "open" and GAME.clue is not None and GAME.special:
            if settings.get("say_clues", True):
                _say({"acorn": f"Golden Acorn: {GAME.players[GAME.picker].name if GAME.picker in GAME.players else ''}"
                               f", answer in chat!",
                      "final": "Final Bloom is open: one answer each, in chat!",
                      "tie": "Tiebreaker is open: first right answer wins!"}[GAME.special], settings)
        elif kind == "open" and GAME.clue is not None and GAME.contest():
            if settings.get("say_clues", True):
                column = GAME.board.columns[GAME.tile[0]].name if GAME.tile else GAME.clue.category
                along = " Everyone else: answer in chat to play along." if settings.get("play_along", True) else ""
                _say(f"{column} for {GAME.value} is open! Contestants, type !buzz.{along}", settings)
        elif kind == "open" and GAME.clue is not None:
            if settings.get("say_clues", True):
                _say(community.words(str(settings.get("open_words") or OPEN_WORDS), category=GAME.clue.category
                                     if not GAME.tile else GAME.board.columns[GAME.tile[0]].name, value=GAME.value),
                     settings)
        elif kind == "clue":
            if GAME.clue is not None:
                with _LOCK:
                    STOCK.mark_played(GAME.clue)
                    STOCK.save()
            if GAME.state == "wager" and GAME.special == "acorn":
                picker = GAME.players[GAME.picker].name
                _say(f"🌰 Golden Acorn! {picker}, you play this one alone. Wager up to "
                     f"{GAME.most_wager(GAME.picker):,} points: !{word} wager 500 (or !{word} wager all), "
                     f"in {int(community.number(settings, 'wager_s', cq.WAGER_S_DEFAULT, 5, 60))} s.", settings)
        elif kind == "final" and GAME.clue is not None:
            with _LOCK:
                STOCK.mark_played(GAME.clue)
                STOCK.save()
            secs = int(community.number(settings, "final_wager_s", cq.FINAL_WAGER_S_DEFAULT, 10, 120))
            _say(f"Final Bloom! The category is {event['category']}. Everyone with points: wager some or all of "
                 f"them with !{word} wager <amount> in the next {secs} s. Then one clue, one answer each.", settings)
        elif kind == "tie" and GAME.clue is not None:
            with _LOCK:
                STOCK.mark_played(GAME.clue)
                STOCK.save()
            if event.get("teams"):
                _say(f"It's a tie between {' and '.join(event['names'])}! Tiebreaker: the first right answer wins it "
                     f"for their team.", settings)
            else:
                _say(f"It's a tie between {' and '.join(event['names'])}! Tiebreaker: the first right answer wins.",
                     settings)
        elif kind == "reveal":
            n = event["right"]
            got = ("Nobody got it." if n == 0 else f"{event['first'][0]} got it." if n == 1
                   else f"{n} got it. First: {', '.join(event['first'])}.")
            if event.get("special") == "acorn":
                got = (f"{event['first'][0]} wins {event['wager']:,} points!" if n
                       else f"That's {event['wager']:,} points lost.")
            elif event.get("special") == "tie":
                if GAME.mode == "teams" and n and event["first"]:
                    winner = next((p.platform for p in GAME.players.values() if p.name == event["first"][0]), "")
                    got = (f"{event['first'][0]} wins the tiebreaker for {PLACE_NAMES.get(winner, winner)}!" if winner
                           else f"{event['first'][0]} wins the tiebreaker!")
                else:
                    got = (f"{event['first'][0]} wins the tiebreaker!" if n
                           else "Nobody got it, so they share first place.")
            elif event.get("contest"):
                got = f"{event['first'][0]} got it!" if n else "Nobody got it."
                if event.get("along"):
                    got += f" {event['along']} playing along got it too."
            if event.get("wrong") and event.get("special") != "acorn":  # told now: any sooner would help the others
                got += f" Not this time: {sg.named(event['wrong'])}."
            if settings.get("say_answers", True):
                _say(community.words(str(settings.get("reveal_words") or REVEAL_WORDS), answer=event["answer"],
                                     got=got), settings)
        elif kind == "board":
            board = GAME.board
            if event.get("picker") and board is not None and settings.get("say_picks", True):
                tile = next(iter(board.open_tiles()), None)
                example = f"{board.columns[tile[0]].name.split()[0].lower()} {board.values[tile[1]]}" if tile else "1 100"
                _say(community.words(PICK_WORDS, name=event["picker"], command=word, example=example), settings)
        elif kind == "seated":
            names = ", ".join(f"{n} ({PLACE_NAMES.get(pl, pl)})" for n, pl in event["names"])
            _say(f"This game's contestants: {names}. {event['picker']} picks first! When the light shows, type "
                 f"!buzz, then your answer.", settings)
        elif kind == "no_contestants":
            _say("Nobody joined, so this game is Everyone Plays: when a clue's green bar shows, type your answer "
                 "in chat.", settings)
        elif kind == "buzzed":
            secs = int(community.number(settings, "contest_answer_s", cq.CONTEST_ANSWER_S_DEFAULT, 5, 30))
            _say(f"{event['name']} buzzed in! Type your answer in {secs} s.", settings)
        elif kind == "miss":
            lost = f" That's {event['lost']:,} off." if event.get("lost") else ""
            _say((f"Time's up for {event['name']}." if event.get("late") else f"No, {event['name']}, that's not it.")
                 + lost, settings)
        elif kind == "round":
            _say(f"Round {event['round']} of Canopy Quiz: the values double!", settings)
        elif kind == "over":
            _finish(event["results"], settings, event.get("teams"), event.get("along") or [])


def _finish(results: list[dict], settings: dict[str, Any], teams: list[dict] | None = None,
            along: list[dict] = ()) -> None:
    rate = int(community.number(settings, "leaf_rate", cq.LEAF_RATE_DEFAULT, 1, 1000))
    top = tuple(int(community.number(settings, f"top{i}_leaves", d, 0, 10000))
                for i, d in enumerate(cq.TOP_LEAVES_DEFAULT, 1))
    paid = 0
    for row, leaves in cq.leaves_for(results, rate, top):
        given = _reward(row["key"], row["name"], leaves, settings)
        row["leaves"] = given
        paid += given
    best = ", ".join(f"{i}. {r['name']} {r['score']:,}" for i, r in enumerate(results[:3], 1))
    top = f"{best}. Leaves are paid out." if best else "Nobody played this time."
    if teams:  # Platform Teams: the winning team's line first, and a bonus for everyone who played on it
        win = teams[0] if teams[0]["score"] > 0 and (len(teams) < 2 or teams[0]["score"] > teams[1]["score"]
                                                       or GAME.team_winner == teams[0]["place"]) else None
        bonus = int(community.number(settings, "team_leaves", 20, 0, 10000))
        if win is not None and bonus:
            for row in results:
                if row["platform"] == win["place"]:
                    given = _reward(row["key"], row["name"], bonus, settings)
                    row["leaves"] = int(row.get("leaves") or 0) + given
                    paid += given
        rest = ", ".join(f"{PLACE_NAMES[t['place']]} {t['score']:,}" for t in teams[1:])
        head = (f"{PLACE_NAMES[win['place']]} wins with {win['score']:,}!" if win is not None
                else "It's a draw between the teams!" if teams[0]["score"] > 0 else "No team scored this time.")
        top = f"{head} {('Then ' + rest + '.') if rest and win is not None else ''} {top}".replace("  ", " ")
    if along:
        top += " Best playing along: " + ", ".join(f"{a['name']} {a['score']:,}" for a in along) + "."
    if settings.get("month_board", True):
        _month_board(results, _resets(settings))
    log.info("canopy quiz: game over, %d players, %d Leaves paid", len(results), paid)
    _say(community.words(str(settings.get("over_words") or OVER_WORDS), top=top), settings)


def _resets(settings: dict[str, Any] | None = None) -> bool:
    """Reset Board Each Month (on unless the streamer turned it off): off, the board keeps counting."""
    return bool((settings if settings is not None else _STATE.get("settings") or {}).get("monthly_reset", True))


def _board_data() -> dict:
    """The board's file as shown now: an old month's board is empty when it resets each month."""
    data = community.load_json(community.account_file(WINS_FILE))
    if _resets() and data.get("month") != community.month_of(time.time()):
        return {}
    return data


def _month_board(results: list[dict], monthly: bool = True) -> None:
    """Each game's points (never below 0) and its winner go on the board: this month's, or (monthly off) one that
    keeps counting."""
    if not results:
        return
    path = community.account_file(WINS_FILE)
    data = community.load_json(path)
    month = community.month_of(time.time())
    if data.get("month") != month and monthly:
        data = {"month": month, "rows": {}}
    data["month"] = month
    rows = data.setdefault("rows", {})
    for i, r in enumerate(results):
        row = rows.setdefault(r["key"], {"name": r["name"], "points": 0, "wins": 0, "first": time.time()})
        row["name"] = r["name"]
        row["points"] = int(row.get("points", 0)) + max(0, int(r["score"]))
        row["wins"] = int(row.get("wins", 0)) + (1 if i == 0 and r["score"] > 0 else 0)
    if len(rows) > 2000:  # the smallest go first
        for key in sorted(rows, key=lambda k: rows[k]["points"])[:len(rows) - 2000]:
            del rows[key]
    community.save_json(path, data)


# The Twitch extension: the board and scores for everyone, each viewer's own place, private Final Bloom answers ---

EXT_TEXT = 300  # a clue's words at most, in the snapshot (the whole snapshot is 4 KB)


def extension_view(now_mono: float, now_wall: float) -> dict[str, Any] | None:
    """What every viewer's Quiz page shows (no game: None). Clue text only once answers are open, after it has been
    on stream a while, so the page never shows a clue before the video does; never a viewer's answer."""
    if GAME.state == "stopped":
        return None

    def wall(at: float) -> int:
        return int(round(now_wall + (at - now_mono)))

    out: dict[str, Any] = {"id": GAME.game_id, "state": "paused" if GAME.held else GAME.state, "mode": GAME.mode,
                           "r": GAME.round}
    board = GAME.board
    if board is not None and GAME.state not in ("joining", "over"):
        out["cats"] = [c.name[:25] for c in board.columns]
        out["vals"] = list(board.values)
        out["taken"] = [sum(1 << r for r in c.used) for c in board.columns]
    if GAME.state == "joining":
        out["join"] = {"ends": wall(GAME.join_until), "n": len(GAME.joined), "seats": GAME.seats}
    if GAME.state == "board" and GAME.picker in GAME.players:
        out["picker"] = GAME.players[GAME.picker].name[:25]
    if GAME.mode == "teams":
        out["teams"] = [[t["place"], t["score"], t["players"]] for t in (GAME.team_results or GAME.team_scores())]
    elif GAME.mode == "contestants" and GAME.contestants:
        out["seats"] = [[GAME.players[k].name[:25], GAME.players[k].score, GAME.players[k].platform,
                         "answering" if GAME.state == "answering" and k == GAME.answerer else ""]
                        for k in GAME.contestants]
    else:
        out["top"] = [[p.name[:25], p.score] for p in (GAME.ranked()[:5])]
    if GAME.clue is not None and GAME.state in ("open", "buzzed", "answering", "reveal"):
        column = board.columns[GAME.tile[0]].name if board is not None and GAME.tile else GAME.clue.category
        clue: dict[str, Any] = {"cat": column[:25], "val": GAME.value, "text": GAME.clue.text[:EXT_TEXT]}
        if GAME.special:
            clue["special"] = SPECIAL_NAMES[GAME.special]
        if GAME.state == "open":
            clue["ends"] = wall(GAME.close_at)
        if GAME.state == "answering" and GAME.answerer in GAME.players:
            clue["who"] = GAME.players[GAME.answerer].name[:25]
        if GAME.state == "reveal":
            clue["answer"] = GAME.clue.answer[:60]
            clue["got"] = sum(1 for a in GAME.answers.values() if a.right)
        out["clue"] = clue
    if GAME.special == "final" and GAME.state in ("wager", "open"):
        out["final"] = {"id": f"{GAME.game_id}f", "step": "wager" if GAME.state == "wager" else "answer",
                        "cat": GAME.clue.category[:25] if GAME.clue else "",
                        "ends": wall(GAME.wager_until if GAME.state == "wager" else GAME.close_at)}
    if GAME.state == "over" and GAME.results is not None:
        out["results"] = [[r["name"][:25], r["score"]] for r in GAME.results[:5]]
    return out


def extension_viewers() -> dict[str, list[int]]:
    """{Twitch id: [place this game, score this game, place this month, points this month]} for Twitch viewers who
    played this game or this month (no names: each viewer sees only their own)."""
    out: dict[str, list[int]] = {}
    if GAME.state != "stopped":
        for i, p in enumerate(GAME.ranked(), 1):
            place, _, uid = p.key.partition(":")
            if place == "twitch" and uid.isdigit():
                out[uid] = [i, p.score, 0, 0]
    data = _board_data()
    if data:
        rows = sorted((data.get("rows") or {}).items(), key=lambda kv: (-int(kv[1].get("points", 0)),
                                                                         kv[1].get("first", 0)))
        for i, (key, row) in enumerate(rows, 1):
            place, _, uid = key.partition(":")
            if place == "twitch" and uid.isdigit() and int(row.get("points", 0)) > 0:
                out.setdefault(uid, [0, 0, 0, 0])[2:] = [i, int(row["points"])]
    return out


def extension_answer(key: str, name: str, round_id: str, text: str, wager: Any = None, every: bool = False) -> str:
    """A Final Bloom wager or answer from the Twitch extension: played as if typed in Twitch chat, but nobody else
    sees it. What to tell that viewer (their own answer may be echoed back to them only)."""
    settings = _STATE.get("settings") or {}
    now = time.monotonic()
    if GAME.special != "final" or GAME.state not in ("wager", "open") or round_id != f"{GAME.game_id}f":
        return "Final Bloom isn't open right now."
    if key not in GAME.finalists:
        return "Only players with points this game play Final Bloom."
    if GAME.state == "wager":
        if not every and not isinstance(wager, int):
            return "Say how much to wager."
        got = GAME.wager(key, GAME.most_wager(key) if every else int(wager), now, settings)
        return f"Your wager is {got:,} points. The clue comes when every wager is in." if got is not None \
            else "Wagers are closed."
    text = cq.answer_of(text)
    if not text:
        return "Type your answer first."
    if key in GAME.answers:
        return "You've answered already: one answer each."
    if key not in GAME.wagers:
        return "Your wager didn't come in, so this one isn't yours to answer."
    got = GAME.answer(key, name, "twitch", text, now, settings)
    return f"Your answer is in: {got.text}. Nobody else sees it." if got is not None else "Answers are closed."


def command(text: str, name: str, key: str, platform: str, boss: bool, settings: dict[str, Any],
            now: float, at: float | None = None) -> str | None:
    """A !quiz line from chat: what it did, or None (not ours)."""
    word = _command_word(settings)
    parts = text.strip().split()
    if parts and parts[0].lower() in ("!buzz", "!join"):  # Contestants: the short ones
        parts = [f"!{word}", parts[0][1:].lower(), *parts[1:]]
    if not parts or parts[0].lower() != f"!{word}":
        return None
    sub = parts[1].lower() if len(parts) > 1 else ""
    here = (platform,)
    if sub == "join":
        if GAME.join(key, name, platform):
            log.debug("canopy quiz: %s joined", key)
        return "join"
    if sub in ("buzz", "b"):
        if GAME.buzz(key, platform, now if at is None else min(now, at), settings) == "early":
            log.debug("canopy quiz: %s buzzed early", key)
        return "buzz"
    controls = {"start": start_game, "end": end_game, "stop": end_game, "skip": skip, "pause": pause,
                "resume": resume, "close": close}
    if boss and sub in controls:
        controls[sub](settings, now)
        return sub
    if boss and sub in ("right", "wrong") and settings.get("mod_rulings", True):
        answer = " ".join(parts[2:])
        if not answer:
            _say(f"@{name} say which answer, like !{word} {sub} mars.", settings, here)
            return sub
        changed = GAME.rule(answer, sub == "right", settings)
        _say(f"@{name} counted \"{answer}\" {sub}: {changed} answer{'s' if changed != 1 else ''} changed." if changed
             else f"@{name} nobody's answer changed (no one typed \"{answer}\", or it's already {sub}).", settings, here)
        return sub
    if boss and sub == "undo" and settings.get("mod_rulings", True):
        GAME.undo(settings)
        return sub
    if sub in ("wager", "bet") and GAME.state == "wager":
        how = (parts[2].lower().replace(",", "") if len(parts) > 2 else "")
        amount = GAME.most_wager(key) if how in ("all", "max", "everything") else int(how) if how.isdigit() else None
        if amount is None:
            _say(f"@{name} say how much, like !{word} wager 500 (or !{word} wager all).", settings, here)
            return "wager"
        got = GAME.wager(key, amount, now, settings)
        if got is not None and GAME.special == "acorn":
            _say(f"{name} wagers {got:,}. Here's the clue!", settings)
        return "wager"
    if sub == "score":
        player = GAME.players.get(key)
        rank = next((i for i, p in enumerate(GAME.ranked(), 1) if p.key == key), None)
        _say(f"@{name} " + (f"you have {player.score:,} points, #{rank} this game." if player
                            else "you haven't answered yet this game."), settings, here)
        return "score"
    if sub and GAME.state == "board" and GAME.pick(key, parts[1:], now, settings):
        _happened([{"kind": "clue", "by": key}], settings)
        return "pick"
    if not sub:
        _say(f"@{name} Canopy Quiz: when a clue's green bar shows, type your answer in chat. Your first message "
             f"counts, and a wrong answer costs {_cost_words(settings)}.", settings, here)
        return "help"
    return ""


def read_chat(settings: dict[str, Any], now: float) -> None:
    version = FEED.version
    if version == _STATE["version"]:
        return
    _STATE["version"], lines = FEED.snapshot()
    if _STATE["seen"] is None:  # what chat said before the game was added isn't an answer now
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
        GAME.hear(key, name, message.platform)
        if voting():
            vote(key, message.text)
            continue
        if message.text.startswith("!"):
            command(message.text, name, key, message.platform, bool(MODS & set(message.badges)), settings, now,
                    line.at)
            continue
        GAME.answer(key, name, message.platform, message.text, now, settings)
    _STATE["seen"], _STATE["seen_same"] = newest, [line for line in lines if line.at == newest]


def tick(settings: dict[str, Any], now: float) -> None:
    """Once a second on the window thread: questions topped up, chat's answers, the game's clock."""
    _top_up(now)
    held = _STATE.get("vote")
    if held is not None and now >= held["until"]:
        end_vote(settings, now)
    elif _STATE["loading"] and GAME.state in ("stopped", "over"):
        start_game(settings, now, voted=True)
    elif settings.get("autopilot") and GAME.state in ("stopped", "over") and _live():
        # Autopilot: the next game starts by itself a while after the last one (the 24/7 stream, or playing along)
        ended = _STATE.get("played_at")  # the last look that saw a game on (None: none yet, start now)
        if ended is None or now - ended >= community.number(settings, "autopilot_gap_s", 120, 10, 3600):
            start_game(settings, now)
    if GAME.state not in ("stopped", "over") or voting():
        _STATE["played_at"] = now
    events: list[dict] = []
    if GAME.state == "reading" and now >= GAME.open_at and not GAME.held:  # open first: a line that came in since
        events += GAME.tick(now, settings)  # the green bar counts as an answer
    read_chat(settings, now)
    events += GAME.tick(now, settings)  # then close: the last second's lines were read above
    _happened(events, settings)


def playing_now(state: str) -> bool:
    return state not in ("stopped", "over")


def _live() -> bool:
    try:
        from sprigcast.plugin_hooks import live_for_viewers

        return live_for_viewers() is not None
    except Exception:  # noqa: BLE001
        return False


def look_now(api) -> None:
    settings = community.settings_of(api, KIND, CanopyQuizSource.defaults)
    if settings is None:
        if GAME.state not in ("stopped", "over"):
            GAME.state = "stopped"
            GAME.changed()
        _STATE["seen"], _STATE["loading"] = None, False
        _STATE.pop("vote", None)
        return
    _STATE["settings"] = settings
    tick(settings, time.monotonic())


_TIMER = community.every(1000, look_now)


# The controls: right-click, hotkeys, the Stream Deck, the phone ------------------------------------------------

def open_clue(settings: dict[str, Any], now: float, column: int | None = None, row: int | None = None) -> None:
    """Open a tile (the streamer's pick), or let SprigCast pick when none is named."""
    if GAME.state != "board":
        return
    opened = GAME.open_tile(column, row, now, settings) if column is not None and row is not None \
        else GAME.pick_any(now, settings)
    if opened:
        _happened([{"kind": "clue", "by": ""}], settings)


def close(settings: dict[str, Any], now: float) -> None:
    event = GAME.close_now(now, settings)
    if event is not None:
        _happened([event], settings)


def open_now(settings: dict[str, Any], now: float) -> None:
    """The host opens answers before the clue's reading time is up (or, in Contestants, ends the joining time)."""
    if voting():
        end_vote(settings, now)
    elif GAME.state == "joining" and not GAME.held:
        GAME.join_until = now
        _happened(GAME.tick(now, settings), settings)
    elif GAME.state == "reading" and not GAME.held:
        shift = max(0.0, GAME.open_at - now)
        GAME.open_at -= shift
        GAME.close_at -= shift
        _happened(GAME.tick(now, settings), settings)


def skip(settings: dict[str, Any], now: float) -> None:
    _happened(GAME.skip(now, settings), settings)


def next_round(settings: dict[str, Any], now: float) -> None:
    _happened(GAME.next_round(now, settings), settings)


def pause(settings: dict[str, Any], now: float) -> None:
    GAME.pause(now)


def resume(settings: dict[str, Any], now: float) -> None:
    GAME.resume(now)


def _need(api) -> dict[str, Any]:
    settings = community.settings_of(api, KIND, CanopyQuizSource.defaults)
    if settings is None:
        raise ApiError("not_found", "Add Canopy Quiz first (+ → Plugins → Canopy Quiz).")
    return settings


def _answer() -> dict[str, Any]:
    out: dict[str, Any] = {"state": "paused" if GAME.held else "loading" if _STATE["loading"] else GAME.state,
                           "round": GAME.round,
                           "scores": [{"name": p.name, "platform": p.platform, "score": p.score}
                                      for p in GAME.ranked()[:10]]}
    if _STATE["loading"]:
        out["loading"] = loading_words()
    if voting():
        out["state"] = "vote"
        out["vote"] = [{"category": n, "votes": c} for n, c in zip(_STATE["vote"]["options"], vote_counts())]
    board = GAME.board
    if board is not None:
        out["board"] = [{"category": c.name, "open": [board.values[r] for r in c.open_rows()]} for c in board.columns]
    if GAME.clue is not None and GAME.state in ("reading", "open", "buzzed", "answering", "reveal"):
        out["clue"] = {"category": board.columns[GAME.tile[0]].name if board and GAME.tile else GAME.clue.category,
                       "value": GAME.value, "text": GAME.clue.text, "answered": len(GAME.answers)}
    if GAME.state != "stopped":
        out["mode"] = GAME.mode
    if GAME.mode == "contestants":
        out["contestants"] = [GAME.players[k].name for k in GAME.contestants]
        if GAME.state == "joining":
            out["joined"] = len(GAME.joined)
        if GAME.answerer in GAME.players:
            out["answering"] = GAME.players[GAME.answerer].name
    if GAME.mode == "teams":
        out["teams"] = [{"platform": t["place"], "score": t["score"], "players": t["players"]}
                        for t in (GAME.team_results or GAME.team_scores())]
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


def _open(api, data):
    settings = _need(api)
    column, row = data.get("column"), data.get("row")
    try:
        column = None if column in (None, "") else int(column) - 1
        row = None if row in (None, "") else int(row) - 1
    except (TypeError, ValueError):
        raise ApiError("bad_field", "column and row are numbers from 1") from None
    if GAME.state != "board":
        raise ApiError("not_now", "A tile can be opened only while the board shows.")
    open_clue(settings, time.monotonic(), column, row)
    return _answer()


def _ruling(right: bool):
    def run(api, data):
        settings = _need(api)
        answer = str(data.get("answer") or "").strip()
        if not answer:
            raise ApiError("bad_field", "Say which answer (answer).")
        changed = GAME.rule(answer, right, settings)
        return {**_answer(), "changed": changed}
    return run


ACTIONS = {
    "quiz.start": ("Canopy Quiz: start a new game (a paused one carries on).", start_game, "Start game"),
    "quiz.end": ("Canopy Quiz: end the game now; Leaves are paid for the scores so far.", end_game, "End game"),
    "quiz.close": ("Canopy Quiz: open answers now (while the clue is read), or close them and show the answer.",
                   close, "Open or close answers"),
    "quiz.skip": ("Canopy Quiz: drop the clue on now (nobody scores) and go back to the board.", skip, "Skip clue"),
    "quiz.nextRound": ("Canopy Quiz: go to the next round now (or the end, in the last round).", next_round,
                       "Next round"),
    "quiz.pause": ("Canopy Quiz: pause the game (the clock stops).", pause, "Pause"),
    "quiz.resume": ("Canopy Quiz: carry on after a pause.", resume, "Carry on"),
}
register_action("quiz.get", "Canopy Quiz: the game on now, its board, the clue and the scores.", {}, _get)
register_action("quiz.start", ACTIONS["quiz.start"][0], {}, _act(start_game))
register_action("quiz.end", ACTIONS["quiz.end"][0], {}, _act(end_game))
register_action("quiz.close", ACTIONS["quiz.close"][0], {}, _act(close))
register_action("quiz.skip", ACTIONS["quiz.skip"][0], {}, _act(skip))
register_action("quiz.nextRound", ACTIONS["quiz.nextRound"][0], {}, _act(next_round))
register_action("quiz.pause", ACTIONS["quiz.pause"][0], {}, _act(pause))
register_action("quiz.resume", ACTIONS["quiz.resume"][0], {}, _act(resume))
register_action("quiz.open", "Canopy Quiz: open a tile (column and row from 1, top left first); none for "
                "SprigCast's pick.", {"column": "?category from 1, left to right", "row": "?row from 1, top down"},
                _open)
def _answers(api, data):
    _need(api)
    return {**_answer(), "answers": GAME.tally(), "answer": GAME.clue.answer if GAME.clue else
            ((GAME.last or {}).get("clue").answer if (GAME.last or {}).get("clue") else "")}


def _undo(api, data):
    settings = _need(api)
    return {**_answer(), "changed": GAME.undo(settings)}


register_action("quiz.answers", "Canopy Quiz: every different answer to the clue on now (or the last one), how many "
                "typed it and whether it counts, with the right answer (for the host only).", {}, _answers)
register_action("quiz.undo", "Canopy Quiz: take back the last right-or-wrong ruling.", {}, _undo)
register_action("quiz.accept", "Canopy Quiz: count an answer right after all (everyone who typed it).",
                {"answer": "the answer as typed"}, _ruling(True))
register_action("quiz.reject", "Canopy Quiz: count an answer wrong after all (everyone who typed it).",
                {"answer": "the answer as typed"}, _ruling(False))

HOTKEYS = {f"quiz:{do.split('.', 1)[1]}": (f"Canopy Quiz: {label.lower()}", _act(fn))
           for do, (_about, fn, label) in ACTIONS.items()}
HOTKEYS["quiz:open"] = ("Canopy Quiz: open a tile (SprigCast picks)", _act(lambda s, n: open_clue(s, n)))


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
    for do, (_about, fn, label) in ACTIONS.items():
        if do == "quiz.start" and playing and not GAME.held or do in ("quiz.end", "quiz.pause") and not playing:
            continue
        if do == "quiz.pause" and GAME.held or do == "quiz.resume" and not GAME.held:
            continue
        if do == "quiz.close" and GAME.state not in ("reading", "open") or do == "quiz.skip" \
                and GAME.state not in ("reading", "open") or do == "quiz.nextRound" and GAME.state not in ("board",):
            continue
        add(label, lambda fn=fn: _act(fn)(api, {}))
    if GAME.state == "board" and not GAME.held:
        add("Open a Tile (SprigCast Picks)", lambda: _act(lambda s, n: open_clue(s, n))(api, {}))


register_item_menu(_menu)


# The board ------------------------------------------------------------------------------------------------------

def view(now: float) -> dict[str, Any]:
    """What the board shows now, as plain values (painted on the pictures lane)."""
    state = "paused" if GAME.held else "vote" if voting() else "loading" if _STATE["loading"] and GAME.state in (
        "stopped", "over") else GAME.state
    gains = GAME.gains if GAME.state in ("reveal", "board") and 0 <= now - GAME.revealed_at < GAIN_S else {}
    out: dict[str, Any] = {"state": state, "round": GAME.round,
                           "top": [(p.name, p.score, p.platform, gains.get(p.key, 0)) for p in GAME.ranked()[:5]]}
    if state == "loading":
        out["loading"] = loading_words()
    if state == "vote":
        held = _STATE["vote"]
        out["vote"] = {"options": tuple(zip(held["options"], vote_counts())),
                       "secs": cq.clock(max(0.0, held["until"] - now))}
        out["top"], out["round"] = (), 0
        return out
    if GAME.state != "stopped":
        out["mode"] = GAME.mode
    if GAME.state == "joining":
        out["join"] = {"secs": cq.clock(max(0.0, GAME.join_until - now)), "count": len(GAME.joined),
                       "seats": GAME.seats, "names": tuple(n for n, _pl in list(GAME.joined.values())[:8])}
    if GAME.mode == "contestants" and GAME.contestants:
        def status(key: str) -> str:
            if GAME.state == "answering" and key == GAME.answerer:
                return "answering"
            if GAME.state in ("open", "buzzed", "answering") and GAME.contest() and key in GAME.tried:
                return "out"
            if GAME.state == "board" and key == GAME.picker:
                return "picks"
            return ""
        out["seats"] = tuple((GAME.players[k].name, GAME.players[k].score, GAME.players[k].platform,
                              gains.get(k, 0), status(k)) for k in GAME.contestants)
    if GAME.mode == "teams" and GAME.state != "stopped":
        out["teams"] = tuple((t["place"], t["score"], t["players"],
                              sum(g for k, g in gains.items() if k in GAME.players
                                  and GAME.players[k].platform == t["place"]))
                             for t in (GAME.team_results or GAME.team_scores()))
    board = GAME.board
    if board is not None and GAME.state not in ("stopped", "over", "joining"):
        out["columns"] = [(c.name, tuple(r in c.used for r in range(len(c.clues)))) for c in board.columns]
        out["values"] = board.values
        if GAME.state == "board" and GAME.picker in GAME.players:
            out["picker"] = GAME.players[GAME.picker].name
            out["pick_left"] = cq.clock(GAME.pick_until - now) if GAME.pick_until is not None else ""
    if GAME.state == "wager" and GAME.clue is not None:
        column = board.columns[GAME.tile[0]].name if board is not None and GAME.tile else GAME.clue.category
        out["wager"] = {"kind": GAME.special, "category": column, "secs": cq.clock(max(0.0, GAME.wager_until - now)),
                        "name": GAME.players[GAME.picker].name if GAME.special == "acorn" else "",
                        "most": GAME.most_wager(GAME.picker) if GAME.special == "acorn" else 0,
                        "count": len(GAME.wagers), "of": len(GAME.finalists)}
    if GAME.clue is not None and GAME.state in ("reading", "open", "buzzed", "answering", "reveal"):
        column = board.columns[GAME.tile[0]].name if board is not None and GAME.tile else GAME.clue.category
        out["clue"] = {"category": column, "value": GAME.value, "text": GAME.clue.text, "tile": GAME.tile}
        if GAME.special:
            out["clue"]["special"] = SPECIAL_NAMES[GAME.special]
            if GAME.special == "acorn":
                out["clue"]["value"] = GAME.wagers.get(GAME.picker, 0)
        since = now - GAME.opened_at
        if GAME.state == "reading" and 0 <= since < GROW_S and not GAME.held:  # it grows out of its tile
            out["clue"]["grow"] = int(since / GROW_S * GROW_STEPS)
        if GAME.state == "reading":
            out["clue"]["ready"] = cq.clock(GAME.open_at - now)
        elif GAME.state == "buzzed":  # the clock stops while the buzzes are weighed
            span = community.number(_STATE["settings"], "buzz_s", cq.BUZZ_S_DEFAULT, 5, 30)
            out["clue"]["buzzed"] = True
            out["clue"]["left"] = round(max(0.0, min(1.0, GAME.buzz_left / max(1.0, span))), 2)
            out["clue"]["secs"] = cq.clock(GAME.buzz_left)
        elif GAME.state == "answering":
            player = GAME.players[GAME.answerer]
            out["clue"]["answering"] = {"name": player.name, "platform": player.platform,
                                        "secs": cq.clock(max(0.0, GAME.answer_until - now)),
                                        "left": round(max(0.0, min(1.0, (GAME.answer_until - now)
                                                                   / max(1.0, GAME.answer_span))), 2)}
        elif GAME.state == "open":
            span = max(1.0, GAME.close_at - GAME.open_at)
            if GAME.contest():
                out["clue"]["buzz"] = True
                span = community.number(_STATE["settings"], "buzz_s", cq.BUZZ_S_DEFAULT, 5, 30)
            out["clue"]["left"] = round(max(0.0, min(1.0, (GAME.close_at - now) / span)), 2)
            out["clue"]["secs"] = cq.clock(max(0.0, GAME.close_at - now))
            out["clue"]["counts"] = tuple(sorted(GAME.counts().items()))
            out["clue"]["hurry"] = GAME.close_at - now <= 5.0
        else:
            right = sorted((a for a in GAME.answers.values() if a.right), key=lambda a: a.at)
            out["clue"]["answer"] = GAME.clue.answer
            out["clue"]["right"] = len(right)
            out["clue"]["answered"] = len(GAME.answers)
            out["clue"]["first"] = tuple((a.name, a.platform, a.points) for a in right[:cq.NAMES_SHOWN])
            since = now - GAME.revealed_at
            if 0 <= since < POP_S:
                out["clue"]["pop"] = int(since / POP_S * POP_STEPS)
            shown = int(max(0.0, since - POP_S) / NAME_S) + 1
            if shown < len(out["clue"]["first"]):
                out["clue"]["shown"] = shown
    if GAME.state == "between":
        out["next_round"] = GAME.round + 1
    if GAME.state == "over" and GAME.results is not None:
        out["results"] = tuple((r["name"], r["score"], r["platform"], int(r.get("leaves") or 0))
                               for r in GAME.results[:5])
    return out


def _key(v: dict[str, Any]) -> tuple:
    return tuple(sorted((k, repr(x)) for k, x in v.items()))


SPECIAL_NAMES = {"acorn": "Golden Acorn", "final": "Final Bloom", "tie": "Tiebreaker"}
GROW_S, GROW_STEPS = 0.45, 9  # a clue grows out of its tile over this long, in this many frames
POP_S, POP_STEPS = 0.36, 6  # the answer pops in
NAME_S = 0.22  # each right name slides in this long after the last
GAIN_S = 4.0  # what a clue gave each player shows beside their score this long


def _ease(share: float) -> float:
    """Ease out: quick at first, settling softly (every timed move in SprigCast eases)."""
    share = max(0.0, min(1.0, share))
    return 1 - (1 - share) ** 3


def paint(v: dict[str, Any], settings: dict[str, Any], detail: float = 1.0):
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

    image, p = painted.canvas(W, H, detail)
    text_color = qcolor(str(settings.get("text_color") or "#f2f7f3"))
    accent = qcolor(str(settings.get("accent_color") or "#4fd88f"))
    gold = qcolor(str(settings.get("value_color") or "#f2c14e"))
    tile = qcolor(str(settings.get("tile_color") or "#1f3a2e"))
    base = qcolor(str(settings.get("card_color") or "#0f1814f0"))
    muted = QColor(text_color.red(), text_color.green(), text_color.blue(), 150)
    shade = QColor(0, 0, 0, 120)
    family = str(settings.get("font") or "") or "Nunito"

    def alpha(color: QColor, a: int) -> QColor:
        return QColor(color.red(), color.green(), color.blue(), a)

    def font(size: float, weight=QFont.Weight.Bold) -> QFont:
        f = QFont(family)
        f.setPixelSize(max(1, round(size)))
        f.setWeight(weight)
        return f

    def text(rect: QRectF, words: str, size: float, color: QColor, align=Qt.AlignmentFlag.AlignLeft,
             weight=QFont.Weight.Bold, wrap: bool = False, shadow: bool = False) -> None:
        p.setFont(font(size, weight))
        flags = int(align | Qt.AlignmentFlag.AlignVCenter) | (int(Qt.TextFlag.TextWordWrap) if wrap else 0)
        if shadow:  # a soft dark copy under it, so gold reads on any tile
            p.setPen(shade)
            p.drawText(rect.translated(0, max(1.5, size / 22)), flags, words)
        p.setPen(color)
        p.drawText(rect, flags, words)
        p.setPen(Qt.PenStyle.NoPen)  # shapes drawn after it have no outline unless they ask

    def fitted(words: str, size: float, rect: QRectF, weight=QFont.Weight.Bold, wrap: bool = False) -> float:
        while size > 10:
            metrics = QFontMetricsF(font(size, weight))
            if wrap:
                room = metrics.boundingRect(rect, int(Qt.TextFlag.TextWordWrap), words)
                if room.height() <= rect.height() and room.width() <= rect.width():
                    break
            elif metrics.horizontalAdvance(words) <= rect.width():
                break
            size -= 1
        return size

    def slab(rect: QRectF, color: QColor, radius: float = 14.0, edge: QColor | None = None, lit: bool = True) -> None:
        """A raised tile: lighter at the top, a faint lit top edge, and an optional outline."""
        path = QPainterPath()
        path.addRoundedRect(rect, radius, radius)
        fill = QLinearGradient(rect.topLeft(), rect.bottomLeft())
        fill.setColorAt(0.0, color.lighter(118) if lit else color)
        fill.setColorAt(1.0, color.darker(112) if lit else color)
        p.fillPath(path, fill)
        if lit:
            p.setPen(QPen(QColor(255, 255, 255, 22), 1.5))
            p.drawLine(QPointF(rect.x() + radius, rect.y() + 1.5), QPointF(rect.right() - radius, rect.y() + 1.5))
        if edge is not None:
            p.setPen(QPen(edge, 3))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(path)
        p.setPen(Qt.PenStyle.NoPen)

    def leaf(x: float, y: float, long: float, turn: float, color: QColor) -> None:
        path = QPainterPath()
        path.moveTo(0, 0)
        path.cubicTo(long * 0.3, -long * 0.32, long * 0.72, -long * 0.26, long, 0)
        path.cubicTo(long * 0.72, long * 0.26, long * 0.3, long * 0.32, 0, 0)
        p.save()
        p.translate(x, y)
        p.rotate(turn)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(color)
        p.drawPath(path)
        p.restore()

    def fine_leaf(x: float, y: float, long: float, turn: float, color: QColor, shade: int = 255) -> None:
        """A leaf with a light-to-deep fill along its length, a midrib and side veins (the corner sprays)."""
        path = QPainterPath()
        path.moveTo(0, 0)
        path.cubicTo(long * 0.22, -long * 0.36, long * 0.7, -long * 0.3, long, 0)
        path.cubicTo(long * 0.7, long * 0.3, long * 0.22, long * 0.36, 0, 0)
        p.save()
        p.translate(x, y)
        p.rotate(turn)
        fill = QLinearGradient(0, -long * 0.3, long * 0.6, long * 0.3)
        fill.setColorAt(0.0, alpha(color.lighter(150), shade))
        fill.setColorAt(1.0, alpha(color.darker(140), shade))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(fill)
        p.drawPath(path)
        vein = QPen(alpha(color.lighter(185), int(shade * 0.55)), max(1.0, long / 70))
        vein.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(vein)
        p.drawLine(QPointF(long * 0.04, 0), QPointF(long * 0.9, 0))
        for k in (0.28, 0.48, 0.68):
            for side in (-1, 1):
                p.drawLine(QPointF(long * k, 0), QPointF(long * (k + 0.13), side * long * 0.15))
        p.restore()

    def spray(x: float, y: float, scale: float, turn: float, shade: int) -> None:
        """Four leaves off one curved stem, for the card's corners."""
        p.save()
        p.translate(x, y)
        p.rotate(turn)
        stem = QPainterPath()
        stem.moveTo(0, 0)
        stem.quadTo(70 * scale, -8 * scale, 150 * scale, 6 * scale)
        pen = QPen(alpha(accent.darker(150), shade), 3 * scale)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(stem)
        for at, long, side in ((0.18, 92, -1), (0.42, 104, 1), (0.66, 86, -1), (1.0, 110, 0)):
            point = stem.pointAtPercent(at)
            fine_leaf(point.x(), point.y(), long * scale, -52 * side if side else 4, accent, shade)
        p.restore()

    def canopy_mark(cx: float, cy: float, r: float) -> None:
        """The game's mark: a small round tree canopy over a trunk, lit from above."""
        p.save()
        p.setPen(Qt.PenStyle.NoPen)
        trunk = QPainterPath()
        trunk.moveTo(cx - r * 0.14, cy + r * 1.05)
        trunk.lineTo(cx - r * 0.08, cy + r * 0.5)
        trunk.lineTo(cx + r * 0.08, cy + r * 0.5)
        trunk.lineTo(cx + r * 0.14, cy + r * 1.05)
        trunk.closeSubpath()
        p.setBrush(QColor("#8a5a34"))
        p.drawPath(trunk)
        crown = QPainterPath()
        crown.setFillRule(Qt.FillRule.WindingFill)
        for dx, dy, rr in ((-0.5, 0.05, 0.55), (0.5, 0.05, 0.55), (0.0, -0.32, 0.66), (-0.22, 0.25, 0.5),
                           (0.24, 0.25, 0.5)):
            crown.addEllipse(QPointF(cx + dx * r, cy + dy * r), rr * r, rr * r)
        crown = crown.simplified()
        fill = QLinearGradient(cx, cy - r, cx, cy + r * 0.8)
        fill.setColorAt(0.0, accent.lighter(135))
        fill.setColorAt(1.0, accent.darker(150))
        p.setBrush(fill)
        p.drawPath(crown)
        p.setBrush(QColor(255, 255, 255, 60))
        p.drawEllipse(QPointF(cx - r * 0.2, cy - r * 0.5), r * 0.26, r * 0.15)
        p.restore()

    def golden_acorn(cx: float, cy: float, r: float) -> None:
        """A shining gold acorn under a brown cap, with a small stem."""
        p.save()
        p.setPen(Qt.PenStyle.NoPen)
        nut = QPainterPath()
        nut.moveTo(cx - r * 0.78, cy - r * 0.1)
        nut.cubicTo(cx - r * 0.82, cy + r * 0.7, cx - r * 0.2, cy + r * 1.05, cx, cy + r * 1.15)
        nut.cubicTo(cx + r * 0.2, cy + r * 1.05, cx + r * 0.82, cy + r * 0.7, cx + r * 0.78, cy - r * 0.1)
        nut.closeSubpath()
        fill = QLinearGradient(cx - r, cy - r * 0.2, cx + r, cy + r)
        fill.setColorAt(0.0, gold.lighter(140))
        fill.setColorAt(0.55, gold)
        fill.setColorAt(1.0, gold.darker(160))
        p.setBrush(fill)
        p.drawPath(nut)
        p.setBrush(QColor(255, 255, 255, 110))
        p.drawEllipse(QPointF(cx - r * 0.36, cy + r * 0.3), r * 0.13, r * 0.3)
        cap = QPainterPath()
        cap.moveTo(cx - r * 0.95, cy)
        cap.cubicTo(cx - r * 0.9, cy - r * 0.75, cx + r * 0.9, cy - r * 0.75, cx + r * 0.95, cy)
        cap.cubicTo(cx + r * 0.5, cy + r * 0.16, cx - r * 0.5, cy + r * 0.16, cx - r * 0.95, cy)
        brown = QLinearGradient(cx, cy - r * 0.7, cx, cy + r * 0.1)
        brown.setColorAt(0.0, QColor("#a0703f"))
        brown.setColorAt(1.0, QColor("#5e3b1e"))
        p.setBrush(brown)
        p.drawPath(cap)
        p.save()
        p.setClipPath(cap)
        p.setPen(QPen(QColor(0, 0, 0, 55), max(1.0, r / 22)))
        for k in range(-5, 6):  # the cap's cross-hatch
            x = cx + k * r * 0.22
            p.drawLine(QPointF(x - r * 0.4, cy - r * 0.8), QPointF(x + r * 0.4, cy + r * 0.2))
            p.drawLine(QPointF(x + r * 0.4, cy - r * 0.8), QPointF(x - r * 0.4, cy + r * 0.2))
        p.restore()
        stem = QPen(QColor("#5e3b1e"), r * 0.14)
        stem.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(stem)
        p.drawLine(QPointF(cx, cy - r * 0.52), QPointF(cx + r * 0.16, cy - r * 0.86))
        p.restore()

    # the card: deep greens, a soft light from above, leaf sprays in the corners
    card = QPainterPath()
    card.addRoundedRect(QRectF(4, 4, W - 8, H - 8), 36, 36)
    back = QLinearGradient(0, 0, 0, H)
    back.setColorAt(0.0, base.lighter(130))
    back.setColorAt(1.0, base)
    p.fillPath(card, back)
    p.save()
    p.setClipPath(card)
    glow = QRadialGradient(QPointF(W * 0.38, 40), 620)
    glow.setColorAt(0.0, alpha(accent, 34))
    glow.setColorAt(1.0, alpha(accent, 0))
    p.fillRect(QRectF(0, 0, W, H), glow)
    for x, y, scale, turn in ((W + 6, 18, 1.15, 165), (W - 70, -10, 0.8, 118), (-6, H - 10, 1.2, -22),
                              (130, H + 14, 0.8, -64)):
        spray(x, y, scale, turn, 34)
    p.restore()
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(alpha(accent, 80), 3))
    p.drawPath(card)

    title = str(settings.get("title") or "Canopy Quiz")
    state = v.get("state")
    canopy_mark(50, 46, 24)
    size = fitted(title, 40, QRectF(0, 0, 560, 56), QFont.Weight.Black)
    text(QRectF(80, 22, 560, 56), title, size, accent, weight=QFont.Weight.Black)
    if v.get("round") and state not in ("stopped", "over", "loading", "vote"):
        after = 80 + QFontMetricsF(font(size, QFont.Weight.Black)).horizontalAdvance(title) + 18
        words = f"ROUND {v['round']}"
        pill = QRectF(after, 32, QFontMetricsF(font(20, QFont.Weight.Black)).horizontalAdvance(words) + 30, 36)
        p.setPen(QPen(gold, 2))
        p.setBrush(alpha(gold, 28))
        p.drawRoundedRect(pill, 18, 18)
        text(pill, words, 20, gold, Qt.AlignmentFlag.AlignCenter, QFont.Weight.Black)
    right = "Paused" if state == "paused" else (
        f"{v['picker']} picks" + (f" · {v['pick_left']}" if v.get("pick_left") else "")) if v.get("picker") else ""
    if right:
        text(QRectF(800, 22, W - 840, 56), right, fitted(right, 26, QRectF(0, 0, W - 840, 56)), gold,
             Qt.AlignmentFlag.AlignRight)

    area = QRectF(40, 92, 900, 560)  # the board (or the clue over it); the scores sit to its right
    gap = 8.0
    columns = v.get("columns")
    clue = v.get("clue")
    grow = None if clue is None else clue.get("grow")
    wager = v.get("wager")
    board_shows = columns is not None and (clue is None or grow is not None) and wager is None

    def tile_rect(c: int, r: int, count: int) -> QRectF:
        wide = (area.width() - gap * (count - 1)) / max(1, count)
        tall = (area.height() - gap * 5) / 6
        return QRectF(area.x() + c * (wide + gap), area.y() + (r + 1) * (tall + gap), wide, tall)

    if board_shows:
        count = len(columns)
        for c, (name, used) in enumerate(columns):
            head = tile_rect(c, -1, count)
            slab(head, tile.darker(150), 12, lit=False)
            inner = head.adjusted(8, 4, -8, -4)
            text(inner, name.upper(), fitted(name.upper(), 20, inner, QFont.Weight.Black, wrap=True), text_color,
                 Qt.AlignmentFlag.AlignHCenter, QFont.Weight.Black, wrap=True)
            for r, gone in enumerate(used):
                box = tile_rect(c, r, count)
                if gone and not (clue is not None and clue.get("tile") == (c, r)):
                    slab(box, QColor(255, 255, 255, 8), 12, lit=False)
                    leaf(box.center().x() - 10, box.center().y() + 6, 22, -35, alpha(accent, 34))
                else:
                    slab(box, tile, 12)
                    text(box, f"{v['values'][r]:,}", 40, gold, Qt.AlignmentFlag.AlignCenter, QFont.Weight.Black,
                         shadow=True)
    if wager is not None:  # a Golden Acorn found, or Final Bloom's category: wagers first
        slab(area, tile.darker(108), 24, edge=alpha(gold, 200))
        glow = QRadialGradient(area.center() - QPointF(0, 90), 300)
        glow.setColorAt(0.0, alpha(gold, 60))
        glow.setColorAt(1.0, alpha(gold, 0))
        p.fillRect(area, glow)
        if wager["kind"] == "acorn":
            golden_acorn(area.center().x(), area.y() + 120, 62)
            head = "Golden Acorn!"
            lines = (f"{wager['name']} found it and plays it alone", f"Category: {wager['category']}",
                     f"Wager up to {wager['most']:,} points  ·  {_left(wager['secs'])}")
        else:
            canopy_mark(area.center().x(), area.y() + 112, 62)
            head = "Final Bloom"
            lines = ("Everyone with points wagers in chat", f"Category: {wager['category']}",
                     f"{wager['count']} of {wager['of']} in  ·  {_left(wager['secs'])}")
        text(QRectF(area.x(), area.y() + 196, area.width(), 84), head, 64, gold, Qt.AlignmentFlag.AlignHCenter,
             QFont.Weight.Black, shadow=True)
        y = area.y() + 300
        for i, line in enumerate(lines):
            box = QRectF(area.x() + 30, y, area.width() - 60, 56)
            text(box, line, fitted(line, 36 if i == 1 else 30, box), text_color if i else accent,
                 Qt.AlignmentFlag.AlignHCenter, QFont.Weight.Black if i == 1 else QFont.Weight.Bold)
            y += 64
        command = f"!{_command_word(settings)} wager 500"
        text(QRectF(area.x(), area.bottom() - 70, area.width(), 50), f"Type {command}  ·  or wager all", 26, muted,
             Qt.AlignmentFlag.AlignHCenter)
    elif clue is not None:
        full = QRectF(area)
        share = 1.0
        if grow is not None and columns is not None and clue.get("tile") is not None:
            share = _ease(grow / GROW_STEPS)
            start = tile_rect(*clue["tile"], len(columns))
            full = QRectF(start.x() + (area.x() - start.x()) * share, start.y() + (area.y() - start.y()) * share,
                          start.width() + (area.width() - start.width()) * share,
                          start.height() + (area.height() - start.height()) * share)
        slab(full, tile, 12 + 12 * share, edge=alpha(gold, int(60 + 140 * share)))
        if share < 1.0:  # still growing: only its value shows, getting bigger
            text(full, f"{clue['value']:,}", 40 + 60 * share, gold, Qt.AlignmentFlag.AlignCenter, QFont.Weight.Black,
                 shadow=True)
        else:
            top = f"{clue['category'].upper()}  ·  {clue['value']:,}"
            if clue.get("special") == "Golden Acorn":
                top = f"GOLDEN ACORN  ·  {clue['category'].upper()}  ·  WAGER {clue['value']:,}"
            elif clue.get("special"):
                top = f"{clue['special'].upper()}  ·  {clue['category'].upper()}"
            text(QRectF(area.x() + 30, area.y() + 18, area.width() - 60, 44), top,
                 fitted(top, 28, QRectF(0, 0, area.width() - 60, 44), QFont.Weight.Black), gold,
                 Qt.AlignmentFlag.AlignHCenter, QFont.Weight.Black)
            body = QRectF(area.x() + 40, area.y() + 72, area.width() - 80, 300)
            if clue.get("answer") is None:
                text(body, clue["text"], fitted(clue["text"], 46, body, wrap=True), text_color,
                     Qt.AlignmentFlag.AlignHCenter, wrap=True, shadow=True)
            else:
                small = QRectF(body.x(), body.y(), body.width(), 120)
                text(small, clue["text"], fitted(clue["text"], 28, small, wrap=True), muted,
                     Qt.AlignmentFlag.AlignHCenter, wrap=True)
                pop = clue.get("pop", POP_STEPS)
                grow_by = 1.0 + 0.35 * (1 - _ease(pop / POP_STEPS))
                big = QRectF(body.x(), body.y() + 130, body.width(), 120)
                answer = clue["answer"]
                size = fitted(answer, 62, big, QFont.Weight.Black, wrap=True)
                text(big.adjusted(-60, -20, 60, 20), answer, size * grow_by, gold, Qt.AlignmentFlag.AlignHCenter,
                     QFont.Weight.Black, wrap=True, shadow=True)
            foot = QRectF(area.x() + 30, area.bottom() - 170, area.width() - 60, 150)
            if clue.get("ready") is not None:  # read it first: answers open after Fair Start
                bar = QRectF(foot.x(), foot.y() + 40, foot.width(), 18)
                p.setBrush(QColor("#e6c55a"))
                p.drawRoundedRect(bar, 9, 9)
                text(QRectF(foot.x(), foot.y() + 70, foot.width(), 50), f"Get ready… answers open in {clue['ready']}",
                     30, text_color, Qt.AlignmentFlag.AlignHCenter)
            elif clue.get("answering") is not None:  # Contestants: who buzzed in, and their time to answer
                who = clue["answering"]
                bar = QRectF(foot.x(), foot.y() + 40, foot.width(), 18)
                p.setBrush(QColor(255, 255, 255, 30))
                p.drawRoundedRect(bar, 9, 9)
                if who["left"] > 0:
                    p.setBrush(gold)
                    p.drawRoundedRect(QRectF(bar.x(), bar.y(), max(18.0, bar.width() * who["left"]), bar.height()),
                                      9, 9)
                line = f"{who['name']} buzzed in: answer now!  ·  {_left(who['secs'])}"
                row = QRectF(foot.x() + 30, foot.y() + 70, foot.width() - 30, 50)
                size = fitted(line, 32, row, QFont.Weight.Black)
                wide = QFontMetricsF(font(size, QFont.Weight.Black)).horizontalAdvance(line)
                dot_x = row.center().x() - wide / 2 - 26
                p.setBrush(QColor(PLACE_COLORS.get(who["platform"], "#8fd16a")))
                p.drawEllipse(QRectF(dot_x, row.center().y() - 8, 16, 16))
                text(row, line, size, gold, Qt.AlignmentFlag.AlignHCenter, QFont.Weight.Black)
            elif clue.get("left") is not None:  # answers open: the green bar runs down (red in the last seconds)
                bar = QRectF(foot.x(), foot.y() + 40, foot.width(), 18)
                p.setBrush(QColor(255, 255, 255, 30))
                p.drawRoundedRect(bar, 9, 9)
                hurry = clue.get("hurry")
                if clue["left"] > 0:
                    p.setBrush(QColor("#ff7a6b") if hurry else accent)
                    p.drawRoundedRect(QRectF(bar.x(), bar.y(), max(18.0, bar.width() * clue["left"]), bar.height()), 9, 9)
                counts = dict(clue.get("counts") or ())
                total = sum(counts.values())
                line = f"Answer in chat! · {_left(clue['secs'])}" + (
                    f" · {total:,} answered (" + ", ".join(f"{PLACE_NAMES[k]} {counts[k]:,}" for k in PLACES
                                                        if counts.get(k)) + ")" if total else "")
                if clue.get("buzzed"):
                    line = "Buzz!  ·  Who was first?"
                elif clue.get("buzz"):
                    line = f"Contestants: type !buzz  ·  {_left(clue['secs'])}" + (
                        "  ·  Everyone else: play along in chat" if settings.get("play_along", True) else "")
                text(QRectF(foot.x(), foot.y() + 70, foot.width(), 50), line,
                     fitted(line, 30, QRectF(0, 0, foot.width(), 50)), QColor("#ff9a8e") if hurry else text_color,
                     Qt.AlignmentFlag.AlignHCenter)
            else:  # the answer: who got it, sliding in one after another
                n = clue.get("right", 0)
                line = "Nobody got it" if not n else f"{n:,} of {clue.get('answered', 0):,} got it"
                text(QRectF(foot.x(), foot.y(), foot.width(), 44), line, 30, accent if n else muted,
                     Qt.AlignmentFlag.AlignHCenter)
                names = clue.get("first") or ()
                shown = clue.get("shown", len(names))
                room = foot.width() / max(1, len(names)) if names else foot.width()
                chip_size = min((fitted(f"{n} +{pts:,}", 24, QRectF(0, 0, room - 60, 46)) for n, _pl, pts in names),
                                default=24)  # one size for every chip
                for i, (name, place, points) in enumerate(names[:shown]):
                    x = foot.x() + i * room
                    chip = QRectF(x + 6, foot.y() + 58, room - 12, 46)
                    p.setBrush(QColor(0, 0, 0, 60))
                    p.drawRoundedRect(chip, 23, 23)
                    p.setBrush(QColor(PLACE_COLORS.get(place, "#8fd16a")))
                    p.drawEllipse(QRectF(chip.x() + 14, chip.center().y() - 7, 14, 14))
                    words = f"{name} +{points:,}"
                    inner = QRectF(chip.x() + 36, chip.y(), chip.width() - 48, chip.height())
                    text(inner, words, chip_size, text_color)
    elif not board_shows:  # no game on: a panel says what's next
        slab(area, tile.darker(115), 24)
        if state == "over" and v.get("results") is not None:
            text(QRectF(area.x(), area.y() + 30, area.width(), 70), "Final Scores", 54, gold,
                 Qt.AlignmentFlag.AlignHCenter, QFont.Weight.Black, shadow=True)
            y = area.y() + 130
            for i, (name, score, place, leaves) in enumerate(v["results"]):
                p.setBrush(QColor(PLACE_COLORS.get(place, "#8fd16a")))
                p.drawEllipse(QRectF(area.x() + 106, y + 20, 16, 16))
                line = f"{i + 1}. {name}"
                text(QRectF(area.x() + 140, y, 400, 56), line, fitted(line, 36, QRectF(0, 0, 400, 56)),
                     gold if i == 0 else text_color)
                got = f"{score:,}" + (f" · +{leaves:,} Leaves" if leaves else "")
                text(QRectF(area.x() + 540, y, 280, 56), got, fitted(got, 26, QRectF(0, 0, 280, 56)),
                     accent if score >= 0 else QColor("#ff7a6b"), Qt.AlignmentFlag.AlignRight)
                y += 66
            if not v["results"]:
                text(QRectF(area.x(), area.y() + 230, area.width(), 60), "Nobody played this time", 34, muted,
                     Qt.AlignmentFlag.AlignHCenter)
        elif state == "vote" and v.get("vote") is not None:
            held = v["vote"]
            text(QRectF(area.x(), area.y() + 34, area.width(), 76), "Pick a Category", 56, gold,
                 Qt.AlignmentFlag.AlignHCenter, QFont.Weight.Black, shadow=True)
            ask = f"Type a number in chat  ·  {held['secs']} s"
            box = QRectF(area.x() + 30, area.y() + 116, area.width() - 60, 50)
            text(box, ask, fitted(ask, 32, box, QFont.Weight.Black), text_color, Qt.AlignmentFlag.AlignHCenter,
                 QFont.Weight.Black)
            options = held["options"]
            most = max([n for _name, n in options] + [1])
            row_h = 66.0
            y = area.y() + 190 + (5 - len(options)) * row_h / 2
            for i, (name, n) in enumerate(options):
                row = QRectF(area.x() + 60, y, area.width() - 120, row_h - 12)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(255, 255, 255, 14))
                p.drawRoundedRect(row, 14, 14)
                if n:
                    p.setBrush(alpha(accent, 60))
                    p.drawRoundedRect(QRectF(row.x(), row.y(), max(28.0, row.width() * n / most), row.height()), 14,
                                      14)
                disc = QRectF(row.x() + 10, row.y() + 7, row.height() - 14, row.height() - 14)
                p.setBrush(gold)
                p.drawEllipse(disc)
                text(disc, str(i + 1), 24, QColor("#14231b"), Qt.AlignmentFlag.AlignCenter, QFont.Weight.Black)
                room = QRectF(disc.right() + 16, row.y(), row.width() - disc.width() - 130, row.height())
                text(room, name, fitted(name, 30, room, QFont.Weight.Black), text_color, weight=QFont.Weight.Black)
                count = f"{n:,}"
                text(QRectF(row.right() - 100, row.y(), 86, row.height()), count, 28, gold,
                     Qt.AlignmentFlag.AlignRight, QFont.Weight.Black)
                y += row_h
        elif state == "joining" and v.get("join") is not None:
            join = v["join"]
            canopy_mark(area.center().x(), area.y() + 112, 62)
            text(QRectF(area.x(), area.y() + 196, area.width(), 84), "Contestants Wanted", 60, gold,
                 Qt.AlignmentFlag.AlignHCenter, QFont.Weight.Black, shadow=True)
            ask = f"Type !{_command_word(settings)} join to play  ·  {_left(join['secs'])}"
            box = QRectF(area.x() + 30, area.y() + 296, area.width() - 60, 56)
            text(box, ask, fitted(ask, 36, box, QFont.Weight.Black), text_color, Qt.AlignmentFlag.AlignHCenter,
                 QFont.Weight.Black)
            seats = f"{join['seats']} get picked to buzz in, everyone else plays along"
            box = QRectF(area.x() + 30, area.y() + 360, area.width() - 60, 46)
            text(box, seats, fitted(seats, 26, box), accent, Qt.AlignmentFlag.AlignHCenter)
            names = join.get("names") or ()
            who = (", ".join(names) + (f" and {join['count'] - len(names)} more" if join["count"] > len(names) else "")
                   if names else "Nobody yet")
            line = f"{join['count']} joined: {who}" if names else who
            box = QRectF(area.x() + 30, area.bottom() - 110, area.width() - 60, 80)
            text(box, line, fitted(line, 26, box, wrap=True), muted, Qt.AlignmentFlag.AlignHCenter, wrap=True)
        else:
            head = {"loading": "Getting the questions ready", "between": f"Round {v.get('next_round', 2)} is next",
                    "paused": "Paused"}.get(state, title)
            after = {"loading": v.get("loading") or "", "between": "The values double!",
                     "paused": "The game carries on soon"}.get(state, "A game starts when the streamer says")
            leaf(area.center().x() - 24, area.y() + 150, 48, -40, accent)
            leaf(area.center().x() - 20, area.y() + 150, 36, -110, alpha(accent, 170))
            text(QRectF(area.x(), area.y() + 190, area.width(), 80), head,
                 fitted(head, 56, QRectF(0, 0, area.width() - 40, 80), QFont.Weight.Black), gold,
                 Qt.AlignmentFlag.AlignHCenter, QFont.Weight.Black, shadow=True)
            text(QRectF(area.x() + 20, area.y() + 290, area.width() - 40, 60), after,
                 fitted(after, 30, QRectF(0, 0, area.width() - 40, 60)), text_color, Qt.AlignmentFlag.AlignHCenter)

    # the scores, right of the board: a medal for the top 3, and what the last clue gave each
    side = QRectF(964, 92, W - 964 - 40, 560)
    slab(side, QColor(255, 255, 255, 12), 24, lit=False)
    teams, seats = v.get("teams"), v.get("seats")
    text(QRectF(side.x(), side.y() + 14, side.width(), 44),
         "Teams" if teams else "Contestants" if seats or v.get("join") else "Scores", 30, accent, Qt.AlignmentFlag.AlignHCenter,
         QFont.Weight.Black)
    top = [] if teams or seats else (v.get("top") or [])
    if teams:  # Platform Teams: one bar each, in its platform's colour, filled to its share of the best score
        best = max([abs(t[1]) for t in teams] + [1])
        for i, (place, score, players, gain) in enumerate(teams):
            y = side.y() + 76 + i * 150
            color = QColor(PLACE_COLORS.get(place, "#8fd16a"))
            row = QRectF(side.x() + 16, y, side.width() - 32, 132)
            slab(row, alpha(color, 34), 16, edge=alpha(color, 150) if i == 0 and score > 0 else None, lit=False)
            text(QRectF(row.x() + 16, row.y() + 10, row.width() - 32, 36), PLACE_NAMES.get(place, place), 26,
                 text_color, Qt.AlignmentFlag.AlignLeft, QFont.Weight.Black)
            count = f"{players} playing" if players != 1 else "1 playing"
            text(QRectF(row.x() + 16, row.y() + 12, row.width() - 32, 32), count, 17, muted,
                 Qt.AlignmentFlag.AlignRight)
            text(QRectF(row.x() + 16, row.y() + 46, row.width() - 32, 44), f"{score:,}", 34,
                 gold if score >= 0 else QColor("#ff7a6b"), Qt.AlignmentFlag.AlignLeft, QFont.Weight.Black)
            if gain:
                words = f"{gain:+,}"
                wide = QFontMetricsF(font(18, QFont.Weight.Black)).horizontalAdvance(words) + 18
                pill = QRectF(row.right() - 16 - wide, row.y() + 54, wide, 26)
                tone = accent if gain > 0 else QColor("#ff7a6b")
                p.setBrush(alpha(tone, 40))
                p.setPen(QPen(tone, 1.5))
                p.drawRoundedRect(pill, 13, 13)
                p.setPen(Qt.PenStyle.NoPen)
                text(pill, words, 18, tone, Qt.AlignmentFlag.AlignCenter, QFont.Weight.Black)
            track = QRectF(row.x() + 16, row.bottom() - 26, row.width() - 32, 12)
            p.setBrush(QColor(0, 0, 0, 70))
            p.drawRoundedRect(track, 6, 6)
            if score > 0:
                p.setBrush(color)
                p.drawRoundedRect(QRectF(track.x(), track.y(), max(12.0, track.width() * score / best), 12), 6, 6)
    if seats:  # Contestants: a card each; whoever is answering lights up gold, a contestant who's had a go dims
        tall = min(150.0, (side.height() - 92 - 12 * (len(seats) - 1)) / max(1, len(seats)))
        for i, (name, score, place, gain, status) in enumerate(seats):
            y = side.y() + 76 + i * (tall + 12)
            row = QRectF(side.x() + 16, y, side.width() - 32, tall)
            lit = status == "answering"
            slab(row, alpha(gold, 46) if lit else QColor(255, 255, 255, 14 if status != "out" else 6), 16,
                 edge=gold if lit else alpha(accent, 140) if status == "picks" else None, lit=False)
            p.setBrush(QColor(PLACE_COLORS.get(place, "#8fd16a")))
            p.drawEllipse(QRectF(row.x() + 16, row.y() + 22, 14, 14))
            faded = muted if status == "out" else text_color
            text(QRectF(row.x() + 38, row.y() + 8, row.width() - 52, 40), name,
                 fitted(name, 24, QRectF(0, 0, row.width() - 52, 40)), faded)
            text(QRectF(row.x() + 16, row.y() + 50, row.width() - 32, 44), f"{score:,}", 32,
                 (gold if score >= 0 else QColor("#ff7a6b")) if status != "out" else muted,
                 Qt.AlignmentFlag.AlignLeft, QFont.Weight.Black)
            note = {"answering": "Answering", "picks": "Picks next", "out": "Had a go"}.get(status, "")
            if gain:
                words = f"{gain:+,}"
                wide = QFontMetricsF(font(18, QFont.Weight.Black)).horizontalAdvance(words) + 18
                pill = QRectF(row.right() - 16 - wide, row.y() + 58, wide, 26)
                tone = accent if gain > 0 else QColor("#ff7a6b")
                p.setBrush(alpha(tone, 40))
                p.setPen(QPen(tone, 1.5))
                p.drawRoundedRect(pill, 13, 13)
                p.setPen(Qt.PenStyle.NoPen)
                text(pill, words, 18, tone, Qt.AlignmentFlag.AlignCenter, QFont.Weight.Black)
            elif note and tall >= 120:
                text(QRectF(row.x() + 16, row.bottom() - 40, row.width() - 32, 30), note, 18,
                     gold if lit else accent if status == "picks" else muted, Qt.AlignmentFlag.AlignLeft,
                     QFont.Weight.Black)
    if not top and not teams and not seats:
        text(QRectF(side.x() + 16, side.y() + 80, side.width() - 32, 120),
             "The seats fill when joining ends" if v.get("join") else "Answer a clue to get on the board", 22,
             muted, Qt.AlignmentFlag.AlignHCenter, wrap=True)
    medals = (gold, QColor("#c9d3d8"), QColor("#d39a62"))
    for i, (name, score, place, *more) in enumerate(top):
        gain = more[0] if more else 0
        y = side.y() + 72 + i * 94
        medal = QRectF(side.x() + 14, y + 6, 30, 30)
        p.setBrush(medals[i] if i < 3 else QColor(255, 255, 255, 30))
        p.drawEllipse(medal)
        text(medal, str(i + 1), 17, QColor("#1b1b12") if i < 3 else text_color, Qt.AlignmentFlag.AlignCenter,
             QFont.Weight.Black)
        line = name
        text(QRectF(side.x() + 52, y, side.width() - 64, 40), line, fitted(line, 24, QRectF(0, 0, side.width() - 64, 40)),
             text_color)
        p.setBrush(QColor(PLACE_COLORS.get(place, "#8fd16a")))
        p.drawRoundedRect(QRectF(side.x() + 52, y + 50, 10, 10), 3, 3)
        text(QRectF(side.x() + 70, y + 36, 120, 38), f"{score:,}", 28, gold if score >= 0 else QColor("#ff7a6b"),
             Qt.AlignmentFlag.AlignLeft, QFont.Weight.Black)
        if gain:
            words = f"{gain:+,}"
            wide = QFontMetricsF(font(18, QFont.Weight.Black)).horizontalAdvance(words) + 18
            pill = QRectF(side.right() - 14 - wide, y + 42, wide, 26)
            color = accent if gain > 0 else QColor("#ff7a6b")
            p.setBrush(alpha(color, 40))
            p.setPen(QPen(color, 1.5))
            p.drawRoundedRect(pill, 13, 13)
            p.setPen(Qt.PenStyle.NoPen)
            text(pill, words, 18, color, Qt.AlignmentFlag.AlignCenter, QFont.Weight.Black)

    credit = str(cq.CREDIT)
    text(QRectF(40, H - 62, W - 80, 40), credit, fitted(credit, 18, QRectF(0, 0, W - 80, 40), QFont.Weight.DemiBold),
         muted, Qt.AlignmentFlag.AlignHCenter, QFont.Weight.DemiBold)
    p.end()
    return image


SAMPLE_COLUMNS = (("Science & Nature", (True, True, False, False, False)), ("History", (True, False, False, False, False)),
                  ("Geography", (False, False, False, False, False)), ("Video Games", (True, True, True, False, False)),
                  ("Music", (False, False, False, False, False)), ("Animals", (True, False, False, False, False)))
SAMPLE_TOP = [("Fernbeetle", 1240, "twitch"), ("Moplet", 900, "youtube"), ("Budling", 610, "kick"),
              ("Hootlet", 300, "twitch"), ("Kettlekit", -100, "youtube")]


def sample_view() -> dict[str, Any]:
    """A board part played, with stand-in viewers (the Preview)."""
    return {"state": "board", "round": 1, "columns": SAMPLE_COLUMNS, "values": cq.VALUES[1], "picker": "Fernbeetle",
            "pick_left": "9", "top": SAMPLE_TOP}


# The Preview's clue is a real one from the Open Trivia Database (Animals, hard), like every clue in a game.
def sample_clue() -> dict[str, Any]:
    return {"state": "open", "round": 1, "top": SAMPLE_TOP,
            "clue": {"category": "Animals", "value": 500, "text": "What is the collective noun for vultures?",
                     "left": 0.6, "secs": "12", "counts": (("kick", 2), ("twitch", 8), ("youtube", 4))}}


def sample_reveal() -> dict[str, Any]:
    return {"state": "reveal", "round": 1, "top": SAMPLE_TOP,
            "clue": {"category": "Animals", "value": 500, "text": "What is the collective noun for vultures?",
                     "answer": "Wake", "right": 3, "answered": 14,
                     "first": (("Fernbeetle", "twitch", 600), ("Moplet", "youtube", 600), ("Budling", "kick", 600))}}


@register(KIND)
class CanopyQuizSource(Source):
    label = "Canopy Quiz"
    defaults = {"command": "quiz", "mode": "everyone", "contestants": cq.CONTESTANTS_DEFAULT,
                "join_s": cq.JOIN_S_DEFAULT, "buzz_s": cq.BUZZ_S_DEFAULT,
                "contest_answer_s": cq.CONTEST_ANSWER_S_DEFAULT, "play_along": True, "team_score": "total",
                "team_leaves": 20, "rounds": "2", "columns": 6, "answer_s": cq.ANSWER_S_DEFAULT,
                "fair_start_s": cq.FAIR_START_S_DEFAULT, "youtube_extra_s": cq.YOUTUBE_EXTRA_S_DEFAULT,
                "reveal_s": cq.REVEAL_S_DEFAULT, "pick_s": cq.PICK_S_DEFAULT, "auto_pick": True,
                "wrong_cost": "half", "speed_bonus": True, "mod_rulings": True, "autopilot": False,
                "autopilot_gap_s": 120, "golden_acorns": True, "wager_s": cq.WAGER_S_DEFAULT, "final_bloom": True,
                "final_wager_s": cq.FINAL_WAGER_S_DEFAULT, "final_answer_s": cq.FINAL_ANSWER_S_DEFAULT,
                "tiebreaker": True, "month_board": True, "monthly_reset": True,
                "question_source": "both", **{f"theme_{k}": True for k in cq.THEMES}, "my_packs": "",
                "category_vote": True, "vote_options": 4, "vote_s": 20,
                "play_twitch": True, "play_youtube": True, "play_kick": True, "give_leaves": True,
                "leaf_rate": cq.LEAF_RATE_DEFAULT, "top1_leaves": cq.TOP_LEAVES_DEFAULT[0],
                "top2_leaves": cq.TOP_LEAVES_DEFAULT[1], "top3_leaves": cq.TOP_LEAVES_DEFAULT[2],
                "sounds": True, "sound_level": 80,
                **{f"sound_{n}": 100 for n in cqs.NAMES},
                "say_in_chat": True, "say_clues": True, "say_answers": True, "say_picks": True,
                "start_words": START_WORDS, "open_words": OPEN_WORDS, "reveal_words": REVEAL_WORDS,
                "over_words": OVER_WORDS,
                "title": "Canopy Quiz", "text_color": "#f2f7f3", "card_color": "#0f1814f0", "accent_color": "#4fd88f",
                "tile_color": "#1f3a2e", "value_color": "#f2c14e", "font": ""}
    choices = {"mode": [("everyone", "Everyone Plays"), ("contestants", "Contestants"), ("teams", "Teams")],
               "team_score": [("total", "Total of Its Players"), ("average", "Average per Player")],
               "rounds": [("2", "Two Rounds"), ("1", "One Round")],
               "question_source": [("both", "Mix Both"), ("packs", "Packs First"), ("site", "Open Trivia")],
               "wrong_cost": [("half", "Half the Value"), ("full", "The Full Value"), ("none", "Nothing")]}
    ranges = {"contestants": (1, 4, 1, ""), "join_s": (10, 120, 5, "s"), "buzz_s": (5, 30, 1, "s"),
              "contest_answer_s": (5, 30, 1, "s"), "team_leaves": (0, 10000, 5, " leaves"),
              "columns": (3, cq.MOST_COLUMNS, 1, ""), "vote_options": (2, 5, 1, ""), "vote_s": (10, 60, 1, "s"), "answer_s": (5, 120, 1, "s"), "fair_start_s": (0, 15, 1, "s"),
              "youtube_extra_s": (0, 15, 1, "s"), "autopilot_gap_s": (10, 3600, 10, "s"),
              "wager_s": (5, 60, 1, "s"), "final_wager_s": (10, 120, 5, "s"), "final_answer_s": (10, 120, 5, "s"), "reveal_s": (3, 30, 1, "s"), "pick_s": (3, 60, 1, "s"),
              "leaf_rate": (1, 1000, 1, " points"), "sound_level": (0, 200, 5, "%"),
              **{f"sound_{n}": (0, 200, 5, "%") for n in cqs.NAMES}, "top1_leaves": (0, 10000, 5, " leaves"),
              "top2_leaves": (0, 10000, 5, " leaves"), "top3_leaves": (0, 10000, 5, " leaves")}
    labels = {"mode": "Way to Play", "contestants": "Contestants", "join_s": "Time to Join",
              "buzz_s": "Time to Buzz In", "contest_answer_s": "Time to Answer After Buzzing",
              "play_along": "Chat Plays Along", "team_score": "Team Score", "team_leaves": "Winning Team Bonus",
              "command": "Chat Command", "rounds": "Rounds", "columns": "Categories per Round", "answer_s": "Answer Time",
              "fair_start_s": "Fair Start", "youtube_extra_s": "Extra Time for YouTube", "reveal_s": "Show the Answer For",
              "pick_s": "Time to Pick", "auto_pick": "Pick When Nobody Does",
              "wrong_cost": "A Wrong Answer Costs", "speed_bonus": "Speed Bonus",
              "mod_rulings": "Mods Can Rule", "autopilot": "Autopilot", "autopilot_gap_s": "Time Between Games",
              "golden_acorns": "Golden Acorns", "wager_s": "Golden Acorn Wager", "final_bloom": "Final Bloom",
              "final_wager_s": "Final Bloom Wager", "final_answer_s": "Final Bloom Answer", "tiebreaker": "Tiebreaker",
              "question_source": "Questions From", **{f"theme_{k}": v[0] for k, v in cq.THEMES.items()},
              "my_packs": "Your Packs", "category_vote": "Category Vote", "vote_options": "Categories to Vote On",
              "vote_s": "Vote Time", "month_board": "Add Games to the Board", "monthly_reset": "Reset Board Each Month",
              "play_twitch": "Twitch", "play_youtube": "YouTube", "play_kick": "Kick", "give_leaves": "Give Leaves",
              "leaf_rate": "Points for 1 Leaf", "top1_leaves": "First Place", "top2_leaves": "Second Place",
              "top3_leaves": "Third Place", "say_in_chat": "Talk in Chat", "say_clues": "When a Clue Opens",
              "say_answers": "The Answer", "say_picks": "Who Picks", "start_words": "Start Words",
              "open_words": "Clue Words", "reveal_words": "Answer Words", "over_words": "End Words",
              "title": "Title", "tile_color": "Tile Color", "value_color": "Value Color",
              "sounds": "Sounds", "sound_level": "Sound Level", **{f"sound_{n}": cqs.LABELS[n] for n in cqs.NAMES}}
    # (Petal 2026-12-27, the less-text rule for the shared plugin pop-up) no grey lines under the rows
    shows_when = {**{k: ("mode", ("contestants",)) for k in ("contestants", "join_s", "buzz_s", "contest_answer_s",
                                                             "play_along")},
                  "team_score": ("mode", ("teams",)), "team_leaves": ("mode", ("teams",)),
                  "leaf_rate": ("give_leaves", (True,)), "top1_leaves": ("give_leaves", (True,)),
                  "top2_leaves": ("give_leaves", (True,)), "top3_leaves": ("give_leaves", (True,)),
                  "pick_s": ("auto_pick", (True,)), "autopilot_gap_s": ("autopilot", (True,)),
                  "wager_s": ("golden_acorns", (True,)), "final_wager_s": ("final_bloom", (True,)),
                  "final_answer_s": ("final_bloom", (True,)), "say_clues": ("say_in_chat", (True,)),
                  "say_answers": ("say_in_chat", (True,)), "say_picks": ("say_in_chat", (True,)),
                  "start_words": ("say_in_chat", (True,)), "open_words": ("say_clues", (True,)),
                  "reveal_words": ("say_answers", (True,)), "over_words": ("say_in_chat", (True,)),
                  "my_packs": ("question_source", ("both", "packs")),
                  "vote_options": ("category_vote", (True,)), "vote_s": ("category_vote", (True,)),
                  "sound_level": ("sounds", (True,)), **{f"sound_{n}": ("sounds", (True,)) for n in cqs.NAMES}}
    long_text = ("start_words", "open_words", "reveal_words", "over_words")
    # (user 2026-12-27 "looks better", Petal's card drawing pc-08/quiz-settings) short steps of cards, Thyme's
    # shared pieces (app/step_cards.py): Way to Play as three cards, where chat plays as logo cards, the extras as
    # switch cards, the clocks in one step, each chat line with its own Edit Words, each sound's volume behind Choose
    step_tabs = {"Quick Start": "Start", "The Game": "Game", "Questions": "Questions", "Clocks": "Clocks", "Leaves": "Leaves",
                 "Sound and Chat": "Sound", "Leaderboard": "Board", "Pick a Look": "Look"}
    steps = (("Quick Start", ("mode", "contestants", "play_along", "team_score", "team_leaves", "command",
                              "play_twitch", "play_youtube", "play_kick")),
             ("The Game", ("rounds", "columns", "wrong_cost", "speed_bonus", "golden_acorns", "final_bloom",
                           "tiebreaker", "mod_rulings", "autopilot", "autopilot_gap_s")),
             ("Questions", ("question_source", "my_packs", *(f"theme_{k}" for k in cq.THEMES), "category_vote",
                            "vote_options", "vote_s")),
             ("Clocks", ("fair_start_s", "answer_s", "youtube_extra_s", "reveal_s", "auto_pick", "pick_s",
                         "join_s", "buzz_s", "contest_answer_s", "wager_s", "final_wager_s", "final_answer_s")),
             ("Leaves", ("give_leaves", "leaf_rate", "top1_leaves", "top2_leaves", "top3_leaves")),
             ("Sound and Chat", ("sounds", "sound_level", *(f"sound_{n}" for n in cqs.NAMES), "say_in_chat",
                                 "start_words", "over_words", "say_clues", "open_words", "say_answers",
                                 "reveal_words", "say_picks")),
             ("Leaderboard", ("month_board", "monthly_reset")),
             ("Pick a Look", ("title", "accent_color", "tile_color", "value_color", "text_color", "card_color",
                              "font")))
    step_bars = {"mode": "Way to Play", "play_twitch": "Chat Plays", "rounds": "Board", "speed_bonus": "Extras",
                 "autopilot": "Hosting", "question_source": "Questions From", "my_packs": "Your Packs",
                 "theme_general": "Themes", "category_vote": "Chat Votes", "fair_start_s": "Answers", "join_s": "Contestants", "wager_s": "Wagers", "give_leaves": "Leaves",
                 "top1_leaves": "Winners", "sounds": "Sound", "say_in_chat": "Chat Lines"}
    pick_cards = {"mode": {"everyone": ("people", "All of Chat Plays"), "contestants": ("mic", "A Few Buzz In"),
                           "teams": ("flag", "Chats Compete")},
                  "question_source": {"both": ("shapes", "Both Kinds"), "packs": ("layers", "Yours Go First"),
                                      "site": ("globe", "No Packs")}}
    # (Petal) the themes as low cards like Chat Plays: the name and the switch, no icon
    place_cards = ("play_twitch", "play_youtube", "play_kick", *(f"theme_{k}" for k in cq.THEMES))
    row_places = {"play_twitch": "twitch", "play_youtube": "youtube", "play_kick": "kick",
                  **{f"theme_{k}": "" for k in cq.THEMES}}
    switch_cards = {"speed_bonus": "stopwatch", "golden_acorns": "star", "final_bloom": "bloom",
                    "tiebreaker": "trophy", "mod_rulings": "lock"}
    number_pairs = {"vote_options": ("vote_s", "for")}  # (Petal: a short step) "4 for 20 s" on one row
    units = {"vote_options": "s"}
    own_fields = {"my_packs": lambda text, dialog: _pack_editor(text)}  # (plan step 6) packs as cards, CSV in and out
    opens = {f"sound_{cqs.NAMES[0]}": ("Each Sound", "Choose", tuple(f"sound_{n}" for n in cqs.NAMES))}
    edit_words = {"say_in_chat": ("start_words", "over_words"), "say_clues": ("open_words",),
                  "say_answers": ("reveal_words",)}
    board_above = ("month_board",)  # (Petal) in the board's card, under the table; Reset Board Each Month in Reset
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
        return paint(sample_view(), {**cls.defaults, **settings}, detail)

    def __init__(self, source_id: str, settings: dict[str, Any]):
        super().__init__(source_id, settings)
        self._frame = painted.Frame()
        self._card = painted.Aside(self._frame)
        self.status = "ok"
        self._heard = GAME.cues[-1][0] if GAME.cues else 0  # a moment from before this leaf came isn't played
        self._playing: list[list] = []  # [sound, at] playing now (mixer thread)
        self._quiet: np.ndarray | None = None
        cqs.warm()

    def read_block(self, count: int) -> np.ndarray:
        """Its sounds, mixed: each new moment of the game once (GAME.cues), each at its own volume. Nothing is made
        here: a sound not ready yet is skipped (cqs.warm makes them on its own thread)."""
        settings = {**self.defaults, **self.settings}
        cues = GAME.cues
        if cues and cues[-1][0] != self._heard:
            if settings.get("sounds", True):
                level = community.number(settings, "sound_level", 80, 0, 200) / 100
                for seq, name in cues:
                    sound = cqs.sfx(name) if seq > self._heard else None
                    own = community.number(settings, f"sound_{name}", 100, 0, 200) / 100
                    if sound is not None and level * own > 0:
                        self._playing.append([sound * (level * own), 0])
            self._heard = cues[-1][0]
        if not self._playing:
            if self._quiet is None or len(self._quiet) != count:
                self._quiet = np.zeros((count, 2), dtype=np.float32)
            return self._quiet
        block = np.zeros((count, 2), dtype=np.float32)
        for playing in self._playing:
            sound, at = playing
            part = sound[at:at + count]
            block[:len(part)] += part
            playing[1] = at + count
        self._playing = [p for p in self._playing if p[1] < len(p[0])][-6:]
        return block

    @property
    def size(self) -> tuple[int, int]:
        return W, H

    def update(self, settings: dict[str, Any]) -> None:
        super().update(settings)
        self._card.forget()

    def sleep(self) -> None:
        self._frame.release()

    def video_frame(self):
        settings = {**self.defaults, **self.settings}
        shown = view(time.monotonic())
        key = (_key(shown), repr(sorted(settings.items())), self.detail)
        return self._card.picture(key, paint, shown, settings, self.detail)


# Right-click > Preview: this plugin's own moments ----------------------------------------------------------------

moments.add(CanopyQuizSource, (("board", "The Board"), ("clue", "A Clue Open"), ("reveal", "The Answer")),
            lambda settings, moment, _gone, detail, _size: paint(
                {"board": sample_view, "clue": sample_clue, "reveal": sample_reveal}.get(moment, sample_view)(),
                settings, detail))


# The Host window (Tools → Canopy Quiz): the board to click, the answer only you see, chat's answers to rule on ---

HOST_EVERY_MS = 500  # the window looks again this often while it's open (and only rebuilds what changed)
_HOST: dict[str, Any] = {"window": None}


def _pack_editor(text: str):
    from sprigcast.app.quiz_packs import PackCards

    # (Petal) while a pack is open, the step's other panels step aside
    return PackCards(text, ("question_source", *(f"theme_{k}" for k in cq.THEMES), "category_vote", "vote_options",
                            "vote_s"))


def _host_settings(api) -> dict[str, Any] | None:
    return community.settings_of(api, KIND, CanopyQuizSource.defaults)


def open_host(api) -> None:
    """Show the Host window (one at a time; it raises the one already open)."""
    window = _HOST.get("window")
    if window is not None:
        try:
            window.show()
            window.raise_()
            window.activateWindow()
            return
        except RuntimeError:  # its Qt side was deleted
            _HOST["window"] = None
    window = HostWindow(api)
    _HOST["window"] = window
    from sprigcast.app.modal import over_popup

    over_popup(window)  # (opened from its settings pop-up: takes clicks while that is open)
    window.show()


def HostWindow(api):  # noqa: N802 (made on first use: no Qt at import, for the plugin helper and tests)
    from PySide6.QtCore import Qt, QTimer
    from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

    from sprigcast.app import build_stage, card, pop_look, theme

    class _Host(card.CardDialog):
        def __init__(self) -> None:
            super().__init__("Canopy Quiz: Host", None, width=760)
            self.setModal(False)
            self.api = api
            # (0.8 flat, Petal pc-08) head bar with the tile, flat sections edge to edge, rows as hairline lines
            self.flat_shell(build_stage.kind_tile(KIND) or ("info", "yellow"))  # the plugin's own tile
            self.body.setContentsMargins(0, 0, 0, 0)
            self.body.setSpacing(0)
            shut = QPushButton()
            shut.setToolTip("Close")
            shut.setAccessibleName("Close")
            shut.setCursor(Qt.CursorShape.PointingHandCursor)
            theme.make_cross(shut, 30, red=True)  # no Cancel here, so the red × closes it
            self._head.layout().addWidget(shut)
            self._seen = None
            game = QVBoxLayout()
            game.setContentsMargins(24, 12, 20, 14)
            game.setSpacing(10)
            self.status = pop_look.text("", pop_look.NOTE)
            game.addWidget(self.status)
            top_row = QHBoxLayout()
            top_row.setSpacing(8)
            self.b_start = self._button(top_row, "Start Game", pop_look.GO_PILL, lambda: self._do(start_game))
            self.b_pause = self._button(top_row, "Pause", pop_look.PLAIN_PILL, lambda: self._do(
                resume if GAME.held else pause))
            self.b_undo = self._button(top_row, "Undo", pop_look.PLAIN_PILL, self._undo)
            top_row.addStretch(1)
            self.b_end = self._button(top_row, "End Game", pop_look.REMOVE_PILL, lambda: self._do(end_game))
            game.addLayout(top_row)  # the game's own buttons stay in view on small screens
            self.body.addLayout(game)

            # The board
            box = self.flat_section("Board")
            self.grid = QGridLayout()
            self.grid.setSpacing(6)
            box.addLayout(self.grid)

            # The clue on now
            box = self.flat_section("Clue")
            self.clue = pop_look.text("", pop_look.BODY)
            box.addWidget(self.clue)
            row = QHBoxLayout()
            chip = QLabel("Only You See This")
            chip.setStyleSheet(f"color: {theme.ACCENT}; background: transparent; border: 1px solid {theme.SECTION_EDGE};"
                               " border-radius: 13px; padding: 4px 12px; font-weight: 700;")  # the quiet chip
            row.addWidget(chip)
            self.answer = pop_look.text("", f"color: {theme.WARN}; font-size: 18px; font-weight: 800;"
                                            " background: transparent;")
            row.addWidget(self.answer, 1)
            box.addLayout(row)
            buttons = QHBoxLayout()
            buttons.setSpacing(8)
            self.b_open = self._button(buttons, "Open Answers", pop_look.GO_PILL, lambda: self._do(open_now))
            self.b_show = self._button(buttons, "Show the Answer",
                                       theme.button_style(20, "9px 30px") + theme.APPLY_COLORS + pop_look.PILL_SHAPE,
                                       lambda: self._do(close_answers=True))
            self.b_skip = self._button(buttons, "Skip", pop_look.CLOSE_PILL, lambda: self._do(skip))
            self.b_next = self._button(buttons, "Next Round", pop_look.PLAIN_PILL, lambda: self._do(next_round))
            buttons.addStretch(1)
            box.addLayout(buttons)

            # Chat's answers: flat lines, one hairline under each
            box = self.flat_section("Chat's Answers", spacing=0, margins=(0, 0, 0, 8))
            self.answers = QVBoxLayout()
            self.answers.setSpacing(0)
            box.addLayout(self.answers)

            shut.clicked.connect(self.close)

            self._timer = QTimer(self)
            self._timer.setInterval(HOST_EVERY_MS)
            self._timer.timeout.connect(self.refresh)
            self.refresh()

        def _button(self, row, words, style, run) -> QPushButton:
            button = pop_look.button(words, style)
            button.clicked.connect(run)
            row.addWidget(button)
            return button

        def showEvent(self, event) -> None:  # noqa: N802
            super().showEvent(event)
            self._timer.start()  # it looks again only while it's open
            self.refresh()

        def hideEvent(self, event) -> None:  # noqa: N802
            self._timer.stop()
            super().hideEvent(event)

        def _do(self, fn=None, close_answers: bool = False) -> None:
            settings = _host_settings(self.api)
            if settings is None:
                return
            close(settings, time.monotonic()) if close_answers else fn(settings, time.monotonic())
            self.refresh()

        def _undo(self) -> None:
            settings = _host_settings(self.api)
            if settings is not None:
                GAME.undo(settings)
                self.refresh()

        def _rule(self, answer: str, right: bool) -> None:
            settings = _host_settings(self.api)
            if settings is not None:
                GAME.rule(answer, right, settings)
                self.refresh()

        def _open(self, column: int, row: int) -> None:
            settings = _host_settings(self.api)
            if settings is not None:
                open_clue(settings, time.monotonic(), column, row)
                self.refresh()

        def refresh(self) -> None:
            now = time.monotonic()
            settings = _host_settings(self.api)
            added = settings is not None
            state = "paused" if GAME.held else GAME.state
            board = GAME.board
            words = {"stopped": "No game on. Start one when you're ready.", "over": "The game is over.",
                     "board": "Pick a tile, or let the picker choose in chat.", "reading": "The clue is showing.",
                     "open": "Chat is answering.", "reveal": "The answer is showing.",
                     "between": "Round two is next.", "paused": "Paused.",
                     "joining": f"Chat is joining: {len(GAME.joined)} joined,"
                                f" {cq.clock(max(0.0, GAME.join_until - now))} s left.",
                     "buzzed": "Someone buzzed in.",
                     "answering": f"{GAME.players[GAME.answerer].name} buzzed in and is answering"
                                  f" ({cq.clock(max(0.0, GAME.answer_until - now))} s)."
                     if GAME.answerer in GAME.players else "",
                     "wager": "Golden Acorn: the picker is wagering." if GAME.special == "acorn"
                     else "Final Bloom: wagers are coming in."}.get(state, "")
            if GAME.state == "wager" and not GAME.held:
                words += f" {cq.clock(max(0.0, GAME.wager_until - now))} s left"
                if GAME.special == "final":
                    words += f", {len(GAME.wagers)} of {len(GAME.finalists)} in"
                words += "."
            elif GAME.special in ("final", "tie") and GAME.state in ("reading", "open", "reveal"):
                words = f"{SPECIAL_NAMES[GAME.special]}. " + words
            if not added:
                words = "Add Canopy Quiz first (+ → Plugins → Canopy Quiz)."
            elif voting():
                held = _STATE["vote"]
                words = (f"Chat is voting for a category: {sum(vote_counts())} voted,"
                         f" {cq.clock(max(0.0, held['until'] - now))} s left.")
            elif _STATE.get("loading"):
                words = loading_words()
            if GAME.state == "board" and GAME.picker in GAME.players and not GAME.held:
                words += f" {GAME.players[GAME.picker].name} picks next" + (
                    f" ({cq.clock(GAME.pick_until - now)} s)." if GAME.pick_until is not None else ".")
            if GAME.state == "open" and GAME.contest():
                words = (f"Contestants can buzz in: {cq.clock(max(0.0, GAME.close_at - now))} s left"
                         + (f", {len(GAME.along_answers)} playing along." if GAME.along_answers else "."))
            elif GAME.state == "open":
                words += f" {cq.clock(max(0.0, GAME.close_at - now))} s left, {len(GAME.answers)} answered."
            if GAME.mode != "everyone" and playing_now(GAME.state) and added:
                words = f"{MODE_NAMES[GAME.mode]}. " + words
            self.status.setText(words)
            playing = GAME.state not in ("stopped", "over")
            for button, on in ((self.b_start, added and not playing and not voting()),
                               (self.b_end, playing or voting()), (self.b_pause, playing),
                               (self.b_open, (GAME.state in ("reading", "joining") or voting()) and not GAME.held),
                               (self.b_show, GAME.state in ("open", "buzzed", "answering", "wager")
                                and not GAME.held),
                               (self.b_skip, GAME.state in ("reading", "open", "buzzed", "answering", "wager")),
                               (self.b_next, GAME.state in ("board", "reveal") and playing),
                               (self.b_undo, bool(GAME.rulings))):
                button.setEnabled(bool(on))
            self.b_pause.setText("Carry On" if GAME.held else "Pause")
            self.b_open.setText("End the Vote Now" if voting() else "Pick Contestants Now" if GAME.state == "joining"
                                else "Open Answers")
            key = (GAME.version, GAME.round, state, len(GAME.rulings))
            if key == self._seen:
                return
            self._seen = key
            self._fill_board(board)
            clue = GAME.clue if GAME.state in ("reading", "open", "buzzed", "answering", "reveal", "wager") else (GAME.last or {}).get("clue")
            if clue is not None:
                column = board.columns[GAME.tile[0]].name if board is not None and GAME.tile else clue.category
                worth = (f"{SPECIAL_NAMES[GAME.special]} · wager {GAME.wagers.get(GAME.picker, 0):,}"
                         if GAME.special == "acorn" else SPECIAL_NAMES.get(GAME.special) or f"{GAME.value:,}")
                self.clue.setText(f"{column} · {worth}\n{clue.text}" if GAME.clue is not None else
                                  f"Last clue: {clue.text}")
                self.answer.setText(clue.answer)
            else:
                self.clue.setText("No clue open.")
                self.answer.setText("")
            self._fill_answers()

        def _fill_board(self, board) -> None:
            while self.grid.count():
                item = self.grid.takeAt(0)
                if item.widget() is not None:
                    item.widget().deleteLater()
            if board is None:
                return
            can = GAME.state == "board" and not GAME.held
            for c, column in enumerate(board.columns):
                head = pop_look.text(column.name, pop_look.NAME, centre=True)
                self.grid.addWidget(head, 0, c)
                for r in range(len(column.clues)):
                    used = r in column.used
                    tile = QPushButton(f"✓ {board.values[r]}" if used else f"{board.values[r]}")
                    tile.setStyleSheet(theme.button_style(14, "8px 6px") + (
                        f"QPushButton:disabled {{ color: {theme.MUTED}; }}" if used else ""))
                    tile.setEnabled(can and not used)
                    tile.setToolTip("" if used else f"Open {column.name} for {board.values[r]}")
                    tile.setCursor(Qt.CursorShape.PointingHandCursor)
                    tile.clicked.connect(lambda _=False, c=c, r=r: self._open(c, r))
                    self.grid.addWidget(tile, r + 1, c)

        def _fill_answers(self) -> None:
            while self.answers.count():
                item = self.answers.takeAt(0)
                if item.widget() is not None:
                    item.widget().deleteLater()
            rows = GAME.tally()
            if not rows:
                empty = pop_look.text("Answers show here as chat types them.", pop_look.NOTE)
                empty.setContentsMargins(24, 12, 20, 6)
                self.answers.addWidget(empty)
                return
            for row in rows[:12]:
                line = QWidget()
                line.setObjectName("quizAnswer")
                line.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
                line.setStyleSheet(f"#quizAnswer {{ background: transparent; border: none;"
                                   f" border-bottom: 1px solid {theme.PANE_LINE}; }}")
                box = QHBoxLayout(line)
                box.setContentsMargins(24, 6, 20, 6)
                box.setSpacing(8)
                box.addWidget(pop_look.text(row["answer"], pop_look.NAME, wrap=False), 1)
                box.addWidget(pop_look.text(str(row["count"]), pop_look.BODY, wrap=False))
                mark = pop_look.text("Counts" if row["right"] else "Doesn't Count",
                                     f"color: {theme.ACCENT if row['right'] else theme.MUTED}; font-weight: 700;"
                                     " background: transparent;", wrap=False)
                box.addWidget(mark)
                right = pop_look.button("Right", pop_look.GO_PILL + card.BAR_BUTTON)
                wrong = pop_look.button("Wrong", pop_look.REMOVE_PILL + card.BAR_BUTTON)
                right.setFixedHeight(28)  # (Petal) row buttons are 28 px, air above and below in the row
                wrong.setFixedHeight(28)
                right.setEnabled(not row["right"])
                wrong.setEnabled(row["right"])
                right.clicked.connect(lambda _=False, a=row["answer"]: self._rule(a, True))
                wrong.clicked.connect(lambda _=False, a=row["answer"]: self._rule(a, False))
                box.addWidget(right)
                box.addWidget(wrong)
                self.answers.addWidget(line)
            if len(rows) > 12:
                more = pop_look.text(f"and {len(rows) - 12} more", pop_look.NOTE)
                more.setContentsMargins(24, 8, 20, 0)
                self.answers.addWidget(more)

    return _Host()


try:
    from sprigcast.plugin_hooks import register_tool

    register_tool("Canopy Quiz", open_host)
except Exception:  # noqa: BLE001 (an older SprigCast without plugin tools)
    log.debug("canopy quiz: no Tools entry", exc_info=True)


# The Leaderboard step in its settings, and Back Up, Restore and Clear Data in the pop-up's foot (user 2026-12-27:
# "a leaderboard within the plugin option", "all data should have a backup or clear option") --------------------

def _month_rows() -> list[tuple[str, dict]]:
    data = _board_data()
    return sorted((data.get("rows") or {}).items(), key=lambda kv: (-int(kv[1].get("points", 0)), kv[1].get("first", 0)))


def board_rows() -> list[tuple]:
    """This month's board, best first: who, their points, and the games they won."""
    return [(row.get("name", ""), f"{int(row.get('points', 0)):,}", f"{int(row.get('wins', 0)):,}")
            for _key, row in _month_rows() if int(row.get("points", 0)) > 0]


def reset_month_now() -> None:
    """Reset Now: this month's board starts again."""
    path = community.account_file(WINS_FILE)
    if path is not None:
        community.save_json(path, {"month": community.month_of(time.time()), "rows": {}})


if hasattr(community, "Leaderboard"):  # the shared plugin pop-up draws it
    CanopyQuizSource.leaderboard = community.Leaderboard("Leaderboard", ("Points", "Wins"), board_rows, None,
                                                         reset_month_now, files=(WINS_FILE,))
