"""Build a Picture Peek pack from picked iNaturalist candidates.
    python build_pack.py <candidates folder> <pack folder> "<slug:n slug:n ...>"
Adds 912x600 WebP pictures to <pack folder>/ and rows to <pack folder>.json (kept if already there)."""
import io, json, pathlib, sys, time, urllib.request
from PIL import Image, ImageOps
cand, pack, picks = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2]), dict(p.split(":") for p in sys.argv[3].split())
found = json.load(open(cand / "found.json"))
pack.mkdir(parents=True, exist_ok=True)
jf = pack.with_suffix(".json")
rows = json.load(open(jf)) if jf.exists() else []
have = {r["file"] for r in rows}
for slug, n in picks.items():
    r = found[slug]["photos"][int(n)]
    f = pack / f"{slug}.webp"
    if f.name in have:  # a better picture takes the old one's place
        rows = [x for x in rows if x["file"] != f.name]
    data = urllib.request.urlopen(urllib.request.Request(r["url"], headers={"User-Agent": "picture-pack-fetch/1.0"}), timeout=60).read()
    im = ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert("RGB")
    ImageOps.fit(im, (912, 600), Image.LANCZOS).save(f, "WEBP", quality=80, method=6)
    time.sleep(.3)
    rows.append({"file": f.name, "answer": found[slug]["answer"], "species": found[slug]["species"], "observation": r["observation"],
                 "photo": r["photo"], "by": r["by"], "attribution": r["attribution"],
                 "licence": r.get("licence") or "cc0", "name": r.get("name") or ""})
json.dump(rows, open(jf, "w"), indent=1)
for x in rows:
    x.setdefault("licence", "cc0"); x.setdefault("name", "")
json.dump(rows, open(jf, "w"), indent=1)
bad = [x["file"] for x in rows if x["licence"] not in ("cc0", "cc-by")]
print("credit needed:", sum(x["licence"] == "cc-by" for x in rows))
print(len(rows), "pictures", sum((pack / r["file"]).stat().st_size for r in rows) // 1024, "KB", "not CC0:", bad)
