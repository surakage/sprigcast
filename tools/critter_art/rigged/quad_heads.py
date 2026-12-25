"""quad_heads.py <frames dir> <kind>: what the packer needs beside a four-legged critter's pictures (QUAD=misthare for the mist hares).
<kind>.0.json: the ground point, the top of the head in every picture, half width, height and PX.
<kind>-poses.json: each picture's tilt and lift (pack_rigged.py reads them with POSES=<that file>)."""
import json, os, sys
sys.path.insert(0, "/tmp/jk")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
from PIL import Image
import importlib
if os.environ.get("FILM"):  # FILM=stump_film (or star_film, ink_film, chime_film): the small rigs built on solo_film
    FL = importlib.import_module(os.environ["FILM"])
    C = FL.C
    for k in ("W", "H", "PX"):
        setattr(FL, k, getattr(FL.F, k))
else:
    C = importlib.import_module(os.environ.get("QUAD", "quad"))
    import quad_film as FL

out, kind = sys.argv[1], sys.argv[2]
m = C.build(kind, cache=f"/tmp/jk/{kind}.npz")
AT, FRM = np.array([0, 0, 1.22]), np.array([0, -10, 2.35])
f = (AT - FRM) / np.linalg.norm(AT - FRM)
r = np.cross(f, [0, 0, 1.0]); r /= np.linalg.norm(r)
u = np.cross(r, f)
px = lambda p: (round(FL.W / 2 + float((np.asarray(p, float) - AT) @ r) * FL.PX, 1), round(FL.H / 2 - float((np.asarray(p, float) - AT) @ u) * FL.PX, 1))
w = float(os.environ.get("CROWN", ".06"))  # CROWN=.38 for a body with a hole in the top (Hollowlog)
near = np.nonzero((np.abs(m.V[:, 0]) < w) & (np.abs(m.V[:, 1] - m.HC[1]) < w))[0]
if os.environ.get("BONE"):  # BONE=head: only skin that rides that bone (Wishburst's tail passes over its head)
    bi = list(m.bones).index(os.environ["BONE"])
    near = near[m.W[near, bi] > .5]
crown = int(near[np.argmax(m.V[near, 2])])
heads, poses = {}, {}
for a, n in FL.N.items():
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
json.dump(dict(foot=foot, heads=heads, half=round(half, 1), tall=round(float(foot[1] - rows[0]), 1), px=FL.PX), open(f"{out}/{kind}.0.json", "w"))
json.dump(poses, open(f"{out}/{kind}-poses.json", "w"))
print(kind, len(heads), "foot", foot, "idle head", heads["idle-00"], "half", half, "tall", foot[1] - rows[0])
