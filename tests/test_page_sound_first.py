"""A phone camera's sound arrived at the page but nothing said whether it reached the mixer (user's MacBook, build
28). The first sound a page sends to the mixer is logged, once."""
import base64
import logging

import numpy as np

from sprigcast.app.browser_audio import PageSound


def test_the_first_sound_a_page_sends_is_logged_once(caplog):
    sound = PageSound()
    block = base64.b64encode(np.full((480, 2), 0.25, dtype=np.float32).tobytes()).decode()
    with caplog.at_level(logging.INFO, logger="sprigcast.app.browser_audio"):
        sound.audio(48000, block)
        sound.audio(48000, block)
    said = [r.getMessage() for r in caplog.records if "first sound" in r.getMessage()]
    assert said == ["browser source sound: the page's first sound reached the mixer (48000 Hz)"]
    assert len(sound.ring) == 960
