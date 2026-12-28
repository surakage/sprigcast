"""What each Mac call leaves behind on a thread of its own that never empties a pool, and the same with one."""
import ctypes, ctypes.util, sys, threading, time
from fractions import Fraction
sys.path.insert(0, "src")
from sprigcast.core import mac_memory as mm
sysl = ctypes.CDLL("/usr/lib/libSystem.B.dylib"); objc = ctypes.CDLL("/usr/lib/libobjc.A.dylib")
objc.objc_autoreleasePoolPush.restype = ctypes.c_void_p; objc.objc_autoreleasePoolPop.argtypes = [ctypes.c_void_p]
cg = ctypes.CDLL("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")
def used():
    u = mm.MallocUse(); sysl.malloc_zone_statistics(None, ctypes.byref(u)); return u.size_in_use
ids = (ctypes.c_uint32 * 16)(); n = ctypes.c_uint32()
def displays(): cg.CGGetOnlineDisplayList(16, ids, ctypes.byref(n))
def asleep():
    for i in range(max(1, n.value)): cg.CGDisplayIsAsleep(ids[i])
import sounddevice
def devices(): sounddevice.query_devices()
def restart(): sounddevice._terminate(); sounddevice._initialize()
from sprigcast import sprigcore
lib = ctypes.CDLL(__import__("os").environ["SPRIGCAST_MEDIA_LIB"]); buf = ctypes.create_string_buffer(8192)
def cards(): lib.sc_mac_gpu_cards(buf, 8192)
import av, numpy as np
def encoder(name):
    c = av.CodecContext.create(name, "w"); c.width, c.height, c.pix_fmt = 640, 360, "nv12"
    c.time_base = Fraction(1, 30); c.framerate = Fraction(30, 1); c.bit_rate = 2_000_000; c.options = {"realtime": "1", "allow_sw": "1"}
    pic = np.zeros((540, 640), np.uint8); at = [0]
    def go():
        f = av.VideoFrame.from_ndarray(pic, format="nv12"); f.pts = at[0]; at[0] += 1
        c.encode(f)
    return go
def aac():
    c = av.CodecContext.create("aac_at", "w"); c.sample_rate = 48000; c.layout = "stereo"; c.format = "s16"
    pic = np.zeros((1, 2048), np.int16)
    def go():
        f = av.AudioFrame.from_ndarray(pic, format="s16", layout="stereo"); f.sample_rate = 48000; c.encode(f)
    return go
def drawing():
    dev = sprigcore.Device()
    return lambda: dev.info()
def run(name, make, times):
    out = {}
    def body(pool):
        try: call = make()
        except Exception as e: out[pool] = repr(e)[:90]; return
        for _ in range(30): call()
        a = used(); t = time.time()
        for _ in range(times):
            p = objc.objc_autoreleasePoolPush() if pool else None
            call()
            if pool: objc.objc_autoreleasePoolPop(p)
        out[pool] = f"{(used() - a) / times:9.1f} bytes a call ({1000 * (time.time() - t) / times:.2f} ms)"
    for pool in (False, True):
        t = threading.Thread(target=body, args=(pool,)); t.start(); t.join()
    print(f"{name:28} no pool {out[False]}   pool {out[True]}", flush=True)
displays(); print("screens", n.value)
run("online displays", lambda: displays, 2000); run("display asleep", lambda: asleep, 2000)
run("sound devices", lambda: devices, 300); run("sound restart", lambda: restart, 60)
run("graphics chips", lambda: cards, 300)
run("videotoolbox h264", lambda: encoder("h264_videotoolbox"), 900); run("aac_at", aac, 2000)
run("engine info", drawing, 500)
