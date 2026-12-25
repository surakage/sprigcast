"""gameclip.py <out.mp4> <frames dir>:<critter> [...]: idle, jump, wave and sleep shown the way the games play them
(chat_walkers.pose and critter_catch._standing), not as plain loops: the idle's first 8 pictures as a slow breath, then
the look-about and the blink; the jump with the height the game adds; the wave and the sleep with their looped parts."""
import glob, math, subprocess, sys
import numpy as np
from PIL import Image, ImageDraw, ImageFont

out, pairs = sys.argv[1], [a.split(":") for a in sys.argv[2:]]
FPS = 24


def idle(breath_hold, step, look_hold):
    """breaths, a look-about, breaths, a blink: (move, picture, lift, how many clip frames it stays)."""
    breath = [("idle", i, 0, breath_hold) for i in range(0, 8, step)]
    return breath * 2 + [("idle", i, 0, look_hold) for i in range(8, 24)] + breath + [("idle", 24, 0, 3)] + breath


PARTS = [
    ("idle, as Chat Walkers plays it", idle(12, 2, 2)),  # 2 pictures a second, every other picture
    ("idle, as Critter Catch plays it", idle(7, 1, 2)),  # 8 pictures over 2.2 seconds
    ("jump (the game adds the height)", [("jump", i, 70 * math.sin(math.pi * (i - 3.5) / 8) if 4 <= i <= 11 else 0, 2) for i in range(16)] * 2),
    ("wave", [("wave", i, 0, 2) for i in [0, 1, 2, 3] + list(range(4, 16)) * 2 + [3, 2, 0]]),
    ("sleep", [("sleep", i, 0, 3) for i in range(4)] + [("sleep", i, 0, 12) for i in (4, 6, 8, 10)] * 3),
]
pics = {}


def pic(d, name, mv, i):
    k = (name, mv, i)
    if k not in pics:
        pics[k] = Image.open(f"{d}/{name}-{mv}-{i:02d}.png").convert("RGBA")
    return pics[k]


w, h = pic(pairs[0][0], pairs[0][1], "idle", 0).size
W, H = w * len(pairs), h + 56
card = Image.new("RGB", (W, H), "#d6dccf")
g = ImageDraw.Draw(card)
for y in range(H):
    k = max(0.0, (y - h * .62) / (H - h * .62))
    g.line([(0, y), (W, y)], fill=tuple(int(a + (b - a) * k) for a, b in zip((214, 220, 207), (190, 199, 186))))
font, small = ImageFont.load_default(size=30), ImageFont.load_default(size=22)
ff = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
                       "-c:v", "libx264", "-crf", "19", "-pix_fmt", "yuv420p", out], stdin=subprocess.PIPE)
for label, steps in PARTS:
    for mv, i, lift, hold in steps:
        fr = card.copy()
        for k, (d, name) in enumerate(pairs):
            p = pic(d, name, mv, i)
            fr.paste(p, (k * w, -round(lift)), p)
        dr = ImageDraw.Draw(fr)
        dr.text((W / 2, H - 30), label, font=font, fill="#33403a", anchor="mm")
        for k, (_d, name) in enumerate(pairs):
            dr.text((k * w + 18, 14), name.capitalize(), font=small, fill="#5a6a62")
        b = np.asarray(fr).tobytes()
        for _ in range(hold):
            ff.stdin.write(b)
ff.stdin.close()
ff.wait()
print(out)
