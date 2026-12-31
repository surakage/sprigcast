"""The games' big pictures, downloaded when a game is added instead of with SprigCast.

The Windows download went from 226 MB (0.6) to 314 MB (0.7 test build 10), almost all of it these pictures, and every
update sent them again to people who never added a game. A build leaves these folders out of store/assets and carries
packs.json instead: each pack's file name, size and SHA-256. A pack's name holds its pictures' own hash, so one that
didn't change is never downloaded twice, however often SprigCast updates.

folder() finds a pack's pictures: in SprigCast itself (run from source, or a build that still has them), else where
fetch() put them. A game without its pictures yet draws its plain stand-ins; when they land, the caches that
remembered "none" are told through tell(). The window's side (what to fetch and when) is app/art_fetch.py.
"""
from __future__ import annotations

import functools
import hashlib
import json
import logging
import os
import shutil
import threading
import urllib.request
import zipfile
from collections.abc import Callable
from pathlib import Path

log = logging.getLogger(__name__)

ASSETS = Path(__file__).resolve().parent / "store" / "assets"
LIST = "packs.json"  # beside the assets, written by packaging/art_packs.py as a build takes the folders out
# A pack: the folders of store/assets in it, and the store plugins that draw from it.
PACKS: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "pond_cast": (("pond_cast/angler", "pond_cast/ponds", "pond_cast/fish"), ("pond_cast", "picture_peek")),
    "critters": (("critters/models", "critters/stage"),
                 ("chat_walkers", "critter_battles", "critter_catch", "critter_memes", "acorn_toss")),
    "picture_peek": (("picture_peek/animals", "picture_peek/plants", "picture_peek/people"), ("picture_peek",)),
    "critter_faces": (("critter_faces",), ("critter_faces",)),
    "acorn_toss": (("acorn_toss",), ("acorn_toss",)),
}
_ready: dict[tuple[str, str], Callable[[str], None]] = {}
asked: list[Callable[[str], None]] = []  # app/art_fetch.py: told each store plugin added, so its pictures come too
_one_at_a_time = threading.Lock()


def _listed() -> dict[str, dict]:
    """The build's list, read once: folder() asks for it with every picture, often on the window's thread."""
    return _read_list(ASSETS / LIST)


@functools.lru_cache(maxsize=2)
def _read_list(file: Path) -> dict[str, dict]:
    try:
        said = json.loads(file.read_text("utf-8"))
        return said if isinstance(said, dict) else {}
    except (OSError, ValueError):
        return {}


def home() -> Path:
    """Where downloaded packs are kept: SprigCast's own folder, not the program's (an update replaces that one)."""
    from PySide6.QtCore import QStandardPaths

    return Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppConfigLocation)) / "art"


def pack_of(name: str) -> str | None:
    """The pack holding a folder of store/assets ("pond_cast/fish"), or None when it always ships."""
    return next((pack for pack, (folders, _plugins) in PACKS.items() if name in folders), None)


def folder(name: str) -> Path:
    """A folder of store/assets, wherever it is now. It may not exist yet: its pack hasn't been downloaded."""
    here = ASSETS / name
    pack = pack_of(name)
    if pack is None or here.is_dir():
        return here
    said = _listed().get(pack)
    return home() / Path(said["file"]).stem / name if said else here


def needed_by(plugin_id: str) -> list[str]:
    """The packs a store plugin draws from that this PC doesn't have yet."""
    return [pack for pack, (_folders, plugins) in PACKS.items() if plugin_id in plugins and not have(pack)]


def have(pack: str) -> bool:
    return all(folder(name).is_dir() for name in PACKS[pack][0])


def size(pack: str) -> int:
    """What downloading it takes, in bytes; 0 when it isn't known."""
    return int(_listed().get(pack, {}).get("size", 0))


def on_ready(told: Callable[[str], None]) -> None:
    """told(pack) runs on the window's thread once a pack's pictures can be read. A plugin loaded again (an update)
    replaces its own."""
    _ready[(getattr(told, "__module__", ""), getattr(told, "__qualname__", ""))] = told


def tell(pack: str) -> None:
    for told in list(_ready.values()):
        try:
            told(pack)
        except Exception:  # noqa: BLE001 (one game's cache never keeps the others from hearing)
            log.exception("game pictures: a game couldn't take in %s", pack)


def added(plugin_id: str) -> None:
    """A store plugin was added or updated: what it draws from is fetched if it isn't here."""
    if needed_by(plugin_id):
        for ask in list(asked):
            ask(plugin_id)


def fetch(pack: str, progress: Callable[[int, int], None] | None = None, cancel: threading.Event | None = None,
          opener=urllib.request.urlopen) -> None:
    """Download a pack, check it and unpack it (not on the window's thread). Raises when it couldn't; nothing half
    done is ever found by folder()."""
    with _one_at_a_time:
        if have(pack):
            return
        said = _listed()[pack]
        to = home() / Path(said["file"]).stem
        to.parent.mkdir(parents=True, exist_ok=True)
        part, making = to.with_suffix(".part"), to.with_suffix(".new")
        try:
            _download(said, part, progress, cancel, opener)
            shutil.rmtree(making, ignore_errors=True)
            _unpack(part, making, PACKS[pack][0])
            shutil.rmtree(to, ignore_errors=True)
            os.replace(making, to)
        finally:
            part.unlink(missing_ok=True)
            shutil.rmtree(making, ignore_errors=True)
        log.info("game pictures: %s is here (%.1f MB)", pack, said["size"] / 1e6)
        _clear_old(pack, to)


def _download(said: dict, part: Path, progress, cancel, opener) -> None:
    digest, done = hashlib.sha256(), 0
    request = urllib.request.Request(said["url"], headers={"User-Agent": "SprigCast"})
    with opener(request, timeout=30) as answer, open(part, "wb") as out:
        while chunk := answer.read(1 << 18):
            if cancel is not None and cancel.is_set():
                raise InterruptedError("canceled")
            done += len(chunk)
            if done > said["size"]:
                break
            out.write(chunk)
            digest.update(chunk)
            if progress is not None:
                progress(done, said["size"])
    if done != said["size"] or digest.hexdigest() != said["sha256"]:
        raise ValueError("the pictures didn't download whole")


def _unpack(file: Path, to: Path, folders: tuple[str, ...]) -> None:
    with zipfile.ZipFile(file) as packed:
        for name in packed.namelist():
            if ".." in name.split("/") or not name.startswith(tuple(f"{one}/" for one in folders)):
                raise ValueError(f"an unexpected file in the pictures: {name}")
        packed.extractall(to)


def _clear_old(pack: str, keep: Path) -> None:
    """An older version of this pack goes once the new one is in place."""
    for old in keep.parent.glob(f"{pack}-*"):
        if old != keep and old.is_dir():
            shutil.rmtree(old, ignore_errors=True)
