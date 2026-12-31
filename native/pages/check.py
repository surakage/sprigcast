"""Checks SprigCastPages (native/pages) through SprigCast's own RemoteHost, the way the app drives it.

    SPRIGCAST_PAGES_HELPER=<path to SprigCastPages> python native/pages/check.py basic
    SPRIGCAST_PAGES_HELPER=<path to SprigCastPages> python native/pages/check.py youtube [link] [seconds]
    SPRIGCAST_PAGES_HELPER=<path to SprigCastPages> uv run --with cryptography python native/pages/check.py video

basic: a page drawn red with a blue square, playing a 440 Hz tone: its pictures arrive the right colours, its sound
reaches SprigCast, Silent quiets it without a reload and Silent off brings it back, its scripts ran
(window.obsstudio), it answers an eval, and it closes cleanly; pages closed or changed while being made don't
take the helper down.

youtube: plays a YouTube video for [seconds] (120) and asks the page every 5 s how far it played. Qt WebEngine's
Chromium 140 stopped YouTube at about one minute on the PC (24 of 26 runs, 2026-12-15); this fails when the video
played and then stopped short of the end of the run. A video that never starts (YouTube asking the machine to
sign in, as it does for some data-centre addresses) is said as a warning, not a failure: it says nothing about the
one-minute stop.

video: an https page (upgrade-insecure-requests, as Twitch's clip embed acts) plays an H.264 MP4, which standard CEF
can't: SprigCast's converter makes it WebM and SprigCastPages plays it in the page. Build 17: a redirect to the
converter was turned into https there and the clip failed ("Format error").

Pictures go in [folder] (SPRIGCAST_CHECK_OUT, default ./pages-check) for the build's artifacts.
"""

from __future__ import annotations

import logging
import os
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from sprigcast.app import cef_pages
from sprigcast.app.browser_helper import RemoteHost

OUT = Path(os.environ.get("SPRIGCAST_CHECK_OUT", "pages-check"))
TONE_PAGE = """data:text/html,<html><body style="margin:0;background:%23ff0000">
<div style="position:absolute;left:100px;top:100px;width:200px;height:200px;background:%230000ff"></div>
<input id="typed" style="position:absolute;left:400px;top:20px;width:100px">
<script>
const ctx = new AudioContext(); const o = ctx.createOscillator(); const g = ctx.createGain();
g.gain.value = 0.3; o.frequency.value = 440; o.connect(g); g.connect(ctx.destination); o.start();
window.toneState = () => ctx.state;
window.clicks = 0; document.addEventListener("mousedown", () => window.clicks++);
</script></body></html>"""
WATCH = r"""(() => {
  const v = document.querySelector('video');
  const box = document.querySelector('.ytp-error, yt-playability-error-supported-renderers');
  const end = v && v.buffered.length ? v.buffered.end(v.buffered.length - 1) : 0;
  return {played: v ? v.currentTime : -1, buffered: end, paused: v ? v.paused : null,
          error: box ? box.innerText.slice(0, 160) : "", title: document.title.slice(0, 80),
          signin: /confirm you.re not a bot|sign in to confirm/i.test(document.body ? document.body.innerText : "")};
})()"""


def say(text: str) -> None:
    print(text, flush=True)


def save(frame: np.ndarray | None, name: str) -> None:
    if frame is None:
        return
    from PIL import Image

    OUT.mkdir(parents=True, exist_ok=True)
    Image.fromarray(frame, "RGBA").save(OUT / name)


def wait_frame(host: RemoteHost, source_id: str, seconds: float) -> np.ndarray | None:
    end, last = time.monotonic() + seconds, None
    while time.monotonic() < end:
        frame = host.take(source_id)
        if frame is not None:
            last = frame
            if frame[..., 3].max() > 0:
                return frame
        time.sleep(0.1)
    return last


def loudness(host: RemoteHost, source_id: str, seconds: float) -> float:
    """The page's sound level (RMS) over `seconds`, as the mixer reads it."""
    end, heard = time.monotonic() + seconds, []
    while time.monotonic() < end:
        time.sleep(0.05)
        block = host.read_audio(source_id, 2400)
        if block is not None and len(block):
            heard.append(np.asarray(block, dtype=np.float32))
    if not heard:
        return 0.0
    samples = np.concatenate(heard)
    return float(np.sqrt(np.mean(samples * samples)))


class _Ready(logging.Handler):
    """Keeps the helper's 'page helper: CEF ... ready, sandboxed' line."""

    def __init__(self):
        super().__init__()
        self.lines: list[str] = []

    def emit(self, record):
        text = record.getMessage()
        if "page helper: CEF" in text:
            self.lines.append(text)


def basic(host: RemoteHost) -> list[str]:
    wrong: list[str] = []
    ready = _Ready()
    logging.getLogger("sprigcast.app.browser_helper").addHandler(ready)
    settings = {"url": TONE_PAGE, "width": 640, "height": 360, "audio_to_mixer": True, "mute": False}
    chrome_key = _plant_chrome_extension()  # (before the helper starts: Chromium reads it at start)
    host.open("check-1", settings)
    first = wait_frame(host, "check-1", 30)
    # (user 2026-12-16 "turn it on") SPRIGCAST_CHECK_SANDBOX=1: the pages must run in Chromium's sandbox
    say(ready.lines[-1] if ready.lines else "no 'page helper: CEF ... ready' line")
    if getattr(host, "_sandbox_off", False):
        wrong.append("the helper stopped at start in the sandbox and went on without it")
    elif os.environ.get("SPRIGCAST_CHECK_SANDBOX") == "1" and not any(x.endswith("sandboxed") for x in ready.lines):
        wrong.append("the pages didn't run in Chromium's sandbox")
    if first is not None and first[0, 0].tolist() == [255, 255, 255, 255]:
        wrong.append("a white picture came before the page (the blank start page was shown)")
    end = time.monotonic() + 20
    while time.monotonic() < end and host.eval("check-1", "document.readyState") != (True, "complete"):
        time.sleep(0.2)
    time.sleep(0.5)
    frame = wait_frame(host, "check-1", 5)
    if frame is None:
        frame = first
    save(frame, "basic.png")
    if frame is None:
        return ["no picture came from the page in 30 s"]
    h, w = frame.shape[:2]
    if (w, h) != (640, 360):
        wrong.append(f"picture is {w}x{h}, not 640x360")
    red, blue = frame[50, 50].tolist(), frame[200, 200].tolist()
    say(f"picture {w}x{h}: corner {red}, square {blue}")
    if red != [255, 0, 0, 255]:
        wrong.append(f"page background came out {red}, not red")
    if blue != [0, 0, 255, 255]:
        wrong.append(f"square came out {blue}, not blue")
    ok, value = host.eval("check-1", "1 + 1")
    say(f"eval 1 + 1: {ok} {value}")
    if not ok or value != 2:
        wrong.append(f"eval gave {ok} {value!r}")
    ok, value = host.eval("check-1", "!!(window.obsstudio && window.obsstudio.sprigcast)")
    if not ok or value is not True:
        wrong.append("SprigCast's page script (window.obsstudio) didn't run")
    ok, state = host.eval("check-1", "window.toneState()")
    level = loudness(host, "check-1", 3)
    say(f"tone: audio context {state}, level {level:.3f}")
    if level < 0.05:
        wrong.append(f"the tone didn't reach SprigCast (level {level:.3f})")
    host.open("check-1", {**settings, "mute": True})
    time.sleep(0.5)
    host.read_audio("check-1", 48000)
    quiet = loudness(host, "check-1", 2)
    say(f"Silent on: level {quiet:.3f}")
    if quiet > 0.001:
        wrong.append(f"Silent didn't quiet the page (level {quiet:.3f})")
    host.open("check-1", settings)
    back = loudness(host, "check-1", 3)
    say(f"Silent off: level {back:.3f}")
    if back < 0.05:
        wrong.append(f"Silent off didn't bring the sound back (level {back:.3f})")
    ok, same = host.eval("check-1", "typeof window.toneState")
    if not ok or same != "function":
        wrong.append("Silent reloaded the page (it shouldn't)")
    # Interact and web panels: a click and typing reach the page
    host.input("check-1", {"type": "focus", "on": True})
    host.input("check-1", {"type": "down", "x": 200, "y": 200, "button": 0, "clicks": 1, "mods": 0})
    host.input("check-1", {"type": "up", "x": 200, "y": 200, "button": 0, "clicks": 1, "mods": 0})
    host.input("check-1", {"type": "down", "x": 450, "y": 30, "button": 0, "clicks": 1, "mods": 0})
    host.input("check-1", {"type": "up", "x": 450, "y": 30, "button": 0, "clicks": 1, "mods": 0})
    for ch in "hi":
        host.input("check-1", {"type": "key", "kind": "down", "code": ord(ch.upper()), "native": 0, "mods": 0})
        host.input("check-1", {"type": "key", "kind": "char", "char": ord(ch), "code": ord(ch.upper()), "native": 0,
                               "mods": 0})
        host.input("check-1", {"type": "key", "kind": "up", "code": ord(ch.upper()), "native": 0, "mods": 0})
    time.sleep(0.5)
    ok, clicks = host.eval("check-1", "window.clicks")
    _, typed = host.eval("check-1", "document.getElementById('typed').value")
    say(f"clicks {clicks}, typed {typed!r}")
    if clicks != 2:
        wrong.append(f"clicks didn't reach the page ({clicks})")
    if typed != "hi":
        wrong.append(f"typing didn't reach the page ({typed!r})")
    host.pause("check-1", True)
    time.sleep(1)
    host.pause("check-1", False)
    if wait_frame(host, "check-1", 10) is None:
        wrong.append("no picture after the page was hidden and shown")
    host.close("check-1")
    # Pages closed or changed while Chromium is still making them (Dew, build 18: a garden switch that woke the
    # helper did this, and libcef crashed in CreateInternal): the helper goes on and the changed page shows.
    starts = host.starts
    host.open("check-gone", settings)
    host.close("check-gone")
    host.open("check-new", {**settings, "url": "data:text/html,<body style='background:%2300ff00'>"})
    host.open("check-new", settings)
    time.sleep(3)
    changed = wait_frame(host, "check-new", 20)
    say(f"made and closed at once: helper starts {starts} -> {host.starts}, changed page "
        f"{'shows' if changed is not None else 'missing'}")
    if host.starts != starts:
        wrong.append("the helper stopped when pages were closed or changed while being made")
    elif changed is None:
        wrong.append("a page changed while being made never showed")
    host.close("check-new")
    page_file = OUT / "file-page.html"  # a local file page: Chromium VLOGs each file load (FileURLLoader::Start)
    OUT.mkdir(parents=True, exist_ok=True)
    page_file.write_text("<body style='background:#0000ff'>")
    host.open("check-file", {**settings, "url": page_file.resolve().as_uri()})
    if wait_frame(host, "check-file", 20) is None:
        wrong.append("a local file page never showed")
    host.close("check-file")
    # A page's pictures as SprigCast gets them: a box moving over a see-through page leaves no trail, and the
    # still parts (an opaque and a half-seen box) come out right (the colours are turned through a table)
    moving = OUT / "moving-page.html"
    moving.write_text(
        "<body style='margin:0;background:transparent'>"
        "<div style='position:absolute;left:0;top:0;width:100px;height:100px;background:#ff0000'></div>"
        "<div style='position:absolute;left:300px;top:0;width:100px;height:100px;background:rgba(0,255,0,0.5)'></div>"
        "<div id=b style='position:absolute;left:0;top:200px;width:40px;height:40px;background:#0000ff'></div>"
        "<script>let x=0;(function step(){x=(x+7)%560;b.style.left=x+'px';requestAnimationFrame(step)})()</script>")
    host.open("check-move", {**settings, "url": moving.resolve().as_uri(), "fps": 60})
    wait_frame(host, "check-move", 20)
    trails = []
    for _ in range(10):
        time.sleep(0.23)
        frame = host.take("check-move")
        if frame is None:
            continue
        row = frame[220, :, :]
        blue = int(((row[:, 2] > 200) & (row[:, 0] < 50) & (row[:, 3] > 200)).sum())
        trails.append(blue)
        red, green = frame[50, 50].tolist(), frame[50, 350].tolist()
        if red != [255, 0, 0, 255] or abs(green[1] - 255) > 2 or abs(green[3] - 128) > 2 or green[0] > 2:
            wrong.append(f"a page's still parts came out wrong "
                         f"(red box {red}, half-seen green box {green})")
            break
    say(f"moving box: blue pixels across its row in 10 pictures: {trails} (40 each when nothing is left behind)")
    if not trails or any(n > 44 for n in trails):
        wrong.append(f"a moving box left a trail ({trails})")
    host.close("check-move")
    # A page loaded again, then closed: its page process ends (Dew, 0.7 build 3: 7 -> 10 helper processes)
    pages_before = page_processes(host)
    host.open("check-proc", {**settings, "url": page_file.resolve().as_uri()})
    wait_frame(host, "check-proc", 20)
    host.reload("check-proc")
    time.sleep(3)
    pages_open = page_processes(host)
    host.close("check-proc")
    end = time.monotonic() + 20
    while time.monotonic() < end and page_processes(host) > pages_before:
        time.sleep(0.5)
    pages_after = page_processes(host)
    say(f"page processes: {pages_before} before, {pages_open} with a page loaded again, {pages_after} after it closed")
    if pages_after > pages_before:
        wrong.append(f"a closed page's process stayed ({pages_before} page processes before, {pages_after} after)")
    # chromium.log: errors only (Dew, build 20: Chromium's VERBOSE1 lines with paths and addresses filled it)
    log_file = Path(cef_pages.cache_folder()) / "chromium.log"
    lines = log_file.read_text(errors="replace").splitlines() if log_file.is_file() else []
    chatty = [ln for ln in lines if ":VERBOSE" in ln]
    say(f"chromium.log: {len(chatty)} VERBOSE lines")
    # It keeps out of the person's own Chrome: no reading of the extensions other programs left for it (Dew, 0.7
    # build 14: "external_registry_loader_win ... Missing value path for key Software\Google\Chrome\Extensions")
    if chrome_key:
        _unplant_chrome_extension(chrome_key)
        looked = [ln for ln in lines if "external_registry_loader" in ln]
        say(f"chromium.log: {len(looked)} lines reading Chrome's extensions in the registry")
        if looked:
            wrong.append(f"the page helper read Chrome's extensions in the registry: {looked[0][:160]}")
    if chatty:
        wrong.append(f"chromium.log has {len(chatty)} VERBOSE lines, e.g. {chatty[0][:160]}")
    return wrong


CHROME_EXTENSION = r"Software\Google\Chrome\Extensions\aaaabbbbccccddddeeeeffffgggghhhh"


def _plant_chrome_extension() -> str | None:
    """Windows CI only: an extension entry for Chrome, with no path, as other programs leave them on people's PCs."""
    if sys.platform != "win32" or not os.environ.get("CI"):
        return None
    import winreg

    winreg.CloseKey(winreg.CreateKey(winreg.HKEY_CURRENT_USER, CHROME_EXTENSION))
    return CHROME_EXTENSION


def _unplant_chrome_extension(key: str) -> None:
    import winreg

    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key)
    except OSError:
        pass


def page_processes(host: RemoteHost) -> int:
    """How many of the helper's processes are Chromium page (renderer) processes."""
    import psutil

    proc = host.proc
    if proc is None:
        return 0
    count = 0
    for child in psutil.Process(proc.pid).children(recursive=True):
        try:
            count += "--type=renderer" in child.cmdline()
        except psutil.Error:
            pass
    return count


def youtube(host: RemoteHost, link: str, seconds: float) -> tuple[list[str], list[str]]:
    wrong: list[str] = []
    warn: list[str] = []
    host.open("check-yt", {"url": link, "width": 1280, "height": 720, "audio_to_mixer": True})
    start, most, rows = time.monotonic(), 0.0, []
    shot_at = {30, 60, 90}
    while time.monotonic() - start < seconds:
        time.sleep(5)
        ok, now = host.eval("check-yt", WATCH)
        t = round(time.monotonic() - start)
        if not ok or not isinstance(now, dict):
            say(f"{t:4d}s  no answer ({now})")
            continue
        most = max(most, float(now.get("played") or 0))
        rows.append((t, now))
        say(f"{t:4d}s  played {now.get('played', -1):7.1f}  buffered {now.get('buffered', 0):7.1f}  "
            f"paused {now.get('paused')}  {now.get('error') or ''}")
        for mark in [m for m in shot_at if t >= m]:
            shot_at.discard(mark)
            save(host.take("check-yt"), f"youtube-{mark}s.png")
    save(wait_frame(host, "check-yt", 2), "youtube-end.png")
    level = loudness(host, "check-yt", 2)
    say(f"YouTube sound level {level:.3f}; played {most:.1f} s of a {seconds:.0f} s run")
    last = rows[-1][1] if rows else {}
    host.close("check-yt")
    if most < 5:
        why = "YouTube asked to sign in" if last.get("signin") else f"page title {last.get('title', '')!r}"
        warn.append(f"the video never started ({why}): this run says nothing about the one-minute stop")
        return wrong, warn
    if most < seconds - 25:
        wrong.append(f"YouTube stopped at {most:.0f} s of a {seconds:.0f} s run ({last.get('error') or 'no error box'})")
    if level < 0.002:
        warn.append(f"YouTube's sound didn't reach SprigCast (level {level:.4f})")
    return wrong, warn


VIDEO_PAGE = """<!doctype html><html><head>
<meta http-equiv="Content-Security-Policy" content="upgrade-insecure-requests">
</head><body style="margin:0;background:#000"><video id="v" src="/clip.mp4" muted autoplay loop
style="width:100%;height:100%"></video></body></html>"""
VIDEO_STATE = """(() => { const v = document.getElementById('v');
  return {t: v.currentTime, ready: v.readyState, error: v.error ? v.error.code + ' ' + v.error.message : ''}; })()"""


def _https_site(folder: Path) -> tuple[object, int]:
    """A local https server (a certificate made here) serving folder: an https page like Twitch's embed."""
    import datetime
    import functools
    import ssl
    import threading
    from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "localhost")])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - datetime.timedelta(days=1))
            .not_valid_after(now + datetime.timedelta(days=2))
            .add_extension(x509.SubjectAlternativeName([x509.DNSName("localhost")]), critical=False)
            .sign(key, hashes.SHA256()))
    (folder / "cert.pem").write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    (folder / "key.pem").write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                                       serialization.NoEncryption()))
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(folder / "cert.pem", folder / "key.pem")

    class Quiet(SimpleHTTPRequestHandler):
        def log_message(self, *args):
            pass

    site = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(folder)))
    site.socket = context.wrap_socket(site.socket, server_side=True)
    threading.Thread(target=site.serve_forever, daemon=True).start()
    return site, site.server_address[1]


def video(host: RemoteHost) -> list[str]:
    import tempfile

    import av

    folder = Path(tempfile.mkdtemp(prefix="sprigcast-video-check-"))
    with av.open(str(folder / "clip.mp4"), "w") as out:  # 3 s of H.264: standard CEF can't play it as it is
        stream = out.add_stream("libx264", rate=30)
        stream.width, stream.height, stream.pix_fmt = 320, 240, "yuv420p"
        for i in range(90):
            frame = np.zeros((240, 320, 3), dtype=np.uint8)
            frame[:, :, 1] = 200
            frame[100:140, (i * 3) % 280:(i * 3) % 280 + 40] = 255
            for packet in stream.encode(av.VideoFrame.from_ndarray(frame, format="rgb24")):
                out.mux(packet)
        for packet in stream.encode():
            out.mux(packet)
    (folder / "index.html").write_text(VIDEO_PAGE, encoding="utf-8")
    site, port = _https_site(folder)
    # SprigCast's converter reads the clip from the page's server too: it trusts this check's certificate
    os.environ["SSL_CERT_FILE"] = str(folder / "cert.pem")
    try:
        host.open("check-video", {"url": f"https://localhost:{port}/index.html", "width": 320, "height": 240,
                                  "audio_to_mixer": False, "mute": True})
        end, state = time.monotonic() + 90, {}  # the first play waits for the clip to be converted
        while time.monotonic() < end:
            ok, value = host.eval("check-video", VIDEO_STATE)
            state = value if ok and isinstance(value, dict) else state
            if state.get("error") or float(state.get("t") or 0) > 0.5:
                break
            time.sleep(1)
        save(wait_frame(host, "check-video", 5), "video.png")
        say(f"https page's H.264 clip: {state}")
        if state.get("error"):
            return [f"the clip didn't play: {state['error']}"]
        if float(state.get("t") or 0) <= 0.5:
            return [f"the clip never played in 90 s ({state})"]
        return []
    finally:
        site.shutdown()


def main() -> int:
    if cef_pages.helper_path() is None:
        say(f"set {cef_pages.HELPER_ENV} to SprigCastPages first")
        return 2
    mode = sys.argv[1] if len(sys.argv) > 1 else "basic"
    if mode == "video":  # the check's own certificate
        os.environ["SPRIGCAST_PAGES_FLAGS"] = (os.environ.get("SPRIGCAST_PAGES_FLAGS", "") +
                                               " --ignore-certificate-errors").strip()
    host = RemoteHost()
    wrong: list[str] = []
    warn: list[str] = []
    try:
        if mode == "basic":
            wrong = basic(host)
        elif mode == "video":
            wrong = video(host)
        elif mode == "youtube":
            link = sys.argv[2] if len(sys.argv) > 2 else "https://www.youtube.com/watch?v=aqz-KE-bpKQ"
            seconds = float(sys.argv[3]) if len(sys.argv) > 3 else 120.0
            wrong, warn = youtube(host, link, seconds)
        else:
            say(f"unknown check {mode!r}")
            return 2
    finally:
        host.shutdown()
    for line in warn:
        say(f"::warning::{line}")
    for line in wrong:
        say(f"::error::{line}")
    say("PASS" if not wrong else "FAIL")
    return 1 if wrong else 0


if __name__ == "__main__":
    import logging

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    sys.exit(main())
