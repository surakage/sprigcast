"""Pack Picture Peek's art for the app: python pack_assets.py <render folder> <packs folder> <assets/picture_peek>
The frame scene (back.png, tiles.png from peek_scene.py) and each picture pack, shrunk to what the card shows."""
import json, pathlib, sys
from PIL import Image

render, packs, out = (pathlib.Path(a) for a in sys.argv[1:4])
out.mkdir(parents=True, exist_ok=True)
Image.open(render / "back.png").convert("RGB").save(out / "frame.webp", "WEBP", quality=84, method=6)
Image.open(render / "tiles.png").convert("RGBA").save(out / "tiles.webp", "WEBP", quality=84, method=6)
credits = []
for name in ("animals", "plants", "people"):
    rows = sorted(json.load(open(packs / f"{name}.json")), key=lambda r: r["file"])
    (out / name).mkdir(exist_ok=True)
    listed = []
    for r in rows:
        im = Image.open(packs / name / r["file"]).convert("RGB")
        im.thumbnail((720, 474), Image.LANCZOS)
        im.save(out / name / r["file"], "WEBP", quality=74, method=6)
        listed.append([r["file"][:-5], r["answer"]])
        if r.get("licence") == "cc-by":
            credits.append((name, r["answer"].split("(")[0].strip(), r["name"], r["observation"]))
    (out / f"{name}.json").write_text(json.dumps(listed, ensure_ascii=False, separators=(",", ":")), "utf-8")
    print(name, len(rows), sum(f.stat().st_size for f in (out / name).iterdir()) // 1024, "KB")
json.dump(credits, open(packs / "credits.json", "w"), ensure_ascii=False, indent=1)
print(len(credits), "credits", [(f.name, f.stat().st_size // 1024) for f in out.glob("*.webp")])
