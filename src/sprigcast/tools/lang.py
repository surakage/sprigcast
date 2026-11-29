"""The translations' tool (core/lang.py).

    python -m sprigcast.tools.lang strings            every tr("...") text in SprigCast, one per line (JSON)
    python -m sprigcast.tools.lang missing es         the ones data/lang/es.json has no translation for
    python -m sprigcast.tools.lang wrap FILE...        put tr() around the text a file hands Qt's widgets
    python -m sprigcast.tools.lang wrap --values FILE... and around labels it hands them from a table or a name

wrap is for moving code over: it finds text written straight into a widget (QLabel("..."), setText("..."),
setToolTip(f"... {name} ..."), msgbox titles and messages...) and wraps it, turning an f-string into a tr() with
names ({name}). It never touches a string that isn't written out in the call, so a person's own names stay as
they are. Look over its changes: it can't know text that is only English by accident (a key, an id).
"""

from __future__ import annotations

import ast
import json
import re
import sys
from pathlib import Path

PACKAGE = Path(__file__).resolve().parent.parent
LANG_DIR = PACKAGE / "data" / "lang"

# Calls whose text arguments are shown: method or class name -> the positions of shown text, and shown keywords.
SHOWN: dict[str, tuple[tuple[int, ...], tuple[str, ...]]] = {
    "setText": ((0,), ()), "setToolTip": ((0,), ()), "setPlaceholderText": ((0,), ()),
    "setWindowTitle": ((0,), ()), "setTitle": ((0,), ()), "setStatusTip": ((0,), ()), "showMessage": ((0,), ()),
    "addAction": ((0, 1), ()), "addMenu": ((0, 1), ()), "addSection": ((0, 1), ()), "addTab": ((1, 2), ()),
    "insertTab": ((2, 3), ()), "setTabText": ((1,), ()), "setTabToolTip": ((1,), ()), "setItemText": ((1,), ()),
    "addRow": ((0,), ()), "setAccessibleName": ((0,), ()), "setWhatsThis": ((0,), ()),
    "QLabel": ((0,), ("text",)), "QPushButton": ((0, 1), ("text",)), "QCheckBox": ((0,), ("text",)),
    "QRadioButton": ((0,), ("text",)), "QGroupBox": ((0,), ("title",)), "QAction": ((0, 1), ("text",)),
    "QToolButton": ((), ()), "FitButton": ((0,), ()), "QListWidgetItem": ((0, 1), ()),
    "information": ((1, 2), ()), "warning": ((1, 2), ()), "critical": ((1, 2), ()), "question": ((1, 2), ()),
    "addItem": ((0, 1), ()), "drawText": ((1, 2), ()), "setSpecialValueText": ((0,), ()),
    "getOpenFileName": ((1, 3), ()), "getSaveFileName": ((1, 3), ()), "getExistingDirectory": ((1,), ()),
    # SprigCast's own helpers that take text to show
    "_row": ((0, 1), ()), "section": ((0,), ()), "_section": ((0, 1), ()), "Stop": ((0, 1, 2), ()),
    "add_buttons": ((0, 1, 2, 3), ()), "add_button": ((0,), ()), "_hint": ((0,), ()), "field_label": ((0,), ()),
    "_say": ((0,), ()), "_saved_note": ((0,), ()), "ask_text": ((1, 2), ()), "_label": ((0,), ()),
    "_pill": ((0,), ()), "heading": ((0,), ()), "_heading": ((0,), ()), "add_tab": ((1,), ()),
    "MessageCard": ((0, 1), ()), "PopUp": ((0,), ()), "CardDialog": ((0,), ()), "_with_button": ((1,), ()),
    "_field": ((0,), ()), "_name": ((0,), ()), "_card": ((0,), ()), "_link": ((0,), ()), "_menu": ((0,), ()),
    "EmptyState": ((0, 1), ("action",)), "pick_color": ((2,), ()), "_ask_name": ((0,), ()),
    "card_section": ((0,), ()), "show_status": ((0,), ()), "cross_button": ((0,), ()), "_note": ((0, 1), ()),
    "Finding": ((1, 2), ()), "Command": ((0, 1), ()), "Badged": ((0,), ()), "_label_row": ((1,), ()),
    "Switch": ((0,), ("text",)), "Check": ((1, 2), ()),
}
# Not shown text that a shown-text call can still take (an object name, a key), left alone by its look.
_NOT_TEXT = re.compile(r"^[a-z]+[A-Z][A-Za-z0-9]*$|^[a-z0-9_.:/\-]+$|^#[0-9a-fA-F]{3,8}$|^\s*$")


def _name(func: ast.expr) -> str:
    if isinstance(func, ast.Attribute):
        return func.attr
    if isinstance(func, ast.Name):
        return func.id
    return ""


def _template(node: ast.JoinedStr, source: str) -> tuple[str, list[tuple[str, str]]] | None:
    """An f-string as ("text with {names}", [(name, python expression)])."""
    text, values, used = [], [], set()
    for part in node.values:
        if isinstance(part, ast.Constant):
            text.append(str(part.value).replace("{", "{{").replace("}", "}}"))
            continue
        if not isinstance(part, ast.FormattedValue):
            return None
        expr = ast.get_source_segment(source, part.value)
        if expr is None:
            return None
        base = part.value.attr if isinstance(part.value, ast.Attribute) else \
            part.value.id if isinstance(part.value, ast.Name) else "value"
        base = base.strip("_") or "value"
        name, n = base, 2
        while name in used:
            name, n = f"{base}{n}", n + 1
        used.add(name)
        if part.conversion == ord("r"):
            expr = f"repr({expr})"
        elif part.conversion == ord("s"):
            expr = f"str({expr})"
        if part.format_spec is not None:
            spec = "".join(str(p.value) for p in part.format_spec.values if isinstance(p, ast.Constant))
            if len(spec) != len(part.format_spec.values) and any(
                    not isinstance(p, ast.Constant) for p in part.format_spec.values):
                return None
            expr = f"format({expr}, {spec!r})"
        text.append("{" + name + "}")
        values.append((name, expr))
    return "".join(text), values


# Values that hold a person's own words (a bloom's name, a path, a chat line): shown as they are.
_THEIRS = re.compile(r"(^|_)(names?|paths?|urls?|users?|username|login|channels?|keys?|files?|folders?|"
                     r"content|body|message|msg|exc|error|err|account|device_name|title_text|typed|query)$")
_EDITOR = re.compile(r"edit|line|field|input|box|search|query|entry|password|key", re.I)


def _held(node: ast.expr) -> str:
    """The last name in a value (title in self.title, LABELS in LABELS[kind]), "" for anything else."""
    while isinstance(node, ast.Subscript):
        node = node.value
    if isinstance(node, ast.Attribute):
        return node.attr
    if isinstance(node, ast.Name):
        return node.id
    return ""


def _wrapped_value(node: ast.expr, source: str) -> str | None:
    """tr() around a value shown as it stands (a label kept in a table), when it isn't a person's own words."""
    if isinstance(node, ast.IfExp):
        body, orelse = _wrapped(node.body, source, True), _wrapped(node.orelse, source, True)
        if body is None and orelse is None:
            return None
        test = ast.get_source_segment(source, node.test)
        return (f"({body or ast.get_source_segment(source, node.body)} if {test} "
                f"else {orelse or ast.get_source_segment(source, node.orelse)})")
    if isinstance(node, (ast.Name, ast.Attribute, ast.Subscript)):
        held = _held(node)
        if not held or _THEIRS.search(held.lower()) or held in ("tr", "self"):
            return None
        return f"tr({ast.get_source_segment(source, node)})"
    return None


def _wrapped(node: ast.expr, source: str, values: bool = False) -> str | None:
    if values and not isinstance(node, (ast.Constant, ast.JoinedStr)):
        return _wrapped_value(node, source)
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        if _NOT_TEXT.match(node.value) or not re.search(r"[A-Za-z]", node.value):
            return None
        return f"tr({ast.get_source_segment(source, node)})"
    if isinstance(node, ast.JoinedStr):
        made = _template(node, source)
        if made is None or not re.search(r"[A-Za-z]{2}", re.sub(r"<[^>]*>|&\w+;|\{\w*\}", "", made[0])):
            return None
        text, values = made
        args = "".join(f", {name}={expr}" for name, expr in values)
        return f"tr({json.dumps(text, ensure_ascii=False)}{args})"
    return None


def wrap_source(source: str, values: bool = False) -> tuple[str, int]:
    """source with tr() around shown text (values: and around labels kept in names); and how many were wrapped."""
    tree = ast.parse(source)
    edits: list[tuple[int, int, str]] = []  # (start offset, end offset, new text)
    starts = [0]
    for line in source.splitlines(keepends=True):
        starts.append(starts[-1] + len(line))

    def offset(lineno: int, col: int) -> int:
        return starts[lineno - 1] + len(source.splitlines(keepends=True)[lineno - 1].encode()[:col].decode())

    for call in ast.walk(tree):
        if not isinstance(call, ast.Call):
            continue
        name = _name(call.func)
        if name not in SHOWN:
            continue
        if isinstance(call.func, ast.Attribute) and isinstance(call.func.value, ast.Name) and \
                call.func.value.id in ("log", "logging", "logger", "_log", "warnings"):
            continue  # the log is in English
        positions, keywords = SHOWN[name]
        targets = [call.args[i] for i in positions if i < len(call.args)]
        targets += [k.value for k in call.keywords if k.arg in keywords]
        editor = name == "setText" and isinstance(call.func, ast.Attribute) and \
            bool(_EDITOR.search(_held(call.func.value) or ""))
        for node in targets:
            new = _wrapped(node, source, values and not editor)
            if new is not None:
                edits.append((offset(node.lineno, node.col_offset), offset(node.end_lineno, node.end_col_offset), new))
    if not edits:
        return source, 0
    out, kept_from = source, len(source) + 1
    for start, end, new in sorted(edits, reverse=True):
        if end > kept_from:
            continue  # inside text already wrapped
        out = out[:start] + new + out[end:]
        kept_from = start
    return _with_import(out), len(edits)


def _with_import(source: str) -> str:
    if re.search(r"^from sprigcast\.core\.lang import .*\btr\b", source, re.M):
        return source
    lines = source.splitlines(keepends=True)
    tree = ast.parse(source)
    last = 0
    for node in tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            last = node.end_lineno
        elif not (isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant)):
            break
    lines.insert(last, "from sprigcast.core.lang import tr\n")
    return "".join(lines)


def strings(root: Path = PACKAGE) -> list[str]:
    """Every text written in a tr("...") call."""
    found: set[str] = set()
    for path in sorted(root.rglob("*.py")):
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except (SyntaxError, UnicodeDecodeError):
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and _name(node.func) == "tr" and node.args and \
                    isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
                found.add(node.args[0].value)
    return sorted(found)


def missing(code: str) -> list[str]:
    path = LANG_DIR / f"{code}.json"
    have = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    return [s for s in strings() if not have.get(s)]


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if not args:
        print(__doc__)
        return 2
    what, rest = args[0], args[1:]
    if what == "strings":
        for s in strings():
            print(json.dumps(s, ensure_ascii=False))
    elif what == "missing" and rest:
        for s in missing(rest[0]):
            print(json.dumps(s, ensure_ascii=False))
    elif what == "wrap":
        total, values = 0, "--values" in rest
        for name in [r for r in rest if r != "--values"]:
            path = Path(name)
            new, n = wrap_source(path.read_text(encoding="utf-8"), values)
            if n:
                path.write_text(new, encoding="utf-8")
            total += n
            print(f"{path}: {n}")
        print(f"{total} wrapped")
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
