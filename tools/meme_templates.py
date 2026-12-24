"""Makes Critter Memes' free templates from pictures downloaded from Wikimedia Commons.

    python tools/meme_templates.py <folder of downloads> <list.json> [<folder of our critter scenes>]

list.json is [{"title", "lic", "page", "artist", "f": the file}] as Commons' API gave it. Only the pictures named in
PICKS are used, and only with a CC0 or public domain licence. Each is cut to a square, made small (SIDE) and saved as
.webp beside templates.json, with its source, artist and licence there and in NOTICE.txt. CLIPS are short pieces of
old films: a still like the others, and <id>-alive.webp that moves (needs ffmpeg). OWN are our critters acting out
meme ideas, from tools/critter_art/models/meme_compose.py (without that folder, those already there are kept)."""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageCms, ImageOps

OUT = Path(__file__).resolve().parents[1] / "src" / "sprigcast" / "store" / "assets" / "critter_memes" / "templates"
SIDE = 480
ARTISTS = {"sideeye": "Georges de La Tour", "clubs": "Francisco de Goya", "trainwreck": "Levy & fils"}  # (Commons' own field is empty for these)
FREE = re.compile(r"(CC0|Public domain|PD\b)", re.IGNORECASE)

CLIP_SIDE, CLIP_FPS = 320, 8

# No photos of living, identifiable people (NASA's astronauts too): captioning them could suggest they endorse it.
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

# id: (name, how the Commons title starts, start and length in seconds, x and y of the cut's middle, how much it keeps)
CLIPS: dict[str, tuple[str, str, float, float, float, float, float]] = {
}

# our own, first in the list: id: name
OWN = {"critter-back": "Looking Back", "critter-noyes": "No, Yes", "critter-yell": "Yelling At A Sloth",
       "critter-buttons": "Two Buttons", "critter-boat": "Calm In A Storm", "critter-mind": "Change My Mind"}


def clip(path: Path, start: float, length: float, x: float, y: float, keep: float, ident: str) -> None:
    """The clip as <ident>-alive.webp, and its middle frame as the still <ident>.webp."""
    with tempfile.TemporaryDirectory() as folder:
        side = f"min(iw,ih)*{keep}"
        cut = (f"crop={side}:{side}:clip(iw*{x}-{side}/2\\,0\\,iw-{side}):clip(ih*{y}-{side}/2\\,0\\,ih-{side}),"
               f"fps={CLIP_FPS},scale={SIDE}:{SIDE}:flags=lanczos,setsar=1")
        subprocess.run(["ffmpeg", "-v", "error", "-ss", str(start), "-t", str(length), "-i", str(path), "-vf", cut,
                        f"{folder}/%03d.png"], check=True)
        frames = [Image.open(p).convert("RGB") for p in sorted(Path(folder).glob("*.png"))]
        frames[len(frames) // 2].save(OUT / f"{ident}.webp", quality=74, method=6)
        small = [f.resize((CLIP_SIDE, CLIP_SIDE), Image.Resampling.LANCZOS) for f in frames]
        small[0].save(OUT / f"{ident}-alive.webp", save_all=True, append_images=small[1:], loop=0,
                      duration=1000 // CLIP_FPS, quality=38, method=6)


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


def main(folder: Path, listed: Path, scenes: Path | None = None) -> None:
    found = json.loads(listed.read_text("utf-8"))
    rows = []
    for ident, name in OWN.items():
        for file in (f"{ident}.webp", f"{ident}-alive.webp"):
            if scenes is not None and (scenes / file).is_file():
                (OUT / file).write_bytes((scenes / file).read_bytes())
        rows.append({"id": ident, "name": name, "file": f"{ident}.webp", "artist": "SlothBloom", "source": "SprigCast",
                     "licence": "SprigCast's own",
                     **({"moves": f"{ident}-alive.webp"} if (OUT / f"{ident}-alive.webp").is_file() else {})})
    for ident, (name, start, *where) in {**PICKS, **CLIPS}.items():
        row = next((r for r in found if r["title"].removeprefix("File:").startswith(start)), None)
        path = folder / Path(row["f"]).name if row else None
        if row is None or not path.is_file():
            print(f"missing: {ident}")
            continue
        if not FREE.match(row["lic"]):
            raise SystemExit(f"{ident}: {row['lic']} isn't free to ship")
        if ident in CLIPS:
            clip(path, *where, ident)
        else:
            square(path, *where).save(OUT / f"{ident}.webp", quality=74, method=6)
        rows.append({"id": ident, "name": name, "file": f"{ident}.webp", "artist": ARTISTS.get(ident) or row["artist"],
                     "source": row["page"], "licence": row["lic"],
                     **({"moves": f"{ident}-alive.webp"} if ident in CLIPS else {})})
    about = ("Free meme templates (user 2026-12-23): pictures with no text, CC0, public domain or our own. "
             "Made by tools/meme_templates.py.")
    (OUT / "templates.json").write_text(json.dumps({"about": about, "templates": rows}, indent=1, ensure_ascii=False)
                                        + "\n", "utf-8")
    lines = ["Critter Memes' free meme templates: our own critters, and CC0 or public domain pictures from Wikimedia",
             "Commons, cut and made smaller. No person shown in them, and no museum or agency, endorses SprigCast.", ""]
    lines += [f"{r['name']}: our own critters, made for SprigCast." for r in rows if r["id"] in OWN]
    lines += [f"{r['name']}: {r['artist'] or 'unknown'}. {r['licence']}. {r['source']}" for r in rows if r["id"] not in OWN]
    (OUT / "NOTICE.txt").write_text("\n".join(lines) + "\n", "utf-8")
    print(len(rows), "templates,", sum(p.stat().st_size for p in OUT.glob("*.webp")) // 1024, "KB")


if __name__ == "__main__":
    main(*(Path(a) for a in sys.argv[1:4]))
