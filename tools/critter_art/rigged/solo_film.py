"""solo_film.py: the shared part of a film for a critter with its own small rig (star.py, stump.py ...): a critter's own
<x>_film.py gives move(m, a, i) -> (pose, X), stand_move, own_move, and calls setup(); this file lays the moves out as
the games play them, keeps everything inside the picture, and renders. Same frame, sizes and options as brick_film.py
(PX, PART, POSES for Critter Catch, OWN for previews). X: sx, sy, tilt, lift, along, turn (as brick_film)."""
import json, math, os, sys, time
sys.path.insert(0, "/tmp/jk")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
from brick_film import keyed, roty, rotz, ez, cl, N, SIDE, ART, PX, W, H, played, stand_beat, plus, STAND, chan, mix, SLOTS
from stage import Stage

tau, pi = math.tau, math.pi
TOP = 2.72
S = dict(C=None, move=None, stand=None, own=None, side=1.0, grain=(70, .22), STAGE=None)
OWN = bool(os.environ.get("OWN"))


def setup(C, move, stand_move, own_move, side=1.0, grain=(70, .22)):
    """side: how far a side move is turned (1.0 for most; less for a flat critter that should keep facing us)."""
    S.update(C=C, move=move, stand=stand_move, own=own_move, side=side, grain=grain)


def turned():
    """The turn that takes the front view round to the MIRROR of a side move (the game mirrors the run)."""
    return -(S["side"] + .40)


def shape(m, a, i):
    C = S["C"]
    p, X = S["stand"](m, i) if a == "stand" else S["own"](m, a, i) if (a in SLOTS and (S["STAGE"] or OWN)) else played(S["move"])(m, a, i)
    V, A = C.pose(m, p)
    top = float(V[:, 2].max()) * m.K["scale"] * X["sy"] + X["lift"] * ART + .10 * abs(math.sin(math.radians(X["tilt"]))) * 3
    shape.clamped = top > TOP
    if top > TOP:
        X["lift"] = X["lift"] - (top - TOP) / ART
    yaw = (S["side"] if a in SIDE else .40) + X["turn"]
    tilt = math.radians(X["tilt"])
    M = roty(tilt) @ np.diag([X["sx"], X["sx"], X["sy"]]).astype(np.float32) @ rotz(yaw) * m.K["scale"]
    mid = np.array([0, 0, .6], np.float32)
    t = np.array([X["along"] * ART, 0, X["lift"] * ART], np.float32) + mid - roty(tilt) @ mid
    V = (V - np.array([0, m.mid_y, 0], np.float32)) @ M.T + t
    return V.astype(np.float32), np.einsum("ij,vjk->vik", M, A).astype(np.float32)


def main():
    C = S["C"]
    kind, out, want = sys.argv[1], sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else ""
    os.makedirs(out, exist_ok=True)
    jobs = []
    if os.environ.get("POSES"):
        S["STAGE"] = json.load(open(os.environ["POSES"]))
    STAGE = S["STAGE"]
    for a in (want.split(",") if want else (STAGE or N)):
        a, *pick = a.split("/")
        jobs += [(a, int(i)) for i in pick] if pick else [(a, i) for i in range(72 if a == "stand" else len(STAGE[a]) if STAGE else N[a] if a != "ko" else 7)]
    share, of = (int(v) for v in os.environ.get("PART", "0/1").split("/"))
    jobs = [j for j in jobs[share::of] if not os.path.exists(f"{out}/{kind}-{j[0]}-{j[1]:02d}.png")]
    if not jobs:
        return
    E = os.environ.get
    m = C.build(kind, cache=f"/tmp/jk/{kind}.npz")
    st = Stage(m, res=(W, H), ss=int(E("SS", "1")), samples=int(E("S", "12")), fur=m.K.get("fur"), grain=S["grain"], shadow=False)
    st.camera((0, 0, 1.22), (0, -10, 2.35), W / PX)
    t0 = time.time()
    for a, i in jobs:
        V, A = shape(m, a, i)
        st.shot(V, A, f"{out}/{kind}-{a}-{i:02d}.png", bg=E("BG") or None)
        print(a, i, round(time.time() - t0), flush=True)
