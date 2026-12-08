"""Every plugin card fills its own picture, so its leaf's outline is the card (user 2026-12-08: "have you inspected
all the overlays to make sure the borders are linked"). A card's box on the canvas is its picture's size; empty
room inside the picture would show as an outline running past the card. Stages that move things about in their
room (Critter Catch, the sound bars, the caption band) are not cards and are left out."""

import importlib
import pkgutil

import numpy as np

NOT_CARDS = {"critter_catch", "audio_visualizer", "live_captions"}
ROOM = 4  # px a card may keep round it for its soft edge


def _load_all() -> None:
    import sprigcast.sources as sources
    import sprigcast.store as store

    for pkg in (store, sources):
        for module in pkgutil.iter_modules(pkg.__path__):
            try:
                importlib.import_module(f"{pkg.__name__}.{module.name}")
            except Exception:  # noqa: BLE001 (a platform-only plugin)
                pass


def test_each_card_fills_its_picture():
    from PySide6.QtWidgets import QApplication

    from sprigcast.core.source import source_class

    QApplication.instance() or QApplication([])
    import sprigcast.core.source as source_mod

    _load_all()
    registry = source_mod._REGISTRY
    checked = []
    for kind, cls in sorted(registry.items()):
        if kind in NOT_CARDS or not getattr(cls, "own_sprig_corner", None):
            continue
        cls = source_class(kind)
        try:
            image = cls.sample({**cls.defaults}, 1.0)
        except Exception:  # noqa: BLE001 (no sample: checked live elsewhere)
            continue
        if image is None or image.isNull():
            continue
        image = image.convertToFormat(image.Format.Format_RGBA8888)
        alpha = np.frombuffer(image.constBits(), np.uint8).reshape(
            image.height(), image.bytesPerLine() // 4, 4)[:, :image.width(), 3]
        ys, xs = np.nonzero(alpha > 8)
        assert len(xs), kind
        empty = (xs.min(), ys.min(), image.width() - 1 - xs.max(), image.height() - 1 - ys.max())
        assert max(empty) <= ROOM, f"{kind}: empty room inside its picture (left, top, right, bottom) {empty}"
        checked.append(kind)
    assert {"fan_crown", "roll_call", "first_five", "alerts", "countdown"} <= set(checked), checked
