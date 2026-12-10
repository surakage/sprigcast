"""Control API app.stats: the native engine's frames and the canvases it really drew, so a tester can see a still
bloom kept instead of redrawn (Dew, 2026-11-23)."""

from types import SimpleNamespace


def test_app_stats_has_the_engines_ticks_and_canvas_draws(tmp_path):
    from sprigcast.app.control_server import WindowHost

    engine = SimpleNamespace(stats=lambda: {"ticks": 600, "canvas_draws": 12})
    window = SimpleNamespace(engine=SimpleNamespace(_native=SimpleNamespace(engine=engine, failed=False)),
                             streaming=None, _recordings_folder=lambda: tmp_path)
    host = WindowHost.__new__(WindowHost)
    host.w = window
    out = host.stats()
    assert out["engineTicks"] == 600 and out["canvasDraws"] == 12
    window.engine._native = None  # Python's engine draws: nothing to say
    assert "canvasDraws" not in host.stats()


def test_app_stats_names_the_sources_that_keep_a_bloom_being_redrawn(tmp_path):
    from sprigcast import sprigcore
    from sprigcast.app.control_server import WindowHost

    taken = {sprigcore.key("clock"): 40, sprigcore.key("alerts"): 3, 12345: 2, 4: 1}
    engine = SimpleNamespace(stats=lambda: {"ticks": 600, "canvas_draws": 45}, redraws_take=lambda: taken)
    sources = [SimpleNamespace(id="clock", name="Clock"), SimpleNamespace(id="alerts", name="Alerts")]
    window = SimpleNamespace(engine=SimpleNamespace(_native=SimpleNamespace(engine=engine, failed=False)),
                             collection=SimpleNamespace(sources=sources),
                             streaming=None, _recordings_folder=lambda: tmp_path)
    host = WindowHost.__new__(WindowHost)
    host.w = window
    assert host.stats()["redrawsBy"] == {"Clock": 40, "Alerts": 3, "Other": 2, "Once-a-second refresh": 1}


def test_app_stats_says_what_each_source_costs_a_second(tmp_path, monkeypatch):
    """Oak's sc_engine_costs_take: ms of the frame thread's own work per source since the last ask, as ms a second
    by name, most first. The first ask only starts the count; an engine without it says nothing."""
    import time

    from sprigcast import sprigcore
    from sprigcast.app.control_server import WindowHost

    taken = [{sprigcore.key("cam"): 999.0}, {sprigcore.key("cam"): 30.0, sprigcore.key("chat"): 4.0, 77: 2.0,
                                             sprigcore.key("still"): 0.001}]
    engine = SimpleNamespace(stats=lambda: {"ticks": 600, "canvas_draws": 45}, costs_take=lambda: taken.pop(0))
    sources = [SimpleNamespace(id=i, name=n) for i, n in (("cam", "Camera"), ("chat", "Chat"), ("still", "Logo"))]
    window = SimpleNamespace(engine=SimpleNamespace(_native=SimpleNamespace(engine=engine, failed=False)),
                             collection=SimpleNamespace(sources=sources),
                             streaming=None, _recordings_folder=lambda: tmp_path)
    host = WindowHost.__new__(WindowHost)
    host.w = window
    now = [100.0]
    monkeypatch.setattr(time, "monotonic", lambda: now[0])
    assert "costsBy" not in host.stats()  # the first ask: since the engine started, not a rate
    now[0] = 102.0
    costs = host.stats()["costsBy"]
    assert costs == {"Camera": 15.0, "Chat": 2.0, "Other": 1.0} and list(costs) == ["Camera", "Chat", "Other"]
    del engine.costs_take
    assert "costsBy" not in host.stats()
