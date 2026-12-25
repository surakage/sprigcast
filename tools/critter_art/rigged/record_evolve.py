"""record_evolve.py <out.mp4>: the real Chat Walkers plugin drawing partners that grow into their next form.
PAIRS=1:2,4g:5 (old:new numbers, g = Glimmer), SIZE=200."""
import os, random, subprocess, sys, tempfile
from pathlib import Path
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import numpy as np
from PySide6.QtWidgets import QApplication
app = QApplication([])
from sprigcast import plugin_store, community
from sprigcast.core import drawn
tmp = Path(tempfile.mkdtemp())
plugin = next(p for p in plugin_store.catalog() if p.id == "chat_walkers")
assert plugin_store.install(tmp / "plugins", plugin) is None
cw = sys.modules["sprigcast_plugin_chat_walkers"]
cw.PICKS = cw.Picks(tmp / "walkers.json"); cw.JOURNALS = cw.Journals(tmp / "cc.json")
community.say = lambda *a, **k: None
cw.crown_holder = lambda now=None: ""
drawn.wanted = lambda: False
s = {**cw.ChatWalkersSource.defaults, "size": int(os.environ.get("SIZE", "200"))}
cw.needs_partner = lambda key, settings: False
crowd = cw.Crowd()
rnd = random.Random(2)
pairs = [p.split(":") for p in os.environ.get("PAIRS", "1:2,4g:5").split(",")]
W, H, FPS = 1280, 720, 30
ws = []
for i, (old, new) in enumerate(pairs):
    w = crowd.come(f"twitch:{i}", ("Fern", "Hoot", "Moss", "Wren")[i], 0.0, s, rnd)
    w.glimmer = old.endswith("g"); w.num = int(old.rstrip("g")); w.new = int(new)
    w.x, w.heading, w.state, w.started, w.until = W * (i + 1) / (len(pairs) + 1), 1 if i % 2 == 0 else -1, "idle", 0.0, 1e9
    ws.append(w)
ff = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "bgra", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
                       "-pix_fmt", "yuv420p", "-crf", "18", sys.argv[1]], stdin=subprocess.PIPE)
bg = np.zeros((H, W, 4), np.float32); bg[...] = (0x42, 0x34, 0x2c, 255)
now = 10.0
def show(seconds):
    global now
    for _ in range(int(seconds * FPS)):
        p = np.asarray(cw.paint_walkers(ws, s, now, W, H), np.float32).reshape(H, W, 4)
        out = bg.copy(); out[..., :3] = np.clip(p[..., :3] + bg[..., :3] * (1 - p[..., 3:4] / 255), 0, 255)
        ff.stdin.write(out.astype(np.uint8).tobytes()); now += 1 / FPS
show(1.2)
for w in ws:
    w.grew_from, w.num, w.grew_at = w.num, w.new, now
show(cw.GROW_S + 1.6)
ff.stdin.close(); ff.wait()
print("frames", round((now - 10) * FPS))
