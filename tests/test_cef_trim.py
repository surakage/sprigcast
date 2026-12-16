"""The web page helper (CEF) ships only US English page texts on every system (packaging/build_*.{sh,ps1})."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def _mac_locale_trim() -> str:
    """build_unix.sh's find line(s) that take the other languages out of CEF's framework on a Mac."""
    lines = (ROOT / "packaging" / "build_unix.sh").read_text(encoding="utf-8").splitlines()
    start = next(i for i, line in enumerate(lines) if line.lstrip().startswith("find") and "Embedded Framework" in line)
    command = [lines[start]]
    while command[-1].rstrip().endswith("\\"):
        command.append(lines[start + len(command)])
    return "\n".join(command)


@pytest.mark.skipif(shutil.which("bash") is None or os.name == "nt", reason="needs bash and symbolic links")
def test_the_mac_trim_goes_through_the_frameworks_resources_link(tmp_path):
    """A framework's Resources is a link to Versions/A/Resources; find given a link doesn't go in without -H, so
    every Mac download carried all ~50 MB of Chromium's page texts (build 15)."""
    framework = (tmp_path / "sprigcast" / "engine" / "pages" / "SprigCastPages.app" / "Contents" / "Frameworks"
                 / "Chromium Embedded Framework.framework")
    resources = framework / "Versions" / "A" / "Resources"
    for name in ("fr.lproj", "ja.lproj", "en.lproj", "en_US.lproj", "Base.lproj"):
        (resources / name).mkdir(parents=True)
        (resources / name / "locale.pak").write_bytes(b"x")
    (resources / "resources.pak").write_bytes(b"x")
    (framework / "Versions" / "Current").symlink_to("A")
    (framework / "Resources").symlink_to(Path("Versions") / "Current" / "Resources")

    subprocess.run(["bash", "-c", _mac_locale_trim()], check=True, env={**os.environ, "site": str(tmp_path)})

    left = sorted(p.name for p in resources.iterdir())
    assert left == ["Base.lproj", "en.lproj", "en_US.lproj", "resources.pak"]


def test_windows_leaves_out_webgpus_shader_compiler_but_keeps_d3dcompiler():
    text = (ROOT / "packaging" / "build_windows.ps1").read_text(encoding="utf-8")
    assert '"dxcompiler.dll", "dxil.dll"' in text
    assert "d3dcompiler_47" not in text.split('"dxcompiler.dll", "dxil.dll"', 1)[1].split("\n", 1)[0]
