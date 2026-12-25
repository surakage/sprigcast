"""lheads.py <frames dir> <kind> [stage <px>]: what the packers need beside the pictures of Larch's deer, pups and rose
family: <kind>.0.json (the ground point, the top of the head in every picture, half width, height, px) and
<kind>-poses.json (tilt and lift 0: the pictures already lie on the ground). It also copies the lying knockout picture
into ko 07-13 (the game makes the dust). With "stage <old tall>" it writes the Critter Catch json instead, with the px you give
(the packer shrinks the pictures by 110 / px; 183.3 for a render at PX=165 keeps the family about the old sizes)."""
import json, os, shutil, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
from PIL import Image

out, kind = sys.argv[1], sys.argv[2]
stage = len(sys.argv) > 3 and sys.argv[3] == "stage"
FAM = {"seedlet": "fawn", "saplimb": "fawn", "oakenhart": "fawn", "dandelet": "pup", "puffpaw": "pup", "galefluff": "pup", "inchrose": "rose", "cocoonrose": "rose", "monarose": "rose"}[kind]
if FAM == "rose":
    import rose as C
    import rose_film as FL
else:
    os.environ["QUAD"] = FAM
    if stage:
        os.environ["OWN"] = "1"
    import importlib
    C = importlib.import_module(FAM)
    import lq_film  # noqa: F401
    import quad_film as FL
PX = 165 if stage else 112
W, H = Image.open(f"{out}/{kind}-idle-00.png").size
m = C.build(kind, cache=os.path.dirname(os.path.abspath(__file__)) + f"/{kind}.npz")
AT, FRM = np.array([0, 0, 1.22]), np.array([0, -10, 2.35])
f = (AT - FRM) / np.linalg.norm(AT - FRM)
r = np.cross(f, [0, 0, 1.0]); r /= np.linalg.norm(r)
u = np.cross(r, f)
px = lambda p: (round(W / 2 + float((np.asarray(p, float) - AT) @ r) * PX, 1), round(H / 2 - float((np.asarray(p, float) - AT) @ u) * PX, 1))
im0 = Image.open(f"{out}/{kind}-idle-00.png")

if FAM == "rose":
    near = np.nonzero(np.abs(m.V[:, 0]) < .05)[0]
else:
    near = np.nonzero((np.abs(m.V[:, 0]) < .06) & (np.abs(m.V[:, 1] - m.HC[1]) < .06))[0]
crown = int(near[np.argmax(m.V[near, 2])])
foot = px((0, 0, 0))
al = np.array(im0.convert("RGBA"))[..., 3] > 60
rows, cols = np.flatnonzero(al.any(axis=1)), np.flatnonzero(al.any(axis=0))
half = float(max(foot[0] - cols[0], cols[-1] - foot[0]))
tall = float(foot[1] - rows[0])
if stage:
    spx = float(sys.argv[4])  # 110 / px is how much the packer shrinks the pictures
    json.dump(dict(foot=foot, half=round(half, 1), tall=round(tall, 1), px=spx), open(f"{out}/{kind}.0.json", "w"))
    print(kind, "stage foot", foot, "tall in game", round(tall * 110 / spx, 1))
    sys.exit()
N = {"idle": 26, "walk": 16, "run": 16, "jump": 16, "wave": 16, "dance": 32, "sleep": 12, "guard": 8, "punch": 10, "hit": 6, "dodge": 6, "ko": 14, "cheer": 16}
heads, poses = {}, {}
for a, n in N.items():
    poses[a] = []
    for i in range(n):
        j = min(i, 6) if a == "ko" else i
        if a == "ko" and i > 6 and not os.path.exists(f"{out}/{kind}-ko-{i:02d}.png"):
            shutil.copy(f"{out}/{kind}-ko-06.png", f"{out}/{kind}-ko-{i:02d}.png")
        V, _ = FL.shape(m, a, j)
        heads[f"{a}-{i:02d}"] = px(V[crown])
        poses[a].append(dict(tilt=0.0, lift=0.0))
json.dump(dict(foot=foot, heads=heads, half=round(half, 1), tall=round(tall, 1), px=PX), open(f"{out}/{kind}.0.json", "w"))
json.dump(poses, open(f"{out}/{kind}-poses.json", "w"))
print(kind, len(heads), "foot", foot, "idle head", heads["idle-00"], "half", half, "tall", tall)
