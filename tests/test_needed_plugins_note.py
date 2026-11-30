"""Row 132 (the PC, 2026-11-29): a PNGtuber leaf failed to start 30 times with nothing saying its plugin was
missing. At start, a note names the store plugins the garden waits on."""

from __future__ import annotations

from types import SimpleNamespace

from sprigcast import plugin_store
from sprigcast.app.main_window import MainWindow


def _window(notes):
    return SimpleNamespace(collection=object(), plugins_dir=None,
                           _saved_note=lambda title, **more: notes.append((title, more)))


def test_start_names_the_plugins_the_garden_waits_on(monkeypatch):
    plugin = SimpleNamespace(id="pngtuber", name="PNGtuber")
    monkeypatch.setattr(plugin_store, "needed", lambda c, d: [(plugin, ["Avatar"])])
    notes = []
    MainWindow._needed_plugins_note(_window(notes))
    assert notes and "PNGtuber" in notes[0][0]
    assert notes[0][1]["kind"] == "warn"


def test_no_note_when_nothing_waits(monkeypatch):
    monkeypatch.setattr(plugin_store, "needed", lambda c, d: [])
    notes = []
    MainWindow._needed_plugins_note(_window(notes))
    assert notes == []
