"""Pack render.py's pictures for the plugin: the petal, bud and leaf are stretched so their lightest parts are
near white (the plugin multiplies them by the look's colours), everything is sized for a sharp 1080p card and saved
as webp into src/sprigcast/store/assets/word_bloom/.

    python tools/word_bloom_art/pack.py RENDER_FOLDER
"""
import sys
from pathlib import Path

import numpy as np
from PIL import Image

OUT = Path(__file__).resolve().parents[2] / "src" / "sprigcast" / "store" / "assets" / "word_bloom"
WIDTHS = {"petal": 448, "bud": 448, "leaf": 448, "core": 400, "tile": 160, "tile-gold": 160}
TINTED = ("petal", "bud", "leaf")

for name, width in WIDTHS.items():
    image = Image.open(Path(sys.argv[-1]) / f"{name}.png").convert("RGBA")
    if name in TINTED:
        a = np.asarray(image).astype(np.float32) / 255
        grey = a[..., :3].mean(axis=2)
        top = np.percentile(grey[a[..., 3] > .9], 99.5)
        light = np.clip(grey / top, 0, 1) ** 0.8  # lifted: the look's colour multiplies it, so it mustn't start dull
        a[..., :3] = light[..., None]
        image = Image.fromarray((a * 255 + .5).astype(np.uint8), "RGBA")
    image = image.resize((width, round(image.height * width / image.width)), Image.LANCZOS)
    image.save(OUT / f"{name}.webp", quality=90, method=6)
    print(name, image.size, (OUT / f"{name}.webp").stat().st_size)
