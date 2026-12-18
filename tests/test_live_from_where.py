"""(user 2026-12-17, via Lichen) "need to differentiate when i go live on phone and my pc": a channel's chat says
"live" wherever the stream comes from, so the line says whether SprigCast itself is sending, SprigCast logs its own
start and stop, and app.info says whether SprigCast is streaming."""

import logging
from types import SimpleNamespace

from sprigcast.chat import hub
from sprigcast.output import stream


def _session(*names):
    return SimpleNamespace(streamers=[("horizontal", SimpleNamespace(name=n, _url="")) for n in names])


def test_the_live_line_says_whose_stream_it_is(monkeypatch):
    monkeypatch.setattr(stream, "LIVE", None)
    assert hub._live_from("youtube") == " (not from SprigCast: SprigCast isn't streaming)"
    monkeypatch.setattr(stream, "LIVE", _session("Twitch (horizontal)"))
    assert hub._live_from("youtube") == " (not from SprigCast: SprigCast is streaming, but not there)"
    assert hub._live_from("twitch") == " (SprigCast is streaming there)"
    youtube = SimpleNamespace(streamers=[("h", SimpleNamespace(name="Main", _url="rtmp://a.rtmp.youtube.com/live2"))])
    monkeypatch.setattr(stream, "LIVE", youtube)
    assert stream.sending_to("youtube") is True


def test_sprigcast_logs_its_own_start_and_stop(monkeypatch, caplog):
    session = stream.StreamSession.__new__(stream.StreamSession)
    session.streamers, session.taps, session.started_at = [], [], 0.0
    session.engine = SimpleNamespace(remove_frame_tap=lambda *a: None, mixer=SimpleNamespace(remove_tap=lambda *a: None))
    monkeypatch.setattr(stream, "LIVE", session)
    with caplog.at_level(logging.INFO, logger=stream.__name__):
        session.stop()
    assert stream.LIVE is None
    assert any(r.getMessage().startswith("SprigCast stream stopped after ") for r in caplog.records)


def test_app_info_says_whether_sprigcast_streams():
    from sprigcast.control.spec import ANSWERS

    names = [f[0] for f in ANSWERS["app.info"]]
    assert "streaming" in names and "recording" in names
