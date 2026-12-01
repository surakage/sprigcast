"""VST plugins in their helper (core/vst.py, native/vsthost). The helper and a plugin are built from source:
SPRIGCAST_VST_HOST names the helper, SPRIGCAST_VST_TEST_PLUGIN the VST3 SDK's again-sample-accurate.vst3 (CI's
vst job builds both). Without them only the parts that need no helper are tried."""

from __future__ import annotations

import base64
import os
import struct
import time

import numpy as np
import pytest

from sprigcast.core import vst

@pytest.fixture
def app():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


PLUGIN = os.environ.get("SPRIGCAST_VST_TEST_PLUGIN", "")
needs_helper = pytest.mark.skipif(not (vst.helper_path() and PLUGIN and os.path.exists(PLUGIN)),
                                  reason="the VST helper and a test plugin aren't built here")


def _wait(test, seconds: float = 10.0) -> bool:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if test():
            return True
        time.sleep(0.02)
    return False


def _gain_state(gain: float) -> str:
    """again-sample-accurate's own saved settings: two (id, value) pairs, Bypass (0) and Gain (1)."""
    raw = struct.pack("<IIdId", 2, 0, 0.0, 1, gain)
    return base64.b64encode(raw).decode() + "."


def _run(host, blocks: int, frames: int = 1024):
    """Feed blocks of a ramp at about real speed; returns (sent, got) in order."""
    sent, got = [], []
    for n in range(blocks):
        block = np.stack([np.linspace(-0.5, 0.5, frames, dtype=np.float32) * ((n % 7) + 1) / 7] * 2, axis=1)
        sent.append(block)
        got.append(host.process(block))
        time.sleep(0.01)
    return sent, got


def test_no_helper_means_the_sound_passes_and_the_note_says_why(monkeypatch, tmp_path):
    monkeypatch.setenv(vst.ENV_EXE, str(tmp_path / "missing"))
    host = vst.Host(str(tmp_path / "Some.vst3"))
    try:
        block = np.full((1024, 2), 0.25, np.float32)
        assert host.process(block).shape == block.shape
        assert "helper" in host.note()
    finally:
        host.close()


def test_plugins_are_found_in_the_usual_folders(monkeypatch, tmp_path):
    (tmp_path / "Maker").mkdir()
    (tmp_path / "Maker" / "Warm.vst3").mkdir()
    (tmp_path / "Bright.vst3").write_bytes(b"")
    monkeypatch.setattr(vst, "plugin_folders", lambda: [tmp_path])
    assert [name for _path, name in vst.installed(fresh=True)] == ["Bright", "Warm"]


@needs_helper
def test_the_sound_goes_through_the_plugin_one_block_later_with_its_saved_settings():
    host = vst.Host(PLUGIN, _gain_state(0.5))
    try:
        assert _wait(lambda: host.ready), host.note()
        sent, got = _run(host, 40)
        # The saved Gain of 0.5 is used, and each block comes back one block later.
        matched = sum(np.allclose(g, s * 0.5, atol=1e-5) for s, g in zip(sent[:-1], got[1:]))
        assert matched >= 30, matched
        host.set_state(_gain_state(1.0))  # the Filters window's Apply
        sent, got = _run(host, 20)
        assert sum(np.allclose(g, s, atol=1e-5) for s, g in zip(sent[-11:-1], got[-10:])) >= 8
    finally:
        host.close()


@needs_helper
def test_a_helper_that_ends_is_started_again_and_the_sound_passes_meanwhile(monkeypatch):
    monkeypatch.setattr(vst, "RESTART_S", (0.2,))
    host = vst.Host(PLUGIN)
    try:
        assert _wait(lambda: host.ready)
        host._proc.kill()
        assert _wait(lambda: not host.ready)
        assert "stopped" in host.note()
        block = np.full((1024, 2), 0.3, np.float32)
        assert host.process(block).shape == block.shape  # as it came, never an error
        assert _wait(lambda: host.ready), host.note()
    finally:
        host.close()


@needs_helper
def test_a_vst_filter_runs_its_own_helper_for_the_stream_and_for_the_filters_window(monkeypatch):
    from sprigcast.core.filters import AudioChain
    from sprigcast.core.scene import Filter

    monkeypatch.setattr(vst, "IDLE_S", 0.5)
    flt = Filter(id="fvst", kind="vst", name="VST",
                 settings={"plugin": PLUGIN, "state": _gain_state(0.5), "state_for": PLUGIN})
    live, draft = AudioChain([flt]), AudioChain([flt], role="draft")
    block = np.full((1024, 2), 0.2, np.float32)
    assert np.array_equal(live.process(block), block)  # its helper is starting: as it comes
    assert _wait(lambda: (live.process(block), draft.process(block)) and vst.find("fvst", "live") is not None
                 and vst.find("fvst", "draft") is not vst.find("fvst", "live") and vst.find("fvst", "draft").ready)
    assert vst.note("fvst") == "21 ms later"
    assert vst.find("fvst", "live").state == _gain_state(0.5)
    assert _wait(lambda: (live.process(block) is not None) and vst.find("fvst", "draft") is vst.find("fvst", "live"),
                 5)  # the window closed (its draft unused): only the stream's helper is left
    vst.drop_all()


def test_the_filters_window_keeps_the_plugins_settings_and_takes_what_its_window_turned(app, monkeypatch, tmp_path):
    from sprigcast.app.filters_dialog import FiltersDialog
    from sprigcast.core.scene import SourceConfig

    plugin = tmp_path / "Warm.vst3"
    plugin.write_bytes(b"")
    monkeypatch.setattr(vst, "installed", lambda fresh=False: [(str(plugin), "Warm")])
    opened = []
    monkeypatch.setattr(vst, "open_window", lambda fid: opened.append(fid) or "")
    turned: list[str] = []
    monkeypatch.setattr(vst, "edited_state", lambda fid: turned.pop() if turned else None)
    source = SourceConfig(id="mic", kind="audio_input", name="Mic")
    d = FiltersDialog(source, lambda save=True: None)
    d.add("vst")
    flt = d._current()
    assert set(d.form.rows) == {"plugin"}  # the plugin's own settings are kept, not shown
    d.form.setters["plugin"](str(plugin))
    d._edited()
    app.processEvents()
    assert set(d.form.rows) == {"plugin", "window_action"}
    flt = d._current()
    flt.settings["state"], flt.settings["state_for"] = "OLD.", str(plugin)
    d._edited()
    assert flt.settings["state"] == "OLD."  # an edit in the form keeps them
    d.form.rows["window_action"].click()
    assert opened == [flt.id]
    turned.append("AAAA.")
    d._show_status()
    assert d._current().settings["state"] == "AAAA."  # turned in the plugin's window: the draft takes it
    d.reject()


@needs_helper
def test_a_plugin_without_a_window_says_so_and_its_helper_can_still_close():
    """Dew row 163: "Open plugin window" that couldn't open left the helper marked as showing a window, so the
    Filters window's copy of the plugin ran until SprigCast closed. (Linux and Mac have plugin windows now.)"""
    host = vst.Host(PLUGIN, _gain_state(1.0))
    try:
        assert _wait(lambda: host.ready), host.note()
        assert not host.has_window  # the SDK's sample plugin has none
        host.open_window()
        assert _wait(lambda: host.problem == "This plugin has no window of its own"), host.problem
        assert not host.window_open
    finally:
        host.close()
