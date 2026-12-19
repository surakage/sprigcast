"""Draw the 24/7 garden's pictures: the background (1280x720) and the SprigCast feature slides."""
import random
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

out = Path(sys.argv[1])
fonts = Path(sys.argv[2])
art = Path(sys.argv[3])
(out / "slides").mkdir(parents=True, exist_ok=True)
W, H = 1280, 720


def font(weight, size):
    return ImageFont.truetype(str(fonts / f"Nunito-{weight}.ttf"), size)


# ---- background: dusk rainforest ---------------------------------------------------------------------------
top, bottom = (12, 34, 44), (20, 62, 48)
bg = Image.new("RGB", (W, H))
px = ImageDraw.Draw(bg)
for y in range(H):
    t = y / (H - 1)
    px.line([(0, y), (W, y)], fill=tuple(int(a + (b - a) * t) for a, b in zip(top, bottom)))
bg = bg.convert("RGBA")
rng = random.Random(7)
glow = Image.new("RGBA", (W // 4, H // 4), (0, 0, 0, 0))
g = ImageDraw.Draw(glow)
for _ in range(26):  # soft bokeh, drawn at quarter size and blurred
    x, y, r = rng.randrange(0, W // 4), rng.randrange(0, H // 4), rng.randrange(4, 16)
    g.ellipse([x - r, y - r, x + r, y + r], fill=(120, 230, 170, rng.randrange(18, 45)))
glow = glow.filter(ImageFilter.GaussianBlur(4)).resize((W, H), Image.BILINEAR)
bg.alpha_composite(glow)
hills = Image.new("RGBA", (W, H), (0, 0, 0, 0))
h = ImageDraw.Draw(hills)
h.polygon([(0, 600), (220, 560), (480, 590), (760, 548), (1040, 580), (1280, 556), (1280, 720), (0, 720)],
          fill=(10, 40, 30, 255))
h.polygon([(0, 640), (300, 618), (640, 646), (980, 620), (1280, 640), (1280, 720), (0, 720)], fill=(7, 28, 22, 255))
bg.alpha_composite(hills)
f = ImageDraw.Draw(bg)
for _ in range(40):  # fireflies
    x, y = rng.randrange(20, W - 20), rng.randrange(120, 600)
    f.ellipse([x - 2, y - 2, x + 2, y + 2], fill=(236, 255, 170, rng.randrange(120, 230)))
sloth = Image.open(art / "sloth-napping.png").convert("RGBA")
sloth.thumbnail((560, 380), Image.LANCZOS)
bg.alpha_composite(sloth, (40, 190))
d = ImageDraw.Draw(bg)
d.text((48, 40), "SlothBloom Lofi Garden", font=font("ExtraBold", 50), fill=(240, 255, 246))
d.text((52, 104), "24/7 chill beats  ·  streamed with SprigCast", font=font("SemiBold", 24), fill=(191, 233, 208))
bg.convert("RGB").save(out / "background.png")

# ---- slides: one feature each (words from sprigcast.slothbloom.com) ----------------------------------------
SW, SH = 560, 340
slides = [
    ("This stream runs on SprigCast", "A free, open-source streaming and recording app for Windows, Mac and Linux. "
     "This whole garden, from the music to the walking critters, is SprigCast."),
    ("Horizontal and vertical at once", "One show draws a 16:9 and a 9:16 canvas side by side. Every place you "
     "stream to, and every recording, picks its shape."),
    ("Multistreaming built in", "Twitch, YouTube, Kick, TikTok, X and custom servers at once. Streams that want "
     "the same picture share one encoder."),
    ("Chat in one place", "Twitch, YouTube and Kick chat in one panel. Reply on Twitch, hide bots, and show chat "
     "on your stream."),
    ("Walk with us!", "Type in chat and your Village Critter walks the garden.\n!jump  !wave  !dance  !sleep  "
     "!walker"),
    ("Play for points", "Chat earns points. Try your luck:\n!points  !slots  !roulette  !coinflip  !duel  !pot"),
    ("Light on your PC", "Built to run next to your game and your bots. Captures, pages and plugins run in "
     "helpers, so one failing doesn't take the app down."),
    ("Bring your scenes", "Import scene collections from OBS, Streamlabs and Meld. Pack a garden and its files "
     "into one .sprigpack to share it."),
    ("Get SprigCast free", "No accounts, ads or tracking.\nsprigcast.slothbloom.com"),
]


def wrap(draw, text, fnt, width):
    lines = []
    for para in text.split("\n"):
        line = ""
        for word in para.split(" "):
            test = f"{line} {word}".strip()
            if draw.textlength(test, font=fnt) <= width:
                line = test
            else:
                lines.append(line)
                line = word
        lines.append(line)
    return lines


for n, (title, body) in enumerate(slides, 1):
    card = Image.new("RGBA", (SW, SH), (0, 0, 0, 0))
    c = ImageDraw.Draw(card)
    c.rounded_rectangle([0, 0, SW - 1, SH - 1], 28, fill=(14, 19, 17, 225), outline=(47, 174, 107, 255), width=3)
    c.text((34, 26), "SPRIGCAST", font=font("ExtraBold", 18), fill=(79, 216, 143))
    tf = font("ExtraBold", 34)
    y = 56
    for line in wrap(c, title, tf, SW - 68):
        c.text((34, y), line, font=tf, fill=(255, 255, 255))
        y += 42
    y += 10
    bf = font("SemiBold", 23)
    for line in wrap(c, body, bf, SW - 68):
        c.text((34, y), line, font=bf, fill=(191, 233, 208))
        y += 32
    assert y < SH - 40, title
    c.text((34, SH - 44), "sprigcast.slothbloom.com", font=font("Bold", 18), fill=(255, 95, 162))
    card.save(out / "slides" / f"{n:02d}.png")
print("ok", len(slides))
