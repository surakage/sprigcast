"""The games' big pictures as packs of their own (sprigcast/art_packs.py says why).

Usage: art_packs.py make <out folder>       write each pack and packs.json there
       art_packs.py take-out <assets folder> <packs.json>   a build's copy: the packs' folders go, packs.json stays

A pack is the same bytes on every computer (names in order, one fixed date, nothing packed further: the pictures already
are), and its name holds its hash, so pictures that didn't change keep their pack.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from sprigcast import art_packs  # noqa: E402

AT = "https://github.com/surakage/sprigcast/releases/download/art-packs/{file}"


def make_one(pack: str, out: Path, assets: Path = art_packs.ASSETS) -> dict:
    making = out / f"{pack}.making"
    files = sorted(f for name in art_packs.PACKS[pack][0] for f in (assets / name).rglob("*") if f.is_file())
    if not files:
        raise SystemExit(f"{pack} has no pictures in {assets}")
    with zipfile.ZipFile(making, "w", zipfile.ZIP_STORED) as packed:
        for file in files:
            entry = zipfile.ZipInfo(file.relative_to(assets).as_posix(), (2026, 1, 1, 0, 0, 0))
            entry.create_system, entry.external_attr = 3, 0o644 << 16
            data = file.read_bytes()
            if file.suffix == ".json":  # git gives Windows its own line ends
                data = data.replace(b"\r\n", b"\n")
            packed.writestr(entry, data)
    sha = hashlib.sha256(making.read_bytes()).hexdigest()
    done = out / f"{pack}-{sha[:12]}.zip"
    making.replace(done)
    return {"file": done.name, "size": done.stat().st_size, "sha256": sha, "url": AT.format(file=done.name)}


def make(out: Path) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    said = {pack: make_one(pack, out) for pack in art_packs.PACKS}
    (out / art_packs.LIST).write_text(json.dumps(said, indent=1) + "\n", "utf-8")
    return said


def take_out(assets: Path, listed: Path) -> None:
    said = json.loads(listed.read_text("utf-8"))
    if set(said) != set(art_packs.PACKS):
        raise SystemExit("packs.json doesn't name every pack")
    for folders, _plugins in art_packs.PACKS.values():
        for name in folders:
            shutil.rmtree(assets / name)
    shutil.copyfile(listed, assets / art_packs.LIST)


if __name__ == "__main__":
    if sys.argv[1:2] == ["make"] and len(sys.argv) == 3:
        for one in make(Path(sys.argv[2])).values():
            print(f"{one['file']}: {one['size'] / 1e6:.1f} MB")
    elif sys.argv[1:2] == ["take-out"] and len(sys.argv) == 4:
        take_out(Path(sys.argv[2]), Path(sys.argv[3]))
    else:
        raise SystemExit(__doc__)
