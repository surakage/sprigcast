"""Mikedog151, build 19: the mic's device went away for 2 min 50 s mid-stream (a USB hiccup) and only the Build
list's tag said so. A note says it's gone, and another when it's back."""

from types import SimpleNamespace

from sprigcast.app import main_window
from sprigcast.app.main_window import MainWindow, lost_device


def test_lost_device_reads_the_engines_words():
    assert lost_device("no device named Microphone (fifine Microphone)")
    assert lost_device("Microphone (fifine Microphone) went away (-2004287484), retrying")
    assert not lost_device("capturing Microphone (fifine Microphone)")
    assert not lost_device("ok")


def test_a_working_mic_that_goes_away_gets_a_note_and_one_when_back(monkeypatch):
    mic = SimpleNamespace(id="mic", kind="audio_input", name="Mic")
    said = []
    window = SimpleNamespace(collection=SimpleNamespace(sources=[mic], source=lambda sid: mic),
                             _saved_note=lambda title, **more: said.append((more["kind"], title, more["detail"])))
    clock = iter([100.0, 100.0, 270.0, 270.0])
    monkeypatch.setattr(main_window.time, "monotonic", lambda: next(clock))
    look = MainWindow._say_lost_sounds
    look(window, {"mic": "no device named Microphone"})  # never worked this run: no note (unplugged at start)
    assert said == []
    look(window, {"mic": "capturing Microphone"})
    look(window, {"mic": "Microphone went away (-2004287484), retrying"})
    look(window, {"mic": "no device named Microphone"})  # still gone: said once
    assert [k for k, *_ in said] == ["warn"] and said[0][1] == "Mic is gone"
    assert said[0][2].startswith("Its device went away (unplugged, or its USB connection dropped)")
    look(window, {"mic": "capturing Microphone"})
    assert said[-1] == ("info", "Mic is back", "It was gone for 170 s.")
