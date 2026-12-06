"""Every store plugin that draws on screen has a Preview sample (Source.sample): painted from its settings alone,
nothing listened to, read or started (user 2026-12-05 "do they all come with previews")."""

import importlib

import numpy as np
import pytest

pytest.importorskip("PySide6.QtWidgets")

from PySide6.QtGui import QImage  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from sprigcast.core.source import Source  # noqa: E402

DRAWS = ("alerts", "audio_visualizer", "chat_walkers", "clip_player", "countdown", "cover_art", "critter_catch",
         "death_count", "emote_wall", "fan_crown", "first_five", "instant_replay", "live_captions", "now_playing",
         "pngtuber", "punishments", "roll_call", "slide_show", "snap", "text_to_speech", "word_count")


@pytest.fixture(autouse=True, scope="module")
def _leave_no_kinds_behind():
    """The store modules imported here register their kinds; later tests expect a store plugin's kind only once
    it's installed (test_plugin_store), so the ones this file brought in go again."""
    import sys

    from sprigcast import plugin_hooks
    from sprigcast.control.native import unregister_actions
    from sprigcast.core.source import unregister_module

    before = set(sys.modules)
    # Their hotkeys, menus and watchers too: an installed copy (sprigcast_plugin_pngtuber) adds its own later,
    # and both answering listed every expression twice (test_pngtuber after this file).
    hooks = {name: (value, list(value) if isinstance(value, list) else dict(value))
             for name, value in vars(plugin_hooks).items()
             if name.startswith("_") and isinstance(value, (list, dict))}
    yield
    for value, kept in hooks.values():
        if isinstance(value, list):
            value[:] = kept
        else:
            value.clear()
            value.update(kept)
    for name in [m for m in sys.modules if m.startswith("sprigcast.store.") and m not in before]:
        unregister_module(name)
        unregister_actions(name)  # its Control API actions (nowplaying.get...) come with an installed copy only
        sys.modules.pop(name, None)


def _sources(name):
    mod = importlib.import_module(f"sprigcast.store.{name}")
    return [c for c in vars(mod).values() if isinstance(c, type) and issubclass(c, Source)
            and c.__module__ == mod.__name__ and not getattr(c, "menu_hidden", False)]


def _seen(made) -> bool:
    if isinstance(made, QImage):
        made = made.convertToFormat(QImage.Format.Format_RGBA8888_Premultiplied)
        bits = np.frombuffer(made.constBits(), np.uint8, count=made.bytesPerLine() * made.height())
        return made.width() > 1 and made.height() > 1 and bool(bits.reshape(-1, 4)[:, 3].max() > 0)
    return made is not None and made.ndim == 3 and made.shape[0] > 1 and bool(made[..., 3].max() > 0)


@pytest.mark.parametrize("name", DRAWS)
def test_each_drawing_plugin_has_a_sample(name):
    QApplication.instance() or QApplication([])
    found = _sources(name)
    assert found
    for cls in found:
        assert "sample" in cls.__dict__ or any("sample" in b.__dict__ for b in cls.__mro__[1:-1]
                                               if b is not Source), cls.__name__
        assert _seen(cls.sample(dict(cls.defaults))), cls.__name__
