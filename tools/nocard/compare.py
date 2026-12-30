"""Which engine draws better with no graphics card: a garden with a color, words, a photo-like picture, a moving picture
and a turned sprig, for 40 s, previewed and recorded in software. python compare.py native|python 1280x720 30"""
import ctypes, json, logging, os, sys, tempfile, threading, time
from pathlib import Path

which, size, fps = sys.argv[1], tuple(int(n) for n in sys.argv[2].split("x")), int(sys.argv[3])
os.environ["SPRIGCAST_ENGINE"] = which
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", stream=sys.stdout)
CORES = int(os.environ.get("TRIAL_CORES", "0"))  # act like a smaller PC: only this many of the machine's cores
if CORES and sys.platform == "win32":
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.GetCurrentProcess.restype = ctypes.c_void_p
    k.SetProcessAffinityMask.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
    print("affinity", k.SetProcessAffinityMask(k.GetCurrentProcess(), (1 << CORES) - 1), flush=True)
import numpy as np
from PySide6.QtGui import QGuiApplication, QImage
app = QGuiApplication([])
from sprigcast import sprigcore
from sprigcast.core.events import UpdateSourceSettings
from sprigcast.core.scene import Canvas, Scene, SceneCollection, SceneItem, SourceConfig
from sprigcast.output.recorder import RecordingSession
from sprigcast.render.engine import Engine

tmp = Path(tempfile.mkdtemp())
w, h = size
QImage(np.random.default_rng(1).integers(0, 255, (h, w, 4), np.uint8).tobytes(), w, h, QImage.Format.Format_RGB32).save(str(tmp / "p.png"))
S = lambda i, k, **s: SourceConfig(id=i, name=i, kind=k, settings=s)
col = SceneCollection(
    canvases=[Canvas(id="h", width=w, height=h, fps=fps)],
    sources=[S("photo", "image", path=str(tmp / "p.png")), S("box", "color", width=w // 3, height=h // 4, color="#ffc03020"),
             S("words", "text", text="No graphics card here", size=64), S("card", "scene", scene="part")],
    scenes=[Scene(id="s", name="S", canvas="h", items=[SceneItem(source="photo"), SceneItem(source="card", x=w // 4, y=h // 4, rotation=8, scale=.8)]),
            Scene(id="part", name="p", canvas="h", kind="part", items=[SceneItem(source="box", x=10, y=10), SceneItem(source="words", x=30, y=60)])],
    active_scenes={"h": "s"})
e = Engine(col)
e.previews = frozenset({"h"})
began = time.perf_counter()
e.start()
first = None
while time.perf_counter() - began < 120 and first is None:
    f = e.frames["h"].take()
    if f is not None and any(bytes(f.data[:4096])):
        first = time.perf_counter() - began
    time.sleep(.01)
print("first picture after", first, flush=True)
time.sleep(5)
rec = RecordingSession.start(e, col.canvases, tmp, 2500, codec="libx264")
t0, cpu0 = time.perf_counter(), time.process_time()
n = 0
while time.perf_counter() - t0 < 40:  # the picture changes all the time
    n += 1
    e.commands.put(UpdateSourceSettings({"words": {"text": f"No graphics card here {n}", "size": 64}}))
    time.sleep(.1)
wall, cpu = time.perf_counter() - t0, time.process_time() - cpu0
rec.stop()
time.sleep(3)
native = e._native
stats = native.engine.stats() if native is not None and not native.failed else {}
import av
path = rec.recorders[0][1].path
pts = [float(p.pts * p.time_base) for p in av.open(str(path)).demux(video=0) if p.pts is not None]
pts.sort()
gaps = sorted(b - a for a, b in zip(pts, pts[1:]))
result = dict(engine=which, label=os.environ.get("TRIAL_LABEL", ""), only_cores=CORES, drew="native" if stats else "python", failed=getattr(native, "failed", None), size=sys.argv[2], fps=fps,
              cores=os.cpu_count(), first_picture=first, cpu_cores=round(cpu / wall, 2), frames=len(pts),
              wanted=int(wall * fps), worst_gap=max(gaps, default=None), p99_gap=gaps[int(len(gaps) * .99)] if gaps else None,
              dropped=getattr(rec.recorders[0][1], "dropped", None), adapters=[c.get("name") for c in sprigcore._cards or sprigcore.adapters() if isinstance(c, dict)] if sys.platform == "win32" else "",
              stats={k: v for k, v in stats.items() if isinstance(v, (int, float))})
print("RESULT", json.dumps(result), flush=True)
os._exit(0)
