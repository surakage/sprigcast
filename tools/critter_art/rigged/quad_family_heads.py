"""quad_family_heads.py <frames dir> <kind>: what the packer needs beside a four-legged critter's pictures, for the families
whose film file changes quad_film's moves (FILM=hog_film for the hedgehogs, FILM=paper_film for the paper family).
<kind>.0.json: the ground point (the world's, so a flyer stays above it), the top of the head in every picture, half
width, height and PX. <kind>-poses.json: each picture's tilt and lift (pack_rigged.py reads them with POSES=<that file>).
Also copies ko-06 to ko-07..13 (the game makes the dust)."""
import json, os, shutil, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
from PIL import Image
import importlib
importlib.import_module(os.environ["FILM"])
import quad_film as FL
C = FL.C

out, kind = sys.argv[1], sys.argv[2]
m = C.build(kind, cache=os.path.dirname(os.path.abspath(__file__)) + f"/{kind}.npz")
AT, FRM = np.array([0, 0, 1.22]), np.array([0, -10, 2.35])
f = (AT - FRM) / np.linalg.norm(AT - FRM)
r = np.cross(f, [0, 0, 1.0]); r /= np.linalg.norm(r)
u = np.cross(r, f)
px = lambda p: (round(FL.W / 2 + float((np.asarray(p, float) - AT) @ r) * FL.PX, 1), round(FL.H / 2 - float((np.asarray(p, float) - AT) @ u) * FL.PX, 1))
near = np.nonzero((np.abs(m.V[:, 0]) < .06) & (np.abs(m.V[:, 1] - m.HC[1]) < .06))[0]
crown = int(near[np.argmax(m.V[near, 2])])
stage = bool(os.environ.get("POSES"))
if stage:
    FL.STAGE = json.load(open(os.environ["POSES"]))
moves = {**{a: len(v) for a, v in FL.STAGE.items()}, "stand": 72} if stage else dict(FL.N)
heads, poses = {}, {}
for a, n in moves.items():
    poses[a] = []
    for i in range(n):
        j = min(i, 6) if a == "ko" else i
        if a == "ko" and i > 6:
            shutil.copyfile(f"{out}/{kind}-ko-06.png", f"{out}/{kind}-ko-{i:02d}.png")
        V, _ = FL.shape(m, a, j)
        heads[f"{a}-{i:02d}"] = px(V[crown])
        poses[a].append(dict(tilt=0.0, lift=0.0))
foot = px((0, 0, 0))
al = np.array(Image.open(f"{out}/{kind}-{'stand' if stage else 'idle'}-00.png").convert("RGBA"))[..., 3] > 60
rows, cols = np.flatnonzero(al.any(axis=1)), np.flatnonzero(al.any(axis=0))
half = float(max(foot[0] - cols[0], cols[-1] - foot[0]))
json.dump(dict(foot=foot, heads=heads, half=round(half, 1), tall=round(float(foot[1] - rows[0]), 1), px=FL.PX), open(f"{out}/{kind}.0.json", "w"))
json.dump(poses, open(f"{out}/{kind}-poses.json", "w"))
print(kind, len(heads), "foot", foot, "head", heads["idle-00"], "half", half, "tall", foot[1] - rows[0])
