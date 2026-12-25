"""pack.py <pictures dir> [critter ...]: each critter's pictures (render.py) into one small AV1 film, colour on the
left and its cut-out (alpha) on the right, plus models.json saying which pictures are which. Needs ffmpeg with SVT-AV1.
"""

import json
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
OUT = HERE.parents[2] / "src" / "sprigcast" / "store" / "assets" / "critters" / "models"
ACTIONS = ("idle", "walk", "wave", "jump", "sleep", "dance", "run", "guard", "punch", "hit", "dodge", "cheer", "ko")
UNIT = 75  # pixels for one unit in render.py: about 135 pixels tall, for walkers drawn 72 tall at Size 100%
PX_ART = 0.0112 * UNIT  # pixels in a picture for one unit of the drawn art (moves.ART)
QUALITY = 44  # about 110 KB a critter


def spread(rgb: np.ndarray, alpha: np.ndarray) -> np.ndarray:
    """The edge's colours carried outwards, so the film's softened colour never lets the background in."""
    seen = alpha > 40
    out = np.where(seen[..., None], rgb, 0).astype(np.uint16)
    for _ in range(4):
        total, count = np.zeros_like(out, np.uint32), np.zeros(seen.shape, np.uint32)
        for dy, dx in ((0, 1), (0, -1), (1, 0), (-1, 0)):
            total += np.roll(out, (dy, dx), (0, 1)) * np.roll(seen, (dy, dx), (0, 1))[..., None]
            count += np.roll(seen, (dy, dx), (0, 1))
        new = ~seen & (count > 0)
        out[new] = (total[new] / count[new][:, None]).astype(np.uint16)
        seen = seen | new
    out[~seen] = out[alpha > 200].mean(axis=0) if (alpha > 200).any() else 0
    return out.astype(np.uint8)


def film(whole: np.ndarray, file: Path, quality: int = QUALITY) -> tuple[int, int, int, int]:
    """Writes the pictures (n, high, wide, 4) as a film, cut to what they use; gives that cut: left, top, wide, high."""
    seen = whole[..., 3].max(axis=0) > 6
    rows, cols = np.flatnonzero(seen.any(axis=1)), np.flatnonzero(seen.any(axis=0))
    y0, x0 = int(max(0, rows[0] - 2) // 2 * 2), int(max(0, cols[0] - 2) // 2 * 2)
    high, wide = int((rows[-1] + 4 - y0) // 2 * 2), int((cols[-1] + 4 - x0) // 2 * 2)
    both = np.zeros((len(whole), high, wide * 2, 3), np.uint8)
    for i, art in enumerate(whole):
        cut = np.zeros((high, wide, 4), np.uint8)
        part = art[y0:y0 + high, x0:x0 + wide]
        cut[:part.shape[0], :part.shape[1]] = part
        both[i, :, :wide] = spread(cut[..., :3], cut[..., 3])
        both[i, :, wide:] = cut[..., 3:]
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{wide * 2}x{high}", "-r", "24",
                    "-i", "-", "-vf", "scale=out_color_matrix=bt709:out_range=tv", "-c:v", "libsvtav1", "-crf", str(quality), "-preset", "2",
                    "-g", "999", "-pix_fmt", "yuv420p", "-colorspace", "bt709", "-color_range", "tv", str(file)],
                   input=both.tobytes(), check=True, stderr=subprocess.DEVNULL)
    return x0, y0, wide, high


def pack(name: str, folder: Path, poses: dict) -> dict:
    said = json.loads((folder / f"{name}.0.json").read_text())
    smaller = UNIT / said.get("px", 100)  # (1 unless it was rendered bigger)
    foot_x, foot_y = (v * smaller for v in said["foot"])
    frames, heads, actions = [], [], []
    for action in ACTIONS:
        files = sorted(folder.glob(f"{name}-{action}-*.png"))
        if len(files) != len(poses[action]):
            raise SystemExit(f"{name}: {action} has {len(files)} pictures, not {len(poses[action])}")
        actions.append([action, len(files)])
        for i, file in enumerate(files):
            art = Image.open(file).convert("RGBA")
            art = np.array(art.resize((round(art.width * smaller), round(art.height * smaller)), Image.Resampling.LANCZOS) if smaller != 1 else art)
            head_x, head_y = (v * smaller for v in said["heads"][f"{action}-{i:02d}"])
            pose = poses[action][i]
            if abs(pose["tilt"]) > 60:  # on its back: set down on the ground whatever its shape
                low = int(np.flatnonzero(art[..., 3].max(axis=1) > 60)[-1]) + 1
                move = round(foot_y - pose["lift"] * PX_ART - low)
                art = np.roll(art, move, axis=0)
                head_y += move
            frames.append(art)
            heads.append([round(head_x - foot_x, 1), round(foot_y - head_y, 1)])
    whole = np.stack(frames)
    file = OUT / f"{name}.webm"
    x0, y0, wide, high = film(whole, file)
    stand = whole[0][..., 3].max(axis=1) > 60
    tall = float(foot_y - np.flatnonzero(stand)[0])
    print(name, f"{wide}x{high}", len(whole), file.stat().st_size // 1024, "KB")
    return {"size": [wide, high], "foot": [round(foot_x - x0, 1), round(foot_y - y0, 1)], "tall": round(tall, 1),
            "half": round(said["half"] * smaller, 1), "actions": actions, "heads": heads}


def write_index(index: Path, made: dict) -> None:
    """models.json and stage.json, a critter to a line with an empty line between: two branches that each pack
    different critters then merge with no clash (as one long line, every such pair clashed)."""
    lines = [f"{json.dumps(k)}:{json.dumps(made[k], separators=(',', ':'))}" for k in sorted(made)]
    index.write_text("{\n" + ",\n\n".join(lines) + "\n}\n", encoding="utf-8")


def main() -> None:
    folder = Path(sys.argv[1])
    poses = json.loads((HERE / "poses.json").read_text())
    index = OUT / "models.json"
    made = json.loads(index.read_text()) if index.exists() else {}
    names = sys.argv[2:] or sorted({f.name.split(".")[0] for f in folder.glob("*.json")})
    for name in names:
        made[name] = pack(name, folder, poses[name]["actions"])
    write_index(index, made)


if __name__ == "__main__":
    if sys.argv[1:] == ["--tidy"]:  # write both index files again as they are, a critter to a line
        for file in (OUT / "models.json", OUT.parent / "stage" / "stage.json"):
            write_index(file, json.loads(file.read_text(encoding="utf-8")))
    else:
        main()
