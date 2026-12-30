"""Sapwood's own drawing for tests that look at pixels: pictures in, a bloom drawn, its pixels out. No window, no
frame clock. Used through conftest's `drawing` fixture. It needs the engine's library, which core.yml builds before
it runs the files that use this."""

from __future__ import annotations

import time

import numpy as np

from sprigcast import sprigcore
from sprigcast.core.scene import Canvas, Scene, Transition
from sprigcast.render import native_snapshot


class Drawing:
    def __init__(self):
        self.device = sprigcore.Device(warp=True)
        self.resources = native_snapshot.Resources()
        self.load_errors = self.resources.load_errors  # why a look, a shape's picture or a shader wasn't used
        self.effects: dict = {}  # source id (or item key) -> VideoEffects
        self.parts: dict = {}  # (sprig's placement, canvas id) -> what render_part gave
        self.time = 0.0
        self._pictures: dict = {}  # source id -> (picture, channel order)
        self._sprigs: dict = {}  # sprig key -> SceneDraw
        self._canvases: dict = {}  # canvas id -> sprigcore.Canvas

    def upload(self, source_id: str, picture, order: str = "RGBA") -> None:
        self._pictures[source_id] = (picture, order)
        self.device.upload(source_id, picture, order, None)

    def render_part(self, key: str, size, scene: Scene, sizes: dict, fades=None) -> str:
        self._sprigs[key] = native_snapshot.SceneDraw(key, scene, size, fades)
        return key

    def render(self, canvas: Canvas, scene: Scene, sizes: dict, previous: Scene | None = None, progress: float = 1.0,
               transition: Transition | None = None) -> None:
        for source_id, (picture, order) in self._pictures.items():  # laid out at another size than it has (a color)
            size = sizes.get(source_id)
            if size is not None and tuple(size) != (picture.shape[1], picture.shape[0]) and "420" not in order:
                self.device.upload(source_id, picture, order, tuple(size))
        size = (canvas.width, canvas.height)
        draws = [*self._sprigs.values(), native_snapshot.SceneDraw("new", scene, size)]
        if previous is not None:
            draws.append(native_snapshot.SceneDraw("old", previous, size))
        parts = {(source, draw.key): key for (source, canvas_id), key in self.parts.items() for draw in draws
                 if draw.scene.canvas == canvas_id and draw.key != key}
        built = native_snapshot.build(draws, self.effects, parts)
        native_snapshot.hand_over(self.device, built, self.resources)
        target = self._canvases.get(canvas.id)
        if target is None or (target.width, target.height) != size:
            if target is not None:
                target.close()
            target = self._canvases[canvas.id] = sprigcore.Canvas(self.device, *size)
        if previous is None:
            target.render("new", self.time)
        else:
            spec = sprigcore.transition_spec(transition or Transition(kind="fade"))
            target.render_transition("old", "new", spec, progress, self.time)

    def read(self, canvas_id: str) -> np.ndarray:
        """What was drawn, as height x width x RGBA (colours already times alpha)."""
        target = self._canvases[canvas_id]
        bgra = np.frombuffer(target.read_bgra(), np.uint8).reshape(target.height, target.width, 4)
        return bgra[..., [2, 1, 0, 3]].copy()

    def luma(self, canvas_id: str, size: tuple[int, int], how: str) -> np.ndarray:
        """The brightness an encoder gets of it, scaled to `size`."""
        data = self._canvases[canvas_id].read_nv12(*size, how)
        return np.frombuffer(bytes(data), np.uint8)[: size[0] * size[1]].reshape(size[1], size[0])

    def close(self) -> None:
        for target in self._canvases.values():
            target.close()
        self.device.close()


class OnScreen:
    """A garden drawn by the whole engine (render/engine.py with Sapwood), one tick at a time, and its pictures. Used
    through conftest's `on_screen` fixture."""

    def __init__(self, collection):
        from sprigcast.render.engine import Engine
        from sprigcast.render.pictures import Pictures

        self.engine, self.pictures = Engine(collection), Pictures()
        self.engine._start_native()
        self.sync()

    def sync(self) -> None:
        self.engine._sync_sources(self.pictures)

    def sync_filters(self, collection=None) -> None:
        sources = (collection or self.engine._collection).sources
        self.engine._sync_filters(self.pictures, {s.id: s for s in sources})

    def tick(self) -> None:
        self.engine._tick(self.pictures, time.perf_counter())

    def until(self, done, seconds: float = 10.0) -> bool:
        """Tick until done() (or not: False)."""
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            self.tick()
            if done():
                return True
            time.sleep(0.01)
        return False

    def drawn(self) -> None:
        """A tick, and what it handed the engine is on screen (the engine draws on a thread of its own)."""
        self.tick()
        engine = self.engine._native.engine
        before, end = engine.stats()["ticks"], time.monotonic() + 5
        while engine.stats()["ticks"] < before + 2 and time.monotonic() < end:
            time.sleep(0.002)

    def picture(self, canvas_id: str) -> np.ndarray:
        """The canvas after one more tick, as height x width x RGBA."""
        self.drawn()
        assert self.until(lambda: self.engine._native.draws(canvas_id))
        data, width, height = self.engine.native_shot(canvas_id)
        return np.frombuffer(data, np.uint8).reshape(height, width, 4)[..., [2, 1, 0, 3]].copy()

    def close(self) -> None:
        from sprigcast.render import gpu_share

        for source in self.engine._sources.values():
            source.stop()
        gpu_share.set_native(None)
        if self.engine._native is not None:
            self.engine._native.close()
