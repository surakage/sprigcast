"""(Dew, 0.7 test build 4) on Windows the Live screen's vertical preview "kept moving like it's breathing": it
flipped between 337x599 and 338x600 every 0.25 s. The size asked of the engine came from the last picture's own
size (taken when within 1.5 px of the fitted one), and the engine's 1/16 steps answered with a size that changed
the next ask. The ask now comes from the fitted size only, so it settles at every height."""

import os
from types import SimpleNamespace

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")
from PySide6.QtWidgets import QApplication  # noqa: E402


@pytest.mark.parametrize("canvas", [(1080, 1920), (1920, 1080)])
def test_the_size_asked_for_settles_at_every_preview_height(monkeypatch, canvas):
    QApplication.instance() or QApplication([])
    from sprigcast.app.preview import Preview
    from sprigcast.render import engine

    monkeypatch.setattr(engine, "EXACT_PREVIEWS", False)  # Windows: the engine copies in 1/16 steps
    cw, ch = canvas
    preview = Preview("c", "Canvas", canvas)
    unsettled = []
    for height in range(200, 1301):
        preview.resize(int(height * cw / ch * 1.5) + 40, height)  # its height sets the size
        preview._image = None
        asks = []
        for _ in range(6):  # the poll every 0.25 s: ask, get a picture of the engine's size, ask again
            rect = preview.canvas_rect(snap=False)
            want = (min(round(rect.width()), cw), min(round(rect.height()), ch))
            got = engine.Engine._preview_size(SimpleNamespace(preview_sizes={"c": want}), "c", canvas) or canvas
            preview.set_frame(bytes(got[0] * got[1] * 4), got[0], got[1], canvas)
            asks.append(want)
        if len(set(asks[2:])) != 1:
            unsettled.append((height, asks))
    assert not unsettled, unsettled[:3]
