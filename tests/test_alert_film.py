"""(user 2026-12-29 "alerts preview still does not work", "if i set a sound ... it plays all the way through") Test in
the Alerts pop-up plays the alert as it will be on stream, and an alert stays up as long as its sound."""

import time
import wave

import numpy as np
import pytest

pytest.importorskip("PySide6.QtWidgets")


@pytest.fixture
def alerts():
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from sprigcast.store import alerts as module

    return module


def _tone(path, seconds):
    n = int(seconds * 48000)
    wave_ = (np.sin(np.arange(n) * 0.05) * 12000).astype(np.int16)
    with wave.open(str(path), "wb") as out:
        out.setnchannels(2)
        out.setsampwidth(2)
        out.setframerate(48000)
        out.writeframes(np.repeat(wave_[:, None], 2, axis=1).tobytes())
    return str(path)


def _gif(path):
    from PIL import Image

    frames = [Image.new("RGB", (80, 60), c) for c in ("red", "blue", "green", "white")]
    frames[0].save(path, save_all=True, append_images=frames[1:], duration=200, loop=0)
    return str(path)


def _pixels(image):
    from sprigcast.app.source_preview import _as_array

    return _as_array(image, None)


def test_a_card_comes_in_and_stands_in_one_box(alerts):
    film = alerts.AlertsSource.film({}, "twitch:follow")
    first, later, last = (_pixels(film.picture(t)) for t in (0.1, 2.0, 3.0))
    assert first.shape == later.shape == last.shape and film.seconds == 6
    assert (first[..., 3] > 0).sum() < 0.8 * (later[..., 3] > 0).sum()  # still coming in


def test_its_gif_moves(alerts, tmp_path):
    film = alerts.AlertsSource.film({"follow_media": _gif(tmp_path / "a.gif")}, "twitch:follow")
    end = time.time() + 5
    while alerts.PICTURES.get(film.media, film._tall) is None and time.time() < end:
        time.sleep(0.01)
    a, b = _pixels(film.picture(3.0)), _pixels(film.picture(3.3))
    assert a.shape == b.shape and np.abs(a.astype(int) - b.astype(int)).max() > 100


def test_its_sound_is_heard_at_its_volume_and_sets_how_long_it_plays(alerts, tmp_path):
    long = _tone(tmp_path / "long.wav", 9.5)
    film = alerts.AlertsSource.film({"follow_sound": long, "follow_volume": 50}, "twitch:follow")
    assert film.seconds == pytest.approx(9.5, abs=0.05)
    heard = film.sound()
    assert len(heard) == pytest.approx(9.5 * 48000, abs=2000) and 0.1 < np.abs(heard).max() < 0.25
    short = alerts.AlertsSource.film({"follow_sound": _tone(tmp_path / "s.wav", 1)}, "twitch:follow")
    assert short.seconds == 6  # a ding never cuts the alert short
    gone = alerts.AlertsSource.film({"follow_sound": str(tmp_path / "no.wav")}, "twitch:follow")
    assert gone.seconds == 6


def test_on_stream_it_stays_until_its_sound_is_over_and_the_next_waits(alerts, tmp_path):
    from sprigcast.events import simulated

    long = _tone(tmp_path / "long.wav", 9.5)
    wall = alerts.AlertsSource("a", {**alerts.AlertsSource.defaults, "follow_sound": long})
    try:
        end = time.time() + 5
        while alerts.SOUNDS.get(long) is None and time.time() < end:
            time.sleep(0.01)
        wall._ready_place = lambda *_a: True
        for user in ("one", "two"):
            wall.offer(simulated("twitch:follow"), test=True)
        now = time.monotonic()
        first = wall._next(now)
        assert first is not None and wall._lasts(first) == pytest.approx(9.5, abs=0.05)
        assert wall._next(now + 9.0) is first
        assert wall._next(now + 9.7) is None
        assert wall._next(now + 11) not in (None, first)
        wall.settings = {**wall.settings, "follow_sound": ""}
    finally:
        wall.stop()


def test_the_pop_ups_test_plays_it(alerts, tmp_path, monkeypatch):
    from sprigcast.app.source_preview import SampleGrab
    from sprigcast.audio import play_here

    played = []

    class Heard:
        def __init__(self, make, device, began):
            played.append(make())

        def stop(self):
            pass

    monkeypatch.setattr(play_here, "Playing", Heard)
    grab = SampleGrab(alerts.AlertsSource)
    grab.show({**alerts.AlertsSource.defaults, "follow_sound": _tone(tmp_path / "f.wav", 2)})
    grab.simulate("twitch:follow")
    got = []
    for _ in range(2):
        grab("x", got.append, False, 400)
        time.sleep(0.6)
    grab.stop()
    assert len(played) == 1 and len(played[0]) > 90000
    assert got[0].shape == got[1].shape and (got[0] != got[1]).any()
