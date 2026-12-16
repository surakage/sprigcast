"""packaging/prune.py on a made-up Windows Python: what a CEF build leaves out of the download."""

import importlib.util
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _prune(monkeypatch):
    # prune.py reads DLL import tables with pefile (a build tool, not a SprigCast need); the tests say the tables
    try:
        import pefile  # noqa: F401
    except ImportError:
        monkeypatch.setitem(sys.modules, "pefile", types.ModuleType("pefile"))
    spec = importlib.util.spec_from_file_location("prune_windows", ROOT / "packaging" / "prune.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _touch(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x")


def test_pages_on_cef_leave_out_qml_import_libraries_and_tool_launchers(tmp_path, monkeypatch):
    home = tmp_path / "python"
    site = home / "Lib" / "site-packages"
    pyside = site / "PySide6"
    for name in ("pyside6.abi3.dll", "pyside6qml.abi3.dll", "pyside6.abi3.lib", "pyside6qml.abi3.lib",
                 "Qt6Core.dll", "Qt6Qml.dll", "QtCore.pyd", "QtQml.pyd"):
        _touch(pyside / name)
    _touch(site / "sprigcast" / "engine" / "pages" / "SprigCastPages.exe")
    for name in ("pyside6-designer.exe", "f2py.exe", "pyav.exe", "sprigcast-check.cmd"):
        _touch(home / "Scripts" / name)
    prune = _prune(monkeypatch)
    # Without real DLLs to read, say what Qt's import tables would: QtCore.pyd needs Qt6Core, the QML DLL Qt6Qml
    monkeypatch.setattr(prune, "imports", lambda dll: {"qtcore.pyd": {"qt6core.dll"},
                                                       "pyside6qml.abi3.dll": {"qt6qml.dll"}}.get(dll.name.lower(), set()))
    monkeypatch.setattr("sys.argv", ["prune.py", str(home)])

    prune.main()

    assert sorted(p.name for p in pyside.iterdir()) == ["Qt6Core.dll", "QtCore.pyd", "pyside6.abi3.dll"]
    assert sorted(p.name for p in (home / "Scripts").iterdir()) == ["sprigcast-check.cmd"]


def test_a_build_with_qt_webengine_pages_keeps_pysides_qml(tmp_path, monkeypatch):
    pyside = tmp_path / "PySide6"
    for name in ("pyside6qml.abi3.dll", "Qt6Qml.dll", "QtQml.pyd"):
        _touch(pyside / name)
    prune = _prune(monkeypatch)
    monkeypatch.setattr(prune, "imports", lambda dll: {"pyside6qml.abi3.dll": {"qt6qml.dll"}}.get(dll.name.lower(), set()))

    prune.prune_pyside(pyside, web=True)

    assert sorted(p.name for p in pyside.iterdir()) == ["Qt6Qml.dll", "QtQml.pyd", "pyside6qml.abi3.dll"]
