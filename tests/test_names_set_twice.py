"""A module-level name set twice: the second quietly replaces the first, and code written for the first breaks.

community.py had _WAITING twice (save_soon's files and the redemption queues: no save reached the disk after a
redemption queue was used, build 12) and _REDEEMED twice (a set and a deque). ruff's F811 doesn't see plain
assignments. A re-wrap that reads the name itself (x = f(x)) is fine.
"""

import ast
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src" / "sprigcast"

# Set again on purpose, each with its reason.
ALLOWED = {
    # theme.py: "these replace the flat ones defined above the helpers" (every go/on-air button and pill raised)
    ("app/theme.py", "ON_AIR_STYLE"), ("app/theme.py", "GO_LIVE_STYLE"), ("app/theme.py", "REMOVE_PILL"),
    ("app/theme.py", "SAVE_COLORS"), ("app/theme.py", "APPLY_COLORS"), ("app/theme.py", "RESET_COLORS"),
    ("app/theme.py", "CANCEL_COLORS"), ("app/theme.py", "SAP_COLORS"), ("app/theme.py", "INFO_COLORS"),
    ("app/theme.py", "TEST_COLORS"),
}


def _names(target) -> list[str]:
    if isinstance(target, ast.Name):
        return [target.id]
    if isinstance(target, (ast.Tuple, ast.List)):
        return [n for t in target.elts for n in _names(t)]
    return []


def _bound(node) -> tuple[list[str], ast.AST | None]:
    """The names a module-level statement binds, and the value they get (None for a def or class)."""
    if isinstance(node, ast.Assign):
        return [n for t in node.targets for n in _names(t)], node.value
    if isinstance(node, ast.AnnAssign) and node.value is not None:
        return _names(node.target), node.value
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        return [node.name], None
    return [], None


def _reads(value, name: str) -> bool:
    return value is not None and any(isinstance(n, ast.Name) and n.id == name for n in ast.walk(value))


def twice(text: str) -> list[tuple[str, int, int]]:
    seen: dict[str, int] = {}
    found = []
    for node in ast.parse(text).body:
        names, value = _bound(node)
        for name in names:
            if name in seen and name != "__all__" and not _reads(value, name):
                found.append((name, seen[name], node.lineno))
            seen.setdefault(name, node.lineno)
    return found


def test_the_check_finds_a_name_set_twice_and_lets_a_rewrap_be():
    assert twice("_WAITING = set()\nx = 1\n_WAITING = {}\n") == [("_WAITING", 1, 3)]
    assert twice("A, B = 1, 2\nB = 3\n") == [("B", 1, 2)]
    assert twice("def f(): pass\ndef f(): return 1\n") == [("f", 1, 2)]
    assert twice("PAGE = '<p>'\nPAGE = words(PAGE)\n") == []


def test_no_module_sets_a_name_twice():
    found = []
    for file in sorted(SRC.rglob("*.py")):
        where = file.relative_to(SRC).as_posix()
        for name, first, again in twice(file.read_text(encoding="utf-8")):
            if (where, name) not in ALLOWED:
                found.append(f"{where}:{again}: {name} was already set at line {first}")
    assert not found, "\n".join(found)
