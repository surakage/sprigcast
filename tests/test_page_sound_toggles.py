"""A web page's Silent and Sound in SprigCast switches, turned while the page is open (Poplar, 2026-12-15).

A page opened Silent has no sound listener. Turning Silent off left it playing on the desktop with nothing in the
mixer until something else loaded the page again."""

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
    os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--no-sandbox")
    pytest.importorskip("PySide6.QtWebEngineWidgets")
    pytest.importorskip("soxr")
    from PySide6.QtCore import QCoreApplication, Qt
    from PySide6.QtWidgets import QApplication

    QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)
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


def test_a_reload_only_when_the_sound_listener_is_missing():
    from sprigcast.app.browser_host import needs_reload

    class Page:
        sound = None

    on = {"url": "https://a.example", "audio_to_mixer": True, "mute": False}
    page = Page()
    assert needs_reload(page, {**on, "mute": True}, on)  # Silent off, no listener yet: load again
    page.sound = object()
    assert not needs_reload(page, on, {**on, "mute": True})  # Silent on: kept as it is
    assert not needs_reload(page, {**on, "mute": True}, on)  # listener still there: no reload
    assert needs_reload(page, on, {**on, "audio_to_mixer": False})
    page.sound = None
    assert not needs_reload(page, {**on, "audio_to_mixer": False, "mute": True},
                            {**on, "audio_to_mixer": False, "mute": False})  # speakers only: nothing to add
