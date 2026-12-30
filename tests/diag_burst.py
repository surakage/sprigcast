"""A trial for Windows: how long the window's thread takes, by how fast Python's lock is handed over (theme.ui_burst)."""
import ctypes
import hashlib
import subprocess
import sys
import threading
import time

k = ctypes.windll.kernel32
k.GetCurrentThread.restype = ctypes.c_void_p
k.SetThreadPriority.argtypes = [ctypes.c_void_p, ctypes.c_int]
k.GetCurrentProcess.restype = ctypes.c_void_p
k.SetPriorityClass.argtypes = [ctypes.c_void_p, ctypes.c_uint]
k.SetPriorityClass(k.GetCurrentProcess(), 0x8000)  # above normal, as app/priority.py
ctypes.windll.winmm.timeBeginPeriod(1)
LOAD = "import time\nend=time.time()+%d\nwhile time.time()<end: sum(range(2000))"
stop = threading.Event()


def small(n):
    s = 0
    for i in range(n):
        s += i * i % 7
    return s


def helper(priority, every, work):
    k.SetThreadPriority(k.GetCurrentThread(), priority)
    while not stop.is_set():
        time.sleep(every)
        for _ in range(4):  # a few calls into the engine, each letting go of the lock and asking for it again
            small(work)
            k.GetTickCount()


def native():
    block = bytes(4_000_000)
    while not stop.is_set():
        hashlib.sha256(block).digest()


worst = [0.0]


def watch():
    last = time.perf_counter()
    while not stop.is_set():
        time.sleep(0.05)
        now = time.perf_counter()
        worst[0] = max(worst[0], now - last - 0.05)
        last = now


def job(calls):  # the window making widgets: many short stretches of Python between calls that let go of the lock
    for _ in range(calls):
        small(60)
        k.GetTickCount()


for args in [(2, 1 / 30, 1500), (1, 1 / 30, 1500), (1, 1 / 60, 800), (2, 1 / 47, 1500), (2, 1 / 94, 400), (1, 1 / 30, 800)]:
    threading.Thread(target=helper, args=args, daemon=True).start()
for _ in range(int(sys.argv[1])):
    threading.Thread(target=native, daemon=True).start()
threading.Thread(target=watch, daemon=True).start()
others = [subprocess.Popen([sys.executable, "-c", LOAD % 100]) for _ in range(int(sys.argv[2]))]
time.sleep(1)
for turn in range(3):
    for name, interval in (("1 ms", 0.001), ("0.1 ms", 0.0001)):
        sys.setswitchinterval(interval)
        times, worst[0], cpu = [], 0.0, time.process_time()
        began = time.perf_counter()
        for _ in range(6):
            t = time.perf_counter()
            job(3000)
            times.append((time.perf_counter() - t) * 1000)
        wall = time.perf_counter() - began
        print(f"native {sys.argv[1]} others {sys.argv[2]} | {name}: median {sorted(times)[3]:.0f} ms, longest {max(times):.0f}; "
              f"worst hold {worst[0] * 1000:.0f} ms; {100 * (time.process_time() - cpu) / wall:.0f}% of a core", flush=True)
        sys.setswitchinterval(0.001)
        time.sleep(0.3)
for p in others:
    p.kill()
stop.set()
