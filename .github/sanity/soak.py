"""Soak test before a build ships (S1): SprigCast runs a busy loop for 20-30 minutes. The build fails if the app or
any of its helpers keeps climbing in memory, CPU, threads, handles or helper count.

Each cycle, about 2.5 minutes, is the same:
  1. The plugin bloom (every store plugin, each in its own sprig) goes on air, and each plugin's made-up events fire.
  2. A 60 s recording runs while every bloom is switched to in turn.
  3. Recording stops, a quiet bloom goes on air and SprigCast rests for 60 s.
The end of each rest is the reading that counts. Same work, same moment in the cycle, so a real leak shows as a
line that keeps going up, while a one-off step (a cache filling, a helper starting) doesn't. The first cycle is a
warm-up and isn't judged.

    python soak.py --python <SprigCast's Python> --out <folder> [--minutes 25] [--baseline <old results.json>]
                   [--recent <folder of old results.json files>]
                   [--engine native|""]
                   [--launch <program> [args...]] [--cores 0,1] [--fail-on-worse]

--python is the Python inside the build (or a dev venv): it sets the garden up and, unless --launch says how,
starts SprigCast with `-m sprigcast.app.main`. --baseline is the results.json of the last build's soak: the summary
then compares the two builds side by side (it only fails on it with --fail-on-worse).
--recent is a folder with the results.json of the last few builds (any names): the run fails when this build rests
RECENT_MB above their middle one.
Writes results.json, summary.md (also to $GITHUB_STEP_SUMMARY) and soak.png when matplotlib is there.
Needs psutil; everything else is the standard library. Exit code 1 means a climb or a crash (SprigCast closed).
Exit code 2 means only a stall: SprigCast stayed open but stopped answering (90 s) after it started, and nothing
that was measured climbed. A runner that draws every picture on a slow CPU does that (macos-15-intel, every build
since 9), so the workflow decides what a stall means there.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import itertools
import json
import os
import re
import socket
import statistics
import struct
import subprocess
import sys
import time
from pathlib import Path

CYCLE_PLUGINS_S, CYCLE_RECORD_S, CYCLE_REST_S = 30, 60, 60
SAMPLE_S = 5
REST_SAMPLES = 3  # a rest's reading is the mean of its last 3 samples (15 s)

# What counts as "keeps climbing", from the rest readings after the warm-up cycle. All must hold: the line goes up
# overall and still in its second half (slope), by enough to matter (rise), and mostly step by step (share of steps
# up), so noise or a single step don't fail a build.
LIMITS = {
    "memory": {"all": (2.0, 60.0), "role": (1.0, 30.0)},  # (MB a minute, MB late third over early third)
    "cpu": (10.0, 1.5),  # late third must be 10+ points of one core AND 1.5x the early third
    "threads": 25,
    "handles": 200,
    "helpers": 2,
    "restarts": 2,  # helper restarts after the warm-up (app.stats helperRestarts)
    "steps_up": 0.6,
}
# Build-vs-build: worse when it's both this share and this much worse than the last build.
WORSE = {"rest_memory_mb": (0.15, 40.0), "peak_memory_mb": (0.15, 60.0), "rest_cpu": (0.25, 5.0),
         "busy_cpu": (0.25, 10.0), "start_s": (0.30, 3.0)}
# Memory at rest against the middle one of the last few builds (Linux only: the same runner and work rest at 553 to
# 583 MB in every test build from 0.7-5 to 0.7-17). Build 18 rested at 644 with old card pictures that never went
# (#3220, fixed in #3278) and passed: its climb was under LIMITS, and 12.6% over build 17 was under WORSE. The
# middle of several, so one heavy build doesn't become the new normal for the next.
RECENT_MB = 30.0
RECENT_LEAST = 3  # with fewer builds to go by, nothing is judged
RAISED_MB = 0.0  # a rise made on purpose: its MB here, with the pull request and the reason; back to 0 when it's old

PREP = r'''
import json, sys
from PySide6.QtWidgets import QApplication
app = QApplication([])
app.setOrganizationName("Slothbloom"); app.setApplicationName("SprigCast")
from PySide6.QtCore import QSettings
from sprigcast.app import getting_started
from sprigcast.app.main import config_dir, load_collection
from sprigcast.core.gardens import Shelf, blank_garden
from sprigcast.core.scene import SourceConfig
from sprigcast.core.source import source_class, known_kinds
from sprigcast import plugin_store
import sprigcast.plugins as plugins
PRICE, OWN = "price" in sys.argv[1:], "own" in sys.argv[1:]
shelf = Shelf(config_dir())
path = shelf.garden_file(); path.parent.mkdir(parents=True, exist_ok=True)
garden = load_collection(path)
restore = {}
if OWN:  # someone's own PC: a garden of its own, put back afterwards (--own-garden); their settings untouched
    restore = {"garden": shelf.index.garden, "installed": []}
    garden = blank_garden(garden)
else:  # a cloud runner: first-start pop-ups answered, the light-PC sizes testers use
    s = QSettings()
    s.setValue(getting_started.DONE, True)
    for k in ("general/optimized", "tour/offered", "sharing/asked"):
        s.setValue(k, True)
    s.sync()
    for c in garden.canvases:
        c.width, c.height = (1280, 720) if c.width >= c.height else (720, 1280); c.fps = 30
folder = config_dir() / "plugins"; folder.mkdir(parents=True, exist_ok=True)
for p in plugin_store.catalog():
    if OWN and plugin_store.installed_version(folder, p.id) is not None:
        continue  # already theirs: left as it is
    plugin_store.install(folder, p)
    if OWN:
        restore["installed"].append(p.id)
report = plugins.load_plugins(folder)
canvas = next(c for c in garden.canvases if c.enabled)
shown = garden.active_scenes.get(canvas.id) or next((b.id for b in garden.scenes_for(canvas.id)), None)
bloom = garden.scene(shown) if shown else garden.new_bloom("Plugins", [canvas.id])
if OWN:
    garden.new_bloom("Quiet", [canvas.id])
added, priced = [], {}
for kind in known_kinds():
    cls = source_class(kind)
    mod = sys.modules.get(getattr(cls, "__module__", ""))
    if not getattr(mod, "PLUGIN", None) or "plugin" not in getattr(cls, "__module__", ""):
        continue
    size = getattr(cls, "own_sprig", None)
    if not size or callable(getattr(cls, "place_new", None)):
        continue
    cfg = SourceConfig(id=garden.new_source_id(kind), kind=kind, name=mod.PLUGIN.get("name", kind),
                       settings=dict(getattr(cls, "defaults", {}) or {}))
    garden.sources.append(cfg)
    part = garden.own_sprig(bloom, cfg.id, tuple(size), cfg.name)
    part.folder = garden.plugins_folder().id
    added.append(kind)
    if PRICE:  # a bloom of its own too, so it can go on air alone
        alone = garden.new_bloom("Price " + kind, [canvas.id])
        garden.own_sprig(alone, cfg.id, tuple(size), cfg.name).folder = garden.plugins_folder().id
        priced[kind] = {"bloom": alone.name, "source": cfg.id, "name": cfg.name}
if PRICE:  # the control: an empty bloom measured the same way, so switching itself isn't billed to a plugin
    priced["(empty bloom)"] = {"bloom": garden.new_bloom("Price (empty bloom)", [canvas.id]).name, "source": "",
                               "name": "(empty bloom)"}
if OWN:
    entry = shelf.add_garden("Soak test (removed afterwards)", garden)
    restore["made"] = entry.id
    shelf.index.garden = entry.id
    shelf.save()
else:
    garden.save(path)
print("SOAK-PREP " + json.dumps({"config": str(config_dir()), "bloom": bloom.name, "plugins": added,
                                  "failed": report.failed, "priced": priced, "restore": restore}))
'''

# --own-garden, afterwards (SprigCast closed): their garden back on, the soak's garden and the plugins it added gone.
RESTORE = r'''
import json, sys
from PySide6.QtWidgets import QApplication
app = QApplication([])
app.setOrganizationName("Slothbloom"); app.setApplicationName("SprigCast")
from sprigcast.app.main import config_dir
from sprigcast.core.gardens import Shelf
from sprigcast import plugin_store
restore = json.loads(sys.argv[1])
shelf = Shelf(config_dir())
if any(g.id == restore["garden"] for g in shelf.index.gardens):
    shelf.index.garden = restore["garden"]
    shelf.save()
if restore.get("made"):
    shelf.remove("garden", restore["made"])  # its file goes to removed/, as Remove in Gardens does
for plugin_id in restore.get("installed", []):
    plugin_store.remove(config_dir() / "plugins", plugin_id)
print("SOAK-RESTORED", shelf.garden().name, len(restore.get("installed", [])), "plugins removed")
'''


# The Control API (as in windows_sanity.py) -----------------------------------------------------------------------

class Client:
    def __init__(self, info: dict, timeout: float = 60):
        self.n = 0
        self.sock = socket.create_connection(("127.0.0.1", info["port"]), timeout=timeout)
        key = base64.b64encode(os.urandom(16)).decode()
        self.sock.sendall((f"GET {info.get('path', '/sprigcast')} HTTP/1.1\r\nHost: 127.0.0.1:{info['port']}\r\n"
                           f"Upgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: {key}\r\n"
                           f"Sec-WebSocket-Version: 13\r\n\r\n").encode())
        head = b""
        while b"\r\n\r\n" not in head:
            c = self.sock.recv(1)
            if not c:
                raise ConnectionError("closed in handshake")
            head += c
        hello = self._recv()["hello"]
        msg = {"events": "none", "name": "Soak test"}
        if hello.get("auth"):
            secret = base64.b64encode(hashlib.sha256((info["password"] + hello["auth"]["salt"]).encode()).digest())
            msg["auth"] = base64.b64encode(hashlib.sha256(secret + hello["auth"]["challenge"].encode()).digest()).decode()
        self._send(msg)
        self._recv()

    def _send(self, obj) -> None:
        data = json.dumps(obj).encode()
        mask, n = os.urandom(4), len(data)
        head = bytes([0x81, 0x80 | n]) if n < 126 else bytes([0x81, 0x80 | 126]) + struct.pack(">H", n)
        self.sock.sendall(head + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))

    def _exact(self, n: int) -> bytes:
        out = b""
        while len(out) < n:
            c = self.sock.recv(n - len(out))
            if not c:
                raise ConnectionError("closed")
            out += c
        return out

    def _recv(self):
        buf = b""
        while True:
            b1, b2 = self._exact(2)
            n = b2 & 0x7F
            if n == 126:
                n = struct.unpack(">H", self._exact(2))[0]
            elif n == 127:
                n = struct.unpack(">Q", self._exact(8))[0]
            payload = self._exact(n)
            if b1 & 0x0F == 8:
                raise ConnectionError("closed by SprigCast")
            if b1 & 0x0F in (0, 1):
                buf += payload
                if b1 & 0x80:
                    return json.loads(buf)

    def do(self, action: str, **fields):
        """(ok, result or error)."""
        self.n += 1
        rid = str(self.n)
        self._send({"id": rid, "do": action, **fields})
        while True:
            m = self._recv()
            if m.get("id") == rid:
                return (True, m.get("result")) if m.get("ok") else (False, m.get("error"))


class Link:
    """The Control API, patient: a request with no answer yet (SprigCast still waking 34 plugins on a slow runner,
    test-0.6-6) is asked again on a fresh connection until `wait` runs out. Answers slower than 5 s are noted."""

    def __init__(self, info_path: Path, alive):
        self.info_path, self.alive = info_path, alive
        self.client: Client | None = None
        self.slow: list[str] = []

    def connect(self, timeout: float = 30) -> None:
        self.close()
        self.client = Client(json.loads(self.info_path.read_text(encoding="utf-8")), timeout=timeout)

    def close(self) -> None:
        if self.client is not None:
            try:
                self.client.sock.close()
            except OSError:
                pass
            self.client = None

    def ask(self, action: str, wait: float = 120, **fields):
        """(ok, result or error). Raises TimeoutError when nothing answered in `wait` s, ConnectionError if the app
        is gone."""
        began = time.monotonic()
        last = ""
        while time.monotonic() - began < wait:
            if not self.alive():
                raise ConnectionError(f"SprigCast closed (asking {action})")
            try:
                if self.client is None:
                    self.connect()
                self.client.sock.settimeout(max(5.0, min(30.0, wait - (time.monotonic() - began))))
                answer = self.client.do(action, **fields)
                took = time.monotonic() - began
                if took > 5 and len(self.slow) < 50:
                    self.slow.append(f"{action}: {took:.0f} s")
                return answer
            except (OSError, ValueError, KeyError, ConnectionError) as exc:  # a timeout is an OSError
                last = str(exc) or exc.__class__.__name__
                self.close()  # half a reply may still come: never reuse that connection
                time.sleep(2)
        raise TimeoutError(f"{action}: no answer in {wait:.0f} s ({last})")


class Handed:
    """SprigCast started through a launcher that returns at once (Windows explorer.exe, as a person opens it):
    followed by the pid api.json names, with Popen's poll/wait/kill."""

    def __init__(self, pid: int):
        import psutil

        self.pid, self._p = pid, psutil.Process(pid)

    def poll(self):
        import psutil

        try:
            return None if self._p.is_running() and self._p.status() != psutil.STATUS_ZOMBIE else 0
        except psutil.Error:
            return 0

    def wait(self, timeout=None):
        import psutil

        try:
            return self._p.wait(timeout)
        except psutil.TimeoutExpired as exc:
            raise subprocess.TimeoutExpired("SprigCast", timeout) from exc
        except psutil.Error:
            return 0

    def kill(self) -> None:
        import psutil

        try:
            self._p.kill()
        except psutil.Error:
            pass


def close(proc, pid: int) -> None:
    """Closed as a person closes it where that's possible (Windows: WM_CLOSE, so it saves and leaves no crash
    mark), forced after 30 s; with its helpers."""
    import psutil

    if proc.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(pid)], capture_output=True, check=False)
    else:
        try:
            for p in [psutil.Process(pid), *psutil.Process(pid).children(recursive=True)]:
                p.terminate()
        except psutil.Error:
            pass
    try:
        proc.wait(30)
    except subprocess.TimeoutExpired:
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, check=False)
        proc.kill()


# Readings -----------------------------------------------------------------------------------------------------

_MODULE = re.compile(r"from sprigcast\.([\w.]+) import")


def role_of(name: str, cmdline: list[str]) -> str:
    """Which helper a process is: the SprigCast module a `python -c` helper runs, else its program's name."""
    for part in cmdline:
        m = _MODULE.search(part)
        if m:
            return m.group(1).rsplit(".", 1)[-1]
    stem = Path(name).stem.lower()
    return "main" if not cmdline else stem


class Meter:
    def __init__(self, pid: int):
        import psutil

        self.psutil = psutil
        self.main = psutil.Process(pid)
        self.seen: dict[int, object] = {}

    def family(self):
        try:
            procs = [self.main] + self.main.children(recursive=True)
        except self.psutil.Error:
            procs = [self.main]
        for p in procs:
            if p.pid not in self.seen:
                self.seen[p.pid] = p
                try:
                    p.cpu_percent(None)  # first call starts its clock
                except self.psutil.Error:
                    pass
        return [self.seen[p.pid] for p in procs]

    def read(self) -> dict:
        roles: dict[str, dict] = {}
        for p in self.family():
            try:
                with p.oneshot():
                    role = "main" if p.pid == self.main.pid else role_of(p.name(), p.cmdline()[1:])
                    try:
                        mem = p.memory_full_info()
                    except self.psutil.AccessDenied:
                        # macOS: a signed app with the hardened runtime refuses task_for_pid, which unique memory
                        # needs, and every reading of it came back empty (Mac arm, build 11). Resident memory then.
                        mem = p.memory_info()
                    r = roles.setdefault(role, {"memory_mb": 0.0, "cpu": 0.0, "threads": 0, "handles": 0, "procs": 0})
                    r["memory_mb"] += getattr(mem, "uss", mem.rss) / 2**20
                    r["cpu"] += p.cpu_percent(None)
                    r["threads"] += p.num_threads()
                    try:
                        r["handles"] += p.num_handles() if hasattr(p, "num_handles") else p.num_fds()
                    except self.psutil.AccessDenied:
                        pass
                    r["procs"] += 1
            except (self.psutil.Error, OSError):
                continue
        total = {k: sum(r[k] for r in roles.values()) for k in ("memory_mb", "cpu", "threads", "handles", "procs")}
        for r in [*roles.values(), total]:
            r["memory_mb"], r["cpu"] = round(r["memory_mb"], 1), round(r["cpu"], 1)
        return {"all": total, "roles": roles}


# Judging (plain functions: tests/test_soak_judge.py) ---------------------------------------------------------

def _slope(ys: list[float]) -> float:
    n = len(ys)
    mx, my = (n - 1) / 2, sum(ys) / n
    den = sum((i - mx) ** 2 for i in range(n))
    return sum((i - mx) * (y - my) for i, y in enumerate(ys)) / den if den else 0.0


def _thirds(ys: list[float]) -> tuple[float, float]:
    k = max(1, len(ys) // 3)
    return sum(ys[:k]) / k, sum(ys[-k:]) / k


def _steps_up(ys: list[float]) -> float:
    steps = [b - a for a, b in itertools.pairwise(ys)]
    return sum(s > 0 for s in steps) / len(steps) if steps else 0.0


def climbing(ys: list[float], per_cycle_limit: float, rise_limit: float) -> tuple[bool, dict]:
    """A line that keeps going up: over the limit overall AND still over it in the second half (so a one-off step,
    a cache filling once, passes), late third over the early third by rise_limit, and mostly steps up."""
    if len(ys) < 4:
        return False, {"note": "too few cycles to judge"}
    early, late = _thirds(ys)
    facts = {"slope": round(_slope(ys), 2), "late_slope": round(_slope(ys[len(ys) // 2:]), 2),
             "rise": round(late - early, 1), "steps_up": round(_steps_up(ys), 2), "first": ys[0], "last": ys[-1]}
    return (facts["slope"] > per_cycle_limit and facts["late_slope"] > per_cycle_limit
            and facts["rise"] > rise_limit and facts["steps_up"] >= LIMITS["steps_up"]), facts


def judge(rests: list[dict], cycle_minutes: float) -> list[dict]:
    """rests: one reading per cycle (Meter.read() shape), warm-up already dropped. Every check, with its verdict."""
    out = []

    def check(what: str, ys: list[float], per_min: float, rise: float) -> None:
        bad, facts = climbing(ys, per_min * cycle_minutes, rise)
        out.append({"check": what, "climbing": bad, **facts})

    mem_all, mem_role = LIMITS["memory"]["all"], LIMITS["memory"]["role"]
    check("memory, everything (MB)", [r["all"]["memory_mb"] for r in rests], *mem_all)
    roles = sorted({role for r in rests for role in r["roles"]})
    for role in roles:  # SprigCast itself holds most of it: the whole-app limits; each helper the tighter ones
        ys = [r["roles"].get(role, {}).get("memory_mb", 0.0) for r in rests]
        check(f"memory, {role} (MB)", ys, *(mem_all if role == "main" else mem_role))
    cpu = [r["all"]["cpu"] for r in rests]
    if len(cpu) >= 4:
        early, late = _thirds(cpu)
        bad = late - early > LIMITS["cpu"][0] and late > LIMITS["cpu"][1] * max(early, 1.0) and _slope(cpu) > 0
        out.append({"check": "CPU at rest (% of one core)", "climbing": bad, "first": cpu[0], "last": cpu[-1],
                    "rise": round(late - early, 1), "slope": round(_slope(cpu), 2), "steps_up": round(_steps_up(cpu), 2)})
    check("threads", [r["all"]["threads"] for r in rests], 0.0, LIMITS["threads"])
    check("handles / open files", [r["all"]["handles"] for r in rests], 0.0, LIMITS["handles"])
    restarts = [r["all"]["restarts"] for r in rests if "restarts" in r["all"]]
    if restarts:
        out.append({"check": "helper restarts", "climbing": restarts[-1] - restarts[0] > LIMITS["restarts"],
                    "first": restarts[0], "last": restarts[-1]})
    procs = [r["all"]["procs"] for r in rests]
    if procs:
        out.append({"check": "helper processes", "climbing": procs[-1] - procs[0] > LIMITS["helpers"],
                    "first": procs[0], "last": procs[-1]})
    return out


def compare(now: dict, before: dict) -> list[dict]:
    """This build's summary against the last build's: each number, and whether it's clearly worse."""
    rows = []
    for key, (share, amount) in WORSE.items():
        a, b = before.get(key), now.get(key)
        if a is None or b is None:
            continue
        rows.append({"what": key, "before": a, "now": b, "change": round(b - a, 1),
                     "worse": b - a > amount and b > a * (1 + share)})
    return rows


def against_recent(now: float | None, recent: list[float]) -> dict | None:
    """Memory at rest beside the middle one of the last few builds; None: nothing to judge by."""
    if now is None or len(recent) < RECENT_LEAST:
        return None
    usual = round(statistics.median(recent), 1)
    return {"usual": usual, "now": now, "change": round(now - usual, 1), "builds": len(recent),
            "worse": now - usual > RECENT_MB + RAISED_MB}


def recent_rests(folder: Path | None) -> list[float]:
    """The memory at rest in each results.json of a folder; one that can't be read is left out."""
    out = []
    for path in sorted(folder.glob("*.json")) if folder and folder.is_dir() else []:
        try:
            rest = json.loads(path.read_text(encoding="utf-8"))["summary"]["rest_memory_mb"]
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if isinstance(rest, (int, float)):
            out.append(float(rest))
    return out


def summarize(samples: list[dict], rests: list[dict], start_s: float) -> dict:
    busy = [s["all"]["cpu"] for s in samples if s["phase"] in ("plugins", "record")]
    return {"start_s": round(start_s, 1),
            "rest_memory_mb": rests[-1]["all"]["memory_mb"] if rests else None,
            "peak_memory_mb": max((s["all"]["memory_mb"] for s in samples), default=None),
            "rest_cpu": round(sum(r["all"]["cpu"] for r in rests) / len(rests), 1) if rests else None,
            "busy_cpu": round(sum(busy) / len(busy), 1) if busy else None,
            "cycles": len(rests)}


def rest_reading(samples: list[dict]) -> dict:
    """The mean of a rest's last few samples, per role and for everything."""
    last = samples[-REST_SAMPLES:]

    def mean(readings: list[dict]) -> dict:
        keys = ("memory_mb", "cpu", "threads", "handles", "procs")
        return {k: round(sum(r.get(k, 0) for r in readings) / len(readings), 1) for k in keys}

    roles = sorted({role for s in last for role in s["roles"]})
    return {"all": mean([s["all"] for s in last]),
            "roles": {role: mean([s["roles"].get(role, {}) for s in last]) for role in roles}}


# The run ------------------------------------------------------------------------------------------------------

# When SprigCast stops answering ---------------------------------------------------------------------------------

_SLOW = re.compile(r"everything waited|late frame|took \d|WARNING|ERROR|Traceback")


def busy(pid: int, seconds: float = 3.0) -> None:
    """Which process and which threads use the CPU right now (test-0.6-9's long soak: 304% CPU at rest, 2
    processes, and the job log couldn't say whose): % of one core over a few seconds, busiest first."""
    import psutil

    try:
        procs = [psutil.Process(pid), *psutil.Process(pid).children(recursive=True)]
    except psutil.Error:
        return
    before = {}
    for p in procs:
        try:
            before[p.pid] = (p.cpu_times(), {t.id: t.user_time + t.system_time for t in p.threads()})
        except psutil.Error:
            pass
    time.sleep(seconds)
    rows, threads = [], []
    for p in procs:
        try:
            was, was_threads = before[p.pid]
            now = p.cpu_times()
            role = role_of(p.name(), p.cmdline())
            rows.append(((now.user + now.system - was.user - was.system) / seconds * 100, role, p.pid))
            names = {}
            if os.name != "nt":
                for t in p.threads():
                    try:
                        names[t.id] = Path(f"/proc/{p.pid}/task/{t.id}/comm").read_text().strip()
                    except OSError:
                        names[t.id] = "?"
            for t in p.threads():
                used = (t.user_time + t.system_time - was_threads.get(t.id, t.user_time + t.system_time))
                threads.append((used / seconds * 100, role, names.get(t.id, str(t.id))))
        except (psutil.Error, KeyError):
            pass
    print("--- Who used the CPU just now (% of one core) ---")
    for pct, role, p in sorted(rows, reverse=True):
        print(f"process {role} (pid {p}): {pct:.0f}%")
    for pct, role, name in sorted(threads, reverse=True)[:12]:
        if pct >= 5:
            print(f"  thread {name} in {role}: {pct:.0f}%")
    sys.stdout.flush()


def why_stuck(proc: subprocess.Popen, pid: int, out: Path) -> None:
    """Show in the job log what SprigCast was doing when it stopped answering (build 7 on Linux, 2026-12-10: only
    'no answer in 180 s', and the app's own log sat in an artifact). Off Windows, SIGABRT makes faulthandler write
    every thread's Python stack to crash.log; that and the app's slowest lines are printed, and crash.log is kept
    beside the results."""
    import signal

    text = ""
    try:
        text = (out / "app-output.txt").read_text(encoding="utf-8", errors="replace")
    except OSError:
        pass
    folder = Path(os.environ.get("SPRIGCAST_LOG_DIR") or out / "logs")
    if not folder.is_dir():  # a build that doesn't take SPRIGCAST_LOG_DIR: the folder it names when it starts
        folder = next((Path(m.group(1)) for m in re.finditer(r"logs in (\S+?)(?: \(|$)", text, re.M)), None)
    crash = folder / "crash.log" if folder else None
    start = crash.stat().st_size if crash and crash.is_file() else 0
    busy(pid)
    if os.name != "nt" and proc.poll() is None:
        try:
            os.kill(pid, signal.SIGABRT)
            proc.wait(timeout=15)
        except (OSError, subprocess.TimeoutExpired):
            pass
    proc.kill()
    slow = [ln for ln in text.splitlines() if _SLOW.search(ln)]
    if slow:
        print(f"--- SprigCast's slowest moments ({len(slow)} lines, the last 30) ---")
        print("\n".join(ln[:400] for ln in slow[-30:]))
    if crash and crash.is_file():
        stacks = crash.read_bytes()[start:].decode("utf-8", errors="replace")
        (out / "crash.log").write_text(stacks, encoding="utf-8")
        if stacks.strip():
            print("--- What each thread was doing (crash.log) ---")
            print("\n".join(stacks.splitlines()[-150:]))
    sys.stdout.flush()


def exit_code(climbing: bool, closed: bool, stalled: bool, worse: bool = False) -> int:
    """1: something climbed, SprigCast closed, or (--recent, --fail-on-worse) this build is heavier; 2: only a stall (still
    open, stopped answering); 0: passed."""
    if climbing or closed or worse:
        return 1
    return 2 if stalled else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--python", required=True)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--minutes", type=float, default=25.0)
    ap.add_argument("--baseline", type=Path)
    ap.add_argument("--recent", type=Path)
    ap.add_argument("--launch", nargs=argparse.REMAINDER)
    ap.add_argument("--cores", default="0,1")
    ap.add_argument("--fail-on-worse", action="store_true")
    ap.add_argument("--engine", default="native", help="SPRIGCAST_ENGINE for the run: native (default); empty "
                                                       "leaves SprigCast to choose (the same engine)")
    ap.add_argument("--own-garden", action="store_true",
                    help="on someone's own PC: the soak gets a garden of its own and adds only the plugins they "
                         "don't have; afterwards their garden is back on and the soak's garden and plugins are gone")
    ap.add_argument("--only", default="", help="with --price-tags: these plugin ids only (comma-separated)")
    ap.add_argument("--price-tags", action="store_true",
                    help="instead of the soak: each plugin on air alone, its memory and CPU over a quiet bloom")
    ap.add_argument("--cycle", default=f"{CYCLE_PLUGINS_S},{CYCLE_RECORD_S},{CYCLE_REST_S}",
                    help="seconds of plugins, recording and rest in a cycle (shorter only to try the script)")
    args = ap.parse_args(argv)
    restore: dict = {}
    try:
        return _soak(args, restore)
    finally:
        running = restore.pop("_running", None)
        if running is not None and running.poll() is None:
            close(running, running.pid)
        if restore.get("made"):  # --own-garden: put their PC back as it was
            done = subprocess.run([args.python, "-c", RESTORE, json.dumps(restore)], check=False,
                                  capture_output=True, text=True, timeout=300)
            print((done.stdout.strip() or done.stderr[-2000:]), flush=True)


def _soak(args, restore: dict) -> int:
    plugins_s, record_s, rest_s = (float(x) for x in args.cycle.split(","))
    import psutil

    out: Path = args.out
    out.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    env.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--no-sandbox")
    # The engine streamers have, also in a build before 13, where a computer with only a software renderer (as a cloud
    # runner) got the older Python engine: one frame in 3.5 s on ubuntu-22.04's llvmpipe (build 7).
    if args.engine:
        env["SPRIGCAST_ENGINE"] = args.engine
    prep = subprocess.run([args.python, "-c", PREP] + (["price"] if args.price_tags else [])
                          + (["own"] if args.own_garden else []),
                          check=False, env=env, capture_output=True, text=True, timeout=600)
    line = next((ln for ln in prep.stdout.splitlines() if ln.startswith("SOAK-PREP ")), None)
    if line is None:
        print(prep.stdout[-3000:], prep.stderr[-3000:], sep="\n")
        print("FAIL: the garden couldn't be set up")
        return 1
    garden = json.loads(line.split(" ", 1)[1])
    restore.update(garden.get("restore") or {})
    print(f"Garden: {len(garden['plugins'])} plugins on '{garden['bloom']}'"
          + (f", {len(garden['failed'])} failed to load: {sorted(garden['failed'])}" if garden["failed"] else ""),
          flush=True)
    config = Path(garden["config"])
    (config / "api.json").unlink(missing_ok=True)

    cores = [int(c) for c in args.cores.split(",") if c.strip()]
    if cores and hasattr(psutil.Process(), "cpu_affinity"):  # Windows and Linux: SprigCast and its helpers inherit it
        psutil.Process().cpu_affinity(cores)
    command = args.launch or [args.python, "-m", "sprigcast.app.main"]
    env.setdefault("SPRIGCAST_LOG_DIR", str(out / "logs"))  # the whole log goes with the results
    log = open(out / "app-output.txt", "wb")  # noqa: SIM115 - open as long as SprigCast runs
    began = time.monotonic()
    proc = subprocess.Popen(command, env=env, stdout=log, stderr=subprocess.STDOUT)
    # explorer.exe <SprigCast.exe>: opened as a person opens it (its own environment, no output); followed by the pid
    # api.json names once it appears
    handed = Path(command[0]).name.lower() == "explorer.exe"
    restore["_running"] = None if handed else proc  # closed before anything is put back, whatever happens
    link = Link(config / "api.json", lambda: proc.poll() is None)
    try:
        while True:  # api.json appears once the API listens; the first answer can still take a while
            if not handed and proc.poll() is not None:
                raise ConnectionError("SprigCast closed while starting")
            if (config / "api.json").is_file():
                if handed:
                    try:
                        proc = Handed(int(json.loads((config / "api.json").read_text(encoding="utf-8"))["pid"]))
                    except (OSError, ValueError, KeyError, TypeError):
                        time.sleep(1)  # still being written
                        continue
                    restore["_running"] = proc
                break
            if time.monotonic() - began > 240:
                raise TimeoutError("no api.json after 240 s")
            time.sleep(1)
        ok, said = link.ask("app.info", wait=240 - (time.monotonic() - began))
        if not ok:
            raise ConnectionError(f"app.info said {said}")
    except (TimeoutError, ConnectionError) as exc:
        print(f"FAIL: no Control API after {time.monotonic() - began:.0f} s ({exc})", flush=True)
        why_stuck(proc, proc.pid, out)
        return 1
    start_s = time.monotonic() - began
    print(f"Control API up after {start_s:.1f} s", flush=True)
    pid = proc.pid  # a launcher that hands over is fine: its children are counted too
    try:  # newer builds name the app's own process in api.json
        pid = int(json.loads((config / "api.json").read_text(encoding="utf-8")).get("pid") or pid)
    except (OSError, ValueError, TypeError):
        pass
    meter = Meter(pid)

    try:  # still waking the plugins on a slow runner: up to 3 minutes for each of these
        ok, blooms = link.ask("blooms.list", wait=180)
        names = [b["name"] for b in (blooms or {}).get("blooms", []) if not b.get("folder")] if ok else []
        ok, listed = link.ask("sources.list", wait=180)
        sims = []
        for s in (listed or {}).get("sources", []) if ok else []:
            ok2, made = link.ask("plugins.simulations", wait=180, source=s.get("id"))
            for m in (made or {}).get("simulations", []) if ok2 else []:
                sims.append((s["id"], m["id"]))
    except (TimeoutError, ConnectionError) as exc:
        print(f"FAIL: SprigCast stopped answering after it started ({exc})", flush=True)
        still_open = proc.poll() is None
        why_stuck(proc, pid, out)
        return exit_code(False, not still_open, still_open)
    priced = {one["bloom"] for one in garden.get("priced", {}).values()}
    quiet = next((n for n in names if n != garden["bloom"] and n not in priced), garden["bloom"])
    others = [n for n in names if n != garden["bloom"] and n not in priced] or [garden["bloom"]]
    print(f"{len(names)} blooms, {len(sims)} plugin simulations", flush=True)

    if args.price_tags:
        only = {x.strip() for x in args.only.split(",") if x.strip()}
        return _price_tags(link, meter, garden, quiet, sims, proc, out, began, only)

    samples: list[dict] = []
    rests: list[dict] = []
    errors: list[str] = []
    crashed = False

    def sample(phase: str, cycle: int) -> None:
        samples.append({"t": round(time.monotonic() - began, 1), "phase": phase, "cycle": cycle, **meter.read()})

    def act(action: str, **fields) -> None:
        nonlocal crashed
        try:
            ok, said = link.ask(action, wait=90, **fields)
            if not ok and len(errors) < 50:
                errors.append(f"{action} {fields}: {said}")
        except (TimeoutError, ConnectionError) as exc:  # closed, or no answer in 90 s mid-soak: both fail it
            crashed = True
            errors.append(f"{action}: {exc}")

    def phase(name: str, seconds: float, cycle: int, every=None) -> None:
        end = time.monotonic() + seconds
        nxt = time.monotonic()
        while time.monotonic() < end and not crashed:
            if every is not None and time.monotonic() >= nxt:
                every()
                nxt += every.period
            time.sleep(min(SAMPLE_S, max(0.1, end - time.monotonic())))
            if proc.poll() is not None or not psutil.pid_exists(pid):
                errors.append(f"SprigCast closed during {name} (cycle {cycle})")
                return
            sample(name, cycle)

    cycle_s = plugins_s + record_s + rest_s
    cycles = max(2, round(args.minutes * 60 / cycle_s))
    for cycle in range(cycles):
        act("bloom.show", bloom=garden["bloom"])
        pending = list(sims)

        def fire(pending=pending):
            for _ in range(max(1, len(pending) // 5)):  # all of them within the plugin phase
                if pending:
                    source, sim = pending.pop()
                    act("plugins.simulate", source=source, simulation=sim)
        fire.period = SAMPLE_S
        phase("plugins", plugins_s, cycle, fire)
        act("record.start")
        turn = iter(others * 10)

        def switch(turn=turn):
            act("bloom.show", bloom=next(turn))
        switch.period = max(5.0, record_s / max(1, len(others)))
        phase("record", record_s, cycle, switch)
        act("record.stop")
        act("bloom.show", bloom=quiet)
        phase("rest", rest_s, cycle)
        if crashed or proc.poll() is not None:
            break
        rests.append({"cycle": cycle, **rest_reading([s for s in samples if s["cycle"] == cycle
                                                        and s["phase"] == "rest"])})
        try:  # helpers the app restarted itself (newer builds): flat memory can hide a helper that keeps dying
            ok, stats = link.ask("app.stats", wait=90)
            if ok and isinstance(stats, dict) and "helperRestarts" in stats:
                rests[-1]["all"]["restarts"] = stats["helperRestarts"]
        except (TimeoutError, ConnectionError):
            pass
        r = rests[-1]["all"]
        print(f"cycle {cycle + 1}/{cycles}: at rest {r['memory_mb']:.0f} MB, CPU {r['cpu']:.0f}%, "
              f"{r['threads']:.0f} threads, {r['procs']:.0f} processes", flush=True)

    alive = proc.poll() is None
    stalled = crashed and alive  # still open, but no answer in 90 s
    link.close()
    if crashed and alive:
        # No answer in 90 s mid-soak (build 8 on Linux: record.stop): what each thread was doing goes in the job
        # log, as when it stops answering at the start (the artifact can't always be opened).
        why_stuck(proc, pid, out)
        alive = False
    if alive:
        close(proc, pid)

    judged = rests[1:]  # the first cycle is the warm-up
    checks = judge(judged, cycle_s / 60)
    summary = summarize(samples, judged, start_s)
    result = {"summary": summary, "checks": checks, "errors": errors, "slow_answers": link.slow,
              "crashed": not alive or crashed, "stalled": stalled,
              "plugins": garden["plugins"], "rests": rests, "samples": samples}
    before = None
    if args.baseline and args.baseline.is_file():
        before = json.loads(args.baseline.read_text(encoding="utf-8")).get("summary")
        result["compare"] = compare(summary, before) if before else []
    recent = result["recent"] = against_recent(summary["rest_memory_mb"], recent_rests(args.recent))
    (out / "results.json").write_text(json.dumps(result, indent=1), encoding="utf-8")

    failed = [c for c in checks if c["climbing"]]
    worse = [r for r in result.get("compare", []) if r["worse"]]
    heavier = bool(recent and recent["worse"])
    lines = [f"## Soak test: {'FAILED' if failed or heavier or result['crashed'] else 'passed'}"
             + (f" ({args.engine} engine)" if args.engine else ""), "",
             (f"{summary['cycles']} cycles judged after a warm-up, {len(garden['plugins'])} plugins, "
             f"cores {args.cores}. Start {summary['start_s']} s; at rest {summary['rest_memory_mb']} MB and "
             f"{summary['rest_cpu']}% CPU; busy {summary['busy_cpu']}% CPU; peak {summary['peak_memory_mb']} MB."), ""]
    if result["crashed"]:
        lines += [("**SprigCast stayed open but stopped answering (90 s) during the soak.**" if stalled
                   else "**SprigCast closed during the soak.**"), ""]
    lines += ["| Check | First | Last | Rise | Verdict |", "|---|---|---|---|---|"]
    for c in checks:
        lines.append(f"| {c['check']} | {c.get('first', '')} | {c.get('last', '')} | {c.get('rise', '')} | "
                     f"{'**keeps climbing**' if c['climbing'] else 'steady'} |")
    if recent:
        lines += ["", f"Memory at rest: {recent['now']} MB, {recent['change']:+} MB beside the middle one of the last "
                      f"{recent['builds']} builds ({recent['usual']} MB; the most allowed is {RECENT_MB + RAISED_MB:+.0f})."
                  + (" **Something new keeps memory.**" if heavier else "")]
        if heavier and os.environ.get("GITHUB_ACTIONS"):
            print(f"::error::SprigCast rests at {recent['now']} MB, {recent['change']:+} MB beside the last builds. "
                  "Something new keeps memory: find it before this build is installed anywhere.")
    if result.get("compare"):
        lines += ["", "### Against the last build", "", "| | Last build | This build | Change |", "|---|---|---|---|"]
        for r in result["compare"]:
            lines.append(f"| {r['what']} | {r['before']} | {r['now']} | {r['change']:+}"
                         f"{' **worse**' if r['worse'] else ''} |")
    if errors:
        lines += ["", f"{len(errors)} Control API answers weren't ok (first 5):"] + [f"- {e}" for e in errors[:5]]
    if link.slow:
        lines += ["", f"{len(link.slow)} answers took over 5 s (first 5): " + ", ".join(link.slow[:5])]
    text = "\n".join(lines) + "\n"
    (out / "summary.md").write_text(text, encoding="utf-8")
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(text)
    print(text)
    _chart(result, out / "soak.png")
    return exit_code(bool(failed), result["crashed"] and not stalled, stalled, heavier or bool(args.fail_on_worse and worse))


PRICE_REST_S, PRICE_ON_S = 15, 30


def _price_tags(link, meter, garden: dict, quiet: str, sims: list, proc, out: Path, began: float,
                only: set[str] = frozenset()) -> int:
    """Each plugin on air alone (its own bloom), its events fired: memory and CPU over a quiet bloom just before,
    and what it left behind after. Written to price-tags.json and price-tags.md, heaviest CPU first."""
    def mean(readings: list[dict], key: str) -> float:
        return round(sum(r["all"][key] for r in readings) / max(1, len(readings)), 1)

    def watch(seconds: float, fire=()) -> list[dict]:
        got, end, pending = [], time.monotonic() + seconds, list(fire)
        while time.monotonic() < end and proc.poll() is None:
            for _ in range(2):
                if pending:
                    source, sim = pending.pop()
                    link.ask("plugins.simulate", wait=60, source=source, simulation=sim)
            time.sleep(SAMPLE_S)
            got.append(meter.read())
        return got

    tags = []
    link.ask("bloom.show", wait=120, bloom=quiet)
    watch(PRICE_REST_S * 2)  # settle first
    for kind, one in sorted(garden.get("priced", {}).items()):
        if only and kind not in only and kind != "(empty bloom)":
            continue
        if proc.poll() is not None:
            break
        base = watch(PRICE_REST_S)[-2:]
        link.ask("bloom.show", wait=120, bloom=one["bloom"])
        on = watch(PRICE_ON_S, [s for s in sims if s[0] == one["source"]])[-4:]
        link.ask("bloom.show", wait=120, bloom=quiet)
        after = watch(PRICE_REST_S)[-2:]
        tag = {"plugin": kind, "name": f"{one['name']} ({kind})" if one["name"] != kind else kind,
               "memory_mb": round(mean(on, "memory_mb") - mean(base, "memory_mb"), 1),
               "cpu": round(mean(on, "cpu") - mean(base, "cpu"), 1),
               "kept_after_mb": round(mean(after, "memory_mb") - mean(base, "memory_mb"), 1),
               "threads": round(mean(on, "threads") - mean(base, "threads"))}
        tags.append(tag)
        print(f"{one['name']}: {tag['cpu']:+.1f}% CPU, {tag['memory_mb']:+.0f} MB on air, "
              f"{tag['kept_after_mb']:+.0f} MB kept after", flush=True)
    close(proc, meter.main.pid)
    control = next((t for t in tags if t["plugin"] == "(empty bloom)"), None)
    if control is not None:  # what any bloom switch costs here: taken off every plugin's numbers
        tags.remove(control)
        for t in tags:
            t["cpu"] = round(t["cpu"] - control["cpu"], 1)  # memory isn't: an empty bloom's is settling noise
    tags.sort(key=lambda t: -t["cpu"])
    (out / "price-tags.json").write_text(json.dumps(tags, indent=1), encoding="utf-8")
    lines = ["## Plugin price tags", "", ("Each plugin on air alone with its events firing, against a quiet bloom "
             "just before. CPU in % of one core. Noise is a few points and ~10 MB."), "",
             "| Plugin | CPU | Memory on air | Kept after | Threads |", "|---|---|---|---|---|"]
    if control is not None:
        lines[2] += (f" An empty bloom cost {control['cpu']:+.1f} CPU points the same way; that is taken off "
                     "every CPU number.")
    lines += [f"| {t['name']} | {t['cpu']:+.1f} | {t['memory_mb']:+.0f} MB | {t['kept_after_mb']:+.0f} MB | "
              f"{t['threads']:+d} |" for t in tags]
    (out / "price-tags.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    return 0


def _chart(result: dict, path: Path) -> None:
    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        return
    s = result["samples"]
    t = [x["t"] / 60 for x in s]
    fig, (a, b) = plt.subplots(2, 1, figsize=(10, 6), sharex=True)
    a.plot(t, [x["all"]["memory_mb"] for x in s], color="#2a7", label="everything")
    a.plot(t, [x["roles"].get("main", {}).get("memory_mb", 0) for x in s], color="#57c", label="main")
    a.scatter([r_t for r_t in [next((x["t"] / 60 for x in reversed(s) if x["cycle"] == r["cycle"]), 0)
                               for r in result["rests"]]], [r["all"]["memory_mb"] for r in result["rests"]],
              color="#d33", zorder=3, label="rest readings")
    a.set_ylabel("MB (unique)")
    a.legend(loc="upper left")
    b.plot(t, [x["all"]["cpu"] for x in s], color="#e83")
    b.set_ylabel("% of one core")
    b.set_xlabel("minutes")
    fig.tight_layout()
    fig.savefig(path, dpi=110)


if __name__ == "__main__":
    sys.exit(main())
