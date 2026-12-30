"""Sound filters in the Filters window (user 2026-11-21): a live view picked by the filter (curve, spectrum or
waveform), Before and after meters, a Listen switch, and preview first: you hear a change in the window and the
stream keeps the old filters until Apply."""

from __future__ import annotations

import os

import numpy as np
import pytest
from test_native_media import (
    player_lib,  # noqa: F401 (builds or finds the engine's media library)
)

from sprigcast.audio import peek
from sprigcast.audio.mixer import BLOCK
from tests.sound import Mixer
from sprigcast.audio.preview import Preview
from sprigcast.core.filters import AudioChain
from sprigcast.core.scene import Filter, SourceConfig


def _tone(level: float = 0.5) -> np.ndarray:
    t = np.arange(BLOCK) / 48000
    wave = (level * np.sin(2 * np.pi * 440 * t)).astype(np.float32)
    return np.stack([wave, wave], axis=1)


class Speakers:
    def __init__(self, device):
        self.device, self.blocks, self.started, self.stopped = device, [], False, False

    def start(self):
        self.started = True

    def stop(self):
        self.stopped = True

    def write(self, block):
        self.blocks.append(np.array(block))


def test_preview_runs_the_draft_filters_not_the_real_ones():
    # Its own sound id: peek.WATCHERS is shared, and a mixer another test left running with a sound called "mic"
    # handed this preview its silent blocks too, so the newest level read -90 dB in a full run (2026-11-22).
    sid = "preview-test-mic"
    made = []
    preview = Preview(sid, [Filter(id="g", kind="gain", name="Gain", settings={"db": -6})], device="Headphones",
                      speakers=lambda d: made.append(Speakers(d)) or made[-1], threaded=False)
    preview.start()
    try:
        assert sid in peek.WATCHERS
        peek.hand(peek.WATCHERS[sid], _tone())
        preview.work()
        before, after, levels = preview.snapshot()
        assert abs(levels[0] - 20 * np.log10(0.5)) < 0.1 and abs(levels[1] - levels[0] + 6) < 0.1
        assert np.max(np.abs(after)) == pytest.approx(np.max(np.abs(before)) * 10 ** (-6 / 20), rel=1e-3)
        preview.set_filters([Filter(id="g", kind="gain", name="Gain", settings={"db": -12})])  # an edit: heard next
        preview.set_listen("after")
        peek.hand(peek.WATCHERS[sid], _tone())
        preview.work()
        assert made and made[0].device == "Headphones" and made[0].started
        assert np.max(np.abs(made[0].blocks[-1])) == pytest.approx(0.5 * 10 ** (-12 / 20), rel=1e-3)
        preview.set_listen("before")
        peek.hand(peek.WATCHERS[sid], _tone())
        preview.work()
        assert np.max(np.abs(made[0].blocks[-1])) == pytest.approx(0.5, rel=1e-3)
        preview.set_listen("off")
        preview.work()
        assert made[0].stopped
    finally:
        preview.stop()
    assert sid not in peek.WATCHERS


def test_each_filter_knows_how_loud_the_sound_reaches_it():
    """User 2026-12-03 ("make sure it is accurate"): the curve's dot for a filter lower in the list sits where
    the sound reaches that filter, after the ones above it, not where it comes in."""
    from sprigcast.app.filters_dialog import curve_out

    sid = "preview-test-into"
    preview = Preview(sid, [Filter(id="g", kind="gain", name="Gain", settings={"db": -12}),
                            Filter(id="c", kind="compressor", name="Compressor", settings={})], threaded=False)
    preview.start()
    try:
        peek.hand(peek.WATCHERS[sid], _tone())
        preview.work()
        come_in = 20 * np.log10(0.5)
        assert preview.level_into("g") == pytest.approx(come_in, abs=0.1)
        assert preview.level_into("c") == pytest.approx(come_in - 12, abs=0.1)
        assert preview.level_into("gone") == preview.snapshot()[2][0]  # not in the chain: as it comes in
    finally:
        preview.stop()
    # the drawn curves are the engine's: a compressor above its threshold, an expander's 60 dB floor
    assert curve_out("compressor", {"threshold_db": -18, "ratio": 4, "output_db": 2}, -6) == pytest.approx(-13)
    assert curve_out("expander", {"threshold_db": -40, "ratio": 20}, -50) == pytest.approx(-110)


def test_the_mixer_hands_the_sound_before_its_filters_and_keeps_its_own():
    # Its own sound id, as above: another test's mixer still running with a "mic" would hand blocks here too.
    class Mic:
        id, kind, name, gain, settings = "mixer-test-mic", "audio_input", "Mic", 1.0, {}

        def read_block(self, n):
            return _tone()[:n]

    mic = Mic()
    mic.audio_chain = AudioChain([Filter(id="g", kind="gain", name="Gain", settings={"db": -6})])
    mixer = Mixer(report=lambda levels: None)
    got, heard = [], []
    mixer.set_sources([mic])
    mixer.add_tap(got.append, ("stream",))
    peek.add(mic.id, heard.append)
    try:
        mixer.tick()
    finally:
        peek.remove(mic.id, heard.append)
    assert np.max(np.abs(heard[0])) == pytest.approx(0.5, rel=1e-4)  # before its filters
    assert np.max(np.abs(got[0])) == pytest.approx(0.5 * 10 ** (-6 / 20), rel=1e-3)  # the stream: unchanged


@pytest.mark.usefixtures("player_lib")
def test_the_engine_hands_a_sound_before_its_filters():
    from sprigcast import sprigcore

    mixer = sprigcore.SoundMixer(clocked=False)
    try:
        sound = mixer.add_source(gain=0.5, tracks=("stream",))
        mixer.set_filters(sound, [(sprigcore.FILTER_GAIN, 0, (-6.0,))])
        tap = mixer.add_tap([sprigcore.MIXER_SOURCE_RAW_TAP + sound, sprigcore.MIXER_SOURCE_TAP + sound])
        for _ in range(3):
            mixer.push(sound, np.full((BLOCK, 2), 0.5, np.float32))
            mixer.tick()
        blocks = []
        while (got := mixer.take(tap, 2)) is not None:
            blocks.append(got[1])
        raw, after = blocks[-1][0], blocks[-1][1]
        assert float(raw.max()) == pytest.approx(0.5, rel=1e-4)
        assert float(after.max()) == pytest.approx(0.5 * 10 ** (-6 / 20) * 0.5, rel=1e-2)
        mixer.remove_tap(tap)
    finally:
        mixer.close()


# The window --------------------------------------------------------------------------------------------

def _app():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6.QtWidgets")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


class FakeHear:
    def __init__(self):
        self.filters, self.listen, self.started, self.stopped = None, "off", False, False

    def start(self):
        self.started = True

    def stop(self):
        self.stopped = True

    def set_filters(self, filters):
        self.filters = [(f.kind, f.enabled, dict(f.settings)) for f in filters]

    def set_listen(self, mode):
        self.listen = mode

    def snapshot(self):
        t = np.arange(24000) / 48000
        before = (0.4 * np.sin(2 * np.pi * 220 * t)).astype(np.float32)
        return before, before * 0.5, (-8.0, -14.0, -11.0, -17.0)


def test_view_follows_what_the_filter_does():
    from sprigcast.app.filters_dialog import curve_out, view_for

    assert view_for("compressor") == view_for("noise_gate") == view_for("limiter") == "curve"
    assert view_for("eq3") == view_for("low_cut") == view_for("noise_suppression") == "spectrum"
    assert view_for("gain") == view_for("ducking") == view_for(None) == "waveform"
    comp = {"threshold_db": -20, "ratio": 4, "output_db": 0}
    assert curve_out("compressor", comp, -30) == -30 and curve_out("compressor", comp, 0) == -15
    assert curve_out("limiter", {"threshold_db": -6}, 0) == -6
    assert curve_out("noise_gate", {"open_db": -26, "close_db": -32}, -40) < -90
    assert curve_out("upward_compressor", {"threshold_db": -20, "ratio": 2}, -40) == -30


def test_sound_window_previews_first_then_applies():
    app = _app()
    from sprigcast.app.filters_dialog import FiltersDialog

    hearing = FakeHear()
    source = SourceConfig(id="mic", kind="audio_input", name="Mic",
                          filters=[Filter(id="c", kind="compressor", name="Compressor")])
    calls = []
    d = FiltersDialog(source, lambda save=True: calls.append(save), hear=lambda sid, filters: hearing)
    assert d.preview_first and hearing.started and d.sound_view is not None
    d.resize(920, 690)
    d.show()
    app.processEvents()
    assert d.sound_view.view() == "curve"
    assert not d.sound_view.grab().isNull()  # draws the curve
    d.add("eq3")
    assert d.sound_view.view() == "spectrum"
    assert not d.sound_view.grab().isNull()
    d.add("gain")
    d.form.set_values({"db": -9})
    assert d.sound_view.view() == "waveform"
    assert not d.sound_view.grab().isNull()
    assert [k for k, _, _ in hearing.filters] == ["compressor", "eq3", "gain"] and hearing.filters[-1][2]["db"] == -9
    assert [f.kind for f in source.filters] == ["compressor"] and calls == []  # the stream still has the old ones
    d.sound_view.listen_buttons["after"].click()
    assert hearing.listen == "after"
    d.apply()
    assert [f.kind for f in source.filters] == ["compressor", "eq3", "gain"] and calls[-1] is True
    app.processEvents()
    import time

    for _ in range(50):  # let go off the UI thread
        if hearing.stopped:
            break
        time.sleep(0.01)
    assert hearing.stopped


def test_sound_window_cancel_drops_the_changes():
    _app()
    from sprigcast.app.filters_dialog import FiltersDialog

    source = SourceConfig(id="mic", kind="audio_input", name="Mic")
    d = FiltersDialog(source, lambda save=True: None, hear=lambda sid, filters: FakeHear())
    d.add("gain")
    assert source.filters == []
    d.reject()
    assert source.filters == []


def test_the_wave_takes_column_peaks_in_one_step_and_a_slow_paint_slows_the_view():
    """Mikedog151's AMD E2 (2026-11-24): the waveform held the window 0.6-1.9 s a paint, once a second."""
    import numpy as np

    from sprigcast.app.filters_dialog import SoundView, column_peaks

    samples = np.zeros(24000, np.float32)
    samples[23999] = -0.5  # the newest sample, in the last column
    samples[5] = 2.0  # clipped: never more than full height
    peaks = column_peaks(samples, 200)
    assert len(peaks) == 200 and peaks[-1] == 0.5 and peaks[0] == 1.0 and peaks[100] == 0.0
    assert len(column_peaks(np.ones(10, np.float32), 40)) == 40  # fewer samples than columns

    class Quiet:
        def snapshot(self):
            return np.zeros(100, np.float32), np.zeros(100, np.float32), (-90.0, -90.0, -90.0, -90.0)

        def set_listen(self, mode):
            pass

    _app()
    view = SoundView(Quiet(), lambda: None)
    assert view.timer.interval() == SoundView.EVERY_MS
    view._paced(400.0)  # one very slow paint: down to twice a second
    assert view.timer.interval() == SoundView.SLOWEST_MS
    for _ in range(30):
        view._paced(1.0)  # quick again: back up to the full rate
    assert view.timer.interval() == SoundView.EVERY_MS
    view.deleteLater()  # (a SoundView left alive was painted during the next test and crashed it)


def test_a_picked_listen_button_keeps_its_whole_word():
    """26r (2026-11-26): "After" was cut to "Afte" once picked, in its bolder type."""
    app = _app()
    from PySide6.QtGui import QFont, QFontMetrics

    from sprigcast.app.filters_dialog import FiltersDialog

    source = SourceConfig(id="mic", kind="audio_input", name="Mic",
                          filters=[Filter(id="e", kind="echo_reducer", name="Echo Reducer")])
    d = FiltersDialog(source, lambda save=True: None, hear=lambda sid, filters: FakeHear())
    d.resize(664, 628)
    d.show()
    d.sound_view.listen_buttons["after"].click()
    app.processEvents()
    from sprigcast.app.segmented import LIT_WEIGHT, PAD_X

    for b in d.sound_view.listen_buttons.values():  # the brand's Segmented pill (user 2026-12-09), its own padding
        bold = QFont(b.font())
        bold.setWeight(LIT_WEIGHT)
        assert b.width() >= QFontMetrics(bold).horizontalAdvance(b.text()) + 2 * PAD_X
    d.reject()
