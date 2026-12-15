"""Browser source sound into SprigCast's mixer, instead of straight to your speakers.

A small script in each page sends what the page plays (Web Audio and <audio>/<video>) to Python
over a QWebChannel, and the page itself is muted. So an alert's sound gets its own row in the Sound
card: volume, mute, filters, monitoring and ducking under your mic, like any other sound.

Media from another site can only be heard by the page's own audio graph when that site allows it
(CORS). The script asks for that; when a site refuses, the page falls back to playing on your
desktop audio, exactly as before, and the Sound card says so.
"""

from __future__ import annotations

import base64
import logging
import threading

import numpy as np
from PySide6.QtCore import QObject, Slot

from sprigcast.sources.audio import AudioRing

log = logging.getLogger(__name__)

SAMPLE_RATE = 48000
PRIME = 4096  # samples gathered after a quiet spell before playing: two of the page's 2048-sample pieces (~85 ms),
# so one piece arriving late doesn't run it dry (2048 left no slack: 14 ms gaps every few seconds in a phone's sound,
# user/Briar 2026-12-09)
FADE = 96  # samples (2 ms) faded at a dry run's edges, so a gap is a soft dip instead of a click
DRY_LOG_S = 60.0  # dry runs are logged at most this often, with a count

CAPTURE_JS = r"""
(() => {
  if (window.__sprigcastAudio) return;
  window.__sprigcastAudio = true;
  let bridge = null, gaveUp = false;
  // A frame inside the page (the Raider's clip is Twitch's player in an iframe) has no channel of its own: it hands
  // its sound to the page on top, which passes it on. Unhooked, its sound went nowhere: the page is silent on the
  // desktop while its sound goes to the mixer (user 2026-12-07: "raid clip does not play sounds").
  const inner = window !== window.top;
  const connect = () => {
    if (inner) {
      const up = (m) => { try { window.top.postMessage(Object.assign({__sprigcast: 1}, m), "*"); } catch (e) {} };
      bridge = {audio: (rate, data) => up({audio: data, rate: rate}), desktop: (why) => up({desktop: String(why)})};
      return;
    }
    if (typeof QWebChannel === "undefined" || !window.qt || !qt.webChannelTransport) return setTimeout(connect, 50);
    new QWebChannel(qt.webChannelTransport, (ch) => { bridge = ch.objects.sprigcastAudio; });
  };
  connect();
  if (!inner) {
    window.addEventListener("message", (e) => {
      const m = e.data;
      if (!m || m.__sprigcast !== 1 || !bridge) return;
      if (typeof m.audio === "string" && !gaveUp && !window.__sprigcastQuiet) bridge.audio(Number(m.rate) || 48000, m.audio);
      else if (typeof m.desktop === "string") giveUp(m.desktop);
    });
  }
  const giveUp = (why) => {  // the page plays on desktop audio from now on
    if (gaveUp) return;
    gaveUp = true;
    if (bridge) bridge.desktop(String(why)); else setTimeout(() => giveUp(why), 100);
  };
  const send = (rate, left, right) => {
    if (!bridge || gaveUp || window.__sprigcastQuiet) return;  // Silent: nothing to send
    let loud = false;
    for (let i = 0; i < left.length; i += 16) if (left[i] > 1e-4 || left[i] < -1e-4 || right[i] > 1e-4 || right[i] < -1e-4) { loud = true; break; }
    if (!loud) return;  // silence costs nothing to send
    const both = new Float32Array(left.length * 2);
    for (let i = 0; i < left.length; i++) { both[2 * i] = left[i]; both[2 * i + 1] = right[i]; }
    const bytes = new Uint8Array(both.buffer);
    let text = "";
    for (let i = 0; i < bytes.length; i += 8192) text += String.fromCharCode.apply(null, bytes.subarray(i, i + 8192));
    bridge.audio(rate, btoa(text));
  };
  const plainConnect = AudioNode.prototype.connect;
  const taps = new WeakMap();
  const tapFor = (ctx) => {
    let tap = taps.get(ctx);
    if (tap) return tap;
    tap = ctx.createGain();
    const grab = ctx.createScriptProcessor(2048, 2, 2);
    grab.onaudioprocess = (e) => {
      const input = e.inputBuffer;
      send(ctx.sampleRate, input.getChannelData(0), input.numberOfChannels > 1 ? input.getChannelData(1) : input.getChannelData(0));
    };
    plainConnect.call(tap, grab);
    plainConnect.call(grab, ctx.destination);  // keeps it running; it outputs silence
    plainConnect.call(tap, ctx.destination);
    taps.set(ctx, tap);
    return tap;
  };
  AudioNode.prototype.connect = function (target, ...rest) {
    if (target instanceof AudioDestinationNode) target = tapFor(target.context);
    return plainConnect.call(this, target, ...rest);
  };
  const plainPlay = HTMLMediaElement.prototype.play;
  // <audio> and <video>: ask other sites for permission to listen (CORS) before they load.
  const srcProp = Object.getOwnPropertyDescriptor(HTMLMediaElement.prototype, "src");
  Object.defineProperty(HTMLMediaElement.prototype, "src", {
    configurable: true, enumerable: true,
    get() { return srcProp.get.call(this); },
    set(value) {
      if (!this.hasAttribute("crossorigin") && !this.__sprigcastPlain) {
        this.crossOrigin = "anonymous";
        if (!this.__sprigcastAsked) this.addEventListener("error", () => refused(this));
        this.__sprigcastAsked = true;
      }
      srcProp.set.call(this, value);
    },
  });
  const refused = (el) => {  // the site said no: load it the ordinary way, heard on the desktop
    if (!el.__sprigcastAsked || el.__sprigcastPlain) return;
    el.__sprigcastPlain = true;
    giveUp("a sound from a site that doesn't allow it");
    const src = srcProp.get.call(el);
    el.removeAttribute("crossorigin");
    if (src) srcProp.set.call(el, src);
    if (el.__sprigcastWantsPlay) plainPlay.call(el).catch(() => {});
  };
  const PlainAudio = window.Audio;
  window.Audio = function (src) {
    const el = new PlainAudio();
    if (src !== undefined) el.src = src;
    return el;
  };
  window.Audio.prototype = PlainAudio.prototype;
  const crossSite = (el) => {
    try {
      const url = new URL(el.currentSrc || el.src, location.href);
      if (url.protocol === "data:" || url.protocol === "blob:") return false;
      return url.origin !== location.origin;
    } catch (e) { return false; }
  };
  let mediaCtx = null;
  const routed = new WeakSet();
  // A call (Guest link, Co-Stream, Phone camera) plays a MediaStream through srcObject. Chromium gives a
  // MediaElementSource nothing for such an element, so routing it that way made the page silent everywhere: muted on
  // the desktop and nothing in the mixer (user 2026-12-14: "when i toggle it to play in sprigcast nothing happens").
  // A stream's sound is heard from the stream itself instead, and the element stays as it is.
  const streams = new WeakSet();
  const routeStream = (stream) => {
    if (gaveUp || streams.has(stream)) return;
    if (!stream.getAudioTracks().length) {  // a call's sound can arrive after its picture
      if (!stream.__sprigcastWaits) {
        // The browser says "addtrack" for a track a call adds; a page's own addTrack() says nothing, so it asks too.
        stream.__sprigcastWaits = () => routeStream(stream);
        stream.addEventListener("addtrack", stream.__sprigcastWaits);
      }
      return;
    }
    streams.add(stream);
    try {
      mediaCtx = mediaCtx || new AudioContext();
      mediaCtx.createMediaStreamSource(stream).connect(mediaCtx.destination);
      if (mediaCtx.state !== "running") mediaCtx.resume();
    } catch (e) { giveUp(e && e.message || "a call's sound"); }
  };
  const route = (el) => {
    if (gaveUp || !(el instanceof HTMLMediaElement) || el.__sprigcastPlain) return;
    if (typeof MediaStream !== "undefined" && el.srcObject instanceof MediaStream) return routeStream(el.srcObject);
    if (routed.has(el)) return;
    if (el.__sprigcastAsked && el.readyState === 0) {
      // Wait until the site has said yes (it loads); a no fires "error" instead and it stays unrouted,
      // since a routed sound from a site that said no would be silent everywhere.
      el.addEventListener("loadedmetadata", () => route(el), {once: true});
      return;
    }
    if (crossSite(el) && !el.crossOrigin) { giveUp("a sound from another site"); return; }
    routed.add(el);
    try {
      mediaCtx = mediaCtx || new AudioContext();
      mediaCtx.createMediaElementSource(el).connect(mediaCtx.destination);
      if (mediaCtx.state !== "running") mediaCtx.resume();
    } catch (e) { giveUp(e && e.message || "media"); }
  };
  HTMLMediaElement.prototype.play = function () {
    this.__sprigcastWantsPlay = true;
    route(this);
    return plainPlay.apply(this, arguments);
  };
  document.addEventListener("play", (e) => route(e.target), true);
  if (typeof MediaStream !== "undefined" && MediaStream.prototype.addTrack) {
    const plainAddTrack = MediaStream.prototype.addTrack;
    MediaStream.prototype.addTrack = function () {
      const out = plainAddTrack.apply(this, arguments);
      if (typeof this.__sprigcastWaits === "function") this.__sprigcastWaits();
      return out;
    };
  }
  // A new call on the same element (the guest joins again) sets a new stream: route it as it is set.
  const srcObjectProp = Object.getOwnPropertyDescriptor(HTMLMediaElement.prototype, "srcObject");
  if (srcObjectProp && srcObjectProp.set) {
    Object.defineProperty(HTMLMediaElement.prototype, "srcObject", {
      configurable: true, enumerable: true,
      get() { return srcObjectProp.get.call(this); },
      set(value) {
        srcObjectProp.set.call(this, value);
        if (value && (this.autoplay || this.__sprigcastWantsPlay)) route(this);
      },
    });
  }
})();
"""


def qwebchannel_js() -> str:
    from PySide6.QtCore import QFile, QIODevice

    file = QFile(":/qtwebchannel/qwebchannel.js")
    if not file.open(QIODevice.OpenModeFlag.ReadOnly):
        return ""
    try:
        return bytes(file.readAll()).decode("utf-8")
    finally:
        file.close()


class PageSound(QObject):
    """One page's sound: the page script calls audio() and desktop(); the mixer reads read()."""

    def __init__(self, on_desktop=None, parent=None):
        # Owned by its page (Qt parent), so it is deleted with the page on the window's thread. Held by Python
        # alone, the last reference could go on the mixer's thread or in a garbage collection on any thread
        # (the memory map's walk), and the page's web channel heard of it there: the page helper crashed in
        # Qt6WebChannel.dll while idle (Dew, builds 12 and 13).
        super().__init__(parent)
        self.ring = AudioRing(capacity=SAMPLE_RATE)  # at most a second behind
        self._heard = False  # said once in the log: the first sound this page sent to the mixer
        self.on_desktop = on_desktop
        self.on_desktop_reason = ""
        self.silent = False  # the page's Silent switch: what the page still sends is thrown away here
        self._resamplers: dict[int, object] = {}
        self._primed = False
        self._fade_in = False  # the next read after a dry run starts with a fade
        self._dry = 0  # dry runs since the last log line
        self._dry_logged = 0.0
        self._lock = threading.Lock()

    @Slot(int, str)
    def audio(self, rate: int, data: str) -> None:
        if self.silent:
            return
        try:
            samples = np.frombuffer(base64.b64decode(data), dtype=np.float32).reshape(-1, 2)
        except ValueError:
            return
        if not self._heard:
            self._heard = True
            log.info("browser source sound: the page's first sound reached the mixer (%d Hz)", rate)
        if rate != SAMPLE_RATE:
            stream = self._resamplers.get(rate)
            if stream is None:
                import soxr

                stream = self._resamplers[rate] = soxr.ResampleStream(rate, SAMPLE_RATE, 2, dtype="float32")
            samples = stream.resample_chunk(samples)
        self.ring.write(np.ascontiguousarray(samples, dtype=np.float32))

    @Slot(str)
    def desktop(self, reason: str) -> None:
        log.info("browser source sound goes to desktop audio: %s", reason)
        self.on_desktop_reason = reason
        if self.on_desktop is not None:
            self.on_desktop(reason)

    def read(self, n: int) -> np.ndarray:
        """n frames for the mixer. After a quiet spell, waits for a little sound to gather first. Running dry fades
        out what's left instead of cutting to silence, and the sound fades back in once it has gathered again."""
        with self._lock:
            if not self._primed:
                if len(self.ring) < max(n, PRIME):
                    return np.zeros((n, 2), dtype=np.float32)
                self._primed = True
            dry = len(self.ring) < n
            have = len(self.ring)
            out = self.ring.read(n)
            if self._fade_in:
                k = min(FADE, n)
                out[:k] *= np.linspace(0.0, 1.0, k, dtype=np.float32)[:, None]
                self._fade_in = False
            if dry:
                self._primed = False  # ran dry: the next sound starts cleanly
                self._fade_in = True
                k = min(FADE, have)
                if k:
                    out[have - k:have] *= np.linspace(1.0, 0.0, k, dtype=np.float32)[:, None]
                if have:  # sound stopped mid-flow (not just a page going quiet): worth a line
                    self._dry += 1
                    self._say_dry()
            return out

    def _say_dry(self) -> None:
        import time

        now = time.monotonic()
        if self._dry_logged and now - self._dry_logged < DRY_LOG_S:
            return
        log.info("browser source sound: the page's sound ran dry %d time(s) (pieces came late)", self._dry)
        self._dry, self._dry_logged = 0, now
