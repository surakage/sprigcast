"""Mac build 29 (2026-11-30, row 137): Change on a sound listed the Mac's devices afresh on the window thread and
held it 710 ms. The listing is made on a worker when the sound's controls show, and the picker reuses it."""

from __future__ import annotations

from types import SimpleNamespace

from sprigcast.app import main_window
from sprigcast.core import systems
from sprigcast.sources import avfoundation


def test_the_mac_picker_reuses_the_listing_made_on_showing(monkeypatch):
    asked = []
    monkeypatch.setattr(systems, "is_mac", lambda: True)
    monkeypatch.setattr(main_window, "list_audio_devices", lambda loopback, rescan=True, max_age=None:
                        asked.append((rescan, max_age)) or [SimpleNamespace(name="MacBook Pro Microphone")])
    monkeypatch.setattr("sprigcast.app.sound_pickers.ask_device", lambda *a: 1)
    window = SimpleNamespace()
    window._audio_device_choices = lambda *a, **k: main_window.MainWindow._audio_device_choices(window, *a, **k)
    picked = main_window.MainWindow._pick_audio_device(window, "audio_input")
    assert picked == "MacBook Pro Microphone"
    assert asked == [(False, main_window.MAC_PICKER_AGE_S)]


def test_a_listing_is_reused_up_to_its_age(monkeypatch):
    monkeypatch.setattr(avfoundation, "available", lambda: True)
    monkeypatch.setattr(avfoundation, "_cached", (avfoundation.time.monotonic() - 60, ([], [(0, "Mic")])))
    assert avfoundation.list_devices(max_age=120) == ([], [(0, "Mic")])
