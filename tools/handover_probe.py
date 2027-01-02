import ctypes, sys, threading, time, statistics, os
k = ctypes.WinDLL("kernel32") if sys.platform == "win32" else ctypes.CDLL(None)
call = k.GetCurrentThreadId if sys.platform == "win32" else k.getpid
def spin(s):
    end = time.thread_time_ns(); n = 0
    t = time.perf_counter()
    while time.perf_counter() - t < s: n += 1
LOOP = None
def calibrate():
    global LOOP
    n = 200000; t = time.perf_counter()
    for _ in range(n): pass
    LOOP = n / (time.perf_counter() - t)
def work(s):
    for _ in range(int(LOOP * s)): pass
def periodic(every, cost, stop, late, calls=0):
    due = time.perf_counter()
    while not stop.is_set():
        due += every
        time.sleep(max(0, due - time.perf_counter()))
        late.append(time.perf_counter() - due)
        for _ in range(max(1, calls)):
            work(cost / max(1, calls)); call()
        if time.perf_counter() - due > 1: due = time.perf_counter()
def one(switch, others):
    usual = sys.getswitchinterval(); sys.setswitchinterval(switch)
    stop = threading.Event(); lates = []
    ts = []
    for every, cost, calls in others:
        l = []; lates.append(l)
        ts.append(threading.Thread(target=periodic, args=(every, cost, stop, l, calls)))
    for t in ts: t.start()
    time.sleep(.2); [l.clear() for l in lates]
    c = time.thread_time(); t = time.perf_counter()
    for _ in range(7000):
        work(20e-6); call()
    wall = time.perf_counter() - t; cpu = time.thread_time() - c
    stop.set(); [x.join() for x in ts]; sys.setswitchinterval(usual)
    return 1000 * wall, 1000 * cpu, 1000 * max((lates or [[0]])[0] or [0])
calibrate()
calibrate()
SETS = {"none": [], "light": [(.016, .003, 12), (.01, .001, 6)],
        "live": [(.016, .004, 20), (.01, .002, 10), (.033, .003, 10), (.02, .002, 4)]}
out = [f"cores {os.cpu_count()}"]
for name, o in SETS.items():
    for sw in (.0001, .001):
        r = [one(sw, o) for _ in range(7)]
        m = [statistics.median(x[i] for x in r) for i in range(3)]
        out.append(f"{name} {sw*1000:g}ms: window {m[0]:.0f} ms (cpu {m[1]:.0f}), render late max {m[2]:.1f}")
print("::notice title=handover::" + " | ".join(out))
