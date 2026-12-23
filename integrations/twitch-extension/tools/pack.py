"""Packs the SprigCast extension's front end for Twitch: the pages, and every Village Critter at 96 px, as a still
picture and as a small moving one (looking about, a blink) that's only loaded when it's pointed at.

    python integrations/twitch-extension/tools/pack.py        ->  integrations/twitch-extension/dist/sprigcast-extension.zip

Upload the zip on dev.twitch.tv (Files → Upload Version Assets). The zip holds only what the extension uses. Run it with SprigCast's
own Python: the moving pictures come from Critter Catch's films (sprigcast.critter_stage).
"""

import io
import json
import sys
import zipfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent.parent
ROOT = HERE.parent.parent
CRITTERS = ROOT / "src" / "sprigcast" / "store" / "assets" / "critters"
SIDE = 96
# the film's idle pictures (critter_rig: 0 standing, 8-23 a look about, 24 a blink) and how long each stays, ms; the
# page breathes for it (style.css)
ALIVE = ((0, 900), (24, 140), (0, 700), (9, 160), (12, 500), (15, 160), (19, 500), (22, 160))
ALIVE_SIDE = 80


def alive(name: str, glimmer: bool) -> bytes:
    """A critter looking about and blinking, as an animated WebP; nothing when it has no film."""
    sys.path.insert(0, str(ROOT / "src"))
    from sprigcast import critter_models, critter_rig, critter_stage

    known = critter_stage.info(name)
    if known is None:
        return b""
    film = critter_models._read(critter_stage.FOLDER / f"{name}.webm", 0, dict(known["actions"])["idle"], *known["size"])
    film = film[[i for i, _ms in ALIVE]]
    if glimmer:
        film = critter_models.recoloured(film, critter_rig._palette(critter_rig.rig(name)))
    seen = film[..., 3].max(axis=0) > 6
    rows, cols = np.flatnonzero(seen.any(axis=1)), np.flatnonzero(seen.any(axis=0))
    film = film[:, rows[0]:rows[-1] + 1, cols[0]:cols[-1] + 1, [2, 1, 0, 3]]
    frames = []
    for picture in film:
        image = Image.fromarray(picture).convert("RGBa")
        image.thumbnail((ALIVE_SIDE, ALIVE_SIDE), Image.Resampling.LANCZOS)
        frames.append(image.convert("RGBA"))
    data = io.BytesIO()
    frames[0].save(data, "WEBP", save_all=True, append_images=frames[1:], duration=[ms for _i, ms in ALIVE], loop=0,
                   quality=50, method=6, minimize_size=True)
    return data.getvalue()


def pictures(critter: str) -> list[tuple[str, bytes]]:
    """A critter's files: standing and alive, in both its colours."""
    files = []
    for suffix in ("", "-glimmer"):
        source = CRITTERS / f"{critter}{suffix}.webp"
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
        files.append((source.name, data.getvalue()))
        moving = alive(critter, bool(suffix))
        if moving:
            files.append((f"{critter}{suffix}-alive.webp", moving))
    return files


def pack(out: Path) -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    rows = json.loads((CRITTERS / "village.json").read_text("utf-8"))
    village = [{"num": int(r[0]), "name": str(r[1]), "rarity": str(r[2])} for r in rows]
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name in ("panel.html", "video_overlay.html", "config.html", "app.js", "config.js", "style.css"):
            z.write(HERE / "frontend" / name, name)
        z.writestr("village.json", json.dumps(village, separators=(",", ":")))
        for font in ("Nunito-Regular.ttf", "Nunito-SemiBold.ttf", "Nunito-Bold.ttf", "Nunito-ExtraBold.ttf", "Nunito-Black.ttf",
                     "Nunito-OFL.txt"):  # SprigCast's font, in the weights style.css uses
            z.write(ROOT / "src" / "sprigcast" / "data" / "fonts" / font, f"fonts/{font}")
        with ProcessPoolExecutor() as pool:
            for files in pool.map(pictures, [critter["name"].lower() for critter in village]):
                for name, data in files:
                    z.writestr(f"critters/{name}", data)
    return out


if __name__ == "__main__":
    done = pack(Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "dist" / "sprigcast-extension.zip")
    print(f"{done} ({done.stat().st_size // 1024} KB)")
