"""Village Critters as 3D characters (user 2026-12-22: "look like actual characters ... instead of random shapes").

Each is modelled and posed in Blender (tools/critter_art/models) in the same poses the drawn critters use
(critter_rig.poses), and kept as one small film: every picture of every move, colour on the left half and its cut-out
on the right. critter_rig.strip() asks here first; a critter without a film stays drawn. A film is only read when a
move is first shown, on critter_rig's own thread, so a stream pays what it did for the drawn ones.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

import numpy as np

from sprigcast import art_packs

log = logging.getLogger(__name__)

_INDEX: dict[str, Any] = {}
_BROKEN: set[str] = set()  # films this computer couldn't read: those critters are drawn


def folder():
    return art_packs.folder("critters/models")


def _here(pack: str) -> None:
    """The films were downloaded: the critters drawn until now are filmed ones."""
    if pack == "critters":
        _INDEX.clear()
        _BROKEN.clear()


art_packs.on_ready(_here)


def one_by_one(text: str):
    """A JSON file of {"burrbit": {...}, ...} a critter at a time: its name, what it says, and how it's written. Read
    whole, the critters' files left Python 20 MB of small objects it never gave back."""
    read, at = json.JSONDecoder().raw_decode, text.index("{") + 1
    while (at := text.find('"', at)) >= 0:
        name, at = read(text, at)
        start = text.index("{", at)
        said, at = read(text, start)
        yield name, said, text[start:at]


def info(name: str) -> dict[str, Any] | None:
    """What models.json says of a critter: size, foot, tall, half, actions, heads. None: it's drawn."""
    if not _INDEX:
        try:
            for one, known, _written in one_by_one((folder() / "models.json").read_text(encoding="utf-8")):
                known["heads"] = np.array(known["heads"], np.float64)  # (as lists, 5 MB of them)
                _INDEX[one] = known
        except (OSError, ValueError):
            _INDEX["-"] = None
    return None if name in _BROKEN else _INDEX.get(name)


def frames(name: str, action: str) -> tuple[np.ndarray, list[list[float]]] | None:
    """A move's pictures (n, high, wide, 4; blue, green, red, alpha, not premultiplied) and where each one's head is."""
    known = info(name)
    if known is None:
        return None
    first = 0
    for made, count in known["actions"]:
        if made == action:
            break
        first += count
    else:
        return None
    try:
        pictures = _read(folder() / f"{name}.webm", first, count, *known["size"])
    except Exception:  # noqa: BLE001 (no AV1 reader here, or a damaged file: the drawn critter stands in)
        log.warning("chat walkers: %s's film couldn't be read; it's drawn instead", name, exc_info=True)
        _BROKEN.add(name)
        return None
    return pictures, known["heads"][first:first + count].tolist()


def two_threads(stream) -> None:
    """A film's decoder on two threads, not one for each of the computer's: as quick (the pictures are small), and it
    held some 40 MB more with 16."""
    stream.thread_type = "AUTO"
    stream.codec_context.thread_count = 2


def _read(file: Path, first: int, count: int, wide: int, high: int) -> np.ndarray:
    import av

    from sprigcast.core.frames import picture_array

    out = np.empty((count, high, wide, 4), np.uint8)
    at = 0
    with av.open(str(file)) as film:
        two_threads(film.streams.video[0])
        for i, frame in enumerate(film.decode(video=0)):
            if i < first:
                continue
            whole = picture_array(frame, format="bgr24")  # (to_ndarray(format=) leaves a pool of threads)
            out[at, ..., :3] = whole[:, :wide]
            out[at, ..., 3] = whole[:, wide:, 1]
            at += 1
            if at == count:
                break
    if at != count:
        raise ValueError(f"{at} pictures, not {count}")
    out[..., 3][out[..., 3] < 6] = 0  # the film's own faint noise
    return out


def recolouring(pairs: list[tuple[tuple, tuple]]) -> np.ndarray:
    """How far each colour moves to be its glimmer's: the way the drawn critter's nearest colours move. pairs:
    (plain, glimmer) RGB. Blue, green and red in steps of 8."""
    steps = np.arange(32) * 255 / 31
    cube = np.stack(np.meshgrid(steps, steps, steps, indexing="ij"), -1).reshape(-1, 3)  # b, g, r
    plain, glimmer = (np.array([p[k][::-1] for p in pairs], float) for k in (0, 1))
    # each colour is some drawn colour in more or less light: which one, and how lit
    light = np.clip((cube @ plain.T + 900) / ((plain ** 2).sum(1) + 900), 0.35, 1.7)
    far = ((cube[:, None] - light[..., None] * plain[None]) ** 2).sum(-1) + 2600 * np.log(light) ** 2
    weight = np.exp(-(far - far.min(axis=1, keepdims=True)) / (2 * 16.0 ** 2))
    weight /= weight.sum(1, keepdims=True)
    lit = np.where(light[..., None] > 1, 255 - (255 - glimmer[None]) / light[..., None] ** 1.5, glimmer[None] * light[..., None])
    table = (weight[..., None] * lit).sum(1) - cube
    # what no drawn colour comes near (the model's own touches) keeps its colour
    table *= np.clip(1.6 - np.sqrt(far.min(axis=1)) / 70, 0, 1)[:, None]
    table = table.reshape(32, 32, 32, 3)
    for axis in range(3):  # neighbouring colours move alike, so no speckles where two drawn colours meet
        edge = np.concatenate([np.take(table, [0], axis), table, np.take(table, [31], axis)], axis)
        table = (np.take(edge, range(32), axis) + 2 * table + np.take(edge, range(2, 34), axis)) / 4
    return table.astype(np.int16)


def recolour(picture: np.ndarray, table: np.ndarray) -> np.ndarray:
    """One picture's colours (its first three channels), moved by recolouring()'s table."""
    b, g, r = (picture[..., k] >> 3 for k in range(3))
    return np.clip(picture[..., :3].astype(np.int16) + table[b, g, r], 0, 255).astype(np.uint8)


def recoloured(pictures: np.ndarray, pairs: list[tuple[tuple, tuple]]) -> np.ndarray:
    """Its glimmer: a whole move's pictures in its other colours."""
    if not pairs:
        return pictures
    table = recolouring(pairs)
    out = pictures.copy()
    for i in range(len(out)):  # each picture on its own: a whole move at once would want a few hundred MB
        out[i, ..., :3] = recolour(pictures[i], table)
    return out
