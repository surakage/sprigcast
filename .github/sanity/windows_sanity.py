"""Windows sanity run on a GitHub runner (windows-sanity.yml): an installed SprigCast pinned to two CPU cores.

Not a low-end test: the runner has 4 vCPUs, no graphics card and a fast disk, and Windows can't cap it further. It
proves nothing broke on Windows: 10 starts, Optimize (its checks and plan, as the wizard runs them), a recording
of RECORD_S seconds with the Stream doctor's start check, 20 bloom switches. Everything goes into results.json
beside the logs. Standard library only (the runner's own Python); Optimize runs in the installed SprigCast's Python.

    python windows_sanity.py <install folder> <out folder> [record seconds]
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import shutil
import socket
import struct
import subprocess
import sys
import time
import winreg
from pathlib import Path

APP = Path(sys.argv[1])
OUT = Path(sys.argv[2])
RECORD_S = int(sys.argv[3]) if len(sys.argv) > 3 else 600
STARTS = 10
SWITCHES = 20
AFFINITY = "3"  # cores 0 and 1: what `start /affinity 3` takes (a hex mask)
CONFIG = Path(os.environ["LOCALAPPDATA"]) / "Slothbloom" / "SprigCast"
CONNECTION = Path(os.environ["APPDATA"]) / "SprigCast" / "connection.json"
LOGS = Path(os.environ["USERPROFILE"]) / "Documents" / "SprigCast" / "Logs"
results: dict = {"note": "2-core pinned on a GitHub Windows runner (4 vCPU, no graphics card): not low-end. It has "
                         "no OpenGL at all, so nothing is drawn and a recording holds no picture there",
                 "affinity_mask": AFFINITY, "starts": [], "optimize": None, "recording": None, "switches": None,
                 "failures": []}


def fail(what: str) -> None:
    print("FAIL", what, flush=True)
    results["failures"].append(what)


# Settings: the first start's pop-ups already answered, so nothing waits on a click ------------------------------

def preseed() -> None:
    """Qt keeps SprigCast's settings in HKCU\\Software\\Slothbloom\\SprigCast, a group a subkey, true as "true"."""
    for group, name in (("setup", "getting_started_done"), ("general", "optimized"), ("tour", "offered")):
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"Software\Slothbloom\SprigCast\{group}") as key:
            winreg.SetValueEx(key, name, 0, winreg.REG_SZ, "true")


# The Control API (a small copy of the testers' sc.py) -------------------------------------------------------------

class Client:
    def __init__(self, info: dict, timeout: float = 30):
        self.n = 0
        self.sock = socket.create_connection(("127.0.0.1", info["port"]), timeout=timeout)
        path = info.get("path", "/sprigcast")
        key = base64.b64encode(os.urandom(16)).decode()
        self.sock.sendall((f"GET {path} HTTP/1.1\r\nHost: 127.0.0.1:{info['port']}\r\nUpgrade: websocket\r\n"
                           f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
        head = b""
        while b"\r\n\r\n" not in head:
            c = self.sock.recv(1)
            if not c:
                raise ConnectionError("closed in handshake")
            head += c
        if b" 101 " not in head.split(b"\r\n")[0]:
            raise ConnectionError(f"handshake refused: {head.splitlines()[0]!r}")
        hello = self._recv()["hello"]
        msg = {"events": "none", "name": "Windows sanity"}
        if hello.get("auth"):
            secret = base64.b64encode(hashlib.sha256((info["password"] + hello["auth"]["salt"]).encode()).digest())
            msg["auth"] = base64.b64encode(hashlib.sha256(secret + hello["auth"]["challenge"].encode()).digest()).decode()
        self._send(msg)
        self._recv()

    def _send(self, obj) -> None:
        data = json.dumps(obj).encode()
        mask = os.urandom(4)
        n = len(data)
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
            op = b1 & 0x0F
            if op == 8:
                raise ConnectionError("closed by SprigCast")
            if op in (0, 1):
                buf += payload
                if b1 & 0x80:
                    return json.loads(buf)

    def do(self, action: str, **fields):
        """(ok, result or error, ms)."""
        self.n += 1
        rid = str(self.n)
        began = time.perf_counter()
        self._send({"id": rid, "do": action, **fields})
        while True:
            m = self._recv()
            if m.get("id") == rid:
                ms = 1000 * (time.perf_counter() - began)
                return (True, m.get("result"), ms) if m.get("ok") else (False, m.get("error"), ms)

    def close(self) -> None:
        try:
            self.sock.close()
        except OSError:
            pass


# Starting and stopping ----------------------------------------------------------------------------------------

def start(timeout: float = 180) -> tuple[int, Client, float]:
    """SprigCast pinned to two cores (its helpers inherit it). (pid, connected client, seconds to the API)."""
    for stale in (CONFIG / "api.json", CONNECTION):
        stale.unlink(missing_ok=True)
    began = time.monotonic()
    subprocess.run(["cmd", "/c", "start", "", "/affinity", AFFINITY, str(APP / "python" / "SprigCast.exe")], check=True)
    last = ""
    while time.monotonic() - began < timeout:
        try:
            info = json.loads((CONFIG / "api.json").read_text(encoding="utf-8"))
            pid = int(json.loads(CONNECTION.read_text(encoding="utf-8"))["pid"])
            client = Client(info)
            ok, _info, _ms = client.do("app.info")
            if ok:
                return pid, client, time.monotonic() - began
            client.close()
        except (OSError, ValueError, KeyError, ConnectionError) as exc:
            last = str(exc)
        time.sleep(0.5)
    raise TimeoutError(f"no Control API after {timeout:.0f} s ({last})")


def alive(pid: int) -> bool:
    out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True).stdout
    return str(pid) in out


def stop(pid: int, client: Client | None) -> float:
    """Closed as a person closes it (WM_CLOSE); forced after 30 s. Seconds it took (-1: forced)."""
    if client is not None:
        client.close()
    began = time.monotonic()
    subprocess.run(["taskkill", "/PID", str(pid)], capture_output=True)
    while time.monotonic() - began < 30:
        if not alive(pid):
            return time.monotonic() - began
        time.sleep(0.5)
    subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True)
    return -1.0


# The steps ---------------------------------------------------------------------------------------------------

def starts() -> None:
    for n in range(1, STARTS + 1):
        try:
            pid, client, took = start()
            time.sleep(8)  # a few seconds past the window, as the testers' start loop does
            if not alive(pid):
                fail(f"start {n}: SprigCast ended by itself")
                results["starts"].append({"n": n, "api_s": round(took, 1), "ok": False})
                continue
            closed = stop(pid, client)
            if closed < 0:
                fail(f"start {n}: didn't close within 30 s")
            results["starts"].append({"n": n, "api_s": round(took, 1), "close_s": round(closed, 1), "ok": closed >= 0})
        except Exception as exc:  # noqa: BLE001 (said in the results)
            fail(f"start {n}: {exc}")
            results["starts"].append({"n": n, "ok": False, "error": str(exc)})
        print("start", n, results["starts"][-1], flush=True)


OPTIMIZE = r'''
import ctypes, json, sys
k32 = ctypes.windll.kernel32  # pinned to the same two cores as the app (start /affinity 3), Dew row 182
k32.SetProcessAffinityMask(ctypes.c_void_p(k32.GetCurrentProcess()), ctypes.c_size_t(3))
from PySide6.QtWidgets import QApplication
app = QApplication([]); app.setOrganizationName("Slothbloom"); app.setApplicationName("SprigCast")
from sprigcast.app import lowend, optimize
from sprigcast.app.main import config_dir, load_collection
from sprigcast.core.gardens import Shelf
shelf = Shelf(config_dir()); path = shelf.garden_file(); col = load_collection(path)
p = optimize.PcProfile(wants_stream=False, wants_record=True)
found = {}
skip = set(sys.argv[1:])  # checks that crashed an earlier try
for check in optimize.CHECKS:
    if check.key == "upload" or check.key in skip or not check.when(p):
        continue  # (no stream from the runner: no upload test)
    print("check", check.key, file=sys.stderr, flush=True)  # the last one named is the one a crash was in
    try:
        found[check.key] = check.run(p)
    except Exception as exc:
        found[check.key] = f"failed: {exc}"
plan = optimize.plan(p, col, lowend.waiting_fps())
fps = plan.apply(); sizes = plan.sizes()
lowend.store_fps(fps, col, sizes) if fps or sizes else None
lowend.store_tier(lowend.tier(lowend.pc_facts()))
col.save(path); shelf.sync_path(col)
print(json.dumps({"checks": found, "quality": list(plan.quality), "recording": list(plan.recording),
                  "changes": [c.label for c in plan.changes], "notes": plan.notes, "tier": lowend.stored_tier()}),
      flush=True)
import os; os._exit(0)  # (Python's own exit here, with Qt and PyAV loaded, ended in an access violation on the runner)
'''


def run_optimize() -> None:
    """Optimize's checks and plan in the installed Python. A check that crashes it is said, then left out of a
    second try so the plan is still made and saved."""
    began = time.monotonic()
    crashed: list[str] = []
    results["optimize"] = {"error": "not run"}
    for _attempt in range(3):
        done = subprocess.run([str(APP / "python" / "python.exe"), "-c", OPTIMIZE, *crashed], capture_output=True,
                              text=True, timeout=600)
        line = (done.stdout.strip().splitlines() or [""])[-1]
        try:
            results["optimize"] = {**json.loads(line), "seconds": round(time.monotonic() - began, 1),
                                   "crashed_checks": crashed}
            break
        except ValueError:
            last = [ln.split()[1] for ln in done.stderr.splitlines() if ln.startswith("check ")]
            if done.returncode and last and last[-1] not in crashed:
                crashed.append(last[-1])
                fail(f"Optimize's {last[-1]} check crashed Python (exit {done.returncode:#x})")
                continue
            results["optimize"] = {"error": f"exit {done.returncode}: " + (done.stderr or done.stdout)[-3000:]}
            fail("Optimize didn't finish")
            break
    if results["optimize"].get("tier") is None and "error" not in results["optimize"]:
        fail("Optimize didn't save this PC's tier (row 178)")
    print("optimize", json.dumps(results["optimize"])[:600], flush=True)


def no_graphics() -> bool:
    """The newest log says SprigCast couldn't start any drawing here (GitHub's runners: Basic Render Driver, and
    Mesa's wglCreateContext fails too)."""
    logs = sorted(LOGS.glob("*.log"), key=lambda f: f.stat().st_mtime) if LOGS.is_dir() else []
    return bool(logs) and "graphics: no picture" in logs[-1].read_text(encoding="utf-8", errors="replace")


def record_and_switch() -> None:
    pid, client, took = start()
    try:
        ok, answer, _ms = client.do("record.start")
        warnings = None
        if not ok and isinstance(answer, dict) and "doctor" in json.dumps(answer):
            warnings = answer  # the doctor's start check: said in the results, then recorded anyway
            ok, answer, _ms = client.do("record.start", force=True)
        if not ok:
            fail(f"record.start: {answer}")
            return
        stats = []
        began = time.monotonic()
        while time.monotonic() - began < RECORD_S:
            time.sleep(30)
            if not alive(pid):
                fail("SprigCast ended while recording")
                return
            ok_s, s, _ = client.do("app.stats")
            ok_r, r, _ = client.do("record.status")
            stats.append({"t": round(time.monotonic() - began), "stats": s if ok_s else None, "record": r if ok_r else None})
        ok, stopped, _ms = client.do("record.stop")
        time.sleep(10)  # the file is closed (and made a plain MP4) in the background
        file = Path(stopped.get("file", "")) if ok and isinstance(stopped, dict) else None
        size = file.stat().st_size if file and file.is_file() else 0
        results["recording"] = {"seconds": RECORD_S, "doctor_warnings": warnings, "file": str(file or ""),
                                "mb": round(size / 1e6, 1), "start": answer, "stop": stopped, "samples": stats}
        print("recording", json.dumps({k: v for k, v in results["recording"].items() if k != "samples"})[:1500],
              json.dumps(stats[-1:])[:1500], flush=True)
        if size < 1e6:
            if no_graphics():
                results["recording"]["skipped"] = "this runner has no OpenGL at all (not even Mesa): no picture to record"
                print("recording: skipped, the runner can't draw a picture", flush=True)
            else:
                fail(f"the {RECORD_S} s recording is {size} bytes")
        ok, listed, _ms = client.do("blooms.list")
        blooms = [b["id"] for b in listed.get("blooms", [])] if ok else []
        times, errors = [], []
        for n in range(SWITCHES):
            if len(blooms) < 2:
                errors.append("fewer than two blooms")
                break
            ok, answer, ms = client.do("bloom.show", bloom=blooms[n % len(blooms)])
            times.append(round(ms))
            if not ok:
                errors.append(str(answer))
            time.sleep(1)
        ok_s, after, _ = client.do("app.stats")
        results["switches"] = {"blooms": len(blooms), "ms": times, "errors": errors,
                               "stats_after": after if ok_s else None}
        if errors or not alive(pid):
            fail(f"bloom switching: {errors or 'SprigCast ended'}")
        print("switches", results["switches"]["ms"], flush=True)
    finally:
        if alive(pid):
            stop(pid, client)


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    preseed()
    for step in (starts, run_optimize, record_and_switch):
        try:
            step()
        except Exception as exc:  # noqa: BLE001 (the next step still runs; the results say what broke)
            fail(f"{step.__name__}: {exc}")
    if LOGS.is_dir():
        shutil.copytree(LOGS, OUT / "Logs", dirs_exist_ok=True)
        said = [line for log in sorted(LOGS.glob("*.log"), key=lambda f: f.stat().st_mtime)[-2:]
                for line in log.read_text(encoding="utf-8", errors="replace").splitlines()
                if any(word in line for word in ("WARNING", "ERROR", "recording", "graphics", "engine", "Traceback"))]
        print("---- the last two logs' warnings, errors and recording lines ----", *said[-150:], sep="\n", flush=True)
    (OUT / "results.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(f"{len(results['failures'])} failure(s)", flush=True)
    return 1 if results["failures"] else 0


if __name__ == "__main__":
    sys.exit(main())
