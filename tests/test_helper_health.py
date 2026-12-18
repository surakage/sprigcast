"""The health line in reports (upgrade list S5): memory, CPU and helper restarts this run, numbers only."""

from sprigcast.core import helper_health
from sprigcast.core.systems import MACHINE


def test_the_health_line_names_memory_cpu_and_restarts(monkeypatch):
    monkeypatch.setattr(helper_health, "RESTARTS", helper_health.Counter())
    monkeypatch.setattr(helper_health, "WHY", {})
    assert helper_health.line().endswith("helper restarts: none")
    helper_health.note_restart("page helper", "code -6")
    helper_health.note_restart("page helper", "code -6")
    text = helper_health.line()
    assert text.startswith("Health: memory ") and " MB" in text and f"% of the {MACHINE} this run" in text
    assert text.endswith("helper restarts: page helper 2 (code -6)")


def test_reports_carry_the_health_line():
    from sprigcast.app.problem_report import _summary

    assert "\nHealth: " in _summary("bug", None)


def test_now_and_most_are_the_same_measure(monkeypatch):
    """SC-2LTHFR (build 10): "memory 1,500 MB (most 1,077 MB)" put Windows' private memory beside the working set's
    peak. Now both are private memory, and "most" is never below "now"."""
    from types import SimpleNamespace

    class Process:
        def __init__(self, **info):
            self.info = SimpleNamespace(rss=900e6, **info)

        def memory_info(self):
            return self.info

        def cpu_times(self):
            return SimpleNamespace(user=1.0, system=1.0)

        def create_time(self):
            return helper_health.time.time() - 600

    windows = helper_health.line(Process(private=1500e6, peak_wset=1077e6, peak_pagefile=1800e6))
    assert "memory 1,500 MB (most 1,800 MB)" in windows
    odd = helper_health.line(Process(private=1500e6, peak_pagefile=1200e6))
    assert "memory 1,500 MB (most 1,500 MB)" in odd
