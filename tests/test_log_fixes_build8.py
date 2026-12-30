"""From the user's build 8 log (2026-12-28): two errors SprigCast didn't catch."""
import math
import wave

import numpy as np
import pytest


def test_youtubes_next_day_without_time_zone_data(monkeypatch):
    """'No time zone found with key America/Los_Angeles': Windows has no time zone data of its own."""
    import zoneinfo

    from sprigcast.chat import youtube

    def missing(key):
        raise zoneinfo.ZoneInfoNotFoundError(key)

    monkeypatch.setattr(zoneinfo, "ZoneInfo", missing)
    now = 1798516800.0  # 2026-12-29 04:00 UTC = Dec 28, 8 PM Pacific
    assert youtube.next_youtube_day(now) == 1798531200.0  # Dec 29, midnight at UTC-8


def test_an_event_sound_is_read_without_qt_multimedia(tmp_path):
    """Play next to an event's sound said "No module named 'PySide6.QtMultimedia'": the build leaves it out."""
    from sprigcast.app.needs_you_alert import file_sound

    path = tmp_path / "ding.wav"
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(44100)
        tone = (np.sin(2 * math.pi * 440 * np.arange(22050) / 44100) * 16000).astype("<i2")
        w.writeframes(tone.tobytes())
    sound = file_sound(str(path), volume=0.5)
    assert sound.shape[1] == 2 and sound.dtype == np.float32
    assert abs(len(sound) - 24000) < 600  # half a second at 48 kHz
    assert 0.12 < float(np.abs(sound).max()) < 0.3  # half of about 0.49 (a little less spread over two sides)


def test_the_event_list_play_no_longer_imports_qt_multimedia():
    import inspect

    from sprigcast.app import event_list

    assert "import QAudioOutput" not in inspect.getsource(event_list)
