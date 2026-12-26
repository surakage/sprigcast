"""The rendered battle fields (battle_scenes.py) into the small webp pictures the app ships."""
import sys
from pathlib import Path

from PIL import Image

OUT = Path(__file__).resolve().parents[2] / "src" / "sprigcast" / "store" / "assets" / "battle_fields"
OUT.mkdir(parents=True, exist_ok=True)
for png in sorted(Path(sys.argv[1]).glob("*-*.png")):
    to = OUT / f"{png.stem}.webp"
    Image.open(png).convert("RGB").save(to, quality=78, method=6)
    print(to.name, to.stat().st_size)
