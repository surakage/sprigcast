"""A Sprout's Picture, Video and Play Sound steps with a file of their own (no sprig needed): the file is put over the
bloom on air for its time and taken out again. It goes to the engine only, never saved with the garden; one a save
caught in the middle is taken out when SprigCast opens (sweep)."""

from __future__ import annotations

import random
import uuid
from pathlib import Path
from typing import Any

from sprigcast.chat_actions import ActionError

MARK = "sprout-file-"  # how the id of a source made here starts
PICTURES = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp")
PLACES = ("center", "full", "top_left", "top", "top_right", "left", "right", "bottom_left", "bottom", "bottom_right")
EDGE = 0.02
MOST_IN_FOLDER = 2000


def types_for(kind: str) -> tuple[str, ...]:
    from sprigcast.sources.media import AUDIO_EXTS, VIDEO_EXTS

    return PICTURES if kind == "picture" else tuple(sorted(VIDEO_EXTS if kind == "video" else AUDIO_EXTS | VIDEO_EXTS))


def pick(path: str, kind: str) -> Path:
    """The file, or one at random when it's a folder."""
    where = Path(path)
    if where.is_dir():
        types, found = types_for(kind), []
        for file in where.iterdir():
            if file.suffix.lower() in types and file.is_file():
                found.append(file)
                if len(found) >= MOST_IN_FOLDER:
                    break
        if not found:
            raise ActionError("the folder has nothing to play" if kind != "picture" else "the folder has no pictures")
        return random.choice(found)
    if not where.is_file():
        raise ActionError("the file was moved")
    return where


def length(path: Path) -> float:
    """How long a sound or video is, in seconds."""
    import av

    try:
        with av.open(str(path)) as file:
            if file.duration:
                return min(3600.0, file.duration / 1_000_000)
    except Exception as exc:
        raise ActionError("the file can't be played") from exc
    return 30.0


def _box(canvas, place: str, size: float) -> tuple[float, float, float, float]:
    """x, y, width and height of its box: the file keeps its shape inside it, against the side it's at."""
    if place == "full":
        return 0.0, 0.0, float(canvas.width), float(canvas.height)
    width, height = canvas.width * size / 100, canvas.height * size / 100
    edge = EDGE * min(canvas.width, canvas.height)
    x = edge if "left" in place else canvas.width - edge - width if "right" in place else (canvas.width - width) / 2
    y = edge if "top" in place else canvas.height - edge - height if "bottom" in place else (canvas.height - height) / 2
    return x, y, width, height


def put(api, path: Path, kind: str, place: str = "center", size: float = 50.0, volume: float = 100.0) -> str:
    """Put it over every bloom on air: its source's id. The window's thread."""
    import math

    from sprigcast.core.scene import SceneItem, SourceConfig
    from sprigcast.core.source import source_class
    from sprigcast.quick_looks import _commit

    moving = kind == "picture" and path.suffix.lower() == ".gif"
    what = "image" if kind == "picture" and not moving else "media"
    settings: dict[str, Any] = {**dict(getattr(source_class(what), "defaults", None) or {}), "path": str(path)}
    if what == "media":
        settings.update(play_on_start=True, clear_on_end=not moving, loop=moving,
                        volume_db=round(20 * math.log10(max(0.01, volume / 100)), 1))
    taken = {s.name for s in api.col.sources}
    name, n = path.stem[:60], 2
    while name in taken:
        name, n = f"{path.stem[:56]} {n}", n + 1
    source = SourceConfig(id=MARK + uuid.uuid4().hex[:8], kind=what, name=name, settings=settings)
    put_in = 0
    for canvas in api.col.canvases:
        scene = next((s for s in api.col.scenes if s.id == api.col.active_scenes.get(canvas.id)), None)
        if scene is None:
            continue
        x, y, width, height = _box(canvas, place, size)
        scene.items.append(SceneItem(source=source.id, x=x, y=y, bounds="fill" if place == "full" else "fit",
                                     bounds_size=(width, height),
                                     bounds_align="center" if place in ("center", "full") else place))
        put_in += 1
    if not put_in:
        raise ActionError("no bloom is on air")
    api.col.sources.append(source)
    _commit(api)
    return source.id


def take_out(api, source_id: str) -> None:
    from sprigcast.quick_looks import _commit

    for scene in api.col.scenes:
        if any(i.source == source_id for i in scene.items):
            scene.items[:] = [i for i in scene.items if i.source != source_id]
    api.col.sources[:] = [s for s in api.col.sources if s.id != source_id]
    _commit(api)


def sweep(api) -> None:
    """Take out any that were saved with the garden (SprigCast closed while one showed)."""
    for source_id in [s.id for s in api.col.sources if s.id.startswith(MARK)]:
        take_out(api, source_id)
