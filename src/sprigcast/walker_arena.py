"""Duels and Battle Royale for Chat Walkers (user 2026-12-08, mockup 173): the rules and what the picture draws.

Duel:    !duel @name [stake]   challenge a walker; they have DUEL_ASK_S to type !accept. With the chat bot's Points
                               on (Tools > Chat Bot > Points), the winner takes the stake from the loser (at most
                               Most Stake). Without Points it's a friendly duel: no stake.
Royale:  !royale [entry]       you or a mod opens it; viewers type !join for Join Time seconds (each pays the entry
                               when knocked out, if Points are on). Round by round, walkers pair up and box; one of
                               each pair is knocked out; the last walker standing wins every entry.

Nothing is held back while it runs: points move only at the end of a duel (loser to winner) and as each walker is
knocked out (to the pot, paid to the winner), so a viewer who leaves never loses more than they had, and nothing
needs refunding. Points won count toward the leaderboard as earned. With Points on, the winner also gets the Win
Bonus (user 2026-12-17), made up rather than taken from anyone, so even a friendly duel or a free royale pays.

The picture reads state(now): a plain dict (see Arena.state). Used on the render thread only (chat_walkers reads
chat there); chat lines go out through community.say on a helper thread.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Any

from sprigcast import walker_fight

DUEL_ASK_S = 30.0  # the challenged walker has this long to !accept
FIGHT_S = 7.2  # one royale round: run in, trade a few blows, one goes down
DUEL_S = 9.4  # a duel: the same, longer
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


def _bank():
    """The chat bot's Points (sprigcast.chat_bot), or None while Points are off."""
    try:
        from sprigcast import chat_bot

        return chat_bot if chat_bot.load()["points"]["enabled"] else None
    except Exception:  # noqa: BLE001 (no chat bot: friendly duels only)
        return None


def _points_word() -> str:
    try:
        from sprigcast import chat_bot

        return str(chat_bot.load()["points"]["name"] or "points")
    except Exception:  # noqa: BLE001
        return "points"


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


def _take(bank, key: str, amount: int) -> int:
    """Take up to `amount` from a viewer: what they had, if less. What was taken."""
    if bank is None or amount <= 0:
        return 0
    have = bank.points_of(key)
    taken = min(have, amount)
    if taken:
        bank.add_points(key, -taken)
    return taken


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

    def busy(self) -> bool:
        return bool(self.mode)

    def reset(self) -> None:
        keep = self.last_challenge
        self.__init__()
        self.last_challenge = keep

    def state(self, now: float) -> dict[str, Any]:
        """What the picture draws: mode ("" when nothing runs), phase, fighters / out / pairs / winner (keys, with
        names), round, pot, stake, seconds left in this phase, and the +N/-N floaters still showing."""
        self.changes = [c for c in self.changes if now - c[2] < CHANGE_S]
        return {"mode": self.mode, "phase": self.phase, "fighters": list(self.fighters), "out": list(self.out),
                "pairs": [list(p) for p in self.pairs], "names": dict(self.names),
                "bouts": self.bouts, "winner": self.winner,
                "round": self.round, "pot": self.pot, "stake": self.stake,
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
    arena._phase("fight", now, DUEL_S)
    arena.pairs = [(arena.fighters[0], arena.fighters[1])]
    arena.bouts = [_bout(arena.fighters[0], arena.fighters[1], 3, DUEL_S, random)]
    return "fight"


def open_royale(arena: Arena, entry: int, now: float, settings: dict[str, Any], say, house: bool = False) -> str:
    """!royale [entry], from you or a mod. `house`: opened by the garden itself (on its timer, or from an app):
    house walkers join when the join time is up, so it runs even when no viewer joins."""
    if arena.busy():
        return "busy"
    arena.house = bool(house)
    bank = _bank()
    most = max(0, int(settings.get("duel_max_stake", STAKE_DEFAULT) or 0))
    arena.mode, arena.stake = "royale", max(0, min(int(entry), most)) if bank is not None else 0
    arena.bonus = _bonus(bank, settings)
    seconds = max(10, min(300, int(settings.get("royale_join_s", JOIN_DEFAULT) or JOIN_DEFAULT)))
    arena._phase("join", now, seconds)
    say(ROYALE_OPEN.format(secs=seconds, entry=f" (entry {arena.stake} {_points_word()})" if arena.stake else ""))
    return "open"


def join(arena: Arena, key: str, name: str, say) -> str:
    """!join while a royale takes walkers."""
    if arena.mode != "royale" or arena.phase != "join" or key in arena.names or len(arena.fighters) >= MOST_FIGHTERS:
        return "nothing"
    bank = _bank()
    if arena.stake and bank is not None and bank.points_of(key) < arena.stake:
        say(SHORT.format(name=name, stake=arena.stake, points=_points_word()))
        return "short"
    arena.names[key] = name
    arena.fighters.append(key)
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
    """Move it on when a phase's time is up (each frame the walkers are drawn)."""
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
        loser = arena.bouts[0]["loser"] if arena.bouts else rnd.choice(arena.fighters)
        winner = next(k for k in arena.fighters if k != loser)
        took = _take(bank, loser, arena.stake)
        won = took + (arena.bonus if bank is not None else 0)
        if won:
            bank.add_points(winner, won, arena.names[winner])
            arena.changes.append((winner, won, now))
        if took:
            arena.changes.append((loser, -took, now))
        _save(bank)
        arena.winner, arena.out, arena.pairs, arena.bouts = winner, [loser], [], []
        arena._phase("done", now, DONE_S)
        say(DUEL_WON.format(winner=arena.names[winner], loser=arena.names[loser],
                            took=f" and gets {won} {_points_word()}" if won else ""))
    elif arena.phase == "join":
        if len(arena.fighters) < 2:
            say(ROYALE_FEW)
            arena.reset()
            return
        if not quiet_start:
            say(ROYALE_START.format(count=len(arena.fighters)))
        _next_round(arena, now, rnd)
    else:  # a royale round is over: one of each pair is out
        for bout in arena.bouts:
            loser = bout["loser"]
            arena.fighters.remove(loser)
            arena.out.append(loser)
            took = _take(bank, loser, arena.stake)
            arena.pot += took
            if took:
                arena.changes.append((loser, -took, now))
        if len(arena.fighters) > 1:
            _next_round(arena, now, rnd)
            return
        winner = arena.fighters[0]
        won = arena.pot + arena.bonus if bank is not None and not winner.startswith(HOUSE) else 0
        if won:
            bank.add_points(winner, won, arena.names[winner])
            arena.changes.append((winner, won, now))
        _save(bank)
        arena.winner, arena.pairs, arena.bouts = winner, [], []
        arena._phase("done", now, DONE_S)
        say(ROYALE_WON.format(winner=arena.names[winner],
                              took=f" and {won} {_points_word()}" if won else ""))


def _bout(a: str, b: str, hearts: int, seconds: float, rnd, early: float = 0.0) -> dict[str, Any]:
    """How a pair's fight goes, settled as it starts (an even chance each) so the picture can play it: `blows` are
    [when, who swings, "hit" or "miss"], and `loser` is out of hearts at the last one,
    the winner's `finish`ing move, `early` seconds before
    there'd be no more time for it."""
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
    order = list(arena.fighters)
    rnd.shuffle(order)
    arena.pairs = [(order[i], order[i + 1]) for i in range(0, len(order) - 1, 2)]  # an odd one out waits a round
    apart = APART_S / max(1, len(arena.pairs) - 1)
    arena.bouts = [_bout(a, b, 2, FIGHT_S, rnd, apart * i) for i, (a, b) in enumerate(arena.pairs)]
    arena.round += 1
    arena._phase("fight", now, FIGHT_S)
