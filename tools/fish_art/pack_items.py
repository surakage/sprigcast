"""Make the renders small for the app.

    python pack_items.py items <render dir>      cropped to the thing, 400 px, see-through -> .../curios
    python pack_items.py ponds <render dir>      the full view, 1026 px -> .../ponds
"""

import sys
from pathlib import Path

from PIL import Image

STORE = Path(__file__).resolve().parents[2] / "src/sprigcast/store/assets/pond_cast"
what, folder = sys.argv[1], Path(sys.argv[2])
out = STORE / ("curios" if what == "items" else "ponds")
out.mkdir(exist_ok=True)
for path in sorted(folder.glob("[!_]*.png")):
    image = Image.open(path)
    if what == "items":
        image = image.convert("RGBA")
        image = image.crop(image.getchannel("A").point(lambda a: 255 if a > 6 else 0).getbbox())
        image.thumbnail((400, 400), Image.Resampling.LANCZOS)
        image.save(out / f"{path.stem}.webp", quality=84, method=6)
    else:
        image.convert("RGB").save(out / f"{path.stem}.webp", quality=80, method=6)
