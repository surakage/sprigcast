"""No code names its own variable `tr`: inside that function `tr("...")` then calls the variable instead of the
translator (a tester's build 27: the empty Browser page in the preview raised "QPointF is not callable")."""
import ast
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src" / "sprigcast"


def _names_bound(node: ast.AST):
    for child in ast.walk(node):
        if isinstance(child, ast.Name) and isinstance(child.ctx, ast.Store):
            yield child
        elif isinstance(child, ast.arg):
            yield child


def test_nothing_shadows_tr():
    found = []
    for path in SRC.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        if not any(isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "tr" for n in ast.walk(tree)):
            continue
        for fn in (n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda))):
            for name in _names_bound(fn):
                if getattr(name, "id", getattr(name, "arg", None)) == "tr":
                    found.append(f"{path.relative_to(SRC)}:{name.lineno}")
    assert not found, f"`tr` is used as a variable name here: {sorted(set(found))}"
