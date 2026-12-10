"""packaging/soak.py's judging: a steady climb fails, a flat or settling run passes, rows come from the right processes."""

import importlib.util
from pathlib import Path

_spec = importlib.util.spec_from_file_location("soak", Path(__file__).parents[1] / "packaging" / "soak.py")
soak = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(soak)


def _run(memory, cpu=lambda t: 10.0, minutes=20):
    seconds = minutes * 60
    return {"page helper": [(t, memory(t), cpu(t)) for t in range(5, seconds + 1, 5)]}, seconds


def test_flat_memory_passes():
    samples, seconds = _run(lambda t: 300.0 + (t % 20) / 10)
    assert soak.failures(soak.summarize(samples, seconds)) == []


def test_a_leak_fails():
    # 0.6 test build 3's page helper: about 20 MB a second
    samples, seconds = _run(lambda t: 300.0 + 20 * t)
    found = soak.failures(soak.summarize(samples, seconds))
    assert len(found) == 1 and found[0].startswith("page helper: memory keeps climbing")


def test_a_slow_leak_fails():
    samples, seconds = _run(lambda t: 300.0 + t * 400 / 3600)  # 400 MB an hour
    assert soak.failures(soak.summarize(samples, seconds))


def test_growth_only_during_warm_up_passes():
    samples, seconds = _run(lambda t: 300.0 + min(t, 200) * 2)  # caches fill, then flat
    assert soak.failures(soak.summarize(samples, seconds)) == []


def test_cpu_climb_fails():
    samples, seconds = _run(lambda t: 300.0, cpu=lambda t: 5 + t / 30)
    found = soak.failures(soak.summarize(samples, seconds))
    assert any("CPU keeps climbing" in line for line in found)


def test_roles():
    assert soak.role("SprigCast.exe", [], True) == "SprigCast"
    assert soak.role("SprigCast.exe", ["x", "-c", "from sprigcast.app.browser_helper import serve"], False) == "page helper"
    assert soak.role("QtWebEngineProcess.exe", [], False) == "page renderers"
    assert soak.role("SprigCastCapture.exe", [], False) == "capture helper"


def test_compare_warns_on_heavier_build():
    before = {"SprigCast": {"end_mb": 400, "slope_mb_h": 0, "cpu_mean": 20}}
    now = {"SprigCast": {"end_mb": 600, "slope_mb_h": 5, "cpu_mean": 35}, "page helper": {"end_mb": 90}}
    lines, warnings = soak.compare(now, before)
    assert len(warnings) == 2 and any("only in this build" in line for line in lines)


def test_restarts_from_the_log():
    text = ("2026-12-09 21:29:16,239 WARNING sprigcast.app.browser_helper: browser helper stopped (code 1): starting it again\n"
            "2026-12-09 21:29:35,378 WARNING sprigcast.app.browser_helper: browser helper stopped (code 1): starting it "
            "again (and 3 more like it held back)\n"
            "2026-12-09 21:30:00,000 WARNING sprigcast.app.capture_helper: capture helper ended by itself (exit code 5) "
            "with 1 capture running: started again when it is needed\n"
            "2026-12-09 21:30:01,000 INFO sprigcast.core.pacing: memory now (after a bloom switch)\n")
    assert soak.restarts(text) == {"browser helper": 5, "capture helper": 1}
