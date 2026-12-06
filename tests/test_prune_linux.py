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
    # Qt's developer tools beside the WebEngine helper.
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
            "Qt/plugins/platforminputcontexts/libibusplatforminputcontextplugin.so",
            "Qt/libexec/QtWebEngineProcess", "Qt/resources/qtwebengine_resources.pak"} <= kept
    for gone in ("Qt3DCore.abi3.so", "QtCharts.abi3.so", "QtCore.pyi", "Qt/lib/libQt63DCore.so.6",
                 "Qt/lib/libQt6Charts.so.6", "Qt/lib/libavcodec.so.63.1.101",
                 "Qt/lib/libQt6EglFSDeviceIntegration.so.6", "Qt/plugins/platforms/libqeglfs.so",
                 "Qt/plugins/designer/libqwebengineview.so", "Qt/libexec/uic",
                 "Qt/resources/qtwebengine_devtools_resources.pak", "include/pyside.h"):
        assert gone not in kept, gone


def test_linux_keeps_the_same_qt_modules_as_windows_and_mac():
    import ast
    tree = ast.parse((ROOT / "packaging" / "prune.py").read_text(encoding="utf-8"))
    windows = next(ast.literal_eval(n.value) for n in tree.body
                   if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "QT_MODULES")
    assert prune_linux.QT_MODULES == windows
