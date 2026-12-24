"""record_game.py <out.mp4>: the real Chat Walkers plugin drawing two Pilfurrs (one plain, one Glimmer): they walk, wave,
run, then duel (claw slashes, a finisher, the loser crumbles to dust). The plugin's own painter makes every frame."""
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
s = {**cw.ChatWalkersSource.defaults, "size": 200}
cw.needs_partner = lambda key, settings: False  # (Starter Critters would keep a viewer with no partner off the stage)
crowd = cw.Crowd()
rnd = random.Random(2)
a, b = crowd.come("twitch:1", "Fern", 0.0, s, rnd), crowd.come("twitch:2", "Hoot", 0.0, s, rnd)
a.num = b.num = int(os.environ.get("NUM", "83"))
a.glimmer, b.glimmer = False, True
W, H, FPS = 1280, 720, 24
ff = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "bgra", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
                       "-pix_fmt", "yuv420p", "-crf", "18", sys.argv[1]], stdin=subprocess.PIPE)
bg = np.zeros((H, W, 4), np.float32); bg[...] = (0x42, 0x34, 0x2c, 255)
def put(pic):
    p = np.asarray(pic, np.float32).reshape(H, W, 4)
    al = p[..., 3:4] / 255
    out = bg.copy(); out[..., :3] = p[..., :3] * al + bg[..., :3] * (1 - al) if PRE is False else np.clip(p[..., :3] + bg[..., :3] * (1 - al), 0, 255)
    ff.stdin.write(out.astype(np.uint8).tobytes())
PRE = True
now = 10.0
def show(seconds, fight=None, t0=0.0):
    global now
    for i in range(int(seconds * FPS)):
        f = {**fight, "phase_s": t0 + i / FPS} if fight else None
        put(cw.paint_walkers(list(crowd.walkers.values()), s, now, W, H, 1.0, f))
        now += 1 / FPS
a.x, b.x, a.heading, b.heading = 250.0, 1000.0, 1, -1
for state, secs in (("walk", 2.5), ("wave", 2.0), ("run", 2.5)):
    for w in (a, b):
        w.state, w.started, w.until = state, now, now + secs
    if state != "wave":
        steps = int(secs * FPS)
        for i in range(steps):
            sp = (70 if state == "walk" else 190) / FPS
            a.x += sp * a.heading; b.x += sp * b.heading
            if a.x > 900: a.heading = -1
            if b.x < 350: b.heading = 1
            put(cw.paint_walkers(list(crowd.walkers.values()), s, now, W, H)); now += 1 / FPS
    else:
        show(secs)
fight = {"mode": "duel", "phase": "fight", "fighters": ["twitch:1", "twitch:2"], "out": [], "pairs": [["twitch:1", "twitch:2"]],
         "names": {"twitch:1": "Fern", "twitch:2": "Hoot"}, "winner": "",
         "bouts": [{"a": "twitch:1", "b": "twitch:2", "loser": "twitch:2", "hearts": 3,
                    "blows": [[1.5, "twitch:1", "hit"], [2.5, "twitch:2", "hit"], [3.5, "twitch:1", "hit"], [5.5, "twitch:1", "hit"]], "finish": "slam"}],
         "round": 1, "pot": 0, "stake": 50, "left_s": 1.0, "phase_s": 0.0, "changes": []}
cw.face_off(crowd, fight, s)
show(8.2, fight)
done = {**fight, "phase": "done", "out": ["twitch:2"], "pairs": [], "winner": "twitch:1",
        "changes": [{"key": "twitch:1", "amount": 50, "age_s": 0.5}, {"key": "twitch:2", "amount": -50, "age_s": 0.5}]}
show(2.0, done, 8.2)
ff.stdin.close(); ff.wait()
print("frames at", now)
