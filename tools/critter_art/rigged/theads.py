"""theads.py <frames dir> <kind> <film module> [stage]: what the packer needs beside one of Tamarind's critters' pictures.
<kind>.0.json: the ground point (the world's ground under the critter, so a flyer keeps its gap), the top of the head
in every picture, half width, height and PX. <kind>-poses.json: each picture's tilt and lift (all 0: the pictures
already sit where they belong). Works for any film module with shape(m, action, i) and a rig module with build().
With "stage" as the fourth word it does Critter Catch's pictures (spawn, call, ..., stand) instead. Run with the PX
the pictures were rendered at (PX=112 Chat Walkers, PX=165 Critter Catch)."""
import importlib, json, os, sys
sys.path.insert(0, "/tmp/tk")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
from PIL import Image
import brick_film as BF

out, kind, film = sys.argv[1], sys.argv[2], sys.argv[3]
stage = len(sys.argv) > 4 and sys.argv[4] == "stage"
RIG = {"tquad_film": "tquad", "tbird_film": "tbird", "tweed_film": "tweed", "tfloat_film": "tfloat", "tsnake_film": "tsnake"}[film]
if stage:
    os.environ["STAGE"] = "1"
    os.environ.setdefault("POSES", "/tmp/tk/stage_poses.json")
FL = importlib.import_module(film)
C = importlib.import_module(RIG)
m = C.build(kind, cache=f"/tmp/tk/{kind}.npz")
if stage:  # the films read the game's list in main(); set the same switch here
    data = json.load(open(os.environ["POSES"]))
    for holder in (getattr(FL, "_f", None), getattr(FL, "F", None), FL):
        if holder is not None and hasattr(holder, "STAGE") and not isinstance(holder.STAGE, bool):
            holder.STAGE = data
    counts = dict(idle=26, spawn=17, call=9, alarm=8, flail=8, burst=17, look=15, run=16, stand=72)
else:
    counts = dict(BF.N)
AT, FRM = np.array([0, 0, 1.22]), np.array([0, -10, 2.35])
f = (AT - FRM) / np.linalg.norm(AT - FRM)
r = np.cross(f, [0, 0, 1.0]); r /= np.linalg.norm(r)
u = np.cross(r, f)
px = lambda p: (round(BF.W / 2 + float((np.asarray(p, float) - AT) @ r) * BF.PX, 1), round(BF.H / 2 - float((np.asarray(p, float) - AT) @ u) * BF.PX, 1))
near = np.nonzero(np.abs(m.V[:, 0]) < .07)[0]
crown = int(near[np.argmax(m.V[near, 2])])
heads, poses = {}, {}
for a, n in counts.items():
    poses[a] = []
    for i in range(n):
        j = min(i, 6) if a == "ko" else i  # ko 07 on are the lying picture again (the game makes the dust)
        V, _ = FL.shape(m, a, j)
        heads[f"{a}-{i:02d}"] = px(V[crown])
        poses[a].append(dict(tilt=0.0, lift=0.0))
foot = px((0, 0, 0))
al = np.array(Image.open(f"{out}/{kind}-{'stand' if stage else 'idle'}-00.png").convert("RGBA"))[..., 3] > 60
assert al.shape == (BF.H, BF.W), (al.shape, BF.H, BF.W, "run with the PX of the pictures")
rows, cols = np.flatnonzero(al.any(axis=1)), np.flatnonzero(al.any(axis=0))
half = float(max(foot[0] - cols[0], cols[-1] - foot[0]))
json.dump(dict(foot=foot, heads=heads, half=round(half, 1), tall=round(float(foot[1] - rows[0]), 1), px=BF.PX), open(f"{out}/{kind}.0.json", "w"))
json.dump(poses, open(f"{out}/{kind}-poses.json", "w"))
print(kind, len(heads), "foot", foot, "idle head", heads.get("idle-00"), "half", half, "tall", foot[1] - rows[0])
