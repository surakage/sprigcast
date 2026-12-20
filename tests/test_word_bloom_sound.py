"""Word Bloom's sounds and its lofi loop: made from tones (no files), small, and the loop joins itself."""

from __future__ import annotations

import os

import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from sprigcast import word_bloom_sound as wbs  # noqa: E402


def test_the_mix_rate_matches_the_mixers():
    from sprigcast.sources.audio import SAMPLE_RATE

    assert wbs.RATE == SAMPLE_RATE


def test_every_moment_has_a_short_quiet_sound():
    for name in wbs.NAMES:
        sound = wbs._make(name)
        assert sound.dtype == np.float32 and sound.ndim == 2 and sound.shape[1] == 2, name
        assert 0.05 < len(sound) / wbs.RATE <= 2.0, name
        assert 0.02 < float(np.max(np.abs(sound))) <= 0.61, name
        assert abs(float(sound[-1, 0])) < 0.02, name  # it ends at rest: no click


def test_the_lofi_loop_is_small_and_joins_its_own_start():
    loop = wbs.make_music()
    assert loop.dtype == np.int16 and loop.ndim == 1 and loop.nbytes < 2_000_000
    assert abs(len(loop) / wbs.MUSIC_RATE - wbs.BARS * 4 * 60 / wbs.BPM) < 0.01
    steps = np.abs(np.diff(loop.astype(np.float32)))
    assert abs(float(loop[0]) - float(loop[-1])) < float(np.percentile(steps, 99))  # no jump at the seam
    assert int(np.max(np.abs(loop))) <= 16_500 and float(np.sqrt(np.mean((loop / 32767.0) ** 2))) > 0.03
    assert np.array_equal(loop, wbs.make_music())  # the same loop every time


def test_music_blocks_run_on_round_the_loop():
    assert wbs.music_block(0, 960)[0] is None or wbs.music() is not None
    wbs._MUSIC[:] = [wbs.make_music()]
    try:
        size = len(wbs.music())
        block, at = wbs.music_block(size - 100, 960)
        assert block.shape == (960, 2) and block.dtype == np.float32 and at == 380
        assert float(np.max(np.abs(np.diff(block[:, 0])))) < 0.2  # smooth through the seam
        odd, at = wbs.music_block(0, 441)
        assert odd.shape == (441, 2) and at == 220
    finally:
        wbs._MUSIC.clear()


def test_the_leaf_plays_each_moment_once_and_the_loop_only_when_asked():
    from PySide6.QtWidgets import QApplication

    _app = QApplication.instance() or QApplication([])
    from sprigcast.store import word_bloom as plugin

    wbs.warm(True)
    wbs.wait()
    game = plugin.GAME
    was = (game.cues, game.state, plugin._STATE["held"])
    try:
        game.cues, game.state, plugin._STATE["held"] = [], "playing", False
        leaf = plugin.WordBloomSource("wb-test", {})
        assert not leaf.read_block(960).any()  # nothing yet, and no music unless it's turned on
        game.cue("find")
        first = leaf.read_block(960)
        assert first.shape == (960, 2) and first.any()
        for _ in range(60):
            leaf.read_block(960)
        assert not leaf.read_block(960).any()  # played once
        quiet = plugin.WordBloomSource("wb-quiet", {"sounds": False})
        game.cue("golden")
        assert not quiet.read_block(960).any()
        music = plugin.WordBloomSource("wb-music", {"sounds": False, "music": True})
        levels = [float(np.max(np.abs(music.read_block(960)))) for _ in range(200)]
        assert levels[0] < 0.05 and max(levels[100:]) > 0.05  # it fades in
        game.state = "stopped"
        for _ in range(200):
            last = music.read_block(960)
        assert not last.any()  # and out when the game stops
    finally:
        game.cues, game.state, plugin._STATE["held"] = was
