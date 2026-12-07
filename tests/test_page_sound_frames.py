"""User 2026-12-07: "raid clip does not play sounds". The Raider's clip is Twitch's player in an iframe; the page's
sound went to the mixer (so the page was silent on the desktop) but nothing hooked the frame's sound, so it went
nowhere. A frame now hands its sound to the page on top, which passes it to the mixer."""

import functools
import http.server
import threading
import time

import pytest

INNER = b"""<html><body><script>
const ctx = new AudioContext();
const o = ctx.createOscillator(); o.connect(ctx.destination); o.start(); ctx.resume();
</script></body></html>"""


def _serve(body: bytes):
    class Page(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Page)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def test_a_frames_sound_reaches_the_mixer(monkeypatch):
    pytest.importorskip("PySide6.QtWebEngineCore")
    from PySide6.QtCore import QEventLoop, QTimer, QUrl
    from PySide6.QtWebChannel import QWebChannel
    from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineScript, QWebEngineSettings
    from PySide6.QtWidgets import QApplication

    from sprigcast.app.browser_audio import CAPTURE_JS, PageSound, qwebchannel_js

    app = QApplication.instance() or QApplication([])
    inner = _serve(INNER)
    outer = _serve(f'<html><body><iframe src="http://localhost:{inner.server_port}/"></iframe></body></html>'
                   .encode())
    try:
        page = QWebEnginePage()
        page.settings().setAttribute(QWebEngineSettings.WebAttribute.PlaybackRequiresUserGesture, False)
        page.setAudioMuted(True)
        sound = PageSound()
        channel = QWebChannel(page)
        channel.registerObject("sprigcastAudio", sound)
        page.setWebChannel(channel)
        for name, code in (("sprigcast-channel", qwebchannel_js()), ("sprigcast-sound", CAPTURE_JS)):
            script = QWebEngineScript()
            script.setName(name)
            script.setSourceCode(code)
            script.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentCreation)
            script.setWorldId(QWebEngineScript.ScriptWorldId.MainWorld)
            script.setRunsOnSubFrames(name == "sprigcast-sound")  # as app/browser_host.py does
            page.scripts().insert(script)
        page.load(QUrl(f"http://127.0.0.1:{outer.server_port}/"))
        until = time.monotonic() + 20
        while time.monotonic() < until and len(sound.ring) == 0:
            loop = QEventLoop()
            QTimer.singleShot(100, loop.quit)
            loop.exec()
        assert len(sound.ring) > 0 and not sound.on_desktop_reason
        page.deleteLater()
    finally:
        inner.shutdown()
        outer.shutdown()


def test_the_sound_script_runs_in_frames():
    from pathlib import Path

    host = (Path(__file__).resolve().parents[1] / "src" / "sprigcast" / "app" / "browser_host.py").read_text()
    assert 'setRunsOnSubFrames(name in ("sprigcast-media", "sprigcast-sound"))' in host
