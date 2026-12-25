"""cstage.py <stage frames dir> <kind>: writes <kind>.0.json for stage_pack.py (foot point, half width, and a px chosen so
the packed critter stands as tall in Critter Catch as the one it replaces)."""
import json, sys
import numpy as np
from PIL import Image
d, k = sys.argv[1:3]
PX = 165
old = json.load(open("/home/user/sprigcast/src/sprigcast/store/assets/critters/stage/stage.json"))[k]["tall"] if len(sys.argv) < 4 else float(sys.argv[3])
a = np.asarray(Image.open(f"{d}/{k}-stand-00.png"))[..., 3] > 48
ys, xs = np.nonzero(a)
foot = (258.0 * PX / 112, 325.8 * PX / 112)
tall = foot[1] - ys.min()
half = float(max(foot[0] - xs.min(), xs.max() - foot[0]))
px = 110 * tall / old
json.dump({"foot": [round(foot[0], 1), round(foot[1], 1)], "half": round(half, 1), "px": round(px, 2)}, open(f"{d}/{k}.0.json", "w"))
print(k, "tall", tall, "old", old, "px", round(px, 1))
