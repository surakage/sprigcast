"""bsheet.py <frames dir> <name> <out.png>: contact sheet of the moves not in the first clip set."""
import glob, os, sys
from PIL import Image, ImageDraw
d, k, out = sys.argv[1:4]
fs = [f for f in sorted(glob.glob(f"{d}/{k}-*.png")) if not any(m in f for m in ("-walk-", "-run-", "-punch-", "-ko-", "-wave-"))]
cols, sc = 13, .3
ims = [Image.open(f).convert("RGBA") for f in fs]
w, h = int(ims[0].width * sc), int(ims[0].height * sc)
o = Image.new("RGB", (cols * w, ((len(ims) + cols - 1) // cols) * h), "#2c3442")
dr = ImageDraw.Draw(o)
for j, (f, im) in enumerate(zip(fs, ims)):
    im = im.resize((w, h)); x, y = (j % cols) * w, (j // cols) * h
    o.paste(im, (x, y), im); dr.text((x + 3, y + 1), os.path.basename(f)[len(k) + 1:-4], fill=(200, 210, 220))
o.save(out); print(len(fs))
