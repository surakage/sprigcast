"""frog_heads.py <frames dir> <kind> [stage <tall>]: what the packer needs beside Glowpole's, Lumipad's or Lanterntoad's
pictures. <kind>.0.json: the ground point, the top of the head in every picture, half width, height and PX.
<kind>-poses.json: each picture's tilt and lift (pack_rigged.py reads them with POSES=<that file>; the pictures
already sit or lie on the ground, so all are 0). With "stage <tall>" it writes Critter Catch's (stage_pack.py), with
PX set so the critter stands <tall> pixels high in the game's film, as its old one did."""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
from PIL import Image

out, kind = sys.argv[1], sys.argv[2]
stage = len(sys.argv) > 3 and sys.argv[3] == "stage"
if stage:
    os.environ["PX"], os.environ["STAGE"] = "220", "1"
import frogfilm as FF
here = os.path.dirname(os.path.abspath(__file__))
if kind == "glowpole":
    import tadpole as R, tadfilm as TF
    m = R.build(cache=f"{here}/glowpole.npz")
    shape = lambda a, i: TF.pose_frame(m, a, i)[0]
else:
    import frog as R
    m = R.build(kind, cache=f"{here}/{kind}.npz")
    shape = lambda a, i: FF.pose_frame(m, a, i)[0]
AT, FRM = np.array([0, 0, 1.22]), np.array([0, -10, 2.35])
f = (AT - FRM) / np.linalg.norm(AT - FRM)
r = np.cross(f, [0, 0, 1.0]); r /= np.linalg.norm(r)
u = np.cross(r, f)
px = lambda p: (round(FF.W / 2 + float((np.asarray(p, float) - AT) @ r) * FF.PX, 1), round(FF.H / 2 - float((np.asarray(p, float) - AT) @ u) * FF.PX, 1))
mid = np.nonzero((np.abs(m.V[:, 0]) < .05) & (m.V[:, 2] < m.tall + .02))[0]  # (not a firefly)
crown = int(mid[np.argmax(m.V[mid, 2])])  # the top of its head, between the eyes
foot = px((0, 0, 0))
al = np.array(Image.open(f"{out}/{kind}-idle-00.png").convert("RGBA"))[..., 3] > 60
rows, cols = np.flatnonzero(al.any(axis=1)), np.flatnonzero(al.any(axis=0))
half = float(max(foot[0] - cols[0], cols[-1] - foot[0]))
tall = float(foot[1] - rows[0])
if stage:
    said = 110 * tall / float(sys.argv[4])
    json.dump(dict(foot=foot, half=round(half, 1), tall=round(tall, 1), px=round(said, 1)), open(f"{out}/{kind}.0.json", "w"))
    print(kind, "stage foot", foot, "half", half, "tall", tall, "px", round(said, 1))
    sys.exit()
spots, poses = {}, {}
for a, n in FF.N.items():
    poses[a] = []
    for i in range(n):
        j = min(i, 6) if a == "ko" else i  # ko 07 on are the lying picture again (the game makes the dust)
        spots[f"{a}-{i:02d}"] = px(shape(a, j)[crown])
        poses[a].append(dict(tilt=0.0, lift=0.0))
json.dump(dict(foot=foot, heads=spots, half=round(half, 1), tall=round(tall, 1), px=FF.PX), open(f"{out}/{kind}.0.json", "w"))
json.dump(poses, open(f"{out}/{kind}-poses.json", "w"))
print(kind, len(spots), "foot", foot, "idle head", spots["idle-00"], "half", half, "tall", tall, "low row", rows[-1])
