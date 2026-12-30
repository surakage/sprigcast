"""The engine's sound mixer, block by block, for the tests: tick() mixes one block of what the sounds make now and
gives back the stream's mix. (The app's runs by the sound clock, on the engine's own thread.)"""

from __future__ import annotations

import numpy as np

from sprigcast.audio.mixer import BLOCK
from sprigcast.audio.native_mixer import NativeMixer


class Mixer(NativeMixer):
    def __init__(self, report=lambda levels: None):
        super().__init__(report, clocked=False)
        self._mixed = np.zeros((BLOCK, 2), np.float32)
        self.add_tap(self._took, ("stream",))

    def _took(self, block) -> None:
        self._mixed = block

    def tick(self, measure: bool = True) -> np.ndarray:
        super().tick(measure)
        if measure:  # the app looks at the levels every few blocks
            self._levels(self._sounds)
        return self._mixed
