import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")

from sprigcast.app import lowend  # noqa: E402
from sprigcast.core.scene import Canvas, EncoderSettings, Output, SceneCollection  # noqa: E402


def _collection():
    return SceneCollection(
        canvases=[Canvas(id="horizontal", width=1920, height=1080, fps=60),
                  Canvas(id="vertical", width=1080, height=1920, fps=60)],
        outputs=[Output(id="tw", type="stream", service="twitch", canvas="horizontal", bitrate_kbps=6000),
                 Output(id="tt", type="stream", service="tiktok", canvas="vertical", bitrate_kbps=3000, fps=60)],
        stream_encoder=EncoderSettings(preset="p5", lookahead=True, multipass="qres", b_frames=2),
    )


def test_a_pc_with_little_to_spare_is_noticed():
    assert lowend.weak_reasons(lowend.PcFacts(16, 32.0, "h264_nvenc")) == []
    assert lowend.weak_reasons(lowend.PcFacts(8, 16.0, "h264_qsv")) == []  # Intel graphics encoder is fine
    reasons = lowend.weak_reasons(lowend.PcFacts(4, 7.8, "libx264"))
    assert reasons == ["4 CPU threads", "8 GB of memory", "no graphics-card encoder, so the CPU encodes"]
    assert lowend.weak_reasons(lowend.PcFacts(8, 0.0, "h264_amf")) == []  # memory unknown: not held against it


def test_light_size_keeps_the_shape():
    assert lowend.light_size(1920, 1080) == (1280, 720)
    assert lowend.light_size(1080, 1920) == (720, 1280)
    assert lowend.light_size(2560, 1440) == (1280, 720)
    assert lowend.light_size(1280, 720) is None and lowend.light_size(640, 360) is None


def test_light_settings_list_then_apply_and_leave_scenes_alone():
    col = _collection()
    lines, fps = lowend.light_changes(col)
    assert fps == {"horizontal": 30, "vertical": 30} and "30 fps instead of 60" in lines[0]
    assert any("1280×720 and 720×1280" in line for line in lines) and "Stream bitrate 4000 kbps" in lines
    assert col.outputs[0].size is None and col.stream_encoder.lookahead  # only listed, nothing changed yet

    lowend.light_changes(col, apply=True)
    tw, tt = col.outputs
    assert tw.size == (1280, 720) and tw.bitrate_kbps == 4000
    assert tt.size == (720, 1280) and tt.bitrate_kbps == 3000 and tt.fps is None  # lower bitrate kept
    assert (col.canvases[0].width, col.canvases[0].height, col.canvases[0].fps) == (1920, 1080, 60)
    for enc in (col.stream_encoder, col.recording.encoder):
        assert (enc.preset, enc.lookahead, enc.multipass, enc.b_frames) == ("p3", False, "disabled", 0)
    assert col.recording.bitrate_kbps == 8000

    again, fps = lowend.light_changes(col, pending_fps={"horizontal": 30, "vertical": 30})
    assert again == [] and fps == {}  # already light once the frame rate is waiting for a restart


def test_a_faster_preset_is_not_slowed_down():
    col = _collection()
    col.stream_encoder = EncoderSettings(preset="p1", b_frames=0)
    lowend.light_changes(col, apply=True)
    assert col.stream_encoder.preset == "p1"


def test_frame_rate_waits_for_the_next_start():
    from PySide6.QtCore import QCoreApplication, QSettings

    from sprigcast.app.settings_window import apply_pending_video

    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName("LowEndTest")
    QSettings().clear()
    col = _collection()
    lowend.store_fps({"horizontal": 30})
    assert lowend.waiting_fps() == {"horizontal": 30}
    assert apply_pending_video(col)
    assert [c.fps for c in col.canvases] == [30, 60] and col.canvases[0].width == 1920
    QSettings().clear()


def test_a_queued_frame_rate_the_canvas_already_has_is_dropped():
    """PC 2026-11-19: 60 → 30 → 60 without a restart left {"fps": 60} waiting on canvases already at 60, so
    "Canvas changes wait for a restart" showed for nothing."""
    from PySide6.QtCore import QCoreApplication, QSettings

    from sprigcast.app.settings_window import pending_video

    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName("LowEndTest")
    QSettings().clear()
    col = _collection()
    assert lowend.store_fps({"horizontal": 30, "vertical": 30}, col)
    assert not lowend.store_fps({"horizontal": 60, "vertical": 60}, col)  # back to what they are
    assert pending_video() == {} and lowend.waiting_fps() == {}
    assert lowend.store_fps({"horizontal": 30, "vertical": 60}, col)
    assert pending_video() == {"horizontal": {"fps": 30}}
    QSettings().clear()


def test_recordings_shrink_and_cpu_encoding_gets_superfast():
    from sprigcast.output.recorder import shrink_to

    assert shrink_to(1920, 1080, 720) == (1280, 720) and shrink_to(1080, 1920, None) is None
    assert shrink_to(1280, 720, 1080) is None
    col = _collection()
    col.recording.canvases = ["horizontal"]
    lines, _ = lowend.light_changes(col, apply=True, cpu_encoding=True)
    assert "Recordings and replays saved at 720p" in lines and col.recording.short_side == 720
    assert col.stream_encoder.preset == "p2" and col.recording.encoder.preset == "p2"
    assert "superfast" in " ".join(lines)
    again, _ = lowend.light_changes(col, pending_fps={"horizontal": 30, "vertical": 30}, cpu_encoding=True)
    assert again == []


def test_a_pc_whose_cpu_does_the_drawing_gets_light_settings():
    """An Ubuntu virtual PC with no graphics driver drew the defaults at 22 fps (test build 16, 2026-11-28)."""
    from sprigcast.app import lowend

    strong = dict(threads=16, memory_gb=32.0, codec="h264_nvenc")
    assert lowend.tier(lowend.PcFacts(**strong)) == "best"
    soft = lowend.PcFacts(**strong, renderer="llvmpipe (LLVM 20.1.2, 256 bits)")
    assert lowend.tier(soft) == "light"
    assert any("llvmpipe" in reason and "CPU draws" in reason for reason in lowend.weak_reasons(soft))
    assert lowend.software_drawing("Microsoft Basic Render Driver") and lowend.software_drawing("SwiftShader")
    assert not lowend.software_drawing("NVIDIA GeForce RTX 5060 Ti/PCIe/SSE2")
    assert not lowend.software_drawing("Mesa Intel(R) UHD Graphics 620 (KBL GT2)")


def test_optimize_plans_one_canvas_and_says_why_when_the_cpu_draws(monkeypatch):
    """Optimize kept both canvases on a PC without a graphics driver and never named it (sim PC, 2026-11-28)."""
    from sprigcast.app import optimize
    from sprigcast.render import card

    monkeypatch.setattr(card, "RENDERER", "llvmpipe (LLVM 17.0.6, 256 bits)")
    monkeypatch.setattr(optimize, "gpu_names", lambda: (), raising=False)
    profile = optimize.PcProfile(threads=4, memory_gb=8.0, codec="libx264")
    said = optimize._check_graphics(profile)
    assert "the CPU draws the picture (llvmpipe)" in said
    assert profile.facts.renderer.startswith("llvmpipe") and profile.older
    assert any("the CPU draws the picture too" in reason for reason in profile.weak_reasons)
    monkeypatch.setattr(card, "RENDERER", "NVIDIA GeForce RTX 5060 Ti/PCIe/SSE2")
    fine = optimize.PcProfile(threads=16, memory_gb=32.0, codec="h264_nvenc")
    optimize._check_graphics(fine)
    assert not fine.older and not fine.weak_reasons


def test_fps_too_high_only_above_30_on_a_weak_pc_with_the_cpu_encoding():
    from sprigcast.app import lowend

    weak = ["2 CPU threads"]
    assert "30 fps streams smoother" in lowend.fps_too_high(60, True, weak)
    assert lowend.fps_too_high(30, True, weak) == ""
    assert lowend.fps_too_high(60, False, weak) == ""
    assert lowend.fps_too_high(60, True, []) == ""


def test_settings_frame_rate_says_why_it_suggests_30(monkeypatch):
    """(Petal, build 16) "Try 30" showed under Frame Rate without saying why."""
    from types import SimpleNamespace

    from sprigcast.app import lowend
    from sprigcast.app.settings_window import SettingsWindow
    from sprigcast.output import recorder

    monkeypatch.setattr(lowend, "fps_too_high", lambda fps, cpu, *a: "the CPU encodes")
    monkeypatch.setattr(recorder, "pick_codec", lambda: "libx264")
    said = []
    row = SimpleNamespace(set_sub=lambda words, need=False: said.append(words),
                          sub=SimpleNamespace(setToolTip=lambda _t: None))
    me = SimpleNamespace(_fps_rows={"horizontal": row},
                         collection=SimpleNamespace(stream_encoder=SimpleNamespace(encoder="libx264")))
    SettingsWindow._show_fps_warning(me, "horizontal", 60)
    assert said == [f"Try {lowend.LIGHT_FPS}: 60 is too much for this computer"]
