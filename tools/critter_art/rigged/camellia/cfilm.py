"""cfilm.py <out dir> [moves]: film.py for Camellia's critters. Same pictures, sizes, names and options (PX, POSES,
STAND, OWN, PART, S), with two hooks a critter module may have:
  FRAME(film, m, action, i, run) -> (pose, M, t)   a critter on its own rig plays every move itself
  TWEAK(film, action, i, n, p, M, t) -> (p, M, t)  a critter on the raccoon's rig changes some moves (a hop for a walk)"""
import json, os, sys, time
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import film as FL
from stage import Stage
from clook import cache
R = FL.R


def frame(m, a, i, run):
    if hasattr(R, "FRAME"):
        return R.FRAME(FL, m, a, i, run)
    p, M, t = FL.frame(m, a, i, run)
    if hasattr(R, "TWEAK"):
        p, M, t = R.TWEAK(FL, a, i, len(run), p, M, t)
    return p, M, t


def main():
    out, want = sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else ""
    data = json.load(open(os.environ.get("POSES") or f"{FL.HERE}/poses2.json"))
    os.makedirs(out, exist_ok=True)
    name = FL.NAME
    stand = FL.STAND and "idle" in data
    if stand:
        data["idle"] = [data["idle"][0]] * FL.STAND
    jobs = []
    for a in (want.split(",") if want else data):
        a, *pick = a.split("/")
        jobs += [(a, int(i)) for i in pick] if pick else [(a, i) for i in range(len(data[a]))]
    fn = lambda a, i: f"{out}/{name}-{'stand' if stand and a == 'idle' else a}-{i:02d}.png"
    jobs = [j for j in jobs if not os.path.exists(fn(*j))]
    if not jobs:
        return
    E = os.environ.get
    m = R.build(cache=cache(R))
    st = Stage(m, res=(FL.W, FL.H), ss=int(E("SS", "1")), samples=int(E("S", "12")), fur=R.FUR, shadow=False)
    st.camera((0, 0, 1.22), (0, -10, 2.35), FL.W / FL.PX)
    t0 = time.time()
    for a, i in jobs:
        p, M, t = frame(m, a, i, data[a])
        V, A = R.pose(m, p)
        Vw = V @ M.T + t
        if a == "ko":  # knocked out it lies ON the floor: its lowest point comes down to the ground as it lands
            Vw[:, 2] -= min(1.0, max(0.0, (i - 3) / 3)) * max(0.0, float(Vw[:, 2].min()) - .01)
        im = st.shot(Vw, np.einsum("ij,vjk->vik", M, A), fn(a, i), bg=E("BG") or None)
        al = np.asarray(im)[..., 3]
        edge = " TOUCHES BORDER" if max(al[0].max(), al[-1].max(), al[:, 0].max(), al[:, -1].max()) > 8 else ""
        print(a, i, round(time.time() - t0), edge, flush=True)


if __name__ == "__main__":
    main()
