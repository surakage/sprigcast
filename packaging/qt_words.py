"""Print the Qt translation files the Windows build keeps (prune.py QT_WORDS), for build_unix.sh.

Read from prune.py's source, not imported, so it runs with any Python and nothing else in prune.py runs.
"""
import ast
from pathlib import Path

tree = ast.parse((Path(__file__).resolve().parent / "prune.py").read_text(encoding="utf-8"))
words = next(ast.literal_eval(node.value) for node in tree.body
             if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "QT_WORDS")
print(" ".join(sorted(words)))
