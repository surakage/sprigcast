"""A web page's Silent and Sound in SprigCast switches, turned while the page is open (Poplar, 2026-12-15).

Turning Silent off brings the sound back to the mixer, and turning it on quiets it without loading the page again.
Runs against SprigCastPages (CEF): SPRIGCAST_PAGES_HELPER names it (the "Web pages (CEF)" workflow does)."""

from __future__ import annotations

import os
import time

import numpy as np
import pytest

from sprigcast.sources import browser
from sprigcast.sources.browser import BrowserSource

TONE = ("<script>const ctx = new AudioContext(); const o = ctx.createOscillator(); o.connect(ctx.destination);"
        " o.start();</script>")


def _app():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from sprigcast.app import cef_pages

    if cef_pages.helper_path() is None:
        pytest.skip("needs SprigCastPages (native/pages): SPRIGCAST_PAGES_HELPER names a built copy")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def _loudest(app, source, seconds: float, stop_above: float | None = 0.5) -> float:
    heard, deadline = 0.0, time.monotonic() + seconds
    while time.monotonic() < deadline:
        app.processEvents()
        heard = max(heard, float(np.abs(source.read_block(1024)).max()))
        if stop_above is not None and heard > stop_above:
            break
        time.sleep(0.01)
    return heard


@pytest.fixture
def page(tmp_path):
    app = _app()
    from sprigcast.app.browser_host import start_host

    file = tmp_path / "tone.html"
    file.write_text(TONE)
    host = start_host()
    browser.set_host(host)
    try:
        yield app, {"file": str(file), "width": 64, "height": 64, "fps": 10}
    finally:
        browser.set_host(None)
        host.shutdown()


def test_turning_silent_off_brings_the_sound_to_sprigcast(page):
    app, settings = page
    source = BrowserSource("b", {**settings, "mute": True})
    source.start()
    assert _loudest(app, source, 1.5, stop_above=None) == 0.0  # Silent: nothing
    source.update({**settings, "mute": False})
    assert _loudest(app, source, 15) > 0.5, "Silent off: the page's sound never reached the mixer"
    assert source.gain == 1.0


def test_turning_silent_on_stops_the_sound_without_loading_the_page_again(page):
    app, settings = page
    source = BrowserSource("b", {**settings, "mute": False})
    source.start()
    assert _loudest(app, source, 15) > 0.5
    source.update({**settings, "mute": True})
    assert source.gain == 0.0
    _loudest(app, source, 1.0, stop_above=None)  # what was on its way
    assert _loudest(app, source, 1.5, stop_above=None) == 0.0, "Silent: the page still sends its sound"
    source.update({**settings, "mute": False})  # and back: the listener was kept, so it is heard again at once
    assert _loudest(app, source, 5) > 0.5
