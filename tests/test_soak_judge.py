""".github/sanity/soak.py (S1): what counts as "keeps climbing", and the build-vs-build compare."""
from __future__ import annotations

import importlib.util
import random
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("soak", ROOT / ".github" / "sanity" / "soak.py")
soak = importlib.util.module_from_spec(spec)
sys.modules["soak"] = soak
spec.loader.exec_module(soak)

CYCLE_MIN = 2.5


def rests(memory, cpu=None, threads=None, helper=None, procs=None):
    out = []
    for i, mb in enumerate(memory):
        roles = {"main": {"memory_mb": mb, "cpu": 0, "threads": 0, "handles": 0, "procs": 1}}
        if helper is not None:
            roles["browser_helper"] = {"memory_mb": helper[i], "cpu": 0, "threads": 0, "handles": 0, "procs": 1}
        out.append({"all": {"memory_mb": mb + (helper[i] if helper else 0), "cpu": cpu[i] if cpu else 20.0,
                            "threads": threads[i] if threads else 80, "handles": 300,
                            "procs": procs[i] if procs else 3}, "roles": roles})
    return out


def verdict(checks, name):
    return next(c for c in checks if c["check"].startswith(name))["climbing"]


def test_flat_with_noise_passes():
    rnd = random.Random(1)
    checks = soak.judge(rests([700 + rnd.uniform(-25, 25) for _ in range(9)]), CYCLE_MIN)
    assert not any(c["climbing"] for c in checks)


def test_a_steady_climb_fails():
    checks = soak.judge(rests([700 + 15 * i for i in range(9)]), CYCLE_MIN)  # 6 MB a minute
    assert verdict(checks, "memory, everything") and verdict(checks, "memory, main")


def test_one_step_then_flat_passes():
    """A cache filling or a helper starting once is a step, not a leak."""
    checks = soak.judge(rests([700, 700, 702, 790, 791, 789, 790, 792, 790]), CYCLE_MIN)
    assert not verdict(checks, "memory, everything")


def test_a_helper_climbing_alone_fails_even_when_the_total_hides_it():
    main = [700 - 8 * i for i in range(9)]  # the app gives some back
    helper = [150 + 8 * i for i in range(9)]  # the helper keeps it
    checks = soak.judge(rests(main, helper=helper), CYCLE_MIN)
    assert verdict(checks, "memory, browser_helper") and not verdict(checks, "memory, everything")


def test_cpu_threads_and_helpers_climbing_fail():
    checks = soak.judge(rests([700] * 9, cpu=[10, 11, 14, 18, 22, 25, 30, 33, 36],
                              threads=[80 + 6 * i for i in range(9)], procs=[3, 3, 4, 4, 5, 5, 6, 6, 7]), CYCLE_MIN)
    assert verdict(checks, "CPU") and verdict(checks, "threads") and verdict(checks, "helper processes")


def test_too_few_cycles_are_not_judged():
    checks = soak.judge(rests([700, 800, 900]), CYCLE_MIN)
    assert not verdict(checks, "memory, everything")


def test_build_vs_build_flags_only_clear_regressions():
    before = {"rest_memory_mb": 700, "peak_memory_mb": 900, "rest_cpu": 20, "busy_cpu": 60, "start_s": 8}
    now = {"rest_memory_mb": 720, "peak_memory_mb": 1200, "rest_cpu": 21, "busy_cpu": 90, "start_s": 8.5}
    worse = {r["what"] for r in soak.compare(now, before) if r["worse"]}
    assert worse == {"peak_memory_mb", "busy_cpu"}


def test_rest_reading_is_the_mean_of_the_last_samples():
    samples = [{"all": {"memory_mb": m, "cpu": 0, "threads": 0, "handles": 0, "procs": 1},
                "roles": {"main": {"memory_mb": m, "cpu": 0, "threads": 0, "handles": 0, "procs": 1}}}
               for m in (900, 600, 610, 620)]
    assert soak.rest_reading(samples)["all"]["memory_mb"] == 610


def test_helpers_are_named_by_the_module_they_run():
    code = "import sys; sys.path[:0] = [p for p in sys.argv[1:] if p]; from sprigcast.app.browser_helper import serve"
    assert soak.role_of("python3.12", ["-I", "-c", code]) == "browser_helper"
    assert soak.role_of("QtWebEngineProcess", ["--type=renderer"]) == "qtwebengineprocess"


def test_helpers_restarting_fail_when_the_app_says_so():
    readings = rests([700] * 6)
    for i, r in enumerate(readings):
        r["all"]["restarts"] = i
    assert verdict(soak.judge(readings, CYCLE_MIN), "helper restarts")
    assert not any(c["check"] == "helper restarts" for c in soak.judge(rests([700] * 6), CYCLE_MIN))


def test_a_slow_first_answer_is_asked_again_not_failed(tmp_path, monkeypatch):
    """test-0.6-6: the API was up, then blooms.list took longer than one socket timeout while plugins woke."""
    calls = []

    class Slow:
        def __init__(self, info, timeout=30):
            self.sock = type("S", (), {"settimeout": lambda *_: None, "close": lambda *_: None})()

        def do(self, action, **fields):
            calls.append(action)
            if len(calls) < 3:
                raise TimeoutError("timed out")
            return True, {"blooms": []}

    monkeypatch.setattr(soak, "Client", Slow)
    monkeypatch.setattr(soak.time, "sleep", lambda s: None)
    info = tmp_path / "api.json"
    info.write_text('{"port": 1}', encoding="utf-8")
    link = soak.Link(info, lambda: True)
    assert link.ask("blooms.list", wait=60) == (True, {"blooms": []}) and len(calls) == 3


def test_an_app_that_never_answers_or_closes_fails(tmp_path, monkeypatch):
    class Never:
        def __init__(self, info, timeout=30):
            raise ConnectionRefusedError("refused")

    monkeypatch.setattr(soak, "Client", Never)
    monkeypatch.setattr(soak.time, "sleep", lambda s: None)
    info = tmp_path / "api.json"
    info.write_text('{"port": 1}', encoding="utf-8")
    clock = iter(range(0, 1000, 10))
    monkeypatch.setattr(soak.time, "monotonic", lambda: next(clock))
    import pytest

    with pytest.raises(TimeoutError):
        soak.Link(info, lambda: True).ask("blooms.list", wait=60)
    with pytest.raises(ConnectionError):
        soak.Link(info, lambda: False).ask("blooms.list", wait=60)


@pytest.mark.skipif(sys.platform == "win32", reason="SIGABRT stack dumps are for Linux and macOS")
def test_a_stuck_app_shows_what_each_thread_was_doing(tmp_path, monkeypatch, capsys):
    # build 7 on Linux (2026-12-10): the job log only said "no answer in 180 s"
    import subprocess
    import time

    logs = tmp_path / "logs"
    logs.mkdir()
    monkeypatch.setenv("SPRIGCAST_LOG_DIR", str(logs))
    (tmp_path / "app-output.txt").write_text(
        "INFO sprigcast.core.pacing: everything waited 2986 ms; busy then: warm files\nINFO fine\n", encoding="utf-8")
    child = (f"import faulthandler, time\nf = open({str(logs / 'crash.log')!r}, 'a')\n"
             "faulthandler.enable(file=f, all_threads=True)\nprint('ready', flush=True)\n"
             "def stuck_on_the_window_thread():\n    time.sleep(60)\nstuck_on_the_window_thread()\n")
    proc = subprocess.Popen([sys.executable, "-c", child], stdout=subprocess.PIPE, text=True)
    assert proc.stdout.readline().strip() == "ready"
    began = time.monotonic()
    soak.why_stuck(proc, proc.pid, tmp_path)
    assert proc.poll() is not None and time.monotonic() - began < 20
    said = capsys.readouterr().out
    assert "everything waited 2986 ms" in said and "INFO fine" not in said
    assert "stuck_on_the_window_thread" in said
    assert "stuck_on_the_window_thread" in (tmp_path / "crash.log").read_text(encoding="utf-8")


def test_a_signed_mac_app_is_still_measured(monkeypatch):
    """Mac arm, build 11: unique memory needs task_for_pid, which a hardened-runtime app refuses, and every reading
    came back 0 because the whole process was skipped. Resident memory stands in."""
    import os

    import psutil

    def refused(self):
        raise psutil.AccessDenied(self.pid)

    monkeypatch.setattr(psutil.Process, "memory_full_info", refused)
    monkeypatch.setattr(psutil.Process, "num_fds", refused, raising=False)
    got = soak.Meter(os.getpid()).read()
    assert got["all"]["procs"] >= 1 and got["all"]["memory_mb"] > 0 and got["all"]["threads"] >= 1


def test_exit_code_tells_a_stall_from_a_climb_or_a_close():
    assert soak.exit_code(False, False, False) == 0
    assert soak.exit_code(False, False, True) == 2  # still open, stopped answering: the workflow decides
    assert soak.exit_code(True, False, True) == 1  # a climb fails whatever else happened
    assert soak.exit_code(False, True, False) == 1  # SprigCast closed
    assert soak.exit_code(False, False, True, worse=True) == 1


# Memory at rest of test builds 0.7-12 to 0.7-17 on GitHub's Linux machine; 0.7-18 kept old card pictures (#3220)
LAST_BUILDS = [582.9, 575.5, 570.8, 571.2, 579.0, 571.7]


def test_build_18_would_have_failed_beside_the_builds_before_it():
    assert soak.against_recent(644.3, LAST_BUILDS)["worse"]
    for i, mb in enumerate(LAST_BUILDS):  # and none of the others
        assert not soak.against_recent(mb, LAST_BUILDS[:i] + LAST_BUILDS[i + 1:])["worse"]


def test_a_heavy_build_does_not_become_the_new_normal():
    assert soak.against_recent(644.0, [*LAST_BUILDS[2:], 644.3, 650.0])["worse"]


def test_too_few_builds_or_no_reading_judge_nothing():
    assert soak.against_recent(900.0, LAST_BUILDS[:2]) is None
    assert soak.against_recent(None, LAST_BUILDS) is None


def test_recent_builds_are_read_from_a_folder(tmp_path):
    import json
    for i, mb in enumerate((570.8, 571.2, None)):
        (tmp_path / f"b{i}.json").write_text(json.dumps({"summary": {"rest_memory_mb": mb}}), encoding="utf-8")
    (tmp_path / "cut.json").write_text("{", encoding="utf-8")
    assert soak.recent_rests(tmp_path) == [570.8, 571.2]
    assert soak.recent_rests(None) == [] and soak.recent_rests(tmp_path / "none") == []


def test_the_linux_soak_gets_the_recent_builds():
    text = (ROOT / ".github" / "workflows" / "desktop-builds.yml").read_text(encoding="utf-8")
    assert '--recent "$RUNNER_TEMP/recent"' in text[text.index("  soak-linux:"):]
