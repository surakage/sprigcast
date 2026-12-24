"""Make Pond Cast's made-up fish out of pictures of real ones.

    python dream_fish.py <folder of base cut-outs> <out dir> [names]

Each made-up fish borrows the body of a real fish (a public domain painting or a CC0 photo, and one CC BY photo; see
SOURCES.md) and gets colours and markings of its own: its scales, fins and shading are real, its looks are not. The
base cut-outs come from `photo_cut.py bases`; bodies the game already has are read from its own fish folder.

Needs numpy, scipy and pillow.
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter
from scipy import ndimage

ROOT = Path(__file__).resolve().parents[2]
FISH = ROOT / "src" / "sprigcast" / "store" / "assets" / "pond_cast" / "fish"
SIDE = 400
sys.path.insert(0, str(ROOT / "src"))

# How a base cut-out is turned to swim left: (mirrored first, degrees counter-clockwise).
POSE = {
    "boxfish_0": (True, 0), "butterflyfish_4": (True, 0), "butterflyfish_1": (True, 0), "butterflyfish_6": (False, 40),
    "seaangel_9": (True, -22), "seaangel_10": (True, -42), "seaangel_11": (False, -30), "seaangel_1": (False, 18),
    "filefish_10": (False, 38), "filefish_0": (True, 0), "goby_2": (False, 42), "loach_3": (True, 0), "loach_0": (True, 0),
    "parrotfish_11": (True, 0), "parrotfish_4": (False, -22), "porcupine_11": (True, -28), "puffer_0": (True, 0),
    "sucker11": (True, 0), "surgeon_6": (True, 38), "trigger_5": (False, -20),
    "wrasse_4": (False, -16), "wrasse_11": (True, 26), "mudskipper3": (False, 14), "shiner3": (False, -10),
    "smelt5": (False, -7), "southern-stingray": (False, 90), "spotted-eagle-ray": (False, 90),
}

# name: base | how it changes (parts of `LOOKS`, and wide/tall/wave to stretch or bend the body)
MADE = """
moss-minnow: fathead-minnow | mottle
petal-perch: yellow-perch | petals
reed-darter: darter21 |
clover-chub: creek-chub | spots
sunny-dace: golden-shiner |
bumble-goby: darter6 | tall=1.25 bars
owl-loach: loach_3 | mottle
glowworm-dart: darter210 | glow
blossom-carp: common-carp | petals
lemonade-bream: tilapia |
pumpkin-perch: pumpkinseed | ribs
frost-bitterling: white-crappie | frost
fern-trout: rainbow-trout | mottle
teacup-puffer: puffer_7 | band
moth-gudgeon: sucker11 | mottle
lamplight-eel: loach_0 | glow
lily-koi: koi | koi
dewdrop-tetra: white-bass | dew
sunflower-sunfish: green-sunfish | rays
cricket-catfish: channel-catfish | spots
acorn-puffer: puffer_0 | tall=1.2 cap
harvest-moon-gar: longnose-gar | tall=1.35 glow
holly-betta: cichlid_10 | berries
snowdrop-shiner: shiner10 | frost
tulip-angelfish: butterflyfish_11 | two
starling-ray: spotted-eagle-ray | stars
trellis-rainbow-trout: rainbow-trout | trellis
firefly-pike: northern-pike | glow
maple-arowana: bowfin | two
scarecrow-catfish: flathead-catfish | patch
hearth-goldfish: goldfish | warm
aurora-minnow: creek-chub | aurora
gardener-s-grandkoi: koi | koi halo
golden-hammock-carp: common-carp | halo rays
lord-pumpkinscale: puffer_7 | ribs halo
snowglobe-sturgeon: lake-sturgeon | tall=1.2 frost halo
mud-skipper: mudskipper3 |
lily-pad-puff: boxfish_10 | spots
cattail-chub: golden-shiner | tail
bog-bubble: puffer_7 | dew
sunset-shiner: shiner10 | sunset
dragonfly-dace: shiner3 | tall=1.15 aurora
croak-goby: tilapia | mottle
wisp-loach: loach_3 | glow
tadpole-carp: goldfish | mottle
marshmallow-puffer: porcupine_11 | soft
rusty-bullhead: yellow-bullhead | mottle
peat-burbot: burbot |
heron-pike: chain-pickerel | tail
frog-fish: porcupine_3 | spots
bog-lantern-eel: burbot | tall=0.8 glow
hollow-reed-catfish: blue-catfish | tail
willow-koi: koi | koi2
mist-mudminnow: mosquitofish | mist
sunset-gar: alligator-gar | tall=1.15 sunset
cicada-bass: smallmouth-bass | glow
cranberry-bream: bluegill | berries
wisp-pike: muskellunge | glow
sleet-sucker: sucker11 | frost
frostfen-eel: loach_0 | frost
orchid-angelfish: seaangel_9 | two
moonlily-ray: southern-stingray | moon
emerald-bowfin: bowfin | shine
glowbog-arapaima: bowfin | tall=1.15 glow
copper-snakehead: bowfin | shine
ghostfen-gar: longnose-gar | tall=1.35 mist glow
rime-bowfin: bowfin | frost
northern-lights-koi: koi | aurora glow
marsh-queen: parrotfish_4 | halo petals
old-marsh-king: largemouth-bass | halo mottle
hollow-bog-leviathan: alligator-gar | wave=10 halo glow
frostfen-monarch: walleye | tall=1.2 halo frost
pebble-puff: boxfish_10 | mottle
paper-goby: darter5 | soft
inkling-loach: loach_3 | ink
lantern-dace: golden-shiner | glow
shrine-minnow: shiner10 | bars
teapot-chub: filefish_1 | band
firefly-tetra: white-crappie | glow
candlewick-darter: darter6 | tail
sakura-smelt: smelt5 | tall=1.3 petals
festival-ryukin: goldfish | tall=1.12 koi
lacquer-bream: freshwater-drum | shine
snowlantern-puffer: porcupine_3 | frost glow
bubble-bloater: puffer_7 | tall=1.3 dew
kite-tail-guppy: betta_1 | two
ribbon-eel: loach_0 | tall=0.85 wave=14 two
bell-carp: common-carp | shine
plum-blossom-koi: koi | koi petals
rice-paper-ray: southern-stingray | soft
parasol-puffer: boxfish_0 | rays
glowfin: white-bass | glow
ginkgo-goldfish: goldfish | tail
lantern-ray: river-stingray | glow
ink-brush-eel: loach_3 | tall=0.85 wave=12 ink
silver-bell-shiner: gizzard-shad | shine
dragon-dance-arowana: bowfin | two bars
moon-viewing-koi: koi | moon
paper-crane-angelfish: seaangel_10 | soft
dusk-pike: northern-pike | sunset
maple-koi: koi | koi2 tail
harvest-lantern-fish: porcupine_3 | tall=1.15 ribs glow
jade-sturgeon: lake-sturgeon | tall=1.2 shine
starfall-betta: cichlid_10 | stars
blossom-dragon: alligator-gar | wave=12 petals halo
sun-festival-koi: koi | koi rays halo
thousand-lantern-carp: common-carp | lamps halo
midwinter-dragon: alligator-gar | wave=12 frost halo
pine-cod: yellow-bullhead | mottle
silver-smelt: smelt5 | tall=1.25
granite-sculpin: wrasse_5 | mottle
needle-chub: creek-chub | tall=0.85 bars
brook-char: brook-trout |
bluegill-pip: bluegill |
owlet-burbot: burbot | spots
starlit-whitefish: lake-whitefish | stars
snowmelt-trout: rainbow-trout | frost
canoe-bass: largemouth-bass | bars
fiery-kokanee: brook-trout | warm
snow-puff: puffer_7 | frost
ranger-perch: sauger | bars
pinecone-puffer: porcupine_11 | ribs
moonlit-muskie: muskellunge | moon
cave-lamprey: loach_0 | ink
wildflower-grayling: grayling | petals
mistveil-whitefish: lake-whitefish | mist
campfire-trout: brown-trout | warm
loon-pike: chain-pickerel | spots
timber-salmon: coho-salmon | bars
antler-sturgeon: lake-sturgeon | tall=1.2 mottle
crystal-pike: northern-pike | crystal
iceberg-bass: smallmouth-bass | crystal
thunderhead-trout: lake-trout | bolt
echo-muskie: muskellunge | waves glow
sunflare-trout: brown-trout | rays
shooting-star-char: brook-trout | stars
copperleaf-sturgeon: lake-sturgeon | tall=1.2 two
howling-pike: northern-pike | moon
avalanche-char: coho-salmon | frost
aurora-eel: loach_0 | wave=10 aurora glow
old-mossback: tilapia | mottle halo
summit-salmon: coho-salmon | sunset halo
bigfoot-bass: largemouth-bass | tall=1.12 mottle halo
yeti-carp: common-carp | frost halo
puddle-pup: porcupine_3 | dew
tiny-tadfin: mosquitofish | spots
button-minnow: fathead-minnow | buttons
speckled-dace: roach | speckle
twig-goby: darter210 | mottle
sprig-shiner: golden-shiner | two
bubblegum-guppy: betta_1 | shine
rainy-day-carp: common-carp | dew
lucky-clover-bream: tilapia | spots
polka-puffer: boxfish_0 | keep
rainbow-ribbonfish: goby_2 | rainbow
watermelon-wrasse: wrasse_4 | melon
cinnamon-swirl-koi: koi | waves
peppermint-pike: chain-pickerel | mint
prism-angelfish: seaangel_11 | rainbow
nebula-betta: betta_1 | stars two
sleepy-slothfish: filefish_10 | halo
moonscale: surgeon_11 | tall=1.15 moon halo
"""


def rgb(code: str) -> np.ndarray:
    return np.array([int(code[i:i + 2], 16) for i in (1, 3, 5)], "f")


def smooth(low: float, high: float, value: np.ndarray) -> np.ndarray:
    t = np.clip((value - low) / (high - low), 0, 1)
    return t * t * (3 - 2 * t)


def noise(rng: np.random.Generator, shape: tuple[int, int], size: float) -> np.ndarray:
    """Soft blobs about `size` pixels wide, 0 to 1."""
    field = ndimage.gaussian_filter(rng.standard_normal(shape).astype("f"), size / 2.5, mode="wrap")
    return ndimage.gaussian_filter(np.argsort(np.argsort(field.ravel())).reshape(shape).astype("f") / field.size, 1)


def dots(rng: np.random.Generator, alpha: np.ndarray, count: int, low: float, high: float, inside: float = 5) -> np.ndarray:
    """Round marks spread over the body: 0 to 1 for each pixel."""
    deep = ndimage.distance_transform_edt(alpha > 128)
    out = np.zeros(alpha.shape, "f")
    ys, xs = np.nonzero(deep > inside)
    yy, xx = np.mgrid[:alpha.shape[0], :alpha.shape[1]]
    kept: list[tuple[float, float, float]] = []
    for _ in range(count * 12):
        if len(kept) >= count or not len(ys):
            break
        i = rng.integers(len(ys))
        r = rng.uniform(low, high)
        if all((xs[i] - x) ** 2 + (ys[i] - y) ** 2 > (r + s) ** 2 * 1.9 for x, y, s in kept):
            kept.append((xs[i], ys[i], r))
            out = np.maximum(out, np.clip(r + 0.7 - np.hypot(xx - xs[i], yy - ys[i]), 0, 1))
    return out


def rainbow(t: np.ndarray, stops: tuple[str, ...]) -> np.ndarray:
    at = np.linspace(0, 1, len(stops))
    return np.stack([np.interp(t, at, [rgb(s)[c] for s in stops]) for c in range(3)], -1)


def base(folder: Path, name: str) -> Image.Image:
    own = FISH / f"{name}.webp"
    picture = Image.open(folder / f"{name}.webp" if (folder / f"{name}.webp").exists() else own).convert("RGBA")
    mirrored, turn = POSE.get(name, (False, 0))
    if mirrored:
        picture = picture.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    if turn:
        picture = picture.rotate(turn, Image.Resampling.BICUBIC, expand=True)
    return picture.crop(picture.getchannel("A").point(lambda a: 255 * (a > 60)).getbbox())


def make(folder: Path, row: dict, source: str, looks: list[str]) -> Image.Image:
    size = {k: float(v) for k, v in (each.split("=") for each in looks if "=" in each)}
    marks = [each for each in looks if "=" not in each]
    picture = base(folder, source)
    k = SIDE / picture.width
    picture = picture.resize((SIDE, max(1, round(picture.height * k * size.get("tall", 1)))), Image.Resampling.LANCZOS)
    pad = 26
    wide = Image.new("RGBA", (picture.width + pad * 2, picture.height + pad * 2 + 20))
    wide.paste(picture, (pad, pad + 10))
    pixels = np.asarray(wide)
    if "wave" in size:  # a bend through the body, more toward the tail
        yy, xx = np.mgrid[:pixels.shape[0], :pixels.shape[1]].astype("f")
        along = (xx - pad) / SIDE
        lift = size["wave"] * np.sin(along * 7.5) * np.clip(along * 1.6, 0.1, 1)
        pixels = np.stack([ndimage.map_coordinates(pixels[..., c], [yy + lift, xx], order=1) for c in range(4)], -1)
    alpha = pixels[..., 3]
    body = alpha > 128
    real = pixels[..., :3].astype("f")
    high, long = alpha.shape
    rng = np.random.default_rng(sum(ord(c) * (i + 1) for i, c in enumerate(row["id"])))
    yy, xx = np.mgrid[:high, :long].astype("f")
    along = np.clip((xx - pad) / SIDE, 0, 1)
    top = np.argmax(body, 0)
    deep = np.maximum(1, body.sum(0))
    down = np.clip((yy - top) / deep, 0, 1)  # 0 along the back, 1 along the belly
    edge = ndimage.distance_transform_edt(body)

    light = real @ np.array([0.3, 0.55, 0.15], "f")
    low, mid, most = np.percentile(light[body], (3, 50, 98))
    tone = np.interp(light, (low, mid, most), (0.0, 0.52, 1.0)).astype("f")
    paint, fin = rgb(row["body"]), rgb(row["fin"])
    if row["color"] == "koi":
        paint, fin = rgb("#f7efe4"), rgb("#e8502e")
    elif row["color"] in ("snow", "silver"):
        paint, fin = paint * 0.86, fin * 0.8
    fins = np.clip(smooth(0.72, 0.97, along) * 0.8 + (1 - smooth(2, 11, edge)) * 0.45, 0, 0.9)[..., None]
    if "two" in marks:
        fins = np.clip(fins + smooth(0.35, 0.75, along)[..., None], 0, 1)
    colour = paint * (1 - fins) + fin * fins
    pale = colour + (np.array([255, 250, 240], "f") - colour) * 0.55

    def over(new: np.ndarray, share: np.ndarray | float) -> None:
        nonlocal colour
        share = share if np.isscalar(share) else share[..., None]
        colour = colour * (1 - share) + new * share

    if "aurora" in marks:
        over(rainbow(np.clip(along + (noise(rng, alpha.shape, 90) - 0.5) * 0.35, 0, 1),
                     ("#7ff0b8", "#3fd0d8", "#6a7bf0", "#c06af0")), 0.9)
    if "rainbow" in marks:
        over(rainbow(along, ("#ff5a5a", "#ffb03a", "#f6e455", "#58d07a", "#4aa8f0", "#a56af0")), 0.92)
    if "sunset" in marks:
        over(rainbow(down, ("#6a4a9a", "#f0608a", "#ff9a4a", "#ffe08a")), 0.85)
    if "melon" in marks:
        over(rainbow(down, ("#2f8a44", "#7cc86a", "#f4f0d8", "#ee4a5a", "#f0606a")), 0.95)
    if "koi" in marks or "koi2" in marks:
        over(fin if "koi" in marks else rgb("#e8902a"), smooth(0.60, 0.66, noise(rng, alpha.shape, 80)))
        if "koi2" in marks:
            over(rgb("#2a2a30"), smooth(0.80, 0.84, noise(rng, alpha.shape, 44)) * 0.9)
    if "warm" in marks:
        over(rainbow(along, ("#ffd05a", "#ff8a3a", "#e0402a", "#8a2020")), 0.8)
    if "tail" in marks or "band" in marks:
        where = smooth(0.62, 0.8, along) if "tail" in marks else smooth(0.40, 0.43, along) * (1 - smooth(0.56, 0.59, along))
        over(fin * 0.9, where)
    if "cap" in marks:
        over(rgb("#6a4526"), 1 - smooth(0.34, 0.40, down))
    if "mint" in marks:
        over(rgb("#d83048"), smooth(-0.1, 0.25, np.sin(along * 44 + down * 3)))
        colour = colour * 0.6 + np.where(np.sin(along * 44 + down * 3)[..., None] > 0.05, rgb("#d83048"), rgb("#ffffff")) * 0.4
    if "bars" in marks or "ribs" in marks:
        wave = np.sin(along * (40 if "bars" in marks else 30) + np.sin(down * 3) * 0.6)
        over(fin * (0.55 if "bars" in marks else 0.8), smooth(0.35, 0.75, wave) * (0.62 if "bars" in marks else 0.5))
    if "waves" in marks:
        over(fin * 0.8, smooth(0.2, 0.7, np.sin(np.hypot(along - 0.45, (down - 0.5) * 0.35) * 70)) * 0.6)
    if "trellis" in marks:
        cross = np.maximum(np.sin(along * 60 + down * 7), np.sin(along * 60 - down * 7))
        over(rgb("#3f8f5f"), smooth(0.93, 0.98, cross) * 0.75)
    if "rays" in marks:
        spin = np.sin(np.arctan2(down - 0.5, (along - 0.42) * 2.4) * 14)
        over(pale, smooth(0.1, 0.6, spin) * 0.55)
    if "mottle" in marks:
        over(fin * 0.62, smooth(0.58, 0.70, noise(rng, alpha.shape, 24)) * 0.55)
    if "patch" in marks:
        for code in ("#b5683a", "#5a7a8a", "#d8b04a"):
            over(rgb(code), smooth(0.80, 0.82, noise(rng, alpha.shape, 60)) * 0.8)
    if "ink" in marks:
        over(rgb("#c9cce8"), smooth(0.72, 0.80, noise(rng, (high, long), 30) * 0.5 + 0.5 * noise(rng, alpha.shape, 90)) * 0.8)
    if "melon" in marks:
        over(rgb("#2a1a1a"), dots(rng, np.where(down > 0.45, alpha, 0), 22, 1.6, 2.4))
    if "spots" in marks:
        over(fin * 0.55, dots(rng, alpha, 38, 2.5, 6) * 0.75)
    if "speckle" in marks:
        over(fin * 0.4, dots(rng, alpha, 130, 0.9, 2.0) * 0.8)
    if "buttons" in marks:
        ring = dots(rng, alpha, 9, 6, 8, 9)
        over(rgb("#fff6e0"), ring)
        over(fin * 0.6, dots(rng, np.where(ring > 0, 255, 0), 18, 1.0, 1.5, 3))
    if "berries" in marks:
        over(rgb("#ff3b4a"), dots(rng, alpha, 26, 2.5, 4.5))

    dark = np.minimum(colour * 0.26, 70)
    pale = colour + (np.array([255, 252, 244], "f") - colour) * 0.62
    t = tone[..., None]
    out = np.where(t < 0.5, dark + (colour - dark) * (t / 0.5) ** 0.85, colour + (pale - colour) * (np.maximum(t - 0.5, 0) / 0.5) ** 1.3)
    # what the real fish's own markings differ in colour from its average stays, softly
    own = real - light[..., None]
    out += (own - own[body].mean(0)) * (0.75 if "keep" in marks else 0.4)
    cold = np.array([236, 246, 255], "f")
    if "soft" in marks or "mist" in marks:
        out += (np.array([250, 246, 238], "f") - out) * 0.35
    if "frost" in marks:
        rime = np.clip(1 - smooth(1, 16, edge) + smooth(0.68, 0.85, noise(rng, alpha.shape, 9)) * 0.6, 0, 1)
        out += (cold - out) * (rime * 0.5)[..., None]
    if "crystal" in marks:
        facets = np.floor(noise(rng, alpha.shape, 34) * 7) / 7
        out = out * (0.72 + 0.5 * facets)[..., None] + np.array([14, 26, 40], "f")
        out += (cold - out) * (smooth(0.9, 1, tone) * 0.8)[..., None]
    if "shine" in marks:
        out += (np.exp(-((down - 0.30) / 0.09) ** 2) * 70 * body)[..., None]
    if "bolt" in marks:
        zig = np.abs(down - 0.45 - 0.14 * (np.abs(((along * 9) % 2) - 1) * 2 - 1))
        out += (rgb("#fff3a0") - out) * ((1 - smooth(0.02, 0.06, zig)) * smooth(0.14, 0.2, along) * (1 - smooth(0.8, 0.86, along)))[..., None]
    bright = np.zeros((high, long, 3), "f")

    def lamps(marked: np.ndarray, code: str, halo: float) -> None:
        nonlocal out, bright
        out += (rgb("#fffbe0") - out) * marked[..., None]
        bright += ndimage.gaussian_filter(marked, halo)[..., None] * rgb(code) * halo * 0.9

    lit = "#e8ff9a" if row["color"] in ("lime", "leaf", "moss", "teal") else "#ffd27a" if row["color"] in (
        "gold", "amber", "ember", "coral", "sand", "cocoa") else "#b8d8ff"
    if "glow" in marks:
        line = np.zeros(alpha.shape, "f")
        for n in range(11):
            x = pad + SIDE * (0.2 + 0.062 * n)
            column = int(x)
            line = np.maximum(line, np.clip(3.6 - np.hypot(xx - x, yy - (top[column] + deep[column] * 0.46)), 0, 1))
        lamps(line * body, lit, 6)
    if "lamps" in marks:
        lamps(dots(rng, alpha, 26, 2.2, 3.6, 8), "#ffc860", 3.5)
    if "stars" in marks:
        lamps(dots(rng, alpha, 70, 0.7, 2.2, 3), "#cfc4ff", 3)
    if "dew" in marks:
        drops = dots(rng, alpha, 26, 3, 6, 7)
        out += (np.array([255, 255, 255], "f") - out) * (drops * 0.42)[..., None]
        shifted = ndimage.shift(ndimage.binary_erosion(drops > 0.5, iterations=2).astype("f"), (-1.5, -1.5), order=1)
        out += (255 - out) * (shifted * 0.7)[..., None]
    if "moon" in marks:
        out += (np.array([232, 238, 255], "f") - out) * ((1 - smooth(0.0, 0.4, down)) * 0.35)[..., None]
        ring = np.clip(15 - np.hypot(xx - pad - SIDE * 0.5, yy - high * 0.5), 0, 1)
        bite = np.clip(14 - np.hypot(xx - pad - SIDE * 0.5 - 7, yy - high * 0.5 + 3), 0, 1)
        lamps(np.clip(ring - bite, 0, 1) * body, "#cfe0ff", 1.5)
    if "petals" in marks:
        blossoms(out, rng, edge, xx, yy)
    out = np.clip(out + bright * body[..., None], 0, 255)
    done = Image.fromarray(np.dstack([out, alpha.astype("f")]).astype("u1"), "RGBA")
    if "halo" in marks:  # the legendary ones shine all round
        glow = Image.fromarray(alpha).filter(ImageFilter.GaussianBlur(9)).point(lambda a: min(150, int(a * 0.9)))
        behind = Image.new("RGBA", done.size, (*(int(v) for v in rgb(lit)), 0))
        behind.putalpha(glow)
        done = Image.alpha_composite(behind, done)
    done = done.crop(done.getchannel("A").point(lambda a: 255 * (a > 12)).getbbox())
    done.thumbnail((SIDE, SIDE), Image.Resampling.LANCZOS)
    return done


def blossoms(out: np.ndarray, rng: np.random.Generator, edge: np.ndarray, xx: np.ndarray, yy: np.ndarray) -> None:
    """Five-petalled flowers over the body, each with a warm heart."""
    ys, xs = np.nonzero(edge > 8)
    kept: list[tuple[int, int]] = []
    for _ in range(300):
        i = rng.integers(len(ys))
        if len(kept) >= 11:
            break
        if all((xs[i] - x) ** 2 + (ys[i] - y) ** 2 > 28 ** 2 for x, y in kept):
            kept.append((int(xs[i]), int(ys[i])))
            far = np.hypot(xx - xs[i], yy - ys[i])
            turn = rng.uniform(0, 6)
            petal = np.clip(rng.uniform(7, 10) * (0.70 + 0.30 * np.cos(np.arctan2(yy - ys[i], xx - xs[i]) * 5 + turn)) - far, 0, 1)
            out += (rgb("#fff0f4") - out) * (petal * 0.92)[..., None]
            out += (rgb("#f07a94") - out) * np.clip(2.6 - far, 0, 1)[..., None]


def main() -> None:
    from sprigcast import pond_fish

    folder, target = Path(sys.argv[1]), Path(sys.argv[2])
    target.mkdir(parents=True, exist_ok=True)
    rows = {row["id"]: row for row in pond_fish.fish_rows()}
    made = {}
    for line in MADE.strip().splitlines():
        name, _, rest = line.partition(":")
        source, _, looks = rest.partition("|")
        made[name] = (source.strip(), looks.split())
    assert set(made) == set(rows), set(made) ^ set(rows)
    for name in sys.argv[3:] or made:
        make(folder, rows[name], *made[name]).save(target / f"{name}.webp", quality=86, method=6)


if __name__ == "__main__":
    main()
