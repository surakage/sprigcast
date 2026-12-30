"""Lichen, 0.7 test build 4 (2026-12-25): Letter Race logged "picture board.webp is missing". Adding a store plugin
copies only its .py into your plugins folder (plugin_store.add), so one that looks for pictures beside itself finds none
once added, though it finds them all when run from the store."""

import importlib.util
import re
import shutil
import sys
from pathlib import Path

import pytest

STORE = Path(__file__).resolve().parents[1] / "src" / "sprigcast" / "store"


def _added(plugin: str, folder: Path):
    """The plugin as SprigCast loads it once it's added: from a copy of its .py alone."""
    path = folder / f"{plugin}.py"
    shutil.copyfile(STORE / f"{plugin}.py", path)
    name = f"added_{plugin}"
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
    finally:
        sys.modules.pop(name, None)
    return module


@pytest.mark.parametrize(("plugin", "folder", "picture"), [
    ("letter_race", "ASSETS", "board.webp"),
    ("letter_race", "ASSETS", "letters/L.webp"),
    ("pond_cast", "angler_art", "pilfurr-stand0.webp"),
    ("pond_cast", "LURES", "*.webp"),
    ("pond_cast", "ponds_art", "*.webp"),
    ("pond_cast", "RODS_ART", "*.webp"),
    ("critter_memes", "TEMPLATES", "templates.json"),
])
def test_an_added_plugin_finds_its_pictures(plugin, folder, picture, tmp_path):
    found = getattr(_added(plugin, tmp_path), folder)
    assert list((found() if callable(found) else found).glob(picture))


def test_no_store_plugin_looks_only_beside_itself():
    """A new one that does is found here: it needs plugin_store.STORE_DIR too."""
    alone = [p.name for p in sorted(STORE.glob("*.py"))
             if re.search(r"__file__\).*assets", p.read_text("utf-8")) and "STORE_DIR" not in p.read_text("utf-8")]
    assert alone == []
