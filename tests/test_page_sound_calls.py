"""User 2026-12-14: "guest link does not have its own audio, when i toggle it to play in sprigcast nothing happens,
when i toggle it off it plays in my desktop audio". A call's page (Guest link, Co-Stream, Phone camera) plays a
MediaStream through a <video>'s srcObject, and Chromium's MediaElementSource gives nothing for such an element, so the
page was muted and the mixer silent. The sound script now hears the stream itself, also when its sound comes after
its picture."""

import http.server
import threading
import time

import pytest

# A stand-in for the call: a tone made into a MediaStream, shown in an autoplaying <video> by srcObject, its sound
# track added a moment after the picture's, as a call's tracks arrive.
CALL = b"""<html><body><video id="guest" autoplay playsinline></video><script>
const make = new AudioContext();
const tone = make.createOscillator();
const out = make.createMediaStreamDestination();
tone.connect(out); tone.start(); make.resume();
const canvas = document.createElement("canvas");
canvas.getContext("2d").fillRect(0, 0, 8, 8);
const stream = new MediaStream(canvas.captureStream(5).getVideoTracks());
document.getElementById("guest").srcObject = stream;
setTimeout(() => stream.addTrack(out.stream.getAudioTracks()[0]), 300);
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


def test_a_calls_sound_reaches_the_mixer():
    """In its own process, as test_page_sound_frames.py (Qt WebEngine must load before the QApplication)."""
    import os
    import subprocess
    import sys

    pytest.importorskip("PySide6.QtWebEngineCore")
    here = os.path.dirname(os.path.abspath(__file__))
    src = os.path.join(os.path.dirname(here), "src")
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen",
           "PYTHONPATH": os.pathsep.join([src, here, os.environ.get("PYTHONPATH", "")])}
    env["QTWEBENGINE_CHROMIUM_FLAGS"] = (env.get("QTWEBENGINE_CHROMIUM_FLAGS", "") + " --no-sandbox").strip()
    done = subprocess.run([sys.executable, "-c", "import test_page_sound_calls as t; t._calls_sound_reaches_the_mixer()"],
                          env=env, cwd=here, capture_output=True, text=True, timeout=120)
    assert "HEARD" in done.stdout, done.stdout[-2000:] + done.stderr[-2000:]


def _calls_sound_reaches_the_mixer():
    from PySide6.QtCore import QEventLoop, QTimer, QUrl
    from PySide6.QtWebChannel import QWebChannel
    from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineScript, QWebEngineSettings
    from PySide6.QtWidgets import QApplication

    from sprigcast.app.browser_audio import CAPTURE_JS, PageSound, qwebchannel_js

    app = QApplication.instance() or QApplication([])
    server = _serve(CALL)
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
            page.scripts().insert(script)
        page.load(QUrl(f"http://127.0.0.1:{server.server_port}/"))
        until = time.monotonic() + 20
        while time.monotonic() < until and len(sound.ring) == 0:
            loop = QEventLoop()
            QTimer.singleShot(100, loop.quit)
            loop.exec()
        assert len(sound.ring) > 0 and not sound.on_desktop_reason
        print("HEARD")
        page.deleteLater()
    finally:
        server.shutdown()
