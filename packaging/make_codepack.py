"""Put SprigCast's compiled code in one file, so it opens faster on slow disks (src/sprigcast/codepack.py says why).

Usage: <the built python> make_codepack.py     (after compileall, with the build's own Python)

Takes every module of SprigCast, and every other Python module its start loads, in the order the start loads them.
The compiled files that are in the pack are deleted: the download would carry the same code twice.
"""
from __future__ import annotations

import importlib.util
import json
import marshal
import os
import subprocess
import sys
from pathlib import Path

LAST = (["store"], ["lang"])  # folders with nothing the start needs first
PROBE = """
import json, sys
import sprigcast.app.main, sprigcast.app.main_window
import av, keyring  # loaded as the window is made
keyring.get_keyring()
found = [(n, m.__spec__.origin) for n, m in list(sys.modules.items()) if getattr(m, "__spec__", None)]
print("PROBE" + json.dumps([(n, o) for n, o in found if isinstance(o, str) and o.endswith(".py")]))
"""


def started_with() -> list[tuple[str, str]]:
    """(module, file) of each Python module that importing the app and its window loads, in order."""
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "SPRIGCAST_LOOSE_CODE": "1"}
    out = subprocess.run([sys.executable, "-c", PROBE], env=env, capture_output=True, text=True, timeout=300)
    line = next((x for x in out.stdout.splitlines() if x.startswith("PROBE")), None)
    if line is None:
        raise SystemExit(f"the app's modules couldn't be imported:\n{out.stdout}\n{out.stderr}")
    return [tuple(x) for x in json.loads(line[len("PROBE"):])]


def own_modules(package: Path) -> list[tuple[str, str]]:
    """Every module of SprigCast itself, the folders in LAST at the end."""
    out = []
    for path in sorted(package.rglob("*.py")):
        parts = list(path.relative_to(package.parent).with_suffix("").parts)
        if parts[-1] == "__init__":
            parts.pop()
        if all(p.isidentifier() for p in parts):
            out.append((".".join(parts), str(path)))
    return sorted(out, key=lambda x: x[0].split(".")[1:2] in LAST)


def make(package: Path, first: list[tuple[str, str]], delete: bool = True) -> tuple[Path, int]:
    """Writes package/code.pack. Returns it and how many modules it holds."""
    from sprigcast import codepack, plugin_store

    base = package.parent.resolve()
    inside = {str(package / "__init__.py"), str(package / "codepack.py")}  # imported before the pack is open
    modules, blobs, compiled, at = {}, [], [], 0
    for name, file in [*first, *own_modules(package)]:
        path = Path(file).resolve()
        if name in modules or name == "__main__" or str(path) in inside or not path.is_file():
            continue
        cached = Path(importlib.util.cache_from_source(str(path)))
        if not cached.is_file():
            continue  # didn't compile: imported the usual way
        data = cached.read_bytes()
        if data[:4] != importlib.util.MAGIC_NUMBER:
            continue
        code = data[16:]
        marshal.loads(code)  # it reads back
        modules[name] = (at, len(code), path.name == "__init__.py", os.path.relpath(path, base).replace(os.sep, "/"))
        blobs.append(code)
        compiled.append(cached)
        at += len(code)
    headers, actions = {}, {}
    for path in sorted((package / "store").glob("*.py")):
        head = plugin_store.read_header(path)
        if head is not None:
            headers[path.name] = head
            actions[path.name] = plugin_store.actions_in(path.read_text(encoding="utf-8"))
    index = marshal.dumps({"modules": modules, "headers": headers, "actions": actions})
    pack = package / codepack.NAME
    with open(pack, "wb") as out:
        out.write(codepack.MAGIC + importlib.util.MAGIC_NUMBER + len(index).to_bytes(4, "little") + index)
        for blob in blobs:
            out.write(blob)
    codepack.Pack(str(pack), str(base))._file.close()  # it opens
    if delete:
        for path in compiled:
            path.unlink(missing_ok=True)
    return pack, len(modules)


def main() -> None:
    import sprigcast

    package = Path(sprigcast.__file__).resolve().parent
    pack, count = make(package, started_with())
    print(f"{count} modules in {pack.name} ({pack.stat().st_size / 2**20:.1f} MB)")


if __name__ == "__main__":
    main()
