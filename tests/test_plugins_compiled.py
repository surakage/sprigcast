"""The Mac app tells Python not to write compiled files (nothing may go into the signed app), so plugins in your own
folder were compiled again at every start: they get a compiled file beside them all the same."""

import importlib.util
import os
import py_compile
import sys
from pathlib import Path

import pytest

import sprigcast
from sprigcast import plugins


@pytest.fixture
def plugin(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "dont_write_bytecode", True)
    monkeypatch.setattr(plugins, "_IN_HELPER", True)
    path = tmp_path / "compiled_check.py"
    path.write_text("VALUE = 1\n")
    yield path
    sys.modules.pop("sprigcast_plugin_compiled_check", None)


def _load(path):
    assert plugins.load_plugin_file(path) is None
    return sys.modules["sprigcast_plugin_compiled_check"].VALUE


def test_a_plugin_is_compiled_once_and_again_when_it_changes(plugin, monkeypatch):
    made = []
    real = py_compile.compile
    monkeypatch.setattr(py_compile, "compile", lambda *a, **k: made.append(a[0]) or real(*a, **k))
    assert _load(plugin) == 1 and Path(importlib.util.cache_from_source(str(plugin))).exists()
    assert _load(plugin) == 1 and len(made) == 1  # the second start uses it
    plugin.write_text("VALUE = 22\n")
    os.utime(plugin, (1_700_000_000, 1_700_000_000))
    assert _load(plugin) == 22 and len(made) == 2


def test_nothing_is_written_into_sprigcast_itself(monkeypatch):
    monkeypatch.setattr(sys, "dont_write_bytecode", True)
    monkeypatch.setattr(py_compile, "compile", lambda *a, **k: pytest.fail("wrote into the app"))
    plugins._keep_compiled(Path(sprigcast.__file__).parent / "store" / "countdown.py")


def test_a_plugin_that_doesnt_compile_still_says_why(plugin):
    plugin.write_text("def broken(:\n")
    assert "SyntaxError" in plugins.load_plugin_file(plugin)
