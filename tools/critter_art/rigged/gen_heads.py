"""gen_heads.py <film module> <frames dir> <kind>: what the packer needs beside a critter's pictures, for any film
module that has shape(m, a, i) (sheep_film, tort_film, stone_film, bubble_film, crab_film).
<kind>.0.json: the ground point, the top of the head in every picture, half width, height and PX.
<kind>-poses.json: each picture's tilt and lift (pack_rigged.py reads them with POSES=<that file>)."""
import importlib, json, os, sys
sys.path.insert(0, "/tmp/jk")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
from PIL import Image
FL = importlib.import_module(sys.argv[1])
import brick_film as BF
out, kind = sys.argv[2], sys.argv[3]
C = getattr(FL, "C", None) or importlib.import_module(os.environ["QUAD"])
m = C.build(kind, cache=f"/tmp/jk/{kind}.npz")
AT, FRM = np.array([0, 0, 1.22]), np.array([0, -10, 2.35])
f = (AT - FRM) / np.linalg.norm(AT - FRM)
r = np.cross(f, [0, 0, 1.0]); r /= np.linalg.norm(r)
u = np.cross(r, f)
px = lambda p: (round(BF.W / 2 + float((np.asarray(p, float) - AT) @ r) * BF.PX, 1), round(BF.H / 2 - float((np.asarray(p, float) - AT) @ u) * BF.PX, 1))
near = np.nonzero((np.abs(m.V[:, 0] - m.HC[0]) < .07) & (np.abs(m.V[:, 1] - m.HC[1]) < .07))[0]
crown = int(near[np.argmax(m.V[near, 2])])
heads, poses = {}, {}
for a, n in BF.N.items():
    poses[a] = []
    for i in range(n):
        j = min(i, 6) if a == "ko" else i  # ko 07 on are the lying picture again (the game makes the dust)
        V, _ = FL.shape(m, a, j)
        heads[f"{a}-{i:02d}"] = px(V[crown])
        poses[a].append(dict(tilt=0.0, lift=0.0))  # the pictures already lie on the ground
foot = px((0, 0, 0))
al = np.array(Image.open(f"{out}/{kind}-idle-00.png").convert("RGBA"))[..., 3] > 60
rows, cols = np.flatnonzero(al.any(axis=1)), np.flatnonzero(al.any(axis=0))
half = float(max(foot[0] - cols[0], cols[-1] - foot[0]))
json.dump(dict(foot=foot, heads=heads, half=round(half, 1), tall=round(float(foot[1] - rows[0]), 1), px=BF.PX), open(f"{out}/{kind}.0.json", "w"))
json.dump(poses, open(f"{out}/{kind}-poses.json", "w"))
print(kind, len(heads), "foot", foot, "idle head", heads["idle-00"], "half", half, "tall", foot[1] - rows[0])
