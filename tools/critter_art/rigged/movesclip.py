"""movesclip.py <frames dir> <critter> <out.mp4>: the 13 Chat Walkers moves one after another, each with its label."""
import glob, subprocess, sys
from PIL import Image, ImageDraw, ImageFont
d, name, out = sys.argv[1:4]
W, H = Image.open(sorted(glob.glob(f"{d}/{name}-idle-*.png"))[0]).size
W2, H2 = W + W % 2, H + H % 2
ff = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W2}x{H2}", "-r", "12", "-i", "-", "-pix_fmt", "yuv420p", "-crf", "18", out], stdin=subprocess.PIPE)
font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", max(16, H // 20))
names = {"idle": "Standing", "walk": "Walk", "run": "Run", "jump": "Jump", "wave": "Wave", "cheer": "Cheer", "dance": "Dance", "guard": "Guard", "punch": "Attack", "dodge": "Dodge", "hit": "Hit", "ko": "Knocked out", "sleep": "Sleep"}
for mv, label in names.items():
    fs = sorted(glob.glob(f"{d}/{name}-{mv}-*.png"))
    for r in range(1 if mv in ("ko", "idle", "dance") else 3 if len(fs) < 12 else 2):
        for f in fs:
            bg = Image.new("RGBA", (W2, H2), "#2c3442")
            bg.alpha_composite(Image.open(f).convert("RGBA"))
            ImageDraw.Draw(bg).text((W // 28, H // 26), label, fill="#e8eef6", font=font)
            ff.stdin.write(bg.convert("RGB").tobytes())
ff.stdin.close()
ff.wait()
