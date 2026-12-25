"""heads.py <frames dir> <critter>: writes <critter>.0.json beside the pictures, as the repo's render.py does: where
the ground point is, where the top of the head is in every picture, its half width and height, and PX."""
import json, os, sys
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import film_l as FL
R = FL.R  # CRITTER=<module> picks the critter, as for film.py

out, name = sys.argv[1], sys.argv[2]
m = R.build(cache=os.path.dirname(os.path.abspath(__file__)) + f"/{FL.NAME}.npz")
AT, FRM = np.array([0, 0, 1.22]), np.array([0, -10, 2.35])
f = (AT - FRM) / np.linalg.norm(AT - FRM)
r = np.cross(f, [0, 0, 1.0]); r /= np.linalg.norm(r)
u = np.cross(r, f)
px = lambda p: (round(FL.W / 2 + float((np.asarray(p, float) - AT) @ r) * FL.PX, 1), round(FL.H / 2 - float((np.asarray(p, float) - AT) @ u) * FL.PX, 1))
near = np.nonzero((np.abs(m.V[:, 0]) < .05) & (np.abs(m.V[:, 1]) < .12))[0]
crown = int(near[np.argmax(m.V[near, 2])])  # the top of the cap
data = json.load(open(os.environ.get("POSES") or FL.HERE + "/poses2.json"))
spots = {}
for a, run in data.items():
    for i in range(len(run)):
        p, M, t = FL.frame(m, a, i, run)
        V, A = R.pose(m, p)
        spots[f"{a}-{i:02d}"] = px(V[crown] @ M.T + t)
json.dump(dict(foot=px((0, 0, 0)), heads=spots, half=getattr(R, "HALF", .66) * FL.PX, tall=FL.TALL * FL.PX, px=FL.PX), open(f"{out}/{name}.0.json", "w"))
print(len(spots), px((0, 0, 0)), spots["idle-00"])
