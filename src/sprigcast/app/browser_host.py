"""Draws browser sources (sources/browser.py) with Qt WebEngine, Chromium, on the UI thread.

Each page lives in an off-screen QWebEngineView the size of the source with a see-through background.
It's copied to a frame only after Chromium has painted something new, and at most `fps` times a second,
so a still alert box costs nothing between alerts. The render thread picks frames up with take().

Pages share one saved profile (local storage, cookies) so widgets that remember things keep working.
Pages get the newest Chromium features Qt ships: WebGL, GPU canvas, autoplay with sound, and a
`window.obsstudio` stand-in so overlays written for OBS (StreamElements, Streamlabs, TikFinity) see the
visibility events they expect.
"""

from __future__ import annotations

import logging
import re
import sys
import threading
from typing import Any

import numpy as np
from PySide6.QtCore import QEvent, QObject, QStandardPaths, Qt, QTimer, QUrl, Signal, Slot
from PySide6.QtWidgets import QWidget

from sprigcast.app import theme
from sprigcast.sources import browser
from sprigcast.core.lang import tr

from sprigcast.app.page_requests import NET_JS

log = logging.getLogger(__name__)

# Settings that need the page loaded again when they change. Size, fps and mute apply in place.
HIDDEN_TICK_MS = 1000  # a paused page's frame timer (it grabs nothing while paused anyway)
RELOAD_KEYS = ("url", "file", "css", "zoom", "audio_to_mixer")

SHIM = """
(() => {
  if (window.obsstudio) return;
  const status = {recording: false, streaming: false, recordingPaused: false, replaybuffer: false, virtualcam: false};
  const page = {app: "SprigCast", version: "__VERSION__", visible: true, bloom: "", blooms: {}, shape: "",
                streaming: false, recording: false};
  const fire = (name, detail) => window.dispatchEvent(new CustomEvent(name, {detail}));
  window.obsstudio = {
    pluginVersion: "2.24.0",
    sprigcast: true,
    getControlLevel: (cb) => cb(1),
    getStatus: (cb) => cb(status),
    getCurrentScene: (cb) => cb({name: page.bloom, width: window.innerWidth, height: window.innerHeight}),
    getScenes: (cb) => cb(page.bloom ? [page.bloom] : []),
    getCurrentTransition: (cb) => cb(""),
    getTransitions: (cb) => cb([]),
    onVisibilityChange: null,
    onActiveChange: null,
  };
  // SprigCast's own names (the same object as window.obsstudio, so OBS overlays and SprigCast-aware ones agree).
  for (const key of Object.keys(page)) {
    Object.defineProperty(window.obsstudio, key, {get: () => page[key], enumerable: true});
  }
  window.sprigcast = window.obsstudio;
  window.__sprigcastVisible = (shown) => {
    const changed = page.visible !== shown;
    page.visible = shown;
    fire("obsSourceVisibleChanged", {visible: shown});
    fire("obsSourceActiveChanged", {active: shown});
    if (changed) fire("sprigcastVisibleChanged", {visible: shown});
    if (typeof window.obsstudio.onVisibilityChange === "function") window.obsstudio.onVisibilityChange(shown);
    if (typeof window.obsstudio.onActiveChange === "function") window.obsstudio.onActiveChange(shown);
  };
  window.__sprigcastSet = (now) => {
    const was = Object.assign({}, page);
    Object.assign(page, now);
    status.streaming = page.streaming;
    status.recording = page.recording;
    if (now.visible !== undefined && now.visible !== was.visible) window.__sprigcastVisible(now.visible);
    if (page.bloom !== was.bloom) fire("obsSceneChanged", {name: page.bloom, width: window.innerWidth,
                                                            height: window.innerHeight});
    if (page.streaming !== was.streaming) fire(page.streaming ? "obsStreamingStarted" : "obsStreamingStopped", {});
    if (page.recording !== was.recording) fire(page.recording ? "obsRecordingStarted" : "obsRecordingStopped", {});
    fire("sprigcastStateChanged", Object.assign({}, page));
  };
})();
"""


# Tells SprigCast (once per page and kind) when a <video>/<audio> can't play its file, so the source's status
# says so instead of the page showing nothing. Runs in every frame (a clip player may sit in an iframe).
# Chromium in the pip PySide6 wheels has no H.264/AAC: an MP4 clip is blamed on that only while this engine
# can't play H.264, so a page engine with the codecs never shows it.
MEDIA_JS = """
(() => {
  if (window.__sprigcastMediaWatch) return;
  window.__sprigcastMediaWatch = true;
  // Pages never get a camera or microphone (permissions are denied). Asking for the device list, or only
  // listening for devices coming and going, still made Chromium start its video capture service: 61-63 MB for the
  // whole run (PC 2026-11-24/25). Pages get a stand-in that never reaches Chromium: no devices, no camera, no
  // microphone, no screen, and "devicechange" never fires.
  try {
    const denied = () => Promise.reject(new DOMException("Not allowed in SprigCast", "NotAllowedError"));
    const stub = new EventTarget();
    stub.ondevicechange = null;
    stub.enumerateDevices = () => Promise.resolve([]);
    stub.getUserMedia = denied;
    stub.getDisplayMedia = denied;
    stub.getSupportedConstraints = () => ({});
    Object.defineProperty(Navigator.prototype, "mediaDevices", {get: () => stub, configurable: true});
  } catch (e) {}
  const told = new Set();
  const tell = (kind, src) => {
    if (told.has(kind)) return;
    told.add(kind);
    console.info("sprigcast:media " + kind + " " + String(src || "").slice(0, 300));
  };
  let h264 = null;
  const noH264 = () => {
    if (h264 === null) h264 = document.createElement("video").canPlayType('video/mp4; codecs="avc1.42E01E"') !== "";
    return !h264;
  };
  const looksH264 = (text) => /avc|h264|mp4a|hvc1|hev1|\\.(mp4|m4v|mov)(\\?|#|$)|video\\/mp4|mpegurl|\\.m3u8/i.test(text || "");
  const blame = (src, type) => (noH264() && looksH264(type + " " + src)) ? "h264" : "format";
  window.addEventListener("error", (e) => {
    const el = e.target;
    if (el instanceof HTMLSourceElement) {
      const media = el.parentElement;
      if (!(media instanceof HTMLMediaElement)) return;
      if ((el.type && media.canPlayType(el.type) === "") || blame(el.src, el.type) === "h264") tell(blame(el.src, el.type), el.src);
    } else if (el instanceof HTMLMediaElement && el.error) {
      // Any video or sound that stops on an error, in the log (code and the engine's words, never the address)
      const why = "sprigcast: a video stopped: error " + el.error.code + " " + String(el.error.message || "").slice(0, 160);
      if (!told.has(why)) { told.add(why); console.error(why); }
      if (el.error.code === 4) tell(blame(el.currentSrc || el.src, ""), el.currentSrc || el.src);
    }
  }, true);
  const MS = window.MediaSource;
  if (MS && MS.prototype.addSourceBuffer) {
    const add = MS.prototype.addSourceBuffer;
    MS.prototype.addSourceBuffer = function (type) {
      try { return add.call(this, type); }
      catch (err) { if (err && err.name === "NotSupportedError") tell(blame("", type), type); throw err; }
    };
  }
})();
"""

MEDIA_PREFIX = "sprigcast:media "
MEDIA_NOTES = {"h264": "Video can't play: page uses H.264 (MP4)", "format": "Video can't play: format not supported"}


def media_note(message: str) -> tuple[str, str] | None:
    """(status, file) for a console line from MEDIA_JS, or None for any other console line."""
    if not message.startswith(MEDIA_PREFIX):
        return None
    kind, _, src = message[len(MEDIA_PREFIX):].partition(" ")
    note = MEDIA_NOTES.get(kind)
    return (note, src) if note else None


ERRORS_LOGGED = 3  # a page's console errors logged straight after each load
# Then one more every ERRORS_LATER_S, ERRORS_MOST in all per load, the same words only once: a YouTube player
# that stopped 47 s in left nothing, its 3 lines taken by blocked ad requests at the start (Dew 2026-12-08).
ERRORS_LATER_S = 20.0
ERRORS_MOST = 30
RENDERER_LIMIT = 2  # Chromium page processes for every browser source and web dock together


GPU_MEM_MB = 512  # the graphics memory Chromium is told it has, to size its buffers by (chromium_flags)
BIG_MEMORY_GB = 8.5  # PCs with more memory than this get GPU_MEM_MB; smaller ones keep Chromium's own choice


def _big_memory() -> bool:
    try:
        import psutil

        return psutil.virtual_memory().total / 2**30 > BIG_MEMORY_GB
    except Exception:  # noqa: BLE001 - left to Chromium
        return False


AUDIO_SERVICE_KEEP_MS = 24 * 3600 * 1000  # Chromium's sound program, kept a day (Mac: see chromium_flags)


def chromium_flags(current: str = "", card: tuple[int, int] | None = None) -> str:
    """Chromium's start flags with a cap on page processes: each site got its own (60-100 MB each), so five
    overlays from five sites cost five. Two keeps one crashing page from taking all of them down with it.
    Must be set before Qt WebEngine loads (main() does it first thing)."""
    flags = current
    if "--autoplay-policy" not in flags:
        # Sound plays without a click in frames too, not only the top page (StreamBridge's combined Sounds page
        # plays from same-origin iframes, 2026-11-21). PlaybackRequiresUserGesture covers the page itself.
        flags = f"{flags} --autoplay-policy=no-user-gesture-required"
    if "--enable-precise-memory-info" not in flags:
        # A page's own count of its script memory to the byte and fresh (page_rest.PageSizes): Chromium rounds it
        # to buckets and renews it every 20 minutes otherwise.
        flags = f"{flags} --enable-precise-memory-info"
    if "--force-gpu-mem-available-mb" not in flags and _big_memory():
        # Chromium sizes its graphics buffers from the card: on the PC's 16 GB card the page helper held 1.9 GB for
        # 34 overlays; told 512 MB it held 344 MB less, every page drawn the same (A/B on the PC, 2026-11-24).
        # A PC with 8 GB or less is left to Chromium, which already keeps its budget small there.
        flags = f"{flags} --force-gpu-mem-available-mb={GPU_MEM_MB}"
    if card is not None and "--use-adapter-luid" not in flags:
        # Chromium draws pages on the engine's card. Left alone it takes Windows' default, which on a hybrid
        # laptop is the small chip: every page was drawn on the HD 630 and copied across to the GTX 1070 each
        # frame, and the stream fell to 6-30 fps on the bloom with pages (CRGPlays, 2026-11-27). (low, high) as
        # Windows gives a LUID; Chromium takes it high part first.
        low, high = card
        flags = f"{flags} --use-adapter-luid={int(high)},{int(low) & 0xFFFFFFFF}"
    if sys.platform == "darwin" and "--audio-service-quit-timeout-ms" not in flags:
        # Chromium's sound runs in its own program, started when a page first plays and ended a minute after the
        # last: each one was a new SprigCast program the Mac's desktop sound tap had to restart for, every time a
        # bloom of pages came on air and again after it left (Maple, build 14: 10 of 10). Kept for the session, the
        # tap leaves it out once.
        flags = f"{flags} --audio-service-quit-timeout-ms={AUDIO_SERVICE_KEEP_MS}"
    if "--renderer-process-limit" in current:
        return flags.strip()  # set by hand (to test something): kept
    return f"{flags} --renderer-process-limit={RENDERER_LIMIT}".strip()


def shim() -> str:
    from sprigcast import __version__

    return SHIM.replace("__VERSION__", __version__)


def css_script(css: str) -> str:
    """JavaScript that adds `css` to the page in a <style>, as early as the page allows."""
    import json

    return ("(() => { const add = () => { const s = document.createElement('style'); s.textContent = %s;"
            " (document.head || document.documentElement).appendChild(s); };"
            " if (document.head) add(); else document.addEventListener('DOMContentLoaded', add); })();"
            % json.dumps(css))


_profile = None


def shared_profile():
    global _profile
    if _profile is None:
        from PySide6.QtWebEngineCore import QWebEngineProfile

        _profile = QWebEngineProfile("sprigcast-browser")
        base = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppDataLocation)
        if base:
            _profile.setPersistentStoragePath(f"{base}/web-sources")
            _profile.setCachePath(f"{base}/web-sources-cache")
        _profile.setPersistentCookiesPolicy(QWebEngineProfile.PersistentCookiesPolicy.ForcePersistentCookies)
        _profile.setHttpCacheMaximumSize(64 * 1024 * 1024)
        set_plain_agent(_profile)
        _turn_on_features(_profile.settings())
        from sprigcast.app import page_video

        videos = page_video.install(_profile, base)  # MP4 clips this engine can't play, converted to WebM
        from sprigcast.app import page_requests

        page_requests.install(_profile, page_video._interceptors[-1] if videos else None)  # what sign-ins send
        guest_calls_on_home_wifi(_profile)
    return _profile


def guest_calls_on_home_wifi(profile) -> None:
    """The Guest link's host page gives the phone this PC's home-network address, so a guest on the same Wi-Fi
    connects straight across it. Chromium hides that address behind a made-up .local name on every page that hasn't
    been allowed the mic, and the Companion app can't look those names up: its call had to go out to the internet
    and back in through the router, which most home routers refuse ("this network blocks direct calls", 2026-12-13).
    Allowing the mic for the guest page's own site alone lifts that, and only there: the page never opens the mic,
    and every other page keeps the address hidden and all its asks refused."""
    from PySide6.QtCore import QUrl

    from sprigcast.app import guest

    try:
        from PySide6.QtWebEngineCore import QWebEnginePermission
    except ImportError:  # Qt before 6.8
        return
    try:
        profile.queryPermission(QUrl(guest.SERVER), QWebEnginePermission.PermissionType.MediaAudioCapture).grant()
    except Exception:  # noqa: BLE001 - a guest call can still go through the internet
        log.info("guest link: couldn't let its page share this PC's home address", exc_info=True)


RETRY_FIRST_S = 3.0  # a page that didn't load tries again this soon (a Phone Camera's view before its server)
RETRY_MOST_S = 30.0


def retry_soon(page, reload) -> None:
    """A page that didn't load (no network yet, a Phone Camera's view before SprigCast's phone server is up: PC
    2026-11-26) loads again on its own, sooner at first, then every RETRY_MOST_S. It shows nothing meanwhile."""
    n = getattr(page, "_retries", 0)
    page._retries = n + 1
    wait = min(RETRY_MOST_S, RETRY_FIRST_S * 2 ** n)

    def again() -> None:
        if not getattr(page, "_closed", False) and getattr(page, "_retries", 0) == n + 1:
            reload()
    QTimer.singleShot(int(wait * 1000), again)


def _turn_on_features(settings) -> None:
    from PySide6.QtWebEngineCore import QWebEngineSettings

    A = QWebEngineSettings.WebAttribute
    for attr, on in (
        (A.JavascriptEnabled, True),
        (A.WebGLEnabled, True),
        (A.Accelerated2dCanvasEnabled, True),
        (A.PlaybackRequiresUserGesture, False),  # alerts play their sound without a click
        (A.LocalStorageEnabled, True),
        (A.LocalContentCanAccessRemoteUrls, True),  # a local overlay file may load web fonts and APIs
        (A.LocalContentCanAccessFileUrls, True),
        (A.ShowScrollBars, False),
        (A.ScrollAnimatorEnabled, False),
        (A.JavascriptCanOpenWindows, False),
        (A.ErrorPageEnabled, False),  # a page that can't load shows nothing, never Chromium's error page on stream
        (A.FocusOnNavigationEnabled, False),
    ):
        settings.setAttribute(attr, on)


_ConsolePage = None


_ADDRESS = re.compile(r"\b(https?|wss?|blob)://([^/\s\"'<>?#,]+)[^\s\"'<>,)]*", re.I)


def console_words(message: str) -> str:
    """A console line for the log: each address shortened to its site, so the reason after it fits (a CORS
    refusal's reason was cut off behind a long ad address, Dew 2026-12-08). Paths and queries never go in."""
    words = _ADDRESS.sub(lambda m: f"{m.group(1)}://{m.group(2)}/…", " ".join(str(message).split()))
    return words[:300]


def forget_errors(page) -> None:
    """A new load: its console errors are counted afresh."""
    page._errors_told, page._errors_seen, page._errors_last = 0, set(), -1e9


def later_error_ok(page, words: str, now: float) -> bool:
    """Is this console error worth a log line? The first ERRORS_LOGGED after a load, then one every
    ERRORS_LATER_S, ERRORS_MOST in all; words already logged since the load never again."""
    seen = getattr(page, "_errors_seen", None)
    if seen is None:
        forget_errors(page)
        seen = page._errors_seen
    told = page._errors_told
    if words in seen or told >= ERRORS_MOST or (told >= ERRORS_LOGGED and now - page._errors_last < ERRORS_LATER_S):
        return False
    seen.add(words)
    page._errors_told = told + 1
    page._errors_last = now
    return True


def plain_agent(agent: str) -> str:
    """Chrome's own user agent without "QtWebEngine/6.x". YouTube played for 40-60 s and then said "Something went
    wrong" in a page leaf (Dew, 0.6 test builds 2-4); sites that check for a real browser look at this."""
    return re.sub(r"\s*QtWebEngine/\S+", "", agent or "").strip() or agent


def set_plain_agent(profile) -> None:
    """On either kind of profile. PySide gives Qt properties as getter methods: httpUserAgent() is read by calling
    it and changed with setHttpUserAgent (0.6 test build 3 assigned to the getter, and the TypeError stopped the
    card pages' profile set-up halfway). Never stops the set-up."""
    try:
        agent = profile.httpUserAgent()
        plain = plain_agent(agent)
        if plain != agent:
            profile.setHttpUserAgent(plain)
        log.info("web pages say they are: %s", plain)
    except Exception:  # noqa: BLE001
        log.exception("web pages: user agent left as it was")


def _console_page_class():
    """QWebEnginePage that hands each console line to its `console` callable (MEDIA_JS speaks through it)."""
    global _ConsolePage
    if _ConsolePage is None:
        from PySide6.QtWebEngineCore import QWebEnginePage

        class ConsolePage(QWebEnginePage):
            console = None
            console_error = None  # called with a page's console errors (the first few per load are logged)

            def javaScriptConsoleMessage(self, level, message, line, source):  # Qt's name
                if self.console is not None and message.startswith(MEDIA_PREFIX):
                    self.console(message)
                elif self.console_error is not None and level == QWebEnginePage.JavaScriptConsoleMessageLevel.ErrorMessageLevel:
                    # a failed request names its address only as the line's source: kept (its host) for the log
                    self.console_error(f"{message} ({source})" if message.startswith("Failed to load resource")
                                       else message)

            # A page's alert / confirm / prompt / file picker is never shown: Qt would open a box that nobody
            # sees and wait inside it, the page stuck behind it, and taking the source away while it waited
            # stopped the whole helper (free(): invalid size, Dew's row 53). Each answers at once, as "no".
            def _no_box(self, kind: str) -> None:
                if kind not in self._boxes_told:
                    self._boxes_told.add(kind)
                    log.info("a web page asked for %s: web sources answer no and carry on", kind)

            def javaScriptAlert(self, url, message):  # Qt's name
                self._no_box("an alert box")

            def javaScriptConfirm(self, url, message):  # Qt's name
                self._no_box("a confirm box")
                return False

            def javaScriptPrompt(self, url, message, default):  # Qt's name
                self._no_box("a prompt box")
                return False, ""

            def chooseFiles(self, mode, old, accepted):  # Qt's name
                self._no_box("a file picker")
                return []

        ConsolePage._boxes_told = set()
        _ConsolePage = ConsolePage
    return _ConsolePage


def page_noted(page, note: tuple[str, str]) -> None:
    """A page (widget or card) said its video can't play: logged once per page and kind, shown in its status."""
    text, src = note
    if text in page._media_noted:
        return
    page._media_noted.add(text)
    log.warning("browser source %s: %s (%s)", page.id, text.lower(), src or "no file named")
    page.host.set_note(page.id, text)


def forget_notes(page) -> None:
    """The page loads again: what it said before no longer holds."""
    if page._media_noted:
        page._media_noted.clear()
        page.host.set_note(page.id, "")


def arm_rest(page) -> None:
    """A page just hidden: looked at again after REST_AFTER_S (page_rest)."""
    import time

    from sprigcast.app import page_rest

    page._hidden_at = time.monotonic()
    QTimer.singleShot(int(page_rest.REST_AFTER_S * 1000), page._rest_if_still_hidden)


def rest_if_still_hidden(page) -> None:
    """Put a page kept running to rest once it has been hidden REST_AFTER_S: Chromium's frozen state, where its
    scripts and timers stop and it stays loaded. 18 pages ran on off screen for a whole stream (PC 2026-11-21)
    while their page process grew 11 MB a minute. One still making sound is looked at again later."""
    import time

    from sprigcast.app import page_rest

    if not page.paused or page.resting or getattr(page, "_closed", False) or not page_rest.may_rest(page):
        return
    if time.monotonic() - getattr(page, "_hidden_at", 0.0) < page_rest.REST_AFTER_S - 1:
        return  # hidden again since: its own timer comes later
    try:
        if page._audible():
            QTimer.singleShot(int(page_rest.AUDIBLE_RETRY_S * 1000), page._rest_if_still_hidden)
            return
        page._lifecycle(page_rest.FROZEN)
    except Exception as exc:  # noqa: BLE001 - it runs on, as before
        log.info("browser source %s: couldn't be put to rest (%s)", page.id, exc)
        return
    page.resting = True
    log.info("browser source %s: off screen %d min, resting until it is shown again", page.id,
             round(page_rest.REST_AFTER_S / 60))


def unrest(page) -> None:
    """A resting page runs again (shown, loaded again or given new settings)."""
    from sprigcast.app import page_rest

    if not page.resting:
        return
    page.resting = False
    try:
        page._lifecycle(page_rest.ACTIVE)
    except Exception as exc:  # noqa: BLE001
        log.warning("browser source %s: couldn't be woken from its rest (%s)", page.id, exc)
        return
    log.info("browser source %s: awake again", page.id)
    page.push_state()


def stir(page) -> None:
    """Before a page is loaded again or given new settings: awake for it, and its rest counted from now."""
    if getattr(page, "resting", False):
        unrest(page)
        if page.paused:
            arm_rest(page)


def needs_reload(page, old: dict[str, Any], settings: dict[str, Any]) -> bool:
    """Whether new settings load the page again. Its address, CSS and "Sound in SprigCast" do. So does turning
    Silent off on a page whose sound should go to SprigCast but has no listener yet (it opened Silent): the listener
    can only go in as the page loads. Left as it was, the page played on the desktop, nothing in the mixer, until
    something else reloaded it. Turning Silent on never reloads: the listener stays and is told to send nothing."""
    if any(old.get(k) != settings.get(k) for k in RELOAD_KEYS):
        return True
    return page.sound is None and browser.sound_to_mixer(settings)


def quiet_capture(page, silent: bool) -> None:
    """Silent: the page's sound listener sends nothing (it would still pass every sound over to be thrown away)."""
    sound = page.sound
    if sound is None or getattr(sound, "silent", None) == silent:
        return
    sound.silent = silent
    try:
        page.run_js(f"window.__sprigcastQuiet = {'true' if silent else 'false'}")
    except Exception:  # the mixer throws its sound away anyway
        log.debug("browser source %s: couldn't quiet its sound listener", page.id, exc_info=True)


class _Painted(QObject):
    """Notices when Chromium has drawn a new picture into the view."""

    def __init__(self, page: "_Page"):
        super().__init__()
        self.page = page

    def eventFilter(self, obj, event) -> bool:
        if event.type() in (QEvent.Type.Paint, QEvent.Type.UpdateRequest):
            self.page.dirty = True
        return False


class _Page:
    def __init__(self, host: "BrowserHost", source_id: str, settings: dict[str, Any]):
        from PySide6.QtWebEngineCore import QWebEngineScript
        from PySide6.QtWebEngineWidgets import QWebEngineView

        self.host, self.id = host, source_id
        self.settings: dict[str, Any] = {}
        self.dirty = True
        self.paused = False
        self._watched = None
        self._painted = _Painted(self)
        self.view = QWebEngineView()
        self.view.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        self.view.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.view.setStyleSheet("background: transparent")
        self.page = _console_page_class()(shared_profile(), self.view)
        self.page.console = self._console
        self.page.console_error = self._console_error
        forget_errors(self)
        self._media_noted: set[str] = set()
        self.page.setBackgroundColor(Qt.GlobalColor.transparent)
        if hasattr(self.page, "permissionRequested"):  # Qt 6.8+: camera, mic, notifications... all no
            self.page.permissionRequested.connect(lambda permission: permission.deny())
        else:
            self.page.featurePermissionRequested.connect(self._deny)
        self.page.renderProcessTerminated.connect(self._crashed)
        self.page.loadFinished.connect(self._loaded)
        self.page.loadStarted.connect(lambda: forget_errors(self))
        self.view.setPage(self.page)
        self._Script = QWebEngineScript
        self.interacting: InteractWindow | None = None
        self.sound = None  # PageSound while the page's sound goes to the mixer (app/browser_audio.py)
        self._channel = None
        self.timer = QTimer()
        self.timer.timeout.connect(self._tick)
        self.apply(settings)
        self.view.show()

    # Settings ---------------------------------------------------------------------

    def apply(self, settings: dict[str, Any]) -> None:
        old, self.settings = self.settings, dict(settings)
        stir(self)
        w, h = max(1, int(settings.get("width", 800))), max(1, int(settings.get("height", 600)))
        if self.view.size().width() != w or self.view.size().height() != h:
            self.view.resize(w, h)
            self.dirty = True
        fps = browser.page_fps(settings)
        self.timer.start(max(4, round(1000 / fps)))
        if needs_reload(self, old, settings):
            self._set_up_sound()
            self._scripts()
            forget_notes(self)
            url = browser.page_url(settings)
            self.page.setUrl(QUrl(url) if url else QUrl("about:blank"))
        self._mute()

    def _mute(self) -> None:
        """Silent on the desktop when muted, or when the mixer plays the page's sound instead."""
        to_mixer = self.sound is not None and not self.sound.on_desktop_reason
        silent = bool(self.settings.get("mute", False))
        self.page.setAudioMuted(silent or to_mixer)
        quiet_capture(self, silent)

    def run_js(self, code: str) -> None:
        self.page.runJavaScript(code)

    def _set_up_sound(self) -> None:
        from sprigcast.sources.browser import sound_to_mixer

        if not sound_to_mixer(self.settings):
            old, self.sound = self.sound, None
            self.host.set_sound(self.id, None)
            if old is not None:
                old.deleteLater()
            return
        from PySide6.QtWebChannel import QWebChannel

        from sprigcast.app.browser_audio import PageSound

        old, self.sound = self.sound, PageSound(on_desktop=lambda _why: self._mute(), parent=self.page)
        if old is not None:
            old.deleteLater()  # on this thread, once the channel has let it go
        if self._channel is not None:
            self._channel.deleteLater()
        self._channel = QWebChannel(self.page)
        self.page.setWebChannel(self._channel)
        self._channel.registerObject("sprigcastAudio", self.sound)
        self.host.set_sound(self.id, self.sound)

    def _scripts(self) -> None:
        S = self._Script
        scripts = self.page.scripts()
        scripts.clear()
        wanted = [
            ("sprigcast-obs", shim(), S.InjectionPoint.DocumentCreation),
            ("sprigcast-media", MEDIA_JS, S.InjectionPoint.DocumentCreation),
            ("sprigcast-css", css_script(browser.page_css(self.settings)), S.InjectionPoint.DocumentReady),
            ("sprigcast-net", NET_JS, S.InjectionPoint.DocumentCreation),
        ]
        if self.sound is not None:
            from sprigcast.app.browser_audio import CAPTURE_JS, qwebchannel_js

            wanted[1:1] = [("sprigcast-channel", qwebchannel_js(), S.InjectionPoint.DocumentCreation),
                           ("sprigcast-sound", CAPTURE_JS, S.InjectionPoint.DocumentCreation)]
        for name, source, point in wanted:
            script = S()
            script.setName(name)
            script.setSourceCode(source)
            script.setInjectionPoint(point)
            script.setWorldId(S.ScriptWorldId.MainWorld)
            script.setRunsOnSubFrames(name in ("sprigcast-media", "sprigcast-sound"))  # frames hand theirs up
            scripts.insert(script)

    # Events ----------------------------------------------------------------------

    def _console_error(self, message: str) -> None:
        # A page that fails says why only in its console (Sound Alerts' sign-in, 2026-11-22: nothing in the log).
        # The first ERRORS_LOGGED errors after each load; a page that keeps failing never fills the log.
        import time

        words = console_words(message)
        now = time.monotonic()
        if not later_error_ok(self, words, now):
            return
        log.info("browser source %s: the page says: %s", self.id, words)

    def _console(self, message: str) -> None:
        note = media_note(message)
        if note is not None:
            page_noted(self, note)

    def _deny(self, origin, feature) -> None:
        from PySide6.QtWebEngineCore import QWebEnginePage

        self.page.setFeaturePermission(origin, feature, QWebEnginePage.PermissionPolicy.PermissionDeniedByUser)

    def _loaded(self, ok: bool) -> None:
        self.dirty = True
        self.push_state()
        if ok:
            self._retries = 0
            return
        if not getattr(self, "_retries", 0):  # once, not on every try
            log.info("browser source %s: page didn't load; trying again on its own", self.id)
        url = browser.page_url(self.settings)  # (a reload of a failed page reloads nothing: its address again)
        retry_soon(self, lambda: self.page.setUrl(QUrl(url)) if url else None)

    def _crashed(self, status, code) -> None:
        log.warning("browser source %s: page stopped (%s, %s), loading it again", self.id, status, code)
        QTimer.singleShot(2000, self.view.reload)

    def push_state(self) -> None:
        """Tell the page where it is (window.sprigcast: visible, bloom on air, live, recording)."""
        import json

        state = {**self.host.page_state(self.id), "visible": not self.paused}
        self.page.runJavaScript(f"window.__sprigcastSet && window.__sprigcastSet({json.dumps(state)})")

    # Rest (app/page_rest.py) -------------------------------------------------------

    resting = False

    def _lifecycle(self, state: int) -> None:
        self.page.setLifecycleState(self.page.LifecycleState(state))

    def _audible(self) -> bool:
        return bool(self.page.recentlyAudible())

    def measure(self, got) -> None:
        """Ask the page how much it holds (page_rest.MEASURE_JS); got(text) is called with its answer."""
        from sprigcast.app import page_rest

        if not self.resting:
            self.page.runJavaScript(page_rest.MEASURE_JS, 0, lambda text: got(str(text or "")))

    def _rest_if_still_hidden(self) -> None:
        rest_if_still_hidden(self)

    def unrest(self) -> None:
        unrest(self)

    def set_paused(self, paused: bool) -> None:
        if paused == self.paused:
            return
        self.paused = paused
        if paused:
            arm_rest(self)
        else:
            self.unrest()
        self.page.runJavaScript(f"window.__sprigcastVisible && window.__sprigcastVisible({'false' if paused else 'true'})")
        # A hidden page kept running (an alert box that must stay connected) is told it is hidden, as a
        # background browser tab is: Chromium stops painting it and runs its timers about once a second,
        # while its connections stay open. Our own frame timer slows down to match.
        try:
            self.page.setVisible(not paused)
        except AttributeError:  # older Qt
            pass
        self.timer.start(HIDDEN_TICK_MS if paused else max(4, round(1000 / browser.page_fps(self.settings))))
        if not paused:
            self.dirty = True

    # Frames ----------------------------------------------------------------------

    def _watch(self) -> None:
        proxy = self.view.focusProxy()  # the widget Chromium paints into, made once the page starts
        if proxy is not None and proxy is not self._watched:
            proxy.installEventFilter(self._painted)
            self._watched = proxy

    def _tick(self) -> None:
        self._watch()
        if self.paused or not self.dirty:
            return
        self.dirty = False
        self.host.store(self.id, self.grab())

    def reload(self) -> None:
        forget_notes(self)
        stir(self)
        log.info("browser source %s: loading the page again", self.id)
        self.page.triggerAction(self.page.WebAction.ReloadAndBypassCache)

    def grab(self) -> np.ndarray:
        from PySide6.QtGui import QImage

        w, h = self.view.width(), self.view.height()
        image = QImage(w, h, QImage.Format.Format_RGBA8888)
        image.fill(0)
        self.view.render(image)
        rows = np.frombuffer(image.constBits(), dtype=np.uint8).reshape(h, image.bytesPerLine())
        return rows[:, : w * 4].reshape(h, w, 4).copy()

    def close(self) -> None:
        import shiboken6

        self._closed = True  # a retry waiting for it does nothing (retry_soon)
        self.timer.stop()
        self.host.set_sound(self.id, None)
        if self.interacting is not None:
            self.interacting.scroller.takeWidget()
            self.interacting.close()
        # Deleted now, not later: Chromium complains (and can crash on exit) if the profile goes first.
        shiboken6.delete(self.page)
        shiboken6.delete(self.view)


class InteractWindow(QWidget):
    """The page itself, on screen, so you can click and type in it: sign in to a widget, close a
    cookie banner, press a button. What you do shows on stream too. Closing puts it back off screen."""

    def __init__(self, page: "_Page", title: str, parent: QWidget | None = None):
        from PySide6.QtWidgets import QLabel, QScrollArea, QVBoxLayout

        super().__init__(parent, Qt.WindowType.Window)
        self.page = page
        self.setWindowTitle(tr("Interact: {title} · SprigCast", title=title))
        self.setObjectName("interactWindow")
        self.setStyleSheet(f"#interactWindow {{ background: {theme.BG}; }}")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 16)
        layout.setSpacing(10)
        note = QLabel(tr("Click and type in the page here. Everything you do shows on stream too."))
        note.setStyleSheet(f"color: {theme.MUTED};")
        layout.addWidget(note)
        self.scroller = QScrollArea()
        self.scroller.setWidgetResizable(False)
        self.scroller.setStyleSheet("QScrollArea { border: none; background: transparent; }")
        layout.addWidget(self.scroller, 1)
        view = page.view
        size = view.size()
        view.hide()
        view.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, False)
        self.scroller.setWidget(view)
        view.resize(size)
        view.show()
        view.setFocus()
        self.resize(min(size.width() + 40, 1400), min(size.height() + 80, 900))

    def closeEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        view = self.scroller.takeWidget()
        if view is not None:
            size = view.size()
            view.hide()
            view.setParent(None)
            view.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
            view.resize(size)
            view.show()
        self.page.interacting = None
        super().closeEvent(event)


class BrowserHost(QObject):
    """Owns the pages. open/close/pause/take may be called from the render thread."""

    _request = Signal(str, str, object)

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self.pages: dict[str, _Page] = {}
        self._frames: dict[str, np.ndarray] = {}
        self._sounds: dict[str, Any] = {}  # source id -> PageSound, read by the audio thread
        self._notes: dict[str, str] = {}  # source id -> what its page said is wrong (a video that can't play)
        self._lock = threading.Lock()
        self._request.connect(self._handle, Qt.ConnectionType.QueuedConnection)
        self._shut = False
        # What pages see in window.sprigcast: set by the window (state_of), looked at once a second while pages exist.
        self.state_of = None  # callable: () -> {"blooms": {shape: name}, "streaming", "recording", "shapes": {id: shape}}
        self._state: dict[str, Any] = {}
        self._state_ticking = False  # a one-shot check is queued (no timer object: nothing ties the host's life to it)
        # Pages drawn on the native engine's card (app/browser_quick.py), set by the browser helper: card is the
        # engine's LUID; target_for(id, w, h, device) makes a sprigcore.PageTarget; card_drawn(id, target) tells
        # the engine a new picture is there.
        self.card: tuple[int, int] | None = None
        self.target_for = None
        self.card_drawn = None
        self.page_closed = None  # callable(source id): its page is gone now (the helper lets go of its block)
        from sprigcast.app.page_rest import PageSizes

        self.sizes = PageSizes()  # what each page says it holds, for the log (page_rest)
        self._measuring = False
        self._asked_sizes = False  # the first asking comes sooner (page_rest.MEASURE_FIRST_S)

    # Any thread ---------------------------------------------------------------------

    def open(self, source_id: str, settings: dict[str, Any]) -> None:
        self._request.emit("open", source_id, dict(settings))

    def close(self, source_id: str) -> None:
        self._request.emit("close", source_id, None)
        with self._lock:
            self._frames.pop(source_id, None)
            self._notes.pop(source_id, None)

    def pause(self, source_id: str, paused: bool) -> None:
        self._request.emit("pause", source_id, paused)

    def take(self, source_id: str) -> np.ndarray | None:
        with self._lock:
            return self._frames.pop(source_id, None)

    def read_audio(self, source_id: str, n: int) -> np.ndarray | None:
        """The page's next n frames of sound for the mixer, or None when it plays on the desktop."""
        sound = self._sounds.get(source_id)
        if sound is None or sound.on_desktop_reason:
            return None
        return sound.read(n)

    def sound_note(self, source_id: str) -> str:
        sound = self._sounds.get(source_id)
        return "plays on desktop audio" if sound is not None and sound.on_desktop_reason else ""

    def page_note(self, source_id: str) -> str:
        """What the page said is wrong, for the source's status ("" when nothing)."""
        return self._notes.get(source_id, "")

    def set_note(self, source_id: str, text: str) -> None:
        with self._lock:
            if text:
                self._notes[source_id] = text
            else:
                self._notes.pop(source_id, None)

    def set_sound(self, source_id: str, sound) -> None:
        with self._lock:
            if sound is None:
                self._sounds.pop(source_id, None)
            else:
                self._sounds[source_id] = sound

    def interact(self, source_id: str, settings: dict[str, Any], title: str, parent: QWidget | None = None):
        """UI thread: open the page in a window you can click in (opening it first if it's asleep)."""
        page = self.pages.get(source_id)
        if page is None:
            self._handle("open", source_id, dict(settings))
            page = self.pages.get(source_id)
        if page is None:
            return None
        if page.interacting is not None:
            page.interacting.raise_()
            page.interacting.activateWindow()
            return page.interacting
        if hasattr(page, "want_memory"):
            from sprigcast.app.browser_quick import InteractQuick

            page.interacting = InteractQuick(page, title, parent)
        else:
            page.interacting = InteractWindow(page, title, parent)
        page.interacting.show()
        return page.interacting

    def reload(self, source_id: str) -> None:
        self._request.emit("reload", source_id, None)

    def want_memory(self, source_id: str) -> None:
        """SprigCast reads this page's pictures itself for now (only pages drawn on the card care)."""
        self._request.emit("memory", source_id, None)

    # UI thread ----------------------------------------------------------------------

    def page_state(self, source_id: str) -> dict[str, Any]:
        """window.sprigcast for one page: the bloom on air in the shape the page is shown in (else the first)."""
        state = self._state or {}
        blooms = dict(state.get("blooms", {}))
        shape = (state.get("shapes", {}) or {}).get(source_id) or next(iter(blooms), "")
        return {"bloom": blooms.get(shape, ""), "blooms": blooms, "shape": shape,
                "streaming": bool(state.get("streaming")), "recording": bool(state.get("recording"))}

    def _tick_state(self) -> None:
        """Look at the state again in a second, while pages exist. Holds the host only weakly."""
        import weakref

        if self._state_ticking:
            return
        self._state_ticking = True
        ref = weakref.ref(self)

        def later():
            host = ref()
            if host is None or host._shut:
                return
            host._state_ticking = False
            host._check_state()
            if host.pages:
                host._tick_state()

        QTimer.singleShot(1000, later)

    def _tick_sizes(self) -> None:
        """Ask every running page how much it holds, every MEASURE_EVERY_S while pages exist, and write what
        they said to the log (page_rest.PageSizes.line). Holds the host only weakly."""
        import time
        import weakref

        from sprigcast.app import page_rest

        if self._measuring:
            return
        self._measuring = True
        ref = weakref.ref(self)

        def ask():
            host = ref()
            if host is None or host._shut:
                return
            host._measuring = False
            if not host.pages:
                return
            now = time.monotonic()
            for page_id, page in list(host.pages.items()):
                try:
                    page.measure(lambda text, page_id=page_id: host.sizes.feed(page_id, text, now))
                except Exception:  # noqa: BLE001 - one page that can't be asked
                    log.debug("page size", exc_info=True)
            QTimer.singleShot(3000, say)
            host._tick_sizes()

        def say():
            host = ref()
            if host is None or host._shut:
                return
            line = host.sizes.line(sum(1 for page in host.pages.values() if getattr(page, "resting", False)))
            if line:
                log.info(line)
                # Where the helper's own memory is (heaps, the graphics driver, Chromium's mapped blocks): the PC's
                # helper held 1.2-1.5 GB with the graphics in its own process, and its total alone couldn't say
                # what in (2026-11-25). Same moments as the line above, on a thread of its own.
                from sprigcast.core import memory_map

                memory_map.log_memory_map("page helper")

        wait = page_rest.MEASURE_EVERY_S if self._asked_sizes else page_rest.MEASURE_FIRST_S
        self._asked_sizes = True
        QTimer.singleShot(int(wait * 1000), ask)

    def _check_state(self) -> None:
        if not self.pages:
            return
        try:
            now = self.state_of() if self.state_of is not None else {}
        except Exception:
            log.debug("page state", exc_info=True)
            return
        if now != self._state:
            self._state = now
            for page in self.pages.values():
                page.push_state()

    def store(self, source_id: str, frame: np.ndarray) -> None:
        with self._lock:
            self._frames[source_id] = frame

    @Slot(str, str, object)
    def _handle(self, action: str, source_id: str, value) -> None:
        if self._shut:
            return  # a request still queued when SprigCast closed: no new pages after shutdown
        page = self.pages.get(source_id)
        try:
            if action == "open":
                if page is None:
                    self.pages[source_id] = self._new_page(source_id, value)
                    self._check_state()
                    self._tick_state()
                    self._tick_sizes()
                else:
                    page.apply(value)
            elif action == "close":
                try:
                    if page is not None:
                        del self.pages[source_id]
                        self.sizes.forget(source_id)
                        page.close()
                finally:
                    if self.page_closed is not None:
                        self.page_closed(source_id)
            elif action == "pause" and page is not None:
                page.set_paused(bool(value))
            elif action == "reload" and page is not None:
                page.reload()
            elif action == "memory" and hasattr(page, "want_memory"):
                page.want_memory()
        except Exception:  # a broken page must never take the app down
            log.exception("browser source %s: %s failed", source_id, action)

    def _new_page(self, source_id: str, settings: dict[str, Any]):
        """On the engine's card when the helper was given one, else (or if that fails) a widget page."""
        if self.card is not None and self.target_for is not None:
            from sprigcast.app import browser_quick

            try:
                return browser_quick.QuickPage(self, source_id, settings)
            except Exception as exc:  # noqa: BLE001 - the widget page still works
                log.warning("browser source %s: can't be drawn on the card (%s), drawn in memory", source_id, exc)
        return _Page(self, source_id, settings)

    def shutdown(self) -> None:
        self._shut = True
        for page in self.pages.values():
            page.close()
        self.pages.clear()
        browser.set_host(None)


def start_host(parent: QObject | None = None) -> BrowserHost | None:
    """Make the host and hand it to browser sources, or None when Qt WebEngine isn't installed."""
    import importlib.util

    # Only checks it's there: Qt WebEngine is loaded when the first page opens, so no browser sources
    # means no Chromium in memory.
    from sprigcast.app import cef_pages

    on_cef = cef_pages.helper_path() is not None  # SprigCastPages draws them: Qt WebEngine isn't needed
    if not on_cef and importlib.util.find_spec("PySide6.QtWebEngineWidgets") is None:
        return None
    if on_cef or in_helper():
        from sprigcast.app.browser_helper import RemoteHost

        host = RemoteHost()  # pages in their own process: they can never freeze the window or the renderer
    else:
        host = BrowserHost(parent)
    browser.set_host(host)
    return host


def in_helper() -> bool:
    """Browser sources run in a helper process (app/browser_helper.py) unless SPRIGCAST_BROWSER_IN_PROCESS is set."""
    import os

    return not os.environ.get("SPRIGCAST_BROWSER_IN_PROCESS")
