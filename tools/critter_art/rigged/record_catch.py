"""record_catch.py <out.mp4>: the real Critter Catch plugin with Pilfurr on its stage: it appears, stands, calls. Every
frame is the plugin's own source.video_frame()."""
import os, random, subprocess, sys, tempfile, time
from pathlib import Path
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import numpy as np
from PySide6.QtWidgets import QApplication
app = QApplication([])
from sprigcast import plugin_store
from sprigcast.core import painted
from sprigcast.core.source import create_source
painted.DRAW_ASIDE = False
tmp = Path(tempfile.mkdtemp())
plugin = next(p for p in plugin_store.catalog() if p.id == "critter_catch")
assert plugin_store.install(tmp / "plugins", plugin) is None
cc = sys.modules["sprigcast_plugin_critter_catch"]
cc.JOURNAL = cc.Journal(tmp / "cc.json"); cc.STATE = cc.State()
s = dict(cc._SETTINGS)
clock = [100.0]
cc.time.monotonic = lambda: clock[0]
source = create_source("critter_catch", "cc-1", dict(s))
W, H, FPS = cc.W, cc.TALL, 24
ff = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", os.environ.get("FPS", str(FPS)), "-i", "-",
                       "-vf", ("crop=iw/2:ih:iw/2:0," if os.environ.get("HALF", "1") == "1" else "") + "pad=ceil(iw/2)*2:ceil(ih/2)*2", "-pix_fmt", "yuv420p", "-crf", "18", sys.argv[1]], stdin=subprocess.PIPE)
bg = np.array([0x42, 0x34, 0x2c], np.float32)
last = np.zeros((H, W, 4), np.uint8)
cc.spawn(s, clock[0], cc.find(os.environ.get("WHO", "Pilfurr")), rng=random.Random(7))
cc.STATE.card = cc.card_now(s, clock[0])
PLAN = [p.split(":") for p in os.environ.get("PLAN", "").split(",") if p]  # PLAN=2.2:call,3.2:fled,...: when, and call|run|caught|missed|fled
FPS = int(os.environ.get("FPS", FPS))
for i in range(int(float(os.environ.get("SECS", "9")) * FPS)):
    clock[0] = 100.0 + i / FPS
    while PLAN and float(PLAN[0][0]) <= i / FPS:
        what = PLAN.pop(0)[1]
        cc._queue(what, now=clock[0]) if what in ("call", "run") else cc._queue("throw", "jar", what, "Viewer", now=clock[0])
    cc.STATE.card = cc.card_now(s, clock[0])
    f = source.video_frame()
    if f is not None:
        last = np.asarray(f).copy()
    al = last[..., 3:4].astype(np.float32) / 255
    out = np.clip(last[..., :3].astype(np.float32) + bg * (1 - al), 0, 255) if os.environ.get("PRE", "1") == "1" else last[..., :3] * al + bg * (1 - al)
    ff.stdin.write(out.astype(np.uint8).tobytes())
ff.stdin.close(); ff.wait()
print(W, H, cc.moving() if hasattr(cc, "moving") else "")
