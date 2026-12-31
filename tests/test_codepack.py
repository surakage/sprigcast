"""An installed SprigCast reads its compiled code from one file: a tester's slow disk took 90 s to open it from about
500 small ones (build 5, 2026-12-27). From source nothing changes."""

import importlib
import importlib.util
import py_compile
import sys
import threading
from pathlib import Path

import pytest

from sprigcast import codepack

ROOT = Path(__file__).resolve().parent.parent


def _maker():
    spec = importlib.util.spec_from_file_location("make_codepack", ROOT / "packaging" / "make_codepack.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def packed(tmp_path, monkeypatch):
    """A small package, compiled and packed as a build does it, read through its pack."""
    pkg = tmp_path / "packed_pkg"
    files = {"__init__.py": "", "codepack.py": "", "part/__init__.py": "HERE = __path__[0]\n",
             "part/one.py": "from . import two\nNAME = __name__\ndef boom():\n    raise ValueError(two.X)\n",
             "part/two.py": "X = 7\n", "store/toy.py": 'PLUGIN = {"id": "toy", "name": "Toy", "version": 3}\nregister_action("toy.spin", {}, "", None)\n',
             "store/other.py": "Y = 1\n"}
    for rel, text in files.items():
        path = pkg / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        py_compile.compile(str(path), invalidation_mode=py_compile.PycInvalidationMode.UNCHECKED_HASH)
    _maker().make(pkg, [("packed_pkg.part.two", str(pkg / "part" / "two.py"))])
    pack = codepack.Pack(str(pkg / codepack.NAME), str(tmp_path))
    monkeypatch.setattr(sys, "meta_path", [pack, *sys.meta_path])
    monkeypatch.syspath_prepend(str(tmp_path))
    yield pkg, pack
    pack._file.close()
    for name in [n for n in sys.modules if n.startswith("packed_pkg")]:
        del sys.modules[name]


def test_modules_come_from_the_pack_and_look_as_ever(packed):
    pkg, _pack = packed
    one = importlib.import_module("packed_pkg.part.one")
    assert isinstance(one.__spec__.loader, codepack.PackedLoader)
    assert Path(one.__file__) == pkg / "part" / "one.py"
    assert Path(sys.modules["packed_pkg.part"].HERE) == pkg / "part"
    assert "def boom" in one.__spec__.loader.get_source("packed_pkg.part.one")
    with pytest.raises(ValueError) as told:
        one.boom()
    assert Path(told.traceback[-1].path) == pkg / "part" / "one.py"  # error reports name the module's own file


def test_the_starts_modules_are_first_and_their_loose_files_gone(packed):
    pkg, pack = packed
    assert next(iter(pack.modules)) == "packed_pkg.part.two"
    assert list(pack.modules)[-1].startswith("packed_pkg.store.")
    left = {p.name.split(".")[0] for p in pkg.rglob("*.pyc")}
    assert left == {"__init__", "codepack"}  # the package's own two, imported before the pack is open
    assert not (pkg / "part" / "__pycache__" / "two.cpython-312.pyc").exists()


def test_store_plugins_are_listed_without_opening_them(packed):
    _pkg, pack = packed
    assert pack.headers == {"toy.py": {"id": "toy", "name": "Toy", "version": 3}}
    assert pack.actions == {"toy.py": ["toy.spin"]}  # made at build: an app's first request reads no plugin file


def test_store_actions_come_from_the_pack(monkeypatch):
    from pathlib import Path as P

    from sprigcast import plugin_store
    from sprigcast.control import native

    class Fake:
        headers = {"roll.py": {"id": "roll", "name": "Barrel Roll"}}
        actions = {"roll.py": ["roll.spin"]}

    monkeypatch.setattr(codepack, "current", lambda: Fake)
    monkeypatch.setattr(plugin_store, "_shipped", None)
    monkeypatch.setattr(native, "_STORE_ACTIONS", None)
    real = P.read_text

    def read(path, *a, **k):
        assert path.suffix != ".py", f"read a plugin file: {path.name}"
        return real(path, *a, **k)

    monkeypatch.setattr(P, "read_text", read)
    assert native._store_action_plugins() == {"roll.spin": "Barrel Roll"}


def test_the_store_list_uses_the_pack(monkeypatch):
    from sprigcast import plugin_store

    class Fake:
        headers = {"b.py": {"id": "b", "name": "B"}, "a.py": {"id": "a", "name": "A"}, "_no.py": {"id": "n"}}

    monkeypatch.setattr(codepack, "current", lambda: Fake)
    monkeypatch.setattr(plugin_store, "read_header", lambda path: pytest.fail("opened a file"))
    found = plugin_store._headers_in(plugin_store.STORE_DIR)
    assert [(p.name, h["id"]) for p, h in found] == [("a.py", "a"), ("b.py", "b")]
    found[0][1]["name"] = "changed"
    assert Fake.headers["a.py"]["name"] == "A"


def test_many_threads_read_it_at_once(packed):
    _pkg, pack = packed
    wrong = []

    def look():
        for _ in range(200):
            for name in pack.modules:
                if pack.code(name, "x.py").co_filename != "x.py":
                    wrong.append(name)

    threads = [threading.Thread(target=look) for _ in range(4)]
    [t.start() for t in threads]
    [t.join(30) for t in threads]
    assert not wrong


def test_a_damaged_module_comes_from_its_source(packed, monkeypatch):
    _pkg, pack = packed
    monkeypatch.setattr(pack, "code", lambda *a: (_ for _ in ()).throw(EOFError()))
    assert importlib.import_module("packed_pkg.part.two").X == 7


def test_no_pack_another_pythons_or_the_off_switch_changes_nothing(tmp_path, monkeypatch):
    before = list(sys.meta_path)
    monkeypatch.delenv("SPRIGCAST_LOOSE_CODE", raising=False)
    assert codepack.use(str(tmp_path)) is None
    (tmp_path / codepack.NAME).write_bytes(codepack.MAGIC + b"\0\0\0\0" + b"\0" * 40)
    assert codepack.use(str(tmp_path)) is None
    (tmp_path / codepack.NAME).write_bytes(codepack.MAGIC + importlib.util.MAGIC_NUMBER + b"\x08\0\0\0" + b"\xff" * 8)
    assert codepack.use(str(tmp_path)) is None
    monkeypatch.setenv("SPRIGCAST_LOOSE_CODE", "1")
    assert codepack.use(str(tmp_path)) is None
    assert sys.meta_path == before


def test_from_source_there_is_no_pack():
    assert codepack.current() is None
