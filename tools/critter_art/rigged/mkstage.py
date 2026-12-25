"""mkstage.py <stage pictures dir> <kind> <render PX> <tall wanted in the game> <glimmer.json>: writes <kind>.0.json
(foot, half, px) and <kind>-glimmer.json beside a critter's Critter Catch pictures, for stage_pack.py. px is set so the
packed film stands <tall> pixels high (stage_pack draws 110 px a unit: tall = rendered height * 110 / px)."""
import json, shutil, sys
import numpy as np
from PIL import Image
d, kind, PX, tall, gl = sys.argv[1], sys.argv[2], float(sys.argv[3]), float(sys.argv[4]), sys.argv[5]
im = Image.open(f"{d}/{kind}-idle-00.png").convert("RGBA")
W, H = im.size
foot = [W / 2, round(H / 2 + 1.21182 * PX, 1)]
al = np.array(im)[..., 3] > 60
rows, cols = np.flatnonzero(al.any(axis=1)), np.flatnonzero(al.any(axis=0))
half = float(max(foot[0] - cols[0], cols[-1] - foot[0]))
px = round((foot[1] - rows[0]) * 110 / tall, 1)
json.dump(dict(foot=foot, half=half, px=px), open(f"{d}/{kind}.0.json", "w"))
shutil.copy(gl, f"{d}/{kind}-glimmer.json")
print(kind, "foot", foot, "half", half, "rendered tall", foot[1] - rows[0], "px", px)
