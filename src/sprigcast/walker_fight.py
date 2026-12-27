"""How Chat Walkers' duels and Battle Royale look, moment by moment (user 2026-12-22: "their fighting animation needs
clean up ... let them dissolve off screen ... particle dust ... the finishing move to win should be cooler").

walker_arena settles who wins; moves() says what each fighter does at any moment of it: they step into a punch, get
knocked back by one, hop away from a miss. Then the winner gathers itself (a golden glow, CHARGE_S) while the other
one reels, and ends it with one of three finishing moves. Who's knocked out flies back, lands, and crumbles into dust
that blows away (critter_rig's "dust" strip). No drawing here: numbers only.
"""

from __future__ import annotations

import math
from typing import Any

FINISHES = ("slam", "dash", "spin")  # down from a great leap; straight through; round and round, then up
CHARGE_S = 1.25  # the wind-up everyone can see coming
FALL_S = 0.62  # flying back, until it's down
DUST_S = 1.35  # then dust, until it's gone
CHEER_AT = 0.85  # after the last blow

# each finishing move: how long before the blow it sets off, and how far back and how high (in walkers) it sends the other
_FINISH = {"slam": (0.46, 0.55, 0.45), "dash": (0.17, 1.0, 0.55), "spin": (0.60, 0.5, 1.35)}


def _ease(p: float) -> float:
    p = min(1.0, max(0.0, p))
    return p * p * (3 - 2 * p)


def _hop(p: float) -> float:
    return 4 * p * (1 - p) if 0 < p < 1 else 0.0


def dust_at(bout: dict, t: float) -> float | None:
    """How far gone the knocked out is: None until it's down, then 0..1, 1 when nothing's left."""
    p = (t - bout["blows"][-1][0] - FALL_S) / DUST_S
    return None if p < 0 else min(1.0, p)


def moves(key: str, bout: dict, t: float, now: float, reach: float = 1.5) -> dict[str, Any]:
    """What a fighter does t seconds into its fight, its opponent `reach` walkers away.
    do, frame: its action and how far through; dx, lift: where it is, in walkers toward the other one and up;
    thin, flip: spinning; glow: 0..1 as it gathers itself; dizzy; trail: how strong the pictures it leaves behind."""
    loses, end = key == bout["loser"], bout["blows"][-1][0]
    if "hp" in bout:  # a turn-by-turn fight (walker_battle): a Health bar, not hearts
        hearts, of, hp = None, 0, _hp(bout, key, t)
    else:
        of, hp = bout["hearts"], None
        hearts = max(0, of - sum(1 for at, who, how, *_ in bout["blows"] if how == "hit" and who != key and at <= t))
    act = {"do": "guard", "frame": (now * 8 + (0 if key == bout["a"] else 2)) % 4, "hearts": hearts,
           "of": of, "hp": hp, "dx": 0.0, "lift": 0.0, "thin": 1.0, "flip": False, "glow": 0.0, "dizzy": False,
           "trail": 0.0}
    d = t - end
    finish = bout.get("finish") or FINISHES[0]
    if loses and d >= 0:
        _, back, high = _FINISH[finish]
        p = min(1.0, d / FALL_S)
        act.update(do="ko", frame=6.0 * p, dx=-back * (1 - (1 - p) ** 2), lift=high * _hop(p / 0.86))
    elif d >= -CHARGE_S:
        if loses:
            act.update(do="hit", frame=0.8 + 0.6 * math.sin(now * 5), dx=0.05 * math.sin(now * 5), dizzy=True)
        else:
            act.update(_finisher(finish, d, now, reach), hearts=act["hearts"] if d < 0 else None,
                       hp=act["hp"] if d < 0 else None)
    else:
        _trade(act, key, bout, t)
    return act


def _trade(act: dict, key: str, bout: dict, t: float) -> None:
    """The blows before the last: a step in with each punch, a jolt back from each hit, a hop away from a miss, and a
    move that isn't a strike played with the walker's own move for it (a guard, a cheer, a dodge, a wave, a nap)."""
    for at, who, how, *more in bout["blows"][:-1]:
        d = t - at
        if how == "status":  # its effect: a jolt from its harm, a lost turn asleep or caught, a shake when it's over
            if who == key and 0 <= d < 0.6:
                if more and len(more) > 2 and more[1]:
                    act.update(do="hit", frame=min(2.9, d / 0.2), dx=-0.08 * math.sin(math.pi * d / 0.6))
                else:
                    from sprigcast import walker_battle

                    word = str(more[2]) if more and len(more) > 2 else ""
                    do = "sleep" if word == walker_battle.SKIPS["Drowsy"] else "cheer" if word in walker_battle.OVER.values() else "hit"
                    act.update(do=do, frame=min(7.9, d / 0.6 * 8) if do != "hit" else min(2.9, d / 0.2))
            continue
        if how == "help":
            if who == key and -0.1 <= d < HELP_S:
                plays = _plays(str(more[0]) if more else "")
                act.update(do=plays, frame=min(7.9, (d + 0.1) / HELP_S * 8), glow=0.5 * math.sin(math.pi * max(0.0, d) / HELP_S))
            continue
        if who == key and -0.34 <= d < 0.34:
            act.update(do="punch", frame=0 if d < -0.12 else 1 if d < -0.02 else 2 if d < 0.10 else 3 if d < 0.2 else 4,
                       dx=0.36 * _ease((d + 0.24) / 0.22) * (1 - _ease((d - 0.08) / 0.24)))
        elif who != key and how == "hit" and 0 <= d < 0.46:
            act.update(do="hit", frame=min(2.9, d / 0.15), dx=-0.26 * _ease(d / 0.09) * (1 - _ease((d - 0.16) / 0.3)))
        elif who != key and how == "miss" and -0.12 <= d < 0.36:
            p = (d + 0.12) / 0.48
            act.update(do="dodge", frame=min(2.9, p * 3), dx=-0.34 * math.sin(math.pi * p), lift=0.16 * _hop(p / 0.6))


HELP_S = 1.0  # a move that isn't a strike, on screen


def _plays(move: str) -> str:
    """The walker's own move a battle move shows with (moves.json "plays")."""
    from sprigcast import critter_battle

    plays = (critter_battle.moves().get(move) or {}).get("plays", "cheer")
    return plays if plays in ("guard", "cheer", "dodge", "wave", "sleep") else "cheer"


def _hp(bout: dict, key: str, t: float) -> tuple[int, int]:
    from sprigcast import walker_battle

    return walker_battle.hp_at(bout, key, t)


def _finisher(finish: str, d: float, now: float, reach: float) -> dict[str, Any]:
    """The winner, d seconds from its last blow landing (at 0)."""
    off = _FINISH[finish][0]
    if d < -off:  # gathering itself: a step back, down low, trembling, brighter and brighter
        p = (d + CHARGE_S) / (CHARGE_S - off)
        return {"do": "jump", "frame": 0.2 + 0.8 * _ease(p * 1.6), "glow": _ease(p * 1.4),
                "dx": -0.34 * _ease(p * 2) + 0.022 * p * math.sin(now * 70)}
    p = (d + off) / off  # 0..1 to the blow
    if finish == "slam":
        close = reach * 0.62
        if d < 0:
            return {"do": "jump", "frame": 2 + 3.4 * p, "glow": 1.0, "trail": 1.0, "lift": 1.8 * _hop(p),
                    "dx": -0.34 + (close + 0.34) * p}
        if d < 0.24:
            return {"do": "jump", "frame": 6.0 + min(0.9, d / 0.14), "glow": 1 - d / 0.24, "dx": close}
        p = (d - 0.24) / 0.46  # back to its own place in one hop
        if p < 1:
            return {"do": "jump", "frame": 2 + 4 * p, "dx": close * (1 - _ease(p)), "lift": 0.45 * _hop(p)}
    elif finish == "dash":
        close = reach * 0.60
        if d < 0:
            return {"do": "run" if p < 0.7 else "punch", "frame": now * 22 % 8 if p < 0.7 else 2, "glow": 1.0,
                    "trail": 1.0, "dx": -0.34 + (close + 0.34) * p * p}
        if d < 0.30:
            return {"do": "punch", "frame": 2 if d < 0.2 else 3, "glow": 1 - d / 0.30, "dx": close + 0.10 * _ease(d / 0.2)}
        p = (d - 0.30) / 0.42
        if p < 1:
            return {"do": "jump", "frame": 2 + 4 * p, "dx": (close + 0.1) * (1 - _ease(p)), "lift": 0.35 * _hop(p)}
    else:
        close = reach * 0.52
        if d < 0:  # faster and faster round (three turns), in under the other one
            turn = math.tau * 3 * p * p
            return {"do": "guard", "frame": 1.0, "glow": 1.0, "trail": 0.7, "dx": -0.34 + (close + 0.34) * _ease(p),
                    "thin": max(0.16, abs(math.cos(turn))), "flip": math.cos(turn) < 0}
        if d < 0.50:
            return {"do": "punch", "frame": 2 if d < 0.3 else 3, "glow": 1 - d / 0.5, "trail": 0.6 if d < 0.2 else 0.0,
                    "dx": close, "lift": 0.95 * _hop(0.02 + d / 0.51)}
        p = (d - 0.50) / 0.35
        if p < 1:
            return {"do": "guard", "frame": now * 8 % 4, "dx": close * (1 - _ease(p))}
    if d < CHEER_AT:
        return {"do": "guard", "frame": now * 8 % 4}
    return {"do": "cheer", "frame": (d - CHEER_AT) * 12 % 8}
