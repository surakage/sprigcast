"""Cut the fish and sea creatures of Pond Cast out of free photos.

    python photo_cut.py <isnet-general-use.onnx> <out dir> [names, or `bases` for the made-up fish's bodies]

PHOTOS lists each picture: its iNaturalist photo number, the observation it
comes from, and what to do with it. CREDITED lists the same for photos shared
under CC BY 4.0, whose takers must be named: this writes their names, with a
link to each photo, to credits.txt in the out folder. A photo is only taken
while iNaturalist still marks it CC0 or CC BY. The model file is the one rembg uses, from its releases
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
    "burbot": (22806149, 15241887, 8, False, 0.55),  # Lota lota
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
    "hard-clam": (310929350, 178663015, 0, False, 0.0),  # Mercenaria mercenaria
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

# The same, for photos that may be used by anyone who names the taker.
CREDITED: dict[str, tuple[int, int, float, bool, float]] = {
    "american-lobster": (199013775, 117819446, 0, True, 0.0),  # Homarus americanus
    "arctic-char": (311639131, 179035052, -10, False, 0.0),  # Salvelinus alpinus
    "atlantic-mackerel": (525854242, 292218118, 28, False, 0.0),  # Scomber scombrus
    "black-sea-bass": (667818774, 365764475, 0, False, 0.0),  # Centropristis striata
    "blacktip-shark": (149311213, 90347709, 0, False, 0.0),  # Carcharhinus limbatus
    "blue-crab": (304871164, 175426172, 0, False, 0.0),  # Callinectes sapidus
    "blue-ringed-octopus": (721801465, 393772050, 0, False, 0.0),  # Hapalochlaena lunulata
    "bull-shark": (438498979, 245702242, 0, True, 0.0),  # Carcharhinus leucas
    "chambered-nautilus": (200970795, 118915803, 0, False, 0.0),  # Nautilus pompilius
    "chinook-salmon": (52550336, 33458258, 0, False, 0.0),  # Oncorhynchus tshawytscha
    "common-bream": (485624748, 270055691, 0, False, 0.0),  # Abramis brama
    "cutthroat-trout": (8335062, 6570140, 0, True, 0.0),  # Oncorhynchus clarkii
    "ghost-shrimp": (32258476, 20903471, 0, False, 0.0),  # Palaemon paludosus
    "giant-pacific-octopus": (201456473, 119186862, 0, False, 0.0),  # Enteroctopus dofleini
    "golden-trout": (530060369, 294484483, 0, True, 0.0),  # Oncorhynchus aguabonita
    "grass-carp": (565606180, 313219833, 0, False, 0.0),  # Ctenopharyngodon idella
    "great-white-shark": (451580161, 252279056, 0, False, 0.75),  # Carcharodon carcharias
    "lake-sturgeon": (206360906, 121916940, 0, False, 0.0),  # Acipenser fulvescens
    "leopard-shark": (242747922, 141665059, 0, True, 0.0),  # Triakis semifasciata
    "longfin-squid": (747939512, 407043620, -28, True, 0.0),  # Doryteuthis pealeii
    "mahseer": (344101899, 195573756, 0, False, 0.4),  # Tor putitora
    "manta-ray": (459064525, 256087855, 0, True, 0.5),  # Mobula birostris
    "peacock-bass": (468799307, 260990546, 0, True, 0.0),  # Cichla ocellaris
    "pink-shrimp": (680870910, 372594586, 0, True, 0.3),  # Penaeus duorarum
    "red-king-crab": (731993840, 398998498, 0, False, 0.0),  # Paralithodes camtschaticus
    "red-snapper": (80300714, 50570290, -90, True, 0.0),  # Lutjanus campechanus
    "rock-bass": (420036155, 236125118, 0, True, 0.0),  # Ambloplites rupestris
    "scalloped-hammerhead": (29428647, 19164555, 0, True, 0.0),  # Sphyrna lewini
    "wels-catfish": (680696, 535275, 0, True, 0.0),  # Silurus glanis
}

# CC0 photos whose bodies our made-up fish borrow: dream_fish.py turns and paints them.
BASES = {
    "betta_1": (456455993, 254789884, 0, False, 0.55),  # Betta anabatoides
    "boxfish_0": (465877519, 259519679, 0, False, 0.55),  # Ostracion cubicum
    "boxfish_10": (123438906, 75450168, 0, False, 0.55),  # Lactophrys triqueter
    "butterflyfish_11": (419993422, 236101402, 0, False, 0.55),  # Chaetodon falcula
    "cichlid_10": (658710748, 360961665, 0, False, 0.55),  # Rubricatochromis guttatus
    "darter21": (62130956, 39184023, 0, False, 0.55),  # Percina carbonaria
    "darter210": (139320557, 84746808, 0, False, 0.55),  # Percina carbonaria
    "darter5": (20096576, 13650895, 0, False, 0.55),  # Etheostoma grahami
    "darter6": (117142061, 71903645, 0, False, 0.55),  # Etheostoma spectabile pulchellum
    "filefish_1": (334468605, 190752391, 0, False, 0.55),  # Aluterus scriptus
    "filefish_10": (129263884, 78949549, 0, False, 0.55),  # Cantherhines macrocerus
    "goby_2": (758918964, 412442501, 0, False, 0.55),  # Nemateleotris magnifica
    "loach_0": (275164970, 159267867, 0, False, 0.55),  # Misgurnus anguillicaudatus
    "loach_3": (113602997, 69939272, 0, False, 0.55),  # Lepidocephalichthys thermalis
    "mudskipper3": (244622129, 142661097, 0, False, 0.55),  # Periophthalmus argentilineatus
    "parrotfish_4": (562142442, 311403409, 0, False, 0.55),  # Scarus niger
    "porcupine_11": (775749528, 420797728, 0, False, 0.55),  # Diodon hystrix
    "porcupine_3": (430512641, 241550632, 0, False, 0.55),  # Diodon hystrix
    "puffer_0": (75779461, 47771980, 0, False, 0.55),  # Sphoeroides parvus
    "puffer_7": (244229747, 142455359, 0, False, 0.55),  # Arothron nigropunctatus
    "seaangel_10": (419190050, 235686517, 0, False, 0.55),  # Pomacanthus imperator
    "seaangel_11": (148805583, 90067530, 0, False, 0.55),  # Pygoplites diacanthus
    "seaangel_9": (419190072, 235686517, 0, False, 0.55),  # Pomacanthus imperator
    "shiner10": (311147068, 178776866, 0, False, 0.55),  # Cyprinella spiloptera
    "shiner3": (394693456, 222793534, 0, False, 0.55),  # Notropis atherinoides
    "smelt5": (38323363, 24779717, 0, False, 0.55),  # Osmerus mordax
    "sucker11": (13731917, 9989926, 0, False, 0.55),  # Catostomus commersonii
    "surgeon_11": (590352814, 326003121, 0, False, 0.55),  # Acanthurus sohal
    "wrasse_4": (480340789, 267297285, 0, False, 0.55),  # Scarus ghobban
    "wrasse_5": (293580157, 169341951, 0, False, 0.55),  # Notolabrus parilus
}

# Grey creatures that the water made blue all over: made grey again rather than untinted, which turns them pink.
GREY = {"great-white-shark", "manta-ray"}

# Pictures whose tail left the photo: how much of the right side fades away, instead of ending in a straight cut.
FADE = {"great-white-shark": 0.16, "leopard-shark": 0.06}

# Something else in the photo that touches the creature: the corners of a patch to clear, in the finished picture.
PATCH = {"burbot": [(40, 0, 60, 60, 22)]}
ERASE = {
    "peacock-bass": [(292, 34), (330, 0), (372, 0), (360, 14), (306, 38)],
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


def photo(number: int, observation: int, licence: str) -> tuple[Image.Image, str]:
    """The picture and its credit line, if it still has that licence."""
    found = json.loads(fetch(f"https://api.inaturalist.org/v1/observations/{observation}"))
    for each in found["results"][0]["photos"]:
        if each["id"] == number:
            if each.get("license_code") != licence:
                raise ValueError(f"photo {number} is not {licence} any more")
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
    return biggest(alpha)


def biggest(alpha: np.ndarray) -> np.ndarray:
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


def grey(pixels: np.ndarray, alpha: np.ndarray) -> np.ndarray:
    light = pixels.astype("f") @ np.array([0.3, 0.4, 0.3], "f")
    low, high = np.percentile(light[alpha > 200], (1, 99))
    light = np.clip((light - low) / max(high - low, 1), 0, 1) * 200 + 30
    return np.clip(light[..., None] * np.array([0.95, 1.0, 1.05], "f"), 0, 255).astype("u1")


def cut(model: onnxruntime.InferenceSession, kind: str) -> tuple[Image.Image, str]:
    number, observation, turn, mirror, share = PHOTOS.get(kind) or BASES.get(kind) or CREDITED[kind]
    picture, credit = photo(number, observation, "cc-by" if kind in CREDITED else "cc0")
    alpha = mask(model, picture)
    pixels = np.asarray(picture)
    pixels = grey(pixels, alpha) if kind in GREY else untint(pixels, alpha, share)
    out = Image.fromarray(pixels).convert("RGBA")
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
        out.putalpha(Image.fromarray(biggest(np.array(clear))))
        out = trim(out)
    if kind in FADE:
        alpha = np.array(out.getchannel("A")).astype("f")
        wide = int(out.width * FADE[kind])
        alpha[:, -wide:] *= np.linspace(1, 0, wide) ** 0.8
        out.putalpha(Image.fromarray(alpha.astype("u1")))
    return out, credit


def patched(picture: Image.Image, kind: str) -> Image.Image:
    """Cover something lying on the creature with skin from beside it: (left, top, right, bottom, how far beside)."""
    pixels = np.array(picture)
    for left, top, right, bottom, beside in PATCH[kind]:
        pixels[top:bottom, left:right] = pixels[top:bottom, left + beside:right + beside]
    pixels[..., 3] = biggest(pixels[..., 3].copy())
    return trim(Image.fromarray(pixels))


def main() -> None:
    model = onnxruntime.InferenceSession(sys.argv[1], providers=["CPUExecutionProvider"])
    folder = Path(sys.argv[2])
    folder.mkdir(parents=True, exist_ok=True)
    asked = sys.argv[3:]
    for kind in BASES if asked == ["bases"] else asked or [*PHOTOS, *CREDITED]:
        out, credit = cut(model, kind)
        if kind in PATCH:
            out = patched(out, kind)
        out.save(folder / f"{kind}.webp", quality=88, method=6)
        print(f"{kind} {out.size} {credit}", flush=True)
        if kind in CREDITED:
            with open(folder / "credits.txt", "a", encoding="utf-8") as credits:
                credits.write(f"{kind}\t{credit}\thttps://www.inaturalist.org/photos/{CREDITED[kind][0]}\n")


if __name__ == "__main__":
    main()
