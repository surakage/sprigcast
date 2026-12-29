import ctypes, os, runpy, sys, threading, time
sys.path.insert(0, "src")
from sprigcast.core import mac_memory as mm
sysl = ctypes.CDLL("/usr/lib/libSystem.B.dylib"); T0 = time.time(); out = open("out/sample.txt", "w", buffering=1)
def loop():
    while True:
        time.sleep(5); u = mm.MallocUse(); sysl.malloc_zone_statistics(None, ctypes.byref(u))
        print(f"{time.time()-T0:.0f}s malloc {u.size_in_use/1e6:.1f} set aside {u.size_allocated/1e6:.1f}", file=out)
if os.environ.get("POOLS"):  # try: every pooled job and every drawn frame inside a pool of its own
    objc = ctypes.CDLL("/usr/lib/libobjc.A.dylib"); objc.objc_autoreleasePoolPush.restype = ctypes.c_void_p; objc.objc_autoreleasePoolPop.argtypes = [ctypes.c_void_p]
    def pooled(f):
        def go(*a, **k):
            p = objc.objc_autoreleasePoolPush()
            try: return f(*a, **k)
            finally: objc.objc_autoreleasePoolPop(p)
        return go
    from concurrent.futures import thread as cf
    cf._WorkItem.run = pooled(cf._WorkItem.run)
    from sprigcast.render import engine
    engine.Engine._tick = pooled(engine.Engine._tick)
threading.Thread(target=loop, daemon=True).start()
sys.argv = ["sprigcast"]; runpy.run_module("sprigcast.app.main", run_name="__main__", alter_sys=True)
