from sprigcast.core.scene import EncoderSettings
from sprigcast.output import recorder


def test_video_options_for_every_family():
    enc = EncoderSettings(rate_control="cbr", profile="high")
    assert recorder.video_options("h264_nvenc", enc, 6000)["profile"] == "high"
    assert recorder.video_options("hevc_nvenc", enc, 6000)["profile"] == "main"
    assert "profile" not in recorder.video_options("av1_nvenc", enc, 6000)
    assert recorder.video_options("av1_nvenc", enc, 6000)["rc"] == "cbr"
    assert "profile" not in recorder.video_options("hevc_amf", enc, 6000)
    assert recorder.video_options("hevc_qsv", enc, 6000)["maxrate"] == "6000k"
    assert recorder.rate_limits("hevc_nvenc", EncoderSettings(rate_control="vbr"), 6000) == (9000, 12000)


def test_x264_preset_and_tune():
    opts = recorder.video_options("libx264", EncoderSettings(x264_preset="faster", x264_tune="film"), 6000)
    assert opts["preset"] == "faster" and opts["tune"] == "film"
    opts = recorder.video_options("libx264", EncoderSettings(x264_preset="bogus"), 6000)
    assert opts["preset"] == "veryfast" and "tune" not in opts


def test_x264_looks_less_far_ahead_on_a_small_pc_and_keeps_its_own_threads(monkeypatch):
    """Each frame x264 looks ahead keeps a picture in memory (720p medium: 184 -> 84 MB with 10 instead of 40).
    The thread count is x264's own: setting one left a recording 15 frames short beside the replay buffer."""
    monkeypatch.setattr(recorder.os, "cpu_count", lambda: 4)  # the 4 GB all-in-one
    opts = recorder.video_options("libx264", EncoderSettings(x264_preset="medium"), 3000)
    assert "threads" not in opts and opts["rc-lookahead"] == "10"  # medium's own is 40 frames
    for quick in ({"x264_preset": "superfast"}, {"x264_preset": "faster", "x264_tune": "zerolatency"},
                  {"x264_preset": "faster", "tuning": "ull"}):
        opts = recorder.video_options("libx264", EncoderSettings(**quick), 3000)
        assert "threads" not in opts and "rc-lookahead" not in opts  # they look at no frames ahead: left so
    monkeypatch.setattr(recorder.os, "cpu_count", lambda: 16)
    opts = recorder.video_options("libx264", EncoderSettings(x264_preset="medium"), 6000)
    assert "threads" not in opts and "rc-lookahead" not in opts


def test_resolve_codec_falls_back(monkeypatch):
    monkeypatch.setattr(recorder, "pick_codec", lambda: "h264_nvenc")
    monkeypatch.setattr(recorder, "encoder_works", lambda c: c in ("h264_nvenc", "hevc_nvenc", "libx264"))
    assert recorder.resolve_codec(EncoderSettings()) == "h264_nvenc"
    assert recorder.resolve_codec(EncoderSettings(encoder="hevc_nvenc")) == "hevc_nvenc"
    assert recorder.resolve_codec(EncoderSettings(encoder="hevc_nvenc"), streaming=True) == "h264_nvenc"
    assert recorder.resolve_codec(EncoderSettings(encoder="av1_nvenc")) == "h264_nvenc"  # not on this card
    assert recorder.resolve_codec(EncoderSettings(encoder="libx264"), streaming=True) == "libx264"
    assert recorder.encoder_choices(streaming=True) == ["h264_nvenc", "libx264"]
    monkeypatch.setattr(recorder, "has_encoder", lambda c: False)
    assert recorder.encoder_choices(streaming=False) == ["h264_nvenc", "hevc_nvenc", "av1_nvenc", "libx264"]
    monkeypatch.setattr(recorder, "has_encoder", lambda c: c == "libsvtav1")  # recordings only, after x264
    assert recorder.encoder_choices(streaming=False)[-2:] == ["libx264", "libsvtav1"]
    assert "libsvtav1" not in recorder.encoder_choices(streaming=True)
    assert recorder.codec_short("hevc_nvenc") == "NVENC HEVC" and recorder.codec_label("av1_amf") == "AMD AMF AV1"


def test_a_mac_uses_videotoolbox_and_an_intel_mac_streams_with_x264(monkeypatch):
    """Macs encode on Apple's own chip, as other streaming apps do (user 2026-11-29). An Intel Mac's VideoToolbox
    has no steady bitrate, so it records there and x264 streams."""
    from sprigcast.core.scene import EncoderSettings

    monkeypatch.setattr(recorder, "pick_codec", lambda: "h264_videotoolbox")
    monkeypatch.setattr(recorder, "encoder_works", lambda c: c in ("h264_videotoolbox", "hevc_videotoolbox", "libx264"))
    monkeypatch.setattr(recorder, "apple_silicon", lambda: True)
    monkeypatch.setattr(recorder, "has_encoder", lambda c: False)
    assert recorder.encoder_choices(streaming=False) == ["h264_videotoolbox", "hevc_videotoolbox",
                                                         "prores_videotoolbox", "libx264"]
    assert recorder.encoder_choices(streaming=True) == ["h264_videotoolbox", "libx264"]
    assert recorder.resolve_codec(EncoderSettings(), streaming=True) == "h264_videotoolbox"
    opts = recorder.video_options("h264_videotoolbox", EncoderSettings(rate_control="cbr"), 6000)
    assert opts["constant_bit_rate"] == "1" and opts["allow_sw"] == "0" and opts["realtime"] == "1"
    monkeypatch.setattr(recorder, "apple_silicon", lambda: False)  # an Intel Mac streams on its chip too (2026-12-01)
    assert recorder.encoder_choices(streaming=True) == ["h264_videotoolbox", "libx264"]
    assert recorder.resolve_codec(EncoderSettings(), streaming=True) == "h264_videotoolbox"
    assert recorder.resolve_codec(EncoderSettings(), streaming=False) == "h264_videotoolbox"
    opts = recorder.video_options("h264_videotoolbox", EncoderSettings(rate_control="cbr"), 6000)
    assert "constant_bit_rate" not in opts and opts["maxrate"] == "6000k" and opts["bufsize"] == "6000k"
    assert recorder.codec_short("hevc_videotoolbox") == "VideoToolbox HEVC"


def test_svtav1_records_a_playable_av1_file(tmp_path):
    """User 2026-11-29: carry OBS's encoders. SVT-AV1 (CPU AV1) takes planar pictures: the GPU's NV12 is
    converted, and the file plays back as AV1."""
    import av
    import numpy as np

    if not recorder.has_encoder("libsvtav1"):
        import pytest

        pytest.skip("this FFmpeg has no SVT-AV1")
    assert recorder.encoder_works("libsvtav1")
    enc = EncoderSettings(encoder="libsvtav1")
    rec = recorder.Recorder(tmp_path / "a.mkv", 320, 180, 30, 1500, "libsvtav1", 0.0, encoder=enc)
    container, video, _audio = rec._open()
    try:
        frame = av.VideoFrame.from_ndarray(np.full((180, 320, 3), 90, dtype=np.uint8), format="rgb24")
        for i in range(10):
            nv12 = frame.reformat(format="nv12")
            nv12.pts = i
            for packet in rec._encode_video(video, nv12):
                container.mux(packet)
        for packet in video.encode(None):
            container.mux(packet)
    finally:
        container.close()
    with av.open(str(tmp_path / "a.mkv")) as back:
        stream = back.streams.video[0]
        assert stream.codec_context.name in ("libdav1d", "av1", "libaom-av1")
        assert sum(1 for _ in back.decode(stream)) == 10


def test_prores_is_recorded_as_mkv():
    assert recorder.container_for("prores_videotoolbox", "mp4") == "mkv"
    assert recorder.container_for("libsvtav1", "mp4") == "mp4"
    assert recorder.container_for("prores_videotoolbox", "mov") == "mov"  # a Mac's MOV holds ProRes (2026-12-02)
    assert recorder.container_for("h264_videotoolbox", "mov") == "mov"
    opts = recorder.video_options("prores_videotoolbox", EncoderSettings(), 6000)
    assert opts == {"profile": "standard", "allow_sw": "0"}


def test_linux_vaapi_is_carried_like_obs(monkeypatch):
    """User 2026-11-29: carry OBS's Linux encoders. VA-API (Intel and AMD graphics) is a graphics-card family:
    CBR for streams, its own quality steps, the H.264 profile in its names, and the card's render node."""
    opts = recorder.video_options("h264_vaapi", EncoderSettings(rate_control="cbr", profile="high"), 6000)
    assert opts["rc_mode"] == "CBR" and opts["maxrate"] == "6000k" and opts["profile"] == "high"
    opts = recorder.video_options("hevc_vaapi", EncoderSettings(rate_control="cqp", cq_level=22), 6000)
    assert opts["rc_mode"] == "CQP" and opts["qp"] == "22" and "profile" not in opts
    assert recorder.video_options("h264_vaapi", EncoderSettings(profile="baseline"), 6000)["profile"] == \
        "constrained_baseline"
    assert recorder.rate_limits("h264_vaapi", EncoderSettings(rate_control="vbr"), 6000) == (9000, 12000)
    assert recorder.is_hardware("h264_vaapi") and recorder.family("hevc_vaapi") == "vaapi"
    assert recorder.codec_short("hevc_vaapi") == "VA-API HEVC"

    monkeypatch.setattr(recorder, "pick_codec", lambda: "h264_vaapi")
    monkeypatch.setattr(recorder, "has_encoder", lambda c: False)
    assert recorder.encoder_choices(streaming=True) == ["h264_vaapi", "libx264"]
    assert recorder.encoder_choices(streaming=False) == ["h264_vaapi", "hevc_vaapi", "libx264"]


def test_vaapi_needs_a_graphics_device(monkeypatch):
    monkeypatch.setattr(recorder.sys, "platform", "linux")
    monkeypatch.delenv("SPRIGCAST_VAAPI_DEVICE", raising=False)
    monkeypatch.setattr("glob.glob", lambda pattern: [])
    assert recorder.vaapi_device() is None and recorder.encoder_hwaccel("h264_vaapi") is None
    assert not recorder._try_encoder("h264_vaapi")  # no card (or no VA-API in this FFmpeg): x264 takes over
    monkeypatch.setattr("glob.glob", lambda pattern: ["/dev/dri/renderD129", "/dev/dri/renderD128"])
    assert recorder.vaapi_device() == "/dev/dri/renderD128"
    monkeypatch.setenv("SPRIGCAST_VAAPI_DEVICE", "/dev/dri/renderD129")
    assert recorder.vaapi_device() == "/dev/dri/renderD129"
    monkeypatch.setattr(recorder.sys, "platform", "win32")
    assert recorder.vaapi_device() is None


def test_a_laptop_with_two_chips_records_on_the_built_in_one(monkeypatch):
    """The graphics card draws and streams; a recording or clip goes to the other chip's encoder."""
    from sprigcast import sprigcore

    working = {"h264_nvenc", "h264_qsv", "h264_amf", "hevc_nvenc"}
    monkeypatch.setattr(recorder, "encoder_works", lambda codec: codec in working)
    monkeypatch.setattr(recorder, "pick_codec", lambda: "h264_nvenc")
    monkeypatch.setattr(recorder, "draws_only", lambda: False)
    monkeypatch.delenv("SPRIGCAST_ONE_CHIP_ENCODES", raising=False)
    nvidia, intel = "NVIDIA GeForce GTX 1070", "Intel(R) UHD Graphics 630"

    def pair(card, screen):
        monkeypatch.setattr(sprigcore, "HYBRID", (card, screen))
        return recorder.resolve_codec(EncoderSettings()), recorder.resolve_codec(EncoderSettings(), streaming=True)

    assert pair(nvidia, intel) == ("h264_qsv", "h264_nvenc")
    assert recorder.resolve_codec(EncoderSettings(encoder="hevc_nvenc")) == "hevc_nvenc"  # picked by hand: kept
    assert pair(nvidia, "AMD Radeon(TM) Graphics") == ("h264_amf", "h264_nvenc")
    assert pair("AMD Radeon RX 7600M", "AMD Radeon(TM) Graphics")[0] == "h264_nvenc"  # one maker: not told apart
    working.discard("h264_qsv")
    assert pair(nvidia, intel)[0] == "h264_nvenc"  # the built-in chip can't
    working.add("h264_qsv")
    monkeypatch.setenv("SPRIGCAST_ONE_CHIP_ENCODES", "1")
    assert pair(nvidia, intel)[0] == "h264_nvenc"
    monkeypatch.delenv("SPRIGCAST_ONE_CHIP_ENCODES")
    monkeypatch.setattr(sprigcore, "HYBRID", None)  # any other PC
    assert recorder.resolve_codec(EncoderSettings()) == "h264_nvenc"
