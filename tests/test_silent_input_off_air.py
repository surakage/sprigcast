"""Maple, build 14 Mac: a mic off air in this bloom (Sound per bloom) was said to give only silence."""

import logging

from sprigcast.audio import native_mixer


def _mixer(bloom_out):
    log = native_mixer.LevelLog(now=0.0, inputs=lambda: {"mic": "MacBook Pro Microphone"})
    log.loudest = {"mic": -90.0}
    log.off_air = lambda: frozenset(bloom_out)
    return log


def test_an_off_air_mic_is_not_said_to_be_silent(caplog):
    caplog.set_level(logging.WARNING)
    off = _mixer({"mic"})
    for _ in range(off.SILENT_MINUTES + 1):
        off._say_silent_inputs({})
    assert "only silence" not in caplog.text
    on = _mixer(())
    for _ in range(on.SILENT_MINUTES + 1):
        on._say_silent_inputs({})
    assert "only silence" in caplog.text  # on air and silent: still said
