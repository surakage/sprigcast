"""stagejson.py <stage frames dir> <name> [px]: <name>.0.json for stage_pack.py from pictures rendered at PX=165 with the
usual camera: the ground point, half width and height from the first idle picture, and the px the packer shrinks by
(110 / px; default 183.3, about the old sizes)."""
import json, sys
import numpy as np
from PIL import Image
d, name = sys.argv[1], sys.argv[2]
spx = float(sys.argv[3]) if len(sys.argv) > 3 else 183.3
PX = 165
im = Image.open(f"{d}/{name}-idle-00.png").convert("RGBA")
W, H = im.size
AT, FRM = np.array([0, 0, 1.22]), np.array([0, -10, 2.35])
f = (AT - FRM) / np.linalg.norm(AT - FRM)
r = np.cross(f, [0, 0, 1.0]); r /= np.linalg.norm(r)
u = np.cross(r, f)
foot = (round(W / 2, 1), round(H / 2 - float((np.zeros(3) - AT) @ u) * PX, 1))
al = np.array(im)[..., 3] > 60
rows, cols = np.flatnonzero(al.any(axis=1)), np.flatnonzero(al.any(axis=0))
half = float(max(foot[0] - cols[0], cols[-1] - foot[0]))
tall = float(foot[1] - rows[0])
json.dump(dict(foot=foot, half=round(half, 1), tall=round(tall, 1), px=spx), open(f"{d}/{name}.0.json", "w"))
print(name, im.size, "foot", foot, "lowest row", rows[-1], "tall in game", round(tall * 110 / spx, 1), "half", round(half * 110 / spx, 1))
