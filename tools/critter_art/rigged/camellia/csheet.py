"""csheet.py <frames dir> <name> <out.png> [cols]: every picture in a folder as a contact sheet, labelled."""
import glob, os, sys
from PIL import Image, ImageDraw
d, name, out = sys.argv[1:4]
cols = int(sys.argv[4]) if len(sys.argv) > 4 else 8
fs = sorted(glob.glob(f"{d}/{name}-*.png"))
sc = float(os.environ.get("SC", ".5"))
ims = [Image.open(f).convert("RGBA") for f in fs]
w, h = int(ims[0].width * sc), int(ims[0].height * sc)
rows = (len(ims) + cols - 1) // cols
o = Image.new("RGB", (cols * w, rows * h), "#2c3442")
dr = ImageDraw.Draw(o)
for j, (f, im) in enumerate(zip(fs, ims)):
    im = im.resize((w, h))
    x, y = (j % cols) * w, (j // cols) * h
    o.paste(im, (x, y), im)
    dr.text((x + 4, y + 2), os.path.basename(f)[len(name) + 1:-4], fill=(200, 210, 220))
o.save(out)
