"""Makes Critter Memes' free templates from pictures downloaded from Wikimedia Commons.

    python tools/meme_templates.py <folder of downloads> <list.json>
    python tools/meme_templates.py --own <folder of our critter scenes>

list.json is [{"title", "lic", "page", "artist", "f": the file}] as Commons' API gave it. Only the pictures named in
PICKS are used, and only with a CC0 or public domain licence. Each is cut to a square, made small (SIDE) and saved as
.webp beside templates.json, with its source, artist and licence there and in NOTICE.txt."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from PIL import Image, ImageCms, ImageOps

OUT = Path(__file__).resolve().parents[1] / "src" / "sprigcast" / "store" / "assets" / "critter_memes" / "templates"
SIDE = 480
ARTISTS = {"sideeye": "Georges de La Tour", "clubs": "Francisco de Goya", "trainwreck": "Levy & fils"}  # (Commons' own field is empty for these)
FREE = re.compile(r"(CC0|Public domain|PD\b)", re.IGNORECASE)

# No photos of real, identifiable people (NASA's astronauts too): captioning them could suggest they endorse it.
# id: (name, how the Commons title starts, x and y of the cut's middle 0-1, how much of the short side it keeps)
PICKS: dict[str, tuple[str, str, float, float, float]] = {
    "poker": ("Poker Dogs", "A Friend in Need", 0.5, 0.5, 0.94),
    "scream": ("The Scream", "Edvard Munch", 0.5, 0.75, 0.98),
    "desperate": ("Panicking Man", "Gustave Courbet", 0.5, 0.5, 1.0),
    "pointing": ("Pointing Man", "Ducreux1", 0.5, 0.2, 0.9),
    "yawning": ("Yawning Man", "Joseph Ducreux", 0.5, 0.25, 0.95),
    "monalisa": ("Mona Lisa", "Mona Lisa", 0.5, 0.15, 0.9),
    "gothic": ("Unimpressed Couple", "Grant Wood", 0.5, 0.35, 1.0),
    "smirk": ("Smirking Cavalier", "Cavalier soldier", 0.45, 0.1, 0.85),
    "sideeye": ("Side Eye", "Georges de La Tour", 0.5, 0.35, 0.72),
    "medusa": ("Yelling Head", "Medusa by", 0.5, 0.5, 0.66),
    "ouch": ("Ouch", "Michelangelo Caravaggio", 0.5, 0.1, 1.0),
    "almost": ("Almost Touching", "Michelangelo - Creation", 0.42, 0.42, 0.72),
    "clubs": ("Club Fight", "Francisco de Goya", 0.35, 0.5, 1.0),
    "clifftop": ("Man On A Cliff", "Caspar David", 0.5, 0.6, 1.0),
    "trainwreck": ("Train Wreck", "Train wreck at Montparnasse", 0.5, 0.62, 1.0),
    "pearl": ("Pearl Earring", "1665 Girl with a Pearl", 0.5, 0.36, 0.85),
    "unamused": ("Unamused Lady", "Quentin Matsys", 0.5, 0.3, 0.85),
    "wave": ("The Great Wave", "Tsunami by hokusai", 0.4, 0.5, 1.0),
    "sorrow": ("Head In Hands", "Vincent Willem van Gogh 002", 0.5, 0.35, 0.95),
}


def square(path: Path, x: float, y: float, keep: float) -> Image.Image:
    image = Image.open(path)
    profile = image.info.get("icc_profile")
    image = ImageOps.exif_transpose(image).convert("RGB")
    if profile:
        import io

        image = ImageCms.profileToProfile(image, ImageCms.ImageCmsProfile(io.BytesIO(profile)),
                                          ImageCms.createProfile("sRGB"))
    side = int(min(image.size) * keep)
    left = int(min(max(image.width * x - side / 2, 0), image.width - side))
    top = int(min(max(image.height * y - side / 2, 0), image.height - side))
    return image.crop((left, top, left + side, top + side)).resize((SIDE, SIDE), Image.Resampling.LANCZOS)


# Our own critters acting out meme ideas (user 2026-12-23 "critter versions but they have to look proper"; staged on
# the rebuilt critters by tools/critter_art/rigged/meme_scenes.py). Shown first. id: name
OWN = {"critter-back": "Looking Back", "critter-noyes": "No, Yes", "critter-yell": "Yelling At A Sloth",
       "critter-buttons": "Two Buttons", "critter-boat": "Calm In A Storm", "critter-mind": "Change My Mind"}


def _ours() -> list[dict[str, str]]:
    return [{"id": ident, "name": name, "file": f"{ident}.webp", "artist": "SlothBloom", "source": "SprigCast",
             "licence": "SprigCast's own"} for ident, name in OWN.items() if (OUT / f"{ident}.webp").is_file()]


def _write(rows: list[dict[str, str]]) -> None:
    rows = _ours() + [r for r in rows if r["id"] not in OWN]
    about = ("Free meme templates (user 2026-12-23): pictures with no text; our own critters, and CC0 or public domain "
             "pictures. Made by tools/meme_templates.py.")
    (OUT / "templates.json").write_text(json.dumps({"about": about, "templates": rows}, indent=1, ensure_ascii=False)
                                        + "\n", "utf-8")
    lines = ["Critter Memes' free meme templates: our own critters, and CC0 or public domain pictures from Wikimedia",
             "Commons, cut and made smaller. No person shown in them, and no museum or agency, endorses SprigCast.", ""]
    lines += [f"{r['name']}: our own critters, made for SprigCast." for r in rows if r["id"] in OWN]
    lines += [f"{r['name']}: {r['artist'] or 'unknown'}. {r['licence']}. {r['source']}" for r in rows if r["id"] not in OWN]
    (OUT / "NOTICE.txt").write_text("\n".join(lines) + "\n", "utf-8")
    print(len(rows), "templates,", sum(p.stat().st_size for p in OUT.glob("*.webp")) // 1024, "KB")


def own(scenes: Path) -> None:
    """Our critter scenes (<id>.png in `scenes`) made small and listed first; the other templates stay as they are."""
    for ident in OWN:
        if (scenes / f"{ident}.png").is_file():
            picture = Image.open(scenes / f"{ident}.png").convert("RGB").resize((SIDE, SIDE), Image.Resampling.LANCZOS)
            picture.save(OUT / f"{ident}.webp", quality=74, method=6)
    _write(json.loads((OUT / "templates.json").read_text("utf-8"))["templates"])


def main(folder: Path, listed: Path) -> None:
    found = json.loads(listed.read_text("utf-8"))
    rows = []
    for ident, (name, start, x, y, keep) in PICKS.items():
        row = next((r for r in found if r["title"].removeprefix("File:").startswith(start)), None)
        path = folder / Path(row["f"]).name if row else None
        if row is None or not path.is_file():
            print(f"missing: {ident}")
            continue
        if not FREE.match(row["lic"]):
            raise SystemExit(f"{ident}: {row['lic']} isn't free to ship")
        square(path, x, y, keep).save(OUT / f"{ident}.webp", quality=74, method=6)
        rows.append({"id": ident, "name": name, "file": f"{ident}.webp", "artist": ARTISTS.get(ident) or row["artist"],
                     "source": row["page"], "licence": row["lic"]})
    _write(rows)


if __name__ == "__main__":
    if sys.argv[1] == "--own":
        own(Path(sys.argv[2]))
    else:
        main(Path(sys.argv[1]), Path(sys.argv[2]))
