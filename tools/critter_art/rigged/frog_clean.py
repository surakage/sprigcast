"""frog_clean.py <frames dir> <kind>: tidies the frogs' pictures before packing (in place; run it on a copy).
The film format carries colour only where a picture is mostly solid, so the faintest outer part of the lantern's and
the fireflies' halo would come out in the body's colour: it is cut off (the bright inner glow stays). Specks of a few
pixels (the tip of the tucked-away tongue showing at the lips) are removed."""
import glob, sys
import numpy as np
from PIL import Image
from scipy import ndimage as ndi

folder, kind = sys.argv[1], sys.argv[2]
n = 0
for f in sorted(glob.glob(f"{folder}/{kind}-*.png")):
    im = np.array(Image.open(f).convert("RGBA"))
    a = im[..., 3]
    keep = a >= 48
    lab, k = ndi.label(keep)
    if k > 1:
        size = ndi.sum(keep, lab, np.arange(1, k + 1))
        least = 16 * (im.shape[1] / 688) ** 2
        keep &= ~np.isin(lab, np.flatnonzero(size < least) + 1)
    if (a[~keep] > 0).any():
        im[~keep] = 0
        Image.fromarray(im).save(f)
        n += 1
print(kind, n, "pictures tidied")
