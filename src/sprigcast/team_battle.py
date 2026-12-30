"""Critter Battles: viewer against viewer, three critters a side (user 2026-12-26, plan "Team battles: three critters a
side", "team battle looks good"). The rules; the Critter Battles plugin reads chat and draws it.

A viewer challenges another (`!battle @name`), who has ACCEPT_S to accept. Each brings their team: the partner that
walks with them first, then their highest-level caught critters, up to TEAM (Fennel's saved team, once partners has
one). The two leads fight turn by turn with Chat Walkers' rules (walker_battle, mode "battle"): each turn both viewers
pick one of their critter's four moves by number, or the critter plans its own (critter_battle.plan) when they don't.
A knocked-out critter turns to dust and its side's next one runs in; the other fights on as it is. The side with no
critter left loses.

What it costs stays on each critter (critter_items, shared with Critter Catch and Chat Walkers: user 2026-12-26
"damage heals over time not full health, and effect carries over to other areas"). The winner's lead earns full
experience, the viewer earns shop points; the losing side gains nothing ("Loser gains nothing"). One battle at a time;
the next ones wait in a short line.

No Qt here: numbers in, numbers out. Times are seconds since the battle started (`t`) unless said.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

from sprigcast import critter_items, partners, walker_battle

log = logging.getLogger(__name__)

TEAM = 3
ACCEPT_S = 30.0  # to accept a challenge
LINE_MOST = 3  # battles waiting their turn
INTRO_S = 2.4  # the swirl opens, both leads run in
NEXT_S = 1.6  # after a knock-out's dust, before the next critter's first turn
OUTRO_S = 4.0  # the winner cheers, then the swirl closes
DUST_S = 1.3  # (walker_fight.FALL_S + DUST_S: the knocked-out one is gone)
MODE = "battle"


@dataclass
class Battle:
    a: str  # the challenger's key, and b the one they challenged
    b: str
    names: dict[str, str]
    teams: dict[str, list[dict[str, Any]]] = field(default_factory=dict)  # viewer -> fighters (walker_battle)
    now: dict[str, int] = field(default_factory=dict)  # viewer -> which of its team is fighting
    bout: dict[str, Any] | None = None
    started: float = 0.0  # monotonic
    winner: str = ""
    done_at: float | None = None  # t when it was won
    swaps: list[tuple[float, str, int]] = field(default_factory=list)  # (t, viewer, slot): a critter ran in
    settled: bool = False
    paid: dict[str, int] = field(default_factory=dict)  # what the winner earned (pay)

    def fighter_key(self, viewer: str) -> str:
        return f"{viewer}#{self.now.get(viewer, 0)}"

    def current(self, viewer: str) -> dict[str, Any] | None:
        team, i = self.teams.get(viewer) or [], self.now.get(viewer, 0)
        return team[i] if i < len(team) else None

    def left(self, viewer: str) -> int:
        """Critters it still has standing (the one fighting counts)."""
        return sum(1 for f in self.teams.get(viewer, ()) if f["hp"] > 0)

    def foe(self, viewer: str) -> str:
        return self.b if viewer == self.a else self.a


def team_of(viewer: str) -> list[tuple[int, bool, int]]:
    """(number, glimmer, level) of a viewer's team, the lead first: Fennel's saved team when partners keeps one,
    else their partner and then their highest-level caught critters, TEAM at most. [] before they have a partner."""
    saved = getattr(partners, "team_of", None)
    if saved is not None:
        try:
            got = [tuple(row) for row in saved(viewer)][:TEAM]
            if got:
                return got  # type: ignore[return-value]
        except Exception:
            log.debug("critter battles: no saved team read", exc_info=True)
    lead = partners.PARTNERS.partner(viewer)
    if lead is None:
        return []
    row = partners.PARTNERS.viewers.get(viewer) or {}
    rest = []
    for own, xp in (row.get("own") or {}).items():
        glimmer = own.endswith("g")
        try:
            num = int(own.rstrip("g"))
        except ValueError:
            continue
        if (num, glimmer) != (lead[0], lead[1]):
            rest.append((num, glimmer, partners.level_of(int(xp))))
    rest.sort(key=lambda r: (-r[2], r[0]))
    return [lead, *rest][:TEAM]


def start(a: str, b: str, names: dict[str, str], now: float,
          teams: dict[str, list[tuple[int, bool, int]]] | None = None) -> Battle | None:
    """Both teams out and the swirl opening. None when either side has no critter. teams: made-up ones (a test
    battle: "test:" keys keep no record and earn nothing)."""
    battle = Battle(a, b, dict(names), started=now)
    for viewer in (a, b):
        team = (teams or {}).get(viewer) or team_of(viewer)
        if not team:
            return None
        battle.teams[viewer] = [walker_battle.fighter_of(f"{viewer}#{i}", num, level, glimmer, viewer=viewer, now=None)
                                for i, (num, glimmer, level) in enumerate(team)]
        battle.now[viewer] = 0
        battle.swaps.append((0.0, viewer, 0))
    _next_bout(battle, INTRO_S)
    return battle


def _next_bout(battle: Battle, at: float) -> None:
    a, b = battle.fighter_key(battle.a), battle.fighter_key(battle.b)
    battle.bout = walker_battle.bout_of(a, battle.current(battle.a), b, battle.current(battle.b), MODE, at)


def t_of(battle: Battle, now: float) -> float:
    return now - battle.started


def tick(battle: Battle, now: float, rnd) -> list[tuple[str, Any]]:
    """Play on to `now`. What happened that chat or the game hears about: ("out", viewer) a critter was knocked
    out, ("in", viewer) its next one ran in, ("won", viewer) the battle is over, ("closed", None) the swirl has shut."""
    t = t_of(battle, now)
    said: list[tuple[str, Any]] = []
    if battle.winner:
        if t >= (battle.done_at or 0) + OUTRO_S:
            said.append(("closed", None))
        return said
    bout = battle.bout
    if bout is None:
        return said
    if not bout["loser"]:
        walker_battle.step(bout, t, rnd)
        return said
    from sprigcast import walker_fight

    if t < bout["end"] + walker_fight.FALL_S + DUST_S:
        return said
    walker_battle.settle(bout)
    loser = battle.a if bout["loser"] == battle.fighter_key(battle.a) else battle.b
    said.append(("out", loser))
    team = battle.teams[loser]
    nxt = next((i for i in range(battle.now[loser] + 1, len(team)) if team[i]["hp"] > 0), None)
    if nxt is None:
        battle.winner, battle.done_at = battle.foe(loser), t
        said.append(("won", battle.winner))
        return said
    battle.now[loser] = nxt
    battle.swaps.append((t, loser, nxt))
    said.append(("in", loser))
    _next_bout(battle, t + NEXT_S)
    return said


def pick(battle: Battle, viewer: str, number: int, now: float) -> str:
    """A viewer typed a move's number: their critter's move this turn (the next one while a turn plays). The move's
    name, or "" when it can't."""
    bout = battle.bout
    if bout is None or battle.winner or viewer not in (battle.a, battle.b):
        return ""
    key = battle.fighter_key(viewer)
    f = bout["fighters"].get(key)
    if f is None or not 1 <= number <= len(f["moves"]):
        return ""
    t = t_of(battle, now)
    if walker_battle.waiting(bout, t) > 0:
        return walker_battle.pick(bout, key, number)
    return walker_battle.queue(bout, key, f["moves"][number - 1])


def pay(battle: Battle, points: int, say=None) -> dict[str, int]:
    """The winner's rewards, once: the lead earns experience (partners.earn, its hour's cap as everywhere), the other
    two half each where partners can give it, and the viewer `points` shop points (Chat Bot points). The losing side
    gains nothing. {"xp": ..., "points": ...}."""
    if not battle.winner or battle.settled:
        return {}
    battle.settled = True
    winner, loser = battle.winner, battle.foe(battle.winner)
    if winner.startswith(walker_battle.AUTO):  # (a made-up battle earns nobody anything)
        return {}
    levels = [f["level"] for f in battle.teams.get(loser, ())]
    foe_level = round(sum(levels) / len(levels)) if levels else walker_battle.DEFAULT_LEVEL
    xp = 0
    try:
        team = getattr(partners, "earn_team", None)  # (Fennel's: lead 15 + half the foes' average level, the
        if team is not None:                          # other two half of that each, in the hour's cap)
            xp = int(team(winner, foe_level, say) or 0)
        else:
            xp = int(partners.earn(winner, "win", foe_level, say) or 0)
    except Exception:  # (a battle never stops over experience)
        log.warning("critter battles: the winner's experience wasn't given", exc_info=True)
    paid = 0
    if points > 0:
        try:
            from sprigcast import chat_bot

            paid = chat_bot.reward(winner, points, battle.names.get(winner, ""), "a critter battle won")
        except Exception:  # noqa: BLE001 (no Chat Bot points: nothing)
            paid = 0
    battle.paid = {"xp": xp, "points": paid}
    return battle.paid


def health_line(viewer: str) -> str:
    """For chat: how a viewer's team is ("Moplet 80%, Cinderpup 25% Singed, Foghare 100%")."""
    out = []
    for num, glimmer, _level in team_of(viewer):
        who = critter_items.of(viewer, num, glimmer)
        bit = f"{partners.name_of(num, glimmer)} {round(critter_items.health(who) * 100)}%"
        if effect := critter_items.effect(who):
            bit += f" {effect}"
        out.append(bit)
    return ", ".join(out)


# Chat: challenges, the line, the battle on now ---------------------------------------------------------------------

# (user 2026-12-30 "you do not need a full team to battle": one or two critters fight too, so no "three a side")
CHALLENGE = "{b}, {a} challenges you to a Critter Battle! Type !accept within {s} seconds."
STARTS = "Critter Battle: {a} vs {b}! Pick your critter's move with 1 to 4, or it picks its own."
NEXT_IN_LINE = "{a} vs {b} is next in line ({n} waiting)."
LINE_FULL = "{who}, the battle line is full. Try again once one ends."
NOT_SEEN = "{a}, {b} hasn't chatted yet this stream."
NO_TEAM = "{who}, pick a starter critter first with !starter."
NO_FOE_TEAM = "{a}, {b} has no critter yet."
BUSY = "{who}, you already have a battle on or waiting."
NOT_TAKEN = "{b} didn't accept, so no battle this time, {a}."
WON = "{w} wins the Critter Battle with {critter}!"
WON_XP = " {critter} earns {xp} XP."
WON_POINTS = " {w} earns {points} points."
TEAM_LINE = "{who}'s team: {line}"


@dataclass
class Asked:
    a: str
    b: str
    names: dict[str, str]
    until: float


class Battles:
    """Who has challenged whom, the battles waiting, and the one on now. `now` is time.monotonic() everywhere."""

    def __init__(self):
        self.asked: dict[str, Asked] = {}  # the one challenged -> their challenge
        self.line: list[Asked] = []
        self.battle: Battle | None = None
        self.seen: dict[str, tuple[str, str]] = {}  # name, lower case -> (key, name) of who chatted
        self.places: dict[str, str] = {}  # key -> where their answers go (chat_bot.reply_place: "youtube@<video>"...)

    def clear(self) -> None:
        self.asked.clear()
        self.line.clear()
        self.battle = None

    def busy(self, viewer: str) -> bool:
        if self.battle is not None and viewer in (self.battle.a, self.battle.b):
            return True
        return any(viewer in (w.a, w.b) for w in self.line)

    def heard(self, key: str, name: str, place: str = "") -> None:
        """Somebody chatted: they can be challenged by name. place: where answers to them go ("" keeps the last)."""
        self.seen.pop(name.lower(), None)
        self.seen[name.lower()] = (key, name)
        if place:
            self.places.pop(key, None)
            self.places[key] = place
        for kept in (self.seen, self.places):
            if len(kept) > 4000:  # (a long stream's chatters: the longest quiet go)
                kept.pop(next(iter(kept)))

    def party(self, key: str) -> tuple[str, ...]:
        """Who a line about this viewer concerns: them, and whoever they're challenging, waiting or fighting with."""
        out = [key]
        for pair in [*self.asked.values(), *self.line, *([self.battle] if self.battle else [])]:
            if key in (pair.a, pair.b):
                out += [pair.a, pair.b]
        return tuple(dict.fromkeys(out))

    def challenge(self, a: str, a_name: str, wanted: str, now: float, accept_s: float = ACCEPT_S) -> str:
        found = self.seen.get(wanted.strip().lstrip("@").lower())
        if not wanted.strip():
            line = health_line(a)
            return TEAM_LINE.format(who=a_name, line=line) if line else NO_TEAM.format(who=a_name)
        if found is None:
            return NOT_SEEN.format(a=a_name, b=wanted.strip().lstrip("@"))
        b, b_name = found
        if b == a:
            return ""
        if not team_of(a):
            return NO_TEAM.format(who=a_name)
        if not team_of(b):
            return NO_FOE_TEAM.format(a=a_name, b=b_name)
        if self.busy(a) or any(w.a == a for w in self.asked.values()):
            return BUSY.format(who=a_name)
        if self.busy(b):
            return f"{a_name}, {b_name} already has a battle on or waiting."
        self.asked[b] = Asked(a, b, {a: a_name, b: b_name}, now + accept_s)
        return CHALLENGE.format(a=a_name, b=b_name, s=round(accept_s))

    def accept(self, b: str, now: float) -> str:
        asked = self.asked.get(b)
        if asked is None or now > asked.until:
            return ""
        if self.busy(asked.a) or self.busy(b):
            del self.asked[b]
            return BUSY.format(who=asked.names[b])
        if self.battle is not None and len(self.line) >= LINE_MOST:
            return LINE_FULL.format(who=asked.names[b])
        del self.asked[b]
        if self.battle is None:
            return self._begin(asked, now)
        self.line.append(asked)
        return NEXT_IN_LINE.format(a=asked.names[asked.a], b=asked.names[b], n=len(self.line))

    def _begin(self, asked: Asked, now: float) -> str:
        battle = start(asked.a, asked.b, asked.names, now)
        if battle is None:  # (a team went since: a starter swapped away)
            return ""
        self.battle = battle
        return STARTS.format(a=asked.names[asked.a], b=asked.names[asked.b])

    def pick(self, viewer: str, text: str, now: float) -> str:
        """A fighter typed 1 to 4: the move's name, or ""."""
        if self.battle is None or not text.strip().isdigit():
            return ""
        return pick(self.battle, viewer, int(text.strip()), now)

    def tick(self, now: float, rnd, points: int = 0) -> list[tuple[str, tuple[str, ...]]]:
        """Play on to now; what chat should hear, each line with the viewers it's for (their chats get it)."""
        said: list[tuple[str, tuple[str, ...]]] = []
        for b, asked in list(self.asked.items()):
            if now > asked.until:
                del self.asked[b]
                said.append((NOT_TAKEN.format(a=asked.names[asked.a], b=asked.names[b]), (asked.a, b)))
        battle = self.battle
        if battle is not None:
            for what, who in tick(battle, now, rnd):
                if what == "won" and not battle.a.startswith(walker_battle.AUTO):
                    got = pay(battle, points)
                    lead = battle.teams[who][0]
                    critter = partners.name_of(lead["num"], lead.get("num_glimmer", False))
                    line = WON.format(w=battle.names[who], critter=critter)
                    if got.get("xp"):
                        line += WON_XP.format(critter=critter, xp=got["xp"])
                    if got.get("points"):
                        line += WON_POINTS.format(w=battle.names[who], points=got["points"])
                    said.append((line, (battle.a, battle.b)))
                elif what == "closed":
                    self.battle = None
        while self.battle is None and self.line:
            nxt = self.line.pop(0)
            line = self._begin(nxt, now)
            if line:
                said.append((line, (nxt.a, nxt.b)))
        return said


BATTLES = Battles()
