"""pack_rigged.py <frames dir> <critter>: a rigged critter's pictures into the app's film, as the repo's pack.py does
(which it uses), with two differences: a knocked-out critter's dust pictures sit where the lying one does, and the
critter's glimmer colours (<critter>-glimmer.json: [[plain, glimmer], ...]) go into models.json for the app."""
import json, os, sys
from pathlib import Path
import numpy as np
from PIL import Image

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "tools/critter_art/models"))
import pack as PK

folder, name = Path(sys.argv[1]), sys.argv[2]
poses = json.load(open(os.environ.get("POSES") or Path(__file__).resolve().parent / "poses2.json"))  # POSES: a critter's own list
said = json.loads((folder / f"{name}.0.json").read_text())
smaller = PK.UNIT / said["px"]
foot_x, foot_y = (v * smaller for v in said["foot"])
frames, heads, actions = [], [], []
for action in PK.ACTIONS:
    files = sorted(folder.glob(f"{name}-{action}-*.png"))
    assert len(files) == len(poses[action]), (action, len(files))
    actions.append([action, len(files)])
    held = None
    for i, file in enumerate(files):
        art = Image.open(file).convert("RGBA")
        art = np.array(art.resize((round(art.width * smaller), round(art.height * smaller)), Image.Resampling.LANCZOS))
        head_x, head_y = (v * smaller for v in said["heads"][f"{action}-{i:02d}"])
        pose = poses[action][i]
        if abs(pose["tilt"]) > 60:  # on its back: set down on the ground
            if action == "ko" and i >= 7 and held is not None:
                move = held  # turning to dust: it stays where it lay
            else:
                low = int(np.flatnonzero(art[..., 3].max(axis=1) > 60)[-1]) + 1
                move = held = round(foot_y - pose["lift"] * PK.PX_ART - low)
            art = np.roll(art, move, axis=0)
            head_y += move
        frames.append(art)
        heads.append([round(head_x - foot_x, 1), round(foot_y - head_y, 1)])
whole = np.stack(frames)
file = PK.OUT / f"{name}.webm"
x0, y0, wide, high = PK.film(whole, file)
stand = whole[0][..., 3].max(axis=1) > 60
tall = float(foot_y - np.flatnonzero(stand)[0])
entry = {"size": [wide, high], "foot": [round(foot_x - x0, 1), round(foot_y - y0, 1)], "tall": round(tall, 1), "half": round(said["half"] * smaller, 1),
         "actions": actions, "heads": heads}
g = folder / f"{name}-glimmer.json"
if g.exists():
    entry["glimmer"] = json.loads(g.read_text())
index = PK.OUT / "models.json"
made = json.loads(index.read_text())
made[name] = entry
index.write_text(json.dumps({k: made[k] for k in sorted(made)}, separators=(",", ":")))
print(name, f"{wide}x{high}", len(whole), file.stat().st_size // 1024, "KB", "tall", entry["tall"], "foot", entry["foot"])
