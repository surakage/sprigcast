"""pw-record's own words never reach the mix as sound (Ubuntu test PC, build 50: "+646 dB" when PipeWire restarted)."""
import numpy as np

from sprigcast.sources import pulse


def test_words_in_the_sound_are_silenced_and_sound_is_left_alone(caplog):
    reader = pulse.Parec.__new__(pulse.Parec)
    reader.tool, reader.owner = "pw-record", "mic"
    sound = np.array([[0.5, -0.25], [1.2, -1.1]], dtype=np.float32)
    assert np.array_equal(reader._only_sound(sound), sound)
    words = np.frombuffer(b"pw-record: stream error: Host is down\n  ", dtype=np.float32)[:8].reshape(-1, 2)
    mixed = np.concatenate([sound, words, np.array([[np.nan, np.inf]], dtype=np.float32)])
    with caplog.at_level("WARNING"):
        clean = reader._only_sound(mixed)
        reader._only_sound(mixed)
    assert np.isfinite(clean).all() and np.abs(clean).max() <= pulse.MAX_SAMPLE
    assert np.array_equal(clean[:2], sound)
    assert sum("isn't sound" in r.message for r in caplog.records) == 1  # said once
