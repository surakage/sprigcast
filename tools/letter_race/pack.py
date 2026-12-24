"""Packs render.py's pictures into store/assets/letter_race as small WebP files.

    python tools/letter_race/pack.py <folder with board.png, slip-paper.png, slip-brass.png and letters/A.png ...>

The medallions are cut to 300 px with the square edge of their shadow faded out, the slips to 392 x 64.
"""

from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image, ImageChops

OUT = Path(__file__).resolve().parents[2] / "src" / "sprigcast" / "store" / "assets" / "letter_race"


def main(folder: str) -> None:
    src = Path(folder)
    (OUT / "letters").mkdir(parents=True, exist_ok=True)
    Image.open(src / "board.png").convert("RGBA").save(OUT / "board.webp", quality=88, method=6)
    for name in ("slip-paper", "slip-brass"):
        Image.open(src / f"{name}.png").convert("RGBA").resize((392, 64), Image.LANCZOS).save(
            OUT / f"{name}.webp", quality=90, method=6)
    for path in sorted((src / "letters").glob("?.png")):
        coin = Image.open(path).convert("RGBA")
        n = coin.width
        fade = Image.radial_gradient("L").resize((n, n)).point(
            lambda v: 255 if v < 150 else max(0, int(255 * (178 - v) / 28)))
        coin.putalpha(ImageChops.multiply(coin.getchannel("A"), fade))
        coin.resize((300, 300), Image.LANCZOS).save(OUT / "letters" / f"{path.stem}.webp", quality=88, method=6)
    total = sum(p.stat().st_size for p in OUT.rglob("*.webp"))
    print(f"{len(list(OUT.rglob('*.webp')))} pictures, {total // 1024} KB")


if __name__ == "__main__":
    main(sys.argv[1])
