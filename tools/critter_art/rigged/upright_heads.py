"""upright_heads.py <frames dir> <critter>: writes <critter>.0.json beside the pictures of an upright critter filmed with
family_film.py (CRITTER=clay CLAY=<name>, CRITTER=mask MASK=<name>): the ground point, the top of its head in every
picture, its half width and height, and PX. POSES=stage_poses.json with PX=165 for Critter Catch's pictures (with the
72-picture "stand" loop counted in)."""
import json, os, sys
import numpy as np
from PIL import Image
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import importlib
R = importlib.import_module(os.environ.get("CRITTER", "raccoon"))
FL = importlib.import_module(os.environ.get("FILMMOD", "upright_film"))

out, name = sys.argv[1], sys.argv[2]
m = R.build(cache=os.path.dirname(os.path.abspath(__file__)) + f"/{R.NAME}.npz")
AT, FRM = np.array([0, 0, 1.22]), np.array([0, -10, 2.35])
f = (AT - FRM) / np.linalg.norm(AT - FRM)
r = np.cross(f, [0, 0, 1.0]); r /= np.linalg.norm(r)
u = np.cross(r, f)
px = lambda p: (round(FL.W / 2 + float((np.asarray(p, float) - AT) @ r) * FL.PX, 1), round(FL.H / 2 - float((np.asarray(p, float) - AT) @ u) * FL.PX, 1))
near = np.nonzero(np.abs(m.V[:, 0]) < .12)[0]
crown = int(near[np.argmax(m.V[near, 2])])
data = json.load(open(os.environ.get("POSES") or FL.HERE + "/poses2.json"))
spots = {}
for a, run in data.items():
    for i in range(len(run)):
        V, A = FL.placed(m, a, i, run)
        spots[f"{a}-{i:02d}"] = px(V[crown])
first = "idle"
if os.environ.get("POSES"):  # the standing loop: the idle's first pose, 72 times over, through film's stand()
    FL.STAND = 72
    run = [data["idle"][0]] * 72
    for i in range(72):
        V, A = FL.placed(m, "idle", i, run)
        spots[f"stand-{i:02d}"] = px(V[crown])
foot = px((0, 0, 0))
al = np.array(Image.open(f"{out}/{name}-{first}-00.png").convert("RGBA"))[..., 3] > 60
rows, cols = np.flatnonzero(al.any(axis=1)), np.flatnonzero(al.any(axis=0))
half = float(max(foot[0] - cols[0], cols[-1] - foot[0]))
json.dump(dict(foot=foot, heads=spots, half=round(half, 1), tall=round(float(foot[1] - rows[0]), 1), px=FL.PX), open(f"{out}/{name}.0.json", "w"))
print(name, len(spots), foot, spots["idle-00"], "half", half, "tall", foot[1] - rows[0])
