"""A page's sound for the mixer: two pieces of slack, and a soft dip instead of a click when it runs dry
(user/Briar 2026-12-09: 14 ms gaps every few seconds in a phone's sound on the PC)."""

import base64
import logging

import numpy as np

from sprigcast.app import browser_audio
from sprigcast.app.browser_audio import PRIME, PageSound


def _piece(n=2048, value=0.5):
    return base64.b64encode(np.full((n, 2), value, dtype=np.float32).tobytes()).decode()


def test_one_late_piece_does_not_run_it_dry():
    sound = PageSound()
    sound.audio(48000, _piece())
    assert not sound.read(480).any()  # one piece isn't enough to start
    sound.audio(48000, _piece())
    played = 0
    while played + 480 <= 2 * 2048:  # the next piece is late: the cushion carries it
        assert sound.read(480)[:, 0].min() > 0.49
        played += 480
    assert PRIME >= 4096


def test_running_dry_fades_instead_of_clicking(caplog):
    sound = PageSound()
    sound.audio(48000, _piece())
    sound.audio(48000, _piece())
    with caplog.at_level(logging.INFO, logger="sprigcast.app.browser_audio"):
        for _ in range(8):
            sound.read(480)
        last = sound.read(480)  # 4096 - 3840 = 256 left: runs dry
    left = 4096 - 8 * 480
    assert last[left - 1, 0] < 0.05 and last[left - browser_audio.FADE - 1, 0] > 0.49  # faded, not cut
    assert "ran dry 1 time" in caplog.text
    sound.audio(48000, _piece())
    sound.audio(48000, _piece())
    back = sound.read(480)
    assert back[0, 0] == 0.0 and back[browser_audio.FADE, 0] > 0.49  # fades back in
