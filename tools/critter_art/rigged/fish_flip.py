"""fish_flip.py <fishing dir> <critter>: Pond Cast wants the rod on the picture's RIGHT side of the body (grip x greater
than foot x). fish.py renders it on the left, so run this once on its output: it mirrors every frame and the json."""
import glob, json, sys
from PIL import Image

folder, name = sys.argv[1], sys.argv[2]
J = json.load(open(f"{folder}/{name}-fishing.json"))
W = None
for f in glob.glob(f"{folder}/{name}-*.png") + glob.glob(f"{folder}/{name}-*.webp"):
    im = Image.open(f)
    W = im.width
    im.transpose(Image.FLIP_LEFT_RIGHT).save(f)
J["foot"][0] = W - J["foot"][0]
J["grip"] = {k: [W - x, y] for k, (x, y) in J["grip"].items()}
J["aim"] = {k: round(180 - a, 1) for k, a in J["aim"].items()}
J["hold"] = J["hold"].replace("left", "right")
json.dump(J, open(f"{folder}/{name}-fishing.json", "w"), indent=1)
