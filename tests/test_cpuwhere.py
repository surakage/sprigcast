import os
import pytest
import sys
import threading
import time

from sprigcast.tools.cpuwhere import CpuWatch
from sprigcast.tools.memcheck import _trace_lines


def test_the_busy_thread_is_named():
    stop = threading.Event()

    def spin():
        while not stop.is_set():
            sum(range(2000))

    worker = threading.Thread(target=spin, name="busy-bee", daemon=True)
    watch = CpuWatch()
    worker.start()
    time.sleep(0.6)
    whole, threads = watch.busiest()
    stop.set()
    worker.join()
    assert whole > 0 and threads[0][0] == "busy-bee" and threads[0][1] > 20
    watch.report("in a test")  # prints, never raises


@pytest.mark.skipif(sys.platform == "win32", reason="Windows' own names are tested in test_native_bridge.py")
def test_a_native_threads_own_name_is_told():
    """Build 4 on the Mac, live (2026-12-26): nearly all the CPU was "other library threads"."""
    from sprigcast import sprigcore

    if not sprigcore.available():
        pytest.skip("the native engine isn't built here")
    watch = CpuWatch()
    with sprigcore.Engine(warp=True, fps=(60, 1)) as eng:
        eng.set_canvas(0, 640, 360)
        eng.read_bgra(0)
        time.sleep(0.3)
        _whole, threads = watch.busiest()
        from sprigcast.core.pacing import native_threads

        assert "sc engine frame" in native_threads()
    assert "sc engine frame" in dict(threads)


@pytest.mark.skipif(sys.platform != "darwin", reason="a Mac's thread list")
def test_a_mac_thread_that_ended_doesnt_make_another_look_busy():
    """psutil's ids there are places in the list: one CPU line said 821% of a core (build 4, 2026-12-26)."""
    from sprigcast.tools.mac_threads import thread_times

    done = threading.Event()
    early = threading.Thread(target=done.wait, daemon=True)
    early.start()
    spent = threading.Thread(target=lambda: (sum(range(20_000_000)), time.sleep(3)), name="spent", daemon=True)
    spent.start()
    time.sleep(2)
    assert spent.native_id in thread_times()
    watch = CpuWatch()
    done.set()
    early.join()
    time.sleep(0.3)
    whole, _threads = watch.busiest()
    assert whole < 50


def test_memory_growth_is_pinned_on_the_line():
    class Meter:  # pretends the second statement of grow() takes 5 MB
        value = 0.0

        def private(self):
            return self.value

    meter = Meter()

    def grow():
        small = 1
        meter.value += 5e6
        return small

    stop, lines = _trace_lines(meter, grow)
    try:
        grow()
    finally:
        stop()
    assert len(lines) == 1 and lines[0][1] == "meter.value += 5e6" and lines[0][2] == 5e6


def test_text_probe_reports_each_step(capsys):
    import json
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from sprigcast.tools.memcheck import TEXT_STEPS, _text_probe

    _text_probe()
    result = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert [step for step, _ in result["steps"]] == [*(s[0] for s in TEXT_STEPS), "styled tab bar"]


def test_light_font_engine_only_on_windows_and_never_over_a_hand_set_platform(monkeypatch):
    from sprigcast.app import theme

    monkeypatch.setattr(theme.sys, "platform", "win32")
    monkeypatch.delenv("QT_QPA_PLATFORM", raising=False)
    monkeypatch.delenv(theme.FONT_ENGINE, raising=False)
    monkeypatch.delenv("SPRIGCAST_SYSTEM_FONT", raising=False)
    theme.use_light_font_engine()  # Nunito: FreeType, as Linux draws it (GDI drew it thin and soft on the PC)
    assert os.environ["QT_QPA_PLATFORM"] == "windows:fontengine=freetype"
    monkeypatch.delenv("QT_QPA_PLATFORM")
    monkeypatch.setenv(theme.FONT_ENGINE, "gdi")
    theme.use_light_font_engine()
    assert os.environ["QT_QPA_PLATFORM"] == "windows:fontengine=gdi"
    monkeypatch.delenv(theme.FONT_ENGINE)
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    theme.use_light_font_engine()
    assert os.environ["QT_QPA_PLATFORM"] == "offscreen"
    monkeypatch.delenv("QT_QPA_PLATFORM")
    monkeypatch.setenv(theme.FONT_ENGINE, "directwrite")
    theme.use_light_font_engine()
    assert "QT_QPA_PLATFORM" not in os.environ
    monkeypatch.setattr(theme.sys, "platform", "linux")
    monkeypatch.delenv(theme.FONT_ENGINE)
    theme.use_light_font_engine()
    assert "QT_QPA_PLATFORM" not in os.environ


def test_weak_pc_flag_and_light_copy(monkeypatch, capsys):
    import sys

    from sprigcast.core.scene import Canvas, Output, SceneCollection
    from sprigcast.tools import memcheck

    monkeypatch.setattr(sys, "argv", ["memcheck"])
    assert memcheck.weak_pc() is None
    monkeypatch.setattr(sys, "argv", ["memcheck", "--weak"])
    assert memcheck.weak_pc() == "libx264"
    monkeypatch.setattr(sys, "argv", ["memcheck", "--weak=h264_mf"])
    assert memcheck.weak_pc() == "h264_mf"
    col = SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080, fps=60)],
                          outputs=[Output(id="tw", type="stream", service="twitch", canvas="horizontal")])
    memcheck._make_light(col)
    assert col.canvases[0].fps == 30 and col.outputs[0].size == (1280, 720)
    assert "light settings" in capsys.readouterr().out


def test_soak_flag_and_trend(monkeypatch):
    import sys

    from sprigcast.tools import memcheck

    monkeypatch.setattr(sys, "argv", ["memcheck"])
    assert memcheck.soak_minutes() is None
    monkeypatch.setattr(sys, "argv", ["memcheck", "--soak"])
    assert memcheck.soak_minutes() == 60
    monkeypatch.setattr(sys, "argv", ["memcheck", "--soak=2"])
    assert memcheck.soak_minutes() == 2
    flat = [(t, 200.0 + (1 if t % 2 else -1)) for t in range(0, 600)]
    assert abs(memcheck.trend(flat)) < 1
    leak = [(t, 200.0 + t / 360) for t in range(0, 600)]  # +10 MB per hour
    assert memcheck.trend(leak) == pytest.approx(10.0)


def test_a_window_drawn_at_a_part_scale_gets_freetype_text(monkeypatch):
    """At QT_SCALE_FACTOR 0.943 (a 1366x768 laptop) Windows' own text engines split words: "Default m ic",
    "bloom s" (Dew's row 60). FreeType spaces them right; whole scales keep the lighter GDI engine."""
    from sprigcast.app import theme

    monkeypatch.setenv("SPRIGCAST_SYSTEM_FONT", "1")  # the system's hinted font keeps GDI at whole scales
    assert [theme.font_engine_for(s) for s in ("", "1", "1.0", "0.943", "0.745", "nonsense")] == [
        "gdi", "gdi", "gdi", "freetype", "freetype", "gdi"]
    monkeypatch.delenv("SPRIGCAST_SYSTEM_FONT")
    assert [theme.font_engine_for(s) for s in ("", "1", "0.943")] == ["freetype"] * 3
    monkeypatch.setattr(theme.sys, "platform", "win32")
    monkeypatch.delenv("QT_QPA_PLATFORM", raising=False)
    monkeypatch.delenv(theme.FONT_ENGINE, raising=False)
    monkeypatch.setenv("QT_SCALE_FACTOR", "0.943")
    theme.use_light_font_engine()
    assert os.environ["QT_QPA_PLATFORM"] == "windows:fontengine=freetype"
    monkeypatch.delenv("QT_QPA_PLATFORM")
