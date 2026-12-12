"""PySide's per-module source read, skipped (all systems)."""

from __future__ import annotations

import os
import sys


def skip(environ=None) -> bool:
    """PySide reads the whole source file of every module imported after it, looking for "PySide6" to choose its
    snake_case/true_property feature default (shibokensupport.feature._mod_uses_pyside). SprigCast and its parts
    never use those features, so the reads only cost: a second file opened per module beside its compiled one,
    each looked at by the PC's virus scanner on a cold start (5 of 10 starts on the user's PC took 5-11 s instead of
    about 2 s while code files were read, 2026-12-12), and tokenized. Here the default comes from the module's name
    instead: SprigCast's own modules and plugins count as using PySide, as their sources say. Returns whether it
    was switched; SPRIGCAST_PYSIDE_READS_SOURCES=1 keeps PySide's own check."""
    env = os.environ if environ is None else environ
    feature = sys.modules.get("shibokensupport.feature")
    if env.get("SPRIGCAST_PYSIDE_READS_SOURCES") == "1" or feature is None:
        return False
    if not callable(getattr(feature, "_mod_uses_pyside", None)):
        return False  # a PySide that checks another way: left as it is

    def uses_pyside(module) -> bool:
        return str(getattr(module, "__name__", "")).startswith(("sprigcast", "PySide6"))

    feature._mod_uses_pyside = uses_pyside
    return True
