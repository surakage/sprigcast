"""Mac monitoring: late mix blocks fade and wait to gather instead of leaving clicks (static on a phone's music,
Hawthorn/user 0.6 build 5)."""

from types import SimpleNamespace

import numpy as np

from sprigcast.audio.monitor import SmoothReader
from sprigcast.sources.audio import AudioRing


def test_it_gathers_before_playing_and_fades_a_dry_run():
    ring = AudioRing(capacity=48000)
    reader = SmoothReader(ring, prime=960)
    ring.write(np.ones((480, 2), np.float32))
    assert not reader.read(480).any()  # not enough gathered yet: quiet, nothing taken
    ring.write(np.ones((960, 2), np.float32))
    assert reader.read(480)[0, 0] == 1.0  # primed: plays
    out = reader.read(1000)  # only 960 left: a dry run
    assert out[959, 0] < 0.05 and out[800, 0] == 1.0 and not out[960:].any()
    assert reader.dry == 1
    ring.write(np.ones((2000, 2), np.float32))
    back = reader.read(480)
    assert back[0, 0] == 0.0 and back[200, 0] == 1.0  # fades back in
    reader.note_status(SimpleNamespace(output_underflow=True))
    line = reader.say(100.0)
    assert "ran dry 1 time(s)" in line and "1 device underrun(s)" in line
    assert reader.say(120.0) is None  # said at most once a minute
