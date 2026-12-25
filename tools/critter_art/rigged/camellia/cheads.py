"""cheads.py <frames dir> <critter>: heads.py for Camellia's critters (run with the same CRITTER / KIND / BUG / PX as cfilm.py).
Writes <critter>.0.json beside the pictures: the ground point, the top of the head in every picture, half width, height, PX."""
import json, os, sys
import numpy as np
from PIL import Image
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import film as FL
import cfilm
from clook import cache
R = FL.R

out, name = sys.argv[1], sys.argv[2]
m = R.build(cache=cache(R))
AT, FRM = np.array([0, 0, 1.22]), np.array([0, -10, 2.35])
f = (AT - FRM) / np.linalg.norm(AT - FRM)
r = np.cross(f, [0, 0, 1.0]); r /= np.linalg.norm(r)
u = np.cross(r, f)
px = lambda p: (round(FL.W / 2 + float((np.asarray(p, float) - AT) @ r) * FL.PX, 1), round(FL.H / 2 - float((np.asarray(p, float) - AT) @ u) * FL.PX, 1))
crown = int(np.argmin(np.linalg.norm(m.V - np.array(R.HC) - [0, 0, R.HR[2]], axis=1)))
data = json.load(open(os.environ.get("POSES") or FL.HERE + "/poses2.json"))
spots = {}
for a, run in data.items():
    for i in range(len(run)):
        p, M, t = cfilm.frame(m, a, i, run)
        V, A = R.pose(m, p)
        spots[f"{a}-{i:02d}"] = px(V[crown] @ M.T + t)
foot = px((0, 0, 0))
al = np.array(Image.open(f"{out}/{name}-idle-00.png").convert("RGBA"))[..., 3] > 60
cols = np.flatnonzero(al.any(axis=0))
half = float(max(foot[0] - cols[0], cols[-1] - foot[0]))
json.dump(dict(foot=foot, heads=spots, half=round(half, 1), tall=FL.TALL * FL.PX, px=FL.PX), open(f"{out}/{name}.0.json", "w"))
print(name, len(spots), "foot", foot, "idle head", spots["idle-00"], "half", half)
