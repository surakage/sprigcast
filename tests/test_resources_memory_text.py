from types import SimpleNamespace

from sprigcast.app import resources

MB = 2 ** 20  # as Task Manager counts them


def test_memory_text_names_task_managers_number_and_the_shared_total(monkeypatch):
    monkeypatch.setattr(resources, "_private_working_set", lambda process: 500 * MB)
    process = SimpleNamespace(memory_info=lambda: SimpleNamespace(rss=1190 * MB))
    assert resources.memory_text(process) == "500 MB (1190 MB with shared)"


def test_memory_text_without_shared_memory_is_one_number(monkeypatch):
    monkeypatch.setattr(resources, "_private_working_set", lambda process: 280 * MB)
    process = SimpleNamespace(memory_info=lambda: SimpleNamespace(rss=280 * MB))
    assert resources.memory_text(process) == "280 MB"


def test_the_tip_says_which_of_windows_numbers_it_is(monkeypatch):
    """Dew, build 18: 313 MB here beside Windows' 942 MB "private" (memory set aside, not in use)."""
    monkeypatch.setattr(resources.sys, "platform", "win32")
    tip = resources.memory_tip({"ram_mb": 733.0, "own_ram_mb": 313.0})
    assert "SprigCast 313 MB" in tip and "420 MB" in tip and "Task Manager" in tip
    monkeypatch.setattr(resources.sys, "platform", "linux")
    assert "Task Manager" not in resources.memory_tip({"ram_mb": 733.0, "own_ram_mb": 313.0})


def test_a_streams_peak_counts_the_helpers():
    """Last Streams said 360 MB for the main program alone, shared files in it, while the page helpers used more."""
    from sprigcast.app.health import HealthRecord, SessionHealth

    now = [None, 700.0, 1400.0, 900.0]
    session = SimpleNamespace(streamers=[], status=lambda: [])
    health = SessionHealth(session, memory_mb=lambda: now.pop(0))
    assert health.record.peak_all
    for _ in range(4):
        mb = health._memory_mb()
        health.record.peak_mb = max(health.record.peak_mb, int(mb or 0))
    assert health.record.peak_mb == 1400
    assert not HealthRecord.from_dict({"started": "2026-12-01 10:00", "peak_mb": 360}).peak_all  # an older one
