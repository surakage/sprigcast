"""Crop each prop, add one ink line round it (for the shades: the blocks have none of their own), save webp."""
import sys, os
from PIL import Image, ImageFilter
src, out = sys.argv[1], sys.argv[2]
os.makedirs(out, exist_ok=True)
INK = (43, 29, 18)
for f in sorted(os.listdir(src)):
    if not f.endswith(".png"): continue
    im = Image.open(os.path.join(src, f)).convert("RGBA")
    pad = 12
    big = Image.new("RGBA", (im.width + 2 * pad, im.height + 2 * pad)); big.paste(im, (pad, pad))
    a = big.getchannel("A")
    if f.startswith("shades"):  # one line round all the blocks
        edge = a.filter(ImageFilter.MaxFilter(9))
        line = Image.new("RGBA", big.size, INK + (255,)); line.putalpha(edge)
        line.alpha_composite(big); big = line
    box = big.getchannel("A").point(lambda v: 255 if v > 8 else 0).getbbox()
    big = big.crop((max(0, box[0] - 4), max(0, box[1] - 4), min(big.width, box[2] + 4), min(big.height, box[3] + 4)))
    big.save(os.path.join(out, f[:-4] + ".webp"), "WEBP", quality=88, method=6)
    print(f, big.size, os.path.getsize(os.path.join(out, f[:-4] + ".webp")))
