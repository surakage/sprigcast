"""Build a portrait pack from picked candidates: python build_people.py <candidates> <pack folder> "<slug:n ...>"
Trims plain mount borders, fits inside 912x600, saves WebP and rows in <pack folder>.json."""
import json, pathlib, sys
from PIL import Image, ImageChops, ImageOps
cand, pack, picks = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2]), dict(p.rsplit(":", 1) for p in sys.argv[3].split())
found = json.load(open(cand / "found.json"))
pack.mkdir(parents=True, exist_ok=True)
jf = pack.with_suffix(".json")
rows = json.load(open(jf)) if jf.exists() else []


def trim(im):
    """Cut a plain border (black, white or paper) off, twice, for a mount inside a scan edge."""
    for _ in range(2):
        g = im.convert("L")
        edge = g.getpixel((3, g.height // 2))
        diff = ImageChops.difference(g, Image.new("L", g.size, edge)).point(lambda v: 255 if v > 38 else 0)
        box = diff.getbbox()
        if not box or (box[2] - box[0]) < im.width * .45 or (box[3] - box[1]) < im.height * .45:
            break
        im = im.crop(box)
    return im


for slug, n in picks.items():
    r = found[slug]["files"][int(n)]
    im = trim(ImageOps.exif_transpose(Image.open(cand / slug / f"{n}.jpg")).convert("RGB"))
    im.thumbnail((912, 600), Image.LANCZOS)
    f = pack / f"{slug}.webp"
    im.save(f, "WEBP", quality=82, method=6)
    rows = [x for x in rows if x["file"] != f.name]
    rows.append({"file": f.name, "answer": found[slug]["answer"], "source": r["source"], "page": r["page"], "title": r["title"],
                 "rights": r["rights"], "maker": r["maker"], "date": r["date"]})
json.dump(rows, open(jf, "w"), indent=1)
print(len(rows), "pictures", sum((pack / x["file"]).stat().st_size for x in rows) // 1024, "KB")
