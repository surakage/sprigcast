"""PySide read every module's whole source after import, to look for "PySide6": a second file per module for the
PC's virus scanner on a cold start (5-11 s starts on the user's PC, 2026-12-12). core/pyside_reads.py stops it."""

import sys
import types

from sprigcast.core import pyside_reads


def test_modules_are_judged_by_name_without_reading_their_source(monkeypatch):
    import PySide6.QtCore  # noqa: F401 - loads shibokensupport.feature

    feature = sys.modules["shibokensupport.feature"]
    monkeypatch.setattr(feature, "_mod_uses_pyside", feature._mod_uses_pyside)  # put back afterwards
    assert pyside_reads.skip({}) is True
    read = []
    monkeypatch.setattr("inspect.getsource", lambda *a, **k: read.append(a) or "")
    assert feature._mod_uses_pyside(types.ModuleType("sprigcast.app.zebra")) is True
    assert feature._mod_uses_pyside(types.ModuleType("sprigcast_plugin_countdown")) is True
    assert feature._mod_uses_pyside(types.ModuleType("numpy.linalg")) is False
    assert read == []


def test_the_off_switch_keeps_pysides_own_check(monkeypatch):
    import PySide6.QtCore  # noqa: F401

    feature = sys.modules["shibokensupport.feature"]
    before = feature._mod_uses_pyside
    monkeypatch.setattr(feature, "_mod_uses_pyside", before)
    assert pyside_reads.skip({"SPRIGCAST_PYSIDE_READS_SOURCES": "1"}) is False
    assert feature._mod_uses_pyside is before
