"""stage_pack.py <pictures dir> [name ...]: Critter Catch's films. Each critter's larger pictures (render.py with
PX=110 POSES=stage_poses.json) become store/assets/critters/stage/<name>.webm, and its first picture becomes the still
<name>.webp and <name>-glimmer.webp everything else shows (chat, alerts, the Twitch extension). A Basket's pictures
(basket.py) become stage/basket-<kind>.webm. stage.json says which pictures are which. Run it with the app's Python
(the Glimmer colours are the app's); needs ffmpeg with SVT-AV1."""

import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[2] / "src")]

from pack import film, write_index  # noqa: E402

from sprigcast import critter_models, critter_rig  # noqa: E402

ASSETS = HERE.parents[2] / "src" / "sprigcast" / "store" / "assets" / "critters"
OUT = ASSETS / "stage"
MOVES = ("idle", "spawn", "call", "alarm", "flail", "burst", "look", "run", "stand")  # in the order they're wanted
OWN = ("stand",)  # only a rigged critter has these: its own long standing loop (critter_catch._stand)
BASKET = ("fall", "open", "hover", "shut", "land", "rock1", "rock2", "rock3", "caught", "sit", "struggle", "burst")
UNIT, BASKET_UNIT = 110, 84  # pixels for one unit of the models
QUALITY = 52  # about 90 KB a critter
STILL = 256  # a still picture's side


def pictures(folder: Path, name: str, moves: tuple, share: float) -> tuple[np.ndarray, list]:
    out, actions = [], []
    for move in moves:
        files = sorted(folder.glob(f"{name}-{move}-*.png"))
        if not files and move in OWN:
            continue
        if not files:
            raise SystemExit(f"{name}: no {move}")
        actions.append([move, len(files)])
        for file in files:
            art = Image.open(file).convert("RGBA")
            if share != 1:  # premultiplied, so no dark edge comes in
                art = art.convert("RGBa").resize((round(art.width * share), round(art.height * share)), Image.Resampling.LANCZOS).convert("RGBA")
            out.append(np.array(art))
    return np.stack(out), actions


def still(name: str, picture: np.ndarray) -> None:
    """Its picture standing, as large as fits a square, in both its colours."""
    glimmer = picture.copy()
    pairs = critter_rig._palette(critter_rig.rig(name))
    if pairs:  # (the app's pictures are blue first)
        glimmer[..., :3] = critter_models.recolour(picture[..., 2::-1], critter_models.recolouring(pairs))[..., ::-1]
    seen = picture[..., 3] > 6
    rows, cols = np.flatnonzero(seen.any(axis=1)), np.flatnonzero(seen.any(axis=0))
    box = (int(cols[0]), int(rows[0]), int(cols[-1]) + 1, int(rows[-1]) + 1)
    for suffix, art in (("", picture), ("-glimmer", glimmer)):
        cut = Image.fromarray(art).crop(box).convert("RGBa")
        share = min((STILL - 8) / cut.width, (STILL - 8) / cut.height)
        cut = cut.resize((round(cut.width * share), round(cut.height * share)), Image.Resampling.LANCZOS).convert("RGBA")
        whole = Image.new("RGBA", (STILL, STILL))
        whole.paste(cut, ((STILL - cut.width) // 2, STILL - 4 - cut.height))
        whole.save(ASSETS / f"{name}{suffix}.webp", quality=82, method=6)


def is_basket(name: str, folder: Path) -> bool:
    """A Basket of any kind (basket.py's pictures have a fall; a critter's never do)."""
    return name in ("jar", "honey", "moon") or (folder / f"{name}-fall-00.png").exists()


def pack(name: str, folder: Path) -> dict:
    basket = is_basket(name, folder)
    said = json.loads((folder / f"{name}.0.json").read_text())
    share = (BASKET_UNIT if basket else UNIT) / said["px"]
    whole, actions = pictures(folder, name, BASKET if basket else MOVES, share)
    file = OUT / f"{'basket-' if basket else ''}{name}.webm"
    x0, y0, wide, high = film(whole, file, QUALITY)
    foot_x, foot_y = (v * share for v in said["foot"])
    made = {"size": [wide, high], "foot": [round(foot_x - x0, 1), round(foot_y - y0, 1)], "actions": actions}
    if not basket:
        still(name, whole[0])
        stand = np.flatnonzero(whole[0][..., 3].max(axis=1) > 60)
        made.update(tall=round(float(foot_y - stand[0]), 1), half=round(said["half"] * share, 1))
    print(file.stem, f"{wide}x{high}", len(whole), file.stat().st_size // 1024, "KB", flush=True)
    return made


def main() -> None:
    folder = Path(sys.argv[1])
    OUT.mkdir(exist_ok=True)
    index = OUT / "stage.json"
    names = sys.argv[2:] or sorted({f.name.split(".")[0] for f in folder.glob("*.json")})
    done = {n: pack(n, folder) for n in names}
    made = json.loads(index.read_text()) if index.exists() else {}
    made.update({(f"basket-{n}" if is_basket(n, folder) else n): v for n, v in done.items()})
    write_index(index, made)


if __name__ == "__main__":
    main()
