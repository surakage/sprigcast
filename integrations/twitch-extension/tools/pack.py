"""Packs the SprigCast extension's front end for Twitch: the pages, and every Village Critter picture shrunk to 96 px.

    python integrations/twitch-extension/tools/pack.py        ->  integrations/twitch-extension/dist/sprigcast-extension.zip

Upload the zip on dev.twitch.tv (Files → Upload Version Assets). The zip holds only what the extension uses.
"""

import io
import json
import sys
import zipfile
from pathlib import Path

from PIL import Image

HERE = Path(__file__).resolve().parent.parent
ROOT = HERE.parent.parent
CRITTERS = ROOT / "src" / "sprigcast" / "store" / "assets" / "critters"
SIDE = 96


def pack(out: Path) -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    rows = json.loads((CRITTERS / "village.json").read_text("utf-8"))
    village = [{"num": int(r[0]), "name": str(r[1]), "rarity": str(r[2])} for r in rows]
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name in ("panel.html", "video_overlay.html", "config.html", "app.js", "config.js", "style.css"):
            z.write(HERE / "frontend" / name, name)
        z.writestr("village.json", json.dumps(village, separators=(",", ":")))
        z.write(ROOT / "src" / "sprigcast" / "data" / "fonts" / "Nunito.ttf", "fonts/Nunito.ttf")  # SprigCast's font
        z.write(ROOT / "src" / "sprigcast" / "data" / "fonts" / "Nunito-OFL.txt", "fonts/Nunito-OFL.txt")
        for critter in village:
            for suffix in ("", "-glimmer"):
                source = CRITTERS / f"{critter['name'].lower()}{suffix}.webp"
                if not source.exists():
                    continue
                with Image.open(source) as image:
                    image = image.convert("RGBA")
                    box = image.getbbox()
                    if box:
                        image = image.crop(box)
                    image.thumbnail((SIDE, SIDE), Image.Resampling.LANCZOS)
                    data = io.BytesIO()
                    image.save(data, "WEBP", quality=85, method=6)
                z.writestr(f"critters/{source.name}", data.getvalue())
    return out


if __name__ == "__main__":
    done = pack(Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "dist" / "sprigcast-extension.zip")
    print(f"{done} ({done.stat().st_size // 1024} KB)")
