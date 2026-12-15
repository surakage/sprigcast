"""Leave out what SprigCast never loads on a Mac, so the download is smaller (the Mac's prune.py).

Usage: prune_mac.py <python home> <arch>   (arch: x86_64 or arm64, the Mac the download is for)

PySide6's Mac wheels are "universal": every Qt library holds an Intel copy and an Apple-chip copy, and
Qt WebEngine alone is over 500 MB that way. A Mac download is built for one kind of Mac (an Intel build and an
Apple-chip build), so each library keeps only the copy for that Mac (what Apple's lipo -thin does). The other
copy never runs there. The app does exactly what it did; it is half the size.

Then, as prune.py does for Windows: only the Qt modules SprigCast imports stay, with every Qt library those
need (followed through each library's load commands), the Qt plugins a widgets app with web pages uses, and
Qt WebEngine's helper and resources. Qt's other modules go (3D, Charts, Designer, Multimedia and its FFmpeg,
PDF...), as do Qt's developer apps and files, and type hints. The lists are prune.py's, so Windows and Mac
always keep the same Qt.

The frameworks' folders are left as the wheels lay them out (their Resources twice: 15 MB once pruned), since
that is the layout Apple has signed and notarized since the first Mac build.

Prints the size before and after. Needs nothing but Python (the build runs it with the bundled one).
"""
from __future__ import annotations

import ast
import os
import shutil
import struct
import sys
from pathlib import Path


def windows_list(name: str):
    """One of prune.py's lists, read from its source (not imported: prune.py needs pefile), as qt_words.py does."""
    tree = ast.parse((Path(__file__).resolve().parent / "prune.py").read_text(encoding="utf-8"))
    return next(ast.literal_eval(node.value) for node in tree.body
                if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == name)


QT_MODULES: set[str] = windows_list("QT_MODULES")
WEB_MODULES: set[str] = windows_list("WEB_MODULES")  # Qt WebEngine's: only while pages still run on it
QML_KEEP: dict[str, bool] = windows_list("QML_KEEP")
QT_PLUGINS: set[str] = windows_list("QT_PLUGINS")

# The CPU type in a universal file's table for each Mac (mach/machine.h).
CPU = {"x86_64": 0x01000007, "arm64": 0x0100000C}
FAT_MAGIC, FAT_MAGIC_64 = 0xCAFEBABE, 0xCAFEBABF
THIN_MAGIC = {0xFEEDFACE, 0xFEEDFACF, 0xCEFAEDFE, 0xCFFAEDFE}
# Load commands that name another library: LC_LOAD_DYLIB, LC_LOAD_WEAK_DYLIB, LC_REEXPORT_DYLIB,
# LC_LAZY_LOAD_DYLIB, LC_LOAD_UPWARD_DYLIB.
LOADS = {0xC, 0x80000018, 0x8000001F, 0x20, 0x80000023}
# Plugins inside the kept folders that pull in modules SprigCast doesn't use (PDF pictures).
PLUGIN_SKIP = {"libqpdf.dylib"}
# Qt's developer apps and files.
DEV_APPS = ("Assistant.app", "Designer.app", "Linguist.app")
DEV_FOLDERS = ("include", "typesystems", "glue", "doc", "examples", "scripts", "Qt/metatypes", "Qt/libexec")


def size(path: Path) -> int:
    return sum(f.lstat().st_size for f in path.rglob("*") if f.is_file() and not f.is_symlink())


def remove(path: Path) -> None:
    if path.is_symlink() or path.is_file():
        path.unlink()
    elif path.is_dir():
        shutil.rmtree(path, ignore_errors=True)


def fat_table(head: bytes) -> list[tuple[int, int, int]] | None:
    """A universal file's (cpu type, offset, size) for each copy inside, or None for any other file. A Java
    class file shares 0xCAFEBABE; a universal file holds a handful of copies, a class file's next field is big."""
    if len(head) < 8:
        return None
    magic, count = struct.unpack(">II", head[:8])
    if magic not in (FAT_MAGIC, FAT_MAGIC_64) or not 0 < count < 30:
        return None
    entry = 20 if magic == FAT_MAGIC else 32
    if len(head) < 8 + count * entry:
        return None
    table = []
    for i in range(count):
        at = 8 + i * entry
        if magic == FAT_MAGIC:
            cpu, _sub, offset, length, _align = struct.unpack(">iiIII", head[at:at + 20])
        else:
            cpu, _sub, offset, length, _align, _ = struct.unpack(">iiQQII", head[at:at + 32])
        table.append((cpu, offset, length))
    return table


def thin(path: Path, arch: str) -> int:
    """Keep only this Mac's copy of a universal file. Returns the bytes saved (0 if it wasn't universal or
    had no copy for this Mac, which is then left as it was)."""
    with open(path, "rb") as f:
        head = f.read(4096)
        table = fat_table(head)
        if not table:
            return 0
        mine = [t for t in table if t[0] == CPU[arch]]
        if not mine:
            return 0
        _cpu, offset, length = mine[0]
        f.seek(offset)
        body = f.read(length)
    if len(body) != length or struct.unpack("<I", body[:4])[0] not in THIN_MAGIC:
        return 0
    before = path.stat().st_size
    mode = path.stat().st_mode
    temp = path.with_name(path.name + ".thin")
    temp.write_bytes(body)
    os.chmod(temp, mode)
    os.replace(temp, path)
    return before - length


def macho_body(path: Path, arch: str) -> bytes | None:
    """The Mach-O this Mac runs from a file (its own copy of a universal file), or None if it isn't one."""
    try:
        data = path.read_bytes()
    except OSError:
        return None
    table = fat_table(data[:4096])
    if table:
        mine = [t for t in table if t[0] == CPU[arch]] or table
        _cpu, offset, length = mine[0]
        data = data[offset:offset + length]
    if len(data) < 32 or struct.unpack("<I", data[:4])[0] not in (0xFEEDFACE, 0xFEEDFACF):
        return None
    return data


def loads(path: Path, arch: str) -> set[str]:
    """The libraries a Mach-O file loads, as written in it (@rpath/QtCore.framework/Versions/A/QtCore)."""
    data = macho_body(path, arch)
    if data is None:
        return set()
    magic, _cpu, _sub, _kind, ncmds = struct.unpack("<IiiII", data[:20])
    at = 32 if magic == 0xFEEDFACF else 28
    names = set()
    for _ in range(ncmds):
        if at + 8 > len(data):
            break
        cmd, length = struct.unpack("<II", data[at:at + 8])
        if length < 8:
            break
        if cmd in LOADS:
            name_at = struct.unpack("<I", data[at + 8:at + 12])[0]
            names.add(data[at + name_at:at + length].split(b"\0")[0].decode(errors="replace"))
        at += length
    return names


def library_key(name: str) -> str | None:
    """What a load command names, as Qt/lib holds it: "QtCore.framework" or "libavcodec.63.dylib".
    System libraries (/System/..., /usr/lib/...) are None."""
    if name.startswith("/"):
        return None
    for part in name.split("/"):
        if part.endswith(".framework"):
            return part
    return name.rsplit("/", 1)[-1]


def framework_binary(framework: Path) -> Path | None:
    stem = framework.name[:-len(".framework")]
    for candidate in (framework / "Versions" / "A" / stem, framework / stem):
        if candidate.is_file():
            return candidate
    return None


def mach_files(folder: Path) -> list[Path]:
    found = []
    for f in folder.rglob("*"):
        if f.is_file() and not f.is_symlink():
            with open(f, "rb") as h:
                head = h.read(4096)
            if len(head) >= 4 and (struct.unpack("<I", head[:4])[0] in THIN_MAGIC or fat_table(head)):
                found.append(f)
    return found


def pages_on_cef(site: Path) -> bool:
    return (site / "sprigcast" / "engine" / "pages" / "SprigCastPages.app").is_dir()


def prune_pyside(pyside: Path, arch: str, web: bool = True) -> None:
    """web: Qt WebEngine (and Qt Quick) stay, for a build whose web pages still run on it (no SprigCastPages)."""
    modules = QT_MODULES | WEB_MODULES if web else QT_MODULES
    qml_keep = QML_KEEP if web else {}
    qt = pyside / "Qt"
    lib = qt / "lib"

    for f in pyside.rglob("*.pyi"):  # type hints, for editors only
        remove(f)
    for name in DEV_APPS + DEV_FOLDERS:
        remove(pyside / name)

    # Plugins: the folders a widgets app with web pages loads (prune.QT_PLUGINS), plus "permissions" (camera
    # and microphone access on a Mac, where Qt has it).
    plugins = qt / "plugins"
    for folder in plugins.iterdir() if plugins.is_dir() else []:
        if folder.name not in QT_PLUGINS | {"permissions"}:
            remove(folder)
    for name in PLUGIN_SKIP:
        for f in plugins.rglob(name):
            remove(f)

    # QML modules: only the page's.
    qml = qt / "qml"
    for folder in qml.iterdir() if qml.is_dir() else []:
        if folder.is_dir() and folder.name not in qml_keep:
            remove(folder)
        elif folder.is_dir() and not qml_keep[folder.name]:
            for inner in folder.iterdir():
                if inner.is_dir():
                    remove(inner)

    # Every library reachable from what's kept.
    have: dict[str, Path] = {}
    for f in lib.iterdir() if lib.is_dir() else []:
        if f.name.endswith(".framework"):
            binary = framework_binary(f)
            if binary:
                have[f.name] = binary
        elif f.name.endswith(".dylib"):
            have[f.name] = f
    roots = [pyside / f"{m}.abi3.so" for m in modules]
    roots += list(pyside.glob("libpyside6*.dylib"))
    roots += [f for f in (qml.rglob("*.dylib") if qml.is_dir() else [])]
    roots += [f for f in (plugins.rglob("*.dylib") if plugins.is_dir() else [])]
    webengine = lib / "QtWebEngineCore.framework"
    roots += [f for f in mach_files(webengine) if "Helpers" in f.parts] if webengine.is_dir() and web else []
    needed: set[str] = set()
    todo = [r for r in roots if r.exists()]
    while todo:
        for name in loads(todo.pop(), arch):
            key = library_key(name)
            if key in have and key not in needed:
                needed.add(key)
                todo.append(have[key])
    for key in have:
        if key not in needed:
            # (a dylib nothing loads by its name, as libavcodec.63.1.101.dylib beside the libavcodec.63.dylib
            # Qt Multimedia loads, goes too: wheels can't hold the link between the two)
            remove(lib / key)
    # Python modules: the ones SprigCast imports, plus each one whose Qt library stays (a kept module can
    # import it, as QtWebEngineWidgets does QtPrintSupport).
    for f in pyside.glob("Qt*.abi3.so"):
        module = f.name.split(".")[0]
        if module not in modules and f"{module}.framework" not in needed:
            remove(f)

    # Chromium's developer tools (the inspector): SprigCast never opens them or turns on remote debugging.
    for f in webengine.rglob("qtwebengine_devtools_resources.pak") if webengine.is_dir() else []:
        remove(f)
    for f in webengine.rglob("*.debug.pak") if webengine.is_dir() else []:
        remove(f)


# Parts of Python only developers use, as prune.py leaves out on Windows: the 2to3 converter, help()'s topic texts,
# venv, Tk and IDLE, turtle's demos, Python's own C-API test modules and the files for building C extensions.
PYTHON_DEV = ("lib/python3.12/lib2to3", "lib/python3.12/pydoc_data", "lib/python3.12/venv", "lib/python3.12/tkinter",
              "lib/python3.12/idlelib", "lib/python3.12/turtledemo", "lib/python3.12/ensurepip", "lib/python3.12/test",
              "include", "lib/pkgconfig")
# Programs in bin/ for those parts and for Qt's developer tools (all removed); python3.12 and sprigcast's own stay.
BIN_KEEP = ("python", "sprigcast")


def prune_python(home: Path, arch: str) -> None:
    """Python's developer-only parts, Pillow's AVIF support, OpenCV, and libpython when the python program doesn't
    load it."""
    for rel in PYTHON_DEV:
        remove(home / rel)
    lib = home / "lib" / "python3.12"
    for f in lib.glob("config-3.12*"):
        remove(f)
    for f in (lib / "lib-dynload").glob("*"):
        if f.name.startswith(("_test", "_tkinter", "xxlimited", "_xxtestfuzz", "xxsubtype", "_ctypes_test")):
            remove(f)
    for f in (home / "bin").iterdir() if (home / "bin").is_dir() else []:
        if not f.name.startswith(BIN_KEEP):
            remove(f)
    site = lib / "site-packages"
    # Pillow's AVIF pictures (3 MB): SprigCast's pickers never offer .avif, and Pillow carries on without it.
    for f in list((site / "PIL").glob("_avif*")) + list((site / "PIL" / ".dylibs").glob("libavif*")):
        remove(f)
    # OpenCV (119 MB): Mac cameras open through FFmpeg's AVFoundation, never OpenCV (sources/camera.py). pyproject.toml
    # no longer asks for it on a Mac; this catches a build machine that still has it installed.
    for f in [site / "cv2", *site.glob("opencv_python*")]:
        remove(f)
    # The python program has Python built in (python-build-standalone): the 18 MB libpython beside it is only for
    # programs that embed Python, and nothing in the app does. Checked, not assumed: it stays if anything loads it.
    shared = sorted((home / "lib").glob("libpython3*.dylib"))
    if shared:
        names = {f.name for f in shared}
        users = [f for f in mach_files(home) if f.name not in names
                 and any(n.rsplit("/", 1)[-1] in names for n in loads(f, arch))]
        if users:
            print(f"libpython stays: {users[0]} loads it")
        else:
            for f in shared:
                remove(f)


def main(argv: list[str]) -> int:
    if len(argv) != 2 or argv[1] not in CPU:
        print(__doc__.splitlines()[2], file=sys.stderr)
        return 2
    home, arch = Path(argv[0]), argv[1]
    site = home / "lib" / "python3.12" / "site-packages"
    before = size(home)

    if (site / "PySide6").is_dir():
        web = not pages_on_cef(site)
        print("Web pages run on CEF (SprigCastPages): Qt WebEngine left out" if not web else
              "Web pages run on Qt WebEngine: it stays")
        prune_pyside(site / "PySide6", arch, web=web)
    prune_python(home, arch)
    for f in (site / "shiboken6").glob("*.pyi"):
        remove(f)
    for package in site.iterdir():
        if package.is_dir() and not package.name.lower().startswith("sprigcast"):
            for f in package.rglob("*.pyi"):
                remove(f)

    thinned = saved = 0
    for f in mach_files(home):
        got = thin(f, arch)
        if got:
            thinned += 1
            saved += got
    print(f"Kept only the {arch} copy in {thinned} universal files: {saved / 2**20:.0f} MB less")

    after = size(home)
    print(f"Pruned the bundled Python: {before / 2**20:.0f} MB -> {after / 2**20:.0f} MB")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
