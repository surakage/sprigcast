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
    "_say": ((0,), ()), "_saved_note": ((0,), ()), "ask_text": ((1, 2), ()), "ask_code": ((1, 2), ()), "_label": ((0,), ()),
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


# Names too common to follow: a helper called this that translates its text doesn't make every call by that name do.
_COMMON = {"setText", "setToolTip", "show", "add", "resolve", "build", "select", "text", "title", "entry", "button",
           "card", "fill", "group", "device", "link", "put", "said", "tick", "tool", "pill", "heading", "section",
           "__new__", "_elide_init"}


def _translators(trees: list[ast.AST]) -> dict[str, tuple[set[int], set[str]]]:
    """Helpers that hand a parameter of theirs to tr()/tt() (CardDialog's title, _hint's text): name -> (positions,
    keywords). A class goes by its name, its __init__'s parameters counted without self."""
    out: dict[str, tuple[set[int], set[str]]] = {}

    def scan(name: str, func: ast.FunctionDef, skip: int) -> None:
        params = [a.arg for a in func.args.args]
        for node in ast.walk(func):
            if isinstance(node, ast.Call) and _name(node.func) in ("tr", "tt") and node.args \
                    and isinstance(node.args[0], ast.Name) and node.args[0].id in params:
                at = params.index(node.args[0].id) - skip
                if at >= 0:
                    spots = out.setdefault(name, (set(), set()))
                    spots[0].add(at)
                    spots[1].add(node.args[0].id)

    for tree in trees:
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef):
                for item in node.body:
                    if isinstance(item, ast.FunctionDef) and item.name == "__init__":
                        scan(node.name, item, 1)
            elif isinstance(node, ast.FunctionDef) and node.name != "__init__" and node.name not in _COMMON:
                params = [a.arg for a in node.args.args]
                scan(node.name, node, 1 if params[:1] in (["self"], ["cls"]) else 0)
    return out


def strings(root: Path = PACKAGE) -> list[str]:
    """Every text written in a tr("...") or tt("...") call, or handed to a helper that translates it
    (CardDialog("App Split"), _hint("..."))."""
    found: set[str] = set()
    trees = []
    for path in sorted(root.rglob("*.py")):
        try:
            trees.append(ast.parse(path.read_text(encoding="utf-8")))
        except (SyntaxError, UnicodeDecodeError):
            continue
    helpers = _translators(trees)
    spots, words = helpers.get("_saved_note", (set(), set()))  # it hands these on as **more, to SavedNote.say
    helpers["_saved_note"] = (set(spots) | {0}, set(words) | {"detail", "link"})
    spots, words = helpers.get("confirm", (set(), set()))  # its two buttons' words (message._two_ways)
    helpers["confirm"] = (set(spots) | {3, 4}, set(words) | {"go", "stay"})

    def text(node: ast.expr | None, helper: bool = False) -> None:
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and re.search(r"[A-Za-z]{2}", node.value) \
                and not (helper and _NOT_TEXT.match(node.value)):  # a helper may also take an icon's or a key's name
            found.add(node.value)
        elif isinstance(node, ast.IfExp):  # tt("Delete Alert" if mine else "Delete Version")
            text(node.body, helper)
            text(node.orelse, helper)
        elif isinstance(node, ast.BoolOp):  # tr(note or "Nothing Yet")
            for value in node.values:
                text(value, helper)
        elif isinstance(node, ast.Name):  # for row, words in (("command", "Already used."), ...): tr(words)
            for value in named.pop(node.id, ()):  # taken out: a name can be set from itself
                text(value, helper)

    named: dict[str, list[ast.expr]] = {}  # in the function being read: each name's written-out words
    supers: dict[int, str] = {}  # super().__init__(...) in a class: its first base's helper (CardDialog's title)
    for tree in trees:
        for cls in ast.walk(tree):
            if isinstance(cls, ast.ClassDef) and cls.bases:
                base = _name(cls.bases[0])
                for node in ast.walk(cls):
                    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) \
                            and node.func.attr == "__init__" and isinstance(node.func.value, ast.Call) \
                            and _name(node.func.value.func) == "super":
                        supers[id(node)] = base
    for node, words_of in _calls(trees):
        named = dict(words_of)
        name = supers.get(id(node)) or _name(node.func)
        if name in ("tr", "tt", "machine_words"):  # (its words go on to tr/tt, or are shown)
            if node.args:
                text(node.args[0])
        elif name in helpers:
            spots, words = helpers[name]
            for at in spots:
                if at < len(node.args):
                    text(node.args[at], True)
            for kw in node.keywords:
                if kw.arg in words:
                    text(kw.value, True)
    return sorted(found)


def _calls(trees):
    """Each call in the package, with the words its function gives each name (_names)."""
    for tree in trees:
        todo: list[tuple[ast.AST, dict[str, list[ast.expr]]]] = [(tree, {})]
        while todo:
            node, names = todo.pop()
            if isinstance(node, ast.Call):
                yield node, names
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                names = {**names, **_names(node)}
            todo.extend((child, names) for child in ast.iter_child_nodes(node))


def _names(function: ast.AST) -> dict[str, list[ast.expr]]:
    """{name: what it's set to} in a function, for a plain text, a choice of two, or a loop over a written-out table."""
    plain = (ast.Constant, ast.IfExp)
    out: dict[str, list[ast.expr]] = {}
    for node in ast.walk(function):
        if isinstance(node, ast.Assign) and isinstance(node.value, plain):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    out.setdefault(target.id, []).append(node.value)
        elif isinstance(node, (ast.For, ast.comprehension)) and isinstance(node.iter, (ast.Tuple, ast.List)):
            for row in node.iter.elts:
                if isinstance(node.target, ast.Name) and isinstance(row, plain):
                    out.setdefault(node.target.id, []).append(row)
                elif isinstance(node.target, ast.Tuple) and isinstance(row, (ast.Tuple, ast.List)):
                    for target, value in zip(node.target.elts, row.elts):
                        if isinstance(target, ast.Name) and isinstance(value, plain):
                            out.setdefault(target.id, []).append(value)
    return out


def _texts(value) -> list[str]:
    """Every text in a plugin's table (a title, a tuple of titles, (tab, (titles...)) nested)."""
    if isinstance(value, str):
        return [value]
    if isinstance(value, (tuple, list)):
        return [t for v in value for t in _texts(v)]
    return []


def _step_words(cls) -> set[str]:
    """The words on a plugin's settings steps and their cards (app/step_cards.py says how each one is written)."""
    def spec(name: str) -> dict:
        return dict(getattr(cls, name, None) or {})

    def noted(value) -> list[str]:  # an icon, (icon, second line) or (icon, (key, count, "{n} Puzzles", "1 Puzzle"))
        note = value[1] if isinstance(value, (tuple, list)) and len(value) > 1 else None
        return [note] if isinstance(note, str) else [w for w in tuple(note or ())[2:] if isinstance(w, str)]

    found = {step[0] for step in tuple(getattr(cls, "steps", None) or ())}
    found.update(spec("step_bars").values(), spec("step_tabs").values())
    for card in spec("switch_cards").values():
        found.update(noted(card))
    for picks in spec("pick_cards").values():
        for card in dict(picks).values():
            found.update(noted(card))
    for name, note, *_rest in spec("setups").get("cards", ()):
        found.update((name, note))
    for name, words, *_rest in spec("opens").values():
        found.update((name, words))
    for cards in spec("page_cards").values():
        for name, _icon, _keys, blank in cards:
            found.update((name, blank))
    for grid in spec("tile_grid").values():
        found.update(words for _kind, words in grid.get("kinds", ()))
        found.update(dict(grid.get("short") or {}).values())
        found.update((grid.get("edit"), grid.get("reset")))
    found.update(word for _key, word in spec("number_pairs").values())
    return {w for w in found if isinstance(w, str)}


def _statuses() -> set[str]:
    """What the plugins say about themselves on the inspector (`self.status = "waiting for chat"`): names.status_words
    looks it up. One with a number or a name in it is a template there (names.STATUS_LINES)."""
    found: set[str] = set()

    def fixed(value) -> None:
        if isinstance(value, ast.Constant) and isinstance(value.value, str):
            found.add(value.value)
        elif isinstance(value, ast.IfExp):
            fixed(value.body)
            fixed(value.orelse)

    for path in sorted([*(PACKAGE / "store").glob("*.py"), *(PACKAGE / "sources").glob("*.py")]):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Assign) and any(isinstance(t, ast.Attribute) and t.attr == "status"
                                                    and _name(t.value) == "self" for t in node.targets):
                fixed(node.value)
    from sprigcast.app import browser_helper
    from sprigcast.sources import browser

    found.update((browser.NOT_A_LINK, browser_helper.HELPER_DOWN))
    # (a source that works, or that only waits, says so by its tag: names.short_status)
    by_tag = ("capturing", "starting", "paused", "waiting for target")
    return {s for s in found if s not in ("ok", "idle") and not s.startswith(by_tag)}


# Shown as they are in every language: app names, and what a box's example types.
_AS_IS = {"OBS Studio", "Meld", "Streamlabs", "Accept: application/json", '{"user": "{user}"}'}
# The tables an app window reads its labels from (a label is looked up later, so no tr("...") names it).
_TABLES = {"LABELS", "UNITS", "STEP_NAMES", "DONE_SHOWN", "LIST_WORDS", "EMOTE_GAMES", "PAGES", "STEPS",
           "READ_WORDS", "LATENCY_NAMES", "FROM", "TO", "WORDS"}


def window_words(root: Path = PACKAGE / "app") -> set[str]:
    """The words the app's own windows hand on in a table: a built-in Settings pop-up (keys_popup, and the filters'
    class in mod_filter_settings), a Run Now card and its pop-up, a raised button, a label table. strings() can't
    follow those."""
    found: set[str] = set()

    def words(node: ast.AST | None, small: bool = False) -> None:  # small: a unit, so lower case counts too
        if isinstance(node, ast.Constant):
            word = node.value
            if isinstance(word, str) and re.search(r"[a-z]{2}", word) and (small or word[0].isupper() or word[0] in "{1"):
                found.add(word)
        elif isinstance(node, ast.Dict):  # its keys are settings' names
            for value in node.values:
                words(value, small)
        elif isinstance(node, (ast.Tuple, ast.List, ast.IfExp, ast.BoolOp, ast.DictComp, ast.ListComp, ast.Starred)):
            for part in ast.iter_child_nodes(node):
                words(part, small)

    for path in sorted(root.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign) and any(
                    isinstance(t, ast.Name) and (t.id in _TABLES or (t.id.endswith("_ROWS") and t.id != "VOICE_ROWS"))
                    for t in node.targets):  # (VOICE_ROWS: the AI's example chat lines)
                words(node.value, any(getattr(t, "id", "") == "UNITS" for t in node.targets))
            elif isinstance(node, ast.Call):
                name = _name(node.func)
                if name in ("button", "RunCard", "section", "card", "part"):
                    words(node.args[0] if node.args else None)
                elif name == "StartPopup":
                    for arg in node.args[1:3]:
                        words(arg)
                elif name == "_name_list":
                    words(node.args[1] if len(node.args) > 1 else None)
                elif name in ("panel", "row") and isinstance(node.func, ast.Attribute) and node.args:
                    words(node.args[0])
        for function in ast.walk(tree):
            if not isinstance(function, ast.FunctionDef):
                continue
            popups = [n for n in ast.walk(function) if isinstance(n, ast.Call) and _name(n.func) == "keys_popup"]
            built = any(isinstance(n, ast.Constant) and n.value == "panel_titles" for n in ast.walk(function))
            if not popups and not built:
                continue
            for call in popups:
                for arg in call.args[1:2] + call.args[4:6]:
                    words(arg)
                for kw in call.keywords:
                    if kw.arg in ("panel_titles", "choices", "remove_words", "extra"):
                        words(kw.value)
            for node in ast.walk(function):
                if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id in ("steps", "labels", "attrs")
                                                        for t in node.targets):
                    words(node.value)
                elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "append" \
                        and _held(node.func.value) == "steps":
                    words(node.args[0])
    return found - _AS_IS


def plugin_strings() -> list[str]:
    """The words a plugin's pop-up and store card show that no tr("...") call writes out: its card and tab titles,
    field names (made from its settings' keys), labels, units, drop-down choices, buttons and Looks, and its store
    card's name, about and works-with line. The pop-up (app/settings_dialog.py) hands each of them to tr()/tt().
    Needs SprigCast's packages (it loads every plugin): without them it lists none and says so."""
    import importlib
    import os
    import pkgutil

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    try:
        import sprigcast.sources
        import sprigcast.store
        from sprigcast import plugin_store
        from sprigcast.app import names, source_preview
        from sprigcast.app import settings_dialog as sd
        from sprigcast.core import source as source_mod
    except Exception as exc:  # noqa: BLE001
        print(f"(plugin words left out: {type(exc).__name__}: {exc})", file=sys.stderr)
        return []
    for pkg in (sprigcast.sources, sprigcast.store):
        for mod in pkgutil.iter_modules(pkg.__path__):
            try:
                importlib.import_module(f"{pkg.__name__}.{mod.name}")
            except Exception as exc:  # noqa: BLE001
                print(f"(plugin {mod.name} left out: {type(exc).__name__})", file=sys.stderr)
    found: set[str] = set(sd.LABELS.values()) | set(sd.TIPS.values()) | _statuses()
    found.update(names.STATUS_LINES)
    found.update(word for pair in names.THINGS.values() for word in pair)
    kinds = list(source_mod._REGISTRY.values())
    for name, mod in list(sys.modules.items()):  # a store plugin that isn't a source kind (Critter Faces) has a pop-up too
        if name.startswith("sprigcast.store."):
            kinds += [c for c in vars(mod).values() if isinstance(c, type) and c.__module__ == name
                      and getattr(c, "kind", None) and isinstance(getattr(c, "defaults", None), dict)
                      and c not in kinds]
    for cls in kinds:
        for table in dict(getattr(cls, "tables", None) or {}).values():  # a table's column heads
            found.update(col[0] for col in table if isinstance(col, (tuple, list)) and col and isinstance(col[0], str))
        for spec in dict(getattr(cls, "word_tiles", None) or {}).values():
            found.update(spec.get("columns") or ())
        found.update(_texts(getattr(cls, "label", None)))
        found.update(_step_words(cls))
        found.update(label for _sim, label, _place in source_preview.simulations_of(
            cls, dict(getattr(cls, "defaults", None) or {})))  # its right-click Preview menu
        cards = tuple(getattr(cls, "cards", None) or ())
        found.update(title for title, _keys in cards if isinstance(title, str))
        found.update(_texts(getattr(cls, "tabs", None) or ()))
        for name, short in dict(getattr(cls, "tab_names", None) or {}).items():
            found.update((name, short))
        found.update(_texts(list(dict(getattr(cls, "card_switches", None) or {}))))
        for v in (getattr(cls, "labels", None), getattr(cls, "placeholders", None), getattr(cls, "units", None),
                  getattr(cls, "hints", None)):
            found.update(t for t in dict(v or {}).values() if isinstance(t, str))
        for buttons in dict(getattr(cls, "card_buttons", None) or {}).values():
            found.update(text for text, _job in buttons if isinstance(text, str))
        for row in dict(getattr(cls, "ranges", None) or {}).values():  # a slider's unit beside its box: tr(suffix.strip())
            unit = tuple(row)[3] if len(tuple(row)) > 3 else ""
            if isinstance(unit, str) and unit.strip() and any(ch.isalpha() for ch in unit):
                found.add(unit.strip())
        for row in dict(getattr(cls, "note_buttons", None) or {}).values():  # a hint's own small button: (text, tip, ...)
            found.update(t for t in tuple(row)[:2] if isinstance(t, str))
        found.update(n for n in dict(getattr(cls, "looks", None) or {}) if isinstance(n, str))
        for options in dict(getattr(cls, "choices", None) or {}).values():
            if callable(options):
                continue
            for option in options or ():
                label = option[1] if isinstance(option, (tuple, list)) and len(option) > 1 else option
                if isinstance(label, str):
                    found.add(label)
        own = dict(getattr(cls, "labels", None) or {})  # a plugin's own name for a field wins over the key's
        tile = getattr(cls, "tile_key", None)
        never = set(getattr(cls, "unshown", None) or ()) | set(dict(getattr(cls, "card_switches", None) or {}).values()) | ({tile, *(getattr(cls, "tile_hides", None) or ())} if tile else set())
        for key in dict(getattr(cls, "defaults", None) or {}):
            if key in own or key in never:  # named by the plugin, or saved but never a row: the key's name never shows
                continue
            name, unit = sd._unit_split(sd._label(key))
            found.update((name, unit))
            if key.endswith("color"):
                colour = sd._label(key)
                found.add(colour[:-6] if colour.lower().endswith(" color") and len(colour) > 6 else colour)
    try:  # Tools > Voices: each built-in voice's name, group and one-line blurb
        from sprigcast.core import voices
        found.update(voices.GROUPS)
        for voice in voices.BUILT_IN:
            found.update((voice.name, voice.group, voice.blurb))
    except Exception as exc:  # noqa: BLE001
        print(f"(voices left out: {type(exc).__name__})", file=sys.stderr)
    try:  # Tools > Twitch Extension: what the extension shows for each plugin (extension_window.PARTS, tr()'d there)
        from sprigcast.app import extension_window

        found.update(what for what, _where in extension_window.PARTS.values())
    except Exception as exc:  # noqa: BLE001
        print(f"(extension parts left out: {type(exc).__name__})", file=sys.stderr)
    try:  # Alerts' own page: the tabs and names it keeps in tuples
        from sprigcast.app import alerts_page

        found.update(words for _id, words in (*alerts_page.TABS, alerts_page.HOW))
        found.update((alerts_page.MINE_STEP, *alerts_page.WHO_NAMES.values(), *alerts_page.UNITS.values(),
                      *(unit for unit in alerts_page.CHEER_UNITS.values() if unit.isalpha())))
        from sprigcast.core import alert_versions as av  # (each version's tile, and what Plays When offers)

        found.update((*av.EVERYDAY.values(), *av.EVERYDAY_AT.values(), av.everyday_name("", ""),
                      *av.RULE_NAMES.values(), *(name for _id, name in av.TIERS),
                      "Same||small message", "Own||small message"))
    except Exception as exc:  # noqa: BLE001
        print(f"(Alerts' page left out: {type(exc).__name__})", file=sys.stderr)
    try:  # the status word's why: matched and said in your language by health_cause.said()
        from sprigcast.app import health_cause

        found.update(health_cause.CAUSES)
    except Exception as exc:  # noqa: BLE001
        print(f"(status causes left out: {type(exc).__name__})", file=sys.stderr)
    try:  # a game's right-click entries: ACTIONS {id: (hotkey words, fn, menu label)}, tt()'d by the item menu
        import importlib
        import pkgutil

        from sprigcast import store

        for info in pkgutil.iter_modules(store.__path__):
            actions = getattr(importlib.import_module(f"sprigcast.store.{info.name}"), "ACTIONS", None)
            if isinstance(actions, dict):
                found.update(row[2] for row in actions.values()
                             if isinstance(row, tuple) and len(row) >= 3 and isinstance(row[2], str))
    except Exception as exc:  # noqa: BLE001
        print(f"(plugin menu entries left out: {type(exc).__name__})", file=sys.stderr)
    for plugin in plugin_store.catalog():
        found.update((plugin.name, plugin.about, plugin.adds, plugin.works_with))
        found.update(plugin.new.split(plugin_store.BEFORE))  # the details page's What's New, and an Update Ready card
        for label, words in getattr(plugin, "requirements", ()) or ():  # the details page's Needs rows
            found.add(label)
            found.update(w for w in str(words).split("\n") if label != "Plugin Uses")
    # Plugin Uses rows are tr() templates (plugin_store.cost_rows); where they were measured, by _where
    found.update(("About {mb} MB of memory (measured {where}); processor not measured yet",
                  "About {mb} MB of memory; processor not measured yet",
                  "{weight}: about {mb} MB of memory and {cpu}% of one core (measured {where})",
                  "{weight}: about {mb} MB of memory and {cpu}% of one core", "Light", "Medium", "Heavy",
                  "Not measured yet", "in a test machine, {date}", "on a PC, {date}"))
    return sorted(t for t in found if t and re.search(r"[A-Za-z]{2}", t))


def missing(code: str) -> list[str]:
    path = LANG_DIR / f"{code}.json"
    have = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    return [s for s in sorted(set(strings()) | set(plugin_strings()) | window_words()) if not have.get(s)]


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
