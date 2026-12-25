"""clip.py <out.mp4> <frames dir>:<critter> [<frames dir>:<critter> ...]: every move of one family side by side on a soft
card, each move named and played twice (the knockout once, with the preview dust made on a copy by ko_dust_juno.py)."""
import glob, os, shutil, subprocess, sys, tempfile
import numpy as np
from PIL import Image, ImageDraw, ImageFont

MOVES = tuple(os.environ.get("MOVES", "walk,run,punch,ko").split(","))
NAMES = dict(punch="attack", ko="knockout", guard="guard", hit="hit")
out, pairs = sys.argv[1], [a.split(":") for a in sys.argv[2:]]
HERE = os.path.dirname(os.path.abspath(__file__))
tmp = tempfile.mkdtemp()
sets = []
for d, name in pairs:
    t = f"{tmp}/{name}"
    os.makedirs(t)
    for f in glob.glob(f"{d}/{name}-ko-*.png"):
        shutil.copy(f, t)
    subprocess.run([sys.executable, f"{HERE}/ko_dust.py", t, name], check=True)
    sets.append((d, name, t))
w, h = Image.open(glob.glob(f"{pairs[0][0]}/{pairs[0][1]}-{MOVES[0]}-00.png")[0]).size
W, H = w * len(sets), h + 56
card = Image.new("RGB", (W, H), "#d6dccf")
g = ImageDraw.Draw(card)
for y in range(H):  # a soft floor
    k = max(0.0, (y - h * .62) / (H - h * .62))
    g.line([(0, y), (W, y)], fill=tuple(int(a + (b - a) * k) for a, b in zip((214, 220, 207), (190, 199, 186))))
font, small = ImageFont.load_default(size=30), ImageFont.load_default(size=22)
ff = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", "12", "-i", "-",
                       "-vf", "scale=iw*1.5:-2:flags=lanczos", "-c:v", "libx264", "-crf", "19", "-pix_fmt", "yuv420p", out], stdin=subprocess.PIPE)
for mv in MOVES:
    strips = []
    for d, name, t in sets:
        files = sorted(glob.glob(f"{t if mv == 'ko' else d}/{name}-{mv}-*.png"))
        strips.append([Image.open(f).convert("RGBA") for f in files])
    n = max(len(s) for s in strips)
    order = list(range(n)) * (1 if mv == "ko" else 2) + ([n - 1] * 6 if mv == "ko" else [])
    for i in order:
        fr = card.copy()
        for k, s in enumerate(strips):
            fr.paste(s[min(i, len(s) - 1)], (k * w, 0), s[min(i, len(s) - 1)])
        dr = ImageDraw.Draw(fr)
        dr.text((W / 2, H - 30), NAMES.get(mv, mv), font=font, fill="#33403a", anchor="mm")
        for k, (_d, name, _t) in enumerate(sets):
            dr.text((k * w + 18, 14), name.capitalize(), font=small, fill="#5a6a62")
        ff.stdin.write(np.asarray(fr).tobytes())
ff.stdin.close()
ff.wait()
print(out, os.path.getsize(out) // 1024, "KB")
