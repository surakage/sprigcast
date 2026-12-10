"""packaging/package_managers.py: winget and Homebrew files from a release's hash files, downloads from the website."""

import importlib.util
from pathlib import Path

_spec = importlib.util.spec_from_file_location("package_managers",
                                               Path(__file__).parents[1] / "packaging" / "package_managers.py")
pm = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(pm)

A, B, C = "a" * 64, "b" * 64, "c" * 64


def _release(folder: Path) -> None:
    (folder / "SHA256.txt").write_text(f"{A.upper()} *SprigCast-Setup-0.7.0.exe\n", encoding="utf-8")
    (folder / "SHA256-macos-arm64.txt").write_text(f"{B}  SprigCast-0.7.0-macos-arm64.dmg\n", encoding="utf-8")
    (folder / "SHA256-macos-x86_64.txt").write_text(f"{C}  SprigCast-0.7.0-macos-x86_64.dmg\n", encoding="utf-8")


def test_files_point_at_the_website(tmp_path):
    _release(tmp_path)
    sha = pm.all_hashes(tmp_path)
    files = pm.winget("0.7.0", sha, pm.DEFAULT_BASE)
    installer = files["Slothbloom.SprigCast.installer.yaml"]
    assert "InstallerUrl: https://sprigcast.slothbloom.com/download/0.7.0/SprigCast-Setup-0.7.0.exe" in installer
    assert f"InstallerSha256: {A.upper()}" in installer and "/ALLUSERS /NOCAMERA=1" in installer
    cask = pm.cask("0.7.0", sha, pm.DEFAULT_BASE)
    assert f'arm:   "{B}"' in cask and f'intel: "{C}"' in cask
    everything = "".join(files.values()) + cask
    assert "github" not in everything.lower()


def test_main_writes_both(tmp_path):
    _release(tmp_path)
    import sys

    sys.argv = ["package_managers.py", "v0.7.0", str(tmp_path), str(tmp_path / "out")]
    assert pm.main() == 0
    assert (tmp_path / "out" / "homebrew" / "sprigcast.rb").is_file()
    assert len(list((tmp_path / "out" / "winget").glob("*.yaml"))) == 3
