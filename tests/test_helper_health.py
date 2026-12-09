"""The health line in reports (upgrade list S5): memory, CPU and helper restarts this run, numbers only."""

from sprigcast.core import helper_health


def test_the_health_line_names_memory_cpu_and_restarts(monkeypatch):
    monkeypatch.setattr(helper_health, "RESTARTS", helper_health.Counter())
    monkeypatch.setattr(helper_health, "WHY", {})
    assert helper_health.line().endswith("helper restarts: none")
    helper_health.note_restart("page helper", "code -6")
    helper_health.note_restart("page helper", "code -6")
    text = helper_health.line()
    assert text.startswith("Health: memory ") and " MB" in text and "% of the PC this run" in text
    assert text.endswith("helper restarts: page helper 2 (code -6)")


def test_reports_carry_the_health_line():
    from sprigcast.app.problem_report import _summary

    assert "\nHealth: " in _summary("bug", None)
