"""brick_heads.py <frames dir> <kind>: what the packer needs beside Brickling's or Chimnipede's pictures.
<kind>.0.json: the ground point, the top of the head in every picture (Chimnipede: the chimney's rim), half width,
height and PX. <kind>-poses.json: each picture's tilt and lift (pack_rigged.py reads them with POSES=<that file>)."""
import json, math, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
from PIL import Image
import brick as C
import brick_film as FL

out, kind = sys.argv[1], sys.argv[2]
m = C.build(kind, cache=os.path.join(os.path.dirname(os.path.abspath(__file__)), f"{kind}.npz"))
AT, FRM = np.array([0, 0, 1.22]), np.array([0, -10, 2.35])
f = (AT - FRM) / np.linalg.norm(AT - FRM)
r = np.cross(f, [0, 0, 1.0]); r /= np.linalg.norm(r)
u = np.cross(r, f)
px = lambda p: (round(FL.W / 2 + float((np.asarray(p, float) - AT) @ r) * FL.PX, 1), round(FL.H / 2 - float((np.asarray(p, float) - AT) @ u) * FL.PX, 1))
K = m.K
if K["chimney"]:
    spot = np.asarray(m.smoke0, float)
else:
    HR = K["head"]
    spot = np.array([0, -K["segs"][0][1] - HR[1] * .72, 2 * HR[2] + .012 + (.10 if K["long"] else 0)])
crown = int(np.argmin(np.linalg.norm(m.V - spot, axis=1)))
spots, poses = {}, {}
for a, n in FL.N.items():
    poses[a] = []
    for i in range(n):
        j = min(i, 6) if a == "ko" else i  # ko 07 on are the lying picture again (the game makes the dust)
        _, X = FL.move(m, a, j)
        V, _ = FL.shape(m, a, j)
        spots[f"{a}-{i:02d}"] = px(V[crown])
        poses[a].append(dict(tilt=0.0, lift=0.0))  # the pictures already stand or lie on the ground
foot = px((0, 0, 0))
al = np.array(Image.open(f"{out}/{kind}-idle-00.png").convert("RGBA"))[..., 3] > 60
rows, cols = np.flatnonzero(al.any(axis=1)), np.flatnonzero(al.any(axis=0))
half = float(max(foot[0] - cols[0], cols[-1] - foot[0]))
json.dump(dict(foot=foot, heads=spots, half=round(half, 1), tall=round(float(foot[1] - rows[0]), 1), px=FL.PX), open(f"{out}/{kind}.0.json", "w"))
json.dump(poses, open(f"{out}/{kind}-poses.json", "w"))
print(kind, len(spots), "foot", foot, "idle head", spots["idle-00"], "half", half, "tall", foot[1] - rows[0], "low row", rows[-1])
