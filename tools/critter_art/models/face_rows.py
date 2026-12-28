"""Where each fruit picture has room for the face: the fruit's left and right edge at the height the face sits.

    python face_rows.py <src/sprigcast/store/assets/critter_faces>

Run it after face_pack.py. A fruit turns and nods in its pictures, and a curved or thin one (the banana) is somewhere
else in each of them: the plugin keeps the streamer's eyes and mouth between these edges (the user's first real camera
test, 2026-12-27: the eyes hung off the side of the banana when the head tilted and turned). faces.json, each fruit:
"rows": {picture file: [left, right]} in the picture's own pixels."""
import json, os, sys
import numpy as np
from PIL import Image

OUT = sys.argv[1]
info = json.load(open(os.path.join(OUT, "faces.json")))
for name, fruit in info["fruit"].items():
    files = set(fruit["turns"].values()) | {f for row in fruit.get("nods", {}).values() for f in row.values()}
    high = fruit["box"][1]
    rows = {}
    for file in sorted(files):
        alpha = np.asarray(Image.open(os.path.join(OUT, file)).convert("RGBA"))[..., 3]
        k = alpha.shape[0] / high  # (pictures may be kept smaller than the box they're drawn in)
        y0, y1 = (int(max(0, min(alpha.shape[0] - 1, (fruit["face"][1] + d * high) * k))) for d in (-0.07, 0.07))
        solid = (alpha[y0:y1 + 1] > 128).mean(0) > 0.5
        xs = np.nonzero(solid)[0]
        if len(xs):
            rows[file] = [round(float(xs[0] / k), 1), round(float((xs[-1] + 1) / k), 1)]
    fruit["rows"] = rows
    print(name, len(rows), "pictures", rows.get(fruit["turns"].get("0", ""), ""))
json.dump(info, open(os.path.join(OUT, "faces.json"), "w"), indent=1)
