"""Crop each prop and save it as webp."""
import sys, os
from PIL import Image
src, out = sys.argv[1], sys.argv[2]
os.makedirs(out, exist_ok=True)
for f in sorted(os.listdir(src)):
    if not f.endswith(".png"): continue
    im = Image.open(os.path.join(src, f)).convert("RGBA")
    pad = 12
    big = Image.new("RGBA", (im.width + 2 * pad, im.height + 2 * pad)); big.paste(im, (pad, pad))
    box = big.getchannel("A").point(lambda v: 255 if v > 8 else 0).getbbox()
    big = big.crop((max(0, box[0] - 4), max(0, box[1] - 4), min(big.width, box[2] + 4), min(big.height, box[3] + 4)))
    big.save(os.path.join(out, f[:-4] + ".webp"), "WEBP", quality=88, method=6)
    print(f, big.size, os.path.getsize(os.path.join(out, f[:-4] + ".webp")))
