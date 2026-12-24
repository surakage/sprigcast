"""compose.py <renders folder> <out folder>: each scene on its painted backdrop, as Critter Memes' templates (480 px)."""
import math
import random
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

S = 960


def rgb(h):
    return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))


def fade(top, bottom, w=S, h=S):
    a, b = rgb(top), rgb(bottom)
    strip = Image.new("RGB", (1, h))
    for y in range(h):
        t = y / (h - 1)
        strip.putpixel((0, y), tuple(round(p + (q - p) * t) for p, q in zip(a, b)))
    return strip.resize((w, h))


def soft(im, r):
    return im.filter(ImageFilter.GaussianBlur(r))


def shadow(im, spots, dark=95):
    over = Image.new("L", im.size, 0)
    d = ImageDraw.Draw(over)
    for x, y, w, h in spots:
        d.ellipse((x - w, y - h, x + w, y + h), fill=dark)
    im.paste((24, 30, 44), mask=soft(over, 12))


def bush(d, x, y, r, c, seed=0, n=9):
    k = random.Random(seed)
    for _ in range(n):
        q = r * k.uniform(.45, .75)
        a, b = x + k.uniform(-r, r), y + k.uniform(-r * .45, r * .35)
        d.ellipse((a - q, b - q, a + q, b + q), fill=c)


def back():
    im = fade("#a9d8ee", "#e9f3da")
    d = ImageDraw.Draw(im)
    for i, (x, w, h, wall, roof) in enumerate(((60, 210, 300, "#f0d6b0", "#c4694f"), (330, 230, 350, "#dfe6d2", "#6f9a7c"),
                                              (640, 220, 310, "#f3c9a6", "#8a6f9e"), (900, 220, 360, "#e6dcc6", "#c98a4b"))):
        y = 690
        d.rectangle((x - w / 2, y - h, x + w / 2, y), fill=wall)
        d.polygon(((x - w * .62, y - h), (x, y - h - 150), (x + w * .62, y - h)), fill=roof)
        for dx in (-.24, .24):
            d.rounded_rectangle((x + w * dx - 26, y - h + 60, x + w * dx + 26, y - h + 130), 8, fill="#7fa9bd")
        d.rounded_rectangle((x - 30, y - 120, x + 30, y), 14, fill="#8a5a3c")
    for x, s in ((-10, 1), (190, 2), (480, 3), (770, 4), (985, 5)):
        bush(d, x, 690, 74, "#6fa866", s)
    d.rectangle((0, 700, S, S), fill="#d9c6a4")
    for y, c in ((760, "#cdb893"), (840, "#d2be9b")):
        d.rectangle((0, y, S, y + 12), fill=c)
    im = soft(im, 9)
    shadow(im, [(160, 780, 120, 19), (482, 762, 140, 18), (806, 746, 120, 17)])
    return im


def panel(a, b):
    im = fade(a, b)
    return im


def yell():
    im = fade("#d98f7c", "#c9786a")
    d = ImageDraw.Draw(im)
    d.rectangle((0, 760, S, S), fill="#8a5b48")
    d.rounded_rectangle((60, 150, 330, 470), 16, fill="#f2e3c8")
    d.rounded_rectangle((80, 170, 310, 450), 8, fill="#9fd0e6")
    d.rectangle((188, 170, 202, 450), fill="#f2e3c8")
    d.rectangle((520, 0, S, S), fill="#8fb0a4")
    d.rectangle((520, 760, S, S), fill="#6b5548")
    for x in range(520, S, 58):
        d.rectangle((x, 0, x + 27, 760), fill="#99bbae")
    d.rounded_rectangle((640, 150, 860, 330), 10, fill="#d9a55e")
    d.rectangle((658, 168, 842, 312), fill="#f3ead2")
    im = soft(im, 5)
    d = ImageDraw.Draw(im)
    d.rectangle((514, 0, 524, S), fill="#fbf6ea")
    shadow(im, [(290, 762, 190, 24), (840, 905, 290, 20)])
    return im


def buttons():
    im = fade("#33465c", "#1f2c3d")
    d = ImageDraw.Draw(im)
    k = random.Random(4)
    for x in range(30, S, 150):
        d.rounded_rectangle((x, 90, x + 120, 560), 14, fill="#3e556f")
        for y in range(120, 530, 58):
            for q in range(3):
                d.ellipse((x + 16 + q * 34, y, x + 38 + q * 34, y + 22), fill=k.choice(("#ffcf5e", "#6fe0b0", "#ff8a7a", "#54708d", "#54708d", "#54708d")))
    return soft(im, 9)


def mind():
    im = fade("#9fd6f2", "#e4f4e4")
    d = ImageDraw.Draw(im)
    for x, y, r, c, s in ((60, 330, 150, "#6fae74", 1), (300, 370, 120, "#83bd7b", 2), (690, 350, 130, "#79b577", 3), (930, 310, 160, "#68a86e", 4)):
        d.rectangle((x - 16, y, x + 16, 660), fill="#8a6a4d")
        bush(d, x, y, r, c, s, 12)
    d.rectangle((0, 620, S, S), fill="#8fc77a")
    d.polygon(((0, 800), (S, 720), (S, S), (0, S)), fill="#d8c7a6")
    im = soft(im, 9)
    return im


def boat():
    im = fade("#4a5a78", "#93a9bd")
    d = ImageDraw.Draw(im)
    for x, y, r, c, s in ((120, 90, 150, "#39465f", 1), (420, 60, 170, "#435271", 2), (740, 90, 170, "#37445c", 3), (960, 70, 130, "#435271", 4)):
        bush(d, x, y, r, c, s, 12)
    d.rectangle((0, 610, S, S), fill="#5f93b4")
    for y in range(630, 760, 34):
        d.rectangle((0, y, S, y + 6), fill="#78a9c6")
    im = soft(im, 9)
    d = ImageDraw.Draw(im)
    d.line(((812, 190), (770, 300), (822, 300), (776, 430)), fill="#fff2b0", width=11, joint="curve")
    im = soft(im, 1.5)
    return im


def rain(im, t=0.0):
    over = Image.new("RGBA", im.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(over)
    k = random.Random(8)
    for _ in range(95):
        x, y, n = k.uniform(0, S), k.uniform(0, 640), k.uniform(18, 40)
        y = (y + t * 1280) % 640  # (twice down the sky in one loop)
        d.line((x, y, x - n * .28, y + n), fill=(225, 240, 255, 120), width=3)
    im.alpha_composite(over)


def twinkle(im, spots):
    """Four-pointed sparkles round something shiny."""
    d = ImageDraw.Draw(im)
    for x, y, r in spots:
        for k, c in ((1.0, "#5a3d10"), (.72, "#fffbe0")):
            d.polygon([(x + math.sin(i * math.pi / 4) * r * k * (1 if i % 2 == 0 else .30),
                        y - math.cos(i * math.pi / 4) * r * k * (1 if i % 2 == 0 else .30)) for i in range(8)], fill=c)


def put(im, cut):
    im = im.convert("RGBA")
    im.alpha_composite(Image.open(cut).convert("RGBA").resize((S, S), Image.Resampling.LANCZOS))
    return im


def main(cuts, out):
    out.mkdir(parents=True, exist_ok=True)
    made = {}
    for name in ("back", "yell", "buttons", "mind", "boat"):
        made[name] = put(globals()[name](), cuts / f"{name}.png")
    rain(made["boat"])
    twinkle(made["back"], ((52, 392, 34), (262, 408, 26), (318, 480, 18)))
    for name in MOVES:
        at = sorted(cuts.glob(f"{name}-*.png"))
        frames = []
        for i, cut in enumerate(at):
            im = put(globals()[name](), cut)
            if name == "boat":
                rain(im, i / len(at))
            frames.append(im.convert("RGB").resize((320, 320), Image.Resampling.LANCZOS))
        if frames:
            frames[0].save(out / f"critter-{name}-alive.webp", save_all=True, append_images=frames[1:], loop=0,
                           duration=MOVES[name] // len(at), quality=55, method=6)
    two = Image.new("RGB", (S, S), "#fbf6ea")
    for name, y, colours in (("no", 0, ("#f0a58c", "#e78f78")), ("yes", 484, ("#b9dc96", "#9fcd80"))):
        im = put(panel(*colours), cuts / f"{name}.png").convert("RGB")
        two.paste(im.crop((0, TOP[name], S, TOP[name] + 476)), (0, y))
    made["noyes"] = two
    for name, im in made.items():
        im.convert("RGB").resize((480, 480), Image.Resampling.LANCZOS).save(out / f"critter-{name}.webp", quality=82, method=6)
        im.convert("RGB").save(out / f"{name}.png")


MOVES = {"boat": 2400, "yell": 1500, "buttons": 3000}  # how long each loop is, in thousandths
TOP = {"no": 75, "yes": 200}
if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
