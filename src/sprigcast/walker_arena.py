"""Duels and Battle Royale for Chat Walkers (user 2026-12-08, mockup 173): the rules and what the picture draws.

Duel:    !duel @name [stake]   challenge a walker; they have DUEL_ASK_S to type !accept. With the chat bot's Points
                               on (Tools > Chat Bot > Points), the winner takes the stake from the loser (at most
                               Most Stake). Without Points it's a friendly duel: no stake.
Royale:  !royale [entry]       you or a mod opens it; viewers type !join for Join Time seconds (each pays the entry
                               when knocked out, if Points are on). Round by round, walkers pair up and box; one of
                               each pair is knocked out; the last walker standing wins every entry.

Teams:   !teams [entry]        (you or a mod; Team Battles, off) viewers !join (or !join acorn / !join dew) and are
                               split into two teams; each round pairs one of each side; the last team with walkers
                               standing wins, and its members share the entries (and each gets the Win Bonus).
Cup:     !tourney [entry]      (you or a mod; Tournaments, off) up to CUP_MOST walkers join; they're drawn into a
                               bracket and box one match at a time (the bracket shows between matches); the last one
                               wins every entry.
Viewers can open a Battle Royale too (Viewers Start One, off): !royale costs them Cost to Start, and nobody can
start another for Wait Between minutes.
Wins (user 2026-12-23): every duel, royale, team and cup win is counted per viewer (this month and ever), kept in
chat-walkers-wins.json beside the account's other boards: !wins says yours, !champions the month's top three.

Fights (user 2026-12-25, battle plan part 3): every pair's fight is turn by turn between their critters, with
their levels, stats, moves and types (walker_battle): each turn the fighters' viewers may type a move's number, the
faster critter moves first, Health bars go down, and the first at 0 is knocked out. Royales, Team Battles and
Tournaments use the same rules with shorter turns. A fight phase lasts until every pair's fight is over.

Nothing is held back while it runs: points move only at the end of a duel (loser to winner) and as each walker is
knocked out (to the pot, paid to the winner), so a viewer who leaves never loses more than they had, and nothing
needs refunding. Points won from other viewers (stakes, entries) don't count as earned on the monthly board (Tansy, PR 2322); the
Win Bonus does. With Points on, the winner also gets the Win
Bonus (user 2026-12-17), made up rather than taken from anyone, so even a friendly duel or a free royale pays.

The picture reads state(now): a plain dict (see Arena.state). Used on the render thread only (chat_walkers reads
chat there); chat lines go out through community.say on a helper thread.
"""

from __future__ import annotations

import logging
import random
import time
from dataclasses import dataclass, field
from typing import Any

from sprigcast import community, walker_battle, walker_fight

DUEL_ASK_S = 30.0  # the challenged walker has this long to !accept
FIGHT_S = 7.2  # (before turn-by-turn fights: one royale round; kept for anything still asking)
DUEL_S = 9.4  # (a duel, the same)
LONGEST_S = 600.0  # a fight phase ends when its fights do; this is only a backstop
RUN_S = 0.9  # of each, running up to each other
DOWN_S = 2.1  # of each, after the last blow: down, and gone in a cloud of dust (walker_fight)
DONE_S = 6.0  # the winner's banner stays this long
APART_S = 0.9  # a royale round's knock-outs come one after another, not all in the same moment
COOLDOWN_S = 60.0  # one challenge per viewer this often
CHANGE_S = 3.0  # +N / -N floaters show this long
STAKE_DEFAULT = 100  # Most Stake
JOIN_DEFAULT = 60  # Join Time, seconds
BONUS_DEFAULT = 50  # Win Bonus (user 2026-12-17: duel and royale winners get rewarded points), from the house
MOST_FIGHTERS = 32
CUP_MOST = 16  # a bracket of at most 16 (four rounds): it stays watchable, one match at a time
CUP_FIGHT_S = 8.4  # (before turn-by-turn fights: one cup match)
NEXT_S = 3.2  # between cup matches: the bracket shows who's next
TEAMS = (("Acorn", "#f4b860"), ("Dew", "#6fd3e8"))  # (name, colour of its name tags and banner)
VIEWER_COST_DEFAULT = 200  # Cost to Start, for a viewer's own Battle Royale
VIEWER_WAIT_DEFAULT = 15  # Wait Between, minutes
WINS_SAY_S = 30.0  # one !wins / !champions answer per viewer this often

CHALLENGE = "{a} challenges {b} to a duel{for_stake}! {b}, type !accept within {secs} seconds."
NO_ANSWER = "{b} didn't answer {a}'s duel."
DUEL_WON = "{winner} wins the duel against {loser}{took}!"
ROYALE_OPEN = "Battle Royale! Type !join in the next {secs} seconds to get in{entry}."
ROYALE_FEW = "Not enough walkers joined the Battle Royale. Next time!"
ROYALE_START = "{count} walkers enter the Battle Royale. Fight!"
ROYALE_WON = "{winner} is the last walker standing and wins the Battle Royale{took}!"
HOUSE = "house:"  # a house walker's key (the garden's own, not a viewer): never given or charged points
HOUSE_ALONE = "Nobody joined, so the house walkers battle it out!"
HOUSE_TOO = "The house walkers join in. {count} walkers enter the Battle Royale. Fight!"
SHORT = "{name}, you need {stake} {points} for that."
VIEWER_OPENS = "{name} spent {cost} {points} to start a Battle Royale!"
VIEWER_WAIT = "{name}, the next viewer Battle Royale can start in {mins} min."
TEAMS_OPEN = "Team Battle! Type !join in the next {secs} seconds (or !join acorn / !join dew){entry}."
TEAMS_START = "Team Acorn ({a}) vs Team Dew ({b}). Fight!"
TEAMS_WON = "Team {team} wins the Team Battle{took}!"
CUP_OPEN = "Tournament! Type !join in the next {secs} seconds to get in the bracket (up to {most}){entry}."
CUP_START = "{count} walkers are in the bracket. First up: {a} vs {b}!"
CUP_WON = "{winner} wins the Tournament{took}!"
WINS = "{name}: {month} win{ms} this month, {all} in all ({duels} duel, {royales} royale, {teams} team, {cups} cup)."
NO_WINS = "{name}, no wins yet. Try !duel, or !join the next Battle Royale!"
CHAMPS = "This month's champions: {rows}."
NO_CHAMPS = "No wins this month yet. Be the first!"
CHAMPS_ALL = "Champions: {rows}."  # with Reset Each Month off
NO_CHAMPS_ALL = "No wins yet. Be the first!"
PICK_MOVES = "Type a move's number (1 to 4) to pick your critter's move each turn, or let it choose. !moves lists yours."


POINTS_LOOK_S = 1.0  # the chat bot's Points (on, and their name) are read again after this
_POINTS: list = [float("-inf"), None, "points"]  # [read at (time.monotonic()), chat_bot or None, their name]


def _points() -> list:
    """(Maple, 24/7 Mac build 16) a fight's banner asked for the Points twice a frame, each a copy of all the chat
    bot's settings under its lock: read once a second instead."""
    at = time.monotonic()
    if at - _POINTS[0] >= POINTS_LOOK_S or at < _POINTS[0]:
        bank, word = None, "points"
        try:
            from sprigcast import chat_bot

            points = chat_bot.load()["points"]
            bank, word = (chat_bot if points["enabled"] else None), str(points["name"] or "points")
        except Exception:  # noqa: BLE001 (no chat bot: friendly duels only)
            pass
        _POINTS[:] = [at, bank, word]
    return _POINTS


def _bank():
    """The chat bot's Points (sprigcast.chat_bot), or None while Points are off."""
    return _points()[1]


def _points_word() -> str:
    return _points()[2]


def _bonus(bank, settings: dict[str, Any]) -> int:
    if bank is None:
        return 0
    try:
        return max(0, min(100000, int(settings.get("win_bonus", BONUS_DEFAULT) or 0)))
    except (TypeError, ValueError):
        return BONUS_DEFAULT


def _save(bank) -> None:
    if bank is not None:
        try:
            bank.save_points()
        except Exception:  # noqa: BLE001 (saved with the next points save anyway)
            pass


def _pay(bank, key: str, name: str, moved: int, bonus: int) -> int:
    """Give a winner what they won: `moved` points came from other viewers (stakes, entries), so they don't count as
    earned on the monthly board, or betting often would climb it (Tansy, PR 2322); the Win Bonus is made up for
    them, so it does. The whole amount."""
    if bank is None:
        return 0
    if moved > 0:
        try:
            bank.add_points(key, moved, name, earned=False)
        except TypeError:  # (a Chat Bot from before earned=False)
            bank.add_points(key, moved, name)
    if bonus > 0:
        bank.add_points(key, bonus, name)
    return max(0, moved) + max(0, bonus)


def _take(bank, key: str, amount: int) -> int:
    """Take up to `amount` from a viewer: what they had, if less. What was taken."""
    if bank is None or amount <= 0:
        return 0
    have = bank.points_of(key)
    taken = min(have, amount)
    if taken:
        bank.add_points(key, -taken)
    return taken


class Wins:
    """Who won what: {"month": "2026-12", "rows": {key: {"name", "month", "all", "duel", "royale", "team", "cup"}}}.
    Saved after each win (a few a stream), per Twitch account like the other boards. House walkers never count."""

    KINDS = ("duel", "royale", "team", "cup")

    def __init__(self, path=None):
        self.path = path
        data = community.load_json(path)
        self.month = str(data.get("month") or "")
        self.rows: dict[str, dict] = dict(data.get("rows") or {})
        # past months' winners, oldest first: {"month", "name", "wins"} (the settings' Leaderboard shows them)
        self.winners: list[dict] = list(data.get("winners") or [])

    def _save(self) -> None:
        community.save_json(self.path, {"month": self.month, "rows": self.rows, "winners": self.winners[-24:]})

    def _roll(self, when: float) -> None:
        month = community.month_of(when)
        if month != self.month:  # a new month: this month's count starts again, the rest stays
            best = self.top(1, monthly=True, roll=False)
            if self.month and best:  # last month's winner is kept for Past Winners
                self.winners.append({"month": self.month, "name": best[0].get("name", ""),
                                     "wins": int(best[0].get("month", 0))})
            self.month = month
            for row in self.rows.values():
                row["month"] = 0
            if best:
                self._save()

    def won(self, key: str, name: str, kind: str, when: float | None = None) -> dict:
        self._roll(time.time() if when is None else when)
        row = self.rows.setdefault(key, {"name": name, "month": 0, "all": 0, **{k: 0 for k in self.KINDS}})
        row["name"] = name or row.get("name", "")
        for field_ in ("month", "all", kind):
            row[field_] = int(row.get(field_, 0)) + 1
        if len(self.rows) > 5000:  # the quietest go first
            del self.rows[min(self.rows, key=lambda k: (self.rows[k].get("all", 0), k))]
        self._save()
        return row

    def of(self, key: str, when: float | None = None) -> dict | None:
        self._roll(time.time() if when is None else when)
        return self.rows.get(key)

    def top(self, count: int = 3, when: float | None = None, monthly: bool = True, roll: bool = True) -> list[dict]:
        """Most wins first: this month's (monthly), or in all (Reset Each Month off)."""
        if roll:
            self._roll(time.time() if when is None else when)
        first, then = ("month", "all") if monthly else ("all", "month")
        rows = [r for r in self.rows.values() if int(r.get(first, 0)) > 0]
        return sorted(rows, key=lambda r: (-int(r.get(first, 0)), -int(r.get(then, 0)), r.get("name", "")))[:count]

    def reset_month(self) -> None:
        """Reset Now: this month's wins start again (nobody is made the month's winner; wins in all stay)."""
        for row in self.rows.values():
            row["month"] = 0
        self._save()


WINS_BOARD = community.board("chat-walkers-wins.json", Wins(community.account_file("chat-walkers-wins.json")),
                             Wins.__init__)


def count_win(key: str, name: str, kind: str) -> None:
    if not key.startswith(HOUSE) and key:
        try:
            WINS_BOARD.won(key, name, kind)
        except Exception:  # noqa: BLE001 (a board that can't save never stops the fight)
            pass


def wins_line(key: str, name: str) -> str:
    """!wins: what this viewer has won."""
    row = WINS_BOARD.of(key)
    if not row or not int(row.get("all", 0)):
        return NO_WINS.format(name=name)
    month = int(row.get("month", 0))
    return WINS.format(name=name, month=month, ms="" if month == 1 else "s", all=int(row.get("all", 0)),
                       duels=int(row.get("duel", 0)), royales=int(row.get("royale", 0)),
                       teams=int(row.get("team", 0)), cups=int(row.get("cup", 0)))


def champions_line(monthly: bool = True) -> str:
    """!champions: this month's top three (in all, with Reset Each Month off)."""
    rows = WINS_BOARD.top(3, monthly=monthly)
    if not rows:
        return NO_CHAMPS if monthly else NO_CHAMPS_ALL
    field_ = "month" if monthly else "all"
    return (CHAMPS if monthly else CHAMPS_ALL).format(rows=", ".join(f"{i + 1}. {r.get('name', '')} ({int(r.get(field_, 0))})"
                                        for i, r in enumerate(rows)))


@dataclass
class Arena:
    mode: str = ""  # "", "duel" or "royale"
    phase: str = ""  # duel: ask, fight, done; royale: join, fight, done
    names: dict[str, str] = field(default_factory=dict)  # key -> shown name, everyone in it
    fighters: list[str] = field(default_factory=list)  # keys still in (a duel: challenger, challenged)
    out: list[str] = field(default_factory=list)  # keys knocked out, in order
    pairs: list[tuple[str, str]] = field(default_factory=list)  # this round's fights
    stake: int = 0  # a duel's stake, or a royale's entry
    pot: int = 0  # points taken so far (royale), paid to the winner
    bonus: int = 0  # Win Bonus: extra points the winner gets, made up (not taken from anyone)
    round: int = 0
    winner: str = ""
    started: float = 0.0  # when this phase began
    ends_at: float = 0.0  # when this phase ends
    changes: list[tuple[str, int, float]] = field(default_factory=list)  # (key, +/-points, when): the floaters
    last_challenge: dict[str, float] = field(default_factory=dict)  # key -> when they last challenged
    bouts: list[dict[str, Any]] = field(default_factory=list)  # each pair's fight, blow by blow (_bout)
    house: bool = False  # a royale the garden opened itself: its house walkers join when the join time is up
    teams: dict[str, int] = field(default_factory=dict)  # Team Battle: key -> 0 (Acorn) or 1 (Dew)
    winners: list[str] = field(default_factory=list)  # Team Battle: everyone on the winning side
    bracket: list[list[str]] = field(default_factory=list)  # Tournament: each round's walkers in bracket order
    match: int = 0  # Tournament: which match of this round is on (pairs of bracket[-1])
    ahead: list[str] = field(default_factory=list)  # Tournament: who won this round's matches so far
    viewer_royale_at: float = -1e9  # when a viewer last paid to open a Battle Royale (kept on reset)

    def busy(self) -> bool:
        return bool(self.mode)

    def reset(self) -> None:
        keep, paid = self.last_challenge, self.viewer_royale_at
        self.__init__()
        self.last_challenge, self.viewer_royale_at = keep, paid

    def state(self, now: float) -> dict[str, Any]:
        """What the picture draws: mode ("" when nothing runs), phase, fighters / out / pairs / winner (keys, with
        names), round, pot, stake, seconds left in this phase, and the +N/-N floaters still showing."""
        self.changes = [c for c in self.changes if now - c[2] < CHANGE_S]
        return {"mode": self.mode, "phase": self.phase, "fighters": list(self.fighters), "out": list(self.out),
                "pairs": [list(p) for p in self.pairs], "names": dict(self.names),
                "bouts": self.bouts, "winner": self.winner,
                "round": self.round, "pot": self.pot, "stake": self.stake,
                "teams": dict(self.teams), "winners": list(self.winners),
                "bracket": [list(r) for r in self.bracket], "match": self.match, "ahead": list(self.ahead),
                "left_s": max(0.0, self.ends_at - now), "phase_s": max(0.0, now - self.started),
                "changes": [{"key": k, "amount": a, "age_s": now - at} for k, a, at in self.changes]}

    def _phase(self, phase: str, now: float, seconds: float) -> None:
        self.phase, self.started, self.ends_at = phase, now, now + seconds


ARENA = Arena()


def challenge(arena: Arena, key: str, name: str, other_key: str, other_name: str, stake: int, now: float,
              settings: dict[str, Any], say) -> str:
    """!duel @name [stake]. What it did, for tests."""
    if arena.busy() or other_key == key:
        return "busy" if arena.busy() else "no duel"
    if now - arena.last_challenge.get(key, -COOLDOWN_S) < COOLDOWN_S:
        return "too soon"
    bank = _bank()
    most = max(0, int(settings.get("duel_max_stake", STAKE_DEFAULT) or 0))
    stake = max(0, min(int(stake), most)) if bank is not None else 0
    if stake and bank.points_of(key) < stake:
        say(SHORT.format(name=name, stake=stake, points=_points_word()))
        return "short"
    arena.last_challenge[key] = now
    arena.mode, arena.stake = "duel", stake
    arena.bonus = _bonus(bank, settings)
    arena.names = {key: name, other_key: other_name}
    arena.fighters = [key, other_key]
    arena._phase("ask", now, DUEL_ASK_S)
    say(CHALLENGE.format(a=name, b=other_name, secs=int(DUEL_ASK_S),
                         for_stake=f" for {stake} {_points_word()}" if stake else ""))
    return "asked"


def accept(arena: Arena, key: str, now: float, say) -> str:
    """!accept from the challenged walker: the fight starts."""
    if arena.mode != "duel" or arena.phase != "ask" or key != arena.fighters[1]:
        return "nothing"
    bank = _bank()
    if arena.stake and bank is not None and bank.points_of(key) < arena.stake:
        say(SHORT.format(name=arena.names[key], stake=arena.stake, points=_points_word()))
        return "short"
    arena._phase("fight", now, LONGEST_S)
    arena.pairs = [(arena.fighters[0], arena.fighters[1])]
    arena.bouts = [_bout(arena.fighters[0], arena.fighters[1], "duel", random)]
    for key in arena.fighters:  # each viewer sees their own critter's moves
        if not key.startswith(walker_battle.AUTO):
            say(walker_battle.moves_line(arena.bouts[0], key, arena.names[key]) + ". Type a number to pick!")
    return "fight"


def open_royale(arena: Arena, entry: int, now: float, settings: dict[str, Any], say, house: bool = False) -> str:
    """!royale [entry], from you or a mod. `house`: opened by the garden itself (on its timer, or from an app):
    house walkers join when the join time is up, so it runs even when no viewer joins."""
    return open_game(arena, "royale", entry, now, settings, say, house)


def open_game(arena: Arena, mode: str, entry: int, now: float, settings: dict[str, Any], say,
              house: bool = False) -> str:
    """Open a Battle Royale ("royale"), a Team Battle ("teams") or a Tournament ("cup") for Join Time seconds."""
    if arena.busy():
        return "busy"
    arena.house = bool(house) and mode == "royale"
    bank = _bank()
    most = max(0, int(settings.get("duel_max_stake", STAKE_DEFAULT) or 0))
    arena.mode, arena.stake = mode, max(0, min(int(entry), most)) if bank is not None else 0
    arena.bonus = _bonus(bank, settings)
    seconds = max(10, min(300, int(settings.get("royale_join_s", JOIN_DEFAULT) or JOIN_DEFAULT)))
    arena._phase("join", now, seconds)
    price = f" (entry {arena.stake} {_points_word()})" if arena.stake else ""
    if mode == "teams":
        say(TEAMS_OPEN.format(secs=seconds, entry=price))
    elif mode == "cup":
        say(CUP_OPEN.format(secs=seconds, most=CUP_MOST, entry=price))
    else:
        say(ROYALE_OPEN.format(secs=seconds, entry=price))
    return "open"


def viewer_royale(arena: Arena, key: str, name: str, now: float, settings: dict[str, Any], say) -> str:
    """!royale from a viewer (Viewers Start One): it costs Cost to Start, and only one every Wait Between
    minutes, so chat can't keep the hill fighting. The one who paid is in it."""
    bank = _bank()
    if not settings.get("viewer_royale", False) or bank is None or key.startswith(HOUSE):
        return "off"
    if arena.busy():
        return "busy"
    wait = max(1, min(720, int(settings.get("viewer_royale_wait", VIEWER_WAIT_DEFAULT) or VIEWER_WAIT_DEFAULT))) * 60
    if now - arena.viewer_royale_at < wait:
        mins = max(1, int((wait - (now - arena.viewer_royale_at) + 59) // 60))
        say(VIEWER_WAIT.format(name=name, mins=mins))
        return "wait"
    cost = max(0, min(100000, int(settings.get("viewer_royale_cost", VIEWER_COST_DEFAULT) or 0)))
    if cost and bank.points_of(key) < cost:
        say(SHORT.format(name=name, stake=cost, points=_points_word()))
        return "short"
    if cost:
        bank.add_points(key, -cost)
        _save(bank)
    arena.viewer_royale_at = now
    say(VIEWER_OPENS.format(name=name, cost=cost, points=_points_word()))
    open_game(arena, "royale", 0, now, settings, say)
    join(arena, key, name, say)
    return "open"


def join(arena: Arena, key: str, name: str, say, side: str = "") -> str:
    """!join while a royale, Team Battle or Tournament takes walkers. side: "acorn" or "dew" (Team Battle)."""
    most = CUP_MOST if arena.mode == "cup" else MOST_FIGHTERS
    if arena.mode not in ("royale", "teams", "cup") or arena.phase != "join" or key in arena.names \
            or len(arena.fighters) >= most:
        return "nothing"
    bank = _bank()
    if arena.stake and bank is not None and bank.points_of(key) < arena.stake:
        say(SHORT.format(name=name, stake=arena.stake, points=_points_word()))
        return "short"
    arena.names[key] = name
    arena.fighters.append(key)
    if arena.mode == "teams":
        picked = next((i for i, (team, _c) in enumerate(TEAMS) if side.lower() == team.lower()), None)
        sizes = [sum(1 for t in arena.teams.values() if t == i) for i in range(2)]
        arena.teams[key] = picked if picked is not None else (0 if sizes[0] <= sizes[1] else 1)
    return "joined"


def house_join(arena: Arena, house: list[tuple[str, str]], now: float) -> int:
    """The join time of a royale the garden opened is up: its house walkers ((key, name)) step in. How many
    viewers had joined (the caller says who's in)."""
    if arena.mode != "royale" or arena.phase != "join" or not arena.house or now < arena.ends_at:
        return -1
    viewers = len(arena.fighters)
    for key, name in house:
        if key not in arena.names and len(arena.fighters) < MOST_FIGHTERS:
            arena.names[key] = name
            arena.fighters.append(key)
    arena.house = False  # joined once
    return viewers


def tick(arena: Arena, now: float, say, rnd=random, quiet_start: bool = False) -> None:
    """Move it on when a phase's time is up (each frame the walkers are drawn): a fight's turns as they come, and the
    next phase once every pair's fight is over."""
    if arena.busy() and arena.phase == "fight":
        _turns(arena, now, rnd)
    if not arena.busy() or now < arena.ends_at:
        return
    bank = _bank()
    if arena.phase == "done":
        arena.reset()
    elif arena.mode == "duel" and arena.phase == "ask":
        a, b = arena.fighters
        say(NO_ANSWER.format(a=arena.names[a], b=arena.names[b]))
        arena.reset()
    elif arena.mode == "duel":  # the fight is over
        loser = _loser(arena.bouts[0], rnd) if arena.bouts else rnd.choice(arena.fighters)
        if arena.bouts:
            _earn(arena.bouts[0], loser, say)
        winner = next(k for k in arena.fighters if k != loser)
        took = _take(bank, loser, arena.stake)
        won = _pay(bank, winner, arena.names[winner], took, arena.bonus)
        if won:
            arena.changes.append((winner, won, now))
        if took:
            arena.changes.append((loser, -took, now))
        _save(bank)
        count_win(winner, arena.names[winner], "duel")
        arena.winner, arena.out, arena.pairs, arena.bouts = winner, [loser], [], []
        arena._phase("done", now, DONE_S)
        say(DUEL_WON.format(winner=arena.names[winner], loser=arena.names[loser],
                            took=f" and gets {won} {_points_word()}" if won else ""))
    elif arena.phase == "join":
        if len(arena.fighters) < 2:
            say(ROYALE_FEW.replace("Battle Royale", {"teams": "Team Battle", "cup": "Tournament"}.get(arena.mode, "Battle Royale")))
            arena.reset()
            return
        if arena.mode == "teams":
            _balance(arena, rnd)
            say(TEAMS_START.format(a=_side(arena, 0), b=_side(arena, 1)))
            _say_pick(arena, say)
            _next_round(arena, now, rnd)
        elif arena.mode == "cup":
            order = list(arena.fighters)
            rnd.shuffle(order)
            arena.bracket, arena.match, arena.ahead = [order], 0, []
            say(CUP_START.format(count=len(order), a=arena.names[order[0]], b=arena.names[order[1]]))
            _say_pick(arena, say)
            arena._phase("next", now, NEXT_S)
        else:
            if not quiet_start:
                say(ROYALE_START.format(count=len(arena.fighters)))
                _say_pick(arena, say)
            _next_round(arena, now, rnd)
    elif arena.mode == "cup":
        _cup_tick(arena, now, say, rnd, bank)
    else:  # a royale round is over: one of each pair is out
        for bout in arena.bouts:
            loser = _loser(bout, rnd)
            _earn(bout, loser, say)
            arena.fighters.remove(loser)
            arena.out.append(loser)
            took = _take(bank, loser, arena.stake)
            arena.pot += took
            if took:
                arena.changes.append((loser, -took, now))
        if arena.mode == "teams":
            left = {arena.teams.get(k) for k in arena.fighters}
            if len(left) > 1:
                _next_round(arena, now, rnd)
                return
            _teams_won(arena, now, say, bank, left.pop() if left else 0)
            return
        if len(arena.fighters) > 1:
            _next_round(arena, now, rnd)
            return
        winner = arena.fighters[0]
        won = _pay(bank, winner, arena.names[winner], arena.pot, arena.bonus) if not winner.startswith(HOUSE) else 0
        if won:
            arena.changes.append((winner, won, now))
        _save(bank)
        count_win(winner, arena.names[winner], "royale")
        arena.winner, arena.pairs, arena.bouts = winner, [], []
        arena._phase("done", now, DONE_S)
        say(ROYALE_WON.format(winner=arena.names[winner],
                              took=f" and {won} {_points_word()}" if won else ""))


def _turns(arena: Arena, now: float, rnd) -> None:
    """Each pair's next turn when it's due; the fight phase ends DOWN_S after the last knock-out."""
    t = now - arena.started
    for bout in arena.bouts:
        if "fighters" in bout:
            walker_battle.step(bout, t, rnd)
    if arena.bouts and all(b.get("loser") for b in arena.bouts):
        arena.ends_at = min(arena.ends_at, arena.started + max(b["blows"][-1][0] for b in arena.bouts) + DOWN_S)


def _loser(bout: dict, rnd) -> str:
    """Who lost a pair's fight. A fight still going at the backstop: the one with less Health left."""
    if bout.get("loser"):
        return bout["loser"]
    if "fighters" in bout:
        share = {k: f["hp"] / max(1, f["most"]) for k, f in bout["fighters"].items()}
        bout["loser"] = min((bout["a"], bout["b"]), key=lambda k: (share[k], rnd.random()))
    else:
        bout["loser"] = rnd.choice((bout["a"], bout["b"]))
    return bout["loser"]


def _earn(bout: dict, loser: str, say) -> None:
    """The winner's partner critter earns experience for the fight (Fennel's partners.earn: capped per hour, says a
    growth or a new move itself). House walkers and walkers with no partner earn nothing."""
    winner = bout["b"] if loser == bout["a"] else bout["a"]
    foe = (bout.get("fighters") or {}).get(loser)
    if foe is not None:
        try:
            walker_battle.settle(bout)  # what it cost each partner stays on it (critter_items)
        except Exception:  # noqa: BLE001 (a fight never stops over a record)
            logging.getLogger(__name__).info("chat walkers: fight not kept", exc_info=True)
    if foe is None or winner.startswith(walker_battle.AUTO):
        return
    from sprigcast import partners

    earn = getattr(partners, "earn", None)  # (PR 2504)
    if earn is not None:
        try:
            earn(winner, "win", int(foe["level"]), say)
        except Exception:  # noqa: BLE001 (a fight never stops over experience)
            logging.getLogger(__name__).info("chat walkers: no experience for %s", winner, exc_info=True)


def _say_pick(arena: Arena, say) -> None:
    if any(not k.startswith(walker_battle.AUTO) for k in arena.fighters):
        say(PICK_MOVES)


def pick(arena: Arena, key: str, number: int) -> str:
    """A fighter's viewer typed a move's number. The move's name, or "" when there's nothing to pick now."""
    if arena.phase != "fight":
        return ""
    bout = next((b for b in arena.bouts if key in (b["a"], b["b"]) and "fighters" in b), None)
    return walker_battle.pick(bout, key, number) if bout is not None else ""


def fight_view(arena: Arena, key: str, now: float) -> dict[str, Any] | None:
    """For the Twitch extension's move buttons (Heather): this viewer's fight while their critter is in one, else
    None. round: changes every turn (send it back with the move); pick_s: seconds left to pick (0 while a turn
    plays); you / foe: name, level, types, Health; moves: what they can pick, numbered as chat's 1 to 4."""
    if arena.phase != "fight":
        return None
    bout = next((b for b in arena.bouts if key in (b["a"], b["b"]) and "fighters" in b), None)
    if bout is None or bout["loser"]:
        return None
    t = now - arena.started
    foe = bout["b"] if key == bout["a"] else bout["a"]

    def side(k: str) -> dict[str, Any]:
        f = bout["fighters"][k]
        hp, most = walker_battle.hp_at(bout, k, t)
        return {"name": arena.names.get(k, "")[:25], "level": f["level"], "types": f["types"], "hp": hp, "most": most}

    known = walker_battle.critter_battle.moves()
    mine = bout["fighters"][key]
    return {"round": _round_id(arena, bout), "fight": _fight_id(arena), "next": (bout.get("queued") or {}).get(key, ""),
            "turn": bout["turn"] + 1, "pick_s": round(walker_battle.waiting(bout, t), 1),
            "you": side(key), "foe": side(foe), "picked": bout["picks"].get(key, ""),
            "moves": [{"number": i, "name": m, "type": (known.get(m) or {}).get("type", "Plain"),
                       "kind": (known.get(m) or {}).get("kind", "strike"), "power": (known.get(m) or {}).get("power", 0)}
                      for i, m in enumerate(mine["moves"], 1)]}


def _fight_id(arena: Arena) -> str:
    """The same for the whole of one fight (a royale's round), whatever turn it's on."""
    return f"{int(arena.started * 10) % 100000}-{arena.round}"


def _round_id(arena: Arena, bout: dict) -> str:
    return f"{_fight_id(arena)}-{bout['turn']}"


def extension_move(arena: Arena, key: str, fight: str, move: str, now: float) -> str:
    """A move button in the Twitch extension (Heather): "my critter's next move". Its taps arrive 3 to 8 s late, so
    `fight` is the fight's id (fight_view "fight"; a turn's "round" id works too): picked now while this turn's
    moves are being picked, else kept for the next turn. One short line back."""
    view = fight_view(arena, key, now)
    if view is None:
        return "Your critter isn't in a fight right now."
    if str(fight) not in (view["fight"], view["round"]):
        return "That fight is over."
    number = next((m["number"] for m in view["moves"] if m["name"] == move), 0)
    if not number:
        return "Your critter doesn't know that move."
    bout = next(b for b in arena.bouts if key in (b["a"], b["b"]) and "fighters" in b)
    if view["pick_s"] > 0 and pick(arena, key, number):
        return f"{move} it is!"[:60]
    walker_battle.queue(bout, key, move)
    return f"{move} is next!"[:60]


def _bout(a: str, b: str, mode: str, rnd, early: float = 0.0, hint: int | None = None) -> dict[str, Any]:
    """A pair's fight, turn by turn (walker_battle): its first turn opens once they've run up to each other, `early`
    seconds later so a round's fights don't all move at once."""
    if hint is None:
        hint = walker_battle.average_level((a, b))
    return walker_battle.new_bout(a, b, mode, RUN_S + 0.5 + early, hint)


def _settled_bout(a: str, b: str, hearts: int, seconds: float, rnd, early: float = 0.0) -> dict[str, Any]:
    """(Before turn-by-turn fights) how a pair's fight went, settled as it started (an even chance each): `blows` are
    [when, who swings, "hit" or "miss"], and `loser` is out of hearts at the last one, the winner's `finish`ing move,
    `early` seconds before there'd be no more time for it."""
    loser = a if rnd.random() < 0.5 else b
    winner = b if loser == a else a
    swings = [[winner, "hit"]] * (hearts - 1) + [[loser, "hit"]] * rnd.randrange(hearts)
    swings += [[rnd.choice((a, b)), "miss"] for _ in range(rnd.randrange(2))]
    rnd.shuffle(swings)
    swings.append([winner, "hit"])
    first, last = RUN_S + 0.5, seconds - DOWN_S - early
    before = last - walker_fight.CHARGE_S - 0.35  # the last swing before the finishing move's wind-up
    gap = (before - first) / max(1, len(swings) - 2)
    whens = [first + gap * i for i in range(len(swings) - 1)] + [last]
    return {"a": a, "b": b, "loser": loser, "hearts": hearts, "finish": rnd.choice(walker_fight.FINISHES),
            "blows": [[round(at, 2), who, how] for at, (who, how) in zip(whens, swings, strict=True)]}


def _next_round(arena: Arena, now: float, rnd) -> None:
    if arena.mode == "teams":  # one of each side in every pair; the bigger side's extras wait a round
        sides = [[k for k in arena.fighters if arena.teams.get(k) == i] for i in range(2)]
        for side in sides:
            rnd.shuffle(side)
        arena.pairs = list(zip(sides[0], sides[1]))
    else:
        order = list(arena.fighters)
        rnd.shuffle(order)
        arena.pairs = [(order[i], order[i + 1]) for i in range(0, len(order) - 1, 2)]  # an odd one out waits a round
    apart = APART_S / max(1, len(arena.pairs) - 1)
    hint = walker_battle.average_level(arena.fighters)
    arena.bouts = [_bout(a, b, arena.mode, rnd, apart * i, hint) for i, (a, b) in enumerate(arena.pairs)]
    arena.round += 1
    arena._phase("fight", now, LONGEST_S)


def _side(arena: Arena, team: int) -> int:
    return sum(1 for k in arena.fighters if arena.teams.get(k) == team)


def _balance(arena: Arena, rnd) -> None:
    """Before a Team Battle starts: no side is left empty, nor more than one bigger than the other (the last to
    join the big side move over)."""
    for key in arena.fighters:
        arena.teams.setdefault(key, 0)
    while abs(_side(arena, 0) - _side(arena, 1)) > 1:
        big = 0 if _side(arena, 0) > _side(arena, 1) else 1
        mover = [k for k in arena.fighters if arena.teams[k] == big][-1]
        arena.teams[mover] = 1 - big


def _teams_won(arena: Arena, now: float, say, bank, team: int) -> None:
    """The last side standing shares the pot, and each of its viewers gets the Win Bonus."""
    side = [k for k in arena.names if arena.teams.get(k) == team]
    viewers = [k for k in side if not k.startswith(HOUSE)]
    share = arena.pot // len(viewers) if viewers and bank is not None else 0
    got = share + arena.bonus if bank is not None else 0
    for key in viewers:
        if got:
            _pay(bank, key, arena.names[key], share, arena.bonus)
            arena.changes.append((key, got, now))
        count_win(key, arena.names[key], "team")
    _save(bank)
    arena.winners, arena.pairs, arena.bouts = side, [], []
    arena.winner = arena.fighters[0] if arena.fighters else ""
    arena._phase("done", now, DONE_S)
    say(TEAMS_WON.format(team=TEAMS[team][0], took=f" and each gets {got} {_points_word()}" if got else ""))


def _cup_pair(arena: Arena) -> tuple[str, str] | None:
    """The match on now in the bracket's latest round, or None when the round is through (a bye walks on)."""
    walkers = arena.bracket[-1]
    i = arena.match * 2
    if i + 1 < len(walkers):
        return walkers[i], walkers[i + 1]
    if i < len(walkers):  # the odd one out gets a bye
        arena.ahead.append(walkers[i])
        arena.match += 1
    return None


def _cup_tick(arena: Arena, now: float, say, rnd, bank) -> None:
    """A Tournament: after the bracket shows (next), the next match; after a match (fight), its loser is out."""
    if arena.phase == "fight":
        bout = arena.bouts[0]
        loser = _loser(bout, rnd)
        _earn(bout, loser, say)
        winner = bout["a"] if loser == bout["b"] else bout["b"]
        arena.fighters.remove(loser)
        arena.out.append(loser)
        took = _take(bank, loser, arena.stake)
        arena.pot += took
        if took:
            arena.changes.append((loser, -took, now))
        arena.ahead.append(winner)
        arena.match += 1
        arena.pairs, arena.bouts = [], []
        if _cup_pair(arena) is None:  # the round is through: the winners make the next one
            arena.bracket.append(list(arena.ahead))
            arena.ahead, arena.match = [], 0
        if len(arena.bracket[-1]) == 1:
            champ = arena.bracket[-1][0]
            won = _pay(bank, champ, arena.names[champ], arena.pot, arena.bonus) if not champ.startswith(HOUSE) else 0
            if won:
                arena.changes.append((champ, won, now))
            _save(bank)
            count_win(champ, arena.names[champ], "cup")
            arena.winner = champ
            arena._phase("done", now, DONE_S)
            say(CUP_WON.format(winner=arena.names[champ], took=f" and {won} {_points_word()}" if won else ""))
            return
        arena._phase("next", now, NEXT_S)
        return
    pair = _cup_pair(arena)  # the bracket has shown: the next match
    if pair is None:
        arena.bracket.append(list(arena.ahead))
        arena.ahead, arena.match = [], 0
        pair = _cup_pair(arena)
    a, b = pair
    arena.pairs = [(a, b)]
    arena.bouts = [_bout(a, b, "cup", rnd, 0.0, walker_battle.average_level(arena.fighters))]
    arena.round += 1
    arena._phase("fight", now, LONGEST_S)
