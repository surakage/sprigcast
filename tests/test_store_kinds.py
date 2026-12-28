"""What a store plugin registers is a real sprig, not something beside it. Acorn Toss v98 (0.7 test build 7, Dew): a helper
put between @register(KIND) and its class took the class's place, so its settings opened empty and its sprig drew nothing.
The plugin's own tests used the class by name and never saw it."""

import ast
from pathlib import Path

import pytest

from sprigcast import plugin_store
from sprigcast.core import source
from sprigcast.core.source import Source, create_source, known_kinds, source_class

pytest.importorskip("PySide6.QtWidgets")

STORE = Path(__file__).resolve().parents[1] / "src" / "sprigcast" / "store"


def _registers(path: Path) -> bool:
    return any(ast.unparse(d).startswith("register(") for node in ast.parse(path.read_text("utf-8")).body
               for d in getattr(node, "decorator_list", ()))


def test_register_sits_on_a_class_in_every_store_file():
    wrong = [f"{path.name}:{node.lineno} {node.name}" for path in sorted(STORE.glob("*.py"))
             for node in ast.parse(path.read_text("utf-8")).body if isinstance(node, ast.FunctionDef)
             for d in node.decorator_list if ast.unparse(d).startswith("register(")]
    assert not wrong, f"@register(KIND) is on a function, not the sprig's class: {', '.join(wrong)}"


@pytest.mark.parametrize("pid", [p.id for p in plugin_store.catalog() if _registers(p.file)])
def test_an_added_store_plugin_makes_a_real_sprig(pid, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    known_kinds()  # the built-in ones are in first
    before = dict(source._REGISTRY)
    monkeypatch.setattr(source, "_REGISTRY", dict(before))  # another test may have this plugin in already
    entry = next(p for p in plugin_store.catalog() if p.id == pid)
    assert plugin_store.install(tmp_path / "plugins", entry) is None
    try:
        added = [kind for kind in known_kinds() if source_class(kind) is not before.get(kind)]
        assert added, f"{pid} added no sprig"
        for kind in added:
            cls = source_class(kind)
            assert isinstance(cls, type) and issubclass(cls, Source), kind
            assert isinstance(create_source(kind, "test", dict(cls.defaults)), Source), kind
    finally:
        plugin_store.remove(tmp_path / "plugins", pid)
