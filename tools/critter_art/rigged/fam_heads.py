"""fam_heads.py <kind> <frames dir> <film module> [stage <tall>]: what the packer needs beside the pictures of a critter
filmed on owlfilm.py's machinery (owlfilm, batfilm, ghostfilm, birdfilm). <kind>.0.json: the ground point (the world's,
not the critter's lowest pixel, so one that flies or floats keeps its height over its shadow), the top of the head in
every picture, half width, height and PX. <kind>-poses.json: each picture's tilt and lift, all 0 (pack_rigged.py reads
them with POSES=<that file>). With "stage <tall>" it writes Critter Catch's (stage_pack.py), with PX set so the critter
stands <tall> pixels high in the game's film, as its old one did. Run with the PX the pictures were rendered at."""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
from PIL import Image

kind, out, film = sys.argv[1], sys.argv[2], sys.argv[3]
stage = len(sys.argv) > 4 and sys.argv[4] == "stage"
if stage:
    os.environ.setdefault("PX", "165")
    os.environ["STAGE"] = "1"
__import__(film)
import owlfilm as FF
here = os.path.dirname(os.path.abspath(__file__))
m = FF.R.build(kind, cache=f"{here}/{kind}.npz")
shape = lambda a, i: FF.pose_frame(m, a, i)[0]
AT, FRM = np.array([0, 0, 1.22]), np.array([0, -10, 2.35])
f = (AT - FRM) / np.linalg.norm(AT - FRM)
r = np.cross(f, [0, 0, 1.0]); r /= np.linalg.norm(r)
u = np.cross(r, f)
px = lambda p: (round(FF.W / 2 + float((np.asarray(p, float) - AT) @ r) * FF.PX, 1), round(FF.H / 2 - float((np.asarray(p, float) - AT) @ u) * FF.PX, 1))
names = list(m.bones)
head = np.nonzero((np.abs(m.V[:, 0]) < .05) & (m.W.argmax(1) == names.index("head")))[0]
crown = int(head[np.argmax(m.V[head, 2])])  # the top of its head, on the middle line
foot = px((0, 0, 0))
al = np.array(Image.open(f"{out}/{kind}-idle-00.png").convert("RGBA"))[..., 3] > 60
rows, cols = np.flatnonzero(al.any(axis=1)), np.flatnonzero(al.any(axis=0))
half = float(max(foot[0] - cols[0], cols[-1] - foot[0]))
tall = float(foot[1] - rows[0])
if stage:
    said = 110 * tall / float(sys.argv[5])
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
