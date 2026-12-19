"""ASIO audio interfaces (sources/asio.py, native/core/src/asio_host.cpp): labels, the engine's device text, and
the lists, with the engine's driver calls stood in for (real drivers need Windows and an interface)."""

from __future__ import annotations

import os
import sys

import pytest

from sprigcast import sprigcore
from sprigcast.audio import asio


@pytest.fixture
def fake(monkeypatch):
    monkeypatch.setattr(asio, "available", lambda: True)
    monkeypatch.setattr(asio, "_channels", {})
    monkeypatch.setattr(asio, "_failed", {})
    monkeypatch.setattr(asio, "_waits", {})
    monkeypatch.setattr(asio, "_loaded", False)
    saved: dict = {}
    monkeypatch.setattr(asio, "_read_saved", lambda: dict(saved))
    monkeypatch.setattr(asio, "_write_saved", lambda channels: saved.update(channels))
    opened: list[str] = []

    def channels(driver):
        opened.append(driver)
        if driver == "Busy ASIO":
            raise sprigcore.NativeError(-2, "another app may be using it")
        return (["Analogue 1", "Analogue 2", "Analogue 3"], ["Monitor L", "Monitor R", "Phones L", "Phones R"])

    monkeypatch.setattr(sprigcore, "asio_drivers", lambda: ["Focusrite USB ASIO", "Busy ASIO"])
    monkeypatch.setattr(sprigcore, "asio_channels", channels)
    return opened


def test_inputs_are_offered_alone_and_in_pairs_and_outputs_in_pairs(fake):
    assert asio.inputs() == [
        "ASIO: Focusrite USB ASIO · In 1 (Analogue 1)",
        "ASIO: Focusrite USB ASIO · In 1+2 (Analogue 1 + Analogue 2)",
        "ASIO: Focusrite USB ASIO · In 2 (Analogue 2)",
        "ASIO: Focusrite USB ASIO · In 3 (Analogue 3)",
    ]
    assert asio.outputs() == [
        "ASIO: Focusrite USB ASIO · Out 1+2 (Monitor L + Monitor R)",
        "ASIO: Focusrite USB ASIO · Out 3+4 (Phones L + Phones R)",
    ]


def test_a_driver_is_opened_once_for_its_names_and_a_busy_one_isnt_asked_again_at_once(fake):
    asio.inputs()
    asio.outputs()
    asio.inputs()
    assert fake == ["Focusrite USB ASIO", "Busy ASIO"]  # each once: drivers may be one app at a time


def test_a_drivers_names_are_kept_so_a_later_run_doesnt_open_it(fake, monkeypatch):
    """Realtek ASIO took the PC's own speakers over each time it was opened for its names (build 9: "Speakers
    went away" at 9 of 10 starts): opened once, then read from settings."""
    asio.inputs()
    assert fake == ["Focusrite USB ASIO", "Busy ASIO"]
    kept = asio._read_saved()
    assert set(kept) == {"Focusrite USB ASIO"}  # a driver that wouldn't open isn't kept
    monkeypatch.setattr(asio, "_channels", {})  # a new run
    monkeypatch.setattr(asio, "_failed", {})
    monkeypatch.setattr(asio, "_waits", {})
    monkeypatch.setattr(asio, "_loaded", False)
    fake.clear()
    assert asio.inputs()[0] == "ASIO: Focusrite USB ASIO · In 1 (Analogue 1)"
    assert fake == ["Busy ASIO"]  # only the one never read
    asio.forget_kept("Focusrite USB ASIO")
    asio.outputs()
    assert "Focusrite USB ASIO" in fake


def test_kept_names_live_in_settings(tmp_path, monkeypatch):
    from PySide6.QtCore import QSettings

    QSettings().remove(asio.SETTING)
    asio._write_saved({"X ASIO": (["In A"], ["Out L", "Out R"])})
    assert asio._read_saved() == {"X ASIO": (["In A"], ["Out L", "Out R"])}
    QSettings().setValue(asio.SETTING, "not json")
    assert asio._read_saved() == {}
    QSettings().remove(asio.SETTING)


def test_labels_become_the_engines_device_text():
    assert asio.engine_device("ASIO: Focusrite USB ASIO · In 1 (Analogue 1)") == "asio\tFocusrite USB ASIO\t0\t1"
    assert asio.engine_device("ASIO: Focusrite USB ASIO · In 3+4 (A + B)") == "asio\tFocusrite USB ASIO\t2\t2"
    assert asio.engine_device("ASIO: Focusrite USB ASIO · Out 3+4 (Phones L + Phones R)") == \
        "asio\tFocusrite USB ASIO\t2\t2"
    assert asio.is_label("ASIO: X · In 2")
    assert not asio.is_label("Microphone (Focusrite USB Audio)")
    with pytest.raises(ValueError):
        asio.engine_device("Speakers")


def test_a_saved_asio_mic_is_handed_to_the_engine_as_asio(monkeypatch):
    from sprigcast.sources.audio import MicSource

    src = MicSource.__new__(MicSource)
    src.loopback = False
    src.settings = {"device": "ASIO: Focusrite USB ASIO · In 2 (Analogue 2)"}
    monkeypatch.setattr(type(src), "engine_reads_here", property(lambda self: True))
    assert src.native_capture() == ("asio\tFocusrite USB ASIO\t1\t1", False)


def test_off_switch_and_other_systems_list_none(monkeypatch):
    monkeypatch.setenv("SPRIGCAST_NO_ASIO", "1")
    assert not asio.available()
    monkeypatch.delenv("SPRIGCAST_NO_ASIO")
    assert asio.available() == (sys.platform == "win32")


@pytest.mark.skipif(sys.platform == "win32" or not os.environ.get("SPRIGCAST_MEDIA_LIB"),
                    reason="the engine's stand-ins away from Windows")
def test_the_engine_has_no_asio_away_from_windows():
    assert sprigcore.asio_drivers() == []
    with pytest.raises(sprigcore.NativeError, match="Windows only"):
        sprigcore.asio_channels("Focusrite USB ASIO")
