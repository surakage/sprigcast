"""tfilm.py: the shared part of Tamarind's own-rig films (tfloat_film.py, tsnake_film.py): the app's frame, the games'
picture layouts, and the render loop. A film module gives move(m, a, i), stand_move(m, i), own_move(m, a, i), each
returning (pose, X) with X = sx, sy, tilt (degrees, forward), lift and along (app pixels), turn (radians), and may
set X["floor"] (0..1: how far a floater has dropped to the ground)."""
import json, math, os, sys, time
import numpy as np
from brick_film import roty, rotz, N, SIDE, ART, PX, W, H, played, SLOTS
from stage import Stage

TOP = 2.72
OWN = bool(os.environ.get("OWN"))


class Film:
    def __init__(self, C, move, stand_move, own_move, scale, mid, fur=None, layout=None):
        self.C, self.move, self.stand_move, self.own_move, self.scale, self.mid, self.fur = C, move, stand_move, own_move, scale, mid, fur
        self.layout = layout or played(move, 6.0)
        self.STAGE = None

    def shape(self, m, a, i):
        p, X = self.stand_move(m, i) if a == "stand" else self.own_move(m, a, i) if (a in SLOTS and (self.STAGE or OWN)) else self.layout(m, a, i)
        V, A = self.C.pose(m, p)
        sc = self.scale
        yaw = (1.0 if a in SIDE else .40) + X.get("turn", 0.0)
        tilt = math.radians(X.get("tilt", 0.0))
        M = roty(tilt) @ np.diag([X["sx"], X["sx"], X["sy"]]).astype(np.float32) @ rotz(yaw) * sc
        mid = np.array([0, 0, self.mid * sc], np.float32)
        V = V @ M.T + (mid - roty(tilt) @ mid)
        lo = float(V[:, 2].min())
        fl = X.get("floor", 0.0)
        V[:, 2] += -lo * fl if lo > 0 else -lo  # dropped to the ground by "floor"; never below it
        lift = X.get("lift", 0.0) * ART
        top = float(V[:, 2].max()) + lift
        if top > TOP:
            lift = max(0.0, lift - (top - TOP))
        V += np.array([X.get("along", 0.0) * ART, 0, lift], np.float32)
        return V.astype(np.float32), np.einsum("ij,vjk->vik", M, A).astype(np.float32)

    def main(self):
        kind, out, want = sys.argv[1], sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else ""
        os.makedirs(out, exist_ok=True)
        if os.environ.get("POSES"):
            self.STAGE = json.load(open(os.environ["POSES"]))
        jobs = []
        for a in (want.split(",") if want else (self.STAGE or N)):
            a, *pick = a.split("/")
            jobs += [(a, int(i)) for i in pick] if pick else [(a, i) for i in range(72 if a == "stand" else len(self.STAGE[a]) if self.STAGE else N[a] if a != "ko" else 7)]
        jobs = [j for j in jobs if not os.path.exists(f"{out}/{kind}-{j[0]}-{j[1]:02d}.png")]
        if not jobs:
            return
        E = os.environ.get
        m = self.C.build(kind, cache=f"/tmp/tk/{kind}.npz")
        st = Stage(m, res=(W, H), ss=int(E("SS", "1")), samples=int(E("S", "12")), fur=self.fur, grain=(70, .22), shadow=False)
        st.camera((0, 0, 1.22), (0, -10, 2.35), W / PX)
        t0 = time.time()
        for a, i in jobs:
            V, A = self.shape(m, a, i)
            st.shot(V, A, f"{out}/{kind}-{a}-{i:02d}.png", bg=E("BG") or None)
            print(a, i, round(time.time() - t0), flush=True)
