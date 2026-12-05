"""SPRIGCAST_TRACE_MEMORY=1: each memory line says how much Python allocated and where it grew (build 44 on the PC:
the heaps grew 90 MB over 50 bloom switches and nothing told whether Python or the engine kept it)."""

import tracemalloc

from sprigcast.core import pacing


def test_python_memory_growth_names_where_it_grew(monkeypatch):
    assert pacing.python_memory_growth() == "" or tracemalloc.is_tracing()  # off unless asked
    monkeypatch.setenv("SPRIGCAST_TRACE_MEMORY", "1")
    monkeypatch.setattr(pacing, "_trace_before", None)
    assert pacing.start_memory_trace()
    try:
        first = pacing.python_memory_growth()
        assert first.startswith("python allocations ") and "since" not in first
        kept = [bytearray(4096) for _ in range(256)]  # 1 MB held
        second = pacing.python_memory_growth()
        assert "since the last line" in second and "test_pacing_memory_trace.py" in second, second
        assert len(kept) == 256
    finally:
        tracemalloc.stop()
    assert not pacing.start_memory_trace() or tracemalloc.stop() is None


def test_tracing_stays_off_without_the_switch(monkeypatch):
    monkeypatch.delenv("SPRIGCAST_TRACE_MEMORY", raising=False)
    assert not pacing.start_memory_trace() and not tracemalloc.is_tracing()
