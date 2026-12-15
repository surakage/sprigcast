"""Leave out what SprigCast never loads on Linux, so the download is smaller (the Linux prune.py).

Usage: prune_linux.py <python home>

The Linux download used to keep all of PySide6: every Qt module (3D, Charts, Designer, Multimedia and its
FFmpeg, PDF, Quick 3D, Bluetooth...), 600 MB unpacked, while Windows and Mac kept only what SprigCast uses.
This does what prune.py does on Windows and prune_mac.py on a Mac, with the same lists, so the three always keep
the same Qt: the Qt modules SprigCast imports stay, with every Qt library those need (followed through each
library's DT_NEEDED entries), the Qt plugins a widgets app with web pages uses, and Qt WebEngine's helper and
resources. Linux also keeps the plugins a Linux desktop needs: X11's OpenGL glue (xcbglintegrations), Wayland's
window parts, the desktop's look and file pickers (platformthemes) and typing helpers like IBus and compose keys
(platforminputcontexts). Qt's developer tools, headers and type hints go.

Prints the size before and after. Needs nothing but Python (the build runs it with the bundled one).
"""
from __future__ import annotations

import ast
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
# What a Linux desktop needs on top: X11's OpenGL glue, Wayland's window parts, the desktop's own look and file
# pickers, and typing helpers (IBus, compose keys).
LINUX_PLUGINS = {"xcbglintegrations", "platformthemes", "platforminputcontexts",
                 "wayland-decoration-client", "wayland-graphics-integration-client", "wayland-shell-integration"}
# Plugins inside kept folders that SprigCast never uses: PDF pictures, and the platforms for screens with no
# desktop (embedded boards, framebuffers, VNC servers), and Qt's on-screen keyboard (Windows leaves it out too).
# xcb, wayland, offscreen and minimal stay, and so do IBus and compose keys.
PLUGIN_SKIP = {"libqpdf.so", "libqtvirtualkeyboardplugin.so", "libqeglfs.so", "libqlinuxfb.so", "libqvnc.so", "libqvkkhrdisplay.so",
               "libqminimalegl.so"}
DEV_FOLDERS = ("include", "typesystems", "glue", "doc", "examples", "scripts", "Qt/metatypes")
# Qt's developer tools beside the WebEngine helper (rcc, uic, qmlcachegen...).
LIBEXEC_KEEP = {"QtWebEngineProcess"}

DT_NEEDED = 1
PT_DYNAMIC = 2


def size(path: Path) -> int:
    return sum(f.lstat().st_size for f in path.rglob("*") if f.is_file() and not f.is_symlink())


def remove(path: Path) -> None:
    if path.is_symlink() or path.is_file():
        path.unlink()
    elif path.is_dir():
        shutil.rmtree(path, ignore_errors=True)


def needed(path: Path) -> set[str]:
    """The libraries an ELF file names in its DT_NEEDED entries (64-bit little-endian, as every x86-64 build is).
    Any other file gives an empty set."""
    try:
        data = path.read_bytes()
    except OSError:
        return set()
    if len(data) < 64 or data[:4] != b"\x7fELF" or data[4] != 2 or data[5] != 1:
        return set()
    phoff, = struct.unpack_from("<Q", data, 32)
    phentsize, phnum = struct.unpack_from("<HH", data, 54)
    # The program headers: the load segments (to turn addresses into file offsets) and the dynamic segment.
    loads, dynamic = [], None
    for i in range(phnum):
        at = phoff + i * phentsize
        if at + 56 > len(data):
            break
        kind, _flags, offset, vaddr, _paddr, filesz = struct.unpack_from("<IIQQQQ", data, at)
        if kind == 1:
            loads.append((vaddr, offset, filesz))
        elif kind == PT_DYNAMIC:
            dynamic = (offset, filesz)
    if dynamic is None:
        return set()

    def file_offset(address: int) -> int | None:
        for vaddr, offset, filesz in loads:
            if vaddr <= address < vaddr + filesz:
                return address - vaddr + offset
        return None

    entries, strtab = [], None
    offset, length = dynamic
    for at in range(offset, min(offset + length, len(data) - 15), 16):
        tag, value = struct.unpack_from("<qQ", data, at)
        if tag == 0:
            break
        if tag == DT_NEEDED:
            entries.append(value)
        elif tag == 5:  # DT_STRTAB
            strtab = file_offset(value)
    if strtab is None:
        return set()
    names = set()
    for value in entries:
        start = strtab + value
        end = data.find(b"\0", start)
        if end > start:
            names.add(data[start:end].decode(errors="replace"))
    return names


def elf_files(folder: Path) -> list[Path]:
    found = []
    for f in folder.rglob("*"):
        if f.is_file() and not f.is_symlink():
            with open(f, "rb") as h:
                if h.read(4) == b"\x7fELF":
                    found.append(f)
    return found


def pages_on_cef(site: Path) -> bool:
    return (site / "sprigcast" / "engine" / "pages" / "SprigCastPages").is_file()


def prune_pyside(pyside: Path, web: bool = True) -> None:
    """web: Qt WebEngine (and Qt Quick) stay, for a build whose web pages still run on it (no SprigCastPages)."""
    modules = QT_MODULES | WEB_MODULES if web else QT_MODULES
    qml_keep = QML_KEEP if web else {}
    libexec_keep = LIBEXEC_KEEP if web else set()
    qt = pyside / "Qt"
    lib = qt / "lib"

    for f in pyside.rglob("*.pyi"):  # type hints, for editors only
        remove(f)
    for name in DEV_FOLDERS:
        remove(pyside / name)
    libexec = qt / "libexec"
    for f in libexec.iterdir() if libexec.is_dir() else []:
        if f.name not in libexec_keep:
            remove(f)

    plugins = qt / "plugins"
    for folder in plugins.iterdir() if plugins.is_dir() else []:
        if folder.name not in QT_PLUGINS | LINUX_PLUGINS:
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

    # Every library in Qt/lib reachable from what's kept. A name in DT_NEEDED is the library's soname
    # (libQt6Core.so.6), which is the file the wheel ships under that name.
    have = {f.name: f for f in lib.iterdir()} if lib.is_dir() else {}
    roots = [pyside / f"{m}.abi3.so" for m in modules]
    roots += list(pyside.glob("libpyside6*.so*"))
    roots += elf_files(qml) if qml.is_dir() else []
    roots += elf_files(plugins) if plugins.is_dir() else []
    roots += [libexec / name for name in libexec_keep]
    keep: set[str] = set()
    todo = [r for r in roots if r.exists()]
    while todo:
        for name in needed(todo.pop()):
            if name in have and name not in keep:
                keep.add(name)
                todo.append(have[name].resolve())
    for name, f in have.items():
        if name not in keep:
            # (a copy nothing loads by its name, as libavcodec.so.63.1.101 beside the libavcodec.so.63 Qt
            # Multimedia loads, goes too)
            remove(f)
    # Python modules: the ones SprigCast imports, plus each one whose Qt library stays (a kept module can
    # import it, as QtWebEngineWidgets does QtPrintSupport).
    for f in pyside.glob("Qt*.abi3.so"):
        module = f.name.split(".")[0]
        if module not in modules and f"libQt6{module[2:]}.so.6" not in keep:
            remove(f)

    # Chromium's developer tools (the inspector): SprigCast never opens them or turns on remote debugging.
    remove(qt / "resources" / "qtwebengine_devtools_resources.pak")
    for f in (qt / "resources").glob("*.debug.pak"):
        remove(f)
    if not web:  # Qt WebEngine's Chromium resources and page texts: CEF brings its own
        remove(qt / "resources")
        remove(qt / "translations" / "qtwebengine_locales")


# Parts of Python only developers use, as prune.py leaves out on Windows: the 2to3 converter, help()'s topic texts,
# venv, Tk and IDLE, turtle's demos, Python's own C-API test modules and the files for building C extensions.
PYTHON_DEV = ("lib/python3.12/lib2to3", "lib/python3.12/pydoc_data", "lib/python3.12/venv", "lib/python3.12/tkinter",
              "lib/python3.12/idlelib", "lib/python3.12/turtledemo", "lib/python3.12/ensurepip", "lib/python3.12/test",
              "include", "lib/pkgconfig")
# Programs in bin/ for those parts and for Qt's developer tools (all removed); python3.12 and sprigcast's own stay.
BIN_KEEP = ("python", "sprigcast")


def prune_python(home: Path) -> None:
    """Python's developer-only parts, Pillow's AVIF support and libpython when the python program doesn't load it."""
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
    # Pillow's AVIF pictures (5 MB): SprigCast's pickers never offer .avif, and Pillow carries on without it.
    site = lib / "site-packages"
    for f in list((site / "PIL").glob("_avif*")) + list((site / "pillow.libs").glob("libavif*")):
        remove(f)
    # The python program here has Python built in (python-build-standalone): the 32 MB shared copy beside it is only
    # for programs that embed Python, and nothing in the download does. Checked, not assumed: it stays if anything
    # in the download loads it.
    shared = sorted((home / "lib").glob("libpython3*.so*"))
    if shared:
        names = {f.name for f in shared}
        users = [f for f in elf_files(home) if f.name not in names and needed(f) & names]
        if users:
            print(f"libpython stays: {users[0]} loads it")
        else:
            for f in shared:
                remove(f)


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print(__doc__.splitlines()[2], file=sys.stderr)
        return 2
    home = Path(argv[0])
    site = home / "lib" / "python3.12" / "site-packages"
    before = size(home)

    if (site / "PySide6").is_dir():
        web = not pages_on_cef(site)
        print("Web pages run on CEF (SprigCastPages): Qt WebEngine left out" if not web else
              "Web pages run on Qt WebEngine: it stays")
        prune_pyside(site / "PySide6", web=web)
    prune_python(home)
    for package in site.iterdir():
        if package.is_dir() and not package.name.lower().startswith("sprigcast"):
            for f in package.rglob("*.pyi"):
                remove(f)

    after = size(home)
    print(f"Pruned the bundled Python: {before / 2**20:.0f} MB -> {after / 2**20:.0f} MB")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
