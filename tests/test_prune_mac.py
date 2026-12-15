"""packaging/prune_mac.py: the Mac download keeps one architecture and only the Qt SprigCast uses."""
from __future__ import annotations

import importlib.util
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("prune_mac", ROOT / "packaging" / "prune_mac.py")
prune_mac = importlib.util.module_from_spec(spec)
sys.modules["prune_mac"] = prune_mac
spec.loader.exec_module(prune_mac)

INTEL, APPLE = prune_mac.CPU["x86_64"], prune_mac.CPU["arm64"]


def macho(cpu: int, loads: list[str] = (), pad: int = 64) -> bytes:
    """A small 64-bit Mach-O that loads these libraries (LC_LOAD_DYLIB), padded so copies differ in size."""
    commands = b""
    for name in loads:
        raw = name.encode() + b"\0"
        size = (24 + len(raw) + 7) // 8 * 8
        commands += struct.pack("<IIIIII", 0xC, size, 24, 0, 0, 0) + raw.ljust(size - 24, b"\0")
    header = struct.pack("<IiiIIIII", 0xFEEDFACF, cpu, 3, 6, len(loads), len(commands), 0, 0)
    return header + commands + b"\x90" * pad


def universal(*copies: tuple[int, bytes]) -> bytes:
    """A universal file holding these copies, each at a 4 KB boundary, as lipo writes them."""
    table, body, offset = b"", b"", 4096
    for cpu, data in copies:
        table += struct.pack(">iiIII", cpu, 3, offset, len(data), 12)
        chunk = data.ljust((len(data) + 4095) // 4096 * 4096, b"\0")
        body += chunk
        offset += len(chunk)
    head = struct.pack(">II", 0xCAFEBABE, len(copies)) + table
    return head.ljust(4096, b"\0") + body


def write(path: Path, data: bytes) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def framework(lib: Path, name: str, loads: list[str] = ()) -> Path:
    data = universal((INTEL, macho(INTEL, loads)), (APPLE, macho(APPLE, loads, pad=200)))
    write(lib / f"{name}.framework" / "Resources" / "Info.plist", b"<plist/>")
    return write(lib / f"{name}.framework" / "Versions" / "A" / name, data)


def rp(name: str) -> str:
    return f"@rpath/{name}.framework/Versions/A/{name}"


def test_a_universal_file_keeps_only_this_macs_copy(tmp_path):
    intel, apple = macho(INTEL, [rp("QtCore")]), macho(APPLE, [rp("QtCore")], pad=500)
    f = write(tmp_path / "QtGui", universal((INTEL, intel), (APPLE, apple)))
    f.chmod(0o755)
    assert prune_mac.thin(f, "x86_64") > 0
    assert f.read_bytes() == intel  # exactly the Intel copy, as lipo -thin x86_64 leaves it
    assert f.stat().st_mode & 0o777 == 0o755
    assert prune_mac.thin(f, "x86_64") == 0  # already thin: left alone


def test_files_that_only_look_universal_are_left_alone(tmp_path):
    java = write(tmp_path / "Thing.class", struct.pack(">II", 0xCAFEBABE, 52) + b"\0" * 100)  # a Java class file
    only_apple = write(tmp_path / "lib.so", universal((APPLE, macho(APPLE))))
    assert prune_mac.thin(java, "x86_64") == 0 and prune_mac.thin(only_apple, "x86_64") == 0
    assert java.read_bytes()[:4] == b"\xca\xfe\xba\xbe"


def test_only_the_qt_sprigcast_uses_stays(tmp_path):
    home = tmp_path / "python"
    site = home / "lib" / "python3.12" / "site-packages"
    pyside = site / "PySide6"
    lib = pyside / "Qt" / "lib"
    for name in ("QtCore", "QtDBus"):
        framework(lib, name)
    framework(lib, "QtGui", [rp("QtCore"), rp("QtDBus"), "/System/Library/Frameworks/AppKit.framework/AppKit"])
    framework(lib, "QtWidgets", [rp("QtGui"), rp("QtCore")])
    framework(lib, "Qt3DCore", [rp("QtGui")])
    framework(lib, "QtMultimedia", [rp("QtCore"), "@rpath/libavcodec.63.dylib"])
    framework(lib, "QtWebEngineCore", [rp("QtCore")])
    write(lib / "QtWebEngineCore.framework" / "Helpers" / "QtWebEngineProcess.app" / "Contents" / "MacOS"
          / "QtWebEngineProcess", macho(INTEL, [rp("QtWebEngineCore"), rp("QtWidgets")]))
    write(lib / "QtWebEngineCore.framework" / "Versions" / "A" / "Resources" / "qtwebengine_devtools_resources.pak", b"x")
    write(lib / "libavcodec.63.dylib", macho(INTEL))
    write(lib / "libavcodec.63.1.101.dylib", macho(INTEL))
    write(pyside / "QtWidgets.abi3.so", universal((INTEL, macho(INTEL, [rp("QtWidgets")])), (APPLE, macho(APPLE))))
    write(pyside / "QtWidgets.pyi", b"")
    write(pyside / "Qt3DCore.abi3.so", macho(INTEL, [rp("Qt3DCore")]))
    write(pyside / "QtMultimedia.abi3.so", macho(INTEL, [rp("QtMultimedia")]))
    write(pyside / "QtDBus.abi3.so", macho(INTEL, [rp("QtDBus")]))  # not imported, but its library stays
    write(pyside / "Qt" / "plugins" / "platforms" / "libqcocoa.dylib", macho(INTEL, [rp("QtGui")]))
    write(pyside / "Qt" / "plugins" / "imageformats" / "libqpdf.dylib", macho(INTEL))
    write(pyside / "Qt" / "plugins" / "sceneparsers" / "libgltf.dylib", macho(INTEL, [rp("Qt3DCore")]))
    write(pyside / "Qt" / "qml" / "QtQuick" / "Controls" / "qmldir", b"")
    write(pyside / "Qt" / "qml" / "QtQuick" / "qmldir", b"")
    write(pyside / "Qt" / "qml" / "Qt3D" / "qmldir", b"")
    write(pyside / "Designer.app" / "Contents" / "MacOS" / "Designer", macho(INTEL))
    write(pyside / "Qt" / "metatypes" / "a.json", b"{}")

    assert prune_mac.main([str(home), "x86_64"]) == 0

    kept = {p.name for p in lib.iterdir()}
    assert kept == {"QtCore.framework", "QtDBus.framework", "QtGui.framework", "QtWidgets.framework",
                    "QtWebEngineCore.framework"}
    assert (pyside / "QtWidgets.abi3.so").exists() and (pyside / "QtDBus.abi3.so").exists()
    assert not (pyside / "Qt3DCore.abi3.so").exists() and not (pyside / "QtMultimedia.abi3.so").exists()
    assert not (pyside / "QtWidgets.pyi").exists()
    assert (pyside / "Qt" / "plugins" / "platforms" / "libqcocoa.dylib").exists()
    assert not (pyside / "Qt" / "plugins" / "imageformats" / "libqpdf.dylib").exists()
    assert not (pyside / "Qt" / "plugins" / "sceneparsers").exists()
    assert (pyside / "Qt" / "qml" / "QtQuick" / "qmldir").exists()
    assert not (pyside / "Qt" / "qml" / "QtQuick" / "Controls").exists()
    assert not (pyside / "Qt" / "qml" / "Qt3D").exists()
    assert not (pyside / "Designer.app").exists() and not (pyside / "Qt" / "metatypes").exists()
    assert not list(lib.rglob("qtwebengine_devtools_resources.pak"))
    assert (lib / "QtWebEngineCore.framework" / "Resources" / "Info.plist").exists()  # layout untouched
    # Every Mach-O left is this Mac's only.
    for f in prune_mac.mach_files(home):
        assert prune_mac.fat_table(f.read_bytes()[:4096]) is None, f


def test_the_mac_keeps_the_same_qt_modules_as_windows():
    assert {"QtCore", "QtWidgets", "QtWebEngineWidgets", "QtWebEngineQuick", "QtSvg"} <= prune_mac.QT_MODULES | prune_mac.WEB_MODULES
    assert prune_mac.QML_KEEP["QtWebEngine"] is True


def test_the_mac_build_runs_it_before_signing():
    script = (ROOT / "packaging" / "build_unix.sh").read_text(encoding="utf-8")
    assert script.index("prune_mac.py") < script.index('"$here/macos_sign.sh" "$app"')


def _python_home(tmp_path: Path, python_loads: list[str]) -> Path:
    home = tmp_path / "python"
    lib = home / "lib" / "python3.12"
    write(home / "bin" / "python3.12", macho(APPLE, python_loads))
    write(home / "bin" / "sprigcast", b"#!/bin/sh\n")
    write(home / "bin" / "pyside6-designer", b"#!/bin/sh\n")
    write(home / "lib" / "libpython3.12.dylib", macho(APPLE, ["/usr/lib/libSystem.B.dylib"]))
    write(lib / "lib2to3" / "main.py", b"")
    write(lib / "json" / "__init__.py", b"")
    site = lib / "site-packages"
    write(site / "cv2" / "cv2.abi3.so", macho(APPLE))
    write(site / "cv2" / ".dylibs" / "libavcodec.62.dylib", macho(APPLE))
    write(site / "opencv_python-5.0.0.93.dist-info" / "METADATA", b"")
    write(site / "PIL" / "_avif.cpython-312-darwin.so", macho(APPLE))
    write(site / "PIL" / ".dylibs" / "libavif.16.4.2.dylib", macho(APPLE))
    write(site / "PIL" / "_imaging.cpython-312-darwin.so", macho(APPLE))
    write(site / "av" / "__init__.py", b"")
    return home


def test_python_drops_opencv_avif_developer_parts_and_unused_libpython(tmp_path):
    home = _python_home(tmp_path, ["/usr/lib/libSystem.B.dylib"])
    prune_mac.prune_python(home, "arm64")
    lib = home / "lib" / "python3.12"
    site = lib / "site-packages"
    for gone in (site / "cv2", site / "opencv_python-5.0.0.93.dist-info", site / "PIL" / "_avif.cpython-312-darwin.so",
                 site / "PIL" / ".dylibs" / "libavif.16.4.2.dylib", lib / "lib2to3",
                 home / "bin" / "pyside6-designer", home / "lib" / "libpython3.12.dylib"):
        assert not gone.exists(), gone
    for kept in (home / "bin" / "python3.12", home / "bin" / "sprigcast", lib / "json" / "__init__.py",
                 site / "PIL" / "_imaging.cpython-312-darwin.so", site / "av" / "__init__.py"):
        assert kept.exists(), kept


def test_libpython_stays_when_the_python_program_loads_it(tmp_path):
    home = _python_home(tmp_path, ["@executable_path/../lib/libpython3.12.dylib", "/usr/lib/libSystem.B.dylib"])
    prune_mac.prune_python(home, "arm64")
    assert (home / "lib" / "libpython3.12.dylib").exists()

