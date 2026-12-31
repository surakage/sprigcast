"""The stream report's numbers on the engine's writer (PC soak 2026-11-20: "encode 0.0 ms" on every line)."""

from types import SimpleNamespace

from sprigcast.output.recorder import Recorder


def test_the_engines_encode_time_is_this_encoders_encode_time(tmp_path):
    rec = Recorder(tmp_path / "x.mkv", 64, 36, 60, 800, "h264_nvenc", 0.0, "mkv")
    stats = SimpleNamespace(frames_written=600, frames_in=600, frames_repeated=0, frames_dropped=0, bytes=10_000,
                            write_seconds=0.5, longest_write=0.01, queued=0, state_name="writing", on_card=1,
                            recoveries=0, encode_seconds=1.2)
    rec._writer_numbers(SimpleNamespace(stats=lambda: stats, on_card=True))
    assert rec.encode_seconds == 1.2 and rec.stats()["encode_ms"] == 2.0
    del stats.encode_seconds  # an engine from before it counted: 0, as before
    rec._writer_numbers(SimpleNamespace(stats=lambda: stats, on_card=True))
    assert rec.encode_seconds == 0.0


def test_waiting_on_the_network_counts_a_full_send_buffer_not_time_handing_packets_over(monkeypatch):
    """PC soak 2026-11-20: "network 41%" with 0 dropped and backlog 0 was the sender waiting for Python's lock."""
    import time as _time

    from test_shared_stream import _Canvas

    from sprigcast.output import shared_stream
    from sprigcast.output.replay import _Packet
    from sprigcast.output.shared_stream import SharedStreamEncoder, StreamLink

    enc = SharedStreamEncoder(_Canvas(), 30, 6000, "libx264", _time.perf_counter())
    link = StreamLink("Twitch", "rtmp://x/app", "k", enc)
    clock = [100.0]
    monkeypatch.setattr(shared_stream.time, "perf_counter", lambda: clock[0])

    class _Out:
        def mux(self, packet):
            clock[0] += 0.012  # slow to hand over (Python's lock), the upload itself has room

    import fractions

    p = _Packet("video", b"x" * 100, 0, 0, fractions.Fraction(1, 1000), True)
    streams = {"video": None}
    monkeypatch.setattr(shared_stream, "log_live", lambda st: None)
    import av

    monkeypatch.setattr(av, "Packet", lambda data: SimpleNamespace(size=len(data)))
    for _ in range(50):
        link._send(_Out(), streams, p)
        clock[0] += 0.02
    assert link.mux_seconds > 0.5 and link.behind_seconds == 0.0  # sending took time, nothing was waiting
    link._backlog_bytes = 6000 * 1000 // 8  # a second of video waiting: the upload is behind
    for _ in range(10):
        link._send(_Out(), streams, p)
        clock[0] += 0.02
    assert abs(link.behind_seconds - 10 * 0.032) < 0.05
    assert "sending_pct" in link.stats() and "(sending" in link.summary()


def test_a_live_flvs_header_note_is_information_not_a_warning(caplog):
    import logging

    from sprigcast.app.logbook import quiet_live_flv

    quiet_live_flv()
    quiet_live_flv()  # once only
    flv = logging.getLogger("libav.flv")
    with caplog.at_level(logging.INFO):
        flv.warning("Failed to update header with correct duration.")
        flv.warning("Failed to update header with correct filesize.")
        flv.warning("Something else")
    levels = [(r.levelname, r.getMessage()) for r in caplog.records if r.name == "libav.flv"]
    assert levels[0] == ("INFO", "Failed to update header with correct duration. (normal when a live stream ends)")
    assert levels[1][0] == "INFO" and levels[2] == ("WARNING", "Something else")
    assert sum(1 for f in flv.filters if type(f).__name__ == "LiveFlvQuiet") == 1


def test_libav_lines_arent_held_back_to_be_written_later():
    """PyAV tallied a line FFmpeg repeated and wrote it when the next different line came: a camera's refused
    modes appeared as errors when a place stopped, minutes later (live 2026-11-21)."""
    import av.logging

    from sprigcast.app import main

    before = av.logging.get_skip_repeated()
    try:
        av.logging.set_skip_repeated(True)
        assert main.import_av() and av.logging.get_skip_repeated() is False
    finally:
        av.logging.set_skip_repeated(before)


def test_a_connection_the_server_stopped_reading_is_made_again():
    """PC live 2026-11-25: YouTube (horizontal) took nothing for 23 s and dropped 907 frames before Windows ended it."""
    from sprigcast.output.shared_stream import StallWatch

    w = StallWatch(5.0)
    looks = lambda start, seconds, *how: [w.stalled(start + i / 8, *how) for i in range(int(seconds * 8) + 1)]  # noqa: E731
    assert not any(looks(0.0, 4.875, 100, 50_000, True))  # a short wait on the network is normal
    assert w.stalled(5.0, 100, 50_000, True)
    assert not w.stalled(6.0, 101, 50_000, True)  # it moved again: counted from now
    assert not any(looks(6.0, 14, 101, 0, True))  # nothing waiting to go: the encoder, not the network
    assert not any(looks(20.0, 10, 101, 50_000, False))  # still connecting: connect_timeout covers that
    assert not any(looks(30.125, 4.75, 101, 50_000, True))
    assert w.stalled(35.0, 101, 50_000, True)


def test_a_connection_isnt_ended_for_the_time_sprigcast_itself_stopped():
    """Mikedog151, SC-UAMXJJ: everything in SprigCast waited 10 s, and Twitch, which kept reading, was dropped."""
    from sprigcast.output.shared_stream import StallWatch

    w = StallWatch(5.0)
    assert not w.stalled(100.0, 7, 50_000, True)
    assert not w.stalled(100.1, 7, 50_000, True)
    assert not w.stalled(110.3, 7, 50_000, True)  # the first look after it, before the next packet went out
    assert not w.stalled(110.4, 8, 50_000, True)
    assert not w.stalled(120.4, 8, 50_000, True)
    assert not any(w.stalled(120.4 + i / 10, 8, 50_000, True) for i in range(1, 39))
    assert any(w.stalled(124.3 + i / 10, 8, 50_000, True) for i in range(4))  # and a real one is still found


def test_youtube_goes_over_rtmps():
    from sprigcast.output import stream

    assert stream.SERVICES["youtube"].server.startswith("rtmps://a.rtmps.youtube.com:443/")


def test_a_goodbye_that_cant_be_sent_is_information_not_an_error(caplog):
    """Switching a place off while live logged "ERROR libav.tls: Failed to send close message" (Dew's row 58)."""
    import logging

    from sprigcast.app.logbook import quiet_live_flv

    quiet_live_flv()
    tls = logging.getLogger("libav.tls")
    with caplog.at_level(logging.INFO):
        tls.error("Failed to send close message")
        tls.error("something else")
    levels = {r.getMessage().split(" (")[0]: r.levelname for r in caplog.records}
    assert levels == {"Failed to send close message": "INFO", "something else": "ERROR"}


def test_a_place_whose_encoder_closed_at_a_normal_stop_is_not_a_drop(caplog, monkeypatch):
    """At every normal stop the places sharing an encoder logged "dropped: the encoder stopped" and counted a
    reconnect try (Dew's row 56). When the stop follows it is an ending; when it doesn't, it is still a drop."""
    import logging
    import threading
    import types

    from sprigcast.output import stream

    monkeypatch.setattr(stream, "STOP_FOLLOWS_S", 0.01)
    place = types.SimpleNamespace(name="Facebook (horizontal)", _stop=threading.Event(), status="live")
    assert not stream.ended_with_the_stream(place, "the encoder stopped")  # nobody stopped it: a real drop
    place._stop.set()
    assert not stream.ended_with_the_stream(place, "Connection reset by peer")
    with caplog.at_level(logging.INFO):
        assert stream.ended_with_the_stream(place, "the encoder stopped")
    assert place.status == "stopped" and "ended with the stream" in caplog.text and "dropped" not in caplog.text


def test_a_place_sent_at_another_places_bitrate_says_so():
    """Dew, owner's build 20 stream: Kick set 4500 went out at 5000 to share YouTube's encoder, and the streamer
    wasn't told. Its summary says it; one sent at its own bitrate says nothing more."""
    import time as _time

    from test_shared_stream import _Canvas

    from sprigcast.output.shared_stream import SharedStreamEncoder, StreamLink

    enc = SharedStreamEncoder(_Canvas(), 60, 5000, "libx264", _time.perf_counter())
    kick = StreamLink("Kick", "rtmp://x/app", "k", enc)
    kick.own_kbps, kick.shares_with = 4500, ["YouTube"]
    kick.frames = 100
    youtube = StreamLink("YouTube", "rtmp://x/app", "k", enc)
    youtube.own_kbps, youtube.shares_with = 5000, ["Kick"]
    youtube.frames = 100
    enc.links += [kick, youtube]
    kick._first_live_at = youtube._first_live_at = _time.monotonic()
    assert "(set 4500 + 160 sound; sent at 5000 to share YouTube's encoder)" in kick.summary()
    assert "sent at" not in youtube.summary()
    youtube._first_live_at = 0.0  # report SC-VCHAVB: YouTube never connected, so Kick shared nothing
    assert "sent at" not in kick.summary()


def test_a_place_waiting_on_one_that_never_connected_goes_out_at_its_own_bitrate(caplog):
    """Mike, report SC-VCHAVB: Twitch went out at YouTube's 6000 for the whole stream while YouTube never
    connected. Once Twitch has been live a while with YouTube still not connected, the encoder takes Twitch's own
    bitrate, and goes back to the shared one when YouTube connects."""
    import logging
    import time as _time

    from test_shared_stream import _Canvas

    from sprigcast.output import shared_stream
    from sprigcast.output.shared_stream import SharedStreamEncoder, StreamLink

    enc = SharedStreamEncoder(_Canvas(), 30, 6000, "libx264", _time.perf_counter())
    twitch = StreamLink("Twitch", "rtmp://x/app", "k", enc)
    youtube = StreamLink("YouTube", "rtmp://x/app", "k", enc)
    twitch.own_kbps, twitch.shares_with = 4500, ["YouTube"]
    youtube.own_kbps, youtube.shares_with = 6000, ["Twitch"]
    enc.links += [twitch, youtube]
    now = _time.monotonic()
    assert enc.share_cap(now) is None  # nobody live yet
    twitch.connected, twitch._first_live_at = True, now
    assert enc.share_cap(now + 5) is None  # places connect a few seconds apart at the start
    # (a hair past the wait: (now + 15) - now rounds to 14.999999... for some clock readings, and failed at random)
    assert enc.share_cap(now + shared_stream.WAIT_FOR_OTHERS_S + 0.001) == 4500
    caplog.set_level(logging.INFO, logger="sprigcast.output.shared_stream")
    enc._look_at_cap(now + 20)
    assert enc._send_kbps == 4500 and enc.current_kbps == 4500
    assert "YouTube not connected yet, so Twitch goes out at 4500 kbps (its own) instead of 6000" in caplog.text
    assert enc._next_rate()[0] == 4500  # the encoder is told
    youtube.connected, youtube._first_live_at = True, now + 30
    enc._look_at_cap(now + 31)
    assert enc._send_kbps == 6000 and "back to 6000 kbps shared" in caplog.text
    youtube.connected = False  # dropped after going live: it's coming back, so the shared bitrate stays
    assert enc.share_cap(now + 60) is None
    enc.links.remove(youtube)
    twitch.own_kbps = 6000
    assert enc.share_cap(now + 60) is None  # alone, or already at its own bitrate: nothing to change


def test_the_stream_session_counts_frames_drawn_late_since_it_started():
    from types import SimpleNamespace

    from sprigcast.output.stream import StreamSession

    engine = SimpleNamespace(late_ticks=40)
    session = StreamSession(engine, [])
    engine.late_ticks = 2472
    assert session.late == 2432


def test_the_end_of_stream_summary_says_never_connected_once_a_place():
    """Mike, report SC-VCHAVB: "YouTube (horizontal): never connected" came 5 times, once "(stopped)" and 4 times
    with the error. One line is left, the one saying why, where the first one was."""
    from sprigcast.output.stream import end_lines

    why = "disconnected: the server ended the connection as it was starting (I/O error)"
    lines = ["Offline. Last stream 0:05:17",
             "YouTube (horizontal): never connected (stopped)",
             "Twitch (horizontal): 0 of 10215 frames dropped (0.0%), averaged 4510 kbps (set 4500).",
             *[f"YouTube (horizontal): never connected ({why}) (switched off 0:0{n}:00 in)" for n in range(1, 5)]]
    assert end_lines(lines) == [lines[0], lines[-1], lines[2]]
    # Real numbers for that place elsewhere: no "never connected" for it at all
    assert end_lines(["Kick: never connected (stopped)", "Kick: 0 of 50 frames dropped (0.0%)."]) == \
        ["Kick: 0 of 50 frames dropped (0.0%)."]
    assert end_lines(["Kick: never connected (stopped)"]) == ["Kick: never connected (stopped)"]


def test_x264_with_steady_bitrate_keeps_the_shared_bitrate():
    """x264's strict CBR signalling can't change its bitrate mid-stream, so share_cap leaves it as set rather than
    log a change that never happens."""
    import time as _time

    from test_shared_stream import _Canvas

    from sprigcast.output.shared_stream import SharedStreamEncoder, StreamLink

    enc = SharedStreamEncoder(_Canvas(), 30, 6000, "libx264", _time.perf_counter())
    twitch, youtube = StreamLink("Twitch", "u", "k", enc), StreamLink("YouTube", "u", "k", enc)
    twitch.own_kbps = 4500
    enc.links += [twitch, youtube]
    twitch.connected, twitch._first_live_at = True, _time.monotonic() - 60
    assert enc.share_cap(_time.monotonic()) == 4500
    assert "nal-hrd" in enc._video_options()
    assert enc.share_cap(_time.monotonic()) is None
