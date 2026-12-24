"""Shrink the throwables' pictures for the app and save them as webp: the thing itself 384 px, its splats 512 px.

    python pack_throwables.py <pictures from throwables.py> <src/sprigcast/store/assets/acorn_toss>"""
import os
import sys

from PIL import Image

src, out = sys.argv[1], sys.argv[2]
for f in sorted(os.listdir(src)):
    if not f.endswith(".png"):
        continue
    side = 512 if "-splat-" in f else 384
    im = Image.open(os.path.join(src, f)).convert("RGBA").resize((side, side), Image.LANCZOS)
    to = os.path.join(out, f[:-4] + ".webp")
    im.save(to, "WEBP", quality=86, method=6)
    print(f, os.path.getsize(to))
