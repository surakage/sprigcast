"""Browser pages drawn straight onto the graphics card (native engine, Windows): the page is a Qt Quick
WebEngineView drawn by a QQuickRenderControl on a Direct3D 11 device on the engine's own card, into a texture the
engine opens by name and copies on the card (native/core/src/page_texture.cpp). Chromium's picture never passes
through memory or Python.

Used by the browser helper (app/browser_helper.py) when SprigCast runs the native engine and tells the helper its
card; otherwise pages are app/browser_host.py's widget pages, read back into memory. A page here behaves as one
there: the same profile on disk, scripts, window.sprigcast, sound to the mixer, pausing and Interact. While
SprigCast reads the pictures itself (its own compositor, a projector), they go to memory instead (want_memory). If
the card path fails, the page says so once and goes on in memory.
"""

from __future__ import annotations

import logging
import os
import time
from typing import Any

import numpy as np
from PySide6.QtCore import QEvent, QSize, Qt, QTimer, QUrl
from PySide6.QtWidgets import QWidget

from sprigcast.app import theme
from sprigcast.sources import browser
from sprigcast.core.lang import tr

log = logging.getLogger(__name__)

HIDDEN_TICK_MS = 1000
RELEASE_AFTER_S = browser.RELEASE_AFTER_S  # hidden this long, a page kept running lets go of its graphics device
STUCK_S = 1.0  # the engine took no picture for this long: a new texture
MEMORY_S = 2.0  # how long one ask for pictures in memory lasts (SprigCast asks again while it reads them)
RELOAD_KEYS = ("url", "file", "css", "audio_to_mixer")
INJECT = {"DocumentCreation": 2, "DocumentReady": 1}  # QWebEngineScript.InjectionPoint
_texture_form: list[str] = []  # the pointer form this PySide took for a page texture: tried first, said once

QML = b"""
import QtQuick
import QtWebEngine
import QtWebChannel

Item {
    id: root
    signal loaded(bool ok)
    signal crashed(int status, int code)
    signal mediaNote(string message)
    signal consoleError(string message)
    signal loadStarted()
    signal measured(string text)
    property var scripts: []
    // Set from Python through these: Python can't hold the WebEngineView itself (PySide6 has no
    // converter for QQuickWebEngineView*: the PC log said so and every page fell back to memory, 2026-11-18).
    property alias profile: view.profile
    property alias url: view.url
    property alias audioMuted: view.audioMuted
    property alias pageVisible: view.visible
    property bool resting: view.lifecycleState === WebEngineView.LifecycleState.Frozen
    property alias audible: view.recentlyAudible

    function run(code) { view.runJavaScript(code) }
    function reloadPage() { view.reloadAndBypassCache() }
    function rest(on) {
        view.lifecycleState = on ? WebEngineView.LifecycleState.Frozen : WebEngineView.LifecycleState.Active
    }
    function measure(code) { view.runJavaScript(code, function(result) { root.measured(String(result)) }) }
    function register(name, object) { channel.registerObject(name, object) }
    function focusPage() { view.forceActiveFocus() }

    WebChannel { id: channel }

    WebEngineView {
        id: view
        anchors.fill: parent
        backgroundColor: "transparent"
        webChannel: channel
        userScripts.collection: root.scripts
        settings.javascriptEnabled: true
        settings.webGLEnabled: true
        settings.accelerated2dCanvasEnabled: true
        settings.playbackRequiresUserGesture: false
        settings.localStorageEnabled: true
        settings.localContentCanAccessRemoteUrls: true
        settings.localContentCanAccessFileUrls: true
        settings.showScrollBars: false
        settings.javascriptCanOpenWindows: false
        settings.errorPageEnabled: false
        settings.focusOnNavigationEnabled: false
        onPermissionRequested: function(permission) { permission.deny() }
        onLoadingChanged: function(info) {
            if (info.status === WebEngineView.LoadStartedStatus) root.loadStarted()
            else if (info.status === WebEngineView.LoadSucceededStatus) root.loaded(true)
            else if (info.status === WebEngineView.LoadFailedStatus) root.loaded(false)
        }
        onRenderProcessTerminated: function(status, code) { root.crashed(status, code) }
        onJavaScriptConsoleMessage: function(level, message, line, source) {
            if (message.startsWith("sprigcast:media ")) root.mediaNote(message)
            else if (level === WebEngineView.ErrorMessageLevel)
                root.consoleError(message.startsWith("Failed to load resource") ? message + " (" + source + ")" : message)
        }
    }
}
"""

_profile = None
_engine = None
_component = None


def available() -> bool:
    """Qt Quick's WebEngineView can be used here (Windows, the modules installed)."""
    import importlib.util
    import sys

    return sys.platform == "win32" and all(importlib.util.find_spec(m) is not None for m in (
        "PySide6.QtQuick", "PySide6.QtQml", "PySide6.QtWebEngineQuick"))


def prepare() -> None:
    """Before the QApplication: Qt Quick on Direct3D 11, and WebEngine set up for Qt Quick."""
    from PySide6.QtQuick import QQuickWindow, QSGRendererInterface
    from PySide6.QtWebEngineQuick import QtWebEngineQuick

    QQuickWindow.setGraphicsApi(QSGRendererInterface.GraphicsApi.Direct3D11)
    QtWebEngineQuick.initialize()


def _shared():
    """The QML engine, the page component and the profile on disk (the same one widget pages use)."""
    global _profile, _engine, _component
    if _engine is None:
        from PySide6.QtCore import QStandardPaths
        from PySide6.QtQml import QQmlComponent, QQmlEngine
        from PySide6.QtWebEngineQuick import QQuickWebEngineProfile

        _engine = QQmlEngine()
        _component = QQmlComponent(_engine)
        _component.setData(QML, QUrl("sprigcast-page.qml"))
        if _component.isError():
            raise RuntimeError("; ".join(e.toString() for e in _component.errors()))
        _profile = QQuickWebEngineProfile("sprigcast-browser")
        base = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppDataLocation)
        if base:
            _profile.setPersistentStoragePath(f"{base}/web-sources")
            _profile.setCachePath(f"{base}/web-sources-cache")
        _profile.setPersistentCookiesPolicy(QQuickWebEngineProfile.PersistentCookiesPolicy.ForcePersistentCookies)
        _profile.setHttpCacheMaximumSize(64 * 1024 * 1024)
        from sprigcast.app import browser_host

        browser_host.set_plain_agent(_profile)  # Chrome's own, no "QtWebEngine" (never stops the set-up below)
        from sprigcast.app import page_video

        videos = page_video.install(_profile, base)  # MP4 clips this engine can't play, converted to WebM
        from sprigcast.app import page_requests

        page_requests.install(_profile, page_video._interceptors[-1] if videos else None)  # what sign-ins send
    return _engine, _component, _profile


class QuickPage:
    """One browser source's page, drawn on the card. Same calls as browser_host._Page."""

    def __init__(self, host, source_id: str, settings: dict[str, Any]):
        from PySide6.QtQuick import QQuickRenderControl, QQuickWindow

        self.host, self.id = host, source_id
        self.settings: dict[str, Any] = {}
        self.dirty = True
        self.paused = False
        self.on_card = True  # False after the card path failed: read back only, as widget pages are
        self.interacting = None
        self.sound = None
        self.target = None  # sprigcore.PageTarget, made at the page's size
        self.memory_until = 0.0  # time.monotonic() until which SprigCast wants pictures in memory too
        self._waiting_since: float | None = None  # the engine hasn't taken the last picture since then
        self._initialized = False
        _, component, profile = _shared()
        self.control = QQuickRenderControl()
        self.window = QQuickWindow(self.control)
        self.window.setColor(Qt.GlobalColor.transparent)
        self.root = component.create()
        if self.root is None:
            raise RuntimeError("the page's QML didn't load")
        self.root.setParentItem(self.window.contentItem())
        self.root.setProperty("profile", profile)
        self.root.loaded.connect(self._loaded)
        self.root.crashed.connect(self._crashed)
        self._media_noted: set[str] = set()
        self.root.mediaNote.connect(self._media_note)
        from sprigcast.app.browser_host import forget_errors

        forget_errors(self)
        self.root.consoleError.connect(lambda message: browser_host_console_error(self, message))
        self.root.loadStarted.connect(lambda: forget_errors(self))
        self._measure_got = None
        self.root.measured.connect(lambda text: self._measure_got and self._measure_got(str(text or "")))
        self.control.sceneChanged.connect(self._changed)
        self.control.renderRequested.connect(self._changed)
        self.timer = QTimer()
        self.timer.timeout.connect(self._tick)
        try:
            self.apply(settings)
        except Exception:
            self.close()
            raise

    # Settings ---------------------------------------------------------------------

    def apply(self, settings: dict[str, Any]) -> None:
        old, self.settings = self.settings, dict(settings)
        if getattr(self, "resting", False):
            from sprigcast.app import browser_host

            browser_host.stir(self)
        w, h = max(1, int(settings.get("width", 800))), max(1, int(settings.get("height", 600)))
        if (w, h) != (self.window.width(), self.window.height()) or self.target is None:
            self._resize(w, h)
        fps = browser.page_fps(settings)
        self.timer.start(max(4, round(1000 / fps)) if not self.paused else HIDDEN_TICK_MS)
        from sprigcast.app import browser_host

        if browser_host.needs_reload(self, old, settings):
            self._set_up_sound()
            self._scripts()
            browser_host.forget_notes(self)
            url = browser.page_url(settings)
            self.root.setProperty("url", QUrl(url) if url else QUrl("about:blank"))
        self._mute()

    def _resize(self, w: int, h: int) -> None:
        """A texture of the page's size on the card (the first one also starts Qt Quick on its device). Raises
        when the first can't be made: the host then makes a widget page instead."""
        from PySide6.QtQuick import QQuickRenderTarget

        self.window.setGeometry(0, 0, w, h)
        self.root.setWidth(w)
        self.root.setHeight(h)
        old = self.target
        try:
            target = self.host.target_for(self.id, w, h, old.device if old is not None else None)
        except Exception as exc:
            if old is None:
                raise
            log.warning("browser source %s: a new texture couldn't be made (%s), the old one stays", self.id, exc)
            return
        self.target = target
        if not self._initialized:
            target = self._start_quick(target, w, h)
        try:
            self.window.setRenderTarget(self._render_target(QQuickRenderTarget, target.texture, QSize(w, h)))
        except Exception as exc:
            if old is None:
                raise
            log.warning("browser source %s: the new texture couldn't be drawn to (%s), the old one stays", self.id,
                        exc)
            self._drop_target(target)
            self.target = old
            return
        if old is not None:
            old.close()
        self._waiting_since = None
        self.dirty = True

    def _start_quick(self, target, w: int, h: int):
        """Start Qt Quick on the page texture's device. Some PySide builds can't take Direct3D pointers
        (fromDeviceAndContext refuses them: PC, 2026-11-18): then Qt Quick makes its own device on the engine's card
        (fromAdapter, by the card's LUID) and the page's texture is made on that device instead. Returns the target
        used."""
        from PySide6.QtQuick import QQuickGraphicsDevice, QSGRendererInterface

        device, own, why = None, False, []
        for label, args in self._pointer_forms(target):
            try:
                device = QQuickGraphicsDevice.fromDeviceAndContext(*args)
                break
            except Exception as exc:  # noqa: BLE001 - PySide's binding refuses this form: try the next
                why.append(f"{label}: {exc}")
        if device is None:
            luid = getattr(self.host, "card", None)
            adapter = getattr(QQuickGraphicsDevice, "fromAdapter", None)
            if luid is None or adapter is None:
                self._drop_target(target)
                missing = "no card given" if luid is None else "this PySide has no fromAdapter"
                raise RuntimeError(f"Qt Quick can't take the engine's card here ({missing}; {' | '.join(why)})")
            log.info("browser source %s: Qt Quick makes its own device on the engine's card (%s)", self.id,
                     " | ".join(why)[:300])
            device = adapter(int(luid[0]) & 0xFFFFFFFF, int(luid[1]))
            own = True
        self.window.setGraphicsDevice(device)
        if not self.control.initialize():
            self._drop_target(target)
            raise RuntimeError("Qt Quick couldn't start on the engine's card")
        self._initialized = True
        if own:
            found = self.window.rendererInterface().getResource(self.window,
                                                                  QSGRendererInterface.Resource.DeviceResource)
            pointer = int(found) if found is not None else 0
            if not pointer:
                self._drop_target(target)
                raise RuntimeError("Qt Quick's device on the card couldn't be read")
            self._drop_target(target)
            target = self.target = self.host.target_for(self.id, w, h, pointer)  # on Qt Quick's own device
        return target

    def _render_target(self, render_target, texture: int, size):
        """The page texture as Qt Quick's render target, in whichever form this PySide takes the pointer (on the PC
        an int over 2^31 was refused here too: "Found signature (texture: int, pixelSize, sampleCount)")."""
        why = []
        forms = sorted(self._pointer_forms_of(texture), key=lambda form: form[0] not in _texture_form)
        for label, (pointer,) in forms:
            try:
                made = render_target.fromD3D11Texture(pointer, size)
                if not _texture_form:
                    _texture_form.append(label)
                    # Once for all pages (167 lines on the PC, 2026-11-21, a burst at each bloom switch)
                    log.info("web pages: their textures go to Qt Quick as %s", label)
                return made
            except Exception as exc:  # noqa: BLE001 - PySide's binding refuses this form: try the next
                why.append(f"{label}: {exc}")
        raise RuntimeError("Qt Quick can't take the page texture here (" + " | ".join(why)[:400] + ")")

    @staticmethod
    def _pointer_forms_of(*pointers):
        """Pointers as ints, then as shiboken VoidPtrs."""
        yield "ints", tuple(pointers)
        try:
            from shiboken6 import VoidPtr
        except ImportError:
            return
        yield "VoidPtr", tuple(VoidPtr(p) for p in pointers)

    @staticmethod
    def _pointer_forms(target):
        """The ways a PySide build may take the Direct3D pointers: as ints, or as shiboken VoidPtrs (on the PC an
        int over 2^31 was refused: "Found signature (device: int, context: int)")."""
        yield from QuickPage._pointer_forms_of(target.device, target.context)

    def _drop_target(self, target) -> None:
        if self.target is target:
            self.target = None
        target.close()

    def _card_failed(self, why: str) -> None:
        if self.on_card:
            log.warning("browser source %s: drawn in memory instead of on the card: %s", self.id, why)
        self.on_card = False

    def _mute(self) -> None:
        from sprigcast.app import browser_host

        to_mixer = self.sound is not None and not self.sound.on_desktop_reason
        silent = bool(self.settings.get("mute", False))
        self.root.setProperty("audioMuted", silent or to_mixer)
        browser_host.quiet_capture(self, silent)

    def run_js(self, code: str) -> None:
        self._call("run", code)

    def _set_up_sound(self) -> None:
        from sprigcast.sources.browser import sound_to_mixer

        old = self.sound
        if not sound_to_mixer(self.settings):
            self.sound = None
            self.host.set_sound(self.id, None)
            if old is not None:
                old.deleteLater()  # owned by the page: let go on this thread (browser_audio.PageSound)
            return
        from sprigcast.app.browser_audio import PageSound

        self.sound = PageSound(on_desktop=lambda _why: self._mute(), parent=self.root)
        self._call("register", "sprigcastAudio", self.sound)
        self.host.set_sound(self.id, self.sound)
        if old is not None:
            old.deleteLater()

    def _scripts(self) -> None:
        from sprigcast.app import browser_host

        wanted = [("sprigcast-obs", browser_host.shim(), "DocumentCreation"),
                  ("sprigcast-media", browser_host.MEDIA_JS, "DocumentCreation"),
                  ("sprigcast-css", browser_host.css_script(str(self.settings.get("css", "") or "")), "DocumentReady")]
        if self.sound is not None:
            from sprigcast.app.browser_audio import CAPTURE_JS, qwebchannel_js

            wanted[1:1] = [("sprigcast-channel", qwebchannel_js(), "DocumentCreation"),
                           ("sprigcast-sound", CAPTURE_JS, "DocumentCreation")]
        self.root.setProperty("scripts", [
            {"name": name, "sourceCode": code, "injectionPoint": INJECT[point], "worldId": 0,
             "runsOnSubFrames": name in ("sprigcast-media", "sprigcast-sound")}  # frames hand their sound up
            for name, code, point in wanted])

    def _call(self, name: str, *args) -> None:
        from PySide6.QtCore import Q_ARG, QMetaObject

        QMetaObject.invokeMethod(self.root, name, Qt.ConnectionType.DirectConnection,
                                 *(Q_ARG("QVariant", a) for a in args))

    # Events ----------------------------------------------------------------------

    def _changed(self) -> None:
        self.dirty = True

    def _loaded(self, ok: bool) -> None:
        self.dirty = True
        self.push_state()
        if ok:
            self._retries = 0
            return
        if not getattr(self, "_retries", 0):  # once, not on every try
            log.info("browser source %s: page didn't load; trying again on its own", self.id)
        from sprigcast.app.browser_host import retry_soon

        url = browser.page_url(self.settings)  # (a reload of a failed page reloads nothing: its address again)
        retry_soon(self, lambda: self.root.setProperty("url", QUrl(url)) if url else None)

    def _media_note(self, message: str) -> None:
        from sprigcast.app import browser_host

        note = browser_host.media_note(message)
        if note is not None:
            browser_host.page_noted(self, note)

    def _crashed(self, status, code) -> None:
        log.warning("browser source %s: page stopped (%s, %s), loading it again", self.id, status, code)
        QTimer.singleShot(2000, lambda: self._call("reloadPage"))

    def push_state(self) -> None:
        import json

        state = {**self.host.page_state(self.id), "visible": not self.paused}
        self._call("run", f"window.__sprigcastSet && window.__sprigcastSet({json.dumps(state)})")

    def reload(self) -> None:
        from sprigcast.app import browser_host

        browser_host.forget_notes(self)
        browser_host.stir(self)
        log.info("browser source %s: loading the page again", self.id)
        self._call("reloadPage")

    def want_memory(self) -> None:
        """SprigCast reads this page's pictures itself (its own compositor, a projector): put them in memory for
        a while too."""
        self.memory_until = time.monotonic() + MEMORY_S
        self.dirty = True

    # Rest (app/page_rest.py) -------------------------------------------------------

    resting = False

    def _lifecycle(self, state: int) -> None:
        from sprigcast.app import page_rest

        self._call("rest", state == page_rest.FROZEN)
        if bool(self.root.property("resting")) != (state == page_rest.FROZEN):
            raise RuntimeError("the page didn't take the state")

    def _audible(self) -> bool:
        return bool(self.root.property("audible"))

    def measure(self, got) -> None:
        from sprigcast.app import page_rest

        if not self.resting:
            self._measure_got = got
            self._call("measure", page_rest.MEASURE_JS)

    def _rest_if_still_hidden(self) -> None:
        from sprigcast.app import browser_host

        browser_host.rest_if_still_hidden(self)

    def unrest(self) -> None:
        from sprigcast.app import browser_host

        browser_host.unrest(self)

    def set_paused(self, paused: bool) -> None:
        if paused == self.paused:
            return
        self.paused = paused
        from sprigcast.app import browser_host

        if paused:
            browser_host.arm_rest(self)
        else:
            self.unrest()
        self._call("run", f"window.__sprigcastVisible && window.__sprigcastVisible({'false' if paused else 'true'})")
        self.root.setProperty("pageVisible", not paused)  # hidden like a background tab: Chromium stops painting
        self.timer.start(HIDDEN_TICK_MS if paused else max(4, round(1000 / browser.page_fps(self.settings))))
        if paused:
            self._paused_at = time.monotonic()
            QTimer.singleShot(RELEASE_AFTER_S * 1000, self._release_card_if_still_hidden)
        else:
            self.dirty = True
            if not self._initialized and self.on_card and getattr(self, "_released", False):
                self._released = False
                w, h = max(1, int(self.settings.get("width", 800))), max(1, int(self.settings.get("height", 600)))
                try:
                    self._resize(w, h)  # Qt Quick starts again on a device of its own, with a new texture
                except Exception as exc:  # noqa: BLE001
                    self._card_failed(f"it couldn't start on the card again ({exc})")

    def _release_card_if_still_hidden(self) -> None:
        """A page kept running while hidden (an alert box) lets go of its graphics device after RELEASE_AFTER_S: each
        page's own device came with ~50 graphics driver threads and its share of the card's memory (PC 2026-11-21:
        ~60 pages, 2,800 threads, 7.7 GB of the card in use). The page itself, its scripts and connections, go on;
        shown again, it starts on a device again (a fraction of a second)."""
        if not self.paused or not self._initialized or self.closed_already() or os.environ.get("SPRIGCAST_KEEP_PAGE_DEVICES"):
            return
        if time.monotonic() - getattr(self, "_paused_at", 0.0) < RELEASE_AFTER_S - 1:
            return  # paused again since: its own timer comes later
        try:
            self.control.invalidate()
        except Exception as exc:  # noqa: BLE001 - kept as it is
            log.info("browser source %s: its graphics device couldn't be let go (%s)", self.id, exc)
            return
        if self.target is not None:
            self._drop_target(self.target)
        self._initialized = False
        self._released = True
        log.info("browser source %s: hidden %d s, its graphics device let go (the page keeps running)", self.id,
                 RELEASE_AFTER_S)

    def closed_already(self) -> bool:
        return bool(getattr(self, "_closed", False))

    # Frames ----------------------------------------------------------------------

    def _tick(self) -> None:
        if self.paused or not self.dirty or self.target is None or not self._initialized:
            return
        now = time.monotonic()
        memory = now < self.memory_until or not self.on_card  # SprigCast draws this page itself too
        if not self.target.begin(0):
            # The engine hasn't taken the last picture. If it stopped taking them (the source left the engine),
            # a new texture lets the page go on (in memory, or for the engine when it's back).
            if self._waiting_since is None:
                self._waiting_since = now
            elif now - self._waiting_since > STUCK_S:
                log.info("browser source %s: the engine stopped taking its pictures, a new texture", self.id)
                w, h = self.target.size
                self._resize(w, h)
            return
        self._waiting_since = None
        publish = self.on_card and not memory  # in memory, the block holds that picture: the engine takes it there
        frame = None
        try:
            self.dirty = False
            self.control.polishItems()
            self.control.beginFrame()
            self.control.sync()
            self.control.render()
            self.control.endFrame()
            if memory or self.interacting is not None:
                frame = self.target.read()
        except Exception as exc:  # noqa: BLE001
            self._card_failed(str(exc))
            publish = False
        finally:
            self.target.end(publish=publish)
        if publish:
            self.host.card_drawn(self.id, self.target)
        if frame is not None:
            if self.interacting is not None:
                self.interacting.show_frame(frame)
            if memory:
                self.host.store(self.id, frame)

    def close(self) -> None:
        import shiboken6

        self._closed = True
        self.timer.stop()
        self.host.set_sound(self.id, None)
        if self.interacting is not None:
            self.interacting.close()
        target, self.target = self.target, None
        try:
            if self.root is not None:
                shiboken6.delete(self.root)  # the page first: Chromium complains if the profile goes before it
            self.control.invalidate()
            shiboken6.delete(self.window)
            shiboken6.delete(self.control)
        finally:
            if target is not None:
                target.close()


class InteractQuick(QWidget):
    """Interact with a page drawn on the card: its pictures shown here, your clicks, scrolling and typing sent to
    it. What you do shows on stream too."""

    def __init__(self, page: QuickPage, title: str, parent: QWidget | None = None):
        from PySide6.QtWidgets import QLabel, QVBoxLayout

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
        self.canvas = _Canvas(self)
        layout.addWidget(self.canvas, 1)
        w, h = page.window.width(), page.window.height()
        self.canvas.setFixedSize(w, h)
        self.resize(min(w + 40, 1400), min(h + 80, 900))
        page.dirty = True
        page._call("focusPage")

    def show_frame(self, frame: np.ndarray) -> None:
        self.canvas.picture = frame
        self.canvas.update()

    def closeEvent(self, event) -> None:
        self.page.interacting = None
        super().closeEvent(event)


class _Canvas(QWidget):
    """Shows the page's newest picture and passes input on to its window."""

    def __init__(self, owner: InteractQuick):
        super().__init__(owner)
        self.owner = owner
        self.picture: np.ndarray | None = None
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def paintEvent(self, event) -> None:
        from PySide6.QtGui import QImage, QPainter

        if self.picture is None:
            return
        h, w = self.picture.shape[:2]
        image = QImage(self.picture.data, w, h, w * 4, QImage.Format.Format_RGBA8888)
        QPainter(self).drawImage(0, 0, image)

    def event(self, event) -> bool:
        from PySide6.QtCore import QCoreApplication

        kinds = (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease, QEvent.Type.MouseButtonDblClick,
                 QEvent.Type.MouseMove, QEvent.Type.Wheel, QEvent.Type.KeyPress, QEvent.Type.KeyRelease)
        if event.type() in kinds:
            QCoreApplication.sendEvent(self.owner.page.window, event.clone())
            self.owner.page.dirty = True
            return True
        return super().event(event)


def browser_host_console_error(page, message: str) -> None:
    """A page's console error, logged as widget pages do (browser_host._Page._console_error)."""
    from sprigcast.app import browser_host

    browser_host._Page._console_error(page, message)
