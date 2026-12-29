import importlib.util, json, os, subprocess, sys, time
from pathlib import Path
spec = importlib.util.spec_from_file_location("soak", ".github/sanity/soak.py"); soak = importlib.util.module_from_spec(spec); sys.modules["soak"] = soak; spec.loader.exec_module(soak)
prep = json.loads([l for l in open("out/prep.txt") if l.startswith("SOAK-PREP")][0].split(" ", 1)[1])
proc = subprocess.Popen([sys.executable, "scratch/app.py"], stdout=open("out/app.txt", "w"), stderr=subprocess.STDOUT, env={**os.environ, "MallocStackLogging": "lite"} if not os.environ.get("NOSTACKS") else None)
info = Path(prep["config"]) / "api.json"; info.unlink(missing_ok=True)
while not info.is_file(): time.sleep(1); assert proc.poll() is None, open("out/app.txt").read()[-3000:]
link = soak.Link(info, lambda: proc.poll() is None); _ask = link.ask
def ask(a, **k):
    try: return _ask(a, wait=25, **k)
    except TimeoutError: print("LATE", a, flush=True); return False, {}
ask0 = link.ask
src = link.ask("sources.list")[1]["sources"]; byname = {s["name"]: s["id"] for s in src}
link.ask = ask
def last(): return open("out/sample.txt").read().strip().splitlines()[-1]
link.ask("bloom.show", bloom=prep["bloom"]); items = [i for v in link.ask("items.list", bloom=prep["bloom"])[1]["shapes"].values() for i in v]; seen = {}
for i in items: seen.setdefault(i["name"], i["id"])
want = [n for n in seen if any(w in n for w in ("Bloom", "Quiz", "Peek", "Pond", "Battles", "Letter", "Wheel", "Tier", "Bingo", "Memes", "Ticker", "Walkers", "Timer", "Clock", "Time"))]
steady = [n for n in want if any(w in n for w in ("Ticker", "Walkers", "Timer", "Time"))]; games = [n for n in want if n not in steady]
print("steady", steady, "games", games)
for n, i in seen.items():
    if n not in steady: link.ask("item.hide", item=i, bloom=prep["bloom"])
def vm():
    t = subprocess.run(["vmmap", "-summary", str(proc.pid)], capture_output=True, text=True).stdout.splitlines()
    print("\n".join(l for l in t if any(w in l for w in ("autorelease", "MALLOC", "IOSurface", "CG image", "Physical footprint:", "Memory Tag"))), flush=True)
time.sleep(20); print("HIDDEN", last(), flush=True); R = int(os.environ.get("ROUNDS", "4"))
for r in range(R):
    for n in games:
        i = seen[n]; link.ask("item.show", item=i, bloom=prep["bloom"]); sid = byname.get(n, i)
        sims = (link.ask("plugins.simulations", source=sid)[1] or {}).get("simulations", []) or []; end = time.time() + 14; k = 0
        while time.time() < end:
            if sims: link.ask("plugins.simulate", source=sid, simulation=sims[k % len(sims)]["id"]); k += 1
            time.sleep(1.5)
        link.ask("item.hide", item=i, bloom=prep["bloom"]); time.sleep(1); print(r, n[:20].ljust(20), last(), flush=True)
    vm()
    if r in (1, R - 1) and not os.environ.get("NOSTACKS"): subprocess.run(["leaks", f"--outputGraph=out/{'a' if r == 1 else 'b'}.memgraph", str(proc.pid)], capture_output=True)
if not os.environ.get("NOSTACKS"):
    d = subprocess.run("heap --diffFrom=out/a.memgraph out/b.memgraph", shell=True, capture_output=True, text=True).stdout; print(d[d.find("COUNT"):][:5000])
    print(subprocess.run("heap -s out/b.memgraph | sed -n '/COUNT/,$p' | head -40", shell=True, capture_output=True, text=True).stdout, flush=True)
    subprocess.run([sys.executable, "scratch/new_stacks.py", "out/a.memgraph", "out/b.memgraph"])
proc.terminate()
