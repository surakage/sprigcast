"""Known traps, checked in the code itself (S6, 2026-12-09).

Each check below is a mistake that already cost us once. The test reads SprigCast's source (it runs nothing), so it's
quick and light. A new case fails here, with the file, line and what to do instead. The few older cases that were
already in the code are listed by file, class or function and name (not line), so they keep passing until someone
tidies them. Don't add to those lists without a reason next to the entry.

Run it on its own to see everything it found: python tests/test_known_traps.py
"""
from __future__ import annotations

import ast
import importlib
import os
import sys
from functools import cache
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "sprigcast"
QT_MODULES = ("QtCore", "QtGui", "QtWidgets", "QtNetwork", "QtSvg", "QtOpenGL", "QtOpenGLWidgets", "QtQml",
              "QtQuick", "QtMultimedia")
STORE = {p.stem for p in (SRC / "store").glob("*.py") if not p.stem.startswith("_")}

# Older cases, kept until tidied: (file under src/sprigcast, class or function, name).
# Qt widgets with an attribute named like one of their own Qt methods (self.size = QComboBox() hides size()).
# None of these are called as methods on these objects today; renaming them touches pages other code reads.
SHADOW_OK: set = set()  # all tidied (Root, 2026-12-09)
# App code reading a store plugin's module directly. Gradient's picture/SHAPES are plain helpers; pngtuber_dialog
# wants the copy that ships with SprigCast on purpose (see its comment).
STORE_IMPORT_OK = {
    ("app/pngtuber_dialog.py", "tuber_module", "pngtuber"),
}
# processEvents() runs everything waiting, inside whatever called it. These run before the main window exists, keep
# a progress bar alive while a worker thread does the job (user input excluded), or wait on a system prompt.
PROCESS_EVENTS_OK = {
    # A plugin's settings made in pieces (user 2026-12-28, build 7: they froze the app for seconds). User input is
    # excluded, and its callers run the pop-up's own event loop right after, inside the same handler.
    ("app/breathe.py", "__call__"),
    ("app/main.py", "waiting"),
    ("app/starting.py", "show_starting"),
    ("app/main_window.py", "_guide_camera"),
    ("app/gardens_menu.py", "run"),
    ("core/workers.py", "_wait"),
    ("tools/memcheck.py", "*"),  # a test tool, not the app
}


@cache
def qt_classes() -> dict[str, type]:
    found = {}
    for name in QT_MODULES:
        try:
            module = importlib.import_module(f"PySide6.{name}")
        except ImportError:
            continue
        for attr in dir(module):
            value = getattr(module, attr)
            if isinstance(value, type) and attr.startswith("Q"):
                found[attr] = value
    return found


def _methods(cls: type) -> set[str]:
    return {a for k in cls.__mro__ for a, v in vars(k).items() if callable(v) and not a.startswith("_")}


@cache
def qt_method_names() -> tuple[frozenset[str], frozenset[str]]:
    """(every Qt method name, every Qt plain data field name: QStyleOption.rect and the like)."""
    methods, fields = set(), set()
    for cls in qt_classes().values():
        for attr, value in vars(cls).items():
            if attr.startswith("_"):
                continue
            (methods if callable(value) else fields).add(attr)
    return frozenset(methods), frozenset(fields)


def _files(folder: Path):
    for path in sorted(folder.rglob("*.py")):
        if "__pycache__" not in path.parts:
            yield path


class _Scan:
    """Walks one file, knowing the class and function each node sits in."""

    def __init__(self, path: Path, base: Path):
        self.rel = path.relative_to(base).as_posix()
        self.tree = ast.parse(path.read_text(encoding="utf-8"), str(path))
        self.found: list[tuple[str, str, int, str, str]] = []  # (check, where, line, name, message)
        self.where: list[str] = []
        self.parents: dict[ast.AST, ast.AST] = {}
        for node in ast.walk(self.tree):
            for child in ast.iter_child_nodes(node):
                self.parents[child] = node

    def add(self, check, node, name, message):
        self.found.append((check, self.where[-1] if self.where else "*", node.lineno, name, message))


def _bound_name(node: ast.Attribute) -> bool:
    return isinstance(node.value, ast.Name) and node.value.id[:1] == "Q"  # QAbstractSpinBox.setAlignment = ...


def scan_src() -> list[tuple[str, str, str, int, str, str]]:
    """Every trap in src/sprigcast: (check, file, class or function, line, name, what to do)."""
    methods, fields = qt_method_names()
    getters = {m for m in methods if (m[:2] == "is" and m[2:3].isupper()) or (m[:3] == "has" and m[3:4].isupper())}
    classes = qt_classes()
    out = []
    for path in _files(SRC):
        scan = _Scan(path, SRC)

        def check(node, scan=scan):
            parent = scan.parents.get(node)
            if isinstance(node, ast.Attribute) and isinstance(node.ctx, ast.Store):
                name = node.attr
                # 1. obj.httpUserAgent = "..." replaces the Qt getter on that object; Qt never sees the value
                #    (#1379's Chrome user agent, which then leaked every page's profile: build 3).
                if (name[:1].islower() and any(c.isupper() for c in name) and name in methods and name not in fields
                        and not name.endswith("Event") and not _bound_name(node)):
                    scan.add("qt-setter", node, name,
                             f"'{name}' is a Qt method: call its setter (set{name[:1].upper()}{name[1:]}(...)) instead")
            if isinstance(node, ast.Attribute) and isinstance(node.ctx, ast.Load) and node.attr in getters:
                # 2. `if widget.isVisible:` is always true: the method itself, not its answer.
                called = isinstance(parent, ast.Call) and parent.func is node
                tested = ((isinstance(parent, (ast.If, ast.While, ast.IfExp, ast.Assert)) and parent.test is node)
                          or isinstance(parent, ast.BoolOp)
                          or (isinstance(parent, ast.UnaryOp) and isinstance(parent.op, ast.Not)))
                if tested and not called:
                    scan.add("qt-uncalled", node, node.attr, f"'{node.attr}' is a Qt method: write {node.attr}()")
            if isinstance(node, (ast.Import, ast.ImportFrom)) and not scan.rel.startswith("store/"):
                # 3. Store plugins run as sprigcast_plugin_<name>; importing sprigcast.store.<name> starts a second
                #    copy with its own timers (Break Guard ran twice live, 2026-12-07).
                names = []
                if isinstance(node, ast.Import):
                    names = [a.name.split(".")[2] for a in node.names if a.name.startswith("sprigcast.store.")]
                elif node.module == "sprigcast.store":
                    names = [a.name for a in node.names]
                elif node.module and node.module.startswith("sprigcast.store."):
                    names = [node.module.split(".")[2]]
                for name in names:
                    if name in STORE:
                        scan.add("store-import", node, name,
                                 f"don't import sprigcast.store.{name}: use "
                                 f"sys.modules[source_class(kind).__module__] (the copy that's running)")
            if isinstance(node, (ast.Import, ast.ImportFrom)) and scan.rel.startswith("store/"):
                mod = node.module if isinstance(node, ast.ImportFrom) else None
                names = [a.name for a in node.names] if isinstance(node, ast.Import) else []
                if (mod or "").startswith("sprigcast.store") or any(n.startswith("sprigcast.store.") for n in names):
                    scan.add("store-import", node, mod or names[0],
                             "a store plugin can't import another one: it starts a second copy of it")
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                    and node.func.attr == "processEvents"):
                # 4. Running the event loop from inside a handler re-enters SprigCast mid-change.
                scan.add("process-events", node, "processEvents",
                         "don't run the event loop from inside a handler: move the work to a QTimer.singleShot(0)")
            if isinstance(node, ast.Call) and getattr(node.func, "id", getattr(node.func, "attr", "")) == \
                    "QTreeWidgetItemIterator":
                # 6. Each one stays registered with its tree: the next drag-reorder updated a leftover one
                # pointing at a deleted row and crashed in Qt6Widgets (PC, 0.6 build 5).
                scan.add("item-iterator", node, "QTreeWidgetItemIterator",
                         "walk the rows with topLevelItem()/child() instead: a leftover iterator crashes a later drag")
            if isinstance(node, ast.ClassDef):
                # 5. self.size = QComboBox() in a Qt widget hides its own size(): any helper calling it breaks.
                bases = [b.id if isinstance(b, ast.Name) else b.attr if isinstance(b, ast.Attribute) else ""
                         for b in node.bases]
                qt = [classes[b] for b in bases if b in classes]
                if qt:
                    own = {f.name for f in node.body if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef))}
                    inherited = set().union(*(_methods(c) for c in qt)) - own
                    for inner in ast.walk(node):
                        if (isinstance(inner, ast.Attribute) and isinstance(inner.ctx, ast.Store)
                                and isinstance(inner.value, ast.Name) and inner.value.id == "self"
                                and inner.attr in inherited and not inner.attr.endswith("Event")):
                            scan.found.append(("qt-shadow", node.name, inner.lineno, inner.attr,
                                               (f"'{inner.attr}' hides {node.name}'s own Qt method "
                                                f"{inner.attr}(): pick another name")))

        def walk(node, scan=scan):
            entered = isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
            if entered:
                scan.where.append(node.name)
            check(node)
            for child in ast.iter_child_nodes(node):
                walk(child)
            if entered:
                scan.where.pop()

        walk(scan.tree)
        out += [(c, scan.rel, where, line, name, msg) for c, where, line, name, msg in scan.found]
    return out


def scan_tests() -> list[tuple[str, str, str, int, str, str]]:
    """6. A test making a bare QCoreApplication/QGuiApplication aborts later widget tests in its CI batch."""
    out = []
    for path in _files(ROOT / "tests"):
        tree = ast.parse(path.read_text(encoding="utf-8"), str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                name = node.func.id if isinstance(node.func, ast.Name) else getattr(node.func, "attr", "")
                if name in ("QCoreApplication", "QGuiApplication"):
                    out.append(("bare-app", path.name, "*", node.lineno, name,
                                "make a QApplication: CI runs tests 20 files at a time in one process"))
    return out


def _allowed(check: str, file: str, where: str, name: str) -> bool:
    if check == "qt-shadow":
        return (file, where, name) in SHADOW_OK
    if check == "store-import":
        return (file, where, name) in STORE_IMPORT_OK
    if check == "process-events":
        return (file, "*") in PROCESS_EVENTS_OK or (file, where) in PROCESS_EVENTS_OK
    return False


def _report(found) -> str:
    return "\n".join(f"  {file}:{line} ({where}) [{check}] {msg}" for check, file, where, line, _, msg in found)


def test_no_new_trap_in_sprigcast():
    pytest.importorskip("PySide6.QtWidgets")
    new = [f for f in scan_src() if not _allowed(f[0], f[1], f[2], f[4])]
    assert not new, "Known traps in the code:\n" + _report(new)


def test_tests_make_a_qapplication():
    found = scan_tests()
    assert not found, "Tests that would break their CI batch:\n" + _report(found)


def test_the_older_cases_are_still_there():
    """When one of the listed older cases is tidied away, take it off its list, so the lists only shrink."""
    pytest.importorskip("PySide6.QtWidgets")
    found = {(f[1], f[2], f[4]) for f in scan_src() if f[0] in ("qt-shadow", "store-import")}
    stale = sorted((SHADOW_OK | STORE_IMPORT_OK) - found)
    assert not stale, f"These were tidied; take them off the list in tests/test_known_traps.py: {stale}"


def test_each_check_catches_its_trap(tmp_path, monkeypatch):
    pytest.importorskip("PySide6.QtWidgets")
    (tmp_path / "app").mkdir()
    (tmp_path / "store").mkdir()
    (tmp_path / "app" / "bad.py").write_text(
        "from PySide6.QtWidgets import QWidget\n"
        "from sprigcast.store import countdown\n"
        "def setup(profile, widget, app):\n"
        "    profile.windowTitle = 'Chrome'\n"
        "    if widget.isVisible:\n"
        "        app.processEvents()\n"
        "class Page(QWidget):\n"
        "    def __init__(self):\n"
        "        super().__init__()\n"
        "        self.size = 3\n"
        "    def paint(self, option, w):\n"
        "        option.rect = w.rect()\n"  # a QStyleOption field: fine
        "        if w.isVisible() and not w.hasFocus():\n"  # called: fine
        "            pass\n"
        "    def rows(self, tree):\n"
        "        return QTreeWidgetItemIterator(tree)\n", encoding="utf-8")
    (tmp_path / "store" / "one.py").write_text("import sprigcast.store.countdown\n", encoding="utf-8")
    monkeypatch.setattr(sys.modules[__name__], "SRC", tmp_path)
    monkeypatch.setattr(sys.modules[__name__], "STORE", {"countdown"})
    checks = sorted((f[0], f[1], f[3]) for f in scan_src())
    assert checks == [("item-iterator", "app/bad.py", 16), ("process-events", "app/bad.py", 6), ("qt-setter", "app/bad.py", 4),
                      ("qt-shadow", "app/bad.py", 10), ("qt-uncalled", "app/bad.py", 5),
                      ("store-import", "app/bad.py", 2), ("store-import", "store/one.py", 1)]


if __name__ == "__main__":
    found = scan_src() + scan_tests()
    print(_report(found) or "No traps found.")
    print(f"{len(found)} found, {sum(not _allowed(f[0], f[1], f[2], f[4]) for f in found)} not on a list")
