"""Twitch Enhanced Broadcasting: what its stream counts across reconnects."""


def test_a_reconnect_keeps_the_frames_already_sent_in_the_count():
    from types import SimpleNamespace

    from sprigcast.output.enhanced_stream import _Track

    track = _Track(0, SimpleNamespace(fps=60), SimpleNamespace(fps=60))
    track.frames = 201361
    track.reset()  # what a reconnect does (_drain)
    track.frames = 110
    assert track.frames_before + track.frames == 201471
    track.reset()
    assert (track.frames_before, track.frames) == (201471, 0)


def test_a_new_connection_starts_without_the_last_ones_backlog():
    from types import SimpleNamespace

    from sprigcast.output.enhanced_stream import _Track

    track = _Track(0, SimpleNamespace(fps=60), SimpleNamespace(fps=60))
    track.skipping = True  # behind when the connection dropped
    track.reset()
    assert not track.skipping


def test_a_silent_server_is_noticed_and_the_wait_never_reads_as_live(monkeypatch):
    """Twitch taking nothing was noticed after 20 s (the other places: 5 s), and from a drop until the next try, up
    to 30 s, Twitch still read "live", all good (engine scan, 2026-12-23)."""
    import threading
    import time
    from fractions import Fraction
    from types import SimpleNamespace as NS

    from test_enhanced import ANSWER

    from sprigcast import sprigcore
    from sprigcast.core.scene import Canvas
    from sprigcast.output import enhanced, enhanced_stream, shared_stream

    closed = threading.Event()

    class Silent:  # connected and live, then the server takes nothing more: packets stay where they are
        def __init__(self, *args):
            pass

        def stats(self):
            return NS(state_name="live", packets=12, bytes=5000, backlog_bytes=9000, send_seconds=0.0,
                      longest_send=0.0, error_text="")

        def packet(self, *args):
            pass

        def close(self):
            closed.set()

    monkeypatch.setattr(enhanced_stream, "engine_encodes_streams", lambda: True)
    monkeypatch.setattr(sprigcore, "EnhancedSender", Silent)
    monkeypatch.setattr(shared_stream, "STALL_S", 0.3)
    canvases = [Canvas(id="horizontal", width=640, height=360, fps=30), Canvas(id="vertical", width=360, height=640, fps=30)]
    st = enhanced_stream.EnhancedStreamer("Twitch", enhanced.parse_config(ANSWER, "u", "libx264"), canvases,
                                          time.perf_counter(), user_key="u")
    for track in st.tracks:
        track.encoder._templates = (NS(time_base=Fraction(1, 30)),)  # its writer is open
    monkeypatch.setattr(st, "_engine_writers", lambda: [object()] * len(st.tracks))
    thread = threading.Thread(target=st._run, daemon=True)
    thread.start()
    try:
        assert closed.wait(10)
        end = time.monotonic() + 5
        while not st.status.startswith("disconnected") and time.monotonic() < end:
            time.sleep(0.01)
        assert "took nothing" in st.status and not st.connected
        assert st.health()[0] == "bad" and "retrying" in st.health()[1]
    finally:
        st._stop.set()
        thread.join(10)
    assert not thread.is_alive()
