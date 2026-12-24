"""Cut the fish and sea creatures of Pond Cast out of CC0 photos.

    python photo_cut.py <isnet-general-use.onnx> <out dir> [names]

PHOTOS lists each picture: its iNaturalist photo number, the observation it
comes from, and what to do with it. A photo is only taken while iNaturalist
still marks it CC0. The model file is the one rembg uses, from its releases
page; it is only needed here, never by SprigCast.

Needs numpy, scipy, pillow and onnxruntime.
"""

from __future__ import annotations

import json
import sys
import urllib.request
from io import BytesIO
from pathlib import Path

import numpy as np
import onnxruntime
from PIL import Image, ImageDraw, ImageOps
from scipy import ndimage

AGENT = {"User-Agent": "fish-art-cutter/1.0"}
SIDE = 400

# kind: (photo, observation, turn in degrees anticlockwise, mirror it, how much
# of a water tint to take out, 0 to 1). The turn comes before the mirror.
PHOTOS: dict[str, tuple[int, int, float, bool, float]] = {
    "apple-snail": (64670004, 40795170, 0, False, 0.0),  # Pomacea canaliculata
    "barbel": (245520009, 143173882, 0, False, 0.0),  # Barbus barbus
    "bay-scallop": (129186874, 78907394, 0, False, 0.0),  # Argopecten irradians
    "blue-mussel": (568684274, 314839443, 0, False, 0.0),  # Mytilus edulis
    "common-octopus": (322883970, 184933472, 0, False, 0.7),  # Octopus vulgaris
    "cuttlefish": (640296572, 350919616, 0, True, 0.7),  # Sepia officinalis
    "eastern-oyster": (648261938, 355458347, 0, False, 0.0),  # Crassostrea virginica
    "freshwater-crab": (209290907, 123537831, 0, False, 0.0),  # Potamon fluviatile
    "freshwater-mussel": (245378089, 143095224, 0, False, 0.0),  # Lampsilis siliquoidea
    "gizzard-shad": (704697231, 384947153, 0, True, 0.0),  # Dorosoma cepedianum
    "grayling": (324575634, 185810488, 0, False, 0.3),  # Thymallus arcticus
    "hard-clam": (58253806, 36812639, 0, False, 0.0),  # Mercenaria campechiensis
    "hermit-crab": (23615191, 15800579, 0, False, 0.0),  # Pagurus pollicaris
    "ide": (423749228, 238050795, 0, False, 0.0),  # Leuciscus idus
    "koi": (769825713, 417891821, -38, False, 0.0),  # Cyprinus rubrofuscus
    "lake-trout": (33213698, 21466375, 0, True, 0.3),  # Salvelinus namaycush
    "lake-whitefish": (59914265, 37753770, -45, False, 0.0),  # Coregonus clupeaformis
    "mantis-shrimp": (724415927, 395103089, 0, True, 0.0),  # Odontodactylus scyllarus
    "queen-conch": (466493900, 259826079, 0, False, 0.0),  # Aliger gigas
    "red-swamp-crayfish": (771269104, 418600338, 0, False, 0.0),  # Procambarus clarkii
    "river-stingray": (94817522, 59346513, 0, True, 0.0),  # Potamotrygon motoro
    "roach": (25527424, 16898319, 0, False, 0.0),  # Rutilus rutilus
    "rudd": (613888519, 337666956, 32, False, 0.0),  # Scardinius erythrophthalmus
    "sand-dollar": (192910886, 114232047, 0, False, 0.0),  # Echinarachnius parma
    "sea-star": (142099738, 86273704, 0, False, 0.0),  # Asterias rubens
    "shore-crab": (723045654, 394410362, 0, False, 0.0),  # Carcinus maenas
    "signal-crayfish": (570497827, 315787501, 180, False, 0.4),  # Pacifastacus leniusculus
    "southern-stingray": (113183728, 69716098, 0, False, 0.0),  # Hypanus americanus
    "spiny-lobster": (431337006, 241980764, 0, True, 0.5),  # Panulirus argus
    "spotted-eagle-ray": (71644778, 45188311, 0, False, 0.75),  # Aetobatus narinari
    "tench": (166804489, 99984054, 0, True, 0.2),  # Tinca tinca
    "whale-shark": (679551348, 371910102, 0, False, 0.4),  # Rhincodon typus
    "zander": (435417903, 244120121, 30, True, 0.0),  # Sander lucioperca
}

# Something else in the photo that touches the creature: the corners of a patch to clear, in the finished picture.
ERASE = {
    "hermit-crab": [(25, 312), (52, 312), (78, 350), (62, 395), (25, 395)],
    "mantis-shrimp": [(130, 297), (130, 240), (165, 228), (200, 210), (240, 196), (268, 182), (285, 180), (262, 215),
                      (215, 240), (175, 262), (150, 297)],
    "zander": [(70, 112), (112, 112), (130, 121), (145, 133), (157, 135), (168, 131), (172, 113), (200, 108),
               (200, 168), (70, 168)],
}


def fetch(url: str) -> bytes:
    request = urllib.request.Request(url, headers=AGENT)
    with urllib.request.urlopen(request, timeout=30) as answer:
        return answer.read()


def photo(number: int, observation: int) -> tuple[Image.Image, str]:
    """The picture and its credit line, if it is still CC0."""
    found = json.loads(fetch(f"https://api.inaturalist.org/v1/observations/{observation}"))
    for each in found["results"][0]["photos"]:
        if each["id"] == number:
            if each.get("license_code") != "cc0":
                raise ValueError(f"photo {number} is not CC0 any more")
            picture = Image.open(BytesIO(fetch(each["url"].replace("square", "large"))))
            return ImageOps.exif_transpose(picture).convert("RGB"), each["attribution"]
    raise ValueError(f"photo {number} is gone")


def mask(model: onnxruntime.InferenceSession, picture: Image.Image) -> np.ndarray:
    """How much of each pixel is the creature, 0 to 255, its biggest piece only."""
    small = np.asarray(picture.resize((1024, 1024), Image.Resampling.BILINEAR))
    fed = (small.astype("f") / 255 - 0.5).transpose(2, 0, 1)[None]
    seen = model.run(None, {model.get_inputs()[0].name: fed})[0][0, 0]
    seen = (seen - seen.min()) / (np.ptp(seen) + 1e-6)
    alpha = Image.fromarray((np.clip((seen - 0.25) / 0.5, 0, 1) * 255).astype("u1"))
    alpha = np.array(alpha.resize(picture.size, Image.Resampling.BILINEAR))
    pieces, count = ndimage.label(alpha > 60)
    if count > 1:
        sizes = ndimage.sum(alpha > 60, pieces, range(1, count + 1))
        keep = ndimage.binary_dilation(pieces == 1 + int(np.argmax(sizes)), iterations=2)
        alpha[~keep] = 0
    return alpha


def untint(pixels: np.ndarray, alpha: np.ndarray, share: float) -> np.ndarray:
    """Take out the blue or green of the water, going by the creature alone."""
    if not share:
        return pixels
    body = pixels[alpha > 200].astype("f")
    means = body.mean(0)
    gain = 1 + (np.clip(means.mean() / np.maximum(means, 1), 0.4, 3) - 1) * share
    out = pixels.astype("f") * gain
    low, high = np.percentile(out[alpha > 200].mean(1), (1, 99))
    stretched = (out - low) * (215 / max(high - low, 1)) + 15
    return np.clip(out + (stretched - out) * share, 0, 255).astype("u1")


def trim(picture: Image.Image) -> Image.Image:
    return picture.crop(picture.getchannel("A").point(lambda a: 255 * (a > 60)).getbbox())


def cut(model: onnxruntime.InferenceSession, kind: str) -> tuple[Image.Image, str]:
    number, observation, turn, mirror, share = PHOTOS[kind]
    picture, credit = photo(number, observation)
    alpha = mask(model, picture)
    out = Image.fromarray(untint(np.asarray(picture), alpha, share)).convert("RGBA")
    out.putalpha(Image.fromarray(alpha))
    if turn:
        out = out.rotate(turn, Image.Resampling.BICUBIC, expand=True)
    if mirror:
        out = ImageOps.mirror(out)
    out = trim(out)
    out.thumbnail((SIDE, SIDE), Image.Resampling.LANCZOS)
    if kind in ERASE:
        clear = out.getchannel("A")
        ImageDraw.Draw(clear).polygon(ERASE[kind], fill=0)
        out.putalpha(clear)
        out = trim(out)
    return out, credit


def main() -> None:
    model = onnxruntime.InferenceSession(sys.argv[1], providers=["CPUExecutionProvider"])
    folder = Path(sys.argv[2])
    folder.mkdir(parents=True, exist_ok=True)
    for kind in sys.argv[3:] or PHOTOS:
        out, credit = cut(model, kind)
        out.save(folder / f"{kind}.webp", quality=88, method=6)
        print(f"{kind} {out.size} {credit}", flush=True)


if __name__ == "__main__":
    main()
