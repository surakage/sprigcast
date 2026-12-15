"""Recording "Same as stream": a canvas being streamed is recorded from the stream's encoder, no second one."""

import time

import av

from sprigcast.output.shared import EncoderPool, SharedRecording
from sprigcast.output.shared_stream import SharedStreamEncoder, StreamLink
from sprigcast.output.stream import StreamSession, Streamer

from test_shared_stream import _Canvas, _Engine, _feed, _target  # noqa: E402
from test_stream import wait_for  # noqa: E402


def _no_network(monkeypatch):
    def refuse(self, url):
        raise OSError("no network in tests")

    monkeypatch.setattr(StreamLink, "_default_open", refuse)


def _frames(path) -> int:
    with av.open(str(path)) as f:
        assert sorted(s.type for s in f.streams) == ["audio", "video"]
        return sum(1 for _ in f.decode(video=0))


def test_one_place_gets_a_shared_encoder_only_when_asked(monkeypatch):
    _no_network(monkeypatch)
    c = _Canvas()
    for share_all, kind in ((False, Streamer), (True, StreamLink)):
        engine = _Engine()
        session = StreamSession.start(engine, [_target("tw", c)], "libx264", share_all=share_all)
        try:
            assert isinstance(session.streamers[0][1], kind)
            found = session.encoders_by_canvas()
            assert list(found) == (["horizontal"] if share_all else [])
            assert len(engine.frame_taps) == 1  # still one encoder either way
        finally:
            session.stop()
        assert engine.frame_taps == [] and engine.mixer.taps == []


def test_the_recording_keeps_the_encoder_after_the_stream_ends(tmp_path, monkeypatch):
    _no_network(monkeypatch)
    c = _Canvas()
    engine = _Engine()
    session = StreamSession.start(engine, [_target("tw", c, kbps=800)], "libx264", share_all=True)
    enc = session.shared[0]
    pool = EncoderPool(engine)
    recording = None
    try:
        _feed(enc, 0.3)
        recording = SharedRecording.start(pool, [c], tmp_path, 4000, "mkv", codec="libx264",
                                          stream_encoders=session.encoders_by_canvas())
        assert recording.recorders == [("horizontal", enc)] and pool.encoders == {}  # no second encoder
        _feed(enc, 1.0)
        session.stop()  # the stream ends; the recording goes on
        assert enc.running and enc.holders == {"recording"}
        assert any(cb == enc.push_frame for _, cb in engine.frame_taps)
        assert enc.push_audio in engine.mixer.taps
        _feed(enc, 1.0)
    finally:
        if recording is not None:
            recording.stop()
    assert wait_for(lambda: not enc.running, 10)
    assert engine.frame_taps == [] and engine.mixer.taps == []  # the last one out took it off the picture
    (path,) = recording.paths
    assert path.suffix == ".mkv" and _frames(path) > 40  # before and after the stream ended
    assert not recording.errors


def test_stopping_the_recording_leaves_the_stream_running(tmp_path, monkeypatch):
    _no_network(monkeypatch)
    c = _Canvas()
    engine = _Engine()
    session = StreamSession.start(engine, [_target("tw", c, kbps=800)], "libx264", share_all=True)
    enc = session.shared[0]
    try:
        _feed(enc, 0.2)
        recording = SharedRecording.start(EncoderPool(engine), [c], tmp_path, 4000, "mp4", codec="libx264",
                                          stream_encoders=session.encoders_by_canvas())
        _feed(enc, 1.0)
        recording.stop()
        assert enc.running and enc.holders == {"stream"} and enc.on_last_let_go is None
        assert len(engine.frame_taps) == 1
        _feed(enc, 0.2)
        assert _frames(recording.paths[0]) > 15
        # A second recording can start on the same stream.
        again = SharedRecording.start(EncoderPool(engine), [c], tmp_path / "2", 4000, "mkv", codec="libx264",
                                      stream_encoders=session.encoders_by_canvas())
        _feed(enc, 0.6)
        again.stop()
        assert _frames(again.paths[0]) > 5
    finally:
        session.stop()
    assert not enc.running and engine.frame_taps == [] and engine.mixer.taps == []


def test_dropping_the_last_place_keeps_the_encoder_for_the_recording(tmp_path, monkeypatch):
    _no_network(monkeypatch)
    c = _Canvas()
    engine = _Engine()
    session = StreamSession.start(engine, [_target("tw", c, kbps=800)], "libx264", share_all=True)
    enc = session.shared[0]
    recording = None
    try:
        _feed(enc, 0.2)
        recording = SharedRecording.start(EncoderPool(engine), [c], tmp_path, 4000, "mkv", codec="libx264",
                                          stream_encoders=session.encoders_by_canvas())
        assert session.drop("tw")
        assert enc.running and session.shared == [] and session.taps == []
        assert any(cb == enc.push_frame for _, cb in engine.frame_taps)
        _feed(enc, 0.6)
        session.stop()  # nothing left of the stream: the recording's encoder stays
        assert enc.running and enc.push_audio in engine.mixer.taps
    finally:
        if recording is not None:
            recording.stop()
    assert wait_for(lambda: not enc.running, 10)
    assert engine.frame_taps == [] and engine.mixer.taps == []


def test_a_canvas_not_being_streamed_records_with_its_own_encoder(tmp_path):
    c, v = _Canvas(), _Canvas("vertical", 90, 160)
    engine = _Engine()
    stream_enc = SharedStreamEncoder(c, 30, 800, "libx264", time.perf_counter())
    stream_enc.start()
    pool = EncoderPool(engine)
    try:
        recording = SharedRecording.start(pool, [c, v], tmp_path, 4000, "mkv", codec="libx264",
                                          stream_encoders={"horizontal": stream_enc})
        assert list(pool.encoders) == ["vertical"] and recording.borrowed == {"horizontal": stream_enc}
        recording.stop()
        assert pool.encoders == {} and stream_enc.holders == {"stream"}
    finally:
        stream_enc.stop()


def test_the_recording_borrows_the_best_encoder_of_a_canvas():
    """Enhanced Broadcasting or places of different sizes run several encoders on one canvas: "Same as stream"
    records the biggest picture (then the highest bitrate), never the small quality."""
    from types import SimpleNamespace

    def enc(w, h, kbps, running=True):
        return SimpleNamespace(running=running, holders={"stream"}, source_id="horizontal", out_width=w,
                               out_height=h, bitrate_kbps=kbps)

    small, big, bigger_rate, stopped = enc(852, 480, 1500), enc(1280, 720, 4500), enc(1280, 720, 6000), enc(1920, 1080, 6000, False)
    session = SimpleNamespace(shared=[small, big, bigger_rate, stopped])
    assert StreamSession.encoders_by_canvas(session) == {"horizontal": bigger_rate}


def _tracked_feed(enc, seconds, fps=30):
    """Frames, and a block for each of the encoder's tracks (as the mixer hands a tap with several)."""
    import numpy as np

    from test_shared_stream import H, W
    from sprigcast.render.engine import Frame

    data = bytes(W * H * 4)
    end = time.perf_counter() + seconds
    while time.perf_counter() < end:
        enc.push_frame(Frame("horizontal", W, H, data, time.perf_counter()))
        blocks = tuple(np.zeros((1600, 2), dtype=np.float32) for _ in enc.tracks)
        enc.push_audio(blocks if len(blocks) > 1 else blocks[0])
        time.sleep(1 / fps)


def test_picked_tracks_share_the_streams_picture(tmp_path, monkeypatch):
    """Game on track 3 and mic on track 4 (user 2026-12-15): "Same as stream" records just those two, from the
    stream's own encoder, with no second picture encoded. Places still get only the stream's sound."""
    _no_network(monkeypatch)
    c = _Canvas()
    engine = _Engine()
    session = StreamSession.start(engine, [_target("tw", c, kbps=800)], "libx264", share_all=True,
                                  extra_tracks=("voice", "track4"))
    enc = session.shared[0]
    pool = EncoderPool(engine)
    pool.recording_tracks = ("voice", "track4")
    recording = None
    try:
        assert enc.tracks == ("stream", "voice", "track4")
        assert enc.audio_kinds("clips", "track4") == ("audio", "audio2")  # the Clips mix is the stream's sound
        _tracked_feed(enc, 0.3)
        recording = SharedRecording.start(pool, [c], tmp_path, 4000, "mkv", codec="libx264",
                                          stream_encoders=session.encoders_by_canvas())
        assert recording.recorders == [("horizontal", enc)] and pool.encoders == {}  # no second encoder
        assert enc.file_tracks == ("voice", "track4")
        _tracked_feed(enc, 1.2)
    finally:
        if recording is not None:
            recording.stop()
        session.stop()
    assert wait_for(lambda: not enc.running, 10)
    with av.open(str(recording.paths[0])) as f:
        assert sorted(s.type for s in f.streams) == ["audio", "audio", "video"]


def test_a_place_gets_only_the_streams_own_sound():
    from fractions import Fraction

    from sprigcast.output.replay import _Packet

    link = StreamLink.__new__(StreamLink)
    link._ready, link._sender, link._started = True, None, True
    link._congested, link._delay_line = False, None
    taken = []
    link._q = type("Q", (), {"put": lambda self, item: taken.append(item[0].kind)})()
    link._backlog_bytes = 0
    link.backlog_seconds = lambda: 0.0
    for kind in ("video", "audio", "audio1", "audio2"):
        link.offer(_Packet(kind, b"x", 0, 0, Fraction(1, 1000), False))
    assert taken == ["video", "audio"]


def test_a_vod_safe_encoder_keeps_only_its_own_sound():
    enc = SharedStreamEncoder(_Canvas(), 30, 800, "libx264", time.perf_counter(), audio_track="vod",
                              extra_tracks=("recording", "voice"))
    assert enc.tracks == ("vod",)
