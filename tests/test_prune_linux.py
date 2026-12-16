"""packaging/prune_linux.py: the Linux download keeps only the Qt SprigCast uses, as Windows and Mac do."""
from __future__ import annotations

import importlib.util
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("prune_linux", ROOT / "packaging" / "prune_linux.py")
prune_linux = importlib.util.module_from_spec(spec)
sys.modules["prune_linux"] = prune_linux
spec.loader.exec_module(prune_linux)


def elf(needs: list[str] = (), pad: int = 64) -> bytes:
    """A small 64-bit ELF whose dynamic section names these libraries (DT_NEEDED), laid out as a linker would:
    one load segment over the whole file, at address 0x400000, with the string table inside it."""
    base = 0x400000
    strings = b"\0"
    offsets = []
    for name in needs:
        offsets.append(len(strings))
        strings += name.encode() + b"\0"
    header_size, ph_size = 64, 56
    phoff = header_size
    strtab_off = phoff + 2 * ph_size
    dyn_off = (strtab_off + len(strings) + 7) // 8 * 8
    dynamic = b"".join(struct.pack("<qQ", 1, o) for o in offsets)
    dynamic += struct.pack("<qQ", 5, base + strtab_off) + struct.pack("<qQ", 0, 0)
    total = dyn_off + len(dynamic) + pad
    head = b"\x7fELF" + bytes([2, 1, 1]) + b"\0" * 9
    head += struct.pack("<HHIQQQIHHHHHH", 3, 62, 1, 0, phoff, 0, 0, header_size, ph_size, 2, 64, 0, 0)
    load = struct.pack("<IIQQQQQQ", 1, 5, 0, base, base, total, total, 0x1000)
    dyn = struct.pack("<IIQQQQQQ", 2, 6, dyn_off, base + dyn_off, base + dyn_off, len(dynamic), len(dynamic), 8)
    body = head + load + dyn + strings
    body = body.ljust(dyn_off, b"\0") + dynamic
    return body + b"\0" * pad


def write(path: Path, data: bytes) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def test_needed_reads_the_libraries_an_elf_file_names(tmp_path):
    f = write(tmp_path / "QtGui.abi3.so", elf(["libQt6Gui.so.6", "libQt6Core.so.6", "libc.so.6"]))
    assert prune_linux.needed(f) == {"libQt6Gui.so.6", "libQt6Core.so.6", "libc.so.6"}
    assert prune_linux.needed(write(tmp_path / "notes.txt", b"not a library")) == set()


def test_only_the_qt_sprigcast_uses_stays(tmp_path):
    home = tmp_path / "python"
    pyside = home / "lib" / "python3.12" / "site-packages" / "PySide6"
    qt, lib = pyside / "Qt", pyside / "Qt" / "lib"
    # Modules SprigCast imports, and two it doesn't.
    write(pyside / "QtCore.abi3.so", elf(["libQt6Core.so.6"]))
    write(pyside / "QtGui.abi3.so", elf(["libQt6Gui.so.6"]))
    write(pyside / "Qt3DCore.abi3.so", elf(["libQt63DCore.so.6"]))
    write(pyside / "QtCharts.abi3.so", elf(["libQt6Charts.so.6"]))
    write(pyside / "QtCore.pyi", b"hints")
    write(lib / "libQt6Core.so.6", elf(["libicuuc.so.73"]))
    write(lib / "libQt6Gui.so.6", elf(["libQt6Core.so.6"]))
    write(lib / "libicuuc.so.73", elf())
    write(lib / "libQt63DCore.so.6", elf(["libQt6Core.so.6"], pad=4000))
    write(lib / "libQt6Charts.so.6", elf(["libQt6Gui.so.6"], pad=4000))
    write(lib / "libavcodec.so.63.1.101", elf(pad=4000))  # a copy nothing names
    write(lib / "libQt6XcbQpa.so.6", elf(["libxcb-cursor.so.0"]))
    write(lib / "libxcb-cursor.so.0", elf())  # bundled for the xcb plugin
    write(lib / "libQt6EglFSDeviceIntegration.so.6", elf(["libQt6Gui.so.6"], pad=4000))
    # Plugins: the xcb platform and its OpenGL glue stay, eglfs and the designer's go.
    write(qt / "plugins" / "platforms" / "libqxcb.so", elf(["libQt6XcbQpa.so.6"]))
    write(qt / "plugins" / "platforms" / "libqeglfs.so", elf(["libQt6EglFSDeviceIntegration.so.6"]))
    write(qt / "plugins" / "xcbglintegrations" / "libqxcb-glx-integration.so", elf(["libQt6XcbQpa.so.6"]))
    write(qt / "plugins" / "platforminputcontexts" / "libibusplatforminputcontextplugin.so", elf())
    write(qt / "plugins" / "designer" / "libqwebengineview.so", elf())
    # Qt's developer tools and Qt WebEngine's helper (web pages run on CEF: never kept).
    write(qt / "libexec" / "QtWebEngineProcess", elf(["libQt6Core.so.6"]))
    write(qt / "libexec" / "uic", elf())
    write(qt / "resources" / "qtwebengine_resources.pak", b"pak")
    write(qt / "resources" / "qtwebengine_devtools_resources.pak", b"pak")
    write(pyside / "include" / "pyside.h", b"header")

    assert prune_linux.main([str(home)]) == 0

    kept = {p.relative_to(pyside).as_posix() for p in pyside.rglob("*") if p.is_file()}
    assert {"QtCore.abi3.so", "QtGui.abi3.so", "Qt/lib/libQt6Core.so.6", "Qt/lib/libQt6Gui.so.6",
            "Qt/lib/libicuuc.so.73", "Qt/lib/libQt6XcbQpa.so.6", "Qt/lib/libxcb-cursor.so.0",
            "Qt/plugins/platforms/libqxcb.so", "Qt/plugins/xcbglintegrations/libqxcb-glx-integration.so",
            "Qt/plugins/platforminputcontexts/libibusplatforminputcontextplugin.so"} <= kept
    for gone in ("Qt3DCore.abi3.so", "QtCharts.abi3.so", "QtCore.pyi", "Qt/lib/libQt63DCore.so.6",
                 "Qt/lib/libQt6Charts.so.6", "Qt/lib/libavcodec.so.63.1.101",
                 "Qt/lib/libQt6EglFSDeviceIntegration.so.6", "Qt/plugins/platforms/libqeglfs.so",
                 "Qt/plugins/designer/libqwebengineview.so", "Qt/libexec/uic", "Qt/libexec/QtWebEngineProcess",
                 "Qt/resources/qtwebengine_resources.pak",
                 "Qt/resources/qtwebengine_devtools_resources.pak", "include/pyside.h"):
        assert gone not in kept, gone


def test_linux_keeps_the_same_qt_modules_as_windows_and_mac():
    import ast
    tree = ast.parse((ROOT / "packaging" / "prune.py").read_text(encoding="utf-8"))
    windows = next(ast.literal_eval(n.value) for n in tree.body
                   if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "QT_MODULES")
    assert prune_linux.QT_MODULES == windows


def _python_home(tmp_path: Path, python_needs: list[str]) -> Path:
    home = tmp_path / "python"
    lib = home / "lib" / "python3.12"
    write(home / "bin" / "python3.12", elf(python_needs))
    write(home / "bin" / "sprigcast", b"#!/bin/sh\n")
    write(home / "bin" / "pyside6-designer", b"#!/bin/sh\n")
    write(home / "bin" / "idle3.12", b"#!/bin/sh\n")
    write(home / "lib" / "libpython3.12.so.1.0", elf(["libc.so.6"]))
    write(lib / "lib2to3" / "main.py", b"")
    write(lib / "pydoc_data" / "topics.py", b"")
    write(lib / "config-3.12-x86_64-linux-gnu" / "Makefile", b"")
    write(lib / "lib-dynload" / "_testcapi.cpython-312-x86_64-linux-gnu.so", elf())
    write(lib / "lib-dynload" / "_ssl.cpython-312-x86_64-linux-gnu.so", elf())
    write(lib / "json" / "__init__.py", b"")
    site = lib / "site-packages"
    write(site / "PIL" / "_avif.cpython-312-x86_64-linux-gnu.so", elf(["libavif-1.so.16"]))
    write(site / "PIL" / "_imaging.cpython-312-x86_64-linux-gnu.so", elf())
    write(site / "pillow.libs" / "libavif-1.so.16", elf())
    write(site / "pillow.libs" / "libwebp-1.so.7", elf())
    return home


def test_python_keeps_what_runs_and_drops_developer_parts(tmp_path):
    home = _python_home(tmp_path, ["libc.so.6", "libm.so.6"])
    prune_linux.prune_python(home)
    lib = home / "lib" / "python3.12"
    site = lib / "site-packages"
    # Gone: developer parts, their programs, AVIF, and the libpython nothing loads.
    for gone in (lib / "lib2to3", lib / "pydoc_data", lib / "config-3.12-x86_64-linux-gnu",
                 lib / "lib-dynload" / "_testcapi.cpython-312-x86_64-linux-gnu.so",
                 home / "bin" / "pyside6-designer", home / "bin" / "idle3.12",
                 site / "PIL" / "_avif.cpython-312-x86_64-linux-gnu.so", site / "pillow.libs" / "libavif-1.so.16",
                 home / "lib" / "libpython3.12.so.1.0"):
        assert not gone.exists(), gone
    # Kept: Python itself, SprigCast's programs, the standard library and the rest of Pillow.
    for kept in (home / "bin" / "python3.12", home / "bin" / "sprigcast", lib / "json" / "__init__.py",
                 lib / "lib-dynload" / "_ssl.cpython-312-x86_64-linux-gnu.so",
                 site / "PIL" / "_imaging.cpython-312-x86_64-linux-gnu.so", site / "pillow.libs" / "libwebp-1.so.7"):
        assert kept.exists(), kept


def test_libpython_stays_when_something_loads_it(tmp_path):
    home = _python_home(tmp_path, ["libpython3.12.so.1.0", "libc.so.6"])
    prune_linux.prune_python(home)
    assert (home / "lib" / "libpython3.12.so.1.0").exists()


def test_with_sprigcastpages_in_the_build_qt_webengine_leaves(tmp_path):
    """User 2026-12-15: web pages on CEF, and Qt WebEngine out of the download so it doesn't grow."""
    home = tmp_path / "python"
    site = home / "lib" / "python3.12" / "site-packages"
    pyside = site / "PySide6"
    qt, lib = pyside / "Qt", pyside / "Qt" / "lib"
    write(site / "sprigcast" / "engine" / "pages" / "SprigCastPages", elf())
    write(pyside / "QtCore.abi3.so", elf(["libQt6Core.so.6"]))
    write(pyside / "QtWebEngineCore.abi3.so", elf(["libQt6WebEngineCore.so.6"]))
    write(pyside / "QtQuick.abi3.so", elf(["libQt6Quick.so.6"]))
    write(lib / "libQt6Core.so.6", elf())
    write(lib / "libQt6WebEngineCore.so.6", elf(["libQt6Core.so.6"], pad=4000))
    write(lib / "libQt6Quick.so.6", elf(["libQt6Core.so.6"], pad=4000))
    write(qt / "libexec" / "QtWebEngineProcess", elf(["libQt6WebEngineCore.so.6"]))
    write(qt / "resources" / "qtwebengine_resources.pak", b"pak")
    write(qt / "translations" / "qtwebengine_locales" / "en-US.pak", b"pak")
    write(qt / "qml" / "QtWebEngine" / "qmldir", b"module")

    assert prune_linux.main([str(home)]) == 0

    kept = {p.relative_to(pyside).as_posix() for p in pyside.rglob("*") if p.is_file()}
    assert {"QtCore.abi3.so", "Qt/lib/libQt6Core.so.6"} <= kept
    assert not any("WebEngine" in k or "Quick" in k or k.startswith(("Qt/qml", "Qt/resources")) for k in kept), kept
    assert (site / "sprigcast" / "engine" / "pages" / "SprigCastPages").is_file()
