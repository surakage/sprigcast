"""floorcheck.py <frames dir> <name>: the floor test for a flyer: in knockout pictures 4 and up and sleep pictures 2
and up its lowest opaque row must sit on the picture's ground row (the foot point)."""
import glob, sys
import numpy as np
from PIL import Image
d, n = sys.argv[1], sys.argv[2]
bad = 0
for f in sorted(glob.glob(f"{d}/{n}-ko-*.png") + glob.glob(f"{d}/{n}-sleep-*.png")):
    mv, i = f[:-4].split("-")[-2:]
    a = np.array(Image.open(f))[..., 3]
    H, W = a.shape
    foot = H / 2 + 1.212 * (W / 4.6)
    low = int(np.flatnonzero(a.max(axis=1) > 60)[-1])
    need = int(i) >= (4 if mv == "ko" else 2)
    off = (foot - low) / (W / 4.6)
    if need and abs(off) > .05:
        bad += 1
    print(f"{mv}-{i}: lowest row {low}, ground row {foot:.0f}, {off:+.3f} units above" + ("  <-- NOT ON THE FLOOR" if need and abs(off) > .05 else ""))
print("off the floor:", bad)
