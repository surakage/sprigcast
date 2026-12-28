"""Saves the trouble pictures (trouble.py) as webp, whole: the web keeps its corner, a splat its middle."""
import os
import sys

from PIL import Image

src, out = sys.argv[1], sys.argv[2]
NAMES = {"bell": "doorbell", "duck": "squeak", "record": "scratch"}  # the model's name -> the special's id
os.makedirs(out, exist_ok=True)
for f in sorted(os.listdir(src)):
    if not f.endswith(".png") or f[:-4] in ("tarsheet", "inkgroup"):
        continue
    im = Image.open(os.path.join(src, f)).convert("RGBA")
    name = NAMES.get(f[:-4], f[:-4])
    im.save(os.path.join(out, name + ".webp"), "WEBP", quality=88, method=6)
    print(name, im.size, os.path.getsize(os.path.join(out, name + ".webp")))
