"""An update clears SprigCast's old code first, so files taken out of SprigCast don't linger (packaging/sprigcast.iss)."""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PACKAGE = ROOT / "src" / "sprigcast"
BASE = "{app}\\python\\Lib\\site-packages\\sprigcast\\"


def _install_delete() -> list[str]:
    text = (ROOT / "packaging" / "sprigcast.iss").read_text(encoding="utf-8")
    section = text.split("[InstallDelete]", 1)[1].split("\n[", 1)[0]
    return [line for line in section.splitlines() if line.startswith("Type:")]


def test_every_code_folder_is_cleared_but_the_camera():
    lines = _install_delete()
    names = {line.split(BASE, 1)[1].rstrip('"') for line in lines}
    folders = {p.name for p in PACKAGE.iterdir() if p.is_dir() and p.name != "__pycache__"}
    assert folders <= names, f"add to [InstallDelete]: {sorted(folders - names)}"
    assert "*.py" in names
    assert "camera" not in names  # its DLL can be in use (#272)
    assert all(line.startswith(("Type: files;", "Type: filesandordirs;")) and BASE in line for line in lines)


def test_an_update_deletes_what_the_last_version_had_and_this_one_doesnt(tmp_path):
    """As OBS's updater does with removed_files: libraries dropped from SprigCast (onnxruntime, pedalboard) went
    nowhere on update before, since [InstallDelete] only clears SprigCast's own code."""
    import importlib.util

    spec = importlib.util.spec_from_file_location("manifest", ROOT / "packaging" / "manifest.py")
    manifest = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(manifest)
    home = tmp_path / "python"
    (home / "Lib" / "site-packages" / "onnxruntime").mkdir(parents=True)
    (home / "Lib" / "site-packages" / "onnxruntime" / "capi.pyd").write_bytes(b"x")
    (home / "Lib" / "__pycache__").mkdir()
    (home / "Lib" / "__pycache__" / "os.cpython-312.pyc").write_bytes(b"x")  # made at run time: not listed
    (home / "python.exe").write_bytes(b"x")
    manifest.main(home)
    listed = (home / manifest.NAME).read_text(encoding="utf-8").split()
    assert listed == ["Lib\\site-packages\\onnxruntime\\capi.pyd", "python.exe"]
    iss = (ROOT / "packaging" / "sprigcast.iss").read_text(encoding="utf-8")
    assert manifest.NAME in iss and "RemoveDroppedFiles();" in iss and "ssInstall" in iss
    build = (ROOT / "packaging" / "build_windows.ps1").read_text(encoding="utf-8")
    assert build.index("manifest.py") > build.index("prune.py")  # listed after pruning: exactly what ships


def test_both_builds_compile_every_python_file_ahead():
    """The Windows build compiled nothing ahead, so the first start after every update compiled SprigCast while
    the window waited (5.8 s frozen, Dew's row 42). Hash-based, so the files' times never matter; unchecked, so an
    import opens only the compiled file, not its source too (cold starts, 2026-12-12)."""
    windows = (ROOT / "packaging" / "build_windows.ps1").read_text(encoding="utf-8")
    unix = (ROOT / "packaging" / "build_unix.sh").read_text(encoding="utf-8")
    line = next(l for l in windows.splitlines() if "-m compileall" in l and not l.lstrip().startswith("#"))
    assert "--invalidation-mode unchecked-hash" in line and " -f " in line
    assert windows.index("-m compileall") > windows.index("prune.py\") $py")  # after pruning: only what ships
    assert "-m compileall" in unix and "--invalidation-mode" in unix


def test_each_install_writes_a_fresh_uninstall_log_and_uninstall_still_clears_older_installs():
    """Inno appends to unins000.dat by default: 61 MB on one PC (134 installs). With a fresh log, what only older
    installs made must still go by [UninstallDelete]."""
    text = (ROOT / "packaging" / "sprigcast.iss").read_text(encoding="utf-8")
    setup = text.split("[Setup]", 1)[1].split("\n[", 1)[0]
    assert "UninstallLogMode=overwrite" in setup
    section = text.split("\n[UninstallDelete]", 1)[1].split("\n[", 1)[0]
    for name in ('"{app}\\python"', '"{app}\\previous"', '"{autodesktop}\\SprigCast.lnk"'):
        assert name in section, name
