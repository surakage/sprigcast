import time
from fractions import Fraction
from types import SimpleNamespace as NS

import numpy as np
import pytest

from sprigcast.core.scene import Canvas
from sprigcast.output import enhanced as e

ANSWER = {
    "meta": {"service": "IVS", "schema_version": "2025-01-25", "config_id": "cfg-123"},
    "status": {"result": "success"},
    "ingest_endpoints": [
        {"protocol": "RTMP", "url_template": "rtmp://ingest.example/app/{stream_key}", "authentication": "live_cfgkey"},
        {"protocol": "RTMPS", "url_template": "rtmps://ingest.example:443/app/{stream_key}", "authentication": "live_cfgkey"},
    ],
    "encoder_configurations": [
        {"type": "obs_x264", "width": 640, "height": 360, "framerate": {"numerator": 30, "denominator": 1},
         "canvas_index": 0, "settings": {"bitrate": 1500, "keyint_sec": 1, "bf": 0}},
        {"type": "obs_x264", "width": 320, "height": 180, "framerate": {"numerator": 15, "denominator": 1},
         "canvas_index": 0, "settings": {"bitrate": 400, "keyint_sec": 1, "bf": 0}},
        {"type": "obs_x264", "width": 360, "height": 640, "framerate": {"numerator": 30, "denominator": 1},
         "canvas_index": 1, "settings": {"bitrate": 1200, "keyint_sec": 1, "bf": 0}},
    ],
    "audio_configurations": {"live": [{"codec": "aac", "track_id": 0, "channels": 2, "settings": {"bitrate": 128}}]},
}


def test_request_describes_canvases_and_pc(monkeypatch):
    monkeypatch.setattr(e, "capabilities", lambda: {"cpu": {"logical_cores": 8}})
    body = e.build_request("live_key", [e.CanvasInfo(1920, 1080, 60), e.CanvasInfo(1080, 1920, 60)], "0.1.0", max_tracks=3)
    assert body["service"] == "IVS" and body["authentication"] == "live_key"
    assert body["client"] == {"name": "sprigcast", "version": "0.1.0", "supported_codecs": ["h264"]}
    assert [c["height"] for c in body["preferences"]["canvases"]] == [1080, 1920]
    assert body["preferences"]["maximum_video_tracks"] == 3
    assert body["preferences"]["canvases"][0]["framerate"] == {"numerator": 60, "denominator": 1}


def test_capabilities_runs_here():
    caps = e.capabilities()
    assert caps["cpu"]["logical_cores"] >= 1 and caps["memory"]["total"] > 0 and caps["system"]["bits"] in (32, 64)


def test_parse_answer_into_tracks_and_url():
    cfg = e.parse_config(ANSWER, "live_user", "h264_nvenc", bandwidth_test=True)
    assert cfg.url == "rtmp://ingest.example/app/live_cfgkey?bandwidthtest=true&clientConfigId=cfg-123"
    assert [(t.width, t.height, t.fps, t.bitrate_kbps, t.canvas_index) for t in cfg.tracks] == [
        (640, 360, 30, 1500, 0), (320, 180, 15, 400, 0), (360, 640, 30, 1200, 1)]
    assert cfg.tracks[0].encoder == "libx264" and cfg.audio_kbps == 128
    assert e.parse_config(ANSWER, "k", "h264_nvenc", use_rtmps=True).server == "rtmps://ingest.example:443/app"


def test_nvenc_settings_translate():
    opts = e.encoder_options("h264_nvenc", {"preset2": "p6", "rate_control": "CBR", "multipass": "qres",
                                            "lookahead": False, "psycho_aq": True, "profile": "high"}, 6000)
    assert opts["preset"] == "p6" and opts["rc"] == "cbr" and opts["multipass"] == "qres"
    assert opts["no-scenecut"] == "1" and opts["forced-idr"] == "1" and opts["maxrate"] == "6000k"
    assert "rc-lookahead" not in opts and opts["spatial-aq"] == "1"


def test_errors_and_warnings_from_twitch():
    with pytest.raises(e.EnhancedError, match="GPU is not supported"):
        e.parse_config({"status": {"result": "error", "html_en_us": "<p>Your GPU is not supported</p>"}}, "k", "x")
    warned = e.parse_config({**ANSWER, "status": {"result": "warning", "html_en_us": "<b>Old</b> driver"}}, "k", "x")
    assert warned.warning == "Old driver"


def _unescape(nal: bytes) -> bytes:
    out, zeros = bytearray(), 0
    for byte in nal:
        if zeros >= 2 and byte == 3:
            zeros = 0
            continue
        out.append(byte)
        zeros = zeros + 1 if byte == 0 else 0
    return bytes(out)


def test_sei_escapes_start_code_lookalikes():
    payload = bytes(16) + b"\x00\x00\x01\x00\x00\x00\x02"
    nal = e.sei_nal(payload)
    assert nal.startswith(b"\x00\x00\x00\x01\x06")
    body = nal[5:]
    assert b"\x00\x00\x01" not in body and b"\x00\x00\x00" not in body
    raw = _unescape(body)
    assert raw[0] == 5 and raw[1] == len(payload) and raw[2:2 + len(payload)] == payload and raw[-1] == 0x80


def test_bpm_reports_changes_since_last_keyframe():
    m = e.TrackMetrics()
    now = time.time()
    first = e.bpm_sei(m, cts=now, fer=now + 0.001, ferc=now + 0.004, pir=now + 0.005,
                      session=(60, 0, 1, 120), rendition=(60, 1, 59))
    nals = first.split(b"\x00\x00\x00\x01")[1:]
    assert len(nals) == 3
    assert e.BPM_TS_UUID in first and e.BPM_SM_UUID in first and e.BPM_ERM_UUID in first
    sm = _unescape(nals[1])
    assert sm.endswith(bytes([1, 0, 0, 0, 0, 2, 0, 0, 0, 0, 3, 0, 0, 0, 0, 4, 0, 0, 0, 0, 0x80]))  # first: all zero
    second = e.bpm_sei(m, cts=now + 2, fer=now + 2.001, ferc=now + 2.003, pir=now + 2.004,
                       session=(180, 0, 3, 360), rendition=(180, 1, 179))
    sm2 = _unescape(second.split(b"\x00\x00\x00\x01")[2])
    assert sm2.endswith(bytes([1, 0, 0, 0, 120, 2, 0, 0, 0, 0, 3, 0, 0, 0, 2, 4, 0, 0, 0, 240, 0x80]))
    ts = _unescape(second.split(b"\x00\x00\x00\x01")[1])
    assert ts[3 + 16] == 3  # NAL header, type, size, uuid, then 3 = four timestamps: CTS, FER, FERC, PIR
    assert e.rfc3339(0.5) == b"1970-01-01T00:00:00.500Z\x00"


def test_multitrack_stream_aligns_keyframes_and_tags_them(tmp_path):
    import av

    from sprigcast.output.enhanced_stream import EnhancedStreamer

    cfg = e.parse_config(ANSWER, "live_user", "libx264")
    h = Canvas(id="horizontal", width=640, height=360, fps=30)
    v = Canvas(id="vertical", width=360, height=640, fps=30)
    start = time.perf_counter()
    st = EnhancedStreamer("Twitch", cfg, [h, v], start, user_key="live_user")
    st._url = str(tmp_path / "out.flv")
    assert st.canvas_ids() == ["horizontal", "vertical"]
    assert st.redact("rtmp://x/app/live_cfgkey?a and live_user") == "rtmp://x/app/**** and ****"
    st.start()
    for i in range(45):
        t = start + i / 30
        while time.perf_counter() < t:
            time.sleep(0.002)
        for c in (h, v):
            st.push_for(c.id)(NS(data=np.full((c.height, c.width, 4), i * 5 % 255, np.uint8).tobytes(), time=t))
        st.push_audio(np.zeros((1600, 2), np.float32))
    st.stop()
    assert st.error is None, st.error
    assert [t.frames for t in st.tracks] == [45, 23, 45] and st.frames == 45

    with av.open(str(tmp_path / "out.flv")) as c:
        sizes = [(s.codec_context.width, s.codec_context.height) for s in c.streams.video]
        assert sizes == [(640, 360), (320, 180), (360, 640)]
        keys, tagged = {}, []
        for p in c.demux(video=list(range(3))):
            if p.is_keyframe:
                keys.setdefault(p.stream.index, []).append(round(float(p.pts * p.time_base), 2))
                tagged.append(_metrics_before_picture(bytes(p)))
    assert keys[0] == keys[1] == keys[2] and len(keys[0]) == 2
    assert all(tagged)


def _metrics_before_picture(frame: bytes) -> bool:
    """A keyframe as FLV holds it (length-prefixed NAL units): the broadcast metrics come before the picture
    slice. After it, H.264 starts a new access unit and Twitch dropped the connection (PC, 2026-11-21)."""
    at, metrics, picture = 0, None, None
    while at + 4 <= len(frame):
        size = int.from_bytes(frame[at:at + 4], "big")
        nal = frame[at + 4:at + 4 + size]
        if nal and nal[0] & 0x1F == 6 and e.BPM_ERM_UUID in nal and metrics is None:
            metrics = at
        if nal and nal[0] & 0x1F in (1, 5) and picture is None:
            picture = at
        at += 4 + size
    return at == len(frame) and metrics is not None and picture is not None and metrics < picture


def test_metrics_go_in_front_of_the_picture_slice():
    sei = b"\x00\x00\x00\x01\x06SEI"
    frame = b"\x00\x00\x00\x01\x67sps\x00\x00\x00\x01\x68pps\x00\x00\x01\x65slice"
    assert e.with_sei(frame, sei) == b"\x00\x00\x00\x01\x67sps\x00\x00\x00\x01\x68pps" + sei + b"\x00\x00\x01\x65slice"
    four = b"\x00\x00\x00\x01\x06x264\x00\x00\x00\x01\x65slice"
    assert e.with_sei(four, sei) == b"\x00\x00\x00\x01\x06x264" + sei + b"\x00\x00\x00\x01\x65slice"
    assert e.with_sei(b"\x00\x00\x00\x01\x41p", sei) == sei + b"\x00\x00\x00\x01\x41p"
    assert e.with_sei(b"\x00\x00\x00\x05\x65abcd", sei) == b"\x00\x00\x00\x05\x65abcd" + sei  # not Annex-B


def test_twitch_dropping_leaves_the_quality_encoding_for_the_other_places(monkeypatch):
    """Twitch's Enhanced connection failing is that stream's to handle (it reconnects). It used to raise inside the
    quality's encoder, which stopped for good: Kick, Facebook and YouTube sending that quality starved and the
    replay files failed (PC, 2026-11-21). Now the encoder carries on, the links still get every packet, and the
    stream sees the failure."""
    import io

    import av

    from sprigcast.output import enhanced_stream
    from sprigcast.output.enhanced_stream import EnhancedStreamer

    monkeypatch.setattr(enhanced_stream, "engine_encodes_streams", lambda: True)  # each quality on an engine writer

    cfg = e.parse_config(ANSWER, "live_user", "libx264")
    h = Canvas(id="horizontal", width=640, height=360, fps=30)
    v = Canvas(id="vertical", width=360, height=640, fps=30)
    st = EnhancedStreamer("Twitch", cfg, [h, v], time.perf_counter(), user_key="live_user")
    enc = st.tracks[0].encoder
    offered = []
    enc.links = [NS(offer=offered.append)]
    failure = ConnectionAbortedError(10053, "aborted")

    def mux(container, packets):
        raise failure

    st._mux = mux
    st._live = (object(), st.start_time)
    packet = NS(kind="video", pts=0, dts=0, time_base=Fraction(1, 30), keyframe=True,
                payload=lambda: b"\x00\x00\x00\x01\x65slice", data=b"\x00\x00\x00\x01\x65slice")
    st.tracks[0].stream = av.open(io.BytesIO(), "w", format="flv").add_stream("libx264", rate=30)
    st.tracks[0].started = False
    enc._on_packet(packet)  # raised before
    assert st._send_error is failure
    assert offered == [packet]
    enc._on_packet(packet)  # the connection already failed: nothing more is sent until it reconnects
    assert offered == [packet, packet]


def test_a_place_smaller_than_its_canvas_asks_twitch_for_no_bigger_quality():
    """The user's setup (2026-11-21): 1080p canvas, every place at 1280x720@60. Twitch was told 1920x1080 and
    could answer with 1080p qualities: each made and encoded on the PC for nothing asked for."""
    from types import SimpleNamespace

    from sprigcast.output import enhanced as e

    canvas = SimpleNamespace(width=1920, height=1080)
    assert e.place_size((1280, 720), canvas) == (1280, 720)
    assert e.place_size(None, canvas) is None and e.place_size((1920, 1080), canvas) is None
    assert e.place_size((2560, 1440), canvas) is None  # never bigger than the canvas
    body = e.build_request("live_key", [e.CanvasInfo(1920, 1080, 60, (1280, 720)), e.CanvasInfo(1080, 1920, 60)], "0.1.0")
    first, second = body["preferences"]["canvases"]
    assert (first["width"], first["height"], first["canvas_width"], first["canvas_height"]) == (1280, 720, 1920, 1080)
    assert (second["width"], second["height"]) == (1080, 1920)


def test_the_vertical_canvas_goes_out_at_the_places_size_too():
    """A 720p place: the vertical goes out at 720x1280, not its canvas's 1080x1920 (live 2026-11-23)."""
    from types import SimpleNamespace

    from sprigcast.output import enhanced as e

    main, vertical = SimpleNamespace(width=1920, height=1080), SimpleNamespace(width=1080, height=1920)
    assert e.extra_size((1280, 720), main, vertical) == (720, 1280)
    assert e.extra_size((1600, 900), main, vertical) == (900, 1600)
    assert e.extra_size(None, main, vertical) is None and e.extra_size((1920, 1080), main, vertical) is None
    assert e.extra_size((1280, 720), main, SimpleNamespace(width=720, height=1280)) is None  # already that small
    body = e.build_request("k", [e.CanvasInfo(1920, 1080, 60, (1280, 720)),
                                 e.CanvasInfo(1080, 1920, 60, e.extra_size((1280, 720), main, vertical))], "0.1.0")
    second = body["preferences"]["canvases"][1]
    assert (second["width"], second["height"], second["canvas_width"]) == (720, 1280, 1080)
    line = e.asked_line(e.build_request("live_secret", [e.CanvasInfo(1920, 1080, 60, (1280, 720)),
                                                        e.CanvasInfo(1080, 1920, 60, (720, 1280))], "0.1.0",
                                        max_tracks=4, max_bitrate_kbps=9000))
    assert line == ("canvas 0 1280x720@60 of 1920x1080, canvas 1 720x1280@60 of 1080x1920; at most 4 tracks, "
                    "9000 kbps at most") and "secret" not in line


def _vertical_answer(kind: str) -> dict:
    return {**ANSWER, "encoder_configurations": [
        {"type": "obs_nvenc_h264_tex", "width": 1280, "height": 720, "framerate": {"numerator": 60, "denominator": 1},
         "canvas_index": 0, "settings": {"bitrate": 4500, "bf": 2, "profile": "main"}},
        {"type": kind, "width": 1080, "height": 1920, "framerate": {"numerator": 60, "denominator": 1},
         "canvas_index": 1, "settings": {"bitrate": 5000, "bf": 2, "profile": "main"}}]}


def test_twitch_asking_hevc_for_the_vertical_canvas_gets_hevc(monkeypatch):
    from sprigcast.output import recorder

    monkeypatch.setattr(e, "engine_sends", lambda: True)
    monkeypatch.setattr(recorder, "encoder_works", lambda codec: codec == "hevc_nvenc")
    cfg = e.parse_config(_vertical_answer("obs_nvenc_hevc_tex"), "k", "h264_nvenc")
    assert [t.encoder for t in cfg.tracks] == ["h264_nvenc", "hevc_nvenc"]
    assert cfg.tracks[1].options["profile"] == "main"
    # no HEVC here, or the engine doesn't send: H.264, as before
    monkeypatch.setattr(recorder, "encoder_works", lambda codec: False)
    assert e.parse_config(_vertical_answer("obs_nvenc_hevc_tex"), "k", "h264_nvenc").tracks[1].encoder == "h264_nvenc"
    monkeypatch.setattr(recorder, "encoder_works", lambda codec: True)
    monkeypatch.setattr(e, "engine_sends", lambda: False)
    assert e.parse_config(_vertical_answer("obs_nvenc_hevc_tex"), "k", "h264_nvenc").tracks[1].encoder == "h264_nvenc"


def test_hevc_keyframes_get_hevc_sei_before_the_slice():
    sei = e.sei_nal(b"x" * 20, hevc=True)
    assert sei.startswith(b"\x00\x00\x00\x01\x4e\x01")
    vps, sps, pps, idr = (b"\x00\x00\x00\x01\x40\x01v", b"\x00\x00\x00\x01\x42\x01s", b"\x00\x00\x00\x01\x44\x01p",
                          b"\x00\x00\x00\x01\x26\x01slice")
    assert e.with_sei(vps + sps + pps + idr, sei, hevc=True) == vps + sps + pps + sei + idr


def test_an_engine_sent_enhanced_stream_counts_network_like_the_other_places():
    """Network = time with more than NETWORK_BEHIND_S waiting, not time inside the send call (62% with nothing
    waiting at 9.5 Mbps, stream review 2026-11-23)."""
    from sprigcast.output.enhanced_stream import EnhancedStreamer

    st = EnhancedStreamer.__new__(EnhancedStreamer)
    st.bitrate_kbps, st.behind_seconds, st._engine_sent = 9500, 0.0, True
    st._note_behind(0, now=0.0)
    st._note_behind(1000, now=1.0)  # almost nothing waiting
    assert st.behind_seconds == 0.0
    st._note_behind(9500 * 125, now=2.0)  # a second of the stream waiting
    assert st.behind_seconds == 1.0
    import time

    st.started_at, st.mux_seconds = time.monotonic() - 10, 2.2  # 22% inside the send call, 1 s behind
    waiting, words = st._network_share()  # the summary at Stop says what the report rows say
    assert round(waiting, 2) == 0.1 and words == "10% of the time (sending 22%)"


def test_twitchs_answer_is_kept_within_your_limit():
    from sprigcast.output import enhanced as E

    """Dew, build 6: 6,000 kbps asked for, 7,500 + 500 + 5,000 + 500 answered (about 13.5 Mbps went out)."""
    def track(kbps, canvas=0):
        return E.TrackConfig(canvas_index=canvas, width=1920, height=1080, fps=60, bitrate_kbps=kbps,
                                    keyint_sec=2, encoder="h264_nvenc", options={}, max_b_frames=2,
                                    settings={"rate_control": "CBR"})

    config = E.EnhancedConfig(tracks=[track(7500), track(500), track(5000, 1), track(500, 1)],
                                     server="rtmp://x/app", key="k", audio_kbps=160)
    line = E.fit_to_limit(config, 6000)
    assert "lowered" in line
    total = sum(t.bitrate_kbps for t in config.tracks) + config.audio_kbps
    assert total <= 6000 and all(t.bitrate_kbps >= E.LOWEST_TRACK_KBPS for t in config.tracks)
    assert config.tracks[0].bitrate_kbps > config.tracks[2].bitrate_kbps  # each lowered by the same share
    assert all(t.options["maxrate"] == f"{t.bitrate_kbps}k" for t in config.tracks)
    assert E.fit_to_limit(config, 6000) == "" and E.fit_to_limit(config, 0) == ""
