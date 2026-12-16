"""What SprigCast puts in every web page (SprigCastPages, CEF: app/cef_pages.page_spec), and the host that draws them.

Pages get a `window.obsstudio` stand-in so overlays written for OBS (StreamElements, Streamlabs, TikFinity) see the
visibility events they expect, a watch for videos the page can't play, and their Custom CSS. They are drawn by
SprigCastPages, in its own process (app/browser_helper.RemoteHost), so a page can never freeze SprigCast.
"""

from __future__ import annotations

import logging
import re

from sprigcast.sources import browser

log = logging.getLogger(__name__)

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


GPU_MEM_MB = 512  # the graphics memory Chromium is told it has, to size its buffers by (cef_pages.command)
BIG_MEMORY_GB = 8.5  # PCs with more memory than this get GPU_MEM_MB; smaller ones keep Chromium's own choice


def _big_memory() -> bool:
    try:
        import psutil

        return psutil.virtual_memory().total / 2**30 > BIG_MEMORY_GB
    except Exception:  # noqa: BLE001 - left to Chromium
        return False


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


_ADDRESS = re.compile(r"\b(https?|wss?|blob)://([^/\s\"'<>?#,]+)[^\s\"'<>,)]*", re.I)


def console_words(message: str) -> str:
    """A console line for the log: each address shortened to its site, so the reason after it fits (a CORS
    refusal's reason was cut off behind a long ad address, Dew 2026-12-08). Paths and queries never go in."""
    words = _ADDRESS.sub(lambda m: f"{m.group(1)}://{m.group(2)}/…", " ".join(str(message).split()))
    return words[:300]


def start_host(parent=None):
    """Make the page host and hand it to browser sources, or None when SprigCastPages isn't there (the pages say
    so in their status). Nothing starts until the first page opens."""
    from sprigcast.app import cef_pages

    if cef_pages.helper_path() is None:
        return None
    from sprigcast.app.browser_helper import RemoteHost

    host = RemoteHost()
    browser.set_host(host)
    return host
