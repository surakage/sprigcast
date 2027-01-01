"""YouTube shows a stream only in a broadcast waiting on its key (Dew 01-01: 2 minutes sent with nothing waiting,
while SprigCast said live). youtube_shown asks YouTube a few times until it finds one, and the status word says
"YouTube isn't showing this stream" when it finds none."""

import logging
import time

from sprigcast.app.health_word import Second, _level
from sprigcast.output import youtube_shown


def _wait_read():
    for _ in range(200):
        if not youtube_shown._state["reading"]:
            return
        time.sleep(0.01)


def test_nothing_live_on_the_key_is_said_and_a_live_one_stops_the_asking(monkeypatch, caplog):
    caplog.set_level(logging.INFO, logger="sprigcast.output.youtube_shown")
    youtube_shown.forget()
    answers = [False, True]
    asked = []
    monkeypatch.setattr(youtube_shown, "_fetch", lambda refs: asked.append(refs) or answers.pop(0))
    places = [("horizontal", "youtube-key-1")]
    assert youtube_shown.look(places, now=100.0) is False
    assert youtube_shown.look(places, now=100.0 + youtube_shown.FIRST_S - 1) is False and asked == []  # too soon
    youtube_shown.look(places, now=100.0 + youtube_shown.FIRST_S)
    _wait_read()
    assert asked == [["youtube-key-1"]]
    assert youtube_shown.look(places, now=100.0 + youtube_shown.FIRST_S + 1) is True
    assert "YouTube shows no live stream on this key 40 s after the start" in caplog.text
    youtube_shown.look(places, now=100.0 + youtube_shown.FIRST_S + youtube_shown.AGAIN_S)
    _wait_read()
    assert youtube_shown.look(places, now=200.0) is False
    assert "YouTube shows the stream (looked 60 s after the start)" in caplog.text
    youtube_shown.look(places, now=10_000.0)
    assert len(asked) == 2  # found: never asked again
    assert "youtube-key-1" not in caplog.text
    assert youtube_shown.look([], now=10_001.0) is False


def test_can_t_tell_says_nothing_and_asking_stops_after_a_while(monkeypatch):
    youtube_shown.forget()
    asked = []
    monkeypatch.setattr(youtube_shown, "_fetch", lambda refs: asked.append(1) or None)
    places = [("horizontal", "k")]
    youtube_shown.look(places, now=0.0)
    youtube_shown.look(places, now=youtube_shown.FIRST_S)
    _wait_read()
    assert youtube_shown.look(places, now=youtube_shown.FIRST_S + 1) is False  # not signed in: nothing said
    youtube_shown.look(places, now=youtube_shown.LAST_S + 1)
    assert len(asked) == 1


def test_the_status_word_says_youtube_isn_t_showing_it():
    second = Second(fps=60, target=60, render_ms=4, live=True, stream_frames=60, unseen_places=("YouTube",))
    assert _level([second]) == (2, "YouTube isn't showing this stream")
    assert _level([Second(fps=60, target=60, render_ms=4, unseen_places=("YouTube",))]) == (0, "")  # not live
