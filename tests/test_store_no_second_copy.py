"""PC live 2026-12-07: Chat Walkers imported `sprigcast.store.break_guard` for the Twitch extension's tab, which ran a
second copy of Break & End Guard (its own timer and state) beside the loaded plugin, so breaks, ads, the ending and
raid picks could each run twice. A store plugin never imports another store plugin's module."""

import re
from pathlib import Path

STORE = Path(__file__).resolve().parents[1] / "src" / "sprigcast" / "store"


def test_no_store_plugin_imports_another():
    plugins = {p.stem for p in STORE.glob("*.py") if p.stem != "__init__"}
    found = []
    for path in sorted(STORE.glob("*.py")):
        text = path.read_text(encoding="utf-8")
        for m in re.finditer(r"from sprigcast\.store import (\w+)|from sprigcast\.store\.(\w+) import|"
                             r"import sprigcast\.store\.(\w+)", text):
            name = next(g for g in m.groups() if g)
            if name in plugins and name != path.stem:
                found.append(f"{path.name}: {name}")
    assert found == []


def test_the_extension_link_reads_the_loaded_copy(monkeypatch):
    """The extension's Punish and Stream tabs read Streamer Punishments and Break & End Guard as SprigCast loaded them
    (extension_link, since the link stopped needing Chat Walkers)."""
    import sys
    import types

    from sprigcast import extension_link

    fake = types.ModuleType("sprigcast_plugin_fake_guard")

    class Fake:
        pass

    Fake.__module__ = fake.__name__
    monkeypatch.setitem(sys.modules, fake.__name__, fake)
    monkeypatch.setattr("sprigcast.core.source.source_class", lambda kind: Fake)
    assert extension_link._loaded("break_guard") is fake

    def missing(kind):
        raise KeyError(kind)

    monkeypatch.setattr("sprigcast.core.source.source_class", missing)
    assert extension_link._loaded("break_guard") is None
