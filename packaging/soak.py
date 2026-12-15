"""Soak test: run the built SprigCast for a while and fail when memory or CPU keeps climbing (user, 2026-12-09, S1).

Usage: soak.py <minutes> <command...> [--out soak.json] [--compare earlier-soak.json]
(CI: the bundled python.exe runs this with SprigCast.exe as the command, before a build is published.)

The start-up check (smoke.py) proves SprigCast starts. This one leaves it running, the way a stream does, and
watches SprigCast and every helper it starts (page helper, its page renderers, capture, captions...) as their own
rows. A helper that leaks shows as a steady climb: 0.6 test build 3's page helper grew about 20 MB a second, and
nothing failed until a tester's PC ran out of memory.

1. The garden gets a web page that draws every frame and a looping video, on two blooms.
2. SprigCast starts offscreen. Every SWITCH_EVERY_S the bloom on air changes through the Control API's web
   links (like a streamer switching scenes), so pages and videos sleep and wake over and over.
3. Every SAMPLE_EVERY_S each row's memory (private bytes, Task Manager's "Memory") and CPU is written down.
4. After the warm-up, a row fails when its memory climbs steadily (slope over the limit AND a real rise between
   the start and end of the run), or its CPU ends much higher than it started. SprigCast closing by itself fails.
5. --out writes the numbers (JSON) so the next build can be compared with this one; --compare prints this run
   beside an earlier one and warns (doesn't fail) where it got heavier.
Limits can be changed with SOAK_MEM_SLOPE_MB_H, SOAK_MEM_RISE_MB, SOAK_CPU_RISE.
"""
from __future__ import annotations

import json
import os
import re
import statistics
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path

SAMPLE_EVERY_S = 5.0
SWITCH_EVERY_S = 30.0
LINE_EVERY_S = 60.0
WARMUP_SHARE = 0.25  # the first quarter (at least WARMUP_MIN_S) is start-up: caches fill, pages load
WARMUP_MIN_S = 180.0
MEM_SLOPE_MB_H = float(os.environ.get("SOAK_MEM_SLOPE_MB_H", "120"))  # a climb this steep...
MEM_RISE_MB = float(os.environ.get("SOAK_MEM_RISE_MB", "40"))  # ...that also really added this much
CPU_RISE = float(os.environ.get("SOAK_CPU_RISE", "15"))  # % of one core, end of run against its start
# Warnings when this build is heavier than the one before (never a failure: a new feature may cost something)
COMPARE_MEM_SHARE, COMPARE_MEM_MB, COMPARE_CPU = 0.25, 30.0, 10.0

PAGE = """<!doctype html><html><body style="margin:0;background:#0e1311">
<canvas id="c" width="640" height="360"></canvas>
<script>
// Draws every frame and makes a little garbage each time, like an alert or chat overlay does.
const c = document.getElementById("c"), g = c.getContext("2d");
let n = 0;
function draw() {
  n++;
  g.fillStyle = `hsl(${n % 360} 60% 30%)`; g.fillRect(0, 0, 640, 360);
  g.fillStyle = "#f2f7f3"; g.font = "48px sans-serif"; g.fillText("Soak " + n, 40, 200);
  const words = Array.from({length: 50}, (_, i) => ({i, text: "chat line " + (n + i)}));
  document.title = words[n % 50].text;
  requestAnimationFrame(draw);
}
draw();
</script></body></html>
"""

SETUP = """
import json, sys
from PySide6.QtCore import QCoreApplication, QSettings
QCoreApplication.setOrganizationName("Slothbloom")
QCoreApplication.setApplicationName("SprigCast")
from sprigcast.app import crash_report, getting_started, logbook
from sprigcast.app.control_server import WEB_DOOR
from sprigcast.app.main import config_dir, load_collection
from sprigcast.core.gardens import Shelf
from sprigcast.core.scene import SourceConfig
settings = QSettings()
settings.setValue(getting_started.DONE, True)  # its window would ask to replace the blooms
settings.setValue(WEB_DOOR, True)  # web links on, so this check can switch blooms like a Stream Deck does
settings.sync()
(config_dir() / crash_report.MARK).unlink(missing_ok=True)  # a run ended by force would ask about safe mode
path = Shelf(config_dir()).garden_file()
path.parent.mkdir(parents=True, exist_ok=True)
garden = load_collection(path)
for c in garden.canvases:  # what even the build machine's software renderer keeps up with
    c.width, c.height = (640, 360) if c.width >= c.height else (360, 640)
    c.fps = 30
canvas = next(c for c in garden.canvases if c.enabled)
first = garden.scene(garden.active_scenes.get(canvas.id) or garden.scenes_for(canvas.id)[0].id)
second = garden.new_bloom("Soak B", [c.id for c in garden.canvases if c.enabled])
page = SourceConfig(id=garden.new_id("browser"), kind="browser", name="Soak page",
                    settings={"file": sys.argv[2], "width": 640, "height": 360, "fps": 30})
clip = SourceConfig(id=garden.new_id("media"), kind="media", name="Soak clip",
                    settings={"path": sys.argv[1], "loop": True})
garden.sources += [page, clip]
garden.own_sprig(first, page.id, (640, 360), page.name)
garden.own_sprig(first, clip.id, (320, 180), clip.name)
garden.own_sprig(second, clip.id, (320, 180), clip.name + " B")
garden.save(path)
print(json.dumps({"garden": str(path), "logs": str(logbook.log_dir()), "api": str(config_dir() / "api.json"),
                  "blooms": [first.name, second.name]}))
"""


# ---- Rows: SprigCast and each kind of helper -------------------------------------------------------------------

def role(name: str, cmdline: list[str], is_root: bool) -> str:
    """Which row a process counts in."""
    if is_root:
        return "SprigCast"
    low = name.lower()
    text = " ".join(cmdline).lower()
    if "qtwebengineprocess" in low or (low.startswith("sprigcastpages") and "--type=" in text):
        return "page renderers"  # Chromium's own processes (Qt WebEngine's, or CEF's under SprigCastPages)
    if "browser_helper" in text or low.startswith("sprigcastpages"):
        return "page helper"
    if low.startswith("sprigcastcapture"):
        return "capture helper"
    if low.startswith("sprigcastcaptions"):
        return "captions helper"
    if low.startswith("sprigcastvst"):
        return "VST helper"
    if "sprigcast" in low or "python" in low:
        for word in ("phone", "sound", "camera", "screen"):
            if word in text:
                return f"{word} helper"
        return "other helper"
    return low.removesuffix(".exe")


def _private_mb(proc) -> float:
    info = proc.memory_info()
    return getattr(info, "private", None) or info.rss  # Windows: private bytes; elsewhere resident memory


class Watcher:
    """Memory and CPU of SprigCast's process tree, summed per row."""

    def __init__(self, pid: int):
        import psutil

        self.psutil = psutil
        self.root = psutil.Process(pid)
        self.seen: dict[int, object] = {}  # pid -> Process, kept so cpu_percent has its last reading
        self.pids: dict[str, set[int]] = {}
        self.cores = psutil.cpu_count() or 1

    def sample(self) -> dict[str, tuple[float, float, int]]:
        """{row: (memory MB, CPU % of one core, processes)}"""
        try:
            procs = [self.root, *self.root.children(recursive=True)]
        except self.psutil.Error:
            return {}
        rows: dict[str, list[float]] = {}
        for proc in procs:
            known = self.seen.get(proc.pid)
            if known is None or known.create_time() != proc.create_time():
                self.seen[proc.pid] = known = proc
                known.cpu_percent(None)  # the first call only starts the clock
            try:
                name = role(known.name(), known.cmdline(), known.pid == self.root.pid)
                mem = _private_mb(known) / 1e6
                cpu = known.cpu_percent(None)
            except self.psutil.Error:
                continue
            self.pids.setdefault(name, set()).add(known.pid)
            row = rows.setdefault(name, [0.0, 0.0, 0])
            row[0] += mem
            row[1] += cpu
            row[2] += 1
        return {k: (v[0], v[1], int(v[2])) for k, v in rows.items()}


# ---- Judging a run (pure: unit-tested in tests/test_soak.py) ----------------------------------------------------

def slope(points: list[tuple[float, float]]) -> float:
    """Least-squares slope of (seconds, value), per hour."""
    if len(points) < 2:
        return 0.0
    mean_t = statistics.fmean(t for t, _ in points)
    mean_v = statistics.fmean(v for _, v in points)
    spread = sum((t - mean_t) ** 2 for t, _ in points)
    if spread == 0:
        return 0.0
    return 3600.0 * sum((t - mean_t) * (v - mean_v) for t, v in points) / spread


def summarize(samples: dict[str, list[tuple[float, float, float]]], seconds: float) -> dict[str, dict]:
    """Per row: start/end/peak memory, slope after warm-up, rise, and CPU at the start and end of the steady part."""
    warmup = max(WARMUP_MIN_S, WARMUP_SHARE * seconds)
    out = {}
    for name, points in samples.items():
        steady = [p for p in points if p[0] >= warmup] or points
        tenth = max(1, len(steady) // 10)
        third = max(1, len(steady) // 3)
        mems = [(t, m) for t, m, _ in steady]
        out[name] = {
            "start_mb": round(points[0][1], 1),
            "end_mb": round(points[-1][1], 1),
            "peak_mb": round(max(m for _, m, _ in points), 1),
            "slope_mb_h": round(slope(mems), 1),
            "rise_mb": round(statistics.median(m for _, m, _ in steady[-tenth:])
                             - statistics.median(m for _, m, _ in steady[:tenth]), 1),
            "cpu_start": round(statistics.fmean(c for _, _, c in steady[:third]), 1),
            "cpu_end": round(statistics.fmean(c for _, _, c in steady[-third:]), 1),
            "cpu_mean": round(statistics.fmean(c for _, _, c in points), 1),
            "samples": len(points),
        }
    return out


def failures(summary: dict[str, dict]) -> list[str]:
    found = []
    for name, row in summary.items():
        if row["slope_mb_h"] > MEM_SLOPE_MB_H and row["rise_mb"] > MEM_RISE_MB:
            found.append(f"{name}: memory keeps climbing ({row['slope_mb_h']:+.0f} MB per hour, "
                         f"+{row['rise_mb']:.0f} MB after the warm-up; {row['start_mb']:.0f} -> {row['end_mb']:.0f} MB)")
        rise = row["cpu_end"] - row["cpu_start"]
        if rise > CPU_RISE and row["cpu_end"] > 1.5 * max(row["cpu_start"], 1.0):
            found.append(f"{name}: CPU keeps climbing ({row['cpu_start']:.0f}% -> {row['cpu_end']:.0f}% of one core)")
    return found


_RESTART = re.compile(r"^\S+ \S+ (?:WARNING|INFO|ERROR) [\w.]+: (.*?helper)\b[^\n]*?(?:starting it again|started again)"
                      r"(?:[^\n]*?\(and (\d+) more like it held back\))?", re.MULTILINE)
RESTARTS_ALLOWED = 2  # a helper may stop once or twice (a page that crashed); more is a helper that can't stay up


def restarts(log_text: str) -> dict[str, int]:
    """How often each helper was started again, from the run's log ("browser helper stopped (code 1): starting it
    again (and 4 more like it held back)" counts 5)."""
    counts: dict[str, int] = {}
    for match in _RESTART.finditer(log_text):
        name = match.group(1).strip().split(": ")[-1]
        counts[name] = counts.get(name, 0) + 1 + int(match.group(2) or 0)
    return counts


def compare(now: dict[str, dict], before: dict[str, dict]) -> tuple[list[str], list[str]]:
    """(lines to print, warnings) for this run beside an earlier build's."""
    lines, warnings = [], []
    for name in sorted(set(now) | set(before)):
        a, b = before.get(name), now.get(name)
        if a is None or b is None:
            lines.append(f"  {name:<16} {'only in this build' if a is None else 'only in the earlier build'}")
            continue
        lines.append(f"  {name:<16} end {a['end_mb']:7.0f} -> {b['end_mb']:7.0f} MB   "
                     f"climb {a['slope_mb_h']:+7.0f} -> {b['slope_mb_h']:+7.0f} MB/h   "
                     f"CPU {a['cpu_mean']:5.1f} -> {b['cpu_mean']:5.1f}%")
        if b["end_mb"] > a["end_mb"] * (1 + COMPARE_MEM_SHARE) + COMPARE_MEM_MB:
            warnings.append(f"{name} ends with {b['end_mb']:.0f} MB, the earlier build {a['end_mb']:.0f} MB")
        if b["cpu_mean"] > a["cpu_mean"] + COMPARE_CPU:
            warnings.append(f"{name} uses {b['cpu_mean']:.0f}% CPU, the earlier build {a['cpu_mean']:.0f}%")
    return lines, warnings


# ---- Running it ------------------------------------------------------------------------------------------------

def _switcher(api_file: Path, blooms: list[str], stop: threading.Event, said: list[str]) -> None:
    """Every SWITCH_EVERY_S, put the other bloom on air through the web links (bloom.show)."""
    deadline = time.monotonic() + 120
    while not api_file.is_file():
        if stop.wait(1.0) or time.monotonic() > deadline:
            said.append("api.json never appeared: blooms weren't switched")
            return
    info = json.loads(api_file.read_text(encoding="utf-8-sig"))
    port, key = info.get("port", 4455), info.get("password", "")
    turn, done, refused = 0, 0, 0
    while not stop.wait(SWITCH_EVERY_S):
        turn += 1
        query = urllib.parse.urlencode({"bloom": blooms[turn % len(blooms)]})
        request = urllib.request.Request(f"http://127.0.0.1:{port}/api/bloom.show?{query}",
                                         headers={"Authorization": f"Bearer {key}"})
        try:
            with urllib.request.urlopen(request, timeout=10) as answer:
                ok = json.loads(answer.read().decode("utf-8")).get("ok")
        except (OSError, ValueError) as exc:
            ok = False
            if refused == 0:
                said.append(f"first refused switch: {exc}")
        if ok:
            done += 1
        else:
            refused += 1
        said[:] = [s for s in said if not s.startswith("switches:")] + [f"switches: {done} done, {refused} refused"]


def main() -> int:
    sys.stdout.reconfigure(errors="replace")
    args = sys.argv[1:]
    out_file = compare_file = None
    for flag in ("--out", "--compare"):
        if flag in args:
            i = args.index(flag)
            value = Path(args[i + 1])
            del args[i:i + 2]
            if flag == "--out":
                out_file = value
            else:
                compare_file = value
    minutes, command = float(args[0]), args[1:]
    seconds = minutes * 60
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import smoke  # the same test video

    work = Path(tempfile.mkdtemp(prefix="sprigcast-soak-"))
    clip, page = work / "soak clip.mp4", work / "soak page.html"
    subprocess.run([sys.executable, "-I", "-c", smoke.CLIP, str(clip)], check=True, timeout=120)
    page.write_text(PAGE, encoding="utf-8")
    paths = json.loads(subprocess.run([sys.executable, "-I", "-c", SETUP, str(clip), str(page)], check=True,
                                      timeout=120, capture_output=True, text=True).stdout.strip().splitlines()[-1])
    print(f"Soak: {minutes:g} min, blooms {' and '.join(paths['blooms'])} switching every {SWITCH_EVERY_S:.0f} s, "
          f"a web page drawing every frame and a looping video. Limits: memory {MEM_SLOPE_MB_H:g} MB/h with "
          f"+{MEM_RISE_MB:g} MB, CPU +{CPU_RISE:g}% of one core.", flush=True)
    logs = Path(paths["logs"])
    day_log = logs / f"sprigcast {time.strftime('%Y-%m-%d')}.log"
    log_from = day_log.stat().st_size if day_log.is_file() else 0

    env = dict(os.environ, QT_QPA_PLATFORM="offscreen")
    output = work / "app output.txt"
    with output.open("wb") as sink:
        proc = subprocess.Popen(command, env=env, stdin=subprocess.DEVNULL, stdout=sink, stderr=subprocess.STDOUT)
    watcher = Watcher(proc.pid)
    stop, said = threading.Event(), []
    threading.Thread(target=_switcher, args=(Path(paths["api"]), paths["blooms"], stop, said), daemon=True).start()
    samples: dict[str, list[tuple[float, float, float]]] = {}
    began = time.monotonic()
    next_line = began
    closed_early = False
    while time.monotonic() - began < seconds:
        time.sleep(SAMPLE_EVERY_S)
        if proc.poll() is not None:
            closed_early = True
            break
        now = time.monotonic() - began
        for name, (mem, cpu, _count) in watcher.sample().items():
            samples.setdefault(name, []).append((now, mem, cpu))
        if time.monotonic() >= next_line:
            rows = "  ".join(f"{n} {v[-1][1]:.0f} MB {v[-1][2]:.0f}%" for n, v in sorted(samples.items()))
            print(f"  {now / 60:5.1f} min  {rows}  ({'; '.join(said) or 'no switches yet'})", flush=True)
            next_line += LINE_EVERY_S
    stop.set()
    if not closed_early:
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"] if sys.platform == "win32"
                       else ["kill", "-9", str(proc.pid)], capture_output=True, timeout=30, check=False)
        try:
            proc.wait(30)
        except subprocess.TimeoutExpired:
            proc.kill()

    summary = summarize(samples, seconds)
    print("\nRow              start     end    peak   climb after warm-up   CPU start -> end   processes", flush=True)
    for name, row in sorted(summary.items()):
        print(f"  {name:<16} {row['start_mb']:5.0f}  {row['end_mb']:6.0f}  {row['peak_mb']:6.0f} MB  "
              f"{row['slope_mb_h']:+7.0f} MB/h (+{row['rise_mb']:.0f})   {row['cpu_start']:5.1f} -> {row['cpu_end']:5.1f}%"
              f"   {len(watcher.pids.get(name, ()))}", flush=True)
    for line in said:
        print(f"  {line}", flush=True)
    failed = failures(summary)
    if closed_early:
        failed.append(f"SprigCast closed by itself after {(time.monotonic() - began) / 60:.1f} min "
                      f"(exit {proc.returncode})")
    if "SprigCast" not in summary:
        failed.append("SprigCast was never measured")
    log_text = day_log.read_bytes()[log_from:].decode("utf-8", "replace") if day_log.is_file() else ""
    for name, count in restarts(log_text).items():
        print(f"  {name} was started again {count} time{'' if count == 1 else 's'}", flush=True)
        if count > RESTARTS_ALLOWED:
            failed.append(f"{name} keeps stopping: started again {count} times")
    if any(s.startswith("api.json never") for s in said):
        print(f"::warning::soak: {said[0]}", flush=True)

    if out_file is not None:
        out_file.write_text(json.dumps({"minutes": minutes, "rows": summary, "failed": failed}, indent=1),
                            encoding="utf-8")
    if compare_file is not None and compare_file.is_file():
        before = json.loads(compare_file.read_text(encoding="utf-8")).get("rows", {})
        lines, warnings = compare(summary, before)
        print("\nBeside the build before:", flush=True)
        for line in lines:
            print(line, flush=True)
        for warning in warnings:
            print(f"::warning::soak: {warning}", flush=True)
    elif compare_file is not None:
        print("\n(No earlier soak to compare with.)", flush=True)

    if failed:
        print(f"----- {day_log.name} (this run, last 30 KB) -----\n{log_text[-30000:]}----- end of log -----", flush=True)
        for line in failed:
            print(f"SOAK FAILED: {line}", flush=True)
        return 1
    print(f"Soak OK: {minutes:g} min, nothing kept climbing", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
