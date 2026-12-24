"""Cut mounts, printed names and signatures off the portraits, from the original scans:
python tidy_people.py <pack folder> <slugs...>   (finds each scan through found.json in the sibling folders)"""
import json, pathlib, sys
import numpy as np
from PIL import Image, ImageOps
pack = pathlib.Path(sys.argv[1]); only = set(sys.argv[2:])
rows = json.load(open(pack.with_suffix(".json")))
src = {}
for fj in pack.parent.parent.glob("*/found.json"):
    for slug, v in json.load(open(fj)).items():
        for n, r in enumerate(v.get("files", [])):
            src[(slug, r["page"])] = fj.parent / slug / f"{n}.jpg"


def run(act, least):
    """Longest stretch where act is over `least`, bridging gaps of up to 1.5% of the length."""
    on = act > least; gap = max(2, len(on) // 66); best = (0, len(on)); a = None; last = -10 ** 6; top = 0
    for i, v in enumerate(on):
        if v:
            if a is None or i - last > gap:
                a = i
            last = i
            if last - a > top:
                top, best = last - a, (a, last + 1)
    return best


def body(im):
    """The picture inside its mount: rows and columns mostly unlike the paper round them."""
    for _ in range(2):
        was = im.size
        g = np.asarray(im.convert("L")).astype(np.int16)
        h, w = g.shape
        paper = np.median(np.concatenate([g[:, 2:8].ravel(), g[:, -8:-2].ravel(), g[2:8].ravel(), g[-8:-2].ravel()]))
        diff = np.abs(g - paper) > 34
        y0, y1 = run(diff.mean(1), .3); x0, x1 = run(diff[y0:y1].mean(0), .3)
        y0, y1 = run(diff[:, x0:x1].mean(1), .3)
        if (x1 - x0) < w * .3 or (y1 - y0) < h * .3 or ((x1 - x0) > w * .97 and (y1 - y0) > h * .97):
            break
        im = im.crop((x0, y0, x1, y1))
        if im.width * im.height > was[0] * was[1] * .75:
            break
    return im


done = 0
for r in rows:
    slug = r["file"][:-5]; p = src.get((slug, r["page"]))
    if slug not in only:
        continue
    if not p or not p.exists():
        print("no scan", slug); continue
    full = ImageOps.exif_transpose(Image.open(p)).convert("RGB"); im = body(full)
    if im.size != full.size: done += 1
    im.thumbnail((912, 600), Image.LANCZOS); im.save(pack / r["file"], "WEBP", quality=82, method=6)
print(done, "cut of", len(rows), sum((pack / x["file"]).stat().st_size for x in rows) // 1024, "KB")
