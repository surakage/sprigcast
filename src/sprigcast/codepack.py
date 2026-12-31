"""SprigCast's compiled code read from one file (code.pack) instead of about 500 small ones at each start.

A tester's PC with a slow disk took 90 s from a double-click to the window (build 5, 2026-12-27), and reading SprigCast's
code files took it about 54 ms each (537 files in 29 s, build 21): each is looked up, opened and checked by the virus
scanner on its own. The builds put the compiled code in one file, in the order the start uses it
(packaging/make_codepack.py), and this hands it to Python's import. Everything else about a module is as before:
__file__, its folder's pictures, its source for error reports.

From source, or without the file, nothing changes. SPRIGCAST_LOOSE_CODE=1 leaves the pack out: Python then
compiles the modules as it needs them, so that start is slower.

The file: MAGIC, Python's own number for its compiled code, the index's length, the index (marshal: "modules" is
name -> (offset, length, package?, path from the folder that holds sprigcast), "headers" is a store plugin's file
name -> its PLUGIN lines, "actions" is a store plugin's file name -> the Control API actions it registers), then
each module's code (marshal), one after another.
"""

from __future__ import annotations

import marshal
import os
import sys
from _imp import _fix_co_filename
from _thread import allocate_lock
from importlib.machinery import ModuleSpec, SourceFileLoader
from importlib.util import MAGIC_NUMBER

NAME = "code.pack"
MAGIC = b"SPRIGPK1"
AT_ONCE = 1 << 20  # read this much at a time: the next modules the start wants are right behind


class Pack:
    """An open code.pack. Raises OSError or ValueError when it can't be used (damaged, or for another Python)."""

    def __init__(self, path: str, base: str):
        self.path, self.base = path, base
        self._file = open(path, "rb", buffering=AT_ONCE)  # noqa: SIM115 (open as long as SprigCast runs)
        try:
            head = self._file.read(len(MAGIC) + len(MAGIC_NUMBER) + 4)
            if head[:-4] != MAGIC + MAGIC_NUMBER:
                raise ValueError("made for another Python")
            size = int.from_bytes(head[-4:], "little")
            try:
                index = marshal.loads(self._file.read(size))
            except (EOFError, TypeError) as exc:
                raise ValueError("its list can't be read") from exc
        except BaseException:
            self._file.close()
            raise
        self._start = len(head) + size
        self.modules: dict[str, tuple[int, int, bool, str]] = index["modules"]
        self.headers: dict[str, dict] = index["headers"]
        self.actions: dict[str, list[str]] | None = index.get("actions")  # None in a pack made before build 15
        self._lock = allocate_lock()

    def file_of(self, name: str) -> str:
        """Where a module of the pack has its source."""
        return os.path.normpath(os.path.join(self.base, self.modules[name][3]))

    def code(self, name: str, path: str):
        """The module's compiled code, with `path` as its file in error reports."""
        offset, size, _package, _where = self.modules[name]
        with self._lock:  # modules are imported on several threads
            self._file.seek(self._start + offset)
            data = self._file.read(size)
        if len(data) != size:
            raise EOFError(f"{self.path} ends early")
        code = marshal.loads(data)
        _fix_co_filename(code, path)
        return code

    def find_spec(self, name: str, path=None, target=None) -> ModuleSpec | None:
        """Python's import asks this first (sys.meta_path)."""
        entry = self.modules.get(name)
        if entry is None:
            return None
        file = self.file_of(name)
        spec = ModuleSpec(name, PackedLoader(name, file, self), origin=file, is_package=entry[2])
        spec.has_location = True
        if entry[2]:
            spec.submodule_search_locations = [os.path.dirname(file)]
        return spec


class PackedLoader(SourceFileLoader):
    """A module's own file, as ever, but its compiled code comes from the pack."""

    def __init__(self, name: str, path: str, pack: Pack):
        super().__init__(name, path)
        self._pack = pack

    def get_code(self, fullname: str):
        try:
            return self._pack.code(fullname, self.path)
        except (OSError, EOFError, ValueError, TypeError):  # a damaged file: from the source, as without the pack
            return super().get_code(fullname)


def use(folder: str | None = None) -> Pack | None:
    """Imports read code.pack from here on, when this SprigCast has one. Once, as sprigcast is imported."""
    if os.environ.get("SPRIGCAST_LOOSE_CODE") == "1":
        return None
    here = folder or os.path.dirname(os.path.abspath(__file__))
    try:
        pack = Pack(os.path.join(here, NAME), os.path.dirname(here))
    except (OSError, ValueError, KeyError):
        return None
    sys.meta_path.insert(0, pack)
    return pack


def current() -> Pack | None:
    """The pack this SprigCast reads its code from (None from source)."""
    return next((f for f in sys.meta_path if isinstance(f, Pack)), None)


use()
