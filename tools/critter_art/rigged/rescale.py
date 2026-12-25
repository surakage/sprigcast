"""rescale.py <frames dir> <factor>: every picture made larger or smaller about its ground point (the foot), in place
(the originals go to <dir>_was). For a critter whose drawn size changed after its pictures were rendered."""
import glob, os, shutil, sys
from PIL import Image
d, k = sys.argv[1].rstrip("/"), float(sys.argv[2])
os.makedirs(d + "_was", exist_ok=True)
for f in sorted(glob.glob(d + "/*.png")):
    keep = d + "_was/" + os.path.basename(f)
    if not os.path.exists(keep):
        shutil.copyfile(f, keep)
    im = Image.open(keep).convert("RGBa")
    W, H = im.size
    foot = (W / 2, H / 2 + 1.212 * (W / 4.6))
    # output (x, y) reads input ((x - fx) / k + fx, ...)
    out = im.transform((W, H), Image.AFFINE, (1 / k, 0, foot[0] * (1 - 1 / k), 0, 1 / k, foot[1] * (1 - 1 / k)), Image.BICUBIC)
    out.convert("RGBA").save(f)
print(d, k, len(glob.glob(d + "/*.png")))
