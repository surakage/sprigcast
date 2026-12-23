"""Writes stage_poses.json beside this file: the moves Critter Catch needs (stage_pack.py's STAGE), larger than Chat
Walkers' and with ones of its own: leaping out, calling, alarmed by the Basket, pulled up kicking, bursting free, looking
round before it bolts. Same Poses as critter_rig's, plus nod (its head tipped back, looking up). Run it with the app's
Python, as poses.py."""

import json
import sys
from dataclasses import asdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2] / "src"))

from sprigcast import critter_rig  # noqa: E402
from sprigcast.critter_rig import Pose  # noqa: E402

UP = {"front": (0.42, 0.95), "back": (-0.42, 0.95)}
WIDE = {"front": (0.55, 0.72), "back": (-0.55, 0.72)}


def spawn():
    """Curled up small, springs open, over the top, down with a squash, and there it is."""
    return [Pose(sx=.94, sy=.86, tuck=1, eyes="shut", sway=-1), Pose(sx=.84, sy=1.20, tuck=-.8, sway=1, tilt=-6, **UP),
            Pose(sx=.93, sy=1.09, tuck=.5, sway=.6, tilt=-3, eyes="happy", **UP),
            Pose(sx=1.03, sy=.98, tuck=1, tilt=4, eyes="happy", **WIDE),
            Pose(sx=.94, sy=1.08, tuck=.2, sway=-1, tilt=2, eyes="happy", **UP),
            Pose(sx=1.22, sy=.74, sway=1, eyes="shut"), Pose(sx=.92, sy=1.10, sway=-.8, eyes="happy", **WIDE),
            Pose(sx=1.03, sy=.97, sway=.4, eyes="happy", **WIDE), Pose(sway=-.2)]


def call():
    """Breathes in, throws its head back and calls out, twice; the mouth is open (moves.LAUGH)."""
    return [Pose(sx=1.09, sy=.88, lean=3), Pose(sx=.92, sy=1.12, lean=-5, sway=1, up=5, **WIDE),
            Pose(sx=.96, sy=1.07, lean=-4, sway=-1, up=3, **WIDE), Pose(sx=.92, sy=1.12, lean=-5, sway=1, up=5, **WIDE),
            Pose(sx=1.05, sy=.94, sway=-.4)], [0, .34, .22, .34, .08]


def alarm():
    """A start, then it stares up at what's coming, trembling (from the fifth picture on, round and round)."""
    return [Pose(sx=1.08, sy=.88), Pose(sx=.90, sy=1.13, up=9, lean=-8, sway=1, **WIDE),
            Pose(sx=1.05, sy=.95, lean=-7, sway=-.5, tilt=1.4, front=(.34, .62), back=(-.34, .62)),
            Pose(sx=1.05, sy=.94, lean=-7, sway=.5, tilt=-1.4, front=(.38, .66), back=(-.30, .60))], [.1, .5, .5, .5]


def flail():
    """Off its feet in the light, kicking."""
    out = []
    for i in range(4):
        s = (1, 0, -1, 0)[i]
        c = (0, 1, 0, -1)[i]
        out.append(Pose(sx=.95 + .03 * c, sy=1.07 - .04 * c, tuck=.9 * s, tilt=11 * s, lean=-5 * c, sway=s or c, lift=10, eyes="hurt",
                        front=(.45 + .08 * s, .78 + .20 * c), back=(-.45 + .08 * s, .78 - .20 * c)))
    return out


def burst():
    """Out of the Basket like a star, lands hard, shakes the wicker off, stands its ground."""
    return [Pose(sx=1.12, sy=1.10, tuck=-.8, lift=6, sway=1, **UP), Pose(sx=.95, sy=1.08, tuck=.4, lift=4, sway=-1, **WIDE),
            Pose(sx=1.20, sy=.76, sway=1, eyes="shut"), Pose(tilt=6, turn=.9, sway=1, eyes="shut", sy=1.03),
            Pose(tilt=-6, turn=-1.2, sway=-1, eyes="shut", sy=.98), Pose(tilt=5, turn=.8, sway=1, eyes="shut", sy=1.03),
            Pose(tilt=-3, turn=-.7, sway=-1, eyes="shut", sy=.99), Pose(sx=.97, sy=1.05, sway=.4, lean=-3, front=(.36, .50), back=(-.36, .50)),
            Pose(sway=0)]


def look():
    """Time to go: a look one way, a look the other, and up it jumps."""
    return [Pose(turn=.4, sy=.98), Pose(turn=-4.0, lean=-5, tilt=-2, sy=1.03, sx=.98, sway=-1), Pose(turn=-4.0, lean=-5, tilt=-2, sy=1.02, sway=-.4),
            Pose(turn=0, sy=.93, sx=1.05, eyes="shut"), Pose(turn=1.1, lean=5, tilt=2, sy=1.03, sx=.98, sway=1),
            Pose(turn=1.1, lean=5, tilt=2, sy=1.02, sway=.4), Pose(sx=.90, sy=1.13, up=10, sway=1, **WIDE), Pose(sx=1.14, sy=.84, sway=-1)]


# the move, whether it goes round (then from which pose)
OWN = {"spawn": (spawn, None), "call": (call, None), "alarm": (alarm, 2), "flail": (flail, 0), "burst": (burst, None), "look": (look, None)}


def between(keys, back):
    out = []
    for i, key in enumerate(keys):
        after = keys[i + 1] if i + 1 < len(keys) else keys[back if back is not None else i]
        out += [critter_rig._between(key, after, 0), critter_rig._between(key, after, .5)]
    return out if back is not None else out[:-1]


critter_rig.rig("burrbit")
made = {}
for name in critter_rig._RAW:
    r = critter_rig.rig(name)
    actions = {"idle": [asdict(p) for p in critter_rig.poses(r, "idle")]}
    for action, (how, back) in OWN.items():
        keys = how()
        nods = [0.0] * 99
        if isinstance(keys, tuple):
            keys, nods = keys
        rows = [asdict(p) for p in between(keys, back)]
        for i, row in enumerate(rows):
            a = nods[i // 2]
            b = nods[i // 2 + 1] if i // 2 + 1 < len(keys) else nods[back or 0]
            row["nod"] = a + (b - a) * (i % 2) / 2
        actions[action] = rows
    actions["run"] = [asdict(p) for p in critter_rig.poses(r, "run")]
    made[name] = {"style": r.style, "actions": actions}
(HERE / "stage_poses.json").write_text(json.dumps(made))
print(len(made), "critters,", {a: len(v) for a, v in actions.items()})
