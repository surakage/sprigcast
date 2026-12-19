"""(Dew's deep dive of the owner's build 19 log, 12-19) A Countdown made twice as big was logged as a soft leaf, but a
sharp leaf draws as many pixels as it's shown at: only picture leaves (cameras, capture cards) can be soft."""

import os
from types import SimpleNamespace

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")


def test_sharp_cards_are_left_out_of_the_soft_leaves_line():
    import sprigcast.store.countdown  # noqa: F401 (registers its kind)
    from sprigcast.app.main_window import MainWindow
    from sprigcast.core.scene import SourceConfig

    fake = SimpleNamespace(
        collection=SimpleNamespace(sources=[SourceConfig(id="cd", kind="countdown", name="Countdown"),
                                            SourceConfig(id="cam", kind="camera", name="Camera"),
                                            SourceConfig(id="odd", kind="no-such-kind", name="Odd")]),
        source_sizes={"cd": (569, 220), "cam": (640, 480), "odd": (10, 10)})
    assert MainWindow._sizes_that_can_be_soft(fake) == {"cam": (640, 480), "odd": (10, 10)}
