#!/bin/bash
# cfishout.sh <kind>...: a finished fishing set checked for edges, flipped (a copy), saved as webp for Mallow
cd /tmp/ck
for K in "$@"; do
  [ $(ls FISH/$K | grep -c png) = 30 ] || { echo "$K: not 30"; continue; }
  mkdir -p FISHOUT/$K && cp FISH/$K/* FISHOUT/$K/
  /tmp/b3venv/bin/python fish_flip.py FISHOUT/$K $K
  /tmp/b3venv/bin/python - $K <<'P'
import glob, json, sys, os
import numpy as np
from PIL import Image
k = sys.argv[1]; d = f"/tmp/ck/FISHOUT/{k}"; out = f"/mnt/project-files/camellia/fishing/{k}"
os.makedirs(out, exist_ok=True)
bad = []
for f in sorted(glob.glob(f"{d}/{k}-*.png")):
    im = Image.open(f).convert("RGBA"); a = np.asarray(im)[..., 3]
    if max(a[0].max(), a[-1].max(), a[:, 0].max(), a[:, -1].max()) > 8: bad.append(os.path.basename(f))
    im.save(f"{out}/{os.path.basename(f)[:-4]}.webp", lossless=False, quality=90, method=4)
J = json.load(open(f"{d}/{k}-fishing.json")); json.dump(J, open(f"{out}/{k}-fishing.json", "w"))
print(k, "grip>foot", J["grip"][0] > J["foot"][0] if not isinstance(J["grip"], dict) else J["grip"], "edge hits", bad)
P
done
