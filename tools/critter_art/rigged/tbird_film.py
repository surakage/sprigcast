"""tbird_film.py <kind> <out dir> [moves]: Clementine's owlfilm.py moves played by Tamarind's birds (tbird.py).
STAGE=1 PX=165 gives the Critter Catch moves and the standing loop.
The user's rule (2026-12-25 03:48Z): a critter with legs and wings walks normally and FLIES WHEN RUNNING. So these
birds stand, waddle and do everything else on their feet as the owls do, and the run is real flight: off the ground,
wings beating, feet tucked up, leaning into it."""
import math
import numpy as np
import owlfilm as OF
import tbird

OF.R = tbird
OF.APP_TALL.update(letterwing=1.40, wayfinch=1.28, pyrelark=1.62)
N, SIDE = OF.N, OF.SIDE
HOVER = .34
TUCK = (0, -.02, .05)
_move = OF.move
ez, cl = OF.ez, OF.cl


def fly(action, i):
    k, face = _move(action, i)
    if action != "run":
        return k, face
    k = dict(k)
    ph = i / 4
    for nm in ("L", "R"):
        k["f" + nm] = TUCK
        k["th" + nm] = .9
        k["c" + nm] = 1
    k["lift"] = float(k["lift"]) + HOVER + .025 * math.sin(math.tau * ph)
    return k, face


OF.move = fly
shape = OF.pose_frame

if __name__ == "__main__":
    OF.main()
